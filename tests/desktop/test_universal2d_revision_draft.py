"""Actual workspace DRAFT persistence, no approval or submission shortcuts."""
import sqlite3
import pytest
from PIL import Image
from backend.studio.db import transaction
from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
from backend.studio.mock_intake import MockIntake
from backend.studio.project_taxonomy import TaxonomyAuthority,TaxonomyCache
from backend.studio.service import Studio
from backend.studio.source_local import register
from backend.studio.cv2d_task_policy import build_policy
from backend.studio.training_class_mapping import digest
from backend.studio.cv2d_revision_draft import save_task_draft,read_current_task_draft


def setup(tmp_path,studio,session,authority):
    MockIntake(studio,session,authority)
    d,t=TaxonomyAuthority(authority).current(session)
    cache=TaxonomyCache(studio,session,authority)
    cache.store(d,t)
    path=tmp_path/"root.png"
    Image.new("RGB",(64,48),(10,20,30)).save(path)
    root=studio.import_file(path)
    studio.bind_project_taxonomy(cache,d,root["id"],["PL-LEAF"])
    register(studio,session,authority,root["id"],confirmed=True)
    draft=studio.save(root["id"],0,[])
    p=build_policy(d,t,"CLASSIFICATION",domain="material",classification_mode="MULTI_LABEL",
                   guideline_version="1",guideline_text="Confirm leaf material.")
    claim=(p,digest(p),{"classStates":{"001001000":"POSITIVE"},"domainComplete":True})
    return root["id"],draft,claim


def test_real_classification_only_draft_reopen_supersession(tmp_path):
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    workspace=workspace_for(authority.root,session)
    with Studio(workspace) as studio:
        identifier,draft,claim=setup(tmp_path,studio,session,authority)
        saved=save_task_draft(studio,session,authority,identifier,draft["revision"],[claim])
        rev=saved["asset"]["revision"]
        assert saved["asset"]["status"]=="DRAFT" and saved["asset"]["imageDisposition"]=="UNLABELED"
        assert saved["asset"]["objects"]==[]
        assert saved["results"][claim[1]]["geometryStatus"]=="NOT_APPLICABLE"
        assert saved["results"][claim[1]]["status"]=="CANDIDATE_READY"
        assert saved["policyAuthority"]=="UNAPPROVED_DRAFT"
        assert not saved["reviewVerified"] and not saved["trainingEligible"]
        with pytest.raises(ValueError):
            studio.approve_mock(identifier,rev)
        with pytest.raises(sqlite3.IntegrityError,match="Immutable"):
            with transaction(studio.db_path,write=True) as db:
                db.execute("UPDATE cv2d_revision_drafts SET evidence_sha='wrong'")
    with Studio(workspace) as studio:
        assert read_current_task_draft(studio,session,authority,identifier,rev)==saved
        new=studio.save(identifier,rev,[])
        with pytest.raises(Exception):
            read_current_task_draft(studio,session,authority,identifier,rev)
        with pytest.raises(ValueError,match="MISSING"):
            read_current_task_draft(studio,session,authority,identifier,new["revision"])
        with transaction(studio.db_path) as db:
            assert db.execute("SELECT COUNT(*) FROM cv2d_revision_drafts").fetchone()[0]==1


def test_draft_validation_rollback_and_actual_image_bytes(tmp_path):
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,claim=setup(tmp_path,studio,session,authority)
        p,sha,_=claim
        with pytest.raises(ValueError):
            save_task_draft(studio,session,authority,identifier,draft["revision"],
                [(p,sha,{"classStates":{"001001000":"NEGATIVE"},"domainComplete":True})])
        assert studio.get_asset(identifier)["revision"]==draft["revision"]
        with transaction(studio.db_path,write=True) as db:
            db.execute("UPDATE assets SET canonical_blob=? WHERE id=?",(b"tampered",identifier))
        with pytest.raises(ValueError,match="CANONICAL_BYTES"):
            save_task_draft(studio,session,authority,identifier,draft["revision"],[claim])
        assert studio.get_asset(identifier)["revision"]==draft["revision"]
