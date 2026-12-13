"""Draft authenticated exchange context. Not an OIDC implementation or LIVE admission."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import hashlib
import json

from .connection_profile import normalize_origin
from .live_api import ServerIdentity, verify_context
from .rest_transport import identifier
from backend.studio.project_taxonomy import Descriptor, parse_snapshot


def require(condition, message):
    if not condition:
        raise ValueError(message)


def key_for(*values):
    return hashlib.sha256(json.dumps(values,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()


def data(response):
    value = response.data
    require(isinstance(value,dict),"Expected API response object")
    return value


@dataclass(frozen=True)
class ExchangeContext:
    origin: str
    identity: ServerIdentity
    project_id: str
    version: str
    capabilities: frozenset
    raw_policy: str
    storage_origins: frozenset
    taxonomy_descriptor: Descriptor
    taxonomy_bytes: bytes

    @property
    def scope_key(self):
        return self.identity.workspace_key(self.origin,self.project_id)

    def require_capability(self, capability):
        if capability not in self.capabilities:
            raise PermissionError("Required project capability unavailable")

    def scope_fields(self):
        return {"serverInstanceId":self.identity.server_instance_id,"tenantId":self.identity.tenant_id,
                "userId":self.identity.user_id,"projectId":self.project_id,"contextVersion":self.version}


def project_entries(api):
    """Bounded cursor iteration; first request retains existing fixture API shape."""
    from .api_contract import WireDto
    seen=set();cursors=set();result=[];cursor=None
    for _ in range(100):
        response=api.projects() if cursor is None else api.projects({"cursor":cursor,"limit":100})
        page=WireDto.parse("ProjectPage",data(response)).as_dict()
        for item in page["items"]:
            key=identifier(item["projectId"])
            require(key not in seen,"Duplicate project")
            seen.add(key);result.append(item)
            require(len(result)<=10000,"Project list limit")
        cursor=page.get("nextCursor")
        if cursor is None:return tuple(result)
        require(cursor not in cursors,"Repeated project cursor")
        cursors.add(cursor)
    raise ValueError("Project pagination limit")


def load_context(api, origin, project_id, *, approved_storage_origins):
    """Requires externally authenticated API. Strict draft response shape; no secrets persisted.

    Project list and context must both authorize selection. Storage allowlist is
    intersection with a separately configured trusted deployment allowlist.
    Embedded taxonomy UTF-8 string preserves exact bytes for hash verification.
    Project pagination is bounded; server agreement remains pending.
    """
    origin = normalize_origin(origin)
    project_id = identifier(project_id)
    identity = ServerIdentity.from_session(data(api.session()))
    ids = [item["projectId"] for item in project_entries(api)]
    if project_id not in ids:
        raise PermissionError("Project not authorised")
    context = data(api.context(project_id))
    version = verify_context(context,identity,project_id)
    if ServerIdentity.from_session(data(api.session()))!=identity:
        raise PermissionError("Authenticated identity changed during context load")
    capabilities = context.get("capabilities")
    require(isinstance(capabilities,list) and len(capabilities)<=256,"Missing capabilities")
    capabilities = frozenset(identifier(x) for x in capabilities)
    policy = context.get("rawPolicy")
    require(policy in ("REQUIRED","OPTIONAL","DERIVED_ONLY"),"Unknown raw policy")
    offered = context.get("storageOrigins")
    require(isinstance(offered,list) and 0<len(offered)<=32,"Missing storage allowlist")
    offered = frozenset(normalize_origin(x) for x in offered)
    trusted = frozenset(normalize_origin(x) for x in approved_storage_origins)
    require(offered <= trusted,"Server advertised unapproved storage origin")
    taxonomy = context.get("taxonomy")
    require(isinstance(taxonomy,dict),"Missing taxonomy")
    text = taxonomy.get("utf8")
    require(isinstance(text,str),"Missing exact taxonomy bytes")
    raw = text.encode("utf-8")
    descriptor = Descriptor(project_id,identifier(taxonomy.get("taxonomyId")),
                            identifier(taxonomy.get("version")),taxonomy.get("sha256"),taxonomy.get("sizeBytes"))
    require(type(descriptor.size) is int,"Invalid taxonomy length")
    parse_snapshot(descriptor,raw)
    return ExchangeContext(origin,identity,project_id,version,capabilities,policy,offered,descriptor,raw)


def verify_active(api,context):
    """Reject stale scope before an operation; authentication remains server-owned."""
    if ServerIdentity.from_session(data(api.session())) != context.identity:
        raise PermissionError("Authenticated identity changed")
    current = data(api.context(context.project_id))
    if verify_context(current,context.identity,context.project_id) != context.version:
        raise PermissionError("Project context changed")
    if (current.get("rawPolicy") != context.raw_policy or
            frozenset(current.get("capabilities",[])) != context.capabilities or
            frozenset(normalize_origin(x) for x in current.get("storageOrigins",[])) != context.storage_origins):
        raise PermissionError("Project policy changed")
    tax = current.get("taxonomy",{})
    if (tax.get("taxonomyId"),tax.get("version"),tax.get("sha256"),tax.get("sizeBytes")) != (
            context.taxonomy_descriptor.taxonomy_id,context.taxonomy_descriptor.version,
            context.taxonomy_descriptor.sha256,context.taxonomy_descriptor.size):
        raise PermissionError("Project taxonomy changed")
