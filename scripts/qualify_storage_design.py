"""Read-only exact-tree storage dependency candidates and disposable BLOB baseline.

A lexical/AST inventory is evidence of scan coverage, not semantic completeness.
Never scans operator data unless explicitly given a closed standalone DB copy.
No source excerpts, object contents, names, IDs or local paths in reports.
"""
from __future__ import annotations

import argparse
import ast
from contextlib import closing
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
    r"cv2d_policy_versions|cv2d_revision_drafts|evidence_sha|policies_sha|provenance_sha|"
    r"sqlite3|backup_workspace|restore_workspace|ContentStore|WorkspaceContent|"
    r"read_bytes|write_bytes|BytesIO|ZipFile|file_digest|SELECT\s+\*|"
    r"canonical_sha|source_sha|frame_sha|annotation_revisions|objects_json|"
    r"revision_taxonomy|semantic_revision_bindings|mask_operation_events|"
    r"geometryType|maskRle|pixelCoverage|objectCoverage|negativeConfirmed|"
    r"revisionContentSha256|geometryIntent|geometry_intent_evidence|iste_revision_evidence|isteEvidenceSha256|"
    r"geometryIntentSha256|intentProfileChecks|canonicalObjectSha256|sourceTool)\b", re.IGNORECASE
)
# Known structured exceptions are NOT automatically admitted by this report.
HEAVY = {
    ("assets", "source_blob"), ("assets", "canonical_blob"),
    ("video_sources", "source_blob"), ("video_frames", "frame_blob"),
    ("mock_submissions", "archive"), ("semantic_outbox", "archive"),
    ("mock_local_images", "raw"), ("mock_local_videos", "raw"),
    ("semantic_mock_receipts", "archive"), ("mock_dataset_delivery", "archive"),
    ("mock_train_candidates", "image"), ("team_sources", "raw"),
}


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args])


# Additional AST evidence, deliberately conservative: an unresolved receiver
# or dynamic SQL remains a review candidate, never a confirmed consumer.
ACCESS_CALLS = {
    "connect":"DB_OPEN", "transaction":"DB_TRANSACTION",
    "execute":"SQL", "executemany":"SQL", "executescript":"SQL",
    "blobopen":"BLOB_HANDLE", "backup":"DB_BACKUP",
    "read_bytes":"FILE_READ", "write_bytes":"FILE_WRITE", "open":"FILE_OPEN",
    "unlink":"FILE_DELETE", "rename":"FILE_PUBLISH", "replace":"FILE_PUBLISH",
    "link":"FILE_PUBLISH", "copyfile":"FILE_COPY", "copy2":"FILE_COPY",
    "put_stream":"CAS_WRITE", "copy_verified":"CAS_COPY", "path_for":"CAS_PATH",
    "get_image":"INDIRECT_IMAGE_READ", "segmentation_input":"INDIRECT_AI_READ",
    "source_bytes":"INDIRECT_SOURCE_READ", "raw_bytes":"INDIRECT_SOURCE_READ",
    "backup_workspace":"INDIRECT_BACKUP", "restore_workspace":"INDIRECT_RESTORE",
    "mirror_workspace":"INDIRECT_MIRROR", "publish_new":"FILE_PUBLISH",
    "_publish_no_replace":"FILE_PUBLISH", "publish":"PUBLICATION_CANDIDATE",
    "put":"AMBIGUOUS_PUT", "read":"AMBIGUOUS_READ", "verify":"AMBIGUOUS_VERIFY",
    "write":"AMBIGUOUS_WRITE", "getattr":"DYNAMIC_ATTRIBUTE_CANDIDATE",
}
ROLE_KEYS = {column for _,column in HEAVY} | {
    "source_sha","canonical_sha","frame_sha","archive_sha","image_sha",
    "summary_sha","payload","summary","manifest","metadata","metadata_sha","manifest_sha",
    "evidence","evidence_sha","policies","policies_sha","provenance","provenance_sha",
    "snapshot_hash","sha","size","source_size","canonical_size",
    "frame_size","archive_size","image_size","size_bytes",
}


# Existing exact-tree inventory also supplies ENG.R1.1 candidates.
# Names are intentionally conservative hints, not a resolved call graph.
GEOMETRY_CALLS = {
    "save_runtime_geometry_draft":"GEOMETRY_REVISION_WRITE_CANDIDATE",
    "save_runtime_semantic_draft":"GEOMETRY_REVISION_WRITE_CANDIDATE",
    "runtime_geometry_state":"GEOMETRY_REVISION_READ_CANDIDATE",
    "verify_geometry_intent_lifecycle":"GEOMETRY_EVIDENCE_CANDIDATE",
    "verify_geometry_intent_schema":"GEOMETRY_EVIDENCE_CANDIDATE",
    "require_geometry_intent_anchor":"GEOMETRY_EVIDENCE_CANDIDATE",
    "derived_authority_proof":"GEOMETRY_CONTEXT_CANDIDATE",
    "verify_derived_authority_proof":"GEOMETRY_CONTEXT_CANDIDATE",
    "derived_background_confirmed":"GEOMETRY_EVIDENCE_CANDIDATE",
    "verify_derived_background_proof":"GEOMETRY_EVIDENCE_CANDIDATE",
    "_commit_draft":"GEOMETRY_EDITOR_CANDIDATE",
    "_history_state":"GEOMETRY_HISTORY_CANDIDATE",
    "_history_transfer":"GEOMETRY_HISTORY_CANDIDATE",
    "_history_preflight":"GEOMETRY_HISTORY_CANDIDATE",
    "_read_geometry_state":"GEOMETRY_CONTEXT_CANDIDATE",
    "_complete_intent_claims":"GEOMETRY_EVIDENCE_CANDIDATE",
    "_versioned_saved_mutation":"GEOMETRY_REVISION_WRITE_CANDIDATE",
    "_versioned_semantic_available":"GEOMETRY_CONTEXT_CANDIDATE",
    "_intent_source_eligible":"GEOMETRY_CONTEXT_CANDIDATE",
    "_preview_derived":"GEOMETRY_PREVIEW_CANDIDATE",
    "_current_derived_view":"GEOMETRY_PREVIEW_CANDIDATE",
    "_queue_derived_overlay":"GEOMETRY_CONTEXT_CANDIDATE",
    "_check_derived_authority":"GEOMETRY_CONTEXT_CANDIDATE",
    "_box_press":"GEOMETRY_EDITOR_CANDIDATE",
    "_box_move":"GEOMETRY_EDITOR_CANDIDATE",
    "_box_release":"GEOMETRY_EDITOR_CANDIDATE",
    "ellipse_candidate":"GEOMETRY_CONVERSION_CANDIDATE",
    "lasso_candidate":"GEOMETRY_CONVERSION_CANDIDATE",
    "semantic_draft_view":"GEOMETRY_CONVERSION_CANDIDATE",
    "rectangle_bounds":"GEOMETRY_CONVERSION_CANDIDATE",
    "rectangle_edit":"GEOMETRY_CONVERSION_CANDIDATE",
    "manual_obb_frame":"GEOMETRY_CONVERSION_CANDIDATE",
    "manual_obb_edit":"GEOMETRY_CONVERSION_CANDIDATE",
    "_insert_revision":"GEOMETRY_REVISION_WRITE_CANDIDATE",
    "_save_draft_in_transaction":"GEOMETRY_REVISION_WRITE_CANDIDATE",
    "_save_geometry_intent_candidate":"GEOMETRY_REVISION_WRITE_CANDIDATE",
    "_insert_task_evidence":"GEOMETRY_EVIDENCE_CANDIDATE",
    "_write_intent_candidate":"GEOMETRY_EVIDENCE_CANDIDATE",
    "_read_intent_candidate":"GEOMETRY_EVIDENCE_CANDIDATE",
    "_ensure_intent_candidate_table":"GEOMETRY_EVIDENCE_CANDIDATE",
    "_intent_candidate_context":"GEOMETRY_CONTEXT_CANDIDATE",
    "_intent_candidate_boundary":"GEOMETRY_CONTEXT_CANDIDATE",
    "build_geometry_intent":"GEOMETRY_EVIDENCE_CANDIDATE",
    "verify_geometry_intent":"GEOMETRY_EVIDENCE_CANDIDATE",
    "check_geometry_intent_profiles":"GEOMETRY_EVIDENCE_CANDIDATE",
    "_intent_profile_checks":"GEOMETRY_EVIDENCE_CANDIDATE",
    "edit_vertices":"GEOMETRY_EDITOR_CANDIDATE",
    "insert_all_midpoints":"GEOMETRY_EDITOR_CANDIDATE",
    "insert_vertex":"GEOMETRY_EDITOR_CANDIDATE",
    "postprocess_mask":"GEOMETRY_EDITOR_CANDIDATE",
    "separate_instances":"GEOMETRY_EDITOR_CANDIDATE",
    "reclassify_object":"GEOMETRY_EDITOR_CANDIDATE",
    "cancel_geometry_gesture":"GEOMETRY_CONTEXT_CANDIDATE",
    "_install_asset_image":"GEOMETRY_CONTEXT_CANDIDATE",
    "reset_material_context":"GEOMETRY_CONTEXT_CANDIDATE",
    "on_canvas_changed":"GEOMETRY_CONTEXT_CANDIDATE",
    "history_action":"GEOMETRY_HISTORY_CANDIDATE",
    "save_task_draft":"GEOMETRY_REVISION_WRITE_CANDIDATE",
    "set_semantic_attributes":"GEOMETRY_REVISION_WRITE_CANDIDATE",
    "bind_project_taxonomy":"GEOMETRY_REVISION_WRITE_CANDIDATE",
    "set_material_categories":"GEOMETRY_REVISION_WRITE_CANDIDATE",
    "rebind_project_taxonomy":"GEOMETRY_REVISION_WRITE_CANDIDATE",
    "accept_proposal":"GEOMETRY_REVISION_WRITE_CANDIDATE",
    "mark_negative":"GEOMETRY_REVISION_WRITE_CANDIDATE",
    "approve_mock":"GEOMETRY_REVISION_WRITE_CANDIDATE",
    "augment_parameterized":"GEOMETRY_REVISION_WRITE_CANDIDATE",
    "augment_rotation_profile":"GEOMETRY_REVISION_WRITE_CANDIDATE",
    "augment_batch":"GEOMETRY_REVISION_WRITE_CANDIDATE",
    "commit_coco_import":"GEOMETRY_REVISION_WRITE_CANDIDATE",
    "rework":"GEOMETRY_REVISION_WRITE_CANDIDATE",
    "save":"AMBIGUOUS_GEOMETRY_SAVE",
    "latest_revision":"GEOMETRY_REVISION_READ_CANDIDATE",
    "revision_binding":"GEOMETRY_REVISION_READ_CANDIDATE",
    "read_current_task_draft":"GEOMETRY_REVISION_READ_CANDIDATE",
    "get_asset":"GEOMETRY_REVISION_READ_CANDIDATE",
    "validate_objects":"GEOMETRY_VALIDATION_CANDIDATE",
    "coco_stats":"GEOMETRY_CONVERSION_CANDIDATE",
    "aabb_views":"GEOMETRY_CONVERSION_CANDIDATE",
    "oriented_box":"GEOMETRY_CONVERSION_CANDIDATE",
    "semantic_mask":"GEOMETRY_CONVERSION_CANDIDATE",
    "geometry_wire":"GEOMETRY_CONVERSION_CANDIDATE",
    "geometry_local":"GEOMETRY_CONVERSION_CANDIDATE",
    "build_evidence":"GEOMETRY_EVIDENCE_CANDIDATE",
    "build_evidence_set":"GEOMETRY_EVIDENCE_CANDIDATE",
    "verify_evidence":"GEOMETRY_EVIDENCE_CANDIDATE",
    "verify_evidence_set":"GEOMETRY_EVIDENCE_CANDIDATE",
    "preview_tasks":"GEOMETRY_PREVIEW_CANDIDATE",
    "preview_task":"GEOMETRY_PREVIEW_CANDIDATE",
    "stage_cv2d":"GEOMETRY_EXPORT_CANDIDATE",
    "export_semantic_revision":"GEOMETRY_EXPORT_CANDIDATE",
    "collect_snapshot":"GEOMETRY_EXPORT_CANDIDATE",
    "finish_polygon":"GEOMETRY_EDITOR_CANDIDATE",
    "paint_stroke":"GEOMETRY_EDITOR_CANDIDATE",
    "insert_edge_midpoint":"GEOMETRY_EDITOR_CANDIDATE",
    "delete_vertex":"GEOMETRY_EDITOR_CANDIDATE",
    "move_vertex":"GEOMETRY_EDITOR_CANDIDATE",
    "remove_object":"GEOMETRY_EDITOR_CANDIDATE",
    "_remember":"GEOMETRY_HISTORY_CANDIDATE",
    "undo":"GEOMETRY_HISTORY_CANDIDATE",
    "redo":"GEOMETRY_HISTORY_CANDIDATE",
    "load_asset":"GEOMETRY_CONTEXT_CANDIDATE",
    "reload_published_asset":"GEOMETRY_CONTEXT_CANDIDATE",
    "saved_target_current":"GEOMETRY_CONTEXT_CANDIDATE",
    "saved_modal_current":"GEOMETRY_CONTEXT_CANDIDATE",
    "has_unfinished_geometry":"GEOMETRY_CONTEXT_CANDIDATE",
    "pointer_capture_active":"GEOMETRY_CONTEXT_CANDIDATE",
}
GEOMETRY_KEYS = {
    "objects_json","objects","points","geometryType","maskRle","categoryId",
    "annotationRevision","revisionContentSha256","pixelCoverage","objectCoverage",
    "negativeConfirmed","imageDisposition","geometryIntent","taxonomySha256",
    "geometryIntentSha256","intentProfileChecks","canonicalObjectSha256",
    "intent","sourceTool","policySha256s","authorityProof","backgroundProof",
    "excludedObjectIds","trainingEligible","reviewVerified",
}
GEOMETRY_STATE = {
    "objects","pending","undo_stack","redo_stack","_undo","_redo","_pending_redo",
    "mask_operation","dirty","_ai_epoch","tool_mode","asset",
    "stroke","_vertex_drag","_drag_preview","translation","translation_preview",
    "locked_objects","hidden_objects","selected_object_id",
    "geometry_intent","saved_geometry_intent","saved_intent_present","intent_enabled",
    "_box_gesture","_box_preview","_derived_view","_derived_refresh_pending",
}


def access_candidates(node):
    """Locate syntactic access sites, including nested functions and row aliases.

    Receiver type, dynamically constructed SQL, caller authority and transitive
    dependencies still need human review. Do not emit expressions or SQL text.
    """
    scopes = []
    for item in ast.walk(node):
        if isinstance(item,(ast.ClassDef,ast.FunctionDef,ast.AsyncFunctionDef)):
            scopes.append(item)
    hits = []
    # Keep imported aliases as candidates even if a local symbol shadows them.
    aliases = {}
    direct_callees = set()
    dict_keys = set()
    for item in ast.walk(node):
        if isinstance(item,ast.ImportFrom):
            for alias in item.names:
                if alias.name in GEOMETRY_CALLS:
                    aliases.setdefault(alias.asname or alias.name,set()).add(alias.name)
        elif isinstance(item,ast.Call):
            direct_callees.add(id(item.func))
        elif isinstance(item,ast.Dict):
            dict_keys.update(id(key) for key in item.keys
                             if isinstance(key,ast.Constant) and isinstance(key.value,str))

    def state_receiver(item):
        # Only a syntactic state-name hint. Follow nested indexing/attributes
        # such as canvas.objects[i]["points"], never infer the receiver type.
        while isinstance(item,(ast.Subscript,ast.Attribute)):
            if isinstance(item,ast.Attribute) and item.attr in GEOMETRY_STATE:
                return item.attr
            item=item.value
        return None

    def geometry_name(name):
        if name in GEOMETRY_CALLS:
            return name
        candidates=aliases.get(name,set())
        return next(iter(candidates)) if len(candidates)==1 else None

    for item in ast.walk(node):
        kind = name = None
        sql_form = None
        if isinstance(item,ast.Call):
            f = item.func
            name = f.attr if isinstance(f,ast.Attribute) else f.id if isinstance(f,ast.Name) else None
            kind = ACCESS_CALLS.get(name)
            target=geometry_name(name)
            if kind is None and target is not None:
                kind=GEOMETRY_CALLS[target]
            if kind is None and isinstance(f,ast.Attribute) and name in (
                    "append","extend","insert","remove","pop","clear","sort","reverse","update",
                    "add","discard","difference_update","symmetric_difference_update","setdefault"):
                state=state_receiver(f.value)
                if state is not None:
                    kind,name="GEOMETRY_STATE_MUTATION_CANDIDATE",state
            if isinstance(f,ast.Attribute) and name in ("put","read","verify"):
                receiver=f.value
                # Naming is a hint, not receiver type resolution.
                if ((isinstance(receiver,ast.Name) and receiver.id in ("store","content_store"))
                    or (isinstance(receiver,ast.Attribute) and receiver.attr in ("store","content_store"))):
                    kind={"put":"CAS_WRITE_CANDIDATE","read":"CAS_READ_CANDIDATE",
                          "verify":"CAS_VERIFY_CANDIDATE"}[name]
            if kind=="SQL":
                arg = item.args[0] if item.args else None
                sql_form = "LITERAL" if isinstance(arg,ast.Constant) and isinstance(arg.value,str) else "DYNAMIC_OR_UNRESOLVED"
            if kind!="GEOMETRY_STATE_MUTATION_CANDIDATE" and name in ("get","pop") and item.args and isinstance(item.args[0],ast.Constant) and isinstance(item.args[0].value,str):
                key=item.args[0].value
                if key in ROLE_KEYS:
                    kind,name="ROLE_KEY",key
                elif key in GEOMETRY_KEYS:
                    kind,name="GEOMETRY_KEY_CANDIDATE",key
        elif isinstance(item,ast.Subscript) and isinstance(item.ctx,(ast.Store,ast.Del)) and state_receiver(item) is not None:
            kind,name="GEOMETRY_STATE_MUTATION_CANDIDATE",state_receiver(item)
        elif isinstance(item,ast.Subscript) and isinstance(item.slice,ast.Constant):
            key=item.slice.value
            if isinstance(key,str):
                if key in ROLE_KEYS:
                    kind,name="ROLE_KEY",key
                elif key in GEOMETRY_KEYS:
                    kind,name="GEOMETRY_KEY_CANDIDATE",key
        elif isinstance(item,ast.Constant) and id(item) in dict_keys and item.value in GEOMETRY_KEYS:
            kind,name="GEOMETRY_KEY_CANDIDATE",item.value
        elif isinstance(item,ast.Attribute) and isinstance(item.ctx,(ast.Store,ast.Del)) and item.attr in GEOMETRY_STATE:
            kind,name="GEOMETRY_STATE_MUTATION_CANDIDATE",item.attr
        elif isinstance(item,(ast.Name,ast.Attribute)) and isinstance(item.ctx,ast.Load) and id(item) not in direct_callees:
            name=item.attr if isinstance(item,ast.Attribute) else item.id
            if geometry_name(name) is not None:
                kind="GEOMETRY_REFERENCE_CANDIDATE"
        if kind is None:
            continue
        enclosing=[s for s in scopes if s.lineno<=item.lineno<=s.end_lineno and
                   (s.lineno,s.col_offset)<(item.lineno,item.col_offset)]
        enclosing.sort(key=lambda s:(s.lineno,s.col_offset,-s.end_lineno))
        row={"line":item.lineno,"column":item.col_offset,
             "endLine":item.end_lineno,"endColumn":item.end_col_offset,
             "symbol":".".join(s.name for s in enclosing) or "<module>",
             "kind":kind,"name":name,"disposition":"REVIEW_REQUIRED",
             "receiverResolution":"UNRESOLVED" if isinstance(item,(ast.Call,ast.Name,ast.Attribute)) else "ROLE_KEY_ONLY"}
        if sql_form is not None:
            row["sqlForm"]=sql_form
        hits.append(row)
    return sorted(hits,key=lambda r:(r["line"],r["column"],r["endLine"],r["endColumn"],r["kind"],r["name"]))


def inspect_tree(root, ref):
    sha = git(root, "rev-parse", "--verify", ref + "^{commit}").decode().strip()
    records = git(root, "ls-tree", "-r", "-z", sha).split(b"\0")
    scanned, candidates, failures, counts = [], [], [], {}
    access_files, access_counts = [], {}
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
            accesses = []
            if Path(path).suffix.lower()==".py":
                node = ast.parse(source, filename=path)
                accesses = access_candidates(node)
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
            if accesses:
                access_files.append({"file":path,"blob":blob,"scope":scope,"sites":accesses})
                for site in accesses:
                    kind=site["kind"]
                    access_counts[kind]=access_counts.get(kind,0)+1
        except (UnicodeError, SyntaxError, subprocess.CalledProcessError) as exc:
            failures.append({"file": path, "reason": type(exc).__name__})
    return {
        "sha": sha, "scanStatus": "PASS" if not failures and scanned else "FAIL",
        "semanticClosure": "OPEN", "scope": "all committed .py and .sql files at exact SHA",
        "countsByRoot": counts, "filesScanned": len(scanned),
        "candidateFiles": len(candidates), "candidateLines": sum(len(x["hits"]) for x in candidates),
        "files": scanned, "candidates": candidates, "failures": failures,
        "accessInventory":{"scope":"SYNTACTIC_CANDIDATES_NOT_SEMANTIC_CLOSURE",
                           "files":access_files,"countsByKind":access_counts,
                           "sites":sum(access_counts.values())},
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


def snapshot_database(source, destination):
    """Snapshot a disposable authority database, not a raw copy of WAL files."""
    with closing(sqlite3.connect(Path(source).resolve().as_uri()+"?mode=ro", uri=True)) as src:
        with closing(sqlite3.connect(destination)) as dst:
            src.backup(dst)
            dst.execute("PRAGMA journal_mode=DELETE")
    return measure_closed_copy(destination)


def require_roles(report, roles):
    measured = {(r["table"], r["column"]):r for r in report["columns"]}
    missing = [f"{t}.{c}" for t,c in roles
               if (t,c) not in measured or measured[t,c]["logicalBytes"] <= 0]
    if missing:
        raise ValueError("Required fixture BLOB role absent: "+", ".join(missing))


def exchange_measurement():
    """Actual existing photo/video submission and authority storage APIs.

    Synthetic and disposable. No direct INSERT of media, no bypass of review,
    no model inference or real-user data. Separate legacy MOCK scopes used to
    keep the existing admission contracts and fixture taxonomy unchanged.
    """
    import io
    import zipfile
    from scripts.seed_sara_mock import seed
    from backend.studio.mock_catalog import MockCatalog, MockSession, open_mock_catalog, workspace_for
    from backend.studio.mock_dataset import MockDatasetRegistry
    from backend.studio.mock_dataset_delivery import MockDatasetDelivery
    from backend.studio.mock_intake import MockIntake
    from backend.studio.mock_outbox import MockOutbox
    from backend.studio.mock_review import MockReview
    from backend.studio.mock_video import demo_video
    from backend.studio.project_taxonomy import TaxonomyCache, fixture_snapshot
    from backend.studio.service import Studio, DesktopStudio
    from backend.studio.source_local_video import register
    from backend.studio.team_lead import TeamLead

    start = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="mlf-storage-exchange-") as tmp:
        root = Path(tmp)
        photo_root = root/"photo-authority"
        seeded = seed(photo_root)
        authority = open_mock_catalog(photo_root,{})
        session = authority.session(seeded["user"],seeded["project"])
        reviewer = seeded["reviewer"]
        case = seeded["cases"][0]
        review = MockReview(authority)
        receipt, archive = review.preview(reviewer,session.user_id,case["operationId"])
        if hashlib.sha256(archive).hexdigest() != receipt["archiveSha256"]:
            raise ValueError("Photo receipt/archive identity mismatch")
        with zipfile.ZipFile(io.BytesIO(archive)) as package:
            group = json.loads(package.read("metadata.json"))["groupId"]
        registry = MockDatasetRegistry(authority)
        registry.create(reviewer,"storage-baseline",0,
                        [(session.user_id,case["operationId"])],{group:"TRAIN"})
        delivery = MockDatasetDelivery(registry,reviewer)
        staged = delivery.stage("storage-baseline",1)
        accepted = delivery.send(staged["packageId"])
        if delivery.send(staged["packageId"]) != accepted:
            raise ValueError("Dataset delivery replay changed receipt")
        # A Team Lead upload is a distinct authority-owned binary role.
        photo_path = next((photo_root/"synthetic-inputs").glob("*.png"))
        lead = TeamLead(authority,reviewer)
        managed = lead.register(photo_path)
        lead.change(managed.id,1,"READY",session.user_id)
        with DesktopStudio(workspace_for(photo_root,session)) as studio:
            studio.backup_workspace(root/"photo-workspace.sqlite3")
        photo = measure_closed_copy(root/"photo-workspace.sqlite3")
        photo_authority = snapshot_database(authority.db,root/"photo-authority.sqlite3")
        require_roles(photo,[("assets","source_blob"),("assets","canonical_blob"),
                             ("semantic_outbox","archive")])
        require_roles(photo_authority,[("mock_local_images","raw"),("team_sources","raw"),
                      ("semantic_mock_receipts","archive"),("mock_dataset_versions","manifest"),
                      ("mock_dataset_delivery","archive"),("mock_dataset_delivery","summary")])

        video_root = root/"video-authority"
        video = root/"fixture.mp4"
        video.write_bytes(demo_video())
        va = MockCatalog(video_root)
        vs = MockSession("annotator-a","plants")
        with Studio(workspace_for(video_root,vs)) as studio:
            MockIntake(studio,vs,va)
            frames = studio.import_video(video,1)
            if len(frames) != 3:
                raise ValueError("Expected three synthetic video frames")
            cache = TaxonomyCache(studio,vs,va)
            descriptor, taxonomy = fixture_snapshot(vs)
            cache.store(descriptor,taxonomy)
            frame = frames[1]
            studio.bind_project_taxonomy(cache,descriptor,frame["id"],["PL-LEAF"])
            draft = studio.save(frame["id"],0,[{"id":"spot","categoryId":"PL-DAMAGE",
                         "points":[[5,5],[20,5],[20,20],[5,20]]}])
            approved = studio.approve_mock(frame["id"],draft["revision"])
            source = register(studio,vs,va,frame["id"],confirmed=True)
            va.change_lease(vs,source.task_id,0,"claim")
            outbox = MockOutbox(studio,vs,va)
            job = outbox.stage(frame["id"],approved["revision"])
            accepted = outbox.send(job["id"])
            if outbox.send(job["id"]) != accepted:
                raise ValueError("Video replay changed receipt")
            vr = MockReview(va)
            _, received = vr.preview("reviewer-plants",vs.user_id,job["id"])
            if hashlib.sha256(received).hexdigest() != accepted["archiveSha256"]:
                raise ValueError("Video receipt/archive identity mismatch")
            vr.claim("reviewer-plants",vs.user_id,job["id"],accepted["receiptId"])
            decision = vr.decide("reviewer-plants",vs.user_id,job["id"],
                                 accepted["receiptId"],"APPROVED","Synthetic storage baseline")
            if decision["decision"] != "APPROVED":
                raise ValueError("Video review did not complete")
            studio.backup_workspace(root/"video-workspace.sqlite3")
        video_workspace = measure_closed_copy(root/"video-workspace.sqlite3")
        video_authority = snapshot_database(va.db,root/"video-authority.sqlite3")
        require_roles(video_workspace,[("video_sources","source_blob"),("video_frames","frame_blob"),
                                       ("assets","canonical_blob"),("semantic_outbox","archive")])
        require_roles(video_authority,[("mock_local_videos","raw"),("semantic_mock_receipts","archive")])
        return {"status":"PASS","scope":"ACTUAL_SYNTHETIC_PHOTO_VIDEO_MOCK_EXCHANGE_BLOB_BASELINE",
                "databases":{"photoWorkspace":photo,"photoAuthority":photo_authority,
                             "videoWorkspace":video_workspace,"videoAuthority":video_authority},
                "videoFrames":len(frames),"photoArchiveVerified":True,"videoArchiveVerified":True,
                "receiptReplayVerified":True,"videoIndependentReview":True,
                "elapsedSeconds":time.perf_counter()-start,
                "limitations":"Small synthetic fixtures; not operator baseline, full semantic closure, "
                              "TRAIN candidate measurement, CAS runtime, real network, human quality or physical UAT"}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--db-copy", type=Path, help="Explicitly authorized closed standalone backup copy")
    p.add_argument("--fixture", action="store_true", help="Disposable actual Studio photo import")
    p.add_argument("--exchange-fixture", action="store_true", help="Disposable actual MOCK photo/video and delivery baseline")
    args = p.parse_args()
    if sum(bool(x) for x in (args.db_copy,args.fixture,args.exchange_fixture))>1:
        p.error("Choose one measurement source")
    root = Path(__file__).resolve().parents[1]
    report = inspect_tree(root, "HEAD")
    report["environment"] = {"os": platform.system(), "python": platform.python_version(),
                             "sqlite": sqlite3.sqlite_version}
    report["trackedChanges"] = git(root, "status", "--porcelain", "--untracked-files=no").decode().splitlines()
    report["measurement"] = {"status": "OPEN"}
    report["run"] = {key:os.environ.get(env) for key,env in (("runId","GITHUB_RUN_ID"),
                      ("attempt","GITHUB_RUN_ATTEMPT"),("job","GITHUB_JOB"))}
    expected=os.environ.get("GITHUB_SHA")
    if os.environ.get("GITHUB_ACTIONS")=="true" and (not expected or report["sha"]!=expected or report["trackedChanges"]):
        raise ValueError("Inventory checkout is not clean exact SHA")
    try:
        if args.fixture:
            report["measurement"] = fixture_measurement()
        elif args.exchange_fixture:
            report["measurement"] = exchange_measurement()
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
