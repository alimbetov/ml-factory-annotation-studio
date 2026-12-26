"""Exercise real Qt widgets, persisted revisions and an independently read COCO export."""
from __future__ import annotations
from qt_worker_wait import worker_tick

import concurrent.futures
import io
import json
import os
import sqlite3
import zipfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import jsonschema
import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
from pycocotools.coco import COCO

from backend.studio.geometry import GeometryError, OPERATIONS, transform_objects, validate_objects
from backend.studio.images import ImageImportError, digest, import_image
from backend.studio.service import ConflictError, Studio
from desktop.app import StudioWindow


@pytest.fixture(scope="session")
def qt_app():
    return QApplication.instance() or QApplication([])


def image_file(path: Path):
    pixels = np.zeros((80, 120, 3), dtype=np.uint8)
    pixels[:, :, 0] = np.arange(120, dtype=np.uint8)
    pixels[:, :, 1] = np.arange(80, dtype=np.uint8)[:, None]
    pixels[10:35, 12:50, 2] = 191
    pixels[40:70, 70:108, 2] = 87
    Image.fromarray(pixels).save(path)
    return pixels


def rectangle(identifier="a", category="class-1"):
    return {"id": identifier, "categoryId": category, "points": [[12, 10], [50, 10], [50, 35], [12, 35]]}


def verify_archive(archive_bytes: bytes, tmp_path: Path):
    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
        names = set(archive.namelist())
        manifest = json.loads(archive.read("manifest.json"))
        schema_path = Path(__file__).resolve().parents[2] / "docs/contracts/annotation-package-manifest-2.0.0.schema.json"
        jsonschema.Draft202012Validator(json.loads(schema_path.read_text()), format_checker=jsonschema.FormatChecker()).validate(manifest)
        assert names == {f["path"] for f in manifest["files"]} | {"manifest.json", "checksums.sha256"}
        for entry in manifest["files"]:
            blob = archive.read(entry["path"])
            assert len(blob) == entry["sizeBytes"]
            assert digest(blob) == entry["sha256"]
        lines = archive.read("checksums.sha256").decode().splitlines()
        expected = sorted(names - {"checksums.sha256"}, key=lambda name: name.encode())
        assert [line[66:] for line in lines] == expected
        for line in lines:
            assert line[64:66] == "  " and line[:64] == digest(archive.read(line[66:]))
        coco_path = tmp_path / "instances.json"
        coco_path.write_bytes(archive.read("instances.json"))
        # This is a real downstream COCO reader, not a check of our JSON serializer.
        coco = COCO(str(coco_path))
        return manifest, coco, {name: archive.read(name) for name in names}


def test_actual_qt_flow_with_historical_rotation_fixture_and_coco(tmp_path, qt_app, monkeypatch):
    source = tmp_path / "source.png"
    expected_pixels = image_file(source)
    workspace = tmp_path / "workspace"
    destination = tmp_path / "dataset.zip"
    warnings = []
    notices = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(str(args[-1])))
    monkeypatch.setattr(QMessageBox, "information", lambda *args: notices.append(str(args[-1])))
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(source), ""))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(destination), ""))
    window = StudioWindow(Studio(workspace))
    window.show()
    qt_app.processEvents()

    def wait_job():
        for _ in range(1000):
            if window._job is None:
                return
            worker_tick(10)
        pytest.fail("Background job did not finish")

    assert window.findChild(type(window.save_btn), "import_button").isVisible()
    QTest.mouseClick(window.findChild(type(window.save_btn), "import_button"), Qt.MouseButton.LeftButton)
    wait_job()
    assert window.asset["name"] == "source.png"
    source_id = window.asset["id"]

    def draw(points):
        QTest.mouseClick(window.tool_buttons["DRAW"], Qt.MouseButton.LeftButton)
        for point in points:
            p = window.canvas.map_point(point)
            QTest.mouseClick(window.canvas, Qt.MouseButton.LeftButton, pos=QPoint(round(p.x()), round(p.y())))
        assert window.finish.isEnabled()
        QTest.mouseClick(window.finish, Qt.MouseButton.LeftButton)
        assert not warnings

    draw([[12, 10], [53, 16], [48, 35], [12, 33]])
    window.category.setCurrentIndex(1)
    draw([[70, 40], [108, 40], [108, 70], [70, 70]])
    assert len(window.canvas.objects) == 2 and window.save_btn.isEnabled()
    QTest.mouseClick(window.save_btn, Qt.MouseButton.LeftButton)
    assert window.asset["revision"] == 1 and window.asset["status"] == "DRAFT"
    QTest.mouseClick(window.approve_btn, Qt.MouseButton.LeftButton)
    assert window.asset["revision"] == 2 and window.asset["status"] == "APPROVED"
    original_points = [item["points"] for item in window.canvas.objects]
    # Historical fixture only: the old dimension-swapping operation is no
    # longer offered by the Desktop. Preserve archive/replay regression.
    assert not window.augment_btn.isEnabled()
    historical = window.studio.augment(source_id, window.asset["revision"], "ROTATE_90_CW")
    window.load_asset(historical["id"])
    assert not warnings
    child_id = window.asset["id"]
    assert (window.asset["width"], window.asset["height"], window.asset["status"]) == (80, 120, "DRAFT")
    assert "maskRle" in window.canvas.objects[0]
    for old_points, changed in zip(original_points, window.canvas.objects):
        expected = [[80 - y, x] for x, y in old_points]
        assert np.allclose(changed["points"], expected, atol=1e-9)
    # The real rendered overlay is visible at an interior point of the rotated first object.
    qt_app.processEvents()
    overlay = window.canvas.grab().toImage()
    p = window.canvas.map_point([56, 30])
    shown = overlay.pixelColor(round(p.x()), round(p.y()))
    assert abs(shown.green() - 24) > 10
    QTest.mouseClick(window.approve_btn, Qt.MouseButton.LeftButton)
    assert window.asset["status"] == "APPROVED"
    QTest.mouseClick(window.export_btn, Qt.MouseButton.LeftButton)
    wait_job()
    assert destination.is_file() and not warnings
    QTest.mouseClick(window.submit_btn, Qt.MouseButton.LeftButton)
    wait_job()
    assert notices and "MOCK_ACCEPTED" in notices[-1] and "На сервер данные не отправлялись" in notices[-1]
    window.close()
    qt_app.processEvents()

    with Studio(workspace) as reopened:
        assert reopened.get_asset(source_id)["status"] == "APPROVED"
        assert reopened.get_asset(child_id)["parentId"] == source_id
        assert len(reopened.get_asset(child_id)["objects"]) == 2
        with sqlite3.connect(reopened.db_path) as db:
            assert db.execute("select count(*) from mock_submissions").fetchone()[0] == 1
            assert db.execute("select source_blob from assets where id=?", (source_id,)).fetchone()[0] == source.read_bytes()
    manifest, coco, files = verify_archive(destination.read_bytes(), tmp_path)
    assert len(coco.imgs) == 2 and len(coco.anns) == 4
    assert all(f.get("split") == "TRAIN" for f in manifest["files"] if f["kind"] in ("CANONICAL_IMAGE", "AUGMENTED_IMAGE"))
    images = list(coco.imgs.values())
    base_img = next(img for img in images if (img["width"], img["height"]) == (120, 80))
    child_img = next(img for img in images if (img["width"], img["height"]) == (80, 120))
    base_pixels = np.array(Image.open(io.BytesIO(files[base_img["file_name"]])))
    child_pixels = np.array(Image.open(io.BytesIO(files[child_img["file_name"]])))
    assert np.array_equal(base_pixels, expected_pixels)
    assert np.array_equal(child_pixels, np.rot90(base_pixels, -1))
    base_anns = {a["category_id"]: a for a in coco.loadAnns(coco.getAnnIds(imgIds=[base_img["id"]]))}
    child_anns = {a["category_id"]: a for a in coco.loadAnns(coco.getAnnIds(imgIds=[child_img["id"]]))}
    assert set(base_anns) == set(child_anns) == {1, 2}
    assert isinstance(child_anns[1]["segmentation"], dict) and child_anns[1]["iscrowd"] == 0
    for category in base_anns:
        base_mask, child_mask = coco.annToMask(base_anns[category]), coco.annToMask(child_anns[category])
        assert np.array_equal(child_mask, np.rot90(base_mask, -1))
        assert int(base_mask.sum()) == base_anns[category]["area"] == child_anns[category]["area"]


@pytest.mark.parametrize("operation", list(OPERATIONS))
def test_all_offered_transforms_move_real_mask_and_keep_source(tmp_path, operation):
    source = tmp_path / "source.png"
    image_file(source)
    with Studio(tmp_path / "workspace") as studio:
        asset = studio.import_file(source)
        rev = studio.save(asset["id"], 0, [rectangle()])
        rev = studio.approve_mock(asset["id"], rev["revision"])
        before = studio.get_image(asset["id"])
        child = studio.augment(asset["id"], rev["revision"], operation)
        assert studio.get_image(asset["id"]) == before
        assert child["status"] == "DRAFT" and child["parentId"] == asset["id"]
        assert child["objects"] != rev["objects"]
        assert child["groupId"] == asset["groupId"]
        assert studio.get_asset(asset["id"])["revision"] == 2


def test_bad_geometry_conflicts_and_mock_idempotency(tmp_path):
    source = tmp_path / "source.png"
    image_file(source)
    with Studio(tmp_path / "workspace") as studio:
        asset = studio.import_file(source)
        crossed = {"id": "x", "categoryId": "class-1", "points": [[0, 0], [40, 40], [0, 40], [40, 0]]}
        with pytest.raises(GeometryError):
            studio.save(asset["id"], 0, [crossed])
        assert studio.get_asset(asset["id"])["revision"] == 0
        rev = studio.save(asset["id"], 0, [rectangle()])
        with pytest.raises(ConflictError):
            studio.save(asset["id"], 0, [rectangle()])
        rev = studio.approve_mock(asset["id"], rev["revision"])
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            receipts = list(pool.map(lambda _: studio.mock_submit("same-key"), range(8)))
        assert all(r == receipts[0] for r in receipts)
        with sqlite3.connect(studio.db_path) as db:
            assert db.execute("select count(*) from mock_submissions").fetchone()[0] == 1
        studio.save(asset["id"], rev["revision"], [rectangle()])
        with pytest.raises(ValueError, match="Нет локально подтверждённых"):
            studio.export_bytes()
        latest = studio.get_asset(asset["id"])
        studio.approve_mock(asset["id"], latest["revision"])
        with pytest.raises(ConflictError):
            studio.mock_submit("same-key")


def test_orientation_is_normalized_and_source_preserved():
    image = Image.new("RGB", (3, 2), (20, 50, 80))
    exif = image.getexif()
    exif[274] = 6
    stream = io.BytesIO()
    image.save(stream, format="JPEG", exif=exif)
    raw = stream.getvalue()
    result = import_image(raw)
    assert (result["width"], result["height"]) == (2, 3)
    assert result["source"] == raw and result["sourceSha256"] == digest(raw)
    with Image.open(io.BytesIO(result["canonical"])) as canonical:
        assert canonical.getexif().get(274) is None
    with pytest.raises(ImageImportError):
        import_image(b"not an image")


@pytest.mark.parametrize("operation", list(OPERATIONS))
def test_irregular_polygon_uses_exact_rle_when_polygon_rasterizer_differs(tmp_path, operation):
    from pycocotools import mask as coco_mask
    from backend.studio.geometry import coco_stats
    source = tmp_path / "source.png"
    image_file(source)
    polygon = {"id": "oblique", "categoryId": "class-1",
               "points": [[5, 4], [40, 10], [38, 30], [10, 40]]}
    transform = {"HFLIP": np.fliplr, "VFLIP": np.flipud,
                 "ROTATE_90_CW": lambda m: np.rot90(m, -1),
                 "ROTATE_180": lambda m: np.rot90(m, 2),
                 "ROTATE_270_CW": lambda m: np.rot90(m, 1)}[operation]
    with Studio(tmp_path / "workspace") as studio:
        asset = studio.import_file(source)
        base = studio.save(asset["id"], 0, [polygon])
        base = studio.approve_mock(asset["id"], base["revision"])
        child = studio.augment(asset["id"], base["revision"], operation)
        source_mask = coco_mask.decode(coco_stats(base["objects"][0], 120, 80)["rle"])
        output_mask = coco_mask.decode(coco_stats(child["objects"][0], child["width"], child["height"])["rle"])
        assert np.array_equal(output_mask, transform(source_mask))
        assert "maskRle" in child["objects"][0]
        broken = json.loads(json.dumps(child["objects"]))
        broken[0]["points"][0][0] += 2
        with pytest.raises(ValueError, match="нельзя изменить"):
            studio.save(child["id"], child["revision"], broken)
        child = studio.approve_mock(child["id"], child["revision"])
        manifest, coco, files = verify_archive(studio.export_bytes(), tmp_path)
        ann = next(a for a in coco.anns.values() if isinstance(a["segmentation"], dict))
        assert ann["iscrowd"] == 0
        assert np.array_equal(coco.annToMask(ann), transform(source_mask))


def test_canvas_coordinate_roundtrip_without_rounding(tmp_path, qt_app):
    window = StudioWindow(Studio(tmp_path / "workspace"))
    window.resize(1100, 700)
    window.show()
    qt_app.processEvents()
    for point in ([0.0, 0.0], [12.345, 57.678], [959.7, 599.2]):
        result = window.canvas.canonical_point(window.canvas.map_point(point))
        assert np.allclose(result, point, atol=1e-6)
    window.close()


def test_four_rotations_keep_irregular_polygon_mask_and_image(tmp_path):
    from pycocotools import mask as coco_mask
    from backend.studio.geometry import coco_stats
    source = tmp_path / "source.png"
    image_file(source)
    obj = {"id": "curved", "categoryId": "class-1", "points": [[5, 4], [40, 10], [38, 30], [10, 40]]}
    with Studio(tmp_path / "workspace") as studio:
        asset = studio.import_file(source)
        asset = studio.save(asset["id"], 0, [obj])
        asset = studio.approve_mock(asset["id"], asset["revision"])
        original = studio.get_image(asset["id"])
        original_pixels = np.array(Image.open(io.BytesIO(original)))
        original_mask = coco_mask.decode(coco_stats(asset["objects"][0], 120, 80)["rle"])
        from backend.studio.augmentation_dedup import DuplicateAugmentation
        from backend.studio.geometry import transform_objects,OPERATIONS
        from backend.studio.images import transpose_png
        for _ in range(3):
            asset = studio.augment(asset["id"], asset["revision"], "ROTATE_90_CW")
            asset = studio.approve_mock(asset["id"], asset["revision"])
        # Fourth rotation remains a mathematical regression, but must not
        # publish a duplicate in the workspace.
        final, w, h = transform_objects(asset["objects"],asset["width"],asset["height"],"ROTATE_90_CW")
        final_pixels = np.array(Image.open(io.BytesIO(transpose_png(studio.get_image(asset["id"]),OPERATIONS["ROTATE_90_CW"][1]))))
        final_mask = coco_mask.decode(coco_stats(final[0],w,h)["rle"])
        assert np.array_equal(final_pixels, original_pixels)
        assert np.array_equal(final_mask, original_mask)
        assert np.allclose(final[0]["points"], obj["points"])
        before={a["id"] for a in studio.list_assets()}
        with pytest.raises(DuplicateAugmentation):
            studio.augment(asset["id"],asset["revision"],"ROTATE_90_CW")
        assert {a["id"] for a in studio.list_assets()}==before


def test_workspace_is_exclusive_and_reopens(tmp_path):
    workspace = tmp_path / "workspace"
    first = Studio(workspace)
    try:
        with pytest.raises(ConflictError, match="уже открыта"):
            Studio(workspace)
    finally:
        first.close()
    with Studio(workspace) as reopened:
        assert reopened.list_assets()[0]["id"] == "demo-image"
