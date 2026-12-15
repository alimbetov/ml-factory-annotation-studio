import numpy as np
import cv2
import pytest
from scripts.hybrid_vision_r0 import enhanced,candidate_masks,prompt_coordinates,polygon_or_rle

def test_contrast_does_not_mutate_or_resize():
    rgb=np.random.default_rng(17).integers(0,256,(64,72,3),dtype=np.uint8)
    before=rgb.copy()
    assert enhanced(rgb).shape==rgb.shape
    assert np.array_equal(rgb,before)

@pytest.mark.parametrize("mode",["RAW","CLAHE","FUSED"])
def test_uniform_negative_and_deterministic(mode):
    rgb=np.full((128,128,3),150,np.uint8)
    assert candidate_masks(rgb,mode)==[]
    rgb[30:100,60:63]=20
    masks=candidate_masks(rgb,mode)
    assert masks and len(masks)<=4
    assert all(np.array_equal(x,y) for x,y in zip(masks,candidate_masks(rgb,mode)))
    for m in masks:
        points,box=prompt_coordinates(m)
        assert len(points)+2<=6
        assert len({(x,y) for x,y,_ in points})==len(points)
        assert all(int(m[int(y),int(x)])==label for x,y,label in points)
        assert all(0<=x<128 and 0<=y<128 for x,y,_ in points)

def test_rle_preserves_hole_and_thin_branch():
    from backend.studio.geometry import coco_stats
    from pycocotools import mask as cm
    m=np.zeros((64,64),np.uint8)
    m[10:40,10:40]=1;m[15:25,15:25]=0;m[40:58,20]=1
    obj=polygon_or_rle(m)
    assert obj["geometryType"]=="MASK"
    assert np.array_equal(cm.decode(coco_stats(obj,64,64)["rle"]),m)
