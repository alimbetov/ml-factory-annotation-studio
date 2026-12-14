"""Exact mask-based dedup, actual service, scope and photometric exceptions."""
import io
import numpy as np
import pytest
from PIL import Image
from backend.studio.augmentation_dedup import DuplicateAugmentation,geometry_key
from backend.studio.geometry import mask_from_array
from backend.studio.service import Studio

def source(studio,tmp_path,name="source",symmetric=False):
    w,h=64,48
    rgb=np.zeros((h,w,3),np.uint8);rgb[:,:]=(80,120,160);rgb[4:16,8:20]=(220,50,40)
    path=tmp_path/(name+".png");Image.fromarray(rgb).save(path)
    root=studio.import_file(path)
    points=[[20,12],[44,12],[44,36],[20,36]] if symmetric else [[8,4],[20,4],[20,16],[8,16]]
    obj=[{"id":"a","categoryId":"class-1","points":points}]
    draft=studio.save(root["id"],0,obj)
    return studio.approve_mock(root["id"],draft["revision"])

def test_mask_key_polygon_rle_order_and_category():
    mask=np.zeros((20,30),np.uint8);mask[3:9,4:12]=1
    poly={"id":"a","categoryId":"class-1","points":[[4,3],[12,3],[12,9],[4,9]]}
    rle={"id":"b","categoryId":"class-1","geometryType":"MASK","maskRle":mask_from_array(mask,30,20)}
    assert geometry_key([poly],30,20)==geometry_key([rle],30,20)
    assert geometry_key([poly,rle],30,20)!=geometry_key([poly],30,20)
    assert geometry_key([dict(rle,categoryId="class-2")],30,20)!=geometry_key([poly],30,20)

def test_repeated_and_composed_orthogonal_duplicates(tmp_path):
    with Studio(tmp_path/"work") as studio:
        root=source(studio,tmp_path);key=root["id"];rev=root["revision"]
        first=studio.augment(key,rev,"HFLIP")
        with pytest.raises(DuplicateAugmentation):studio.augment(key,rev,"HFLIP")
        first=studio.approve_mock(first["id"],first["revision"])
        half=studio.augment(key,rev,"ROTATE_180")
        with pytest.raises(DuplicateAugmentation):studio.augment(first["id"],first["revision"],"VFLIP")
        with pytest.raises(DuplicateAugmentation):studio.augment(first["id"],first["revision"],"HFLIP")
        assert {a['id'] for a in studio.list_assets()}=={'demo-image',key,first['id'],half['id']}
        remaining=studio.augment_batch(key,rev,["HFLIP","ROTATE_180","VFLIP"])
        assert len(remaining)==1 and remaining[0]["operation"]=="VFLIP"
        with pytest.raises(DuplicateAugmentation):studio.augment_batch(key,rev,["HFLIP","ROTATE_180","VFLIP"])

def test_symmetric_mask_blocks_same_geometry_even_if_pixels_differ(tmp_path):
    with Studio(tmp_path/"work") as studio:
        root=source(studio,tmp_path,symmetric=True);key=root["id"]
        with pytest.raises(DuplicateAugmentation):studio.augment(key,root["revision"],"HFLIP")
        assert {a['id'] for a in studio.list_assets()}=={'demo-image',key}

def test_photometric_different_pixels_allowed_noop_and_repeat_rejected(tmp_path):
    with Studio(tmp_path/"work") as studio:
        root=source(studio,tmp_path);key=root["id"];rev=root["revision"]
        def brightness(f):return studio.augment_parameterized(key,rev,"BRIGHTNESS",{"factor":f})
        a=brightness(1.1);b=brightness(.9)
        assert studio.get_image(a["id"])!=studio.get_image(b["id"])
        with pytest.raises(DuplicateAugmentation):brightness(1.1)
        with pytest.raises(DuplicateAugmentation):brightness(1.0)

def test_scope_new_revision_and_reopen(tmp_path):
    workspace=tmp_path/"work"
    with Studio(workspace) as studio:
        root=source(studio,tmp_path);key=root["id"]
        old=studio.augment(key,root["revision"],"HFLIP")
    with Studio(workspace) as studio:
        with pytest.raises(DuplicateAugmentation):studio.augment(key,root["revision"],"HFLIP")
        d=studio.save(key,root["revision"],root["objects"])
        new=studio.approve_mock(key,d["revision"])
        fresh=studio.augment(key,new["revision"],"HFLIP")
        assert fresh["id"]!=old["id"] and studio.augmentation_stale_reason(old["id"])
        # A different canonical source is not blocked by another family's mask.
        other=source(studio,tmp_path,"other")
        assert other["id"]!=key
        assert studio.augment(other["id"],other["revision"],"HFLIP")["parentId"]==other["id"]

def test_affine_profiles_dedup_against_orthogonal_and_repeat(tmp_path):
    pytest.importorskip("cv2")
    with Studio(tmp_path/"work") as studio:
        root=source(studio,tmp_path);key=root["id"];rev=root["revision"]
        studio.augment(key,rev,"ROTATE_180")
        result=studio.augment_rotation_profile(key,rev,"LIGHT",legacy_expanded=True)
        assert len(result)==2
        with pytest.raises(DuplicateAugmentation):studio.augment_rotation_profile(key,rev,"LIGHT",legacy_expanded=True)
        variants=[[{"operation":"BRIGHTNESS","parameters":{"factor":1.1}}]]
        result=studio.augment_rotation_profile(key,rev,"LIGHT",legacy_expanded=True,variants=variants)
        assert len(result)==4
        with pytest.raises(DuplicateAugmentation):studio.augment_rotation_profile(key,rev,"LIGHT",legacy_expanded=True,variants=variants)


@pytest.mark.parametrize("uniform",[False,True])
def test_sara_exact_pixels_and_masks_not_geometry_alone(tmp_path,uniform):
    from backend.studio.service import DesktopStudio
    from backend.studio.preparation import Recipe
    from backend.studio.geometry import coco_stats
    import cv2
    rgb=np.full((96,96,3),100,np.uint8)
    if not uniform:rgb[20:30,25:35]=(230,40,90)
    path=tmp_path/"symmetric.png";Image.fromarray(rgb).save(path)
    workspace=tmp_path/"work"
    with DesktopStudio(workspace) as s:
        root=s.import_file(path)
        base=s.prepare_image(root["id"],0,Recipe(crop=(16,16,64,64)))
        d=s.save(base["id"],0,[{"id":"p","categoryId":"class-1","points":[[24,24],[40,24],[40,40],[24,40]]}])
        base=s.approve_mock(base["id"],d["revision"])
        plan=s.inspect_rotation_profile(base["id"],base["revision"],"CUSTOM",step=180)
        assert plan["report"]["admitted"]==(0 if uniform else 1)
        params={"degrees":180,"photometric":[]}
        if uniform:
            assert plan["report"]["duplicates"]==1
            with pytest.raises(DuplicateAugmentation):
                s.augment_parameterized(base["id"],base["revision"],"ROTATE_AFFINE",params)
            return
        assert plan["report"]["entries"][0]["geometryDuplicate"] is True
        child,=s.augment_rotation_profile(base["id"],base["revision"],"CUSTOM",step=180,
                                         confirmation_token=plan["confirmationToken"])
        assert geometry_key(base["objects"],64,64)==geometry_key(child["objects"],64,64)
        assert s.get_image(base["id"])!=s.get_image(child["id"])
        with pytest.raises(DuplicateAugmentation):
            s.augment_parameterized(base["id"],base["revision"],"ROTATE_AFFINE",params)
    with DesktopStudio(workspace) as s:
        with pytest.raises(DuplicateAugmentation):
            s.augment_parameterized(base["id"],base["revision"],"ROTATE_AFFINE",params)

@pytest.mark.parametrize("uniform",[True,False])
def test_legacy_smoke_oracle_distinguishes_duplicate_from_publication(tmp_path,uniform):
    from scripts.qualify_sam_cpu import qualify_legacy_transforms,archive_check
    from backend.studio.segmentation import Proposal
    with Studio(tmp_path/"work") as studio:
        root=source(studio,tmp_path)
        identity,_=studio.segmentation_input(root["id"])
        mask=np.ones((identity.height,identity.width),np.uint8) if uniform else np.zeros((identity.height,identity.width),np.uint8)
        if not uniform:mask[3:9,7:15]=1
        obj={"id":"a","categoryId":"class-1","geometryType":"MASK","maskRle":mask_from_array(mask,identity.width,identity.height)}
        draft=studio.save(root["id"],root["revision"],[obj])
        approved=studio.approve_mock(root["id"],draft["revision"])
        expected={root["id"]:mask}
        rejected=qualify_legacy_transforms(studio,root["id"],approved["revision"],mask,expected)
        assert len(rejected)==(4 if uniform else 0)
        archive_check(studio,expected)
