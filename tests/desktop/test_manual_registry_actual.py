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


def test_manual_reconciliation_never_resends(tmp_path):
    from backend.studio.db import transaction
    authority=MockCatalog(tmp_path);session=MockSession("annotator-a","plants")
    with Studio(workspace_for(tmp_path,session)) as studio:
        asset,_,_=prepare(studio,authority,session)
        outbox=MockOutbox(studio,session,authority)
        MockReview(authority)
        job=outbox.stage(asset["id"],asset["revision"])
        with pytest.raises(ValueError):
            outbox.reconcile_receipt(job["id"])
        def lost():raise RuntimeError("lost response")
        with pytest.raises(RuntimeError,match="lost response"):
            outbox.send(job["id"],after_authority_commit=lost)
        assert outbox.jobs()[0]["state"]=="COMMIT_UNKNOWN"
        receipt=outbox.reconcile_receipt(job["id"])
        assert outbox.jobs()[0]["state"]=="ACCEPTED"
        assert outbox.reconcile_receipt(job["id"])==receipt
        with transaction(authority.db) as db:
            assert db.execute("SELECT count(*) FROM semantic_mock_receipts").fetchone()[0]==1

def test_remote_only_work_lookup_is_scoped(tmp_path):
    import json
    from backend.studio.db import transaction
    authority=MockCatalog(tmp_path);session=MockSession("annotator-a","plants")
    with Studio(workspace_for(tmp_path,session)) as studio:
        outbox=MockOutbox(studio,session,authority)
        MockReview(authority)
        receipt=dict(receiptId="receipt",operationId="op",mode="MOCK",status="MOCK_ACCEPTED",
                     projectId="plants",userId="annotator-a",assetId="remote-only",revision=7,
                     manifestDigest="m",archiveSha256="a",createdAt="2026-12-15T09:00:00Z")
        with transaction(authority.db,write=True) as db:
            db.execute("INSERT INTO semantic_mock_receipts VALUES (?,?,?,?,?,?,?)",
                       ("plants","annotator-a","op","m","a",b"fixture",json.dumps(receipt)))
        key=work_id(session,"remote-only")
        result=outbox.work_status(key)
        assert result["localStatus"]=="NO_LOCAL_COPY" and result["revision"]==7
        assert result["submissions"][0]["authority"]["reviewStatus"]=="PENDING_REVIEW"
    other=MockSession("annotator-b","plants")
    with Studio(workspace_for(tmp_path,other)) as studio:
        with pytest.raises(ValueError,match="Unknown work"):
            MockOutbox(studio,other,authority).work_status(key)
