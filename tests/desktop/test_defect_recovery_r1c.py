import hashlib
import sqlite3
import pytest
from backend.studio.service import Studio
from backend.studio.managed_files import ManagedFileRegistry,registry_report
from backend.studio.workspace_restore import restore_workspace
from backend.studio.db import transaction

def test_restore_verified_database_and_missing_managed_files(tmp_path):
    with Studio(tmp_path/"work") as studio:
        raw=studio.get_image("demo-image")
        studio.mirror_workspace()
        reg=ManagedFileRegistry(studio)
        first=reg.create_backup()
        second=reg.create_backup()
        assert registry_report(studio.db_path,verify=True)["verifiedFiles"]==2
        backup=studio.workspace/second["path"]
        report=restore_workspace(backup,tmp_path/"restored",second["sha256"])
        assert report["verifiedBlobCount"]>=2
        assert report["unrestoredManagedRecords"]==2
        assert report["status"]=="SQLITE_RESTORED_FILES_NOT_RESTORED"
        assert report["mirrorRecordsRequireRebuild"]>=1
    with Studio(tmp_path/"restored") as reopened:
        assert reopened.get_image("demo-image")==raw
        r=registry_report(reopened.db_path,verify=True)
        assert r["missingFiles"]==2 and r["verifiedFiles"]==0
        assert r["agedReviewCandidates"]==0
        with transaction(reopened.db_path) as db:
            assert db.execute("SELECT COUNT(*) FROM restore_evidence").fetchone()[0]==1

def test_restore_wrong_digest_and_existing_destination(tmp_path):
    with Studio(tmp_path/"work") as studio:
        backup=tmp_path/"backup.sqlite3";studio.backup_workspace(backup)
        dest=tmp_path/"restore"
        with pytest.raises(ValueError,match="SHA-256"):restore_workspace(backup,dest,"0"*64)
        assert not dest.exists()
        dest.mkdir();marker=dest/"keep";marker.write_bytes(b"original")
        with pytest.raises(ValueError,match="new directory"):
            restore_workspace(backup,dest,hashlib.sha256(backup.read_bytes()).hexdigest())
        assert marker.read_bytes()==b"original"

def test_restore_detects_corrupt_authoritative_blob_even_with_matching_file_hash(tmp_path):
    with Studio(tmp_path/"work") as studio:
        backup=tmp_path/"backup.sqlite3";studio.backup_workspace(backup)
    with sqlite3.connect(backup) as db:
        db.execute("UPDATE assets SET canonical_blob=? WHERE id='demo-image'",(b"wrong",))
    with pytest.raises(ValueError,match="BLOB checksum"):
        restore_workspace(backup,tmp_path/"restore",hashlib.sha256(backup.read_bytes()).hexdigest())
    assert not (tmp_path/"restore").exists()
