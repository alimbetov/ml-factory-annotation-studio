"""Candidate Universal2D task contracts, not review authority or wire admission.

All public results are technical candidates. The caller must provide an
authority-pinned descriptor, policy digest and exact revision content. This
module neither creates a receipt nor establishes human truth.
"""
from __future__ import annotations

from .project_taxonomy import parse_snapshot, ID
from .mlh915 import ACTIVE, mock_profile, validate_categories
from .training_class_mapping import canonical, digest, json_object, require, SHA
from .geometry import validate_objects
from .cv2d_geometry import semantic_mask, oriented_box, SemanticConflictError
from .semantic_binding import validate_material, validate_disposition
from .typed_attributes import check_payload

PROFILES = ("CLASSIFICATION","OBJECT_DETECTION","INSTANCE_SEGMENTATION",
            "SEMANTIC_SEGMENTATION","ANOMALY_DETECTION","ORIENTED_BOUNDING_BOX")
OBJECT_PROFILES = ("OBJECT_DETECTION","INSTANCE_SEGMENTATION","ORIENTED_BOUNDING_BOX")
POLICY_VERSION = "CV2D_TASK_POLICY_CANDIDATE_2"
EVIDENCE_VERSION = "CV2D_TASK_EVIDENCE_CANDIDATE_3"
REVISION_SERIALIZATION = "CV2D_REVISION_NORMALIZED_JSON_1"
EVIDENCE_SET_VERSION = "CV2D_TASK_EVIDENCE_SET_CANDIDATE_1"
MAX_POLICIES = 32
MAX_SET_BYTES = 4*1024*1024
MAX_BYTES = 2*1024*1024


def _object(raw, sha):
    require(isinstance(raw,bytes) and 0<len(raw)<=MAX_BYTES and
            isinstance(sha,str) and SHA.fullmatch(sha) and digest(raw)==sha,
            "CV2D_DIGEST_MISMATCH")
    value=json_object(raw)
    require(canonical(value)==raw,"CV2D_NONCANONICAL_BYTES")
    return value


def _snapshot(descriptor,taxonomy_raw):
    snapshot=parse_snapshot(descriptor,taxonomy_raw)
    require(mock_profile(descriptor.project_id,descriptor.taxonomy_id)==ACTIVE,
            "CV2D_ACTIVE_MLH915_REQUIRED")
    validate_categories(snapshot["categories"],ACTIVE)
    return snapshot


def _eligible(snapshot,scope,selection_mode,category_code):
    by_id={c["categoryId"]:c for c in snapshot["categories"]}
    by_code={c["code"]:c for c in by_id.values()}
    rows=[c for c in by_id.values() if c["active"] and c["assignable"] and
          c["scope"] in (scope,"BOTH")]
    if selection_mode in ("ALL","NONE"):
        require(category_code is None,"CV2D_SCOPE_ROOT_FORBIDDEN")
        if selection_mode=="NONE": return []
    else:
        require(selection_mode in ("EXACT","SUBTREE") and
                isinstance(category_code,str) and category_code in by_code,
                "CV2D_INVALID_SCOPE")
        root=by_code[category_code]["categoryId"]
        def selected(row):
            node=row["categoryId"]
            while node is not None:
                if node==root:return True
                if selection_mode=="EXACT":return False
                node=by_id[node]["parentId"]
            return False
        rows=[c for c in rows if selected(c)]
    require(bool(rows),"CV2D_EMPTY_SCOPE")
    return sorted(rows,key=lambda c:c["code"])


def build_policy(descriptor,taxonomy_raw,profile,*,domain,selection_mode="ALL",
                 category_code=None,classification_mode=None,
                 guideline_version, guideline_text, classification_projection="STRICT"):
    """Compile one explicit legacy task domain; NONE only for image-level anomaly."""
    require(isinstance(profile,str) and profile in PROFILES,"CV2D_UNKNOWN_PROFILE")
    return canonical(_policy_document(descriptor,taxonomy_raw,profile,domain=domain,
        selection_mode=selection_mode,category_code=category_code,
        classification_mode=classification_mode,guideline_version=guideline_version,
        guideline_text=guideline_text,classification_projection=classification_projection))


def _policy_document(descriptor,taxonomy_raw,profile,*,domain,selection_mode,
                     category_code,classification_mode,guideline_version,
                     guideline_text,classification_projection):
    """Shared taxonomy/domain value compiler; callers own version admission."""
    snapshot=_snapshot(descriptor,taxonomy_raw)
    require(isinstance(domain,str) and ID.fullmatch(domain),"CV2D_DOMAIN_REQUIRED")
    require(isinstance(selection_mode,str) and selection_mode in
            ("ALL","EXACT","SUBTREE","NONE"),"CV2D_INVALID_SCOPE")
    require(selection_mode!="NONE" or profile=="ANOMALY_DETECTION",
            "CV2D_EMPTY_SCOPE_FORBIDDEN")
    if profile=="CLASSIFICATION":
        require(classification_mode in ("SINGLE_LABEL","MULTI_LABEL"),
                "CV2D_CLASSIFICATION_MODE_REQUIRED")
    else:
        require(classification_mode is None,"CV2D_CLASSIFICATION_MODE_FORBIDDEN")
    require(isinstance(guideline_version,str) and ID.fullmatch(guideline_version)
            and isinstance(guideline_text,str) and 0<len(guideline_text.strip())<=8000
            and len(guideline_text)<=8000,"CV2D_GUIDELINE_REQUIRED")
    require(classification_projection in ("STRICT","PRESERVE_OUTSIDE_SCOPE")
            and (profile=="CLASSIFICATION" or classification_projection=="STRICT"),
            "CV2D_CLASS_PROJECTION_POLICY")
    scope="MATERIAL" if profile=="CLASSIFICATION" else "INSTANCE"
    rows=_eligible(snapshot,scope,selection_mode,category_code)
    if classification_mode=="SINGLE_LABEL":
        require(len(rows)>=2,"CV2D_SINGLE_LABEL_REQUIRES_TWO_CLASSES")
    result={"schemaVersion":POLICY_VERSION,"projectId":descriptor.project_id,
            "taxonomyId":descriptor.taxonomy_id,"taxonomyVersion":descriptor.version,
            "taxonomySha256":descriptor.sha256,"categoryCodeProfile":ACTIVE,
            "taskProfile":profile,"domain":domain,"classificationMode":classification_mode,
            "guidelineVersion":guideline_version,"guidelineText":guideline_text,
            "classificationProjection":classification_projection,
            "selectionMode":selection_mode,"scopeCategoryCode":category_code,
            "classes":[{"category_code":c["code"],"category_title":c["name"]}
                       for c in rows],
            "negativeAllowed":snapshot["materialRules"].get("negativeAllowed",False),
            "semanticPolicy":"UNION_REJECT_IGNORE_V1" if profile=="SEMANTIC_SEGMENTATION" else None,
            "anomalyPolicy":"NORMAL_ONLY_FIT_V1" if profile=="ANOMALY_DETECTION" else None}
    return result


def verify_policy(raw,sha,descriptor,taxonomy_raw):
    value=_object(raw,sha)
    try:
        expected=build_policy(descriptor,taxonomy_raw,value["taskProfile"],
                              domain=value["domain"],selection_mode=value["selectionMode"],
                              category_code=value["scopeCategoryCode"],
                              classification_mode=value["classificationMode"],
                              guideline_version=value["guidelineVersion"],guideline_text=value["guidelineText"],
                              classification_projection=value["classificationProjection"])
    except KeyError as exc:
        raise ValueError("CV2D_POLICY_FIELDS") from exc
    require(expected==raw,"CV2D_POLICY_SEMANTIC_MISMATCH")
    return value


def _revision(descriptor,taxonomy_raw,revision):
    snapshot=_snapshot(descriptor,taxonomy_raw)
    keys={"projectId","userId","imageId","annotationRevision","imageSha256",
          "taxonomySha256","width","height","materialCategoryIds","objects",
          "attributes","imageDisposition","sourceSha256","groupId","provenanceSha256","saraProvenanceSha256"}
    require(isinstance(revision,dict) and set(revision)==keys,"CV2D_REVISION_FIELDS")
    require(revision["projectId"]==descriptor.project_id and
            revision["taxonomySha256"]==descriptor.sha256,"CV2D_REVISION_SCOPE")
    for key in ("userId","imageId","groupId"):
        require(isinstance(revision[key],str) and ID.fullmatch(revision[key]),"CV2D_REVISION_ID")
    require(type(revision["annotationRevision"]) is int and revision["annotationRevision"]>0,
            "CV2D_REVISION_NUMBER")
    for key in ("imageSha256","sourceSha256","provenanceSha256"):
        require(isinstance(revision[key],str) and SHA.fullmatch(revision[key]),
                "CV2D_REVISION_DIGEST")
    sara=revision["saraProvenanceSha256"]
    require(sara is None or (isinstance(sara,str) and SHA.fullmatch(sara)),
            "CV2D_SARA_DIGEST")
    w,h=revision["width"],revision["height"]
    require(type(w) is int and type(h) is int and min(w,h)>0 and w*h<=60_000_000,
            "CV2D_REVISION_DIMENSIONS")
    material={c["categoryId"]:c for c in snapshot["categories"] if
              c["active"] and c["assignable"] and c["scope"] in ("MATERIAL","BOTH")}
    instance={c["categoryId"]:c for c in snapshot["categories"] if
              c["active"] and c["assignable"] and c["scope"] in ("INSTANCE","BOTH")}
    labels=revision["materialCategoryIds"]
    validate_material(snapshot,labels,complete=False)
    require(isinstance(revision["objects"],list) and all(isinstance(x,dict) for x in revision["objects"]),
            "CV2D_OBJECTS")
    objects=validate_objects(revision["objects"],w,h,instance)
    # Hash the exact candidate revision payload, not a mutable latest revision.
    # Geometry validation must not silently strip arbitrary object fields.
    require(objects==revision["objects"],"CV2D_NONCANONICAL_GEOMETRY")
    check_payload(snapshot,labels,objects,revision["attributes"],complete=True)
    disposition=revision["imageDisposition"]
    require(disposition in ("ANNOTATED","NEGATIVE","UNLABELED")
            and (disposition=="ANNOTATED")==bool(objects),"CV2D_DISPOSITION_MISMATCH")
    if disposition=="NEGATIVE":
        validate_disposition(snapshot,disposition,objects)
    missing_material=len(labels)<snapshot["materialRules"].get("minCategories",1)
    # Normalize geometry with the existing validator; preserve vertex/object
    # order and material label order. Non-geometry numbers keep their JSON
    # type, and exact stored submission bytes are pinned separately in D2.
    for obj in objects:
        if "points" in obj:
            obj["points"]=[[0.0 if v==0 else v for v in point] for point in obj["points"]]
    normalized=dict(revision,objects=objects)
    revision_sha=digest(canonical({"serialization":REVISION_SERIALIZATION,"revision":normalized}))
    return material,instance,objects,revision_sha,missing_material


def _facts(policy,material,instance,objects,revision,facts,checkpoint=lambda:None):
    checkpoint()
    require(isinstance(facts,dict),"CV2D_EVIDENCE_FACTS")
    profile=policy["taskProfile"]
    selected={c["category_code"] for c in policy["classes"]}
    material_codes={material[k]["code"] for k in revision["materialCategoryIds"]}
    object_codes={instance[o["categoryId"]]["code"] for o in objects}
    reasons=[]
    details={}
    if profile=="CLASSIFICATION":
        require(set(facts)=={"classStates","domainComplete"} and
                type(facts["domainComplete"]) is bool,"CV2D_CLASSIFICATION_FACTS")
        states=facts["classStates"]
        require(isinstance(states,dict) and set(states)==selected and
                all(v in ("POSITIVE","NEGATIVE","UNKNOWN") for v in states.values()),
                "CV2D_CLASS_STATES")
        positives={k for k,v in states.items() if v=="POSITIVE"}
        projected=material_codes & selected
        require(positives==projected and (policy["classificationProjection"]=="PRESERVE_OUTSIDE_SCOPE"
                or material_codes==projected),"CV2D_MATERIAL_POSITIVES_MISMATCH")
        require(not facts["domainComplete"] or "UNKNOWN" not in states.values(),
                "CV2D_FALSE_COMPLETENESS")
        if policy["classificationMode"]=="SINGLE_LABEL":
            if len(positives)!=1 or not facts["domainComplete"]:
                reasons.append("SINGLE_LABEL_REQUIRES_ONE_COMPLETE_POSITIVE")
        elif all(v=="UNKNOWN" for v in states.values()):
            reasons.append("ALL_LABELS_UNKNOWN")
        details={"positiveCount":len(positives),"unknownCount":sum(v=="UNKNOWN" for v in states.values()),
                 "outsideScopeMaterialCodes":sorted(material_codes-selected)}
    elif profile in OBJECT_PROFILES:
        require(set(facts)=={"objectCoverage","negativeConfirmed"} and
                facts["objectCoverage"] in ("COMPLETE","PARTIAL","UNKNOWN") and
                type(facts["negativeConfirmed"]) is bool,"CV2D_OBJECT_FACTS")
        require(not object_codes-selected,"CV2D_OBJECT_OUTSIDE_SCOPE")
        require(not facts["negativeConfirmed"] or (not objects and facts["objectCoverage"]=="COMPLETE"),
                "CV2D_FALSE_NEGATIVE")
        if facts["objectCoverage"]!="COMPLETE":reasons.append("OBJECT_COVERAGE_INCOMPLETE")
        if not objects and not (facts["negativeConfirmed"] and policy["negativeAllowed"]
                                and revision["imageDisposition"]=="NEGATIVE"):
            reasons.append("NEGATIVE_NOT_CONFIRMED_OR_ALLOWED")
        if profile=="ORIENTED_BOUNDING_BOX":
            for o in objects:
                if not oriented_box(o,revision["width"],revision["height"],instance,checkpoint=checkpoint)["withinImage"]:
                    reasons.append("OBB_OUTSIDE_IMAGE");break
        details={"objectCount":len(objects)}
    elif profile=="SEMANTIC_SEGMENTATION":
        require(set(facts)=={"pixelCoverage"} and
                facts["pixelCoverage"] in ("FOREGROUND_ONLY","WHOLE_DOMAIN","UNKNOWN"),
                "CV2D_PIXEL_FACTS")
        require(not object_codes-selected,"CV2D_OBJECT_OUTSIDE_SCOPE")
        if facts["pixelCoverage"]=="UNKNOWN":reasons.append("PIXEL_COVERAGE_UNKNOWN")
        elif not objects and facts["pixelCoverage"]=="WHOLE_DOMAIN" and (
                not policy["negativeAllowed"] or revision["imageDisposition"]!="NEGATIVE"):
            reasons.append("SEMANTIC_BACKGROUND_NEGATIVE_NOT_ADMITTED")
        else:
            indices={c["categoryId"]:i+1 for i,c in enumerate(sorted(
                (c for c in instance.values() if c["code"] in selected),key=lambda c:c["code"]))}
            try:
                _,stats=semantic_mask(objects,revision["width"],revision["height"],indices,
                    background_confirmed=facts["pixelCoverage"]=="WHOLE_DOMAIN",checkpoint=checkpoint)
            except SemanticConflictError as exc:
                reasons.append("SEMANTIC_CROSS_CLASS_OVERLAP")
                details={"conflict":dict(exc.report,categoryCodes=[
                    instance[k]["code"] for k in exc.report["categoryIds"]])}
            else:
                details=stats
                if not stats["hasSupervisedPixels"]:reasons.append("ALL_PIXELS_IGNORED")
    else:
        require(set(facts)=={"conditionStatus","pixelTruth"} and
                facts["conditionStatus"] in ("NORMAL","ANOMALOUS","UNKNOWN") and
                facts["pixelTruth"] in ("NOT_PROVIDED","VERIFIED_EMPTY",
                                        "VERIFIED_PARTIAL_MASK","VERIFIED_COMPLETE_MASK"),
                "CV2D_ANOMALY_FACTS")
        condition,truth=facts["conditionStatus"],facts["pixelTruth"]
        defects=[o for o in objects if instance[o["categoryId"]]["code"] in selected]
        require(condition!="NORMAL" or not defects,"CV2D_NORMAL_WITH_DEFECT")
        require(truth!="VERIFIED_EMPTY" or (condition=="NORMAL" and not defects and bool(selected)),
                "CV2D_FALSE_EMPTY_DEFECT_MASK")
        require(truth not in ("VERIFIED_PARTIAL_MASK","VERIFIED_COMPLETE_MASK") or
                (condition=="ANOMALOUS" and bool(defects)),"CV2D_DEFECT_MASK_REQUIRED")
        # Existing defect objects may coexist with UNKNOWN or a not-provided
        # pixel-truth claim. Do not silently treat them as reviewed pixel truth.
        require(truth!="NOT_PROVIDED" or condition!="ANOMALOUS" or not defects,
                "CV2D_DEFECT_MASK_STATE_MISMATCH")
        if condition=="UNKNOWN":reasons.append("CONDITION_UNKNOWN")
        details={"conditionStatus":condition,"pixelTruth":truth,"defectObjectCount":len(defects),
                 "normalFitCandidate":condition=="NORMAL",
                 "pixelEvaluationCandidate":truth in ("VERIFIED_EMPTY","VERIFIED_COMPLETE_MASK")}
    geometry_status="PRESENT" if objects else ("NOT_APPLICABLE" if profile in
                    ("CLASSIFICATION","ANOMALY_DETECTION") else "EMPTY")
    return {"status":"CANDIDATE_READY" if not reasons else "BLOCKED",
            "reasons":reasons,"geometryStatus":geometry_status,"details":details,
            "reviewVerified":False,"trainingEligible":False}


def _evidence_for_revision(descriptor,policy,policy_sha,revision,facts,prepared,checkpoint=None):
    material,instance,objects,revision_sha,missing_material=prepared
    result=(_facts(policy,material,instance,objects,revision,facts) if checkpoint is None else
            _facts(policy,material,instance,objects,revision,facts,checkpoint))
    if missing_material:
        result["status"]="BLOCKED"
        result["reasons"].append("MATERIAL_CLASSIFICATION_REQUIRED")
    if result["status"]!="CANDIDATE_READY" and policy["taskProfile"]=="ANOMALY_DETECTION":
        result["details"]["normalFitCandidate"]=False
        result["details"]["pixelEvaluationCandidate"]=False
    evidence={"schemaVersion":EVIDENCE_VERSION,"revisionSerialization":REVISION_SERIALIZATION,
              "policySha256":policy_sha,
              "projectId":revision["projectId"],"userId":revision["userId"],
              "imageId":revision["imageId"],"imageSha256":revision["imageSha256"],
              "annotationRevision":revision["annotationRevision"],"taxonomySha256":descriptor.sha256,
              "revisionContentSha256":revision_sha,"facts":facts}
    raw=canonical(evidence)
    require(len(raw)<=MAX_BYTES,"CV2D_EVIDENCE_SIZE")
    return raw,result


def build_evidence(descriptor,taxonomy_raw,policy_raw,policy_sha,revision,facts):
    policy=verify_policy(policy_raw,policy_sha,descriptor,taxonomy_raw)
    return _evidence_for_revision(descriptor,policy,policy_sha,revision,facts,
                                  _revision(descriptor,taxonomy_raw,revision))


def verify_evidence(raw,sha,descriptor,taxonomy_raw,policy_raw,policy_sha,revision):
    value=_object(raw,sha)
    require("facts" in value,"CV2D_EVIDENCE_FIELDS")
    expected,result=build_evidence(descriptor,taxonomy_raw,policy_raw,policy_sha,revision,value["facts"])
    require(raw==expected,"CV2D_STALE_OR_TAMPERED_EVIDENCE")
    return result


def build_evidence_set(descriptor,taxonomy_raw,revision,claims,*,checkpoint=None):
    """One revision, bounded distinct policy SHA keys; no authority assertion.

    claims: list of (exact policy bytes, pinned policy SHA, facts). The caller
    must obtain the policy SHA from authority, not from an untrusted claim.
    """
    require(isinstance(claims,list) and 1<=len(claims)<=MAX_POLICIES,
            "CV2D_EVIDENCE_SET_COUNT")
    policies={}
    for claim in claims:
        require(isinstance(claim,(list,tuple)) and len(claim)==3,"CV2D_EVIDENCE_SET_CLAIM")
        policy_raw,policy_sha,facts=claim
        require(isinstance(policy_sha,str) and policy_sha not in policies,
                "CV2D_DUPLICATE_POLICY")
        policies[policy_sha]=(verify_policy(policy_raw,policy_sha,descriptor,taxonomy_raw),facts)
    # Validate immutable revision once, after all policy keys are accepted.
    prepared=_revision(descriptor,taxonomy_raw,revision)
    entries={};results={};total_evidence_bytes=0
    for policy_sha,(policy,facts) in sorted(policies.items()):
        if checkpoint is not None:checkpoint()
        raw,result=_evidence_for_revision(descriptor,policy,policy_sha,revision,facts,prepared,checkpoint)
        total_evidence_bytes+=len(raw)
        require(total_evidence_bytes<=MAX_SET_BYTES,"CV2D_EVIDENCE_SET_SIZE")
        entries[policy_sha]={"evidenceSha256":digest(raw),"evidence":json_object(raw)}
        results[policy_sha]=result
    revision_sha=prepared[3]
    value={"schemaVersion":EVIDENCE_SET_VERSION,"revisionSerialization":REVISION_SERIALIZATION,
           "revisionContentSha256":revision_sha,"entries":entries}
    raw=canonical(value)
    require(len(raw)<=MAX_SET_BYTES,"CV2D_EVIDENCE_SET_SIZE")
    return raw,results


def verify_evidence_set(raw,sha,descriptor,taxonomy_raw,revision,pinned_policies):
    """Require exact policy membership from caller's pinned authority context."""
    require(isinstance(raw,bytes) and 0<len(raw)<=MAX_SET_BYTES and
            isinstance(sha,str) and SHA.fullmatch(sha) and digest(raw)==sha,
            "CV2D_EVIDENCE_SET_DIGEST")
    value=json_object(raw)
    require(set(value)=={"schemaVersion","revisionSerialization","revisionContentSha256","entries"}
            and value["schemaVersion"]==EVIDENCE_SET_VERSION
            and value["revisionSerialization"]==REVISION_SERIALIZATION
            and isinstance(value["revisionContentSha256"],str)
            and SHA.fullmatch(value["revisionContentSha256"])
            and canonical(value)==raw,"CV2D_EVIDENCE_SET_FIELDS")
    entries=value["entries"]
    require(isinstance(entries,dict) and 1<=len(entries)<=MAX_POLICIES and
            isinstance(pinned_policies,dict) and set(entries)==set(pinned_policies),
            "CV2D_EVIDENCE_SET_MEMBERSHIP")
    claims=[]
    for key,entry in entries.items():
        require(isinstance(entry,dict) and set(entry)=={"evidenceSha256","evidence"}
                and isinstance(entry["evidence"],dict) and "facts" in entry["evidence"],
                "CV2D_EVIDENCE_SET_ENTRY")
        evidence_raw=canonical(entry["evidence"])
        evidence=_object(evidence_raw,entry["evidenceSha256"])
        require(evidence.get("policySha256")==key
                and evidence.get("revisionContentSha256")==value["revisionContentSha256"]
                and evidence.get("schemaVersion")==EVIDENCE_VERSION,
                "CV2D_EVIDENCE_SET_ENTRY_IDENTITY")
        claims.append((pinned_policies[key],key,evidence["facts"]))
    expected,results=build_evidence_set(descriptor,taxonomy_raw,revision,claims)
    require(raw==expected,"CV2D_EVIDENCE_SET_MISMATCH")
    return results

# Isolated local contract candidate, not persisted or part of the existing
# CV2D submission/evidence versions. A claim is never independent human truth.
GEOMETRY_INTENT_VERSION = "LOCAL_GEOMETRY_INTENT_CANDIDATE_1"
GEOMETRY_INTENT_KINDS = (
    "REGION_CONTOUR","AXIS_ALIGNED_BOUND","ORIENTED_BOUND",
    "APPROXIMATE_REGION","UNKNOWN",
)
GEOMETRY_ORIGIN_TOOLS = (
    "DRAW","BOX","BRUSH","ERASER","AI_POS","AI_NEG","AI_BOX",
    "AI_CONTOUR","CONTRAST_CONTOUR","ELLIPSE","FREEHAND","OBB",
    "IMPORT","UNKNOWN",
)


def build_geometry_intent(descriptor,taxonomy_raw,revision,pinned_policies,claims):
    """Build one canonical candidate record for an exact saved revision.

    The caller supplies all explicit claims, including UNKNOWN. Neither point
    count nor geometry type proves source tool or intent. Policy bytes must
    come from the caller's pinned authority; verification here checks their
    content, not their publication/currentness or human approval. This is an
    isolated contract, with no storage, wire or admission side effect.
    """
    require(isinstance(pinned_policies,dict) and 1<=len(pinned_policies)<=MAX_POLICIES,
            "GEOMETRY_INTENT_POLICY_SET")
    for sha,raw in pinned_policies.items():
        verify_policy(raw,sha,descriptor,taxonomy_raw)
    _,_,objects,revision_sha,_=_revision(descriptor,taxonomy_raw,revision)
    require(isinstance(claims,dict) and set(claims)=={o["id"] for o in objects},
            "GEOMETRY_INTENT_OBJECT_MEMBERSHIP")
    entries={}
    for obj in objects:
        claim=claims[obj["id"]]
        require(isinstance(claim,dict) and set(claim)=={"intent","sourceTool"},
                "GEOMETRY_INTENT_CLAIM_FIELDS")
        intent,tool=claim["intent"],claim["sourceTool"]
        require(isinstance(intent,str) and intent in GEOMETRY_INTENT_KINDS,
                "GEOMETRY_INTENT_KIND")
        require(isinstance(tool,str) and tool in GEOMETRY_ORIGIN_TOOLS,
                "GEOMETRY_INTENT_TOOL")
        # A known intent needs an explicit origin claim. UNKNOWN is allowed
        # for legacy/imported geometry without inventing provenance.
        require(intent=="UNKNOWN" or tool!="UNKNOWN","GEOMETRY_INTENT_ORIGIN_MISSING")
        entries[obj["id"]]={"intent":intent,"sourceTool":tool,
                            "canonicalObjectSha256":digest(canonical(obj))}
    value={"schemaVersion":GEOMETRY_INTENT_VERSION,
           "revisionSerialization":REVISION_SERIALIZATION,
           "projectId":revision["projectId"],"userId":revision["userId"],
           "imageId":revision["imageId"],"imageSha256":revision["imageSha256"],
           "annotationRevision":revision["annotationRevision"],
           "taxonomySha256":descriptor.sha256,"revisionContentSha256":revision_sha,
           "policySha256s":sorted(pinned_policies),"objects":entries,
           "reviewVerified":False,"trainingEligible":False}
    raw=canonical(value)
    require(len(raw)<=MAX_BYTES,"GEOMETRY_INTENT_SIZE")
    return raw


def verify_geometry_intent(raw,sha,descriptor,taxonomy_raw,revision,pinned_policies):
    """Validate bytes against the supplied exact revision and policy set.

    Returns claims only; a valid hash is not proof that the claim is true.
    The expected digest must be obtained from an independently trusted
    reference by the eventual persistence/consumer boundary.
    """
    value=_object(raw,sha)
    require(value.get("schemaVersion")==GEOMETRY_INTENT_VERSION,
            "GEOMETRY_INTENT_VERSION")
    entries=value.get("objects")
    require(isinstance(entries,dict),"GEOMETRY_INTENT_OBJECTS")
    claims={}
    for key,entry in entries.items():
        require(isinstance(entry,dict) and set(entry)=={
                "intent","sourceTool","canonicalObjectSha256"},"GEOMETRY_INTENT_ENTRY")
        claims[key]={"intent":entry["intent"],"sourceTool":entry["sourceTool"]}
    expected=build_geometry_intent(descriptor,taxonomy_raw,revision,pinned_policies,claims)
    require(raw==expected,"GEOMETRY_INTENT_CONTEXT_MISMATCH")
    return value

def _intent_profile_checks(pinned_policies,claims):
    """Candidate diagnostics on validated claims, never review or admission.

    Unknown intent blocks the affected geometry profiles. Classification and
    anomaly retain their separate task facts; this does not establish pixel
    truth or independently verify an extent, angle, contour, or source tool.
    """
    checks={}
    unknown=sorted(key for key,claim in claims.items() if claim["intent"]=="UNKNOWN")
    non_region=sorted(key for key,claim in claims.items() if claim["intent"]!="REGION_CONTOUR")
    for sha,raw in sorted(pinned_policies.items()):
        profile=json_object(raw)["taskProfile"]
        region_ids=non_region if profile in ("INSTANCE_SEGMENTATION","SEMANTIC_SEGMENTATION") else []
        unknown_ids=unknown if profile in ("OBJECT_DETECTION","ORIENTED_BOUNDING_BOX",
                                          "INSTANCE_SEGMENTATION","SEMANTIC_SEGMENTATION") else []
        checks[sha]={"status":"BLOCKED" if region_ids or unknown_ids else "REVIEW_REQUIRED",
                     "nonRegionObjectIds":list(region_ids),"unknownObjectIds":list(unknown_ids),
                     "reviewVerified":False,"trainingEligible":False}
    return checks


def check_geometry_intent_profiles(raw,sha,descriptor,taxonomy_raw,revision,pinned_policies):
    """Verify exact record before reporting its profile constraints.

    Region-only segmentation is necessary, not sufficient. Existing task
    results and wire remain unchanged; CANDIDATE_READY is not intent admission.
    """
    value=verify_geometry_intent(raw,sha,descriptor,taxonomy_raw,revision,pinned_policies)
    return _intent_profile_checks(pinned_policies,value["objects"])
