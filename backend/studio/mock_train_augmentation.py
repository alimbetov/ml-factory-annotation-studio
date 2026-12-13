"""Bounded authority-side TRAIN candidate generation and independent replay review.

Five orthogonal transforms only. Candidates are not v2 submissions or dataset items.
They cannot be exported as training data until separate publication is implemented.
"""
from __future__ import annotations

import io
import json
import zipfile

from PIL import __version__ as PIL_VERSION
from .db import transaction, utc_now
from .export import json_bytes
from .geometry import OPERATIONS, transform_objects
from .images import digest, transpose_png
from .mock_catalog import authorize
from .mock_dataset import MockDatasetRegistry
from .mock_review import REVIEWERS
from .mock_submission import strict_json, require, geometry_local, geometry_wire, coco_for
from .project_taxonomy import descriptor_from_bytes
from .semantic_binding import instance_rows

MAX_BATCH_BYTES = 128 * 1024 * 1024


class MockTrainAugmentation:
    def __init__(self, authority):
        self.registry = MockDatasetRegistry(authority)
        self.authority = authority
        with transaction(authority.db,write=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS mock_train_candidates (
                project TEXT NOT NULL, candidate_id TEXT NOT NULL, user_id TEXT NOT NULL,
                dataset_id TEXT NOT NULL, version INTEGER NOT NULL, operation_id TEXT NOT NULL,
                transform TEXT NOT NULL, metadata BLOB NOT NULL, metadata_sha TEXT NOT NULL,
                image BLOB NOT NULL, image_sha TEXT NOT NULL,
                PRIMARY KEY(project,candidate_id))""")
            db.execute("""CREATE TABLE IF NOT EXISTS mock_train_candidate_reviews (
                project TEXT NOT NULL, candidate_id TEXT NOT NULL, reviewer TEXT NOT NULL,
                decision TEXT NOT NULL CHECK(decision IN ('APPROVED','CHANGES_REQUESTED')),
                comment TEXT NOT NULL, metadata_sha TEXT NOT NULL, image_sha TEXT NOT NULL,
                decided_at TEXT NOT NULL, PRIMARY KEY(project,candidate_id),
                FOREIGN KEY(project,candidate_id) REFERENCES mock_train_candidates(project,candidate_id))""")
            for table in ("mock_train_candidates","mock_train_candidate_reviews"):
                for action in ("UPDATE","DELETE"):
                    db.execute(f"""CREATE TRIGGER IF NOT EXISTS {table}_no_{action.lower()}
                    BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT,'Immutable augmentation record'); END""")

    @staticmethod
    def _reviewer(project):
        return next(r for r,p in REVIEWERS.items() if p == project)

    def _parent(self, reviewer, dataset_id, version, user, operation):
        item = self.registry.require_train_parent(reviewer,dataset_id,version,user,operation)
        receipt, raw = self.registry.review.preview(reviewer,user,operation)
        require(receipt["receiptId"] == item["receiptId"] and digest(raw) == item["archiveSha256"],
                "Parent package identity mismatch")
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            png = z.read("images/canonical.png")
            ann = strict_json(z.read("annotation.json"))
            meta = strict_json(z.read("metadata.json"))
            _,tax = descriptor_from_bytes(z.read("taxonomy.json"))
        require(ann["imageDisposition"] != "NEGATIVE" and ann["instances"], "Negative augmentation not admitted")
        require(digest(png) == item["imageSha256"], "Parent image checksum mismatch")
        return item,receipt,png,ann,meta,instance_rows(tax)

    def _recheck(self, db, project, dataset_id, version, item, receipt):
        latest = db.execute("SELECT MAX(version) FROM mock_dataset_versions WHERE project=? AND dataset_id=?",
                            (project,dataset_id)).fetchone()[0]
        require(latest == version, "Stale dataset assignment")
        self.registry._assert_current_approved(db,project,item["userId"],item["operationId"],receipt)
        row = db.execute("SELECT split FROM mock_dataset_group_splits WHERE project=? AND dataset_id=? AND group_id=?",
                         (project,dataset_id,item["groupId"])).fetchone()
        require(row is not None and row["split"] == "TRAIN", "Approved TRAIN parent required")

    @staticmethod
    def _render(dataset_id,version,item,png,ann,meta,rows,operation):
        require(operation in OPERATIONS, "Unsupported TRAIN transform")
        objects = [geometry_local(o) for o in ann["instances"]]
        transformed,w,h = transform_objects(objects,ann["image"]["width"],ann["image"]["height"],
                                              operation,{r["id"]:r["name"] for r in rows})
        changed = transpose_png(png,OPERATIONS[operation][1])
        identity = {"datasetId":dataset_id,"datasetVersion":version,"parent":item,"operation":operation}
        identifier = "aug-"+digest(json_bytes(identity))
        image = {"imageId":identifier,"imageVersion":1,"sha256":digest(changed),"width":w,"height":h}
        annotation = {"schemaVersion":"1.0.0","annotationId":identifier,"revision":1,
                      "projectId":ann["projectId"],"image":image,"taxonomyVersion":ann["taxonomyVersion"],
                      "environment":"MOCK","reviewStatus":"SUBMITTED","imageDisposition":ann["imageDisposition"],
                      "instances":[{"instanceId":o["id"],"categoryId":o["categoryId"],"iscrowd":0,
                                    "geometry":geometry_wire(o)} for o in transformed]}
        metadata = {"format":"MOCK_TRAIN_CANDIDATE_1","candidateId":identifier,**identity,
                    "groupId":item["groupId"],"split":"TRAIN","engine":"Pillow "+PIL_VERSION,
                    "materialCategoryIds":meta["materialCategoryIds"],
                    "attributes":meta.get("attributes",{"material":{},"instances":{}}),
                    "annotation":annotation,"coco":coco_for(image,rows,transformed)}
        return identifier,changed,json_bytes(metadata)

    def submit_batch(self, session, dataset_id, version, operation_id, operations):
        authorize(session)
        require(isinstance(operations,(tuple,list)) and 1 <= len(operations) <= len(OPERATIONS)
                and all(isinstance(o,str) and o in OPERATIONS for o in operations)
                and len(set(operations)) == len(operations), "Invalid TRAIN batch")
        reviewer = self._reviewer(session.project_id)
        item,receipt,png,ann,meta,rows = self._parent(reviewer,dataset_id,version,session.user_id,operation_id)
        output = []
        size = 0
        for operation in operations:
            identifier,image,metadata = self._render(dataset_id,version,item,png,ann,meta,rows,operation)
            size += len(image)+len(metadata)
            require(size <= MAX_BATCH_BYTES, "TRAIN batch size limit")
            output.append((identifier,image,metadata,operation))
        result = []
        with transaction(self.authority.db,write=True) as db:
            self._recheck(db,session.project_id,dataset_id,version,item,receipt)
            for identifier,image,metadata,operation in output:
                db.execute("INSERT OR IGNORE INTO mock_train_candidates VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                           (session.project_id,identifier,session.user_id,dataset_id,version,operation_id,
                            operation,metadata,digest(metadata),image,digest(image)))
                row = db.execute("SELECT * FROM mock_train_candidates WHERE project=? AND candidate_id=?",
                                 (session.project_id,identifier)).fetchone()
                require(row is not None and row["metadata"] == metadata and row["image"] == image
                        and row["metadata_sha"] == digest(metadata) and row["image_sha"] == digest(image)
                        and row["user_id"] == session.user_id and row["dataset_id"] == dataset_id
                        and row["version"] == version and row["operation_id"] == operation_id
                        and row["transform"] == operation, "Candidate identity conflict")
                decision = db.execute("SELECT decision FROM mock_train_candidate_reviews WHERE project=? AND candidate_id=?",
                                      (session.project_id,identifier)).fetchone()
                result.append({"candidateId":identifier,"imageSha256":digest(image),
                               "metadataSha256":digest(metadata),"reviewStatus":decision[0] if decision else "PENDING_REVIEW"})
        return result

    def preview(self, reviewer, candidate_id):
        project = self.registry.review._project(reviewer)
        with transaction(self.authority.db) as db:
            row = db.execute("SELECT * FROM mock_train_candidates WHERE project=? AND candidate_id=?",
                             (project,candidate_id)).fetchone()
            require(row is not None,"Unknown candidate")
            row = dict(row)
        item,receipt,png,ann,meta,rows = self._parent(reviewer,row["dataset_id"],row["version"],row["user_id"],row["operation_id"])
        identifier,image,metadata = self._render(row["dataset_id"],row["version"],item,png,ann,meta,rows,row["transform"])
        require(identifier == candidate_id and image == row["image"] and metadata == row["metadata"]
                and digest(image) == row["image_sha"] and digest(metadata) == row["metadata_sha"],
                "Candidate replay mismatch")
        return row,item,receipt

    def decide(self, reviewer, candidate_id, expected_metadata_sha, decision, comment=""):
        project = self.registry.review._project(reviewer)
        require(decision in ("APPROVED","CHANGES_REQUESTED") and isinstance(comment,str)
                and len(comment) <= 2000 and (decision != "CHANGES_REQUESTED" or comment.strip()),
                "Invalid candidate review")
        row,item,receipt = self.preview(reviewer,candidate_id)
        require(reviewer != row["user_id"] and expected_metadata_sha == row["metadata_sha"], "Review identity conflict")
        with transaction(self.authority.db,write=True) as db:
            self._recheck(db,project,row["dataset_id"],row["version"],item,receipt)
            current = db.execute("SELECT metadata_sha,image_sha FROM mock_train_candidates WHERE project=? AND candidate_id=?",
                                 (project,candidate_id)).fetchone()
            require(current is not None and current["metadata_sha"] == row["metadata_sha"]
                    and current["image_sha"] == row["image_sha"], "Candidate changed")
            existing = db.execute("SELECT * FROM mock_train_candidate_reviews WHERE project=? AND candidate_id=?",
                                  (project,candidate_id)).fetchone()
            if existing is not None:
                require((existing["reviewer"],existing["decision"],existing["comment"]) ==
                        (reviewer,decision,comment),"Candidate review already decided")
                return dict(existing)
            db.execute("INSERT INTO mock_train_candidate_reviews VALUES (?,?,?,?,?,?,?,?)",
                       (project,candidate_id,reviewer,decision,comment,row["metadata_sha"],row["image_sha"],utc_now()))
            return dict(db.execute("SELECT * FROM mock_train_candidate_reviews WHERE project=? AND candidate_id=?",
                                   (project,candidate_id)).fetchone())
