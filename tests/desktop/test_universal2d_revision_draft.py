"""Actual workspace DRAFT persistence, no approval or submission shortcuts."""
from qt_worker_wait import worker_tick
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

@pytest.mark.parametrize("failpoint",["after_revision","after_task_evidence","after_intent",
                                      "before_commit","superseded","changed_geometry","changed_intent",
                                      "invalid_intent","commit"])
def test_geometry_intent_candidate_v8_atomic_copy(tmp_path,monkeypatch,failpoint):
    """Test-only v8 design on a disposable SQLite backup, never a live workspace.

    Reuse actual revision, taxonomy, source, task evidence and intent kernels.
    No application migration, writer registration or admission is introduced.
    """
    from contextlib import closing
    from backend.studio import cv2d_revision_draft as module
    from backend.studio.cv2d_revision_draft import (_context,_policy_bundle,
        _save_geometry_intent_candidate,_read_intent_candidate,_migrate_intent_candidate_copy)
    from backend.studio.cv2d_task_policy import verify_geometry_intent,verify_evidence_set
    from backend.studio.cv2d_policy_authority import publish,verify_pins
    from backend.studio.project_taxonomy import TAXONOMY_ADMINS
    from backend.studio.workspace_restore import verify_database,restore_workspace
    from backend.studio.cv2d_submission import build_from_db
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    copy_path=tmp_path/"candidate"/"studio.sqlite3"
    copy_path.parent.mkdir()
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,_=setup(tmp_path,studio,session,authority)
        obj={"id":"object1","categoryId":"PL-DAMAGE","points":[[1,1],[12,1],[12,12],[1,12]]}
        original=studio.save(identifier,draft["revision"],[obj])
        d,t=TaxonomyAuthority(authority).current(session)
        p=build_policy(d,t,"OBJECT_DETECTION",domain="intent-fixture",
                       guideline_version="1",guideline_text="Review object bounds.")
        admin=next(k for k,v in TAXONOMY_ADMINS.items() if v==session.project_id)
        sha=publish(authority,admin,p)
        bundle,claims=_policy_bundle([(p,sha,{"objectCoverage":"COMPLETE","negativeConfirmed":False})])
        with transaction(authority.db) as remote:
            pins=verify_pins(remote,session.project_id,d.sha256,bundle,current=True)
        expected=original["revision"]+1
        with transaction(studio.db_path) as source, closing(sqlite3.connect(copy_path)) as target:
            source.backup(target)
            target.execute("PRAGMA journal_mode=DELETE")
            original_rows=[tuple(row) for row in source.execute(
                "SELECT * FROM annotation_revisions ORDER BY asset_id,revision")]
        def inject_after(owner,name,stage):
            if failpoint!=stage:return
            original_call=getattr(owner,name)
            def fail(*args,**kwargs):
                original_call(*args,**kwargs)
                raise RuntimeError(stage)
            monkeypatch.setattr(owner,name,fail)

        inject_after(studio,"_save_draft_in_transaction","after_revision")
        inject_after(module,"_insert_task_evidence","after_task_evidence")
        inject_after(module,"_write_intent_candidate","after_intent")
        def before_commit():
            if failpoint=="before_commit":raise RuntimeError(failpoint)
            if failpoint=="superseded":
                studio._insert_revision(db,identifier,expected+1,"DRAFT",[obj],"local-annotator",intent_write=True)
            if failpoint=="changed_geometry":
                import json
                db.execute("UPDATE annotation_revisions SET objects_json=? WHERE asset_id=? AND revision=?",
                           (json.dumps([obj]),identifier,expected))
            if failpoint=="changed_intent":
                db.execute("DROP TRIGGER geometry_intent_no_update")
                db.execute("UPDATE geometry_intent_evidence SET payload_sha=? WHERE asset_id=? AND revision=?",
                           ("0"*64,identifier,expected))

        with closing(sqlite3.connect(copy_path)) as db:
            db.row_factory=sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE")
            assert db.execute("PRAGMA user_version").fetchone()[0]==7
            _migrate_intent_candidate_copy(db)
            changed=[dict(obj,points=[[2,2],[13,2],[13,13],[2,13]])]
            intent={} if failpoint=="invalid_intent" else {
                "object1":{"intent":"AXIS_ALIGNED_BOUND","sourceTool":"BOX"}}
            def checkpoint():
                # Mutation of caller-owned geometry after entry must not change
                # the committed snapshot or its bound evidence.
                if failpoint=="commit":
                    changed[0]["points"][0][0]=99
                    intent["object1"]["intent"]="UNKNOWN"
            def append_candidate():
                return _save_geometry_intent_candidate(studio,db,session,authority,identifier,
                    original["revision"],changed,claims,intent,checkpoint=checkpoint,
                    before_commit=before_commit)
            if failpoint!="commit":
                reasons={"invalid_intent":"GEOMETRY_INTENT_OBJECT_MEMBERSHIP",
                         "changed_geometry":"GEOMETRY_INTENT_PUBLICATION_REVISION_MISMATCH",
                         "changed_intent":"GEOMETRY_INTENT_PUBLICATION_INTENT_MISMATCH"}
                error=ValueError if failpoint in reasons else ConflictError if failpoint=="superseded" else RuntimeError
                match=reasons.get(failpoint,None if failpoint=="superseded" else failpoint)
                with pytest.raises(error,match=match):append_candidate()
                # Check rollback of the append BEFORE rolling back outer migration.
                assert db.in_transaction
                assert db.execute("PRAGMA user_version").fetchone()[0]==8
                assert [tuple(row) for row in db.execute(
                    "SELECT * FROM annotation_revisions ORDER BY asset_id,revision")]==original_rows
                assert db.execute("SELECT COUNT(*) FROM geometry_intent_evidence").fetchone()[0]==0
                assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='cv2d_revision_drafts'").fetchone()
                db.rollback()
            else:
                result=append_candidate()
                assert result["asset"]["revision"]==expected
                assert result["asset"]["objects"][0]["points"]==[[2,2],[13,2],[13,13],[2,13]]
                assert changed[0]["points"][0][0]==99 and intent["object1"]["intent"]=="UNKNOWN"
                assert result["results"][sha]["status"]=="CANDIDATE_READY"
                assert result["intentProfileChecks"][sha]["status"]=="REVIEW_REQUIRED"
                assert not result["reviewVerified"] and not result["trainingEligible"]
                db.commit()
        # Source v7 and its revisions were never changed by the candidate.
        assert studio.get_asset(identifier)==original
        with transaction(studio.db_path) as source:
            assert source.execute("PRAGMA user_version").fetchone()[0]==7
            assert [tuple(row) for row in source.execute(
                "SELECT * FROM annotation_revisions ORDER BY asset_id,revision")]==original_rows
            assert not source.execute("SELECT 1 FROM sqlite_master WHERE name='geometry_intent_evidence'").fetchone()
            with pytest.raises(ValueError,match="REQUIRES_V8"):
                _read_intent_candidate(studio,source,session,authority,identifier,original["revision"])

        with closing(sqlite3.connect(copy_path)) as db:
            db.row_factory=sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            assert not db.execute("PRAGMA foreign_key_check").fetchall()
            if failpoint!="commit":
                assert db.execute("PRAGMA user_version").fetchone()[0]==7
                assert [tuple(row) for row in db.execute(
                    "SELECT * FROM annotation_revisions ORDER BY asset_id,revision")]==original_rows
                assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='geometry_intent_evidence'").fetchone()
                assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='cv2d_revision_drafts'").fetchone()
                return
            assert db.execute("PRAGMA user_version").fetchone()[0]==8
            _,rev,_=_context(studio,db,session,authority,identifier,expected,d,t)
            row=db.execute("SELECT * FROM geometry_intent_evidence WHERE asset_id=? AND revision=?",
                           (identifier,expected)).fetchone()
            assert not db.in_transaction
            value=_read_intent_candidate(studio,db,session,authority,identifier,expected)
            assert not db.in_transaction
            assert value==verify_geometry_intent(row["payload"],row["payload_sha"],d,t,rev,pins)
            db.execute("BEGIN")
            assert _read_intent_candidate(studio,db,session,authority,identifier,expected)==value
            assert db.in_transaction
            db.rollback()
            assert value["objects"]["object1"]["intent"]=="AXIS_ALIGNED_BOUND"
            assert not value["reviewVerified"] and not value["trainingEligible"]
            task=db.execute("SELECT * FROM cv2d_revision_drafts WHERE asset_id=? AND revision=?",
                            (identifier,expected)).fetchone()
            assert verify_evidence_set(task["evidence"],task["evidence_sha"],d,t,rev,pins)[sha]["status"]=="CANDIDATE_READY"
            for sql in ("UPDATE geometry_intent_evidence SET payload_sha='wrong'",
                        "DELETE FROM geometry_intent_evidence",
                        "INSERT OR REPLACE INTO geometry_intent_evidence SELECT * FROM geometry_intent_evidence"):
                with pytest.raises(sqlite3.IntegrityError,match="Immutable intent"):
                    db.execute(sql)
                db.rollback()
            # A subsequent revision is not automatically granted prior intent.
            db.execute("BEGIN IMMEDIATE")
            studio._insert_revision(db,identifier,expected+1,"DRAFT",rev["objects"],"local-annotator",intent_write=True)
            _,newer,_=_context(studio,db,session,authority,identifier,expected+1,d,t)
            with pytest.raises(ValueError,match="GEOMETRY_INTENT_CONTEXT_MISMATCH"):
                verify_geometry_intent(row["payload"],row["payload_sha"],d,t,newer,pins)
            assert not db.execute("SELECT 1 FROM geometry_intent_evidence WHERE asset_id=? AND revision=?",
                                  (identifier,expected+1)).fetchone()
            db.rollback()
            # Raw SQLite backup/reopen of the candidate only, not application restore.
            restored_path=tmp_path/"candidate-backup.sqlite3"
            with closing(sqlite3.connect(restored_path)) as restored:
                db.backup(restored)
                assert restored.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
                assert restored.execute("PRAGMA user_version").fetchone()[0]==8
                assert restored.execute("SELECT * FROM geometry_intent_evidence").fetchone()==tuple(row)
                assert restored.execute("SELECT * FROM cv2d_revision_drafts WHERE asset_id=? AND revision=?",
                                        (identifier,expected)).fetchone()==tuple(task)
                with pytest.raises(ValueError,match="Restore requires schema v7"):
                    verify_database(restored)
                verify_database(restored,allow_candidate_v8=True)
                restored.row_factory=sqlite3.Row
                with pytest.raises(ValueError,match="GEOMETRY_INTENT_SUBMISSION_NOT_ADMITTED"):
                    build_from_db(studio,restored,session,authority,identifier,expected,d,t)
                # Independently rehash a wrong exact revision binding; local
                # historical semantic verification must reject it.
                from backend.studio.training_class_mapping import canonical,json_object
                wrong=json_object(row["payload"])
                wrong["annotationRevision"]+=1
                wrong=canonical(wrong)
                restored.execute("BEGIN")
                restored.execute("DROP TRIGGER geometry_intent_no_update")
                restored.execute("UPDATE geometry_intent_evidence SET payload=?,payload_sha=?",
                                 (wrong,digest(wrong)))
                restored.execute("""CREATE TRIGGER geometry_intent_no_update
                    BEFORE UPDATE ON geometry_intent_evidence
                    BEGIN SELECT RAISE(ABORT,'Immutable intent'); END""")
                with pytest.raises(ValueError,match="GEOMETRY_INTENT_CONTEXT_MISMATCH"):
                    verify_database(restored,allow_candidate_v8=True)
                restored.rollback()
                # Exercise the real restore publication path on a closed copy,
                # not only SQLite backup. Default v7 refusal stays intact.
                closed_path=tmp_path/"closed-candidate.sqlite3"
                with closing(sqlite3.connect(closed_path)) as closed:
                    restored.backup(closed)
                    closed.execute("PRAGMA journal_mode=DELETE")
                dest=tmp_path/"restored-candidate"
                backup_sha=digest(closed_path.read_bytes())
                with pytest.raises(ValueError,match="Restore requires schema v7"):
                    restore_workspace(closed_path,dest,backup_sha)
                assert not dest.exists()
                report=restore_workspace(closed_path,dest,backup_sha,allow_candidate_v8=True)
                assert report["status"]=="SQLITE_V8_RESTORED_LOCAL_ONLY"
                with closing(sqlite3.connect(dest/"studio.sqlite3")) as recovered:
                    assert recovered.execute("PRAGMA user_version").fetchone()[0]==8
                    assert recovered.execute("SELECT * FROM geometry_intent_evidence").fetchone()==tuple(row)
                    assert recovered.execute("SELECT * FROM cv2d_revision_drafts WHERE asset_id=? AND revision=?",
                                             (identifier,expected)).fetchone()==tuple(task)
                    verify_database(recovered,allow_candidate_v8=True)
                restored.row_factory=sqlite3.Row
                assert _read_intent_candidate(studio,restored,session,authority,identifier,expected)==value
                assert not restored.in_transaction
                # Policy supersession does not invalidate the historical bytes.
                replacement=build_policy(d,t,"OBJECT_DETECTION",domain="intent-fixture",
                    guideline_version="2",guideline_text="Review bounds under the new guideline.")
                assert publish(authority,admin,replacement,expected_sha=sha)!=sha
                with pytest.raises(ValueError,match="CV2D_POLICY_NOT_CURRENT"):
                    _read_intent_candidate(studio,restored,session,authority,identifier,expected)
                assert not restored.in_transaction
                historical=_read_intent_candidate(studio,restored,session,authority,identifier,expected,current=False)
                assert historical==value and not historical["trainingEligible"] and not historical["reviewVerified"]
                assert not restored.in_transaction
                # Deliberate tamper on disposable restored copy, not supported runtime.
                restored.execute("DROP TRIGGER geometry_intent_no_update")
                restored.execute("UPDATE geometry_intent_evidence SET payload_sha=?",("0"*64,))
                with pytest.raises(ValueError,match="CV2D_DIGEST_MISMATCH"):
                    _read_intent_candidate(studio,restored,session,authority,identifier,expected,current=False)
                assert restored.in_transaction
                restored.rollback()
                # A reader that owns its snapshot must not return a revision
                # superseded while evidence verification was in progress.
                restored.execute("PRAGMA journal_mode=WAL")
                verify_original=module.verify_geometry_intent
                def verify_then_supersede(*args,**kwargs):
                    value=verify_original(*args,**kwargs)
                    with closing(sqlite3.connect(restored_path)) as writer:
                        writer.row_factory=sqlite3.Row
                        writer.execute("PRAGMA foreign_keys=ON")
                        writer.execute("BEGIN IMMEDIATE")
                        studio._insert_revision(writer,identifier,expected+1,"DRAFT",
                                                rev["objects"],"local-annotator",intent_write=True)
                        writer.commit()
                    return value
                monkeypatch.setattr(module,"verify_geometry_intent",verify_then_supersede)
                with pytest.raises(ConflictError):
                    _read_intent_candidate(studio,restored,session,authority,
                                           identifier,expected,current=False)
                assert not restored.in_transaction
        # Emulate a version-fenced v7 runtime; the new runtime supports v8.
        from backend.studio import db as schema
        before=copy_path.read_bytes()
        with monkeypatch.context() as legacy:
            legacy.setattr(schema,"WORKSPACE_SCHEMA_VERSIONS",tuple(range(8)))
            with pytest.raises(ValueError,match="новее"):
                with transaction(copy_path,write=True):
                    pytest.fail("v8 reached v7 transaction")
        assert copy_path.read_bytes()==before

def test_task_draft_rechecks_taxonomy_after_publication_callback(tmp_path,monkeypatch):
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,claim=setup(tmp_path,studio,session,authority)
        original=TaxonomyAuthority.current
        changed=False
        def current(instance,s):
            descriptor,raw=original(instance,s)
            return (descriptor,raw+b" ") if changed else (descriptor,raw)
        monkeypatch.setattr(TaxonomyAuthority,"current",current)
        def before_commit():
            nonlocal changed
            changed=True
        with pytest.raises(ValueError,match="CV2D_TAXONOMY_CHANGED_DURING_DRAFT"):
            save_task_draft(studio,session,authority,identifier,draft["revision"],[claim],
                            before_commit=before_commit)
        assert studio.get_asset(identifier)==draft
        with transaction(studio.db_path) as db:
            assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='cv2d_revision_drafts'").fetchone()

@pytest.mark.parametrize("column,value,reason",[
    ("policies","text","CV2D_DRAFT_SIZE"),
    ("evidence",b"","CV2D_DRAFT_SIZE"),
    ("provenance","text","CV2D_DRAFT_CONTEXT_MISMATCH"),
    ("evidence_sha","0"*64,"CV2D_DRAFT_CONTEXT_MISMATCH"),
    ("policies_sha","0"*64,"CV2D_DRAFT_CONTEXT_MISMATCH"),
    ("provenance_sha","0"*64,"CV2D_DRAFT_CONTEXT_MISMATCH"),
])
def test_shared_task_evidence_reader_rejects_corrupted_rows(tmp_path,column,value,reason):
    from backend.studio.cv2d_submission import build
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,claim=setup(tmp_path,studio,session,authority)
        saved=save_task_draft(studio,session,authority,identifier,draft["revision"],[claim])
        rev=saved["asset"]["revision"]
        with transaction(studio.db_path,write=True) as db:
            db.execute("DROP TRIGGER cv2d_revision_drafts_no_update")
            db.execute(f"UPDATE cv2d_revision_drafts SET {column}=? WHERE asset_id=? AND revision=?",
                       (value,identifier,rev))
        with pytest.raises(ValueError,match=reason):
            read_current_task_draft(studio,session,authority,identifier,rev)
        with pytest.raises(ValueError,match=reason):
            build(studio,session,authority,identifier,rev)
        assert studio.get_asset(identifier)==saved["asset"]


def test_task_reader_rejects_revision_superseded_during_verification(tmp_path,monkeypatch):
    from backend.studio import cv2d_revision_draft as module
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,claim=setup(tmp_path,studio,session,authority)
        saved=save_task_draft(studio,session,authority,identifier,draft["revision"],[claim])
        rev=saved["asset"]["revision"]
        original=module.verify_evidence_set
        def supersede(*args,**kwargs):
            result=original(*args,**kwargs)
            studio.save(identifier,rev,[])
            return result
        monkeypatch.setattr(module,"verify_evidence_set",supersede)
        with pytest.raises(ConflictError):
            read_current_task_draft(studio,session,authority,identifier,rev)
        assert studio.get_asset(identifier)["revision"]==rev+1
        with transaction(studio.db_path) as db:
            assert db.execute("SELECT COUNT(*) FROM cv2d_revision_drafts").fetchone()[0]==1

@pytest.mark.parametrize("column",["policies","evidence","provenance"])
def test_task_evidence_descriptor_guard_precedes_payload_fetch(tmp_path,column):
    from backend.studio.cv2d_revision_draft import _task_evidence_row
    from backend.studio.cv2d_task_policy import MAX_SET_BYTES
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,claim=setup(tmp_path,studio,session,authority)
        saved=save_task_draft(studio,session,authority,identifier,draft["revision"],[claim])
        rev=saved["asset"]["revision"]
        with transaction(studio.db_path,write=True) as db:
            original=db.execute("SELECT provenance FROM cv2d_revision_drafts").fetchone()[0]
            db.execute("DROP TRIGGER cv2d_revision_drafts_no_update")
            db.execute(f"UPDATE cv2d_revision_drafts SET {column}=zeroblob(?)",
                       (MAX_SET_BYTES+1,))
            statements=[]
            db.set_trace_callback(statements.append)
            reason="CV2D_DRAFT_CONTEXT_MISMATCH" if column=="provenance" else "CV2D_DRAFT_SIZE"
            with pytest.raises(ValueError,match=reason):
                _task_evidence_row(db,identifier,rev,original)
            assert not any("SELECT * FROM cv2d_revision_drafts" in sql for sql in statements)
            db.set_trace_callback(None)

@pytest.mark.parametrize("mutation",["geometry","source_identity","revision_digest"])
def test_restore_rejects_semantically_stale_cv2d_with_valid_blob_hashes(tmp_path,mutation):
    from contextlib import closing
    from backend.studio.workspace_restore import restore_workspace
    from backend.studio.training_class_mapping import canonical,json_object
    backup,record=_backup_cv2d_draft(tmp_path,superseded=True)
    identifier,number=record[:2]
    with closing(sqlite3.connect(backup)) as db:
        db.execute("DROP TRIGGER cv2d_revision_drafts_no_update")
        if mutation=="geometry":
            obj={"id":"new","categoryId":"PL-DAMAGE","points":[[1.,1.],[12.,1.],[12.,12.],[1.,12.]]}
            db.execute("UPDATE annotation_revisions SET objects_json=? WHERE asset_id=? AND revision=?",
                       (canonical([obj]).decode("utf-8"),identifier,number))
        elif mutation=="source_identity":
            source=json_object(record[6]);source["imageId"]="different"
            raw=canonical(source)
            db.execute("UPDATE cv2d_revision_drafts SET provenance=?,provenance_sha=?",(raw,digest(raw)))
        else:
            value=json_object(record[2]);value["revisionContentSha256"]="0"*64
            for entry in value["entries"].values():
                entry["evidence"]["revisionContentSha256"]="0"*64
                entry["evidenceSha256"]=digest(canonical(entry["evidence"]))
            raw=canonical(value)
            db.execute("UPDATE cv2d_revision_drafts SET evidence=?,evidence_sha=?",(raw,digest(raw)))
        db.commit()
    before=digest(backup.read_bytes())
    dest=tmp_path/"restored"
    with pytest.raises(ValueError,match="Restore CV2D revision evidence mismatch"):
        restore_workspace(backup,dest,before)
    assert not dest.exists() and digest(backup.read_bytes())==before

def test_candidate_migration_rollback_after_ddl(tmp_path):
    from contextlib import closing
    from backend.studio.cv2d_revision_draft import _migrate_intent_candidate_copy
    backup,_=_backup_cv2d_draft(tmp_path)
    before=digest(backup.read_bytes())
    with closing(sqlite3.connect(backup)) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        def checkpoint():
            if db.execute("PRAGMA user_version").fetchone()[0]==8:
                raise RuntimeError("injected migration failure")
        with pytest.raises(RuntimeError,match="injected migration failure"):
            _migrate_intent_candidate_copy(db,checkpoint=checkpoint)
        assert db.in_transaction and db.execute("PRAGMA user_version").fetchone()[0]==7
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='geometry_intent_evidence'").fetchone()
        db.rollback()
    assert digest(backup.read_bytes())==before


@pytest.mark.parametrize("fail", [False,True])
def test_runtime_geometry_intent_migration_save_reopen(tmp_path,fail,monkeypatch):
    from backend.studio.cv2d_revision_draft import save_runtime_geometry_draft,runtime_geometry_state
    from backend.studio.cv2d_policy_authority import publish
    from backend.studio.project_taxonomy import TAXONOMY_ADMINS
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    workspace=workspace_for(authority.root,session)
    with Studio(workspace) as studio:
        identifier,draft,_=setup(tmp_path,studio,session,authority)
        d,t=TaxonomyAuthority(authority).current(session)
        p=build_policy(d,t,"OBJECT_DETECTION",domain="runtime-intent",
                       guideline_version="1",guideline_text="Review object bounds.")
        admin=next(k for k,v in TAXONOMY_ADMINS.items() if v==session.project_id)
        sha=publish(authority,admin,p)
        facts=[(p,sha,{"objectCoverage":"COMPLETE","negativeConfirmed":False})]
        objects=[{"id":"object1","categoryId":"PL-DAMAGE","points":[[2,2],[13,2],[13,13],[2,13]]}]
        intent={"object1":{"intent":"AXIS_ALIGNED_BOUND","sourceTool":"BOX"}}
        def publish_gate():
            if fail:raise RuntimeError("injected final publication failure")
        if fail:
            with pytest.raises(RuntimeError,match="injected"):
                save_runtime_geometry_draft(studio,session,authority,identifier,draft["revision"],
                    objects,facts,intent,migrate=True,before_commit=publish_gate)
            assert studio.get_asset(identifier)==draft
            with transaction(studio.db_path) as db:
                assert db.execute("PRAGMA user_version").fetchone()[0]==7
                assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='geometry_intent_evidence'").fetchone()
            return
        result=save_runtime_geometry_draft(studio,session,authority,identifier,draft["revision"],
                    objects,facts,intent,migrate=True)
        rev=result["asset"]["revision"]
        assert rev==draft["revision"]+1
        assert runtime_geometry_state(studio,session,authority,identifier,rev)==(8,intent)
        with pytest.raises(ValueError,match="GEOMETRY_INTENT_VERSIONED_SAVE_REQUIRED"):
            studio.save(identifier,rev,objects)
        assert studio.get_asset(identifier)==result["asset"]
    with Studio(workspace) as studio:
        assert studio.get_asset(identifier)==result["asset"]
        assert runtime_geometry_state(studio,session,authority,identifier,rev)==(8,intent)
        newer=save_runtime_geometry_draft(studio,session,authority,identifier,rev,objects,facts,intent)
        assert newer["asset"]["revision"]==rev+1
        with transaction(studio.db_path) as db:
            assert db.execute("PRAGMA user_version").fetchone()[0]==8
            assert db.execute("SELECT COUNT(*) FROM geometry_intent_evidence WHERE asset_id=?",(identifier,)).fetchone()[0]==2
        from backend.studio import db as schema
        with monkeypatch.context() as legacy:
            legacy.setattr(schema,"WORKSPACE_SCHEMA_VERSIONS",tuple(range(8)))
            with pytest.raises(ValueError,match="новее"):
                with transaction(studio.db_path):pass


def test_mock_window_runtime_intent_save_reopen(tmp_path,monkeypatch):
    """Drive the existing Save button and actual Qt dialog/worker on v8."""
    import copy
    import time
    from PySide6.QtWidgets import QApplication,QDialog
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from desktop.client_shell import ClientWindow
    from desktop.cv2d_task_dialog import TaskFactsDialog
    from backend.studio.cv2d_revision_draft import save_runtime_geometry_draft,runtime_geometry_state
    from backend.studio.cv2d_policy_authority import publish
    from backend.studio.project_taxonomy import TAXONOMY_ADMINS
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,_=setup(tmp_path,studio,session,authority)
        d,t=TaxonomyAuthority(authority).current(session)
        p=build_policy(d,t,"OBJECT_DETECTION",domain="qt-intent",
                       guideline_version="1",guideline_text="Review object bounds.")
        admin=next(k for k,v in TAXONOMY_ADMINS.items() if v==session.project_id)
        sha=publish(authority,admin,p)
        facts=[(p,sha,{"objectCoverage":"COMPLETE","negativeConfirmed":False})]
        objects=[{"id":"object1","categoryId":"PL-DAMAGE","points":[[2,2],[13,2],[13,13],[2,13]]}]
        intent={"object1":{"intent":"AXIS_ALIGNED_BOUND","sourceTool":"BOX"}}
        result=save_runtime_geometry_draft(studio,session,authority,identifier,draft["revision"],
                                            objects,facts,intent,migrate=True)
        window=ClientWindow(studio,session,authority)
        errors=[]
        monkeypatch.setattr(window,"show_error",lambda exc:errors.append(str(exc)))
        window.canvas.editFailed=lambda exc:errors.append(str(exc))
        def confirm(dialog):
            dialog.fields["objectCoverage"].setCurrentText("COMPLETE")
            dialog.fields["negativeConfirmed"].setChecked(False)
            dialog.accept()
            return QDialog.DialogCode.Accepted
        monkeypatch.setattr(TaskFactsDialog,"exec",confirm)
        try:
            window.resize(1440,900)
            window.show()
            window.open_page(window.editor_page)
            window.load_asset(identifier)
            app.processEvents()
            assert window.canvas.intent_enabled
            assert window.canvas.geometry_intent==intent==window.canvas.saved_geometry_intent
            assert not window.dirty and not window.draft_changed()
            window.object_list.setCurrentRow(0)
            window.canvas.set_tool("MOVE")
            window.canvas.move_vertex(0,[1,2])
            assert window.dirty and window.canvas.geometry_intent=={}
            window.canvas.undo()
            assert not window.dirty and window.canvas.geometry_intent==intent
            window.canvas.redo()
            assert window.dirty
            assert window.save_btn.isEnabled()
            QTest.mouseClick(window.save_btn,Qt.MouseButton.LeftButton)
            deadline=time.monotonic()+30
            while window._job is not None and time.monotonic()<deadline:
                app.processEvents()
                worker_tick(10)
            assert window._job is None and not errors
            assert window.asset["revision"]==result["asset"]["revision"]+1
            expected={"object1":{"intent":"UNKNOWN","sourceTool":"UNKNOWN"}}
            assert runtime_geometry_state(studio,session,authority,identifier,window.asset["revision"])==(8,expected)
            assert window.canvas.geometry_intent==expected==window.canvas.saved_geometry_intent
            assert not window.dirty and not window.draft_changed()
            assert not window.save_btn.isEnabled()
            window.load_asset(identifier)
            assert window.canvas.geometry_intent==expected and not window.draft_changed()
        finally:
            if window._job is not None:
                window._job.control.cancel()
                window._job.wait(10000)
                app.processEvents()
            window._ai_timer.stop()
            if window.asset is not None:
                window.load_asset(window.asset["id"])
            window.close()
            window.deleteLater()
            app.processEvents()


def test_v8_preview_denies_unknown_intent_and_restore_detects_revision_gap(tmp_path):
    from backend.studio.cv2d_revision_draft import save_runtime_geometry_draft
    from backend.studio.cv2d_policy_authority import publish
    from backend.studio.cv2d_preview import preview_tasks
    from backend.studio.project_taxonomy import TAXONOMY_ADMINS
    from backend.studio.workspace_restore import verify_database
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,_=setup(tmp_path,studio,session,authority)
        d,t=TaxonomyAuthority(authority).current(session)
        p=build_policy(d,t,"OBJECT_DETECTION",domain="intent-preview",
                       guideline_version="1",guideline_text="Review object bounds.")
        admin=next(k for k,v in TAXONOMY_ADMINS.items() if v==session.project_id)
        sha=publish(authority,admin,p)
        facts=[(p,sha,{"objectCoverage":"COMPLETE","negativeConfirmed":False})]
        objects=[{"id":"object1","categoryId":"PL-DAMAGE","points":[[2,2],[13,2],[13,13],[2,13]]}]
        intent={"object1":{"intent":"UNKNOWN","sourceTool":"UNKNOWN"}}
        result=save_runtime_geometry_draft(studio,session,authority,identifier,draft["revision"],
                                            objects,facts,intent,migrate=True)
        rev=result["asset"]["revision"]
        report,=preview_tasks(studio,session,authority,identifier,rev,facts)
        assert report["geometryIntentCheck"]["status"]=="BLOCKED"
        assert report["geometryIntentCheck"]["unknownObjectIds"]==["object1"]
        assert report["submissionAdmitted"] is False
        with transaction(studio.db_path,write=True) as db:
            verify_database(db,allow_candidate_v8=True)
            # Simulate a bypass in a damaged database, never a supported writer.
            db.execute("SAVEPOINT injected_gap")
            studio._insert_revision(db,identifier,rev+1,"DRAFT",objects,"local-annotator",intent_write=True)
            with pytest.raises(ValueError,match="Geometry Intent lifecycle gap"):
                verify_database(db,allow_candidate_v8=True)
            db.execute("ROLLBACK TO injected_gap")
            db.execute("RELEASE injected_gap")


def test_empty_runtime_intent_is_not_legacy(tmp_path):
    from backend.studio.cv2d_revision_draft import save_runtime_geometry_draft,runtime_geometry_state
    from backend.studio.cv2d_policy_authority import publish
    from backend.studio.project_taxonomy import TAXONOMY_ADMINS
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,claim=setup(tmp_path,studio,session,authority)
        p,_,facts=claim
        admin=next(k for k,v in TAXONOMY_ADMINS.items() if v==session.project_id)
        sha=publish(authority,admin,p)
        assert runtime_geometry_state(studio,session,authority,identifier,draft["revision"],
                                      include_presence=True)==(7,{},False)
        result=save_runtime_geometry_draft(studio,session,authority,identifier,draft["revision"],
                                            [],[(p,sha,facts)],{},migrate=True)
        rev=result["asset"]["revision"]
        assert runtime_geometry_state(studio,session,authority,identifier,rev,
                                      include_presence=True)==(8,{},True)
        with pytest.raises(ValueError,match="GEOMETRY_INTENT_VERSIONED_SAVE_REQUIRED"):
            studio.save(identifier,rev,[])
        assert studio.get_asset(identifier)==result["asset"]


@pytest.mark.parametrize("fail",[False,True])
def test_versioned_ai_acceptance_atomic_evidence(tmp_path,fail):
    import numpy as np
    from backend.studio.segmentation import Proposal,Prompts
    from backend.studio.cv2d_revision_draft import save_runtime_geometry_draft,save_runtime_semantic_draft,runtime_geometry_state
    from backend.studio.cv2d_policy_authority import publish
    from backend.studio.project_taxonomy import TAXONOMY_ADMINS
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,claim=setup(tmp_path,studio,session,authority)
        p,_,facts=claim
        admin=next(k for k,v in TAXONOMY_ADMINS.items() if v==session.project_id)
        sha=publish(authority,admin,p)
        claims=[(p,sha,facts)]
        result=save_runtime_geometry_draft(studio,session,authority,identifier,draft["revision"],
                                           [],claims,{},migrate=True)
        rev=result["asset"]["revision"]
        identity,_=studio.segmentation_input(identifier)
        mask=np.zeros((identity.height,identity.width),np.uint8)
        mask[2:14,2:14]=1
        proposal=Proposal.from_mask(identity,"PL-DAMAGE",mask,"fixture","fixture-sha",0.8)
        prompts=Prompts(((4.,4.,1),))
        def gate():
            if fail:raise RuntimeError("injected")
        def accept():
            return save_runtime_semantic_draft(studio,session,authority,identifier,rev,claims,
                mutation=("AI",(proposal,prompts,None,None)),before_commit=gate)
        if fail:
            with pytest.raises(RuntimeError,match="injected"):accept()
            assert studio.get_asset(identifier)==result["asset"]
            with transaction(studio.db_path) as db:
                assert not db.execute("SELECT 1 FROM ai_acceptance_events WHERE asset_id=?",(identifier,)).fetchone()
                assert db.execute("SELECT count(*) FROM geometry_intent_evidence WHERE asset_id=?",(identifier,)).fetchone()[0]==1
        else:
            saved=accept()["asset"]
            assert saved["revision"]==rev+1
            assert runtime_geometry_state(studio,session,authority,identifier,rev+1)==(
                8,{proposal.proposal_id:{"intent":"REGION_CONTOUR","sourceTool":"AI_POS"}})
            with transaction(studio.db_path) as db:
                assert db.execute("SELECT count(*) FROM ai_acceptance_events WHERE asset_id=? AND revision=?",
                                  (identifier,rev+1)).fetchone()[0]==1
                assert db.execute("SELECT count(*) FROM cv2d_revision_drafts WHERE asset_id=? AND revision=?",
                                  (identifier,rev+1)).fetchone()[0]==1
            with pytest.raises(ConflictError):accept()


def test_versioned_attributes_preserves_verified_intent(tmp_path):
    import json
    from backend.studio.cv2d_revision_draft import save_runtime_geometry_draft,save_runtime_semantic_draft,runtime_geometry_state
    from backend.studio.cv2d_policy_authority import publish
    from backend.studio.project_taxonomy import snapshot_bytes
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    admin="taxonomy-admin-plants"
    registry=TaxonomyAuthority(authority)
    row,(_,raw)=registry.admin_current(admin)
    snapshot=json.loads(raw)
    snapshot["taxonomyVersion"]="2.0.0"
    snapshot["attributeDefinitions"]=[dict(attributeId="stage",name="stage",scope="MATERIAL",
        categoryIds=["PL-LEAF"],type="ENUM",required=False,constraints={"options":["YOUNG","MATURE"]})]
    registry.activate(admin,row["generation"],snapshot_bytes(snapshot))
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,claim=setup(tmp_path,studio,session,authority)
        p,_,facts=claim
        sha=publish(authority,admin,p)
        claims=[(p,sha,facts)]
        objects=[{"id":"object1","categoryId":"PL-DAMAGE","points":[[2,2],[13,2],[13,13],[2,13]]}]
        intent={"object1":{"intent":"AXIS_ALIGNED_BOUND","sourceTool":"BOX"}}
        result=save_runtime_geometry_draft(studio,session,authority,identifier,draft["revision"],
                                           objects,claims,intent,migrate=True)
        rev=result["asset"]["revision"]
        values={"material":{"stage":"MATURE"},"instances":{}}
        bad={"material":{"stage":"INVALID"},"instances":{}}
        with pytest.raises(ValueError,match="INVALID_ATTRIBUTE"):
            save_runtime_semantic_draft(studio,session,authority,identifier,rev,claims,
                                       mutation=("ATTRIBUTES",bad))
        assert studio.get_asset(identifier)==result["asset"]
        saved=save_runtime_semantic_draft(studio,session,authority,identifier,rev,claims,
            mutation=("ATTRIBUTES",values))["asset"]
        assert saved["revision"]==rev+1
        assert studio.semantic_attributes(identifier)["values"]==values
        assert saved["objects"]==result["asset"]["objects"]
        assert runtime_geometry_state(studio,session,authority,identifier,rev+1)==(8,intent)


@pytest.mark.parametrize("allowed",[False,True])
def test_versioned_negative_policy_and_backup_restore(tmp_path,allowed):
    import json
    from backend.studio.cv2d_revision_draft import save_runtime_geometry_draft,save_runtime_semantic_draft,runtime_geometry_state
    from backend.studio.cv2d_policy_authority import publish
    from backend.studio.project_taxonomy import snapshot_bytes
    from backend.studio.workspace_restore import restore_workspace
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    admin="taxonomy-admin-plants"
    registry=TaxonomyAuthority(authority)
    row,(_,raw)=registry.admin_current(admin)
    snapshot=json.loads(raw)
    snapshot["taxonomyVersion"]="2.0.0"
    snapshot["materialRules"]={"minCategories":1,"maxCategories":1,"negativeAllowed":allowed}
    registry.activate(admin,row["generation"],snapshot_bytes(snapshot))
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,_=setup(tmp_path,studio,session,authority)
        d,t=registry.current(session)
        p=build_policy(d,t,"OBJECT_DETECTION",domain="negative-runtime",
                       guideline_version="1",guideline_text="Verify all target objects.")
        sha=publish(authority,admin,p)
        old_facts=[(p,sha,{"objectCoverage":"UNKNOWN","negativeConfirmed":False})]
        result=save_runtime_geometry_draft(studio,session,authority,identifier,draft["revision"],
                                           [],old_facts,{},migrate=True)
        rev=result["asset"]["revision"]
        facts=[(p,sha,{"objectCoverage":"COMPLETE","negativeConfirmed":True})]
        def mutate(gate=lambda:None):
            return save_runtime_semantic_draft(studio,session,authority,identifier,rev,facts,
                                               mutation=("NEGATIVE",None),before_commit=gate)
        if not allowed:
            with pytest.raises(ValueError,match="IMAGE_DISPOSITION_BLOCKED"):mutate()
            assert studio.get_asset(identifier)==result["asset"]
            return
        def fail():raise RuntimeError("injected negative publication failure")
        with pytest.raises(RuntimeError,match="injected"):mutate(fail)
        assert studio.get_asset(identifier)==result["asset"]
        saved=mutate()["asset"]
        assert saved["imageDisposition"]=="NEGATIVE" and saved["revision"]==rev+1
        assert runtime_geometry_state(studio,session,authority,identifier,rev+1,include_presence=True)==(8,{},True)
        with transaction(studio.db_path) as db:
            original=tuple(tuple(r) for r in db.execute("SELECT * FROM geometry_intent_evidence ORDER BY asset_id,revision"))
            tasks=tuple(tuple(r) for r in db.execute("SELECT * FROM cv2d_revision_drafts ORDER BY asset_id,revision"))
        backup=tmp_path/"runtime-v8.sqlite3"
        studio.backup_workspace(backup)
        target=tmp_path/"restored-v8"
        restored=restore_workspace(backup,target,digest(backup.read_bytes()),allow_candidate_v8=True)
        assert restored["status"]=="SQLITE_V8_RESTORED_LOCAL_ONLY"
        with Studio(target) as reopened:
            assert reopened.get_asset(identifier)==saved
            with transaction(reopened.db_path) as db:
                assert db.execute("PRAGMA user_version").fetchone()[0]==8
                assert tuple(tuple(r) for r in db.execute("SELECT * FROM geometry_intent_evidence ORDER BY asset_id,revision"))==original
                assert tuple(tuple(r) for r in db.execute("SELECT * FROM cv2d_revision_drafts ORDER BY asset_id,revision"))==tasks


def test_v8_outgoing_stage_denied_in_ui_and_backend(tmp_path):
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt
    from desktop.client_shell import ClientWindow
    from backend.studio.mock_outbox import MockOutbox
    from backend.studio.cv2d_revision_draft import save_runtime_geometry_draft
    from backend.studio.cv2d_policy_authority import publish
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,claim=setup(tmp_path,studio,session,authority)
        p,_,facts=claim
        sha=publish(authority,"taxonomy-admin-plants",p)
        claims=[(p,sha,facts)]
        legacy=save_task_draft(studio,session,authority,identifier,draft["revision"],claims)["asset"]
        outbox=MockOutbox(studio,session,authority)
        first=outbox.stage_cv2d(identifier,legacy["revision"])
        saved=save_runtime_geometry_draft(studio,session,authority,identifier,legacy["revision"],
                                         [],claims,{},migrate=True)["asset"]
        # Both fresh stage and the existing-package fast path obey the v8 fence.
        for rev in (legacy["revision"],saved["revision"]):
            with pytest.raises(ValueError,match="GEOMETRY_INTENT_SUBMISSION_NOT_ADMITTED"):
                outbox.stage_cv2d(identifier,rev)
        assert len(outbox.jobs())==1 and outbox.jobs()[0]["id"]==first["id"]
        assert outbox.preview(first["id"])["archiveSha256"]==first["archive_sha"]
        w=ClientWindow(studio,session,authority)
        try:
            w.show()
            w.open_page(w.outgoing)
            w.outgoing_mode.setCurrentIndex(w.outgoing_mode.findData("CV2D"))
            w.refresh_outgoing()
            for i in range(w.outgoing_items.count()):
                row=w.outgoing_items.item(i)
                if tuple(row.data(Qt.ItemDataRole.UserRole))==(identifier,saved["revision"]):
                    w.outgoing_items.setCurrentRow(i)
                    break
            else:pytest.fail("Versioned draft missing from local inventory")
            app.processEvents()
            assert not w.outgoing_stage.isEnabled()
            assert "только локальный" in w.outgoing_items.currentItem().text()
            w.stage_submission()  # Direct call cannot bypass disabled button.
            assert w._job is None
            assert len(outbox.jobs())==1
        finally:
            w.close()
            w.deleteLater()
            app.processEvents()


def test_cv2d_stage_rechecks_schema_at_archive_freeze(tmp_path,monkeypatch):
    from backend.studio import cv2d_submission
    from backend.studio.mock_outbox import MockOutbox
    from backend.studio.cv2d_revision_draft import save_runtime_geometry_draft
    from backend.studio.cv2d_policy_authority import publish
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,claim=setup(tmp_path,studio,session,authority)
        p,_,facts=claim
        sha=publish(authority,"taxonomy-admin-plants",p)
        saved=save_task_draft(studio,session,authority,identifier,draft["revision"],[(p,sha,facts)])["asset"]
        # Use a distinct material so a real atomic migration publishes the
        # mandatory intent anchor without changing the staged material revision.
        d,t=TaxonomyAuthority(authority).current(session)
        cache=TaxonomyCache(studio,session,authority)
        cache.store(d,t)
        path=tmp_path/"migration-root.png"
        Image.new("RGB",(64,48),(40,50,60)).save(path)
        other=studio.import_file(path)
        studio.bind_project_taxonomy(cache,d,other["id"],["PL-LEAF"])
        register(studio,session,authority,other["id"],confirmed=True)
        other_draft=studio.save(other["id"],0,[])
        outbox=MockOutbox(studio,session,authority)
        original=cv2d_submission.build
        def build_then_migrate(*args,**kwargs):
            raw=original(*args,**kwargs)
            save_runtime_geometry_draft(studio,session,authority,other["id"],
                other_draft["revision"],[],[(p,sha,facts)],{},migrate=True)
            return raw
        monkeypatch.setattr(cv2d_submission,"build",build_then_migrate)
        with pytest.raises(ValueError,match="GEOMETRY_INTENT_SUBMISSION_NOT_ADMITTED"):
            outbox.stage_cv2d(identifier,saved["revision"])
        assert studio.get_asset(identifier)==saved
        assert outbox.jobs()==[]
        with transaction(studio.db_path) as db:
            assert db.execute("PRAGMA user_version").fetchone()[0]==8
            assert db.execute("SELECT 1 FROM geometry_intent_evidence WHERE asset_id=?",(other["id"],)).fetchone() is not None


def test_v8_new_local_source_registration_is_not_submission(tmp_path,monkeypatch):
    import time
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication,QMessageBox
    from desktop.client_shell import ClientWindow
    from backend.studio.cv2d_revision_draft import save_runtime_geometry_draft,runtime_geometry_state
    from backend.studio.cv2d_policy_authority import publish
    from backend.studio.source_local import resolve
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,claim=setup(tmp_path,studio,session,authority)
        p,_,facts=claim
        sha=publish(authority,"taxonomy-admin-plants",p)
        claims=[(p,sha,facts)]
        save_runtime_geometry_draft(studio,session,authority,identifier,draft["revision"],
                                   [],claims,{},migrate=True)
        d,t=TaxonomyAuthority(authority).current(session)
        cache=TaxonomyCache(studio,session,authority)
        cache.store(d,t)
        path=tmp_path/"second.png"
        Image.new("RGB",(64,48),(30,20,10)).save(path)
        raw=studio.import_file(path)
        studio.bind_project_taxonomy(cache,d,raw["id"],["PL-LEAF"])
        target=studio.save(raw["id"],0,[])
        with transaction(studio.db_path) as db:
            assert resolve(db,studio._asset(db,target["id"]),session) is None
        w=ClientWindow(studio,session,authority)
        errors=[]
        monkeypatch.setattr(w,"show_error",lambda exc:errors.append(str(exc)))
        monkeypatch.setattr(QMessageBox,"information",lambda *a,**k:QMessageBox.StandardButton.Ok)
        monkeypatch.setattr(QMessageBox,"warning",lambda *a,**k:QMessageBox.StandardButton.Ok)
        monkeypatch.setattr(QMessageBox,"question",lambda *a,**k:QMessageBox.StandardButton.No)
        try:
            w.show()
            w.open_page(w.outgoing)
            w.outgoing_mode.setCurrentIndex(w.outgoing_mode.findData("CV2D"))
            w.refresh_outgoing()
            for i in range(w.outgoing_items.count()):
                item=w.outgoing_items.item(i)
                if tuple(item.data(Qt.ItemDataRole.UserRole))==(target["id"],target["revision"]):
                    w.outgoing_items.setCurrentRow(i)
                    break
            else:pytest.fail("Second local draft absent from CV2D inventory")
            app.processEvents()
            assert w.outgoing_register_image.isEnabled()
            assert not w.outgoing_stage.isEnabled()
            # Consent refusal must remain side-effect free.
            w.outgoing_register_image.click()
            assert w._job is None
            with transaction(studio.db_path) as db:
                assert resolve(db,studio._asset(db,target["id"]),session) is None
            monkeypatch.setattr(QMessageBox,"question",lambda *a,**k:QMessageBox.StandardButton.Yes)
            w.outgoing_register_image.click()
            deadline=time.monotonic()+30
            while w._job is not None and time.monotonic()<deadline:
                app.processEvents()
                worker_tick(10)
            assert w._job is None and not errors,errors
            with transaction(studio.db_path) as db:
                mapping=resolve(db,studio._asset(db,target["id"]),session)
                assert mapping is not None
                source_id=mapping["source_id"]
                assert db.execute("PRAGMA user_version").fetchone()[0]==8
            source=authority._source(session,source_id,1)
            assert source.sha256==digest(path.read_bytes())
            assert studio.get_asset(target["id"])==target
            assert w.outbox.jobs()==[]
            saved=save_runtime_geometry_draft(studio,session,authority,target["id"],target["revision"],
                                              [],claims,{})["asset"]
            assert runtime_geometry_state(studio,session,authority,target["id"],saved["revision"],
                                          include_presence=True)==(8,{},True)
            w.refresh_outgoing()
            for i in range(w.outgoing_items.count()):
                item=w.outgoing_items.item(i)
                if tuple(item.data(Qt.ItemDataRole.UserRole))==(target["id"],saved["revision"]):
                    w.outgoing_items.setCurrentRow(i)
                    break
            else:pytest.fail("New versioned draft absent from inventory")
            assert not w.outgoing_stage.isEnabled()
            w.stage_submission()
            assert w._job is None and w.outbox.jobs()==[]
        finally:
            if w._job is not None:
                w._job.control.cancel()
                w._job.wait(10000)
                app.processEvents()
            w.close()
            w.deleteLater()
            app.processEvents()


@pytest.mark.parametrize("kind",["polygon","rle"])
def test_eng_b1_actual_selected_draft_aabb_read_only(tmp_path,monkeypatch,kind):
    import copy
    import time
    import numpy as np
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QTest
    from desktop.client_shell import ClientWindow
    from backend.studio.geometry import mask_from_array
    monkeypatch.setenv("MLF_DEV_DERIVED_VIEWS","1")
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,_=setup(tmp_path,studio,session,authority)
        obj={"id":"selected","categoryId":"PL-DAMAGE"}
        if kind=="polygon":obj["points"]=[[5,3],[22,3],[22,12],[5,12]]
        else:
            mask=np.zeros((48,64),np.uint8)
            mask[3:12,5:22]=1
            mask[5:8,7:11]=0
            obj.update(geometryType="MASK",maskRle=mask_from_array(mask,64,48))
        saved=studio.save(identifier,draft["revision"],[obj])
        window=ClientWindow(studio,session,authority)
        errors=[]
        monkeypatch.setattr(window,"show_error",lambda exc:errors.append(str(exc)))
        def idle():
            deadline=time.monotonic()+30
            while (window._job is not None or window._derived_timer.isActive() or window._derived_refresh_pending) and time.monotonic()<deadline:
                app.processEvents()
                worker_tick(10)
            assert window._job is None and not errors,errors
        try:
            window.show()
            window.open_page(window.editor_page)
            window.load_asset(identifier)
            window.object_list.setCurrentRow(0)
            app.processEvents()
            assert window.overlay.findData("AABB")>=0
            before=copy.deepcopy((window.canvas._history_state(),window.canvas._undo,
                                  window.canvas._redo,window.dirty))
            window.canvas.locked_objects.add("selected")
            window.overlay.setCurrentIndex(window.overlay.findData("AABB"))
            idle()
            view=window.canvas._current_derived_aabb()
            assert view["cocoXYWH"]==[5,3,17,9]
            assert view["pixelArea"]==(153 if kind=="polygon" else 141)
            window.canvas.grab()  # actual Qt paint, including read-only rectangle
            assert (window.canvas._history_state(),window.canvas._undo,
                    window.canvas._redo,window.dirty)==before
            assert studio.get_asset(identifier)==saved
            window.canvas.hidden_objects.add("selected")
            assert window.canvas._current_derived_aabb() is None
            window._preview_derived_aabb()
            assert window._job is None and window.canvas._derived_view is None
            window.canvas.hidden_objects.clear()
            window.canvas.locked_objects.clear()
            window._preview_derived_aabb();idle()
            assert window.canvas._current_derived_aabb() is not None
            window.overlay.setCurrentIndex(window.overlay.findData("POLYGON"))
            assert window.canvas._current_derived_aabb() is None
            assert studio.get_asset(identifier)==saved
        finally:
            if window._job is not None:
                window._job.control.cancel()
                window._job.wait(10000)
                app.processEvents()
            window.close()
            window.deleteLater()
            app.processEvents()


@pytest.mark.parametrize("mode",["OBB","AABB_OBB","SEMANTIC_MAP"])
def test_eng_r3_development_selector_actual_worker(tmp_path,monkeypatch,mode):
    import copy,time
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QTest
    from desktop.client_shell import ClientWindow
    from backend.studio.cv2d_revision_draft import save_runtime_geometry_draft
    from backend.studio.cv2d_policy_authority import publish
    monkeypatch.setenv("MLF_DEV_DERIVED_VIEWS","1")
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,claim=setup(tmp_path,studio,session,authority)
        p,_,facts=claim;sha=publish(authority,"taxonomy-admin-plants",p)
        obj={"id":"region","categoryId":"PL-DAMAGE","points":[[5,3],[22,3],[22,12],[5,12]]}
        saved=save_runtime_geometry_draft(studio,session,authority,identifier,draft["revision"],
               [obj],[(p,sha,facts)],{"region":{"intent":"REGION_CONTOUR","sourceTool":"DRAW"}},migrate=True)["asset"]
        window=ClientWindow(studio,session,authority)
        errors=[]
        monkeypatch.setattr(window,"show_error",lambda exc:errors.append(str(exc)))
        def idle():
            deadline=time.monotonic()+30
            while time.monotonic()<deadline:
                app.processEvents();worker_tick(10)
                if window._job is None and not window._derived_timer.isActive() and not window._derived_refresh_pending:break
            assert window._job is None and not errors,errors
        try:
            window.show();window.open_page(window.editor_page);window.load_asset(identifier)
            window.object_list.setCurrentRow(0)
            before=copy.deepcopy((window.canvas._history_state(),window.canvas._undo,window.canvas._redo,window.dirty))
            assert window.overlay.findData(mode)>=0
            window.overlay.setCurrentIndex(window.overlay.findData(mode));idle()
            result=window.canvas._current_derived_view()
            assert result is not None
            if mode=="SEMANTIC_MAP":
                assert result["stats"]["classPixels"]["PL-DAMAGE"]==153
                assert result["stats"]["ignorePixels"]==64*48-153
                assert result["displaySize"]==[64,48]
                assert sum(tile.width()*tile.height() for _,_,tile in result["tiles"])==64*48
                assert result["tiles"][0][2].pixelColor(5,3)!=result["tiles"][0][2].pixelColor(0,0)
                window.canvas.hidden_objects.add("region")
                assert window.canvas._current_derived_view()["stats"]==result["stats"]
                window.canvas.hidden_objects.clear()
            else:
                assert result["obb"]["area"]==pytest.approx(153)
                if mode=="AABB_OBB":assert result["aabb"]["cocoXYWH"]==[5,3,17,9]
            window.canvas.grab()
            assert (window.canvas._history_state(),window.canvas._undo,window.canvas._redo,window.dirty)==before
            assert studio.get_asset(identifier)==saved
            window.overlay.setCurrentIndex(window.overlay.findData("POLYGON"));idle()
            assert window.canvas._current_derived_view() is None
        finally:
            window._derived_timer.stop()
            window._derived_refresh_pending=False
            if window._job is not None:
                window._job.control.cancel();window._job.wait(10000);app.processEvents()
            window.close();window.deleteLater();app.processEvents()


def test_eng_c0_versioned_rectangle_reopen_retains_edit_provenance(tmp_path):
    from backend.studio.cv2d_geometry import rectangle_points,rectangle_edit,rectangle_bounds
    from backend.studio.cv2d_revision_draft import save_runtime_geometry_draft,runtime_geometry_state
    from backend.studio.cv2d_policy_authority import publish
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    workspace=workspace_for(authority.root,session)
    with Studio(workspace) as studio:
        identifier,draft,claim=setup(tmp_path,studio,session,authority)
        p,_,facts=claim;sha=publish(authority,"taxonomy-admin-plants",p)
        claims=[(p,sha,facts)]
        obj={"id":"box","categoryId":"PL-DAMAGE","points":rectangle_points((5,3),(22,12),64,48)}
        intent={"box":{"intent":"AXIS_ALIGNED_BOUND","sourceTool":"BOX"}}
        saved=save_runtime_geometry_draft(studio,session,authority,identifier,draft["revision"],
                                         [obj],claims,intent,migrate=True)["asset"]
    with Studio(workspace) as studio:
        assert studio.get_asset(identifier)==saved
        version,orig,present=runtime_geometry_state(studio,session,authority,identifier,
                                          saved["revision"],include_presence=True)
        assert (version,orig,present)==(8,intent,True)
        bounds=rectangle_bounds(saved["objects"][0],orig["box"],64,48)
        assert bounds==(5.,3.,22.,12.)
        edited=dict(saved["objects"][0],points=rectangle_edit(bounds,"SE",(22,12),(25,15),64,48))
        revised=save_runtime_geometry_draft(studio,session,authority,identifier,saved["revision"],
                                            [edited],claims,intent)["asset"]
        assert revised["revision"]==saved["revision"]+1
        assert rectangle_bounds(revised["objects"][0],orig["box"],64,48)==(5.,3.,25.,15.)
        assert runtime_geometry_state(studio,session,authority,identifier,revised["revision"],
                                      include_presence=True)==(8,intent,True)


def test_eng_c1_ellipse_actual_worker_versioned_draft(tmp_path,monkeypatch,close_test_editor):
    import time
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication,QMessageBox
    from desktop.client_shell import ClientWindow
    from backend.studio.cv2d_revision_draft import save_runtime_geometry_draft,runtime_geometry_state
    from backend.studio.cv2d_policy_authority import publish
    monkeypatch.setenv("MLF_DEV_ELLIPSE","1")
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,claim=setup(tmp_path,studio,session,authority)
        p,_,facts=claim;sha=publish(authority,"taxonomy-admin-plants",p)
        claims=[(p,sha,facts)]
        saved=save_runtime_geometry_draft(studio,session,authority,identifier,draft["revision"],
                                         [],claims,{},migrate=True)["asset"]
        w=ClientWindow(studio,session,authority)
        errors=[]
        monkeypatch.setattr(w,"show_error",lambda exc:errors.append(str(exc)))
        monkeypatch.setattr(QMessageBox,"question",lambda *a,**k:QMessageBox.StandardButton.Yes)
        try:
            w.show();w.open_page(w.editor_page);w.load_asset(identifier)
            w.category.setCurrentIndex(w.category.findData("PL-DAMAGE"))
            w.select_tool("ELLIPSE")
            app.processEvents()
            a=w.canvas.map_point((5,5)).toPoint();b=w.canvas.map_point((40,30)).toPoint()
            QTest.mousePress(w.canvas,Qt.MouseButton.LeftButton,pos=a)
            assert w.canvas.pointer_capture_active()
            QTest.mouseMove(w.canvas,b)
            assert not w.canvas.objects
            QTest.mouseRelease(w.canvas,Qt.MouseButton.LeftButton,pos=b)
            deadline=time.monotonic()+30
            while w._job is not None and time.monotonic()<deadline:
                app.processEvents();worker_tick(10)
            assert w._job is None and not errors,errors
            assert len(w.canvas.objects)==1 and len(w.canvas._undo)==1
            obj=w.canvas.objects[0]
            intent={obj["id"]:{"intent":"APPROXIMATE_REGION","sourceTool":"ELLIPSE"}}
            assert w.canvas.geometry_intent==intent and w.dirty
            assert studio.get_asset(identifier)==saved
            w.canvas.undo();assert w.canvas.objects==[]
            w.canvas.redo();assert w.canvas.geometry_intent==intent
            revised=save_runtime_geometry_draft(studio,session,authority,identifier,saved["revision"],
                       w.canvas.objects,claims,intent)["asset"]
            w.load_asset(identifier)
            assert w.canvas.objects==revised["objects"] and w.canvas.geometry_intent==intent and not w.dirty
            assert runtime_geometry_state(studio,session,authority,identifier,revised["revision"],
                     include_presence=True)==(8,intent,True)
        finally:
            if w._job is not None:
                w._job.control.cancel();w._job.wait(10000);app.processEvents()
            close_test_editor(w)


def test_eng_c2_freehand_actual_worker_and_versioned_save(tmp_path,monkeypatch,close_test_editor):
    import time
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication,QMessageBox
    from desktop.client_shell import ClientWindow
    from backend.studio.cv2d_revision_draft import save_runtime_geometry_draft,runtime_geometry_state
    from backend.studio.cv2d_policy_authority import publish
    monkeypatch.setenv("MLF_DEV_FREEHAND","1")
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,claim=setup(tmp_path,studio,session,authority)
        p,_,facts=claim;sha=publish(authority,"taxonomy-admin-plants",p)
        claims=[(p,sha,facts)]
        saved=save_runtime_geometry_draft(studio,session,authority,identifier,draft["revision"],
                                         [],claims,{},migrate=True)["asset"]
        w=ClientWindow(studio,session,authority)
        errors=[]
        monkeypatch.setattr(w,"show_error",lambda exc:errors.append(str(exc)))
        monkeypatch.setattr(QMessageBox,"question",lambda *a,**k:QMessageBox.StandardButton.Yes)
        try:
            w.show();w.open_page(w.editor_page);w.load_asset(identifier)
            w.category.setCurrentIndex(w.category.findData("PL-DAMAGE"))
            w.select_tool("FREEHAND");app.processEvents()
            points=[w.canvas.map_point(p).toPoint() for p in ((5,5),(40,5),(40,30),(5,30),(5,5))]
            QTest.mousePress(w.canvas,Qt.MouseButton.LeftButton,pos=points[0])
            assert w.canvas.pointer_capture_active() and not w.canvas.can_undo()
            for pos in points[1:-1]:QTest.mouseMove(w.canvas,pos)
            assert not w.canvas.objects
            QTest.mouseRelease(w.canvas,Qt.MouseButton.LeftButton,pos=points[-1])
            deadline=time.monotonic()+30
            while w._job is not None and time.monotonic()<deadline:
                app.processEvents();worker_tick(10)
            assert w._job is None and not errors,errors
            assert len(w.canvas.objects)==1 and len(w.canvas._undo)==1
            obj=w.canvas.objects[0]
            intent={obj["id"]:{"intent":"REGION_CONTOUR","sourceTool":"FREEHAND"}}
            assert w.canvas.geometry_intent==intent and w.dirty
            assert studio.get_asset(identifier)==saved
            w.canvas.undo();assert not w.canvas.objects
            w.canvas.redo();assert w.canvas.geometry_intent==intent
            revised=save_runtime_geometry_draft(studio,session,authority,identifier,saved["revision"],
                       w.canvas.objects,claims,intent)["asset"]
            w.load_asset(identifier)
            assert w.canvas.objects==revised["objects"] and w.canvas.geometry_intent==intent and not w.dirty
            assert runtime_geometry_state(studio,session,authority,identifier,revised["revision"],
                     include_presence=True)==(8,intent,True)
        finally:
            if w._job is not None:
                w._job.control.cancel();w._job.wait(10000);app.processEvents()
            close_test_editor(w)


def test_eng_c3_manual_obb_versioned_save_reopen_edit(tmp_path):
    import math
    from backend.studio.cv2d_geometry import manual_obb_points,manual_obb_frame,manual_obb_edit
    from backend.studio.cv2d_revision_draft import save_runtime_geometry_draft,runtime_geometry_state
    from backend.studio.cv2d_policy_authority import publish
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    workspace=workspace_for(authority.root,session)
    with Studio(workspace) as studio:
        identifier,draft,claim=setup(tmp_path,studio,session,authority)
        p,_,facts=claim;sha=publish(authority,"taxonomy-admin-plants",p)
        claims=[(p,sha,facts)]
        frame=(32.,24.,20.,10.,math.radians(30))
        obj={"id":"manual","categoryId":"PL-DAMAGE","points":manual_obb_points(frame,64,48)}
        intent={"manual":{"intent":"ORIENTED_BOUND","sourceTool":"OBB"}}
        saved=save_runtime_geometry_draft(studio,session,authority,identifier,draft["revision"],
                                         [obj],claims,intent,migrate=True)["asset"]
    with Studio(workspace) as studio:
        assert studio.get_asset(identifier)==saved
        version,orig,present=runtime_geometry_state(studio,session,authority,identifier,
                                          saved["revision"],include_presence=True)
        assert (version,orig,present)==(8,intent,True)
        recovered=manual_obb_frame(saved["objects"][0],orig["manual"],64,48)
        assert recovered==pytest.approx(frame)
        moved=manual_obb_edit(recovered,"MOVE",(32,24),(35,26),64,48)
        edited=dict(saved["objects"][0],points=manual_obb_points(moved,64,48))
        revised=save_runtime_geometry_draft(studio,session,authority,identifier,saved["revision"],
                                            [edited],claims,intent)["asset"]
        assert revised["revision"]==saved["revision"]+1
        assert manual_obb_frame(revised["objects"][0],orig["manual"],64,48)==pytest.approx(moved)
        assert runtime_geometry_state(studio,session,authority,identifier,revised["revision"],
                                      include_presence=True)==(8,intent,True)


@pytest.mark.parametrize("kind",["CLASSIFICATION","REBIND"])
def test_rq_versioned_taxonomy_mutation_atomic(tmp_path,kind):
    import json
    from backend.studio.cv2d_revision_draft import save_runtime_geometry_draft,save_runtime_semantic_draft,runtime_geometry_state
    from backend.studio.cv2d_policy_authority import publish
    from backend.studio.project_taxonomy import snapshot_bytes,TAXONOMY_ADMINS
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    admin=next(k for k,v in TAXONOMY_ADMINS.items() if v==session.project_id)
    registry=TaxonomyAuthority(authority)
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,_=setup(tmp_path,studio,session,authority)
        cache=TaxonomyCache(studio,session,authority)
        d,t=registry.current(session)
        p=build_policy(d,t,"OBJECT_DETECTION",domain="rq-taxonomy",guideline_version="1",guideline_text="Bounds")
        sha=publish(authority,admin,p)
        facts={"objectCoverage":"COMPLETE","negativeConfirmed":False}
        obj={"id":"box","categoryId":"PL-DAMAGE","points":[[2,2],[13,2],[13,13],[2,13]]}
        intent={"box":{"intent":"AXIS_ALIGNED_BOUND","sourceTool":"BOX"}}
        old=save_runtime_geometry_draft(studio,session,authority,identifier,draft["revision"],
                                        [obj],[(p,sha,facts)],intent,migrate=True)["asset"]
        bound=studio.material_binding(identifier)
        if kind=="REBIND":
            row,(_,raw)=registry.admin_current(admin)
            snapshot=json.loads(raw);snapshot["taxonomyVersion"]="2.0.0"
            registry.activate(admin,row["generation"],snapshot_bytes(snapshot))
            d,t=registry.current(session);cache.store(d,t)
            p=build_policy(d,t,"OBJECT_DETECTION",domain="rq-taxonomy",guideline_version="2",guideline_text="New bounds")
            sha=publish(authority,admin,p,expected_sha=sha)
            payload=(["PL-LEAF"],{"PL-DAMAGE":"PL-DAMAGE"})
        else:
            payload=[]
        claims=[(p,sha,facts)]
        def fail():raise RuntimeError("injected classification publication failure")
        with pytest.raises(RuntimeError,match="injected classification"):
            save_runtime_semantic_draft(studio,session,authority,identifier,old["revision"],claims,
                mutation=(kind,payload),taxonomy_cache=cache,before_commit=fail)
        assert studio.get_asset(identifier)==old
        assert studio.material_binding(identifier)==bound
        assert runtime_geometry_state(studio,session,authority,identifier,old["revision"])==(8,intent)
        result=save_runtime_semantic_draft(studio,session,authority,identifier,old["revision"],claims,
                     mutation=(kind,payload),taxonomy_cache=cache)
        new=result["asset"]
        assert new["revision"]==old["revision"]+1 and new["objects"]==old["objects"]
        assert runtime_geometry_state(studio,session,authority,identifier,new["revision"])==(8,intent)
        assert not result["trainingEligible"]
        with transaction(studio.db_path) as db:
            from backend.studio.workspace_restore import verify_database
            verify_database(db,allow_candidate_v8=True)
            assert db.execute("SELECT COUNT(*) FROM geometry_intent_evidence WHERE asset_id=?",(identifier,)).fetchone()[0]==2


def test_rq_derived_authority_proof_rejects_policy_supersession(tmp_path):
    from backend.studio.cv2d_preview import derived_authority_proof,verify_derived_authority_proof
    from backend.studio.cv2d_policy_authority import publish
    from backend.studio.project_taxonomy import parse_snapshot,TAXONOMY_ADMINS
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    admin=next(k for k,v in TAXONOMY_ADMINS.items() if v==session.project_id)
    d,t=TaxonomyAuthority(authority).current(session)
    p=build_policy(d,t,"OBJECT_DETECTION",domain="rq-view",guideline_version="1",guideline_text="Bounds")
    sha=publish(authority,admin,p)
    proof=derived_authority_proof(session,authority,parse_snapshot(d,t))
    verify_derived_authority_proof(session,authority,proof)
    new=build_policy(d,t,"OBJECT_DETECTION",domain="rq-view",guideline_version="2",guideline_text="Revised bounds")
    publish(authority,admin,new,expected_sha=sha)
    with pytest.raises(ValueError,match="CV2D_DERIVED_AUTHORITY_SUPERSEDED"):
        verify_derived_authority_proof(session,authority,proof)


def test_rq_runtime_known_chain_gap_fails_read_and_write(tmp_path):
    import sqlite3
    from contextlib import closing
    from backend.studio.cv2d_revision_draft import save_runtime_geometry_draft,runtime_geometry_state
    from backend.studio.cv2d_policy_authority import publish
    from backend.studio.project_taxonomy import TAXONOMY_ADMINS
    from backend.studio.db import geometry_intent_schema_statements
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    admin=next(k for k,v in TAXONOMY_ADMINS.items() if v==session.project_id)
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,claim=setup(tmp_path,studio,session,authority)
        p,_,facts=claim;sha=publish(authority,admin,p)
        task=[(p,sha,facts)]
        first=save_runtime_geometry_draft(studio,session,authority,identifier,draft["revision"],
                                        [],task,{},migrate=True)["asset"]
        middle=save_runtime_geometry_draft(studio,session,authority,identifier,first["revision"],
                                        [],task,{})["asset"]
        last=save_runtime_geometry_draft(studio,session,authority,identifier,middle["revision"],
                                        [],task,{})["asset"]
        assert runtime_geometry_state(studio,session,authority,identifier,last["revision"])==(8,{})
        # Deliberate external damage of the test fixture, restoring exact DDL;
        # surviving first and last sidecars cannot conceal a middle gap.
        with closing(sqlite3.connect(studio.db_path)) as db:
            db.execute("DROP TRIGGER geometry_intent_no_delete")
            db.execute("DELETE FROM geometry_intent_evidence WHERE asset_id=? AND revision=?",
                       (identifier,middle["revision"]))
            db.execute(geometry_intent_schema_statements()["geometry_intent_no_delete"])
            db.commit()
        with pytest.raises(ValueError,match="Geometry Intent lifecycle gap"):
            runtime_geometry_state(studio,session,authority,identifier,last["revision"])
        with pytest.raises(ValueError,match="Geometry Intent lifecycle gap"):
            save_runtime_geometry_draft(studio,session,authority,identifier,last["revision"],[],task,{})
        assert studio.get_asset(identifier)==last


@pytest.mark.parametrize("mode,expected_intent",[
    ("BOX","AXIS_ALIGNED_BOUND"),("ELLIPSE","APPROXIMATE_REGION"),
    ("FREEHAND","REGION_CONTOUR"),("OBB","ORIENTED_BOUND"),
])
def test_rq_integrated_geometry_rail_actual_save_reopen(tmp_path,monkeypatch,mode,expected_intent,close_test_editor):
    """All agreed controls coexist; exercise real rail, gesture, history and Save.

    The five development gates remain explicit. This is not release admission.
    """
    import copy
    import time
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication,QDialog,QMessageBox
    from desktop.client_shell import ClientWindow
    from desktop.cv2d_task_dialog import TaskFactsDialog
    from backend.studio.cv2d_revision_draft import save_runtime_geometry_draft,runtime_geometry_state
    from backend.studio.cv2d_policy_authority import publish

    for flag in ("RECTANGLE","ELLIPSE","FREEHAND","OBB","DERIVED_VIEWS"):
        monkeypatch.setenv("MLF_DEV_"+flag,"1")
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    workspace=workspace_for(authority.root,session)
    errors=[]
    dialogs=[]
    def confirm(dialog):
        dialogs.append(True)
        dialog.fields["objectCoverage"].setCurrentText("COMPLETE")
        dialog.fields["negativeConfirmed"].setChecked(False)
        dialog.accept()
        return QDialog.DialogCode.Accepted
    monkeypatch.setattr(TaskFactsDialog,"exec",confirm)
    monkeypatch.setattr(QMessageBox,"question",lambda *a,**k:QMessageBox.StandardButton.Yes)
    with Studio(workspace) as studio:
        identifier,draft,_=setup(tmp_path,studio,session,authority)
        d,t=TaxonomyAuthority(authority).current(session)
        policy=build_policy(d,t,"OBJECT_DETECTION",domain="integrated-geometry-rail",
                            guideline_version="1",guideline_text="Verify target object bounds.")
        sha=publish(authority,"taxonomy-admin-plants",policy)
        saved=save_runtime_geometry_draft(studio,session,authority,identifier,draft["revision"],
                    [],[(policy,sha,{"objectCoverage":"UNKNOWN","negativeConfirmed":False})],{},migrate=True)["asset"]
        window=ClientWindow(studio,session,authority)
        monkeypatch.setattr(window,"show_error",lambda exc:errors.append(str(exc)))
        window.canvas.editFailed=lambda exc:errors.append(str(exc))
        window.canvas.editBlocked.connect(errors.append)
        def idle():
            deadline=time.monotonic()+30
            while window._job is not None and time.monotonic()<deadline:
                app.processEvents()
                worker_tick(10)
            assert window._job is None and not errors,errors
        try:
            window.resize(1440,900)
            window.show()
            window.open_page(window.editor_page)
            window.load_asset(identifier)
            app.processEvents()
            assert window.canvas.intent_enabled
            assert "drag" in window.tool_buttons["BOX"].toolTip()
            assert set(window.tool_buttons)=={"DRAW","BOX","ELLIPSE","FREEHAND","OBB","MOVE",
                "INSERT","DELETE","BRUSH","ERASER","AI_POS","AI_NEG","AI_BOX"}
            assert all(window.overlay.findData(v)>=0 for v in ("AABB","OBB","AABB_OBB","SEMANTIC_MAP"))
            assert window.category.findData("PL-DAMAGE")>=0
            window.category.setCurrentIndex(window.category.findData("PL-DAMAGE"))
            # Full toolkit in one rail: every fixed-size control must be
            # reachable at both supported logical window sizes.
            from desktop.studio_icons import BUTTON_SIZE
            from PySide6.QtCore import QPoint,QRect
            scroll=window.tool_rail_scroll
            assert scroll is not None and scroll.widget() is window.tool_rail
            rail_buttons=(*window.tool_buttons.values(),window.midpoints_btn,
                          window.contour_ai_btn,window.contour_contrast_btn)
            assert len(rail_buttons)==16
            if __import__("os").environ.get("QT_SCALE_FACTOR")=="2":
                assert window.canvas.devicePixelRatioF()>=2
            for width,height in ((1280,800),(1440,900)):
                window.resize(width,height)
                app.processEvents()
                assert window.width()<=width and window.height()<=height
                assert window.canvas.width()>0 and window.canvas.height()>0
                for control in rail_buttons:
                    assert control.width()==BUTTON_SIZE and control.height()==BUTTON_SIZE
                    assert control.accessibleName() and control.toolTip()
                    scroll.ensureWidgetVisible(control,0,0)
                    app.processEvents()
                    target=QRect(control.mapTo(scroll.viewport(),QPoint(0,0)),control.size())
                    assert scroll.viewport().rect().contains(target),control.accessibleName()
            # New shortcuts are canvas-only; selection still uses the rail
            # command and versioned workspace guard.
            keys={"ELLIPSE":Qt.Key.Key_C,"FREEHAND":Qt.Key.Key_L,"OBB":Qt.Key.Key_O}
            for code,key in keys.items():
                window.canvas.setFocus()
                QTest.keyClick(window.canvas,key)
                assert window.canvas.tool_mode==code and window.tool_buttons[code].isChecked()
                assert window.tool_labels[code][1] in ("C","L","O")
            button=window.tool_buttons[mode]
            scroll.ensureWidgetVisible(button,0,0)
            app.processEvents()
            assert button.isVisible() and button.isEnabled()
            QTest.mouseClick(button,Qt.MouseButton.LeftButton)
            assert window.canvas.tool_mode==mode and button.isChecked()
            assert sum(b.isChecked() for b in window.tool_buttons.values())==1
            points=[(5,5),(40,5),(40,30),(5,30),(5,5)] if mode=="FREEHAND" else [(5,5),(40,30)]
            positions=[window.canvas.map_point(p).toPoint() for p in points]
            QTest.mousePress(window.canvas,Qt.MouseButton.LeftButton,pos=positions[0])
            assert window.canvas.pointer_capture_active()
            for pos in positions[1:]:
                QTest.mouseMove(window.canvas,pos)
            assert not window.canvas.objects and studio.get_asset(identifier)==saved
            QTest.mouseRelease(window.canvas,Qt.MouseButton.LeftButton,pos=positions[-1])
            idle()
            assert len(window.canvas.objects)==1 and len(window.canvas._undo)==1
            expected_objects=copy.deepcopy(window.canvas.objects)
            intent={expected_objects[0]["id"]:{"intent":expected_intent,"sourceTool":mode}}
            assert window.canvas.geometry_intent==intent and window.dirty
            assert studio.get_asset(identifier)==saved
            assert window.undo_btn.isEnabled()
            QTest.mouseClick(window.undo_btn,Qt.MouseButton.LeftButton)
            assert not window.canvas.objects and not window.canvas.geometry_intent
            assert not window.dirty and window.redo_btn.isEnabled()
            QTest.mouseClick(window.redo_btn,Qt.MouseButton.LeftButton)
            assert window.canvas.objects==expected_objects and window.canvas.geometry_intent==intent
            assert window.dirty and window.save_btn.isEnabled()
            QTest.mouseClick(window.save_btn,Qt.MouseButton.LeftButton)
            idle()
            assert len(dialogs)==1
            revised=studio.get_asset(identifier)
            assert revised["revision"]==saved["revision"]+1 and revised["status"]=="DRAFT"
            assert revised["objects"]==expected_objects
            assert runtime_geometry_state(studio,session,authority,identifier,revised["revision"],
                        include_presence=True)==(8,intent,True)
            assert not window.dirty and not window.save_btn.isEnabled()
            window.load_asset(identifier)
            assert window.canvas.objects==expected_objects
            assert window.canvas.geometry_intent==window.canvas.saved_geometry_intent==intent
            assert not window.draft_changed()
        finally:
            if window._job is not None:
                window._job.control.cancel()
                window._job.wait(10000)
                app.processEvents()
            close_test_editor(window)
    # New Studio and ClientWindow, not a reload of the same editor instance.
    with Studio(workspace) as studio:
        assert studio.get_asset(identifier)==revised
        assert runtime_geometry_state(studio,session,authority,identifier,revised["revision"],
                    include_presence=True)==(8,intent,True)
        window=ClientWindow(studio,session,authority)
        monkeypatch.setattr(window,"show_error",lambda exc:errors.append(str(exc)))
        window.canvas.editFailed=lambda exc:errors.append(str(exc))
        window.canvas.editBlocked.connect(errors.append)
        try:
            window.resize(1440,900);window.show();window.open_page(window.editor_page)
            window.load_asset(identifier)
            app.processEvents()
            assert window.canvas.objects==expected_objects
            assert window.canvas.geometry_intent==window.canvas.saved_geometry_intent==intent
            assert not window.dirty and not window.canvas._undo and not window.canvas._redo
            # Re-edit a proven manual figure after full reopen using the same rail.
            # Ellipse/Lasso are canonical Polygon/RLE, not reconstructed primitives.
            if mode in ("BOX","OBB"):
                window.object_list.setCurrentRow(0)
                window.select_tool(mode)
                if mode=="BOX":
                    bounds=window.canvas.selected_box_bounds()
                    assert bounds is not None
                    x,y,u,v=bounds
                    start=window.canvas.map_point((u,(y+v)/2)).toPoint()
                    target=window.canvas.map_point((u+5,(y+v)/2)).toPoint()
                    assert window.box_info.isVisible()
                    # Independent corner extrema, not the Inspector formatter's geometry helper.
                    xs,ys=zip(*expected_objects[0]["points"])
                    want=(min(xs),min(ys),max(xs)-min(xs),max(ys)-min(ys))
                    for label,value in zip(("X","Y","W","H"),want):
                        assert f"{label} {value:.2f}" in window.box_info.text()
                    assert f"S {want[2]*want[3]:.2f}" in window.box_info.text()
                else:
                    frame=window.canvas.selected_obb_frame()
                    assert frame is not None
                    start=window.canvas.obb_screen_handles(frame)["E"].toPoint()
                    target=window.canvas.map_point((frame[0]+frame[2]/2+5,frame[1])).toPoint()
                    assert window.obb_info.isVisible()
                    import math
                    a,b,_,d=expected_objects[0]["points"]
                    bw=math.dist(a,b);bh=math.dist(a,d)
                    cx=sum(p[0] for p in expected_objects[0]["points"])/4
                    cy=sum(p[1] for p in expected_objects[0]["points"])/4
                    angle=math.degrees(math.atan2(b[1]-a[1],b[0]-a[0]))
                    assert f"C ({cx:.2f}, {cy:.2f})" in window.obb_info.text()
                    assert f"W {bw:.2f}" in window.obb_info.text()
                    assert f"H {bh:.2f}" in window.obb_info.text()
                    assert f"{angle:.2f}°" in window.obb_info.text()
                    assert f"S {bw*bh:.2f}" in window.obb_info.text()
                QTest.mousePress(window.canvas,Qt.MouseButton.LeftButton,pos=start)
                assert window.canvas._box_gesture["handle"]=="E"
                QTest.mouseMove(window.canvas,target)
                assert window.canvas.objects==expected_objects
                QTest.mouseRelease(window.canvas,Qt.MouseButton.LeftButton,pos=target)
                idle()
                assert window.canvas.objects!=expected_objects and window.canvas.geometry_intent==intent
                edited=copy.deepcopy(window.canvas.objects)
                QTest.mouseClick(window.undo_btn,Qt.MouseButton.LeftButton)
                assert window.canvas.objects==expected_objects and not window.dirty
                QTest.mouseClick(window.redo_btn,Qt.MouseButton.LeftButton)
                assert window.canvas.objects==edited and window.dirty
                QTest.mouseClick(window.save_btn,Qt.MouseButton.LeftButton)
                idle()
                assert len(dialogs)==2
                previous=revised
                revised=studio.get_asset(identifier)
                assert revised["revision"]==previous["revision"]+1
                assert revised["objects"]==edited and not window.dirty
                assert runtime_geometry_state(studio,session,authority,identifier,revised["revision"],
                            include_presence=True)==(8,intent,True)
                # New verified shape selection reveals its properties once;
                # routine refresh and F11 must preserve a manual close.
                info=window.box_info if mode=="BOX" else window.obb_info
                assert window.inspector_btn.isChecked() and info.isVisible()
                window.inspector_btn.click()
                window.update_object_actions()
                assert not window.inspector_btn.isChecked() and not info.isVisible()
                window.focus_btn.click()
                window.object_list.setCurrentRow(-1)
                window.object_list.setCurrentRow(0)
                window.update_object_actions()
                assert not window.right_panel.isVisible()
                window.focus_btn.click()
                assert not window.inspector_btn.isChecked() and not info.isVisible()
                window.object_list.setCurrentRow(-1)
                window.object_list.setCurrentRow(0)
                app.processEvents()
                assert window.inspector_btn.isChecked() and info.isVisible()
                assert studio.get_asset(identifier)==revised and not window.dirty
        finally:
            if window._job is not None:
                window._job.control.cancel()
                window._job.wait(10000)
                app.processEvents()
            close_test_editor(window)
    with Studio(workspace) as studio:
        assert studio.get_asset(identifier)==revised
        assert runtime_geometry_state(studio,session,authority,identifier,revised["revision"],
                    include_presence=True)==(8,intent,True)


def test_rq_native_derived_sequence_and_legacy_feedback(tmp_path,monkeypatch,close_test_editor):
    import copy,time
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QTest
    from desktop.client_shell import ClientWindow
    from backend.studio.cv2d_revision_draft import save_runtime_geometry_draft
    from backend.studio.cv2d_policy_authority import publish
    for flag in ("RECTANGLE","ELLIPSE","FREEHAND","OBB","DERIVED_VIEWS"):
        monkeypatch.setenv("MLF_DEV_"+flag,"1")
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,claim=setup(tmp_path,studio,session,authority)
        window=ClientWindow(studio,session,authority)
        errors=[]
        monkeypatch.setattr(window,"show_error",lambda exc:errors.append(str(exc)))
        def idle():
            deadline=time.monotonic()+30
            while time.monotonic()<deadline:
                app.processEvents();worker_tick(10)
                if window._job is None and not window._derived_timer.isActive() and not window._derived_refresh_pending:
                    break
            assert window._job is None and not window._derived_timer.isActive()
            assert not window._derived_refresh_pending and not errors,errors
        try:
            window.resize(1440,900);window.show();window.open_page(window.editor_page)
            window.load_asset(identifier)
            app.processEvents()
            assert not window.canvas.intent_enabled
            assert "drag" in window.tool_buttons["BOX"].toolTip()
            assert all(window.tool_buttons[m].isEnabled() for m in ("ELLIPSE","FREEHAND","OBB"))
            window.select_tool("ELLIPSE")
            assert window.canvas.tool_mode=="ELLIPSE" and not window.canvas.geometry_intent
            p,_,facts=claim
            sha=publish(authority,"taxonomy-admin-plants",p)
            obj={"id":"region","categoryId":"PL-DAMAGE","points":[[5,3],[22,3],[22,12],[5,12]]}
            saved=save_runtime_geometry_draft(studio,session,authority,identifier,draft["revision"],
                        [obj],[(p,sha,facts)],{"region":{"intent":"REGION_CONTOUR","sourceTool":"DRAW"}},migrate=True)["asset"]
            window.load_asset(identifier)
            window.category.setCurrentIndex(window.category.findData("PL-DAMAGE"))
            window.object_list.setCurrentRow(0)
            window.select_tool("DRAW")
            assert window.canvas.intent_enabled and "drag" in window.tool_buttons["BOX"].toolTip()
            before=copy.deepcopy((window.canvas._history_state(),window.canvas._undo,
                                  window.canvas._redo,window.dirty))
            for mode in ("AABB","OBB","AABB_OBB","SEMANTIC_MAP"):
                window.overlay.setCurrentIndex(window.overlay.findData(mode))
                idle()
                result=window.canvas._current_derived_view()
                assert result is not None and window.canvas.overlay_mode==mode
                if mode in ("AABB","AABB_OBB"):assert result["aabb"]["cocoXYWH"]==[5,3,17,9]
                if mode in ("OBB","AABB_OBB"):assert result["obb"]["area"]==pytest.approx(153)
                if mode=="SEMANTIC_MAP":
                    assert result["stats"]["classPixels"]["PL-DAMAGE"]==153
                    assert window.inspector_btn.isChecked() and window.derived_details.isVisible()
                window.canvas.grab()
                QTest.mouseClick(window.canvas,Qt.MouseButton.LeftButton,pos=window.canvas.map_point((30,30)).toPoint())
                assert not window.canvas.has_unfinished_geometry()
                assert (window.canvas._history_state(),window.canvas._undo,window.canvas._redo,window.dirty)==before
                assert studio.get_asset(identifier)==saved
            # Selecting the already-active DRAW must leave the read-only mode.
            QTest.mouseClick(window.tool_buttons["DRAW"],Qt.MouseButton.LeftButton)
            idle()
            assert window.overlay.currentData()=="POLYGON" and window.canvas.overlay_mode=="POLYGON"
            assert window.canvas._current_derived_view() is None and not window.derived_details.isVisible()
            assert (window.canvas._history_state(),window.canvas._undo,window.canvas._redo,window.dirty)==before
            assert studio.get_asset(identifier)==saved

            window.inspector_btn.click()
            assert not window.right_panel.isVisible()
            # Cancel a real derived worker at a deterministic cooperative checkpoint.
            # The wrapper delays only the kernel; the original Qt worker, journal,
            # cancel button and publication path remain in use.
            from threading import Event
            from backend.studio import cv2d_geometry
            entered=Event();release=Event()
            original=cv2d_geometry.semantic_draft_view
            def delayed(*args,**kwargs):
                entered.set()
                if not release.wait(10):raise RuntimeError("semantic test barrier timeout")
                kwargs["checkpoint"]()
                return original(*args,**kwargs)
            with monkeypatch.context() as patch:
                patch.setattr(cv2d_geometry,"semantic_draft_view",delayed)
                window.overlay.setCurrentIndex(window.overlay.findData("SEMANTIC_MAP"))
                try:
                    deadline=time.monotonic()+10
                    while not entered.is_set() and time.monotonic()<deadline:
                        app.processEvents();worker_tick(10)
                    assert entered.is_set() and window._job is not None
                    assert window.job_cancel.isEnabled()
                    QTest.mouseClick(window.job_cancel,Qt.MouseButton.LeftButton)
                finally:
                    release.set()
                idle()
                assert window.canvas._current_derived_view() is None
                assert not window.inspector_btn.isChecked() and not window.derived_details.isVisible()
            assert (window.canvas._history_state(),window.canvas._undo,window.canvas._redo,window.dirty)==before
            assert studio.get_asset(identifier)==saved
            window.overlay.setCurrentIndex(window.overlay.findData("POLYGON"))
            window.overlay.setCurrentIndex(window.overlay.findData("SEMANTIC_MAP"))
            idle()
            assert window.canvas._current_derived_view() is not None
            assert window.inspector_btn.isChecked() and window.derived_details.isVisible()
            # Supersede the exact policy while the view is displayed; action-time
            # verification must revoke it without waiting for the periodic timer.
            window._derived_authority_timer.stop()
            d,t=TaxonomyAuthority(authority).current(session)
            revised_policy=build_policy(d,t,"CLASSIFICATION",domain="material",
                         classification_mode="MULTI_LABEL",guideline_version="2",
                         guideline_text="Revised material confirmation.")
            publish(authority,"taxonomy-admin-plants",revised_policy,expected_sha=sha)
            window._check_derived_authority()
            assert window.canvas._current_derived_view() is None and not window.derived_details.isVisible()
            assert (window.canvas._history_state(),window.canvas._undo,window.canvas._redo,window.dirty)==before
            assert studio.get_asset(identifier)==saved
        finally:
            window._derived_timer.stop()
            window._derived_refresh_pending=False
            if window._job is not None:
                window._job.control.cancel();window._job.wait(10000);app.processEvents()
            close_test_editor(window)


def test_rq_semantic_conflict_navigation_native(tmp_path,monkeypatch,close_test_editor):
    import copy,time
    from PySide6.QtCore import Qt,QTimer
    from PySide6.QtWidgets import QApplication,QDialog,QListWidget,QPushButton
    from PySide6.QtTest import QTest
    from desktop.client_shell import ClientWindow
    from backend.studio.cv2d_revision_draft import save_runtime_geometry_draft
    from backend.studio.cv2d_policy_authority import publish
    monkeypatch.setenv("MLF_DEV_DERIVED_VIEWS","1")
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,claim=setup(tmp_path,studio,session,authority)
        p,_,facts=claim;sha=publish(authority,"taxonomy-admin-plants",p)
        objects=[{"id":"a","categoryId":"PL-DAMAGE","points":[[5,3],[22,3],[22,12],[5,12]]},
                 {"id":"b","categoryId":"PL-HEALTHY","points":[[17,7],[30,7],[30,20],[17,20]]}]
        intent={o["id"]:{"intent":"REGION_CONTOUR","sourceTool":"DRAW"} for o in objects}
        saved=save_runtime_geometry_draft(studio,session,authority,identifier,draft["revision"],
                    objects,[(p,sha,facts)],intent,migrate=True)["asset"]
        window=ClientWindow(studio,session,authority)
        errors=[]
        monkeypatch.setattr(window,"show_error",lambda exc:errors.append(str(exc)))
        try:
            window.resize(1440,900);window.show();window.open_page(window.editor_page)
            window.load_asset(identifier)
            window.object_list.setCurrentRow(0)
            before=copy.deepcopy((window.canvas._history_state(),window.canvas._undo,window.canvas._redo,window.dirty))
            window.overlay.setCurrentIndex(window.overlay.findData("SEMANTIC_MAP"))
            deadline=time.monotonic()+30
            while time.monotonic()<deadline:
                app.processEvents();worker_tick(10)
                if window._job is None and not window._derived_timer.isActive() and not window._derived_refresh_pending:break
            assert window._job is None and not errors,errors
            result=window.canvas._current_derived_view()
            assert result and set(result["conflict"]["objectIds"])=={"a","b"}
            assert result["conflict"]["pixelCount"]==25 and not result.get("tiles")
            assert window.derived_details.isVisible()
            assert window.inspector_btn.isChecked() and window.inspector_tabs.currentIndex()==0
            window.inspector_btn.click()
            window._update_derived_details()
            assert not window.inspector_btn.isChecked() and not window.derived_details.isVisible()
            window.focus_btn.click()
            window._update_derived_details()
            assert not window.right_panel.isVisible()
            window.focus_btn.click()
            assert not window.inspector_btn.isChecked()
            window.inspector_btn.click()
            app.processEvents()
            assert window.derived_details.isVisible()
            visited=[]
            def choose():
                dialog=QApplication.activeModalWidget()
                try:
                    assert isinstance(dialog,QDialog)
                    rows=dialog.findChild(QListWidget)
                    assert rows.count()==2
                    for i in range(rows.count()):
                        if rows.item(i).data(Qt.ItemDataRole.UserRole)=="b":
                            rows.setCurrentRow(i);break
                    assert rows.currentItem().data(Qt.ItemDataRole.UserRole)=="b"
                    button=next(b for b in dialog.findChildren(QPushButton) if b.text()=="Выбрать объект")
                    visited.append("b")
                    QTest.mouseClick(button,Qt.MouseButton.LeftButton)
                except Exception as exc:
                    errors.append(str(exc) or type(exc).__name__)
                    if isinstance(dialog,QDialog):dialog.reject()
            QTimer.singleShot(0,choose)
            QTest.mouseClick(window.derived_details,Qt.MouseButton.LeftButton)
            assert visited==["b"] and not errors,errors
            assert window.overlay.currentData()=="POLYGON"
            assert window.canvas.objects[window.canvas.selected_index]["id"]=="b"
            assert window.canvas._current_derived_view() is None
            assert (window.canvas._history_state(),window.canvas._undo,window.canvas._redo,window.dirty)==before
            assert studio.get_asset(identifier)==saved
        finally:
            window._derived_timer.stop()
            window._derived_authority_timer.stop()
            window._derived_refresh_pending=False
            if window._job is not None:
                window._job.control.cancel();window._job.wait(10000);app.processEvents()
            close_test_editor(window)


def test_rq_restore_trusted_backup_digest_rejects_removed_intent(tmp_path):
    import shutil
    from contextlib import closing
    from backend.studio.cv2d_revision_draft import save_runtime_geometry_draft
    from backend.studio.cv2d_policy_authority import publish
    from backend.studio.workspace_restore import restore_workspace
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,claim=setup(tmp_path,studio,session,authority)
        p,_,facts=claim;sha=publish(authority,"taxonomy-admin-plants",p)
        save_runtime_geometry_draft(studio,session,authority,identifier,draft["revision"],
                                    [],[(p,sha,facts)],{},migrate=True)
        backup=tmp_path/"trusted.sqlite3"
        studio.backup_workspace(backup)
    # Retain the original digest separately from the candidate being restored.
    trusted=digest(backup.read_bytes())
    damaged=tmp_path/"damaged.sqlite3"
    shutil.copyfile(backup,damaged)
    with closing(sqlite3.connect(damaged)) as db:
        ddl=db.execute("SELECT sql FROM sqlite_master WHERE name='geometry_intent_no_delete'").fetchone()[0]
        db.execute("DROP TRIGGER geometry_intent_no_delete")
        assert db.execute("DELETE FROM geometry_intent_evidence WHERE asset_id=?",(identifier,)).rowcount>0
        db.execute(ddl);db.commit()
    assert digest(damaged.read_bytes())!=trusted
    target=tmp_path/"damaged-restore"
    with pytest.raises(ValueError,match="Backup SHA-256 mismatch"):
        restore_workspace(damaged,target,trusted,allow_candidate_v8=True)
    assert not target.exists()
    valid=restore_workspace(backup,tmp_path/"valid-restore",trusted,allow_candidate_v8=True)
    assert valid["backupSha256"]==trusted and valid["status"]=="SQLITE_V8_RESTORED_LOCAL_ONLY"
    # Even if a new digest is supplied for the damaged standalone copy, the
    # physical schema cannot be presented to the restore path as legacy v7.
    downgraded=tmp_path/"downgraded-v7.sqlite3"
    shutil.copyfile(backup,downgraded)
    with closing(sqlite3.connect(downgraded)) as db:
        db.execute("PRAGMA user_version=7");db.commit()
    damaged_sha=digest(downgraded.read_bytes())
    target=tmp_path/"downgraded-v7-restore"
    with pytest.raises(ValueError,match="Geometry Intent schema/version mismatch"):
        restore_workspace(downgraded,target,damaged_sha,allow_candidate_v8=True)
    assert not target.exists()
    assert digest(downgraded.read_bytes())==damaged_sha
    assert digest(backup.read_bytes())==trusted


@pytest.mark.parametrize("mode,expected_a,expected_b", [("Protect",100,50),("Transfer",50,100),("AutoProtect",100,50)])
def test_iste_manual_candidate_actual_history_save(tmp_path,monkeypatch,mode,expected_a,expected_b,close_test_editor):
    """Actual workspace button/worker/preview/history/save; modal choices scripted."""
    import copy,time
    from PySide6.QtWidgets import QApplication,QDialog,QInputDialog,QLabel
    from PySide6.QtTest import QTest
    from PySide6.QtCore import Qt
    from desktop.client_shell import ClientWindow
    from desktop.cv2d_task_dialog import TaskFactsDialog
    from backend.studio.cv2d_revision_draft import save_runtime_geometry_draft,runtime_geometry_state
    from backend.studio.cv2d_policy_authority import publish
    from backend.studio.geometry import coco_stats
    from backend.studio.project_taxonomy import TAXONOMY_ADMINS
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,_=setup(tmp_path,studio,session,authority)
        d,t=TaxonomyAuthority(authority).current(session)
        p=build_policy(d,t,"SEMANTIC_SEGMENTATION",domain="iste",
                       guideline_version="1",guideline_text="Confirm region support.")
        admin=next(k for k,v in TAXONOMY_ADMINS.items() if v==session.project_id)
        sha=publish(authority,admin,p)
        facts=[(p,sha,{"pixelCoverage":"FOREGROUND_ONLY"})]
        objects=[{"id":"a","categoryId":"PL-DAMAGE","points":[[2,2],[12,2],[12,12],[2,12]]}]
        intent={"a":{"intent":"REGION_CONTOUR","sourceTool":"DRAW"}}
        saved=save_runtime_geometry_draft(studio,session,authority,identifier,draft["revision"],
                                           objects,facts,intent,migrate=True)["asset"]
        window=ClientWindow(studio,session,authority)
        errors=[];previews=[]
        monkeypatch.setattr(window,"show_error",lambda exc:errors.append(str(exc)))
        monkeypatch.setattr(QInputDialog,"getItem",lambda *args,**kwargs:(mode,True))
        original_exec=QDialog.exec
        def preview(dialog):
            if dialog.objectName()=="iste_exact_preview":
                previews.append(sum(1 for label in dialog.findChildren(QLabel)
                                    if label.pixmap() is not None and not label.pixmap().isNull()))
                return QDialog.DialogCode.Accepted
            return original_exec(dialog)
        monkeypatch.setattr(QDialog,"exec",preview)
        def facts_dialog(dialog):
            dialog.fields["pixelCoverage"].setCurrentText("FOREGROUND_ONLY")
            dialog.accept()
            return QDialog.DialogCode.Accepted
        monkeypatch.setattr(TaskFactsDialog,"exec",facts_dialog)
        def idle():
            deadline=time.monotonic()+30
            while window._job is not None and time.monotonic()<deadline:
                app.processEvents();worker_tick(10)
            assert window._job is None and not errors,errors
        try:
            window.resize(1440,900);window.show();window.open_page(window.editor_page)
            window.load_asset(identifier);app.processEvents()
            c=window.canvas
            before=copy.deepcopy(c._history_state())
            if mode=="AutoProtect":
                assert window.iste_protect_btn.isEnabled()
                window.iste_protect_btn.click()
                assert c.iste_guard is not None and not errors,errors
            window.category.setCurrentIndex(window.category.findData("PL-HEALTHY"))
            window.select_tool("DRAW")
            c.pending=[[7,2],[17,2],[17,12],[7,12]]
            c.pendingChanged.emit()
            assert window.iste_btn.isEnabled()
            if mode=="AutoProtect":
                assert window.finish.isEnabled()
                window.finish.click();idle()
                assert not previews
            else:
                window.iste_btn.click();idle()
                assert previews==[2]
            assert len(c._undo)==1 and not c.pending and window.dirty
            assert [coco_stats(o,64,48)["area"] for o in c.objects]==[expected_a,expected_b]
            assert studio.get_asset(identifier)==saved
            changed=copy.deepcopy(c._history_state())
            assert ("a" in c.geometry_intent)==(mode!="Transfer")
            c.undo();assert c._history_state()==before
            c.redo();assert c._history_state()==changed
            if mode=="AutoProtect":
                # The clipped rectangle is still an editable polygon. Insert a
                # midpoint on the closing edge without changing pixel support.
                assert c.objects[1].get("points") and "maskRle" not in c.objects[1]
                c.set_overlay("POLYGON",1)
                original=copy.deepcopy(c.objects[1])
                c.insert_edge_midpoint(len(original["points"])-1)
                assert len(c.objects[1]["points"])==len(original["points"])+1
                assert coco_stats(c.objects[1],64,48)["area"]==expected_b
                assert c.geometry_intent[c.objects[1]["id"]]==changed[2][original["id"]]
                c.undo();assert c._history_state()==changed
                # Translate the clipped polygon into A, but not fully into A.
                c.set_overlay("POLYGON",1)
                c.edit_vertices([[x-2,y] for x,y in original["points"]])
                assert c.objects[0]==changed[0][0]
                assert coco_stats(c.objects[1],64,48)["area"]==30
                c.undo();assert c._history_state()==changed
                # Polygon -> Brush RLE -> explicit exact Polygon recovery.
                import numpy as np
                from pycocotools import mask as cm
                from PySide6.QtWidgets import QMessageBox
                window.object_list.setCurrentRow(1)
                c.set_overlay("POLYGON",1)
                window.select_tool("BRUSH")
                c.brush_radius=1
                c.paint_stroke([[17,7]])
                assert c.objects[0]==changed[0][0]
                assert c.objects[1]["geometryType"]=="MASK"
                mask_state=copy.deepcopy(c._history_state())
                pixels=cm.decode(coco_stats(c.objects[1],64,48)["rle"])
                monkeypatch.setattr(QMessageBox,"question",lambda *args,**kwargs:QMessageBox.StandardButton.Yes)
                window.update_state()
                assert window.iste_btn.isEnabled()
                window.iste_btn.click();idle()
                assert c.objects[1].get("points") and "maskRle" not in c.objects[1]
                assert np.array_equal(cm.decode(coco_stats(c.objects[1],64,48)["rle"]),pixels)
                assert c.geometry_intent[c.objects[1]["id"]]==mask_state[2][c.objects[1]["id"]]
                c.undo();assert c._history_state()==mask_state
                c.undo();assert c._history_state()==changed
                # Open trace on the existing Canvas -> shared two-object preview.
                window.select_tool("DRAW")
                c.pending=[[12,4],[12,5],[13,5],[13,8],[12,8],[12,10]]
                c.pendingChanged.emit()
                def choose_shared(parent,title,label,items,*args):
                    if label=="Режим территории:":return "Shared Boundary",True
                    return items[0],True
                monkeypatch.setattr(QInputDialog,"getItem",choose_shared)
                assert window.iste_btn.isEnabled()
                window.iste_btn.click();idle()
                assert previews==[2] and not c.pending
                assert [coco_stats(o,64,48)["area"] for o in c.objects]==[103,47]
                original_union=np.logical_or.reduce([cm.decode(coco_stats(o,64,48)["rle"]) for o in changed[0]])
                after_masks=[cm.decode(coco_stats(o,64,48)["rle"]) for o in c.objects]
                assert np.array_equal(np.logical_or.reduce(after_masks),original_union)
                assert not np.logical_and(*after_masks).any()
                shared_state=copy.deepcopy(c._history_state())
                c.undo();assert c._history_state()==changed
                c.redo();assert c._history_state()==shared_state
                c.undo();assert c._history_state()==changed
                # Existing selected-object morphology callback uses the halo
                # runtime, then the same two-pixmap confirmation and history.
                from desktop.iste_ui import morphology_selected
                window.object_list.setCurrentRow(1);c.set_overlay("POLYGON",1)
                monkeypatch.setattr(QInputDialog,"getInt",lambda *args,**kwargs:(1,True))
                morphology_selected(window,"expand");idle()
                assert previews==[2,2] and c.objects[0]==changed[0][0]
                source_mask=cm.decode(coco_stats(changed[0][1],64,48)["rle"]).astype(bool)
                foreign=cm.decode(coco_stats(changed[0][0],64,48)["rle"]).astype(bool)
                padded=np.pad(source_mask,1)
                expected=np.logical_or.reduce([padded[1+dy:49+dy,1+dx:65+dx]
                            for dx,dy in ((0,0),(-1,0),(1,0),(0,-1),(0,1))])&~foreign
                assert np.array_equal(cm.decode(coco_stats(c.objects[1],64,48)["rle"]),expected)
                c.undo();assert c._history_state()==changed
                # Ordinary reclassification/geometry replacement cannot bypass
                # the mode. Protected bytes and history remain unchanged.
                stacks=copy.deepcopy((c._undo,c._redo))
                invalid=copy.deepcopy(c.objects)
                invalid[0]["categoryId"]="PL-HEALTHY"
                with pytest.raises(ValueError,match="ISTE"):
                    c._commit_draft(invalid)
                assert c._history_state()==changed and (c._undo,c._redo)==stacks
                c.locked_objects.add("a")
                with pytest.raises(ValueError,match="ISTE"):
                    c._commit_draft(c.objects[1:])
                c.locked_objects.clear()
                assert c._history_state()==changed
            assert window.save_btn.isEnabled()
            window.save_btn.click();idle()
            assert window.asset["revision"]==saved["revision"]+1
            assert window.asset["status"]=="DRAFT"
            assert window.canvas.objects==changed[0]
            expected_claims=window._complete_intent_claims(changed[0],changed[2])
            assert runtime_geometry_state(studio,session,authority,identifier,window.asset["revision"])==(8,expected_claims)
            window.load_asset(identifier);assert window.canvas.objects==changed[0]
            assert window.canvas.iste_guard is None
        finally:
            window._derived_timer.stop();window._derived_authority_timer.stop()
            window._derived_refresh_pending=False
            if window._job is not None:
                window._job.control.cancel();window._job.wait(10000);app.processEvents()
            close_test_editor(window)


def test_iste_guarded_writer_rejects_conflict(tmp_path):
    from backend.studio.cv2d_revision_draft import save_runtime_geometry_draft
    from backend.studio.cv2d_policy_authority import publish
    from backend.studio.project_taxonomy import TAXONOMY_ADMINS
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,_=setup(tmp_path,studio,session,authority)
        d,t=TaxonomyAuthority(authority).current(session)
        p=build_policy(d,t,"SEMANTIC_SEGMENTATION",domain="iste",guideline_version="1",
                       guideline_text="Confirm region support.")
        admin=next(k for k,v in TAXONOMY_ADMINS.items() if v==session.project_id)
        sha=publish(authority,admin,p)
        facts=[(p,sha,{"pixelCoverage":"FOREGROUND_ONLY"})]
        a={"id":"a","categoryId":"PL-DAMAGE","points":[[2.,2.],[12.,2.],[12.,12.],[2.,12.]]}
        b={"id":"b","categoryId":"PL-HEALTHY","points":[[7.,2.],[17.,2.],[17.,12.],[7.,12.]]}
        intent={"a":{"intent":"REGION_CONTOUR","sourceTool":"DRAW"}}
        saved=save_runtime_geometry_draft(studio,session,authority,identifier,draft["revision"],
                        [a],facts,intent,migrate=True)["asset"]
        with pytest.raises(ValueError,match="ISTE_CROSS_CLASS_OVERLAP"):
            save_runtime_geometry_draft(studio,session,authority,identifier,saved["revision"],
                 [a,b],facts,{**intent,"b":{"intent":"REGION_CONTOUR","sourceTool":"DRAW"}},
                 iste_policy_sha=sha)
        assert studio.get_asset(identifier)==saved
        with pytest.raises(ValueError,match="ISTE_SAVE_POLICY"):
            save_runtime_geometry_draft(studio,session,authority,identifier,saved["revision"],
                         [a],facts,intent,iste_policy_sha="stale")
        assert studio.get_asset(identifier)==saved


def test_iste_existing_region_protect_brush_and_eraser():
    """Native COCO candidate conversion, independent exact raster oracle."""
    import numpy as np
    from pycocotools import mask as cm
    from backend.studio.geometry import mask_from_array,coco_stats
    from backend.studio.cv2d_geometry import iste_region_candidate
    h,w=12,20
    a=np.zeros((h,w),np.uint8);a[:,0:8]=1
    b=np.zeros_like(a);b[2:10,10:15]=1
    def obj(identifier,category,m):
        return {"id":identifier,"categoryId":category,"geometryType":"MASK",
                "maskRle":mask_from_array(m,w,h)}
    old=[obj("a","A",a),obj("b","B",b)]
    claims={i:{"intent":"REGION_CONTOUR","sourceTool":"BRUSH"} for i in ("a","b")}
    categories={"A":"A","B":"B"}
    stroke=np.zeros_like(a);stroke[4:8,2:13]=1
    out=iste_region_candidate(old,obj("b","B",b|stroke),w,h,categories,claims,{"a"},
                              "protect",replace_existing=True,preview=False)["objects"]
    expected=(b|stroke)&~a
    assert out[0]==old[0]
    assert np.array_equal(cm.decode(coco_stats(out[1],w,h)["rle"]),expected)
    erased=expected.copy();erased[5:7,10:12]=0
    final=iste_region_candidate(out,obj("b","B",erased),w,h,categories,claims,{"a"},
                                "protect",replace_existing=True,preview=False)["objects"]
    assert final[0]==old[0]
    assert np.array_equal(cm.decode(coco_stats(final[1],w,h)["rle"]),erased)
    with pytest.raises(ValueError,match="ISTE_TARGET"):
        iste_region_candidate(old,obj("b","B",b|stroke),w,h,categories,claims,{"b"},
                              "protect",replace_existing=True,preview=False)


@pytest.mark.parametrize("kind",["rectangle","concave","hole","disconnected","diagonal"])
def test_iste_exact_polygon_recovery_or_rle(kind):
    import numpy as np
    from pycocotools import mask as cm
    from backend.studio.geometry import mask_from_array,coco_stats
    from backend.studio.cv2d_geometry import iste_recover_polygon
    h,w=12,20
    a=np.zeros((h,w),np.uint8);a[2:10,2:16]=1
    if kind=="concave":a[2:6,9:16]=0
    if kind=="hole":a[4:8,6:10]=0
    if kind=="disconnected":a[:,8:10]=0
    if kind=="diagonal":
        a[:]=0;a[2:4,2:4]=1;a[4:6,4:6]=1
    obj={"id":"a","categoryId":"A","geometryType":"MASK","maskRle":mask_from_array(a,w,h)}
    out=iste_recover_polygon(obj,w,h,{"A":"A"})
    assert out["id"]=="a" and out["categoryId"]=="A"
    assert np.array_equal(cm.decode(coco_stats(out,w,h)["rle"]),a)
    if kind in ("rectangle","concave"):
        assert "points" in out and "maskRle" not in out
    else:
        assert out==obj


def test_iste_polygon_intersections_containment_same_class():
    import numpy as np
    from pycocotools import mask as cm
    from backend.studio.geometry import coco_stats
    from backend.studio.cv2d_geometry import iste_region_candidate
    h,w=16,20;cats={"A":"A","B":"B"}
    def rect(i,c,x,y,u,v):
        return {"id":i,"categoryId":c,"points":[[x,y],[u,y],[u,v],[x,v]]}
    a=rect("a","A",2,2,12,12)
    claims={"a":{"intent":"REGION_CONTOUR","sourceTool":"DRAW"}}
    def plan(obj,mode):
        return iste_region_candidate([a],obj,w,h,cats,claims,set(),mode)["objects"]
    def raster(obj):return cm.decode(coco_stats(obj,w,h)["rle"]).astype(bool)
    inner=rect("b","B",4,4,8,8)
    assert plan(inner,"protect")==[a]
    nested=plan(inner,"transfer")
    assert nested[0]["geometryType"]=="MASK" and nested[1]==inner
    assert np.array_equal(raster(nested[0]),raster(a)&~raster(inner))
    cut=rect("b","B",6,1,8,13)
    out=plan(cut,"transfer")
    assert out[0]["geometryType"]=="MASK" and np.array_equal(raster(out[0]),raster(a)&~raster(cut))
    crossing=rect("b","B",7,2,17,12)
    for mode in ("protect","transfer"):
        out=plan(crossing,mode)
        assert all("points" in o and "maskRle" not in o for o in out)
        assert not (raster(out[0])&raster(out[1])).any()
        assert np.array_equal(raster(out[0])|raster(out[1]),raster(a)|raster(crossing))
    touching=rect("b","B",12,2,17,12)
    assert plan(touching,"protect")==[a,touching]
    same=dict(crossing,categoryId="A")
    assert plan(same,"protect")==[a,same]
    invalid=dict(crossing,points=[[7,2],[17,12],[17,2],[7,12]])
    with pytest.raises(ValueError):plan(invalid,"protect")


def test_iste_native_magnetic_logical_scale_and_hidden():
    from backend.studio.cv2d_geometry import iste_magnetic_vertex
    objects=[{"id":"a","categoryId":"A","points":[[2,2],[12,2],[12,20],[2,20]]},
             {"id":"b","categoryId":"B","points":[[14,2],[20,2],[20,20],[14,20]]}]
    point=[14.5,10.5]
    assert iste_magnetic_vertex(objects,64,48,"b",point,2,set())==[12,10.5]
    assert iste_magnetic_vertex(objects,64,48,"b",point,3,set())==point
    assert iste_magnetic_vertex(objects,64,48,"b",point,2,{"a"})==point


@pytest.mark.parametrize("mode",["protect","transfer"])
@pytest.mark.parametrize("failure",["none","preview_tamper","raw_tamper","publication"])
def test_iste_ai_pending_save_replay_and_restore(tmp_path,mode,failure):
    import copy
    import numpy as np
    from backend.studio.segmentation import Proposal,Prompts
    from backend.studio.ai_provenance import prepare_iste,iste_intent_claims
    from backend.studio.cv2d_geometry import iste_region_candidate
    from backend.studio.cv2d_revision_draft import save_runtime_geometry_draft,runtime_geometry_state
    from backend.studio.cv2d_policy_authority import publish
    from backend.studio.restore_provenance import verify
    from backend.studio.geometry import coco_stats
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    workspace=workspace_for(authority.root,session)
    with Studio(workspace) as studio:
        identifier,draft,_=setup(tmp_path,studio,session,authority)
        d,t=TaxonomyAuthority(authority).current(session)
        p=build_policy(d,t,"SEMANTIC_SEGMENTATION",domain="iste-ai",
                       guideline_version="1",guideline_text="Confirm territory support.")
        sha=publish(authority,"taxonomy-admin-plants",p)
        facts=[(p,sha,{"pixelCoverage":"FOREGROUND_ONLY"})]
        prior_claims={"a":{"intent":"REGION_CONTOUR","sourceTool":"DRAW"}}
        saved=save_runtime_geometry_draft(studio,session,authority,identifier,draft["revision"],
             [{"id":"a","categoryId":"PL-DAMAGE","points":[[2,2],[12,2],[12,12],[2,12]]}],
             facts,prior_claims,migrate=True)["asset"]
        before=saved["objects"]
        identity,_=studio.segmentation_input(identifier)
        raw=np.zeros((48,64),np.uint8);raw[2:12,7:17]=1
        proposal=Proposal.from_mask(identity,"PL-HEALTHY",raw,"grabcut","fixture-fingerprint",.8)
        prompts=Prompts(((14.,7.,1),))
        categories={"PL-DAMAGE":"A","PL-HEALTHY":"B"}
        after=iste_region_candidate(before,proposal.object(),64,48,categories,prior_claims,set(),
                 mode,proposal=proposal,prompts=prompts,expected_image=identity)["objects"]
        assert [coco_stats(o,64,48)["area"] for o in after]==([100,50] if mode=="protect" else [50,100])
        pending=prepare_iste(proposal,prompts,mode,set(),sha,before,after)
        claims=iste_intent_claims(before,after,prior_claims,proposal,prompts)
        if failure=="preview_tamper":
            pending=copy.deepcopy(pending);pending["afterSha256"]="0"*64
        elif failure=="raw_tamper":
            # Different valid raw support still satisfies the point prompt.
            # Matching before/after hashes alone must not permit acceptance.
            altered=raw.copy();altered[15:17,18:20]=1
            different=Proposal.from_mask(identity,"PL-HEALTHY",altered,"grabcut","fixture-fingerprint",.8)
            pending=copy.deepcopy(pending)
            pending["rawObject"]["maskRle"]=different.object()["maskRle"]
        def gate():
            if failure=="publication":raise RuntimeError("ISTE injected")
        def commit():
            return save_runtime_geometry_draft(studio,session,authority,identifier,saved["revision"],
                    after,facts,claims,iste_policy_sha=sha,iste_pending=pending,before_commit=gate)
        if failure!="none":
            with pytest.raises((ValueError,RuntimeError)):commit()
            assert studio.get_asset(identifier)==saved
            with transaction(studio.db_path) as db:
                assert not db.execute("SELECT 1 FROM ai_acceptance_events WHERE asset_id=?",(identifier,)).fetchone()
                for table in ("geometry_intent_evidence","cv2d_revision_drafts"):
                    assert db.execute(f"SELECT count(*) FROM {table} WHERE asset_id=?",(identifier,)).fetchone()[0]==1
            return
        result=commit();published=result["asset"]
        assert published["revision"]==saved["revision"]+1 and published["objects"]==after
        assert not result["reviewVerified"] and not result["trainingEligible"]
        assert runtime_geometry_state(studio,session,authority,identifier,published["revision"])==(8,claims)
        record=studio.ai_provenance(identifier,published["revision"])[0]
        assert record["schemaVersion"]=="LOCAL_AI_ACCEPTANCE_ISTE_1"
        assert record["iste"]==pending and record["matchesAcceptedObject"]
        assert record["iste"]["rawObject"]==proposal.object()
        with transaction(studio.db_path) as db:
            tables={row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            verify(db,tables,lambda:None)
            # A structurally valid replacement origin with a freshly computed
            # checksum must not be accepted as the original AI operation.
            import json
            from backend.studio.ai_provenance import encoded,digest,read
            key=(identifier,published["revision"])
            original=db.execute("SELECT payload,payload_sha FROM geometry_intent_evidence WHERE asset_id=? AND revision=?",key).fetchone()
            altered=json.loads(original["payload"])
            assert altered["objects"][proposal.proposal_id]["sourceTool"]=="AI_POS"
            altered["objects"][proposal.proposal_id]["sourceTool"]="AI_BOX"
            tampered=encoded(altered)
            # Simulate offline tampering beyond the normal immutable SQL
            # trigger boundary. Roll back both the mutation and trigger DDL.
            db.execute("SAVEPOINT iste_intent_tamper")
            try:
                db.execute("DROP TRIGGER geometry_intent_no_update")
                db.execute("UPDATE geometry_intent_evidence SET payload=?,payload_sha=? WHERE asset_id=? AND revision=?",
                           (tampered,digest(tampered),*key))
                with pytest.raises(ValueError,match="ISTE_AI_ACCEPTED_INTENT_MISMATCH"):
                    read(db,*key)
                with pytest.raises(ValueError,match="ISTE_AI_ACCEPTED_INTENT_MISMATCH"):
                    verify(db,tables,lambda:None)
            finally:
                db.execute("ROLLBACK TO iste_intent_tamper")
                db.execute("RELEASE iste_intent_tamper")
            verify(db,tables,lambda:None)
    with Studio(workspace) as studio:
        assert studio.get_asset(identifier)==published
        assert studio.ai_provenance(identifier,published["revision"])[0]["iste"]==pending


def test_geometry_state_copy_isolation_and_fallback():
    import copy
    from desktop.app import Canvas
    point=[1.25,2.0]
    objects=[{"id":"a","points":[point,[3,4],point]},
             {"id":"b","points":[(1,2),[3,4]]},
             {"id":"c","maskRle":{"size":[10,10],"counts":"abc"}}]
    state=(objects,{"outputs":[objects[0]]},{"a":{"intent":"REGION_CONTOUR"}},
           {"pending":{"point":point}})
    cloned=Canvas._copy_geometry_state(state)
    assert cloned==copy.deepcopy(state)
    assert cloned[0][0]["points"][0] is cloned[0][0]["points"][2]
    assert cloned[1]["outputs"][0] is cloned[0][0]
    assert cloned[3]["pending"]["point"] is cloned[0][0]["points"][0]
    cloned[0][0]["points"][0][0]=99
    cloned[0][1]["points"][1][0]=99
    cloned[0][2]["maskRle"]["size"][0]=99
    cloned[2]["a"]["intent"]="OTHER"
    assert point==[1.25,2.0]
    assert objects[1]["points"][1]==[3,4]
    assert objects[2]["maskRle"]["size"]==[10,10]
    assert state[2]["a"]["intent"]=="REGION_CONTOUR"


def test_geometry_state_copy_partial_memo_fallback():
    import copy
    from desktop.app import Canvas
    point = [1.25, 2.0]
    invalid = [3, True]
    mixed = [point, invalid, [5, 6]]
    canonical = [point, [7, 8]]
    state = ([{"points": mixed}, {"points": canonical}, {"points": mixed}],
             None, {"alias": point}, {"invalid": invalid})
    cloned = Canvas._copy_geometry_state(state)
    assert cloned == copy.deepcopy(state)
    assert cloned[0][0]["points"] is cloned[0][2]["points"]
    assert cloned[0][0]["points"][0] is cloned[0][1]["points"][0]
    assert cloned[2]["alias"] is cloned[0][0]["points"][0]
    assert cloned[3]["invalid"] is cloned[0][0]["points"][1]
    cloned[0][0]["points"][0][0] = 99
    cloned[3]["invalid"][1] = False
    assert point == [1.25, 2.0]
    assert invalid == [3, True]
    assert Canvas._copy_geometry_state(()) == ()
    assert Canvas._copy_geometry_state(([], None, {})) == ([], None, {})


def test_history_size_fast_path_exact_utf8_and_budget():
    import json
    from PySide6.QtWidgets import QApplication
    from desktop.app import Canvas
    app=QApplication.instance() or QApplication([])
    c=Canvas()
    try:
        objects=[{"id":"полигон","categoryId":"葉","points":[[1.25,2.0],[3,4],[5,6]]},
                 {"id":"mask","categoryId":"a","geometryType":"MASK",
                  "maskRle":{"size":[12,12],"counts":"a"*950000}},
                 {"id":"fallback","extra":{"value":"\\\u00e9\n"}}]
        for state in [([],None,{}),(objects,None,{}),
                      (objects,{"evidence":[1,True,None]},{"葉":{"intent":"REGION_CONTOUR"}},
                       {"pending":"атомарно"}), {"other":[1,2]}]:
            expected=len(json.dumps(state,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf-8"))
            assert c._history_size(state)==expected
        state=(objects,None,{})
        exact=c._history_size(state)
        c.HISTORY_BYTE_LIMIT=exact
        assert c._history_size(state)==exact
        c.HISTORY_BYTE_LIMIT=exact-1
        with pytest.raises(ValueError,match="256 MiB"):c._history_size(state)
        with pytest.raises(ValueError):c._history_size(([{"points":[[float("nan"),0]]}],None,{}))
    finally:
        c.deleteLater();app.processEvents()


def test_iste_pending_canvas_history_is_atomic():
    import copy
    import numpy as np
    from PySide6.QtWidgets import QApplication
    from desktop.app import Canvas
    from backend.studio.segmentation import ImageIdentity,Proposal,Prompts
    from backend.studio.ai_provenance import prepare_iste,iste_intent_claims
    app=QApplication.instance() or QApplication([])
    c=Canvas();c.intent_enabled=True
    before=[]
    identity=ImageIdentity("fixture","a"*64,1,12,12)
    raw=np.zeros((12,12),np.uint8);raw[2:8,2:8]=1
    proposal=Proposal.from_mask(identity,"class-1",raw,"grabcut","fixture",.8)
    prompts=Prompts(((4.,4.,1),))
    after=[proposal.object()]
    def guard(objects,updates,tool):return objects,updates
    guard.policy_sha="b"*64;c.iste_guard=guard
    pending=prepare_iste(proposal,prompts,"protect",set(),guard.policy_sha,before,after)
    claims=iste_intent_claims(before,after,{},proposal,prompts)
    assert c._commit_draft(after,intent_updates=claims,iste_tool="ISTE_AI",iste_pending=pending)
    expected=copy.deepcopy(c._history_payload())
    assert len(c._undo)==1
    with pytest.raises(ValueError,match="AI Evidence"):c._commit_draft([])
    assert c._history_payload()==expected and len(c._undo)==1
    c.undo();assert c.objects==before and c.iste_pending_ai is None
    assert len(c._redo)==1 and c._redo[-1][3]==c._history_size(expected)
    c.redo();assert c._history_payload()==expected
    c.undo()
    assert c._commit_draft(after,intent_updates=claims,iste_tool="ISTE_EXPLICIT")
    assert c.iste_pending_ai is None and not c._redo
    c.deleteLater();app.processEvents()


@pytest.mark.parametrize("multiple",[False,True,"merge","split"])
def test_iste_ai_actual_client_pending_preview_undo_save(tmp_path,monkeypatch,multiple,close_test_editor):
    """Real Proposal fixture through existing ClientWindow action; not inference."""
    import copy,time
    import numpy as np
    from PySide6.QtWidgets import QApplication,QDialog,QInputDialog
    from PySide6.QtTest import QTest
    from backend.studio.segmentation import Proposal
    from backend.studio.cv2d_revision_draft import save_runtime_geometry_draft
    from backend.studio.cv2d_policy_authority import publish
    from desktop.client_shell import ClientWindow
    from desktop.cv2d_task_dialog import TaskFactsDialog
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,_=setup(tmp_path,studio,session,authority)
        d,t=TaxonomyAuthority(authority).current(session)
        p=build_policy(d,t,"SEMANTIC_SEGMENTATION",domain="iste-ai",
                       guideline_version="1",guideline_text="Confirm territory support.")
        sha=publish(authority,"taxonomy-admin-plants",p)
        facts=[(p,sha,{"pixelCoverage":"FOREGROUND_ONLY"})]
        saved=save_runtime_geometry_draft(studio,session,authority,identifier,draft["revision"],
            [{"id":"a","categoryId":"PL-DAMAGE","points":[[2,2],[12,2],[12,12],[2,12]]}],
            facts,{"a":{"intent":"REGION_CONTOUR","sourceTool":"DRAW"}},migrate=True)["asset"]
        window=ClientWindow(studio,session,authority)
        errors=[];previews=[]
        monkeypatch.setattr(window,"show_error",lambda exc:errors.append(str(exc)))
        monkeypatch.setattr(QInputDialog,"getItem",lambda *args,**kwargs:("Protect",True))
        original_exec=QDialog.exec
        def preview(dialog):
            if dialog.objectName()=="iste_exact_preview":
                previews.append(True);return QDialog.DialogCode.Accepted
            return original_exec(dialog)
        monkeypatch.setattr(QDialog,"exec",preview)
        def facts_dialog(dialog):
            dialog.fields["pixelCoverage"].setCurrentText("FOREGROUND_ONLY")
            dialog.accept();return QDialog.DialogCode.Accepted
        monkeypatch.setattr(TaskFactsDialog,"exec",facts_dialog)
        def idle():
            # The operation and its durable terminal journal commit are
            # distinct phases. Give each its own bounded watchdog; a slow
            # operation must not consume the journal's entire allowance.
            started=time.monotonic()
            deadline=started+30
            journal_deadline=None
            while window._job is not None:
                now=time.monotonic()
                if window._job.phase=="JOURNAL_FINISH":
                    if journal_deadline is None:
                        journal_deadline=min(window._job.phase_started+30,started+60)
                    if now>=journal_deadline:
                        break
                elif now>=deadline:
                    break
                app.processEvents();worker_tick(10)
            if window._job is not None:
                import sys, traceback
                job=window._job
                frame=sys._current_frames().get(job.worker_thread_id)
                stack="".join(traceback.format_stack(frame)) if frame is not None else "worker stack unavailable"
                pytest.fail(
                    f"Save job timeout: variant={multiple!r}, label={job.label!r}, "
                    f"phase={job.phase}, running={job.isRunning()}, finished={job.isFinished()}, "
                    f"committing={job.control._committing}, errors={errors!r}\n"
                    f"Worker stack:\n{stack}"
                )
            assert not errors, errors
        try:
            window.resize(1440,900);window.show();window.open_page(window.editor_page)
            window.load_asset(identifier);app.processEvents()
            c=window.canvas
            window.iste_protect_btn.click();assert c.iste_guard is not None and not errors
            window.category.setCurrentIndex(window.category.findData("PL-HEALTHY"))
            window.ai_model.setCurrentIndex(window.ai_model.findData("grabcut"))
            window.select_tool("AI_POS");window.ai_roi.setChecked(False)
            c.ai_points=[(14.,7.,1)]
            identity,_=studio.segmentation_input(identifier)
            raw=np.zeros((48,64),np.uint8);raw[2:12,7:17]=1
            proposal=Proposal.from_mask(identity,"PL-HEALTHY",raw,"grabcut","fixture-fingerprint",.8)
            window.ai_proposal=proposal;window.ai_roi_evidence=None
            window._ai_proposal_context=window.ai_request_context()
            c.show_proposal(proposal);window.update_state()
            assert window.can_accept_ai() and window.ai_accept.isEnabled()
            window.ai_accept.click();idle()
            assert previews==[True] and c.iste_pending_ai["rawObject"]==proposal.object()
            expected=copy.deepcopy(c._history_payload())
            assert window.dirty and studio.get_asset(identifier)==saved
            c.undo();assert c.iste_pending_ai is None and c.objects==saved["objects"]
            c.redo();assert c._history_payload()==expected
            if multiple:
                c.ai_points=[(30.,7.,1)]
                raw=np.zeros((48,64),np.uint8);raw[2:12,25:35]=1
                second=Proposal.from_mask(identity,"PL-HEALTHY",raw,"grabcut","fixture-fingerprint",.8)
                window.ai_proposal=second;window.ai_roi_evidence=None
                window._ai_proposal_context=window.ai_request_context()
                c.show_proposal(second);window.update_state()
                assert window.can_accept_ai() and window.ai_accept.isEnabled()
                window.ai_accept.click();idle()
                assert len(c.iste_pending_ai["operations"])==2
                combined=copy.deepcopy(c._history_payload())
                c.undo();assert c._history_payload()==expected
                c.redo();assert c._history_payload()==combined
                expected=combined
                if multiple in ("merge","split"):
                    from desktop import iste_ui
                    window.object_list.setCurrentRow(next(i for i,o in enumerate(c.objects) if o["id"]==proposal.proposal_id))
                    assert iste_ui.can_identity(window,multiple)
                    if multiple=="merge":
                        monkeypatch.setattr(iste_ui,"_pick_region",lambda *args:next(o for o in c.objects if o["id"]==second.proposal_id))
                    else:
                        monkeypatch.setattr(QInputDialog,"getItem",lambda *args,**kwargs:("X",True))
                        monkeypatch.setattr(QInputDialog,"getInt",lambda *args,**kwargs:(14,True))
                    iste_ui.identity_selected(window,multiple);idle()
                    assert c.iste_pending_ai["operations"][-1]["kind"]==multiple.upper()
                    assert len(c.iste_pending_ai["operations"])==3
                    identity_state=copy.deepcopy(c._history_payload())
                    assert c.geometry_intent[proposal.proposal_id]["intent"]=="UNKNOWN"
                    c.undo();assert c._history_payload()==combined
                    c.redo();assert c._history_payload()==identity_state
                    expected=identity_state
            assert window.save_btn.isEnabled()
            window.save_btn.click();idle()
            assert c.iste_pending_ai is None and window.asset["revision"]==saved["revision"]+1
            assert window.asset["objects"]==expected[0]
            if multiple:
                from backend.studio.cv2d_revision_draft import read_runtime_iste_chain
                from backend.studio.training_class_mapping import canonical,digest
                raw=canonical(expected[3])
                assert read_runtime_iste_chain(studio,session,authority,identifier,window.asset["revision"])==(raw,digest(raw))
                assert c.edit_block_reason
                if multiple is True:
                    assert c.intent_enabled and c.iste_chain_required
                    window.iste_protect_btn.click();assert c.iste_guard is not None and not errors
                    assert not c.edit_block_reason
                    base=copy.deepcopy(c._history_payload())
                    from backend.studio.geometry import validate_objects
                    candidate=validate_objects([{"id":"reedit","categoryId":"PL-HEALTHY",
                        "points":[[40,20],[45,20],[45,25],[40,25]]}],64,48,c.categories)[0]
                    assert c._commit_draft(c.objects+[candidate],intent_updates={"reedit":{"intent":"REGION_CONTOUR","sourceTool":"DRAW"}},iste_tool="DRAW")
                    c.changed.emit()
                    edited=copy.deepcopy(c._history_payload())
                    # An evidence-free state other than the verified base must
                    # never be restored from a v9 history entry.
                    genuine=c._undo[-1]
                    forged=copy.deepcopy(genuine)
                    forged[0].append(candidate)
                    c._undo[-1]=forged
                    assert not c._history_transfer(c._undo,c._redo)
                    assert c._history_payload()==edited and c._undo[-1]==forged
                    c._undo[-1]=genuine
                    c.undo();assert c._history_payload()==base
                    c.redo();assert c._history_payload()==edited
                    window.save_btn.click();idle()
                    assert window.asset["revision"]==saved["revision"]+2
                    assert window.asset["objects"]==edited[0]
                    assert read_runtime_iste_chain(studio,session,authority,identifier,window.asset["revision"])[0]==canonical(edited[3])
                else:
                    assert not c.intent_enabled
            else:
                assert studio.ai_provenance(identifier,window.asset["revision"])[0]["iste"]==expected[3]
        finally:
            window._derived_timer.stop();window._derived_authority_timer.stop()
            window._derived_refresh_pending=False
            if window._job is not None:
                window._job.control.cancel();window._job.wait(10000);app.processEvents()
            close_test_editor(window)

def test_iste_ordered_chain_two_ai_and_merge():
    import copy
    import json
    import numpy as np
    from backend.studio.segmentation import ImageIdentity,Proposal,Prompts
    from backend.studio.ai_provenance import prepare_iste,iste_intent_claims
    from backend.studio.cv2d_geometry import iste_region_candidate,iste_identity_candidate
    from backend.studio.cv2d_revision_draft import build_iste_operation_chain,verify_iste_operation_chain
    from backend.studio.training_class_mapping import canonical,digest
    identity=ImageIdentity("chain-fixture","a"*64,3,24,20)
    tax,policy="b"*64,"c"*64
    categories={"class-1":"A"}
    base=[];base_claims={};objects=[];claims={};ops=[]
    for x in (2,10):
        mask=np.zeros((20,24),np.uint8);mask[2:8,x:x+6]=1
        proposal=Proposal.from_mask(identity,"class-1",mask,"grabcut","fixture",.8)
        prompts=Prompts(((float(x+1),3.,1),))
        after=iste_region_candidate(objects,proposal.object(),24,20,categories,claims,set(),"protect",
                                   proposal=proposal,prompts=prompts,expected_image=identity)["objects"]
        ops.append({"kind":"AI","evidence":prepare_iste(proposal,prompts,"protect",set(),policy,objects,after)})
        claims=iste_intent_claims(objects,after,claims,proposal,prompts);objects=after
    ids=[o["id"] for o in objects]
    merged=iste_identity_candidate(objects,24,20,categories,claims,set(),"merge",ids,ids[0])
    ops.append({"kind":"MERGE","evidence":merged["binding"]})
    original=copy.deepcopy(ops)
    raw,sha,final,final_claims=build_iste_operation_chain(identity,tax,policy,categories,base,base_claims,set(),ops)
    assert ops==original and base==[] and base_claims=={}
    assert final==merged["objects"]
    assert final_claims=={ids[0]:{"intent":"UNKNOWN","sourceTool":"UNKNOWN"}}
    value=json.loads(raw);assert [e["sequence"] for e in value["operations"]]==[1,2,3]
    assert value["operations"][2]["evidence"]["lineage"]==[{"outputId":ids[0],"sourceIds":ids}]
    assert verify_iste_operation_chain(raw,sha,identity,tax,policy,categories,base,base_claims,set(),
                                       final,final_claims)==(final,final_claims)
    for field in ("sequence","afterObjectsSha256"):
        altered=copy.deepcopy(value);altered["operations"][0][field]=0
        data=canonical(altered)
        with pytest.raises(ValueError,match="ISTE_CHAIN_REPLAY_MISMATCH"):
            verify_iste_operation_chain(data,digest(data),identity,tax,policy,categories,
                                        base,base_claims,set(),final,final_claims)
    with pytest.raises(ValueError,match="ISTE_CHAIN_FINAL_MISMATCH"):
        verify_iste_operation_chain(raw,sha,identity,tax,policy,categories,base,base_claims,set(),[],{})
    with pytest.raises(ValueError):
        build_iste_operation_chain(identity,tax,policy,categories,base,base_claims,set(),[ops[1],ops[0]])
    with pytest.raises(ValueError,match="ISTE_CHAIN_REPLAY_MISMATCH"):
        verify_iste_operation_chain(raw,sha,identity,"d"*64,policy,categories,base,base_claims,set(),final,final_claims)
    with pytest.raises(ValueError,match="ISTE_CHAIN_COUNT"):
        build_iste_operation_chain(identity,tax,policy,categories,base,base_claims,set(),ops*17)
    assert ops==original


def test_iste_ordered_chain_split_roundtrip_and_cancel():
    import numpy as np
    from backend.studio.segmentation import ImageIdentity
    from backend.studio.geometry import mask_from_array,validate_objects
    from backend.studio.cv2d_geometry import iste_identity_candidate
    from backend.studio.cv2d_revision_draft import build_iste_operation_chain,verify_iste_operation_chain
    identity=ImageIdentity("split-fixture","a"*64,2,16,12)
    categories={"class-1":"A"}
    base=validate_objects([{"id":"a","categoryId":"class-1","points":[[1,1],[11,1],[11,9],[1,9]]}],16,12,categories)
    claims={"a":{"intent":"REGION_CONTOUR","sourceTool":"DRAW"}}
    mask=np.zeros((12,16),np.uint8);mask[:,6:]=1
    split=iste_identity_candidate(base,16,12,categories,claims,set(),"split",["a"],"a",
                                 new_id="b",new_category="class-1",selector=mask_from_array(mask,16,12))
    ops=[{"kind":"SPLIT","evidence":split["binding"]}]
    args=(identity,"b"*64,"c"*64,categories,base,claims,set())
    raw,sha,final,intent=build_iste_operation_chain(*args,ops)
    assert final==split["objects"] and set(intent)=={"a","b"}
    assert all(v=={"intent":"UNKNOWN","sourceTool":"UNKNOWN"} for v in intent.values())
    assert verify_iste_operation_chain(raw,sha,*args,final,intent)==(final,intent)
    def cancel():raise RuntimeError("cancelled")
    with pytest.raises(RuntimeError,match="cancelled"):
        build_iste_operation_chain(*args,ops,checkpoint=cancel)
    assert len(base)==1 and claims["a"]["sourceTool"]=="DRAW"

@pytest.mark.parametrize("archive_extended",[False,True])
@pytest.mark.parametrize("failure",[False,True])
def test_iste_chain_atomic_v9_save_reopen_and_restore(tmp_path,monkeypatch,failure,archive_extended):
    import numpy as np
    from backend.studio.segmentation import Proposal,Prompts
    from backend.studio.ai_provenance import prepare_iste,iste_intent_claims
    from backend.studio.cv2d_geometry import iste_region_candidate
    from backend.studio.cv2d_revision_draft import (save_runtime_geometry_draft,build_iste_operation_chain,
        read_runtime_iste_chain,runtime_geometry_state)
    from backend.studio.cv2d_policy_authority import publish
    from backend.studio.workspace_restore import verify_database
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    workspace=workspace_for(authority.root,session)
    with Studio(workspace) as studio:
        if archive_extended:
            from backend.studio.db import migrate_mock_archive_digest
            with transaction(studio.db_path,write=True) as db:
                migrate_mock_archive_digest(db)
        identifier,draft,_=setup(tmp_path,studio,session,authority)
        d,t=TaxonomyAuthority(authority).current(session)
        p=build_policy(d,t,"SEMANTIC_SEGMENTATION",domain="iste-chain",
                       guideline_version="1",guideline_text="Confirm territory support.")
        policy=publish(authority,"taxonomy-admin-plants",p)
        facts=[(p,policy,{"pixelCoverage":"FOREGROUND_ONLY"})]
        base=save_runtime_geometry_draft(studio,session,authority,identifier,draft["revision"],
                                        [],facts,{},migrate=True)["asset"]
        identity,_=studio.segmentation_input(identifier)
        categories={"PL-DAMAGE":"A","PL-HEALTHY":"B"}
        objects=[];claims={};ops=[]
        for x in (3,20):
            mask=np.zeros((48,64),np.uint8);mask[3:10,x:x+7]=1
            proposal=Proposal.from_mask(identity,"PL-DAMAGE",mask,"grabcut","fixture",.8)
            prompts=Prompts(((float(x+1),5.,1),))
            after=iste_region_candidate(objects,proposal.object(),64,48,categories,claims,set(),"protect",
                       proposal=proposal,prompts=prompts,expected_image=identity)["objects"]
            ops.append({"kind":"AI","evidence":prepare_iste(proposal,prompts,"protect",set(),policy,objects,after)})
            claims=iste_intent_claims(objects,after,claims,proposal,prompts);objects=after
        raw,sha,final,intent=build_iste_operation_chain(identity,d.sha256,policy,categories,[],{},set(),ops)
        def gate():
            if failure:raise RuntimeError("chain publication fault")
        def save():
            return save_runtime_geometry_draft(studio,session,authority,identifier,base["revision"],final,
                         facts,intent,iste_policy_sha=policy,iste_chain=(raw,sha),before_commit=gate)
        if failure:
            with pytest.raises(RuntimeError,match="chain publication fault"):save()
            assert studio.get_asset(identifier)==base
            with transaction(studio.db_path) as db:
                assert db.execute("PRAGMA user_version").fetchone()[0]==(11 if archive_extended else 8)
                assert db.execute("SELECT 1 FROM sqlite_master WHERE name='iste_revision_evidence'").fetchone() is None
            return
        result=save();saved=result["asset"]
        assert saved["revision"]==base["revision"]+1 and saved["objects"]==final
        assert result["isteEvidenceSha256"]==sha and not result["trainingEligible"]
        assert read_runtime_iste_chain(studio,session,authority,identifier,saved["revision"])==(raw,sha)
        with pytest.raises(ValueError,match="ISTE_CHAIN_VERSIONED_READER_REQUIRED"):
            studio.ai_provenance(identifier,saved["revision"])
        with pytest.raises(ValueError,match="ISTE_CHAIN_VERSIONED_SAVE_REQUIRED"):
            save_runtime_geometry_draft(studio,session,authority,identifier,saved["revision"],final,facts,intent)
        with transaction(studio.db_path) as db:
            assert db.execute("PRAGMA user_version").fetchone()[0]==(12 if archive_extended else 9)
            with pytest.raises(ValueError,match="Restore requires schema v7"):
                verify_database(db,allow_candidate_v8=True)
            verify_database(db,allow_candidate_v9=True)
        from backend.studio import db as schema
        with monkeypatch.context() as legacy:
            legacy.setattr(schema,"WORKSPACE_SCHEMA_VERSIONS",tuple(range(10)) if archive_extended else tuple(range(9)))
            with pytest.raises(ValueError,match="новее"):
                with transaction(studio.db_path,write=True):pytest.fail("v9 reached v8 writer")
        first_saved=saved
        first_raw,first_sha=raw,sha
        # Re-opened v9 authority publishes a second chain from the current
        # revision, retaining the first row and its immutable bytes.
        from backend.studio.cv2d_geometry import iste_manual_candidate
        identity,_=studio.segmentation_input(identifier)
        target=final[0]["id"]
        converted,new_claims,event=iste_manual_candidate(final,64,48,categories,intent,set(),"RECOVER",target)
        assert converted!=final and new_claims==intent
        raw,sha,final,intent=build_iste_operation_chain(identity,d.sha256,policy,categories,
            final,intent,set(),[{"kind":"MANUAL","evidence":event}])
        saved=save_runtime_geometry_draft(studio,session,authority,identifier,first_saved["revision"],final,
                     facts,intent,iste_policy_sha=policy,iste_chain=(raw,sha))["asset"]
        assert saved["revision"]==first_saved["revision"]+1
        assert read_runtime_iste_chain(studio,session,authority,identifier,saved["revision"])==(raw,sha)
        backup=tmp_path/"iste-v9.sqlite3"
        studio.backup_workspace(backup)
        trusted=digest(backup.read_bytes())
        from backend.studio.workspace_restore import restore_workspace
        dest=tmp_path/"iste-restored"
        report=restore_workspace(backup,dest,trusted,allow_candidate_v9=True)
        assert report["status"]=="SQLITE_V9_RESTORED_LOCAL_ONLY"
        # A standalone copy with intact v9 chain bytes but a v8 header must
        # not become a restored v8 workspace even with its own exact digest.
        import shutil
        from contextlib import closing
        downgraded=tmp_path/"downgraded-v8.sqlite3"
        shutil.copyfile(backup,downgraded)
        with closing(sqlite3.connect(downgraded)) as db:
            db.execute(f"PRAGMA user_version={11 if archive_extended else 8}");db.commit()
        damaged_sha=digest(downgraded.read_bytes())
        rejected=tmp_path/"downgraded-v8-restore"
        with pytest.raises(ValueError,match="ISTE revision schema/version mismatch"):
            restore_workspace(downgraded,rejected,damaged_sha,
                              allow_candidate_v8=True,allow_candidate_v9=True)
        assert not rejected.exists()
        assert digest(downgraded.read_bytes())==damaged_sha
        assert digest(backup.read_bytes())==trusted
        with Studio(dest) as recovered:
            assert recovered.get_asset(identifier)==saved
            with transaction(recovered.db_path) as db:
                row=db.execute("SELECT payload,payload_sha FROM iste_revision_evidence WHERE asset_id=? AND revision=?",
                               (identifier,saved["revision"])).fetchone()
                assert tuple(row)==(raw,sha)
                rows=db.execute("SELECT revision,payload,payload_sha FROM iste_revision_evidence WHERE asset_id=? ORDER BY revision",
                                (identifier,)).fetchall()
                assert [tuple(v) for v in rows]==[(first_saved["revision"],first_raw,first_sha),
                                                 (saved["revision"],raw,sha)]
                verify_database(db,allow_candidate_v9=True)
    with Studio(workspace) as studio:
        assert studio.get_asset(identifier)==saved
        assert runtime_geometry_state(studio,session,authority,identifier,saved["revision"])==(9,intent)
        assert read_runtime_iste_chain(studio,session,authority,identifier,saved["revision"])==(raw,sha)



@pytest.mark.parametrize("tool",["BOX","ELLIPSE","FREEHAND","OBB"])
def test_v7_native_shapes(tmp_path,monkeypatch,close_test_editor,tool):
    import copy,time
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication,QMessageBox
    from PySide6.QtTest import QTest
    from desktop.client_shell import ClientWindow
    from backend.studio.cv2d_revision_draft import runtime_geometry_state
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    workspace=workspace_for(authority.root,session)
    with Studio(workspace) as studio:
        identifier,draft,_=setup(tmp_path,studio,session,authority)
        w=ClientWindow(studio,session,authority)
        errors=[]
        monkeypatch.setattr(w,"show_error",lambda exc:errors.append(str(exc)))
        monkeypatch.setattr(QMessageBox,"question",lambda *a,**k:QMessageBox.StandardButton.Yes)
        left=Qt.MouseButton.LeftButton
        try:
            w.resize(1440,900);w.show();w.open_page(w.editor_page);w.load_asset(identifier)
            w.category.setCurrentIndex(w.category.findData("PL-DAMAGE"))
            c=w.canvas
            app.processEvents()
            assert not c.intent_enabled and w.tool_buttons[tool].isEnabled()
            with pytest.raises(ValueError,match="GEOMETRY_INTENT_MUTATION_SCOPE"):
                c._commit_draft([{"id":"invalid"}],intent_updates={"invalid":{"sourceTool":"OBB"}})
            assert not c.objects and not c._undo
            QTest.mouseClick(w.tool_buttons[tool],left)
            assert c.tool_mode==tool
            trace=((5,5),(40,5),(40,30),(5,30),(5,5)) if tool=="FREEHAND" else ((15,14),(45,32))
            points=[c.map_point(p).toPoint() for p in trace]
            QTest.mousePress(c,left,pos=points[0])
            for pos in points[1:]:QTest.mouseMove(c,pos)
            QTest.mouseRelease(c,left,pos=points[-1])
            deadline=time.monotonic()+20
            while w._job is not None and time.monotonic()<deadline:worker_tick(10)
            assert not errors and len(c.objects)==1 and w.dirty,(errors,w.status.text())
            expected=copy.deepcopy(c.objects)
            assert not c.geometry_intent
            QTest.mouseClick(w.undo_btn,left)
            assert not c.objects
            QTest.mouseClick(w.redo_btn,left)
            assert c.objects==expected and not c.geometry_intent
            if tool=="OBB":
                w.object_list.setCurrentRow(0)
                frame=c.selected_obb_frame()
                assert frame is not None
                start=c.obb_screen_handles(frame)["ROTATE"].toPoint()
                end=c.map_point((39,7)).toPoint()
                QTest.mousePress(c,left,pos=start)
                QTest.mouseMove(c,end)
                QTest.mouseRelease(c,left,pos=end)
                assert abs(c.selected_obb_frame()[4])>0.1 and c.objects!=expected
                expected=copy.deepcopy(c.objects)
            QTest.mouseClick(w.save_btn,left)
            assert not errors and not w.dirty and not c._local_handles,errors
            # Switching to an unclassified image must explain the lock.
            path=tmp_path/"unbound.png"
            Image.new("RGB",(64,48),(100,20,30)).save(path)
            other=studio.import_file(path)
            w.load_asset(other["id"])
            app.processEvents()
            button=w.tool_buttons["ELLIPSE"]
            assert not button.isEnabled() and "классификатор" in button.toolTip()
            w.tool_rail_scroll.ensureWidgetVisible(button)
            app.processEvents()
            w.status.clear()
            QTest.mouseClick(button,left)
            assert "классификатор" in w.status.text()
            assert not c.objects and not c._undo
            assert runtime_geometry_state(studio,session,authority,identifier,draft["revision"]+1,
                                           include_presence=True)==(7,{},False)
        finally:
            close_test_editor(w)
    with Studio(workspace) as studio:
        assert studio.get_asset(identifier)["objects"]==expected


def test_iste_selects_semantic_policy_with_other_published_profiles(tmp_path,monkeypatch,close_test_editor):
    """Explicit domain selection, compatible mixed inventory, exact scoped save and stale rejection."""
    import copy,time
    from PySide6.QtWidgets import QApplication,QDialog,QInputDialog
    from PySide6.QtTest import QTest
    from desktop.client_shell import ClientWindow
    from desktop.cv2d_task_dialog import TaskFactsDialog
    from backend.studio.cv2d_policy_authority import publish,list_current
    from backend.studio.cv2d_revision_draft import save_runtime_geometry_draft
    from backend.studio.db import transaction
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    admin="taxonomy-admin-plants"
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,draft,_=setup(tmp_path,studio,session,authority)
        d,t=TaxonomyAuthority(authority).current(session)
        def policy(profile,domain,version="1"):
            return build_policy(d,t,profile,domain=domain,guideline_version=version,
                                guideline_text="Review territory.")
        raw=policy("SEMANTIC_SEGMENTATION","tissue")
        sha=publish(authority,admin,raw)
        publish(authority,admin,policy("SEMANTIC_SEGMENTATION","other"))
        publish(authority,admin,policy("OBJECT_DETECTION","detection"))
        facts=[(raw,sha,{"pixelCoverage":"FOREGROUND_ONLY"})]
        objects=[{"id":"a","categoryId":"PL-DAMAGE","points":[[2,2],[12,2],[12,12],[2,12]]}]
        intent={"a":{"intent":"REGION_CONTOUR","sourceTool":"DRAW"}}
        saved=save_runtime_geometry_draft(studio,session,authority,identifier,draft["revision"],
                                          objects,facts,intent,migrate=True)["asset"]
        window=ClientWindow(studio,session,authority)
        errors=[];confirmed=[]
        monkeypatch.setattr(window,"show_error",lambda exc:errors.append(str(exc)))
        def choose(*args,**kwargs):
            choices=args[3]
            assert len(choices)==2 and all("detection" not in item for item in choices)
            return next(item for item in choices if item.startswith("tissue ·")),True
        monkeypatch.setattr(QInputDialog,"getItem",choose)
        def facts_dialog(dialog):
            assert [key for key,_ in dialog.policies]==[sha]
            dialog.fields["pixelCoverage"].setCurrentText("FOREGROUND_ONLY")
            confirmed.append(True);dialog.accept()
            return QDialog.DialogCode.Accepted
        monkeypatch.setattr(TaskFactsDialog,"exec",facts_dialog)
        try:
            window.resize(1440,900);window.show();window.open_page(window.editor_page)
            window.load_asset(identifier);app.processEvents()
            c=window.canvas
            assert window.iste_protect_btn.isEnabled()
            window.iste_protect_btn.click()
            assert c.iste_guard is not None and c.iste_guard.policy_sha==sha and not errors,errors
            window.category.setCurrentIndex(window.category.findData("PL-HEALTHY"));window.select_tool("DRAW")
            c.pending=[[7,2],[17,2],[17,12],[7,12]];c.pendingChanged.emit()
            window.finish.click()
            deadline=time.monotonic()+30
            while window._job is not None and time.monotonic()<deadline:
                app.processEvents();worker_tick(10)
            assert window._job is None and window.dirty and not errors,errors
            window.save_btn.click()
            deadline=time.monotonic()+30
            while window._job is not None and time.monotonic()<deadline:
                app.processEvents();worker_tick(10)
            assert window._job is None and confirmed==[True] and not errors,errors
            assert window.asset["revision"]==saved["revision"]+1
            assert len(list_current(authority,session))==3
            # The historical bundle remains exactly one selected policy.
            with transaction(studio.db_path) as db:
                bundle=db.execute("SELECT policies FROM cv2d_revision_drafts WHERE asset_id=? AND revision=?",
                                  (identifier,window.asset["revision"])).fetchone()[0]
                from backend.studio.training_class_mapping import json_object
                assert set(json_object(bundle))=={sha}
            before=studio.get_asset(identifier)
            publish(authority,admin,policy("SEMANTIC_SEGMENTATION","tissue","2"),expected_sha=sha)
            with pytest.raises(ValueError,match="ISTE_SAVE_POLICY"):
                save_runtime_geometry_draft(studio,session,authority,identifier,before["revision"],
                    copy.deepcopy(before["objects"]),facts,copy.deepcopy(c.geometry_intent),iste_policy_sha=sha)
            assert studio.get_asset(identifier)==before
        finally:close_test_editor(window)
