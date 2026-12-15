"""Design fixtures against actual Annotation Studio taxonomy parser; no server claims."""
import copy
import hashlib
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from backend.studio.project_taxonomy import Descriptor, parse_snapshot, TaxonomyAuthority
from backend.studio.semantic_binding import validate_material, instance_rows
from backend.studio.typed_attributes import check_payload

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = json.loads((ROOT / "docs/contracts/project-taxonomy-snapshot-1.schema.json").read_text(encoding="utf-8"))
RAW = (ROOT / "docs/contracts/examples/project-taxonomy-r03-golden.json").read_bytes()
GOOD = json.loads(RAW)

def parse(raw, project="plants", digest=None):
    return parse_snapshot(Descriptor(project, GOOD["taxonomyId"], GOOD["taxonomyVersion"],
                                     digest or hashlib.sha256(raw).hexdigest(), len(raw)), raw)

def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")

def test_exact_golden_snapshot():
    Draft202012Validator.check_schema(SCHEMA)
    Draft202012Validator(SCHEMA).validate(GOOD)
    assert parse(RAW) == GOOD
    assert {x["id"] for x in instance_rows(GOOD)} == {"PL-DAMAGE", "PL-BOTH"}
    assert validate_material(GOOD, ["PL-LEAF"], complete=True) == ["PL-LEAF"]
    assert check_payload(GOOD, ["PL-LEAF"], [{"id":"obj-1","categoryId":"PL-DAMAGE"}],
                         {"material":{"material-quality":"GOOD"},
                          "instances":{"obj-1":{"instance-visible":True}}}, complete=True)

@pytest.mark.parametrize("case", ["duplicate-id","duplicate-code","duplicate-coco","cycle","missing-parent",
                                  "group-coco","instance-no-coco","wrong-scope","bad-range",
                                  "material-inherit","duplicate-attribute","unknown-guideline","oversized-target",
                                  "impossible-material","duplicate-photo-op"])
def test_consumer_semantic_rejection(case):
    x = copy.deepcopy(GOOD)
    c, a = x["categories"], x["attributeDefinitions"]
    if case == "duplicate-id": c[1]["categoryId"] = c[0]["categoryId"]
    elif case == "duplicate-code": c[1]["code"] = c[0]["code"]
    elif case == "duplicate-coco": c[4]["cocoId"] = c[3]["cocoId"]
    elif case == "cycle": c[0]["parentId"] = c[1]["categoryId"]
    elif case == "missing-parent": c[1]["parentId"] = "absent"
    elif case == "group-coco": c[0]["cocoId"] = 99
    elif case == "instance-no-coco": c[3]["cocoId"] = None
    elif case == "wrong-scope": a[0]["categoryIds"] = ["PL-DAMAGE"]
    elif case == "bad-range": a[2]["constraints"] = {"min":2,"max":1}
    elif case == "material-inherit": a[0]["augmentationPolicy"] = "INHERIT"
    elif case == "duplicate-attribute": a.append(copy.deepcopy(a[0]))
    elif case == "unknown-guideline": x["annotationGuidelines"]["absent"] = x["annotationGuidelines"]["PL-DAMAGE"]
    elif case == "oversized-target": x["augmentationPolicy"]["targetSizes"] = [[8192,8192]]
    elif case == "impossible-material": x["materialRules"]["minCategories"] = 3; x["materialRules"]["maxCategories"] = 3
    elif case == "duplicate-photo-op":
        step = {"operation":"BRIGHTNESS","parameters":{"factor":1.1}}
        x["augmentationPolicy"]["photometricVariants"] = [[step,step]]
    with pytest.raises(ValueError):
        parse(encode(x))

def test_hash_project_and_raw_rejection():
    for raw, project, digest in [(RAW,"foreign",None),(RAW,"plants","0"*64),
                                 (b'{"schemaVersion":1,"schemaVersion":1}',"plants",None),
                                 (b" "* (1024*1024+1),"plants",None)]:
        with pytest.raises(ValueError):
            parse(raw, project, digest)

@pytest.mark.parametrize("case", ["removed","recode","reassign-coco","reactivate","attribute-type"])
def test_history_rejection(case):
    x = copy.deepcopy(GOOD)
    if case == "removed": x["categories"].pop()
    elif case == "recode": x["categories"][3]["code"]="NEW"
    elif case == "reassign-coco": x["categories"][3]["cocoId"]=99
    elif case == "reactivate": x["categories"][-1]["active"]=True
    elif case == "attribute-type": x["attributeDefinitions"][2]["type"]="DECIMAL"
    with pytest.raises(ValueError):
        TaxonomyAuthority._validate_transition(GOOD,x,[GOOD])

def test_material_and_typed_values():
    with pytest.raises(ValueError):
        validate_material(GOOD, ["PL-DAMAGE"], complete=True)
    with pytest.raises(ValueError):
        check_payload(GOOD, ["PL-LEAF"], [{"id":"obj-1","categoryId":"PL-DAMAGE"}],
                      {"material":{"material-quality":"GOOD"},
                       "instances":{"obj-1":{"instance-visible":1}}}, complete=True)
    with pytest.raises(ValueError):
        check_payload(GOOD, ["PL-LEAF"], [], {"material":{},"instances":{}}, complete=True)


def test_server_candidate_taxonomy_projection():
    contracts = ROOT / "docs/contracts"
    platform = json.loads((contracts / "data-server-v1.0-openapi-r0.2.json").read_text(encoding="utf-8"))
    desktop = json.loads((contracts / "data-server-v1.0-desktop-openapi-r0.2.json").read_text(encoding="utf-8"))
    p, s = platform["components"]["schemas"], desktop["components"]["schemas"]
    assert p["Taxonomy"] == s["Taxonomy"]
    assert p["Taxonomy"]["properties"]["sizeBytes"]["maximum"] == 1024 * 1024
    assert p["Taxonomy"]["properties"]["status"] == {"const":"PUBLISHED"}
    for name, definition in SCHEMA["$defs"].items():
        expected = json.loads(json.dumps(definition).replace("#/$defs/", "#/components/schemas/"))
        assert p[name] == expected
    assert sum(len(v) for v in platform["paths"].values()) == 79
    assert sum(len(v) for v in desktop["paths"].values()) == 31


def test_numeric_category_code_title_profile():
    profile = json.loads((ROOT / "docs/contracts/project-taxonomy-numeric-code-profile-1.schema.json").read_text(encoding="utf-8"))
    raw = (ROOT / "docs/contracts/examples/project-taxonomy-numeric-code-golden.json").read_bytes()
    snap = json.loads(raw)
    Draft202012Validator.check_schema(profile)
    Draft202012Validator(profile).validate(snap)
    assert parse(raw) == snap
    by_id = {c["categoryId"]: c for c in snap["categories"]}
    for c in by_id.values():
        code = c["code"]
        parent = None if code[3:] == "000000" else code[:3]+"000000" if code[-3:] == "000" else code[:6]+"000"
        assert (by_id[c["parentId"]]["code"] if c["parentId"] else None) == parent
    validator = Draft202012Validator(json.loads((ROOT / "docs/contracts/studio-category-reference-2.schema.json").read_text(encoding="utf-8")))
    c = by_id["PL-DAMAGE"]
    assert c["categoryId"] != c["code"] and c["cocoId"] == 1
    assert validator.is_valid({"category_code":c["code"],"category_title":c["name"]})
    for bad in [1001002,"1001002","000000000","001000002","00100100X","００１００１００２"]:
        assert not validator.is_valid({"category_code":bad,"category_title":"Damage"})
    for bad in ["","  ",None,"X"*201]:
        assert not validator.is_valid({"category_code":c["code"],"category_title":bad})
