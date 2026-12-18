"""Content-addressed storage primitive; not yet the active Studio BLOB backend."""
from __future__ import annotations

import ctypes
import errno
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


def _publish_no_replace(source, target):
    """Same-volume exclusive rename; never fall back to replace or hard links.

    The two-name crash window of link/unlink is absent. Unsupported OS/FS
    must fail closed. This is atomic namespace publication, not power-loss
    durability or business commitment.
    """
    if os.name == "nt":
        # Python uses a non-replacing rename on Windows.
        os.rename(source,target)
        return
    libc=ctypes.CDLL(None,use_errno=True)
    src,dst=os.fsencode(source),os.fsencode(target)
    if sys.platform=="linux":
        fn=getattr(libc,"renameat2",None)
        if fn is None:raise OSError(errno.ENOTSUP,"Exclusive rename unavailable")
        fn.argtypes=[ctypes.c_int,ctypes.c_char_p,ctypes.c_int,ctypes.c_char_p,ctypes.c_uint]
        fn.restype=ctypes.c_int
        # AT_FDCWD=-100, RENAME_NOREPLACE=1 (Linux UAPI).
        result=fn(-100,src,-100,dst,1)
    elif sys.platform=="darwin":
        fn=getattr(libc,"renamex_np",None)
        if fn is None:raise OSError(errno.ENOTSUP,"Exclusive rename unavailable")
        fn.argtypes=[ctypes.c_char_p,ctypes.c_char_p,ctypes.c_uint]
        fn.restype=ctypes.c_int
        # RENAME_EXCL=0x00000004 (Darwin sys/stdio.h).
        result=fn(src,dst,0x00000004)
    else:
        raise OSError(errno.ENOTSUP,"Exclusive rename unavailable")
    if result!=0:
        error=ctypes.get_errno()
        raise OSError(error,os.strerror(error),os.fspath(target))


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
                      sink=None,progress=lambda _:None,resolve_path=None):
        if type(max_bytes) is not int or not 0<max_bytes<=MAX_OBJECT_BYTES:
            raise ValueError("Invalid content read budget")
        if expected_size is not None and (type(expected_size) is not int or not 0<=expected_size<=max_bytes):
            raise ValueError("Invalid expected content size")
        resolve=resolve_path if resolve_path is not None else lambda: self.path_for(sha)
        path=resolve()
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
                    _identity(resolve().stat(follow_symlinks=False))!=_identity(before) or
                    (os.name!="nt" and opened!=_identity(before)) or
                    (os.name=="nt" and _path_handle_identity(resolve(),flags)!=(opened,opened_size))):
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
            after=resolve().stat(follow_symlinks=False)
            if (size!=before.st_size or final_size!=opened_size or final!=opened or
                    after.st_nlink!=1 or not stat.S_ISREG(after.st_mode) or
                    _identity(after)!=_identity(before) or
                    (os.name=="nt" and _path_handle_identity(resolve(),flags)!=(opened,opened_size))):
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

    def _finish_object(self, sha, size, max_bytes, checkpoint=lambda:None):
        """Finish initial publication or a retry; verify after directory sync.

        A published object survives a failed sync/verification. No rollback or
        automatic deletion of potentially referenced bytes is implied.
        """
        path=self.path_for(sha)
        self._sync_directory(path.parent)
        self._sync_directory(self.root)
        self.verify(sha,expected_size=size,max_bytes=max_bytes,checkpoint=checkpoint)

    def finish_existing(self, sha, size, *, checkpoint=lambda:None):
        """Durably finish an existing immutable object without rewriting it."""
        checkpoint()
        self._finish_object(sha,size,MAX_OBJECT_BYTES,checkpoint)
        checkpoint()

    def _publish_object(self, temporary, sha, size, max_bytes, checkpoint):
        # Both legacy and streaming callers share the same no-replace boundary.
        # The outer workspace/authority business lock remains required.
        lock_path=self.root/".stream-publication.lock"
        if lock_path.is_symlink() or getattr(lock_path,"is_junction",lambda:False)():
            raise ValueError("Invalid content publication lock")
        with FileLock(str(lock_path),timeout=0):
            checkpoint()
            path=self.path_for(sha)
            path.parent.mkdir(parents=True,exist_ok=True)
            self._sync_directory(self.root)
            self._verify_staged(temporary,sha,size,max_bytes,checkpoint)
            checkpoint()
            if not path.exists():
                try:
                    _publish_no_replace(temporary,path)
                except FileExistsError:
                    # A competing publisher may have won; never replace it.
                    pass
            # Covers new objects, duplicates, EEXIST and interrupted rename retry.
            self._finish_object(sha,size,max_bytes,checkpoint)
        return sha,size

    def put(self, data: bytes, *, on_written=lambda: None) -> str:
        """Legacy bytes API; same exclusive publication contract as put_stream."""
        if len(data)>MAX_OBJECT_BYTES:raise ValueError("Content object exceeds budget")
        sha=hashlib.sha256(data).hexdigest()
        path=self.path_for(sha)
        if path.exists():
            # Preserve existing no-on_written behavior for an existing object.
            self._finish_object(sha,len(data),MAX_OBJECT_BYTES)
            return sha
        # Preserve the existing legacy scratch contract used by Retention.
        # Stream staging remains separate and must not become purge-eligible.
        path.parent.mkdir(parents=True,exist_ok=True)
        path=self.path_for(sha)
        fd,temporary=tempfile.mkstemp(prefix=".pending-",dir=path.parent)
        try:
            with os.fdopen(fd,"wb") as stream:
                if stream.write(data)!=len(data):raise OSError("Short content write")
                stream.flush();os.fsync(stream.fileno())
            on_written()
            self._publish_object(temporary,sha,len(data),MAX_OBJECT_BYTES,lambda:None)
            return sha
        finally:
            Path(temporary).unlink(missing_ok=True)


    def _verify_staged(self, path, sha, size, max_bytes, checkpoint):
        path=Path(path)
        def resolve():
            if any(p.is_symlink() or getattr(p,"is_junction",lambda:False)()
                   for p in (path.parent,path)):
                raise ValueError("Symbolic link in staged content")
            return path
        return self._checked_read(sha,max_bytes=max_bytes,expected_size=size,
                                  collect=False,checkpoint=checkpoint,
                                  resolve_path=resolve)

    def put_stream(self, source, *, expected_sha=None, expected_size=None,
                   max_bytes=MAX_OBJECT_BYTES, checkpoint=lambda:None,
                   progress=lambda _:None, on_written=lambda:None, legacy_mirror_scratch=False):
        """Experimental R3 primitive: stage, verify, then publish immutable bytes.

        Caller must own the existing workspace/authority business write boundary.
        Both writer APIs share the exclusive publication helper. No business commit is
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
        if legacy_mirror_scratch:
            if expected_sha is None:
                raise ValueError("Legacy mirror scratch requires expected SHA-256")
            staging_parent=self.path_for(expected_sha).parent
            staging_parent.mkdir(parents=True,exist_ok=True)
            fd,temporary=tempfile.mkstemp(prefix=".pending-",dir=staging_parent)
        else:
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
            on_written()
            return self._publish_object(temporary,sha,size,max_bytes,checkpoint)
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
            # Verify staged bytes and exclusive handle identity before exposure.
            self._verify_staged(temporary,sha,size,max_bytes,checkpoint)
            checkpoint()
            _publish_no_replace(temporary,target)
            self._sync_directory(target.parent)
            # Do not report success for a changed published destination. No
            # cancellation or automatic removal after the publication boundary.
            self._verify_staged(target,sha,size,max_bytes,lambda:None)
            return size
        finally:
            Path(temporary).unlink(missing_ok=True)
