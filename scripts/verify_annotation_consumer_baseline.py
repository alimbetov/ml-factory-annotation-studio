"""Verify pinned Annotation Studio consumer baseline (stdlib only).
Run from checkout: python scripts/verify_annotation_consumer_baseline.py
This verifies source bytes and structural inventory, not runtime compatibility.
"""
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "docs/contracts/annotation-studio-consumer-baseline-r0.4-mlh915.json"

def require(condition, message):
    if not condition:
        raise SystemExit(message)

def read(path):
    return (ROOT / path).read_bytes()

def blob_sha(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()

def ops(doc):
    return {(method.upper(), path, op["operationId"]) for path, methods in doc["paths"].items() for method, op in methods.items()}

def main():
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    for item in lock["sourceFiles"] + lock.get("taxonomySourceFiles", []):
        raw = read(item["path"])
        require(len(raw) == item["bytes"] and blob_sha(raw) == item["gitBlobSha"], "Consumer baseline drift: " + item["path"])
    consumer = json.loads(read(lock["canonicalConsumerOpenApi"]))
    embedded_source = read(lock["embeddedPythonContract"]).decode("utf-8")
    marker = re.search(r"^_DOCUMENT = json.loads\((.*)\)$", embedded_source, re.M)
    require(marker is not None, "Missing embedded OpenAPI marker")
    embedded = json.loads(json.loads(marker.group(1)))
    require(consumer == embedded, "Embedded consumer OpenAPI drift")
    expected = {(r["method"], r["path"], r["operationId"]) for r in lock["operations"]}
    require(ops(consumer) == expected and len(expected) == 27, "Consumer operation inventory drift")
    require(sorted(consumer["components"]["schemas"]) == lock["dtoNames"] and len(lock["dtoNames"]) == 42, "Consumer DTO drift")
    for item in lock["targetReferenceBlobs"]:
        require(blob_sha(read(item["path"])) == item["gitBlobSha"], "Target design changed; regenerate/review comparison: " + item["path"])
    platform = json.loads(read(lock["platformCandidate"]))
    target = json.loads(read(lock["targetCandidate"]))
    require(expected <= ops(platform) and len(ops(platform)) == 79, "Platform operation preservation failed")
    require(len(ops(target)) == 31 and len(expected & ops(target)) == 22, "Target comparison drift")
    print("CONSUMER_BASELINE_STATIC PASS: 27 operations, 42 schemas, embedded parity, source locks, 79 platform candidates; actual LIVE OPEN")

if __name__ == "__main__":
    main()
