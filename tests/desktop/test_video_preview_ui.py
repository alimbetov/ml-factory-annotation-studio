import hashlib,io
from types import SimpleNamespace
import numpy as np
import pytest
from PIL import Image
from PySide6.QtWidgets import QApplication,QWidget,QDialog
from backend.studio.segmentation import ImageIdentity,Proposal
from backend.studio.cv2d_video_preview import BoundFrame
from backend.studio.video_onnx_cpu import MODEL,model_fingerprint
from desktop.video_preview_ui import ReviewDialog,enabled

def test_developer_gate(monkeypatch):
    monkeypatch.delenv("MLF_VIDEO_DEV",raising=False)
    assert not enabled()
    monkeypatch.setenv("MLF_VIDEO_DEV","1")
    assert enabled()

def test_native_review_selection_and_lost_mask():
    app=QApplication.instance() or QApplication([])
    buf=io.BytesIO();Image.new("RGB",(32,24)).save(buf,format="PNG");raw=buf.getvalue()
    class Window(QWidget):pass
    window=Window();window.studio=SimpleNamespace(get_image=lambda identifier:raw)
    rows=[]
    for i in range(2):
        identity=ImageIdentity(str(i),hashlib.sha256(raw).hexdigest(),0,32,24)
        frame=BoundFrame(identity,"src",1,"a"*64,"video",i,i,("p","tax","1","b"*64))
        mask=np.zeros((24,32),np.uint8);mask[2:8,2:8]=1
        rows.append((frame,{"track1":Proposal.from_mask(identity,"damage",mask,MODEL,model_fingerprint(),.9) if i==0 else None}))
    dialog=ReviewDialog(window,rows)
    try:
        assert dialog.accept_btn.isEnabled() and not dialog.image.pixmap().isNull()
        dialog.next_btn.click()
        assert dialog.timeline.value()==1 and not dialog.next_btn.isEnabled()
        assert not dialog.accept_btn.isEnabled() and dialog.selected()[1] is None
        dialog.timeline.setValue(0)
        assert dialog.frames.currentIndex()==0 and not dialog.previous_btn.isEnabled()
        dialog.accept_btn.click()
        assert dialog.result()==QDialog.DialogCode.Accepted and dialog.selected()[0]==rows[0][0]
    finally:dialog.close();window.close()

@pytest.mark.parametrize("change",["category","prompt","epoch","taxonomy","session","roi"])
@pytest.mark.parametrize("when",["callback","dialog","confirmation"])
def test_stale_video_context_cannot_schedule_draft(monkeypatch,change,when):
    """Deterministic deferred callback/confirmation, without claiming video inference."""
    from desktop import video_preview_ui as ui

    identity=ImageIdentity("frame","a"*64,0,32,24)
    state=SimpleNamespace(category="damage",roi=False)
    canvas=SimpleNamespace(ai_points=[(4.,4.,1)],ai_box=None,ai_corner=None,
                           edit_block_reason="",has_unfinished_geometry=lambda:False)
    messages=[];errors=[];jobs=[];dialogs=[]
    window=SimpleNamespace(asset={"id":"frame","revision":0},_job=None,dirty=False,
        canvas=canvas,category=SimpleNamespace(currentData=lambda:state.category),
        ai_roi=SimpleNamespace(isChecked=lambda:state.roi),
        _ai_timer=SimpleNamespace(stop=lambda:None),_ai_epoch=1,
        taxonomy_descriptor="tax-1",session="session-1",authority=object(),sam=object(),
        studio=SimpleNamespace(segmentation_input=lambda _: (identity,b"")),
        status=SimpleNamespace(setText=messages.append),show_error=errors.append,
        start_job=lambda label,operation,success,**kw:jobs.append((label,operation,success)))
    def mutate():
        if change=="category":state.category="other"
        elif change=="prompt":canvas.ai_points.append((8.,8.,0))
        elif change=="epoch":window._ai_epoch+=1
        elif change=="taxonomy":window.taxonomy_descriptor="tax-2"
        elif change=="session":window.session="session-2"
        else:state.roi=True
    class Dialog:
        def __init__(self,*args):dialogs.append(True)
        def exec(self):
            if when=="dialog":mutate()
            return QDialog.DialogCode.Accepted
        def selected(self):return object(),SimpleNamespace(category="damage")
    def confirm(*args):
        if when=="confirmation":mutate()
        return ui.QMessageBox.StandardButton.Yes
    monkeypatch.setattr(ui,"enabled",lambda:True)
    monkeypatch.setattr(ui,"pack_config",lambda:("pack","params"))
    monkeypatch.setattr(ui.QInputDialog,"getInt",lambda *args:(2,True))
    monkeypatch.setattr(ui,"ReviewDialog",Dialog)
    monkeypatch.setattr(ui.QMessageBox,"question",confirm)
    ui.run(window)
    assert len(jobs)==1 and not errors
    if when=="callback":mutate()
    jobs[0][2]([])
    assert len(jobs)==1 and not errors
    assert bool(dialogs)==(when!="callback")
    assert messages==["Устаревшее Video AI-предложение отброшено"]


def test_current_video_context_schedules_only_confirmed_draft(monkeypatch):
    from desktop import video_preview_ui as ui
    identity=ImageIdentity("frame","a"*64,0,32,24)
    jobs=[];errors=[];messages=[]
    window=SimpleNamespace(asset={"id":"frame","revision":0},_job=None,dirty=False,
        canvas=SimpleNamespace(ai_points=[(4.,4.,1)],ai_box=None,ai_corner=None,
                               edit_block_reason="",has_unfinished_geometry=lambda:False),
        category=SimpleNamespace(currentData=lambda:"damage"),ai_roi=SimpleNamespace(isChecked=lambda:False),
        _ai_timer=SimpleNamespace(stop=lambda:None),_ai_epoch=1,taxonomy_descriptor="tax",
        session="session",authority=object(),sam=object(),
        studio=SimpleNamespace(segmentation_input=lambda _: (identity,b"")),
        status=SimpleNamespace(setText=messages.append),show_error=errors.append,
        start_job=lambda label,operation,success,**kw:jobs.append((label,operation,success,kw)))
    frame=object();proposal=SimpleNamespace(category="damage")
    monkeypatch.setattr(ui,"enabled",lambda:True)
    monkeypatch.setattr(ui,"pack_config",lambda:("pack","params"))
    monkeypatch.setattr(ui.QInputDialog,"getInt",lambda *args:(2,True))
    monkeypatch.setattr(ui,"ReviewDialog",lambda *args:SimpleNamespace(
        exec=lambda:QDialog.DialogCode.Accepted,selected=lambda:(frame,proposal)))
    monkeypatch.setattr(ui.QMessageBox,"question",lambda *args:ui.QMessageBox.StandardButton.Yes)
    ui.run(window)
    assert len(jobs)==1
    jobs[0][2]([])
    assert len(jobs)==2 and jobs[1][0]=="Video AI · DRAFT…" and jobs[1][3]=={"cancellable":False}
    calls=[]
    monkeypatch.setattr(ui,"accept_frame",lambda *args,**kwargs:calls.append((args,kwargs)))
    control=SimpleNamespace(checkpoint=lambda:None,publish=lambda:None)
    jobs[1][1](control)
    assert calls==[((window.studio,window.session,window.authority,frame,proposal),{"confirmed":True})]
    assert not errors and not messages
