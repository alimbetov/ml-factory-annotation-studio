"""Actual CPU/Qt user workflow, 15 explicit controls per engine.
Uses independently downloaded public smoke photos, NOT reference accuracy.
No monkeypatch of inference, no changes to product modules.
"""
from __future__ import annotations

import argparse
import copy
import faulthandler
import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPointF, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from backend.studio.db import transaction
from backend.studio.segmentation_registry import ENGINES, verify_weights
from backend.studio.service import Studio
from desktop.app import StudioWindow
from scripts.qualify_sam_cpu import archive_check, raster


MODELS=("tiny","small","efficientsam-fp32","efficientsam-int8",
        "sam21-tiny-onnx-fp32","sam21-small-onnx-fp32")


def require(condition,message):
    if not condition:
        raise AssertionError(message)


def main():
    faulthandler.enable(all_threads=True)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model",choices=MODELS)
    parser.add_argument("dataset",type=Path)
    parser.add_argument("weights",type=Path)
    parser.add_argument("output",type=Path)
    a=parser.parse_args()
    a.output=a.output.resolve()
    a.output.mkdir(parents=True,exist_ok=False)
    os.environ["MLF_MODELS"]=str(a.weights.resolve())
    if a.model == "efficientsam-int8":
        os.environ["MLF_EFFICIENTSAM_INT8_REFERENCE"]="1"
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat,QSettings.Scope.UserScope,str(a.output/"settings"))
    app=QApplication.instance() or QApplication([])
    spec=ENGINES["sam21-"+a.model if a.model in ("tiny","small") else a.model]
    workspace=a.output/"workspace"
    report={"scope":"ACTUAL_CPU_QT_LEGACY_EDITOR_NOT_PHYSICAL_UAT_OR_ACCURACY",
            "sha":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "model":a.model,"checkpointSha256":spec.weight_sha256,
            "qtPlatform":app.platformName(),"status":"FAIL","controls":{}}
    errors=[]
    window=None

    def mark(n,**data):
        report["controls"][f"AI-E2E-{n:02}"]={"status":"PASS",**data}
        print(f"AI-E2E-{n:02} PASS",flush=True)

    def open_window():
        w=StudioWindow(Studio(workspace))
        w.show_error=lambda exc:errors.append(str(exc))
        w.canvas.editFailed=w.show_error
        w.resize(1920,1080)
        w.show()
        w.activateWindow()
        app.processEvents()
        return w

    def wait(predicate,seconds=400,*,allow_errors=False):
        deadline=time.monotonic()+seconds
        while not predicate() and time.monotonic()<deadline:
            QTest.qWait(20)
        require(predicate(),"Timed out waiting for Qt/worker")
        if not allow_errors: require(not errors,str(errors))

    def idle(*,allow_errors=False):
        wait(lambda:window._job is None and not window._ai_timer.isActive(),allow_errors=allow_errors)

    def click(tool,x,y):
        window.select_tool(tool)
        app.processEvents()
        pos=window.canvas.map_point((x,y)).toPoint()
        require(window.canvas.rect().contains(pos),"Prompt outside viewport")
        QTest.mouseClick(window.canvas,Qt.MouseButton.LeftButton,pos=pos)
        require(not errors,str(errors))

    def import_photo(name):
        rec=next(r for r in records if r["file"]==name)
        path=a.dataset/"images"/name
        raw=path.read_bytes()
        require(hashlib.sha256(raw).hexdigest()==rec["sha256"],"Source fixture checksum")
        window.import_path(path)
        idle()
        identifier=window.asset["id"]
        with transaction(window.studio.db_path) as db:
            stored=db.execute("SELECT source_blob,source_sha FROM assets WHERE id=?",(identifier,)).fetchone()
            require(stored["source_blob"]==raw and stored["source_sha"]==rec["sha256"],"Original bytes lost")
        return identifier

    def switch(identifier):
        rows=[i for i in range(window.asset_list.count()) if window.asset_list.item(i).data(Qt.ItemDataRole.UserRole)==identifier]
        require(len(rows)==1,"Missing asset row")
        window.asset_list.setCurrentRow(rows[0])
        app.processEvents()
        require(window.asset["id"]==identifier,"Asset navigation failed")

    try:
        records=json.loads((a.dataset/"manifest.json").read_text(encoding="utf-8"))["images"]
        window=open_window()
        identifier=import_photo("coffee.png")
        identity,_=window.studio.segmentation_input(identifier)
        w,h=identity.width,identity.height
        require(window.asset["revision"]==0,"Unexpected initial revision")
        mark(1,source="coffee.png",asset=identifier)
        window.ai_model.setCurrentIndex(window.ai_model.findData(a.model))
        verify_weights(spec,window.ai_checkpoint(a.model))
        mark(2,checkpointSha256=spec.weight_sha256)
        window.ai_smart_click.setChecked(True)
        start=time.perf_counter()
        click("AI_POS",.48*w,.29*h)
        require(window._ai_timer.isActive(),"Smart Click not scheduled")
        idle()
        first=window.ai_proposal
        require(first is not None and not window.canvas.ai_preview.isNull(),"Missing proposal")
        require(window.asset["revision"]==0 and first.image==identity,"Preview committed or wrong image")
        mark(3,elapsedMs=(time.perf_counter()-start)*1000,proposalId=first.proposal_id)
        start=time.perf_counter()
        click("AI_NEG",.85*w,.85*h)
        require(window._ai_timer.isActive(),"Refinement not scheduled")
        idle(allow_errors=True)
        require(window.asset["revision"]==0 and len(window.canvas.ai_points)==2 and window.canvas.ai_points[-1][2]==0,"Negative point contract")
        if errors:
            # Preserve the original failure. Do not accept stale or nonconforming
            # predictions, and do not count an alternative prompt as a pass.
            require(a.model.startswith("efficientsam-") and errors==["No nonempty candidate consistent with point prompts"],str(errors))
            require(window.ai_proposal is None and window.canvas.ai_preview.isNull() and not window.ai_accept.isEnabled(),"Rejected candidate was exposed for acceptance")
            require(window.studio.get_asset(identifier)["revision"]==0,"Rejected candidate changed stored data")
            report["controls"]["AI-E2E-04"]={"status":"FAIL","reason":errors[0],"safeRejectionVerified":True,"elapsedMs":(time.perf_counter()-start)*1000,
                "originalPoints":[list(p) for p in window.canvas.ai_points]}
            print("AI-E2E-04 FAIL (safe rejection; continue downstream controls)",flush=True)
            errors.clear()
            window.clear_ai()
            # Explicit user retry using the previously qualified box smoke.
            click("AI_BOX",.20*w,.10*h)
            require(not window._ai_timer.isActive(),"Incomplete box scheduled")
            click("AI_BOX",.75*w,.75*h)
            require(window._ai_timer.isActive(),"Recovery box not scheduled")
            idle()
            refined=window.ai_proposal
            require(refined is not None and refined.image==identity,"Recovery box failed")
            report["recovery"]={"status":"PASS","method":"EXPLICIT_BOX_RETRY","proposalId":refined.proposal_id}
        else:
            refined=window.ai_proposal
            require(refined is not None and refined.proposal_id!=first.proposal_id and refined.image==identity,"Refinement identity")
            mark(4,elapsedMs=(time.perf_counter()-start)*1000,changedMask=refined.counts!=first.counts)
        accepted_prompts={"points":[list(p) for p in window.canvas.ai_points],"box":list(window.canvas.ai_box) if window.canvas.ai_box is not None else None}
        accepted_mask=raster(refined.object(),identity)
        window.ai_accept.click()
        require(not errors and window.asset["revision"]==1 and window.asset["status"]=="DRAFT","Accept did not create DRAFT")
        require(window.ai_proposal is None and not window.canvas.ai_points,"Accepted preview remains")
        require(np.array_equal(raster(window.asset["objects"][0],identity),accepted_mask),"Accepted geometry differs")
        mark(5,revision=1)
        original=copy.deepcopy(window.canvas.objects)
        window.object_list.setCurrentRow(0)
        window.brush_size.setValue(6)
        # Choose a pixel that differs from the requested edit, not from a GT mask.
        # Keep the result nonempty (brush if almost empty, eraser only if full).
        points=np.argwhere(accepted_mask[12:-12,12:-12]==0)
        if len(points):
            y,x=points[len(points)//2]+12
            click("BRUSH",float(x)+.5,float(y)+.5)
        else:
            points=np.argwhere(accepted_mask[12:-12,12:-12]!=0)
            require(len(points)>0,"No editable interior")
            y,x=points[len(points)//2]+12
            click("ERASER",float(x)+.5,float(y)+.5)
        edited=copy.deepcopy(window.canvas.objects)
        final_mask=raster(edited[0],identity)
        require(window.dirty and not np.array_equal(final_mask,accepted_mask),"Brush/eraser did not change geometry")
        mark(6,changedPixels=int(np.count_nonzero(final_mask!=accepted_mask)))
        require(window.undo_btn.isEnabled(),"Undo disabled")
        window.undo_btn.click()
        require(window.canvas.objects==original,"Undo mismatch")
        require(window.redo_btn.isEnabled(),"Redo disabled")
        window.redo_btn.click()
        require(window.canvas.objects==edited,"Redo mismatch")
        mark(7)
        window.canvas.zoom=1.5
        window.canvas.pan=QPointF(10,-12)
        window.save_btn.click()
        require(not window.dirty and window.asset["revision"]==2,"Save mismatch")
        require(window.canvas.zoom==1.5 and window.canvas.pan==QPointF(10,-12),"View lost on save")
        mark(8,revision=2)
        # Start a new, unaccepted proposal on another image and switch through the list.
        print("AI-E2E-09: approve",flush=True)
        window.approve_btn.click()
        require(window.asset["status"]=="APPROVED","Local approval missing")
        stable=copy.deepcopy(window.asset)
        print("AI-E2E-09: import second image",flush=True)
        second=import_photo("chelsea.png")
        w2,h2=window.asset["width"],window.asset["height"]
        window.ai_smart_click.setChecked(True)
        print("AI-E2E-09: second image prompt",flush=True)
        click("AI_POS",.48*w2,.50*h2)
        idle()
        print("AI-E2E-09: second image inference completed",flush=True)
        require(window.ai_proposal is not None,"Second image proposal missing")
        print("AI-E2E-09: switch back",flush=True)
        switch(identifier)
        require(window.ai_proposal is None and window.canvas.ai_preview.isNull() and not window.canvas.ai_points,"Stale proposal on different image")
        require(window.asset==stable and window.studio.get_asset(second)["revision"]==0,"Unaccepted proposal was saved")
        mark(9)
        require(window.close(),"Close failed")
        require(window.sam.process is None,"AI process not released on close")
        window.deleteLater()
        app.processEvents()
        window=open_window()
        switch(identifier)
        require(window.asset==stable and np.array_equal(raster(window.asset["objects"][0],identity),final_mask),"Reopen mismatch")
        mark(10,reopenedRevision=window.asset["revision"])
        archive_check(window.studio,{identifier:final_mask})
        mark(11,exportPixelEquality=True)
        evidence=window.studio.ai_provenance(identifier,window.asset["revision"])
        require(len(evidence)==1,"Expected exactly one immutable AI event")
        ev=evidence[0]
        require(ev["proposalId"]==refined.proposal_id and ev["modelFingerprint"]==spec.weight_sha256 and ev["humanAccepted"] is True and ev["acceptedRevision"]==1 and ev["inputRevision"]==0,"AI evidence identity")
        require(ev["presentInRevision"] and not ev["matchesAcceptedObject"] and ev["prompts"]==accepted_prompts,"AI evidence edit/prompt history")
        mark(12,proposalId=ev["proposalId"],acceptedRevision=ev["acceptedRevision"])
        # Cold process: cancel via the actual UI button after worker starts.
        switch(second)
        window.ai_model.setCurrentIndex(window.ai_model.findData(a.model))
        window.ai_smart_click.setChecked(True)
        click("AI_POS",.48*w2,.50*h2)
        wait(lambda:window._job is not None,10)
        require(window.job_cancel.isEnabled(),"Cancel unavailable")
        window.job_cancel.click()
        idle()
        require(window.sam.process is None,"Cancelled worker not released")
        require(window.asset["revision"]==0 and window.ai_proposal is None and window.canvas.ai_preview.isNull(),"Cancelled inference published")
        mark(13,scope="actual worker cancellation; no claim forward pass interrupted")
        # No checkpoint on disk: verify Smart Click refuses, then manual polygon.
        empty=a.output/"empty-models"
        empty.mkdir()
        old=os.environ["MLF_MODELS"]
        os.environ["MLF_MODELS"]=str(empty)
        try:
            window.clear_ai()
            click("AI_POS",.48*w2,.50*h2)
            idle()
            require(window.ai_proposal is None and window.asset["revision"]==0 and "веса" in window.status.text(),"Missing weights were not refused")
            window.clear_ai()
            for x,y in ((.2,.2),(.4,.2),(.4,.4),(.2,.4)):
                click("DRAW",x*w2,y*h2)
            window.finish.click()
            require(window.dirty and window.save_btn.isEnabled(),"Manual fallback unavailable")
            window.save_btn.click()
            require(window.asset["revision"]==1 and not window.dirty,"Manual fallback not saved")
            mark(14,manualRevision=1)
        finally:
            os.environ["MLF_MODELS"]=old
        before=copy.deepcopy(window.asset)
        for theme in (0,1):
            window.theme_choice.setCurrentIndex(theme)
            for focus in (True,False):
                window.focus_btn.setChecked(focus)
                window.show_overlays.setChecked(not focus)
                window.mask_strength.setValue(35 if focus else 100)
                app.processEvents()
                require(window.category.isVisible() and window.ai_model.isVisible() and window.ai_smart_click.isVisible(),"Focus selectors hidden")
        require(window.studio.get_asset(second)==before and window.studio.get_asset(identifier)==stable and not window.dirty,"Display settings changed data")
        mark(15)
        require(len(report["controls"])==15 and not errors,"Incomplete matrix")
        report["status"]="PASS" if all(c["status"]=="PASS" for c in report["controls"].values()) else "FAIL"
        report["passedControls"]=sum(c["status"]=="PASS" for c in report["controls"].values())
        report["failedControls"]=sum(c["status"]=="FAIL" for c in report["controls"].values())
    except Exception as exc:
        report["error"]=str(exc)
        raise
    finally:
        if window is not None:
            if window._job:
                window.cancel_job()
                deadline=time.monotonic()+15
                while window._job and time.monotonic()<deadline: QTest.qWait(25)
            if window._job is None:
                window.dirty=False
                window.canvas.cancel_pending()
                window.close()
        (a.output/"report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
        print(json.dumps(report,ensure_ascii=True),flush=True)
    if report["status"]!="PASS": raise SystemExit(1)


if __name__=="__main__":
    main()
