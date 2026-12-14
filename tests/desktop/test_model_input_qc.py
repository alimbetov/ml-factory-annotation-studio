import numpy as np
from scripts.qualify_model_input import mask_qc

def test_tiny_instance_disappears_at_model_input():
    mask=np.zeros((32,32),np.uint8);mask[0,0]=1
    r=mask_qc(mask,8,8,1)
    assert {"INSTANCE_LOST","COMPONENT_LOST","BELOW_MINIMUM_MODEL_BBOX_SIDE"}<=set(r["issues"])
    assert r["lostSourceComponents"]==1

def test_large_object_with_missing_tiny_component():
    mask=np.zeros((32,32),np.uint8);mask[8:24,8:24]=1;mask[0,0]=1
    r=mask_qc(mask,8,8,2)
    assert r["outputArea"]>0 and r["lostSourceComponents"]==1
    assert "INSTANCE_LOST" not in r["issues"] and "COMPONENT_LOST" in r["issues"]

def test_identity_preserves_hole_and_components():
    mask=np.zeros((32,32),np.uint8);mask[4:24,4:24]=1;mask[10:16,10:16]=0
    mask[27:29,27:29]=1
    r=mask_qc(mask,32,32,2)
    assert r["sourceHoles"]==r["outputHoles"]==1
    assert r["sourceComponents"]==r["outputComponents"]==2
    assert not r["issues"]


def test_invalid_model_target_rejected_before_archive_open():
    import pytest
    from scripts.qualify_model_input import qualify
    with pytest.raises(ValueError,match="Invalid model target dimensions"):
        qualify("not-a-file",100000,100000,1,{})
