"""Explicit setup-only download from pinned official Meta checkpoint revisions."""
import argparse
import hashlib
import os
import tempfile
import urllib.request
from pathlib import Path
from backend.studio.sam_cpu import MODELS, verify_checkpoint


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("destination", type=Path)
    args=parser.parse_args()
    args.destination.mkdir(parents=True,exist_ok=True)
    _,name,sha,url=MODELS[args.model]
    path=args.destination/name
    if path.exists():
        verify_checkpoint(path,args.model)
        return
    fd,tmp=tempfile.mkstemp(dir=args.destination,prefix=".checkpoint-")
    try:
        with os.fdopen(fd,"wb") as out, urllib.request.urlopen(url,timeout=90) as src:
            checksum=hashlib.sha256()
            total=0
            while data:=src.read(1024*1024):
                total+=len(data)
                if total>250_000_000:
                    raise ValueError("Checkpoint too large")
                checksum.update(data)
                out.write(data)
            out.flush()
            os.fsync(out.fileno())
        if checksum.hexdigest()!=sha:
            raise ValueError("Checkpoint SHA-256 mismatch")
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


if __name__=="__main__":
    main()
