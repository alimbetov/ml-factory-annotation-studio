"""Read-only HFLIP candidate built from one verified R9 source revision.

This is not an augmentation writer or a SARA lineage verifier. It cannot
publish, approve, or make a derivative eligible for training.
"""
from .authority_recovery import _directory
from .cv2d_keypoint_storage import _verify_fenced_scopes, _selected_pair, _verified_revision
from .cv2d_revision_draft import _context
from .cv2d_keypoints import LABELED, hflip_points_candidate, read_definition
from .cv2d_keypoint_policy import _rectangle, _mask_bbox
from .db import transaction
from .geometry import OPERATIONS, transform_objects
from .images import transpose_png
from .semantic_binding import labels_for
from .training_class_mapping import digest, json_object, require


def read_keypoint_hflip_preview(root, session, identifier, expected, expected_evidence_sha, *, for_augmentation=False):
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
                require(not db.execute("SELECT 1 FROM assets WHERE parent_id=? AND parent_revision=? AND operation='HFLIP'",
                                       (identifier,expected)).fetchone(),"KEYPOINT_HFLIP_DUPLICATE")
            verified, _, intent = _verified_revision(db, session, authority, identifier, revision,
                provenance, descriptor, taxonomy, expected_evidence_sha, for_editor=True)
            return hflip_candidate(asset["canonical_blob"], revision, provenance,
                                   verified, expected_evidence_sha, labels_for(db, identifier))


def hflip_candidate(png, revision, provenance, verified, evidence_sha, labels):
    """Shared pure transform used by preview, persistence and independent replay."""
    require(verified.get("isteAncestor") is None,
            "KEYPOINT_HFLIP_INTENT_UNSUPPORTED")
    require(not revision["attributes"]["material"] and not revision["attributes"]["instances"],
            "KEYPOINT_HFLIP_ATTRIBUTES_UNSUPPORTED")
    width, height = revision["width"], revision["height"]
    geometry, new_width, new_height = transform_objects(revision["objects"], width, height,
                                                        "HFLIP", labels)
    require((new_width, new_height) == (width, height), "KEYPOINT_HFLIP_DIMENSIONS")
    image = transpose_png(png, OPERATIONS["HFLIP"][1])
    source = json_object(verified["evidence"])["landmarkContent"]
    context = verified["editorContext"]
    rows = []
    regions = {obj["id"]: obj for obj in geometry}
    for row in source["instances"]:
        definition = read_definition(context["definitions"][row["definitionSha256"]],
                                     row["definitionSha256"])
        points = hflip_points_candidate(row["points"], definition, width, height)
        require(row["instanceId"] in regions,"KEYPOINT_HFLIP_REGION_UNSUPPORTED")
        region=regions[row["instanceId"]]
        if row["regionRole"]=="TRUE_SEGMENTATION":
            require("geometryIntentSha256" in verified,"KEYPOINT_HFLIP_REGION_UNSUPPORTED")
            x,y,w,h=_mask_bbox(region,width,height)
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
            "operation": "HFLIP", "trainingEligible": False}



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
