"""Actual FFmpeg/ffprobe receiver replay and source-scoped group identity."""
import os
import shutil
import pytest

from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for
from backend.studio.mock_intake import MockIntake
from backend.studio.mock_outbox import MockOutbox
from backend.studio.mock_review import MockReview
from backend.studio.mock_submission import validate
from backend.studio.project_taxonomy import TaxonomyCache, fixture_snapshot
from backend.studio.service import Studio
from backend.studio.preparation import Recipe
from backend.studio.source_groups import group_for
from test_prepared_submission import archive_bytes, rehash


def require_ffmpeg():
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        if os.environ.get("MLF_REQUIRE_FFMPEG") == "1":
            pytest.fail("Required FFmpeg runtime missing")
        pytest.skip("FFmpeg runtime missing")


@pytest.mark.parametrize("prepared", [False, True])
def test_video_submission_replay_and_review(tmp_path, prepared):
    require_ffmpeg()
    session = MockSession("annotator-a", "plants")
    authority = MockCatalog(tmp_path)
    source = authority.list_sources(session, media="VIDEO")[0]
    authority.change_lease(session, source.task_id, 0, "claim")
    with Studio(workspace_for(tmp_path, session)) as studio:
        asset = MockIntake(studio, session, authority).receive(source)[1]
        cache = TaxonomyCache(studio, session, authority)
        descriptor, raw = fixture_snapshot(session)
        cache.store(descriptor, raw)
        studio.bind_project_taxonomy(cache, descriptor, asset["id"], ["PL-LEAF"])
        if prepared:
            asset = studio.prepare_image(asset["id"], 0, Recipe(output=(128,128), fit="LETTERBOX"))
            studio.set_material_categories(cache, asset["id"], 0, ["PL-LEAF"])
        draft = studio.save(asset["id"], 0, [{"id":"spot","categoryId":"PL-DAMAGE",
                            "points":[[5,5],[20,5],[20,20],[5,20]]}])
        approved = studio.approve_mock(asset["id"], draft["revision"])
        outbox = MockOutbox(studio, session, authority)
        job = outbox.stage(asset["id"], approved["revision"])
        raw = archive_bytes(studio, job)
        info = validate(raw, session, authority)
        assert info["sourceOrigin"] == "SERVER_VIDEO"
        assert info["sourceId"] == source.id
        assert info["videoFrame"]["sourcePts"] == "16384"
        assert info["videoFrame"]["relativeTimestampUs"] == "1000000"
        assert info["groupId"] == group_for(authority, session, source)
        assert bool(info["preparation"]) == prepared
        for change in (
            lambda m: m["videoFrame"].update(sourcePts="0"),
            lambda m: m["videoFrame"].update(frameSha256="0"*64),
            lambda m: m["videoFrame"].update(decodedFrameIndex=99),
        ):
            with pytest.raises(ValueError):
                validate(rehash(raw, change), session, authority)
        receipt = outbox.send(job["id"])
        assert outbox.send(job["id"]) == receipt
        assert MockReview(authority).preview("reviewer-plants", session.user_id, job["id"])[1] == raw


def test_group_registry_shared_by_users_not_projects(tmp_path):
    authority = MockCatalog(tmp_path)
    a = MockSession("annotator-a","plants")
    b = MockSession("annotator-b","plants")
    other = MockSession("annotator-a","industrial")
    source = authority.list_sources(a, media="VIDEO")[0]
    foreign = authority.list_sources(other, media="VIDEO")[0]
    assert source.sha256 == foreign.sha256
    assert group_for(authority,a,source) == group_for(MockCatalog(tmp_path),b,source)
    assert group_for(authority,a,source) != group_for(authority,other,foreign)
    with pytest.raises(PermissionError):
        group_for(authority,b,foreign)
