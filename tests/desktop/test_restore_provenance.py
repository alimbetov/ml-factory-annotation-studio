import hashlib
import json
import sqlite3
import numpy as np
import pytest
from backend.studio.service import Studio
from backend.studio.segmentation import Proposal
from backend.studio.geometry import mask_from_array
from backend.studio.mask_postprocessing import propose
from backend.studio.workspace_restore import restore_workspace
from backend.studio.ai_provenance import encoded


def backup_with_events(tmp_path):
    pytest.importorskip("cv2")
    backup=tmp_path/"backup.sqlite3"
    with Studio(tmp_path/"work") as studio:
        identity,_=studio.segmentation_input("demo-image")
        w,h=identity.width,identity.height
        a=np.zeros((h,w),dtype=np.uint8)
        a[10:40,10:40]=1;a[50,50]=1
        prediction=Proposal.from_mask(identity,"class-1",a,"TEST_ONLY","test",.8)
        accepted=studio.accept_proposal(prediction)
        source=accepted["objects"][0]
        changed,_=propose(a,"REMOVE_SMALL",1)
        obj=dict(source,maskRle=mask_from_array(changed,w,h))
        event={"operation":"REMOVE_SMALL","parameters":{"value":1},"sourceId":source["id"],"outputs":[obj]}
        studio.save(identity.asset_id,1,[obj],mask_operation=event)
        ai=studio.ai_provenance(identity.asset_id,2)
        mask=studio.mask_operation_evidence(identity.asset_id,2)
        studio.backup_workspace(backup)
    return backup,ai,mask


def digest_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_restore_both_provenance_sidecars(tmp_path):
    backup,ai,mask=backup_with_events(tmp_path)
    dest=tmp_path/"restored"
    restore_workspace(backup,dest,digest_file(backup))
    with Studio(dest) as studio:
        assert studio.ai_provenance("demo-image",2)==ai
        assert studio.mask_operation_evidence("demo-image",2)==mask


@pytest.mark.parametrize("kind",["mask_checksum","mask_rehashed_geometry","ai_rehashed_identity","revision_geometry"])
def test_restore_rejects_provenance_tamper_even_with_correct_backup_sha(tmp_path,kind):
    backup,_,_=backup_with_events(tmp_path)
    with sqlite3.connect(backup) as db:
        if kind=="revision_geometry":
            db.execute("UPDATE annotation_revisions SET objects_json='[]' WHERE asset_id='demo-image' AND revision=2")
        else:
            table="ai_acceptance_events" if kind.startswith("ai_") else "mask_operation_events"
            db.execute(f"DROP TRIGGER {table}_no_update")
            raw=db.execute(f"SELECT evidence_json FROM {table}").fetchone()[0]
            event=json.loads(raw)
            if kind=="mask_checksum":
                db.execute(f"UPDATE {table} SET evidence_sha=?",("0"*64,))
            else:
                if kind=="mask_rehashed_geometry":event["outputs"][0]["sha256"]="0"*64
                else:event["canonicalSha256"]="0"*64
                raw=encoded(event)
                db.execute(f"UPDATE {table} SET evidence_json=?,evidence_sha=?",(raw.decode("utf-8"),hashlib.sha256(raw).hexdigest()))
    with pytest.raises(ValueError,match="Restore provenance"):
        restore_workspace(backup,tmp_path/"restore",digest_file(backup))
    assert not (tmp_path/"restore").exists()


@pytest.mark.parametrize("boundary",["before_rename","after_rename"])
def test_restore_actual_process_exit_at_exclusive_publication(tmp_path,boundary):
    """Real process termination, not power loss or CAS restore qualification."""
    import subprocess
    import sys
    backup=tmp_path/"backup.sqlite3"
    with Studio(tmp_path/"work") as studio:
        raw=studio.get_image("demo-image")
        studio.backup_workspace(backup)
    sha=digest_file(backup)
    dest=tmp_path/"restored"
    child=r"""
import os,sys
from pathlib import Path
import backend.studio.workspace_restore as restore
actual=restore._publish_no_replace
def interrupt(src,dst):
    if sys.argv[4]=="before_rename":os._exit(75)
    actual(src,dst)
    os._exit(75)
restore._publish_no_replace=interrupt
restore.restore_workspace(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3])
raise AssertionError("Publication boundary not reached")
"""
    result=subprocess.run([sys.executable,"-c",child,str(backup),str(dest),sha,boundary],
                          capture_output=True,timeout=60)
    assert result.returncode==75,result.stderr.decode(errors="replace")
    target=dest/"studio.sqlite3"
    partial=dest/".restore-partial.sqlite3"
    assert digest_file(backup)==sha
    if boundary=="before_rename":
        assert not target.exists() and partial.is_file()
    else:
        assert target.is_file() and not partial.exists()
        assert target.stat().st_nlink==1
        with Studio(dest) as studio:
            assert studio.get_image("demo-image")==raw


def test_restore_exclusive_publication_preserves_existing_target(tmp_path,monkeypatch):
    import backend.studio.workspace_restore as restore
    backup=tmp_path/"backup.sqlite3"
    with Studio(tmp_path/"work") as studio:
        studio.backup_workspace(backup)
    sha=digest_file(backup)
    actual=restore._publish_no_replace
    def competing_writer(src,dst):
        dst.write_bytes(b"foreign")
        actual(src,dst)
    monkeypatch.setattr(restore,"_publish_no_replace",competing_writer)
    dest=tmp_path/"restored"
    with pytest.raises(FileExistsError):
        restore.restore_workspace(backup,dest,sha)
    assert (dest/"studio.sqlite3").read_bytes()==b"foreign"
    assert not (dest/".restore-partial.sqlite3").exists()
    assert digest_file(backup)==sha

@pytest.mark.parametrize("suffix",["-wal","-shm","-journal"])
@pytest.mark.parametrize("during_copy",[False,True])
def test_restore_rejects_backup_sidecar_without_publication(tmp_path,suffix,during_copy):
    from pathlib import Path
    backup=tmp_path/"backup.sqlite3"
    with Studio(tmp_path/"work") as studio:
        studio.backup_workspace(backup)
    sha=digest_file(backup)
    sidecar=Path(str(backup)+suffix)
    if not during_copy:
        sidecar.write_bytes(b"unverified sidecar")
    def checkpoint():
        if during_copy and not sidecar.exists():
            sidecar.write_bytes(b"unverified sidecar")
    dest=tmp_path/"restored"
    with pytest.raises(ValueError,match="closed standalone SQLite backup"):
        restore_workspace(backup,dest,sha,checkpoint=checkpoint)
    assert not dest.exists()
    assert digest_file(backup)==sha
    assert sidecar.read_bytes()==b"unverified sidecar"


def test_restore_rejects_text_in_authoritative_blob(tmp_path):
    backup=tmp_path/"backup.sqlite3"
    with Studio(tmp_path/"work") as studio:
        studio.backup_workspace(backup)
    raw="not a BLOB"
    with sqlite3.connect(backup) as db:
        db.execute("UPDATE assets SET canonical_blob=?,canonical_sha=? WHERE id='demo-image'",
                   (raw,hashlib.sha256(raw.encode()).hexdigest()))
    dest=tmp_path/"restored"
    with pytest.raises(ValueError,match=r"Invalid backup BLOB descriptor: assets\.canonical_blob"):
        restore_workspace(backup,dest,digest_file(backup))
    assert not dest.exists()


def test_restore_empty_optional_cv2d_table_keeps_legacy_workspace(tmp_path):
    from backend.studio.cv2d_revision_draft import _ensure_table
    backup=tmp_path/"backup.sqlite3"
    with Studio(tmp_path/"work") as studio:
        expected=studio.get_asset("demo-image")
        studio.backup_workspace(backup)
    with sqlite3.connect(backup) as db:
        _ensure_table(db)
        assert db.execute("SELECT COUNT(*) FROM cv2d_revision_drafts").fetchone()[0]==0
    dest=tmp_path/"restored"
    restore_workspace(backup,dest,digest_file(backup))
    with Studio(dest) as studio:
        assert studio.get_asset("demo-image")==expected


@pytest.mark.parametrize("format", ["PNG", "JPEG"])
def test_restore_rejects_missing_root_photo_original(tmp_path, format):
    """A fresh backup digest cannot substitute for missing source bytes."""
    from contextlib import closing
    from PIL import Image
    from backend.studio.managed_files import verify_backup_structure
    from backend.studio.preparation import Recipe

    source = tmp_path / ("source.png" if format == "PNG" else "source.jpg")
    Image.new("RGB", (128, 96), (20, 100, 220)).save(source, format=format)
    original = source.read_bytes()
    backup = tmp_path / "backup.sqlite3"
    with Studio(tmp_path / "work") as studio:
        root = studio.import_file(source)
        child = studio.prepare_image(root["id"], 0, Recipe(crop=(16, 8, 64, 48)))
        child_image = studio.get_image(child["id"])
        studio.backup_workspace(backup)
    trusted = digest_file(backup)
    restored = tmp_path / "valid-restore"
    restore_workspace(backup, restored, trusted)
    with Studio(restored) as studio:
        assert studio.get_image(child["id"]) == child_image
        with closing(sqlite3.connect(studio.db_path)) as raw:
            assert raw.execute("SELECT source_blob FROM assets WHERE id=?",
                               (root["id"],)).fetchone() == (original,)
            # PREPARE descendants intentionally have no duplicate original.
            assert raw.execute("SELECT source_blob FROM assets WHERE id=?",
                               (child["id"],)).fetchone() == (None,)

    import shutil
    damaged = tmp_path / "damaged.sqlite3"
    shutil.copyfile(backup, damaged)
    with closing(sqlite3.connect(damaged)) as raw:
        raw.execute("UPDATE assets SET source_blob=NULL WHERE id=?", (root["id"],))
        raw.commit()
    checksum = digest_file(damaged)
    dest = tmp_path / "rejected-restore"
    with pytest.raises(ValueError, match="Missing authoritative photo source"):
        restore_workspace(damaged, dest, checksum)
    assert not dest.exists()
    with pytest.raises(ValueError, match="Missing authoritative photo source"):
        verify_backup_structure(damaged)
    assert digest_file(damaged) == checksum
    assert digest_file(backup) == trusted


@pytest.mark.parametrize("damage", ["missing_frame", "wrong_source_id", "wrong_source_sha",
                                      "wrong_group", "wrong_project"])
def test_restore_requires_root_video_frame_source(tmp_path, damage):
    """Missing frame linkage is not a valid optional source BLOB."""
    import os
    import shutil
    from contextlib import closing
    from backend.studio.managed_files import verify_backup_structure
    from backend.studio.mock_video import demo_video
    from backend.studio.preparation import Recipe

    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        if os.environ.get("MLF_REQUIRE_FFMPEG") == "1":
            pytest.fail("FFmpeg/ffprobe are required in this CI job")
        pytest.skip("FFmpeg and ffprobe are not installed")
    video = tmp_path / "source.mp4"
    video.write_bytes(demo_video())
    backup = tmp_path / "backup.sqlite3"
    with Studio(tmp_path / "work") as studio:
        frames = studio.import_video(video, 1)
        root = frames[0]
        child = studio.prepare_image(root["id"], 0, Recipe(crop=(0, 0, 32, 24)))
        child_image = studio.get_image(child["id"])
        studio.backup_workspace(backup)
    trusted = digest_file(backup)
    restored = tmp_path / "valid-restore"
    restore_workspace(backup, restored, trusted)
    with Studio(restored) as studio:
        assert studio.get_image(child["id"]) == child_image
        with closing(sqlite3.connect(studio.db_path)) as raw:
            assert raw.execute("SELECT a.source_blob, v.source_blob FROM assets a "
                               "JOIN video_frames f ON f.asset_id=a.id "
                               "JOIN video_sources v ON v.id=f.video_id WHERE a.id=?",
                               (root["id"],)).fetchone() == (None, video.read_bytes())

    damaged = tmp_path / "damaged.sqlite3"
    shutil.copyfile(backup, damaged)
    with closing(sqlite3.connect(damaged)) as raw:
        if damage == "missing_frame":
            raw.execute("DELETE FROM video_frames WHERE asset_id=?", (root["id"],))
        elif damage == "wrong_source_id":
            raw.execute("UPDATE assets SET source_id='unknown-video' WHERE id=?", (root["id"],))
        elif damage == "wrong_source_sha":
            raw.execute("UPDATE assets SET source_sha=? WHERE id=?", ("0"*64, root["id"]))
        elif damage == "wrong_group":
            raw.execute("UPDATE assets SET group_id='foreign-group' WHERE id=?", (root["id"],))
        else:
            raw.execute("INSERT INTO projects VALUES ('foreign-project','foreign','2026-01-01')")
            raw.execute("UPDATE video_sources SET project_id='foreign-project' WHERE id="
                        "(SELECT video_id FROM video_frames WHERE asset_id=?)", (root["id"],))
        raw.commit()
    checksum = digest_file(damaged)
    dest = tmp_path / "rejected-restore"
    with pytest.raises(ValueError, match="Missing or inconsistent authoritative video source"):
        restore_workspace(damaged, dest, checksum)
    assert not dest.exists()
    with pytest.raises(ValueError, match="Missing or inconsistent authoritative video source"):
        verify_backup_structure(damaged)
    assert digest_file(damaged) == checksum
    assert digest_file(backup) == trusted


@pytest.fixture
def source_family_backup(tmp_path):
    """Actual PREPARE chain and an augmentation of a historical approval."""
    from backend.studio.preparation import Recipe

    backup = tmp_path / "family.sqlite3"
    with Studio(tmp_path / "work") as studio:
        first = studio.prepare_image("demo-image", 0, Recipe(crop=(0, 0, 128, 96)))
        second = studio.prepare_image(first["id"], 0, Recipe(crop=(0, 0, 64, 48)))
        objects = [{"id": "obj", "categoryId": "class-1",
                    "points": [[10, 10], [50, 10], [50, 50], [10, 50]]}]
        draft = studio.save("demo-image", 0, objects)
        approved = studio.approve_mock("demo-image", draft["revision"])
        augmented = studio.augment("demo-image", approved["revision"], "HFLIP")
        # The older approval remains a valid historical reference, even after
        # a later draft makes the augmentation stale for export.
        studio.save("demo-image", approved["revision"], objects)
        ids = (first["id"], second["id"], augmented["id"])
        images = {identifier: studio.get_image(identifier) for identifier in ids}
        studio.backup_workspace(backup)
    return backup, ids, images, approved["revision"]


def test_restore_retains_valid_historical_source_family(tmp_path, source_family_backup):
    from backend.studio.augmentation_lineage import stale_reason
    from backend.studio.db import transaction

    backup, (first, second, augmented), images, approved = source_family_backup
    trusted = digest_file(backup)
    dest = tmp_path / "restored"
    restore_workspace(backup, dest, trusted)
    with Studio(dest) as studio:
        for identifier, raw in images.items():
            assert studio.get_image(identifier) == raw
        with transaction(studio.db_path) as conn:
            row = conn.execute("SELECT * FROM assets WHERE id=?", (augmented,)).fetchone()
            assert row["parent_revision"] == approved
            assert stale_reason(conn, row).startswith("STALE_AUGMENTATION")
            assert conn.execute("SELECT parent_id FROM preparation_recipes WHERE asset_id=?",
                                (second,)).fetchone()[0] == first
            refs={}
            for column,sha_col in (("source_blob","source_sha"),("canonical_blob","canonical_sha")):
                refs.update(conn.execute(f"SELECT {sha_col},length({column}) FROM assets WHERE {column} IS NOT NULL"))
        assert studio.mirror_workspace()==len(refs)
        assert {p.name for p in studio.content.store.root.glob("*/*")}==set(refs)
        for sha,size in refs.items():
            studio.content.store.verify(sha,expected_size=size)
        with transaction(studio.db_path) as conn:
            assert {r[0] for r in conn.execute("SELECT sha FROM content_publications WHERE state='COMMITTED'")}==set(refs)
    assert digest_file(backup) == trusted


@pytest.mark.parametrize("damage,reason", [
    ("source_id", "Invalid historical source edge"),
    ("source_sha", "Invalid historical source edge"),
    ("source_format", "Invalid historical source edge"),
    ("group", "Invalid historical source edge"),
    ("project", "Invalid historical source edge"),
    ("cycle", "Source lineage has no root or contains a cycle"),
    ("missing_preparation", "Invalid historical PREPARE edge"),
    ("wrong_preparation_parent", "Invalid historical PREPARE edge"),
    ("prepared_parent_revision", "Invalid historical PREPARE edge"),
    ("missing_augmentation_revision", "Invalid historical augmentation parent"),
    ("draft_augmentation_revision", "Invalid historical augmentation parent"),
    ("orphan_augmentation", "Invalid historical source root"),
])
def test_restore_rejects_invalid_historical_source_family(
        tmp_path, source_family_backup, damage, reason):
    import shutil
    from contextlib import closing
    from backend.studio.managed_files import verify_backup_structure

    backup, (first, second, augmented), _, _ = source_family_backup
    trusted = digest_file(backup)
    damaged = tmp_path / "damaged.sqlite3"
    shutil.copyfile(backup, damaged)
    with closing(sqlite3.connect(damaged)) as conn:
        if damage in ("source_id", "source_sha", "source_format", "group"):
            column, value = {
                "source_id": ("source_id", "other-source"),
                "source_sha": ("source_sha", "0"*64),
                "source_format": ("source_format", "JPEG"),
                "group": ("group_id", "other-group"),
            }[damage]
            conn.execute(f"UPDATE assets SET {column}=? WHERE id=?", (value, second))
        elif damage == "project":
            conn.execute("INSERT INTO projects VALUES ('foreign-project','foreign','2026-01-01')")
            conn.execute("UPDATE assets SET project_id='foreign-project' WHERE id=?", (second,))
        elif damage == "cycle":
            # Both edges retain the same source and group, and all FKs and
            # recipe-parent pointers still resolve; neither reaches a root.
            conn.execute("UPDATE assets SET parent_id=? WHERE id=?", (second, first))
            conn.execute("UPDATE preparation_recipes SET parent_id=? WHERE asset_id=?", (second, first))
        elif damage == "missing_preparation":
            conn.execute("DELETE FROM preparation_recipes WHERE asset_id=?", (second,))
        elif damage == "wrong_preparation_parent":
            conn.execute("UPDATE preparation_recipes SET parent_id='demo-image' WHERE asset_id=?", (second,))
        elif damage == "prepared_parent_revision":
            conn.execute("UPDATE assets SET parent_revision=1 WHERE id=?", (second,))
        elif damage in ("missing_augmentation_revision", "draft_augmentation_revision"):
            conn.execute("UPDATE assets SET parent_revision=? WHERE id=?",
                         (999 if damage == "missing_augmentation_revision" else 1, augmented))
        else:
            conn.execute("UPDATE assets SET parent_id=NULL, parent_revision=NULL, "
                         "source_blob=(SELECT source_blob FROM assets WHERE id='demo-image') "
                         "WHERE id=?", (augmented,))
        conn.commit()
        assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert conn.execute("PRAGMA foreign_key_check").fetchone() is None
    checksum = digest_file(damaged)
    dest = tmp_path / "rejected-restore"
    with pytest.raises(ValueError, match=reason):
        restore_workspace(damaged, dest, checksum)
    assert not dest.exists()
    with pytest.raises(ValueError, match=reason):
        verify_backup_structure(damaged)
    assert digest_file(damaged) == checksum
    assert digest_file(backup) == trusted


@pytest.fixture
def legacy_mock_backup(tmp_path):
    """Create a real legacy submission, not a synthetic receipt/ZIP row."""
    backup = tmp_path / "mock.sqlite3"
    work = tmp_path / "mock-work"
    with Studio(work) as studio:
        objects = [{"id": "obj", "categoryId": "class-1",
                    "points": [[10, 10], [50, 10], [50, 50], [10, 50]]}]
        draft = studio.save("demo-image", 0, objects)
        studio.approve_mock("demo-image", draft["revision"])
        receipt = studio.mock_submit("audit-key")
        # Represent the actual pre-extension v7 layout, using the real writer's
        # unchanged ZIP/receipt bytes. Never infer an independent historical SHA.
        from backend.studio.db import mock_archive_schema_statements
        with sqlite3.connect(studio.db_path) as conn:
            for name in mock_archive_schema_statements():
                conn.execute(f"DROP TRIGGER {name}")
            conn.execute("ALTER TABLE mock_submissions DROP COLUMN archive_sha")
            conn.execute("PRAGMA user_version=7")
        studio.backup_workspace(backup)
    with sqlite3.connect(backup) as conn:
        row = conn.execute("SELECT snapshot_hash,receipt,archive FROM mock_submissions").fetchone()
    return backup, work, receipt, row


def _damaged_mock_archive(raw, damage):
    import io
    import warnings
    import zipfile

    if damage == "zeroed":
        return bytes(len(raw))
    if damage == "empty":
        return b""
    if damage == "text":
        return "not a BLOB"
    if damage == "crc":
        result = bytearray(raw)
        offset = raw.rfind(b"PK\x01\x02")
        assert offset >= 0
        result[offset + 16] ^= 1  # corrupt central-directory CRC
        return bytes(result)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        payload = {name: archive.read(name) for name in archive.namelist()}
    if damage == "payload":
        payload["instances.json"] += b" "
    elif damage == "missing":
        del payload["instances.json"]
    elif damage == "extra":
        payload["extra.bin"] = b"extra"
    elif damage == "ledger":
        payload["checksums.sha256"] = b"invalid\n"
    elif damage in ("manifest", "project"):
        manifest = json.loads(payload["manifest.json"])
        if damage == "manifest":
            manifest["files"][0]["sizeBytes"] += 1
        else:
            manifest["projectId"] = "foreign-project"
        payload["manifest.json"] = encoded(manifest)
        # Even recomputing the in-package checksums cannot fix a manifest
        # descriptor/authority mismatch.
        payload["checksums.sha256"] = "".join(
            f"{hashlib.sha256(value).hexdigest()}  {name}\n"
            for name, value in sorted(payload.items()) if name != "checksums.sha256"
        ).encode("utf-8")
    elif damage != "duplicate":
        raise AssertionError(damage)
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, value in payload.items():
            archive.writestr(name, value)
        if damage == "duplicate":
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                archive.writestr("instances.json", payload["instances.json"])
    return output.getvalue()


def test_restore_retains_legacy_mock_archive_and_receipt(tmp_path, legacy_mock_backup):
    from backend.studio.managed_files import ManagedFileRegistry, verify_backup_structure

    backup, work, receipt, row = legacy_mock_backup
    trusted = digest_file(backup)
    dest = tmp_path / "mock-restored"
    report = restore_workspace(backup, dest, trusted)
    assert report["legacyArchiveCountWithoutIndependentStoredDigest"] == 1
    with Studio(dest) as studio:
        with pytest.raises(ValueError, match="LEGACY_MOCK_ARCHIVE_UNVERIFIED"):
            studio.mock_submit("audit-key")
        with sqlite3.connect(studio.db_path) as conn:
            assert conn.execute("SELECT snapshot_hash,receipt,archive FROM mock_submissions").fetchone() == row
        # A later draft must not invalidate the historic archive or receipt.
        current = studio.get_asset("demo-image")
        studio.save("demo-image", current["revision"], current["objects"])
        result = ManagedFileRegistry(studio).create_backup()
        managed = studio.workspace / result["path"]
        verify_backup_structure(managed)
        stale = tmp_path / "stale-restored"
        restore_workspace(managed, stale, digest_file(managed))
        with sqlite3.connect(stale / "studio.sqlite3") as conn:
            assert conn.execute("SELECT snapshot_hash,receipt,archive FROM mock_submissions").fetchone() == row
    assert digest_file(backup) == trusted


@pytest.mark.parametrize("damage", [
    "zeroed", "empty", "text", "crc", "payload", "missing", "extra",
    "ledger", "manifest", "project", "duplicate", "table",
])
def test_restore_rejects_damaged_legacy_mock_archive(tmp_path, legacy_mock_backup, damage):
    import shutil
    from contextlib import closing
    from backend.studio.managed_files import verify_backup_structure

    backup, _, _, row = legacy_mock_backup
    trusted = digest_file(backup)
    damaged = tmp_path / "damaged-mock.sqlite3"
    shutil.copyfile(backup, damaged)
    with closing(sqlite3.connect(damaged)) as conn:
        if damage == "table":
            conn.execute("DROP TABLE mock_submissions")
        else:
            conn.execute("UPDATE mock_submissions SET archive=?", (_damaged_mock_archive(row[2], damage),))
        conn.commit()
        assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert conn.execute("PRAGMA foreign_key_check").fetchone() is None
    checksum = digest_file(damaged)
    dest = tmp_path / "rejected-mock-restore"
    with pytest.raises(ValueError, match="Invalid legacy MOCK archive"):
        restore_workspace(damaged, dest, checksum)
    assert not dest.exists()
    with pytest.raises(ValueError, match="Invalid legacy MOCK archive"):
        verify_backup_structure(damaged)
    assert digest_file(damaged) == checksum
    assert digest_file(backup) == trusted


def test_mock_archive_corruption_blocks_replay_and_backup(tmp_path, legacy_mock_backup):
    from contextlib import closing
    from backend.studio.managed_files import ManagedFileRegistry

    _, work, _, row = legacy_mock_backup
    damaged = (row[0], row[1], bytes(len(row[2])))
    with closing(sqlite3.connect(work / "studio.sqlite3")) as conn:
        conn.execute("UPDATE mock_submissions SET archive=?", (damaged[2],))
        conn.commit()
    with Studio(work) as studio:
        with pytest.raises(ValueError, match="Invalid legacy MOCK archive"):
            studio.mock_submit("audit-key")
        result = tmp_path / "rejected-backup.sqlite3"
        with pytest.raises(ValueError, match="Invalid legacy MOCK archive"):
            studio.backup_workspace(result)
        assert not result.exists()
        with pytest.raises(ValueError, match="Invalid legacy MOCK archive"):
            ManagedFileRegistry(studio).create_backup()
        with closing(sqlite3.connect(studio.db_path)) as conn:
            assert conn.execute("SELECT snapshot_hash,receipt,archive FROM mock_submissions").fetchall() == [damaged]
            assert conn.execute("SELECT COUNT(*) FROM managed_files WHERE state='READY'").fetchone() == (0,)


def test_mock_archive_readback_failure_rolls_back_new_receipt(tmp_path, monkeypatch):
    import backend.studio.service as service

    actual = service.build_dataset

    def damaged_writer(*args, output, **kwargs):
        actual(*args, output=output, **kwargs)
        output.seek(0)
        output.write(b"broken")
        output.seek(0, 2)

    with Studio(tmp_path / "work") as studio:
        objects = [{"id": "obj", "categoryId": "class-1",
                    "points": [[10, 10], [50, 10], [50, 50], [10, 50]]}]
        draft = studio.save("demo-image", 0, objects)
        approved = studio.approve_mock("demo-image", draft["revision"])
        monkeypatch.setattr(service, "build_dataset", damaged_writer)
        with pytest.raises(ValueError, match="Invalid legacy MOCK archive"):
            studio.mock_submit("new-key")
        with sqlite3.connect(studio.db_path) as conn:
            assert conn.execute("SELECT COUNT(*) FROM mock_submissions").fetchone() == (0,)
            assert conn.execute("PRAGMA user_version").fetchone() == (7,)
            assert "archive_sha" not in {r[1] for r in conn.execute("PRAGMA table_info(mock_submissions)")}
        assert studio.get_asset("demo-image") == approved
        monkeypatch.setattr(service, "build_dataset", actual)
        assert studio.mock_submit("new-key")["status"] == "MOCK_ACCEPTED"


def test_legacy_mock_archive_bounded_reads_and_cancellation(tmp_path, monkeypatch):
    from PIL import Image
    from contextlib import closing
    from backend.studio import export

    # Real, incompressible PNG makes the stored compressed archive larger
    # than the ZIP-index bound; it must not be loaded in a single read.
    image = tmp_path / "noise.png"
    pixels = np.random.default_rng(41).integers(0, 256, size=(2600, 2304, 3), dtype=np.uint8)
    Image.fromarray(pixels).save(image)
    reads = []
    actual = export._MockArchiveReader.read

    def observe(self, size=-1):
        value = actual(self, size)
        reads.append(len(value))
        return value

    monkeypatch.setattr(export._MockArchiveReader, "read", observe)
    with Studio(tmp_path / "work") as studio:
        identifier = studio.import_file(image)["id"]
        objects = [{"id": "obj", "categoryId": "class-1",
                    "points": [[10, 10], [50, 10], [50, 50], [10, 50]]}]
        draft = studio.save(identifier, 0, objects)
        studio.approve_mock(identifier, draft["revision"])
        receipt = studio.mock_submit("large-key")
        with closing(sqlite3.connect(studio.db_path)) as conn:
            rowid, length = conn.execute("SELECT rowid,length(archive) FROM mock_submissions").fetchone()
            assert length > export.MAX_MOCK_INDEX_BYTES
            assert len(reads) > 16 and max(reads) <= 1024*1024
            before = conn.execute("SELECT snapshot_hash,receipt FROM mock_submissions").fetchone()
            reads.clear()

            def cancel():
                if sum(reads) >= 4*1024*1024:
                    raise InterruptedError("cancel archive verification")

            with pytest.raises(InterruptedError, match="cancel archive verification"):
                export.verify_legacy_mock_archive(conn, rowid, checkpoint=cancel)
            assert 4*1024*1024 <= sum(reads) < length
            assert conn.execute("SELECT snapshot_hash,receipt FROM mock_submissions").fetchone() == before
        assert studio.mock_submit("large-key") == receipt


def test_independent_mock_archive_digest_migration_and_restore(tmp_path, legacy_mock_backup):
    from backend.studio.storage_inventory import _role_summary
    from backend.studio.db import mock_archive_schema_statements
    from backend.studio.managed_files import verify_backup_structure
    import io
    import zipfile
    from contextlib import closing

    _, work, _, historical = legacy_mock_backup
    with Studio(work) as studio:
        receipt = studio.mock_submit("new-key")
        assert studio.mock_submit("new-key") == receipt
        with closing(sqlite3.connect(studio.db_path)) as conn:
            assert conn.execute("PRAGMA user_version").fetchone()==(10,)
            old,new = conn.execute("SELECT snapshot_hash,receipt,archive,archive_sha FROM mock_submissions ORDER BY rowid").fetchall()
            assert old == (*historical,None)
            assert new[3] == hashlib.sha256(new[2]).hexdigest()
            roles = _role_summary(conn,checkpoint=lambda:None)["roles"]["mock_submissions.archive"]
            assert roles["materialized"]==2 and roles["withoutStoredDigest"]==1 and roles["invalidDescriptor"]==0
            for sql in ("UPDATE mock_submissions SET archive_sha=NULL",
                        "DELETE FROM mock_submissions",
                        "INSERT OR REPLACE INTO mock_submissions SELECT * FROM mock_submissions",
                        """INSERT INTO mock_submissions SELECT project_id,'without-sha',snapshot_hash,receipt,archive,created_at,NULL FROM mock_submissions LIMIT 1"""):
                with pytest.raises(sqlite3.IntegrityError):
                    conn.execute(sql)
        backup=tmp_path/"verified.sqlite3"
        studio.backup_workspace(backup)
    report=restore_workspace(backup,tmp_path/"verified",digest_file(backup))
    assert report["legacyArchiveCountWithoutIndependentStoredDigest"]==1
    assert report["verifiedLegacyArchiveCount"]==1
    with Studio(tmp_path/"verified") as restored:
        assert restored.mock_submit("new-key")==receipt
        with pytest.raises(ValueError,match="LEGACY_MOCK_ARCHIVE_UNVERIFIED"):
            restored.mock_submit("audit-key")
        with closing(sqlite3.connect(restored.db_path)) as conn:
            assert conn.execute("PRAGMA user_version").fetchone()==(10,)
    # Simulate coherent replacement of the ZIP, including the manifest and
    # checksum ledger, by an external writer. It still cannot match the
    # independently persisted digest. Retain the exact original trigger.
    with zipfile.ZipFile(io.BytesIO(new[2])) as archive:
        payload={name:archive.read(name) for name in archive.namelist()}
    payload["instances.json"]+=b" "
    manifest=json.loads(payload["manifest.json"])
    for entry in manifest["files"]:
        if entry["path"]=="instances.json":
            entry["sizeBytes"]=len(payload["instances.json"])
            entry["sha256"]=hashlib.sha256(payload["instances.json"]).hexdigest()
    payload["manifest.json"]=encoded(manifest)
    payload["checksums.sha256"]="".join(
        f"{hashlib.sha256(value).hexdigest()}  {name}\n"
        for name,value in sorted(payload.items()) if name!="checksums.sha256").encode()
    output=io.BytesIO()
    with zipfile.ZipFile(output,"w",compression=zipfile.ZIP_DEFLATED) as archive:
        for name,value in payload.items():archive.writestr(name,value)
    from backend.studio.export import verify_legacy_mock_archive
    with closing(sqlite3.connect(backup)) as conn:
        trigger="mock_submissions_archive_no_update"
        conn.execute(f"DROP TRIGGER {trigger}")
        conn.execute("UPDATE mock_submissions SET archive=? WHERE idempotency_key='new-key'",(output.getvalue(),))
        # The historical row demonstrates that the altered ZIP is internally
        # consistent even though its bytes no longer match the new digest.
        conn.execute("UPDATE mock_submissions SET archive=? WHERE idempotency_key='audit-key'",(output.getvalue(),))
        conn.execute(mock_archive_schema_statements()[trigger])
        conn.commit()
        old_id=conn.execute("SELECT rowid FROM mock_submissions WHERE idempotency_key='audit-key'").fetchone()[0]
        assert verify_legacy_mock_archive(conn,old_id) is False
    with pytest.raises(ValueError,match="independent SHA-256 mismatch"):
        verify_backup_structure(backup)
    with pytest.raises(ValueError,match="independent SHA-256 mismatch"):
        restore_workspace(backup,tmp_path/"rejected",digest_file(backup))
    assert not (tmp_path/"rejected").exists()
