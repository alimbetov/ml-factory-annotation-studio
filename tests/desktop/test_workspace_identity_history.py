import json
import pytest
from PySide6.QtWidgets import QApplication,QMessageBox
from backend.studio.service import Studio
from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
from backend.studio.db import transaction
from desktop.client_shell import ClientWindow
from desktop.workspace_history import account,LiveHistoryRepository,compare_receipt,mock_history
from test_exchange_download import API,context,resp

def remote_item(api,**changes):
    return dict(api.scope,contextVersion="old-version",operationId="a"*64,remoteId="s1",
        receiptId="r1",files=[{"path":"images/canonical.png","sizeBytes":1,"sha256":"b"*64,"contentType":"image/png"}],
        status="ACCEPTED",manifestDigest="c"*64,submittedAt="2026-12-14T10:00:00Z",reviewStatus="APPROVED",**{}) | changes

def test_live_history_pagination_and_old_context():
    api=API();ctx=context(api);api.identity.update(username="operator",displayName="Operator",roles=["ANNOTATOR"])
    assert account(api,ctx.identity).username=="operator"
    first=remote_item(api)
    second=remote_item(api,operationId="d"*64,remoteId="s2",receiptId="r2")
    api.submission_history=lambda project,query:resp({"items":[second],"nextCursor":None} if query.get("cursor") else {"items":[first],"nextCursor":"next"})
    assert LiveHistoryRepository(api,ctx).history()==(first,second)
    receipt={k:v for k,v in first.items() if k not in ("submittedAt","reviewStatus")}
    assert compare_receipt(first,receipt)=="MATCHED"
    with pytest.raises(ValueError,match="conflict"):compare_receipt(first,dict(receipt,manifestDigest="e"*64))

@pytest.mark.parametrize("field",["serverInstanceId","tenantId","userId","projectId"])
def test_history_rejects_foreign_scope(field):
    api=API();ctx=context(api)
    api.submission_history=lambda *args:resp({"items":[remote_item(api,**{field:"other"})]})
    with pytest.raises(PermissionError,match="scope"):LiveHistoryRepository(api,ctx).history()

def test_history_rejects_duplicate_and_context_change():
    api=API();ctx=context(api);item=remote_item(api)
    api.submission_history=lambda *args:resp({"items":[item,item]})
    with pytest.raises(ValueError,match="Duplicate"):LiveHistoryRepository(api,ctx).history()
    def stale(*args):
        api.ctx["contextVersion"]="new"
        return resp({"items":[item]})
    api.submission_history=stale
    with pytest.raises(PermissionError,match="context changed"):LiveHistoryRepository(api,ctx).history()

def test_project_switch_reopens_isolated_workspace(tmp_path,monkeypatch):
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path);a=MockSession("annotator-a","plants");b=MockSession("annotator-a","industrial")
    assert workspace_for(tmp_path,a)!=workspace_for(tmp_path,b)
    monkeypatch.setattr(QMessageBox,"question",lambda *args:QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(QMessageBox,"information",lambda *args:None)
    with Studio(workspace_for(tmp_path,a)) as studio:
        w=ClientWindow(studio,a,authority)
        assert "annotator-a" in w.account_label.text()
        assert w.project_selector.count()==2 and w.project_selector.currentData()=="plants"
        idx=w.project_selector.findData("industrial")
        monkeypatch.setattr(w,"resolve_workspace_edits",lambda:False)
        w.dirty=True;w.request_project_switch(idx)
        assert w.next_session is None and w.project_selector.currentData()=="plants"
        monkeypatch.setattr(w,"resolve_workspace_edits",lambda:True)
        w.dirty=False;w.request_project_switch(idx)
        assert w.next_session==authority.session(b.user_id,b.project_id)
    with Studio(workspace_for(tmp_path,b)) as studio:
        w=ClientWindow(studio,b,authority)
        assert w.project_selector.currentData()=="industrial"
        assert w.studio.workspace==workspace_for(tmp_path,b)
        w.close()
    with Studio(workspace_for(tmp_path,MockSession("annotator-b","plants"))) as studio:
        w=ClientWindow(studio,MockSession("annotator-b","plants"),authority)
        assert w.project_selector.count()==1
        w.close()

def test_mock_authority_history_independent_of_local_outbox(tmp_path):
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path);session=MockSession("annotator-a","plants")
    with Studio(workspace_for(tmp_path,session)) as studio:
        window=ClientWindow(studio,session,authority)
        receipt={"receiptId":"r","operationId":"op","mode":"MOCK","status":"MOCK_ACCEPTED","projectId":"plants",
                 "userId":"annotator-a","assetId":"remote-asset","revision":2,"manifestDigest":"m","archiveSha256":"a",
                 "createdAt":"2026-12-14T10:00:00Z"}
        with transaction(authority.db,write=True) as db:
            db.execute("INSERT INTO semantic_mock_receipts VALUES (?,?,?,?,?,?,?)",("plants","annotator-a","op","m","a",b"fixture",json.dumps(receipt)))
        assert mock_history(authority,session)[0]["receiptId"]=="r"
        assert mock_history(authority,MockSession("annotator-b","plants"))==()
        assert mock_history(authority,MockSession("annotator-a","industrial"))==()
        assert window.outbox.jobs()==[]
        window.refresh_receipts()
        assert window.receipt_list.count()==1 and "NO_LOCAL_COPY" in window.receipt_list.item(0).text()
        window.close()


def test_history_refresh_failure_is_not_empty_success(tmp_path,monkeypatch):
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path);session=MockSession("annotator-a","plants")
    with Studio(workspace_for(tmp_path,session)) as studio:
        w=ClientWindow(studio,session,authority)
        before=studio.list_assets()
        w.refresh_receipts()
        assert w.history_fresh
        def unavailable():raise OSError("private path")
        monkeypatch.setattr(w,"_history_items",unavailable)
        w.refresh_receipts()
        assert not w.history_fresh and not w.rework_action.isEnabled()
        assert "недоступна" in w.history_notice.text() and "private path" not in w.history_notice.text()
        assert studio.list_assets()==before
        w.close()
