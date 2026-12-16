"""Isolated ST.R3 candidate tests, no Studio schema or CAS-primary admission."""
import hashlib
import io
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
])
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
    np=pytest.importorskip("numpy")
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
