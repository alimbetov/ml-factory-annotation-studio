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


def test_editor_shared_open_trace():
    from backend.studio.iste_spatial import shared_trace
    a,b,_,_=fixture();old=(region('a','A',a),region('b','B',b))
    trace=[(4,1),(4,2),(5,2),(5,4),(4,4),(4,5)]
    expected=a.copy();expected[2:4,4]=1
    out=shared_trace(old,'a','b',trace,budget())
    assert np.array_equal(dense(out[0].mask,budget()),expected)
    assert np.array_equal(dense(out[1].mask,budget()),1-expected)
    with pytest.raises(ValueError,match="ORTHOGONAL"):
        shared_trace(old,'a','b',[(4,1),(5,2),(4,5)],budget())
    with pytest.raises(ValueError,match="TARGET"):
        shared_trace((old[0],region('b','B',b,True)),'a','b',trace,budget())


def test_editor_magnetic_edges_local():
    from backend.studio.iste_spatial import magnetic_edges
    a=np.zeros((30,40),np.uint8);a[5:25,3:20]=1
    edges=magnetic_edges(encoded(a,budget()),(23.2,15.5),budget())
    assert edges and all(p[0]==q[0]==20 for p,q in edges)
    assert snap((23.2,15.5),edges,enter=4,exit=6,cap=8)[0]==(20,15.5)
    assert snap((23.2,15.5),edges,enter=3,exit=5,cap=8)[1] is None


@pytest.mark.parametrize("radius",[1,8,25,100])
def test_editor_capsule_exact(radius):
    from backend.studio.iste_spatial import capsule_stroke
    h,w=55,70;points=[(1,2),(64,41),(9,52),(9,52)]
    y,x=np.indices((h,w));expected=np.zeros((h,w),bool)
    for (x0,y0),(x1,y1) in zip(points,points[1:]):
        dx,dy=x1-x0,y1-y0
        t=np.clip(((x-x0)*dx+(y-y0)*dy)/max(1,dx*dx+dy*dy),0,1)
        expected|=(x-x0-t*dx)**2+(y-y0-t*dy)**2<=radius*radius+1e-10
    assert np.array_equal(capsule_stroke(h,w,points,radius,budget()),expected)
    with pytest.raises(ValueError,match="BUDGET"):
        capsule_stroke(h,w,points,radius,Budget(1,1))

def test_editor_general_trace_matches_explicit_grid_barrier():
    from backend.studio.iste_spatial import shared_trace
    a,b,_,_=fixture()
    old=(region('a','A',a),region('b','B',b))
    diagonal=[(4,1),(4,2),(5,3),(5,4),(4,4),(4,5)]
    orthogonal=[(4,1),(4,2),(5,2),(5,3),(5,4),(4,4),(4,5)]
    out=shared_trace(old,'a','b',diagonal,budget(),diagonal=True)
    expected=shared_trace(old,'a','b',orthogonal,budget())
    assert out==expected
    assert np.array_equal(dense(out[0].mask,budget())|dense(out[1].mask,budget()),a|b)
    with pytest.raises(ValueError,match="ORTHOGONAL"):
        shared_trace(old,'a','b',diagonal,budget())

def test_large_sparse_capsule_and_topology_match_local_oracle():
    from backend.studio.iste_spatial import sparse_capsule_stroke,capsule_stroke,topology,dense,encoded
    from backend.studio.iste_runtime import crop
    from backend.studio.iste_geometry import Budget,area
    def q():return Budget(50_000_000,50_000_000)
    h,w=6000,10000;x,y=8000,4000
    local=[(5,7),(30,22),(37,10)]
    trace=[(x+u,y+v) for u,v in local]
    expected=capsule_stroke(40,48,local,3,q())
    out=sparse_capsule_stroke(h,w,trace,3,q())
    assert np.array_equal(dense(crop(out,(x,y,48,40),q()),q()),expected)
    assert area(out,q())==int(expected.sum())
    assert topology(out,q())==topology(encoded(expected,q()),q())
    with pytest.raises(ValueError,match="ISTE_BRUSH_ROI_LIMIT"):
        sparse_capsule_stroke(h,w,[(0,0),(w-1,h-1)],3,q())

@pytest.mark.parametrize("diagonal",[False,True])
def test_large_shared_trace_exact_local_halo(diagonal):
    from backend.studio.iste_geometry import Mask,area
    from backend.studio.iste_runtime import lift,crop
    from backend.studio.iste_spatial import shared_trace
    a,b,_,_=fixture()
    h,w=6000,10000;x,y=8000,4000
    H,W=a.shape
    trace=[(4,1),(4,2),(5,3),(5,4),(4,4),(4,5)] if diagonal else [(4,1),(4,2),(5,2),(5,4),(4,4),(4,5)]
    small=(region("a","A",a),region("b","B",b))
    expected=shared_trace(small,"a","b",trace,budget(),diagonal=diagonal)
    full=Mask(h,w,"")
    old=tuple(Region(r.id,r.category,lift(r.mask,full,(x,y,W,H),budget())) for r in small)
    out=shared_trace(old,"a","b",[(u+x,v+y) for u,v in trace],budget(),diagonal=diagonal)
    for local,result in zip(expected,out):
        assert crop(result.mask,(x,y,W,H),budget())==local.mask
        assert area(result.mask,budget())==area(local.mask,budget())
