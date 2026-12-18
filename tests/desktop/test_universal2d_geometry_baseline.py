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


@pytest.mark.parametrize("kind",["rectangle","thin","hole","multipart","diagonal_touch","ellipse_raster"])
def test_existing_smart_contour_exact_raster_oracle(kind):
    """Independent occupied cells, not an ellipse-tool approximation claim."""
    from backend.studio.smart_contour_geometry import polygon_or_rle
    h,w=97,131
    expected=np.zeros((h,w),np.uint8)
    if kind=="rectangle":
        expected[3:40,7:80]=1
    elif kind=="thin":
        expected[1:96,130]=1
    elif kind=="hole":
        expected[3:40,7:80]=1;expected[10:22,20:40]=0
    elif kind=="multipart":
        expected[3:40,7:80]=1;expected[60:90,100:130]=1
    elif kind=="diagonal_touch":
        expected[10,10]=expected[11,11]=1
    else:
        y,x=np.ogrid[:h,:w]
        expected=((x+0.5-65.0)**2/31.0**2+(y+0.5-48.0)**2/17.0**2<=1).astype(np.uint8)
    actual=polygon_or_rle(expected.copy(),identifier="oracle")
    actual=check(actual,expected)
    raster=coco_mask.decode(coco_stats(actual,w,h)["rle"]).astype(bool)
    reference=expected.astype(bool)
    assert np.count_nonzero(raster^reference)==0
    assert np.count_nonzero(raster&reference)/np.count_nonzero(raster|reference)==1.0
    assert abs(int(raster.sum())-int(reference.sum()))==0
    # Identical occupied-cell sets imply identical pixel-edge boundary and
    # topology, hence symmetric boundary Hausdorff distance exactly zero.
    if kind in {"hole","multipart","diagonal_touch"}:
        assert actual.get("geometryType")=="MASK"


@pytest.mark.parametrize("kind",["polygon","single_pixel","hole_multipart","rle_precedence"])
def test_eng_b1_aabb_independent_occupied_cell_views(kind):
    import copy
    from backend.studio.cv2d_geometry import aabb_views
    w,h=37,23
    mask=np.zeros((h,w),np.uint8)
    obj={"id":"aabb","categoryId":"class-1"}
    if kind=="polygon":
        mask[3:12,5:22]=1
        obj["points"]=[[5,3],[22,3],[22,12],[5,12]]
    elif kind=="single_pixel":
        mask[-1,-1]=1
    elif kind=="hole_multipart":
        mask[2:12,4:17]=1
        mask[5:8,7:11]=0
        mask[-2:,-3:]=1
    else:
        mask[7:10,19:25]=1
        obj["points"]=[[1,1],[4,1],[4,4],[1,4]]
    if kind!="polygon":
        obj["maskRle"]=mask_from_array(mask,w,h)
        if "points" not in obj:obj["geometryType"]="MASK"
    before=copy.deepcopy(obj)
    box,area=independent_stats(mask)
    x,y,bw,bh=box
    value=aabb_views(obj,w,h)
    assert value["cocoXYWH"]==box
    assert value["torchvisionXYXY"]==[x,y,x+bw,y+bh]
    assert value["yoloCXCYWH"]==pytest.approx([(2*x+bw)/(2*w),(2*y+bh)/(2*h),bw/w,bh/h])
    assert value["pixelArea"]==area
    assert obj==before
    if kind=="rle_precedence":assert value["polygonExtremaXYXY"]==[1.,1.,4.,4.]


@pytest.mark.parametrize("kind",["polygon","rle","square"])
def test_eng_b2_oriented_box_independent_rectangle(kind):
    from backend.studio.cv2d_geometry import oriented_box
    import math
    w,h=80,60
    if kind=="polygon":
        a=math.radians(31)
        u=np.array([math.cos(a),math.sin(a)])
        v=np.array([-math.sin(a),math.cos(a)])
        corners=[(np.array([40.,30.])+x*u+y*v).tolist() for x,y in [(-12,-4),(12,-4),(12,4),(-12,4)]]
        obj={"id":"rot","categoryId":"class-1","points":corners}
        area=192
    else:
        mask=np.zeros((h,w),np.uint8)
        width=9 if kind=="square" else 15
        mask[7:16,4:4+width]=1
        obj={"id":"mask","categoryId":"class-1","geometryType":"MASK","maskRle":mask_from_array(mask,w,h)}
        corners=[[4,7],[4+width,7],[4+width,16],[4,16]]
        area=width*9
    result=oriented_box(obj,w,h)
    assert result["area"]==pytest.approx(area)
    assert result["withinImage"]
    assert result==oriented_box(obj,w,h)
    for p in corners:
        assert min(np.linalg.norm(np.array(p)-np.array(q)) for q in result["cornersXY"])<1e-8
    if kind=="square":assert result["axisAngleDegrees"]==0.


@pytest.mark.parametrize("many_classes",[False,True])
def test_eng_b3_semantic_ignore_union_and_conflict(many_classes):
    from backend.studio.cv2d_geometry import semantic_draft_view,SemanticConflictError
    w,h=16,12
    def region(identifier,category,x0,y0,x1,y1):
        m=np.zeros((h,w),np.uint8);m[y0:y1,x0:x1]=1
        return {"id":identifier,"categoryId":category,"geometryType":"MASK","maskRle":mask_from_array(m,w,h)}
    mapping={"a":1,"b":2}
    if many_classes:mapping.update({f"extra{i}":i for i in range(3,256)})
    objects=[region("r1","a",1,1,7,6),region("r2","a",5,3,9,8),
             region("bound","b",3,2,6,5)]
    intent={"r1":{"intent":"REGION_CONTOUR"},"r2":{"intent":"REGION_CONTOUR"},
            "bound":{"intent":"AXIS_ALIGNED_BOUND"}}
    output,stats=semantic_draft_view(objects,w,h,mapping,intent,background_confirmed=True)
    ignore=65535 if many_classes else 255
    expected=np.full((h,w),ignore,dtype=np.uint16 if many_classes else np.uint8)
    expected[1:6,1:7]=1;expected[3:8,5:9]=1;expected[2:5,3:6]=ignore
    np.testing.assert_array_equal(output,expected)
    assert stats["excludedObjectIds"]==["bound"] and not stats["backgroundConfirmed"]
    assert stats["backgroundPixels"]==0 and stats["ignorePixels"]==int((expected==ignore).sum())
    assert stats["classPixels"]["a"]==int((expected==1).sum())
    intent["bound"]["intent"]="REGION_CONTOUR"
    with pytest.raises(SemanticConflictError) as exc:
        semantic_draft_view(objects,w,h,mapping,intent)
    assert set(exc.value.report["objectIds"])=={"bound","r1"}
    output,stats=semantic_draft_view(objects[:2],w,h,mapping,intent,background_confirmed=True)
    assert stats["backgroundConfirmed"] and stats["backgroundPixels"]>0
    assert not stats["trainingEligible"] and not stats["reviewVerified"]


@pytest.mark.parametrize("bounds",[(2,3,28,21),(5.25,4.5,31.75,10.25),(10,10,11,11),(0,0,37,23),(14.2,2.3,15.8,22.7)])
def test_eng_c1_ellipse_exact_analytic_raster(bounds):
    from backend.studio.cv2d_geometry import ellipse_candidate
    w,h=37,23
    x,y,u,v=bounds
    # Independent scalar reference, pixel centers in canonical coordinates.
    expected=np.array([[int(((2*i+1-x-u)/(u-x))**2+((2*j+1-y-v)/(v-y))**2<=1)
                        for i in range(w)] for j in range(h)],dtype=np.uint8)
    result=ellipse_candidate(bounds,w,h,"ellipse","class-1",{"class-1":"Object"})
    np.testing.assert_array_equal(coco_mask.decode(coco_stats(result["object"],w,h)["rle"]),expected)
    assert result["xorPixels"]==0 and result["referenceArea"]==int(expected.sum())
    if result["representation"]=="POLYGON":
        assert result["boundaryUpperBound"]<=.5
        assert 3<=len(result["object"]["points"])<=5000
    else:assert result["object"]["geometryType"]=="MASK"


def test_eng_c1_circle_reverse_drag_and_reject():
    from backend.studio.cv2d_geometry import ellipse_bounds,ellipse_candidate
    assert ellipse_bounds((20,20),(2,8),37,23,circle=True)==(8,8,20,20)
    assert ellipse_bounds((2,3),(20,20),37,23,circle=True)==(2,3,19,20)
    with pytest.raises(GeometryError):ellipse_bounds((2,3),(2,10),37,23)
    with pytest.raises(GeometryError):ellipse_bounds((2,3),(38,10),37,23)
    with pytest.raises(GeometryError,match="ELLIPSE_EMPTY_RASTER"):
        ellipse_candidate((.01,.01,.1,.1),37,23,"empty","class-1",{"class-1":"Object"})


@pytest.mark.parametrize("reverse",[False,True])
def test_eng_c2_lasso_dense_trace_exact_rectangle(reverse):
    from backend.studio.cv2d_geometry import lasso_candidate
    w,h=64,48
    trace=[[x,5] for x in range(5,40)]+[[40,y] for y in range(5,30)]+[
        [x,30] for x in range(40,5,-1)]+[[5,y] for y in range(30,5,-1)]
    if reverse:trace.reverse()
    trace=trace+[trace[0],trace[0]]
    expected=np.zeros((h,w),np.uint8);expected[5:30,5:40]=1
    result=lasso_candidate(trace,w,h,"lasso","class-1",{"class-1":"Object"})
    assert result["representation"]=="POLYGON"
    assert len(result["object"]["points"])==4
    assert result["xorPixels"]==0 and result["boundaryUpperBound"]==0.
    np.testing.assert_array_equal(coco_mask.decode(coco_stats(result["object"],w,h)["rle"]),expected)


@pytest.mark.parametrize("trace",[
    [[1,1],[15,15],[1,15],[15,1]],
    [[1,1],[2,2],[3,3]],
    [[1,1],[65,1],[2,3]],
    [[1,1],[5,1],[1,1],[5,5],[1,5]],
    [[1,1]]*10001,
])
def test_eng_c2_lasso_reject_invalid_original_trace(trace):
    from backend.studio.cv2d_geometry import lasso_candidate
    with pytest.raises(GeometryError):
        lasso_candidate(trace,64,48,"bad","class-1",{"class-1":"Object"})


def test_eng_c2_lasso_exact_fallback_and_candidate_budget(monkeypatch):
    from backend.studio import cv2d_geometry as g
    trace=[[2,2],[20,2],[20,20],[2,20]]
    # Force rejection of simplified and original polygon by the boundary
    # gate to exercise exact RLE fallback, without changing reference raster.
    monkeypatch.setattr(g,"_lasso_boundary_bound",lambda *a:float("inf"))
    result=g.lasso_candidate(trace,32,32,"rle","class-1",{"class-1":"Object"})
    expected=np.zeros((32,32),np.uint8);expected[2:20,2:20]=1
    assert result["representation"]=="RLE"
    np.testing.assert_array_equal(coco_mask.decode(coco_stats(result["object"],32,32)["rle"]),expected)
    monkeypatch.setattr(g,"LASSO_CANDIDATE_BYTES",1)
    with pytest.raises(GeometryError,match="LASSO_CANDIDATE_BUDGET"):
        g.lasso_candidate(trace,32,32,"rle","class-1",{"class-1":"Object"})
    with pytest.raises(GeometryError,match="LASSO_RESOURCE_BUDGET"):
        g.lasso_candidate(trace,32,32,"rle","class-1",{"class-1":"Object"},budget_bytes=1)


@pytest.mark.parametrize("angle",[0,29,90,137,179,-45,-117,-179])
@pytest.mark.parametrize("size",[(26,13),(15,15),(15,15.00001)])
def test_eng_c3_manual_obb_independent_axes_and_inverse(angle,size):
    import math
    from backend.studio.cv2d_geometry import manual_obb_points,manual_obb_frame,oriented_box
    bw,bh=size;cx,cy=50.,40.;a=math.radians(angle)
    points=manual_obb_points((cx,cy,bw,bh,a),100,80)
    # Independent rotate-and-inverse oracle: each vertex must land on
    # the explicit local offsets, not on the derived fitted OBB.
    p=np.asarray(points);d=p-[cx,cy]
    matrix=np.array([[math.cos(a),-math.sin(a)],[math.sin(a),math.cos(a)]])
    np.testing.assert_allclose(d@matrix,[[-bw/2,-bh/2],[bw/2,-bh/2],[bw/2,bh/2],[-bw/2,bh/2]],atol=1e-10)
    e=p[1]-p[0];f=p[3]-p[0]
    assert float(e@f)==pytest.approx(0.,abs=1e-10)
    obj={"id":"manual","categoryId":"class-1","points":points}
    claim={"intent":"ORIENTED_BOUND","sourceTool":"OBB"}
    recovered=manual_obb_frame(obj,claim,100,80)
    assert recovered is not None
    np.testing.assert_allclose(manual_obb_points(recovered,100,80),points,atol=1e-10)
    assert oriented_box(obj,100,80)["area"]==pytest.approx(bw*bh)
    # Normalization is only a numeric check; existing exporter stays
    # governed by its own profile contract, not the manual editor.
    normalized=p/[100,80]
    np.testing.assert_allclose(normalized*[100,80],p,atol=1e-12)
    for operation,expected in (
        ("HFLIP",np.column_stack((100-p[:,0],p[:,1]))),
        ("ROTATE_90_CW",np.column_stack((80-p[:,1],p[:,0])))):
        transformed,w,h=transform_objects([obj],100,80,operation)
        np.testing.assert_allclose(transformed[0]["points"],expected,atol=1e-10)


@pytest.mark.parametrize("handle,local_delta,want",[
    ("NW",(2,3),(-8,-2,10,5)),("N",(2,3),(-10,-2,10,5)),
    ("NE",(2,3),(-10,-2,12,5)),("E",(2,3),(-10,-5,12,5)),
    ("SE",(2,3),(-10,-5,12,8)),("S",(2,3),(-10,-5,10,8)),
    ("SW",(2,3),(-8,-5,10,8)),("W",(2,3),(-8,-5,10,5)),
    ("MOVE",(2,3),(-8,-2,12,8))])
def test_eng_c3_local_resize_stable_opposite_edges(handle,local_delta,want):
    import math
    from backend.studio.cv2d_geometry import manual_obb_edit,manual_obb_points
    a=math.radians(37);center=np.array([50.,40.])
    matrix=np.array([[math.cos(a),-math.sin(a)],[math.sin(a),math.cos(a)]])
    delta=matrix@np.array(local_delta)
    updated=manual_obb_edit((50.,40.,20.,10.,a),handle,center,center+delta,100,80)
    p=np.asarray(manual_obb_points(updated,100,80))
    x,y,u,v=want
    np.testing.assert_allclose((p-center)@matrix,[[x,y],[u,y],[u,v],[x,v]],atol=1e-10)


def test_eng_c3_manual_obb_rotation_snap_and_provenance():
    import math
    from backend.studio.cv2d_geometry import manual_obb_edit,manual_obb_points,manual_obb_frame
    frame=(50.,40.,20.,10.,0.)
    a=math.radians(22)
    rotated=manual_obb_edit(frame,"ROTATE",(50,20),(50+20*math.sin(a),40-20*math.cos(a)),100,80,snap=True)
    assert rotated[:4]==frame[:4]
    assert math.degrees(rotated[4])==pytest.approx(15)
    obj={"points":manual_obb_points(rotated,100,80)}
    claim={"intent":"ORIENTED_BOUND","sourceTool":"OBB"}
    assert manual_obb_frame(obj,None,100,80) is None
    assert manual_obb_frame(dict(obj,maskRle={}),claim,100,80) is None
    altered=[p[:] for p in obj["points"]];altered[2][0]+=.01
    assert manual_obb_frame({"points":altered},claim,100,80) is None
    assert manual_obb_frame({"points":[obj["points"][i] for i in (0,2,1,3)]},claim,100,80) is None
    for handle,target in (("W",(75,40)),("MOVE",(-100,40)),("ROTATE",(50,40))):
        with pytest.raises(GeometryError):manual_obb_edit(frame,handle,(50,40) if handle!="ROTATE" else (50,20),target,100,80)
    with pytest.raises(GeometryError):manual_obb_points((5.,5.,20.,10.,a),100,80)

def test_iste_identity_candidate_merge_split_replay():
    import copy
    from backend.studio.cv2d_geometry import iste_identity_candidate,iste_replay_identity
    from backend.studio.training_class_mapping import canonical,digest
    h,w=9,12
    categories={"class-1":"A","class-2":"B"}
    a=np.zeros((h,w),np.uint8);a[1:6,1:5]=1
    b=np.zeros_like(a);b[3:7,3:8]=1
    locked=np.zeros_like(a);locked[:,10:]=1
    def obj(i,c,m):
        return {"id":i,"categoryId":c,"geometryType":"MASK","maskRle":mask_from_array(m,w,h)}
    objects=[obj("a","class-1",a),obj("b","class-1",b),obj("locked","class-2",locked)]
    claims={o["id"]:{"intent":"REGION_CONTOUR","sourceTool":"BRUSH"} for o in objects}
    original=copy.deepcopy(objects)
    mismatch=copy.deepcopy(claims);mismatch["a"]["sourceTool"]="DRAW"
    with pytest.raises(GeometryError,match="ISTE_MERGE_INTENT_MISMATCH"):
        iste_identity_candidate(objects,w,h,categories,mismatch,{"locked"},"merge",["b","a"],"b")
    assert objects==original
    merged=iste_identity_candidate(objects,w,h,categories,claims,{"locked"},"merge",["b","a"],"b")
    assert objects==original and [o["id"] for o in merged["objects"]]==["b","locked"]
    assert merged["objects"][1]==objects[2]
    np.testing.assert_array_equal(coco_mask.decode(coco_stats(merged["objects"][0],w,h)["rle"]),a|b)
    binding=merged["binding"]
    assert binding["lineage"]==[{"outputId":"b","sourceIds":["a","b"]}]
    assert binding["beforeSha256"]==digest(canonical(objects))
    assert binding["afterSha256"]==digest(canonical(merged["objects"]))
    assert iste_replay_identity(objects,w,h,categories,claims,{"locked"},binding)==merged["objects"]
    tampered=copy.deepcopy(binding);tampered["lineage"][0]["sourceIds"]=["b"]
    with pytest.raises(GeometryError,match="EVIDENCE_MISMATCH"):
        iste_replay_identity(objects,w,h,categories,claims,{"locked"},tampered)
    m=merged["objects"];current={i:claims[i] for i in ("b","locked")}
    selector=np.zeros_like(a);selector[:,5:]=1
    selected=mask_from_array(selector,w,h)
    parts=iste_identity_candidate(m,w,h,categories,current,{"locked"},"split",["b"],"b",
                                  new_id="c",new_category="class-2",selector=selected)
    out={o["id"]:o for o in parts["objects"]}
    assert set(out)=={"b","c","locked"} and out["locked"]==objects[2]
    np.testing.assert_array_equal(coco_mask.decode(coco_stats(out["b"],w,h)["rle"]),(a|b)&~selector.astype(bool))
    np.testing.assert_array_equal(coco_mask.decode(coco_stats(out["c"],w,h)["rle"]),(a|b)&selector)
    assert parts["binding"]["lineage"]==[{"outputId":"b","sourceIds":["b"]},{"outputId":"c","sourceIds":["b"]}]
    assert iste_replay_identity(m,w,h,categories,current,{"locked"},parts["binding"])==parts["objects"]
    parts["objects"][1]["id"]="changed"
    assert m[1]["id"]=="locked"


def test_iste_identity_candidate_denials_leave_source_unchanged():
    import copy
    from backend.studio.cv2d_geometry import iste_identity_candidate
    w=h=8
    categories={"class-1":"A","class-2":"B"}
    objects=validate_objects([
        {"id":"a","categoryId":"class-1","points":[[0,0],[4,0],[4,4],[0,4]]},
        {"id":"b","categoryId":"class-2","points":[[4,0],[8,0],[8,4],[4,4]]}],w,h,categories)
    claims={o["id"]:{"intent":"REGION_CONTOUR","sourceTool":"DRAW"} for o in objects}
    original=copy.deepcopy(objects)
    with pytest.raises(ValueError,match="ISTE_MERGE"):
        iste_identity_candidate(objects,w,h,categories,claims,set(),"merge",["a","b"],"a")
    with pytest.raises(ValueError,match="ISTE_TARGET"):
        iste_identity_candidate(objects,w,h,categories,claims,{"a"},"merge",["a","b"],"a")
    with pytest.raises(ValueError,match="ISTE_SPLIT_IDENTITY"):
        iste_identity_candidate(objects,w,h,categories,claims,set(),"split",["a"],"a",
                                new_id="b",new_category="class-1",selector=mask_from_array(np.ones((h,w),np.uint8),w,h))
    with pytest.raises(ValueError,match="ISTE_SPLIT_EMPTY"):
        iste_identity_candidate(objects,w,h,categories,claims,set(),"split",["a"],"a",
                                new_id="c",new_category="class-1",selector=mask_from_array(np.ones((h,w),np.uint8),w,h))
    assert objects==original

def test_iste_closed_fill_spatial_chain_replay():
    import copy
    from backend.studio.cv2d_geometry import iste_spatial_candidate,iste_replay_spatial
    from backend.studio.cv2d_revision_draft import build_iste_operation_chain,verify_iste_operation_chain
    from backend.studio.segmentation import ImageIdentity
    w=h=12
    categories={"a":"A"}
    mask=np.zeros((h,w),np.uint8);mask[2:10,2:10]=1;mask[4:7,4:7]=0
    obj={"id":"ring","categoryId":"a","geometryType":"MASK","maskRle":mask_from_array(mask,w,h)}
    objects=[obj];claims={"ring":{"intent":"REGION_CONTOUR","sourceTool":"BRUSH"}}
    result=iste_spatial_candidate(objects,w,h,categories,claims,set(),"fill","ring",seed=[5,5])
    expected=mask.copy();expected[4:7,4:7]=1
    np.testing.assert_array_equal(coco_mask.decode(coco_stats(result["objects"][0],w,h)["rle"]),expected)
    binding=result["binding"]
    assert iste_replay_spatial(objects,w,h,categories,claims,set(),binding)==result["objects"]
    tampered=copy.deepcopy(binding);tampered["afterSha256"]="0"*64
    with pytest.raises(ValueError,match="EVIDENCE_MISMATCH"):
        iste_replay_spatial(objects,w,h,categories,claims,set(),tampered)
    with pytest.raises(ValueError,match="ISTE_FILL_OPEN"):
        iste_spatial_candidate(objects,w,h,categories,claims,set(),"fill","ring",seed=[0,0])
    with pytest.raises(ValueError,match="ISTE_TARGET"):
        iste_spatial_candidate(objects,w,h,categories,claims,{"ring"},"fill","ring",seed=[5,5])
    identity=ImageIdentity("fill-fixture","a"*64,2,w,h)
    args=(identity,"b"*64,"c"*64,categories,objects,claims,set())
    raw,sha,final,intent=build_iste_operation_chain(*args,[{"kind":"FILL","evidence":binding}])
    assert intent==claims and final==result["objects"]
    assert verify_iste_operation_chain(raw,sha,*args,final,intent)==(final,intent)
    assert objects==[obj]

def test_iste_gap_spatial_replay_leaves_equal_distance_pixels_unowned():
    from collections import deque
    from backend.studio.cv2d_geometry import iste_spatial_candidate,iste_replay_spatial
    w=h=12
    categories={"a":"A","b":"B"}
    yy,xx=np.indices((h,w))
    support=(xx>=2)&(xx<9)&(yy>=2)&(yy<9)
    gap=(xx>=4)&(xx<7)&(yy>=4)&(yy<7)
    left=(support&~gap&(xx+yy<10)).astype(np.uint8)
    right=(support&~gap&(xx+yy>=10)).astype(np.uint8)
    def obj(i,m):
        return {"id":i,"categoryId":i,"geometryType":"MASK","maskRle":mask_from_array(m,w,h)}
    objects=[obj("a",left),obj("b",right)]
    claims={o["id"]:{"intent":"REGION_CONTOUR","sourceTool":"BRUSH"} for o in objects}
    result=iste_spatial_candidate(objects,w,h,categories,claims,set(),"gap","a",other_id="b",seed=[5,5])
    # Independent shortest-distance oracle from the fixed territory boundary.
    def distances(mask):
        dist=np.full((h,w),999,dtype=int)
        q=deque()
        for y,x in zip(*np.where(gap)):
            if any(mask[v,u] for v,u in ((y-1,x),(y+1,x),(y,x-1),(y,x+1))):
                dist[y,x]=1;q.append((y,x))
        while q:
            y,x=q.popleft()
            for v,u in ((y-1,x),(y+1,x),(y,x-1),(y,x+1)):
                if gap[v,u] and dist[v,u]>dist[y,x]+1:
                    dist[v,u]=dist[y,x]+1;q.append((v,u))
        return dist
    a,b=distances(left),distances(right)
    assert np.any(gap&(a==b)) and np.any(gap&(a!=b))
    out={o["id"]:coco_mask.decode(coco_stats(o,w,h)["rle"]).astype(bool) for o in result["objects"]}
    np.testing.assert_array_equal(out["a"],left.astype(bool)|(gap&(a<b)))
    np.testing.assert_array_equal(out["b"],right.astype(bool)|(gap&(b<a)))
    assert not np.any(out["a"]&out["b"])
    assert not np.any((out["a"]|out["b"])&gap&(a==b))
    assert iste_replay_spatial(objects,w,h,categories,claims,set(),result["binding"])==result["objects"]
    with pytest.raises(ValueError,match="ISTE_TARGET"):
        iste_spatial_candidate(objects,w,h,categories,claims,{"b"},"gap","a",other_id="b",seed=[5,5])

def test_iste_prepared_magnetic_hysteresis_and_release():
    from backend.studio.cv2d_geometry import iste_magnetic_context,iste_magnetic_snap,iste_magnetic_vertex
    w,h=40,30
    a=np.zeros((h,w),np.uint8);a[5:25,3:20]=1
    b=np.zeros_like(a);b[8:20,30:35]=1
    def obj(i,c,m):
        return {"id":i,"categoryId":c,"geometryType":"MASK","maskRle":mask_from_array(m,w,h)}
    objects=[obj("foreign","a",a),obj("selected","b",b)]
    prepared=iste_magnetic_context(objects,w,h,"selected",set())
    point,edge=iste_magnetic_snap(prepared,[25.,15.5],1.)
    assert point==[20.,15.5] and edge is not None
    assert iste_magnetic_snap(prepared,[27.,15.5],1.,edge)==([20.,15.5],edge)
    assert iste_magnetic_snap(prepared,[27.,15.5],1.)==([27.,15.5],None)
    assert iste_magnetic_snap(prepared,[29.,15.5],1.,edge)==([29.,15.5],None)
    assert iste_magnetic_vertex(objects,w,h,"selected",[25.,15.5],1.,set())==point
    assert iste_magnetic_snap(iste_magnetic_context(objects,w,h,"selected",{"foreign"}),[25.,15.5],1.)==([25.,15.5],None)

def test_iste_manual_operation_chain_replays_native_edit_and_delete():
    from backend.studio.cv2d_geometry import iste_manual_candidate,iste_replay_manual
    from backend.studio.cv2d_revision_draft import build_iste_operation_chain,verify_iste_operation_chain
    from backend.studio.segmentation import ImageIdentity
    w=h=16;categories={"a":"A","b":"B"}
    objects=validate_objects([{"id":"a","categoryId":"a","points":[[1,1],[5,1],[5,5],[1,5]]},
        {"id":"b","categoryId":"b","points":[[8,1],[12,1],[12,5],[8,5]]}],w,h,categories)
    claims={o["id"]:{"intent":"REGION_CONTOUR","sourceTool":"DRAW"} for o in objects}
    candidate=dict(objects[0],points=[[1,1],[6,1],[6,5],[1,5]])
    after,intent,event=iste_manual_candidate(objects,w,h,categories,claims,set(),"POLYGON_EDIT",candidate)
    assert after!=objects and intent==claims and after[1]==objects[1]
    final,final_intent,delete=iste_manual_candidate(after,w,h,categories,intent,set(),"DELETE","b")
    assert [o["id"] for o in final]==["a"] and set(final_intent)=={"a"}
    identity=ImageIdentity("manual-fixture","a"*64,2,w,h)
    args=(identity,"b"*64,"c"*64,categories,objects,claims,set())
    raw,sha,out,out_claims=build_iste_operation_chain(*args,[{"kind":"MANUAL","evidence":event},
                                                         {"kind":"MANUAL","evidence":delete}])
    assert (out,out_claims)==(final,final_intent)
    assert verify_iste_operation_chain(raw,sha,*args,final,final_intent)==(final,final_intent)
    with pytest.raises(ValueError,match="ISTE_TARGET"):
        iste_manual_candidate(objects,w,h,categories,claims,{"a"},"POLYGON_EDIT",candidate)
    with pytest.raises(ValueError,match="ISTE_MANUAL_EVIDENCE_MISMATCH"):
        iste_replay_manual(objects,w,h,categories,claims,set(),dict(event,afterSha256="0"*64))

def test_iste_manual_transfer_invalidates_changed_donor_and_recover_preserves_claim():
    from backend.studio.cv2d_geometry import iste_manual_candidate,iste_replay_manual
    w=h=20;categories={"a":"A","b":"B"}
    mask=np.zeros((h,w),np.uint8);mask[2:10,2:10]=1
    objects=[{"id":"a","categoryId":"a","geometryType":"MASK","maskRle":mask_from_array(mask,w,h)}]
    claims={"a":{"intent":"REGION_CONTOUR","sourceTool":"BRUSH"}}
    recovered,intent,event=iste_manual_candidate(objects,w,h,categories,claims,set(),"RECOVER","a")
    assert recovered!=objects and intent==claims and recovered[0].get("points")
    np.testing.assert_array_equal(coco_mask.decode(coco_stats(recovered[0],w,h)["rle"]),mask)
    assert iste_replay_manual(objects,w,h,categories,claims,set(),event)==(recovered,intent)
    candidate={"id":"b","categoryId":"b","points":[[8,4],[12,4],[12,8],[8,8]]}
    out,updated,event=iste_manual_candidate(recovered,w,h,categories,intent,set(),"TRANSFER",candidate)
    assert updated["a"]=={"intent":"UNKNOWN","sourceTool":"UNKNOWN"}
    assert updated["b"]=={"intent":"REGION_CONTOUR","sourceTool":"DRAW"}
    assert iste_replay_manual(recovered,w,h,categories,intent,set(),event)==(out,updated)

def test_iste_arbitrary_polygon_partition_exact_conservation():
    from backend.studio.cv2d_geometry import iste_partition_selector,iste_identity_candidate,iste_replay_identity
    w=h=16;categories={"a":"A"}
    objects=validate_objects([{"id":"a","categoryId":"a","points":[[2,2],[13,2],[13,13],[2,13]]}],w,h,categories)
    claims={"a":{"intent":"REGION_CONTOUR","sourceTool":"DRAW"}}
    selector=iste_partition_selector([[1,1],[12,4],[4,12]],w,h,"a",categories)
    result=iste_identity_candidate(objects,w,h,categories,claims,set(),"split",["a"],"a",
                    new_id="new",new_category="a",selector=selector)
    source=coco_mask.decode(coco_stats(objects[0],w,h)["rle"]).astype(bool)
    part=coco_mask.decode({"size":[h,w],"counts":selector["counts"].encode("ascii")}).astype(bool)
    out={o["id"]:coco_mask.decode(coco_stats(o,w,h)["rle"]).astype(bool) for o in result["objects"]}
    np.testing.assert_array_equal(out["a"],source&~part)
    np.testing.assert_array_equal(out["new"],source&part)
    assert out["a"].any() and out["new"].any()
    assert iste_replay_identity(objects,w,h,categories,claims,set(),result["binding"])==result["objects"]

def test_iste_manual_stroke_evidence_rejects_reversed_direction():
    from backend.studio.cv2d_geometry import iste_manual_candidate
    w=h=16;categories={"a":"A"}
    base=np.zeros((h,w),np.uint8);base[4:10,4:10]=1
    larger=base.copy();larger[4:10,10:12]=1
    smaller=base.copy();smaller[4:10,4:6]=0
    def obj(mask):
        return {"id":"a","categoryId":"a","geometryType":"MASK","maskRle":mask_from_array(mask,w,h)}
    objects=[obj(base)]
    claims={"a":{"intent":"REGION_CONTOUR","sourceTool":"BRUSH"}}
    for tool,bad,good in (("BRUSH",smaller,larger),("ERASER",larger,smaller)):
        with pytest.raises(ValueError,match="ISTE_MANUAL_STROKE_DIRECTION"):
            iste_manual_candidate(objects,w,h,categories,claims,set(),tool,obj(bad))
        out,_,_=iste_manual_candidate(objects,w,h,categories,claims,set(),tool,obj(good))
        np.testing.assert_array_equal(coco_mask.decode(coco_stats(out[0],w,h)["rle"]),good)
        assert objects==[obj(base)]
    with pytest.raises(ValueError,match="ISTE_MANUAL_POLYGON_REQUIRED"):
        iste_manual_candidate([],w,h,categories,{},set(),"DRAW",obj(base))

def test_iste_sparse_large_region_and_snap_without_full_decode(monkeypatch):
    from backend.studio.cv2d_geometry import iste_region_candidate,iste_validate_draft,iste_magnetic_context,iste_magnetic_snap
    from backend.studio.iste_geometry import Mask,Budget,encode
    w,h=10000,6000;cats={"a":"A","b":"B"}
    # Exact foreign rectangle, represented without a full-frame array.
    x,y=8000,4000
    raw=encode(h,w,((col*h+y,col*h+y+20) for col in range(x,x+20)),Budget(100000,100000))
    foreign={"id":"foreign","categoryId":"a","geometryType":"MASK",
             "maskRle":{"size":[h,w],"counts":raw.counts}}
    candidate={"id":"new","categoryId":"b","points":[[x+10,y],[x+30,y],[x+30,y+20],[x+10,y+20]]}
    claims={"foreign":{"intent":"REGION_CONTOUR","sourceTool":"BRUSH"}}
    def deny_decode(*args,**kwargs):
        pytest.fail("Sparse large-image kernel requested dense decode")
    monkeypatch.setattr(coco_mask,"decode",deny_decode)
    iste_validate_draft([foreign],w,h,cats)
    result=iste_region_candidate([foreign],candidate,w,h,cats,claims,set(),"protect",preview=False)
    assert result["objects"][0]==foreign and result["before"] is None
    clipped=result["objects"][1]
    assert clipped["geometryType"]=="MASK"
    assert coco_stats(clipped,w,h,decode_mask=False)["area"]==200
    assert coco_stats(foreign,w,h,decode_mask=False)["area"]==400
    # Independent canonical COCO intersection, not the planner's interval algebra.
    assert int(coco_mask.area(coco_mask.merge([
        coco_stats(foreign,w,h,decode_mask=False)["rle"],
        coco_stats(clipped,w,h,decode_mask=False)["rle"]],intersect=True)))==0
    prepared=iste_magnetic_context(result["objects"],w,h,"new",set())
    snapped,edge=iste_magnetic_snap(prepared,[x+21.,y+10.5],1.)
    assert edge is not None and snapped==[x+20.,y+10.5]
    with pytest.raises(ValueError,match="ISTE_EDITOR_PREVIEW_LIMIT"):
        iste_region_candidate([foreign],candidate,w,h,cats,claims,set(),"protect",preview=True)

def test_iste_large_exact_local_preview_and_recovery(monkeypatch):
    from backend.studio.cv2d_geometry import iste_local_preview,iste_region_candidate,iste_recover_polygon
    from backend.studio.iste_geometry import Budget,encode
    w,h=10000,6000;x,y=8000,4000;cats={"a":"A","b":"B"}
    raw=encode(h,w,((col*h+y,col*h+y+20) for col in range(x,x+20)),Budget(100000,100000))
    foreign={"id":"foreign","categoryId":"a","geometryType":"MASK","maskRle":{"size":[h,w],"counts":raw.counts}}
    claims={"foreign":{"intent":"REGION_CONTOUR","sourceTool":"BRUSH"}}
    candidate={"id":"new","categoryId":"b","points":[[x+10,y],[x+30,y],[x+30,y+20],[x+10,y+20]]}
    original=coco_mask.decode
    def bounded_decode(rle,*args,**kwargs):
        assert rle["size"][0]*rle["size"][1]<=2_000_000
        return original(rle,*args,**kwargs)
    monkeypatch.setattr(coco_mask,"decode",bounded_decode)
    result=iste_region_candidate([foreign],candidate,w,h,cats,claims,set(),"protect",preview=False)
    p=iste_local_preview([foreign],result["objects"],w,h,cats,result["changes"])
    assert p["previewBox"]==[x+20,y,10,20]
    assert p["before"].shape==(20,10) and np.all(p["before"]==255)
    assert np.all(p["after"]==2)
    recovered=iste_recover_polygon(foreign,w,h,cats)
    assert recovered.get("points") and recovered["id"]=="foreign"
    assert coco_stats(recovered,w,h,decode_mask=False)["rle"]["counts"].decode("ascii")==raw.counts
    assert iste_recover_polygon(foreign,w,h,cats)==recovered

def test_iste_large_sparse_identity_and_morphology(monkeypatch):
    from backend.studio.cv2d_geometry import iste_identity_candidate,iste_replay_identity,iste_spatial_candidate,iste_replay_spatial
    from backend.studio.iste_geometry import Budget,encode
    w,h=10000,6000;x,y=8000,4000;cats={"a":"A"}
    def obj(i,left,right):
        m=encode(h,w,((col*h+y,col*h+y+20) for col in range(left,right)),Budget(100000,100000))
        return {"id":i,"categoryId":"a","geometryType":"MASK","maskRle":{"size":[h,w],"counts":m.counts}}
    objects=[obj("a",x,x+10),obj("b",x+10,x+20)]
    claims={o["id"]:{"intent":"REGION_CONTOUR","sourceTool":"BRUSH"} for o in objects}
    decode=coco_mask.decode
    def bounded(rle,*args,**kwargs):
        assert rle["size"][0]*rle["size"][1]<=2_000_000
        return decode(rle,*args,**kwargs)
    monkeypatch.setattr(coco_mask,"decode",bounded)
    merged=iste_identity_candidate(objects,w,h,cats,claims,set(),"merge",["a","b"],"a")
    assert merged["objects"]==[obj("a",x,x+20)]
    assert iste_replay_identity(objects,w,h,cats,claims,set(),merged["binding"])==merged["objects"]
    selected=obj("selector",x+10,x+20)["maskRle"]
    split=iste_identity_candidate(merged["objects"],w,h,cats,{"a":claims["a"]},set(),"split",["a"],"a",
                                  new_id="b",new_category="a",selector=selected)
    assert split["objects"]==objects
    out=iste_spatial_candidate([objects[0]],w,h,cats,{"a":claims["a"]},set(),"expand","a",radius=1)
    assert out["changes"][0]["after"]==260
    assert out["changes"][0]["afterTopology"]==[1,0]
    assert iste_replay_spatial([objects[0]],w,h,cats,{"a":claims["a"]},set(),out["binding"])==out["objects"]

@pytest.mark.parametrize("operation",["fill","gap"])
def test_iste_large_closed_component_exact_and_replay(operation,monkeypatch):
    from backend.studio.cv2d_geometry import iste_spatial_candidate,iste_replay_spatial
    from backend.studio.iste_geometry import Mask,Budget
    from backend.studio.iste_runtime import lift,crop
    from backend.studio.iste_spatial import encoded,dense
    h,w=6000,10000;x,y=8000,4000;cats={"a":"A","b":"B"}
    def q():return Budget(50_000_000,50_000_000)
    yy,xx=np.indices((12,12))
    support=(xx>=2)&(xx<9)&(yy>=2)&(yy<9)
    gap=(xx>=4)&(xx<7)&(yy>=4)&(yy<7)
    local=[("a",support&~gap)] if operation=="fill" else [
        ("a",support&~gap&(xx+yy<10)),("b",support&~gap&(xx+yy>=10))]
    def obj(i,m):
        return {"id":i,"categoryId":i,"geometryType":"MASK",
                "maskRle":{"size":[m.height,m.width],"counts":m.counts}}
    small=[obj(i,encoded(m.astype(np.uint8),q())) for i,m in local]
    claims={o["id"]:{"intent":"REGION_CONTOUR","sourceTool":"BRUSH"} for o in small}
    args={"other_id":"b"} if operation=="gap" else {}
    expected=iste_spatial_candidate(small,12,12,cats,claims,set(),operation,"a",seed=[5,5],**args)
    objects=[obj(i,lift(encoded(m.astype(np.uint8),q()),Mask(h,w,""),(x,y,12,12),q())) for i,m in local]
    decode=coco_mask.decode
    def bounded(rle,*args,**kwargs):
        assert rle["size"][0]*rle["size"][1]<=2_000_000
        return decode(rle,*args,**kwargs)
    monkeypatch.setattr(coco_mask,"decode",bounded)
    out=iste_spatial_candidate(objects,w,h,cats,claims,set(),operation,"a",seed=[x+5,y+5],**args)
    for a,b in zip(expected["objects"],out["objects"]):
        m=Mask(h,w,b["maskRle"]["counts"])
        np.testing.assert_array_equal(dense(crop(m,(x,y,12,12),q()),q()),
                                      decode(coco_stats(a,12,12)["rle"]))
    assert iste_replay_spatial(objects,w,h,cats,claims,set(),out["binding"])==out["objects"]
    with pytest.raises(ValueError,match="ISTE_FILL_OPEN"):
        iste_spatial_candidate(objects,w,h,cats,claims,set(),operation,"a",seed=[x,y],**args)


def test_iste_large_sparse_ai_evidence_replay(monkeypatch):
    from backend.studio.cv2d_geometry import iste_region_candidate,iste_local_preview
    from backend.studio.segmentation import ImageIdentity,Proposal,Prompts
    from backend.studio.ai_provenance import prepare_iste,rebuild_iste
    from backend.studio.iste_geometry import Budget,encode
    w,h=10000,6000;x,y=8000,4000;cats={"a":"A"}
    m=encode(h,w,((col*h+y,col*h+y+20) for col in range(x,x+20)),Budget(100000,100000))
    image=ImageIdentity("large-ai","a"*64,2,w,h)
    proposal=Proposal(image,"new","a",m.counts,"grabcut","fixture",.8)
    prompts=Prompts(((x+5.,y+5.,1),))
    decode=coco_mask.decode
    def bounded(rle,*args,**kwargs):
        assert rle["size"][0]*rle["size"][1]<=2_000_000
        return decode(rle,*args,**kwargs)
    monkeypatch.setattr(coco_mask,"decode",bounded)
    out=iste_region_candidate([],proposal.object(),w,h,cats,{},set(),"protect",
                               proposal=proposal,prompts=prompts,expected_image=image,preview=False)
    assert out["objects"]==[proposal.object()]
    preview=iste_local_preview([],out["objects"],w,h,cats,out["changes"])
    assert np.all(preview["after"]==1)
    event=prepare_iste(proposal,prompts,"protect",set(),"b"*64,[],out["objects"])
    assert rebuild_iste(event,[],image,cats,{},"b"*64)[2]==out["objects"]
    with pytest.raises(ValueError,match="ISTE_PROMPT_CONFLICT"):
        iste_region_candidate([],proposal.object(),w,h,cats,{},set(),"protect",proposal=proposal,
            prompts=Prompts(((0.,0.,1),)),expected_image=image,preview=False)
