"""Full 35-angle service + independent COCO, boundary plan and tamper controls."""
import io,json,math,zipfile
import numpy as np
import pytest
from PIL import Image
from pycocotools import mask as cm
from pycocotools.coco import COCO
from backend.studio.service import Studio,ConflictError
from backend.studio.preparation import Recipe
from backend.studio.db import transaction
pytest.importorskip("cv2")

ANGLES=list(range(10,360,10))
POINTS=[[37,43],[68,42],[73,64],[54,78],[38,68]]

def fixture(studio,tmp_path,xy=(136,136)):
    yy,xx=np.indices((400,400))
    rgb=np.stack((30+xx%180,40+yy%170,50+(xx+yy)%160),axis=-1).astype(np.uint8)
    p=tmp_path/"source.png";Image.fromarray(rgb).save(p)
    root=studio.import_file(p)
    a=studio.prepare_image(root["id"],0,Recipe(crop=(*xy,128,128)))
    d=studio.save(a["id"],0,[{"id":"p","categoryId":"class-1","points":POINTS}])
    return studio.approve_mock(a["id"],d["revision"]),rgb

def trig(angle):
    if angle%90==0:return {90:(0,1),180:(-1,0),270:(0,-1)}[angle]
    t=math.radians(angle);return math.cos(t),math.sin(t)

def mask_oracle(mask,angle):
    c,s=trig(angle);yy,xx=np.indices(mask.shape,dtype=np.float64)
    x=np.floor(c*(xx+.5-64)-s*(yy+.5-64)+64).astype(int)
    y=np.floor(s*(xx+.5-64)+c*(yy+.5-64)+64).astype(int)
    valid=(x>=0)&(x<128)&(y>=0)&(y<128)
    expected=np.zeros_like(mask);expected[valid]=mask[y[valid],x[valid]]
    return expected

def test_35_angles_exact_output_coherence(tmp_path):
    with Studio(tmp_path/"work") as studio:
        a,rgb=fixture(studio,tmp_path);k,v=a["id"],a["revision"]
        before={x["id"] for x in studio.list_assets()}
        p=studio.inspect_rotation_profile(k,v,"EXPERT")
        assert p["plan"]["mode"]=="SARA"
        assert p["report"]["planned"]==p["report"]["admitted"]==35
        assert p["report"]["duplicates"]==p["report"]["unsafe"]==0
        assert {x["id"] for x in studio.list_assets()}==before
        children=studio.augment_rotation_profile(k,v,"EXPERT",confirmation_token=p["confirmationToken"])
        assert len(children)==35
        for child in children:
            assert (child["width"],child["height"],child["status"])==(128,128,"DRAFT")
            studio.approve_mock(child["id"],child["revision"],coverage_confirmed=True)
        base=cm.decode(cm.merge(cm.frPyObjects([[v for p in POINTS for v in p]],128,128)))
        with zipfile.ZipFile(io.BytesIO(studio.export_bytes())) as z:
            api=COCO();api.dataset=json.loads(z.read("instances.json"));api.createIndex()
            for angle,child in zip(ANGLES,children):
                row=next(x for x in api.imgs.values() if x["file_name"]=="images/"+child["id"]+".png")
                assert (row["width"],row["height"])==(128,128)
                anns=api.loadAnns(api.getAnnIds(imgIds=[row["id"]]))
                assert len(anns)==1 and anns[0]["category_id"]==1
                expected=mask_oracle(base,angle)
                np.testing.assert_array_equal(api.annToMask(anns[0]),expected,err_msg=str(angle))
                yy,xx=np.nonzero(expected)
                assert anns[0]["area"]==int(expected.sum())
                assert anns[0]["bbox"]==[float(xx.min()),float(yy.min()),float(xx.max()-xx.min()+1),float(yy.max()-yy.min()+1)]
                c,s=trig(angle);p=np.array(POINTS)-64
                wanted=np.stack((c*p[:,0]+s*p[:,1]+64,-s*p[:,0]+c*p[:,1]+64),axis=1)
                np.testing.assert_allclose(child["objects"][0]["points"],wanted,atol=1e-9)
                actual=np.asarray(Image.open(io.BytesIO(z.read(row["file_name"]))))
                if angle%90==0:expected_rgb=np.rot90(rgb[136:264,136:264],angle//90)
                else:expected_rgb=np.asarray(Image.fromarray(rgb).transform((128,128),Image.Transform.AFFINE,
                    (c,-s,200-c*64+s*64,s,c,200-s*64-c*64),resample=Image.Resampling.BICUBIC))
                np.testing.assert_array_equal(actual,expected_rgb,err_msg=str(angle))
                recipe=json.loads(z.read("provenance/"+child["id"]+".json"))["augmentation"]
                assert recipe["parameters"]["degrees"]==angle and recipe["outputSize"]==[128,128]
                assert recipe["annotationCoordinateSpace"]=="OUTPUT_PIXEL_EDGES"
        print("SARA_FULL_ANGLE_MATRIX: 35 source images / 35 independent COCO masks / 35 bbox+area / PASS")

def test_boundary_35_angles_only_three_safe(tmp_path):
    with Studio(tmp_path/"work") as studio:
        a,_=fixture(studio,tmp_path,(0,0));k,v=a["id"],a["revision"]
        before={x["id"] for x in studio.list_assets()}
        p=studio.inspect_rotation_profile(k,v,"EXPERT")
        admitted=[r["parameters"]["degrees"] for r in p["report"]["entries"] if r["status"]=="ADMITTED"]
        assert admitted==[90,180,270]
        assert p["report"]["unsafe"]==32 and p["report"]["duplicates"]==0
        assert all("SARA_SOURCE_OUT_OF_BOUNDS" in r["reason"] for r in p["report"]["entries"] if r["status"]=="UNSAFE")
        assert {x["id"] for x in studio.list_assets()}==before
        result=studio.augment_rotation_profile(k,v,"EXPERT",confirmation_token=p["confirmationToken"])
        assert len(result)==3
        with pytest.raises(ConflictError):studio.augment_rotation_profile(k,v,"EXPERT",confirmation_token=p["confirmationToken"])
        assert len(studio.list_assets())==len(before)+3

@pytest.mark.parametrize("tamper",["stored_pixels","quality_gate","coordinate_space"])
def test_sara_approval_and_export_tamper_fail_closed(tmp_path,tamper):
    with Studio(tmp_path/"work") as studio:
        a,_=fixture(studio,tmp_path);c=studio.augment_parameterized(a["id"],a["revision"],"ROTATE_AFFINE",{"degrees":10,"photometric":[]})
        with transaction(studio.db_path,write=True) as db:
            if tamper=="stored_pixels":
                db.execute("UPDATE assets SET canonical_blob=? WHERE id=?",(b"bad",c["id"]))
            else:
                recipe=json.loads(db.execute("SELECT recipe_json FROM augmentation_recipes WHERE asset_id=?",(c["id"],)).fetchone()[0])
                if tamper=="quality_gate":del recipe["qualityGate"]
                else:recipe["annotationCoordinateSpace"]="SOURCE_PIXEL_EDGES"
                db.execute("UPDATE augmentation_recipes SET recipe_json=? WHERE asset_id=?",(json.dumps(recipe),c["id"]))
        with pytest.raises(ValueError,match="replay"):studio.approve_mock(c["id"],c["revision"],coverage_confirmed=True)
        assert studio.get_asset(c["id"])["status"]=="DRAFT"


def test_confirmed_profile_publish_failure_rolls_back_every_child(tmp_path):
    with Studio(tmp_path/"work") as studio:
        a,_=fixture(studio,tmp_path);k,v=a["id"],a["revision"]
        before={x["id"] for x in studio.list_assets()}
        p=studio.inspect_rotation_profile(k,v,"LIGHT")
        assert p["report"]["admitted"]==3
        def cancel():
            raise RuntimeError("cancel at publication")
        with pytest.raises(RuntimeError,match="cancel at publication"):
            studio.augment_rotation_profile(k,v,"LIGHT",confirmation_token=p["confirmationToken"],before_commit=cancel)
        assert {x["id"] for x in studio.list_assets()}==before
        assert studio.inspect_rotation_profile(k,v,"LIGHT")["confirmationToken"]==p["confirmationToken"]
        with transaction(studio.db_path) as db:
            assert db.execute("SELECT COUNT(*) FROM augmentation_recipes").fetchone()[0]==0

def test_sara_duplicate_and_photometric_exception(tmp_path):
    from backend.studio.augmentation_dedup import DuplicateAugmentation
    from backend.studio.geometry import coco_stats
    with Studio(tmp_path/"work") as studio:
        a,_=fixture(studio,tmp_path);k,v=a["id"],a["revision"]
        plain={"degrees":90,"photometric":[]}
        bright={"degrees":90,"photometric":[{"operation":"BRIGHTNESS","parameters":{"factor":1.1}}]}
        c=studio.augment_parameterized(k,v,"ROTATE_AFFINE",plain)
        p=studio.augment_parameterized(k,v,"ROTATE_AFFINE",bright)
        assert studio.get_image(c["id"])!=studio.get_image(p["id"])
        np.testing.assert_array_equal(cm.decode(coco_stats(c["objects"][0],128,128)["rle"]),
                                      cm.decode(coco_stats(p["objects"][0],128,128)["rle"]))
        before={x["id"] for x in studio.list_assets()}
        for params in (plain,bright):
            with pytest.raises(DuplicateAugmentation):
                studio.augment_parameterized(k,v,"ROTATE_AFFINE",params)
        assert {x["id"] for x in studio.list_assets()}==before

def test_approved_sara_recipe_tamper_blocks_export_after_reopen(tmp_path):
    work=tmp_path/"work"
    with Studio(work) as studio:
        a,_=fixture(studio,tmp_path)
        c=studio.augment_parameterized(a["id"],a["revision"],"ROTATE_AFFINE",{"degrees":10,"photometric":[]})
        studio.approve_mock(c["id"],c["revision"],coverage_confirmed=True)
        assert studio.export_bytes()
        with transaction(studio.db_path,write=True) as db:
            row=db.execute("SELECT recipe_json FROM augmentation_recipes WHERE asset_id=?",(c["id"],)).fetchone()
            recipe=json.loads(row[0]);recipe["sourceAware"]["roi"][0]+=1
            db.execute("UPDATE augmentation_recipes SET recipe_json=? WHERE asset_id=?",(json.dumps(recipe),c["id"]))
    with Studio(work) as studio:
        with pytest.raises(ValueError,match="replay recipe mismatch"):studio.export_bytes()

def test_parent_revision_change_excludes_previously_approved_sara(tmp_path):
    with Studio(tmp_path/"work") as studio:
        a,_=fixture(studio,tmp_path)
        c=studio.augment_parameterized(a["id"],a["revision"],"ROTATE_AFFINE",{"degrees":10,"photometric":[]})
        studio.approve_mock(c["id"],c["revision"],coverage_confirmed=True)
        d=studio.save(a["id"],a["revision"],a["objects"])
        studio.approve_mock(d["id"],d["revision"])
        assert studio.augmentation_stale_reason(c["id"])
        with zipfile.ZipFile(io.BytesIO(studio.export_bytes())) as z:
            assert "images/"+c["id"]+".png" not in z.namelist()
            assert "images/"+a["id"]+".png" in z.namelist()

def test_independent_oracle_rejects_unsampled_single_pixel(tmp_path):
    from backend.studio.geometry import mask_from_array
    from backend.studio.rotation_augmentation import UnsafeRotation
    # Compute the source sampling coverage independently and select a
    # central pixel that a 10-degree inverse nearest mapping never samples.
    c,s=trig(10);yy,xx=np.indices((128,128),dtype=np.float64)
    x=np.floor(c*(xx+.5-64)-s*(yy+.5-64)+64).astype(int)
    y=np.floor(s*(xx+.5-64)+c*(yy+.5-64)+64).astype(int)
    valid=(x>=0)&(x<128)&(y>=0)&(y<128)
    covered=np.zeros((128,128),bool);covered[y[valid],x[valid]]=True
    missing=np.argwhere(~covered[24:104,24:104])
    assert len(missing)>0
    py,px=missing[0]+24
    mask=np.zeros((128,128),np.uint8);mask[py,px]=1
    assert not mask_oracle(mask,10).any()
    with Studio(tmp_path/"work") as studio:
        a,_=fixture(studio,tmp_path)
        d=studio.save(a["id"],a["revision"],[{"id":"tiny","categoryId":"class-1","geometryType":"MASK","maskRle":mask_from_array(mask,128,128)}])
        a=studio.approve_mock(d["id"],d["revision"])
        before={x["id"] for x in studio.list_assets()}
        with pytest.raises(UnsafeRotation,match="SARA_OBJECT_LOST"):
            studio.augment_parameterized(a["id"],a["revision"],"ROTATE_AFFINE",{"degrees":10,"photometric":[]})
        assert {x["id"] for x in studio.list_assets()}==before

def test_nonzero_asymmetric_source_offset_never_leaks_into_coco(tmp_path):
    with Studio(tmp_path/"work") as studio:
        a,rgb=fixture(studio,tmp_path,(53,207))
        c=studio.augment_parameterized(a["id"],a["revision"],"ROTATE_AFFINE",{"degrees":90,"photometric":[]})
        studio.approve_mock(c["id"],c["revision"],coverage_confirmed=True)
        with zipfile.ZipFile(io.BytesIO(studio.export_bytes())) as z:
            api=COCO();api.dataset=json.loads(z.read("instances.json"));api.createIndex()
            row=next(i for i in api.imgs.values() if i["file_name"]=="images/"+c["id"]+".png")
            ann=api.loadAnns(api.getAnnIds(imgIds=[row["id"]]))[0]
            mask=cm.decode(cm.merge(cm.frPyObjects([[v for pt in POINTS for v in pt]],128,128)))
            np.testing.assert_array_equal(api.annToMask(ann),np.rot90(mask))
            np.testing.assert_array_equal(np.asarray(Image.open(io.BytesIO(z.read(row["file_name"])))),np.rot90(rgb[207:335,53:181]))
            recipe=json.loads(z.read("provenance/"+c["id"]+".json"))["augmentation"]
            assert recipe["sourceAware"]["roi"]==[53,207,128,128]
            assert recipe["annotationCoordinateSpace"]=="OUTPUT_PIXEL_EDGES"
            np.testing.assert_allclose(c["objects"][0]["points"],[[y,128-x] for x,y in POINTS])
