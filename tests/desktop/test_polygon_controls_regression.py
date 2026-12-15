"""Regression: exercise the real project editor buttons, not direct geometry calls."""
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for
from backend.studio.project_taxonomy import fixture_snapshot
from backend.studio.service import Studio
from desktop.client_shell import ClientWindow


@pytest.mark.parametrize("focus_mode", [False, True])
def test_polygon_button_history_and_project_admission(tmp_path, focus_mode):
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
            click(window.undo_btn)
            assert not canvas.objects and not window.dirty
            click(window.redo_btn)
            assert len(canvas.objects) == 1 and window.dirty
            click(window.save_btn)
            assert len(studio.get_asset("demo-image")["objects"]) == 1 and not window.dirty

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
        finally:
            window.dirty = False
            window.canvas.cancel_pending()
            window.close()
            window.deleteLater()
            app.processEvents()
