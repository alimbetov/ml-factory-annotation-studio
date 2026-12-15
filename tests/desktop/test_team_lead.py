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
