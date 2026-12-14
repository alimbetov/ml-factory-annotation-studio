"""MOCK SARA v8 exchange: authority replay from an already accepted base receipt."""
import io
import json
import zipfile
from .db import transaction, latest_revision
from .images import digest, import_image
from .source_preparation import collect, same_json
from .geometry import coco_stats, validate_objects
from .preparation import Recipe
from .standardization import render_strict
from .sara import POLICY, apply_roi

FORMAT = "MLF_MOCK_SEMANTIC_SUBMISSION_8"
ORIGIN_FORMAT = {"SERVER_IMAGE":"MLF_MOCK_SEMANTIC_SUBMISSION_7",
                 "SERVER_VIDEO":"MLF_MOCK_SEMANTIC_SUBMISSION_4",
                 "LOCAL_IMAGE":"MLF_MOCK_SEMANTIC_SUBMISSION_5",
                 "LOCAL_VIDEO":"MLF_MOCK_SEMANTIC_SUBMISSION_6"}

def require(condition, message):
    if not condition:
        raise ValueError(message)

def collect_exchange(db,asset,*,strict=False):
    """Freeze exact local lineage and base receipt identity; no fabricated receipt."""
    if asset["kind"]!="AUGMENTED_IMAGE":
        if strict and asset["operation"]=="PREPARE":
            from .standardization import require_prepared
            require_prepared(db,asset)
        root,prep=collect(db,asset)
        return root,prep,None
    from .augmentation_replay import verify
    from .mock_submission import geometry_wire
    require(asset["operation"]=="ROTATE_AFFINE","SARA_EXCHANGE_ONLY")
    verify(db,asset)
    recipe_row=db.execute("SELECT recipe_json FROM augmentation_recipes WHERE asset_id=?",(asset["id"],)).fetchone()
    recipe=json.loads(recipe_row[0])
    require("sourceAware" in recipe,"SARA_EXCHANGE_ONLY")
    parent=db.execute("SELECT * FROM assets WHERE id=? AND project_id=?",(asset["parent_id"],asset["project_id"])).fetchone()
    require(parent is not None,"SARA_BASE_MISSING")
    root,prep=collect(db,parent)
    require(prep is not None and len(prep["chain"])==1,"SARA_BASE_PREPARATION_REQUIRED")
    exists=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='semantic_outbox'").fetchone()
    accepted=db.execute("""SELECT id,receipt,archive_sha FROM semantic_outbox
        WHERE asset_id=? AND revision=? AND state='ACCEPTED'""",
        (parent["id"],asset["parent_revision"])).fetchone() if exists else None
    require(accepted is not None and accepted["receipt"],"SARA_BASE_RECEIPT_REQUIRED: submit approved ROI first")
    receipt=json.loads(accepted["receipt"])
    require(receipt["status"]=="MOCK_ACCEPTED" and receipt["assetId"]==parent["id"]
            and receipt["revision"]==asset["parent_revision"] and receipt["operationId"]==accepted["id"]
            and receipt["archiveSha256"]==accepted["archive_sha"],"SARA_BASE_RECEIPT_MISMATCH")
    initial=db.execute("SELECT objects_json FROM annotation_revisions WHERE asset_id=? AND revision=1",(asset["id"],)).fetchone()
    latest=latest_revision(db,asset["id"])
    require(initial is not None and latest is not None and latest["status"]=="APPROVED"
            and latest["actor"]=="mock-local-reviewer-sara-coverage","SARA_COVERAGE_REVIEW_REQUIRED")
    evidence={"baseOperationId":accepted["id"],"baseReceiptId":receipt["receiptId"],
              "baseArchiveSha256":accepted["archive_sha"],"baseImageId":parent["id"],
              "baseRevision":asset["parent_revision"],"recipe":recipe,"coverageConfirmed":True,
              "generatedInstances":[{"instanceId":o["id"],"categoryId":o["categoryId"],"iscrowd":0,
                                     "geometry":geometry_wire(o)} for o in json.loads(initial[0])]}
    from .sara_review import read,local_report,validate_evidence
    edit=read(db,asset["id"],latest["revision"])
    validate_evidence(local_report(db,asset,latest["revision"],json.loads(latest["objects_json"])),edit)
    if edit is not None:evidence["editReview"]=edit
    return root,prep,evidence

def validate_exchange(evidence, *, session,authority,original,preparation,image,meta,
                      pixels,objects,snapshot,labels):
    """Do not trust sender's base image, geometry, recipe or checksums independently."""
    from .mock_submission import validate, geometry_local, ID, MAX_PACKAGE
    from .project_augmentation_policy import check_candidate
    require(isinstance(evidence,dict) and set(evidence)-{"editReview"}=={"baseOperationId","baseReceiptId","baseArchiveSha256",
        "baseImageId","baseRevision","recipe","coverageConfirmed","generatedInstances"} and
        evidence["coverageConfirmed"] is True and type(evidence["baseRevision"]) is int
        and evidence["baseRevision"]>0 and all(isinstance(evidence[k],str) and ID.fullmatch(evidence[k])
        for k in ("baseOperationId","baseReceiptId","baseImageId")),"Invalid SARA envelope")
    require(image["imageId"]!=evidence["baseImageId"],"SARA child identity must differ from base")
    with transaction(authority.db) as db:
        exists=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='semantic_mock_receipts'").fetchone()
        row=db.execute("""SELECT receipt,archive_sha,manifest_sha,length(archive) AS n FROM semantic_mock_receipts
            WHERE project=? AND user_id=? AND operation_id=?""",(session.project_id,session.user_id,evidence["baseOperationId"])).fetchone() if exists else None
        require(row is not None and 0<row["n"]<=MAX_PACKAGE,"SARA_BASE_RECEIPT_REQUIRED")
        receipt=json.loads(row["receipt"])
        require(receipt["status"]=="MOCK_ACCEPTED" and receipt["projectId"]==session.project_id
                and receipt["userId"]==session.user_id and receipt["operationId"]==evidence["baseOperationId"]
                and receipt["receiptId"]==evidence["baseReceiptId"] and receipt["assetId"]==evidence["baseImageId"]
                and receipt["revision"]==evidence["baseRevision"] and receipt["archiveSha256"]==row["archive_sha"]==evidence["baseArchiveSha256"]
                and receipt["manifestDigest"]==row["manifest_sha"],"SARA_BASE_RECEIPT_MISMATCH")
        raw=db.execute("SELECT archive FROM semantic_mock_receipts WHERE project=? AND user_id=? AND operation_id=?",
                       (session.project_id,session.user_id,evidence["baseOperationId"])).fetchone()[0]
    require(digest(raw)==evidence["baseArchiveSha256"],"SARA base archive checksum mismatch")
    # Disallow recursive SARA parents before recursive validation.
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        base_meta=json.loads(z.read("metadata.json"))
        require(base_meta["format"] in ORIGIN_FORMAT.values(),"SARA parent must be a canonical submission")
        base_png=z.read("images/canonical.png")
    base=validate(raw,session,authority)
    require(base["assetId"]==evidence["baseImageId"] and base["revision"]==evidence["baseRevision"]
            and base["manifestDigest"]==receipt["manifestDigest"]
            and base["sourceId"]==meta["sourceId"] and base["sourceVersion"]==meta["sourceVersion"]
            and base["sourceSha256"]==meta["sourceSha256"] and base["taskId"]==meta["taskId"]
            and base["sourceOrigin"]==meta["sourceOrigin"] and base["groupId"]==meta["groupId"]
            and base["taxonomySha256"]==meta["taxonomySha256"] and same_json(base["videoFrame"],meta.get("videoFrame"))
            and same_json(base["preparation"],preparation),"SARA base receipt context mismatch")
    require(isinstance(preparation,dict) and len(preparation["chain"])==1,"SARA direct preparation required")
    edge=preparation["chain"][0]
    require(edge["imageId"]==base["assetId"],"SARA base preparation identity mismatch")
    canonical=import_image(original)
    roi_recipe=Recipe(**edge["metadata"]["recipe"])
    prepared,size,prepared_meta=render_strict(canonical["canonical"],roi_recipe)
    require(prepared==base_png and same_json(prepared_meta,edge["metadata"]),"SARA base source replay mismatch")
    x,y,w,h=roi_recipe.crop
    require(size==(w,h)==(image["width"],image["height"]),"SARA output dimensions mismatch")
    ctx={"policy":POLICY,"sourceAssetId":preparation["rootImageId"],
         "sourceCanonicalSha256":canonical["canonicalSha256"],"sourceSha256":meta["sourceSha256"],
         "sourceSize":[canonical["width"],canonical["height"]],"baseAssetId":base["assetId"],
         "baseCanonicalSha256":digest(base_png),"roi":[x,y,w,h],"targetSize":[w,h],
         "scale":1,"center":[x+w/2,y+h/2]}
    recipe=evidence["recipe"]
    require(isinstance(recipe,dict) and isinstance(recipe.get("parameters"),dict),"Invalid SARA recipe")
    params=recipe["parameters"]
    check_candidate(True,snapshot.get("augmentationPolicy"),w,h,params,creation=True)
    parent=validate_objects([geometry_local(o) for o in base["instances"]],w,h,labels)
    result,generated,gw,gh,actual=apply_roi(ctx,canonical["canonical"],base_png,parent,params,labels)
    require(result==pixels and (gw,gh)==(w,h) and same_json(actual,recipe),"SARA independent source/recipe replay mismatch")
    require(isinstance(evidence["generatedInstances"],list),"SARA generated instances missing")
    initial=validate_objects([geometry_local(o) for o in evidence["generatedInstances"]],w,h,labels)
    def raster_identity(items):
        return {o["id"]:(o["categoryId"],coco_stats(o,w,h)["rle"]) for o in items}
    require(raster_identity(initial)==raster_identity(generated),"SARA generated mask mismatch")
    final={o["id"]:o["categoryId"] for o in objects}
    require(all(final.get(o["id"])==o["categoryId"] for o in generated),"SARA inherited instance lost or relabeled")
    from .sara_review import edit_report,inherited_from_parent,validate_evidence
    inherited=inherited_from_parent(snapshot,base["instances"],base["attributes"])
    report=edit_report(generated,objects,w,h,inherited,meta.get("attributes",{}))
    validate_evidence(report,evidence.get("editReview"))
