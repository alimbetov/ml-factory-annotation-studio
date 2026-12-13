"""Shared, narrow task/catalog read and lease gateway. Not UI wiring or server admission."""
from dataclasses import dataclass
from typing import Protocol
from .rest_transport import identifier
from .exchange_context import verify_active, key_for
from .api_contract import WireDto

@dataclass(frozen=True)
class LeaseView:
    task_id: str
    owner: str | None
    revision: int
    expires: float

    @classmethod
    def parse(cls,task,value):
        v=WireDto.parse("Lease",value).as_dict()
        return cls(identifier(task),v["owner"],v["revision"],v["expires"])

@dataclass(frozen=True)
class TaskView:
    task_id: str
    source_ids: tuple[str,...]
    lease: LeaseView

class TaskRepository(Protocol):
    def list_tasks(self) -> tuple[TaskView,...]: ...
    def lease(self,task_id:str) -> LeaseView: ...
    def change_lease(self,task_id:str,expected:int,action:str) -> LeaseView: ...

class MockTaskRepository:
    def __init__(self,authority,session):
        self.authority,self.session=authority,session

    def list_tasks(self):
        # Existing MOCK fixture catalog; local intake tasks remain available by ID.
        grouped={}
        for source in self.authority.list_sources(self.session,limit=100):
            grouped.setdefault(source.task_id,[]).append(source.id)
        return tuple(TaskView(t,tuple(ids),self.lease(t)) for t,ids in grouped.items())

    def lease(self,task_id):
        return LeaseView.parse(task_id,self.authority.lease(self.session,task_id))

    def change_lease(self,task_id,expected,action):
        if type(expected) is not int or expected<0:raise ValueError("Invalid expected revision")
        return LeaseView.parse(task_id,self.authority.change_lease(self.session,task_id,expected,action))

class LiveTaskRepository:
    def __init__(self,api,context):
        self.api,self.context=api,context

    def _task(self,value,task_id=None):
        v=WireDto.parse("Task",value).as_dict()
        if any(v[k]!=x for k,x in self.context.scope_fields().items()) or (task_id is not None and v["taskId"]!=task_id):
            raise PermissionError("Task scope/identity mismatch")
        return TaskView(v["taskId"],tuple(v["sourceIds"]),LeaseView.parse(v["taskId"],v["lease"]))

    def list_tasks(self):
        verify_active(self.api,self.context)
        result=[];seen=set();cursors=set();cursor=None
        for _ in range(100):
            page=WireDto.parse("TaskPage",self.api.tasks(self.context.project_id,
                 {"limit":100,**({"cursor":cursor} if cursor else {})}).data).as_dict()
            for raw in page["items"]:
                item=self._task(raw)
                if item.task_id in seen:raise ValueError("Duplicate task")
                seen.add(item.task_id);result.append(item)
                if len(result)>10000:raise ValueError("Task list limit")
            cursor=page.get("nextCursor")
            if cursor is None:return tuple(result)
            if cursor in cursors:raise ValueError("Repeated task cursor")
            cursors.add(cursor)
        raise ValueError("Task pagination limit")

    def lease(self,task_id):
        verify_active(self.api,self.context)
        return self._task(self.api.task(identifier(task_id)).data,task_id).lease

    def change_lease(self,task_id,expected,action):
        if action not in ("claim","renew","release") or type(expected) is not int or expected<0:
            raise ValueError("Invalid lease mutation")
        verify_active(self.api,self.context)
        task_id=identifier(task_id)
        body={"contextVersion":self.context.version,"expectedRevision":expected}
        # Proposed lease revision ETag format, subject to server agreement.
        response=self.api.lease(task_id,action,body,key_for(self.context.scope_key,task_id,expected,action),f'"revision-{expected}"')
        lease=self._task(response.data,task_id).lease
        if lease.revision!=expected+1:raise ValueError("Unexpected lease revision")
        return lease
