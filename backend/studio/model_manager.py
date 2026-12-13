"""Verified optional checkpoint lifecycle. No inference-triggered download."""
from pathlib import Path
import os
import tempfile
import urllib.request
import shutil
from .segmentation_registry import ENGINES,verify_weights
from .sam_cpu import MODELS
from .mobile_cpu import MOBILE_CODE_COMMIT

MAX_BYTES=512*1024*1024
def engine_spec(model):
    return ENGINES["sam21-"+model if model in {"tiny","small"} else model]

def checkpoint_path(model,root):
    spec=engine_spec(model)
    return Path(root)/spec.weight_name if spec.weight_name else None

def download_url(model):
    spec=engine_spec(model)
    if spec.id.startswith("sam21-"):
        return MODELS[spec.id.removeprefix("sam21-")][3]
    if spec.id.startswith("efficientsam-"):
        return spec.source+"/resolve/main/"+spec.weight_name
    if spec.id=="mobilesam":
        return "https://raw.githubusercontent.com/ChaoningZhang/MobileSAM/"+MOBILE_CODE_COMMIT+"/weights/mobile_sam.pt"
    raise ValueError("No downloadable weights")

def install_weights(model,root,*,source=None,checkpoint=lambda:None,publish=lambda:None):
    spec=engine_spec(model)
    target=checkpoint_path(model,root)
    if target is None:
        raise ValueError("Engine has no weights")
    target.parent.mkdir(parents=True,exist_ok=True)
    if target.exists() or target.is_symlink():
        return verify_weights(spec,target)
    fd,name=tempfile.mkstemp(dir=target.parent,prefix=".weights-")
    temp=Path(name)
    try:
        with os.fdopen(fd,"wb") as out:
            if source is not None:
                source=verify_weights(spec,source)
                stream=source.open("rb")
            else:
                stream=urllib.request.urlopen(download_url(model),timeout=60)
            with stream:
                total=0
                while True:
                    checkpoint()
                    chunk=stream.read(1024*1024)
                    if not chunk:break
                    total+=len(chunk)
                    if total>MAX_BYTES:raise ValueError("Checkpoint size limit")
                    out.write(chunk)
            out.flush()
            os.fsync(out.fileno())
        verify_weights(spec,temp)
        publish()
        try:os.link(temp,target)
        except FileExistsError:verify_weights(spec,target)
        return verify_weights(spec,target)
    finally:
        temp.unlink(missing_ok=True)

def remove_weights(model,root,*,publish=lambda:None):
    spec=engine_spec(model)
    target=checkpoint_path(model,root)
    if target is None:raise ValueError("Engine has no weights")
    # Unknown/corrupt/symlink files never removed through this command.
    verify_weights(spec,target)
    publish()
    target.unlink()
