import json
from pathlib import Path
from types import SimpleNamespace
import pytest
from desktop.api_contract import _DOCUMENT,ContractTransport,WireDto,match_operation
from desktop.rest_transport import ApiError,JsonResponse
from desktop.live_api import LiveApi
from desktop.session_coordinator import SessionCoordinator,VerifiedGrant
from desktop.task_repository import MockTaskRepository,LiveTaskRepository

ROOT=Path(__file__).resolve().parents[2]

def test_openapi_exact_and_27_routes():
    assert json.loads((ROOT/"docs/contracts/openapi-v1.json").read_text(encoding="utf-8"))==_DOCUMENT
    seen=[]
    class Recorder:
        def request(self,method,path,**kwargs):
            seen.append(match_operation(method,path)["operationId"])
    a=LiveApi(Recorder())
    a.session();a.projects();a.context("p");a.tasks("p");a.task("t")
    for action in ("claim","renew","release"):a.lease("t",action,{},"k")
    a.assets("p");a.asset("a");a.download_url("a",{},"k");a.register_asset("p",{},"k")
    a.asset_upload_urls("a",{},"k");a.asset_upload_status("a");a.complete_asset("a",{},"k")
    a.annotations("i");a.submission_history("p");a.reserve_submission("p",{},"k");a.submission_upload_urls("s",{},"k")
    a.submission_upload_status("s");a.complete_submission("s",{},"k");a.submission("s")
    a.review("s",{},"k");a.datasets("p");a.create_dataset("p",{},"k")
    a.dataset_version("d","v");a.validate_dataset("d",{},"k")
    assert len(seen)==len(set(seen))==sum(len(x) for x in _DOCUMENT["paths"].values())==27

def test_contract_invalid_before_network_and_bad_response():
    class Recorder:
        calls=0
        value={"ok":True}
        def request(self,*args,**kwargs):
            self.calls+=1
            return JsonResponse(self.value,"rid",200)
    r=Recorder();a=LiveApi(ContractTransport(r))
    with pytest.raises(ValueError):a.download_url("a",{"version":True,"sha256":"a"*64},"key")
    with pytest.raises(ValueError):a.lease("t","claim",{"contextVersion":"v","expectedRevision":0},"key")
    with pytest.raises(ValueError):a.asset("a")
    assert r.calls==0
    with pytest.raises(ApiError,match="INVALID_CONTRACT_RESPONSE") as e:a.session()
    assert not e.value.ambiguous
    r.value={"serverInstanceId":"i","tenantId":"t","userId":"u"}
    assert a.session().data==r.value
    with pytest.raises(ApiError) as e:a.download_url("a",{"version":1,"sha256":"a"*64},"key")
    assert e.value.ambiguous

def test_dto_detached_and_strict():
    value={"owner":None,"revision":0,"expires":0.}
    dto=WireDto.parse("Lease",value)
    value["revision"]=9
    assert dto.as_dict()["revision"]==0
    with pytest.raises(ValueError):WireDto.parse("Lease",dict(value,extra=True))

def test_session_refresh_rotation_and_wrong_subject():
    now=[0];calls=[]
    def refresh(token):
        calls.append(token)
        return VerifiedGrant("issuer","u","token-b","rotated",200)
    c=SessionCoordinator("issuer",refresh,clock=lambda:now[0])
    c.admit_verified(VerifiedGrant("issuer","u","token-a","first",100))
    assert c.access_token()=="token-a"
    now[0]=80
    assert c.access_token()==c.access_token()=="token-b" and calls==["first"]
    c.refresh_verified=lambda _:VerifiedGrant("issuer","other","token-c","secret",400)
    now[0]=180
    with pytest.raises(PermissionError):c.access_token()
    with pytest.raises(PermissionError):c.access_token()

def test_mock_live_lease_parity(tmp_path):
    from backend.studio.mock_catalog import MockCatalog,MockSession
    from test_exchange_download import API,context,resp
    authority=MockCatalog(tmp_path/"authority",clock=lambda:100)
    m=MockTaskRepository(authority,MockSession("annotator-a","plants"))
    tasks=m.list_tasks();assert tasks
    t=tasks[0].task_id
    class Remote(API):
        def task(self,task):
            return resp(dict(self.scope,taskId=task,sourceIds=list(tasks[0].source_ids),lease=authority.lease(m.session,task)))
        def tasks(self,project,query):return resp({"items":[self.task(t).data]})
        def lease(self,task,action,body,key,etag):
            assert etag==f'"revision-{body["expectedRevision"]}"' and len(key)==64
            authority.change_lease(m.session,task,body["expectedRevision"],action)
            return self.task(task)
    api=Remote();live=LiveTaskRepository(api,context(api))
    assert live.list_tasks()[0]==tasks[0]
    assert live.change_lease(t,0,"claim")==m.lease(t)
    assert m.change_lease(t,1,"release")==live.lease(t)
    with pytest.raises(ValueError):live.change_lease(t,0,"claim")
    api.scope["tenantId"]="wrong"
    with pytest.raises(PermissionError):live.lease(t)

def test_all_component_schemas_well_formed():
    from jsonschema import Draft202012Validator
    for schema in _DOCUMENT["components"]["schemas"].values():
        Draft202012Validator.check_schema(schema)
    from scripts.generate_api_contract import render
    assert render()==(ROOT/"desktop/api_contract.py").read_text(encoding="utf-8")


def test_large_image_rejected_before_download_and_read(tmp_path,monkeypatch):
    from test_exchange_download import API,context,Storage
    from desktop.exchange_download import download_source,bounded_image_bytes
    import desktop.exchange_download as mod
    api=API();ctx=context(api)
    api.source["sizeBytes"]=51*1024*1024
    with pytest.raises(ValueError,match="Image exceeds"):
        download_source(api,Storage(api.raw),ctx,tmp_path,"source1",1)
    assert api.grants==0
    monkeypatch.setattr(mod,"MAX_IMAGE_BYTES",8)
    f=tmp_path/"large";f.write_bytes(b"123456789")
    with pytest.raises(ValueError,match="Image exceeds"):
        bounded_image_bytes(f)
