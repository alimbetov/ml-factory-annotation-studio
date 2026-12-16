"""Actual Qt offscreen subprocess preview, reject, accept, COCO on public photo."""
import argparse
import json
import os
import time
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from desktop.app import StudioWindow
from backend.studio.service import Studio
from backend.studio.model_manager import install_weights
from scripts.qualify_sam_cpu import raster,archive_check

def main():
    p=argparse.ArgumentParser()
    p.add_argument("engine",choices=["grabcut","mobilesam","efficientsam-fp32","efficientsam-int8"])
    p.add_argument("dataset",type=Path);p.add_argument("weights",type=Path);p.add_argument("output",type=Path)
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False)
    os.environ["MLF_MODELS"]=str(a.weights)
    if a.engine == "efficientsam-int8":
        os.environ["MLF_EFFICIENTSAM_INT8_REFERENCE"]="1"
    if a.engine == "mobilesam":
        os.environ["MLF_MOBILESAM_REFERENCE"]="1"
    if a.engine!="grabcut":install_weights(a.engine,a.weights)
    app=QApplication.instance() or QApplication([])
    window=StudioWindow(Studio(a.output/"workspace"));window.show();app.processEvents()
    errors=[];window.show_error=lambda exc:errors.append(str(exc));window.canvas.editFailed=window.show_error
    report={"engine":a.engine,"qt_platform":app.platformName(),"status":"FAIL"}
    def click(tool,x,y):
        window.tool.setCurrentIndex(window.tool.findData(tool));app.processEvents()
        QTest.mouseClick(window.canvas,Qt.MouseButton.LeftButton,pos=window.canvas.map_point((x,y)).toPoint())
        assert not errors,errors
    def run(*,smart=False):
        assert window.ai_run.isEnabled()
        if smart:
            assert window._ai_timer.isActive(),"Smart Click did not schedule prediction"
        else:
            window.ai_run.click()
        deadline=time.monotonic()+400
        while (window._job or window._ai_timer.isActive()) and time.monotonic()<deadline:QTest.qWait(25)
        assert window._job is None and not window._ai_timer.isActive() and not errors,errors
        assert window.ai_proposal is not None and not window.canvas.ai_preview.isNull()
    try:
        asset=window.studio.import_file(a.dataset/"images"/"coffee.png")
        window.load_asset(asset["id"]);app.processEvents()
        index=window.ai_model.findData(a.engine)
        assert index >= 0, f"Engine {a.engine} unavailable in explicit reference profile"
        window.ai_model.setCurrentIndex(index)
        assert window.ai_model.currentData() == a.engine
        i,_=window.studio.segmentation_input(asset["id"])
        click("AI_BOX",.20*i.width,.10*i.height);click("AI_BOX",.75*i.width,.75*i.height)
        run();window.ai_reject.click()
        assert window.asset["revision"]==0 and window.ai_proposal is None
        window.ai_smart_click.setChecked(True)
        click("AI_BOX",.20*i.width,.10*i.height)
        assert not window._ai_timer.isActive() and window._job is None
        click("AI_BOX",.75*i.width,.75*i.height)
        run(smart=True)
        assert window.asset["revision"]==0
        report["smart_click_box"]="PASS"
        window.ai_accept.click()
        assert not errors and window.asset["revision"]==1 and window.asset["status"]=="DRAFT"
        window.approve_btn.click()
        assert window.asset["status"]=="APPROVED"
        archive_check(window.studio,{i.asset_id:raster(window.asset["objects"][0],i)})
        report["status"]="PASS"
    finally:
        if window._job:
            window.cancel_job()
            deadline=time.monotonic()+15
            while window._job and time.monotonic()<deadline:QTest.qWait(25)
        if not window._job:window.close()
        (a.output/"report.json").write_text(json.dumps(report,indent=2)+"\n")
        print(report,flush=True)
if __name__=="__main__":main()
