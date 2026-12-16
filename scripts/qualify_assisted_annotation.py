"""Separate PSNC V3 paired oracle experiment. No product default or auto-approval.
Four models x 50 cases x three independent prompt requests; no warm-start refinement.
"""
import argparse
import gc
import io
import json
import platform
import statistics
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image
from backend.studio.images import import_image
from backend.studio.segmentation import ImageIdentity, Prompts
from backend.studio.segmentation_registry import ENGINES, create_engine
from backend.studio.efficient_cpu import NoConsistentCandidate
from backend.studio.service import Studio
from scripts.ai_mask_metrics import evaluate
from scripts.qualify_ai_reference import MODELS, checked_path, load_manifest, raster, reference, require, sha

BASELINE_MANIFEST="c0ecada143aca9023e2c05ea13c6b6754746c47ba9af4192b007382c9f6e301b"
MODES=("POINT4","BOX_POINT4","ROI_BOX_POINT4")


def adherence(mask,points):
    """Same pixel-center convention for every engine, on original canonical raster."""
    a=np.asarray(mask)
    require(a.ndim==2 and np.isin(a,[0,1]).all(),"Invalid prediction raster")
    checks=[]
    for x,y,label in points:
        require(0<=x<a.shape[1] and 0<=y<a.shape[0] and label in (0,1),"Invalid canonical point")
        checks.append(int(a[int(y),int(x)])==label)
    return {"pointCount":len(checks),"matchedPoints":sum(checks),"pointMatches":checks,
            "allPointsMatch":all(checks),"nonempty":bool(a.any())}


def oracle_geometry(gt):
    """Privileged reference-derived box and padded ROI, not user productivity evidence."""
    yy,xx=np.where(gt==1)
    require(len(xx)>0,"Empty target")
    h,w=gt.shape
    x0,y0,x1,y1=int(xx.min()),int(yy.min()),int(xx.max())+1,int(yy.max())+1
    extent=max(x1-x0,y1-y0)
    pad=max(2,int(np.ceil(.05*extent)))
    box=(max(0,x0-pad),max(0,y0-pad),min(w,x1+pad),min(h,y1+pad))
    margin=max(16,int(np.ceil(.25*extent)))
    roi=(max(0,box[0]-margin),max(0,box[1]-margin),min(w,box[2]+margin),min(h,box[3]+margin))
    return box,roi


def local_input(identity,png,points,box,roi):
    require(sha(png)==identity.sha256,"Input digest mismatch")
    x0,y0,x1,y1=roi
    require(0<=x0<x1<=identity.width and 0<=y0<y1<=identity.height,"Invalid ROI")
    require(x0<=box[0]<box[2]<=x1 and y0<=box[1]<box[3]<=y1,"Box outside ROI")
    retained=[]; excluded=[]
    for x,y,label in points:
        if x0<=x<x1 and y0<=y<y1:
            retained.append((x-x0,y-y0,label))
        else:
            require(label==0,"Positive point outside ROI")
            excluded.append((x,y,label))
    with Image.open(io.BytesIO(png)) as im:
        require(im.size==(identity.width,identity.height),"Input dimensions mismatch")
        stream=io.BytesIO()
        im.crop(roi).save(stream,format="PNG")
    raw=import_image(stream.getvalue())["canonical"]
    local=ImageIdentity(identity.asset_id+"-roi",sha(raw),identity.revision,x1-x0,y1-y0)
    prompts=Prompts(tuple(retained),(box[0]-x0,box[1]-y0,box[2]-x0,box[3]-y0))
    prompts.arrays(local)
    return local,raw,prompts,excluded


def restore(mask,identity,roi):
    x0,y0,x1,y1=roi
    a=np.asarray(mask)
    require(0<=x0<x1<=identity.width and 0<=y0<y1<=identity.height,"Invalid ROI")
    require(a.shape==(y1-y0,x1-x0) and np.isin(a,[0,1]).all(),"ROI mask shape or values")
    out=np.zeros((identity.height,identity.width),dtype=np.uint8)
    out[y0:y1,x0:x1]=a
    return out


def measure(engine,spec,identity,png,gt,points,mode,*,diagnose=None):
    row={"mode":mode,"status":"ERROR","iou":0.0,"dice":0.0,"boundaryF1":0.0,
         "pointCount":len(points),"matchedPoints":0,"allPointsMatch":False}
    start=time.perf_counter()
    try:
        box,roi=oracle_geometry(gt)
        current,raw=identity,png
        prompts=Prompts(points,box if mode!="POINT4" else None)
        if mode=="ROI_BOX_POINT4":
            current,raw,prompts,excluded=local_input(identity,png,points,box,roi)
            row.update(roi=list(roi),excludedNegativePoints=len(excluded))
        row["box"]=list(box) if mode!="POINT4" else None
        row["graphPointCount"]=len(prompts.points)
        # Every mode starts a fresh request, not a prior mask/logit refinement.
        row["prepareMs"]=engine.set_image(current,raw)
        begin=time.perf_counter()
        proposal=engine.predict(current,"class-1",prompts,refine=None)
        row["predictMs"]=(time.perf_counter()-begin)*1000
        require(proposal.image==current and proposal.model_sha256==spec.weight_sha256 and proposal.category=="class-1","Proposal identity mismatch")
        if spec.id.endswith("-onnx-fp32") or spec.id.startswith("efficientsam-"):
            require(proposal.model==spec.id,"Proposal engine identity mismatch")
        mask=raster(proposal,current)
        if mode=="ROI_BOX_POINT4":
            mask=restore(mask,identity,roi)
        row.update(evaluate(gt,mask))
        row.update(adherence(mask,points))
        row["status"]="CONSISTENT" if row["nonempty"] and row["allPointsMatch"] else "INCONSISTENT"
    except NoConsistentCandidate as exc:
        row.update(status="NO_CANDIDATE",error=str(exc))
    except Exception as exc:
        row.update(status="ERROR",error=str(exc),errorType=type(exc).__name__)
    row["elapsedMs"]=(time.perf_counter()-start)*1000
    if diagnose is not None and row["status"]=="CONSISTENT":
        try:row["precision"]=diagnose(identity,png,gt,mask,points,row)
        except Exception as exc:row["precision"]={"status":"ERROR","reason":type(exc).__name__,"error":str(exc)}
    return row


def summary(rows):
    counts={s:sum(r["status"]==s for r in rows) for s in ("CONSISTENT","INCONSISTENT","NO_CANDIDATE","ERROR")}
    return {"attempted":len(rows),**counts,
            "medianIoUFailureAsZero":statistics.median([r["iou"] for r in rows]) if rows else None,
            "medianBoundaryF1FailureAsZero":statistics.median([r["boundaryF1"] for r in rows]) if rows else None,
            "consistentIoU085":sum(r["status"]=="CONSISTENT" and r["iou"]>=.85 for r in rows),
            "medianElapsedMs":statistics.median([r["elapsedMs"] for r in rows]) if rows else None}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("dataset",type=Path);p.add_argument("weights",type=Path);p.add_argument("output",type=Path)
    p.add_argument("--threads",type=int,default=4)
    a=p.parse_args()
    dataset,weights,out=a.dataset.resolve(),a.weights.resolve(),a.output.resolve()
    require(1<=a.threads<=32 and all(out!=x and x not in out.parents for x in (dataset,weights)),"Output overlaps input or invalid threads")
    out.mkdir(parents=True,exist_ok=False)
    report={"scope":"PSNC_V3_ORACLE_POINT_BOX_ROI_NOT_USER_PRODUCTIVITY","status":"FAIL",
            "sha":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "platform":platform.platform(),"threads":a.threads,"models":[]}
    try:
        rows,digest=load_manifest(dataset,public_reference=True)
        require(digest==BASELINE_MANIFEST,"Baseline manifest changed; do not compare")
        report["manifestSha256"]=digest
        subprocess.run([sys.executable,"-m","scripts.preflight_golden_reference",str(dataset),str(out/"preflight.json"),"--public-reference"],check=True)
        pre=json.loads((out/"preflight.json").read_text())
        require(pre["sha"]==report["sha"] and pre["manifestSha256"]==digest and pre["validated"]==50 and pre["status"]=="PASS","Preflight evidence mismatch")
        for model in MODELS:
            spec=ENGINES[model]
            m={"model":model,"weightsSha256":spec.weight_sha256,"cases":[]}
            report["models"].append(m)
            engine=create_engine(model,weights/spec.weight_name,threads=a.threads)
            try:
                for r in rows:
                    path,_=checked_path(dataset/"images",r,"image","imageSha256")
                    with Studio(out/"work"/model/r["id"]) as studio:
                        asset=studio.import_file(path)
                        identity,png=studio.segmentation_input(asset["id"])
                        require(identity.sha256==r["canonicalSha256"]==sha(png),"Canonical hash mismatch")
                        gt,points=reference(dataset,r,identity)
                        # Same two positive/two negative points for all modes; box occupies two slots.
                        for mode in MODES:
                            row=measure(engine,spec,identity,png,gt,points[:4],mode)
                            row.update(id=r["id"],targetType=r["targetType"])
                            m["cases"].append(row)
                    print(model,r["id"],[x["status"] for x in m["cases"][-3:]],flush=True)
            finally:
                del engine
                gc.collect()
                m["byTarget"]={t:{mode:summary([x for x in m["cases"] if x["mode"]==mode and x["targetType"]==t])
                                     for mode in MODES} for t in ("LESION","LEAF")}
                (out/(model+".json")).write_text(json.dumps(m,indent=2,allow_nan=False)+"\n")
        all_rows=[x for m in report["models"] for x in m["cases"]]
        report["totals"]=summary(all_rows)
        report["executionComplete"]=len(all_rows)==600 and all(len(m["cases"])==150 for m in report["models"])
        report["status"]="PASS" if report["executionComplete"] and all(x["status"]=="CONSISTENT" for x in all_rows) else "FAIL"
    except Exception as exc:
        report["error"]=str(exc)
    finally:
        for m in report["models"]:
            m.pop("cases",None)
        (out/"suite.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
        print(json.dumps(report),flush=True)
    if report["status"]!="PASS":
        raise SystemExit(1)


if __name__=="__main__":
    main()
