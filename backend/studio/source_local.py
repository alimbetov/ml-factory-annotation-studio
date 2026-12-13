"""Explicit local-image intake into offline MOCK authority, raw required policy."""
from __future__ import annotations

import hashlib

from .db import transaction
from .images import digest, import_image
from .mock_catalog import Source, authorize, workspace_for
from .source_preparation import collect, require, identifier

def is_local(source_id):
    return isinstance(source_id, str) and source_id.startswith("local-image-")

def descriptor(row):
    return Source(row["source_id"], 1, "local-image.png" if row["media_type"] == "image/png" else "local-image.jpg",
                  row["media_type"], row["sha"], row["size"], row["task_id"])

def lookup(authority, session, source_id):
    authorize(session)
    with transaction(authority.db) as db:
        row = db.execute("""SELECT source_id,task_id,media_type,sha,size FROM mock_local_images
            WHERE project=? AND user_id=? AND source_id=?""",
            (session.project_id, session.user_id, source_id)).fetchone()
    if row is None:
        raise PermissionError("Unknown or foreign local source")
    return descriptor(row)

def raw_bytes(authority, session, source):
    if lookup(authority, session, source.id) != source:
        raise PermissionError("Local source descriptor mismatch")
    with transaction(authority.db) as db:
        raw = db.execute("""SELECT raw FROM mock_local_images WHERE project=? AND user_id=? AND source_id=?""",
                         (session.project_id, session.user_id, source.id)).fetchone()[0]
    require(len(raw) == source.size and digest(raw) == source.sha256, "Registered raw integrity mismatch")
    return raw

def resolve(db, root, session):
    table = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='mock_local_image_mapping'").fetchone()
    if table is None:
        return None
    row = db.execute("""SELECT * FROM mock_local_image_mapping WHERE asset_id=? AND project=? AND user_id=?""",
                     (root["id"],session.project_id,session.user_id)).fetchone()
    if row is not None:
        require(row["sha"] == root["source_sha"] and row["local_source_id"] == root["source_id"],
                "Local source mapping mismatch")
    return row

def register(studio, session, authority, asset_id, *, confirmed=False):
    """Retain exact original bytes, no path, separate explicit task; retry is idempotent.

    Authority commit precedes local mapping: retry same immutable root after interruption
    recovers the same source and task, never invents another identity.
    """
    authorize(session)
    require(confirmed is True, "Explicit MOCK raw registration consent required")
    require(studio.workspace == workspace_for(authority.root, session), "Foreign workspace")
    with transaction(studio.db_path) as db:
        require(studio.project_scope(db) is not None, "Project workflow required")
        root, _ = collect(db, studio._asset(db, asset_id))
        require(root["source_format"] in ("PNG", "JPEG"), "Only local image registration supported")
        mapped = db.execute("SELECT 1 FROM mock_source_mapping WHERE asset_id=?", (root["id"],)).fetchone()
        require(mapped is None, "Server source must not be registered as local")
        local_id, root_id, raw, sha = root["source_id"], root["id"], root["source_blob"], root["source_sha"]
        require(identifier(local_id), "Invalid local source identity")
        decoded = import_image(raw)
        require(decoded["sourceSha256"] == sha and decoded["canonicalSha256"] == root["canonical_sha"],
                "Local source bytes mismatch")
    key = hashlib.sha256(("MOCK\0"+session.project_id+"\0"+session.user_id+"\0"+local_id).encode()).hexdigest()
    source_id, task_id = "local-image-"+key, "local-task-"+key
    mime = "image/png" if decoded["sourceFormat"] == "PNG" else "image/jpeg"
    from .storage_budget import sqlite_write_budget
    sqlite_write_budget(authority.root,len(raw))
    with transaction(authority.db, write=True) as db:
        db.execute("INSERT OR IGNORE INTO mock_local_images VALUES (?,?,?,?,?,?,?,?,?)",
                   (session.project_id,session.user_id,source_id,local_id,task_id,mime,sha,len(raw),raw))
        row = db.execute("SELECT * FROM mock_local_images WHERE project=? AND user_id=? AND source_id=?",
                         (session.project_id,session.user_id,source_id)).fetchone()
        require(row is not None and row["local_source_id"] == local_id and row["task_id"] == task_id
                and row["media_type"] == mime and row["sha"] == sha and row["size"] == len(raw)
                and row["raw"] == raw, "Local raw registration conflict")
        source = descriptor(row)
    with transaction(studio.db_path, write=True) as db:
        current = studio._asset(db, root_id)
        require(current["source_id"] == local_id and current["source_sha"] == sha
                and current["source_blob"] == raw, "Local source changed during registration")
        db.execute("""CREATE TABLE IF NOT EXISTS mock_local_image_mapping (
            project TEXT NOT NULL, user_id TEXT NOT NULL, asset_id TEXT NOT NULL REFERENCES assets(id),
            local_source_id TEXT NOT NULL, source_id TEXT NOT NULL, version INTEGER NOT NULL, sha TEXT NOT NULL,
            PRIMARY KEY(project,user_id,asset_id))""")
        db.execute("INSERT OR IGNORE INTO mock_local_image_mapping VALUES (?,?,?,?,?,?,?)",
                   (session.project_id,session.user_id,root_id,local_id,source_id,1,sha))
        row = resolve(db,current,session)
        require(row is not None and row["source_id"] == source_id and row["version"] == 1,
                "Local source mapping conflict")
    return source
