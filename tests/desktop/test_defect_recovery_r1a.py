import pytest
from backend.studio.service import Studio
from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
from backend.studio.db import transaction

def test_no_overwrite_and_cross_scope(tmp_path):
    authority=MockCatalog(tmp_path/"authority")
    with Studio(workspace_for(authority.root,MockSession("annotator-a","plants"))) as studio:
        with Studio(workspace_for(authority.root,MockSession("annotator-b","plants"))) as other:
            for path in (authority.db,other.db_path,other.workspace/"new.zip",authority.root/"new.zip"):
                with pytest.raises(ValueError):studio.write_export(path,b"not a database")
            assert other.get_image("demo-image")
            with transaction(authority.db) as db:assert db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
        target=tmp_path/"existing.zip";target.write_bytes(b"original")
        with pytest.raises(ValueError):studio.write_export(target,b"replacement")
        assert target.read_bytes()==b"original"
        target=tmp_path/"race.zip"
        with pytest.raises(ValueError):studio.write_export(target,b"replacement",before_commit=lambda:target.write_bytes(b"winner"))
        assert target.read_bytes()==b"winner"
        backup=tmp_path/"existing.sqlite3";backup.write_bytes(b"original")
        with pytest.raises(ValueError):studio.backup_workspace(backup)
        assert backup.read_bytes()==b"original"
        with pytest.raises(ValueError):studio.write_export(tmp_path/"wrong.sqlite3",b"bad")

def test_symlink_parent_rejected(tmp_path):
    real=tmp_path/"real";real.mkdir();alias=tmp_path/"alias"
    try:alias.symlink_to(real,target_is_directory=True)
    except OSError:pytest.skip("Symlinks unavailable")
    with Studio(tmp_path/"work") as studio:
        with pytest.raises(ValueError):studio.write_export(alias/"new.zip",b"bad")
        assert not (real/"new.zip").exists()

def test_post_decode_budget_rejection_is_atomic(tmp_path,monkeypatch):
    import backend.studio.storage_budget as budget
    with Studio(tmp_path/"work") as studio:
        source=tmp_path/"source.png";source.write_bytes(studio.get_image("demo-image"))
        def fail(*args):raise ValueError("Post-decode budget")
        monkeypatch.setattr(budget,"sqlite_write_budget",fail)
        with pytest.raises(ValueError,match="Post-decode budget"):studio.import_file(source)
        assert len(studio.list_assets())==1
        assert studio.save("demo-image",0,[])["revision"]==1
