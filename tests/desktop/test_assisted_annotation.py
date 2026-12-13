"""Synthetic geometry and accounting tests, not actual model evidence."""
import io
import numpy as np
import pytest
from PIL import Image
from backend.studio.segmentation import ImageIdentity
from scripts.qualify_assisted_annotation import adherence,oracle_geometry,local_input,restore,summary
from scripts.qualify_ai_reference import sha


def fixture():
    stream=io.BytesIO()
    Image.new("RGB",(100,80),"green").save(stream,format="PNG")
    png=stream.getvalue()
    identity=ImageIdentity("test",sha(png),0,100,80)
    gt=np.zeros((80,100),dtype=np.uint8);gt[0:12,0:20]=1
    return identity,png,gt


def test_common_point_metric_and_mismatch():
    _,_,gt=fixture()
    points=((2.5,3.5,1),(80.5,70.5,0),(3.5,4.5,0))
    result=adherence(gt,points)
    assert result["pointMatches"]==[True,True,False] and not result["allPointsMatch"]
    with pytest.raises(ValueError,match="canonical point"):
        adherence(gt,((100,2,1),))


def test_roi_edge_roundtrip_and_excluded_negative():
    identity,png,gt=fixture()
    box,roi=oracle_geometry(gt)
    assert box[:2]==roi[:2]==(0,0)
    points=((2.5,3.5,1),(80.5,70.5,0),(5.5,8.5,1),(21.5,8.5,0))
    local,raw,prompt,excluded=local_input(identity,png,points,box,roi)
    assert local.sha256==sha(raw) and len(excluded)==1 and excluded[0]==points[1]
    x0,y0,x1,y1=roi
    assert np.array_equal(restore(gt[y0:y1,x0:x1],identity,roi),gt)
    assert adherence(restore(gt[y0:y1,x0:x1],identity,roi),points)["allPointsMatch"]


def test_roi_offset_not_transposed():
    identity,png,gt=fixture()
    gt[:]=0;gt[35:41,65:75]=1
    box,roi=oracle_geometry(gt)
    points=((66.5,36.5,1),(0.5,0.5,0))
    local,raw,prompt,excluded=local_input(identity,png,points,box,roi)
    x0,y0,x1,y1=roi
    assert x0>0 and y0>0
    assert prompt.points==((66.5-x0,36.5-y0,1),)
    assert np.array_equal(restore(gt[y0:y1,x0:x1],identity,roi),gt)
    with pytest.raises(ValueError,match="Positive point outside ROI"):
        local_input(identity,png,((0.5,0.5,1),),box,roi)
    with pytest.raises(ValueError,match="ROI mask shape"):
        restore(np.zeros((1,1)),identity,roi)


def test_failure_accounting_does_not_disappear():
    rows=[{"status":status,"iou":iou,"boundaryF1":iou,"elapsedMs":ms}
          for status,iou,ms in (("CONSISTENT",.9,10),("INCONSISTENT",.7,20),("NO_CANDIDATE",0,30),("ERROR",0,40))]
    s=summary(rows)
    assert s["attempted"]==4 and s["NO_CANDIDATE"]==s["ERROR"]==1
    assert s["medianIoUFailureAsZero"]==.35 and s["consistentIoU085"]==1
