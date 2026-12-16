"""Measure actual process peak RSS for isolated streaming primitives.

Each size runs in a fresh subprocess. Synthetic generated binary files, real
bytes written and copied, no sparse files, no user data. No SLA/admission claim.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import subprocess
import sys
import tempfile
import time

import psutil

from backend.studio.content_store import CHUNK, MAX_OBJECT_BYTES, ContentStore


def peak_rss():
    if os.name=="nt":
        return psutil.Process().memory_info().peak_wset
    import resource
    value=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return value if sys.platform=="darwin" else value*1024


def measure(mib):
    size=mib*1024*1024
    if not 0<size<=MAX_OBJECT_BYTES:
        raise ValueError("Outside current object limit")
    with tempfile.TemporaryDirectory(prefix="mlf-stream-rq-") as tmp:
        root=Path(tmp)
        source=root/"source.bin"
        block=random.Random(8271).randbytes(CHUNK)
        checksum=hashlib.sha256()
        with source.open("wb") as stream:
            remaining=size
            while remaining:
                chunk=block[:min(CHUNK,remaining)]
                if stream.write(chunk)!=len(chunk):raise OSError("Short fixture write")
                checksum.update(chunk)
                remaining-=len(chunk)
            stream.flush();os.fsync(stream.fileno())
        expected=checksum.hexdigest()
        del block,chunk
        baseline=psutil.Process().memory_info().rss
        peak_before=peak_rss()
        store=ContentStore(root/"objects")
        start=time.perf_counter()
        with source.open("rb") as stream:
            sha,actual=store.put_stream(stream,expected_sha=expected,expected_size=size)
        write_seconds=time.perf_counter()-start
        peak_write=peak_rss()
        target=root/"output.bin"
        start=time.perf_counter()
        copied=store.copy_verified(sha,target,expected_size=size)
        copy_seconds=time.perf_counter()-start
        peak_copy=peak_rss()
        if (sha,actual,copied)!=(expected,size,size):
            raise ValueError("Measured result mismatch")
        with target.open("rb") as stream:
            if hashlib.file_digest(stream,"sha256").hexdigest()!=expected:
                raise ValueError("Independent output digest mismatch")
        return {"bytes":size,"sha256":sha,"baselineRssBytes":baseline,
                "peakBeforeBytes":peak_before,"peakAfterWriteBytes":peak_write,
                "peakAfterCopyBytes":peak_copy,
                "incrementalPeakBytes":max(0,peak_copy-peak_before),
                "writeSeconds":write_seconds,"copySeconds":copy_seconds,
                "integrity":"PASS"}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--child-mib",type=int)
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    if args.child_mib is not None:
        print(json.dumps(measure(args.child_mib)))
        return
    if args.output is None:parser.error("--output required")
    results=[]
    for mib in (8,64,256):
        raw=subprocess.check_output([sys.executable,"-m","scripts.qualify_content_stream_r3",
                                     "--child-mib",str(mib)],timeout=180,text=True)
        results.append(json.loads(raw))
    sha=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
    run={k:os.environ.get(env) for k,env in (("runId","GITHUB_RUN_ID"),
         ("attempt","GITHUB_RUN_ATTEMPT"),("job","GITHUB_JOB"))}
    report={"sha":sha,"os":platform.system(),"python":platform.python_version(),"run":run,
            "scope":"ISOLATED_SYNTHETIC_STREAMING_NOT_CAS_ADMISSION",
            "memoryMetric":"process peak working set (Windows) / ru_maxrss (POSIX)",
            "cases":results,"resourceThresholdAdmission":"OPEN"}
    with args.output.open("x",encoding="utf-8") as out:
        json.dump(report,out,indent=2);out.write("\n")
    print(json.dumps(report))


if __name__=="__main__":
    main()
