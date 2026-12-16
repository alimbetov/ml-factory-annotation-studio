"""Isolated ST.R3 candidate tests, no Studio schema or CAS-primary admission."""
import errno
import hashlib
import io
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from filelock import Timeout

from backend.studio.content_store import CHUNK, ContentStore


class BoundedReader(io.BytesIO):
    def read(self,n=-1):
        assert 0<n<=CHUNK
        return super().read(n)


def test_stream_roundtrip_progress_and_no_overwrite(tmp_path):
    store=ContentStore(tmp_path/"objects")
    data=b"0123456789"*(CHUNK//5)+b"x"
    sha=hashlib.sha256(data).hexdigest()
    progress=[]
    assert store.put_stream(BoundedReader(data),expected_sha=sha,
                            expected_size=len(data),progress=progress.append)==(sha,len(data))
    assert progress==sorted(progress) and progress[-1]==len(data) and len(progress)>1
    assert store.verify(sha,expected_size=len(data))==len(data)
    identity=store.path_for(sha).stat()
    assert store.put_stream(BoundedReader(data))==(sha,len(data))
    assert store.path_for(sha).stat().st_ino==identity.st_ino
    assert store.path_for(sha).stat().st_mtime_ns==identity.st_mtime_ns
    output=tmp_path/"copy.bin";copied=[]
    assert store.copy_verified(sha,output,expected_size=len(data),progress=copied.append)==len(data)
    assert output.read_bytes()==data and copied==progress
    with pytest.raises(FileExistsError):
        store.copy_verified(sha,output)
    assert output.read_bytes()==data
    assert not list(store.root.glob(".stream-pending-*"))


@pytest.mark.parametrize("kwargs,data",[
    ({"max_bytes":3},b"abcd"),
    ({"expected_size":3},b"ab"),
    ({"expected_size":3},b"abcd"),
    ({"expected_sha":"0"*64},b"abc"),
    ({},b""),
    ({"max_bytes":True},b"a"),
    ({"expected_size":0},b"a"),
],ids=["max-size","short","long","wrong-sha","empty","bool-limit","zero-size"])
def test_reject_bad_stream_without_publication(tmp_path,kwargs,data):
    store=ContentStore(tmp_path/"objects")
    with pytest.raises(ValueError):
        store.put_stream(BoundedReader(data),**kwargs)
    assert not list(store.root.glob("*/*"))
    assert not list(store.root.glob(".stream-pending-*"))


def test_cancel_and_corruption_leave_no_new_destination(tmp_path):
    store=ContentStore(tmp_path/"objects")
    data=b"x"*(CHUNK+7)
    def cancel(_):
        raise RuntimeError("cancelled")
    with pytest.raises(RuntimeError,match="cancelled"):
        store.put_stream(BoundedReader(data),progress=cancel)
    assert not list(store.root.glob("*/*"))
    sha,size=store.put_stream(BoundedReader(data))
    with pytest.raises(RuntimeError,match="cancelled"):
        store.copy_verified(sha,tmp_path/"cancelled.bin",progress=cancel)
    assert not (tmp_path/"cancelled.bin").exists()
    assert not list(tmp_path.glob(".verified-copy-*"))
    store.path_for(sha).write_bytes(b"y"*size)
    with pytest.raises(ValueError,match="checksum"):
        store.copy_verified(sha,tmp_path/"bad.bin")
    with pytest.raises(ValueError,match="checksum"):
        store.put_stream(BoundedReader(data))
    assert not (tmp_path/"bad.bin").exists()
    assert store.path_for(sha).read_bytes()==b"y"*size


def test_concurrent_candidate_writers_retry_without_replacing(tmp_path):
    root=tmp_path/"objects"
    data=b"a"*CHUNK
    sha=hashlib.sha256(data).hexdigest()
    ready=Barrier(2)
    def writer():
        store=ContentStore(root)
        ready.wait(timeout=10)
        try:
            return store.put_stream(BoundedReader(data))
        except Timeout:
            # Busy is explicit; retry after both writers have exited.
            return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        a=pool.submit(writer);b=pool.submit(writer)
        results=[a.result(timeout=30),b.result(timeout=30)]
    assert (sha,len(data)) in results
    assert all(x is None or x==(sha,len(data)) for x in results)
    store=ContentStore(root)
    before=store.path_for(sha).stat()
    assert store.put_stream(BoundedReader(data))==(sha,len(data))
    assert store.path_for(sha).stat().st_mtime_ns==before.st_mtime_ns
    assert len(list(root.glob("*/*")))==1
    assert store.verify(sha)==len(data)


@pytest.mark.parametrize("dtype",["uint8","<u2","<i2"])
def test_native_npy_exact_byte_and_value_parity(tmp_path,dtype):
    import numpy as np
    values=np.array([0,1,127,255] if dtype=="uint8" else
                    [0,1,32768,65535] if dtype=="<u2" else
                    [-32768,-1024,0,32767],dtype=dtype).reshape(2,2,1)
    stream=io.BytesIO()
    np.lib.format.write_array(stream,values,version=(1,0),allow_pickle=False)
    raw=stream.getvalue()
    store=ContentStore(tmp_path/"objects")
    sha,size=store.put_stream(BoundedReader(raw))
    assert sha==hashlib.sha256(raw).hexdigest()
    path=tmp_path/"plane.npy"
    assert store.copy_verified(sha,path,expected_size=size)==len(raw)
    assert path.read_bytes()==raw
    restored=np.load(path,allow_pickle=False)
    assert restored.dtype==values.dtype and restored.shape==values.shape
    np.testing.assert_array_equal(restored,values)



def test_exclusive_rename_race_preserves_existing_file(tmp_path,monkeypatch):
    from backend.studio import content_store
    store=ContentStore(tmp_path/"objects")
    raw=b"expected immutable content"
    sha=hashlib.sha256(raw).hexdigest()
    actual=content_store._publish_no_replace
    def race(source,target):
        target.write_bytes(b"foreign content")
        actual(source,target)
    monkeypatch.setattr(content_store,"_publish_no_replace",race)
    with pytest.raises(ValueError,match="checksum"):
        store.put_stream(BoundedReader(raw))
    assert store.path_for(sha).read_bytes()==b"foreign content"
    assert not list(store.root.glob(".stream-pending-*"))


def test_legacy_double_link_fails_closed(tmp_path):
    store=ContentStore(tmp_path/"objects")
    raw=b"legacy candidate object"
    sha,size=store.put_stream(BoundedReader(raw))
    alias=store.root/".stream-pending-legacy"
    os.link(store.path_for(sha),alias)
    with pytest.raises(ValueError,match="exclusive"):
        store.verify(sha)
    with pytest.raises(ValueError,match="exclusive"):
        store.put_stream(BoundedReader(raw))
    assert alias.exists() and store.path_for(sha).exists()
    assert alias.read_bytes()==raw


@pytest.mark.parametrize("operation",["put","legacy","copy"])
@pytest.mark.parametrize("boundary",["before_rename","after_rename"])
def test_process_exit_at_exclusive_publication_boundary(tmp_path,operation,boundary):
    # Real child termination: no Python finally, no mock power-loss claim.
    root=tmp_path/"objects";target=tmp_path/"copied.bin"
    raw=b"process exit boundary"*65536
    sha=hashlib.sha256(raw).hexdigest()
    store=ContentStore(root)
    if operation=="copy":
        store.put_stream(BoundedReader(raw))
    child=r"""
import io,os,sys
from pathlib import Path
from backend.studio import content_store as c
root,target,operation,boundary,sha=sys.argv[1:]
store=c.ContentStore(Path(root))
publish=c._publish_no_replace
def interrupt(src,dst):
    if boundary=="before_rename":os._exit(73)
    publish(src,dst)
    os._exit(73)
c._publish_no_replace=interrupt
if operation=="put":
    store.put_stream(io.BytesIO(b"process exit boundary"*65536),expected_sha=sha)
elif operation=="legacy":
    store.put(b"process exit boundary"*65536)
else:
    store.copy_verified(sha,Path(target))
raise AssertionError("Missing crash boundary")
"""
    result=subprocess.run([sys.executable,"-c",child,str(root),str(target),
                           operation,boundary,sha],capture_output=True,timeout=60)
    assert result.returncode==73,result.stderr.decode(errors="replace")
    store=ContentStore(root)
    published=store.path_for(sha) if operation in ("put","legacy") else target
    if boundary=="before_rename":
        assert not published.exists()
        # Uncommitted staging survives real exit, not silently garbage collected.
        if operation=="legacy":
            pending=list(published.parent.glob(".pending-*"))
            assert not list(root.glob(".pending-*"))
        elif operation=="put":
            pending=list(root.glob(".stream-pending-*"))
        else:
            pending=list(tmp_path.glob(".verified-copy-*"))
        assert len(pending)==1 and pending[0].read_bytes()==raw
        if operation=="legacy":
            assert store.put(raw)==sha
        elif operation=="put":
            assert store.put_stream(BoundedReader(raw),expected_sha=sha)==(sha,len(raw))
        else:
            assert store.copy_verified(sha,target)==len(raw)
        assert pending[0].read_bytes()==raw  # retry never silently collects old scratch
    else:
        assert published.exists() and published.read_bytes()==raw
        assert published.stat().st_nlink==1
        before=published.stat()
        if operation=="legacy":
            assert store.put(raw)==sha
        elif operation=="put":
            assert store.put_stream(BoundedReader(raw),expected_sha=sha)==(sha,len(raw))
        else:
            with pytest.raises(FileExistsError):
                store.copy_verified(sha,target)
        assert published.stat().st_ino==before.st_ino
        assert published.stat().st_mtime_ns==before.st_mtime_ns
    assert published.read_bytes()==raw
    assert store.verify(sha)==len(raw)


def test_staged_tampering_refused_before_publish(tmp_path,monkeypatch):
    store=ContentStore(tmp_path/"objects")
    original=store._verify_staged
    def tamper(path,sha,size,max_bytes,checkpoint):
        from pathlib import Path
        Path(path).write_bytes(b"x"*size)
        return original(path,sha,size,max_bytes,checkpoint)
    monkeypatch.setattr(store,"_verify_staged",tamper)
    raw=b"abc"
    with pytest.raises(ValueError,match="checksum"):
        store.put_stream(BoundedReader(raw))
    assert not list(store.root.glob("*/*"))


def test_final_copy_detects_published_tamper(tmp_path,monkeypatch):
    from backend.studio import content_store as c
    store=ContentStore(tmp_path/"objects")
    sha,size=store.put_stream(BoundedReader(b"abc"))
    dest=tmp_path/"copy.bin"
    publish=c._publish_no_replace
    def tamper(src,dst):
        publish(src,dst)
        dst.write_bytes(b"xyz")
    monkeypatch.setattr(c,"_publish_no_replace",tamper)
    with pytest.raises(ValueError,match="checksum"):
        store.copy_verified(sha,dest,expected_size=size)
    assert dest.read_bytes()==b"xyz" # uncertain result: never remove blindly
    assert store.read(sha)==b"abc"


def test_copy_tamper_after_staging_verify(tmp_path,monkeypatch):
    from backend.studio import content_store as c
    store=ContentStore(tmp_path/"objects")
    sha,size=store.put_stream(BoundedReader(b"abc"))
    dest=tmp_path/"copy.bin"
    publish=c._publish_no_replace
    def tamper(src,dst):
        from pathlib import Path
        Path(src).write_bytes(b"xyz")
        publish(src,dst)
    monkeypatch.setattr(c,"_publish_no_replace",tamper)
    with pytest.raises(ValueError,match="checksum"):
        store.copy_verified(sha,dest,expected_size=size)
    assert store.read(sha)==b"abc"


@pytest.mark.parametrize("writer",["legacy","stream"])
def test_retry_finishes_directory_sync(tmp_path,monkeypatch,writer):
    store=ContentStore(tmp_path/"objects")
    raw=b"retry after rename";sha=hashlib.sha256(raw).hexdigest()
    path=store.path_for(sha)
    real=store._sync_directory
    def write():
        return store.put(raw) if writer=="legacy" else store.put_stream(BoundedReader(raw))[0]
    def fail(directory):
        if directory==path.parent and path.exists():
            raise OSError("directory sync interrupted")
        real(directory)
    monkeypatch.setattr(store,"_sync_directory",fail)
    with pytest.raises(OSError,match="interrupted"):
        write()
    assert path.read_bytes()==raw
    calls=[]
    def sync(directory):
        calls.append(directory)
        real(directory)
    monkeypatch.setattr(store,"_sync_directory",sync)
    before=path.stat()
    assert write()==sha
    assert path.parent in calls and store.root in calls
    assert path.stat().st_ino==before.st_ino
    assert store.verify(sha)==len(raw)


def test_legacy_callback_and_empty_contract(tmp_path):
    store=ContentStore(tmp_path/"objects")
    written=[]
    sha=store.put(b"",on_written=lambda:written.append("written"))
    assert sha==hashlib.sha256(b"").hexdigest() and store.read(sha)==b""
    assert store.put(b"",on_written=lambda:written.append("duplicate"))==sha
    assert written==["written"]


def test_mixed_writers_do_not_replace(tmp_path,monkeypatch):
    from backend.studio import content_store as c
    store=ContentStore(tmp_path/"objects")
    raw=b"shared payload"
    sha=hashlib.sha256(raw).hexdigest()
    # The legacy on_written hook runs before publication. Stream wins there.
    # The legacy publication must verify rather than replace the stream object.
    witness=[]
    def interleave():
        assert store.put_stream(BoundedReader(raw))==(sha,len(raw))
        witness.append(store.path_for(sha).stat())
    assert store.put(raw,on_written=interleave)==sha
    after=store.path_for(sha).stat()
    assert after.st_ino==witness[0].st_ino
    assert after.st_mtime_ns==witness[0].st_mtime_ns
    assert store.read(sha)==raw
    # Also protect against an existing corrupt object appearing before rename.
    different=b"other payload";other=hashlib.sha256(different).hexdigest()
    actual=c._publish_no_replace
    def race(src,dst):
        dst.write_bytes(b"foreign")
        actual(src,dst)
    monkeypatch.setattr(c,"_publish_no_replace",race)
    with pytest.raises(ValueError,match="checksum"):
        store.put(different)
    assert store.path_for(other).read_bytes()==b"foreign"


@pytest.mark.parametrize("operation",["put","copy"])
def test_enospc_before_publication(tmp_path,monkeypatch,operation):
    store=ContentStore(tmp_path/"objects")
    raw=b"disk budget"
    if operation=="copy":
        sha,size=store.put_stream(BoundedReader(raw))
    def fail(_):
        raise OSError(errno.ENOSPC,"simulated disk full")
    monkeypatch.setattr(os,"fsync",fail)
    if operation=="put":
        with pytest.raises(OSError) as exc:
            store.put_stream(BoundedReader(raw))
        assert not list(store.root.glob("*/*"))
    else:
        with pytest.raises(OSError) as exc:
            store.copy_verified(sha,tmp_path/"copy.bin")
        assert not (tmp_path/"copy.bin").exists()
        assert store.read(sha)==raw
    assert exc.value.errno==errno.ENOSPC
    assert not list(store.root.glob(".stream-pending-*"))
    assert not list(tmp_path.glob(".verified-copy-*"))


def test_unicode_paths(tmp_path):
    root=tmp_path/"Данные пациента — synthetic"
    store=ContentStore(root/"объекты")
    sha,size=store.put_stream(BoundedReader(b"exact bytes"))
    target=root/"копия с пробелом.bin"
    assert store.copy_verified(sha,target,expected_size=size)==size
    assert target.read_bytes()==b"exact bytes"


def test_unsupported_rename_fails_closed(tmp_path,monkeypatch):
    from backend.studio import content_store as c
    store=ContentStore(tmp_path/"objects")
    def fail(*_):
        raise OSError(errno.ENOTSUP,"unsupported")
    monkeypatch.setattr(c,"_publish_no_replace",fail)
    for writer in (lambda:store.put(b"legacy"),lambda:store.put_stream(BoundedReader(b"stream"))):
        with pytest.raises(OSError) as exc:
            writer()
        assert exc.value.errno==errno.ENOTSUP
    assert not list(store.root.glob("*/*"))


def test_cancel_at_final_checkpoint(tmp_path,monkeypatch):
    store=ContentStore(tmp_path/"objects")
    verified=False
    original=store._verify_staged
    def verify(*args):
        nonlocal verified
        result=original(*args)
        verified=True
        return result
    def checkpoint():
        if verified:raise RuntimeError("cancelled at boundary")
    monkeypatch.setattr(store,"_verify_staged",verify)
    with pytest.raises(RuntimeError,match="cancelled at boundary"):
        store.put_stream(BoundedReader(b"abc"),checkpoint=checkpoint)
    assert not list(store.root.glob("*/*"))


def test_independent_process_mixed_writers(tmp_path):
    root=tmp_path/"objects";store=ContentStore(root)
    raw=b"independent processes"*65536
    sha=hashlib.sha256(raw).hexdigest()
    child=r"""
import io,sys
from pathlib import Path
from filelock import Timeout
from backend.studio.content_store import ContentStore
store=ContentStore(Path(sys.argv[1]))
raw=b"independent processes"*65536
try:
    if sys.argv[2]=="legacy":result=store.put(raw)
    else:result=store.put_stream(io.BytesIO(raw))[0]
    print(result)
except Timeout:
    sys.exit(75)
"""
    procs=[subprocess.Popen([sys.executable,"-c",child,str(root),mode],
                            stdout=subprocess.PIPE,stderr=subprocess.PIPE)
           for mode in ("legacy","stream")]
    try:
        outcomes=[]
        for proc in procs:
            out,err=proc.communicate(timeout=60)
            outcomes.append(proc.returncode)
            assert proc.returncode in (0,75),err.decode(errors="replace")
            if proc.returncode==0:assert out.decode().strip()==sha
        assert 0 in outcomes
    finally:
        for proc in procs:
            if proc.poll() is None:
                proc.kill();proc.communicate()
    assert store.put(raw)==sha
    assert store.verify(sha)==len(raw)
    assert len(list(root.glob("*/*")))==1
