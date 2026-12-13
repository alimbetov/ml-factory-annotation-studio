"""Fault injection at durable boundaries; no power-loss equivalence claim."""
import sqlite3
import pytest
from backend.studio.service import Studio
from backend.studio.images import digest


@pytest.mark.parametrize("boundary",["INTENT","WRITTEN","PUBLISHED","COMMITTED"])
def test_replay_publication_boundary(tmp_path,boundary):
    work=tmp_path/"work"
    with Studio(work) as studio:
        original=studio.get_image("demo-image")
        sha=digest(original)
        def fail(state):
            if state==boundary:
                raise RuntimeError("injected")
        with pytest.raises(RuntimeError,match="injected"):
            studio.content.mirror(failure_hook=fail)
        with sqlite3.connect(studio.db_path) as db:
            assert db.execute("SELECT state FROM content_publications WHERE sha=?",(sha,)).fetchone()==(boundary,)
    with Studio(work) as studio:
        assert studio.mirror_workspace()==1
        assert studio.content.incomplete()==0
        assert studio.content.store.read(sha)==original
        assert studio.get_image("demo-image")==original
        assert studio.mirror_workspace()==1
        studio.content.store.path_for(sha).write_bytes(b"corrupt")
        with pytest.raises(ValueError,match="checksum"):
            studio.get_image("demo-image")
        with pytest.raises(ValueError,match="checksum"):
            studio.mirror_workspace()


def test_sqlite_backup_remains_self_contained(tmp_path):
    with Studio(tmp_path/"work") as studio:
        original=studio.get_image("demo-image")
        studio.mirror_workspace()
        backup=tmp_path/"backup.sqlite3"
        studio.backup_workspace(backup)
    restored=tmp_path/"restored"
    restored.mkdir()
    (restored/"studio.sqlite3").write_bytes(backup.read_bytes())
    with Studio(restored) as studio:
        assert studio.get_image("demo-image")==original
        assert studio.mirror_workspace()==1
        assert studio.content.store.read(digest(original))==original
