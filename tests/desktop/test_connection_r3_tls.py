"""Actual loopback HTTPS, not a deployed Data Server or real IdP."""
import json
import shutil
import ssl
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import pytest

from desktop.api_contract import ContractTransport
from desktop.connection_profile import ConnectionProfile
from desktop.live_api import LiveApi
from desktop.rest_transport import RestTransport,ApiError

@pytest.mark.skipif(sys.platform!="linux",reason="Linux OpenSSL loopback qualification")
def test_real_https_contract_and_trust(tmp_path,monkeypatch):
    openssl=shutil.which("openssl")
    assert openssl,"OpenSSL required for actual TLS qualification on Linux"
    cert=tmp_path/"test.crt";key=tmp_path/"test.key"
    subprocess.run([openssl,"req","-x509","-newkey","rsa:2048","-nodes","-days","1",
                    "-subj","/CN=localhost","-addext","subjectAltName=DNS:localhost",
                    "-keyout",str(key),"-out",str(cert)],check=True,capture_output=True,timeout=30)
    observed=[]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            observed.append((self.path,self.headers.get("Authorization"),self.headers.get("X-Request-ID")))
            raw=json.dumps({"serverInstanceId":"instance","tenantId":"tenant","userId":"user"}).encode()
            self.send_response(200);self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(raw)));self.end_headers()
            self.wfile.write(raw)
    httpd=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    server_context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_context.load_cert_chain(cert,key)
    httpd.socket=server_context.wrap_socket(httpd.socket,server_side=True)
    thread=threading.Thread(target=httpd.serve_forever,daemon=True);thread.start()
    try:
        port=httpd.server_address[1]
        api=LiveApi(ContractTransport(RestTransport(ConnectionProfile("LIVE",f"https://localhost:{port}"),lambda:"fixture-token")))
        with pytest.raises(ApiError,match="TLS_ERROR"):
            api.session()
        assert observed==[]
        default=ssl.create_default_context
        # Add test trust only in this process; hostname validation stays enabled.
        monkeypatch.setattr(ssl,"create_default_context",lambda:default(cafile=str(cert)))
        assert api.session().data["userId"]=="user"
        assert len(observed)==1 and observed[0][0]=="/v1/session"
        assert observed[0][1]=="Bearer fixture-token" and observed[0][2]
        wrong_host=LiveApi(ContractTransport(RestTransport(ConnectionProfile("LIVE",f"https://127.0.0.1:{port}"),lambda:"fixture-token")))
        with pytest.raises(ApiError,match="TLS_ERROR"):wrong_host.session()
        assert len(observed)==1
    finally:
        httpd.shutdown();httpd.server_close();thread.join(timeout=5)
