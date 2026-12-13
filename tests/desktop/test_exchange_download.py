"""Draft context and download orchestration, fixture API/storage (not LIVE evidence)."""
import hashlib
import io
from types import SimpleNamespace
from PIL import Image
import pytest
from backend.studio.mock_catalog import MockSession
from backend.studio.project_taxonomy import fixture_snapshot
from desktop.exchange_context import load_context
from desktop.exchange_download import download_source

def resp(value):
    return SimpleNamespace(data=value)

class API:
    def __init__(self):
        self.identity = {"serverInstanceId":"instance","tenantId":"tenant","userId":"annotator-a"}
        self.scope = dict(self.identity,projectId="plants",contextVersion="ctx1")
        descriptor,raw = fixture_snapshot(MockSession("annotator-a","plants"))
        self.ctx = dict(self.scope,capabilities=["SOURCE_DOWNLOAD"],rawPolicy="REQUIRED",
                        storageOrigins=["https://store.example.org"],taxonomy={
                            "taxonomyId":descriptor.taxonomy_id,"version":descriptor.version,
                            "sha256":descriptor.sha256,"sizeBytes":len(raw),"utf8":raw.decode()})
        out=io.BytesIO(); Image.new("RGB",(16,16),(10,20,30)).save(out,format="PNG")
        self.raw=out.getvalue()
        self.source={"sourceId":"source1","version":1,"mediaType":"image/png",
                     "sizeBytes":len(self.raw),"sha256":hashlib.sha256(self.raw).hexdigest(),"groupId":"group1"}
        self.grants=0
    def session(self): return resp(self.identity)
    def projects(self): return resp({"items":[{"projectId":"plants"}]})
    def context(self,project): return resp(self.ctx)
    def asset(self,source,query): return resp(dict(self.scope,**self.source,canDownload=True))
    def download_url(self,source,body,key):
        self.grants+=1
        return resp(dict(self.source,url="https://store.example.org/object?signature=fixture"))
class Storage:
    origins=frozenset(["https://store.example.org"])
    def __init__(self,raw): self.raw=raw
    def download(self,url,path,size,sha,**kwargs):
        path.write_bytes(self.raw)
        return {"sizeBytes":size,"sha256":sha}
def context(api):
    return load_context(api,"https://ml.example.org","plants",approved_storage_origins=Storage.origins)
def test_download_cache_and_scope(tmp_path):
    api=API(); ctx=context(api); store=Storage(api.raw)
    path,source=download_source(api,store,ctx,tmp_path,"source1",1)
    assert path.read_bytes()==api.raw and path.parent.name==ctx.scope_key
    assert download_source(api,store,ctx,tmp_path,"source1",1)[0]==path and api.grants==1
    assert "signature" not in path.with_suffix(".json").read_text()
    path.write_bytes(b"corrupt")
    with pytest.raises(ValueError,match="corrupted"):
        download_source(api,store,ctx,tmp_path,"source1",1)
def test_context_rejection_and_corrupt_bytes(tmp_path):
    api=API()
    with pytest.raises(ValueError,match="unapproved"):
        load_context(api,"https://ml.example.org","plants",approved_storage_origins=["https://other.example.org"])
    ctx=context(api)
    with pytest.raises(ValueError,match="verification"):
        download_source(api,Storage(b"wrong"),ctx,tmp_path,"source1",1)
    assert not list(tmp_path.rglob("*.png"))
    api.ctx["contextVersion"]="ctx2"
    with pytest.raises(PermissionError,match="context changed"):
        download_source(api,Storage(api.raw),ctx,tmp_path,"source1",1)
def test_video_probe_failure_blocks_publication(tmp_path):
    api=API(); ctx=context(api); api.source["mediaType"]="video/mp4"
    def reject(path,media): raise ValueError("Invalid video fixture")
    with pytest.raises(ValueError,match="Invalid video"):
        download_source(api,Storage(api.raw),ctx,tmp_path,"source1",1,video_probe=reject)
    assert not list(tmp_path.rglob("*.mp4"))


def test_actual_video_probe(tmp_path):
    from backend.studio.mock_video import demo_video
    from test_server_video_submission import require_ffmpeg
    require_ffmpeg()
    api=API(); ctx=context(api)
    api.raw=demo_video()
    api.source.update(mediaType="video/mp4",sizeBytes=len(api.raw),sha256=hashlib.sha256(api.raw).hexdigest())
    path,source=download_source(api,Storage(api.raw),ctx,tmp_path,"source1",1)
    assert path.read_bytes()==api.raw and source.media_type=="video/mp4"
