"""Local video -> verified PTS -> Qt annotation -> augmentation -> COCO."""
from __future__ import annotations

import io
import json
import os
import shutil
import sqlite3
import subprocess
import time
import zipfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox
from pycocotools.coco import COCO

from backend.studio.images import digest
from backend.studio.service import Studio
from backend.studio.video import VideoError, choose_frames
from desktop.app import StudioWindow


@pytest.fixture(scope="session")
def qt_app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def ffmpeg():
    binary = shutil.which("ffmpeg")
    if not binary or not shutil.which("ffprobe"):
        if os.environ.get("MLF_REQUIRE_FFMPEG") == "1":
            pytest.fail("FFmpeg/ffprobe are required in this CI job")
        pytest.skip("FFmpeg and ffprobe are not installed")
    return binary


def build_cfr(directory: Path, ffmpeg: str):
    colors = [(235, 10, 10), (10, 235, 10), (10, 10, 235),
              (235, 235, 10), (10, 235, 235), (235, 10, 235)]
    for i, color in enumerate(colors):
        Image.new("RGB", (96, 64), color).save(directory / f"source-{i:02d}.png")
    path = directory / "source.mp4"
    subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-framerate", "2",
                    "-i", str(directory / "source-%02d.png"), "-vf", "setsar=1", "-c:v", "libx264", "-bf", "2",
                    "-pix_fmt", "yuv420p", "-y", str(path)], check=True, timeout=30)
    return path, colors


def build_vfr(directory: Path, ffmpeg: str):
    durations = ["0.40", "0.60", "0.16", "1.04", "0.60", "0.40"]
    colors = [(220, 20, 20), (20, 220, 20), (20, 20, 220),
              (220, 220, 20), (20, 220, 220), (220, 20, 220)]
    lines = ["ffconcat version 1.0"]
    for index, (color, duration) in enumerate(zip(colors, durations)):
        name = f"vfr-{index:02d}.png"
        Image.new("RGB", (96, 64), color).save(directory / name)
        lines += [f"file '{name}'", f"duration {duration}"]
    (directory / "frames.ffconcat").write_text("\n".join(lines) + "\n", encoding="utf-8")
    path = directory / "vfr.mp4"
    subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "1",
                    "-i", str(directory / "frames.ffconcat"), "-vf", "setsar=1", "-fps_mode", "vfr", "-c:v", "libx264",
                    "-bf", "2", "-pix_fmt", "yuv420p", "-y", str(path)], check=True, timeout=30)
    return path, colors


def rgb(asset_id, studio):
    return np.asarray(Image.open(io.BytesIO(studio.get_image(asset_id))).convert("RGB"))


def test_actual_vfr_timestamps_map_to_expected_frame_pixels(tmp_path, ffmpeg):
    source, colors = build_vfr(tmp_path, ffmpeg)
    with Studio(tmp_path / "workspace") as studio:
        frames = studio.import_video(source, 1)
        with sqlite3.connect(studio.db_path) as db:
            rows = db.execute("SELECT decoded_index,metadata_json FROM video_frames ORDER BY decoded_index").fetchall()
        assert [r[0] for r in rows] == [0, 2, 4]
        assert [json.loads(r[1])["relativeTimestampUs"] for r in rows] == ["0", "1000000", "2200000"]
        assert len({f["groupId"] for f in frames}) == 1
        for asset, index in zip(frames, [0, 2, 4]):
            assert np.max(np.abs(rgb(asset["id"], studio).mean(axis=(0, 1)) - colors[index])) < 8


def test_qt_video_import_annotation_rotation_export_backup_and_reopen(tmp_path, ffmpeg, qt_app, monkeypatch):
    source, colors = build_cfr(tmp_path, ffmpeg)
    workspace = tmp_path / "workspace"
    output = tmp_path / "dataset.zip"
    backup = tmp_path / "backup.sqlite3"
    warnings = []
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(source), ""))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(output), ""))
    monkeypatch.setattr(QInputDialog, "getInt", lambda *args: (1, True))
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(str(args[-1])))
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes)
    window = StudioWindow(Studio(workspace))
    window.show()
    qt_app.processEvents()

    def wait_job():
        until = time.monotonic() + 30
        while window._job is not None and time.monotonic() < until:
            QTest.qWait(20)
        assert window._job is None and not warnings

    QTest.mouseClick(window.video_btn, Qt.MouseButton.LeftButton)
    wait_job()
    assert window.asset_list.count() == 4  # demo plus three selected video frames
    source_asset = window.asset["id"]
    assert np.max(np.abs(rgb(source_asset, window.studio).mean(axis=(0, 1)) - colors[0])) < 8
    source_pixels = rgb(source_asset, window.studio)
    with sqlite3.connect(window.studio.db_path) as db:
        rows = db.execute("SELECT decoded_index,metadata_json FROM video_frames ORDER BY decoded_index").fetchall()
        assert [r[0] for r in rows] == [0, 2, 4]
        assert [json.loads(r[1])["relativeTimestampUs"] for r in rows] == ["0", "1000000", "2000000"]
        assert db.execute("SELECT source_blob FROM video_sources").fetchone()[0] == source.read_bytes()

    for points in ([[12, 10], [53, 14], [48, 35], [12, 33]], [[58, 38], [85, 38], [85, 57], [58, 57]]):
        for point in points:
            p = window.canvas.map_point(point)
            QTest.mouseClick(window.canvas, Qt.MouseButton.LeftButton, pos=QPoint(round(p.x()), round(p.y())))
        QTest.mouseClick(window.finish, Qt.MouseButton.LeftButton)
        window.category.setCurrentIndex(1)
    QTest.mouseClick(window.save_btn, Qt.MouseButton.LeftButton)
    QTest.mouseClick(window.approve_btn, Qt.MouseButton.LeftButton)
    window.operation.setCurrentIndex(window.operation.findData("ROTATE_90_CW"))
    QTest.mouseClick(window.augment_btn, Qt.MouseButton.LeftButton)
    wait_job()
    child_id = window.asset["id"]
    child_pixels = rgb(child_id, window.studio)
    assert np.array_equal(child_pixels, np.rot90(source_pixels, -1))
    QTest.mouseClick(window.approve_btn, Qt.MouseButton.LeftButton)
    QTest.mouseClick(window.export_btn, Qt.MouseButton.LeftButton)
    wait_job()
    assert output.is_file()
    window.studio.backup_workspace(backup)
    window.close()
    qt_app.processEvents()

    with Studio(workspace) as reopened:
        assert len(reopened.get_asset(child_id)["objects"]) == 2
        assert reopened.get_asset(child_id)["groupId"] == reopened.get_asset(source_asset)["groupId"]
    restored = tmp_path / "restored"
    restored.mkdir()
    (restored / "studio.sqlite3").write_bytes(backup.read_bytes())
    with Studio(restored) as reopened:
        assert np.array_equal(rgb(child_id, reopened), child_pixels)
        with sqlite3.connect(reopened.db_path) as db:
            assert db.execute("SELECT source_blob FROM video_sources").fetchone()[0] == source.read_bytes()
    with zipfile.ZipFile(output) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        images = [f for f in manifest["files"] if f["kind"] in ("CANONICAL_IMAGE", "AUGMENTED_IMAGE")]
        assert len(images) == 2
        assert all(item["sourceVideoSha256"] == digest(source.read_bytes()) for item in images)
        provenance = [json.loads(archive.read(item["provenancePath"]))["videoFrame"] for item in images]
        assert all(p["decodedFrameIndex"] == 0 and p["sourcePts"] == "0" for p in provenance)
        assert all(p["sourceStreamStartPts"] == "0" and p["relativeTimestampUs"] == "0" for p in provenance)
        assert all(p["sourceVideoSha256"] == digest(source.read_bytes()) for p in provenance)
        coco_path = tmp_path / "instances.json"
        coco_path.write_bytes(archive.read("instances.json"))
    coco = COCO(str(coco_path))
    original = next(x for x in coco.imgs.values() if x["width"] == 96)
    rotated = next(x for x in coco.imgs.values() if x["width"] == 64)
    orig_anns = {x["category_id"]: x for x in coco.loadAnns(coco.getAnnIds(imgIds=[original["id"]]))}
    rot_anns = {x["category_id"]: x for x in coco.loadAnns(coco.getAnnIds(imgIds=[rotated["id"]]))}
    assert set(orig_anns) == set(rot_anns) == {1, 2}
    for category in orig_anns:
        assert np.array_equal(coco.annToMask(rot_anns[category]), np.rot90(coco.annToMask(orig_anns[category]), -1))


def test_bad_input_and_cancellation_publish_nothing(tmp_path, ffmpeg):
    source, _ = build_cfr(tmp_path, ffmpeg)
    bad = tmp_path / "broken.mp4"
    bad.write_bytes(b"not a video")
    with Studio(tmp_path / "workspace") as studio:
        with pytest.raises(VideoError):
            studio.import_video(bad, 1)
        with pytest.raises(RuntimeError, match="cancel"):
            studio.import_video(source, 1, before_commit=lambda: (_ for _ in ()).throw(RuntimeError("cancel")))
        with sqlite3.connect(studio.db_path) as db:
            assert db.execute("SELECT count(*) FROM video_sources").fetchone()[0] == 0
            assert db.execute("SELECT count(*) FROM video_frames").fetchone()[0] == 0
        assert len(studio.list_assets()) == 1


def test_large_exact_pts_and_repeated_timestamps():
    start = -(2**53) - 11
    frames = [{"pts": start + value, "best_effort_timestamp": start + value}
              for value in (0, 1, 1, 4, 9)]
    selected = choose_frames(frames, start, 1, 2, 1_000_000)
    assert [(x.index, x.relative_us) for x in selected] == [(0, 0), (3, 2_000_000), (4, 4_500_000)]
    with pytest.raises(VideoError, match="PTS"):
        choose_frames([{"pts": 1, "best_effort_timestamp": 2}], 0, 1, 1, 1_000_000)


def test_corrupt_video_blocks_export_without_changing_annotation(tmp_path, ffmpeg):
    source, _ = build_cfr(tmp_path, ffmpeg)
    with Studio(tmp_path / "workspace") as studio:
        asset = studio.import_video(source, 1)[0]
        obj = {"id": "object", "categoryId": "class-1", "points": [[10, 10], [40, 10], [40, 40], [10, 40]]}
        saved = studio.save(asset["id"], 0, [obj])
        approved = studio.approve_mock(asset["id"], saved["revision"])
        with sqlite3.connect(studio.db_path) as db:
            db.execute("UPDATE video_sources SET source_blob=?", (b"tampered",))
        with pytest.raises(ValueError, match="Source video checksum"):
            studio.export_bytes()
        assert studio.get_asset(asset["id"])["revision"] == approved["revision"]


@pytest.mark.parametrize("container", ["mov", "avi"])
def test_mov_h264_and_avi_mjpeg_import(tmp_path, ffmpeg, container):
    source, colors = build_cfr(tmp_path, ffmpeg)
    other = tmp_path / f"converted.{container}"
    args = (["-c", "copy"] if container == "mov" else ["-an", "-c:v", "mjpeg", "-q:v", "2", "-pix_fmt", "yuvj420p"])
    subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-i", str(source), *args, "-y", str(other)],
                   check=True, timeout=30)
    with Studio(tmp_path / "workspace") as studio:
        frames = studio.import_video(other, 1)
        assert len(frames) == 3
        assert np.max(np.abs(rgb(frames[0]["id"], studio).mean(axis=(0, 1)) - colors[0])) < 12


def test_prepared_and_duplicate_video_frames_keep_the_same_group_and_provenance(tmp_path, ffmpeg):
    from backend.studio.preparation import Recipe
    source, _ = build_cfr(tmp_path, ffmpeg)
    with Studio(tmp_path / "workspace") as studio:
        frame = studio.import_video(source, 1)[0]
        duplicate = studio.import_video(source, 2)[0]
        assert frame["groupId"] == duplicate["groupId"]
        prepared = studio.prepare_image(frame["id"], 0, Recipe(crop=(5, 5, 50, 40)))
        draft = studio.save(prepared["id"], 0, [{"id": "p", "categoryId": "class-1",
                            "points": [[3, 3], [30, 3], [30, 25], [3, 25]]}])
        studio.approve_mock(prepared["id"], draft["revision"])
        with zipfile.ZipFile(io.BytesIO(studio.export_bytes())) as archive:
            provenance = json.loads(archive.read(f"provenance/{prepared['id']}.json"))
        assert provenance["videoFrame"]["sourceVideoSha256"] == digest(source.read_bytes())
        assert provenance["preparation"]["outputSha256"] == digest(studio.get_image(prepared["id"]))
        assert prepared["groupId"] == frame["groupId"]


def test_timestamp_tampering_blocks_export(tmp_path, ffmpeg):
    source, _ = build_cfr(tmp_path, ffmpeg)
    with Studio(tmp_path / "workspace") as studio:
        asset = studio.import_video(source, 1)[1]
        obj = {"id": "object", "categoryId": "class-1", "points": [[10, 10], [40, 10], [40, 40], [10, 40]]}
        saved = studio.save(asset["id"], 0, [obj])
        studio.approve_mock(asset["id"], saved["revision"])
        with sqlite3.connect(studio.db_path) as db:
            metadata = json.loads(db.execute("SELECT metadata_json FROM video_frames WHERE asset_id=?", (asset["id"],)).fetchone()[0])
            metadata["relativeTimestampUs"] = "123"
            db.execute("UPDATE video_frames SET metadata_json=? WHERE asset_id=?", (json.dumps(metadata), asset["id"]))
        with pytest.raises(ValueError, match="Video timestamp mismatch"):
            studio.export_bytes()


def test_failed_transaction_does_not_leave_video_or_frames(tmp_path, ffmpeg, monkeypatch):
    source, _ = build_cfr(tmp_path, ffmpeg)
    with Studio(tmp_path / "workspace") as studio:
        def fail_after_source(*args):
            raise RuntimeError("injected frame registration failure")
        monkeypatch.setattr(studio, "_current", fail_after_source)
        with pytest.raises(RuntimeError, match="injected"):
            studio.import_video(source, 1)
        with sqlite3.connect(studio.db_path) as db:
            assert db.execute("SELECT count(*) FROM video_sources").fetchone()[0] == 0
            assert db.execute("SELECT count(*) FROM video_frames").fetchone()[0] == 0
            assert db.execute("SELECT count(*) FROM assets").fetchone()[0] == 1


def test_v5_workspace_upgrade_preserves_annotation(tmp_path):
    workspace = tmp_path / "workspace"
    with Studio(workspace) as studio:
        obj = {"id": "x", "categoryId": "class-1", "points": [[10, 10], [40, 10], [40, 40]]}
        saved = studio.save("demo-image", 0, [obj])
        prior = studio.approve_mock("demo-image", saved["revision"])
        original = studio.get_image("demo-image")
    with sqlite3.connect(workspace / "studio.sqlite3") as db:
        db.execute("DROP TABLE semantic_revision_bindings")
        db.execute("DROP TABLE material_taxonomy_bindings")
        db.execute("DROP TABLE project_taxonomy_snapshots")
        db.execute("DROP TABLE video_frames")
        db.execute("DROP TABLE video_sources")
        db.execute("PRAGMA user_version=5")
    with Studio(workspace) as reopened:
        assert reopened.get_asset("demo-image")["revision"] == prior["revision"]
        assert reopened.get_image("demo-image") == original
        with sqlite3.connect(reopened.db_path) as db:
            assert db.execute("PRAGMA user_version").fetchone()[0] == 7
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            assert {"project_taxonomy_snapshots", "material_taxonomy_bindings", "semantic_revision_bindings"} <= tables
            assert not db.execute("PRAGMA foreign_key_check").fetchall()
            assert db.execute("SELECT count(*) FROM video_sources").fetchone()[0] == 0


def test_rotation_metadata_and_canonical_dimensions(tmp_path, ffmpeg):
    source, _ = build_cfr(tmp_path, ffmpeg)
    rotated = tmp_path / "rotated.mov"
    subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-display_rotation", "90",
                    "-i", str(source), "-c", "copy", "-y", str(rotated)], check=True, timeout=30)
    with Studio(tmp_path / "workspace") as studio:
        frames = studio.import_video(rotated, 1)
        assert len(frames) == 3
        assert all((item["width"], item["height"]) == (64, 96) for item in frames)
        with sqlite3.connect(studio.db_path) as db:
            data = json.loads(db.execute("SELECT metadata_json FROM video_frames LIMIT 1").fetchone()[0])
        assert abs(data["displayRotation"]) == 90 and data["sourceWidth"] == 96 and data["sourceHeight"] == 64
