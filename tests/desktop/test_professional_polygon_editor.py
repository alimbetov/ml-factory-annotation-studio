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
