"""Four real CPU models, 18 frozen instance targets, three fixed prompt modes.
Report every refusal/error as zero for quality. No production admission claim.
"""
import argparse
import gc
import json
import platform
import subprocess
import statistics
from pathlib import Path
import numpy as np
from backend.studio.service import Studio
from backend.studio.segmentation_registry import ENGINES,create_engine,ACTIVE_COCO_MODELS
from scripts.qualify_ai_reference import MODELS,checked_path,reference,require,sha
from scripts.qualify_assisted_annotation import MODES,measure
from scripts.precision_r4 import experiment,POLICY
from scripts.prepare_coco_photo_reference import ARCHIVE_SHA,IMAGE_ARCHIVE_SHA,MIRROR_REVISION,CATEGORIES,BANDS,LICENSES,VERSION,ABSOLUTE,RELATIVE,absolute_band

def metrics(rows):
    good=[r for r in rows if r["status"]=="CONSISTENT"]
    values=[r["iou"] if r["status"]=="CONSISTENT" else 0.0 for r in rows]
    boundaries=[r["boundaryF1"] if r["status"]=="CONSISTENT" else 0.0 for r in rows]
    dices=[r["dice"] if r["status"]=="CONSISTENT" else 0.0 for r in rows]
    return {"attempted":len(rows),"consistent":len(good),
      "noCandidate":sum(r["status"]=="NO_CANDIDATE" for r in rows),
      "inconsistent":sum(r["status"]=="INCONSISTENT" for r in rows),
      "errors":sum(r["status"]=="ERROR" for r in rows),
      "medianIoUFailureAsZero":statistics.median(values),"medianDiceFailureAsZero":statistics.median(dices),
      "medianBoundaryF1FailureAsZero":statistics.median(boundaries),"p10IoUFailureAsZero":float(np.percentile(values,10)),
      "iou085Count":sum(v>=.85 for v in values),"elapsedP95Ms":float(np.percentile([r["elapsedMs"] for r in rows],95))}

def gate(summary,by_category):
    return (summary["attempted"]==18 and summary["errors"]==0 and summary["inconsistent"]==0
      and summary["consistent"]>=17 and summary["medianIoUFailureAsZero"]>=.85
      and summary["medianBoundaryF1FailureAsZero"]>=.80
      and all(x["medianIoUFailureAsZero"]>=.75 for x in by_category.values()))

def summarize_precision(models, *, expected_models=MODELS):
    summary=[];complete=True
    error_inventory={}
    for m in models:
        for mode in MODES:
            rows=[r for r in m["cases"] if r["mode"]==mode]
            candidates=[];evidence=[]
            for r in rows:
                e=r.get("precision",{})
                if r["status"]=="CONSISTENT":
                    evidence.append(e)
                    if e.get("status") in ("PROPOSED","RETAINED") and e.get("candidatePromptConsistent") is True:
                        candidates.append({**r,**e["candidate"],"elapsedMs":r["elapsedMs"]+e["refinementMs"]})
                    else:
                        complete=False;candidates.append(dict(r,status="ERROR"))
                        reason=str(e.get("reason") or "MISSING_OR_INVALID_PRECISION_EVIDENCE")
                        entry=error_inventory.setdefault(reason,{"count":0,"sample":str(e.get("error",""))[:500]})
                        entry["count"]+=1
                else:candidates.append(r)
            if len(candidates)!=18:
                complete=False;continue
            bycat={c:metrics([r for r in candidates if r["category"]==c]) for c in CATEGORIES}
            base=metrics(rows);after=metrics(candidates)
            summary.append({"model":m["model"],"mode":mode,"baseline":base,"candidate":after,
                "byCategory":bycat,"proposed":sum(e.get("status")=="PROPOSED" for e in evidence),
                "retained":sum(e.get("status")=="RETAINED" for e in evidence),
                "errors":sum(e.get("status") not in ("PROPOSED","RETAINED") for e in evidence),
                "regressedIoU":sum(e.get("deltaIoU",0)<-1e-12 for e in evidence),
                "regressedBoundaryF1":sum(e.get("deltaBoundaryF1",0)<-1e-12 for e in evidence),
                "medianIoUDelta":after["medianIoUFailureAsZero"]-base["medianIoUFailureAsZero"],
                "medianBoundaryF1Delta":after["medianBoundaryF1FailureAsZero"]-base["medianBoundaryF1FailureAsZero"],
                "provisionalQualityMet":gate(after,bycat)})
    return {"scope":"DEVELOPMENT_SET_NOT_HOLDOUT","policy":POLICY,
            "executionComplete":complete and len(summary)==len(expected_models)*len(MODES),"combinations":summary,
            "errorInventory":error_inventory,
            "qualityCandidates":[{"model":s["model"],"mode":s["mode"]} for s in summary if s["provisionalQualityMet"]],
            "deploymentAuthorized":False}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("dataset",type=Path);p.add_argument("weights",type=Path);p.add_argument("output",type=Path);p.add_argument("--precision",action="store_true");p.add_argument("--active-portfolio",action="store_true");a=p.parse_args()
    if a.active_portfolio and not a.precision:p.error("Active portfolio requires precision evidence")
    model_ids=ACTIVE_COCO_MODELS if a.active_portfolio else MODELS
    expected_requests=len(model_ids)*18*len(MODES)
    out=a.output;out.mkdir(parents=True,exist_ok=False)
    report={"scope":"PUBLIC_COCO_ORACLE_NOT_GOLDEN_OR_PRODUCTIVITY","sha":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),"platform":platform.platform(),"threads":4,"status":"FAIL","models":[]}
    if a.active_portfolio:
        report.update(scope="ACTIVE_ONNX_COCO_ORACLE_NOT_GOLDEN_OR_PRODUCTIVITY",qualificationProfile="ASSISTED_ONLY_ACTIVE_ONNX_V1",automaticApprovalAuthorized=False,deploymentAuthorized=False)
    try:
        raw=(a.dataset/"manifest.json").read_bytes();m=json.loads(raw);report["manifestSha256"]=sha(raw)
        require(m["version"]==VERSION and m["archiveSha256"]==ARCHIVE_SHA and m["imageArchiveSha256"]==IMAGE_ARCHIVE_SHA and m["mirrorRevision"]==MIRROR_REVISION,"Manifest identity")
        selection_raw=(a.dataset/"selection.json").read_bytes();selection=json.loads(selection_raw)
        require(sha(selection_raw)==m["selectionSha256"] and selection["status"]=="SELECTION_PASS" and selection["version"]==VERSION,"Selection evidence mismatch")
        protocol=m["sizeProtocol"];require(protocol in (ABSOLUTE,RELATIVE) and protocol==selection["sizeProtocol"],"Size protocol mismatch")
        report.update(sizeProtocol=protocol,selectionSha256=m["selectionSha256"])
        rows=m["images"];require(len(rows)==18 and len({r["imageId"] for r in rows})==18 and len({r["imageSha256"] for r in rows})==18 and len({r["id"] for r in rows})==18,"Unique targets")
        require({(r["category"],r["sizeBand"]) for r in rows}=={(c,b) for c in CATEGORIES for b in BANDS},"Missing strata")
        require(all(r["license"]["id"] in LICENSES for r in rows),"Image license restriction")
        require([{k:r[k] for k in ("category","sizeBand","annotationId","imageId","maskFraction","absoluteSizeBand")} for r in rows]==selection["selected"],"Frozen target identity mismatch")
        for r in rows:
            require(absolute_band(r["maskFraction"])==r["absoluteSizeBand"],"Invalid absolute size band")
            if protocol==ABSOLUTE:require(r["sizeBand"]==r["absoluteSizeBand"],"Absolute stratum mismatch")
            else:
                bounds=selection["relativeBounds"][r["category"]+"/"+r["sizeBand"]]
                require(bounds["minFraction"]<=r["maskFraction"]<=bounds["maxFraction"],"Relative stratum mismatch")
        if a.precision:
            require(report["manifestSha256"]=="7fb57107e0d71826d02f6416ad432ef9ec1e6a80205f1f5efc2e50ebc17fe716","R4 baseline manifest changed")
            report["precisionPolicy"]=POLICY
        for model in model_ids:
            spec=ENGINES[model];result={"model":model,"weightsSha256":spec.weight_sha256,"cases":[]};report["models"].append(result)
            engine=create_engine(model,a.weights/spec.weight_name,threads=4)
            try:
                for r in rows:
                    path,_=checked_path(a.dataset/"images",r,"image","imageSha256")
                    with Studio(out/"work"/model/r["id"]) as studio:
                        asset=studio.import_file(path);identity,png=studio.segmentation_input(asset["id"])
                        require(identity.sha256==r["canonicalSha256"]==sha(png) and (identity.width,identity.height)==(r["width"],r["height"]),"Canonical mismatch")
                        gt,points=reference(a.dataset,r,identity);require(abs(float(gt.mean())-r["maskFraction"])<1e-12,"Mask area changed")
                        for mode in MODES:
                            diagnostic=None
                            if a.precision:
                                target=out/"diagnostics"/model/r["id"]/mode
                                diagnostic=lambda *args:experiment(*args,target)
                            row=measure(engine,spec,identity,png,gt,points[:4],mode,diagnose=diagnostic)
                            row.update(id=r["id"],category=r["category"],sizeBand=r["sizeBand"],absoluteSizeBand=r["absoluteSizeBand"],maskFraction=r["maskFraction"])
                            result["cases"].append(row)
                    print(model,r["id"],[x["status"] for x in result["cases"][-3:]],flush=True)
            finally:
                del engine;gc.collect()
            result["byMode"]={}
            for mode in MODES:
                subset=[r for r in result["cases"] if r["mode"]==mode]
                overall=metrics(subset);bycat={c:metrics([r for r in subset if r["category"]==c]) for c in CATEGORIES}
                bysize={b:metrics([r for r in subset if r["sizeBand"]==b]) for b in BANDS}
                byabsolute={b:metrics([r for r in subset if r["absoluteSizeBand"]==b]) for b in BANDS if any(r["absoluteSizeBand"]==b for r in subset)}
                result["byMode"][mode]={"overall":overall,"byCategory":bycat,"bySize":bysize,"byAbsoluteSize":byabsolute,"provisionalQualityMet":gate(overall,bycat)}
        all_rows=[r for m in report["models"] for r in m["cases"]]
        report["expectedRequests"]=expected_requests;report["actualRequests"]=len(all_rows)
        report["technicalIntegrityMet"]=len(all_rows)==expected_requests and all(r["status"] in ("CONSISTENT","NO_CANDIDATE") for r in all_rows)
        report["qualityCandidates"]=[{"model":m["model"],"mode":mode} for m in report["models"] for mode,s in m["byMode"].items() if s["provisionalQualityMet"]]
        if a.precision:
            report["precision"]=summarize_precision(report["models"],expected_models=model_ids)
        precision_ok=not a.precision or report["precision"]["executionComplete"]
        report["status"]="PASS" if report["technicalIntegrityMet"] and report["qualityCandidates"] and precision_ok else "FAIL"
    except Exception as exc:report["error"]=str(exc)
    finally:
        (out/"report.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
        print("COCO_QUALITY",json.dumps({**report,"models":[{k:v for k,v in m.items() if k!="cases"} for m in report["models"]]},allow_nan=False),flush=True)
    if a.active_portfolio:
        # This command is a technical qualification, not an autonomous quality gate.
        # Fail closed independently of the reported, unchanged quality verdict.
        from scripts.check_assisted_technical import verify_active
        verify_active(report,report["sha"],(a.dataset/"manifest.json").read_bytes())
    elif report["status"]!="PASS":raise SystemExit(1)

if __name__=="__main__":main()
