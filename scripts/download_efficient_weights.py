"""Explicit download only, verify before atomic publication."""
import argparse
import os
from pathlib import Path
import tempfile
import urllib.request
from backend.studio.segmentation_registry import ENGINES,verify_weights

def main():
    p=argparse.ArgumentParser()
    p.add_argument("engine",choices=["efficientsam-fp32","efficientsam-int8"])
    p.add_argument("directory",type=Path)
    args=p.parse_args()
    spec=ENGINES[args.engine]
    args.directory.mkdir(parents=True,exist_ok=True)
    target=args.directory/spec.weight_name
    if target.exists() or target.is_symlink():
        verify_weights(spec,target)
        return
    fd,name=tempfile.mkstemp(dir=args.directory,prefix=".download-")
    temp=Path(name)
    try:
        with os.fdopen(fd,"wb") as output, urllib.request.urlopen(
                spec.source+"/resolve/main/"+spec.weight_name,timeout=60) as response:
            total=0
            while chunk:=response.read(1024*1024):
                total+=len(chunk)
                if total>100*1024*1024:
                    raise ValueError("Download exceeds size limit")
                output.write(chunk)
            output.flush();os.fsync(output.fileno())
        verify_weights(spec,temp)
        # Exclusive publication: do not replace existing weight file.
        os.link(temp,target)
    finally:
        temp.unlink(missing_ok=True)
    print(target)

if __name__=="__main__":
    main()
