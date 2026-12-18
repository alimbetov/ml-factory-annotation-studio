import numpy as np
import pytest
from backend.studio.instance_separation import separate
from backend.studio.mask_postprocessing import propose
from backend.studio.geometry import mask_from_array
from backend.studio.service import Studio

def fixture():
    a=np.zeros((80,100),dtype=np.uint8);a[15:65,10:90]=1
    rgb=np.zeros((80,100,3),dtype=np.uint8);rgb[a==1]=(100,180,60)
    return rgb,a

def test_lossless_partition():
    pytest.importorskip("cv2")
    rgb,a=fixture()
    parts,report=separate(rgb,a,((25,40),(75,40)))
    assert np.array_equal(np.sum(parts,axis=0),a)
    assert parts[0][40,25] and parts[1][40,75]
    assert report["unionIoU"]==1 and report["overlapPixels"]==0

def test_unseeded_component_rejected():
    pytest.importorskip("cv2")
    rgb,a=fixture();a[2:4,2:4]=1
    with pytest.raises(ValueError,match="component"):
        separate(rgb,a,((25,40),(75,40)))

def test_saved_operation_evidence_atomic(tmp_path):
    pytest.importorskip("cv2")
    from backend.studio.db import transaction
    import sqlite3
    with Studio(tmp_path/"work") as studio:
        identity,_=studio.segmentation_input("demo-image")
        w,h=identity.width,identity.height
        a=np.zeros((h,w),dtype=np.uint8);a[10:40,10:40]=1;a[50,50]=1
        source={"id":"one","categoryId":"class-1","geometryType":"MASK","maskRle":mask_from_array(a,w,h)}
        studio.save(identity.asset_id,0,[source])
        changed,report=propose(a,"REMOVE_SMALL",1)
        obj=dict(source,maskRle=mask_from_array(changed,w,h))
        e={"operation":"REMOVE_SMALL","parameters":{"value":1},"sourceId":"one","outputs":[obj]}
        with pytest.raises(ValueError,match="replay"):
            studio.save(identity.asset_id,1,[source],mask_operation=dict(e,outputs=[source]))
        assert studio.get_asset(identity.asset_id)["revision"]==1
        studio.save(identity.asset_id,1,[obj],mask_operation=e)
        saved=studio.mask_operation_evidence(identity.asset_id,2)
        assert len(saved)==1 and saved[0]["report"]["removedPixels"]==1
        with pytest.raises(sqlite3.IntegrityError,match="Immutable"):
            with transaction(studio.db_path,write=True) as db:db.execute("DELETE FROM mask_operation_events")
    with Studio(tmp_path/"work") as studio:
        assert studio.mask_operation_evidence("demo-image",2)==saved

def test_canvas_operation_undo_redo():
    from PySide6.QtWidgets import QApplication
    from desktop.app import Canvas
    from backend.studio.db import demo_png
    app=QApplication.instance() or QApplication([])
    canvas=Canvas();canvas.set_asset(demo_png(),[])
    try:
        w,h=canvas.image.width(),canvas.image.height()
        mask=np.zeros((h,w),dtype=np.uint8)
        mask[10:40,10:40]=1
        obj={"id":"sample","categoryId":"class-1","geometryType":"MASK",
             "maskRle":mask_from_array(mask,w,h)}
        event={"operation":"OPEN","parameters":{"value":1},
               "sourceId":"sample","outputs":[obj]}
        assert canvas._commit_draft([obj],mask_operation=event,replace_mask=True)
        assert canvas.objects==[obj] and canvas.mask_operation==event
        assert len(canvas._undo)==1
        canvas.undo()
        assert canvas.objects==[] and canvas.mask_operation is None
        canvas.redo()
        assert canvas.objects==[obj] and canvas.mask_operation==event
        canvas.set_asset(demo_png(),[])
        assert canvas.mask_operation is None
    finally:
        canvas.close()


def test_interactive_seeds_preview_and_invalidate():
    pytest.importorskip("cv2")
    from PySide6.QtWidgets import QApplication,QDialogButtonBox
    from PySide6.QtCore import Qt,QPoint
    from PySide6.QtTest import QTest
    from desktop.instance_separation_dialog import InstanceSeparationDialog
    app=QApplication.instance() or QApplication([])
    rgb,a=fixture()
    dialog=InstanceSeparationDialog(rgb,a)
    dialog.show();app.processEvents()
    try:
        canvas=dialog.canvas;r=canvas.rect_image()
        for x,y in ((25,40),(75,40)):
            QTest.mouseClick(canvas,Qt.MouseButton.LeftButton,pos=QPoint(round(r.x()+(x+.5)*r.width()/100),round(r.y()+(y+.5)*r.height()/80)))
        assert len(canvas.seeds)==2
        dialog.preview()
        assert dialog.result is not None
        ok=dialog.buttons.button(QDialogButtonBox.StandardButton.Ok)
        assert not ok.isEnabled()
        dialog.confirm.setChecked(True);assert ok.isEnabled()
        canvas.undo_seed()
        assert dialog.result is None and not ok.isEnabled()
    finally:dialog.close()


def test_split_saved_evidence_preserves_all_pixels(tmp_path):
    pytest.importorskip("cv2")
    import io
    from PIL import Image
    from pycocotools import mask as cm
    from backend.studio.geometry import coco_stats
    rgb,a=fixture()
    file=tmp_path/"source.png";Image.fromarray(rgb).save(file)
    with Studio(tmp_path/"work") as studio:
        asset=studio.import_file(file);identifier=asset["id"]
        source={"id":"original","categoryId":"class-1","geometryType":"MASK","maskRle":mask_from_array(a,100,80)}
        studio.save(identifier,0,[source])
        parts,report=separate(rgb,a,((25,40),(75,40)))
        children=[dict(source,id=f"child-{i}",maskRle=mask_from_array(p,100,80)) for i,p in enumerate(parts)]
        event={"operation":"SEPARATE","parameters":{"seeds":[[25,40],[75,40]]},"sourceId":"original","outputs":children}
        saved=studio.save(identifier,1,children,mask_operation=event)
        assert saved["status"]=="DRAFT"
        masks=[cm.decode(coco_stats(o,100,80)["rle"]) for o in saved["objects"]]
        assert np.array_equal(np.sum(masks,axis=0),a)
        evidence=studio.mask_operation_evidence(identifier,2)[0]
        assert evidence["report"]["overlapPixels"]==0 and evidence["report"]["unionIoU"]==1
