"""No mock model inference claim: test proposal handoff and stale revision rejection."""
import numpy as np
import pytest
from backend.studio.service import Studio, ConflictError
from backend.studio.segmentation import ImageIdentity, Prompts, Proposal
from backend.studio.sam_cpu import verify_checkpoint


def test_proposal_atomic_accept_and_replay_rejection(tmp_path):
    with Studio(tmp_path/"workspace") as studio:
        image,png=studio.segmentation_input("demo-image")
        mask=np.zeros((image.height,image.width),dtype=np.uint8)
        mask[1:12,2:15]=1
        mask[5:8,6:10]=0
        proposal=Proposal.from_mask(image,"class-1",mask,"TEST_ONLY","test",0.8)
        assert studio.get_asset(image.asset_id)["revision"]==0
        result=studio.accept_proposal(proposal)
        assert result["status"]=="DRAFT" and result["revision"]==1
        assert result["objects"]==[proposal.object()]
        with pytest.raises(ConflictError):
            studio.accept_proposal(proposal)
        stale=ImageIdentity(image.asset_id,"0"*64,1,image.width,image.height)
        wrong=Proposal.from_mask(stale,"class-1",mask,"TEST_ONLY","test",0.8)
        with pytest.raises(ConflictError,match="changed"):
            studio.accept_proposal(wrong)
        assert studio.get_asset(image.asset_id)["revision"]==1


def test_prompt_and_checkpoint_fail_closed(tmp_path):
    image=ImageIdentity("a","a"*64,0,100,80)
    coords,labels,box=Prompts(((3,4,1),(8,9,0)),(0,0,10,20)).arrays(image)
    assert coords.tolist()==[[3,4],[8,9]] and labels.tolist()==[1,0]
    for prompt in (Prompts(),Prompts(((100,4,1),)),Prompts(box=(0,0,101,20))):
        with pytest.raises(ValueError):
            prompt.arrays(image)
    path=tmp_path/"bad.pt"
    with pytest.raises(ValueError,match="Missing"):
        verify_checkpoint(path,"tiny")
    path.write_bytes(b"not trusted")
    with pytest.raises(ValueError,match="SHA-256"):
        verify_checkpoint(path,"tiny")


def test_ai_acceptance_evidence_survives_edits_approval_and_reopen(tmp_path):
    import sqlite3
    from backend.studio.db import transaction
    from backend.studio.geometry import mask_from_array
    workspace=tmp_path/"workspace"
    with Studio(workspace) as studio:
        image,_=studio.segmentation_input("demo-image")
        mask=np.zeros((image.height,image.width),dtype=np.uint8)
        mask[10:30,10:30]=1
        proposal=Proposal.from_mask(image,"class-1",mask,"TEST_ONLY","test",.8)
        prompts=Prompts(((15,15,1),))
        assert studio.ai_provenance(image.asset_id,0)==[]
        with pytest.raises(ValueError):
            studio.accept_proposal(proposal,prompts=Prompts(((image.width,0,1),)))
        assert studio.get_asset(image.asset_id)["revision"]==0
        draft=studio.accept_proposal(proposal,prompts=prompts)
        accepted=studio.ai_provenance(image.asset_id,1)[0]
        assert accepted["humanAccepted"] and accepted["engine"]=="TEST_ONLY"
        assert accepted["prompts"]=={"points":[[15,15,1]],"box":None}
        assert accepted["matchesAcceptedObject"] and accepted["presentInRevision"]
        obj=draft["objects"][0]
        mask[30,20]=1
        obj["maskRle"]=mask_from_array(mask,image.width,image.height)
        edited=studio.save(image.asset_id,1,[obj])
        approved=studio.approve_mock(image.asset_id,edited["revision"])
        assert approved["revision"]==3
        current=studio.ai_provenance(image.asset_id,3)[0]
        assert current["presentInRevision"] and not current["matchesAcceptedObject"]
        assert current["acceptedObjectSha256"]==accepted["acceptedObjectSha256"]
        assert studio.ai_provenance(image.asset_id,1)[0]==accepted
        with pytest.raises(sqlite3.IntegrityError,match="Immutable"):
            with transaction(studio.db_path,write=True) as db:
                db.execute("UPDATE ai_acceptance_events SET evidence_sha='changed'")
    with Studio(workspace) as studio:
        assert studio.ai_provenance(image.asset_id,3)[0]==current
        deleted=studio.save(image.asset_id,3,[])
        assert not studio.ai_provenance(image.asset_id,deleted["revision"])[0]["presentInRevision"]
        assert studio.ai_provenance(image.asset_id,1)[0]==accepted
