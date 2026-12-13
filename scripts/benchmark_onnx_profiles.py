"""Run isolated actual ONNX profile comparisons using existing pinned smoke inputs.
Engineering measurements only; no automatic runtime policy selection.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import statistics

PROFILES=("default","arena-off","pattern-off","both-off","threads-one","extended","basic")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("variant",choices=("tiny","small"))
    p.add_argument("dataset",type=Path);p.add_argument("model",type=Path)
    p.add_argument("torch_baseline",type=Path);p.add_argument("output",type=Path)
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False)
    rows=[]
    for profile in PROFILES:
        folder=a.output/profile
        run=subprocess.run([sys.executable,"-m","scripts.qualify_sam21_onnx","onnx",a.variant,
                           str(a.dataset),str(a.model),str(a.torch_baseline),str(folder),
                           "--memory-profile",profile],timeout=240,check=False)
        path=folder/"report.json"
        raw=json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        rows.append({"profile":profile,"status":"PASS" if run.returncode==0 and raw.get("status")=="PASS" else "FAIL",
            "sampledRssBytes":raw.get("sampledPeakRssBytes"),"medianIoU":raw.get("medianIoU"),
            "minIoU":raw.get("minIoU"),"loadMs":raw.get("loadMs"),
            "encoderMeanMs":statistics.mean(c["encoderMs"] for c in raw["cases"]) if raw.get("cases") else None,
            "refineMeanMs":statistics.mean(s["elapsedMs"] for c in raw["cases"] for s in c["stages"] if s["stage"]=="refine") if raw.get("status")=="PASS" else None})
    baseline=rows[0]
    for row in rows:
        if row["status"]==baseline["status"]=="PASS":
            row["rssReductionPct"]=100*(1-row["sampledRssBytes"]/baseline["sampledRssBytes"])
            row["refineRegressionPct"]=100*(row["refineMeanMs"]/baseline["refineMeanMs"]-1)
    report={"scope":"ISOLATED_PUBLIC_SMOKE_PROFILE_SCREENING_NOT_FULL_PEAK_OR_STRESS",
            "sha":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "variant":a.variant,"profiles":rows,
            "status":"PASS" if baseline["status"]=="PASS" else "FAIL"}
    (a.output/"summary.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report),flush=True)
    if report["status"]!="PASS":raise SystemExit(1)

if __name__=="__main__":main()
