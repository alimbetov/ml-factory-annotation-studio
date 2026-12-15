import numpy as np
import pytest
from backend.studio.polygon_refinement import snap_to_mask,polygon_prompts
from backend.studio.segmentation import ImageIdentity

def test_bounded_contour():
    obj={"id":"p","categoryId":"c","points":[[22,22],[78,22],[78,78],[22,78]]}
    mask=np.zeros((100,100),np.uint8);mask[20:80,20:80]=1
    p=polygon_prompts(obj,ImageIdentity("a","s",0,100,100))
    assert p.box==(0,0,100,100) and len(p.points)==1
    result=snap_to_mask(obj,mask,100,100)
    assert result["moved"]==4 and result["maxShift"]<=32
    assert result["afterIoU"]>result["beforeIoU"]
    assert len(result["points"])==4 and obj["points"][0]==[22,22]
    with pytest.raises(ValueError,match="overlap"):
        snap_to_mask(obj,np.eye(100,dtype=np.uint8),100,100)
    with pytest.raises(ValueError,match="RLE"):
        snap_to_mask(dict(obj,maskRle={}),mask,100,100)
