"""Real Qt switch between existing Geometry canvas and a verified R9 editor shell."""
import copy
import os

import pytest
from PIL import Image

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QScrollArea, QWidget
from backend.studio.service import Studio
from desktop.app import Canvas, StudioWindow
from desktop.keypoint_studio import KeypointContextDialog
from desktop import keypoint_editor


def test_studio_keypoint_switch_keeps_geometry_and_legacy_database(tmp_path, monkeypatch):
    app=QApplication.instance() or QApplication([])
    image=tmp_path/"source.png"
    Image.new("RGB",(32,32),(11,22,33)).save(image)
    studio=Studio(tmp_path/"workspace")
    asset=studio.import_file(image)
    window=StudioWindow(studio)
    window.resize(1280,800)
    window.show()
    app.processEvents()
    window.load_asset(asset["id"])
    assert window.asset["id"]==asset["id"]
    original=copy.deepcopy(window.asset)
    normal_canvas=window.canvas
    original_objects=copy.deepcopy(normal_canvas.objects)

    class StubPanel(QWidget):
        def __init__(self,host,*context):
            super().__init__(host)
            self.canvas=Canvas()
            self.canvas._install_asset_image(host.canvas.image.copy(),copy.deepcopy(host.canvas.objects))
            self.inspector=QScrollArea()
            self.reject_close=False
            layout=QHBoxLayout(self)
            layout.addWidget(self.canvas)
            layout.addWidget(self.inspector)

        def confirm_close(self):
            return not self.reject_close

    monkeypatch.setattr(keypoint_editor,"KeypointPanel",StubPanel)
    monkeypatch.setattr(KeypointContextDialog,"exec",
                        lambda self:QDialog.DialogCode.Accepted)
    monkeypatch.setattr(KeypointContextDialog,"context",
                        lambda self:(tmp_path,"test-stub"))

    try:
        window.dirty=True
        window.toggle_keypoints()
        assert window.keypoint_panel is None
        assert "сохраните" in window.status.text()
        window.dirty=False

        window.toggle_keypoints()
        panel=window.keypoint_panel
        assert isinstance(panel,StubPanel)
        assert window.inspector_tabs.currentWidget() is panel.inspector
        assert not normal_canvas.isVisible()
        assert panel.canvas.isVisible()
        assert not window.left_panel.isEnabled()
        assert not window.save_btn.isEnabled()
        assert not window.undo_btn.isEnabled()
        assert not window.focus_btn.isEnabled()
        panel.reject_close=True
        assert window.leave_keypoints() is False
        assert window.keypoint_panel is panel
        panel.reject_close=False
        assert window.leave_keypoints() is True
        app.processEvents()
        assert window.keypoint_panel is None
        assert normal_canvas.isVisible()
        assert window.left_panel.isEnabled()
        assert window.canvas is normal_canvas
        assert window.canvas.objects==original_objects
        assert studio.get_asset(asset["id"])==original
    finally:
        if window.keypoint_panel is not None:
            window.keypoint_panel.reject_close=False
            window.leave_keypoints()
        assert window.close()
        window.deleteLater()
        app.processEvents()
