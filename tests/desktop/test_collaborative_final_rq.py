"""Independent authority races on real archives; test-only second reviewer identity."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from backend.studio.db import transaction
from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for
from backend.studio.mock_outbox import MockOutbox
from backend.studio.mock_review import MockReview, REVIEWERS
from backend.studio.service import Studio
from backend.studio.team_lead import TeamLead
from test_mock_outbox import prepare, read_archive


@pytest.mark.parametrize("action", ["claim", "decide"])
def test_same_project_reviewer_race(tmp_path, monkeypatch, action):
    # No new production identity or UI role; the second identity is scoped to this test.
    monkeypatch.setitem(REVIEWERS, "reviewer-plants-race", "plants")
    authority=MockCatalog(tmp_path/"authority")
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        asset,_,_=prepare(studio,authority,session)
        outbox=MockOutbox(studio,session,authority)
        job=outbox.stage(asset["id"],asset["revision"])
        frozen=read_archive(studio,job["id"])
        receipt=outbox.send(job["id"])
    reviewers=("reviewer-plants","reviewer-plants-race")
    decisions=("APPROVED","CHANGES_REQUESTED")
    comments=("","Correct boundary")
    services=[MockReview(MockCatalog(authority.root)) for _ in reviewers]
    gate=Barrier(2,timeout=30)
    original=MockReview.preview
    def synchronized_preview(self,*args):
        result=original(self,*args)
        gate.wait()
        return result
    def compete(i):
        service=services[i]
        try:
            if action=="claim":
                row=service.claim(reviewers[i],session.user_id,job["id"],receipt["receiptId"])
            else:
                row=service.decide(reviewers[i],session.user_id,job["id"],receipt["receiptId"],decisions[i],comments[i])
            return i,row
        except ValueError as exc:
            expected="Review claim conflict" if action=="claim" else "Review already decided"
            assert expected in str(exc)
            return i,None
    with monkeypatch.context() as patch:
        patch.setattr(MockReview,"preview",synchronized_preview)
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes=list(pool.map(compete,range(2)))
    assert sum(row is not None for _,row in outcomes)==1
    winner,row=next((i,row) for i,row in outcomes if row is not None)
    loser=1-winner
    service=MockReview(MockCatalog(authority.root))
    args=(session.user_id,job["id"],receipt["receiptId"])
    if action=="claim":
        assert service.claim(reviewers[winner],*args)==row
        with pytest.raises(ValueError,match="Review claim conflict"):
            service.decide(reviewers[loser],*args,decisions[loser],comments[loser])
        row=service.decide(reviewers[winner],*args,decisions[winner],comments[winner])
    assert service.decide(reviewers[winner],*args,decisions[winner],comments[winner])==row
    with pytest.raises(ValueError,match="Review already decided"):
        service.decide(reviewers[loser],*args,decisions[loser],comments[loser])
    with pytest.raises(ValueError,match="Review already decided"):
        service.decide(reviewers[winner],*args,decisions[loser],comments[loser])
    with pytest.raises(ValueError,match="Unknown"):
        service.preview("reviewer-industrial",session.user_id,job["id"])
    assert service.preview(reviewers[winner],session.user_id,job["id"])==(receipt,frozen)
    with transaction(authority.db) as db:
        assert db.execute("SELECT count(*) FROM semantic_review_decisions").fetchone()[0]==1
        assert db.execute("SELECT count(*) FROM semantic_review_claims").fetchone()[0]==int(action=="claim")
        assert db.execute("SELECT count(*) FROM semantic_mock_receipts").fetchone()[0]==1


@pytest.mark.parametrize("ordering", ["revoke_before_commit","commit_before_revoke"])
def test_revoke_submit_ordering(tmp_path,monkeypatch,ordering):
    from backend.studio import mock_outbox
    authority=MockCatalog(tmp_path/"authority")
    session=MockSession("annotator-a","plants")
    with Studio(workspace_for(authority.root,session)) as studio:
        asset,source,lease=prepare(studio,authority,session)
        outbox=MockOutbox(studio,session,authority)
        job=outbox.stage(asset["id"],asset["revision"])
        frozen=read_archive(studio,job["id"])
        original=mock_outbox.validate
        def revoke():
            TeamLead(MockCatalog(authority.root),"reviewer-plants").set_member(session.user_id,False)
        with ThreadPoolExecutor(max_workers=1) as pool:
            if ordering=="revoke_before_commit":
                def validate_then_revoke(*args,**kwargs):
                    result=original(*args,**kwargs)
                    pool.submit(revoke).result(timeout=30)
                    return result
                monkeypatch.setattr(mock_outbox,"validate",validate_then_revoke)
                with pytest.raises((PermissionError,ValueError),match="проект недоступен"):
                    outbox.send(job["id"])
                with transaction(authority.db) as db:
                    assert db.execute("SELECT count(*) FROM semantic_mock_receipts").fetchone()[0]==0
            else:
                receipt=outbox.send(job["id"],after_authority_commit=lambda:pool.submit(revoke).result(timeout=30))
                assert MockReview(authority).preview("reviewer-plants",session.user_id,job["id"])==(receipt,frozen)
                with transaction(authority.db) as db:
                    assert db.execute("SELECT count(*) FROM semantic_mock_receipts").fetchone()[0]==1
        with pytest.raises(PermissionError):
            outbox.send(job["id"])
        with pytest.raises(PermissionError):
            authority.change_lease(session,source.task_id,lease["revision"],"renew")
        with transaction(authority.db) as db:
            row=db.execute("SELECT owner,revision,expires FROM leases WHERE project=? AND task=?",("plants",source.task_id)).fetchone()
            assert tuple(row)==(None,lease["revision"]+1,0.0)
