import cv2 as cv
import numpy as np
import pytest
from scripts.smart_contour_v2 import proposals,smart_prompts,skeleton_graph,PROFILES

@pytest.mark.parametrize('profile',PROFILES)
def test_uniform(profile):
    assert proposals(np.full((128,128,3),120,np.uint8),profile)==[]

@pytest.mark.parametrize('profile',PROFILES)
def test_determinism(profile):
    rgb=np.full((160,160,3),145,np.uint8)
    cv.line(rgb,(20,15),(130,145),(45,45,45),3)
    before=rgb.copy(); a=proposals(rgb,profile); b=proposals(rgb,profile)
    assert np.array_equal(rgb,before)
    assert len(a)==len(b)<=4
    assert all(np.array_equal(x[0],y[0]) and x[1:]==y[1:] for x,y in zip(a,b))
    if profile=='CRACK': assert a

def test_graph_and_prompts():
    m=np.zeros((100,100),bool);m[10:80,49:52]=1;m[40:43,52:80]=1
    s,e,j=skeleton_graph(m)
    assert (s&~m).sum()==0 and e.sum()==3 and j.any()
    b=m.copy();b[10:80,56:60]=1
    p,box=smart_prompts(m,b)
    assert len(p)+2<=6 and len({x[:2] for x in p})==len(p)
    assert sum(l for _,_,l in p)==2
    assert all(m[int(y),int(x)] if l else not b[int(y),int(x)] for x,y,l in p)
    assert box==(46,7,83,83)

def test_invalid():
    with pytest.raises(ValueError): proposals(np.zeros((16,16),np.uint8))
    with pytest.raises(ValueError): proposals(np.zeros((32,32,3),np.uint8),'BAD')
    with pytest.raises(ValueError): smart_prompts(np.zeros((10,10),bool),np.zeros((10,10),bool))


@pytest.mark.parametrize("shape", [(1, 1), (7, 9), (100, 100)])
def test_skeleton_graph_exact_integer_degree(shape):
    rng = np.random.default_rng(42)
    mask = rng.random(shape) > .45
    skeleton, endpoints, junctions = skeleton_graph(mask)
    assert not np.any(skeleton & ~mask)
    expected_end = np.zeros_like(skeleton)
    expected_junction = np.zeros_like(skeleton)
    h, w = shape
    for y, x in zip(*np.where(skeleton)):
        count = int(skeleton[max(0,y-1):min(h,y+2),
                             max(0,x-1):min(w,x+2)].sum()) - 1
        expected_end[y,x] = count == 1
        expected_junction[y,x] = count >= 3
    np.testing.assert_array_equal(endpoints, expected_end)
    np.testing.assert_array_equal(junctions, expected_junction)
