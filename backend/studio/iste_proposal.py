"""Existing Proposal constraints over the canonical ISTE kernel (no acceptance writer)."""
import math
from .iste_geometry import Mask, Region, intervals, area, combine, plan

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
