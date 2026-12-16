"""Read-only exact-tree storage dependency candidates and disposable BLOB baseline.

A lexical/AST inventory is evidence of scan coverage, not semantic completeness.
Never scans operator data unless explicitly given a closed standalone DB copy.
No source excerpts, object contents, names, IDs or local paths in reports.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import re
import sqlite3
import subprocess
import sys
import tempfile
import time

TOKENS = re.compile(
    r"\b(?:BLOB|source_blob|canonical_blob|frame_blob|archive_sha|archive|raw|payload|"
    r"blobopen|zeroblob|content_publications|mock_local_images|mock_local_videos|"
    r"semantic_outbox|semantic_mock_receipts|mock_submissions|mock_dataset_delivery|"
    r"mock_train_candidates|project_taxonomy_snapshots|authority_taxonomy_versions|"
    r"sqlite3|backup_workspace|restore_workspace|ContentStore|WorkspaceContent|"
    r"read_bytes|write_bytes|BytesIO|ZipFile|file_digest|SELECT\s+\*|"
    r"canonical_sha|source_sha|frame_sha)\b", re.IGNORECASE
)
# Known structured exceptions are NOT automatically admitted by this report.
HEAVY = {
    ("assets", "source_blob"), ("assets", "canonical_blob"),
    ("video_sources", "source_blob"), ("video_frames", "frame_blob"),
    ("mock_submissions", "archive"), ("semantic_outbox", "archive"),
    ("mock_local_images", "raw"), ("mock_local_videos", "raw"),
    ("semantic_mock_receipts", "archive"), ("mock_dataset_delivery", "archive"),
    ("mock_train_candidates", "image"),
}


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args])


def inspect_tree(root, ref):
    sha = git(root, "rev-parse", "--verify", ref + "^{commit}").decode().strip()
    records = git(root, "ls-tree", "-r", "-z", sha).split(b"\0")
    scanned, candidates, failures, counts = [], [], [], {}
    for record in records:
        if not record:
            continue
        header, raw_path = record.split(b"\t", 1)
        mode, kind, blob = header.decode("ascii").split()
        path = raw_path.decode("utf-8")
        if Path(path).suffix.lower() not in (".py", ".sql"):
            continue
        if kind != "blob" or mode == "120000":
            failures.append({"file": path, "reason": "nonregular source"})
            continue
        scope = path.split("/", 1)[0]
        try:
            source = git(root, "cat-file", "blob", blob).decode("utf-8-sig")
            funcs = []
            if path.endswith(".py"):
                node = ast.parse(source, filename=path)
                funcs = [n for n in ast.walk(node)
                         if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
            found = []
            for line_no, line in enumerate(source.splitlines(), 1):
                terms = sorted({m.group(0).lower() for m in TOKENS.finditer(line)})
                if terms:
                    enclosing = [n for n in funcs if n.lineno <= line_no <= n.end_lineno]
                    fn = min(enclosing, key=lambda n: n.end_lineno-n.lineno).name if enclosing else None
                    found.append({"line": line_no, "function": fn, "terms": terms})
            scanned.append({"file": path, "blob": blob, "scope": scope, "hits": len(found)})
            counts[scope] = counts.get(scope, 0) + 1
            if found:
                candidates.append({"file": path, "hits": found})
        except (UnicodeError, SyntaxError, subprocess.CalledProcessError) as exc:
            failures.append({"file": path, "reason": type(exc).__name__})
    return {
        "sha": sha, "scanStatus": "PASS" if not failures and scanned else "FAIL",
        "semanticClosure": "OPEN", "scope": "all committed .py and .sql files at exact SHA",
        "countsByRoot": counts, "filesScanned": len(scanned),
        "candidateFiles": len(candidates), "candidateLines": sum(len(x["hits"]) for x in candidates),
        "files": scanned, "candidates": candidates, "failures": failures,
    }


def quote(name):
    return '"' + name.replace('"', '""') + '"'


def measure_closed_copy(path):
    """Only standalone, closed SQLite copy; never initialize/checkpoint/VACUUM."""
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected ordinary closed SQLite copy")
    path = path.resolve()
    if any(Path(str(path)+suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
        raise ValueError("Sidecars present: obtain a closed SQLite backup first")
    before = path.stat()
    with path.open("rb") as stream:
        sha_before = hashlib.file_digest(stream, "sha256").hexdigest()
    db = sqlite3.connect(path.as_uri()+"?mode=ro&immutable=1", uri=True)
    try:
        db.execute("PRAGMA query_only=ON")
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("SQLite integrity failed")
        if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise ValueError("Foreign key violation")
        columns = []
        for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
            for _, column, declared, *_ in db.execute("PRAGMA table_info("+quote(table)+")"):
                if "BLOB" not in declared.upper() and (table, column) not in HEAVY:
                    continue
                q = quote(column)
                n, nonnull, blob_count, size, max_size = db.execute(
                    "SELECT count(*),count("+q+"),"
                    "coalesce(sum(typeof("+q+")='blob'),0),"
                    "coalesce(sum(CASE WHEN typeof("+q+")='blob' THEN length("+q+") ELSE 0 END),0),"
                    "coalesce(max(CASE WHEN typeof("+q+")='blob' THEN length("+q+") ELSE 0 END),0) FROM "+quote(table)
                ).fetchone()
                columns.append({"table": table, "column": column, "rows": n,
                                "nonNull": nonnull, "blobRows": blob_count,
                                "logicalBytes": size, "maxBytes": max_size,
                                "classification": "heavy_candidate" if (table,column) in HEAVY else "review"})
        report = {
            "scope": "CLOSED_SQLITE_COPY_ONLY", "dbBytes": before.st_size,
            "schemaVersion": db.execute("PRAGMA user_version").fetchone()[0],
            "pageSize": db.execute("PRAGMA page_size").fetchone()[0],
            "pageCount": db.execute("PRAGMA page_count").fetchone()[0],
            "freelistCount": db.execute("PRAGMA freelist_count").fetchone()[0],
            "columns": columns,
            "logicalBlobBytes": sum(x["logicalBytes"] for x in columns),
            "heavyCandidateBytes": sum(x["logicalBytes"] for x in columns if x["classification"]=="heavy_candidate"),
            "integrity": "PASS",
        }
    finally:
        db.close()
    with path.open("rb") as stream:
        sha_after = hashlib.file_digest(stream, "sha256").hexdigest()
    after = path.stat()
    if sha_before != sha_after or (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):
        raise ValueError("SQLite copy changed during measurement")
    if any(Path(str(path)+suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
        raise ValueError("SQLite copy no longer closed")
    report["readOnlyByteParity"] = "PASS"
    # Logical BLOB totals are contained in DB bytes, not additive disk usage.
    return report


def fixture_measurement():
    """Use actual existing Studio ingestion and backup, not invented schema."""
    from PIL import Image
    from backend.studio.service import Studio
    rng = random.Random(8271)
    with tempfile.TemporaryDirectory(prefix="mlf-storage-design-") as tmp:
        root = Path(tmp)
        source = root/"synthetic.png"
        imported = 0
        start = time.perf_counter()
        with Studio(root/"workspace") as studio:
            for i in range(32):
                # 16 distinct lossless RGB images, each imported twice.
                if i % 2 == 0:
                    Image.frombytes("RGB", (512,512), rng.randbytes(512*512*3)).save(source)
                studio.import_file(source)
                imported += 1
            studio.backup_workspace(root/"backup.sqlite3")
        report = measure_closed_copy(root/"backup.sqlite3")
        report.update(scope="ACTUAL_STUDIO_SYNTHETIC_PHOTO_BLOB_BACKUP",
                      imported=imported, uniqueInputFiles=16, imageShape=[512,512,3],
                      elapsedSeconds=time.perf_counter()-start,
                      limitations="Not operator data, video, MOCK authority, CAS benchmark or physical UAT")
        return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--db-copy", type=Path, help="Explicitly authorized closed standalone backup copy")
    p.add_argument("--fixture", action="store_true", help="Disposable actual Studio photo import")
    args = p.parse_args()
    if args.db_copy and args.fixture:
        p.error("Choose one measurement source")
    root = Path(__file__).resolve().parents[1]
    report = inspect_tree(root, "HEAD")
    report["environment"] = {"os": platform.system(), "python": platform.python_version(),
                             "sqlite": sqlite3.sqlite_version}
    report["trackedChanges"] = git(root, "status", "--porcelain", "--untracked-files=no").decode().splitlines()
    report["measurement"] = {"status": "OPEN"}
    try:
        if args.fixture:
            report["measurement"] = fixture_measurement()
        elif args.db_copy:
            report["measurement"] = measure_closed_copy(args.db_copy)
    except Exception as exc:
        # Avoid paths or user content in measurement errors.
        report["measurement"] = {"status": "FAIL", "errorType": type(exc).__name__}
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(report, out, ensure_ascii=False, indent=2)
        out.write("\n")
    print(json.dumps({k: report[k] for k in ("sha","scanStatus","semanticClosure","filesScanned","candidateFiles","candidateLines","measurement")}, ensure_ascii=False))
    return int(report["scanStatus"] != "PASS" or bool(report["trackedChanges"]) or
               report["measurement"].get("status") == "FAIL")


if __name__ == "__main__":
    sys.exit(main())
