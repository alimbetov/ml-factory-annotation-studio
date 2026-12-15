"""Reference training label mapping, separate from annotation and dataset storage.

A mapping is deterministic exact bytes bound to one dataset and taxonomy.
No authorization, training admission, dataset filtering or model deployment here.
"""
from __future__ import annotations

import hashlib
import json
import re

from .project_taxonomy import Descriptor, parse_snapshot, _unique, _invalid_constant
from .mlh915 import mock_profile, rank_codes, validate_categories

ADAPTERS = {
    "YOLO_DETECTION": 0,
    "YOLO_SEGMENTATION": 0,
    "DETECTRON2_INSTANCE_SEGMENTATION": 0,
    "TORCHVISION_MASK_RCNN": 1,
    "TORCHVISION_FASTER_RCNN": 1,
}
SHA = re.compile(r"[0-9a-f]{64}\Z")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def json_object(raw):
    require(isinstance(raw, bytes), "Exact JSON bytes required")
    value = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique,
                       parse_constant=_invalid_constant)
    require(isinstance(value, dict), "JSON object required")
    return value


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def build_mapping(descriptor: Descriptor, taxonomy_raw, dataset_raw, dataset_sha256,
                  coco, adapter, *, selection_mode="ALL", category_code=None):
    """Compile from a verified snapshot and full dataset class inventory.

    Caller must obtain descriptor and dataset digest from authority, not from a
    client assertion. A subset requires a prequalified dataset projection;
    annotations outside the selected scope are rejected, never silently dropped.
    """
    require(isinstance(adapter, str) and adapter in ADAPTERS, "Unsupported model adapter")
    require(isinstance(dataset_raw, bytes) and isinstance(dataset_sha256, str)
            and SHA.fullmatch(dataset_sha256) and digest(dataset_raw) == dataset_sha256,
            "Dataset manifest SHA-256 mismatch")
    snap = parse_snapshot(descriptor, taxonomy_raw)
    profile = mock_profile(descriptor.project_id,descriptor.taxonomy_id)
    if profile is not None:
        validate_categories(snap["categories"],profile)
    ds = json_object(dataset_raw)
    require(ds.get("projectId") == descriptor.project_id
            and ds.get("taxonomySha256") == descriptor.sha256,
            "Dataset project/taxonomy mismatch")
    require(isinstance(ds.get("datasetId"), str) and bool(ds["datasetId"])
            and type(ds.get("version")) is int and ds["version"] > 0, "Dataset identity invalid")
    by_id = {c["categoryId"]: c for c in snap["categories"]}
    by_code = {c["code"]: c for c in by_id.values()}
    eligible = {c["cocoId"]: c for c in by_id.values() if c["active"] and c["assignable"]
                and c["scope"] in ("INSTANCE", "BOTH")}
    require(isinstance(coco, dict) and isinstance(coco.get("categories"), list)
            and isinstance(coco.get("annotations"), list), "COCO inventory required")
    seen = set()
    for row in coco["categories"]:
        require(isinstance(row, dict) and type(row.get("id")) is int
                and row["id"] in eligible and row["id"] not in seen,
                "Invalid or duplicate COCO category")
        c = eligible[row["id"]]
        parent_title = by_id[c["parentId"]]["name"] if c["parentId"] else "object"
        require(row.get("name") == c["name"] and row.get("supercategory") == parent_title,
                "COCO category title/parent mismatch")
        seen.add(row["id"])
    require(seen == set(eligible), "Incomplete canonical COCO category inventory")
    require(selection_mode in ("ALL", "EXACT", "SUBTREE"), "Unknown selection mode")
    if selection_mode == "ALL":
        require(category_code is None, "ALL cannot specify category code")
        chosen = list(eligible.values())
    else:
        require(isinstance(category_code, str) and category_code in by_code,
                "Unknown scope category code")
        root = by_code[category_code]["categoryId"]
        def contains(c):
            node = c["categoryId"]
            while node is not None:
                if node == root:
                    return True
                node = by_id[node]["parentId"]
            return False
        chosen = [c for c in eligible.values() if
                  (c["categoryId"] == root if selection_mode == "EXACT" else contains(c))]
    require(bool(chosen), "Empty instance training scope")
    selected = {c["cocoId"] for c in chosen}
    for row in coco["annotations"]:
        require(isinstance(row, dict) and type(row.get("category_id")) is int
                and row["category_id"] in selected, "Annotation outside training scope")
    offset = ADAPTERS[adapter]
    ranks = rank_codes([c["code"] for c in chosen],profile) if profile else None
    classes = [{"category_code": c["code"], "category_title": c["name"],
                "coco_category_id": c["cocoId"], "training_class_index": i + offset}
               for i, c in enumerate(sorted(chosen, key=lambda c: c["code"] if profile else c["cocoId"]))]
    if profile:
        for row in classes:
            rank = ranks[row["category_code"]]
            row.update(class_rank=rank,model_indices={name:rank+off for name,off in ADAPTERS.items()})
    # Sorting by authoritative COCO ID preserves the existing TorchVision smoke
    # order. The sealed mapping, not the sorting rule, is the model contract.
    result = {
        "schema_version": "2.0.0" if profile else "1.0.0", "project_id": descriptor.project_id,
        "taxonomy_id": descriptor.taxonomy_id, "classifier_version": descriptor.version,
        "taxonomy_sha256": descriptor.sha256, "dataset_id": ds["datasetId"],
        "dataset_version": ds["version"], "dataset_manifest_sha256": dataset_sha256,
        "model_adapter": adapter, "selection_mode": selection_mode, "scope_category_code": category_code,
        "num_classes": len(classes), "num_model_outputs": len(classes) + offset,
        "background_index": 0 if offset else None, "classes": classes,
    }
    if profile:
        result.update(code_profile=profile,index_strategy="CATEGORY_CODE_ASC_V1",label_space_size=len(classes)+offset)
        # A model-specific head shape is not a universal output-channel count.
        result.pop("num_model_outputs")
    return canonical(result)


def verify_mapping(raw, expected_sha256, descriptor, taxonomy_raw, dataset_raw,
                   dataset_sha256, coco, adapter, **scope):
    require(isinstance(raw, bytes) and digest(raw) == expected_sha256, "Mapping SHA-256 mismatch")
    expected = build_mapping(descriptor, taxonomy_raw, dataset_raw, dataset_sha256, coco, adapter, **scope)
    require(raw == expected, "Mapping semantic mismatch")
    return json_object(raw)


def encode_label(mapping, coco_id):
    require(type(coco_id) is int, "COCO category must be integer")
    for c in mapping["classes"]:
        if c["coco_category_id"] == coco_id:
            return c["training_class_index"]
    raise ValueError("Unknown COCO category")


def decode_label(mapping, index):
    """Use only a mapping verified against the model's pinned mapping digest."""
    require(type(index) is int, "Training index must be integer")
    for c in mapping["classes"]:
        if c["training_class_index"] == index:
            return {k: c[k] for k in ("category_code", "category_title", "coco_category_id")}
    raise ValueError("Unknown or background model index")
