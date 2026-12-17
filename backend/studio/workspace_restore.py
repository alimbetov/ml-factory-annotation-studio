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

def verify_database(db,*,checkpoint=lambda:None,allow_candidate_v8=False):
    # Explicit v8 restore opt-in. The runtime can reopen verified v8 data;
    # qualification and admission to submission/training remain separate.
    version=db.execute("PRAGMA user_version").fetchone()[0]
    if version!=7 and not (allow_candidate_v8 is True and version==8):
        raise ValueError("Restore requires schema v7")
    if db.execute("PRAGMA integrity_check").fetchone()[0]!="ok" or db.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise ValueError("Backup database integrity failure")
    tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not {"projects","assets","annotation_revisions","video_sources","video_frames","desktop_jobs","content_publications"}<=tables:
        raise ValueError("Not a Studio workspace backup")
    if not db.execute("SELECT 1 FROM assets LIMIT 1").fetchone():raise ValueError("Empty workspace backup")
    has_intent="geometry_intent_evidence" in tables
    if has_intent!=(version==8):
        raise ValueError("Geometry Intent schema/version mismatch")
    if has_intent:
        from .cv2d_task_policy import MAX_BYTES
        if db.execute("""SELECT 1 FROM geometry_intent_evidence
            WHERE typeof(payload)!='blob' OR length(payload)<=0 OR length(payload)>?
            LIMIT 1""",(MAX_BYTES,)).fetchone():
            raise ValueError("Invalid Geometry Intent BLOB descriptor")
        triggers={r[0] for r in db.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='geometry_intent_evidence'")}
        if not {"geometry_intent_no_update","geometry_intent_no_delete","geometry_intent_no_replace"}<=triggers:
            raise ValueError("Geometry Intent immutability triggers missing")
        if db.execute("SELECT 1 FROM geometry_intent_evidence LIMIT 1").fetchone():
            if "cv2d_revision_drafts" not in tables or db.execute("""SELECT 1
                FROM geometry_intent_evidence i LEFT JOIN cv2d_revision_drafts d
                ON d.asset_id=i.asset_id AND d.revision=i.revision
                WHERE d.asset_id IS NULL LIMIT 1""").fetchone():
                raise ValueError("Geometry Intent missing exact Task Evidence")
            if db.execute("""SELECT 1 FROM annotation_revisions r
                JOIN (SELECT asset_id,MIN(revision) AS first_revision
                      FROM geometry_intent_evidence GROUP BY asset_id) f
                ON f.asset_id=r.asset_id AND r.revision>=f.first_revision
                LEFT JOIN geometry_intent_evidence i
                ON i.asset_id=r.asset_id AND i.revision=r.revision
                WHERE i.asset_id IS NULL OR r.status!='DRAFT' LIMIT 1""").fetchone():
                raise ValueError("Geometry Intent lifecycle gap")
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
    from .restore_provenance import verify
    verify(db,tables,checkpoint)
    return tables,count,total

def _require_closed_backup(path):
    """Restore accepts a standalone SQLite backup, not a live DB file set."""
    # A journal/WAL may contain data not covered by the supplied main-file
    # digest. Reject even dangling sidecar symlinks rather than ignoring them.
    if any(os.path.lexists(str(path)+suffix) for suffix in ("-wal","-shm","-journal")):
        raise ValueError("Restore requires a closed standalone SQLite backup without sidecars")


def restore_workspace(backup,destination,expected_sha,*,checkpoint=lambda:None,allow_candidate_v8=False):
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
                                               allow_candidate_v8=allow_candidate_v8)
            version=db.execute("PRAGMA user_version").fetchone()[0]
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
            legacy_archives=db.execute("SELECT COUNT(*) FROM mock_submissions").fetchone()[0] if "mock_submissions" in tables else 0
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
        return {"status":("SQLITE_V8_RESTORED_LOCAL_ONLY" if version==8
                          else "SQLITE_RESTORED_FILES_NOT_RESTORED"),"workspace":str(dest),
                "backupSha256":expected_sha,"verifiedBlobCount":count,"verifiedBlobBytes":total,
                "unverifiedRetentionRecords":missing,"unrestoredManagedRecords":managed,
                "mirrorRecordsRequireRebuild":publications,"automaticCleanup":False,
                "projectScoped":scope is not None,
                "verifiedSemanticArchiveCount":semantic_packages,
                "verifiedTaxonomySnapshotCount":taxonomy_snapshots,
                "legacyArchiveCountWithoutIndependentStoredDigest":legacy_archives,
                "sharedAuthorityRestored":False,"remoteReceiptRevalidationRequired":True}
    finally:
        partial.unlink(missing_ok=True)
        if not published:
            try:dest.rmdir()
            except OSError:pass
