"""Exact-SHA visual qualification: combine native-scale and simulated HiDPI reports.
Does not imply physical display or human UAT.
"""
import argparse
import json
import subprocess
from pathlib import Path

SIZES=((1280,800),(1440,900),(1920,1080),(2560,1440))
EXPECTED={(size,theme,focus) for size in SIZES for theme in ("dark","light")
          for focus in (False,True)}


def validate_report(report,sha,dpr):
    if report.get("sha")!=sha or report.get("trackedChanges")!=[]:
        raise ValueError("Report is not clean exact-SHA evidence")
    rows=report["visual"]
    keys=[(tuple(r["requested"]),r["theme"],r["focus"]) for r in rows]
    if len(keys)!=16 or set(keys)!=EXPECTED:
        raise ValueError("Missing or duplicate visual scenarios")
    result=[]
    for row in rows:
        target=.90 if row["focus"] else .60
        w,h=row["canvas"]
        cw,ch=row["editorClient"]
        ratio=w*h/(cw*ch) if cw>0 and ch>0 else 0
        passed=(row["actual"]==row["requested"] and row["dpr"]==dpr and
                row["targetRatio"]==target and ratio>=target and
                not row["clippedControls"] and not row["missingGlyphs"] and
                row["criteriaMet"] is True)
        result.append({"size":row["requested"],"theme":row["theme"],"focus":row["focus"],
                       "dpr":row["dpr"],"canvasRatio":ratio,"target":target,"pass":passed})
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("normal",type=Path)
    p.add_argument("hidpi",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--strict",action="store_true")
    a=p.parse_args()
    sha=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
    report={"sha":sha,"scope":"QT_OFFSCREEN_NOT_PHYSICAL_UAT","status":"FAIL",
            "expected":32,"passed":0,"rows":[]}
    try:
        for path,dpr in ((a.normal,1),(a.hidpi,2)):
            data=json.loads(path.read_text(encoding="utf-8"))
            if data.get("status")!="PASS":
                raise ValueError("Underlying engineering capture did not complete")
            report["rows"].extend(validate_report(data,sha,dpr))
        report["passed"]=sum(r["pass"] for r in report["rows"])
        report["failed"]=32-report["passed"]
        report["status"]="PASS" if report["passed"]==32 else "FAIL"
    except (ValueError,KeyError,OSError,TypeError) as exc:
        report["error"]=str(exc)
    a.output.write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k!="rows"}),flush=True)
    if a.strict and report["status"]!="PASS":
        raise SystemExit(1)


if __name__=="__main__":
    main()
