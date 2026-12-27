"""Local video -> verified PTS -> Qt annotation -> augmentation -> COCO."""
from __future__ import annotations
from qt_worker_wait import worker_tick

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
from backend.studio.video import VideoError, _sample_aspect_ratio, choose_frames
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


@pytest.mark.parametrize("stream", [{}, {"sample_aspect_ratio": "N/A"}, {"sample_aspect_ratio": None}])
def test_missing_sample_aspect_ratio_uses_square_pixel_default(stream):
    assert _sample_aspect_ratio(stream) == "1:1"


def test_explicit_non_square_sample_aspect_ratio_is_rejected():
    with pytest.raises(VideoError, match="SAR 1:1"):
        _sample_aspect_ratio({"sample_aspect_ratio": "4:3"})


def build_cfr(directory: Path, ffmpeg: str, *, patterned=False):
    colors = [(235, 10, 10), (10, 235, 10), (10, 10, 235),
              (235, 235, 10), (10, 235, 235), (235, 10, 235)]
    for i, color in enumerate(colors):
        image = Image.new("RGB", (96, 64), color)
        if patterned:
            image.paste((40, 110, 170), (22, 15, 30, 23))
        image.save(directory / f"source-{i:02d}.png")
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


def test_qt_video_import_roi_sara_coco_backup_and_reopen(tmp_path, ffmpeg, qt_app, monkeypatch):
    """Real Qt button/worker path; deterministic modal responses, actual FFmpeg and COCO."""
    from PySide6.QtWidgets import QDialog
    from backend.studio.service import DesktopStudio
    from desktop.preparation_dialog import PreparationDialog
    from desktop.rotation_preview_dialog import RotationPreviewDialog

    pytest.importorskip("cv2")
    source, colors = build_cfr(tmp_path, ffmpeg, patterned=True)
    workspace = tmp_path / "workspace"
    output = tmp_path / "dataset.zip"
    backup = tmp_path / "backup.sqlite3"
    warnings = []
    reviews = []
    roi = (16, 8, 64, 48)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(source), ""))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(output), ""))
    monkeypatch.setattr(QInputDialog, "getInt", lambda *args: (1, True))
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(str(args[-1])))

    def question(*args):
        if args[1] == "Проверка SARA":
            reviews.append(args[1])
            if len(reviews) == 1:
                return QMessageBox.StandardButton.No
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, "question", question)
    window = StudioWindow(DesktopStudio(workspace))
    window.show()
    qt_app.processEvents()

    def wait_job(expected_change=None):
        until = time.monotonic() + 30
        while time.monotonic() < until:
            worker_tick(20)
            if warnings or (window._job is None and
                            (expected_change is None or window.asset["id"] != expected_change)):
                break
        assert window._job is None and not warnings, warnings
        if expected_change is not None:
            assert window.asset["id"] != expected_change

    try:
        QTest.mouseClick(window.video_btn, Qt.MouseButton.LeftButton)
        wait_job()
        assert window.asset_list.count() == 4
        source_asset = window.asset["id"]
        source_pixels = rgb(source_asset, window.studio).copy()
        assert np.max(np.abs(source_pixels.mean(axis=(0, 1)) - colors[0])) < 8
        assert not window.augment_btn.isEnabled()
        assert window._compact_action_caption(window.augment_btn)=="Source-Aware ROI Augmentation"
        assert "".join(window.augment_btn.text().split())=="Source-AwareROIAugmentation"
        assert not any(hasattr(window, name) for name in ("operation", "batch_btn", "extra_aug"))
        with sqlite3.connect(window.studio.db_path) as db:
            rows = db.execute("SELECT decoded_index,metadata_json FROM video_frames ORDER BY decoded_index").fetchall()
            assert [r[0] for r in rows] == [0, 2, 4]
            assert [json.loads(r[1])["relativeTimestampUs"] for r in rows] == ["0", "1000000", "2000000"]
            assert db.execute("SELECT source_blob FROM video_sources").fetchone()[0] == source.read_bytes()

        def accept_crop(dialog):
            dialog.select_crop(*roi)
            dialog.render_preview()
            assert dialog.recipe.crop == roi and dialog.preview_sha
            return QDialog.DialogCode.Accepted

        monkeypatch.setattr(PreparationDialog, "exec", accept_crop)
        QTest.mouseClick(window.prepare_btn, Qt.MouseButton.LeftButton)
        wait_job(source_asset)
        base_id = window.asset["id"]
        assert window.asset["parentId"] == source_asset
        base_pixels = source_pixels[8:56, 16:80]
        np.testing.assert_array_equal(rgb(base_id, window.studio), base_pixels)
        assert not np.array_equal(base_pixels, np.rot90(base_pixels, 2))
        assert (window.asset["width"], window.asset["height"]) == (64, 48)
        assert not window.augment_btn.isEnabled()

        for index, points in enumerate(([[8, 7], [26, 9], [25, 23], [8, 21]],
                       [[37, 25], [54, 25], [54, 38], [37, 38]])):
            # Finishing a polygon now exits DRAW. Start each contour explicitly.
            QTest.mouseClick(window.tool_buttons["DRAW"], Qt.MouseButton.LeftButton)
            assert window.canvas.tool_mode == "DRAW"
            for point in points:
                p = window.canvas.map_point(point)
                QTest.mouseClick(window.canvas, Qt.MouseButton.LeftButton,
                                 pos=QPoint(round(p.x()), round(p.y())))
            QTest.mouseClick(window.finish, Qt.MouseButton.LeftButton)
            assert window.canvas.tool_mode == "MOVE" and not window.canvas.pending
            assert len(window.canvas.objects) == index + 1
            window.category.setCurrentIndex(1)
        QTest.mouseClick(window.save_btn, Qt.MouseButton.LeftButton)
        assert not window.augment_btn.isEnabled()
        QTest.mouseClick(window.approve_btn, Qt.MouseButton.LeftButton)
        assert window.asset["status"] == "APPROVED" and window.augment_btn.isEnabled()
        base_objects = window.asset["objects"]
        assert len(base_objects) == 2

        monkeypatch.setattr(QInputDialog, "getItem", lambda *args:
                            ("CUSTOM", True) if args[1] == "Source-Aware ROI Augmentation"
                            else ("Только повороты", True))
        monkeypatch.setattr(QInputDialog, "getInt", lambda *args: (180, True))

        def accept_sara(dialog):
            assert all(not view.pixmap().isNull() for view in dialog.views)
            return QDialog.DialogCode.Accepted

        monkeypatch.setattr(RotationPreviewDialog, "exec", accept_sara)
        QTest.mouseClick(window.augment_btn, Qt.MouseButton.LeftButton)
        wait_job(base_id)
        child_id = window.asset["id"]
        assert window.asset["parentId"] == base_id
        assert (window.asset["width"], window.asset["height"], window.asset["status"]) == (64, 48, "DRAFT")
        assert not window.augment_btn.isEnabled()
        assert [(o["id"], o["categoryId"]) for o in window.asset["objects"]] == [
            (o["id"], o["categoryId"]) for o in base_objects]
        child_pixels = rgb(child_id, window.studio)
        np.testing.assert_array_equal(child_pixels, np.rot90(base_pixels, 2))
        np.testing.assert_array_equal(rgb(source_asset, window.studio), source_pixels)
        QTest.mouseClick(window.approve_btn, Qt.MouseButton.LeftButton)
        assert window.asset["status"] == "DRAFT" and len(reviews) == 1
        QTest.mouseClick(window.approve_btn, Qt.MouseButton.LeftButton)
        assert window.asset["status"] == "APPROVED" and len(reviews) == 2
        QTest.mouseClick(window.export_btn, Qt.MouseButton.LeftButton)
        wait_job()
        assert output.is_file()
        window.studio.backup_workspace(backup)
    finally:
        if window._job is not None:
            window._job.wait(30000)
            qt_app.processEvents()
        window.dirty = False
        window.close()
        qt_app.processEvents()

    with DesktopStudio(workspace) as reopened:
        assert len(reopened.get_asset(child_id)["objects"]) == 2
        assert reopened.get_asset(child_id)["groupId"] == reopened.get_asset(source_asset)["groupId"]
        np.testing.assert_array_equal(rgb(child_id, reopened), child_pixels)
        np.testing.assert_array_equal(rgb(source_asset, reopened), source_pixels)
    restored = tmp_path / "restored"
    restored.mkdir()
    (restored / "studio.sqlite3").write_bytes(backup.read_bytes())
    with DesktopStudio(restored) as reopened:
        np.testing.assert_array_equal(rgb(child_id, reopened), child_pixels)
        np.testing.assert_array_equal(rgb(source_asset, reopened), source_pixels)
        assert reopened.get_asset(child_id)["status"] == "APPROVED"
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
        recipe = json.loads(archive.read(f"provenance/{child_id}.json"))["augmentation"]
        assert recipe["sourceAware"]["sourceAssetId"] == source_asset
        assert recipe["sourceAware"]["roi"] == list(roi)
        assert recipe["outputSize"] == [64, 48]
        assert recipe["annotationCoordinateSpace"] == "OUTPUT_PIXEL_EDGES"
        assert recipe["parameters"]["degrees"] == 180
        for identifier, pixels in ((base_id, base_pixels), (child_id, child_pixels)):
            np.testing.assert_array_equal(
                np.asarray(Image.open(io.BytesIO(archive.read(f"images/{identifier}.png"))).convert("RGB")), pixels)
        coco_path = tmp_path / "instances.json"
        coco_path.write_bytes(archive.read("instances.json"))
    coco = COCO(str(coco_path))
    assert len(coco.imgs) == 2
    base = next(x for x in coco.imgs.values() if x["file_name"] == f"images/{base_id}.png")
    rotated = next(x for x in coco.imgs.values() if x["file_name"] == f"images/{child_id}.png")
    assert all((row["width"], row["height"]) == (64, 48) for row in (base, rotated))
    orig_anns = {x["category_id"]: x for x in coco.loadAnns(coco.getAnnIds(imgIds=[base["id"]]))}
    rot_anns = {x["category_id"]: x for x in coco.loadAnns(coco.getAnnIds(imgIds=[rotated["id"]]))}
    assert set(orig_anns) == set(rot_anns) == {1, 2}
    for category in orig_anns:
        expected = np.rot90(coco.annToMask(orig_anns[category]), 2)
        np.testing.assert_array_equal(coco.annToMask(rot_anns[category]), expected)
        y, x = np.nonzero(expected)
        assert rot_anns[category]["area"] == int(expected.sum())
        assert rot_anns[category]["bbox"] == [float(x.min()), float(y.min()),
                                             float(x.max()-x.min()+1), float(y.max()-y.min()+1)]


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
