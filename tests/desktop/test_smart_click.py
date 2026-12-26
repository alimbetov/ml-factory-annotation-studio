"""Native Qt Smart Click routing; synthetic prediction, no accuracy claim."""
from qt_worker_wait import worker_tick
import threading
import numpy as np
import pytest
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt

from backend.studio.service import Studio
from backend.studio.segmentation import Proposal
from desktop.app import StudioWindow


@pytest.fixture
def editor(tmp_path,monkeypatch):
    app=QApplication.instance() or QApplication([])
    window=StudioWindow(Studio(tmp_path/"work"))
    window.show()
    app.processEvents()
    checkpoint=tmp_path/"fixture-only.pt"
    checkpoint.write_bytes(b"synthetic-test-only")
    monkeypatch.setattr(window,"ai_checkpoint",lambda model:checkpoint)
    calls=[]
    def predict(model,checkpoint,identity,png,category,prompts,refine,control):
        calls.append((model,prompts,refine))
        mask=np.zeros((identity.height,identity.width),dtype=np.uint8)
        mask[10:40,10:40]=1
        return Proposal.from_mask(identity,category,mask,model,"TEST_ONLY",.8)
    monkeypatch.setattr(window.sam,"predict",predict)
    try:
        yield window,calls
    finally:
        window._ai_timer.stop()
        if window._job:
            window._job.control.cancel()
            window._job.wait(10000)
            app.processEvents()
        window.dirty=False
        window.close()


def click(window,x,y):
    QTest.mouseClick(window.canvas,Qt.MouseButton.LeftButton,pos=window.canvas.map_point([x,y]).toPoint())


def wait_idle(window):
    for _ in range(1000):
        if not window._ai_timer.isActive() and window._job is None:
            return
        worker_tick(10)
    pytest.fail("Smart Click did not finish")


def tool(window,code):
    window.tool.setCurrentIndex(window.tool.findData(code))


def test_opt_in_debounce_refine_and_explicit_accept(editor):
    window,calls=editor
    tool(window,"AI_POS")
    click(window,20,20)
    QTest.qWait(250)
    assert not calls and not window.ai_smart_click.isChecked()
    window.clear_ai()
    window.ai_smart_click.setChecked(True)
    click(window,20,20)
    click(window,24,24)
    wait_idle(window)
    assert len(calls)==1 and len(calls[0][1].points)==2
    proposal=window.ai_proposal
    assert proposal is not None and not window.canvas.ai_preview.isNull()
    assert window.studio.get_asset("demo-image")["revision"]==0
    tool(window,"AI_NEG")
    click(window,60,60)
    wait_idle(window)
    assert len(calls)==2 and calls[1][2]==proposal.proposal_id
    assert calls[1][1].points[-1][2]==0
    assert window.studio.get_asset("demo-image")["revision"]==0
    QTest.mouseClick(window.ai_accept,Qt.MouseButton.LeftButton)
    assert window.asset["revision"]==1 and window.asset["status"]=="DRAFT"
    assert window.ai_proposal is None and not window.canvas.ai_points


def test_box_runs_only_after_second_corner(editor):
    window,calls=editor
    window.ai_smart_click.setChecked(True)
    tool(window,"AI_BOX")
    click(window,10,10)
    QTest.qWait(250)
    assert not calls
    click(window,40,40)
    wait_idle(window)
    assert len(calls)==1 and calls[0][1].box is not None
    assert window.asset["revision"]==0


@pytest.mark.parametrize("invalidate",["clear","model","tool","disable","reload"])
def test_pending_request_invalidated(editor,invalidate):
    window,calls=editor
    window.ai_smart_click.setChecked(True)
    tool(window,"AI_POS")
    click(window,20,20)
    assert window._ai_timer.isActive()
    if invalidate=="clear": window.clear_ai()
    elif invalidate=="model": window.ai_model.setCurrentIndex(window.ai_model.findData("small"))
    elif invalidate=="tool": tool(window,"DRAW")
    elif invalidate=="disable": window.ai_smart_click.setChecked(False)
    else: window.load_asset(window.asset["id"])
    QTest.qWait(300)
    assert not calls and window._job is None and window.ai_proposal is None


def test_negative_only_and_missing_weights_do_not_launch(editor,monkeypatch,tmp_path):
    window,calls=editor
    window.ai_smart_click.setChecked(True)
    tool(window,"AI_NEG")
    click(window,20,20)
    QTest.qWait(250)
    assert not calls
    tool(window,"AI_POS")
    monkeypatch.setattr(window,"ai_checkpoint",lambda _:tmp_path/"missing.pt")
    click(window,24,24)
    wait_idle(window)
    assert not calls and "веса" in window.status.text()


def test_late_result_after_clear_is_discarded(editor,monkeypatch):
    window,calls=editor
    gate=threading.Event()
    original=window.sam.predict
    def delayed(*args):
        assert gate.wait(5)
        return original(*args)
    monkeypatch.setattr(window.sam,"predict",delayed)
    window.ai_smart_click.setChecked(True)
    tool(window,"AI_POS")
    click(window,20,20)
    for _ in range(300):
        if window._job is not None: break
        worker_tick(10)
    try:
        assert window._job is not None
        window.clear_ai()
    finally:
        gate.set()
    wait_idle(window)
    assert len(calls)==1 and window.ai_proposal is None and window.canvas.ai_preview.isNull()
    assert window.asset["revision"]==0


def test_client_shell_unbound_project_cannot_auto_or_manual_infer(tmp_path,monkeypatch):
    from PIL import Image
    from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for
    from desktop.client_shell import ClientWindow
    app=QApplication.instance() or QApplication([])
    session=MockSession("annotator-a","plants")
    authority=MockCatalog(tmp_path/"authority")
    with Studio(workspace_for(authority.root,session)) as studio:
        window=ClientWindow(studio,session,authority)
        window.show()
        try:
            source=tmp_path/"photo.png"
            Image.new("RGB",(64,64),(50,100,200)).save(source)
            asset=studio.import_file(source)
            window.load_asset(asset["id"])
            window.open_page(window.editor_page)
            app.processEvents()
            calls=[]
            monkeypatch.setattr(window.sam,"predict",lambda *args:calls.append(args))
            window.ai_smart_click.setChecked(True)
            tool(window,"AI_POS")
            click(window,20,20)
            window.run_ai()
            QTest.qWait(300)
            assert not calls and window._job is None and not window.ai_run.isEnabled()
        finally:
            window.close()
