"""Real SQLite local root -> existing outbox/receipt -> independent review."""
import json
from pathlib import Path
import pytest
from PIL import Image
from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
from backend.studio.mock_intake import MockIntake
from backend.studio.mock_outbox import MockOutbox
from backend.studio.mock_review import MockReview
from backend.studio.project_taxonomy import TaxonomyAuthority,TaxonomyCache,TAXONOMY_ADMINS
from backend.studio.service import Studio
from backend.studio.source_local import register
from backend.studio.cv2d_task_policy import build_policy
from backend.studio.cv2d_revision_draft import save_task_draft
from backend.studio.cv2d_policy_authority import publish
from backend.studio import cv2d_submission as wire
from backend.studio.training_class_mapping import canonical,digest
from backend.studio.db import transaction


def make(tmp_path,studio,session,authority,*,material_only=False):
    MockIntake(studio,session,authority)
    admin=next(k for k,v in TAXONOMY_ADMINS.items() if v==session.project_id)
    ta=TaxonomyAuthority(authority)
    if material_only:
        row,(d,t)=ta.admin_current(admin)
        tax=json.loads(t);tax["taxonomyVersion"]="2.0.0"
        for c in tax["categories"]:
            if c["scope"]=="INSTANCE":c["active"]=False
        ta.activate(admin,row["generation"],canonical(tax),material_only=True)
    d,t=ta.current(session)
    cache=TaxonomyCache(studio,session,authority);cache.store(d,t)
    path=tmp_path/"image.png";Image.new("RGB",(64,48),(10,20,30)).save(path)
    asset=studio.import_file(path);identifier=asset["id"]
    studio.bind_project_taxonomy(cache,d,identifier,["PL-LEAF"],material_only=material_only)
    source=register(studio,session,authority,identifier,confirmed=True)
    authority.change_lease(session,source.task_id,0,"claim")
    draft=studio.save(identifier,0,[])
    p=build_policy(d,t,"CLASSIFICATION",domain="material",classification_mode="MULTI_LABEL",
                   guideline_version="1",guideline_text="Review leaf.")
    claims=[(p,digest(p),{"classStates":{"001001000":"POSITIVE"},"domainComplete":True})]
    saved=save_task_draft(studio,session,authority,identifier,draft["revision"],claims)
    return identifier,saved["asset"]["revision"],p,admin


@pytest.mark.parametrize("material_only",[False,True])
def test_actual_submit_reviewer_receipt_recovery(tmp_path,material_only):
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    workspace=workspace_for(authority.root,session)
    with Studio(workspace) as studio:
        identifier,rev,p,admin=make(tmp_path,studio,session,authority,material_only=material_only)
        out=MockOutbox(studio,session,authority)
        with pytest.raises(ValueError,match="POLICY_NOT_APPROVED"):out.stage_cv2d(identifier,rev)
        assert not out.jobs()
        publish(authority,admin,p)
        job=out.stage_cv2d(identifier,rev)
        assert out.stage_cv2d(identifier,rev)["id"]==job["id"]
        with pytest.raises(ValueError,match="version conflict"):out.stage(identifier,rev)
        def crash():raise RuntimeError("after authority commit")
        with pytest.raises(RuntimeError,match="after authority"):out.send(job["id"],after_authority_commit=crash)
    with Studio(workspace) as studio:
        out=MockOutbox(studio,session,authority)
        receipt=out.reconcile_receipt(job["id"])
        assert receipt["status"]=="MOCK_ACCEPTED" and receipt["reviewStatus"]=="PENDING_REVIEW"
        assert out.send(job["id"])==receipt
        review=MockReview(authority)
        with pytest.raises(ValueError,match="Explicit Universal2D"):review.preview("reviewer-plants",session.user_id,job["id"])
        _,raw=review.preview("reviewer-plants",session.user_id,job["id"],cv2d=True)
        assert wire.validate(raw,session,authority)["revision"]==rev
        with pytest.raises(ValueError,match="claim required"):
            review.decide("reviewer-plants",session.user_id,job["id"],receipt["receiptId"],"APPROVED","",cv2d=True)
        review.claim("reviewer-plants",session.user_id,job["id"],receipt["receiptId"],cv2d=True)
        result=review.decide("reviewer-plants",session.user_id,job["id"],receipt["receiptId"],"APPROVED","",cv2d=True)
        assert result["decision"]=="APPROVED"
        assert studio.get_asset(identifier)["status"]=="DRAFT"
        assert len(review.own_decisions(session))==1
        with transaction(authority.db) as db:
            assert db.execute("SELECT COUNT(*) FROM semantic_mock_receipts").fetchone()[0]==1


def test_policy_supersession_blocks_review_and_tampered_package(tmp_path):
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,rev,p,admin=make(tmp_path,studio,session,authority)
        publish(authority,admin,p)
        out=MockOutbox(studio,session,authority);job=out.stage_cv2d(identifier,rev);receipt=out.send(job["id"])
        review=MockReview(authority)
        _,raw=review.preview("reviewer-plants",session.user_id,job["id"],cv2d=True)
        payload=wire._read(raw);payload["images/canonical.png"]=b"fake"
        payload["checksums.sha256"]=wire.checksums(payload)
        with pytest.raises(ValueError):wire.validate(wire._pack(payload),session,authority)
        d,t=TaxonomyAuthority(authority).current(session)
        new=build_policy(d,t,"CLASSIFICATION",domain="material",classification_mode="MULTI_LABEL",
                         guideline_version="2",guideline_text="Updated guideline.")
        with pytest.raises(ValueError,match="VERSION_CONFLICT"):publish(authority,admin,new)
        publish(authority,admin,new,expected_sha=digest(p))
        with pytest.raises(ValueError,match="POLICY_NOT_CURRENT"):
            review.claim("reviewer-plants",session.user_id,job["id"],receipt["receiptId"],cv2d=True)
        assert review.preview("reviewer-plants",session.user_id,job["id"],cv2d=True)[1]==raw


def test_schema_golden_and_strict_envelope():
    from pathlib import Path
    from jsonschema import Draft202012Validator
    from backend.studio.cv2d_submission_schema import SCHEMAS,SCHEMAS_V31
    root=Path(__file__).resolve().parents[2]/"docs"/"contracts"
    for version,schemas in (("3.0.0",SCHEMAS),("3.1.0",SCHEMAS_V31)):
        for name,schema in schemas.items():
            Draft202012Validator.check_schema(schema)
            assert json.loads((root/("cv2d-"+name.replace(".json","")+"-"+version+".schema.json")).read_text(encoding="utf-8"))==schema


def test_v3_rework_is_explicit_idempotent_and_does_not_inherit_evidence(tmp_path):
    from backend.studio.cv2d_policy_authority import list_current
    from backend.studio.cv2d_revision_draft import read_current_task_draft
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,rev,p,admin=make(tmp_path,studio,session,authority)
        assert list_current(authority,session)==[]
        publish(authority,admin,p)
        assert list_current(authority,session)==[(digest(p),json.loads(p))]
        assert list_current(authority,MockSession("annotator-a","industrial"))==[]
        out=MockOutbox(studio,session,authority)
        job=out.stage_cv2d(identifier,rev);receipt=out.send(job["id"])
        review=MockReview(authority)
        review.claim("reviewer-plants",session.user_id,job["id"],receipt["receiptId"],cv2d=True)
        decision=review.decide("reviewer-plants",session.user_id,job["id"],receipt["receiptId"],
                               "CHANGES_REQUESTED","Confirm the label again.",cv2d=True)
        assert decision["decision"]=="CHANGES_REQUESTED"
        with pytest.raises(ValueError,match="Explicit Universal2D"):
            review.rework(studio,session,job["id"])
        new=review.rework(studio,session,job["id"],cv2d=True)
        assert new["revision"]==rev+1 and new["status"]=="DRAFT"
        assert review.rework(studio,session,job["id"],cv2d=True)==new
        with pytest.raises(ValueError,match="MISSING"):
            read_current_task_draft(studio,session,authority,identifier,new["revision"])
        draft=save_task_draft(studio,session,authority,identifier,new["revision"],
                              [(p,digest(p),{"classStates":{"001001000":"POSITIVE"},"domainComplete":True})])
        next_job=out.stage_cv2d(identifier,draft["asset"]["revision"])
        next_receipt=out.send(next_job["id"])
        review.claim("reviewer-plants",session.user_id,next_job["id"],next_receipt["receiptId"],cv2d=True)
        assert review.decide("reviewer-plants",session.user_id,next_job["id"],next_receipt["receiptId"],
                             "APPROVED","",cv2d=True)["decision"]=="APPROVED"
        assert review.preview("reviewer-plants",session.user_id,job["id"],cv2d=True)[0]==receipt


@pytest.mark.parametrize("origin,prepared",[("SERVER_IMAGE",False),("LOCAL_IMAGE",True),
    ("SERVER_IMAGE",True),("LOCAL_VIDEO",False),("SERVER_VIDEO",False)])
def test_v31_replayable_origins(tmp_path,origin,prepared):
    import os,shutil
    from backend.studio.service import DesktopStudio
    from backend.studio.preparation import Recipe
    from backend.studio.mock_video import demo_video
    from backend.studio.source_local_video import register as register_video
    video=origin.endswith("VIDEO")
    if video and not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        if os.environ.get("MLF_REQUIRE_FFMPEG")=="1":pytest.fail("Required FFmpeg missing")
        pytest.skip("FFmpeg not installed")
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with DesktopStudio(workspace_for(authority.root,session)) as studio:
        intake=MockIntake(studio,session,authority)
        if origin.startswith("SERVER"):
            source=authority.list_sources(session,media="VIDEO" if video else "IMAGE")[0]
            authority.change_lease(session,source.task_id,0,"claim")
            root=intake.receive(source)[0]
        else:
            path=tmp_path/("input.mp4" if video else "input.png")
            if video:
                path.write_bytes(demo_video());root=studio.import_video(path,1)[0]
            else:
                Image.new("RGB",(64,48),(10,20,30)).save(path);root=studio.import_file(path)
            source=(register_video if video else register)(studio,session,authority,root["id"],confirmed=True)
            authority.change_lease(session,source.task_id,0,"claim")
        d,t=TaxonomyAuthority(authority).current(session)
        cache=TaxonomyCache(studio,session,authority);cache.store(d,t)
        studio.bind_project_taxonomy(cache,d,root["id"],["PL-LEAF"])
        asset=root
        if prepared:
            asset=studio.prepare_image(root["id"],0,Recipe(crop=(8,8,32,24)))
            studio.set_material_categories(cache,asset["id"],0,["PL-LEAF"])
        draft=studio.save(asset["id"],0,[])
        p=build_policy(d,t,"CLASSIFICATION",domain="material",classification_mode="MULTI_LABEL",
                       guideline_version="1",guideline_text="Confirm material on this image.")
        publish(authority,"taxonomy-admin-plants",p)
        saved=save_task_draft(studio,session,authority,asset["id"],draft["revision"],
                              [(p,digest(p),{"classStates":{"001001000":"POSITIVE"},"domainComplete":True})])
        out=MockOutbox(studio,session,authority);job=out.stage_cv2d(asset["id"],saved["asset"]["revision"])
        preview=out.preview(job["id"])
        assert preview["documents"]["manifest.json"]["schemaVersion"]=="3.1.0"
        provenance=preview["documents"]["metadata.json"]["source"]
        assert provenance["sourceOrigin"]==origin
        assert (provenance["preparation"] is not None)==prepared
        assert (provenance["videoFrame"] is not None)==video
        receipt=out.send(job["id"])
        review=MockReview(authority)
        review.claim("reviewer-plants",session.user_id,job["id"],receipt["receiptId"],cv2d=True)
        assert review.decide("reviewer-plants",session.user_id,job["id"],receipt["receiptId"],
                             "APPROVED","",cv2d=True)["decision"]=="APPROVED"


def test_offline_shared_authority_and_cas_isolated_recovery(tmp_path):
    """Actual policy, receipt, independent review, local image and video scope."""
    import sqlite3
    from backend.studio.authority_recovery import backup_authority,restore_authority
    from backend.studio.team_lead import TeamLead
    from backend.studio.mock_dataset import MockDatasetRegistry
    from backend.studio.cv2d_dataset_recipe import recipe
    from backend.studio.images import digest as bytes_digest
    from backend.studio.mock_submission import strict_json

    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    a=authority.session("annotator-a","plants")
    b=authority.session("annotator-b","plants")
    a_scope=workspace_for(authority.root,a)
    b_scope=workspace_for(authority.root,b)
    owner="local test owner"
    with Studio(a_scope) as studio:
        identifier,rev,p,admin=make(tmp_path,studio,a,authority)
        policy_sha=publish(authority,admin,p)
        out=MockOutbox(studio,a,authority)
        job=out.stage_cv2d(identifier,rev)
        receipt=out.send(job["id"])
        reviewer="reviewer-plants"
        review=MockReview(authority)
        review.claim(reviewer,a.user_id,job["id"],receipt["receiptId"],cv2d=True)
        result=review.decide(reviewer,a.user_id,job["id"],receipt["receiptId"],"APPROVED","",cv2d=True)
        assert result["decision"]=="APPROVED"
        reviewed=review.preview(reviewer,a.user_id,job["id"],cv2d=True)
        asset=studio.get_asset(identifier)
        canonical=studio.get_image(identifier)
        studio.mirror_workspace()
        # Source CAS corruption is recoverable from the verified SQLite authority.
        studio.content.store.path_for(bytes_digest(canonical)).write_bytes(b"damaged mirror")
        with pytest.raises(TimeoutError):
            backup_authority(authority.root,tmp_path/"locked",owner=owner,offline=True)
        assert not (tmp_path/"locked").exists()
    with Studio(b_scope) as studio:
        intake=MockIntake(studio,b,authority)
        video=next(source for source in authority.list_sources(b) if source.media_type.startswith("video/"))
        authority.change_lease(b,video.task_id,0,"claim")
        frames=intake.receive(video,interval=1)
        with transaction(studio.db_path) as db:
            video_rows=[tuple(row) for row in db.execute("SELECT id,source_sha,size_bytes FROM video_sources")]
            frame_rows=[tuple(row) for row in db.execute("SELECT asset_id,frame_sha FROM video_frames ORDER BY asset_id")]
        assert video_rows and frame_rows
    lead=TeamLead(authority,"reviewer-plants")
    lead.set_member("annotator-b",False)
    with pytest.raises(PermissionError):authority.session("annotator-b","plants")
    registry=MockDatasetRegistry(authority)
    original_pool=registry.preview_recipe(reviewer,"recovery",recipe(),policy_sha)
    bundle=tmp_path/"bundle"
    backup=backup_authority(authority.root,bundle,owner=owner,offline=True)
    assert backup["scopeCount"]==2
    trusted=backup["manifestSha256"]
    original_authority=authority.db.read_bytes()
    with pytest.raises(ValueError,match="owner"):
        restore_authority(bundle,tmp_path/"wrong-owner",trusted,owner="different owner")
    with pytest.raises(ValueError,match="new"):
        restore_authority(bundle,authority.root,trusted,owner=owner)
    dest=tmp_path/"recovered"
    report=restore_authority(bundle,dest,trusted,owner=owner)
    assert report["status"]=="MOCK_AUTHORITY_AND_REFERENCED_CAS_RESTORED_ISOLATED"
    manifest=strict_json((bundle/"manifest.json").read_bytes())
    assert set(report["scopes"])=={a_scope.name,b_scope.name}
    recovered=MockCatalog(dest)
    sa=recovered.session(a.user_id,a.project_id)
    with pytest.raises(PermissionError):recovered.session(b.user_id,b.project_id)
    with Studio(workspace_for(recovered.root,sa)) as studio:
        assert studio.get_asset(identifier)==asset
        assert studio.get_image(identifier)==canonical
        out=MockOutbox(studio,sa,recovered)
        assert out.send(job["id"])==receipt
        assert MockReview(recovered).preview(reviewer,sa.user_id,job["id"],cv2d=True)==reviewed
        assert MockDatasetRegistry(recovered).preview_recipe(reviewer,"recovery",recipe(),policy_sha)==original_pool
    # The revoked scope is still preserved; no permission bypass on session
    # open, and only the owner-directed isolated data copy is inspected here.
    with transaction(dest/"scopes"/b_scope.name/"studio.sqlite3") as db:
        assert [tuple(row) for row in db.execute("SELECT id,source_sha,size_bytes FROM video_sources")]==video_rows
        assert [tuple(row) for row in db.execute("SELECT asset_id,frame_sha FROM video_frames ORDER BY asset_id")]==frame_rows
    from backend.studio.content_store import ContentStore
    for key,entry in manifest["scopes"].items():
        store=ContentStore(dest/"scopes"/key/"objects")
        assert {p.name for p in store.root.glob("*/*")}==set(entry["cas"])
        for sha,size in entry["cas"].items():store.verify(sha,expected_size=size)
    assert authority.db.read_bytes()==original_authority
    assert (a_scope/"objects"/bytes_digest(canonical)[:2]/bytes_digest(canonical)).read_bytes()==b"damaged mirror"
    assert not (tmp_path/"wrong-owner").exists()
    # External manifest anchor detects a coherent change to the DB and
    # recomputed per-file and internal manifest checksums.
    import hashlib
    authority_backup=bundle/"mock-authority.sqlite3"
    with sqlite3.connect(authority_backup) as conn:
        conn.execute("UPDATE team_membership SET active=1")
    manifest["authority"]["sha256"]=hashlib.sha256(authority_backup.read_bytes()).hexdigest()
    manifest["authority"]["sizeBytes"]=authority_backup.stat().st_size
    (bundle/"manifest.json").write_bytes(json.dumps(manifest,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode())
    with pytest.raises(ValueError,match="manifest SHA-256 mismatch"):
        restore_authority(bundle,tmp_path/"tampered",trusted,owner=owner)
    assert not (tmp_path/"tampered").exists()
    # A missing local scope cannot be called a complete authority snapshot
    # merely because the shared database and receipt archive still exist.
    missing=tmp_path/"missing-scope"
    a_scope.rename(missing)
    try:
        with pytest.raises(ValueError,match="missing local scope"):
            backup_authority(authority.root,tmp_path/"incomplete",owner=owner,offline=True)
        assert not (tmp_path/"incomplete").exists()
    finally:
        missing.rename(a_scope)


@pytest.mark.parametrize("mutation", [
    "unsupported_version", "point_field", "sara_lineage", "point_evidence", "training_flag",
])
def test_legacy_cv2d_rejects_rehashed_cross_contract_evidence_without_mutation(tmp_path, mutation, monkeypatch):
    """Retained v3 contract must never silently admit future fields or trainability.

    Use an intentionally unsupported version, not a version reserved for R9.
    All archive checksums/manifest file hashes are recomputed, so a rejection
    cannot be attributed to a stale checksum. No new wire/runtime is implemented.
    """
    authority = MockCatalog(tmp_path / "authority", mlh915=True)
    session = MockSession("annotator-a", "plants")
    with Studio(workspace_for(authority.root, session)) as studio:
        identifier, rev, policy, admin = make(tmp_path, studio, session, authority)
        publish(authority, admin, policy)
        raw = wire.build(studio, session, authority, identifier, rev)
        baseline = wire.validate_any(raw, session, authority)
        assert baseline["revision"] == rev and baseline["sara"] is None

        def snapshot():
            # Logical state, not transient SQLite WAL/SHM metadata.
            with transaction(studio.db_path) as local, transaction(authority.db) as remote:
                db_state = (tuple(local.iterdump()), tuple(remote.iterdump()))
            # Windows FileLock locks the first byte exclusively. The active
            # lock is a coordination sentinel, not revision/receipt evidence;
            # verify its own identity/metadata and held state without opening it.
            # Every other non-database file is still compared byte-for-byte.
            active_lock = studio.workspace / ".studio.lock"
            assert studio.lock.is_locked and active_lock.is_file() and not active_lock.is_symlink()
            st = active_lock.stat()
            lock_state = (str(active_lock.relative_to(authority.root)), st.st_dev,
                          st.st_ino, st.st_size, st.st_mtime_ns)
            file_state = tuple(sorted(
                (str(p.relative_to(authority.root)), digest(p.read_bytes()))
                for p in authority.root.rglob("*")
                if p.is_file() and p != active_lock
                and not p.name.endswith((".sqlite3", "-wal", "-shm", "-journal"))
            ))
            return db_state, file_state, lock_state

        payload = wire._read(raw)
        manifest = json.loads(payload.pop("manifest.json"))
        annotation = json.loads(payload["annotation.json"])
        version = manifest["schemaVersion"]
        assert version == "3.0.0"
        if mutation == "unsupported_version":
            version = "999.0.0"
        elif mutation == "point_field":
            annotation["keypoints"] = [{"id": "future-slot", "xy": [0.0, 0.0]}]
            payload["annotation.json"] = canonical(annotation)
        elif mutation == "sara_lineage":
            annotation["saraProvenanceSha256"] = "a" * 64
            payload["annotation.json"] = canonical(annotation)
        elif mutation == "point_evidence":
            evidence = json.loads(payload["task-evidence.json"])
            evidence["landmarkEvidence"] = {"schemaVersion": "FUTURE"}
            payload["task-evidence.json"] = canonical(evidence)
        else:
            metadata = json.loads(payload["metadata.json"])
            metadata["trainingEligible"] = True
            payload["metadata.json"] = canonical(metadata)
        payload["manifest.json"] = canonical(wire._manifest(annotation, manifest["createdAt"], payload, version))
        payload["checksums.sha256"] = wire.checksums(payload)
        tampered = wire._pack(payload)
        assert wire._read(tampered)["manifest.json"] == payload["manifest.json"]

        # Exercise the Windows locked-sentinel invariant on all runners:
        # no reader in this validation path may open/read the active lock.
        original_read_bytes = Path.read_bytes
        def reject_active_lock_read(path):
            if path == studio.workspace / ".studio.lock":
                raise PermissionError("active workspace lock is not readable")
            return original_read_bytes(path)
        monkeypatch.setattr(Path, "read_bytes", reject_active_lock_read)
        before = snapshot()
        with pytest.raises(ValueError):
            wire.validate(tampered, session, authority)
        assert snapshot() == before
        with pytest.raises(ValueError):
            wire.validate_any(tampered, session, authority)
        assert snapshot() == before
        assert wire.validate_any(raw, session, authority) == baseline
        assert snapshot() == before
