"""Sequential actual four-model benchmark, isolated children, no fake inference.
Structural preflight is required. Human review approval remains external.
"""
import argparse
import hashlib
import json
import platform
import subprocess
import sys
import time
from pathlib import Path

MODELS=("sam21-tiny","sam21-small","efficientsam-fp32","efficientsam-int8")


def run_suite(dataset,weights,output,threads,*,public_reference=False):
    import psutil
    output.mkdir(parents=True,exist_ok=False)
    sha=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
    flags=["--public-reference"] if public_reference else []
    report={"scope":"PUBLIC_EXTERNAL_MASK_BENCHMARK_NOT_DOMAIN_ACCEPTANCE" if public_reference else "FOUR_ACTUAL_MODELS_NOT_HUMAN_PRODUCTIVITY","sha":sha,
            "status":"FAIL","threads":threads,"platform":platform.platform(),"models":[]}
    try:
        manifest=hashlib.sha256((dataset/"manifest.json").read_bytes()).hexdigest()
        report["manifestSha256"]=manifest
        preflight=output/"preflight.json"
        result=subprocess.run([sys.executable,"-m","scripts.preflight_golden_reference",str(dataset),str(preflight),*flags])
        if result.returncode or not preflight.is_file():
            raise ValueError("Golden preflight failed")
        pre=json.loads(preflight.read_text(encoding="utf-8"))
        if pre.get("status")!="PASS" or pre.get("validated")!=50 or pre.get("manifestSha256")!=manifest or pre.get("sha")!=sha:
            raise ValueError("Golden preflight evidence mismatch")
        for model in MODELS:
            child_dir=output/model
            record={"model":model,"status":"FAIL"}
            report["models"].append(record)
            with (output/(model+".log")).open("wb") as log:
                with subprocess.Popen([sys.executable,"-m","scripts.qualify_ai_reference",model,str(dataset),
                                       str(weights),str(child_dir),"--threads",str(threads),*flags],stdout=log,stderr=subprocess.STDOUT) as child:
                    proc=psutil.Process(child.pid)
                    peak=0
                    while child.poll() is None:
                        try:
                            peak=max(peak,proc.memory_info().rss)
                        except (psutil.NoSuchProcess,psutil.AccessDenied):
                            pass
                        time.sleep(.05)
                    record.update(exitCode=child.returncode,sampledMainProcessPeakRssBytes=peak or None)
            path=child_dir/"report.json"
            if path.is_file():
                data=json.loads(path.read_text(encoding="utf-8"))
                identity=(data.get("sha")==sha and data.get("manifestSha256")==manifest
                          and data.get("model")==model and data.get("threads")==threads
                          and data.get("platform")==report["platform"])
                cases=data.get("cases",[])
                if public_reference:
                    expected={c["id"] for c in pre.get("cases",[])}
                    identity=identity and len(expected)==50 and {c.get("id") for c in cases}==expected
                    record["byTarget"]=data.get("byTarget")
                    identity=identity and isinstance(record["byTarget"],dict) and all(record["byTarget"].get(t,{}).get("cases")==n for t,n in (("LESION",32),("LEAF",18)))
                record.update(reportIdentityMatches=identity,summary=data.get("summary"),
                              proposedQualityCriteriaMet=data.get("proposedQualityCriteriaMet"),
                              runtimeVersion=data.get("runtimeVersion"),weightsSha256=data.get("weightsSha256"))
                if identity and child.returncode==0 and data.get("status")=="PASS" and len(cases)==50 and all(
                    c.get("status")=="PASS" and len(c.get("stages",[]))==6 for c in cases):
                    record["status"]="PASS"
        report["status"]="PASS" if len(report["models"])==4 and all(m["status"]=="PASS" for m in report["models"]) else "FAIL"
    except Exception as exc:
        report["error"]=str(exc)
    finally:
        (output/"suite.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("dataset",type=Path)
    p.add_argument("weights",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--threads",type=int,default=4)
    p.add_argument("--public-reference",action="store_true")
    a=p.parse_args()
    dataset,weights,output=a.dataset.resolve(),a.weights.resolve(),a.output.resolve()
    if not 1<=a.threads<=32 or output==dataset or dataset in output.parents or output==weights or weights in output.parents:
        p.error("Invalid threads or output overlaps input")
    if run_suite(dataset,weights,output,a.threads,public_reference=a.public_reference)["status"]!="PASS":
        raise SystemExit(1)


if __name__=="__main__":
    main()
