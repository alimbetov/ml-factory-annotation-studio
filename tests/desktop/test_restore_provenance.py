import hashlib
import json
import sqlite3
import numpy as np
import pytest
from backend.studio.service import Studio
from backend.studio.segmentation import Proposal
from backend.studio.geometry import mask_from_array
from backend.studio.mask_postprocessing import propose
from backend.studio.workspace_restore import restore_workspace
from backend.studio.ai_provenance import encoded


def backup_with_events(tmp_path):
    pytest.importorskip("cv2")
    backup=tmp_path/"backup.sqlite3"
    with Studio(tmp_path/"work") as studio:
        identity,_=studio.segmentation_input("demo-image")
        w,h=identity.width,identity.height
        a=np.zeros((h,w),dtype=np.uint8)
        a[10:40,10:40]=1;a[50,50]=1
        prediction=Proposal.from_mask(identity,"class-1",a,"TEST_ONLY","test",.8)
        accepted=studio.accept_proposal(prediction)
        source=accepted["objects"][0]
        changed,_=propose(a,"REMOVE_SMALL",1)
        obj=dict(source,maskRle=mask_from_array(changed,w,h))
        event={"operation":"REMOVE_SMALL","parameters":{"value":1},"sourceId":source["id"],"outputs":[obj]}
        studio.save(identity.asset_id,1,[obj],mask_operation=event)
        ai=studio.ai_provenance(identity.asset_id,2)
        mask=studio.mask_operation_evidence(identity.asset_id,2)
        studio.backup_workspace(backup)
    return backup,ai,mask


def digest_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_restore_both_provenance_sidecars(tmp_path):
    backup,ai,mask=backup_with_events(tmp_path)
    dest=tmp_path/"restored"
    restore_workspace(backup,dest,digest_file(backup))
    with Studio(dest) as studio:
        assert studio.ai_provenance("demo-image",2)==ai
        assert studio.mask_operation_evidence("demo-image",2)==mask


@pytest.mark.parametrize("kind",["mask_checksum","mask_rehashed_geometry","ai_rehashed_identity","revision_geometry"])
def test_restore_rejects_provenance_tamper_even_with_correct_backup_sha(tmp_path,kind):
    backup,_,_=backup_with_events(tmp_path)
    with sqlite3.connect(backup) as db:
        if kind=="revision_geometry":
            db.execute("UPDATE annotation_revisions SET objects_json='[]' WHERE asset_id='demo-image' AND revision=2")
        else:
            table="ai_acceptance_events" if kind.startswith("ai_") else "mask_operation_events"
            db.execute(f"DROP TRIGGER {table}_no_update")
            raw=db.execute(f"SELECT evidence_json FROM {table}").fetchone()[0]
            event=json.loads(raw)
            if kind=="mask_checksum":
                db.execute(f"UPDATE {table} SET evidence_sha=?",("0"*64,))
            else:
                if kind=="mask_rehashed_geometry":event["outputs"][0]["sha256"]="0"*64
                else:event["canonicalSha256"]="0"*64
                raw=encoded(event)
                db.execute(f"UPDATE {table} SET evidence_json=?,evidence_sha=?",(raw.decode("utf-8"),hashlib.sha256(raw).hexdigest()))
    with pytest.raises(ValueError,match="Restore provenance"):
        restore_workspace(backup,tmp_path/"restore",digest_file(backup))
    assert not (tmp_path/"restore").exists()
