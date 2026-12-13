import numpy as np
import pytest
import io
from PIL import Image
from pycocotools import mask as coco
from backend.studio.images import digest
from backend.studio.segmentation import ImageIdentity, Prompts
from backend.studio.segmentation_registry import ENGINES, create_engine, verify_weights

def test_registry_candidates_fail_closed(tmp_path):
    assert ENGINES["sam21-tiny"].capability.refinement
    for key in ("efficientsam-fp32","efficientsam-int8","mobilesam","unknown"):
        with pytest.raises(ValueError):
            create_engine(key)
    f=tmp_path/"wrong.onnx"
    f.write_bytes(b"invalid")
    with pytest.raises(ValueError,match="SHA-256"):
        verify_weights(ENGINES["efficientsam-fp32"],f)
    with pytest.raises(ValueError):
        create_engine("grabcut",f)

def test_grabcut_real_cpu_and_rle():
    pytest.importorskip("cv2")
    rgb=np.zeros((80,120,3),np.uint8)
    rgb[:]=[20,35,80]
    rgb[20:60,35:85]=[230,180,30]
    stream=io.BytesIO()
    Image.fromarray(rgb).save(stream,format="PNG")
    png=stream.getvalue()
    identity=ImageIdentity("a",digest(png),0,120,80)
    engine=create_engine("grabcut")
    engine.set_image(identity,png)
    result=engine.predict(identity,"class-1",Prompts(((50,30,1),(10,10,0)),(25,10,95,70)))
    rle=result.object()["maskRle"]
    mask=coco.decode(rle)
    assert mask.shape==(80,120) and mask[30,50] and not mask[10,10]
    expected=np.zeros_like(mask)
    expected[20:60,35:85]=1
    assert np.logical_and(mask,expected).sum()/np.logical_or(mask,expected).sum()>.95
    stale=ImageIdentity("a",identity.sha256,1,120,80)
    with pytest.raises(ValueError,match="Stale"):
        engine.predict(stale,"class-1",Prompts(box=(25,10,95,70)))
    with pytest.raises(ValueError):
        engine.predict(identity,"class-1",Prompts(box=(0,0,120,80)))

def test_morphology_nonmutating():
    pytest.importorskip("cv2")
    from backend.studio.opencv_cpu import refine_mask
    original=np.zeros((30,30),np.uint8)
    original[5:25,5:25]=1
    original[2,2]=1
    before=original.copy()
    refined=refine_mask(original,30,30,"open")
    assert np.array_equal(original,before)
    assert not refined[2,2] and refined[15,15]
    with pytest.raises(ValueError):
        refine_mask(original,30,30,"unknown")
