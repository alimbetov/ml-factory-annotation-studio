"""Bounded MOCK dataset snapshot registry. Explicit group split, no training admission."""
from __future__ import annotations

import json
import re

from .db import transaction, utc_now
from .images import digest
from .export import json_bytes
from .mock_catalog import MockSession
from .mock_review import MockReview
from .mock_submission import validate, require

SPLITS = {"TRAIN", "VAL", "TEST"}
from .sara_exchange import FORMAT as SARA_FORMAT
FORMATS = {"MLF_MOCK_SEMANTIC_SUBMISSION_"+str(i) for i in (4,5,6,7,8)}
MAX_ITEMS = 100
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z")


class MockDatasetRegistry:
    """Reviewer-only snapshot creation; immutable versions and family split locks.

    D6 evaluation policy is not approved: all snapshots are PREPARATION_ONLY.
    SARA derivatives are TRAIN-only and require independently reviewed current base receipts.
    """
    def __init__(self, authority):
        self.authority = authority
        self.review = MockReview(authority)
        with transaction(authority.db, write=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS mock_dataset_versions (
                project TEXT NOT NULL, dataset_id TEXT NOT NULL, version INTEGER NOT NULL,
                manifest BLOB NOT NULL, manifest_sha TEXT NOT NULL,
                PRIMARY KEY(project,dataset_id,version))""")
            db.execute("""CREATE TABLE IF NOT EXISTS mock_dataset_group_splits (
                project TEXT NOT NULL, dataset_id TEXT NOT NULL, group_id TEXT NOT NULL,
                split TEXT NOT NULL CHECK(split IN ('TRAIN','VAL','TEST')),
                PRIMARY KEY(project,dataset_id,group_id))""")
            db.execute("""CREATE TABLE IF NOT EXISTS mock_dataset_image_splits (
                project TEXT NOT NULL, dataset_id TEXT NOT NULL, image_sha TEXT NOT NULL,
                split TEXT NOT NULL CHECK(split IN ('TRAIN','VAL','TEST')),
                PRIMARY KEY(project,dataset_id,image_sha))""")
            for table in ("mock_dataset_versions","mock_dataset_group_splits","mock_dataset_image_splits"):
                for action in ("UPDATE","DELETE"):
                    db.execute(f"""CREATE TRIGGER IF NOT EXISTS {table}_no_{action.lower()}
                        BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT,'Immutable dataset registry'); END""")
            # REPLACE can bypass DELETE triggers when recursive_triggers is OFF.
            # Reject conflicting INSERT before SQLite resolves the conflict.
            for table,key in (("mock_dataset_versions","version"),
                              ("mock_dataset_group_splits","group_id"),
                              ("mock_dataset_image_splits","image_sha")):
                db.execute(f"""CREATE TRIGGER IF NOT EXISTS {table}_no_replace
                    BEFORE INSERT ON {table}
                    WHEN EXISTS (SELECT 1 FROM {table}
                        WHERE project=NEW.project AND dataset_id=NEW.dataset_id AND {key}=NEW.{key})
                    BEGIN SELECT RAISE(ABORT,'Immutable dataset registry'); END""")

    @staticmethod
    def _identity(dataset_id):
        require(isinstance(dataset_id,str) and ID.fullmatch(dataset_id), "Invalid dataset ID")

    def _assert_current_approved(self, db, project, user, operation, receipt):
        row, current = self.review._verified(db,project,user,operation)
        require(current == receipt, "Receipt changed")
        decision = db.execute("""SELECT * FROM semantic_review_decisions
            WHERE project=? AND user_id=? AND operation_id=?""",(project,user,operation)).fetchone()
        require(decision is not None and decision["decision"] == "APPROVED"
                and decision["receipt_id"] == receipt["receiptId"]
                and decision["manifest_sha"] == row["manifest_sha"]
                and decision["archive_sha"] == row["archive_sha"], "Independent approval required")
        # Any later accepted revision, even pending review, blocks new snapshots.
        newer = db.execute("""SELECT 1 FROM semantic_mock_receipts WHERE project=? AND user_id=?
             AND json_extract(receipt,'$.assetId')=? AND
             CAST(json_extract(receipt,'$.revision') AS INTEGER)>? LIMIT 1""",
             (project,user,receipt["assetId"],receipt["revision"])).fetchone()
        require(newer is None, "Superseded annotation receipt")
        return decision

    @staticmethod
    def _lock_split(db, table, column, project, dataset_id, key, split):
        # Identifiers are internal constants only; values parameterised.
        require((table,column) in {("mock_dataset_group_splits","group_id"),
                                   ("mock_dataset_image_splits","image_sha")}, "Invalid split registry")
        # Both callers already hold the authority write transaction. A matching
        # lock is an idempotent read, not a replacement or conflicting INSERT.
        row = db.execute(f"SELECT split FROM {table} WHERE project=? AND dataset_id=? AND {column}=?",
                         (project,dataset_id,key)).fetchone()
        if row is None:
            db.execute(f"INSERT INTO {table} VALUES (?,?,?,?)",(project,dataset_id,key,split))
        else:
            require(row["split"] == split, "Cross-version split conflict")

    def create(self, reviewer, dataset_id, expected_version, selections, group_splits):
        """selections: distinct (annotator_id, operation_id), split mapping by authority group."""
        project = self.review._project(reviewer)
        self._identity(dataset_id)
        require(type(expected_version) is int and expected_version >= 0, "Invalid expected version")
        require(isinstance(selections,(list,tuple)) and 1 <= len(selections) <= MAX_ITEMS, "Invalid dataset size")
        require(all(isinstance(x,(list,tuple)) and len(x)==2 and all(isinstance(v,str) and ID.fullmatch(v) for v in x)
                    for x in selections), "Invalid receipt selection")
        require(len({tuple(x) for x in selections}) == len(selections), "Duplicate receipt selection")
        require(isinstance(group_splits,dict) and all(isinstance(k,str) and ID.fullmatch(k)
                    and isinstance(v,str) and v in SPLITS for k,v in group_splits.items()), "Invalid split assignment")
        candidates = []
        taxonomy = set()
        groups = set()
        image_splits = {}
        assets = set()
        for user,operation in selections:
            receipt, raw = self.review.preview(reviewer,user,operation)
            info = validate(raw,self.authority.replay_session(user,project),self.authority)
            require(info["metadataFormat"] in FORMATS, "Historical local group requires new qualified submission")
            # New snapshots use the same project-scoped image identity as
            # canonical export. Historical snapshots are never rewritten.
            require(info["assetId"] not in assets, "Multiple revisions of one asset or project imageId collision")
            assets.add(info["assetId"])
            group = info["groupId"]
            require(group in group_splits, "UNASSIGNED group")
            split = group_splits[group]
            if info["metadataFormat"]==SARA_FORMAT:
                require(split=="TRAIN","SARA_TRAIN_ONLY: derived images cannot enter VAL or TEST")
            image_sha = info["imageSha256"]
            require(image_splits.setdefault(image_sha,split) == split, "Identical canonical image across splits")
            groups.add(group)
            taxonomy.add(info["taxonomySha256"])
            candidates.append((user,operation,receipt,info,split))
        require(set(group_splits) == groups, "Unexpected group assignment")
        require(len(taxonomy) == 1, "Mixed taxonomy snapshots")
        with transaction(self.authority.db,write=True) as db:
            previous = db.execute("SELECT COALESCE(MAX(version),0) FROM mock_dataset_versions WHERE project=? AND dataset_id=?",
                                  (project,dataset_id)).fetchone()[0]
            require(previous == expected_version, "Dataset version conflict")
            if previous:
                old=self._read_snapshot(db,project,dataset_id,previous)["manifest"]
                require(old["schemaVersion"]=="MOCK_DATASET_SNAPSHOT_1","CV2D recipe dataset requires recipe route")
            items = []
            for user,operation,receipt,info,split in sorted(candidates,key=lambda x:(x[0],x[1])):
                decision = self._assert_current_approved(db,project,user,operation,receipt)
                if info["metadataFormat"]==SARA_FORMAT:
                    evidence=info["sara"]
                    _,parent=self.review._verified(db,project,user,evidence["baseOperationId"])
                    require(parent["receiptId"]==evidence["baseReceiptId"]
                            and parent["archiveSha256"]==evidence["baseArchiveSha256"]
                            and parent["assetId"]==evidence["baseImageId"]
                            and parent["revision"]==evidence["baseRevision"],"SARA base receipt changed")
                    self._assert_current_approved(db,project,user,evidence["baseOperationId"],parent)
                group = db.execute("SELECT group_id FROM authority_source_groups WHERE project=? AND source_sha=?",
                                   (project,info["sourceSha256"])).fetchone()
                require(group is not None and group["group_id"] == info["groupId"], "Authority group mismatch")
                self._lock_split(db,"mock_dataset_group_splits","group_id",project,dataset_id,info["groupId"],split)
                self._lock_split(db,"mock_dataset_image_splits","image_sha",project,dataset_id,info["imageSha256"],split)
                items.append({"userId":user,"operationId":operation,"receiptId":receipt["receiptId"],
                              "archiveSha256":info["archiveSha256"],"manifestDigest":info["manifestDigest"],
                              "imageId":info["assetId"],"imageSha256":info["imageSha256"],
                              "annotationRevision":info["revision"],"sourceId":info["sourceId"],
                              "sourceVersion":info["sourceVersion"],"sourceSha256":info["sourceSha256"],
                              "sourceOrigin":info["sourceOrigin"],"groupId":info["groupId"],"split":split,
                              "reviewer":decision["reviewer"],"reviewedAt":decision["decided_at"]})
            manifest = {"schemaVersion":"MOCK_DATASET_SNAPSHOT_1","mode":"MOCK","projectId":project,
                        "datasetId":dataset_id,"version":previous+1,"createdAt":utc_now(),"createdBy":reviewer,
                        "taxonomySha256":next(iter(taxonomy)),
                        "splitPolicy":"EXPLICIT_PROJECT_SOURCE_SHA256_V1",
                        "qualification":"PREPARATION_ONLY","trainingEligible":False,
                        "groupCounts":{split:sum(v==split for v in group_splits.values()) for split in sorted(SPLITS)},
                        "items":items}
            raw = json_bytes(manifest)
            sha = digest(raw)
            db.execute("INSERT INTO mock_dataset_versions VALUES (?,?,?,?,?)",(project,dataset_id,previous+1,raw,sha))
        return {"manifest":manifest,"manifestSha256":sha}

    def recipe_policies(self,reviewer):
        from .cv2d_dataset_recipe import policies
        return policies(self,reviewer)

    def preview_recipe(self,reviewer,dataset_id,value,policy_sha,**kwargs):
        from .cv2d_dataset_recipe import preview
        return preview(self,reviewer,dataset_id,value,policy_sha,**kwargs)

    def freeze_recipe(self,reviewer,dataset_id,value,policy_sha,expected_plan_sha,**kwargs):
        from .cv2d_dataset_recipe import freeze
        return freeze(self,reviewer,dataset_id,value,policy_sha,expected_plan_sha,**kwargs)

    def get(self, reviewer, dataset_id, version):
        project = self.review._project(reviewer)
        self._identity(dataset_id)
        require(type(version) is int and version > 0, "Invalid dataset version")
        with transaction(self.authority.db) as db:
            return self._read_snapshot(db,project,dataset_id,version)

    @staticmethod
    def _read_snapshot(db,project,dataset_id,version):
        """Existing snapshot verifier, reusable inside the caller's transaction."""
        row = db.execute("SELECT * FROM mock_dataset_versions WHERE project=? AND dataset_id=? AND version=?",
                         (project,dataset_id,version)).fetchone()
        require(row is not None and digest(row["manifest"]) == row["manifest_sha"], "Dataset snapshot unavailable or corrupt")
        manifest = json.loads(row["manifest"])
        require(manifest["projectId"] == project and manifest["datasetId"] == dataset_id
                and manifest["version"] == version, "Dataset snapshot identity mismatch")
        from .cv2d_dataset_recipe import SNAPSHOT,validate_frozen
        if manifest["schemaVersion"]==SNAPSHOT:validate_frozen(manifest)
        return {"manifest":manifest,"manifestSha256":row["manifest_sha"]}

    def require_train_parent(self, reviewer, dataset_id, version, user, operation):
        """Admission predicate for future augmentation publication; no output is generated."""
        snapshot = self.get(reviewer,dataset_id,version)["manifest"]
        require(snapshot["schemaVersion"]=="MOCK_DATASET_SNAPSHOT_1","CV2D SARA dataset admission not qualified")
        project = snapshot["projectId"]
        items = [i for i in snapshot["items"] if i["userId"] == user and i["operationId"] == operation]
        require(len(items) == 1 and items[0]["split"] == "TRAIN", "Approved TRAIN parent required")
        item = items[0]
        with transaction(self.authority.db) as db:
            latest = db.execute("SELECT MAX(version) FROM mock_dataset_versions WHERE project=? AND dataset_id=?",
                                (project,dataset_id)).fetchone()[0]
            require(latest == version, "Stale dataset assignment")
            _, receipt = self.review._verified(db,project,user,operation)
            require(receipt["receiptId"] == item["receiptId"] and receipt["archiveSha256"] == item["archiveSha256"]
                    and receipt["manifestDigest"] == item["manifestDigest"], "Dataset parent identity mismatch")
            self._assert_current_approved(db,project,user,operation,receipt)
        return dict(item)
