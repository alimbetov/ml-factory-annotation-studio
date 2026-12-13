"""Verified server source intake, deliberately not LIVE Studio or package admission.

Server source identity is authoritative. A canonical draft is a local content
snapshot, not an allocated server image ID or annotation revision.
"""
from dataclasses import dataclass
from pathlib import Path
import json
import os
import tempfile
import shutil
from filelock import FileLock
from backend.studio.images import import_image
from .exchange_context import key_for,require,verify_active
from .exchange_download import download_source,bounded_image_bytes,file_digest,IMAGE_TYPES
from .live_workspace import reserve_live_workspace

@dataclass(frozen=True)
class VerifiedIntake:
    directory:Path
    raw_path:Path
    source_id:str
    source_version:int
    group_id:str
    source_sha256:str
    canonical_sha256:str|None
    canonical_path:Path|None

def child(parent,name):
    path=parent/name
    if path.is_symlink():raise PermissionError("Unsafe intake directory")
    path.mkdir(exist_ok=True)
    require(path.is_dir(),"Invalid intake directory")
    return path

def freeze_server_source(root,api,storage,context,source_id,version,*,checkpoint=lambda:None,video_probe=None):
    """Reconcile a source into a scope-isolated immutable local intake record.
    Server video is stored as a verified original; no frame identities allocated.
    No MOCK fallback, local registration, annotation or task lease is inferred.
    """
    workspace=reserve_live_workspace(root,api,context)
    cache=child(workspace,"verified-sources")
    intake=child(workspace,"intake-v1")
    path,source=download_source(api,storage,context,cache,source_id,version,
                                checkpoint=checkpoint,video_probe=video_probe)
    require(not path.is_symlink() and file_digest(path)==(source.size,source.sha),"Verified source changed")
    record={"schemaVersion":1,"mode":"LIVE","scope":context.scope_fields(),
            "sourceOrigin":"SERVER_IMAGE" if source.media_type in IMAGE_TYPES else "SERVER_VIDEO",
            "source":source.fields(),"canonical":None,"serverImageId":None,
            "serverAnnotationId":None,"state":"LOCAL_INTAKE_ONLY"}
    canonical=None
    if source.media_type in IMAGE_TYPES:
        image=import_image(bounded_image_bytes(path))
        require(image["sourceSha256"]==source.sha,"Source changed during canonicalization")
        canonical=image["canonical"]
        record["canonical"]={"path":"canonical.png","sha256":image["canonicalSha256"],
                             "sizeBytes":len(canonical),"width":image["width"],"height":image["height"]}
    raw=json.dumps(record,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode()
    key=key_for("verified-intake-v1",context.scope_key,source.source_id,source.version)
    target=intake/key
    lock=intake/("."+key+".lock")
    if lock.is_symlink():raise PermissionError("Unsafe intake lock")
    with FileLock(str(lock)):
        verify_active(api,context)
        checkpoint()
        if target.is_symlink():raise PermissionError("Unsafe intake record")
        if target.exists():
            marker=target/"record.json";png=target/"canonical.png"
            require(target.is_dir() and marker.is_file() and not marker.is_symlink(),"Invalid intake record")
            expected={"record.json"}|({"canonical.png"} if canonical is not None else set())
            require({x.name for x in target.iterdir()}==expected,"Unexpected intake files")
            with marker.open("rb") as stream:
                require(stream.read(len(raw)+1)==raw,"Intake identity changed")
            if canonical is not None:
                require(not png.is_symlink() and file_digest(png)==
                        (record["canonical"]["sizeBytes"],record["canonical"]["sha256"]),"Canonical intake corrupted")
        else:
            temporary=Path(tempfile.mkdtemp(prefix=".intake-",dir=intake))
            try:
                payload={"record.json":raw}
                if canonical is not None:payload["canonical.png"]=canonical
                for name,content in payload.items():
                    with (temporary/name).open("xb") as stream:
                        stream.write(content);stream.flush();os.fsync(stream.fileno())
                checkpoint()
                require(not target.exists() and not target.is_symlink(),"Intake target changed")
                temporary.rename(target)
            finally:
                if temporary.exists():shutil.rmtree(temporary)
    return VerifiedIntake(target,path,source.source_id,source.version,source.group_id,source.sha,
                          record["canonical"]["sha256"] if canonical is not None else None,
                          target/"canonical.png" if canonical is not None else None)
