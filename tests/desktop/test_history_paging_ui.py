"""Actual Qt pagination controls over a bounded mock status snapshot."""
from PySide6.QtWidgets import QApplication
from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
from backend.studio.service import Studio
from desktop.client_shell import ClientWindow

def test_history_page_filter_refresh_and_failure(tmp_path,monkeypatch):
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path);session=MockSession("annotator-a","plants")
    with Studio(workspace_for(tmp_path,session)) as studio:
        w=ClientWindow(studio,session,authority)
        try:
            rows=[dict(key=str(i),name=f"file-{i:03}",date="2026-12-15T09:00:00Z",revision=2,
                review="CHANGES_REQUESTED" if i%2 else "APPROVED",local="ACCEPTED",
                text=f"file-{i:03}",detail=f"Work ID: work-{i:03}",search=f"work-{i:03}",
                rework=str(i) if i%2 else None) for i in range(53)]
            monkeypatch.setattr(w,"_history_items",lambda:rows)
            w.refresh_receipts()
            assert w.receipt_list.count()==20 and w.history_next.isEnabled() and not w.history_prev.isEnabled()
            w.history_next.click()
            assert w.history_page_number==2 and w.history_prev.isEnabled()
            w.history_review_filter.setCurrentIndex(w.history_review_filter.findData("CHANGES_REQUESTED"))
            assert w.history_page_number==1 and w.receipt_list.count()==20
            w.receipt_list.setCurrentRow(0)
            assert w.rework_action.isEnabled()
            w.work_search.setText("work-051")
            assert w.receipt_list.count()==1 and not w.rework_action.isEnabled()
            w.receipt_list.setCurrentRow(0)
            assert w.rework_action.isEnabled()
            rows[51].update(review="APPROVED",rework=None)
            w.refresh_receipts()
            assert w.receipt_list.count()==0 and not w.rework_action.isEnabled()
            w.work_search.clear()
            w.history_review_filter.setCurrentIndex(0)
            w.history_page_size.setCurrentIndex(w.history_page_size.findData(50))
            assert w.receipt_list.count()==50
            def unavailable():raise OSError("private")
            monkeypatch.setattr(w,"_history_items",unavailable)
            w.refresh_receipts()
            assert not w.history_fresh and not w.history_next.isEnabled() and not w.history_prev.isEnabled()
            assert not w.rework_action.isEnabled() and w.receipt_list.count()==0
        finally:w.close()
