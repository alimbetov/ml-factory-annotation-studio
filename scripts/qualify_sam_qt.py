"""Actual offscreen Qt mouse/prompt/subprocess E2E on 10 public prepared images."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import time
from pathlib import Path
import numpy as np
from pycocotools import mask as cm
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from backend.studio.service import Studio
from backend.studio.preparation import Recipe,render
from backend.studio.geometry import coco_stats
from backend.studio.sam_cpu import MODELS
from desktop.app import StudioWindow
from scripts.qualify_sam_cpu import archive_check

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("model",choices=MODELS)
    parser.add_argument("dataset",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    app=QApplication.instance() or QApplication([])
    window=StudioWindow(Studio(args.output/"workspace"))
    window.show()
    app.processEvents()
    errors=[]
    window.show_error=lambda exc:errors.append(str(exc))
    window.canvas.editFailed=window.show_error
    report={"model":args.model,"qt_platform":app.platformName(),"status":"FAILED","cases":[]}
    expected={}
    def wait_job():
        deadline=time.monotonic()+400
        while (window._ai_timer.isActive() or window._job is not None) and time.monotonic()<deadline:
            QTest.qWait(25)
        assert window._job is None and not window._ai_timer.isActive(),"Qt worker timeout"
        assert not errors,errors
    def click(tool,xy):
        window.tool.setCurrentIndex(window.tool.findData(tool))
        app.processEvents()
        QTest.mouseClick(window.canvas,Qt.MouseButton.LeftButton,
                         pos=window.canvas.map_point(xy).toPoint())
        assert not errors,errors
    try:
        window.ai_model.setCurrentIndex(window.ai_model.findData(args.model))
        manifest=json.loads((args.dataset/"manifest.json").read_text())
        for rec in manifest["images"]:
            case={"id":rec["id"],"status":"FAILED"}
            report["cases"].append(case)
            path=args.dataset/"images"/rec["file"]
            assert hashlib.sha256(path.read_bytes()).hexdigest()==rec["sha256"]
            asset=window.studio.import_file(path)
            identity,raw=window.studio.segmentation_input(asset["id"])
            recipe=Recipe(crop=(1,1,identity.width-2,identity.height-2),
                          contrast=1.05,output=(512,512),fit="CONTAIN")
            preview,size,meta=render(raw,recipe)
            child=window.studio.prepare_image(asset["id"],0,recipe,preview_sha=meta["outputSha256"])
            assert window.studio.get_image(child["id"])==preview
            window.load_asset(child["id"])
            app.processEvents()
            w,h=size
            pos=(rec["positive_points_normalized"] or [[.5,.5]])[0]
            window.ai_smart_click.setChecked(False)
            click("AI_POS",(pos[0]*(w-1),pos[1]*(h-1)))
            window.ai_run.click()
            wait_job()
            assert window.ai_proposal is not None and not window.canvas.ai_preview.isNull()
            assert window.studio.get_asset(child["id"])["revision"]==0
            # Candidate prompts are exploratory, not independently authored ground truth.
            neg=(rec["negative_points_normalized"] or [[.05,.05]])[0]
            previous=window.ai_proposal.proposal_id
            window.ai_smart_click.setChecked(True)
            click("AI_NEG",(neg[0]*(w-1),neg[1]*(h-1)))
            assert window._ai_timer.isActive(),"Smart Click did not schedule refinement"
            wait_job()
            assert window.ai_proposal is not None and window.ai_proposal.proposal_id!=previous
            assert window.asset["revision"]==0
            case["smart_click_refinement"]="PASS"
            window.ai_accept.click()
            assert not errors,errors
            assert window.asset["revision"]==1 and window.asset["status"]=="DRAFT"
            assert not window.canvas.ai_points and window.ai_proposal is None
            # Exercise separate box proposal and reject; cannot change stored revision.
            click("AI_BOX",(.1*w,.1*h))
            assert not window._ai_timer.isActive() and window._job is None
            click("AI_BOX",(.9*w,.9*h))
            assert window._ai_timer.isActive(),"Smart Click did not schedule box"
            wait_job()
            assert window.ai_proposal is not None
            case["smart_click_box"]="PASS"
            window.ai_smart_click.setChecked(False)
            window.ai_reject.click()
            assert window.asset["revision"]==1 and window.ai_proposal is None
            obj=window.asset["objects"][0]
            mask=cm.decode(coco_stats(obj,w,h)["rle"])
            # Actual mouse brush click; choose a pixel away from the image edge.
            interior=np.argwhere(mask[2:-2,2:-2]==0)
            window.brush_size.setValue(1)
            if len(interior):
                y,x=interior[len(interior)//2]+2
                click("BRUSH",(float(x)+.5,float(y)+.5))
            else:
                click("ERASER",(w/2,h/2))
            assert window.dirty and not errors,errors
            window.save_btn.click()
            assert window.asset["revision"]==2 and not window.dirty
            window.approve_btn.click()
            assert window.asset["status"]=="APPROVED"
            expected[child["id"]]=cm.decode(coco_stats(window.asset["objects"][0],w,h)["rle"])
            archive_check(window.studio,expected)
            case.update(status="PASS",prepared_size=list(size),revision=window.asset["revision"],
                        scope="OFFSCREEN_QT_ACTUAL_SUBPROCESS")
            print(rec["id"],"QT PASS",flush=True)
        assert len(report["cases"])==10
        report["status"]="PASS"
    except Exception as exc:
        report["error"]=str(exc)
        raise
    finally:
        if window._job:
            window.cancel_job()
            deadline=time.monotonic()+15
            while window._job and time.monotonic()<deadline: QTest.qWait(25)
        if not window._job:
            window.dirty=False;window.canvas.cancel_pending();window.close()
        (args.output/"report.json").write_text(json.dumps(report,indent=2)+"\n")

if __name__=="__main__":
    main()
