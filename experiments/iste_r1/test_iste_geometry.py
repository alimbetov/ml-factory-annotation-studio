import random
from itertools import product
import pytest
from iste_geometry import Mask, Budget, Region, encode, intervals, combine, area, plan


def budget():
    return Budget(100_000,100_000)


def m(bits,n=9,h=3):
    spans=[]
    for i in range(n):
        if bits & (1<<i):
            if spans and spans[-1][1]==i: spans[-1]=(spans[-1][0],i+1)
            else: spans.append((i,i+1))
    return encode(h,n//h,spans,budget())


def bits(mask):
    return sum(((1<<(hi-lo))-1)<<lo for lo,hi in intervals(mask,budget()))


def test_exhaustive_3x3():
    masks=[m(i) for i in range(512)]
    for i,j in product(range(512),repeat=2):
        for op,expected in (("union",i|j),("intersection",i&j),("difference",i&~j)):
            assert bits(combine(masks[i],masks[j],op,budget()))==expected


def test_codec_known_and_random():
    assert m(0).counts=="9"
    assert m(511).counts=="09"
    rng=random.Random(42)
    for n,h in ((1,1),(17,1),(17,17),(400,20)):
        for _ in range(100):
            a=rng.getrandbits(n)
            assert bits(m(a,n,h))==a


@pytest.mark.parametrize('s',['','P','!','00','2','1P'])
def test_invalid(s):
    with pytest.raises(ValueError): area(Mask(1,1,s),budget())


def test_protect_transfer_multi_donor_and_locked():
    a=Region('a','A',m(0b1111));a2=Region('a2','A',m(0b11110));b=Region('b','B',m(0b100000));p=Region('p','C',m(0b1000000),True)
    old=(a,a2,b,p);candidate=Region('b','B',m(0b1001100))
    protect=plan(old,candidate,'protect',budget())
    assert protect==old  # full clip; replacement not deleted
    transfer=plan(old,candidate,'transfer',budget())
    assert [bits(r.mask) for r in transfer]==[0b11,0b10010,0b101100,0b1000000]
    assert transfer[-1] is p and old[0] is a


def test_noop_preserves_bytes_and_deletion_denied():
    a=Region('a','A',m(3)); b=Region('b','B',m(4))
    assert plan((a,b),b,'protect',budget())[1] is b
    with pytest.raises(ValueError,match='DONOR_DELETE'):
        plan((a,b),Region('b','B',m(3)),'transfer',budget())
    with pytest.raises(ValueError,match='CROSS_CLASS'):
        plan((a,Region('b','B',m(1))),b,'protect',budget())


def test_budget_cancel_and_dimensions():
    with pytest.raises(ValueError,match='BUDGET'):
        combine(m(1),m(2),'union',Budget(0,100))
    def cancel(): raise RuntimeError('cancel')
    with pytest.raises(RuntimeError,match='cancel'):
        plan((),Region('a','A',m(1)),'protect',Budget(100,100,cancel))
    with pytest.raises(ValueError,match='DIMENSION'):
        combine(m(1),m(1,4,2),'union',budget())

@pytest.mark.parametrize('mode,expected', [('protect',[7,24,64]),('transfer',[3,28,64])])
def test_behavior_existing_target(mode,expected):
    old=(Region('a','A',m(7)),Region('b','B',m(24)),Region('c','C',m(64),True))
    result=plan(old,Region('b','B',m(28|64)),mode,budget())
    assert [bits(r.mask) for r in result]==expected
    assert result[-1] is old[-1]


def test_nested_and_same_class_behavior():
    outer=Region('a','A',m(511));inner=Region('b','B',m(16))
    assert plan((outer,),inner,'protect',budget())==(outer,)
    changed=plan((outer,),inner,'transfer',budget())
    assert [bits(r.mask) for r in changed]==[495,16]
    same=Region('c','A',m(16))
    assert plan((outer,),same,'protect',budget())==(outer,same)


def test_empty_cannot_bypass_target_or_dimensions():
    old=(Region('a','A',m(7),True),)
    with pytest.raises(ValueError,match='TARGET'):
        plan(old,Region('a','A',m(0)),'protect',budget())
    with pytest.raises(ValueError,match='DIMENSION'):
        plan(old,Region('b','B',m(0,4,2)),'protect',budget())
