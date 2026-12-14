"""Revision-bound SARA coverage and edit review; not ground-truth certification."""
import json
import numpy as np
from pycocotools import mask as cm
from .geometry import coco_stats
from .rotation_augmentation import nearest_map, MAX_PIXELS
from .sara import matrices
from . import typed_attributes

def new_area(recipe):
    ctx=recipe["sourceAware"]
    w,h=ctx["targetSize"]
    if w*h>MAX_PIXELS or min(w,h)<1:
        raise ValueError("SARA review size limit")
    _,inv,_,_,_=matrices(ctx,recipe["parameters"]["degrees"])
    # Pixel centers not present in the base crop, not an object/ground-truth mask.
    return np.ascontiguousarray(nearest_map(w,h,w,h,inv)==w*h,dtype=np.uint8)

def edit_report(initial,current,w,h,initial_attrs=None,current_attrs=None):
    """Conservative engineering review trigger, not a scientific tolerance."""
    by_id={o["id"]:o for o in current}
    changes=[]
    for obj in sorted(initial,key=lambda o:o["id"]):
        key=obj["id"]
        other=by_id.get(key)
        if other is None or other["categoryId"]!=obj["categoryId"]:
            raise ValueError("SARA_INHERITED_INSTANCE_LOSS")
        a,b=(coco_stats(o,w,h)["rle"] for o in (obj,other))
        iou=float(cm.iou([a],[b],[0])[0,0])
        aa,bb=int(cm.area(a)),int(cm.area(b))
        ratio=bb/aa
        inherited=(initial_attrs or {}).get("instances",{}).get(key,{})
        now=(current_attrs or {}).get("instances",{}).get(key,{})
        changed=sorted(k for k,v in inherited.items() if k not in now or type(now[k]) is not type(v) or now[k]!=v)
        # Any changed explicitly inherited attribute, or large geometry change.
        if iou<.8 or not .7<=ratio<=1.3 or changed:
            changes.append({"instanceId":key,"maskIoU":round(iou,6),"areaRatio":round(ratio,6),
                            "changedInheritedAttributes":changed})
    return {"policy":"SARA_EDIT_REVIEW_V1","changes":changes}

def local_report(db,asset,revision,objects):
    initial=db.execute("SELECT objects_json FROM annotation_revisions WHERE asset_id=? AND revision=1",(asset["id"],)).fetchone()
    if initial is None:raise ValueError("SARA_INITIAL_REVISION_MISSING")
    return edit_report(json.loads(initial[0]),objects,asset["width"],asset["height"],
                       typed_attributes.read(db,asset["id"],1),typed_attributes.read(db,asset["id"],revision))

def evidence(report,reason):
    if not report["changes"]:
        return None
    if not isinstance(reason,str) or not 1<=len(reason.strip())<=1000:
        raise ValueError("SARA_EDIT_REVIEW_REQUIRED: explain substantial mask or invariant attribute changes")
    return {"report":report,"reason":reason.strip()}

def record(db,identifier,revision,value):
    if value is None:return
    db.execute("""CREATE TABLE IF NOT EXISTS sara_edit_reviews(
        asset_id TEXT NOT NULL, revision INTEGER NOT NULL, evidence TEXT NOT NULL,
        PRIMARY KEY(asset_id,revision), FOREIGN KEY(asset_id,revision)
        REFERENCES annotation_revisions(asset_id,revision))""")
    for action in ("UPDATE","DELETE"):
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS sara_edit_reviews_no_{action.lower()}
          BEFORE {action} ON sara_edit_reviews BEGIN SELECT RAISE(ABORT,'Immutable SARA edit review'); END""")
    db.execute("INSERT INTO sara_edit_reviews VALUES (?,?,?)",(identifier,revision,json.dumps(value,sort_keys=True,allow_nan=False)))

def read(db,identifier,revision):
    exists=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sara_edit_reviews'").fetchone()
    row=db.execute("SELECT evidence FROM sara_edit_reviews WHERE asset_id=? AND revision=?",(identifier,revision)).fetchone() if exists else None
    return json.loads(row[0]) if row else None

def inherited_from_parent(snapshot,instances,attributes):
    out={}
    for obj in instances:
        key,category=obj["instanceId"],obj["categoryId"]
        old=attributes.get("instances",{}).get(key,{})
        vals={d["attributeId"]:old[d["attributeId"]] for d in typed_attributes.applicable(snapshot,"INSTANCE",[category])
              if d.get("augmentationPolicy","REVIEW")=="INHERIT" and d["attributeId"] in old}
        if vals:out[key]=vals
    return {"instances":out}

def validate_evidence(report,value):
    from .source_preparation import same_json
    expected=evidence(report,value.get("reason") if isinstance(value,dict) else None)
    if not same_json(expected,value):
        raise ValueError("SARA_EDIT_REVIEW_MISMATCH")
