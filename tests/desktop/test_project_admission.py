"""Project admission must survive reopening through the standalone launcher."""
import pytest

from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for
from backend.studio.mock_intake import MockIntake
from backend.studio.mock_qc import inspect_revision
from backend.studio.project_taxonomy import TaxonomyCache, fixture_snapshot
from backend.studio.service import Studio


def test_unbound_legacy_cannot_bypass_project_gate(tmp_path):
    session = MockSession("annotator-a", "plants")
    authority = MockCatalog(tmp_path)
    workspace = workspace_for(tmp_path, session)
    legacy = [{"id":"old","categoryId":"class-1","points":[[10,10],[40,10],[40,40],[10,40]]}]
    with Studio(workspace) as studio:
        old = studio.save("demo-image",0,legacy)
        approved = studio.approve_mock("demo-image",old["revision"])
        MockIntake(studio,session,authority)
        assert not inspect_revision(studio,"demo-image",approved["revision"])["preflightPassed"]
    with Studio(workspace) as studio:
        assert studio.is_project_workflow()
        assert studio.get_asset("demo-image") == approved
        with pytest.raises(ValueError,match="PROJECT_TAXONOMY_REQUIRED"):
            studio.save("demo-image",approved["revision"],legacy)
        with pytest.raises(ValueError,match="PROJECT_TAXONOMY_REQUIRED"):
            studio.augment("demo-image",approved["revision"],"HFLIP")
        with pytest.raises(ValueError,match="PROJECT_WORKFLOW"):
            studio.export_bytes()
        with pytest.raises(ValueError,match="PROJECT_WORKFLOW"):
            studio.mock_submit()
        with pytest.raises(PermissionError,match="scope mismatch"):
            studio.enable_project_workflow("industrial","annotator-a")


def test_unresolved_material_blocks_qc_and_approval(tmp_path):
    session = MockSession("annotator-a","plants")
    authority = MockCatalog(tmp_path)
    with Studio(workspace_for(tmp_path,session)) as studio:
        MockIntake(studio,session,authority)
        cache = TaxonomyCache(studio,session,authority)
        descriptor, raw = fixture_snapshot(session)
        cache.store(descriptor,raw)
        studio.bind_project_taxonomy(cache,descriptor,"demo-image",[])
        draft = studio.save("demo-image",0,[
            {"id":"one","categoryId":"PL-HEALTHY","points":[[10,10],[40,10],[40,40],[10,40]]}
        ])
        report = inspect_revision(studio,"demo-image",draft["revision"])
        assert not report["preflightPassed"]
        assert any("MATERIAL_CLASSIFICATION_REQUIRED" in detail for _,_,detail in report["checks"])
        with pytest.raises(ValueError,match="PROJECT_QC_BLOCKED"):
            studio.approve_mock("demo-image",draft["revision"])
        assert studio.get_asset("demo-image")["revision"] == draft["revision"]
        revised = studio.set_material_categories(cache,"demo-image",draft["revision"],["PL-LEAF"])
        assert inspect_revision(studio,"demo-image",revised["revision"])["preflightPassed"]
        assert studio.approve_mock("demo-image",revised["revision"])["status"] == "APPROVED"
