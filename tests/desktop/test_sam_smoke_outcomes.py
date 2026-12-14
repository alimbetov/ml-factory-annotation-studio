import copy
from types import SimpleNamespace
import numpy as np
import pytest
from scripts.sam_smoke_outcomes import require_reset,require_exploratory_refinement,paired_outcome,summarize_parity

def stages():
    return [{"stage":s,"points":[],"box":None,"refine":s=="refine","status":"PASS","iou":1.0,"outcomeParity":"PASS"} for s in ("point","refine","box","box_point")]

def test_safe_rejection_requires_no_artifact_and_same_outcome(tmp_path):
    a=stages()[-1];a.update(status="SAFE_REJECTION",safeReset=True,errorType="NoConsistentCandidate")
    a.pop("iou")
    b=copy.deepcopy(a);p=tmp_path/"a.npy";q=tmp_path/"b.npy"
    paired_outcome(a,b,p,q)
    with pytest.raises(AssertionError,match="outcome mismatch"):
        paired_outcome(a,dict(b,status="PASS"),p,q)
    np.save(p,np.ones((3,3),np.uint8))
    with pytest.raises(AssertionError,match="emitted mask"):
        paired_outcome(a,b,p,q)

def test_positive_parity_threshold_and_coverage(tmp_path):
    cases=[{"image":"coffee.png","stages":stages()},{"image":"chelsea.png","stages":stages()}]
    last=cases[0]["stages"][-1];last.update(status="SAFE_REJECTION",safeReset=True,errorType="NoConsistentCandidate");last.pop("iou")
    result=summarize_parity(cases,paired=True)
    assert result["positiveMaskCount"]==7 and result["positiveMaskQualification"]=="INCOMPLETE" and result["matchedOutcomeCount"]==8
    cases[1]["stages"][0]["iou"]=.97
    with pytest.raises(AssertionError,match="threshold"):
        summarize_parity(cases,paired=True)
    cases[1]["stages"][0]["iou"]=1
    cases[1]["stages"][-1].update(status="SAFE_REJECTION",safeReset=True,errorType="NoConsistentCandidate")
    with pytest.raises(AssertionError,match="coverage"):
        summarize_parity(cases,paired=True)

def test_refusal_scope_and_reset():
    require_exploratory_refinement({"positive_points_normalized":[],"negative_points_normalized":[],"reference_mask_status":"NOT_AUTHORED"})
    with pytest.raises(AssertionError):
        require_exploratory_refinement({"positive_points_normalized":[[.1,.2]],"negative_points_normalized":[],"reference_mask_status":"NOT_AUTHORED"})
    require_reset(SimpleNamespace(last=None,logits=None))
    with pytest.raises(AssertionError):
        require_reset(SimpleNamespace(last=object(),logits=None))
