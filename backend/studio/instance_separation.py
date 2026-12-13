"""Human-guided watershed with explicit, lossless ridge assignment."""
import numpy as np
from .mask_topology import watershed_proposal
from .geometry import mask_from_array

MAX_PIXELS=2_000_000
MAX_SEEDS=8

def separate(rgb,mask,seeds):
    import cv2
    a=np.asarray(mask)
    if a.ndim!=2 or not 0<a.size<=MAX_PIXELS:
        raise ValueError("Separation limit: 2 megapixels; use a prepared crop")
    h,w=a.shape
    mask_from_array(a,w,h)
    if not 2<=len(seeds)<=MAX_SEEDS or len(set(seeds))!=len(seeds):
        raise ValueError("Choose 2–8 distinct seeds")
    n,components=cv2.connectedComponents(np.ascontiguousarray(a,dtype=np.uint8),connectivity=8)
    labels=[]
    for x,y in seeds:
        if type(x)is not int or type(y)is not int or not 0<x<w-1 or not 0<y<h-1 or not a[y,x]:
            raise ValueError("Seed must be inside mask and away from image border")
        labels.append(int(components[y,x]))
    if set(labels)!=set(range(1,n)):
        raise ValueError("Each connected component needs at least one seed")
    result=watershed_proposal(rgb,a,seeds)
    parts=[p.copy() for p in result["parts"]]
    # Reject foreign-component assignments rather than silently moving a region.
    for i,p in enumerate(parts):
        x,y=seeds[i]
        if not p[y,x] or np.any(p & (components!=labels[i])):
            raise ValueError("Watershed did not preserve seed ownership")
    unresolved=result["unresolved"]
    yy,xx=np.where(unresolved)
    for component in set(labels):
        use=np.flatnonzero(components[yy,xx]==component)
        if not use.size:continue
        # Integer Euclidean distance, tie goes to earlier seed. Preview is mandatory.
        ids=[i for i,label in enumerate(labels) if label==component]
        distances=np.stack([(xx[use]-seeds[i][0])**2+(yy[use]-seeds[i][1])**2 for i in ids])
        nearest=np.argmin(distances,axis=0)
        for j,i in enumerate(ids):
            chosen=use[nearest==j];parts[i][yy[chosen],xx[chosen]]=1
    combined=np.sum(parts,axis=0,dtype=np.uint16)
    if not np.array_equal(combined,a):
        raise ValueError("Partition lost or duplicated source pixels")
    for p in parts:mask_from_array(p,w,h)
    return parts,{"policy":"WATERSHED_NEAREST_SEED_RIDGES_1","seedCount":len(seeds),
                  "assignedUnresolvedPixels":int(unresolved.sum()),"sourceArea":int(a.sum()),
                  "partAreas":[int(p.sum()) for p in parts],"unionIoU":1.0,"overlapPixels":0,
                  "reviewRequired":True}
