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
    return {"scope":"DECLARED_LOCAL_HASH_REFERENCES_NOT_GLOBAL_GC_PROOF",
            "uniqueReferencedHashes":len(refs),"referenceCount":sum(sum(x.values()) for x in refs.values()),
            "invalidHashReferences":invalid,"sharedHashes":sum(sum(x.values())>1 for x in refs.values()),
            "publicationRecords":len(publications),"publishedWithoutKnownReference":sum(k not in refs for k in publications),
            "incompletePublications":sum(x!="COMMITTED" for x in publications.values()),
            "parentEdges":parents,"videoFrameEdges":frames,"preparationEdges":prep,"augmentationRecords":aug,
            "publishedObjectPurge":"BLOCKED","references":refs}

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
        for table,column in (("mock_local_images","raw"),("mock_local_videos","raw"),("semantic_mock_receipts","archive"),
                             ("authority_taxonomy_versions","payload"),("mock_dataset_versions","manifest")):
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
