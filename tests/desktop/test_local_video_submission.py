"""Local video original registration, prepared frame submission, independent review."""
import pytest
from backend.studio.db import transaction
from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for
from backend.studio.mock_intake import MockIntake
from backend.studio.mock_video import demo_video
from backend.studio.mock_outbox import MockOutbox
from backend.studio.mock_review import MockReview
from backend.studio.mock_submission import validate
from backend.studio.project_taxonomy import TaxonomyCache, fixture_snapshot
from backend.studio.service import Studio
from backend.studio.preparation import Recipe
from backend.studio.source_local_video import register, raw_bytes
from backend.studio.source_groups import group_for
from test_prepared_submission import archive_bytes, rehash
from test_server_video_submission import require_ffmpeg

def test_local_video_submission(tmp_path):
    require_ffmpeg()
    path = tmp_path / "local.mp4"
    path.write_bytes(demo_video())
    session = MockSession("annotator-a","plants")
    authority = MockCatalog(tmp_path / "authority")
    with Studio(workspace_for(authority.root,session)) as studio:
        MockIntake(studio,session,authority)
        frames = studio.import_video(path,1)
        cache = TaxonomyCache(studio,session,authority)
        descriptor,snapshot = fixture_snapshot(session)
        cache.store(descriptor,snapshot)
        root = frames[1]
        studio.bind_project_taxonomy(cache,descriptor,root["id"],["PL-LEAF"])
        asset = studio.prepare_image(root["id"],0,Recipe(output=(128,128),fit="LETTERBOX"))
        studio.set_material_categories(cache,asset["id"],0,["PL-LEAF"])
        draft = studio.save(asset["id"],0,[{"id":"spot","categoryId":"PL-DAMAGE",
                    "points":[[5,5],[20,5],[20,20],[5,20]]}])
        approved = studio.approve_mock(asset["id"],draft["revision"])
        outbox = MockOutbox(studio,session,authority)
        with pytest.raises(ValueError):
            outbox.stage(asset["id"],approved["revision"])
        with pytest.raises(ValueError,match="consent"):
            register(studio,session,authority,asset["id"])
        source = register(studio,session,authority,asset["id"],confirmed=True)
        assert register(studio,session,authority,frames[0]["id"],confirmed=True) == source
        assert raw_bytes(authority,session,source) == path.read_bytes()
        server = authority.list_sources(session,media="VIDEO")[0]
        assert group_for(authority,session,source) == group_for(authority,session,server)
        job = outbox.stage(asset["id"],approved["revision"])
        with pytest.raises(ValueError,match="lease"):
            outbox.send(job["id"])
        authority.change_lease(session,source.task_id,0,"claim")
        raw = archive_bytes(studio,job)
        info = validate(raw,session,authority)
        assert info["sourceOrigin"] == "LOCAL_VIDEO"
        assert info["videoFrame"]["sourcePts"] == "16384"
        assert info["preparation"]
        with pytest.raises(ValueError):
            validate(rehash(raw,lambda m:m["videoFrame"].update(sourcePts="0")),session,authority)
        receipt = outbox.send(job["id"])
        assert outbox.send(job["id"]) == receipt
        review = MockReview(authority)
        assert review.preview("reviewer-plants",session.user_id,job["id"])[1] == raw
        assert review.decide("reviewer-plants",session.user_id,job["id"],receipt["receiptId"],"APPROVED","")["decision"] == "APPROVED"
    with pytest.raises(PermissionError):
        authority._source(MockSession("annotator-b","plants"),source.id,1)
    with transaction(authority.db) as db:
        assert db.execute("SELECT count(*) FROM mock_local_videos").fetchone()[0] == 1
