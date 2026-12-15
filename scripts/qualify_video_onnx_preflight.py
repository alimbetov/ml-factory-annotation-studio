"""ET.R2–R3A: pinned video graph acquisition and CPU encoder preflight.
No tracking, mask decoder execution, memory assembly, or product admission claim.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import time
import urllib.request
import numpy as np

PACKS={
    "edgetam": {
        "repo":"jax-image-tools/edgetam-video-onnx",
        "revision":"8ca3d3e4169938e65b552cdf14542fde25e8badb",
        "limit":70_000_000,
        "graphs":{
            "vision_encoder.onnx":"57fe1a2b3d500813fe4987c4209b856920f187ab0b7723d81586b607ea2cffc1",
            "mask_decoder.onnx":"ee24ee1cae6ecc71889912c1893e08b09f645bb63875108ccd180f7218a3647d",
            "memory_attention.onnx":"6477d775639905945949508c08a2c652d01e5933c0eb00a02225ae5f6aa1602c",
            "memory_encoder.onnx":"035b30f8fb1f7c99211ada6eb9d72f0819de819ef94310b14e8147dc97f120ec",
        }},
    "sam21-tiny": {
        "repo":"jax-image-tools/sam21-tiny-video-onnx",
        "revision":"3cb090d9d0b4c897281fdcac7765c0f3a888c49f",
        "limit":170_000_000,
        "graphs":{
            "vision_encoder.onnx":"98311f41182f40c57cac2522180fff34b53931ce981412ddd8643ec27fb830e3",
            "mask_decoder.onnx":"6e75023b52586314ab1dcf5a49fb9731a983ffe2b7b2a419bd42cd2b2e77effa",
            "memory_attention.onnx":"afd5045a8fe48628d4da49a82b77351a43f7554f1f101a5052ab74aae69e3737",
            "memory_encoder.onnx":"3a97e8ba25180b39e938ab52a0c4d085007b25f3e919f5672d4ecbcdd2ab9ee3",
        }},
}

def verify_graphs(root,spec):
    result={}
    for name,expected in spec["graphs"].items():
        path=root/name
        if path.is_symlink() or not path.is_file() or not 0<path.stat().st_size<=spec["limit"]:
            raise ValueError("Invalid graph file: "+name)
        with path.open("rb") as f:actual=hashlib.file_digest(f,"sha256").hexdigest()
        if actual!=expected:raise ValueError("SHA256 mismatch: "+name)
        result[name]={"sha256":actual,"bytes":path.stat().st_size}
    if sum(x["bytes"] for x in result.values())>spec["limit"]:raise ValueError("Pack size budget exceeded")
    return result

def download(root,spec):
    root.mkdir(parents=True,exist_ok=False)
    base="https://huggingface.co/"+spec["repo"]
    revision=spec["revision"]
    with urllib.request.urlopen(base.replace("huggingface.co/","huggingface.co/api/models/")+"/tree/"+revision,timeout=60) as src:
        entries=json.loads(src.read(2_000_000))
    tree={e["path"]:e for e in entries}
    total=0
    for name in (*spec["graphs"],"constants.json"):
        entry=tree[name];size=entry["size"]
        if type(size) is not int or not 0<size<=spec["limit"] or total+size>spec["limit"]:
            raise ValueError("Invalid pinned artifact size")
        if name in spec["graphs"] and entry.get("lfs",{}).get("oid")!=spec["graphs"][name]:
            raise ValueError("Published LFS pointer mismatch: "+name)
        if name=="constants.json" and size>16384:raise ValueError("Constants too large")
        with urllib.request.urlopen(base+"/resolve/"+revision+"/"+name,timeout=120) as src,(root/name).open("xb") as dst:
            n=0
            while chunk:=src.read(1024*1024):
                n+=len(chunk)
                if n>size:raise ValueError("Artifact exceeds pinned size")
                dst.write(chunk)
        if n!=size:raise ValueError("Truncated artifact")
        total+=size
    raw=(root/"constants.json").read_bytes()
    if hashlib.sha1(("blob "+str(len(raw))+"\0").encode()+raw).hexdigest()!=tree["constants.json"]["oid"]:
        raise ValueError("Constants Git blob mismatch")
    constants=json.loads(raw)
    if constants["image_size"]!=1024 or constants["num_maskmem"]!=7 or constants["mem_dim"]!=64:
        raise ValueError("Unexpected memory geometry")
    return {"graphs":verify_graphs(root,spec),"constantsSha256":hashlib.sha256(raw).hexdigest(),
            "constants":constants,"totalBytes":total}

def cpu_preflight(root,spec,report):
    import onnxruntime as ort
    report["onnxruntime"]=ort.__version__
    report["graphLoads"]={}
    for name in spec["graphs"]:
        opts=ort.SessionOptions();opts.intra_op_num_threads=4;opts.inter_op_num_threads=1
        start=time.perf_counter()
        session=ort.InferenceSession(str(root/name),sess_options=opts,providers=["CPUExecutionProvider"])
        if session.get_providers()!=["CPUExecutionProvider"]:raise ValueError("Non-CPU graph")
        inputs=session.get_inputs();outputs=session.get_outputs()
        sig=lambda rows:[{"name":r.name,"type":r.type,"shape":r.shape} for r in rows]
        report["graphLoads"][name]={"loadMs":(time.perf_counter()-start)*1000,"inputs":sig(inputs),"outputs":sig(outputs)}
        if name=="vision_encoder.onnx":
            if len(inputs)!=1 or inputs[0].name!="pixel_values" or inputs[0].type!="tensor(float)" or inputs[0].shape!=[1,3,1024,1024]:
                raise ValueError("Unexpected vision signature")
            # Deterministic input tensor smoke only; not video/real-photo quality.
            frame=np.zeros((1,3,1024,1024),np.float32)
            frame[:,:,256:768,384:640]=1.
            start=time.perf_counter();ys=session.run(None,{"pixel_values":frame})
            if not ys or any(y.size==0 or not np.isfinite(y).all() for y in ys):raise ValueError("Invalid encoder output")
            report["encoderSmoke"]={"elapsedMs":(time.perf_counter()-start)*1000,"shapes":[list(y.shape) for y in ys]}
        del session

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("model",choices=PACKS);p.add_argument("directory",type=Path);p.add_argument("report",type=Path)
    a=p.parse_args()
    if a.report.exists():p.error("New report required")
    a.report.parent.mkdir(parents=True,exist_ok=True)
    spec=PACKS[a.model];report={"scope":"ACTUAL_CPU_GRAPH_LOAD_AND_ENCODER_TENSOR_ONLY",
        "model":a.model,"repo":spec["repo"],"revision":spec["revision"],"sha":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
        "status":"FAIL","trackingQualified":False,"commercialAdmitted":False}
    try:
        report.update(download(a.directory,spec))
        cpu_preflight(a.directory,spec,report)
        report["status"]="PASS"
    except Exception as exc:report["error"]=str(exc)
    a.report.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    print(json.dumps(report,allow_nan=False),flush=True)
    return 0 if report["status"]=="PASS" else 1

if __name__=="__main__":raise SystemExit(main())
