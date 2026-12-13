"""Content-addressed storage primitive; not yet the active Studio BLOB backend."""
from __future__ import annotations

import hashlib
import os
import re
import stat
import tempfile
from pathlib import Path


MAX_OBJECT_BYTES=256*1024*1024
CHUNK=1024*1024

def _identity(info):
    return (info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns,info.st_ctime_ns)

class ContentStore:
    def __init__(self, root: Path):
        root=Path(root)
        if root.is_symlink() or getattr(root,"is_junction",lambda:False)():
            raise ValueError("Symbolic link in content store root")
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def path_for(self, sha: str) -> Path:
        if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha):
            raise ValueError("Invalid SHA-256")
        parent = self.root / sha[:2]
        path = parent / sha
        if any(p.is_symlink() or getattr(p,"is_junction",lambda:False)() for p in (self.root,parent,path)):
            raise ValueError("Symbolic link in content store")
        return path

    def _checked_read(self,sha,*,max_bytes,expected_size,collect,checkpoint):
        if type(max_bytes) is not int or not 0<max_bytes<=MAX_OBJECT_BYTES:
            raise ValueError("Invalid content read budget")
        if expected_size is not None and (type(expected_size) is not int or not 0<=expected_size<=max_bytes):
            raise ValueError("Invalid expected content size")
        path=self.path_for(sha)
        before=path.stat(follow_symlinks=False)
        if not stat.S_ISREG(before.st_mode) or before.st_nlink!=1:
            raise ValueError("Not an exclusive regular content object")
        if before.st_size>max_bytes:
            raise ValueError("Content size budget exceeded")
        if expected_size is not None and before.st_size!=expected_size:
            # Reject before allocation; preserve corruption diagnostic contract.
            raise ValueError("Content checksum verification failed: size mismatch")
        flags=os.O_RDONLY|getattr(os,"O_BINARY",0)|getattr(os,"O_NONBLOCK",0)|getattr(os,"O_NOFOLLOW",0)
        fd=os.open(path,flags)
        with os.fdopen(fd,"rb") as stream:
            opened=os.fstat(stream.fileno())
            if not stat.S_ISREG(opened.st_mode) or opened.st_nlink!=1 or _identity(opened)!=_identity(before):
                raise ValueError("Content object changed")
            checkpoint()
            checksum=hashlib.sha256()
            if collect:
                # Allocation bounded by prechecked file size plus one byte.
                data=stream.read(before.st_size+1)
                size=len(data);checksum.update(data)
                checkpoint()
            else:
                data=None;size=0
                while size<before.st_size:
                    checkpoint()
                    chunk=stream.read(min(CHUNK,before.st_size-size))
                    if not chunk:break
                    checksum.update(chunk);size+=len(chunk)
                if stream.read(1):raise ValueError("Content object grew")
            final=os.fstat(stream.fileno())
            after=self.path_for(sha).stat(follow_symlinks=False)
            if size!=before.st_size or _identity(final)!=_identity(before) or _identity(after)!=_identity(before):
                raise ValueError("Content object changed")
            if checksum.hexdigest()!=sha:raise ValueError("Content checksum mismatch")
        return data if collect else size

    def read(self,sha: str,*,max_bytes=MAX_OBJECT_BYTES,expected_size=None,checkpoint=lambda:None) -> bytes:
        return self._checked_read(sha,max_bytes=max_bytes,expected_size=expected_size,collect=True,checkpoint=checkpoint)

    def verify(self,sha: str,*,max_bytes=MAX_OBJECT_BYTES,expected_size=None,checkpoint=lambda:None) -> int:
        return self._checked_read(sha,max_bytes=max_bytes,expected_size=expected_size,collect=False,checkpoint=checkpoint)

    @staticmethod
    def _sync_directory(path: Path):
        if os.name == "posix":
            fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
            try:
                os.fsync(fd)
            finally:
                os.close(fd)

    def put(self, data: bytes, *, on_written=lambda: None) -> str:
        if len(data)>MAX_OBJECT_BYTES:raise ValueError("Content object exceeds budget")
        sha = hashlib.sha256(data).hexdigest()
        path = self.path_for(sha)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._sync_directory(self.root)
        if path.exists():
            self.verify(sha,expected_size=len(data))
            return sha
        fd, temporary = tempfile.mkstemp(prefix=".pending-", dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            on_written()
            # Concurrent trusted writers may publish identical bytes. No different
            # payload can use this name through this API.
            os.replace(temporary, path)
            self._sync_directory(path.parent)
            self.verify(sha,expected_size=len(data))
            return sha
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
