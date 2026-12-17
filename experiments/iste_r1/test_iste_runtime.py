import dataclasses
import numpy as np
import pytest
from iste_geometry import Budget, Mask, Region, combine, area, encode, intervals, plan
from iste_spatial import dense, encoded
from iste_runtime import crop, lift, patch, constrain_proposal


def q(): return Budget(40_000_000,40_000_000)


@pytest.mark.parametrize('shape',[(128,128),(1,10000),(10000,1),(127,131)])
def test_adaptive_exact_dense_and_mixed_codec(shape):
    rng=np.random.default_rng(8); a=rng.integers(0,2,shape,dtype=np.uint8); b=1-a
    b.flat[:min(1200,b.size)]=1
    am,bm=encoded(a,q()),encoded(b,q())
    assert max(len(am.counts),len(bm.counts))>=4096
    for op,v in [('union',a|b),('difference',a&~b),('intersection',a&b)]:
        out=combine(am,bm,op,q());assert np.array_equal(dense(out,q()),v)
        assert out==encoded(v,q())
        assert area(out,q())==int(v.sum())


def test_dense_malformed_and_budget():
    a=Mask(100,100,'1'*9999); b=encode(100,100,[(0,1)],q())
    with pytest.raises(ValueError): combine(a,b,'union',q())
    with pytest.raises(ValueError,match='BUDGET'): combine(encoded(np.indices((100,100)).sum(axis=0)%2,q()),b,'union',Budget(1,1))


def test_broad_phase_overlap_not_hidden():
    # Interleaved linear supports: candidate bounds overlap, true intersection matters.
    a=Region('a','A',encode(3,4,[(0,1),(7,8)],q()))
    b=Region('b','B',encode(3,4,[(3,4),(7,8)],q()))
    with pytest.raises(ValueError,match='CROSS_CLASS'): plan((a,b),a,'protect',q())
    bad=Region('bad','A',Mask(3,4,'1'))
    with pytest.raises(ValueError): plan((a,bad),a,'protect',q())


@pytest.mark.parametrize('box',[(0,0,7,6),(2,1,3,4),(2,0,2,6),(0,4,7,2)])
def test_crop_patch_exact(box):
    a=np.random.default_rng(4).integers(0,2,(6,7),dtype=np.uint8); x,y,w,h=box
    m=encoded(a,q()); local=crop(m,box,q())
    assert np.array_equal(dense(local,q()),a[y:y+h,x:x+w])
    v=1-a[y:y+h,x:x+w]; expected=a.copy();expected[y:y+h,x:x+w]=v
    assert np.array_equal(dense(patch(m,box,encoded(v,q()),q()),q()),expected)
    assert patch(m,box,local,q())==m


def test_60mp_roi_preserves_outside():
    h,w=6000,10000;box=(9997,5995,3,5)
    a=encode(h,w,[(0,100),(5998*h,5998*h+20),(h*w-2,h*w)],q())
    local=crop(a,box,q()); assert area(local,q())==2
    result=patch(a,box,encode(5,3,[(0,15)],q()),q())
    assert area(result,q())==135 and area(combine(a,result,'difference',q()),q())==0
    assert area(crop(result,box,q()),q())==15
    with pytest.raises(ValueError,match='ROI'): crop(a,(0,0,w,h),q())


@dataclasses.dataclass(frozen=True)
class Image:
    width:int=8
    height:int=8
    revision:int=1


@dataclasses.dataclass(frozen=True)
class Proposal:
    image:Image
    counts:str
    category:str='B'
    proposal_id:str='proposal'
    model:str='sam21-tiny-onnx-fp32'
    score:float=.8


@dataclasses.dataclass(frozen=True)
class Prompts:
    points:tuple
    def arrays(self,image):
        assert all(0<=x<image.width and 0<=y<image.height and l in (0,1) for x,y,l in self.points)


def test_proposal_constraints_and_stale():
    a=np.zeros((8,8),np.uint8);a[:,:4]=1
    raw=np.zeros_like(a);raw[2:6,2:6]=1
    old=(Region('a','A',encoded(a,q())),); image=Image();p=Proposal(image,encoded(raw,q()).counts)
    prompt=Prompts(((4.2,3.1,1),(7.,7.,0)))
    out=constrain_proposal(old,p,prompt,image,'b','B','protect',q())
    assert np.array_equal(dense(out[-1].mask,q()),raw&~a) and old[0] is out[0]
    with pytest.raises(ValueError,match='PROMPT_CONFLICT'): constrain_proposal(old,p,Prompts(((3.,3.,1),)),image,'b','B','protect',q())
    with pytest.raises(ValueError,match='IDENTITY'): constrain_proposal(old,p,prompt,Image(revision=2),'b','B','protect',q())
    out=constrain_proposal(old,p,Prompts(((3.,3.,1),)),image,'b','B','transfer',q())
    assert np.array_equal(dense(out[-1].mask,q()),raw) and np.array_equal(dense(out[0].mask,q()),a&~raw)
    assert p.counts==encoded(raw,q()).counts and p.score==.8
