"""Native Qt dialog route and explicit group selection (offscreen)."""
import time
from PySide6.QtWidgets import QApplication, QPushButton
from PySide6.QtCore import QCoreApplication, QEvent
from PIL import Image
from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for
from backend.studio.mock_intake import MockIntake
from backend.studio.service import Studio
from desktop.dataset_manager import DatasetManagerDialog
from test_mock_dataset import submit, REVIEWER

def test_manager_group_selector(tmp_path):
    app = QApplication.instance() or QApplication([])
    authority = MockCatalog(tmp_path/"authority")
    session = MockSession("annotator-a","plants")
    path = tmp_path/"image.png"
    Image.new("RGB",(64,64),(50,100,200)).save(path)
    with Studio(workspace_for(authority.root,session)) as studio:
        MockIntake(studio,session,authority)
        _,group = submit(studio,authority,session,path)
    dialog = DatasetManagerDialog(authority,REVIEWER)
    deadline = time.monotonic()+30
    while dialog.job is not None and time.monotonic()<deadline:
        app.processEvents()
        time.sleep(.01)
    assert dialog.job is None
    assert dialog.receipts.count() == 1
    dialog.receipts.item(0).setSelected(True)
    assert set(dialog.group_controls) == {group}
    assert dialog.group_controls[group].currentText() == "UNASSIGNED"
    dialog.group_controls[group].setCurrentText("TRAIN")
    assert dialog.group_controls[group].currentText() == "TRAIN"
    assert any("Экспортировать" in b.text() for b in dialog.findChildren(QPushButton))
    dialog.close()
    dialog.deleteLater()
    QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
    app.processEvents()


def test_dataset_actions_fit_compact_native_font(tmp_path):
    """All existing actions fit the 1280x800 target with chrome allowance."""
    from PySide6.QtCore import QPoint, QRect, Qt
    from PySide6.QtWidgets import QLabel
    app = QApplication.instance() or QApplication([])
    original = app.font()
    authority = MockCatalog(tmp_path/"authority")
    session=MockSession("annotator-a","plants")
    path=tmp_path/"populated.png"
    Image.new("RGB",(64,64),(50,100,200)).save(path)
    with Studio(workspace_for(authority.root,session)) as studio:
        MockIntake(studio,session,authority)
        _,group=submit(studio,authority,session,path)
    assert len(group)>30
    try:
        for pixels in (19,24):
            font=app.font()
            font.setPixelSize(pixels)  # logical pixels, independent of platform DPI
            app.setFont(font)
            dialog=DatasetManagerDialog(authority,REVIEWER)
            try:
                dialog.resize(1200,720)
                dialog.show()
                deadline=time.monotonic()+30
                while dialog.job is not None and time.monotonic()<deadline:
                    app.processEvents()
                    time.sleep(.01)
                app.processEvents()
                assert dialog.job is None and dialog.receipts.count()==1
                item=dialog.receipts.item(0)
                item.setSelected(True)
                assert item.data(Qt.ItemDataRole.UserRole)[2]==group
                assert group in item.toolTip()
                assert dialog.width()<=1200 and dialog.height()<=720
                buttons=dialog.findChildren(QPushButton)
                assert len(buttons)==11
                for button in buttons:
                    rect=QRect(button.mapTo(dialog,QPoint(0,0)),button.size())
                    assert button.isVisible() and dialog.rect().contains(rect),button.text()
                    assert button.width()>=button.sizeHint().width(),button.text()
                # Default dialog width, real long group ID and populated combo.
                dialog.resize(920,720)
                app.processEvents()
                combo=dialog.group_controls[group]
                viewport=dialog.groups.viewport()
                rect=QRect(combo.mapTo(viewport,QPoint(0,0)),combo.size())
                assert viewport.rect().contains(rect),(group,rect,viewport.rect())
                label=dialog.groups.itemWidget(dialog.groups.item(0)).findChild(QLabel)
                assert label.toolTip()==group and label.accessibleName()==group
                combo.setCurrentText("TRAIN")
                assert dialog.group_controls[group].currentText()=="TRAIN"
            finally:
                dialog.close()
                dialog.deleteLater()
                QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
                app.processEvents()
    finally:
        app.setFont(original)
