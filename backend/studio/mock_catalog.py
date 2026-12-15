"""Offline MOCK authority for the native client. Not an authentication boundary."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import io
from pathlib import Path
import time

from PIL import Image, ImageOps
from backend.studio.db import demo_png, transaction
from backend.studio.mock_video import demo_video


@dataclass(frozen=True)
class MockSession:
    user_id: str
    project_id: str


# Deliberately distinct project access; a second annotator shares project A for CAS tests.
MEMBERS = {"annotator-a": ("plants", "industrial"), "annotator-b": ("plants",)}
PROJECTS = {"plants": "Растения / Demo", "industrial": "Дефекты / Demo"}


def projects_for(user_id):
    return tuple((p, PROJECTS[p]) for p in MEMBERS.get(user_id, ()))


def authorize(session):
    if session.project_id not in MEMBERS.get(session.user_id, ()):
        raise PermissionError("MOCK: проект недоступен")


def workspace_for(root, session):
    authorize(session)
    # Never interpolate arbitrary path segments. Legacy inner project ID stays demo-project.
    key = hashlib.sha256(("MOCK\0" + session.user_id + "\0" + session.project_id).encode()).hexdigest()
    return Path(root).expanduser().resolve() / "scopes" / key


@dataclass(frozen=True)
class Source:
    id: str
    version: int
    name: str
    media_type: str
    sha256: str
    size: int
    task_id: str


def _fixtures(project):
    base = demo_png()
    with Image.open(io.BytesIO(base)) as image:
        derived = ImageOps.mirror(image) if project == "plants" else ImageOps.flip(image)
        out = io.BytesIO()
        derived.convert("RGB").save(out, format="JPEG", quality=90)
    return (("demo-server.png", "image/png", base),
            ("demo-secondary.jpg", "image/jpeg", out.getvalue()),
            ("demo-video.mp4", "video/mp4", demo_video()))


class MockCatalog:
    """Shared durable lease authority, deterministic image fixtures, no networking."""
    def __init__(self, root, *, clock=time.time, numeric_taxonomy=False, mlh915=False):
        if numeric_taxonomy and mlh915:
            raise ValueError("Choose exactly one numeric MOCK profile")
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.db = self.root / "mock-authority.sqlite3"
        self.clock = clock
        with transaction(self.db, write=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS leases (
                project TEXT NOT NULL, task TEXT NOT NULL, owner TEXT,
                revision INTEGER NOT NULL, expires REAL NOT NULL,
                PRIMARY KEY(project, task))""")
            db.execute("""CREATE TABLE IF NOT EXISTS mock_local_images (
                project TEXT NOT NULL, user_id TEXT NOT NULL, source_id TEXT NOT NULL,
                local_source_id TEXT NOT NULL, task_id TEXT NOT NULL, media_type TEXT NOT NULL,
                sha TEXT NOT NULL, size INTEGER NOT NULL, raw BLOB NOT NULL,
                PRIMARY KEY(project,user_id,source_id),
                UNIQUE(project,user_id,local_source_id), UNIQUE(project,task_id))""")
            db.execute("""CREATE TABLE IF NOT EXISTS mock_local_videos (
                project TEXT NOT NULL, user_id TEXT NOT NULL, source_id TEXT NOT NULL,
                local_source_id TEXT NOT NULL, task_id TEXT NOT NULL, media_type TEXT NOT NULL,
                sha TEXT NOT NULL, size INTEGER NOT NULL, raw BLOB NOT NULL,
                PRIMARY KEY(project,user_id,source_id),
                UNIQUE(project,user_id,local_source_id), UNIQUE(project,task_id))""")

        if numeric_taxonomy or mlh915:
            from .numeric_mock import bootstrap
            bootstrap(self,mlh915=mlh915)

    def list_sources(self, session, query="", media="ALL", *, offset=0, limit=20):
        authorize(session)
        if offset < 0 or not 1 <= limit <= 100 or media not in ("ALL", "IMAGE", "VIDEO"):
            raise ValueError("Invalid catalog filter")
        entries = []
        for i, (name, mime, data) in enumerate(_fixtures(session.project_id), 1):
            kind = "video" if mime.startswith("video/") else "image"
            identifier = f"{session.project_id}-{kind}-{i}"
            source = Source(identifier, 1, name, mime, hashlib.sha256(data).hexdigest(),
                            len(data), f"{session.project_id}-task-{i}")
            if query.casefold() in (name + " " + identifier + " " + source.task_id).casefold() and (media == "ALL" or kind.upper() == media):
                entries.append(source)
        return tuple(entries[offset:offset+limit])

    def _source(self, session, identifier, version):
        sources = self.list_sources(session)
        for source in sources:
            if source.id == identifier and source.version == version:
                return source
        if type(version) is int and version == 1 and isinstance(identifier, str) and identifier.startswith("local-image-"):
            from .source_local import lookup
            return lookup(self, session, identifier)
        if type(version) is int and version == 1 and isinstance(identifier, str) and identifier.startswith("local-video-"):
            from .source_local_video import lookup
            return lookup(self, session, identifier)
        raise PermissionError("MOCK: неизвестный или недоступный источник/версия")

    def _task(self, session, task):
        authorize(session)
        if task in {s.task_id for s in self.list_sources(session)}:
            return
        with transaction(self.db) as db:
            row = db.execute("SELECT 1 FROM mock_local_images WHERE project=? AND user_id=? AND task_id=?",
                             (session.project_id, session.user_id, task)).fetchone()
            if row is None:
                row = db.execute("SELECT 1 FROM mock_local_videos WHERE project=? AND user_id=? AND task_id=?",
                                 (session.project_id, session.user_id, task)).fetchone()
        if row is None:
            raise PermissionError("MOCK: неизвестное задание")

    def lease(self, session, task):
        self._task(session, task)
        with transaction(self.db) as db:
            row = db.execute("SELECT owner,revision,expires FROM leases WHERE project=? AND task=?",
                             (session.project_id, task)).fetchone()
        return dict(row) if row else {"owner": None, "revision": 0, "expires": 0.0}

    def change_lease(self, session, task, expected, action):
        self._task(session, task)
        if action not in ("claim", "renew", "release"):
            raise ValueError("Unknown lease action")
        with transaction(self.db, write=True) as db:
            row = db.execute("SELECT owner,revision,expires FROM leases WHERE project=? AND task=?",
                             (session.project_id, task)).fetchone()
            owner, rev, expires = tuple(row) if row else (None, 0, 0.0)
            now = self.clock()
            if rev != expected:
                raise ValueError("MOCK CONFLICT: lease revision changed")
            active = owner is not None and expires > now
            if action == "claim":
                if active and owner != session.user_id:
                    raise PermissionError("MOCK: задание занято")
                owner, expires = session.user_id, now + 900
            else:
                if not active or owner != session.user_id:
                    raise PermissionError("MOCK: нет активного lease")
                if action == "release":
                    owner, expires = None, 0.0
                else:
                    expires = now + 900
            db.execute("""INSERT INTO leases VALUES (?,?,?,?,?)
                ON CONFLICT(project,task) DO UPDATE SET owner=excluded.owner,
                revision=excluded.revision, expires=excluded.expires""",
                (session.project_id, task, owner, rev+1, expires))
            return {"owner": owner, "revision": rev+1, "expires": expires}

    def download(self, session, source):
        expected = self._source(session, source.id, source.version)
        if expected != source:
            raise ValueError("MOCK: metadata mismatch")
        lease = self.lease(session, source.task_id)
        if lease["owner"] != session.user_id or lease["expires"] <= self.clock():
            raise PermissionError("MOCK: сначала получите активный lease")
        for name, mime, data in _fixtures(session.project_id):
            if name == source.name:
                verify_bytes(source, data)
                return data
        raise ValueError("MOCK: fixture missing")


def verify_bytes(source, data):
    if len(data) != source.size or hashlib.sha256(data).hexdigest() != source.sha256:
        raise ValueError("MOCK: SHA-256/size mismatch; импорт заблокирован")


def ensure_mapping(studio):
    with transaction(studio.db_path, write=True) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS mock_source_mapping (
            project TEXT NOT NULL, user_id TEXT NOT NULL, source_id TEXT NOT NULL,
            version INTEGER NOT NULL, sha TEXT NOT NULL,
            asset_id TEXT NOT NULL REFERENCES assets(id),
            PRIMARY KEY(project,user_id,source_id,version))""")


def mapped_asset(studio, session, source):
    with transaction(studio.db_path) as db:
        row = db.execute("""SELECT m.asset_id, m.sha, a.source_sha FROM mock_source_mapping m
            JOIN assets a ON a.id=m.asset_id WHERE m.project=? AND m.user_id=?
            AND m.source_id=? AND m.version=?""",
            (session.project_id, session.user_id, source.id, source.version)).fetchone()
        if row is None:
            return None
        if row["sha"] != source.sha256 or row["source_sha"] != source.sha256:
            raise ValueError("MOCK: stored source identity mismatch")
        return row["asset_id"]


def mapping_hook(session, source):
    """Executed inside the same transaction as image import."""
    def insert(db, asset_id, actual_sha):
        if actual_sha != source.sha256:
            raise ValueError("MOCK: imported bytes changed")
        db.execute("INSERT INTO mock_source_mapping VALUES (?,?,?,?,?,?)",
                   (session.project_id, session.user_id, source.id, source.version, actual_sha, asset_id))
    return insert


def open_mock_catalog(root, environ=None):
    """Production desktop MOCK entry: H9 mlH915 for new roots; preserve old authorities.

    The low-level MockCatalog constructor remains explicit for historic regression fixtures.
    Never infer a new profile from the values in an existing taxonomy.
    """
    import os
    environ = os.environ if environ is None else environ
    flags = ("MLF_NUMERIC_MOCK", "MLF_MLH915_MOCK", "MLF_LEGACY_MOCK")
    for flag in flags:
        if flag in environ and environ[flag] not in ("", "0", "1"):
            raise ValueError("Invalid MOCK profile flag: " + flag)
    selected = [flag for flag in flags if environ.get(flag) == "1"]
    if len(selected) > 1:
        raise ValueError("Choose exactly one explicit MOCK profile")
    root = Path(root).expanduser().resolve()
    if selected == ["MLF_NUMERIC_MOCK"]:
        return MockCatalog(root, numeric_taxonomy=True)
    if selected == ["MLF_MLH915_MOCK"]:
        return MockCatalog(root, mlh915=True)
    if selected == ["MLF_LEGACY_MOCK"]:
        # A diagnostic legacy fixture, only for a fresh root; never reinterpret existing data.
        if (root / "mock-authority.sqlite3").exists() or (root / "scopes").exists():
            raise ValueError("Explicit legacy MOCK requires a fresh workspace; reopen without flags")
        return MockCatalog(root)
    # A pre-existing authority or scoped local workspace must not be silently recoded.
    # Default seeding is restricted to genuinely new desktop workspace roots.
    existing = (root / "mock-authority.sqlite3").exists() or (root / "scopes").exists()
    return MockCatalog(root, mlh915=not existing)
