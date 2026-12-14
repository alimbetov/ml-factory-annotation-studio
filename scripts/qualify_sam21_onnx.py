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
from backend.studio.segmentation import ImageIdentity,Prompts,NoConsistentCandidate,require_consistent_proposal
from scripts.sam_smoke_outcomes import require_reset, paired_outcome, summarize_parity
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
        baseline=None
        if a.mode=="onnx":
            baseline=json.loads((a.baseline/"report.json").read_text())
            assert baseline["status"]=="PASS" and baseline["sha"]==report["sha"] and baseline["variant"]==a.variant and baseline["runtime"]=="torch"
            assert baseline["protocol"]=="PROMPT_OUTCOME_PARITY_V2"
        report["protocol"]="PROMPT_OUTCOME_PARITY_V2"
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
            baseline_case=None if baseline is None else next(x for x in baseline["cases"] if x["image"]==name)
            if baseline_case is not None: assert baseline_case["canonicalSha256"]==identity.sha256
            for label,prompts,refine in seq:
                start=time.perf_counter()
                stage={"stage":label,"points":prompts.points,"box":prompts.box,"refine":refine};case["stages"].append(stage)
                filename=name+"-"+label+".npy"
                try:
                    result=engine.predict(identity,"class-1",prompts,refine=previous.proposal_id if refine else None)
                except NoConsistentCandidate as exc:
                    # Only terminal combined prompts can be safely declined in
                    # this unreviewed smoke. Point, refine and box remain required.
                    require_reset(engine)
                    stage.update(status="SAFE_REJECTION" if label=="box_point" else "FAIL",
                                 error=str(exc),errorType=type(exc).__name__,safeReset=True,
                                 elapsedMs=(time.perf_counter()-start)*1000,rssBytes=proc.memory_info().rss)
                    previous=None
                except Exception as exc:
                    stage.update(status="FAIL",error=str(exc),errorType=type(exc).__name__)
                    previous=None
                else:
                    assert result.image==identity
                    require_consistent_proposal(result,prompts)
                    raster=mask(result);previous=result
                    np.save(a.output/filename,raster,allow_pickle=False)
                    stage.update(status="PASS",elapsedMs=(time.perf_counter()-start)*1000,score=result.score,
                                 rssBytes=proc.memory_info().rss)
                if baseline_case is not None:
                    expected=next(s for s in baseline_case["stages"] if s["stage"]==label)
                    before_path=a.baseline/filename
                    after_path=a.output/filename
                    paired_outcome(expected,stage,before_path,after_path)
            if a.mode=="onnx": assert engine.encoder_runs==len(report["cases"])
        if baseline is not None:
            assert [x["canonicalSha256"] for x in baseline["cases"]]==[x["canonicalSha256"] for x in report["cases"]]
        report.update(summarize_parity(report["cases"],paired=a.mode=="onnx"))
        if a.mode=="onnx":report["encoderRuns"]=engine.encoder_runs
        report["sampledPeakRssBytes"]=max([report["rssBeforeModelBytes"],report["rssAfterLoadBytes"]]+
            [c["rssAfterEncoderBytes"] for c in report["cases"]]+[s["rssBytes"] for c in report["cases"] for s in c["stages"]])
        report["status"]="PASS"
    finally:
        (a.output/"report.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n",encoding="utf-8")
        print(json.dumps(report,allow_nan=False),flush=True)

if __name__=="__main__": main()
