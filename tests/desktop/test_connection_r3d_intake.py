import json
import hashlib
import pytest
from desktop.live_intake import freeze_server_source
from test_exchange_download import API,context,Storage

def test_server_image_intake_recovery_and_tamper(tmp_path):
    api=API();ctx=context(api);storage=Storage(api.raw)
    one=freeze_server_source(tmp_path,api,storage,ctx,"source1",1)
    two=freeze_server_source(tmp_path,api,storage,ctx,"source1",1)
    assert one==two and api.grants==1 and one.raw_path.read_bytes()==api.raw
    record=json.loads((one.directory/"record.json").read_text(encoding="utf-8"))
    assert record["scope"]==ctx.scope_fields()
    assert record["source"]["groupId"]=="group1"
    assert record["state"]=="LOCAL_INTAKE_ONLY" and record["serverImageId"] is None
    assert record["serverAnnotationId"] is None
    assert hashlib.sha256(one.canonical_path.read_bytes()).hexdigest()==one.canonical_sha256
    assert not list(tmp_path.rglob("studio.sqlite3"))
    one.canonical_path.write_bytes(b"corrupt")
    with pytest.raises(ValueError,match="Canonical intake corrupted"):
        freeze_server_source(tmp_path,api,storage,ctx,"source1",1)

def test_scope_change_and_video_identity_unallocated(tmp_path):
    api=API();ctx=context(api);storage=Storage(api.raw)
    # Fake video probe only; existing actual FFmpeg probe remains independently tested.
    api.source["mediaType"]="video/mp4"
    result=freeze_server_source(tmp_path,api,storage,ctx,"source1",1,video_probe=lambda *_:None)
    record=json.loads((result.directory/"record.json").read_text(encoding="utf-8"))
    assert record["sourceOrigin"]=="SERVER_VIDEO" and record["canonical"] is None
    assert result.canonical_path is None and result.canonical_sha256 is None
    api.ctx["contextVersion"]="changed"
    with pytest.raises(PermissionError):
        freeze_server_source(tmp_path,api,storage,ctx,"source1",1,video_probe=lambda *_:None)
