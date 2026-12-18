"""Regression coverage for native geometry actions and selected mask disagreement."""
import copy
import numpy as np
import pytest
from PySide6.QtWidgets import QApplication
from pycocotools import mask as coco_mask
from backend.studio.db import demo_png
from backend.studio.geometry import GeometryError, coco_stats, transform_objects
from desktop.app import Canvas


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_edit_vertices_is_atomic_and_undoable(app):
    canvas = Canvas()
    base = {"id": "a", "categoryId": "class-1", "points": [[10,10],[40,10],[40,40],[10,40]]}
    canvas.set_asset(demo_png(), [base])
    canvas.set_overlay("POLYGON", 0)
    canvas.move_vertex(0, [8, 8])
    canvas.insert_vertex(1, [42, 25])
    canvas.delete_vertex(2)
    before = copy.deepcopy(canvas.objects)
    with pytest.raises(GeometryError):
        canvas.move_vertex(0, [40, 40])
    assert canvas.objects == before
    canvas.undo()
    assert len(canvas.objects[0]["points"]) == 5
    canvas.redo()
    assert canvas.objects == before


def test_rle_diff_and_protected_vertices(app):
    canvas = Canvas()
    base = {"id":"oblique","categoryId":"class-1","points":[[5,4],[40,10],[38,30],[10,40]]}
    objects, w, h = transform_objects([base], 960, 600, "HFLIP")
    assert "maskRle" in objects[0]
    canvas.set_asset(demo_png(), objects)
    canvas.set_overlay("DIFF", 0)
    rle = coco_mask.decode(coco_stats(objects[0], w, h)["rle"])
    contour = {k:v for k,v in objects[0].items() if k != "maskRle"}
    polygon = coco_mask.decode(coco_stats(contour, w, h)["rle"])
    expected = 2*(rle & (1-polygon)) + (polygon & (1-rle))
    assert np.any(expected)
    preview = canvas.mask_preview
    pixels = np.frombuffer(preview.constBits(), dtype=np.uint8).reshape(h, preview.bytesPerLine())[:, :w]
    assert np.array_equal(expected, pixels)
    with pytest.raises(ValueError, match="RLE"):
        canvas.move_vertex(0, [10, 10])
    assert canvas.objects == objects


def test_midpoints_guard_and_closed_edge(app):
    canvas = Canvas()
    base = {"id": "a", "categoryId": "class-1", "points": [[10,10],[40,10],[40,40],[10,40]]}
    canvas.set_asset(demo_png(), [base])
    assert not canvas.can_insert_midpoints(all_edges=True)
    canvas.set_overlay("POLYGON", 0)
    canvas.insert_edge_midpoint(3)
    assert canvas.objects[0]["points"][-1] == [10,25]
    canvas.undo()
    canvas.pending = [[20,20]]
    assert not canvas.can_insert_midpoints(all_edges=True)
    canvas.cancel_pending()
    canvas.edit_block_reason = "blocked"
    assert not canvas.can_insert_midpoints()
    canvas.edit_block_reason = ""
    # Boundary check does not allocate or validate a large polygon.
    canvas.objects[0]["points"] = [[0,0]] * 2501
    assert not canvas.can_insert_midpoints(all_edges=True)
    canvas.objects[0]["points"] = [[0,0]] * 5000
    assert not canvas.can_insert_midpoints()
    # An integer axis-aligned rectangle remains exactly representable after
    # HFLIP. Transformation alone is not a reason to forbid editing.
    objects, _, _ = transform_objects([base], 960, 600, "HFLIP")
    assert "maskRle" not in objects[0]
    canvas.set_asset(demo_png(), objects)
    canvas.set_overlay("POLYGON", 0)
    assert canvas.can_insert_midpoints(all_edges=True)
    canvas.insert_all_midpoints()
    assert len(canvas.objects[0]["points"]) == 8
    canvas.undo()
    assert canvas.objects == objects

    # The independently tested oblique fixture has asymmetric COCO raster
    # edge tie-breaking and therefore retains authoritative lossless RLE.
    oblique = {"id":"oblique","categoryId":"class-1","points":[[5,4],[40,10],[38,30],[10,40]]}
    objects, _, _ = transform_objects([oblique], 960, 600, "HFLIP")
    assert "maskRle" in objects[0]
    canvas.set_asset(demo_png(), objects)
    canvas.set_overlay("POLYGON", 0)
    assert not canvas.can_insert_midpoints(all_edges=True)
    assert not canvas.can_insert_midpoints()
    with pytest.raises(ValueError):
        canvas.insert_all_midpoints()
    with pytest.raises(ValueError):
        canvas.insert_edge_midpoint(0)
    assert canvas.objects == objects


def test_geometry_toolkit_defaults_without_dev_environment(app, monkeypatch):
    for name in ("RECTANGLE", "ELLIPSE", "FREEHAND", "OBB", "DERIVED_VIEWS"):
        monkeypatch.delenv("MLF_DEV_" + name, raising=False)
    canvas = Canvas()
    assert canvas.professional_box
    assert canvas.ellipse_enabled
    assert canvas.freehand_enabled
    assert canvas.obb_enabled
    # Visibility is not permission to write versioned geometry into legacy storage.
    assert not canvas.intent_enabled
