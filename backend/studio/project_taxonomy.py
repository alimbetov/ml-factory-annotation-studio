"""Versioned project taxonomy snapshot, strict parser and scoped immutable cache.

This is the first MOCK contract slice, not the final LIVE wire schema.
No legacy annotation is automatically mapped into this taxonomy.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import re

from backend.studio.db import transaction, utc_now
from .typed_attributes import check_definitions
from backend.studio.mock_catalog import MockSession, authorize, workspace_for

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
    if set(snapshot) - {"annotationGuidelines","augmentationPolicy"} != {"schemaVersion", "projectId", "taxonomyId", "taxonomyVersion",
                         "displayName", "categories", "attributeDefinitions", "materialRules"}:
        raise ValueError("Unsupported or missing taxonomy fields")
    if type(snapshot.get("schemaVersion")) is not int or snapshot["schemaVersion"] != 1:
        raise ValueError("Unsupported taxonomy schema")
    for key, expected in (("projectId", descriptor.project_id),
                          ("taxonomyId", descriptor.taxonomy_id),
                          ("taxonomyVersion", descriptor.version)):
        if _id(snapshot.get(key)) != expected:
            raise ValueError("Taxonomy identity mismatch: " + key)
    if "augmentationPolicy" in snapshot:
        from .project_augmentation_policy import validate
        validate(snapshot["augmentationPolicy"])
    name = snapshot.get("displayName")
    if not isinstance(name, str) or not name.strip() or len(name) > 200:
        raise ValueError("Invalid taxonomy name")
    rules = snapshot["materialRules"]
    if not isinstance(rules,dict) or set(rules) - {"minCategories","maxCategories","negativeAllowed"}:
        raise ValueError("Unsupported material rules")
    minimum,maximum = rules.get("minCategories",1),rules.get("maxCategories",MAX_CLASSES)
    if type(minimum) is not int or type(maximum) is not int or not 1 <= minimum <= maximum <= MAX_CLASSES:
        raise ValueError("Invalid material cardinality")
    if type(rules.get("negativeAllowed",False)) is not bool:
        raise ValueError("Invalid negative-image policy")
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
    available = sum(c["active"] and c["assignable"] and c["scope"] in ("MATERIAL","BOTH") for c in classes)
    if rules and minimum > available:
        raise ValueError("Material policy cannot be satisfied")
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
    # Explicit new MOCK family: fail closed at every authority/cache/parser boundary.
    # Existing v1 families retain their historical assigned-identity semantics.
    from .mlh915 import mock_profile, validate_categories
    profile = mock_profile(descriptor.project_id, descriptor.taxonomy_id)
    if profile is not None:
        validate_categories(classes, profile)
    check_definitions(snapshot)
    guidelines = snapshot.get("annotationGuidelines",{})
    if not isinstance(guidelines,dict) or set(guidelines)-set(by_id):
        raise ValueError("Invalid guideline category references")
    for key, guide in guidelines.items():
        if not isinstance(guide,dict) or set(guide)!={"definition","boundary","ambiguity","positiveExamples","negativeExamples"}:
            raise ValueError("Invalid annotation guideline fields")
        for field in ("definition","boundary","ambiguity"):
            if not isinstance(guide[field],str) or not guide[field].strip() or len(guide[field])>2000:
                raise ValueError("Invalid guideline text")
        for field in ("positiveExamples","negativeExamples"):
            if not isinstance(guide[field],list) or not 1<=len(guide[field])<=20 or any(not isinstance(v,str) or not v.strip() or len(v)>500 for v in guide[field]):
                raise ValueError("Invalid guideline examples")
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
        self.authority = authority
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


# Explicit synthetic administrator identities; never a LIVE authentication claim.
TAXONOMY_ADMINS = {"taxonomy-admin-plants": "plants",
                   "taxonomy-admin-industrial": "industrial"}


def descriptor_from_bytes(raw):
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_BYTES:
        raise ValueError("Taxonomy size limit")
    snapshot = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique,
                          parse_constant=_invalid_constant)
    if not isinstance(snapshot, dict):
        raise ValueError("Expected taxonomy object")
    descriptor = Descriptor(_id(snapshot.get("projectId")), _id(snapshot.get("taxonomyId")),
                            _id(snapshot.get("taxonomyVersion")), hashlib.sha256(raw).hexdigest(), len(raw))
    return descriptor, parse_snapshot(descriptor, raw)


def snapshot_bytes(snapshot):
    return json.dumps(snapshot, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def category_diff(before, after):
    left = {c["categoryId"]: c for c in before["categories"]}
    right = {c["categoryId"]: c for c in after["categories"]}
    return {"added": sorted(right.keys() - left.keys()), "removed": sorted(left.keys() - right.keys()),
            "changed": sorted(k for k in left.keys() & right.keys() if left[k] != right[k])}


class TaxonomyAuthority:
    """Durable MOCK project registry with immutable versions and explicit CAS activation.

    Native schema v1 only; arbitrary donor JSON requires explicit material/class mapping.
    Historical registered versions remain readable for frozen receipts.
    """
    def __init__(self, authority):
        self.authority = authority
        with transaction(authority.db, write=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS authority_taxonomy_versions (
                project TEXT NOT NULL, taxonomy_id TEXT NOT NULL, version TEXT NOT NULL,
                sha TEXT NOT NULL, payload BLOB NOT NULL,
                PRIMARY KEY(project,taxonomy_id,version), UNIQUE(project,sha))""")
            db.execute("""CREATE TABLE IF NOT EXISTS authority_taxonomy_current (
                project TEXT PRIMARY KEY, taxonomy_id TEXT NOT NULL, version TEXT NOT NULL,
                sha TEXT NOT NULL, generation INTEGER NOT NULL,
                actor TEXT NOT NULL, updated_at TEXT NOT NULL,
                FOREIGN KEY(project,taxonomy_id,version)
                  REFERENCES authority_taxonomy_versions(project,taxonomy_id,version))""")
            for project in TAXONOMY_ADMINS.values():
                if db.execute("SELECT 1 FROM authority_taxonomy_current WHERE project=?", (project,)).fetchone():
                    continue
                d, raw = fixture_snapshot(MockSession("annotator-a", project))
                db.execute("INSERT INTO authority_taxonomy_versions VALUES (?,?,?,?,?)",
                           (project,d.taxonomy_id,d.version,d.sha256,raw))
                db.execute("INSERT INTO authority_taxonomy_current VALUES (?,?,?,?,?,?,?)",
                           (project,d.taxonomy_id,d.version,d.sha256,1,"MOCK_BOOTSTRAP",utc_now()))

    @staticmethod
    def current_row(db, project):
        row = db.execute("SELECT * FROM authority_taxonomy_current WHERE project=?", (project,)).fetchone()
        if row is None:
            raise ValueError("Missing project taxonomy authority")
        return dict(row)

    @staticmethod
    def _verified(db, project, sha):
        row = db.execute("SELECT * FROM authority_taxonomy_versions WHERE project=? AND sha=?",
                         (project,sha)).fetchone()
        if row is None:
            raise ValueError("Taxonomy not authorised")
        d = Descriptor(project,row["taxonomy_id"],row["version"],row["sha"],len(row["payload"]))
        parse_snapshot(d,row["payload"])
        return d,row["payload"]

    def current(self, session):
        authorize(session)
        with transaction(self.authority.db) as db:
            row = self.current_row(db,session.project_id)
            return self._verified(db,session.project_id,row["sha"])

    def historical(self, session, sha):
        authorize(session)
        with transaction(self.authority.db) as db:
            return self._verified(db,session.project_id,sha)

    def admin_current(self, administrator):
        project = TAXONOMY_ADMINS.get(administrator)
        if project is None:
            raise PermissionError("MOCK taxonomy administrator required")
        with transaction(self.authority.db) as db:
            row = self.current_row(db,project)
            return row,self._verified(db,project,row["sha"])

    @staticmethod
    def _validate_transition(previous, candidate, history, *, material_only=False):
        # Retired IDs must remain reserved; no recycling codes/COCO IDs.
        current = {c["categoryId"]: c for c in candidate["categories"]}
        if not any(c["active"] and c["assignable"] and c["scope"] in ("MATERIAL","BOTH") for c in current.values()):
            raise ValueError("At least one assignable material category required")
        if not material_only and not any(c["active"] and c["assignable"] and c["scope"] in ("INSTANCE","BOTH") for c in current.values()):
            raise ValueError("At least one assignable instance category required")
        for old in history:
            for c in old["categories"]:
                new = current.get(c["categoryId"])
                if new is None:
                    raise ValueError("Retain historical category ID; retire explicitly")
                if (new["code"],new["cocoId"],new["scope"]) != (c["code"],c["cocoId"],c["scope"]):
                    raise ValueError("Historical category identity cannot change")
                if not c["active"] and new["active"]:
                    raise ValueError("Retired category cannot reactivate")
        attributes = {d["attributeId"]:d for d in candidate["attributeDefinitions"]}
        for old in history:
            for d in old["attributeDefinitions"]:
                new = attributes.get(d["attributeId"])
                if new and (new["type"],new["scope"]) != (d["type"],d["scope"]):
                    raise ValueError("Historical attribute identity cannot change type or scope")
        return category_diff(previous,candidate)

    def activate(self, administrator, expected_generation, raw, *, material_only=False):
        project = TAXONOMY_ADMINS.get(administrator)
        if project is None:
            raise PermissionError("MOCK taxonomy administrator required")
        d,candidate = descriptor_from_bytes(raw)
        if d.project_id != project:
            raise PermissionError("Foreign project taxonomy")
        if material_only:
            from .mlh915 import ACTIVE,mock_profile
            if mock_profile(d.project_id,d.taxonomy_id)!=ACTIVE or any(
                    c["active"] and c["assignable"] and c["scope"] in ("INSTANCE","BOTH")
                    for c in candidate["categories"]):
                raise ValueError("Explicit material-only H9 taxonomy required")
        with transaction(self.authority.db,write=True) as db:
            row = self.current_row(db,project)
            if type(expected_generation) is not int or row["generation"] != expected_generation:
                raise ValueError("TAXONOMY_VERSION_CONFLICT: refresh authority generation")
            if row["taxonomy_id"] != d.taxonomy_id:
                raise ValueError("Explicit taxonomy-family migration required")
            if row["sha"] == d.sha256:
                return row
            previous_d,previous_raw = self._verified(db,project,row["sha"])
            versions = db.execute("SELECT * FROM authority_taxonomy_versions WHERE project=?", (project,)).fetchall()
            if any(v["version"] == d.version for v in versions):
                raise ValueError("Immutable taxonomy version conflict; use a new version")
            history = [parse_snapshot(Descriptor(project,v["taxonomy_id"],v["version"],v["sha"],len(v["payload"])),
                                      v["payload"]) for v in versions]
            self._validate_transition(parse_snapshot(previous_d,previous_raw),candidate,history,material_only=material_only)
            db.execute("INSERT INTO authority_taxonomy_versions VALUES (?,?,?,?,?)",
                       (project,d.taxonomy_id,d.version,d.sha256,raw))
            db.execute("""UPDATE authority_taxonomy_current SET version=?,sha=?,generation=generation+1,
                       actor=?,updated_at=? WHERE project=?""", (d.version,d.sha256,administrator,utc_now(),project))
            return self.current_row(db,project)
