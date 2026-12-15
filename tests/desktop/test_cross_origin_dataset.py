"""Cross-user/server-local group and split qualification using actual accepted packages."""
import pytest
from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for
from backend.studio.mock_intake import MockIntake
from backend.studio.mock_outbox import MockOutbox
from backend.studio.mock_review import MockReview
from backend.studio.mock_dataset import MockDatasetRegistry
from backend.studio.mock_dataset_export import build
from backend.studio.mock_submission import validate
from backend.studio.service import Studio
from test_prepared_submission import setup_prepared, archive_bytes
from test_mock_dataset import submit, REVIEWER

def test_same_server_and_local_raw_across_users(tmp_path):
    authority = MockCatalog(tmp_path/"authority")
    a = MockSession("annotator-a","plants")
    b = MockSession("annotator-b","plants")
    path = tmp_path/"same-raw.png"
    with Studio(workspace_for(authority.root,a)) as studio:
        _,asset,source = setup_prepared(studio,authority,a,1)
        path.write_bytes(authority.download(a,source))
        outbox = MockOutbox(studio,a,authority)
        job = outbox.stage(asset["id"],asset["revision"])
        info = validate(archive_bytes(studio,job),a,authority)
        receipt = outbox.send(job["id"])
        MockReview(authority).decide(REVIEWER,a.user_id,job["id"],receipt["receiptId"],"APPROVED","")
        ref_a = (a.user_id,job["id"])
    with Studio(workspace_for(authority.root,b)) as studio:
        MockIntake(studio,b,authority)
        ref_b,group = submit(studio,authority,b,path)
    assert info["groupId"] == group
    registry = MockDatasetRegistry(authority)
    one = registry.create(REVIEWER,"cross-origin",0,[ref_a],{group:"TRAIN"})
    with pytest.raises(ValueError,match="split conflict"):
        registry.create(REVIEWER,"cross-origin",1,[ref_b],{group:"TEST"})
    two = registry.create(REVIEWER,"cross-origin",1,[ref_a,ref_b],{group:"TRAIN"})
    assert registry.get(REVIEWER,"cross-origin",1) == one
    assert two["manifest"]["groupCounts"] == {"TRAIN":1,"VAL":0,"TEST":0}
    from backend.studio.cv2d_dataset_contract import validate_snapshot_inventory
    assert validate_snapshot_inventory(two["manifest"])=={"TRAIN":1,"VAL":0,"TEST":0}
    assert {i["sourceOrigin"] for i in two["manifest"]["items"]} == {"SERVER_IMAGE","LOCAL_IMAGE"}
    assert len({i["sourceSha256"] for i in two["manifest"]["items"]}) == 1
    assert build(registry,REVIEWER,"cross-origin",2).startswith(b"PK")
