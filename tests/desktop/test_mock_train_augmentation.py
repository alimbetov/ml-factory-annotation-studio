"""TRAIN-only authority-generated five-transform candidate batch, review and replay."""
import pytest
from PIL import Image
from backend.studio.db import transaction
from backend.studio.geometry import OPERATIONS
from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for
from backend.studio.mock_intake import MockIntake
from backend.studio.mock_dataset import MockDatasetRegistry
from backend.studio.mock_train_augmentation import MockTrainAugmentation
from backend.studio.mock_submission import strict_json
from backend.studio.service import Studio
from test_mock_dataset import submit, REVIEWER

def test_train_only_batch_and_review(tmp_path):
    authority = MockCatalog(tmp_path/"authority")
    session = MockSession("annotator-a","plants")
    refs,groups = [],[]
    with Studio(workspace_for(authority.root,session)) as studio:
        MockIntake(studio,session,authority)
        for i in range(3):
            path = tmp_path/f"img{i}.png"
            im = Image.new("RGB",(64,64),(i*50,100,200))
            im.putpixel((5,5),(255,0,0))
            im.save(path)
            ref,group = submit(studio,authority,session,path)
            refs.append(ref); groups.append(group)
    registry = MockDatasetRegistry(authority)
    registry.create(REVIEWER,"dataset",0,refs,dict(zip(groups,("TRAIN","VAL","TEST"))))
    engine = MockTrainAugmentation(authority)
    ops = list(OPERATIONS)
    for ref in refs[1:]:
        with pytest.raises(ValueError,match="TRAIN"):
            engine.submit_batch(session,"dataset",1,ref[1],ops)
    with pytest.raises(ValueError):
        engine.submit_batch(session,"dataset",1,refs[0][1],["HFLIP","HFLIP"])
    batch = engine.submit_batch(session,"dataset",1,refs[0][1],ops)
    assert len(batch) == 5
    assert all(x["reviewStatus"] == "PENDING_REVIEW" for x in batch)
    assert engine.submit_batch(session,"dataset",1,refs[0][1],ops) == batch
    with transaction(authority.db) as db:
        assert db.execute("SELECT count(*) FROM mock_train_candidates").fetchone()[0] == 5
        assert db.execute("SELECT count(*) FROM mock_train_candidate_reviews").fetchone()[0] == 0
    for candidate in batch:
        row,_,_ = engine.preview(REVIEWER,candidate["candidateId"])
        meta = strict_json(row["metadata"])
        assert meta["groupId"] == groups[0] and meta["split"] == "TRAIN"
        assert meta["annotation"]["reviewStatus"] == "SUBMITTED"
        assert engine.decide(REVIEWER,candidate["candidateId"],candidate["metadataSha256"],"APPROVED")["decision"] == "APPROVED"
    with pytest.raises(ValueError):
        engine.preview("reviewer-industrial",batch[0]["candidateId"])
    registry.create(REVIEWER,"dataset",1,refs,dict(zip(groups,("TRAIN","VAL","TEST"))))
    with pytest.raises(ValueError,match="Stale"):
        engine.submit_batch(session,"dataset",1,refs[0][1],ops)
    with pytest.raises(ValueError,match="Stale"):
        engine.preview(REVIEWER,batch[0]["candidateId"])
