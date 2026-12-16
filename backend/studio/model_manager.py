"""Verified optional checkpoint lifecycle. No inference-triggered download."""
from pathlib import Path
import os
import tempfile
import urllib.request
import shutil
from .segmentation_registry import ENGINES,verify_weights,require_desktop_engine
from .sam_cpu import MODELS
from .mobile_cpu import MOBILE_CODE_COMMIT

MAX_BYTES=512*1024*1024

def is_model_pack(spec):
    return spec.id.startswith("sam21-") and spec.id.endswith("-onnx-fp32")

def weights_present(spec,target):
    if target is None or target.is_symlink(): return False
    return target.is_dir() if is_model_pack(spec) else target.is_file()

def install_pack(spec,target,source,checkpoint,publish):
    from filelock import FileLock
    from .sam_onnx_cpu import GRAPH_NAMES
    if source is None: raise ValueError("Select a verified local ONNX model directory")
    source=verify_weights(spec,source)
    with FileLock(str(target.parent/(".pack-"+spec.id+".lock"))):
        if target.exists() or target.is_symlink():return verify_weights(spec,target)
        temp=Path(tempfile.mkdtemp(dir=target.parent,prefix=".pack-staging-"))
        try:
            for name in ("manifest.json",*GRAPH_NAMES):
                with (source/name).open("rb") as inp,(temp/name).open("xb") as out:
                    total=0
                    while True:
                        checkpoint()
                        chunk=inp.read(1024*1024)
                        if not chunk:break
                        total+=len(chunk)
                        if total>MAX_BYTES:raise ValueError("Model pack size limit")
                        out.write(chunk)
                    out.flush();os.fsync(out.fileno())
            verify_weights(spec,temp)
            publish()
            if target.exists() or target.is_symlink():raise ValueError("Model target changed")
            temp.rename(target)
            return verify_weights(spec,target)
        finally:
            if temp.exists():shutil.rmtree(temp)

def remove_pack(spec,target,publish):
    from filelock import FileLock
    with FileLock(str(target.parent/(".pack-"+spec.id+".lock"))):
        verify_weights(spec,target)
        publish()
        retired=Path(tempfile.mkdtemp(dir=target.parent,prefix=".pack-retired-"))
        try:
            target.rename(retired/"bundle")
        finally:
            shutil.rmtree(retired)

def engine_spec(model):
    return ENGINES["sam21-"+model if model in {"tiny","small"} else model]

def checkpoint_path(model,root):
    spec=engine_spec(model)
    return Path(root)/spec.weight_name if spec.weight_name else None

def download_url(model):
    require_desktop_engine(model)
    spec=engine_spec(model)
    if is_model_pack(spec):
        raise ValueError("ONNX model packs require explicit verified local import")
    if spec.id.startswith("sam21-"):
        return MODELS[spec.id.removeprefix("sam21-")][3]
    if spec.id.startswith("efficientsam-"):
        return spec.source+"/resolve/main/"+spec.weight_name
    if spec.id=="mobilesam":
        return "https://raw.githubusercontent.com/ChaoningZhang/MobileSAM/"+MOBILE_CODE_COMMIT+"/weights/mobile_sam.pt"
    raise ValueError("No downloadable weights")

def install_weights(model,root,*,source=None,checkpoint=lambda:None,publish=lambda:None):
    require_desktop_engine(model)
    spec=engine_spec(model)
    target=checkpoint_path(model,root)
    if target is None:
        raise ValueError("Engine has no weights")
    target.parent.mkdir(parents=True,exist_ok=True)
    if is_model_pack(spec):
        return install_pack(spec,target,source,checkpoint,publish)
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
    if is_model_pack(spec):
        return remove_pack(spec,target,publish)
    verify_weights(spec,target)
    publish()
    target.unlink()
