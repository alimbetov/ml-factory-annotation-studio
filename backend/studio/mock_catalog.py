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
    authority_root: Path | None = None
    replay: bool = False


# Deliberately distinct project access; a second annotator shares project A for CAS tests.
MEMBERS = {"annotator-a": ("plants", "industrial"), "annotator-b": ("plants",)}
PROJECTS = {"plants": "Растения / Demo", "industrial": "Дефекты / Demo"}


def projects_for(user_id):
    return tuple((p, PROJECTS[p]) for p in MEMBERS.get(user_id, ()))


def member_allowed(db,user,project):
    if user not in MEMBERS or project not in PROJECTS:return False
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='team_membership'").fetchone():
        row=db.execute("SELECT active FROM team_membership WHERE project=? AND user_id=?",(project,user)).fetchone()
        if row is not None:return bool(row["active"])
    return project in MEMBERS[user]

def authorize(session):
    if session.replay:
        if session.user_id in MEMBERS and session.project_id in PROJECTS:return
        raise PermissionError("Unknown historical identity")
    if session.authority_root is not None:
        with transaction(Path(session.authority_root)/"mock-authority.sqlite3") as db:
            allowed=member_allowed(db,session.user_id,session.project_id)
    else:allowed=session.project_id in MEMBERS.get(session.user_id,())
    if not allowed:raise PermissionError("MOCK: проект недоступен")


def workspace_for(root, session):
    if session.replay:raise PermissionError("Historical session cannot open workspace")
    root=Path(root).expanduser().resolve()
    if session.authority_root is not None and Path(session.authority_root).resolve()!=root:raise PermissionError("Foreign authority")
    if (root/"mock-authority.sqlite3").exists():
        with transaction(root/"mock-authority.sqlite3") as db:
            if not member_allowed(db,session.user_id,session.project_id):raise PermissionError("MOCK: проект недоступен")
    else:authorize(session)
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
    def __init__(self, root, *, clock=time.time, numeric_taxonomy=False, mlh915=False, keypoint_readonly=False):
        if numeric_taxonomy and mlh915:
            raise ValueError("Choose exactly one numeric MOCK profile")
        self.root = Path(root).expanduser().resolve()
        if keypoint_readonly:
            from .db import keypoint_readonly_path
            self.db=self.root/"mock-authority.sqlite3"
            self.clock=clock
            if not keypoint_readonly_path(self.db) or numeric_taxonomy or mlh915:
                raise PermissionError("KEYPOINT_READ_SCOPE_REQUIRED")
            with transaction(self.db):
                pass
            return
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

        from .team_lead import initialize
        initialize(self)
        if numeric_taxonomy or mlh915:
            from .numeric_mock import bootstrap
            bootstrap(self,mlh915=mlh915)

    def session(self,user,project):
        s=MockSession(user,project,self.root)
        self.check_member(s)
        return s

    def replay_session(self,user,project):
        s=MockSession(user,project,self.root,True)
        authorize(s)
        return s

    def check_member(self,session,db=None):
        if session.replay or (session.authority_root is not None and Path(session.authority_root).resolve()!=self.root):
            raise PermissionError("Foreign or replay session")
        if db is None:
            with transaction(self.db) as connection:self.check_member(session,connection)
        elif not member_allowed(db,session.user_id,session.project_id):
            raise PermissionError("MOCK: проект недоступен")

    def projects_for(self,user):
        with transaction(self.db) as db:
            return tuple((p,n) for p,n in PROJECTS.items() if member_allowed(db,user,p))

    def fixture_sources(self,project):
        result=[]
        for i,(name,mime,data) in enumerate(_fixtures(project),1):
            kind="video" if mime.startswith("video/") else "image"
            result.append(Source(f"{project}-{kind}-{i}",1,name,mime,hashlib.sha256(data).hexdigest(),len(data),f"{project}-task-{i}"))
        return tuple(result)

    def _check_task_access(self,db,session,task):
        self.check_member(session,db)
        row=db.execute("SELECT state,assignee FROM team_sources WHERE project=? AND task_id=?",(session.project_id,task)).fetchone()
        if row is not None and (row["state"]!="READY" or row["assignee"] not in (None,session.user_id)):
            raise PermissionError("MOCK: исходник не допущен или назначен другому сотруднику")

    def list_sources(self,session,query="",media="ALL",*,offset=0,limit=20):
        self.check_member(session)
        if offset<0 or not 1<=limit<=100 or media not in ("ALL","IMAGE","VIDEO"):raise ValueError("Invalid catalog filter")
        from .team_lead import source_descriptor
        entries={s.id:s for s in self.fixture_sources(session.project_id)}
        with transaction(self.db) as db:
            self.check_member(session,db)
            for row in db.execute("SELECT source_id,task_id,name,media_type,sha,size,state,assignee FROM team_sources WHERE project=? ORDER BY source_id",(session.project_id,)):
                if row["state"]=="READY" and row["assignee"] in (None,session.user_id):entries[row["source_id"]]=source_descriptor(row)
                else:entries.pop(row["source_id"],None)
        selected=[s for s in entries.values() if query.casefold() in (s.name+" "+s.id+" "+s.task_id).casefold()
            and (media=="ALL" or s.media_type.split("/")[0].upper()==media)]
        return tuple(selected[offset:offset+limit])

    def _source(self,session,identifier,version):
        if session.replay:
            if session.authority_root!=self.root:raise PermissionError("Foreign replay")
            authorize(session)
        else:self.check_member(session)
        if type(version) is not int or version!=1:raise PermissionError("Unknown source version")
        from .team_lead import source_descriptor
        with transaction(self.db) as db:
            row=db.execute("SELECT source_id,task_id,name,media_type,sha,size,state,assignee FROM team_sources WHERE project=? AND source_id=?",(session.project_id,identifier)).fetchone()
            if row is not None:
                if not session.replay:self._check_task_access(db,session,row["task_id"])
                return source_descriptor(row)
        for source in self.fixture_sources(session.project_id):
            if source.id==identifier:return source
        if isinstance(identifier,str) and identifier.startswith("local-image-"):
            from .source_local import lookup
            return lookup(self,session,identifier)
        if isinstance(identifier,str) and identifier.startswith("local-video-"):
            from .source_local_video import lookup
            return lookup(self,session,identifier)
        raise PermissionError("MOCK: неизвестный или недоступный источник/версия")

    def _task(self,session,task):
        with transaction(self.db) as db:
            self._check_task_access(db,session,task)
            if db.execute("SELECT 1 FROM team_sources WHERE project=? AND task_id=?",(session.project_id,task)).fetchone():return
            if task in {s.task_id for s in self.fixture_sources(session.project_id)}:return
            for table in ("mock_local_images","mock_local_videos"):
                if db.execute(f"SELECT 1 FROM {table} WHERE project=? AND user_id=? AND task_id=?",(session.project_id,session.user_id,task)).fetchone():return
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
            self._check_task_access(db,session,task)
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
        return self.source_bytes(session,source)

    def source_bytes(self,session,source):
        if self._source(session,source.id,source.version)!=source:raise ValueError("Source descriptor mismatch")
        with transaction(self.db) as db:
            row=db.execute("SELECT raw FROM team_sources WHERE project=? AND source_id=?",(session.project_id,source.id)).fetchone()
        data=row["raw"] if row is not None else next((d for n,_,d in _fixtures(session.project_id) if n==source.name),None)
        if data is None:raise ValueError("MOCK: fixture missing")
        verify_bytes(source,data)
        return data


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
