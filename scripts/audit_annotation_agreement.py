"""Paired human binary-target mask agreement; declarations are not human attestations."""
import argparse
import io
import json
import statistics
from pathlib import Path
import numpy as np
from PIL import Image
from backend.studio.images import import_image
from scripts.ai_mask_metrics import evaluate,binary
from scripts.qualify_ai_reference import load_manifest,checked_path,reference,require
from scripts.audit_dataset_leakage import strict

def score_pair(first,second):
    a,b=binary(first),binary(second)
    require(a.shape==b.shape and a.any(),"Positive paired target required")
    result=evaluate(a,b)
    return {**result,"firstArea":int(a.sum()),"secondArea":int(b.sum()),
            "secondTargetMissing":not bool(b.any())}

def check_pairs(rows,manifest,manifest_sha):
    require(isinstance(manifest,dict) and set(manifest)=={"schemaVersion","goldenManifestSha256","items"}
            and manifest["schemaVersion"]=="PAIRED_HUMAN_MASKS_1"
            and manifest["goldenManifestSha256"]==manifest_sha,"Wrong paired reference manifest")
    items=manifest["items"]
    require(isinstance(items,list) and len(items)==len(rows),"Incomplete paired mask coverage")
    by_id={}
    paths=set()
    for row in items:
        require(isinstance(row,dict) and set(row)=={"id","canonicalSha256","target","mask","maskSha256","author","independentBlindDeclaration"},
                "Invalid paired mask fields")
        require(isinstance(row["id"],str) and row["id"] not in by_id,"Duplicate paired ID")
        require(isinstance(row["mask"],str) and row["mask"].casefold() not in paths,"Duplicate second mask path")
        by_id[row["id"]]=row;paths.add(row["mask"].casefold())
    require(set(by_id)=={r["id"] for r in rows},"Paired identity coverage mismatch")
    for r in rows:
        second=by_id[r["id"]]
        require(second["canonicalSha256"]==r["canonicalSha256"] and second["target"]==r["target"],"Paired target/image mismatch")
        require(isinstance(second["author"],str) and second["author"].strip()
                and second["author"].strip().casefold()!=r["referenceAuthor"].strip().casefold()
                and second["independentBlindDeclaration"] is True,"Distinct blind annotator declaration required")
    return by_id

def audit(golden,paired):
    rows,manifest_sha=load_manifest(golden)
    path=paired/"manifest.json"
    require(path.is_file() and not path.is_symlink() and 0<path.stat().st_size<=1024*1024,"Paired manifest missing or oversized")
    by_id=check_pairs(rows,strict(path.read_bytes()),manifest_sha)
    results=[]
    for row in rows:
        _,raw=checked_path(golden/"images",row,"image","imageSha256")
        canon=import_image(raw)
        require(canon["canonicalSha256"]==row["canonicalSha256"],"Golden canonical mismatch")
        # reference() needs only width/height, not a live service identity.
        from types import SimpleNamespace
        identity=SimpleNamespace(width=canon["width"],height=canon["height"])
        first,_=reference(golden,row,identity)
        second=by_id[row["id"]]
        _,mask=checked_path(paired/"masks",second,"mask","maskSha256")
        with Image.open(io.BytesIO(mask)) as im:
            require(im.format=="PNG" and im.mode in ("1","L") and im.n_frames==1
                    and im.size==(identity.width,identity.height),"Paired mask format/dimensions")
            pixels=np.asarray(im.convert("L"))
        require(np.isin(pixels,[0,255]).all(),"Paired mask must be binary")
        results.append({"id":row["id"],"group":row["group"],**score_pair(first,(pixels==255).astype(np.uint8))})
    return {"status":"MEASURED","scope":"PAIRED_DECLARED_HUMAN_BINARY_TARGET_NOT_INSTANCE_COMPLETENESS",
            "goldenManifestSha256":manifest_sha,"cases":results,"count":len(results),
            "medianIoU":statistics.median(r["iou"] for r in results),
            "medianDice":statistics.median(r["dice"] for r in results),
            "medianBoundaryF1":statistics.median(r["boundaryF1"] for r in results),
            "missingTargetCount":sum(r["secondTargetMissing"] for r in results),
            "independentHumanIdentityVerified":False,"trainingAuthorized":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("golden",type=Path);p.add_argument("paired",type=Path);p.add_argument("report",type=Path)
    a=p.parse_args()
    try:result=audit(a.golden,a.paired)
    except Exception as exc:result={"status":"FAIL","error":str(exc),"trainingAuthorized":False}
    with a.report.open("x",encoding="utf-8") as f:json.dump(result,f,indent=2,allow_nan=False);f.write("\n")
    if result["status"]=="FAIL":raise SystemExit(1)

if __name__=="__main__":main()
