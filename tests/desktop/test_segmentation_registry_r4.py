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


def test_retired_int8_product_policy(tmp_path,monkeypatch):
    import sys
    from backend.studio import model_manager as mm
    from backend.studio.segmentation_registry import desktop_engine_ids,require_desktop_engine,int8_reference_enabled
    from desktop.sam_process import SamProcess
    monkeypatch.delenv("MLF_EFFICIENTSAM_INT8_REFERENCE",raising=False)
    model="efficientsam-int8"
    assert all(model not in desktop_engine_ids(onnx_only=profile) for profile in (True,False))
    assert ENGINES[model].weight_sha256 == "5ecc8d59a2802c32246e68553e1cf8ce74cf74ba707b84f206eb9181ff774b4e"
    assert not int8_reference_enabled()
    with pytest.raises(ValueError,match="retired"):
        mm.install_weights(model,tmp_path)
    with pytest.raises(ValueError,match="retired"):
        mm.download_url(model)
    with pytest.raises(ValueError,match="retired"):
        SamProcess().predict(model,None,None,None,None,None,None,None)
    assert not list(tmp_path.iterdir())
    monkeypatch.setenv("MLF_EFFICIENTSAM_INT8_REFERENCE","1")
    assert int8_reference_enabled()
    require_desktop_engine(model)
    monkeypatch.setattr(sys,"frozen",True,raising=False)
    assert not int8_reference_enabled()
    with pytest.raises(ValueError,match="retired"):
        require_desktop_engine(model)
    with pytest.raises(ValueError,match="retired"):
        mm.install_weights(model,tmp_path)


def test_retired_int8_historical_proposal_geometry():
    from backend.studio.segmentation import Proposal
    identity=ImageIdentity("history","a"*64,1,20,20)
    mask=np.zeros((20,20),dtype=np.uint8)
    mask[3:10,4:12]=1
    proposal=Proposal.from_mask(identity,"class-1",mask,"efficientsam-int8",
                                ENGINES["efficientsam-int8"].weight_sha256,.5)
    assert proposal.model=="efficientsam-int8"
    np.testing.assert_array_equal(coco.decode(proposal.object()["maskRle"]),mask)
