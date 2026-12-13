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


def test_tile_batch_exact_lineage_and_atomic_rollback(tmp_path,monkeypatch):
    import json
    from backend.studio.service import Studio,ConflictError
    from backend.studio.db import transaction
    from backend.studio.preparation import Recipe,render
    import backend.studio.service as service
    with Studio(tmp_path/"tiles") as studio:
        original=studio.get_image("demo-image")
        parent=studio.get_asset("demo-image")
        plan=plan_tiles(parent["width"],parent["height"],512,128)
        before=len(studio.list_assets())
        actual=service.inherit_binding
        calls=[]
        def fail_second(db,parent_id,child_id):
            calls.append(child_id)
            if len(calls)==2:raise RuntimeError("injected transaction failure")
            return actual(db,parent_id,child_id)
        monkeypatch.setattr(service,"inherit_binding",fail_second)
        with pytest.raises(RuntimeError,match="injected"):
            studio.prepare_tiles("demo-image",0,512,128)
        assert len(studio.list_assets())==before
        monkeypatch.setattr(service,"inherit_binding",actual)
        children=studio.prepare_tiles("demo-image",0,512,128)
        assert len(children)==len(plan)
        assert studio.get_image("demo-image")==original
        for child,tile in zip(children,plan):
            assert child["revision"]==0 and child["groupId"]==parent["groupId"]
            data,_,meta=render(original,Recipe(crop=tile.crop))
            assert studio.get_image(child["id"])==data
            with transaction(studio.db_path) as db:
                row=db.execute("SELECT recipe_json FROM preparation_recipes WHERE asset_id=?",(child["id"],)).fetchone()
                assert json.loads(row[0])==json.loads(json.dumps(meta))
        assert len(studio.list_assets())==before+len(plan)
        with pytest.raises(ConflictError):
            studio.prepare_tiles("demo-image",1,512,128)


def test_tile_cancel_before_publish(tmp_path):
    from backend.studio.service import Studio
    with Studio(tmp_path/"cancel") as studio:
        before=len(studio.list_assets())
        def cancel():raise RuntimeError("cancelled")
        with pytest.raises(RuntimeError,match="cancelled"):
            studio.prepare_tiles("demo-image",0,512,128,before_commit=cancel)
        assert len(studio.list_assets())==before
