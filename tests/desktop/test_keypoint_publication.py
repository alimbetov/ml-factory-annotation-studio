"""Actual isolated MOCK authority, wire and publication integration."""
from copy import deepcopy
import uuid

import pytest

from backend.studio.training_class_mapping import canonical,digest,json_object
from test_cv2d_keypoints import kp_policy,claim,revision_content


@pytest.fixture(params=["bbox","intent","segmentation"])
def prepared(tmp_path,request):
    from PIL import Image
    from backend.studio.db import transaction,preview_readonly_scope
    from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
    from backend.studio.mock_intake import MockIntake
    from backend.studio.mock_outbox import MockOutbox
    from backend.studio.mock_review import MockReview
    from backend.studio.cv2d_policy_authority import _ensure
    from backend.studio.project_taxonomy import TaxonomyAuthority,TaxonomyCache
    from backend.studio.service import Studio
    from backend.studio.source_local import register
    from backend.studio.cv2d_revision_draft import _context
    from backend.studio.authority_recovery import backup_authority
    from backend.studio.cv2d_keypoint_storage import persist_keypoint_snapshot
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    workspace=workspace_for(authority.root,session)
    with Studio(workspace) as studio:
        MockIntake(studio,session,authority)
        d,t=TaxonomyAuthority(authority).current(session)
        cache=TaxonomyCache(studio,session,authority);cache.store(d,t)
        path=tmp_path/"root.png";Image.new("RGB",(7,3),(10,20,30)).save(path)
        asset=studio.import_file(path);identifier=asset["id"]
        studio.bind_project_taxonomy(cache,d,identifier,["PL-LEAF"])
        source=register(studio,session,authority,identifier,confirmed=True)
        authority.change_lease(session,source.task_id,0,"claim")
        MockOutbox(studio,session,authority);MockReview(authority)
        with transaction(authority.db,write=True) as db:_ensure(db)
        objects=[{"id":"obj","categoryId":"PL-DAMAGE","points":[[0,0],[7,0],[7,3],[0,3]]}]
        if request.param!="bbox":
            from backend.studio.cv2d_task_policy import build_policy
            from backend.studio.cv2d_policy_authority import publish
            from backend.studio.cv2d_revision_draft import save_runtime_geometry_draft
            base=studio.save(identifier,0,[])
            profile="INSTANCE_SEGMENTATION" if request.param=="segmentation" else "OBJECT_DETECTION"
            detection=build_policy(d,t,profile,domain="wire-intent",
                guideline_version="1",guideline_text="Review bounds.")
            publish(authority,"taxonomy-admin-plants",detection)
            draft=save_runtime_geometry_draft(studio,session,authority,identifier,base["revision"],
                objects,[claim(detection)],{"obj":({"intent":"REGION_CONTOUR","sourceTool":"DRAW"}
                    if request.param=="segmentation" else {"intent":"AXIS_ALIGNED_BOUND","sourceTool":"BOX"})},
                migrate=True)["asset"]
        else:
            draft=studio.save(identifier,0,objects)
        p=kp_policy(d,t)
        with preview_readonly_scope(),transaction(studio.db_path) as db:
            _,rev,_=_context(studio,db,session,authority,identifier,draft["revision"],d,t)
        content=revision_content(d,t,rev,p)
        if request.param=="segmentation":content["instances"][0]["regionRole"]="TRUE_SEGMENTATION"
    backup=tmp_path/"backup"
    anchor=backup_authority(authority.root,backup,owner="qualification",offline=True)["manifestSha256"]
    root=tmp_path/"keypoints"
    head=persist_keypoint_snapshot(backup,root,anchor,owner="qualification",session=session,
        identifier=identifier,expected=draft["revision"],claims=[claim(p)],content=content)
    return tmp_path,root,session,identifier,head,p


def test_authority_wire_review_and_published_bytes(prepared):
    from backend.studio.cv2d_keypoint_publication import (publish_policy_snapshot,submit_snapshot,
        review_snapshot,publish_approved_revision,_build,_receipt)
    from backend.studio.cv2d_keypoint_storage import _selected_pair
    from backend.studio.cv2d_keypoint_wire import validate,dispatch
    from backend.studio.db import transaction
    from backend.studio.cv2d_submission import _read,_pack,_manifest,checksums,_json
    tmp,root,session,identifier,head,p=prepared
    common={"owner":"qualification","offline":True}
    n,sha=head["revision"],head["evidenceSha256"]
    with pytest.raises(ValueError,match="CV2D_POLICY_NOT_APPROVED"):
        _build(root,session,identifier,n,sha,digest(p))
    with pytest.raises(PermissionError):
        publish_policy_snapshot(root,tmp/"bad-admin",**common,administrator="annotator-a",raw=p)
    pub=tmp/"policy"
    publish_policy_snapshot(root,pub,**common,administrator="taxonomy-admin-plants",raw=p)
    with pytest.raises(ValueError,match="CV2D_POLICY_VERSION_CONFLICT"):
        publish_policy_snapshot(pub,tmp/"conflict",**common,administrator="taxonomy-admin-plants",raw=p)
    raw=_build(pub,session,identifier,n,sha,digest(p))
    with _selected_pair(pub,session) as (_,authority,_,_):
        info=validate(raw,session,authority)
        assert dispatch(raw,session,authority)==info and info["keypoints"]
        assert _build(pub,session,identifier,n,sha,digest(p))==raw
        payload=_read(raw)
        unknown=_json(payload.pop("manifest.json"))
        unknown["schemaVersion"]="3.9.0"
        payload["manifest.json"]=canonical(unknown)
        payload["checksums.sha256"]=checksums(payload)
        with pytest.raises(ValueError,match="KEYPOINT_WIRE_UNKNOWN_VERSION"):
            dispatch(_pack(payload),session,authority)

        def mutate(name,change):
            payload=_read(raw)
            manifest=_json(payload.pop("manifest.json"))
            value=_json(payload[name]);change(value);payload[name]=canonical(value)
            payload["manifest.json"]=canonical(_manifest(_json(payload["annotation.json"]),
                manifest["createdAt"],payload,"3.2.0"))
            payload["checksums.sha256"]=checksums(payload)
            return _pack(payload)
        for name,change in (
            ("instances.coco.json",lambda v:v["annotations"][0]["keypoints"].__setitem__(2,1)),
            ("metadata.json",lambda v:v["keypoints"]["policyReceipts"][digest(p)].__setitem__("actor","forged")),
            ("metadata.json",lambda v:v["keypoints"].__setitem__("extra",True)),
            ("task-evidence.json",lambda v:v["landmarkContent"]["instances"][0]["points"][0].__setitem__("state","UNKNOWN")),
            ("annotation.json",lambda v:v.__setitem__("saraProvenanceSha256","a"*64))):
            with pytest.raises(ValueError):
                dispatch(mutate(name,change),session,authority)
    operation=str(uuid.uuid4());submitted=tmp/"submitted"
    result=submit_snapshot(pub,submitted,**common,session=session,identifier=identifier,number=n,
        evidence_sha=sha,policy_sha=digest(p),operation_id=operation)
    receipt=result["receipt"];assert receipt["archiveSha256"]==digest(raw)
    retry=tmp/"retry"
    repeated=submit_snapshot(submitted,retry,**common,session=session,identifier=identifier,number=n,
        evidence_sha=sha,policy_sha=digest(p),operation_id=operation)
    assert repeated["receipt"]==receipt
    with pytest.raises(ValueError,match="KEYPOINT_IDEMPOTENCY_CONFLICT"):
        submit_snapshot(submitted,tmp/"other-operation",**common,session=session,identifier=identifier,number=n,
            evidence_sha=sha,policy_sha=digest(p),operation_id=str(uuid.uuid4()))

    with pytest.raises(ValueError,match="KEYPOINT_APPROVAL_REQUIRED"):
        publish_approved_revision(submitted,tmp/"not-approved",**common,session=session,
                                  operation_id=operation,receipt_id=receipt["receiptId"])
    with pytest.raises(PermissionError):
        review_snapshot(submitted,tmp/"bad-review",**common,session=session,operation_id=operation,
                        receipt_id=receipt["receiptId"],reviewer="annotator-a")
    with pytest.raises(ValueError,match="KEYPOINT_REVIEW_CLAIM_REQUIRED"):
        review_snapshot(submitted,tmp/"no-claim",**common,session=session,operation_id=operation,
                        receipt_id=receipt["receiptId"],reviewer="reviewer-plants",decision="APPROVED")
    claimed=tmp/"claimed"
    review_snapshot(submitted,claimed,**common,session=session,operation_id=operation,
                    receipt_id=receipt["receiptId"],reviewer="reviewer-plants")
    approved=tmp/"approved"
    review_snapshot(claimed,approved,**common,session=session,operation_id=operation,
                    receipt_id=receipt["receiptId"],reviewer="reviewer-plants",decision="APPROVED")
    artifact=tmp/"artifact"
    manifest=publish_approved_revision(approved,artifact,**common,session=session,
                                       operation_id=operation,receipt_id=receipt["receiptId"])
    assert (artifact/"submission.zip").read_bytes()==raw
    assert digest((artifact/"instances.coco.json").read_bytes())==manifest["cocoSha256"]
    assert digest((artifact/manifest["imageFile"]).read_bytes())==manifest["imageSha256"]
    from pycocotools.coco import COCO
    from PIL import Image
    coco=COCO(str(artifact/"instances.coco.json"))
    image=coco.loadImgs([1])[0]
    with Image.open(artifact/image["file_name"]) as pixels:
        assert pixels.size==(image["width"],image["height"])
    assert manifest["trainingEligible"] is False
    assert not (tmp/"not-approved").exists() and not (tmp/"no-claim").exists()
    from backend.studio.cv2d_keypoint_publication import revoke_approval_snapshot
    with pytest.raises(PermissionError):
        revoke_approval_snapshot(approved,tmp/"forged-revoke",**common,session=session,
            operation_id=operation,receipt_id=receipt["receiptId"],reviewer="annotator-a",reason="Correction")
    with pytest.raises(ValueError,match="KEYPOINT_REVOCATION_REASON"):
        revoke_approval_snapshot(approved,tmp/"empty-revoke",**common,session=session,
            operation_id=operation,receipt_id=receipt["receiptId"],reviewer="reviewer-plants",reason=" ")
    revoked=tmp/"revoked"
    revoke_approval_snapshot(approved,revoked,**common,session=session,operation_id=operation,
        receipt_id=receipt["receiptId"],reviewer="reviewer-plants",reason="Incorrect landmarks")
    repeated_revoke=tmp/"repeated-revoke"
    revoke_approval_snapshot(revoked,repeated_revoke,**common,session=session,operation_id=operation,
        receipt_id=receipt["receiptId"],reviewer="reviewer-plants",reason="Incorrect landmarks")
    with pytest.raises(ValueError,match="KEYPOINT_REVOCATION_CONFLICT"):
        revoke_approval_snapshot(revoked,tmp/"conflicting-revoke",**common,session=session,
            operation_id=operation,receipt_id=receipt["receiptId"],reviewer="reviewer-plants",reason="Other reason")
    with pytest.raises(ValueError,match="KEYPOINT_APPROVAL_REVOKED"):
        publish_approved_revision(revoked,tmp/"revoked-artifact",**common,session=session,
            operation_id=operation,receipt_id=receipt["receiptId"])
    with pytest.raises(ValueError,match="KEYPOINT_APPROVAL_REVOKED"):
        submit_snapshot(revoked,tmp/"revoked-retry",**common,session=session,identifier=identifier,
            number=n,evidence_sha=sha,policy_sha=digest(p),operation_id=operation)
    assert (artifact/"submission.zip").read_bytes()==raw
    assert not (tmp/"revoked-artifact").exists()
    # Corrupt only the isolated test copy. An invalid audit event must not
    # become a valid revocation or permit a new artifact.
    import sqlite3
    db=sqlite3.connect(repeated_revoke/"mock-authority.sqlite3")
    try:
        row=db.execute("SELECT id,detail FROM team_events WHERE action='KEYPOINT_APPROVAL_REVOKED'").fetchone()
        detail=json_object(row[1].encode());detail["decisionSha256"]="0"*64
        db.execute("UPDATE team_events SET detail=? WHERE id=?",(canonical(detail).decode(),row[0]))
        db.commit()
    finally:db.close()
    with pytest.raises(ValueError,match="KEYPOINT_REVOCATION_MISMATCH"):
        publish_approved_revision(repeated_revoke,tmp/"corrupt-artifact",**common,session=session,
            operation_id=operation,receipt_id=receipt["receiptId"])
    assert not (tmp/"corrupt-artifact").exists()
    from test_cv2d_keypoints import definition
    with _selected_pair(approved,session) as (_,_,descriptor,taxonomy):
        changed=definition();changed["slots"][0]["name"]="Changed"
        conflicting=kp_policy(descriptor,taxonomy,schema=changed)
        changed["version"]=2
        replacement=kp_policy(descriptor,taxonomy,schema=changed)
    with pytest.raises(ValueError,match="KEYPOINT_DEFINITION_VERSION_CONFLICT"):
        publish_policy_snapshot(approved,tmp/"invalid-definition",**common,
            administrator="taxonomy-admin-plants",raw=conflicting,expected_sha=digest(p))
    superseded=tmp/"superseded"
    publish_policy_snapshot(approved,superseded,**common,administrator="taxonomy-admin-plants",
                            raw=replacement,expected_sha=digest(p))
    with pytest.raises(ValueError,match="CV2D_POLICY_NOT_CURRENT"):
        publish_approved_revision(superseded,tmp/"stale",**common,session=session,
                                  operation_id=operation,receipt_id=receipt["receiptId"])
    assert not (tmp/"stale").exists()



def test_publication_verifier_handles_empty_scope_inventory(tmp_path):
    import sqlite3
    from backend.studio.authority_recovery import AUTHORITY
    from backend.studio.cv2d_keypoint_publication import _verify_publications

    with sqlite3.connect(tmp_path / AUTHORITY) as db:
        db.execute("CREATE TABLE team_events(id INTEGER PRIMARY KEY, project TEXT, actor TEXT, action TEXT, target TEXT, detail TEXT, created_at TEXT)")
    _verify_publications(tmp_path)
