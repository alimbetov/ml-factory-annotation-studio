"""Model-free radial contrast search in canonical image coordinates."""
import io
import math
import numpy as np
from PIL import Image
from shapely.geometry import Polygon, LineString
from .geometry import validate_objects

MAX_PIXELS = 12_000_000
MAX_SEARCH = 128.0
MIN_CONTRAST = 16.0
HALF_WINDOW = 3.0
DIRECTIONS = ("INWARD", "OUTWARD", "BOTH")


def _sample(rgb, xy):
    # Polygon coordinates denote pixel edges; sample RGB at pixel centres.
    x=np.clip(xy[:,0]-.5,0,rgb.shape[1]-1)
    y=np.clip(xy[:,1]-.5,0,rgb.shape[0]-1)
    i=x.astype(int);j=y.astype(int)
    k=np.minimum(i+1,rgb.shape[1]-1);l=np.minimum(j+1,rgb.shape[0]-1)
    dx=(x-i)[:,None];dy=(y-j)[:,None]
    return ((1-dy)*((1-dx)*rgb[j,i]+dx*rgb[j,k])
            +dy*((1-dx)*rgb[l,i]+dx*rgb[l,k]))


def refine_radial(obj, png, width, height, checkpoint=lambda:None, *, direction="BOTH"):
    """Restrict candidate displacement along each ray; never reverse direction.
    
    INWARD: [-reach, 0]; OUTWARD: [0, reach]; BOTH: [-reach, reach].
    Samples around a candidate still straddle the edge to measure contrast.
    """
    if direction not in DIRECTIONS:
        raise ValueError("Unknown radial search direction")
    if "maskRle" in obj or obj.get("geometryType")=="MASK":
        raise ValueError("Exact RLE is not a vertex-editable polygon")
    if width*height>MAX_PIXELS:
        raise ValueError("Contrast refinement exceeds 12 megapixels")
    labels={obj["categoryId"]:obj["categoryId"]}
    old=validate_objects([obj],width,height,labels)[0]
    with Image.open(io.BytesIO(png)) as image:
        if image.size!=(width,height):
            raise ValueError("Contrast refinement image dimensions mismatch")
        rgb=np.asarray(image.convert("RGB"))
    polygon=Polygon(old["points"])
    center=polygon.centroid
    if not polygon.contains(center):
        center=polygon.representative_point()
    c=np.array([center.x,center.y])
    original=np.asarray(old["points"],dtype=float)
    # Non star-shaped rays can hit an unrelated part of the same polygon.
    # Skip those vertices instead of snapping across a concavity.
    points=original.copy()
    scores=[]
    skipped=0
    offsets=np.array([-3.,-2.,-1.,1.,2.,3.])
    visible_polygon=polygon.buffer(1e-7)
    for i,p in enumerate(original):
        checkpoint()
        radius=float(np.linalg.norm(p-c))
        if radius<4 or not visible_polygon.covers(LineString([c,p])):
            skipped+=1;continue
        unit=(p-c)/radius
        reach=min(radius/2,MAX_SEARCH)
        # Evaluate the full gradient neighbourhood, then filter candidates.
        # This prevents a wrong-direction peak from becoming a false endpoint peak.
        limit=math.floor(reach)
        shifts=np.arange(-limit-1,limit+2,dtype=float)
        locations=p+shifts[:,None]*unit
        samples=locations[:,None,:]+offsets[None,:,None]*unit
        valid=((samples[:,:,0]>=.5)&(samples[:,:,0]<=width-.5)
               &(samples[:,:,1]>=.5)&(samples[:,:,1]<=height-.5)).all(axis=1)
        values=_sample(rgb,samples.reshape(-1,2)).reshape(-1,6,3)
        # RGB contrast also detects equal-luminance colour transitions.
        contrast=np.linalg.norm(values[:,:3].mean(axis=1)-values[:,3:].mean(axis=1),axis=1)/math.sqrt(3)
        # Only local gradient peaks. Prefer strong nearby edges, not arbitrary
        # isolated bright pixels; equal candidates favour the original vertex.
        peak=(contrast>=np.r_[contrast[0],contrast[:-1]])&(contrast>=np.r_[contrast[1:],contrast[-1]])
        allowed=np.abs(shifts)<=limit
        if direction=="INWARD":
            allowed &= shifts<=0
        elif direction=="OUTWARD":
            allowed &= shifts>=0
        candidates=np.flatnonzero(allowed&valid&peak&(contrast>=MIN_CONTRAST))
        if not len(candidates):
            skipped+=1;continue
        best=max(candidates,key=lambda j:(contrast[j]/(1+abs(shifts[j])/max(reach,1)), -abs(shifts[j]),-j))
        if abs(shifts[best])<.5:
            continue
        points[i]=locations[best]
        scores.append(float(contrast[best]))
    checkpoint()
    # Apply only a valid simultaneous proposal, preserving vertex order,
    # orientation and reasonable overlap. Unsafe batches leave all points intact.
    try:
        candidate=validate_objects([dict(old,points=points.tolist())],width,height,labels)[0]
        shape=Polygon(candidate["points"])
        if (polygon.exterior.is_ccw!=shape.exterior.is_ccw
                or not .4<=shape.area/polygon.area<=2.5
                or polygon.intersection(shape).area/polygon.union(shape).area<.4):
            raise ValueError("Unsafe contour")
    except ValueError:
        return {"points":old["points"],"moved":0,"maxShift":0.,"skipped":len(original),"unsafe":True,"direction":direction}
    shift=np.linalg.norm(points-original,axis=1)
    return {"points":candidate["points"],"moved":int(np.count_nonzero(shift>=.5)),
            "maxShift":float(shift.max()),"skipped":skipped,"unsafe":False,"direction":direction,
            "meanContrast":float(np.mean(scores)) if scores else 0.}
