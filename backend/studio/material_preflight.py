"""Read-only complete profile qualification; confirmation binds exact current results."""
import json
from .images import digest
from .augmentation import apply
from .material_contract import require_output,validate_output
from .augmentation_dedup import Family,is_photometric
from .rotation_augmentation import UnsafeRotation,MAX_ENCODED_BYTES,preview_thumbnails

def token(report):
    return digest(json.dumps(report,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8"))

def inspect(db,asset,revision,objects,plan,labels,checkpoint=lambda:None,*,render_candidate=None):
    render_candidate=render_candidate or apply
    family=Family(db,asset,checkpoint=checkpoint)
    rows=[];sample=None;used=0
    for i,params in enumerate(plan["entries"]):
        checkpoint()
        row={"index":i,"parameters":params}
        try:
            png,changed,w,h,recipe=render_candidate(asset["canonical_blob"],objects,"ROTATE_AFFINE",params,labels)
        except UnsafeRotation as exc:
            row.update(status="UNSAFE",reason=str(exc));rows.append(row);continue
        require_output(db,asset,w,h)
        changed=validate_output(png,changed,w,h,labels)
        key=family.key(changed,w,h)
        row.update(geometryFingerprint=key,imageSha256=digest(png))
        geometry_match=key in family.by_geometry
        if family.duplicate(key,photometric=is_photometric("ROTATE_AFFINE",params),source_aware="sourceAware" in recipe,png=png,w=w,h=h):
            row.update(status="DUPLICATE");rows.append(row);continue
        raw=json.dumps(changed,allow_nan=False).encode("utf-8")
        recipe_raw=json.dumps(recipe,sort_keys=True,allow_nan=False).encode("utf-8")
        used+=len(png)+len(raw)+len(recipe_raw)
        if used>MAX_ENCODED_BYTES:raise ValueError("Encoded preflight budget exceeded")
        row.update(status="ADMITTED",geometryDuplicate=geometry_match,nearDuplicate=family.near(changed,w,h),
                   coverageReviewRequired=bool(recipe.get("coverageReviewRequired")),
                   sourceWindowCorners=recipe.get("sourceWindowCorners"),sourceAware=recipe.get("sourceAware"),
                   visibility=[x["visibilityReport"] for x in recipe.get("photometricSteps",[]) if "visibilityReport" in x])
        family.remember_transient(key,"candidate-"+str(i),w,h,png,changed)
        rows.append(row)
        if sample is None:
            raw,overlay=preview_thumbnails(png,changed,w,h)
            sample={"parameters":params,"size":[w,h],"image":raw,"overlay":overlay,"geometryChanges":recipe["geometryChanges"]}
    report={"policy":"MATERIAL_PROFILE_PREFLIGHT_V1","assetId":asset["id"],"revision":revision,"sourceSha256":asset["canonical_sha"],
            "profile":plan["profile"],"step":plan["step"],"entries":rows,
            "planned":len(rows),"admitted":sum(r["status"]=="ADMITTED" for r in rows),
            "duplicates":sum(r["status"]=="DUPLICATE" for r in rows),"unsafe":sum(r["status"]=="UNSAFE" for r in rows),
            "reviewWarnings":sum(r.get("coverageReviewRequired") or r.get("nearDuplicate",{}).get("status")=="NEAR_DUPLICATE" or any(v["status"]!="NO_WARNING" for v in r.get("visibility",[])) for r in rows)}
    return report,token(report),sample
