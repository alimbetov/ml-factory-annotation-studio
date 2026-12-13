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
        unverified=registry_report(studio.db_path,now=now[0])
        assert unverified["verifiedBackupCount"]==0 and unverified["agedReviewCandidates"]==0
        report=registry_report(studio.db_path,now=now[0],verify=True)
        assert report["records"]==4 and report["agedReviewCandidates"]==1 and report["verifiedBackupCount"]==4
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
        monkeypatch.setattr(studio,"write_dataset_file",lambda path:path.write_bytes(archive.getvalue()))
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


def test_actual_managed_coco_and_backup_reopen(tmp_path):
    import json
    import shutil
    import zipfile
    from pycocotools.coco import COCO
    with Studio(tmp_path/"work") as studio:
        raw=studio.get_image("demo-image")
        draft=studio.save("demo-image",0,[{"id":"obj","categoryId":"class-1",
            "points":[[10,10],[50,10],[50,50],[10,50]]}])
        approved=studio.approve_mock("demo-image",draft["revision"])
        reg=ManagedFileRegistry(studio)
        exported=reg.create_export()
        backup=reg.create_backup()
        file=studio.workspace/exported["path"]
        assert hashlib.sha256(file.read_bytes()).hexdigest()==exported["sha256"]
        with zipfile.ZipFile(file) as z:
            assert z.testzip() is None
            payload={name:z.read(name) for name in z.namelist()}
            for line in payload["checksums.sha256"].decode("utf-8").splitlines():
                sha,name=line.split("  ",1)
                assert hashlib.sha256(payload[name]).hexdigest()==sha
            manifest=json.loads(payload["manifest.json"])
            assert manifest["packageType"]=="DATASET_EXPORT"
            for entry in manifest["files"]:
                assert hashlib.sha256(payload[entry["path"]]).hexdigest()==entry["sha256"]
                assert len(payload[entry["path"]])==entry["sizeBytes"]
            coco=COCO()
            coco.dataset=json.loads(payload["instances.json"]);coco.createIndex()
            assert len(coco.imgs)==len(coco.anns)==1
            ann=next(iter(coco.anns.values()))
            assert int(coco.annToMask(ann).sum())==ann["area"] and ann["area"]>0
            assert payload[next(iter(coco.imgs.values()))["file_name"]]==raw
        restore=tmp_path/"restored";restore.mkdir()
        shutil.copyfile(studio.workspace/backup["path"],restore/"studio.sqlite3")
        original_path=studio.workspace/backup["path"]
        assert hashlib.sha256(original_path.read_bytes()).hexdigest()==backup["sha256"]
    with Studio(restore) as reopened:
        assert reopened.get_asset("demo-image")==approved
        assert reopened.get_image("demo-image")==raw
        assert WorkspaceRetention(reopened).report()["materialEligible"]==0

def test_real_ingest_path_critical_policy_not_save(tmp_path,monkeypatch):
    import backend.studio.storage_inventory as storage
    Usage=namedtuple("Usage","total used free")
    actual_pressure=storage.disk_pressure
    def synthetic_pressure(path,*,usage=None):
        return actual_pressure(path,usage=lambda _:Usage(100*1024**3,91*1024**3,9*1024**3))
    with Studio(tmp_path/"work") as studio:
        path=tmp_path/"input.png";path.write_bytes(studio.get_image("demo-image"))
        monkeypatch.setattr(storage,"disk_pressure",synthetic_pressure)
        with pytest.raises(ValueError,match="Недостаточно"):studio.import_file(path)
        assert len(studio.list_assets())==1
        assert studio.save("demo-image",0,[])["revision"]==1
