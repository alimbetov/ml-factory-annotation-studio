"""Actual offscreen Qt dialog/worker controls with synthetic duplicate bytes.

Only confirmation/message boxes are stubbed, not the retention engine,
dialog, selection, user action signal, report worker or database.
"""
import os
import time
import pytest
from PySide6.QtCore import QTimer,Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QDialog,QComboBox,QPushButton,QSpinBox,QMessageBox
from backend.studio.images import digest
from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
from backend.studio.retention import WorkspaceRetention,DAY
from backend.studio.service import Studio
from desktop.client_shell import ClientWindow

@pytest.mark.parametrize("action",["quarantine","cancel","restore","purge","policy"])
def test_actual_storage_dialog_controls(tmp_path,monkeypatch,action):
    app=QApplication.instance() or QApplication([])
    root=tmp_path/"authority"
    authority=MockCatalog(root);session=MockSession("annotator-a","plants")
    with Studio(workspace_for(root,session)) as studio:
        original=studio.get_image("demo-image")
        now=time.time()
        path=studio.workspace/"objects"/digest(original)[:2]/".pending-abcdefgh"
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(original);os.utime(path,(now-10*DAY,now-10*DAY))
        relative=path.relative_to(studio.workspace).as_posix()
        ident=None
        if action in ("restore","purge"):
            # Synthetic clock for initial quarantine. Real UI uses real time.
            initial=now-8*DAY if action=="purge" else now
            ident=WorkspaceRetention(studio,clock=lambda:initial).quarantine(relative)
        window=ClientWindow(studio,session,authority)
        warnings=[];errors=[];handled=[]
        monkeypatch.setattr(QMessageBox,"warning",lambda *args,**kw:warnings.append(str(args[-1])))
        monkeypatch.setattr(QMessageBox,"information",lambda *args,**kw:QMessageBox.StandardButton.Ok)
        monkeypatch.setattr(QMessageBox,"question",lambda *args,**kw:
            QMessageBox.StandardButton.No if action=="cancel" else QMessageBox.StandardButton.Yes)
        timer=QTimer()
        deadline=time.monotonic()+30
        def drive():
            dialog=app.activeModalWidget()
            if not isinstance(dialog,QDialog) or dialog.objectName()!="retention_dialog":return
            try:
                if time.monotonic()>deadline:
                    errors.append("Dialog timeout");dialog.reject();return
                timer.stop()
                if action=="policy":
                    dialog.findChild(QSpinBox,"retention_material_days").setValue(365)
                    QTest.mouseClick(dialog.findChild(QPushButton,"retention_save"),Qt.MouseButton.LeftButton)
                else:
                    combo=dialog.findChild(QComboBox,"retention_choices")
                    desired=("quarantine" if action=="cancel" else action,
                             relative if action in ("quarantine","cancel") else ident)
                    options=[combo.itemData(i) for i in range(combo.count())]
                    if action=="restore":assert not any(x[0]=="purge" for x in options)
                    idx=next(i for i,x in enumerate(options) if tuple(x)==desired)
                    combo.setCurrentIndex(idx)
                    QTest.mouseClick(dialog.findChild(QPushButton,"retention_apply"),Qt.MouseButton.LeftButton)
                    if action=="cancel":
                        assert dialog.isVisible()
                        dialog.reject()
                handled.append(action)
            except Exception as exc:
                errors.append(repr(exc));dialog.reject()
        timer.timeout.connect(drive)
        try:
            window.show();app.processEvents()
            timer.start(20)
            window.findChild(QPushButton,"storage_retention").click()
            while (window._job is not None or not handled) and time.monotonic()<deadline and not errors and not warnings:
                app.processEvents();time.sleep(.01)
            assert handled==[action] and not errors and not warnings,(handled,errors,warnings)
            assert window._job is None
            r=WorkspaceRetention(studio)
            records=r.report()["quarantineRecords"]
            if action=="quarantine":
                assert not path.exists() and records[0]["state"]=="QUARANTINED"
            elif action=="restore":
                assert path.read_bytes()==original and records[0]["state"]=="RESTORED"
            elif action=="purge":
                assert not path.exists() and records[0]["state"]=="PURGED"
                assert not (studio.workspace/"retention-quarantine"/ident).exists()
            elif action=="cancel":
                assert path.read_bytes()==original and not records
            else:
                assert r.policy().material_days==365 and path.read_bytes()==original and not records
            assert studio.get_image("demo-image")==original and r.report()["materialEligible"]==0
        finally:
            timer.stop()
            if window._job is not None:
                window._job.wait(30000);app.processEvents()
            window.close()
