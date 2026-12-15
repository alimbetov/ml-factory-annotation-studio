"""Review-gated new mlH915 MOCK operations. Historical archive replay is unchanged."""
import json
import uuid
from .db import transaction, latest_revision
from .mock_catalog import authorize, workspace_for
from .mlh915 import mock_profile

WORK_NAMESPACE=uuid.UUID("d5447205-d59a-41e8-9a1b-9d8c31fc7307")

def work_id(session, asset_id):
    authorize(session)
    if not isinstance(asset_id,str) or not asset_id:
        raise ValueError("Invalid file identity")
    return str(uuid.uuid5(WORK_NAMESPACE,json.dumps(
        [session.project_id,session.user_id,asset_id],ensure_ascii=False,separators=(",",":"))))

def _table(db,name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(name,)).fetchone() is not None

def authority_receipt(db,session,operation):
    """Read status without loading archive blobs; verify scoped identity and decision hashes."""
    authorize(session)
    if not _table(db,"semantic_mock_receipts"):return None
    row=db.execute("""SELECT receipt,manifest_sha,archive_sha FROM semantic_mock_receipts
        WHERE project=? AND user_id=? AND operation_id=?""",
        (session.project_id,session.user_id,operation)).fetchone()
    if row is None:return None
    r=json.loads(row["receipt"])
    if (r["projectId"],r["userId"],r["operationId"],r["status"],r["manifestDigest"],r["archiveSha256"])!=(
        session.project_id,session.user_id,operation,"MOCK_ACCEPTED",row["manifest_sha"],row["archive_sha"]):
        raise ValueError("Review receipt identity mismatch")
    decision=db.execute("""SELECT * FROM semantic_review_decisions
        WHERE project=? AND user_id=? AND operation_id=?""",
        (session.project_id,session.user_id,operation)).fetchone() if _table(db,"semantic_review_decisions") else None
    if decision is not None:
        from .mock_review import REVIEWERS
        if (decision["receipt_id"],decision["manifest_sha"],decision["archive_sha"])!=(
            r["receiptId"],r["manifestDigest"],r["archiveSha256"]) or REVIEWERS.get(decision["reviewer"])!=session.project_id:
            raise ValueError("Review decision identity mismatch")
    claim=db.execute("""SELECT * FROM semantic_review_claims WHERE project=? AND user_id=? AND operation_id=?""",
        (session.project_id,session.user_id,operation)).fetchone() if _table(db,"semantic_review_claims") else None
    if claim is not None:
        from .mock_review import REVIEWERS
        if claim["receipt_id"]!=r["receiptId"] or REVIEWERS.get(claim["reviewer"])!=session.project_id:
            raise ValueError("Review claim identity mismatch")
    newer=db.execute("""SELECT 1 FROM semantic_mock_receipts WHERE project=? AND user_id=?
        AND json_extract(receipt,'$.assetId')=? AND CAST(json_extract(receipt,'$.revision') AS INTEGER)>? LIMIT 1""",
        (session.project_id,session.user_id,r["assetId"],r["revision"])).fetchone()
    return dict(r,workId=work_id(session,r["assetId"]),
        reviewStatus=decision["decision"] if decision is not None else ("IN_REVIEW" if claim is not None else "PENDING_REVIEW"),
        reviewComment=decision["comment"] if decision is not None else None,
        reviewer=decision["reviewer"] if decision is not None else (claim["reviewer"] if claim is not None else None),
        claimedAt=claim["claimed_at"] if claim is not None else None,superseded=bool(newer))

def require_approved(db,session,evidence):
    r=authority_receipt(db,session,evidence["baseOperationId"])
    if r is None or (r["assetId"],r["revision"],r["receiptId"],r["archiveSha256"])!=(
        evidence["baseImageId"],evidence["baseRevision"],evidence["baseReceiptId"],evidence["baseArchiveSha256"]):
        raise ValueError("SARA_TEAM_LEAD_RECEIPT_MISMATCH")
    if r["superseded"]:raise ValueError("SARA_TEAM_LEAD_BASE_SUPERSEDED")
    if r["reviewStatus"]!="APPROVED":
        raise ValueError("SARA_TEAM_LEAD_APPROVAL_REQUIRED: "+r["reviewStatus"])
    return r

def profile_requires_review(db,session,asset_id,revision):
    row=db.execute("""SELECT project_id,taxonomy_id FROM semantic_revision_bindings
        WHERE asset_id=? AND revision=?""",(asset_id,revision)).fetchone()
    return row is not None and row["project_id"]==session.project_id and mock_profile(row["project_id"],row["taxonomy_id"]) is not None

def local_base_evidence(db,asset_id,revision):
    current=latest_revision(db,asset_id)
    if current is None or current["revision"]!=revision or current["status"]!="APPROVED":
        raise ValueError("SARA_TEAM_LEAD_BASE_STALE")
    row=db.execute("""SELECT id,receipt,archive_sha,manifest_sha FROM semantic_outbox
        WHERE asset_id=? AND revision=? AND state='ACCEPTED'""",(asset_id,revision)).fetchone()
    if row is None or not row["receipt"]:
        raise ValueError("SARA_TEAM_LEAD_APPROVAL_REQUIRED: NOT_SUBMITTED")
    receipt=json.loads(row["receipt"])
    if (receipt["operationId"],receipt["assetId"],receipt["revision"],receipt["archiveSha256"],receipt["manifestDigest"])!=(
        row["id"],asset_id,revision,row["archive_sha"],row["manifest_sha"]):
        raise ValueError("SARA_TEAM_LEAD_RECEIPT_MISMATCH")
    return dict(baseOperationId=row["id"],baseImageId=asset_id,baseRevision=revision,
                baseReceiptId=receipt["receiptId"],baseArchiveSha256=row["archive_sha"])

def require_local_approved(db,authority,session,asset_id,revision):
    authority.check_member(session)
    if not profile_requires_review(db,session,asset_id,revision):return None
    evidence=local_base_evidence(db,asset_id,revision)
    with transaction(authority.db) as remote:
        task=db.execute("SELECT task_id FROM semantic_outbox WHERE id=?",(evidence["baseOperationId"],)).fetchone()
        authority._check_task_access(remote,session,task["task_id"])
        return require_approved(remote,session,evidence)

def status_for_work(studio,authority,session,identifier):
    """Scoped stable lookup; authority-only receipts do not require a local file."""
    authorize(session)
    if studio.workspace!=workspace_for(authority.root,session):raise PermissionError("Foreign workspace")
    with transaction(studio.db_path) as db:
        assets={a["id"]:a for a in db.execute("SELECT id,parent_id,parent_revision,kind FROM assets")}
        with transaction(authority.db) as remote:
            authority_rows={}
            if _table(remote,"semantic_mock_receipts"):
                for row in remote.execute("""SELECT operation_id,receipt FROM semantic_mock_receipts
                    WHERE project=? AND user_id=?""",(session.project_id,session.user_id)):
                    receipt=json.loads(row["receipt"])
                    authority_rows.setdefault(receipt["assetId"],[]).append(row["operation_id"])
            matches=[a for a in set(assets)|set(authority_rows) if work_id(session,a)==identifier]
            if len(matches)!=1:raise ValueError("Unknown work ID in active workspace")
            asset_id=matches[0]
            def projection(key):
                a=assets.get(key)
                rev=latest_revision(db,key) if a is not None else None
                jobs={j["id"]:j for j in db.execute("""SELECT id,revision,state,manifest_sha,archive_sha
                    FROM semantic_outbox WHERE asset_id=?""",(key,))}
                submissions=[]
                for op in set(jobs)|set(authority_rows.get(key,[])):
                    j=jobs.get(op);r=authority_receipt(remote,session,op)
                    if r is not None and (r["assetId"]!=key or (j is not None and
                            (r["revision"],r["manifestDigest"],r["archiveSha256"])!=(j["revision"],j["manifest_sha"],j["archive_sha"]))):
                        raise ValueError("Work receipt conflict")
                    if j is not None and j["state"]=="ACCEPTED" and r is None:
                        raise ValueError("Accepted operation lacks authority receipt")
                    submissions.append(dict(operationId=op,revision=j["revision"] if j is not None else r["revision"],
                        localState=j["state"] if j is not None else "NO_LOCAL_COPY",authority=r))
                submissions.sort(key=lambda s:(s["revision"],s["operationId"]))
                return dict(workId=work_id(session,key),fileId=key,
                    parentFileId=a["parent_id"] if a is not None else None,
                    parentRevision=a["parent_revision"] if a is not None else None,
                    revision=rev["revision"] if rev else max((s["revision"] for s in submissions),default=0),
                    localStatus=rev["status"] if rev else ("UNLABELED" if a is not None else "NO_LOCAL_COPY"),
                    submissions=submissions)
            result=projection(asset_id)
            result["augmentations"]=[projection(a["id"]) for a in assets.values()
                if a["parent_id"]==asset_id and a["kind"]=="AUGMENTED_IMAGE"]
            return result
