"""Strict technical evidence gate, separate from the unchanged autonomous ML quality gate."""
import argparse
import json
import hashlib
from pathlib import Path

MODELS={"sam21-tiny","sam21-small","efficientsam-fp32","efficientsam-int8"}
MODES={"POINT4","BOX_POINT4","ROI_BOX_POINT4"}
MANIFEST="7fb57107e0d71826d02f6416ad432ef9ec1e6a80205f1f5efc2e50ebc17fe716"

def require(ok,reason):
    if not ok: raise ValueError(reason)

def verify(report,sha,*,model_ids=MODELS):
    count=len(model_ids)*18*len(MODES)
    require(report.get("sha")==sha and report.get("manifestSha256")==MANIFEST,"Exact SHA / frozen manifest mismatch")
    require(report.get("status") in ("PASS","FAIL") and not report.get("error"),"Invalid source report")
    require(report.get("expectedRequests")==report.get("actualRequests")==count and report.get("technicalIntegrityMet") is True,"Technical execution incomplete")
    models=report["models"]
    require(len(models)==len(model_ids) and {m["model"] for m in models}==set(model_ids),"Model inventory")
    targets=None
    for model in models:
        cases=model["cases"]
        require(len(cases)==54,"Request count")
        ids={r["id"] for r in cases}
        require(len(ids)==18 and (targets is None or targets==ids),"Target inventory")
        targets=ids
        require({(r["id"],r["mode"]) for r in cases}=={(i,m) for i in ids for m in MODES},"Duplicate or missing requests")
        for row in cases:
            # A refusal is a safe result for assisted use; it is never a successful mask.
            require(row["status"] in ("CONSISTENT","NO_CANDIDATE"),"Unsafe request outcome")
            if row["status"]=="CONSISTENT":
                require(row.get("allPointsMatch") is True and row.get("nonempty") is True,"Prompt inconsistency")
                p=row["precision"]
                require(p.get("status") in ("PROPOSED","RETAINED") and p.get("candidatePromptConsistent") is True,"Refinement integrity")
    precision=report["precision"]
    require(precision.get("executionComplete") is True and precision.get("errorInventory")=={},"Refinement errors")
    combos=precision["combinations"]
    require(len(combos)==len(model_ids)*len(MODES) and {(c["model"],c["mode"]) for c in combos}=={(m,p) for m in model_ids for p in MODES},"Precision combinations")
    require(all(c["errors"]==0 for c in combos),"Precision error count")
    consistent=sum(r["status"]=="CONSISTENT" for m in models for r in m["cases"])
    require(sum(c["proposed"]+c["retained"] for c in combos)==consistent,"Precision execution count")
    quality=report["qualityCandidates"]
    require(isinstance(quality,list) and (report["status"]=="PASS")==bool(quality),"Original quality status inconsistent")
    return {"sha":sha,"scope":"ASSISTED_TECHNICAL_NOT_RELEASE_ADMISSION","technicalStatus":"PASS",
            "requests":count,"consistent":consistent,"safeRefusals":count-consistent,"refinementExecuted":consistent,
            "originalQualityStatus":report["status"],"qualityCandidates":quality,
            "automaticApprovalAuthorized":False,"deploymentAuthorized":False}

def verify_active(report,sha,manifest_raw):
    """Strict active product evidence: actual ONNX identities, frozen case set and independent quality recomputation."""
    from backend.studio.segmentation_registry import ACTIVE_COCO_MODELS,ENGINES
    from scripts.qualify_coco_photo_reference import metrics,gate,summarize_precision
    from scripts.prepare_coco_photo_reference import CATEGORIES,BANDS
    from scripts.precision_r4 import POLICY
    model_ids=ACTIVE_COCO_MODELS
    require(set(model_ids)=={"sam21-tiny-onnx-fp32","sam21-small-onnx-fp32","efficientsam-fp32"},"Active model portfolio drift")
    require(report.get("qualificationProfile")=="ASSISTED_ONLY_ACTIVE_ONNX_V1"
            and report.get("scope")=="ACTIVE_ONNX_COCO_ORACLE_NOT_GOLDEN_OR_PRODUCTIVITY","Wrong evidence profile")
    require(report.get("automaticApprovalAuthorized") is False and report.get("deploymentAuthorized") is False,"Admission flags")
    result=verify(report,sha,model_ids=model_ids)
    require(hashlib.sha256(manifest_raw).hexdigest()==MANIFEST,"Frozen manifest bytes mismatch")
    rows=json.loads(manifest_raw)["images"]
    expected={r["id"]:r for r in rows}
    require(len(rows)==len(expected)==18,"Manifest target inventory")
    require({(r["category"],r["sizeBand"]) for r in rows}=={(c,b) for c in CATEGORIES for b in BANDS},"Manifest strata")
    quality=[]
    for m in report["models"]:
        model=m["model"]
        require(m.get("weightsSha256")==ENGINES[model].weight_sha256,"Model artifact identity mismatch")
        require(set(m["byMode"])==MODES,"Mode summary inventory")
        require({r["id"] for r in m["cases"]}==set(expected),"Frozen target mismatch")
        for row in m["cases"]:
            target=expected[row["id"]]
            require(all(row[k]==target[k] for k in ("category","sizeBand","absoluteSizeBand","maskFraction")),"Case stratum mismatch")
        for mode in MODES:
            cases=[r for r in m["cases"] if r["mode"]==mode]
            overall=metrics(cases)
            bycat={c:metrics([r for r in cases if r["category"]==c]) for c in CATEGORIES}
            bysize={b:metrics([r for r in cases if r["sizeBand"]==b]) for b in BANDS}
            byabsolute={b:metrics([r for r in cases if r["absoluteSizeBand"]==b]) for b in BANDS if any(r["absoluteSizeBand"]==b for r in cases)}
            passed=gate(overall,bycat)
            require(overall["consistent"]>0,"No actual consistent mask in model/mode; technical evidence insufficient")
            require(m["byMode"][mode]=={"overall":overall,"byCategory":bycat,"bySize":bysize,"byAbsoluteSize":byabsolute,"provisionalQualityMet":passed},"Quality summary mismatch")
            if passed:quality.append((model,mode))
    stated=report["qualityCandidates"]
    require(len(stated)==len(quality) and {(r["model"],r["mode"]) for r in stated}==set(quality),"Quality candidates mismatch")
    require(report.get("precisionPolicy")==POLICY and report["precision"]==summarize_precision(report["models"],expected_models=model_ids),"Precision summary mismatch")
    result.update(scope="ACTIVE_ONNX_ASSISTED_TECHNICAL_NOT_RELEASE_ADMISSION",qualificationProfile=report["qualificationProfile"],
                  activeModels=list(model_ids),originalQualityStatus=report["status"],humanAcceptance="OPEN",physicalUAT="OPEN")
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("report",type=Path);p.add_argument("sha");p.add_argument("output",type=Path)
    p.add_argument("--active-portfolio",action="store_true");p.add_argument("--manifest",type=Path)
    a=p.parse_args()
    if a.active_portfolio != bool(a.manifest):p.error("Active portfolio requires frozen manifest")
    report=json.loads(a.report.read_bytes())
    result=verify_active(report,a.sha,a.manifest.read_bytes()) if a.active_portfolio else verify(report,a.sha)
    a.output.write_text(json.dumps(result,indent=2)+"\n")
    print("ASSISTED_TECHNICAL",json.dumps(result),flush=True)

if __name__=="__main__":main()
