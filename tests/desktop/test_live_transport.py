"""Deterministic transport tests; fake HTTP connection is not a real TLS endpoint."""
import hashlib
import io
import json
from urllib.parse import urlencode
import pytest

from desktop.connection_profile import ConnectionProfile
from desktop.rest_transport import RestTransport, ApiError, MAX_JSON
from desktop.live_api import LiveApi, ServerIdentity, verify_context
from desktop.pkce import PkceAttempt
from desktop.signed_storage import SignedStorage


class Response:
    def __init__(self,status=200,raw=b'{"ok":true}',headers=None):
        self.status=status
        self.stream=io.BytesIO(raw)
        self.headers={"Content-Type":"application/json","Content-Length":str(len(raw))}
        self.headers.update(headers or {})
    def getheader(self,key,default=None):
        return self.headers.get(key,default)
    def read(self,n):
        return self.stream.read(n)


class Connection:
    def __init__(self,response):
        self.response=response
        self.calls=[]
        self.closed=False
    def request(self,*args,**kwargs):
        self.calls.append((args,kwargs))
    def getresponse(self):
        if isinstance(self.response,Exception):
            raise self.response
        return self.response
    def close(self):
        self.closed=True


def transport(monkeypatch,response):
    t=RestTransport(ConnectionProfile("LIVE","ml.example.org"),lambda:"test-token")
    connection=Connection(response)
    monkeypatch.setattr(t,"_connect",lambda:connection)
    return t,connection


def test_api_scope_headers_and_no_redirect(monkeypatch):
    t,c=transport(monkeypatch,Response())
    assert LiveApi(t).tasks("plants",{"cursor":"a/b?"}).data=={"ok":True}
    args,kwargs=c.calls[0]
    assert args==("GET","/v1/projects/plants/tasks?cursor=a%2Fb%3F")
    assert kwargs["headers"]["Authorization"]=="Bearer test-token"
    assert c.closed
    with pytest.raises(ValueError):
        t.request("GET","https://evil.example/v1/session")
    with pytest.raises(ValueError):
        LiveApi(t).task("../admin")
    assert len(c.calls)==1
    t,c=transport(monkeypatch,Response(302,headers={"Location":"https://evil.example/"}))
    with pytest.raises(ApiError,match="REDIRECT_BLOCKED"):
        LiveApi(t).session()
    assert len(c.calls)==1 and c.closed
    with pytest.raises(ValueError):
        RestTransport(ConnectionProfile(),lambda:"test-token")


@pytest.mark.parametrize("status,code,ambiguous",[(401,"AUTH_REQUIRED",False),(403,"FORBIDDEN",False),
    (409,"CONFLICT",False),(422,"VALIDATION_FAILED",False),(429,"RATE_LIMITED",False),(503,"SERVER_ERROR",True)])
def test_mutation_errors(monkeypatch,status,code,ambiguous):
    t,c=transport(monkeypatch,Response(status,b'{"secret":"must-not-log"}'))
    with pytest.raises(ApiError) as e:
        LiveApi(t).complete_submission("submission",{"manifestDigest":"x"},"stable-key")
    assert e.value.code==code and e.value.ambiguous==ambiguous
    assert "must-not-log" not in str(e.value) and "test-token" not in str(e.value)
    assert c.calls[0][1]["headers"]["Idempotency-Key"]=="stable-key"
    assert len(c.calls)==1 and c.closed


@pytest.mark.parametrize("response,code",[
    (Response(raw=b'{"a":1,"a":2}'),"INVALID_JSON_RESPONSE"),
    (Response(raw=b'{"a":1e999}'),"INVALID_JSON_RESPONSE"),
    (Response(headers={"Content-Length":str(MAX_JSON+1)}),"RESPONSE_SIZE_LIMIT"),
    (Response(headers={"Content-Type":"text/html"}),"UNEXPECTED_CONTENT_TYPE"),
    (OSError("secret endpoint"),"NETWORK_ERROR")])
def test_strict_response(monkeypatch,response,code):
    t,c=transport(monkeypatch,response)
    with pytest.raises(ApiError) as e:
        LiveApi(t).session()
    assert e.value.code==code and c.closed


def test_identity_and_pkce():
    data={"serverInstanceId":"instance-a","tenantId":"tenant-a","userId":"user-a"}
    identity=ServerIdentity.from_session(data)
    assert verify_context(dict(data,projectId="plants",contextVersion="v1"),identity,"plants")=="v1"
    with pytest.raises(PermissionError):
        verify_context(dict(data,tenantId="other",projectId="plants",contextVersion="v1"),identity,"plants")
    assert identity.workspace_key("ml.example.org","plants")!=identity.workspace_key("other.example.org","plants")
    attempt=PkceAttempt.create()
    params=attempt.parameters("desktop","http://127.0.0.1:12345/callback")
    assert params["code_challenge_method"]=="S256"
    assert params["code_challenge"]!=attempt.verifier
    assert attempt.callback_code(urlencode({"state":attempt.state,"code":"code-a"}))=="code-a"
    with pytest.raises(ValueError):
        attempt.callback_code("state=other&code=code-a")
    assert attempt.verifier not in repr(attempt)


def test_signed_storage_integrity_and_no_bearer(monkeypatch,tmp_path):
    s=SignedStorage(ConnectionProfile("LIVE","ml.example.org"),["https://storage.example.org"])
    payload=b"image bytes"
    sha=hashlib.sha256(payload).hexdigest()
    c=Connection(Response(raw=payload))
    monkeypatch.setattr(s,"_connect",lambda u:c)
    target=tmp_path/"canonical.png"
    assert s.download("https://storage.example.org/key?signature=abc",target,len(payload),sha)["sha256"]==sha
    assert target.read_bytes()==payload
    assert "Authorization" not in c.calls[0][1]["headers"]
    with pytest.raises(PermissionError):
        s.download("https://evil.example.org/key",tmp_path/"evil",len(payload),sha)
    c=Connection(Response(raw=payload))
    monkeypatch.setattr(s,"_connect",lambda u:c)
    with pytest.raises(ValueError,match="integrity"):
        s.download("https://storage.example.org/key",tmp_path/"bad",len(payload),"0"*64)
    assert not (tmp_path/"bad").exists()
    assert not list(tmp_path.glob(".download-*"))


def test_signed_put_snapshot(monkeypatch,tmp_path):
    payload=b"verified bytes"
    sha=hashlib.sha256(payload).hexdigest()
    source=tmp_path/"image.png"
    source.write_bytes(payload)
    s=SignedStorage(ConnectionProfile("LIVE","ml.example.org"),["storage.example.org"])
    class Put(Connection):
        def __init__(self):
            super().__init__(Response(204,b""))
            self.headers={}
            self.sent=bytearray()
        def putrequest(self,method,path,**kwargs):
            self.calls.append((method,path))
        def putheader(self,name,value):
            self.headers[name]=value
        def endheaders(self):
            # Change original after snapshot; outgoing bytes must remain exact.
            source.write_bytes(b"mutated")
        def send(self,chunk):
            self.sent.extend(chunk)
    c=Put()
    monkeypatch.setattr(s,"_connect",lambda u:c)
    result=s.upload("https://storage.example.org/key?signature=abc",source,len(payload),sha,"image/png")
    assert c.sent==payload and "Authorization" not in c.headers
    assert result["serverCommitted"] is False and c.closed
    with pytest.raises(ValueError,match="size mismatch|integrity mismatch"):
        s.upload("https://storage.example.org/key",source,len(payload),sha,"image/png")
    assert len(c.calls)==1


def test_all_draft_routes():
    class Recorder:
        def __init__(self): self.calls=[]
        def request(self,method,path,**kwargs): self.calls.append((method,path))
    r=Recorder()
    a=LiveApi(r)
    a.session(); a.projects(); a.context("p"); a.tasks("p"); a.task("t")
    for action in ("claim","renew","release"): a.lease("t",action,{},"k")
    a.assets("p"); a.asset("a"); a.download_url("a",{},"k"); a.register_asset("p",{},"k")
    a.asset_upload_urls("a",{},"k"); a.asset_upload_status("a"); a.complete_asset("a",{},"k")
    a.annotations("i"); a.submission_history("p"); a.reserve_submission("p",{},"k"); a.submission_upload_urls("s",{},"k")
    a.submission_upload_status("s"); a.complete_submission("s",{},"k"); a.submission("s")
    a.review("s",{},"k"); a.datasets("p"); a.create_dataset("p",{},"k")
    a.dataset_version("d","v"); a.validate_dataset("d",{},"k")
    assert len(r.calls)==len(set(r.calls))==27
