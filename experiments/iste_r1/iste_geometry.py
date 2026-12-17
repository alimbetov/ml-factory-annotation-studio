"""Isolated ISTE R1 candidate: exact COCO run algebra, no persistence or UI."""
from dataclasses import dataclass
from io import StringIO


@dataclass(frozen=True)
class Mask:
    height: int
    width: int
    counts: str


@dataclass
class Budget:
    """Caller-supplied experimental work/encoded-character quotas, not RSS limits."""
    work: int
    chars: int
    checkpoint: object = lambda: None
    allocation_bytes: int = 256 * 1024 * 1024

    def charge(self, work=0, chars=0):
        if work > self.work or chars > self.chars:
            raise ValueError("ISTE_BUDGET")
        self.work -= work
        self.chars -= chars
        self.checkpoint()


def _size(m):
    if (type(m.height) is not int or type(m.width) is not int or
            m.height <= 0 or m.width <= 0 or m.height*m.width > 60_000_000):
        raise ValueError("ISTE_DIMENSIONS")
    return m.height*m.width


def intervals(m, budget):
    n = _size(m)
    s = m.counts
    if not isinstance(s, str) or not s or len(s) > 2*n+16:
        raise ValueError("ISTE_RLE_LENGTH")
    budget.charge(chars=len(s))
    i = pos = run = 0
    prev = [0, 0]
    while i < len(s):
        value = shift = 0
        while True:
            if i >= len(s) or shift > 35:
                raise ValueError("ISTE_RLE_TRUNCATED")
            budget.charge(work=1)
            c = ord(s[i])-48
            i += 1
            if not 0 <= c <= 63:
                raise ValueError("ISTE_RLE_ALPHABET")
            value |= (c & 31) << shift
            shift += 5
            if not c & 32:
                if c & 16:
                    value -= 1 << shift
                break
        if run > 2:
            value += prev[run % 2]
        if value < 0 or (run and value == 0) or pos+value > n:
            raise ValueError("ISTE_RLE_RUN")
        prev[run % 2] = value
        if run % 2:
            yield pos, pos+value
        pos += value
        run += 1
    if pos != n:
        raise ValueError("ISTE_RLE_SUM")


def encode(height, width, spans, budget):
    n = _size(Mask(height, width, ""))
    out = StringIO()
    run = pos = 0
    prev = [0, 0]

    def emit(value):
        nonlocal run
        x = value - (prev[run % 2] if run > 2 else 0)
        prev[run % 2] = value
        run += 1
        while True:
            c = x & 31
            x >>= 5
            more = x != (-1 if c & 16 else 0)
            budget.charge(work=1, chars=1)
            out.write(chr((c | (32 if more else 0))+48))
            if not more:
                break

    for lo, hi in spans:
        if not (type(lo) is type(hi) is int and pos <= lo < hi <= n) or (run and lo == pos):
            raise ValueError("ISTE_INTERVAL_ORDER")
        emit(lo-pos)
        emit(hi-lo)
        pos = hi
    if pos < n:
        emit(n-pos)
    return Mask(height, width, out.getvalue())


# Experimental adaptive dispatch: bounded full-mask dense path, not a 60MP allocation.
DENSE_PIXELS = 2_000_000
DENSE_CHARS = 4096


def _single_runs(m, budget):
    """Fast validated one-character COCO runs; return None for multi-byte codec."""
    import numpy as np
    n = _size(m)
    s = m.counts
    if not isinstance(s, str) or not s or len(s)>2*n+16:
        raise ValueError("ISTE_RLE_LENGTH")
    budget.charge(work=len(s), chars=len(s))
    try:
        raw=np.frombuffer(s.encode('ascii'),dtype=np.uint8)
    except UnicodeEncodeError as exc:
        raise ValueError("ISTE_RLE_ALPHABET") from exc
    if np.any((raw<48)|(raw>111)):
        raise ValueError("ISTE_RLE_ALPHABET")
    if np.any(raw>=80): return None
    v=raw.astype(np.int64)-48
    v[v>=16]-=32
    # COCO delta coding starts at run 3; even chain starts at run 2.
    v[1::2]=np.cumsum(v[1::2],dtype=np.int64)
    v[2::2]=np.cumsum(v[2::2],dtype=np.int64)
    if v[0]<0 or np.any(v[1:]<=0) or int(v.sum())!=n:
        raise ValueError("ISTE_RLE_RUN")
    budget.checkpoint()
    return v


def _allocation_estimate(*masks):
    """Conservative lab array estimate, not a measured process RSS bound."""
    return 128 * _size(masks[0]) + 8 * sum(len(m.counts) for m in masks)


def _eligible_dense(m):
    return _size(m)<=DENSE_PIXELS and isinstance(m.counts,str) and len(m.counts)>=DENSE_CHARS


def _dense_flat(m,budget):
    import numpy as np
    n=_size(m)
    budget.charge(work=n)
    runs=_single_runs(m,budget)
    if runs is not None:
        return np.repeat(np.arange(len(runs),dtype=np.uint8)&1,runs)
    out=np.zeros(n,dtype=np.uint8)
    for lo,hi in intervals(m,budget): out[lo:hi]=1
    return out


def _encode_flat(h,w,a,budget):
    import numpy as np
    budget.charge(work=a.size)
    edges=np.flatnonzero(a[1:]!=a[:-1])+1
    bounds=np.concatenate(([0],edges,[a.size]))
    runs=np.diff(bounds)
    if a[0]: runs=np.concatenate(([0],runs))
    delta=runs.copy()
    delta[3:]=runs[3:]-runs[1:-2]
    if np.all((delta>=-16)&(delta<=15)):
        budget.charge(work=len(delta),chars=len(delta))
        return Mask(h,w,bytes(((delta&31)+48).astype(np.uint8)).decode('ascii'))
    ends=np.cumsum(runs)
    return encode(h,w,((int(ends[i-1]),int(ends[i])) for i in range(1,len(runs),2)),budget)


def area(m, budget):
    if _eligible_dense(m) and _allocation_estimate(m)<=budget.allocation_bytes:
        runs=_single_runs(m,budget)
        if runs is not None: return int(runs[1::2].sum())
    return sum(hi-lo for lo, hi in intervals(m, budget))


def combine(a, b, operation, budget):
    if (a.height, a.width) != (b.height, b.width):
        raise ValueError("ISTE_DIMENSION_MISMATCH")
    predicate = {"union": lambda x,y: x or y,
                 "intersection": lambda x,y: x and y,
                 "difference": lambda x,y: x and not y}.get(operation)
    if predicate is None:
        raise ValueError("ISTE_OPERATION")

    if (_size(a)<=DENSE_PIXELS and (_eligible_dense(a) or _eligible_dense(b))
            and isinstance(a.counts,str) and isinstance(b.counts,str)
            and _allocation_estimate(a,b)<=budget.allocation_bytes):
        x,y=_dense_flat(a,budget),_dense_flat(b,budget)
        budget.charge(work=x.size)
        if operation=="union": x|=y
        elif operation=="intersection": x&=y
        else: x&=(1-y)
        return _encode_flat(a.height,a.width,x,budget)

    def spans():
        p = (e for span in intervals(a,budget) for e in span)
        q = (e for span in intervals(b,budget) for e in span)
        u,v = next(p,None),next(q,None)
        x=y=False
        start=None
        while u is not None or v is not None:
            budget.charge(work=1)
            t = v if u is None else u if v is None else min(u,v)
            before = predicate(x,y)
            if u == t:
                x = not x
                u = next(p,None)
            if v == t:
                y = not y
                v = next(q,None)
            after = predicate(x,y)
            if after and not before:
                start=t
            elif before and not after:
                yield start,t
                start=None
    return encode(a.height,a.width,spans(),budget)


@dataclass(frozen=True)
class Region:
    id: str
    category: str
    mask: Mask
    locked: bool = False


def _check(regions, budget):
    if len(regions)>200 or len({r.id for r in regions})!=len(regions):
        raise ValueError("ISTE_OBJECTS")
    # Global event sweep: one streaming decoder per region; no repeated pair decode.
    import heapq
    shape=None
    heap=[]; streams=[]; categories=[]; counts={}
    for r in regions:
        if not r.id or not r.category: raise ValueError("ISTE_EMPTY_REGION")
        current=(r.mask.height,r.mask.width)
        if shape is not None and current!=shape: raise ValueError("ISTE_DIMENSION_MISMATCH")
        shape=current
        stream=(e for span in intervals(r.mask,budget) for e in span)
        first=next(stream,None)
        if first is None: raise ValueError("ISTE_EMPTY_REGION")
        index=len(streams);streams.append(stream);categories.append(r.category)
        heapq.heappush(heap,(first,index,1))
    while heap:
        pos=heap[0][0]
        # Equal positions are applied together: touching half-open supports do not overlap.
        while heap and heap[0][0]==pos:
            budget.charge(work=1)
            _,i,delta=heapq.heappop(heap)
            category=categories[i]; count=counts.get(category,0)+delta
            if count: counts[category]=count
            else: counts.pop(category,None)
            nxt=next(streams[i],None)
            if nxt is not None: heapq.heappush(heap,(nxt,i,-delta))
        if len(counts)>1: raise ValueError("ISTE_CROSS_CLASS_OVERLAP")


def plan(regions, candidate, mode, budget):
    """Pure proposal. Protect replaces; Transfer adds. Empty donor deletion denied.

    Caller must enforce policy, intent, role, revision and confirmation separately.
    Returns immutable new region tuple, never mutates the input.
    """
    old=tuple(regions)
    _check(old,budget)
    if mode not in ("protect","transfer") or candidate.locked or not candidate.id or not candidate.category:
        raise ValueError("ISTE_TARGET")
    target=next((r for r in old if r.id==candidate.id),None)
    if target and (target.locked or target.category!=candidate.category):
        raise ValueError("ISTE_TARGET")
    visible=candidate.mask
    for r in old:
        if (r.mask.height,r.mask.width)!=(visible.height,visible.width):
            raise ValueError("ISTE_DIMENSION_MISMATCH")
    if not area(visible,budget):
        return old
    for r in old:
        if (mode=="protect" and r.category!=candidate.category) or (mode=="transfer" and r.locked):
            visible=combine(visible,r.mask,"difference",budget)
    if not area(visible,budget):
        return old
    if target and mode=="transfer":
        visible_target=combine(target.mask,visible,"union",budget)
    else:
        visible_target=visible
    output=[]
    for r in old:
        if r is target:
            # Preserve exact original bytes when support is unchanged.
            if (area(combine(r.mask,visible_target,"difference",budget),budget)==0 and
                    area(combine(visible_target,r.mask,"difference",budget),budget)==0):
                output.append(r)
            else:
                output.append(Region(r.id,r.category,visible_target,r.locked))
        elif mode=="transfer" and r.category!=candidate.category and not r.locked:
            if not area(combine(r.mask,visible,"intersection",budget),budget):
                output.append(r)
                continue
            remaining=combine(r.mask,visible,"difference",budget)
            if not area(remaining,budget):
                raise ValueError("ISTE_DONOR_DELETE_REQUIRES_CONTRACT")
            output.append(Region(r.id,r.category,remaining,r.locked))
        else:
            output.append(r)
    if target is None:
        output.append(Region(candidate.id,candidate.category,visible_target))
    result=tuple(output)
    _check(result,budget)
    return result
