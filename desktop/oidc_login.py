"""Opt-in native OAuth authorization code flow; no LIVE UI admission.
Explicit issuer/origin trust, public client, system browser, one-use PKCE.
Refresh requires a new verified ID token; its nonce may be omitted per OIDC.
"""
from dataclasses import dataclass,field
from http.server import HTTPServer,BaseHTTPRequestHandler
from urllib.parse import urlencode,urlsplit,parse_qs
import http.client
import ssl
import time
import webbrowser
from .connection_profile import normalize_origin
from .oidc_foundation import discover,endpoint,fetch_json,verify_id_token,MAX_METADATA
from .pkce import PkceAttempt
from .rest_transport import strict_object,TOKEN
from .session_coordinator import VerifiedGrant,SessionCoordinator

class CallbackServer(HTTPServer):
    def get_request(self):
        sock,addr=super().get_request()
        sock.settimeout(2)
        return sock,addr
    def handle_error(self,request,client_address):
        # Never print callback URL, code or state.
        pass

def receive_code(discovery,client_id,attempt,*,opener=webbrowser.open,timeout=120,checkpoint=lambda:None):
    if type(timeout) not in (int,float) or not 0<timeout<=300:raise ValueError("Invalid login timeout")
    result=[]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            accepted=False
            try:
                u=urlsplit(self.path)
                if (self.headers.get("Host")!=f"127.0.0.1:{self.server.server_port}" or
                    u.scheme or u.netloc or u.path!="/callback" or u.fragment):
                    raise ValueError("Invalid callback")
                code=attempt.callback_code(u.query)
                fields=parse_qs(u.query,strict_parsing=True,max_num_fields=12)
                if "iss" in fields and fields["iss"]!=[discovery.issuer]:
                    raise ValueError("Callback issuer mismatch")
                if result:raise ValueError("Callback already consumed")
                result.append(code);accepted=True
            except (ValueError,UnicodeError):
                pass
            payload=b"Authorization received. Return to ML Factory." if accepted else b"Invalid authorization callback."
            self.send_response(200 if accepted else 400)
            self.send_header("Content-Type","text/plain; charset=utf-8")
            self.send_header("Cache-Control","no-store")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("Content-Security-Policy","default-src 'none'")
            self.send_header("Content-Length",str(len(payload)))
            self.end_headers();self.wfile.write(payload)
    with CallbackServer(("127.0.0.1",0),Handler) as listener:
        listener.timeout=.2
        redirect=f"http://127.0.0.1:{listener.server_port}/callback"
        params=attempt.parameters(client_id,redirect)
        deadline=time.monotonic()+timeout
        checkpoint()
        if not opener(discovery.authorization_endpoint+"?"+urlencode(params)):
            raise PermissionError("System browser unavailable")
        while not result and time.monotonic()<deadline:
            checkpoint();listener.handle_request()
        if not result:raise PermissionError("Authorization callback timeout")
        checkpoint()
        return result[0],redirect

def token_post(url,fields,approved_origins):
    u=endpoint(url,approved_origins)
    body=urlencode(fields).encode("ascii")
    if len(body)>65536:raise ValueError("Token request size limit")
    connection=None
    try:
        connection=http.client.HTTPSConnection(u.hostname,u.port or 443,context=ssl.create_default_context(),timeout=15)
        connection.request("POST",u.path or "/",body=body,headers={"Content-Type":"application/x-www-form-urlencoded","Accept":"application/json","Accept-Encoding":"identity"})
        response=connection.getresponse()
        if response.status!=200 or response.getheader("Content-Encoding","identity").lower()!="identity" or response.getheader("Content-Type","").split(";",1)[0].strip().lower()!="application/json":
            raise PermissionError("Token exchange rejected")
        raw=response.read(MAX_METADATA+1)
        if len(raw)>MAX_METADATA:raise ValueError("Token response size limit")
        return strict_object(raw)
    except (OSError,http.client.HTTPException,ValueError):
        raise PermissionError("Token exchange failed") from None
    finally:
        if connection:connection.close()

def parse_tokens(raw,*,issuer,client_id,nonce,jwks,clock=time.monotonic,old_refresh=None):
    if not isinstance(raw,dict) or not isinstance(raw.get("token_type"),str) or raw["token_type"].lower()!="bearer":
        raise PermissionError("Unsupported token response")
    access=raw.get("access_token");refresh=raw.get("refresh_token",old_refresh)
    duration=raw.get("expires_in")
    if (not isinstance(access,str) or len(access)>16384 or not TOKEN.fullmatch(access) or
        type(duration) is not int or not 30<duration<=86400 or
        (refresh is not None and (not isinstance(refresh,str) or not 0<len(refresh)<=16384))):
        raise PermissionError("Invalid token response")
    subject=verify_id_token(raw.get("id_token"),issuer=issuer,client_id=client_id,nonce=nonce,
                           jwks=jwks,access_token=access,refresh=old_refresh is not None)
    return VerifiedGrant(issuer,subject,access,refresh,clock()+duration)

@dataclass(frozen=True)
class NativeOidcConfig:
    issuer:str
    client_id:str
    approved_origins:tuple[str,...]
    def __post_init__(self):
        trusted=frozenset(normalize_origin(x) for x in self.approved_origins)
        endpoint(self.issuer,trusted)
        if not isinstance(self.client_id,str) or not 0<len(self.client_id)<=512:raise ValueError("Invalid client ID")

def login(config,*,opener=webbrowser.open,checkpoint=lambda:None,clock=time.monotonic):
    """Blocking worker operation; caller must not run on Qt UI thread.
    Memory-only session. Explicit logout/revoke and native store integration separate.
    """
    trusted=frozenset(normalize_origin(x) for x in config.approved_origins)
    discovery=discover(config.issuer,trusted)
    attempt=PkceAttempt.create()
    code,redirect=receive_code(discovery,config.client_id,attempt,opener=opener,checkpoint=checkpoint)
    checkpoint()
    raw=token_post(discovery.token_endpoint,{"grant_type":"authorization_code","client_id":config.client_id,
                   "code":code,"redirect_uri":redirect,"code_verifier":attempt.verifier},trusted)
    def parse(value,old=None):
        keys=fetch_json(discovery.jwks_uri,trusted)
        return parse_tokens(value,issuer=config.issuer,client_id=config.client_id,
                            nonce=attempt.nonce,jwks=keys,clock=clock,old_refresh=old)
    grant=parse(raw)
    def refresh(token):
        # Require a fresh signed ID token and unchanged subject; a missing
        # nonce is permitted on refresh, but a supplied nonce must match.
        value=token_post(discovery.token_endpoint,{"grant_type":"refresh_token","client_id":config.client_id,
                         "refresh_token":token},trusted)
        return parse(value,token)
    coordinator=SessionCoordinator(config.issuer,refresh,clock=clock)
    checkpoint();coordinator.admit_verified(grant)
    return coordinator
