"""Actual reviewed image receipts -> group split and immutable snapshot."""
import sqlite3
import pytest
from PIL import Image

from backend.studio.db import transaction
from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for
from backend.studio.mock_intake import MockIntake
from backend.studio.mock_outbox import MockOutbox
from backend.studio.mock_review import MockReview
from backend.studio.mock_dataset import MockDatasetRegistry
from backend.studio.project_taxonomy import TaxonomyCache, fixture_snapshot
from backend.studio.service import Studio
from backend.studio.source_local import register
from backend.studio.source_groups import group_for

REVIEWER = "reviewer-plants"

def submit(studio,authority,session,path,approved=True):
    root = studio.import_file(path)
    cache = TaxonomyCache(studio,session,authority)
    descriptor,raw = fixture_snapshot(session)
    cache.store(descriptor,raw)
    studio.bind_project_taxonomy(cache,descriptor,root["id"],["PL-LEAF"])
    draft = studio.save(root["id"],0,[{"id":"spot","categoryId":"PL-DAMAGE",
                    "points":[[5,5],[20,5],[20,20],[5,20]]}])
    asset = studio.approve_mock(root["id"],draft["revision"])
    source = register(studio,session,authority,root["id"],confirmed=True)
    authority.change_lease(session,source.task_id,0,"claim")
    outbox = MockOutbox(studio,session,authority)
    job = outbox.stage(root["id"],asset["revision"])
    receipt = outbox.send(job["id"])
    if approved:
        MockReview(authority).decide(REVIEWER,session.user_id,job["id"],receipt["receiptId"],"APPROVED","")
    return (session.user_id,job["id"]),group_for(authority,session,source)

def test_registry_split_snapshot_and_train_guard(tmp_path):
    authority = MockCatalog(tmp_path/"authority")
    session = MockSession("annotator-a","plants")
    registry = MockDatasetRegistry(authority)
    selections,groups = [],[]
    with Studio(workspace_for(authority.root,session)) as studio:
        MockIntake(studio,session,authority)
        for i in range(4):
            path = tmp_path/f"img{i}.png"
            Image.new("RGB",(64,64),(i*50,100,200)).save(path)
            ref,group = submit(studio,authority,session,path,approved=i<3)
            selections.append(ref); groups.append(group)
    splits = dict(zip(groups[:3],("TRAIN","VAL","TEST")))
    with pytest.raises(ValueError,match="Independent approval"):
        registry.create(REVIEWER,"dataset",0,selections,{**splits,groups[3]:"TRAIN"})
    with pytest.raises(ValueError,match="UNASSIGNED"):
        registry.create(REVIEWER,"dataset",0,selections[:3],{groups[0]:"TRAIN"})
    one = registry.create(REVIEWER,"dataset",0,selections[:3],splits)
    assert one["manifest"]["groupCounts"] == {"TRAIN":1,"VAL":1,"TEST":1}
    from backend.studio.cv2d_dataset_contract import validate_snapshot_inventory
    assert validate_snapshot_inventory(one["manifest"])=={"TRAIN":1,"VAL":1,"TEST":1}
    assert one["manifest"]["qualification"] == "PREPARATION_ONLY"
    assert one["manifest"]["trainingEligible"] is False
    assert registry.require_train_parent(REVIEWER,"dataset",1,*selections[0])["split"] == "TRAIN"
    for selection in selections[1:3]:
        with pytest.raises(ValueError,match="TRAIN"):
            registry.require_train_parent(REVIEWER,"dataset",1,*selection)
    with pytest.raises(ValueError,match="version conflict"):
        registry.create(REVIEWER,"dataset",0,selections[:3],splits)
    with pytest.raises(ValueError,match="split conflict"):
        registry.create(REVIEWER,"dataset",1,selections[:3],{**splits,groups[0]:"TEST"})
    two = registry.create(REVIEWER,"dataset",1,selections[:3],splits)
    assert two["manifest"]["version"] == 2
    assert registry.get(REVIEWER,"dataset",1) == one
    with pytest.raises(ValueError,match="Stale"):
        registry.require_train_parent(REVIEWER,"dataset",1,*selections[0])
    with pytest.raises(ValueError):
        registry.get("reviewer-industrial","dataset",1)
    with pytest.raises(sqlite3.IntegrityError,match="Immutable"):
        with transaction(authority.db,write=True) as db:
            db.execute("UPDATE mock_dataset_versions SET manifest_sha='x'")
    # Simulate historical registry creation before the INSERT guard existed.
    tables=("mock_dataset_versions","mock_dataset_group_splits","mock_dataset_image_splits")
    with transaction(authority.db,write=True) as db:
        for table in tables:
            db.execute(f"DROP TRIGGER {table}_no_replace")
    registry=MockDatasetRegistry(authority)
    with transaction(authority.db) as db:
        before={table:[tuple(r) for r in db.execute(f"SELECT rowid,* FROM {table} ORDER BY rowid")] for table in tables}
    for table in tables:
        with pytest.raises(sqlite3.IntegrityError,match="Immutable"):
            with transaction(authority.db,write=True) as db:
                db.execute("PRAGMA recursive_triggers=OFF")
                db.execute(f"INSERT OR REPLACE INTO {table} SELECT * FROM {table}")
    with transaction(authority.db) as db:
        assert {table:[tuple(r) for r in db.execute(f"SELECT rowid,* FROM {table} ORDER BY rowid")] for table in tables}==before
    assert registry.get(REVIEWER,"dataset",1)==one
    assert registry.get(REVIEWER,"dataset",2)==two
    three=registry.create(REVIEWER,"dataset",2,selections[:3],splits)
    assert three["manifest"]["version"]==3

def test_identical_pixels_different_raw_groups_cannot_cross_splits(tmp_path):
    from PIL.PngImagePlugin import PngInfo
    authority = MockCatalog(tmp_path/"authority")
    session = MockSession("annotator-a","plants")
    refs,groups = [],[]
    with Studio(workspace_for(authority.root,session)) as studio:
        MockIntake(studio,session,authority)
        for i in range(2):
            path = tmp_path/f"img{i}.png"
            meta = PngInfo(); meta.add_text("fixture",str(i))
            Image.new("RGB",(64,64),(100,100,200)).save(path,pnginfo=meta)
            ref,group = submit(studio,authority,session,path)
            refs.append(ref); groups.append(group)
    assert groups[0] != groups[1]
    registry = MockDatasetRegistry(authority)
    with pytest.raises(ValueError,match="Identical canonical"):
        registry.create(REVIEWER,"dataset",0,refs,{groups[0]:"TRAIN",groups[1]:"TEST"})
    one = registry.create(REVIEWER,"dataset",0,refs,{g:"TRAIN" for g in groups})
    assert one["manifest"]["qualification"] == "PREPARATION_ONLY"
    assert one["manifest"]["groupCounts"]["VAL"] == 0


def test_new_snapshot_rejects_project_image_id_collision_across_users(tmp_path,monkeypatch):
    # Force a UUID collision only at the Studio asset generator. Two real
    # user workspaces, submissions and reviewer decisions remain independent.
    import uuid
    from types import SimpleNamespace
    import backend.studio.service as service
    authority=MockCatalog(tmp_path/"authority")
    forced=uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
    monkeypatch.setattr(service,"uuid",SimpleNamespace(uuid4=lambda:forced))
    refs=[];groups=[]
    for i,user in enumerate(("annotator-a","annotator-b")):
        session=MockSession(user,"plants")
        path=tmp_path/f"collision{i}.png"
        Image.new("RGB",(64,64),(i*100,100,200)).save(path)
        with Studio(workspace_for(authority.root,session)) as studio:
            MockIntake(studio,session,authority)
            ref,group=submit(studio,authority,session,path)
            refs.append(ref);groups.append(group)
    registry=MockDatasetRegistry(authority)
    old=registry.create(REVIEWER,"collision",0,refs[:1],{groups[0]:"TRAIN"})
    with pytest.raises(ValueError,match="imageId collision"):
        registry.create(REVIEWER,"collision",1,refs,{g:"TRAIN" for g in groups})
    assert registry.get(REVIEWER,"collision",1)==old
    with pytest.raises(ValueError,match="unavailable"):
        registry.get(REVIEWER,"collision",2)
