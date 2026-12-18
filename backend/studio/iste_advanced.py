"""Pure bounded territory proposals; no policy, AI inference or durable writer."""
from collections import deque
import cv2
import numpy as np
from .iste_geometry import Region, combine, area, plan, _check
from .iste_spatial import dense, encoded


def _targets(regions, ids, budget):
    old=tuple(regions); _check(old,budget)
    by_id={r.id:r for r in old}
    if not ids or len(set(ids))!=len(ids) or any(i not in by_id or by_id[i].locked for i in ids):
        raise ValueError('ISTE_TARGET')
    return old,[by_id[i] for i in ids]


def _replace(old, target, mask, budget):
    if not area(mask,budget): raise ValueError('ISTE_EMPTY_TARGET')
    if not area(combine(target.mask,mask,'difference',budget),budget) and not area(combine(mask,target.mask,'difference',budget),budget):
        return old
    out=tuple(Region(r.id,r.category,mask,r.locked) if r is target else r for r in old)
    _check(out,budget)
    return out


def _local(mask, shape, budget):
    if (mask.height,mask.width)!=shape: raise ValueError('ISTE_DIMENSION_MISMATCH')
    return dense(mask,budget).astype(bool)


def erase(regions, target_id, stroke, budget):
    """Selected object only; released pixels have no implied BG authority."""
    old,(target,)=_targets(regions,[target_id],budget)
    return _replace(old,target,combine(target.mask,stroke,'difference',budget),budget)


def merge(regions, ids, survivor, budget):
    old,targets=_targets(regions,ids,budget)
    if len(targets)<2 or survivor not in ids or len({r.category for r in targets})!=1:
        raise ValueError('ISTE_MERGE')
    mask=next(r.mask for r in targets if r.id==survivor)
    for r in targets:
        if r.id!=survivor: mask=combine(mask,r.mask,'union',budget)
    out=tuple(Region(r.id,r.category,mask) if r.id==survivor else r for r in old if r.id not in ids or r.id==survivor)
    _check(out,budget)
    return out


def split(regions, target_id, selector, new_id, category, budget):
    old,(target,)=_targets(regions,[target_id],budget)
    if not new_id or not category or any(r.id==new_id for r in old): raise ValueError('ISTE_SPLIT_ID')
    part=combine(target.mask,selector,'intersection',budget)
    rest=combine(target.mask,part,'difference',budget)
    if not area(part,budget) or not area(rest,budget): raise ValueError('ISTE_SPLIT_EMPTY')
    out=tuple(Region(r.id,r.category,rest) if r is target else r for r in old)+(Region(new_id,category,part),)
    _check(out,budget)
    return out


def morphology(regions,target_id,roi,radius,operation,mode,budget):
    old,(target,)=_targets(regions,[target_id],budget)
    if type(radius) is not int or not 1<=radius<=16 or operation not in ('expand','shrink') or mode not in ('protect','transfer'):
        raise ValueError('ISTE_MORPHOLOGY')
    if operation=='shrink' and mode!='protect': raise ValueError('ISTE_MORPHOLOGY')
    a=dense(target.mask,budget); r=_local(roi,a.shape,budget)
    if not r.any(): return old
    y,x=np.ogrid[-radius:radius+1,-radius:radius+1]
    k=(x*x+y*y<=radius*radius).astype(np.uint8)
    budget.charge(work=a.size*int(k.sum()))
    op=cv2.dilate if operation=='expand' else cv2.erode
    v=op(a,k,borderType=cv2.BORDER_CONSTANT,borderValue=0)
    budget.charge(work=a.size)
    mask=encoded(np.where(r,v,a),budget)
    if operation=='shrink': return _replace(old,target,mask,budget)
    return plan(old,Region(target.id,target.category,mask),mode,budget)


def complement(regions,a_id,b_id,corridor,candidate,budget):
    """AI or manual mask proposal only; not shared-arc/topology acceptance."""
    old,(a,b)=_targets(regions,[a_id,b_id],budget)
    if a.category==b.category: raise ValueError('ISTE_PAIR')
    aa=dense(a.mask,budget).astype(bool); bb=_local(b.mask,aa.shape,budget)
    rr=_local(corridor,aa.shape,budget); vv=_local(candidate,aa.shape,budget)
    if not rr.any() or np.any(rr & ~(aa|bb)): raise ValueError('ISTE_CORRIDOR')
    if any(r.id not in (a_id,b_id) and np.any(rr & _local(r.mask,aa.shape,budget)) for r in old):
        raise ValueError('ISTE_SHARED_THIRD')
    x=(aa & ~rr)|(vv & rr); y=(bb & ~rr)|(rr & ~vv)
    if not x.any() or not y.any(): raise ValueError('ISTE_EMPTY_TARGET')
    out=tuple(Region(r.id,r.category,encoded(x if r is a else y,budget))
              if (r is a and not np.array_equal(x,aa)) or (r is b and not np.array_equal(y,bb)) else r for r in old)
    _check(out,budget)
    return out


def _neighbors(y,x,h,w):
    return ((v,u) for v,u in ((y-1,x),(y+1,x),(y,x-1),(y,x+1)) if 0<=v<h and 0<=u<w)


def gap_proposal(regions,a_id,b_id,gap,budget):
    """Explicit unowned connected gap <=4096 px. Return proposals and unresolved; no commit."""
    old,(a,b)=_targets(regions,[a_id,b_id],budget)
    if a.category==b.category: raise ValueError('ISTE_PAIR')
    aa=dense(a.mask,budget).astype(bool); bb=_local(b.mask,aa.shape,budget)
    g=_local(gap,aa.shape,budget); h,w=g.shape
    if not 0<int(g.sum())<=4096: raise ValueError('ISTE_GAP_LIMIT')
    if g[0].any() or g[-1].any() or g[:,0].any() or g[:,-1].any(): raise ValueError('ISTE_GAP_OPEN')
    if cv2.connectedComponents(g.astype(np.uint8),connectivity=4)[0]!=2: raise ValueError('ISTE_GAP_COMPONENT')
    for r in old:
        m=_local(r.mask,g.shape,budget)
        if np.any(g&m): raise ValueError('ISTE_GAP_OCCUPIED')
        if r.id not in (a_id,b_id) and np.any(cv2.dilate(g.astype(np.uint8),np.array([[0,1,0],[1,1,1],[0,1,0]],np.uint8)) & m):
            raise ValueError('ISTE_GAP_THIRD')
    coords=[tuple(p) for p in np.argwhere(g).tolist()]
    def distances(mask):
        d={p:1 for p in coords if any(mask[q] for q in _neighbors(*p,h,w))}
        if not d: raise ValueError('ISTE_GAP_ANCHOR')
        q=deque(d)
        while q:
            p=q.popleft();budget.charge(work=1)
            for v in _neighbors(*p,h,w):
                if g[v] and v not in d: d[v]=d[p]+1;q.append(v)
        return d
    da,db=distances(aa),distances(bb)
    # Conservative thickness proxy: twice max 4-neighbor distance to exterior.
    thickness=cv2.distanceTransform(g.astype(np.uint8),cv2.DIST_L1,3)
    if 2*float(thickness.max())>4: raise ValueError('ISTE_GAP_WIDTH')
    parts=[np.zeros(g.shape,np.uint8) for _ in range(3)]
    for p in coords: parts[0 if da[p]<db[p] else 1 if db[p]<da[p] else 2][p]=1
    return tuple(encoded(v,budget) for v in parts)


def seed_partition(rgb,support,seeds,budget):
    """Watershed proposal with explicit unresolved ridges, never auto-assign."""
    a=dense(support,budget).astype(bool);h,w=a.shape
    if rgb.shape!=(h,w,3) or rgb.dtype!=np.uint8 or min(h,w)<3 or not 2<=len(seeds)<=8:
        raise ValueError('ISTE_SEEDS')
    if len({(x,y) for x,y,c in seeds})!=len(seeds) or len({c for x,y,c in seeds})<2: raise ValueError('ISTE_SEEDS')
    budget.charge(work=h*w*(len(seeds)+2))
    n,components=cv2.connectedComponents(a.astype(np.uint8),connectivity=8)
    markers=np.zeros(a.shape,np.int32);markers[~a]=1;seen=set()
    for i,(x,y,c) in enumerate(seeds,2):
        if type(x) is not int or type(y) is not int or not c or not (0<x<w-1 and 0<y<h-1) or not a[y,x]: raise ValueError('ISTE_SEEDS')
        markers[y,x]=i;seen.add(int(components[y,x]))
    if seen!=set(range(1,n)): raise ValueError('ISTE_SEED_COMPONENT')
    cv2.watershed(np.ascontiguousarray(rgb),markers);budget.charge(work=h*w)
    labels={};covered=np.zeros(a.shape,bool)
    for i,(x,y,c) in enumerate(seeds,2):
        p=(markers==i)&a
        if not p[y,x] or np.any(p & (components!=components[y,x])): raise ValueError('ISTE_SEED_OWNERSHIP')
        if c not in labels: labels[c]=np.zeros(a.shape,bool)
        labels[c]|=p;covered|=p
    return {c:encoded(v,budget) for c,v in labels.items()},encoded(a&~covered,budget)


def closed_fill(allowed,seed,budget):
    """Explicit allowed support with a closed boundary; no class/coverage inference."""
    a=dense(allowed,budget);h,w=a.shape;x,y=seed
    if type(x) is not int or type(y) is not int or not (0<=x<w and 0<=y<h) or not a[y,x]: raise ValueError('ISTE_FILL_SEED')
    budget.charge(work=h*w)
    _,labels=cv2.connectedComponents(a,connectivity=4)
    part=labels==labels[y,x]
    if part[0].any() or part[-1].any() or part[:,0].any() or part[:,-1].any(): raise ValueError('ISTE_FILL_OPEN')
    return encoded(part,budget)
