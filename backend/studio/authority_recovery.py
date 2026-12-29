"""Owner-directed OFFLINE MOCK authority snapshot and isolated recovery.

SQLite remains authoritative. This engineering tool snapshots every existing
scope, not an arbitrary subset, and reconstructs the referenced image CAS.
The separately retained manifest SHA is the trust anchor. Owner is an explicit
operator label, NOT authentication. Stop every client before taking a backup.
Unknown files and unreferenced CAS are never deleted or silently admitted.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack, closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile

from filelock import FileLock

from .content_store import ContentStore, MAX_OBJECT_BYTES, _publish_no_replace
from .db import _check_runtime_schema, connect, transaction
from .mock_catalog import MEMBERS, PROJECTS
from .mock_submission import strict_json
from .retention import file_stat, ordinary
from .storage_inventory import AUTHORITY_ROLES, require_ingest_capacity
from .workspace_restore import SHA, _require_closed_backup, restore_workspace, verify_database

SCHEMA = "MOCK_AUTHORITY_RECOVERY_1"
AUTHORITY = "mock-authority.sqlite3"
MANIFEST = "manifest.json"
CHUNK = 1024*1024
# Match the existing shared authority inventory, including every declared BLOB.
ROLE_DIGESTS = {
    ("mock_local_images","raw"):("sha","size"),
    ("mock_local_videos","raw"):("sha","size"),
    ("semantic_mock_receipts","archive"):("archive_sha",None),
    ("authority_taxonomy_versions","payload"):("sha",None),
    ("mock_dataset_versions","manifest"):("manifest_sha",None),
    ("team_sources","raw"):("sha","size"),
    ("mock_dataset_delivery","archive"):("archive_sha",None),
    ("mock_dataset_delivery","summary"):("summary_sha",None),
    ("mock_train_candidates","image"):("image_sha",None),
    ("mock_train_candidates","metadata"):("metadata_sha",None),
    ("cv2d_policy_versions","payload"):("sha",None),
}


def _owner(owner):
    if not isinstance(owner,str) or not owner.strip() or len(owner)>128 or any(ord(c)<32 for c in owner):
        raise ValueError("Explicit recovery owner required")
    return owner


def _key(user,project):
    return hashlib.sha256(("MOCK\0"+user+"\0"+project).encode()).hexdigest()


def _directory(path):
    path=Path(path).expanduser().absolute()
    for part in (path,*path.parents):
        # The platform's standard aliases are handled by resolve; no arbitrary
        # symbolic links/junctions are accepted along the selected path.
        if os.sys.platform=="darwin" and str(part) in ("/tmp","/var") and part.resolve()==Path("/private"+str(part)):
            continue
        if part.is_symlink() or getattr(part,"is_junction",lambda:False)():
            raise ValueError("Unsafe recovery path")
    return path.resolve()


def _destination(path,source):
    path=_directory(path)
    if os.path.lexists(path) or not path.parent.is_dir() or path==source or source in path.parents:
        raise ValueError("Recovery destination must be new and outside source")
    for parent in (path.parent,*path.parent.parents):
        if any(os.path.lexists(parent/name) for name in (AUTHORITY,"studio.sqlite3",".studio.lock","scope.json")):
            raise ValueError("Recovery destination inside application storage")
    return path


def _file_hash(path,checkpoint):
    before=file_stat(path)
    sha=hashlib.sha256()
    size=0
    with path.open("rb") as stream:
        while chunk:=stream.read(CHUNK):
            checkpoint();sha.update(chunk);size+=len(chunk)
    after=file_stat(path)
    def identity(s):return (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)
    if identity(before)!=identity(after) or size!=before.st_size or size<=0:
        raise ValueError("Recovery file changed or empty")
    return {"sha256":sha.hexdigest(),"sizeBytes":size}


def _read_db(path):
    return sqlite3.connect(path.absolute().as_uri()+"?mode=ro",uri=True,timeout=0)


def _verify_authority(db,checkpoint,*,keypoint=False):
    _check_runtime_schema(db,AUTHORITY,keypoint_readonly=keypoint)
    if db.execute("PRAGMA integrity_check").fetchone()[0]!="ok" or db.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise ValueError("Authority database integrity failure")
    tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not {"leases","mock_local_images","mock_local_videos","team_membership","team_sources","team_events"}<=tables:
        raise ValueError("Not a MOCK authority database")
    if set(ROLE_DIGESTS)!=set(AUTHORITY_ROLES):
        raise ValueError("Authority recovery role coverage changed")
    for table in tables:
        # Reject new declared binary roles until classified, rather than
        # silently qualify them. Quote identifiers from SQLite safely.
        quoted='"'+table.replace('"','""')+'"'
        for _,column,kind,*_ in db.execute(f"PRAGMA table_info({quoted})"):
            if kind.upper()=="BLOB" and (table,column) not in ROLE_DIGESTS:
                raise ValueError("Unclassified authority BLOB role")
    for (table,column),(digest_column,size_column) in ROLE_DIGESTS.items():
        if table not in tables:continue
        declared_size=size_column or f"length({column})"
        for rowid,kind,size,expected,declared in db.execute(
                f"SELECT rowid,typeof({column}),length({column}),{digest_column},{declared_size} FROM {table}"):
            checkpoint()
            if kind!="blob" or type(size) is not int or size<=0 or declared!=size or not isinstance(expected,str) or not SHA.fullmatch(expected):
                raise ValueError("Authority BLOB descriptor mismatch: "+table+"."+column)
            sha=hashlib.sha256()
            with db.blobopen(table,column,rowid,readonly=True) as blob:
                while chunk:=blob.read(CHUNK):checkpoint();sha.update(chunk)
            if sha.hexdigest()!=expected:
                raise ValueError("Authority BLOB SHA-256 mismatch: "+table+"."+column)


def _verify_authority_receipts(db,scope_keys,checkpoint):
    """Reject missing extant scoped data and inconsistent receipt identity."""
    tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for table in ("mock_local_images","mock_local_videos","semantic_mock_receipts"):
        if table not in tables:continue
        for project,user in db.execute(f"SELECT DISTINCT project,user_id FROM {table}"):
            checkpoint()
            if user not in MEMBERS or project not in PROJECTS or _key(user,project) not in scope_keys:
                raise ValueError("Authority references missing local scope; reconciliation required")
    if "semantic_mock_receipts" not in tables:return
    for project,user,operation,manifest,sha,raw in db.execute(
            "SELECT project,user_id,operation_id,manifest_sha,archive_sha,receipt FROM semantic_mock_receipts"):
        checkpoint()
        receipt=strict_json(raw.encode())
        expected={"status":"MOCK_ACCEPTED","projectId":project,"userId":user,
                  "operationId":operation,"manifestDigest":manifest,"archiveSha256":sha}
        if (not isinstance(receipt,dict) or any(receipt.get(k)!=v for k,v in expected.items())
                or not isinstance(receipt.get("receiptId"),str) or not receipt["receiptId"]):
            raise ValueError("Authority receipt identity mismatch")
    for table in ("semantic_review_decisions","semantic_review_claims"):
        if table not in tables:continue
        extra=(" OR d.manifest_sha IS NOT r.manifest_sha OR d.archive_sha IS NOT r.archive_sha"
               if table=="semantic_review_decisions" else "")
        if db.execute(f"""SELECT 1 FROM {table} d JOIN semantic_mock_receipts r
              ON r.project=d.project AND r.user_id=d.user_id AND r.operation_id=d.operation_id
              WHERE d.receipt_id IS NOT json_extract(r.receipt,'$.receiptId') {extra} LIMIT 1""").fetchone():
            raise ValueError("Authority review receipt identity mismatch")


def _scope_inventory(db,key):
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='project_workflow_scope'").fetchone() is None:
        raise ValueError("Unbound MOCK scope")
    rows=db.execute("SELECT project_id,user_id FROM project_workflow_scope").fetchall()
    if len(rows)!=1:raise ValueError("Invalid MOCK scope identity")
    project,user=rows[0]
    if user not in MEMBERS or project not in PROJECTS or _key(user,project)!=key:
        raise ValueError("Foreign MOCK scope identity")
    if db.execute("SELECT 1 FROM assets WHERE project_id!='demo-project' LIMIT 1").fetchone():
        raise ValueError("Unclassified CAS project")
    refs={}
    for column,sha_col in (("source_blob","source_sha"),("canonical_blob","canonical_sha")):
        for sha,size in db.execute(f"SELECT {sha_col},length({column}) FROM assets WHERE {column} IS NOT NULL"):
            if not isinstance(sha,str) or not SHA.fullmatch(sha) or type(size) is not int or not 0<size<=MAX_OBJECT_BYTES:
                raise ValueError("CAS reference exceeds supported recovery descriptor")
            if sha in refs and refs[sha]!=size:raise ValueError("Conflicting CAS reference size")
            refs[sha]=size
    return {"userId":user,"projectId":project,"cas":refs}


def _scope_paths(root):
    scopes=root/"scopes"
    if not os.path.lexists(scopes):return {}
    ordinary(scopes)
    if not scopes.is_dir():raise ValueError("Invalid authority scopes directory")
    allowed={_key(user,project) for user in MEMBERS for project in PROJECTS}
    result={}
    for path in scopes.iterdir():
        ordinary(path)
        if path.name not in allowed or not path.is_dir():
            raise ValueError("Unknown authority scope; manual reconciliation required")
        file_stat(path/"studio.sqlite3")
        result[path.name]=path/"studio.sqlite3"
    return result


def _check_cross_scope(authority,scope,user,project):
    """An ACCEPTED local outbox must have its original shared receipt."""
    if not scope.execute("SELECT 1 FROM sqlite_master WHERE name='semantic_outbox'").fetchone():
        return
    for operation,manifest,sha,receipt in scope.execute(
            "SELECT id,manifest_sha,archive_sha,receipt FROM semantic_outbox WHERE state='ACCEPTED'"):
        if not authority.execute("SELECT 1 FROM sqlite_master WHERE name='semantic_mock_receipts'").fetchone():
            raise ValueError("Accepted local operation missing authority receipt")
        row=authority.execute("""SELECT manifest_sha,archive_sha,receipt FROM semantic_mock_receipts
            WHERE project=? AND user_id=? AND operation_id=?""",(project,user,operation)).fetchone()
        if row is None or row[:2]!=(manifest,sha) or strict_json(row[2].encode())!=strict_json(receipt.encode()):
            raise ValueError("Accepted local operation disagrees with authority receipt")


def _snapshot(source,target,checkpoint):
    with closing(_read_db(source)) as inp, closing(sqlite3.connect(target)) as out:
        inp.backup(out,pages=128,progress=lambda *_:checkpoint())
        out.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        if out.execute("PRAGMA journal_mode=DELETE").fetchone()[0].lower()!="delete":
            raise ValueError("Recovery snapshot did not leave WAL mode")
    with closing(sqlite3.connect(target)) as db:
        if db.execute("PRAGMA journal_mode").fetchone()[0].lower()!="delete":
            raise ValueError("Recovery snapshot did not remain in DELETE mode")
    # macOS SQLite can leave an orphaned -shm file after a WAL backup has
    # switched to DELETE mode. It contains no database pages. Remove only
    # this snapshot's own regular sidecar after both connections are closed;
    # the unchanged restore guard still rejects any WAL or journal sidecar.
    shm=Path(str(target)+"-shm")
    if shm.exists() and not os.path.lexists(str(target)+"-wal"):
        file_stat(shm)
        shm.unlink()
    _require_closed_backup(target)
    with target.open("r+b") as stream:os.fsync(stream.fileno())


def _sync_tree(root):
    for path,dirs,_ in os.walk(root,topdown=False):
        ContentStore._sync_directory(Path(path))


def backup_authority(source,destination,*,owner,offline,checkpoint=lambda:None):
    """All known scopes, authority writer reservation, per-scope exclusive locks."""
    return _backup_authority(source,destination,owner=owner,offline=offline,checkpoint=checkpoint,keypoint=False)


def _backup_authority(source,destination,*,owner,offline,checkpoint,keypoint,active_studio=None):
    _owner(owner)
    if offline is not True:raise ValueError("Owner must stop all MOCK clients")
    root=ordinary(_directory(source)); dest=_destination(destination,root)
    auth=root/AUTHORITY
    file_stat(auth)
    allowed={AUTHORITY,AUTHORITY+"-wal",AUTHORITY+"-shm",AUTHORITY+"-journal","scopes"}
    if any(p.name not in allowed for p in root.iterdir()):
        raise ValueError("Unknown authority root entries; manual reconciliation required")
    scope_paths=_scope_paths(root)
    active_path=None
    if active_studio is not None:
        # Only the live, process-held Studio lock may be borrowed by the
        # modal MOCK bootstrap. Other scopes still require exclusive locks.
        from .service import Studio
        if (keypoint or not isinstance(active_studio,Studio) or active_studio.lock is None
                or not active_studio.lock.is_locked or active_studio.db_path not in scope_paths.values()
                or Path(active_studio.lock.lock_file)!=active_studio.workspace/".studio.lock"):
            raise ValueError("KEYPOINT_BOOTSTRAP_ACTIVE_STUDIO_LOCK")
        active_path=active_studio.db_path
    stage=Path(tempfile.mkdtemp(prefix=".mock-backup-",dir=dest.parent))
    try:
        with ExitStack() as stack:
            # Existing Studio locks are the application writer boundary.
            for key,path in sorted(scope_paths.items()):
                lockpath=path.parent/".studio.lock"
                if os.path.lexists(lockpath):file_stat(lockpath)
                lock=active_studio.lock if path==active_path else FileLock(str(lockpath),timeout=0)
                stack.enter_context(lock.acquire(timeout=0))
            if keypoint:
                # All supported R9 workspace writers share these FileLocks;
                # the fenced authority has no admitted mutable caller.
                from .cv2d_keypoint_storage import _verify_recovery_pair
                _verify_recovery_pair(root,checkpoint=checkpoint)
            estimate=0
            # Hold writer reservations on ALL databases before the first
            # snapshot. A separate read connection performs SQLite backup.
            for path in [auth,*scope_paths.values()]:
                db=stack.enter_context(closing(_read_db(path) if keypoint else connect(path)))
                db.execute("PRAGMA busy_timeout=0")
                db.execute("BEGIN" if keypoint else "BEGIN IMMEDIATE")
                _check_runtime_schema(db,path.name,keypoint_readonly=keypoint)
                if path==active_path and db.execute(
                    "SELECT 1 FROM desktop_jobs WHERE state='RUNNING' LIMIT 1").fetchone():
                    raise ValueError("KEYPOINT_BOOTSTRAP_ACTIVE_JOB")
                estimate+=db.execute("PRAGMA page_count").fetchone()[0]*db.execute("PRAGMA page_size").fetchone()[0]
            require_ingest_capacity(dest.parent,estimated_bytes=2*estimate)
            if _scope_paths(root)!=scope_paths:raise ValueError("Authority scope set changed")
            _snapshot(auth,stage/AUTHORITY,checkpoint)
            (stage/"scopes").mkdir()
            entries={}
            with closing(_read_db(stage/AUTHORITY)) as authority:
                _verify_authority(authority,checkpoint,keypoint=keypoint)
                _verify_authority_receipts(authority,set(scope_paths),checkpoint)
                for key,path in sorted(scope_paths.items()):
                    checkpoint()
                    target=stage/"scopes"/(key+".sqlite3")
                    _snapshot(path,target,checkpoint)
                    with closing(_read_db(target)) as db:
                        if keypoint:
                            from .workspace_restore import _verify_database
                            db.execute("BEGIN")
                            _verify_database(db,checkpoint=checkpoint,allow_candidate_v8=True,
                                             allow_candidate_v9=True,keypoint=True)
                        else:
                            verify_database(db,checkpoint=checkpoint,allow_candidate_v8=True,allow_candidate_v9=True)
                        identity=_scope_inventory(db,key)
                        _check_cross_scope(authority,db,identity["userId"],identity["projectId"])
                    entries[key]={**identity,**_file_hash(target,checkpoint)}
            if _scope_paths(root)!=scope_paths:raise ValueError("Authority scope set changed")
            manifest={"schema":SCHEMA,"owner":owner,"authority":_file_hash(stage/AUTHORITY,checkpoint),"scopes":entries}
            data=json.dumps(manifest,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()
            if len(data)>CHUNK:raise ValueError("Recovery manifest limit")
            with (stage/MANIFEST).open("xb") as stream:
                stream.write(data);stream.flush();os.fsync(stream.fileno())
            _sync_tree(stage)
            checkpoint()
            _publish_no_replace(stage,dest)
            ContentStore._sync_directory(dest.parent)
            return {"bundle":str(dest),"manifestSha256":hashlib.sha256(data).hexdigest(),
                    "scopeCount":len(entries),"owner":owner,"offline":True,
                    "unreferencedAndExternalFilesIncluded":False}
    finally:
        if stage.exists():shutil.rmtree(stage)


def _descriptor(value):
    return (isinstance(value,dict) and isinstance(value.get("sha256"),str) and SHA.fullmatch(value["sha256"])
            and type(value.get("sizeBytes")) is int and value["sizeBytes"]>0)


def _load_bundle(bundle,expected_sha,owner,checkpoint):
    if not isinstance(expected_sha,str) or not SHA.fullmatch(expected_sha):raise ValueError("Independent manifest SHA-256 required")
    if {p.name for p in bundle.iterdir()}!={MANIFEST,AUTHORITY,"scopes"}:raise ValueError("Unexpected recovery bundle inventory")
    path=bundle/MANIFEST
    if file_stat(path).st_size>CHUNK:raise ValueError("Recovery manifest limit")
    with path.open("rb") as stream:data=stream.read(CHUNK+1)
    if hashlib.sha256(data).hexdigest()!=expected_sha:raise ValueError("Recovery manifest SHA-256 mismatch")
    manifest=strict_json(data)
    if not isinstance(manifest,dict) or set(manifest)!={"schema","owner","authority","scopes"} or manifest["schema"]!=SCHEMA or manifest["owner"]!=owner:
        raise ValueError("Recovery manifest schema or owner mismatch")
    entries=manifest["scopes"]
    if not isinstance(entries,dict) or len(entries)>len(MEMBERS)*len(PROJECTS) or not _descriptor(manifest["authority"]) or set(manifest["authority"])!={"sha256","sizeBytes"}:
        raise ValueError("Recovery manifest descriptor")
    scopes=ordinary(bundle/"scopes")
    for key,entry in entries.items():
        if not _descriptor(entry) or set(entry)!={"userId","projectId","cas","sha256","sizeBytes"}:
            raise ValueError("Recovery scope descriptor")
        user,project=entry["userId"],entry["projectId"]
        if not isinstance(user,str) or not isinstance(project,str) or user not in MEMBERS or project not in PROJECTS or key!=_key(user,project):
            raise ValueError("Recovery scope identity mismatch")
        refs=entry["cas"]
        if not isinstance(refs,dict) or any(not SHA.fullmatch(k) or type(v) is not int or not 0<v<=MAX_OBJECT_BYTES for k,v in refs.items()):
            raise ValueError("Recovery CAS descriptor")
    if {p.name for p in scopes.iterdir()}!={key+".sqlite3" for key in entries}:raise ValueError("Recovery scope inventory mismatch")
    for path,entry in [(bundle/AUTHORITY,manifest["authority"]),*((scopes/(k+".sqlite3"),v) for k,v in entries.items())]:
        _require_closed_backup(path)
        if _file_hash(path,checkpoint)!={k:entry[k] for k in ("sha256","sizeBytes")}:
            raise ValueError("Recovery database SHA-256 mismatch")
    return manifest


def _copy_verified_database(source,target,entry,checkpoint):
    with source.open("rb") as inp,target.open("xb") as out:
        while chunk:=inp.read(CHUNK):
            checkpoint()
            if out.write(chunk)!=len(chunk):raise OSError("Short recovery write")
        out.flush();os.fsync(out.fileno())
    if _file_hash(target,checkpoint)!={k:entry[k] for k in ("sha256","sizeBytes")}:
        raise ValueError("Restored database SHA-256 mismatch")


def restore_authority(bundle,destination,expected_sha,*,owner,checkpoint=lambda:None):
    """All-or-nothing isolated directory publication; never replace live authority."""
    _owner(owner)
    bundle=ordinary(_directory(bundle));dest=_destination(destination,bundle)
    manifest=_load_bundle(bundle,expected_sha,owner,checkpoint)
    entries=manifest["scopes"]
    estimate=manifest["authority"]["sizeBytes"]+sum(v["sizeBytes"]+sum(v["cas"].values()) for v in entries.values())
    require_ingest_capacity(dest.parent,estimated_bytes=2*estimate)
    stage=Path(tempfile.mkdtemp(prefix=".mock-restore-",dir=dest.parent))
    try:
        from .service import Studio
        (stage/"scopes").mkdir()
        reports={}
        # Restore scopes *before* the authority DB is installed in staging.
        # This preserves the existing standalone restore path boundary.
        for key,entry in sorted(entries.items()):
            source=bundle/"scopes"/(key+".sqlite3")
            scope=stage/"scopes"/key
            report=restore_workspace(source,scope,entry["sha256"],checkpoint=checkpoint,
                                     allow_candidate_v8=True,allow_candidate_v9=True)
            with Studio(scope) as studio:
                with transaction(studio.db_path) as db:
                    identity=_scope_inventory(db,key)
                    if identity!={k:entry[k] for k in ("userId","projectId","cas")}:
                        raise ValueError("Restored scope identity or CAS inventory mismatch")
                count=studio.content.mirror(checkpoint=checkpoint)
                if count!=len(entry["cas"]):raise ValueError("CAS reconstruction count mismatch")
                for sha,size in entry["cas"].items():
                    studio.content.store.verify(sha,expected_size=size,checkpoint=checkpoint)
                with transaction(studio.db_path) as db:
                    committed={r[0] for r in db.execute("SELECT sha FROM content_publications WHERE state='COMMITTED'")}
                    if committed!=set(entry["cas"]):raise ValueError("Restored CAS journal mismatch")
            reports[key]={"verifiedCASObjects":count,
                          "unrestoredManagedRecords":report["unrestoredManagedRecords"],
                          "unverifiedRetentionRecords":len(report["unverifiedRetentionRecords"]),
                          "legacyArchiveCountWithoutIndependentStoredDigest":report["legacyArchiveCountWithoutIndependentStoredDigest"]}
        source=bundle/AUTHORITY
        target=stage/AUTHORITY
        _copy_verified_database(source,target,manifest["authority"],checkpoint)
        with closing(_read_db(target)) as authority:
            _verify_authority(authority,checkpoint)
            _verify_authority_receipts(authority,set(entries),checkpoint)
            for key,entry in entries.items():
                with closing(_read_db(stage/"scopes"/key/"studio.sqlite3")) as db:
                    _check_cross_scope(authority,db,entry["userId"],entry["projectId"])
        # Verify the frozen bundle again before publication (including source
        # set and independent anchor); no mutation of any original workspace.
        _load_bundle(bundle,expected_sha,owner,checkpoint)
        _sync_tree(stage)
        checkpoint()
        _publish_no_replace(stage,dest)
        ContentStore._sync_directory(dest.parent)
        return {"status":"MOCK_AUTHORITY_AND_REFERENCED_CAS_RESTORED_ISOLATED",
                "destination":str(dest),"manifestSha256":expected_sha,"owner":owner,
                "scopes":reports,"liveAuthorityOverwritten":False,"automaticCleanup":False,
                "unreferencedAndExternalFilesRestored":False}
    finally:
        if stage.exists():shutil.rmtree(stage)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest="action",required=True)
    backup=commands.add_parser("backup")
    backup.add_argument("source");backup.add_argument("destination");backup.add_argument("--owner",required=True)
    backup.add_argument("--offline",action="store_true",help="Confirm all MOCK clients stopped")
    backup.add_argument("--keypoint",action="store_true",help="Explicit isolated R9 pair recovery")
    restore=commands.add_parser("restore")
    restore.add_argument("bundle");restore.add_argument("destination");restore.add_argument("--owner",required=True)
    restore.add_argument("--manifest-sha256",required=True)
    restore.add_argument("--keypoint",action="store_true",help="Explicit isolated R9 pair recovery")
    args=parser.parse_args()
    backup_handler,restore_handler=backup_authority,restore_authority
    if args.keypoint:
        from .cv2d_keypoint_storage import backup_keypoint_authority,restore_keypoint_authority
        backup_handler,restore_handler=backup_keypoint_authority,restore_keypoint_authority
    result=(backup_handler(args.source,args.destination,owner=args.owner,offline=args.offline)
            if args.action=="backup" else restore_handler(args.bundle,args.destination,args.manifest_sha256,owner=args.owner))
    print(json.dumps(result,indent=2,ensure_ascii=False))


if __name__=="__main__":
    main()
