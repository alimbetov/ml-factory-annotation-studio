"""Candidate preview and cancellation tests, not physical desktop UAT."""
import pytest
from PySide6.QtWidgets import QApplication
from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
from backend.studio.service import Studio
from backend.studio.cv2d_policy_authority import publish,list_current
from backend.studio.cv2d_preview import preview_task
from backend.studio.cv2d_revision_draft import save_task_draft
from backend.studio.training_class_mapping import digest
from backend.studio.cv2d_geometry import semantic_mask
from desktop.cv2d_task_dialog import TaskFactsDialog
from desktop.jobs import JobControl,JobCancelled
from test_universal2d_submission import make


def test_task_controls_preview_read_only_and_cancelled_save(tmp_path):
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,rev,p,admin=make(tmp_path,studio,session,authority)
        publish(authority,admin,p)
        dialog=TaskFactsDialog(list_current(authority,session))
        assert dialog.claims()[0][2]["classStates"]=={"001001000":"UNKNOWN"}
        dialog.classes["001001000"].setCurrentText("POSITIVE")
        dialog.fields["domainComplete"].setChecked(True)
        claims=dialog.claims()
        report=preview_task(studio,session,authority,identifier,rev,claims)
        assert report["result"]["status"]=="CANDIDATE_READY"
        assert report["image"].startswith(b"\x89PNG")
        assert studio.get_asset(identifier)["revision"]==rev
        ctl=JobControl();ctl.cancel()
        with pytest.raises(JobCancelled):
            save_task_draft(studio,session,authority,identifier,rev,claims,before_commit=ctl.publish)
        assert studio.get_asset(identifier)["revision"]==rev
        dialog.close()


def test_semantic_chunk_cancellation():
    ctl=JobControl();calls=[]
    def checkpoint():
        calls.append(1)
        if len(calls)==3:ctl.cancel()
        ctl.checkpoint()
    obj={"id":"a","categoryId":"class-1","points":[[0,0],[2048,0],[2048,2048],[0,2048]]}
    with pytest.raises(JobCancelled):
        semantic_mask([obj],2048,2048,{"class-1":1},checkpoint=checkpoint)
    assert len(calls)==3


@pytest.mark.parametrize("profile,facts",[
    ("OBJECT_DETECTION",{"objectCoverage":"COMPLETE","negativeConfirmed":False}),
    ("ORIENTED_BOUNDING_BOX",{"objectCoverage":"COMPLETE","negativeConfirmed":False}),
    ("SEMANTIC_SEGMENTATION",{"pixelCoverage":"FOREGROUND_ONLY"})])
def test_visual_qc_from_saved_geometry(tmp_path,profile,facts):
    import io
    from PIL import Image
    from backend.studio.project_taxonomy import TaxonomyAuthority
    from backend.studio.cv2d_task_policy import build_policy
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,rev,_,admin=make(tmp_path,studio,session,authority)
        obj={"id":"spot","categoryId":"PL-DAMAGE",
             "points":[[10,10],[20,10],[20,20],[10,20]]}
        draft=studio.save(identifier,rev,[obj])
        d,t=TaxonomyAuthority(authority).current(session)
        policy=build_policy(d,t,profile,domain="geometry-qc",guideline_version="1",
                            guideline_text="Review object geometry.")
        sha=publish(authority,admin,policy)
        report=preview_task(studio,session,authority,identifier,draft["revision"],
                            [(policy,sha,facts)])
        assert report["result"]["status"]=="CANDIDATE_READY"
        with Image.open(io.BytesIO(report["image"])) as rendered:
            assert rendered.size==(64,48)
            assert rendered.getpixel((10,10))!=(10,20,30)
        if profile=="OBJECT_DETECTION":
            assert report["boxes"][0]["geometry"]["cocoXYWH"]==[10.0,10.0,10.0,10.0]
        elif profile=="ORIENTED_BOUNDING_BOX":
            assert report["boxes"][0]["geometry"]["area"]==pytest.approx(100)
        else:
            assert report["result"]["details"]["ignorePixels"]==64*48-100
            assert any(row["label"]=="IGNORE" for row in report["result"]["previewLegend"])
        assert studio.get_asset(identifier)["revision"]==draft["revision"]

def test_preview_rejects_revision_superseded_during_render(tmp_path,monkeypatch):
    from backend.studio import cv2d_preview as module
    from backend.studio.service import ConflictError
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,rev,policy,admin=make(tmp_path,studio,session,authority)
        sha=publish(authority,admin,policy)
        claims=[(policy,sha,{"classStates":{"001001000":"POSITIVE"},"domainComplete":True})]
        original=module._render
        def supersede(*args,**kwargs):
            report=original(*args,**kwargs)
            studio.save(identifier,rev,[])
            return report
        monkeypatch.setattr(module,"_render",supersede)
        with pytest.raises(ConflictError):
            preview_task(studio,session,authority,identifier,rev,claims)
        assert studio.get_asset(identifier)["revision"]==rev+1
