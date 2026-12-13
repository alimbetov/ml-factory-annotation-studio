import numpy as np
import pytest
from backend.studio.segmentation import ImageIdentity,Prompts
from backend.studio.efficient_cpu import prompt_tensors,select_mask

def test_prompt_slots_and_scale():
    i=ImageIdentity("a","a"*64,1,200,100)
    c,l=prompt_tensors(i,Prompts(((100,25,1),(0,0,0)),(0,0,200,100)))
    assert c.shape==(1,1,6,2) and l.shape==(1,1,6,1)
    assert c[0,0,0].tolist()==[512,256]
    assert l.flatten().tolist()==[1,0,2,3,-1,-1]
    with pytest.raises(ValueError):
        prompt_tensors(i,Prompts(((1,1,1),)*5,(0,0,200,100)))

def test_candidate_selection_and_canonical_size():
    i=ImageIdentity("a","a"*64,0,20,10)
    logits=np.ones((1,1,2,10,20),np.float32)
    logits[0,0,1,0,0]=-1
    mask,score=select_mask(i,Prompts(((10,5,1),(0,0,0))),logits,np.array([[[.9,.8]]]))
    assert mask.shape==(10,20) and mask[5,10] and not mask[0,0] and score==.8

def test_topology_and_watershed_partition():
    pytest.importorskip("cv2")
    from backend.studio.mask_topology import topology,watershed_proposal
    m=np.zeros((40,60),np.uint8);m[5:35,5:55]=1;m[10:14,10:14]=0
    assert topology(m)=={"area":1484,"components":1,"holes":1}
    rgb=np.zeros((40,60,3),np.uint8);rgb[5:35,5:30]=100;rgb[5:35,30:55]=200
    result=watershed_proposal(rgb,m,[(18,20),(42,20)])
    total=np.sum(result["parts"]+[result["unresolved"]],axis=0)
    assert np.array_equal(total,m) and result["review_required"]
