import pytest
from backend.studio.cv2d_dataset_recipe import recipe,allocate

def row(group,image,*,train=True,labels=None,source=None):
    return {"item":{"groupId":group,"imageSha256":image,"sourceSha256":source or group},
            "strata":labels or {"class:a":1},"trainAllowed":train}

def test_collection_does_not_apply_split_locks():
    rows=[row("a","i",train=False)]
    assert allocate(rows,recipe(),{"a":"TEST"})=={"a":"TRAIN"}

def test_deterministic_groups_duplicates_and_locks():
    rows=[row("a","same"),row("b","same"),row("c","c"),row("d","d"),row("e","e")]
    r=recipe(60,20,20,42)
    result=allocate(rows,r,{"a":"TEST"})
    assert result==allocate(rows[::-1],r,{"a":"TEST"})
    assert result["a"]==result["b"]=="TEST"
    with pytest.raises(ValueError,match="CONFLICT"):allocate(rows,r,{"a":"TEST","b":"TRAIN"})

def test_anomaly_never_fits_training():
    rows=[row("a","a",train=False),row("b","b"),row("c","c")]
    r=recipe(60,20,20)
    assert allocate(rows,r)["a"]!="TRAIN"
    with pytest.raises(ValueError,match="NO_ALLOWED_SPLIT"):allocate(rows,r,{"a":"TRAIN"})

def test_invalid_recipe():
    for args in ((70,15,10),(True,50,49),(0,50,50),(70,15,15,-1)):
        with pytest.raises(ValueError):recipe(*args)

def test_actual_reviewed_pool_freeze_and_legacy_export_block(tmp_path):
    from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
    from backend.studio.service import Studio
    from backend.studio.cv2d_policy_authority import publish
    from backend.studio.mock_outbox import MockOutbox
    from backend.studio.mock_review import MockReview
    from backend.studio.mock_dataset import MockDatasetRegistry
    from backend.studio.training_class_mapping import digest
    from backend.studio.db import transaction
    from test_universal2d_submission import make
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,rev,p,admin=make(tmp_path,studio,session,authority)
        publish(authority,admin,p)
        out=MockOutbox(studio,session,authority);job=out.stage_cv2d(identifier,rev);receipt=out.send(job["id"])
        reg=MockDatasetRegistry(authority)
        reviewer="reviewer-plants"
        assert reg.preview_recipe(reviewer,"recipe",recipe(),digest(p))["poolCount"]==0
        review=MockReview(authority);review.claim(reviewer,session.user_id,job["id"],receipt["receiptId"],cv2d=True)
        review.decide(reviewer,session.user_id,job["id"],receipt["receiptId"],"APPROVED","",cv2d=True)
        pool=reg.preview_recipe(reviewer,"recipe",recipe(),digest(p))
        assert pool["poolCount"]==1 and pool["counts"]["TRAIN"]==1
        with transaction(authority.db) as db:
            assert db.execute("SELECT count(*) FROM mock_dataset_group_splits").fetchone()[0]==0
        with pytest.raises(ValueError,match="COLLECTION"):reg.freeze_recipe(reviewer,"recipe",recipe(),digest(p),pool["planSha256"])
        value=recipe(70,15,15)
        plan=reg.preview_recipe(reviewer,"recipe",value,digest(p))
        assert plan["warnings"]
        with pytest.raises(ValueError,match="STALE_PREVIEW"):reg.freeze_recipe(reviewer,"recipe",value,digest(p),"0"*64)
        with pytest.raises(ValueError,match="EMPTY_SPLIT"):reg.freeze_recipe(reviewer,"recipe",value,digest(p),plan["planSha256"])
