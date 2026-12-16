"""Paired real public COCO instance target evaluation, not an exhaustive concept benchmark.
Text proposals can include other valid instances: best-target IoU is oracle selection,
top-score IoU is rank-one, union is target-only diagnostic; no global precision claim.
"""
import argparse,hashlib,io,json,platform,statistics,subprocess,time
from pathlib import Path
import numpy as np
from PIL import Image
from scripts.sam3_browser_int8 import BrowserCPU,REV
from scripts.ai_mask_metrics import evaluate
from scripts.qualify_ai_reference import checked_path,reference,raster,sha,require
from scripts.prepare_coco_photo_reference import VERSION,ARCHIVE_SHA,IMAGE_ARCHIVE_SHA,LICENSES,CATEGORIES,BANDS
from backend.studio.segmentation import ImageIdentity,Prompts,NoConsistentCandidate
from backend.studio.segmentation_registry import ENGINES,create_engine

def cases(root):
    raw=(root/"manifest.json").read_bytes();m=json.loads(raw)
    require(m["version"]==VERSION and m["archiveSha256"]==ARCHIVE_SHA and m["imageArchiveSha256"]==IMAGE_ARCHIVE_SHA,"COCO archive identity")
    rows=m["images"];require(len(rows)==18 and len({r["imageId"] for r in rows})==18 and {(r["category"],r["sizeBand"]) for r in rows}=={(c,b) for c in CATEGORIES for b in BANDS},"Frozen 18 distinct cases")
    for r in rows:
        require(r["license"]["id"] in LICENSES,"Image license")
        _,png=checked_path(root/"images",r,"image","imageSha256")
        with Image.open(io.BytesIO(png)) as im:rgb=np.array(im.convert("RGB"))
        h,w=rgb.shape[:2];ident=ImageIdentity(r["id"],sha(png),0,w,h)
        require(ident.sha256==r["canonicalSha256"] and (w,h)==(r["width"],r["height"]),"Canonical identity")
        gt,pts=reference(root,r,ident)
        yield r,rgb,png,ident,gt,pts

def target_box(gt):
    y,x=np.where(gt);return (float(x.min()),float(y.min()),float(x.max()+1),float(y.max()+1))

def target_metrics(gt,masks):
    empty=np.zeros_like(gt)
    metrics=[evaluate(gt,m) for m in masks]
    top=metrics[0] if metrics else evaluate(gt,empty)
    best=max(metrics,key=lambda m:m["iou"]) if metrics else top
    union=evaluate(gt,np.any(masks,axis=0) if len(masks) else empty)
    return {"candidates":len(masks),"topScore":top,"bestTargetOracle":best,"unionTargetOnly":union}

def summary(rows):
    zero={"iou":0.,"boundaryF1":0.}
    return {"attempted":len(rows),"errors":sum(r["status"]=="ERROR" for r in rows),
            "noCandidate":sum(r["status"]=="NO_CANDIDATE" for r in rows),
            "medianTopIoUFailureAsZero":statistics.median(r.get("topScore",zero)["iou"] for r in rows),
            "medianBestTargetIoUFailureAsZero":statistics.median(r.get("bestTargetOracle",zero)["iou"] for r in rows),
            "medianTopBoundaryF1FailureAsZero":statistics.median(r.get("topScore",zero)["boundaryF1"] for r in rows),
            "targetRecallAtIoU50":sum(r.get("bestTargetOracle",zero)["iou"]>=.5 for r in rows)/len(rows),
            "p95ElapsedMs":float(np.percentile([r["elapsedMs"] for r in rows],95))}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("dataset",type=Path);p.add_argument("weights",type=Path);p.add_argument("output",type=Path)
    p.add_argument("--engine",choices=["browser-int8","efficientsam-int8"],required=True);a=p.parse_args()
    # The actual benchmark runs on Linux; scoring helpers must import on every desktop OS.
    if platform.system() != "Linux":
        p.error("Actual CPU/RSS benchmark requires Linux")
    import resource
    a.output.parent.mkdir(parents=True,exist_ok=True)
    if a.output.exists():p.error("New report required")
    report={"scope":"PUBLIC_COCO_18_PAIRED_TARGET_NOT_HOLDOUT_NOT_EXHAUSTIVE_CONCEPT",
            "sha":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "manifestSha256":sha((a.dataset/"manifest.json").read_bytes()),"engine":a.engine,
            "threads":4,"platform":platform.platform(),"executionComplete":False,"commercialAdmitted":False,"cases":[]}
    modes=("TEXT","VISUAL_ORACLE_BOX") if a.engine=="browser-int8" else ("ORACLE_BOX_POINT4",)
    try:
        start=time.perf_counter()
        if a.engine=="browser-int8":
            engine=BrowserCPU(a.weights)
            report.update(modelRevision=REV,files=engine.files,signature=engine.signature)
        else:
            spec=ENGINES[a.engine];engine=create_engine(a.engine,a.weights/spec.weight_name,threads=4)
            report["modelSha256"]=spec.weight_sha256
        report["modelLoadMs"]=(time.perf_counter()-start)*1000
        for r,rgb,png,ident,gt,pts in cases(a.dataset):
            start=time.perf_counter();image_error=None
            try:
                if a.engine=="browser-int8":engine.set_image(rgb)
                else:engine.set_image(ident,png)
            except Exception as exc:image_error=str(exc)
            encode_ms=(time.perf_counter()-start)*1000
            for mode in modes:
                start=time.perf_counter();row={"id":r["id"],"category":r["category"],"sizeBand":r["sizeBand"],"mode":mode,"status":"ERROR","encodeMs":encode_ms}
                try:
                    if image_error:raise ValueError(image_error)
                    if mode=="TEXT":masks,scores=engine.predict(r["category"])
                    elif mode=="VISUAL_ORACLE_BOX":masks,scores=engine.predict("visual",target_box(gt))
                    else:
                        try:
                            proposal=engine.predict(ident,"class-1",Prompts(tuple(pts[:4]),target_box(gt)))
                            require(proposal.image==ident and proposal.model_sha256==spec.weight_sha256,"Proposal identity")
                            masks=np.array([raster(proposal,ident)]);scores=np.array([proposal.score])
                        except NoConsistentCandidate:masks=np.empty((0,*gt.shape),bool);scores=np.empty(0)
                    row.update(target_metrics(gt,masks),scores=[float(s) for s in scores],status="OK" if len(masks) else "NO_CANDIDATE")
                except Exception as exc:row["error"]=str(exc)
                row["promptMs"]=(time.perf_counter()-start)*1000
                row["elapsedMs"]=encode_ms+row["promptMs"]
                report["cases"].append(row);print(json.dumps(row,allow_nan=False),flush=True)
        report["summaries"]={mode:summary([r for r in report["cases"] if r["mode"]==mode]) for mode in modes}
        report["executionComplete"]=len(report["cases"])==18*len(modes) and not any(r["status"]=="ERROR" for r in report["cases"])
    except Exception as exc:report["error"]=str(exc)
    # Linux ru_maxrss in KiB; each engine is run in a separate process.
    report["peakProcessRssBytes"]=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024
    a.output.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    print("RESULT",json.dumps({k:v for k,v in report.items() if k not in ("cases","signature")},allow_nan=False),flush=True)
    return 0 if report["executionComplete"] else 1
if __name__=="__main__":raise SystemExit(main())
