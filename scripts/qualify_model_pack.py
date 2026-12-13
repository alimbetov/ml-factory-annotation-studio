"""Actual registry-pinned model lifecycle; disposable destination, no redistribution."""
import argparse
import json
from pathlib import Path
import subprocess
from backend.studio.model_manager import install_weights,remove_weights,checkpoint_path,engine_spec
from backend.studio.segmentation_registry import verify_weights

def check(ok,message):
    if not ok:raise RuntimeError(message)

def qualify(model,source,output):
    output=Path(output).resolve();output.mkdir(parents=True,exist_ok=False)
    root=output/"models"
    spec=engine_spec(model)
    source=verify_weights(spec,source)
    target=checkpoint_path(model,root)
    report={"scope":"ACTUAL_PINNED_LOCAL_PACK_LIFECYCLE_NO_DISTRIBUTION",
            "sha":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "model":model,"manifestSha256":spec.weight_sha256,"checks":[],"status":"FAIL"}
    def passed(name):report["checks"].append({"check":name,"status":"PASS"})
    def reject(call,kind):
        try:call()
        except kind:return
        raise RuntimeError("Expected rejection")
    try:
        def cancelled():raise InterruptedError("synthetic cancellation")
        reject(lambda:install_weights(model,root,source=source,checkpoint=cancelled),InterruptedError)
        check(not target.exists() and not list(root.glob(".pack-staging-*")),"Cancelled install published")
        passed("cancel-before-publication")
        check(install_weights(model,root,source=source)==target,"Install target mismatch")
        check(verify_weights(spec,target)==target,"Installed graph verification failed")
        passed("install-and-verify")
        check(install_weights(model,root,source=source)==target,"Idempotent install failed")
        passed("idempotent-reinstall")
        graph=target/"decoder.onnx"
        # Deliberately corrupt only the disposable installed copy, not source.
        with graph.open("r+b") as f:
            first=f.read(1);f.seek(0);f.write(bytes([first[0]^1]))
        reject(lambda:verify_weights(spec,target),ValueError)
        reject(lambda:remove_weights(model,root),ValueError)
        reject(lambda:install_weights(model,root,source=source),ValueError)
        check(graph.is_file(),"Corrupt pack silently removed")
        passed("corrupt-pack-fail-closed")
        with graph.open("r+b") as f:f.write(first)
        check(verify_weights(spec,target)==target,"Restored test copy invalid")
        remove_weights(model,root)
        check(not target.exists() and not list(root.glob(".pack-retired-*")),"Removal incomplete")
        passed("verified-removal")
        check(install_weights(model,root,source=source)==target,"Reinstall failed")
        remove_weights(model,root)
        check(not target.exists(),"Final cleanup failed")
        passed("reinstall-and-cleanup")
        report["status"]="PASS"
    finally:
        (output/"report.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
        print(json.dumps(report),flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("model",choices=("sam21-tiny-onnx-fp32","sam21-small-onnx-fp32"))
    p.add_argument("source",type=Path);p.add_argument("output",type=Path)
    a=p.parse_args();qualify(a.model,a.source,a.output)

if __name__=="__main__":main()
