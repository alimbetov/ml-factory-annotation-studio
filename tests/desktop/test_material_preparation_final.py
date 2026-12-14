"""R3 strict preparation admission and current R4/R6 negative controls."""
import io
import json

import numpy as np
import pytest
from PIL import Image

from backend.studio.db import transaction
from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for
from backend.studio.mock_intake import MockIntake
from backend.studio.mock_outbox import MockOutbox
from backend.studio.preparation import Recipe
from backend.studio.project_taxonomy import TaxonomyAuthority, TaxonomyCache, snapshot_bytes
from backend.studio.service import DesktopStudio


def source(studio, tmp_path):
    path = tmp_path / "source.png"
    y, x = np.indices((160, 240))
    pixels = np.stack((30+x%160, 40+y%150, 50+(x+y)%140), axis=-1).astype(np.uint8)
    Image.fromarray(pixels).save(path)
    return studio.import_file(path)


@pytest.mark.parametrize("recipe, reason", [
    (Recipe(rotation=15, crop=(0, 0, 96, 64)), "ROTATION_NOT_ALLOWED"),
    (Recipe(crop=(40, 40, 96, 64), output=(96, 96), fit="LETTERBOX"), "NO_RESAMPLING"),
    (Recipe(crop=(40, 40, 96, 64), output=(192, 128)), "NO_RESAMPLING"),
    (Recipe(crop=(40, 40, 96, 64), output=(48, 32)), "NO_RESAMPLING"),
    (Recipe(crop=(220, 140, 96, 64)), "SOURCE_PIXEL_COVERAGE"),
    (Recipe(crop=(40, 40, 96, 64), brightness=1.1), "ENHANCEMENT_NOT_ALLOWED"),
    (Recipe(), "EXPLICIT_ROI_REQUIRED"),
], ids=["rotation", "letterbox", "upscale", "downscale", "bounds", "enhancement", "missing-roi"])
def test_standardization_gate_rejects_before_annotation(tmp_path, recipe, reason):
    with DesktopStudio(tmp_path / "work") as studio:
        root=source(studio,tmp_path)
        before={a["id"] for a in studio.list_assets()}
        original=studio.get_image(root["id"])
        with pytest.raises(ValueError,match="STANDARDIZATION_QUALITY_GATE: "+reason):
            studio.prepare_image(root["id"],0,recipe)
        assert {a["id"] for a in studio.list_assets()}==before
        assert studio.get_image(root["id"])==original
        with transaction(studio.db_path) as db:
            assert db.execute("SELECT count(*) FROM preparation_recipes").fetchone()[0]==0

def test_natural_black_pixels_and_preview_commit_parity(tmp_path):
    from backend.studio.standardization import render_strict
    from backend.studio.service import ConflictError
    path=tmp_path/"black.png"
    image=Image.new("RGB",(200,120),(0,0,0))
    image.paste((100,30,70),(50,40,65,55));image.save(path)
    with DesktopStudio(tmp_path/"work") as studio:
        root=studio.import_file(path)
        original=studio.get_image(root["id"])
        recipe=Recipe(crop=(40,20,96,64),output=(96,64))
        preview,size,meta=render_strict(original,recipe)
        before={a["id"] for a in studio.list_assets()}
        with pytest.raises(ConflictError):
            studio.prepare_image(root["id"],0,recipe,preview_sha="bad")
        assert {a["id"] for a in studio.list_assets()}==before
        child=studio.prepare_image(root["id"],0,recipe,preview_sha=meta["outputSha256"])
        assert size==(96,64)
        assert studio.get_image(child["id"])==preview
        np.testing.assert_array_equal(np.asarray(Image.open(io.BytesIO(preview))),np.asarray(image.crop((40,20,136,84))))
        assert studio.get_image(root["id"])==original
        with pytest.raises(ValueError,match="DIRECT_ORIGINAL_REQUIRED"):
            studio.prepare_image(child["id"],0,Recipe(crop=(0,0,32,32)))

def test_historical_unsafe_preparation_cannot_be_reapproved_or_exported(tmp_path):
    from backend.studio.service import Studio
    work=tmp_path/"work"
    with Studio(work) as studio:
        root=source(studio,tmp_path)
        child=studio.prepare_image(root["id"],0,Recipe(crop=(40,40,96,64),output=(96,96),fit="LETTERBOX"))
        obj={"id":"spot","categoryId":"class-1","points":[[30,30],[45,30],[45,45],[30,45]]}
        draft=studio.save(child["id"],0,[obj])
        approved=studio.approve_mock(child["id"],draft["revision"])
    with DesktopStudio(work) as studio:
        with pytest.raises(ValueError,match="STANDARDIZATION_QUALITY_GATE"):
            studio.save(child["id"],approved["revision"],[obj])
        with pytest.raises(ValueError,match="STANDARDIZATION_QUALITY_GATE"):
            studio.export_bytes()
        assert studio.get_asset(child["id"])["revision"]==approved["revision"]

def test_strict_qt_preview_matches_gate(qt_app_for_standardization):
    from backend.studio.db import demo_png
    from desktop.preparation_dialog import PreparationDialog
    from PySide6.QtWidgets import QDialogButtonBox
    dialog=PreparationDialog(demo_png(),strict=True)
    try:
        dialog.output_profile.setCurrentText("512")
        dialog.render_preview()
        ok=dialog.buttons.button(QDialogButtonBox.StandardButton.Ok)
        assert ok.isEnabled() and dialog.recipe.crop[2:]==(512,512)
        dialog.w.setValue(511)
        dialog.render_preview()
        assert not ok.isEnabled() and dialog.preview_sha is None
        dialog.output_profile.setCurrentText("1024")
        dialog.render_preview()
        assert not ok.isEnabled()
    finally:
        dialog.close()

@pytest.fixture
def qt_app_for_standardization():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])

@pytest.mark.parametrize("mode",["single","profile"])
def test_project_sara_requires_attribute_recheck_and_receipt_replay(tmp_path,mode):
    """MOCK authority only; base receipt, independent replay, and derivative idempotency."""
    import cv2  # mandatory dependency in the three-OS desktop CI
    authority = MockCatalog(tmp_path)
    session = MockSession("annotator-a", "plants")
    registry = TaxonomyAuthority(authority)
    row, (_, raw) = registry.admin_current("taxonomy-admin-plants")
    snapshot = json.loads(raw)
    snapshot["taxonomyVersion"] = "2.0.0"
    snapshot["attributeDefinitions"] = [{
        "attributeId": "severity", "name": "severity", "scope": "INSTANCE",
        "categoryIds": ["PL-DAMAGE"], "type": "INT", "required": True,
        "constraints": {"min": 1, "max": 5},
    },{
        "attributeId": "disease", "name": "disease", "scope": "INSTANCE",
        "categoryIds": ["PL-DAMAGE"], "type": "ENUM", "required": True,
        "constraints": {"options": ["A", "B"]}, "augmentationPolicy": "INHERIT",
    }]
    snapshot["augmentationPolicy"]={"version":1,"targetSizes":[[64,48]],"angles":[180],"photometricVariants":[]}
    registry.activate("taxonomy-admin-plants", row["generation"], snapshot_bytes(snapshot))
    descriptor, raw = registry.current(session)

    with DesktopStudio(workspace_for(tmp_path, session)) as studio:
        cache = TaxonomyCache(studio, session, authority)
        cache.store(descriptor, raw)
        remote = authority.list_sources(session, media="IMAGE")[0]
        authority.change_lease(session, remote.task_id, 0, "claim")
        root = MockIntake(studio, session, authority).receive(remote)[0]
        studio.bind_project_taxonomy(cache, descriptor, root["id"], ["PL-LEAF"])
        assert root["width"] >= 64 and root["height"] >= 48
        roi = ((root["width"]-64)//2, (root["height"]-48)//2, 64, 48)
        before={a["id"] for a in studio.list_assets()}
        with pytest.raises(ValueError,match="TARGET_SIZE_NOT_ALLOWED"):
            studio.prepare_image(root["id"],0,Recipe(crop=(roi[0],roi[1],32,32)))
        assert {a["id"] for a in studio.list_assets()}==before
        base = studio.prepare_image(root["id"], 0, Recipe(crop=roi))
        studio.set_material_categories(cache, base["id"], 0, ["PL-LEAF"])
        obj = {"id": "spot", "categoryId": "PL-DAMAGE",
               "points": [[8, 9], [22, 9], [22, 20], [8, 20]]}
        draft = studio.save(base["id"], 0, [obj])
        values = {"material": {}, "instances": {"spot": {"severity": 3,"disease":"A"}}}
        edited = studio.set_semantic_attributes(base["id"], draft["revision"], values)
        parent = studio.approve_mock(base["id"], edited["revision"])
        before={a["id"] for a in studio.list_assets()}
        with pytest.raises(ValueError,match="ANGLE_NOT_ALLOWED"):
            studio.inspect_rotation_profile(parent["id"],parent["revision"],"LIGHT")
        with pytest.raises(ValueError,match="ANGLE_NOT_ALLOWED"):
            studio.augment_parameterized(parent["id"],parent["revision"],"ROTATE_AFFINE",{"degrees":90,"photometric":[]})
        with pytest.raises(ValueError,match="PHOTOMETRIC_VARIANT_NOT_ALLOWED"):
            studio.augment_parameterized(parent["id"],parent["revision"],"ROTATE_AFFINE",
                {"degrees":180,"photometric":[{"operation":"BRIGHTNESS","parameters":{"factor":1.1}}]})
        assert {a["id"] for a in studio.list_assets()}==before
        if mode=="single":
            child = studio.augment_parameterized(parent["id"], parent["revision"],
                        "ROTATE_AFFINE", {"degrees": 180, "photometric": []})
        else:
            plan=studio.inspect_rotation_profile(parent["id"],parent["revision"],"CUSTOM",step=180)
            assert plan["report"]["admitted"]==1
            child,=studio.augment_rotation_profile(parent["id"],parent["revision"],"CUSTOM",step=180,
                                                      confirmation_token=plan["confirmationToken"])
        assert child["status"] == "DRAFT"
        assert [(x["id"], x["categoryId"]) for x in child["objects"]] == [("spot", "PL-DAMAGE")]
        assert child["groupId"] == root["groupId"]
        assert studio.semantic_attributes(parent["id"])["values"] == values
        assert studio.semantic_attributes(child["id"])["values"]=={"material":{},"instances":{"spot":{"disease":"A"}}}
        with pytest.raises(ValueError, match="MATERIAL_CLASSIFICATION_REQUIRED"):
            studio.approve_mock(child["id"],child["revision"],coverage_confirmed=True)
        child=studio.set_material_categories(cache,child["id"],child["revision"],["PL-LEAF"])
        assert studio.semantic_attributes(child["id"])["values"]["instances"]["spot"]=={"disease":"A"}
        with pytest.raises(ValueError, match="REQUIRED_ATTRIBUTE"):
            studio.approve_mock(child["id"], child["revision"], coverage_confirmed=True)
        assert studio.get_asset(child["id"])["revision"] == child["revision"]
        reviewed = studio.set_semantic_attributes(child["id"], child["revision"],
                    {"material": {}, "instances": {"spot": {"severity": 4,"disease":"A"}}})
        with pytest.raises(ValueError, match="SARA_COVERAGE_REVIEW_REQUIRED"):
            studio.approve_mock(child["id"], reviewed["revision"])
        approved = studio.approve_mock(child["id"], reviewed["revision"], coverage_confirmed=True)
        assert studio.semantic_attributes(parent["id"])["values"] == values
        assert studio.semantic_attributes(approved["id"])["values"]["instances"]["spot"]["severity"] == 4
        outbox = MockOutbox(studio, session, authority)
        with pytest.raises(ValueError,match="SARA_BASE_RECEIPT_REQUIRED"):
            outbox.stage(approved["id"],approved["revision"])
        assert outbox.jobs()==[]
        base_job=outbox.stage(parent["id"],parent["revision"])
        base_receipt=outbox.send(base_job["id"])
        job=outbox.stage(approved["id"],approved["revision"])
        preview=outbox.preview(job["id"])
        meta=preview["documents"]["metadata.json"]
        assert meta["format"]=="MLF_MOCK_SEMANTIC_SUBMISSION_8"
        assert meta["sara"]["baseReceiptId"]==base_receipt["receiptId"]
        assert meta["sara"]["baseImageId"]==parent["id"]
        assert meta["split"]=="UNASSIGNED"
        assert preview["image"]==studio.get_image(approved["id"])
        from backend.studio.mock_submission import validate
        from test_prepared_submission import archive_bytes, rehash
        raw=archive_bytes(studio,job)
        for tamper in (
            lambda m:m["sara"].update(baseReceiptId="foreign"),
            lambda m:m["sara"]["recipe"]["parameters"].update(degrees=90),
            lambda m:m["sara"].update(generatedInstances=[]),
            lambda m:m["sara"].update(coverageConfirmed=False),
        ):
            with pytest.raises(ValueError):
                validate(rehash(raw,tamper),session,authority)
        with transaction(authority.db) as db:
            assert db.execute("SELECT count(*) FROM semantic_mock_receipts").fetchone()[0]==1
        def lost_response():
            raise RuntimeError("SARA commit response lost")
        with pytest.raises(RuntimeError,match="SARA commit response lost"):
            outbox.send(job["id"],after_authority_commit=lost_response)
        assert next(j for j in outbox.jobs() if j["id"]==job["id"])["state"]=="COMMIT_UNKNOWN"
        outbox=MockOutbox(studio,session,authority)
        receipt=outbox.send(job["id"])
        assert receipt["status"]=="MOCK_ACCEPTED" and receipt["reviewStatus"]=="PENDING_REVIEW"
        assert outbox.send(job["id"])==receipt
        assert outbox.stage(approved["id"],approved["revision"])["id"]==job["id"]
        from backend.studio.mock_review import MockReview
        assert MockReview(authority).preview("reviewer-plants",session.user_id,job["id"])[0]==receipt
        with transaction(authority.db) as db:
            assert db.execute("SELECT count(*) FROM semantic_mock_receipts").fetchone()[0]==2
        assert studio.get_asset(approved["id"])["status"]=="APPROVED"
        # Server must independently require a review reason for changed invariant attributes.
        with pytest.raises(ValueError,match="SARA_EDIT_REVIEW_REQUIRED"):
            validate(rehash(raw,lambda m:m["attributes"]["instances"]["spot"].update(disease="B")),session,authority)
        corrected=studio.set_semantic_attributes(approved["id"],approved["revision"],
                     {"material":{},"instances":{"spot":{"severity":4,"disease":"B"}}})
        with pytest.raises(ValueError,match="SARA_EDIT_REVIEW_REQUIRED"):
            studio.approve_mock(corrected["id"],corrected["revision"],coverage_confirmed=True)
        corrected=studio.approve_mock(corrected["id"],corrected["revision"],coverage_confirmed=True,
                                      edit_reason="Taxonomy invariant corrected after source review")
        changed_job=outbox.stage(corrected["id"],corrected["revision"])
        changed_meta=outbox.preview(changed_job["id"])["documents"]["metadata.json"]
        assert changed_meta["sara"]["editReview"]["report"]["changes"][0]["changedInheritedAttributes"]==["disease"]
        changed_raw=archive_bytes(studio,changed_job)
        assert validate(changed_raw,session,authority)["revision"]==corrected["revision"]
        with pytest.raises(ValueError,match="SARA_EDIT_REVIEW_MISMATCH"):
            validate(rehash(changed_raw,lambda m:m["sara"]["editReview"]["report"].update(changes=[])),session,authority)
        changed_receipt=outbox.send(changed_job["id"])
        assert changed_receipt["receiptId"]!=receipt["receiptId"]
        assert outbox.send(changed_job["id"])==changed_receipt


def test_invalid_attribute_inheritance_policy():
    from backend.studio.project_taxonomy import fixture_snapshot, descriptor_from_bytes
    _, raw=fixture_snapshot(MockSession("annotator-a","plants"))
    snap=json.loads(raw)
    definition={"attributeId":"v","name":"v","scope":"INSTANCE","categoryIds":["PL-DAMAGE"],
                "type":"BOOL","required":False,"constraints":{},"augmentationPolicy":"INHERIT"}
    snap["attributeDefinitions"]=[definition]
    descriptor_from_bytes(snapshot_bytes(snap))
    definition["augmentationPolicy"]="COPY_EVERYTHING"
    with pytest.raises(ValueError,match="augmentationPolicy"):
        descriptor_from_bytes(snapshot_bytes(snap))
    definition.update(augmentationPolicy="INHERIT",scope="MATERIAL",categoryIds=["PL-LEAF"])
    with pytest.raises(ValueError,match="augmentationPolicy"):
        descriptor_from_bytes(snapshot_bytes(snap))


def test_project_policy_validation():
    from backend.studio.project_augmentation_policy import validate,check_candidate
    policy={"version":1,"targetSizes":[[64,48]],"angles":[180],
            "photometricVariants":[[{"operation":"BRIGHTNESS","parameters":{"factor":1.1}}]]}
    validate(policy)
    check_candidate(True,policy,64,48,{"degrees":180,"photometric":policy["photometricVariants"][0]})
    with pytest.raises(ValueError,match="PHOTOMETRIC_VARIANT_NOT_ALLOWED"):
        check_candidate(True,policy,64,48,{"degrees":180,"photometric":[{"operation":"BRIGHTNESS","parameters":{"factor":1.2}}]})
    with pytest.raises(ValueError,match="PHOTOMETRIC_POLICY_REQUIRED"):
        check_candidate(True,None,64,48,{"degrees":180,"photometric":policy["photometricVariants"][0]},creation=True)
    for patch in ({"targetSizes":[[64,48],[64,48]]},{"angles":[True]},{"version":True},{"photometricVariants":[[]]}):
        with pytest.raises(ValueError,match="PROJECT_AUGMENTATION_POLICY"):
            validate({**policy,**patch})


def test_project_target_size_enforced_in_qt_preview(qt_app_for_standardization):
    from backend.studio.db import demo_png
    from desktop.preparation_dialog import PreparationDialog
    from PySide6.QtWidgets import QDialogButtonBox
    dialog=PreparationDialog(demo_png(),strict=True,target_sizes=[[512,512],[64,48]])
    try:
        assert dialog.output_profile.findText("640")==-1
        dialog.select_crop(8,8,64,48)
        dialog.render_preview()
        ok=dialog.buttons.button(QDialogButtonBox.StandardButton.Ok)
        assert ok.isEnabled() and dialog.preview_sha
        dialog.select_crop(8,8,64,64)
        dialog.render_preview()
        assert not ok.isEnabled() and dialog.preview_sha is None
        assert "TARGET_SIZE_NOT_ALLOWED" in dialog.info.text()
    finally:
        dialog.close()
