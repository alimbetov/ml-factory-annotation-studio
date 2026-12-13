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


    def upload(self,url,source,size,sha,content_type,*,checkpoint=lambda:None):
        """Bounded single PUT of a verified snapshot. Not a server commit/receipt.

        Caller supplies exact authorised content type. Multipart and extra signed
        headers are not supported until the storage contract is agreed.
        """
        expected_integrity(size,sha)
        if content_type not in ("image/png","image/jpeg","video/mp4","video/quicktime",
                                "video/x-msvideo","application/zip","application/json","application/octet-stream"):
            raise ValueError("Unsupported signed upload content type")
        u,target=signed_target(url,self.origins)
        connection=None
        sent=False
        try:
            with tempfile.TemporaryFile(mode="w+b") as snapshot:
                digest=hashlib.sha256()
                copied=0
                with Path(source).open("rb") as inp:
                    while True:
                        checkpoint()
                        chunk=inp.read(min(CHUNK,size-copied+1))
                        if not chunk: break
                        copied+=len(chunk)
                        if copied>size: raise ValueError("Upload size mismatch")
                        digest.update(chunk)
                        snapshot.write(chunk)
                if copied!=size or digest.hexdigest()!=sha:
                    raise ValueError("Upload integrity mismatch")
                snapshot.seek(0)
                checkpoint()
                connection=self._connect(u)
                connection.putrequest("PUT",target,skip_accept_encoding=True)
                connection.putheader("Content-Type",content_type)
                connection.putheader("Content-Length",str(size))
                sent=True
                connection.endheaders()
                while True:
                    checkpoint()
                    chunk=snapshot.read(CHUNK)
                    if not chunk: break
                    connection.send(chunk)
                response=connection.getresponse()
                if response.status not in (200,201,204):
                    raise RuntimeError("Storage PUT not confirmed; reconcile before retry (HTTP "+str(response.status)+")")
                return {"sizeBytes":size,"sha256":sha,"storageHttpStatus":response.status,
                        "serverCommitted":False}
        except Exception as exc:
            if sent:
                # Even cancellation after request start cannot prove remote rollback.
                raise RuntimeError("Storage PUT outcome unknown; reconcile before retry") from None
            if isinstance(exc,(OSError,http.client.HTTPException)):
                raise RuntimeError("Storage PUT not started: I/O or TLS failure") from None
            raise
        finally:
            if connection is not None: connection.close()
