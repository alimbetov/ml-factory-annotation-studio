"""Scope-isolated LIVE directory reservation, not a Studio/UI admission."""
from pathlib import Path
import json
import os
import tempfile
from filelock import FileLock
from .exchange_context import verify_active
from .connection_profile import normalize_origin

def reserve_live_workspace(root,api,context):
    verify_active(api,context)
    root=Path(root).expanduser().resolve()
    root.mkdir(parents=True,exist_ok=True)
    mode=root/"live-v1"
    if mode.is_symlink():raise PermissionError("Unsafe LIVE directory")
    mode.mkdir(exist_ok=True)
    directory=mode/context.scope_key
    scope={"mode":"LIVE","origin":normalize_origin(context.origin),
           "serverInstanceId":context.identity.server_instance_id,
           "tenantId":context.identity.tenant_id,"userId":context.identity.user_id,
           "projectId":context.project_id}
    raw=json.dumps(scope,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode()
    with FileLock(str(mode/("."+context.scope_key+".lock"))):
        if directory.is_symlink():raise PermissionError("Unsafe LIVE workspace")
        marker=directory/"scope.json"
        if directory.exists():
            if not marker.is_file() or marker.is_symlink():raise PermissionError("Unbound LIVE workspace")
            with marker.open("rb") as f:
                if f.read(8193)!=raw:raise PermissionError("LIVE workspace scope mismatch")
        else:
            directory.mkdir(mode=0o700)
            # If interrupted before publication, fail closed; never adopt unknown data.
            with marker.open("xb") as f:
                f.write(raw);f.flush();os.fsync(f.fileno())
    return directory
