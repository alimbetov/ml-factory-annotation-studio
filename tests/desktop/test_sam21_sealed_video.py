import hashlib
import numpy as np
import pytest
from scripts.qualify_sam21_sealed_video import score_frame,summarize,read_bytes

def test_absence_and_identity_confusion():
    a=np.zeros((16,16),np.uint8);a[2:6,2:6]=1
    b=np.zeros_like(a);b[8:12,8:12]=1
    z=np.zeros_like(a)
    swapped=score_frame({"a":a,"b":b},{"a":b,"b":a})
    assert all(x["identityConfusion"] and x["iou"]==0 for x in swapped.values())
    absent=score_frame({"a":z,"b":b},{"a":a,"b":b})
    assert absent["a"]["falsePresence"] and absent["a"]["iou"] is None
    correct=score_frame({"a":z,"b":b},{"a":z,"b":b})
    assert not correct["a"]["falsePresence"] and correct["b"]["iou"]==1

def test_missing_reappearance_never_passes():
    positive={"targetPresent":True,"predictedPresent":True,"iou":1.,"boundaryF1":1.,"falsePresence":False,"identityConfusion":False,"reappearance":False}
    negative=dict(positive,targetPresent=False,predictedPresent=False,iou=None,boundaryF1=None)
    def row(t):return {"elapsedMs":10.,"tracks":{"a":t}}
    sequence={"frames":[row(positive),row(negative),row(positive)]}
    assert not summarize([sequence])["candidateGateMet"]
    sequence["frames"][-1]=row(dict(positive,reappearance=True,iou=0.,boundaryF1=0.,predictedPresent=False))
    assert not summarize([sequence])["candidateGateMet"]

def test_sealed_file_identity(tmp_path):
    path=tmp_path/"frame.png";path.write_bytes(b"actual")
    expected=hashlib.sha256(b"actual").hexdigest()
    assert read_bytes(tmp_path,"frame.png",expected)==b"actual"
    with pytest.raises(ValueError):read_bytes(tmp_path,"../frame.png",expected)
    with pytest.raises(ValueError):read_bytes(tmp_path,"frame.png","0"*64)
