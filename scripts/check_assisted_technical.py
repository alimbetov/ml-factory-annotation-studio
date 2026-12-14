"""Strict technical evidence gate, separate from the unchanged autonomous ML quality gate."""
import argparse
import json
from pathlib import Path

MODELS={"sam21-tiny","sam21-small","efficientsam-fp32","efficientsam-int8"}
MODES={"POINT4","BOX_POINT4","ROI_BOX_POINT4"}
MANIFEST="7fb57107e0d71826d02f6416ad432ef9ec1e6a80205f1f5efc2e50ebc17fe716"

def require(ok,reason):
    if not ok: raise ValueError(reason)

def verify(report,sha):
    require(report.get("sha")==sha and report.get("manifestSha256")==MANIFEST,"Exact SHA / frozen manifest mismatch")
    require(report.get("status") in ("PASS","FAIL") and not report.get("error"),"Invalid source report")
    require(report.get("expectedRequests")==report.get("actualRequests")==216 and report.get("technicalIntegrityMet") is True,"Technical execution incomplete")
    models=report["models"]
    require(len(models)==4 and {m["model"] for m in models}==MODELS,"Model inventory")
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
    require(len(combos)==12 and {(c["model"],c["mode"]) for c in combos}=={(m,p) for m in MODELS for p in MODES},"Precision combinations")
    require(all(c["errors"]==0 for c in combos),"Precision error count")
    consistent=sum(r["status"]=="CONSISTENT" for m in models for r in m["cases"])
    require(sum(c["proposed"]+c["retained"] for c in combos)==consistent,"Precision execution count")
    quality=report["qualityCandidates"]
    require(isinstance(quality,list) and (report["status"]=="PASS")==bool(quality),"Original quality status inconsistent")
    return {"sha":sha,"scope":"ASSISTED_TECHNICAL_NOT_RELEASE_ADMISSION","technicalStatus":"PASS",
            "requests":216,"consistent":consistent,"safeRefusals":216-consistent,"refinementExecuted":consistent,
            "originalQualityStatus":report["status"],"qualityCandidates":quality,
            "automaticApprovalAuthorized":False,"deploymentAuthorized":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("report",type=Path);p.add_argument("sha");p.add_argument("output",type=Path)
    a=p.parse_args()
    result=verify(json.loads(a.report.read_bytes()),a.sha)
    a.output.write_text(json.dumps(result,indent=2)+"\n")
    print("ASSISTED_TECHNICAL",json.dumps(result),flush=True)

if __name__=="__main__":main()
