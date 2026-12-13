"""Actual loopback callback and signed token fixture, not real IdP acceptance."""
import json
import threading
from urllib.parse import urlsplit,parse_qs,urlencode
from urllib.request import urlopen
from urllib.error import HTTPError
import pytest
from desktop.oidc_login import receive_code,parse_tokens
from desktop.oidc_foundation import Discovery
from desktop.pkce import PkceAttempt
from desktop.live_workspace import reserve_live_workspace
from test_exchange_download import API,context

def test_actual_loopback_callback_wrong_state_then_valid():
    attempt=PkceAttempt.create()
    discovery=Discovery("https://id.example.invalid","https://id.example.invalid/auth",
                        "https://id.example.invalid/token","https://id.example.invalid/keys")
    threads=[];observed=[]
    def opener(url):
        params=parse_qs(urlsplit(url).query)
        assert params["code_challenge"]==[attempt.challenge] and params["code_challenge_method"]==["S256"]
        redirect=params["redirect_uri"][0]
        def send():
            try:
                urlopen(redirect+"?"+urlencode({"state":"wrong","code":"wrong"}),timeout=3)
            except HTTPError as e:observed.append(e.code);e.close()
            with urlopen(redirect+"?"+urlencode({"state":attempt.state,"code":"fixture-code","iss":discovery.issuer}),timeout=3) as response:
                observed.append(response.status)
        thread=threading.Thread(target=send);thread.start();threads.append(thread)
        return True
    code,redirect=receive_code(discovery,"desktop",attempt,opener=opener,timeout=10)
    for thread in threads:thread.join(5)
    assert code=="fixture-code" and redirect.startswith("http://127.0.0.1:") and observed==[400,200]

def test_callback_timeout_and_browser_failure():
    d=Discovery("https://id.example.invalid","https://id.example.invalid/auth","https://id.example.invalid/token","https://id.example.invalid/keys")
    with pytest.raises(PermissionError,match="browser"):receive_code(d,"desktop",PkceAttempt.create(),opener=lambda _:False)
    with pytest.raises(PermissionError,match="timeout"):receive_code(d,"desktop",PkceAttempt.create(),opener=lambda _:True,timeout=.1)

def test_token_envelope_rejects_unverified(monkeypatch):
    import desktop.oidc_login as m
    args=dict(issuer="issuer",client_id="desktop",nonce="nonce",jwks={},clock=lambda:0)
    with pytest.raises(PermissionError):parse_tokens({"token_type":"Bearer","expires_in":True,"access_token":"token"},**args)
    def verify(token,**kw):
        assert token=="verified-id" and kw["access_token"]=="access"
        return "user"
    monkeypatch.setattr(m,"verify_id_token",verify)
    raw={"token_type":"Bearer","access_token":"access","expires_in":100,"id_token":"verified-id","refresh_token":"refresh"}
    grant=parse_tokens(raw,**args)
    assert grant.subject=="user" and grant.access_token=="access" and grant.expires_at==100
    assert "refresh" not in repr(grant) and "access_token" not in repr(grant)

def test_workspace_scope_isolation(tmp_path):
    api=API();ctx=context(api)
    root=tmp_path/"workspaces"
    path=reserve_live_workspace(root,api,ctx)
    assert path.parent.name=="live-v1" and reserve_live_workspace(root,api,ctx)==path
    api.identity["userId"]="other"
    with pytest.raises(PermissionError):reserve_live_workspace(root,api,ctx)
    api.identity["userId"]="annotator-a"
    (path/"scope.json").write_text("{}",encoding="utf-8")
    with pytest.raises(PermissionError):reserve_live_workspace(root,api,ctx)
