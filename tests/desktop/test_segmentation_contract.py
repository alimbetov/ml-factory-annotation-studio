"""No mock model inference claim: test proposal handoff and stale revision rejection."""
import numpy as np
import pytest
from backend.studio.service import Studio, ConflictError
from backend.studio.segmentation import ImageIdentity, Prompts, Proposal
from backend.studio.sam_cpu import verify_checkpoint


def test_proposal_atomic_accept_and_replay_rejection(tmp_path):
    with Studio(tmp_path/"workspace") as studio:
        image,png=studio.segmentation_input("demo-image")
        mask=np.zeros((image.height,image.width),dtype=np.uint8)
        mask[1:12,2:15]=1
        mask[5:8,6:10]=0
        proposal=Proposal.from_mask(image,"class-1",mask,"TEST_ONLY","test",0.8)
        assert studio.get_asset(image.asset_id)["revision"]==0
        result=studio.accept_proposal(proposal)
        assert result["status"]=="DRAFT" and result["revision"]==1
        assert result["objects"]==[proposal.object()]
        with pytest.raises(ConflictError):
            studio.accept_proposal(proposal)
        stale=ImageIdentity(image.asset_id,"0"*64,1,image.width,image.height)
        wrong=Proposal.from_mask(stale,"class-1",mask,"TEST_ONLY","test",0.8)
        with pytest.raises(ConflictError,match="changed"):
            studio.accept_proposal(wrong)
        assert studio.get_asset(image.asset_id)["revision"]==1


def test_prompt_and_checkpoint_fail_closed(tmp_path):
    image=ImageIdentity("a","a"*64,0,100,80)
    coords,labels,box=Prompts(((3,4,1),(8,9,0)),(0,0,10,20)).arrays(image)
    assert coords.tolist()==[[3,4],[8,9]] and labels.tolist()==[1,0]
    for prompt in (Prompts(),Prompts(((100,4,1),)),Prompts(box=(0,0,101,20))):
        with pytest.raises(ValueError):
            prompt.arrays(image)
    path=tmp_path/"bad.pt"
    with pytest.raises(ValueError,match="Missing"):
        verify_checkpoint(path,"tiny")
    path.write_bytes(b"not trusted")
    with pytest.raises(ValueError,match="SHA-256"):
        verify_checkpoint(path,"tiny")
