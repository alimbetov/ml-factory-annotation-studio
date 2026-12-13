"""Synthetic structural cases only; never count as a real golden dataset."""
import json
import pytest
from scripts.qualify_ai_reference import GROUPS, load_manifest


def manifest():
    return {"version":"GOLDEN_REAL_PHOTO_1","purpose":"INDEPENDENT_REFERENCE_EVALUATION",
            "images":[{"id":f"G{i:03}","group":GROUPS[i//10],"observationId":f"obs{i}",
                       "target":"fixture","source":"synthetic contract test","rights":"fixture",
                       "referenceAuthor":"author","referenceReviewer":"reviewer",
                       "referenceMethod":"INDEPENDENT_HUMAN","image":f"G{i:03}.png","mask":f"G{i:03}.png",
                       "imageSha256":f"{i:064x}","canonicalSha256":f"{i+100:064x}","maskSha256":f"{i+200:064x}"}
                      for i in range(50)]}


def write(path,value):
    (path/"manifest.json").write_text(json.dumps(value),encoding="utf-8")


def test_manifest_structure_only(tmp_path):
    write(tmp_path,manifest())
    rows,digest=load_manifest(tmp_path)
    assert len(rows)==50 and len(digest)==64
    assert not (tmp_path/"images").exists()


@pytest.mark.parametrize("field,value,diagnostic",[
    ("id","g000","unique case IDs"),
    ("observationId","obs0","Independent observations"),
    ("canonicalSha256",f"{100:064x}","Duplicate canonical"),
    ("image","g000.PNG","Duplicate image path"),
    ("mask","g000.PNG","Duplicate mask path"),
    ("referenceReviewer"," AUTHOR ","Independent review"),
    ("maskSha256","fake","Invalid maskSha256"),
])
def test_manifest_rejects_ambiguity(tmp_path,field,value,diagnostic):
    m=manifest()
    m["images"][1][field]=value
    write(tmp_path,m)
    with pytest.raises(ValueError,match=diagnostic):
        load_manifest(tmp_path)


def test_manifest_duplicate_json_key(tmp_path):
    (tmp_path/"manifest.json").write_text('{"version":"a","version":"b"}',encoding="utf-8")
    with pytest.raises(ValueError,match="Duplicate manifest key"):
        load_manifest(tmp_path)
