"""Draft v1 route adapter. DTOs and permissions must be confirmed against server OpenAPI."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json

from .rest_transport import identifier


@dataclass(frozen=True)
class ServerIdentity:
    server_instance_id: str
    tenant_id: str
    user_id: str

    @classmethod
    def from_session(cls, data):
        if not isinstance(data,dict):
            raise ValueError("Session object required")
        try:
            return cls(*(identifier(data[key]) for key in ("serverInstanceId","tenantId","userId")))
        except KeyError:
            raise ValueError("Incomplete server identity") from None

    def workspace_key(self, origin, project_id):
        from .connection_profile import normalize_origin
        values = ["LIVE",normalize_origin(origin),self.server_instance_id,self.tenant_id,
                  identifier(project_id),self.user_id]
        return hashlib.sha256(json.dumps(values,separators=(",",":"),ensure_ascii=True).encode()).hexdigest()


def verify_context(data, identity, project):
    if ServerIdentity.from_session(data)!=identity or data.get("projectId")!=identifier(project):
        raise PermissionError("Project context identity mismatch")
    version = identifier(data.get("contextVersion"))
    return version


class LiveApi:
    """Named routes only. Mutation bodies intentionally remain proposed-contract JSON."""
    def __init__(self,transport):
        self.transport=transport

    def _get(self,path,query=None):
        return self.transport.request("GET","/v1"+path,query=query)

    def _post(self,path,body,key,etag=None):
        return self.transport.request("POST","/v1"+path,body=body,idempotency_key=key,if_match=etag)

    def session(self):
        return self._get("/session")

    def projects(self,query=None):
        return self._get("/projects",query)

    def context(self,project):
        return self._get(f"/projects/{identifier(project)}/context")

    def tasks(self,project,query=None):
        return self._get(f"/projects/{identifier(project)}/tasks",query)

    def task(self,task):
        return self._get(f"/tasks/{identifier(task)}")

    def lease(self,task,action,body,key,etag=None):
        if action not in ("claim","renew","release"):
            raise ValueError("Invalid lease action")
        return self._post(f"/tasks/{identifier(task)}/{action}",body,key,etag)

    def assets(self,project,query=None):
        return self._get(f"/projects/{identifier(project)}/assets",query)

    def asset(self,asset,query=None):
        return self._get(f"/assets/{identifier(asset)}",query)

    def download_url(self,asset,body,key):
        return self._post(f"/assets/{identifier(asset)}/download-url",body,key)

    def register_asset(self,project,body,key):
        return self._post(f"/projects/{identifier(project)}/assets",body,key)

    def asset_upload_urls(self,asset,body,key):
        return self._post(f"/assets/{identifier(asset)}/upload-urls",body,key)

    def asset_upload_status(self,asset):
        return self._get(f"/assets/{identifier(asset)}/upload-status")

    def complete_asset(self,asset,body,key):
        return self._post(f"/assets/{identifier(asset)}/complete",body,key)

    def annotations(self,image,query=None):
        return self._get(f"/images/{identifier(image)}/annotations",query)

    def submission_history(self,project,query=None):
        return self._get(f"/projects/{identifier(project)}/submissions",query)

    def reserve_submission(self,project,body,key):
        return self._post(f"/projects/{identifier(project)}/submissions",body,key)

    def submission_upload_urls(self,submission,body,key):
        return self._post(f"/submissions/{identifier(submission)}/upload-urls",body,key)

    def submission_upload_status(self,submission):
        return self._get(f"/submissions/{identifier(submission)}/upload-status")

    def complete_submission(self,submission,body,key):
        return self._post(f"/submissions/{identifier(submission)}/complete",body,key)

    def submission(self,submission):
        return self._get(f"/submissions/{identifier(submission)}")

    def review(self,submission,body,key,etag=None):
        return self._post(f"/submissions/{identifier(submission)}/review",body,key,etag)

    def datasets(self,project,query=None):
        return self._get(f"/projects/{identifier(project)}/datasets",query)

    def create_dataset(self,project,body,key):
        return self._post(f"/projects/{identifier(project)}/datasets",body,key)

    def dataset_version(self,dataset,version):
        return self._get(f"/datasets/{identifier(dataset)}/versions/{identifier(version)}")

    def validate_dataset(self,dataset,body,key):
        return self._post(f"/datasets/{identifier(dataset)}/validate",body,key)
