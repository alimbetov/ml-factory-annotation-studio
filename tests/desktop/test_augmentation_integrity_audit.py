"""Actual Studio and independent COCO decoding with asymmetric synthetic source."""
from qt_worker_wait import worker_tick
import io,json,zipfile
import numpy as np
import pytest
from PIL import Image
from pycocotools.coco import COCO
from backend.studio.service import Studio,ConflictError
from backend.studio.geometry import mask_from_array
from backend.studio.images import digest

ORTHO={"HFLIP":lambda a:a[:,::-1],"VFLIP":lambda a:a[::-1],
       "ROTATE_90_CW":lambda a:np.rot90(a,-1),"ROTATE_180":lambda a:np.rot90(a,2),
       "ROTATE_270_CW":lambda a:np.rot90(a,1)}
EXTRA={"RESIZE":{"width":128,"height":96},"CROP":{"x":8,"y":4,"width":48,"height":40,"minVisibleFraction":.5},
       "BRIGHTNESS":{"factor":1.2},"CONTRAST":{"factor":1.2},"GAMMA":{"factor":1.2},
       "SATURATION":{"factor":1.2},"GAUSSIAN_BLUR":{"factor":1},"GAUSSIAN_NOISE":{"sigma":3,"seed":17}}
def source(studio,tmp_path):
    w,h=64,48
    a=np.zeros((h,w),np.uint8);a[8:26,10:22]=1
    b=np.zeros_like(a);b[20:39,30:50]=1;b[25:30,35:40]=0;b[4:6,52:54]=1
    rgb=np.zeros((h,w,3),np.uint8);rgb[a==1]=(220,20,10);rgb[b==1]=(10,220,20)
    path=tmp_path/"fixture.png";Image.fromarray(rgb).save(path)
    root=studio.import_file(path)
    objects=[{"id":"polygon","categoryId":"class-1","points":[[10,8],[22,8],[22,26],[10,26]]},
             {"id":"rle","categoryId":"class-2","geometryType":"MASK","maskRle":mask_from_array(b,w,h)}]
    return root,objects,a,b,rgb

def approve(studio,root,objects):
    d=studio.save(root["id"],root["revision"],objects)
    return studio.approve_mock(root["id"],d["revision"])

def augment(studio,a,op):
    return studio.augment(a["id"],a["revision"],op) if op in ORTHO else studio.augment_parameterized(a["id"],a["revision"],op,EXTRA[op])

@pytest.mark.parametrize("op",[*ORTHO,*EXTRA])
def test_all_operations_export_independent_consumer(tmp_path,op):
    with Studio(tmp_path/"work") as studio:
        root,objects,a,b,rgb=source(studio,tmp_path)
        original=studio.get_image(root["id"])
        parent=approve(studio,root,objects)
        child=augment(studio,parent,op)
        assert child["status"]=="DRAFT" and child["groupId"]==parent["groupId"]
        assert [o["id"] for o in child["objects"]]==["polygon","rle"]
        if op in ORTHO:expected=[ORTHO[op](m) for m in (a,b)]
        elif op=="RESIZE":expected=[m.repeat(2,0).repeat(2,1) for m in (a,b)]
        elif op=="CROP":expected=[m[4:44,8:56] for m in (a,b)]
        else:expected=[a,b]
        with Image.open(io.BytesIO(studio.get_image(child["id"]))) as im:actual=np.array(im.convert("RGB"))
        if op in ORTHO:np.testing.assert_array_equal(actual,ORTHO[op](rgb))
        if op=="CROP":np.testing.assert_array_equal(actual,rgb[4:44,8:56])
        assert actual.shape[:2]==expected[0].shape
        studio.approve_mock(child["id"],child["revision"])
        assert studio.get_image(parent["id"])==original
    with Studio(tmp_path/"work") as studio:
        with zipfile.ZipFile(io.BytesIO(studio.export_bytes())) as z:
            api=COCO();api.dataset=json.loads(z.read("instances.json"));api.createIndex()
            row=next(i for i in api.imgs.values() if i["file_name"]=="images/"+child["id"]+".png")
            anns=sorted(api.loadAnns(api.getAnnIds(imgIds=[row["id"]])),key=lambda x:x["category_id"])
            assert [x["category_id"] for x in anns]==[1,2]
            for ann,mask in zip(anns,expected):
                np.testing.assert_array_equal(api.annToMask(ann),mask)
                yy,xx=np.where(mask)
                assert ann["area"]==int(mask.sum())
                assert ann["bbox"]==[int(xx.min()),int(yy.min()),int(xx.max()-xx.min()+1),int(yy.max()-yy.min()+1)]
            prov=json.loads(z.read("provenance/"+child["id"]+".json"))
            assert prov["parentAnnotationRevision"]==parent["revision"] and prov["split"]=="TRAIN"
            assert prov["imageSha256"]==digest(z.read(row["file_name"]))

def test_stale_transitive_excluded_from_new_export(tmp_path):
    with Studio(tmp_path/"work") as studio:
        root,objects,*_=source(studio,tmp_path)
        parent=approve(studio,root,objects)
        c=augment(studio,parent,"HFLIP")
        c=studio.approve_mock(c["id"],c["revision"])
        g=augment(studio,c,"VFLIP")
        g=studio.approve_mock(g["id"],g["revision"])
        old=studio.export_bytes()
        original=studio.get_image(c["id"])
        fresh=approve(studio,parent,objects[:1])
        assert studio.augmentation_stale_reason(c["id"]) and studio.augmentation_stale_reason(g["id"])
        with pytest.raises(ValueError,match="STALE_AUGMENTATION"):augment(studio,g,"HFLIP")
        d=augment(studio,fresh,"HFLIP");studio.approve_mock(d["id"],d["revision"])
        with zipfile.ZipFile(io.BytesIO(studio.export_bytes())) as z:
            names=z.namelist();report=json.loads(z.read("qc-report.json"))
            assert report["excludedStaleAugmentations"]==2
            assert "images/"+c["id"]+".png" not in names and "images/"+g["id"]+".png" not in names
            assert "images/"+d["id"]+".png" in names
        with zipfile.ZipFile(io.BytesIO(old)) as z:assert z.read("images/"+c["id"]+".png")==original
        assert studio.get_asset(c["id"])["status"]=="APPROVED"

def test_service_gate_and_stale_draft_approval(tmp_path):
    with Studio(tmp_path/"work") as studio:
        root,objects,*_=source(studio,tmp_path)
        for op in ("HFLIP","RESIZE"):
            with pytest.raises(ValueError):augment(studio,root,op)
        draft=studio.save(root["id"],0,objects)
        for op in ("HFLIP","RESIZE"):
            with pytest.raises(ValueError):augment(studio,draft,op)
        parent=studio.approve_mock(root["id"],draft["revision"])
        c=augment(studio,parent,"HFLIP")
        studio.save(root["id"],parent["revision"],objects[:1])
        with pytest.raises(ValueError,match="STALE_AUGMENTATION"):studio.approve_mock(c["id"],c["revision"])
        with pytest.raises(ConflictError):augment(studio,parent,"HFLIP")

def test_qt_approval_gate_and_actual_overlay(tmp_path):
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt
    from desktop.app import StudioWindow
    app=QApplication.instance() or QApplication([])
    studio=Studio(tmp_path/"qt")
    root,objects,a,b,_=source(studio,tmp_path)
    window=StudioWindow(studio);window.show()
    try:
        window.load_asset(root["id"])
        controls=(window.augment_btn,)
        assert not any(x.isEnabled() for x in controls)
        window.canvas.objects=objects;window.canvas.changed.emit()
        assert window.dirty and not any(x.isEnabled() for x in controls)
        window.save();assert not any(x.isEnabled() for x in controls)
        window.approve();assert not any(x.isEnabled() for x in controls)
        # This is an old-engine mask replay fixture, no longer a user action.
        historical=studio.augment(root["id"],window.asset["revision"],"HFLIP")
        window.load_asset(historical["id"])
        for _ in range(1000):
            if window._job is None:break
            worker_tick(10)
        assert window._job is None and window.asset["parentId"]==root["id"]
        assert not any(x.isEnabled() for x in controls)
        for idx,mask in enumerate((a,b)):
            window.canvas.set_overlay("MASK",idx)
            q=window.canvas.mask_preview
            assert not q.isNull()
            arr=np.frombuffer(q.constBits(),dtype=np.uint8).reshape(q.height(),q.bytesPerLine())[:,:q.width()]
            np.testing.assert_array_equal(arr,mask[:,::-1])
        window.canvas.repaint();app.processEvents()
        assert not window.canvas.grab().isNull()
    finally:
        if window._job:window._job.wait(10000);app.processEvents()
        window.dirty=False;window.close()
