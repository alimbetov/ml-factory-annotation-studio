"""Local immutable evidence of accepted AI suggestions, separate from wire geometry.

No retrospective guesses: old revisions and manual objects have no AI event.
Model fingerprint and score are adapter-reported, not independent accuracy evidence.
"""
from __future__ import annotations

import json
import math
from .db import utc_now
from .images import digest


def encoded(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode("utf-8")


def record(db, proposal, revision, accepted, prompts=None, *, roi=None, prompt_source=None, concept_prompt=None):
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
    raw=encoded(evidence)
    db.execute("INSERT INTO ai_acceptance_events VALUES (?,?,?,?,?)",
               (image.asset_id,revision,proposal.proposal_id,raw.decode("utf-8"),digest(raw)))


def read(db, identifier, revision):
    row=db.execute("SELECT objects_json FROM annotation_revisions WHERE asset_id=? AND revision=?",
                   (identifier,revision)).fetchone()
    if row is None:
        if revision==0: return []
        raise ValueError("Unknown annotation revision")
    current={o["id"]:o for o in json.loads(row["objects_json"])}
    result=[]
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
        obj=current.get(event["proposal_id"])
        result.append(dict(evidence,presentInRevision=obj is not None,
                           matchesAcceptedObject=obj is not None and
                           digest(encoded(obj))==evidence["acceptedObjectSha256"]))
    return result
