"""Fault injection and real SQLite page limit in a disposable workspace."""
import errno
from contextlib import contextmanager
import sqlite3
import pytest
from PIL import Image
from backend.studio.service import Studio
from backend.studio.db import transaction

def approve(studio):
    draft=studio.save("demo-image",0,[{"id":"obj","categoryId":"class-1","points":[[10,10],[50,10],[50,50],[10,50]]}])
    studio.approve_mock("demo-image",draft["revision"])

def test_injected_enospc_during_zip_write(tmp_path,monkeypatch):
    import backend.studio.export as exporter
    root=tmp_path/"work"
    with Studio(root) as studio:
        approve(studio);before=studio.get_asset("demo-image")
        original=exporter._write_dataset
        def failed(archive,*args,**kw):
            archive.writestr("partial",b"partial content")
            raise OSError(errno.ENOSPC,"Injected disk full")
        monkeypatch.setattr(exporter,"_write_dataset",failed)
        with pytest.raises(OSError) as error:studio.export_to(tmp_path/"failed.zip")
        assert error.value.errno==errno.ENOSPC
        assert not (tmp_path/"failed.zip").exists() and not list(tmp_path.glob(".mlf-export-*"))
        monkeypatch.setattr(exporter,"_write_dataset",original)
        studio.export_to(tmp_path/"retry.zip")
    with Studio(root) as reopened:
        assert reopened.get_asset("demo-image")==before
        assert reopened.get_image("demo-image")

def test_real_sqlite_full_rolls_back_import(tmp_path,monkeypatch):
    import random
    import backend.studio.service as service
    root=tmp_path/"work"
    with Studio(root) as studio:
        approve(studio);before=studio.get_asset("demo-image")
        source=tmp_path/"noise.png"
        Image.frombytes("RGB",(512,512),random.Random(7).randbytes(512*512*3)).save(source)
        actual=service.transaction
        @contextmanager
        def limited(path,*,write=False):
            with actual(path,write=write) as db:
                if write:
                    current=db.execute("PRAGMA page_count").fetchone()[0]
                    assert db.execute(f"PRAGMA max_page_count={current}").fetchone()[0]==current
                yield db
        monkeypatch.setattr(service,"transaction",limited)
        with pytest.raises(sqlite3.OperationalError) as exc:studio.import_file(source)
        assert exc.value.sqlite_errorcode==sqlite3.SQLITE_FULL
        monkeypatch.setattr(service,"transaction",actual)
        assert len(studio.list_assets())==1
        with transaction(studio.db_path) as db:
            assert db.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
            assert not db.execute("PRAGMA foreign_key_check").fetchall()
    with Studio(root) as reopened:
        assert reopened.get_asset("demo-image")==before
        assert len(reopened.list_assets())==1
        assert reopened.import_file(source)["revision"]==0
