"""R7: four actual Desktop service journeys with synthetic media and MOCK authority.
No physical desktop, deployed server, genuine domain labels or training claim.
"""
import io
import json
import zipfile

import numpy as np
import pytest
from PIL import Image
from pycocotools.coco import COCO

from backend.studio.db import transaction
from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
from backend.studio.mock_video import demo_video
from backend.studio.mock_intake import MockIntake
from backend.studio.mock_outbox import MockOutbox
from backend.studio.mock_review import MockReview
from backend.studio.mock_dataset import MockDatasetRegistry
from backend.studio.mock_dataset_export import build
from backend.studio.project_taxonomy import TaxonomyAuthority,TaxonomyCache
from backend.studio.service import DesktopStudio
from backend.studio.preparation import Recipe
from backend.studio.source_local import register as register_image
from backend.studio.source_local_video import register as register_video
from test_server_video_submission import require_ffmpeg

def mask(preview):
    c=COCO();c.dataset=preview["documents"]["instances.coco.json"];c.createIndex()
    ann,=c.anns.values()
    result=c.annToMask(ann)
    assert int(result.sum())==ann["area"]>0
    return result

@pytest.mark.parametrize("origin,mlh915,managed",[
    (origin,modern,False) for origin in ("LOCAL_IMAGE","LOCAL_VIDEO","SERVER_IMAGE","SERVER_VIDEO") for modern in (False,True)
]+[("SERVER_IMAGE",True,True),("SERVER_VIDEO",True,True)],ids=[
    "LOCAL_IMAGE-legacy","LOCAL_IMAGE-mlH915","LOCAL_VIDEO-legacy","LOCAL_VIDEO-mlH915",
    "SERVER_IMAGE-legacy","SERVER_IMAGE-mlH915","SERVER_VIDEO-legacy","SERVER_VIDEO-mlH915","MANAGED_IMAGE-mlH915","MANAGED_VIDEO-mlH915"])
def test_sara_four_origins(tmp_path,origin,mlh915,managed):
    import cv2
    local=origin.startswith("LOCAL")
    video=origin.endswith("VIDEO")
    if video:require_ffmpeg()
    from backend.studio.mock_catalog import open_mock_catalog
    authority=(open_mock_catalog(tmp_path/"authority",{}) if mlh915 else MockCatalog(tmp_path/"authority"))
    session=authority.session("annotator-b","plants") if managed else MockSession("annotator-a","plants")
    workspace=workspace_for(authority.root,session)
    reviewer="reviewer-plants"
    roi=(8,8,48,32)
    with DesktopStudio(workspace) as studio:
        intake=MockIntake(studio,session,authority)
        if local:
            path=tmp_path/("local.mp4" if video else "local.png")
            if video:
                path.write_bytes(demo_video())
                root=studio.import_video(path,1)[0]
            else:
                photo=Image.new("RGB",(64,64),(32,95,170))
                photo.paste((160,50,30),(15,15,23,22));photo.save(path)
                root=studio.import_file(path)
        else:
            remote=authority.list_sources(session,media="VIDEO" if video else "IMAGE")[0]
            if managed:
                from backend.studio.team_lead import TeamLead
                lead=TeamLead(authority,reviewer)
                path=tmp_path/("lead.mp4" if video else "lead.png")
                path.write_bytes(authority.source_bytes(session,remote))
                remote=lead.register(path)
                assert remote not in authority.list_sources(session)
                lead.change(remote.id,1,"READY",session.user_id)
                assert remote in authority.list_sources(session)
                assert remote not in authority.list_sources(authority.session("annotator-a","plants"))
            authority.change_lease(session,remote.task_id,0,"claim")
            root=intake.receive(remote)[0]
        root_bytes=studio.get_image(root["id"])
        descriptor,raw=TaxonomyAuthority(authority).current(session)
        cache=TaxonomyCache(studio,session,authority);cache.store(descriptor,raw)
        studio.bind_project_taxonomy(cache,descriptor,root["id"],["PL-LEAF"])
        base=studio.prepare_image(root["id"],0,Recipe(crop=roi))
        studio.set_material_categories(cache,base["id"],0,["PL-LEAF"])
        draft=studio.save(base["id"],0,[{"id":"spot","categoryId":"PL-DAMAGE",
                                      "points":[[5,5],[17,5],[17,14],[5,14]]}])
        base=studio.approve_mock(base["id"],draft["revision"])
        if local:
            register=register_video if video else register_image
            remote=register(studio,session,authority,base["id"],confirmed=True)
            authority.change_lease(session,remote.task_id,0,"claim")
        outbox=MockOutbox(studio,session,authority)
        base_job=outbox.stage(base["id"],base["revision"])
        base_preview=outbox.preview(base_job["id"])
        base_receipt=outbox.send(base_job["id"])
        review=MockReview(authority)
        if mlh915:
            from backend.studio.review_workflow import work_id
            key=work_id(session,base["id"])
            with pytest.raises(ValueError,match="SARA_TEAM_LEAD_APPROVAL_REQUIRED"):
                studio.inspect_rotation_profile(base["id"],base["revision"],"CUSTOM",step=180)
            assert outbox.work_status(key)["submissions"][-1]["authority"]["reviewStatus"]=="PENDING_REVIEW"
            review.decide(reviewer,session.user_id,base_job["id"],base_receipt["receiptId"],"CHANGES_REQUESTED","Проверить границы")
            with pytest.raises(ValueError,match="CHANGES_REQUESTED"):
                studio.inspect_rotation_profile(base["id"],base["revision"],"CUSTOM",step=180)
            returned=review.rework(studio,session,base_job["id"])
            assert returned["id"]==base["id"] and returned["status"]=="DRAFT"
            base=studio.approve_mock(base["id"],returned["revision"])
            base_job=outbox.stage(base["id"],base["revision"])
            base_preview=outbox.preview(base_job["id"])
            base_receipt=outbox.send(base_job["id"])
            assert work_id(session,base["id"])==key
            with pytest.raises(ValueError,match="PENDING_REVIEW"):
                studio.inspect_rotation_profile(base["id"],base["revision"],"CUSTOM",step=180)
            review.decide(reviewer,session.user_id,base_job["id"],base_receipt["receiptId"],"APPROVED","")
            status=outbox.work_status(key)
            assert len(status["submissions"])==2
            assert status["submissions"][0]["authority"]["superseded"] is True
            assert status["submissions"][0]["authority"]["reviewComment"]=="Проверить границы"
            assert status["submissions"][-1]["authority"]["reviewStatus"]=="APPROVED"
        plan=studio.inspect_rotation_profile(base["id"],base["revision"],"CUSTOM",step=180)
        assert plan["report"]["admitted"]==1
        child,=studio.augment_rotation_profile(base["id"],base["revision"],"CUSTOM",step=180,
                                             confirmation_token=plan["confirmationToken"])
        assert child["parentId"]==base["id"] and child["status"]=="DRAFT"
        assert (child["width"],child["height"])==(48,32)
        assert studio.get_image(root["id"])==root_bytes
        child=studio.set_material_categories(cache,child["id"],child["revision"],["PL-LEAF"])
        with pytest.raises(ValueError,match="SARA_COVERAGE_REVIEW_REQUIRED"):
            studio.approve_mock(child["id"],child["revision"])
        child=studio.approve_mock(child["id"],child["revision"],coverage_confirmed=True)
        job=outbox.stage(child["id"],child["revision"])
        preview=outbox.preview(job["id"])
        meta=preview["documents"]["metadata.json"]
        base_meta=base_preview["documents"]["metadata.json"]
        assert meta["format"]=="MLF_MOCK_SEMANTIC_SUBMISSION_8"
        assert meta["sourceOrigin"]==base_meta["sourceOrigin"]==origin
        assert meta["groupId"]==base_meta["groupId"] and meta["split"]=="UNASSIGNED"
        assert meta["sara"]["baseReceiptId"]==base_receipt["receiptId"]
        if mlh915:
            from pathlib import Path
            from jsonschema import Draft202012Validator
            schema=Path(__file__).resolve().parents[2]/"docs/contracts/mock-submission-metadata-mlh915-2.schema.json"
            validator=Draft202012Validator(json.loads(schema.read_text(encoding="utf-8")))
            validator.validate(meta);validator.validate(base_meta)
            assert meta["categoryCodeProfile"]==base_meta["categoryCodeProfile"]=="H9_333_V1"
            for p in (base_preview,preview):
                ann=p["documents"]["annotation.json"]
                assert ann["schemaVersion"]=="2.0.0"
                obj,=ann["instances"]
                assert obj["category_code"]=="002002000" and obj["category_title"]=="Повреждение"
                assert "categoryId" not in obj and "category_id" not in obj
                assert p["documents"]["instances.coco.json"]["annotations"][0]["category_id"]==2002000
            generated,=meta["sara"]["generatedInstances"]
            assert generated["category_code"]=="002002000" and generated["category_title"]=="Повреждение"
            assert "categoryId" not in generated and "category_id" not in generated
        if video:assert meta["videoFrame"]==base_meta["videoFrame"]
        np.testing.assert_array_equal(mask(preview),np.rot90(mask(base_preview),2))
        with Image.open(io.BytesIO(preview["image"])) as a,Image.open(io.BytesIO(base_preview["image"])) as b:
            np.testing.assert_array_equal(np.asarray(a),np.rot90(np.asarray(b),2))
        receipt=outbox.send(job["id"])
        assert receipt["status"]=="MOCK_ACCEPTED" and receipt["reviewStatus"]=="PENDING_REVIEW"
        assert outbox.send(job["id"])==receipt
        review=MockReview(authority)
        review.decide(reviewer,session.user_id,job["id"],receipt["receiptId"],"APPROVED","")
        registry=MockDatasetRegistry(authority)
        group=meta["groupId"]
        selections=[(session.user_id,base_job["id"]),(session.user_id,job["id"])]
        if not mlh915:
            with pytest.raises(ValueError,match="Independent approval required"):
                registry.create(reviewer,"sara-pilot",0,[(session.user_id,job["id"])],{group:"TRAIN"})
            review.decide(reviewer,session.user_id,base_job["id"],base_receipt["receiptId"],"APPROVED","")
        else:
            status=outbox.work_status(key)
            assert len(status["augmentations"])==1
            assert status["augmentations"][0]["submissions"][0]["authority"]["reviewStatus"]=="APPROVED"
        for split in ("VAL","TEST"):
            with pytest.raises(ValueError,match="SARA_TRAIN_ONLY"):
                registry.create(reviewer,"sara-pilot",0,selections,{group:split})
        snapshot=registry.create(reviewer,"sara-pilot",0,selections,{group:"TRAIN"})["manifest"]
        assert snapshot["trainingEligible"] is False and len(snapshot["items"])==2
        assert {item["split"] for item in snapshot["items"]}=={"TRAIN"}
        archive=build(registry,reviewer,"sara-pilot",1)
        from scripts.audit_dataset_leakage import audit_archive
        destination=tmp_path/"sara-dataset.zip";destination.write_bytes(archive)
        audit=audit_archive(destination)
        assert audit["status"]=="PASS" and audit["trainingAuthorized"] is False
        assert audit["independentCoco"]=={"images":2,"instances":2,"status":"PASS"}
        assert audit["augmentationPublication"]=="SARA_TRAIN_ONLY"
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            from pathlib import Path
            from jsonschema import Draft202012Validator,FormatChecker
            schema=Path(__file__).resolve().parents[2]/"docs/contracts/annotation-package-manifest-2.0.0.schema.json"
            manifest=json.loads(z.read("manifest.json"))
            Draft202012Validator(json.loads(schema.read_text(encoding="utf-8")),format_checker=FormatChecker()).validate(manifest)
            derived=[f for f in manifest["files"] if f["kind"]=="AUGMENTED_IMAGE"]
            assert len(derived)==1 and derived[0]["imageId"]==child["id"] and derived[0]["split"]=="TRAIN"
            coco=COCO();coco.dataset=json.loads(z.read("instances.json"));coco.createIndex()
            assert len(coco.imgs)==len(coco.anns)==2
            assert {a["category_id"] for a in coco.anns.values()}==({2002000} if mlh915 else {2})
            assert all(int(coco.annToMask(a).sum())==a["area"]>0 for a in coco.anns.values())
            assert not json.loads(z.read("VAL/instances.json"))["images"]
            assert not json.loads(z.read("TEST/instances.json"))["images"]
            assert all(z.read(row["file_name"]) for row in coco.imgs.values())
        with pytest.raises(ValueError,match="(?i)split"):
            registry.create(reviewer,"sara-pilot",1,[(session.user_id,base_job["id"])],{group:"VAL"})
    with DesktopStudio(workspace) as studio:
        assert MockOutbox(studio,session,authority).send(job["id"])==receipt
    if managed:
        lease=authority.lease(session,remote.task_id)
        authority.change_lease(session,remote.task_id,lease["revision"],"release")
        lead.change(remote.id,2,"READY","annotator-a")
        lead.set_member(session.user_id,False)
        with pytest.raises(PermissionError):authority.list_sources(session)
        # Already accepted artifacts are still replayable independently by the reviewer.
        assert MockReview(authority).preview(reviewer,session.user_id,job["id"])[0]==receipt
        assert build(registry,reviewer,"sara-pilot",1)==archive
    with transaction(authority.db) as db:
        assert db.execute("SELECT count(*) FROM semantic_mock_receipts").fetchone()[0]==(3 if mlh915 else 2)
