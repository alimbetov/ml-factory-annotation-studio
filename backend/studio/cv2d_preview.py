"""Read-only, task-aware QC for the exact current saved draft.

Candidate visualizations only; canonical geometry and training authorization
are never changed. The existing worker owns cancellation/publication.
"""
import io
import numpy as np
from PIL import Image,ImageDraw
from .db import transaction
from .project_taxonomy import TaxonomyAuthority,parse_snapshot
from .cv2d_revision_draft import _scope,_context,_policy_bundle,_current_draft
from .cv2d_policy_authority import verify_pins
from .cv2d_task_policy import build_evidence_set
from .cv2d_geometry import aabb_views,oriented_box,semantic_mask
from .training_class_mapping import json_object,require


def preview_tasks(studio,session,authority,identifier,number,claims,*,checkpoint=lambda:None):
    _scope(studio,session,authority)
    checkpoint()
    d,t=TaxonomyAuthority(authority).current(session)
    bundle,frozen=_policy_bundle(claims)
    with transaction(authority.db) as db:
        verify_pins(db,session.project_id,d.sha256,bundle,current=True)
    with transaction(studio.db_path) as db:
        asset,rev,_=_context(studio,db,session,authority,identifier,number,d,t)
        checkpoint()
        _,results=build_evidence_set(d,t,rev,frozen,checkpoint=checkpoint)
        png=asset["canonical_blob"]
    reports=[]
    # All previews derive from one exact read snapshot and one evidence set.
    for raw,sha,facts in frozen:
        checkpoint()
        reports.append(_render(identifier,number,d,t,rev,png,json_object(raw),sha,facts,results[sha],checkpoint))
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
    with Image.open(io.BytesIO(png)) as original:
        view=original.convert("RGB")
    view.thumbnail((1024,768))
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
