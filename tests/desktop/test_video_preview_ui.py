import hashlib,io
from types import SimpleNamespace
import numpy as np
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
