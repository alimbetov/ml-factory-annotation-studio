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
        with pytest.raises(ValueError):studio.preview_rotation_profile(key,0,"ADVANCED",legacy_expanded=True)
        draft=studio.save(key,0,objects);parent=studio.approve_mock(key,draft["revision"])
        before=len(studio.list_assets())
        calls=[]
        def checkpoint():
            calls.append(1)
            if len(calls)==2:raise RuntimeError("cancel")
        with pytest.raises(RuntimeError,match="cancel"):
            studio.augment_rotation_profile(key,parent["revision"],"LIGHT",legacy_expanded=True,checkpoint=checkpoint)
        assert len(studio.list_assets())==before
        children=studio.augment_rotation_profile(key,parent["revision"],"ADVANCED",legacy_expanded=True)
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
        with pytest.raises(ConflictError):studio.augment_rotation_profile(key,parent["revision"],"LIGHT",legacy_expanded=True)


def test_read_only_preview_and_qt_dialog(tmp_path):
    from PySide6.QtWidgets import QApplication
    from desktop.rotation_preview_dialog import RotationPreviewDialog
    png,objects,_=fixture();src=tmp_path/"source.png";src.write_bytes(png)
    app=QApplication.instance() or QApplication([])
    with Studio(tmp_path/"work") as studio:
        root=studio.import_file(src)
        d=studio.save(root["id"],0,objects);p=studio.approve_mock(root["id"],d["revision"])
        count=len(studio.list_assets())
        sample=studio.preview_rotation_sample(root["id"],p["revision"],"ADVANCED",legacy_expanded=True)
        assert sample["parameters"]["degrees"]==20 and sample["plan"]["newImages"]==17
        assert sample["image"]!=sample["overlay"] and len(sample["geometryChanges"])==2
        dialog=RotationPreviewDialog(sample)
        dialog.show();app.processEvents()
        assert all(not x.pixmap().isNull() for x in dialog.views)
        dialog.reject()
        assert len(studio.list_assets())==count


def test_clipping_risk_rejected_before_image_render(monkeypatch):
    import backend.studio.rotation_augmentation as rotation
    png,obj,_=fixture()
    real=rotation.geometry
    def clipped(w,h,angle):
        nw,nh,f,i=real(w,h,angle)
        return nw-1,nh,f,i
    monkeypatch.setattr(rotation,"geometry",clipped)
    monkeypatch.setattr(rotation,"_rotate",lambda *args:pytest.fail("Rendered a clipped image"))
    with pytest.raises(ValueError,match="clipping risk"):
        rotation.apply_rotation(png,obj,{"degrees":20,"photometric":[]})

def test_small_component_partial_loss_detected():
    from backend.studio.rotation_augmentation import nearest_map,project_nearest,_component_guard
    # A sampled two-pixel component loses one source pixel but duplicates the
    # other: area/count checks alone can miss it. Synthetic mapping isolates QC.
    source=np.zeros((4,5),np.uint8);source[1,1:3]=1
    mapping=np.arange(20,dtype=np.int32).reshape(4,5)
    mapping[1,2]=6
    changed=project_nearest(source,mapping)
    sampled=np.zeros(21,dtype=bool);sampled[mapping.ravel()]=True
    assert changed.sum()==source.sum()
    with pytest.raises(ValueError,match="small foreground component"):
        _component_guard(source,changed,mapping,sampled[:20].reshape(4,5))

def test_small_hole_partial_loss_detected():
    from backend.studio.rotation_augmentation import project_nearest,_component_guard
    source=np.ones((8,8),np.uint8);source[3,3:5]=0
    mapping=np.arange(64,dtype=np.int32).reshape(8,8);mapping[3,4]=27
    changed=project_nearest(source,mapping)
    sampled=np.zeros(65,dtype=bool);sampled[mapping.ravel()]=True
    np.testing.assert_array_equal(source,changed)
    with pytest.raises(ValueError,match="small hole"):
        _component_guard(source,changed,mapping,sampled[:64].reshape(8,8))

@pytest.mark.parametrize("angle",[10,20,45,70,90,135,180,225,270,290,359])
def test_canvas_preserves_border_objects(angle):
    from backend.studio.rotation_augmentation import require_full_canvas
    w,h=31,19
    nw,nh,f,_=geometry(w,h,angle)
    corners=require_full_canvas(w,h,nw,nh,f)
    assert all(-1e-9<=x<=nw+1e-9 and -1e-9<=y<=nh+1e-9 for x,y in corners)
    # Edge objects may be rejected for sampled loss, never silently clipped.
    if angle%90==0:
        rgb=np.full((h,w,3),90,np.uint8)
        out=io.BytesIO();Image.fromarray(rgb).save(out,format="PNG")
        mask=np.zeros((h,w),np.uint8);mask[0:3,0:3]=1;mask[-1,-1]=1
        _,objs,x,y,meta=apply_rotation(out.getvalue(),[{"id":"edge","categoryId":"class-1","geometryType":"MASK","maskRle":mask_from_array(mask,w,h)}],{"degrees":angle,"photometric":[]})
        from pycocotools import mask as cm
        np.testing.assert_array_equal(cm.decode({"size":[y,x],"counts":objs[0]["maskRle"]["counts"].encode("ascii")}),np.rot90(mask,angle//90))
        assert meta["qualityGate"]["status"]=="PASS"

def test_unsafe_angle_rolls_back_entire_profile(tmp_path):
    png,_,masks=fixture();src=tmp_path/"source.png";src.write_bytes(png)
    w,h,_,_=geometry(128,96,20)
    tiny=None
    for y in range(1,10):
        for x in range(1,10):
            a=np.zeros((96,128),np.uint8);a[y,x]=1
            if not oracle(a,20,w,h).any():tiny=a;break
        if tiny is not None:break
    assert tiny is not None
    objects=[{"id":"large","categoryId":"class-1","geometryType":"MASK","maskRle":mask_from_array(masks[0],128,96)},
             {"id":"tiny","categoryId":"class-2","geometryType":"MASK","maskRle":mask_from_array(tiny,128,96)}]
    with Studio(tmp_path/"work") as studio:
        root=studio.import_file(src);d=studio.save(root["id"],0,objects);p=studio.approve_mock(root["id"],d["revision"])
        count=len(studio.list_assets())
        # CUSTOM 10°: a later unsafe angle must not leave earlier siblings.
        with pytest.raises(ValueError,match="Rotation"):
            studio.augment_rotation_profile(root["id"],p["revision"],"EXPERT",legacy_expanded=True)
        assert len(studio.list_assets())==count
        assert studio.get_image(root["id"])==png
        assert studio.get_asset(root["id"])["revision"]==p["revision"]
        assert len(studio.augment_rotation_profile(root["id"],p["revision"],"LIGHT",legacy_expanded=True))==3
