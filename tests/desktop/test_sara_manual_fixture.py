"""Seed real MOCK admission states and qualify SARA generation on the disposable data."""
import io
import numpy as np
import pytest
from PIL import Image
from pycocotools import mask as coco_mask
from backend.studio.geometry import coco_stats

from backend.studio.mock_catalog import open_mock_catalog, workspace_for
from backend.studio.mock_outbox import MockOutbox
from backend.studio.service import DesktopStudio
from scripts.seed_sara_mock import seed


def test_sara_manual_fixture(tmp_path):
    root = tmp_path / "fresh"
    report = seed(root)
    assert report["synthetic"] and not report["humanAcceptance"]
    assert len(report["cases"]) == 3
    assert report["generatedAugmentations"] == 0
    marker = (root / "sara-smoke-fixtures.json").read_bytes()
    with pytest.raises(FileExistsError):
        seed(root)
    assert (root / "sara-smoke-fixtures.json").read_bytes() == marker
    authority = open_mock_catalog(root, {})
    session = authority.session("annotator-b", "plants")
    ready, edge, pending = report["cases"]
    with DesktopStudio(workspace_for(root, session)) as studio:
        MockOutbox(studio, session, authority)
        assert not any(a["kind"] == "AUGMENTED_IMAGE" for a in studio.list_assets())
        for case in report["cases"]:
            base = studio.get_asset(case["assetId"])
            assert base["status"] == "APPROVED" and base["operation"] == "PREPARE"
            assert (base["width"], base["height"]) == (512,512) and len(base["objects"]) == 2
        with pytest.raises(ValueError, match="PENDING_REVIEW"):
            studio.inspect_rotation_profile(pending["assetId"], pending["revision"], "LIGHT")
        original_bytes = studio.get_image(ready["sourceAssetId"])
        base_bytes = studio.get_image(ready["assetId"])
        base = studio.get_asset(ready["assetId"])
        plan = studio.inspect_rotation_profile(ready["assetId"], ready["revision"], "LIGHT")
        assert plan["report"]["admitted"] == 3
        angles = [row["parameters"]["degrees"] for row in plan["report"]["entries"]
                  if row["status"] == "ADMITTED"]
        assert angles == [90, 180, 270]
        children = studio.augment_rotation_profile(ready["assetId"], ready["revision"], "LIGHT",
                                                   confirmation_token=plan["confirmationToken"])
        assert len(children) == 3
        assert all((c["width"], c["height"], c["status"]) == (512,512,"DRAFT") for c in children)
        assert all(len(c["objects"]) == 2 and c["parentId"] == ready["assetId"] for c in children)
        with Image.open(io.BytesIO(original_bytes)) as source, Image.open(io.BytesIO(base_bytes)) as roi:
            base_pixels = np.asarray(roi).copy()
            np.testing.assert_array_equal(base_pixels, np.asarray(source)[256:768,256:768])
        for angle, child in zip(angles, children, strict=True):
            with Image.open(io.BytesIO(studio.get_image(child["id"]))) as image:
                np.testing.assert_array_equal(np.asarray(image), np.rot90(base_pixels, angle//90))
            source_masks = {o["categoryId"]: coco_mask.decode(coco_stats(o,512,512)["rle"])
                            for o in base["objects"]}
            child_masks = {o["categoryId"]: coco_mask.decode(coco_stats(o,512,512)["rle"])
                           for o in child["objects"]}
            assert child_masks.keys() == source_masks.keys()
            for category, mask in source_masks.items():
                np.testing.assert_array_equal(child_masks[category], np.rot90(mask, angle//90))
        assert studio.get_image(ready["sourceAssetId"]) == original_bytes
        assert studio.get_image(ready["assetId"]) == base_bytes
        repeat = studio.inspect_rotation_profile(ready["assetId"], ready["revision"], "LIGHT")
        assert repeat["report"]["admitted"] == 0 and repeat["report"]["duplicates"] == 3
        assert len([a for a in studio.list_assets() if a["kind"]=="AUGMENTED_IMAGE"]) == 3
        plan = studio.inspect_rotation_profile(edge["assetId"], edge["revision"], "CUSTOM", step=45)
        assert plan["report"]["unsafe"] > 0
        assert any(row["status"] == "UNSAFE" and "SARA_SOURCE_OUT_OF_BOUNDS" in row["reason"]
                   for row in plan["report"]["entries"])


def test_local_mock_sara_without_review_preserves_exchange_gate(tmp_path):
    """Actual ClientWindow toggle, generation, and fail-closed publication."""
    from PySide6.QtWidgets import QApplication, QDialog, QInputDialog
    from PySide6.QtCore import Qt
    from desktop.client_shell import ClientWindow
    from desktop.rotation_preview_dialog import RotationPreviewDialog
    from backend.studio.preparation import Recipe
    from backend.studio.project_taxonomy import TaxonomyAuthority, TaxonomyCache
    import time
    root=tmp_path/"local"
    fixture=seed(root)
    authority=open_mock_catalog(root,{})
    session=authority.session("annotator-b","plants")
    pending=fixture["cases"][2]
    app=QApplication.instance() or QApplication([])
    from unittest.mock import patch
    with DesktopStudio(workspace_for(root,session)) as studio:
        window=ClientWindow(studio,session,authority)
        try:
            # Same original, new ROI; no submission exists for this revision.
            cache=TaxonomyCache(studio,session,authority)
            descriptor,raw=TaxonomyAuthority(authority).current(session)
            cache.store(descriptor,raw)
            base=studio.prepare_image(pending["sourceAssetId"],0,Recipe(crop=(240,240,512,512)))
            studio.set_material_categories(cache,base["id"],0,["PL-LEAF"])
            objects=[{"id":"spot","categoryId":"PL-DAMAGE","points":[[291,316],[356,316],[356,406],[291,406]]}]
            draft=studio.save(base["id"],0,objects)
            base=studio.approve_mock(base["id"],draft["revision"])
            before=studio.get_image(base["id"])
            window.open_page(window.editor_page);window.load_asset(base["id"])
            window.show();app.processEvents()
            assert not window.augment_btn.isEnabled()
            with pytest.raises(ValueError,match="NOT_SUBMITTED"):
                studio.inspect_rotation_profile(base["id"],base["revision"],"LIGHT")
            window.local_sara_toggle.setChecked(True)
            assert window.augment_btn.isEnabled()
            assert "Локальный MOCK" in window.team_review_status.text()
            errors=[]
            with patch.object(window,"show_error",lambda exc:errors.append(str(exc))), \
                 patch.object(QInputDialog,"getItem",side_effect=lambda *args:("LIGHT",True) if args[1]=="Source-Aware ROI Augmentation" else ("Только повороты",True)), \
                 patch.object(RotationPreviewDialog,"exec",return_value=QDialog.DialogCode.Accepted):
                window.augment_btn.click()
                until=time.monotonic()+60
                while time.monotonic()<until and not errors:
                    # Process queued Qt callbacks on the GUI thread, explicitly
                    # releasing the Python GIL so the Python worker can progress.
                    app.processEvents()
                    if window._job is None and window.asset["id"]!=base["id"]:break
                    time.sleep(.02)
                app.processEvents()
                job=window._job
                assert not errors and job is None and window.asset["id"]!=base["id"], (
                    f"SARA did not complete: errors={errors}, "
                    f"phase={job.label if job else None}, "
                    f"running={job.isRunning() if job else False}, "
                    f"worker_error={job.error if job else None}, "
                    f"status={window.status.text()}")

            children=[a for a in studio.list_assets() if a["parentId"]==base["id"]]
            assert len(children)==3 and all((a["width"],a["height"],a["status"])==(512,512,"DRAFT") for a in children)
            assert studio.get_image(base["id"])==before
            # Neither the old pending base nor the new unsubmitted base is authorized.
            from backend.studio.db import transaction
            with transaction(studio.db_path) as db:
                with pytest.raises(ValueError,match="NOT_SUBMITTED"):
                    window.outbox.require_sara_approval(db,base["id"],base["revision"])
                with pytest.raises(ValueError,match="PENDING_REVIEW"):
                    window.outbox.require_sara_approval(db,pending["assetId"],pending["revision"])
            child=children[0]
            child=studio.set_material_categories(cache,child["id"],child["revision"],["PL-LEAF"])
            approved=studio.approve_mock(child["id"],child["revision"],coverage_confirmed=True)
            from backend.studio.sara_exchange import collect_exchange
            with transaction(studio.db_path) as db:
                with pytest.raises(ValueError,match="SARA_BASE_RECEIPT_REQUIRED"):
                    collect_exchange(db,studio._asset(db,child["id"]),strict=True)
            window.load_asset(base["id"])
            window.local_sara_toggle.setChecked(False)
            assert not window.augment_btn.isEnabled()
            with pytest.raises(ValueError,match="NOT_SUBMITTED"):
                studio.inspect_rotation_profile(base["id"],base["revision"],"LIGHT")
        finally:
            if window._job is not None:
                window._job.control.cancel();window._job.wait(10000);app.processEvents()
            window.dirty=False;window.close();window.deleteLater();app.processEvents()


def test_discard_derivative_ui_and_regeneration(tmp_path,monkeypatch):
    from PySide6.QtWidgets import QApplication,QMessageBox
    from desktop.client_shell import ClientWindow
    from backend.studio.db import transaction
    root=tmp_path/"discard"
    report=seed(root)
    authority=open_mock_catalog(root,{})
    session=authority.session("annotator-b","plants")
    ready=report["cases"][0]
    app=QApplication.instance() or QApplication([])
    with DesktopStudio(workspace_for(root,session)) as studio:
        window=ClientWindow(studio,session,authority)
        try:
            base=studio.get_asset(ready["assetId"])
            root_bytes=studio.get_image(ready["sourceAssetId"])
            base_bytes=studio.get_image(base["id"])
            plan=studio.inspect_rotation_profile(base["id"],base["revision"],"LIGHT")
            children=studio.augment_rotation_profile(base["id"],base["revision"],"LIGHT",
                        confirmation_token=plan["confirmationToken"])
            target,sibling,approved=children
            from backend.studio.project_taxonomy import TaxonomyCache,TaxonomyAuthority
            cache=TaxonomyCache(studio,session,authority)
            descriptor,raw=TaxonomyAuthority(authority).current(session)
            cache.store(descriptor,raw)
            approved=studio.set_material_categories(cache,approved["id"],approved["revision"],["PL-LEAF"])
            approved=studio.approve_mock(approved["id"],approved["revision"],coverage_confirmed=True)
            window.open_page(window.editor_page)
            window.load_asset(base["id"]);window.show();app.processEvents()
            assert not window.discard_derivative_btn.isEnabled()
            with pytest.raises(ValueError):studio.discard_derivative(base["id"],base["revision"])
            window.load_asset(approved["id"]);assert not window.discard_derivative_btn.isEnabled()
            with pytest.raises(ValueError):studio.discard_derivative(approved["id"],approved["revision"])
            window.load_asset(target["id"]);assert window.discard_derivative_btn.isEnabled()
            monkeypatch.setattr(QMessageBox,"question",lambda *args:QMessageBox.StandardButton.No)
            window.discard_derivative_btn.click()
            assert studio.get_asset(target["id"])["id"]==target["id"]
            monkeypatch.setattr(QMessageBox,"question",lambda *args:QMessageBox.StandardButton.Yes)
            window.discard_derivative_btn.click()
            assert window.asset["id"]==base["id"]
            assert target["id"] not in {a["id"] for a in studio.list_assets()}
            assert studio.get_asset(sibling["id"])["id"]==sibling["id"]
            with pytest.raises(ValueError,match="удалено"):studio.get_asset(target["id"])
            with transaction(studio.db_path) as db:
                assert db.execute("SELECT 1 FROM assets WHERE id=?",(target["id"],)).fetchone()
                assert db.execute("SELECT revision FROM discarded_derivatives WHERE asset_id=?",(target["id"],)).fetchone()[0]==target["revision"]
            assert studio.get_image(base["id"])==base_bytes and studio.get_image(ready["sourceAssetId"])==root_bytes
            repeat=studio.inspect_rotation_profile(base["id"],base["revision"],"LIGHT")
            assert repeat["report"]["admitted"]==1 and repeat["report"]["duplicates"]==2
            generated=studio.augment_rotation_profile(base["id"],base["revision"],"LIGHT",confirmation_token=repeat["confirmationToken"])
            assert len(generated)==1 and generated[0]["id"]!=target["id"]
        finally:
            window.dirty=False;window.close();window.deleteLater();app.processEvents()
    with DesktopStudio(workspace_for(root,session)) as studio:
        assert target["id"] not in {a["id"] for a in studio.list_assets()}
