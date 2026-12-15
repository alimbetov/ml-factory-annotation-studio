"""Bounded polygon-to-model-mask refinement; no model loading or persistence here."""
import math
import numpy as np
from pycocotools import mask as coco_mask
from shapely.geometry import Polygon
from .geometry import coco_stats, validate_objects
from .segmentation import Prompts

MAX_SHIFT = 32
MIN_OVERLAP = .5


def polygon_prompts(obj, identity):
    if "maskRle" in obj or obj.get("geometryType") == "MASK":
        raise ValueError("Exact RLE is not a vertex-editable polygon")
    p = Polygon(obj["points"])
    if not p.is_valid or p.area <= 0:
        raise ValueError("Invalid source polygon")
    x0,y0,x1,y1 = p.bounds
    inside = p.representative_point()
    x = min(identity.width-1, max(0., inside.x))
    y = min(identity.height-1, max(0., inside.y))
    box = (max(0.,x0-MAX_SHIFT),max(0.,y0-MAX_SHIFT),
           min(identity.width,x1+MAX_SHIFT),min(identity.height,y1+MAX_SHIFT))
    prompts = Prompts(((x,y,1),),box)
    prompts.arrays(identity)
    return prompts


def _iou(a,b):
    union = np.count_nonzero(a|b)
    return np.count_nonzero(a&b)/union if union else 0.


def snap_to_mask(obj, mask, width, height, checkpoint=lambda:None):
    """Keep ordered vertices, move only to nearby pixel transition edges.
    Reject invalid/topology-changing or non-improving proposals rather than repair silently.
    """
    if "maskRle" in obj or obj.get("geometryType") == "MASK":
        raise ValueError("Exact RLE is not a vertex-editable polygon")
    labels = {obj["categoryId"]: obj["categoryId"]}
    old = validate_objects([obj],width,height,labels)[0]
    mask = np.asarray(mask,dtype=bool)
    if mask.shape != (height,width) or not mask.any() or width*height>12_000_000:
        raise ValueError("Invalid AI contour mask")
    def raster(o):
        return coco_mask.decode(coco_stats(o,width,height)["rle"]).astype(bool)
    original_mask = raster(old)
    before = _iou(original_mask,mask)
    if before < MIN_OVERLAP:
        raise ValueError("AI mask does not sufficiently overlap the selected polygon")
    points=[]; shifts=[]
    for x,y in old["points"]:
        checkpoint()
        # Local transition segments on pixel edges; avoid snapping to pixel centres.
        l=max(0,math.floor(x-MAX_SHIFT)-1);r=min(width,math.ceil(x+MAX_SHIFT)+1)
        t=max(0,math.floor(y-MAX_SHIFT)-1);b=min(height,math.ceil(y+MAX_SHIFT)+1)
        patch=mask[t:b,l:r]
        vy,vx=np.nonzero(patch[:,1:]!=patch[:,:-1])
        hy,hx=np.nonzero(patch[1:,:]!=patch[:-1,:])
        # Nearest point on each unit-length transition segment.
        xs=np.concatenate((l+vx+1, np.clip(x,l+hx,l+hx+1)))
        ys=np.concatenate((np.clip(y,t+vy,t+vy+1), t+hy+1))
        if not len(xs):
            points.append([x,y]);shifts.append(0.);continue
        d=(xs-x)**2+(ys-y)**2
        i=int(np.argmin(d))
        if d[i] > MAX_SHIFT**2:
            points.append([x,y]);shifts.append(0.);continue
        points.append([float(xs[i]),float(ys[i])]);shifts.append(float(np.sqrt(d[i])))
    checkpoint()
    candidate=validate_objects([dict(old,points=points)],width,height,labels)[0]
    old_poly,new_poly=Polygon(old["points"]),Polygon(candidate["points"])
    if old_poly.exterior.is_ccw != new_poly.exterior.is_ccw or not .5 <= new_poly.area/old_poly.area <= 2:
        raise ValueError("AI contour changes polygon orientation or area excessively")
    candidate_mask=raster(candidate)
    after=_iou(candidate_mask,mask)
    if _iou(candidate_mask,original_mask)<MIN_OVERLAP or after<=before+1e-6:
        raise ValueError("No safe improvement against the model mask")
    return {"points":candidate["points"],"moved":sum(v>1e-6 for v in shifts),
            "maxShift":max(shifts),"beforeIoU":before,"afterIoU":after}
