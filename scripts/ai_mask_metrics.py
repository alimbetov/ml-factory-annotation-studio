"""Independent binary mask metrics, with explicit 2px boundary tolerance."""
import numpy as np


def binary(value):
    a=np.asarray(value)
    if a.ndim!=2 or not a.size or not np.isin(a,[0,1]).all():
        raise ValueError("Expected nonempty 2D binary raster")
    return a.astype(bool)


def boundary(mask):
    padded=np.pad(mask,1,constant_values=False)
    h,w=mask.shape
    interior=mask.copy()
    for dy,dx in ((-1,0),(1,0),(0,-1),(0,1)):
        interior &= padded[1+dy:1+dy+h,1+dx:1+dx+w]
    return mask & ~interior


def dilate(mask,radius):
    padded=np.pad(mask,radius,constant_values=False)
    h,w=mask.shape
    out=np.zeros_like(mask)
    for dy in range(-radius,radius+1):
        for dx in range(-radius,radius+1):
            if dy*dy+dx*dx<=radius*radius:
                out |= padded[radius+dy:radius+dy+h,radius+dx:radius+dx+w]
    return out


def evaluate(reference,prediction,*,tolerance=2):
    gt,pred=binary(reference),binary(prediction)
    if gt.shape!=pred.shape or not gt.any():
        raise ValueError("Same-sized nonempty target reference required")
    if type(tolerance) is not int or not 0<=tolerance<=10:
        raise ValueError("Invalid boundary tolerance")
    intersection=int(np.count_nonzero(gt & pred))
    union=int(np.count_nonzero(gt | pred))
    gb,pb=boundary(gt),boundary(pred)
    precision=float(np.count_nonzero(pb & dilate(gb,tolerance))/max(1,pb.sum()))
    recall=float(np.count_nonzero(gb & dilate(pb,tolerance))/gb.sum())
    return {"iou":intersection/union,
            "dice":2*intersection/int(gt.sum()+pred.sum()),
            "boundaryF1":2*precision*recall/(precision+recall) if precision+recall else 0.0,
            "boundaryTolerancePx":tolerance,
            "falsePositivePixels":int(np.count_nonzero(pred & ~gt)),
            "falseNegativePixels":int(np.count_nonzero(gt & ~pred))}


def first_at_threshold(sequence,threshold):
    for n,score in enumerate(sequence,1):
        if score>=threshold:
            return n
    return None


def prompt_adherence(mask,points):
    """Same diagnostic for every engine, not a change to candidate selection."""
    a=binary(mask)
    matched=0
    for x,y,label in points:
        i,j=int(x),int(y)
        if not 0<=i<a.shape[1] or not 0<=j<a.shape[0] or label not in (0,1):
            raise ValueError("Invalid prompt")
        matched+=int(bool(a[j,i])==bool(label))
    return {"matched":matched,"total":len(points),"allMatched":matched==len(points)}
