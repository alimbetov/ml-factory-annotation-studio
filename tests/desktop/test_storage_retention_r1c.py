import hashlib
import sqlite3
from collections import namedtuple
import pytest
from backend.studio.service import Studio
from backend.studio.retention import WorkspaceRetention,DAY
from backend.studio.managed_files import ManagedFileRegistry,registry_report
from backend.studio.storage_inventory import require_ingest_capacity

def test_managed_backup_registry_and_restore(tmp_path):
    now=[2000000000.]
    with Studio(tmp_path/"work") as studio:
        before=studio.get_image("demo-image")
        reg=ManagedFileRegistry(studio,clock=lambda:now[0])
        first=reg.create_backup()
        for _ in range(3):
            now[0]+=DAY;reg.create_backup()
        now[0]+=100*DAY
        report=registry_report(studio.db_path,now=now[0])
        assert report["records"]==4 and report["agedReviewCandidates"]==1
        assert all(not x["purgeEligible"] for x in report["items"])
        path=studio.workspace/first["path"]
        assert hashlib.sha256(path.read_bytes()).hexdigest()==first["sha256"]
        with sqlite3.connect(path) as db:
            assert db.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
            assert db.execute("SELECT canonical_blob FROM assets WHERE id='demo-image'").fetchone()[0]==before
        assert WorkspaceRetention(studio).report()["managedFiles"]["records"]==4

def test_managed_export_and_external_protection(tmp_path,monkeypatch):
    import io,zipfile
    with Studio(tmp_path/"work") as studio:
        archive=io.BytesIO()
        with zipfile.ZipFile(archive,"w") as z:z.writestr("instances.json","{}")
        monkeypatch.setattr(studio,"export_bytes",archive.getvalue)
        reg=ManagedFileRegistry(studio)
        result=reg.create_export()
        path=studio.workspace/result["path"]
        assert path.read_bytes()==archive.getvalue()
        assert registry_report(studio.db_path)["items"][0]["kind"]=="EXPORT"
        with pytest.raises(ValueError):WorkspaceRetention(studio).quarantine(result["path"])
        assert path.exists()

@pytest.mark.parametrize("used,free,ok",[(79,10*1024**3,True),(89,10*1024**3,True),(90,10*1024**3,False),(50,100,False)])
def test_admission_boundaries(used,free,ok):
    Usage=namedtuple("Usage","total used free")
    usage=lambda _:Usage(100*1024**3,used*1024**3,free)
    if ok:assert require_ingest_capacity(".",usage=usage)["level"] in ("NORMAL","WARNING")
    else:
        with pytest.raises(ValueError,match="Недостаточно"):require_ingest_capacity(".",usage=usage)

def test_critical_guard_does_not_block_existing_annotation_save(tmp_path,monkeypatch):
    import backend.studio.storage_inventory as storage
    with Studio(tmp_path/"work") as studio:
        source=tmp_path/"source.png";source.write_bytes(studio.get_image("demo-image"))
        def denied(*args,**kwargs):raise ValueError("No space")
        monkeypatch.setattr(storage,"require_ingest_capacity",denied)
        with pytest.raises(ValueError,match="No space"):studio.import_file(source)
        assert studio.save("demo-image",0,[])["revision"]==1
        assert len(studio.list_assets())==1
