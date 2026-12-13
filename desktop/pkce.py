"""OAuth PKCE primitives only. Not an OIDC login or token validation implementation."""
from __future__ import annotations

import base64
import hashlib
import secrets
from dataclasses import dataclass, field
from urllib.parse import urlencode, urlsplit, parse_qs
import hmac


def _b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


@dataclass(frozen=True)
class PkceAttempt:
    verifier: str = field(repr=False)
    state: str = field(repr=False)
    nonce: str = field(repr=False)

    @classmethod
    def create(cls):
        return cls(*(_b64(secrets.token_bytes(32)) for _ in range(3)))

    @property
    def challenge(self):
        return _b64(hashlib.sha256(self.verifier.encode("ascii")).digest())

    def parameters(self,client_id,redirect_uri):
        # Caller must separately verify issuer, redirect registration and callback listener.
        if not isinstance(client_id,str) or not client_id or len(client_id)>512:
            raise ValueError("Invalid public client ID")
        u = urlsplit(redirect_uri)
        if u.scheme!="http" or u.hostname not in ("127.0.0.1","::1") or not u.port or u.username is not None or u.password is not None or u.path!="/callback" or u.query or u.fragment:
            raise ValueError("Expected registered loopback callback")
        return {"response_type":"code","client_id":client_id,"redirect_uri":redirect_uri,
                "scope":"openid","state":self.state,"nonce":self.nonce,
                "code_challenge":self.challenge,"code_challenge_method":"S256"}

    def callback_code(self,query):
        if not isinstance(query,str) or len(query)>8192:
            raise ValueError("Invalid callback")
        values = parse_qs(query,strict_parsing=True,max_num_fields=12,keep_blank_values=True)
        if any(len(v)!=1 for v in values.values()) or "state" not in values or not hmac.compare_digest(values["state"][0].encode("utf-8"),self.state.encode("ascii")):
            raise ValueError("Invalid callback state")
        if "error" in values or not values.get("code",[""])[0] or len(values["code"][0])>4096:
            raise ValueError("Authorization code unavailable")
        return values["code"][0]
