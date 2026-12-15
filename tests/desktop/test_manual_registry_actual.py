"""Real SQLite authority transitions, native registry and immutable receipts."""
import pytest
from PySide6.QtWidgets import QApplication
from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
from backend.studio.service import Studio
from backend.studio.mock_review import MockReview
from backend.studio.mock_outbox import MockOutbox
from backend.studio.review_workflow import work_id
from desktop.client_shell import ClientWindow
from desktop.workspace_history import mock_history
from test_mock_outbox import prepare

def test_actual_manual_registry_claim_return_and_resend(tmp_path):
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(tmp_path,session)) as studio:
        asset,_,_=prepare(studio,authority,session)
        outbox=MockOutbox(studio,session,authority)
        reviewer=MockReview(authority)
        job=outbox.stage(asset["id"],asset["revision"])
        key=work_id(session,asset["id"])
        w=ClientWindow(studio,session,authority)
        try:
            w.refresh_receipts()
            assert w.history_rows[0]["review"]=="NOT_SUBMITTED"
            assert w.history_rows[0]["local"]=="STAGED"
            assert "1" in w.history_counters["NOT_SUBMITTED"].text()
            assert mock_history(authority,session)==()
            receipt=outbox.send(job["id"])
            w.history_refresh.click()
            assert w.history_rows[0]["review"]=="PENDING_REVIEW"
            reviewer.claim("reviewer-plants",session.user_id,job["id"],receipt["receiptId"])
            assert reviewer.claim("reviewer-plants",session.user_id,job["id"],receipt["receiptId"])["reviewer"]=="reviewer-plants"
            with pytest.raises(ValueError):
                reviewer.claim("reviewer-industrial",session.user_id,job["id"],receipt["receiptId"])
            w.history_refresh.click()
            assert w.history_rows[0]["review"]=="IN_REVIEW"
            assert outbox.work_status(key)["submissions"][0]["authority"]["reviewStatus"]=="IN_REVIEW"
            reviewer.decide("reviewer-plants",session.user_id,job["id"],receipt["receiptId"],"CHANGES_REQUESTED","Correct border")
            w.history_refresh.click()
            w.history_counters["CHANGES_REQUESTED"].click()
            assert w.receipt_list.count()==1
            w.receipt_list.setCurrentRow(0)
            assert w.rework_action.isEnabled() and "Correct border" in w.history_detail.toPlainText()
            draft=reviewer.rework(studio,session,job["id"])
            updated=studio.approve_mock(asset["id"],draft["revision"])
            next_job=outbox.stage(updated["id"],updated["revision"])
            next_receipt=outbox.send(next_job["id"])
            assert work_id(session,updated["id"])==key
            reviewer.decide("reviewer-plants",session.user_id,next_job["id"],next_receipt["receiptId"],"APPROVED","")
            w.history_refresh.click()
            assert w.receipt_list.count()==0 and not w.rework_action.isEnabled()
            w.history_reset.click()
            assert {r["review"] for r in w.history_rows}=={"SUPERSEDED","APPROVED"}
            assert len(mock_history(authority,session))==2
            assert mock_history(authority,MockSession("annotator-b","plants"))==()
            assert mock_history(authority,MockSession("annotator-a","industrial"))==()
        finally:w.close()
