"""Actual CPU benchmark for independently reviewed, fixed real-photo references.
No bundled golden references and no result inferred from smoke. Run each model separately.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import platform
import re
import statistics
import subprocess
import time
from pathlib import Path

import numpy as np
from PIL import Image
from pycocotools import mask as cm
from backend.studio.geometry import coco_stats
from backend.studio.segmentation import Prompts
from backend.studio.segmentation_registry import ENGINES, create_engine
from backend.studio.service import Studio
from scripts.ai_mask_metrics import evaluate, first_at_threshold, prompt_adherence
from backend.studio.images import MAX_BYTES, MAX_PIXELS


MODELS=("sam21-tiny","sam21-small","efficientsam-fp32","efficientsam-int8")
GROUPS=("simple","overlap","small","complex","low-contrast")
PUBLIC_GROUPS=("area-q1","area-q2","area-q3","area-q4","area-q5")
PUBLIC_VERSION="PUBLIC_PSNC_REFERENCE_3"
PUBLIC_STRATA={"LESION":(6,7,6,7,6),"LEAF":(4,3,4,3,4)}
PUBLIC_COHORTS={t:sum(counts) for t,counts in PUBLIC_STRATA.items()}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(ok,msg):
    if not ok: raise ValueError(msg)


def checked_path(root,record,field,hash_field):
    name=record[field]
    require(isinstance(name,str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}",name)
            and not name.endswith(".") and Path(name).stem.split(".")[0].upper() not in
            {"CON","PRN","AUX","NUL",*(f"COM{i}" for i in range(1,10)),*(f"LPT{i}" for i in range(1,10))},
            "Expected portable basename")
    p=root/name
    require(root.is_dir() and not root.is_symlink() and p.is_file() and not p.is_symlink(),"Missing or linked fixture")
    require(0<p.stat().st_size<=MAX_BYTES,"Reference file size limit")
    with p.open("rb") as stream:
        raw=stream.read(MAX_BYTES+1)
    require(len(raw)<=MAX_BYTES,"Reference file size limit")
    require(sha(raw)==record[hash_field],"Checksum mismatch: "+name)
    return p,raw


def load_manifest(root,*,public_reference=False):
    path=root/"manifest.json"
    require(root.is_dir() and not root.is_symlink() and path.is_file() and not path.is_symlink(),"Missing or linked manifest")
    with path.open("rb") as stream:
        raw=stream.read(1024*1024+1)
    require(0<len(raw)<=1024*1024,"Manifest size limit")
    def unique(pairs):
        out={}
        for k,v in pairs:
            require(k not in out,"Duplicate manifest key")
            out[k]=v
        return out
    def invalid(value):
        raise ValueError("Invalid manifest constant: "+value)
    m=json.loads(raw.decode("utf-8"),object_pairs_hook=unique,parse_constant=invalid)
    require(m["version"]==(PUBLIC_VERSION if public_reference else "GOLDEN_REAL_PHOTO_1"),"Unsupported golden contract")
    require(m["purpose"]==("PUBLIC_EXTERNAL_MASK_BENCHMARK" if public_reference else "INDEPENDENT_REFERENCE_EVALUATION"),"Incorrect purpose")
    groups=PUBLIC_GROUPS if public_reference else GROUPS
    rows=m["images"]
    require(isinstance(rows,list) and len(rows)==50 and all(isinstance(r,dict) for r in rows),"Exactly 50 records")
    require(len({r["id"].casefold() for r in rows})==50,"Exactly 50 unique case IDs")
    require(len({r["imageSha256"] for r in rows})==50,"Duplicate image bytes")
    require(len({r["observationId"] for r in rows})==50,"Independent observations required")
    require(all(sum(r["group"]==g for r in rows)==10 for g in groups),"Five balanced groups of ten")
    if public_reference:
        require(m.get("cohorts")==PUBLIC_COHORTS,"Public cohort contract")
        require(all(sum(r.get("targetType")==t and r["group"]==g for r in rows)==n
                    for t,counts in PUBLIC_STRATA.items() for g,n in zip(PUBLIC_GROUPS,counts)), "Public cohort balance")
        require(len({r["originalImageSha256"] for r in rows})==50,"Duplicate original image")
        for row in rows:
            expected="disease_segmentation" if row["targetType"]=="LESION" else "leaves_segmentation"
            require(all(Path(row[k]).parent.parent.name.casefold()==expected for k in ("originalImagePath","originalMaskPath")),"Public target provenance")
    for field in ("image","mask"):
        require(all(isinstance(r[field],str) for r in rows) and
                len({r[field].casefold() for r in rows})==50,"Duplicate "+field+" path")
    require(len({r["canonicalSha256"] for r in rows})==50,"Duplicate canonical image")
    for r in rows:
        require(isinstance(r["id"],str) and re.fullmatch(r"[A-Za-z0-9]{1,32}",r["id"])
                and r["id"].upper() not in {"CON","PRN","AUX","NUL",*(f"COM{i}" for i in range(1,10)),*(f"LPT{i}" for i in range(1,10))},
                "Invalid case ID")
        for field in ("imageSha256","canonicalSha256","maskSha256"):
            require(isinstance(r[field],str) and re.fullmatch(r"[0-9a-f]{64}",r[field]),"Invalid "+field)
        fields=("target","referenceAuthor","source","rights","observationId","originalImagePath","originalMaskPath","originalImageSha256","originalMaskSha256") if public_reference else ("target","referenceAuthor","referenceReviewer","source","rights","observationId")
        for field in fields:
            require(isinstance(r[field],str) and bool(r[field].strip()),"Missing "+field)
        if public_reference:
            require(r["referenceMethod"]=="PUBLISHED_MASK_DERIVED_COMPONENT" and r["rights"]=="CC BY 4.0"
                    and r["source"]=="https://doi.org/10.5281/zenodo.14707857"
                    and all(re.fullmatch(r"[0-9a-f]{64}",r[f]) for f in ("originalImageSha256","originalMaskSha256")),
                    "Public reference provenance")
        else:
            require(r["referenceAuthor"].strip().casefold()!=r["referenceReviewer"].strip().casefold() and r["referenceMethod"]=="INDEPENDENT_HUMAN","Independent review declaration required")
    return rows,sha(raw)


def reference(root,r,identity):
    import io
    _,raw=checked_path(root/"masks",r,"mask","maskSha256")
    with Image.open(io.BytesIO(raw)) as image:
        require(image.format=="PNG" and image.mode in ("1","L") and image.n_frames==1
                and image.size==(identity.width,identity.height) and image.width*image.height<=MAX_PIXELS,
                "Binary grayscale PNG required")
        a=np.asarray(image.convert("L"))
    require(a.shape==(identity.height,identity.width) and np.isin(a,[0,255]).all(),"Reference shape or pixels")
    gt=(a==255).astype(np.uint8)
    require(gt.any() and not gt.all(),"Positive target and background required")
    points=r["points"]
    require(len(points)==6 and points[0][2]==1,"Six fixed prompts beginning positive")
    require({p[2] for p in points}=={0,1},"Positive and negative prompts required")
    require(len({tuple(p[:2]) for p in points})==6,"Repeated prompt")
    for x,y,label in points:
        require(type(x) is int and type(y) is int and type(label) is int and label in (0,1),"Integer point required")
        require(0<=x<identity.width and 0<=y<identity.height and gt[y,x]==label,"Prompt inconsistent with reference")
    return gt,tuple((float(x)+.5,float(y)+.5,label) for x,y,label in points)


def raster(proposal,identity):
    return cm.decode(coco_stats(proposal.object(),identity.width,identity.height)["rle"])


def summarize(rows):
    good=[c for c in rows if c["status"]=="PASS"]
    final_iou=[c["stages"][5]["iou"] if c["status"]=="PASS" else 0.0 for c in rows]
    embedding=[c["prepareMs"] for c in good]
    # A technical failure never disappears from the threshold denominator.
    stages=[s for c in rows for s in c["stages"]]
    return {"cases":len(rows),"completed":len(good),
            "expectedStages":6*len(rows),"scoredStages":len(stages),
            "allPromptMatchedStages":sum(s.get("promptAdherence",{}).get("allMatched",False) for s in stages),
            "failures":len(rows)-len(good),
            "medianIoUAtClicks":{str(n):statistics.median([c["stages"][n-1]["iou"] for c in good]) if good else None for n in (1,3,5,6)},
            "p10IoUAt6FailureAsZero":float(np.percentile(final_iou,10)) if final_iou else None,
            "medianIoUAt6FailureAsZero":statistics.median(final_iou) if final_iou else None,
            "embeddingP95Ms":float(np.percentile(embedding,95)) if embedding else None,
            "medianDiceAt6":statistics.median([c["stages"][5]["dice"] for c in good]) if good else None,
            "medianBoundaryF1At6":statistics.median([c["stages"][5]["boundaryF1"] for c in good]) if good else None,
            "reached085By5":sum(c["firstClick085"] is not None and c["firstClick085"]<=5 for c in good)/max(1,len(rows)),
            "reached090By6":sum(c["firstClick090"] is not None for c in good)/max(1,len(rows)),
            "firstPromptP95Ms":float(np.percentile([c["stages"][0]["latencyMs"] for c in good],95)) if good else None,
            "refinementP95Ms":float(np.percentile([s["latencyMs"] for c in good for s in c["stages"][1:]],95)) if good else None}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("model",choices=MODELS)
    p.add_argument("dataset",type=Path)
    p.add_argument("weights",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--threads",type=int,default=4)
    p.add_argument("--public-reference",action="store_true")
    a=p.parse_args()
    a.output.mkdir(parents=True,exist_ok=False)
    report={"status":"FAIL","scope":"PUBLIC_EXTERNAL_MASK_BENCHMARK_NOT_DOMAIN_ACCEPTANCE" if a.public_reference else "FIXED_PROMPT_REFERENCE_BENCHMARK_NOT_HUMAN_PRODUCTIVITY",
            "sha":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "model":a.model,"weightsSha256":ENGINES[a.model].weight_sha256,"threads":a.threads,
            "platform":platform.platform(),"processor":platform.processor(),"cases":[]}
    try:
        rows,report["manifestSha256"]=load_manifest(a.dataset,public_reference=a.public_reference)
        runtime=ENGINES[a.model].runtime
        report["runtimeVersion"]=importlib.metadata.version(runtime)
        started=time.perf_counter()
        engine=create_engine(a.model,a.weights/ENGINES[a.model].weight_name,threads=a.threads)
        report["modelLoadMs"]=(time.perf_counter()-started)*1000
        for r in rows:
            case={"id":r["id"],"group":r["group"],"status":"FAIL","stages":[]}
            if a.public_reference:
                case["targetType"]=r["targetType"]
            report["cases"].append(case)
            try:
                path,_=checked_path(a.dataset/"images",r,"image","imageSha256")
                with Studio(a.output/r["id"]) as studio:
                    asset=studio.import_file(path)
                    identity,png=studio.segmentation_input(asset["id"])
                    require(identity.sha256==r["canonicalSha256"] and sha(png)==r["canonicalSha256"],"Reference not bound to canonical image")
                    gt,points=reference(a.dataset,r,identity)
                    case["prepareMs"]=engine.set_image(identity,png)
                    prev=None
                    for n in range(1,7):
                        prompts=Prompts(points[:n])
                        start=time.perf_counter()
                        proposal=engine.predict(identity,"class-1",prompts,refine=prev if ENGINES[a.model].capability.refinement else None)
                        elapsed=(time.perf_counter()-start)*1000
                        require(proposal.image==identity and proposal.model_sha256==ENGINES[a.model].weight_sha256,"Proposal identity mismatch")
                        mask=raster(proposal,identity)
                        scores=evaluate(gt,mask)
                        scores.update(clicks=n,latencyMs=elapsed,promptAdherence=prompt_adherence(mask,points[:n]))
                        case["stages"].append(scores)
                        prev=proposal.proposal_id
                    seq=[s["iou"] for s in case["stages"]]
                    case["firstClick085"]=first_at_threshold(seq,.85)
                    case["firstClick090"]=first_at_threshold(seq,.90)
                    Image.fromarray(mask.astype(np.uint8)*255).save(a.output/r["id"]/"prediction.png")
                    case["status"]="PASS"
            except Exception as exc:
                case["error"]=str(exc)
            print(r["id"],case["status"],flush=True)
        report["summary"]=summarize(report["cases"])
        report["byGroup"]={g:summarize([c for c in report["cases"] if c["group"]==g]) for g in (PUBLIC_GROUPS if a.public_reference else GROUPS)}
        if a.public_reference:
            report["byTarget"]={t:summarize([c for c in report["cases"] if c["targetType"]==t]) for t in ("LESION","LEAF")}
        s=report["summary"]
        report["proposedQualityCriteriaMet"]=s["failures"]==0 and s["medianIoUAtClicks"]["1"]>=.80 and s["medianIoUAtClicks"]["6"]>=.90 and s["reached085By5"]>=.80
        report["status"]="PASS" if s["failures"]==0 else "FAIL"
    finally:
        (a.output/"report.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    if report["status"]!="PASS":raise SystemExit(1)


if __name__=="__main__":
    main()
