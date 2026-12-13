"""Native widget regressions: coordinate transform, history and exact mask preview."""
import numpy as np
import pytest
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QApplication
from pycocotools import mask as coco_mask

from backend.studio.geometry import coco_stats, transform_objects
from backend.studio.db import demo_png
from desktop.app import Canvas, StudioWindow
from backend.studio.service import Studio


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_history_and_zoom_roundtrip(app, tmp_path):
    window = StudioWindow(Studio(tmp_path / "work"))
    try:
        canvas = window.canvas
        canvas.zoom = 3.25
        canvas.pan = QPointF(31, -20)
        point = [12.345, 57.678]
        assert np.allclose(canvas.canonical_point(canvas.map_point(point)), point)
        canvas.pending = [[10, 10], [50, 10], [30, 50]]
        canvas.finish_polygon()
        assert window.dirty and len(canvas.objects) == 1
        canvas.undo()
        assert not window.dirty and not canvas.objects
        canvas.redo()
        assert window.dirty and len(canvas.objects) == 1
        canvas.remove_object(0)
        canvas.undo()
        assert len(canvas.objects) == 1
        canvas.reset_view()
        assert canvas.zoom == 1 and canvas.pan == QPointF()
    finally:
        # Avoid a modal discard prompt during the offscreen regression.
        window.dirty = False
        window.close()


def test_selected_exact_rle_preview(app):
    canvas = Canvas()
    base = {"id": "oblique", "categoryId": "class-1",
            "points": [[5, 4], [40, 10], [38, 30], [10, 40]]}
    objects, width, height = transform_objects([base], 960, 600, "HFLIP")
    assert "maskRle" in objects[0]
    canvas.set_asset(demo_png(), objects)
    canvas.set_overlay("MASK", 0)
    expected = coco_mask.decode(coco_stats(objects[0], width, height)["rle"])
    preview = canvas.mask_preview
    assert (preview.width(), preview.height()) == (width, height)
    stride = preview.bytesPerLine()
    data = np.frombuffer(preview.constBits(), dtype=np.uint8).reshape(height, stride)[:, :width]
    assert np.array_equal(data, expected)
    assert preview.pixelColor(0, 0).alpha() == 0
    canvas.set_overlay("COMBINED", 0)
    assert not canvas.mask_preview.isNull()
    canvas.set_overlay("POLYGON", 0)
    assert canvas.mask_preview.isNull()
