"""SQLite migration/interruption and isolated content storage regression."""
import sqlite3
from contextlib import closing

import pytest

from backend.studio.content_store import ContentStore
from backend.studio.db import transaction
from backend.studio.service import Studio


def test_content_store_deduplicates_and_detects_corruption(tmp_path):
    store = ContentStore(tmp_path / "objects")
    sha = store.put(b"immutable image")
    assert store.put(b"immutable image") == sha
    assert store.read(sha) == b"immutable image"
    assert len(list(store.root.glob("*/*"))) == 1
    with pytest.raises(ValueError):
        store.path_for("../escape")
    store.path_for(sha).write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="checksum"):
        store.read(sha)
    with pytest.raises(ValueError, match="checksum"):
        store.put(b"immutable image")


def test_workspace_migration_and_interruption(tmp_path):
    work = tmp_path / "work"
    with Studio(work) as studio:
        original = studio.get_image("demo-image")
        with sqlite3.connect(studio.db_path) as db:
            db.execute("DROP TABLE semantic_revision_bindings")
            db.execute("DROP TABLE material_taxonomy_bindings")
            db.execute("DROP TABLE project_taxonomy_snapshots")
            db.execute("DROP TABLE desktop_jobs")
            db.execute("PRAGMA user_version=0")
    with Studio(work) as studio:
        assert studio.get_image("demo-image") == original
        studio.start_job_record("job-a", "Import")
        studio.start_job_record("job-b", "Export")
        studio.finish_job_record("job-b", "SUCCEEDED")
    with Studio(work) as studio:
        assert studio.interrupted_job_count() == 1
        assert studio.get_image("demo-image") == original
        with sqlite3.connect(studio.db_path) as db:
            assert db.execute("PRAGMA user_version").fetchone() == (7,)
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            assert {"project_taxonomy_snapshots", "material_taxonomy_bindings", "semantic_revision_bindings"} <= tables
            assert not db.execute("PRAGMA foreign_key_check").fetchall()
            assert dict(db.execute("SELECT id,state FROM desktop_jobs")) == {
                "job-a": "INTERRUPTED_UNVERIFIED", "job-b": "SUCCEEDED"}
            db.execute("PRAGMA user_version=99")
    with pytest.raises(ValueError, match="новее"):
        Studio(work)


@pytest.mark.parametrize("name,version,message", [
    ("studio.sqlite3", 13, "новее"),
    ("mock-authority.sqlite3", 1, "Unsupported MOCK authority"),
    ("mock-authority.sqlite3", 7, "Unsupported MOCK authority"),
])
def test_schema_guard_rejects_unknown_versions_before_application_sql(tmp_path, monkeypatch, name, version, message):
    path = tmp_path / name
    real_connect = sqlite3.connect
    with closing(real_connect(path)) as raw:
        raw.execute("CREATE TABLE marker(value INTEGER)")
        raw.execute("INSERT INTO marker VALUES (42)")
        raw.execute(f"PRAGMA user_version={version}")
        raw.commit()
    before = path.read_bytes()
    statements, opened, modes = [], [], []

    def traced_connect(*args, **kwargs):
        db = real_connect(*args, **kwargs)
        db.set_trace_callback(statements.append)
        opened.append(db)
        modes.append((str(args[0]),kwargs.get("uri",False)))
        return db

    monkeypatch.setattr(sqlite3, "connect", traced_connect)
    for write in (False, True):
        with pytest.raises(ValueError, match=message):
            with transaction(path, write=write):
                pytest.fail("Unsupported schema reached the application transaction")
    assert statements == ["PRAGMA user_version", "PRAGMA user_version"]
    assert len(opened) == 2
    assert modes == [(path.absolute().as_uri()+"?mode=ro",True)]*2
    for db in opened:
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            db.execute("SELECT 1")
    assert path.read_bytes() == before
    with closing(real_connect(path)) as raw:
        assert raw.execute("SELECT value FROM marker").fetchone() == (42,)
        assert raw.execute("PRAGMA user_version").fetchone() == (version,)


@pytest.mark.parametrize("name,versions", [
    ("studio.sqlite3", tuple(range(8))),
    ("mock-authority.sqlite3", (0,)),
])
def test_schema_guard_preserves_current_creation_and_version_ranges(tmp_path, name, versions):
    path = tmp_path / name
    with transaction(path, write=True) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 0
        db.execute("CREATE TABLE marker(value INTEGER)")
    for version in versions:
        with closing(sqlite3.connect(path)) as raw:
            raw.execute(f"PRAGMA user_version={version}")
        with transaction(path, write=True) as db:
            assert db.execute("PRAGMA user_version").fetchone()[0] == version
            db.execute("INSERT INTO marker VALUES (?)", (version,))
    with transaction(path) as db:
        assert [row[0] for row in db.execute("SELECT value FROM marker ORDER BY value")] == list(versions)


@pytest.mark.parametrize("name,current,future,message", [
    ("studio.sqlite3", 7, 13, "новее"),
    ("mock-authority.sqlite3", 0, 1, "Unsupported MOCK authority"),
])
def test_schema_guard_reads_committed_wal_version(tmp_path, monkeypatch, name, current, future, message):
    path = tmp_path / name
    real_connect=sqlite3.connect
    with closing(real_connect(path)) as raw:
        assert raw.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        raw.execute("PRAGMA wal_autocheckpoint=0")
        raw.execute(f"PRAGMA user_version={current}")
        raw.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
        raw.execute(f"PRAGMA user_version={future}")
        assert path.with_name(path.name + "-wal").stat().st_size > 0
        assert int.from_bytes(path.read_bytes()[60:64], "big") == current
        main_before=path.read_bytes()
        wal=path.with_name(path.name+"-wal")
        wal_before=wal.read_bytes()
        modes=[]
        def traced(*args,**kwargs):
            modes.append((str(args[0]),kwargs.get("uri",False)))
            return real_connect(*args,**kwargs)
        monkeypatch.setattr(sqlite3,"connect",traced)
        with pytest.raises(ValueError, match=message):
            with transaction(path, write=True):
                pytest.fail("WAL version was ignored")
        assert modes==[(path.absolute().as_uri()+"?mode=ro",True)]
        assert path.read_bytes()==main_before and wal.read_bytes()==wal_before
        assert raw.execute("PRAGMA user_version").fetchone() == (future,)


def test_mock_authority_future_version_rejected_on_reopen_and_authorize(tmp_path):
    from backend.studio.mock_catalog import MockCatalog, MockSession, authorize

    authority = MockCatalog(tmp_path / "authority")
    with closing(sqlite3.connect(authority.db)) as raw:
        raw.execute("PRAGMA user_version=1")
    before = authority.db.read_bytes()
    with pytest.raises(ValueError, match="Unsupported MOCK authority"):
        MockCatalog(authority.root)
    with pytest.raises(ValueError, match="Unsupported MOCK authority"):
        authorize(MockSession("annotator-a", "plants", authority.root))
    assert authority.db.read_bytes() == before

def test_schema_guard_rechecks_after_readonly_probe(tmp_path,monkeypatch):
    """Simulated external version change in the probe-to-open interval."""
    path=tmp_path/"studio.sqlite3"
    real_connect=sqlite3.connect
    with closing(real_connect(path)) as raw:
        raw.execute("PRAGMA user_version=7")
        raw.commit()
    modes=[]
    def traced(*args,**kwargs):
        mode=kwargs.get("uri",False)
        modes.append(mode)
        if not mode:
            with closing(real_connect(path)) as raw:
                raw.execute("PRAGMA user_version=13")
                raw.commit()
        return real_connect(*args,**kwargs)
    monkeypatch.setattr(sqlite3,"connect",traced)
    with pytest.raises(ValueError,match="новее"):
        with transaction(path,write=True):
            pytest.fail("Future schema reached transaction")
    assert modes==[True,False]


def test_v8_schema_guard_denies_missing_intent_contract_before_mutable_open(tmp_path,monkeypatch):
    path=tmp_path/"studio.sqlite3"
    real_connect=sqlite3.connect
    with closing(real_connect(path)) as db:
        db.execute("PRAGMA user_version=8")
    before=path.read_bytes()
    modes=[]
    def traced(*args,**kwargs):
        modes.append(kwargs.get("uri",False))
        return real_connect(*args,**kwargs)
    monkeypatch.setattr(sqlite3,"connect",traced)
    with pytest.raises(ValueError,match="GEOMETRY_INTENT_SCHEMA_INCOMPLETE"):
        with transaction(path,write=True):
            pytest.fail("Malformed v8 reached mutable runtime")
    assert modes==[True] and path.read_bytes()==before


@pytest.mark.parametrize("damage",["noop_trigger","wrong_table","empty"])
def test_v8_exact_schema_and_anchor_read_only_fence(tmp_path,monkeypatch,damage):
    from backend.studio.db import geometry_intent_schema_statements
    path=tmp_path/"studio.sqlite3"
    real_connect=sqlite3.connect
    with closing(real_connect(path)) as db:
        db.execute("CREATE TABLE annotation_revisions(asset_id TEXT,revision INTEGER,PRIMARY KEY(asset_id,revision))")
        for sql in geometry_intent_schema_statements().values():
            if damage=="wrong_table" and sql.startswith("CREATE TABLE"):
                sql=sql.replace("payload BLOB NOT NULL CHECK(typeof(payload)='blob' AND length(payload)>0)","payload BLOB NOT NULL")
            if damage=="noop_trigger" and "geometry_intent_no_update" in sql:
                sql=sql.replace("SELECT RAISE(ABORT,'Immutable intent')","SELECT 1")
            db.execute(sql)
        if damage!="empty":
            db.execute("INSERT INTO geometry_intent_evidence VALUES ('a',1,?,?)",(b"x","0"*64))
        db.execute("PRAGMA user_version=8");db.commit()
    before=path.read_bytes();modes=[]
    def traced(*args,**kwargs):
        modes.append(kwargs.get("uri",False))
        return real_connect(*args,**kwargs)
    monkeypatch.setattr(sqlite3,"connect",traced)
    with pytest.raises(ValueError,match="GEOMETRY_INTENT_(SCHEMA_MISMATCH|EVIDENCE_EMPTY)"):
        with transaction(path,write=True):pytest.fail("Malformed workspace reached writer")
    assert modes==[True] and path.read_bytes()==before

def test_v9_requires_exact_iste_schema_before_mutable_open(tmp_path,monkeypatch):
    from backend.studio.db import geometry_intent_schema_statements
    path=tmp_path/"studio.sqlite3"
    real_connect=sqlite3.connect
    with closing(real_connect(path)) as db:
        db.execute("CREATE TABLE annotation_revisions(asset_id TEXT,revision INTEGER,PRIMARY KEY(asset_id,revision))")
        for sql in geometry_intent_schema_statements().values():db.execute(sql)
        db.execute("INSERT INTO geometry_intent_evidence VALUES ('a',1,?,?)",(b"x","0"*64))
        db.execute("PRAGMA user_version=9");db.commit()
    before=path.read_bytes();modes=[]
    def traced(*args,**kwargs):
        modes.append(kwargs.get("uri",False))
        return real_connect(*args,**kwargs)
    monkeypatch.setattr(sqlite3,"connect",traced)
    with pytest.raises(ValueError,match="ISTE_REVISION_SCHEMA_INCOMPLETE"):
        with transaction(path,write=True):pytest.fail("Malformed v9 reached writer")
    assert modes==[True] and path.read_bytes()==before
