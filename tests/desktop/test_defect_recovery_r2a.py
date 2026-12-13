import hashlib
import os
import pytest
from backend.studio.service import Studio
from backend.studio.retention import WorkspaceRetention,DAY,MAINTENANCE_JOB_LABEL
from backend.studio.managed_files import ManagedFileRegistry,registry_report
from backend.studio.content_store import ContentStore
from backend.studio.db import transaction
from desktop.jobs import JobControl,JobCancelled,StudioJob

def scratch(studio,now):
    data=studio.get_image("demo-image")
    sha=hashlib.sha256(data).hexdigest()
    p=studio.workspace/"objects"/sha[:2]/".pending-abcdefgh"
    p.parent.mkdir(exist_ok=True);p.write_bytes(data)
    os.utime(p,(now-2*DAY,now-2*DAY))
    return p,p.relative_to(studio.workspace).as_posix()

def test_missing_quarantine_is_not_purged(tmp_path):
    now=[2000000000.]
    with Studio(tmp_path/"work") as studio:
        r=WorkspaceRetention(studio,clock=lambda:now[0])
        path,relative=scratch(studio,now[0])
        ident=r.quarantine(relative)
        (studio.workspace/"retention-quarantine"/ident).unlink()
        now[0]+=8*DAY
        assert r.purge(ident)=="MISSING_UNVERIFIED"
        assert r.recover(ident)=="MISSING_UNVERIFIED"
        assert r.report()["quarantineRecords"][0]["state"]=="MISSING_UNVERIFIED"
        assert not any(x["state"]=="PURGED" for x in r.report()["recentAuditEvents"])
        r.configure_schedule(True,purge=True)
        with pytest.raises(PermissionError):r.scheduled_tick()
        assert studio.get_image("demo-image")

def test_maintenance_ownership_and_cancellation(tmp_path):
    now=2000000000.
    with Studio(tmp_path/"work") as studio:
        path,relative=scratch(studio,now)
        studio.start_job_record("owner",MAINTENANCE_JOB_LABEL)
        r=WorkspaceRetention(studio,clock=lambda:now,job_id="owner")
        with pytest.raises(PermissionError):WorkspaceRetention(studio,clock=lambda:now).quarantine(relative)
        studio.start_job_record("other","Import")
        with pytest.raises(PermissionError):r.quarantine(relative)
        studio.finish_job_record("other","SUCCEEDED")
        control=JobControl();control.cancel()
        cancelled=WorkspaceRetention(studio,clock=lambda:now,job_id="owner",
                                    checkpoint=control.checkpoint,before_publish=control.publish)
        with pytest.raises(JobCancelled):cancelled.quarantine(relative)
        assert path.exists() and not r.report()["quarantineRecords"]
        control=JobControl()
        r=WorkspaceRetention(studio,clock=lambda:now,job_id="owner",
                             checkpoint=control.checkpoint,before_publish=control.publish)
        ident=r.quarantine(relative)
        assert control.cancel() is False
        assert r.report()["quarantineRecords"][0]["id"]==ident
        studio.finish_job_record("owner","SUCCEEDED")
        with pytest.raises(PermissionError):r.restore(ident)

def test_backup_hash_and_structure_are_separate(tmp_path):
    with Studio(tmp_path/"work") as studio:
        reg=ManagedFileRegistry(studio);good=reg.create_backup();bad=reg.create_backup()
        assert registry_report(studio.db_path)["verifiedBackupCount"]==0
        path=studio.workspace/bad["path"]
        path.write_bytes(b"not sqlite")
        # A matching descriptor alone cannot qualify a malformed SQLite file.
        with transaction(studio.db_path,write=True) as db:
            db.execute("UPDATE managed_files SET sha=?,size=? WHERE id=?",
                       (hashlib.sha256(path.read_bytes()).hexdigest(),path.stat().st_size,bad["id"]))
        report=registry_report(studio.db_path,verify=True)
        assert report["verifiedBackupCount"]==1
        row=next(x for x in report["items"] if x["id"]==bad["id"])
        assert row["fileStatus"]=="VERIFIED" and row["backupStatus"]=="INVALID_SQLITE"
        (studio.workspace/good["path"]).unlink()
        assert registry_report(studio.db_path,verify=True)["verifiedBackupCount"]==0

def test_cas_budget_and_mutation(tmp_path):
    store=ContentStore(tmp_path/"objects")
    data=b"a"*(2*1024*1024+5);sha=store.put(data);path=store.path_for(sha)
    assert store.verify(sha,expected_size=len(data))==len(data)
    assert store.read(sha,expected_size=len(data))==data
    with pytest.raises(ValueError,match="size"):store.read(sha,max_bytes=1024)
    with pytest.raises(ValueError,match="size"):store.verify(sha,expected_size=1)
    calls=[0]
    def mutate():
        calls[0]+=1
        if calls[0]==2:
            with path.open("ab") as stream:stream.write(b"x")
    with pytest.raises(ValueError,match="grew|changed"):store.verify(sha,checkpoint=mutate)
    with pytest.raises(ValueError):store.read(sha,expected_size=len(data))

def test_cas_same_length_corruption_and_cancellation(tmp_path):
    store=ContentStore(tmp_path/"objects")
    sha=store.put(b"correct");path=store.path_for(sha)
    control=JobControl();control.cancel()
    with pytest.raises(JobCancelled):store.verify(sha,checkpoint=control.checkpoint)
    path.write_bytes(b"invalid")
    with pytest.raises(ValueError,match="checksum"):store.verify(sha)


def test_process_workspace_lock_visible_to_worker_without_releasing(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from backend.studio.service import ConflictError
    work=tmp_path/"work"
    with Studio(work) as studio:
        def worker():
            assert studio.lock.is_locked
            with pytest.raises(ConflictError):
                Studio(work)
            studio.start_job_record("worker",MAINTENANCE_JOB_LABEL)
            try:
                WorkspaceRetention(studio,job_id="worker").set_policy(
                    WorkspaceRetention(studio).policy())
            finally:
                studio.finish_job_record("worker","SUCCEEDED")
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(worker).result(timeout=15)
        assert studio.lock.is_locked
        with pytest.raises(ConflictError):
            Studio(work)
    assert not studio.lock.is_locked
    with Studio(work) as reopened:
        assert reopened.lock.is_locked


def test_cas_size_corruption_preserves_checksum_diagnostic(tmp_path):
    store=ContentStore(tmp_path/"objects")
    data=b"correct"
    sha=store.put(data)
    path=store.path_for(sha)
    path.write_bytes(b"x")
    for operation in (store.read,store.verify):
        with pytest.raises(ValueError,match="checksum.*size mismatch"):
            operation(sha,expected_size=len(data))
    with pytest.raises(ValueError,match="checksum.*size mismatch"):
        store.put(data)
    assert path.read_bytes()==b"x"


def test_cas_rejects_hardlinked_content(tmp_path):
    store=ContentStore(tmp_path/"objects")
    data=b"verified";sha=store.put(data)
    path=store.path_for(sha);alias=tmp_path/"alias"
    os.link(path,alias)
    try:
        for operation in (store.read,store.verify):
            with pytest.raises(ValueError,match="exclusive"):
                operation(sha)
    finally:
        alias.unlink()
    assert store.read(sha)==data


def test_cas_native_handle_detects_same_size_mutation(tmp_path):
    store=ContentStore(tmp_path/"objects")
    data=b"a"*(2*1024*1024);sha=store.put(data);path=store.path_for(sha)
    calls=[0]
    def mutate():
        calls[0]+=1
        if calls[0]==2:
            with path.open("r+b") as stream:
                stream.seek(0);stream.write(b"x");stream.flush();os.fsync(stream.fileno())
    with pytest.raises(ValueError,match="changed|checksum"):
        store.verify(sha,checkpoint=mutate)
    assert path.stat().st_size==len(data)
