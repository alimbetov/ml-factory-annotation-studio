"""SQLite migration/interruption and isolated content storage regression."""
import sqlite3
import pytest

from backend.studio.content_store import ContentStore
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
