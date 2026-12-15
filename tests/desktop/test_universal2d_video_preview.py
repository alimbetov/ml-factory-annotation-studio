import dataclasses
import pytest
from backend.studio.segmentation import ImageIdentity
from backend.studio.cv2d_video_preview import BoundFrame,compatible

def frame(i):
    return BoundFrame(ImageIdentity(str(i),"a"*64,0,96,64),"source",1,"b"*64,"video",
                      i,i*100,("plants","taxonomy",1,"c"*64))

def test_sequence_identity_and_order():
    a,b=frame(0),frame(1)
    compatible([a,b])
    for change in ({"source_id":"other"},{"source_version":2},{"source_sha":"d"*64},
                   {"video_id":"other"},{"taxonomy_key":("other","taxonomy",1,"c"*64)},
                   {"decoded_index":0},{"pts":0},{"identity":ImageIdentity("1","a"*64,0,97,64)}):
        with pytest.raises(ValueError):compatible([a,dataclasses.replace(b,**change)])
    with pytest.raises(ValueError):compatible([a,a])
    with pytest.raises(ValueError):compatible([b,a])
