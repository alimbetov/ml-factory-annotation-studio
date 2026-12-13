import json
import time
import pytest
from desktop.oidc_foundation import parse_discovery,verify_id_token
from desktop.native_refresh_store import account_key,NativeRefreshStore

ISSUER="https://id.example.invalid/realms/ml"
ORIGIN="https://id.example.invalid"
DOC={"issuer":ISSUER,"authorization_endpoint":ISSUER+"/auth","token_endpoint":ISSUER+"/token",
     "jwks_uri":ISSUER+"/keys","response_types_supported":["code"],"code_challenge_methods_supported":["S256"],
     "id_token_signing_alg_values_supported":["RS256"],"token_endpoint_auth_methods_supported":["none"]}

def test_discovery_exact_and_no_untrusted_endpoint():
    assert parse_discovery(ISSUER,DOC,[ORIGIN]).jwks_uri==DOC["jwks_uri"]
    with pytest.raises(PermissionError):parse_discovery(ISSUER,dict(DOC,issuer=ISSUER+"/"),[ORIGIN])
    with pytest.raises(PermissionError):parse_discovery(ISSUER,dict(DOC,jwks_uri="https://other.invalid/keys"),[ORIGIN])
    with pytest.raises(ValueError):parse_discovery(ISSUER,dict(DOC,code_challenge_methods_supported=["plain"]),[ORIGIN])

def test_actual_rs256_signature_and_claims():
    jwt=pytest.importorskip("jwt")
    rsa=pytest.importorskip("cryptography.hazmat.primitives.asymmetric.rsa")
    key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    jwk=json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    jwk.update(kid="fixture",use="sig",alg="RS256")
    jwks={"keys":[jwk]}
    now=int(time.time())
    claims={"iss":ISSUER,"sub":"user","aud":"desktop","nonce":"nonce","iat":now,"exp":now+120}
    def sign(value=claims,private=key):return jwt.encode(value,private,algorithm="RS256",headers={"kid":"fixture"})
    def verify(token,keys=jwks):return verify_id_token(token,issuer=ISSUER,client_id="desktop",nonce="nonce",jwks=keys)
    assert verify(sign())=="user"
    for change in ({"nonce":"wrong"},{"iss":ISSUER+"/"},{"aud":"other"},{"exp":now-120},{"aud":["desktop","other"]},{"azp":"other"}):
        with pytest.raises(PermissionError):verify(sign(dict(claims,**change)))
    with pytest.raises(PermissionError):verify(sign(private=rsa.generate_private_key(public_exponent=65537,key_size=2048)))
    with pytest.raises(PermissionError):verify(sign(),{"keys":[jwk,jwk]})

def test_keychain_scope_and_no_platform_fallback(monkeypatch):
    assert account_key(ISSUER,"desktop","one")!=account_key(ISSUER,"desktop","two")
    assert account_key(ISSUER,"desktop","one")!=account_key(ISSUER+"/other","desktop","one")
    monkeypatch.setattr("desktop.native_refresh_store.sys.platform","linux")
    with pytest.raises(PermissionError):NativeRefreshStore()
