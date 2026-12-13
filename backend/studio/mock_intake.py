"""Scoped MOCK acquisition journal. Restart replays full fixture, not HTTP Range."""
from __future__ import annotations

from dataclasses import asdict
import json
from pathlib import Path
import tempfile

from backend.studio.db import transaction, utc_now
from backend.studio.mock_catalog import (
    Source, ensure_mapping, mapped_asset, mapping_hook, verify_bytes, workspace_for,
)


class MockIntake:
    def __init__(self, studio, session, authority):
        if studio.workspace != workspace_for(authority.root, session):
            raise PermissionError("MOCK: workspace scope mismatch")
        self.studio, self.session, self.authority = studio, session, authority
        studio.enable_project_workflow(session.project_id, session.user_id)
        ensure_mapping(studio)
        with transaction(studio.db_path, write=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS mock_video_mapping (
                project TEXT NOT NULL, user_id TEXT NOT NULL, source_id TEXT NOT NULL,
                version INTEGER NOT NULL, sha TEXT NOT NULL, interval INTEGER NOT NULL,
                video_id TEXT NOT NULL REFERENCES video_sources(id),
                PRIMARY KEY(project,user_id,source_id,version,interval))""")
            db.execute("""CREATE TABLE IF NOT EXISTS mock_intake_jobs (
                source_id TEXT NOT NULL, version INTEGER NOT NULL, interval INTEGER NOT NULL,
                source_json TEXT NOT NULL, state TEXT NOT NULL, detail TEXT NOT NULL,
                updated_at TEXT NOT NULL, PRIMARY KEY(source_id,version,interval))""")
            db.execute("""UPDATE mock_intake_jobs SET state='INTERRUPTED',
                detail='Restart: verify mapping and repeat exact fixture', updated_at=?
                WHERE state IN ('QUEUED','DOWNLOADING','IMPORTING')""", (utc_now(),))

    def _key(self, source, interval):
        return (source.id, source.version, interval if source.media_type.startswith("video/") else 0)

    def _record(self, source, interval, state, detail=""):
        with transaction(self.studio.db_path, write=True) as db:
            db.execute("""INSERT INTO mock_intake_jobs VALUES (?,?,?,?,?,?,?)
                ON CONFLICT(source_id,version,interval) DO UPDATE SET
                    state=excluded.state,detail=excluded.detail,updated_at=excluded.updated_at""",
                (*self._key(source, interval), json.dumps(asdict(source), sort_keys=True),
                 state, detail[:500], utc_now()))

    def enqueue(self, sources, interval):
        if type(interval) is not int or not 1 <= interval <= 600:
            raise ValueError("Invalid extraction interval")
        sources = tuple(sources)
        for source in sources:
            if self.authority._source(self.session, source.id, source.version) != source:
                raise ValueError("MOCK: source metadata mismatch")
        with transaction(self.studio.db_path, write=True) as db:
            for source in sources:
                db.execute("""INSERT INTO mock_intake_jobs VALUES (?,?,?,?,?,?,?)
                    ON CONFLICT(source_id,version,interval) DO UPDATE SET
                        state=excluded.state,detail=excluded.detail,updated_at=excluded.updated_at""",
                    (*self._key(source, interval), json.dumps(asdict(source), sort_keys=True),
                     "QUEUED", "", utc_now()))

    def jobs(self):
        with transaction(self.studio.db_path) as db:
            return [dict(r) for r in db.execute("SELECT * FROM mock_intake_jobs ORDER BY updated_at DESC")]

    def _video_ids(self, source, interval):
        with transaction(self.studio.db_path) as db:
            row = db.execute("""SELECT m.video_id,m.sha,v.source_sha FROM mock_video_mapping m
                JOIN video_sources v ON v.id=m.video_id WHERE m.project=? AND m.user_id=?
                AND m.source_id=? AND m.version=? AND m.interval=?""",
                (self.session.project_id,self.session.user_id,source.id,source.version,interval)).fetchone()
            if row is None:
                return None
            if row["sha"] != source.sha256 or row["source_sha"] != source.sha256:
                raise ValueError("MOCK: video identity mismatch")
            ids = [r[0] for r in db.execute("SELECT asset_id FROM video_frames WHERE video_id=? ORDER BY decoded_index",
                                          (row["video_id"],))]
            if not ids:
                raise ValueError("MOCK: video mapping has no frames")
            return ids

    def _video_hook(self, source, interval):
        def insert(db, video_id, actual_sha, assets):
            if actual_sha != source.sha256 or not assets:
                raise ValueError("MOCK: video bytes changed or no frames")
            db.execute("INSERT INTO mock_video_mapping VALUES (?,?,?,?,?,?,?)",
                       (self.session.project_id,self.session.user_id,source.id,source.version,
                        actual_sha,interval,video_id))
        return insert

    def receive(self, source, interval=1, *, progress=lambda message: None):
        # Only catalog metadata from the current authorised scope is accepted.
        expected = self.authority._source(self.session, source.id, source.version)
        if expected != source:
            raise ValueError("MOCK: source metadata mismatch")
        if type(interval) is not int or not 1 <= interval <= 600:
            raise ValueError("Invalid extraction interval")
        self._record(source, interval, "QUEUED")
        try:
            self._record(source, interval, "DOWNLOADING")
            data = self.authority.download(self.session, source)
            verify_bytes(source, data)
            progress(f"{source.name}: {len(data)}/{source.size} bytes verified")
            video = source.media_type.startswith("video/")
            if video:
                ids = self._video_ids(source, interval)
            else:
                existing = mapped_asset(self.studio, self.session, source)
                ids = [existing] if existing else None
            if not ids:
                self._record(source, interval, "IMPORTING")
                from .storage_inventory import require_ingest_capacity
                require_ingest_capacity(Path(tempfile.gettempdir()),estimated_bytes=len(data))
                with tempfile.TemporaryDirectory(prefix="mlf-mock-") as directory:
                    path = Path(directory) / source.name
                    path.write_bytes(data)
                    if video:
                        assets = self.studio.import_video(path, interval, progress=progress,
                                                         on_import=self._video_hook(source, interval))
                    else:
                        assets = [self.studio.import_file(path, on_import=mapping_hook(self.session, source))]
                    ids = [a["id"] for a in assets]
            # Mapping and bytes are committed atomically; after crash before this
            # journal update the same request resolves existing mapping.
            self._record(source, interval, "AVAILABLE", f"assets={len(ids)}")
            return [self.studio.get_asset(i) for i in ids]
        except Exception as exc:
            self._record(source, interval, "FAILED", type(exc).__name__)
            raise

    def retry(self, row, *, progress=lambda message: None):
        if row["state"] not in ("FAILED", "INTERRUPTED"):
            raise ValueError("Only failed/interrupted jobs can be retried")
        source = Source(**json.loads(row["source_json"]))
        return self.receive(source, row["interval"] or 1, progress=progress)
