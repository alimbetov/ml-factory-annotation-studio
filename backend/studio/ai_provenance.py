"""Local immutable evidence of accepted AI suggestions, separate from wire geometry.

No retrospective guesses: old revisions and manual objects have no AI event.
Model fingerprint and score are adapter-reported, not independent accuracy evidence.
"""
from __future__ import annotations

import json
import math
from .db import workspace_schema_family, utc_now
from .images import digest


def encoded(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode("utf-8")


def record(db, proposal, revision, accepted, prompts=None, *, roi=None, prompt_source=None, concept_prompt=None, iste=None):
    image=proposal.image
    if not all(isinstance(x,str) and 0<len(x)<=128
               for x in (proposal.model,proposal.model_sha256,proposal.proposal_id)):
        raise ValueError("Invalid AI evidence identity")
    if not math.isfinite(float(proposal.score)):
        raise ValueError("Invalid AI score")
    if prompts is not None:
        prompts.arrays(image)
    evidence={"schemaVersion":"LOCAL_AI_ACCEPTANCE_1","assetId":image.asset_id,
              "canonicalSha256":image.sha256,"inputRevision":image.revision,
              "acceptedRevision":revision,"proposalId":proposal.proposal_id,
              "engine":proposal.model,"modelFingerprint":proposal.model_sha256,
              "proposalScore":float(proposal.score),"humanAccepted":True,
              "acceptedAt":utc_now(),"acceptedObjectSha256":digest(encoded(accepted)),
              "prompts":None if prompts is None else {"points":[list(p) for p in prompts.points],
                    "box":list(prompts.box) if prompts.box is not None else None}}
    if roi is not None:
        evidence["roi"]=roi
    if prompt_source is not None:
        evidence["promptSource"]=prompt_source
    if concept_prompt is not None:
        from .concept_segmentation import SAM3_CODE_REVISION
        evidence["conceptPrompt"]=concept_prompt.evidence(image)
        evidence["codeRevision"]=SAM3_CODE_REVISION
    if iste is not None:
        if roi is not None or prompt_source is not None or concept_prompt is not None:
            raise ValueError("ISTE_AI_UNSUPPORTED_CONTEXT")
        evidence["schemaVersion"]="LOCAL_AI_ACCEPTANCE_ISTE_1"
        evidence["iste"]=iste
    raw=encoded(evidence)
    if iste is not None and len(raw)>ISTE_AI_MAX_BYTES+65536:
        raise ValueError("ISTE_AI_EVIDENCE_LIMIT")
    db.execute("INSERT INTO ai_acceptance_events VALUES (?,?,?,?,?)",
               (image.asset_id,revision,proposal.proposal_id,raw.decode("utf-8"),digest(raw)))


def read(db, identifier, revision):
    # A chain can include accepted AI objects later merged/deleted before Save.
    # The legacy one-row/one-final-object projection cannot represent it.
    if workspace_schema_family(db)==9 and db.execute(
            "SELECT 1 FROM iste_revision_evidence WHERE asset_id=? AND revision<=? LIMIT 1",
            (identifier,revision)).fetchone():
        raise ValueError("ISTE_CHAIN_VERSIONED_READER_REQUIRED")
    row=db.execute("SELECT objects_json FROM annotation_revisions WHERE asset_id=? AND revision=?",
                   (identifier,revision)).fetchone()
    if row is None:
        if revision==0: return []
        raise ValueError("Unknown annotation revision")
    current={o["id"]:o for o in json.loads(row["objects_json"])}
    result=[]
    if db.execute("SELECT 1 FROM ai_acceptance_events WHERE asset_id=? AND revision<=? AND length(CAST(evidence_json AS BLOB))>? LIMIT 1",
                  (identifier,revision,ISTE_AI_MAX_BYTES+65536)).fetchone():
        raise ValueError("AI evidence size limit")
    for event in db.execute("""SELECT * FROM ai_acceptance_events WHERE asset_id=? AND revision<=?
                               ORDER BY revision""",(identifier,revision)):
        raw=event["evidence_json"].encode("utf-8")
        if digest(raw)!=event["evidence_sha"]:
            raise ValueError("AI evidence checksum mismatch")
        evidence=json.loads(raw)
        if (evidence["assetId"],evidence["acceptedRevision"],evidence["proposalId"]) != (
                identifier,event["revision"],event["proposal_id"]):
            raise ValueError("AI evidence identity mismatch")
        original=db.execute("SELECT objects_json FROM annotation_revisions WHERE asset_id=? AND revision=?",
                            (identifier,event["revision"])).fetchone()
        matches=[o for o in json.loads(original["objects_json"]) if o["id"]==event["proposal_id"]]
        if len(matches)!=1 or digest(encoded(matches[0]))!=evidence["acceptedObjectSha256"]:
            raise ValueError("AI acceptance geometry mismatch")
        if evidence.get("schemaVersion")=="LOCAL_AI_ACCEPTANCE_ISTE_1":
            if raw!=encoded(evidence):raise ValueError("ISTE_AI_EVIDENCE_CANONICAL")
            _verify_iste_record(db,evidence,original)
        elif evidence.get("schemaVersion")!="LOCAL_AI_ACCEPTANCE_1" or "iste" in evidence:
            raise ValueError("Unknown AI acceptance evidence version")
        obj=current.get(event["proposal_id"])
        result.append(dict(evidence,presentInRevision=obj is not None,
                           matchesAcceptedObject=obj is not None and
                           digest(encoded(obj))==evidence["acceptedObjectSha256"]))
    return result


ISTE_AI_VERSION="ISTE_AI_PENDING_1"
ISTE_AI_MAX_BYTES=16*1024*1024


def prepare_iste(proposal,prompts,mode,protected,policy_sha,before,after):
    """Bound raw immutable proposal and exact confirmed result, not model accuracy."""
    image=proposal.image
    if mode not in ("protect","transfer") or prompts is None:
        raise ValueError("ISTE_AI_MODE")
    prompts.arrays(image)
    if not isinstance(policy_sha,str) or len(policy_sha)!=64:
        raise ValueError("ISTE_AI_POLICY")
    if not all(isinstance(v,str) and 0<len(v)<=128 for v in
               (proposal.proposal_id,proposal.category,proposal.model,proposal.model_sha256)):
        raise ValueError("ISTE_AI_IDENTITY")
    if not math.isfinite(float(proposal.score)):raise ValueError("ISTE_AI_SCORE")
    if (not set(protected)<={o["id"] for o in before}
            or any(o["id"]==proposal.proposal_id for o in before)
            or sum(o["id"]==proposal.proposal_id for o in after)!=1):
        raise ValueError("ISTE_AI_OBJECTS")
    value={"schemaVersion":ISTE_AI_VERSION,"assetId":image.asset_id,
           "canonicalSha256":image.sha256,"inputRevision":image.revision,
           "size":[image.height,image.width],"policySha256":policy_sha,
           "mode":mode,"protectedIds":sorted(set(protected)),
           "rawObject":proposal.object(),"engine":proposal.model,
           "modelFingerprint":proposal.model_sha256,"score":float(proposal.score),
           "prompts":{"points":[list(p) for p in prompts.points],
                      "box":list(prompts.box) if prompts.box is not None else None},
           "beforeSha256":digest(encoded(before)),"afterSha256":digest(encoded(after))}
    if len(encoded(value))>ISTE_AI_MAX_BYTES:raise ValueError("ISTE_AI_EVIDENCE_LIMIT")
    return value


def rebuild_iste(value,before,identity,categories,claims,policy_sha,*,checkpoint=lambda:None):
    """Replay raw AI evidence without trusting a caller-supplied after state."""
    from .segmentation import Proposal,Prompts
    from .cv2d_geometry import iste_region_candidate
    if not isinstance(value,dict) or len(encoded(value))>ISTE_AI_MAX_BYTES:
        raise ValueError("ISTE_AI_EVIDENCE_LIMIT")
    try:
        raw=value["rawObject"]; prompt=value["prompts"]
        proposal=Proposal(identity,raw["id"],raw["categoryId"],raw["maskRle"]["counts"],
                          value["engine"],value["modelFingerprint"],value["score"])
        prompts=Prompts(tuple(tuple(p) for p in prompt["points"]),
                        tuple(prompt["box"]) if prompt["box"] is not None else None)
        protected=value["protectedIds"]
        if (value["policySha256"]!=policy_sha or
                value["beforeSha256"]!=digest(encoded(before)) or
                raw!=proposal.object() or not isinstance(protected,list)):
            raise ValueError("ISTE_AI_EVIDENCE_MISMATCH")
        result=iste_region_candidate(before,proposal.object(),identity.width,identity.height,
                  categories,claims,set(protected),value["mode"],proposal=proposal,prompts=prompts,
                  expected_image=identity,checkpoint=checkpoint,preview=False)["objects"]
        expected=prepare_iste(proposal,prompts,value["mode"],protected,policy_sha,before,result)
    except (KeyError,TypeError,IndexError) as exc:
        raise ValueError("ISTE_AI_EVIDENCE_FIELDS") from exc
    if encoded(value)!=encoded(expected):raise ValueError("ISTE_AI_EVIDENCE_MISMATCH")
    return proposal,prompts,result


def replay_iste(value,before,after,identity,categories,claims,policy_sha,*,checkpoint=lambda:None):
    """Rebuild using the same bounded canonical planner; exact confirmed bytes required."""
    proposal,prompts,result=rebuild_iste(value,before,identity,categories,claims,policy_sha,
                                       checkpoint=checkpoint)
    if encoded(result)!=encoded(after):
        raise ValueError("ISTE_AI_REPLAY_MISMATCH")
    return proposal,prompts


def iste_intent_claims(before,after,claims,proposal,prompts):
    """Existing intent vocabulary; altered donors and mixed prompts stay UNKNOWN."""
    old={o["id"]:o for o in before}
    unknown={"intent":"UNKNOWN","sourceTool":"UNKNOWN"}
    out={o["id"]:dict(claims.get(o["id"],unknown)) if old.get(o["id"])==o
         else dict(unknown) for o in after}
    if prompts.box is not None and not prompts.points:tool="AI_BOX"
    elif prompts.box is None and prompts.points and all(p[2]==1 for p in prompts.points):tool="AI_POS"
    elif prompts.box is None and prompts.points and all(p[2]==0 for p in prompts.points):tool="AI_NEG"
    else:tool="UNKNOWN"
    out[proposal.proposal_id]={"intent":"REGION_CONTOUR" if tool!="UNKNOWN" else "UNKNOWN","sourceTool":tool}
    return out


def _verify_iste_record(db,evidence,original,*,checkpoint=lambda:None):
    """Historical replay is integrity verification, not current policy approval."""
    from .segmentation import ImageIdentity
    from .semantic_binding import revision_binding,snapshot_for
    value=evidence.get("iste")
    if not isinstance(value,dict):raise ValueError("ISTE_AI_EVIDENCE_FIELDS")
    identifier=evidence["assetId"];revision=evidence["acceptedRevision"]
    if evidence["inputRevision"]!=revision-1:raise ValueError("ISTE_AI_REVISION")
    prior=db.execute("SELECT objects_json FROM annotation_revisions WHERE asset_id=? AND revision=?",
                     (identifier,revision-1)).fetchone()
    asset=db.execute("SELECT canonical_sha,width,height FROM assets WHERE id=?",(identifier,)).fetchone()
    intent=db.execute("SELECT payload,payload_sha FROM geometry_intent_evidence WHERE asset_id=? AND revision=?",
                      (identifier,revision-1)).fetchone()
    task=db.execute("SELECT policies,policies_sha FROM cv2d_revision_drafts WHERE asset_id=? AND revision=?",
                    (identifier,revision)).fetchone()
    pin=revision_binding(db,identifier,revision)
    if prior is None or asset is None or intent is None or task is None or pin is None:
        raise ValueError("ISTE_AI_HISTORICAL_CONTEXT")
    if digest(intent["payload"])!=intent["payload_sha"] or digest(task["policies"])!=task["policies_sha"]:
        raise ValueError("ISTE_AI_HISTORICAL_CHECKSUM")
    before=json.loads(prior["objects_json"]);after=json.loads(original["objects_json"])
    prior_intent=json.loads(intent["payload"])
    claims=prior_intent["objects"]
    if (prior_intent["annotationRevision"]!=revision-1 or prior_intent["imageId"]!=identifier
            or prior_intent["imageSha256"]!=asset["canonical_sha"]
            or set(claims)!={o["id"] for o in before}
            or any(claims[o["id"]]["canonicalObjectSha256"]!=digest(encoded(o)) for o in before)):
        raise ValueError("ISTE_AI_HISTORICAL_INTENT")
    policies=json.loads(task["policies"])
    sha=value["policySha256"]
    policy=policies.get(sha)
    if (not isinstance(policy,dict) or len(policies)!=1 or digest(encoded(policy))!=sha
            or policy.get("taskProfile")!="SEMANTIC_SEGMENTATION"
            or policy.get("semanticPolicy")!="UNION_REJECT_IGNORE_V1"
            or policy.get("taxonomySha256")!=pin["sha"]):
        raise ValueError("ISTE_AI_HISTORICAL_POLICY")
    identity=ImageIdentity(identifier,asset["canonical_sha"],revision-1,asset["width"],asset["height"])
    if prior_intent["taxonomySha256"]!=pin["sha"]:
        raise ValueError("ISTE_AI_HISTORICAL_TAXONOMY")
    codes={row["category_code"] for row in policy["classes"]}
    categories={row["categoryId"]:row["name"] for row in snapshot_for(db,pin)["categories"]
                if row["code"] in codes}
    prior_claims={key:{"intent":entry["intent"],"sourceTool":entry["sourceTool"]}
                  for key,entry in claims.items()}
    proposal,prompts=replay_iste(value,before,after,identity,categories,prior_claims,sha,checkpoint=checkpoint)
    # Geometry replay alone does not establish that the saved Intent describes
    # the same operation. Verify the accepted revision's sidecar independently
    # of its self-reported checksum, on both read and restore.
    from .cv2d_task_policy import MAX_BYTES
    accepted_intent=db.execute("""SELECT payload,payload_sha FROM geometry_intent_evidence
        WHERE asset_id=? AND revision=? AND typeof(payload)='blob'
        AND length(payload) BETWEEN 1 AND ?""",(identifier,revision,MAX_BYTES)).fetchone()
    if accepted_intent is None or digest(accepted_intent["payload"])!=accepted_intent["payload_sha"]:
        raise ValueError("ISTE_AI_ACCEPTED_INTENT_CHECKSUM")
    accepted=json.loads(accepted_intent["payload"])
    expected_claims=iste_intent_claims(before,after,prior_claims,proposal,prompts)
    expected_entries={o["id"]:dict(expected_claims[o["id"]],
                                    canonicalObjectSha256=digest(encoded(o))) for o in after}
    if (encoded(accepted)!=accepted_intent["payload"]
            or accepted.get("annotationRevision")!=revision
            or accepted.get("imageId")!=identifier
            or accepted.get("imageSha256")!=identity.sha256
            or accepted.get("taxonomySha256")!=pin["sha"]
            or accepted.get("policySha256s")!=[sha]
            or accepted.get("objects")!=expected_entries):
        raise ValueError("ISTE_AI_ACCEPTED_INTENT_MISMATCH")
    if (proposal.proposal_id!=evidence["proposalId"] or proposal.image.sha256!=evidence["canonicalSha256"]
            or proposal.model!=evidence["engine"] or proposal.model_sha256!=evidence["modelFingerprint"]
            or proposal.score!=evidence["proposalScore"] or value["prompts"]!=evidence["prompts"]
            or evidence.get("humanAccepted") is not True):
        raise ValueError("ISTE_AI_OUTER_EVIDENCE")
