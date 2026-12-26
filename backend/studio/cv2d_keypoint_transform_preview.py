"""Read-only HFLIP candidate built from one verified R9 source revision.

This is not an augmentation writer or a SARA lineage verifier. It cannot
publish, approve, or make a derivative eligible for training.
"""
from .authority_recovery import _directory
from .cv2d_keypoint_storage import _verify_fenced_scopes, _selected_pair, _verified_revision
from .cv2d_revision_draft import _context
from .cv2d_keypoints import LABELED, hflip_points_candidate, read_definition,orthogonal_xy
from .cv2d_keypoint_policy import _rectangle, _mask_bbox,allowed_transform_operations
from .db import transaction
from .geometry import OPERATIONS, transform_objects,validate_objects,coco_stats,mask_from_array
from .images import transpose_png
from .semantic_binding import labels_for
from .training_class_mapping import digest, json_object, require


def read_keypoint_hflip_preview(root, session, identifier, expected, expected_evidence_sha, *, for_augmentation=False,transform="HFLIP",crop=None):
    """Return a non-persistent candidate; source revision and pins are reverified."""
    root = _directory(root)
    _verify_fenced_scopes(root)
    with _selected_pair(root, session) as (studio, authority, descriptor, taxonomy):
        with transaction(studio.db_path) as db:
            asset, revision, provenance = _context(studio, db, session, authority, identifier,
                                                    expected, descriptor, taxonomy)
            require(type(for_augmentation) is bool,"KEYPOINT_HFLIP_PREVIEW_MODE")
            if for_augmentation:
                require(asset["kind"]=="CANONICAL_IMAGE","KEYPOINT_HFLIP_PARENT_UNSUPPORTED")
                require(not db.execute("SELECT 1 FROM assets WHERE parent_id=? AND parent_revision=? AND operation=?",
                                       (identifier,expected,transform)).fetchone(),"KEYPOINT_HFLIP_DUPLICATE")
            verified, pins, intent = _verified_revision(db, session, authority, identifier, revision,
                provenance, descriptor, taxonomy, expected_evidence_sha, for_editor=True)
            return transform_candidate(asset["canonical_blob"], revision, provenance,verified,expected_evidence_sha,
                                       labels_for(db,identifier),{k:json_object(v) for k,v in pins.items()},transform,crop)


def hflip_candidate(png, revision, provenance, verified, evidence_sha, labels):
    return transform_candidate(png,revision,provenance,verified,evidence_sha,labels,{},"HFLIP",None)


def transform_candidate(png,revision,provenance,verified,evidence_sha,labels,policies,transform,crop):
    """Exact image, geometry and landmarks under pinned explicit policy."""
    require(verified.get("isteAncestor") is None,
            "KEYPOINT_HFLIP_INTENT_UNSUPPORTED")
    require(not revision["attributes"]["material"] and not revision["attributes"]["instances"],
            "KEYPOINT_HFLIP_ATTRIBUTES_UNSUPPORTED")
    width, height = revision["width"], revision["height"]
    if transform!="HFLIP":
        require(transform in allowed_transform_operations(policies),"KEYPOINT_TRANSFORM_POLICY_REQUIRED")
    if transform=="CROP":
        import io
        from PIL import Image
        from pycocotools import mask as coco_mask
        require(type(crop) is list and len(crop)==4 and all(type(v) is int for v in crop),
                "KEYPOINT_CROP_BOUNDS")
        left,top,new_width,new_height=crop
        require(min(left,top)>=0 and min(new_width,new_height)>0 and left+new_width<=width
                and top+new_height<=height and (new_width,new_height)!=(width,height),"KEYPOINT_CROP_BOUNDS")
        roles={r["instanceId"]:r["regionRole"] for r in json_object(verified["evidence"])["landmarkContent"]["instances"]}
        geometry=[]
        for obj in revision["objects"]:
            # Point-only supports are continuous rectangles; true contours use exact cropped raster.
            if roles.get(obj["id"])=="BBOX_SUPPORT_ONLY":
                x,y,w,h=_rectangle(obj)
                x0,y0=max(x-left,0),max(y-top,0)
                x1,y1=min(x+w-left,new_width),min(y+h-top,new_height)
                require(x0<x1 and y0<y1,"KEYPOINT_CROP_OBJECT_REMOVED")
                changed=dict(obj,points=[[x0,y0],[x1,y0],[x1,y1],[x0,y1]])
            else:
                require(roles.get(obj["id"])=="TRUE_SEGMENTATION","KEYPOINT_CROP_UNSCOPED_OBJECT")
                mask=coco_mask.decode(coco_stats(obj,width,height)["rle"])[top:top+new_height,left:left+new_width]
                require(bool(mask.any()),"KEYPOINT_CROP_OBJECT_REMOVED")
                changed={"id":obj["id"],"categoryId":obj["categoryId"],"geometryType":"MASK",
                         "maskRle":mask_from_array(mask,new_width,new_height)}
            geometry.append(changed)
        geometry=validate_objects(geometry,new_width,new_height,labels)
        with Image.open(io.BytesIO(png)) as original:
            out=io.BytesIO();original.crop((left,top,left+new_width,top+new_height)).save(out,format="PNG")
            image=out.getvalue()
    else:
        require(crop is None and transform in OPERATIONS,"KEYPOINT_TRANSFORM_OPERATION")
        geometry,new_width,new_height=transform_objects(revision["objects"],width,height,transform,labels)
        image=transpose_png(png,OPERATIONS[transform][1])
    source = json_object(verified["evidence"])["landmarkContent"]
    context = verified["editorContext"]
    rows = []
    regions = {obj["id"]: obj for obj in geometry}
    for row in source["instances"]:
        definition = read_definition(context["definitions"][row["definitionSha256"]],
                                     row["definitionSha256"])
        if transform=="HFLIP":
            points=hflip_points_candidate(row["points"],definition,width,height)
        else:
            points=[]
            for point,slot in zip(row["points"],definition["slots"]):
                p=dict(point)
                if point["xy"] is not None:
                    if transform=="CROP":
                        x,y=point["xy"];x-=left;y-=top
                        if not (0<=x<=new_width-1 and 0<=y<=new_height-1):
                            require(not slot["required"],"KEYPOINT_CROP_REQUIRED_POINT")
                            p.update(state="NOT_LABELED",xy=None)
                        else:p["xy"]=[x,y]
                    else:p["xy"]=orthogonal_xy(point["xy"],width,height,transform)[0]
                points.append(p)
        require(row["instanceId"] in regions,"KEYPOINT_HFLIP_REGION_UNSUPPORTED")
        region=regions[row["instanceId"]]
        if row["regionRole"]=="TRUE_SEGMENTATION":
            require("geometryIntentSha256" in verified,"KEYPOINT_HFLIP_REGION_UNSUPPORTED")
            x,y,w,h=_mask_bbox(region,new_width,new_height)
        else:
            require(row["regionRole"]=="BBOX_SUPPORT_ONLY","KEYPOINT_HFLIP_REGION_UNSUPPORTED")
            x,y,w,h=_rectangle(region)
        for point in points:
            if point["state"] in LABELED:
                px, py = point["xy"]
                require(x <= px < x+w and y <= py < y+h, "KEYPOINT_HFLIP_OUTSIDE_SUPPORT")
        rows.append(dict(row, points=points))
    return {"image": image, "objects": geometry,
            "landmarks": dict(source, instances=rows),
            "sourceRevision": revision["annotationRevision"], "sourceEvidenceSha256": evidence_sha,
            "sourceImageSha256": revision["imageSha256"], "imageSha256": digest(image),
            "sourceProvenanceSha256": digest(provenance),
            "operation": transform, "trainingEligible": False,
            **({"width":new_width,"height":new_height,"crop":crop} if transform!="HFLIP" else {})}



def verify_keypoint_hflip_preview(root, session, identifier, expected, expected_evidence_sha, candidate):
    """Rebuild every candidate field from the exact current verified parent.

    Success validates a transient preview only. A separate admitted writer must
    perform this check inside its own transaction before persisting a child.
    """
    from .training_class_mapping import canonical
    require(type(candidate) is dict and set(candidate) == {
        "image", "objects", "landmarks", "sourceRevision", "sourceEvidenceSha256",
        "sourceImageSha256", "imageSha256", "sourceProvenanceSha256", "operation",
        "trainingEligible"}, "KEYPOINT_HFLIP_PREVIEW_FIELDS")
    require(type(candidate["image"]) is bytes, "KEYPOINT_HFLIP_PREVIEW_IMAGE")
    expected_candidate = read_keypoint_hflip_preview(root, session, identifier, expected,
                                                      expected_evidence_sha)
    require(candidate["image"] == expected_candidate["image"], "KEYPOINT_HFLIP_PREVIEW_MISMATCH")
    require(canonical({k: v for k, v in candidate.items() if k != "image"}) ==
            canonical({k: v for k, v in expected_candidate.items() if k != "image"}),
            "KEYPOINT_HFLIP_PREVIEW_MISMATCH")
    return True
