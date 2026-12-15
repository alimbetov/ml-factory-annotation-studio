"""Replayable v3.1 source lineage, reusing existing image/video/preparation engines.

SARA is deliberately excluded: it requires a separately reviewed base receipt.
"""
from PIL import Image
import io
from .images import digest,import_image
from .source_local import resolve as local_image,raw_bytes as image_bytes,is_local
from .source_local_video import raw_bytes as video_bytes,is_local_video
from .source_video import resolve as video_resolve,replay_frame
from .source_preparation import collect,replay,require
from .source_groups import group_for
from .training_class_mapping import canonical

EXTENDED="CV2D_SOURCE_PROVENANCE_2"


def _raw(authority,session,remote):
    if is_local(remote.id):return image_bytes(authority,session,remote)
    if is_local_video(remote.id):return video_bytes(authority,session,remote)
    return authority.source_bytes(session,remote)


def _origin(remote):
    if remote.media_type.startswith("video/"):
        require(not is_local(remote.id),"CV2D_SOURCE_MEDIA_TYPE")
        return "LOCAL_VIDEO" if is_local_video(remote.id) else "SERVER_VIDEO"
    require(remote.media_type in ("image/png","image/jpeg") and not is_local_video(remote.id),
            "CV2D_SOURCE_MEDIA_TYPE")
    return "LOCAL_IMAGE" if is_local(remote.id) else "SERVER_IMAGE"


def replay_extended(authority,session,source,image,expected_bytes):
    """Reconstruct all non-SARA pixels from authority bytes; never use sender DB."""
    remote=authority._source(session,source["sourceId"],source["sourceVersion"])
    origin=_origin(remote)
    original=_raw(authority,session,remote)
    require(len(original)==remote.size and digest(original)==remote.sha256,"CV2D_SOURCE_BYTES_MISMATCH")
    frame=source["videoFrame"];prep=source["preparation"]
    if origin.endswith("VIDEO"):
        original=replay_frame(original,remote,frame)
    else:
        require(frame is None,"CV2D_UNEXPECTED_VIDEO_FRAME")
    decoded=import_image(original)
    require(decoded["canonicalSha256"]==source["rootCanonicalSha256"],"CV2D_SOURCE_ROOT_MISMATCH")
    if prep is None:
        require(source["rootImageId"]==image["imageId"],"CV2D_SOURCE_ROOT_ID")
        require(decoded["canonical"]==expected_bytes and digest(expected_bytes)==image["sha256"],
                "CV2D_SOURCE_REPLAY_MISMATCH")
    else:
        require(isinstance(prep,dict) and prep.get("rootImageId")==source["rootImageId"]
                and prep.get("rootCanonicalSha256")==source["rootCanonicalSha256"],"CV2D_PREPARATION_ROOT")
        replay(original,prep,image,expected_bytes)
    with Image.open(io.BytesIO(expected_bytes)) as out:
        require(out.format=="PNG" and out.size==(image["width"],image["height"]),
                "CV2D_CANONICAL_DIMENSIONS")
    group=group_for(authority,session,remote)
    expected={"schemaVersion":EXTENDED,"projectId":session.project_id,"userId":session.user_id,
        "imageId":image["imageId"],"sourceId":remote.id,"sourceVersion":remote.version,
        "sourceOrigin":origin,"sourceSha256":remote.sha256,"imageSha256":digest(expected_bytes),
        "groupId":group,"rootImageId":source["rootImageId"],
        "rootCanonicalSha256":decoded["canonicalSha256"],"preparation":prep,"videoFrame":frame}
    require(canonical(source)==canonical(expected),"CV2D_SOURCE_PROVENANCE_MISMATCH")
    return remote,expected


def collect_extended(db,asset,session,authority):
    root,prep=collect(db,asset)
    frame=None
    if root["source_format"]=="VIDEO_FRAME":
        mapping,frame,_=video_resolve(db,root,session)
    else:
        mapping=db.execute("""SELECT * FROM mock_source_mapping
            WHERE asset_id=? AND project=? AND user_id=?""",
            (root["id"],session.project_id,session.user_id)).fetchone()
        if mapping is None:mapping=local_image(db,root,session)
    require(mapping is not None,"CV2D_REGISTERED_SOURCE_REQUIRED")
    remote=authority._source(session,mapping["source_id"],mapping["version"])
    require(mapping["sha"]==root["source_sha"]==remote.sha256,"CV2D_SOURCE_MAPPING_MISMATCH")
    origin=_origin(remote)
    require(origin.endswith("VIDEO")== (root["source_format"]=="VIDEO_FRAME"),"CV2D_SOURCE_MEDIA_TYPE")
    if not origin.endswith("VIDEO"):
        raw=_raw(authority,session,remote)
        require(raw==root["source_blob"] and import_image(raw)["sourceFormat"]==root["source_format"],
                "CV2D_SOURCE_FORMAT_MISMATCH")
    group=group_for(authority,session,remote)
    source={"schemaVersion":EXTENDED,"projectId":session.project_id,"userId":session.user_id,
        "imageId":asset["id"],"sourceId":remote.id,"sourceVersion":remote.version,
        "sourceOrigin":origin,"sourceSha256":remote.sha256,"imageSha256":asset["canonical_sha"],
        "groupId":group,"rootImageId":root["id"],"rootCanonicalSha256":root["canonical_sha"],
        "preparation":prep,"videoFrame":frame}
    image={"imageId":asset["id"],"sha256":asset["canonical_sha"],
           "width":asset["width"],"height":asset["height"]}
    replay_extended(authority,session,source,image,asset["canonical_blob"])
    return remote,source
