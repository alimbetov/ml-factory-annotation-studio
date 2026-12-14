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
