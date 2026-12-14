import copy
import pytest
from scripts.prepare_coco_photo_reference import select,CATEGORIES,BANDS
from scripts.qualify_coco_photo_reference import gate,metrics

def inventory():
    images=[];anns=[];cats=[{"id":i+1,"name":c} for i,c in enumerate(CATEGORIES)]
    for c in cats:
        for lo,hi in BANDS.values():
            n=len(images)+1
            images.append({"id":n,"width":100,"height":100,"license":4})
            anns.append({"id":n,"image_id":n,"category_id":c["id"],"iscrowd":0,"segmentation":[[1,1,2,1,2,2]],"area":10000*(lo+hi)/2})
    return {"images":images,"annotations":anns,"categories":cats,"licenses":[{"id":4}]}

def test_deterministic_complete_selection():
    d=inventory();first=select(d);d["annotations"].reverse()
    assert first==select(d) and len(first)==18 and len({r[2]["image_id"] for r in first})==18
    d["images"][0]["license"]=1
    with pytest.raises(ValueError,match="No distinct eligible"):select(d)

def test_refusals_never_improve_quality():
    row={"status":"CONSISTENT","iou":.9,"dice":.95,"boundaryF1":.85,"elapsedMs":10}
    rows=[dict(row) for _ in range(18)]
    assert gate(metrics(rows),{"x":metrics(rows)})
    rows[0]["status"]="NO_CANDIDATE";rows[1]["status"]="NO_CANDIDATE"
    assert not gate(metrics(rows),{"x":metrics(rows)})
    rows[1]["status"]="INCONSISTENT"
    assert not gate(metrics(rows),{"x":metrics(rows)})

def test_coco_fetch_uses_valid_tls_host_and_preserves_filename(monkeypatch):
    from scripts.prepare_coco_photo_reference import fetch_image
    import io
    class Response(io.BytesIO):
        def geturl(self):return "https://s3.amazonaws.com/images.cocodataset.org/val2017/000000000001.jpg"
    def open_url(request,timeout):
        assert request.full_url=="https://s3.amazonaws.com/images.cocodataset.org/val2017/000000000001.jpg"
        assert timeout==45
        return Response(b"fixture")
    monkeypatch.setattr("urllib.request.urlopen",open_url)
    assert fetch_image("000000000001.jpg")==b"fixture"
    with pytest.raises(ValueError):fetch_image("../bad.jpg")
