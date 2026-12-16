"""Verify inventory artifacts; scan coverage is not semantic admission."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

from scripts.check_storage_qualification import require, unique, invalid_constant


def validate(report,sha,run,expected_tree):
    require(report["sha"]==sha and report["run"]==run and report["trackedChanges"]==[],
            "Inventory provenance")
    require(report["scanStatus"]=="PASS" and not report["failures"] and
            report["semanticClosure"]=="OPEN","Inventory scope")
    files=report["files"]
    names={r["file"]:r["blob"] for r in files}
    require(len(names)==len(files)==report["filesScanned"] and len(files)>0,"File count")
    require(names==expected_tree,"Committed tree identity")
    inv=report["accessInventory"]
    seen=set()
    kinds={}
    for f in inv["files"]:
        require(f["file"] not in seen and names.get(f["file"])==f["blob"],"File identity")
        seen.add(f["file"])
        sites=set()
        for row in f["sites"]:
            key=(row["line"],row["column"],row["endLine"],row["endColumn"],row["kind"],row["name"])
            require(key not in sites and row["disposition"]=="REVIEW_REQUIRED","Site identity")
            sites.add(key)
            kinds[row["kind"]]=kinds.get(row["kind"],0)+1
    require(kinds==inv["countsByKind"] and sum(kinds.values())==inv["sites"] and inv["sites"]>0,
            "Site counts")
    return names


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    sha=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
    require(sha==os.environ["GITHUB_SHA"] and not subprocess.check_output(
        ["git","status","--porcelain","--untracked-files=no"],text=True).strip(),"Exact SHA")
    run={k:os.environ[e] for k,e in (("runId","GITHUB_RUN_ID"),("attempt","GITHUB_RUN_ATTEMPT"),("job","GITHUB_JOB"))}
    expected_tree={}
    for entry in subprocess.check_output(["git","ls-tree","-r","-z",sha]).split(b"\0"):
        if not entry:continue
        header,raw_path=entry.split(b"\t",1)
        mode,kind,blob=header.decode("ascii").split()
        path=raw_path.decode("utf-8")
        if Path(path).suffix.lower() not in (".py",".sql"):continue
        require(kind=="blob" and mode!="120000","Nonregular committed source")
        expected_tree[path]=blob
    artifacts={}
    prior=None
    prior_access=None
    for name in ("storage-design-evidence.json","storage-exchange-evidence.json"):
        raw=Path(name).read_bytes()
        report=json.loads(raw,object_pairs_hook=unique,parse_constant=invalid_constant)
        names=validate(report,sha,run,expected_tree)
        if prior is not None:
            require(names==prior and report["accessInventory"]==prior_access,"Scan evidence mismatch")
        prior=names
        prior_access=report["accessInventory"]
        measurement=report["measurement"]
        if name=="storage-design-evidence.json":
            require(measurement["scope"]=="ACTUAL_STUDIO_SYNTHETIC_PHOTO_BLOB_BACKUP"
                    and measurement["integrity"]==measurement["readOnlyByteParity"]=="PASS"
                    and measurement["imported"]==32,"Photo baseline")
        else:
            require(measurement["status"]=="PASS" and measurement["scope"]==
                    "ACTUAL_SYNTHETIC_PHOTO_VIDEO_MOCK_EXCHANGE_BLOB_BASELINE"
                    and set(measurement["databases"])=={"photoWorkspace","photoAuthority","videoWorkspace","videoAuthority"}
                    and all(x["integrity"]==x["readOnlyByteParity"]=="PASS" for x in measurement["databases"].values())
                    and all(measurement[k] is True for k in ("photoArchiveVerified","videoArchiveVerified",
                        "receiptReplayVerified","videoIndependentReview")),"Exchange baseline")
        artifacts[name]={"sha256":hashlib.sha256(raw).hexdigest(),"files":len(names),
                         "sites":report["accessInventory"]["sites"]}
    with a.output.open("x",encoding="utf-8") as out:
        json.dump({"sha":sha,"run":run,"status":"PASS","semanticClosure":"OPEN",
                   "artifacts":artifacts},out,indent=2)
    print("EXACT INVENTORY EVIDENCE PASS; SEMANTIC CLOSURE OPEN",sha)


if __name__=="__main__":
    main()
