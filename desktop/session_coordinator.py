"""Session lifecycle foundation for an externally VERIFIED OIDC provider.
Not an OAuth/OIDC implementation. No raw JWT decoding or implicit login.
"""
from dataclasses import dataclass,field
from threading import RLock
import time
from .rest_transport import TOKEN

@dataclass(frozen=True)
class VerifiedGrant:
    issuer:str
    subject:str
    access_token:str=field(repr=False)
    refresh_token:str|None=field(repr=False)
    expires_at:float

class SessionCoordinator:
    """Inject a maintained OIDC verifier/exchanger; grant must already be verified.
    Memory only: secure persistent keychain and browser/loopback are separate gates.
    """
    def __init__(self,issuer,refresh_verified,*,clock=time.monotonic,skew=30):
        self.issuer,self.refresh_verified,self.clock,self.skew=issuer,refresh_verified,clock,skew
        self._grant=None
        self._lock=RLock()

    def _check(self,grant):
        import math
        if (not isinstance(grant,VerifiedGrant) or grant.issuer!=self.issuer or
            not isinstance(grant.subject,str) or not grant.subject or
            not isinstance(grant.access_token,str) or len(grant.access_token)>16384 or
            not TOKEN.fullmatch(grant.access_token) or
            (grant.refresh_token is not None and (not isinstance(grant.refresh_token,str) or not grant.refresh_token or len(grant.refresh_token)>16384)) or
            type(grant.expires_at) not in (int,float) or not math.isfinite(grant.expires_at) or
            grant.expires_at<=self.clock()+self.skew):
            raise PermissionError("Invalid verified session grant")

    def admit_verified(self,grant):
        with self._lock:
            self._check(grant)
            if self._grant is not None:raise PermissionError("Logout before changing session")
            self._grant=grant

    def access_token(self):
        with self._lock:
            grant=self._grant
            if grant is None:raise PermissionError("Authentication required")
            if grant.expires_at>self.clock()+self.skew:return grant.access_token
            self._grant=None
            if grant.refresh_token is None:raise PermissionError("Authentication required")
            try:
                renewed=self.refresh_verified(grant.refresh_token)
                self._check(renewed)
                if renewed.subject!=grant.subject:raise PermissionError("Session subject changed")
                self._grant=renewed
                return renewed.access_token
            except Exception:
                raise PermissionError("Session refresh failed; authenticate again") from None

    def logout(self):
        """Local logout only; no claim of remote revocation or IdP session logout."""
        with self._lock:self._grant=None
