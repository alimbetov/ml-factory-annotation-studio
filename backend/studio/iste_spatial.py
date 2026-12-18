"""Bounded spatial candidates; pure lab, no GUI or persistence."""
import math
import numpy as np
from .iste_geometry import Mask, Region, intervals, encode, plan, _check

MAX_PIXELS = 2_000_000


def dense(mask, budget):
    if not 0 < mask.height * mask.width <= MAX_PIXELS:
        raise ValueError('ISTE_SPATIAL_LIMIT')
    budget.charge(work=mask.height * mask.width)
    flat = np.zeros(mask.height * mask.width, dtype=np.uint8)
    for lo, hi in intervals(mask, budget):
        flat[lo:hi] = 1
    return flat.reshape((mask.height, mask.width), order='F')


def encoded(array, budget):
    if array.ndim != 2 or array.dtype.kind not in "bui":
        raise ValueError('ISTE_BINARY_MASK')
    h,w = array.shape
    if not 0 < h*w <= MAX_PIXELS:
        raise ValueError('ISTE_SPATIAL_LIMIT')
    budget.charge(work=h*w)
    if np.any((array != 0) & (array != 1)):
        raise ValueError('ISTE_BINARY_MASK')
    def spans():
        start = None
        for i,v in enumerate(array.ravel(order='F')):
            if v and start is None: start=i
            elif not v and start is not None:
                yield start,i
                start=None
        if start is not None: yield start,h*w
    return encode(h,w,spans(),budget)


def topology(mask,budget):
    import cv2
    if mask.height*mask.width>MAX_PIXELS:
        # All foreground is contained in the exact bounding box. A padded
        # exterior preserves the same 8/4 connectivity and hole count.
        from .iste_runtime import crop
        H=mask.height;x0=mask.width;y0=H;x1=y1=0
        for lo,hi in intervals(mask,budget):
            l,r=lo//H,(hi-1)//H
            x0=min(x0,l);x1=max(x1,r+1)
            y0=min(y0,lo%H if l==r else 0)
            y1=max(y1,(hi-1)%H+1 if l==r else H)
        if x1<=x0 or y1<=y0:raise ValueError('ISTE_EMPTY_REGION')
        w,h=x1-x0,y1-y0
        if w*h>MAX_PIXELS or 128*(w+2)*(h+2)>budget.allocation_bytes:
            raise ValueError('ISTE_TOPOLOGY_LIMIT')
        mask=crop(mask,(x0,y0,w,h),budget)
    a=dense(mask,budget)
    if not a.any(): raise ValueError('ISTE_EMPTY_REGION')
    fg=cv2.connectedComponents(a,connectivity=8)[0]-1
    budget.charge(work=a.size)
    bg=cv2.connectedComponents(np.pad(1-a,1,constant_values=1),connectivity=4)[0]-2
    budget.charge(work=a.size)
    return int(a.sum()),fg,bg


def shared(regions, a_id, b_id, corridor, chain, budget):
    """Grid-edge barrier; every writable component needs one fixed class anchor.

    Chain consists of adjacent distinct grid vertices. Fixed labels outside
    corridor supply anchors; deny ambiguous or unsupported cases. No ROI mapping yet.
    """
    old=tuple(regions); _check(old,budget)
    by_id={r.id:r for r in old}
    if a_id==b_id or a_id not in by_id or b_id not in by_id:
        raise ValueError('ISTE_SHARED_TARGET')
    a,b=by_id[a_id],by_id[b_id]
    if a.locked or b.locked or a.category==b.category:
        raise ValueError('ISTE_SHARED_TARGET')
    if (corridor.height,corridor.width)!=(a.mask.height,a.mask.width):
        raise ValueError('ISTE_DIMENSION_MISMATCH')
    aa,bb,rr=(dense(m,budget).astype(bool) for m in (a.mask,b.mask,corridor))
    h,w=aa.shape; support=aa|bb
    if not rr.any() or np.any(rr & ~support): raise ValueError('ISTE_CORRIDOR')
    import cv2
    budget.charge(work=h*w)
    if cv2.connectedComponents(rr.astype(np.uint8),connectivity=4)[0]!=2:
        raise ValueError('ISTE_SHARED_DISCONNECTED')
    for other in old:
        if other.id not in (a_id,b_id) and np.any(rr & dense(other.mask,budget).astype(bool)):
            raise ValueError('ISTE_SHARED_THIRD')
    if not (2<=len(chain)<=10000): raise ValueError('ISTE_CHAIN')
    vertices=[]
    for p in chain:
        if len(p)!=2 or any(type(v) is not int for v in p): raise ValueError('ISTE_CHAIN')
        x,y=p
        if not (0<=x<=w and 0<=y<=h): raise ValueError('ISTE_CHAIN')
        vertices.append((x,y))
    if len(set(vertices))!=len(vertices): raise ValueError('ISTE_CHAIN')
    def inside(p): return 0<=p[0]<w and 0<=p[1]<h
    def writable(p): return inside(p) and rr[p[1],p[0]]
    def label(p): return 1 if aa[p[1],p[0]] else 2 if bb[p[1],p[0]] else 0
    def sides(u,v):
        x,y=min(u[0],v[0]),min(u[1],v[1])
        if u[0]==v[0]: return ((x-1,y),(x,y))
        return ((x,y-1),(x,y))
    def endpoint_anchor(p):
        x,y=p
        around=[(x-1,y-1),(x,y-1),(x-1,y),(x,y)]
        fixed={label(q) for q in around if inside(q) and not writable(q)}
        return {1,2}<=fixed
    # Require endpoints attached to fixed A/B contact, not an isolated line.
    if not endpoint_anchor(vertices[0]) or not endpoint_anchor(vertices[-1]):
        raise ValueError('ISTE_SHARED_ENDPOINT')
    barriers=set()
    for u,v in zip(vertices,vertices[1:]):
        budget.charge(work=1)
        if abs(u[0]-v[0])+abs(u[1]-v[1])!=1: raise ValueError('ISTE_CHAIN')
        p,q=sides(u,v)
        if not (inside(p) and inside(q) and support[p[1],p[0]] and support[q[1],q[0]] and (writable(p) or writable(q))):
            raise ValueError('ISTE_CHAIN_SCOPE')
        barriers.add(tuple(sorted((p,q))))
    result=np.zeros((h,w),np.uint8)
    result[aa & ~rr]=1; result[bb & ~rr]=2
    budget.charge(work=h*w)
    visited=np.zeros((h,w),bool)
    queue=np.empty(h*w,dtype=np.int32)
    for index in range(h*w):
        y,x=divmod(index,w)
        if not rr[y,x] or visited[y,x]: continue
        queue[0]=index;head=0;tail=1;anchors=set();visited[y,x]=True
        while head<tail:
            budget.charge(work=1)
            py,px=divmod(int(queue[head]),w);head+=1;p=(px,py)
            for q in ((px-1,py),(px+1,py),(px,py-1),(px,py+1)):
                if not inside(q) or tuple(sorted((p,q))) in barriers: continue
                qx,qy=q
                if rr[qy,qx]:
                    if not visited[qy,qx]:
                        visited[qy,qx]=True;queue[tail]=qy*w+qx;tail+=1
                elif label(q): anchors.add(label(q))
        if len(anchors)!=1: raise ValueError('ISTE_SHARED_AMBIGUOUS')
        result.ravel()[queue[:tail]]=anchors.pop()
    new_a,new_b=result==1,result==2
    if not new_a.any() or not new_b.any() or not np.array_equal(new_a|new_b,support):
        raise ValueError('ISTE_SHARED_INVARIANT')
    # Reject a barrier that doesn't actually separate different labels.
    for p,q in barriers:
        if result[p[1],p[0]]==result[q[1],q[0]]: raise ValueError('ISTE_SHARED_REDUNDANT')
    output=tuple(Region(r.id,r.category,encoded(new_a if r is a else new_b,budget),r.locked)
                 if (r is a and not np.array_equal(aa,new_a)) or (r is b and not np.array_equal(bb,new_b)) else r for r in old)
    _check(output,budget)
    return output


def snap(point, edges, enter=6, exit=9, cap=8, previous=None):
    """Canonical-coordinate candidate snap, not UI/DPR qualified."""
    if len(edges)>10000 or not (0<enter<=exit and cap>0): raise ValueError('ISTE_SNAP_LIMIT')
    x,y=point
    if not all(math.isfinite(v) for v in (x,y,enter,exit,cap)): raise ValueError('ISTE_SNAP_INPUT')
    candidates=[]
    for edge in edges:
        (x1,y1),(x2,y2)=edge
        if not all(type(v) is int for v in (x1,y1,x2,y2)) or abs(x1-x2)+abs(y1-y2)!=1:
            raise ValueError('ISTE_SNAP_EDGE')
        q=(max(min(x1,x2),min(max(x1,x2),x)),max(min(y1,y2),min(max(y1,y2),y)))
        d=(x-q[0])**2+(y-q[1])**2
        candidates.append((d,q,edge))
    retained=[c for c in candidates if c[2]==previous and c[0]<=min(exit,cap)**2]
    if retained: return retained[0][1],retained[0][2]
    candidates=[c for c in candidates if c[0]<=min(enter,cap)**2]
    if not candidates: return point,None
    d=min(c[0] for c in candidates); best=[c for c in candidates if c[0]==d]
    if len(best)!=1: return point,None
    return best[0][1],best[0][2]


def brush(regions,target,points,radius,mode,budget):
    """Exact integer capsule sweep over pixel centers, full bounded lab canvas."""
    h,w=target.mask.height,target.mask.width
    if type(radius) is not int or not 1<=radius<=16:raise ValueError('ISTE_BRUSH_LIMIT')
    a=capsule_stroke(h,w,points,radius,budget)
    old=tuple(regions)
    current=next((r for r in old if r.id==target.id),None)
    if mode=='protect' and current is not None:
        a |= dense(current.mask,budget)
    return plan(old,Region(target.id,target.category,encoded(a,budget),target.locked),mode,budget)


def shared_trace(regions,a_id,b_id,points,budget,margin=2,*,diagonal=False):
    """Bounded two-anchor grid trace. Legacy orthogonal replay is unchanged.

    Explicit diagonal mode uses deterministic integer grid conversion.
    The corridor must be supported by A/B; anchored-component validation
    rejects unsupported, crossing or ambiguous edits.
    """
    old=tuple(regions)
    by_id={r.id:r for r in old}
    if a_id not in by_id or b_id not in by_id or a_id==b_id:
        raise ValueError("ISTE_SHARED_TARGET")
    h,w=by_id[a_id].mask.height,by_id[a_id].mask.width
    if not 0<h*w<=60_000_000 or not 2<=len(points)<=10000 or type(margin) is not int or not 1<=margin<=8:
        raise ValueError("ISTE_SHARED_TRACE")
    trace=[]
    for point in points:
        if len(point)!=2 or any(type(v) not in (int,float) or not math.isfinite(v) for v in point):
            raise ValueError("ISTE_SHARED_TRACE")
        x,y=point
        if not (0<=x<=w and 0<=y<=h):raise ValueError("ISTE_SHARED_TRACE")
        q=(math.floor(x+.5),math.floor(y+.5))
        if not trace or q!=trace[-1]:trace.append(q)
    if len(trace)<2:raise ValueError("ISTE_SHARED_TRACE")
    x0,y0=trace[0];x1,y1=trace[-1]
    xs=[p[0] for p in trace];ys=[p[1] for p in trace]
    if y0!=y1 and (x0==x1 or diagonal) and {y0,y1}=={min(ys),max(ys)} and (
            not diagonal or abs(y1-y0)>=abs(x1-x0) or {x0,x1}!={min(xs),max(xs)}):
        left,right=max(0,min(xs)-margin),min(w,max(xs)+margin)
        top,bottom=min(ys),max(ys)
    elif x0!=x1 and (y0==y1 or diagonal) and {x0,x1}=={min(xs),max(xs)}:
        left,right=min(xs),max(xs)
        top,bottom=max(0,min(ys)-margin),min(h,max(ys)+margin)
    else:raise ValueError("ISTE_SHARED_TRACE_ANCHORS")
    chain=[trace[0]]
    for (x,y),(u,v) in zip(trace,trace[1:]):
        if x!=u and y!=v and not diagonal:raise ValueError("ISTE_SHARED_TRACE_ORTHOGONAL")
        nx,ny=abs(u-x),abs(v-y)
        steps=nx+ny
        if len(chain)+steps>10000:raise ValueError("ISTE_CHAIN")
        budget.charge(work=steps)
        dx=(u>x)-(u<x);dy=(v>y)-(v<y)
        # Integer crossing order; corner ties use explicit X-first ordering.
        ix=iy=0
        while ix<nx or iy<ny:
            if iy==ny or (ix<nx and (2*ix+1)*ny<=(2*iy+1)*nx):
                ix+=1
            else:iy+=1
            chain.append((x+ix*dx,y+iy*dy))
    if h*w<=MAX_PIXELS:
        budget.charge(work=h*w)
        corridor=np.zeros((h,w),np.uint8)
        corridor[top:bottom,left:right]=1
        return shared(old,a_id,b_id,encoded(corridor,budget),chain,budget)
    # One fixed pixel of context contains all anchors and all side/neighbor
    # queries of the existing writable-corridor algorithm. No writable pixel
    # is truncated at an artificial edge.
    from .iste_runtime import crop_regions,patch
    _check(old,budget)
    if left>=right or top>=bottom:raise ValueError("ISTE_CORRIDOR")
    x=max(0,left-1);y=max(0,top-1)
    rw=min(w,right+1)-x;rh=min(h,bottom+1)-y
    box=(x,y,rw,rh)
    if rw*rh>MAX_PIXELS:raise ValueError("ISTE_SHARED_ROI_LIMIT")
    local=crop_regions(old,box,budget)
    budget.charge(work=rw*rh)
    corridor=np.zeros((rh,rw),np.uint8)
    corridor[top-y:bottom-y,left-x:right-x]=1
    changed={r.id:r for r in shared(local,a_id,b_id,encoded(corridor,budget),
                                    [(u-x,v-y) for u,v in chain],budget)}
    prior={r.id:r for r in local}
    output=tuple(Region(r.id,r.category,patch(r.mask,box,changed[r.id].mask,budget),r.locked)
                 if r.id in (a_id,b_id) and changed[r.id]!=prior[r.id] else r for r in old)
    _check(output,budget)
    return output


def magnetic_edges(mask,point,budget,cap=8):
    """Read-only local grid edges of a foreign mask, no full-frame decode."""
    from .iste_runtime import crop
    x,y=point;h,w=mask.height,mask.width
    if not all(math.isfinite(v) for v in (x,y,cap)) or not 0<cap<=8:
        raise ValueError("ISTE_SNAP_INPUT")
    left=max(0,math.floor(x-cap)-1);right=min(w,math.ceil(x+cap)+1)
    top=max(0,math.floor(y-cap)-1);bottom=min(h,math.ceil(y+cap)+1)
    if left>=right or top>=bottom:return ()
    a=dense(crop(mask,(left,top,right-left,bottom-top),budget),budget)
    edges=[]
    # Internal pixel interfaces only. The crop border is not a true contour.
    for yy,xx in np.argwhere(a[:,1:]!=a[:,:-1]):
        u,v=int(xx)+left+1,int(yy)+top
        edges.append(((u,v),(u,v+1)))
    for yy,xx in np.argwhere(a[1:,:]!=a[:-1,:]):
        u,v=int(xx)+left,int(yy)+top+1
        edges.append(((u,v),(u+1,v)))
    budget.charge(work=a.size+len(edges))
    return tuple(edges)


def capsule_stroke(height,width,points,radius,budget):
    """Exact integer-center swept disk; original editor integer quantization.

    Rows are chunked so a long diagonal never allocates a full distance tensor.
    """
    if not 0<height*width<=MAX_PIXELS or type(radius) is not int or not 1<=radius<=100 or not 1<=len(points)<=10000:
        raise ValueError("ISTE_BRUSH_LIMIT")
    for x,y in points:
        if type(x) is not int or type(y) is not int or not (0<=x<width and 0<=y<height):
            raise ValueError("ISTE_BRUSH_POINT")
    budget.charge(work=height*width)
    a=np.zeros((height,width),np.uint8)
    for (x0,y0),(x1,y1) in zip(points,points[1:] or points):
        dx,dy=x1-x0,y1-y0;length=dx*dx+dy*dy
        left,right=max(0,min(x0,x1)-radius),min(width,max(x0,x1)+radius+1)
        top,bottom=max(0,min(y0,y1)-radius),min(height,max(y0,y1)+radius+1)
        # int64 cross-product square needs an explicit bound for extreme shapes.
        # For an admitted bounding box the cross product is <=2*width*height.
        budget.charge(work=(right-left)*(bottom-top))
        if 128*min(65536,(right-left)*(bottom-top))>budget.allocation_bytes:
            raise ValueError("ISTE_ALLOCATION")
        for yy in range(top,bottom):
            for lo in range(left,right,65536):
                hi=min(right,lo+65536)
                budget.checkpoint()
                u=np.arange(lo,hi,dtype=np.int64)-x0;v=yy-y0
                dot=u*dx+v*dy
                cross=u*dy-v*dx
                hit=np.where(dot<=0,u*u+v*v<=radius*radius,
                    np.where(dot>=length,(u-dx)**2+(v-dy)**2<=radius*radius,
                             cross*cross<=radius*radius*length))
                a[yy,lo:hi]|=hit
    return a


def sparse_capsule_stroke(height,width,points,radius,budget):
    """Canonical exact swept disk; rasterize only its bounded support box."""
    from .iste_geometry import Mask,_size
    from .iste_runtime import lift
    _size(Mask(height,width,""))
    if type(radius) is not int or not 1<=radius<=100 or not 1<=len(points)<=10000:
        raise ValueError("ISTE_BRUSH_LIMIT")
    for x,y in points:
        if type(x) is not int or type(y) is not int or not (0<=x<width and 0<=y<height):
            raise ValueError("ISTE_BRUSH_POINT")
    x=max(0,min(p[0] for p in points)-radius)
    y=max(0,min(p[1] for p in points)-radius)
    w=min(width,max(p[0] for p in points)+radius+1)-x
    h=min(height,max(p[1] for p in points)+radius+1)-y
    if w*h>MAX_PIXELS or 128*w*h>budget.allocation_bytes:
        raise ValueError("ISTE_BRUSH_ROI_LIMIT")
    local=capsule_stroke(h,w,[(u-x,v-y) for u,v in points],radius,budget)
    return lift(encoded(local,budget),Mask(height,width,""),(x,y,w,h),budget)
