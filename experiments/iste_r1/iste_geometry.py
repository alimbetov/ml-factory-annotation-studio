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


def area(m, budget):
    return sum(hi-lo for lo, hi in intervals(m, budget))


def combine(a, b, operation, budget):
    if (a.height, a.width) != (b.height, b.width):
        raise ValueError("ISTE_DIMENSION_MISMATCH")
    predicate = {"union": lambda x,y: x or y,
                 "intersection": lambda x,y: x and y,
                 "difference": lambda x,y: x and not y}.get(operation)
    if predicate is None:
        raise ValueError("ISTE_OPERATION")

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
    for i,r in enumerate(regions):
        if not r.id or not r.category or not area(r.mask,budget):
            raise ValueError("ISTE_EMPTY_REGION")
        for q in regions[:i]:
            if (r.mask.height,r.mask.width)!=(q.mask.height,q.mask.width):
                raise ValueError("ISTE_DIMENSION_MISMATCH")
            if r.category!=q.category and area(combine(r.mask,q.mask,"intersection",budget),budget):
                raise ValueError("ISTE_CROSS_CLASS_OVERLAP")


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
