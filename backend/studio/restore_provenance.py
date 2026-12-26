"""Restore-time independent local evidence integrity; no inference or OpenCV replay."""
import hashlib
import json


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def object_digest(obj):
    return sha(json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode("utf-8"))


def _verify_cv2d_drafts(db,checkpoint,*,has_intent=False,keypoint=False):
    """Verify historical local revision/evidence semantics, not remote approval.

    The backup BLOB streaming pass has already checked the stored digests.
    Reuse the existing historical taxonomy/revision and task validators. The
    saved provenance is a local claim: do not replay remote source pixels or
    interpret the saved policy as current/published.
    """
    from .cv2d_revision_draft import _saved_fields
    from .cv2d_task_policy import verify_evidence_set,verify_geometry_intent
    from .project_taxonomy import Descriptor
    from .training_class_mapping import canonical,json_object,require
    # Optional empty evidence table does not imply a project-bound workspace.
    if db.execute("SELECT 1 FROM cv2d_revision_drafts LIMIT 1").fetchone() is None:
        return
    scope=db.execute("SELECT project_id,user_id FROM project_workflow_scope WHERE singleton=1").fetchone()
    require(scope is not None,"Restore CV2D workspace scope missing")
    for identifier,number in db.execute("SELECT asset_id,revision FROM cv2d_revision_drafts ORDER BY asset_id,revision"):
        checkpoint()
        try:
            asset=db.execute("SELECT id,canonical_sha,source_sha,width,height FROM assets WHERE id=?",(identifier,)).fetchone()
            rev=db.execute("SELECT revision,status,objects_json FROM annotation_revisions WHERE asset_id=? AND revision=?",
                           (identifier,number)).fetchone()
            require(asset is not None and rev is not None and rev["status"]=="DRAFT","CV2D_RESTORE_REVISION")
            pinned,objects,labels,attributes,disposition=_saved_fields(db,identifier,rev)
            require(pinned["project_id"]==scope["project_id"] and pinned["canonical_sha"]==asset["canonical_sha"],
                    "CV2D_RESTORE_BINDING")
            snapshot=db.execute("""SELECT payload,sha,size FROM project_taxonomy_snapshots
                WHERE project_id=? AND taxonomy_id=? AND version=?""",
                (pinned["project_id"],pinned["taxonomy_id"],pinned["version"])).fetchone()
            require(snapshot is not None and snapshot["sha"]==pinned["sha"],"CV2D_RESTORE_TAXONOMY")
            descriptor=Descriptor(pinned["project_id"],pinned["taxonomy_id"],pinned["version"],
                                  pinned["sha"],snapshot["size"])
            row=db.execute("SELECT evidence,evidence_sha,policies,provenance,provenance_sha FROM cv2d_revision_drafts WHERE asset_id=? AND revision=?",
                           (identifier,number)).fetchone()
            source=json_object(row["provenance"])
            require(canonical(source)==row["provenance"] and
                    (source["projectId"],source["userId"],source["imageId"],source["imageSha256"])==
                    (scope["project_id"],scope["user_id"],identifier,asset["canonical_sha"]),
                    "CV2D_RESTORE_SOURCE_IDENTITY")
            if source["schemaVersion"]=="CV2D_LOCAL_ROOT_PROVENANCE_1":
                require(source["sourceSha256"]==asset["source_sha"],"CV2D_RESTORE_SOURCE_DIGEST")
            elif source["schemaVersion"]=="CV2D_SOURCE_PROVENANCE_2":
                root=db.execute("SELECT canonical_sha,source_sha FROM assets WHERE id=?",(source["rootImageId"],)).fetchone()
                require(root is not None and (root["canonical_sha"],root["source_sha"])==
                        (source["rootCanonicalSha256"],source["sourceSha256"]),"CV2D_RESTORE_SOURCE_ROOT")
            elif keypoint and source["schemaVersion"] in ("CV2D_KEYPOINT_HFLIP_PROVENANCE_1","CV2D_KEYPOINT_TRANSFORM_PROVENANCE_1"):
                from .cv2d_keypoint_augmentation import verify_local_edge
                child=db.execute("SELECT * FROM assets WHERE id=?",(identifier,)).fetchone()
                verify_local_edge(db,child,source)
            else:
                raise ValueError("CV2D_RESTORE_SOURCE_VERSION")
            revision={"projectId":scope["project_id"],"userId":scope["user_id"],"imageId":identifier,
                "annotationRevision":number,"imageSha256":asset["canonical_sha"],"taxonomySha256":descriptor.sha256,
                "width":asset["width"],"height":asset["height"],"materialCategoryIds":labels,
                "objects":objects,"attributes":attributes,"imageDisposition":disposition,
                "sourceSha256":source["sourceSha256"],"groupId":source["groupId"],
                "provenanceSha256":row["provenance_sha"],"saraProvenanceSha256":None}
            policies=json_object(row["policies"])
            require(canonical(policies)==row["policies"],"CV2D_POLICY_CANONICAL")
            pins={key:canonical(value) for key,value in policies.items()}
            from .cv2d_keypoint_policy import (PROFILE,verify_keypoint_evidence_set)
            from .cv2d_revision_draft import _keypoint_iste_ancestor
            is_point=any(value.get("taskProfile")==PROFILE for value in policies.values())
            require(source["schemaVersion"] not in ("CV2D_KEYPOINT_HFLIP_PROVENANCE_1","CV2D_KEYPOINT_TRANSFORM_PROVENANCE_1") or is_point,
                    "KEYPOINT_HFLIP_RECOVERY_EVIDENCE")
            if is_point:
                require(keypoint,"KEYPOINT_RESTORE_NOT_ADMITTED")
                intent=None
                if has_intent:
                    stored=db.execute("SELECT payload,payload_sha FROM geometry_intent_evidence WHERE asset_id=? AND revision=?",
                                      (identifier,number)).fetchone()
                    if stored is not None:
                        intent=tuple(stored)
                legacy={k:v for k,v in pins.items() if policies[k].get("taskProfile")!=PROFILE}
                ancestor=_keypoint_iste_ancestor(db,identifier,number-1,descriptor,snapshot["payload"],
                    revision,row["provenance"],legacy,intent,successor_evidence=row["evidence"])
                verify_keypoint_evidence_set(row["evidence"],row["evidence_sha"],descriptor,
                    snapshot["payload"],revision,pins,geometry_intent=intent,iste_ancestor=ancestor)
            else:
                verify_evidence_set(row["evidence"],row["evidence_sha"],descriptor,snapshot["payload"],revision,pins)
            if has_intent and not is_point:
                # Restore is historical integrity, never current authority or
                # training admission. The streaming pass bounded every payload.
                intent=db.execute("""SELECT payload,payload_sha FROM geometry_intent_evidence
                    WHERE asset_id=? AND revision=?""",(identifier,number)).fetchone()
                if intent is not None:
                    verify_geometry_intent(intent["payload"],intent["payload_sha"],
                                           descriptor,snapshot["payload"],revision,pins)
        except (ValueError,KeyError,TypeError,IndexError,AttributeError) as exc:
            raise ValueError("Restore CV2D revision evidence mismatch: "+str(exc)) from exc
        checkpoint()


def verify(db,tables,checkpoint,*,keypoint=False):
    from .ai_provenance import ISTE_AI_MAX_BYTES,_verify_iste_record
    import sqlite3
    for table in ("ai_acceptance_events","mask_operation_events"):
        # v7 predates these additive sidecars. Missing legacy table is not evidence.
        if table not in tables:continue
        ai=table=="ai_acceptance_events"
        extra=",proposal_id" if ai else ""
        limit=ISTE_AI_MAX_BYTES+65536 if ai else 1_000_000
        if db.execute(f"SELECT 1 FROM {table} WHERE length(CAST(evidence_json AS BLOB))>? LIMIT 1",(limit,)).fetchone():
            raise ValueError("Restore provenance size limit: "+table)
        for row in db.execute(f"SELECT asset_id,revision,evidence_json,evidence_sha{extra} FROM {table} ORDER BY asset_id,revision"):
            checkpoint()
            asset,revision,raw,expected=row[:4]
            if not isinstance(raw,str) or len(raw.encode("utf-8"))>limit or sha(raw.encode("utf-8"))!=expected:
                raise ValueError("Restore provenance checksum mismatch: "+table)
            try:
                event=json.loads(raw)
                canonical=db.execute("SELECT canonical_sha FROM assets WHERE id=?",(asset,)).fetchone()
                if (not canonical or event["canonicalSha256"]!=canonical[0] or
                    event["assetId"]!=asset or type(event["inputRevision"]) is not int or
                    event["inputRevision"]!=revision-1 or type(revision)is not int or revision<1):
                    raise ValueError("Restore provenance identity mismatch")
                if ai:
                    version=event["schemaVersion"]
                    if (version not in ("LOCAL_AI_ACCEPTANCE_1","LOCAL_AI_ACCEPTANCE_ISTE_1") or event["acceptedRevision"]!=revision
                            or event["proposalId"]!=row[4] or event["humanAccepted"] is not True):
                        raise ValueError("Restore AI provenance identity mismatch")
                    if version=="LOCAL_AI_ACCEPTANCE_ISTE_1":
                        from .ai_provenance import encoded
                        if raw.encode("utf-8")!=encoded(event):raise ValueError("Restore ISTE AI canonical evidence")
                        old_factory=db.row_factory
                        db.row_factory=sqlite3.Row
                        try:
                            original=db.execute("SELECT objects_json FROM annotation_revisions WHERE asset_id=? AND revision=?",(asset,revision)).fetchone()
                            if original is None:raise ValueError("Restore ISTE AI revision missing")
                            _verify_iste_record(db,event,original,checkpoint=checkpoint)
                        finally:db.row_factory=old_factory
                    elif "iste" in event or len(raw)>1_000_000:
                        raise ValueError("Restore legacy AI evidence contract")
                    refs=[(revision,event["proposalId"],event["acceptedObjectSha256"])]
                else:
                    if (event["schemaVersion"]!="LOCAL_MASK_OPERATION_1" or event["savedRevision"]!=revision
                            or event["humanConfirmed"] is not True or revision<2 or
                            not isinstance(event["outputs"],list) or not 1<=len(event["outputs"])<=8):
                        raise ValueError("Restore mask provenance identity mismatch")
                    refs=[(revision-1,event["sourceId"],event["sourceObjectSha256"])]
                    refs.extend((revision,o["id"],o["sha256"]) for o in event["outputs"])
                    if len({o["id"] for o in event["outputs"]})!=len(event["outputs"]):
                        raise ValueError("Restore provenance duplicate output")
                for rev,identifier,digest in refs:
                    checkpoint()
                    saved=db.execute("SELECT objects_json FROM annotation_revisions WHERE asset_id=? AND revision=?",(asset,rev)).fetchone()
                    matches=[o for o in json.loads(saved[0]) if o["id"]==identifier] if saved else []
                    if len(matches)!=1 or object_digest(matches[0])!=digest:
                        raise ValueError("Restore provenance geometry mismatch")
            except (KeyError,TypeError,IndexError,AttributeError) as exc:
                raise ValueError("Invalid restore provenance record") from exc

    # Verify every SARA approval, including absence of a required sidecar.
    # Historical no-change approvals remain compatible; significant legacy
    # edits without evidence fail closed and require re-review from source.
    import sqlite3
    old_factory=db.row_factory
    db.row_factory=sqlite3.Row
    try:
        from .sara_review import local_report,validate_evidence,read
        if "cv2d_revision_drafts" in tables:
            _verify_cv2d_drafts(db,checkpoint,has_intent="geometry_intent_evidence" in tables,keypoint=keypoint)
        seen=set()
        if "augmentation_recipes" in tables:
            for row in db.execute("""SELECT r.asset_id,r.revision,r.actor,r.objects_json,a.operation,
                q.recipe_json FROM annotation_revisions r JOIN assets a ON a.id=r.asset_id
                LEFT JOIN augmentation_recipes q ON q.asset_id=a.id
                WHERE r.status='APPROVED' AND (a.operation='ROTATE_AFFINE' OR r.actor='mock-local-reviewer-sara-coverage')"""):
                checkpoint()
                recipe=json.loads(row["recipe_json"]) if row["recipe_json"] else {}
                if "sourceAware" not in recipe and row["actor"]!="mock-local-reviewer-sara-coverage":
                    continue
                if row["operation"]!="ROTATE_AFFINE" or "sourceAware" not in recipe or row["actor"]!="mock-local-reviewer-sara-coverage":
                    raise ValueError("Restore SARA approval identity mismatch")
                identifier,revision=row["asset_id"],row["revision"]
                asset=db.execute("SELECT id,width,height FROM assets WHERE id=?",(identifier,)).fetchone()
                value=read(db,identifier,revision)
                validate_evidence(local_report(db,asset,revision,json.loads(row["objects_json"])),value)
                if value is not None:seen.add((identifier,revision))
        if "sara_edit_reviews" in tables:
            for identifier,revision,raw in db.execute("SELECT asset_id,revision,evidence FROM sara_edit_reviews"):
                checkpoint()
                if (identifier,revision) not in seen or not isinstance(raw,str) or len(raw)>1_000_000:
                    raise ValueError("Restore SARA edit review identity mismatch")
    finally:
        db.row_factory=old_factory
