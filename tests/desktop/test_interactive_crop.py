from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt,QPoint
from PySide6.QtTest import QTest
from backend.studio.db import demo_png
from desktop.preparation_dialog import PreparationDialog

def test_crop_canvas_drag_and_preview():
    app=QApplication.instance() or QApplication([])
    dialog=PreparationDialog(demo_png())
    dialog.show()
    app.processEvents()
    canvas=dialog.crop_canvas
    rect=canvas.image_rect()
    a=QPoint(round(rect.x()+.2*rect.width()),round(rect.y()+.2*rect.height()))
    b=QPoint(round(rect.x()+.7*rect.width()),round(rect.y()+.7*rect.height()))
    QTest.mousePress(canvas,Qt.MouseButton.LeftButton,pos=a)
    QTest.mouseMove(canvas,b)
    QTest.mouseRelease(canvas,Qt.MouseButton.LeftButton,pos=b)
    assert dialog.crop.isChecked()
    assert abs(dialog.w.value()-480)<8 and abs(dialog.h.value()-300)<8
    dialog.render_preview()
    assert dialog.preview_sha and dialog.recipe.crop[2:]==(dialog.w.value(),dialog.h.value())
    dialog.rotation.setValue(90)
    assert canvas.pix.isNull() and dialog.preview_sha is None
    dialog.refresh_crop()
    assert (canvas.pix.width(),canvas.pix.height())==(600,960)
    dialog.preset.setCurrentText("256")
    assert canvas.fixed==(256,256)
    assert canvas.selection((0,0),(0,0))==(0,0,256,256)
    dialog.close()
