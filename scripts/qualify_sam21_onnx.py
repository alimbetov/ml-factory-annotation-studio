"""Paired smoke on fixed public images; separate torch and torch-free processes.
No independent golden reference or full desktop acceptance.
"""
import argparse
import importlib.util
import json
import subprocess
import time
import psutil
from pathlib import Path
import numpy as np
from pycocotools import mask as cm
from backend.studio.images import import_image,digest
from backend.studio.segmentation import ImageIdentity,Prompts
from backend.studio.sam_cpu import SamCpu
from backend.studio.sam_onnx_cpu import SamOnnxCpu,file_sha


def mask(p):
    obj=p.object()["maskRle"]
    return cm.decode({"size":obj["size"],"counts":obj["counts"].encode("ascii")})


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("torch","onnx"))
    p.add_argument("variant",choices=("tiny","small"))
    p.add_argument("dataset",type=Path)
    p.add_argument("model",type=Path)
    p.add_argument("baseline",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--memory-profile",choices=("default","arena-off","pattern-off","both-off","threads-one","extended","basic"),default="default")
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False)
    if a.mode!="onnx" and a.memory_profile!="default":p.error("ONNX profile only")
    report={"scope":"PUBLIC_SMOKE_PARITY_NOT_GOLDEN_OR_UI","variant":a.variant,"runtime":a.mode,
        "sha":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),"cases":[],"status":"FAIL"}
    proc=psutil.Process()
    report["rssBeforeModelBytes"]=proc.memory_info().rss
    try:
        if a.mode=="onnx":
            assert importlib.util.find_spec("torch") is None and importlib.util.find_spec("torchvision") is None
            # CI-local export fingerprint, not a production trust anchor.
            profiles={"default":{},"arena-off":{"arena":False},"pattern-off":{"memory_pattern":False},
                      "both-off":{"arena":False,"memory_pattern":False},"threads-one":{"threads":1},
                      "extended":{"optimization":"extended"},"basic":{"optimization":"basic"}}
            report["memoryProfile"]=a.memory_profile
            engine=SamOnnxCpu(a.model,file_sha(a.model/"manifest.json"),**profiles[a.memory_profile])
        else: engine=SamCpu(a.variant,a.model)
        report["loadMs"]=engine.load_ms
        report["rssAfterLoadBytes"]=proc.memory_info().rss
        report["modelBytes"]=sum(p.stat().st_size for p in a.model.iterdir()) if a.mode=="onnx" else a.model.stat().st_size
        records=json.loads((a.dataset/"manifest.json").read_text())["images"]
        for name in ("coffee.png","chelsea.png"):
            rec=next(x for x in records if x["file"]==name)
            raw=(a.dataset/"images"/name).read_bytes()
            assert digest(raw)==rec["sha256"]
            data=import_image(raw);w,h=data["width"],data["height"]
            identity=ImageIdentity(name,data["canonicalSha256"],0,w,h)
            png=data["canonical"]
            encoder=engine.set_image(identity,png)
            assert engine.set_image(identity,png)==0
            seq=[("point",Prompts(((.48*w,.29*h,1),)),False),
                 ("refine",Prompts(((.48*w,.29*h,1),(.85*w,.85*h,0))),True),
                 ("box",Prompts((),(.2*w,.15*h,.8*w,.8*h)),False),
                 ("box_point",Prompts(((.48*w,.29*h,1),),(.2*w,.15*h,.8*w,.8*h)),False)]
            case={"image":name,"canonicalSha256":identity.sha256,"encoderMs":encoder,
                  "rssAfterEncoderBytes":proc.memory_info().rss,"stages":[]}
            report["cases"].append(case);previous=None
            for label,prompts,refine in seq:
                start=time.perf_counter()
                stage={"stage":label};case["stages"].append(stage)
                try:
                    result=engine.predict(identity,"class-1",prompts,refine=previous.proposal_id if refine else None)
                    raster=mask(result);previous=result
                    np.save(a.output/(name+"-"+label+".npy"),raster,allow_pickle=False)
                    stage.update(status="PASS",elapsedMs=(time.perf_counter()-start)*1000,score=result.score,
                                 rssBytes=proc.memory_info().rss)
                    if a.mode=="onnx":
                        before=np.load(a.baseline/(name+"-"+label+".npy"),allow_pickle=False)
                        assert before.shape==raster.shape
                        stage["iou"]=float(np.count_nonzero(before&raster)/np.count_nonzero(before|raster))
                except Exception as exc:
                    stage.update(status="FAIL",error=str(exc));previous=None
            if a.mode=="onnx": assert engine.encoder_runs==len(report["cases"])
        if a.mode=="onnx":
            baseline=json.loads((a.baseline/"report.json").read_text())
            assert baseline["status"]=="PASS" and baseline["sha"]==report["sha"] and baseline["variant"]==a.variant
            assert [x["canonicalSha256"] for x in baseline["cases"]]==[x["canonicalSha256"] for x in report["cases"]]
        stages=[s for case in report["cases"] for s in case["stages"]]
        assert len(stages)==8 and all(s["status"]=="PASS" for s in stages)
        if a.mode=="onnx":
            values=[s["iou"] for s in stages]
            report.update(minIoU=min(values),medianIoU=float(np.median(values)),encoderRuns=engine.encoder_runs)
            assert min(values)>=.98 and report["medianIoU"]>=.99,"Smoke parity threshold not met"
        report["sampledPeakRssBytes"]=max([report["rssBeforeModelBytes"],report["rssAfterLoadBytes"]]+
            [c["rssAfterEncoderBytes"] for c in report["cases"]]+[s["rssBytes"] for s in stages])
        report["status"]="PASS"
    finally:
        (a.output/"report.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n",encoding="utf-8")
        print(json.dumps(report,allow_nan=False),flush=True)

if __name__=="__main__": main()
