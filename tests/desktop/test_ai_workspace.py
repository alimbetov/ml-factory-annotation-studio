"""Qt proposal UI contract, explicitly synthetic; actual SAM worker qualification separate."""
import numpy as np
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt
from backend.studio.service import Studio
from backend.studio.segmentation import Proposal
from desktop.app import StudioWindow

def test_ai_ui_accept_and_reset(tmp_path,monkeypatch):
    app=QApplication.instance() or QApplication([])
    window=StudioWindow(Studio(tmp_path/"work"))
    window.show()
    def predict(model,checkpoint,identity,png,category,prompts,refine,control):
        assert prompts.points and model=="tiny"
        mask=np.zeros((identity.height,identity.width),dtype=np.uint8)
        mask[10:40,10:40]=1
        return Proposal.from_mask(identity,category,mask,model,"TEST_ONLY",.8)
    monkeypatch.setattr(window.sam,"predict",predict)
    try:
        window.tool.setCurrentIndex(window.tool.findData("AI_POS"))
        QTest.mouseClick(window.canvas,Qt.MouseButton.LeftButton,pos=window.canvas.map_point([20,20]).toPoint())
        assert window.canvas.ai_points
        QTest.mouseClick(window.ai_run,Qt.MouseButton.LeftButton)
        for _ in range(1000):
            if window._job is None: break
            QTest.qWait(10)
        assert window._job is None
        assert window.ai_proposal is not None and not window.canvas.ai_preview.isNull()
        assert window.studio.get_asset("demo-image")["revision"]==0
        QTest.mouseClick(window.ai_accept,Qt.MouseButton.LeftButton)
        assert window.asset["status"]=="DRAFT" and window.asset["revision"]==1
        assert window.asset["objects"][0]["geometryType"]=="MASK"
        evidence=window.studio.ai_provenance("demo-image",1)[0]
        assert evidence["engine"]=="tiny" and evidence["prompts"]["points"][0][2]==1
        assert evidence["matchesAcceptedObject"]
        assert window.ai_proposal is None and not window.canvas.ai_points
    finally:
        if window._job:
            window._job.wait(10000);app.processEvents()
        window.dirty=False;window.close()
