"""Internal generation selection for the existing offline MOCK R9 authority.

A successful existing exclusive fork is the generation commit. Failed or
cancelled forks do not advance the managed head. No external pointer/DDL.
"""
import re
import uuid
from contextlib import contextmanager

from filelock import FileLock
from .authority_recovery import _directory, _key, _scope_paths
from .cv2d_keypoint_bootstrap import managed_root
from .cv2d_keypoint_storage import _selected_pair, _verified_revision, resolve_keypoint_head
from .cv2d_revision_draft import _context
from .cv2d_keypoint_policy import PROFILE, EVIDENCE_SET_VERSION, INTENT_EVIDENCE_VERSION, MASK_EVIDENCE_VERSION
from .cv2d_keypoint_publication import _receipt, _wire_policy, _build
from .db import transaction
from .mock_catalog import MEMBERS, MockSession
from .training_class_mapping import json_object, require


def latest(base):
    base = _directory(base)
    require(re.fullmatch("[0-9a-f]{64}",base.name) is not None and base.is_dir(),
            "KEYPOINT_MANAGED_ROOT_REQUIRED")
    pattern = re.compile(re.escape(base.name)+r"\.g([0-9]{8})$")
    generations = {}
    for path in base.parent.iterdir():
        match = pattern.fullmatch(path.name)
        if match:
            n = int(match[1])
            require(n > 0 and _directory(path).is_dir(),"KEYPOINT_MANAGED_GENERATION")
            generations[n] = _directory(path)
    require(sorted(generations)==list(range(1,len(generations)+1)),
            "KEYPOINT_MANAGED_GENERATION_GAP")
    return generations.get(len(generations),base), len(generations)


@contextmanager
def current(base,source):
    base = _directory(base)
    with FileLock(str(base.parent/("."+base.name+".lock")),timeout=0):
        head, number = latest(base)
        require(head==_directory(source),"KEYPOINT_MANAGED_HEAD_CHANGED: reopen material")
        yield head,number


def advance(base,source,operation):
    """Serialize publication and preserve every earlier verified generation."""
    base=_directory(base)
    with current(base,source) as (head,number):
        require(number < 99999999,"KEYPOINT_MANAGED_GENERATION_LIMIT")
        target=base.parent/(base.name+f".g{number+1:08d}")
        result=operation(head,target)
        require(_directory(result["destination"])==target and target.is_dir(),"KEYPOINT_MANAGED_PUBLICATION")
        return result


def revision_status(root,session,identifier,number,sha):
    """Read exact saved policies and accepted operation. No role is synthesized."""
    with _selected_pair(root,session) as (studio,authority,descriptor,taxonomy):
        with transaction(studio.db_path) as db:
            asset,revision,provenance=_context(studio,db,session,authority,identifier,number,descriptor,taxonomy)
            evidence,pins,_=_verified_revision(db,session,authority,identifier,revision,provenance,
                                              descriptor,taxonomy,sha)
            with transaction(authority.db) as remote:
                policies=[]
                for key,raw in sorted(pins.items()):
                    policy=json_object(raw)
                    if policy["taskProfile"]!=PROFILE:continue
                    active=remote.execute("""SELECT sha FROM cv2d_policy_current
                        WHERE project=? AND profile=? AND domain=?""",
                        (session.project_id,PROFILE,policy["domain"])).fetchone()
                    policies.append(dict(sha=key,raw=raw,domain=policy["domain"],
                        current=active["sha"] if active else None,definition=policy["landmarkDefinitions"]))
                rows=db.execute("""SELECT id FROM semantic_outbox WHERE asset_id=? AND revision=?
                    AND state='ACCEPTED'""",(identifier,number)).fetchall()
                require(len(rows)<=1,"KEYPOINT_MANAGED_AMBIGUOUS_RECEIPT")
                receipt=decision=claim=None
                if rows:
                    _,receipt=_receipt(remote,session,rows[0]["id"])
                    key=(session.project_id,session.user_id,rows[0]["id"])
                    claim=remote.execute("""SELECT reviewer FROM semantic_review_claims
                        WHERE project=? AND user_id=? AND operation_id=?""",key).fetchone()
                    decision=remote.execute("""SELECT decision,reviewer FROM semantic_review_decisions
                        WHERE project=? AND user_id=? AND operation_id=?""",key).fetchone()
                    from .cv2d_keypoint_publication import REVOKE_ACTION
                    revoked=remote.execute("SELECT 1 FROM team_events WHERE project=? AND action=? AND target=?",
                                           (session.project_id,REVOKE_ACTION,rows[0]["id"])).fetchone()
                    state="REVOKED" if revoked else decision["decision"] if decision else "IN_REVIEW" if claim else "PENDING_REVIEW"
                else:state="DRAFT"
                return dict(identifier=identifier,name=asset["name"],revision=number,evidenceSha256=sha,
                    policies=policies,receipt=receipt,state=state,
                    reviewer=decision["reviewer"] if decision else claim["reviewer"] if claim else None)


def entries(authority,project,*,checkpoint=lambda:None):
    """Discover only app-managed current heads in the selected MOCK project."""
    parent=_directory(authority.root).parent/(authority.root.name+"-keypoints")
    if not parent.exists():return []
    parent=_directory(parent)
    result=[]
    for base in sorted(parent.iterdir()):
        checkpoint()
        if not re.fullmatch("[0-9a-f]{64}",base.name):continue
        root,_=latest(base)
        paths=_scope_paths(root)
        for user,projects in MEMBERS.items():
            if project not in projects:continue
            session=MockSession(user,project)
            if _key(user,project) not in paths:continue
            with _selected_pair(root,session) as (studio,_,_,_):
                with transaction(studio.db_path) as db:
                    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cv2d_revision_drafts'").fetchone():continue
                    rows=db.execute("""SELECT DISTINCT a.id,a.parent_id FROM assets a
                        JOIN cv2d_revision_drafts d ON d.asset_id=a.id
                        WHERE json_extract(CAST(d.evidence AS TEXT),'$.schemaVersion') IN (?,?,?)""",
                        (EVIDENCE_SET_VERSION,INTENT_EVIDENCE_VERSION,MASK_EVIDENCE_VERSION)).fetchall()
                    ids=[r["id"] for r in rows if managed_root(authority,session,r["id"])==base]
                    if not ids:continue
                    require(len(ids)==1,"KEYPOINT_MANAGED_ANCHOR")
                    anchor=ids[0]
                    selected=[r["id"] for r in rows if r["id"]==anchor or r["parent_id"]==anchor]
            for identifier in selected:
                checkpoint()
                number,sha=resolve_keypoint_head(root,session,identifier)
                status=revision_status(root,session,identifier,number,sha)
                result.append(dict(status,base=base,root=root,session=session,anchor=anchor))
    return result


def submit_current(base,root,session,identifier,number,sha,policy_sha,**callbacks):
    from .cv2d_keypoint_publication import submit_snapshot
    status=revision_status(root,session,identifier,number,sha)
    require(status["receipt"] is None,"KEYPOINT_ALREADY_SUBMITTED")
    require(policy_sha in {p["sha"] for p in status["policies"]},"KEYPOINT_WIRE_POLICY")
    return advance(base,root,lambda source,dest:submit_snapshot(source,dest,owner=session.user_id,
        offline=True,session=session,identifier=identifier,number=number,evidence_sha=sha,
        policy_sha=policy_sha,operation_id=str(uuid.uuid4()),**callbacks))


def review_preview(entry):
    """Rebuild the exact reviewed wire and match the accepted receipt."""
    root,session=entry["root"],entry["session"]
    receipt=entry["receipt"]
    require(receipt is not None,"KEYPOINT_RECEIPT_REQUIRED")
    with _selected_pair(root,session) as (_,authority,_,_):
        with transaction(authority.db) as db:
            row,stored=_receipt(db,session,receipt["operationId"])
            raw=row["archive"]
    require(stored==receipt and _build(root,session,entry["identifier"],entry["revision"],
            entry["evidenceSha256"],_wire_policy(raw))==raw,"KEYPOINT_REVIEW_STALE")
    return raw

def publish_current_policy(entry,administrator,policy_sha,**callbacks):
    from .cv2d_keypoint_publication import publish_policy_snapshot
    session=entry["session"]
    root=entry["root"]
    status=revision_status(root,session,entry["identifier"],entry["revision"],entry["evidenceSha256"])
    policies=[p for p in status["policies"] if p["sha"]==policy_sha]
    require(len(policies)==1 and policies[0]["current"]!=policy_sha,"KEYPOINT_POLICY_ALREADY_CURRENT")
    policy=policies[0]
    from .project_taxonomy import TAXONOMY_ADMINS
    require(TAXONOMY_ADMINS.get(administrator)==session.project_id,"KEYPOINT_ADMIN_SCOPE")
    return advance(entry["base"],root,lambda source,dest:publish_policy_snapshot(
        source,dest,owner=administrator,offline=True,administrator=administrator,
        raw=policy["raw"],expected_sha=policy["current"],**callbacks))


def review_current(entry,reviewer,decision=None,comment="",**callbacks):
    from .cv2d_keypoint_publication import review_snapshot
    review_preview(entry)
    session=entry["session"]
    receipt=entry["receipt"]
    return advance(entry["base"],entry["root"],lambda source,dest:review_snapshot(
        source,dest,owner=reviewer,offline=True,session=session,operation_id=receipt["operationId"],
        receipt_id=receipt["receiptId"],reviewer=reviewer,decision=decision,comment=comment,**callbacks))


def validate_live_anchor(authority,entry):
    """Reject stale material/taxonomy against the ordinary MOCK project."""
    from .mock_catalog import workspace_for
    from .db import preview_readonly_scope
    from .cv2d_keypoint_bootstrap import reopen_mock_keypoints
    session=entry["session"]
    with preview_readonly_scope(),transaction(workspace_for(authority.root,session)/"studio.sqlite3") as db:
        row=db.execute("SELECT MAX(revision) FROM annotation_revisions WHERE asset_id=?",(entry["anchor"],)).fetchone()
        require(row[0] is not None and db.execute("""SELECT 1 FROM assets a WHERE a.id=?
            AND NOT EXISTS (SELECT 1 FROM discarded_assets d WHERE d.asset_id=a.id)""",(entry["anchor"],)).fetchone(),
                "KEYPOINT_MANAGED_LIVE_MATERIAL_MISSING")
        legacy_revision=row[0]
    root,*_=reopen_mock_keypoints(authority,session,entry["anchor"],legacy_revision)
    require(root==entry["root"],"KEYPOINT_MANAGED_HEAD_CHANGED")

def revoke_current(entry,reviewer,reason,**callbacks):
    from .cv2d_keypoint_publication import revoke_approval_snapshot
    require(entry["state"]=="APPROVED","KEYPOINT_APPROVAL_REQUIRED")
    review_preview(entry)
    session=entry["session"]
    receipt=entry["receipt"]
    return advance(entry["base"],entry["root"],lambda source,dest:revoke_approval_snapshot(
        source,dest,owner=reviewer,offline=True,session=session,operation_id=receipt["operationId"],
        receipt_id=receipt["receiptId"],reviewer=reviewer,reason=reason,**callbacks))
