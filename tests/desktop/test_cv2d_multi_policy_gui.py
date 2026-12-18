"""Six published profiles, one immutable evidence set, real Qt selection and MOCK authority."""
import json
import pytest
from PySide6.QtWidgets import QApplication
from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
from backend.studio.service import Studio
from backend.studio.project_taxonomy import TaxonomyAuthority
from backend.studio.cv2d_task_policy import build_policy,PROFILES
from backend.studio.cv2d_policy_authority import publish,list_current
from backend.studio.cv2d_preview import preview_tasks
from backend.studio.cv2d_revision_draft import save_task_draft
from backend.studio.mock_outbox import MockOutbox
from backend.studio.mock_review import MockReview
from backend.studio.training_class_mapping import digest
from desktop.cv2d_task_dialog import TaskFactsDialog
from test_universal2d_submission import make

def test_six_profiles_one_reviewed_evidence_set(tmp_path):
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        identifier,rev,p,admin=make(tmp_path,studio,session,authority)
        publish(authority,admin,p)
        draft=studio.save(identifier,rev,[{"id":"spot","categoryId":"PL-DAMAGE","points":[[10,10],[20,10],[20,20],[10,20]]}])
        d,t=TaxonomyAuthority(authority).current(session)
        for profile in PROFILES:
            if profile=="CLASSIFICATION":continue
            raw=build_policy(d,t,profile,domain="geometry-qc",guideline_version="1",guideline_text="Review saved geometry.")
            publish(authority,admin,raw)
        policies=list_current(authority,session)
        assert len(policies)==6
        dialog=TaskFactsDialog(policies)
        try:
            for i,(sha,policy) in enumerate(policies):
                dialog.selector.setCurrentIndex(i);dialog.include.setChecked(True)
                profile=policy["taskProfile"]
                if profile=="CLASSIFICATION":
                    dialog.classes["001001000"].setCurrentText("POSITIVE")
                    dialog.fields["domainComplete"].setChecked(True)
                elif profile=="SEMANTIC_SEGMENTATION":
                    dialog.fields["pixelCoverage"].setCurrentText("FOREGROUND_ONLY")
                elif profile=="ANOMALY_DETECTION":
                    dialog.fields["conditionStatus"].setCurrentText("ANOMALOUS")
                    dialog.fields["pixelTruth"].setCurrentText("VERIFIED_COMPLETE_MASK")
                else:
                    dialog.fields["objectCoverage"].setCurrentText("COMPLETE")
            dialog.selector.setCurrentIndex(0)
            claims=dialog.claims()
            assert len(claims)==6 and len({c[1] for c in claims})==6
            reports=preview_tasks(studio,session,authority,identifier,draft["revision"],claims)
            assert {r["taskProfile"] for r in reports}==set(PROFILES)
            assert all(r["result"]["status"]=="CANDIDATE_READY" and not r["result"]["trainingEligible"] for r in reports)
            assert studio.get_asset(identifier)["revision"]==draft["revision"]
            result=save_task_draft(studio,session,authority,identifier,draft["revision"],claims)
            assert len(result["results"])==6
            out=MockOutbox(studio,session,authority)
            job=out.stage_cv2d(identifier,result["asset"]["revision"])
            docs=out.preview(job["id"])["documents"]
            assert len(docs["task-evidence.json"]["entries"])==6
            assert set(docs["task-policies.json"])=={c[1] for c in claims}
            receipt=out.send(job["id"])
            review=MockReview(authority)
            review.claim("reviewer-plants",session.user_id,job["id"],receipt["receiptId"],cv2d=True)
            assert review.decide("reviewer-plants",session.user_id,job["id"],receipt["receiptId"],"APPROVED","",cv2d=True)["decision"]=="APPROVED"
            assert studio.get_asset(identifier)["status"]=="DRAFT"
        finally:dialog.close()


def test_mock_admin_configures_task_policy_without_changing_taxonomy(tmp_path,monkeypatch):
    from PySide6.QtWidgets import QDialog,QMessageBox
    from desktop.client_shell import TaxonomyAdminDialog
    from desktop.cv2d_task_dialog import TaskPolicyAdminDialog
    from backend.studio.cv2d_policy_authority import admin_inventory
    from backend.studio.db import transaction
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    admin="taxonomy-admin-plants"
    descriptor,raw=TaxonomyAuthority(authority).current(session)
    assert not list_current(authority,session)
    with pytest.raises(PermissionError):
        admin_inventory(authority,session.user_id)
    monkeypatch.setattr(QMessageBox,"question",lambda *a,**k:QMessageBox.StandardButton.Yes)
    observed=[]
    def configure(dialog):
        assert isinstance(dialog,TaskPolicyAdminDialog)
        assert dialog.profile.currentText()=="SEMANTIC_SEGMENTATION"
        if observed:
            dialog.existing.setCurrentIndex(1)
            assert dialog.guideline.toPlainText()=="Review tissue regions."
            dialog.version.setText("2")
            dialog.guideline.setPlainText("Review revised tissue regions.")
        else:
            dialog.domain.setText("tissue")
            dialog.scope.setCurrentText("SUBTREE")
            dialog.root.setCurrentIndex(dialog.root.findData("002000000"))
            dialog.guideline.setPlainText("Review tissue regions.")
        dialog.preview_button.click()
        assert dialog.publish_button.isEnabled(),dialog.preview.toPlainText()
        candidate,previous=dialog.pending
        assert previous==(observed[-1] if observed else None)
        assert len(list_current(authority,session))==(1 if observed else 0)
        dialog.publish_button.click()
        observed.append(digest(candidate))
        assert dialog.result()==QDialog.DialogCode.Accepted
        return dialog.result()
    monkeypatch.setattr(TaskPolicyAdminDialog,"exec",configure)
    window=TaxonomyAdminDialog(authority)
    try:
        window.identity.setCurrentText(admin)
        window.policy_settings.click()
        window.policy_settings.click()
        assert len(observed)==2 and observed[0]!=observed[1]
        current=list_current(authority,session)
        assert len(current)==1 and current[0][0]==observed[1]
        assert current[0][1]["scopeCategoryCode"]=="002000000"
        assert {c["category_code"] for c in current[0][1]["classes"]}=={"002001000","002002000"}
        assert TaxonomyAuthority(authority).current(session)==(descriptor,raw)
        assert not list_current(authority,MockSession("annotator-a","industrial"))
        with transaction(authority.db) as db:
            assert db.execute("SELECT COUNT(*) FROM cv2d_policy_versions WHERE project='plants'").fetchone()[0]==2
    finally:window.close()
