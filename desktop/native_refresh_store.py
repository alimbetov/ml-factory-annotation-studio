"""Opt-in native OS credential store; no file or environment fallback.
Not wired into SessionCoordinator until native and OIDC acceptance.
"""
import hashlib
import json
import sys

SERVICE="MLFactory.AnnotationStudio.Refresh.v1"

def account_key(issuer,client_id,subject):
    if any(not isinstance(v,str) or not 0<len(v)<=2048 for v in (issuer,client_id,subject)):
        raise ValueError("Invalid credential identity")
    return hashlib.sha256(json.dumps([issuer,client_id,subject],ensure_ascii=True,separators=(",",":")).encode()).hexdigest()

class NativeRefreshStore:
    def __init__(self):
        try:
            if sys.platform=="darwin":
                from keyring.backends.macOS import Keyring
                backend=Keyring()
            elif sys.platform=="win32":
                from keyring.backends.Windows import WinVaultKeyring
                backend=WinVaultKeyring()
            else:raise PermissionError("Native credential store unsupported")
            if backend.priority<=0:raise PermissionError("Native credential store unavailable")
            self._backend=backend
        except Exception:
            raise PermissionError("Native credential store unavailable") from None

    def save(self,issuer,client_id,subject,refresh_token):
        if not isinstance(refresh_token,str) or not 0<len(refresh_token)<=16384:
            raise ValueError("Invalid refresh token")
        account=account_key(issuer,client_id,subject)
        try:self._backend.set_password(SERVICE,account,refresh_token)
        except Exception:raise PermissionError("Credential write failed") from None

    def load(self,issuer,client_id,subject):
        account=account_key(issuer,client_id,subject)
        try:
            value=self._backend.get_password(SERVICE,account)
            if value is not None and (not isinstance(value,str) or not 0<len(value)<=16384):
                raise ValueError("Invalid stored credential")
            return value
        except Exception:raise PermissionError("Credential read failed") from None

    def delete(self,issuer,client_id,subject):
        account=account_key(issuer,client_id,subject)
        try:
            if self._backend.get_password(SERVICE,account) is not None:
                self._backend.delete_password(SERVICE,account)
        except Exception:raise PermissionError("Credential deletion failed") from None
