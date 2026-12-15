"""Candidate geometry kernel qualification, no authority or training claims."""
import copy
import math
import numpy as np
import pytest
from shapely.geometry import Polygon
from backend.studio.geometry import GeometryError, mask_from_array
from backend.studio.cv2d_geometry import aabb_views, semantic_mask, oriented_box, yolo_obb_corners


def rect(key,category,x0,y0,x1,y1):
    return {"id":key,"categoryId":category,"points":[[x0,y0],[x1,y0],[x1,y1],[x0,y1]]}


def raster(key,category,mask):
    h,w=mask.shape
    return {"id":key,"categoryId":category,"geometryType":"MASK",
            "maskRle":mask_from_array(mask,w,h)}


def test_aabb_rectangular_border_and_normalization():
    obj=rect("a","class-1",3,2,31,19)
    before=copy.deepcopy(obj)
    v=aabb_views(obj,31,19)
    assert v["cocoXYWH"]==[3,2,28,17]
    assert v["torchvisionXYXY"]==[3,2,31,19]
    assert v["polygonExtremaXYXY"]==[3,2,31,19]
    assert v["pixelArea"]==28*17
    cx,cy,w,h=v["yoloCXCYWH"]
    assert [(cx-w/2)*31,(cy-h/2)*19,(cx+w/2)*31,(cy+h/2)*19]==pytest.approx([3,2,31,19])
    assert obj==before


def test_rle_authoritative_aabb_and_one_pixel_obb():
    mask=np.zeros((19,31),np.uint8);mask[-1,-1]=1
    obj=raster("a","class-1",mask)
    v=aabb_views(obj,31,19)
    assert v["cocoXYWH"]==[30,18,1,1]
    assert v["pixelArea"]==1
    box=oriented_box(obj,31,19)
    assert box["area"]==pytest.approx(1)
    assert box["cornersXY"]==[[30,18],[31,18],[31,19],[30,19]]
    assert box["withinImage"]
    assert yolo_obb_corners(obj,31,19)==pytest.approx([30/31,18/19,1,18/19,1,1,30/31,1])


@pytest.mark.parametrize("confirmed",[False,True])
def test_semantic_union_counts_and_order(confirmed):
    mapping={"class-1":1,"class-2":2}
    objects=[rect("a","class-1",1,1,6,6),rect("b","class-1",3,3,8,8),
             rect("c","class-2",8,0,10,2)]
    before=copy.deepcopy(objects)
    expected=np.full((10,10),0 if confirmed else 255,dtype=np.uint8)
    expected[1:6,1:6]=1;expected[3:8,3:8]=1;expected[:2,8:10]=2
    actual,report=semantic_mask(objects,10,10,mapping,background_confirmed=confirmed)
    np.testing.assert_array_equal(actual,expected)
    reversed_mask,reversed_report=semantic_mask(list(reversed(objects)),10,10,mapping,background_confirmed=confirmed)
    np.testing.assert_array_equal(reversed_mask,expected)
    assert report==reversed_report
    assert report["classPixels"]=={"class-1":41,"class-2":4}
    assert report["backgroundPixels"]+report["ignorePixels"]+sum(report["classPixels"].values())==100
    assert objects==before


def test_semantic_overlap_and_unknown_class_fail_closed():
    for objects in ([rect("a","class-1",0,0,4,4),rect("b","class-2",1,1,5,5)],
                    [rect("a","foreign",0,0,4,4)]):
        with pytest.raises(GeometryError):
            semantic_mask(objects,10,10,{"class-1":1,"class-2":2})


def test_semantic_rle_hole_and_empty_policy():
    mask=np.zeros((8,8),np.uint8);mask[1:7,1:7]=1;mask[2:5,2:5]=0
    actual,report=semantic_mask([raster("a","class-1",mask)],8,8,{"class-1":1})
    np.testing.assert_array_equal(actual,np.where(mask,1,255))
    assert report["classPixels"]["class-1"]==27
    empty,report=semantic_mask([],8,8,{"class-1":1})
    assert np.all(empty==255) and not report["hasSupervisedPixels"]
    empty,report=semantic_mask([],8,8,{"class-1":1},background_confirmed=True)
    assert np.all(empty==0) and report["hasSupervisedPixels"]


def test_semantic_dtype_and_mapping_guards():
    for count,dtype,ignore in [(254,np.uint8,255),(255,np.uint16,65535)]:
        mapping={str(i):i for i in range(1,count+1)}
        actual,report=semantic_mask([rect("a",str(count),0,0,1,1)],3,3,mapping)
        assert actual.dtype==dtype and actual[0,0]==count and actual[2,2]==ignore
        assert report["ignoreIndex"]==ignore
    for mapping in ({},{"x":0},{"x":True},{"x":2},{"x":1,"y":1}):
        with pytest.raises(GeometryError):semantic_mask([],3,3,mapping)
    with pytest.raises(GeometryError):semantic_mask([],3,3,{"x":1},background_confirmed="yes")


def test_obb_rotated_rectangle_literal_oracle_and_vertex_order():
    # Exact 3-4-5 orthogonal directions; area = 10*5 = 50.
    points=[[20,20],[28,26],[25,30],[17,24]]
    obj={"id":"a","categoryId":"class-1","points":points}
    box=oriented_box(obj,64,64)
    assert box["area"]==pytest.approx(50)
    assert sorted([box["width"],box["height"]])==pytest.approx([5,10])
    np.testing.assert_allclose(box["cornersXY"],points,atol=1e-8)
    assert box["axisAngleDegrees"]==pytest.approx(math.degrees(math.atan2(3,4)))
    reverse=oriented_box(dict(obj,points=list(reversed(points))),64,64)
    np.testing.assert_allclose(reverse["cornersXY"],box["cornersXY"],atol=1e-8)
    corners=np.asarray(yolo_obb_corners(obj,64,64)).reshape(4,2)*64
    np.testing.assert_allclose(corners,points,atol=1e-8)


def test_obb_independent_shapely_area_and_enclosure():
    obj={"id":"a","categoryId":"class-1","points":[[2,5],[15,1],[19,8],[12,12],[8,10]]}
    expected=Polygon(obj["points"])
    box=oriented_box(obj,24,20)
    actual=Polygon(box["cornersXY"])
    assert actual.area==pytest.approx(expected.minimum_rotated_rectangle.area,rel=1e-9)
    assert actual.buffer(1e-8).covers(expected)
    assert actual.is_valid


def test_obb_square_and_rle_overrides_disagreeing_outline():
    mask=np.zeros((16,24),np.uint8);mask[4:8,10:14]=1
    obj=rect("a","class-1",1,1,5,5)
    obj["maskRle"]=mask_from_array(mask,24,16)
    box=oriented_box(obj,24,16)
    assert box["source"]=="RLE_PIXEL_CELLS"
    assert box["axisAngleDegrees"]==pytest.approx(0)
    assert box["cornersXY"]==[[10,4],[14,4],[14,8],[10,8]]
    assert box["area"]==pytest.approx(16)


def test_obb_outside_is_not_clipped():
    # Triangle near image edge; min-area tie selects a deterministic axis.
    # Search a fixed set of valid triangles to exercise a genuine overhang.
    candidates=[[[0,0],[9,1],[2,8]],[[0,2],[8,0],[9,9]],[[0,1],[6,0],[9,9]],
                [[0,0],[10,3],[9,10]],[[0,3],[8,0],[10,9]]]
    outside=[]
    for points in candidates:
        obj={"id":"a","categoryId":"class-1","points":points}
        box=oriented_box(obj,10,10)
        if not box["withinImage"]:
            outside.append(obj)
            with pytest.raises(GeometryError,match="OUTSIDE_IMAGE"):
                yolo_obb_corners(obj,10,10)
    assert outside


def test_dimensions_and_degenerate_geometry():
    obj=rect("a","class-1",1,1,4,4)
    for w,h in [(0,10),(True,10),(10000,10000)]:
        with pytest.raises(GeometryError):aabb_views(obj,w,h)
    with pytest.raises(GeometryError):oriented_box(dict(obj,points=[[0,0],[1,1],[2,2]]),10,10)


def test_obb_tall_thin_mask_scan_preserves_axes():
    mask=np.zeros((3000,3),np.uint8);mask[100:2999,1:3]=1
    box=oriented_box(raster("a","class-1",mask),3,3000)
    assert box["cornersXY"]==[[1,100],[3,100],[3,2999],[1,2999]]
    assert box["area"]==pytest.approx(5798)


def test_semantic_chunked_counts():
    mask=np.zeros((1025,1025),np.uint8);mask[:2,:]=1
    actual,stats=semantic_mask([raster("a","class-1",mask)],1025,1025,{"class-1":1})
    assert stats["classPixels"]=={"class-1":2050}
    assert stats["ignorePixels"]==actual.size-2050


def test_semantic_conflict_report_first_pair_exact_and_order_independent():
    from backend.studio.cv2d_geometry import SemanticConflictError
    from pycocotools import mask as coco_mask
    objects=[rect("b","class-2",3,3,8,8),rect("a","class-1",1,1,6,6)]
    reports=[]
    for order in (objects,list(reversed(objects))):
        with pytest.raises(SemanticConflictError) as err:
            semantic_mask(order,10,10,{"class-1":1,"class-2":2})
        reports.append(err.value.report)
    assert reports[0]==reports[1]
    report=reports[0]
    assert report["objectIds"]==["a","b"] and report["pixelCount"]==9
    assert report["bboxXYWH"]==[3,3,3,3]
    expected=np.zeros((10,10),np.uint8);expected[3:6,3:6]=1
    np.testing.assert_array_equal(coco_mask.decode(report["maskRle"]),expected)


def test_obb_cyclic_permutation_equivalence():
    points=[[20,20],[28,26],[25,30],[17,24]]
    obj={"id":"a","categoryId":"class-1","points":points}
    first=oriented_box(obj,64,64)
    for i in range(4):
        actual=oriented_box(dict(obj,points=points[i:]+points[:i]),64,64)
        np.testing.assert_allclose(actual["cornersXY"],first["cornersXY"],atol=1e-9)
        assert actual["area"]==pytest.approx(first["area"])


def test_standard_large_semantic_object_inventory():
    # Actual existing 200-object cap, standard 2048x2048, bounded fixture.
    # No claim of 60MP worst-case or interactive latency.
    objects=[rect(f"o{i:03d}","class-1" if i%2==0 else "class-2",
                  (i%20)*100,(i//20)*100,(i%20)*100+10,(i//20)*100+10)
             for i in range(200)]
    mask,stats=semantic_mask(objects,2048,2048,{"class-1":1,"class-2":2})
    assert stats["classPixels"]=={"class-1":10000,"class-2":10000}
    assert stats["ignorePixels"]==2048**2-20000
    assert mask.dtype==np.uint8


def test_obb_complex_contour_5000_vertices():
    # Literal analytic circle support; test limit without a brittle time gate.
    angles=np.arange(5000)*2*np.pi/5000
    points=np.column_stack((1024+800*np.cos(angles),1024+800*np.sin(angles))).tolist()
    box=oriented_box({"id":"circle","categoryId":"class-1","points":points},2048,2048)
    assert box["withinImage"]
    assert box["area"]==pytest.approx(1600**2,rel=2e-6)
    assert Polygon(box["cornersXY"]).buffer(1e-7).covers(Polygon(points))


def test_semantic_chunk_boundary_conflict_and_exact_raster():
    from backend.studio.cv2d_geometry import SemanticConflictError
    h,w=1100,1024
    first=np.zeros((h,w),np.uint8);first[1022:1027,10:20]=1
    second=np.zeros_like(first);second[1025:1030,15:25]=1
    a=raster("a","class-1",first);b=raster("b","class-1",second)
    actual,stats=semantic_mask([a,b],w,h,{"class-1":1,"class-2":2})
    expected=np.where((first|second)>0,1,255).astype(np.uint8)
    np.testing.assert_array_equal(actual,expected)
    assert stats["classPixels"]=={"class-1":90,"class-2":0}
    b["categoryId"]="class-2"
    with pytest.raises(SemanticConflictError) as exc:
        semantic_mask([b,a],w,h,{"class-1":1,"class-2":2})
    assert exc.value.report["pixelCount"]==10
    assert exc.value.report["bboxXYWH"]==[15,1025,5,2]
