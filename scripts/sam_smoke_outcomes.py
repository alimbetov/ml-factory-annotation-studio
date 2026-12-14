"""Independent outcome-aware smoke contract; no model or Qt imports."""
import json
import numpy as np

def require_reset(engine):
    assert engine.last is None and engine.logits is None, "Rejected prediction retained state"

def require_exploratory_refinement(record):
    assert record.get("positive_points_normalized")==[] and record.get("negative_points_normalized")==[] and record.get("reference_mask_status")=="NOT_AUTHORED", "Positive refinement failed"

def paired_outcome(expected,actual,before_path,after_path):
    for key in ("stage","points","box","refine"):
        assert json.dumps(expected[key])==json.dumps(actual[key]), "Prompt identity mismatch"
    assert expected["status"]==actual["status"], "Torch/ONNX outcome mismatch"
    if actual["status"]=="SAFE_REJECTION":
        assert actual["stage"]=="box_point" and all(s.get("safeReset") is True and s.get("errorType")=="NoConsistentCandidate" for s in (expected,actual))
        assert not before_path.exists() and not after_path.exists(), "Refused prediction emitted mask"
        actual["outcomeParity"]="PASS"
        return
    assert actual["status"]=="PASS", "Unexpected inference failure"
    before=np.load(before_path,allow_pickle=False);after=np.load(after_path,allow_pickle=False)
    assert before.shape==after.shape and before.ndim==2
    assert before.dtype==after.dtype==np.uint8 and np.isin(before,(0,1)).all() and np.isin(after,(0,1)).all() and before.any() and after.any()
    actual["iou"]=float(np.count_nonzero(before&after)/np.count_nonzero(before|after))
    actual["outcomeParity"]="PASS"

def summarize_parity(cases,*,paired):
    assert len(cases)==2 and {c["image"] for c in cases}=={"coffee.png","chelsea.png"}
    for case in cases:
        assert [s["stage"] for s in case["stages"]]==["point","refine","box","box_point"]
        for s in case["stages"]:
            assert s["status"]=="PASS" or (s["stage"]=="box_point" and s["status"]=="SAFE_REJECTION" and s.get("safeReset") is True and s.get("errorType")=="NoConsistentCandidate")
    stages=[s for c in cases for s in c["stages"]]
    positives=[s for s in stages if s["status"]=="PASS"]
    assert len(positives)>=7 and any(s["stage"]=="box_point" for s in positives), "Incomplete positive smoke coverage"
    result={"expectedStages":8,"positiveMaskCount":len(positives),"safeRejectionCount":8-len(positives),
            "positiveMaskQualification":"PASS" if len(positives)==8 else "INCOMPLETE"}
    if paired:
        assert all(s.get("outcomeParity")=="PASS" for s in stages)
        values=[s["iou"] for s in positives]
        result.update(minIoU=min(values),medianIoU=float(np.median(values)),pairedMaskCount=len(values),matchedOutcomeCount=len(stages))
        assert min(values)>=.98 and result["medianIoU"]>=.99,"Smoke parity threshold not met"
    return result
