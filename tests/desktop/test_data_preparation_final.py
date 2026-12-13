import numpy as np
import pytest
from backend.studio.dimensionality import plan_tiles,projected_size,PROFILES
from backend.studio.mask_postprocessing import propose


def test_resize_advisory_content_not_canvas():
    assert PROFILES["640"]==(640,640)
    r=projected_size(4000,3000,640,480)
    assert r["sourceMinWidthForTarget"]==r["sourceMinHeightForTarget"]==50
    assert r["areaScale"]==pytest.approx(.0256)


@pytest.mark.parametrize("w,h",[(1600,1100),(1024,1024),(200,300),(641,513)])
def test_tiles_cover_edges(w,h):
    tiles=plan_tiles(w,h,512,128)
    covered=np.zeros((h,w),dtype=bool)
    assert len(set(tiles))==len(tiles)
    for t in tiles:
        assert t.x+t.width<=w and t.y+t.height<=h
        covered[t.y:t.y+t.height,t.x:t.x+t.width]=True
    assert covered.all()


def test_tile_limit():
    with pytest.raises(ValueError,match="count"):
        plan_tiles(4000,4000,512,511)


def mask():
    a=np.zeros((60,80),dtype=np.uint8)
    a[10:40,10:40]=1;a[20:22,20:22]=0;a[50,70]=1
    return a


@pytest.mark.parametrize("op",["OPEN","CLOSE","ERODE","DILATE","REMOVE_SMALL","FILL_SMALL_HOLES"])
def test_postprocess_preserves_input_and_reports(op):
    pytest.importorskip("cv2")
    a=mask();before=a.copy()
    out,r=propose(a,op,4 if op in ("REMOVE_SMALL","FILL_SMALL_HOLES") else 1)
    assert np.array_equal(a,before) and out.shape==a.shape
    assert r["reviewRequired"] and 0<=r["iou"]<=1
    assert r["after"]["area"]==r["before"]["area"]+r["addedPixels"]-r["removedPixels"]
    if op=="REMOVE_SMALL": assert out[50,70]==0 and out[20,20]==0
    if op=="FILL_SMALL_HOLES": assert out[20,20]==1 and out[0,0]==0 and out[50,70]==1


def test_empty_proposal_rejected():
    pytest.importorskip("cv2")
    a=np.zeros((20,20),dtype=np.uint8);a[10,10]=1
    with pytest.raises(ValueError):propose(a,"REMOVE_SMALL",1)


def test_postprocess_dialog_requires_fresh_preview_and_confirmation():
    pytest.importorskip("cv2")
    from PySide6.QtWidgets import QApplication,QDialogButtonBox
    from desktop.mask_postprocess_dialog import MaskPostprocessDialog
    app=QApplication.instance() or QApplication([])
    d=MaskPostprocessDialog(mask())
    ok=d.buttons.button(QDialogButtonBox.StandardButton.Ok)
    assert not ok.isEnabled()
    d.preview();assert d.result is not None and not ok.isEnabled()
    d.confirm.setChecked(True);assert ok.isEnabled()
    d.value.setValue(2);assert d.result is None and not ok.isEnabled()
    d.close()
