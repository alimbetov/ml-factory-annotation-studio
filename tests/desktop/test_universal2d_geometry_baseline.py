"""CV.0/CV.2 baseline: independent occupied-cell oracle for actual Studio geometry.

No new export format, no change to canonical annotations or training eligibility.
"""
import numpy as np
import pytest
from pycocotools import mask as coco_mask
from backend.studio.geometry import (
    GeometryError, coco_stats, mask_from_array, transform_objects, validate_objects,
)


def independent_stats(mask):
    y, x = np.nonzero(mask)
    assert x.size
    return [int(x.min()), int(y.min()), int(x.max()-x.min()+1),
            int(y.max()-y.min()+1)], int(x.size)


def check(obj, expected):
    h, w = expected.shape
    obj, = validate_objects([obj], w, h)
    stats = coco_stats(obj, w, h)
    np.testing.assert_array_equal(coco_mask.decode(stats["rle"]), expected)
    bbox, area = independent_stats(expected)
    assert stats["bbox"] == bbox
    assert stats["area"] == area
    return obj


@pytest.mark.parametrize("size", [256, 384, 512, 640, 768, 1024, 2048])
def test_integer_edge_rectangle_all_profiles(size):
    # The expected raster is constructed by slicing, not production rasterization.
    expected = np.zeros((size, size), dtype=np.uint8)
    x0, y0, x1, y1 = 0, size//8, size, size//4
    expected[y0:y1, x0:x1] = 1
    check({"id":"rect","categoryId":"class-1",
           "points":[[x0,y0],[x1,y0],[x1,y1],[x0,y1]]}, expected)


def test_single_pixel_bottom_right():
    mask = np.zeros((19, 31), dtype=np.uint8)
    mask[-1,-1] = 1
    check({"id":"one","categoryId":"class-1","geometryType":"MASK",
           "maskRle":mask_from_array(mask,31,19)},mask)
    assert independent_stats(mask) == ([30,18,1,1],1)


@pytest.mark.parametrize("op,reference", [
    ("HFLIP",np.fliplr), ("VFLIP",np.flipud),
    ("ROTATE_90_CW",lambda m:np.rot90(m,-1)),
    ("ROTATE_180",lambda m:np.rot90(m,2)),
    ("ROTATE_270_CW",lambda m:np.rot90(m,1)),
])
def test_mask_with_hole_and_disconnected_component(op,reference):
    expected = np.zeros((23,37), dtype=np.uint8)
    expected[1:12,2:17] = 1
    expected[4:8,5:10] = 0
    expected[20:23,34:37] = 1
    obj = check({"id":"mask","categoryId":"class-2","geometryType":"MASK",
                 "maskRle":mask_from_array(expected,37,23)},expected)
    transformed,w,h = transform_objects([obj],37,23,op)
    want = reference(expected)
    assert (h,w) == want.shape
    check(transformed[0],want)
    check(obj,expected)  # source remains unchanged


def test_rle_precedence_over_polygon():
    expected = np.zeros((16,24), dtype=np.uint8)
    expected[4:8,10:13] = 1
    obj = {"id":"dual","categoryId":"class-1",
           "points":[[1,1],[5,1],[5,5],[1,5]],
           "maskRle":mask_from_array(expected,24,16)}
    check(obj,expected)
    assert independent_stats(expected) == ([10,4,3,4],12)


def test_reject_empty_and_invalid_geometry():
    with pytest.raises(GeometryError):
        mask_from_array(np.zeros((5,5),dtype=np.uint8),5,5)
    for points in ([[0,0],[6,0],[0,4]], [[0,0],[1,1],[2,2]],
                   [[0,0],[4,4],[0,4],[4,0]]):
        with pytest.raises(GeometryError):
            validate_objects([{"id":"bad","categoryId":"class-1","points":points}],5,5)

@pytest.mark.parametrize("width,height",[(31,19),(513,257),(2048,1024)])
@pytest.mark.parametrize("kind",["thin","multipart"])
def test_exact_rle_nonsquare_coordinate_oracle(width,height,kind):
    # Independently authored occupied cells; no polygon approximation or
    # reuse of the production transform to construct the expected raster.
    mask=np.zeros((height,width),np.uint8)
    if kind=="thin":
        mask[1:height-1,width-1]=1
    else:
        mask[1:8,2:9]=1;mask[3:6,4:7]=0;mask[-1,-1]=1
    obj={"id":"edge","categoryId":"class-1","geometryType":"MASK",
         "maskRle":mask_from_array(mask,width,height)}
    obj=check(obj,mask)
    for op,reference in (("HFLIP",np.fliplr),("VFLIP",np.flipud),
                         ("ROTATE_90_CW",lambda a:np.rot90(a,-1))):
        rows,w,h=transform_objects([obj],width,height,op)
        expected=reference(mask)
        assert (h,w)==expected.shape
        check(rows[0],expected)
