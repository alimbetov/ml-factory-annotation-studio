"""Synthetic crop boundary qualification; not automatic merge of user annotations."""
import io
import numpy as np
import pytest
from PIL import Image
from pycocotools import mask as cm
from backend.studio.dimensionality import plan_tiles
from backend.studio.augmentation import apply
from backend.studio.geometry import mask_from_array,coco_stats

def fixture():
    h,w=800,1000
    a=np.zeros((h,w),np.uint8)
    a[300:570,350:650]=1;a[400:430,480:520]=0
    a[530:535,640:645]=0
    png=io.BytesIO();Image.fromarray(np.zeros((h,w,3),np.uint8)).save(png,format="PNG")
    return a,png.getvalue(),[{"id":"target","categoryId":"class-1","geometryType":"MASK","maskRle":mask_from_array(a,w,h)}]

@pytest.mark.parametrize("size,overlap",[(512,0),(512,128),(640,160)])
def test_crop_inverse_union_and_overlap(size,overlap):
    a,png,objects=fixture()
    h,w=a.shape
    merged=np.zeros_like(a);coverage=np.zeros_like(a,dtype=np.uint16)
    total=0;visible=0
    for tile in plan_tiles(w,h,size,overlap):
        x,y,tw,th=tile.crop
        expected=a[y:y+th,x:x+tw]
        params={"x":x,"y":y,"width":tw,"height":th,"minVisibleFraction":0}
        if not expected.any():
            with pytest.raises(ValueError,match="negative review"):apply(png,objects,"CROP",params)
            continue
        _,result,rw,rh,metadata=apply(png,objects,"CROP",params)
        assert (rw,rh)==(tw,th) and len(result)==1 and result[0]["id"]=="target"
        stats=coco_stats(result[0],tw,th)
        restored=cm.decode(stats["rle"])
        np.testing.assert_array_equal(restored,expected)
        assert metadata["geometryChanges"][0]["visibleFraction"]==pytest.approx(expected.sum()/a.sum())
        merged[y:y+th,x:x+tw]|=restored
        coverage[y:y+th,x:x+tw]+=restored
        total+=stats["area"];visible+=1
    assert visible>1
    np.testing.assert_array_equal(merged,a)
    assert total==int(coverage.sum()) and total>=int(a.sum())
    if overlap:assert np.any(coverage>1) and total>int(a.sum())

def test_partial_crop_below_threshold_rejected():
    a,png,objects=fixture()
    with pytest.raises(ValueError,match="below crop threshold"):
        apply(png,objects,"CROP",{"x":350,"y":300,"width":20,"height":20,"minVisibleFraction":.5})

def test_empty_crop_is_not_negative():
    _,png,objects=fixture()
    with pytest.raises(ValueError,match="negative review"):
        apply(png,objects,"CROP",{"x":0,"y":0,"width":50,"height":50,"minVisibleFraction":0})
