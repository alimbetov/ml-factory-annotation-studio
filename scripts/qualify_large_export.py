"""Real disk-backed legacy COCO export; synthetic repeated PNG, no sparse padding.
Linux only: kernel ru_maxrss high-water mark of a fresh export child. No
whole-process-tree claim. Large cases are explicit, use disposable directories.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import resource
import shutil
import subprocess
import sys
import time
import zipfile

from PIL import Image
from backend.studio.service import Studio
from backend.studio.db import transaction

GIB=1024**3
MIB=1024**2
def check(ok,message):
    if not ok:raise RuntimeError(message)

def child(root,destination,report_path,count):
    baseline=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024
    started=time.monotonic()
    with Studio(root) as studio:
        studio.export_to(destination)
    peak=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024
    export_seconds=time.monotonic()-started
    # Consumer phase is separate from the export peak.
    from pycocotools.coco import COCO
    with zipfile.ZipFile(destination) as archive:
        manifest=json.loads(archive.read("manifest.json"))
        checks={}
        for line in archive.read("checksums.sha256").decode("utf-8").splitlines():
            sha,name=line.split("  ",1)
            check(name not in checks,"Duplicate checksum entry")
            checks[name]=sha
        check(set(checks)==set(archive.namelist())-{"checksums.sha256"},"Checksum coverage mismatch")
        for name,expected in checks.items():
            with archive.open(name) as stream:
                check(hashlib.file_digest(stream,"sha256").hexdigest()==expected,"ZIP member SHA mismatch")
        files={x["path"]:x for x in manifest["files"]}
        check(set(files)==set(checks)-{"manifest.json"},"Manifest coverage mismatch")
        for name,item in files.items():
            check(item["sha256"]==checks[name] and item["sizeBytes"]==archive.getinfo(name).file_size,"Manifest mismatch")
        coco=COCO();coco.dataset=json.loads(archive.read("instances.json"));coco.createIndex()
        check(len(coco.imgs)==len(coco.anns)==count,"COCO count mismatch")
        for ann in coco.anns.values():
            check(ann["area"]>0 and ann["image_id"] in coco.imgs,"Invalid COCO annotation")
        for ann in (next(iter(coco.anns.values())),list(coco.anns.values())[-1]):
            check(int(coco.annToMask(ann).sum())==ann["area"],"COCO consumer area mismatch")
    result={"status":"PASS","images":count,"exportSeconds":export_seconds,
            "archiveBytes":destination.stat().st_size,"baselinePeakRssBytes":baseline,
            "exportPeakRssBytes":peak,"exportPeakIncrementBytes":max(0,peak-baseline),
            "measurement":"LINUX_RUSAGE_SELF_KERNEL_HIGH_WATER_BEFORE_CONSUMER",
            "consumer":"ALL_MEMBER_HASHES_AND_MANIFEST; COCO_COUNT_AND_FIRST_LAST_MASK"}
    Path(report_path).write_text(json.dumps(result,indent=2),encoding="utf-8")

def qualify(output,gib):
    output=Path(output).resolve()
    check(sys.platform=="linux","Linux peak RSS runner only")
    check(output.parent.is_dir() or output.parent.parent.is_dir(),"Missing output parent")
    # Enough for DB, ZIP, SQLite WAL and conservative headroom; refuse
    # insufficient capacity, never bypass runtime storage guards.
    ancestor=output.parent
    while not ancestor.exists():ancestor=ancestor.parent
    check(shutil.disk_usage(ancestor).free>=3*gib*GIB+2*GIB,"Insufficient free disk for requested stress")
    output.mkdir(parents=True,exist_ok=False)
    report={"status":"FAIL","scope":"ACTUAL_SYNTHETIC_REPEATED_PNG_DISK_BYTES_NOT_PRODUCTION_MEDIA",
            "sha":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "trackedChanges":subprocess.check_output(["git","status","--porcelain","--untracked-files=no"],text=True).splitlines(),
            "targetGiB":gib,"peakBudgetBytes":512*MIB if gib==1 else GIB}
    root=output/"workspace";fixture=output/"fixture.png";destination=output/"export.zip"
    try:
        # Incompressible real 1024x1024 RGB PNG, same material repeated.
        Image.frombytes("RGB",(1024,1024),random.Random(17).randbytes(3*1024**2)).save(fixture)
        obj={"id":"object","categoryId":"class-1","points":[[10,10],[50,10],[50,50],[10,50]]}
        count=0
        start=time.monotonic()
        with Studio(root) as studio:
            while True:
                with transaction(studio.db_path) as db:
                    logical=db.execute("PRAGMA page_count").fetchone()[0]*db.execute("PRAGMA page_size").fetchone()[0]
                if logical>=gib*GIB:break
                check(count<9999,"Asset limit exceeded before target")
                material=studio.import_file(fixture)
                draft=studio.save(material["id"],0,[obj])
                studio.approve_mock(material["id"],draft["revision"])
                count+=1
            with transaction(studio.db_path) as db:
                check(db.execute("PRAGMA quick_check").fetchone()[0]=="ok","Database integrity failure")
        actual=(root/"studio.sqlite3").stat().st_size
        check(actual>=gib*GIB,"Physical SQLite file below requested size")
        report.update(workspaceDbBytes=actual,approvedImages=count,buildSeconds=time.monotonic()-start,fixtureBytes=fixture.stat().st_size)
        subprocess.run([sys.executable,"-m","scripts.qualify_large_export","--child",str(root),str(destination),str(output/"child.json"),str(count)],check=True,timeout=5400)
        result=json.loads((output/"child.json").read_text(encoding="utf-8"))
        report["export"]=result
        check(result["status"]=="PASS" and result["exportPeakRssBytes"]<=report["peakBudgetBytes"],"Export peak RSS budget exceeded")
        report["status"]="PASS"
    except Exception as exc:
        report["error"]=str(exc);raise
    finally:
        (output/"report.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
        print(json.dumps(report),flush=True)

def main():
    if len(sys.argv)==6 and sys.argv[1]=="--child":
        child(Path(sys.argv[2]),Path(sys.argv[3]),Path(sys.argv[4]),int(sys.argv[5]));return
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path);p.add_argument("--gib",type=int,choices=(1,10,25),required=True)
    a=p.parse_args();qualify(a.output,a.gib)

if __name__=="__main__":main()
