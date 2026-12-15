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
                objects=[] if objects is None else objects)


def rect(key,cat,x=1):
    return dict(id=key,categoryId=cat,points=[[x,1],[x+4,1],[x+4,5],[x,5]])


def policy(d,t,profile,**kw):
    return build_policy(d,t,profile,domain="fixture",**kw)


def evaluate(d,t,p,rev,facts):
    e,result=build_evidence(d,t,p,digest(p),rev,facts)
    assert verify_evidence(e,digest(e),d,t,p,digest(p),rev)==result
    assert result["reviewVerified"] is False and result["trainingEligible"] is False
    return e,result


def dataset(d):
    return canonical(dict(schemaVersion="MOCK_DATASET_SNAPSHOT_1",mode="MOCK",
        trainingEligible=False,projectId=d.project_id,datasetId="ds",version=1,taxonomySha256=d.sha256))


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
    _,result=evaluate(d,t,p,revision(d),{"objectCoverage":"COMPLETE","negativeConfirmed":True})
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
        {"conditionStatus":"ANOMALOUS","pixelTruth":"VERIFIED_MASK"})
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
                   {"userId":"annotator-b"},{"materialCategoryIds":["b"]}):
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
