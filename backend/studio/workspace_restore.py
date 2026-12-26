"""Explicit, verified SQLite-only restore; no claim of complete file recovery."""
from pathlib import Path
import hashlib
import os
import re
import sqlite3
import time
from .content_store import ContentStore, _publish_no_replace
from .retention import file_stat
from .storage_inventory import require_ingest_capacity

SHA=re.compile(r"[0-9a-f]{64}")
BLOBS=(("assets","canonical_blob","canonical_sha"),("assets","source_blob","source_sha"),
       ("video_sources","source_blob","source_sha"),("video_frames","frame_blob","frame_sha"))

def _verify_source_family(db,tables,checkpoint,*,keypoint=False):
    """Historical reference integrity, not current export or replay admission."""
    checkpoint()
    if db.execute("""SELECT 1 FROM assets
        WHERE parent_id IS NULL AND (kind!='CANONICAL_IMAGE'
        OR parent_revision IS NOT NULL OR operation IS NOT NULL) LIMIT 1""").fetchone():
        raise ValueError("Invalid historical source root")
    if not db.execute("SELECT 1 FROM assets WHERE parent_id IS NOT NULL LIMIT 1").fetchone():
        return
    checkpoint()
    if db.execute("""SELECT 1 FROM assets a LEFT JOIN assets p ON p.id=a.parent_id
        WHERE a.parent_id IS NOT NULL AND (p.id IS NULL
        OR p.project_id IS NOT a.project_id OR p.source_id IS NOT a.source_id
        OR p.source_sha IS NOT a.source_sha OR p.source_format IS NOT a.source_format
        OR p.group_id IS NOT a.group_id) LIMIT 1""").fetchone():
        raise ValueError("Invalid historical source edge")
    checkpoint()
    # Each asset has at most one parent. Following children from the roots
    # visits each rooted asset exactly once, without fetching pixel BLOBs.
    # A disconnected cycle cannot be reached and therefore fails the count.
    if not db.execute("""WITH RECURSIVE rooted(id,project_id) AS (
        SELECT id,project_id FROM assets WHERE parent_id IS NULL
        UNION ALL
        SELECT a.id,a.project_id FROM rooted p JOIN assets a
            ON a.project_id=p.project_id AND a.parent_id=p.id)
        SELECT (SELECT count(*) FROM rooted)=(SELECT count(*) FROM assets)""").fetchone()[0]:
        raise ValueError("Source lineage has no root or contains a cycle")
    checkpoint()
    if db.execute("""SELECT 1 FROM assets WHERE parent_id IS NOT NULL
        AND kind='CANONICAL_IMAGE' LIMIT 1""").fetchone():
        if "preparation_recipes" not in tables or db.execute("""SELECT 1 FROM assets a
            LEFT JOIN preparation_recipes r ON r.asset_id=a.id
            WHERE a.parent_id IS NOT NULL AND a.kind='CANONICAL_IMAGE'
            AND (a.operation IS NOT 'PREPARE' OR a.parent_revision IS NOT NULL
            OR r.asset_id IS NULL OR r.parent_id IS NOT a.parent_id) LIMIT 1""").fetchone():
            raise ValueError("Invalid historical PREPARE edge")
    checkpoint()
    # Check the exact pinned approval, not the latest revision. A valid
    # historical derivative may be stale and ineligible for current export.
    for child in db.execute("""SELECT a.id FROM assets a WHERE a.kind='AUGMENTED_IMAGE'
        AND (a.parent_revision IS NULL OR typeof(a.parent_revision)!='integer'
        OR a.parent_revision<1 OR NOT EXISTS (SELECT 1 FROM annotation_revisions r
            WHERE r.asset_id=a.parent_id AND r.revision=a.parent_revision
            AND r.status='APPROVED'))"""):
        if not keypoint or "cv2d_revision_drafts" not in tables:
            raise ValueError("Invalid historical augmentation parent")
        # Only the R9 paired recovery path may accept a remote-reviewed DRAFT
        # parent. Check local bytes here; the paired verifier replays authority.
        from .cv2d_keypoint_augmentation import VERSIONS, verify_local_edge
        from .cv2d_keypoint_policy import EVIDENCE_SET_VERSION, INTENT_EVIDENCE_VERSION, MASK_EVIDENCE_VERSION
        from .cv2d_task_policy import MAX_SET_BYTES
        from .training_class_mapping import json_object, require
        asset=db.execute("SELECT * FROM assets WHERE id=?", (child[0],)).fetchone()
        row=db.execute("SELECT provenance,evidence FROM cv2d_revision_drafts WHERE asset_id=? AND revision=1 AND length(provenance)<=16384 AND length(evidence)<=?",
                       (child[0],MAX_SET_BYTES)).fetchone()
        require(row is not None and 0<len(row[0])<=16384 and
                json_object(row[1]).get("schemaVersion") in (EVIDENCE_SET_VERSION,INTENT_EVIDENCE_VERSION,MASK_EVIDENCE_VERSION),
                "KEYPOINT_HFLIP_RECOVERY_EVIDENCE")
        source=json_object(row[0])
        require(source.get("schemaVersion") in VERSIONS,"KEYPOINT_HFLIP_SOURCE_VERSION")
        verify_local_edge(db,asset,source)


def verify_database(db,*,checkpoint=lambda:None,allow_candidate_v8=False,allow_candidate_v9=False):
    return _verify_database(db,checkpoint=checkpoint,allow_candidate_v8=allow_candidate_v8,
                            allow_candidate_v9=allow_candidate_v9,keypoint=False)


def _verify_database(db,*,checkpoint,allow_candidate_v8,allow_candidate_v9,keypoint):
    # Explicit v8 restore opt-in. The runtime can reopen verified v8 data;
    # qualification and admission to submission/training remain separate.
    from .db import workspace_schema_family, verify_mock_archive_schema, KEYPOINT_SCHEMA_FAMILIES
    physical=db.execute("PRAGMA user_version").fetchone()[0]
    # R9 recovery must verify the entire fenced authority/workspace pair.
    # A retained legacy-only sibling is not an independently restorable v7/v8/v9.
    if (physical in KEYPOINT_SCHEMA_FAMILIES)!=keypoint:
        raise ValueError("KEYPOINT_RESTORE_NOT_ADMITTED")
    if keypoint and not db.in_transaction:
        raise ValueError("KEYPOINT_RECOVERY_SNAPSHOT_REQUIRED")
    verify_mock_archive_schema(db,physical)
    version=workspace_schema_family(db)
    if version!=7 and not (allow_candidate_v8 is True and version==8) and not (allow_candidate_v9 is True and version==9):
        raise ValueError("Restore requires schema v7")
    if db.execute("PRAGMA integrity_check").fetchone()[0]!="ok" or db.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise ValueError("Backup database integrity failure")
    tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not {"projects","assets","annotation_revisions","video_sources","video_frames","desktop_jobs","content_publications"}<=tables:
        raise ValueError("Not a Studio workspace backup")
    if not db.execute("SELECT 1 FROM assets LIMIT 1").fetchone():raise ValueError("Empty workspace backup")
    # Original photo bytes are required at the root; PREPARE/augmentation
    # descendants intentionally reference their parent instead of duplicating
    # the BLOB. VIDEO_FRAME roots instead reference an authoritative frame
    # and its source video. A digest scan of non-NULL BLOBs alone misses loss
    # of either of these required source roles.
    checkpoint()
    if db.execute("""SELECT 1 FROM assets
        WHERE parent_id IS NULL AND source_format IS NOT 'VIDEO_FRAME'
        AND source_blob IS NULL LIMIT 1""").fetchone():
        raise ValueError("Missing authoritative photo source")
    checkpoint()
    if db.execute("""SELECT 1 FROM assets a
        WHERE a.parent_id IS NULL AND a.source_format='VIDEO_FRAME'
        AND NOT EXISTS (SELECT 1 FROM video_frames f JOIN video_sources v ON v.id=f.video_id
            WHERE f.asset_id=a.id AND v.id=a.source_id AND v.project_id=a.project_id
            AND v.source_sha=a.source_sha AND v.group_id=a.group_id) LIMIT 1""").fetchone():
        raise ValueError("Missing or inconsistent authoritative video source")
    old_factory=db.row_factory
    try:
        if keypoint:db.row_factory=sqlite3.Row
        _verify_source_family(db,tables,checkpoint,keypoint=keypoint)
    finally:db.row_factory=old_factory
    has_intent="geometry_intent_evidence" in tables
    if has_intent!=(version in (8,9)):
        raise ValueError("Geometry Intent schema/version mismatch")
    if has_intent:
        from .cv2d_task_policy import MAX_BYTES
        if db.execute("""SELECT 1 FROM geometry_intent_evidence
            WHERE typeof(payload)!='blob' OR length(payload)<=0 OR length(payload)>?
            LIMIT 1""",(MAX_BYTES,)).fetchone():
            raise ValueError("Invalid Geometry Intent BLOB descriptor")
        from .db import (verify_geometry_intent_schema,require_geometry_intent_anchor,
                         verify_geometry_intent_lifecycle)
        verify_geometry_intent_schema(db)
        require_geometry_intent_anchor(db)
        verify_geometry_intent_lifecycle(db)
    has_iste="iste_revision_evidence" in tables
    if has_iste!=(version==9):raise ValueError("ISTE revision schema/version mismatch")
    if has_iste:
        from .db import verify_iste_revision_schema
        verify_iste_revision_schema(db)
    count=total=0
    # Project-scoped snapshots and frozen submission packages are also
    # authoritative local bytes, not disposable cache. Validate their stored
    # digests before permitting a restored workspace to open.
    additional=(("project_taxonomy_snapshots","payload","sha"),
                ("semantic_outbox","archive","archive_sha"))
    if "cv2d_revision_drafts" in tables:
        from .cv2d_task_policy import MAX_SET_BYTES
        # Immutable structured evidence is authoritative local data, not CAS
        # cache. Reject NULL, non-BLOB or empty values before streaming.
        # Preserve the existing evidence/policy bounds; provenance has no
        # separate draft-size ceiling in the current persisted contract.
        for column in ("evidence","policies","provenance"):
            if db.execute(f"""SELECT 1 FROM cv2d_revision_drafts
                WHERE typeof({column})!='blob' OR length({column})<=0 LIMIT 1""").fetchone():
                raise ValueError("Invalid CV2D draft BLOB descriptor: "+column)
            if column!="provenance" and db.execute(f"""SELECT 1 FROM cv2d_revision_drafts
                WHERE length({column})>? LIMIT 1""",(MAX_SET_BYTES,)).fetchone():
                raise ValueError("CV2D draft BLOB size limit: "+column)
        additional+=(("cv2d_revision_drafts","evidence","evidence_sha"),
                     ("cv2d_revision_drafts","policies","policies_sha"),
                     ("cv2d_revision_drafts","provenance","provenance_sha"))
    if has_intent:
        additional+=(("geometry_intent_evidence","payload","payload_sha"),)
    if has_iste:
        additional+=(("iste_revision_evidence","payload","payload_sha"),)
    descriptors=BLOBS+tuple(item for item in additional if item[0] in tables)
    for table,column,hash_column in descriptors:
        for rowid,expected,size,storage_type in db.execute(
                f"SELECT rowid,{hash_column},length({column}),typeof({column}) FROM {table} WHERE {column} IS NOT NULL"):
            checkpoint()
            if (storage_type!="blob" or not isinstance(expected,str)
                    or not SHA.fullmatch(expected) or type(size) is not int or size<=0):
                raise ValueError("Invalid backup BLOB descriptor: "+table+"."+column)
            sha=hashlib.sha256()
            with db.blobopen(table,column,rowid,readonly=True) as blob:
                while chunk:=blob.read(1024*1024):
                    checkpoint();sha.update(chunk)
            if sha.hexdigest()!=expected:
                raise ValueError("Backup BLOB checksum mismatch: "+table+"."+column)
            count+=1;total+=size
    if db.execute("SELECT 1 FROM assets WHERE canonical_blob IS NULL LIMIT 1").fetchone():raise ValueError("Missing authoritative image")
    for table,column,size_column in (("project_taxonomy_snapshots","payload","size"),
                                      ("video_sources","source_blob","size_bytes")):
        if table in tables and db.execute(f"SELECT 1 FROM {table} WHERE length({column})!={size_column} LIMIT 1").fetchone():
            raise ValueError("Backup BLOB size descriptor mismatch: "+table)
    # Legacy archives have no independent persisted whole-archive digest.
    # Verify the existing internal inventory and per-member checksums before
    # accepting either a backup or a restored copy; do not regenerate history.
    if "mock_submissions" not in tables:
        raise ValueError("Invalid legacy MOCK archive: missing archive table")
    from .export import verify_legacy_mock_archive
    for rowid, in db.execute("SELECT rowid FROM mock_submissions"):
        verify_legacy_mock_archive(db,rowid,checkpoint=checkpoint)
    from .restore_provenance import verify
    verify(db,tables,checkpoint,keypoint=keypoint)
    if has_iste:
        from .cv2d_revision_draft import _verify_iste_revision_rows
        _verify_iste_revision_rows(db,checkpoint=checkpoint)
    return tables,count,total

def _require_closed_backup(path):
    """Restore accepts a standalone SQLite backup, not a live DB file set."""
    # A journal/WAL may contain data not covered by the supplied main-file
    # digest. Reject even dangling sidecar symlinks rather than ignoring them.
    if any(os.path.lexists(str(path)+suffix) for suffix in ("-wal","-shm","-journal")):
        raise ValueError("Restore requires a closed standalone SQLite backup without sidecars")


def restore_workspace(backup,destination,expected_sha,*,checkpoint=lambda:None,allow_candidate_v8=False,allow_candidate_v9=False):
    """Publish a verified standalone copy; v8 requires explicit engineering opt-in."""

    if not isinstance(expected_sha,str) or not SHA.fullmatch(expected_sha):raise ValueError("Expected SHA-256 required")
    backup=Path(backup).expanduser().absolute()
    source=file_stat(backup)
    _require_closed_backup(backup)
    if source.st_size<=0:raise ValueError("Empty backup")
    dest=Path(destination).expanduser().absolute()
    if dest.is_symlink() or dest.exists():raise ValueError("Restore destination must be a new directory")
    parent=dest.parent.resolve()
    if not parent.is_dir():raise ValueError("Restore parent missing")
    for ancestor in (parent,*parent.parents):
        if any((ancestor/n).exists() for n in ("studio.sqlite3","mock-authority.sqlite3","scope.json",".studio.lock")):
            raise ValueError("Restore destination inside application storage")
    dest=parent/dest.name
    require_ingest_capacity(parent,estimated_bytes=2*source.st_size+16*1024**2)
    dest.mkdir(mode=0o700)
    partial=dest/".restore-partial.sqlite3";target=dest/"studio.sqlite3"
    published=False
    try:
        sha=hashlib.sha256()
        with backup.open("rb") as inp,partial.open("xb") as out:
            while chunk:=inp.read(1024*1024):
                checkpoint();sha.update(chunk);out.write(chunk)
            out.flush();os.fsync(out.fileno())
        after=file_stat(backup)
        _require_closed_backup(backup)
        if (source.st_dev,source.st_ino,source.st_size,source.st_mtime_ns)!=(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns) or sha.hexdigest()!=expected_sha:
            raise ValueError("Backup SHA-256 mismatch or source changed")
        db=sqlite3.connect(partial)
        try:
            db.execute("PRAGMA foreign_keys=ON")
            tables,count,total=verify_database(db,checkpoint=checkpoint,
                                               allow_candidate_v8=allow_candidate_v8,allow_candidate_v9=allow_candidate_v9)
            from .db import workspace_schema_family, ARCHIVE_SCHEMA_FAMILIES
            physical=db.execute("PRAGMA user_version").fetchone()[0]
            version=workspace_schema_family(db)
            db.execute("PRAGMA journal_mode=DELETE")
            db.execute("BEGIN IMMEDIATE")
            now=time.time()
            missing=[]
            if "retention_scratch" in tables:
                for ident,state in db.execute("SELECT id,state FROM retention_scratch WHERE state NOT IN ('PURGED','RESTORED')").fetchall():
                    missing.append({"id":ident,"previousState":state})
                    db.execute("UPDATE retention_scratch SET state='RESTORED_MISSING_UNVERIFIED' WHERE id=?",(ident,))
                    if "retention_audit" in tables:
                        db.execute("INSERT INTO retention_audit(record_id,state,at) VALUES (?,?,?)",(ident,"RESTORED_MISSING_UNVERIFIED",now))
            if "retention_schedule" in tables:
                db.execute("UPDATE retention_schedule SET enabled=0,purge_enabled=0,last_attempt=NULL")
            publications=db.execute("UPDATE content_publications SET state='INTENT'").rowcount
            managed=db.execute("SELECT COUNT(*) FROM managed_files").fetchone()[0] if "managed_files" in tables else 0
            # Historical receipt/queue state survives as evidence, not proof of
            # current remote authority. Do not replay or downgrade accepted jobs.
            semantic_packages=db.execute("SELECT COUNT(*) FROM semantic_outbox").fetchone()[0] if "semantic_outbox" in tables else 0
            taxonomy_snapshots=db.execute("SELECT COUNT(*) FROM project_taxonomy_snapshots").fetchone()[0] if "project_taxonomy_snapshots" in tables else 0
            legacy_archives=db.execute("SELECT COUNT(*) FROM mock_submissions"+(" WHERE archive_sha IS NULL" if physical in ARCHIVE_SCHEMA_FAMILIES else "")).fetchone()[0]
            verified_archives=db.execute("SELECT COUNT(*) FROM mock_submissions").fetchone()[0]-legacy_archives
            scope=db.execute("SELECT project_id,user_id FROM project_workflow_scope WHERE singleton=1").fetchone() if "project_workflow_scope" in tables else None
            db.execute("""CREATE TABLE IF NOT EXISTS restore_evidence (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT, backup_sha TEXT NOT NULL,
                restored_at REAL NOT NULL, missing_retention INTEGER NOT NULL,
                missing_managed INTEGER NOT NULL, mirror_records INTEGER NOT NULL)""")
            db.execute("INSERT INTO restore_evidence(backup_sha,restored_at,missing_retention,missing_managed,mirror_records) VALUES (?,?,?,?,?)",
                       (expected_sha,now,len(missing),managed,publications))
            db.commit()
            if db.execute("PRAGMA integrity_check").fetchone()[0]!="ok" or db.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise ValueError("Restored database integrity failure")
        finally:db.close()
        with partial.open("r+b") as f:os.fsync(f.fileno())
        checkpoint()
        # Exclusive same-volume publication; no two-name hard-link window.
        _publish_no_replace(partial,target)
        published=True
        ContentStore._sync_directory(dest);ContentStore._sync_directory(parent)
        return {"status":("SQLITE_V9_RESTORED_LOCAL_ONLY" if version==9 else "SQLITE_V8_RESTORED_LOCAL_ONLY" if version==8
                          else "SQLITE_RESTORED_FILES_NOT_RESTORED"),"workspace":str(dest),
                "backupSha256":expected_sha,"verifiedBlobCount":count,"verifiedBlobBytes":total,
                "unverifiedRetentionRecords":missing,"unrestoredManagedRecords":managed,
                "mirrorRecordsRequireRebuild":publications,"automaticCleanup":False,
                "projectScoped":scope is not None,
                "verifiedSemanticArchiveCount":semantic_packages,
                "verifiedTaxonomySnapshotCount":taxonomy_snapshots,
                "legacyArchiveCountWithoutIndependentStoredDigest":legacy_archives,
                "verifiedLegacyArchiveCount":verified_archives,
                "sharedAuthorityRestored":False,"remoteReceiptRevalidationRequired":True}
    finally:
        partial.unlink(missing_ok=True)
        if not published:
            try:dest.rmdir()
            except OSError:pass
