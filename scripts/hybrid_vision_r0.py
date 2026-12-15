"""Research-only contrast-aware candidates. No product or acceptance state changes."""
from __future__ import annotations
import cv2
import numpy as np

POLICY = "HV_CANDIDATE_V1"
MAX_CANDIDATES = 4

def enhanced(rgb):
    if rgb.dtype != np.uint8 or rgb.ndim != 3 or rgb.shape[2] != 3:
        raise ValueError("Expected uint8 RGB")
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
    lab[:,:,0] = cv2.createCLAHE(clipLimit=2.0,tileGridSize=(8,8)).apply(lab[:,:,0])
    return cv2.cvtColor(lab,cv2.COLOR_LAB2RGB)

def response(rgb):
    lab = cv2.cvtColor(rgb,cv2.COLOR_RGB2LAB)
    planes = [cv2.GaussianBlur(lab[:,:,i],(3,3),.65) for i in range(3)]
    sizes = sorted({max(3,int(round(min(rgb.shape[:2])*f))|1) for f in (.025,.075,.19)})
    values = [cv2.morphologyEx(p,op,cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(s,s)))
              for p in planes for s in sizes for op in (cv2.MORPH_BLACKHAT,cv2.MORPH_TOPHAT)]
    return np.maximum.reduce(values)

def detected(rgb):
    r = response(rgb)
    med = float(np.median(r))
    mad = float(np.median(np.abs(r.astype(np.float32)-med)))
    return (r >= max(12, med+4*max(1,mad))).astype(np.uint8)

def components(binary, limit=MAX_CANDIDATES):
    n, labels, stats, _ = cv2.connectedComponentsWithStats(np.ascontiguousarray(binary,dtype=np.uint8),connectivity=8)
    area = binary.size
    selected = sorted((i for i in range(1,n) if 5 <= stats[i,cv2.CC_STAT_AREA] <= .6*area),
                      key=lambda i:(-int(stats[i,cv2.CC_STAT_AREA]),i))[:limit]
    return [(labels==i).astype(np.uint8) for i in selected]

def candidate_masks(rgb, mode):
    if mode == "RAW": return components(detected(rgb))
    if mode == "CLAHE": return components(detected(enhanced(rgb)))
    if mode != "FUSED": raise ValueError("Unknown mode")
    raw, contrast = detected(rgb), detected(enhanced(rgb))
    # Enhanced-only regions need nearby original evidence. This is a hypothesis, not truth.
    support = cv2.dilate(raw,np.ones((5,5),np.uint8))
    return components(raw | (contrast & support))

def spread(mask, count, first=None):
    yy,xx = np.where(mask)
    if not len(xx) or count<=0: return []
    xy = np.column_stack((xx,yy)).astype(np.int32)
    if first is None: first=tuple(xy[0])
    chosen=[]; distances=np.full(len(xy),np.inf)
    x,y=first
    for _ in range(min(count,len(xy))):
        i=int(np.argmin((xy[:,0]-x)**2+(xy[:,1]-y)**2))
        p=tuple(int(v) for v in xy[i]); chosen.append(p)
        distances=np.minimum(distances, np.sum((xy-xy[i])**2,axis=1))
        distances[i]=-1
        if np.max(distances)<=0: break
        x,y=xy[int(np.argmax(distances))]
    return chosen

def prompt_coordinates(mask, all_candidates=None):
    """Two spread foreground points, two nearby background points, one padded box.
    Inputs are image-derived candidate masks, never reference labels in autonomous mode.
    """
    m=np.ascontiguousarray(mask,dtype=np.uint8)
    if m.ndim!=2 or not m.any() or m.all(): raise ValueError("Nonempty bounded candidate required")
    h,w=m.shape; ys,xs=np.where(m)
    dist=cv2.distanceTransform(np.pad(m,1),cv2.DIST_L2,5)[1:-1,1:-1]
    y,x=np.unravel_index(int(np.argmax(dist)),m.shape)
    pos=spread(m,2,(x,y))
    blocked=m if all_candidates is None else (m|all_candidates)
    ring=(cv2.dilate(m,np.ones((13,13),np.uint8))>0)&(blocked==0)
    neg=spread(ring,2)
    # If local background is uncertain, do not manufacture a negative prompt.
    points=tuple((float(x)+.5,float(y)+.5,1) for x,y in pos)+tuple((float(x)+.5,float(y)+.5,0) for x,y in neg)
    box=(max(0,int(xs.min())-3),max(0,int(ys.min())-3),min(w,int(xs.max())+4),min(h,int(ys.max())+4))
    return points,box

def polygon_or_rle(mask):
    """Accept polygon only if exact COCO raster round trip; preserve holes and branches by RLE."""
    from backend.studio.geometry import mask_from_array, validate_objects, coco_stats, GeometryError
    from pycocotools import mask as cm
    m=np.ascontiguousarray(mask,dtype=np.uint8); h,w=m.shape
    base={"id":"research","categoryId":"class-1"}
    rle={**base,"geometryType":"MASK","maskRle":mask_from_array(m,w,h)}
    assert np.array_equal(cm.decode(coco_stats(rle,w,h)["rle"]),m)
    contours,hierarchy=cv2.findContours(m,cv2.RETR_CCOMP,cv2.CHAIN_APPROX_SIMPLE)
    if len(contours)==1:
        for eps in (2.,1.,.5,0.):
            pts=cv2.approxPolyDP(contours[0],eps,True).reshape(-1,2).tolist()
            obj={**base,"points":pts}
            try:
                obj=validate_objects([obj],w,h)[0]
                if np.array_equal(cm.decode(coco_stats(obj,w,h)["rle"]),m): return obj
            except GeometryError:
                pass
    return validate_objects([rle],w,h)[0]
