"""SQLite workspace for the local Mock slice."""
from __future__ import annotations

import io
import sqlite3
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from PIL import Image, ImageDraw

from .images import digest

PROJECT_ID = "demo-project"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


WORKSPACE_SCHEMA_VERSIONS = tuple(range(13))
# Physical versions 10/11/12 retain the geometry families 7/8/9
# with independent legacy MOCK archive digests. Older binaries fence them.
ARCHIVE_SCHEMA_FAMILIES = {10:7,11:8,12:9}
KEYPOINT_SCHEMA_FAMILIES = {13:7,14:8,15:9}
AUTHORITY_SCHEMA_VERSIONS = (0,)


def _require_schema_version(db, supported, message):
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version not in supported:
        raise ValueError(message)
    return version


def workspace_schema_family(db):
    version = db.execute("PRAGMA user_version").fetchone()[0]
    return KEYPOINT_SCHEMA_FAMILIES.get(version,ARCHIVE_SCHEMA_FAMILIES.get(version,version))


def set_workspace_schema_family(db, family):
    if family not in (7,8,9):
        raise ValueError("Unsupported workspace schema family")
    current = db.execute("PRAGMA user_version").fetchone()[0]
    if current in KEYPOINT_SCHEMA_FAMILIES:
        if family<KEYPOINT_SCHEMA_FAMILIES[current]:
            raise ValueError("KEYPOINT_SCHEMA_DOWNGRADE")
        db.execute(f"PRAGMA user_version={family+6}")
    else:
        db.execute(f"PRAGMA user_version={family+3 if current in ARCHIVE_SCHEMA_FAMILIES else family}")


def mock_archive_schema_statements():
    return {
        **{f"mock_submissions_archive_no_{action.lower()}":f"""CREATE TRIGGER mock_submissions_archive_no_{action.lower()}
            BEFORE {action} ON mock_submissions
            BEGIN SELECT RAISE(ABORT,'Immutable MOCK archive'); END""" for action in ("UPDATE","DELETE")},
        "mock_submissions_archive_no_replace": """CREATE TRIGGER mock_submissions_archive_no_replace
            BEFORE INSERT ON mock_submissions WHEN EXISTS(
                SELECT 1 FROM mock_submissions WHERE project_id=NEW.project_id AND idempotency_key=NEW.idempotency_key)
            BEGIN SELECT RAISE(ABORT,'Immutable MOCK archive'); END""",
        "mock_submissions_archive_require_sha": """CREATE TRIGGER mock_submissions_archive_require_sha
            BEFORE INSERT ON mock_submissions WHEN NEW.archive_sha IS NULL OR
                typeof(NEW.archive_sha)!='text' OR length(NEW.archive_sha)!=64 OR NEW.archive_sha GLOB '*[^0-9a-f]*'
            BEGIN SELECT RAISE(ABORT,'MOCK archive SHA-256 required'); END""",
    }


def verify_mock_archive_schema(db, version):
    """Reject a missing or downgraded extension before mutable open."""
    columns = {r[1]:tuple(r[2:]) for r in db.execute("PRAGMA table_info(mock_submissions)")}
    triggers = dict(db.execute("SELECT name,sql FROM sqlite_master WHERE type='trigger' AND tbl_name='mock_submissions'"))
    expected = mock_archive_schema_statements()
    extended = version in ARCHIVE_SCHEMA_FAMILIES or version in KEYPOINT_SCHEMA_FAMILIES
    if not extended:
        if "archive_sha" in columns or set(expected)&set(triggers):
            raise ValueError("MOCK_ARCHIVE_SCHEMA_VERSION")
        return False
    def normalized(sql):return " ".join(sql.strip().rstrip(";").split())
    if (columns.get("archive_sha") != ("TEXT",0,None,0)
            or set(triggers)!=set(expected)
            or any(not triggers[name] or normalized(triggers[name])!=normalized(sql) for name,sql in expected.items())):
        raise ValueError("MOCK_ARCHIVE_SCHEMA_INCOMPLETE")
    return True


def migrate_mock_archive_digest(db):
    """Caller owns the write transaction; do not attest historical archives."""
    if not db.in_transaction:
        raise ValueError("MOCK archive migration requires transaction")
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if verify_mock_archive_schema(db,version):
        return
    if version not in (7,8,9):
        raise ValueError("MOCK_ARCHIVE_SCHEMA_VERSION")
    db.execute("ALTER TABLE mock_submissions ADD COLUMN archive_sha TEXT")
    for sql in mock_archive_schema_statements().values():
        db.execute(sql)
    db.execute(f"PRAGMA user_version={version+3}")
    verify_mock_archive_schema(db,version+3)


def geometry_intent_schema_statements():
    """Existing v8 physical contract, shared by creation and attestation."""
    return {
        "geometry_intent_evidence": """CREATE TABLE IF NOT EXISTS geometry_intent_evidence (
        asset_id TEXT NOT NULL, revision INTEGER NOT NULL,
        payload BLOB NOT NULL CHECK(typeof(payload)='blob' AND length(payload)>0),
        payload_sha TEXT NOT NULL,
        PRIMARY KEY(asset_id,revision),
        FOREIGN KEY(asset_id,revision) REFERENCES annotation_revisions(asset_id,revision))""",
        **{f"geometry_intent_no_{action.lower()}":f"""CREATE TRIGGER IF NOT EXISTS geometry_intent_no_{action.lower()}
            BEFORE {action} ON geometry_intent_evidence
            BEGIN SELECT RAISE(ABORT,'Immutable intent'); END""" for action in ("UPDATE","DELETE")},
        "geometry_intent_no_replace": """CREATE TRIGGER IF NOT EXISTS geometry_intent_no_replace
        BEFORE INSERT ON geometry_intent_evidence WHEN EXISTS(
            SELECT 1 FROM geometry_intent_evidence
            WHERE asset_id=NEW.asset_id AND revision=NEW.revision)
        BEGIN SELECT RAISE(ABORT,'Immutable intent'); END"""
    }


def verify_geometry_intent_schema(db):
    """Compare actual SQLite DDL, not names alone; no mutation of the DB.

    SQLite strips IF NOT EXISTS from sqlite_master.sql. Ignore whitespace
    only; do not accept a same-named no-op trigger or altered constraints.
    """
    def normalized(sql):
        return " ".join(sql.replace(" IF NOT EXISTS ", " ").strip().rstrip(";").split())
    expected=geometry_intent_schema_statements()
    rows={name:(kind,table,sql) for name,kind,table,sql in db.execute("""SELECT name,type,tbl_name,sql
        FROM sqlite_master WHERE name='geometry_intent_evidence'
        OR (type='trigger' AND tbl_name='geometry_intent_evidence')""")}
    if set(rows)!=set(expected):
        raise ValueError("GEOMETRY_INTENT_SCHEMA_INCOMPLETE")
    for name,sql in expected.items():
        kind,table,actual=rows[name]
        if (kind!=("table" if name=="geometry_intent_evidence" else "trigger")
                or table!="geometry_intent_evidence" or not actual
                or normalized(actual)!=normalized(sql)):
            raise ValueError("GEOMETRY_INTENT_SCHEMA_MISMATCH: "+name)


def require_geometry_intent_anchor(db):
    """A committed runtime migration always publishes at least one claim set."""
    if not db.execute("SELECT 1 FROM geometry_intent_evidence LIMIT 1").fetchone():
        raise ValueError("GEOMETRY_INTENT_EVIDENCE_EMPTY")



def iste_revision_schema_statements():
    """v9 immutable operation evidence; one exact record per revision."""
    return {
        "iste_revision_evidence": """CREATE TABLE IF NOT EXISTS iste_revision_evidence (
        asset_id TEXT NOT NULL, revision INTEGER NOT NULL,
        payload BLOB NOT NULL CHECK(typeof(payload)='blob' AND length(payload)>0 AND length(payload)<=16777216),
        payload_sha TEXT NOT NULL,
        PRIMARY KEY(asset_id,revision),
        FOREIGN KEY(asset_id,revision) REFERENCES geometry_intent_evidence(asset_id,revision))""",
        **{f"iste_revision_no_{action.lower()}":f"""CREATE TRIGGER IF NOT EXISTS iste_revision_no_{action.lower()}
            BEFORE {action} ON iste_revision_evidence
            BEGIN SELECT RAISE(ABORT,'Immutable ISTE revision evidence'); END""" for action in ("UPDATE","DELETE")},
        "iste_revision_no_replace": """CREATE TRIGGER IF NOT EXISTS iste_revision_no_replace
        BEFORE INSERT ON iste_revision_evidence WHEN EXISTS(
            SELECT 1 FROM iste_revision_evidence
            WHERE asset_id=NEW.asset_id AND revision=NEW.revision)
        BEGIN SELECT RAISE(ABORT,'Immutable ISTE revision evidence'); END"""
    }


def _verify_keypoint_iste_successor(db,identifier,number):
    """Structural R9-only exception, not operation replay or training approval.

    Gaps are legal only for verified point-only successors of the preceding operation.
    Each successor pins the last actual operation. Full typed and historical operation replay is still required
    by the explicit snapshot consumer before publication/reopen.
    """
    from .training_class_mapping import canonical,json_object,require
    from .cv2d_task_policy import MAX_BYTES,MAX_SET_BYTES
    from .cv2d_keypoint_policy import MASK_EVIDENCE_VERSION
    error="ISTE_REVISION_EVIDENCE_GAP"
    require(db.execute("PRAGMA user_version").fetchone()[0]==15,error)
    chain=db.execute("""SELECT revision,payload_sha FROM iste_revision_evidence
        WHERE asset_id=? AND revision<? ORDER BY revision DESC LIMIT 1""",(identifier,number)).fetchone()
    require(chain is not None and chain[0]<number,error)
    anchor=chain[0]
    revisions=db.execute("""SELECT status,objects_json FROM annotation_revisions
        WHERE asset_id=? AND revision IN (?,?) ORDER BY revision""",
        (identifier,number-1,number)).fetchall()
    require(len(revisions)==2,error)
    old,new=revisions
    require(old[0]==new[0]=="DRAFT" and old[1]==new[1],error)
    def evidence(table,column,maximum,revision):
        sha_column="evidence_sha" if column=="evidence" else "payload_sha"
        descriptor=db.execute(f"""SELECT typeof({column}),length({column}) FROM {table}
            WHERE asset_id=? AND revision=?""",(identifier,revision)).fetchone()
        require(descriptor is not None and descriptor[0]=="blob"
                and 0<descriptor[1]<=maximum,error)
        raw,sha=db.execute(f"SELECT {column},{sha_column} FROM {table} WHERE asset_id=? AND revision=?",
                           (identifier,revision)).fetchone()
        require(digest(raw)==sha,error)
        value=json_object(raw)
        require(canonical(value)==raw,error)
        return value,sha
    anchor_task,old_task=evidence("cv2d_revision_drafts","evidence",MAX_SET_BYTES,anchor)
    current,_=evidence("cv2d_revision_drafts","evidence",MAX_SET_BYTES,number)
    old_intent,old_sha=evidence("geometry_intent_evidence","payload",MAX_BYTES,anchor)
    new_intent,new_sha=evidence("geometry_intent_evidence","payload",MAX_BYTES,number)
    expected={"revision":anchor,"isteEvidenceSha256":chain[1],
              "taskEvidenceSha256":old_task,"geometryIntentSha256":old_sha}
    if anchor_task.get("schemaVersion")==MASK_EVIDENCE_VERSION:
        from .cv2d_revision_draft import joint_iste_anchor
        _,base_sha=evidence("cv2d_revision_drafts","evidence",MAX_SET_BYTES,anchor-1)
        expected=joint_iste_anchor(anchor,chain[1],base_sha,old_sha)
        require(anchor_task.get("isteAncestor")==expected,error)
    require(current.get("schemaVersion")==MASK_EVIDENCE_VERSION
            and canonical(current.get("isteAncestor"))==canonical(expected)
            and current.get("geometryIntentSha256")==new_sha
            and old_intent.get("annotationRevision")==anchor
            and new_intent.get("annotationRevision")==number
            and canonical(old_intent.get("objects"))==canonical(new_intent.get("objects")),error)


def verify_iste_revision_schema(db):
    def normalized(sql):
        return " ".join(sql.replace(" IF NOT EXISTS "," ").strip().rstrip(";").split())
    expected=iste_revision_schema_statements()
    rows={name:(kind,table,sql) for name,kind,table,sql in db.execute("""SELECT name,type,tbl_name,sql
        FROM sqlite_master WHERE name='iste_revision_evidence'
        OR (type='trigger' AND tbl_name='iste_revision_evidence')""")}
    if set(rows)!=set(expected):
        raise ValueError("ISTE_REVISION_SCHEMA_INCOMPLETE")
    for name,sql in expected.items():
        kind,table,actual=rows[name]
        if (kind!=("table" if name=="iste_revision_evidence" else "trigger")
                or table!="iste_revision_evidence" or not actual or normalized(actual)!=normalized(sql)):
            raise ValueError("ISTE_REVISION_SCHEMA_MISMATCH: "+name)
    if not db.execute("SELECT 1 FROM iste_revision_evidence LIMIT 1").fetchone():
        raise ValueError("ISTE_REVISION_EVIDENCE_EMPTY")
    # Geometry-changing revisions must retain their actual operation rows.
    # Only explicitly typed R9 point-only successors may bridge actual operation rows.
    for gap in db.execute("""SELECT r.asset_id,r.revision,r.status FROM annotation_revisions r
        JOIN (SELECT asset_id,MIN(revision) AS first_revision FROM iste_revision_evidence GROUP BY asset_id) f
        ON f.asset_id=r.asset_id AND r.revision>=f.first_revision
        LEFT JOIN iste_revision_evidence e ON e.asset_id=r.asset_id AND e.revision=r.revision
        WHERE e.asset_id IS NULL OR r.status!='DRAFT'"""):
        if gap[2]!="DRAFT" or db.execute("PRAGMA user_version").fetchone()[0]!=15:
            raise ValueError("ISTE_REVISION_EVIDENCE_GAP")
        _verify_keypoint_iste_successor(db,gap[0],gap[1])


def verify_geometry_intent_lifecycle(db,identifier=None):
    """Check known evidence-chain coverage in one caller-owned snapshot.

    No claim of detecting an entirely removed per-asset chain, or first
    missing record with no surviving earlier anchor. Restore must also pin
    the independent expected backup SHA.
    """
    if workspace_schema_family(db) not in (8,9):
        raise ValueError("GEOMETRY_INTENT_CANDIDATE_REQUIRES_V8")
    params=() if identifier is None else (identifier,)
    scope="" if identifier is None else " WHERE asset_id=?"
    if db.execute("SELECT 1 FROM geometry_intent_evidence"+scope+" LIMIT 1",params).fetchone() is None:
        return
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cv2d_revision_drafts'").fetchone() is None:
        raise ValueError("Geometry Intent missing exact Task Evidence")
    where="" if identifier is None else " AND i.asset_id=?"
    if db.execute("""SELECT 1 FROM geometry_intent_evidence i
        LEFT JOIN cv2d_revision_drafts d ON d.asset_id=i.asset_id AND d.revision=i.revision
        WHERE d.asset_id IS NULL"""+where+" LIMIT 1",params).fetchone():
        raise ValueError("Geometry Intent missing exact Task Evidence")
    if db.execute("""SELECT 1 FROM annotation_revisions r
        JOIN (SELECT asset_id,MIN(revision) AS first_revision
              FROM geometry_intent_evidence"""+scope+""" GROUP BY asset_id) f
        ON f.asset_id=r.asset_id AND r.revision>=f.first_revision
        LEFT JOIN geometry_intent_evidence i
        ON i.asset_id=r.asset_id AND i.revision=r.revision
        WHERE i.asset_id IS NULL OR r.status!='DRAFT' LIMIT 1""",params).fetchone():
        raise ValueError("Geometry Intent lifecycle gap")


def has_geometry_intent(db,identifier):
    return (workspace_schema_family(db) in (8,9)
            and db.execute("SELECT 1 FROM geometry_intent_evidence WHERE asset_id=? LIMIT 1",
                           (identifier,)).fetchone() is not None)


def _check_runtime_schema(db, name, *, keypoint_readonly=False):
    if name == "studio.sqlite3":
        supported=tuple(KEYPOINT_SCHEMA_FAMILIES) if keypoint_readonly else WORKSPACE_SCHEMA_VERSIONS
        physical=_require_schema_version(db,supported,"Версия workspace новее поддерживаемой")
        verify_mock_archive_schema(db,physical)
        version=KEYPOINT_SCHEMA_FAMILIES.get(physical,ARCHIVE_SCHEMA_FAMILIES.get(physical,physical))
        if version in (8,9):
            verify_geometry_intent_schema(db)
            require_geometry_intent_anchor(db)
        elif db.execute("SELECT 1 FROM sqlite_master WHERE name='geometry_intent_evidence'").fetchone():
            # A legacy version must not hide committed v8/v9 evidence.
            # Reject before mutable open, as the restore verifier already does.
            raise ValueError("GEOMETRY_INTENT_SCHEMA_VERSION")
        if version==9:
            verify_iste_revision_schema(db)
        elif db.execute("SELECT 1 FROM sqlite_master WHERE name='iste_revision_evidence'").fetchone():
            raise ValueError("ISTE_REVISION_SCHEMA_VERSION")
    elif name == "mock-authority.sqlite3":
        _require_schema_version(db,(1,) if keypoint_readonly else AUTHORITY_SCHEMA_VERSIONS,
                                "Unsupported MOCK authority schema version")


_preview_readonly = ContextVar("preview_readonly", default=False)


def preview_readonly_active():
    return _preview_readonly.get()


@contextmanager
def preview_readonly_scope():
    """Fail closed for nested Studio database consumers in this context."""
    token = _preview_readonly.set(True)
    try:
        yield
    finally:
        _preview_readonly.reset(token)


_keypoint_read_paths = ContextVar("keypoint_read_paths", default=frozenset())


def keypoint_readonly_path(path):
    return preview_readonly_active() and Path(path).absolute() in _keypoint_read_paths.get()


@contextmanager
def keypoint_readonly_scope(workspace_db, authority_db):
    """Permit only the exact isolated pair, only through read-only SQLite.

    No legacy caller gains a writable capability or a wider schema allowlist.
    """
    paths=frozenset(Path(p).absolute() for p in (workspace_db,authority_db))
    if (len(paths)!=2 or {p.name for p in paths}!={"studio.sqlite3","mock-authority.sqlite3"}
            or any(not p.is_file() or p.is_symlink() or p.resolve()!=p for p in paths)):
        raise ValueError("KEYPOINT_READ_PAIR")
    token=_keypoint_read_paths.set(paths)
    try:
        with preview_readonly_scope():
            yield
    finally:
        _keypoint_read_paths.reset(token)


def connect(path: Path) -> sqlite3.Connection:
    path = Path(path)
    name = path.name
    if preview_readonly_active():
        db = sqlite3.connect(path.absolute().as_uri()+"?mode=ro",
                             uri=True, timeout=10, isolation_level=None)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only=ON")
            _check_runtime_schema(db,name,keypoint_readonly=keypoint_readonly_path(path))
            return db
        except Exception:
            db.close()
            raise
    # Existing canonical DBs must pass a read-only SQLite view before any
    # read-write connection. Do not inspect only the file header or use
    # immutable=1: committed user_version may still reside in the WAL.
    # SQLite may need WAL/SHM sidecar coordination even in read-only mode.
    if name in ("studio.sqlite3", "mock-authority.sqlite3") and path.exists():
        probe = sqlite3.connect(path.absolute().as_uri()+"?mode=ro",
                                uri=True, timeout=10, isolation_level=None)
        try:
            _check_runtime_schema(probe, name)
        finally:
            probe.close()
    db = sqlite3.connect(path, timeout=10, isolation_level=None)
    try:
        # Recheck before application SQL. This is not an exclusive migration
        # lease, a guarantee against concurrent external writers, or a fence
        # for historical executables that do not implement this check.
        _check_runtime_schema(db, name)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=10000")
        db.execute("PRAGMA synchronous=FULL")
        return db
    except Exception:
        db.close()
        raise


@contextmanager
def transaction(path: Path, *, write: bool = False) -> Iterator[sqlite3.Connection]:
    if write and preview_readonly_active():
        raise PermissionError("COCO_PREVIEW_WRITE_FORBIDDEN")
    db = connect(path)
    try:
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        _check_runtime_schema(db,Path(path).name,keypoint_readonly=keypoint_readonly_path(path))
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@contextmanager
def _keypoint_write_transaction(path: Path, *, lock):
    """Private scoped R9 writer; ordinary connect/transaction remain fenced.

    Caller holds the workspace FileLock and has verified the restored pair.
    Only the already-existing selected workspace can be opened read-write.
    """
    path=Path(path)
    if (path.name!="studio.sqlite3" or not keypoint_readonly_path(path)
            or not lock.is_locked or Path(lock.lock_file)!=path.parent/".studio.lock"):
        raise PermissionError("KEYPOINT_WRITE_SCOPE_REQUIRED")
    with transaction(path):
        pass
    db=sqlite3.connect(path.absolute().as_uri()+"?mode=rw",uri=True,timeout=10,isolation_level=None)
    try:
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=10000")
        db.execute("PRAGMA synchronous=FULL")
        _check_runtime_schema(db,path.name,keypoint_readonly=True)
        physical=db.execute("PRAGMA user_version").fetchone()[0]
        # Offline snapshots are closed DELETE-mode SQLite files. Restore keeps
        # those bytes exact; before the first subsequent edit restore the
        # ordinary WAL runtime configuration so an interrupted writer can be
        # reopened through the existing read-only fence without a hot journal.
        if db.execute("PRAGMA journal_mode=WAL").fetchone()[0].lower()!="wal":
            raise ValueError("KEYPOINT_WAL_REQUIRED")
        db.execute("BEGIN IMMEDIATE")
        _check_runtime_schema(db,path.name,keypoint_readonly=True)
        if db.execute("PRAGMA user_version").fetchone()[0]!=physical:
            raise ValueError("KEYPOINT_SCHEMA_CHANGED")
        yield db
        _check_runtime_schema(db,path.name,keypoint_readonly=True)
        if db.execute("PRAGMA user_version").fetchone()[0]!=physical:
            raise ValueError("KEYPOINT_SCHEMA_CHANGED")
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def protect_cv2d_drafts(db):
    """Protect optional draft evidence, including SQLite REPLACE semantics."""
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cv2d_revision_drafts'").fetchone() is None:
        return
    for action in ("UPDATE","DELETE"):
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS cv2d_revision_drafts_no_{action.lower()}
            BEFORE {action} ON cv2d_revision_drafts
            BEGIN SELECT RAISE(ABORT,'Immutable Universal2D draft evidence'); END""")
    # REPLACE deletes conflicting rows without DELETE triggers when
    # recursive_triggers is OFF. Reject the conflicting INSERT itself.
    db.execute("""CREATE TRIGGER IF NOT EXISTS cv2d_revision_drafts_no_replace
        BEFORE INSERT ON cv2d_revision_drafts
        WHEN EXISTS (SELECT 1 FROM cv2d_revision_drafts
            WHERE asset_id=NEW.asset_id AND revision=NEW.revision)
        BEGIN SELECT RAISE(ABORT,'Immutable Universal2D draft evidence'); END""")


def demo_png() -> bytes:
    image = Image.new("RGB", (960, 600), "#d9e6dc")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((20, 20, 940, 580), radius=24, fill="#b8cbb8")
    draw.ellipse((125, 110, 430, 435), fill="#4e865e", outline="#376d4b", width=8)
    draw.ellipse((525, 165, 825, 470), fill="#c6814e", outline="#a7623f", width=8)
    draw.line((275, 155, 300, 390), fill="#d4e8bc", width=6)
    draw.line((670, 205, 690, 425), fill="#f3d1a2", width=6)
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def initialize(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = connect(path)
    try:
        version=_require_schema_version(db, WORKSPACE_SCHEMA_VERSIONS, "Версия workspace новее поддерживаемой")
        if version in (8,9,11,12):
            # Never run the legacy geometry-family bootstrap.
            db.execute("BEGIN IMMEDIATE")
            _check_runtime_schema(db,path.name)
            if db.execute("PRAGMA user_version").fetchone()[0]!=version:
                raise ValueError("WORKSPACE_SCHEMA_CHANGED")
            db.execute("UPDATE desktop_jobs SET state='INTERRUPTED_UNVERIFIED',finished_at=? WHERE state='RUNNING'",(utc_now(),))
            db.commit()
            return
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
            BEGIN IMMEDIATE;
            CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS assets (
                id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
                name TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('CANONICAL_IMAGE','AUGMENTED_IMAGE')),
                source_id TEXT NOT NULL, source_blob BLOB, source_sha TEXT, source_format TEXT,
                canonical_blob BLOB NOT NULL, canonical_sha TEXT NOT NULL,
                width INTEGER NOT NULL, height INTEGER NOT NULL, group_id TEXT NOT NULL,
                parent_id TEXT REFERENCES assets(id), parent_revision INTEGER, operation TEXT,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS assets_project_created_idx ON assets(project_id,created_at,id);
            CREATE INDEX IF NOT EXISTS assets_project_source_idx ON assets(project_id,source_sha,created_at,id);
            CREATE INDEX IF NOT EXISTS assets_augmentation_family_idx ON assets(project_id,parent_id,parent_revision,kind);
            CREATE TABLE IF NOT EXISTS annotation_revisions (
                asset_id TEXT NOT NULL REFERENCES assets(id), revision INTEGER NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('DRAFT','APPROVED')),
                objects_json TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL,
                PRIMARY KEY(asset_id, revision)
            );
            CREATE TABLE IF NOT EXISTS discarded_derivatives (
                asset_id TEXT PRIMARY KEY REFERENCES assets(id),
                revision INTEGER NOT NULL,
                discarded_at TEXT NOT NULL,
                FOREIGN KEY(asset_id,revision) REFERENCES annotation_revisions(asset_id,revision)
            );
            CREATE TRIGGER IF NOT EXISTS discarded_derivatives_no_update
                BEFORE UPDATE ON discarded_derivatives BEGIN SELECT RAISE(ABORT,'Immutable discard record'); END;
            CREATE TRIGGER IF NOT EXISTS discarded_derivatives_no_delete
                BEFORE DELETE ON discarded_derivatives BEGIN SELECT RAISE(ABORT,'Immutable discard record'); END;
            CREATE TRIGGER IF NOT EXISTS discarded_derivatives_no_revision
                BEFORE INSERT ON annotation_revisions
                WHEN EXISTS (SELECT 1 FROM discarded_derivatives WHERE asset_id=NEW.asset_id)
                BEGIN SELECT RAISE(ABORT,'Discarded derivative'); END;
            CREATE TABLE IF NOT EXISTS discarded_assets (
                asset_id TEXT PRIMARY KEY REFERENCES assets(id),
                revision INTEGER NOT NULL,
                discarded_at TEXT NOT NULL,
                FOREIGN KEY(asset_id,revision) REFERENCES annotation_revisions(asset_id,revision)
            );
            CREATE TRIGGER IF NOT EXISTS discarded_assets_no_update
                BEFORE UPDATE ON discarded_assets BEGIN SELECT RAISE(ABORT,'Immutable discard record'); END;
            CREATE TRIGGER IF NOT EXISTS discarded_assets_no_delete
                BEFORE DELETE ON discarded_assets BEGIN SELECT RAISE(ABORT,'Immutable discard record'); END;
            CREATE TRIGGER IF NOT EXISTS discarded_assets_no_revision
                BEFORE INSERT ON annotation_revisions
                WHEN EXISTS (SELECT 1 FROM discarded_assets WHERE asset_id=NEW.asset_id)
                BEGIN SELECT RAISE(ABORT,'Discarded asset'); END;
            CREATE TABLE IF NOT EXISTS mock_submissions (
                project_id TEXT NOT NULL REFERENCES projects(id), idempotency_key TEXT NOT NULL,
                snapshot_hash TEXT NOT NULL, receipt TEXT NOT NULL, archive BLOB NOT NULL,
                created_at TEXT NOT NULL, PRIMARY KEY(project_id,idempotency_key)
            );
            CREATE TABLE IF NOT EXISTS desktop_jobs (
                id TEXT PRIMARY KEY, label TEXT NOT NULL,
                state TEXT NOT NULL CHECK(state IN ('RUNNING','SUCCEEDED','CANCELLED','FAILED','INTERRUPTED_UNVERIFIED')),
                created_at TEXT NOT NULL, finished_at TEXT
            );
            CREATE TABLE IF NOT EXISTS content_publications (
                sha TEXT PRIMARY KEY,
                state TEXT NOT NULL CHECK(state IN ('INTENT','WRITTEN','PUBLISHED','COMMITTED')),
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS preparation_recipes (
                asset_id TEXT PRIMARY KEY REFERENCES assets(id),
                parent_id TEXT NOT NULL REFERENCES assets(id),
                recipe_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS taxonomy_categories (
                id TEXT PRIMARY KEY, coco_id INTEGER NOT NULL UNIQUE, name TEXT NOT NULL COLLATE NOCASE UNIQUE,
                supercategory TEXT NOT NULL, introduced_version INTEGER NOT NULL
            );
            INSERT OR IGNORE INTO taxonomy_categories VALUES ('class-1',1,'Объект 1','object',1);
            INSERT OR IGNORE INTO taxonomy_categories VALUES ('class-2',2,'Объект 2','object',1);
            CREATE TABLE IF NOT EXISTS revision_taxonomy (
                asset_id TEXT NOT NULL, revision INTEGER NOT NULL, taxonomy_version INTEGER NOT NULL,
                PRIMARY KEY(asset_id,revision),
                FOREIGN KEY(asset_id,revision) REFERENCES annotation_revisions(asset_id,revision)
            );
            INSERT OR IGNORE INTO revision_taxonomy SELECT asset_id,revision,1 FROM annotation_revisions;
            CREATE TABLE IF NOT EXISTS augmentation_recipes (
                asset_id TEXT PRIMARY KEY REFERENCES assets(id), recipe_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS video_sources (
                id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
                name TEXT NOT NULL, source_sha TEXT NOT NULL, size_bytes INTEGER NOT NULL,
                group_id TEXT NOT NULL, container TEXT NOT NULL, codec TEXT NOT NULL,
                metadata_json TEXT NOT NULL, source_blob BLOB NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS video_frames (
                asset_id TEXT PRIMARY KEY REFERENCES assets(id),
                video_id TEXT NOT NULL REFERENCES video_sources(id),
                decoded_index INTEGER NOT NULL, frame_sha TEXT NOT NULL,
                frame_blob BLOB NOT NULL, metadata_json TEXT NOT NULL,
                UNIQUE(video_id, decoded_index)
            );
            CREATE TABLE IF NOT EXISTS project_taxonomy_snapshots (
                project_id TEXT NOT NULL, taxonomy_id TEXT NOT NULL, version TEXT NOT NULL,
                sha TEXT NOT NULL, size INTEGER NOT NULL, payload BLOB NOT NULL,
                PRIMARY KEY(project_id,taxonomy_id,version)
            );
            CREATE TABLE IF NOT EXISTS material_taxonomy_bindings (
                asset_id TEXT PRIMARY KEY REFERENCES assets(id),
                project_id TEXT NOT NULL, taxonomy_id TEXT NOT NULL, version TEXT NOT NULL,
                sha TEXT NOT NULL, canonical_sha TEXT NOT NULL, source_sha TEXT NOT NULL,
                material_json TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL,
                FOREIGN KEY(project_id,taxonomy_id,version)
                    REFERENCES project_taxonomy_snapshots(project_id,taxonomy_id,version)
            );
            CREATE TABLE IF NOT EXISTS semantic_revision_bindings (
                asset_id TEXT NOT NULL, revision INTEGER NOT NULL,
                project_id TEXT NOT NULL, taxonomy_id TEXT NOT NULL, version TEXT NOT NULL,
                sha TEXT NOT NULL, canonical_sha TEXT NOT NULL, material_json TEXT NOT NULL,
                PRIMARY KEY(asset_id,revision),
                FOREIGN KEY(asset_id,revision) REFERENCES annotation_revisions(asset_id,revision),
                FOREIGN KEY(project_id,taxonomy_id,version)
                    REFERENCES project_taxonomy_snapshots(project_id,taxonomy_id,version)
            );
            CREATE TABLE IF NOT EXISTS ai_acceptance_events (
                asset_id TEXT NOT NULL, revision INTEGER NOT NULL, proposal_id TEXT NOT NULL,
                evidence_json TEXT NOT NULL, evidence_sha TEXT NOT NULL,
                PRIMARY KEY(asset_id,revision), UNIQUE(asset_id,proposal_id),
                FOREIGN KEY(asset_id,revision) REFERENCES annotation_revisions(asset_id,revision)
            );
            CREATE TRIGGER IF NOT EXISTS ai_acceptance_events_no_update
                BEFORE UPDATE ON ai_acceptance_events
                BEGIN SELECT RAISE(ABORT,'Immutable AI acceptance evidence'); END;
            CREATE TRIGGER IF NOT EXISTS ai_acceptance_events_no_delete
                BEFORE DELETE ON ai_acceptance_events
                BEGIN SELECT RAISE(ABORT,'Immutable AI acceptance evidence'); END;
            CREATE TABLE IF NOT EXISTS mask_operation_events (
                asset_id TEXT NOT NULL, revision INTEGER NOT NULL,
                evidence_json TEXT NOT NULL, evidence_sha TEXT NOT NULL,
                PRIMARY KEY(asset_id,revision),
                FOREIGN KEY(asset_id,revision) REFERENCES annotation_revisions(asset_id,revision)
            );
            CREATE TRIGGER IF NOT EXISTS mask_operation_events_no_update
                BEFORE UPDATE ON mask_operation_events
                BEGIN SELECT RAISE(ABORT,'Immutable mask operation evidence'); END;
            CREATE TRIGGER IF NOT EXISTS mask_operation_events_no_delete
                BEFORE DELETE ON mask_operation_events
                BEGIN SELECT RAISE(ABORT,'Immutable mask operation evidence'); END;
        """)
        set_workspace_schema_family(db,7)
        protect_cv2d_drafts(db)
        now = utc_now()
        db.execute("UPDATE desktop_jobs SET state='INTERRUPTED_UNVERIFIED',finished_at=? WHERE state='RUNNING'", (now,))
        db.execute("INSERT OR IGNORE INTO projects VALUES (?,?,?)", (PROJECT_ID, "Демонстрационный проект", now))
        if db.execute("SELECT COUNT(*) FROM assets WHERE project_id=?", (PROJECT_ID,)).fetchone()[0] == 0:
            image = demo_png()
            image_hash = digest(image)
            db.execute("""INSERT INTO assets
                (id,project_id,name,kind,source_id,source_blob,source_sha,source_format,
                 canonical_blob,canonical_sha,width,height,group_id,parent_id,parent_revision,operation,created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                ("demo-image", PROJECT_ID, "Демонстрационное изображение", "CANONICAL_IMAGE", "demo-source",
                 image, image_hash, "PNG", image, image_hash, 960, 600, "demo-group", None, None, None, now))
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def latest_revision(db: sqlite3.Connection, asset_id: str) -> sqlite3.Row | None:
    return db.execute("SELECT * FROM annotation_revisions WHERE asset_id=? ORDER BY revision DESC LIMIT 1", (asset_id,)).fetchone()
