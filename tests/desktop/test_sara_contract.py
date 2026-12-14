"""Negative cross-boundary controls: fail closed, not merely happy-path geometry."""
import io,json,math
import numpy as np
import pytest
from PIL import Image
from backend.studio.service import Studio
from backend.studio.preparation import Recipe
from backend.studio.db import transaction
from backend.studio.images import digest
from backend.studio.geometry import mask_from_array
from backend.studio.rotation_augmentation import UnsafeRotation

def fixture(s,tmp_path,w=128,h=96,points=None):
    yy,xx=np.indices((400,500))
    rgb=np.stack((30+xx%150,40+yy%160,50+(xx+yy)%150),axis=-1).astype(np.uint8)
    p=tmp_path/"source.png";Image.fromarray(rgb).save(p)
    root=s.import_file(p);a=s.prepare_image(root["id"],0,Recipe(crop=(170,140,w,h)))
    pts=points or [[40,30],[60,30],[60,50],[40,50]]
    d=s.save(a["id"],0,[{"id":"p","categoryId":"class-1","points":pts}])
    return root,s.approve_mock(a["id"],d["revision"])

@pytest.mark.parametrize("operation,params",[("RESIZE",{"width":64,"height":48}),("CROP",{"x":0,"y":0,"width":100,"height":90,"minVisibleFraction":0.5})])
def test_prepared_dimension_change_blocked(tmp_path,operation,params):
    with Studio(tmp_path/"work") as s:
        _,a=fixture(s,tmp_path);before={x["id"] for x in s.list_assets()}
        with pytest.raises(ValueError,match="MATERIAL_DIMENSION_LOCK"):
            s.augment_parameterized(a["id"],a["revision"],operation,params)
        assert {x["id"] for x in s.list_assets()}==before

def test_non_square_orthogonal_rollback_and_legacy_block(tmp_path):
    with Studio(tmp_path/"work") as s:
        _,a=fixture(s,tmp_path);before={x["id"] for x in s.list_assets()}
        with pytest.raises(ValueError,match="MATERIAL_DIMENSION_LOCK"):
            s.augment_batch(a["id"],a["revision"],["HFLIP","ROTATE_90_CW"])
        with pytest.raises(ValueError,match="MATERIAL_DIMENSION_LOCK"):
            s.augment_parameterized(a["id"],a["revision"],"ROTATE_AFFINE",{"degrees":10,"photometric":[]},legacy_expanded=True)
        assert {x["id"] for x in s.list_assets()}==before

def test_descendant_dimension_lock(tmp_path):
    with Studio(tmp_path/"work") as s:
        _,a=fixture(s,tmp_path);c=s.augment(a["id"],a["revision"],"HFLIP")
        c=s.approve_mock(c["id"],c["revision"])
        with pytest.raises(ValueError,match="MATERIAL_DIMENSION_LOCK"):
            s.augment_parameterized(c["id"],c["revision"],"RESIZE",{"width":64,"height":48})

def test_inherited_object_loss_cannot_be_approved(tmp_path):
    pytest.importorskip("cv2")
    with Studio(tmp_path/"work") as s:
        _,a=fixture(s,tmp_path);c=s.augment_parameterized(a["id"],a["revision"],"ROTATE_AFFINE",{"degrees":10,"photometric":[]})
        replacement={"id":"other","categoryId":"class-1","points":[[12,12],[20,12],[20,20],[12,20]]}
        d=s.save(c["id"],c["revision"],[replacement])
        with pytest.raises(ValueError,match="SARA_INHERITED_INSTANCE_LOSS"):
            s.approve_mock(d["id"],d["revision"],coverage_confirmed=True)
        assert s.get_asset(c["id"])["status"]=="DRAFT"
        from backend.studio.geometry import coco_stats
        from pycocotools import mask as cm
        # Restore the authoritative raster using the explicit MASK contract.
        original=c["objects"][0]
        mask=cm.decode(coco_stats(original,c["width"],c["height"])["rle"])
        restored={"id":original["id"],"categoryId":original["categoryId"],"geometryType":"MASK",
                  "maskRle":mask_from_array(mask,c["width"],c["height"])}
        corrected=s.save(d["id"],d["revision"],[restored,replacement])
        assert s.approve_mock(corrected["id"],corrected["revision"],coverage_confirmed=True)["status"]=="APPROVED"

def test_base_edge_unknown_object_rejected(tmp_path):
    pytest.importorskip("cv2")
    with Studio(tmp_path/"work") as s:
        _,a=fixture(s,tmp_path,points=[[0,30],[20,30],[20,50],[0,50]])
        with pytest.raises(UnsafeRotation,match="SARA_BASE_EDGE_OBJECT"):
            s.augment_parameterized(a["id"],a["revision"],"ROTATE_AFFINE",{"degrees":10,"photometric":[]})

def test_root_raw_canonical_binding_not_just_independent_hashes(tmp_path):
    pytest.importorskip("cv2")
    with Studio(tmp_path/"work") as s:
        root,a=fixture(s,tmp_path)
        b=io.BytesIO();Image.new("RGB",(500,400),(20,30,40)).save(b,format="PNG");raw=b.getvalue()
        with transaction(s.db_path,write=True) as db:
            db.execute("UPDATE assets SET source_blob=?,source_sha=? WHERE id=?",(raw,digest(raw),root["id"]))
            db.execute("UPDATE assets SET source_sha=? WHERE id=?",(digest(raw),a["id"]))
        with pytest.raises(ValueError,match="SARA_SOURCE_CANONICAL_MISMATCH"):
            s.augment_parameterized(a["id"],a["revision"],"ROTATE_AFFINE",{"degrees":10,"photometric":[]})

@pytest.mark.parametrize("w,h,angle",[(128,96,10),(127,95,20),(127,96,90),(96,128,270)])
def test_output_local_coordinates_non_square_odd_even(tmp_path,w,h,angle):
    pytest.importorskip("cv2")
    with Studio(tmp_path/"work") as s:
        _,a=fixture(s,tmp_path,w,h)
        c=s.augment_parameterized(a["id"],a["revision"],"ROTATE_AFFINE",{"degrees":angle,"photometric":[]})
        assert (c["width"],c["height"])==(w,h)
        t=math.radians(angle);co,si=math.cos(t),math.sin(t)
        p=np.array(a["objects"][0]["points"])-[w/2,h/2]
        expected=np.stack((co*p[:,0]+si*p[:,1]+w/2,-si*p[:,0]+co*p[:,1]+h/2),axis=1)
        np.testing.assert_allclose(c["objects"][0]["points"],expected,atol=1e-8)
        from backend.studio.geometry import coco_stats
        from pycocotools import mask as cm
        mask=cm.decode(coco_stats(a["objects"][0],w,h)["rle"])
        yy,xx=np.indices((h,w),dtype=np.float64)
        if angle%90==0:co,si={90:(0,1),270:(0,-1)}[angle]
        ax=np.floor(co*(xx+.5-w/2)-si*(yy+.5-h/2)+w/2).astype(int)
        by=np.floor(si*(xx+.5-w/2)+co*(yy+.5-h/2)+h/2).astype(int)
        valid=(ax>=0)&(ax<w)&(by>=0)&(by<h)
        oracle=np.zeros_like(mask);oracle[valid]=mask[by[valid],ax[valid]]
        np.testing.assert_array_equal(cm.decode(coco_stats(c["objects"][0],w,h)["rle"]),oracle)
