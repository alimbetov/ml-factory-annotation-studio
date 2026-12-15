"""Professional polygon editor: canonical geometry and local guard regression."""
import copy
import pytest
from PySide6.QtCore import QPointF
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication
from backend.studio.geometry import GeometryError
from desktop.app import Canvas


@pytest.fixture
def canvas():
    app = QApplication.instance() or QApplication([])
    widget = Canvas()
    widget.resize(800, 600)
    widget.image = QImage(600, 400, QImage.Format.Format_RGB32)
    widget.objects = [{"id":"p","categoryId":"class-1","points":[[100.,100.],[300.,100.],[300.,250.],[100.,250.]]}]
    widget.selected_index = 0
    widget.set_tool("MOVE")
    yield widget
    widget.close()


def test_projection_translation_and_undo(canvas):
    original = copy.deepcopy(canvas.objects)
    edge = canvas.edge_projection(canvas.map_point([200,100]))
    assert edge[0] == 0 and edge[1] == pytest.approx([200,100])
    canvas.insert_vertex(*edge)
    assert len(canvas.objects[0]["points"]) == 5
    canvas.undo()
    assert canvas.objects == original
    points = canvas.translated_points([200,150],[900,900],original[0]["points"])
    assert max(p[0] for p in points) == 600
    assert max(p[1] for p in points) == 400
    assert points[1][0]-points[0][0] == 200
    canvas.edit_vertices(points)
    canvas.undo()
    assert canvas.objects == original


def test_protected_and_invalid_geometry(canvas):
    original = copy.deepcopy(canvas.objects)
    canvas.locked_objects.add("p")
    assert not canvas.can_insert_midpoints()
    with pytest.raises(ValueError):
        canvas.move_vertex(0,[90,90])
    canvas.remove_object(0)
    assert canvas.objects == original
    canvas.locked_objects.clear()
    canvas.hidden_objects.add("p")
    assert not canvas.can_insert_midpoints()
    canvas.hidden_objects.clear()
    invalid = [[100,100],[300,250],[300,100],[100,250]]
    assert canvas.preview_geometry(invalid)
    with pytest.raises(GeometryError):
        canvas.edit_vertices(invalid)
    assert canvas.objects == original and not canvas.can_undo()
    canvas.focus_object()
    assert canvas.zoom >= 1


def test_actual_mouse_edge_delete_and_translation(canvas):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    canvas.show()
    canvas.list_polygon_edit = True
    QApplication.processEvents()
    original = copy.deepcopy(canvas.objects)
    edge = canvas.map_point([200,100]).toPoint()
    QTest.mouseMove(canvas, edge)
    QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=edge)
    assert len(canvas.objects[0]["points"]) == 5
    QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=edge)
    assert canvas.vertex_index == 1
    QTest.keyClick(canvas, Qt.Key.Key_Delete)
    assert canvas.objects == original
    origin = canvas.map_point([200,175]).toPoint()
    target = canvas.map_point([240,195]).toPoint()
    QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=origin)
    QTest.mouseMove(canvas, target, 20)
    assert canvas.objects == original
    QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=target)
    assert canvas.objects != original
    for a,b in zip(original[0]["points"], canvas.objects[0]["points"]):
        assert b[0]-a[0] == pytest.approx(40, abs=2)
        assert b[1]-a[1] == pytest.approx(20, abs=2)
    canvas.undo()
    assert canvas.objects == original


def test_selection_identity_and_hidden_history(canvas):
    canvas.set_overlay("POLYGON", 0)
    canvas.list_polygon_edit = True
    other = {"id":"other","categoryId":"class-1","points":[[350.,100.],[450.,100.],[450.,200.]]}
    canvas.objects.insert(0, other)
    canvas.set_overlay("POLYGON", 0)
    assert canvas.selected_object_id == "other"
    assert canvas.list_polygon_edit is False
    canvas.set_overlay("POLYGON", 1)
    canvas.move_vertex(0,[90,90])
    canvas.hidden_objects.add("p")
    assert not canvas.can_undo()
    canvas.hidden_objects.clear()
    assert canvas.can_undo()


def test_noop_and_gesture_mutation_guards(canvas):
    original = copy.deepcopy(canvas.objects)
    canvas.edit_vertices(copy.deepcopy(original[0]["points"]))
    assert not canvas.can_undo()
    canvas.translation = ([200,150], "p", copy.deepcopy(original[0]["points"]))
    assert not canvas.can_undo()
    with pytest.raises(ValueError):
        canvas.delete_vertex(0)
    canvas.remove_object(0)
    assert canvas.objects == original
    canvas.zoom = 2
    canvas.reset_view()
    assert canvas.zoom == 2
    canvas.cancel_pending()
    assert not canvas.geometry_gesture_active()
    canvas.reset_view()
    assert canvas.zoom == 1


def test_nonpolygon_overlay_leaves_edit_mode(canvas):
    canvas.set_overlay("POLYGON", 0)
    canvas.list_polygon_edit = True
    canvas.set_overlay("MASK", 0)
    assert canvas.list_polygon_edit is False
    assert canvas.mask_preview.isNull() is False
