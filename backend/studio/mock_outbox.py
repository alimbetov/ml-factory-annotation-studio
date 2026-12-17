"""Durable local outbox plus separate simulated authority receipt ledger.

No network, upload progress or HTTP retry. Review decisions are separate.
The frozen ZIP is the authority's exact accepted byte sequence.
"""
from __future__ import annotations

import json
import io
import zipfile
import uuid
from . import typed_attributes
from .db import transaction, utc_now, latest_revision
from .images import digest
from .mock_catalog import authorize, workspace_for
from .mock_submission import build, require, geometry_wire
from . import cv2d_submission
from .cv2d_submission import validate_any as validate
from .project_taxonomy import TaxonomyAuthority
from .semantic_binding import revision_binding, labels_for, image_disposition
from .geometry import validate_objects
from .source_preparation import collect, same_json
from .sara_exchange import FORMAT as SARA_FORMAT, collect_exchange
from .source_video import resolve as resolve_video
from .source_groups import group_for
from .source_local import resolve as resolve_local, is_local
from .source_local_video import is_local_video
from . import review_workflow


class CommitBlocked(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class MockOutbox:
    def __init__(self, studio, session, authority):
        authority.check_member(session)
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
            db.execute("""CREATE TABLE IF NOT EXISTS semantic_outbox_diagnostics (
                operation_id TEXT PRIMARY KEY REFERENCES semantic_outbox(id),
                code TEXT NOT NULL, updated_at TEXT NOT NULL)""")
        with transaction(authority.db, write=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS semantic_mock_receipts (
                project TEXT NOT NULL, user_id TEXT NOT NULL, operation_id TEXT NOT NULL,
                manifest_sha TEXT NOT NULL, archive_sha TEXT NOT NULL, archive BLOB NOT NULL,
                receipt TEXT NOT NULL, PRIMARY KEY(project,user_id,operation_id))""")
        # Native scoped MOCK runtime only; standalone diagnostic editor is separate.
        self.local_sara_generation=False
        studio._mock_review_gate=self.require_sara_generation

    def require_sara_generation(self, db, identifier, revision):
        # Explicit local MOCK experimentation only. All service geometry,
        # revision, taxonomy and source checks still run. Never used by stage/send.
        self.authority.check_member(self.session)
        if self.local_sara_generation:
            return None
        return self.require_sara_approval(db,identifier,revision)

    def require_sara_approval(self, db, identifier, revision):
        return review_workflow.require_local_approved(db,self.authority,self.session,identifier,revision)

    def work_status(self, work_id):
        return review_workflow.status_for_work(self.studio,self.authority,self.session,work_id)

    def _row(self, db, operation_id):
        row = db.execute("SELECT * FROM semantic_outbox WHERE id=?", (operation_id,)).fetchone()
        if row is None:
            raise ValueError("Unknown outbox operation")
        return row

    def jobs(self):
        with transaction(self.studio.db_path) as db:
            return [dict(row) for row in db.execute("""SELECT o.id,o.asset_id,o.revision,o.manifest_sha,o.archive_sha,
                length(o.archive) AS size_bytes,o.task_id,o.state,o.receipt,o.created_at,o.updated_at,
                d.code AS error_code FROM semantic_outbox o LEFT JOIN semantic_outbox_diagnostics d
                ON d.operation_id=o.id ORDER BY o.created_at DESC""")]

    def _summary(self, operation_id):
        return next(r for r in self.jobs() if r["id"] == operation_id)

    def stage_cv2d(self,identifier,revision):
        """Explicit developer-only v3 staging via existing durable outbox."""
        return self._stage(identifier,revision,cv2d=True)

    def stage(self, identifier, revision):
        return self._stage(identifier,revision,cv2d=False)

    def _stage(self,identifier,revision,*,cv2d):
        self.authority.check_member(self.session)
        with transaction(self.studio.db_path) as db:
            if cv2d:cv2d_submission.require_submission_schema(db)
            existing = db.execute("SELECT id,archive FROM semantic_outbox WHERE asset_id=? AND revision=?",
                                  (identifier,revision)).fetchone()
        if existing:
            require(cv2d_submission.is_v3(existing["archive"])==cv2d,"Submission version conflict")
            return self._summary(existing["id"])
        raw = (cv2d_submission.build if cv2d else build)(
            self.studio,self.session,self.authority,identifier,revision)
        info = validate(raw, self.session, self.authority)
        if info["sara"] is not None:
            with transaction(self.studio.db_path) as db:
                self.require_sara_approval(db,info["sara"]["baseImageId"],info["sara"]["baseRevision"])
        operation = str(uuid.uuid4())
        with transaction(self.studio.db_path, write=True) as db:
            # Recheck after building outside the local writer transaction.
            # A concurrent v7 -> v8 migration may have changed admission even
            # when this particular material's revision is unchanged.
            if cv2d:cv2d_submission.require_submission_schema(db)
            existing = db.execute("SELECT id,archive FROM semantic_outbox WHERE asset_id=? AND revision=?",
                                  (identifier,revision)).fetchone()
            if existing:
                require(cv2d_submission.is_v3(existing["archive"])==cv2d,"Submission version conflict")
                operation = existing["id"]
            else:
                latest = latest_revision(db, identifier)
                require(latest is not None and latest["revision"] == revision and latest["status"] == ("DRAFT" if cv2d else "APPROVED"),
                        "Revision changed before freeze")
                now = utc_now()
                db.execute("INSERT INTO semantic_outbox VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                           (operation,identifier,revision,info["manifestDigest"],info["archiveSha256"],
                            raw,info["taskId"],"STAGED",None,now,now))
        return self._summary(operation)

    def preview(self, operation_id):
        with transaction(self.studio.db_path) as db:
            row = dict(self._row(db, operation_id))
        raw = row["archive"]
        require(digest(raw) == row["archive_sha"], "Frozen archive corrupted")
        info = validate(raw, self.session, self.authority)
        require(info["manifestDigest"] == row["manifest_sha"], "Frozen manifest corrupted")
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            names=("manifest.json","annotation.json","instances.coco.json","metadata.json","taxonomy.json")
            names+=("task-policies.json","task-evidence.json") if info.get("cv2d") else ("qc-report.json",)
            documents={name:json.loads(archive.read(name)) for name in names}
            return {"documents": documents, "checksums": archive.read("checksums.sha256").decode("utf-8"),
                    "image": archive.read("images/canonical.png"), "archiveSha256": row["archive_sha"]}

    @staticmethod
    def _diagnostic(db, operation_id, code):
        if code is None:
            db.execute("DELETE FROM semantic_outbox_diagnostics WHERE operation_id=?", (operation_id,))
        else:
            db.execute("""INSERT INTO semantic_outbox_diagnostics VALUES (?,?,?)
                ON CONFLICT(operation_id) DO UPDATE SET code=excluded.code,updated_at=excluded.updated_at""",
                (operation_id,code,utc_now()))

    def reopen(self, operation_id):
        """Explicitly restore cancelled frozen operation; never mint another key."""
        with transaction(self.studio.db_path, write=True) as db:
            row = self._row(db, operation_id)
            require(row["state"] == "CANCELLED", "Only cancelled operations can reopen")
            latest = latest_revision(db, row["asset_id"])
            require(latest is not None and latest["revision"] == row["revision"]
                    and latest["status"] == ("DRAFT" if cv2d_submission.is_v3(row["archive"]) else "APPROVED"),
                    "Stale revision; do not reopen")
            require(digest(row["archive"]) == row["archive_sha"], "Frozen archive corrupted")
            db.execute("UPDATE semantic_outbox SET state='STAGED',updated_at=? WHERE id=?",
                       (utc_now(),operation_id))
            self._diagnostic(db, operation_id, None)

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

    def reconcile_receipt(self,operation_id):
        """Explicit reconciliation ONLY. Never create a new receipt or resend a package."""
        self.authority.check_member(self.session)
        with transaction(self.studio.db_path,write=True) as db:
            row=dict(self._row(db,operation_id))
            require(row["state"] in ("COMMIT_UNKNOWN","ACCEPTED"),"Only unknown or accepted operations can reconcile")
            require(digest(row["archive"])==row["archive_sha"],"Frozen archive corrupted")
            with transaction(self.authority.db) as remote:
                receipt=self._existing(remote,row)
                if receipt is None:
                    require(row["state"]!="ACCEPTED","Accepted operation lacks authority receipt")
                    return None
                require((receipt["projectId"],receipt["userId"],receipt["operationId"],receipt["assetId"],
                         receipt["revision"],receipt["status"],receipt["manifestDigest"],receipt["archiveSha256"])==
                    (self.session.project_id,self.session.user_id,operation_id,row["asset_id"],row["revision"],
                     "MOCK_ACCEPTED",row["manifest_sha"],row["archive_sha"]),"Receipt identity mismatch")
                if row["receipt"]:
                    require(json.loads(row["receipt"])==receipt,"Local receipt conflict")
                db.execute("UPDATE semantic_outbox SET state='ACCEPTED',receipt=?,updated_at=? WHERE id=?",
                           (json.dumps(receipt),utc_now(),operation_id))
                self._diagnostic(db,operation_id,None)
                return receipt

    def send(self, operation_id, *, after_authority_commit=lambda: None):
        try:
            return self._send(operation_id, after_authority_commit=after_authority_commit)
        except CommitBlocked as exc:
            # Only known pre-commit rejections may leave COMMIT_UNKNOWN. Recheck
            # the receipt ledger under the same lock ordering before changing state.
            with transaction(self.studio.db_path, write=True) as db:
                row = self._row(db, operation_id)
                if row["state"] == "COMMIT_UNKNOWN":
                    with transaction(self.authority.db, write=True) as remote:
                        receipt = self._existing(remote, row)
                        if receipt is None:
                            db.execute("UPDATE semantic_outbox SET state='STAGED',updated_at=? WHERE id=?",
                                       (utc_now(),operation_id))
                            self._diagnostic(db, operation_id, exc.code)
                        else:
                            db.execute("UPDATE semantic_outbox SET state='ACCEPTED',receipt=?,updated_at=? WHERE id=?",
                                       (json.dumps(receipt),utc_now(),operation_id))
                            self._diagnostic(db, operation_id, None)
                            return receipt
            raise

    def _send(self, operation_id, *, after_authority_commit):
        self.authority.check_member(self.session)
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
            self._diagnostic(db, operation_id, None)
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
                current = self._row(db, operation_id)
                require(current["state"] == "COMMIT_UNKNOWN", "Operation state changed; retry reconciliation")
                latest = latest_revision(db, row["asset_id"])
                if latest is None or latest["revision"] != row["revision"] or latest["status"] != ("DRAFT" if info.get("cv2d") else "APPROVED"):
                    raise CommitBlocked("STALE_REVISION", "Stale revision; do not publish")
                sara=None
                if info.get("cv2d"):
                    d,t=TaxonomyAuthority(self.authority).current(self.session)
                    try:
                        require(cv2d_submission.build_from_db(self.studio,db,self.session,self.authority,
                            row["asset_id"],row["revision"],d,t)==row["archive"],
                            "Frozen Universal2D revision changed")
                    except (ValueError,PermissionError) as exc:
                        raise CommitBlocked("CV2D_CONTEXT_CHANGED",str(exc)) from exc
                else:
                    asset = self.studio._asset(db, row["asset_id"])
                    bound = revision_binding(db, row["asset_id"], row["revision"])
                    require(bound is not None and bound["sha"] == info["taxonomySha256"]
                            and json.loads(bound["material_json"]) == info["materialCategoryIds"]
                            and asset["canonical_sha"] == info["imageSha256"]
                            and digest(asset["canonical_blob"]) == info["imageSha256"],
                            "Frozen material changed")
                    root, preparation, sara = collect_exchange(db,asset,strict=self.studio.strict_standardization)
                    if root["source_format"] == "VIDEO_FRAME":
                        source, frame, _ = resolve_video(db, root, self.session)
                        expected_group = group_for(self.authority, self.session,
                            self.authority._source(self.session, source["source_id"], source["version"]))
                        origin = "LOCAL_VIDEO" if is_local_video(source["source_id"]) else "SERVER_VIDEO"
                    else:
                        source = db.execute("""SELECT * FROM mock_source_mapping WHERE asset_id=? AND project=? AND user_id=?""",
                                            (root["id"], self.session.project_id, self.session.user_id)).fetchone()
                        if source is None:
                            source = resolve_local(db, root, self.session)
                        frame, expected_group, origin = None, asset["group_id"], "SERVER_IMAGE"
                        if source is not None and info["metadataFormat"] in ("MLF_MOCK_SEMANTIC_SUBMISSION_7",SARA_FORMAT):
                            expected_group = group_for(self.authority, self.session,
                                self.authority._source(self.session, source["source_id"], source["version"]))
                        if source is not None and is_local(source["source_id"]):
                            origin = "LOCAL_IMAGE"
                            expected_group = group_for(self.authority, self.session,
                                self.authority._source(self.session, source["source_id"], source["version"]))
                    require(source is not None and source["source_id"] == info["sourceId"]
                            and source["version"] == info["sourceVersion"]
                            and source["sha"] == root["source_sha"]
                            and expected_group == info["groupId"] and origin == info["sourceOrigin"]
                            and same_json(frame, info["videoFrame"])
                            and same_json(preparation, info["preparation"])
                            and same_json(sara,info["sara"]),
                            "Frozen source lineage changed")
                    objects = validate_objects(json.loads(latest["objects_json"]), asset["width"], asset["height"],
                                               labels_for(db, row["asset_id"]))
                    require(info["attributes"] == typed_attributes.read(db,row["asset_id"],row["revision"]),
                            "Frozen semantic attributes changed")
                    require(info["imageDisposition"] == image_disposition(db,row["asset_id"],row["revision"],objects),
                            "Frozen disposition changed")
                    require(info["instances"] == [{"instanceId":o["id"],"categoryId":o["categoryId"],
                                                    "iscrowd":0,"geometry":geometry_wire(o)} for o in objects],
                            "Frozen annotation changed")
                with transaction(self.authority.db, write=True) as remote:
                    receipt = self._existing(remote, row)
                    if receipt is None:
                        try:self.authority._check_task_access(remote,self.session,info["taskId"])
                        except PermissionError as exc:raise CommitBlocked("TASK_ACCESS_REVOKED",str(exc)) from exc
                        if info.get("cv2d"):
                            try:cv2d_submission.assert_current(remote,self.authority,self.session,info)
                            except (ValueError,PermissionError) as exc:
                                raise CommitBlocked("CV2D_POLICY_AUTHORITY_CHANGED",str(exc)) from exc
                        if sara is not None and review_workflow.profile_requires_review(db,self.session,row["asset_id"],row["revision"]):
                            try:
                                expected=review_workflow.local_base_evidence(db,sara["baseImageId"],sara["baseRevision"])
                                if any(sara[k]!=v for k,v in expected.items()):
                                    raise ValueError("SARA_TEAM_LEAD_RECEIPT_MISMATCH")
                                review_workflow.require_approved(remote,self.session,sara)
                            except ValueError as exc:
                                raise CommitBlocked("SARA_TEAM_LEAD_APPROVAL_REQUIRED",str(exc)) from exc
                        active = TaxonomyAuthority.current_row(remote, self.session.project_id)
                        if active["sha"] != info["taxonomySha256"]:
                            raise CommitBlocked("TAXONOMY_VERSION_CONFLICT", "Current project taxonomy changed; explicit rebind required")
                        lease = remote.execute("SELECT owner,expires FROM leases WHERE project=? AND task=?",
                                               (self.session.project_id,info["taskId"])).fetchone()
                        if lease is None or lease["owner"] != self.session.user_id or lease["expires"] <= self.authority.clock():
                            raise CommitBlocked("LEASE_REQUIRED", "Active MOCK lease required")
                        receipt = {"receiptId":str(uuid.uuid4()),"operationId":operation_id,
                                   "mode":"MOCK","status":"MOCK_ACCEPTED","reviewStatus":"PENDING_REVIEW",
                                   "reviewImplemented":True,"projectId":self.session.project_id,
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
            self._diagnostic(db, operation_id, None)
        return receipt
