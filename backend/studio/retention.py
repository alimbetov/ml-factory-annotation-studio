"""Local retention, deliberately fail-closed for business materials.

Call with an exclusively opened Studio, serialized with all workspace jobs.
Only abandoned CAS scratch files with a verified authoritative SQLite duplicate
may be quarantined/purged. Age, MOCK receipts and local approval never authorize
deletion of a material. Unknown files, exports, backups and published objects
are inventory-only. Scheduled scratch cleanup is opt-in, externally invoked.
"""
from dataclasses import dataclass,asdict
from datetime import datetime,timezone
from pathlib import Path
import hashlib
import os
import re
import shutil
import stat
import time
import uuid

from .db import transaction,connect
from .content_store import ContentStore

DAY=86400
MAINTENANCE_JOB_LABEL="Storage maintenance"
MAX_SCAN=100000
MAX_PENDING=512*1024*1024
PENDING=re.compile(r"objects/[0-9a-f]{2}/\.pending-[A-Za-z0-9_\-]{8}")
IDENTIFIER=re.compile(r"[0-9a-f]{32}")

@dataclass(frozen=True)
class RetentionPolicy:
    material_days:int=180
    temporary_days:int=1
    quarantine_days:int=7

    def __post_init__(self):
        for name,low in (("material_days",1),("temporary_days",1),("quarantine_days",7)):
            v=getattr(self,name)
            if type(v) is not int or not low<=v<=3650:
                raise ValueError("Invalid retention period: "+name)

def ordinary(path):
    """Never traverse symlinks, Windows junctions or mount points."""
    if path.is_symlink() or getattr(path,"is_junction",lambda:False)() or path.is_mount():
        raise PermissionError("Unsafe retention path")
    return path

def file_stat(path):
    ordinary(path)
    info=path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1:
        raise PermissionError("Not an exclusive regular file")
    return info

def fingerprint(path,*,checkpoint=lambda:None):
    before=file_stat(path)
    if not 0<before.st_size<=MAX_PENDING:raise ValueError("Scratch file size limit")
    with path.open("rb") as stream:
        hasher=hashlib.sha256()
        while chunk:=stream.read(1024*1024):
            checkpoint();hasher.update(chunk)
        sha=hasher.hexdigest()
    after=file_stat(path)
    if (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)!=(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns):
        raise ValueError("Scratch file changed")
    return sha,after.st_size,after.st_mtime_ns

class WorkspaceRetention:
    def __init__(self,studio,*,clock=time.time,job_id=None,checkpoint=lambda:None,before_publish=lambda:None):
        self.studio,self.root,self.db,self.clock=studio,studio.workspace,studio.db_path,clock
        self.job_id,self.checkpoint,self.before_publish=job_id,checkpoint,before_publish
        ordinary(self.db)
        if not self.db.is_file():raise PermissionError("Workspace database missing")
        with transaction(self.db,write=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS retention_policy (
                singleton INTEGER PRIMARY KEY CHECK(singleton=1),material_days INTEGER NOT NULL,
                temporary_days INTEGER NOT NULL,quarantine_days INTEGER NOT NULL)""")
            db.execute("INSERT OR IGNORE INTO retention_policy VALUES (1,180,1,7)")
            db.execute("""CREATE TABLE IF NOT EXISTS retention_schedule (
                singleton INTEGER PRIMARY KEY CHECK(singleton=1), enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
                purge_enabled INTEGER NOT NULL CHECK(purge_enabled IN (0,1)), last_attempt REAL)""")
            db.execute("INSERT OR IGNORE INTO retention_schedule VALUES (1,0,0,NULL)")
            db.execute("""CREATE TABLE IF NOT EXISTS retention_scratch (
                id TEXT PRIMARY KEY,relative_path TEXT NOT NULL,sha TEXT NOT NULL,size INTEGER NOT NULL,
                mtime_ns INTEGER NOT NULL,state TEXT NOT NULL,
                quarantined_at REAL NOT NULL,purge_after REAL NOT NULL)""")
            db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS retention_active_path
                ON retention_scratch(relative_path) WHERE state NOT IN ('PURGED','RESTORED')""")
            db.execute("""CREATE TABLE IF NOT EXISTS retention_audit (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,record_id TEXT NOT NULL,
                state TEXT NOT NULL,at REAL NOT NULL)""")
            for action in ("UPDATE","DELETE"):
                db.execute(f"""CREATE TRIGGER IF NOT EXISTS retention_audit_no_{action.lower()}
                    BEFORE {action} ON retention_audit BEGIN SELECT RAISE(ABORT,'Immutable retention audit'); END""")

    def policy(self):
        with transaction(self.db) as db:
            return RetentionPolicy(*db.execute("SELECT material_days,temporary_days,quarantine_days FROM retention_policy WHERE singleton=1").fetchone())

    def _idle(self):
        if not self.studio.lock.is_locked:raise PermissionError("Workspace lock required")
        ordinary(self.db)
        if not self.db.is_file():raise PermissionError("Workspace database missing")
        with transaction(self.db) as db:
            running=[tuple(row) for row in db.execute("SELECT id,label FROM desktop_jobs WHERE state='RUNNING'")]
            # Only the exact current maintenance worker may act while its own
            # durable job journal is RUNNING. Never ignore another active job.
            if self.job_id is None:
                allowed=not running
            else:
                allowed=running==[(self.job_id,MAINTENANCE_JOB_LABEL)]
            if not allowed:raise PermissionError("Workspace has an active job or invalid maintenance ownership")

    def set_policy(self,policy):
        self._idle()
        if not isinstance(policy,RetentionPolicy):raise ValueError("Invalid policy")
        self.checkpoint();self.before_publish()
        with transaction(self.db,write=True) as db:
            db.execute("UPDATE retention_policy SET material_days=?,temporary_days=?,quarantine_days=? WHERE singleton=1",
                       (policy.material_days,policy.temporary_days,policy.quarantine_days))
            self._event(db,"policy","UPDATED")

    def _event(self,db,identifier,state):
        db.execute("INSERT INTO retention_audit(record_id,state,at) VALUES (?,?,?)",(identifier,state,self.clock()))

    def _state(self,identifier,old,new):
        with transaction(self.db,write=True) as db:
            if db.execute("UPDATE retention_scratch SET state=? WHERE id=? AND state=?",(new,identifier,old)).rowcount!=1:
                raise ValueError("Retention state changed")
            self._event(db,identifier,new)

    def _source(self,relative):
        if not isinstance(relative,str) or not PENDING.fullmatch(relative):
            raise ValueError("Not a CAS scratch path")
        parent=ordinary(self.root/"objects")
        parent=ordinary(parent/relative.split("/")[1])
        if not parent.is_dir() or parent.stat().st_dev!=self.root.stat().st_dev:
            raise PermissionError("Unsafe scratch directory")
        return ordinary(parent/relative.split("/")[2])

    def _destination(self,identifier,*,create=False):
        if not isinstance(identifier,str) or not IDENTIFIER.fullmatch(identifier):raise ValueError("Invalid retention ID")
        directory=ordinary(self.root/"retention-quarantine")
        if create:directory.mkdir(mode=0o700,exist_ok=True)
        if not directory.is_dir() or directory.stat().st_dev!=self.root.stat().st_dev:
            raise PermissionError("Unsafe quarantine directory")
        return ordinary(directory/identifier)

    def _authoritative_duplicate(self,sha,size):
        # SQLite is the authoritative backend in this release. Verify actual BLOB
        # bytes, not just its declared hash. No reliance on MOCK or cached receipts.
        with transaction(self.db) as db:
            for column in ("canonical","source"):
                row=db.execute(f"SELECT rowid FROM assets WHERE {column}_sha=? AND length({column}_blob)=? LIMIT 1",(sha,size)).fetchone()
                if row is None:continue
                with db.blobopen("assets",column+"_blob",row[0],readonly=True) as blob:
                    checksum=hashlib.sha256()
                    while chunk:=blob.read(1024*1024):
                        self.checkpoint();checksum.update(chunk)
                    if checksum.hexdigest()==sha:return True
        return False

    def _candidate(self,relative):
        path=self._source(relative)
        sha,size,mtime=fingerprint(path,checkpoint=self.checkpoint)
        if self.clock()-mtime/1e9<self.policy().temporary_days*DAY:
            raise ValueError("Scratch retention not elapsed")
        if path.parent.name!=sha[:2] or not self._authoritative_duplicate(sha,size):
            raise PermissionError("No verified SQLite duplicate")
        return sha,size,mtime

    def report(self,checkpoint=lambda:None,*,verify_backups=False):
        """Read inventory only, never rename/delete; logical BLOB bytes overlap DB bytes."""
        from .storage_inventory import classify_workspace_file,disk_pressure,reference_graph,sqlite_health
        policy=self.policy()
        categories={}
        candidates=[]
        blocked=0
        scanned=0
        def fail_scan(error):raise error
        for directory,dirs,files in os.walk(self.root,followlinks=False,onerror=fail_scan):
            here=Path(directory)
            safe=[]
            for name in dirs:
                p=here/name
                if not p.is_symlink() and not getattr(p,"is_junction",lambda:False)() and p.stat().st_dev==self.root.stat().st_dev and not p.is_mount():safe.append(name)
                else:blocked+=1
            dirs[:]=safe
            for name in files:
                checkpoint()
                scanned+=1
                if scanned>MAX_SCAN:raise ValueError("Inventory file limit exceeded; no cleanup performed")
                path=here/name
                if path.is_symlink() or getattr(path,"is_junction",lambda:False)():blocked+=1;continue
                st=path.stat()
                if not stat.S_ISREG(st.st_mode):blocked+=1;continue
                relative=path.relative_to(self.root).as_posix()
                category=classify_workspace_file(relative)
                row=categories.setdefault(category,{"files":0,"bytes":0})
                row["files"]+=1;row["bytes"]+=st.st_size
                if PENDING.fullmatch(relative) and self.clock()-st.st_mtime>=policy.temporary_days*DAY:
                    try:
                        sha,size,_=self._candidate(relative)
                        candidates.append({"path":relative,"sha256":sha,"bytes":size})
                    except (ValueError,PermissionError,OSError):blocked+=1
        with transaction(self.db) as db:
            tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            logical={}
            for table,column in (("assets","source_blob"),("assets","canonical_blob"),("video_sources","source_blob"),
                                 ("video_frames","frame_blob"),("mock_submissions","archive"),("semantic_outbox","archive"),
                                 ("project_taxonomy_snapshots","payload")):
                if table in tables:
                    logical[table+"."+column]=db.execute(f"SELECT COALESCE(SUM(length({column})),0) FROM {table}").fetchone()[0]
            cutoff=datetime.fromtimestamp(self.clock()-policy.material_days*DAY,timezone.utc).isoformat(timespec="microseconds").replace("+00:00","Z")
            assets,old=db.execute("SELECT COUNT(*),COALESCE(SUM(created_at<=?),0) FROM assets",(cutoff,)).fetchone()
            page_size=db.execute("PRAGMA page_size").fetchone()[0]
            free_pages=db.execute("PRAGMA freelist_count").fetchone()[0]
            records=[dict(x) for x in db.execute("SELECT * FROM retention_scratch ORDER BY quarantined_at,id")]
            audit_count=db.execute("SELECT COUNT(*) FROM retention_audit").fetchone()[0]
            recent_audit=[dict(x) for x in db.execute("SELECT * FROM retention_audit ORDER BY sequence DESC LIMIT 100")]
        graph=reference_graph(self.db,checkpoint=checkpoint)
        # Keep the desktop report bounded; full graph is available via explicit CLI.
        graph.pop("references")
        from .managed_files import registry_report
        managed=registry_report(self.db,now=self.clock(),verify=verify_backups,checkpoint=checkpoint)
        return {"policy":asdict(policy),"workspaceBytes":sum(x["bytes"] for x in categories.values()),
                "disk":disk_pressure(self.root),"referenceGraph":graph,"schedule":self.schedule(),
                "sqliteHealth":sqlite_health(self.db,checkpoint=checkpoint),
                "managedFiles":managed,
                "backupRetention":"PROTECTED_MANUAL_ONLY","exportRetention":"PROTECTED_MANUAL_ONLY",
                "physicalFiles":categories,"logicalBlobBytes":logical,"sqliteReusableBytes":page_size*free_pages,
                "materials":assets,"olderThanPolicyByImport":old,"materialEligible":0,
                "materialPurge":"BLOCKED_NO_AUTHORITATIVE_LIVE_RECEIPT",
                "scratchCandidates":candidates,"scratchCandidateBytes":sum(x["bytes"] for x in candidates),
                "excludedOrUnverifiedFiles":blocked,"quarantineRecords":records,
                "auditEventCount":audit_count,"recentAuditEvents":recent_audit}

    def _row(self,identifier):
        if not isinstance(identifier,str) or not IDENTIFIER.fullmatch(identifier):raise ValueError("Invalid retention ID")
        with transaction(self.db) as db:
            row=db.execute("SELECT * FROM retention_scratch WHERE id=?",(identifier,)).fetchone()
            if row is None:raise ValueError("Unknown retention record")
            return dict(row)

    def _verify(self,path,row):
        if fingerprint(path,checkpoint=self.checkpoint)!=(row["sha"],row["size"],row["mtime_ns"]) or not self._authoritative_duplicate(row["sha"],row["size"]):
            raise PermissionError("Retention bytes or authoritative duplicate changed")

    def quarantine(self,relative,*,failure_hook=lambda state:None):
        self._idle()
        sha,size,mtime=self._candidate(relative)
        self.checkpoint();self.before_publish()
        identifier=uuid.uuid4().hex
        destination=self._destination(identifier,create=True)
        now=self.clock()
        with transaction(self.db,write=True) as db:
            db.execute("INSERT INTO retention_scratch VALUES (?,?,?,?,?,'MOVE_INTENT',?,?)",
                       (identifier,relative,sha,size,mtime,now,now+self.policy().quarantine_days*DAY))
            self._event(db,identifier,"MOVE_INTENT")
        failure_hook("MOVE_INTENT")
        self.recover(identifier,failure_hook=failure_hook)
        return identifier

    def recover(self,identifier,*,failure_hook=lambda state:None):
        self._idle()
        row=self._row(identifier);state=row["state"]
        if state not in ("MOVE_INTENT","RESTORE_INTENT","PURGE_INTENT","QUARANTINED"):return state
        source=self._source(row["relative_path"]);destination=self._destination(identifier)
        source_present=source.exists();destination_present=destination.exists()
        if not source_present and not destination_present:
            # Absence is not proof that our unlink succeeded. Preserve the
            # previous state in the immutable audit and block future cleanup.
            self.checkpoint();self.before_publish()
            self._state(identifier,state,"MISSING_UNVERIFIED")
            return "MISSING_UNVERIFIED"
        if state=="QUARANTINED":
            if source_present or not destination_present:raise PermissionError("Ambiguous retention paths; manual review required")
            return state
        if state=="PURGE_INTENT":
            if source_present:raise PermissionError("Original scratch path reused; manual review required")
            self._verify(destination,row)
            if self.clock()<row["purge_after"]:raise PermissionError("Quarantine not elapsed")
            self.checkpoint();self.before_publish()
            destination.unlink()
            ContentStore._sync_directory(destination.parent)
            failure_hook("UNLINKED")
            self._state(identifier,state,"PURGED")
            return "PURGED"
        origin,target=(source,destination) if state=="MOVE_INTENT" else (destination,source)
        if origin.exists()==target.exists():raise PermissionError("Ambiguous retention paths; manual review required")
        if origin.exists():
            self._verify(origin,row)
            self.checkpoint();self.before_publish()
            origin.rename(target)
            ContentStore._sync_directory(origin.parent);ContentStore._sync_directory(target.parent)
            failure_hook("RENAMED")
        else:
            self._verify(target,row)
            self.checkpoint();self.before_publish()
        self._verify(target,row)
        next_state="QUARANTINED" if state=="MOVE_INTENT" else "RESTORED"
        self._state(identifier,state,next_state)
        return next_state

    def restore(self,identifier):
        self._idle()
        row=self._row(identifier)
        if row["state"]!="QUARANTINED":raise ValueError("Not quarantined")
        source=self._source(row["relative_path"]);destination=self._destination(identifier)
        if source.exists():raise PermissionError("Original path occupied")
        if not destination.exists():return self.recover(identifier)
        self._verify(destination,row)
        self.checkpoint();self.before_publish()
        self._state(identifier,"QUARANTINED","RESTORE_INTENT")
        return self.recover(identifier)

    def purge(self,identifier,*,failure_hook=lambda state:None):
        self._idle()
        row=self._row(identifier)
        if row["state"]!="QUARANTINED" or self.clock()<row["purge_after"]:
            raise PermissionError("Quarantine not elapsed or not eligible")
        if self._source(row["relative_path"]).exists():raise PermissionError("Original path occupied")
        destination=self._destination(identifier)
        if not destination.exists():return self.recover(identifier)
        self._verify(destination,row)
        self.checkpoint();self.before_publish()
        self._state(identifier,"QUARANTINED","PURGE_INTENT")
        failure_hook("PURGE_INTENT")
        return self.recover(identifier,failure_hook=failure_hook)

    def schedule(self):
        with transaction(self.db) as db:
            enabled,purge,last=db.execute("SELECT enabled,purge_enabled,last_attempt FROM retention_schedule WHERE singleton=1").fetchone()
        return {"enabled":bool(enabled),"purgeEnabled":bool(purge),"lastAttempt":last,"intervalSeconds":DAY}

    def configure_schedule(self,enabled,*,purge=False):
        self._idle()
        if type(enabled) is not bool or type(purge) is not bool or (purge and not enabled):
            raise ValueError("Invalid scheduled cleanup policy")
        with transaction(self.db,write=True) as db:
            db.execute("UPDATE retention_schedule SET enabled=?,purge_enabled=? WHERE singleton=1",(int(enabled),int(purge)))
            self._event(db,"schedule","ENABLED" if enabled else "DISABLED")

    def scheduled_tick(self):
        """External scheduler entry point; no daemon, no OS task registration.
        Only existing R1A scratch class, explicit opt-in, once per 24h,
        at most 25 total operations. Ambiguous intents require manual recovery.
        """
        self._idle()
        config=self.schedule()
        now=self.clock()
        if not config["enabled"]:return {"status":"DISABLED","quarantined":0,"purged":0}
        if config["lastAttempt"] is not None and now-config["lastAttempt"]<DAY:
            return {"status":"NOT_DUE","quarantined":0,"purged":0}
        with transaction(self.db,write=True) as db:
            db.execute("UPDATE retention_schedule SET last_attempt=? WHERE singleton=1",(now,))
            self._event(db,"schedule","ATTEMPT")
        report=self.report()
        records=report["quarantineRecords"]
        if any(x["state"] in ("MOVE_INTENT","RESTORE_INTENT","PURGE_INTENT","MISSING_UNVERIFIED","RESTORED_MISSING_UNVERIFIED") for x in records):
            raise PermissionError("Interrupted retention intent requires explicit recovery")
        count=removed=0
        if config["purgeEnabled"]:
            for row in records:
                if row["state"]=="QUARANTINED" and row["purge_after"]<=now:
                    if self.purge(row["id"])!="PURGED":
                        raise PermissionError("Unverified missing file; scheduled cleanup stopped")
                    removed+=1
                    if removed>=25:break
        for row in sorted(report["scratchCandidates"],key=lambda x:x["path"])[:25-removed]:
            self.quarantine(row["path"]);count+=1
        with transaction(self.db,write=True) as db:self._event(db,"schedule","COMPLETED")
        return {"status":"PASS","quarantined":count,"purged":removed}

    def maintenance(self,*,vacuum=False):
        self._idle()
        db=connect(self.db)
        try:
            if db.execute("PRAGMA quick_check").fetchone()[0]!="ok":raise ValueError("SQLite integrity check failed")
            if db.execute("PRAGMA foreign_key_check").fetchone() is not None:raise ValueError("SQLite foreign key violation")
            before=self.db.stat().st_size
            if vacuum and shutil.disk_usage(self.root).free<2*before+64*1024*1024:
                raise ValueError("Insufficient free space for VACUUM")
            self.checkpoint();self.before_publish()
            if db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]!=0:raise ValueError("SQLite checkpoint busy")
            if vacuum:db.execute("VACUUM")
            if db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]!=0:raise ValueError("SQLite checkpoint busy")
            if db.execute("PRAGMA quick_check").fetchone()[0]!="ok" or db.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise ValueError("SQLite integrity check failed after maintenance")
        finally:db.close()
        with transaction(self.db,write=True) as journal:self._event(journal,"sqlite","VACUUM" if vacuum else "CHECKPOINT")
        return {"beforeBytes":before,"afterBytes":self.db.stat().st_size,"vacuum":vacuum}
