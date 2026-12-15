"""Exact pixel-boundary polygon for an existing binary mask; otherwise lossless RLE."""
import numpy as np
from .geometry import mask_from_array,validate_objects,coco_stats,GeometryError

def polygon_or_rle(mask,*,identifier="research",category="class-1"):
    from pycocotools import mask as cm
    m=np.asarray(mask)
    if m.ndim!=2: raise GeometryError("Expected binary raster")
    h,w=m.shape
    base={"id":identifier,"categoryId":category}
    categories={category:category}
    fallback={**base,"geometryType":"MASK","maskRle":mask_from_array(m,w,h)}
    if m.size>2_000_000: return fallback
    m=m.astype(bool)
    # Each exposed pixel side is directed clockwise. Multiple loops, touching
    # vertices and holes cannot be represented by a single simple polygon.
    p=np.pad(m,1)
    sides=(m&~p[:-2,1:-1],m&~p[1:-1,2:],m&~p[2:,1:-1],m&~p[1:-1,:-2])
    if sum(int(s.sum()) for s in sides)>50_000: return fallback
    offsets=((0,0,1,0),(1,0,1,1),(1,1,0,1),(0,1,0,0))
    edges={}; ends=set()
    for side,(ax,ay,bx,by) in zip(sides,offsets):
        for y,x in zip(*np.where(side)):
            a=(int(x)+ax,int(y)+ay); b=(int(x)+bx,int(y)+by)
            if a in edges or b in ends: return fallback
            edges[a]=b; ends.add(b)
    if not edges or set(edges)!=ends: return fallback
    first=min(edges); loop=[first]; cur=edges[first]
    while cur!=first and len(loop)<len(edges):
        loop.append(cur); cur=edges[cur]
    if cur!=first or len(loop)!=len(edges): return fallback
    corners=[]
    for i,b in enumerate(loop):
        a,c=loop[i-1],loop[(i+1)%len(loop)]
        if (b[0]-a[0],b[1]-a[1])!=(c[0]-b[0],c[1]-b[1]): corners.append(list(b))
    if not 3<=len(corners)<=5000: return fallback
    obj={**base,"points":corners}
    try:
        obj=validate_objects([obj],w,h,categories)[0]
        if np.array_equal(cm.decode(coco_stats(obj,w,h)["rle"]),m): return obj
    except GeometryError:
        pass
    return fallback
