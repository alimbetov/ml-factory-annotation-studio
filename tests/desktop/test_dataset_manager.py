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
