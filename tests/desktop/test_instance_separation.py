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
    canvas._remember();canvas.objects=[{"id":"sample"}];canvas.mask_operation={"operation":"OPEN"}
    canvas.undo();assert canvas.objects==[] and canvas.mask_operation is None
    canvas.redo();assert canvas.objects==[{"id":"sample"}] and canvas.mask_operation=={"operation":"OPEN"}
    canvas.set_asset(demo_png(),[]);assert canvas.mask_operation is None
