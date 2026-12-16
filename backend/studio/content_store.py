"""Content-addressed storage primitive; not yet the active Studio BLOB backend."""
from __future__ import annotations

import hashlib
import os
import re
import stat
import sys
import tempfile
from pathlib import Path

from filelock import FileLock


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

    def _checked_read(self,sha,*,max_bytes,expected_size,collect,checkpoint,
                      sink=None,progress=lambda _:None):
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
                    if sink is not None:
                        if sink.write(chunk)!=len(chunk):raise OSError("Short content write")
                        progress(size)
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


    def put_stream(self, source, *, expected_sha=None, expected_size=None,
                   max_bytes=MAX_OBJECT_BYTES, checkpoint=lambda:None,
                   progress=lambda _:None):
        """Experimental R3 primitive: stage, verify, then publish immutable bytes.

        Caller must own the existing workspace/authority write boundary and must
        not mix legacy put() writers with this candidate. No business commit is
        implied. Progress is cumulative staged bytes, not committed objects.
        Only blocking binary streams are supported. No limit increase.
        """
        if type(max_bytes) is not int or not 0<max_bytes<=MAX_OBJECT_BYTES:
            raise ValueError("Invalid content write budget")
        if expected_size is not None and (type(expected_size) is not int or
                                           not 0<expected_size<=max_bytes):
            raise ValueError("Invalid expected content size")
        if expected_sha is not None:
            self.path_for(expected_sha)
        checkpoint()
        fd,temporary=tempfile.mkstemp(prefix=".stream-pending-",dir=self.root)
        try:
            checksum=hashlib.sha256();size=0
            limit=expected_size if expected_size is not None else max_bytes
            with os.fdopen(fd,"wb") as target:
                while True:
                    checkpoint()
                    requested=min(CHUNK,limit-size+1)
                    chunk=source.read(requested)
                    if not isinstance(chunk,bytes) or len(chunk)>requested:
                        raise ValueError("Invalid binary stream read")
                    if not chunk:break
                    size+=len(chunk)
                    if size>limit:raise ValueError("Content size budget exceeded")
                    if target.write(chunk)!=len(chunk):raise OSError("Short content write")
                    checksum.update(chunk)
                    progress(size)
                if size==0 or (expected_size is not None and size!=expected_size):
                    raise ValueError("Content size mismatch")
                sha=checksum.hexdigest()
                if expected_sha is not None and sha!=expected_sha:
                    raise ValueError("Content checksum mismatch")
                target.flush();os.fsync(target.fileno())
            checkpoint()
            # Reuse the installed cross-platform lock implementation. Candidate
            # writers serialize only publication, never long stream reads.
            lock_path=self.root/".stream-publication.lock"
            if lock_path.is_symlink() or getattr(lock_path,"is_junction",lambda:False)():
                raise ValueError("Invalid content publication lock")
            with FileLock(str(lock_path),timeout=0):
                checkpoint()
                path=self.path_for(sha)
                path.parent.mkdir(parents=True,exist_ok=True)
                self._sync_directory(self.root)
                if path.exists():
                    self.verify(sha,expected_size=size,max_bytes=max_bytes,checkpoint=checkpoint)
                    return sha,size
                # Atomic create-if-absent, never replace existing content.
                # Hard-link unsupported filesystems fail closed. A crash between
                # link/unlink can leave two links: verify rejects until recovery.
                # ST.R5 must qualify that recovery before operational admission.
                try:
                    os.link(temporary,path)
                except FileExistsError:
                    self.verify(sha,expected_size=size,max_bytes=max_bytes,checkpoint=checkpoint)
                    return sha,size
                os.unlink(temporary)
                self._sync_directory(path.parent)
                self._sync_directory(self.root)
                # Publication boundary: finish verification, do not claim rollback
                # if cancellation or a durability error occurs after publication.
                self.verify(sha,expected_size=size,max_bytes=max_bytes)
                return sha,size
        finally:
            Path(temporary).unlink(missing_ok=True)

    def copy_verified(self, sha, destination, *, expected_size=None,
                      max_bytes=MAX_OBJECT_BYTES, checkpoint=lambda:None,
                      progress=lambda _:None):
        """Copy into a caller-owned new staging/output path, only publish after verify.

        No overwrite. The caller controls business authorization and destination
        scope; this primitive is not an external export/path admission API.
        No file may be created inside the CAS itself via this method.
        """
        self.path_for(sha)
        requested=Path(destination).absolute()
        if any(p.is_symlink() or getattr(p,"is_junction",lambda:False)()
               for p in (requested,*requested.parents)
               if not (sys.platform=="darwin" and p in (Path("/tmp"),Path("/var"))
                       and p.resolve()==Path("/private"+str(p)))):
            raise ValueError("Symbolic link in copy destination")
        target=requested.resolve()
        if target==self.root or self.root in target.parents:
            raise ValueError("Cannot copy into content store")
        if target.exists():raise FileExistsError("Copy destination already exists")
        if not target.parent.is_dir():raise ValueError("Copy directory missing")
        checkpoint()
        fd,temporary=tempfile.mkstemp(prefix=".verified-copy-",dir=target.parent)
        try:
            with os.fdopen(fd,"wb") as output:
                size=self._checked_read(sha,max_bytes=max_bytes,expected_size=expected_size,
                                        collect=False,checkpoint=checkpoint,
                                        sink=output,progress=progress)
                output.flush();os.fsync(output.fileno())
            # Independently verify the staged output before exposing its name.
            checksum=hashlib.sha256();copied=0
            with open(temporary,"rb") as staged:
                while True:
                    checkpoint()
                    chunk=staged.read(min(CHUNK,size-copied+1))
                    if not chunk:break
                    copied+=len(chunk)
                    if copied>size:raise ValueError("Staged copy grew")
                    checksum.update(chunk)
            if copied!=size or checksum.hexdigest()!=sha:
                raise ValueError("Staged copy checksum mismatch")
            checkpoint()
            os.link(temporary,target)
            os.unlink(temporary)
            self._sync_directory(target.parent)
            return size
        finally:
            Path(temporary).unlink(missing_ok=True)
