"""Actual isolated MOCK authority, wire and publication integration."""
from copy import deepcopy
import uuid

import pytest

from backend.studio.training_class_mapping import canonical,digest,json_object
from test_cv2d_keypoints import kp_policy,claim,revision_content,wide_schema,HEALTHY_CODE


@pytest.fixture(params=["bbox","intent","segmentation"])
def prepared(tmp_path,request):
    from PIL import Image
    from backend.studio.db import transaction,preview_readonly_scope
    from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
    from backend.studio.mock_intake import MockIntake
    from backend.studio.mock_outbox import MockOutbox
    from backend.studio.mock_review import MockReview
    from backend.studio.cv2d_policy_authority import _ensure
    from backend.studio.project_taxonomy import TaxonomyAuthority,TaxonomyCache
    from backend.studio.service import Studio,DesktopStudio
    from backend.studio.source_local import register
    from backend.studio.cv2d_revision_draft import _context
    from backend.studio.authority_recovery import backup_authority
    from backend.studio.cv2d_keypoint_storage import persist_keypoint_snapshot
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    if request.param in ("iste-observations","iste-mask-observations"):
        from backend.studio.project_taxonomy import snapshot_bytes
        from backend.studio.typed_attributes import OBSERVATION_STATES
        registry=TaxonomyAuthority(authority)
        row,(_,old)=registry.admin_current("taxonomy-admin-plants")
        value=json_object(old);value["taxonomyVersion"]="2.0.0"
        value["attributeDefinitions"]=[dict(attributeId="AU-demo",name="AU-demo",scope="INSTANCE",
            categoryIds=["PL-DAMAGE"],type="ENUM",required=False,
            constraints={"options":list(OBSERVATION_STATES)},augmentationPolicy="REVIEW")]
        value["attributeDefinitions"].append(dict(value["attributeDefinitions"][0],attributeId="AU-unset",name="AU-unset"))
        registry.activate("taxonomy-admin-plants",row["generation"],snapshot_bytes(value))
    session=MockSession("annotator-a","plants")
    workspace=workspace_for(authority.root,session)
    factory=DesktopStudio if request.param=="bootstrap-prepared" else Studio
    with factory(workspace) as studio:
        MockIntake(studio,session,authority)
        d,t=TaxonomyAuthority(authority).current(session)
        cache=TaxonomyCache(studio,session,authority);cache.store(d,t)
        path=tmp_path/"root.png";image=Image.new("RGB",(64,48) if request.param=="bootstrap-prepared" else (7,3),(10,20,30))
        image.putpixel((0,1),(250,0,0));image.save(path)
        asset=studio.import_file(path);identifier=asset["id"]
        studio.bind_project_taxonomy(cache,d,identifier,["PL-LEAF"])
        if request.param=="bootstrap-prepared":
            from backend.studio.preparation import Recipe
            asset=studio.prepare_image(identifier,0,Recipe(crop=(8,8,32,24)))
            identifier=asset["id"]
        if request.param not in ("bootstrap-local","bootstrap-prepared"):
            source=register(studio,session,authority,identifier,confirmed=True)
            authority.change_lease(session,source.task_id,0,"claim")
        MockOutbox(studio,session,authority);MockReview(authority)
        with transaction(authority.db,write=True) as db:_ensure(db)
        objects=[{"id":"obj","categoryId":"PL-DAMAGE","points":[[0,0],[7,0],[7,3],[0,3]]}]
        if request.param in ("segmentation","transform-segmentation"):
            objects[0]["points"]=[[0,0],[7,0],[0,3]]
        if request.param in ("mask-segmentation","transform-mask-segmentation"):
            import numpy as np
            from backend.studio.geometry import mask_from_array
            mask=np.zeros((3,7),dtype=np.uint8);mask[:,:4]=1;mask[2,3]=0
            objects=[{"id":"obj","categoryId":"PL-DAMAGE","geometryType":"MASK","maskRle":mask_from_array(mask,7,3)}]
        if request.param in ("multi","bootstrap-multi"):
            objects.append(dict(objects[0],id="obj-2",categoryId="PL-HEALTHY"))
        if request.param in ("iste-observations","iste-mask-observations","iste-plain"):
            from backend.studio.cv2d_task_policy import build_policy
            from backend.studio.cv2d_policy_authority import publish
            from backend.studio.cv2d_revision_draft import save_runtime_geometry_draft,build_iste_operation_chain
            from backend.studio.cv2d_geometry import iste_manual_candidate
            base=studio.save(identifier,0,[])
            sem=build_policy(d,t,"SEMANTIC_SEGMENTATION",domain="wire-iste",
                 guideline_version="1",guideline_text="Review territory.")
            sha=publish(authority,"taxonomy-admin-plants",sem)
            facts=[(sem,sha,{"pixelCoverage":"FOREGROUND_ONLY"})]
            draft=save_runtime_geometry_draft(studio,session,authority,identifier,base["revision"],
                   [],facts,{},migrate=True)["asset"]
            categories={r["categoryId"]:r["name"] for r in json_object(t)["categories"]
                        if r["code"] in {x["category_code"] for x in json_object(sem)["classes"]}}
            hints={}
            if request.param=="iste-mask-observations":
                import numpy as np
                from backend.studio.geometry import mask_from_array
                mask=np.zeros((3,7),dtype=np.uint8);mask[:,:5]=1
                obj={"id":"obj","categoryId":"PL-DAMAGE","geometryType":"MASK","maskRle":mask_from_array(mask,7,3)}
                mask[:,4]=0
                operations=(("BRUSH",obj),("ERASER",dict(obj,maskRle=mask_from_array(mask,7,3))))
            else:
                operations=(("DRAW",objects[0]),("POLYGON_EDIT",dict(objects[0],points=[[0,0],[6,0],[6,3],[0,3]])))
            for tool,candidate in operations:
                identity,_=studio.segmentation_input(identifier)
                before=draft["objects"]
                after,new_hints,evidence=iste_manual_candidate(before,7,3,categories,hints,set(),tool,candidate)
                chain,chain_sha,final,final_hints=build_iste_operation_chain(identity,d.sha256,sha,categories,before,hints,
                    set(),[{"kind":"MANUAL","evidence":evidence}])
                assert final==after and final_hints==new_hints
                draft=save_runtime_geometry_draft(studio,session,authority,identifier,draft["revision"],after,facts,new_hints,
                    iste_policy_sha=sha,iste_chain=(chain,chain_sha))["asset"]
                hints=new_hints
        elif request.param in ("intent","segmentation","mask-segmentation","bootstrap-intent","bootstrap-segmentation","transform-segmentation","transform-mask-segmentation"):
            from backend.studio.cv2d_task_policy import build_policy
            from backend.studio.cv2d_policy_authority import publish
            from backend.studio.cv2d_revision_draft import save_runtime_geometry_draft
            base=studio.save(identifier,0,[])
            profile="INSTANCE_SEGMENTATION" if request.param.endswith("segmentation") else "OBJECT_DETECTION"
            detection=build_policy(d,t,profile,domain="wire-intent",
                guideline_version="1",guideline_text="Review bounds.")
            publish(authority,"taxonomy-admin-plants",detection)
            draft=save_runtime_geometry_draft(studio,session,authority,identifier,base["revision"],
                objects,[claim(detection)],{"obj":({"intent":"REGION_CONTOUR","sourceTool":"BRUSH" if request.param.endswith("mask-segmentation") else "DRAW"}
                    if request.param.endswith("segmentation") else {"intent":"AXIS_ALIGNED_BOUND","sourceTool":"BOX"})},
                migrate=True)["asset"]
        else:
            draft=studio.save(identifier,0,objects)
        if request.param=="bootstrap-classification":
            from backend.studio.cv2d_task_policy import build_policy
            from backend.studio.cv2d_policy_authority import publish
            from backend.studio.cv2d_revision_draft import save_task_draft
            classifier=build_policy(d,t,"CLASSIFICATION",domain="material",
                classification_mode="MULTI_LABEL",guideline_version="1",guideline_text="Review material.")
            publish(authority,"taxonomy-admin-plants",classifier)
            draft=save_task_draft(studio,session,authority,identifier,draft["revision"],
                [(classifier,digest(classifier),{"classStates":{"001001000":"POSITIVE"},"domainComplete":True})])["asset"]
        if request.param.startswith("bootstrap"):
            return tmp_path,authority.root,session,identifier,draft,(classifier if request.param=="bootstrap-classification" else None)
        p=kp_policy(d,t,schema=dict(wide_schema(17),definitionId="demo-17")) if request.param=="multi" else kp_policy(d,t)
        if request.param.startswith("transform-"):
            from backend.studio.cv2d_keypoint_policy import build_keypoint_policy,TRANSFORM_OPERATIONS
            value=json_object(p)
            p=build_keypoint_policy(d,t,domain=value["domain"],selection_mode="EXACT",
                category_code=value["scopeCategoryCode"],guideline_version="1",guideline_text="Reviewed identity for these transforms.",
                definitions=value["landmarkDefinitions"],transform_operations=sorted(TRANSFORM_OPERATIONS))
        claims=[claim(p)]
        with preview_readonly_scope(),transaction(studio.db_path) as db:
            _,rev,_=_context(studio,db,session,authority,identifier,draft["revision"],d,t)
        content=revision_content(d,t,rev,p)
        if request.param.endswith("segmentation") or request.param in ("iste-observations","iste-mask-observations","iste-plain"):content["instances"][0]["regionRole"]="TRUE_SEGMENTATION"
        if request.param.startswith("transform-"):content["instances"][0]["points"][-1]["xy"]=[3.,1.]
        if request.param=="multi":
            other=kp_policy(d,t,domain="other",code=HEALTHY_CODE,
                            schema=dict(wide_schema(21),definitionId="demo-21"))
            claims.append(claim(other))
            content["instances"]+=revision_content(d,t,rev,other)["instances"]
    backup=tmp_path/"backup"
    anchor=backup_authority(authority.root,backup,owner="qualification",offline=True)["manifestSha256"]
    root=tmp_path/"keypoints"
    head=persist_keypoint_snapshot(backup,root,anchor,owner="qualification",session=session,
        identifier=identifier,expected=draft["revision"],claims=claims,content=content)
    return tmp_path,root,session,identifier,head,p


def test_authority_wire_review_and_published_bytes(prepared):
    from backend.studio.cv2d_keypoint_publication import (publish_policy_snapshot,submit_snapshot,
        review_snapshot,publish_approved_revision,_build,_receipt)
    from backend.studio.cv2d_keypoint_storage import _selected_pair
    from backend.studio.cv2d_keypoint_wire import validate,dispatch
    from backend.studio.db import transaction
    from backend.studio.cv2d_submission import _read,_pack,_manifest,checksums,_json
    tmp,root,session,identifier,head,p=prepared
    common={"owner":"qualification","offline":True}
    n,sha=head["revision"],head["evidenceSha256"]
    with pytest.raises(ValueError,match="CV2D_POLICY_NOT_APPROVED"):
        _build(root,session,identifier,n,sha,digest(p))
    with pytest.raises(PermissionError):
        publish_policy_snapshot(root,tmp/"bad-admin",**common,administrator="annotator-a",raw=p)
    pub=tmp/"policy"
    publish_policy_snapshot(root,pub,**common,administrator="taxonomy-admin-plants",raw=p)
    with pytest.raises(ValueError,match="CV2D_POLICY_VERSION_CONFLICT"):
        publish_policy_snapshot(pub,tmp/"conflict",**common,administrator="taxonomy-admin-plants",raw=p)
    raw=_build(pub,session,identifier,n,sha,digest(p))
    with _selected_pair(pub,session) as (_,authority,_,_):
        info=validate(raw,session,authority)
        assert dispatch(raw,session,authority)==info and info["keypoints"]
        assert _build(pub,session,identifier,n,sha,digest(p))==raw
        payload=_read(raw)
        unknown=_json(payload.pop("manifest.json"))
        unknown["schemaVersion"]="3.9.0"
        payload["manifest.json"]=canonical(unknown)
        payload["checksums.sha256"]=checksums(payload)
        with pytest.raises(ValueError,match="KEYPOINT_WIRE_UNKNOWN_VERSION"):
            dispatch(_pack(payload),session,authority)

        def mutate(name,change):
            payload=_read(raw)
            manifest=_json(payload.pop("manifest.json"))
            value=_json(payload[name]);change(value);payload[name]=canonical(value)
            payload["manifest.json"]=canonical(_manifest(_json(payload["annotation.json"]),
                manifest["createdAt"],payload,"3.2.0"))
            payload["checksums.sha256"]=checksums(payload)
            return _pack(payload)
        for name,change in (
            ("instances.coco.json",lambda v:v["annotations"][0]["keypoints"].__setitem__(2,1)),
            ("metadata.json",lambda v:v["keypoints"]["policyReceipts"][digest(p)].__setitem__("actor","forged")),
            ("metadata.json",lambda v:v["keypoints"].__setitem__("extra",True)),
            ("task-evidence.json",lambda v:v["landmarkContent"]["instances"][0]["points"][0].__setitem__("state","UNKNOWN")),
            ("annotation.json",lambda v:v.__setitem__("saraProvenanceSha256","a"*64))):
            with pytest.raises(ValueError):
                dispatch(mutate(name,change),session,authority)
    operation=str(uuid.uuid4());submitted=tmp/"submitted"
    result=submit_snapshot(pub,submitted,**common,session=session,identifier=identifier,number=n,
        evidence_sha=sha,policy_sha=digest(p),operation_id=operation)
    receipt=result["receipt"];assert receipt["archiveSha256"]==digest(raw)
    retry=tmp/"retry"
    repeated=submit_snapshot(submitted,retry,**common,session=session,identifier=identifier,number=n,
        evidence_sha=sha,policy_sha=digest(p),operation_id=operation)
    assert repeated["receipt"]==receipt
    with pytest.raises(ValueError,match="KEYPOINT_IDEMPOTENCY_CONFLICT"):
        submit_snapshot(submitted,tmp/"other-operation",**common,session=session,identifier=identifier,number=n,
            evidence_sha=sha,policy_sha=digest(p),operation_id=str(uuid.uuid4()))

    with pytest.raises(ValueError,match="KEYPOINT_APPROVAL_REQUIRED"):
        publish_approved_revision(submitted,tmp/"not-approved",**common,session=session,
                                  operation_id=operation,receipt_id=receipt["receiptId"])
    with pytest.raises(PermissionError):
        review_snapshot(submitted,tmp/"bad-review",**common,session=session,operation_id=operation,
                        receipt_id=receipt["receiptId"],reviewer="annotator-a")
    with pytest.raises(ValueError,match="KEYPOINT_REVIEW_CLAIM_REQUIRED"):
        review_snapshot(submitted,tmp/"no-claim",**common,session=session,operation_id=operation,
                        receipt_id=receipt["receiptId"],reviewer="reviewer-plants",decision="APPROVED")
    claimed=tmp/"claimed"
    review_snapshot(submitted,claimed,**common,session=session,operation_id=operation,
                    receipt_id=receipt["receiptId"],reviewer="reviewer-plants")
    approved=tmp/"approved"
    review_snapshot(claimed,approved,**common,session=session,operation_id=operation,
                    receipt_id=receipt["receiptId"],reviewer="reviewer-plants",decision="APPROVED")
    artifact=tmp/"artifact"
    manifest=publish_approved_revision(approved,artifact,**common,session=session,
                                       operation_id=operation,receipt_id=receipt["receiptId"])
    assert (artifact/"submission.zip").read_bytes()==raw
    assert digest((artifact/"instances.coco.json").read_bytes())==manifest["cocoSha256"]
    assert digest((artifact/manifest["imageFile"]).read_bytes())==manifest["imageSha256"]
    from pycocotools.coco import COCO
    from PIL import Image
    coco=COCO(str(artifact/"instances.coco.json"))
    image=coco.loadImgs([1])[0]
    with Image.open(artifact/image["file_name"]) as pixels:
        assert pixels.size==(image["width"],image["height"])
    assert manifest["trainingEligible"] is False
    from backend.studio.cv2d_keypoint_dataset import publish_keypoint_dataset, approved_selections
    import zipfile
    selected = [(session.user_id,operation,receipt["receiptId"],"VAL")]
    assert approved_selections(approved,session)[0]["receiptId"] == receipt["receiptId"]
    dataset = publish_keypoint_dataset(approved,tmp/"dataset",**common,reviewer="reviewer-plants",
        dataset_id="keypoints-test",expected_version=0,selections=selected)
    with zipfile.ZipFile(dataset["path"]) as z:
        assert digest(z.read("dataset-version.json")) == dataset["manifestSha256"]
        for line in z.read("checksums.sha256").decode().splitlines():
            sha_, name = line.split("  ",1)
            assert digest(z.read(name)) == sha_
        z.extractall(tmp/"dataset-reader")
        assert not _json(z.read("TRAIN/instances.json"))["images"]
        assert not _json(z.read("TEST/instances.json"))["images"]
    dataset_coco=COCO(str(tmp/"dataset-reader"/"VAL"/"instances.json"))
    assert len(dataset_coco.anns)==len(coco.anns)
    for img in dataset_coco.imgs.values():
        assert (tmp/"dataset-reader"/"VAL"/img["file_name"]).exists()
    with pytest.raises(ValueError,match="Cross-version split conflict"):
        publish_keypoint_dataset(dataset["authority"],tmp/"leak",**common,reviewer="reviewer-plants",
            dataset_id="keypoints-test",expected_version=1,
            selections=[(*selected[0][:3],"TEST")])
    assert not (tmp/"leak").exists()
    assert not (tmp/"not-approved").exists() and not (tmp/"no-claim").exists()
    from backend.studio.cv2d_keypoint_publication import revoke_approval_snapshot
    with pytest.raises(PermissionError):
        revoke_approval_snapshot(approved,tmp/"forged-revoke",**common,session=session,
            operation_id=operation,receipt_id=receipt["receiptId"],reviewer="annotator-a",reason="Correction")
    with pytest.raises(ValueError,match="KEYPOINT_REVOCATION_REASON"):
        revoke_approval_snapshot(approved,tmp/"empty-revoke",**common,session=session,
            operation_id=operation,receipt_id=receipt["receiptId"],reviewer="reviewer-plants",reason=" ")
    revoked=tmp/"revoked"
    revoke_approval_snapshot(approved,revoked,**common,session=session,operation_id=operation,
        receipt_id=receipt["receiptId"],reviewer="reviewer-plants",reason="Incorrect landmarks")
    with pytest.raises(ValueError,match="KEYPOINT_APPROVAL_REVOKED"):
        publish_keypoint_dataset(revoked,tmp/"revoked-dataset",**common,reviewer="reviewer-plants",
            dataset_id="keypoints-test",expected_version=0,selections=selected)
    assert not (tmp/"revoked-dataset").exists()
    def refuse_publish():
        raise RuntimeError("cancelled")
    with pytest.raises(RuntimeError,match="cancelled"):
        publish_keypoint_dataset(approved,tmp/"cancelled-dataset",**common,reviewer="reviewer-plants",
            dataset_id="keypoints-test",expected_version=0,selections=selected,before_publish=refuse_publish)
    assert not (tmp/"cancelled-dataset").exists()
    repeated_revoke=tmp/"repeated-revoke"
    revoke_approval_snapshot(revoked,repeated_revoke,**common,session=session,operation_id=operation,
        receipt_id=receipt["receiptId"],reviewer="reviewer-plants",reason="Incorrect landmarks")
    with pytest.raises(ValueError,match="KEYPOINT_REVOCATION_CONFLICT"):
        revoke_approval_snapshot(revoked,tmp/"conflicting-revoke",**common,session=session,
            operation_id=operation,receipt_id=receipt["receiptId"],reviewer="reviewer-plants",reason="Other reason")
    with pytest.raises(ValueError,match="KEYPOINT_APPROVAL_REVOKED"):
        publish_approved_revision(revoked,tmp/"revoked-artifact",**common,session=session,
            operation_id=operation,receipt_id=receipt["receiptId"])
    with pytest.raises(ValueError,match="KEYPOINT_APPROVAL_REVOKED"):
        submit_snapshot(revoked,tmp/"revoked-retry",**common,session=session,identifier=identifier,
            number=n,evidence_sha=sha,policy_sha=digest(p),operation_id=operation)
    assert (artifact/"submission.zip").read_bytes()==raw
    assert not (tmp/"revoked-artifact").exists()
    # Corrupt only the isolated test copy. An invalid audit event must not
    # become a valid revocation or permit a new artifact.
    import sqlite3
    db=sqlite3.connect(repeated_revoke/"mock-authority.sqlite3")
    try:
        row=db.execute("SELECT id,detail FROM team_events WHERE action='KEYPOINT_APPROVAL_REVOKED'").fetchone()
        detail=json_object(row[1].encode());detail["decisionSha256"]="0"*64
        db.execute("UPDATE team_events SET detail=? WHERE id=?",(canonical(detail).decode(),row[0]))
        db.commit()
    finally:db.close()
    with pytest.raises(ValueError,match="KEYPOINT_REVOCATION_MISMATCH"):
        publish_approved_revision(repeated_revoke,tmp/"corrupt-artifact",**common,session=session,
            operation_id=operation,receipt_id=receipt["receiptId"])
    assert not (tmp/"corrupt-artifact").exists()
    from test_cv2d_keypoints import definition
    with _selected_pair(approved,session) as (_,_,descriptor,taxonomy):
        changed=definition();changed["slots"][0]["name"]="Changed"
        conflicting=kp_policy(descriptor,taxonomy,schema=changed)
        changed["version"]=2
        replacement=kp_policy(descriptor,taxonomy,schema=changed)
    with pytest.raises(ValueError,match="KEYPOINT_DEFINITION_VERSION_CONFLICT"):
        publish_policy_snapshot(approved,tmp/"invalid-definition",**common,
            administrator="taxonomy-admin-plants",raw=conflicting,expected_sha=digest(p))
    superseded=tmp/"superseded"
    publish_policy_snapshot(approved,superseded,**common,administrator="taxonomy-admin-plants",
                            raw=replacement,expected_sha=digest(p))
    with pytest.raises(ValueError,match="CV2D_POLICY_NOT_CURRENT"):
        publish_approved_revision(superseded,tmp/"stale",**common,session=session,
                                  operation_id=operation,receipt_id=receipt["receiptId"])
    assert not (tmp/"stale").exists()



def test_publication_verifier_handles_empty_scope_inventory(tmp_path):
    import sqlite3
    from backend.studio.authority_recovery import AUTHORITY
    from backend.studio.cv2d_keypoint_publication import _verify_publications

    with sqlite3.connect(tmp_path / AUTHORITY) as db:
        db.execute("CREATE TABLE team_events(id INTEGER PRIMARY KEY, project TEXT, actor TEXT, action TEXT, target TEXT, detail TEXT, created_at TEXT)")
    _verify_publications(tmp_path)


@pytest.mark.parametrize("prepared",["bbox","intent","segmentation","mask-segmentation"],indirect=True)
def test_persisted_hflip_with_approved_parent(prepared,monkeypatch):
    from backend.studio.cv2d_keypoint_publication import (publish_policy_snapshot,submit_snapshot,
        review_snapshot,_build,validate_snapshot,revoke_approval_snapshot,publish_approved_revision)
    from backend.studio.cv2d_keypoint_augmentation import augment_keypoint_snapshot
    from backend.studio.cv2d_keypoint_storage import (read_keypoint_editor,backup_keypoint_authority,
        restore_keypoint_authority,save_keypoint_revision)
    from backend.studio.cv2d_keypoint_transform_preview import read_keypoint_hflip_preview
    from backend.studio.cv2d_submission import _read
    tmp,root,session,identifier,head,p=prepared
    common={"owner":"qualification","offline":True}
    args=dict(session=session,identifier=identifier,number=head["revision"],evidence_sha=head["evidenceSha256"])
    def augment(source, dest, **extra):
        return augment_keypoint_snapshot(source,dest,**common,**args,confirmed=True,**extra)
    with pytest.raises(ValueError,match="KEYPOINT_APPROVAL_REQUIRED"):
        augment(root,tmp/"unapproved")
    pub=tmp/"policy"
    publish_policy_snapshot(root,pub,**common,administrator="taxonomy-admin-plants",raw=p)
    operation=str(uuid.uuid4())
    submitted=tmp/"submitted"
    receipt=submit_snapshot(pub,submitted,**common,**args,policy_sha=digest(p),operation_id=operation)["receipt"]
    claimed=tmp/"claimed";approved=tmp/"approved"
    review=dict(session=session,operation_id=operation,receipt_id=receipt["receiptId"],reviewer="reviewer-plants")
    review_snapshot(submitted,claimed,**common,**review)
    review_snapshot(claimed,approved,**common,**review,decision="APPROVED")
    expected=read_keypoint_hflip_preview(approved,session,identifier,args["number"],args["evidence_sha"])
    def fail(phase):
        if phase=="BEFORE_COMMIT":raise RuntimeError("injected rollback")
    with pytest.raises(RuntimeError,match="injected rollback"):
        augment(approved,tmp/"failed",checkpoint=fail)
    assert not (tmp/"failed").exists()
    dest=tmp/"augmented"
    # Actual regular StudioWindow, same Canvas and inspector with no mocked
    # worker or persistence; only consent and file chooser are supplied.
    from PySide6.QtWidgets import QApplication,QDialog,QFileDialog,QMessageBox,QInputDialog
    from desktop.app import StudioWindow
    from desktop.keypoint_studio import KeypointContextDialog
    from backend.studio.service import Studio
    from backend.studio.mock_catalog import workspace_for
    from backend.studio.cv2d_keypoint_import import read_keypoint_coco_preview
    app=QApplication.instance() or QApplication([])
    studio=Studio(workspace_for(tmp/"authority",session))
    if "geometryIntentSha256" in head:
        from desktop.client_shell import ClientWindow
        from backend.studio.mock_catalog import MockCatalog
        monkeypatch.setenv("MLF_KEYPOINT_ROOT",str(approved))
        window=ClientWindow(studio,session,MockCatalog(tmp/"authority",mlh915=True))
        window.open_page(window.editor_page)
    else:window=StudioWindow(studio)
    window.resize(1280,800);window.show();app.processEvents()
    try:
        window.load_asset(identifier)
        monkeypatch.setattr(KeypointContextDialog,"exec",lambda self:QDialog.DialogCode.Accepted)
        monkeypatch.setattr(KeypointContextDialog,"context",
            lambda self:(approved,session,identifier,args["number"],args["evidence_sha"]))
        window.toggle_keypoints()
        panel=window.keypoint_panel
        assert panel is not None and panel.augment.isEnabled()
        assert window.mock_augmentation_btn.isEnabled() and window.augmentation_entry()[0]=="KEYPOINTS"
        monkeypatch.setattr(QMessageBox,"question",lambda *a,**k:QMessageBox.StandardButton.Yes)
        native_export=tmp/"native-approved-coco"
        monkeypatch.setattr(QFileDialog,"getSaveFileName",lambda *a,**k:(str(native_export),""))
        panel.approved_export.click()
        assert (native_export/"instances.coco.json").is_file(),panel.status.text()
        assert json_object((native_export/"manifest.json").read_bytes())["receiptId"]==receipt["receiptId"]
        assert panel.root==approved and panel.revision==args["number"]
        if "geometryIntentSha256" not in head:
            native_dataset=tmp/"native-dataset"
            from PySide6.QtWidgets import QDialog
            original_exec=QDialog.exec
            def accept_selection(dialog):
                if dialog.windowTitle()=="Keypoints · датасет COCO":return QDialog.DialogCode.Accepted
                return original_exec(dialog)
            with monkeypatch.context() as patch:
                patch.setattr(QDialog,"exec",accept_selection)
                patch.setattr(QFileDialog,"getSaveFileName",lambda *a,**k:(str(native_dataset),""))
                panel.dataset_export.click()
            assert (native_dataset/"dataset.zip").is_file(),panel.status.text()
        monkeypatch.setattr(QFileDialog,"getSaveFileName",lambda *a,**k:(str(dest),""))
        from PySide6.QtWidgets import QPushButton,QDialog
        original_exec=QDialog.exec
        def choose_transform(dialog):
            if dialog.objectName()=="keypoint_augmentation_operations":
                for name in ("VFLIP","Rotation","Crop"):
                    button=dialog.findChild(QPushButton,"keypoint_augmentation_"+name)
                    assert not button.isEnabled() and button.toolTip()
                dialog.findChild(QPushButton,"keypoint_augmentation_HFLIP").click()
                return dialog.result()
            return original_exec(dialog)
        with monkeypatch.context() as patch:
            patch.setattr(QDialog,"exec",choose_transform)
            window.mock_augmentation_btn.click()
        child,sha=panel.identifier,panel.evidence_sha
        assert child!=identifier and panel.revision==1 and panel.root==dest,panel.status.text()
        assert panel.canvas.image.width()==7 and panel.canvas.image.height()==3
        assert panel.canvas.landmarks["instances"]==expected["landmarks"]["instances"]
        assert panel.coco_preview.isEnabled()
        # A saved derivative can be reopened again using the family control.
        monkeypatch.setattr(QInputDialog,"getItem",lambda *a,**k:(a[3][0],True))
        panel.family.click()
        assert panel.identifier==identifier
        panel.family.click()
        assert panel.identifier==child and panel.evidence_sha==sha
        assert window.leave_keypoints()
        assert window.asset["id"]==identifier
    finally:
        window.close();window.deleteLater();app.processEvents()
    preview=read_keypoint_coco_preview(dest,session,child,1,sha,digest(p))
    assert preview["image"]==expected["image"]
    view=read_keypoint_editor(dest,session,child,1,sha)
    assert view["image"]==expected["image"] and view["objects"]==expected["objects"]
    from PIL import Image
    from io import BytesIO
    assert Image.open(BytesIO(view["image"])).convert("RGB").getpixel((6,1))==(250,0,0)
    assert view["landmarks"]["instances"]==expected["landmarks"]["instances"]
    if view["landmarks"]["instances"][0]["regionRole"]=="TRUE_SEGMENTATION":
        import numpy as np
        from backend.studio.geometry import coco_stats
        from pycocotools import mask as coco_mask
        parent=read_keypoint_editor(approved,session,identifier,args["number"],args["evidence_sha"])
        a=coco_mask.decode(coco_stats(parent["objects"][0],7,3)["rle"])
        b=coco_mask.decode(coco_stats(view["objects"][0],7,3)["rle"])
        assert np.array_equal(b,np.fliplr(a)) and not np.array_equal(a,b)
    assert read_keypoint_editor(approved,session,identifier,args["number"],args["evidence_sha"])["evidenceSha256"]==args["evidence_sha"]
    with pytest.raises(ValueError,match="KEYPOINT_HFLIP_DUPLICATE"):
        augment(dest,tmp/"duplicate")
    with pytest.raises(ValueError,match="KEYPOINT_HFLIP_DUPLICATE"):
        read_keypoint_hflip_preview(dest,session,identifier,args["number"],args["evidence_sha"],for_augmentation=True)
    with pytest.raises(ValueError,match="KEYPOINT_HFLIP_PARENT_UNSUPPORTED"):
        read_keypoint_hflip_preview(dest,session,child,1,sha,for_augmentation=True)
    raw=_build(dest,session,child,1,sha,digest(p))
    assert validate_snapshot(dest,session,raw)["assetId"]==child
    from backend.studio.cv2d_keypoint_augmentation import replay
    from backend.studio.cv2d_keypoint_storage import _selected_pair
    payload=_read(raw);source=json_object(payload["metadata.json"])["source"]
    revision=json_object(payload["annotation.json"])
    from backend.studio.cv2d_keypoint_augmentation import _parent_intent
    intent=_parent_intent(payload)
    assert (intent is not None)==("geometryIntentSha256" in head)
    with _selected_pair(dest,session) as (_,authority,_,_):
        for key in ("parentReceiptId","parentArchiveSha256","parentDecisionSha256","parentEvidenceSha256"):
            with pytest.raises(ValueError,match="KEYPOINT_HFLIP_REPLAY"):
                replay(authority,session,dict(source,**{key:"0"*64}),revision,view["image"],intent=intent)
        with pytest.raises(ValueError,match="KEYPOINT_HFLIP_REPLAY"):
            replay(authority,session,source,revision,b"tampered",intent=intent)
    if intent is not None:
        with _selected_pair(dest,session) as (_,authority,_,_):
            with pytest.raises(ValueError,match="KEYPOINT_HFLIP_INTENT_REPLAY"):
                replay(authority,session,source,revision,view["image"])
    assert _read(raw)["images/canonical.png"]==expected["image"]
    # Independent child review is mandatory. The parent's receipt cannot be
    # used to publish the child. Verify real approved COCO bytes afterwards.
    child_op=str(uuid.uuid4());child_sub=tmp/"child-submitted"
    child_receipt=submit_snapshot(dest,child_sub,**common,session=session,identifier=child,number=1,
        evidence_sha=sha,policy_sha=digest(p),operation_id=child_op)["receipt"]
    child_review=dict(session=session,operation_id=child_op,receipt_id=child_receipt["receiptId"],
                      reviewer="reviewer-plants")
    with pytest.raises(ValueError,match="KEYPOINT_APPROVAL_REQUIRED"):
        publish_approved_revision(child_sub,tmp/"child-unapproved",**common,session=session,
            operation_id=child_op,receipt_id=child_receipt["receiptId"])
    child_claim=tmp/"child-claimed";child_approved=tmp/"child-approved"
    review_snapshot(child_sub,child_claim,**common,**child_review)
    review_snapshot(child_claim,child_approved,**common,**child_review,decision="APPROVED")
    artifact=tmp/"child-artifact"
    publish_approved_revision(child_approved,artifact,**common,session=session,operation_id=child_op,
                              receipt_id=child_receipt["receiptId"])
    from pycocotools.coco import COCO
    coco=COCO(str(artifact/"instances.coco.json"))
    assert coco.loadAnns(coco.getAnnIds())[0]["keypoints"]==[5.0,1.0,2]*3
    assert (artifact/"images/canonical.png").read_bytes()==expected["image"]
    from backend.studio.cv2d_keypoint_dataset import publish_keypoint_dataset,approved_selections
    import zipfile
    candidates=approved_selections(child_approved,session)
    assert {i["assetId"] for i in candidates}=={identifier,child}
    selection=[(session.user_id,i["operationId"],i["receiptId"],"TRAIN") for i in candidates]
    bundle_args=dict(reviewer="reviewer-plants",dataset_id="keypoints-family",expected_version=0)
    family=publish_keypoint_dataset(child_approved,tmp/"family-dataset",**common,**bundle_args,selections=selection)
    with zipfile.ZipFile(family["path"]) as z:
        assert len(json_object(z.read("TRAIN/instances.json"))["images"])==2
        assert len(json_object(z.read("instances.json"))["annotations"])==2
        assert json_object(z.read("dataset-version.json"))["groupCounts"]=={"TRAIN":1,"VAL":0,"TEST":0}
    with pytest.raises(ValueError,match="SARA_TRAIN_ONLY"):
        publish_keypoint_dataset(child_approved,tmp/"family-leak",**common,**bundle_args,
            selections=[(session.user_id,child_op,child_receipt["receiptId"],"VAL")])
    assert not (tmp/"family-leak").exists()
    bundle=tmp/"child-backup"
    anchor=backup_keypoint_authority(dest,bundle,**common)["manifestSha256"]
    restored=tmp/"child-restored"
    restore_keypoint_authority(bundle,restored,anchor,owner="qualification")
    assert read_keypoint_editor(restored,session,child,1,sha)==view
    revised=save_keypoint_revision(restored,session,child,1,sha,view["landmarks"])
    assert revised["revision"]==2
    parent=read_keypoint_editor(restored,session,identifier,args["number"],args["evidence_sha"])
    save_keypoint_revision(restored,session,identifier,args["number"],args["evidence_sha"],parent["landmarks"])
    with pytest.raises(ValueError,match="KEYPOINT_HFLIP_STALE_PARENT"):
        read_keypoint_editor(restored,session,child,2,revised["evidenceSha256"])
    revoked=tmp/"revoked"
    revoke_approval_snapshot(child_approved,revoked,**common,**review,reason="Parent mistake")
    with pytest.raises(ValueError,match="KEYPOINT_APPROVAL_REVOKED"):
        read_keypoint_editor(revoked,session,child,1,sha)
    with pytest.raises(ValueError,match="KEYPOINT_APPROVAL_REVOKED"):
        publish_approved_revision(revoked,tmp/"revoked-child-artifact",**common,session=session,
            operation_id=child_op,receipt_id=child_receipt["receiptId"])
    assert not (tmp/"unapproved").exists()


def _assert_keypoint_inspector_reachable(window):
    from PySide6.QtTest import QTest
    from test_ui_final import _assert_scroll_controls_reachable
    panel=window.keypoint_panel
    original=deepcopy(panel.canvas.landmarks)
    size,theme=window.size(),window.theme_choice.currentData()
    try:
        for value in ("dark","light"):
            window.theme_choice.setCurrentIndex(window.theme_choice.findData(value))
            for dim in ((1280,800),(1440,900)):
                window.resize(*dim);QTest.qWait(30)
                assert window.size().toTuple()==dim
                assert panel.canvas.isVisible()
                _assert_scroll_controls_reachable(window,panel.inspector)
        assert panel.canvas.landmarks==original and not panel.canvas.keypoint_dirty()
    finally:
        window.resize(size)
        window.theme_choice.setCurrentIndex(window.theme_choice.findData(theme))
        QTest.qWait(30)


def test_scoped_studio_auto_head_common_save(prepared,monkeypatch):
    """Normal toolbar, actual context discovery and versioned common save."""
    from PySide6.QtWidgets import QApplication,QMessageBox
    from PySide6.QtCore import QTimer
    from desktop.client_shell import ClientWindow
    from desktop.keypoint_studio import KeypointContextDialog
    from backend.studio.service import Studio
    from backend.studio.mock_catalog import workspace_for,MockSession,MockCatalog
    from backend.studio.cv2d_keypoint_storage import resolve_keypoint_head,read_keypoint_editor
    tmp,root,session,identifier,head,_=prepared
    app=QApplication.instance() or QApplication([])
    monkeypatch.setenv("MLF_KEYPOINT_ROOT",str(root))
    # No manual identity, revision or digest input and no stubbed context.
    original_exec=KeypointContextDialog.exec
    seen=[]
    warnings=[]
    def confirm(dialog):
        assert dialog.user.isReadOnly() and dialog.project.isReadOnly()
        assert dialog.revision.isHidden() and dialog.evidence.isHidden()
        assert dialog.session==session and dialog.root.text()==str(root)
        seen.append(dialog.session)
        def accept_or_close():
            dialog.accept()
            if warnings:dialog.reject()
        QTimer.singleShot(0,accept_or_close)
        result=original_exec(dialog)
        assert not warnings,warnings
        return result
    monkeypatch.setattr(KeypointContextDialog,"exec",confirm)
    def unexpected_warning(*args):
        warnings.append(str(args[-1]))
        return QMessageBox.StandardButton.Ok
    monkeypatch.setattr(QMessageBox,"warning",unexpected_warning)
    with Studio(workspace_for(tmp/"authority",session)) as studio:
        window=ClientWindow(studio,session,MockCatalog(tmp/"authority",mlh915=True))
        window.resize(1280,800);window.show()
        try:
            window.open_page(window.editor_page);window.load_asset(identifier);app.processEvents()
            legacy_revision=window.asset["revision"]
            window.keypoints_toggle.click()
            panel=window.keypoint_panel
            assert panel is not None and panel.canvas.isVisible()
            _assert_keypoint_inspector_reachable(window)
            assert (panel.revision,panel.evidence_sha)==(head["revision"],head["evidenceSha256"])
            assert panel.schema_choice.count()==1
            assert panel.schema_choice.currentData()==panel.canvas.keypoint_rows()[0]["definitionSha256"]
            assert not window.save_btn.isEnabled() and window.coco_preview_btn.isEnabled()
            instance,slot=panel.canvas.keypoint_selection
            panel.canvas.edit_keypoint(instance,slot,"VISIBLE",[2,1])
            assert window.save_btn.isEnabled() and not window.coco_preview_btn.isEnabled()
            window.save_btn.click()
            assert panel.revision==head["revision"]+1, panel.status.text()
            assert resolve_keypoint_head(root,session,identifier)==(panel.revision,panel.evidence_sha)
            assert f"ревизия {panel.revision}" in window.image_meta.text()
            assert panel.evidence_sha in window.image_meta.toolTip()
            assert not window.save_btn.isEnabled()
            assert panel.coco_preview.isEnabled() and window.coco_preview_btn.isEnabled()
            from desktop.keypoint_coco_preview import KeypointsCocoPreviewDialog
            previews=[]
            def close_preview(dialog):
                previews.append(dialog)
                return 0
            monkeypatch.setattr(KeypointsCocoPreviewDialog,"exec",close_preview)
            window.coco_preview_btn.click()
            assert len(previews)==1
            with pytest.raises(ValueError):
                read_keypoint_editor(root,session,identifier,head["revision"],head["evidenceSha256"])
            new_head=(panel.revision,panel.evidence_sha)
            assert window.leave_keypoints()
            monkeypatch.delenv("MLF_KEYPOINT_ROOT")
            window.keypoints_toggle.click()
            assert (window.keypoint_panel.revision,window.keypoint_panel.evidence_sha)==new_head
            assert len(seen)==2
            assert window.leave_keypoints()
            assert window.asset["revision"]==legacy_revision
            with pytest.raises((ValueError,PermissionError,FileNotFoundError)):
                resolve_keypoint_head(root,MockSession("other","plants"),identifier)
        finally:
            window.close();window.deleteLater();app.processEvents()


@pytest.mark.parametrize("prepared",["multi"],indirect=True)
def test_schema_selector_switches_exact_pinned_definitions(prepared,monkeypatch):
    from PySide6.QtWidgets import QApplication
    from desktop.app import StudioWindow
    tmp,root,session,identifier,head,_=prepared
    from PySide6.QtCore import QSettings
    from desktop import app as editor_module
    monkeypatch.setattr(editor_module,"QSettings",lambda *_:QSettings(str(tmp/"isolated-theme.ini"),QSettings.Format.IniFormat))
    app=QApplication.instance() or QApplication([])
    window=StudioWindow(keypoint=(root,session,identifier,head["revision"],head["evidenceSha256"]))
    panel=window.keypoint_panel
    try:
        window.show();app.processEvents()
        original=deepcopy(panel.canvas.landmarks)
        assert not hasattr(window,"left_panel")
        _assert_keypoint_inspector_reachable(window)
        for theme in ("light","dark"):
            window.theme_choice.setCurrentIndex(window.theme_choice.findData(theme))
            app.processEvents()
            assert window.keypoint_panel is panel and window.canvas is panel.canvas
            assert panel.canvas.landmarks==original and not panel.canvas.keypoint_dirty()
        assert panel.schema_choice.count()==2
        assert panel.slot.count()==17
        panel.schema_choice.setCurrentIndex(1)
        assert panel.instance.currentData()=="obj-2" and panel.slot.count()==21
        assert panel.canvas.keypoint_selection[0]=="obj-2"
        panel.instance.setCurrentIndex(0)
        assert panel.schema_choice.currentIndex()==0 and panel.slot.count()==17
        panel.canvas.select_keypoint("obj-2","p20")
        assert panel.schema_choice.currentIndex()==1 and panel.slot.currentData()=="p20"
        assert panel.canvas.landmarks==original and not panel.canvas.keypoint_dirty()
    finally:
        window.close();window.deleteLater();app.processEvents()

@pytest.mark.parametrize("prepared",["bootstrap-multi","bootstrap-intent","bootstrap-segmentation","bootstrap-local","bootstrap-prepared","bootstrap-classification"],indirect=True)
def test_mock_keypoints_first_open_without_manual_r9(prepared,monkeypatch,request):
    """First-use native MOCK route with exact source-defined candidate slots."""
    from PySide6.QtWidgets import QApplication,QMessageBox
    from PySide6.QtCore import QTimer
    from desktop.client_shell import ClientWindow
    from desktop.keypoint_studio import KeypointPresetDialog
    from backend.studio.service import DesktopStudio
    from backend.studio.mock_catalog import MockCatalog,workspace_for
    from backend.studio.cv2d_keypoint_bootstrap import managed_root,preset_definitions,reopen_mock_keypoints
    from backend.studio.cv2d_keypoint_storage import read_keypoint_editor
    from backend.studio.authority_recovery import backup_authority
    from filelock import Timeout
    tmp,root,session,identifier,draft,classifier=prepared
    authority=MockCatalog(root,mlh915=True)
    app=QApplication.instance() or QApplication([])
    monkeypatch.delenv("MLF_KEYPOINT_ROOT",raising=False)
    destination=managed_root(authority,session,identifier)
    assert not destination.exists()
    definitions=preset_definitions("002002000")
    assert {len(d["slots"]) for d in definitions.values()}=={5,17,21,68,468,478}
    assert len(definitions["face478"]["edges"])==132
    assert definitions["face468"]["hflip"] is None
    seen=[];warnings=[]
    original_exec=KeypointPresetDialog.exec
    def select(dialog):
        seen.append(dialog)
        assert not dialog.ok.isEnabled()
        for cid,combo in dialog.choices.items():
            assert combo.count()==8
            key="body17" if cid=="PL-DAMAGE" else "face478"
            combo.setCurrentIndex(combo.findData(key))
        assert not dialog.ok.isEnabled()
        dialog.offline.setChecked(True);dialog.coverage.setChecked(True)
        dialog.transforms.setChecked(True)
        if dialog.registration_required:
            assert not dialog.ok.isEnabled()
            dialog.registration.setChecked(True)
        assert dialog.ok.isEnabled()
        QTimer.singleShot(0,dialog.accept)
        return original_exec(dialog)
    monkeypatch.setattr(KeypointPresetDialog,"exec",select)
    monkeypatch.setattr(QMessageBox,"warning",lambda *args:warnings.append(str(args[-1])) or QMessageBox.StandardButton.Ok)
    with DesktopStudio(workspace_for(root,session)) as studio:
        # General offline backup still rejects an occupied workspace.
        with pytest.raises(Timeout):
            backup_authority(root,tmp/"forbidden",owner="qualification",offline=True)
        legacy=studio.get_asset(identifier)
        window=ClientWindow(studio,session,authority)
        try:
            window.show();window.open_page(window.editor_page);window.load_asset(identifier);app.processEvents()
            window.keypoints_toggle.click()
            panel=window.keypoint_panel
            assert panel is not None,warnings
            if request.node.callspec.params["prepared"]=="bootstrap-local":
                _assert_keypoint_inspector_reachable(window)
            assert panel.root==destination and destination.exists() and len(seen)==1
            assert studio.lock.is_locked
            assert panel.revision==draft["revision"]+1
            assert panel.schema_choice.count()==len(seen[0].choices)
            view=read_keypoint_editor(destination,session,identifier,panel.revision,panel.evidence_sha)
            assert not view["trainingEligible"] and not view["reviewVerified"]
            assert set(view["transformOperations"])=={"VFLIP","ROTATE_90_CW","ROTATE_180","ROTATE_270_CW","CROP"}
            if classifier is not None:
                entry=json_object(view["evidence"])["entries"][digest(classifier)]
                assert entry["evidence"]["facts"]=={"classStates":{"001001000":"POSITIVE"},"domainComplete":True}
            assert all(p["state"]=="UNKNOWN" and p["xy"] is None
                       for row in view["landmarks"]["instances"] for p in row["points"])
            instance,slot=panel.canvas.keypoint_selection
            panel.canvas.edit_keypoint(instance,slot,"VISIBLE",[2,1])
            assert window.save_btn.isEnabled()
            window.save_btn.click()
            latest=(panel.revision,panel.evidence_sha)
            assert latest[0]==draft["revision"]+2,panel.status.text()
            assert studio.get_asset(identifier)==legacy
            assert window.leave_keypoints()
            # AS-DEF-091: ordinary Geometry must not invalidate the managed
            # anchor by inviting edits that can never be reconciled by R9.
            from PySide6.QtCore import Qt
            from PySide6.QtTest import QTest
            assert window.keypoints_toggle.isEnabled()
            assert "Keypoints" in window.canvas.edit_block_reason
            assert not window.tool_buttons["BOX"].isEnabled()
            assert not window.save_btn.isEnabled()
            assert not window.discard_derivative_btn.isEnabled()
            assert not window.editor_task_btn.isEnabled()
            assert not window.saved_target_current(window.saved_modal_context(),legacy)
            before=deepcopy(window.canvas._history_state())
            QTest.mouseClick(window.canvas,Qt.MouseButton.LeftButton,
                             pos=window.canvas.map_point((1,1)).toPoint())
            app.processEvents()
            assert window.canvas._history_state()==before and not window.dirty
            assert "Keypoints" in window.status.text()
            window.save()
            assert studio.get_asset(identifier)==legacy
            window.keypoints_toggle.click()
            assert window.keypoint_panel is not None,warnings
            assert (window.keypoint_panel.revision,window.keypoint_panel.evidence_sha)==latest
            assert len(seen)==1
            if request.node.callspec.params["prepared"]=="bootstrap-local":
                # The required ordinary material must exercise this path;
                # button availability is a test predicate, not a reason to skip.
                assert draft["operation"] is None and len(seen[0].choices)==1
                assert window.keypoint_panel.support_edit.isEnabled()
            if draft["operation"] is None and window.keypoint_panel.support_edit.isEnabled() and len(seen[0].choices)==1:
                # Use the existing native support editor, then the common
                # Preview and Augmentation actions from the Geometry view.
                from PySide6.QtWidgets import QDialog,QLineEdit,QDialogButtonBox
                from desktop.keypoint_coco_preview import KeypointsCocoPreviewDialog
                def support():
                    dialog=app.activeModalWidget()
                    assert isinstance(dialog,QDialog)
                    dialog.findChild(QLineEdit,"support_right").setText("6")
                    dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok).click()
                panel=window.keypoint_panel
                old_points=deepcopy(panel.canvas.landmarks["instances"][0]["points"])
                QTimer.singleShot(0,support);panel.support_edit.click()
                assert window.save_btn.isEnabled(),panel.status.text()
                window.save_btn.click()
                latest=(panel.revision,panel.evidence_sha)
                verified=read_keypoint_editor(destination,session,identifier,*latest)
                assert verified["landmarks"]["instances"][0]["points"]==old_points
                assert panel.canvas.objects[0]["points"]==[[0,0],[6,0],[6,3],[0,3]]
                assert studio.get_asset(identifier)==legacy
                # COCO requires explicitly resolved visibility; no UNKNOWN
                # values are silently mapped to v=0 by the new dispatch.
                for row in deepcopy(panel.canvas.landmarks["instances"]):
                    for point in row["points"]:
                        if point["state"]=="UNKNOWN":
                            panel.canvas.select_keypoint(row["instanceId"],point["id"])
                            panel.canvas.edit_keypoint(row["instanceId"],point["id"],"NOT_LABELED",None)
                assert window.save_btn.isEnabled()
                window.save_btn.click()
                latest=(panel.revision,panel.evidence_sha)
                assert window.leave_keypoints()
                previews=[]
                def preview():
                    dialog=app.activeModalWidget()
                    if isinstance(dialog,KeypointsCocoPreviewDialog):
                        previews.append(json_object(dialog._coco_bytes))
                        dialog.reject()
                timer=QTimer();timer.timeout.connect(preview);timer.start(20)
                watchdog=QTimer();watchdog.setSingleShot(True)
                watchdog.timeout.connect(lambda:app.activeModalWidget().reject() if app.activeModalWidget() else None)
                watchdog.start(30000)
                try:window.coco_preview_btn.click()
                finally:timer.stop();watchdog.stop()
                assert window.keypoint_panel is not None and len(previews)==1,window.keypoint_panel.status.text()
                assert previews[0]["annotations"][0]["num_keypoints"]==1
                assert window.leave_keypoints()
                operations=[]
                def augmentation():
                    dialog=app.activeModalWidget()
                    if isinstance(dialog,QDialog) and dialog.objectName()=="keypoint_augmentation_operations":
                        from PySide6.QtWidgets import QPushButton
                        choices=[button for button in dialog.findChildren(QPushButton)
                                 if button.objectName().startswith("keypoint_augmentation_")]
                        operations.append((dialog.objectName(),len(choices),any(button.isEnabled() for button in choices)))
                        dialog.reject()
                timer=QTimer();timer.timeout.connect(augmentation);timer.start(20)
                watchdog.start(30000)
                try:window.mock_augmentation_btn.click()
                finally:timer.stop();watchdog.stop()
                assert window.keypoint_panel is not None and operations==[("keypoint_augmentation_operations",6,False)]
                assert (window.keypoint_panel.revision,window.keypoint_panel.evidence_sha)==latest
            assert window.leave_keypoints()
            with pytest.raises(ValueError,match="KEYPOINT_BOOTSTRAP_LEGACY_REVISION_CHANGED"):
                reopen_mock_keypoints(authority,session,identifier,draft["revision"]+1)
            assert studio.get_asset(identifier)==legacy and studio.lock.is_locked
            if request.node.callspec.params["prepared"]=="bootstrap-local":
                assert draft["operation"] is None and len(seen[0].choices)==1
                assert not window.canvas.saved_intent_present
            if draft["operation"] is None and len(seen[0].choices)==1 and not window.canvas.saved_intent_present:
                # A different, unmanaged material still supports ordinary
                # Geometry; the fence must not leak across navigation.
                from PIL import Image
                from backend.studio.project_taxonomy import TaxonomyAuthority
                path=tmp/"ordinary.png";Image.new("RGB",(64,48),(88,55,12)).save(path)
                other=studio.import_file(path)
                descriptor,raw=TaxonomyAuthority(authority).current(session)
                window.taxonomy_cache.store(descriptor,raw)
                studio.bind_project_taxonomy(window.taxonomy_cache,descriptor,other["id"],["PL-LEAF"])
                window.load_asset(other["id"]);app.processEvents()
                assert not window.canvas.edit_block_reason
                assert window.tool_buttons["BOX"].isEnabled()
                assert "Keypoints:" not in window.ai_run.toolTip()
                window.load_asset(identifier);app.processEvents()
                assert "Keypoints" in window.canvas.edit_block_reason
                assert window.keypoints_toggle.isEnabled()
        finally:
            window.close();window.deleteLater();app.processEvents()
    # The isolated draft is durable across new sessions; no environment setup.
    assert reopen_mock_keypoints(authority,session,identifier,draft["revision"])[-2:]==latest
    assert not list(destination.parent.glob(".bootstrap-*"))


@pytest.mark.parametrize("prepared",["bootstrap-multi"],indirect=True)
def test_mock_bootstrap_rejects_and_rolls_back(prepared):
    from filelock import Timeout,FileLock
    from backend.studio.service import Studio
    from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
    from backend.studio.mock_intake import MockIntake
    from backend.studio.cv2d_keypoint_bootstrap import initialize_mock_keypoints,managed_root,preset_definitions,SOURCE
    tmp,root,session,identifier,draft,_=prepared
    authority=MockCatalog(root,mlh915=True)
    target=managed_root(authority,session,identifier)
    reference=json_object(SOURCE.read_bytes())["runtimeQualification"]["definitions"]
    for key,value in preset_definitions("001001001").items():
        if key in reference:assert digest(canonical(value))==reference[key]["sha256"]
    with Studio(workspace_for(root,session)) as studio:
        original=studio.get_asset(identifier)
        args=(studio,session,authority,identifier,draft["revision"])
        with pytest.raises(ValueError,match="KEYPOINT_BOOTSTRAP_CONFIRMATION_REQUIRED"):
            initialize_mock_keypoints(*args,{"PL-DAMAGE":"body17"},True,confirmed=False)
        with pytest.raises(ValueError,match="KEYPOINT_PRESET_CATEGORY_NOT_PRESENT"):
            initialize_mock_keypoints(*args,{"not-present":"face68"},True,confirmed=True)
        assert not target.exists()
        # All other scope locks still apply, not a blanket online backup mode.
        other=MockSession("annotator-b","plants")
        with Studio(workspace_for(root,other)) as occupied:
            MockIntake(occupied,other,authority)
            with pytest.raises(Timeout):
                initialize_mock_keypoints(*args,{"PL-DAMAGE":"body17"},True,confirmed=True)
            assert occupied.lock.is_locked and studio.lock.is_locked
        def refuse_publication():raise RuntimeError("cancel before publication")
        with pytest.raises(RuntimeError,match="cancel before publication"):
            initialize_mock_keypoints(*args,{"PL-DAMAGE":"body17"},True,
                                      confirmed=True,before_publish=refuse_publication)
        assert not target.exists() and not list(target.parent.glob(".bootstrap-*"))
        assert studio.get_asset(identifier)==original and studio.lock.is_locked
        assert studio.lock.lock_counter==1

@pytest.mark.parametrize("prepared",["multi"],indirect=True)
def test_all_schemas_coco_union_native_export(prepared,monkeypatch):
    from PySide6.QtWidgets import QApplication,QInputDialog,QFileDialog,QMessageBox
    from desktop.app import StudioWindow
    from desktop.keypoint_coco_preview import KeypointsCocoPreviewDialog
    from backend.studio.cv2d_keypoint_import import read_keypoint_coco_preview
    from backend.studio.cv2d_keypoint_storage import read_keypoint_editor,save_keypoint_revision
    import zipfile
    tmp,root,session,identifier,head,_=prepared
    args=(root,session,identifier,head["revision"],head["evidenceSha256"])
    all_preview=read_keypoint_coco_preview(*args,all_policies=True)
    assert read_keypoint_coco_preview(*args,all_policies=True)==all_preview
    coco=json_object(all_preview["cocoBytes"])
    assert len(coco["images"])==1 and len(coco["categories"])==2 and len(coco["annotations"])==2
    assert sorted(len(c["keypoints"]) for c in coco["categories"])==[17,21]
    assert sorted(len(a["keypoints"]) for a in coco["annotations"])==[51,63]
    assert len({a["id"] for a in coco["annotations"]})==2
    for policy in all_preview["policies"]:
        fragment=json_object(read_keypoint_coco_preview(*args,policy)["cocoBytes"])
        assert all(c in coco["categories"] for c in fragment["categories"])
    app=QApplication.instance() or QApplication([])
    window=StudioWindow(keypoint=args)
    window.show();app.processEvents()
    target=tmp/"all.zip"
    try:
        monkeypatch.setattr(QInputDialog,"getItem",lambda *a,**k:(a[3][0],True))
        monkeypatch.setattr(QFileDialog,"getSaveFileName",lambda *a,**k:(str(target),""))
        monkeypatch.setattr(QMessageBox,"information",lambda *a,**k:None)
        def export(dialog):
            dialog.export_button.click();return 0
        monkeypatch.setattr(KeypointsCocoPreviewDialog,"exec",export)
        window.keypoint_panel.coco_preview.click()
        assert target.exists(),window.keypoint_panel.status.text()
        with zipfile.ZipFile(target) as zip:
            assert zip.read("instances.json")==all_preview["cocoBytes"]
            manifest=json_object(zip.read("keypoints-manifest.json"))
            assert manifest["projection"]==all_preview["evidence"] and manifest["trainingEligible"] is False
        assert read_keypoint_editor(*args)["evidenceSha256"]==head["evidenceSha256"]
    finally:window.close();window.deleteLater();app.processEvents()
    view=read_keypoint_editor(*args)
    view["landmarks"]["instances"][0]["points"][0].update(state="UNKNOWN",xy=None)
    updated=save_keypoint_revision(*args,view["landmarks"])
    latest=(root,session,identifier,updated["revision"],updated["evidenceSha256"])
    with pytest.raises(ValueError,match="KEYPOINT_COCO_BLOCKED"):
        read_keypoint_coco_preview(*latest,all_policies=True)
    # No implicit dropping of blocked targets; explicit other policy still works.
    ready=next(sha for sha,result in updated["results"].items() if result["status"]=="CANDIDATE_READY")
    assert len(json_object(read_keypoint_coco_preview(*latest,ready)["cocoBytes"])["annotations"])==1


@pytest.mark.parametrize("prepared",["bbox","intent","segmentation"],indirect=True)
def test_joint_bbox_points_native_save_history_recovery(prepared,monkeypatch):
    from PySide6.QtWidgets import QApplication,QDialog,QLineEdit,QMessageBox
    from desktop.client_shell import ClientWindow
    from desktop.keypoint_studio import KeypointContextDialog
    from backend.studio.service import DesktopStudio
    from backend.studio.mock_catalog import MockCatalog,workspace_for
    from backend.studio.cv2d_keypoint_storage import (read_keypoint_editor,save_keypoint_revision,
        restore_keypoint_revision,read_keypoint_history,backup_keypoint_authority,restore_keypoint_authority)
    tmp,root,session,identifier,head,_=prepared
    args=(root,session,identifier,head["revision"],head["evidenceSha256"])
    before=read_keypoint_editor(*args)
    if "geometryIntentSha256" in head:
        assert not before["supportCorrection"]
        with pytest.raises(ValueError,match="KEYPOINT_SUPPORT_CORRECTION_FENCED"):
            save_keypoint_revision(*args,before["landmarks"],support_boxes={"obj":[0,0,6,3]})
        assert read_keypoint_editor(*args)==before
        return
    app=QApplication.instance() or QApplication([])
    monkeypatch.setenv("MLF_KEYPOINT_ROOT",str(root))
    authority=MockCatalog(tmp/"authority",mlh915=True)
    errors=[]
    monkeypatch.setattr(QMessageBox,"warning",lambda *a:errors.append(a) or QMessageBox.StandardButton.Ok)
    original_exec=KeypointContextDialog.exec
    def accept_context(dialog):
        dialog.accept()
        return dialog.result()
    monkeypatch.setattr(KeypointContextDialog,"exec",accept_context)
    with DesktopStudio(workspace_for(authority.root,session)) as studio:
        legacy=studio.get_asset(identifier)
        window=ClientWindow(studio,session,authority)
        window.show();window.open_page(window.editor_page);window.load_asset(identifier);app.processEvents()
        try:
            window.keypoints_toggle.click();panel=window.keypoint_panel
            assert panel is not None,errors
            assert panel.support_edit.isEnabled()
            # No approved receipt: neither native button should open a file dialog.
            panel.approved_export.click()
            assert "независимое подтверждение" in panel.status.text()
            assert panel.status.toolTip()=="KEYPOINT_APPROVAL_REQUIRED"
            panel.augment.click()
            assert "независимое подтверждение" in panel.status.text()
            assert panel.status.toolTip()=="KEYPOINT_APPROVAL_REQUIRED"
            instance,slot=panel.canvas.keypoint_selection
            panel.canvas.edit_keypoint(instance,slot,"VISIBLE",[2,1])
            changed=deepcopy(panel.canvas.landmarks)
            def correction(box):
                def accept(dialog):
                    for key,value in zip(("left","top","right","bottom"),box):
                        dialog.findChild(QLineEdit,"support_"+key).setText(str(value))
                    return QDialog.DialogCode.Accepted
                with monkeypatch.context() as patch:
                    patch.setattr(QDialog,"exec",accept)
                    panel.support_edit.click()
            correction([2,0,7,3])
            assert "KEYPOINT_SUPPORT_POINT_OUTSIDE" in panel.status.text()
            assert panel.revision==head["revision"] and panel.canvas.landmarks==changed
            assert read_keypoint_editor(*args)==before
            # Move every located point inside a box that excludes the historical points.
            for point in panel.canvas.keypoint_rows()[0]["points"]:
                if point["xy"] is not None:
                    panel.canvas.select_keypoint(instance,point["id"])
                    panel.canvas.edit_keypoint(instance,point["id"],point["state"],[2,1])
            changed=deepcopy(panel.canvas.landmarks)
            correction([2,0,6,3])
            assert panel.revision==head["revision"] and panel.canvas.keypoint_dirty()
            assert panel.canvas.objects[0]["points"]==[[2,0],[6,0],[6,3],[2,3]]
            assert read_keypoint_editor(*args)==before
            window.history_action(panel.canvas.undo)
            assert panel.canvas.objects==before["objects"] and panel.canvas.landmarks==changed
            window.history_action(panel.canvas.redo)
            assert panel.canvas.objects[0]["points"]==[[2,0],[6,0],[6,3],[2,3]]
            panel.canvas.locked_objects.add(instance)
            assert not panel.canvas.can_undo()
            panel.canvas.locked_objects.remove(instance)
            panel.save.click()
            assert panel.revision==head["revision"]+1,panel.status.text()
            latest=(panel.root,session,identifier,panel.revision,panel.evidence_sha)
            saved=read_keypoint_editor(*latest)
            assert saved["objects"][0]["points"]==[[2,0],[6,0],[6,3],[2,3]]
            assert saved["anchorObjects"]==before["objects"]
            assert saved["landmarks"]["instances"]==changed["instances"] and not panel.canvas.keypoint_dirty()
            assert studio.get_asset(identifier)==legacy
            assert window.leave_keypoints()
            window.keypoints_toggle.click()
            assert window.keypoint_panel is not None,errors
            assert window.keypoint_panel.canvas.objects==saved["objects"]
            assert window.leave_keypoints()
        finally:window.close();window.deleteLater();app.processEvents()
    restored=restore_keypoint_revision(*latest,target_revision=head["revision"],target_evidence_sha=head["evidenceSha256"])
    current=(root,session,identifier,restored["revision"],restored["evidenceSha256"])
    assert read_keypoint_editor(*current)["objects"]==before["objects"]
    assert read_keypoint_editor(*current)["landmarks"]["instances"]==before["landmarks"]["instances"]
    assert len(read_keypoint_history(*current)["entries"])==3
    bundle=tmp/"joint-backup"
    anchor=backup_keypoint_authority(root,bundle,owner=session.user_id,offline=True)["manifestSha256"]
    destination=tmp/"joint-restored"
    restore_keypoint_authority(bundle,destination,anchor,owner=session.user_id)
    assert read_keypoint_editor(destination,*current[1:])==read_keypoint_editor(*current)

@pytest.mark.parametrize("prepared",["multi"],indirect=True)
def test_approved_multischema_coco_projection_from_native_editor(prepared,monkeypatch):
    from PySide6.QtWidgets import QApplication,QFileDialog,QInputDialog,QMessageBox
    from desktop.app import StudioWindow
    from backend.studio.cv2d_keypoint_storage import _selected_pair
    from backend.studio.cv2d_keypoint_publication import (publish_policy_snapshot,submit_snapshot,
        review_snapshot,publish_approved_revision,revoke_approval_snapshot)
    from backend.studio.cv2d_submission import _read
    from backend.studio.cv2d_keypoint_import import read_keypoint_coco_preview
    from backend.studio.db import transaction
    tmp,root,session,identifier,head,p=prepared
    common=dict(owner="qualification",offline=True)
    with _selected_pair(root,session) as (studio,_,_,_):
        with transaction(studio.db_path) as db:
            row=db.execute("SELECT policies FROM cv2d_revision_drafts WHERE asset_id=? AND revision=?",
                           (identifier,head["revision"])).fetchone()
            pins=json_object(row["policies"])
    for i,value in enumerate(pins.values()):
        dest=tmp/f"policy-{i}"
        publish_policy_snapshot(root,dest,**common,administrator="taxonomy-admin-plants",raw=canonical(value))
        root=dest
    operation=str(uuid.uuid4());submitted=tmp/"submitted";claimed=tmp/"claimed";approved=tmp/"approved"
    receipt=submit_snapshot(root,submitted,**common,session=session,identifier=identifier,
        number=head["revision"],evidence_sha=head["evidenceSha256"],policy_sha=digest(p),operation_id=operation)["receipt"]
    review=dict(session=session,operation_id=operation,receipt_id=receipt["receiptId"],reviewer="reviewer-plants")
    review_snapshot(submitted,claimed,**common,**review)
    review_snapshot(claimed,approved,**common,**review,decision="APPROVED")
    args=(approved,session,identifier,head["revision"],head["evidenceSha256"])
    original=tmp/"original"
    publish_approved_revision(approved,original,**common,session=session,operation_id=operation,receipt_id=receipt["receiptId"])
    target=tmp/"all-approved"
    app=QApplication.instance() or QApplication([])
    window=StudioWindow(keypoint=args)
    try:
        window.show();app.processEvents()
        monkeypatch.setattr(QInputDialog,"getItem",lambda *a,**k:(a[3][0],True))
        monkeypatch.setattr(QMessageBox,"question",lambda *a,**k:QMessageBox.StandardButton.Yes)
        monkeypatch.setattr(QFileDialog,"getSaveFileName",lambda *a,**k:(str(target),""))
        window.keypoint_panel.approved_export.click()
        assert target.is_dir(),window.keypoint_panel.status.text()
    finally:window.close();window.deleteLater();app.processEvents()
    archive=(target/"submission.zip").read_bytes()
    assert archive==(original/"submission.zip").read_bytes()
    wire=_read(archive)["instances.coco.json"]
    coco=(target/"instances.coco.json").read_bytes()
    manifest=json_object((target/"manifest.json").read_bytes())
    assert manifest["scope"]=="MOCK_APPROVED_REVISION_DERIVED_COCO" and not manifest["trainingEligible"]
    assert manifest["wireCocoSha256"]==digest(wire) and manifest["cocoSha256"]==digest(coco)
    assert manifest["archiveSha256"]==digest(archive) and manifest["receiptId"]==receipt["receiptId"]
    assert manifest["previewSha256"]==digest(canonical(manifest["projection"]))
    expected=json_object(read_keypoint_coco_preview(*args,all_policies=True)["cocoBytes"])
    expected["images"][0]["file_name"]="images/canonical.png"
    assert json_object(coco)==expected
    assert len(expected["annotations"])==2 and len(json_object(wire)["annotations"])==1
    revoked=tmp/"revoked"
    revoke_approval_snapshot(approved,revoked,**common,**review,reason="Recheck anatomy")
    with pytest.raises(ValueError,match="KEYPOINT_APPROVAL_REVOKED"):
        publish_approved_revision(revoked,tmp/"rejected",**common,session=session,
            operation_id=operation,receipt_id=receipt["receiptId"],all_policies=True)
    assert not (tmp/"rejected").exists()


@pytest.mark.parametrize("prepared",["bootstrap-multi"],indirect=True)
def test_managed_keypoint_policy_and_review(prepared,monkeypatch):
    from backend.studio.service import DesktopStudio
    from backend.studio.mock_catalog import MockCatalog,workspace_for
    from backend.studio.cv2d_keypoint_bootstrap import initialize_mock_keypoints,reopen_mock_keypoints
    from backend.studio.cv2d_keypoint_managed import (entries,latest,advance,publish_current_policy,
        review_current,review_preview)
    from backend.studio.cv2d_keypoint_storage import read_keypoint_editor,save_keypoint_revision
    tmp,root,session,identifier,draft,_=prepared
    authority=MockCatalog(root,mlh915=True)
    with DesktopStudio(workspace_for(root,session)) as studio:
        base,number,sha=initialize_mock_keypoints(studio,session,authority,identifier,draft["revision"],
            {"PL-DAMAGE":"body17","PL-HEALTHY":"body17"},True,confirmed=True)
    view=read_keypoint_editor(base,session,identifier,number,sha)
    content=view["landmarks"]
    for obj in content["instances"]:
        for i,p in enumerate(obj["points"]):
            p.update(state="VISIBLE" if i==0 else "NOT_LABELED",xy=[2,1] if i==0 else None)
    saved=save_keypoint_revision(base,session,identifier,number,sha,content)
    number,sha=saved["revision"],saved["evidenceSha256"]
    row,=entries(authority,session.project_id)
    assert len(row["policies"])==2 and len({p["domain"] for p in row["policies"]})==2
    from PySide6.QtWidgets import QApplication,QMessageBox,QInputDialog,QFileDialog
    from desktop.keypoint_managed_review import ManagedKeypointsDialog
    from desktop.client_shell import ClientWindow
    app=QApplication.instance() or QApplication([])
    warnings=[]
    monkeypatch.setattr(QMessageBox,"question",lambda *args:QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(QMessageBox,"warning",lambda *args:warnings.append(str(args[-1])) or QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(QFileDialog,"getSaveFileName",lambda *args:pytest.fail("manual authority path requested"))
    admin=ManagedKeypointsDialog(authority,"taxonomy-admin-plants",admin=True)
    def cancel():
        raise RuntimeError("cancel before commit")
    with pytest.raises(RuntimeError,match="cancel before commit"):
        publish_current_policy(row,"taxonomy-admin-plants",row["policies"][0]["sha"],before_publish=cancel)
    assert latest(base)==(base,0)
    for _ in range(2):
        row,=entries(authority,session.project_id)
        p=next(p for p in row["policies"] if p["current"]!=p["sha"])
        admin.policies.setCurrentIndex(admin.policies.findData(p["sha"]))
        assert admin.publish.isEnabled()
        admin.publish.click()
        assert not warnings,warnings
    admin.close();admin.deleteLater()
    row,=entries(authority,session.project_id)
    assert all(p["current"]==p["sha"] for p in row["policies"])
    assert latest(base)[1]==2
    with pytest.raises(ValueError,match="KEYPOINT_MANAGED_HEAD_CHANGED"):
        advance(base,base,lambda *_:pytest.fail("stale operation executed"))
    monkeypatch.setattr(QInputDialog,"getItem",lambda *args:(args[3][0],True))
    with DesktopStudio(workspace_for(root,session)) as studio:
        window=ClientWindow(studio,session,authority)
        try:
            window.show();window.open_page(window.editor_page);window.load_asset(identifier);app.processEvents()
            window.keypoints_toggle.click()
            panel=window.keypoint_panel
            assert panel is not None and panel.managed_base==base,warnings
            assert panel.submit_revision.isEnabled()
            panel.submit_revision.click()
            assert panel.root==latest(base)[0] and latest(base)[1]==3,panel.status.text()
            assert window.leave_keypoints()
        finally:
            window.close();window.deleteLater();app.processEvents()
    row,=entries(authority,session.project_id)
    assert row["state"]=="PENDING_REVIEW" and review_preview(row)
    with pytest.raises(PermissionError):
        review_current(row,session.user_id)
    from backend.studio.mock_review import REVIEWERS
    reviewer=next(r for r,p in REVIEWERS.items() if p==session.project_id)
    review=ManagedKeypointsDialog(authority,reviewer)
    from desktop import keypoint_managed_review as review_ui

    def reject_stale_preview(expected_state):
        current,=entries(authority,session.project_id)
        assert current["state"]==expected_state
        before=latest(base)
        # Model a stale queue receipt; keep real archived evidence and real
        # review_preview verification, not a successful mocked review.
        stale={**current,"receipt":{**current["receipt"],"receiptId":"stale-receipt"}}
        with pytest.raises(ValueError,match="KEYPOINT_REVIEW_STALE"):
            review_preview(stale)
        with monkeypatch.context() as patch:
            patch.setattr(review_ui,"entries",lambda *_:[stale])
            review.comment.setText("Comment from a previously selected revision")
            review.reload()
            assert "KEYPOINT_REVIEW_STALE" in review.detail.toPlainText()
            assert not review.claim.isEnabled()
            assert not review.approve.isEnabled()
            assert not review.reject_revision.isEnabled()
            assert not review.revoke.isEnabled()
            assert not review.comment.text()
            patch.setattr(review,"run_action",lambda *_:pytest.fail("Unverified review action dispatched"))
            review.review(None)
            review.review("APPROVED")
            review.review("CHANGES_REQUESTED")
            review.revoke_approval()
            assert latest(base)==before
        review.reload()

    assert review.claim.isEnabled()
    reject_stale_preview("PENDING_REVIEW")
    assert review.claim.isEnabled()
    review.claim.click()
    row,=entries(authority,session.project_id)
    assert row["state"]=="IN_REVIEW" and review.approve.isEnabled()
    reject_stale_preview("IN_REVIEW")
    assert review.approve.isEnabled()
    review.approve.click()
    reject_stale_preview("APPROVED")
    assert review.revoke.isEnabled()
    assert not warnings,warnings
    review.close();review.deleteLater();app.processEvents()
    row,=entries(authority,session.project_id)
    assert row["state"]=="APPROVED" and latest(base)[1]==5
    assert reopen_mock_keypoints(authority,session,identifier,draft["revision"])[0]==row["root"]
    from backend.studio.cv2d_keypoint_publication import resolve_approved_keypoint_receipt
    assert resolve_approved_keypoint_receipt(row["root"],session,identifier,number,sha)["receiptId"]==row["receipt"]["receiptId"]
    with DesktopStudio(workspace_for(root,session)) as studio:
        window=ClientWindow(studio,session,authority)
        try:
            window.show();window.open_page(window.editor_page);window.load_asset(identifier);app.processEvents()
            window.keypoints_toggle.click()
            panel=window.keypoint_panel
            assert panel is not None and panel.augment.isEnabled(),warnings
            panel.augment.click()
            assert panel.root==latest(base)[0] and latest(base)[1]==6,panel.status.text()
            assert panel.identifier!=identifier
            assert window.leave_keypoints()
        finally:
            window.close();window.deleteLater();app.processEvents()
    rows=entries(authority,session.project_id)
    assert len(rows)==2 and {r["state"] for r in rows}=={"APPROVED","DRAFT"}


def test_keypoint_source_exact_bytes_on_autocrlf(tmp_path,monkeypatch):
    import subprocess
    from backend.studio import cv2d_keypoint_bootstrap as bootstrap
    root=bootstrap.SOURCE.parents[2]
    assert digest(bootstrap.SOURCE.read_bytes())==bootstrap.SOURCE_SHA
    if (root/".git").exists():
        raw=subprocess.check_output(["git","-c","core.autocrlf=true","cat-file","--filters",
            "HEAD:docs/qualification/keypoints-g0-face-hand-sources.json"],cwd=root)
        assert digest(raw)==bootstrap.SOURCE_SHA
    corrupted=tmp_path/"changed.json"
    corrupted.write_bytes(bootstrap.SOURCE.read_bytes().replace(b"\n",b"\r\n"))
    monkeypatch.setattr(bootstrap,"SOURCE",corrupted)
    with pytest.raises(ValueError,match="KEYPOINT_PRESET_SOURCE_DIGEST"):
        bootstrap.preset_definitions("002002000")


@pytest.mark.parametrize("prepared",["bootstrap-local"],indirect=True)
def test_project_managed_keypoints_multi_material_dataset(prepared,monkeypatch):
    import zipfile
    from PIL import Image
    from backend.studio.service import DesktopStudio
    from backend.studio.mock_catalog import MockCatalog,workspace_for
    from backend.studio.project_taxonomy import TaxonomyAuthority,TaxonomyCache
    from backend.studio.cv2d_keypoint_bootstrap import initialize_mock_keypoints
    from backend.studio.cv2d_keypoint_storage import read_keypoint_editor,save_keypoint_revision
    from backend.studio.cv2d_keypoint_managed import entries,publish_current_policy,submit_current,review_current
    from backend.studio.cv2d_keypoint_managed_dataset import (managed_approved_entries,managed_dataset_version,
        publish_managed_keypoint_dataset,export_managed_dataset_zip)
    from PySide6.QtWidgets import QApplication,QMessageBox,QInputDialog,QFileDialog
    from desktop.client_shell import ClientWindow
    from desktop.keypoint_dataset_manager import KeypointDatasetManagerDialog
    tmp,root,session,identifier,draft,_=prepared
    authority=MockCatalog(root,mlh915=True)
    reviewer="reviewer-plants"
    ids=[identifier]
    with DesktopStudio(workspace_for(root,session)) as studio:
        for i in range(3):
            if i:
                path=tmp/f"material-{i}.png";Image.new("RGB",(7,3),(20,i*40,120)).save(path)
                asset=studio.import_file(path);identifier=asset["id"];ids.append(identifier)
                descriptor,taxonomy=TaxonomyAuthority(authority).current(session)
                cache=TaxonomyCache(studio,session,authority);cache.store(descriptor,taxonomy)
                studio.bind_project_taxonomy(cache,descriptor,identifier,["PL-LEAF"])
                draft=studio.save(identifier,0,[{"id":"obj","categoryId":"PL-DAMAGE","points":[[0,0],[7,0],[7,3],[0,3]]}])
            base,number,sha=initialize_mock_keypoints(studio,session,authority,identifier,draft["revision"],
                {"PL-DAMAGE":"body17"},True,confirmed=True,register_local=True)
            content=read_keypoint_editor(base,session,identifier,number,sha)["landmarks"]
            for obj in content["instances"]:
                for j,p in enumerate(obj["points"]):
                    p.update(state="VISIBLE" if j==0 else "NOT_LABELED",xy=[2,1] if j==0 else None)
            save_keypoint_revision(base,session,identifier,number,sha,content)
    def row_for(identifier):
        return next(r for r in entries(authority,session.project_id) if r["identifier"]==identifier)
    for identifier in ids:
        row=row_for(identifier)
        publish_current_policy(row,"taxonomy-admin-plants",row["policies"][0]["sha"])
        row=row_for(identifier)
        submit_current(row["base"],row["root"],session,identifier,row["revision"],row["evidenceSha256"],row["policies"][0]["sha"])
        review_current(row_for(identifier),reviewer)
        review_current(row_for(identifier),reviewer,"APPROVED")
    rows=managed_approved_entries(authority,reviewer)
    assert len(rows)==3 and len({r["root"] for r in rows})==3
    assert len({r["policies"][0]["sha"] for r in rows})==1
    app=QApplication.instance() or QApplication([])
    warnings=[]
    monkeypatch.setattr(QMessageBox,"question",lambda *args:QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(QMessageBox,"warning",lambda *args:warnings.append(str(args[-1])) or QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(QInputDialog,"getItem",lambda *args:(next(label for label in args[3] if "material-1.png" in label),True))
    with DesktopStudio(workspace_for(root,session)) as studio:
        window=ClientWindow(studio,session,authority)
        try:
            window.show();window.open_page(window.editor_page);window.load_asset(ids[0]);app.processEvents()
            window.keypoints_toggle.click()
            panel=window.keypoint_panel
            assert panel is not None and panel.project_materials.isEnabled(),warnings
            panel.project_materials.click()
            assert window.keypoint_panel is not None and window.keypoint_panel.identifier==ids[1],warnings
            assert window.leave_keypoints()
        finally:
            window.close();window.deleteLater();app.processEvents()
    selection=[(r["session"].user_id,r["receipt"]["operationId"],r["receipt"]["receiptId"],split)
               for r,split in zip(rows,("TRAIN","VAL","TEST"))]
    def cancel():raise RuntimeError("cancel before publish")
    args=dict(reviewer=reviewer,dataset_id="keypoints-dataset",expected_version=0,selections=selection)
    with pytest.raises(RuntimeError,match="cancel before publish"):
        publish_managed_keypoint_dataset(authority,**args,before_publish=cancel)
    assert managed_dataset_version(authority,reviewer,"keypoints-dataset")==0
    dialog=KeypointDatasetManagerDialog(authority,session.project_id,reviewer=reviewer)
    assert len(dialog.rows)==3 and dialog.expected==0,dialog.status.text()
    by_id={r["identifier"]:split for r,split in zip(rows,("TRAIN","VAL","TEST"))}
    for entry,combo in dialog.rows:combo.setCurrentText(by_id[entry["identifier"]])
    dialog.create.click()
    assert dialog.expected==1,dialog.status.text()
    out=tmp/"dataset.zip"
    monkeypatch.setattr(QFileDialog,"getSaveFileName",lambda *args:(str(out),"ZIP"))
    dialog.export.click()
    assert out.is_file(),dialog.status.text()
    dialog.close();dialog.deleteLater();app.processEvents()
    with zipfile.ZipFile(out) as archive:
        manifest=json_object(archive.read("dataset-version.json"))
        assert len(manifest["items"])==3 and manifest["groupCounts"]=={"TRAIN":1,"VAL":1,"TEST":1}
        for split in ("TRAIN","VAL","TEST"):
            coco=json_object(archive.read(f"{split}/instances.json"))
            assert len(coco["images"])==len(coco["annotations"])==1
            assert len(coco["annotations"][0]["keypoints"])==51
            assert f'{split}/{coco["images"][0]["file_name"]}' in archive.namelist()
        full=json_object(archive.read("instances.json"))
        assert len({i["id"] for i in full["images"]})==len({a["id"] for a in full["annotations"]})==3
    with pytest.raises(ValueError,match="Dataset version conflict"):
        publish_managed_keypoint_dataset(authority,**args)
    with pytest.raises(ValueError,match="Cross-version split conflict"):
        publish_managed_keypoint_dataset(authority,**dict(args,expected_version=1,
            selections=[(*selection[0][:3],"VAL")]))
    assert managed_dataset_version(authority,reviewer,"keypoints-dataset")==1
    result=publish_managed_keypoint_dataset(authority,**dict(args,expected_version=1,selections=[selection[1]]))
    assert result["version"]==2 and managed_dataset_version(authority,reviewer,"keypoints-dataset")==2
    second=tmp/"second.zip"
    export_managed_dataset_zip(authority,reviewer,"keypoints-dataset",1,second)
    assert second.read_bytes()==out.read_bytes()
    # Even a coherent stored ZIP must be identical to a fresh authority replay.
    from pathlib import Path
    stored=Path(result["path"])
    original=stored.read_bytes()
    stored.write_bytes(original+b"tampered")
    with pytest.raises(ValueError,match="Frozen dataset ZIP mismatch"):
        export_managed_dataset_zip(authority,reviewer,"keypoints-dataset",2,tmp/"tampered.zip")
    assert not (tmp/"tampered.zip").exists()
    stored.write_bytes(original)
    from desktop.keypoint_managed_review import ManagedKeypointsDialog
    review=ManagedKeypointsDialog(authority,reviewer)
    revoke_index=next(i for i,r in enumerate(review.rows) if r["identifier"]==rows[0]["identifier"])
    review.queue.setCurrentRow(revoke_index);review.comment.setText("Correction required")
    assert review.revoke.isEnabled()
    review.revoke.click()
    assert row_for(rows[0]["identifier"])["state"]=="REVOKED"
    review.close();review.deleteLater();app.processEvents()
    with pytest.raises(ValueError,match="Approved current managed receipt required"):
        export_managed_dataset_zip(authority,reviewer,"keypoints-dataset",1,tmp/"revoked.zip")
    assert not (tmp/"revoked.zip").exists() and out.read_bytes()==second.read_bytes()
    export_managed_dataset_zip(authority,reviewer,"keypoints-dataset",2,tmp/"unaffected.zip")
    with DesktopStudio(workspace_for(root,session)) as studio:
        material=studio.get_asset(rows[1]["identifier"])
        studio.save(material["id"],material["revision"],material["objects"])
    with pytest.raises(ValueError,match="KEYPOINT_BOOTSTRAP_LEGACY_REVISION_CHANGED"):
        export_managed_dataset_zip(authority,reviewer,"keypoints-dataset",2,tmp/"stale.zip")
    assert not (tmp/"stale.zip").exists() and not warnings

@pytest.mark.parametrize("prepared",["segmentation","mask-segmentation","iste-observations","iste-mask-observations","iste-plain"],indirect=True)
def test_native_region_points_joint_revision(prepared,monkeypatch):
    from PySide6.QtWidgets import QApplication,QDialog,QCheckBox,QMessageBox
    from desktop.app import Canvas
    from desktop.client_shell import ClientWindow
    from desktop.keypoint_studio import KeypointContextDialog
    from backend.studio.service import DesktopStudio
    from backend.studio.mock_catalog import MockCatalog,workspace_for
    from backend.studio.cv2d_keypoint_storage import (
        read_keypoint_editor,restore_keypoint_revision,read_keypoint_history,save_keypoint_revision,
        backup_keypoint_authority,restore_keypoint_authority)
    tmp,root,session,identifier,head,_=prepared
    args=(root,session,identifier,head["revision"],head["evidenceSha256"])
    before=read_keypoint_editor(*args)
    assert before["regionCorrection"] and not before["supportCorrection"]
    app=QApplication.instance() or QApplication([])
    monkeypatch.setenv("MLF_KEYPOINT_ROOT",str(root))
    authority=MockCatalog(tmp/"authority",mlh915=True)
    errors=[]
    monkeypatch.setattr(QMessageBox,"warning",lambda *a:errors.append(a) or QMessageBox.StandardButton.Ok)
    def context(dialog):
        dialog.accept()
        return dialog.result()
    monkeypatch.setattr(KeypointContextDialog,"exec",context)
    with DesktopStudio(workspace_for(authority.root,session)) as studio:
        window=ClientWindow(studio,session,authority)
        window.show();window.open_page(window.editor_page);window.load_asset(identifier);app.processEvents()
        try:
            window.keypoints_toggle.click()
            panel=window.keypoint_panel
            assert panel is not None,errors
            assert panel.region_edit.isEnabled()
            mask=before["objects"][0].get("geometryType")=="MASK"
            def edit(dialog):
                assert dialog.objectName()=="keypoint_region_editor"
                canvas=dialog.findChild(Canvas)
                if mask:
                    canvas.brush_radius=1;canvas.paint_stroke([[5,1]])
                else:canvas.move_vertex(1,[5,0] if before.get("isteAncestor") else [6,0])
                dialog.findChild(QCheckBox,"keypoint_region_confirm").setChecked(True)
                return QDialog.DialogCode.Accepted
            with monkeypatch.context() as patch:
                patch.setattr(QDialog,"exec",edit)
                panel.region_edit.click()
            assert panel.canvas.objects!=before["objects"],panel.status.text()
            revised=deepcopy(panel.canvas.objects)
            panel.canvas.undo();assert panel.canvas.objects==before["objects"]
            panel.canvas.redo();assert panel.canvas.objects==revised
            instance,slot=panel.canvas.keypoint_selection
            panel.canvas.edit_keypoint(instance,slot,"VISIBLE",[5,1] if mask else [2,1])
            changed=deepcopy(panel.canvas.landmarks["instances"])
            assert read_keypoint_editor(*args)==before
            with pytest.raises(ValueError,match="KEYPOINT_REGION_CORRECTION_FENCED"):
                save_keypoint_revision(*args,panel.canvas.landmarks,region_objects=revised)
            bad=deepcopy(revised);bad[0]["id"]="another"
            with pytest.raises(ValueError,match="KEYPOINT_REGION_IDENTITY"):
                save_keypoint_revision(*args,panel.canvas.landmarks,region_objects=bad,region_confirmed=True)
            assert read_keypoint_editor(*args)==before
            panel.save.click()
            assert panel.revision==head["revision"]+1,panel.status.text()
            latest=(panel.root,session,identifier,panel.revision,panel.evidence_sha)
            saved=read_keypoint_editor(*latest)
            assert saved["objects"]==revised and saved["landmarks"]["instances"]==changed
            assert saved["anchorObjects"]==before["objects"]
            assert saved["geometryIntentSha256"]!=head["geometryIntentSha256"]
            assert not panel.canvas.keypoint_dirty()
            assert window.leave_keypoints()
            window.keypoints_toggle.click()
            assert window.keypoint_panel is not None,errors
            assert window.keypoint_panel.canvas.objects==revised
            assert window.leave_keypoints()
        finally:window.close();window.deleteLater();app.processEvents()
    restored=restore_keypoint_revision(*latest,target_revision=head["revision"],target_evidence_sha=head["evidenceSha256"])
    current=(root,session,identifier,restored["revision"],restored["evidenceSha256"])
    after=read_keypoint_editor(*current)
    assert after["objects"]==before["objects"]
    assert after["landmarks"]["instances"]==before["landmarks"]["instances"]
    assert len(read_keypoint_history(*current)["entries"])==3
    bundle=tmp/"region-backup"
    anchor=backup_keypoint_authority(root,bundle,owner=session.user_id,offline=True)["manifestSha256"]
    destination=tmp/"region-restored"
    restore_keypoint_authority(bundle,destination,anchor,owner=session.user_id)
    assert read_keypoint_editor(destination,*current[1:])==after

def test_all_native_anatomy_candidates_structural_contract():
    from backend.studio.cv2d_keypoint_bootstrap import preset_definitions
    from backend.studio.cv2d_keypoints import read_definition
    definitions=preset_definitions("001001001")
    expected={"body17":(17,19,True),"hand21-mediapipe":(21,21,False),
              "hand21-mmpose":(21,20,False),"faceBasic":(5,0,True),
              "face68":(68,0,True),"face468":(468,124,False),"face478":(478,132,False)}
    assert set(definitions)==set(expected)
    for key,definition in definitions.items():
        slots,edges,mirror=expected[key]
        assert (len(definition["slots"]),len(definition["edges"]),definition["hflip"] is not None)==(slots,edges,mirror)
        raw=canonical(definition)
        assert read_definition(raw,digest(raw))==definition
        ids=[slot["id"] for slot in definition["slots"]]
        assert ids==[str(i) for i in range(slots)]
        assert definition["definitionId"]==key+"-source-candidate"
        if mirror:
            mapping=dict(zip(ids,definition["hflip"]))
            assert set(mapping.values())==set(ids) and all(mapping[mapping[i]]==i for i in ids)
    assert definitions["hand21-mediapipe"]["definitionId"]!=definitions["hand21-mmpose"]["definitionId"]
    assert definitions["face468"]["definitionId"]!=definitions["face478"]["definitionId"]

@pytest.mark.parametrize("prepared",["bbox"],indirect=True)
def test_joint_bbox_expansion_accepts_points_outside_previous_support(prepared):
    from backend.studio.cv2d_keypoint_storage import read_keypoint_editor,save_keypoint_revision
    _,root,session,identifier,head,_=prepared
    args=(root,session,identifier,head["revision"],head["evidenceSha256"])
    before=read_keypoint_editor(*args)
    points=deepcopy(before["landmarks"])
    for point in points["instances"][0]["points"]:
        if point["xy"] is not None:point["xy"]=[1,1]
    shrink=save_keypoint_revision(*args,points,support_boxes={"obj":[0,0,3,3]})
    latest=(*args[:3],shrink["revision"],shrink["evidenceSha256"])
    narrow=read_keypoint_editor(*latest)
    points=deepcopy(narrow["landmarks"])
    points["instances"][0]["points"][0].update(state="VISIBLE",xy=[5,1])
    with pytest.raises(ValueError,match="KEYPOINT_SUPPORT_POINT_OUTSIDE"):
        save_keypoint_revision(*latest,points,support_boxes={"obj":[0,0,4,3]})
    assert read_keypoint_editor(*latest)==narrow
    expanded=save_keypoint_revision(*latest,points,support_boxes={"obj":[0,0,7,3]})
    saved=read_keypoint_editor(*args[:3],expanded["revision"],expanded["evidenceSha256"])
    assert saved["objects"]==before["objects"] and saved["landmarks"]["instances"]==points["instances"]

@pytest.mark.parametrize("prepared",["transform-bbox","transform-segmentation","transform-mask-segmentation"],indirect=True)
def test_persisted_approved_transform_v2(prepared,monkeypatch):
    from PIL import Image
    from io import BytesIO
    from backend.studio.cv2d_keypoint_publication import (publish_policy_snapshot,submit_snapshot,
        review_snapshot,_build,validate_snapshot)
    from backend.studio.cv2d_keypoint_augmentation import augment_keypoint_snapshot,TRANSFORM_VERSION
    from backend.studio.cv2d_keypoint_storage import read_keypoint_editor,backup_keypoint_authority,restore_keypoint_authority
    from backend.studio.cv2d_keypoint_transform_preview import read_keypoint_hflip_preview
    from backend.studio.cv2d_submission import _read
    tmp,root,session,identifier,head,p=prepared
    common=dict(owner="qualification",offline=True)
    args=dict(session=session,identifier=identifier,number=head["revision"],evidence_sha=head["evidenceSha256"])
    with pytest.raises(ValueError,match="KEYPOINT_APPROVAL_REQUIRED"):
        augment_keypoint_snapshot(root,tmp/"unauthorized-transform",**common,**args,confirmed=True,transform="VFLIP")
    assert not (tmp/"unauthorized-transform").exists()
    pub=tmp/"policy";submitted=tmp/"submitted";claimed=tmp/"claimed";approved=tmp/"approved"
    publish_policy_snapshot(root,pub,**common,administrator="taxonomy-admin-plants",raw=p)
    op=str(uuid.uuid4());receipt=submit_snapshot(pub,submitted,**common,**args,policy_sha=digest(p),operation_id=op)["receipt"]
    review=dict(session=session,operation_id=op,receipt_id=receipt["receiptId"],reviewer="reviewer-plants")
    review_snapshot(submitted,claimed,**common,**review)
    review_snapshot(claimed,approved,**common,**review,decision="APPROVED")
    before=read_keypoint_editor(approved,session,identifier,head["revision"],head["evidenceSha256"])
    parent=Image.open(BytesIO(before["image"]))
    for transform,crop,expected_xy in (
        ("VFLIP",None,[1,1]),("ROTATE_90_CW",None,[1,1]),("ROTATE_180",None,[5,1]),
        ("ROTATE_270_CW",None,[1,5]),("CROP",[0,0,3,3],[1,1])):
        destination=tmp/transform
        candidate=read_keypoint_hflip_preview(approved,session,identifier,head["revision"],head["evidenceSha256"],
            for_augmentation=True,transform=transform,crop=crop)
        if transform=="ROTATE_90_CW" or (transform=="CROP" and "geometryIntentSha256" not in head):
            from PySide6.QtWidgets import QApplication,QDialog,QPushButton,QFileDialog,QMessageBox,QSpinBox
            from desktop.app import StudioWindow
            app=QApplication.instance() or QApplication([])
            window=StudioWindow(keypoint=(approved,session,identifier,head["revision"],head["evidenceSha256"]))
            try:
                panel=window.keypoint_panel
                original=QDialog.exec
                def select(dialog):
                    if dialog.objectName()=="keypoint_augmentation_operations":
                        button=dialog.findChild(QPushButton,"keypoint_augmentation_"+("Crop" if crop else "Rotation"))
                        assert button.isEnabled()
                        button.click()
                        return dialog.result()
                    if dialog.objectName()=="keypoint_crop":
                        fields=dialog.findChildren(QSpinBox)
                        assert len(fields)==4
                        for field,value in zip(fields,crop):field.setValue(value)
                        dialog.accept()
                        return dialog.result()
                    return original(dialog)
                with monkeypatch.context() as patch:
                    patch.setattr(QDialog,"exec",select)
                    patch.setattr(QMessageBox,"question",lambda *a:QMessageBox.StandardButton.Yes)
                    patch.setattr(QFileDialog,"getSaveFileName",lambda *a:(str(destination),""))
                    panel.transform_menu.click()
                assert panel.root==destination and panel.identifier!=identifier,panel.status.text()
                result={"assetId":panel.identifier,"evidenceSha256":panel.evidence_sha}
            finally:window.close();window.deleteLater();app.processEvents()
        else:
            result=augment_keypoint_snapshot(approved,destination,**common,**args,confirmed=True,transform=transform,crop=crop)
        child=read_keypoint_editor(destination,session,result["assetId"],1,result["evidenceSha256"])
        assert child["landmarks"]["instances"]==candidate["landmarks"]["instances"]
        points=child["landmarks"]["instances"][0]["points"]
        assert points[0]["id"]=="left" and points[0]["xy"]==expected_xy
        assert child["objects"]==candidate["objects"]
        target=Image.open(BytesIO(child["image"]))
        pixel={"VFLIP":Image.Transpose.FLIP_TOP_BOTTOM,"ROTATE_90_CW":Image.Transpose.ROTATE_270,
            "ROTATE_180":Image.Transpose.ROTATE_180,"ROTATE_270_CW":Image.Transpose.ROTATE_90}
        expected=parent.crop((0,0,3,3)) if crop else parent.transpose(pixel[transform])
        assert target.size==expected.size and target.tobytes()==expected.tobytes()
        from backend.studio.geometry import coco_stats
        from pycocotools import mask as coco_mask
        import numpy as np
        original_mask=coco_mask.decode(coco_stats(before["objects"][0],*parent.size)["rle"])
        wanted=Image.fromarray(original_mask)
        wanted=wanted.crop((0,0,3,3)) if crop else wanted.transpose(pixel[transform])
        actual_mask=coco_mask.decode(coco_stats(child["objects"][0],*target.size)["rle"])
        assert np.array_equal(actual_mask,np.array(wanted))
        if crop:assert points[-1]["state"]=="NOT_LABELED" and points[-1]["xy"] is None
        wire=_build(destination,session,result["assetId"],1,result["evidenceSha256"],digest(p))
        source=json_object(_read(wire)["metadata.json"])["source"]
        assert source["schemaVersion"]==TRANSFORM_VERSION and source["operation"]==transform and source["crop"]==crop
        assert validate_snapshot(destination,session,wire)["assetId"]==result["assetId"]
        from backend.studio.cv2d_keypoint_augmentation import replay,_parent_intent
        from backend.studio.cv2d_keypoint_storage import _selected_pair
        payload=_read(wire)
        wrong=dict(source,operation="ROTATE_180" if transform!="ROTATE_180" else "VFLIP",crop=None)
        with _selected_pair(destination,session) as (_,authority,_,_):
            with pytest.raises(ValueError,match="KEYPOINT_HFLIP_REPLAY"):
                replay(authority,session,wrong,json_object(payload["annotation.json"]),payload["images/canonical.png"],
                       intent=_parent_intent(payload))
        if transform=="CROP":
            bundle=tmp/"crop-backup";restored=tmp/"crop-restored"
            anchor=backup_keypoint_authority(destination,bundle,owner="qualification",offline=True)["manifestSha256"]
            restore_keypoint_authority(bundle,restored,anchor,owner="qualification")
            assert read_keypoint_editor(restored,session,result["assetId"],1,result["evidenceSha256"])==child
            if "geometryIntentSha256" not in head:
                child_op=str(uuid.uuid4())
                child_sub,child_claim,child_approved=(tmp/name for name in ("crop-sub","crop-claim","crop-approved"))
                child_receipt=submit_snapshot(destination,child_sub,**common,session=session,identifier=result["assetId"],
                    number=1,evidence_sha=result["evidenceSha256"],policy_sha=digest(p),operation_id=child_op)["receipt"]
                child_review=dict(session=session,operation_id=child_op,receipt_id=child_receipt["receiptId"],
                                  reviewer="reviewer-plants")
                review_snapshot(child_sub,child_claim,**common,**child_review)
                review_snapshot(child_claim,child_approved,**common,**child_review,decision="APPROVED")
                from backend.studio.cv2d_keypoint_dataset import publish_keypoint_dataset
                import zipfile
                selection=[(session.user_id,child_op,child_receipt["receiptId"],"TRAIN")]
                dataset=publish_keypoint_dataset(child_approved,tmp/"crop-dataset",**common,reviewer="reviewer-plants",
                    dataset_id="crop-dataset",expected_version=0,selections=selection)
                with zipfile.ZipFile(dataset["path"]) as archive:
                    coco=json_object(archive.read("TRAIN/instances.json"))
                    assert len(coco["images"])==1 and coco["images"][0]["width"]==3
                    assert coco["annotations"][0]["keypoints"][-3:]==[0,0,0]
                with pytest.raises(ValueError,match="SARA_TRAIN_ONLY"):
                    publish_keypoint_dataset(child_approved,tmp/"crop-leak",**common,reviewer="reviewer-plants",
                        dataset_id="crop-leak",expected_version=0,selections=[(*selection[0][:3],"VAL")])
    assert read_keypoint_editor(approved,session,identifier,head["revision"],head["evidenceSha256"])==before
    with pytest.raises(ValueError,match="KEYPOINT_CROP_REQUIRED_POINT"):
        augment_keypoint_snapshot(approved,tmp/"bad-crop",**common,**args,confirmed=True,transform="CROP",crop=[2,0,4,3])
    assert not (tmp/"bad-crop").exists()


@pytest.mark.parametrize("prepared",["iste-observations"],indirect=True)
def test_iste_observation_lineage_review_and_dataset(prepared,monkeypatch):
    """Independent wire replay of two actual chains, typed observations and COCO."""
    from backend.studio.cv2d_keypoint_publication import (publish_policy_snapshot,submit_snapshot,
        review_snapshot,publish_approved_revision,_build)
    from backend.studio.cv2d_keypoint_storage import _selected_pair,read_keypoint_editor,save_keypoint_revision
    from backend.studio.cv2d_keypoint_wire import validate
    from backend.studio.cv2d_submission import _read,_pack,_manifest,checksums
    from backend.studio.cv2d_keypoint_dataset import publish_keypoint_dataset
    from backend.studio.db import transaction
    from PySide6.QtWidgets import QApplication
    import zipfile
    tmp,root,session,identifier,head,p=prepared
    common={"owner":"qualification","offline":True}
    n,sha=head["revision"],head["evidenceSha256"]
    view=read_keypoint_editor(root,session,identifier,n,sha)
    attrs=deepcopy(view["attributes"])
    attrs["instances"]["obj"]={"AU-demo":"PRESENT"}
    edited=save_keypoint_revision(root,session,identifier,n,sha,view["landmarks"],attributes=attrs)
    n,sha=edited["revision"],edited["evidenceSha256"]
    pub=tmp/"policy"
    publish_policy_snapshot(root,pub,**common,administrator="taxonomy-admin-plants",raw=p)
    raw=_build(pub,session,identifier,n,sha,digest(p))
    payload=_read(raw);meta=json_object(payload["metadata.json"])
    lineage=meta["keypoints"]["isteLineage"]
    assert len(lineage["operations"])==2 and len(lineage["states"])==3
    assert lineage["operations"][-1]["sha256"]==view["isteAncestor"]["isteEvidenceSha256"]
    assert json_object(payload["annotation.json"])["attributes"]==attrs
    with _selected_pair(pub,session) as (studio,authority,_,_):
        info=validate(raw,session,authority)
        assert info["isteAncestor"]==view["isteAncestor"]
        with transaction(studio.db_path) as db:
            rows=db.execute("SELECT payload,payload_sha FROM iste_revision_evidence WHERE asset_id=? ORDER BY revision",(identifier,)).fetchall()
            assert [(canonical(x["value"]),x["sha256"]) for x in lineage["operations"]]==[tuple(r) for r in rows]

        def mutate(change):
            p=_read(raw);m=json_object(p.pop("manifest.json"));v=json_object(p["metadata.json"])
            change(v["keypoints"]);p["metadata.json"]=canonical(v)
            p["manifest.json"]=canonical(_manifest(json_object(p["annotation.json"]),m["createdAt"],p,"3.2.0"))
            p["checksums.sha256"]=checksums(p)
            return _pack(p)
        with pytest.raises(ValueError,match="KEYPOINT_WIRE_ISTE_REQUIRED"):
            validate(mutate(lambda k:k.pop("isteLineage")),session,authority)
        def rehash_operation(k):
            chain=k["isteLineage"]["operations"][0]
            chain["value"]["operations"][0]["evidence"]["tool"]="DELETE"
            chain["sha256"]=digest(canonical(chain["value"]))
        with pytest.raises(ValueError):
            validate(mutate(rehash_operation),session,authority)
        with pytest.raises(ValueError):
            validate(mutate(lambda k:k["isteLineage"]["states"][0]["revision"].__setitem__("imageSha256","0"*64)),session,authority)
        with pytest.raises(ValueError):
            validate(mutate(lambda k:k["isteLineage"]["operations"].reverse()),session,authority)
    op=str(uuid.uuid4());sub,claimed,approved=(tmp/name for name in ("sub","claimed","approved"))
    receipt=submit_snapshot(pub,sub,**common,session=session,identifier=identifier,number=n,evidence_sha=sha,
                            policy_sha=digest(p),operation_id=op)["receipt"]
    review=dict(session=session,operation_id=op,receipt_id=receipt["receiptId"],reviewer="reviewer-plants")
    # The normal reviewer detail shows the exact saved AU, not just point evidence.
    from desktop.keypoint_managed_review import ManagedKeypointsDialog
    from desktop import keypoint_managed_review as review_ui
    app=QApplication.instance() or QApplication([])
    entry={"name":"ISTE test","revision":n,"state":"PENDING_REVIEW","session":session,
           "identifier":identifier,"root":sub,"evidenceSha256":sha,"receipt":receipt,
           "policies":[],"reviewer":None}
    monkeypatch.setattr(review_ui,"entries",lambda *a:[entry])
    with _selected_pair(sub,session) as (_,authority,_,_):
        dialog=ManagedKeypointsDialog(authority,"reviewer-plants")
        try:
            detail=json_object(dialog.detail.toPlainText().encode())
            assert detail["attributes"]==attrs
            assert detail["observations"]=={"obj":{"AU-demo":"PRESENT","AU-unset":None}}
            assert detail["isteLineage"]["operationCount"]==2
            assert dialog.claim.isEnabled() and not dialog.approve.isEnabled()
        finally:dialog.close();dialog.deleteLater();app.processEvents()
    review_snapshot(sub,claimed,**common,**review)
    review_snapshot(claimed,approved,**common,**review,decision="APPROVED")
    result=publish_approved_revision(approved,tmp/"artifact",**common,session=session,operation_id=op,
                                     receipt_id=receipt["receiptId"],all_policies=True)
    assert result["isteAncestor"]==view["isteAncestor"]
    assert (tmp/"artifact"/"submission.zip").read_bytes()==raw
    dataset=publish_keypoint_dataset(approved,tmp/"dataset",**common,reviewer="reviewer-plants",
        dataset_id="iste-observation",expected_version=0,selections=[(session.user_id,op,receipt["receiptId"],"VAL")])
    with zipfile.ZipFile(dataset["path"]) as z:
        coco=json_object(z.read("VAL/instances.json"))
        assert coco["annotations"][0]["segmentation"] and coco["annotations"][0]["num_keypoints"]==3
        provenance=json_object(z.read("provenance/000001.json"))
        assert provenance["annotation"]["attributes"]==attrs
        assert provenance["submissionMetadata"]["keypoints"]["isteLineage"]==lineage

@pytest.mark.parametrize("prepared",["iste-observations","iste-mask-observations"],indirect=True)
def test_native_iste_joint_revision(prepared,monkeypatch):
    from backend.studio.cv2d_keypoint_storage import (read_keypoint_editor,save_keypoint_revision,
        restore_keypoint_revision,read_keypoint_history,backup_keypoint_authority,restore_keypoint_authority)
    from backend.studio.cv2d_keypoint_publication import publish_policy_snapshot,_build
    from backend.studio.cv2d_keypoint_wire import validate
    from backend.studio.cv2d_keypoint_storage import _selected_pair
    from backend.studio.cv2d_submission import _read
    tmp,root,session,identifier,head,p=prepared
    args=(root,session,identifier,head["revision"],head["evidenceSha256"])
    before=read_keypoint_editor(*args)
    assert before["regionCorrection"]
    objects=deepcopy(before["objects"])
    if objects[0].get("geometryType")=="MASK":
        import numpy as np
        from backend.studio.geometry import mask_from_array
        mask=np.zeros((3,7),dtype=np.uint8);mask[:,:5]=1;mask[2,0]=0
        objects[0]["maskRle"]=mask_from_array(mask,7,3)
    else:objects[0]["points"][1]=[7,0]
    content=deepcopy(before["landmarks"]);content["instances"][0]["points"][0]["xy"]=[2.,1.]
    attrs=deepcopy(before["attributes"]);attrs["instances"]["obj"]={"AU-demo":"PRESENT"}
    with pytest.raises(ValueError,match="KEYPOINT_REGION_CORRECTION_FENCED"):
        save_keypoint_revision(*args,content,region_objects=objects,attributes=attrs)
    def fail(phase):
        if phase=="BEFORE_COMMIT":raise RuntimeError("joint atomic fault")
    with pytest.raises(RuntimeError,match="joint atomic fault"):
        save_keypoint_revision(*args,content,region_objects=objects,attributes=attrs,region_confirmed=True,checkpoint=fail)
    assert read_keypoint_editor(*args)==before
    from backend.studio import cv2d_keypoint_wire
    with monkeypatch.context() as patch:
        patch.setattr(cv2d_keypoint_wire,"ISTE_LINEAGE_MAX_REVISIONS",3)
        with pytest.raises(ValueError,match="KEYPOINT_WIRE_ISTE_HISTORY"):
            save_keypoint_revision(*args,content,region_objects=objects,attributes=attrs,region_confirmed=True)
    assert read_keypoint_editor(*args)==before
    saved=save_keypoint_revision(*args,content,region_objects=objects,attributes=attrs,region_confirmed=True)
    assert saved["revision"]==head["revision"]+1
    current=(*args[:3],saved["revision"],saved["evidenceSha256"])
    view=read_keypoint_editor(*current)
    assert view["objects"]==objects and view["attributes"]==attrs
    assert view["landmarks"]["instances"]==content["instances"]
    assert view["isteAncestor"]["revision"]==saved["revision"]
    assert view["isteAncestor"]["isteEvidenceSha256"]!=before["isteAncestor"]["isteEvidenceSha256"]
    point_only=save_keypoint_revision(*current,view["landmarks"])
    current=(*args[:3],point_only["revision"],point_only["evidenceSha256"])
    assert point_only["isteAncestor"]==saved["isteAncestor"]
    undone=restore_keypoint_revision(*current,target_revision=head["revision"],target_evidence_sha=head["evidenceSha256"])
    current=(*args[:3],undone["revision"],undone["evidenceSha256"])
    view=read_keypoint_editor(*current);assert view["objects"]==before["objects"] and view["attributes"]==before["attributes"]
    assert len(read_keypoint_history(*current)["entries"])==4
    same_revision=tmp/"joint-current-policy"
    publish_policy_snapshot(root,same_revision,owner="qualification",offline=True,administrator="taxonomy-admin-plants",raw=p)
    same_raw=_build(same_revision,session,identifier,current[3],current[4],digest(p))
    with _selected_pair(same_revision,session) as (_,authority,_,_):
        assert validate(same_raw,session,authority)["isteAncestor"]==view["isteAncestor"]
    # An ordinary point-only save after a new operation retains that anchor.
    suffix=save_keypoint_revision(*current,view["landmarks"],attributes=attrs)
    current=(*args[:3],suffix["revision"],suffix["evidenceSha256"])
    view=read_keypoint_editor(*current)
    assert view["isteAncestor"]==undone["isteAncestor"]
    pub=tmp/"joint-policy"
    publish_policy_snapshot(root,pub,owner="qualification",offline=True,administrator="taxonomy-admin-plants",raw=p)
    raw=_build(pub,session,identifier,current[3],current[4],digest(p))
    with _selected_pair(pub,session) as (_,authority,_,_):
        assert validate(raw,session,authority)["isteAncestor"]==view["isteAncestor"]
    metadata=json_object(_read(raw)["metadata.json"])
    lineage=metadata["keypoints"]["isteLineage"]
    assert lineage["schemaVersion"]=="CV2D_KEYPOINT_ISTE_LINEAGE_2"
    assert sum(x is not None for x in lineage["operations"])==4 and None in lineage["operations"]
    from backend.studio.cv2d_submission import _pack,_manifest,checksums
    with _selected_pair(pub,session) as (_,authority,_,_):
        payload=_read(raw);m=json_object(payload.pop("manifest.json"))
        broken=deepcopy(metadata)
        ops=broken["keypoints"]["isteLineage"]["operations"]
        index=next(i for i,x in enumerate(ops) if x and x["value"]["schemaVersion"]=="ISTE_OPERATION_CHAIN_KEYPOINT_JOINT_2")
        ops[index]=None
        payload["metadata.json"]=canonical(broken)
        payload["manifest.json"]=canonical(_manifest(json_object(payload["annotation.json"]),m["createdAt"],payload,"3.2.0"))
        payload["checksums.sha256"]=checksums(payload)
        with pytest.raises(ValueError):validate(_pack(payload),session,authority)
    from backend.studio.cv2d_keypoint_publication import submit_snapshot,review_snapshot
    from backend.studio.cv2d_keypoint_dataset import publish_keypoint_dataset
    import zipfile
    common={"owner":"qualification","offline":True}
    op=str(uuid.uuid4())
    receipt=submit_snapshot(pub,tmp/"joint-submit",**common,session=session,identifier=identifier,
        number=current[3],evidence_sha=current[4],policy_sha=digest(p),operation_id=op)["receipt"]
    review=dict(session=session,operation_id=op,receipt_id=receipt["receiptId"],reviewer="reviewer-plants")
    review_snapshot(tmp/"joint-submit",tmp/"joint-claim",**common,**review)
    review_snapshot(tmp/"joint-claim",tmp/"joint-approved",**common,**review,decision="APPROVED")
    dataset=publish_keypoint_dataset(tmp/"joint-approved",tmp/"joint-dataset",**common,reviewer="reviewer-plants",
        dataset_id="iste-joint",expected_version=0,selections=[(session.user_id,op,receipt["receiptId"],"VAL")])
    with zipfile.ZipFile(dataset["path"]) as z:
        coco=json_object(z.read("VAL/instances.json"))
        assert coco["annotations"][0]["segmentation"] and coco["annotations"][0]["num_keypoints"]==3
        provenance=json_object(z.read("provenance/000001.json"))
        assert provenance["submissionMetadata"]["keypoints"]["isteLineage"]==lineage
