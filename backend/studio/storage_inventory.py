"""Read-only storage classification; never deletion authority.
Hashes are declared references, not verified file contents. Cross-workspace
authority statistics are aggregate only. Unknown and published data protected.
"""
import os
import re
import shutil
import stat
from .db import transaction
from .retention import MAX_SCAN

SHA=re.compile(r"[0-9a-f]{64}")

# Existing roles only, not a new persisted registry.
AUTHORITY_ROLES=(
    ("mock_local_images","raw"),("mock_local_videos","raw"),
    ("semantic_mock_receipts","archive"),("authority_taxonomy_versions","payload"),
    ("mock_dataset_versions","manifest"),("team_sources","raw"),
    ("mock_dataset_delivery","archive"),("mock_dataset_delivery","summary"),
    ("mock_train_candidates","image"),("mock_train_candidates","metadata"),
    ("cv2d_policy_versions","payload"),
)

def _role_summary(db,*,checkpoint):
    """Descriptor presence only, not checksum verification or GC authority."""
    tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    roles={}
    for table,blob,sha,required in (
        ("assets","source_blob","source_sha",False),
        ("assets","canonical_blob","canonical_sha",True),
        ("video_sources","source_blob","source_sha",True),
        ("video_frames","frame_blob","frame_sha",True),
        ("semantic_outbox","archive","archive_sha",True),
        ("project_taxonomy_snapshots","payload","sha",True),
        ("mock_submissions","archive",None,True),
        ("cv2d_revision_drafts","evidence","evidence_sha",True),
        ("cv2d_revision_drafts","policies","policies_sha",True),
        ("cv2d_revision_drafts","provenance","provenance_sha",True),
    ):
        if table not in tables:continue
        result={"materialized":0,"logicalBytes":0,"provenanceOnly":0,
                "missingRequired":0,"invalidDescriptor":0,"withoutStoredDigest":0}
        if table=="mock_submissions" and any(r[1]=="archive_sha" for r in db.execute("PRAGMA table_info(mock_submissions)")):
            sha="archive_sha"
        column=sha if sha is not None else "NULL"
        for size,declared,kind in db.execute(f"SELECT length({blob}),{column},typeof({blob}) FROM {table}"):
            checkpoint()
            if size is None:
                if required:result["missingRequired"]+=1
                elif declared is not None:result["provenanceOnly"]+=1
                continue
            result["materialized"]+=1
            result["logicalBytes"]+=size
            if kind!="blob" or size<=0 or (sha is not None and not (table=="mock_submissions" and declared is None) and
                    (not isinstance(declared,str) or not SHA.fullmatch(declared))):
                result["invalidDescriptor"]+=1
            if sha is None or (table=="mock_submissions" and declared is None):result["withoutStoredDigest"]+=1
        roles[table+"."+blob]=result
    return {"scope":"DECLARED_ROLE_PRESENCE_NOT_VERIFIED_CAS_REFERENCES","roles":roles,
            "purge":"BLOCKED"}

def disk_pressure(path,*,usage=shutil.disk_usage):
    total,used,free=usage(path)
    if total<=0 or not 0<=used<=total or not 0<=free<=total:
        raise ValueError("Invalid volume statistics")
    percent=100*used/total
    return {"totalBytes":total,"usedBytes":used,"freeBytes":free,"usedPercent":round(percent,2),
            "level":"CRITICAL" if percent>=90 else "WARNING" if percent>=80 else "NORMAL"}

def require_ingest_capacity(path,*,estimated_bytes=0,usage=shutil.disk_usage):
    """Admission only for new heavy operations, never annotation saves."""
    if type(estimated_bytes) is not int or estimated_bytes<0:raise ValueError("Invalid capacity estimate")
    state=disk_pressure(path,usage=usage)
    if state["level"]=="CRITICAL" or state["freeBytes"]<512*1024**2+estimated_bytes:
        raise ValueError("Недостаточно места для новых материалов. Освободите диск; сохранение разметки не заблокировано.")
    return state

def classify_workspace_file(relative):
    if relative in ("studio.sqlite3","studio.sqlite3-wal","studio.sqlite3-shm","studio.sqlite3-journal"):return "sqlite"
    if relative.startswith("retention-quarantine/"):return "quarantine"
    if relative.startswith("objects/"):return "content_store"
    if relative.startswith("managed-v1/"):return "managed_files_protected"
    # Names are hints only, not proof of managed ownership.
    if relative.lower().endswith((".sqlite3",".db",".sqlite",".bak")):return "possible_backup_protected"
    if relative.lower().endswith((".zip",".tar",".gz",".coco.json")):return "possible_export_protected"
    if relative.startswith(("cache/","tmp/","temp/","exports/","backups/")):return "possible_managed_protected"
    return "other_protected"

def reference_graph(db_path,*,checkpoint=lambda:None):
    with transaction(db_path) as db:
        refs={}
        invalid=0
        for table,columns in (("assets",("source_sha","canonical_sha")),("video_sources",("source_sha",)),("video_frames",("frame_sha",))):
            for column in columns:
                for sha,count in db.execute(f"SELECT {column},COUNT(*) FROM {table} WHERE {column} IS NOT NULL GROUP BY {column}"):
                    checkpoint()
                    if not isinstance(sha,str) or not SHA.fullmatch(sha):
                        invalid+=count;continue
                    entry=refs.setdefault(sha,{})
                    entry[table+"."+column]=count
        publications=dict(db.execute("SELECT sha,state FROM content_publications"))
        parents=db.execute("SELECT COUNT(*) FROM assets WHERE parent_id IS NOT NULL").fetchone()[0]
        frames=db.execute("SELECT COUNT(*) FROM video_frames").fetchone()[0]
        prep=db.execute("SELECT COUNT(*) FROM preparation_recipes").fetchone()[0]
        aug=db.execute("SELECT COUNT(*) FROM augmentation_recipes").fetchone()[0]
        role_summary=_role_summary(db,checkpoint=checkpoint)
    return {"scope":"DECLARED_LOCAL_HASH_REFERENCES_NOT_GLOBAL_GC_PROOF",
            "uniqueReferencedHashes":len(refs),"referenceCount":sum(sum(x.values()) for x in refs.values()),
            "invalidHashReferences":invalid,"sharedHashes":sum(sum(x.values())>1 for x in refs.values()),
            "publicationRecords":len(publications),"publishedWithoutKnownReference":sum(k not in refs for k in publications),
            "incompletePublications":sum(x!="COMMITTED" for x in publications.values()),
            "parentEdges":parents,"videoFrameEdges":frames,"preparationEdges":prep,"augmentationRecords":aug,
            "publishedObjectPurge":"BLOCKED","references":refs,"roleSummary":role_summary}

def authority_inventory(authority,*,checkpoint=lambda:None):
    """Inventory shared authority, excluding all user scopes and LIVE directories.
    No path names, IDs, receipts or content from other users returned.
    """
    root=authority.root;path=authority.db
    if path!=root/"mock-authority.sqlite3" or path.is_symlink() or not path.is_file():
        raise PermissionError("Invalid shared authority database")
    physical={}
    skipped=0
    for name in ("mock-authority.sqlite3","mock-authority.sqlite3-wal","mock-authority.sqlite3-shm","mock-authority.sqlite3-journal"):
        p=root/name
        if p.is_symlink() or getattr(p,"is_junction",lambda:False)():raise PermissionError("Unsafe shared DB sidecar")
        if p.is_file():physical[name]=p.stat().st_size
    logical={}
    with transaction(path) as db:
        tables={row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table,column in AUTHORITY_ROLES:
            checkpoint()
            if table in tables:
                logical[table+"."+column]=db.execute(f"SELECT COALESCE(SUM(length({column})),0) FROM {table}").fetchone()[0]
    # Aggregate other authority-root entries only; do not enter sibling scopes.
    other=0;files=0;seen=0
    for p in root.iterdir():
        checkpoint()
        seen+=1
        if seen>MAX_SCAN:raise ValueError("Authority inventory limit")
        if p.name in physical:continue
        if p.is_symlink() or getattr(p,"is_junction",lambda:False)():skipped+=1;continue
        st=p.stat()
        if stat.S_ISREG(st.st_mode):other+=st.st_size;files+=1
        else:skipped+=1
    return {"scope":"SHARED_MOCK_AUTHORITY_AGGREGATE_READ_ONLY","databaseFiles":physical,
            "logicalBlobBytes":logical,"otherRootFileBytes":other,"otherRootFiles":files,
            "excludedRootEntries":skipped,"totalRootFileBytes":sum(physical.values())+other,
            "purge":"BLOCKED"}


def sqlite_health(db_path, *, checkpoint=lambda:None):
    """Read-only SQLite diagnostics; no checkpoint, VACUUM or repair."""
    from pathlib import Path
    path=Path(db_path)
    checkpoint()
    with transaction(path) as db:
        page_size=db.execute("PRAGMA page_size").fetchone()[0]
        page_count=db.execute("PRAGMA page_count").fetchone()[0]
        free_pages=db.execute("PRAGMA freelist_count").fetchone()[0]
        states=dict(db.execute("SELECT state,COUNT(*) FROM content_publications GROUP BY state"))
        checkpoint()
        result={"pageSize":page_size,"pageCount":page_count,
                "logicalBytes":page_size*page_count,"freePageBytes":page_size*free_pages,
                "schemaVersion":db.execute("PRAGMA user_version").fetchone()[0],
                "journalMode":db.execute("PRAGMA journal_mode").fetchone()[0],
                "publicationStates":states,
                "incompletePublications":sum(n for state,n in states.items() if state!="COMMITTED")}
    files={}
    for suffix in ("","-wal","-shm","-journal"):
        checkpoint()
        candidate=path.with_name(path.name+suffix)
        if candidate.is_symlink() or getattr(candidate,"is_junction",lambda:False)():
            raise ValueError("Unsafe SQLite sidecar")
        try:
            info=candidate.stat(follow_symlinks=False)
        except FileNotFoundError:
            continue
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("Invalid SQLite sidecar")
        files[candidate.name]=info.st_size
    result.update({"databaseFiles":files,"physicalBytes":sum(files.values()),
                   "disk":disk_pressure(path.parent),
                   "scope":"READ_ONLY_DIAGNOSTICS_NOT_INTEGRITY_PROOF"})
    return result
