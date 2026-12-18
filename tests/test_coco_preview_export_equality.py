"""RQ.04: exact COCO fragment equality against the production ZIP writer."""
import io
import json
import zipfile

import numpy as np
import pytest
from PIL import Image
from pycocotools import mask as coco_mask

from backend.studio.coco_export_preview import preview_image
from backend.studio.export import build_dataset, json_bytes
from backend.studio.geometry import validate_objects
from backend.studio.images import digest


CATEGORIES = [
    {"id": "002002000", "coco_id": 17, "name": "Object",
     "supercategory": "object", "introduced_version": 1},
    {"id": "002003000", "coco_id": 42, "name": "Other",
     "supercategory": "object", "introduced_version": 1},
]


def asset(identifier):
    out = io.BytesIO()
    Image.new("RGB", (32, 32)).save(out, format="PNG")
    blob = out.getvalue()
    return {"id": identifier, "width": 32, "height": 32,
            "canonical_blob": blob, "canonical_sha": digest(blob),
            "source_sha": digest(blob), "source_id": identifier,
            "parent_id": None, "parent_revision": None,
            "operation": "IMPORT", "group_id": identifier, "kind": "IMAGE"}


def polygon(identifier):
    return {"id": identifier, "categoryId": "002002000",
            "points": [[2, 2], [12, 2], [12, 12], [2, 12]]}


def mask_object():
    pixels = np.zeros((32, 32), dtype=np.uint8, order="F")
    pixels[2:14, 2:14] = 1
    pixels[5:9, 5:9] = 0
    pixels[20:25, 20:25] = 1
    rle = coco_mask.encode(pixels)
    return {"id": "mask", "categoryId": "002003000",
            "geometryType": "MASK",
            "maskRle": {"size": [32, 32], "counts": rle["counts"].decode("ascii")}}


@pytest.mark.parametrize("objects", [[], [polygon("p")], [mask_object()],
                                     [polygon("p"), mask_object()]])
def test_preview_equals_actual_export_fragment(objects):
    first, target = asset("first"), asset("target")
    mapping = {row["id"]: row["coco_id"] for row in CATEGORIES}
    prior = validate_objects([polygon("prior")], 32, 32, mapping)
    normalized = validate_objects(objects, 32, 32, mapping)
    preview = preview_image(target, objects, CATEGORIES, image_id=2,
                            first_annotation_id=2, image_path="images/target.png")
    payload = build_dataset("project", [(first, {"revision": 1}, prior),
                                        (target, {"revision": 1}, normalized)],
                            0, CATEGORIES)
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        exported = json.loads(archive.read("instances.json"))
    # Select only the documented image fragment. No ID, geometry, category,
    # numeric or ordering normalization is permitted.
    fragment = {"images": [row for row in exported["images"] if row["id"] == 2],
                "annotations": [row for row in exported["annotations"]
                                if row["image_id"] == 2],
                "categories": exported["categories"]}
    assert preview["json"].encode("utf-8") == json_bytes(fragment, ascii_only=True)
    assert preview["statistics"]["annotations"] == len(objects)


def test_wrong_export_context_is_not_equal():
    target = asset("target")
    objects = [polygon("p")]
    args = dict(first_annotation_id=1, image_path="images/target.png")
    a = preview_image(target, objects, CATEGORIES, image_id=1, **args)
    b = preview_image(target, objects, CATEGORIES, image_id=2, **args)
    assert a["json"] != b["json"]
