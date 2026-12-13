"""Collect the exact installed Python build environment; not a full binary SBOM."""
import argparse
from importlib import metadata
import json
from pathlib import Path
import platform
import subprocess
import sys
import sysconfig
from urllib.parse import quote
import re

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False)
    components=[];licenses=[];seen=set()
    for d in sorted(metadata.distributions(),key=lambda d:d.metadata["Name"].lower()):
        name=d.metadata["Name"];version=d.version
        normalized=re.sub(r"[-_.]+","-",name).lower()
        if normalized in seen:raise ValueError("Duplicate distribution")
        seen.add(normalized)
        purl="pkg:pypi/"+quote(normalized,safe="")+"@"+quote(version,safe="")
        components.append({"type":"library","name":name,"version":version,"purl":purl,"bom-ref":purl})
        files=[str(f) for f in d.files or [] if any(k in f.name.lower() for k in ("license","licence","copying","notice"))]
        licenses.append({"name":name,"version":version,"licenseExpression":d.metadata.get("License-Expression"),
                         "declaredLicense":d.metadata.get("License"),"licenseFiles":files})
    sha=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
    bom={"bomFormat":"CycloneDX","specVersion":"1.5","version":1,
         "metadata":{"component":{"type":"application","name":"ml-factory-annotation-studio-build-environment","version":sha}},
         "components":components}
    report={"scope":"INSTALLED_PYTHON_BUILD_ENVIRONMENT_NOT_COMPLETE_FROZEN_BINARY_SBOM",
            "sha":sha,"platform":platform.platform(),"python":sys.version,"components":len(components),
            "licenses":licenses,"status":"INVENTORIED"}
    if {"torch","torchvision"}&seen:raise ValueError("Torch in ONNX build environment")
    for name,value in (("python-sbom.cdx.json",bom),("license-inventory.json",report)):
        (a.output/name).write_text(json.dumps(value,indent=2,ensure_ascii=True)+"\n",encoding="utf-8")
    (a.output/"site-packages.txt").write_text(sysconfig.get_path("purelib"),encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k!="licenses"}))

if __name__=="__main__":main()
