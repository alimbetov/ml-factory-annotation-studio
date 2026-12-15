"""SV.RQ.2 paired synthetic fidelity; same JPEG bytes, seed, ordering and reference masks.
Reference CPU uses pinned Meta code in a separate qualification-only environment.
This is not real-video quality or commercial release admission.
"""
import argparse,hashlib,io,json,statistics,subprocess,time
from pathlib import Path
import numpy as np
from PIL import Image
from scripts.qualify_sam21_video import synthetic,sha,png
from scripts.ai_mask_metrics import evaluate
from backend.studio.segmentation import ImageIdentity
from backend.studio.video_onnx_cpu import VideoEngine,ForwardSession,PARAMETERS_SHA,frame_pixels
from backend.studio.sam_cpu import MODELS,SAM_CODE_COMMIT,verify_checkpoint

def revision():
    return subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()

def fixtures(root,create):
    rows,seeds,_=synthetic()
    if create:
        root.mkdir(parents=True,exist_ok=False)
        for i,(raw,_,_) in enumerate(rows):
            with Image.open(io.BytesIO(raw)) as im:
                im.convert("RGB").save(root/f"{i:05d}.jpg",quality=100,subsampling=0)
    hashes=[];decoded=[]
    for i,(_,gt,pts) in enumerate(rows):
        file=root/f"{i:05d}.jpg";raw=file.read_bytes()
        hashes.append(sha(raw))
        with Image.open(io.BytesIO(raw)) as im:
            if im.size!=(224,160):raise ValueError("Fixture dimensions")
            canonical=png(np.asarray(im.convert("RGB")))
        decoded.append((canonical,gt,pts))
    if len(list(root.glob("*.jpg")))!=len(rows):raise ValueError("Fixture inventory")
    return decoded,seeds,hashes

def encode(mask):
    from pycocotools import mask as cm
    r=cm.encode(np.asfortranarray(mask,dtype=np.uint8))
    return {"size":r["size"],"counts":r["counts"].decode("ascii")}

def write(path,obj):
    if path.exists():raise ValueError("New report required")
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("x",encoding="utf-8") as f:json.dump(obj,f,indent=2,allow_nan=False)
    print(json.dumps({k:v for k,v in obj.items() if k!="masks"},allow_nan=False),flush=True)

def reference(args):
    import torch
    from sam2.build_sam import build_sam2_video_predictor
    torch.set_num_threads(4)
    checkpoint=verify_checkpoint(args.checkpoint,"tiny")
    rows,seeds,hashes=fixtures(args.frames,True)
    report={"scope":"OFFICIAL_CPU_SYNTHETIC_REFERENCE","sha":revision(),"upstreamSha":SAM_CODE_COMMIT,
            "checkpointSha256":MODELS["tiny"][2],"imageSha256":hashes,"masks":{},"status":"FAIL"}
    try:
        start=time.perf_counter()
        model=build_sam2_video_predictor(MODELS["tiny"][0],str(checkpoint),device="cpu",apply_postprocessing=False,
             hydra_overrides_extra=["++model.binarize_mask_from_pts_for_mem_enc=true"])
        with torch.inference_mode():
            state=model.init_state(str(args.frames),offload_video_to_cpu=True,offload_state_to_cpu=True)
            # Audit actual preprocessing independently; do not override reference tensors.
            deviations=[]
            for i,(raw,_,_) in enumerate(rows):
                ident=ImageIdentity(str(i),sha(raw),0,224,160)
                deviations.append(float(np.max(np.abs(state["images"][i].numpy()-frame_pixels(ident,raw)[0]))))
            report["preprocessingMaxAbsDifference"]=max(deviations)
            for track,(_,prompt) in seeds.items():
                model.add_new_points_or_box(state,frame_idx=0,obj_id=track,
                    points=np.asarray([(x,y) for x,y,_ in prompt.points],np.float32),
                    labels=np.asarray([l for _,_,l in prompt.points],np.int32),box=np.asarray(prompt.box,np.float32))
            for i,ids,logits in model.propagate_in_video(state):
                if set(ids)!=set(seeds) or i not in range(len(rows)) or str(i) in report["masks"]:
                    raise ValueError("Reference object/frame identity")
                report["masks"][str(i)]={track:encode((logits[j,0].cpu().numpy()>0)) for j,track in enumerate(ids)}
        if len(report["masks"])!=len(rows):raise ValueError("Incomplete reference")
        report["elapsedMs"]=(time.perf_counter()-start)*1000
        report["status"]="PASS"
    except Exception as e:report["error"]=str(e)
    write(args.output,report)
    return int(report["status"]!="PASS")

def paired(args):
    from pycocotools import mask as cm
    rows,seeds,hashes=fixtures(args.frames,False)
    official=json.loads(args.reference.read_text())
    if official["status"]!="PASS" or official["sha"]!=revision() or official["upstreamSha"]!=SAM_CODE_COMMIT or official["checkpointSha256"]!=MODELS["tiny"][2] or official["imageSha256"]!=hashes:
        raise ValueError("Reference identity mismatch")
    report={"scope":"PAIRED_SYNTHETIC_FIDELITY_NOT_REAL_VIDEO","sha":revision(),
            "referenceSha256":sha(args.reference.read_bytes()),"imageSha256":hashes,
            "preprocessingMaxAbsDifference":official["preprocessingMaxAbsDifference"],
            "commercialAdmitted":False,"status":"FAIL","cases":[]}
    try:
        engine=VideoEngine(args.pack,args.parameters,PARAMETERS_SHA)
        source=sha(b"".join(raw for raw,_,_ in rows))
        session=ForwardSession(engine,source,len(rows),seeds)
        report["modelFingerprint"]=engine.fingerprint
        for i,(raw,gts,pts) in enumerate(rows):
            ident=ImageIdentity(str(i),sha(raw),0,224,160)
            start=time.perf_counter()
            out=session.predict_frame(source,pts,ident,raw)
            elapsed=(time.perf_counter()-start)*1000
            for track,gt in gts.items():
                ref=cm.decode(official["masks"][str(i)][track])
                candidate=cm.decode(out[track].object()["maskRle"]) if out[track] else np.zeros_like(gt)
                if ref.shape!=gt.shape:raise ValueError("Reference dimensions")
                ref_quality=evaluate(gt,ref)
                cand_quality=evaluate(gt,candidate)
                parity=evaluate(ref,candidate)["iou"] if ref.any() else 0.
                report["cases"].append({"frame":i,"track":track,"frameMs":elapsed,"referencePresent":bool(ref.any()),
                    "candidatePresent":bool(candidate.any()),"parityIoU":parity,
                    "officialIoU":ref_quality["iou"],"onnxIoU":cand_quality["iou"],
                    "officialBoundaryF1":ref_quality["boundaryF1"],"onnxBoundaryF1":cand_quality["boundaryF1"]})
        vals=[r["parityIoU"] for r in report["cases"]]
        report["minimumParityIoU"]=min(vals)
        report["medianParityIoU"]=statistics.median(vals)
        if len(vals)==16 and all(r["referencePresent"] and r["candidatePresent"] for r in report["cases"]) and min(vals)>=.85 and statistics.median(vals)>=.95:
            report["status"]="PASS"
    except Exception as e:report["error"]=str(e)
    write(args.output,report)
    return int(report["status"]!="PASS")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="mode",required=True)
    ref=sub.add_parser("reference");ref.add_argument("checkpoint",type=Path);ref.add_argument("frames",type=Path);ref.add_argument("output",type=Path)
    pair=sub.add_parser("paired");pair.add_argument("pack",type=Path);pair.add_argument("parameters",type=Path);pair.add_argument("frames",type=Path);pair.add_argument("reference",type=Path);pair.add_argument("output",type=Path)
    a=p.parse_args()
    return reference(a) if a.mode=="reference" else paired(a)
if __name__=="__main__":raise SystemExit(main())
