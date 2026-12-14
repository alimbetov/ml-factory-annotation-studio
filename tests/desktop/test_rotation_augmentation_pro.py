"""Actual affine rasters and independent coordinate oracle; OpenCV pack mandatory in classical lane."""
import io,json,zipfile
import math
import numpy as np
import pytest
from PIL import Image
from pycocotools.coco import COCO
from backend.studio.geometry import mask_from_array
from backend.studio.rotation_augmentation import plan,geometry,apply_rotation
from backend.studio.service import Studio,ConflictError

pytest.importorskip("cv2")
def fixture():
    h,w=96,128
    a=np.zeros((h,w),np.uint8);a[12:42,16:48]=1
    b=np.zeros_like(a);b[44:82,62:110]=1;b[54:68,78:93]=0;b[8:17,105:116]=1
    rgb=np.zeros((h,w,3),np.uint8);rgb[a==1]=(220,20,10);rgb[b==1]=(10,220,20)
    f=io.BytesIO();Image.fromarray(rgb).save(f,format="PNG")
    return f.getvalue(),[{"id":"p","categoryId":"class-1","points":[[16,12],[48,12],[48,42],[16,42]]},
        {"id":"m","categoryId":"class-2","geometryType":"MASK","maskRle":mask_from_array(b,w,h)}],(a,b)

def oracle(mask,angle,w,h):
    # Inverse sample at output pixel centers, independent from product matrix.
    y,x=np.indices((h,w),dtype=np.float64)
    theta=math.radians(angle);c,s=math.cos(theta),math.sin(theta)
    if angle%90==0:c,s={0:(1,0),90:(0,1),180:(-1,0),270:(0,-1)}[angle]
    xx=np.floor(c*(x+.5-w/2)-s*(y+.5-h/2)+mask.shape[1]/2).astype(int)
    yy=np.floor(s*(x+.5-w/2)+c*(y+.5-h/2)+mask.shape[0]/2).astype(int)
    valid=(xx>=0)&(xx<mask.shape[1])&(yy>=0)&(yy<mask.shape[0])
    expected=np.zeros((h,w),np.uint8);expected[valid]=mask[yy[valid],xx[valid]]
    return expected

@pytest.mark.parametrize("angle",range(10,360,10))
def test_all_35_angles_against_independent_oracle(angle):
    from pycocotools import mask as cm
    png,objects,expected=fixture()
    data,out,w,h,meta=apply_rotation(png,objects,{"degrees":angle,"photometric":[]})
    assert [o["categoryId"] for o in out]==["class-1","class-2"]
    assert Image.open(io.BytesIO(data)).size==(w,h)
    if angle%90==0:
        np.testing.assert_array_equal(np.asarray(Image.open(io.BytesIO(data))),
            np.rot90(np.asarray(Image.open(io.BytesIO(png))),angle//90))
    # Independent geometric bounding box, with exact multiples of 90.
    if angle%90==0:assert (w,h)==((96,128) if angle in (90,270) else (128,96))
    else:
        c,s=abs(math.cos(math.radians(angle))),abs(math.sin(math.radians(angle)))
        assert (w,h)==(math.ceil(128*c+96*s),math.ceil(128*s+96*c))
    for item,mask in zip(out,expected):
        actual=cm.decode({"size":[h,w],"counts":item["maskRle"]["counts"].encode("ascii")})
        np.testing.assert_array_equal(actual,oracle(mask,angle,w,h))
    f=np.vstack([np.array(meta["forwardAffine"]).reshape(2,3),[0,0,1]])
    inv=np.vstack([np.array(meta["inverseAffine"]).reshape(2,3),[0,0,1]])
    np.testing.assert_allclose(f@inv,np.eye(3),atol=1e-9)

def test_profiles_budgets_and_variants():
    p=plan(128,96,2,"ADVANCED")
    assert p["orientations"]==18 and p["newImages"]==17
    assert [e["degrees"] for e in p["entries"]]==list(range(20,360,20))
    assert plan(128,96,2,"EXPERT")["newImages"]==35
    assert plan(128,96,2,"LIGHT")["newImages"]==3
    assert plan(128,96,2,"STANDARD")["newImages"]==11
    assert plan(128,96,2,"CUSTOM",step=15)["newImages"]==23
    variants=[[{"operation":"BRIGHTNESS","parameters":{"factor":1.1}}]]
    assert plan(128,96,2,"ADVANCED",variants=variants)["newImages"]==35
    with pytest.raises(ValueError):plan(128,96,2,"CUSTOM",step=17)
    with pytest.raises(ValueError):plan(4000,3000,1,"EXPERT")
    with pytest.raises(ValueError):plan(128,96,2,"ADVANCED",variants=variants*2)

def test_composition_reproducible_and_no_geometry_change():
    png,obj,_=fixture()
    base=apply_rotation(png,obj,{"degrees":23,"photometric":[]})
    params={"degrees":23,"photometric":[{"operation":"BRIGHTNESS","parameters":{"factor":1.1}},
            {"operation":"GAUSSIAN_NOISE","parameters":{"sigma":3,"seed":7}}]}
    a=apply_rotation(png,obj,params);b=apply_rotation(png,obj,params)
    assert a==b and a[0]!=base[0] and a[1]==base[1] and a[2:4]==base[2:4]
    assert len(a[4]["photometricSteps"])==2

def test_component_loss_detected():
    # Find a single-pixel component which the independent sampling grid omits.
    png,obj,masks=fixture();w,h,_,_=geometry(128,96,23)
    for y in range(1,10):
        for x in range(1,10):
            tiny=np.zeros((96,128),np.uint8);tiny[y,x]=1
            if not oracle(tiny,23,w,h).any():
                a=masks[0].copy();a[y,x]=1
                bad=[{"id":"p","categoryId":"class-1","geometryType":"MASK","maskRle":mask_from_array(a,128,96)}]
                with pytest.raises(ValueError,match="lost a foreground component"):
                    apply_rotation(png,bad,{"degrees":23,"photometric":[]})
                return
    pytest.fail("Expected a disappearing source pixel in fixture")

def test_actual_profile_atomic_lifecycle_and_coco(tmp_path):
    png,objects,expected=fixture();src=tmp_path/"source.png";src.write_bytes(png)
    workspace=tmp_path/"workspace"
    with Studio(workspace) as studio:
        root=studio.import_file(src);key=root["id"]
        with pytest.raises(ValueError):studio.preview_rotation_profile(key,0,"ADVANCED")
        draft=studio.save(key,0,objects);parent=studio.approve_mock(key,draft["revision"])
        before=len(studio.list_assets())
        calls=[]
        def checkpoint():
            calls.append(1)
            if len(calls)==2:raise RuntimeError("cancel")
        with pytest.raises(RuntimeError,match="cancel"):
            studio.augment_rotation_profile(key,parent["revision"],"LIGHT",checkpoint=checkpoint)
        assert len(studio.list_assets())==before
        children=studio.augment_rotation_profile(key,parent["revision"],"ADVANCED")
        assert len(children)==17 and all(c["status"]=="DRAFT" and c["parentId"]==key and c["groupId"]==parent["groupId"] for c in children)
        child=children[0];studio.approve_mock(child["id"],child["revision"])
        assert studio.get_image(key)==png
    with Studio(workspace) as studio:
        with zipfile.ZipFile(io.BytesIO(studio.export_bytes())) as z:
            api=COCO();api.dataset=json.loads(z.read("instances.json"));api.createIndex()
            row=next(i for i in api.imgs.values() if i["file_name"]=="images/"+child["id"]+".png")
            for ann,mask in zip(sorted(api.loadAnns(api.getAnnIds(imgIds=[row["id"]])),key=lambda a:a["category_id"]),expected):
                np.testing.assert_array_equal(api.annToMask(ann),oracle(mask,20,row["width"],row["height"]))
            meta=json.loads(z.read("provenance/"+child["id"]+".json"))
            assert meta["parentAnnotationRevision"]==parent["revision"] and meta["augmentation"]["parameters"]["degrees"]==20
        studio.save(key,parent["revision"],objects[:1])
        assert all(studio.augmentation_stale_reason(c["id"]) for c in children)
        with pytest.raises(ConflictError):studio.augment_rotation_profile(key,parent["revision"],"LIGHT")


def test_read_only_preview_and_qt_dialog(tmp_path):
    from PySide6.QtWidgets import QApplication
    from desktop.rotation_preview_dialog import RotationPreviewDialog
    png,objects,_=fixture();src=tmp_path/"source.png";src.write_bytes(png)
    app=QApplication.instance() or QApplication([])
    with Studio(tmp_path/"work") as studio:
        root=studio.import_file(src)
        d=studio.save(root["id"],0,objects);p=studio.approve_mock(root["id"],d["revision"])
        count=len(studio.list_assets())
        sample=studio.preview_rotation_sample(root["id"],p["revision"],"ADVANCED")
        assert sample["parameters"]["degrees"]==20 and sample["plan"]["newImages"]==17
        assert sample["image"]!=sample["overlay"] and len(sample["geometryChanges"])==2
        dialog=RotationPreviewDialog(sample)
        dialog.show();app.processEvents()
        assert all(not x.pixmap().isNull() for x in dialog.views)
        dialog.reject()
        assert len(studio.list_assets())==count
