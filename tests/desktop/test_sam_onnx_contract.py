import io
import numpy as np
import pytest
from PIL import Image
from backend.studio.images import digest
from backend.studio.segmentation import ImageIdentity,Prompts
from backend.studio.sam_onnx_cpu import preprocess,prompt_arrays,resize_logits


def test_prompt_order_and_padding():
    identity=ImageIdentity("a","a"*64,0,200,100)
    points,labels=prompt_arrays(identity,Prompts(((100,25,1),(10,10,0)),(0,0,200,100)))
    assert labels.tolist()==[[2,3,1,0,-1]]
    assert points[0,1].tolist()==[1024,1024]
    assert points[0,2].tolist()==[512,256]
    assert points[0,-1].tolist()==[0,0]


def test_float_preprocessing_and_identity():
    stream=io.BytesIO();Image.new("RGB",(30,20),(255,0,128)).save(stream,format="PNG")
    raw=stream.getvalue();i=ImageIdentity("a",digest(raw),0,30,20)
    x=preprocess(i,raw)
    assert x.shape==(1,3,1024,1024) and x.dtype==np.float32
    assert x[0,0,0,0]==pytest.approx((1-.485)/.229)
    with pytest.raises(ValueError):preprocess(i,raw+b"x")


def test_resize_logits_threshold_and_edges():
    x=np.ones((256,256),np.float32)
    x[:,:128]=-1
    result=resize_logits(x,40,60)
    assert result.shape==(40,60) and result.dtype==np.uint8
    assert not result[:,:30].any() and result[:,30:].all()
    assert not resize_logits(np.zeros_like(x),20,30).any()


def test_preprocess_preserves_float_channel_normalization():
    import io
    import hashlib
    from types import SimpleNamespace
    import numpy as np
    from PIL import Image
    from backend.studio.sam_onnx_cpu import preprocess

    pixels = np.random.default_rng(17).integers(0, 256, (41, 73, 3), dtype=np.uint8)
    stream = io.BytesIO()
    Image.fromarray(pixels).save(stream, format="PNG")
    raw = stream.getvalue()
    identity = SimpleNamespace(width=73, height=41, sha256=hashlib.sha256(raw).hexdigest())
    result = preprocess(identity, raw)
    for channel, (mean, std) in enumerate(zip((.485, .456, .406), (.229, .224, .225))):
        plane = pixels[:, :, channel].astype(np.float32) / np.float32(255)
        resized = Image.fromarray(plane).resize((1024, 1024), Image.Resampling.BILINEAR)
        expected = (np.asarray(resized) - np.float32(mean)) / np.float32(std)
        np.testing.assert_array_equal(result[0, channel], expected)
