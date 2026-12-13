"""Tests of durable mixed-media intake; FFmpeg is actual, not stubbed."""
import os
import shutil

import pytest

from backend.studio.db import transaction
from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for
from backend.studio.mock_intake import MockIntake
from backend.studio.service import Studio


def test_image_retry_after_restart_and_idempotency(tmp_path):
    session = MockSession("annotator-a", "plants")
    authority = MockCatalog(tmp_path)
    source = authority.list_sources(session)[0]
    workspace = workspace_for(tmp_path, session)
    with Studio(workspace) as studio:
        intake = MockIntake(studio, session, authority)
        with pytest.raises(PermissionError):
            intake.receive(source)
        assert intake.jobs()[0]["state"] == "FAILED"
        authority.change_lease(session, source.task_id, 0, "claim")
        assets = intake.retry(intake.jobs()[0])
        asset_id = assets[0]["id"]
        assert intake.jobs()[0]["state"] == "AVAILABLE"
        before = len(studio.list_assets())
        # Simulate crash between atomic asset/mapping commit and journal update.
        intake._record(source, 1, "IMPORTING")
    with Studio(workspace) as studio:
        intake = MockIntake(studio, session, authority)
        assert intake.jobs()[0]["state"] == "INTERRUPTED"
        assert intake.retry(intake.jobs()[0])[0]["id"] == asset_id
        assert len(studio.list_assets()) == before
        assert intake.jobs()[0]["state"] == "AVAILABLE"


def test_server_video_real_ffmpeg_and_replay(tmp_path):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        if os.environ.get("MLF_REQUIRE_FFMPEG") == "1":
            pytest.fail("Required FFmpeg runtime missing")
        pytest.skip("FFmpeg runtime missing")
    session = MockSession("annotator-a", "plants")
    authority = MockCatalog(tmp_path)
    source = authority.list_sources(session, media="VIDEO")[0]
    authority.change_lease(session, source.task_id, 0, "claim")
    workspace = workspace_for(tmp_path, session)
    with Studio(workspace) as studio:
        intake = MockIntake(studio, session, authority)
        frames = intake.receive(source, interval=1)
        assert len(frames) == 3
        assert len({f["groupId"] for f in frames}) == 1
        assert all((f["width"], f["height"]) == (64, 48) for f in frames)
        with transaction(studio.db_path) as db:
            row = db.execute("SELECT source_sha FROM video_sources").fetchone()
            assert row[0] == source.sha256
            assert db.execute("SELECT count(*) FROM mock_video_mapping").fetchone()[0] == 1
        assert [f["id"] for f in intake.receive(source, interval=1)] == [f["id"] for f in frames]
        intake._record(source, 1, "IMPORTING")
    with Studio(workspace) as studio:
        intake = MockIntake(studio, session, authority)
        assert [f["id"] for f in intake.retry(intake.jobs()[0])] == [f["id"] for f in frames]
        assert intake.jobs()[0]["state"] == "AVAILABLE"
