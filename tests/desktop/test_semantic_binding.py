"""Semantic binding, independent object classes, revision history and actual COCO mapping."""
import io
import json
import zipfile

import pytest

from backend.studio.db import transaction
from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for
from backend.studio.project_taxonomy import TaxonomyCache, fixture_snapshot
from backend.studio.semantic_binding import revision_binding
from backend.studio.semantic_export import export_semantic_revision
from backend.studio.service import Studio, ConflictError


def objects():
    return [
        {"id":"one","categoryId":"PL-HEALTHY","points":[[10,10],[40,10],[40,40],[10,40]]},
        {"id":"two","categoryId":"PL-DAMAGE","points":[[70,70],[100,70],[100,100],[70,100]]},
    ]


def test_semantic_revision_augmentation_export_and_restart(tmp_path):
    session = MockSession("annotator-a", "plants")
    authority = MockCatalog(tmp_path)
    workspace = workspace_for(tmp_path, session)
    descriptor, raw = fixture_snapshot(session)
    with Studio(workspace) as studio:
        cache = TaxonomyCache(studio, session, authority)
        cache.store(descriptor, raw)
        asset = studio.list_assets()[0]
        identifier = asset["id"]
        with pytest.raises(ValueError, match="foreign"):
            studio.bind_project_taxonomy(cache, descriptor, identifier, ["IN-SURFACE"])
        studio.bind_project_taxonomy(cache, descriptor, identifier, ["PL-LEAF"])
        assert {c["id"] for c in studio.taxonomy_for(identifier)} == {"PL-HEALTHY","PL-DAMAGE"}
        foreign = objects()
        foreign[0]["categoryId"] = "class-1"
        with pytest.raises(ValueError):
            studio.save(identifier, 0, foreign)
        assert studio.get_asset(identifier)["revision"] == 0
        draft = studio.save(identifier, 0, objects())
        approved = studio.approve_mock(identifier, draft["revision"])
        with pytest.raises(ValueError, match="legacy"):
            studio.export_bytes()
        with pytest.raises(ValueError, match="legacy"):
            studio.mock_submit()
        archive = export_semantic_revision(studio, identifier, approved["revision"])
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            coco = json.loads(z.read("instances.json"))
            meta = json.loads(z.read("metadata.json"))
            assert [a["category_id"] for a in coco["annotations"]] == [1,2]
            assert meta["materialClassification"]["categoryIds"] == ["PL-LEAF"]
            assert meta["taxonomySha256"] == descriptor.sha256
            assert z.read("taxonomy.json") == raw
            assert meta["serverAccepted"] is False
        child = studio.augment(identifier, approved["revision"], "HFLIP")
        assert [o["categoryId"] for o in child["objects"]] == ["PL-HEALTHY","PL-DAMAGE"]
        assert studio.material_binding(child["id"])["sha"] == descriptor.sha256
        assert studio.material_binding(child["id"])["material_json"] == "[]"
        changed = studio.set_material_categories(cache, identifier, approved["revision"], [])
        assert changed["status"] == "DRAFT" and changed["revision"] == approved["revision"]+1
        with transaction(studio.db_path) as db:
            assert json.loads(revision_binding(db, identifier, approved["revision"])["material_json"]) == ["PL-LEAF"]
            assert revision_binding(db, identifier, changed["revision"])["material_json"] == "[]"
        with pytest.raises(ValueError, match="approved"):
            export_semantic_revision(studio, identifier, approved["revision"])
        revised = objects()
        revised[1]["categoryId"] = "PL-HEALTHY"
        edited = studio.save(identifier, changed["revision"], revised)
        with pytest.raises(ConflictError):
            studio.save(identifier, changed["revision"], revised)
        assert edited["objects"][0]["categoryId"] == "PL-HEALTHY"
        with transaction(studio.db_path) as db:
            old = json.loads(db.execute("SELECT objects_json FROM annotation_revisions WHERE asset_id=? AND revision=?",
                (identifier, approved["revision"])).fetchone()[0])
            assert old[1]["categoryId"] == "PL-DAMAGE"
    with Studio(workspace) as studio:
        assert studio.material_binding(identifier)["sha"] == descriptor.sha256
        assert studio.get_asset(identifier)["objects"][1]["categoryId"] == "PL-HEALTHY"


def test_legacy_not_silently_mapped(tmp_path):
    session = MockSession("annotator-a", "plants")
    authority = MockCatalog(tmp_path)
    with Studio(workspace_for(tmp_path, session)) as studio:
        cache = TaxonomyCache(studio, session, authority)
        descriptor, raw = fixture_snapshot(session)
        cache.store(descriptor, raw)
        identifier = studio.list_assets()[0]["id"]
        legacy = objects()[:1]
        legacy[0]["categoryId"] = "class-1"
        studio.save(identifier, 0, legacy)
        with pytest.raises(ValueError, match="Legacy"):
            studio.bind_project_taxonomy(cache, descriptor, identifier, ["PL-LEAF"])
        assert studio.material_binding(identifier) is None
        assert studio.get_asset(identifier)["objects"][0]["categoryId"] == "class-1"
