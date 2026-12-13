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
    a=p.parse_args();out=a.output.resolve();out.mkdir(parents=True,exist_ok=False)
    os_name=platform.system()
    if os_name not in ("Darwin","Windows"): p.error("Build on native macOS or Windows")
    if sys.version_info[:2]!=(3,12): p.error("Python 3.12 required")
    name="MLFactoryStudio"
    report={"scope":"UNSIGNED_BASE_RUNTIME_BUNDLE_NOT_INSTALLER","os":os_name,
            "machine":platform.machine(),"sha":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
            "status":"FAIL","optionalAIAndFFmpegBundled":False}
    try:
        args=[sys.executable,"-m","PyInstaller","--noconfirm","--clean","--onedir","--windowed",
              "--name",name,"--paths",str(ROOT),"--distpath",str(out/"dist"),
              "--workpath",str(out/"work"),"--specpath",str(out),
              "--collect-submodules","backend.studio",str(ROOT/"scripts"/"frozen_desktop_entry.py")]
        subprocess.run(args,cwd=ROOT,check=True)
        target=out/"dist"/(name+".app" if os_name=="Darwin" else name)
        exe=target/("Contents/MacOS/"+name if os_name=="Darwin" else name+".exe")
        smoke=out/"frozen-smoke.json"
        subprocess.run([str(exe),"--self-test",str(smoke)],cwd=out,
                       env=dict(os.environ,QT_QPA_PLATFORM="offscreen"),timeout=120,check=True)
        evidence=json.loads(smoke.read_text())
        assert evidence["status"]=="PASS" and evidence["frozen"] is True
        # Preserve macOS symlinks and executable mode with ditto; zip Windows directory.
        if os_name=="Darwin":
            archive=out/(name+"-macOS.zip")
            subprocess.run(["ditto","-c","-k","--sequesterRsrc","--keepParent",str(target),str(archive)],check=True)
        else:
            archive=Path(shutil.make_archive(str(out/(name+"-Windows")),"zip",target.parent,target.name))
        with archive.open("rb") as f: checksum=hashlib.file_digest(f,"sha256").hexdigest()
        (out/"SHA256SUMS").write_text(f"{checksum}  {archive.name}\n",encoding="utf-8")
        report.update(status="PASS",artifact=archive.name,sha256=checksum,frozenSmoke=evidence)
    except Exception as exc:
        report["error"]=str(exc)
        raise
    finally:
        (out/"report.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
        print(json.dumps(report),flush=True)

if __name__=="__main__": main()
