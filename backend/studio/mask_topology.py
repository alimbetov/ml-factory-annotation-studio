"""Explicit topology diagnostics and marker-based watershed proposal."""
import numpy as np
from .geometry import mask_from_array

def topology(mask):
    import cv2
    mask=np.asarray(mask)
    if mask.ndim!=2:
        raise ValueError("Expected 2-D mask")
    h,w=mask.shape
    mask_from_array(mask,w,h)
    foreground=np.ascontiguousarray(mask,dtype=np.uint8)
    components=cv2.connectedComponents(foreground,connectivity=8)[0]-1
    background=np.pad(1-foreground,1,constant_values=1)
    holes=cv2.connectedComponents(background,connectivity=4)[0]-2
    return {"area":int(foreground.sum()),"components":components,"holes":holes}

def watershed_proposal(rgb,mask,seeds):
    import cv2
    mask=np.asarray(mask)
    before=topology(mask)
    h,w=mask.shape
    if rgb.shape!=(h,w,3) or rgb.dtype!=np.uint8 or min(h,w)<3:
        raise ValueError("Invalid canonical RGB")
    if not 2<=len(seeds)<=200 or len(set(seeds))!=len(seeds):
        raise ValueError("Expected distinct integer instance seeds")
    markers=np.zeros((h,w),np.int32)
    markers[mask==0]=1
    for i,(x,y) in enumerate(seeds,2):
        if type(x)!=int or type(y)!=int or not 0<x<w-1 or not 0<y<h-1 or not mask[y,x]:
            raise ValueError("Seed must be inside source mask and image border")
        markers[y,x]=i
    cv2.watershed(np.ascontiguousarray(rgb),markers)
    parts=[((markers==i)&(mask==1)).astype(np.uint8) for i in range(2,len(seeds)+2)]
    for part in parts:
        topology(part)
    covered=np.logical_or.reduce(parts)
    unresolved=((mask==1)&~covered).astype(np.uint8)
    # Do not silently discard watershed ridges or pixels assigned to background.
    return {"parts":parts,"unresolved":unresolved,"before":before,
            "after":[topology(p) for p in parts],"review_required":True}
