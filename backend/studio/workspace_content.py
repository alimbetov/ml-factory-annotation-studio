"""Non-destructive CAS migration with replayable publication journal.

SQLite BLOBs remain authoritative for backup/legacy compatibility during this
phase. Each object is verified before publishing and after publication.
"""
from __future__ import annotations
import hashlib
import json
from threading import Lock
from contextlib import ExitStack
from .db import PROJECT_ID, transaction, utc_now
from .images import digest
from .storage_inventory import require_ingest_capacity
from .content_store import ContentStore, CHUNK, MAX_OBJECT_BYTES


class WorkspaceContent:
    def __init__(self, workspace, db_path):
        root = workspace / "objects"
        if root.is_symlink():
            raise ValueError("Symbolic link in content store root")
        self.store = ContentStore(root)
        self.db_path = db_path
        self._publication_lock = Lock()
        self._mirror_lock = Lock()

    def _state(self, sha, state):
        with transaction(self.db_path, write=True) as db:
            if state=="INTENT":
                # Explicit replay starts a new verification attempt, including
                # previously committed objects; never trust the journal alone.
                db.execute("""INSERT INTO content_publications(sha,state,updated_at) VALUES (?,?,?)
                    ON CONFLICT(sha) DO UPDATE SET state=excluded.state,updated_at=excluded.updated_at""",
                    (sha,state,utc_now()))
                return
            allowed={"WRITTEN":("INTENT",),"PUBLISHED":("INTENT","WRITTEN"),
                     "COMMITTED":("PUBLISHED",)}[state]
            placeholders=",".join("?" for _ in allowed)
            result=db.execute(f"""UPDATE content_publications SET state=?,updated_at=?
                WHERE sha=? AND state IN ({placeholders})""",(state,utc_now(),sha,*allowed))
            if result.rowcount!=1:
                raise ValueError("Invalid publication journal state")

    def publish(self, data, sha, *, checkpoint=lambda: None, failure_hook=lambda state: None):
        if not self._publication_lock.acquire(blocking=False):
            raise RuntimeError("CAS publication already running")
        try:
            return self._publish(data,sha,checkpoint,failure_hook)
        finally:
            self._publication_lock.release()

    def _publish(self, data, sha, checkpoint, failure_hook):
        if digest(data) != sha:
            raise ValueError("Source BLOB checksum mismatch")
        checkpoint()
        if not self.store.path_for(sha).exists():
            require_ingest_capacity(self.store.root,estimated_bytes=len(data))
        # Existing objects are verified, not overwritten. The journal is durable
        # at every boundary; a replay after crash is safe even if file exists.
        self._state(sha,"INTENT")
        failure_hook("INTENT")
        def written():
            self._state(sha,"WRITTEN")
            failure_hook("WRITTEN")
            checkpoint()
        actual = self.store.put(data,on_written=written)
        if actual != sha:
            raise ValueError("Publication checksum mismatch")
        self._state(sha,"PUBLISHED")
        failure_hook("PUBLISHED")
        self.store.verify(sha,expected_size=len(data),checkpoint=checkpoint)
        self._state(sha,"COMMITTED")
        failure_hook("COMMITTED")

    def _mirror_blob(self, identifier, column, sha, seen, checkpoint, failure_hook):
        # The workspace writer boundary must remain held by the caller.
        with ExitStack() as snapshot:
            db=snapshot.enter_context(transaction(self.db_path))
            hash_column={"source_blob":"source_sha","canonical_blob":"canonical_sha"}[column]
            row=db.execute(f"SELECT rowid,length({column}),{hash_column} FROM assets WHERE id=? AND project_id=?",
                           (identifier,PROJECT_ID)).fetchone()
            if row is None or row[1] is None:
                raise ValueError("Missing source BLOB")
            rowid,size,current_sha=row
            if current_sha!=sha:
                raise ValueError("Source BLOB authority changed")
            if size>MAX_OBJECT_BYTES:
                raise ValueError("Content object exceeds budget")
            stream=snapshot.enter_context(db.blobopen("assets",column,rowid,readonly=True))
            existing=self.store.path_for(sha).exists()
            if sha not in seen and not existing:
                require_ingest_capacity(self.store.root,estimated_bytes=size)
            if sha in seen or existing or size==0:
                checksum=hashlib.sha256()
                while True:
                    checkpoint()
                    chunk=stream.read(CHUNK)
                    if not chunk:
                        break
                    checksum.update(chunk)
                if checksum.hexdigest()!=sha:
                    raise ValueError("Source BLOB checksum mismatch")
                if sha in seen:
                    snapshot.close()
                    with transaction(self.db_path) as current_db:
                        current=current_db.execute(
                            f"SELECT {hash_column},length({column}) FROM assets WHERE id=? AND project_id=?",
                            (identifier,PROJECT_ID)).fetchone()
                        if current is None or tuple(current)!=(sha,size):
                            raise ValueError("Source BLOB authority changed")
                    return
                snapshot.close()

            checkpoint()
            if existing:
                self._state(sha,"INTENT")
                failure_hook("INTENT")
                # Legacy API retains directory sync and existing-object verification.
                self.store.finish_existing(sha,size,checkpoint=checkpoint)
            elif size==0:
                self._state(sha,"INTENT")
                failure_hook("INTENT")
                def empty_written():
                    self._state(sha,"WRITTEN")
                    failure_hook("WRITTEN")
                    checkpoint()
                if self.store.put(b"",on_written=empty_written)!=sha:
                    raise ValueError("Publication checksum mismatch")
            else:
                def written():
                    # put_stream has consumed, hashed and fsynced the staging file.
                    snapshot.close()
                    self._state(sha,"INTENT")
                    failure_hook("INTENT")
                    checkpoint()
                    self._state(sha,"WRITTEN")
                    failure_hook("WRITTEN")
                    checkpoint()
                self.store.put_stream(stream,expected_sha=sha,expected_size=size,
                                      checkpoint=checkpoint,on_written=written,
                                      legacy_mirror_scratch=True)
            self._state(sha,"PUBLISHED")
            failure_hook("PUBLISHED")
            self.store.verify(sha,expected_size=size,checkpoint=checkpoint)
        # Release the BLOB handle and read snapshot before committing journal
        # authority. Check the current reference in the same write transaction.
        checkpoint()
        with transaction(self.db_path,write=True) as db:
            current=db.execute(f"SELECT {hash_column},length({column}) FROM assets WHERE id=? AND project_id=?",
                               (identifier,PROJECT_ID)).fetchone()
            if current is None or tuple(current)!=(sha,size):
                raise ValueError("Source BLOB authority changed")
            result=db.execute("""UPDATE content_publications SET state='COMMITTED',updated_at=?
                WHERE sha=? AND state='PUBLISHED'""",(utc_now(),sha))
            if result.rowcount!=1:
                raise ValueError("Invalid publication journal state")
        failure_hook("COMMITTED")

    def _inventory(self, checkpoint):
        """Bounded-memory reference fingerprint; not a substitute for writer serialization."""
        checksum=hashlib.sha256()
        count=0
        with transaction(self.db_path) as db:
            rows=db.execute("""SELECT id,source_sha,canonical_sha,length(source_blob),
                length(canonical_blob) FROM assets WHERE project_id=? ORDER BY id""",(PROJECT_ID,))
            for row in rows:
                checkpoint()
                checksum.update(json.dumps(tuple(row),separators=(",",":")).encode("utf-8"))
                checksum.update(b"\n")
                count+=1
        return count,checksum.hexdigest()

    def mirror(self, *, checkpoint=lambda: None, progress=lambda message: None,
               failure_hook=lambda state: None):
        if not self._mirror_lock.acquire(blocking=False):
            raise RuntimeError("CAS mirror already running")
        try:
            return self._mirror(checkpoint,progress,failure_hook)
        finally:
            self._mirror_lock.release()

    def _mirror(self, checkpoint, progress, failure_hook):
        # The caller must serialize with all writes (the native worker does).
        # Bound metadata batches without changing the journal or BLOB authority.
        total,inventory=self._inventory(checkpoint)
        seen=set()
        last_id=None
        index=0
        while True:
            checkpoint()
            with transaction(self.db_path) as db:
                query="""SELECT id,source_sha,canonical_sha,source_blob IS NOT NULL AS has_source
                    FROM assets WHERE project_id=?"""
                params=(PROJECT_ID,)
                if last_id is not None:
                    query+=" AND id>?"
                    params+=(last_id,)
                rows=db.execute(query+" ORDER BY id LIMIT 128",params).fetchall()
            if not rows:
                break
            for row in rows:
                index+=1
                checkpoint()
                progress(f"Проверка объектов {index}/{total}")
                for kind,sha in (("source",row["source_sha"]) if row["has_source"] else ("source",None),
                                 ("canonical",row["canonical_sha"])):
                    if sha is None:
                        if kind=="canonical" or row["has_source"]:
                            raise ValueError("Missing object hash")
                        continue
                    # Check every BLOB independently even if the digest is shared.
                    column="source_blob" if kind=="source" else "canonical_blob"
                    self._mirror_blob(row["id"],column,sha,seen,checkpoint,failure_hook)
                    seen.add(sha)
            last_id=rows[-1]["id"]
        if self._inventory(checkpoint)!=(total,inventory):
            raise ValueError("Source inventory changed during CAS mirror")
        return len(seen)

    def incomplete(self):
        with transaction(self.db_path) as db:
            return db.execute("SELECT count(*) FROM content_publications WHERE state!='COMMITTED'").fetchone()[0]
