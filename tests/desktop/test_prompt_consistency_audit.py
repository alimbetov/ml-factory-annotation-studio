"""Adapter-level deterministic injected outputs; no model accuracy claim."""
from contextlib import nullcontext
from types import SimpleNamespace
import numpy as np
import pytest
from backend.studio.segmentation import ImageIdentity,Prompts,Proposal,NoConsistentCandidate,point_matches,require_consistent_proposal
from backend.studio.sam_cpu import SamCpu
from backend.studio.mobile_cpu import MobileCpu
from backend.studio.sam_onnx_cpu import SamOnnxCpu
from backend.studio.service import Studio
from pycocotools import mask as cm
from backend.studio.geometry import coco_stats

@pytest.mark.parametrize("engine",[SamCpu,MobileCpu,SamOnnxCpu])
def test_adapter_rejects_top_score_and_stale_refinement(engine):
    identity=ImageIdentity("x","a"*64,0,32,32)
    prompts=Prompts(((5.2,5.8,1),(26.2,26.8,0)))
    good=np.zeros((32,32),np.uint8);good[2:10,2:10]=1
    bad=np.ones_like(good)
    e=engine.__new__(engine)
    e.image=e.identity=identity;e.features={};e.last=e.logits=None
    e.model="test";e.model_sha="test";e.spec=SimpleNamespace(id="test",weight_sha256="test")
    e.torch=SimpleNamespace(inference_mode=nullcontext)
    def predict(**kw):
        masks=np.stack([bad,good]) if kw["multimask_output"] else bad[None]
        return masks,np.array([.9,.4] if len(masks)==2 else [.9]),np.zeros((len(masks),256,256),np.float32)
    e.predictor=SimpleNamespace(predict=predict)
    def decode(*args):
        logits=np.ones((1,4,256,256),np.float32)
        logits[0,2]=-1;logits[0,2,16:80,16:80]=1
        return logits,np.array([[.9,.9,.4,.8]],np.float32)
    e.decoder=SimpleNamespace(run=decode)
    p=e.predict(identity,"class-1",prompts)
    assert p.score==pytest.approx(.4)
    require_consistent_proposal(p,prompts)
    with pytest.raises(NoConsistentCandidate):
        e.predict(identity,"class-1",prompts,refine=p.proposal_id)
    assert e.last is None and e.logits is None
    with pytest.raises(ValueError,match="Stale refinement"):
        e.predict(identity,"class-1",prompts,refine=p.proposal_id)

def test_accept_rejects_inconsistent_prediction_atomically(tmp_path):
    with Studio(tmp_path/"workspace") as studio:
        identity,_=studio.segmentation_input("demo-image")
        a=np.zeros((identity.height,identity.width),np.uint8);a[1:20,1:20]=1
        proposal=Proposal.from_mask(identity,"class-1",a,"TEST_ONLY","test",.9)
        for prompts in (Prompts(((5,5,0),)),Prompts(((25,25,1),)),Prompts(((5,5,1),(5,5,0)))):
            with pytest.raises(NoConsistentCandidate):
                studio.accept_proposal(proposal,prompts=prompts)
            assert studio.get_asset(identity.asset_id)["revision"]==0
            assert studio.ai_provenance(identity.asset_id,0)==[]
        result=studio.accept_proposal(proposal,prompts=Prompts(((5,5,1),(25,25,0))))
        assert result["status"]=="DRAFT"

def test_box_is_guidance_not_hard_clipping():
    i=ImageIdentity("x","a"*64,0,10,10)
    a=np.ones((10,10),np.uint8)
    p=Proposal.from_mask(i,"class-1",a,"TEST_ONLY","test",.9)
    require_consistent_proposal(p,Prompts(box=(2,2,5,5)))
