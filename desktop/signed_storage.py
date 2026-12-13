"""Separate signed HTTPS storage channel. No API bearer or storage credentials."""
from __future__ import annotations

import hashlib
import http.client
import os
from pathlib import Path
import re
import ssl
import tempfile
from urllib.parse import urlsplit

from .connection_profile import normalize_origin

MAX_BYTES = 512*1024*1024
CHUNK = 1024*1024


def signed_target(url, approved_origins):
    if not isinstance(url,str) or len(url)>16384 or not url.isascii() or any(c.isspace() or ord(c)<32 for c in url) or "#" in url or "\\" in url:
        raise ValueError("Invalid signed HTTPS target")
    u = urlsplit(url)
    if u.scheme!="https" or not u.netloc or u.username is not None or u.password is not None or not u.path.startswith("/"):
        raise ValueError("Invalid signed HTTPS target")
    origin = normalize_origin("https://"+u.netloc)
    if origin not in {normalize_origin(o) for o in approved_origins}:
        raise PermissionError("Storage origin is not approved")
    return u, u.path + ("?"+u.query if u.query else "")


def expected_integrity(size,sha):
    if type(size) is not int or not 0<size<=MAX_BYTES or not isinstance(sha,str) or not re.fullmatch("[0-9a-f]{64}",sha):
        raise ValueError("Invalid expected storage size or digest")


class SignedStorage:
    def __init__(self,profile,approved_origins,*,timeout=15):
        if profile.mode!="LIVE":
            raise ValueError("MOCK: network storage forbidden")
        self.origins = frozenset(normalize_origin(o) for o in approved_origins)
        if not self.origins or type(timeout) not in (int,float) or not 0<timeout<=60:
            raise ValueError("Explicit storage origins and bounded timeout required")
        self.timeout=timeout

    def _connect(self,u):
        return http.client.HTTPSConnection(u.hostname,u.port or 443,
                 context=ssl.create_default_context(),timeout=self.timeout)

    def download(self,url,destination,size,sha,*,checkpoint=lambda:None):
        """Publish only verified bytes to a NEW destination; no redirects or Range."""
        expected_integrity(size,sha)
        u,target=signed_target(url,self.origins)
        destination=Path(destination)
        if destination.exists():
            raise FileExistsError("Destination already exists")
        connection=None
        fd,temp=tempfile.mkstemp(prefix=".download-",dir=destination.parent)
        try:
            with os.fdopen(fd,"wb") as out:
                checkpoint()
                connection=self._connect(u)
                connection.request("GET",target,headers={"Accept-Encoding":"identity"})
                response=connection.getresponse()
                if response.status!=200:
                    raise ValueError("Storage download rejected: HTTP "+str(response.status))
                if response.getheader("Content-Encoding","identity").lower()!="identity":
                    raise ValueError("Unexpected storage encoding")
                length=response.getheader("Content-Length")
                if length is not None and (not length.isdecimal() or int(length)!=size):
                    raise ValueError("Storage size mismatch")
                digest=hashlib.sha256()
                received=0
                while True:
                    checkpoint()
                    chunk=response.read(min(CHUNK,size-received+1))
                    if not chunk: break
                    received+=len(chunk)
                    if received>size: raise ValueError("Storage size mismatch")
                    out.write(chunk)
                    digest.update(chunk)
                if received!=size or digest.hexdigest()!=sha:
                    raise ValueError("Storage integrity mismatch")
                out.flush()
                os.fsync(out.fileno())
            checkpoint()
            # Same filesystem hard link: exclusive publication, never overwrite.
            os.link(temp,destination)
            return {"sizeBytes":received,"sha256":sha}
        except (OSError,http.client.HTTPException):
            raise RuntimeError("Storage I/O or TLS failure") from None
        finally:
            if connection is not None: connection.close()
            Path(temp).unlink(missing_ok=True)
