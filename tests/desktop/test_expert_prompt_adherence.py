import numpy as np
from scripts.ai_mask_metrics import prompt_adherence

def test_common_adherence_counts_negative_violation():
    mask=np.zeros((10,10),np.uint8);mask[3:7,3:7]=1
    assert prompt_adherence(mask,[(3.5,3.5,1),(5.5,5.5,0),(1.5,1.5,0)])=={"matched":2,"total":3,"allMatched":False}
