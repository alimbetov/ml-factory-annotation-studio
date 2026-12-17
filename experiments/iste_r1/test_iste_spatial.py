import numpy as np
import pytest
from iste_geometry import Budget, Region, Mask, combine, intervals, encode, plan
from iste_spatial import dense, encoded, shared, snap, brush, topology


def budget(): return Budget(10_000_000,10_000_000)
def region(i,c,a,locked=False): return Region(i,c,encoded(np.asarray(a,dtype=np.uint8),budget()),locked)
def fixture():
    a=np.zeros((6,8),np.uint8);a[:,:4]=1
    b=1-a;r=np.zeros_like(a);r[1:5,2:6]=1
    chain=[(4,1),(4,2),(5,2),(5,3),(5,4),(4,4),(4,5)]
    return a,b,r,chain


def test_shared_anchored_exact():
    a,b,r,chain=fixture();old=(region('a','A',a),region('b','B',b))
    out=shared(old,'a','b',encoded(r,budget()),chain,budget())
    expected=a.copy();expected[2:4,4]=1
    assert np.array_equal(dense(out[0].mask,budget()),expected)
    assert np.array_equal(dense(out[1].mask,budget()),1-expected)
    assert np.array_equal(dense(old[0].mask,budget()),a)


@pytest.mark.parametrize('case,reason',[('locked','TARGET'),('third','THIRD'),('endpoint','ENDPOINT'),('jump','CHAIN'),('outside','CORRIDOR')])
def test_shared_denials(case,reason):
    a,b,r,chain=fixture();old=(region('a','A',a,case=='locked'),region('b','B',b))
    if case=='third': old+= (region('c','A',a),)
    if case=='endpoint': chain=chain[1:]
    if case=='jump': chain=chain[:1]+chain[2:]
    if case=='outside':
        a[2,2]=0;b[2,2]=0;old=(region('a','A',a),region('b','B',b))
    with pytest.raises(ValueError,match=reason): shared(old,'a','b',encoded(r,budget()),chain,budget())


def test_snap_threshold_hysteresis_and_tie():
    a=((10,0),(10,1));b=((20,0),(20,1))
    assert snap((5,0.5),[a])==((10,0.5),a)
    assert snap((3,0.5),[a])==((3,0.5),None)
    assert snap((3,0.5),[a],previous=a)==((10,0.5),a)
    assert snap((1,0.5),[a],previous=a)==((1,0.5),None)
    assert snap((15,0.5),[a,b])==((15,0.5),None)


def test_continuous_brush_and_protect():
    a=np.zeros((9,15),np.uint8);a[:,7:9]=1
    target=region('b','B',np.zeros_like(a));old=(region('a','A',a,True),)
    out=brush(old,target,[(2,4),(12,4)],1,'protect',budget())
    y,x=np.indices(a.shape);expected=((y-4)**2+(x-np.clip(x,2,12))**2<=1)&~a.astype(bool)
    assert np.array_equal(dense(out[-1].mask,budget()),expected)
    assert out[0] is old[0]


def test_brush_diagonal_and_single_stamp():
    shape=(9,9);t=region('b','B',np.zeros(shape,np.uint8));y,x=np.indices(shape)
    for points in [[(4,4)],[(1,1),(7,6)]]:
        out=brush((),t,points,2,'protect',budget())
        (x0,y0)=points[0];(x1,y1)=points[-1];dx=x1-x0;dy=y1-y0
        alpha=np.clip(((x-x0)*dx+(y-y0)*dy)/max(1,dx*dx+dy*dy),0,1)
        expected=(x-x0-alpha*dx)**2+(y-y0-alpha*dy)**2<=4+1e-12
        assert np.array_equal(dense(out[0].mask,budget()),expected)


def test_nested_topology_and_column_wrap():
    a=np.ones((7,7),np.uint8);b=np.zeros_like(a);b[2:5,2:5]=1
    out=plan((region('a','A',a),),region('b','B',b),'transfer',budget())
    assert topology(out[0].mask,budget())==(40,1,1)
    assert topology(out[1].mask,budget())==(9,1,0)
    a=np.zeros((4,2),np.uint8);a[3,0]=1;a[0,1]=1
    assert topology(encoded(a,budget()),budget())==(2,2,0)


def test_spatial_limit_and_cancellation():
    with pytest.raises(ValueError,match='SPATIAL_LIMIT'): dense(Mask(2000,2000,'x'),budget())
    a,b,r,chain=fixture();old=(region('a','A',a),region('b','B',b))
    with pytest.raises(ValueError,match='BUDGET'): shared(old,'a','b',encoded(r,budget()),chain,Budget(1,1))


def test_native_coco_interop():
    cm=pytest.importorskip('pycocotools.mask')
    rng=np.random.default_rng(123)
    for h,w in [(1,1),(1,41),(41,1),(7,13),(128,96)]:
        for _ in range(20):
            a,b=(rng.integers(0,2,(h,w),dtype=np.uint8) for _ in range(2))
            native=[cm.encode(np.asfortranarray(v)) for v in (a,b)]
            masks=[Mask(h,w,r['counts'].decode('ascii')) for r in native]
            for v,m in zip((a,b),masks):
                assert np.array_equal(dense(m,budget()),v)
                assert encoded(v,budget()).counts==m.counts
            for op,expected in [('union',a|b),('intersection',a&b),('difference',a&~b)]:
                m=combine(*masks,op,budget())
                assert np.array_equal(cm.decode({'size':[h,w],'counts':m.counts.encode('ascii')}),expected)
