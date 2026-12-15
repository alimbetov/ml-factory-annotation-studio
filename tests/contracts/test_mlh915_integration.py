"""mlH915 adapter and training mapping on exact new MOCK fixture."""
import json
import pytest
from backend.studio.mock_catalog import MockSession
from backend.studio.numeric_mock import numeric_fixture
from backend.studio.category_code_adapter import CategoryCodeAdapter
from backend.studio.project_taxonomy import descriptor_from_bytes
from backend.studio.semantic_binding import instance_rows
from backend.studio.training_class_mapping import ADAPTERS,build_mapping,verify_mapping,encode_label,decode_label,canonical,digest

@pytest.mark.parametrize("model",ADAPTERS)
def test_mapping(model):
    d,raw=numeric_fixture(MockSession("annotator-a","plants"),mlh915=True)
    snap=json.loads(raw)
    a=CategoryCodeAdapter(d,raw)
    assert a.profile_code=="H9_333_V1"
    assert a.reference("PL-DAMAGE","INSTANCE")=={"category_code":"002002000","category_title":"Повреждение"}
    rows=instance_rows(snap)
    coco={"categories":[{"id":c["coco_id"],"name":c["name"],"supercategory":c["supercategory"]} for c in rows],
          "annotations":[{"category_id":2002000}]}
    ds=canonical({"projectId":"plants","datasetId":"ds","version":1,"taxonomySha256":d.sha256})
    encoded=build_mapping(d,raw,ds,digest(ds),coco,model)
    m=verify_mapping(encoded,digest(encoded),d,raw,ds,digest(ds),coco,model)
    assert m["schema_version"]=="2.0.0" and m["code_profile"]=="H9_333_V1"
    assert [c["class_rank"] for c in m["classes"]]==[0,1]
    assert encode_label(m,2002000)==1+ADAPTERS[model]
    assert decode_label(m,1+ADAPTERS[model])["category_code"]=="002002000"
    coco["categories"].reverse()
    assert build_mapping(d,raw,ds,digest(ds),coco,model)==encoded
    snap["categories"][-1]["cocoId"]=2
    newraw=canonical(snap)
    # Admission now rejects at the earliest parser boundary. Still exercise
    # the adapter with an independently constructed exact-byte descriptor.
    with pytest.raises(ValueError,match="mlH915 COCO ID mismatch"):
        descriptor_from_bytes(newraw)
    from dataclasses import replace
    newd=replace(d,sha256=digest(newraw),size=len(newraw))
    with pytest.raises(ValueError,match="mlH915 COCO ID mismatch"):
        CategoryCodeAdapter(newd,newraw)


def test_scope_and_mapping_version_stability():
    d,raw=numeric_fixture(MockSession("annotator-a","plants"),mlh915=True)
    snapshot=json.loads(raw)
    def compile_for(desc,payload,*,mode="ALL",code=None,objects=(2002000,)):
        rows=instance_rows(json.loads(payload))
        coco={"categories":[{"id":c["coco_id"],"name":c["name"],"supercategory":c["supercategory"]} for c in rows],
              "annotations":[{"category_id":i} for i in objects]}
        ds=canonical({"projectId":"plants","datasetId":"ds","version":1,"taxonomySha256":desc.sha256})
        return build_mapping(desc,payload,ds,digest(ds),coco,"YOLO_SEGMENTATION",selection_mode=mode,category_code=code)
    old=compile_for(d,raw);old_hash=digest(old)
    exact=json.loads(compile_for(d,raw,mode="EXACT",code="002002000"))
    subtree=json.loads(compile_for(d,raw,mode="SUBTREE",code="002000000"))
    assert encode_label(exact,2002000)==0 and encode_label(subtree,2002000)==1
    with pytest.raises(ValueError,match="outside"):
        compile_for(d,raw,mode="EXACT",code="002002000",objects=(2001000,2002000))
    healthy=next(c for c in snapshot["categories"] if c["code"]=="002001000")
    added=dict(healthy,categoryId="PL-NEW-TEST",code="002001001",name="New test class",parentId=healthy["categoryId"],cocoId=2001001)
    snapshot["categories"].append(added)
    snapshot["taxonomyVersion"]="2.0.0"
    newraw=canonical(snapshot);newd,_=descriptor_from_bytes(newraw)
    new=json.loads(compile_for(newd,newraw))
    assert encode_label(new,2002000)==2
    assert decode_label(json.loads(old),1)["category_code"]=="002002000"
    assert decode_label(new,1)["category_code"]=="002001001"
    assert digest(old)==old_hash and compile_for(d,raw)==old
