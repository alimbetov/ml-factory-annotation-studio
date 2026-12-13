"""TAX-R1A parser/cache and donor compatibility acceptance candidates."""
import hashlib
import json
from dataclasses import replace

import pytest

from backend.studio.db import transaction
from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for
from backend.studio.project_taxonomy import (
    fixture_snapshot, parse_snapshot, TaxonomyCache, preview_legacy_categories,
)
from backend.studio.service import Studio


def encode(descriptor, snapshot):
    data = json.dumps(snapshot, ensure_ascii=False).encode("utf-8")
    return replace(descriptor, sha256=hashlib.sha256(data).hexdigest(), size=len(data)), data


def test_scoped_cache_immutable_restart(tmp_path):
    authority = MockCatalog(tmp_path)
    plants = MockSession("annotator-a", "plants")
    industrial = MockSession("annotator-a", "industrial")
    descriptor, raw = fixture_snapshot(plants)
    foreign, foreign_raw = fixture_snapshot(industrial)
    assert descriptor.taxonomy_id != foreign.taxonomy_id
    workspace = workspace_for(tmp_path, plants)
    with Studio(workspace) as studio:
        cache = TaxonomyCache(studio, plants, authority)
        snapshot = cache.store(descriptor, raw)
        with pytest.raises(PermissionError):
            cache.store(foreign, foreign_raw)
        changed = dict(snapshot, displayName="Changed")
        d, data = encode(descriptor, changed)
        with pytest.raises(ValueError, match="version conflict"):
            cache.store(d, data)
    with Studio(workspace) as studio:
        cache = TaxonomyCache(studio, plants, authority)
        assert cache.load(descriptor) == snapshot
        with transaction(studio.db_path, write=True) as db:
            db.execute("UPDATE project_taxonomy_snapshots SET payload=?", (b"broken",))
        with pytest.raises(ValueError, match="mismatch"):
            cache.load(descriptor)


def test_hash_duplicate_cycle_and_mapping():
    descriptor, raw = fixture_snapshot(MockSession("annotator-a", "plants"))
    with pytest.raises(ValueError, match="mismatch"):
        parse_snapshot(descriptor, raw + b" ")
    duplicate = raw.replace(b'"schemaVersion":1', b'"schemaVersion":1,"schemaVersion":1')
    d = replace(descriptor, sha256=hashlib.sha256(duplicate).hexdigest(), size=len(duplicate))
    with pytest.raises(ValueError, match="Duplicate JSON"):
        parse_snapshot(d, duplicate)
    snapshot = parse_snapshot(descriptor, raw)
    snapshot["categories"][0]["parentId"] = snapshot["categories"][1]["categoryId"]
    d, data = encode(descriptor, snapshot)
    with pytest.raises(ValueError, match="cycle"):
        parse_snapshot(d, data)
    snapshot = parse_snapshot(descriptor, raw)
    snapshot["categories"][-1]["cocoId"] = snapshot["categories"][-2]["cocoId"]
    d, data = encode(descriptor, snapshot)
    with pytest.raises(ValueError, match="COCO"):
        parse_snapshot(d, data)


def test_donor_categories_preview():
    raw = b'{"categories":[{"id":1,"name":"car","supercategory":"vehicle"},{"id":2,"name":"truck","supercategory":"vehicle"}]}'
    session = MockSession("annotator-a", "plants")
    descriptor, preview = preview_legacy_categories(session, raw)
    assert descriptor.taxonomy_id == "plants-legacy-candidate"
    groups = [c for c in preview["categories"] if not c["assignable"]]
    assert len(groups) == 1 and groups[0]["name"] == "vehicle"
    classes = [c for c in preview["categories"] if c["assignable"]]
    assert [(c["categoryId"], c["cocoId"]) for c in classes] == [("legacy-1",1),("legacy-2",2)]
    with pytest.raises(ValueError, match="duplicate"):
        preview_legacy_categories(session, raw.replace(b'"id":2', b'"id":1'))
