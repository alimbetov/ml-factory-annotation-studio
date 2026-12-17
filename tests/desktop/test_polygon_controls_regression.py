"""Regression: exercise the real project editor buttons, not direct geometry calls."""
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for
from backend.studio.project_taxonomy import fixture_snapshot
from backend.studio.service import Studio
from desktop.client_shell import ClientWindow


@pytest.mark.parametrize("focus_mode", [False, True])
def test_polygon_button_history_and_project_admission(tmp_path, focus_mode, monkeypatch, close_test_editor):
    app = QApplication.instance() or QApplication([])
    authority = MockCatalog(tmp_path)
    session = MockSession("annotator-a", "plants")
    with Studio(workspace_for(tmp_path, session)) as studio:
        window = ClientWindow(studio, session, authority)
        try:
            window.resize(1400, 850)
            window.show()
            window.open_page(window.editor_page)
            window.load_asset("demo-image")
            window.focus_btn.setChecked(focus_mode)
            app.processEvents()
            canvas = window.canvas

            def vertex(x, y):
                point = canvas.map_point([x, y]).toPoint()
                assert canvas.rect().contains(point)
                QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=point)
                app.processEvents()

            def click(button):
                assert button.isVisible() and button.isEnabled()
                QTest.mouseClick(button, Qt.MouseButton.LeftButton)
                app.processEvents()

            assert canvas.isEnabled()
            assert not window.finish.isEnabled() and not window.tool_buttons["DRAW"].isEnabled()
            vertex(100, 100)
            assert not canvas.pending and not canvas.objects
            assert "классификатору" in window.status.text()

            descriptor, raw = fixture_snapshot(session)
            window._accept_taxonomy(descriptor, window.taxonomy_cache.store(descriptor, raw))
            studio.bind_project_taxonomy(window.taxonomy_cache, descriptor, "demo-image", ["PL-LEAF"])
            window.load_asset("demo-image")
            window.category.setCurrentIndex(window.category.findData("PL-HEALTHY"))
            click(window.tool_buttons["DRAW"])
            assert not window.finish.isEnabled()
            vertex(100, 100)
            vertex(300, 100)
            assert not window.finish.isEnabled()
            vertex(300, 300)
            assert window.finish.isEnabled() and not window.save_btn.isEnabled()
            click(window.undo_btn)
            assert len(canvas.pending) == 2 and not window.finish.isEnabled()
            click(window.redo_btn)
            assert len(canvas.pending) == 3 and window.finish.isEnabled()
            click(window.undo_btn)
            click(window.undo_btn)
            click(window.undo_btn)
            assert not canvas.pending and window.redo_btn.isEnabled()
            click(window.redo_btn)
            click(window.redo_btn)
            click(window.redo_btn)
            click(window.finish)
            assert len(canvas.objects) == 1 and not canvas.pending and window.dirty
            assert canvas.objects[0]["categoryId"] == "PL-HEALTHY"
            assert canvas.tool_mode == "MOVE" and window.tool_buttons["MOVE"].isChecked()
            click(window.undo_btn)
            assert not canvas.objects and not window.dirty
            click(window.redo_btn)
            assert len(canvas.objects) == 1 and window.dirty
            click(window.save_btn)
            assert len(studio.get_asset("demo-image")["objects"]) == 1 and not window.dirty

            click(window.tool_buttons["DRAW"])
            vertex(100, 100)
            vertex(300, 100)
            click(window.undo_btn)
            vertex(300, 300)
            assert not window.redo_btn.isEnabled()
            canvas.setFocus()
            QTest.keyClick(canvas, Qt.Key.Key_Escape)
            assert not canvas.pending and not window.redo_btn.isEnabled()
            vertex(400, 100)
            vertex(500, 100)
            vertex(500, 200)
            canvas.setFocus()
            QTest.keyClick(canvas, Qt.Key.Key_Return)
            assert len(canvas.objects) == 2 and not canvas.pending and window.dirty

            # A stale dirty flag must not bypass the actual close guard.
            saved = studio.get_asset("demo-image")
            window.dirty = False
            assert window.draft_changed()
            questions = []
            def reject_discard(parent, title, message, *args, **kwargs):
                questions.append((parent, title))
                return QMessageBox.StandardButton.No
            with monkeypatch.context() as guard:
                guard.setattr(QMessageBox, "question", reject_discard)
                assert not window.close()
            assert questions == [(window, "Несохранённая разметка")]
            assert len(canvas.objects) == 2 and window.draft_changed()
            assert studio.get_asset("demo-image") == saved
        finally:
            close_test_editor(window)

@pytest.mark.parametrize("focus_mode", [False, True])
def test_close_on_first_vertex_and_right_drag(tmp_path, focus_mode, monkeypatch, close_test_editor):
    import copy
    import numpy as np
    app = QApplication.instance() or QApplication([])
    authority = MockCatalog(tmp_path)
    session = MockSession("annotator-a", "plants")
    with Studio(workspace_for(tmp_path, session)) as studio:
        window = ClientWindow(studio, session, authority)
        errors = []
        monkeypatch.setattr(window, "show_error", lambda exc: errors.append(str(exc)))
        window.canvas.editFailed = lambda exc: errors.append(str(exc))
        try:
            descriptor, raw = fixture_snapshot(session)
            window._accept_taxonomy(descriptor, window.taxonomy_cache.store(descriptor, raw))
            studio.bind_project_taxonomy(window.taxonomy_cache, descriptor, "demo-image", ["PL-LEAF"])
            window.resize(1400, 850)
            window.show()
            window.open_page(window.editor_page)
            window.load_asset("demo-image")
            window.category.setCurrentIndex(window.category.findData("PL-HEALTHY"))
            window.focus_btn.setChecked(focus_mode)
            app.processEvents()
            canvas = window.canvas

            def pos(p):
                result = canvas.map_point(p).toPoint()
                assert canvas.rect().contains(result)
                return result

            def click(p, button=Qt.MouseButton.LeftButton):
                QTest.mouseClick(canvas, button, pos=pos(p))
                app.processEvents()

            def draw(points):
                QTest.mouseClick(window.tool_buttons["DRAW"], Qt.MouseButton.LeftButton)
                for p in points:
                    click(p)
                click(points[0])

            draw([(160,160),(420,160),(420,360),(160,360)])
            assert len(canvas.objects) == 1 and len(canvas.objects[0]["points"]) == 4
            assert not canvas.pending and canvas.tool_mode == "MOVE"
            original = copy.deepcopy(canvas.objects)
            # A click on empty image cannot start a new polygon.
            click((650,450))
            assert not canvas.pending and canvas.objects == original
            errors.clear()
            # Actual right-button click selects a vertex without changing geometry.
            start = original[0]["points"][0]
            click(start, Qt.MouseButton.RightButton)
            assert canvas.vertex_index == 0 and canvas.objects == original
            destination = pos((130,130))
            expected = canvas.canonical_point(destination)
            QTest.mousePress(canvas, Qt.MouseButton.RightButton, pos=pos(start))
            QTest.mouseMove(canvas, destination, 20)
            assert canvas.objects == original  # preview is not authoritative
            QTest.mouseRelease(canvas, Qt.MouseButton.RightButton, pos=destination)
            app.processEvents()
            assert np.allclose(canvas.objects[0]["points"][0], expected)
            moved = copy.deepcopy(canvas.objects)
            assert moved != original and not canvas.pending
            QTest.mouseClick(window.undo_btn, Qt.MouseButton.LeftButton)
            assert canvas.objects == original
            QTest.mouseClick(window.redo_btn, Qt.MouseButton.LeftButton)
            assert canvas.objects == moved
            # Explicit new polygon; right-click on another object's vertex selects it.
            draw([(550,150),(780,150),(780,350),(550,350)])
            assert len(canvas.objects) == 2 and canvas.tool_mode == "MOVE"
            click(canvas.objects[1]["points"][0], Qt.MouseButton.RightButton)
            assert window.object_list.currentRow() == 1 and canvas.vertex_index == 0
            assert not canvas.pending and not errors
            QTest.mouseClick(window.save_btn, Qt.MouseButton.LeftButton)
            assert studio.get_asset("demo-image")["objects"] == canvas.objects
        finally:
            close_test_editor(window)



def test_list_double_click_polygon_edit(tmp_path, close_test_editor):
    import copy
    import numpy as np
    app = QApplication.instance() or QApplication([])
    authority = MockCatalog(tmp_path)
    session = MockSession("annotator-a", "plants")
    with Studio(workspace_for(tmp_path, session)) as studio:
        window = ClientWindow(studio, session, authority)
        try:
            descriptor, raw = fixture_snapshot(session)
            window._accept_taxonomy(descriptor, window.taxonomy_cache.store(descriptor, raw))
            studio.bind_project_taxonomy(window.taxonomy_cache, descriptor, "demo-image", ["PL-LEAF"])
            window.resize(1400, 850)
            window.show()
            window.open_page(window.editor_page)
            window.load_asset("demo-image")
            window.category.setCurrentIndex(window.category.findData("PL-HEALTHY"))
            app.processEvents()
            canvas = window.canvas
            for points in [[(160,160),(420,160),(420,360),(160,360)],
                           [(550,150),(780,150),(780,350),(550,350)]]:
                QTest.mouseClick(window.tool_buttons["DRAW"], Qt.MouseButton.LeftButton)
                for point in points:
                    QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=canvas.map_point(point).toPoint())
                QTest.mouseClick(window.finish, Qt.MouseButton.LeftButton)
            original = copy.deepcopy(canvas.objects)
            assert len(original) == 2
            listing = window.object_list
            def row_click(row, double=False):
                point = listing.visualItemRect(listing.item(row)).center()
                action = QTest.mouseDClick if double else QTest.mouseClick
                action(listing.viewport(), Qt.MouseButton.LeftButton, pos=point)
                app.processEvents()
            row_click(0)
            assert canvas.selected_index == 0 and canvas.list_polygon_edit is False
            assert canvas.objects == original
            row_click(0, True)
            assert canvas.list_polygon_edit is True and canvas.tool_mode == "MOVE"
            start = canvas.map_point(original[0]["points"][0]).toPoint()
            end = canvas.map_point((130,130)).toPoint()
            expected = canvas.canonical_point(end)
            QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=start)
            QTest.mouseMove(canvas, end, 20)
            QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=end)
            assert np.allclose(canvas.objects[0]["points"][0], expected)
            assert canvas.objects[1] == original[1]
            row_click(1, True)
            assert canvas.selected_index == 1 and canvas.list_polygon_edit is True
            QTest.keyClick(canvas, Qt.Key.Key_Escape)
            assert canvas.list_polygon_edit is False
            canvas.edit_block_reason = "Read only"
            row_click(0, True)
            assert canvas.list_polygon_edit is False
        finally:
            close_test_editor(window)
