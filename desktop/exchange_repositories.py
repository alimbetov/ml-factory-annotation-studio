"""Narrow common repository views. MOCK is never promoted to LIVE authority.

Read-only catalog/dataset/queue abstractions; mutations remain in existing
mode-specific services until their semantic contracts agree. No LIVE UI admission.
"""
from dataclasses import dataclass
from typing import Protocol
import json
from .api_contract import WireDto
from .exchange_context import project_entries,verify_active,require
from .exchange_download import SourceRef
from .live_api import ServerIdentity
from .rest_transport import identifier
from backend.studio.project_taxonomy import Descriptor,TaxonomyAuthority,parse_snapshot
from backend.studio.mock_catalog import projects_for
from backend.studio.mock_dataset import MockDatasetRegistry

@dataclass(frozen=True)
class ProjectView:
    project_id:str
    name:str|None

@dataclass(frozen=True)
class AssetView:
    source_id:str
    version:int
    media_type:str
    size_bytes:int
    sha256:str
    task_id:str|None
    display_name:str|None

@dataclass(frozen=True)
class QueueView:
    mode:str
    operation_id:str
    state:str
    receipt_id:str|None
    receipt_status:str|None

@dataclass(frozen=True)
class DatasetVersionView:
    mode:str
    dataset_id:str
    version:str
    manifest_sha256:str
    status:str

class ProjectRepository(Protocol):
    def projects(self)->tuple[ProjectView,...]: ...

class AssetRepository(Protocol):
    def assets(self)->tuple[AssetView,...]: ...

class TaxonomyRepository(Protocol):
    def current(self)->tuple[Descriptor,bytes]: ...

class SubmissionRepository(Protocol):
    def jobs(self)->tuple[QueueView,...]: ...

class DatasetRepository(Protocol):
    def version(self,dataset_id:str,version:str)->DatasetVersionView: ...

def assert_scope(raw,context):
    if any(raw.get(k)!=v for k,v in context.scope_fields().items()):
        raise PermissionError("Repository project scope mismatch")

class MockProjectRepository:
    def __init__(self,user):self.user=user
    def projects(self):
        return tuple(ProjectView(i,n) for i,n in projects_for(self.user))

class LiveProjectRepository:
    def __init__(self,api,identity):self.api,self.identity=api,identity
    def projects(self):
        if ServerIdentity.from_session(self.api.session().data)!=self.identity:
            raise PermissionError("Session identity changed")
        result=tuple(ProjectView(x["projectId"],x.get("name")) for x in project_entries(self.api))
        if ServerIdentity.from_session(self.api.session().data)!=self.identity:
            raise PermissionError("Session identity changed")
        return result

class MockAssetRepository:
    def __init__(self,authority,session):self.authority,self.session=authority,session
    def assets(self):
        # Only the existing remote MOCK fixture catalog; no local intake enumeration.
        return tuple(AssetView(s.id,s.version,s.media_type,s.size,s.sha256,s.task_id,s.name)
                     for s in self.authority.list_sources(self.session,limit=100))

class LiveAssetRepository:
    def __init__(self,api,context):self.api,self.context=api,context
    def assets(self):
        verify_active(self.api,self.context)
        result=[];seen=set();cursors=set();cursor=None
        for _ in range(100):
            query={"limit":100,**({"cursor":cursor} if cursor else {})}
            page=WireDto.parse("AssetPage",self.api.assets(self.context.project_id,query).data).as_dict()
            for raw in page["items"]:
                assert_scope(raw,self.context)
                key=(raw["sourceId"],raw["version"])
                require(key not in seen,"Duplicate asset version")
                seen.add(key)
                # Catalog visibility is not download authorization.
                result.append(AssetView(*key,raw["mediaType"],raw["sizeBytes"],raw["sha256"],
                                        raw.get("taskId"),raw.get("displayName")))
                require(len(result)<=10000,"Asset catalog limit")
            cursor=page.get("nextCursor")
            if cursor is None:
                verify_active(self.api,self.context)
                return tuple(result)
            require(cursor not in cursors,"Repeated asset cursor")
            cursors.add(cursor)
        raise ValueError("Asset pagination limit")

class MockTaxonomyRepository:
    def __init__(self,authority,session):self.authority,self.session=authority,session
    def current(self):
        descriptor,raw=TaxonomyAuthority(self.authority).current(self.session)
        parse_snapshot(descriptor,raw)
        return descriptor,raw

class LiveTaxonomyRepository:
    def __init__(self,api,context):self.api,self.context=api,context
    def current(self):
        verify_active(self.api,self.context)
        parse_snapshot(self.context.taxonomy_descriptor,self.context.taxonomy_bytes)
        return self.context.taxonomy_descriptor,self.context.taxonomy_bytes

class MockSubmissionRepository:
    def __init__(self,outbox):self.outbox=outbox
    def jobs(self):
        result=[]
        for row in self.outbox.jobs():
            receipt=json.loads(row["receipt"]) if row["receipt"] else None
            # Never expose simulated acceptance as a server receipt.
            result.append(QueueView("MOCK",row["id"],row["state"],
                       receipt.get("receiptId") if receipt else None,
                       "MOCK_ACCEPTED" if receipt else None))
        return tuple(result)

class LiveSubmissionRepository:
    def __init__(self,outbox):self.outbox=outbox
    def jobs(self):
        result=[]
        for row in self.outbox.jobs():
            if row["kind"]!="SUBMISSION":continue
            receipt=row["receipt"]
            if receipt is not None:
                require(row["state"]=="ACCEPTED" and receipt["status"]=="ACCEPTED" and
                        receipt["operationId"]==row["operationId"] and receipt["remoteId"]==row["remoteId"],
                        "Stored submission receipt mismatch")
            result.append(QueueView("LIVE",row["operationId"],row["state"],
                       receipt["receiptId"] if receipt else None,
                       receipt["status"] if receipt else None))
        return tuple(result)

class MockDatasetRepository:
    def __init__(self,authority,reviewer):self.registry=MockDatasetRegistry(authority);self.reviewer=reviewer
    def version(self,dataset_id,version):
        identifier(dataset_id)
        require(isinstance(version,str) and version.isascii() and version.isdecimal() and
                0<len(version)<=16 and str(int(version))==version and int(version)>0,"Invalid MOCK version")
        snapshot=self.registry.get(self.reviewer,dataset_id,int(version))
        require(snapshot["manifest"]["mode"]=="MOCK","Unexpected MOCK dataset mode")
        return DatasetVersionView("MOCK",dataset_id,version,snapshot["manifestSha256"],"MOCK_SNAPSHOT")

class LiveDatasetRepository:
    def __init__(self,api,context):self.api,self.context=api,context
    def version(self,dataset_id,version):
        verify_active(self.api,self.context)
        raw=WireDto.parse("DatasetVersion",self.api.dataset_version(identifier(dataset_id),identifier(version)).data).as_dict()
        assert_scope(raw,self.context)
        require(raw["datasetId"]==dataset_id and raw["version"]==version,"Dataset identity mismatch")
        return DatasetVersionView("LIVE",dataset_id,version,raw["manifestDigest"],raw["status"])
