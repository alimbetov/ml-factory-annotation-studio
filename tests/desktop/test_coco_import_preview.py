import copy
import json
import numpy as np
import pytest
from pycocotools import mask as cm
from pycocotools.coco import COCO
from backend.studio.coco_import_preview import preview
from backend.studio.mock_submission import coco_for

W,H=30,20
SHA="a"*64


def fixture():
    mask=np.zeros((H,W),np.uint8)
    mask[2:14,2:14]=1
    mask[5:8,5:8]=0
    mask[15:18,20:25]=1
    encoded=cm.encode(np.asfortranarray(mask))
    objects=[{"id":"poly","categoryId":"leaf","points":[[1,1],[6,1],[6,4],[1,4]]},
             {"id":"mask","categoryId":"leaf","geometryType":"MASK",
              "maskRle":{"size":[H,W],"counts":encoded["counts"].decode("ascii")}}]
    return coco_for({"width":W,"height":H},[{"id":"leaf","coco_id":7,"name":"Лист","supercategory":"Plant"}],objects)


def run(doc,**kwargs):
    return preview(json.dumps(doc,ensure_ascii=False).encode(),image_id=1,
                   canonical_size=(W,H),canonical_sha256=SHA,
                   category_map=kwargs.pop("category_map",{7:"leaf"}),
                   allowed_categories={"leaf"},**kwargs)


def consumer(doc):
    api=COCO()
    api.dataset=doc
    api.createIndex()
    return {a["id"]:api.annToMask(a) for a in api.loadAnns(api.getAnnIds(imgIds=[1]))}


def test_export_import_preview_independent_coco_pixel_roundtrip():
    original=fixture()
    result=run(original)
    assert len(result["objects"])==2 and not result["warnings"]
    assert result["canCommit"] is False and result["canonicalSha256"]==SHA
    exported=coco_for({"width":W,"height":H},
        [{"id":"leaf","coco_id":7,"name":"Лист","supercategory":"Plant"}],result["objects"])
    before,after=consumer(original),consumer(exported)
    assert before.keys()==after.keys()
    assert all(np.array_equal(before[k],after[k]) for k in before)
    assert exported["categories"][0]["name"]=="Лист"


def test_multipart_polygon_union_roundtrip():
    doc=fixture()
    doc["annotations"]=doc["annotations"][:1]
    ann=doc["annotations"][0]
    ann["segmentation"]=[[1,1,6,1,6,4,1,4],[10,10,15,10,15,15,10,15]]
    ann["bbox"]=[1,1,14,14]
    ann["area"]=40
    result=run(doc)
    assert result["objects"][0]["geometryType"]=="MASK"
    exported=coco_for({"width":W,"height":H},
        [{"id":"leaf","coco_id":7,"name":"Лист","supercategory":"Plant"}],result["objects"])
    assert np.array_equal(consumer(doc)[1],consumer(exported)[1])


def test_empty_and_detection_not_silently_converted():
    doc=fixture()
    doc["annotations"]=[]
    result=run(doc)
    assert result["objects"]==[] and result["disposition"]=="UNLABELED"
    doc=fixture()
    doc["annotations"]=doc["annotations"][:1]
    doc["annotations"][0]["segmentation"]=[]
    result=run(doc)
    assert not result["objects"] and len(result["detectionOnly"])==1
    assert result["canCommit"] is False


@pytest.mark.parametrize("mutation",["duplicate","dangling","path","crowd","bad_rle","unknown_semantics","bad_size","unmapped"])
def test_reject_untrusted_contract(mutation):
    doc=fixture()
    mapping={7:"leaf"}
    if mutation=="duplicate": doc["annotations"].append(copy.deepcopy(doc["annotations"][0]))
    if mutation=="dangling": doc["annotations"][0]["image_id"]=99
    if mutation=="path": doc["images"][0]["file_name"]="../escape.png"
    if mutation=="crowd": doc["annotations"][0]["iscrowd"]=1
    if mutation=="bad_rle": doc["annotations"][1]["segmentation"]["counts"]="0"
    if mutation=="unknown_semantics": doc["annotations"][0]["attributes"]={"x":1}
    if mutation=="bad_size": doc["images"][0]["width"]=31
    if mutation=="unmapped": mapping={}
    with pytest.raises(ValueError):
        run(doc,category_map=mapping)


def test_duplicate_json_keys_rejected():
    with pytest.raises(ValueError):
        preview(b'{"images":[],"images":[]}',image_id=1,canonical_size=(W,H),
                canonical_sha256=SHA,category_map={},allowed_categories={"leaf"})
