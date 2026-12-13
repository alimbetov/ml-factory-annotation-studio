"""Owned local export/backup registry. No adoption or deletion of arbitrary files.

All creation is explicit and serialized with the exclusively opened idle Studio.
A durable INTENT precedes file creation. Incomplete records stay protected.
Same-volume backups are convenient snapshots, not disaster recovery.
"""
import hashlib
import os
import sqlite3
import time
import uuid
from .db import transaction
from .content_store import ContentStore
from .retention import ordinary,file_stat,DAY,WorkspaceRetention

KINDS={"EXPORT":("export.zip",180),"BACKUP":("backup.sqlite3",90)}

def checksum(path,*,checkpoint=lambda:None):
    before=file_stat(path)
    with path.open("rb") as f:
        hasher=hashlib.sha256()
        while chunk:=f.read(1024*1024):
            checkpoint();hasher.update(chunk)
        sha=hasher.hexdigest()
    after=file_stat(path)
    if (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)!=(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns):
        raise PermissionError("Managed file changed")
    return sha,after.st_size

def verify_backup_structure(path,*,checkpoint=lambda:None):
    # Read only a standalone snapshot; never attach an external WAL.
    for suffix in ("-wal","-shm","-journal"):
        sidecar=path.with_name(path.name+suffix)
        if sidecar.exists() or sidecar.is_symlink():raise ValueError("Backup sidecar present")
    before=file_stat(path)
    db=sqlite3.connect(path.resolve().as_uri()+"?mode=ro&immutable=1",uri=True)
    cancelled=[]
    def progress():
        try:checkpoint();return 0
        except Exception as exc:cancelled.append(exc);return 1
    try:
        db.set_progress_handler(progress,10000)
        if db.execute("PRAGMA user_version").fetchone()[0]!=7:raise ValueError("Backup schema mismatch")
        if db.execute("PRAGMA integrity_check").fetchone()[0]!="ok" or db.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise ValueError("Backup SQLite integrity failure")
        tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"assets","annotation_revisions","projects"}<=tables:raise ValueError("Not a Studio backup")
    finally:
        db.close()
        if cancelled:raise cancelled[0]
    after=file_stat(path)
    if (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)!=(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns):
        raise ValueError("Backup changed during verification")

def registry_report(db_path,*,now=None,verify=False,checkpoint=lambda:None):
    now=time.time() if now is None else now
    with transaction(db_path) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='managed_files'").fetchone():
            return {"records":0,"recordedBytes":0,"pending":0,"agedReviewCandidates":0,"purge":"BLOCKED","items":[],
                    "verifiedFiles":0,"missingFiles":0,"verifiedBackupCount":0,"backupVerification":"PERFORMED" if verify else "NOT_REQUESTED"}
        rows=[dict(row) for row in db.execute("SELECT * FROM managed_files ORDER BY created_at DESC,id")]
    # Retention age is advisory. Never label latest three backups as age candidates.
    backups=0;aged=0
    for row in rows:
        checkpoint()
        row["backupStatus"]="NOT_APPLICABLE" if row["kind"]!="BACKUP" else "UNVERIFIED"
        from pathlib import Path
        import re
        expected=f"managed-v1/{row['id']}/{KINDS[row['kind']][0]}"
        try:
            if row["relative_path"]!=expected or not re.fullmatch(r"[0-9a-f]{32}",row["id"]):
                raise PermissionError("Invalid managed path")
            root=ordinary(Path(db_path).parent/"managed-v1")
            folder=ordinary(root/row["id"])
            path=ordinary(folder/KINDS[row["kind"]][0])
            if not path.exists():row["fileStatus"]="MISSING"
            elif row["state"]!="READY":row["fileStatus"]="INTENT_UNVERIFIED"
            elif file_stat(path).st_size!=row["size"]:row["fileStatus"]="SIZE_MISMATCH"
            elif verify:
                row["fileStatus"]="VERIFIED" if checksum(path,checkpoint=checkpoint)==(row["sha"],row["size"]) else "CORRUPTED"
                if row["kind"]=="BACKUP" and row["fileStatus"]=="VERIFIED":
                    try:
                        verify_backup_structure(path,checkpoint=checkpoint)
                        # Recheck bytes after structure verification; no durable
                        # restore-tested claim follows from a successful scan.
                        if checksum(path,checkpoint=checkpoint)!=(row["sha"],row["size"]):
                            raise ValueError("Backup changed")
                        row["backupStatus"]="VERIFIED_SQLITE"
                    except (sqlite3.Error,OSError,ValueError):row["backupStatus"]="INVALID_SQLITE"
            else:row["fileStatus"]="PRESENT_UNVERIFIED"
        except (OSError,ValueError):row["fileStatus"]="UNSAFE_OR_UNREADABLE"
        protected=row["state"]!="READY" or row["fileStatus"] not in ("VERIFIED","PRESENT_UNVERIFIED")
        if row["kind"]=="BACKUP":
            if row["backupStatus"]!="VERIFIED_SQLITE":protected=True
            else:
                backups+=1;protected=backups<=3
        review=not protected and now-row["created_at"]>=KINDS[row["kind"]][1]*DAY
        row["ageReviewCandidate"]=review
        row["purgeEligible"]=False
        aged+=int(review)
    return {"records":len(rows),"recordedBytes":sum(row["size"] or 0 for row in rows),
            "pending":sum(row["state"]!="READY" for row in rows),"agedReviewCandidates":aged,
            "purge":"BLOCKED","verifiedFiles":sum(x["fileStatus"]=="VERIFIED" for x in rows),
            "missingFiles":sum(x["fileStatus"]=="MISSING" for x in rows),
            "verifiedBackupCount":backups,"backupVerification":"PERFORMED" if verify else "NOT_REQUESTED",
            "restoreTestedCount":0,"items":rows}

class ManagedFileRegistry:
    def __init__(self,studio,*,clock=time.time):
        self.studio,self.clock=studio,clock
        self.retention=WorkspaceRetention(studio,clock=clock)
        self.retention._idle()
        with transaction(studio.db_path,write=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS managed_files(
                id TEXT PRIMARY KEY,kind TEXT NOT NULL CHECK(kind IN ('EXPORT','BACKUP')),
                relative_path TEXT NOT NULL UNIQUE,state TEXT NOT NULL CHECK(state IN ('INTENT','READY')),
                created_at REAL NOT NULL,sha TEXT,size INTEGER,
                asset_id TEXT,revision INTEGER)""")

    def _create(self,kind,writer,*,asset_id=None,revision=None):
        self.retention._idle()
        root=ordinary(self.studio.workspace/"managed-v1")
        root.mkdir(mode=0o700,exist_ok=True)
        if not root.is_dir() or root.stat().st_dev!=self.studio.workspace.stat().st_dev:
            raise PermissionError("Unsafe managed directory")
        ident=uuid.uuid4().hex
        filename=KINDS[kind][0]
        relative=f"managed-v1/{ident}/{filename}"
        with transaction(self.studio.db_path,write=True) as db:
            db.execute("INSERT INTO managed_files VALUES (?,?,?,'INTENT',?,NULL,NULL,?,?)",
                       (ident,kind,relative,self.clock(),asset_id,revision))
            self.retention._event(db,ident,"MANAGED_INTENT")
        folder=root/ident;folder.mkdir(mode=0o700)
        ContentStore._sync_directory(root)
        partial=folder/".partial";target=folder/filename
        # No existing paths adopted. Failure leaves protected intent and bytes.
        with partial.open("xb"):pass
        writer(partial)
        sha,size=checksum(partial)
        if target.exists() or target.is_symlink():raise PermissionError("Managed destination occupied")
        partial.rename(target)
        ContentStore._sync_directory(folder)
        with transaction(self.studio.db_path,write=True) as db:
            if db.execute("UPDATE managed_files SET state='READY',sha=?,size=? WHERE id=? AND state='INTENT'",
                          (sha,size,ident)).rowcount!=1:raise ValueError("Managed intent changed")
            self.retention._event(db,ident,"MANAGED_READY")
        return {"id":ident,"path":relative,"sha256":sha,"bytes":size,"state":"READY"}

    def create_backup(self):
        from .storage_inventory import require_ingest_capacity
        with transaction(self.studio.db_path) as db:
            logical=db.execute("PRAGMA page_count").fetchone()[0]*db.execute("PRAGMA page_size").fetchone()[0]
        require_ingest_capacity(self.studio.workspace,estimated_bytes=2*logical)
        def write(path):
            with transaction(self.studio.db_path) as source:
                dest=sqlite3.connect(path)
                try:
                    source.backup(dest)
                    if dest.execute("PRAGMA integrity_check").fetchone()[0]!="ok" or dest.execute("PRAGMA foreign_key_check").fetchone() is not None:
                        raise ValueError("Managed backup integrity failure")
                    dest.execute("PRAGMA journal_mode=DELETE")
                finally:dest.close()
            with path.open("r+b") as f:os.fsync(f.fileno())
        return self._create("BACKUP",write)

    def create_export(self,asset_id=None,revision=None):
        if (asset_id is None)!=(revision is None):raise ValueError("Asset and revision required together")
        from .storage_inventory import require_ingest_capacity
        require_ingest_capacity(self.studio.workspace)
        if asset_id is None:
            return self._create("EXPORT",self.studio.write_dataset_file)
        else:
            from .semantic_export import export_semantic_revision
            if type(revision) is not int or revision<1:raise ValueError("Invalid revision")
            data=export_semantic_revision(self.studio,asset_id,revision)
        require_ingest_capacity(self.studio.workspace,estimated_bytes=len(data))
        def write(path):
            with path.open("wb") as f:
                f.write(data);f.flush();os.fsync(f.fileno())
        return self._create("EXPORT",write,asset_id=asset_id,revision=revision)
