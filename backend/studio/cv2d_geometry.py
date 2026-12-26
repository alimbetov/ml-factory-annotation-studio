"""Universal2D candidate geometry kernels; NOT task admission or export authority.

Operate on validated canonical objects. No edits to stored geometry, policies,
revisions, taxonomy, wire formats or training eligibility. A caller must obtain
the class map and coverage evidence from independently reviewed authority.
"""
from __future__ import annotations

import math
import numpy as np
from pycocotools import mask as coco_mask
from shapely.geometry import MultiPoint
from .geometry import GeometryError, coco_stats, validate_objects


def _dimensions(width, height):
    if (type(width) is not int or type(height) is not int or
            min(width,height) <= 0 or width*height > 60_000_000):
        raise GeometryError("CV2D_INVALID_DIMENSIONS")


def _normalized(obj, width, height, categories):
    _dimensions(width,height)
    return validate_objects([obj],width,height,categories)[0]


def aabb_views(obj, width, height, categories=None):
    """COCO occupied-pixel envelope and exact affine conversions, no rounding."""
    obj = _normalized(obj,width,height,categories)
    stats = coco_stats(obj,width,height)
    x,y,w,h = stats["bbox"]
    if not (w > 0 and h > 0 and 0 <= x < x+w <= width and 0 <= y < y+h <= height):
        raise GeometryError("CV2D_INVALID_RASTER_BBOX")
    extrema = None
    if obj.get("points"):
        points = np.asarray(obj["points"],dtype=np.float64)
        lo,hi = points.min(axis=0),points.max(axis=0)
        extrema = [float(lo[0]),float(lo[1]),float(hi[0]),float(hi[1])]
    return {"cocoXYWH":[x,y,w,h],"torchvisionXYXY":[x,y,x+w,y+h],
            "yoloCXCYWH":[(x+w/2)/width,(y+h/2)/height,w/width,h/height],
            "pixelArea":stats["area"],"polygonExtremaXYXY":extrema}


class SemanticConflictError(GeometryError):
    """Deterministic first conflicting pair; report is not a full conflict census."""
    def __init__(self, report):
        super().__init__("CV2D_CROSS_CLASS_OVERLAP")
        self.report=report


def semantic_mask(objects, width, height, class_indices, *, background_confirmed=False, checkpoint=lambda:None):
    """Generate candidate indexed class mask. Unconfirmed outside pixels IGNORE.

    class_indices maps authoritative internal category IDs to contiguous 1..N.
    A bool supplied by a caller is not an approval or evidence record. The
    eventual integration must bind explicit background evidence to the revision.
    Cross-class overlaps fail closed; same-class overlap is union. Empty/all
    ignore preview is allowed here but is not admitted for training.
    """
    _dimensions(width,height)
    if type(background_confirmed) is not bool:
        raise GeometryError("CV2D_INVALID_COVERAGE_FLAG")
    if (not isinstance(class_indices,dict) or not class_indices or
            len(class_indices)>65534 or
            any(not isinstance(k,str) or not k or type(v) is not int
                for k,v in class_indices.items()) or
            set(class_indices.values()) != set(range(1,len(class_indices)+1))):
        raise GeometryError("CV2D_INVALID_SEMANTIC_MAPPING")
    objects = validate_objects(objects,width,height,class_indices)
    dtype = np.uint8 if len(class_indices)<=254 else np.uint16
    ignore = int(np.iinfo(dtype).max)
    initial = 0 if background_confirmed else ignore
    output = np.full((height,width),initial,dtype=dtype)
    previous=[]
    flat=output.ravel()
    chunk_size=1_048_576
    for obj in sorted(objects,key=lambda o:o["id"]):
        checkpoint()
        index = class_indices[obj["categoryId"]]
        rle=coco_stats(obj,width,height)["rle"]
        # Decode one mask at a time, then bound gather/comparison scratch
        # arrays instead of allocating a full-image occupied-value vector.
        support=np.ascontiguousarray(coco_mask.decode(rle)).ravel()
        conflict=False
        for start in range(0,flat.size,chunk_size):
            checkpoint()
            block=flat[start:start+chunk_size]
            active=support[start:start+chunk_size].astype(bool)
            occupied=block[active]
            if np.any((occupied != initial) & (occupied != index)):
                conflict=True
                break
            block[active]=index
        if conflict:
            for prior in previous:
                checkpoint()
                if prior["categoryId"]==obj["categoryId"]:continue
                prior_rle=coco_stats(prior,width,height)["rle"]
                intersection=coco_mask.merge([prior_rle,rle],intersect=True)
                pixels=int(coco_mask.area(intersection))
                if pixels:
                    raise SemanticConflictError({"scope":"FIRST_CONFLICTING_PAIR",
                        "objectIds":[prior["id"],obj["id"]],
                        "categoryIds":[prior["categoryId"],obj["categoryId"]],
                        "pixelCount":pixels,
                        "bboxXYWH":[float(x) for x in coco_mask.toBbox(intersection)],
                        "maskRle":{"size":[height,width],"counts":intersection["counts"].decode("ascii")}})
            raise GeometryError("CV2D_CONFLICT_DIAGNOSTIC_INVARIANT")
        previous.append(obj)
        del support,active,occupied
    # Bound temporary integer conversion memory for large uint16 labelmaps.
    counts = np.zeros(ignore+1,dtype=np.int64)
    flat = output.ravel()
    for start in range(0,flat.size,1_048_576):
        checkpoint()
        counts += np.bincount(flat[start:start+1_048_576],minlength=ignore+1)
    return output, {"backgroundIndex":0,"ignoreIndex":ignore,
                    "backgroundPixels":int(counts[0]),"ignorePixels":int(counts[ignore]),
                    "classPixels":{k:int(counts[v]) for k,v in sorted(class_indices.items())},
                    "hasSupervisedPixels":bool(counts[ignore]!=width*height)}


def _mask_hull_points(mask,checkpoint=lambda:None):
    """Exact convex hull support: extreme occupied cells in each nonempty row.

    O(W*H) scan, at most four corners per extreme cell per row, not a point
    list proportional to all occupied pixels. Include the entire pixel cell.
    """
    # Scan the smaller axis: a very tall thin image must not allocate
    # millions of Python point tuples. Argmax avoids a full index vector.
    transposed = mask.shape[0] > mask.shape[1]
    if transposed:
        mask = mask.T
    points = []
    for y,row in enumerate(mask):
        if y%64==0:checkpoint()
        if row.any():
            left,right = int(row.argmax()),len(row)-int(row[::-1].argmax())
            points.extend(((left,y),(right,y),(right,y+1),(left,y+1)))
    return [(y,x) for x,y in points] if transposed else points


def oriented_box(obj, width, height, categories=None, *, checkpoint=lambda:None):
    """Minimum-area enclosing rectangle, candidate algorithm v1.

    Polygon uses continuous vertices; RLE overrides polygon using occupied
    pixel-cell corners. Consider convex-hull edge orientations modulo 90 deg;
    for equal areas (relative 1e-10) choose smallest angle in [0,90).
    Corners clockwise in image XY (y down), starting at min (y,x).
    Angle is chosen rectangle axis, not directed object heading.
    """
    obj = _normalized(obj,width,height,categories)
    if "maskRle" in obj:
        points = _mask_hull_points(coco_mask.decode(coco_stats(obj,width,height)["rle"]),checkpoint)
        source = "RLE_PIXEL_CELLS"
    else:
        points = obj["points"]
        source = "POLYGON_VERTICES"
    hull = MultiPoint(points).convex_hull
    if hull.geom_type != "Polygon" or hull.area <= 0:
        raise GeometryError("CV2D_DEGENERATE_OBB")
    xy = np.asarray(hull.exterior.coords[:-1],dtype=np.float64)
    edges = np.roll(xy,-1,axis=0)-xy
    def axis_angle(x,y):
        a=math.atan2(float(y),float(x)) % (math.pi/2)
        return 0.0 if math.isclose(a,math.pi/2,abs_tol=1e-12,rel_tol=0) else a
    angles = sorted({axis_angle(x,y) for x,y in edges if x or y})
    candidates=[]
    for a in angles:
        checkpoint()
        u = np.array([math.cos(a),math.sin(a)])
        v = np.array([-math.sin(a),math.cos(a)])
        p,q = xy@u,xy@v
        lo,hi,bot,top = float(p.min()),float(p.max()),float(q.min()),float(q.max())
        area = (hi-lo)*(top-bot)
        candidates.append((area,a,lo,hi,bot,top))
    minimum=min(c[0] for c in candidates)
    # Compare every tie to the global minimum, not a chain of near-ties.
    area,a,lo,hi,bot,top=min((c for c in candidates if
        math.isclose(c[0],minimum,rel_tol=1e-10,abs_tol=0)),key=lambda c:c[1])
    u=np.array([math.cos(a),math.sin(a)])
    v=np.array([-math.sin(a),math.cos(a)])
    if not math.isfinite(area) or area<=0:
        raise GeometryError("CV2D_DEGENERATE_OBB")
    corners = [list(map(float,p*u+q*v)) for p,q in
               ((lo,bot),(hi,bot),(hi,top),(lo,top))]
    # Numerical noise at the origin/edge is not genuine geometry outside.
    for c in corners:
        for j,limit in enumerate((width,height)):
            if abs(c[j])<=1e-9: c[j]=0.0
            if abs(c[j]-limit)<=1e-9: c[j]=float(limit)
    start = min(range(4),key=lambda i:(corners[i][1],corners[i][0]))
    corners = corners[start:]+corners[:start]
    return {"source":source,"cornersXY":corners,"area":float(area),
            "axisAngleDegrees":math.degrees(a),"width":hi-lo,"height":top-bot,
            "withinImage":all(0<=x<=width and 0<=y<=height for x,y in corners)}


def yolo_obb_corners(obj, width, height, categories=None):
    """Eight normalized corner coordinates; caller attaches verified class rank."""
    box = oriented_box(obj,width,height,categories)
    if not box["withinImage"]:
        raise GeometryError("CV2D_OBB_OUTSIDE_IMAGE")
    return [v for x,y in box["cornersXY"] for v in (x/width,y/height)]


def semantic_draft_view(objects,width,height,class_indices,intent,*,background_confirmed=False,
                        checkpoint=lambda:None):
    """Diagnostic indexed map of region claims, never training admission.

    Unknown/bound/approximate objects do not supply supervised pixels.
    Their occupied support masks any overlapping region as IGNORE, so
    excluding a claim never invents background or certifies its overlap.
    """
    _dimensions(width,height)
    objects=validate_objects(objects,width,height,class_indices)
    regions=[];excluded=[]
    for obj in objects:
        checkpoint()
        (regions if intent.get(obj["id"],{}).get("intent")=="REGION_CONTOUR" else excluded).append(obj)
    mask,stats=semantic_mask(regions,width,height,class_indices,
        background_confirmed=background_confirmed and not excluded,checkpoint=checkpoint)
    if excluded:
        flat=mask.ravel()
        for obj in sorted(excluded,key=lambda o:o["id"]):
            checkpoint()
            support=np.ascontiguousarray(coco_mask.decode(coco_stats(obj,width,height)["rle"])).ravel()
            for start in range(0,flat.size,1_048_576):
                checkpoint()
                block=flat[start:start+1_048_576]
                active=support[start:start+1_048_576].astype(bool)
                block[active]=stats["ignoreIndex"]
            del support
        counts=np.zeros(stats["ignoreIndex"]+1,dtype=np.int64)
        for start in range(0,flat.size,1_048_576):
            checkpoint()
            counts+=np.bincount(flat[start:start+1_048_576],minlength=len(counts))
        stats.update(backgroundPixels=int(counts[0]),ignorePixels=int(counts[stats["ignoreIndex"]]),
            classPixels={k:int(counts[v]) for k,v in sorted(class_indices.items())},
            hasSupervisedPixels=bool(counts[stats["ignoreIndex"]]!=width*height))
    stats.update(excludedObjectIds=sorted(o["id"] for o in excluded),
                 backgroundConfirmed=bool(background_confirmed and not excluded),
                 reviewVerified=False,trainingEligible=False)
    return mask,stats


def rectangle_points(first,second,width,height,*,normalize=True):
    """Canonical pixel-edge rectangle, no clamping or integer rounding.

    normalize is for creation from two opposite corners only. Resize and
    translation must preserve the axis order (no inverted handle crossing).
    Existing canonical validation remains the final occupied-pixel gate.
    """
    _dimensions(width,height)
    x,y=first;u,v=second
    if not all(math.isfinite(p) for p in (x,y,u,v)):
        raise GeometryError("BOX_NONFINITE")
    if normalize:x,u=min(x,u),max(x,u);y,v=min(y,v),max(y,v)
    if not (0<=x<u<=width and 0<=y<v<=height):
        raise GeometryError("BOX_BOUNDS_OR_INVERSION")
    return [[x,y],[u,y],[u,v],[x,v]]


def rectangle_bounds(obj,claim,width,height):
    """Only explicit BOX provenance plus exact canonical axis shape qualifies."""
    if claim!={"intent":"AXIS_ALIGNED_BOUND","sourceTool":"BOX"}:
        return None
    if "maskRle" in obj or obj.get("geometryType")=="MASK":return None
    points=obj.get("points",[])
    if len(points)!=4:return None
    try:
        xs,ys=zip(*points)
        x,y,u,v=min(xs),min(ys),max(xs),max(ys)
        expected=rectangle_points((x,y),(u,v),width,height,normalize=False)
        if set(map(tuple,points))!=set(map(tuple,expected)):return None
        if any((a[0]==b[0])==(a[1]==b[1]) for a,b in zip(points,points[1:]+points[:1])):return None
    except (TypeError,ValueError,GeometryError):return None
    return x,y,u,v


def rectangle_edit(bounds,handle,origin,target,width,height):
    """Stable opposite edge/axis; MOVE translates the entire box without clamp."""
    x,y,u,v=bounds
    dx,dy=target[0]-origin[0],target[1]-origin[1]
    if handle=="MOVE":x+=dx;u+=dx;y+=dy;v+=dy
    else:
        if handle not in ("NW","N","NE","E","SE","S","SW","W"):
            raise GeometryError("BOX_HANDLE")
        if "W" in handle:x+=dx
        if "E" in handle:u+=dx
        if "N" in handle:y+=dy
        if "S" in handle:v+=dy
    return rectangle_points((x,y),(u,v),width,height,normalize=False)


def ellipse_bounds(first,second,width,height,*,circle=False):
    """Raw opposite bounding corners, Shift uses the smaller signed extent."""
    x,y=first;u,v=second
    if circle:
        side=min(abs(u-x),abs(v-y))
        u=x+math.copysign(side,u-x);v=y+math.copysign(side,v-y)
    points=rectangle_points((x,y),(u,v),width,height)
    return points[0][0],points[0][1],points[2][0],points[2][1]


def ellipse_candidate(bounds,width,height,identifier,category,categories,*,checkpoint=lambda:None):
    """Development exact-raster tier: analytic pixel centers, bounded chunks.

    An inscribed regular-angle polygon has continuous chord error bounded by
    max(rx,ry)*(1-cos(pi/n)). Admit only exact occupied-cell equality; otherwise
    return a reference-preserving RLE candidate for explicit user confirmation.
    No persisted parametric shape or assertion of reviewed pixel truth.
    """
    from .geometry import mask_from_array
    x,y,u,v=bounds
    rectangle_points((x,y),(u,v),width,height,normalize=False)
    cx,cy=(x+u)/2,(y+v)/2
    rx,ry=(u-x)/2,(v-y)/2
    checkpoint()
    reference=np.zeros((height,width),dtype=np.uint8)
    flat=reference.ravel()
    # Bound coordinate/square scratch even for extremely wide or tall images.
    for start in range(0,flat.size,262144):
        checkpoint()
        i=np.arange(start,min(flat.size,start+262144),dtype=np.int64)
        dx=(i%width+.5-cx)/rx
        dy=(i//width+.5-cy)/ry
        flat[start:start+len(i)]=(dx*dx+dy*dy<=1.)
    del i,dx,dy
    if not np.any(reference):raise GeometryError("ELLIPSE_EMPTY_RASTER")
    ref=mask_from_array(reference,width,height)
    area=int(np.count_nonzero(reference))
    del flat,reference
    checkpoint()
    # Bound max continuous error to 0.25 px (stricter than proposed 0.5 px).
    radius=max(rx,ry)
    # sqrt bound follows 1-cos(t)<=t^2/2, avoiding acos cancellation.
    n=max(12,math.ceil(math.pi*math.sqrt(radius/.5)))
    base={"id":identifier,"categoryId":category}
    if n<=5000:
        points=[[cx+rx*math.cos(2*math.pi*i/n),cy+ry*math.sin(2*math.pi*i/n)]
                for i in range(n)]
        try:
            polygon=validate_objects([dict(base,points=points)],width,height,categories)[0]
            encoded=coco_stats(polygon,width,height)["rle"]
            reference_rle={"size":[height,width],"counts":ref["counts"].encode("ascii")}
            intersection=int(coco_mask.area(coco_mask.merge([encoded,reference_rle],intersect=True)))
            xor=int(coco_mask.area(encoded))+area-2*intersection
            if xor==0:
                return {"object":polygon,"representation":"POLYGON","referenceArea":area,
                        "xorPixels":0,"boundaryUpperBound":radius*(1-math.cos(math.pi/n))}
        except GeometryError:
            pass
    checkpoint()
    obj=validate_objects([dict(base,geometryType="MASK",maskRle=ref)],width,height,categories)[0]
    return {"object":obj,"representation":"RLE","referenceArea":area,"xorPixels":0,
            "boundaryUpperBound":None}


# TZ.05 development candidates; final protocol/admission remains separate.
LASSO_RAW_LIMIT=10_000
LASSO_DURATION_SECONDS=60
LASSO_CANDIDATE_BYTES=256*1024


def _lasso_boundary_bound(original,candidate,checkpoint):
    """Sufficient symmetric bound using corresponding original subchains.

    Each simplified edge connects two retained original vertices. Distance
    from a straight original segment to the simplified segment is convex;
    bounding its endpoints bounds the entire subchain. Continuity of the
    subchain projection between the retained endpoints bounds the reverse
    distance too. Reject reordered/non-original vertices, not a sampled
    discrete Hausdorff estimate.
    """
    index={tuple(p):i for i,p in enumerate(original)}
    try:positions=[index[tuple(p)] for p in candidate]
    except KeyError:return math.inf
    n=len(original)
    steps=[(b-a)%n for a,b in zip(positions,positions[1:]+positions[:1])]
    if not all(steps) or sum(steps)!=n:return math.inf
    coords=np.asarray(original,dtype=np.float64)
    bound=0.
    for i,(start,count) in enumerate(zip(positions,steps)):
        if i%64==0:checkpoint()
        chain=coords[(start+np.arange(count+1))%n]
        a,b=chain[0],chain[-1]
        delta=b-a
        denom=float(delta@delta)
        if not denom:return math.inf
        offsets=chain-a
        projection=offsets@delta
        # Interior distance via cross product avoids subtracting a rounded
        # projected point (notably for exactly horizontal/vertical traces).
        distance=np.abs(offsets[:,0]*delta[1]-offsets[:,1]*delta[0])/math.sqrt(denom)
        before=projection<0.
        after=projection>denom
        distance[before]=np.linalg.norm(offsets[before],axis=1)
        distance[after]=np.linalg.norm(chain[after]-b,axis=1)
        bound=max(bound,float(distance.max()))
    return bound


def lasso_candidate(trace,width,height,identifier,category,categories,*,
                    budget_bytes=512*1024*1024,checkpoint=lambda:None):
    """Close a validated unsimplified trace; exact COCO raster or explicit RLE.

    Original trace may exceed the canonical polygon vertex limit, but is
    never truncated or repaired. Only exact raster-preserving simplification
    with a continuous boundary bound is admitted as Polygon.
    """
    import json
    from shapely.geometry import Polygon
    _dimensions(width,height)
    if not isinstance(trace,(tuple,list)) or not 3<=len(trace)<=LASSO_RAW_LIMIT:
        raise GeometryError("LASSO_RAW_LIMIT")
    points=[]
    for i,p in enumerate(trace):
        if i%256==0:checkpoint()
        if (not isinstance(p,(tuple,list)) or len(p)!=2
                or any(type(v) not in (int,float) or not math.isfinite(v) for v in p)):
            raise GeometryError("LASSO_INVALID_POINT")
        x,y=map(float,p)
        if not (0<=x<=width and 0<=y<=height):raise GeometryError("LASSO_OUTSIDE_IMAGE")
        if not points or points[-1]!=[x,y]:points.append([x,y])
    if len(points)>1 and points[-1]==points[0]:points.pop()
    if len(points)<3 or len(set(map(tuple,points)))!=len(points):
        raise GeometryError("LASSO_INVALID_TRACE")
    polygon=Polygon(points)
    if not polygon.is_valid or polygon.is_empty or polygon.area<=0:
        raise GeometryError("LASSO_INVALID_TOPOLOGY")
    # Native COCO polygon conversion samples edges at 5x resolution.
    # Conservative explicit edge-work and raster-buffer preflight; actual
    # allocator high-water and native scratch still require qualification.
    steps=sum(math.ceil(5*max(abs(a[0]-b[0]),abs(a[1]-b[1])))+2
              for a,b in zip(points,points[1:]+points[:1]))
    if 8*width*height+32*1024*1024+64*steps>budget_bytes:
        raise GeometryError("LASSO_RESOURCE_BUDGET")
    checkpoint()
    def encode(points):
        return coco_mask.merge(coco_mask.frPyObjects(
            [[v for p in points for v in p]],height,width))
    reference=encode(points)
    area=int(coco_mask.area(reference))
    if area<=0:raise GeometryError("LASSO_EMPTY_RASTER")
    base={"id":identifier,"categoryId":category}
    def fits(obj):
        value={"object":obj,"intent":{"intent":"REGION_CONTOUR","sourceTool":"FREEHAND"}}
        return len(json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode("utf-8"))<=LASSO_CANDIDATE_BYTES
    # Deterministic topology-preserving simplification. The result must also
    # pass the stronger subchain bound and exact occupied-pixel comparison.
    simplified=polygon.simplify(.25,preserve_topology=True)
    variants=[]
    if simplified.geom_type=="Polygon" and not simplified.interiors:
        candidate=[list(p) for p in list(simplified.exterior.coords)[:-1]]
        variants.append(candidate)
    if not variants or variants[0]!=points:variants.append(points)
    for candidate in variants:
        checkpoint()
        if not 3<=len(candidate)<=5000:continue
        bound=_lasso_boundary_bound(points,candidate,checkpoint)
        if bound>.25:continue
        try:
            obj=validate_objects([dict(base,points=candidate)],width,height,categories)[0]
        except GeometryError:continue
        if not fits(obj):continue
        encoded=coco_stats(obj,width,height)["rle"]
        intersection=int(coco_mask.area(coco_mask.merge([encoded,reference],intersect=True)))
        if int(coco_mask.area(encoded))+area-2*intersection==0:
            return {"object":obj,"representation":"POLYGON","rawVertices":len(points),
                    "referenceArea":area,"xorPixels":0,"boundaryUpperBound":bound}
    checkpoint()
    counts=reference["counts"].decode("ascii")
    obj=dict(base,geometryType="MASK",maskRle={"size":[height,width],"counts":counts})
    if not fits(obj):raise GeometryError("LASSO_CANDIDATE_BUDGET")
    obj=validate_objects([obj],width,height,categories)[0]
    return {"object":obj,"representation":"RLE","rawVertices":len(points),
            "referenceArea":area,"xorPixels":0,"boundaryUpperBound":None}


# Manual OBB: transient local axes, no new canonical geometry type.
# Development snap convention; owner qualification remains open.
OBB_SNAP_DEGREES=15


def manual_obb_points(frame,width,height):
    """Clockwise pixel-edge corners, in local NW/NE/SE/SW order.

    Frame = (cx,cy,local width,local height,axis radians), transient only.
    No clipping, fitting or rounding of canonical image coordinates.
    """
    _dimensions(width,height)
    cx,cy,bw,bh,angle=frame
    if not all(math.isfinite(v) for v in frame) or min(bw,bh)<=0:
        raise GeometryError("MANUAL_OBB_INVALID_FRAME")
    c,t=math.cos(angle),math.sin(angle)
    result=[[cx+x*c-y*t,cy+x*t+y*c] for x,y in
            ((-bw/2,-bh/2),(bw/2,-bh/2),(bw/2,bh/2),(-bw/2,bh/2))]
    if not all(0<=x<=width and 0<=y<=height for x,y in result):
        raise GeometryError("MANUAL_OBB_OUTSIDE_IMAGE")
    return result


def manual_obb_frame(obj,claim,width,height):
    """Recover only a proven OBB claim with valid ordered rectangle corners.

    Numerical equality tolerance covers floating-point round-off, not
    approximate rectangularity. Do not infer origin from a fitted rectangle.
    """
    if claim!={"intent":"ORIENTED_BOUND","sourceTool":"OBB"}:
        return None
    if "maskRle" in obj or obj.get("geometryType")=="MASK":return None
    pts=obj.get("points",[])
    if len(pts)!=4:return None
    try:
        p=np.asarray(pts,dtype=np.float64)
        if p.shape!=(4,2) or not np.isfinite(p).all():return None
        if np.any(p<0) or np.any(p[:,0]>width) or np.any(p[:,1]>height):return None
        e=p[1]-p[0];f=p[3]-p[0]
        bw,bh=float(np.linalg.norm(e)),float(np.linalg.norm(f))
        if min(bw,bh)<=0:return None
        if abs(float((e/bw)@(f/bh)))>1e-10:return None
        if float(e[0]*f[1]-e[1]*f[0])<=0:return None
        tolerance=max(1e-8,32*math.ulp(float(max(width,height))))
        if np.max(np.abs(p[2]-(p[0]+e+f)))>tolerance:return None
        cx,cy=map(float,p.mean(axis=0))
        angle=math.atan2(float(e[1]),float(e[0]))
        c,t=math.cos(angle),math.sin(angle)
        reconstructed=np.array([[cx+x*c-y*t,cy+x*t+y*c] for x,y in
            ((-bw/2,-bh/2),(bw/2,-bh/2),(bw/2,bh/2),(-bw/2,bh/2))])
        if np.max(np.abs(reconstructed-p))>tolerance:return None
        return cx,cy,bw,bh,angle
    except (TypeError,ValueError,OverflowError):return None


def manual_obb_edit(frame,handle,origin,target,width,height,*,snap=False):
    """Local resize fixes opposite edge; rotation preserves center and size."""
    cx,cy,bw,bh,angle=frame
    if not all(math.isfinite(v) for v in (*origin,*target)):
        raise GeometryError("MANUAL_OBB_INVALID_POINTER")
    dx,dy=target[0]-origin[0],target[1]-origin[1]
    c,t=math.cos(angle),math.sin(angle)
    if handle=="MOVE":
        result=(cx+dx,cy+dy,bw,bh,angle)
    elif handle=="ROTATE":
        a,b=origin[0]-cx,origin[1]-cy
        u,v=target[0]-cx,target[1]-cy
        if min(math.hypot(a,b),math.hypot(u,v))<=1e-9:
            raise GeometryError("MANUAL_OBB_ROTATION_CENTER")
        angle+=math.atan2(a*v-b*u,a*u+b*v)
        if snap:
            step=math.radians(OBB_SNAP_DEGREES)
            angle=step*math.floor(angle/step+.5)
        angle=math.atan2(math.sin(angle),math.cos(angle))
        result=(cx,cy,bw,bh,angle)
    else:
        if handle not in ("NW","N","NE","E","SE","S","SW","W"):
            raise GeometryError("MANUAL_OBB_HANDLE")
        du,dv=dx*c+dy*t,-dx*t+dy*c
        x,y,u,v=-bw/2,-bh/2,bw/2,bh/2
        if "W" in handle:x+=du
        if "E" in handle:u+=du
        if "N" in handle:y+=dv
        if "S" in handle:v+=dv
        if not x<u or not y<v:raise GeometryError("MANUAL_OBB_INVERSION")
        mx,my=(x+u)/2,(y+v)/2
        result=(cx+mx*c-my*t,cy+mx*t+my*c,u-x,v-y,angle)
    manual_obb_points(result,width,height)
    return result


def iste_recover_polygon(obj,width,height,categories,*,checkpoint=lambda:None):
    """Optional bounded exact vector recovery. Never approximate a saved mask.

    A single simple ring is representable by the current Polygon contract.
    Holes, disconnected or point-touching components, excess complexity and
    native raster mismatch preserve the original RLE, including its identity.
    """
    from shapely.geometry import box
    from shapely.geometry.polygon import orient
    from shapely.ops import unary_union
    from shapely.errors import GEOSException
    _dimensions(width,height)
    large=width*height>2_000_000
    checked=validate_objects([obj],width,height,categories,decode_mask=not large)[0]
    if checked!=obj:
        raise GeometryError("ISTE_CANONICAL_INPUT")
    if checked.get("geometryType")!="MASK":
        return checked
    stats=coco_stats(checked,width,height,decode_mask=not large)
    ref=stats["rle"]
    checkpoint()
    x=y=0;rw,rh=width,height
    if large:
        from .iste_geometry import Mask,Budget
        from .iste_runtime import crop
        from .iste_spatial import dense
        x,y,rw,rh=map(int,stats["bbox"])
        if rw*rh>2_000_000:return checked
        budget=Budget(50_000_000,50_000_000,checkpoint)
        pixels=dense(crop(Mask(height,width,ref["counts"].decode("ascii")),
                          (x,y,rw,rh),budget),budget)
    else:
        pixels=coco_mask.decode(ref)
    # Sweep along the longer dimension; each rectangle covers an exact pixel run.
    transpose=rh>rw
    a=pixels.T if transpose else pixels
    padded=np.pad(a,((0,0),(1,1)),constant_values=0)
    transitions=padded[:,1:]!=padded[:,:-1]
    if int(np.count_nonzero(transitions))>4096:
        return checked
    rows,edges=np.nonzero(transitions)
    rectangles=[]
    for i in range(0,len(edges),2):
        if i%128==0:checkpoint()
        row=int(rows[i]);lo=int(edges[i]);hi=int(edges[i+1])
        if rows[i+1]!=row or not lo<hi:
            return checked
        rectangles.append(box(row,lo,row+1,hi) if transpose else box(lo,row,hi,row+1))
    checkpoint()
    if not rectangles:return checked
    try:
        region=unary_union(rectangles)
        checkpoint()
        if region.geom_type!="Polygon" or region.interiors or not region.is_valid:
            return checked
        ring=orient(region.simplify(0,preserve_topology=True),sign=1.)
    except GEOSException:
        return checked
    if ring.geom_type!="Polygon" or ring.interiors or not ring.is_valid:
        return checked
    points=[[p[0]+x,p[1]+y] for p in list(ring.exterior.coords)[:-1]]
    if not 3<=len(points)<=5000:return checked
    # Avoid native polygon edge sampling on extreme aspect ratios.
    steps=sum(math.ceil(5*max(abs(a[0]-b[0]),abs(a[1]-b[1])))+2
              for a,b in zip(points,points[1:]+points[:1]))
    if 64*steps+8*rw*rh>128*1024*1024:return checked
    start=min(range(len(points)),key=lambda i:tuple(points[i]))
    points=points[start:]+points[:start]
    try:
        candidate=_normalized({"id":obj["id"],"categoryId":obj["categoryId"],"points":points},
                              width,height,categories)
        raster=coco_stats(candidate,width,height)["rle"]
        if large:
            from .iste_geometry import Mask,combine,area
            a=Mask(height,width,ref["counts"].decode("ascii"))
            b=Mask(height,width,raster["counts"].decode("ascii"))
            equal=not area(combine(a,b,"difference",budget),budget) and not area(combine(b,a,"difference",budget),budget)
        else:
            intersection=int(coco_mask.area(coco_mask.merge([ref,raster],intersect=True)))
            equal=int(coco_mask.area(ref))+int(coco_mask.area(raster))-2*intersection==0
        if equal:
            checkpoint()
            return candidate
    except GeometryError:
        pass
    return checked


def iste_region_candidate(objects, candidate, width, height, categories, claims, protected,
                          mode, *, checkpoint=lambda:None, proposal=None, prompts=None,
                          expected_image=None, replace_existing=False, preview=True, polygon_edit=False):
    """Explicit bounded editor proposal; not a policy, writer or admission authority.

    Keep canonical bytes of unchanged objects. A changed donor loses its prior
    intent in the existing history owner; no new sourceTool is fabricated.
    """
    from .iste_geometry import Mask, Region, Budget, plan, area
    from .iste_proposal import constrain_proposal
    _dimensions(width,height)
    large=width*height>2_000_000
    # Sparse non-preview planning does not need a full semantic raster.
    # Large AI prompts are checked directly against exact RLE by constrain_proposal.
    if large and preview:
        raise GeometryError("ISTE_EDITOR_PREVIEW_LIMIT")
    if mode not in ("protect","transfer"):
        raise GeometryError("ISTE_OPERATION")
    normalized=validate_objects(objects,width,height,categories,decode_mask=not large)
    if normalized!=objects:
        raise GeometryError("ISTE_CANONICAL_INPUT")
    checked=validate_objects([candidate],width,height,categories,decode_mask=not large)[0]
    existing=next((o for o in objects if o["id"]==checked["id"]),None)
    if existing is not None and (not replace_existing or mode!="protect" or proposal is not None
                                 or existing["categoryId"]!=checked["categoryId"]):
        raise GeometryError("ISTE_NEW_REGION_REQUIRED")
    if polygon_edit and (existing is None or not replace_existing or not existing.get("points")
                         or "maskRle" in existing or not checked.get("points") or "maskRle" in checked):
        raise GeometryError("ISTE_POLYGON_EDIT_REQUIRED")
    if any(claims.get(o["id"],{}).get("intent")!="REGION_CONTOUR" for o in objects):
        raise GeometryError("ISTE_REGION_INTENT_REQUIRED")
    budget=Budget(50_000_000,50_000_000,checkpoint)
    def region(o):
        checkpoint()
        raw=coco_stats(o,width,height,decode_mask=not large)["rle"]["counts"]
        counts=raw.decode("ascii") if isinstance(raw,bytes) else raw
        return Region(o["id"],o["categoryId"],Mask(height,width,counts),o["id"] in protected)
    old=tuple(region(o) for o in objects)
    new=region(checked)
    if proposal is None:
        result=plan(old,new,mode,budget)
    else:
        from .segmentation import require_consistent_proposal
        if proposal.object()!=checked or expected_image is None or prompts is None:
            raise GeometryError("ISTE_PROPOSAL_IDENTITY")
        if not large:require_consistent_proposal(proposal,prompts)
        result=constrain_proposal(old,proposal,prompts,expected_image,new.id,new.category,mode,budget)
    source={o["id"]:o for o in objects}
    previous={r.id:r for r in old}
    output=[]; changes=[]
    recovery_pixels=8_000_000
    recovery_attempts=8
    for r in result:
        checkpoint()
        prior=previous.get(r.id)
        if prior is not None and r is prior:
            # A deliberate vertex edit may change the vector representation
            # without changing one pixel. Keep it only if the entire candidate
            # support equals the original; a fully clipped candidate is no-op.
            if not (polygon_edit and r.id==new.id and checked!=source[r.id]
                    and r.mask==new.mask):
                output.append(source[r.id])
                continue
        if r.id==new.id and r.mask==new.mask:
            obj=checked
        else:
            obj={"id":r.id,"categoryId":r.category,"geometryType":"MASK",
                 "maskRle":{"size":[height,width],"counts":r.mask.counts}}
            # Preserve editability for polygon-origin candidates and donors.
            original=checked if r.id==new.id else source[r.id]
            if (not large and original.get("points") and "maskRle" not in original
                    and recovery_attempts>0 and recovery_pixels>=width*height):
                recovery_attempts-=1
                recovery_pixels-=width*height
                obj=iste_recover_polygon(obj,width,height,categories,checkpoint=checkpoint)
        output.append(obj)
        changes.append({"id":r.id,"categoryId":r.category,
                        "before":area(prior.mask,budget) if prior else 0,
                        "after":area(r.mask,budget)})
    if validate_objects(output,width,height,categories,decode_mask=not large)!=output:
        raise GeometryError("ISTE_CANONICAL_OUTPUT")
    # Independent existing raster consumer, not the interval planner itself.
    indices={k:i+1 for i,k in enumerate(sorted(categories))}
    before=after=None
    if preview:
        before,_=semantic_mask(objects,width,height,indices,checkpoint=checkpoint)
        after,_=semantic_mask(output,width,height,indices,checkpoint=checkpoint)
    return {"objects":output,"changes":changes,"before":before,"after":after,
            "candidatePixels":area(new.mask,budget),
            "targetId":new.id,"policyMode":mode}


def iste_local_preview(before,after,width,height,categories,changes,*,checkpoint=lambda:None):
    """Exact canonical ROI for the existing confirmation dialog; no global raster.

    All changed object extents are included, not a clipped view of the gesture.
    The global mutation guard remains mandatory independently of this display.
    """
    from .iste_geometry import Mask,Budget,area
    from .iste_runtime import crop
    _dimensions(width,height)
    changed={v["id"] for v in changes}
    budget=Budget(50_000_000,50_000_000,checkpoint)
    def entries(objects):
        for o in objects:
            checkpoint()
            stats=coco_stats(o,width,height,decode_mask=False)
            yield o,tuple(map(int,stats["bbox"])),Mask(height,width,stats["rle"]["counts"].decode("ascii"))
    states=[list(entries(objects)) for objects in (before,after)]
    bounds=[b for state in states for o,b,_ in state if o["id"] in changed]
    if bounds:
        x=min(b[0] for b in bounds);y=min(b[1] for b in bounds)
        rw=max(b[0]+b[2] for b in bounds)-x
        rh=max(b[1]+b[3] for b in bounds)-y
    else:x=y=0;rw=rh=1
    if not 0<rw*rh<=2_000_000:raise GeometryError("ISTE_LOCAL_PREVIEW_LIMIT")
    box=(x,y,rw,rh);indices={k:i+1 for i,k in enumerate(sorted(categories))}
    rasters=[]
    for state in states:
        local=[]
        for o,(ox,oy,ow,oh),mask in state:
            if ox+ow<=x or oy+oh<=y or ox>=x+rw or oy>=y+rh:continue
            m=crop(mask,box,budget)
            if area(m,budget):
                local.append({"id":o["id"],"categoryId":o["categoryId"],"geometryType":"MASK",
                              "maskRle":{"size":[rh,rw],"counts":m.counts}})
        raster,_=semantic_mask(local,rw,rh,indices,checkpoint=checkpoint)
        rasters.append(raster)
    return {"before":rasters[0],"after":rasters[1],"previewBox":list(box)}


def iste_manual_candidate(objects,width,height,categories,claims,protected,tool,candidate,*,checkpoint=lambda:None,joint=False):
    """Recompute a single explicit native mutation from its raw candidate.

    No generic replacement of the draft or inferred origin. Deletion is a
    separate explicit operation and durable reference checks remain mandatory.
    """
    import copy
    from .training_class_mapping import canonical,digest
    iste_validate_draft(objects,width,height,categories,checkpoint=checkpoint)
    old={o["id"]:o for o in objects}
    if (set(claims)!=set(old) or any(v.get("intent")!="REGION_CONTOUR" for v in claims.values())
            or not isinstance(protected,(set,frozenset)) or not protected<=set(old)):
        raise GeometryError("ISTE_MANUAL_CONTEXT")
    if tool=="DELETE":
        if not isinstance(candidate,str) or candidate not in old or candidate in protected:
            raise GeometryError("ISTE_TARGET")
        out=[copy.deepcopy(o) for o in objects if o["id"]!=candidate]
        if not out:raise GeometryError("ISTE_EMPTY_DRAFT")
        updated={i:copy.deepcopy(v) for i,v in claims.items() if i!=candidate}
    elif tool=="RECOVER":
        if not isinstance(candidate,str) or candidate not in old or candidate in protected or old[candidate].get("geometryType")!="MASK":
            raise GeometryError("ISTE_TARGET")
        recovered=iste_recover_polygon(old[candidate],width,height,categories,checkpoint=checkpoint)
        out=[recovered if o["id"]==candidate else copy.deepcopy(o) for o in objects]
        updated=copy.deepcopy(claims)
    else:
        if tool not in ("DRAW","FREEHAND","BRUSH","ERASER","POLYGON_EDIT","TRANSFER") and not (joint and tool=="REGION_CORRECTION"):
            raise GeometryError("ISTE_MANUAL_TOOL")
        large=width*height>2_000_000
        checked=validate_objects([candidate],width,height,categories,decode_mask=not large)[0]
        identifier=checked["id"]
        existing=identifier in old
        if identifier in protected or (existing and tool not in ("BRUSH","ERASER","POLYGON_EDIT","REGION_CORRECTION")) or (
                not existing and tool in ("ERASER","POLYGON_EDIT","REGION_CORRECTION")):
            raise GeometryError("ISTE_TARGET")
        # Validate the declared native route, not only the shape and final
        # semantic map. A polygon route cannot smuggle a raster sidecar and
        # a brush/eraser candidate must be an actual canonical mask.
        if tool in ("DRAW","TRANSFER","POLYGON_EDIT") and (not checked.get("points") or "maskRle" in checked):
            raise GeometryError("ISTE_MANUAL_POLYGON_REQUIRED")
        if tool=="REGION_CORRECTION" and (old[identifier].get("geometryType")!="MASK" or
                checked.get("geometryType")!="MASK" or old[identifier]["categoryId"]!=checked["categoryId"]):
            raise GeometryError("ISTE_MANUAL_MASK_REQUIRED")
        if tool in ("BRUSH","ERASER"):
            if checked.get("geometryType")!="MASK":
                raise GeometryError("ISTE_MANUAL_MASK_REQUIRED")
            if existing:
                prior=coco_stats(old[identifier],width,height,decode_mask=not large)["rle"]
                proposed=coco_stats(checked,width,height,decode_mask=not large)["rle"]
                if large:
                    from .iste_geometry import Mask,Budget,combine,area
                    a,b=(Mask(height,width,r["counts"].decode("ascii")) for r in (prior,proposed))
                    budget=Budget(50_000_000,50_000_000,checkpoint)
                    invalid=area(combine(a,b,"difference",budget) if tool=="BRUSH"
                                 else combine(b,a,"difference",budget),budget)
                else:
                    common=int(coco_mask.area(coco_mask.merge([prior,proposed],intersect=True)))
                    expected=int(coco_mask.area(prior if tool=="BRUSH" else proposed))
                    invalid=common!=expected
                if invalid:
                    raise GeometryError("ISTE_MANUAL_STROKE_DIRECTION")
        result=iste_region_candidate(objects,checked,width,height,categories,claims,protected,
                    "transfer" if tool=="TRANSFER" else "protect",
                    replace_existing=existing,polygon_edit=tool=="POLYGON_EDIT",preview=False,checkpoint=checkpoint)
        out=result["objects"]
        updated={o["id"]:copy.deepcopy(claims[o["id"]]) if old.get(o["id"])==o
                 else {"intent":"UNKNOWN","sourceTool":"UNKNOWN"} for o in out}
        if out!=objects:
            updated[identifier]=copy.deepcopy(claims[identifier]) if tool in ("POLYGON_EDIT","REGION_CORRECTION") else {
                "intent":"REGION_CONTOUR","sourceTool":"DRAW" if tool=="TRANSFER" else tool}
        candidate=checked
    binding={"operation":"manual","tool":tool,"candidate":copy.deepcopy(candidate),
             "protectedIds":sorted(protected),"beforeSha256":digest(canonical(objects)),
             "afterSha256":digest(canonical(out)),"intentSha256":digest(canonical(claims))}
    return out,updated,binding


def iste_replay_manual(objects,width,height,categories,claims,protected,binding,*,checkpoint=lambda:None,joint=False):
    from .training_class_mapping import canonical
    if not isinstance(binding,dict):raise GeometryError("ISTE_MANUAL_EVIDENCE")
    try:
        out,updated,expected=iste_manual_candidate(objects,width,height,categories,claims,protected,
                binding["tool"],binding["candidate"],checkpoint=checkpoint,joint=joint)
    except (KeyError,TypeError) as exc:raise GeometryError("ISTE_MANUAL_EVIDENCE") from exc
    if canonical(expected)!=canonical(binding):raise GeometryError("ISTE_MANUAL_EVIDENCE_MISMATCH")
    return out,updated


def iste_validate_draft(objects,width,height,categories,*,checkpoint=lambda:None):
    """Exact cross-class guard, independent of GUI and history. No policy admission."""
    from .iste_geometry import Mask, Region, Budget, _check
    _dimensions(width,height)
    decode_mask=width*height<=2_000_000
    if validate_objects(objects,width,height,categories,decode_mask=decode_mask)!=objects:
        raise GeometryError("ISTE_CANONICAL_INPUT")
    regions=[]
    for o in objects:
        checkpoint()
        counts=coco_stats(o,width,height,decode_mask=decode_mask)["rle"]["counts"]
        regions.append(Region(o["id"],o["categoryId"],
                              Mask(height,width,counts.decode("ascii") if isinstance(counts,bytes) else counts)))
    _check(tuple(regions),Budget(50_000_000,50_000_000,checkpoint))


def iste_spatial_candidate(objects,width,height,categories,claims,protected,operation,target_id,
                           *,other_id=None,trace=None,radius=None,seed=None,checkpoint=lambda:None):
    """Bounded spatial proposal and exact replay binding, no mutation."""
    from .iste_geometry import Mask,Region,Budget,_check
    from .iste_spatial import shared_trace,topology,dense,encoded
    from .iste_runtime import tiled_morphology,crop_regions,lift
    from .iste_advanced import closed_fill,gap_proposal
    from .iste_geometry import combine,area
    from .training_class_mapping import canonical,digest
    import copy
    _dimensions(width,height)
    large=width*height>2_000_000
    if validate_objects(objects,width,height,categories,decode_mask=not large)!=objects:
        raise GeometryError("ISTE_CANONICAL_INPUT")
    if any(claims.get(o["id"],{}).get("intent")!="REGION_CONTOUR" for o in objects):
        raise GeometryError("ISTE_REGION_INTENT_REQUIRED")
    budget=Budget(50_000_000,50_000_000,checkpoint)
    old=[];bounds={}
    for obj in objects:
        checkpoint()
        stats=coco_stats(obj,width,height,decode_mask=not large)
        bounds[obj["id"]]=stats["bbox"]
        raw=stats["rle"]["counts"]
        old.append(Region(obj["id"],obj["categoryId"],Mask(height,width,
            raw.decode("ascii") if isinstance(raw,bytes) else raw),obj["id"] in protected))
    old=tuple(old);_check(old,budget)
    by_id={r.id:r for r in old}
    if not isinstance(protected,(set,frozenset)) or not protected<=set(by_id) or target_id not in by_id or target_id in protected:
        raise GeometryError("ISTE_TARGET")
    if operation in ("shared","shared_general"):
        if radius is not None or seed is not None:raise GeometryError("ISTE_SPATIAL_FIELDS")
        result=shared_trace(old,target_id,other_id,trace,budget,diagonal=operation=="shared_general")
    elif operation in ("expand","shrink"):
        if other_id is not None or trace is not None or seed is not None or target_id not in bounds or type(radius) is not int or not 1<=radius<=16:
            raise GeometryError("ISTE_MORPHOLOGY")
        x,y,w,h=bounds[target_id]
        left=max(0,math.floor(x)-radius);top=max(0,math.floor(y)-radius)
        right=min(width,math.ceil(x+w)+radius);bottom=min(height,math.ceil(y+h)+radius)
        result=tiled_morphology(old,target_id,(left,top,right-left,bottom-top),radius,operation,"protect",budget)
    elif operation in ("fill","gap"):
        if trace is not None or radius is not None or not isinstance(seed,(list,tuple)) or len(seed)!=2 or any(type(v) is not int for v in seed):
            raise GeometryError("ISTE_SPATIAL_FIELDS")
        if operation=="fill" and other_id is not None:raise GeometryError("ISTE_SPATIAL_FIELDS")
        if operation=="gap" and (other_id not in by_id or other_id==target_id or other_id in protected):
            raise GeometryError("ISTE_TARGET")
        local=old;x=y=0;rw=width;rh=height
        if large:
            # A valid enclosure bounded only by the selected territory/ies
            # must close within their union bbox plus one exterior pixel.
            # All other intersecting territories participate in the proof.
            bb=[bounds[target_id]]+([bounds[other_id]] if operation=="gap" else [])
            x=max(0,math.floor(min(b[0] for b in bb))-1)
            y=max(0,math.floor(min(b[1] for b in bb))-1)
            rw=min(width,math.ceil(max(b[0]+b[2] for b in bb))+1)-x
            rh=min(height,math.ceil(max(b[1]+b[3] for b in bb))+1)-y
            if not (x<=seed[0]<x+rw and y<=seed[1]<y+rh):
                raise GeometryError("ISTE_FILL_OPEN")
            if rw*rh>2_000_000:raise GeometryError("ISTE_FILL_ROI_LIMIT")
            local=crop_regions(old,(x,y,rw,rh),budget)
        allowed=np.ones((rh,rw),np.uint8)
        for r in local:
            checkpoint();allowed &= 1-dense(r.mask,budget)
        # A component touching any ROI edge is rejected, including artificial
        # edges; therefore no unseen continuation across tiles can be filled.
        component=closed_fill(encoded(allowed,budget),(seed[0]-x,seed[1]-y),budget)
        if operation=="gap":
            a,b,unresolved=gap_proposal(local,target_id,other_id,component,budget)
            additions={target_id:a,other_id:b}
        else:
            import cv2
            boundary=cv2.dilate(dense(component,budget),np.array([[0,1,0],[1,1,1],[0,1,0]],np.uint8))
            contacts={r.id for r in local if np.any(boundary & dense(r.mask,budget))}
            if contacts!={target_id}:raise GeometryError("ISTE_FILL_AMBIGUOUS")
            additions={target_id:component}
        if large:
            additions={i:lift(m,by_id[i].mask,(x,y,rw,rh),budget) for i,m in additions.items()}
        result=tuple(Region(r.id,r.category,combine(r.mask,additions[r.id],"union",budget),r.locked)
                     if r.id in additions and area(additions[r.id],budget) else r for r in old)
        _check(result,budget)
    else:raise GeometryError("ISTE_OPERATION")
    if len(result)!=len(old) or any((a.id,a.category)!=(b.id,b.category) for a,b in zip(old,result)):
        raise GeometryError("ISTE_SPATIAL_IDENTITY")
    output=[];changes=[];recovery_pixels=8_000_000;attempts=8
    for original,a,b in zip(objects,old,result):
        checkpoint()
        if a is b or a.mask==b.mask:
            output.append(original);continue
        if a.locked:raise GeometryError("ISTE_TARGET")
        obj={"id":b.id,"categoryId":b.category,"geometryType":"MASK",
             "maskRle":{"size":[height,width],"counts":b.mask.counts}}
        if not large and original.get("points") and "maskRle" not in original and attempts and recovery_pixels>=width*height:
            attempts-=1;recovery_pixels-=width*height
            obj=iste_recover_polygon(obj,width,height,categories,checkpoint=checkpoint)
        ba,bc,bh=topology(a.mask,budget);aa,ac,ah=topology(b.mask,budget)
        changes.append({"id":b.id,"categoryId":b.category,"before":ba,"after":aa,
                        "beforeTopology":[bc,bh],"afterTopology":[ac,ah]})
        output.append(obj)
    if validate_objects(output,width,height,categories,decode_mask=not large)!=output:
        raise GeometryError("ISTE_CANONICAL_OUTPUT")
    if large:
        preview=iste_local_preview(objects,output,width,height,categories,changes,checkpoint=checkpoint)
    else:
        indices={k:i+1 for i,k in enumerate(sorted(categories))}
        before,_=semantic_mask(objects,width,height,indices,checkpoint=checkpoint)
        after,_=semantic_mask(output,width,height,indices,checkpoint=checkpoint)
        preview={"before":before,"after":after}
    binding={"operation":operation,"targetId":target_id,"otherId":other_id,
             "trace":copy.deepcopy(trace),"radius":radius,"seed":list(seed) if seed is not None else None,
             "protectedIds":sorted(protected),"beforeSha256":digest(canonical(objects)),
             "afterSha256":digest(canonical(output)),"intentSha256":digest(canonical(claims))}
    return {"objects":output,"changes":changes,**preview,"binding":binding,
            "candidatePixels":sum(c["after"] for c in changes),"targetId":target_id,"policyMode":operation}


def iste_replay_spatial(objects,width,height,categories,claims,protected,binding,*,checkpoint=lambda:None):
    from .training_class_mapping import canonical
    if not isinstance(binding,dict):raise GeometryError("ISTE_SPATIAL_EVIDENCE")
    try:
        result=iste_spatial_candidate(objects,width,height,categories,claims,protected,binding["operation"],
            binding["targetId"],other_id=binding["otherId"],trace=binding["trace"],radius=binding["radius"],
            seed=binding["seed"],checkpoint=checkpoint)
    except (KeyError,TypeError) as exc:raise GeometryError("ISTE_SPATIAL_EVIDENCE") from exc
    if canonical(result["binding"])!=canonical(binding):raise GeometryError("ISTE_SPATIAL_EVIDENCE_MISMATCH")
    return result["objects"]



def iste_partition_selector(points,width,height,category,categories):
    """Closed subregion selector, canonical COCO support (not an inferred cut)."""
    _dimensions(width,height)
    obj=validate_objects([{"id":"partition-selector","categoryId":category,"points":points}],
                         width,height,categories)[0]
    rle=coco_stats(obj,width,height)["rle"]
    counts=rle["counts"]
    return {"size":[height,width],"counts":counts.decode("ascii") if isinstance(counts,bytes) else counts}


def iste_identity_candidate(objects,width,height,categories,claims,protected,operation,source_ids,
                            survivor_id,*,new_id=None,new_category=None,selector=None,
                            checkpoint=lambda:None):
    """Bounded Merge/Split preview for canonical objects, not a mutation authority.

    Preserve the explicit survivor required by the ISTE specification. Return
    exact source/result bindings and lineage for the future unified draft
    owner; these are transient candidates, not an approved storage format.
    Attributes, external references, role and revision authorization must be
    checked by the caller before any future publication.
    """
    from .iste_geometry import Mask,Region,Budget,_check
    from .iste_advanced import merge,split
    from .training_class_mapping import canonical,digest
    _dimensions(width,height)
    large=width*height>2_000_000
    if validate_objects(objects,width,height,categories,decode_mask=not large)!=objects:
        raise GeometryError("ISTE_CANONICAL_INPUT")
    by_id={o["id"]:o for o in objects}
    if not isinstance(source_ids,(list,tuple)) or not source_ids or any(
            not isinstance(i,str) or i not in by_id for i in source_ids):
        raise GeometryError("ISTE_IDENTITY_SOURCE")
    if len(set(source_ids))!=len(source_ids) or survivor_id not in source_ids:
        raise GeometryError("ISTE_IDENTITY_SOURCE")
    if not isinstance(protected,(set,frozenset)) or not protected<=set(by_id) or protected.intersection(source_ids):
        raise GeometryError("ISTE_TARGET")
    if set(claims)!=set(by_id) or any(
            claims[i].get("intent")!="REGION_CONTOUR" for i in by_id):
        raise GeometryError("ISTE_REGION_INTENT_REQUIRED")
    # Normalize selection order to canonical object order, not click order.
    ids=[o["id"] for o in objects if o["id"] in source_ids]
    budget=Budget(50_000_000,50_000_000,checkpoint)
    old=[]
    for obj in objects:
        checkpoint()
        raw=coco_stats(obj,width,height,decode_mask=not large)["rle"]["counts"]
        old.append(Region(obj["id"],obj["categoryId"],Mask(height,width,
                   raw.decode("ascii") if isinstance(raw,bytes) else raw),obj["id"] in protected))
    old=tuple(old);_check(old,budget)
    if operation=="merge":
        if len(ids)<2 or new_id is not None or new_category is not None or selector is not None:
            raise GeometryError("ISTE_MERGE")
        if any(claims[i]!=claims[survivor_id] for i in ids):
            raise GeometryError("ISTE_MERGE_INTENT_MISMATCH")
        result=merge(old,ids,survivor_id,budget)
        lineage=[{"outputId":survivor_id,"sourceIds":ids}]
    elif operation=="split":
        if (len(ids)!=1 or not isinstance(new_id,str) or not 0<len(new_id)<=128
                or new_id in by_id or not isinstance(new_category,str) or new_category not in categories
                or not isinstance(selector,dict) or set(selector)!={"size","counts"}
                or selector["size"]!=[height,width] or not isinstance(selector["counts"],str)):
            raise GeometryError("ISTE_SPLIT_IDENTITY")
        selection=Mask(height,width,selector["counts"])
        result=split(old,survivor_id,selection,new_id,new_category,budget)
        lineage=[{"outputId":survivor_id,"sourceIds":ids},
                 {"outputId":new_id,"sourceIds":ids}]
    else:raise GeometryError("ISTE_OPERATION")
    previous={r.id:r for r in old}
    output=[]
    for region in result:
        checkpoint()
        prior=previous.get(region.id)
        if prior is region or (prior is not None and prior.mask==region.mask
                               and prior.category==region.category):
            output.append(by_id[region.id])
        else:
            output.append({"id":region.id,"categoryId":region.category,"geometryType":"MASK",
                           "maskRle":{"size":[height,width],"counts":region.mask.counts}})
    if validate_objects(output,width,height,categories,decode_mask=not large)!=output:
        raise GeometryError("ISTE_CANONICAL_OUTPUT")
    output_ids={row["outputId"] for row in lineage}
    if large:
        # Separate interval-union oracle, independent of combine/plan.
        # Compare the complete foreground union and total split area.
        from heapq import merge as merge_streams
        from itertools import zip_longest
        from .iste_geometry import intervals
        from .iste_runtime import _coalesce
        def union_stream(rows):
            return _coalesce(merge_streams(*(intervals(r.mask,budget) for r in rows)))
        left=[r for r in old if r.id in ids]
        right=[r for r in result if r.id in output_ids]
        total=0
        for a,b in zip_longest(union_stream(left),union_stream(right)):
            if a!=b:raise GeometryError("ISTE_IDENTITY_PIXEL_CONSERVATION")
            total+=a[1]-a[0]
        if operation=="split":
            # Independent native COCO area; no dense decode or merge.
            if sum(coco_stats(o,width,height,decode_mask=False)["area"]
                   for o in output if o["id"] in output_ids)!=total:
                raise GeometryError("ISTE_SPLIT_OVERLAP")
    else:
        # Keep the original independent dense oracle for smaller materials.
        selected_before=np.zeros((height,width),dtype=bool)
        selected_after=np.zeros_like(selected_before)
        output_ids={row["outputId"] for row in lineage}
        for obj in objects:
            if obj["id"] in ids:
                checkpoint()
                selected_before |= coco_mask.decode(coco_stats(obj,width,height)["rle"]).astype(bool)
        for obj in output:
            if obj["id"] in output_ids:
                checkpoint()
                mask=coco_mask.decode(coco_stats(obj,width,height)["rle"]).astype(bool)
                if operation=="split" and np.any(selected_after & mask):
                    raise GeometryError("ISTE_SPLIT_OVERLAP")
                selected_after |= mask
        if not np.array_equal(selected_before,selected_after):
            raise GeometryError("ISTE_IDENTITY_PIXEL_CONSERVATION")
    # Avoid aliasing caller-owned mutable lists in a confirmed preview.
    import copy
    binding={"operation":operation,"sourceIds":ids,"survivorId":survivor_id,
             "newId":new_id,"newCategory":new_category,"selector":copy.deepcopy(selector),
             "protectedIds":sorted(protected),"beforeSha256":digest(canonical(objects)),
             "afterSha256":digest(canonical(output)),"intentSha256":digest(canonical(claims)),
             "lineage":lineage}
    return {"objects":copy.deepcopy(output),"binding":binding}


def iste_identity_claims(before,after,claims):
    """Preserve exact unchanged claims; changed/new identities have no inferred origin."""
    import copy
    old={o["id"]:o for o in before}
    return {o["id"]:copy.deepcopy(claims[o["id"]]) if old.get(o["id"])==o
            else {"intent":"UNKNOWN","sourceTool":"UNKNOWN"} for o in after}


def iste_replay_identity(objects,width,height,categories,claims,protected,binding,*,checkpoint=lambda:None):
    """Replay a transient identity candidate against a trusted current context."""
    from .training_class_mapping import canonical
    if not isinstance(binding,dict):raise GeometryError("ISTE_IDENTITY_EVIDENCE")
    try:
        result=iste_identity_candidate(objects,width,height,categories,claims,protected,
            binding["operation"],binding["sourceIds"],binding["survivorId"],
            new_id=binding["newId"],new_category=binding["newCategory"],selector=binding["selector"],
            checkpoint=checkpoint)
    except (KeyError,TypeError) as exc:
        raise GeometryError("ISTE_IDENTITY_EVIDENCE") from exc
    if canonical(result["binding"])!=canonical(binding):
        raise GeometryError("ISTE_IDENTITY_EVIDENCE_MISMATCH")
    return result["objects"]


def iste_magnetic_context(objects,width,height,selected_id,hidden,*,checkpoint=lambda:None):
    """Prepare immutable foreign-mask candidates once for a pointer gesture."""
    from .iste_geometry import Mask,Budget
    _dimensions(width,height)
    decode_mask=width*height<=2_000_000
    selected=next((o for o in objects if o["id"]==selected_id),None)
    if selected is None:raise GeometryError("ISTE_TARGET")
    budget=Budget(50_000_000,50_000_000,checkpoint)
    prepared=[];stored=0
    for obj in objects:
        if obj["id"] in hidden or obj["categoryId"]==selected["categoryId"]:continue
        checkpoint()
        stats=coco_stats(obj,width,height,decode_mask=decode_mask)
        raw=stats["rle"]["counts"]
        counts=raw.decode("ascii") if isinstance(raw,bytes) else raw
        budget.charge(work=len(counts),chars=len(counts))
        stored+=len(counts)
        if stored>16*1024*1024:raise GeometryError("ISTE_SNAP_LIMIT")
        prepared.append((obj["categoryId"],tuple(stats["bbox"]),Mask(height,width,counts)))
    return tuple(prepared)


def iste_magnetic_snap(prepared,point,scale,previous=None,*,checkpoint=lambda:None):
    """Local snap with a retained edge until the screen-space exit threshold."""
    from .iste_geometry import Budget,combine
    from .iste_spatial import magnetic_edges,snap
    if not math.isfinite(scale) or scale<=0 or len(point)!=2 or not all(math.isfinite(v) for v in point):
        raise GeometryError("ISTE_SNAP_LIMIT")
    budget=Budget(50_000_000,50_000_000,checkpoint)
    edges=set();unions={}
    for category,(x,y,w,h),mask in prepared:
        if not x-8<=point[0]<=x+w+8 or not y-8<=point[1]<=y+h+8:continue
        unions[category]=combine(unions[category],mask,"union",budget) if category in unions else mask
    for mask in unions.values():
        edges.update(magnetic_edges(mask,point,budget))
        if len(edges)>10000:raise GeometryError("ISTE_SNAP_LIMIT")
    q,edge=snap(tuple(point),sorted(edges),enter=6/scale,exit=9/scale,cap=8,previous=previous)
    return list(q),edge


def iste_magnetic_vertex(objects,width,height,selected_id,point,scale,hidden,*,checkpoint=lambda:None):
    """Compatibility wrapper for the previous stateless release-only API."""
    prepared=iste_magnetic_context(objects,width,height,selected_id,hidden,checkpoint=checkpoint)
    return iste_magnetic_snap(prepared,point,scale,checkpoint=checkpoint)[0]
