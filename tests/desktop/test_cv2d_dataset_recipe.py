import pytest
from backend.studio.cv2d_dataset_recipe import recipe,allocate

def row(group,image,*,train=True,labels=None,source=None):
    return {"item":{"groupId":group,"imageSha256":image,"sourceSha256":source or group},
            "strata":labels or {"class:a":1},"trainAllowed":train}

def test_collection_does_not_apply_split_locks():
    rows=[row("a","i",train=False)]
    assert allocate(rows,recipe(),{"a":"TEST"})=={"a":"TRAIN"}

def test_deterministic_groups_duplicates_and_locks():
    rows=[row("a","same"),row("b","same"),row("c","c"),row("d","d"),row("e","e")]
    r=recipe(60,20,20,42)
    result=allocate(rows,r,{"a":"TEST"})
    assert result==allocate(rows[::-1],r,{"a":"TEST"})
    assert result["a"]==result["b"]=="TEST"
    with pytest.raises(ValueError,match="CONFLICT"):allocate(rows,r,{"a":"TEST","b":"TRAIN"})

def test_anomaly_never_fits_training():
    rows=[row("a","a",train=False),row("b","b"),row("c","c")]
    r=recipe(60,20,20)
    assert allocate(rows,r)["a"]!="TRAIN"
    with pytest.raises(ValueError,match="NO_ALLOWED_SPLIT"):allocate(rows,r,{"a":"TRAIN"})

def test_invalid_recipe():
    for args in ((70,15,10),(True,50,49),(0,50,50),(70,15,15,-1)):
        with pytest.raises(ValueError):recipe(*args)

def _registry_state(authority, project, dataset_id):
    """Read exact scoped manifests and both lock registries, not only row counts."""
    from backend.studio.db import transaction
    with transaction(authority.db) as db:
        args = (project, dataset_id)
        queries = (
            "SELECT version,manifest,manifest_sha FROM mock_dataset_versions "
            "WHERE project=? AND dataset_id=? ORDER BY version",
            "SELECT group_id,split FROM mock_dataset_group_splits "
            "WHERE project=? AND dataset_id=? ORDER BY group_id",
            "SELECT image_sha,split FROM mock_dataset_image_splits "
            "WHERE project=? AND dataset_id=? ORDER BY image_sha",
        )
        return tuple(tuple(tuple(row) for row in db.execute(query, args)) for query in queries)


def _reject_before_publication():
    raise RuntimeError("injected recipe publication failure")


def test_actual_reviewed_pool_freeze_and_legacy_export_block(tmp_path):
    from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
    from backend.studio.service import Studio
    from backend.studio.cv2d_policy_authority import publish
    from backend.studio.mock_outbox import MockOutbox
    from backend.studio.mock_review import MockReview
    from backend.studio.mock_dataset import MockDatasetRegistry
    from backend.studio.training_class_mapping import digest
    from test_universal2d_submission import make
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,rev,p,admin=make(tmp_path,studio,session,authority)
        publish(authority,admin,p)
        out=MockOutbox(studio,session,authority);job=out.stage_cv2d(identifier,rev);receipt=out.send(job["id"])
        reg=MockDatasetRegistry(authority)
        reviewer="reviewer-plants"
        assert reg.preview_recipe(reviewer,"recipe",recipe(),digest(p))["poolCount"]==0
        review=MockReview(authority);review.claim(reviewer,session.user_id,job["id"],receipt["receiptId"],cv2d=True)
        review.decide(reviewer,session.user_id,job["id"],receipt["receiptId"],"APPROVED","",cv2d=True)
        pool=reg.preview_recipe(reviewer,"recipe",recipe(),digest(p))
        assert pool["poolCount"]==1 and pool["counts"]["TRAIN"]==1
        assert pool["collectionOnly"] is True
        assert pool["trainingEligible"] is False
        before = _registry_state(authority, session.project_id, "recipe")
        assert before == ((), (), ())
        with pytest.raises(ValueError,match="COLLECTION"):reg.freeze_recipe(reviewer,"recipe",recipe(),digest(p),pool["planSha256"])
        assert _registry_state(authority, session.project_id, "recipe") == before
        assert reg.preview_recipe(reviewer,"recipe",recipe(),digest(p)) == pool
        value=recipe(70,15,15)
        plan=reg.preview_recipe(reviewer,"recipe",value,digest(p))
        assert plan["warnings"]
        with pytest.raises(ValueError,match="STALE_PREVIEW"):reg.freeze_recipe(reviewer,"recipe",value,digest(p),"0"*64)
        with pytest.raises(ValueError,match="EMPTY_SPLIT"):reg.freeze_recipe(reviewer,"recipe",value,digest(p),plan["planSha256"])


@pytest.mark.parametrize("near_duplicates",[False,True])
def test_reviewed_three_group_freeze_and_cross_version_lock(tmp_path,near_duplicates):
    from PIL import Image
    from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
    from backend.studio.service import Studio
    from backend.studio.project_taxonomy import TaxonomyAuthority,TaxonomyCache
    from backend.studio.cv2d_task_policy import build_policy
    from backend.studio.cv2d_policy_authority import publish
    from backend.studio.cv2d_revision_draft import save_task_draft
    from backend.studio.source_local import register
    from backend.studio.mock_intake import MockIntake
    from backend.studio.mock_outbox import MockOutbox
    from backend.studio.mock_review import MockReview
    from backend.studio.mock_dataset import MockDatasetRegistry
    from backend.studio.mock_dataset_export import build
    from backend.studio.training_class_mapping import digest
    from backend.studio.db import transaction
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    reviewer="reviewer-plants"
    with Studio(workspace_for(authority.root,session)) as studio:
        MockIntake(studio,session,authority)
        d,t=TaxonomyAuthority(authority).current(session)
        cache=TaxonomyCache(studio,session,authority);cache.store(d,t)
        p=build_policy(d,t,"CLASSIFICATION",domain="material",classification_mode="MULTI_LABEL",guideline_version="1",guideline_text="Review leaf.")
        sha=publish(authority,"taxonomy-admin-plants",p)
        assert sha==digest(p)
        out=MockOutbox(studio,session,authority);review=MockReview(authority)
        for i in range(3):
            path=tmp_path/f"source-{i}.png"
            # Flat, different pixels deliberately collide in dHash. The
            # positive fixture uses three distinct horizontal gradients.
            image=Image.new("RGB",(64,48),(10+i*30,20,30))
            if not near_duplicates:
                image.putdata([(v,v,v) for y in range(48) for x in range(64)
                               for v in [4*x if i==0 or (i==2 and y>=24) else 252-4*x]])
            image.save(path)
            asset=studio.import_file(path);identifier=asset["id"]
            studio.bind_project_taxonomy(cache,d,identifier,["PL-LEAF"])
            source=register(studio,session,authority,identifier,confirmed=True)
            authority.change_lease(session,source.task_id,0,"claim")
            draft=studio.save(identifier,0,[])
            saved=save_task_draft(studio,session,authority,identifier,draft["revision"],
                [(p,sha,{"classStates":{"001001000":"POSITIVE"},"domainComplete":True})])
            job=out.stage_cv2d(identifier,saved["asset"]["revision"])
            receipt=out.send(job["id"])
            review.claim(reviewer,session.user_id,job["id"],receipt["receiptId"],cv2d=True)
            review.decide(reviewer,session.user_id,job["id"],receipt["receiptId"],"APPROVED","",cv2d=True)
        reg=MockDatasetRegistry(authority)
        value=recipe(34,33,33,42)
        pool=reg.preview_recipe(reviewer,"candidate",recipe(),sha)
        assert pool["counts"]=={"TRAIN":3,"VAL":0,"TEST":0}
        plan=reg.preview_recipe(reviewer,"candidate",value,sha)
        assert plan["counts"]=={"TRAIN":1,"VAL":1,"TEST":1}
        assert pool["collectionOnly"] and not pool["warnings"] and not pool["trainingEligible"]
        if near_duplicates:
            warnings=plan["warnings"]
            assert len(warnings)==3 and all(w.startswith("NEAR_DUPLICATE_REVIEW_REQUIRED:") and
                                            w.endswith(":distance=0") for w in warnings)
            assert not plan["trainingEligible"]
            assert reg.preview_recipe(reviewer,"candidate",value,sha)==plan
            before=_registry_state(authority,session.project_id,"candidate")
            assert before==((),(),())
            with pytest.raises(ValueError,match="RECIPE_NEAR_DUPLICATE_REVIEW_REQUIRED"):
                reg.freeze_recipe(reviewer,"candidate",value,sha,plan["planSha256"])
            assert _registry_state(authority,session.project_id,"candidate")==before
            return
        assert not plan["warnings"]
        # The actual freeze writes both lock sets before this existing failure
        # injection hook. A failed publication must roll back all three tables.
        before = _registry_state(authority, session.project_id, "candidate")
        assert before == ((), (), ())
        with pytest.raises(RuntimeError, match="injected recipe publication failure"):
            reg.freeze_recipe(reviewer,"candidate",value,sha,plan["planSha256"],
                              before_commit=_reject_before_publication)
        assert _registry_state(authority, session.project_id, "candidate") == before
        assert reg.preview_recipe(reviewer,"candidate",value,sha) == plan
        snapshot=reg.freeze_recipe(reviewer,"candidate",value,sha,plan["planSha256"])
        assert snapshot==reg.get(reviewer,"candidate",1)
        assert snapshot["manifest"]["trainingEligible"] is False
        import io,zipfile,json
        from backend.studio.mock_dataset_export import write
        exported=build(reg,reviewer,"candidate",1)
        assert exported==build(reg,reviewer,"candidate",1)
        destination=tmp_path/"candidate.zip"
        written=write(reg,reviewer,"candidate",1,destination)
        assert destination.read_bytes()==exported and written["sha256"]==digest(exported)
        with zipfile.ZipFile(io.BytesIO(exported)) as z:
            assert json.loads(z.read("dataset-version.json"))==snapshot["manifest"]
            for split in ("TRAIN","VAL","TEST"):
                targets=[p for p in z.namelist() if p.startswith(split+"/targets/") and p.endswith(".json")]
                assert len(targets)==1 and json.loads(z.read(targets[0]))=={
                    "classification":{"target":[1],"supervisionMask":[1]}}
        assert reg.get(reviewer,"candidate",1)==snapshot
        with transaction(authority.db) as db:
            assert db.execute("SELECT count(*) FROM mock_dataset_group_splits").fetchone()[0]==3
        plan2=reg.preview_recipe(reviewer,"candidate",recipe(34,33,33,99),sha)
        assert plan2["items"]==plan["items"]
        with pytest.raises(ValueError,match="STALE_PREVIEW"):
            reg.freeze_recipe(reviewer,"candidate",value,sha,plan["planSha256"])
        # A failed append must preserve the existing exact manifest and locks.
        before = _registry_state(authority, session.project_id, "candidate")
        assert tuple(map(len, before)) == (1, 3, 3)
        with pytest.raises(RuntimeError, match="injected recipe publication failure"):
            reg.freeze_recipe(reviewer,"candidate",recipe(34,33,33,99),sha,plan2["planSha256"],
                              before_commit=_reject_before_publication)
        assert _registry_state(authority, session.project_id, "candidate") == before
        assert reg.get(reviewer,"candidate",1) == snapshot
        assert reg.preview_recipe(reviewer,"candidate",recipe(34,33,33,99),sha) == plan2
        second=reg.freeze_recipe(reviewer,"candidate",recipe(34,33,33,99),sha,plan2["planSha256"])
        after = _registry_state(authority, session.project_id, "candidate")
        assert tuple(map(len, after)) == (2, 3, 3)
        assert after[0][0] == before[0][0] and after[1:] == before[1:]
        assert second["manifest"]["version"]==2
        assert reg.get(reviewer,"candidate",1)==snapshot
        # A damaged preceding snapshot cannot be used for a fresh plan or freeze.
        # Simulate out-of-band corruption, not an allowed application operation.
        plan3=reg.preview_recipe(reviewer,"candidate",value,sha)
        with transaction(authority.db,write=True) as db:
            db.execute("DROP TRIGGER mock_dataset_versions_no_update")
            db.execute("UPDATE mock_dataset_versions SET manifest_sha=? WHERE project=? AND dataset_id=? AND version=2",
                       ("0"*64,session.project_id,"candidate"))
        damaged=_registry_state(authority,session.project_id,"candidate")
        with pytest.raises(ValueError,match="unavailable or corrupt"):
            reg.preview_recipe(reviewer,"candidate",value,sha)
        with pytest.raises(ValueError,match="unavailable or corrupt"):
            reg.freeze_recipe(reviewer,"candidate",value,sha,plan3["planSha256"])
        assert _registry_state(authority,session.project_id,"candidate")==damaged
        with transaction(authority.db,write=True) as db:
            db.execute("UPDATE mock_dataset_versions SET manifest_sha=? WHERE project=? AND dataset_id=? AND version=2",
                       (second["manifestSha256"],session.project_id,"candidate"))
        for table,column,key in (("mock_dataset_group_splits","group_id","groupId"),
                                 ("mock_dataset_image_splits","image_sha","imageSha256")):
            item=second["manifest"]["items"][0]
            with transaction(authority.db,write=True) as db:
                db.execute(f"DROP TRIGGER {table}_no_delete")
                db.execute(f"DELETE FROM {table} WHERE project=? AND dataset_id=? AND {column}=?",
                           (session.project_id,"candidate",item[key]))
            damaged=_registry_state(authority,session.project_id,"candidate")
            with pytest.raises(ValueError,match="RECIPE_PREVIOUS_SPLIT_LOCK_MISMATCH"):
                reg.preview_recipe(reviewer,"candidate",value,sha)
            with pytest.raises(ValueError,match="RECIPE_PREVIOUS_SPLIT_LOCK_MISMATCH"):
                reg.freeze_recipe(reviewer,"candidate",value,sha,plan3["planSha256"])
            failed_destination=tmp_path/"missing-lock.zip"
            with pytest.raises(ValueError,match="RECIPE_PREVIOUS_SPLIT_LOCK_MISMATCH"):
                write(reg,reviewer,"candidate",1,failed_destination)
            assert not failed_destination.exists()
            assert _registry_state(authority,session.project_id,"candidate")==damaged
            with transaction(authority.db,write=True) as db:
                db.execute(f"INSERT INTO {table} VALUES (?,?,?,?)",
                           (session.project_id,"candidate",item[key],item["split"]))
        assert reg.preview_recipe(reviewer,"candidate",value,sha)==plan3
        # Version 1 is not the latest snapshot. Damage must still deny append.
        with transaction(authority.db,write=True) as db:
            db.execute("UPDATE mock_dataset_versions SET manifest_sha=? WHERE project=? AND dataset_id=? AND version=1",
                       ("0"*64,session.project_id,"candidate"))
        damaged=_registry_state(authority,session.project_id,"candidate")
        with pytest.raises(ValueError,match="unavailable or corrupt"):
            reg.preview_recipe(reviewer,"candidate",value,sha)
        with pytest.raises(ValueError,match="unavailable or corrupt"):
            reg.freeze_recipe(reviewer,"candidate",value,sha,plan3["planSha256"])
        assert _registry_state(authority,session.project_id,"candidate")==damaged
        with transaction(authority.db,write=True) as db:
            db.execute("UPDATE mock_dataset_versions SET manifest_sha=? WHERE project=? AND dataset_id=? AND version=1",
                       (snapshot["manifestSha256"],session.project_id,"candidate"))
            db.execute("INSERT INTO mock_dataset_group_splits VALUES (?,?,?,?)",
                       (session.project_id,"candidate","orphan-group","TRAIN"))
        damaged=_registry_state(authority,session.project_id,"candidate")
        with pytest.raises(ValueError,match="RECIPE_ORPHAN_SPLIT_LOCKS"):
            reg.preview_recipe(reviewer,"candidate",value,sha)
        with pytest.raises(ValueError,match="RECIPE_ORPHAN_SPLIT_LOCKS"):
            reg.freeze_recipe(reviewer,"candidate",value,sha,plan3["planSha256"])
        assert _registry_state(authority,session.project_id,"candidate")==damaged
        with transaction(authority.db,write=True) as db:
            db.execute("DELETE FROM mock_dataset_group_splits WHERE project=? AND dataset_id=? AND group_id=?",
                       (session.project_id,"candidate","orphan-group"))
            db.execute("DROP TRIGGER mock_dataset_versions_no_delete")
            db.execute("DELETE FROM mock_dataset_versions WHERE project=? AND dataset_id=? AND version=1",
                       (session.project_id,"candidate"))
        damaged=_registry_state(authority,session.project_id,"candidate")
        with pytest.raises(ValueError,match="RECIPE_HISTORY_VERSION_GAP"):
            reg.preview_recipe(reviewer,"candidate",value,sha)
        with pytest.raises(ValueError,match="RECIPE_HISTORY_VERSION_GAP"):
            reg.freeze_recipe(reviewer,"candidate",value,sha,plan3["planSha256"])
        assert _registry_state(authority,session.project_id,"candidate")==damaged


def test_near_duplicate_screening_threshold_and_same_split():
    from backend.studio.cv2d_dataset_recipe import _near_duplicate_warnings
    records=[{"dhash":0},{"dhash":31},{"dhash":63},{"dhash":0}]
    items=[{"imageId":"a","split":"TRAIN"},{"imageId":"b","split":"VAL"},
           {"imageId":"c","split":"TEST"},{"imageId":"d","split":"TRAIN"}]
    expected=["NEAR_DUPLICATE_REVIEW_REQUIRED:a:TRAIN:b:VAL:distance=5",
              "NEAR_DUPLICATE_REVIEW_REQUIRED:b:VAL:c:TEST:distance=1",
              "NEAR_DUPLICATE_REVIEW_REQUIRED:b:VAL:d:TRAIN:distance=5"]
    assert _near_duplicate_warnings(records,items,lambda:None)==expected
    assert _near_duplicate_warnings(records[::-1],items[::-1],lambda:None)==expected


@pytest.mark.parametrize("profile",["CLASSIFICATION","OBJECT_DETECTION","INSTANCE_SEGMENTATION",
                                  "SEMANTIC_SEGMENTATION","ANOMALY_DETECTION","ORIENTED_BOUNDING_BOX"])
def test_physical_recipe_profile_and_independent_reader(tmp_path,profile,monkeypatch):
    import io,json,zipfile
    import numpy as np
    from PIL import Image
    from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
    from backend.studio.service import Studio
    from backend.studio.project_taxonomy import TaxonomyAuthority,TaxonomyCache
    from backend.studio.cv2d_task_policy import build_policy
    from backend.studio.cv2d_policy_authority import publish
    from backend.studio.cv2d_revision_draft import save_task_draft
    from backend.studio.source_local import register
    from backend.studio.mock_intake import MockIntake
    from backend.studio.mock_outbox import MockOutbox
    from backend.studio.mock_review import MockReview
    from backend.studio.mock_dataset import MockDatasetRegistry
    from backend.studio.mock_dataset_export import build,write
    from backend.studio.mock_dataset_delivery import MockDatasetDelivery,validate_pair
    from backend.studio.cv2d_dataset_reader import read
    from backend.studio.training_class_mapping import canonical,digest
    from backend.studio.db import transaction
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    reviewer="reviewer-plants"
    with Studio(workspace_for(authority.root,session)) as studio:
        MockIntake(studio,session,authority)
        d,t=TaxonomyAuthority(authority).current(session)
        cache=TaxonomyCache(studio,session,authority);cache.store(d,t)
        options={"classification_mode":"MULTI_LABEL"} if profile=="CLASSIFICATION" else {}
        p=build_policy(d,t,profile,domain="export",guideline_version="1",guideline_text="Review target.",**options)
        sha=publish(authority,"taxonomy-admin-plants",p)
        out=MockOutbox(studio,session,authority);review=MockReview(authority)
        for i in range(3):
            path=tmp_path/f"source-{i}.png"
            image=Image.new("RGB",(64,48))
            image.putdata([(v,v,v) for y in range(48) for x in range(64)
                           for v in [4*x if i==0 or (i==2 and y>=24) else 252-4*x]])
            image.save(path)
            asset=studio.import_file(path);identifier=asset["id"]
            studio.bind_project_taxonomy(cache,d,identifier,["PL-LEAF"])
            source=register(studio,session,authority,identifier,confirmed=True)
            authority.change_lease(session,source.task_id,0,"claim")
            obj={"id":"spot","categoryId":"PL-DAMAGE","points":[[10,10],[20,10],[20,20],[10,20]]}
            if i==1:
                from pycocotools import mask as coco_mask
                raster=np.zeros((48,64),dtype=np.uint8,order="F");raster[10:20,10:20]=1
                rle=coco_mask.encode(raster)
                obj={"id":"spot","categoryId":"PL-DAMAGE","geometryType":"MASK",
                     "maskRle":{"size":[48,64],"counts":rle["counts"].decode("ascii")}}
            objects=[obj]
            if profile=="CLASSIFICATION":
                objects=[];facts={"classStates":{"001001000":"POSITIVE"},"domainComplete":True}
            elif profile=="ANOMALY_DETECTION":
                objects=[] if i<2 else [obj]
                facts={"conditionStatus":"NORMAL" if i<2 else "ANOMALOUS",
                       "pixelTruth":"VERIFIED_EMPTY" if i<2 else "VERIFIED_COMPLETE_MASK"}
            elif profile=="SEMANTIC_SEGMENTATION":
                facts={"pixelCoverage":"FOREGROUND_ONLY" if i==0 else "WHOLE_DOMAIN"}
            else:facts={"objectCoverage":"COMPLETE","negativeConfirmed":False}
            draft=studio.save(identifier,0,objects)
            saved=save_task_draft(studio,session,authority,identifier,draft["revision"],[(p,sha,facts)])
            job=out.stage_cv2d(identifier,saved["asset"]["revision"]);receipt=out.send(job["id"])
            review.claim(reviewer,session.user_id,job["id"],receipt["receiptId"],cv2d=True)
            review.decide(reviewer,session.user_id,job["id"],receipt["receiptId"],"APPROVED","",cv2d=True)
        reg=MockDatasetRegistry(authority);value=recipe(34,33,33)
        plan=reg.preview_recipe(reviewer,"physical",value,sha)
        assert plan["counts"]=={"TRAIN":1,"VAL":1,"TEST":1} and not plan["warnings"]
        # Every profile must use the same visible Dataset Manager route.
        # Source registration/review above is fixture setup; export below is
        # real Qt pointer/keyboard input, workers and the modal recipe dialog.
        import os,time
        from pathlib import Path
        from PySide6.QtCore import Qt,QTimer
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import (QApplication,QDialog,QDialogButtonBox,
            QSpinBox,QPushButton,QMessageBox,QFileDialog)
        from desktop.dataset_manager import DatasetManagerDialog
        app=QApplication.instance() or QApplication([])
        dialog=DatasetManagerDialog(authority,reviewer)
        dialog.show();dialog.activateWindow();app.processEvents()
        actions=[]
        evidence=Path(os.environ["MLF_GUI_EVIDENCE"])/profile if os.environ.get("MLF_GUI_EVIDENCE") else None
        if evidence:evidence.mkdir(parents=True,exist_ok=True)
        def capture(name,widget=dialog):
            if evidence:assert widget.grab().save(str(evidence/f"{name}.png"))
        def wait():
            limit=time.monotonic()+60
            while dialog.job is not None and time.monotonic()<limit:
                app.processEvents();time.sleep(.01)
            assert dialog.job is None and dialog.status.text()!="Ошибка"
        original_exec=QDialog.exec
        def choose(q):
            assert q.windowTitle()=="CV2D · Dataset Split Recipe"
            errors=[]
            def fill():
                try:
                    assert q.isVisible()
                    for field,n in zip(q.findChildren(QSpinBox),(34,33,33,42)):
                        QTest.mouseClick(field,Qt.MouseButton.LeftButton)
                        field.lineEdit().selectAll()
                        QTest.keyClicks(field.lineEdit(),str(n))
                        assert field.value()==n
                    capture("recipe",q)
                    button=q.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok)
                    QTest.mouseClick(button,Qt.MouseButton.LeftButton)
                    actions.append("Recipe OK")
                except BaseException as exc:
                    errors.append(exc);q.reject()
            QTimer.singleShot(0,fill)
            result=original_exec(q)
            if errors:raise errors[0]
            return result
        monkeypatch.setattr(QDialog,"exec",choose)
        monkeypatch.setattr(QMessageBox,"question",lambda *a,**k:QMessageBox.StandardButton.Yes)
        monkeypatch.setattr(QMessageBox,"warning",lambda *a,**k:pytest.fail(str(a[-1])))
        try:
            wait();dialog.dataset_id.selectAll();QTest.keyClicks(dialog.dataset_id,"physical")
            def click(caption):
                button=next(b for b in dialog.findChildren(QPushButton) if b.accessibleName()==caption)
                assert button.isVisible() and button.isEnabled()
                QTest.mouseClick(button,Qt.MouseButton.LeftButton)
                actions.append(caption);wait()
            click("CV2D · TRAIN Pool / Split Recipe")
            assert dialog.recipe_plan[-1]==plan
            click("CV2D · Freeze проверенный рецепт")
            assert dialog.version.value()==1
            snap=reg.get(reviewer,"physical",1)
            capture("frozen")
            click("Показать выбранную версию")
            assert dialog.version.value()==1 and reg.get(reviewer,"physical",1)==snap
            gui=tmp_path/"gui.zip"
            monkeypatch.setattr(QFileDialog,"getSaveFileName",lambda *a,**k:(str(gui),"ZIP"))
            click("Экспортировать версию в ZIP")
            assert gui.read_bytes()==build(reg,reviewer,"physical",1)
            capture("exported")
            if evidence:
                (evidence/"button-actions.json").write_text(json.dumps(actions,ensure_ascii=False,indent=2)+"\n")
        finally:
            dialog.close();dialog.deleteLater();app.processEvents()
        before=_registry_state(authority,session.project_id,"physical")
        destination=tmp_path/"dataset.zip"
        written=write(reg,reviewer,"physical",1,destination)
        blob=destination.read_bytes();assert written["sha256"]==digest(blob) and blob==build(reg,reviewer,"physical",1)
        with zipfile.ZipFile(destination) as z:
            summary=read(z)
            assert summary["taskProfile"]==profile and summary["trainingEligible"] is False
            projection=json.loads(z.read("projection.json"))
            for row in projection["items"]:
                split=row["datasetItem"]["split"]
                target=json.loads(z.read(row["artifacts"][0]["path"]))
                if profile=="CLASSIFICATION":
                    assert target["classification"]=={"target":[1],"supervisionMask":[1]}
                elif profile=="OBJECT_DETECTION":
                    assert target["objects"][0]["boxXYXY"]==[10,10,20,20]
                elif profile=="INSTANCE_SEGMENTATION":
                    assert target["objects"][0]["area"]==100
                    assert target["objects"][0]["maskRle"]["size"]==[48,64]
                elif profile=="ORIENTED_BOUNDING_BOX":
                    assert np.allclose(target["objects"][0]["normalizedCorners"],
                                       [10/64,10/48,20/64,10/48,20/64,20/48,10/64,20/48])
                elif profile=="SEMANTIC_SEGMENTATION":
                    with Image.open(io.BytesIO(z.read(target["maskPath"]))) as mask:
                        pixels=np.asarray(mask);assert pixels.shape==(48,64)
                        assert np.count_nonzero((pixels>0)&(pixels!=target["ignoreIndex"]))==100
                        assert pixels[0,0]==(255 if target["pixelCoverage"]=="FOREGROUND_ONLY" else 0)
                else:
                    assert (split!="TRAIN" or target["conditionStatus"]=="NORMAL")
                    with Image.open(io.BytesIO(z.read(target["maskPath"]))) as mask:
                        assert np.asarray(mask).sum()==(100 if target["conditionStatus"]=="ANOMALOUS" else 0)
            payload={n:z.read(n) for n in z.namelist()}
        # Coordinated rehash of invalid supervision still fails the reader,
        # independently of the transport checksums.
        first=projection["items"][0]["artifacts"][0]["path"]
        bad=json.loads(payload[first]);bad["unreviewedTarget"]=True;payload[first]=canonical(bad)
        manifest=json.loads(payload["manifest.json"])
        for f in manifest["files"]:
            if f["path"]==first:f.update(sha256=digest(payload[first]),sizeBytes=len(payload[first]))
        projection["items"][0]["artifacts"][0].update(sha256=digest(payload[first]),sizeBytes=len(payload[first]))
        payload["projection.json"]=canonical(projection)
        for f in manifest["files"]:
            if f["path"]=="projection.json":f.update(sha256=digest(payload[f["path"]]),sizeBytes=len(payload[f["path"]]))
        payload["manifest.json"]=canonical(manifest)
        payload["checksums.sha256"]="".join(f"{digest(payload[n])}  {n}\n" for n in sorted(payload) if n!="checksums.sha256").encode()
        corrupt=io.BytesIO()
        with zipfile.ZipFile(corrupt,"w",compression=zipfile.ZIP_STORED) as z:
            for n,data in payload.items():z.writestr(n,data)
        with zipfile.ZipFile(corrupt) as z,pytest.raises(ValueError,match="RECIPE_READER"):
            read(z)
        delivery=MockDatasetDelivery(reg,reviewer)
        stage=delivery.stage("physical",1)
        assert stage==delivery.stage("physical",1) and stage["summary"]["taskProfile"]==profile
        assert delivery.send(stage["packageId"])["trainingEligible"] is False
        assert stage["summary"]["materialCounts"]=={"TRAIN":1,"VAL":1,"TEST":1}
        assert _registry_state(authority,session.project_id,"physical")==before and reg.get(reviewer,"physical",1)==snap
        if profile=="CLASSIFICATION":
            copies=tmp_path/"delivery";copies.mkdir()
            saved=delivery.save_files(stage["packageId"],copies)
            from pathlib import Path
            archive=Path(saved["archive"]).read_bytes();sidecar=Path(saved["summary"]).read_bytes()
            assert validate_pair(archive,sidecar,session.project_id,stage["packageId"])==stage["summary"]
            assert digest(archive)==stage["archiveSha256"] and digest(sidecar)==stage["summarySha256"]
            assert delivery.save_files(stage["packageId"],copies)==saved
            plan2=reg.preview_recipe(reviewer,"physical",value,sha)
            second=reg.freeze_recipe(reviewer,"physical",value,sha,plan2["planSha256"])
            pending=delivery.stage("physical",2)
            assert pending["state"]=="STAGED" and second["manifest"]["version"]==2
            before=_registry_state(authority,session.project_id,"physical")
        # Historical snapshot remains readable but cannot authorize a new
        # projection after its pinned policy is superseded.
        changed=build_policy(d,t,profile,domain="export",guideline_version="2",guideline_text="Revised target.",**options)
        publish(authority,"taxonomy-admin-plants",changed,expected_sha=sha)
        rejected=tmp_path/"stale.zip"
        with pytest.raises(ValueError,match="POLICY_NOT_CURRENT"):write(reg,reviewer,"physical",1,rejected)
        assert not rejected.exists() and not list(tmp_path.glob(".mlf-dataset-*"))
        if profile=="CLASSIFICATION":
            with pytest.raises(ValueError,match="POLICY_NOT_CURRENT"):delivery.send(pending["packageId"])
            assert delivery.preview(pending["packageId"])["state"]=="STAGED"
        assert _registry_state(authority,session.project_id,"physical")==before
