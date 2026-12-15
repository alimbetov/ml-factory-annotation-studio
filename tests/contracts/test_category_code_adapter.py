"""Numeric code/title candidate runtime qualification, no server transport claim."""
import copy
import hashlib
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from backend.studio.category_code_adapter import CategoryCodeAdapter
from backend.studio.project_taxonomy import Descriptor
from backend.studio.mock_submission import coco_for, geometry_local
from backend.studio.semantic_binding import instance_rows

ROOT = Path(__file__).resolve().parents[2] / "docs/contracts"
RAW = (ROOT / "examples/project-taxonomy-numeric-code-golden.json").read_bytes()
SNAP = json.loads(RAW)


def adapter(raw=RAW, project="plants"):
    snap = json.loads(raw)
    return CategoryCodeAdapter(Descriptor(project, snap["taxonomyId"], snap["taxonomyVersion"],
                                          hashlib.sha256(raw).hexdigest(), len(raw)), raw)


def example():
    ann = {"schemaVersion":"1.0.0", "annotationId":"a", "revision":1, "projectId":"plants",
           "image":{"imageId":"image", "imageVersion":1, "sha256":"a"*64, "width":20, "height":20},
           "taxonomyVersion":"1.0.0", "environment":"MOCK", "reviewStatus":"SUBMITTED",
           "imageDisposition":"ANNOTATED", "instances":[{"instanceId":"obj-1", "categoryId":"PL-DAMAGE",
                "iscrowd":0, "geometry":{"type":"POLYGON","components":[[[2,2],[12,2],[2,12]]]}}]}
    return ann


def test_roundtrip_and_schema():
    a = adapter()
    old = example()
    new = a.encode_annotation(old)
    assert new["instances"][0]["category_code"] == "002001001"
    assert new["instances"][0]["category_title"] == "Повреждение"
    assert "categoryId" not in new["instances"][0]
    assert a.decode_annotation(new) == old == example()
    for name, obj in [("annotation-revision-2.0.0.schema.json",new),
                      ("studio-material-classification-2.schema.json",a.encode_material(["PL-LEAF","PL-BOTH"]))]:
        schema = json.loads((ROOT / name).read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        Draft202012Validator(schema).validate(obj)
    assert a.decode_material(a.encode_material(["PL-LEAF","PL-BOTH"])) == ["PL-LEAF","PL-BOTH"]


@pytest.mark.parametrize("code,title", [
    (2001001,"Повреждение"), ("2001001","Повреждение"), ("００２００１００１","Повреждение"),
    ("002001001","Wrong"), ("002001002","Устаревший класс"), ("002001000","Группа повреждений"),
    ("001001000","Лист"), ("002001999","Unknown"), ("000000000","Unknown")])
def test_bad_reference(code,title):
    with pytest.raises(ValueError):
        adapter().resolve({"category_code":code,"category_title":title},"INSTANCE")


def test_wrong_scope_and_hash_and_parent():
    with pytest.raises(ValueError):
        adapter(project="industrial")
    with pytest.raises(ValueError):
        CategoryCodeAdapter(Descriptor("plants","plants-taxonomy","1.0.0","0"*64,len(RAW)),RAW)
    snap = copy.deepcopy(SNAP)
    snap["categories"][3]["parentId"] = "PL-I"
    with pytest.raises(ValueError, match="parent mismatch"):
        adapter(json.dumps(snap).encode())


def test_alias_and_old_version_rejected():
    a = adapter()
    old = example()
    new = a.encode_annotation(old)
    new["instances"][0]["categoryId"] = "PL-DAMAGE"
    with pytest.raises(ValueError):
        a.decode_annotation(new)
    with pytest.raises(ValueError):
        a.decode_annotation(old)
    old["projectId"] = "industrial"
    with pytest.raises(ValueError):
        a.encode_annotation(old)


def test_material_cardinality_and_reference_agreement():
    a = adapter()
    for ids in [[],["PL-DAMAGE"],["PL-LEAF","PL-LEAF"]]:
        with pytest.raises(ValueError):
            a.encode_material(ids)
    fragment = a.encode_material(["PL-LEAF"])
    fragment["materialCategoryCodes"] = ["003000000"]
    with pytest.raises(ValueError):
        a.decode_material(fragment)


def test_coco_and_typed_attributes_semantic_gate():
    a = adapter()
    old = example()
    new = a.encode_annotation(old)
    material = a.encode_material(["PL-LEAF"])
    attrs = {"material":{"material-quality":"GOOD"},"instances":{"obj-1":{"instance-visible":True}}}
    coco = coco_for(old["image"],instance_rows(SNAP),[geometry_local(i) for i in old["instances"]])
    assert coco["annotations"][0]["category_id"] == 1
    def validate(coco,attrs,sha=a.descriptor.sha256):
        return a.validate_semantics(new,material,attrs,coco,taxonomy_id="plants-taxonomy",taxonomy_sha256=sha)
    assert validate(coco,attrs) == (old,["PL-LEAF"])
    broken = copy.deepcopy(coco)
    broken["annotations"][0]["category_id"] = 2
    with pytest.raises(ValueError,match="COCO"):
        validate(broken,attrs)
    broken["annotations"][0]["category_id"] = True
    with pytest.raises(ValueError,match="COCO"):
        validate(broken,attrs)
    with pytest.raises(ValueError):
        validate(coco,{"material":{},"instances":{}})
    with pytest.raises(ValueError,match="Pinned"):
        validate(coco,attrs,"0"*64)
