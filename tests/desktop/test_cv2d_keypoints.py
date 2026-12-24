"""G1 value contract regression; no synthetic authority/reviewer claim."""
from copy import deepcopy
import itertools

import pytest

from backend.studio.cv2d_keypoints import (
    CONTENT_VERSION, DEFINITION_VERSION, InstanceBinding, MAX_POINT_BYTES,
    normalize_content, normalize_definition, orthogonal_xy, read_content, read_definition,
)
from backend.studio.training_class_mapping import canonical, digest

BASE = "a" * 64
DEFINITION_GOLDEN = "c4ac60d6707a1ed4d61099b16644fe56aaebdf75e14136e15f3a1a5ed431ce81"
CONTENT_GOLDEN = "7cea6442759afd499c288910cc00d1ad9dcdcf91777da058c2ed0615e03e5489"
ROLE = "BBOX_SUPPORT_ONLY"


def definition():
    return {
        "schemaVersion": DEFINITION_VERSION, "categoryCode":"001001001",
        "definitionId":"demo-three", "version":1,
        "slots":[
            {"id":"left","name":"Left","required":True,"allowNA":False},
            {"id":"right","name":"Right","required":True,"allowNA":False},
            {"id":"center","name":"Center","required":False,"allowNA":True},
        ],
        "edges":[["left","right"]], "hflip":["right","left","center"], "minSupervised":1,
    }


def example(schema=None, instances=1, dims=(7,3)):
    schema = normalize_definition(schema if schema is not None else definition())
    raw = canonical(schema)
    sha = digest(raw)
    rows, bindings = [], {}
    for i in range(instances):
        key = f"object-{i+1}"
        points = [{"id":slot["id"],"state":"VISIBLE","xy":[0.,0.]} for slot in schema["slots"]]
        rows.append({"instanceId":key,"definitionSha256":sha,"regionRole":ROLE,"points":points})
        bindings[key] = InstanceBinding(schema["categoryCode"],sha,ROLE,(0.,0.,*dims))
    return {"schemaVersion":CONTENT_VERSION,"baseRevisionContentSha256":BASE,"instances":rows}, {
        "base_sha":BASE,"definitions":{sha:raw},"bindings":bindings,"width":dims[0],"height":dims[1]}


def golden():
    value, context = example()
    value["instances"][0]["points"] = [
        {"id":"left","state":"VISIBLE","xy":[0.,0.]},
        {"id":"right","state":"OCCLUDED_LABELED","xy":[6.,2.]},
        {"id":"center","state":"NOT_APPLICABLE","xy":None},
    ]
    return value, context


def test_design_golden_exact_bytes_and_no_mutation():
    schema = definition()
    before = deepcopy(schema)
    normalized = normalize_definition(schema)
    assert schema == before
    raw = canonical(normalized)
    assert digest(raw) == DEFINITION_GOLDEN
    assert read_definition(raw,DEFINITION_GOLDEN) == schema
    value, context = golden()
    before = deepcopy(value)
    normalized = normalize_content(value,**context,check_supervision=True)
    assert value == before
    raw = canonical(normalized)
    assert digest(raw) == CONTENT_GOLDEN
    assert read_content(raw,CONTENT_GOLDEN,**context,check_supervision=True) == before


def test_undirected_edges_canonical_not_silent_read_repair():
    schema = definition()
    schema["edges"] = [["right","left"]]
    assert normalize_definition(schema)["edges"] == [["left","right"]]
    raw = canonical(schema)
    with pytest.raises(ValueError,match="NONCANONICAL_DEFINITION"):
        read_definition(raw,digest(raw))


@pytest.mark.parametrize("modify,reason", [
    (lambda d:d.update(extra=True),"DEFINITION_FIELDS"),
    (lambda d:d.update(schemaVersion="old"),"DEFINITION_VERSION"),
    (lambda d:d.update(categoryCode="000000000"),"category code"),
    (lambda d:d.update(definitionId=" "),"DEFINITION_ID"),
    (lambda d:d.update(version=True),"DEFINITION_REVISION"),
    (lambda d:d.update(version=0),"DEFINITION_REVISION"),
    (lambda d:d.update(slots=[]),"SLOT_LIMIT"),
    (lambda d:d["slots"][1].update(id="left"),"SLOT_ID"),
    (lambda d:d["slots"][0].update(id="a"*65),"SLOT_ID"),
    (lambda d:d["slots"][1].update(name="Left"),"DUPLICATE_NAME"),
    (lambda d:d["slots"][0].update(name="\ud800"),"SLOT_NAME"),
    (lambda d:d["slots"][0].update(required=1),"SLOT_FLAGS"),
    (lambda d:d["slots"][0].update(extra=True),"SLOT_FIELDS"),
    (lambda d:d.update(minSupervised=True),"MIN_SUPERVISED"),
    (lambda d:d.update(minSupervised=0),"MIN_SUPERVISED"),
    (lambda d:d.update(minSupervised=4),"MIN_SUPERVISED"),
    (lambda d:d.update(edges=[["left","left"]]),"EDGE_ENDPOINT"),
    (lambda d:d.update(edges=[["left","no"]]),"EDGE_ENDPOINT"),
    (lambda d:d.update(edges=[["left","right"],["right","left"]]),"DUPLICATE_EDGE"),
    (lambda d:d.update(hflip=["left","left","center"]),"HFLIP_BIJECTION"),
    (lambda d:d.update(hflip=["right","center","left"]),"HFLIP_INVOLUTION"),
    (lambda d:d.update(edges=[["left","center"]]),"HFLIP_GRAPH"),
])
def test_invalid_definition_rejected_unchanged(modify,reason):
    schema=definition()
    modify(schema)
    before=deepcopy(schema)
    with pytest.raises(ValueError,match=reason):
        normalize_definition(schema)
    assert schema==before


@pytest.mark.parametrize("xy,reason", [
    ([-.01,0],"COORDINATE_DOMAIN"), ([6.001,0],"COORDINATE_DOMAIN"),
    ([0,2.001],"COORDINATE_DOMAIN"), ([True,0],"COORDINATE_TYPE"),
    (["0",0],"COORDINATE_TYPE"), ([float("inf"),0],"COORDINATE_NONFINITE"),
    ([float("nan"),0],"COORDINATE_NONFINITE"), ([10**400,0],"COORDINATE_NONFINITE"),
    (None,"COORDINATE_SHAPE"), ([0,0,0],"COORDINATE_SHAPE"),
])
def test_bad_coordinates(xy,reason):
    value,context=golden()
    value["instances"][0]["points"][0]["xy"]=xy
    with pytest.raises(ValueError,match=reason):
        normalize_content(value,**context)


@pytest.mark.parametrize("modify,reason", [
    (lambda v:v.update(extra=True),"CONTENT_FIELDS"),
    (lambda v:v.update(baseRevisionContentSha256="b"*64),"BASE_REVISION_MISMATCH"),
    (lambda v:v["instances"].clear(),"INSTANCE_COVERAGE"),
    (lambda v:v["instances"][0].update(instanceId="orphan"),"INSTANCE_ID"),
    (lambda v:v["instances"][0].update(definitionSha256="b"*64),"DEFINITION_MISMATCH"),
    (lambda v:v["instances"][0].update(regionRole="TRUE_SEGMENTATION"),"REGION_ROLE"),
    (lambda v:v["instances"][0]["points"].pop(),"POINT_COUNT"),
    (lambda v:v["instances"][0]["points"][0].update(id="right"),"SLOT_ORDER"),
    (lambda v:v["instances"][0]["points"][0].update(state="invented"),"VISIBILITY"),
    (lambda v:v["instances"][0]["points"][2].update(xy=[0,0]),"UNLOCATED_COORDINATES"),
    (lambda v:v["instances"][0]["points"][0].update(state="NOT_APPLICABLE",xy=None),"NA_FORBIDDEN"),
])
def test_invalid_content_rejected_without_mutation(modify,reason):
    value,context=golden()
    modify(value)
    before=deepcopy(value)
    with pytest.raises(ValueError,match=reason):
        normalize_content(value,**context)
    assert value==before


def test_draft_vs_supervision_and_bbox():
    value,context=golden()
    p=value["instances"][0]["points"][0]
    for state,reason in [("UNKNOWN","UNKNOWN_VISIBILITY"),("NOT_LABELED","REQUIRED_UNLABELED")]:
        p.update(state=state,xy=None)
        assert normalize_content(value,**context)==value
        with pytest.raises(ValueError,match=reason):
            normalize_content(value,**context,check_supervision=True)
    value,context=golden()
    context["bindings"]["object-1"]=InstanceBinding("001001001",DEFINITION_GOLDEN,ROLE,(0,0,6,3))
    assert normalize_content(value,**context)==value
    with pytest.raises(ValueError,match="OUTSIDE_SUPPORT"):
        normalize_content(value,**context,check_supervision=True)
    value,context=golden()
    context["bindings"]["object-1"]=InstanceBinding("002001001",DEFINITION_GOLDEN,ROLE,(0,0,7,3))
    with pytest.raises(ValueError,match="CATEGORY_MISMATCH"):
        normalize_content(value,**context)


def test_minimum_supervision_and_na_rules():
    schema=definition()
    for slot in schema["slots"]:
        slot.update(required=False,allowNA=True)
    value,context=example(schema)
    for p in value["instances"][0]["points"]:
        p.update(state="NOT_APPLICABLE",xy=None)
    assert normalize_content(value,**context)==value
    with pytest.raises(ValueError,match="INSUFFICIENT_SUPERVISION"):
        normalize_content(value,**context,check_supervision=True)


def test_float_canonicalization_and_exact_raw_guards():
    value,context=golden()
    value["instances"][0]["points"][0]["xy"]=[-0.0,0]
    assert digest(canonical(normalize_content(value,**context)))==CONTENT_GOLDEN
    raw=canonical(value)
    with pytest.raises(ValueError,match="NONCANONICAL_CONTENT"):
        read_content(raw,digest(raw),**context)
    with pytest.raises(ValueError,match="DIGEST_OR_SIZE"):
        read_content(raw,"b"*64,**context)
    raw=b" "*(MAX_POINT_BYTES+1)
    with pytest.raises(ValueError,match="DIGEST_OR_SIZE"):
        read_content(raw,digest(raw),**context)
    raw=b'{"schemaVersion":"a","schemaVersion":"b"}'
    with pytest.raises(ValueError,match="INVALID_JSON"):
        read_content(raw,digest(raw),**context)


def wide_schema(k,edges=0):
    schema=definition()
    schema["slots"]=[{"id":f"p{i}","name":f"P{i}","required":False,"allowNA":True} for i in range(k)]
    schema["edges"]=[[f"p{a}",f"p{b}"] for a,b in itertools.islice(itertools.combinations(range(k),2),edges)]
    schema["hflip"]=None
    return schema


@pytest.mark.parametrize("k",[5,17,21,68,468,478,512])
def test_candidate_cardinalities(k):
    # Arbitrary synthetic IDs only; does not admit anatomical preset semantics.
    schema=wide_schema(k)
    value,context=example(schema)
    assert normalize_content(value,**context,check_supervision=True)==value


def test_limits_exact_and_plus_one():
    with pytest.raises(ValueError,match="SLOT_LIMIT"):
        normalize_definition(wide_schema(513))
    with pytest.raises(ValueError,match="EDGE_LIMIT"):
        normalize_definition(wide_schema(64,513))
    value,context=example(wide_schema(512),8)
    assert len(normalize_content(value,**context)["instances"])==8
    value,context=example(wide_schema(512),9)
    with pytest.raises(ValueError,match="IMAGE_SLOT_LIMIT"):
        normalize_content(value,**context)
    value,context=example(wide_schema(64,512),16)
    assert len(normalize_content(value,**context)["instances"])==16
    value,context=example(wide_schema(64,512),17)
    with pytest.raises(ValueError,match="IMAGE_EDGE_LIMIT"):
        normalize_content(value,**context)
    value,context=example(wide_schema(1),200)
    assert len(normalize_content(value,**context)["instances"])==200
    value,context=example(wide_schema(1),201)
    with pytest.raises(ValueError,match="CONTEXT_LIMIT"):
        normalize_content(value,**context)


def test_sorted_instance_order_and_duplicate_rejection():
    value,context=example(instances=2)
    value["instances"].reverse()
    normalized=normalize_content(value,**context)
    assert [r["instanceId"] for r in normalized["instances"]]==["object-1","object-2"]
    value["instances"][0]["instanceId"]="object-1"
    with pytest.raises(ValueError,match="INSTANCE_ID"):
        normalize_content(value,**context)


@pytest.mark.parametrize("op,expected,target,inverse", [
    ("HFLIP",[4.75,.5],(7,3),"HFLIP"),
    ("VFLIP",[1.25,1.5],(7,3),"VFLIP"),
    ("ROTATE_90_CW",[1.5,1.25],(3,7),"ROTATE_270_CW"),
    ("ROTATE_180",[4.75,1.5],(7,3),"ROTATE_180"),
    ("ROTATE_270_CW",[.5,4.75],(3,7),"ROTATE_90_CW"),
])
def test_coordinate_oracle(op,expected,target,inverse):
    point=[1.25,.5]
    assert orthogonal_xy(point,7,3,op)==(expected,target)
    assert orthogonal_xy(expected,*target,inverse)==(point,(7,3))
    assert orthogonal_xy([0,0],1,1,op)==([0.,0.],(1,1))


def test_coordinate_invalid_operation_and_dimensions():
    with pytest.raises(ValueError,match="UNSUPPORTED_TRANSFORM"):
        orthogonal_xy([0,0],1,1,"ROTATE_ARBITRARY")
    with pytest.raises(ValueError,match="IMAGE_DIMENSIONS"):
        orthogonal_xy([0,0],True,1,"HFLIP")
    with pytest.raises(ValueError,match="IMAGE_DIMENSIONS"):
        orthogonal_xy([0,0],60_000_001,1,"HFLIP")


def test_empty_scope_draft_is_not_positive_supervision():
    value,context=example(instances=0)
    assert normalize_content(value,**context)==value
    with pytest.raises(ValueError,match="EMPTY_POSITIVE_SCOPE"):
        normalize_content(value,**context,check_supervision=True)
    raw=canonical(value)
    with pytest.raises(ValueError,match="EMPTY_POSITIVE_SCOPE"):
        read_content(raw,digest(raw),**context,check_supervision=True)


def test_same_k_is_not_schema_equivalence_and_version_pin_is_immutable():
    value,context=golden()
    alternate=definition()
    alternate["version"]=2
    alternate["slots"][0]["name"]="Different anatomical meaning"
    raw=canonical(normalize_definition(alternate))
    sha=digest(raw)
    assert sha!=DEFINITION_GOLDEN
    context["definitions"][sha]=raw
    value["instances"][0]["definitionSha256"]=sha
    with pytest.raises(ValueError,match="DEFINITION_MISMATCH"):
        normalize_content(value,**context)
    # The original version remains valid despite a new definition candidate.
    value["instances"][0]["definitionSha256"]=DEFINITION_GOLDEN
    assert digest(canonical(normalize_content(value,**context)))==CONTENT_GOLDEN


def test_dense_cardinalities_are_incompatible():
    value,context=example(wide_schema(468))
    raw=canonical(normalize_definition(wide_schema(478)))
    sha=digest(raw)
    context["definitions"][sha]=raw
    value["instances"][0]["definitionSha256"]=sha
    with pytest.raises(ValueError,match="DEFINITION_MISMATCH"):
        normalize_content(value,**context)


def test_coordinate_against_actual_retained_pixel_orientation():
    from PIL import Image
    from backend.studio.geometry import OPERATIONS
    # Unique pixel values, including every border, are independent from XY math.
    for width,height in [(1,1),(7,3),(3,7)]:
        image=Image.new("L",(width,height))
        image.putdata(list(range(width*height)))
        for op,(_,pillow_op) in OPERATIONS.items():
            transformed=image.transpose(pillow_op)
            for y in range(height):
                for x in range(width):
                    (tx,ty),dims=orthogonal_xy([x,y],width,height,op)
                    assert dims==transformed.size
                    assert transformed.getpixel((int(tx),int(ty)))==image.getpixel((x,y))
