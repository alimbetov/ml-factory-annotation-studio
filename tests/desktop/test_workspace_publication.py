"""Fault injection at durable boundaries; no power-loss equivalence claim."""
import sqlite3
import pytest
from backend.studio.service import Studio
from backend.studio.images import digest


@pytest.mark.parametrize("boundary",["INTENT","WRITTEN","PUBLISHED","COMMITTED"])
def test_replay_publication_boundary(tmp_path,boundary):
    work=tmp_path/"work"
    with Studio(work) as studio:
        original=studio.get_image("demo-image")
        sha=digest(original)
        def fail(state):
            if state==boundary:
                raise RuntimeError("injected")
        with pytest.raises(RuntimeError,match="injected"):
            studio.content.mirror(failure_hook=fail)
        with sqlite3.connect(studio.db_path) as db:
            assert db.execute("SELECT state FROM content_publications WHERE sha=?",(sha,)).fetchone()==(boundary,)
    with Studio(work) as studio:
        assert studio.mirror_workspace()==1
        assert studio.content.incomplete()==0
        assert studio.content.store.read(sha)==original
        assert studio.get_image("demo-image")==original
        assert studio.mirror_workspace()==1
        studio.content.store.path_for(sha).write_bytes(b"corrupt")
        with pytest.raises(ValueError,match="checksum"):
            studio.get_image("demo-image")
        with pytest.raises(ValueError,match="checksum"):
            studio.mirror_workspace()


def test_sqlite_backup_remains_self_contained(tmp_path):
    with Studio(tmp_path/"work") as studio:
        original=studio.get_image("demo-image")
        studio.mirror_workspace()
        backup=tmp_path/"backup.sqlite3"
        studio.backup_workspace(backup)
    restored=tmp_path/"restored"
    restored.mkdir()
    (restored/"studio.sqlite3").write_bytes(backup.read_bytes())
    with Studio(restored) as studio:
        assert studio.get_image("demo-image")==original
        assert studio.mirror_workspace()==1
        assert studio.content.store.read(digest(original))==original


def test_asset_keyset_matches_legacy_list(tmp_path):
    with Studio(tmp_path/"work") as studio:
        expected=studio.list_assets()
        actual=[]
        cursor=None
        while True:
            page=studio.list_assets_page(after=cursor,limit=1)
            assert len(page["items"])<=1
            actual.extend(page["items"])
            next_cursor=page["nextCursor"]
            if next_cursor is None:
                break
            assert next_cursor!=cursor
            cursor=next_cursor
            assert len(actual)<=len(expected)
        assert actual==expected
        for item in actual:
            assert studio.get_asset(item["id"])==item


@pytest.mark.parametrize("limit",[0,-1,201,True,"1"])
def test_asset_keyset_rejects_invalid_limit(tmp_path,limit):
    with Studio(tmp_path/"work") as studio:
        with pytest.raises(ValueError,match="page limit"):
            studio.list_assets_page(limit=limit)


def test_lightweight_metadata_matches_full_geometry_contract(tmp_path):
    with Studio(tmp_path/"work") as studio:
        full=studio.list_assets()
        expected=[{**{key:value for key,value in item.items() if key!="objects"},
                   "objectCount":len(item["objects"])} for item in full]
        assert studio.list_asset_metadata()==expected
        page=studio.list_assets_page(limit=1,metadata_only=True)
        assert page["items"]==expected[:1]
        assert all("objects" not in item for item in page["items"])


def test_metadata_scale_and_actual_query_plan(tmp_path):
    from backend.studio.db import transaction
    from time import perf_counter
    with Studio(tmp_path/"work") as studio:
        with transaction(studio.db_path,write=True) as db:
            db.executemany("""INSERT INTO assets
                (id,project_id,name,kind,source_id,source_blob,source_sha,source_format,
                 canonical_blob,canonical_sha,width,height,group_id,parent_id,parent_revision,operation,created_at)
                SELECT ?,project_id,name,kind,source_id,source_blob,source_sha,source_format,
                 canonical_blob,canonical_sha,width,height,group_id,parent_id,parent_revision,operation,created_at
                FROM assets WHERE id='demo-image'""",
                ((f"scale-{i:05d}",) for i in range(9999)))
            import json
            geometry=json.dumps([{"id":f"object-{i}","polygon":[[1,1],[10,1],[10,10],[1,10]]}
                                 for i in range(32)])
            db.executemany("""INSERT INTO annotation_revisions
                (asset_id,revision,status,objects_json,actor,created_at)
                SELECT id,1,'DRAFT','[]','qualification',created_at
                FROM assets WHERE id=?""",
                ((f"scale-{i:05d}",) for i in range(9999)))
            db.executemany("""INSERT INTO annotation_revisions
                (asset_id,revision,status,objects_json,actor,created_at)
                SELECT id,2,?,?,'qualification',created_at
                FROM assets WHERE id=?""",
                (("APPROVED" if i%2 else "DRAFT",geometry,f"scale-{i:05d}")
                 for i in range(9999)))
        with transaction(studio.db_path) as db:
            statements=[]
            db.set_trace_callback(statements.append)
            first=studio._asset_page(db,limit=128,metadata_only=True)
            studio._asset_page(db,after=first["nextCursor"],limit=128,metadata_only=True)
            db.set_trace_callback(None)
            queries=[sql for sql in statements if "FROM assets a LEFT JOIN" in sql]
            assert len(queries)==2
            for sql in queries:
                plan=[row[3] for row in db.execute("EXPLAIN QUERY PLAN "+sql)]
                assert any("assets_project_created_idx" in step for step in plan),plan
                assert not any("TEMP B-TREE FOR ORDER BY" in step for step in plan),plan
        start=perf_counter()
        metadata=studio.list_asset_metadata()
        elapsed=perf_counter()-start
        assert len(metadata)==10000
        assert len({item["id"] for item in metadata})==10000
        assert all("objects" not in item for item in metadata)
        assert all(item["revision"]==2 and item["objectCount"]==32
                   for item in metadata if item["id"].startswith("scale-"))
        start=perf_counter()
        full=studio.list_assets()
        baseline=perf_counter()-start
        assert metadata==[{**{k:v for k,v in item.items() if k!="objects"},
                           "objectCount":len(item["objects"])} for item in full]
        print(f"metadata_10000_seconds={elapsed:.6f} legacy_seconds={baseline:.6f}")


def test_publication_journal_rejects_invalid_transition(tmp_path):
    with Studio(tmp_path/"work") as studio:
        sha=digest(studio.get_image("demo-image"))
        studio.content._state(sha,"INTENT")
        with pytest.raises(ValueError,match="Invalid publication journal state"):
            studio.content._state(sha,"COMMITTED")
        with sqlite3.connect(studio.db_path) as db:
            assert db.execute("SELECT state FROM content_publications WHERE sha=?",(sha,)).fetchone()==("INTENT",)
        assert studio.mirror_workspace()==1
        assert studio.content.incomplete()==0


@pytest.mark.parametrize("column",["source_blob","canonical_blob"])
def test_corrupt_source_not_admitted_to_new_publication(tmp_path,column):
    with Studio(tmp_path/"work") as studio:
        original=studio.get_image("demo-image")
        sha=digest(original)
        with sqlite3.connect(studio.db_path) as db:
            source_sha,canonical_sha=db.execute(
                "SELECT source_sha,canonical_sha FROM assets WHERE id='demo-image'").fetchone()
            assert source_sha==canonical_sha==sha
            assert db.execute("SELECT state FROM content_publications WHERE sha=?",(sha,)).fetchone() is None
            db.execute(f"UPDATE assets SET {column}=? WHERE id='demo-image'",(b"corrupt",))
        assert not studio.content.store.path_for(sha).exists()
        with pytest.raises(ValueError,match="checksum"):
            studio.mirror_workspace()
        with sqlite3.connect(studio.db_path) as db:
            state=db.execute("SELECT state FROM content_publications WHERE sha=?",(sha,)).fetchone()
        if column=="source_blob":
            assert state is None
            assert not studio.content.store.path_for(sha).exists()
        else:
            # The valid source was published first; the duplicate canonical
            # reference must still be checked and rejected independently.
            assert state==("COMMITTED",)
            assert studio.content.store.read(sha)==original
            with pytest.raises(ValueError,match="Контрольная сумма"):
                studio.get_image("demo-image")


@pytest.mark.parametrize("boundary",["WRITTEN","PUBLISHED"])
def test_cancel_publication_and_replay(tmp_path,boundary):
    class Cancelled(Exception):
        pass
    with Studio(tmp_path/"work") as studio:
        original=studio.get_image("demo-image")
        sha=digest(original)
        cancelled=False
        def hook(state):
            nonlocal cancelled
            if state==boundary:
                cancelled=True
        def checkpoint():
            if cancelled:
                raise Cancelled()
        with pytest.raises(Cancelled):
            studio.content.mirror(checkpoint=checkpoint,failure_hook=hook)
        with sqlite3.connect(studio.db_path) as db:
            assert db.execute("SELECT state FROM content_publications WHERE sha=?",(sha,)).fetchone()==(boundary,)
        assert studio.content.store.path_for(sha).exists()==(boundary=="PUBLISHED")
        assert studio.mirror_workspace()==1
        assert studio.content.incomplete()==0
        assert studio.content.store.read(sha)==original


def test_mirror_detects_inventory_drift(tmp_path):
    with Studio(tmp_path/"work") as studio:
        changed=False
        def hook(state):
            nonlocal changed
            if state=="COMMITTED" and not changed:
                with sqlite3.connect(studio.db_path) as db:
                    db.execute("UPDATE assets SET canonical_sha=? WHERE id='demo-image'",("0"*64,))
                changed=True
        with pytest.raises(ValueError,match="Source inventory changed|Source BLOB authority changed"):
            studio.content.mirror(failure_hook=hook)


def test_backup_rejects_corrupt_authoritative_blob(tmp_path):
    with Studio(tmp_path/"work") as studio:
        with sqlite3.connect(studio.db_path) as db:
            db.execute("UPDATE assets SET canonical_blob=? WHERE id='demo-image'",(b"corrupt",))
        backup=tmp_path/"backup.sqlite3"
        with pytest.raises(ValueError,match="checksum"):
            studio.backup_workspace(backup)
        assert not backup.exists()
        assert not list(tmp_path.glob(".mlf-backup-*"))


def test_sqlite_health_reports_publication_state(tmp_path):
    from backend.studio.storage_inventory import sqlite_health
    with Studio(tmp_path/"work") as studio:
        before=sqlite_health(studio.db_path)
        assert before["logicalBytes"]==before["pageSize"]*before["pageCount"]
        assert before["physicalBytes"]==sum(before["databaseFiles"].values())
        studio.mirror_workspace()
        after=sqlite_health(studio.db_path)
        assert after["publicationStates"]["COMMITTED"]==1
        assert after["incompletePublications"]==0
        assert after["journalMode"].lower()=="wal"


def test_mirror_disk_admission_precedes_publication(tmp_path,monkeypatch):
    from backend.studio import workspace_content
    with Studio(tmp_path/"work") as studio:
        sha=digest(studio.get_image("demo-image"))
        def reject(*args,**kwargs):
            raise ValueError("disk budget")
        monkeypatch.setattr(workspace_content,"require_ingest_capacity",reject)
        with pytest.raises(ValueError,match="disk budget"):
            studio.mirror_workspace()
        assert not studio.content.store.path_for(sha).exists()
        assert not list(studio.content.store.root.glob(".stream-pending-*"))
        with sqlite3.connect(studio.db_path) as db:
            assert db.execute("SELECT state FROM content_publications WHERE sha=?",(sha,)).fetchone() is None


def test_verified_restore_rebuilds_cas_from_authoritative_backup(tmp_path):
    import hashlib
    from backend.studio.workspace_restore import restore_workspace
    backup=tmp_path/"backup.sqlite3"
    with Studio(tmp_path/"work") as studio:
        original=studio.get_image("demo-image")
        sha=digest(original)
        studio.mirror_workspace()
        studio.backup_workspace(backup)
    checksum=hashlib.sha256()
    with backup.open("rb") as stream:
        while chunk:=stream.read(1024*1024):
            checksum.update(chunk)
    restored=tmp_path/"restored"
    evidence=restore_workspace(backup,restored,checksum.hexdigest(),
                               allow_candidate_v8=True,allow_candidate_v9=True)
    assert evidence["mirrorRecordsRequireRebuild"]==1
    assert evidence["automaticCleanup"] is False
    with Studio(restored) as studio:
        assert studio.get_image("demo-image")==original
        assert studio.mirror_workspace()==1
        assert studio.content.incomplete()==0
        assert studio.content.store.verify(sha,expected_size=len(original))==len(original)
        assert studio.content.store.read(sha)==original
