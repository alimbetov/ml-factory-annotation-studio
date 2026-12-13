"""Actual bounded synthetic workspace benchmark and process-crash recovery.
Creates a new directory only. Never use an existing operator workspace.
Small synthetic images measure catalog scaling, not multi-GB production media.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import time
import statistics
import psutil
from PIL import Image,ImageDraw
from backend.studio.service import Studio
from backend.studio.db import transaction

def timed(fn):
    start=time.perf_counter();result=fn()
    return result,(time.perf_counter()-start)*1000

def sha(raw):return hashlib.sha256(raw).hexdigest()

def check(condition,msg):
    if not condition:raise RuntimeError(msg)

def metrics(values):
    ordered=sorted(values)
    return {"p50Ms":statistics.median(ordered),"p95Ms":ordered[(len(ordered)*95+99)//100-1]}

def tree_bytes(root):return sum(p.stat().st_size for p in root.rglob("*") if p.is_file() and not p.is_symlink())

def crash_child(workspace,identifier):
    # Deliberately terminate with an open SQLite write transaction in a
    # disposable fixture. Prior committed revision must survive; new revision must not.
    studio=Studio(workspace)
    studio.start_job_record("synthetic-crash","Synthetic crash recovery")
    with transaction(studio.db_path,write=True) as db:
        changed=db.execute("UPDATE assets SET name=? WHERE id=?",("UNCOMMITTED",identifier)).rowcount
        check(changed==1,"Crash fixture missing")
        os._exit(73)

def qualify(output,counts,side):
    output=Path(output).resolve();output.mkdir(parents=True,exist_ok=False)
    report={"scope":"ACTUAL_SYNTHETIC_SQLITE_CATALOG_AND_PROCESS_CRASH_NOT_PHYSICAL_UAT",
            "sha":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "trackedChanges":subprocess.check_output(["git","status","--porcelain","--untracked-files=no"],text=True).splitlines(),
            "imageSide":side,"stages":[],"status":"FAIL"}
    workspace=output/"workspace";fixture=output/"fixture.png";proc=psutil.Process()
    ids=[];import_ms=[]
    try:
        with Studio(workspace) as studio:
            for count in counts:
                start=time.perf_counter()
                while len(ids)<count:
                    i=len(ids)
                    image=Image.new("RGB",(side,side),(40,70,90))
                    ImageDraw.Draw(image).rectangle((8,8,side-9,side-9),fill=(170,130,80))
                    image.putpixel((0,0),(i&255,(i>>8)&255,(i>>16)&255))
                    image.save(fixture)
                    asset,elapsed=timed(lambda:studio.import_file(fixture))
                    ids.append(asset["id"]);import_ms.append(elapsed)
                    if i%10==0:
                        studio.save(asset["id"],0,[{"id":"object","categoryId":"class-1","points":[[8,8],[32,8],[32,32],[8,32]]}])
                listing,tlist=timed(studio.list_assets)
                by_id={x["id"]:x for x in listing}
                check(len(listing)==count+1 and len(by_id)==len(listing),"Catalog count mismatch (includes demo)")
                lookups=[]
                for identifier in ids[::max(1,count//20)]:
                    current,elapsed=timed(lambda:studio.get_asset(identifier))
                    check(current==by_id[identifier],"Catalog revision mismatch")
                    lookups.append(elapsed)
                report["stages"].append({"imported":count,"catalogCount":len(listing),
                    "stageSeconds":time.perf_counter()-start,"import":metrics(import_ms),"listMs":tlist,
                    "lookup":metrics(lookups),"workspaceBytes":tree_bytes(workspace),
                    "walBytes":(workspace/"studio.sqlite3-wal").stat().st_size if (workspace/"studio.sqlite3-wal").exists() else 0,
                    "sampledRssBytes":proc.memory_info().rss})
            from backend.studio.retention import WorkspaceRetention
            retention,retention_ms=timed(lambda:WorkspaceRetention(studio).report())
            check(retention["materials"]==counts[-1]+1 and retention["materialEligible"]==0,
                  "Retention must protect all MOCK materials")
            report["retentionDryRun"]={"materials":retention["materials"],"materialEligible":0,
                                      "scratchCandidates":len(retention["scratchCandidates"]),"elapsedMs":retention_ms,
                                      "referenceGraph":retention["referenceGraph"],"disk":retention["disk"]}
            identifier=ids[0]
            before=studio.get_asset(identifier);before_sha=sha(studio.get_image(identifier))
            _,backup_ms=timed(lambda:studio.backup_workspace(output/"backup.sqlite3"))
        child=subprocess.run([sys.executable,"-m","scripts.qualify_workspace_scale","--crash-child",str(workspace),identifier],timeout=60)
        check(child.returncode==73,"Expected actual child exit missing")
        with Studio(workspace) as reopened:
            check(reopened.get_asset(identifier)==before and sha(reopened.get_image(identifier))==before_sha,"Crash altered committed asset")
            check(reopened.interrupted_job_count()==1,"Interrupted job not marked")
            with transaction(reopened.db_path) as conn:
                check(conn.execute("PRAGMA integrity_check").fetchone()[0]=="ok","Workspace integrity failed")
                check(not conn.execute("PRAGMA foreign_key_check").fetchall(),"Foreign key violation")
        from backend.studio.workspace_restore import restore_workspace
        restore=output/"restored"
        with (output/"backup.sqlite3").open("rb") as stream:
            backup_sha=hashlib.file_digest(stream,"sha256").hexdigest()
        report["restoreEvidence"]=restore_workspace(output/"backup.sqlite3",restore,backup_sha)
        with Studio(restore) as restored:
            check(restored.get_asset(identifier)==before and sha(restored.get_image(identifier))==before_sha,"Backup restore mismatch")
            check(len(restored.list_assets())==counts[-1]+1,"Backup catalog mismatch")
        report.update(status="PASS",backupMs=backup_ms,backupBytes=(output/"backup.sqlite3").stat().st_size,
                      processCrashRecovery="PASS",restore="PASS",interruptedJobs=1)
    finally:
        (output/"report.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
        print(json.dumps(report),flush=True)
    return report

def main():
    if len(sys.argv)==4 and sys.argv[1]=="--crash-child":
        crash_child(Path(sys.argv[2]),sys.argv[3]);return
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path);p.add_argument("--counts",nargs="+",type=int,default=[100,1000,10000])
    p.add_argument("--side",type=int,default=128)
    a=p.parse_args()
    if sorted(set(a.counts))!=a.counts or not all(1<=n<=10000 for n in a.counts) or not 64<=a.side<=512:
        p.error("Invalid bounded workload")
    qualify(a.output,a.counts,a.side)

if __name__=="__main__":main()
