"""Real Qt controls and SQLite CV2D authority. No model or LIVE claims."""
import json,time
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication,QMessageBox
from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
from backend.studio.service import Studio
from backend.studio.cv2d_policy_authority import publish
from backend.studio.cv2d_revision_draft import save_task_draft,read_current_task_draft
from backend.studio.training_class_mapping import digest
from desktop.client_shell import ClientWindow,ReviewDialog
from test_universal2d_submission import make

def idle(app,window):
    deadline=time.monotonic()+30
    while time.monotonic()<deadline:
        app.processEvents()
        if window._job is None:return
        time.sleep(.01)
    pytest.fail("Qt job timeout")

def test_cv2d_native_stage_claim_return_resubmit(tmp_path,monkeypatch):
    app=QApplication.instance() or QApplication([])
    warnings=[]
    monkeypatch.setattr(QMessageBox,"warning",lambda *a,**k:warnings.append(str(a[-1])))
    monkeypatch.setattr(QMessageBox,"information",lambda *a,**k:QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(QMessageBox,"question",lambda *a,**k:QMessageBox.StandardButton.Yes)
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,rev,p,admin=make(tmp_path,studio,session,authority)
        publish(authority,admin,p)
        w=ClientWindow(studio,session,authority)
        reviewer=ReviewDialog(authority)
        try:
            w.show();reviewer.show();app.processEvents()
            w.open_page(w.outgoing)
            assert w.outgoing_items.count()==0
            w.outgoing_mode.setCurrentIndex(w.outgoing_mode.findData("CV2D"))
            assert w.outgoing_items.count()==1
            w.outgoing_items.setCurrentRow(0)
            assert w.outgoing_stage.isEnabled() and not w.outgoing_family.isEnabled()
            w.outgoing_stage.click();idle(app,w)
            jobs=w.outbox.jobs();assert len(jobs)==1 and jobs[0]["state"]=="STAGED"
            first=jobs[0]
            w.outbox_items.setCurrentRow(0)
            w.outbox_actions["send_staged"].click();idle(app,w)
            def select(operation):
                reviewer.reload()
                for i in range(reviewer.queue.count()):
                    row=reviewer.queue.item(i).data(Qt.ItemDataRole.UserRole)
                    if row["operationId"]==operation:
                        reviewer.queue.setCurrentRow(i);app.processEvents();return row
                pytest.fail("Receipt missing")
            row=select(first["id"])
            assert row["decision"]=="PENDING_REVIEW" and reviewer.verified_cv2d
            detail=json.loads(reviewer.detail.toPlainText())
            assert detail["trainingEligible"] is False and detail["taskEvidence"]
            assert not any(b.isEnabled() for b in reviewer.buttons)
            reviewer.claim_button.click();assert select(first["id"])["decision"]=="IN_REVIEW"
            reviewer.comment.setText("Recheck leaf classification")
            reviewer.buttons[1].click();assert select(first["id"])["decision"]=="CHANGES_REQUESTED"
            w.open_page(w.history)
            w.history_counters["CHANGES_REQUESTED"].click()
            w.receipt_list.setCurrentRow(0)
            assert w.rework_action.isEnabled()
            w.rework_action.click()
            draft=studio.get_asset(identifier)
            assert draft["revision"]==rev+1 and draft["status"]=="DRAFT"
            with pytest.raises(ValueError,match="EVIDENCE_MISSING"):
                read_current_task_draft(studio,session,authority,identifier,draft["revision"])
            w.open_page(w.outgoing);w.outgoing_items.setCurrentRow(0)
            assert not w.outgoing_stage.isEnabled()
            claims=[(p,digest(p),{"classStates":{"001001000":"POSITIVE"},"domainComplete":True})]
            saved=save_task_draft(studio,session,authority,identifier,draft["revision"],claims)
            w.refresh_outgoing();w.outgoing_items.setCurrentRow(0);w.outgoing_stage.click();idle(app,w)
            second=next(j for j in w.outbox.jobs() if j["id"]!=first["id"])
            for i in range(w.outbox_items.count()):
                if w.outbox_items.item(i).data(Qt.ItemDataRole.UserRole)==second["id"]:w.outbox_items.setCurrentRow(i);break
            w.outbox_actions["send_staged"].click();idle(app,w)
            assert select(second["id"])["decision"]=="PENDING_REVIEW"
            reviewer.claim_button.click();select(second["id"])
            reviewer.buttons[0].click();assert select(second["id"])["decision"]=="APPROVED"
            assert studio.get_asset(identifier)["status"]=="DRAFT"
            assert not warnings,warnings
        finally:reviewer.close();w.close()
