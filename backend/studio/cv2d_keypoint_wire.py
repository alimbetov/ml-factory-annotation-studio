"""Isolated MOCK Keypoints 3.2 wire. Legacy dispatch and public APIs stay unchanged.

Non-SARA sources, first-generation receipt-backed HFLIP derivatives and
verified geometry intent without an ISTE ancestor are supported. Unknown
lineage is rejected until separately qualified.
"""
from datetime import datetime
from . import cv2d_submission as legacy
from .cv2d_keypoint_policy import PROFILE, _verify_keypoint_evidence_set, verify_keypoint_policy
from .cv2d_keypoint_coco_candidate import project_keypoints_candidate
from .cv2d_task_policy import verify_policy
from .cv2d_policy_authority import verify_pins
from .db import transaction
from .project_taxonomy import TaxonomyAuthority, TAXONOMY_ADMINS, parse_snapshot
from .semantic_binding import instance_rows
from .training_class_mapping import canonical, digest, json_object, require

VERSION="3.2.0"


def policy_receipts(db,project,descriptor,taxonomy,bundle,*,current):
    pins=verify_pins(db,project,descriptor.sha256,bundle,current=current)
    receipts={}
    for sha,raw in sorted(pins.items()):
        value=json_object(raw)
        verifier=verify_keypoint_policy if value.get("taskProfile")==PROFILE else verify_policy
        policy=verifier(raw,sha,descriptor,taxonomy)
        row=db.execute("SELECT * FROM cv2d_policy_versions WHERE project=? AND sha=?",
                       (project,sha)).fetchone()
        require(row is not None and TAXONOMY_ADMINS.get(row["actor"])==project
                and row["profile"]==policy["taskProfile"] and row["domain"]==policy["domain"]
                and isinstance(row["approved_at"],str) and row["approved_at"].endswith("Z"),
                "KEYPOINT_POLICY_AUTHORITY_RECEIPT")
        datetime.fromisoformat(row["approved_at"].replace("Z","+00:00"))
        receipts[sha]={"projectId":project,"policySha256":sha,"taxonomySha256":descriptor.sha256,
            "profile":row["profile"],"domain":row["domain"],"actor":row["actor"],
            "approvedAt":row["approved_at"]}
    return pins,receipts


def _projection(evidence,descriptor,taxonomy,revision,pins,policy_sha,intent):
    from .cv2d_task_policy import _revision
    _,cats,objects,_,_=_revision(descriptor,taxonomy,revision)
    policy=json_object(pins[policy_sha])
    selected={k:c for k,c in cats.items() if c["code"] in policy["landmarkDefinitions"]}
    ids={o["id"]:i+1 for i,o in enumerate(sorted(
        (o for o in objects if o["categoryId"] in selected),key=lambda o:o["id"]))}
    result=project_keypoints_candidate(evidence,digest(evidence),descriptor,taxonomy,revision,pins,
        policy_sha,image_id=1,file_name="images/canonical.png",
        category_ids={k:c["cocoId"] for k,c in selected.items()},annotation_ids=ids,
        geometry_intent=intent)
    return result["coco"]


def _metadata(snapshot,revision,source,task_id,receipts,policy_sha,intent):
    base=legacy._metadata(snapshot,revision,source,task_id)
    base["keypoints"]={"policyReceipts":receipts,"projectionPolicySha256":policy_sha,
        "geometryIntent":None if intent is None else {"sha256":intent[1],"value":json_object(intent[0])}}
    return base


def build_payload(descriptor,taxonomy,revision,provenance,png,evidence,bundle,receipts,policy_sha,
                  intent,task_id,created_at):
    require(revision["saraProvenanceSha256"] is None,"KEYPOINT_WIRE_SARA_UNSUPPORTED")
    require(digest(png)==revision["imageSha256"],"KEYPOINT_WIRE_IMAGE")
    policies=json_object(bundle)
    pins={k:canonical(v) for k,v in policies.items()}
    require(policy_sha in pins and json_object(pins[policy_sha])["taskProfile"]==PROFILE,
            "KEYPOINT_WIRE_POLICY")
    results,_=_verify_keypoint_evidence_set(evidence,digest(evidence),descriptor,taxonomy,revision,pins,
                                           geometry_intent=intent)
    require(all(r["status"]=="CANDIDATE_READY" for r in results.values()),"KEYPOINT_WIRE_BLOCKED")
    snapshot=parse_snapshot(descriptor,taxonomy)
    payload={"annotation.json":canonical(revision),"taxonomy.json":taxonomy,"task-policies.json":bundle,
        "task-evidence.json":evidence,"images/canonical.png":png,
        "metadata.json":canonical(_metadata(snapshot,revision,json_object(provenance),task_id,
                                             receipts,policy_sha,intent)),
        "instances.coco.json":canonical(_projection(evidence,descriptor,taxonomy,revision,pins,policy_sha,intent))}
    payload["manifest.json"]=canonical(legacy._manifest(revision,created_at,payload,VERSION))
    payload["checksums.sha256"]=legacy.checksums(payload)
    return legacy._pack(payload)


def _validate(raw,session,authority):
    payload=legacy._read(raw)
    manifest_raw=payload.pop("manifest.json")
    manifest=legacy._json(manifest_raw)
    revision=legacy._json(payload["annotation.json"])
    meta=legacy._json(payload["metadata.json"])
    require(manifest.get("schemaVersion")==VERSION and revision.get("saraProvenanceSha256") is None,
            "KEYPOINT_WIRE_VERSION_OR_SARA")
    require(isinstance(manifest.get("createdAt"),str) and manifest["createdAt"].endswith("Z")
            and manifest_raw==canonical(legacy._manifest(revision,manifest["createdAt"],payload,VERSION)),
            "KEYPOINT_WIRE_MANIFEST")
    datetime.fromisoformat(manifest["createdAt"].replace("Z","+00:00"))
    require((revision["projectId"],revision["userId"])==(session.project_id,session.user_id),
            "KEYPOINT_WIRE_SCOPE")
    from .mock_catalog import authorize
    authorize(session)
    with transaction(authority.db) as db:
        if not session.replay:authority.check_member(session,db)
        descriptor,taxonomy=TaxonomyAuthority._verified(db,session.project_id,digest(payload["taxonomy.json"]))
        require(taxonomy==payload["taxonomy.json"] and descriptor.sha256==revision["taxonomySha256"],
                "KEYPOINT_WIRE_TAXONOMY")
        pins,receipts=policy_receipts(db,session.project_id,descriptor,taxonomy,
                                     payload["task-policies.json"],current=False)
    key=meta.get("keypoints")
    require(type(key) is dict and set(key)=={"policyReceipts","projectionPolicySha256","geometryIntent"}
            and canonical(key["policyReceipts"])==canonical(receipts),"KEYPOINT_WIRE_POLICY_RECEIPTS")
    intent=None
    if key["geometryIntent"] is not None:
        item=key["geometryIntent"]
        require(type(item) is dict and set(item)=={"sha256","value"},"KEYPOINT_WIRE_INTENT")
        intent=(canonical(item["value"]),item["sha256"])
    evidence=payload["task-evidence.json"]
    results,_=_verify_keypoint_evidence_set(evidence,digest(evidence),descriptor,taxonomy,revision,pins,
                                           geometry_intent=intent)
    require(all(r["status"]=="CANDIDATE_READY" for r in results.values()),"KEYPOINT_WIRE_BLOCKED")
    source=meta.get("source")
    require(type(source) is dict and digest(canonical(source))==revision["provenanceSha256"],
            "KEYPOINT_WIRE_SOURCE")
    png=payload["images/canonical.png"]
    if source.get("schemaVersion")=="CV2D_LOCAL_ROOT_PROVENANCE_1":
        from .source_local import is_local,raw_bytes
        from .images import import_image
        from .source_groups import group_for
        require(is_local(source["sourceId"]) and source["sourceVersion"]==1,"KEYPOINT_WIRE_SOURCE")
        remote=authority._source(session,source["sourceId"],1)
        decoded=import_image(raw_bytes(authority,session,remote))
        expected={"schemaVersion":"CV2D_LOCAL_ROOT_PROVENANCE_1","projectId":session.project_id,
            "userId":session.user_id,"imageId":revision["imageId"],"sourceId":remote.id,
            "sourceVersion":1,"sourceOrigin":"LOCAL_IMAGE","sourceSha256":remote.sha256,
            "imageSha256":decoded["canonicalSha256"],"groupId":group_for(authority,session,remote)}
        require(canonical(source)==canonical(expected) and png==decoded["canonical"]
                and (revision["width"],revision["height"])==(decoded["width"],decoded["height"]),
                "KEYPOINT_WIRE_SOURCE")
    elif source.get("schemaVersion")=="CV2D_KEYPOINT_HFLIP_PROVENANCE_1":
        from .cv2d_keypoint_augmentation import replay, require_same_policy_facts
        require(intent is None,"KEYPOINT_HFLIP_INTENT_UNSUPPORTED")
        remote, initial, _=replay(authority,session,source,revision,png)
        require_same_policy_facts(initial,evidence)
        if revision["annotationRevision"]==1:
            require(evidence==initial,"KEYPOINT_HFLIP_INITIAL_EVIDENCE")
        expected=source
    else:
        from .cv2d_source_provenance import replay_extended
        remote,expected=replay_extended(authority,session,source,{"imageId":revision["imageId"],
            "sha256":revision["imageSha256"],"width":revision["width"],"height":revision["height"]},png)
    require(revision["sourceSha256"]==remote.sha256 and revision["groupId"]==expected["groupId"]
            and digest(png)==revision["imageSha256"],"KEYPOINT_WIRE_SOURCE")
    snapshot=parse_snapshot(descriptor,taxonomy)
    require(payload["metadata.json"]==canonical(_metadata(snapshot,revision,expected,remote.task_id,
        receipts,key["projectionPolicySha256"],intent)),"KEYPOINT_WIRE_METADATA")
    require(key["projectionPolicySha256"] in pins,"KEYPOINT_WIRE_POLICY")
    coco=_projection(evidence,descriptor,taxonomy,revision,pins,key["projectionPolicySha256"],intent)
    require(payload["instances.coco.json"]==canonical(coco),"KEYPOINT_WIRE_COCO")
    return {"cv2d":True,"keypoints":True,"manifestDigest":digest(manifest_raw),"archiveSha256":digest(raw),
        "assetId":revision["imageId"],"revision":revision["annotationRevision"],"taskId":remote.task_id,
        "taxonomySha256":descriptor.sha256,"policyBundle":payload["task-policies.json"],
        "evidenceSha256":digest(evidence),"sara":None}


def validate(raw,session,authority):
    """Reject malformed fields at the wire boundary."""
    import zipfile
    try:
        return _validate(raw,session,authority)
    except (KeyError,TypeError,IndexError,OverflowError,zipfile.BadZipFile) as exc:
        raise ValueError("KEYPOINT_WIRE_FIELDS") from exc


def _dispatch(raw,session,authority):
    """Explicit opt-in dispatcher. Unknown versions never reach legacy fallback."""
    import io,zipfile
    from .mock_submission import MAX_PACKAGE
    require(type(raw) is bytes and 0<len(raw)<=MAX_PACKAGE,"KEYPOINT_WIRE_SIZE")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        entries=[i for i in z.infolist() if i.filename=="manifest.json"]
        require(len(entries)==1 and entries[0].file_size<=legacy.MAX_SET_BYTES
                and entries[0].compress_type==zipfile.ZIP_STORED,"KEYPOINT_WIRE_MANIFEST")
        version=json_object(z.read(entries[0])).get("schemaVersion")
    if version==VERSION:return validate(raw,session,authority)
    require(version in ("2.0.0","3.0.0","3.1.0"),"KEYPOINT_WIRE_UNKNOWN_VERSION")
    return legacy.validate_any(raw,session,authority)


def dispatch(raw,session,authority):
    import zipfile
    try:
        return _dispatch(raw,session,authority)
    except (KeyError,TypeError,IndexError,OverflowError,zipfile.BadZipFile) as exc:
        raise ValueError("KEYPOINT_WIRE_FIELDS") from exc
