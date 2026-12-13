"""Actual paired FP32/INT8 CPU smoke; no reference accuracy claim."""
import argparse
import hashlib
import json
import platform
import time
from pathlib import Path
import numpy as np
from backend.studio.segmentation_registry import create_engine,ENGINES
from backend.studio.segmentation import Prompts
from backend.studio.service import Studio,ConflictError
from scripts.qualify_sam_cpu import raster,archive_check

def main():
    p=argparse.ArgumentParser()
    p.add_argument("dataset",type=Path);p.add_argument("weights",type=Path);p.add_argument("output",type=Path)
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False)
    records=json.loads((a.dataset/"manifest.json").read_text())["images"]
    report={"status":"FAIL","purpose":"ACTUAL_CPU_SMOKE_NOT_ACCURACY","platform":platform.platform(),"cases":[]}
    try:
        engines={k:create_engine(k,a.weights/ENGINES[k].weight_name) for k in ("efficientsam-fp32","efficientsam-int8")}
        report["load_ms"]={k:e.load_ms for k,e in engines.items()}
        for rec in records:
            path=a.dataset/"images"/rec["file"]
            assert hashlib.sha256(path.read_bytes()).hexdigest()==rec["sha256"]
            case={"id":rec["id"],"engines":{}};report["cases"].append(case)
            masks={}
            for k,e in engines.items():
                with Studio(a.output/(rec["id"]+"-"+k)) as s:
                    asset=s.import_file(path);i,png=s.segmentation_input(asset["id"])
                    points=rec["positive_points_normalized"] or [[.5,.5]]
                    prompts=Prompts(tuple((x*(i.width-1),y*(i.height-1),1) for x,y in points))
                    prep=e.set_image(i,png);start=time.perf_counter()
                    proposal=e.predict(i,"class-1",prompts);latency=(time.perf_counter()-start)*1000
                    result=s.accept_proposal(proposal)
                    assert result["status"]=="DRAFT"
                    try:s.accept_proposal(proposal)
                    except ConflictError:pass
                    else:raise AssertionError("Stale proposal accepted")
                    mask=raster(result["objects"][0],i);masks[k]=mask
                    s.approve_mock(i.asset_id,result["revision"])
                    archive_check(s,{i.asset_id:mask})
                    case["engines"][k]={"prepare_ms":prep,"full_prompt_ms":latency,"area":int(mask.sum()),"score":proposal.score}
            x,y=masks.values()
            case["pair_iou"]=float(np.logical_and(x,y).sum()/np.logical_or(x,y).sum())
        assert len(report["cases"])==10
        report["status"]="PASS"
    finally:
        (a.output/"report.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
if __name__=="__main__":
    main()
