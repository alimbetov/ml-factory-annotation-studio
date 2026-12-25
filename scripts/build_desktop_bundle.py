"""Build and smoke-test unsigned native one-directory desktop bundle on host OS."""
import argparse
import hashlib
import json
import os
import platform
from pathlib import Path
import shutil
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    p.add_argument("--onnx",action="store_true",help="Torch-free ONNX candidate bundle")
    p.add_argument("--qualification-input",type=Path,help="Approved local model packs and same-SHA Linux baseline")
    a=p.parse_args();out=a.output.resolve();out.mkdir(parents=True,exist_ok=False)
    os_name=platform.system()
    if os_name not in ("Darwin","Windows","Linux"): p.error("Build on native macOS, Windows or Linux")
    if sys.version_info[:2]!=(3,12): p.error("Python 3.12 required")
    name="MLFactoryStudioONNX" if a.onnx else "MLFactoryStudio"
    report={"scope":"UNSIGNED_BASE_RUNTIME_BUNDLE_NOT_INSTALLER","os":os_name,
            "machine":platform.machine(),"sha":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
            "status":"FAIL","optionalAIAndFFmpegBundled":False}
    if a.qualification_input and not a.onnx: p.error("Native AI qualification requires --onnx")
    report["onnxRuntimeBundled"]=a.onnx
    report["modelWeightsBundled"]=False
    report["ffmpegBundled"]=False
    try:
        args=[sys.executable,"-m","PyInstaller","--noconfirm","--clean","--onedir","--windowed",
              "--name",name,"--paths",str(ROOT),"--distpath",str(out/"dist"),
              "--workpath",str(out/"work"),"--specpath",str(out),
              "--collect-submodules","backend.studio",
              "--add-data",str(ROOT/"docs"/"qualification"/"keypoints-g0-face-hand-sources.json")+":docs/qualification",
              str(ROOT/"scripts"/"frozen_desktop_entry.py")]
        if a.onnx:
            import importlib.util
            if any(importlib.util.find_spec(n) is not None for n in ("torch","torchvision")):
                raise ValueError("ONNX build environment contains torch")
            args[-1:-1]=["--exclude-module","torch","--exclude-module","torchvision",
                         "--hidden-import","onnxruntime","--collect-all","onnxruntime",
                         "--hidden-import","cv2"]
        cache=out/"pyinstaller-cache"
        cache.mkdir(exist_ok=False)
        subprocess.run(args,cwd=ROOT,check=True,
                       env=dict(os.environ,PYINSTALLER_CONFIG_DIR=str(cache)))
        target=out/"dist"/(name+".app" if os_name=="Darwin" else name)
        relative_exe=("Contents/MacOS/"+name if os_name=="Darwin" else name+".exe" if os_name=="Windows" else name)
        exe=target/relative_exe
        smoke=out/"frozen-smoke.json"
        cmd=[str(exe),"--self-test",str(smoke),*(["--onnx"] if a.onnx else [])]
        if a.qualification_input:
            cmd.extend(["--qualification-input",str(a.qualification_input.resolve()),"--qualification-sha",report["sha"]])
        subprocess.run(cmd,cwd=out,env=dict(os.environ,QT_QPA_PLATFORM="offscreen"),
                       timeout=900 if a.qualification_input else 120,check=True)
        evidence=json.loads(smoke.read_text())
        assert evidence["status"]=="PASS" and evidence["frozen"] is True
        if a.onnx: assert evidence["torchAbsent"] and evidence["onnxCpuProvider"]
        if a.qualification_input:
            assert evidence["nativeInference"]["status"]=="PASS" and evidence["nativeInference"]["predictions"]==16
        report["nativeInferenceQualified"]=bool(a.qualification_input)
        report["uncompressedBundleBytes"]=sum(p.stat().st_size for p in target.rglob("*") if p.is_file() and not p.is_symlink())
        # Preserve macOS symlinks and executable mode with ditto; zip Windows directory.
        if os_name=="Darwin":
            archive=out/(name+"-macOS.zip")
            subprocess.run(["ditto","-c","-k","--sequesterRsrc","--keepParent",str(target),str(archive)],check=True)
        elif os_name=="Windows":
            archive=Path(shutil.make_archive(str(out/(name+"-Windows")),"zip",target.parent,target.name))
        else:
            # Preserve the executable bit and PyInstaller symlinks on Linux.
            archive=Path(shutil.make_archive(str(out/(name+"-Linux")),"gztar",target.parent,target.name))
        with archive.open("rb") as f: checksum=hashlib.file_digest(f,"sha256").hexdigest()
        (out/"SHA256SUMS").write_text(f"{checksum}  {archive.name}\n",encoding="utf-8")
        # Reopen the archive as an ordinary user would, on the same runner.
        # This is not a fresh physical machine or actual AI if no pack input.
        extracted=out/"extracted pilot"
        extracted.mkdir()
        if os_name=="Darwin":
            subprocess.run(["ditto","-x","-k",str(archive),str(extracted)],check=True)
        elif os_name=="Windows":
            shutil.unpack_archive(str(archive),str(extracted))
        else:
            import tarfile
            with tarfile.open(archive,"r:gz") as package:
                package.extractall(extracted,filter="data")
        installed=extracted/target.name
        installed_exe=installed/relative_exe
        extracted_smoke=out/"extracted-smoke.json"
        extracted_cmd=[str(installed_exe),"--self-test",str(extracted_smoke),*(["--onnx"] if a.onnx else [])]
        subprocess.run(extracted_cmd,cwd=extracted,env=dict(os.environ,QT_QPA_PLATFORM="offscreen"),
                       timeout=120,check=True)
        extracted_evidence=json.loads(extracted_smoke.read_text(encoding="utf-8"))
        assert extracted_evidence["status"]=="PASS" and extracted_evidence["frozen"]
        if a.onnx:assert extracted_evidence["torchAbsent"] and extracted_evidence["onnxCpuProvider"]
        report.update(status="PASS",artifact=archive.name,sha256=checksum,archiveBytes=archive.stat().st_size,
                      frozenSmoke=evidence,extractedStartup=extracted_evidence)
    except Exception as exc:
        report["error"]=str(exc)
        raise
    finally:
        (out/"report.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
        print(json.dumps(report),flush=True)

if __name__=="__main__": main()
