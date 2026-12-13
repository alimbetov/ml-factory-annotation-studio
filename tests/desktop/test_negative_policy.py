"""Negative is an explicit policy-authorised annotation, never an empty draft."""
import io
import json
import zipfile
import pytest
from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for
from backend.studio.mock_intake import MockIntake
from backend.studio.mock_outbox import MockOutbox
from backend.studio.mock_qc import inspect_revision
from backend.studio.project_taxonomy import TaxonomyAuthority, TaxonomyCache, snapshot_bytes
from backend.studio.service import Studio


def test_negative_policy_and_wire_roundtrip(tmp_path):
    authority = MockCatalog(tmp_path)
    session = MockSession("annotator-a","plants")
    registry = TaxonomyAuthority(authority)
    admin = "taxonomy-admin-plants"
    row,(old,raw) = registry.admin_current(admin)
    with Studio(workspace_for(tmp_path,session)) as studio:
        intake = MockIntake(studio,session,authority)
        source = authority.list_sources(session,media="IMAGE")[0]
        authority.change_lease(session,source.task_id,0,"claim")
        asset = intake.receive(source)[0]
        identifier = asset["id"]
        cache = TaxonomyCache(studio,session,authority)
        cache.store(old,raw)
        studio.bind_project_taxonomy(cache,old,identifier,["PL-LEAF"])
        with pytest.raises(ValueError,match="IMAGE_DISPOSITION_BLOCKED"):
            studio.mark_negative(identifier,0)
        empty = studio.save(identifier,0,[])
        assert empty["imageDisposition"] == "UNLABELED"
        assert not inspect_revision(studio,identifier,empty["revision"])["preflightPassed"]
        with pytest.raises(ValueError):
            studio.approve_mock(identifier,empty["revision"])
        candidate = json.loads(raw)
        candidate["taxonomyVersion"] = "2.0.0"
        candidate["materialRules"] = {"minCategories":1,"maxCategories":1,"negativeAllowed":True}
        registry.activate(admin,row["generation"],snapshot_bytes(candidate))
        current,current_raw = registry.current(session)
        cache.store(current,current_raw)
        changed = studio.rebind_project_taxonomy(cache,current,identifier,empty["revision"],["PL-LEAF"],{})
        assert changed["imageDisposition"] == "UNLABELED"
        negative = studio.mark_negative(identifier,changed["revision"])
        assert negative["imageDisposition"] == "NEGATIVE" and negative["objects"] == []
        assert inspect_revision(studio,identifier,negative["revision"])["preflightPassed"]
        approved = studio.approve_mock(identifier,negative["revision"])
        outbox = MockOutbox(studio,session,authority)
        job = outbox.stage(identifier,approved["revision"])
        preview = outbox.preview(job["id"])
        assert preview["documents"]["annotation.json"]["imageDisposition"] == "NEGATIVE"
        assert preview["documents"]["annotation.json"]["instances"] == []
        assert preview["documents"]["instances.coco.json"]["annotations"] == []
        assert len(preview["documents"]["instances.coco.json"]["images"]) == 1
        assert outbox.send(job["id"])["status"] == "MOCK_ACCEPTED"
        with pytest.raises(ValueError,match="Negative augmentation"):
            studio.augment(identifier,approved["revision"],"HFLIP")
        # An empty subsequent save is not another explicit negative decision.
        cleared = studio.save(identifier,approved["revision"],[])
        assert cleared["imageDisposition"] == "UNLABELED"
        assert not inspect_revision(studio,identifier,cleared["revision"])["preflightPassed"]


def test_material_cardinality_strict_at_approval(tmp_path):
    authority = MockCatalog(tmp_path)
    session = MockSession("annotator-a","plants")
    registry = TaxonomyAuthority(authority)
    admin = "taxonomy-admin-plants"
    row,(_,raw) = registry.admin_current(admin)
    snapshot = json.loads(raw)
    snapshot["taxonomyVersion"] = "2.0.0"
    second = dict(snapshot["categories"][1],categoryId="PL-STEM",code="PL-STEM",name="Стебель")
    snapshot["categories"].append(second)
    snapshot["materialRules"] = {"minCategories":2,"maxCategories":2,"negativeAllowed":False}
    registry.activate(admin,row["generation"],snapshot_bytes(snapshot))
    d,data = registry.current(session)
    with Studio(workspace_for(tmp_path,session)) as studio:
        MockIntake(studio,session,authority)
        cache = TaxonomyCache(studio,session,authority)
        cache.store(d,data)
        studio.bind_project_taxonomy(cache,d,"demo-image",["PL-LEAF"])
        saved = studio.save("demo-image",0,[{"id":"a","categoryId":"PL-HEALTHY","points":[[10,10],[40,10],[40,40],[10,40]]}])
        assert not inspect_revision(studio,"demo-image",saved["revision"])["preflightPassed"]
        with pytest.raises(ValueError,match="PROJECT_QC_BLOCKED"):
            studio.approve_mock("demo-image",saved["revision"])
        revised = studio.set_material_categories(cache,"demo-image",saved["revision"],["PL-LEAF","PL-STEM"])
        assert inspect_revision(studio,"demo-image",revised["revision"])["preflightPassed"]
        assert studio.approve_mock("demo-image",revised["revision"])["status"] == "APPROVED"
