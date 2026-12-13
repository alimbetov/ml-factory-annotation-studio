"""Explicit, bounded original video registration in offline MOCK authority."""
from __future__ import annotations

import hashlib

from .db import transaction
from .export import video_lineage
from .images import digest
from .mock_catalog import Source, authorize, workspace_for
from .source_preparation import collect, require
from .video import MAX_SOURCE_BYTES


def is_local_video(source_id):
    return isinstance(source_id, str) and source_id.startswith("local-video-")


def descriptor(row):
    name = "local-video.avi" if row["media_type"] == "video/x-msvideo" else "local-video.mp4"
    return Source(row["source_id"], 1, name, row["media_type"], row["sha"], row["size"], row["task_id"])


def lookup(authority, session, source_id):
    authorize(session)
    with transaction(authority.db) as db:
        row = db.execute("""SELECT source_id,task_id,media_type,sha,size FROM mock_local_videos
            WHERE project=? AND user_id=? AND source_id=?""",
            (session.project_id, session.user_id, source_id)).fetchone()
    if row is None:
        raise PermissionError("Unknown or foreign local video")
    return descriptor(row)


def raw_bytes(authority, session, source):
    require(lookup(authority, session, source.id) == source, "Local video descriptor mismatch")
    with transaction(authority.db) as db:
        row = db.execute("""SELECT rowid,size,length(raw) AS actual FROM mock_local_videos
            WHERE project=? AND user_id=? AND source_id=?""",
            (session.project_id, session.user_id, source.id)).fetchone()
        require(row is not None and 0 < row["size"] == row["actual"] == source.size <= MAX_SOURCE_BYTES,
                "Registered video size mismatch")
        with db.blobopen("mock_local_videos", "raw", row["rowid"], readonly=True) as blob:
            raw = blob.read()
    require(digest(raw) == source.sha256, "Registered video hash mismatch")
    return raw


def resolve(db, root, session):
    table = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='mock_local_video_mapping'").fetchone()
    if table is None:
        return None
    return db.execute("""SELECT m.*, f.frame_blob FROM mock_local_video_mapping m
        JOIN video_frames f ON f.video_id=m.video_id WHERE f.asset_id=? AND m.project=? AND m.user_id=?""",
        (root["id"], session.project_id, session.user_id)).fetchone()


def register(studio, session, authority, asset_id, *, confirmed=False):
    authorize(session)
    require(confirmed is True, "Explicit MOCK raw registration consent required")
    require(studio.workspace == workspace_for(authority.root, session), "Foreign workspace")
    with transaction(studio.db_path) as db:
        require(studio.project_scope(db) is not None, "Project workflow required")
        root, _ = collect(db, studio._asset(db, asset_id))
        require(root["source_format"] == "VIDEO_FRAME", "Expected local video frame")
        meta = video_lineage(db, root, root["project_id"], set())
        require(meta is not None, "Video provenance required")
        video_id = root["source_id"]
        mapped = db.execute("SELECT 1 FROM mock_video_mapping WHERE video_id=?", (video_id,)).fetchone()
        require(mapped is None, "Server video cannot be registered as local")
        row = db.execute("""SELECT rowid,source_sha,size_bytes,container,codec FROM video_sources
                           WHERE id=? AND project_id=?""", (video_id,root["project_id"])).fetchone()
        require(row is not None and 0 < row["size_bytes"] <= MAX_SOURCE_BYTES, "Invalid source video size")
        require((row["container"],row["codec"]) in (("mov","h264"),("avi","mjpeg")), "Unsupported video")
        with db.blobopen("video_sources", "source_blob", row["rowid"], readonly=True) as blob:
            raw = blob.read()
        sha = row["source_sha"]
        require(len(raw) == row["size_bytes"] and digest(raw) == sha == root["source_sha"], "Video source mismatch")
        mime = "video/x-msvideo" if row["container"] == "avi" else "video/mp4"
        interval = int(meta["intervalUs"]) // 1_000_000
    key = hashlib.sha256(("MOCK\0"+session.project_id+"\0"+session.user_id+"\0"+video_id).encode()).hexdigest()
    source_id, task_id = "local-video-"+key, "local-video-task-"+key
    from .storage_budget import sqlite_write_budget
    sqlite_write_budget(authority.root,len(raw))
    with transaction(authority.db, write=True) as db:
        db.execute("INSERT OR IGNORE INTO mock_local_videos VALUES (?,?,?,?,?,?,?,?,?)",
                   (session.project_id,session.user_id,source_id,video_id,task_id,mime,sha,len(raw),raw))
        row = db.execute("""SELECT source_id,local_source_id,task_id,media_type,sha,size,rowid
            FROM mock_local_videos WHERE project=? AND user_id=? AND source_id=?""",
            (session.project_id,session.user_id,source_id)).fetchone()
        require(row is not None and row["local_source_id"] == video_id and row["task_id"] == task_id
                and row["media_type"] == mime and row["sha"] == sha and row["size"] == len(raw), "Video registration conflict")
        with db.blobopen("mock_local_videos", "raw", row["rowid"], readonly=True) as blob:
            require(len(blob) == len(raw) and digest(blob.read()) == sha, "Registered video integrity mismatch")
        source = descriptor(row)
    with transaction(studio.db_path, write=True) as db:
        current = db.execute("SELECT source_sha,size_bytes FROM video_sources WHERE id=?", (video_id,)).fetchone()
        require(current is not None and current["source_sha"] == sha and current["size_bytes"] == len(raw), "Local video changed")
        db.execute("""CREATE TABLE IF NOT EXISTS mock_local_video_mapping (
            project TEXT NOT NULL, user_id TEXT NOT NULL, source_id TEXT NOT NULL, version INTEGER NOT NULL,
            sha TEXT NOT NULL, interval INTEGER NOT NULL, video_id TEXT NOT NULL REFERENCES video_sources(id),
            PRIMARY KEY(project,user_id,video_id))""")
        db.execute("INSERT OR IGNORE INTO mock_local_video_mapping VALUES (?,?,?,?,?,?,?)",
                   (session.project_id,session.user_id,source_id,1,sha,interval,video_id))
        row = resolve(db,root,session)
        require(row is not None and row["source_id"] == source_id and row["sha"] == sha
                and row["version"] == 1 and row["interval"] == interval, "Local video mapping conflict")
    return source
