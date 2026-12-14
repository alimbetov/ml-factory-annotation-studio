"""Actual native ONNX worker parity smoke against same-run Linux masks.
Input is an explicitly provisioned engineering evidence directory, not a downloader.
"""
from __future__ import annotations
import argparse
import importlib.util
import json
import platform
from pathlib import Path
import time
import numpy as np
from pycocotools import mask as cm
from backend.studio.images import import_image,digest,MAX_BYTES
from backend.studio.segmentation import ImageIdentity,Prompts
from backend.studio.segmentation_registry import ENGINES,verify_weights
from desktop.sam_process import SamProcess
from desktop.jobs import JobControl


def require(ok,message):
    if not ok: raise ValueError(message)


def bounded(path,limit):
    require(path.is_file() and not path.is_symlink() and 0<path.stat().st_size<=limit,
            f"Invalid qualification input: {path.name}")
    return path.read_bytes()


def qualify(root,expected_sha):
    import onnxruntime as ort
    root=Path(root)
    require(all(importlib.util.find_spec(n) is None for n in ("torch","torchvision")),
            "Torch present in native runtime")
    require("CPUExecutionProvider" in ort.get_available_providers(),"CPU provider unavailable")
    report={"scope":"NATIVE_REAL_SAM_WORKER_SMOKE_NOT_PHYSICAL_UAT_OR_GOLDEN",
            "sha":expected_sha,"os":platform.system(),"machine":platform.machine(),
            "onnxruntime":ort.__version__,"cases":[],"status":"FAIL"}
    records=json.loads(bounded(root/"dataset"/"manifest.json",65536))["images"]
    for variant in ("tiny","small"):
        model=f"sam21-{variant}-onnx-fp32";spec=ENGINES[model]
        pack=verify_weights(spec,root/"models"/model)
        base=root/"baseline"/variant
        baseline=json.loads(bounded(base/"report.json",65536))
        require(baseline["status"]=="PASS" and baseline["sha"]==expected_sha and
                baseline["variant"]==variant and baseline["runtime"]=="onnx",
                "Baseline evidence SHA/variant mismatch")
        require(baseline.get("positiveMaskQualification","PASS")=="PASS",
                "Native positive-mask gate remains OPEN: Linux baseline includes a safe refusal")
        worker=SamProcess()
        try:
            for name in ("coffee.png","chelsea.png"):
                rec=next(x for x in records if x["file"]==name)
                raw=bounded(root/"dataset"/"images"/name,MAX_BYTES)
                require(digest(raw)==rec["sha256"],"Fixture checksum mismatch")
                data=import_image(raw);w,h=data["width"],data["height"]
                identity=ImageIdentity(name,data["canonicalSha256"],0,w,h)
                png=data["canonical"]
                bc=next(x for x in baseline["cases"] if x["image"]==name)
                require(bc["canonicalSha256"]==identity.sha256,"Canonical cross-platform bytes mismatch")
                prompts=[("point",Prompts(((.48*w,.29*h,1),)),False),
                         ("refine",Prompts(((.48*w,.29*h,1),(.85*w,.85*h,0))),True),
                         ("box",Prompts((),(.2*w,.15*h,.8*w,.8*h)),False),
                         ("box_point",Prompts(((.48*w,.29*h,1),),(.2*w,.15*h,.8*w,.8*h)),False)]
                case={"model":model,"manifestSha256":spec.weight_sha256,"image":name,
                      "canonicalSha256":identity.sha256,"stages":[]}
                report["cases"].append(case);previous=None
                for label,prompt,refine in prompts:
                    start=time.perf_counter()
                    result=worker.predict(model,pack,identity,png,"class-1",prompt,
                        previous.proposal_id if refine else None,JobControl())
                    elapsed=(time.perf_counter()-start)*1000
                    require(result.model_sha256==spec.weight_sha256 and
                            (previous is None or result.proposal_id!=previous.proposal_id),
                            "Proposal provenance or identity mismatch")
                    mask=result.object()["maskRle"]
                    raster=cm.decode({"size":mask["size"],"counts":mask["counts"].encode("ascii")})
                    import io
                    reference=np.load(io.BytesIO(bounded(base/(name+"-"+label+".npy"),w*h+4096)),allow_pickle=False)
                    require(reference.shape==raster.shape==(h,w) and reference.dtype==np.uint8 and
                            np.isin(reference,(0,1)).all() and reference.any() and raster.any(),
                            "Invalid baseline/output mask")
                    iou=float(np.count_nonzero(reference&raster)/np.count_nonzero(reference|raster))
                    stage={"stage":label,"elapsedMs":elapsed,"iou":iou,"status":"PASS" if iou>=.98 else "FAIL"}
                    case["stages"].append(stage)
                    require(iou>=.98,"Native parity threshold not met")
                    previous=result
        finally:
            worker.close()
    values=[x["iou"] for c in report["cases"] for x in c["stages"]]
    require(len(values)==16 and np.median(values)>=.99,"Incomplete native parity")
    report.update(status="PASS",predictions=16,minIoU=min(values),medianIoU=float(np.median(values)))
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("input",type=Path);p.add_argument("sha");p.add_argument("output",type=Path)
    a=p.parse_args()
    try: report=qualify(a.input,a.sha)
    except Exception as exc:
        report={"status":"FAIL","sha":a.sha,"error":str(exc)}
        a.output.write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
        raise
    a.output.write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report),flush=True)

if __name__=="__main__": main()
