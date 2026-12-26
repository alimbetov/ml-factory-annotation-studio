"""Offline, isolated MOCK publication for Keypoints 3.2.

Every mutation forks an independently verified recovery snapshot. There is no
in-place authority migration, LIVE endpoint or training admission. Existing
policy, outbox and review tables must already be initialized.
"""
from contextlib import closing, contextmanager
from contextvars import ContextVar
from pathlib import Path
import json
import sqlite3
import tempfile
import uuid

from filelock import FileLock
from .authority_recovery import AUTHORITY, _destination, _directory, _key, _sync_tree, _owner
from .content_store import _publish_no_replace, ContentStore
from .cv2d_keypoint_storage import (backup_keypoint_authority,restore_keypoint_authority,
    _verify_recovery_pair,_verify_fenced_scopes,_selected_pair,_verified_revision)
from .cv2d_revision_draft import _context,_task_evidence_row
from .cv2d_keypoint_policy import verify_keypoint_policy, PROFILE
from .cv2d_keypoint_wire import policy_receipts, build_payload, validate, _collect_iste_lineage
from .db import transaction,keypoint_readonly_scope,_keypoint_write_transaction,utc_now
from .mock_review import REVIEWERS, MockReview
from .project_taxonomy import TaxonomyAuthority,TAXONOMY_ADMINS
from .training_class_mapping import canonical,digest,json_object,require


_private_root=ContextVar("keypoint_publication_private_root",default=None)


@contextmanager
def _authority_writer(root):
    # Only called with the private root created inside _fork.
    require(_private_root.get()==root,"KEYPOINT_PRIVATE_STAGE_REQUIRED")
    path=root/AUTHORITY
    db=sqlite3.connect(path.absolute().as_uri()+"?mode=rw",uri=True,isolation_level=None)
    try:
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        require(db.execute("PRAGMA user_version").fetchone()[0]==1,"KEYPOINT_AUTHORITY_VERSION")
        db.execute("PRAGMA synchronous=FULL")
        db.execute("BEGIN IMMEDIATE")
        yield db
        require(db.execute("PRAGMA user_version").fetchone()[0]==1,"KEYPOINT_AUTHORITY_VERSION")
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:db.close()


def _tables(db,names):
    present={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    require(set(names)<=present,"KEYPOINT_AUTHORITY_SCHEMA_NOT_INITIALIZED")


def _fork(source,destination,*,owner,offline,operation,checkpoint=lambda:None,before_publish=lambda:None):
    require(offline is True,"KEYPOINT_OFFLINE_REQUIRED")
    _owner(owner)
    source=_directory(source)
    dest=_destination(destination,source)
    with tempfile.TemporaryDirectory(prefix=".keypoints-publication-",dir=dest.parent) as tmp:
        tmp=Path(tmp);bundle=tmp/"bundle";root=tmp/"pair"
        anchor=backup_keypoint_authority(source,bundle,owner=owner,offline=True,checkpoint=checkpoint)["manifestSha256"]
        restore_keypoint_authority(bundle,root,anchor,owner=owner,checkpoint=checkpoint)
        token=_private_root.set(root)
        try:result=operation(root)
        finally:_private_root.reset(token)
        _verify_recovery_pair(root,checkpoint=checkpoint)
        _verify_publications(root)
        _sync_tree(root)
        checkpoint()
        before_publish()
        _publish_no_replace(root,dest)
        ContentStore._sync_directory(dest.parent)
    return dict(result,destination=str(dest),trainingEligible=False,mode="MOCK")


def publish_policy_snapshot(source,destination,*,owner,offline,administrator,raw,expected_sha=None,
                            checkpoint=lambda:None,before_publish=lambda:None):
    """Explicit MOCK administrator publication into a new isolated pair."""
    project=TAXONOMY_ADMINS.get(administrator)
    if project is None:raise PermissionError("MOCK taxonomy administrator required")
    def operation(root):
        # Taxonomy is read directly from the private authority transaction.
        with _authority_writer(root) as db:
            _tables(db,("cv2d_policy_versions","cv2d_policy_current"))
            active=TaxonomyAuthority.current_row(db,project)
            descriptor,taxonomy=TaxonomyAuthority._verified(db,project,active["sha"])
            sha=digest(raw);policy=verify_keypoint_policy(raw,sha,descriptor,taxonomy)
            # Definition identities are immutable across all policy domains.
            # Reusing an existing version with different semantics is forbidden.
            history={}
            for old in db.execute("SELECT sha,payload FROM cv2d_policy_versions WHERE project=? AND profile=?",
                                  (project,PROFILE)):
                require(digest(old["payload"])==old["sha"],"KEYPOINT_DEFINITION_HISTORY")
                for definition in json_object(old["payload"])["landmarkDefinitions"].values():
                    identity=(definition["categoryCode"],definition["definitionId"],definition["version"])
                    encoded=canonical(definition)
                    require(history.setdefault(identity,encoded)==encoded,"KEYPOINT_DEFINITION_HISTORY")
            for definition in policy["landmarkDefinitions"].values():
                family=(definition["categoryCode"],definition["definitionId"])
                identity=(*family,definition["version"])
                previous_versions=[k[2] for k in history if k[:2]==family]
                if identity in history:
                    require(history[identity]==canonical(definition),"KEYPOINT_DEFINITION_VERSION_CONFLICT")
                elif previous_versions:
                    require(definition["version"]>max(previous_versions),"KEYPOINT_DEFINITION_VERSION_CONFLICT")
            key=(project,policy["taskProfile"],policy["domain"])
            row=db.execute("SELECT sha FROM cv2d_policy_current WHERE project=? AND profile=? AND domain=?",key).fetchone()
            previous=row["sha"] if row else None
            require(previous==expected_sha,"CV2D_POLICY_VERSION_CONFLICT")
            if previous!=sha:
                require(db.execute("SELECT 1 FROM cv2d_policy_versions WHERE project=? AND sha=?",
                                   (project,sha)).fetchone() is None,"CV2D_POLICY_VERSION_ALREADY_RETIRED")
                db.execute("INSERT INTO cv2d_policy_versions VALUES (?,?,?,?,?,?,?,?)",
                    (project,sha,policy["taskProfile"],policy["domain"],descriptor.sha256,raw,
                     administrator,utc_now()))
                db.execute("""INSERT INTO cv2d_policy_current VALUES (?,?,?,?)
                    ON CONFLICT(project,profile,domain) DO UPDATE SET sha=excluded.sha""",(*key,sha))
            bundle=canonical({sha:json_object(raw)})
            policy_receipts(db,project,descriptor,taxonomy,bundle,current=True)
        return {"policySha256":sha,"status":"MOCK_POLICY_PUBLISHED"}
    return _fork(source,destination,owner=owner,offline=offline,operation=operation,checkpoint=checkpoint,before_publish=before_publish)


def _build(root,session,identifier,number,evidence_sha,policy_sha):
    _verify_fenced_scopes(root)
    with _selected_pair(root,session) as (studio,authority,descriptor,taxonomy):
        with transaction(studio.db_path) as db:
            asset,revision,provenance=_context(studio,db,session,authority,identifier,number,descriptor,taxonomy)
            current,pins,intent=_verified_revision(db,session,authority,identifier,revision,provenance,
                                                   descriptor,taxonomy,evidence_sha)
            lineage=_collect_iste_lineage(db,revision,provenance,current.get("isteAncestor"),pins)
            row=_task_evidence_row(db,identifier,number,provenance)
            with transaction(authority.db) as remote:
                authority.check_member(session,remote)
                _,receipts=policy_receipts(remote,session.project_id,descriptor,taxonomy,row["policies"],current=True)
            source=json_object(provenance)
            task=authority._source(session,source["sourceId"],source["sourceVersion"])
            return build_payload(descriptor,taxonomy,revision,provenance,asset["canonical_blob"],
                current["evidence"],row["policies"],receipts,policy_sha,intent,task.task_id,row["created_at"],lineage=lineage)


def _receipt(db,session,operation):
    _tables(db,("semantic_mock_receipts",))
    row=db.execute("""SELECT * FROM semantic_mock_receipts WHERE project=? AND user_id=? AND operation_id=?""",
                   (session.project_id,session.user_id,operation)).fetchone()
    require(row is not None,"KEYPOINT_RECEIPT_REQUIRED")
    receipt=json.loads(row["receipt"])
    require(receipt["status"]=="MOCK_ACCEPTED" and receipt["projectId"]==session.project_id
        and receipt["userId"]==session.user_id and receipt["operationId"]==operation
        and receipt["manifestDigest"]==row["manifest_sha"] and receipt["archiveSha256"]==row["archive_sha"]
        and digest(row["archive"])==row["archive_sha"],"KEYPOINT_RECEIPT_MISMATCH")
    return row,receipt


def submit_snapshot(source,destination,*,owner,offline,session,identifier,number,evidence_sha,policy_sha,operation_id,
                    checkpoint=lambda:None,before_publish=lambda:None):
    """Freeze and accept exact bytes under an explicit idempotency key."""
    require(str(uuid.UUID(operation_id))==operation_id,"KEYPOINT_OPERATION_ID")
    def operation(root):
        raw=_build(root,session,identifier,number,evidence_sha,policy_sha)
        with _selected_pair(root,session) as (_,authority,_,_):
            info=validate(raw,session,authority)
        workspace=root/"scopes"/_key(session.user_id,session.project_id)/"studio.sqlite3"
        with FileLock(str(workspace.parent/".studio.lock"),thread_local=False,timeout=0) as lock:
            with keypoint_readonly_scope(workspace,root/AUTHORITY):
                with _keypoint_write_transaction(workspace,lock=lock) as db:
                    _tables(db,("semantic_outbox",))
                    existing=db.execute("SELECT * FROM semantic_outbox WHERE id=? OR (asset_id=? AND revision=?)",
                                        (operation_id,identifier,number)).fetchone()
                    with _authority_writer(root) as remote:
                        authority.check_member(session,remote)
                        descriptor,taxonomy=TaxonomyAuthority._verified(remote,session.project_id,info["taxonomySha256"])
                        policy_receipts(remote,session.project_id,descriptor,taxonomy,info["policyBundle"],current=True)
                        authority._check_task_access(remote,session,info["taskId"])
                        lease=remote.execute("SELECT owner,expires FROM leases WHERE project=? AND task=?",
                                             (session.project_id,info["taskId"])).fetchone()
                        require(lease is not None and lease["owner"]==session.user_id
                                and lease["expires"]>authority.clock(),"LEASE_REQUIRED")
                        if existing is not None:
                            require(existing["id"]==operation_id and existing["archive"]==raw
                                    and existing["state"]=="ACCEPTED","KEYPOINT_IDEMPOTENCY_CONFLICT")
                            row,receipt=_receipt(remote,session,operation_id)
                            require(row["archive"]==raw and json.loads(existing["receipt"])==receipt,
                                    "KEYPOINT_IDEMPOTENCY_CONFLICT")
                            if remote.execute("""SELECT 1 FROM team_events
                                WHERE project=? AND action=? AND target=?""",
                                (session.project_id,REVOKE_ACTION,operation_id)).fetchone():
                                approved=_approved_decision(remote,session,operation_id,receipt)
                                require(_revocation(remote,session,operation_id,receipt,approved) is None,
                                        "KEYPOINT_APPROVAL_REVOKED")
                        else:
                            _tables(remote,("semantic_mock_receipts",))
                            require(remote.execute("""SELECT 1 FROM semantic_mock_receipts
                                WHERE project=? AND user_id=? AND operation_id=?""",
                                (session.project_id,session.user_id,operation_id)).fetchone() is None,
                                "KEYPOINT_IDEMPOTENCY_CONFLICT")
                            now=utc_now()
                            receipt={"receiptId":str(uuid.uuid4()),"operationId":operation_id,
                                "mode":"MOCK","status":"MOCK_ACCEPTED","reviewStatus":"PENDING_REVIEW",
                                "reviewImplemented":True,"projectId":session.project_id,"userId":session.user_id,
                                "assetId":identifier,"revision":number,"manifestDigest":info["manifestDigest"],
                                "archiveSha256":digest(raw),"createdAt":now}
                            remote.execute("INSERT INTO semantic_mock_receipts VALUES (?,?,?,?,?,?,?)",
                                (session.project_id,session.user_id,operation_id,info["manifestDigest"],
                                 digest(raw),raw,json.dumps(receipt)))
                            db.execute("INSERT INTO semantic_outbox VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                                (operation_id,identifier,number,info["manifestDigest"],digest(raw),raw,
                                 info["taskId"],"ACCEPTED",json.dumps(receipt),now,now))
        return {"receipt":receipt,"status":"MOCK_ACCEPTED"}
    return _fork(source,destination,owner=owner,offline=offline,operation=operation,checkpoint=checkpoint,before_publish=before_publish)


def review_snapshot(source,destination,*,owner,offline,session,operation_id,receipt_id,reviewer,
                    decision=None,comment="",checkpoint=lambda:None,before_publish=lambda:None):
    """Claim or decide using the existing independent MOCK review authority."""
    if REVIEWERS.get(reviewer)!=session.project_id or reviewer==session.user_id:
        raise PermissionError("Independent MOCK reviewer required")
    require(decision in (None,"APPROVED","CHANGES_REQUESTED") and isinstance(comment,str)
            and len(comment)<=2000 and (decision!="CHANGES_REQUESTED" or bool(comment.strip())),
            "KEYPOINT_REVIEW_DECISION")
    def operation(root):
        with _selected_pair(root,session) as (_,authority,_,_):
            with transaction(authority.db) as db:
                row,receipt=_receipt(db,session,operation_id)
                raw=row["archive"]
            info=validate(raw,session,authority)
            require(receipt["receiptId"]==receipt_id and info["keypoints"],"KEYPOINT_RECEIPT_MISMATCH")
            require(_build(root,session,info["assetId"],info["revision"],info["evidenceSha256"],
                _wire_policy(raw))==raw,"KEYPOINT_REVIEW_STALE")
            with _authority_writer(root) as db:
                _tables(db,("semantic_review_claims","semantic_review_decisions"))
                authority.check_member(session,db)
                policy_receipts(db,session.project_id,TaxonomyAuthority._verified(db,session.project_id,
                    info["taxonomySha256"])[0],TaxonomyAuthority._verified(db,session.project_id,
                    info["taxonomySha256"])[1],info["policyBundle"],current=True)
                MockReview._require_current(db,session.project_id,session.user_id,receipt)
                key=(session.project_id,session.user_id,operation_id)
                claim=db.execute("SELECT * FROM semantic_review_claims WHERE project=? AND user_id=? AND operation_id=?",key).fetchone()
                prior=db.execute("SELECT * FROM semantic_review_decisions WHERE project=? AND user_id=? AND operation_id=?",key).fetchone()
                if prior is not None and prior["decision"]=="APPROVED":
                    approved=_approved_decision(db,session,operation_id,receipt)
                    require(_revocation(db,session,operation_id,receipt,approved) is None,
                            "KEYPOINT_APPROVAL_REVOKED")
                if decision is None:
                    require(prior is None,"KEYPOINT_REVIEW_ALREADY_DECIDED")
                    if claim is None:
                        db.execute("INSERT INTO semantic_review_claims VALUES (?,?,?,?,?,?)",
                                   (*key,receipt_id,reviewer,utc_now()))
                    else:require((claim["receipt_id"],claim["reviewer"])==(receipt_id,reviewer),"KEYPOINT_REVIEW_CONFLICT")
                    status="IN_REVIEW"
                else:
                    require(claim is not None and (claim["receipt_id"],claim["reviewer"])==(receipt_id,reviewer),
                            "KEYPOINT_REVIEW_CLAIM_REQUIRED")
                    require(prior is None,"KEYPOINT_REVIEW_ALREADY_DECIDED")
                    db.execute("INSERT INTO semantic_review_decisions VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (*key,receipt_id,receipt["manifestDigest"],receipt["archiveSha256"],reviewer,
                         decision,comment.strip(),utc_now()))
                    status=decision
        return {"status":status,"receiptId":receipt_id}
    return _fork(source,destination,owner=owner,offline=offline,operation=operation,checkpoint=checkpoint,before_publish=before_publish)


def _wire_policy(raw):
    from .cv2d_submission import _read,_json
    return _json(_read(raw)["metadata.json"])["keypoints"]["projectionPolicySha256"]


REVOKE_ACTION="KEYPOINT_APPROVAL_REVOKED"


def _approved_decision(db,session,operation_id,receipt):
    _tables(db,("semantic_review_claims","semantic_review_decisions","team_events"))
    key=(session.project_id,session.user_id,operation_id)
    decision=db.execute("SELECT * FROM semantic_review_decisions WHERE project=? AND user_id=? AND operation_id=?",key).fetchone()
    claim=db.execute("SELECT * FROM semantic_review_claims WHERE project=? AND user_id=? AND operation_id=?",key).fetchone()
    require(decision is not None and claim is not None and decision["decision"]=="APPROVED"
        and REVIEWERS.get(decision["reviewer"])==session.project_id and decision["reviewer"]!=session.user_id
        and (claim["receipt_id"],claim["reviewer"])==(receipt["receiptId"],decision["reviewer"])
        and (decision["receipt_id"],decision["manifest_sha"],decision["archive_sha"])==
            (receipt["receiptId"],receipt["manifestDigest"],receipt["archiveSha256"]),"KEYPOINT_APPROVAL_REQUIRED")
    return dict(decision)


def _revocation(db,session,operation_id,receipt,decision):
    """Validate append-only MOCK team events against the exact prior approval."""
    rows=db.execute("""SELECT * FROM team_events WHERE project=? AND action=? AND target=? ORDER BY id""",
                    (session.project_id,REVOKE_ACTION,operation_id)).fetchall()
    require(len(rows)<=1,"KEYPOINT_REVOCATION_CONFLICT")
    if not rows:return None
    from datetime import datetime
    event=rows[0];detail=json_object(event["detail"].encode("utf-8"))
    require(canonical(detail).decode()==event["detail"] and isinstance(event["created_at"],str)
            and event["created_at"].endswith("Z"),"KEYPOINT_REVOCATION_MISMATCH")
    datetime.fromisoformat(event["created_at"].replace("Z","+00:00"))
    require(REVIEWERS.get(event["actor"])==session.project_id and event["actor"]!=session.user_id
        and set(detail)=={"userId","receiptId","manifestDigest","archiveSha256","decisionSha256","reason"}
        and detail["userId"]==session.user_id and detail["receiptId"]==receipt["receiptId"]
        and detail["manifestDigest"]==receipt["manifestDigest"]
        and detail["archiveSha256"]==receipt["archiveSha256"]
        and detail["decisionSha256"]==digest(canonical(decision))
        and isinstance(detail["reason"],str) and 0<len(detail["reason"].strip())<=2000,
        "KEYPOINT_REVOCATION_MISMATCH")
    return dict(event)


def revoke_approval_snapshot(source,destination,*,owner,offline,session,operation_id,receipt_id,reviewer,reason,
                             checkpoint=lambda:None,before_publish=lambda:None):
    """Append a revocation to a new offline copy; retain the original decision."""
    if REVIEWERS.get(reviewer)!=session.project_id or reviewer==session.user_id:
        raise PermissionError("Independent MOCK reviewer required")
    require(isinstance(reason,str) and 0<len(reason.strip())<=2000,"KEYPOINT_REVOCATION_REASON")
    def operation(root):
        with _selected_pair(root,session) as (_,authority,_,_):
            with _authority_writer(root) as db:
                authority.check_member(session,db)
                row,receipt=_receipt(db,session,operation_id)
                require(receipt["receiptId"]==receipt_id,"KEYPOINT_RECEIPT_MISMATCH")
                info=validate(row["archive"],session,authority)
                require(info.get("keypoints"),"KEYPOINT_RECEIPT_MISMATCH")
                decision=_approved_decision(db,session,operation_id,receipt)
                existing=_revocation(db,session,operation_id,receipt,decision)
                if existing is not None:
                    require(existing["actor"]==reviewer and
                        json_object(existing["detail"].encode())["reason"]==reason.strip(),
                        "KEYPOINT_REVOCATION_CONFLICT")
                else:
                    detail={"userId":session.user_id,"receiptId":receipt_id,
                        "manifestDigest":receipt["manifestDigest"],"archiveSha256":receipt["archiveSha256"],
                        "decisionSha256":digest(canonical(decision)),"reason":reason.strip()}
                    db.execute("INSERT INTO team_events(project,actor,action,target,detail,created_at) VALUES (?,?,?,?,?,?)",
                        (session.project_id,reviewer,REVOKE_ACTION,operation_id,canonical(detail).decode(),utc_now()))
        return {"status":"MOCK_APPROVAL_REVOKED","receiptId":receipt_id}
    return _fork(source,destination,owner=owner,offline=offline,operation=operation,checkpoint=checkpoint,before_publish=before_publish)


@contextmanager
def _current_approved_artifact(root,session,operation_id,receipt_id,*,all_policies=False):
    """One exact approved artifact, rechecked against the live fenced pair."""
    require(type(all_policies) is bool,"KEYPOINT_COCO_POLICY")
    _verify_fenced_scopes(root)
    _verify_publications(root)
    with _selected_pair(root,session) as (_,authority,_,_):
        with transaction(authority.db) as db:
            row,receipt=_receipt(db,session,operation_id)
            require(receipt["receiptId"]==receipt_id,"KEYPOINT_RECEIPT_MISMATCH")
            decision=_approved_decision(db,session,operation_id,receipt)
            require(_revocation(db,session,operation_id,receipt,decision) is None,
                    "KEYPOINT_APPROVAL_REVOKED")
            MockReview._require_current(db,session.project_id,session.user_id,receipt)
            raw=row["archive"]
            info=validate(raw,session,authority)
            descriptor,taxonomy=TaxonomyAuthority._verified(db,session.project_id,info["taxonomySha256"])
            policy_receipts(db,session.project_id,descriptor,taxonomy,info["policyBundle"],current=True)
            require(TaxonomyAuthority.current_row(db,session.project_id)["sha"]==descriptor.sha256,
                    "KEYPOINT_APPROVAL_STALE")
            authority._check_task_access(db,session,info["taskId"])
            require(_build(root,session,info["assetId"],info["revision"],info["evidenceSha256"],
                           _wire_policy(raw))==raw,"KEYPOINT_APPROVAL_STALE")
            from .cv2d_submission import _read
            payload=_read(raw)
            coco=payload["instances.coco.json"]
            image=payload["images/canonical.png"]
            manifest={"scope":"MOCK_APPROVED_REVISION","trainingEligible":False,
                "receiptId":receipt_id,"operationId":operation_id,"reviewer":decision["reviewer"],
                "reviewedAt":decision["decided_at"],"archiveSha256":digest(raw),
                "manifestDigest":receipt["manifestDigest"],"cocoSha256":digest(coco),
                "imageFile":"images/canonical.png","imageSha256":digest(image),
                "evidenceSha256":info["evidenceSha256"],"policySha256":_wire_policy(raw),
                "facialAttributesExported":False,
                **({"isteAncestor":info["isteAncestor"]} if "isteAncestor" in info else {})}
            if all_policies:
                from .cv2d_keypoint_coco_candidate import preview_keypoints_coco_union
                from .cv2d_keypoint_augmentation import _parent_intent
                pins={sha:canonical(value) for sha,value in json_object(payload["task-policies.json"]).items()}
                policies=sorted(sha for sha,value in pins.items() if json_object(value)["taskProfile"]==PROFILE)
                preview=preview_keypoints_coco_union(payload["task-evidence.json"],info["evidenceSha256"],
                    descriptor,taxonomy,json_object(payload["annotation.json"]),pins,policy_shas=policies,
                    image_id=1,file_name="images/canonical.png",geometry_intent=_parent_intent(payload),
                    iste_ancestor=info.get("isteAncestor"))
                # The original wire archive retains exactly the reviewed COCO.
                # The additional view is a deterministic projection of the
                # same reviewed evidence, not a new approval or a wire rewrite.
                manifest.update(scope="MOCK_APPROVED_REVISION_DERIVED_COCO",
                    wireCocoSha256=digest(coco),projection=preview["evidence"],
                    previewSha256=preview["previewSha256"],cocoSha256=digest(preview["cocoBytes"]))
                coco=preview["cocoBytes"]
            yield raw,coco,image,manifest


def resolve_approved_keypoint_receipt(root,session,identifier,number,evidence_sha):
    """Discover the current accepted local operation; no invented approval or role."""
    root=_directory(root)
    _verify_fenced_scopes(root)
    with _selected_pair(root,session) as (studio,authority,descriptor,taxonomy):
        with transaction(studio.db_path) as db:
            _,revision,provenance=_context(studio,db,session,authority,identifier,number,descriptor,taxonomy)
            _,pins,_=_verified_revision(db,session,authority,identifier,revision,provenance,descriptor,taxonomy,evidence_sha)
            require(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='semantic_outbox'").fetchone()
                    is not None,"KEYPOINT_APPROVAL_REQUIRED")
            operations=db.execute("""SELECT id,receipt FROM semantic_outbox
                WHERE asset_id=? AND revision=? AND state='ACCEPTED' LIMIT 2""",(identifier,number)).fetchall()
            require(bool(operations),"KEYPOINT_APPROVAL_REQUIRED")
            require(len(operations)==1,"KEYPOINT_APPROVAL_AMBIGUOUS")
            op=operations[0]["id"];receipt=json.loads(operations[0]["receipt"])["receiptId"]
    with _current_approved_artifact(root,session,op,receipt) as (_,_,_,manifest):
        require(manifest["evidenceSha256"]==evidence_sha,"KEYPOINT_APPROVAL_STALE")
    return {"operationId":op,"receiptId":receipt,"evidenceSha256":evidence_sha,
            "projectionPolicies":sorted(sha for sha,raw in pins.items() if json_object(raw)["taskProfile"]==PROFILE)}


def publish_approved_revision(root,destination,*,owner,offline,session,operation_id,receipt_id,all_policies=False):
    """Publish immutable approved MOCK bytes, rechecking current authority."""
    require(offline is True,"KEYPOINT_OFFLINE_REQUIRED")
    _owner(owner);root=_directory(root);dest=_destination(destination,root)
    with _current_approved_artifact(root,session,operation_id,receipt_id,all_policies=all_policies) as (raw,coco,image,manifest):
        with tempfile.TemporaryDirectory(prefix=".keypoints-artifact-",dir=dest.parent) as tmp:
            stage=Path(tmp)/"artifact";stage.mkdir()
            (stage/"images").mkdir()
            for name,data in (("submission.zip",raw),("instances.coco.json",coco),
                              ("images/canonical.png",image),("manifest.json",canonical(manifest))):
                (stage/name).write_bytes(data)
            _sync_tree(stage)
            _publish_no_replace(stage,dest)
            ContentStore._sync_directory(dest.parent)
    return dict(manifest,destination=str(dest))



def validate_snapshot(root,session,raw):
    """Read-only validation in the exact fenced pair."""
    _verify_fenced_scopes(_directory(root))
    with _selected_pair(_directory(root),session) as (_,authority,_,_):
        return validate(raw,session,authority)


def _verify_publications(root):
    """Recheck new wire bytes against both persisted ledgers on each fork."""
    import io
    import zipfile
    from .authority_recovery import _scope_paths, _scope_inventory
    from .mock_catalog import MockSession
    from .mock_submission import MAX_PACKAGE
    from .cv2d_submission import MAX_SET_BYTES
    from .cv2d_keypoint_wire import VERSION

    def version(raw):
        require(type(raw) is bytes and 0<len(raw)<=MAX_PACKAGE,"KEYPOINT_WIRE_SIZE")
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            entries=[i for i in archive.infolist() if i.filename=="manifest.json"]
            require(len(entries)==1 and entries[0].file_size<=MAX_SET_BYTES,"KEYPOINT_WIRE_MANIFEST")
            return json_object(archive.read(entries[0])).get("schemaVersion")

    for key,path in _scope_paths(root).items():
        with keypoint_readonly_scope(path,root/AUTHORITY),transaction(path) as db:
            identity=_scope_inventory(db,key)
            session=MockSession(identity["userId"],identity["projectId"])
            tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "semantic_outbox" not in tables:continue
            for row in db.execute("SELECT * FROM semantic_outbox"):
                if version(row["archive"])!=VERSION:continue
                with _selected_pair(root,session) as (_,authority,_,_):
                    info=validate(row["archive"],session,authority)
                    require(row["state"]=="ACCEPTED" and
                        (row["asset_id"],row["revision"],row["manifest_sha"],row["archive_sha"],row["task_id"])==
                        (info["assetId"],info["revision"],info["manifestDigest"],info["archiveSha256"],info["taskId"]),
                        "KEYPOINT_OUTBOX_IDENTITY")
                    draft=db.execute("SELECT evidence_sha,policies_sha FROM cv2d_revision_drafts WHERE asset_id=? AND revision=?",
                                     (row["asset_id"],row["revision"])).fetchone()
                    require(draft is not None and (draft["evidence_sha"],draft["policies_sha"])==
                            (info["evidenceSha256"],digest(info["policyBundle"])),"KEYPOINT_OUTBOX_DRAFT")
                    if info.get("isteAncestor") is not None:
                        from .cv2d_submission import _read
                        payload=_read(row["archive"])
                        meta=json_object(payload["metadata.json"])
                        rev=json_object(payload["annotation.json"])
                        pins={k:canonical(v) for k,v in json_object(info["policyBundle"]).items()}
                        lineage=_collect_iste_lineage(db,rev,canonical(meta["source"]),info["isteAncestor"],pins)
                        require(canonical(lineage)==canonical(meta["keypoints"]["isteLineage"]),
                                "KEYPOINT_OUTBOX_ISTE_HISTORY")
                    with transaction(authority.db) as remote:
                        accepted,receipt=_receipt(remote,session,row["id"])
                        require(accepted["archive"]==row["archive"] and json.loads(row["receipt"])==receipt,
                                "KEYPOINT_RECEIPT_MISMATCH")
                        if remote.execute("""SELECT 1 FROM team_events
                            WHERE project=? AND action=? AND target=?""",
                            (session.project_id,REVOKE_ACTION,row["id"])).fetchone():
                            decision=_approved_decision(remote,session,row["id"],receipt)
                            _revocation(remote,session,row["id"],receipt,decision)
    # Reject orphaned revocation events as well as events attached to legacy receipts.
    paths=_scope_paths(root)
    with closing(sqlite3.connect((root/AUTHORITY).absolute().as_uri()+"?mode=ro",uri=True)) as db:
        db.row_factory=sqlite3.Row
        tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "team_events" not in tables:return
        for event in db.execute("SELECT * FROM team_events WHERE action=?",(REVOKE_ACTION,)):
            detail=json_object(event["detail"].encode())
            session=MockSession(detail["userId"],event["project"])
            path=paths.get(_key(session.user_id,session.project_id))
            require(path is not None,"KEYPOINT_REVOCATION_ORPHAN")
            row,receipt=_receipt(db,session,event["target"])
            require(version(row["archive"])==VERSION,"KEYPOINT_REVOCATION_ORPHAN")
            with keypoint_readonly_scope(path,root/AUTHORITY),transaction(path) as local:
                require(local.execute("""SELECT 1 FROM semantic_outbox
                    WHERE id=? AND archive_sha=? AND state='ACCEPTED'""",
                    (event["target"],receipt["archiveSha256"])).fetchone() is not None,
                    "KEYPOINT_REVOCATION_ORPHAN")
            decision=_approved_decision(db,session,event["target"],receipt)
            _revocation(db,session,event["target"],receipt,decision)
