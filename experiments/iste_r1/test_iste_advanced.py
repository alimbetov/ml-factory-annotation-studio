import numpy as np
import pytest
from iste_geometry import Budget, Region, plan, encode, combine, area
from iste_spatial import dense, encoded, shared, brush
from iste_advanced import erase, merge, split, morphology, complement, gap_proposal, seed_partition, closed_fill


def q(): return Budget(20_000_000,20_000_000)
def reg(i,c,a,locked=False): return Region(i,c,encoded(np.asarray(a,dtype=np.uint8),q()),locked)
def raster(r): return dense(r.mask,q()).astype(bool)


def test_multiclass_transfer_random():
    rng=np.random.default_rng(7)
    for _ in range(120):
        labels=rng.integers(0,4,(5,7)); old=tuple(reg(str(c),str(c),labels==c,c==3) for c in (1,2,3) if (labels==c).any())
        cand=rng.random(labels.shape)<.3;allowed=cand&(labels!=3)
        if any(not ((labels==c)&~allowed).any() for c in (1,2) if (labels==c).any()):
            with pytest.raises(ValueError,match='DONOR_DELETE'): plan(old,reg('new','4',cand),'transfer',q())
            continue
        out=plan(old,reg('new','4',cand),'transfer',q()); expected={r.id: raster(r)&~allowed if not r.locked else raster(r) for r in old}
        if allowed.any(): expected['new']=allowed
        assert set(expected)=={r.id for r in out}
        assert all(np.array_equal(raster(r),expected[r.id]) for r in out)


def test_brush_transfer_and_erase():
    a=np.zeros((9,15),bool);a[:,5:9]=1
    b=np.zeros_like(a);b[:,11:13]=1
    p=np.zeros_like(a);p[:,9:11]=1
    old=(reg('a','A',a),reg('b','B',b),reg('p','C',p,True))
    out=brush(old,old[1],[(3,4),(12,4)],1,'transfer',q())
    y,x=np.indices(a.shape); stroke=((y-4)**2+(x-np.clip(x,3,12))**2<=1)&~p
    assert np.array_equal(raster(out[0]),a&~stroke) and np.array_equal(raster(out[1]),b|stroke) and out[2] is old[2]
    erased=erase(out,'b',encoded(stroke,q()),q()); assert np.array_equal(raster(erased[1]),b&~stroke)
    assert erased[0] is out[0] and erased[2] is old[2]
    with pytest.raises(ValueError,match='TARGET'): erase(out,'p',encoded(stroke,q()),q())
    with pytest.raises(ValueError,match='EMPTY'): erase(out,'b',out[1].mask,q())


def test_merge_split_oracle():
    a=np.zeros((6,7),bool);a[1:5,1:4]=1;b=np.zeros_like(a);b[2:5,3:6]=1
    old=(reg('a','A',a),reg('b','A',b));out=merge(old,['a','b'],'b',q())
    assert len(out)==1 and out[0].id=='b' and np.array_equal(raster(out[0]),a|b)
    sel=np.zeros_like(a);sel[:,4:]=1
    out2=split(out,'b',encoded(sel,q()),'c','B',q())
    assert np.array_equal(raster(out2[0]),(a|b)&~sel) and np.array_equal(raster(out2[1]),(a|b)&sel)
    with pytest.raises(ValueError,match='MERGE'): merge(out2,['b','c'],'b',q())
    with pytest.raises(ValueError,match='SPLIT_EMPTY'): split(out,'b',out[0].mask,'c','B',q())


def test_morphology_roi_and_protect():
    a=np.zeros((9,9),bool);a[2:7,2:7]=1;b=np.zeros_like(a);b[:,7:]=1;r=np.ones_like(a)
    old=(reg('a','A',a),reg('b','B',b,True))
    out=morphology(old,'a',encoded(r,q()),1,'expand','protect',q())
    y,x=np.indices(a.shape);expected=((y-np.clip(y,2,6))**2+(x-np.clip(x,2,6))**2<=1)&~b
    assert np.array_equal(raster(out[0]),expected) and out[1] is old[1]
    r[:,:4]=0;out=morphology(old,'a',encoded(r,q()),1,'shrink','protect',q());inner=np.zeros_like(a);inner[3:6,3:6]=1
    assert np.array_equal(raster(out[0]),np.where(r,inner,a))


def test_complement_exact_and_third():
    a=np.zeros((8,8),bool);a[:,:4]=1;b=~a;r=np.zeros_like(a);r[2:6,2:6]=1;v=a.copy();v[3:5,4]=1
    old=(reg('a','A',a),reg('b','B',b));out=complement(old,'a','b',encoded(r,q()),encoded(v,q()),q())
    assert np.array_equal(raster(out[0]),v) and np.array_equal(raster(out[1]),~v)
    with pytest.raises(ValueError,match='THIRD'): complement(old+(reg('c','A',a),),'a','b',encoded(r,q()),encoded(v,q()),q())


def test_gap_distances_and_unresolved():
    a=np.zeros((9,9),bool);a[1:8,1:3]=1;b=np.zeros_like(a);b[1:8,6:8]=1;g=np.zeros_like(a);g[2:7,3:6]=1
    old=(reg('a','A',a),reg('b','B',b));parts=gap_proposal(old,'a','b',encoded(g,q()),q())
    for i,m in enumerate(parts):
        expected=np.zeros_like(a);expected[2:7,[3,5,4][i]]=1
        assert np.array_equal(dense(m,q()),expected)
    g[0,4]=1
    with pytest.raises(ValueError,match='GAP_OPEN'): gap_proposal(old,'a','b',encoded(g,q()),q())


def test_watershed_unresolved_conservation():
    a=np.zeros((12,12),np.uint8);a[2:10,2:10]=1
    rgb=np.zeros((12,12,3),np.uint8);rgb[:,6:]=255
    parts,u=seed_partition(rgb,encoded(a,q()),[(3,5,'A'),(8,5,'B')],q())
    aa,bb=(dense(parts[c],q()) for c in ('A','B')); uu=dense(u,q())
    assert aa[5,3] and bb[5,8] and np.array_equal(aa+bb+uu,a)
    with pytest.raises(ValueError,match='SEEDS'): seed_partition(rgb,encoded(a,q()),[(3,5,'A'),(3,5,'B')],q())


def test_closed_fill_and_open_denial():
    a=np.zeros((9,9),bool);a[1:4,1:4]=1;a[5:8,5:8]=1
    out=closed_fill(encoded(a,q()),(2,2),q());assert area(out,q())==9
    a[0,2]=1
    with pytest.raises(ValueError,match='FILL_OPEN'): closed_fill(encoded(a,q()),(2,2),q())


def test_shared_disconnected_ambiguity():
    a=np.zeros((8,8),bool);a[:,:4]=1;b=~a;r=np.zeros_like(a);r[1:7,2:6]=1
    chain=[(4,1),(4,2),(5,2),(5,3),(5,4),(3,4)]
    old=(reg('a','A',a),reg('b','B',b))
    with pytest.raises(ValueError): shared(old,'a','b',encoded(r,q()),chain,q())


def test_200_objects_and_dense_mask():
    h,w=20,20;old=tuple(Region(str(i),str(i%4),encode(h,w,[(i*2,i*2+1)],q())) for i in range(200))
    assert plan(old,old[0],'protect',q())==old
    with pytest.raises(ValueError,match='OBJECTS'): plan(old,Region('extra','new',encode(h,w,[(1,2)],q())),'protect',q())
    a=np.indices((256,256)).sum(axis=0)%2;b=1-a
    am,bm=encoded(a,q()),encoded(b,q());assert area(combine(am,bm,'union',q()),q())==a.size
    assert area(combine(am,bm,'intersection',q()),q())==0


def test_shared_winding_exact():
    a=np.zeros((8,10),bool);a[:,:5]=1;b=~a;r=np.zeros_like(a);r[1:7,2:8]=1
    chain=[(5,1),(5,2),(6,2),(6,3),(6,4),(5,4),(4,4),(4,5),(4,6),(5,6),(5,7)]
    old=(reg('a','A',a),reg('b','B',b));out=shared(old,'a','b',encoded(r,q()),chain,q())
    expected=a.copy();expected[2:4,5]=1;expected[4:6,4]=0
    assert np.array_equal(raster(out[0]),expected) and np.array_equal(raster(out[1]),~expected)


def test_shared_disconnected_corridor_denied():
    a=np.zeros((8,10),bool);a[:,:5]=1;b=~a;r=np.zeros_like(a);r[1:7,2:8]=1;r[4,0]=1
    old=(reg('a','A',a),reg('b','B',b));chain=[(5,y) for y in range(1,8)]
    with pytest.raises(ValueError,match='DISCONNECTED'): shared(old,'a','b',encoded(r,q()),chain,q())


@pytest.mark.parametrize('a',[np.array([[2]],np.uint8),np.array([[1.0]]),np.array([1],np.uint8)])
def test_reject_nonbinary_spatial_encoding(a):
    with pytest.raises(ValueError,match='BINARY_MASK'): encoded(a,q())
