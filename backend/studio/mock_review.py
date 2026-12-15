"""Independent synthetic reviewer authority. No LIVE authentication claim."""
from __future__ import annotations

import json
from .db import transaction, utc_now
from .mock_catalog import MockSession, authorize, workspace_for
from .mock_submission import require
from . import cv2d_submission
from .cv2d_submission import validate_any as validate
from .images import digest

REVIEWERS = {"reviewer-plants": "plants", "reviewer-industrial": "industrial"}


class MockReview:
    def __init__(self, authority):
        self.authority = authority
        with transaction(authority.db, write=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS semantic_review_decisions (
                project TEXT NOT NULL, user_id TEXT NOT NULL, operation_id TEXT NOT NULL,
                receipt_id TEXT NOT NULL, manifest_sha TEXT NOT NULL, archive_sha TEXT NOT NULL,
                reviewer TEXT NOT NULL, decision TEXT NOT NULL
                CHECK(decision IN ('APPROVED','CHANGES_REQUESTED')),
                comment TEXT NOT NULL, decided_at TEXT NOT NULL,
                PRIMARY KEY(project,user_id,operation_id),
                FOREIGN KEY(project,user_id,operation_id)
                    REFERENCES semantic_mock_receipts(project,user_id,operation_id))""")
            db.execute("""CREATE TABLE IF NOT EXISTS semantic_review_claims (
                project TEXT NOT NULL,user_id TEXT NOT NULL,operation_id TEXT NOT NULL,
                receipt_id TEXT NOT NULL,reviewer TEXT NOT NULL,claimed_at TEXT NOT NULL,
                PRIMARY KEY(project,user_id,operation_id),
                FOREIGN KEY(project,user_id,operation_id) REFERENCES semantic_mock_receipts(project,user_id,operation_id))""")

    @staticmethod
    def _project(reviewer):
        if reviewer not in REVIEWERS:
            raise PermissionError("Independent MOCK reviewer identity required")
        return REVIEWERS[reviewer]

    @staticmethod
    def _available(db):
        return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='semantic_mock_receipts'").fetchone() is not None

    def queue(self, reviewer):
        project = self._project(reviewer)
        with transaction(self.authority.db) as db:
            if not self._available(db):
                return []
            rows = db.execute("""SELECT r.project,r.user_id,r.operation_id,r.receipt,d.decision,d.comment,d.reviewer,c.reviewer AS claimant,c.receipt_id AS claim_receipt,c.claimed_at
                FROM semantic_mock_receipts r LEFT JOIN semantic_review_decisions d
                ON d.project=r.project AND d.user_id=r.user_id AND d.operation_id=r.operation_id
                LEFT JOIN semantic_review_claims c ON c.project=r.project AND c.user_id=r.user_id AND c.operation_id=r.operation_id
                WHERE r.project=? ORDER BY r.operation_id""", (project,))
            return [dict(project=r["project"],userId=r["user_id"],operationId=r["operation_id"],
                         receipt=json.loads(r["receipt"]),decision=r["decision"] or ("IN_REVIEW" if r["claimant"] else "PENDING_REVIEW"),
                         comment=r["comment"],reviewer=r["reviewer"] or r["claimant"],claimedAt=r["claimed_at"]) for r in rows]

    def _verified(self, db, project, user, operation):
        if not self._available(db):
            raise ValueError("Unknown accepted submission")
        row = db.execute("""SELECT * FROM semantic_mock_receipts
            WHERE project=? AND user_id=? AND operation_id=?""", (project,user,operation)).fetchone()
        require(row is not None, "Unknown accepted submission")
        receipt = json.loads(row["receipt"])
        require(receipt["status"] == "MOCK_ACCEPTED" and receipt["projectId"] == project
                and receipt["userId"] == user and receipt["operationId"] == operation
                and receipt["manifestDigest"] == row["manifest_sha"]
                and receipt["archiveSha256"] == row["archive_sha"]
                and digest(row["archive"]) == row["archive_sha"], "Receipt identity mismatch")
        return row, receipt

    def package_is_cv2d(self, reviewer, user, operation):
        """Classify only a receipt-bound archive; never trust a UI format flag."""
        project=self._project(reviewer)
        with transaction(self.authority.db) as db:
            row,_=self._verified(db,project,user,operation)
            return cv2d_submission.is_v3(row["archive"])

    def own_package_is_cv2d(self,session,operation):
        self.authority.check_member(session)
        with transaction(self.authority.db) as db:
            row,_=self._verified(db,session.project_id,session.user_id,operation)
            return cv2d_submission.is_v3(row["archive"])

    def preview(self, reviewer, user, operation, *, cv2d=False):
        project = self._project(reviewer)
        with transaction(self.authority.db) as db:
            row, receipt = self._verified(db, project, user, operation)
            raw = row["archive"]
        require(cv2d_submission.is_v3(raw)==cv2d,"Explicit Universal2D reviewer required")
        info = validate(raw, self.authority.replay_session(user,project), self.authority)
        require(info["manifestDigest"] == receipt["manifestDigest"] and info["revision"] == receipt["revision"]
                and info["assetId"] == receipt["assetId"], "Accepted revision mismatch")
        return receipt, raw

    @staticmethod
    def _require_current(db,project,user,receipt):
        newer=db.execute("""SELECT 1 FROM semantic_mock_receipts WHERE project=? AND user_id=?
            AND json_extract(receipt,'$.assetId')=? AND
            CAST(json_extract(receipt,'$.revision') AS INTEGER)>? LIMIT 1""",
            (project,user,receipt["assetId"],receipt["revision"])).fetchone()
        require(newer is None,"Superseded annotation receipt")

    def claim(self,reviewer,user,operation,expected_receipt,*,cv2d=False):
        project=self._project(reviewer)
        require(reviewer!=user,"Self review forbidden")
        receipt,raw=(self.preview(reviewer,user,operation,cv2d=True) if cv2d else self.preview(reviewer,user,operation))
        info=validate(raw,self.authority.replay_session(user,project),self.authority) if cv2d else None
        require(receipt["receiptId"]==expected_receipt,"Review receipt conflict")
        with transaction(self.authority.db,write=True) as db:
            _,current=self._verified(db,project,user,operation)
            require(current==receipt,"Review receipt changed")
            self._require_current(db,project,user,receipt)
            if cv2d:cv2d_submission.assert_current(db,self.authority,MockSession(user,project),info)
            require(db.execute("""SELECT 1 FROM semantic_review_decisions
                WHERE project=? AND user_id=? AND operation_id=?""",(project,user,operation)).fetchone() is None,
                "Review already decided")
            db.execute("INSERT OR IGNORE INTO semantic_review_claims VALUES (?,?,?,?,?,?)",
                       (project,user,operation,expected_receipt,reviewer,utc_now()))
            row=db.execute("""SELECT * FROM semantic_review_claims
                WHERE project=? AND user_id=? AND operation_id=?""",(project,user,operation)).fetchone()
            require((row["receipt_id"],row["reviewer"])==(expected_receipt,reviewer),"Review claim conflict")
            return dict(row)

    def decide(self, reviewer, user, operation, expected_receipt, decision, comment, *, cv2d=False):
        project = self._project(reviewer)
        require(reviewer != user, "Self review forbidden")
        require(decision in ("APPROVED","CHANGES_REQUESTED"), "Invalid review decision")
        require(isinstance(comment,str) and len(comment) <= 2000, "Invalid review comment")
        comment = comment.strip()
        require(decision != "CHANGES_REQUESTED" or bool(comment), "Rework comment required")
        receipt,raw=(self.preview(reviewer,user,operation,cv2d=True) if cv2d else self.preview(reviewer,user,operation))
        info=validate(raw,self.authority.replay_session(user,project),self.authority) if cv2d else None
        require(receipt["receiptId"] == expected_receipt, "Review receipt conflict")
        with transaction(self.authority.db, write=True) as db:
            row, latest = self._verified(db, project, user, operation)
            require(latest == receipt, "Review receipt changed")
            existing = db.execute("""SELECT * FROM semantic_review_decisions WHERE
                project=? AND user_id=? AND operation_id=?""",(project,user,operation)).fetchone()
            if existing is not None:
                require((existing["reviewer"],existing["decision"],existing["comment"]) ==
                        (reviewer,decision,comment), "Review already decided")
                return dict(existing)
            self._require_current(db,project,user,receipt)
            claim=db.execute("""SELECT * FROM semantic_review_claims WHERE project=? AND user_id=? AND operation_id=?""",
                             (project,user,operation)).fetchone()
            require(claim is None or (claim["receipt_id"],claim["reviewer"])==(expected_receipt,reviewer),"Review claim conflict")
            if cv2d:
                require(claim is not None,"Explicit Universal2D review claim required")
                cv2d_submission.assert_current(db,self.authority,MockSession(user,project),info)
            db.execute("INSERT INTO semantic_review_decisions VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (project,user,operation,receipt["receiptId"],row["manifest_sha"],row["archive_sha"],
                        reviewer,decision,comment,utc_now()))
            return dict(db.execute("""SELECT * FROM semantic_review_decisions WHERE
                project=? AND user_id=? AND operation_id=?""",(project,user,operation)).fetchone())

    def own_decisions(self, session):
        self.authority.check_member(session)
        with transaction(self.authority.db) as db:
            return [dict(row) for row in db.execute("""SELECT * FROM semantic_review_decisions
                WHERE project=? AND user_id=? ORDER BY decided_at DESC""",(session.project_id,session.user_id))]

    def rework(self, studio, session, operation, *, cv2d=False):
        self.authority.check_member(session)
        require(studio.workspace == workspace_for(self.authority.root,session), "Foreign workspace")
        with transaction(self.authority.db) as db:
            row, receipt = self._verified(db,session.project_id,session.user_id,operation)
            raw=row["archive"]
            require(cv2d_submission.is_v3(raw)==cv2d,"Explicit Universal2D rework required")
            decision = db.execute("""SELECT * FROM semantic_review_decisions
                WHERE project=? AND user_id=? AND operation_id=?""",
                (session.project_id,session.user_id,operation)).fetchone()
            require(decision is not None and decision["decision"] == "CHANGES_REQUESTED"
                    and decision["receipt_id"] == receipt["receiptId"]
                    and decision["archive_sha"] == receipt["archiveSha256"]
                    and decision["manifest_sha"] == receipt["manifestDigest"], "No matching rework decision")
        if cv2d:
            info=cv2d_submission.validate(raw,self.authority.replay_session(session.user_id,session.project_id),self.authority)
            require((info["assetId"],info["revision"],info["manifestDigest"])==
                    (receipt["assetId"],receipt["revision"],receipt["manifestDigest"]),"Returned revision mismatch")
        # Idempotent rework record and new revision in a single workspace transaction.
        with transaction(studio.db_path,write=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS semantic_rework (
                operation_id TEXT PRIMARY KEY, asset_id TEXT NOT NULL, revision INTEGER NOT NULL,
                receipt_id TEXT NOT NULL, FOREIGN KEY(asset_id,revision)
                REFERENCES annotation_revisions(asset_id,revision))""")
            existing = db.execute("SELECT * FROM semantic_rework WHERE operation_id=?",(operation,)).fetchone()
            asset = studio._asset(db, receipt["assetId"])
            if existing is not None:
                require(existing["receipt_id"] == receipt["receiptId"] and existing["asset_id"] == asset["id"],
                        "Rework identity conflict")
                return studio._current(db,asset)
            with transaction(self.authority.db) as remote:
                self._require_current(remote,session.project_id,session.user_id,receipt)
            previous = studio._expect(db,asset,receipt["revision"])
            require(previous is not None and previous["status"] == ("DRAFT" if cv2d else "APPROVED"),
                    "Returned revision is no longer current")
            if cv2d:
                from .cv2d_revision_draft import _context
                from .project_taxonomy import TaxonomyAuthority
                from .training_class_mapping import canonical
                payload=cv2d_submission._read(raw)
                d,t=TaxonomyAuthority(self.authority).historical(session,info["taxonomySha256"])
                _,rev,provenance=_context(studio,db,session,self.authority,asset["id"],receipt["revision"],d,t)
                evidence=db.execute("SELECT * FROM cv2d_revision_drafts WHERE asset_id=? AND revision=?",
                                    (asset["id"],receipt["revision"])).fetchone()
                require(evidence is not None and canonical(rev)==payload["annotation.json"]
                        and evidence["evidence"]==payload["task-evidence.json"]
                        and evidence["evidence_sha"]==digest(evidence["evidence"])
                        and evidence["policies"]==payload["task-policies.json"]
                        and evidence["policies_sha"]==digest(evidence["policies"])
                        and evidence["provenance"]==provenance
                        and evidence["provenance_sha"]==digest(provenance)
                        and asset["canonical_blob"]==payload["images/canonical.png"],
                        "Returned Universal2D revision differs from accepted package")
            new_revision = receipt["revision"] + 1
            from .semantic_binding import image_disposition
            from . import typed_attributes
            objects=json.loads(previous["objects_json"])
            studio._insert_revision(db,asset["id"],new_revision,"DRAFT",objects,session.user_id,
                disposition=image_disposition(db,asset["id"],receipt["revision"],objects),
                attributes=typed_attributes.read(db,asset["id"],receipt["revision"]))
            # New revision deliberately has no task evidence; all task claims
            # must be reconfirmed. Do not copy approval or previous policy pins.
            db.execute("INSERT INTO semantic_rework VALUES (?,?,?,?)",
                       (operation,asset["id"],new_revision,receipt["receiptId"]))
            return studio._current(db,asset)
