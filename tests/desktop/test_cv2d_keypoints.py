"""G1 value contract regression; no synthetic authority/reviewer claim."""
from copy import deepcopy
import itertools

import pytest

from backend.studio.cv2d_keypoints import (
    CONTENT_VERSION, DEFINITION_VERSION, InstanceBinding, MAX_POINT_BYTES,
    normalize_content, normalize_definition, orthogonal_xy, read_content, read_definition,
)
from backend.studio.training_class_mapping import canonical, digest, json_object
from backend.studio.cv2d_keypoint_policy import (
    build_keypoint_policy, verify_keypoint_policy, build_keypoint_evidence_set,
    verify_keypoint_evidence_set,
)
from backend.studio.cv2d_task_policy import (
    build_policy, verify_policy, verify_evidence_set, _revision,
)
from backend.studio.mock_catalog import MockSession
from backend.studio.numeric_mock import numeric_fixture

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


# G1 taxonomy/revision integration. Synthetic pure fixtures are separate from
# the real SQLite/source/current-revision test below.


DAMAGE_CODE="002002000"
HEALTHY_CODE="002001000"


def kp_policy(d,t,*,domain="point",code=DAMAGE_CODE,schema=None):
    schema=deepcopy(schema if schema is not None else definition())
    schema["categoryCode"]=code
    return build_keypoint_policy(d,t,domain=domain,selection_mode="EXACT",category_code=code,
        guideline_version="1",guideline_text="Manual points on explicit support.",
        definitions={code:schema})


def revision_fixture():
    d,t=numeric_fixture(MockSession("annotator-a","plants"),mlh915=True)
    revision={"projectId":d.project_id,"userId":"annotator-a","imageId":"asset-1",
        "annotationRevision":1,"imageSha256":"a"*64,"taxonomySha256":d.sha256,
        "width":7,"height":3,"materialCategoryIds":["PL-LEAF"],
        "objects":[{"id":"object-1","categoryId":"PL-DAMAGE",
                   "points":[[0.,0.],[7.,0.],[7.,3.],[0.,3.]]}],
        "attributes":{"material":{},"instances":{}},"imageDisposition":"ANNOTATED",
        "sourceSha256":"b"*64,"groupId":"group-1","provenanceSha256":"c"*64,
        "saraProvenanceSha256":None}
    return d,t,revision


def revision_content(d,t,revision,policy):
    p=json_object(policy)
    definitions=p["landmarkDefinitions"]
    categories=_revision(d,t,revision)[1]
    rows=[]
    for obj in revision["objects"]:
        code=categories[obj["categoryId"]]["code"]
        if code not in definitions:
            continue
        schema=definitions[code]
        rows.append({"instanceId":obj["id"],"definitionSha256":digest(canonical(schema)),
            "regionRole":ROLE,"points":[{"id":slot["id"],"state":"VISIBLE","xy":[1.,1.]}
                                        for slot in schema["slots"]]})
    return {"schemaVersion":CONTENT_VERSION,"baseRevisionContentSha256":_revision(d,t,revision)[3],
            "instances":rows}


def claim(raw,coverage="COMPLETE",negative=False):
    return (raw,digest(raw),{"objectCoverage":coverage,"negativeConfirmed":negative})


def test_keypoint_policy_exact_scope_and_strict_legacy_dispatch():
    d,t,_=revision_fixture()
    raw=kp_policy(d,t)
    value=verify_keypoint_policy(raw,digest(raw),d,t)
    assert value["taskProfile"]=="KEYPOINT_DETECTION"
    with pytest.raises(ValueError,match="UNKNOWN_PROFILE"):
        verify_policy(raw,digest(raw),d,t)
    foreign,ft=numeric_fixture(MockSession("annotator-a","industrial"),mlh915=True)
    with pytest.raises(ValueError,match="SEMANTIC_MISMATCH"):
        verify_keypoint_policy(raw,digest(raw),foreign,ft)
    value["landmarkDefinitions"][DAMAGE_CODE]["categoryCode"]=HEALTHY_CODE
    bad=canonical(value)
    with pytest.raises(ValueError,match="DEFINITION_CATEGORY"):
        verify_keypoint_policy(bad,digest(bad),d,t)
    with pytest.raises(ValueError,match="DEFINITION_SCOPE"):
        build_keypoint_policy(d,t,domain="points",selection_mode="ALL",
            guideline_version="1",guideline_text="Test",definitions={})
    value=json_object(raw)
    value["extra"]="not allowed"
    bad=canonical(value)
    with pytest.raises(ValueError,match="SEMANTIC_MISMATCH"):
        verify_keypoint_policy(bad,digest(bad),d,t)


def test_shared_payload_and_combined_digest_multiple_policies():
    d,t,revision=revision_fixture()
    first,second=kp_policy(d,t),kp_policy(d,t,domain="other")
    content=revision_content(d,t,revision,first)
    claims=[claim(first),claim(second)]
    raw,results=build_keypoint_evidence_set(d,t,revision,claims,content)
    envelope=json_object(raw)
    # Frozen development golden, not independent human or wire qualification.
    assert digest(first)=="eb5655a9031775ffee77a4dc9d1b5cc0224b9b290ae1ad1dfc29a9f3eed5188f"
    assert digest(raw)=="28222a27adccdab487b21e89c10ccccedf9cc845ea7eae74ff72bfbf43d03d64"
    assert envelope["revisionContentSha256"]=="66fc7ab60b4f0da6dbe9b69b218ca3fa07dfc2df7ae491caba408d3c65cf900d"
    assert set(results)=={digest(first),digest(second)}
    assert all(r["status"]=="CANDIDATE_READY" and not r["reviewVerified"]
               and not r["trainingEligible"] for r in results.values())
    assert envelope["landmarkContent"]==content
    assert raw.count(b'"xy"')==3  # never duplicated per policy
    assert all(x["evidence"]["landmarkContentSha256"]==envelope["landmarkContentSha256"]
               for x in envelope["entries"].values())
    pins={digest(r):r for r in (first,second)}
    assert verify_keypoint_evidence_set(raw,digest(raw),d,t,revision,pins)==results
    assert build_keypoint_evidence_set(d,t,revision,claims[::-1],content)[0]==raw
    with pytest.raises(ValueError,match="MEMBERSHIP"):
        verify_keypoint_evidence_set(raw,digest(raw),d,t,revision,{digest(first):first})
    altered=json_object(raw)
    altered["entries"][digest(first)]["evidence"]["facts"]["objectCoverage"]="UNKNOWN"
    altered_raw=canonical(altered)
    with pytest.raises(ValueError,match="EVIDENCE_SET_MISMATCH"):
        verify_keypoint_evidence_set(altered_raw,digest(altered_raw),d,t,revision,pins)
    with pytest.raises(ValueError,match="EVIDENCE_SET_FIELDS"):
        verify_evidence_set(raw,digest(raw),d,t,revision,pins)
    changed=deepcopy(content)
    changed["instances"][0]["points"][0]["xy"]=[2.,1.]
    changed_raw,_=build_keypoint_evidence_set(d,t,revision,claims,changed)
    assert json_object(changed_raw)["revisionContentSha256"]!=envelope["revisionContentSha256"]
    envelope["landmarkContent"]=changed
    tampered=canonical(envelope)
    with pytest.raises(ValueError,match="EVIDENCE_SET_MISMATCH"):
        verify_keypoint_evidence_set(tampered,digest(tampered),d,t,revision,pins)


def test_policy_conflict_and_in_scope_coverage():
    d,t,revision=revision_fixture()
    first=kp_policy(d,t)
    altered=definition();altered["version"]=2
    second=kp_policy(d,t,domain="other",schema=altered)
    content=revision_content(d,t,revision,first)
    with pytest.raises(ValueError,match="CONFLICTING_POLICY_DEFINITION"):
        build_keypoint_evidence_set(d,t,revision,[claim(first),claim(second)],content)
    revision["objects"].append(dict(revision["objects"][0],id="other-1"))
    content["baseRevisionContentSha256"]=_revision(d,t,revision)[3]
    with pytest.raises(ValueError,match="INSTANCE_COVERAGE"):
        build_keypoint_evidence_set(d,t,revision,[claim(first)],content)
    all_content=revision_content(d,t,revision,first)
    all_content["instances"][1]["points"][0].update(state="UNKNOWN",xy=None)
    _,results=build_keypoint_evidence_set(d,t,revision,[claim(first)],all_content)
    assert results[digest(first)]["status"]=="BLOCKED"
    assert "KEYPOINT_UNKNOWN_VISIBILITY" in results[digest(first)]["reasons"]


def test_region_explicit_and_continuous_bbox_not_mask():
    d,t,revision=revision_fixture()
    first=kp_policy(d,t)
    revision["objects"][0]["points"]=[[1.25,0.],[7.,0.],[7.,3.],[1.25,3.]]
    content=revision_content(d,t,revision,first)
    # A point at x=1 sits in image but outside exact continuous support.
    _,result=build_keypoint_evidence_set(d,t,revision,[claim(first)],content)
    assert result[digest(first)]["reasons"]==["KEYPOINT_OUTSIDE_SUPPORT"]
    content["instances"][0]["regionRole"]="TRUE_SEGMENTATION"
    with pytest.raises(ValueError,match="REGION_PROOF_REQUIRED"):
        build_keypoint_evidence_set(d,t,revision,[claim(first)],content)
    revision["objects"][0]["points"]=[[0.,0.],[7.,0.],[3.,3.]]
    content=revision_content(d,t,revision,first)
    with pytest.raises(ValueError,match="SUPPORT_RECTANGLE"):
        build_keypoint_evidence_set(d,t,revision,[claim(first)],content)


def test_mixed_classification_only_and_legacy_segmentation_blocked():
    d,t,revision=revision_fixture()
    kp=kp_policy(d,t)
    content=revision_content(d,t,revision,kp)
    cls=build_policy(d,t,"CLASSIFICATION",domain="material",classification_mode="MULTI_LABEL",
        guideline_version="1",guideline_text="Classify.")
    cls_claim=(cls,digest(cls),{"classStates":{"001001000":"POSITIVE"},"domainComplete":True})
    _,results=build_keypoint_evidence_set(d,t,revision,[claim(kp),cls_claim],content)
    assert results[digest(cls)]["status"]=="CANDIDATE_READY"
    seg=build_policy(d,t,"INSTANCE_SEGMENTATION",domain="segment",guideline_version="1",guideline_text="Mask.")
    with pytest.raises(ValueError,match="LEGACY_PROFILE_BLOCKED"):
        build_keypoint_evidence_set(d,t,revision,[claim(kp),claim(seg)],content)


def test_stale_revision_and_negative_not_inferred_from_outside_scope():
    d,t,revision=revision_fixture()
    kp=kp_policy(d,t)
    content=revision_content(d,t,revision,kp)
    revision["annotationRevision"]+=1
    with pytest.raises(ValueError,match="BASE_REVISION_MISMATCH"):
        build_keypoint_evidence_set(d,t,revision,[claim(kp)],content)
    other=kp_policy(d,t,code=HEALTHY_CODE)
    empty=revision_content(d,t,revision,other)
    _,result=build_keypoint_evidence_set(d,t,revision,[claim(other,negative=True)],empty)
    assert result[digest(other)]["status"]=="BLOCKED"
    assert not result[digest(other)]["trainingEligible"]


def test_actual_current_draft_candidate_never_persists_or_publishes(tmp_path):
    from PIL import Image
    from backend.studio.db import transaction,preview_readonly_scope
    from backend.studio.mock_catalog import MockCatalog,workspace_for
    from backend.studio.mock_intake import MockIntake
    from backend.studio.project_taxonomy import TaxonomyAuthority,TaxonomyCache,TAXONOMY_ADMINS
    from backend.studio.service import Studio,ConflictError
    from backend.studio.source_local import register
    from backend.studio.cv2d_revision_draft import (
        _context,prepare_keypoint_task_draft,save_task_draft,save_runtime_geometry_draft,
    )
    from backend.studio.cv2d_policy_authority import publish

    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        MockIntake(studio,session,authority)
        d,t=TaxonomyAuthority(authority).current(session)
        cache=TaxonomyCache(studio,session,authority);cache.store(d,t)
        path=tmp_path/"root.png";Image.new("RGB",(7,3),(10,20,30)).save(path)
        root=studio.import_file(path);identifier=root["id"]
        studio.bind_project_taxonomy(cache,d,identifier,["PL-LEAF"])
        register(studio,session,authority,identifier,confirmed=True)
        draft=studio.save(identifier,0,[{"id":"obj","categoryId":"PL-DAMAGE",
                                        "points":[[0,0],[7,0],[7,3],[0,3]]}])
        expected=draft["revision"]
        raw=kp_policy(d,t)
        with preview_readonly_scope(),transaction(studio.db_path) as db:
            _,revision,_=_context(studio,db,session,authority,identifier,expected,d,t)
        content=revision_content(d,t,revision,raw)

        def snapshot():
            with transaction(studio.db_path) as local,transaction(authority.db) as remote:
                sql=(tuple(local.iterdump()),tuple(remote.iterdump()),
                     local.execute("PRAGMA user_version").fetchone()[0],
                     remote.execute("PRAGMA user_version").fetchone()[0])
            files=tuple(sorted((str(p.relative_to(authority.root)),digest(p.read_bytes()))
                for p in authority.root.rglob("*") if p.is_file()
                and p!=studio.workspace/".studio.lock"
                and not p.name.endswith((".sqlite3","-wal","-shm","-journal"))))
            return sql,files
        before=snapshot()
        candidate=prepare_keypoint_task_draft(studio,session,authority,identifier,expected,[claim(raw)],content)
        assert candidate["policyAuthority"]=="UNAPPROVED_DRAFT"
        assert candidate["results"][digest(raw)]["status"]=="CANDIDATE_READY"
        assert not candidate["trainingEligible"] and not candidate["reviewVerified"]
        assert snapshot()==before
        assert verify_keypoint_evidence_set(candidate["evidence"],candidate["evidenceSha256"],
            d,t,revision,{digest(raw):raw})==candidate["results"]
        # The existing real publication/save entry points fail closed until
        # the new storage capability is admitted, including rollback.
        admin=next(k for k,v in TAXONOMY_ADMINS.items() if v==session.project_id)
        with pytest.raises(ValueError,match="UNKNOWN_PROFILE"):
            publish(authority,admin,raw)
        assert snapshot()==before
        with pytest.raises(ValueError,match="UNKNOWN_PROFILE"):
            save_task_draft(studio,session,authority,identifier,expected,[claim(raw)])
        assert snapshot()==before
        with pytest.raises(ValueError,match="UNKNOWN_PROFILE"):
            save_runtime_geometry_draft(studio,session,authority,identifier,expected,
                draft["objects"],[claim(raw)],{"obj":{"intent":"AXIS_ALIGNED_BOUND","sourceTool":"BOX"}},
                migrate=True)
        assert snapshot()==before
        studio.save(identifier,expected,draft["objects"])
        with pytest.raises(ConflictError):
            prepare_keypoint_task_draft(studio,session,authority,identifier,expected,[claim(raw)],content)


@pytest.mark.parametrize("profile,expected", [
    ("CLASSIFICATION","64144da5ddfa55fd772141036200321cbd66c63d74130081b43544181b19144f"),
    ("OBJECT_DETECTION","10cbc1f1e72b22cb3b1a9f02cfcaf7d5eb5d0d1f4fc1a7d38d557669f856ba93"),
    ("INSTANCE_SEGMENTATION","bf11a9797fbcda5ab93049caca2772aec53c4b6a09a61f5b55e622cc9a19889e"),
    ("SEMANTIC_SEGMENTATION","737d2fa9d8c0631cb3b86bf26d6d747d9706756cb0b2fbb307dfbb61af12d68b"),
    ("ANOMALY_DETECTION","1f4ea561bb030c2b4d9ff30e2d0cc117fb77348aa7ad4554869bac89fb6324c1"),
    ("ORIENTED_BOUNDING_BOX","fcd98f3936b9312d8671dbcc6e9eb7d3d35fa7a164a532b4ee5bf87343a82f97"),
])
def test_legacy_policy_refactor_preserves_exact_baseline(profile,expected):
    # Exact SHA obtained by executing the unchanged compiler on main f338bfc.
    d,t,_=revision_fixture()
    raw=build_policy(d,t,profile,domain="golden",guideline_version="1",
        guideline_text="Legacy golden policy",classification_mode="MULTI_LABEL" if profile=="CLASSIFICATION" else None)
    assert digest(raw)==expected
    assert verify_policy(raw,expected,d,t)["taskProfile"]==profile


@pytest.mark.parametrize("filename,version", [
    ("studio.sqlite3",13),("studio.sqlite3",14),("studio.sqlite3",15),
    ("mock-authority.sqlite3",1),
])
@pytest.mark.parametrize("wal",[False,True])
def test_reserved_keypoint_physical_versions_still_reject_before_mutable_open(tmp_path,monkeypatch,filename,version,wal):
    import sqlite3
    from contextlib import closing
    from backend.studio import db
    path=tmp_path/filename
    with closing(sqlite3.connect(path)) as setup:
        setup.execute("CREATE TABLE sentinel(id INTEGER)")
        setup.commit()
        if wal:
            setup.execute("PRAGMA journal_mode=WAL")
            setup.execute("PRAGMA wal_autocheckpoint=0")
            setup.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        setup.execute(f"PRAGMA user_version={version}")
        setup.commit()
        walpath=path.with_name(filename+"-wal")
        initial=path.read_bytes()
        wal_initial=walpath.read_bytes() if wal else None
        original=sqlite3.connect
        calls=[]
        def traced(*args,**kwargs):
            calls.append((str(args[0]),kwargs.get("uri",False)))
            return original(*args,**kwargs)
        with monkeypatch.context() as m:
            m.setattr(sqlite3,"connect",traced)
            with pytest.raises(ValueError):
                db.connect(path)
            with pytest.raises(ValueError),db.transaction(path,write=True):
                pytest.fail("unsupported schema allowed mutable transaction")
            with db.preview_readonly_scope(),pytest.raises(ValueError):
                db.connect(path)
        assert calls==[(path.absolute().as_uri()+"?mode=ro",True)]*3
        assert path.read_bytes()==initial
        if wal:
            assert walpath.read_bytes()==wal_initial


def test_isolated_keypoint_snapshot_first_atomic_revision_and_failure_boundaries(tmp_path):
    import sqlite3
    from contextlib import closing
    from PIL import Image
    from backend.studio.db import transaction,preview_readonly_scope,connect,keypoint_readonly_scope
    from backend.studio.mock_catalog import MockCatalog,workspace_for
    from backend.studio.mock_intake import MockIntake
    from backend.studio.project_taxonomy import TaxonomyAuthority,TaxonomyCache
    from backend.studio.service import Studio
    from backend.studio.source_local import register
    from backend.studio.cv2d_revision_draft import _context
    from backend.studio.authority_recovery import backup_authority
    from backend.studio.cv2d_keypoint_storage import persist_keypoint_snapshot,read_keypoint_snapshot

    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    workspace=workspace_for(authority.root,session)
    with Studio(workspace) as studio:
        MockIntake(studio,session,authority)
        d,t=TaxonomyAuthority(authority).current(session)
        cache=TaxonomyCache(studio,session,authority);cache.store(d,t)
        path=tmp_path/"root.png";Image.new("RGB",(7,3),(10,20,30)).save(path)
        root=studio.import_file(path);identifier=root["id"]
        studio.bind_project_taxonomy(cache,d,identifier,["PL-LEAF"])
        register(studio,session,authority,identifier,confirmed=True)
        draft=studio.save(identifier,0,[{"id":"obj","categoryId":"PL-DAMAGE",
                                        "points":[[0,0],[7,0],[7,3],[0,3]]}])
        expected=draft["revision"]
        policy=kp_policy(d,t)
        with preview_readonly_scope(),transaction(studio.db_path) as db:
            _,revision,_=_context(studio,db,session,authority,identifier,expected,d,t)
        content=revision_content(d,t,revision,policy)
    backup=tmp_path/"backup"
    anchor=backup_authority(authority.root,backup,owner="qualification",offline=True)["manifestSha256"]
    frozen={p.relative_to(backup):digest(p.read_bytes()) for p in backup.rglob("*") if p.is_file()}
    kwargs=dict(owner="qualification",session=session,identifier=identifier,expected=expected,
                claims=[claim(policy)],content=content)

    for phase in ("BEFORE_AUTHORITY_FENCE","AFTER_AUTHORITY_FENCE","AFTER_WORKSPACE_COMMIT",
                  "REOPENED","BEFORE_PUBLISH"):
        destination=tmp_path/("failure-"+phase)
        def fail(current):
            if current==phase:
                raise RuntimeError("injected "+phase)
        with pytest.raises(RuntimeError,match="injected"):
            persist_keypoint_snapshot(backup,destination,anchor,checkpoint=fail,**kwargs)
        assert not destination.exists()
        assert not list(tmp_path.glob(".keypoint-restore-*"))
        assert {p.relative_to(backup):digest(p.read_bytes()) for p in backup.rglob("*") if p.is_file()}==frozen

    destination=tmp_path/"keypoints"
    result=persist_keypoint_snapshot(backup,destination,anchor,**kwargs)
    assert result["revision"]==expected+1 and result["workspaceVersion"]==13
    assert result["authorityVersion"]==1 and not result["trainingEligible"]
    copied=destination/"scopes"/workspace.name/"studio.sqlite3"
    for filename,version in ((copied,13),(destination/"mock-authority.sqlite3",1)):
        before=filename.read_bytes()
        with pytest.raises(ValueError):
            connect(filename)
        assert filename.read_bytes()==before
        with closing(sqlite3.connect(filename.absolute().as_uri()+"?mode=ro",uri=True)) as db:
            assert db.execute("PRAGMA user_version").fetchone()[0]==version
    with closing(sqlite3.connect(copied.absolute().as_uri()+"?mode=ro",uri=True)) as db:
        evidence,evidence_sha=db.execute("SELECT evidence,evidence_sha FROM cv2d_revision_drafts WHERE asset_id=? AND revision=?",
                                       (identifier,expected+1)).fetchone()
        assert digest(evidence)==evidence_sha==result["evidenceSha256"]
        assert json_object(evidence)["landmarkContent"]["instances"]==content["instances"]
        assert db.execute("SELECT COUNT(*) FROM annotation_revisions WHERE asset_id=?",(identifier,)).fetchone()[0]==2
    replay=read_keypoint_snapshot(destination,session,identifier,expected+1,evidence_sha)
    assert replay["evidence"]==evidence and replay["results"]==result["results"]
    with pytest.raises(ValueError,match="KEYPOINT_EXPECTED_EVIDENCE"):
        read_keypoint_snapshot(destination,session,identifier,expected+1,"0"*64)
    with keypoint_readonly_scope(copied,destination/"mock-authority.sqlite3"):
        with pytest.raises(PermissionError),transaction(copied,write=True):
            pytest.fail("read capability allowed write transaction")
        with closing(connect(copied)) as db:
            with pytest.raises(sqlite3.OperationalError):
                db.execute("PRAGMA user_version=7")
    with pytest.raises(ValueError):
        connect(copied)
    sentinel=copied.parent/".studio.lock"
    if sentinel.exists():
        before=sentinel.stat()
        with pytest.raises(ValueError):
            Studio(copied.parent)
        after=sentinel.stat()
        assert (before.st_size,before.st_mtime_ns)==(after.st_size,after.st_mtime_ns)
    else:
        with pytest.raises(ValueError):
            Studio(copied.parent)
        assert not sentinel.exists()
    head=_exercise_persistent_history(destination,session,identifier,result)
    _exercise_native_keypoint_editor(destination,session,identifier,head)
    with Studio(workspace) as studio:
        assert studio.get_asset(identifier)["revision"]==expected
    assert {p.relative_to(backup):digest(p.read_bytes()) for p in backup.rglob("*") if p.is_file()}==frozen


def _exercise_persistent_history(root,session,identifier,first):
    from backend.studio.cv2d_keypoint_storage import (
        read_keypoint_snapshot,read_keypoint_history_revision,read_keypoint_history,
        save_keypoint_revision,restore_keypoint_revision)
    from backend.studio.authority_recovery import _key
    from filelock import FileLock,Timeout
    from contextlib import closing
    import sqlite3
    from backend.studio.db import preview_readonly_scope
    n=first["revision"]; sha=first["evidenceSha256"]
    workspace=root/"scopes"/_key(session.user_id,session.project_id)
    db_path=workspace/"studio.sqlite3"
    first=read_keypoint_snapshot(root,session,identifier,n,sha)
    initial=json_object(first["evidence"])["landmarkContent"]
    content=deepcopy(initial)
    content["instances"][0]["points"][0]["xy"]=[2.,1.]
    content["instances"][0]["points"][0]["state"]="OCCLUDED_LABELED"
    authority_bytes=(root/"mock-authority.sqlite3").read_bytes()
    def snapshot():
        with closing(sqlite3.connect(db_path)) as db:
            return list(db.iterdump())
    before=snapshot()
    def fail(phase):
        assert phase=="BEFORE_COMMIT"
        raise RuntimeError("history rollback")
    with pytest.raises(RuntimeError,match="history rollback"):
        save_keypoint_revision(root,session,identifier,n,sha,content,checkpoint=fail)
    assert snapshot()==before
    with preview_readonly_scope(),pytest.raises(PermissionError,match="COCO_PREVIEW_WRITE_FORBIDDEN"):
        save_keypoint_revision(root,session,identifier,n,sha,content)
    assert snapshot()==before
    with closing(sqlite3.connect(db_path)) as db:
        version=db.execute("PRAGMA user_version").fetchone()[0]
    if version==13:
        import subprocess,sys
        child="""import os,sys,json
from backend.studio.mock_catalog import MockSession
from backend.studio.cv2d_keypoint_storage import save_keypoint_revision
root,user,project,identifier,n,sha,content=sys.argv[1:]
save_keypoint_revision(root,MockSession(user,project),identifier,int(n),sha,json.loads(content),
                       checkpoint=lambda phase:os._exit(73))
"""
        crashed=subprocess.run([sys.executable,"-c",child,str(root),session.user_id,session.project_id,
                                identifier,str(n),sha,canonical(content).decode()],capture_output=True,timeout=60)
        assert crashed.returncode==73,crashed.stderr.decode()
        # Reopen through the real R9 reader before any raw writable observer
        # can recover the transaction; no application history was committed.
        assert read_keypoint_snapshot(root,session,identifier,n,sha)==first
        assert snapshot()==before
    with FileLock(str(workspace/".studio.lock"),timeout=0):
        with pytest.raises(Timeout):
            save_keypoint_revision(root,session,identifier,n,sha,content)
    with pytest.raises(ValueError,match="KEYPOINT_EXPECTED_EVIDENCE"):
        save_keypoint_revision(root,session,identifier,n,"0"*64,content)
    assert snapshot()==before
    invalid=deepcopy(content)
    invalid["instances"][0]["points"][0]["xy"]=[-1.,1.]
    with pytest.raises(ValueError):
        save_keypoint_revision(root,session,identifier,n,sha,invalid)
    assert snapshot()==before
    second=save_keypoint_revision(root,session,identifier,n,sha,content)
    assert second["revision"]==n+1
    assert json_object(second["evidence"])["landmarkContent"]["instances"]==content["instances"]
    with pytest.raises(Exception,match="Ревизия изменилась"):
        save_keypoint_revision(root,session,identifier,n,sha,content)
    historical=read_keypoint_history_revision(root,session,identifier,n+1,second["evidenceSha256"],
                                             target_revision=n,target_evidence_sha=sha)
    assert historical["evidence"]==first["evidence"]
    with pytest.raises(ValueError,match="KEYPOINT_EXPECTED_EVIDENCE"):
        restore_keypoint_revision(root,session,identifier,n+1,second["evidenceSha256"],
                                  target_revision=n,target_evidence_sha="0"*64)
    undo=restore_keypoint_revision(root,session,identifier,n+1,second["evidenceSha256"],
                                   target_revision=n,target_evidence_sha=sha)
    assert undo["revision"]==n+2
    assert json_object(undo["evidence"])["landmarkContent"]["instances"]==initial["instances"]
    redo=restore_keypoint_revision(root,session,identifier,n+2,undo["evidenceSha256"],
                                   target_revision=n+1,target_evidence_sha=second["evidenceSha256"])
    assert redo["revision"]==n+3
    assert read_keypoint_snapshot(root,session,identifier,n+3,redo["evidenceSha256"])==redo
    assert json_object(redo["evidence"])["landmarkContent"]["instances"]==content["instances"]
    assert redo.get("isteAncestor")==first.get("isteAncestor")
    page=read_keypoint_history(root,session,identifier,n+3,redo["evidenceSha256"],limit=2)
    assert [e["revision"] for e in page["entries"]]==[n+3,n+2]
    tail=read_keypoint_history(root,session,identifier,n+3,redo["evidenceSha256"],
                               before=page["nextBefore"],limit=2)
    assert [e["evidenceSha256"] for e in tail["entries"]]==[second["evidenceSha256"],sha]
    assert tail["nextBefore"] is None
    assert (root/"mock-authority.sqlite3").read_bytes()==authority_bytes
    with closing(sqlite3.connect(db_path)) as db:
        observed=list(db.iterdump())
        assert set(before)<=set(observed)
        assert db.execute("SELECT COUNT(*) FROM annotation_revisions WHERE asset_id=? AND revision>?",
                          (identifier,n)).fetchone()[0]==3
    _exercise_fenced_recovery(root,session,identifier,first,redo)
    return redo


def _exercise_fenced_recovery(root,session,identifier,first,head):
    from backend.studio.cv2d_keypoint_storage import (backup_keypoint_authority,restore_keypoint_authority,
        read_keypoint_snapshot,read_keypoint_history_revision,restore_keypoint_revision)
    from backend.studio.authority_recovery import backup_authority,restore_authority,_key
    from backend.studio.content_store import ContentStore
    from backend.studio import cv2d_keypoint_storage as storage
    from filelock import FileLock,Timeout
    from contextlib import closing
    import sqlite3
    import shutil
    parent=root.parent
    bundle=parent/(root.name+"-r9-bundle")
    restored=parent/(root.name+"-r9-reopened")
    db=root/"scopes"/_key(session.user_id,session.project_id)/"studio.sqlite3"
    def dump(path):
        with closing(sqlite3.connect(path.absolute().as_uri()+"?mode=ro",uri=True)) as conn:
            return list(conn.iterdump()),conn.execute("PRAGMA user_version").fetchone()[0]
    snapshots={p.relative_to(root):dump(p) for p in root.rglob("*.sqlite3")}
    with pytest.raises(ValueError):
        backup_authority(root,bundle,owner="qualification",offline=True)
    assert not bundle.exists()
    with FileLock(str(db.parent/".studio.lock"),timeout=0):
        with pytest.raises(Timeout):
            backup_keypoint_authority(root,bundle,owner="qualification",offline=True)
    assert not bundle.exists()
    if snapshots[db.relative_to(root)][1]==13:
        import subprocess,sys
        run=subprocess.run([sys.executable,"-m","backend.studio.authority_recovery","backup",str(root),str(bundle),
                            "--owner","qualification","--offline","--keypoint"],capture_output=True,timeout=60)
        assert run.returncode==0,run.stderr.decode(errors="replace")
        report=json_object(run.stdout)
    else:
        report=backup_keypoint_authority(root,bundle,owner="qualification",offline=True)
    anchor=report["manifestSha256"]
    frozen={p.relative_to(bundle):digest(p.read_bytes()) for p in bundle.rglob("*") if p.is_file()}
    with pytest.raises(ValueError):
        restore_authority(bundle,restored,anchor,owner="qualification")
    assert not restored.exists()
    with pytest.raises(ValueError,match="manifest SHA-256"):
        restore_keypoint_authority(bundle,restored,"0"*64,owner="qualification")
    assert not restored.exists()
    old_rebuild=storage._rebuild_recovery_cas
    def fail(*args):
        old_rebuild(*args)
        raise RuntimeError("R9 CAS recovery interruption")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(storage,"_rebuild_recovery_cas",fail)
        with pytest.raises(RuntimeError,match="CAS recovery interruption"):
            restore_keypoint_authority(bundle,restored,anchor,owner="qualification")
    assert not restored.exists()
    assert not list(parent.glob(".keypoint-recovery-*"))
    if snapshots[db.relative_to(root)][1]==13:
        crash_restore="""import os,sys
from backend.studio import cv2d_keypoint_storage as storage
storage._publish_no_replace=lambda *a:os._exit(73)
storage.restore_keypoint_authority(sys.argv[1],sys.argv[2],sys.argv[3],owner="qualification")
"""
        crashed=subprocess.run([sys.executable,"-c",crash_restore,str(bundle),str(restored),anchor],
                               capture_output=True,timeout=60)
        assert crashed.returncode==73,crashed.stderr.decode(errors="replace")
        assert not restored.exists()
        abandoned=set(parent.glob(".keypoint-recovery-*"))
        assert len(abandoned)==1
        run=subprocess.run([sys.executable,"-m","backend.studio.authority_recovery","restore",str(bundle),str(restored),
                            "--owner","qualification","--manifest-sha256",anchor,"--keypoint"],capture_output=True,timeout=60)
        assert run.returncode==0,run.stderr.decode(errors="replace")
        result=json_object(run.stdout)
        assert set(parent.glob(".keypoint-recovery-*"))==abandoned
    else:
        result=restore_keypoint_authority(bundle,restored,anchor,owner="qualification")
    assert result["verifiedKeypointRevisions"]==4
    assert result["trainingEligible"] is False and result["liveAuthorityOverwritten"] is False
    assert {p.relative_to(restored):dump(p) for p in restored.rglob("*.sqlite3")}==snapshots
    manifest=json_object((bundle/"manifest.json").read_bytes())
    for key,entry in manifest["scopes"].items():
        ws=restored/"scopes"/key
        assert digest((ws/"studio.sqlite3").read_bytes())==entry["sha256"]
        store=ContentStore(ws/"objects")
        for sha,size in entry["cas"].items():
            assert store.verify(sha,expected_size=size)==size
    assert digest((restored/"mock-authority.sqlite3").read_bytes())==manifest["authority"]["sha256"]
    assert read_keypoint_snapshot(restored,session,identifier,head["revision"],head["evidenceSha256"])==head
    assert read_keypoint_history_revision(restored,session,identifier,head["revision"],head["evidenceSha256"],
        target_revision=first["revision"],target_evidence_sha=first["evidenceSha256"])==first
    if snapshots[db.relative_to(root)][1]==13:
        # The first write after a closed DELETE-mode snapshot must establish
        # WAL before the transaction. Kill the real writer before commit and
        # reopen by the fenced reader, not a raw writable recovery observer.
        import subprocess,sys
        script="""import os,sys
from backend.studio.mock_catalog import MockSession
from backend.studio.cv2d_keypoint_storage import restore_keypoint_revision
root,u,p,aid,n,sha,t,target_sha=sys.argv[1:]
restore_keypoint_revision(root,MockSession(u,p),aid,int(n),sha,target_revision=int(t),
                          target_evidence_sha=target_sha,checkpoint=lambda phase:os._exit(73))
"""
        crashed=subprocess.run([sys.executable,"-c",script,str(restored),session.user_id,session.project_id,
            identifier,str(head["revision"]),head["evidenceSha256"],str(first["revision"]),first["evidenceSha256"]],
            capture_output=True,timeout=60)
        assert crashed.returncode==73,crashed.stderr.decode(errors="replace")
        assert read_keypoint_snapshot(restored,session,identifier,head["revision"],head["evidenceSha256"])==head
    appended=restore_keypoint_revision(restored,session,identifier,head["revision"],head["evidenceSha256"],
                                     target_revision=first["revision"],target_evidence_sha=first["evidenceSha256"])
    assert appended["revision"]==head["revision"]+1
    assert read_keypoint_snapshot(restored,session,identifier,appended["revision"],appended["evidenceSha256"])==appended
    assert {p.relative_to(root):dump(p) for p in root.rglob("*.sqlite3")}==snapshots
    assert {p.relative_to(bundle):digest(p.read_bytes()) for p in bundle.rglob("*") if p.is_file()}==frozen
    # Independent manifest is mandatory, but even a newly rehashed manifest
    # cannot turn invalid typed historical point evidence into valid history.
    forged=parent/(root.name+"-r9-forged")
    shutil.copytree(bundle,forged)
    key=_key(session.user_id,session.project_id)
    path=forged/"scopes"/(key+".sqlite3")
    with closing(sqlite3.connect(path)) as conn:
        trigger=conn.execute("SELECT sql FROM sqlite_master WHERE name='cv2d_revision_drafts_no_update'").fetchone()[0]
        conn.execute("DROP TRIGGER cv2d_revision_drafts_no_update")
        bad=json_object(first["evidence"])
        bad["landmarkContent"]["instances"][0]["points"][0]["xy"]=[-5,1]
        raw=canonical(bad)
        conn.execute("UPDATE cv2d_revision_drafts SET evidence=?,evidence_sha=? WHERE asset_id=? AND revision=?",
                     (raw,digest(raw),identifier,first["revision"]))
        conn.execute(trigger);conn.commit()
    manifest["scopes"][key].update(sha256=digest(path.read_bytes()),sizeBytes=path.stat().st_size)
    raw=canonical(manifest)
    (forged/"manifest.json").write_bytes(raw)
    refused=parent/(root.name+"-r9-refused")
    with pytest.raises(ValueError,match="Restore CV2D revision evidence mismatch"):
        restore_keypoint_authority(forged,refused,digest(raw),owner="qualification")
    assert not refused.exists()
    if snapshots[db.relative_to(root)][1]==13:
        # A self-rehashed closed bundle must not hide an interior point
        # history gap, even if all surviving candidate rows verify.
        shutil.copyfile(bundle/"scopes"/(key+".sqlite3"),path)
        with closing(sqlite3.connect(path)) as conn:
            trigger=conn.execute("SELECT sql FROM sqlite_master WHERE name='cv2d_revision_drafts_no_delete'").fetchone()[0]
            conn.execute("DROP TRIGGER cv2d_revision_drafts_no_delete")
            conn.execute("DELETE FROM cv2d_revision_drafts WHERE asset_id=? AND revision=?",
                         (identifier,first["revision"]+1))
            conn.execute(trigger);conn.commit()
        manifest["scopes"][key].update(sha256=digest(path.read_bytes()),sizeBytes=path.stat().st_size)
        raw=canonical(manifest)
        (forged/"manifest.json").write_bytes(raw)
        verify_pair=storage._verify_recovery_pair
        prior_staging=set(parent.glob(".keypoint-recovery-*"))
        def check_rejected_pair(staging,*,checkpoint):
            try:
                return verify_pair(staging,checkpoint=checkpoint)
            except ValueError as exc:
                if str(exc)=="KEYPOINT_RECOVERY_HISTORY_GAP":
                    # Keep the exception (and its traceback) alive. A leaked
                    # SQLite statement retains a read lock despite connection
                    # close; Windows also prevents staging-file deletion.
                    for database in staging.rglob("*.sqlite3"):
                        with closing(sqlite3.connect(database,timeout=0)) as probe:
                            probe.execute("BEGIN EXCLUSIVE")
                            probe.rollback()
                raise
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(storage,"_verify_recovery_pair",check_rejected_pair)
            with pytest.raises(ValueError,match="KEYPOINT_RECOVERY_HISTORY_GAP"):
                restore_keypoint_authority(forged,refused,digest(raw),owner="qualification")
        assert not refused.exists()
        assert set(parent.glob(".keypoint-recovery-*"))==prior_staging


@pytest.mark.parametrize("physical,family",[(13,7),(14,8),(15,9)])
def test_keypoint_physical_fence_is_sticky(physical,family):
    import sqlite3
    from contextlib import closing
    from backend.studio.db import workspace_schema_family,set_workspace_schema_family
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute(f"PRAGMA user_version={physical}")
        assert workspace_schema_family(db)==family
        set_workspace_schema_family(db,family)
        assert db.execute("PRAGMA user_version").fetchone()[0]==physical
        if family>7:
            with pytest.raises(ValueError,match="KEYPOINT_SCHEMA_DOWNGRADE"):
                set_workspace_schema_family(db,family-1)
            assert db.execute("PRAGMA user_version").fetchone()[0]==physical


@pytest.mark.parametrize("target_family,retained_family,with_observations",[(7,9,False),(8,7,False),(9,8,False),(9,8,True)])
def test_keypoint_snapshot_mixed_scope_preserves_actual_intent_and_iste(tmp_path,target_family,retained_family,with_observations):
    import sqlite3
    from contextlib import closing
    import numpy as np
    from PIL import Image
    from backend.studio.db import connect,transaction,preview_readonly_scope,migrate_mock_archive_digest
    from backend.studio.mock_catalog import MockCatalog,workspace_for
    from backend.studio.mock_intake import MockIntake
    from backend.studio.project_taxonomy import TaxonomyAuthority,TaxonomyCache
    from backend.studio.service import Studio
    from backend.studio.source_local import register
    from backend.studio.cv2d_revision_draft import (_context,save_runtime_geometry_draft,
        build_iste_operation_chain,read_runtime_iste_chain)
    from backend.studio.cv2d_policy_authority import publish
    from backend.studio.segmentation import Proposal,Prompts
    from backend.studio.ai_provenance import prepare_iste,iste_intent_claims
    from backend.studio.cv2d_geometry import iste_region_candidate
    from backend.studio.authority_recovery import backup_authority
    from backend.studio.cv2d_keypoint_storage import persist_keypoint_snapshot,read_keypoint_snapshot

    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    if with_observations:
        from backend.studio.project_taxonomy import snapshot_bytes
        from backend.studio.typed_attributes import OBSERVATION_STATES
        registry=TaxonomyAuthority(authority)
        row,(_,raw)=registry.admin_current("taxonomy-admin-plants")
        value=json_object(raw);value["taxonomyVersion"]="2.0.0"
        value["attributeDefinitions"]=[dict(attributeId="AU-demo",name="AU-demo",scope="INSTANCE",
            categoryIds=["PL-DAMAGE"],type="ENUM",required=False,
            constraints={"options":list(OBSERVATION_STATES)},augmentationPolicy="REVIEW")]
        registry.activate("taxonomy-admin-plants",row["generation"],snapshot_bytes(value))
    session=MockSession("annotator-a","plants")
    other=MockSession("annotator-b","plants")
    workspaces={member:workspace_for(authority.root,member) for member in (session,other)}
    snapshots={}
    legacy_assets={}
    tables=("annotation_revisions","cv2d_revision_drafts","geometry_intent_evidence","iste_revision_evidence")

    def rows(db,table):
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():
            return set()
        return {tuple(r) for r in db.execute("SELECT * FROM "+table)}

    def add_asset(studio,member,cache,d,filename,color):
        path=tmp_path/filename
        Image.new("RGB",(64,48),color).save(path)
        aid=studio.import_file(path)["id"]
        studio.bind_project_taxonomy(cache,d,aid,["PL-LEAF"])
        register(studio,member,authority,aid,confirmed=True)
        return aid

    for i,(member,family) in enumerate(((session,target_family),(other,retained_family))):
        with Studio(workspaces[member]) as studio:
            MockIntake(studio,member,authority)
            d,t=TaxonomyAuthority(authority).current(member)
            cache=TaxonomyCache(studio,member,authority);cache.store(d,t)
            aid=add_asset(studio,member,cache,d,f"point-{i}.png",(10+i,20,30))
            draft=studio.save(aid,0,[{"id":"obj","categoryId":"PL-DAMAGE",
                                     "points":[[0,0],[64,0],[64,48],[0,48]]}])
            if member==session:
                identifier,expected=aid,draft["revision"]
                policy=kp_policy(d,t)
                with preview_readonly_scope(),transaction(studio.db_path) as db:
                    _,revision,_=_context(studio,db,member,authority,aid,expected,d,t)
                content=revision_content(d,t,revision,policy)
            if family>=8:
                legacy=add_asset(studio,member,cache,d,f"legacy-{i}.png",(42+i,20,30))
                base=studio.save(legacy,0,[])
                if family==8:
                    raw=build_policy(d,t,"OBJECT_DETECTION",domain="r9-retained-intent",
                        guideline_version="1",guideline_text="Confirm bounding region.")
                    sha=publish(authority,"taxonomy-admin-plants",raw)
                    facts=[(raw,sha,{"objectCoverage":"COMPLETE","negativeConfirmed":False})]
                    obj={"id":"legacy","categoryId":"PL-DAMAGE","points":[[0,0],[20,0],[20,20],[0,20]]}
                    hints={"legacy":{"intent":"AXIS_ALIGNED_BOUND","sourceTool":"BOX"}}
                    saved=save_runtime_geometry_draft(studio,member,authority,legacy,base["revision"],
                        [obj],facts,hints,migrate=True)["asset"]
                else:
                    raw=build_policy(d,t,"SEMANTIC_SEGMENTATION",domain="r9-retained-iste",
                        guideline_version="1",guideline_text="Confirm territory.")
                    sha=publish(authority,"taxonomy-admin-plants",raw)
                    facts=[(raw,sha,{"pixelCoverage":"FOREGROUND_ONLY"})]
                    base=save_runtime_geometry_draft(studio,member,authority,legacy,base["revision"],
                        [],facts,{},migrate=True)["asset"]
                    identity,_=studio.segmentation_input(legacy)
                    categories={"PL-DAMAGE":"A","PL-HEALTHY":"B"}
                    mask=np.zeros((48,64),np.uint8);mask[3:10,3:10]=1
                    proposal=Proposal.from_mask(identity,"PL-DAMAGE",mask,"grabcut","fixture",.8)
                    prompts=Prompts(((4.,5.,1),))
                    after=iste_region_candidate([],proposal.object(),64,48,categories,{},set(),"protect",
                        proposal=proposal,prompts=prompts,expected_image=identity)["objects"]
                    evidence=prepare_iste(proposal,prompts,"protect",set(),sha,[],after)
                    chain,chain_sha,final,intent=build_iste_operation_chain(identity,d.sha256,sha,categories,
                        [],{},set(),[{"kind":"AI","evidence":evidence}])
                    saved=save_runtime_geometry_draft(studio,member,authority,legacy,base["revision"],
                        final,facts,intent,iste_policy_sha=sha,iste_chain=(chain,chain_sha))["asset"]
                    assert read_runtime_iste_chain(studio,member,authority,legacy,saved["revision"])==(chain,chain_sha)
                legacy_assets[member]=(legacy,saved["revision"])
                if member==session and family>=8:
                    from backend.studio.cv2d_revision_draft import prepare_keypoint_task_draft
                    with preview_readonly_scope(),transaction(studio.db_path) as db:
                        _,legacy_revision,_=_context(studio,db,member,authority,legacy,saved["revision"],d,t)
                    legacy_content=revision_content(d,t,legacy_revision,policy)
                    if family==9:
                        for item in legacy_content["instances"]:
                            item["regionRole"]="TRUE_SEGMENTATION"
                            for point in item["points"]:
                                point["xy"]=[4.,5.]
                    prepared=prepare_keypoint_task_draft(studio,member,authority,legacy,saved["revision"],
                                                         [claim(policy)],legacy_content)
                    assert set(prepared["results"])=={sha,digest(policy)}
                    prepared_value=json_object(prepared["evidence"])
                    assert prepared_value["schemaVersion"]==(
                        "CV2D_KEYPOINT_EVIDENCE_SET_CANDIDATE_3" if family==9 else
                        "CV2D_KEYPOINT_EVIDENCE_SET_CANDIDATE_2")
                    if family==9:
                        assert prepared_value["isteAncestor"]["isteEvidenceSha256"]==chain_sha
                        with transaction(studio.db_path,write=True) as db:
                            with pytest.raises(ValueError,match="KEYPOINT_ISTE_POINT_ONLY_REQUIRED"):
                                studio._insert_revision(db,legacy,saved["revision"]+1,"DRAFT",saved["objects"],
                                    "local-annotator",intent_write=True,
                                    keypoint_iste_ancestor=prepared_value["isteAncestor"])
                    legacy_policy_sha=sha
                    legacy_facts=facts[0][2]
                    replacements=({"pixelCoverage":"UNKNOWN"},) if family==9 else (
                        {"objectCoverage":"PARTIAL","negativeConfirmed":False},
                        {"objectCoverage":"COMPLETE","negativeConfirmed":0})
                    for replacement in replacements:
                        with pytest.raises(ValueError,match="KEYPOINT_LEGACY_CLAIM_REPLACEMENT"):
                            prepare_keypoint_task_draft(studio,member,authority,legacy,saved["revision"],
                                [claim(policy),(raw,sha,replacement)],legacy_content)
                    assert studio.get_asset(legacy)==saved
            with transaction(studio.db_path,write=True) as db:
                # Exercise both historical 7/8/9 and archive-extended 10/11/12.
                if i:
                    migrate_mock_archive_digest(db)
                assert db.execute("PRAGMA user_version").fetchone()[0]==family+3*i
                snapshots[member]={table:rows(db,table) for table in tables}

    backup=tmp_path/"backup"
    anchor=backup_authority(authority.root,backup,owner="qualification",offline=True)["manifestSha256"]
    frozen={p.relative_to(backup):digest(p.read_bytes()) for p in backup.rglob("*") if p.is_file()}
    kwargs=dict(owner="qualification",session=session,identifier=identifier,expected=expected,
                claims=[claim(policy)],content=content)

    def fail(phase):
        if phase=="AFTER_RETAINED_SCOPE_COMMIT":
            raise RuntimeError("retained scope commit injected failure")
    destination=tmp_path/"failed"
    with pytest.raises(RuntimeError,match="retained scope commit"):
        persist_keypoint_snapshot(backup,destination,anchor,checkpoint=fail,**kwargs)
    assert not destination.exists()
    if session in legacy_assets:
        legacy,number=legacy_assets[session]
        denied=tmp_path/"intent-denied"
        reason="KEYPOINT_INSTANCE_COVERAGE"
        with pytest.raises(ValueError,match=reason):
            persist_keypoint_snapshot(backup,denied,anchor,**{**kwargs,"identifier":legacy,"expected":number})
        assert not denied.exists()

    if target_family>=8:
        # Carry actual explicitly verified BOX/contour intent and published
        # legacy policy, not a caller-supplied replacement or inference.
        legacy,number=legacy_assets[session]
        carried_dest=tmp_path/"carried"
        carry_kwargs={**kwargs,"identifier":legacy,"expected":number,"content":legacy_content}
        def fail_carry(phase):
            if phase=="AFTER_AUTHORITY_FENCE":
                raise RuntimeError("intent carry fault")
        with pytest.raises(RuntimeError,match="intent carry fault"):
            persist_keypoint_snapshot(backup,carried_dest,anchor,checkpoint=fail_carry,**carry_kwargs)
        assert not carried_dest.exists()
        carried=persist_keypoint_snapshot(backup,carried_dest,anchor,**carry_kwargs)
        assert carried["workspaceVersion"]==target_family+6 and carried["revision"]==number+1
        assert set(carried["results"])=={legacy_policy_sha,digest(policy)}
        replay=read_keypoint_snapshot(carried_dest,session,legacy,number+1,carried["evidenceSha256"])
        assert replay["geometryIntentSha256"]==carried["geometryIntentSha256"]
        value=json_object(replay["evidence"])
        assert value["geometryIntentSha256"]==carried["geometryIntentSha256"]
        assert value["entries"][legacy_policy_sha]["evidence"]["facts"]==legacy_facts
        if target_family==9:
            assert value["isteAncestor"]==carried["isteAncestor"]==replay["isteAncestor"]
            assert value["isteAncestor"]["revision"]==number
            assert all(r["status"]=="CANDIDATE_READY" for r in replay["results"].values())
            assert not replay["trainingEligible"]
        carried_db=carried_dest/"scopes"/workspaces[session].name/"studio.sqlite3"
        with closing(sqlite3.connect(carried_db.absolute().as_uri()+"?mode=ro",uri=True)) as db:
            for table in tables:
                observed=rows(db,table)
                assert snapshots[session][table]<=observed
                extras=observed-snapshots[session][table]
                if table=="iste_revision_evidence":
                    assert not extras
                else:
                    assert len(extras)==1 and next(iter(extras))[:2]==(legacy,number+1)
            old,new=db.execute("SELECT payload FROM geometry_intent_evidence WHERE asset_id=? AND revision>=? ORDER BY revision",
                               (legacy,number)).fetchall()
            assert json_object(old[0])["objects"]==json_object(new[0])["objects"]
            assert digest(new[0])==carried["geometryIntentSha256"]
        if target_family==9:
            from backend.studio.cv2d_keypoint_storage import read_keypoint_editor,save_keypoint_revision
            view=read_keypoint_editor(carried_dest,session,legacy,number+1,carried["evidenceSha256"])
            assert bool(view["observationContext"]["instance_ids"])==with_observations
            attrs=deepcopy(view["attributes"])
            point_id=view["landmarks"]["instances"][0]["instanceId"]
            attrs["instances"][point_id]={"AU-foreign" if with_observations else "AU-demo":"PRESENT"}
            with closing(sqlite3.connect(carried_db)) as db:before_observations=list(db.iterdump())
            authority_path=carried_dest/"mock-authority.sqlite3"
            with closing(sqlite3.connect(authority_path)) as db:before_authority=list(db.iterdump())
            changed_points=deepcopy(view["landmarks"])
            changed_points["instances"][0]["points"][0].update(xy=[2.,1.],state="OCCLUDED_LABELED")
            for candidate in (view["landmarks"],changed_points):
                with pytest.raises(ValueError,match="Foreign or inapplicable attribute"):
                    save_keypoint_revision(carried_dest,session,legacy,number+1,carried["evidenceSha256"],
                                           candidate,attributes=attrs)
                with closing(sqlite3.connect(carried_db)) as db:assert list(db.iterdump())==before_observations
                with closing(sqlite3.connect(authority_path)) as db:assert list(db.iterdump())==before_authority
                reopened=read_keypoint_editor(carried_dest,session,legacy,number+1,carried["evidenceSha256"])
                assert reopened["landmarks"]==view["landmarks"]
                assert reopened["attributes"]==view["attributes"]
                assert reopened["isteAncestor"]==view["isteAncestor"]
            if with_observations:
                from PySide6.QtWidgets import QApplication
                from desktop.app import StudioWindow
                from backend.studio.cv2d_keypoint_storage import restore_keypoint_revision
                app=QApplication.instance() or QApplication([])
                window=StudioWindow(keypoint=(carried_dest,session,legacy,number+1,carried["evidenceSha256"]))
                try:
                    editor=window.keypoint_panel
                    assert editor.observation_field.currentData()=="AU-demo"
                    selected=editor.canvas.keypoint_selection
                    editor.canvas.edit_observation(selected[0],"AU-demo","PRESENT")
                    editor.canvas.edit_keypoint(*selected,"VISIBLE",[5,5])
                    editor.undo.click();editor.redo.click()
                    editor.save.click()
                    assert editor.revision==number+2,editor.status.text()
                    active=(carried_dest,session,legacy,editor.revision,editor.evidence_sha)
                    saved=read_keypoint_editor(*active)
                    assert saved["attributes"]["instances"][point_id]=={"AU-demo":"PRESENT"}
                    assert saved["isteAncestor"]==view["isteAncestor"]
                    assert not editor.canvas.keypoint_dirty()
                finally:
                    window.close();window.deleteLater();app.processEvents()
                undone=restore_keypoint_revision(*active,target_revision=number+1,target_evidence_sha=carried["evidenceSha256"])
                assert read_keypoint_editor(*active[:3],undone["revision"],undone["evidenceSha256"])["attributes"]==view["attributes"]
                redone=restore_keypoint_revision(*active[:3],undone["revision"],undone["evidenceSha256"],
                    target_revision=active[3],target_evidence_sha=active[4])
                checked=read_keypoint_editor(*active[:3],redone["revision"],redone["evidenceSha256"])
                assert checked["attributes"]==saved["attributes"] and checked["isteAncestor"]==saved["isteAncestor"]
                with closing(sqlite3.connect(carried_db)) as db:
                    assert rows(db,"iste_revision_evidence")==snapshots[session]["iste_revision_evidence"]
                from backend.studio.cv2d_keypoint_storage import read_keypoint_history_revision
                first=read_keypoint_history_revision(carried_dest,session,legacy,redone["revision"],redone["evidenceSha256"],
                    target_revision=number+1,target_evidence_sha=carried["evidenceSha256"])
                _exercise_fenced_recovery(carried_dest,session,legacy,first,redone)
        final=redone if with_observations else _exercise_persistent_history(carried_dest,session,legacy,carried)
        if target_family==9:
            # The R9 terminal gap cannot be authorized by a self-rehashed
            # candidate with a different historical operation reference.
            forged=deepcopy(value)
            forged["isteAncestor"]["isteEvidenceSha256"]="0"*64
            forged_raw=canonical(forged)
            with closing(sqlite3.connect(carried_db)) as db:
                trigger=db.execute("SELECT sql FROM sqlite_master WHERE name='cv2d_revision_drafts_no_update'").fetchone()[0]
                db.execute("DROP TRIGGER cv2d_revision_drafts_no_update")
                db.execute("UPDATE cv2d_revision_drafts SET evidence=?,evidence_sha=? WHERE asset_id=? AND revision=?",
                           (forged_raw,digest(forged_raw),legacy,number+1))
                db.execute(trigger);db.commit()
            with pytest.raises(ValueError,match="ISTE_REVISION_EVIDENCE_GAP"):
                read_keypoint_snapshot(carried_dest,session,legacy,final["revision"],final["evidenceSha256"])
    destination=tmp_path/"published"
    if target_family==7:
        # Unlike exception injection, os._exit bypasses rollback/finalizers.
        # A retry from the same trusted bundle must not open or publish the
        # abandoned private staging directory or overwrite another copy.
        import subprocess
        import sys
        script="""
import json,os,sys
from backend.studio.mock_catalog import MockSession
from backend.studio.cv2d_keypoint_storage import persist_keypoint_snapshot
p=json.load(sys.stdin)
def checkpoint(phase):
    if phase==p["phase"]:
        os._exit(73)
persist_keypoint_snapshot(p["backup"],p["destination"],p["anchor"],owner="qualification",
    session=MockSession("annotator-a","plants"),identifier=p["identifier"],expected=p["expected"],
    claims=[(bytes.fromhex(p["policy"]),p["policySha"],p["facts"])],
    content=p["content"],checkpoint=checkpoint)
"""
        for phase in ("AFTER_AUTHORITY_FENCE","AFTER_RETAINED_SCOPE_COMMIT"):
            payload={"backup":str(backup),"destination":str(destination),"anchor":anchor,
                     "identifier":identifier,"expected":expected,"policy":policy.hex(),
                     "policySha":digest(policy),"facts":claim(policy)[2],"content":content,"phase":phase}
            child=subprocess.run([sys.executable,"-c",script],input=canonical(payload),
                                 capture_output=True,timeout=90)
            assert child.returncode==73,child.stderr.decode(errors="replace")
            assert not destination.exists()
        abandoned=set(tmp_path.glob(".keypoint-restore-*"))
        assert len(abandoned)==2
    result=persist_keypoint_snapshot(backup,destination,anchor,**kwargs)
    if target_family==7:
        assert set(tmp_path.glob(".keypoint-restore-*"))==abandoned
    assert result["scopeVersions"]=={workspaces[session].name:target_family+6,
                                     workspaces[other].name:retained_family+6}
    for member in (session,other):
        path=destination/"scopes"/workspaces[member].name/"studio.sqlite3"
        with pytest.raises(ValueError):
            connect(path)
        with closing(sqlite3.connect(path.absolute().as_uri()+"?mode=ro",uri=True)) as db:
            for table in tables:
                retained=rows(db,table)
                assert snapshots[member][table]<=retained
                extra=retained-snapshots[member][table]
                if member==session and table in ("annotation_revisions","cv2d_revision_drafts"):
                    assert len(extra)==1 and next(iter(extra))[:2]==(identifier,expected+1)
                else:
                    assert not extra
    assert read_keypoint_snapshot(destination,session,identifier,expected+1,
        result["evidenceSha256"])["results"]==result["results"]
    # Legacy direct restore/submission consumers must not treat a fenced
    # sibling with only old-format rows as a normal legacy workspace.
    from backend.studio.workspace_restore import restore_workspace
    from backend.studio.cv2d_submission import require_submission_schema
    from backend.studio.authority_recovery import _snapshot
    sibling=destination/"scopes"/workspaces[other].name/"studio.sqlite3"
    standalone=tmp_path/"retained.sqlite3"
    # Reuse the qualified standalone-snapshot path (AS-DEF-107). A raw
    # sqlite backup can retain a macOS SHM sidecar and test the wrong guard.
    _snapshot(sibling,standalone,lambda:None)
    with closing(sqlite3.connect(sibling.absolute().as_uri()+"?mode=ro",uri=True)) as db:
        with pytest.raises(ValueError,match="KEYPOINT_SUBMISSION_NOT_ADMITTED"):
            require_submission_schema(db)
    legacy_dest=tmp_path/"legacy-restored"
    standalone_sha=digest(standalone.read_bytes())
    with pytest.raises(ValueError,match="KEYPOINT_RESTORE_NOT_ADMITTED"):
        restore_workspace(standalone,legacy_dest,standalone_sha,
                          allow_candidate_v8=True,allow_candidate_v9=True)
    assert not legacy_dest.exists() and digest(standalone.read_bytes())==standalone_sha
    if target_family==7:
        _exercise_persistent_history(destination,session,identifier,result)
    # A downgraded sibling must block even the otherwise valid selected scope.
    with closing(sqlite3.connect(sibling)) as db:
        db.execute(f"PRAGMA user_version={retained_family+3}")
    with pytest.raises(ValueError):
        read_keypoint_snapshot(destination,session,identifier,expected+1,result["evidenceSha256"])
    from backend.studio.cv2d_keypoint_storage import backup_keypoint_authority
    mixed=tmp_path/"mixed-fence-backup"
    with pytest.raises(ValueError):
        backup_keypoint_authority(destination,mixed,owner="qualification",offline=True)
    assert not mixed.exists()
    assert {p.relative_to(backup):digest(p.read_bytes()) for p in backup.rglob("*") if p.is_file()}==frozen



def test_keypoint_intent_proof_dispatch_is_strict_and_preserves_legacy_bytes():
    from backend.studio.cv2d_task_policy import build_geometry_intent
    from backend.studio.cv2d_keypoint_policy import INTENT_EVIDENCE_VERSION
    d,t,revision=revision_fixture()
    kp=kp_policy(d,t)
    content=revision_content(d,t,revision,kp)
    detection=build_policy(d,t,"OBJECT_DETECTION",domain="bbox",
        guideline_version="1",guideline_text="Confirm bounding region.")
    sha=digest(detection)
    pins={sha:detection,digest(kp):kp}
    claims=[claim(kp),claim(detection)]
    # Even an axis-aligned four-vertex object is not a bbox intent proof.
    contour=build_geometry_intent(d,t,revision,{sha:detection},
        {"object-1":{"intent":"REGION_CONTOUR","sourceTool":"DRAW"}})
    with pytest.raises(ValueError,match="KEYPOINT_INTENT_ASSET_CARRY_PENDING"):
        build_keypoint_evidence_set(d,t,revision,claims,content,geometry_intent=(contour,digest(contour)))
    with pytest.raises(ValueError,match="KEYPOINT_LEGACY_PROFILE_BLOCKED"):
        build_keypoint_evidence_set(d,t,revision,claims,content)
    intent=build_geometry_intent(d,t,revision,{sha:detection},
        {"object-1":{"intent":"AXIS_ALIGNED_BOUND","sourceTool":"BOX"}})
    proof=(intent,digest(intent))
    raw,result=build_keypoint_evidence_set(d,t,revision,claims,content,geometry_intent=proof)
    value=json_object(raw)
    assert value["schemaVersion"]==INTENT_EVIDENCE_VERSION
    assert value["geometryIntentSha256"]==proof[1]
    assert verify_keypoint_evidence_set(raw,digest(raw),d,t,revision,pins,geometry_intent=proof)==result
    with pytest.raises(ValueError,match="KEYPOINT_EVIDENCE_SET_VERSION"):
        verify_keypoint_evidence_set(raw,digest(raw),d,t,revision,pins)
    # Recomputed checksum cannot substitute a different valid explicit origin.
    replaced=build_geometry_intent(d,t,revision,{sha:detection},
        {"object-1":{"intent":"AXIS_ALIGNED_BOUND","sourceTool":"IMPORT"}})
    with pytest.raises(ValueError,match="KEYPOINT_EVIDENCE_SET_MISMATCH"):
        verify_keypoint_evidence_set(raw,digest(raw),d,t,revision,pins,geometry_intent=(replaced,digest(replaced)))
    with pytest.raises(ValueError):
        verify_evidence_set(raw,digest(raw),d,t,revision,pins)


@pytest.mark.parametrize("profile",["OBJECT_DETECTION","INSTANCE_SEGMENTATION"])
def test_actual_intent_contour_rectangle_cannot_be_reinterpreted_as_keypoint_bbox(tmp_path,profile):
    from PIL import Image
    from backend.studio.db import transaction,preview_readonly_scope
    from backend.studio.mock_catalog import MockCatalog,workspace_for
    from backend.studio.mock_intake import MockIntake
    from backend.studio.project_taxonomy import TaxonomyAuthority,TaxonomyCache
    from backend.studio.service import Studio
    from backend.studio.source_local import register
    from backend.studio.cv2d_revision_draft import _context,prepare_keypoint_task_draft,save_runtime_geometry_draft
    from backend.studio.cv2d_policy_authority import publish
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        MockIntake(studio,session,authority)
        d,t=TaxonomyAuthority(authority).current(session)
        cache=TaxonomyCache(studio,session,authority);cache.store(d,t)
        path=tmp_path/"root.png";Image.new("RGB",(7,3),(10,20,30)).save(path)
        identifier=studio.import_file(path)["id"]
        studio.bind_project_taxonomy(cache,d,identifier,["PL-LEAF"])
        register(studio,session,authority,identifier,confirmed=True)
        base=studio.save(identifier,0,[])
        objects=[{"id":"obj","categoryId":"PL-DAMAGE","points":[[0,0],[7,0],[7,3],[0,3]]}]
        detection=build_policy(d,t,profile,domain="rectangular-contour",
            guideline_version="1",guideline_text="Review object bounds.")
        sha=publish(authority,"taxonomy-admin-plants",detection)
        saved=save_runtime_geometry_draft(studio,session,authority,identifier,base["revision"],
            objects,[claim(detection)],{"obj":{"intent":"REGION_CONTOUR","sourceTool":"DRAW"}},migrate=True)["asset"]
        policy=kp_policy(d,t)
        with preview_readonly_scope(),transaction(studio.db_path) as db:
            _,revision,_=_context(studio,db,session,authority,identifier,saved["revision"],d,t)
        content=revision_content(d,t,revision,policy)
        def snapshot():
            with transaction(studio.db_path) as local,transaction(authority.db) as remote:
                return tuple(local.iterdump()),tuple(remote.iterdump())
        before=snapshot()
        reason=("KEYPOINT_INTENT_ASSET_CARRY_PENDING" if profile=="OBJECT_DETECTION" else
                "KEYPOINT_REGION_PROOF_REQUIRED")
        with pytest.raises(ValueError,match=reason):
            prepare_keypoint_task_draft(studio,session,authority,identifier,saved["revision"],[claim(policy)],content)
        assert snapshot()==before and studio.get_asset(identifier)==saved
        if profile=="INSTANCE_SEGMENTATION":
            content["instances"][0]["regionRole"]="TRUE_SEGMENTATION"
            candidate=prepare_keypoint_task_draft(studio,session,authority,identifier,saved["revision"],
                                                   [claim(policy)],content)
            assert candidate["results"][digest(policy)]["status"]=="CANDIDATE_READY"
            assert snapshot()==before
    if profile=="INSTANCE_SEGMENTATION":
        from backend.studio.authority_recovery import backup_authority
        from backend.studio.cv2d_keypoint_storage import persist_keypoint_snapshot,read_keypoint_snapshot
        backup=tmp_path/"backup"
        anchor=backup_authority(authority.root,backup,owner="qualification",offline=True)["manifestSha256"]
        dest=tmp_path/"carried-mask"
        result=persist_keypoint_snapshot(backup,dest,anchor,owner="qualification",session=session,
            identifier=identifier,expected=saved["revision"],claims=[claim(policy)],content=content)
        assert result["workspaceVersion"]==14 and "isteAncestor" not in result
        replay=read_keypoint_snapshot(dest,session,identifier,result["revision"],result["evidenceSha256"])
        assert replay["results"]==result["results"] and not replay["trainingEligible"]
        assert json_object(replay["evidence"])["schemaVersion"]=="CV2D_KEYPOINT_EVIDENCE_SET_CANDIDATE_3"



@pytest.mark.parametrize("kind",["POLYGON","MASK"])
def test_keypoint_true_segmentation_coco_support_and_boundary(kind,monkeypatch):
    import numpy as np
    from backend.studio.geometry import mask_from_array,coco_stats
    from backend.studio.cv2d_task_policy import build_geometry_intent
    from backend.studio.cv2d_keypoint_policy import _mask_bbox,MASK_EVIDENCE_VERSION
    from backend.studio import geometry
    d,t,revision=revision_fixture()
    if kind=="MASK":
        mask=np.zeros((3,7),np.uint8)
        mask[:,1:6]=1;mask[1,3]=0
        obj={"id":"object-1","categoryId":"PL-DAMAGE","geometryType":"MASK",
             "maskRle":mask_from_array(mask,7,3)}
    else:
        obj={"id":"object-1","categoryId":"PL-DAMAGE",
             "points":[[1.,0.],[6.,0.],[6.,3.],[1.,3.]]}
    revision["objects"]=[obj]
    assert coco_stats(obj,7,3)["area"]==(14 if kind=="MASK" else 15)
    assert _mask_bbox(obj,7,3)==(1.,0.,5.,3.)
    kp=kp_policy(d,t)
    segmentation=build_policy(d,t,"INSTANCE_SEGMENTATION",domain="true-mask",
        guideline_version="1",guideline_text="Review region.")
    sha=digest(segmentation)
    pins={sha:segmentation,digest(kp):kp}
    claims=[claim(kp),claim(segmentation)]
    intent=build_geometry_intent(d,t,revision,{sha:segmentation},
        {"object-1":{"intent":"REGION_CONTOUR","sourceTool":"DRAW" if kind=="POLYGON" else "BRUSH"}})
    proof=(intent,digest(intent))
    content=revision_content(d,t,revision,kp)
    content["instances"][0]["regionRole"]="TRUE_SEGMENTATION"
    # Occluded landmark may lie in a mask hole, but must stay inside bbox.
    content["instances"][0]["points"][0].update(state="OCCLUDED_LABELED",xy=[3.,1.])
    raw,results=build_keypoint_evidence_set(d,t,revision,claims,content,geometry_intent=proof)
    assert json_object(raw)["schemaVersion"]==MASK_EVIDENCE_VERSION
    assert results[digest(kp)]["status"]=="CANDIDATE_READY"
    assert verify_keypoint_evidence_set(raw,digest(raw),d,t,revision,pins,geometry_intent=proof)==results
    from backend.studio.cv2d_keypoint_coco_candidate import project_keypoints_candidate
    projected=project_keypoints_candidate(raw,digest(raw),d,t,revision,pins,digest(kp),
        image_id=1,file_name="asset.png",category_ids={"PL-DAMAGE":1},
        annotation_ids={"object-1":1},geometry_intent=proof)
    ann=projected["coco"]["annotations"][0]
    assert ann["bbox"]==[1.,0.,5.,3.] and ann["area"]==(14 if kind=="MASK" else 15)
    assert ann["segmentation"]==coco_stats(obj,7,3)["segmentation"]
    assert ann["keypoints"][:3]==[3.,1.,1]
    boundary=deepcopy(content);boundary["instances"][0]["points"][0]["xy"]=[6.,1.]
    _,blocked=build_keypoint_evidence_set(d,t,revision,claims,boundary,geometry_intent=proof)
    assert "KEYPOINT_OUTSIDE_SUPPORT" in blocked[digest(kp)]["reasons"]
    bbox=deepcopy(content);bbox["instances"][0]["regionRole"]="BBOX_SUPPORT_ONLY"
    with pytest.raises(ValueError,match="KEYPOINT_REGION_PROOF_REQUIRED"):
        build_keypoint_evidence_set(d,t,revision,claims,bbox,geometry_intent=proof)
    with pytest.raises(ValueError,match="KEYPOINT_LEGACY_PROFILE_BLOCKED"):
        build_keypoint_evidence_set(d,t,revision,claims,content)
    real=geometry.coco_stats
    def bad_area(*args,**kwargs):
        stats=real(*args,**kwargs);stats["area"]+=1;return stats
    monkeypatch.setattr(geometry,"coco_stats",bad_area)
    with pytest.raises(ValueError,match="KEYPOINT_MASK_AREA"):
        build_keypoint_evidence_set(d,t,revision,claims,content,geometry_intent=proof)

@pytest.mark.parametrize("viewport",[(830,830),(800,600),(853,619)])
def test_native_canvas_keypoint_gestures_share_history_and_guard_context(monkeypatch,viewport):
    from PySide6.QtCore import Qt,QPointF
    from PySide6.QtGui import QImage
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from desktop.app import Canvas
    app=QApplication.instance() or QApplication([])
    canvas=Canvas()
    canvas.resize(*viewport)
    canvas.image=QImage(100,100,QImage.Format.Format_RGB32)
    canvas.image.fill(0)
    value,context=example(instances=2,dims=(100,100))
    for row in value["instances"]:
        row["points"][0]["xy"]=[20.,20.]
        row["points"][1]["xy"]=[60.,60.]
        row["points"][2].update(state="UNKNOWN",xy=None)
    canvas.objects=[{"id":row["instanceId"],"categoryId":"class-1",
                     "points":[[0.,0.],[100.,0.],[100.,100.],[0.,100.]]} for row in value["instances"]]
    canvas.show();canvas.activateWindow();canvas.setFocus();app.processEvents()
    try:
        canvas.install_keypoints(value,context)
        canvas.select_keypoint("object-1","left")
        for corner in ([0.,0.],[0.,99.],[99.,0.],[99.,99.]):
            assert canvas._keypoint_coordinate(canvas.keypoint_map_point(corner))==pytest.approx(corner)
        for outside in ([-1e-6,0.],[0.,-1e-6],[99.+1e-6,99.],[99.,99.+1e-6]):
            with pytest.raises(ValueError,match="KEYPOINT_COORDINATE_DOMAIN"):
                canvas._keypoint_coordinate(canvas.keypoint_map_point(outside))
        assert canvas.landmarks==value and not canvas._undo
        assert canvas._keypoint_coordinate(canvas.keypoint_map_point([3.25,4.75]))==pytest.approx([3.25,4.75])
        def pointer(xy):
            # QTest sends integer logical pixels, including when cocoa clamps
            # the requested window height. Derive the exact resulting image
            # coordinate independently, retaining subpixel precision assertions.
            rect=canvas.image_rect()
            point=QPointF(rect.left()+(xy[0]+.5)*rect.width()/100,
                          rect.top()+(xy[1]+.5)*rect.height()/100).toPoint()
            expected=[(point.x()-rect.left())*100/rect.width()-.5,
                      (point.y()-rect.top())*100/rect.height()-.5]
            return point,expected
        source,_=pointer([20.,20.])
        end,end_xy=pointer([30.,30.])
        QTest.mousePress(canvas,Qt.MouseButton.LeftButton,pos=source)
        QTest.mouseMove(canvas,end,20)
        assert canvas._keypoint_gesture is not None and not canvas._undo
        # Identical preview frames reuse the transient vector row.
        canvas.grab()
        row=canvas._keypoint_row("object-1")
        first=canvas._keypoint_preview_row(row)
        assert canvas._keypoint_preview_row(row) is first
        original_preview=canvas._keypoint_preview
        canvas._keypoint_preview=[31.,31.]
        second=canvas._keypoint_preview_row(row)
        assert second is not first
        assert second[0]["left"][0].x()==31.
        canvas._keypoint_preview=original_preview
        assert canvas._keypoint_preview_row(row) is not second
        # Repeated pointer positions must not schedule redundant paint work.
        with monkeypatch.context() as patch:
            updates=[]
            patch.setattr(canvas,"update",lambda:updates.append(True))
            canvas._move_keypoint_preview(QPointF(end))
            updates.clear()
            canvas._move_keypoint_preview(QPointF(end))
            assert not updates
            canvas._move_keypoint_preview(QPointF(-100,-100))
            assert updates==[True] and canvas._keypoint_preview is None
            canvas._move_keypoint_preview(QPointF(-100,-100))
            assert updates==[True]
            canvas._move_keypoint_preview(QPointF(end))
            assert updates==[True,True]
        QTest.keyClick(canvas,Qt.Key.Key_Escape)
        QTest.mouseRelease(canvas,Qt.MouseButton.LeftButton,pos=end)
        assert canvas.landmarks==value and not canvas._undo
        QTest.mousePress(canvas,Qt.MouseButton.LeftButton,pos=source)
        QTest.mouseMove(canvas,end,20)
        QTest.mouseRelease(canvas,Qt.MouseButton.LeftButton,pos=end)
        assert len(canvas._undo)==1
        assert canvas._keypoint_slot("object-1","left")["xy"]==pytest.approx(end_xy)
        assert canvas.keypoint_rows()[1]==value["instances"][1]
        after=deepcopy(canvas.landmarks)
        # The transient dense snapshot is immutable canonical bytes. Restore
        # must reject malformed snapshots without moving either stack.
        good_entry=canvas._undo[-1]
        assert good_entry[6]==canonical(value)
        canvas._undo[-1]=(*good_entry[:6],b'{"invalid":true}',*good_entry[7:])
        canvas.undo()
        assert canvas.landmarks==after and len(canvas._undo)==1 and not canvas._redo
        canvas._undo[-1]=good_entry
        QTest.mousePress(canvas,Qt.MouseButton.LeftButton,pos=end)
        QTest.mouseRelease(canvas,Qt.MouseButton.LeftButton,pos=canvas.map_point([100.,50.]).toPoint())
        assert canvas.landmarks==after and len(canvas._undo)==1
        QTest.mousePress(canvas,Qt.MouseButton.LeftButton,pos=end)
        canvas.select_keypoint("object-2","left")
        QTest.mouseRelease(canvas,Qt.MouseButton.LeftButton,pos=source)
        assert canvas.landmarks==after and len(canvas._undo)==1
        canvas.select_keypoint("object-1","left")
        canvas.zoom_by(1.5)
        assert canvas._keypoint_coordinate(canvas.keypoint_map_point([33.25,41.75]))==pytest.approx([33.25,41.75])
        canvas.reset_view()
        canvas.locked_objects.add("object-1")
        assert not canvas.can_undo()
        canvas.undo();assert canvas.landmarks==after
        canvas.locked_objects.clear()
        canvas.undo();assert canvas.landmarks==value
        canvas.redo();assert canvas.landmarks==after
        assert not canvas.edit_keypoint("object-1","left","VISIBLE",end_xy)
        with pytest.raises(ValueError):canvas.edit_keypoint("object-1","left","NOT_APPLICABLE",None)
        with pytest.raises(ValueError):canvas.set_tool("DRAW")
        with pytest.raises(ValueError):canvas._commit_draft([])
        canvas.select_keypoint("object-1","center");canvas.set_tool("KP_ADD")
        added,added_xy=pointer([40.,40.])
        QTest.mouseClick(canvas,Qt.MouseButton.LeftButton,pos=added)
        assert canvas._keypoint_slot("object-1","center")["xy"]==pytest.approx(added_xy)
        assert len(canvas._undo)==2
        assert not canvas.grab().isNull()
        before=deepcopy(canvas.landmarks)
        canvas.HISTORY_BYTE_LIMIT=1
        with pytest.raises(ValueError):canvas.edit_keypoint("object-1","center","VISIBLE",[41.,41.])
        assert canvas.landmarks==before and len(canvas._undo)==2
        canvas._install_asset_image(canvas.image,deepcopy(canvas.objects))
        assert canvas.tool_mode=="DRAW" and canvas.landmarks is None and not canvas._undo
    finally:canvas.close()


def _exercise_native_keypoint_editor(root,session,identifier,head):
    from PySide6.QtWidgets import QApplication
    from desktop.app import StudioWindow
    from backend.studio.cv2d_keypoint_storage import read_keypoint_snapshot
    app=QApplication.instance() or QApplication([])
    window=StudioWindow(keypoint=(root,session,identifier,head["revision"],head["evidenceSha256"]))
    editor=window.keypoint_panel
    assert window.canvas is editor.canvas
    try:
        window.resize(1280,800);window.show();app.processEvents()
        for button in (editor.add,editor.move,editor.reset,editor.save,editor.undo,editor.redo):
            assert button.isVisible()
            assert button.width()>=button.minimumSizeHint().width()
        initial=deepcopy(editor.canvas.landmarks)
        objects=deepcopy(editor.canvas.objects)
        editor.filter.setText("no matching slot")
        assert editor.slot.currentData()==editor.canvas.keypoint_selection[1]
        assert editor.slot.count()==1 and editor.canvas.landmarks==initial
        editor.filter.clear()
        editor.show_points.setChecked(False)
        assert not editor.apply.isEnabled() and editor.show_edges.isChecked()
        assert editor.canvas.landmarks==initial
        editor.show_points.setChecked(True)
        editor.validate.click()
        assert editor.canvas.landmarks==initial and not editor.canvas._undo
        window.theme_choice.setCurrentIndex(1)
        assert not window.grab().isNull()
        window.theme_choice.setCurrentIndex(0)
        editor.x.setText("3");editor.y.setText("1");editor.apply.click()
        after=deepcopy(editor.canvas.landmarks)
        assert after!=initial,editor.status.text()
        assert editor.undo.isEnabled() and editor.save.isEnabled()
        editor.undo.click();assert editor.canvas.landmarks==initial
        editor.redo.click();assert editor.canvas.landmarks==after
        editor.slot.setCurrentIndex(editor.slot.count()-1)
        selection=editor.canvas.keypoint_selection
        assert selection[1]!=editor.canvas.keypoint_rows()[0]["points"][0]["id"]
        editor.filter.setText("no matching slot")
        editor.save.click()
        assert editor.revision==head["revision"]+1,editor.status.text()
        assert editor.canvas.keypoint_selection==selection
        assert editor.slot.currentData()==selection[1] and editor.filter.text()=="no matching slot"
        assert not editor.save.isEnabled() and editor.canvas.objects==objects
        snapshot=read_keypoint_snapshot(root,session,identifier,editor.revision,editor.evidence_sha)
        assert json_object(snapshot["evidence"])["landmarkContent"]["instances"]==after["instances"]
        assert not snapshot["trainingEligible"]
    finally:
        editor.canvas.saved_landmarks=deepcopy(editor.canvas.landmarks)
        window.close()


@pytest.mark.parametrize("k,instances",[(5,1),(17,1),(21,2),(68,1),(468,8),(478,8),(512,8)])
def test_native_schema_driven_toolkit_cardinalities(k,instances):
    """Actual Canvas; arbitrary fixture IDs, not admitted anatomical presets."""
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QApplication
    from desktop.app import Canvas
    app=QApplication.instance() or QApplication([])
    canvas=Canvas();canvas.resize(800,600)
    image=QImage(100,100,QImage.Format.Format_RGB32);image.fill(0)
    value,context=example(wide_schema(k,min(512,k*(k-1)//2)),instances,dims=(100,100))
    for row in value["instances"]:
        for i,p in enumerate(row["points"]):
            p.update(state="VISIBLE" if i%2 else "OCCLUDED_LABELED",xy=[float(i%99),float((i*7)%99)])
    objects=[{"id":row["instanceId"],"categoryId":"class-1",
              "points":[[0.,0.],[100.,0.],[100.,100.],[0.,100.]]} for row in value["instances"]]
    canvas._install_asset_image(image,objects);canvas.install_keypoints(value,context)
    canvas.select_keypoint("object-1","p0")
    canvas.show();app.processEvents()
    try:
        assert not canvas.grab().isNull()
        assert len(canvas._keypoint_render_rows)==instances
        cached=canvas._keypoint_render_rows
        import json
        assert canvas._history_size(canvas._history_payload())==len(json.dumps(canvas._history_payload(),ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf-8"))
        canvas.zoom_by(1.2);assert not canvas.grab().isNull()
        assert canvas._keypoint_render_rows is cached
        canvas.keypoint_show_points=False
        with pytest.raises(ValueError,match="KEYPOINT_EDIT_BLOCKED"):
            canvas.edit_keypoint("object-1","p0","VISIBLE",[1.,1.])
        assert canvas.landmarks==value and not canvas._undo
        canvas.keypoint_show_points=True
        coordinates=[1.,1.]
        assert canvas.edit_keypoint("object-1","p0","VISIBLE",coordinates)
        coordinates[0]=99.
        assert canvas._keypoint_slot("object-1","p0")["xy"]==[1.,1.]
        assert len(canvas._undo)==1
        canvas.grab();assert canvas._keypoint_render_rows is not cached
        assert canvas._keypoint_render_rows["object-1"][0]["p0"][1]=="VISIBLE"
        canvas.undo();canvas.grab()
        assert canvas.landmarks==value and canvas._keypoint_render_rows["object-1"][0]["p0"][1]=="OCCLUDED_LABELED"
        canvas.redo();canvas.grab()
        assert canvas._keypoint_render_rows["object-1"][0]["p0"][1]=="VISIBLE"
        canvas._install_asset_image(image,objects)
        assert not canvas._keypoint_render_rows and canvas._keypoint_render_source is None
    finally:canvas.close()


@pytest.mark.parametrize("family",[7,8])
def test_native_observation_points_atomic_revision_history_restore(tmp_path,family,monkeypatch):
    """Synthetic administrator-defined observable enum; no anatomical/FACS admission."""
    import sqlite3
    from contextlib import closing
    from PIL import Image
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication,QMessageBox
    from backend.studio.db import transaction,preview_readonly_scope
    from backend.studio.mock_catalog import MockCatalog,workspace_for
    from backend.studio.mock_intake import MockIntake
    from backend.studio.project_taxonomy import TaxonomyAuthority,TaxonomyCache,snapshot_bytes
    from backend.studio.service import Studio
    from backend.studio.source_local import register
    from backend.studio.cv2d_revision_draft import _context,save_runtime_geometry_draft
    from backend.studio.cv2d_policy_authority import publish
    from backend.studio.authority_recovery import backup_authority
    from backend.studio.cv2d_keypoint_storage import (persist_keypoint_snapshot,read_keypoint_editor,
        save_keypoint_revision,restore_keypoint_revision,read_keypoint_history,backup_keypoint_authority,
        restore_keypoint_authority)
    from backend.studio.typed_attributes import OBSERVATION_STATES
    from desktop.app import StudioWindow

    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    admin="taxonomy-admin-plants"
    registry=TaxonomyAuthority(authority)
    row,(_,raw)=registry.admin_current(admin)
    taxonomy=json_object(raw);taxonomy["taxonomyVersion"]="2.0.0"
    def field(key,options,categories,policy="REVIEW"):
        return dict(attributeId=key,name=key,scope="INSTANCE",categoryIds=categories,
                    type="ENUM",required=False,constraints={"options":list(options)},augmentationPolicy=policy)
    taxonomy["attributeDefinitions"]=[
        field("AU-demo",OBSERVATION_STATES,["PL-DAMAGE","PL-HEALTHY"]),
        field("AU-second",OBSERVATION_STATES,["PL-DAMAGE"]),
        field("invariant",OBSERVATION_STATES,["PL-DAMAGE"],"INHERIT"),
        field("other",["A","B"],["PL-DAMAGE"]),
        dict(attributeId="stage",name="stage",scope="MATERIAL",categoryIds=["PL-LEAF"],
             type="ENUM",required=False,constraints={"options":["A","B"]}),
    ]
    registry.activate(admin,row["generation"],snapshot_bytes(taxonomy))
    workspace=workspace_for(authority.root,session)
    objects=[{"id":"face-a","categoryId":"PL-DAMAGE","points":[[0,0],[7,0],[7,3],[0,3]]},
             {"id":"face-b","categoryId":"PL-DAMAGE","points":[[0,0],[7,0],[7,3],[0,3]]},
             {"id":"outside","categoryId":"PL-HEALTHY","points":[[0,0],[7,0],[7,3],[0,3]]}]
    initial_attrs={"material":{"stage":"A"},"instances":{"face-a":{"AU-demo":"UNKNOWN","invariant":"ABSENT","other":"A"},
                                            "face-b":{"AU-demo":"NOT_ASSESSABLE"},"outside":{"AU-demo":"ABSENT"}}}
    with Studio(workspace) as studio:
        MockIntake(studio,session,authority)
        d,t=registry.current(session)
        cache=TaxonomyCache(studio,session,authority);cache.store(d,t)
        path=tmp_path/"root.png";Image.new("RGB",(7,3),(10,20,30)).save(path)
        identifier=studio.import_file(path)["id"]
        studio.bind_project_taxonomy(cache,d,identifier,["PL-LEAF"])
        register(studio,session,authority,identifier,confirmed=True)
        draft=studio.save(identifier,0,objects)
        draft=studio.set_semantic_attributes(identifier,draft["revision"],initial_attrs)
        if family==8:
            legacy=build_policy(d,t,"OBJECT_DETECTION",domain="obs-legacy",guideline_version="1",guideline_text="Verify region.")
            sha=publish(authority,admin,legacy)
            draft=save_runtime_geometry_draft(studio,session,authority,identifier,draft["revision"],draft["objects"],
                [(legacy,sha,{"objectCoverage":"COMPLETE","negativeConfirmed":False})],
                {o["id"]:{"intent":"AXIS_ALIGNED_BOUND","sourceTool":"BOX"} for o in objects},migrate=True)["asset"]
        expected=draft["revision"]
        policy=kp_policy(d,t)
        with preview_readonly_scope(),transaction(studio.db_path) as db:
            _,revision,_=_context(studio,db,session,authority,identifier,expected,d,t)
        assert revision["attributes"]==initial_attrs
        content=revision_content(d,t,revision,policy)
    backup=tmp_path/"backup"
    anchor=backup_authority(authority.root,backup,owner="qualification",offline=True)["manifestSha256"]
    root=tmp_path/"r9"
    first=persist_keypoint_snapshot(backup,root,anchor,owner="qualification",session=session,
        identifier=identifier,expected=expected,claims=[claim(policy)],content=content)
    n,sha=first["revision"],first["evidenceSha256"]
    view=read_keypoint_editor(root,session,identifier,n,sha)
    assert view["attributes"]==initial_attrs
    db_path=root/"scopes"/workspace.name/"studio.sqlite3"
    def dump():
        with closing(sqlite3.connect(db_path)) as db:return list(db.iterdump())
    before=dump()
    candidate=deepcopy(initial_attrs);candidate["instances"]["face-a"]["AU-demo"]="PRESENT"
    candidate["instances"]["face-a"]["AU-second"]="NOT_ASSESSABLE"
    landmarks=deepcopy(view["landmarks"]);landmarks["instances"][0]["points"][0]["xy"]=[2.,1.]
    for key,value in (("other","B"),("invariant","PRESENT"),("AU-demo","INVALID")):
        bad=deepcopy(initial_attrs);bad["instances"]["face-a"][key]=value
        with pytest.raises(ValueError):
            save_keypoint_revision(root,session,identifier,n,sha,landmarks,attributes=bad)
        assert dump()==before
    bad=deepcopy(initial_attrs);bad["material"]["stage"]="B"
    with pytest.raises(ValueError,match="KEYPOINT_ATTRIBUTE_MATERIAL"):
        save_keypoint_revision(root,session,identifier,n,sha,landmarks,attributes=bad)
    assert dump()==before
    bad=deepcopy(initial_attrs);bad["instances"]["outside"]["AU-demo"]="PRESENT"
    with pytest.raises(ValueError,match="KEYPOINT_ATTRIBUTE_SCOPE"):
        save_keypoint_revision(root,session,identifier,n,sha,landmarks,attributes=bad)
    assert dump()==before
    def fail(_):raise RuntimeError("atomic attributes rollback")
    with pytest.raises(RuntimeError,match="atomic attributes rollback"):
        save_keypoint_revision(root,session,identifier,n,sha,landmarks,attributes=candidate,checkpoint=fail)
    assert dump()==before

    app=QApplication.instance() or QApplication([])
    window=StudioWindow(keypoint=(root,session,identifier,n,sha));editor=window.keypoint_panel
    try:
        window.show();app.processEvents()
        assert editor.observation_field.count()==2 and editor.observation_field.currentData()=="AU-demo"
        assert editor.observation_state.currentData()=="UNKNOWN"
        selected=editor.canvas.keypoint_selection
        calls=[]
        def deny(*args,**kwargs):
            calls.append(args)
            return QMessageBox.StandardButton.No
        monkeypatch.setattr(QMessageBox,"question",deny)
        QTest.keyClick(editor.canvas,Qt.Key.Key_Delete)
        assert len(calls)==1 and editor.canvas.landmarks==view["landmarks"]
        assert not editor.canvas._undo and not editor.canvas.keypoint_dirty()
        def allow(*args,**kwargs):
            calls.append(args)
            return QMessageBox.StandardButton.Yes
        monkeypatch.setattr(QMessageBox,"question",allow)
        QTest.keyClick(editor.canvas,Qt.Key.Key_Delete)
        assert len(calls)==2 and len(editor.canvas._undo)==1
        assert editor.canvas._keypoint_slot(*selected)["state"]=="NOT_LABELED"
        assert editor.canvas._keypoint_slot(*selected)["xy"] is None
        assert editor.canvas.observations==initial_attrs
        editor.undo.click()
        assert editor.canvas.landmarks==view["landmarks"] and not editor.canvas.keypoint_dirty()
        editor.show_points.setChecked(False)
        QTest.keyClick(editor.canvas,Qt.Key.Key_Delete)
        assert len(calls)==2 and not editor.canvas._undo and not editor.canvas.keypoint_dirty()
        editor.show_points.setChecked(True)
        editor.observation_apply.click()
        assert not editor.canvas._undo and not editor.canvas.keypoint_dirty()
        with pytest.raises(ValueError):
            editor.canvas.edit_observation("face-b","AU-demo","PRESENT")
        editor.x.setText("2");editor.y.setText("1");editor.apply.click()
        assert editor.canvas.landmarks==landmarks and len(editor.canvas._undo)==1
        assert not editor.history.isEnabled()
        from PySide6.QtWidgets import QDialog,QComboBox
        def edit_aus(dialog):
            for name,value in (("AU-demo","PRESENT"),("AU-second","NOT_ASSESSABLE")):
                combo=dialog.findChild(QComboBox,"keypoint_observation_"+name)
                assert combo is not None
                combo.setCurrentIndex(combo.findData(value))
            return QDialog.DialogCode.Accepted
        with monkeypatch.context() as patch:
            patch.setattr(QDialog,"exec",edit_aus)
            editor.observation_editor.click()
        assert editor.canvas.observations==candidate and len(editor.canvas._undo)==2
        editor.canvas.locked_objects.add("face-a");assert not editor.canvas.can_undo()
        editor.canvas.locked_objects.clear()
        editor.undo.click();assert editor.canvas.observations==initial_attrs and editor.canvas.landmarks==landmarks
        editor.undo.click();assert editor.canvas.landmarks==view["landmarks"]
        editor.redo.click();editor.redo.click();assert editor.canvas.observations==candidate
        expected_objects=deepcopy(view["objects"])
        if family==7:
            editor.canvas.edit_keypoint_support("face-a",[0,0,6,3])
            expected_objects[0]["points"]=[[0,0],[6,0],[6,3],[0,3]]
            assert editor.canvas.objects==expected_objects
            editor.undo.click()
            assert editor.canvas.objects==view["objects"] and editor.canvas.observations==candidate
            editor.redo.click()
            assert editor.canvas.objects==expected_objects and editor.canvas.observations==candidate
        else:assert not editor.support_edit.isEnabled()
        selection=("face-b",editor.canvas._keypoint_row("face-b")["points"][-1]["id"])
        editor.canvas.select_keypoint(*selection)
        editor.filter.setText("no matching slot")
        editor.save.click()
        assert editor.revision==n+1,editor.status.text()
        assert editor.canvas.keypoint_selection==selection
        assert editor.instance.currentData()==selection[0] and editor.slot.currentData()==selection[1]
        assert editor.filter.text()=="no matching slot" and editor.observation_state.currentData()=="NOT_ASSESSABLE"
        assert not editor.canvas.keypoint_dirty() and not editor.canvas._undo and not editor.canvas._redo
        assert editor.history.isEnabled()
        saved=read_keypoint_editor(root,session,identifier,editor.revision,editor.evidence_sha)
        assert saved["attributes"]==candidate and saved["objects"]==expected_objects
        assert saved["landmarks"]["instances"]==landmarks["instances"] and not saved["trainingEligible"]
        from desktop.keypoint_editor import KeypointHistoryDialog
        dialog=KeypointHistoryDialog(window,root,session,identifier,editor.revision,editor.evidence_sha)
        assert any("AU-demo" in dialog.observations.item(i).text() and "PRESENT" in
                   dialog.observations.item(i).text() for i in range(dialog.observations.count()))
        dialog.rows.setCurrentRow(1)
        assert any("AU-demo" in dialog.observations.item(i).text() and "UNKNOWN" in
                   dialog.observations.item(i).text() for i in range(dialog.observations.count()))
        dialog.close()
        # Navigation crosses instance boundaries and wraps without editing.
        first=editor.canvas._keypoint_row("face-a")["points"][0]["id"]
        second=editor.canvas._keypoint_row("face-b")["points"][0]["id"]
        for instance,slot in (("face-a",first),("face-b",second)):
            editor.canvas.select_keypoint(instance,slot)
            editor.canvas.edit_keypoint(instance,slot,"NOT_LABELED",None)
        editor.canvas.select_keypoint("face-a",first)
        before_navigation=deepcopy(editor.canvas.landmarks)
        editor.next_missing.click()
        assert editor.canvas.keypoint_selection==("face-b",second)
        editor.next_missing.click()
        assert editor.canvas.keypoint_selection==("face-a",first)
        editor.previous_missing.click()
        assert editor.canvas.keypoint_selection==("face-b",second)
        assert editor.canvas.landmarks==before_navigation
    finally:
        editor.canvas.saved_landmarks=deepcopy(editor.canvas.landmarks)
        editor.canvas.saved_observations=deepcopy(editor.canvas.observations)
        window.close()
    assert saved["evidenceSha256"]!=sha
    assert set(before)<=set(dump())
    if family==7:
        # The regular Geometry editor must use the isolated R9 path rather
        # than reinterpret an R9 point revision as a legacy Studio.save().
        from PySide6.QtWidgets import QDialog
        from desktop.keypoint_studio import KeypointContextDialog
        with Studio(workspace) as legacy:
            legacy_before=legacy.get_asset(identifier)
            regular=StudioWindow(legacy)
            try:
                regular.resize(1280,800);regular.show();app.processEvents()
                regular.load_asset(identifier)
                assert regular.asset["id"]==identifier
                normal_canvas=regular.canvas
                normal_geometry=deepcopy(normal_canvas.objects)
                monkeypatch.setenv("MLF_KEYPOINT_ROOT",str(root))
                def confirm_context(dialog):
                    dialog.accept()
                    return dialog.result()
                monkeypatch.setattr(KeypointContextDialog,"exec",confirm_context)
                accepts_drops=regular.acceptDrops()
                regular.toggle_keypoints()
                embedded=regular.keypoint_panel
                assert embedded is not None,regular.status.text()
                assert embedded.inspector is regular.inspector_tabs.currentWidget()
                assert embedded.canvas.isVisible() and not normal_canvas.isVisible()
                assert not regular.save_btn.isEnabled() and not regular.left_panel.isEnabled()
                # R9 must not switch or import through the legacy workspace.
                assert not regular.acceptDrops()
                assert not regular.import_context_current(None)
                with pytest.raises(ValueError,match="KEYPOINT_STUDIO_CONTEXT_ACTIVE"):
                    regular.load_asset(identifier)
                regular.start_job("blocked",lambda _:pytest.fail("legacy job started"),lambda _:None)
                assert regular._job is None
                regular.import_path(None)
                regular.import_video_path(None,1)
                assert not regular.can_approve_current()
                regular.save()
                regular.mark_negative()
                assert regular._job is None and regular.asset["id"]==identifier
                assert legacy.get_asset(identifier)==legacy_before
                initial_points=deepcopy(embedded.canvas.landmarks)
                embedded.x.setText("3");embedded.y.setText("2");embedded.apply.click()
                changed_points=deepcopy(embedded.canvas.landmarks)
                assert changed_points!=initial_points,embedded.status.text()
                embedded.undo.click()
                assert embedded.canvas.landmarks==initial_points
                embedded.redo.click()
                assert embedded.canvas.landmarks==changed_points
                assert regular.save_btn.isEnabled()
                regular.save_btn.click()
                assert embedded.revision==saved["revision"]+1,embedded.status.text()
                saved={"revision":embedded.revision,"evidenceSha256":embedded.evidence_sha}
                verified=read_keypoint_editor(root,session,identifier,
                                              saved["revision"],saved["evidenceSha256"])
                assert verified["landmarks"]["instances"]==changed_points["instances"]
                assert verified["landmarks"]["baseRevisionContentSha256"]!=changed_points["baseRevisionContentSha256"]
                assert verified["attributes"]==candidate and verified["objects"]==expected_objects
                assert legacy.get_asset(identifier)==legacy_before
                assert regular.leave_keypoints()
                assert regular.canvas is normal_canvas
                assert regular.canvas.objects==normal_geometry
                assert regular.canvas.isVisible()
                assert regular.acceptDrops()==accepts_drops
            finally:
                if regular.keypoint_panel is not None:
                    regular.keypoint_panel.canvas.saved_landmarks=deepcopy(
                        regular.keypoint_panel.canvas.landmarks)
                    regular.keypoint_panel.canvas.saved_observations=deepcopy(
                        regular.keypoint_panel.canvas.observations)
                regular.close()
    undo=restore_keypoint_revision(root,session,identifier,saved["revision"],saved["evidenceSha256"],
                                  target_revision=n,target_evidence_sha=sha)
    assert read_keypoint_editor(root,session,identifier,undo["revision"],undo["evidenceSha256"])["attributes"]==initial_attrs
    redo=restore_keypoint_revision(root,session,identifier,undo["revision"],undo["evidenceSha256"],
                                  target_revision=saved["revision"],target_evidence_sha=saved["evidenceSha256"])
    assert read_keypoint_editor(root,session,identifier,redo["revision"],redo["evidenceSha256"])["attributes"]==candidate
    assert len(read_keypoint_history(root,session,identifier,redo["revision"],redo["evidenceSha256"])["entries"])==(5 if family==7 else 4)
    latest=read_keypoint_editor(root,session,identifier,redo["revision"],redo["evidenceSha256"])
    unset=deepcopy(candidate);unset["instances"]["face-a"].pop("AU-demo")
    updated=save_keypoint_revision(root,session,identifier,redo["revision"],redo["evidenceSha256"],
                                  latest["landmarks"],attributes=unset)
    observed=read_keypoint_editor(root,session,identifier,updated["revision"],updated["evidenceSha256"])
    assert observed["attributes"]==unset and observed["landmarks"]["instances"]==latest["landmarks"]["instances"]
    redo=restore_keypoint_revision(root,session,identifier,updated["revision"],updated["evidenceSha256"],
                                  target_revision=redo["revision"],target_evidence_sha=redo["evidenceSha256"])
    destination=tmp_path/"recovery"
    manifest=backup_keypoint_authority(root,destination,owner="qualification",offline=True)["manifestSha256"]
    reopened=tmp_path/"reopened"
    restore_keypoint_authority(destination,reopened,manifest,owner="qualification")
    assert read_keypoint_editor(reopened,session,identifier,redo["revision"],redo["evidenceSha256"])["attributes"]==candidate
    if family==7:
        # Browse real verified pages and append a selected historical state
        # through the native editor. The isolated backup above stays unchanged.
        from PySide6.QtCore import QTimer,Qt
        from desktop.keypoint_editor import KeypointHistoryDialog
        window=StudioWindow(keypoint=(root,session,identifier,redo["revision"],redo["evidenceSha256"]))
        editor=window.keypoint_panel
        try:
            window.show();app.processEvents()
            dialog=KeypointHistoryDialog(window,root,session,identifier,editor.revision,editor.evidence_sha,page_size=2)
            assert dialog.rows.count()==2 and not dialog.restore.isEnabled()
            dialog.rows.setCurrentRow(1)
            assert dialog.restore.isEnabled()
            assert "Экземпляров:" in dialog.summary.text()
            dialog.next.click()
            assert dialog.previous.isEnabled() and dialog.rows.count()>0
            dialog.previous.click()
            assert dialog.rows.item(0).data(Qt.ItemDataRole.UserRole)[0]==editor.revision
            dialog.reject()
            selected=[]
            def choose_previous():
                active=QApplication.activeModalWidget()
                assert isinstance(active,KeypointHistoryDialog)
                active.rows.setCurrentRow(1)
                selected.append(active.target)
                active.restore.click()
            monkeypatch.setattr(QMessageBox,"question",lambda *args,**kwargs:QMessageBox.StandardButton.Yes)
            QTimer.singleShot(0,choose_previous)
            head=editor.revision
            editor.history.click()
            assert selected and selected[0][0]==updated["revision"]
            assert editor.revision==head+1,editor.status.text()
            restored=read_keypoint_editor(root,session,identifier,editor.revision,editor.evidence_sha)
            assert restored["attributes"]==unset and restored["landmarks"]["instances"]==latest["landmarks"]["instances"]
            assert not editor.canvas.keypoint_dirty()
        finally:
            window.close()
    # Alter a valid, eligible value without changing the independently pinned
    # revision evidence. The revision digest must still detect the mutation.
    import json
    tampered=deepcopy(candidate);tampered["instances"]["face-a"]["AU-demo"]="ABSENT"
    with closing(sqlite3.connect(reopened/"scopes"/workspace.name/"studio.sqlite3")) as db:
        db.execute("UPDATE revision_attributes SET payload=? WHERE asset_id=? AND revision=?",
                   (json.dumps(tampered),identifier,redo["revision"]))
        db.commit()
    with pytest.raises(ValueError,match="KEYPOINT_BASE_REVISION_MISMATCH|GEOMETRY_INTENT"):
        read_keypoint_editor(reopened,session,identifier,redo["revision"],redo["evidenceSha256"])


@pytest.mark.parametrize("key",["body17","hand21-mmpose","hand21-mediapipe","face68","face468","face478"])
def test_native_pinned_source_candidate(key):
    """Actual source topology through the existing codec and Canvas; not anatomical admission."""
    import json
    from pathlib import Path
    from scripts.qualify_keypoints_schema_sources import runtime_candidates
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QApplication
    from desktop.app import Canvas
    report=json.loads((Path(__file__).resolve().parents[2]/
                       "docs/qualification/keypoints-g0-face-hand-sources.json").read_text())
    candidates=runtime_candidates(report)
    assert len({digest(canonical(d)) for d in candidates.values()})==len(candidates)
    schema=candidates[key]
    evidence=report["runtimeQualification"]["definitions"][key]
    assert digest(canonical(schema))==evidence["sha256"]
    assert len(schema["slots"])==evidence["slots"]
    assert len(schema["edges"])==evidence["edges"]
    app=QApplication.instance() or QApplication([])
    canvas=Canvas();canvas.resize(800,600)
    image=QImage(100,100,QImage.Format.Format_RGB32);image.fill(0)
    value,context=example(schema,dims=(100,100))
    for i,p in enumerate(value["instances"][0]["points"]):
        p.update(xy=[float(i%99),float(i*7%99)])
    objects=[{"id":"object-1","categoryId":"class-1",
              "points":[[0.,0.],[100.,0.],[100.,100.],[0.,100.]]}]
    canvas._install_asset_image(image,objects);canvas.install_keypoints(value,context)
    last=schema["slots"][-1]["id"]
    canvas.select_keypoint("object-1",last)
    canvas.show();app.processEvents()
    try:
        assert not canvas.grab().isNull()
        assert canvas.edit_keypoint("object-1",last,"OCCLUDED_LABELED",[98.,98.])
        edited=deepcopy(canvas.landmarks)
        assert [p["id"] for p in edited["instances"][0]["points"]]==[s["id"] for s in schema["slots"]]
        raw=canonical(edited)
        assert read_content(raw,digest(raw),**context)==edited
        canvas.undo();assert canvas.landmarks==value
        canvas.redo();assert canvas.landmarks==edited
    finally:canvas.close()


@pytest.mark.parametrize("dpr",[1.,2.])
def test_keypoint_fit_pan_source_cache_pixels(monkeypatch,dpr):
    """Check original raster path against reused viewport for nonuniform source."""
    from PySide6.QtCore import QPointF, QRectF
    from PySide6.QtGui import QColor,QImage,QPainter
    from PySide6.QtWidgets import QApplication
    from desktop.app import Canvas
    app=QApplication.instance() or QApplication([])
    canvas=Canvas();canvas.resize(320,200)
    monkeypatch.setattr(canvas,"devicePixelRatioF",lambda:dpr)
    source=QImage(1600,1000,QImage.Format.Format_RGB32);source.fill(QColor("#549183"))
    p=QPainter(source)
    for i in range(0,1600,47):
        p.fillRect(i,i%700,31,210,QColor(i%255,200,i%127))
    p.end()
    canvas._install_asset_image(source,[])
    def render(rect,active):
        target=QImage(int(320*dpr),int(200*dpr),QImage.Format.Format_RGB32)
        target.setDevicePixelRatio(dpr);target.fill(QColor("#123345"))
        canvas.landmarks={} if active else None
        painter=QPainter(target);painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        try:canvas._draw_view_image(painter,"source",rect,source)
        finally:painter.end()
        return target
    try:
        # The actual fit may be fractional; also exercise the explicitly aligned
        # opaque fast path independently of the platform's minimum widget size.
        aligned=QRectF(20,20,canvas.width()-40,canvas.height()-40)
        for base in (canvas.image_rect(),aligned):
            for dx,dy in [(0,0),(4,-3),(40,-21),(0.25,0.25),(-3,4)]:
                shifted=QRectF(base);shifted.translate(dx,dy)
                expected=render(shifted,False)
                render(base,True)
                layer=canvas._paint_cache["source"][1]
                if base==aligned:
                    assert layer.format()==QImage.Format.Format_RGB32
                    assert layer.width()==round(base.width()*dpr) and layer.height()==round(base.height()*dpr)
                assert render(shifted,True)==expected
    finally:canvas.close()


@pytest.mark.parametrize("dpr",[1.,2.])
def test_dense_keypoint_static_layers_reuse_and_invalidation(monkeypatch,dpr):
    """Dense static groups preserve z-order and geometry; only display pixels are cached."""
    import numpy as np
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor,QImage,QPainter
    from PySide6.QtWidgets import QApplication
    from desktop.app import Canvas
    app=QApplication.instance() or QApplication([])
    c=Canvas();c.resize(320,200)
    monkeypatch.setattr(c,"devicePixelRatioF",lambda:dpr)
    im=QImage(1600,1000,QImage.Format.Format_RGB32);im.fill(0xff123345)
    value,context=example(wide_schema(256,512),3,dims=(1600,1000))
    for j,row in enumerate(value["instances"]):
        for i,point in enumerate(row["points"]):
            point.update(state="VISIBLE" if i%3 else "OCCLUDED_LABELED",
                         xy=[float(30+(i*47+j*17)%1500),float(30+(i*31+j*23)%900)])
    objects=[{"id":row["instanceId"],"categoryId":"class-1",
              "points":[[0.,0.],[1600.,0.],[1600.,1000.],[0.,1000.]]} for row in value["instances"]]
    c._install_asset_image(im,objects);c.install_keypoints(value,context)
    c.select_keypoint("object-2","p0")
    def render(cached):
        q=QImage(int(320*dpr),int(200*dpr),QImage.Format.Format_RGB32)
        q.setDevicePixelRatio(dpr);q.fill(QColor("#123345"))
        p=QPainter(q);p.setRenderHint(QPainter.RenderHint.Antialiasing)
        try:
            if cached:c._paint_keypoints(p,None)
            else:c._paint_keypoint_rows(p,c.image_rect(),[r for r in c.keypoint_rows() if r["instanceId"] not in c.hidden_objects])
        finally:p.end()
        return np.frombuffer(q.constBits(),dtype=np.uint8).copy().reshape(-1,4).astype(np.int16)
    def compare():
        fast=render(True);direct=render(False)
        # Qt's RGB32 and premultiplied raster engines can round cosmetic
        # dashed boundaries differently. Require bidirectional coverage
        # within one physical pixel, no lost/extra stroke, and low color error.
        error=np.abs(fast-direct)
        assert error.mean()<0.7
        shape=(int(200*dpr),int(320*dpr))
        def coverage(pixels):
            return np.any(pixels[:,:3]!=[69,51,18],axis=1).reshape(shape)
        def dilated(mask):
            h,w=mask.shape
            padded=np.pad(mask,1,constant_values=False)
            return np.logical_or.reduce([padded[y:y+h,x:x+w] for y in range(3) for x in range(3)])
        a,b=coverage(fast),coverage(direct)
        assert np.all(~a | dilated(b)) and np.all(~b | dilated(a))
    try:
        compare()
        before=c._paint_cache["keypoints-before"][1].cacheKey()
        after=c._paint_cache["keypoints-after"][1].cacheKey()
        for x,y in [(4,-3),(-6,5)]:
            c.pan=QPointF(x,y);compare()
            assert c._paint_cache["keypoints-before"][1].cacheKey()==before
            assert c._paint_cache["keypoints-after"][1].cacheKey()==after
        assert c.edit_keypoint("object-2","p0","VISIBLE",[800.,500.])
        compare()
        assert c._paint_cache["keypoints-before"][1].cacheKey()==before
        assert c._paint_cache["keypoints-after"][1].cacheKey()==after
        c.undo();compare();c.redo();compare()
        c.hidden_objects.add("object-1");compare()
        assert "keypoints-before" not in c._paint_cache
        c.hidden_objects.clear();c.keypoint_show_edges=False;compare()
        c.pan=QPointF(.25,.25);compare()
        c.keypoint_show_labels=True;compare()
        assert not any(k.startswith("keypoints-") for k in c._paint_cache)
        c.keypoint_show_labels=False
        c._paint_cache.clear();monkeypatch.setattr(c,"PAINT_CACHE_BYTES",0);compare()
        assert not any(k.startswith("keypoints-") for k in c._paint_cache)
        assert c.landmarks is not None and len(c._undo)==1
        c._install_asset_image(im,objects)
        assert not c._paint_cache and not c._keypoint_render_tokens
    finally:c.close()


def test_keypoint_normalization_size_is_exact_compact_utf8():
    import json
    from backend.studio.cv2d_keypoints import normalize_content_with_size
    value,context=example(instances=2,dims=(100,100))
    row=value["instances"][0]
    binding=context["bindings"].pop(row["instanceId"])
    row["instanceId"]="человек-一"
    context["bindings"][row["instanceId"]]=binding
    row["points"][0]["xy"]=[-0.,1.23456789]
    normalized,size=normalize_content_with_size(value,**context)
    assert normalized==normalize_content(value,**context)
    assert size==len(json.dumps(normalized,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf-8"))
    assert size==len(canonical(normalized))

def test_keypoints_coco_candidate_projection_and_independent_reader():
    from pycocotools.coco import COCO
    from backend.studio.cv2d_keypoint_coco_candidate import project_keypoints_candidate
    import json
    d,t,revision=revision_fixture()
    policy=kp_policy(d,t)
    content=revision_content(d,t,revision,policy)
    content["instances"][0]["points"]=[
        {"id":"left","state":"VISIBLE","xy":[0.,0.]},
        {"id":"right","state":"OCCLUDED_LABELED","xy":[6.,2.]},
        {"id":"center","state":"NOT_APPLICABLE","xy":None}]
    raw,_=build_keypoint_evidence_set(d,t,revision,[claim(policy)],content)
    pins={digest(policy):policy}
    kwargs=dict(image_id=10,file_name="asset.png",category_ids={"PL-DAMAGE":3},
                annotation_ids={"object-1":20})
    result=project_keypoints_candidate(raw,digest(raw),d,t,revision,pins,digest(policy),**kwargs)
    coco=COCO()
    coco.dataset=json.loads(json.dumps(result["coco"],allow_nan=False))
    coco.createIndex()
    ann=coco.loadAnns([20])[0]
    assert ann["keypoints"]==[0.,0.,2,6.,2.,1,0,0,0]
    assert ann["num_keypoints"]==2
    assert ann["bbox"]==[0.,0.,7.,3.] and ann["area"]==21.
    assert ann["segmentation"]==[] and ann["iscrowd"]==0
    assert coco.cats[3]["skeleton"]==[[1,2]]
    assert result["source"]["instances"]["object-1"]["unlocatedStates"]=={"center":"NOT_APPLICABLE"}
    assert project_keypoints_candidate(raw,digest(raw),d,t,revision,pins,digest(policy),**kwargs)==result
    with pytest.raises(ValueError,match="KEYPOINT_BYTES_DIGEST"):
        project_keypoints_candidate(raw,"0"*64,d,t,revision,pins,digest(policy),**kwargs)
    with pytest.raises(ValueError,match="KEYPOINT_COCO_ANNOTATION_IDS"):
        project_keypoints_candidate(raw,digest(raw),d,t,revision,pins,digest(policy),
                                   **dict(kwargs,annotation_ids={"object-1":True}))
    with pytest.raises(ValueError,match="KEYPOINT_COCO_FILE_NAME"):
        project_keypoints_candidate(raw,digest(raw),d,t,revision,pins,digest(policy),
                                   **dict(kwargs,file_name="bad"+chr(0)))
    content["instances"][0]["points"][2]["state"]="UNKNOWN"
    blocked,_=build_keypoint_evidence_set(d,t,revision,[claim(policy)],content)
    with pytest.raises(ValueError,match="KEYPOINT_COCO_BLOCKED"):
        project_keypoints_candidate(blocked,digest(blocked),d,t,revision,pins,digest(policy),**kwargs)

def test_keypoint_coco_preview_rebuilds_exact_bytes_and_rejects_stale():
    from backend.studio.cv2d_keypoint_coco_candidate import (
        preview_keypoints_coco_candidate, verify_keypoints_coco_preview)
    d,t,revision=revision_fixture()
    kp=kp_policy(d,t)
    raw,_=build_keypoint_evidence_set(d,t,revision,[claim(kp)],revision_content(d,t,revision,kp))
    args=(raw,digest(raw),d,t,revision,{digest(kp):kp},digest(kp))
    kwargs=dict(image_id=1,file_name="asset.png",category_ids={"PL-DAMAGE":1},
                annotation_ids={"object-1":1})
    preview=preview_keypoints_coco_candidate(*args,**kwargs)
    assert digest(preview["cocoBytes"])==preview["evidence"]["cocoSha256"]
    assert verify_keypoints_coco_preview(preview["previewSha256"],*args,**kwargs)==preview["cocoBytes"]
    with pytest.raises(ValueError,match="KEYPOINT_COCO_PREVIEW_STALE"):
        verify_keypoints_coco_preview(preview["previewSha256"],*args,**dict(kwargs,file_name="other.png"))


def test_hflip_candidate_permutation_roundtrip_and_refusals():
    from backend.studio.cv2d_keypoints import hflip_points_candidate
    schema=definition()
    points=[{"id":"left","state":"VISIBLE","xy":[1.,0.]},
            {"id":"right","state":"OCCLUDED_LABELED","xy":[5.,2.]},
            {"id":"center","state":"NOT_APPLICABLE","xy":None}]
    before=deepcopy(points)
    mirrored=hflip_points_candidate(points,schema,7,3)
    assert mirrored==[{"id":"left","state":"OCCLUDED_LABELED","xy":[1.,2.]},
                      {"id":"right","state":"VISIBLE","xy":[5.,0.]},
                      {"id":"center","state":"NOT_APPLICABLE","xy":None}]
    assert hflip_points_candidate(mirrored,schema,7,3)==points==before
    without_mapping=deepcopy(schema);without_mapping["hflip"]=None
    with pytest.raises(ValueError,match="HFLIP_MAPPING_REQUIRED"):
        hflip_points_candidate(points,without_mapping,7,3)
    wrong=deepcopy(points);wrong[0]["xy"]=[7,0]
    with pytest.raises(ValueError,match="COORDINATE_DOMAIN"):
        hflip_points_candidate(wrong,schema,7,3)
    wrong=deepcopy(points);wrong[0]["id"]="right"
    with pytest.raises(ValueError,match="HFLIP_POINTS"):
        hflip_points_candidate(wrong,schema,7,3)
    asymmetric=deepcopy(schema);asymmetric["slots"][0]["allowNA"]=True
    na=deepcopy(points);na[0].update(state="NOT_APPLICABLE",xy=None)
    with pytest.raises(ValueError,match="HFLIP_NA_POLICY"):
        hflip_points_candidate(na,asymmetric,7,3)
    assert points==before


def test_iste_optional_observation_admission_fails_closed():
    from backend.studio.cv2d_revision_draft import iste_empty_observations
    from backend.studio.typed_attributes import EMPTY,OBSERVATION_STATES
    optional=dict(scope="INSTANCE",required=False,type="ENUM",constraints={"options":list(OBSERVATION_STATES)},
        augmentationPolicy="REVIEW",categoryIds=["PL-DAMAGE"],attributeId="AU-demo",name="AU-demo")
    assert iste_empty_observations({"attributeDefinitions":[optional]},EMPTY)
    for change in ({"required":True},{"scope":"MATERIAL"},{"type":"TEXT"},{"augmentationPolicy":"INHERIT"},
                   {"constraints":{"options":["PRESENT","ABSENT"]}}):
        assert not iste_empty_observations({"attributeDefinitions":[dict(optional,**change)]},EMPTY)
    assert not iste_empty_observations({"attributeDefinitions":[optional]},
                                       {"material":{},"instances":{"obj":{"AU-demo":"PRESENT"}}})


def test_transform_policy_v2_is_explicit_and_strict():
    from backend.studio.cv2d_keypoint_policy import allowed_transform_operations,verify_keypoint_policy
    d,t,_=revision_fixture()
    old=kp_policy(d,t);assert not allowed_transform_operations({digest(old):json_object(old)})
    raw=build_keypoint_policy(d,t,domain="transform-test",selection_mode="EXACT",category_code=DAMAGE_CODE,
        guideline_version="1",guideline_text="Identity only for approved transforms.",
        definitions={DAMAGE_CODE:dict(definition(),categoryCode=DAMAGE_CODE)},transform_operations=["VFLIP","CROP"])
    value=verify_keypoint_policy(raw,digest(raw),d,t)
    assert allowed_transform_operations({digest(raw):value})=={"VFLIP","CROP"}
    assert not allowed_transform_operations({digest(raw):value,digest(old):json_object(old)})
    value["transformPolicy"]["slotMapping"]="GUESS"
    with pytest.raises(ValueError,match="KEYPOINT_POLICY_SEMANTIC_MISMATCH"):
        verify_keypoint_policy(canonical(value),digest(canonical(value)),d,t)
