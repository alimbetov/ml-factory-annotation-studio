"""Project-scoped exact-byte grouping authority for MOCK; no dataset split admission."""
from __future__ import annotations

import hashlib
import re

from .db import transaction, preview_readonly_active
from .mock_catalog import authorize


def group_for(authority, session, source):
    authorize(session)
    if authority._source(session, source.id, source.version) != source:
        raise PermissionError("Unrecognised source identity")
    if not re.fullmatch(r"[0-9a-f]{64}", source.sha256):
        raise ValueError("Invalid source hash")
    group = "group-" + hashlib.sha256(("MOCK\0" + session.project_id + "\0" + source.sha256).encode()).hexdigest()
    if preview_readonly_active():
        # Candidate grouping is deterministic; never register it during preview.
        with transaction(authority.db) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='authority_source_groups'").fetchone():
                row = db.execute("SELECT group_id FROM authority_source_groups WHERE project=? AND source_sha=?",
                                 (session.project_id, source.sha256)).fetchone()
                if row is not None and row["group_id"] != group:
                    raise ValueError("Authority group registry conflict")
                collision = db.execute("SELECT source_sha FROM authority_source_groups WHERE project=? AND group_id=?",
                                       (session.project_id, group)).fetchone()
                if collision is not None and collision["source_sha"] != source.sha256:
                    raise ValueError("Authority group registry conflict")
        return group
    with transaction(authority.db, write=True) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS authority_source_groups (
            project TEXT NOT NULL, source_sha TEXT NOT NULL, group_id TEXT NOT NULL,
            PRIMARY KEY(project, source_sha), UNIQUE(project, group_id))""")
        db.execute("INSERT OR IGNORE INTO authority_source_groups VALUES (?,?,?)",
                   (session.project_id, source.sha256, group))
        row = db.execute("SELECT group_id FROM authority_source_groups WHERE project=? AND source_sha=?",
                         (session.project_id, source.sha256)).fetchone()
        if row is None or row["group_id"] != group:
            raise ValueError("Authority group registry conflict")
    return group
