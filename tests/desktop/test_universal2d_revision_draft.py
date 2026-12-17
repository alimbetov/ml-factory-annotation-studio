"""Actual workspace DRAFT persistence, no approval or submission shortcuts."""
import sqlite3
import pytest
from PIL import Image
from backend.studio.db import transaction
from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
from backend.studio.mock_intake import MockIntake
from backend.studio.project_taxonomy import TaxonomyAuthority,TaxonomyCache
from backend.studio.service import Studio,ConflictError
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
        with pytest.raises(ConflictError):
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


def test_positive_geometry_evidence_cannot_be_silently_approved_by_legacy(tmp_path):
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,claim=setup(tmp_path,studio,session,authority)
        obj={"id":"object1","categoryId":"PL-DAMAGE","points":[[1,1],[12,1],[12,12],[1,12]]}
        draft=studio.save(identifier,draft["revision"],[obj])
        saved=save_task_draft(studio,session,authority,identifier,draft["revision"],[claim])
        rev=saved["asset"]["revision"]
        assert saved["asset"]["imageDisposition"]=="ANNOTATED"
        with pytest.raises(ValueError,match="CV2D_SUBMISSION_CONTRACT_REQUIRED"):
            studio.approve_mock(identifier,rev)
        assert studio.get_asset(identifier)["revision"]==rev
        assert read_current_task_draft(studio,session,authority,identifier,rev)==saved
        # Unrelated explicit legacy revisions remain supported.
        legacy=studio.save(identifier,rev,[obj])
        assert studio.approve_mock(identifier,legacy["revision"])["status"]=="APPROVED"


def test_replace_and_delete_immutable_on_reopen(tmp_path):
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    workspace=workspace_for(authority.root,session)
    with Studio(workspace) as studio:
        identifier,draft,claim=setup(tmp_path,studio,session,authority)
        saved=save_task_draft(studio,session,authority,identifier,draft["revision"],[claim])
        rev=saved["asset"]["revision"]
        # Simulate a workspace created before the replacement trigger existed.
        with transaction(studio.db_path,write=True) as db:
            db.execute("DROP TRIGGER cv2d_revision_drafts_no_replace")
    with Studio(workspace) as studio:
        for sql in ("INSERT OR REPLACE INTO cv2d_revision_drafts SELECT * FROM cv2d_revision_drafts",
                    "DELETE FROM cv2d_revision_drafts",
                    "UPDATE cv2d_revision_drafts SET evidence_sha='changed'"):
            with pytest.raises(sqlite3.IntegrityError,match="Immutable"):
                with transaction(studio.db_path,write=True) as db:
                    db.execute("PRAGMA recursive_triggers=OFF")
                    db.execute(sql)
        assert read_current_task_draft(studio,session,authority,identifier,rev)==saved


def test_one_decode_and_foreign_scope_and_strict_revision(tmp_path,monkeypatch):
    import backend.studio.cv2d_revision_draft as module
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,claim=setup(tmp_path,studio,session,authority)
        calls=[]
        old=module.import_image
        def counted(data):
            calls.append(1)
            return old(data)
        monkeypatch.setattr(module,"import_image",counted)
        for invalid in (True,0,1.0):
            with pytest.raises(ValueError,match="REVISION_NUMBER"):
                save_task_draft(studio,session,authority,identifier,invalid,[claim])
        with pytest.raises(ValueError,match="FOREIGN_WORKSPACE"):
            save_task_draft(studio,MockSession("annotator-b","plants"),authority,identifier,
                            draft["revision"],[claim])
        assert calls==[]
        saved=save_task_draft(studio,session,authority,identifier,draft["revision"],[claim])
        assert calls==[1]
        assert read_current_task_draft(studio,session,authority,identifier,saved["asset"]["revision"])==saved
        assert calls==[1,1]


def test_source_format_mismatch_rolls_back(tmp_path):
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,claim=setup(tmp_path,studio,session,authority)
        with transaction(studio.db_path,write=True) as db:
            db.execute("UPDATE assets SET source_format='JPEG' WHERE id=?",(identifier,))
        with pytest.raises(ValueError,match="SOURCE_FORMAT_MISMATCH"):
            save_task_draft(studio,session,authority,identifier,draft["revision"],[claim])
        assert studio.get_asset(identifier)["revision"]==draft["revision"]


def _backup_cv2d_draft(tmp_path, *, superseded=False):
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    backup=tmp_path/"cv2d-backup.sqlite3"
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,claim=setup(tmp_path,studio,session,authority)
        saved=save_task_draft(studio,session,authority,identifier,draft["revision"],[claim])
        revision=saved["asset"]["revision"]
        if superseded:
            studio.save(identifier,revision,[])
        with transaction(studio.db_path) as db:
            row=tuple(db.execute("SELECT * FROM cv2d_revision_drafts WHERE asset_id=? AND revision=?",
                                 (identifier,revision)).fetchone())
        studio.backup_workspace(backup)
    return backup,row


@pytest.mark.parametrize("superseded",[False,True])
def test_restore_cv2d_draft_blobs_preserves_exact_historical_bytes(tmp_path,superseded):
    from backend.studio.workspace_restore import restore_workspace
    from contextlib import closing
    backup,expected=_backup_cv2d_draft(tmp_path,superseded=superseded)
    before=digest(backup.read_bytes())
    destination=tmp_path/"restored"
    result=restore_workspace(backup,destination,before)
    assert result["status"]=="SQLITE_RESTORED_FILES_NOT_RESTORED"
    assert result["sharedAuthorityRestored"] is False
    assert result["remoteReceiptRevalidationRequired"] is True
    assert digest(backup.read_bytes())==before
    with Studio(destination) as studio:
        with transaction(studio.db_path) as db:
            assert tuple(db.execute("SELECT * FROM cv2d_revision_drafts").fetchone())==expected
    # All three existing BLOB roles participate in the verified count.
    with closing(sqlite3.connect(backup)) as db:
        tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        roles=[("assets","canonical_blob"),("assets","source_blob"),
               ("video_sources","source_blob"),("video_frames","frame_blob"),
               ("project_taxonomy_snapshots","payload"),("semantic_outbox","archive"),
               ("cv2d_revision_drafts","evidence"),("cv2d_revision_drafts","policies"),
               ("cv2d_revision_drafts","provenance")]
        sizes=[db.execute(f"SELECT count({column}), COALESCE(sum(length({column})),0) FROM {table}").fetchone()
               for table,column in roles if table in tables]
    assert result["verifiedBlobCount"]==sum(x[0] for x in sizes)
    assert result["verifiedBlobBytes"]==sum(x[1] for x in sizes)


@pytest.mark.parametrize("column",["evidence","policies","provenance"])
@pytest.mark.parametrize("mutation",["bytes","digest","text","empty"])
def test_restore_cv2d_draft_blobs_reject_corruption_before_publication(tmp_path,column,mutation):
    from backend.studio.workspace_restore import restore_workspace
    from contextlib import closing
    backup,_=_backup_cv2d_draft(tmp_path)
    with closing(sqlite3.connect(backup)) as db:
        db.execute("DROP TRIGGER cv2d_revision_drafts_no_update")
        raw=db.execute(f"SELECT {column} FROM cv2d_revision_drafts").fetchone()[0]
        if mutation=="bytes":
            db.execute(f"UPDATE cv2d_revision_drafts SET {column}=?",(raw+b" ",))
        elif mutation=="digest":
            db.execute(f"UPDATE cv2d_revision_drafts SET {column}_sha=?",("0"*64,))
        elif mutation=="text":
            db.execute(f"UPDATE cv2d_revision_drafts SET {column}=?",(raw.decode("utf-8"),))
        else:
            db.execute(f"UPDATE cv2d_revision_drafts SET {column}=?,{column}_sha=?",(b"",digest(b"")))
        db.commit()
    before=digest(backup.read_bytes())
    destination=tmp_path/"restored"
    with pytest.raises(ValueError,match="Backup BLOB checksum mismatch|Invalid CV2D draft BLOB descriptor"):
        restore_workspace(backup,destination,before)
    assert not destination.exists()
    assert digest(backup.read_bytes())==before


@pytest.mark.parametrize("column",["evidence","policies"])
def test_restore_cv2d_draft_blobs_reject_oversize_even_with_matching_digest(tmp_path,column):
    from backend.studio.workspace_restore import restore_workspace
    from backend.studio.cv2d_task_policy import MAX_SET_BYTES
    from contextlib import closing
    backup,_=_backup_cv2d_draft(tmp_path)
    raw=b"x"*(MAX_SET_BYTES+1)
    with closing(sqlite3.connect(backup)) as db:
        db.execute("DROP TRIGGER cv2d_revision_drafts_no_update")
        db.execute(f"UPDATE cv2d_revision_drafts SET {column}=?,{column}_sha=?",(raw,digest(raw)))
        db.commit()
    before=digest(backup.read_bytes())
    destination=tmp_path/"restored"
    with pytest.raises(ValueError,match="CV2D draft BLOB size limit"):
        restore_workspace(backup,destination,before)
    assert not destination.exists()
    assert digest(backup.read_bytes())==before

@pytest.mark.parametrize("mutation",["create","edit","reclassify","delete"])
def test_semantic_coverage_requires_fresh_evidence_after_geometry_mutation(tmp_path,mutation):
    import copy
    from backend.studio import cv2d_submission as wire
    from backend.studio.cv2d_policy_authority import publish
    from backend.studio.project_taxonomy import TAXONOMY_ADMINS
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    workspace=workspace_for(authority.root,session)
    with Studio(workspace) as studio:
        identifier,draft,_=setup(tmp_path,studio,session,authority)
        obj={"id":"object1","categoryId":"PL-DAMAGE","points":[[1,1],[12,1],[12,12],[1,12]]}
        draft=studio.save(identifier,draft["revision"],[obj])
        descriptor,taxonomy=TaxonomyAuthority(authority).current(session)
        policy=build_policy(descriptor,taxonomy,"SEMANTIC_SEGMENTATION",domain="coverage",
                            guideline_version="1",guideline_text="Review all pixels.")
        admin=next(k for k,v in TAXONOMY_ADMINS.items() if v==session.project_id)
        sha=publish(authority,admin,policy)
        claims=[(policy,sha,{"pixelCoverage":"WHOLE_DOMAIN"})]
        saved=save_task_draft(studio,session,authority,identifier,draft["revision"],claims)
        revision=saved["asset"]["revision"]
        assert saved["results"][sha]["status"]=="CANDIDATE_READY"
        assert saved["results"][sha]["details"]["ignorePixels"]==0
        assert saved["results"][sha]["details"]["backgroundPixels"]>0
        assert read_current_task_draft(studio,session,authority,identifier,revision)==saved
        with transaction(studio.db_path) as db:
            historical=tuple(db.execute("SELECT * FROM cv2d_revision_drafts WHERE asset_id=? AND revision=?",
                                        (identifier,revision)).fetchone())
        changed=copy.deepcopy(saved["asset"]["objects"])
        if mutation=="create":
            changed.append({"id":"object2","categoryId":"PL-DAMAGE","points":[[20,20],[24,20],[24,24],[20,24]]})
        elif mutation=="edit":
            changed[0]["points"]=[[2,2],[12,2],[12,12],[2,12]]
        elif mutation=="reclassify":
            changed[0]["categoryId"]="PL-HEALTHY"
        else:
            changed=[]
        newer=studio.save(identifier,revision,changed)
        assert newer["revision"]==revision+1
        with pytest.raises(ConflictError):
            read_current_task_draft(studio,session,authority,identifier,revision)
        with pytest.raises(ValueError,match="MISSING"):
            read_current_task_draft(studio,session,authority,identifier,newer["revision"])
        with pytest.raises(ConflictError):
            wire.build(studio,session,authority,identifier,revision)
        with pytest.raises(ValueError,match="MISSING"):
            wire.build(studio,session,authority,identifier,newer["revision"])
        fresh=save_task_draft(studio,session,authority,identifier,newer["revision"],
                              [(policy,sha,{"pixelCoverage":"FOREGROUND_ONLY"})])
        details=fresh["results"][sha]["details"]
        assert details["backgroundPixels"]==0
        assert details["ignorePixels"]>0
        if mutation=="delete":
            assert fresh["results"][sha]["status"]=="BLOCKED"
            with pytest.raises(ValueError,match="CV2D_BLOCKED_TASK"):
                wire.build(studio,session,authority,identifier,fresh["asset"]["revision"])
        else:
            assert fresh["results"][sha]["status"]=="CANDIDATE_READY"
        assert not fresh["trainingEligible"] and not fresh["reviewVerified"]
        with transaction(studio.db_path) as db:
            assert tuple(db.execute("SELECT * FROM cv2d_revision_drafts WHERE asset_id=? AND revision=?",
                                    (identifier,revision)).fetchone())==historical
    with Studio(workspace) as studio:
        assert read_current_task_draft(studio,session,authority,identifier,fresh["asset"]["revision"])==fresh


def test_task_evidence_publication_failure_rolls_back_revision_and_evidence(tmp_path):
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,claim=setup(tmp_path,studio,session,authority)
        saved=save_task_draft(studio,session,authority,identifier,draft["revision"],[claim])
        revision=saved["asset"]["revision"]
        with transaction(studio.db_path) as db:
            revisions=db.execute("SELECT COUNT(*) FROM annotation_revisions WHERE asset_id=?",(identifier,)).fetchone()[0]
            rows=[tuple(row) for row in db.execute("SELECT * FROM cv2d_revision_drafts ORDER BY asset_id,revision")]
        def fail():raise RuntimeError("injected prepublication failure")
        with pytest.raises(RuntimeError,match="injected prepublication failure"):
            save_task_draft(studio,session,authority,identifier,revision,[claim],before_commit=fail)
        assert studio.get_asset(identifier)==saved["asset"]
        assert read_current_task_draft(studio,session,authority,identifier,revision)==saved
        with transaction(studio.db_path) as db:
            assert db.execute("SELECT COUNT(*) FROM annotation_revisions WHERE asset_id=?",(identifier,)).fetchone()[0]==revisions
            assert [tuple(row) for row in db.execute("SELECT * FROM cv2d_revision_drafts ORDER BY asset_id,revision")]==rows
