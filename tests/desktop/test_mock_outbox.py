"""Actual package construction, tamper checks, durable commit reconciliation."""
import io
import json
import zipfile
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

import pytest

from backend.studio.db import transaction
from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for
from backend.studio.mock_intake import MockIntake
from backend.studio.mock_outbox import MockOutbox
from backend.studio.mock_submission import validate, checksums
from backend.studio.project_taxonomy import TaxonomyCache, fixture_snapshot
from backend.studio.service import Studio
from backend.studio.images import digest


def prepare(studio, authority, session):
    source = authority.list_sources(session, media="IMAGE")[0]
    lease = authority.change_lease(session, source.task_id, 0, "claim")
    asset = MockIntake(studio, session, authority).receive(source)[0]
    cache = TaxonomyCache(studio, session, authority)
    descriptor, raw = fixture_snapshot(session)
    cache.store(descriptor, raw)
    studio.bind_project_taxonomy(cache, descriptor, asset["id"], ["PL-LEAF"])
    saved = studio.save(asset["id"], 0, [
        {"id":"one","categoryId":"PL-HEALTHY","points":[[10,10],[40,10],[40,40],[10,40]]},
        {"id":"two","categoryId":"PL-DAMAGE","points":[[70,70],[100,70],[100,100],[70,100]]},
    ])
    return studio.approve_mock(asset["id"], saved["revision"]), source, lease


def read_archive(studio, operation_id):
    with transaction(studio.db_path) as db:
        return db.execute("SELECT archive FROM semantic_outbox WHERE id=?", (operation_id,)).fetchone()[0]


def test_freeze_replay_ambiguous_commit_and_scope(tmp_path):
    session = MockSession("annotator-a","plants")
    now = [1000.]
    authority = MockCatalog(tmp_path, clock=lambda: now[0])
    workspace = workspace_for(tmp_path, session)
    with Studio(workspace) as studio:
        asset, source, lease = prepare(studio, authority, session)
        outbox = MockOutbox(studio, session, authority)
        job = outbox.stage(asset["id"], asset["revision"])
        assert job["state"] == "STAGED"
        raw = read_archive(studio, job["id"])
        assert outbox.stage(asset["id"], asset["revision"])["id"] == job["id"]
        assert read_archive(studio, job["id"]) == raw
        preview = outbox.preview(job["id"])
        assert preview["archiveSha256"] == digest(raw)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            manifest = json.loads(z.read("manifest.json"))
            assert manifest["packageType"] == "ANNOTATION_SUBMISSION"
            assert len(manifest["imageRefs"]) == 1
            contracts = Path(__file__).resolve().parents[2] / "docs" / "contracts"
            for name, schema in (("manifest.json", "annotation-package-manifest-2.0.0.schema.json"),
                                 ("annotation.json", "annotation-revision-1.0.0.schema.json")):
                Draft202012Validator(json.loads((contracts / schema).read_text(encoding="utf-8")),
                                     format_checker=FormatChecker()).validate(json.loads(z.read(name)))
            assert [a["category_id"] for a in json.loads(z.read("instances.coco.json"))["annotations"]] == [1,2]
            assert digest(z.read("manifest.json")) == job["manifest_sha"]
            assert preview["documents"]["manifest.json"] == manifest
            assert preview["image"] == z.read("images/canonical.png")
            assert preview["checksums"] == z.read("checksums.sha256").decode("utf-8")
            from pycocotools.coco import COCO
            path = tmp_path / "consumer.json"
            path.write_bytes(z.read("instances.coco.json"))
            consumer = COCO(str(path))
            assert set(consumer.getCatIds()) == {1, 2}
            for annotation in consumer.loadAnns(consumer.getAnnIds()):
                mask = consumer.annToMask(annotation)
                assert int(mask.sum()) == annotation["area"]
        def interrupt():
            raise RuntimeError("simulated process interruption after authority commit")
        with pytest.raises(RuntimeError, match="interruption"):
            outbox.send(job["id"], after_authority_commit=interrupt)
        assert outbox.jobs()[0]["state"] == "COMMIT_UNKNOWN"
    now[0] += 901
    with Studio(workspace) as studio:
        outbox = MockOutbox(studio, session, authority)
        receipt = outbox.send(job["id"])
        assert receipt["status"] == "MOCK_ACCEPTED"
        assert receipt["reviewStatus"] == "PENDING_REVIEW"
        assert receipt["reviewImplemented"] is True
        assert outbox.send(job["id"]) == receipt
        assert outbox.jobs()[0]["state"] == "ACCEPTED"
        assert read_archive(studio, job["id"]) == raw
    with transaction(authority.db) as db:
        assert db.execute("SELECT count(*) FROM semantic_mock_receipts").fetchone()[0] == 1
    with Studio(workspace_for(tmp_path, MockSession("annotator-b","plants"))) as other:
        other_outbox = MockOutbox(other, MockSession("annotator-b","plants"), authority)
        assert other_outbox.jobs() == []
        with pytest.raises(ValueError, match="Unknown"):
            other_outbox.send(job["id"])


def test_expired_lease_and_stale_revision_do_not_publish(tmp_path):
    session = MockSession("annotator-a","plants")
    now = [1000.]
    authority = MockCatalog(tmp_path, clock=lambda: now[0])
    with Studio(workspace_for(tmp_path, session)) as studio:
        asset, source, lease = prepare(studio, authority, session)
        outbox = MockOutbox(studio, session, authority)
        job = outbox.stage(asset["id"], asset["revision"])
        now[0] += 901
        with pytest.raises(ValueError, match="lease"):
            outbox.send(job["id"])
        assert outbox.jobs()[0]["state"] == "STAGED"
        assert outbox.jobs()[0]["error_code"] == "LEASE_REQUIRED"
        authority.change_lease(session,source.task_id,lease["revision"],"claim")
        studio.save(asset["id"],asset["revision"],asset["objects"])
        with pytest.raises(ValueError, match="Stale"):
            outbox.send(job["id"])
        assert outbox.jobs()[0]["state"] == "STAGED"
        assert outbox.jobs()[0]["error_code"] == "STALE_REVISION"
        with transaction(authority.db) as db:
            assert db.execute("SELECT count(*) FROM semantic_mock_receipts").fetchone()[0] == 0


def test_rehashed_semantic_tamper_and_cancel(tmp_path):
    session = MockSession("annotator-a","plants")
    authority = MockCatalog(tmp_path)
    with Studio(workspace_for(tmp_path,session)) as studio:
        asset, _, _ = prepare(studio,authority,session)
        outbox = MockOutbox(studio,session,authority)
        job = outbox.stage(asset["id"],asset["revision"])
        raw = read_archive(studio,job["id"])
        assert validate(raw,session,authority)["revision"] == asset["revision"]
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            payload = {name:z.read(name) for name in z.namelist()}
        # Recompute both checksum layers: integrity alone must not admit a wrong class.
        coco = json.loads(payload["instances.coco.json"])
        coco["annotations"][0]["category_id"] = 2
        payload["instances.coco.json"] = json.dumps(coco).encode()
        manifest = json.loads(payload["manifest.json"])
        for entry in manifest["files"]:
            if entry["path"] == "instances.coco.json":
                entry.update(sha256=digest(payload[entry["path"]]),sizeBytes=len(payload[entry["path"]]))
        payload["manifest.json"] = json.dumps(manifest).encode()
        payload.pop("checksums.sha256")
        payload["checksums.sha256"] = checksums(payload)
        out = io.BytesIO()
        with zipfile.ZipFile(out,"w",compression=zipfile.ZIP_STORED) as z:
            for path,data in payload.items():
                z.writestr(path,data)
        with pytest.raises(ValueError, match="COCO semantic"):
            validate(out.getvalue(),session,authority)
        outbox.cancel(job["id"])
        with pytest.raises(ValueError,match="Cancelled"):
            outbox.send(job["id"])

        outbox.reopen(job["id"])
        assert outbox.jobs()[0]["state"] == "STAGED"
        assert read_archive(studio,job["id"]) == raw
        assert outbox.stage(asset["id"],asset["revision"])["id"] == job["id"]


def test_independent_reviewer_rework_and_resubmit(tmp_path):
    from backend.studio.mock_review import MockReview

    session = MockSession("annotator-a","plants")
    authority = MockCatalog(tmp_path)
    workspace = workspace_for(tmp_path,session)
    with Studio(workspace) as studio:
        asset, _, _ = prepare(studio,authority,session)
        outbox = MockOutbox(studio,session,authority)
        job = outbox.stage(asset["id"],asset["revision"])
        receipt = outbox.send(job["id"])
        review = MockReview(authority)
        assert review.queue("reviewer-industrial") == []
        with pytest.raises(PermissionError):
            review.queue(session.user_id)
        assert review.queue("reviewer-plants")[0]["decision"] == "PENDING_REVIEW"
        with pytest.raises(ValueError,match="Unknown"):
            review.preview("reviewer-industrial",session.user_id,job["id"])
        reviewed, frozen = review.preview("reviewer-plants",session.user_id,job["id"])
        assert reviewed == receipt
        assert frozen == read_archive(studio,job["id"])
        with pytest.raises(ValueError,match="comment required"):
            review.decide("reviewer-plants",session.user_id,job["id"],receipt["receiptId"],
                          "CHANGES_REQUESTED","")
        with pytest.raises(ValueError,match="conflict"):
            review.decide("reviewer-plants",session.user_id,job["id"],"wrong","APPROVED","")
        decision = review.decide("reviewer-plants",session.user_id,job["id"],receipt["receiptId"],
                                 "CHANGES_REQUESTED","Check second polygon")
        assert review.decide("reviewer-plants",session.user_id,job["id"],receipt["receiptId"],
                             "CHANGES_REQUESTED","Check second polygon") == decision
        with pytest.raises(ValueError,match="already decided"):
            review.decide("reviewer-plants",session.user_id,job["id"],receipt["receiptId"],"APPROVED","")
    with Studio(workspace) as studio:
        review = MockReview(authority)
        outbox = MockOutbox(studio,session,authority)
        draft = review.rework(studio,session,job["id"])
        assert draft["status"] == "DRAFT" and draft["revision"] == asset["revision"]+1
        assert review.rework(studio,session,job["id"])["revision"] == draft["revision"]
        objects = draft["objects"]
        objects[1]["categoryId"] = "PL-HEALTHY"
        revised = studio.save(asset["id"],draft["revision"],objects)
        approved = studio.approve_mock(asset["id"],revised["revision"])
        second = outbox.stage(asset["id"],approved["revision"])
        new_receipt = outbox.send(second["id"])
        assert second["id"] != job["id"]
        assert new_receipt["receiptId"] != receipt["receiptId"]
        final = review.decide("reviewer-plants",session.user_id,second["id"],new_receipt["receiptId"],
                              "APPROVED","")
        assert final["decision"] == "APPROVED"
        assert outbox.send(job["id"]) == receipt
        assert read_archive(studio,job["id"]) == frozen
        assert len(review.own_decisions(session)) == 2
        assert review.own_decisions(MockSession("annotator-b","plants")) == []
        with pytest.raises(ValueError,match="No matching rework"):
            review.rework(studio,session,second["id"])


@pytest.mark.parametrize("corrupt",["none","taxonomy","archive"])
def test_project_backup_restore_frozen_payload_integrity(tmp_path,corrupt):
    from backend.studio.workspace_restore import restore_workspace
    session=MockSession("annotator-a","plants")
    authority=MockCatalog(tmp_path/"authority")
    with Studio(workspace_for(authority.root,session)) as studio:
        asset,_,_=prepare(studio,authority,session)
        outbox=MockOutbox(studio,session,authority)
        job=outbox.stage(asset["id"],asset["revision"])
        original=read_archive(studio,job["id"])
        backup=tmp_path/"backup.sqlite3"
        studio.backup_workspace(backup)
    if corrupt!="none":
        import sqlite3
        with sqlite3.connect(backup) as db:
            if corrupt=="taxonomy":
                db.execute("UPDATE project_taxonomy_snapshots SET payload=?", (b"changed",))
            else:db.execute("UPDATE semantic_outbox SET archive=?", (b"changed",))
        with pytest.raises(ValueError,match="BLOB checksum"):
            restore_workspace(backup,tmp_path/"restore",digest(backup.read_bytes()))
        assert not (tmp_path/"restore").exists()
    else:
        result=restore_workspace(backup,tmp_path/"restore",digest(backup.read_bytes()))
        assert result["projectScoped"] and result["verifiedSemanticArchiveCount"]==1
        assert result["verifiedTaxonomySnapshotCount"]>=1
        assert not result["sharedAuthorityRestored"]
        assert result["remoteReceiptRevalidationRequired"]
        with Studio(tmp_path/"restore") as restored:
            assert read_archive(restored,job["id"])==original
            with transaction(restored.db_path) as db:
                assert db.execute("SELECT state FROM semantic_outbox WHERE id=?",(job["id"],)).fetchone()[0]=="STAGED"
                scope=restored.project_scope(db)
                assert scope["project_id"]==session.project_id and scope["user_id"]==session.user_id
