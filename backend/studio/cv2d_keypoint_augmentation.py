"""Receipt-backed orthogonal Keypoints derivative in the fenced MOCK pair.

Only a first-generation HFLIP with verified bbox or contour support and no
observed attributes is admitted. SARA affine and ISTE contracts are not replaced.
"""
import json
import uuid

from filelock import FileLock

from .cv2d_keypoint_policy import _verify_keypoint_evidence_set, build_keypoint_evidence_set, PROFILE
from .cv2d_keypoint_transform_preview import transform_candidate
from .cv2d_task_policy import _revision, build_geometry_intent
from .training_class_mapping import canonical, digest, json_object, require

VERSION = "CV2D_KEYPOINT_HFLIP_PROVENANCE_1"
TRANSFORM_VERSION = "CV2D_KEYPOINT_TRANSFORM_PROVENANCE_1"
VERSIONS = (VERSION,TRANSFORM_VERSION)
from .cv2d_keypoint_policy import TRANSFORM_OPERATIONS
OPERATIONS = frozenset(("HFLIP",)) | TRANSFORM_OPERATIONS


def _parent_payload(raw):
    from .cv2d_submission import _read
    payload = _read(raw)
    meta = json_object(payload["metadata.json"])
    require(meta["source"]["schemaVersion"] in
            ("CV2D_LOCAL_ROOT_PROVENANCE_1", "CV2D_SOURCE_PROVENANCE_2")
            and json_object(payload["task-evidence.json"]).get("isteAncestor") is None,
            "KEYPOINT_HFLIP_PARENT_UNSUPPORTED")
    return payload


def _source(payload, receipt, decision, child, image_sha,transform="HFLIP",crop=None):
    parent = json_object(payload["annotation.json"])
    source = json_object(payload["metadata.json"])["source"]
    require(transform in OPERATIONS and (crop is None if transform!="CROP" else type(crop) is list), "KEYPOINT_TRANSFORM_OPERATION")
    return {"schemaVersion": VERSION if transform=="HFLIP" else TRANSFORM_VERSION, "projectId": parent["projectId"], "userId": parent["userId"],
            "imageId": child, "sourceId": source["sourceId"], "sourceVersion": source["sourceVersion"],
            "sourceSha256": parent["sourceSha256"], "groupId": parent["groupId"], "imageSha256": image_sha,
            "operation": transform, "parentImageId": parent["imageId"],
            "parentRevision": parent["annotationRevision"], "parentImageSha256": parent["imageSha256"],
            "parentEvidenceSha256": digest(payload["task-evidence.json"]),
            "parentProvenanceSha256": parent["provenanceSha256"], "parentOperationId": receipt["operationId"],
            "parentReceiptId": receipt["receiptId"], "parentArchiveSha256": receipt["archiveSha256"],
            "parentDecisionSha256": digest(canonical(decision)),
            **({"crop":crop} if transform!="HFLIP" else {})}


def _parent_intent(payload):
    item=json_object(payload["metadata.json"])["keypoints"]["geometryIntent"]
    return None if item is None else (canonical(item["value"]),item["sha256"])


def _child_intent(payload,descriptor,taxonomy,revision,claims):
    parent=_parent_intent(payload)
    if parent is None:return None
    hints={k:{"intent":v["intent"],"sourceTool":v["sourceTool"]}
           for k,v in json_object(parent[0])["objects"].items()}
    pins={sha:raw for raw,sha,_ in claims if json_object(raw)["taskProfile"]!=PROFILE}
    raw=build_geometry_intent(descriptor,taxonomy,revision,pins,hints)
    return raw,digest(raw)


def _transform(payload, descriptor, taxonomy,transform="HFLIP",crop=None):
    parent = json_object(payload["annotation.json"])
    evidence = payload["task-evidence.json"]
    policies = json_object(payload["task-policies.json"])
    pins = {k: canonical(v) for k, v in policies.items()}
    intent=_parent_intent(payload)
    _, context = _verify_keypoint_evidence_set(evidence, digest(evidence),
                                               descriptor, taxonomy, parent, pins,geometry_intent=intent)
    _, categories, _, _, _ = _revision(descriptor, taxonomy, parent)
    candidate = transform_candidate(payload["images/canonical.png"], parent,
        canonical(json_object(payload["metadata.json"])["source"]),
        {"evidence": evidence, "editorContext": context,
         **({"geometryIntentSha256":intent[1]} if intent is not None else {})}, digest(evidence), categories,policies,transform,crop)
    claims = [(value, sha, json_object(evidence)["entries"][sha]["evidence"]["facts"])
              for sha, value in pins.items()]
    return parent, candidate, claims


def _approved(authority, session, operation, *, current):
    from .db import transaction
    from .cv2d_keypoint_publication import _receipt, _approved_decision, _revocation
    from .cv2d_keypoint_wire import validate, policy_receipts
    from .mock_review import MockReview
    from .project_taxonomy import TaxonomyAuthority
    with transaction(authority.db) as remote:
        row, receipt = _receipt(remote, session, operation)
        decision = _approved_decision(remote, session, operation, receipt)
        revoked = _revocation(remote, session, operation, receipt, decision)
        payload = _parent_payload(row["archive"])  # forbid recursive/unsupported lineage before validate
        info = validate(row["archive"], session, authority)
        require((receipt["assetId"], receipt["revision"], receipt["manifestDigest"], receipt["archiveSha256"]) ==
                (info["assetId"], info["revision"], info["manifestDigest"], info["archiveSha256"]),
                "KEYPOINT_HFLIP_RECEIPT_IDENTITY")
        descriptor, taxonomy = TaxonomyAuthority._verified(remote, session.project_id, info["taxonomySha256"])
        if current:
            require(revoked is None, "KEYPOINT_APPROVAL_REVOKED")
            MockReview._require_current(remote, session.project_id, session.user_id, receipt)
            policy_receipts(remote, session.project_id, descriptor, taxonomy, info["policyBundle"], current=True)
            require(TaxonomyAuthority.current_row(remote, session.project_id)["sha"] == descriptor.sha256,
                    "KEYPOINT_APPROVAL_STALE")
            authority._check_task_access(remote, session, info["taskId"])
        return payload, receipt, decision, descriptor, taxonomy


def _local_parent(db, source, receipt=None, *, current=False):
    """Check pinned local parent and outbox; remote authority is checked separately."""
    from .cv2d_revision_draft import _saved_fields
    parent_id, number = source["parentImageId"], source["parentRevision"]
    parent = db.execute("SELECT * FROM assets WHERE id=?", (parent_id,)).fetchone()
    rev = db.execute("SELECT * FROM annotation_revisions WHERE asset_id=? AND revision=?",
                     (parent_id, number)).fetchone()
    outbox = db.execute("SELECT * FROM semantic_outbox WHERE id=?", (source["parentOperationId"],)).fetchone()
    require(parent is not None and parent["kind"] == "CANONICAL_IMAGE" and rev is not None
            and rev["status"] == "DRAFT" and outbox is not None and outbox["state"] == "ACCEPTED"
            and (outbox["asset_id"], outbox["revision"], outbox["archive_sha"]) ==
            (parent_id, number, source["parentArchiveSha256"])
            and digest(outbox["archive"]) == outbox["archive_sha"],
            "KEYPOINT_HFLIP_LOCAL_PARENT")
    local_receipt = json_object(outbox["receipt"].encode())
    require(local_receipt["receiptId"] == source["parentReceiptId"] and
            (receipt is None or local_receipt == receipt), "KEYPOINT_HFLIP_LOCAL_RECEIPT")
    payload = _parent_payload(outbox["archive"])
    saved = json_object(payload["annotation.json"])
    pin, objects, labels, attrs, disposition = _saved_fields(db, parent_id, rev)
    row = db.execute("SELECT evidence,policies,provenance FROM cv2d_revision_drafts WHERE asset_id=? AND revision=?",
                     (parent_id, number)).fetchone()
    require(row is not None and row["evidence"] == payload["task-evidence.json"]
            and row["policies"] == payload["task-policies.json"]
            and row["provenance"] == canonical(json_object(payload["metadata.json"])["source"])
            and (saved["imageId"], saved["annotationRevision"], saved["imageSha256"], saved["taxonomySha256"])
            == (parent_id, number, parent["canonical_sha"], pin["sha"])
            and saved["objects"] == objects and saved["materialCategoryIds"] == labels
            and saved["attributes"] == attrs and saved["imageDisposition"] == disposition
            and parent["canonical_blob"] == payload["images/canonical.png"],
            "KEYPOINT_HFLIP_LOCAL_PARENT_BYTES")
    if current:
        require(db.execute("SELECT MAX(revision) FROM annotation_revisions WHERE asset_id=?", (parent_id,)).fetchone()[0]
                == number, "KEYPOINT_HFLIP_STALE_PARENT")
        for table in ("discarded_assets", "discarded_derivatives"):
            require(db.execute(f"SELECT 1 FROM {table} WHERE asset_id=?", (parent_id,)).fetchone() is None,
                    "KEYPOINT_HFLIP_STALE_PARENT")
    return payload


def verify_local_edge(db, asset, source):
    """Structural check in SQLite backup; paired recovery also checks real authority."""
    require(asset["kind"] == "AUGMENTED_IMAGE" and asset["source_blob"] is None
            and asset["operation"] == source["operation"] and asset["operation"] in OPERATIONS
            and source["schemaVersion"]==(VERSION if asset["operation"]=="HFLIP" else TRANSFORM_VERSION)
            and (asset["id"], asset["parent_id"], asset["parent_revision"], asset["canonical_sha"], asset["source_sha"])
            == (source["imageId"], source["parentImageId"], source["parentRevision"], source["imageSha256"],
                source["sourceSha256"]), "KEYPOINT_HFLIP_EDGE")
    parent=db.execute("SELECT project_id,source_id,source_sha,source_format,group_id FROM assets WHERE id=?",
                      (asset["parent_id"],)).fetchone()
    require(parent is not None and all(parent[k]==asset[k] for k in
            ("project_id","source_id","source_sha","source_format","group_id")),
            "KEYPOINT_HFLIP_PARENT_IDENTITY")
    _local_parent(db, source)


def replay(authority, session, source, revision, png, *, current=False, intent=None):
    """Independent reconstruction from approved authority archive, never sender DB."""
    require(source.get("schemaVersion") in VERSIONS, "KEYPOINT_HFLIP_SOURCE_VERSION")
    payload, receipt, decision, descriptor, taxonomy = _approved(
        authority, session, source["parentOperationId"], current=current)
    parent, candidate, claims = _transform(payload, descriptor, taxonomy,source["operation"],source.get("crop"))
    require(canonical(source) == canonical(_source(payload, receipt, decision, revision["imageId"], digest(png),source["operation"],source.get("crop")))
            and png == candidate["image"] and revision["objects"] == candidate["objects"]
            and all(revision[k] == parent[k] for k in ("projectId", "userId", "taxonomySha256", "sourceSha256",
                            "groupId", "materialCategoryIds", "imageDisposition"))
            and (revision["width"],revision["height"])==(candidate.get("width",parent["width"]),candidate.get("height",parent["height"]))
            and revision["attributes"] == parent["attributes"]
            and revision["imageId"] != parent["imageId"], "KEYPOINT_HFLIP_REPLAY")
    points = candidate["landmarks"]
    points["baseRevisionContentSha256"] = _revision(descriptor, taxonomy, revision)[3]
    expected_intent=_child_intent(payload,descriptor,taxonomy,revision,claims)
    require(intent==expected_intent,"KEYPOINT_HFLIP_INTENT_REPLAY")
    expected, _ = build_keypoint_evidence_set(descriptor, taxonomy, revision, claims, points,geometry_intent=expected_intent)
    return authority._source(session, source["sourceId"], source["sourceVersion"]), expected, receipt


def local_context(db, asset, session, authority, revision, *, current):
    """Check creation revision, even after later point-only edits."""
    from .cv2d_revision_draft import _saved_fields, _task_evidence_row
    row = db.execute("SELECT provenance FROM cv2d_revision_drafts WHERE asset_id=? AND revision=1 AND length(provenance)<=16384",
                     (asset["id"],)).fetchone()
    require(row is not None and 0 < len(row[0]) <= 16384, "KEYPOINT_HFLIP_PROVENANCE_REQUIRED")
    raw = row[0]
    source = json_object(raw)
    require(canonical(source) == raw and source["schemaVersion"] in VERSIONS, "KEYPOINT_HFLIP_PROVENANCE")
    verify_local_edge(db, asset, source)
    revision.update(sourceSha256=source["sourceSha256"], groupId=source["groupId"], provenanceSha256=digest(raw))
    initial = db.execute("SELECT * FROM annotation_revisions WHERE asset_id=? AND revision=1", (asset["id"],)).fetchone()
    require(initial is not None and initial["actor"] == "augmentation" and initial["status"] == "DRAFT",
            "KEYPOINT_HFLIP_INITIAL_REVISION")
    _, objs, labels, attrs, disposition = _saved_fields(db, asset["id"], initial)
    first = dict(revision, annotationRevision=1, objects=objs, materialCategoryIds=labels,
                 attributes=attrs, imageDisposition=disposition)
    require(all(first[k] == revision[k] for k in ("objects", "materialCategoryIds", "attributes", "imageDisposition")),
            "KEYPOINT_HFLIP_GEOMETRY_CHANGED")
    from .db import has_geometry_intent
    from .cv2d_revision_draft import _intent_payload_row
    first_intent=None
    if has_geometry_intent(db,asset["id"]):
        initial_intent=_intent_payload_row(db,asset["id"],1)
        first_intent=(initial_intent["payload"],initial_intent["payload_sha"])
    remote, expected, receipt = replay(authority, session, source, first, asset["canonical_blob"], current=current,
                                      intent=first_intent)
    _local_parent(db, source, receipt, current=current)
    stored = _task_evidence_row(db, asset["id"], 1, raw)
    require(stored["evidence"] == expected, "KEYPOINT_HFLIP_INITIAL_EVIDENCE")
    return remote, raw


def augment_keypoint_snapshot(root, destination, *, owner, offline, session, identifier, number,
                              evidence_sha, confirmed, transform="HFLIP",crop=None,checkpoint=lambda phase: None,
                              before_publish=lambda:None):
    """Publish an isolated, verified copy with one real derived DRAFT asset.

    The existing R9 offline fork is the atomic publication boundary, including
    CAS bytes. Source root remains unchanged on failure or success.
    """
    from .cv2d_keypoint_publication import _fork, _build, _wire_policy
    from .cv2d_keypoint_storage import _selected_pair, _verified_revision
    from .cv2d_revision_draft import _context, _insert_task_evidence, _policy_bundle
    from .db import _keypoint_write_transaction, utc_now, PROJECT_ID
    from .semantic_binding import inherit_binding
    from .content_store import ContentStore
    from .storage_budget import sqlite_write_budget
    from .material_contract import require_output
    require(confirmed is True, "KEYPOINT_HFLIP_CONFIRMATION")
    require(transform in OPERATIONS,"KEYPOINT_TRANSFORM_OPERATION")

    def operation(stage):
        with _selected_pair(stage, session) as (studio, authority, descriptor, taxonomy):
            with FileLock(str(studio.workspace / ".studio.lock"), thread_local=False, timeout=0) as held:
                with _keypoint_write_transaction(studio.db_path, lock=held) as db:
                    asset, rev, provenance = _context(studio, db, session, authority, identifier, number, descriptor, taxonomy)
                    _verified_revision(db, session, authority, identifier, rev, provenance,
                                                         descriptor, taxonomy, evidence_sha, for_editor=True)
                    require(asset["kind"] == "CANONICAL_IMAGE", "KEYPOINT_HFLIP_PARENT_UNSUPPORTED")
                    require(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='semantic_outbox'").fetchone()
                            is not None,"KEYPOINT_APPROVAL_REQUIRED")
                    outboxes = db.execute("SELECT id,archive FROM semantic_outbox WHERE asset_id=? AND revision=? AND state='ACCEPTED' LIMIT 2",
                                        (identifier, number)).fetchall()
                    require(bool(outboxes), "KEYPOINT_APPROVAL_REQUIRED")
                    require(len(outboxes)==1, "KEYPOINT_APPROVAL_AMBIGUOUS")
                    outbox=outboxes[0]
                    policy_sha = _wire_policy(outbox["archive"])
                    require(_build(stage, session, identifier, number, evidence_sha, policy_sha) == outbox["archive"],
                            "KEYPOINT_APPROVAL_STALE")
                    payload, receipt, decision, _, _ = _approved(authority, session, outbox["id"], current=True)
                    require(digest(payload["task-evidence.json"]) == evidence_sha, "KEYPOINT_APPROVAL_STALE")
                    require(not db.execute("""SELECT 1 FROM assets WHERE parent_id=? AND parent_revision=?
                                              AND operation=?""", (identifier, number,transform)).fetchone(),
                            "KEYPOINT_HFLIP_DUPLICATE")
                    require_output(db, asset, rev["width"], rev["height"])
                    sqlite_write_budget(studio.workspace, 5*rev["width"]*rev["height"])
                    _, candidate, claims = _transform(payload, descriptor, taxonomy,transform,crop)
                    width,height=candidate.get("width",rev["width"]),candidate.get("height",rev["height"])
                    child = str(uuid.uuid4())
                    png, sha = candidate["image"], candidate["imageSha256"]
                    source = _source(payload, receipt, decision, child, sha,transform,crop)
                    raw = canonical(source)
                    _local_parent(db, source, receipt, current=True)
                    sqlite_write_budget(studio.workspace, len(png))
                    db.execute("""INSERT INTO assets
                        (id,project_id,name,kind,source_id,source_blob,source_sha,source_format,
                         canonical_blob,canonical_sha,width,height,group_id,parent_id,parent_revision,operation,created_at)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (child, PROJECT_ID, asset["name"]+" · "+transform, "AUGMENTED_IMAGE",
                         asset["source_id"], None, asset["source_sha"], asset["source_format"], png, sha,
                         width,height, asset["group_id"], identifier, number, transform, utc_now()))
                    inherit_binding(db, identifier, child)
                    # The explicit confirmation applies only to this lossless mirror.
                    db.execute("UPDATE material_taxonomy_bindings SET material_json=? WHERE asset_id=?",
                               (json.dumps(rev["materialCategoryIds"], ensure_ascii=False), child))
                    successor = dict(rev, imageId=child, annotationRevision=1, imageSha256=sha,
                                     objects=candidate["objects"], width=width,height=height,provenanceSha256=digest(raw))
                    child_intent=_child_intent(payload,descriptor,taxonomy,successor,claims)
                    studio._insert_revision(db, child, 1, "DRAFT", candidate["objects"], "augmentation",
                                            intent_write=child_intent is not None)
                    if child_intent is not None:
                        db.execute("INSERT INTO geometry_intent_evidence VALUES (?,?,?,?)",(child,1,*child_intent))
                    points = candidate["landmarks"]
                    points["baseRevisionContentSha256"] = _revision(descriptor, taxonomy, successor)[3]
                    bundle, claims = _policy_bundle(claims, keypoint_candidate=True)
                    evidence, _ = build_keypoint_evidence_set(descriptor, taxonomy, successor, claims, points,
                                                               geometry_intent=child_intent)
                    _insert_task_evidence(db, child, 1, evidence, bundle, raw)
                    store = ContentStore(studio.workspace/"objects")
                    require(store.put(png) == sha, "KEYPOINT_HFLIP_CAS")
                    store.verify(sha, expected_size=len(png))
                    db.execute("INSERT OR IGNORE INTO content_publications VALUES (?,?,?)",
                               (sha, "COMMITTED", utc_now()))
                    checkpoint("BEFORE_COMMIT")
                    _, check, prov = _context(studio, db, session, authority, child, 1, descriptor, taxonomy)
                    _verified_revision(db, session, authority, child, check, prov, descriptor, taxonomy, digest(evidence))
                    return {"assetId": child, "revision": 1, "evidenceSha256": digest(evidence),
                            "parentId": identifier, "parentRevision": number, "operation": transform, "status": "DRAFT"}
    return _fork(root, destination, owner=owner, offline=offline, operation=operation,
                 checkpoint=lambda:checkpoint("VERIFY"), before_publish=before_publish)


def require_same_policy_facts(expected, actual):
    a, b = json_object(expected), json_object(actual)
    require({k: v["evidence"]["facts"] for k, v in a["entries"].items()} ==
            {k: v["evidence"]["facts"] for k, v in b["entries"].items()},
            "KEYPOINT_HFLIP_POLICY_CHANGED")


def family_members(root, session, identifier):
    """List selectable derived heads in the already selected fenced scope."""
    from .authority_recovery import _directory
    from .cv2d_keypoint_storage import _selected_pair, _verify_fenced_scopes
    from .db import transaction
    root = _directory(root)
    _verify_fenced_scopes(root)
    with _selected_pair(root, session) as (studio, _, _, _):
        with transaction(studio.db_path) as db:
            asset = studio._asset(db, identifier, metadata_only=True)
            parent = asset["parent_id"] if asset["kind"] == "AUGMENTED_IMAGE" else identifier
            return [dict(row) for row in db.execute("""SELECT a.id,a.name,r.revision,d.evidence_sha
                FROM assets a JOIN annotation_revisions r ON r.asset_id=a.id
                JOIN cv2d_revision_drafts d ON d.asset_id=a.id AND d.revision=r.revision
                WHERE (a.id=? OR (a.parent_id=? AND a.operation IN ('HFLIP','VFLIP','ROTATE_90_CW','ROTATE_180','ROTATE_270_CW','CROP')))
                AND a.id!=? AND r.revision=(SELECT MAX(revision) FROM annotation_revisions WHERE asset_id=a.id)
                ORDER BY a.created_at,a.id""",(parent,parent,identifier))]
