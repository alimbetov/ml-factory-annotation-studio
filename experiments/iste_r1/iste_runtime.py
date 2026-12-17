"""Bounded canonical ROI and raw-proposal constraints for the isolated lab."""
import math
from iste_geometry import Mask, Region, intervals, encode, combine, area, plan, _size, DENSE_PIXELS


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


def _point_guard(mask,points,budget,positive_only=False):
    # Column-major linear lookup, complete validation even if prompts exhausted.
    wanted=sorted((int(x)*mask.height+int(y),label) for x,y,label in points if not positive_only or label==1)
    i=0; mismatch=False
    for lo,hi in intervals(mask,budget):
        while i<len(wanted) and wanted[i][0]<lo:
            mismatch |= wanted[i][1]!=0; i+=1
        while i<len(wanted) and wanted[i][0]<hi:
            mismatch |= wanted[i][1]!=1; i+=1
    mismatch |= any(label!=0 for _,label in wanted[i:])
    if mismatch: raise ValueError('ISTE_PROMPT_CONFLICT')


def constrain_proposal(regions,proposal,prompts,expected_image,target_id,category,mode,budget):
    """Accept the existing immutable Proposal interface; no model/role/policy admission."""
    if proposal.image!=expected_image or proposal.category!=category or not proposal.proposal_id or not math.isfinite(proposal.score):
        raise ValueError('ISTE_PROPOSAL_IDENTITY')
    prompts.arrays(expected_image)
    if proposal.model not in ('sam21-tiny-onnx-fp32','sam21-small-onnx-fp32','efficientsam-fp32','grabcut'):
        raise ValueError('ISTE_MODEL')
    if proposal.model=='efficientsam-fp32' and len(prompts.points)>6: raise ValueError('ISTE_MODEL_CAPABILITY')
    if mode not in ('protect','transfer'): raise ValueError('ISTE_OPERATION')
    raw=Mask(expected_image.height,expected_image.width,proposal.counts)
    if not area(raw,budget): raise ValueError('ISTE_EMPTY_PROPOSAL')
    _point_guard(raw,prompts.points,budget)
    old=tuple(regions)
    result=plan(old,Region(target_id,category,raw),mode,budget)
    allowed=raw
    for r in old:
        if (mode=='protect' and r.category!=category) or (mode=='transfer' and r.locked):
            allowed=combine(allowed,r.mask,'difference',budget)
    if not area(allowed,budget): raise ValueError('ISTE_EMPTY_PROPOSAL')
    _point_guard(allowed,prompts.points,budget,positive_only=True)
    target=next((r for r in result if r.id==target_id),None)
    if target is None: raise ValueError('ISTE_EMPTY_PROPOSAL')
    _point_guard(target.mask,prompts.points,budget)
    return result


def tiled_morphology(regions,target_id,box,radius,operation,mode,budget,tile=256):
    """Exact rectangular write ROI, immutable source and clipped read-only halo.

    Experimental array estimate only; repeated interval scans are work-budgeted.
    No local candidate is published until every tile and global guard succeeds.
    """
    import cv2
    import numpy as np
    from iste_advanced import _targets, _replace
    from iste_spatial import dense, encoded
    old,(target,)=_targets(regions,[target_id],budget)
    if (type(radius) is not int or not 1<=radius<=16 or type(tile) is not int or not 1<=tile<=512
            or operation not in ('expand','shrink') or mode not in ('protect','transfer')
            or (operation=='shrink' and mode!='protect')):
        raise ValueError('ISTE_MORPHOLOGY')
    x,y,w,h=box; H,W=target.mask.height,target.mask.width
    if (any(type(v) is not int for v in box) or min(x,y)<0 or min(w,h)<=0
            or x+w>W or y+h>H or ((w+tile-1)//tile)*((h+tile-1)//tile)>4096):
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
