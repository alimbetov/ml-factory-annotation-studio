import numpy as np
import pytest
from scripts.sam3_browser_int8 import decode_masks,git_blob
from scripts.qualify_sam3_browser_int8 import target_metrics

def test_native_mask_contract():
    m=np.zeros((3,1,16,20),bool);m[0,0,1:5,2:8]=1;m[1,0,8:12,9:15]=1
    x,s=decode_masks(m,np.array([.8,.9,.1],np.float32),16,20)
    assert x.shape==(2,16,20) and x[0,9,10] and not x[0,2,3]
    assert decode_masks(m,np.array([.1,.2,.3],np.float32),16,20)[0].shape==(0,16,20)
    with pytest.raises(ValueError):decode_masks(m.astype(float),np.array([.8,.9,.1]),16,20)
    with pytest.raises(ValueError):decode_masks(m,np.array([.8,np.nan,.1]),16,20)
    with pytest.raises(ValueError):decode_masks(m,np.array([.8,.9,.1]),16,21)
    result=target_metrics(m[0,0],x)
    assert result["topScore"]["iou"]==0 and result["bestTargetOracle"]["iou"]==1
    assert result["unionTargetOnly"]["iou"]==.5
    assert target_metrics(m[0,0],x[:0])["topScore"]["iou"]==0

def test_git_blob():
    assert git_blob(b"hello\n")=="ce013625030ba8dba906f756967f9e9ca394464a"


def test_scoring_import_does_not_require_posix_resource():
    import subprocess
    import sys
    # Exercise the import in a fresh interpreter, even on Linux where resource exists.
    code = """
import builtins
original_import = builtins.__import__
def guarded_import(name, *args, **kwargs):
    if name == 'resource':
        raise ModuleNotFoundError('simulated Windows: resource')
    return original_import(name, *args, **kwargs)
builtins.__import__ = guarded_import
from scripts.qualify_sam3_browser_int8 import target_metrics
import numpy as np
mask = np.ones((4, 4), dtype=bool)
assert target_metrics(mask, mask[None])['topScore']['iou'] == 1
"""
    subprocess.run([sys.executable, "-c", code], check=True, capture_output=True, text=True, timeout=60)
