"""Regenerate embedded frozen-compatible contract from canonical OpenAPI JSON."""
import argparse
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
TARGET=ROOT/"desktop/api_contract.py"
SOURCE=ROOT/"docs/contracts/openapi-v1.json"

def render():
    doc=json.loads(SOURCE.read_text(encoding="utf-8"))
    # UTF-8 compact JSON embedded as an escaped Python string, no runtime file lookup.
    compact=json.dumps(doc,ensure_ascii=False,separators=(",",":"))
    replacement="_DOCUMENT = json.loads("+json.dumps(compact,ensure_ascii=False)+")"
    lines=TARGET.read_text(encoding="utf-8").splitlines(keepends=True)
    indices=[i for i,line in enumerate(lines) if line.startswith("_DOCUMENT = json.loads(")]
    if len(indices)!=1:raise ValueError("Embedded contract marker missing")
    lines[indices[0]]=replacement+"\n"
    return "".join(lines)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check",action="store_true")
    a=p.parse_args();value=render()
    if a.check:
        if TARGET.read_text(encoding="utf-8")!=value:raise SystemExit("Contract regeneration required")
    else:TARGET.write_text(value,encoding="utf-8")

if __name__=="__main__":main()
