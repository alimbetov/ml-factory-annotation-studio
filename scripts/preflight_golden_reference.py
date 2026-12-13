"""Validate a complete independent golden dataset before loading any model.
Local only. Structural validation does not attest human independence or rights.
"""
import argparse
import json
import subprocess
import tempfile
from pathlib import Path

from backend.studio.service import Studio
from scripts.qualify_ai_reference import load_manifest,checked_path,reference,require,sha,GROUPS,PUBLIC_GROUPS


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("dataset",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--public-reference",action="store_true")
    a=p.parse_args()
    a.dataset=a.dataset.resolve()
    a.output=a.output.resolve()
    if a.output==a.dataset or a.dataset in a.output.parents:
        p.error("Report must be outside immutable input directory")
    if a.output.exists():
        p.error("Report already exists")
    report={"scope":"PUBLIC_REFERENCE_STRUCTURAL_PREFLIGHT" if a.public_reference else "STRUCTURAL_PREFLIGHT_NOT_INDEPENDENT_REVIEW",
            "sha":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "expected":50,"validated":0,"status":"FAIL","cases":[]}
    try:
        rows,report["manifestSha256"]=load_manifest(a.dataset,public_reference=a.public_reference)
        with tempfile.TemporaryDirectory(prefix="mlf-golden-preflight-") as temp:
            for row in rows:
                case={"id":row["id"],"group":row["group"],"status":"FAIL"}
                report["cases"].append(case)
                try:
                    path,_=checked_path(a.dataset/"images",row,"image","imageSha256")
                    with Studio(Path(temp)/row["id"]) as studio:
                        asset=studio.import_file(path)
                        identity,png=studio.segmentation_input(asset["id"])
                        require(identity.sha256==row["canonicalSha256"]==sha(png),
                                "Canonical checksum mismatch")
                        gt,points=reference(a.dataset,row,identity)
                        case.update(status="PASS",size=[identity.width,identity.height],
                                    referenceArea=int(gt.sum()),prompts=len(points))
                    report["validated"]+=1
                except Exception as exc:
                    case["error"]=str(exc)
        report["byGroup"]={group:sum(c["status"]=="PASS" and c["group"]==group
                                     for c in report["cases"]) for group in (PUBLIC_GROUPS if a.public_reference else GROUPS)}
        if a.public_reference:
            report["byTarget"]={t:sum(c["status"]=="PASS" and r["targetType"]==t for c,r in zip(report["cases"],rows)) for t in ("LESION","LEAF")}
        report["status"]="PASS" if report["validated"]==50 else "FAIL"
    except Exception as exc:
        report["error"]=str(exc)
    finally:
        with a.output.open("x",encoding="utf-8") as f:
            json.dump(report,f,indent=2,allow_nan=False)
            f.write("\n")
        print(json.dumps({k:v for k,v in report.items() if k!="cases"}),flush=True)
    if report["status"]!="PASS":
        raise SystemExit(1)


if __name__=="__main__":
    main()
