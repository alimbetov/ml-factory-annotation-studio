"""Versioned category boundary. Historic v1 stays readable; numeric snapshots require v2."""
from copy import deepcopy
from .category_code_adapter import CategoryCodeAdapter, CODE, require
from .project_taxonomy import parse_snapshot
from .mlh915 import mock_profile

MARKER = "categoryContractVersion"
PROFILE_MARKER = "categoryCodeProfile"
MATERIAL_KEYS = ("materialCategoryCodes", "materialCategoryReferences")


def adapter_for(descriptor, raw):
    snapshot = parse_snapshot(descriptor, raw)
    # Numeric family is explicit; existing fully numeric snapshots also opt in.
    # Historical mixed/alphanumeric snapshots are not silently converted.
    if mock_profile(descriptor.project_id,descriptor.taxonomy_id) is not None:
        return CategoryCodeAdapter(descriptor,raw)
    if descriptor.taxonomy_id.endswith("-numeric-taxonomy") or all(
            CODE.fullmatch(c["code"]) for c in snapshot["categories"]):
        return CategoryCodeAdapter(descriptor, raw)
    return None


def convert_instances(adapter, instances, *, encode):
    require(isinstance(instances, list), "Invalid instance inventory")
    result = deepcopy(instances)
    for obj in result:
        if encode:
            require(isinstance(obj, dict) and set(obj) == {"instanceId","categoryId","iscrowd","geometry"},
                    "Invalid legacy instance")
            obj.update(adapter.reference(obj.pop("categoryId"), "INSTANCE"))
        else:
            require(isinstance(obj, dict) and set(obj) == {
                "instanceId","category_code","category_title","iscrowd","geometry"},
                "Invalid v2 instance; legacy aliases forbidden")
            obj["categoryId"] = adapter.resolve({k: obj.pop(k) for k in ("category_code","category_title")}, "INSTANCE")
    return result


def encode_package(adapter, annotation, metadata):
    ann = adapter.encode_annotation(annotation)
    meta = deepcopy(metadata)
    require(MARKER not in meta and PROFILE_MARKER not in meta and not set(MATERIAL_KEYS) & set(meta), "Ambiguous metadata")
    meta.update(adapter.encode_material(meta.pop("materialCategoryIds")))
    meta[MARKER] = "2.0.0"
    if adapter.profile_code is not None:
        meta[PROFILE_MARKER] = adapter.profile_code
    if "sara" in meta:
        meta["sara"]["generatedInstances"] = convert_instances(adapter,meta["sara"]["generatedInstances"],encode=True)
    return ann, meta


def decode_package(descriptor, raw, annotation, metadata):
    """Normalize for existing authority checks; never mutate package bytes."""
    adapter = adapter_for(descriptor, raw)
    if adapter is None:
        require(annotation.get("schemaVersion") == "1.0.0" and MARKER not in metadata
                and PROFILE_MARKER not in metadata and not set(MATERIAL_KEYS) & set(metadata), "Legacy taxonomy requires v1")
        return annotation, metadata
    require(annotation.get("schemaVersion") == "2.0.0" and metadata.get(MARKER) == "2.0.0",
            "Numeric taxonomy requires v2; downgrade forbidden")
    if adapter.profile_code is None:
        require(PROFILE_MARKER not in metadata, "Unexpected mlH915 profile")
    else:
        require(metadata.get(PROFILE_MARKER) == adapter.profile_code, "Missing or mismatched mlH915 profile")
    require("materialCategoryIds" not in metadata and all(k in metadata for k in MATERIAL_KEYS),
            "Legacy material IDs forbidden in v2")
    require(metadata.get("taxonomyId") == descriptor.taxonomy_id
            and metadata.get("taxonomyVersion") == descriptor.version
            and metadata.get("taxonomySha256") == descriptor.sha256
            and metadata.get("projectId") == descriptor.project_id, "Pinned taxonomy mismatch")
    ann = adapter.decode_annotation(annotation)
    meta = deepcopy(metadata)
    meta.pop(MARKER)
    meta.pop(PROFILE_MARKER,None)
    meta["materialCategoryIds"] = adapter.decode_material({k:meta.pop(k) for k in MATERIAL_KEYS})
    if "sara" in meta:
        require(isinstance(meta["sara"],dict) and "generatedInstances" in meta["sara"], "SARA provenance required")
        meta["sara"]["generatedInstances"] = convert_instances(adapter,meta["sara"]["generatedInstances"],encode=False)
    return ann, meta
