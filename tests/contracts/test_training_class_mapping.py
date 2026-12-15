"""Pure contract qualification with non-identical code, internal ID and COCO ID."""
import copy
import hashlib
import json
from pathlib import Path

import pytest

from backend.studio.project_taxonomy import Descriptor
from backend.studio.training_class_mapping import (ADAPTERS, build_mapping, verify_mapping,
    encode_label, decode_label, canonical, digest)

ROOT = Path(__file__).resolve().parents[2]
RAW = (ROOT / "docs/contracts/examples/project-taxonomy-numeric-code-golden.json").read_bytes()
SNAP = json.loads(RAW)
D = Descriptor("plants", "plants-taxonomy", "1.0.0", digest(RAW), len(RAW))
DS = canonical({"projectId":"plants","datasetId":"ds","version":1,"taxonomySha256":D.sha256})
COCO = {"categories":[{"id":1,"name":"Повреждение","supercategory":"Группа повреждений"},
                      {"id":2,"name":"Лист целиком","supercategory":"object"}],
        "annotations":[{"category_id":1}]}


def build(adapter="YOLO_SEGMENTATION", coco=COCO, **scope):
    return build_mapping(D,RAW,DS,digest(DS),coco,adapter,**scope)


@pytest.mark.parametrize("adapter", ADAPTERS)
def test_roundtrip_and_offsets(adapter):
    raw = build(adapter)
    m = verify_mapping(raw,digest(raw),D,RAW,DS,digest(DS),COCO,adapter)
    assert m["num_classes"] == 2
    assert m["num_model_outputs"] == 2+ADAPTERS[adapter]
    assert m["classes"][0]["category_code"] == "002001001"
    assert encode_label(m,1) == ADAPTERS[adapter]
    assert decode_label(m,ADAPTERS[adapter]) == {"category_code":"002001001",
        "category_title":"Повреждение","coco_category_id":1}
    assert decode_label(m,encode_label(m,2))["category_code"] == "003000000"
    for invalid in [-1, True, 99, "0"]:
        with pytest.raises(ValueError):
            decode_label(m,invalid)
    if ADAPTERS[adapter]:
        with pytest.raises(ValueError):
            decode_label(m,0)


def test_deterministic_across_inventory_order():
    coco = copy.deepcopy(COCO)
    coco["categories"].reverse()
    assert build(coco=coco) == build()


@pytest.mark.parametrize("mode,code", [("SUBTREE","002000000"),("SUBTREE","002001000"),
                                      ("EXACT","002001001")])
def test_hierarchical_scope(mode,code):
    m = json.loads(build(selection_mode=mode,category_code=code))
    assert m["num_classes"] == 1
    assert m["classes"][0]["category_code"] == "002001001"


@pytest.mark.parametrize("mode,code", [("EXACT","002000000"),("EXACT","001001000"),
     ("EXACT","002001002"),("SUBTREE","1001"),("ALL","002001001"),("EXACT",2001001)])
def test_invalid_scope(mode,code):
    with pytest.raises(ValueError):
        build(selection_mode=mode,category_code=code)


@pytest.mark.parametrize("case",["duplicate","title","missing","unknown","boolean","outside"])
def test_invalid_coco(case):
    c = copy.deepcopy(COCO)
    if case == "duplicate": c["categories"].append(c["categories"][0])
    elif case == "title": c["categories"][0]["name"] = "wrong"
    elif case == "missing": c["categories"].pop()
    elif case == "unknown": c["annotations"][0]["category_id"] = 3
    elif case == "boolean": c["annotations"][0]["category_id"] = True
    else:
        c["annotations"].append({"category_id":2})
        with pytest.raises(ValueError,match="outside"):
            build(coco=c,selection_mode="EXACT",category_code="002001001")
        return
    with pytest.raises(ValueError):
        build(coco=c)


def test_tampered_mapping_and_dataset():
    raw = build()
    changed = json.loads(raw)
    changed["classes"][0]["training_class_index"] = 42
    changed = canonical(changed)
    for payload,sha in [(changed,digest(raw)),(changed,digest(changed))]:
        with pytest.raises(ValueError):
            verify_mapping(payload,sha,D,RAW,DS,digest(DS),COCO,"YOLO_SEGMENTATION")
    with pytest.raises(ValueError):
        build_mapping(D,RAW,DS,"0"*64,COCO,"YOLO_SEGMENTATION")
    foreign = canonical(dict(json.loads(DS),projectId="industrial"))
    with pytest.raises(ValueError):
        build_mapping(D,RAW,foreign,digest(foreign),COCO,"YOLO_SEGMENTATION")
    with pytest.raises(ValueError):
        encode_label(json.loads(raw),True)
