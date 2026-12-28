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


# Universal2D candidate mapping is deliberately separate from historical
# build_mapping/ADAPTERS; legacy v1/v2 exact bytes must remain unchanged.
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

CV2D_ADAPTERS = MappingProxyType({
    "CLASSIFICATION_SINGLE":("CLASSIFICATION","SINGLE_LABEL",0),
    "CLASSIFICATION_MULTI":("CLASSIFICATION","MULTI_LABEL",0),
    "YOLO_DETECTION":("OBJECT_DETECTION",None,0),
    "TORCHVISION_FASTER_RCNN":("OBJECT_DETECTION",None,1),
    "YOLO_SEGMENTATION":("INSTANCE_SEGMENTATION",None,0),
    "TORCHVISION_MASK_RCNN":("INSTANCE_SEGMENTATION",None,1),
    "DETECTRON2_INSTANCE_SEGMENTATION":("INSTANCE_SEGMENTATION",None,0),
    "SEMANTIC_MASK":("SEMANTIC_SEGMENTATION",None,1),
    "YOLO_OBB":("ORIENTED_BOUNDING_BOX",None,0),
    "ANOMALY_CONDITION":("ANOMALY_DETECTION",None,0),
})

CV2D_MAPPING_VERSION="CV2D_MAPPING_CANDIDATE_2"


def _freeze_cv2d(value):
    if isinstance(value,dict):
        return MappingProxyType({k:_freeze_cv2d(v) for k,v in value.items()})
    if isinstance(value,list):
        return tuple(_freeze_cv2d(v) for v in value)
    return value


def _detach_cv2d(value):
    if isinstance(value,Mapping):
        return {k:_detach_cv2d(v) for k,v in value.items()}
    if isinstance(value,tuple):
        return [_detach_cv2d(v) for v in value]
    return value


@dataclass(frozen=True,init=False,slots=True)
class VerifiedCandidateMapping(Mapping):
    """Every supported constructor verifies the full pinned context.

    Python object integrity is not a security capability. Authority must
    verify the original policy, snapshot, receipt and review separately.
    """
    raw: bytes
    _data: Mapping = field(repr=False,compare=False)
    _by_code: Mapping = field(repr=False,compare=False)
    _by_index: Mapping = field(repr=False,compare=False)
    _codes: tuple = field(repr=False,compare=False)

    def __init__(self,raw,sha,descriptor,taxonomy_raw,dataset_raw,dataset_sha256,
                 policy_raw,policy_sha,adapter):
        require(isinstance(raw,bytes) and isinstance(sha,str) and SHA.fullmatch(sha)
                and digest(raw)==sha,"CV2D_MAPPING_DIGEST")
        expected=build_cv2d_mapping(descriptor,taxonomy_raw,dataset_raw,dataset_sha256,
                                    policy_raw,policy_sha,adapter)
        require(raw==expected,"CV2D_MAPPING_SEMANTIC_MISMATCH")
        data=_freeze_cv2d(json_object(raw))
        rows=data["classes"]
        object.__setattr__(self,"raw",raw)
        object.__setattr__(self,"_data",data)
        object.__setattr__(self,"_codes",tuple(c["category_code"] for c in rows))
        object.__setattr__(self,"_by_code",MappingProxyType({
            c["category_code"]:c["training_class_index"] for c in rows
            if c["training_class_index"] is not None}))
        object.__setattr__(self,"_by_index",MappingProxyType({
            c["training_class_index"]:MappingProxyType({k:c[k] for k in
                ("category_code","category_title","coco_category_id")}) for c in rows
            if c["training_class_index"] is not None}))

    def __getitem__(self,key):
        return _detach_cv2d(self._data[key])

    def __iter__(self):
        return iter(self._data)

    def __len__(self):
        return len(self._data)


def build_cv2d_mapping(descriptor,taxonomy_raw,dataset_raw,dataset_sha256,
                       policy_raw,policy_sha,adapter):
    """Compile a candidate label space, not dataset projection or authorization."""
    from .cv2d_task_policy import verify_policy
    policy=verify_policy(policy_raw,policy_sha,descriptor,taxonomy_raw)
    require(isinstance(adapter,str) and adapter in CV2D_ADAPTERS,"CV2D_UNKNOWN_ADAPTER")
    profile,mode,offset=CV2D_ADAPTERS[adapter]
    require((policy["taskProfile"],policy["classificationMode"])==(profile,mode),
            "CV2D_ADAPTER_PROFILE_MISMATCH")
    require(isinstance(dataset_raw,bytes) and isinstance(dataset_sha256,str)
            and SHA.fullmatch(dataset_sha256) and digest(dataset_raw)==dataset_sha256,
            "Dataset manifest SHA-256 mismatch")
    ds=json_object(dataset_raw)
    from .cv2d_dataset_recipe import SNAPSHOT,validate_frozen
    from .cv2d_dataset_contract import validate_snapshot_inventory
    if ds.get("schemaVersion")==SNAPSHOT:
        validate_frozen(ds)
        require(ds["policySha256"]==policy_sha and ds["taskProfile"]==profile,
                "CV2D_DATASET_POLICY_MISMATCH")
    else:
        validate_snapshot_inventory(ds)
    require(ds.get("schemaVersion") in ("MOCK_DATASET_SNAPSHOT_1",SNAPSHOT) and
            ds.get("mode")=="MOCK" and ds.get("trainingEligible") is False and
            ds.get("projectId")==descriptor.project_id and ds.get("taxonomySha256")==descriptor.sha256
            and isinstance(ds.get("datasetId"),str) and bool(ds["datasetId"]) and
            type(ds.get("version")) is int and ds["version"]>0,"CV2D_DATASET_IDENTITY")
    snap=parse_snapshot(descriptor,taxonomy_raw)
    by_code={c["code"]:c for c in snap["categories"]}
    rows=[]
    for rank,ref in enumerate(policy["classes"]):
        c=by_code[ref["category_code"]]
        rows.append(dict(ref,class_rank=rank,
                         coco_category_id=None if c["scope"]=="MATERIAL" else c["cocoId"],
                         training_class_index=None if profile=="ANOMALY_DETECTION" else rank+offset))
    count=len(rows)
    return canonical({"schema_version":CV2D_MAPPING_VERSION,
        "project_id":descriptor.project_id,"taxonomy_id":descriptor.taxonomy_id,
        "classifier_version":descriptor.version,"taxonomy_sha256":descriptor.sha256,
        "code_profile":policy["categoryCodeProfile"],"dataset_id":ds["datasetId"],
        "dataset_version":ds["version"],"dataset_manifest_sha256":dataset_sha256,
        "policy_sha256":policy_sha,"task_profile":profile,"model_adapter":adapter,
        "num_classes":count,"label_space_size":None if profile=="ANOMALY_DETECTION" else count+offset,
        "background_index":0 if offset else None,
        "ignore_index":(255 if count<=254 else 65535) if profile=="SEMANTIC_SEGMENTATION" else None,
        "condition_indices":{"NORMAL":0,"ANOMALOUS":1,"UNKNOWN":None} if profile=="ANOMALY_DETECTION" else None,
        "classes":rows,"training_eligible":False})


def verify_cv2d_mapping(raw,sha,descriptor,taxonomy_raw,dataset_raw,dataset_sha256,
                        policy_raw,policy_sha,adapter):
    return VerifiedCandidateMapping(raw,sha,descriptor,taxonomy_raw,dataset_raw,
                                    dataset_sha256,policy_raw,policy_sha,adapter)


def cv2d_encode(mapping,code):
    require(isinstance(mapping,VerifiedCandidateMapping)
            and mapping.get("schema_version")==CV2D_MAPPING_VERSION and isinstance(code,str),"CV2D_MAPPING_REQUIRED")
    require(code in mapping._by_code,"CV2D_UNKNOWN_OR_NON_TENSOR_CLASS")
    return mapping._by_code[code]


def cv2d_decode(mapping,index):
    require(isinstance(mapping,VerifiedCandidateMapping)
            and mapping.get("schema_version")==CV2D_MAPPING_VERSION and type(index) is int,
            "CV2D_MAPPING_REQUIRED")
    require(index in mapping._by_index,"CV2D_UNKNOWN_OR_RESERVED_INDEX")
    return dict(mapping._by_index[index])


def cv2d_classification_target(mapping,states):
    """Only for a verified mapping and independently admitted evidence downstream."""
    require(isinstance(mapping,VerifiedCandidateMapping) and
            mapping.get("schema_version")==CV2D_MAPPING_VERSION and
            mapping.get("task_profile")=="CLASSIFICATION","CV2D_CLASSIFICATION_MAPPING")
    codes=mapping._codes
    require(isinstance(states,dict) and set(states)==set(codes) and
            all(v in ("POSITIVE","NEGATIVE","UNKNOWN") for v in states.values()),
            "CV2D_CLASS_STATES")
    values=[int(states[c]=="POSITIVE") for c in codes]
    supervised=[int(states[c]!="UNKNOWN") for c in codes]
    if mapping["model_adapter"]=="CLASSIFICATION_SINGLE":
        require(sum(values)==1 and all(supervised),"CV2D_SINGLE_LABEL_INCOMPLETE")
        return values.index(1)
    require(mapping["model_adapter"]=="CLASSIFICATION_MULTI" and any(supervised),
            "CV2D_MULTI_LABEL_INCOMPLETE")
    return {"target":values,"supervisionMask":supervised}
