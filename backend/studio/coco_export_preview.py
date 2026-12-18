"""Prospective COCO image projection; no persistence or export side effects."""
from copy import deepcopy

from .export import json_bytes, project_coco_image
from .geometry import validate_objects


def preview_image(asset, objects, categories, *, image_id, first_annotation_id, image_path):
    """Project a detached editor snapshot using explicit export context.

    This is a per-image fragment, not a dataset admission or split decision.
    Callers must supply the actual category mapping and export identifiers.
    Validation failures propagate to the caller; no false success is returned.
    """
    asset, objects, categories = deepcopy((asset, objects, categories))
    if any(type(v) is not int or v <= 0 for v in
           (asset["width"], asset["height"], image_id, first_annotation_id)):
        raise ValueError("Invalid image dimensions or export identifiers")
    if not isinstance(image_path, str) or not image_path:
        raise ValueError("Export image path is required")
    mapping = {row["id"]: row["coco_id"] for row in categories}
    if (len(mapping) != len(categories)
            or len(set(mapping.values())) != len(mapping)
            or any(type(v) is not int or v <= 0 for v in mapping.values())):
        raise ValueError("Invalid COCO category mapping")
    normalized = validate_objects(objects, asset["width"], asset["height"], mapping)
    image, annotations = project_coco_image(
        asset, normalized, mapping, image_id=image_id,
        first_annotation_id=first_annotation_id, image_path=image_path)
    fragment = {
        "images": [image],
        "annotations": annotations,
        "categories": [
            {"id": row["coco_id"], "name": row["name"],
             "supercategory": row["supercategory"]} for row in categories
        ],
    }
    return {
        "json": json_bytes(fragment, ascii_only=True).decode("utf-8"),
        "statistics": {"images": 1, "annotations": len(annotations),
                       "categories": len(mapping)},
        "scope": "IMAGE_FRAGMENT_ONLY",
    }
