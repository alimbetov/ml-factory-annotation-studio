"""Replay the observed EfficientSAM refinement case using real pinned weights.
Diagnostic evidence only: no independent ground truth or release acceptance.
"""
import argparse
import hashlib
import json
import subprocess
import time
from pathlib import Path

from backend.studio.segmentation import Prompts
from backend.studio.segmentation_registry import ENGINES,create_engine
from backend.studio.efficient_cpu import NoConsistentCandidate
from backend.studio.service import Studio


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("engine",choices=("efficientsam-fp32","efficientsam-int8"))
    p.add_argument("dataset",type=Path)
    p.add_argument("weights",type=Path)
    p.add_argument("output",type=Path)
    a=p.parse_args()
    a.output.mkdir(parents=True,exist_ok=False)
    spec=ENGINES[a.engine]
    report={"scope":"ACTUAL_CPU_PROMPT_DIAGNOSTIC_NOT_ACCURACY",
            "sha":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "engine":a.engine,"checkpointSha256":spec.weight_sha256,"stages":[]}
    try:
        rec=next(r for r in json.loads((a.dataset/"manifest.json").read_text())["images"]
                 if r["file"]=="coffee.png")
        path=a.dataset/"images"/rec["file"]
        if hashlib.sha256(path.read_bytes()).hexdigest()!=rec["sha256"]:
            raise ValueError("Source fixture checksum")
        with Studio(a.output/"workspace") as studio:
            asset=studio.import_file(path)
            identity,png=studio.segmentation_input(asset["id"])
            if (identity.width,identity.height)!=(600,400):
                raise ValueError("Original failing canonical dimensions changed")
            report["canonicalSha256"]=identity.sha256
            engine=create_engine(a.engine,a.weights/spec.weight_name)
            engine.set_image(identity,png)
            # Exact points recorded by the original Qt E2E report at f21d7ba;
            # GUI E2E independently repeats the original normalized clicks.
            points=((288.0095923261391,116.06714628297362,1),
                    (510.0719424460432,340.04796163069545,0))
            for n in (1,2):
                stage={"points":points[:n]}
                report["stages"].append(stage)
                start=time.perf_counter()
                try:
                    engine.predict(identity,"class-1",Prompts(points[:n]))
                    stage["status"]="CANDIDATE_FOUND"
                except NoConsistentCandidate as exc:
                    stage.update(status="NO_CONSISTENT_CANDIDATE",error=str(exc))
                finally:
                    stage["elapsedMs"]=(time.perf_counter()-start)*1000
                    stage["diagnostics"]=engine.last_diagnostics
            report["status"]="DIAGNOSTIC_COMPLETED"
    except Exception as exc:
        report.update(status="ERROR",error=str(exc))
        raise
    finally:
        (a.output/"report.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
        print(json.dumps(report,allow_nan=False),flush=True)


if __name__=="__main__":
    main()
