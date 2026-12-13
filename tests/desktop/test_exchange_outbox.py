"""Draft fixture raw transport orchestration, restart and exact receipt."""
import hashlib
import pytest
from desktop.exchange_outbox import ExchangeOutbox
from test_exchange_download import API, Storage, context, resp

class UploadAPI(API):
    def __init__(self):
        super().__init__()
        self.ctx["capabilities"]+=["RAW_REGISTER","SUBMISSION_UPLOAD"]
        self.remote=None; self.uploaded=set(); self.reserves=0; self.completes=0
        self.committed=False; self.lose_once=True
    def register_asset(self,project,request,key):
        self.reserves+=1
        if self.remote is not None: assert self.remote==request
        self.remote=request
        return resp(self.bound())
    def bound(self):
        return dict(self.scope,operationId=self.remote["operationId"],remoteId="asset-1")
    def asset_upload_status(self,asset):
        if self.committed:
            return resp(dict(self.bound(),status="REGISTERED",receiptId="receipt-1",files=self.remote["files"]))
        return resp(dict(self.bound(),status="STAGED",files=[dict(f,verified=f["path"] in self.uploaded)
                                                             for f in self.remote["files"]]))
    def asset_upload_urls(self,asset,body,key):
        return resp(dict(self.bound(),files=[dict(f,url="https://store.example.org/"+f["path"]+"?signature=fixture")
                                            for f in body["files"]]))
    def complete_asset(self,asset,body,key):
        self.completes+=1; self.committed=True
        if self.lose_once:
            self.lose_once=False
            raise RuntimeError("lost response")
        return resp(self.bound())
class Uploader(Storage):
    def __init__(self,api): self.api=api; self.count=0
    def upload(self,url,source,size,sha,content_type,**kwargs):
        raw=source.read_bytes()
        assert len(raw)==size and hashlib.sha256(raw).hexdigest()==sha
        self.count+=1
        self.api.uploaded.add(url.split("?")[0].rsplit("/",1)[-1])
        return {"serverCommitted":False}

def test_raw_restart_reconcile(tmp_path):
    api=UploadAPI(); ctx=context(api); storage=Uploader(api)
    source=tmp_path/"original.png"; source.write_bytes(api.raw)
    outbox=ExchangeOutbox(tmp_path/"outbox",ctx,api,storage)
    with pytest.raises(ValueError,match="Explicit"):
        outbox.stage_raw(source,"local-1","image/png")
    op=outbox.stage_raw(source,"local-1","image/png",confirmed=True)
    assert outbox.stage_raw(source,"local-1","image/png",confirmed=True)==op
    source.unlink()
    with pytest.raises(RuntimeError,match="lost response"):
        outbox.run(op)
    assert outbox.jobs()[0]["state"]=="UNRESOLVED"
    restarted=ExchangeOutbox(tmp_path/"outbox",ctx,api,storage)
    receipt=restarted.run(op)
    assert receipt["status"]=="REGISTERED" and receipt["receiptId"]=="receipt-1"
    assert restarted.run(op)==receipt
    assert storage.count==api.reserves==api.completes==1
    assert "signature" not in (restarted.root/"exchange.sqlite3").read_bytes().decode(errors="ignore")

def test_frozen_tamper_and_mock_rejected(tmp_path):
    api=UploadAPI(); ctx=context(api); storage=Uploader(api)
    source=tmp_path/"original.png"; source.write_bytes(api.raw)
    outbox=ExchangeOutbox(tmp_path/"outbox",ctx,api,storage)
    op=outbox.stage_raw(source,"local-1","image/png",confirmed=True)
    (outbox.root/op/"original.png").write_bytes(b"tampered")
    with pytest.raises(ValueError,match="Frozen"):
        outbox.run(op)
    assert storage.count==api.reserves==0
    with pytest.raises(ValueError,match="paths"):
        outbox.stage_submission(tmp_path)
