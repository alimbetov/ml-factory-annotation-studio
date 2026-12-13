"""One fresh process per engine. Engineering smoke, not accuracy evaluation."""
import argparse
import hashlib
import json
import platform
import resource
import statistics
import sys
import time
from pathlib import Path
import numpy as np
from backend.studio.segmentation_registry import ENGINES,create_engine
from backend.studio.model_manager import install_weights
from backend.studio.segmentation import Prompts
from backend.studio.service import Studio,ConflictError
from backend.studio.geometry import OPERATIONS
from scripts.qualify_sam_cpu import raster,archive_check

def main():
    p=argparse.ArgumentParser()
    p.add_argument("engine",choices=["mobilesam","efficientsam-fp32","efficientsam-int8"])
    p.add_argument("dataset",type=Path);p.add_argument("weights",type=Path);p.add_argument("output",type=Path)
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False)
    records=json.loads((a.dataset/"manifest.json").read_text())["images"]
    report={"engine":a.engine,"weight_sha256":ENGINES[a.engine].weight_sha256,
            "purpose":"ENGINEERING_SMOKE_NOT_ACCURACY","platform":platform.platform(),"status":"FAIL","cases":[]}
    try:
        path=install_weights(a.engine,a.weights)
        engine=create_engine(a.engine,path)
        report["load_ms"]=engine.load_ms
        for rec in records:
            case={"id":rec["id"],"status":"FAIL"};report["cases"].append(case)
            try:
                path=a.dataset/"images"/rec["file"]
                assert hashlib.sha256(path.read_bytes()).hexdigest()==rec["sha256"]
                workspace=a.output/rec["id"]
                expected={}
                with Studio(workspace) as s:
                    asset=s.import_file(path);i,png=s.segmentation_input(asset["id"])
                    points=rec["positive_points_normalized"] or [[.5,.5]]
                    prompts=Prompts(tuple((x*(i.width-1),y*(i.height-1),1) for x,y in points))
                    case["prepare_ms"]=engine.set_image(i,png)
                    start=time.perf_counter();proposal=engine.predict(i,"class-1",prompts)
                    case["first_prompt_ms"]=(time.perf_counter()-start)*1000
                    start=time.perf_counter();warm=engine.predict(i,"class-1",prompts)
                    case["warm_prompt_ms"]=(time.perf_counter()-start)*1000
                    result=s.accept_proposal(warm)
                    assert result["status"]=="DRAFT"
                    try:s.accept_proposal(warm)
                    except ConflictError:pass
                    else:raise AssertionError("Stale proposal accepted")
                    mask=raster(result["objects"][0],i);expected[i.asset_id]=mask
                    approved=s.approve_mock(i.asset_id,result["revision"])
                    transforms={"HFLIP":np.fliplr,"VFLIP":np.flipud,"ROTATE_90_CW":lambda x:np.rot90(x,-1),
                       "ROTATE_180":lambda x:np.rot90(x,2),"ROTATE_270_CW":lambda x:np.rot90(x,1)}
                    for op in OPERATIONS:
                        child=s.augment(i.asset_id,approved["revision"],op)
                        s.approve_mock(child["id"],child["revision"])
                        expected[child["id"]]=transforms[op](mask)
                    archive_check(s,expected)
                with Studio(workspace) as reopened:archive_check(reopened,expected)
                case.update(status="PASS",transforms=len(OPERATIONS))
            except Exception as exc:case.update(error_type=type(exc).__name__,error=str(exc))
            print(case,flush=True)
        for field in ("prepare_ms","first_prompt_ms","warm_prompt_ms"):
            values=[c[field] for c in report["cases"] if field in c]
            if values:report[field]={"n":len(values),"p50":statistics.median(values),"p95":float(np.percentile(values,95))}
        if len(report["cases"])==10 and all(c["status"]=="PASS" for c in report["cases"]):report["status"]="PASS"
    finally:
        rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        report["peak_process_rss_bytes"]=rss if sys.platform=="darwin" else rss*1024
        (a.output/"report.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
        print(json.dumps(report,indent=2,allow_nan=False),flush=True)
    if report["status"]!="PASS":raise SystemExit(1)
if __name__=="__main__":main()
