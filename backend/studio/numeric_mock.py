"""Explicit fresh MOCK numeric bootstrap, never recodes an existing registry."""
import json
from .db import transaction, utc_now
from .mock_catalog import MockSession
from .project_taxonomy import (fixture_snapshot, descriptor_from_bytes, TAXONOMY_ADMINS)
from .category_code_adapter import CategoryCodeAdapter
from .mlh915 import ACTIVE, category_coco_id

def numeric_fixture(session, *, mlh915=False):
    _, raw = fixture_snapshot(session)
    snap = json.loads(raw)
    snap["taxonomyId"] = session.project_id + ("-mlh915-h9-333-taxonomy" if mlh915 else "-numeric-taxonomy")
    # Retain opaque IDs; distinct numeric codes. Codes repeat across projects by design.
    codes = ("001000000","001001000","002000000","002001000","002002000")
    for category, code in zip(snap["categories"],codes,strict=True):
        category["code"] = code
        if mlh915:
            category["cocoId"] = category_coco_id(code,category["scope"],category["assignable"],ACTIVE)
    raw = json.dumps(snap,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf-8")
    descriptor, _ = descriptor_from_bytes(raw)
    CategoryCodeAdapter(descriptor,raw)
    return descriptor, raw


def bootstrap(authority, *, mlh915=False):
    """Seed a new registry before its first normal TaxonomyAuthority access.
    Existing registries are never modified; requesting numeric over legacy fails.
    """
    with transaction(authority.db,write=True) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS authority_taxonomy_versions (
            project TEXT NOT NULL, taxonomy_id TEXT NOT NULL, version TEXT NOT NULL,
            sha TEXT NOT NULL, payload BLOB NOT NULL,
            PRIMARY KEY(project,taxonomy_id,version), UNIQUE(project,sha))""")
        db.execute("""CREATE TABLE IF NOT EXISTS authority_taxonomy_current (
            project TEXT PRIMARY KEY, taxonomy_id TEXT NOT NULL, version TEXT NOT NULL,
            sha TEXT NOT NULL, generation INTEGER NOT NULL, actor TEXT NOT NULL, updated_at TEXT NOT NULL,
            FOREIGN KEY(project,taxonomy_id,version)
              REFERENCES authority_taxonomy_versions(project,taxonomy_id,version))""")
        for project in TAXONOMY_ADMINS.values():
            existing = db.execute("SELECT taxonomy_id FROM authority_taxonomy_current WHERE project=?",(project,)).fetchone()
            if existing is not None:
                family = project + ("-mlh915-h9-333-taxonomy" if mlh915 else "-numeric-taxonomy")
                if existing["taxonomy_id"] != family:
                    raise ValueError("Numeric MOCK requires a separate fresh authority workspace")
                continue
            if db.execute("SELECT 1 FROM authority_taxonomy_versions WHERE project=?",(project,)).fetchone():
                raise ValueError("Existing taxonomy history cannot be replaced")
            d, raw = numeric_fixture(MockSession("annotator-a",project),mlh915=mlh915)
            db.execute("INSERT INTO authority_taxonomy_versions VALUES (?,?,?,?,?)",
                       (project,d.taxonomy_id,d.version,d.sha256,raw))
            db.execute("INSERT INTO authority_taxonomy_current VALUES (?,?,?,?,?,?,?)",
                       (project,d.taxonomy_id,d.version,d.sha256,1,"MOCK_NUMERIC_BOOTSTRAP",utc_now()))
