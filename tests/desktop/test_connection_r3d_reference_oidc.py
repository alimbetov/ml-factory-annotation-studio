"""Real TLS reference protocol fixture, NOT a production IdP or browser UAT."""
import base64
import hashlib
import json
import secrets
import shutil
import ssl
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit,parse_qs,urlencode
from urllib.request import build_opener,HTTPSHandler,ProxyHandler
import pytest
from desktop.oidc_login import NativeOidcConfig,login
from desktop.connection_profile import ConnectionProfile
from desktop.rest_transport import RestTransport
from desktop.api_contract import ContractTransport
from desktop.live_api import LiveApi

@pytest.mark.skipif(sys.platform!="linux",reason="Linux OpenSSL reference TLS fixture")
def test_reference_oidc_code_refresh_and_local_logout(tmp_path,monkeypatch):
    jwt=pytest.importorskip("jwt")
    rsa=pytest.importorskip("cryptography.hazmat.primitives.asymmetric.rsa")
    openssl=shutil.which("openssl");assert openssl
    cert=tmp_path/"fixture.crt";key=tmp_path/"fixture.key"
    subprocess.run([openssl,"req","-x509","-newkey","rsa:2048","-nodes","-days","1",
                    "-subj","/CN=localhost","-addext","subjectAltName=DNS:localhost",
                    "-keyout",str(key),"-out",str(cert)],check=True,capture_output=True,timeout=30)
    signing=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    jwk=json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(signing.public_key()))
    jwk.update(kid="fixture",alg="RS256",use="sig")
    pending={};refreshes={};accesses=set();calls=[];failures=[]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def reply(self,status,data):
            raw=json.dumps(data).encode()
            self.send_response(status);self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(raw)));self.end_headers();self.wfile.write(raw)
        def do_GET(self):
            u=urlsplit(self.path)
            if u.path=="/.well-known/openid-configuration":
                return self.reply(200,{"issuer":origin,"authorization_endpoint":origin+"/auth",
                  "token_endpoint":origin+"/token","jwks_uri":origin+"/keys","response_types_supported":["code"],
                  "code_challenge_methods_supported":["S256"],"id_token_signing_alg_values_supported":["RS256"],
                  "token_endpoint_auth_methods_supported":["none"]})
            if u.path=="/keys":return self.reply(200,{"keys":[jwk]})
            if u.path=="/v1/session":
                token=self.headers.get("Authorization","").removeprefix("Bearer ")
                if token not in accesses:return self.reply(401,{"code":"AUTH_REQUIRED"})
                calls.append("session")
                return self.reply(200,{"serverInstanceId":"fixture","tenantId":"tenant","userId":"user"})
            if u.path=="/auth":
                params={k:v[0] for k,v in parse_qs(u.query).items()}
                redirect=urlsplit(params.get("redirect_uri",""))
                if (params.get("client_id")!="desktop" or params.get("response_type")!="code" or
                    params.get("code_challenge_method")!="S256" or redirect.scheme!="http" or
                    redirect.hostname!="127.0.0.1" or redirect.path!="/callback" or not redirect.port):
                    return self.reply(400,{"error":"invalid_request"})
                code=secrets.token_urlsafe(24);pending[code]=params;calls.append("authorize")
                self.send_response(302);self.send_header("Location",params["redirect_uri"]+"?"+
                    urlencode({"code":code,"state":params["state"],"iss":origin}))
                self.send_header("Content-Length","0");self.end_headers();return
            self.reply(404,{"error":"not_found"})
        def do_POST(self):
            if self.path!="/token":return self.reply(404,{"error":"not_found"})
            fields={k:v[0] for k,v in parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()).items()}
            if fields.get("client_id")!="desktop":return self.reply(400,{"error":"invalid_client"})
            initial=fields.get("grant_type")=="authorization_code"
            if initial:
                p=pending.pop(fields.get("code"),None)
                challenge=base64.urlsafe_b64encode(hashlib.sha256(fields.get("code_verifier","").encode()).digest()).rstrip(b"=").decode()
                if not p or challenge!=p["code_challenge"] or fields.get("redirect_uri")!=p["redirect_uri"]:
                    return self.reply(400,{"error":"invalid_grant"})
                calls.append("code")
            elif fields.get("grant_type")=="refresh_token":
                p=refreshes.pop(fields.get("refresh_token"),None)
                if not p:return self.reply(400,{"error":"invalid_grant"})
                calls.append("refresh")
            else:return self.reply(400,{"error":"unsupported_grant_type"})
            access=secrets.token_urlsafe(32);refresh=secrets.token_urlsafe(32)
            accesses.add(access);refreshes[refresh]=p
            now=int(time.time())
            claims={"iss":origin,"aud":"desktop","sub":"user","iat":now,"exp":now+120}
            if initial:claims["nonce"]=p["nonce"]
            token=jwt.encode(claims,signing,algorithm="RS256",headers={"kid":"fixture"})
            self.reply(200,{"token_type":"Bearer","access_token":access,"refresh_token":refresh,"id_token":token,"expires_in":100})
    server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    origin=f"https://localhost:{server.server_address[1]}"
    tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);tls.load_cert_chain(cert,key)
    server.socket=tls.wrap_socket(server.socket,server_side=True)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    default=ssl.create_default_context
    trust=default(cafile=str(cert))
    monkeypatch.setattr(ssl,"create_default_context",lambda:default(cafile=str(cert)))
    browser=build_opener(ProxyHandler({}),HTTPSHandler(context=trust))
    workers=[]
    def opener(url):
        def visit():
            try:
                with browser.open(url,timeout=10) as response:assert response.status==200
            except Exception as exc:failures.append(type(exc).__name__)
        t=threading.Thread(target=visit,daemon=True);workers.append(t);t.start();return True
    now=[0]
    try:
        coordinator=login(NativeOidcConfig(origin,"desktop",(origin,)),opener=opener,clock=lambda:now[0])
        first=coordinator.access_token()
        api=LiveApi(ContractTransport(RestTransport(ConnectionProfile("LIVE",origin),coordinator.access_token)))
        assert api.session().data["userId"]=="user"
        now[0]=80;second=coordinator.access_token()
        assert first!=second and coordinator.access_token()==second
        assert api.session().data["userId"]=="user"
        now[0]=160;third=coordinator.access_token()
        assert third not in (first,second)
        coordinator.logout()
        with pytest.raises(PermissionError):coordinator.access_token()
        assert calls==["authorize","code","session","refresh","session","refresh"]
        assert not pending and len(refreshes)==1
    finally:
        for worker in workers:worker.join(10)
        server.shutdown();server.server_close();thread.join(5)
    assert not failures
