"""Regression evidence for the reliability increment; no LIVE claims."""
import sqlite3
from pathlib import Path

import pytest
from PIL import Image

from backend.studio.service import Studio
from backend.studio.images import digest


def prepared(studio, path):
    Image.new("RGB", (32, 24), "white").save(path)
    asset = studio.import_file(path)
    saved = studio.save(asset["id"], 0, [{"id": "a", "categoryId": "class-1",
                                         "points": [[1, 1], [12, 1], [12, 12], [1, 12]]}])
    return studio.approve_mock(asset["id"], saved["revision"])


def test_snapshot_retry_and_duplicate_group(tmp_path):
    with Studio(tmp_path / "work") as studio:
        path = tmp_path / "image.png"
        asset = prepared(studio, path)
        first = studio.mock_submit()
        assert studio.mock_submit() == first
        assert studio.export_counts() == (1, 1)
        duplicate = studio.import_file(path)
        assert duplicate["groupId"] == asset["groupId"]
        second = studio.mock_submit()
        assert second != first  # excluded draft count changed
        assert studio.mock_submit() == second
        with sqlite3.connect(studio.db_path) as db:
            assert db.execute("SELECT count(*) FROM mock_submissions").fetchone()[0] == 2


def test_export_guard_and_consistent_backup(tmp_path):
    work = tmp_path / "work"
    with Studio(work) as studio:
        asset = prepared(studio, tmp_path / "image.png")
        receipt = studio.mock_submit()
        for path in (studio.db_path, work / "export.zip", work / ".." / "work" / "other.zip"):
            with pytest.raises(ValueError, match="рабочую папку"):
                studio.write_export(path, b"bad")
            with pytest.raises(ValueError, match="рабочую папку"):
                studio.backup_workspace(path)
        destination = tmp_path / "dataset.zip"
        studio.write_export(destination, studio.export_bytes())
        assert destination.read_bytes().startswith(b"PK")
        backup = tmp_path / "backup.sqlite3"
        studio.backup_workspace(backup)
        expected = digest(studio.get_image(asset["id"]))
        with sqlite3.connect(backup) as db:
            assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        restored = tmp_path / "restored"
        restored.mkdir()
        (restored / "studio.sqlite3").write_bytes(backup.read_bytes())
        with Studio(restored) as reopened:
            assert digest(reopened.get_image(asset["id"])) == expected
            assert reopened.get_asset(asset["id"])["status"] == "APPROVED"
            assert reopened.mock_submit() == receipt
