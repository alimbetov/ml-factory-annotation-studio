"""Local intake with explicit consent, durable raw registration and isolated task."""
import pytest
from PIL import Image

from backend.studio.db import transaction
from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for
from backend.studio.mock_intake import MockIntake
from backend.studio.mock_outbox import MockOutbox
from backend.studio.mock_review import MockReview
from backend.studio.mock_submission import validate
from backend.studio.project_taxonomy import TaxonomyCache, fixture_snapshot
from backend.studio.preparation import Recipe
from backend.studio.service import Studio
from backend.studio.source_local import register, raw_bytes
from backend.studio.source_groups import group_for
from test_prepared_submission import archive_bytes, rehash

def test_local_image_registration_submission(tmp_path):
    path = tmp_path / "private-path-example.png"
    Image.new("RGB", (64,64), (42,101,180)).save(path)
    session = MockSession("annotator-a","plants")
    authority = MockCatalog(tmp_path / "authority")
    with Studio(workspace_for(authority.root,session)) as studio:
        MockIntake(studio,session,authority)
        root = studio.import_file(path)
        cache = TaxonomyCache(studio,session,authority)
        descriptor, snapshot = fixture_snapshot(session)
        cache.store(descriptor,snapshot)
        studio.bind_project_taxonomy(cache,descriptor,root["id"],["PL-LEAF"])
        asset = studio.prepare_image(root["id"],0,Recipe(output=(128,128),fit="LETTERBOX"))
        studio.set_material_categories(cache,asset["id"],0,["PL-LEAF"])
        draft = studio.save(asset["id"],0,[{"id":"spot","categoryId":"PL-DAMAGE",
                     "points":[[5,5],[20,5],[20,20],[5,20]]}])
        approved = studio.approve_mock(asset["id"],draft["revision"])
        outbox = MockOutbox(studio,session,authority)
        with pytest.raises(ValueError, match="registered"):
            outbox.stage(asset["id"],approved["revision"])
        with pytest.raises(ValueError, match="consent"):
            register(studio,session,authority,asset["id"])
        source = register(studio,session,authority,asset["id"],confirmed=True)
        assert register(studio,session,authority,root["id"],confirmed=True) == source
        assert raw_bytes(authority,session,source) == path.read_bytes()
        assert source.name == "local-image.png"
        job = outbox.stage(asset["id"],approved["revision"])
        with pytest.raises(ValueError,match="lease"):
            outbox.send(job["id"])
        authority.change_lease(session,source.task_id,0,"claim")
        info = validate(archive_bytes(studio,job),session,authority)
        assert info["sourceOrigin"] == "LOCAL_IMAGE"
        assert info["sourceId"] == source.id
        assert info["groupId"] == group_for(authority,session,source)
        with pytest.raises(ValueError):
            validate(rehash(archive_bytes(studio,job),lambda m:m.update(sourceOrigin="SERVER_IMAGE")),session,authority)
        receipt = outbox.send(job["id"])
        assert outbox.send(job["id"]) == receipt
        assert MockReview(authority).preview("reviewer-plants",session.user_id,job["id"])[0] == receipt
    other = MockSession("annotator-b","plants")
    with pytest.raises(PermissionError):
        authority._source(other,source.id,1)
    with Studio(workspace_for(authority.root,other)) as studio:
        MockIntake(studio,other,authority)
        root = studio.import_file(path)
        other_source = register(studio,other,authority,root["id"],confirmed=True)
        assert other_source.id != source.id
        assert group_for(authority,other,other_source) == group_for(authority,session,source)
    with transaction(authority.db) as db:
        assert db.execute("SELECT count(*) FROM mock_local_images").fetchone()[0] == 2
