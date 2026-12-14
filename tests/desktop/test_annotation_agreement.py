import numpy as np
import pytest
from scripts.audit_annotation_agreement import score_pair,check_pairs

def test_missing_target_not_excluded_from_agreement():
    a=np.zeros((10,10),np.uint8);a[2:5,2:5]=1
    r=score_pair(a,np.zeros_like(a))
    assert r["iou"]==r["dice"]==r["boundaryF1"]==0
    assert r["secondTargetMissing"]
    assert score_pair(a,a)["iou"]==1

def test_pair_identity_and_independence_required():
    rows=[{"id":"P1","canonicalSha256":"a"*64,"target":"leaf","referenceAuthor":"A"}]
    pair={"id":"P1","canonicalSha256":"a"*64,"target":"leaf","mask":"p.png","maskSha256":"b"*64,
          "author":"B","independentBlindDeclaration":True}
    m={"schemaVersion":"PAIRED_HUMAN_MASKS_1","goldenManifestSha256":"c"*64,"items":[pair]}
    assert check_pairs(rows,m,"c"*64)["P1"]==pair
    with pytest.raises(ValueError,match="Distinct"):
        check_pairs(rows,{**m,"items":[{**pair,"author":" a "}]}, "c"*64)
    with pytest.raises(ValueError,match="target/image"):
        check_pairs(rows,{**m,"items":[{**pair,"target":"lesion"}]}, "c"*64)
    with pytest.raises(ValueError,match="Incomplete"):
        check_pairs(rows,{**m,"items":[]}, "c"*64)
