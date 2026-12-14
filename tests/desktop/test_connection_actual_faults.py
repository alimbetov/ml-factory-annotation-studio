"""Actual TCP/TLS/HTTP fault injection on loopback, never a production server.

The server is a controlled reference fixture; its authorization and idempotency
policies are not evidence of any deployed server. No mocked HTTP connection.
"""
import hashlib
import ipaddress
import json
import socket
import ssl
import threading
from datetime import datetime,timedelta,timezone
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit
from types import SimpleNamespace
import pytest

from desktop.api_contract import ContractTransport
from desktop.connection_profile import ConnectionProfile
from desktop.rest_transport import RestTransport,ApiError
from desktop.live_api import LiveApi
from desktop.exchange_context import load_context
from desktop.workspace_history import LiveHistoryRepository
from desktop.exchange_outbox import ExchangeOutbox
from desktop.signed_storage import SignedStorage
from test_exchange_download import API

@pytest.fixture
def wire(tmp_path,monkeypatch):
    pytest.importorskip("cryptography",reason="OIDC crypto extra required; targeted connection CI installs it")
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes,serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    private=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,"loopback-test")])
    now=datetime.now(timezone.utc)
    cert=(x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(private.public_key())
          .serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(minutes=1))
          .not_valid_after(now+timedelta(hours=1))
          .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),False)
          .add_extension(x509.BasicConstraints(ca=True,path_length=None),True)
          .sign(private,hashes.SHA256()))
    certfile=tmp_path/"fixture.crt";keyfile=tmp_path/"fixture.key"
    certfile.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    keyfile.write_bytes(private.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.TraditionalOpenSSL,serialization.NoEncryption()))
    data=API()
    state=SimpleNamespace(data=data,calls=[],mode="OK",lose=None,request=None,reserve_key=None,
                          reserve_requests=0,unique_reserves=0,uploads=0,completes=0,
                          committed=False,uploaded=tmp_path/"stored.png",release=threading.Event())
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def reply(self,status,value=None):
            raw=b"" if value is None else json.dumps(value).encode()
            self.send_response(status)
            if value is not None:self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(raw)));self.end_headers()
            try:self.wfile.write(raw)
            except (OSError,ssl.SSLError):pass
        def disconnect(self):
            self.close_connection=True
            try:self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:pass
            self.connection.close()
        def read_body(self):
            return self.rfile.read(int(self.headers["Content-Length"]))
        def bound(self):
            return dict(data.scope,operationId=state.request["operationId"],remoteId="asset-1")
        def record(self):
            path=urlsplit(self.path).path
            state.calls.append((self.command,path,self.headers.get("Idempotency-Key")))
            if path.startswith("/v1/") and self.headers.get("Authorization")!="Bearer fixture-token":
                self.reply(401);return None
            return path
        def do_GET(self):
            path=self.record()
            if path is None:return
            if path=="/v1/session":
                if state.mode=="TIMEOUT":
                    state.release.wait(5);self.disconnect();return
                if state.mode=="DROP":
                    self.disconnect();return
                if state.mode in ("503","401","403"):
                    self.reply(int(state.mode));return
                return self.reply(200,data.identity)
            if path=="/v1/projects":return self.reply(200,{"items":[{"projectId":"plants","name":"Plants"}]})
            if path=="/v1/projects/plants/context":return self.reply(200,data.ctx)
            if path=="/v1/projects/plants/submissions":
                item=dict(data.scope,operationId="a"*64,remoteId="s1",receiptId="receipt-history",
                          files=[{"path":"images/canonical.png","sizeBytes":1,"sha256":"b"*64,"contentType":"image/png"}],
                          status="ACCEPTED",manifestDigest="c"*64,submittedAt="2026-12-14T10:00:00Z",
                          reviewStatus="APPROVED")
                if state.mode=="PARTIAL":
                    if "cursor=" in self.path:return self.reply(503)
                    return self.reply(200,{"items":[dict(item,receiptId="uncommitted-page")],"nextCursor":"next"})
                return self.reply(200,{"items":[item]})
            if path=="/v1/assets/asset-1/upload-status":
                files=state.request["files"]
                if state.committed:return self.reply(200,dict(self.bound(),status="REGISTERED",receiptId="r1",files=files))
                return self.reply(200,dict(self.bound(),status="STAGED",files=[dict(f,verified=state.uploaded.exists()) for f in files]))
            self.reply(404)
        def do_POST(self):
            path=self.record()
            if path is None:return
            body=json.loads(self.read_body());key=self.headers.get("Idempotency-Key")
            if path=="/v1/projects/plants/assets":
                state.reserve_requests+=1
                if state.request is None:
                    state.request=body;state.reserve_key=key;state.unique_reserves+=1
                elif body!=state.request or key!=state.reserve_key:return self.reply(409)
                if state.lose=="RESERVE":
                    state.lose=None;self.disconnect();return
                return self.reply(200,self.bound())
            if path=="/v1/assets/asset-1/upload-urls":
                return self.reply(200,dict(self.bound(),files=[dict(f,url=state.origin+"/signed/original.png?fixture=1") for f in body["files"]]))
            if path=="/v1/assets/asset-1/complete":
                if not state.uploaded.exists() or body["files"]!=state.request["files"]:return self.reply(409)
                state.completes+=1;state.committed=True
                if state.lose=="COMPLETE":
                    state.lose=None;self.disconnect();return
                return self.reply(200,self.bound())
            self.reply(404)
        def do_PUT(self):
            path=self.record()
            if path!="/signed/original.png" or self.headers.get("Authorization") is not None:
                return self.reply(403)
            raw=self.read_body();f=state.request["files"][0]
            if len(raw)!=f["sizeBytes"] or hashlib.sha256(raw).hexdigest()!=f["sha256"]:return self.reply(422)
            state.uploaded.write_bytes(raw);state.uploads+=1
            self.reply(204)
    server=ThreadingHTTPServer(("127.0.0.1",0),Handler,bind_and_activate=False)
    server.server_bind()
    state.origin=f"https://127.0.0.1:{server.server_address[1]}"
    data.ctx["storageOrigins"]=[state.origin]
    data.ctx["capabilities"]+=["RAW_REGISTER"]
    default=ssl.create_default_context
    monkeypatch.setattr(ssl,"create_default_context",lambda *a,**kw:default(cafile=str(certfile)))
    profile=ConnectionProfile("LIVE",state.origin)
    state.profile=profile
    state.api=LiveApi(ContractTransport(RestTransport(profile,lambda:"fixture-token",timeout=2)))
    state.storage=SignedStorage(profile,[state.origin],timeout=2)
    thread=None
    def start():
        nonlocal thread
        if thread is not None:return
        server.server_activate()
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);context.load_cert_chain(certfile,keyfile)
        server.socket=context.wrap_socket(server.socket,server_side=True)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    state.start=start
    state.context=lambda:load_context(state.api,state.origin,"plants",approved_storage_origins=[state.origin])
    try:yield state
    finally:
        state.release.set()
        if thread is not None:
            server.shutdown();server.server_close();thread.join(timeout=5)
        else:server.server_close()

def test_actual_refusal_then_online(wire):
    # Bound but not listening: no other process can take the port.
    with pytest.raises(ApiError) as e:wire.api.session()
    assert e.value.code in ("CONNECTION_REFUSED","NETWORK_TIMEOUT","NETWORK_ERROR")
    assert wire.calls==[]
    wire.start()
    assert wire.api.session().data["userId"]=="annotator-a"

def test_actual_read_timeout_drop_and_reconnect(wire):
    wire.start()
    fast=LiveApi(ContractTransport(RestTransport(wire.profile,lambda:"fixture-token",timeout=.5)))
    wire.mode="TIMEOUT"
    with pytest.raises(ApiError,match="NETWORK_TIMEOUT"):fast.session()
    wire.release.set();wire.mode="DROP"
    with pytest.raises(ApiError) as e:wire.api.session()
    assert e.value.code in ("CONNECTION_LOST","NETWORK_ERROR","TLS_ERROR")
    wire.mode="OK"
    assert wire.api.session().data["userId"]=="annotator-a"

def test_actual_history_partial_outage_and_reauthorization(wire):
    wire.start();ctx=wire.context()
    view=LiveHistoryRepository(wire.api,ctx).recovery();key=ctx.scope_key+":"+ctx.version
    online=view.refresh(key)
    assert online.state=="ONLINE" and online.value[0]["receiptId"]=="receipt-history"
    wire.mode="PARTIAL"
    stale=view.refresh(key)
    assert stale.state=="STALE" and stale.value==online.value and stale.fetched_at==online.fetched_at
    wire.mode="503"
    assert view.refresh(key).state=="STALE"
    wire.mode="401"
    assert view.refresh(key).state=="BLOCKED"
    wire.mode="503"
    assert view.refresh(key).state=="UNAVAILABLE"
    wire.mode="OK"
    assert view.refresh(key).state=="ONLINE"
    wire.mode="403"
    assert view.refresh(key).state=="BLOCKED"

@pytest.mark.parametrize("lost",["RESERVE","COMPLETE"])
def test_actual_lost_response_and_durable_restart(wire,tmp_path,lost):
    wire.start();ctx=wire.context();wire.lose=lost
    source=tmp_path/"original.png";source.write_bytes(wire.data.raw)
    box=ExchangeOutbox(tmp_path/"outbox",ctx,wire.api,wire.storage)
    operation=box.stage_raw(source,"local-1","image/png",confirmed=True)
    source.unlink()
    with pytest.raises(ApiError) as e:box.run(operation)
    assert e.value.ambiguous
    assert box.jobs()[0]["state"]=="UNRESOLVED"
    assert box.last_failure(operation)["reconciliationRequired"]
    assert (wire.uploads,wire.completes)==((0,0) if lost=="RESERVE" else (1,1))
    wire.mode="503"
    restarted=ExchangeOutbox(tmp_path/"outbox",ctx,wire.api,wire.storage)
    with pytest.raises(ApiError,match="SERVER_ERROR"):restarted.run(operation)
    assert restarted.jobs()[0]["state"]=="UNRESOLVED"
    wire.mode="OK"
    receipt=restarted.run(operation)
    assert receipt["status"]=="REGISTERED" and receipt["operationId"]==operation
    assert restarted.last_failure(operation) is None
    assert restarted.run(operation)==receipt
    assert wire.unique_reserves==wire.uploads==wire.completes==1
    assert wire.reserve_requests==(2 if lost=="RESERVE" else 1)
    assert wire.uploaded.read_bytes()==wire.data.raw
    assert len({key for method,path,key in wire.calls if method=="POST" and path=="/v1/projects/plants/assets"})==1
