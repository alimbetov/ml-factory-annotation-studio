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

def _handle_identity(fd):
    if os.name != "nt":
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1:
            raise ValueError("Not an exclusive regular content object")
        return _identity(info),info.st_size

    # Python 3.12 Windows fstat does not reliably expose the inode, device
    # and link count. Use the actual OS handle, not weakened stat equality.
    import ctypes
    import msvcrt
    from ctypes import wintypes

    class HandleInfo(ctypes.Structure):
        _fields_=[("attributes",wintypes.DWORD),("created",wintypes.FILETIME),
                  ("accessed",wintypes.FILETIME),("written",wintypes.FILETIME),
                  ("volume",wintypes.DWORD),("size_high",wintypes.DWORD),
                  ("size_low",wintypes.DWORD),("links",wintypes.DWORD),
                  ("index_high",wintypes.DWORD),("index_low",wintypes.DWORD)]

    kernel=ctypes.WinDLL("kernel32",use_last_error=True)
    get_info=kernel.GetFileInformationByHandle
    get_info.argtypes=(wintypes.HANDLE,ctypes.POINTER(HandleInfo))
    get_info.restype=wintypes.BOOL
    get_type=kernel.GetFileType
    get_type.argtypes=(wintypes.HANDLE,)
    get_type.restype=wintypes.DWORD
    handle=msvcrt.get_osfhandle(fd)
    info=HandleInfo()
    if get_type(handle)!=1 or not get_info(handle,ctypes.byref(info)):
        raise ValueError("Cannot verify regular content handle")
    # Directory, reparse point, device; retain exclusive-link requirement.
    if info.attributes & (0x10|0x400|0x40) or info.links!=1:
        raise ValueError("Not an exclusive regular content object")
    size=(info.size_high<<32)|info.size_low
    index=(info.index_high<<32)|info.index_low
    if not index:
        raise ValueError("Cannot verify content file identity")
    def ticks(value):
        return (value.dwHighDateTime<<32)|value.dwLowDateTime
    return (info.volume,index,size,ticks(info.written),ticks(info.created)),size


def _path_handle_identity(path,flags):
    fd=os.open(path,flags)
    try:
        return _handle_identity(fd)
    finally:
        os.close(fd)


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
            opened,opened_size=_handle_identity(stream.fileno())
            if (opened_size!=before.st_size or
                    _identity(self.path_for(sha).stat(follow_symlinks=False))!=_identity(before) or
                    (os.name!="nt" and opened!=_identity(before)) or
                    (os.name=="nt" and _path_handle_identity(self.path_for(sha),flags)!=(opened,opened_size))):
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
            final,final_size=_handle_identity(stream.fileno())
            after=self.path_for(sha).stat(follow_symlinks=False)
            if (size!=before.st_size or final_size!=opened_size or final!=opened or
                    after.st_nlink!=1 or not stat.S_ISREG(after.st_mode) or
                    _identity(after)!=_identity(before) or
                    (os.name=="nt" and _path_handle_identity(self.path_for(sha),flags)!=(opened,opened_size))):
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
