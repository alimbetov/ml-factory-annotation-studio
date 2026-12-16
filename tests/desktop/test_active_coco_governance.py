"""Evidence contract tests, never presented as actual ML results."""
import copy
import hashlib
import json
import pytest
from backend.studio.segmentation_registry import ACTIVE_COCO_MODELS,DESKTOP_ONNX_ENGINES,ENGINES
from scripts import check_assisted_technical as check
from scripts.qualify_coco_photo_reference import metrics,gate,summarize_precision
from scripts.prepare_coco_photo_reference import CATEGORIES,BANDS
from scripts.precision_r4 import POLICY

@pytest.fixture
def evidence(monkeypatch):
    targets=[dict(id=str(i),category=c,sizeBand=b,absoluteSizeBand=b,maskFraction=.1)
             for i,(c,b) in enumerate((c,b) for c in CATEGORIES for b in BANDS)]
    raw=json.dumps({"images":targets}).encode()
    pin=hashlib.sha256(raw).hexdigest()
    monkeypatch.setattr(check,"MANIFEST",pin)
    models=[]
    for model in ACTIVE_COCO_MODELS:
        cases=[]
        for target in targets:
            for mode in check.MODES:
                values={"iou":.6,"dice":.75,"boundaryF1":.5}
                cases.append(dict(target,mode=mode,status="CONSISTENT",allPointsMatch=True,nonempty=True,
                    elapsedMs=10.,**values,precision=dict(status="RETAINED",candidatePromptConsistent=True,
                    candidate=values,refinementMs=1.,deltaIoU=0.,deltaBoundaryF1=0.)))
        summaries={}
        for mode in check.MODES:
            selected=[r for r in cases if r["mode"]==mode]
            overall=metrics(selected)
            cats={c:metrics([r for r in selected if r["category"]==c]) for c in CATEGORIES}
            sizes={b:metrics([r for r in selected if r["sizeBand"]==b]) for b in BANDS}
            summaries[mode]=dict(overall=overall,byCategory=cats,bySize=sizes,byAbsoluteSize=sizes,provisionalQualityMet=gate(overall,cats))
        models.append(dict(model=model,weightsSha256=ENGINES[model].weight_sha256,cases=cases,byMode=summaries))
    sha="a"*40
    report=dict(sha=sha,manifestSha256=pin,scope="ACTIVE_ONNX_COCO_ORACLE_NOT_GOLDEN_OR_PRODUCTIVITY",
        qualificationProfile="ASSISTED_ONLY_ACTIVE_ONNX_V1",automaticApprovalAuthorized=False,deploymentAuthorized=False,
        status="FAIL",expectedRequests=162,actualRequests=162,technicalIntegrityMet=True,models=models,
        qualityCandidates=[],precisionPolicy=POLICY,precision=summarize_precision(models,expected_models=ACTIVE_COCO_MODELS))
    return report,sha,raw

def test_active_portfolio_and_honest_quality_failure(evidence):
    assert set(ACTIVE_COCO_MODELS)==set(DESKTOP_ONNX_ENGINES)-{"grabcut"}
    assert "efficientsam-int8" not in ACTIVE_COCO_MODELS
    report,sha,raw=evidence
    result=check.verify_active(report,sha,raw)
    assert result["requests"]==162 and result["technicalStatus"]=="PASS"
    assert result["originalQualityStatus"]=="FAIL"
    assert not result["deploymentAuthorized"] and not result["automaticApprovalAuthorized"]

@pytest.mark.parametrize("defect",["missing","duplicate","error","wrong_sha","wrong_model","wrong_weights","false_quality","wrong_target","precision","auto_approve","wrong_manifest"])
def test_active_gate_fails_closed(evidence,defect):
    report,sha,raw=evidence
    report=copy.deepcopy(report)
    m=report["models"][0]
    if defect=="missing":m["cases"].pop()
    elif defect=="duplicate":m["cases"][0]=copy.deepcopy(m["cases"][1])
    elif defect=="error":m["cases"][0]["status"]="ERROR"
    elif defect=="wrong_sha":sha="b"*40
    elif defect=="wrong_model":m["model"]="efficientsam-int8"
    elif defect=="wrong_weights":m["weightsSha256"]="b"*64
    elif defect=="false_quality":m["byMode"][next(iter(check.MODES))]["provisionalQualityMet"]=True
    elif defect=="wrong_target":m["cases"][0]["category"]="other"
    elif defect=="precision":report["precision"]["combinations"][0]["errors"]=1
    elif defect=="auto_approve":report["automaticApprovalAuthorized"]=True
    elif defect=="wrong_manifest":raw+=b" "
    with pytest.raises(ValueError):check.verify_active(report,sha,raw)
