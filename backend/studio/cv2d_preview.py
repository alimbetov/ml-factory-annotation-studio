"""Read-only, task-aware QC for the exact current saved draft.

Candidate visualizations only; canonical geometry and training authorization
are never changed. The existing worker owns cancellation/publication.
"""
import io
import numpy as np
from PIL import Image,ImageDraw
from .db import transaction
from .project_taxonomy import TaxonomyAuthority,parse_snapshot
from .cv2d_revision_draft import _scope,_context,_policy_bundle,_current_draft,_read_intent_candidate
from .cv2d_policy_authority import verify_pins
from .cv2d_task_policy import build_evidence_set,_intent_profile_checks
from .cv2d_geometry import aabb_views,oriented_box,semantic_mask
from .training_class_mapping import json_object,require


def preview_tasks(studio,session,authority,identifier,number,claims,*,checkpoint=lambda:None,
                  preview_intent=False):
    _scope(studio,session,authority)
    checkpoint()
    d,t=TaxonomyAuthority(authority).current(session)
    bundle,frozen=_policy_bundle(claims)
    with transaction(authority.db) as db:
        pins=verify_pins(db,session.project_id,d.sha256,bundle,current=True)
    with transaction(studio.db_path) as db:
        asset,rev,_=_context(studio,db,session,authority,identifier,number,d,t)
        checkpoint()
        _,results=build_evidence_set(d,t,rev,frozen,checkpoint=checkpoint)
        png=asset["canonical_blob"]
        version=db.execute("PRAGMA user_version").fetchone()[0]
        intent_checks=None
        if version in (8,9) or preview_intent:
            saved={}
            if version in (8,9):
                row=db.execute("SELECT 1 FROM geometry_intent_evidence WHERE asset_id=? AND revision=?",
                               (identifier,number)).fetchone()
                if row:
                    saved=_read_intent_candidate(studio,db,session,authority,identifier,number,
                                                 current=False)["objects"]
                else:
                    require(not db.execute("SELECT 1 FROM geometry_intent_evidence WHERE asset_id=? LIMIT 1",
                                           (identifier,)).fetchone(),"GEOMETRY_INTENT_EVIDENCE_MISSING")
            # New task facts do not establish origin or pixel truth.
            intent={o["id"]:saved.get(o["id"],{"intent":"UNKNOWN","sourceTool":"UNKNOWN"})
                    for o in rev["objects"]}
            intent_checks=_intent_profile_checks(pins,intent)
    reports=[]
    # All previews derive from one exact read snapshot and one evidence set.
    for raw,sha,facts in frozen:
        checkpoint()
        report=_render(identifier,number,d,t,rev,png,json_object(raw),sha,facts,results[sha],checkpoint)
        if intent_checks is not None:
            report["geometryIntentCheck"]=intent_checks[sha]
            report["submissionAdmitted"]=False
        reports.append(report)
    checkpoint()
    with transaction(authority.db) as db:
        verify_pins(db,session.project_id,d.sha256,bundle,current=True)
    require(TaxonomyAuthority(authority).current(session)==(d,t),"CV2D_TAXONOMY_CHANGED_DURING_PREVIEW")
    # Rendering can outlive its original read transaction. Never publish a
    # candidate report for a revision superseded during that interval.
    _scope(studio,session,authority)
    with transaction(studio.db_path) as db:
        _current_draft(studio,db,session,identifier,number)
    return reports


def preview_task(studio,session,authority,identifier,number,claims,*,checkpoint=lambda:None):
    require(len(claims)==1,"CV2D_PREVIEW_SINGLE_POLICY")
    return preview_tasks(studio,session,authority,identifier,number,claims,checkpoint=checkpoint)[0]


def _render(identifier,number,d,t,rev,png,policy,sha,facts,result,checkpoint):
    checkpoint()
    # Bound explicit full-frame decode/resize buffers; native decoder
    # scratch and total RSS still require measurement.
    pixels=rev["width"]*rev["height"]
    require(0<pixels<=60_000_000,"CV2D_INVALID_DIMENSIONS")
    require(8*pixels+16*1024*1024<=512*1024*1024,"CV2D_PREVIEW_BUFFER_BUDGET")
    with Image.open(io.BytesIO(png)) as original:
        require(original.size==(rev["width"],rev["height"]),"CV2D_PREVIEW_IMAGE_DIMENSIONS")
        original.thumbnail((1024,768))
        view=original.convert("RGB")
    sx,sy=view.width/rev["width"],view.height/rev["height"]
    profile=policy["taskProfile"]
    rows=parse_snapshot(d,t)["categories"]
    selected={c["category_code"] for c in policy["classes"]}
    indices={c["categoryId"]:i+1 for i,c in enumerate(sorted(
        (c for c in rows if c["code"] in selected),key=lambda x:x["code"]))}
    boxes=[]
    if profile in ("OBJECT_DETECTION","ORIENTED_BOUNDING_BOX"):
        draw=ImageDraw.Draw(view)
        for obj in rev["objects"]:
            checkpoint()
            if profile=="OBJECT_DETECTION":
                box=aabb_views(obj,rev["width"],rev["height"],indices)
                x1,y1,x2,y2=box["torchvisionXYXY"]
                points=[(x1,y1),(x2,y1),(x2,y2),(x1,y2)]
            else:
                box=oriented_box(obj,rev["width"],rev["height"],indices,checkpoint=checkpoint)
                points=box["cornersXY"]
            boxes.append({"objectId":obj["id"],"geometry":box})
            xy=[(x*sx,y*sy) for x,y in points]
            draw.line(xy+[xy[0]],fill=(255,220,0),width=2)
    elif profile=="SEMANTIC_SEGMENTATION" and result["status"]=="CANDIDATE_READY":
        mask,stats=semantic_mask(rev["objects"],rev["width"],rev["height"],indices,
                    background_confirmed=facts["pixelCoverage"]=="WHOLE_DOMAIN",checkpoint=checkpoint)
        small=np.asarray(Image.fromarray(mask).resize(view.size,resample=Image.Resampling.NEAREST))
        rgb=np.asarray(view).copy()
        legend=[]
        for idx in np.unique(small):
            checkpoint()
            if idx==0:
                color=np.array([50,50,50]);label="BACKGROUND"
            elif idx==stats["ignoreIndex"]:
                color=np.array([160,160,160]);label="IGNORE"
            else:
                color=np.array([(int(idx)*97)%256,(int(idx)*173)%256,(int(idx)*53)%256])
                label=next(key for key,value in indices.items() if value==idx)
            region=small==idx
            rgb[region]=(0.45*rgb[region]+0.55*color).astype(np.uint8)
            legend.append({"index":int(idx),"label":label,"rgb":color.tolist()})
        view=Image.fromarray(rgb)
        result=dict(result,previewLegend=legend)
    out=io.BytesIO();view.save(out,format="PNG")
    checkpoint()
    return {"assetId":identifier,"revision":number,"policySha256":sha,"taskProfile":profile,
            "domain":policy["domain"],"result":result,"boxes":boxes,"image":out.getvalue()}


def derived_background_confirmed(studio,session,authority,identifier,number,objects,intent,indices,snapshot,*,return_proof=False):
    """Reuse exact saved task evidence only for an unambiguous full-class domain.

    Dirty drafts, historical/unpublished policies, partial/ambiguous coverage
    never supply background. A missing or stale authority fails closed.
    """
    from .cv2d_revision_draft import _task_evidence_row,_intent_payload_row
    from .cv2d_task_policy import verify_evidence_set,verify_geometry_intent
    from .training_class_mapping import canonical
    if session is None or authority is None or number<=0:return False
    if any(intent.get(o["id"],{}).get("intent")!="REGION_CONTOUR" for o in objects):return False
    d,t=TaxonomyAuthority(authority).current(session)
    if parse_snapshot(d,t)!=snapshot:return False
    with transaction(studio.db_path) as db:
        if db.execute("PRAGMA user_version").fetchone()[0] not in (8,9):return False
        if not db.execute("SELECT 1 FROM geometry_intent_evidence WHERE asset_id=? AND revision=?",
                          (identifier,number)).fetchone():return False
        _,rev,provenance=_context(studio,db,session,authority,identifier,number,d,t)
        if rev["objects"]!=objects:return False
        row=_task_evidence_row(db,identifier,number,provenance)
        bundle=json_object(row["policies"])
        candidates=[sha for sha,p in bundle.items() if p["taskProfile"]=="SEMANTIC_SEGMENTATION"]
        if len(candidates)!=1:return False
        sha=candidates[0]
        codes={c["code"] for c in snapshot["categories"] if c["categoryId"] in indices}
        if {c["category_code"] for c in bundle[sha]["classes"]}!=codes:return False
        if json_object(row["evidence"])["entries"][sha]["evidence"]["facts"]!={"pixelCoverage":"WHOLE_DOMAIN"}:
            return False
        with transaction(authority.db) as remote:
            authority.check_member(session,remote)
            pins=verify_pins(remote,session.project_id,d.sha256,row["policies"],current=True)
        results=verify_evidence_set(row["evidence"],row["evidence_sha"],d,t,rev,pins)
        record=_intent_payload_row(db,identifier,number)
        value=verify_geometry_intent(record["payload"],record["payload_sha"],d,t,rev,pins)
        claims={key:{"intent":entry["intent"],"sourceTool":entry["sourceTool"]}
                for key,entry in value["objects"].items()}
        if claims!=intent:return False
        if results[sha]["status"]!="CANDIDATE_READY":return False
        return (d.sha256,row["policies"]) if return_proof else True

def verify_derived_background_proof(session,authority,proof):
    """Recheck authority pins at publication; snapshot, not ongoing approval."""
    taxonomy_sha,bundle=proof
    with transaction(authority.db) as db:
        authority.check_member(session,db)
        verify_pins(db,session.project_id,taxonomy_sha,bundle,current=True)


def derived_authority_proof(session,authority,snapshot):
    """MOCK diagnostic snapshot identity, not review/training admission."""
    if session is None or authority is None:return None
    d,t=TaxonomyAuthority(authority).current(session)
    require(parse_snapshot(d,t)==snapshot,"CV2D_TAXONOMY_NOT_CURRENT")
    from .cv2d_policy_authority import list_current
    proof=d.sha256,tuple(sha for sha,_ in list_current(authority,session))
    verify_derived_authority_proof(session,authority,proof)
    return proof


def verify_derived_authority_proof(session,authority,proof):
    """Check current immutable version identities in one authority snapshot.

    Full policy bytes are validated during initial proof construction;
    polling only checks current identities, not arbitrary disk tampering.
    """
    with transaction(authority.db) as db:
        authority.check_member(session,db)
        current=TaxonomyAuthority.current_row(db,session.project_id)
        sha=current["sha"]
        ids=()
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cv2d_policy_current'").fetchone():
            ids=tuple(r[0] for r in db.execute("""SELECT v.sha FROM cv2d_policy_current c
                JOIN cv2d_policy_versions v ON v.project=c.project AND v.sha=c.sha
                WHERE c.project=? AND v.taxonomy_sha=? ORDER BY c.profile,c.domain""",
                (session.project_id,sha)))
        require((sha,ids)==proof,"CV2D_DERIVED_AUTHORITY_SUPERSEDED")
