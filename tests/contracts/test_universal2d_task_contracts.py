"""Candidate B/C reference contracts; no approval, DB, or live exchange."""
import copy
import json
import pytest
from backend.studio.project_taxonomy import Descriptor
from backend.studio.training_class_mapping import (canonical,digest,build_cv2d_mapping,
    verify_cv2d_mapping,cv2d_encode,cv2d_decode,cv2d_classification_target)
from backend.studio.cv2d_task_policy import build_policy,verify_policy,build_evidence,verify_evidence


def tax(material_only=False):
    def c(key,code,name,scope,parent=None,assign=True):
        return dict(categoryId=key,code=code,name=name,scope=scope,parentId=parent,
                    cocoId=int(code) if assign and scope in ("INSTANCE","BOTH") else None,
                    assignable=assign,active=True,description="")
    cats=[c("m","001000000","Материал","MATERIAL",assign=False),
          c("a","001001000","Лист","MATERIAL","m"),
          c("b","001002000","Стебель","MATERIAL","m")]
    if not material_only:
        cats.extend([c("i","002000000","Объекты","INSTANCE",assign=False),
                     c("d","002001000","Повреждение","INSTANCE","i"),
                     c("n","002002000","Ткань","INSTANCE","i")])
    raw=canonical(dict(schemaVersion=1,projectId="plants",taxonomyId="plants-mlh915-h9-333-taxonomy",
        taxonomyVersion="1.0.0",displayName="Fixture",categories=cats,
        attributeDefinitions=[],materialRules={"negativeAllowed":True}))
    return Descriptor("plants","plants-mlh915-h9-333-taxonomy","1.0.0",digest(raw),len(raw)),raw


def revision(d,labels=None,objects=None):
    return dict(projectId=d.project_id,userId="annotator-a",imageId="asset1",annotationRevision=1,
                imageSha256="a"*64,taxonomySha256=d.sha256,width=32,height=32,
                materialCategoryIds=["a"] if labels is None else labels,
                objects=[] if objects is None else objects,
                attributes={"material":{},"instances":{}},
                imageDisposition="ANNOTATED" if objects else "UNLABELED",
                sourceSha256="c"*64,groupId="group1",provenanceSha256="d"*64,
                saraProvenanceSha256=None)


def rect(key,cat,x=1):
    return dict(id=key,categoryId=cat,points=[[x,1],[x+4,1],[x+4,5],[x,5]])


def policy(d,t,profile,**kw):
    return build_policy(d,t,profile,domain="fixture",guideline_version="1.0.0",
                        guideline_text="Fixture: review task domain and full label semantics.",**kw)


def evaluate(d,t,p,rev,facts):
    e,result=build_evidence(d,t,p,digest(p),rev,facts)
    assert verify_evidence(e,digest(e),d,t,p,digest(p),rev)==result
    assert result["reviewVerified"] is False and result["trainingEligible"] is False
    return e,result


def dataset(d):
    item=dict(userId="annotator-a",operationId="op1",receiptId="receipt1",
        archiveSha256="1"*64,manifestDigest="2"*64,imageId="asset1",imageSha256="a"*64,
        annotationRevision=1,sourceId="source1",sourceVersion=1,sourceSha256="c"*64,
        sourceOrigin="LOCAL_IMAGE",groupId="group1",split="TRAIN",reviewer="reviewer-a",
        reviewedAt="2026-12-15T00:00:00Z")
    return canonical(dict(schemaVersion="MOCK_DATASET_SNAPSHOT_1",mode="MOCK",
        trainingEligible=False,qualification="PREPARATION_ONLY",
        splitPolicy="EXPLICIT_PROJECT_SOURCE_SHA256_V1",groupCounts={"TRAIN":1,"VAL":0,"TEST":0},
        items=[item],projectId=d.project_id,datasetId="ds",version=1,taxonomySha256=d.sha256,
        createdAt="2026-12-15T00:01:00Z",createdBy="reviewer-a"))


def mapping(d,t,p,adapter):
    ds=dataset(d)
    raw=build_cv2d_mapping(d,t,ds,digest(ds),p,digest(p),adapter)
    return raw,verify_cv2d_mapping(raw,digest(raw),d,t,ds,digest(ds),p,digest(p),adapter)


def test_material_only_single_label_and_no_fake_negative():
    d,t=tax(True)
    p=policy(d,t,"CLASSIFICATION",classification_mode="SINGLE_LABEL")
    _,result=evaluate(d,t,p,revision(d),
        {"classStates":{"001001000":"POSITIVE","001002000":"NEGATIVE"},"domainComplete":True})
    assert result["status"]=="CANDIDATE_READY" and result["geometryStatus"]=="NOT_APPLICABLE"
    _,m=mapping(d,t,p,"CLASSIFICATION_SINGLE")
    assert m["label_space_size"]==2 and all(c["coco_category_id"] is None for c in m["classes"])
    assert cv2d_classification_target(m,{"001001000":"POSITIVE","001002000":"NEGATIVE"})==0
    assert cv2d_decode(m,1)["category_title"]=="Стебель"


def test_multilabel_unknown_mask_and_all_unknown():
    d,t=tax()
    p=policy(d,t,"CLASSIFICATION",classification_mode="MULTI_LABEL")
    states={"001001000":"POSITIVE","001002000":"UNKNOWN"}
    _,result=evaluate(d,t,p,revision(d),{"classStates":states,"domainComplete":False})
    assert result["status"]=="CANDIDATE_READY"
    _,m=mapping(d,t,p,"CLASSIFICATION_MULTI")
    assert cv2d_classification_target(m,states)=={"target":[1,0],"supervisionMask":[1,0]}
    states={k:"UNKNOWN" for k in states}
    _,result=evaluate(d,t,p,revision(d,labels=[]),{"classStates":states,"domainComplete":False})
    assert result["status"]=="BLOCKED"
    with pytest.raises(ValueError):cv2d_classification_target(m,states)


@pytest.mark.parametrize("states,complete",[
    ({"001001000":"POSITIVE","001002000":"UNKNOWN"},True),
    ({"001001000":"NEGATIVE","001002000":"NEGATIVE"},True),
    ({"001001000":"POSITIVE"},False),
    ({"001001000":"POSITIVE","001002000":"POSITIVE"},True),
])
def test_invalid_class_evidence(states,complete):
    d,t=tax();p=policy(d,t,"CLASSIFICATION",classification_mode="MULTI_LABEL")
    with pytest.raises(ValueError):evaluate(d,t,p,revision(d),{"classStates":states,"domainComplete":complete})


@pytest.mark.parametrize("profile",["OBJECT_DETECTION","INSTANCE_SEGMENTATION","ORIENTED_BOUNDING_BOX"])
def test_object_coverage_and_negative(profile):
    d,t=tax();p=policy(d,t,profile)
    for coverage,expected in [("COMPLETE","CANDIDATE_READY"),("PARTIAL","BLOCKED"),("UNKNOWN","BLOCKED")]:
        _,result=evaluate(d,t,p,revision(d,objects=[rect("o","d")]),
                          {"objectCoverage":coverage,"negativeConfirmed":False})
        assert result["status"]==expected
    _,result=evaluate(d,t,p,dict(revision(d),imageDisposition="NEGATIVE"),
                      {"objectCoverage":"COMPLETE","negativeConfirmed":True})
    assert result["status"]=="CANDIDATE_READY" and result["geometryStatus"]=="EMPTY"
    with pytest.raises(ValueError):evaluate(d,t,p,revision(d,objects=[rect("o","d")]),
                                            {"objectCoverage":"COMPLETE","negativeConfirmed":True})


def test_semantic_coverage_and_cross_class_conflict():
    d,t=tax();p=policy(d,t,"SEMANTIC_SEGMENTATION")
    for coverage,ignore,bg in [("FOREGROUND_ONLY",1008,0),("WHOLE_DOMAIN",0,1008)]:
        _,result=evaluate(d,t,p,revision(d,objects=[rect("o","d")]),{"pixelCoverage":coverage})
        assert result["status"]=="CANDIDATE_READY"
        assert result["details"]["ignorePixels"]==ignore and result["details"]["backgroundPixels"]==bg
    _,result=evaluate(d,t,p,revision(d,objects=[rect("o","d"),rect("p","n",2)]),
                      {"pixelCoverage":"FOREGROUND_ONLY"})
    assert result["reasons"]==["SEMANTIC_CROSS_CLASS_OVERLAP"]
    _,result=evaluate(d,t,p,revision(d),{"pixelCoverage":"FOREGROUND_ONLY"})
    assert result["reasons"]==["ALL_PIXELS_IGNORED"]


def test_anomaly_scope_distinguishes_nondefect_and_unknown():
    d,t=tax();p=policy(d,t,"ANOMALY_DETECTION",selection_mode="EXACT",category_code="002001000")
    _,result=evaluate(d,t,p,revision(d,objects=[rect("o","n")]),
        {"conditionStatus":"NORMAL","pixelTruth":"VERIFIED_EMPTY"})
    assert result["status"]=="CANDIDATE_READY" and result["details"]["normalFitCandidate"]
    _,result=evaluate(d,t,p,revision(d,objects=[rect("o","d")]),
        {"conditionStatus":"ANOMALOUS","pixelTruth":"VERIFIED_COMPLETE_MASK"})
    assert result["status"]=="CANDIDATE_READY" and not result["details"]["normalFitCandidate"]
    _,result=evaluate(d,t,p,revision(d),{"conditionStatus":"UNKNOWN","pixelTruth":"NOT_PROVIDED"})
    assert result["status"]=="BLOCKED"
    with pytest.raises(ValueError):evaluate(d,t,p,revision(d,objects=[rect("o","d")]),
        {"conditionStatus":"NORMAL","pixelTruth":"VERIFIED_EMPTY"})
    _,m=mapping(d,t,p,"ANOMALY_CONDITION")
    assert m["condition_indices"]=={"NORMAL":0,"ANOMALOUS":1,"UNKNOWN":None}
    assert m["classes"][0]["training_class_index"] is None
    with pytest.raises(ValueError):cv2d_encode(m,"002001000")


def test_image_only_anomaly_on_material_taxonomy():
    d,t=tax(True);p=policy(d,t,"ANOMALY_DETECTION",selection_mode="NONE")
    _,result=evaluate(d,t,p,revision(d),{"conditionStatus":"NORMAL","pixelTruth":"NOT_PROVIDED"})
    assert result["geometryStatus"]=="NOT_APPLICABLE"
    with pytest.raises(ValueError):evaluate(d,t,p,revision(d),
        {"conditionStatus":"NORMAL","pixelTruth":"VERIFIED_EMPTY"})


@pytest.mark.parametrize("profile,adapter,offset,ignore",[
    ("OBJECT_DETECTION","YOLO_DETECTION",0,None),
    ("OBJECT_DETECTION","TORCHVISION_FASTER_RCNN",1,None),
    ("INSTANCE_SEGMENTATION","TORCHVISION_MASK_RCNN",1,None),
    ("INSTANCE_SEGMENTATION","YOLO_SEGMENTATION",0,None),
    ("INSTANCE_SEGMENTATION","DETECTRON2_INSTANCE_SEGMENTATION",0,None),
    ("SEMANTIC_SEGMENTATION","SEMANTIC_MASK",1,255),
    ("ORIENTED_BOUNDING_BOX","YOLO_OBB",0,None),
])
def test_mapping_label_spaces(profile,adapter,offset,ignore):
    d,t=tax();p=policy(d,t,profile,selection_mode="SUBTREE",category_code="002000000")
    raw,m=mapping(d,t,p,adapter)
    assert raw==mapping(d,t,p,adapter)[0]
    assert m["ignore_index"]==ignore and m["label_space_size"]==2+offset
    assert cv2d_encode(m,"002001000")==offset
    assert cv2d_decode(m,offset)=={"category_code":"002001000","category_title":"Повреждение",
                                   "coco_category_id":2001000}
    with pytest.raises(ValueError):cv2d_decode(m,True)
    if offset:
        with pytest.raises(ValueError):cv2d_decode(m,0)


def test_policy_mapping_and_evidence_tamper_stale_revision():
    d,t=tax();p=policy(d,t,"OBJECT_DETECTION")
    rev=revision(d,objects=[rect("o","d")])
    raw,_=evaluate(d,t,p,rev,{"objectCoverage":"COMPLETE","negativeConfirmed":False})
    for change in ({"annotationRevision":2},{"imageSha256":"b"*64},{"objects":[rect("o","d",3)]},
                   {"userId":"annotator-b"},{"materialCategoryIds":["b"]},
                   {"sourceSha256":"e"*64},{"groupId":"group2"},{"provenanceSha256":"e"*64},
                   {"saraProvenanceSha256":"e"*64}):
        with pytest.raises(ValueError):verify_evidence(raw,digest(raw),d,t,p,digest(p),dict(rev,**change))
    altered=json.loads(p);altered["classes"][0]["category_title"]="false"
    forged=canonical(altered)
    with pytest.raises(ValueError):verify_policy(forged,digest(forged),d,t)
    m,_=mapping(d,t,p,"YOLO_DETECTION")
    altered=json.loads(m);altered["classes"][0]["training_class_index"]=8
    forged=canonical(altered);ds=dataset(d)
    with pytest.raises(ValueError):verify_cv2d_mapping(forged,digest(forged),d,t,ds,digest(ds),p,digest(p),"YOLO_DETECTION")
    with pytest.raises(ValueError):mapping(d,t,p,"YOLO_OBB")


def test_scope_and_reserved_profile_fail_closed():
    d,t=tax();p=policy(d,t,"OBJECT_DETECTION",selection_mode="EXACT",category_code="002001000")
    with pytest.raises(ValueError):evaluate(d,t,p,revision(d,objects=[rect("o","n")]),
        {"objectCoverage":"COMPLETE","negativeConfirmed":False})
    with pytest.raises(ValueError):policy(d,t,"OBJECT_DETECTION",selection_mode="NONE")
    with pytest.raises(ValueError):policy(d,t,"CLASSIFICATION",classification_mode="SINGLE_LABEL",
                                         selection_mode="EXACT",category_code="002001000")


def retax(d,raw,**updates):
    snap=json.loads(raw);snap.update(updates);raw=canonical(snap)
    return Descriptor(d.project_id,d.taxonomy_id,d.version,digest(raw),len(raw)),raw


def test_material_rules_and_attributes_parity():
    d,t=tax()
    d,t=retax(d,t,materialRules={"minCategories":1,"maxCategories":1,"negativeAllowed":True},
        attributeDefinitions=[dict(attributeId="confirmed",name="Checked",scope="MATERIAL",
          categoryIds=["a"],type="BOOL",required=True,constraints={})])
    p=policy(d,t,"OBJECT_DETECTION")
    facts={"objectCoverage":"COMPLETE","negativeConfirmed":False}
    rev=revision(d,objects=[rect("o","d")])
    with pytest.raises(ValueError,match="REQUIRED_ATTRIBUTE"):
        evaluate(d,t,p,rev,facts)
    rev["attributes"]["material"]["confirmed"]=True
    raw,result=evaluate(d,t,p,rev,facts)
    assert result["status"]=="CANDIDATE_READY"
    changed=copy.deepcopy(rev);changed["attributes"]["material"]["confirmed"]=False
    with pytest.raises(ValueError,match="STALE"):
        verify_evidence(raw,digest(raw),d,t,p,digest(p),changed)
    with pytest.raises(ValueError,match="CARDINALITY"):
        evaluate(d,t,p,dict(rev,materialCategoryIds=["a","b"]),facts)
    _,result=evaluate(d,t,p,dict(rev,materialCategoryIds=[],attributes={"material":{},"instances":{}}),facts)
    assert "MATERIAL_CLASSIFICATION_REQUIRED" in result["reasons"]


def test_semantic_background_requires_negative_disposition_and_permission():
    d,t=tax();p=policy(d,t,"SEMANTIC_SEGMENTATION")
    facts={"pixelCoverage":"WHOLE_DOMAIN"}
    _,result=evaluate(d,t,p,revision(d),facts)
    assert result["reasons"]==["SEMANTIC_BACKGROUND_NEGATIVE_NOT_ADMITTED"]
    _,result=evaluate(d,t,p,dict(revision(d),imageDisposition="NEGATIVE"),facts)
    assert result["status"]=="CANDIDATE_READY"
    d,t=retax(d,t,materialRules={"negativeAllowed":False})
    p=policy(d,t,"SEMANTIC_SEGMENTATION")
    _,result=evaluate(d,t,p,revision(d),facts)
    assert result["status"]=="BLOCKED"
    with pytest.raises(ValueError):
        evaluate(d,t,p,dict(revision(d),imageDisposition="NEGATIVE"),facts)


def test_domain_guideline_projection_and_single_label():
    d,t=tax()
    with pytest.raises(ValueError,match="TWO_CLASSES"):
        policy(d,t,"CLASSIFICATION",classification_mode="SINGLE_LABEL",
               selection_mode="EXACT",category_code="001001000")
    p=policy(d,t,"CLASSIFICATION",classification_mode="MULTI_LABEL",
             selection_mode="EXACT",category_code="001001000",
             classification_projection="PRESERVE_OUTSIDE_SCOPE")
    rev=revision(d,labels=["a","b"]);facts={"classStates":{"001001000":"POSITIVE"},"domainComplete":True}
    _,result=evaluate(d,t,p,rev,facts)
    assert result["details"]["outsideScopeMaterialCodes"]==["001002000"]
    strict=policy(d,t,"CLASSIFICATION",classification_mode="MULTI_LABEL",
                  selection_mode="EXACT",category_code="001001000")
    with pytest.raises(ValueError):evaluate(d,t,strict,rev,facts)
    changed=build_policy(d,t,"CLASSIFICATION",domain="fixture",guideline_version="1.0.1",
        guideline_text="New semantics",classification_mode="MULTI_LABEL",
        selection_mode="EXACT",category_code="001001000",classification_projection="PRESERVE_OUTSIDE_SCOPE")
    assert digest(p)!=digest(changed)
    raw,_=evaluate(d,t,p,rev,facts)
    with pytest.raises(ValueError):verify_evidence(raw,digest(raw),d,t,changed,digest(changed),rev)


def test_anomaly_partial_pixel_truth_and_split():
    from backend.studio.cv2d_dataset_contract import anomaly_candidate_use
    d,t=tax();p=policy(d,t,"ANOMALY_DETECTION",selection_mode="EXACT",category_code="002001000")
    for truth,expected in [("VERIFIED_PARTIAL_MASK",False),("VERIFIED_COMPLETE_MASK",True)]:
        _,result=evaluate(d,t,p,revision(d,objects=[rect("o","d")]),
                          {"conditionStatus":"ANOMALOUS","pixelTruth":truth})
        assert result["details"]["pixelEvaluationCandidate"] is expected
        assert anomaly_candidate_use("TRAIN",result)=="EXCLUDED"
        assert anomaly_candidate_use("TEST",result)=="EVALUATION_CANDIDATE"
    _,result=evaluate(d,t,p,revision(d),{"conditionStatus":"NORMAL","pixelTruth":"NOT_PROVIDED"})
    assert anomaly_candidate_use("TRAIN",result)=="NORMAL_FIT_CANDIDATE"
    with pytest.raises(ValueError):evaluate(d,t,p,revision(d,objects=[rect("o","d")]),
                          {"conditionStatus":"ANOMALOUS","pixelTruth":"VERIFIED_MASK"})


def test_mapping_immutable_and_snapshot_inventory():
    d,t=tax();p=policy(d,t,"OBJECT_DETECTION")
    raw,m=mapping(d,t,p,"YOLO_DETECTION")
    rows=m["classes"];rows[0]["training_class_index"]=999
    assert cv2d_encode(m,"002001000")==0
    with pytest.raises(ValueError):cv2d_encode(json.loads(raw),"002001000")
    ds=json.loads(dataset(d))
    for bad in (dict(ds,items=[]),dict(ds,groupCounts={"TRAIN":2,"VAL":0,"TEST":0}),
                dict(ds,items=ds["items"]*2)):
        b=canonical(bad)
        with pytest.raises(ValueError):build_cv2d_mapping(d,t,b,digest(b),p,digest(p),"YOLO_DETECTION")
    bad=copy.deepcopy(ds)
    bad["items"].append(dict(bad["items"][0],imageId="asset2",operationId="op2",
                            receiptId="receipt2",split="VAL"))
    b=canonical(bad)
    with pytest.raises(ValueError,match="SPLIT_CONFLICT"):
        build_cv2d_mapping(d,t,b,digest(b),p,digest(p),"YOLO_DETECTION")


@pytest.mark.parametrize("count,expected_ignore",[(254,255),(255,65535),(1996,65535)])
def test_semantic_mapping_boundaries_and_scope(count,expected_ignore):
    d,t=tax(True);snap=json.loads(t)
    # 3 material rows + instance root + up to 1996 descendants, all H9 valid.
    snap["categories"].append(dict(categoryId="root-i",code="002000000",name="Root",scope="INSTANCE",
        parentId=None,cocoId=None,assignable=False,active=True,description=""))
    for i in range(count):
        # Two grouping levels not needed for the first 999; for larger
        # scope, use assignable group nodes as parents of third-level nodes.
        code=f"002{i+1:03d}000" if i<999 else f"002001{i-998:03d}"
        parent="root-i" if i<999 else "x0"
        snap["categories"].append(dict(categoryId=f"x{i}",code=code,name=f"Class {i}",
            scope="BOTH" if i==0 else "INSTANCE",parentId=parent,cocoId=int(code),
            assignable=True,active=True,description=""))
    d,t=retax(d,t,categories=snap["categories"])
    p=policy(d,t,"SEMANTIC_SEGMENTATION")
    _,m=mapping(d,t,p,"SEMANTIC_MASK")
    assert m["num_classes"]==count and m["ignore_index"]==expected_ignore
    assert m["label_space_size"]==count+1
    assert cv2d_encode(m,"002001000")==1
    assert cv2d_decode(m,count)["category_code"]==m["classes"][-1]["category_code"]
    # A reversed taxonomy is a different immutable snapshot; class rank
    # equality does not mean its digest or mapping bytes should be equal.
    d2,t2=retax(d,t,categories=list(reversed(snap["categories"])))
    _,m2=mapping(d2,t2,policy(d2,t2,"SEMANTIC_SEGMENTATION"),"SEMANTIC_MASK")
    assert m["classes"]==m2["classes"]
    assert m["taxonomy_sha256"]!=m2["taxonomy_sha256"]


def test_material_both_retired_and_historical_taxonomy():
    d,t=tax();snap=json.loads(t)
    snap["categories"][1].update(scope="BOTH",cocoId=1001000)
    snap["categories"][2]["active"]=False
    d,t=retax(d,t,categories=snap["categories"])
    p=policy(d,t,"CLASSIFICATION",classification_mode="MULTI_LABEL")
    _,m=mapping(d,t,p,"CLASSIFICATION_MULTI")
    assert m["num_classes"]==1 and cv2d_decode(m,0)["category_code"]=="001001000"
    with pytest.raises(ValueError):cv2d_encode(m,"001002000")
    snap["categories"][1]["name"]="Renamed"
    d2,t2=retax(d,t,categories=snap["categories"],taxonomyVersion="2.0.0")
    d2=Descriptor(d2.project_id,d2.taxonomy_id,"2.0.0",d2.sha256,d2.size)
    _,m2=mapping(d2,t2,policy(d2,t2,"CLASSIFICATION",classification_mode="MULTI_LABEL"),"CLASSIFICATION_MULTI")
    assert cv2d_decode(m,0)["category_title"]=="Лист"
    assert cv2d_decode(m2,0)["category_title"]=="Renamed"


def test_verified_mapping_constructor_checks_full_context_and_lookup_no_reparse(monkeypatch):
    import backend.studio.training_class_mapping as compiler
    d,t=tax();p=policy(d,t,"OBJECT_DETECTION")
    raw,m=mapping(d,t,p,"YOLO_DETECTION")
    with pytest.raises(TypeError):compiler.VerifiedCandidateMapping(raw)
    forged=json.loads(raw);forged["classes"][0]["training_class_index"]=999
    forged=canonical(forged);ds=dataset(d)
    with pytest.raises(ValueError,match="SEMANTIC_MISMATCH"):
        compiler.VerifiedCandidateMapping(forged,digest(forged),d,t,ds,digest(ds),
                                          p,digest(p),"YOLO_DETECTION")
    def forbidden(*args):raise AssertionError("unexpected JSON reparse")
    monkeypatch.setattr(compiler,"json_object",forbidden)
    for _ in range(100):
        assert compiler.cv2d_encode(m,"002001000")==0
        row=compiler.cv2d_decode(m,0);row["category_title"]="changed"
        assert compiler.cv2d_decode(m,0)["category_title"]=="Повреждение"
    with pytest.raises(TypeError):m._by_code["002001000"]=999


def test_project_image_id_collision_across_users():
    from backend.studio.cv2d_dataset_contract import validate_snapshot_inventory
    d,t=tax();ds=json.loads(dataset(d))
    ds["items"].append(dict(ds["items"][0],userId="annotator-b",
                            operationId="op2",receiptId="receipt2"))
    with pytest.raises(ValueError,match="DUPLICATE"):validate_snapshot_inventory(ds)


def test_blocked_anomaly_has_no_ready_flags():
    from backend.studio.cv2d_dataset_contract import anomaly_candidate_use
    d,t=tax();p=policy(d,t,"ANOMALY_DETECTION")
    _,result=evaluate(d,t,p,revision(d,labels=[]),
        {"conditionStatus":"NORMAL","pixelTruth":"VERIFIED_EMPTY"})
    assert result["status"]=="BLOCKED"
    assert result["details"]["conditionStatus"]=="NORMAL"
    assert not result["details"]["normalFitCandidate"]
    assert not result["details"]["pixelEvaluationCandidate"]
    assert anomaly_candidate_use("TRAIN",result)=="EXCLUDED"


def test_revision_serialization_normalizes_geometry_not_exact_source_bytes():
    d,t=tax();p=policy(d,t,"OBJECT_DETECTION")
    rev=revision(d,objects=[rect("o","d",0)])
    rev["objects"][0]["points"][0][0]=-0.0
    facts={"objectCoverage":"COMPLETE","negativeConfirmed":False}
    raw,_=evaluate(d,t,p,rev,facts)
    alt=copy.deepcopy(rev)
    alt["objects"][0]["points"]=[[float(x) if x else 0.0,float(y)] for x,y in alt["objects"][0]["points"]]
    assert canonical(rev)!=canonical(alt)
    assert build_evidence(d,t,p,digest(p),alt,facts)[0]==raw
    alt["objects"][0]["points"]=alt["objects"][0]["points"][1:]+alt["objects"][0]["points"][:1]
    with pytest.raises(ValueError,match="STALE"):verify_evidence(raw,digest(raw),d,t,p,digest(p),alt)


def test_multi_task_evidence_set_same_profile_distinct_policy_and_tamper():
    from backend.studio.cv2d_task_policy import build_evidence_set,verify_evidence_set
    d,t=tax();rev=revision(d,objects=[rect("o","d")])
    p=policy(d,t,"OBJECT_DETECTION")
    q=policy(d,t,"SEMANTIC_SEGMENTATION")
    p2=build_policy(d,t,"OBJECT_DETECTION",domain="other-domain",guideline_version="1",
                    guideline_text="Different reviewed inspection scope.")
    f={"objectCoverage":"COMPLETE","negativeConfirmed":False}
    claims=[(p,digest(p),f),(q,digest(q),{"pixelCoverage":"FOREGROUND_ONLY"}),(p2,digest(p2),f)]
    pins={digest(x):x for x in (p,q,p2)}
    raw,results=build_evidence_set(d,t,rev,claims)
    assert raw==build_evidence_set(d,t,rev,list(reversed(claims)))[0]
    assert len(results)==3 and all(v["reviewVerified"] is False for v in results.values())
    assert verify_evidence_set(raw,digest(raw),d,t,rev,pins)==results
    with pytest.raises(ValueError,match="DUPLICATE"):build_evidence_set(d,t,rev,[claims[0]]*2)
    with pytest.raises(ValueError,match="MEMBERSHIP"):
        verify_evidence_set(raw,digest(raw),d,t,rev,{digest(p):p})
    bad=json.loads(raw);bad["entries"][digest(p)]["evidence"]["facts"]["objectCoverage"]="PARTIAL"
    forged=canonical(bad)
    with pytest.raises(ValueError):verify_evidence_set(forged,digest(forged),d,t,rev,pins)
    with pytest.raises(ValueError):verify_evidence_set(raw,digest(raw),d,t,dict(rev,annotationRevision=2),pins)


def test_evidence_set_one_revision_validation_and_one_evaluation_per_policy(monkeypatch):
    import backend.studio.cv2d_task_policy as task
    d,t=tax();rev=revision(d,objects=[rect("o","d")])
    p=policy(d,t,"OBJECT_DETECTION");q=policy(d,t,"SEMANTIC_SEGMENTATION")
    claims=[(p,digest(p),{"objectCoverage":"COMPLETE","negativeConfirmed":False}),
            (q,digest(q),{"pixelCoverage":"FOREGROUND_ONLY"})]
    pins={digest(x):x for x in (p,q)}
    calls={"revision":0,"facts":0}
    old_revision,old_facts=task._revision,task._facts
    def counted_revision(*args):
        calls["revision"]+=1
        return old_revision(*args)
    def counted_facts(*args):
        calls["facts"]+=1
        return old_facts(*args)
    monkeypatch.setattr(task,"_revision",counted_revision)
    monkeypatch.setattr(task,"_facts",counted_facts)
    raw,results=task.build_evidence_set(d,t,rev,claims)
    assert calls=={"revision":1,"facts":2}
    calls.update(revision=0,facts=0)
    assert task.verify_evidence_set(raw,digest(raw),d,t,rev,pins)==results
    assert calls=={"revision":1,"facts":2}
    calls.update(revision=0,facts=0)
    with pytest.raises(ValueError,match="DUPLICATE"):
        task.build_evidence_set(d,t,rev,[claims[0]]*2)
    assert calls=={"revision":0,"facts":0}
    bad=json.loads(raw);bad["schemaVersion"]="unknown"
    bad=canonical(bad)
    with pytest.raises(ValueError,match="FIELDS"):
        task.verify_evidence_set(bad,digest(bad),d,t,rev,pins)
    assert calls=={"revision":0,"facts":0}
    bad=json.loads(raw);bad["entries"][digest(q)]["evidenceSha256"]="0"*64
    bad=canonical(bad)
    with pytest.raises(ValueError,match="DIGEST"):
        task.verify_evidence_set(bad,digest(bad),d,t,rev,pins)
    assert calls=={"revision":0,"facts":0}

def test_geometry_intent_exact_revision_binding():
    from backend.studio.cv2d_task_policy import build_geometry_intent,verify_geometry_intent
    d,t=tax()
    p=policy(d,t,"OBJECT_DETECTION")
    q=policy(d,t,"SEMANTIC_SEGMENTATION")
    pins={digest(p):p,digest(q):q}
    rev=revision(d,objects=[rect("o","d"),rect("p","n",10)])
    before=copy.deepcopy(rev)
    claims={"o":{"intent":"AXIS_ALIGNED_BOUND","sourceTool":"BOX"},
            "p":{"intent":"UNKNOWN","sourceTool":"UNKNOWN"}}
    raw=build_geometry_intent(d,t,rev,pins,claims)
    value=verify_geometry_intent(raw,digest(raw),d,t,rev,pins)
    assert value["objects"]["o"]["intent"]=="AXIS_ALIGNED_BOUND"
    assert value["objects"]["p"]["intent"]=="UNKNOWN"
    assert not value["reviewVerified"] and not value["trainingEligible"]
    normalized=rect("o","d")
    normalized["points"]=[[float(x),float(y)] for x,y in normalized["points"]]
    assert value["objects"]["o"]["canonicalObjectSha256"]==digest(canonical(normalized))
    assert raw==build_geometry_intent(d,t,rev,dict(reversed(list(pins.items()))),
                                      dict(reversed(list(claims.items()))))
    assert rev==before
    for change in ({"annotationRevision":2},{"imageSha256":"b"*64},
                   {"objects":[rect("o","d",2),rect("p","n",10)]},
                   {"objects":[rect("o","n"),rect("p","n",10)]},
                   {"userId":"annotator-b"},{"groupId":"other"},
                   {"materialCategoryIds":["b"]}):
        with pytest.raises(ValueError):
            verify_geometry_intent(raw,digest(raw),d,t,dict(rev,**change),pins)
    with pytest.raises(ValueError,match="GEOMETRY_INTENT_CONTEXT_MISMATCH"):
        verify_geometry_intent(raw,digest(raw),d,t,rev,{digest(p):p})


@pytest.mark.parametrize("case",["missing","extra","kind","tool","origin","hidden"])
def test_geometry_intent_explicit_claims_fail_closed(case):
    from backend.studio.cv2d_task_policy import build_geometry_intent
    d,t=tax();p=policy(d,t,"OBJECT_DETECTION")
    rev=revision(d,objects=[rect("o","d")])
    claims={"o":{"intent":"REGION_CONTOUR","sourceTool":"DRAW"}}
    if case=="missing":claims={}
    elif case=="extra":claims["extra"]=dict(claims["o"])
    elif case=="kind":claims["o"]["intent"]="VERIFIED_REGION"
    elif case=="tool":claims["o"]["sourceTool"]="UNSUPPORTED"
    elif case=="origin":claims["o"]["sourceTool"]="UNKNOWN"
    else:claims["o"]["reviewVerified"]=True
    with pytest.raises(ValueError,match="GEOMETRY_INTENT"):
        build_geometry_intent(d,t,rev,{digest(p):p},claims)


@pytest.mark.parametrize("field",["schemaVersion","reviewVerified","trainingEligible",
                                  "revisionContentSha256","policySha256s","objectHash"])
def test_geometry_intent_rejects_structural_tampering_even_with_recomputed_digest(field):
    from backend.studio.cv2d_task_policy import build_geometry_intent,verify_geometry_intent
    d,t=tax();p=policy(d,t,"OBJECT_DETECTION");pins={digest(p):p}
    rev=revision(d,objects=[rect("o","d")])
    raw=build_geometry_intent(d,t,rev,pins,{"o":{"intent":"UNKNOWN","sourceTool":"UNKNOWN"}})
    value=json.loads(raw)
    if field=="objectHash":value["objects"]["o"]["canonicalObjectSha256"]="0"*64
    elif field=="schemaVersion":value[field]="UNSUPPORTED"
    elif field=="policySha256s":value[field]=[]
    elif field=="revisionContentSha256":value[field]="0"*64
    else:value[field]=True
    forged=canonical(value)
    with pytest.raises(ValueError):
        verify_geometry_intent(forged,digest(forged),d,t,rev,pins)
    with pytest.raises(ValueError,match="CV2D_DIGEST_MISMATCH"):
        verify_geometry_intent(forged,digest(raw),d,t,rev,pins)


def test_geometry_intent_does_not_change_existing_cv2d_evidence():
    from backend.studio.cv2d_task_policy import build_geometry_intent,verify_geometry_intent
    d,t=tax();p=policy(d,t,"OBJECT_DETECTION")
    rev=revision(d,objects=[rect("o","d")])
    facts={"objectCoverage":"COMPLETE","negativeConfirmed":False}
    old=build_evidence(d,t,p,digest(p),rev,facts)
    raw=build_geometry_intent(d,t,rev,{digest(p):p},
                              {"o":{"intent":"AXIS_ALIGNED_BOUND","sourceTool":"BOX"}})
    verify_geometry_intent(raw,digest(raw),d,t,rev,{digest(p):p})
    assert build_evidence(d,t,p,digest(p),rev,facts)==old
    assert "geometryIntent" not in rev["objects"][0]

@pytest.mark.parametrize("intent,tool",[
    ("REGION_CONTOUR","DRAW"),("AXIS_ALIGNED_BOUND","BOX"),
    ("ORIENTED_BOUND","OBB"),("APPROXIMATE_REGION","ELLIPSE"),
    ("UNKNOWN","UNKNOWN")])
@pytest.mark.parametrize("profile",["INSTANCE_SEGMENTATION","SEMANTIC_SEGMENTATION"])
def test_intent_profile_requires_region_without_changing_task_evidence(intent,tool,profile):
    from backend.studio.cv2d_task_policy import build_geometry_intent,check_geometry_intent_profiles
    d,t=tax();p=policy(d,t,profile);q=policy(d,t,"OBJECT_DETECTION")
    pins={digest(p):p,digest(q):q}
    rev=revision(d,objects=[rect("o","d")])
    facts={"pixelCoverage":"FOREGROUND_ONLY"} if profile=="SEMANTIC_SEGMENTATION" else {
        "objectCoverage":"COMPLETE","negativeConfirmed":False}
    original=build_evidence(d,t,p,digest(p),rev,facts)
    raw=build_geometry_intent(d,t,rev,pins,{"o":{"intent":intent,"sourceTool":tool}})
    checks=check_geometry_intent_profiles(raw,digest(raw),d,t,rev,pins)
    region=intent=="REGION_CONTOUR"
    assert checks[digest(p)]["status"]==("REVIEW_REQUIRED" if region else "BLOCKED")
    assert checks[digest(p)]["nonRegionObjectIds"]==([] if region else ["o"])
    assert checks[digest(q)]["status"]==("BLOCKED" if intent=="UNKNOWN" else "REVIEW_REQUIRED")
    assert checks[digest(q)]["unknownObjectIds"]==(["o"] if intent=="UNKNOWN" else [])
    assert all(not x["reviewVerified"] and not x["trainingEligible"] for x in checks.values())
    assert build_evidence(d,t,p,digest(p),rev,facts)==original
    with pytest.raises(ValueError):
        check_geometry_intent_profiles(raw,digest(raw),d,t,dict(rev,annotationRevision=2),pins)

@pytest.mark.parametrize("profile",["OBJECT_DETECTION","ORIENTED_BOUNDING_BOX"])
def test_unknown_intent_blocks_extent_diagnostic_not_legacy_facts(profile):
    from backend.studio.cv2d_task_policy import build_geometry_intent,check_geometry_intent_profiles
    d,t=tax();p=policy(d,t,profile);pins={digest(p):p}
    rev=revision(d,objects=[rect("o","d")])
    facts={"objectCoverage":"COMPLETE","negativeConfirmed":False}
    original=build_evidence(d,t,p,digest(p),rev,facts)
    raw=build_geometry_intent(d,t,rev,pins,{"o":{"intent":"UNKNOWN","sourceTool":"UNKNOWN"}})
    check=check_geometry_intent_profiles(raw,digest(raw),d,t,rev,pins)[digest(p)]
    assert check["status"]=="BLOCKED" and check["unknownObjectIds"]==["o"]
    assert check["nonRegionObjectIds"]==[]
    assert not check["reviewVerified"] and not check["trainingEligible"]
    assert build_evidence(d,t,p,digest(p),rev,facts)==original
