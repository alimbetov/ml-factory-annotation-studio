"""Independent sealed extracted-video-frame evaluation (SV.RQ.3/4).

Requires caller-approved rights and an independently frozen manifest digest.
No automatic download, no automatic reseed, no release/training admission.
The metric is local 2px Boundary F1, not official DAVIS J&F.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import statistics
import subprocess
import time
import numpy as np
from PIL import Image
from pycocotools import mask as cm
from backend.studio.images import import_image
from backend.studio.segmentation import ImageIdentity,Prompts,consistent_mask
from backend.studio.video_onnx_cpu import VideoEngine,ForwardSession,PARAMETERS_SHA
from scripts.ai_mask_metrics import evaluate

VERSION="SAM21_SEALED_VIDEO_1"
HASH=re.compile(r"[0-9a-f]{64}")
ID=re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
LICENSES={"CC-BY-4.0","CC0-1.0","OWNER-COMMERCIAL-PERMISSION"}
MAX_FILE=24*1024*1024

def require(ok,message):
    if not ok:raise ValueError(message)

def sha(raw):return hashlib.sha256(raw).hexdigest()

def text_field(x):return isinstance(x,str) and 0<len(x.strip())<=2048

def read_bytes(root,path,expected,limit=MAX_FILE):
    require(isinstance(path,str) and path and isinstance(expected,str) and HASH.fullmatch(expected),"Invalid file reference")
    relative=Path(path)
    require(not relative.is_absolute() and ".." not in relative.parts,"Unsafe file path")
    target=root/relative
    require(target.resolve().is_relative_to(root) and not any((root.joinpath(*relative.parts[:i])).is_symlink() for i in range(1,len(relative.parts)+1)),"File symlink/escape")
    require(target.is_file() and 0<target.stat().st_size<=limit,"Missing or oversized artifact")
    raw=target.read_bytes();require(len(raw)<=limit and sha(raw)==expected,"Artifact digest mismatch")
    return raw

def read_mask(root,row,width,height):
    raw=read_bytes(root,row["path"],row["sha256"])
    with Image.open(io.BytesIO(raw)) as im:
        require(im.format=="PNG" and im.mode in ("1","L") and im.size==(width,height),"Invalid mask geometry")
        a=np.array(im)
    require(np.isin(a,[0,1,255]).all(),"Nonbinary ground truth")
    return (a!=0).astype(np.uint8)

def score_frame(gts,preds):
    require(set(gts)==set(preds),"Track inventory mismatch")
    result={}
    for track,gt in gts.items():
        pred=preds[track]
        require(gt.shape==pred.shape and gt.ndim==2 and np.isin(gt,[0,1]).all() and np.isin(pred,[0,1]).all(),"Mask identity")
        present=bool(gt.any());prediction=bool(pred.any())
        row={"targetPresent":present,"predictedPresent":prediction,"falsePresence":not present and prediction,
             "missedPresence":present and not prediction,"iou":None,"boundaryF1":None,"identityConfusion":False}
        if present:
            metrics=evaluate(gt,pred)
            row.update(iou=metrics["iou"],boundaryF1=metrics["boundaryF1"])
        # This is a target-confusion diagnostic, not a standard ID-switch metric.
        if prediction:
            other=[evaluate(g,pred)["iou"] for k,g in gts.items() if k!=track and g.any()]
            row["identityConfusion"]=bool(other and max(other)>=.5 and max(other)>(row["iou"] or 0.))
        result[track]=row
    return result

def inventory(root,expected):
    require(isinstance(expected,str) and HASH.fullmatch(expected),"Independent manifest SHA required")
    manifest=json.loads(read_bytes(root,"manifest.json",expected,2*1024*1024))
    require(manifest["schemaVersion"]==VERSION and manifest["purpose"]=="HELD_OUT_EVALUATION","Manifest version/purpose")
    rows=manifest["sequences"]
    require(isinstance(rows,list) and 3<=len(rows)<=20,"Need 3–20 independent sequences")
    groups=set();seqs=set();images=set()
    for s in rows:
        for name in ("id","sourceGroup","sourceUrl","attribution","annotator","reviewer","rightsEvidence"):
            require(text_field(s[name]),"Missing source/review evidence: "+name)
        require(ID.fullmatch(s["id"]) and s["id"] not in seqs and s["sourceGroup"] not in groups and s["annotator"]!=s["reviewer"] and s["license"] in LICENSES,"Invalid independent inventory/rights")
        groups.add(s["sourceGroup"]);seqs.add(s["id"])
        require(s["sourceType"]=="REAL_VIDEO_EXTRACTED_FRAMES","Only real-video frame sequences")
        tracks=s["tracks"];frames=s["frames"]
        require(isinstance(tracks,dict) and 1<=len(tracks)<=4 and all(ID.fullmatch(k) for k in tracks),"Track inventory")
        require(isinstance(frames,list) and 8<=len(frames)<=32,"Need 8–32 ordered frames")
        require(all(type(f["pts"]) is int and type(f["decodedIndex"]) is int and f["decodedIndex"]>=0 for f in frames),"Frame time/index")
        require(all(a["pts"]<b["pts"] and a["decodedIndex"]<b["decodedIndex"] for a,b in zip(frames,frames[1:])),"Frame order")
        for f in frames:
            require(f["sha256"] not in images and set(f["masks"])==set(tracks),"Duplicate frame or incomplete truth")
            images.add(f["sha256"])
        yield s

def evaluate_sequence(root,engine,s):
    frames=s["frames"];tracks=s["tracks"]
    seeds={k:(v["category"],Prompts(tuple(tuple(p) for p in v["points"]),tuple(v["box"]) if v["box"] is not None else None)) for k,v in tracks.items()}
    # Hash exact sealed frame sequence, not a claimed hash of original video bytes.
    sequence_sha=sha("".join(f["sha256"] for f in frames).encode())
    session=ForwardSession(engine,sequence_sha,len(frames),seeds)
    rows=[];absent={k:False for k in tracks};occlusion_returns=0
    for i,f in enumerate(frames):
        data=import_image(read_bytes(root,f["path"],f["sha256"]))
        identity=ImageIdentity(s["id"]+":"+str(i),data["canonicalSha256"],0,data["width"],data["height"])
        gts={k:read_mask(root,v,identity.width,identity.height) for k,v in f["masks"].items()}
        if i==0:
            for k,(_,prompt) in seeds.items():
                require(consistent_mask(gts[k],identity,prompt),"Invalid initial prompt/reference")
        start=time.perf_counter()
        proposals=session.predict_frame(sequence_sha,f["pts"],identity,data["canonical"])
        elapsed=(time.perf_counter()-start)*1000
        preds={k:cm.decode(v.object()["maskRle"]) if v is not None else np.zeros_like(gts[k]) for k,v in proposals.items()}
        scores=score_frame(gts,preds)
        for k,row in scores.items():
            row["reappearance"]=bool(i>0 and absent[k] and row["targetPresent"])
            if row["reappearance"]:occlusion_returns+=1
            absent[k]=not row["targetPresent"]
            row["lost"]=proposals[k] is None
        rows.append({"index":f["decodedIndex"],"pts":f["pts"],"elapsedMs":elapsed,"tracks":scores})
    return {"id":s["id"],"sourceGroup":s["sourceGroup"],"sourceUrl":s["sourceUrl"],"license":s["license"],
            "attribution":s["attribution"],"rightsEvidence":s["rightsEvidence"],"sequenceSha256":sequence_sha,"frames":rows,"reappearances":occlusion_returns}

def summarize(sequences):
    # Exclude initial oracle/curated seed frame from propagation metrics.
    rows=[row for s in sequences for f in s["frames"][1:] for row in f["tracks"].values()]
    pos=[r for r in rows if r["targetPresent"]]
    neg=[r for r in rows if not r["targetPresent"]]
    returns=[r for r in pos if r["reappearance"]]
    require(bool(pos),"No propagation positives")
    result={"propagatedPositiveMasks":len(pos),"absentMasks":len(neg),"reappearances":len(returns),
            "medianIoU":statistics.median(r["iou"] for r in pos),
            "medianBoundaryF1":statistics.median(r["boundaryF1"] for r in pos),
            "recallAtIoU50":sum(r["iou"]>=.5 for r in pos)/len(pos),
            "falsePresenceFrames":sum(r["falsePresence"] for r in neg),
            "identityConfusionFrames":sum(r["identityConfusion"] for r in rows),
            "reappearanceRecallAtIoU50":sum(r["iou"]>=.5 for r in returns)/len(returns) if returns else None,
            "p95FrameMs":float(np.percentile([f["elapsedMs"] for s in sequences for f in s["frames"][1:]],95))}
    result["candidateGateMet"]=bool(len(neg)>0 and len(returns)>0 and result["medianIoU"]>=.85 and result["medianBoundaryF1"]>=.80 and result["recallAtIoU50"]>=.90 and result["falsePresenceFrames"]==0 and result["identityConfusionFrames"]==0 and result["reappearanceRecallAtIoU50"]>=.90)
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("dataset",type=Path);p.add_argument("manifest_sha");p.add_argument("pack",type=Path)
    p.add_argument("parameters",type=Path);p.add_argument("output",type=Path)
    a=p.parse_args()
    if a.output.exists():p.error("New report required")
    report={"scope":"SEALED_REAL_FRAME_SEQUENCE_CANDIDATE","sha":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "manifestSha256":a.manifest_sha,"executionComplete":False,"commercialAdmitted":False,"sequences":[]}
    try:
        root=a.dataset.resolve(strict=True)
        sequences=list(inventory(root,a.manifest_sha))
        engine=VideoEngine(a.pack,a.parameters,PARAMETERS_SHA)
        report["modelFingerprint"]=engine.fingerprint
        for s in sequences:report["sequences"].append(evaluate_sequence(root,engine,s))
        report["summary"]=summarize(report["sequences"])
        report["executionComplete"]=len(report["sequences"])==len(sequences)
    except Exception as exc:report["error"]=str(exc)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    with a.output.open("x",encoding="utf-8") as stream:json.dump(report,stream,indent=2,allow_nan=False)
    print(json.dumps({k:v for k,v in report.items() if k!="sequences"},allow_nan=False),flush=True)
    return 0 if report["executionComplete"] and report["summary"]["candidateGateMet"] else 1
if __name__=="__main__":raise SystemExit(main())
