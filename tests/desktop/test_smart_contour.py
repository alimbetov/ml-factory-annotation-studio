import cv2 as cv
import numpy as np
import pytest
from scripts.smart_contour import proposals, smart_prompts, PROFILES

@pytest.mark.parametrize('profile',PROFILES)
def test_uniform(profile):
    im=np.full((128,128,3),120,np.uint8)
    assert proposals(im,profile)==[]

@pytest.mark.parametrize('profile',PROFILES)
def test_immutable_deterministic(profile):
    im=np.full((256,256,3),145,np.uint8)
    cv.line(im,(30,15),(200,240),(45,45,45),3)
    before=im.copy(); a=proposals(im,profile); b=proposals(im,profile)
    assert np.array_equal(before,im)
    assert len(a)==len(b)<=4
    assert all(np.array_equal(x[0],y[0]) and x[1:]==y[1:] for x,y in zip(a,b))
    if profile in ('CRACK','UNIVERSAL'): assert a

def test_prompts_branch_and_adjacent_block():
    m=np.zeros((100,100),bool); m[10:80,49:52]=1;m[40:43,52:80]=1
    b=m.copy(); b[10:80,56:60]=1
    p,box=smart_prompts(m,b)
    assert len(p)+2<=6 and sum(x[2]==1 for x in p)==2
    assert len({x[:2] for x in p})==len(p)
    assert all(m[int(y),int(x)] if label else not b[int(y),int(x)] for x,y,label in p)
    assert box==(46,7,83,83)
    fg=[(x,y) for x,y,l in p if l]; assert np.linalg.norm(np.subtract(*fg))>20

def test_invalid():
    with pytest.raises(ValueError): proposals(np.zeros((10,10),np.uint8))
    with pytest.raises(ValueError): proposals(np.zeros((32,32,3),np.uint8),'BAD')
    with pytest.raises(ValueError): smart_prompts(np.zeros((10,10),bool),np.zeros((10,10),bool))
