import hashlib
import pytest
from backend.studio import model_manager as mm
from backend.studio.segmentation_registry import EngineSpec,Capability

def test_verified_lifecycle(tmp_path,monkeypatch):
    payload=b"trusted fixture only"
    spec=EngineSpec("fixture","none",Capability(True,True,False,6),"https://example.invalid","Apache-2.0",
                    hashlib.sha256(payload).hexdigest(),"fixture.bin","Apache-2.0")
    monkeypatch.setattr(mm,"engine_spec",lambda _:spec)
    src=tmp_path/"source";src.write_bytes(payload)
    root=tmp_path/"models"
    target=mm.install_weights("fixture",root,source=src)
    assert target.read_bytes()==payload
    assert mm.install_weights("fixture",root,source=src)==target
    mm.remove_weights("fixture",root)
    assert not target.exists()
    src.write_bytes(b"wrong")
    with pytest.raises(ValueError):mm.install_weights("fixture",root,source=src)
    assert not target.exists() and not list(root.glob(".weights-*"))

def test_cancel_and_invalid_removal(tmp_path,monkeypatch):
    payload=b"verified fixture"
    spec=EngineSpec("fixture","none",Capability(True,True,False,6),"https://example.invalid","Apache-2.0",
                    hashlib.sha256(payload).hexdigest(),"fixture.bin","Apache-2.0")
    monkeypatch.setattr(mm,"engine_spec",lambda _:spec)
    src=tmp_path/"source";src.write_bytes(payload);root=tmp_path/"models"
    def cancel():raise RuntimeError("cancel")
    with pytest.raises(RuntimeError):mm.install_weights("fixture",root,source=src,publish=cancel)
    assert not list(root.iterdir())
    target=root/"fixture.bin";target.write_bytes(b"untrusted")
    with pytest.raises(ValueError):mm.remove_weights("fixture",root)
    assert target.read_bytes()==b"untrusted"
