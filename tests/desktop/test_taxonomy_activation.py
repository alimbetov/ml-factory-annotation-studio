"""Authority activation, exact historical rebind and frozen commit fencing."""
import json
import pytest

from backend.studio.db import transaction
from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for
from backend.studio.mock_intake import MockIntake
from backend.studio.mock_outbox import MockOutbox
from backend.studio.mock_review import MockReview
from backend.studio.project_taxonomy import TaxonomyAuthority, TaxonomyCache, snapshot_bytes
from backend.studio.semantic_binding import revision_binding
from backend.studio.service import Studio


def test_activation_conflict_and_historical_rebind(tmp_path):
    session = MockSession("annotator-a","plants")
    authority = MockCatalog(tmp_path)
    registry = TaxonomyAuthority(authority)
    admin = "taxonomy-admin-plants"
    row, (v1, raw) = registry.admin_current(admin)
    new = json.loads(raw)
    new["taxonomyVersion"] = "2.0.0"
    new["categories"][-1]["active"] = False
    candidate = snapshot_bytes(new)
    with pytest.raises(PermissionError):
        registry.activate(session.user_id, row["generation"], candidate)
    with pytest.raises(PermissionError):
        registry.activate("taxonomy-admin-industrial", row["generation"], candidate)
    with Studio(workspace_for(tmp_path,session)) as studio:
        source = authority.list_sources(session,media="IMAGE")[0]
        authority.change_lease(session,source.task_id,0,"claim")
        asset = MockIntake(studio,session,authority).receive(source)[0]
        cache = TaxonomyCache(studio,session,authority)
        cache.store(v1,raw)
        identifier = asset["id"]
        studio.bind_project_taxonomy(cache,v1,identifier,["PL-LEAF"])
        objects = [{"id":"first","categoryId":"PL-HEALTHY","points":[[10,10],[40,10],[40,40],[10,40]]},
                   {"id":"second","categoryId":"PL-DAMAGE","points":[[70,70],[100,70],[100,100],[70,100]]}]
        draft = studio.save(identifier,0,objects)
        approved = studio.approve_mock(identifier,draft["revision"])
        outbox = MockOutbox(studio,session,authority)
        accepted_job = outbox.stage(identifier,approved["revision"])
        accepted = outbox.send(accepted_job["id"])
        # Freeze another revision before activation.
        draft = studio.save(identifier,approved["revision"],objects)
        old = studio.approve_mock(identifier,draft["revision"])
        frozen = outbox.stage(identifier,old["revision"])
        activated = registry.activate(admin,row["generation"],candidate)
        assert activated["generation"] == row["generation"]+1
        with pytest.raises(ValueError,match="VERSION_CONFLICT"):
            registry.activate(admin,row["generation"],candidate)
        v2, raw2 = registry.current(session)
        cache.store(v2,raw2)
        assert registry.historical(session,v1.sha256) == (v1,raw)
        assert studio.material_binding(identifier)["sha"] == v1.sha256
        assert outbox.send(accepted_job["id"]) == accepted
        # Review reads historical authorised exact bytes, not newly active taxonomy.
        assert MockReview(authority).preview("reviewer-plants",session.user_id,accepted_job["id"])[0] == accepted
        with pytest.raises(ValueError,match="taxonomy changed"):
            outbox.send(frozen["id"])
        assert next(j for j in outbox.jobs() if j["id"] == frozen["id"])["error_code"] == "TAXONOMY_VERSION_CONFLICT"
        with pytest.raises(ValueError,match="mapping required"):
            studio.rebind_project_taxonomy(cache,v2,identifier,old["revision"],["PL-LEAF"],
                                         {"PL-HEALTHY":"PL-HEALTHY","PL-DAMAGE":"PL-DAMAGE"})
        migrated = studio.rebind_project_taxonomy(cache,v2,identifier,old["revision"],["PL-LEAF"],
                                         {"PL-HEALTHY":"PL-HEALTHY","PL-DAMAGE":"PL-HEALTHY"})
        assert migrated["revision"] == old["revision"]+1 and migrated["status"] == "DRAFT"
        assert [o["categoryId"] for o in migrated["objects"]] == ["PL-HEALTHY","PL-HEALTHY"]
        with transaction(studio.db_path) as db:
            assert revision_binding(db,identifier,old["revision"])["sha"] == v1.sha256
            assert revision_binding(db,identifier,migrated["revision"])["sha"] == v2.sha256
            old_objects = json.loads(db.execute("SELECT objects_json FROM annotation_revisions WHERE asset_id=? AND revision=?",
                                               (identifier,old["revision"])).fetchone()[0])
            assert old_objects[1]["categoryId"] == "PL-DAMAGE"
            assert db.execute("SELECT count(*) FROM taxonomy_rebind_events").fetchone()[0] == 1
        final = studio.approve_mock(identifier,migrated["revision"])
        fresh = outbox.stage(identifier,final["revision"])
        assert fresh["id"] != frozen["id"]
        assert outbox.send(fresh["id"])["status"] == "MOCK_ACCEPTED"
    assert TaxonomyAuthority(MockCatalog(tmp_path)).current(session)[0] == v2


def test_no_recycling_or_overwriting_taxonomy(tmp_path):
    authority = MockCatalog(tmp_path)
    registry = TaxonomyAuthority(authority)
    admin = "taxonomy-admin-plants"
    row, (_,raw) = registry.admin_current(admin)
    changed = json.loads(raw)
    changed["displayName"] = "Changed"
    with pytest.raises(ValueError,match="version conflict"):
        registry.activate(admin,row["generation"],snapshot_bytes(changed))
    changed["taxonomyVersion"] = "2"
    changed["categories"][-1]["cocoId"] = 10
    with pytest.raises(ValueError,match="identity cannot change"):
        registry.activate(admin,row["generation"],snapshot_bytes(changed))
    assert registry.admin_current(admin)[0] == row
