"""Actual workspace lock and fresh Qt window recovery; not a physical desktop test."""
import pytest
from PySide6.QtWidgets import QApplication,QMessageBox
from backend.studio.service import DesktopStudio
from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
from desktop.client_shell import ClientWindow,run_mock_workspaces
from desktop.connection_profile import ConnectionProfile

def test_locked_target_returns_to_previous_scope(tmp_path,monkeypatch):
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path)
    a=MockSession("annotator-a","plants");b=MockSession("annotator-a","industrial")
    windows=[];warnings=[]
    monkeypatch.setattr(QMessageBox,"warning",lambda *args:warnings.append(args[2]))
    def factory(studio,session,authority,profile):
        w=ClientWindow(studio,session,authority,profile);windows.append(w);return w
    class Events:
        def exec(self):
            w=windows[-1]
            assert w.session==a and w.studio.workspace==workspace_for(tmp_path,a)
            if len(windows)==1:w.next_session=b
            w.close()
            return 0
    # Real separate FileLock on target, not a fabricated exception.
    with DesktopStudio(workspace_for(tmp_path,b)):
        assert run_mock_workspaces(Events(),tmp_path,a,authority,ConnectionProfile(),window_factory=factory)==0
    assert len(windows)==2 and len(warnings)==1
    assert windows[0] is not windows[1]
    assert windows[1].project_selector.currentData()=="plants"
