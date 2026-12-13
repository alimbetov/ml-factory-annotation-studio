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

def test_submission_file_exchange(tmp_path):
    """Transport fixture only: synthetic package is not independent semantic admission."""
    import json
    from PIL import Image
    class SubmissionAPI(UploadAPI):
        def reserve_submission(self,project,request,key):
            return self.register_asset(project,request,key)
        def submission_upload_urls(self,*args): return self.asset_upload_urls(*args)
        def submission_upload_status(self,remote):
            value=self.asset_upload_status(remote).data
            if value["status"]=="REGISTERED":
                value.update(status="ACCEPTED",manifestDigest=self.remote["manifestDigest"])
            return resp(value)
        def complete_submission(self,*args): return self.complete_asset(*args)
        def submission(self,remote): return self.submission_upload_status(remote)
    class FileUploader(Uploader):
        def upload(self,url,source,size,sha,content_type,**kwargs):
            raw=source.read_bytes()
            assert len(raw)==size and hashlib.sha256(raw).hexdigest()==sha
            self.count+=1
            self.api.uploaded.add(url.split("?")[0].removeprefix("https://store.example.org/"))
            return {"serverCommitted":False}
    api=SubmissionAPI(); ctx=context(api); storage=FileUploader(api)
    folder=tmp_path/"package"; (folder/"images").mkdir(parents=True)
    png=folder/"images/canonical.png"; png.write_bytes(api.raw)
    image={"imageId":"image1","imageVersion":1,"sha256":hashlib.sha256(api.raw).hexdigest(),"width":16,"height":16}
    def put(name,value): (folder/name).write_bytes(json.dumps(value,sort_keys=True).encode())
    put("annotation.json",{"environment":"LIVE","projectId":"plants","taxonomyVersion":ctx.taxonomy_descriptor.version,"image":image})
    put("metadata.json",dict(ctx.scope_fields(),mode="LIVE",split="UNASSIGNED"))
    put("instances.coco.json",{"images":[],"annotations":[],"categories":[]})
    put("qc-report.json",{"fixture":True})
    (folder/"taxonomy.json").write_bytes(ctx.taxonomy_bytes)
    entries=[]
    for path in sorted(x for x in folder.rglob("*") if x.is_file()):
        raw=path.read_bytes()
        entries.append({"path":path.relative_to(folder).as_posix(),"sha256":hashlib.sha256(raw).hexdigest(),"sizeBytes":len(raw)})
    put("manifest.json",{"schemaVersion":"2.0.0","packageType":"ANNOTATION_SUBMISSION","projectId":"plants",
                         "taxonomyVersion":ctx.taxonomy_descriptor.version,"files":entries,
                         "imageRefs":[dict(image,location="EMBEDDED",path="images/canonical.png")]})
    def checksum():
        (folder/"checksums.sha256").write_bytes("".join(
            hashlib.sha256(path.read_bytes()).hexdigest()+"  "+path.relative_to(folder).as_posix()+"\n"
            for path in sorted((x for x in folder.rglob("*") if x.is_file() and x.name!="checksums.sha256"),
                               key=lambda p:p.relative_to(folder).as_posix())).encode())
    checksum()
    outbox=ExchangeOutbox(tmp_path/"outbox",ctx,api,storage)
    op=outbox.stage_submission(folder)
    with pytest.raises(RuntimeError,match="lost response"): outbox.run(op)
    receipt=ExchangeOutbox(tmp_path/"outbox",ctx,api,storage).run(op)
    assert receipt["status"]=="ACCEPTED" and len(receipt["files"])==8
    assert storage.count==8 and api.completes==1
    put("annotation.json",{"environment":"MOCK"})
    with pytest.raises(ValueError,match="LIVE"): outbox.stage_submission(folder)
