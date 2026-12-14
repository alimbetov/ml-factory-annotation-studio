import hashlib
import io
from types import SimpleNamespace
import numpy as np
import pytest
from PIL import Image
from scripts.precision_r4 import bijective_overlap,guard,propose,defect_map,inventory,experiment
from scripts.qualify_coco_photo_reference import summarize_precision

def fixture():
    mask=np.zeros((80,80),np.uint8);mask[16:64,16:64]=1;mask[30:50,30:50]=0
    mask[39:41,64:72]=1
    rgb=np.repeat((mask*200+20)[:,:,None],3,axis=2)
    return rgb,mask,((20.5,20.5,1),(35.5,35.5,0),(70.5,39.5,1),(2.5,2.5,0))

def test_defect_map_and_exact_counts():
    gt=np.array([[1,1],[0,0]],np.uint8);pred=np.array([[1,0],[1,0]],np.uint8)
    assert defect_map(gt,pred).tolist()==[[[180,180,180],[45,120,230]],[[230,65,55],[0,0,0]]]
    info=inventory(gt,pred)
    assert info["falsePositivePixels"]==info["falseNegativePixels"]==1
    assert info["iou"]==pytest.approx(1/3)

def test_bijective_overlap_rejects_merge_or_disappearing():
    old=np.array([[1,1,0,2,2],[1,1,0,2,2]])
    assert bijective_overlap(old,np.where(old==1,2,np.where(old==2,1,0)))
    assert not bijective_overlap(old,np.where(old>0,1,0))
    assert not bijective_overlap(old,np.zeros_like(old))

def test_guard_preserves_thin_branch_and_original_prompts():
    _,a,points=fixture();b=a.copy();b[39:41,64:72]=0
    assert guard(a,b,points)=="HARD_LOCK_VIOLATION"
    b=a.copy();b[35,35]=1
    assert guard(a,b,points)=="HARD_LOCK_VIOLATION"
    b=a.copy();b[20,20]=0
    assert guard(a,b,points)=="HARD_LOCK_VIOLATION"

def test_guard_rejects_filled_hole_and_roi_escape():
    _,a,points=fixture();b=a.copy();b[30:50,30:50]=1
    assert guard(a,b,points) is not None
    b=a.copy();b[20,73]=1
    assert guard(a,b,points,(8,8,73,72)) is not None

def test_proposal_deterministic_original_unchanged_and_guarded():
    rgb,a,points=fixture();before=a.copy();rgb_before=rgb.copy()
    b,r=propose(rgb,a,points);c,s=propose(rgb,a,points)
    assert np.array_equal(b,c) and r==s
    assert np.array_equal(a,before) and np.array_equal(rgb,rgb_before)
    assert guard(a,b,points) is None and r["status"] in ("PROPOSED","RETAINED")

def test_experiment_emits_derived_maps_and_bound_metrics(tmp_path):
    rgb,a,points=fixture();stream=io.BytesIO();Image.fromarray(rgb).save(stream,format="PNG");raw=stream.getvalue()
    identity=SimpleNamespace(sha256=hashlib.sha256(raw).hexdigest(),width=80,height=80)
    result=experiment(identity,raw,a,a,points,{},tmp_path)
    assert result["baseline"]["iou"]==1 and result["candidatePromptConsistent"]
    assert result["status"] in ("RETAINED","PROPOSED")
    assert sorted(p.name for p in tmp_path.iterdir())==["baseline.png","candidate.png"]
    assert hashlib.sha256((tmp_path/"baseline.png").read_bytes()).hexdigest()==result["baselineMapSha256"]
    with pytest.raises(ValueError,match="hash"):experiment(identity,raw+b"x",a,a,points,{},tmp_path)

def test_missing_precision_evidence_is_not_a_pass():
    from scripts.prepare_coco_photo_reference import CATEGORIES
    rows=[dict(mode="POINT4",category=c,status="CONSISTENT",iou=.9,dice=.95,boundaryF1=.9,elapsedMs=1) for c in CATEGORIES for _ in range(3)]
    result=summarize_precision([{"model":"test","cases":rows}])
    assert result["executionComplete"] is False and result["qualityCandidates"]==[]


def test_actual_coco_rle_fortran_layout_matches_contiguous():
    from pycocotools import mask as cm
    rgb,a,points=fixture()
    decoded=cm.decode(cm.encode(np.asfortranarray(a)))
    assert decoded.flags.f_contiguous and not decoded.flags.c_contiguous
    original=decoded.copy()
    expected,expected_result=propose(rgb,a,points)
    actual,result=propose(rgb,decoded,points)
    assert np.array_equal(actual,expected) and result==expected_result
    assert np.array_equal(decoded,original)
    assert guard(decoded,actual,points) is None

def test_noncontiguous_mask_layout_matches_contiguous():
    rgb,a,points=fixture()
    backing=np.zeros((a.shape[0],a.shape[1]*2),np.uint8)
    view=backing[:,::2];view[:]=a
    assert not view.flags.c_contiguous
    expected,expected_result=propose(rgb,a,points)
    actual,result=propose(rgb,view,points)
    assert np.array_equal(actual,expected) and result==expected_result
    assert np.array_equal(view,a)
