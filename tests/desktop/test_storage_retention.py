import os
import subprocess
import sys
import pytest
from backend.studio.service import Studio
from backend.studio.retention import WorkspaceRetention,RetentionPolicy,DAY
from backend.studio.images import digest
from backend.studio.db import transaction

def fixture(studio,now):
    raw=studio.get_image("demo-image");sha=digest(raw)
    path=studio.workspace/"objects"/sha[:2]/".pending-abcdefgh"
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(raw);os.utime(path,(now-2*DAY,now-2*DAY))
    return path,path.relative_to(studio.workspace).as_posix()

def test_retention_quarantine_restore_purge_and_protected(tmp_path):
    now=[2000000000.]
    with Studio(tmp_path/"work") as studio:
        original=studio.get_image("demo-image")
        r=WorkspaceRetention(studio,clock=lambda:now[0])
        path,relative=fixture(studio,now[0])
        unknown=studio.workspace/"export.zip";unknown.write_bytes(b"unknown")
        with transaction(studio.db_path,write=True) as db:
            db.execute("UPDATE assets SET created_at='2000-01-01T00:00:00Z'")
        report=r.report()
        assert report["materials"]==report["olderThanPolicyByImport"]==1
        assert report["materialEligible"]==0 and report["scratchCandidateBytes"]==len(original)
        assert path.exists() and unknown.exists()
        with pytest.raises(ValueError):r.quarantine("export.zip")
        identifier=r.quarantine(relative)
        assert not path.exists()
        with pytest.raises(PermissionError):r.purge(identifier)
        assert r.restore(identifier)=="RESTORED" and path.read_bytes()==original
        identifier=r.quarantine(relative)
        now[0]+=7*DAY
        assert r.purge(identifier)=="PURGED"
        assert not path.exists() and unknown.read_bytes()==b"unknown"
        assert studio.get_image("demo-image")==original
        assert r.maintenance()["vacuum"] is False
        with transaction(studio.db_path,write=True) as db:
            with pytest.raises(Exception,match="Immutable retention audit"):db.execute("DELETE FROM retention_audit")

@pytest.mark.parametrize("boundary",["MOVE_INTENT","RENAMED","PURGE_INTENT","UNLINKED"])
def test_retention_boundary_replay(tmp_path,boundary):
    now=[2000000000.]
    def fail(state):
        if state==boundary:raise RuntimeError("injected")
    with Studio(tmp_path/"work") as studio:
        r=WorkspaceRetention(studio,clock=lambda:now[0])
        _,relative=fixture(studio,now[0])
        if boundary in ("MOVE_INTENT","RENAMED"):
            with pytest.raises(RuntimeError):r.quarantine(relative,failure_hook=fail)
        else:
            identifier=r.quarantine(relative)
            now[0]+=7*DAY
            with pytest.raises(RuntimeError):r.purge(identifier,failure_hook=fail)
        identifier=r.report()["quarantineRecords"][0]["id"]
    with Studio(tmp_path/"work") as studio:
        r=WorkspaceRetention(studio,clock=lambda:now[0])
        assert r.recover(identifier)==("QUARANTINED" if boundary in ("MOVE_INTENT","RENAMED") else "MISSING_UNVERIFIED" if boundary=="UNLINKED" else "PURGED")
        assert studio.get_image("demo-image")

def test_unverified_changed_active_and_policy(tmp_path):
    now=2000000000.
    with Studio(tmp_path/"work") as studio:
        r=WorkspaceRetention(studio,clock=lambda:now)
        path,relative=fixture(studio,now)
        path.write_bytes(b"unique");os.utime(path,(now-2*DAY,now-2*DAY))
        assert r.report()["scratchCandidates"]==[]
        with pytest.raises(PermissionError):r.quarantine(relative)
        assert path.read_bytes()==b"unique"
        path,_=fixture(studio,now)
        studio.start_job_record("active","active")
        with pytest.raises(PermissionError):r.quarantine(relative)
        studio.finish_job_record("active","SUCCEEDED")
        with pytest.raises(ValueError):RetentionPolicy(quarantine_days=6)
        r.set_policy(RetentionPolicy(365,3,10))
        assert r.report()["scratchCandidates"]==[]
        assert r.policy().material_days==365

def test_tampered_quarantine_never_purged(tmp_path):
    now=[2000000000.]
    with Studio(tmp_path/"work") as studio:
        r=WorkspaceRetention(studio,clock=lambda:now[0])
        _,relative=fixture(studio,now[0])
        identifier=r.quarantine(relative)
        target=studio.workspace/"retention-quarantine"/identifier
        target.write_bytes(b"unknown changed bytes")
        now[0]+=8*DAY
        with pytest.raises(PermissionError):r.purge(identifier)
        assert target.exists()


def test_linked_scratch_and_external_files_are_protected(tmp_path):
    now=2000000000.
    with Studio(tmp_path/"work") as studio:
        r=WorkspaceRetention(studio,clock=lambda:now)
        path,relative=fixture(studio,now)
        outside=tmp_path/"outside";outside.write_bytes(path.read_bytes())
        os.utime(outside,(now-2*DAY,now-2*DAY))
        path.unlink()
        try:os.link(outside,path)
        except OSError:pytest.skip("Hard links unavailable")
        assert r.report()["scratchCandidates"]==[]
        with pytest.raises(PermissionError):r.quarantine(relative)
        assert outside.exists() and path.exists()
        path.unlink()
        try:path.symlink_to(outside)
        except OSError:return
        with pytest.raises(PermissionError):r.quarantine(relative)
        assert outside.exists()

def test_missing_authoritative_duplicate_after_quarantine(tmp_path):
    now=[2000000000.]
    with Studio(tmp_path/"work") as studio:
        r=WorkspaceRetention(studio,clock=lambda:now[0])
        _,relative=fixture(studio,now[0])
        identifier=r.quarantine(relative)
        with transaction(studio.db_path,write=True) as db:
            db.execute("UPDATE assets SET canonical_blob=?,source_blob=? WHERE id='demo-image'",(b"changed",b"changed"))
        now[0]+=8*DAY
        with pytest.raises(PermissionError):r.purge(identifier)
        assert (studio.workspace/"retention-quarantine"/identifier).is_file()


def test_actual_legacy_mirror_crash_retention_and_retry(tmp_path):
    """Actual WRITTEN journal crash, legacy scratch eligibility, unknown protection."""
    root=tmp_path/"workspace"
    with Studio(root) as studio:
        raw=studio.get_image("demo-image")
        sha=digest(raw)
        assert not studio.content.store.path_for(sha).exists()
    child=r"""
import os,sys
from pathlib import Path
from backend.studio.service import Studio
def crash(state):
    if state=="WRITTEN":
        os._exit(73)
with Studio(Path(sys.argv[1])) as studio:
    studio.content.mirror(failure_hook=crash)
raise AssertionError("WRITTEN boundary not reached")
"""
    result=subprocess.run([sys.executable,"-c",child,str(root)],
                          capture_output=True,timeout=60)
    assert result.returncode==73,result.stderr.decode(errors="replace")
    now=2000000000.
    with Studio(root) as studio:
        store=studio.content.store
        published=store.path_for(sha)
        assert not published.exists()
        pending=list(published.parent.glob(".pending-*"))
        assert len(pending)==1 and pending[0].read_bytes()==raw
        assert studio.content.incomplete()==1
        path=pending[0]
        relative=path.relative_to(root).as_posix()
        # Previously abandoned root-level legacy scratch and experimental
        # stream scratch stay protected even with matching SQLite bytes.
        unknowns=[store.root/".pending-abcdefgh",store.root/".stream-pending-abcdefgh"]
        for unknown in unknowns:
            unknown.write_bytes(raw)
        for candidate in [path,*unknowns]:
            os.utime(candidate,(now-2*DAY,now-2*DAY))
        retention=WorkspaceRetention(studio,clock=lambda:now)
        assert retention.report()["scratchCandidates"]==[
            {"path":relative,"sha256":sha,"bytes":len(raw)}]
        for unknown in unknowns:
            with pytest.raises(ValueError,match="Not a CAS scratch path"):
                retention.quarantine(unknown.relative_to(root).as_posix())
        identifier=retention.quarantine(relative)
        assert not path.exists()
        assert retention.restore(identifier)=="RESTORED"
        assert path.read_bytes()==raw
        assert studio.content.mirror()==1
        assert studio.content.incomplete()==0
        assert store.read(sha)==raw
        assert studio.get_image("demo-image")==raw
        assert path.read_bytes()==raw
        assert all(unknown.read_bytes()==raw for unknown in unknowns)
        assert retention.report()["materialEligible"]==0
