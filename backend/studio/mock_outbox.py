"""Durable local outbox plus separate simulated authority receipt ledger.

No network, upload progress, HTTP retry or independent review claim.
The frozen ZIP is the authority's exact accepted byte sequence.
"""
from __future__ import annotations

import json
import uuid
from .db import transaction, utc_now, latest_revision
from .images import digest
from .mock_catalog import authorize, workspace_for
from .mock_submission import build, validate, require, geometry_wire
from .semantic_binding import revision_binding, labels_for
from .geometry import validate_objects


class MockOutbox:
    def __init__(self, studio, session, authority):
        authorize(session)
        if studio.workspace != workspace_for(authority.root, session):
            raise PermissionError("Outbox workspace mismatch")
        self.studio, self.session, self.authority = studio, session, authority
        with transaction(studio.db_path, write=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS semantic_outbox (
                id TEXT PRIMARY KEY, asset_id TEXT NOT NULL REFERENCES assets(id),
                revision INTEGER NOT NULL, manifest_sha TEXT NOT NULL, archive_sha TEXT NOT NULL,
                archive BLOB NOT NULL, task_id TEXT NOT NULL, state TEXT NOT NULL
                CHECK(state IN ('STAGED','COMMIT_UNKNOWN','ACCEPTED','CANCELLED')),
                receipt TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                UNIQUE(asset_id,revision))""")
        with transaction(authority.db, write=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS semantic_mock_receipts (
                project TEXT NOT NULL, user_id TEXT NOT NULL, operation_id TEXT NOT NULL,
                manifest_sha TEXT NOT NULL, archive_sha TEXT NOT NULL, archive BLOB NOT NULL,
                receipt TEXT NOT NULL, PRIMARY KEY(project,user_id,operation_id))""")

    def _row(self, db, operation_id):
        row = db.execute("SELECT * FROM semantic_outbox WHERE id=?", (operation_id,)).fetchone()
        if row is None:
            raise ValueError("Unknown outbox operation")
        return row

    def jobs(self):
        with transaction(self.studio.db_path) as db:
            return [dict(row) for row in db.execute("""SELECT id,asset_id,revision,manifest_sha,archive_sha,
                length(archive) AS size_bytes,task_id,state,receipt,created_at,updated_at
                FROM semantic_outbox ORDER BY created_at DESC""")]

    def _summary(self, operation_id):
        return next(r for r in self.jobs() if r["id"] == operation_id)

    def stage(self, identifier, revision):
        with transaction(self.studio.db_path) as db:
            existing = db.execute("SELECT id FROM semantic_outbox WHERE asset_id=? AND revision=?",
                                  (identifier,revision)).fetchone()
        if existing:
            return self._summary(existing["id"])
        raw = build(self.studio, self.session, self.authority, identifier, revision)
        info = validate(raw, self.session, self.authority)
        operation = str(uuid.uuid4())
        with transaction(self.studio.db_path, write=True) as db:
            existing = db.execute("SELECT id FROM semantic_outbox WHERE asset_id=? AND revision=?",
                                  (identifier,revision)).fetchone()
            if existing:
                operation = existing["id"]
            else:
                latest = latest_revision(db, identifier)
                require(latest is not None and latest["revision"] == revision and latest["status"] == "APPROVED",
                        "Revision changed before freeze")
                now = utc_now()
                db.execute("INSERT INTO semantic_outbox VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                           (operation,identifier,revision,info["manifestDigest"],info["archiveSha256"],
                            raw,info["taskId"],"STAGED",None,now,now))
        return self._summary(operation)

    def cancel(self, operation_id):
        with transaction(self.studio.db_path, write=True) as db:
            row = self._row(db, operation_id)
            require(row["state"] == "STAGED", "Only uncommitted staged operation may be cancelled")
            db.execute("UPDATE semantic_outbox SET state='CANCELLED',updated_at=? WHERE id=?",
                       (utc_now(),operation_id))

    def _existing(self, db, row):
        stored = db.execute("""SELECT * FROM semantic_mock_receipts
            WHERE project=? AND user_id=? AND operation_id=?""",
            (self.session.project_id,self.session.user_id,row["id"])).fetchone()
        if stored is None:
            return None
        require(stored["manifest_sha"] == row["manifest_sha"] and
                stored["archive_sha"] == row["archive_sha"] and
                digest(stored["archive"]) == row["archive_sha"], "MOCK idempotency conflict")
        return json.loads(stored["receipt"])

    def send(self, operation_id, *, after_authority_commit=lambda: None):
        authorize(self.session)
        with transaction(self.studio.db_path, write=True) as db:
            row = dict(self._row(db, operation_id))
            require(row["state"] != "CANCELLED", "Cancelled operation")
            require(digest(row["archive"]) == row["archive_sha"], "Frozen archive corrupted")
            if row["state"] == "ACCEPTED":
                return json.loads(row["receipt"])
            # Preserve uncertain state across failures and restart. Retry reconciles
            # the same key before checking whether the editable revision changed.
            db.execute("UPDATE semantic_outbox SET state='COMMIT_UNKNOWN',updated_at=? WHERE id=?",
                       (utc_now(),operation_id))
        with transaction(self.authority.db) as db:
            receipt = self._existing(db, row)
        if receipt is None:
            info = validate(row["archive"], self.session, self.authority)
            require(info["manifestDigest"] == row["manifest_sha"] and info["archiveSha256"] == row["archive_sha"]
                    and info["assetId"] == row["asset_id"] and info["revision"] == row["revision"]
                    and info["taskId"] == row["task_id"], "Frozen operation identity mismatch")
            # Hold local write lock across simulated authority commit so latest
            # revision cannot change before acceptance. No reverse lock ordering.
            with transaction(self.studio.db_path, write=True) as db:
                latest = latest_revision(db, row["asset_id"])
                require(latest is not None and latest["revision"] == row["revision"]
                        and latest["status"] == "APPROVED", "Stale revision; do not publish")
                asset = self.studio._asset(db, row["asset_id"])
                bound = revision_binding(db, row["asset_id"], row["revision"])
                require(bound is not None and bound["sha"] == info["taxonomySha256"]
                        and json.loads(bound["material_json"]) == info["materialCategoryIds"]
                        and asset["canonical_sha"] == info["imageSha256"]
                        and digest(asset["canonical_blob"]) == info["imageSha256"],
                        "Frozen material changed")
                objects = validate_objects(json.loads(latest["objects_json"]), asset["width"], asset["height"],
                                           labels_for(db, row["asset_id"]))
                require(info["instances"] == [{"instanceId":o["id"],"categoryId":o["categoryId"],
                                                "iscrowd":0,"geometry":geometry_wire(o)} for o in objects],
                        "Frozen annotation changed")
                with transaction(self.authority.db, write=True) as remote:
                    receipt = self._existing(remote, row)
                    if receipt is None:
                        lease = remote.execute("SELECT owner,expires FROM leases WHERE project=? AND task=?",
                                               (self.session.project_id,info["taskId"])).fetchone()
                        require(lease is not None and lease["owner"] == self.session.user_id
                                and lease["expires"] > self.authority.clock(), "Active MOCK lease required")
                        receipt = {"receiptId":str(uuid.uuid4()),"operationId":operation_id,
                                   "mode":"MOCK","status":"MOCK_ACCEPTED","reviewStatus":"PENDING_REVIEW",
                                   "reviewImplemented":False,"projectId":self.session.project_id,
                                   "userId":self.session.user_id,"assetId":row["asset_id"],
                                   "revision":row["revision"],"manifestDigest":row["manifest_sha"],
                                   "archiveSha256":row["archive_sha"],"createdAt":utc_now()}
                        remote.execute("INSERT INTO semantic_mock_receipts VALUES (?,?,?,?,?,?,?)",
                            (self.session.project_id,self.session.user_id,operation_id,row["manifest_sha"],
                             row["archive_sha"],row["archive"],json.dumps(receipt)))
        after_authority_commit()
        with transaction(self.studio.db_path, write=True) as db:
            db.execute("UPDATE semantic_outbox SET state='ACCEPTED',receipt=?,updated_at=? WHERE id=?",
                       (json.dumps(receipt),utc_now(),operation_id))
        return receipt
