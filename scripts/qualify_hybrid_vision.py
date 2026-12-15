"""Actual research benchmark; oracle-assisted and automatic tracks are NOT interchangeable."""
import argparse,hashlib,io,json,subprocess,time,statistics
from pathlib import Path
import numpy as np
from PIL import Image
from backend.studio.segmentation import ImageIdentity,Prompts,NoConsistentCandidate
from backend.studio.segmentation_registry import ENGINES,create_engine
from backend.studio.images import import_image
from scripts.qualify_ai_reference import checked_path,load_manifest,reference,raster,sha,require
from scripts.ai_mask_metrics import evaluate
from scripts.precision_r4 import propose
from scripts.hybrid_vision_r0 import candidate_masks,enhanced,prompt_coordinates,polygon_or_rle,POLICY

from scripts.smart_contour import proposals, smart_prompts, POLICY as SC_POLICY

MODES=("ORACLE_RAW","ORACLE_CLAHE","CV_RAW","CV_CLAHE","AUTO_RAW","AUTO_CLAHE","AUTO_FUSED_REFINED")
SMART_MODES=("ORACLE_RAW","AUTO_RAW","SC_CV","SC_AUTO","SC_REFINED")
def encode(rgb):
    f=io.BytesIO();Image.fromarray(rgb).save(f,format="PNG")
    return import_image(f.getvalue())["canonical"]

def load_cases(root,source):
    if source=="psnc":
        rows,digest=load_manifest(root,public_reference=True)
        require(digest=="c0ecada143aca9023e2c05ea13c6b6754746c47ba9af4192b007382c9f6e301b","PSNC frozen manifest mismatch")
        for r in rows:
            _,raw=checked_path(root/"images",r,"image","imageSha256")
            png=import_image(raw)["canonical"]
            with Image.open(io.BytesIO(png)) as im: rgb=np.array(im.convert("RGB"))
            h,w=rgb.shape[:2];identity=ImageIdentity(r["id"],sha(png),0,w,h)
            require(identity.sha256==r["canonicalSha256"],"Canonical mismatch")
            gt,points=reference(root,r,identity)
            yield r["id"],r["targetType"],rgb,gt,identity,png,points[:4]
    else:
        raw=(root/"manifest.json").read_bytes(); rows=json.loads(raw)
        require(isinstance(rows,list) and len(rows)==120,"Expected R0 synthetic manifest")
        require(len({r["id"] for r in rows})==120,"Duplicate case")
        for r in rows:
            if r["split"]!="test": continue
            for key,folder in (("image","images"),("mask","masks")):
                require(r[key]==folder+"/"+r["id"]+".png" and "/" not in r["id"] and "\\" not in r["id"],"Unsafe fixture path")
            imraw=(root/r["image"]).read_bytes();mraw=(root/r["mask"]).read_bytes()
            require(sha(imraw)==r["image_sha256"] and sha(mraw)==r["mask_sha256"],"Fixture hash mismatch")
            png=import_image(imraw)["canonical"]
            with Image.open(io.BytesIO(png)) as im: rgb=np.array(im.convert("RGB"))
            with Image.open(io.BytesIO(mraw)) as im: gt=(np.array(im.convert("L"))==255).astype(np.uint8)
            h,w=rgb.shape[:2];identity=ImageIdentity(r["id"],sha(png),0,w,h)
            require(gt.shape==(h,w),"Mask dimensions")
            points=prompt_coordinates(gt)[0] if gt.any() else ()
            yield r["id"],r["kind"],rgb,gt,identity,png,points

def score(gt,pred):
    if not gt.any():
        return {"iou":None,"boundaryF1":None,"falseAlarm":bool(pred.any()),"fpPixels":int(pred.sum())}
    return {**evaluate(gt,pred),"falseAlarm":None}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("dataset",type=Path);p.add_argument("weights",type=Path);p.add_argument("output",type=Path)
    p.add_argument("--source",choices=("psnc","synthetic"),required=True)
    p.add_argument("--model",choices=("sam21-tiny","sam21-tiny-onnx-fp32","efficientsam-fp32","efficientsam-int8"),required=True)
    p.add_argument("--policy",choices=("hybrid","smart"),default="hybrid")
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False)
    modes=SMART_MODES if a.policy=="smart" else MODES
    spec=ENGINES[a.model]
    report={"scope":"RESEARCH_NOT_HOLDOUT_OR_PRODUCTION","policy":SC_POLICY if a.policy=="smart" else POLICY,"model":a.model,"weightsSha256":spec.weight_sha256,
            "sha":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "source":a.source,"manifestSha256":sha((a.dataset/"manifest.json").read_bytes()),"opencv":__import__("cv2").__version__,"cases":[],"executionComplete":False}
    try:
        engine=create_engine(a.model,a.weights/spec.weight_name,threads=4)
        for cid,kind,rgb,gt,identity,png,oracle in load_cases(a.dataset,a.source):
            contrast=enhanced(rgb);epng=encode(contrast)
            eid=ImageIdentity(cid+"-clahe",sha(epng),0,identity.width,identity.height)
            # Contrast representation gets its own digest; output remains original pixel coordinates.
            cache={}; candidate_ms={}
            for key in (("RAW","SC") if a.policy=="smart" else ("RAW","CLAHE","FUSED")):
                t=time.perf_counter()
                cache[key]=[m.astype(np.uint8) for m,_,_ in proposals(rgb)] if key=="SC" else candidate_masks(rgb,key)
                candidate_ms[key]=(time.perf_counter()-t)*1000
            for mode in modes:
                start=time.perf_counter();row={"id":cid,"kind":kind,"mode":mode,"status":"OK","requests":0,"refusals":0,"geometry":[]}
                pred=np.zeros(gt.shape,np.uint8)
                try:
                    if mode.startswith("ORACLE"):
                        if not gt.any():
                            row["status"]="NOT_APPLICABLE"
                        else:
                            points,box=prompt_coordinates(gt)
                            prompts=Prompts(tuple(oracle),box)
                            current,raw=(eid,epng) if mode.endswith("CLAHE") else (identity,png)
                            engine.set_image(current,raw);row["requests"]+=1
                            try:
                                result=engine.predict(current,"class-1",prompts)
                                require(result.image==current and result.model_sha256==spec.weight_sha256 and result.category=="class-1","Proposal identity")
                                pred=raster(result,current)
                            except NoConsistentCandidate: row["refusals"]+=1
                    else:
                        key="SC" if mode.startswith("SC_") else ("FUSED" if "FUSED" in mode else ("CLAHE" if mode.endswith("CLAHE") else "RAW"))
                        row["candidateMs"]=candidate_ms[key]
                        masks=cache[key];union=np.zeros(gt.shape,np.uint8)
                        for m in masks: union|=m
                        row["candidates"]=len(masks)
                        row["candidatePixelRecall"]=float((union&gt).sum()/gt.sum()) if gt.any() else None
                        if mode.startswith("CV") or mode=="SC_CV": pred=union
                        elif masks:
                            engine.set_image(identity,png)
                            for m in masks:
                                points,box=(smart_prompts(m,union) if key=="SC" else prompt_coordinates(m,union));prompts=Prompts(points,box)
                                for label,name in ((1,"positive"),(0,"negative")):
                                    selected=[(x,y) for x,y,l in points if l==label]
                                    row[name+"PromptTotal"]=row.get(name+"PromptTotal",0)+len(selected)
                                    row[name+"PromptCorrect"]=row.get(name+"PromptCorrect",0)+sum(int(gt[int(y),int(x)])==label for x,y in selected)
                                row["requests"]+=1
                                try:
                                    result=engine.predict(identity,"class-1",prompts)
                                    require(result.image==identity and result.model_sha256==spec.weight_sha256 and result.category=="class-1","Proposal identity")
                                    mask=raster(result,identity)
                                    if key=="FUSED" or mode=="SC_REFINED": mask,_=propose(rgb,mask,points)
                                    row["geometry"].append(polygon_or_rle(mask).get("geometryType","POLYGON"))
                                    pred|=mask
                                except NoConsistentCandidate: row["refusals"]+=1
                    if row["status"]!="NOT_APPLICABLE": row.update(score(gt,pred))
                except Exception as exc:
                    row.update(status="ERROR",error=type(exc).__name__+": "+str(exc),**score(gt,np.zeros(gt.shape,np.uint8)))
                row["elapsedMs"]=(time.perf_counter()-start)*1000+row.get("candidateMs",0)
                report["cases"].append(row)
            print(a.model,cid,flush=True)
        expected=50 if a.source=="psnc" else 72
        rows=report["cases"]
        report["expectedRows"]=expected*len(modes)
        report["executionComplete"]=len(rows)==report["expectedRows"] and all(r["status"]!="ERROR" for r in rows)
        report["summary"]={}
        for mode in modes:
            subset=[r for r in rows if r["mode"]==mode and r["status"]!="NOT_APPLICABLE"]
            pos=[r for r in subset if r.get("iou") is not None]
            neg=[r for r in subset if r.get("falseAlarm") is not None]
            report["summary"][mode]={"attempts":len(subset),"errors":sum(r["status"]=="ERROR" for r in subset),
                "medianIoU":statistics.median([r["iou"] for r in pos]) if pos else None,
                "medianBoundaryF1":statistics.median([r["boundaryF1"] for r in pos]) if pos else None,
                "falseAlarmRate":sum(r["falseAlarm"] for r in neg)/len(neg) if neg else None,
                "negativeCases":len(neg),"negativeErrors":sum(r["status"]=="ERROR" for r in neg),
                "meanCandidatePixelRecall":statistics.mean([r["candidatePixelRecall"] for r in pos if r.get("candidatePixelRecall") is not None]) if any(r.get("candidatePixelRecall") is not None for r in pos) else None,
                **{name+"PromptPrecision":sum(r.get(name+"PromptCorrect",0) for r in subset)/sum(r.get(name+"PromptTotal",0) for r in subset) if sum(r.get(name+"PromptTotal",0) for r in subset) else None for name in ("positive","negative")},
                "medianElapsedMs":statistics.median([r["elapsedMs"] for r in subset]) if subset else None,
                "refusals":sum(r["refusals"] for r in subset)}
    except Exception as exc: report["error"]=type(exc).__name__+": "+str(exc)
    finally: (a.output/"report.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    if not report["executionComplete"]: raise SystemExit(1)

if __name__=="__main__": main()
