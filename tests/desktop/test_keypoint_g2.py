"""G2 candidate exchange and recipe regression. No training approval is inferred."""
from copy import deepcopy
import sqlite3
from contextlib import closing

import pytest

from test_cv2d_keypoints import (revision_fixture, revision_content, kp_policy, claim, definition)
from backend.studio.cv2d_keypoint_policy import build_keypoint_evidence_set
from backend.studio.training_class_mapping import canonical, digest, json_object
from backend.studio.cv2d_keypoint_coco_candidate import project_keypoints_candidate
from backend.studio.cv2d_keypoint_recipe import build_keypoint_recipe_candidate


def test_recipe_schema_and_split_guards():
    d,t,r=revision_fixture()
    p=kp_policy(d,t)
    raw,_=build_keypoint_evidence_set(d,t,r,[claim(p)],revision_content(d,t,r,p))
    def item(rev,n,split):
        return {"userId":rev["userId"],"operationId":"op-"+str(n),"receiptId":"receipt-"+str(n),
                "archiveSha256":"d"*64,"manifestDigest":"e"*64,"imageId":rev["imageId"],
                "imageSha256":rev["imageSha256"],"annotationRevision":rev["annotationRevision"],
                "sourceId":"source-"+str(n),"sourceVersion":1,"sourceSha256":rev["sourceSha256"],
                "sourceOrigin":"LOCAL_IMAGE","groupId":rev["groupId"],"split":split,
                "reviewer":"reviewer","reviewedAt":"2026-12-25T00:00:00Z"}
    def snapshot(items,counts):
        return canonical({"schemaVersion":"MOCK_DATASET_SNAPSHOT_1","mode":"MOCK",
            "projectId":d.project_id,"datasetId":"dataset-1","version":1,
            "createdAt":"2026-12-25T00:00:00Z","createdBy":"reviewer","taxonomySha256":d.sha256,
            "splitPolicy":"EXPLICIT_PROJECT_SOURCE_SHA256_V1","qualification":"PREPARATION_ONLY",
            "trainingEligible":False,"groupCounts":counts,"items":items})
    def record(rev,policy,evidence):
        return {"revision":rev,"evidence":evidence,"evidence_sha":digest(evidence),
                "pins":{digest(policy):policy},"policy_sha":digest(policy),
                "geometry_intent":None,"iste_ancestor":None}
    snap=snapshot([item(r,1,"TRAIN")],{"TRAIN":1,"VAL":0,"TEST":0})
    records={r["imageId"]:record(r,p,raw)}
    result=build_keypoint_recipe_candidate(snap,digest(snap),d,t,records,{digest(p)})
    assert result["manifest"]["trainingEligible"] is False
    train=json_object(result["cocoBytes"]["TRAIN"])
    assert len(train["annotations"])==1
    cat=str(train["categories"][0]["id"])
    assert result["manifest"]["qcBySplit"]["TRAIN"][cat]=={"VISIBLE":3,"OCCLUDED_LABELED":0,"NOT_LABELED":0,"NOT_APPLICABLE":0}
    assert not any(result["manifest"]["qcBySplit"]["VAL"][cat].values())
    for split in ("VAL","TEST"):
        empty=json_object(result["cocoBytes"][split])
        assert empty=={"images":[],"annotations":[],"categories":train["categories"]}
    assert build_keypoint_recipe_candidate(snap,digest(snap),d,t,records,{digest(p)})==result
    for state in ("NOT_LABELED","NOT_APPLICABLE"):
        points=revision_content(d,t,r,p)
        points["instances"][0]["points"][1]["state"]="OCCLUDED_LABELED"
        points["instances"][0]["points"][2].update(state=state,xy=None)
        revised,_=build_keypoint_evidence_set(d,t,r,[claim(p)],points)
        report=build_keypoint_recipe_candidate(snap,digest(snap),d,t,{r["imageId"]:record(r,p,revised)},{digest(p)})
        expected={"VISIBLE":1,"OCCLUDED_LABELED":1,"NOT_LABELED":0,"NOT_APPLICABLE":0}
        expected[state]=1
        assert report["manifest"]["qcBySplit"]["TRAIN"][cat]==expected
    with pytest.raises(ValueError,match="KEYPOINT_RECIPE_COVERAGE"):
        build_keypoint_recipe_candidate(snap,digest(snap),d,t,{}, {digest(p)})
    r2=deepcopy(r);r2["imageId"]="asset-2"
    changed=definition();changed["slots"][0]["name"]="Different meaning"
    p2=kp_policy(d,t,domain="other",schema=changed)
    raw2,_=build_keypoint_evidence_set(d,t,r2,[claim(p2)],revision_content(d,t,r2,p2))
    items=[item(r,1,"TRAIN"),item(r2,2,"TRAIN")]
    snap2=snapshot(items,{"TRAIN":1,"VAL":0,"TEST":0})
    records2={r["imageId"]:record(r,p,raw),r2["imageId"]:record(r2,p2,raw2)}
    with pytest.raises(ValueError,match="KEYPOINT_RECIPE_SCHEMA_MISMATCH"):
        build_keypoint_recipe_candidate(snap2,digest(snap2),d,t,records2,{digest(p),digest(p2)})
    items[1]["split"]="VAL"
    leaking=snapshot(items,{"TRAIN":1,"VAL":1,"TEST":0})
    with pytest.raises(ValueError,match="CV2D_SNAPSHOT_SPLIT_CONFLICT"):
        build_keypoint_recipe_candidate(leaking,digest(leaking),d,t,records2,{digest(p),digest(p2)})


def test_isolated_import_preview_commit_and_native_dialog(tmp_path,monkeypatch):
    from PIL import Image
    from backend.studio.db import transaction, preview_readonly_scope
    from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for
    from backend.studio.mock_intake import MockIntake
    from backend.studio.project_taxonomy import TaxonomyAuthority, TaxonomyCache
    from backend.studio.service import Studio
    from backend.studio.source_local import register
    from backend.studio.cv2d_revision_draft import _context
    from backend.studio.authority_recovery import backup_authority
    from backend.studio.cv2d_keypoint_storage import persist_keypoint_snapshot
    from backend.studio.cv2d_keypoint_import import (read_keypoint_coco_preview,
        read_keypoint_import_preview, apply_keypoint_import)
    from desktop.keypoint_coco_preview import KeypointsCocoPreviewDialog
    from PySide6.QtWidgets import QApplication
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    workspace=workspace_for(authority.root,session)
    with Studio(workspace) as studio:
        MockIntake(studio,session,authority)
        d,t=TaxonomyAuthority(authority).current(session)
        cache=TaxonomyCache(studio,session,authority);cache.store(d,t)
        path=tmp_path/"root.png";image=Image.new("RGB",(7,3),(10,20,30));image.putpixel((0,1),(250,0,0));image.save(path)
        asset=studio.import_file(path);identifier=asset["id"]
        studio.bind_project_taxonomy(cache,d,identifier,["PL-LEAF"])
        register(studio,session,authority,identifier,confirmed=True)
        draft=studio.save(identifier,0,[{"id":"obj","categoryId":"PL-DAMAGE",
                                        "points":[[0,0],[7,0],[7,3],[0,3]]}])
        p=kp_policy(d,t)
        with preview_readonly_scope(),transaction(studio.db_path) as db:
            _,rev,_=_context(studio,db,session,authority,identifier,draft["revision"],d,t)
        content=revision_content(d,t,rev,p)
    backup=tmp_path/"backup"
    anchor=backup_authority(authority.root,backup,owner="qualification",offline=True)["manifestSha256"]
    root=tmp_path/"isolated"
    head=persist_keypoint_snapshot(backup,root,anchor,owner="qualification",session=session,
        identifier=identifier,expected=draft["revision"],claims=[claim(p)],content=content)
    n,sha=head["revision"],head["evidenceSha256"]
    args=(root,session,identifier,n,sha)
    from backend.studio.cv2d_keypoint_transform_preview import (
        read_keypoint_hflip_preview, verify_keypoint_hflip_preview)
    from backend.studio.geometry import OPERATIONS, transform_objects
    from backend.studio.images import transpose_png
    from backend.studio.cv2d_keypoint_storage import read_keypoint_editor
    before=read_keypoint_editor(*args)
    mirrored=read_keypoint_hflip_preview(*args)
    assert mirrored["image"]==transpose_png(before["image"],OPERATIONS["HFLIP"][1])
    from io import BytesIO
    assert Image.open(BytesIO(mirrored["image"])).convert("RGB").getpixel((6,1))==(250,0,0)
    assert mirrored["objects"]==transform_objects(before["objects"],7,3,"HFLIP",{"PL-DAMAGE":"damage"})[0]
    assert mirrored["sourceEvidenceSha256"]==sha and not mirrored["trainingEligible"]
    # A damaged transformed support must never produce a usable preview.
    import backend.studio.cv2d_keypoint_transform_preview as transform_preview
    with monkeypatch.context() as patch:
        displaced=[{"id":"obj","categoryId":"PL-DAMAGE",
                    "points":[[0,0],[1,0],[1,3],[0,3]]}]
        patch.setattr(transform_preview,"transform_objects",lambda *a,**k:(displaced,7,3))
        with pytest.raises(ValueError,match="HFLIP_OUTSIDE_SUPPORT"):
            read_keypoint_hflip_preview(*args)
    assert read_keypoint_editor(*args)["evidence"]==before["evidence"]
    assert verify_keypoint_hflip_preview(*args,mirrored) is True
    for field,change in (
        ("image",lambda v:b"wrong"),
        ("imageSha256",lambda v:"0"*64),
        ("sourceProvenanceSha256",lambda v:"0"*64),
        ("objects",lambda v:[]),
        ("landmarks",lambda v:dict(v,instances=[])),
        ("trainingEligible",lambda v:True),
    ):
        altered=deepcopy(mirrored);altered[field]=change(altered[field])
        with pytest.raises(ValueError,match="HFLIP_PREVIEW_MISMATCH"):
            verify_keypoint_hflip_preview(*args,altered)
    with pytest.raises(ValueError,match="HFLIP_PREVIEW_FIELDS"):
        verify_keypoint_hflip_preview(*args,dict(mirrored,extra=True))
    with pytest.raises(ValueError):
        verify_keypoint_hflip_preview(root,session,identifier,n,"0"*64,mirrored)
    assert mirrored["landmarks"]["instances"][0]["points"][0]["xy"]==[5.0,1.0]
    assert read_keypoint_editor(*args)["evidence"]==before["evidence"]
    with pytest.raises(ValueError):
        read_keypoint_hflip_preview(root,session,identifier,n,"0"*64)
    preview=read_keypoint_coco_preview(*args,digest(p))
    app=QApplication.instance() or QApplication([])
    from desktop.app import StudioWindow
    from desktop.keypoint_flip_preview import KeypointFlipPreviewDialog
    seen=[]
    def observe_flip(dialog):
        seen.append((dialog.windowTitle(),len(dialog.point_items),dialog.scene.sceneRect().width()))
        return 0
    monkeypatch.setattr(KeypointFlipPreviewDialog,"exec",observe_flip)
    window=StudioWindow(keypoint=args)
    panel=window.keypoint_panel
    assert panel.hflip_preview.isEnabled()
    panel.hflip_preview.click()
    assert seen==[("Keypoints · предварительный просмотр отражения",3,7.0)]
    assert read_keypoint_editor(*args)["evidence"]==before["evidence"]
    panel.canvas.edit_keypoint("obj","left","VISIBLE",[2.,1.])
    assert panel.canvas.keypoint_dirty() and not panel.hflip_preview.isEnabled()
    panel.canvas.undo()
    assert panel.hflip_preview.isEnabled()
    import backend.studio.cv2d_keypoint_transform_preview as flip_backend
    with monkeypatch.context() as patch:
        def reject(*args):
            raise ValueError("KEYPOINT_HFLIP_MAPPING_REQUIRED")
        patch.setattr(flip_backend,"read_keypoint_hflip_preview",reject)
        panel.hflip_preview.click()
    assert "KEYPOINT_HFLIP_MAPPING_REQUIRED" in panel.status.text() and len(seen)==1
    assert window.close()
    dialog=KeypointsCocoPreviewDialog(None,preview)
    assert len(dialog.label_items)==3
    dialog.labels.setChecked(True)
    assert all(item.isVisible() for item in dialog.label_items)
    from PySide6.QtWidgets import QFileDialog, QMessageBox
    import zipfile
    exported=tmp_path/"preview.zip"
    monkeypatch.setattr(QFileDialog,"getSaveFileName",lambda *a,**k:(str(exported),"ZIP"))
    monkeypatch.setattr(QMessageBox,"information",lambda *a,**k:None)
    dialog.export_button.click()
    with zipfile.ZipFile(exported) as archive:
        assert archive.namelist()==["instances.json","image.png","keypoints-manifest.json"]
        manifest=json_object(archive.read("keypoints-manifest.json"))
        assert manifest["projection"]==preview["evidence"] and manifest["trainingEligible"] is False
        assert manifest["imageSha256"]==digest(preview["image"]) and not manifest["facialAttributesExported"]
        assert archive.read("instances.json")==preview["cocoBytes"]
        assert archive.read("image.png")==preview["image"]
    before=exported.read_bytes()
    errors=[]
    monkeypatch.setattr(QMessageBox,"warning",lambda *args:errors.append(args))
    dialog.export_button.click()
    assert errors and exported.read_bytes()==before
    dialog.close()
    coco=json_object(preview["cocoBytes"])
    coco["annotations"][0]["keypoints"][:3]=[0,0,2]
    from backend.studio.cv2d_task_policy import _revision
    category_id=_revision(d,t,rev)[1]["PL-DAMAGE"]["cocoId"]
    assert coco["categories"][0]["id"]==coco["annotations"][0]["category_id"]==category_id
    req={"raw":canonical(coco),"reference_png":preview["image"],"image_id":1,
         "category_map":{category_id:"PL-DAMAGE"},"instance_map":{1:"obj"},
         "source_definitions":{category_id:json_object(p)["landmarkDefinitions"][next(iter(json_object(p)["landmarkDefinitions"]))]},
         "policy_sha":digest(p)}
    result=read_keypoint_import_preview(*args,req)
    assert result["content"]["instances"][0]["points"][0]["xy"]==[0,0]
    db_path=next((root/"scopes").glob("*/studio.sqlite3"))
    def dump():
        with closing(sqlite3.connect(db_path.as_uri()+"?mode=ro",uri=True)) as db:
            return list(db.iterdump())
    before=dump()
    for altered in (dict(req,reference_png=b"wrong"),
                    dict(req,raw=canonical(dict(coco,annotations=[dict(coco["annotations"][0],iscrowd=1)])))):
        with pytest.raises(ValueError):
            read_keypoint_import_preview(*args,altered)
        assert dump()==before
    with pytest.raises(ValueError,match="KEYPOINT_IMPORT_PREVIEW_STALE"):
        apply_keypoint_import(*args,req,"0"*64,confirmed=True)
    assert dump()==before
    def fail(phase):
        raise RuntimeError("rollback")
    with pytest.raises(RuntimeError,match="rollback"):
        apply_keypoint_import(*args,req,result["previewSha256"],confirmed=True,checkpoint=fail)
    assert dump()==before
    from desktop.keypoint_coco_import import KeypointsImportDialog
    from PySide6.QtWidgets import QMessageBox
    paths=[tmp_path/"coco.json",tmp_path/"reference.png",tmp_path/"mapping.json"]
    paths[0].write_bytes(req["raw"]);paths[1].write_bytes(req["reference_png"])
    config={"imageId":1,"policySha256":digest(p),"categoryMap":{str(category_id):"PL-DAMAGE"},
        "instanceMap":{"1":"obj"},"sourceDefinitions":{str(category_id):req["source_definitions"][category_id]}}
    paths[2].write_bytes(canonical(config))
    dialog=KeypointsImportDialog(None,args)
    for field,path in zip(dialog.paths,paths):field.setText(str(path))
    dialog._preview()
    assert dialog.commit.isEnabled() and dialog.document.toPlainText()==req["raw"].decode()
    monkeypatch.setattr(QMessageBox,"question",lambda *a:QMessageBox.StandardButton.Yes)
    paths[2].write_bytes(canonical(dict(config, imageId=2)))
    dialog._commit()
    assert dialog.result is None and not dialog.commit.isEnabled() and dump()==before
    paths[2].write_bytes(canonical(config));dialog._preview();dialog._commit()
    saved=dialog.result

    assert saved["revision"]==n+1
    with pytest.raises(Exception):
        verify_keypoint_hflip_preview(*args,mirrored)
    assert json_object(saved["evidence"])["landmarkContent"]["instances"][0]["points"][0]["xy"]==[0,0]
    with pytest.raises(Exception):
        apply_keypoint_import(*args,req,result["previewSha256"],confirmed=True)


@pytest.mark.parametrize("case",["boolean_v","unknown_v","unlocated_xy","wrong_count","crowd",
                                 "bbox","area","segmentation","schema","mapping","image","nan"])
def test_import_rejects_invalid_without_mutating_source(case):
    from backend.studio.cv2d_keypoint_import import preview_keypoints_import
    d,t,r=revision_fixture()
    png=b"canonical-test-image"
    r["imageSha256"]=digest(png)
    p=kp_policy(d,t)
    raw,_=build_keypoint_evidence_set(d,t,r,[claim(p)],revision_content(d,t,r,p))
    projection=project_keypoints_candidate(raw,digest(raw),d,t,r,{digest(p):p},digest(p),
        image_id=1,file_name="image.png",category_ids={"PL-DAMAGE":1},annotation_ids={"object-1":1})
    coco=projection["coco"]
    ann=coco["annotations"][0]
    schema=deepcopy(next(iter(json_object(p)["landmarkDefinitions"].values())))
    ref=png
    mapping={1:"PL-DAMAGE"}
    if case=="boolean_v":ann["keypoints"][2]=True
    elif case=="unknown_v":ann["keypoints"][2]=3
    elif case=="unlocated_xy":ann["keypoints"][:3]=[1,0,0];ann["num_keypoints"]=2
    elif case=="wrong_count":ann["num_keypoints"]=0
    elif case=="crowd":ann["iscrowd"]=1
    elif case=="bbox":ann["bbox"][2]=6
    elif case=="area":ann["area"]+=1
    elif case=="segmentation":ann["segmentation"]=[[0,0,1,0,1,1]]
    elif case=="schema":schema["slots"][0]["name"]="Other"
    elif case=="mapping":mapping={1:"PL-LEAF"}
    elif case=="image":ref=b"different"
    if case=="nan":
        import json
        ann["keypoints"][0]=float("nan")
        document=json.dumps(coco).encode()
    else:document=canonical(coco)
    original=raw
    with pytest.raises(ValueError):
        preview_keypoints_import(document,ref,png,1,mapping,{1:"object-1"},{1:schema},
            digest(p),raw,digest(raw),d,t,r,{digest(p):p})
    assert raw==original
