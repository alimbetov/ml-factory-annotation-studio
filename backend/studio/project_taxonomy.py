"""Versioned project taxonomy snapshot, strict parser and scoped immutable cache.

This is the first MOCK contract slice, not the final LIVE wire schema.
No legacy annotation is automatically mapped into this taxonomy.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import re

from backend.studio.db import transaction
from backend.studio.mock_catalog import authorize, workspace_for

MAX_BYTES = 1024 * 1024
MAX_CLASSES = 2000
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z")


@dataclass(frozen=True)
class Descriptor:
    project_id: str
    taxonomy_id: str
    version: str
    sha256: str
    size: int


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key: " + key)
        result[key] = value
    return result


def _invalid_constant(value):
    raise ValueError("Invalid JSON constant: " + value)


def _id(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise ValueError("Invalid stable ID")
    return value


def parse_snapshot(descriptor, data):
    """Verify exact bytes before parsing; reject ambiguous category semantics."""
    if not isinstance(data, bytes) or not 0 < len(data) <= MAX_BYTES:
        raise ValueError("Taxonomy size limit")
    if len(data) != descriptor.size or hashlib.sha256(data).hexdigest() != descriptor.sha256:
        raise ValueError("Taxonomy SHA-256/size mismatch")
    try:
        snapshot = json.loads(data.decode("utf-8"), object_pairs_hook=_unique,
                              parse_constant=_invalid_constant)
    except (UnicodeError, RecursionError) as exc:
        raise ValueError("Invalid taxonomy JSON") from exc
    if not isinstance(snapshot, dict):
        raise ValueError("Expected taxonomy object")
    if set(snapshot) != {"schemaVersion", "projectId", "taxonomyId", "taxonomyVersion",
                         "displayName", "categories", "attributeDefinitions", "materialRules"}:
        raise ValueError("Unsupported or missing taxonomy fields")
    if type(snapshot.get("schemaVersion")) is not int or snapshot["schemaVersion"] != 1:
        raise ValueError("Unsupported taxonomy schema")
    for key, expected in (("projectId", descriptor.project_id),
                          ("taxonomyId", descriptor.taxonomy_id),
                          ("taxonomyVersion", descriptor.version)):
        if _id(snapshot.get(key)) != expected:
            raise ValueError("Taxonomy identity mismatch: " + key)
    name = snapshot.get("displayName")
    if not isinstance(name, str) or not name.strip() or len(name) > 200:
        raise ValueError("Invalid taxonomy name")
    if snapshot.get("attributeDefinitions") != [] or snapshot.get("materialRules") != {}:
        raise ValueError("Typed attributes/material rules not supported by R1A")
    classes = snapshot.get("categories")
    if not isinstance(classes, list) or not 0 < len(classes) <= MAX_CLASSES:
        raise ValueError("Invalid category count")
    by_id, codes, coco_ids = {}, set(), set()
    for category in classes:
        if not isinstance(category, dict):
            raise ValueError("Invalid category")
        if set(category) != {"categoryId", "code", "name", "parentId", "cocoId", "scope",
                             "assignable", "active", "description"}:
            raise ValueError("Unsupported or missing category fields")
        key = _id(category.get("categoryId"))
        code = _id(category.get("code"))
        if key in by_id or code in codes:
            raise ValueError("Duplicate category ID/code")
        codes.add(code)
        by_id[key] = category
        for field, maximum in (("name", 200), ("description", 2000)):
            value = category.get(field)
            if not isinstance(value, str) or len(value) > maximum or (field == "name" and not value.strip()):
                raise ValueError("Invalid category " + field)
        if category.get("scope") not in ("MATERIAL", "INSTANCE", "BOTH"):
            raise ValueError("Invalid category scope")
        if type(category.get("active")) is not bool or type(category.get("assignable")) is not bool:
            raise ValueError("Invalid category flags")
        parent = category.get("parentId")
        if parent is not None:
            _id(parent)
        coco = category.get("cocoId")
        if coco is not None:
            if type(coco) is not int or not 1 <= coco <= 2147483647 or coco in coco_ids:
                raise ValueError("Invalid/duplicate COCO category ID")
            coco_ids.add(coco)
        if category["assignable"] and category["scope"] in ("INSTANCE", "BOTH") and coco is None:
            raise ValueError("Assignable instance requires COCO ID")
        if not category["assignable"] and coco is not None:
            raise ValueError("Grouping node cannot export COCO")
    for key in by_id:
        seen = set()
        node = key
        while node is not None:
            if node in seen:
                raise ValueError("Taxonomy cycle")
            if node not in by_id:
                raise ValueError("Missing parent")
            seen.add(node)
            node = by_id[node].get("parentId")
    return snapshot


def _category(key, name, scope, *, parent=None, coco=None, assignable=True, description=""):
    return {"categoryId": key, "code": key, "name": name, "parentId": parent,
            "cocoId": coco, "scope": scope, "assignable": assignable,
            "active": True, "description": description}


def fixture_snapshot(session):
    """Illustrative non-expert categories; separate IDs per project."""
    authorize(session)
    if session.project_id == "plants":
        categories = [
            _category("PL-M", "Материал", "MATERIAL", assignable=False),
            _category("PL-LEAF", "Лист", "MATERIAL", parent="PL-M"),
            _category("PL-I", "Объекты", "INSTANCE", assignable=False),
            _category("PL-HEALTHY", "Здоровая ткань", "INSTANCE", parent="PL-I", coco=1),
            _category("PL-DAMAGE", "Повреждение", "INSTANCE", parent="PL-I", coco=2),
        ]
        title = "Растения / демонстрационный справочник"
    elif session.project_id == "industrial":
        categories = [
            _category("IN-M", "Материал", "MATERIAL", assignable=False),
            _category("IN-SURFACE", "Поверхность", "MATERIAL", parent="IN-M"),
            _category("IN-I", "Дефекты", "INSTANCE", assignable=False),
            _category("IN-SCRATCH", "Царапина", "INSTANCE", parent="IN-I", coco=1),
            _category("IN-CRACK", "Трещина", "INSTANCE", parent="IN-I", coco=2),
        ]
        title = "Промышленность / демонстрационный справочник"
    else:
        raise PermissionError("No project taxonomy")
    snapshot = {"schemaVersion": 1, "projectId": session.project_id,
                "taxonomyId": session.project_id + "-taxonomy", "taxonomyVersion": "1.0.0",
                "displayName": title, "categories": categories, "attributeDefinitions": [],
                "materialRules": {}}
    data = json.dumps(snapshot, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")
    descriptor = Descriptor(session.project_id, snapshot["taxonomyId"],
                            snapshot["taxonomyVersion"], hashlib.sha256(data).hexdigest(), len(data))
    return descriptor, data


class TaxonomyCache:
    """Store exact verified bytes per scoped workspace; never replace a version."""
    def __init__(self, studio, session, authority):
        authorize(session)
        if studio.workspace != workspace_for(authority.root, session):
            raise PermissionError("Taxonomy workspace scope mismatch")
        self.studio, self.session = studio, session
        with transaction(studio.db_path, write=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS project_taxonomy_snapshots (
                project_id TEXT NOT NULL, taxonomy_id TEXT NOT NULL, version TEXT NOT NULL,
                sha TEXT NOT NULL, size INTEGER NOT NULL, payload BLOB NOT NULL,
                PRIMARY KEY(project_id,taxonomy_id,version))""")

    def _scope(self, descriptor):
        if descriptor.project_id != self.session.project_id:
            raise PermissionError("Foreign project taxonomy")

    def store(self, descriptor, data):
        self._scope(descriptor)
        parsed = parse_snapshot(descriptor, data)
        with transaction(self.studio.db_path, write=True) as db:
            row = db.execute("""SELECT sha,size,payload FROM project_taxonomy_snapshots
                WHERE project_id=? AND taxonomy_id=? AND version=?""",
                (descriptor.project_id,descriptor.taxonomy_id,descriptor.version)).fetchone()
            if row is not None:
                if (row["sha"],row["size"],row["payload"]) != (descriptor.sha256,descriptor.size,data):
                    raise ValueError("Immutable taxonomy version conflict")
            else:
                db.execute("INSERT INTO project_taxonomy_snapshots VALUES (?,?,?,?,?,?)",
                    (descriptor.project_id,descriptor.taxonomy_id,descriptor.version,
                     descriptor.sha256,descriptor.size,data))
        return parsed

    def load(self, descriptor):
        self._scope(descriptor)
        with transaction(self.studio.db_path) as db:
            row = db.execute("""SELECT sha,size,payload FROM project_taxonomy_snapshots
                WHERE project_id=? AND taxonomy_id=? AND version=?""",
                (descriptor.project_id,descriptor.taxonomy_id,descriptor.version)).fetchone()
        if row is None:
            raise ValueError("Taxonomy snapshot not cached")
        if (row["sha"],row["size"]) != (descriptor.sha256,descriptor.size):
            raise ValueError("Cached taxonomy descriptor conflict")
        return parse_snapshot(descriptor, row["payload"])


def preview_legacy_categories(session, raw):
    """Convert donor categories.json to an inactive review candidate.

    No cache write, activation, annotation migration or server authority.
    IDs are stable in this project-specific legacy namespace; COCO IDs preserved.
    """
    authorize(session)
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_BYTES:
        raise ValueError("Legacy taxonomy size limit")
    try:
        source = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique,
                            parse_constant=_invalid_constant)
    except (UnicodeError, RecursionError) as exc:
        raise ValueError("Invalid legacy taxonomy JSON") from exc
    if not isinstance(source, dict) or set(source) != {"categories"}:
        raise ValueError("Expected donor categories.json")
    rows = source["categories"]
    if not isinstance(rows, list) or not 0 < len(rows) <= MAX_CLASSES:
        raise ValueError("Invalid legacy category count")
    groups, categories, seen = {}, [], set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"id", "name", "supercategory"}:
            raise ValueError("Unsupported legacy category fields")
        number = row["id"]
        if type(number) is not int or not 1 <= number <= 2147483647 or number in seen:
            raise ValueError("Invalid/duplicate legacy category ID")
        seen.add(number)
        for field in ("name", "supercategory"):
            if not isinstance(row[field], str) or not row[field].strip() or len(row[field]) > 200:
                raise ValueError("Invalid legacy " + field)
        group = row["supercategory"]
        if group not in groups:
            key = "legacy-group-" + hashlib.sha256(group.encode("utf-8")).hexdigest()
            groups[group] = _category(key, group, "INSTANCE", assignable=False)
        categories.append(_category("legacy-" + str(number), row["name"], "INSTANCE",
                                    parent=groups[group]["categoryId"], coco=number))
    snapshot = {"schemaVersion": 1, "projectId": session.project_id,
                "taxonomyId": session.project_id + "-legacy-candidate",
                "taxonomyVersion": "import-" + hashlib.sha256(raw).hexdigest(),
                "displayName": "Legacy categories.json / review candidate",
                "categories": list(groups.values()) + categories,
                "attributeDefinitions": [], "materialRules": {}}
    data = json.dumps(snapshot, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")
    descriptor = Descriptor(session.project_id, snapshot["taxonomyId"],
                            snapshot["taxonomyVersion"], hashlib.sha256(data).hexdigest(), len(data))
    return descriptor, parse_snapshot(descriptor, data)
