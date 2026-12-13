"""Verify SERVER_VIDEO roots and replay exact frame selection from authority bytes."""
from __future__ import annotations

import tempfile
from pathlib import Path

from .export import video_lineage
from .images import digest, import_image
from .source_preparation import require, same_json, identifier
from .video import extract_frames

# Local video IDs are provenance only, never authority identity.
def resolve(db, root, session):
    require(root["source_format"] == "VIDEO_FRAME", "Expected video frame root")
    meta = video_lineage(db, root, root["project_id"], set())
    row = db.execute("""SELECT m.*, f.frame_blob FROM mock_video_mapping m
        JOIN video_frames f ON f.video_id=m.video_id
        WHERE f.asset_id=? AND m.project=? AND m.user_id=?""",
        (root["id"], session.project_id, session.user_id)).fetchone()
    if row is None:
        from .source_local_video import resolve as resolve_local_video
        row = resolve_local_video(db, root, session)
    require(row is not None and meta is not None and row["sha"] == root["source_sha"]
            and row["video_id"] == root["source_id"]
            and meta["intervalUs"] == str(row["interval"] * 1_000_000),
            "Server video mapping mismatch")
    frame = import_image(row["frame_blob"])
    require(frame["canonical"] == root["canonical_blob"], "Video frame canonical mismatch")
    return row, meta, row["frame_blob"]


def replay_frame(original, remote, meta):
    require(isinstance(meta, dict) and identifier(meta.get("sourceVideoId")), "Video provenance required")
    interval = meta.get("intervalUs")
    require(isinstance(interval, str) and interval.isascii() and interval.isdecimal()
            and len(interval) <= 9 and 1_000_000 <= int(interval) <= 600_000_000
            and int(interval) % 1_000_000 == 0, "Invalid video selection interval")
    require(type(meta.get("decodedFrameIndex")) is int and meta["decodedFrameIndex"] >= 0,
            "Invalid decoded frame index")
    require(len(original) == remote.size and digest(original) == remote.sha256,
            "Authority video bytes mismatch")
    with tempfile.TemporaryDirectory(prefix="mlf-video-replay-") as directory:
        path = Path(directory) / ("source.avi" if remote.media_type == "video/x-msvideo" else "source.mp4")
        path.write_bytes(original)
        plan = extract_frames(path, remote.sha256, remote.size, int(interval),
                              checkpoint=lambda: None, progress=lambda message: None)
        for frame, file in zip(plan.frames, plan.output_files, strict=True):
            if frame.index != meta["decodedFrameIndex"]:
                continue
            data = file.read_bytes()
            canonical = import_image(data)
            expected = {"sourceVideoId": meta["sourceVideoId"], "sourceVideoSha256": remote.sha256,
                        "sourceSizeBytes": remote.size, "streamIndex": plan.stream_index,
                        "sourceWidth": plan.source_width, "sourceHeight": plan.source_height,
                        "sourceStreamStartPts": str(plan.stream_start_pts),
                        "timeBaseNumerator": plan.time_base_num, "timeBaseDenominator": plan.time_base_den,
                        "displayRotation": plan.display_rotation, "sampleAspectRatio": plan.sample_aspect_ratio,
                        "ffmpegVersion": plan.ffmpeg_version, "ffprobeVersion": plan.ffprobe_version,
                        "selectionMethod": "FIXED_INTERVAL", "intervalUs": str(plan.interval_us),
                        "decodedFrameIndex": frame.index, "sourcePts": str(frame.pts),
                        "relativeTimestampUs": str(frame.relative_us), "timestampStatus": "VERIFIED",
                        "frameSha256": canonical["sourceSha256"], "canonicalSha256": canonical["canonicalSha256"]}
            require(same_json(expected, meta), "Video frame PTS/hash provenance mismatch")
            return data
    raise ValueError("Video frame not selected by declared interval")
