"""Recompute generated revision 1 and image from the immutable approved parent.

Later human edits are valid separate revisions; never overwrite them.
Known additive advisory fields do not invalidate historical recipes.
"""
import json
from .images import digest,transpose_png
from .geometry import OPERATIONS,transform_objects
from .augmentation import apply,EXTRA_OPERATIONS
from .semantic_binding import labels_for
from .augmentation_lineage import require_current
from .material_contract import require_output,require_inherited_instances,validate_output

def _historical_matches(old,new):
    if isinstance(old,dict) and isinstance(new,dict):
        missing=set(new)-set(old)
        return missing<= {"visibilityReport","qualityGate","protectedSmallComponents","protectedSmallHoles"} and all(k in new and _historical_matches(v,new[k]) for k,v in old.items())
    if isinstance(old,list) and isinstance(new,list):
        return len(old)==len(new) and all(_historical_matches(a,b) for a,b in zip(old,new))
    return old==new

def verify(db,asset):
    require_current(db,asset)
    if asset["kind"]!="AUGMENTED_IMAGE":return
    require_output(db,asset,asset["width"],asset["height"])
    parent=db.execute("SELECT * FROM assets WHERE id=? AND project_id=?",(asset["parent_id"],asset["project_id"])).fetchone()
    if parent is None or digest(parent["canonical_blob"])!=parent["canonical_sha"]:raise ValueError("Augmentation replay parent checksum mismatch")
    rev=db.execute("SELECT status,objects_json FROM annotation_revisions WHERE asset_id=? AND revision=?",(parent["id"],asset["parent_revision"])).fetchone()
    if rev is None or rev["status"]!="APPROVED":raise ValueError("Augmentation replay parent revision missing")
    initial=db.execute("SELECT objects_json,actor,status FROM annotation_revisions WHERE asset_id=? AND revision=1",(asset["id"],)).fetchone()
    if initial is None or initial["actor"]!="augmentation" or initial["status"]!="DRAFT":raise ValueError("Augmentation replay initial revision missing")
    objects=json.loads(rev["objects_json"]);labels=labels_for(db,parent["id"]);op=asset["operation"]
    if op in OPERATIONS:
        changed,w,h=transform_objects(objects,parent["width"],parent["height"],op,labels)
        png=transpose_png(parent["canonical_blob"],OPERATIONS[op][1])
    elif op in EXTRA_OPERATIONS:
        row=db.execute("SELECT recipe_json FROM augmentation_recipes WHERE asset_id=?",(asset["id"],)).fetchone()
        if row is None:raise ValueError("Augmentation replay recipe missing")
        old=json.loads(row[0])
        if old.get("operation")!=op or old.get("inputSha256")!=parent["canonical_sha"] or old.get("outputSha256")!=asset["canonical_sha"]:raise ValueError("Augmentation replay recipe identity mismatch")
        if "sourceAware" in old:
            if op!="ROTATE_AFFINE":raise ValueError("Invalid SARA operation")
            from .sara import renderer
            png,changed,w,h,new=renderer(db,parent)(parent["canonical_blob"],objects,op,old["parameters"],labels)
            from .db import latest_revision
            latest=latest_revision(db,asset["id"])
            if latest["status"]=="APPROVED":
                if latest["actor"]!="mock-local-reviewer-sara-coverage":raise ValueError("SARA coverage approval missing")
                final=json.loads(latest["objects_json"])
                require_inherited_instances(db,asset,final)
                from .sara_review import local_report,read,validate_evidence
                validate_evidence(local_report(db,asset,latest["revision"],final),read(db,asset["id"],latest["revision"]))
        else:
            png,changed,w,h,new=apply(parent["canonical_blob"],objects,op,old["parameters"],labels)
        normalized=json.loads(json.dumps(new,allow_nan=False))
        if ("sourceAware" in old and old!=normalized) or ("sourceAware" not in old and not _historical_matches(old,normalized)):
            raise ValueError("Augmentation replay recipe mismatch")
    else:raise ValueError("Unknown augmentation operation")
    validate_output(png,changed,w,h,labels)
    stored=db.execute("SELECT canonical_blob FROM assets WHERE id=?",(asset["id"],)).fetchone()[0]
    if stored!=png:raise ValueError("Augmentation replay stored image mismatch")
    if (w,h)!=(asset["width"],asset["height"]) or digest(png)!=asset["canonical_sha"] or changed!=json.loads(initial["objects_json"]):
        raise ValueError("Augmentation replay image or initial geometry mismatch")
    return "Verified generated revision 1 against approved parent"
