"""Version-dispatched G1 policy and revision evidence values.

No persistence, publication, review, export or training admission. Legacy
policy/evidence dispatch deliberately rejects these versions until the storage
fence and all relevant consumers are qualified.
"""
from __future__ import annotations

from .cv2d_task_policy import (
    _policy_document, _revision, _evidence_for_revision, verify_policy,
    REVISION_SERIALIZATION, MAX_BYTES, MAX_POLICIES, MAX_SET_BYTES, verify_geometry_intent,
)
from .cv2d_keypoints import InstanceBinding, normalize_definition, normalize_content
from .training_class_mapping import SHA, canonical, digest, json_object, require

PROFILE = "KEYPOINT_DETECTION"
POLICY_VERSION = "CV2D_KEYPOINT_POLICY_CANDIDATE_1"
TRANSFORM_POLICY_VERSION = "CV2D_KEYPOINT_POLICY_CANDIDATE_2"
TRANSFORM_OPERATIONS = frozenset(("VFLIP","ROTATE_90_CW","ROTATE_180","ROTATE_270_CW","CROP"))
POLICY_VERSIONS = (POLICY_VERSION,TRANSFORM_POLICY_VERSION)
EVIDENCE_SET_VERSION = "CV2D_KEYPOINT_EVIDENCE_SET_CANDIDATE_1"
COMBINED_SERIALIZATION = "CV2D_REVISION_WITH_LANDMARKS_1"
INTENT_EVIDENCE_VERSION = "CV2D_KEYPOINT_EVIDENCE_SET_CANDIDATE_2"
INTENT_COMBINED_SERIALIZATION = "CV2D_REVISION_WITH_LANDMARKS_AND_INTENT_1"
MASK_EVIDENCE_VERSION = "CV2D_KEYPOINT_EVIDENCE_SET_CANDIDATE_3"
MASK_COMBINED_SERIALIZATION = "CV2D_REVISION_WITH_LANDMARKS_AND_MASK_INTENT_1"
SEGMENTATION_PROFILES = frozenset(("INSTANCE_SEGMENTATION","SEMANTIC_SEGMENTATION"))
INTENT_CARRY_PROFILES = SEGMENTATION_PROFILES | {"CLASSIFICATION","OBJECT_DETECTION"}
SUPERVISION_BLOCKS = {
    "KEYPOINT_OUTSIDE_SUPPORT", "KEYPOINT_UNKNOWN_VISIBILITY",
    "KEYPOINT_REQUIRED_UNLABELED", "KEYPOINT_INSUFFICIENT_SUPERVISION",
}


def _read(raw, sha, maximum):
    require(type(raw) is bytes and 0<len(raw)<=maximum
            and isinstance(sha,str) and SHA.fullmatch(sha) and digest(raw)==sha,
            "KEYPOINT_BYTES_DIGEST")
    try:
        value=json_object(raw)
    except (ValueError,RecursionError) as exc:
        raise ValueError("KEYPOINT_INVALID_JSON") from exc
    # Rebuilt canonical bytes are compared by each version-specific verifier.
    return value


def build_keypoint_policy(descriptor,taxonomy_raw,*,domain,selection_mode="ALL",
                          category_code=None,guideline_version,guideline_text,definitions,transform_operations=None):
    """Compile one definition per selected assignable INSTANCE/BOTH category."""
    policy=_policy_document(descriptor,taxonomy_raw,PROFILE,domain=domain,
        selection_mode=selection_mode,category_code=category_code,classification_mode=None,
        guideline_version=guideline_version,guideline_text=guideline_text,
        classification_projection="STRICT")
    selected={row["category_code"] for row in policy["classes"]}
    require(type(definitions) is dict and set(definitions)==selected,
            "KEYPOINT_POLICY_DEFINITION_SCOPE")
    normalized={}
    size=0
    for code in sorted(selected):
        value=normalize_definition(definitions[code])
        require(value["categoryCode"]==code,"KEYPOINT_POLICY_DEFINITION_CATEGORY")
        size+=len(canonical(value))
        require(size<=MAX_BYTES,"KEYPOINT_POLICY_SIZE")
        normalized[code]=value
    policy.update(schemaVersion=POLICY_VERSION,landmarkDefinitions=normalized)
    if transform_operations is not None:
        require(type(transform_operations) is list and bool(transform_operations)
                and all(type(op) is str and op in TRANSFORM_OPERATIONS for op in transform_operations)
                and len(set(transform_operations))==len(transform_operations),"KEYPOINT_TRANSFORM_POLICY")
        policy.update(schemaVersion=TRANSFORM_POLICY_VERSION,
                      transformPolicy={"operations":sorted(transform_operations),"slotMapping":"IDENTITY",
                                       "cropOutside":"OPTIONAL_NOT_LABELED_REQUIRED_REJECT",
                                       "cropRegion":"RETAIN_ALL_SCOPED_INSTANCES"})
    raw=canonical(policy)
    require(len(raw)<=MAX_BYTES,"KEYPOINT_POLICY_SIZE")
    return raw


def verify_keypoint_policy(raw,sha,descriptor,taxonomy_raw):
    value=_read(raw,sha,MAX_BYTES)
    require(value.get("schemaVersion") in POLICY_VERSIONS and value.get("taskProfile")==PROFILE,
            "KEYPOINT_POLICY_VERSION")
    try:
        expected=build_keypoint_policy(descriptor,taxonomy_raw,domain=value["domain"],
            selection_mode=value["selectionMode"],category_code=value["scopeCategoryCode"],
            guideline_version=value["guidelineVersion"],guideline_text=value["guidelineText"],
            definitions=value["landmarkDefinitions"],transform_operations=(value["transformPolicy"]["operations"]
                if value["schemaVersion"]==TRANSFORM_POLICY_VERSION else None))
    except KeyError as exc:
        raise ValueError("KEYPOINT_POLICY_FIELDS") from exc
    require(raw==expected,"KEYPOINT_POLICY_SEMANTIC_MISMATCH")
    return value


def _rectangle(obj):
    """An explicit support role needs an actual axis-aligned rectangle.

    Existing normalized geometry has already been verified by _revision.
    An RLE or diagonal/extra polygon vertices are not rectangle evidence.
    """
    points=obj.get("points")
    require("maskRle" not in obj and type(points) is list and len(points)==4,
            "KEYPOINT_SUPPORT_RECTANGLE")
    x0,x1=min(p[0] for p in points),max(p[0] for p in points)
    y0,y1=min(p[1] for p in points),max(p[1] for p in points)
    require(x0<x1 and y0<y1 and {tuple(p) for p in points}==
            {(x0,y0),(x1,y0),(x1,y1),(x0,y1)},"KEYPOINT_SUPPORT_RECTANGLE")
    require(all((p[0]==q[0]) != (p[1]==q[1])
                for p,q in zip(points,points[1:]+points[:1])),
            "KEYPOINT_SUPPORT_RECTANGLE")
    return (x0,y0,x1-x0,y1-y0)


def allowed_transform_operations(policies):
    """Intersection of exact candidate policy capabilities; approval checked
    independently by the reviewed-receipt caller."""
    allowed=set(TRANSFORM_OPERATIONS)
    found=False
    for policy in policies.values():
        if policy.get("taskProfile")!=PROFILE:continue
        found=True
        allowed.intersection_update(policy.get("transformPolicy",{}).get("operations",[]))
    return allowed if found else set()


def _parse_claims(descriptor,taxonomy_raw,claims,*,with_intent=False):
    require(type(claims) is list and 1<=len(claims)<=MAX_POLICIES,"KEYPOINT_POLICY_COUNT")
    policies={}
    size=0
    for claim in claims:
        require(type(claim) in (tuple,list) and len(claim)==3,"KEYPOINT_POLICY_CLAIM")
        raw,sha,facts=claim
        value=_read(raw,sha,MAX_BYTES)
        require(sha not in policies,"KEYPOINT_DUPLICATE_POLICY")
        # Only the explicit new version uses the new verifier. Legacy policy
        # verification remains unchanged and rejects R9 through old paths.
        if value.get("schemaVersion") in POLICY_VERSIONS:
            policy=verify_keypoint_policy(raw,sha,descriptor,taxonomy_raw)
        else:
            policy=verify_policy(raw,sha,descriptor,taxonomy_raw)
            # Geometry profiles require an independently supplied intent
            # proof; role-specific compatibility is checked below.
            require(policy["taskProfile"]=="CLASSIFICATION"
                    or (with_intent and policy["taskProfile"] in INTENT_CARRY_PROFILES),
                    "KEYPOINT_LEGACY_PROFILE_BLOCKED")
        require(type(facts) is dict,"KEYPOINT_POLICY_FACTS")
        size+=len(raw)+len(canonical(facts))
        require(size<=MAX_SET_BYTES,"KEYPOINT_POLICY_BUNDLE_SIZE")
        policies[sha]=(policy,facts)
    require(any(p["taskProfile"]==PROFILE for p,_ in policies.values()),"KEYPOINT_POLICY_REQUIRED")
    require(len(canonical({sha:p for sha,(p,_) in policies.items()}))<=MAX_SET_BYTES,
            "KEYPOINT_POLICY_BUNDLE_SIZE")
    return policies


def _mask_bbox(obj,width,height):
    """COCO canonical mask authority with independent dense numeric check.

    Decode one mask at a time; never synthesize pixels from landmarks or
    replace the existing canonical polygon/RLE representation.
    """
    import numpy as np
    from pycocotools import mask as coco_mask
    from .geometry import coco_stats
    stats=coco_stats(obj,width,height,decode_mask=False)
    pixels=coco_mask.decode(stats["rle"])
    require(pixels.shape==(height,width),"KEYPOINT_MASK_SHAPE")
    area=int(np.count_nonzero(pixels))
    require(area>0 and area==stats["area"],"KEYPOINT_MASK_AREA")
    ys=np.flatnonzero(np.any(pixels,axis=1))
    xs=np.flatnonzero(np.any(pixels,axis=0))
    bbox=(float(xs[0]),float(ys[0]),float(xs[-1]-xs[0]+1),float(ys[-1]-ys[0]+1))
    require(tuple(stats["bbox"])==bbox,"KEYPOINT_MASK_BBOX")
    return bbox


def _region_mode(proof,legacy):
    """Conservative homogeneous carry: real contours need a mask policy."""
    profiles={json_object(raw)["taskProfile"] for raw in legacy.values()}
    mask_policy=bool(profiles & SEGMENTATION_PROFILES)
    kinds={row["intent"] for row in proof["objects"].values()}
    require(kinds <= ({"REGION_CONTOUR"} if mask_policy else {"AXIS_ALIGNED_BOUND"}),
            "KEYPOINT_INTENT_ASSET_CARRY_PENDING")
    return "TRUE_SEGMENTATION" if mask_policy else "BBOX_SUPPORT_ONLY"


def _bind_content(policies,prepared,content,revision,role,bboxes):
    _,categories,objects,base_sha,_=prepared
    require(type(content) is dict and type(content.get("instances")) is list and
            len(content["instances"])<=len(objects),"KEYPOINT_INSTANCE_COVERAGE")
    supplied={}
    for row in content["instances"]:
        require(type(row) is dict and isinstance(row.get("instanceId"),str)
                and row["instanceId"] not in supplied,"KEYPOINT_INSTANCE_ID")
        supplied[row["instanceId"]]=row
    definitions,bindings,scope={}, {}, {}
    for sha,(policy,_) in policies.items():
        if policy["taskProfile"]!=PROFILE:
            continue
        selected=policy["landmarkDefinitions"]
        scope[sha]=set()
        for obj in objects:
            code=categories[obj["categoryId"]]["code"]
            if code not in selected:
                continue
            key=obj["id"]
            scope[sha].add(key)
            require(key in supplied,"KEYPOINT_INSTANCE_COVERAGE")
            raw=canonical(selected[code]);def_sha=digest(raw)
            row=supplied[key]
            # Role is derived from the verified intent, never inferred from
            # landmarks or a conveniently rectangular contour.
            require(row.get("regionRole")==role,"KEYPOINT_REGION_PROOF_REQUIRED")
            bbox=bboxes[key] if key in bboxes else _rectangle(obj)
            binding=InstanceBinding(code,def_sha,role,bbox)
            require(key not in bindings or bindings[key]==binding,
                    "KEYPOINT_CONFLICTING_POLICY_DEFINITION")
            bindings[key]=binding
            definitions[def_sha]=raw
    context={"base_sha":base_sha,"definitions":definitions,"bindings":bindings,
             "width":revision["width"],"height":revision["height"]}
    normalized=normalize_content(content,**context)
    return normalized,context,scope


def _keypoint_result(policy,facts,ids,normalized,context,revision,missing_material):
    require(set(facts)=={"objectCoverage","negativeConfirmed"} and
            facts["objectCoverage"] in ("COMPLETE","PARTIAL","UNKNOWN") and
            type(facts["negativeConfirmed"]) is bool,"KEYPOINT_COVERAGE_FACTS")
    require(not facts["negativeConfirmed"] or
            (not ids and facts["objectCoverage"]=="COMPLETE"),"KEYPOINT_FALSE_NEGATIVE")
    reasons=[]
    if facts["objectCoverage"]!="COMPLETE":
        reasons.append("OBJECT_COVERAGE_INCOMPLETE")
    if ids:
        # All in-scope objects must survive supervision; never drop one.
        subset=dict(normalized,instances=[r for r in normalized["instances"] if r["instanceId"] in ids])
        ctx=dict(context,bindings={key:context["bindings"][key] for key in ids})
        try:
            normalize_content(subset,**ctx,check_supervision=True)
        except ValueError as exc:
            if str(exc) not in SUPERVISION_BLOCKS:
                raise
            reasons.append(str(exc))
    elif not (facts["negativeConfirmed"] and policy["negativeAllowed"] and
              revision["imageDisposition"]=="NEGATIVE"):
        reasons.append("NEGATIVE_NOT_CONFIRMED_OR_ALLOWED")
    if missing_material:
        reasons.append("MATERIAL_CLASSIFICATION_REQUIRED")
    return {"status":"BLOCKED" if reasons else "CANDIDATE_READY","reasons":reasons,
            "geometryStatus":"PRESENT" if ids else "EMPTY",
            "details":{"objectCount":len(ids)},"reviewVerified":False,"trainingEligible":False}


def _compile_keypoint_evidence_set(descriptor,taxonomy_raw,revision,claims,content,*,geometry_intent=None,iste_ancestor=None):
    """Compile one revision-bound point payload shared by all policy entries.

    All policies are candidates until publication in a fenced authority.
    Explicit bbox support is validated from actual normalized region geometry;
    it is not mask truth. Existing unqualified legacy consumers stay blocked.
    """
    policies=_parse_claims(descriptor,taxonomy_raw,claims,with_intent=geometry_intent is not None)
    prepared=_revision(descriptor,taxonomy_raw,revision)
    role="BBOX_SUPPORT_ONLY"
    bboxes={}
    if geometry_intent is not None:
        require(type(geometry_intent) is tuple and len(geometry_intent)==2,
                "KEYPOINT_INTENT_PROOF")
        legacy={sha:canonical(p) for sha,(p,_) in policies.items() if p["taskProfile"]!=PROFILE}
        require(bool(legacy),"KEYPOINT_INTENT_LEGACY_POLICY_REQUIRED")
        proof=verify_geometry_intent(*geometry_intent,descriptor,taxonomy_raw,revision,legacy)
        role=_region_mode(proof,legacy)
        # Check all carried regions, not only those selected by point policies.
        for obj in prepared[2]:
            bboxes[obj["id"]]=(_mask_bbox(obj,revision["width"],revision["height"])
                                if role=="TRUE_SEGMENTATION" else _rectangle(obj))
    if iste_ancestor is not None:
        require(role=="TRUE_SEGMENTATION" and type(iste_ancestor) is dict
                and (set(iste_ancestor)=={"revision","isteEvidenceSha256","taskEvidenceSha256","geometryIntentSha256"}
                     or (set(iste_ancestor)=={"schemaVersion","revision","isteEvidenceSha256","baseTaskEvidenceSha256","geometryIntentSha256"}
                         and iste_ancestor["schemaVersion"]=="CV2D_KEYPOINT_ISTE_JOINT_1"))
                and type(iste_ancestor["revision"]) is int and iste_ancestor["revision"]>1
                and revision["annotationRevision"]>=iste_ancestor["revision"]
                and all(isinstance(iste_ancestor[k],str) and SHA.fullmatch(iste_ancestor[k])
                        for k in ("isteEvidenceSha256","geometryIntentSha256",
                                  "baseTaskEvidenceSha256" if "schemaVersion" in iste_ancestor else "taskEvidenceSha256")),
                "KEYPOINT_ISTE_ANCESTOR")
    normalized,context,scope=_bind_content(policies,prepared,content,revision,role,bboxes)
    point_sha=digest(canonical(normalized))
    mask_mode=role=="TRUE_SEGMENTATION"
    serialization=(MASK_COMBINED_SERIALIZATION if mask_mode else
                   INTENT_COMBINED_SERIALIZATION if geometry_intent is not None else COMBINED_SERIALIZATION)
    identity={"serialization":serialization,
        "baseRevisionContentSha256":prepared[3],"landmarkContentSha256":point_sha}
    if geometry_intent is not None:
        identity["geometryIntentSha256"]=geometry_intent[1]
    if iste_ancestor is not None:
        identity["isteAncestor"]=iste_ancestor
    combined=digest(canonical(identity))
    entries,results={},{}
    for sha,(policy,facts) in sorted(policies.items()):
        if policy["taskProfile"]==PROFILE:
            result=_keypoint_result(policy,facts,scope[sha],normalized,context,revision,prepared[4])
        else:
            _,result=_evidence_for_revision(descriptor,policy,sha,revision,facts,prepared)
        entry={"policySha256":sha,"revisionContentSha256":combined,
               "landmarkContentSha256":point_sha,"facts":facts}
        entries[sha]={"evidenceSha256":digest(canonical(entry)),"evidence":entry}
        results[sha]=result
    value={"schemaVersion":MASK_EVIDENCE_VERSION if mask_mode else
           INTENT_EVIDENCE_VERSION if geometry_intent is not None else EVIDENCE_SET_VERSION,
        "revisionSerialization":serialization,"baseRevisionSerialization":REVISION_SERIALIZATION,
        "baseRevisionContentSha256":prepared[3],"revisionContentSha256":combined,
        "landmarkContentSha256":point_sha,"landmarkContent":normalized,"entries":entries}
    if geometry_intent is not None:
        value["geometryIntentSha256"]=geometry_intent[1]
    if iste_ancestor is not None:
        value["isteAncestor"]=iste_ancestor
    raw=canonical(value)
    require(len(raw)<=MAX_SET_BYTES,"KEYPOINT_EVIDENCE_SET_SIZE")
    return raw,results,context


def build_keypoint_evidence_set(descriptor,taxonomy_raw,revision,claims,content,*,geometry_intent=None,iste_ancestor=None):
    raw,results,_=_compile_keypoint_evidence_set(descriptor,taxonomy_raw,revision,claims,content,
        geometry_intent=geometry_intent,iste_ancestor=iste_ancestor)
    return raw,results


def _verify_keypoint_evidence_set(raw,sha,descriptor,taxonomy_raw,revision,pinned_policies,*,geometry_intent=None,iste_ancestor=None):
    value=_read(raw,sha,MAX_SET_BYTES)
    versions=(INTENT_EVIDENCE_VERSION,MASK_EVIDENCE_VERSION) if geometry_intent is not None else (EVIDENCE_SET_VERSION,)
    require(value.get("schemaVersion") in versions,"KEYPOINT_EVIDENCE_SET_VERSION")
    entries=value.get("entries")
    require(type(entries) is dict and type(pinned_policies) is dict and
            1<=len(entries)<=MAX_POLICIES and set(entries)==set(pinned_policies),
            "KEYPOINT_EVIDENCE_SET_MEMBERSHIP")
    claims=[]
    for policy_sha,entry in entries.items():
        require(type(entry) is dict and set(entry)=={"evidenceSha256","evidence"} and
                type(entry["evidence"]) is dict and "facts" in entry["evidence"],
                "KEYPOINT_EVIDENCE_SET_ENTRY")
        claims.append((pinned_policies[policy_sha],policy_sha,entry["evidence"]["facts"]))
    expected,results,context=_compile_keypoint_evidence_set(descriptor,taxonomy_raw,revision,
        claims,value.get("landmarkContent"),geometry_intent=geometry_intent,iste_ancestor=iste_ancestor)
    require(raw==expected,"KEYPOINT_EVIDENCE_SET_MISMATCH")
    return results,context


def verify_keypoint_evidence_set(raw,sha,descriptor,taxonomy_raw,revision,pinned_policies,*,geometry_intent=None,iste_ancestor=None):
    results,_=_verify_keypoint_evidence_set(raw,sha,descriptor,taxonomy_raw,revision,pinned_policies,
        geometry_intent=geometry_intent,iste_ancestor=iste_ancestor)
    return results
