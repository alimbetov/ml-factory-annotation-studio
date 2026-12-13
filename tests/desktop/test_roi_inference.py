import numpy as np
import pytest
from backend.studio.service import Studio
from backend.studio.segmentation import Prompts,Proposal
from backend.studio.roi_inference import crop_input,restore_proposal


def test_roi_canonical_roundtrip_and_persisted_evidence(tmp_path):
    with Studio(tmp_path/"work") as studio:
        identity,png=studio.segmentation_input("demo-image")
        prompts=Prompts(((110.5,120.5,1),(500.5,500.5,0)),(100,100,140,150))
        local,raw,lp,e=crop_input(identity,png,prompts)
        l,t,r,b=e["xyxy"]
        mask=np.zeros((local.height,local.width),dtype=np.uint8)
        mask[100-t:150-t,100-l:140-l]=1
        p=Proposal.from_mask(local,"class-1",mask,"TEST_ONLY","test",.8)
        restored=restore_proposal(p,local,identity,prompts,e)
        with pytest.raises(ValueError,match="provenance"):
            studio.accept_proposal(restored,prompts=prompts,roi=dict(e,cropSha256="0"*64))
        assert studio.get_asset(identity.asset_id)["revision"]==0
        draft=studio.accept_proposal(restored,prompts=prompts,roi=e)
        assert draft["status"]=="DRAFT"
        assert studio.ai_provenance(identity.asset_id,1)[0]["roi"]==e
        assert studio.get_image(identity.asset_id)==png


def test_roi_rejects_positive_outside(tmp_path):
    with Studio(tmp_path/"work") as studio:
        identity,png=studio.segmentation_input("demo-image")
        with pytest.raises(ValueError,match="Positive point"):
            crop_input(identity,png,Prompts(((500,500,1),),(10,10,40,40)))


def test_roi_rejects_inconsistent_restored_mask(tmp_path):
    with Studio(tmp_path/"work") as studio:
        identity,png=studio.segmentation_input("demo-image")
        prompts=Prompts(((110.5,120.5,1),),(100,100,140,150))
        local,_,_,e=crop_input(identity,png,prompts)
        mask=np.zeros((local.height,local.width),dtype=np.uint8);mask[0:2,0:2]=1
        p=Proposal.from_mask(local,"class-1",mask,"TEST_ONLY","test",.8)
        with pytest.raises(ValueError,match="inconsistent"):
            restore_proposal(p,local,identity,prompts,e)
