"""SARA-only desktop product: no legacy creation routes or visible selectors."""
from qt_worker_wait import worker_tick
import io,json
import numpy as np
import pytest
from PIL import Image
from PySide6.QtWidgets import QApplication,QInputDialog,QDialog,QPushButton
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt
from backend.studio.service import DesktopStudio
from backend.studio.preparation import Recipe
from desktop.app import StudioWindow
from desktop.rotation_preview_dialog import RotationPreviewDialog

def prepared(studio,tmp_path):
    y,x=np.indices((400,400))
    rgb=np.stack((30+x%160,40+y%150,50+(x+y)%140),axis=-1).astype(np.uint8)
    p=tmp_path/"source.png";Image.fromarray(rgb).save(p)
    raw=studio.import_file(p)
    a=studio.prepare_image(raw["id"],0,Recipe(crop=(100,120,128,128)))
    return raw,a,rgb

@pytest.mark.parametrize("op",["HFLIP","VFLIP","ROTATE_90_CW","ROTATE_180","ROTATE_270_CW"])
def test_desktop_service_legacy_orthogonal_rejected(tmp_path,op):
    with DesktopStudio(tmp_path/"work") as studio:
        _,a,_=prepared(studio,tmp_path)
        d=studio.save(a["id"],0,[{"id":"p","categoryId":"class-1","points":[[20,30],[50,30],[50,60],[20,60]]}])
        a=studio.approve_mock(a["id"],d["revision"])
        before={x["id"] for x in studio.list_assets()}
        with pytest.raises(ValueError,match="SARA_ONLY"):studio.augment(a["id"],a["revision"],op)
        with pytest.raises(ValueError,match="SARA_ONLY"):studio.augment_batch(a["id"],a["revision"],[op])
        assert {x["id"] for x in studio.list_assets()}==before

@pytest.mark.parametrize("op",["CROP","RESIZE","BRIGHTNESS","CONTRAST","GAMMA","SATURATION","GAUSSIAN_BLUR","GAUSSIAN_NOISE"])
def test_desktop_service_legacy_parameterized_rejected(tmp_path,op):
    with DesktopStudio(tmp_path/"work") as studio:
        _,a,_=prepared(studio,tmp_path)
        before={x["id"] for x in studio.list_assets()}
        with pytest.raises(ValueError,match="SARA_ONLY"):studio.augment_parameterized(a["id"],0,op,{})
        assert {x["id"] for x in studio.list_assets()}==before

def test_desktop_expanded_mode_rejected_in_every_entry(tmp_path):
    with DesktopStudio(tmp_path/"work") as studio:
        _,a,_=prepared(studio,tmp_path)
        before={x["id"] for x in studio.list_assets()}
        with pytest.raises(ValueError,match="SARA_ONLY"):studio.augment_parameterized(a["id"],0,"ROTATE_AFFINE",{"degrees":10,"photometric":[]},legacy_expanded=True)
        for fn in (studio.preview_rotation_profile,studio.preview_rotation_sample,studio.inspect_rotation_profile,studio.augment_rotation_profile):
            with pytest.raises(ValueError,match="SARA_ONLY"):fn(a["id"],0,"LIGHT",legacy_expanded=True)
        assert {x["id"] for x in studio.list_assets()}==before

def test_single_user_action_real_source_roi_and_no_legacy_controls(tmp_path,monkeypatch):
    pytest.importorskip("cv2")
    app=QApplication.instance() or QApplication([])
    studio=DesktopStudio(tmp_path/"work")
    raw,a,rgb=prepared(studio,tmp_path)
    window=StudioWindow(studio);window.show()
    try:
        window.load_asset(raw["id"])
        assert window._compact_action_caption(window.augment_btn)=="Source-Aware ROI Augmentation"
        assert "".join(window.augment_btn.text().split())=="Source-AwareROIAugmentation"
        assert not any(hasattr(window,n) for n in ("operation","batch_btn","extra_aug"))
        assert not window.augment_btn.isEnabled()
        window.load_asset(a["id"]);assert not window.augment_btn.isEnabled()
        window.canvas.objects=[{"id":"p","categoryId":"class-1","points":[[30,40],[55,35],[60,65],[30,65]]}]
        window.canvas.changed.emit();window.save();assert not window.augment_btn.isEnabled()
        window.approve();assert window.augment_btn.isEnabled()
        parent=window.asset
        monkeypatch.setattr(QInputDialog,"getItem",lambda *args: ("CUSTOM",True) if args[1]=="Source-Aware ROI Augmentation" else ("Только повороты",True))
        monkeypatch.setattr(QInputDialog,"getInt",lambda *args:(180,True))
        def accept(dialog):
            assert all(not v.pixmap().isNull() for v in dialog.views)
            return QDialog.DialogCode.Accepted
        monkeypatch.setattr(RotationPreviewDialog,"exec",accept)
        QTest.mouseClick(window.augment_btn,Qt.MouseButton.LeftButton)
        for _ in range(2000):
            app.processEvents()
            if window._job is None and window.asset["id"]!=parent["id"]:break
            worker_tick(10)
        assert window._job is None and window.asset["parentId"]==parent["id"]
        c=window.asset
        assert (c["width"],c["height"],c["status"])==(128,128,"DRAFT")
        np.testing.assert_array_equal(np.asarray(Image.open(io.BytesIO(studio.get_image(c["id"])))),np.rot90(rgb[120:248,100:228],2))
        np.testing.assert_allclose(c["objects"][0]["points"],[[128-x,128-y] for x,y in parent["objects"][0]["points"]])
        assert not window.augment_btn.isEnabled()
    finally:
        if window._job:window._job.wait(10000);app.processEvents()
        window.dirty=False;window.close()
