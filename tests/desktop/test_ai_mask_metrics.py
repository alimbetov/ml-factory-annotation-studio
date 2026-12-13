import numpy as np
import pytest
from scripts.ai_mask_metrics import evaluate,first_at_threshold


def test_exact_and_disjoint():
    gt=np.zeros((20,20),dtype=np.uint8);gt[2:6,2:6]=1
    assert evaluate(gt,gt)=={"iou":1.0,"dice":1.0,"boundaryF1":1.0,"boundaryTolerancePx":2,"falsePositivePixels":0,"falseNegativePixels":0}
    pred=np.zeros_like(gt);pred[14:18,14:18]=1
    result=evaluate(gt,pred)
    assert result["iou"]==result["dice"]==result["boundaryF1"]==0
    assert result["falsePositivePixels"]==result["falseNegativePixels"]==16


def test_partial_and_empty():
    gt=np.zeros((10,10),dtype=np.uint8);gt[2:6,2:6]=1
    pred=np.zeros_like(gt);pred[2:6,4:8]=1
    r=evaluate(gt,pred)
    assert r["iou"]==pytest.approx(1/3)
    assert r["dice"]==.5
    assert r["falsePositivePixels"]==r["falseNegativePixels"]==8
    assert evaluate(gt,np.zeros_like(gt))["boundaryF1"]==0
    with pytest.raises(ValueError):evaluate(np.zeros_like(gt),pred)
    with pytest.raises(ValueError):evaluate(gt,pred[:2])
    with pytest.raises(ValueError):evaluate(gt,pred*255)


def test_click_threshold_first_crossing():
    assert first_at_threshold([.6,.85,.8,.9],.85)==2
    assert first_at_threshold([.6,.85],.9) is None
