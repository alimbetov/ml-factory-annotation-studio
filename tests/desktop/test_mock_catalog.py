"""Mock authority and transactional acquisition negative tests."""
from dataclasses import replace

import pytest

from backend.studio.mock_catalog import (
    MockCatalog, MockSession, projects_for, workspace_for,
    ensure_mapping, mapped_asset, mapping_hook, verify_bytes,
)
from backend.studio.service import Studio


def test_scopes_and_permission(tmp_path):
    authority = MockCatalog(tmp_path)
    a = MockSession("annotator-a", "plants")
    b = MockSession("annotator-b", "plants")
    c = MockSession("annotator-a", "industrial")
    denied = MockSession("annotator-b", "industrial")
    assert len(projects_for(a.user_id)) == 2
    assert len({workspace_for(tmp_path, s) for s in (a, b, c)}) == 3
    with pytest.raises(PermissionError):
        authority.list_sources(denied)
    with pytest.raises(PermissionError):
        workspace_for(tmp_path, denied)
    source = authority.list_sources(a)[0]
    with pytest.raises(PermissionError):
        authority.download(c, source)


def test_catalog_filter_and_pagination(tmp_path):
    catalog = MockCatalog(tmp_path)
    session = MockSession("annotator-a", "plants")
    sources = catalog.list_sources(session)
    assert len(sources) == 3
    assert catalog.list_sources(session, "secondary") == sources[1:2]
    assert catalog.list_sources(session, media="VIDEO") == sources[2:]
    assert catalog.list_sources(session, offset=1, limit=1) == sources[1:2]
    assert catalog.list_sources(session, offset=3) == ()


def test_lease_cas_expiration_and_restart(tmp_path):
    now = [1000.0]
    catalog = MockCatalog(tmp_path, clock=lambda: now[0])
    a = MockSession("annotator-a", "plants")
    b = MockSession("annotator-b", "plants")
    source = catalog.list_sources(a)[0]
    task = source.task_id
    with pytest.raises(PermissionError):
        catalog.download(a, source)
    lease = catalog.change_lease(a, task, 0, "claim")
    assert lease["revision"] == 1
    with pytest.raises(ValueError, match="CONFLICT"):
        catalog.change_lease(b, task, 0, "claim")
    with pytest.raises(PermissionError):
        catalog.change_lease(b, task, 1, "claim")
    with pytest.raises(PermissionError):
        catalog.change_lease(b, task, 1, "release")
    catalog = MockCatalog(tmp_path, clock=lambda: now[0])
    assert catalog.lease(a, task) == lease
    assert catalog.download(a, source)
    renewed = catalog.change_lease(a, task, 1, "renew")
    assert renewed["revision"] == 2
    now[0] += 901
    with pytest.raises(PermissionError):
        catalog.download(a, source)
    with pytest.raises(PermissionError):
        catalog.change_lease(a, task, 2, "renew")
    catalog.change_lease(b, task, 2, "claim")
    assert catalog.download(b, source)
    assert catalog.change_lease(b, task, 3, "release")["owner"] is None


def test_exact_hash_and_atomic_source_mapping(tmp_path):
    authority = MockCatalog(tmp_path)
    session = MockSession("annotator-a", "plants")
    source = authority.list_sources(session)[0]
    authority.change_lease(session, source.task_id, 0, "claim")
    data = authority.download(session, source)
    with pytest.raises(ValueError, match="mismatch"):
        verify_bytes(source, data + b"corruption")
    with pytest.raises(ValueError, match="mismatch"):
        authority.download(session, replace(source, sha256="0"*64))
    path = tmp_path / source.name
    path.write_bytes(data)
    workspace = workspace_for(tmp_path, session)
    with Studio(workspace) as studio:
        ensure_mapping(studio)
        before = len(studio.list_assets())
        with pytest.raises(ValueError, match="changed"):
            studio.import_file(path, on_import=mapping_hook(session, replace(source, sha256="0"*64)))
        assert len(studio.list_assets()) == before
        assert mapped_asset(studio, session, source) is None
        asset = studio.import_file(path, on_import=mapping_hook(session, source))
        assert mapped_asset(studio, session, source) == asset["id"]
        with pytest.raises(Exception):
            studio.import_file(path, on_import=mapping_hook(session, source))
        assert len(studio.list_assets()) == before + 1
    with Studio(workspace) as studio:
        ensure_mapping(studio)
        assert mapped_asset(studio, session, source) == asset["id"]
