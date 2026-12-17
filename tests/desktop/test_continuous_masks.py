"""Stroke continuity/history and all-instance composite regression."""
import io
import numpy as np
import pytest
from PIL import Image
from PySide6.QtWidgets import QApplication
from pycocotools import mask as cm
from backend.studio.geometry import coco_stats, mask_from_array
from desktop.app import Canvas


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def canvas_image():
    stream=io.BytesIO()
    Image.new("RGB",(80,60)).save(stream,format="PNG")
    return stream.getvalue()


def test_stroke_continuity_and_one_undo(app):
    canvas=Canvas()
    canvas.set_asset(canvas_image(),[])
    canvas.brush_radius=3
    canvas.paint_stroke([[5,20],[65,20]])
    obj=canvas.objects[0]
    mask=cm.decode(coco_stats(obj,80,60)["rle"])
    assert mask[20,5:66].all()
    assert len(canvas._undo)==1
    canvas.set_overlay("MASK",0)
    canvas.paint_stroke([[25,20],[35,20]],erase=True)
    changed=cm.decode(coco_stats(canvas.objects[0],80,60)["rle"])
    assert not changed[20,25:36].any()
    canvas.undo()
    assert canvas.objects==[obj]
    canvas.undo()
    assert canvas.objects==[]


def test_composite_renders_two_disjoint_instances(app):
    masks=[]
    for x in (4,40):
        mask=np.zeros((60,80),dtype=np.uint8)
        mask[8:18,x:x+10]=1
        masks.append(mask)
    objects=[{"id":str(i),"categoryId":f"class-{i+1}","geometryType":"MASK",
              "maskRle":mask_from_array(mask,80,60)} for i,mask in enumerate(masks)]
    canvas=Canvas()
    canvas.set_asset(canvas_image(),objects)
    canvas.set_overlay("ALL_MASKS",0)
    assert canvas.mask_preview.pixelColor(7,10).alpha()>0
    assert canvas.mask_preview.pixelColor(43,10).alpha()>0
    assert canvas.mask_preview.pixelColor(25,30).alpha()==0

def test_noop_mask_stroke_preserves_redo_and_history(app):
    import copy
    canvas=Canvas()
    mask=np.zeros((60,80),dtype=np.uint8);mask[10:40,10:40]=1
    obj={"id":"m","categoryId":"class-1","geometryType":"MASK",
         "maskRle":mask_from_array(mask,80,60)}
    canvas.set_asset(canvas_image(),[obj])
    canvas.set_overlay("MASK",0)
    canvas.brush_radius=3
    canvas.paint_stroke([[20,20]],erase=True)
    canvas.undo()
    assert canvas.can_redo()
    before=copy.deepcopy((canvas.objects,canvas.mask_operation,canvas._undo,canvas._redo,canvas._pending_redo))
    changed=[]
    canvas.changed.connect(lambda:changed.append(True))
    canvas.paint_stroke([[20,20]])
    canvas.paint_stroke([[65,50]],erase=True)
    assert (canvas.objects,canvas.mask_operation,canvas._undo,canvas._redo,canvas._pending_redo)==before
    assert not changed and canvas.can_redo()
