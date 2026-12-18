import numpy as np
import pytest
from iste_geometry import Budget, Region, encode, combine, area, plan
from iste_spatial import dense, encoded
from iste_runtime import crop, tiled_morphology


def q(): return Budget(50_000_000,50_000_000)


@pytest.mark.parametrize('op',['expand','shrink'])
@pytest.mark.parametrize('tile',[3,7])
def test_halo_tile_exact(op,tile):
    a=np.zeros((17,19),np.uint8);a[:10,2:15]=1;a[5:7,6:8]=0
    old=(Region('a','A',encoded(a,q())),)
    x,y,w,h=1,0,16,14;r=2
    p=np.pad(a,r); shifted=[p[r+dy:r+dy+17,r+dx:r+dx+19] for dy in range(-r,r+1) for dx in range(-r,r+1) if dx*dx+dy*dy<=r*r]
    expected=a.copy();v=np.maximum.reduce(shifted) if op=='expand' else np.minimum.reduce(shifted)
    expected[y:y+h,x:x+w]=v[y:y+h,x:x+w]
    out=tiled_morphology(old,'a',(x,y,w,h),r,op,'protect',q(),tile)
    assert np.array_equal(dense(out[0].mask,q()),expected)


def test_60mp_halo_and_lock():
    h,w=6000,10000
    a=encode(h,w,[(100*h+100,100*h+101)],q())
    b=encode(h,w,[(101*h+100,101*h+101)],q())
    old=(Region('a','A',a),Region('b','B',b,True))
    out=tiled_morphology(old,'a',(99,99,3,3),1,'expand','protect',q(),tile=2)
    assert area(out[0].mask,q())==4 and out[1] is old[1]
    assert np.array_equal(dense(crop(out[0].mask,(99,99,3,3),q()),q()),[[0,1,0],[1,1,0],[0,1,0]])
    with pytest.raises(ValueError,match='ALLOCATION'):
        tiled_morphology(old,'a',(99,99,3,3),1,'expand','protect',Budget(100000,100000,allocation_bytes=1),tile=2)


def test_dispatch_small_allocation_falls_back():
    a=np.indices((80,80)).sum(axis=0)%2;b=1-a
    am,bm=encoded(a,q()),encoded(b,q())
    tiny=Budget(50_000_000,50_000_000,allocation_bytes=1)
    assert combine(am,bm,'union',tiny)==encoded(a|b,q())
    assert combine(am,bm,'difference',tiny)==am


def test_overlap_worst_case_and_conflict():
    h,w=200,2
    old=tuple(Region(str(i),str(i%4),encode(h,w,[(i,i+1),(200+i,201+i)],q())) for i in range(200))
    assert plan(old,old[0],'protect',q())==old
    bad=Region('bad','X',old[198].mask)
    with pytest.raises(ValueError,match='CROSS_CLASS'): plan(old[:-1]+(bad,),old[0],'protect',q())


def test_actual_grabcut_proposal():
    pytest.importorskip('pycocotools.mask')
    from PIL import Image
    from io import BytesIO
    import hashlib
    import sys
    from pathlib import Path
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'backend'))
    from studio.opencv_cpu import GrabCutCpu
    from studio.segmentation import ImageIdentity, Prompts, require_consistent_proposal
    from iste_geometry import Mask
    from iste_runtime import constrain_proposal
    import cv2
    cv2.setRNGSeed(42)
    rng=np.random.default_rng(42)
    rgb=rng.integers(8,24,(64,64,3),dtype=np.uint8)
    rgb[18:46,18:46]=rng.integers(190,230,(28,28,3),dtype=np.uint8)
    buffer=BytesIO();Image.fromarray(rgb).save(buffer,format='PNG');png=buffer.getvalue()
    image=ImageIdentity('fixture',hashlib.sha256(png).hexdigest(),1,64,64)
    prompts=Prompts(((32.,32.,1),(5.,5.,0)),(14.,14.,50.,50.))
    engine=GrabCutCpu();engine.set_image(image,png);p=engine.predict(image,'B',prompts)
    require_consistent_proposal(p,prompts)
    raw=dense(Mask(64,64,p.counts),q()).astype(bool)
    foreign=np.zeros_like(raw);foreign[:,0:28]=1
    old=(Region('a','A',encoded(foreign,q())),)
    for mode in ('protect','transfer'):
        out=constrain_proposal(old,p,prompts,image,'b','B',mode,q())
        expected=raw&~foreign if mode=='protect' else raw
        assert np.array_equal(dense(out[-1].mask,q()),expected)
        assert np.array_equal(dense(out[0].mask,q()),foreign if mode=='protect' else foreign&~raw)
    assert p.model=='grabcut' and p.model_sha256==engine.algorithm_sha

@pytest.mark.parametrize("op",["expand","shrink"])
def test_adaptive_halo_exact_across_allocation_envelopes(op):
    # 60MP coordinate domain; only the local ROI is rasterized.
    H,W=6000,10000;x,y=8100,4100
    local=np.zeros((48,64),np.uint8)
    local[5:43,7:56]=1;local[17:24,22:29]=0
    from iste_runtime import lift
    full=encode(H,W,[],q())
    target=lift(encoded(local,q()),full,(x,y,64,48),q())
    old=(Region("a","A",target),)
    box=(x,y,64,48);r=2
    expected=tiled_morphology(old,"a",box,r,op,"protect",q(),tile=64)
    for allocation in (128*20*20,128*36*36,256*1024*1024):
        out=tiled_morphology(old,"a",box,r,op,"protect",
                             Budget(50_000_000,50_000_000,allocation_bytes=allocation))
        assert out==expected
    with pytest.raises(ValueError,match="ISTE_ALLOCATION"):
        tiled_morphology(old,"a",box,r,op,"protect",Budget(50_000_000,50_000_000,allocation_bytes=1))
    assert old==(Region("a","A",target),)
