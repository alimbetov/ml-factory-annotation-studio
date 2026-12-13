"""Draft server image/video acquisition into a scope-isolated verified cache."""
from __future__ import annotations

from pathlib import Path
import hashlib
import json
import os
import tempfile
from dataclasses import dataclass
from filelock import FileLock, Timeout

from .exchange_context import data, key_for, require, verify_active
from .rest_transport import identifier
from .signed_storage import expected_integrity, signed_target
from backend.studio.images import import_image, MAX_BYTES as MAX_IMAGE_BYTES

def bounded_image_bytes(path):
    # Do not read a storage-sized object into memory before checking image limits.
    with Path(path).open("rb") as stream:
        raw=stream.read(MAX_IMAGE_BYTES+1)
    require(0<len(raw)<=MAX_IMAGE_BYTES,"Image exceeds import size limit")
    return raw

IMAGE_TYPES = {"image/png":".png","image/jpeg":".jpg"}
VIDEO_TYPES = {"video/mp4":".mp4","video/quicktime":".mov","video/x-msvideo":".avi"}

def file_digest(path):
    sha = hashlib.sha256()
    size = 0
    with Path(path).open("rb") as stream:
        for block in iter(lambda:stream.read(1024*1024),b""):
            size += len(block)
            require(size<=512*1024*1024,"File exceeds transfer limit")
            sha.update(block)
    return size,sha.hexdigest()

def probe_video(path,media_type,*,checkpoint=lambda:None):
    """Reuse the bounded FFmpeg/ffprobe core, selecting one verified frame."""
    from backend.studio.video import stage_video,extract_frames
    require(media_type in VIDEO_TYPES and Path(path).suffix.lower()==VIDEO_TYPES[media_type],
            "Video extension/media mismatch")
    with tempfile.TemporaryDirectory(prefix="mlf-probe-") as directory:
        snapshot,sha,size=stage_video(Path(path),Path(directory),checkpoint=checkpoint,progress=lambda _:None)
        plan=extract_frames(snapshot,sha,size,600_000_000,checkpoint=checkpoint,progress=lambda _:None)
        require(plan.container==("avi" if media_type=="video/x-msvideo" else "mov"),
                "Video container mismatch")
    return True


@dataclass(frozen=True)
class SourceRef:
    source_id: str
    version: int
    media_type: str
    size: int
    sha: str
    group_id: str

    @classmethod
    def parse(cls,raw,context,source_id,version):
        require(all(raw.get(k)==v for k,v in context.scope_fields().items()),"Source context mismatch")
        require(raw.get("sourceId")==source_id and type(raw.get("version")) is int and raw["version"]==version,
                "Source version mismatch")
        require(raw.get("mediaType") in IMAGE_TYPES.keys()|VIDEO_TYPES.keys(),"Unsupported media type")
        require(raw.get("canDownload") is True,"Source download not authorised")
        expected_integrity(raw.get("sizeBytes"),raw.get("sha256"))
        if raw["mediaType"] in IMAGE_TYPES:
            require(raw["sizeBytes"]<=MAX_IMAGE_BYTES,"Image exceeds import size limit")
        return cls(source_id,version,raw["mediaType"],raw["sizeBytes"],raw["sha256"],identifier(raw.get("groupId")))

    def fields(self):
        return {"sourceId":self.source_id,"version":self.version,"mediaType":self.media_type,
                "sizeBytes":self.size,"sha256":self.sha,"groupId":self.group_id}


def download_source(api,storage,context,cache_root,source_id,version,*,checkpoint=lambda:None,video_probe=None):
    """Exact-byte acquisition. video_probe may override the real media validator in fixtures.

    Defaults to the bounded existing FFmpeg probe. Does not create a Studio asset; caller must import verified bytes and persist
    the authoritative source mapping in its own transaction. No network fallback.
    """
    context.require_capability("SOURCE_DOWNLOAD")
    require(frozenset(storage.origins)==context.storage_origins,"Storage policy mismatch")
    require(type(version) is int and version>0,"Invalid source version")
    source_id = identifier(source_id)
    verify_active(api,context)
    source = SourceRef.parse(data(api.asset(source_id,{"version":version})),context,source_id,version)
    scope = Path(cache_root).resolve()/context.scope_key
    scope.mkdir(parents=True,exist_ok=True)
    require(not unsafe_link(scope),"Invalid cache scope")
    identity = key_for(context.scope_key,source_id,version)
    suffix = (IMAGE_TYPES|VIDEO_TYPES)[source.media_type]
    final = scope/(identity+suffix)
    mapping = scope/(identity+".json")
    expected = dict(context.scope_fields(),**source.fields())
    lock=scope/("."+identity+".lock")
    require(not unsafe_link(lock),"Unsafe cache lock")
    try:
        with FileLock(str(lock),timeout=0):
            return _download_locked(api,storage,context,source,final,mapping,expected,
                                    checkpoint,video_probe)
    except Timeout as exc:
        raise RuntimeError("Source acquisition already running") from exc


def unsafe_link(path):
    return path.is_symlink() or getattr(path,"is_junction",lambda:False)()


def _download_locked(api,storage,context,source,final,mapping,expected,checkpoint,video_probe):
    verify_active(api,context)
    checkpoint()
    scope=final.parent
    suffix=final.suffix
    source_id,version=source.source_id,source.version
    record_bytes=json.dumps(expected,sort_keys=True,separators=(",",":")).encode()
    def check_media(path):
        if source.media_type in IMAGE_TYPES:
            decoded = import_image(bounded_image_bytes(path))
            require(decoded["sourceSha256"]==source.sha and
                    decoded["sourceFormat"]==("PNG" if source.media_type=="image/png" else "JPEG"),"Image media mismatch")
        else:
            if video_probe is None:
                probe_video(path,source.media_type,checkpoint=checkpoint)
            else:
                video_probe(path,source.media_type)
    require(not unsafe_link(final) and not unsafe_link(mapping),"Unsafe cache entry")
    if mapping.exists():
        require(mapping.is_file(),"Invalid cache mapping")
        with mapping.open("rb") as stream:
            require(stream.read(len(record_bytes)+1)==record_bytes,"Cached source mapping mismatch")
    if final.exists():
        require(final.is_file(),"Invalid cached source")
        require(file_digest(final)==(source.size,source.sha),"Cached source corrupted")
        check_media(final)
        verify_active(api,context)
        checkpoint()
        if not mapping.exists():
            # Reconstruct metadata only from current authoritative descriptor.
            with tempfile.TemporaryDirectory(prefix=".intake-",dir=scope) as directory:
                record=Path(directory)/"mapping.json"
                with record.open("xb") as out:
                    out.write(record_bytes);out.flush();os.fsync(out.fileno())
                os.link(record,mapping)
        return final,source
    # A validated mapping without bytes requires a fresh verified download.
    ticket = data(api.download_url(source_id,{"version":version,"sha256":source.sha},
                                   key_for("download",context.scope_key,source_id,version,source.sha)))
    require(all(ticket.get(k)==v for k,v in source.fields().items()),"Download grant mismatch")
    signed_target(ticket.get("url"),context.storage_origins)
    # Temp directory is same filesystem and only verified media is published.
    with tempfile.TemporaryDirectory(prefix=".intake-",dir=scope) as directory:
        candidate = Path(directory)/("source"+suffix)
        result = storage.download(ticket["url"],candidate,source.size,source.sha,checkpoint=checkpoint)
        require(result=={"sizeBytes":source.size,"sha256":source.sha} and
                file_digest(candidate)==(source.size,source.sha),"Download verification failed")
        check_media(candidate)
        verify_active(api,context)
        checkpoint()
        record = Path(directory)/"mapping.json"
        with record.open("wb") as out:
            out.write(record_bytes)
            out.flush()
            os.fsync(out.fileno())
        os.link(candidate,final)
        try:
            if not mapping.exists():
                os.link(record,mapping)
        except Exception:
            final.unlink(missing_ok=True)
            raise
    return final,source
