"""Dedicated two-role smoke: real Qt signals and immutable MOCK Authority archives.

Synthetic known polygon. No live network, model inference or human quality claim.
The annotator workspace is temporarily unavailable during both review sessions.
"""
import json
import io
import zipfile
import os
from pathlib import Path

import pytest
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication,QMessageBox,QPushButton
from backend.studio.db import transaction
from backend.studio.images import digest
from backend.studio.mock_catalog import open_mock_catalog,workspace_for
from backend.studio.mock_intake import MockIntake
from backend.studio.mock_review import MockReview
from backend.studio.preparation import Recipe
from backend.studio.project_taxonomy import TaxonomyAuthority,TaxonomyCache
from backend.studio.review_workflow import work_id
from backend.studio.service import DesktopStudio
from backend.studio.team_lead import TeamLead
from desktop.client_shell import ClientWindow,ReviewDialog
from test_sara_qt_seal import submit
from test_sara_four_origins import mask

def test_two_role_review_smoke(tmp_path,monkeypatch):
    app=QApplication.instance() or QApplication([])
    authority=open_mock_catalog(tmp_path/"authority",{})
    session=authority.session("annotator-a","plants")
    workspace=workspace_for(authority.root,session)
    lead=TeamLead(authority,"reviewer-plants")
    path=tmp_path/"known-lesion.png"
    photo=Image.new("RGB",(64,64),(32,95,170))
    photo.paste((160,50,30),(15,15,23,22));photo.save(path)
    source=lead.register(path)
    lead.change(source.id,1,"READY",session.user_id)
    authority.change_lease(session,source.task_id,0,"claim")
    warnings=[]
    evidence=os.environ.get("MLF_GUI_EVIDENCE")
    actions=[]
    def capture(widget,name):
        if evidence:
            destination=Path(evidence);destination.mkdir(parents=True,exist_ok=True)
            assert widget.grab().save(str(destination/(name+".png")))
    def click_button(button):
        assert button.isVisible() and button.isEnabled(),button.accessibleName() or button.text()
        QTest.mouseClick(button,Qt.MouseButton.LeftButton)
        app.processEvents()
        actions.append(button.accessibleName() or button.text() or button.objectName())
        if evidence:
            destination=Path(evidence);destination.mkdir(parents=True,exist_ok=True)
            (destination/"button-actions.json").write_text(json.dumps(actions,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    def click_named(page,label):
        buttons=[b for b in page.findChildren(QPushButton) if b.text()==label]
        assert len(buttons)==1,label
        click_button(buttons[0])
    # Retain the real package/worker route while sending pointer events to
    # its visible controls instead of invoking clicked signals directly.
    import test_sara_qt_seal
    monkeypatch.setattr(test_sara_qt_seal,"click",click_named)
    def annotate(window,points,name):
        if window.pages.currentWidget() is not window.editor_page:
            if not window.nav_buttons[window.editor_page].isVisible():click_button(window.nav_toggle)
            click_button(window.nav_buttons[window.editor_page])
        window.category.setFocus()
        QTest.keyClick(window.category,Qt.Key.Key_Home)
        for _ in range(window.category.findData("PL-DAMAGE")):
            QTest.keyClick(window.category,Qt.Key.Key_Down)
        assert window.category.currentData()=="PL-DAMAGE"
        click_button(window.tool_buttons["DRAW"])
        for point in points:
            QTest.mouseClick(window.canvas,Qt.MouseButton.LeftButton,pos=window.canvas.map_point(point).toPoint())
        click_button(window.finish)
        assert window.dirty and len(window.canvas.objects)==1
        capture(window,name+"-draft")
        click_button(window.save_btn)
        assert not window.dirty
        if not window.approve_btn.isVisible():click_button(window.inspector_btn)
        click_button(window.approve_btn)
        capture(window,name+"-saved")
    monkeypatch.setattr(QMessageBox,"warning",lambda *a,**k:warnings.append(str(a[-1])))
    monkeypatch.setattr(QMessageBox,"information",lambda *a,**k:QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(QMessageBox,"question",lambda *a,**k:QMessageBox.StandardButton.Yes)
    def review_received(job,receipt,preview,decision,comment):
        # No access to the sender's workspace; use fresh authority and real Reviewer.
        hidden=workspace.with_name(workspace.name+"-offline")
        workspace.rename(hidden)
        reviewer=None
        try:
            remote=open_mock_catalog(authority.root,{})
            reviewer=ReviewDialog(remote)
            reviewer.show();app.processEvents()
            reviewer.identity.setCurrentText("reviewer-industrial")
            assert not warnings
            assert reviewer.queue.count()==0
            assert reviewer.verified is None and not reviewer.detail.toPlainText()
            assert not any(b.isEnabled() for b in (*reviewer.buttons,reviewer.claim_button))
            assert reviewer.review_category_title.text()=="—"
            assert reviewer.review_category_code.text()=="—"
            reviewer.identity.setCurrentText("reviewer-plants")
            def select():
                for i in range(reviewer.queue.count()):
                    item=reviewer.queue.item(i)
                    row=item.data(Qt.ItemDataRole.UserRole)
                    if row["operationId"]==job["id"]:
                        reviewer.queue.setCurrentRow(i)
                        app.processEvents()
                        return row
                pytest.fail("Accepted package missing from reviewer queue")
            row=select()
            assert row["decision"]=="PENDING_REVIEW"
            assert reviewer.verified==("reviewer-plants",session.user_id,job["id"],receipt["receiptId"])
            assert reviewer.image.image==QImage.fromData(preview["image"],"PNG")
            assert reviewer.review_objects.count()==1
            assert "002002000 · Повреждение" in reviewer.review_objects.item(0).text()
            assert reviewer.review_category_code.text()=="002002000"
            assert reviewer.review_category_title.text()=="Повреждение"
            assert reviewer.review_category_title.isVisible()
            assert reviewer.review_category_code.isVisible()
            reviewer.review_objects.setCurrentRow(-1)
            assert reviewer.review_category_title.text()=="—"
            assert reviewer.review_category_code.text()=="—"
            reviewer.review_objects.setCurrentRow(0)
            assert reviewer.review_category_title.text()=="Повреждение"
            assert len(reviewer.image.objects)==1 and reviewer.image.objects[0]["id"]==object_id
            assert not reviewer.image.mask_preview.isNull()
            displayed=json.loads(reviewer.detail.toPlainText())
            assert displayed["annotation"]==preview["documents"]["annotation.json"]
            assert displayed["metadata"]==preview["documents"]["metadata.json"]
            assert displayed["receipt"]==receipt
            capture(reviewer,decision.lower()+"-received")
            click_button(reviewer.claim_button)
            assert select()["decision"]=="IN_REVIEW"
            reviewer.comment.setText(comment)
            button=reviewer.buttons[0 if decision=="APPROVED" else 1]
            assert button.isEnabled();click_button(button)
            final=select()
            assert final["decision"]==decision and final["comment"]==comment
            assert not any(b.isEnabled() for b in reviewer.buttons)
            capture(reviewer,decision.lower()+"-decision")
            actual,raw=MockReview(remote).preview("reviewer-plants",session.user_id,job["id"])
            assert actual==receipt and digest(raw)==receipt["archiveSha256"]
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                assert z.read("images/canonical.png")==preview["image"]
                assert json.loads(z.read("instances.coco.json"))==preview["documents"]["instances.coco.json"]
            assert not warnings,warnings
            return raw
        finally:
            if reviewer is not None:reviewer.close()
            hidden.rename(workspace)
    def close(window):
        if window._job is not None:
            window._job.wait();app.processEvents()
        window.dirty=False;window.close()
    with DesktopStudio(workspace) as studio:
        root=MockIntake(studio,session,authority).receive(source)[0]
        descriptor,raw=TaxonomyAuthority(authority).current(session)
        cache=TaxonomyCache(studio,session,authority);cache.store(descriptor,raw)
        studio.bind_project_taxonomy(cache,descriptor,root["id"],["PL-LEAF"])
        base=studio.prepare_image(root["id"],0,Recipe(crop=(8,8,48,32)))
        studio.set_material_categories(cache,base["id"],0,["PL-LEAF"])
        # Deliberately excessive polygon around the known synthetic lesion.
        key=work_id(session,base["id"])
        window=ClientWindow(studio,session,authority)
        try:
            window.show();window.activateWindow();app.processEvents()
            window.load_asset(base["id"])
            annotate(window,[[5,5],[17,5],[17,14],[5,14]],"initial")
            base=studio.get_asset(base["id"])
            # Object identity is generated by the actual drawing route.
            object_id=base["objects"][0]["id"]
            job,receipt,preview=submit(app,window,base["id"],warnings)
            with pytest.raises(ValueError,match="PENDING_REVIEW"):
                studio.inspect_rotation_profile(base["id"],base["revision"],"CUSTOM",step=180)
        finally:close(window)
    old_raw=review_received(job,receipt,preview,"CHANGES_REQUESTED","Correct lesion boundary")
    with DesktopStudio(workspace) as studio:
        window=ClientWindow(studio,session,authority)
        try:
            with pytest.raises(ValueError,match="CHANGES_REQUESTED"):
                studio.inspect_rotation_profile(base["id"],base["revision"],"CUSTOM",step=180)
            window.show();app.processEvents();window.open_page(window.history)
            window.history_refresh.click()
            assert window.history_rows[0]["review"]=="CHANGES_REQUESTED"
            window.receipt_list.setCurrentRow(0)
            assert "Correct lesion boundary" in window.history_detail.toPlainText()
            assert window.rework_action.isEnabled()
            click_button(window.rework_action)
            assert window.asset["id"]==base["id"] and window.asset["status"]=="DRAFT"
            # Redraw a tighter rectangle through the native pointer route.
            assert window.pages.currentWidget() is window.editor_page
            # Delete through the existing guarded object action, then redraw.
            if not window.remove_btn.isVisible():click_button(window.inspector_btn)
            point=window.object_list.visualItemRect(window.object_list.item(0)).center()
            QTest.mouseClick(window.object_list.viewport(),Qt.MouseButton.LeftButton,pos=point)
            click_button(window.remove_btn)
            annotate(window,[[7,7],[15,7],[15,14],[7,14]],"rework")
            updated=studio.get_asset(base["id"])
            object_id=updated["objects"][0]["id"]
            assert updated["revision"]>base["revision"] and work_id(session,updated["id"])==key
            window.load_asset(updated["id"])
            next_job,next_receipt,next_preview=submit(app,window,updated["id"],warnings)
            assert next_job["id"]!=job["id"] and next_receipt["receiptId"]!=receipt["receiptId"]
            assert mask(next_preview).sum()<mask(preview).sum()
            with pytest.raises(ValueError,match="PENDING_REVIEW"):
                studio.inspect_rotation_profile(updated["id"],updated["revision"],"CUSTOM",step=180)
        finally:close(window)
    review_received(next_job,next_receipt,next_preview,"APPROVED","")
    with DesktopStudio(workspace) as studio:
        window=ClientWindow(studio,session,authority)
        try:
            window.show();app.processEvents();window.open_page(window.history)
            window.history_refresh.click()
            assert {r["review"] for r in window.history_rows}=={"SUPERSEDED","APPROVED"}
            window.history_counters["APPROVED"].click()
            assert window.receipt_list.count()==1
            window.receipt_list.setCurrentRow(0)
            assert window.history_open_approved.isEnabled()
            window.history_open_approved.click()
            assert window.asset["id"]==updated["id"] and window.asset["revision"]==updated["revision"]
            plan=studio.inspect_rotation_profile(updated["id"],updated["revision"],"CUSTOM",step=180)
            assert plan["report"]["admitted"]==1
            from backend.studio.review_workflow import local_base_evidence, require_approved
            with transaction(studio.db_path) as local:
                evidence=local_base_evidence(local,updated["id"],updated["revision"])
            with transaction(authority.db) as remote:
                assert require_approved(remote,session,evidence)["receiptId"]==next_receipt["receiptId"]
                with pytest.raises(ValueError,match="RECEIPT_MISMATCH"):
                    require_approved(remote,session,dict(evidence,baseArchiveSha256="0"*64))
                with pytest.raises(ValueError,match="RECEIPT_MISMATCH"):
                    require_approved(remote,session,dict(evidence,baseRevision=base["revision"]))
            assert window.outbox.work_status(key)["submissions"][-1]["authority"]["reviewStatus"]=="APPROVED"
            assert not warnings,warnings
        finally:close(window)
    with transaction(authority.db) as db:
        rows=db.execute("SELECT operation_id,archive FROM semantic_mock_receipts").fetchall()
        assert len(rows)==2
        assert next(r["archive"] for r in rows if r["operation_id"]==job["id"])==old_raw
        assert db.execute("SELECT count(*) FROM semantic_review_decisions").fetchone()[0]==2
