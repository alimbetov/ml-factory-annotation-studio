"""Explicit-trust OIDC discovery and RS256 ID token validation foundation.
No browser, token exchange or LIVE admission. Do not pass ID tokens as API access tokens.
"""
from dataclasses import dataclass
from urllib.parse import urlsplit
import http.client
import ssl
import hmac
import hashlib
import base64
from .connection_profile import normalize_origin
from .rest_transport import strict_object

MAX_METADATA=1024*1024

def endpoint(value,approved_origins):
    if not isinstance(value,str) or not 0<len(value)<=2048 or any(c.isspace() or ord(c)<32 for c in value):
        raise ValueError("Invalid OIDC endpoint")
    u=urlsplit(value)
    if u.scheme!="https" or not u.hostname or u.username is not None or u.password is not None or u.fragment or u.query or "\\" in value or "%" in u.netloc or any(p in (".","..") for p in u.path.split("/")):
        raise ValueError("Invalid OIDC HTTPS endpoint")
    origin=normalize_origin("https://"+u.netloc)
    if origin not in approved_origins:raise PermissionError("OIDC origin not approved")
    return u

@dataclass(frozen=True)
class Discovery:
    issuer:str
    authorization_endpoint:str
    token_endpoint:str
    jwks_uri:str

def parse_discovery(issuer,raw,approved_origins):
    trusted=frozenset(normalize_origin(x) for x in approved_origins)
    endpoint(issuer,trusted)
    if not isinstance(raw,dict) or raw.get("issuer")!=issuer:
        raise PermissionError("OIDC issuer mismatch")
    for name,expected in (("response_types_supported","code"),("code_challenge_methods_supported","S256"),
                          ("id_token_signing_alg_values_supported","RS256"),("token_endpoint_auth_methods_supported","none")):
        values=raw.get(name)
        if not isinstance(values,list) or expected not in values:raise ValueError("Unsupported OIDC capability: "+name)
    fields=[raw.get(k) for k in ("authorization_endpoint","token_endpoint","jwks_uri")]
    for v in fields:endpoint(v,trusted)
    return Discovery(issuer,*fields)

def fetch_json(url,approved_origins):
    trusted=frozenset(normalize_origin(x) for x in approved_origins)
    u=endpoint(url,trusted)
    connection=None
    try:
        connection=http.client.HTTPSConnection(u.hostname,u.port or 443,context=ssl.create_default_context(),timeout=15)
        connection.request("GET",u.path or "/",headers={"Accept":"application/json","Accept-Encoding":"identity"})
        response=connection.getresponse()
        if response.status!=200 or response.getheader("Content-Encoding","identity").lower()!="identity" or response.getheader("Content-Type","").split(";",1)[0].strip().lower()!="application/json":
            raise ValueError("OIDC metadata response rejected")
        raw=response.read(MAX_METADATA+1)
        if len(raw)>MAX_METADATA:raise ValueError("OIDC metadata size limit")
        return strict_object(raw)
    except (OSError,http.client.HTTPException):
        raise PermissionError("OIDC metadata connection failed") from None
    finally:
        if connection:connection.close()

def discover(issuer,approved_origins):
    trusted=frozenset(normalize_origin(x) for x in approved_origins)
    endpoint(issuer,trusted)
    return parse_discovery(issuer,fetch_json(issuer.rstrip("/")+"/.well-known/openid-configuration",trusted),trusted)

def verify_id_token(token,*,issuer,client_id,nonce,jwks,access_token=None,refresh=False):
    """Validate login or refresh ID token with trusted, separately retrieved JWKS.
    RS256 only, strict exact issuer, audience, nonce and azp. Never fetch token header URLs.
    """
    import jwt
    try:
        if not isinstance(token,str) or len(token)>16384 or not isinstance(nonce,str) or not nonce or not isinstance(client_id,str) or not client_id:
            raise ValueError("Invalid ID token input")
        header=jwt.get_unverified_header(token)
        kid=header.get("kid")
        if header.get("alg")!="RS256" or not isinstance(kid,str) or not 0<len(kid)<=256 or any(k in header for k in ("jku","x5u","jwk","crit")):
            raise ValueError("Unsupported ID token header")
        keys=jwks.get("keys") if isinstance(jwks,dict) else None
        if not isinstance(keys,list) or not 0<len(keys)<=64:raise ValueError("Invalid JWKS")
        matches=[k for k in keys if isinstance(k,dict) and k.get("kid")==kid]
        if len(matches)!=1:raise ValueError("Unknown or duplicate signing key")
        k=matches[0]
        if k.get("kty")!="RSA" or k.get("alg","RS256")!="RS256" or k.get("use","sig")!="sig" or ("key_ops" in k and "verify" not in k["key_ops"]):
            raise ValueError("Signing key not approved")
        key=jwt.PyJWK.from_dict(k,algorithm="RS256").key
        if key.key_size<2048:raise ValueError("RSA key too small")
        claims=jwt.decode(token,key,algorithms=["RS256"],audience=client_id,issuer=issuer,
                          options={"require":["iss","sub","aud","exp","iat"]+([] if refresh else ["nonce"])},leeway=30)
        if claims["iss"]!=issuer or not isinstance(claims["sub"],str) or not claims["sub"]:
            raise ValueError("ID token identity mismatch")
        # On refresh the ID token may omit nonce; if present it must match.
        if not refresh or "nonce" in claims:
            if not isinstance(claims.get("nonce"),str) or not hmac.compare_digest(claims["nonce"].encode(),nonce.encode()):
                raise ValueError("ID token nonce mismatch")
        aud=claims["aud"]
        if (isinstance(aud,list) and len(aud)>1 and claims.get("azp")!=client_id) or ("azp" in claims and claims["azp"]!=client_id):
            raise ValueError("ID token authorised party mismatch")
        if "at_hash" in claims:
            if not isinstance(access_token,str):raise ValueError("Access token hash not verifiable")
            expected=base64.urlsafe_b64encode(hashlib.sha256(access_token.encode("ascii")).digest()[:16]).rstrip(b"=").decode("ascii")
            if not isinstance(claims["at_hash"],str) or not hmac.compare_digest(claims["at_hash"],expected):
                raise ValueError("Access token hash mismatch")
        return claims["sub"]
    except Exception:
        raise PermissionError("OIDC ID token validation failed") from None
