import http.client
import socket
import ssl
import pytest
from desktop.connection_recovery import ScopedReadRecovery,failure,message
from desktop.rest_transport import ApiError
from desktop.workspace_history import LiveHistoryRepository
from test_live_transport import transport,Response
from test_exchange_download import API,context,resp
from test_exchange_outbox import UploadAPI,Uploader
from desktop.exchange_outbox import ExchangeOutbox

@pytest.mark.parametrize("exc,code",[
    (socket.gaierror("private host"),"DNS_ERROR"),
    (TimeoutError("secret"),"NETWORK_TIMEOUT"),
    (ConnectionRefusedError("private host"),"CONNECTION_REFUSED"),
    (ConnectionResetError("secret"),"CONNECTION_LOST"),
    (http.client.RemoteDisconnected("secret"),"CONNECTION_LOST"),
    (ssl.SSLError("secret"),"TLS_ERROR"),
])
@pytest.mark.parametrize("method",["GET","POST"])
def test_safe_transport_error_classification(monkeypatch,exc,code,method):
    t,c=transport(monkeypatch,exc)
    kwargs={"body":{},"idempotency_key":"same-key"} if method=="POST" else {}
    with pytest.raises(ApiError) as caught:t.request(method,"/v1/session",**kwargs)
    e=caught.value
    assert e.code==code and e.ambiguous==(method=="POST")
    assert len(c.calls)==1 and c.closed
    assert "secret" not in str(e) and "private host" not in str(e)
    assert failure(e)["retryRead"]==(code!="TLS_ERROR")

def test_http_timeout_is_ambiguous_mutation(monkeypatch):
    t,c=transport(monkeypatch,Response(408))
    with pytest.raises(ApiError) as caught:t.request("POST","/v1/submissions/s/complete",body={},idempotency_key="stable")
    assert caught.value.code=="REQUEST_TIMEOUT" and caught.value.ambiguous
    assert len(c.calls)==1

def test_token_failure_never_sends_request(monkeypatch):
    t,c=transport(monkeypatch,Response())
    def expired():raise PermissionError("private token")
    t._token_provider=expired
    with pytest.raises(ApiError) as caught:t.request("POST","/v1/submissions/s/complete",body={},idempotency_key="stable")
    assert caught.value.code=="AUTH_REQUIRED" and not caught.value.ambiguous and not c.calls
    assert "private token" not in str(caught.value)

def test_initial_unavailable_and_explicit_recovery():
    values=[ApiError("NETWORK_TIMEOUT","r1"),("data",)]
    calls=[]
    def load():
        calls.append(1);v=values.pop(0)
        if isinstance(v,Exception):raise v
        return v
    c=ScopedReadRecovery("scope",load)
    assert c.refresh("scope").state=="UNAVAILABLE" and len(calls)==1
    assert c.refresh("scope").value==("data",) and len(calls)==2

@pytest.mark.parametrize("code",["AUTH_REQUIRED","FORBIDDEN","TLS_ERROR","INVALID_CONTRACT_RESPONSE","CONFLICT"])
def test_sensitive_failure_purges_history_cache(code):
    values=[[{"receipt":"r"}],ApiError("SERVER_ERROR","r2",503),ApiError(code,"r3"),ApiError("NETWORK_TIMEOUT","r4")]
    def load():
        v=values.pop(0)
        if isinstance(v,Exception):raise v
        return v
    c=ScopedReadRecovery("scope",load)
    v=c.refresh("scope");v.value[0]["receipt"]="tamper"
    stale=c.refresh("scope")
    assert stale.state=="STALE" and stale.value==[{"receipt":"r"}] and stale.fetched_at==v.fetched_at
    blocked=c.refresh("scope")
    assert blocked.state=="BLOCKED" and blocked.value is None
    assert c.refresh("scope").state=="UNAVAILABLE"

def test_logout_and_scope_change_invalidate_snapshot():
    c=ScopedReadRecovery("scope",lambda:("receipt",))
    c.refresh("scope")
    with pytest.raises(PermissionError):c.refresh("foreign")
    with pytest.raises(PermissionError):c.refresh("scope")

def test_repository_recovery_never_returns_partial_history():
    api=API();ctx=context(api)
    state=[False]
    def history(project,query):
        if state[0]:raise ApiError("SERVER_ERROR","rid",503)
        return resp({"items":[]})
    api.submission_history=history
    c=LiveHistoryRepository(api,ctx).recovery();key=ctx.scope_key+":"+ctx.version
    assert c.refresh(key).state=="ONLINE"
    state[0]=True
    v=c.refresh(key);assert v.state=="STALE" and v.value==()
    api.identity["userId"]="other"
    assert c.refresh(key).state=="BLOCKED"

def test_outbox_unavailable_then_reconcile_lost_commit(tmp_path):
    api=UploadAPI();ctx=context(api);storage=Uploader(api)
    source=tmp_path/"photo.png";source.write_bytes(api.raw)
    box=ExchangeOutbox(tmp_path/"outbox",ctx,api,storage)
    op=box.stage_raw(source,"local-1","image/png",confirmed=True)
    original=api.session
    def offline():raise ApiError("NETWORK_TIMEOUT","request-offline")
    api.session=offline
    with pytest.raises(ApiError):box.run(op)
    assert box.jobs()[0]["state"]=="UNRESOLVED" and api.reserves==storage.count==api.completes==0
    assert box.last_failure(op)["code"]=="NETWORK_TIMEOUT"
    assert box.last_failure(op)["reconciliationRequired"]
    api.session=original
    with pytest.raises(RuntimeError,match="lost response"):box.run(op)
    assert box.jobs()[0]["state"]=="UNRESOLVED"
    assert box.last_failure(op)["code"]=="OPERATION_ERROR"
    restarted=ExchangeOutbox(tmp_path/"outbox",ctx,api,storage)
    assert restarted.run(op)["status"]=="REGISTERED"
    assert restarted.last_failure(op) is None
    assert api.reserves==storage.count==api.completes==1
