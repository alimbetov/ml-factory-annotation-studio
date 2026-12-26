"""Isolated MOCK Keypoints 3.2 wire. Legacy dispatch and public APIs stay unchanged.

Non-SARA sources, first-generation receipt-backed HFLIP derivatives and
verified geometry intent and ISTE point/observation and joint contour lineage are supported.
Other lineage is rejected until separately qualified.
"""
from datetime import datetime
from . import cv2d_submission as legacy
from .cv2d_keypoint_policy import PROFILE, _verify_keypoint_evidence_set, verify_keypoint_policy
from .cv2d_keypoint_coco_candidate import project_keypoints_candidate
from .cv2d_task_policy import verify_policy
from .cv2d_revision_draft import ISTE_CHAIN_MAX_BYTES
from .cv2d_policy_authority import verify_pins
from .db import transaction
from .project_taxonomy import TaxonomyAuthority, TAXONOMY_ADMINS, parse_snapshot
from .semantic_binding import instance_rows
from .training_class_mapping import canonical, digest, json_object, require

VERSION="3.2.0"
ISTE_LINEAGE_VERSION="CV2D_KEYPOINT_ISTE_LINEAGE_1"
ISTE_JOINT_LINEAGE_VERSION="CV2D_KEYPOINT_ISTE_LINEAGE_2"
# Keep the aggregate proof bounded by the existing maximum single ISTE chain.
ISTE_LINEAGE_MAX_BYTES=ISTE_CHAIN_MAX_BYTES
ISTE_LINEAGE_MAX_REVISIONS=128


def _collect_iste_lineage(db,revision,provenance,ancestor,pins):
    """Copy exact original historical evidence, not a new operation claim."""
    from .cv2d_revision_draft import _saved_fields,_intent_payload_row,_task_evidence_row
    if ancestor is None:return None
    aid=revision["imageId"];last=ancestor["revision"]
    legacy_pins={k:v for k,v in pins.items() if json_object(v)["taskProfile"]!=PROFILE}
    # Read descriptors first, then bounded rows, in the caller's transaction.
    rows=db.execute("""SELECT revision,length(payload) FROM iste_revision_evidence
        WHERE asset_id=? AND revision<=? ORDER BY revision LIMIT ?""",
        (aid,last,ISTE_LINEAGE_MAX_REVISIONS+1)).fetchall()
    require(0<len(rows)<=ISTE_LINEAGE_MAX_REVISIONS and rows[-1][0]==last
            and all(0<r[1]<=ISTE_LINEAGE_MAX_BYTES for r in rows)
            and sum(r[1] for r in rows)<=ISTE_LINEAGE_MAX_BYTES,"KEYPOINT_WIRE_ISTE_SIZE")
    first=rows[0][0]-1
    joint=ancestor.get("schemaVersion")=="CV2D_KEYPOINT_ISTE_JOINT_1"
    require(first>0 and last-first<=ISTE_LINEAGE_MAX_REVISIONS
            and (joint or all(r[0]==first+i for i,r in enumerate(rows,1))),
            "KEYPOINT_WIRE_ISTE_HISTORY")
    chain_numbers={r[0] for r in rows}
    states=[];operations=[];size=sum(r[1] for r in rows)
    for number in range(first,last+1):
        stored=db.execute("SELECT * FROM annotation_revisions WHERE asset_id=? AND revision=?",
                          (aid,number)).fetchone()
        require(stored is not None and stored["status"]=="DRAFT","KEYPOINT_WIRE_ISTE_HISTORY")
        pinned,objects,labels,attrs,disposition=_saved_fields(db,aid,stored)
        require(pinned["sha"]==revision["taxonomySha256"],"KEYPOINT_WIRE_ISTE_CONTEXT")
        historical=dict(revision,annotationRevision=number,objects=objects,
                        materialCategoryIds=labels,attributes=attrs,imageDisposition=disposition)
        task=_task_evidence_row(db,aid,number,provenance)
        intent=_intent_payload_row(db,aid,number)
        require(task["policies"]==canonical({k:json_object(v) for k,v in legacy_pins.items()})
                or (joint and task["policies"]==canonical({k:json_object(v) for k,v in pins.items()})),
                "KEYPOINT_WIRE_ISTE_POLICY")
        task_value=legacy._json(task["evidence"]);intent_value=legacy._json(intent["payload"])
        require(digest(intent["payload"])==intent["payload_sha"],"KEYPOINT_WIRE_ISTE_HISTORY")
        state={"revision":historical,"task":{"sha256":task["evidence_sha"],"value":task_value},
               "intent":{"sha256":intent["payload_sha"],"value":intent_value}}
        size+=len(canonical(state))
        require(size<=ISTE_LINEAGE_MAX_BYTES,"KEYPOINT_WIRE_ISTE_SIZE")
        states.append(state)
        if number>first:
            if number not in chain_numbers:
                operations.append(None)
                continue
            chain=db.execute("SELECT payload,payload_sha FROM iste_revision_evidence WHERE asset_id=? AND revision=?",
                             (aid,number)).fetchone()
            require(digest(chain["payload"])==chain["payload_sha"],"KEYPOINT_WIRE_ISTE_HISTORY")
            operations.append({"sha256":chain["payload_sha"],"value":legacy._json(chain["payload"])})
    lineage={"schemaVersion":ISTE_JOINT_LINEAGE_VERSION if joint else ISTE_LINEAGE_VERSION,
             "states":states,"operations":operations}
    require(len(canonical(lineage))<=ISTE_LINEAGE_MAX_BYTES,"KEYPOINT_WIRE_ISTE_SIZE")
    return lineage


def _verify_iste_lineage(lineage,descriptor,taxonomy,revision,pins,intent,evidence):
    """Replay the original chains independently of the sender's workspace."""
    from .cv2d_revision_draft import iste_empty_observations,verify_iste_operation_chain,joint_iste_anchor,ISTE_CHAIN_VERSION,ISTE_JOINT_CHAIN_VERSION
    from .cv2d_task_policy import verify_evidence_set,verify_geometry_intent
    from .typed_attributes import check_observation_transition
    from .segmentation import ImageIdentity
    point_evidence=json_object(evidence)
    ancestor=point_evidence.get("isteAncestor")
    if lineage is None:
        require(ancestor is None,"KEYPOINT_WIRE_ISTE_REQUIRED")
        return None
    require(ancestor is not None and intent is not None and type(lineage) is dict
            and set(lineage)=={"schemaVersion","states","operations"}
            and lineage["schemaVersion"] in (ISTE_LINEAGE_VERSION,ISTE_JOINT_LINEAGE_VERSION)
            and len(canonical(lineage))<=ISTE_LINEAGE_MAX_BYTES,"KEYPOINT_WIRE_ISTE_LINEAGE")
    joint=lineage["schemaVersion"]==ISTE_JOINT_LINEAGE_VERSION
    require(joint==(ancestor.get("schemaVersion")=="CV2D_KEYPOINT_ISTE_JOINT_1"),"KEYPOINT_WIRE_ISTE_LINEAGE")
    states,operations=lineage["states"],lineage["operations"]
    require(type(states) is list and type(operations) is list
            and 1<=len(operations)<=ISTE_LINEAGE_MAX_REVISIONS
            and len(states)==len(operations)+1,"KEYPOINT_WIRE_ISTE_HISTORY")
    legacy_pins={k:v for k,v in pins.items() if json_object(v)["taskProfile"]!=PROFILE}
    require(len(legacy_pins)==1,"KEYPOINT_WIRE_ISTE_POLICY")
    policy_sha,policy_raw=next(iter(legacy_pins.items()))
    policy=verify_policy(policy_raw,policy_sha,descriptor,taxonomy)
    require(policy["taskProfile"]=="SEMANTIC_SEGMENTATION"
            and policy["semanticPolicy"]=="UNION_REJECT_IGNORE_V1","KEYPOINT_WIRE_ISTE_POLICY")
    snapshot=parse_snapshot(descriptor,taxonomy)
    codes={row["category_code"] for row in policy["classes"]}
    categories={r["categoryId"]:r["name"] for r in snapshot["categories"] if r["code"] in codes}
    require(type(ancestor) is dict and type(ancestor.get("revision")) is int,
            "KEYPOINT_WIRE_ISTE_ANCHOR")
    first=ancestor["revision"]-len(operations)
    require(first>0 and (ancestor["revision"]<=revision["annotationRevision"] if joint else
                         ancestor["revision"]<revision["annotationRevision"]),
            "KEYPOINT_WIRE_ISTE_HISTORY")
    mutable={"annotationRevision","objects","attributes","materialCategoryIds","imageDisposition"}
    previous=None;expected=None
    for index,state in enumerate(states):
        require(type(state) is dict and set(state)=={"revision","task","intent"},"KEYPOINT_WIRE_ISTE_HISTORY")
        historical=state["revision"]
        require(historical["annotationRevision"]==first+index and
                canonical({k:v for k,v in historical.items() if k not in mutable})==
                canonical({k:v for k,v in revision.items() if k not in mutable}),
                "KEYPOINT_WIRE_ISTE_CONTEXT")
        for item in (state["task"],state["intent"]):
            require(type(item) is dict and set(item)=={"sha256","value"},"KEYPOINT_WIRE_ISTE_HISTORY")
        task=state["task"]["value"]
        mixed=set(task["entries"])==set(pins)
        require(not mixed or joint,"KEYPOINT_WIRE_ISTE_POLICY")
        intent_pair=(canonical(state["intent"]["value"]),state["intent"]["sha256"])
        proof=verify_geometry_intent(*intent_pair,descriptor,taxonomy,historical,legacy_pins)
        claims={k:{"intent":v["intent"],"sourceTool":v["sourceTool"]} for k,v in proof["objects"].items()}
        if not mixed:
            require(iste_empty_observations(snapshot,historical["attributes"]),"KEYPOINT_WIRE_ISTE_CONTEXT")
            verify_evidence_set(canonical(task),state["task"]["sha256"],descriptor,taxonomy,historical,legacy_pins)
        if previous is not None:
            before,prior,prior_task,prior_sha,prior_mixed=previous
            chain=operations[index-1]
            require(not prior_mixed or mixed,"KEYPOINT_WIRE_ISTE_POLICY")
            if chain is None:
                require(joint and mixed and expected is not None
                        and before["objects"]==historical["objects"] and prior==claims,
                        "KEYPOINT_WIRE_ISTE_HISTORY")
            else:
                require(type(chain) is dict and set(chain)=={"sha256","value"},"KEYPOINT_WIRE_ISTE_HISTORY")
                require(chain["value"].get("schemaVersion")== (ISTE_JOINT_CHAIN_VERSION if mixed else ISTE_CHAIN_VERSION),
                        "KEYPOINT_WIRE_ISTE_HISTORY")
                protected=chain["value"].get("protectedIds")
                require(type(protected) is list and all(type(x) is str for x in protected),"KEYPOINT_WIRE_ISTE_PROTECTION")
                identity=ImageIdentity(revision["imageId"],revision["imageSha256"],first+index-1,
                                       revision["width"],revision["height"])
                verify_iste_operation_chain(canonical(chain["value"]),chain["sha256"],identity,descriptor.sha256,
                    policy_sha,categories,before["objects"],prior,set(protected),historical["objects"],claims)
                if mixed:
                    from .cv2d_keypoint_storage import _region_delta
                    require(prior_mixed,"KEYPOINT_WIRE_ISTE_HISTORY")
                    ids={r["instanceId"] for r in prior_task["landmarkContent"]["instances"]}
                    require(bool(_region_delta(before["objects"],historical["objects"],ids,identity.width,identity.height))
                        and all(e["kind"]=="MANUAL" and e["evidence"]["tool"] in ("POLYGON_EDIT","REGION_CORRECTION")
                            and e["evidence"]["candidate"]["id"] in ids for e in chain["value"]["operations"]),
                            "KEYPOINT_WIRE_ISTE_MANUAL")
                    expected=joint_iste_anchor(first+index,chain["sha256"],prior_sha,intent_pair[1])
                else:
                    expected={"revision":first+index,"isteEvidenceSha256":chain["sha256"],
                              "taskEvidenceSha256":state["task"]["sha256"],"geometryIntentSha256":intent_pair[1]}
            if mixed:
                require(before["materialCategoryIds"]==historical["materialCategoryIds"]
                        and before["imageDisposition"]==historical["imageDisposition"],"KEYPOINT_WIRE_ISTE_CONTEXT")
                require(all(canonical(prior_task["entries"][k]["evidence"]["facts"])==
                            canonical(task["entries"][k]["evidence"]["facts"]) for k in prior_task["entries"]),
                        "KEYPOINT_WIRE_ISTE_FACTS")
                ids={r["instanceId"] for r in task["landmarkContent"]["instances"]}
                require(not prior_mixed or ids=={r["instanceId"] for r in prior_task["landmarkContent"]["instances"]},
                        "KEYPOINT_WIRE_ISTE_IDENTITY")
                check_observation_transition(snapshot,historical["materialCategoryIds"],historical["objects"],
                    before["attributes"],historical["attributes"],ids)
        if mixed:
            require(expected is not None,"KEYPOINT_WIRE_ISTE_ANCHOR")
            _verify_keypoint_evidence_set(canonical(task),state["task"]["sha256"],descriptor,taxonomy,
                historical,pins,geometry_intent=intent_pair,iste_ancestor=expected)
        previous=(historical,claims,task,state["task"]["sha256"],mixed)
    last=states[-1]
    require(expected is not None and operations[-1] is not None,"KEYPOINT_WIRE_ISTE_HISTORY")
    require(canonical(expected)==canonical(ancestor),"KEYPOINT_WIRE_ISTE_ANCHOR")
    if historical["annotationRevision"]==revision["annotationRevision"]:
        require(canonical(last["task"]["value"])==evidence and last["task"]["sha256"]==digest(evidence)
                and (canonical(last["intent"]["value"]),last["intent"]["sha256"])==intent,
                "KEYPOINT_WIRE_ISTE_CURRENT_REVISION")
    require(canonical([historical[k] for k in ("objects","materialCategoryIds","imageDisposition")])==
            canonical([revision[k] for k in ("objects","materialCategoryIds","imageDisposition")])
            and proof["objects"]==json_object(intent[0])["objects"],"KEYPOINT_WIRE_ISTE_SUFFIX")
    require(canonical(last["task"]["value"]["entries"][policy_sha]["evidence"]["facts"])==
            canonical(point_evidence["entries"][policy_sha]["evidence"]["facts"]),"KEYPOINT_WIRE_ISTE_FACTS")
    check_observation_transition(snapshot,revision["materialCategoryIds"],revision["objects"],
        historical["attributes"],revision["attributes"],
        {row["instanceId"] for row in point_evidence["landmarkContent"]["instances"]})
    return expected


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


def _projection(evidence,descriptor,taxonomy,revision,pins,policy_sha,intent,ancestor=None):
    from .cv2d_task_policy import _revision
    _,cats,objects,_,_=_revision(descriptor,taxonomy,revision)
    policy=json_object(pins[policy_sha])
    selected={k:c for k,c in cats.items() if c["code"] in policy["landmarkDefinitions"]}
    ids={o["id"]:i+1 for i,o in enumerate(sorted(
        (o for o in objects if o["categoryId"] in selected),key=lambda o:o["id"]))}
    result=project_keypoints_candidate(evidence,digest(evidence),descriptor,taxonomy,revision,pins,
        policy_sha,image_id=1,file_name="images/canonical.png",
        category_ids={k:c["cocoId"] for k,c in selected.items()},annotation_ids=ids,
        geometry_intent=intent,iste_ancestor=ancestor)
    return result["coco"]


def _metadata(snapshot,revision,source,task_id,receipts,policy_sha,intent,lineage=None):
    base=legacy._metadata(snapshot,revision,source,task_id)
    base["keypoints"]={"policyReceipts":receipts,"projectionPolicySha256":policy_sha,
        "geometryIntent":None if intent is None else {"sha256":intent[1],"value":json_object(intent[0])}}
    if lineage is not None:base["keypoints"]["isteLineage"]=lineage
    return base


def build_payload(descriptor,taxonomy,revision,provenance,png,evidence,bundle,receipts,policy_sha,
                  intent,task_id,created_at,*,lineage=None):
    require(revision["saraProvenanceSha256"] is None,"KEYPOINT_WIRE_SARA_UNSUPPORTED")
    require(digest(png)==revision["imageSha256"],"KEYPOINT_WIRE_IMAGE")
    policies=json_object(bundle)
    pins={k:canonical(v) for k,v in policies.items()}
    require(policy_sha in pins and json_object(pins[policy_sha])["taskProfile"]==PROFILE,
            "KEYPOINT_WIRE_POLICY")
    ancestor=_verify_iste_lineage(lineage,descriptor,taxonomy,revision,pins,intent,evidence)
    results,_=_verify_keypoint_evidence_set(evidence,digest(evidence),descriptor,taxonomy,revision,pins,
                                           geometry_intent=intent,iste_ancestor=ancestor)
    require(all(r["status"]=="CANDIDATE_READY" for r in results.values()),"KEYPOINT_WIRE_BLOCKED")
    snapshot=parse_snapshot(descriptor,taxonomy)
    payload={"annotation.json":canonical(revision),"taxonomy.json":taxonomy,"task-policies.json":bundle,
        "task-evidence.json":evidence,"images/canonical.png":png,
        "metadata.json":canonical(_metadata(snapshot,revision,json_object(provenance),task_id,
                                             receipts,policy_sha,intent,lineage)),
        "instances.coco.json":canonical(_projection(evidence,descriptor,taxonomy,revision,pins,policy_sha,intent,ancestor))}
    require(len(payload["metadata.json"])<=ISTE_LINEAGE_MAX_BYTES+legacy.MAX_SET_BYTES,
            "KEYPOINT_WIRE_METADATA_SIZE")
    payload["manifest.json"]=canonical(legacy._manifest(revision,created_at,payload,VERSION))
    payload["checksums.sha256"]=legacy.checksums(payload)
    return legacy._pack(payload)


def _validate(raw,session,authority):
    payload=legacy._read(raw)
    manifest_raw=payload.pop("manifest.json")
    manifest=legacy._json(manifest_raw)
    revision=legacy._json(payload["annotation.json"])
    require(len(payload["metadata.json"])<=ISTE_LINEAGE_MAX_BYTES+legacy.MAX_SET_BYTES,
            "KEYPOINT_WIRE_METADATA_SIZE")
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
    require(type(key) is dict and set(key) in ({"policyReceipts","projectionPolicySha256","geometryIntent"},
                {"policyReceipts","projectionPolicySha256","geometryIntent","isteLineage"})
            and canonical(key["policyReceipts"])==canonical(receipts),"KEYPOINT_WIRE_POLICY_RECEIPTS")
    intent=None
    if key["geometryIntent"] is not None:
        item=key["geometryIntent"]
        require(type(item) is dict and set(item)=={"sha256","value"},"KEYPOINT_WIRE_INTENT")
        intent=(canonical(item["value"]),item["sha256"])
    evidence=payload["task-evidence.json"]
    lineage=key.get("isteLineage")
    ancestor=_verify_iste_lineage(lineage,descriptor,taxonomy,revision,pins,intent,evidence)
    results,_=_verify_keypoint_evidence_set(evidence,digest(evidence),descriptor,taxonomy,revision,pins,
                                           geometry_intent=intent,iste_ancestor=ancestor)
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
    elif source.get("schemaVersion") in ("CV2D_KEYPOINT_HFLIP_PROVENANCE_1","CV2D_KEYPOINT_TRANSFORM_PROVENANCE_1"):
        require(ancestor is None,"KEYPOINT_WIRE_ISTE_DERIVATIVE")
        from .cv2d_keypoint_augmentation import replay, require_same_policy_facts
        remote, initial, _=replay(authority,session,source,revision,png,intent=intent)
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
        receipts,key["projectionPolicySha256"],intent,lineage)),"KEYPOINT_WIRE_METADATA")
    require(key["projectionPolicySha256"] in pins,"KEYPOINT_WIRE_POLICY")
    coco=_projection(evidence,descriptor,taxonomy,revision,pins,key["projectionPolicySha256"],intent,ancestor)
    require(payload["instances.coco.json"]==canonical(coco),"KEYPOINT_WIRE_COCO")
    return {"cv2d":True,"keypoints":True,"manifestDigest":digest(manifest_raw),"archiveSha256":digest(raw),
        "assetId":revision["imageId"],"revision":revision["annotationRevision"],"taskId":remote.task_id,
        "taxonomySha256":descriptor.sha256,"policyBundle":payload["task-policies.json"],
        "evidenceSha256":digest(evidence),"sara":None,
        **({"isteAncestor":ancestor} if ancestor is not None else {})}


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
