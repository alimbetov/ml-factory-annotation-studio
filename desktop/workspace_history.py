"""Read-only identity/history adapters; no LIVE admission or outbox mutation."""
from dataclasses import dataclass
from datetime import datetime
from .api_contract import WireDto
from .live_api import ServerIdentity
from .exchange_context import verify_active,require
from .exchange_repositories import LiveProjectRepository
from .rest_transport import identifier

@dataclass(frozen=True)
class AccountView:
    identity:ServerIdentity
    username:str|None
    display_name:str|None
    organization:str|None
    roles:tuple[str,...]

def account(api,expected=None):
    raw=WireDto.parse("Session",api.session().data).as_dict()
    identity=ServerIdentity.from_session(raw)
    if expected is not None and identity!=expected:raise PermissionError("Session identity changed")
    return AccountView(identity,raw.get("username"),raw.get("displayName"),raw.get("organizationName"),tuple(raw.get("roles",[])))

class LiveHistoryRepository:
    def __init__(self,api,context):self.api,self.context=api,context
    def recovery(self):
        from .connection_recovery import ScopedReadRecovery
        return ScopedReadRecovery(self.context.scope_key+":"+self.context.version,self.history)

    def history(self):
        verify_active(self.api,self.context)
        scope=self.context.scope_fields()
        # An older accepted receipt can legitimately have an older contextVersion.
        scope.pop("contextVersion")
        rows=[];operations=set();receipts=set();remote=set();cursors=set();cursor=None
        for _ in range(100):
            page=WireDto.parse("SubmissionHistoryPage",self.api.submission_history(self.context.project_id,
                   {"limit":100,**({"cursor":cursor} if cursor else {})}).data).as_dict()
            for item in page["items"]:
                if any(item[k]!=v for k,v in scope.items()):raise PermissionError("History scope mismatch")
                datetime.fromisoformat(item["submittedAt"].replace("Z","+00:00"))
                require(item["operationId"] not in operations and item["receiptId"] not in receipts and item["remoteId"] not in remote,"Duplicate history identity")
                operations.add(item["operationId"]);receipts.add(item["receiptId"]);remote.add(item["remoteId"])
                require(len({f["path"] for f in item["files"]})==len(item["files"]) and bool(item["files"]),"Invalid history files")
                rows.append(item)
                require(len(rows)<=10000,"History inventory limit")
            cursor=page.get("nextCursor")
            if cursor is None:
                verify_active(self.api,self.context)
                account(self.api,self.context.identity)
                return tuple(rows)
            require(cursor not in cursors,"Repeated history cursor")
            cursors.add(cursor)
        raise ValueError("History pagination limit")

def compare_receipt(history_item,receipt):
    """Pure comparison, no promotion or retry; caller supplies validated same-scope receipt."""
    h=WireDto.parse("SubmissionHistoryItem",history_item).as_dict()
    r=WireDto.parse("SubmissionReceipt",receipt).as_dict()
    fields=("serverInstanceId","tenantId","userId","projectId","contextVersion","operationId","remoteId","receiptId","manifestDigest")
    if any(h[k]!=r[k] for k in fields) or sorted(h["files"],key=lambda f:f["path"])!=sorted(r["files"],key=lambda f:f["path"]):
        raise ValueError("History receipt conflict")
    return "MATCHED"

def remote_projects(api,identity):
    return LiveProjectRepository(api,identity).projects()


def mock_history(authority,session):
    """Simulated server authority, independent of the local workspace/outbox."""
    import json
    from backend.studio.db import transaction
    from backend.studio.mock_catalog import authorize
    authority.check_member(session)
    with transaction(authority.db) as db:
        available=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='semantic_mock_receipts'").fetchone()
        if not available:return ()
        rows=db.execute("""SELECT r.operation_id,r.receipt,r.manifest_sha,r.archive_sha,
                d.receipt_id AS decision_receipt,d.manifest_sha AS decision_manifest,d.archive_sha AS decision_archive,
                d.decision,d.comment,d.reviewer,c.reviewer AS claimant,c.receipt_id AS claim_receipt,c.claimed_at
                FROM semantic_mock_receipts r LEFT JOIN semantic_review_decisions d
                ON d.project=r.project AND d.user_id=r.user_id AND d.operation_id=r.operation_id
                LEFT JOIN semantic_review_claims c ON c.project=r.project AND c.user_id=r.user_id AND c.operation_id=r.operation_id
                WHERE r.project=? AND r.user_id=?""",(session.project_id,session.user_id))
        from backend.studio.mock_review import REVIEWERS
        result=[]
        for row in rows:
            receipt=json.loads(row["receipt"])
            require(receipt["mode"]=="MOCK" and receipt["status"]=="MOCK_ACCEPTED"
                    and receipt["projectId"]==session.project_id and receipt["userId"]==session.user_id
                    and receipt["operationId"]==row["operation_id"]
                    and receipt["manifestDigest"]==row["manifest_sha"] and receipt["archiveSha256"]==row["archive_sha"],"MOCK history identity mismatch")
            if row["decision"]:
                require(row["decision_receipt"]==receipt["receiptId"] and row["decision_manifest"]==row["manifest_sha"]
                        and row["decision_archive"]==row["archive_sha"],"MOCK review receipt mismatch")
            if row["claimant"]:
                require(row["claim_receipt"]==receipt["receiptId"] and REVIEWERS.get(row["claimant"])==session.project_id,"MOCK review claim mismatch")
            if row["reviewer"]:
                require(REVIEWERS.get(row["reviewer"])==session.project_id,"MOCK reviewer scope mismatch")
            result.append(dict(receipt,reviewStatus=row["decision"] or ("IN_REVIEW" if row["claimant"] else "PENDING_REVIEW"),
                               reviewComment=row["comment"],reviewer=row["reviewer"] or row["claimant"],claimedAt=row["claimed_at"]))
        return tuple(sorted(result,key=lambda r:(r["createdAt"],r["operationId"]),reverse=True))
