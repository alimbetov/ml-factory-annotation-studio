import pytest
from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
from backend.studio.team_lead import TeamLead
from backend.studio.db import demo_png,transaction

def test_team_scope_ready_assignment_and_restart(tmp_path):
    authority=MockCatalog(tmp_path);lead=TeamLead(authority,"reviewer-industrial")
    with pytest.raises(PermissionError):TeamLead(authority,"annotator-a")
    lead.set_member("annotator-b",True)
    a=authority.session("annotator-a","industrial");b=authority.session("annotator-b","industrial")
    path=tmp_path/"photo.png";path.write_bytes(demo_png());s=lead.register(path)
    assert lead.register(path)==s and s not in authority.list_sources(a)
    with pytest.raises(PermissionError):authority._source(a,s.id,1)
    lead.change(s.id,1,"READY","annotator-b")
    assert s in authority.list_sources(b) and s not in authority.list_sources(a)
    with pytest.raises(PermissionError):authority.change_lease(a,s.task_id,0,"claim")
    lease=authority.change_lease(b,s.task_id,0,"claim")
    assert authority.download(b,s)==path.read_bytes()
    with pytest.raises(ValueError):lead.change(s.id,2,"READY","annotator-a")
    with pytest.raises(ValueError):lead.set_member("annotator-b",False)
    authority.change_lease(b,s.task_id,lease["revision"],"release")
    with pytest.raises(ValueError):lead.change(s.id,1,"READY","annotator-a")
    lead.change(s.id,2,"READY","annotator-a");lead.set_member("annotator-b",False)
    with pytest.raises(PermissionError):authority.list_sources(b)
    with pytest.raises(PermissionError):workspace_for(tmp_path,b)
    restarted=MockCatalog(tmp_path)
    assert s in restarted.list_sources(a)
    assert s not in restarted.list_sources(MockSession("annotator-a","plants"))
    assert restarted._source(restarted.replay_session("annotator-b","industrial"),s.id,1)==s
    with pytest.raises(PermissionError):restarted.change_lease(restarted.replay_session("annotator-b","industrial"),s.task_id,2,"claim")

def test_quarantine_and_fixture_ids(tmp_path):
    authority=MockCatalog(tmp_path);lead=TeamLead(authority,"reviewer-plants");session=authority.session("annotator-a","plants")
    s=authority.list_sources(session)[0];lead.change(s.id,0,"QUARANTINED")
    assert s not in authority.list_sources(session)
    with pytest.raises(PermissionError):authority._source(session,s.id,1)
    lead.change(s.id,1,"READY")
    assert authority._source(session,s.id,1)==s
    with transaction(authority.db) as db:assert db.execute("SELECT count(*) FROM team_events").fetchone()[0]==2

def test_managed_source_lookup_beyond_first_page(tmp_path):
    from PIL import Image
    authority=MockCatalog(tmp_path);lead=TeamLead(authority,"reviewer-plants");session=authority.session("annotator-a","plants")
    for i in range(23):
        path=tmp_path/f"{i}.png";Image.new("RGB",(8,8),(i,0,0)).save(path)
        s=lead.register(path);lead.change(s.id,1,"READY")
    assert len(authority.list_sources(session))==20
    assert authority._source(session,s.id,1)==s
    assert len(authority.list_sources(session,offset=20))==6


def test_free_task_single_owner(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    authority=MockCatalog(tmp_path);lead=TeamLead(authority,"reviewer-plants")
    s=authority.fixture_sources("plants")[0]
    lead.change(s.id,0,"READY")
    barrier=Barrier(2)
    def claim(user):
        session=authority.session(user,"plants")
        barrier.wait()
        try:return authority.change_lease(session,s.task_id,0,"claim")["owner"]
        except (ValueError,PermissionError):return None
    with ThreadPoolExecutor(max_workers=2) as pool:owners=list(pool.map(claim,("annotator-a","annotator-b")))
    assert len([x for x in owners if x])==1

def test_native_team_lead_membership_and_admission(tmp_path):
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt
    from desktop.team_lead_dialog import TeamLeadDialog
    from desktop.client_shell import DemoEntry
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path)
    w=TeamLeadDialog(authority,"reviewer-industrial")
    try:
        w.members.setCurrentRow(1)
        assert w.members.currentItem().data(Qt.ItemDataRole.UserRole)=="annotator-b"
        assert not w.member_active.isChecked()
        w.member_active.setChecked(True);w.member_apply.click()
        login=DemoEntry(authority=authority)
        try:
            login.user.setCurrentText("annotator-b")
            assert login.project.findData("industrial")>=0
            login.project.setCurrentIndex(login.project.findData("industrial"))
            session=login.session()
        finally:login.close()
        path=tmp_path/"source.png";path.write_bytes(demo_png())
        source=w.service.register(path);w.reload()
        w.query.setText(source.id);assert w.rows.count()==1
        w.rows.setCurrentRow(0)
        w.state.setCurrentText("READY")
        w.assignee.setCurrentIndex(w.assignee.findData("annotator-b"));w.apply.click()
        assert source in authority.list_sources(session)
        assert source not in authority.list_sources(authority.session("annotator-a","industrial"))
    finally:w.close()
