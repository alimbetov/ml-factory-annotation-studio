import os
import subprocess
import sys
from pathlib import Path
from collections import namedtuple
import pytest
from backend.studio.service import Studio
from backend.studio.mock_catalog import MockCatalog
from backend.studio.retention import WorkspaceRetention,DAY
from backend.studio.storage_inventory import reference_graph,authority_inventory,disk_pressure
from backend.studio.images import digest

def scratch(studio,now,name="abcdefgh"):
    raw=studio.get_image("demo-image")
    p=studio.workspace/"objects"/digest(raw)[:2]/(".pending-"+name)
    p.parent.mkdir(exist_ok=True);p.write_bytes(raw)
    os.utime(p,(now-2*DAY,now-2*DAY))
    return p

def test_inventory_graph_and_shared_authority(tmp_path):
    authority=MockCatalog(tmp_path/"authority")
    (authority.root/"scopes").mkdir()
    (authority.root/"scopes"/"private-data").write_bytes(b"not inspected")
    with Studio(tmp_path/"workspace") as studio:
        studio.mirror_workspace()
        graph=reference_graph(studio.db_path)
        sha=digest(studio.get_image("demo-image"))
        assert graph["references"][sha]=={"assets.source_sha":1,"assets.canonical_sha":1}
        assert graph["sharedHashes"]==1 and graph["publishedObjectPurge"]=="BLOCKED"
        (studio.workspace/"old.zip").write_bytes(b"export")
        (studio.workspace/"old.bak").write_bytes(b"backup")
        report=WorkspaceRetention(studio).report()
        assert report["physicalFiles"]["possible_export_protected"]["bytes"]==6
        assert report["physicalFiles"]["possible_backup_protected"]["bytes"]==6
        assert report["materialEligible"]==0
        shared=authority_inventory(authority)
        assert shared["databaseFiles"]["mock-authority.sqlite3"]>0
        assert shared["excludedRootEntries"]>=1
        assert "private-data" not in str(shared)

@pytest.mark.parametrize("used,expected",[(79,"NORMAL"),(80,"WARNING"),(89,"WARNING"),(90,"CRITICAL")])
def test_disk_pressure_boundaries(used,expected):
    Usage=namedtuple("Usage","total used free")
    assert disk_pressure(".",usage=lambda _:Usage(100,used,100-used))["level"]==expected

def test_scheduled_cleanup_opt_in_cooldown_and_no_material_purge(tmp_path):
    now=[2000000000.]
    with Studio(tmp_path/"work") as studio:
        r=WorkspaceRetention(studio,clock=lambda:now[0])
        path=scratch(studio,now[0])
        assert r.scheduled_tick()["status"]=="DISABLED" and path.exists()
        r.configure_schedule(True)
        assert r.scheduled_tick()=={"status":"PASS","quarantined":1,"purged":0}
        assert not path.exists() and r.scheduled_tick()["status"]=="NOT_DUE"
        now[0]+=8*DAY
        assert r.scheduled_tick()["purged"]==0
        r.configure_schedule(True,purge=True)
        now[0]+=DAY
        assert r.scheduled_tick()["purged"]==1
        assert studio.get_image("demo-image") and r.report()["materialEligible"]==0

CHILD=r"""
import os,sys
from pathlib import Path
from backend.studio.service import Studio
from backend.studio.retention import WorkspaceRetention,DAY
root,relative,boundary=sys.argv[1:]
now=2000000000.
def kill(state):
    if state==boundary:os._exit(74)
with Studio(Path(root)) as studio:
    r=WorkspaceRetention(studio,clock=lambda:now)
    if boundary in ("MOVE_INTENT","RENAMED"):
        r.quarantine(relative,failure_hook=kill)
    else:
        ident=r.quarantine(relative)
        r.clock=lambda:now+8*DAY
        r.purge(ident,failure_hook=kill)
raise RuntimeError("Crash boundary not reached")
"""

@pytest.mark.parametrize("boundary",["MOVE_INTENT","RENAMED","PURGE_INTENT","UNLINKED"])
def test_actual_process_exit_and_retention_replay(tmp_path,boundary):
    root=tmp_path/"workspace"
    with Studio(root) as studio:
        original=studio.get_image("demo-image")
        p=scratch(studio,2000000000.)
        relative=p.relative_to(root).as_posix()
    result=subprocess.run([sys.executable,"-c",CHILD,str(root),relative,boundary],timeout=60)
    assert result.returncode==74
    with Studio(root) as studio:
        r=WorkspaceRetention(studio,clock=lambda:2000000000.+8*DAY)
        row=r.report()["quarantineRecords"][0]
        assert r.recover(row["id"])==("QUARANTINED" if boundary in ("MOVE_INTENT","RENAMED") else "MISSING_UNVERIFIED" if boundary=="UNLINKED" else "PURGED")
        assert studio.get_image("demo-image")==original
        assert r.report()["materialEligible"]==0


def test_known_authority_binary_roles_aggregate(tmp_path):
    """Disposable SQLite schema fixture, not a business lifecycle test."""
    import sqlite3
    from types import SimpleNamespace
    from contextlib import closing
    root=tmp_path/"authority";root.mkdir()
    path=root/"mock-authority.sqlite3"
    authority=SimpleNamespace(root=root,db=path)
    expected={"team_sources.raw":3,"mock_dataset_delivery.archive":4,
              "mock_dataset_delivery.summary":5,"mock_train_candidates.image":6,
              "mock_train_candidates.metadata":7}
    with closing(sqlite3.connect(path)) as db:
        for table,columns in (
            ("team_sources",("raw",)),
            ("mock_dataset_delivery",("archive","summary")),
            ("mock_train_candidates",("image","metadata")),
        ):
            db.execute(f"CREATE TABLE {table} ("+",".join(c+" BLOB NOT NULL" for c in columns)+")")
            db.execute(f"INSERT INTO {table} VALUES ("+",".join("?" for _ in columns)+")",
                       tuple(b"x"*expected[table+"."+c] for c in columns))
        db.commit()
    result=authority_inventory(authority)
    assert result["logicalBlobBytes"]==expected
    assert result["purge"]=="BLOCKED"


def test_role_summary_distinguishes_lineage_and_materialized_bytes(tmp_path):
    from backend.studio.db import transaction
    with Studio(tmp_path/"workspace") as studio:
        raw=studio.get_image("demo-image")
        sha=digest(raw)
        with transaction(studio.db_path,write=True) as db:
            db.execute("UPDATE assets SET source_blob=NULL WHERE id='demo-image'")
            db.execute("INSERT INTO mock_submissions VALUES (?,?,?,?,?,?)",
                       ("demo-project","fixture",sha,"{}",b"archive","fixture"))
        report=reference_graph(studio.db_path)
        roles=report["roleSummary"]["roles"]
        assert roles["assets.source_blob"]["materialized"]==0
        assert roles["assets.source_blob"]["provenanceOnly"]==1
        assert roles["assets.canonical_blob"]["materialized"]==1
        assert roles["assets.canonical_blob"]["logicalBytes"]==len(raw)
        assert roles["mock_submissions.archive"]["withoutStoredDigest"]==1
        assert report["publishedObjectPurge"]==report["roleSummary"]["purge"]=="BLOCKED"


@pytest.mark.parametrize("failure",["owner","online","unknown-scope","checksum","cancel-backup","cancel-restore","sidecar","shm-sidecar","foreign-destination"])
def test_authority_backup_restore_fails_closed(tmp_path,failure):
    from backend.studio.authority_recovery import backup_authority,restore_authority
    from backend.studio.mock_catalog import workspace_for
    from backend.studio.mock_intake import MockIntake
    from backend.studio.db import transaction
    from backend.studio.project_taxonomy import TaxonomyAuthority
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=authority.session("annotator-a","plants")
    scope=workspace_for(authority.root,session)
    with Studio(scope) as studio:
        MockIntake(studio,session,authority)
    bundle=tmp_path/"bundle"
    dest=tmp_path/"restored"
    def cancel():raise InterruptedError("cancel recovery")
    if failure=="owner":
        with pytest.raises(ValueError,match="owner"):
            backup_authority(authority.root,bundle,owner="",offline=True)
    elif failure=="online":
        with pytest.raises(ValueError,match="stop all"):
            backup_authority(authority.root,bundle,owner="owner",offline=False)
    elif failure=="unknown-scope":
        (authority.root/"scopes"/"unknown").mkdir()
        with pytest.raises(ValueError,match="Unknown authority scope"):
            backup_authority(authority.root,bundle,owner="owner",offline=True)
    elif failure=="checksum":
        TaxonomyAuthority(authority)
        with transaction(authority.db,write=True) as db:
            db.execute("UPDATE authority_taxonomy_versions SET payload=zeroblob(length(payload))")
        with pytest.raises(ValueError,match="Authority BLOB SHA-256 mismatch"):
            backup_authority(authority.root,bundle,owner="owner",offline=True)
    elif failure=="cancel-backup":
        with pytest.raises(InterruptedError,match="cancel recovery"):
            backup_authority(authority.root,bundle,owner="owner",offline=True,checkpoint=cancel)
    else:
        backup=backup_authority(authority.root,bundle,owner="owner",offline=True)
        trusted=backup["manifestSha256"]
        if failure=="cancel-restore":
            # Cancel only after staging has begun, not in initial preflight.
            def staged_cancel():
                if list(tmp_path.glob(".mock-restore-*")):cancel()
            with pytest.raises(InterruptedError,match="cancel recovery"):
                restore_authority(bundle,dest,trusted,owner="owner",checkpoint=staged_cancel)
        elif failure in {"sidecar","shm-sidecar"}:
            suffix="-wal" if failure=="sidecar" else "-shm"
            (bundle/("mock-authority.sqlite3"+suffix)).write_bytes(b"uncovered sidecar")
            with pytest.raises(ValueError,match="inventory"):
                restore_authority(bundle,dest,trusted,owner="owner")
        else:
            with pytest.raises(ValueError,match="inside application storage"):
                restore_authority(bundle,scope/"other",trusted,owner="owner")
    assert not dest.exists() and not (scope/"other").exists()
    assert not list(tmp_path.glob(".mock-backup-*")) and not list(tmp_path.glob(".mock-restore-*"))
    if failure in {"owner","online","unknown-scope","checksum","cancel-backup"}:
        assert not bundle.exists()
    with Studio(scope) as studio:
        assert studio.get_image("demo-image")
