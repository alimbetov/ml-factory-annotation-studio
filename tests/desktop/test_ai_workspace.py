"""Qt proposal UI contract, explicitly synthetic; actual SAM worker qualification separate."""
from qt_worker_wait import worker_tick
import numpy as np
import pytest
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
            worker_tick(10)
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


def test_ai_failure_manual_fallback_save_reopen(tmp_path,monkeypatch):
    """Injected inference failure, actual Qt manual polygon/save/reload."""
    app=QApplication.instance() or QApplication([])
    workspace=tmp_path/"fallback"
    window=StudioWindow(Studio(workspace))
    window.show()
    errors=[]
    def reject(*args,**kwargs):
        raise ValueError("No nonempty candidate consistent with point prompts")
    monkeypatch.setattr(window.sam,"predict",reject)
    monkeypatch.setattr(window,"show_error",lambda error:errors.append(str(error)))
    try:
        window.tool.setCurrentIndex(window.tool.findData("AI_POS"))
        QTest.mouseClick(window.canvas,Qt.MouseButton.LeftButton,pos=window.canvas.map_point([20,20]).toPoint())
        QTest.mouseClick(window.ai_run,Qt.MouseButton.LeftButton)
        for _ in range(1000):
            if window._job is None: break
            worker_tick(10)
        assert window._job is None and errors
        assert window.ai_proposal is None and not window.ai_accept.isEnabled()
        assert window.studio.get_asset("demo-image")["revision"]==0
        window.clear_ai()
        window.tool.setCurrentIndex(window.tool.findData("DRAW"))
        window.canvas.pending=[[10,10],[50,10],[30,50]]
        window.canvas.finish_polygon()
        assert window.dirty and len(window.canvas.objects)==1
        window.canvas.undo()
        assert not window.canvas.objects
        window.canvas.redo()
        window.save()
        assert window.asset["revision"]==1 and window.asset["status"]=="DRAFT"
        assert window.studio.ai_provenance("demo-image",1)==[]
        window.load_asset("demo-image")
        assert len(window.canvas.objects)==1
    finally:
        if window._job:
            window._job.wait(10000);app.processEvents()
        window.dirty=False;window.close()

@pytest.mark.parametrize("change",["epoch","prompts","category"])
@pytest.mark.parametrize("boundary",["callback","accept"])
def test_stale_image_ai_request_cannot_publish(tmp_path,monkeypatch,change,boundary):
    """Controlled delayed result with actual editor and persisted workspace."""
    app=QApplication.instance() or QApplication([])
    with Studio(tmp_path/"context") as studio:
        window=StudioWindow(studio)
        errors=[];jobs=[]
        monkeypatch.setattr(window,"show_error",lambda e:errors.append(str(e)))
        monkeypatch.setattr(window,"start_job",lambda label,operation,success,**kwargs:jobs.append(success))
        try:
            window.show();app.processEvents()
            window.load_asset("demo-image")
            window.ai_smart_click.setChecked(False)
            window.ai_roi.setChecked(False)
            window.canvas.ai_points=[(20.,20.,1)]
            window.update_state()
            assert window.ai_run.isEnabled()
            window.run_ai()
            assert len(jobs)==1
            identity,_=studio.segmentation_input("demo-image")
            mask=np.zeros((identity.height,identity.width),np.uint8);mask[10:40,10:40]=1
            proposal=Proposal.from_mask(identity,window.category.currentData(),mask,
                                        window.ai_model.currentData(),"TEST_ONLY",.8)
            def mutate():
                # Bypass normal UI signals to exercise the final handler itself.
                if change=="epoch":window._ai_epoch+=1
                elif change=="prompts":window.canvas.ai_points.append((50.,50.,0))
                else:
                    index=next(i for i in range(window.category.count())
                               if window.category.itemData(i) is not None
                               and window.category.itemData(i)!=proposal.category)
                    window.category.blockSignals(True)
                    try:window.category.setCurrentIndex(index)
                    finally:window.category.blockSignals(False)
            if boundary=="callback":
                mutate();jobs[0]((proposal,None))
                assert window.ai_proposal is None
            else:
                jobs[0]((proposal,None));window.update_state()
                assert window.ai_proposal==proposal and window.ai_accept.isEnabled()
                mutate()
            before=studio.get_asset("demo-image")
            window.accept_ai()
            window.update_state()
            assert studio.get_asset("demo-image")==before and before["revision"]==0
            assert not window.ai_accept.isEnabled() and not errors
        finally:
            window.dirty=False;window.close();app.processEvents()
