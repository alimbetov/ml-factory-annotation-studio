"""Non-destructive CAS migration with replayable publication journal.

SQLite BLOBs remain authoritative for backup/legacy compatibility during this
phase. Each object is verified before publishing and after publication.
"""
from __future__ import annotations
from .db import PROJECT_ID, transaction, utc_now
from .images import digest
from .content_store import ContentStore


class WorkspaceContent:
    def __init__(self, workspace, db_path):
        root = workspace / "objects"
        if root.is_symlink():
            raise ValueError("Symbolic link in content store root")
        self.store = ContentStore(root)
        self.db_path = db_path

    def _state(self, sha, state):
        with transaction(self.db_path, write=True) as db:
            db.execute("""INSERT INTO content_publications(sha,state,updated_at) VALUES (?,?,?)
                ON CONFLICT(sha) DO UPDATE SET state=excluded.state,updated_at=excluded.updated_at""",
                (sha,state,utc_now()))

    def publish(self, data, sha, *, checkpoint=lambda: None, failure_hook=lambda state: None):
        if digest(data) != sha:
            raise ValueError("Source BLOB checksum mismatch")
        checkpoint()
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

    def mirror(self, *, checkpoint=lambda: None, progress=lambda message: None,
               failure_hook=lambda state: None):
        # The caller must serialize with all writes (the native worker does).
        # No dataset-wide BLOB accumulation; at most one object at a time.
        with transaction(self.db_path) as db:
            rows = db.execute("""SELECT id,source_sha,canonical_sha,source_blob IS NOT NULL AS has_source
                FROM assets WHERE project_id=? ORDER BY id""",(PROJECT_ID,)).fetchall()
        seen=set()
        for index,row in enumerate(rows,1):
            checkpoint()
            progress(f"Проверка объектов {index}/{len(rows)}")
            for kind,sha in (("source",row["source_sha"]) if row["has_source"] else ("source",None),
                             ("canonical",row["canonical_sha"])):
                if sha is None:
                    if kind=="canonical" or row["has_source"]:
                        raise ValueError("Missing object hash")
                    continue
                # Check every BLOB independently even if the digest is shared.
                column="source_blob" if kind=="source" else "canonical_blob"
                with transaction(self.db_path) as db:
                    data=db.execute(f"SELECT {column} FROM assets WHERE id=? AND project_id=?",
                                    (row["id"],PROJECT_ID)).fetchone()[0]
                if digest(data)!=sha:
                    raise ValueError("Source BLOB checksum mismatch")
                if sha not in seen:
                    self.publish(data,sha,checkpoint=checkpoint,failure_hook=failure_hook)
                    seen.add(sha)
        return len(seen)

    def incomplete(self):
        with transaction(self.db_path) as db:
            return db.execute("SELECT count(*) FROM content_publications WHERE state!='COMMITTED'").fetchone()[0]
