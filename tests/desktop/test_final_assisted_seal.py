"""Assisted-only boundary regression; synthetic mask, no inference accuracy claim."""
import numpy as np
import pytest
from backend.studio.service import Studio
from backend.studio.segmentation import Proposal, Prompts

def test_ai_draft_cannot_export_until_explicit_approval(tmp_path):
    with Studio(tmp_path/"workspace") as studio:
        image,_=studio.segmentation_input("demo-image")
        mask=np.zeros((image.height,image.width),dtype=np.uint8)
        mask[10:30,10:30]=1
        p=Proposal.from_mask(image,"class-1",mask,"TEST_ONLY","test",.99)
        assert studio.get_asset(image.asset_id)["revision"]==0
        draft=studio.accept_proposal(p,prompts=Prompts(((15,15,1),)))
        assert draft["status"]=="DRAFT"
        assert studio.ai_provenance(image.asset_id,draft["revision"])[0]["humanAccepted"] is True
        assert studio.export_counts()[0]==0
        with pytest.raises(ValueError,match="Нет локально"):
            studio.export_bytes()
        with pytest.raises(ValueError,match="Нет локально"):
            studio.mock_submit()
        approved=studio.approve_mock(image.asset_id,draft["revision"])
        assert approved["status"]=="APPROVED"
        assert studio.export_counts()[0]==1
        assert studio.export_bytes()

def test_technical_gate_does_not_turn_ml_failure_into_quality_pass():
    from scripts.check_assisted_technical import verify,MODELS,MODES,MANIFEST
    sha="a"*40
    models=[{"model":m,"cases":[{"id":str(i),"mode":p,"status":"CONSISTENT",
       "allPointsMatch":True,"nonempty":True,"precision":{"status":"RETAINED","candidatePromptConsistent":True}}
       for i in range(18) for p in MODES]} for m in MODELS]
    report={"sha":sha,"manifestSha256":MANIFEST,"status":"FAIL","expectedRequests":216,
            "actualRequests":216,"technicalIntegrityMet":True,"models":models,"qualityCandidates":[],
            "precision":{"executionComplete":True,"errorInventory":{},"combinations":[
            {"model":m,"mode":p,"errors":0,"proposed":0,"retained":18} for m in MODELS for p in MODES]}}
    result=verify(report,sha)
    assert result["technicalStatus"]=="PASS" and result["originalQualityStatus"]=="FAIL"
    assert result["deploymentAuthorized"] is False and result["automaticApprovalAuthorized"] is False
    with pytest.raises(ValueError,match="SHA"):
        verify(report,"b"*40)
    report["models"][0]["cases"][0]["status"]="ERROR"
    with pytest.raises(ValueError,match="Unsafe"):
        verify(report,sha)
