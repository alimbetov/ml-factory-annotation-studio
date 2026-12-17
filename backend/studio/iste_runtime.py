"""Bounded canonical ROI and raw-proposal constraints for the isolated lab."""
import math
from .iste_geometry import Mask, Region, intervals, encode, combine, area, plan, _size, DENSE_PIXELS


def _window(mask, box):
    _size(mask)
    x,y,w,h=box
    if any(type(v) is not int for v in box) or min(x,y)<0 or min(w,h)<=0 or x+w>mask.width or y+h>mask.height or w*h>DENSE_PIXELS:
        raise ValueError('ISTE_ROI')
    return x,y,w,h


def _coalesce(spans):
    current=None
    for lo,hi in spans:
        if current is not None and lo<=current[1]:
            current=(current[0],max(current[1],hi))
        else:
            if current is not None: yield current
            current=(lo,hi)
    if current is not None: yield current


def crop(mask,box,budget):
    """Extract a bounded canonical ROI without full-frame decode."""
    x,y,w,h=_window(mask,box); H=mask.height
    def spans():
        for lo,hi in intervals(mask,budget):
            for col in range(max(x,lo//H),min(x+w-1,(hi-1)//H)+1):
                budget.charge(work=1)
                a=max(lo,col*H+y); b=min(hi,col*H+y+h)
                if a<b: yield (col-x)*h+a-col*H-y,(col-x)*h+b-col*H-y
    return encode(h,w,_coalesce(spans()),budget)


def crop_regions(regions,box,budget):
    """Retain exact local support and identity, omit empty intersections."""
    _,_,w,h=box
    if 128*w*h>budget.allocation_bytes:
        raise ValueError("ISTE_ALLOCATION")
    local=[]
    for r in regions:
        m=crop(r.mask,box,budget)
        if area(m,budget):
            local.append(Region(r.id,r.category,m,r.locked))
    return tuple(local)


def lift(local,full,box,budget):
    x,y,w,h=_window(full,box); H=full.height
    if (local.height,local.width)!=(h,w): raise ValueError('ISTE_ROI_SHAPE')
    def spans():
        for lo,hi in intervals(local,budget):
            for col in range(lo//h,(hi-1)//h+1):
                budget.charge(work=1)
                a=max(lo,col*h); b=min(hi,(col+1)*h)
                yield (x+col)*H+y+a-col*h,(x+col)*H+y+b-col*h
    return encode(full.height,full.width,_coalesce(spans()),budget)


def patch(full,box,local,budget):
    """Replace only the explicit ROI, preserving exact outside support."""
    x,y,w,h=_window(full,box)
    all_local=encode(h,w,[(0,w*h)],budget)
    window=lift(all_local,full,box,budget)
    return combine(combine(full,window,'difference',budget),lift(local,full,box,budget),'union',budget)


from .iste_proposal import constrain_proposal


def tiled_morphology(regions,target_id,box,radius,operation,mode,budget,tile=None):
    """Exact rectangular write ROI, immutable source and clipped read-only halo.

    Experimental array estimate only; repeated interval scans are work-budgeted.
    No local candidate is published until every tile and global guard succeeds.
    """
    import cv2
    import numpy as np
    from .iste_advanced import _targets, _replace
    from .iste_spatial import dense, encoded
    old,(target,)=_targets(regions,[target_id],budget)
    if (type(radius) is not int or not 1<=radius<=16
            or (tile is not None and (type(tile) is not int or not 1<=tile<=512))
            or operation not in ('expand','shrink') or mode not in ('protect','transfer')
            or (operation=='shrink' and mode!='protect')):
        raise ValueError('ISTE_MORPHOLOGY')
    x,y,w,h=box; H,W=target.mask.height,target.mask.width
    if (any(type(v) is not int for v in box) or min(x,y)<0 or min(w,h)<=0
            or x+w>W or y+h>H):
        raise ValueError('ISTE_ROI')
    # Choose the largest existing default-sized tile fitting the supplied
    # allocation envelope, including clipped halo. No host-specific geometry,
    # approximation, or change of the deterministic work/character quotas.
    # Explicit tile sizes remain available to parity tests and legacy callers.
    if tile is None:
        tile=next((t for t in (256,128,64,32,16,8,4,2,1)
                   if 128*min(W,min(w,t)+2*radius)*min(H,min(h,t)+2*radius)
                   <=budget.allocation_bytes),None)
        if tile is None:raise ValueError('ISTE_ALLOCATION')
    if ((w+tile-1)//tile)*((h+tile-1)//tile)>4096:
        raise ValueError('ISTE_ROI')
    yy,xx=np.ogrid[-radius:radius+1,-radius:radius+1]
    kernel=(xx*xx+yy*yy<=radius*radius).astype(np.uint8)
    result=target.mask
    op=cv2.dilate if operation=='expand' else cv2.erode
    for ty in range(y,y+h,tile):
        for tx in range(x,x+w,tile):
            tw,th=min(tile,x+w-tx),min(tile,y+h-ty)
            lx,ly=max(0,tx-radius),max(0,ty-radius)
            rx,ry=min(W,tx+tw+radius),min(H,ty+th+radius)
            n=(rx-lx)*(ry-ly)
            if 128*n>budget.allocation_bytes: raise ValueError('ISTE_ALLOCATION')
            budget.charge(work=n*int(kernel.sum()))
            a=dense(crop(target.mask,(lx,ly,rx-lx,ry-ly),budget),budget)
            v=op(a,kernel,borderType=cv2.BORDER_CONSTANT,borderValue=0)
            budget.checkpoint()
            interior=v[ty-ly:ty-ly+th,tx-lx:tx-lx+tw]
            result=patch(result,(tx,ty,tw,th),encoded(interior,budget),budget)
    if operation=='shrink': return _replace(old,target,result,budget)
    return plan(old,Region(target.id,target.category,result),mode,budget)
