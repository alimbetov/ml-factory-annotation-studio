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
    if not profile_requires_review(db,session,asset_id,revision):return None
    evidence=local_base_evidence(db,asset_id,revision)
    with transaction(authority.db) as remote:
        return require_approved(remote,session,evidence)

def status_for_work(studio,authority,session,identifier):
    """Scoped stable lookup including queue/authority states and direct SARA children."""
    authorize(session)
    if studio.workspace!=workspace_for(authority.root,session):raise PermissionError("Foreign workspace")
    with transaction(studio.db_path) as db:
        assets=db.execute("SELECT id,parent_id,parent_revision,kind FROM assets").fetchall()
        matches=[a for a in assets if work_id(session,a["id"])==identifier]
        if len(matches)!=1:raise ValueError("Unknown work ID in active workspace")
        asset=matches[0]
        def projection(a,remote):
            rev=latest_revision(db,a["id"])
            jobs=db.execute("""SELECT id,revision,state FROM semantic_outbox
                WHERE asset_id=? ORDER BY revision""",(a["id"],)).fetchall()
            return dict(workId=work_id(session,a["id"]),fileId=a["id"],
                parentFileId=a["parent_id"],parentRevision=a["parent_revision"],
                revision=rev["revision"] if rev else 0,localStatus=rev["status"] if rev else "UNLABELED",
                submissions=[dict(operationId=j["id"],revision=j["revision"],localState=j["state"],
                    authority=authority_receipt(remote,session,j["id"])) for j in jobs])
        with transaction(authority.db) as remote:
            result=projection(asset,remote)
            result["augmentations"]=[projection(a,remote) for a in assets if a["parent_id"]==asset["id"]
                                     and a["kind"]=="AUGMENTED_IMAGE"]
            return result
