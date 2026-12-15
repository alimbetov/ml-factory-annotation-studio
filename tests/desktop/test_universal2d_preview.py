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
