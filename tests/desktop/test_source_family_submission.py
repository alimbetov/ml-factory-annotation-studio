"""Source family selection, exact revision, review barrier, and actual dataset ZIP."""
import io,json,zipfile
import pytest
from backend.studio.mock_catalog import open_mock_catalog,workspace_for
from backend.studio.mock_outbox import MockOutbox
from backend.studio.mock_review import MockReview
from backend.studio.mock_dataset import MockDatasetRegistry
from backend.studio.mock_dataset_export import build
from backend.studio.source_family_submission import SourceFamilySubmission
from backend.studio.service import DesktopStudio
from scripts.seed_sara_mock import seed

def test_family_marks_review_retry_and_dataset(tmp_path):
    root=tmp_path/"family";fixture=seed(root)
    authority=open_mock_catalog(root,{})
    session=authority.session("annotator-b","plants")
    pending=fixture["cases"][2]
    reviewer="reviewer-plants"
    with DesktopStudio(workspace_for(root,session)) as studio:
        outbox=MockOutbox(studio,session,authority)
        outbox.local_sara_generation=True
        service=SourceFamilySubmission(outbox)
        base=studio.get_asset(pending["assetId"])
        plan=studio.inspect_rotation_profile(base["id"],base["revision"],"LIGHT")
        children=studio.augment_rotation_profile(base["id"],base["revision"],"LIGHT",
                    confirmation_token=plan["confirmationToken"])
        from backend.studio.project_taxonomy import TaxonomyCache,TaxonomyAuthority
        cache=TaxonomyCache(studio,session,authority)
        descriptor,raw=TaxonomyAuthority(authority).current(session)
        cache.store(descriptor,raw)
        approved=[]
        for child in children:
            studio.set_material_categories(cache,child["id"],child["revision"],["PL-LEAF"])
            current=studio.get_asset(child["id"])
            approved.append(studio.approve_mock(child["id"],current["revision"],coverage_confirmed=True))
        source,rows=service.inventory(approved[0]["id"])
        assert source==pending["sourceAssetId"]
        assert len(rows)==5 and all(c["parentId"]==base["id"] for c in approved)
        with pytest.raises(ValueError):service.replace_marks(source,{base["id"]:base["revision"]+1})
        chosen={a["id"]:a["revision"] for a in [base,*approved]}
        service.replace_marks(source,chosen)
        assert all(service.marks()[k]==v for k,v in chosen.items())
        results=service.send_marked(source,chosen)
        assert sum(r["status"]=="ACCEPTED" for r in results)==1
        assert sum(r["status"]=="BLOCKED" for r in results)==3
        assert sum(bool(a["lastError"]) for a in service.inventory(source)[1])==3
        review=MockReview(authority)
        review.claim(reviewer,session.user_id,pending["operationId"],pending["receiptId"])
        review.decide(reviewer,session.user_id,pending["operationId"],pending["receiptId"],"APPROVED","Synthetic")
        results=service.send_marked(source,chosen)
        assert all(r["status"]=="ACCEPTED" for r in results)
        repeated=service.send_marked(source,chosen)
        assert repeated==results
        for row in results:
            if row["assetId"]==base["id"]:continue
            review.claim(reviewer,session.user_id,row["operationId"],row["receiptId"])
            review.decide(reviewer,session.user_id,row["operationId"],row["receiptId"],"APPROVED","Synthetic")
        refs=[(session.user_id,r["operationId"]) for r in results]
        import json
        with transaction_archive(authority,review,reviewer,session,results[0]) as metadata:
            group=metadata["groupId"]
        registry=MockDatasetRegistry(authority)
        with pytest.raises(ValueError,match="SARA_TRAIN_ONLY"):
            registry.create(reviewer,"source-family",0,refs,{group:"TEST"})
        version=registry.create(reviewer,"source-family",0,refs,{group:"TRAIN"})
        assert not version["manifest"]["trainingEligible"]
        raw=build(registry,reviewer,"source-family",1)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            assert {"instances.json","taxonomy.json","dataset-version.json","qc-report.json","manifest.json","checksums.sha256","TRAIN/instances.json","VAL/instances.json","TEST/instances.json"}<=set(z.namelist())
            assert len(json.loads(z.read("TRAIN/instances.json"))["images"])==4
            assert not json.loads(z.read("VAL/instances.json"))["images"]
            assert not json.loads(z.read("TEST/instances.json"))["images"]
            assert all(i["width"]==i["height"]==512 for i in json.loads(z.read("instances.json"))["images"])
    with DesktopStudio(workspace_for(root,session)) as studio:
        service=SourceFamilySubmission(MockOutbox(studio,session,authority))
        assert service.marks()==chosen
        assert all(a["review"]=="APPROVED" for a in service.inventory(source)[1] if a["marked"])

from contextlib import contextmanager
@contextmanager
def transaction_archive(authority,review,reviewer,session,row):
    _,raw=review.preview(reviewer,session.user_id,row["operationId"])
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        yield json.loads(z.read("metadata.json"))

def test_family_dialog_actual_qt(tmp_path):
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt
    from desktop.source_family_dialog import SourceFamilyDialog
    root=tmp_path/"family-ui";fixture=seed(root)
    authority=open_mock_catalog(root,{})
    session=authority.session("annotator-b","plants")
    app=QApplication.instance() or QApplication([])
    with DesktopStudio(workspace_for(root,session)) as studio:
        service=SourceFamilySubmission(MockOutbox(studio,session,authority))
        base=fixture["cases"][0]
        dialog=SourceFamilyDialog(service,base["assetId"])
        try:
            dialog.show();app.processEvents()
            assert dialog.tree.topLevelItemCount()==1
            assert dialog.tree.topLevelItem(0).childCount()==1
            dialog.select_all(True)
            assert dialog.selected()=={base["assetId"]:base["revision"]}
            dialog.commit(False)
            assert service.marks()=={base["assetId"]:base["revision"]}
        finally:dialog.close()
