"""Pinned project taxonomy and material binding for the existing geometry engine."""
from __future__ import annotations

import json
from .db import PROJECT_ID, latest_revision, transaction, utc_now
from .images import digest
from .geometry import validate_objects
from .project_taxonomy import Descriptor, parse_snapshot, TaxonomyAuthority
from .taxonomy import labels, catalog


def binding(db, identifier):
    row = db.execute("SELECT * FROM material_taxonomy_bindings WHERE asset_id=?", (identifier,)).fetchone()
    if row is None:
        return None
    asset = db.execute("SELECT canonical_sha,source_sha FROM assets WHERE id=? AND project_id=?",
                       (identifier, PROJECT_ID)).fetchone()
    if asset is None or (asset["canonical_sha"], asset["source_sha"]) != (row["canonical_sha"], row["source_sha"]):
        raise ValueError("Material binding identity mismatch")
    return dict(row)


def snapshot_for(db, bound):
    row = db.execute("""SELECT * FROM project_taxonomy_snapshots WHERE project_id=?
        AND taxonomy_id=? AND version=?""", (bound["project_id"], bound["taxonomy_id"], bound["version"])).fetchone()
    if row is None or row["sha"] != bound["sha"]:
        raise ValueError("Pinned taxonomy missing or changed")
    descriptor = Descriptor(row["project_id"], row["taxonomy_id"], row["version"], row["sha"], row["size"])
    return parse_snapshot(descriptor, row["payload"])


def instance_rows(snapshot):
    by_id = {c["categoryId"]: c for c in snapshot["categories"]}
    return [{"id": c["categoryId"], "name": c["name"], "coco_id": c["cocoId"],
             "supercategory": by_id[c["parentId"]]["name"] if c["parentId"] else "object",
             "introduced_version": 1}
            for c in snapshot["categories"] if c["active"] and c["assignable"]
            and c["scope"] in ("INSTANCE", "BOTH")]


def validate_material(snapshot, categories, *, complete=False):
    if not isinstance(categories, list) or any(not isinstance(c, str) for c in categories):
        raise ValueError("Invalid material category IDs")
    allowed = {c["categoryId"] for c in snapshot["categories"]
               if c["active"] and c["assignable"] and c["scope"] in ("MATERIAL", "BOTH")}
    if len(set(categories)) != len(categories) or not set(categories) <= allowed:
        raise ValueError("Invalid/foreign material category")
    rules = snapshot['materialRules']
    if len(categories) > rules.get('maxCategories',2000):
        raise ValueError('MATERIAL_CARDINALITY: too many categories')
    if complete and len(categories) < rules.get('minCategories',1):
        raise ValueError('MATERIAL_CLASSIFICATION_REQUIRED: material labels unresolved')
    return categories


def bind_material(studio, cache, descriptor, identifier, material_categories, *, material_only=False):
    if cache.studio is not studio:
        raise PermissionError("Foreign workspace cache")
    authority, _ = TaxonomyAuthority(cache.authority).current(cache.session)
    if descriptor != authority:
        raise PermissionError("Only current authorised MOCK taxonomy may bind")
    with transaction(studio.db_path, write=True) as db:
        asset = studio._asset(db, identifier)
        old = binding(db, identifier)
        if old is not None:
            raise ValueError("Binding already exists; explicit rebind is not implemented")
        if latest_revision(db, identifier) is not None or asset["parent_id"]:
            raise ValueError("Legacy/derived image requires explicit migration or parent binding")
        if digest(asset["canonical_blob"]) != asset["canonical_sha"]:
            raise ValueError("Canonical checksum mismatch")
        row = {"project_id": descriptor.project_id, "taxonomy_id": descriptor.taxonomy_id,
               "version": descriptor.version, "sha": descriptor.sha256}
        snap = snapshot_for(db, row)
        material = validate_material(snap, material_categories)
        if not instance_rows(snap):
            from .mlh915 import ACTIVE,mock_profile
            if not material_only or mock_profile(descriptor.project_id,descriptor.taxonomy_id)!=ACTIVE:
                raise ValueError("No assignable instance classes")
        db.execute("INSERT INTO material_taxonomy_bindings VALUES (?,?,?,?,?,?,?,?,?,?)",
            (identifier, descriptor.project_id, descriptor.taxonomy_id, descriptor.version,
             descriptor.sha256, asset["canonical_sha"], asset["source_sha"],
             json.dumps(material, ensure_ascii=False), cache.session.user_id, utc_now()))
        return binding(db, identifier)


def rows_for(db, identifier):
    bound = binding(db, identifier)
    if bound is None:
        return catalog(db)
    snapshot = snapshot_for(db, bound)
    validate_material(snapshot, json.loads(bound["material_json"]))
    return instance_rows(snapshot)


def labels_for(db, identifier):
    return {c["id"]: c["name"] for c in rows_for(db, identifier)}


def inherit_binding(db, parent_id, child_id):
    parent = binding(db, parent_id)
    if parent is None:
        return
    snapshot_for(db, parent)
    child = db.execute("SELECT canonical_sha,source_sha FROM assets WHERE id=?", (child_id,)).fetchone()
    if child is None or child["source_sha"] != parent["source_sha"]:
        raise ValueError("Derived material source identity mismatch")
    # Preserve taxonomy only. A crop or geometric transform does not prove
    # that the whole-material label remains true; explicit confirmation needed.
    db.execute("INSERT INTO material_taxonomy_bindings VALUES (?,?,?,?,?,?,?,?,?,?)",
        (child_id, parent["project_id"], parent["taxonomy_id"], parent["version"], parent["sha"],
         child["canonical_sha"], child["source_sha"], "[]", parent["actor"], utc_now()))


def record_revision_binding(db, identifier, revision):
    bound = binding(db, identifier)
    if bound is None:
        return
    snapshot_for(db, bound)
    db.execute("INSERT INTO semantic_revision_bindings VALUES (?,?,?,?,?,?,?,?)",
        (identifier, revision, bound["project_id"], bound["taxonomy_id"], bound["version"],
         bound["sha"], bound["canonical_sha"], bound["material_json"]))


def revision_binding(db, identifier, revision):
    bound = binding(db, identifier)
    row = db.execute("SELECT * FROM semantic_revision_bindings WHERE asset_id=? AND revision=?",
                     (identifier, revision)).fetchone()
    if bound is None and row is None:
        return None
    if bound is None or row is None or any(row[k] != bound[k] for k in
            ("project_id", "canonical_sha")):
        raise ValueError("Semantic revision binding mismatch")
    # Historical revisions must be verified against their own immutable snapshot.
    snap = snapshot_for(db, row)
    validate_material(snap, json.loads(row["material_json"]))
    latest = latest_revision(db, identifier)
    if latest and latest["revision"] == revision and any(row[k] != bound[k] for k in
            ("taxonomy_id", "version", "sha", "material_json")):
        raise ValueError("Current material classification mismatch")
    return dict(row)


def classify_material(studio, cache, identifier, expected, categories):
    """Change material labels explicitly; saved geometry gets a new DRAFT revision."""
    with transaction(studio.db_path, write=True) as db:
        return _classify_material_in_transaction(studio,db,cache,identifier,expected,categories)

def _classify_material_in_transaction(studio,db,cache,identifier,expected,categories,*,intent_write=False):
    if not db.in_transaction:raise ValueError('GEOMETRY_INTENT_TRANSACTION_REQUIRED')
    if cache.studio is not studio:
        raise PermissionError("Foreign workspace cache")
    authority, _ = TaxonomyAuthority(cache.authority).current(cache.session)
    asset = studio._asset(db, identifier)
    rev = studio._expect(db, asset, expected)
    bound = binding(db, identifier)
    if bound is None or (bound["project_id"],bound["taxonomy_id"],bound["version"],bound["sha"]) != (
            authority.project_id,authority.taxonomy_id,authority.version,authority.sha256):
        raise PermissionError("No current authorised material binding")
    material = validate_material(snapshot_for(db, bound), categories)
    encoded = json.dumps(material, ensure_ascii=False)
    if encoded == bound["material_json"]:
        if intent_write:raise ValueError("GEOMETRY_INTENT_CLASSIFICATION_NO_CHANGE")
        return studio._current(db, asset)
    from .db import has_geometry_intent
    if has_geometry_intent(db,identifier) and not intent_write:
        raise ValueError("GEOMETRY_INTENT_VERSIONED_CLASSIFICATION_REQUIRED")
    db.execute("UPDATE material_taxonomy_bindings SET material_json=? WHERE asset_id=?",
               (encoded, identifier))
    if rev is not None:
        studio._insert_revision(db, identifier, expected+1, "DRAFT",
                                json.loads(rev["objects_json"]), cache.session.user_id,
                                **({"intent_write":True} if intent_write else {}))
    return studio._current(db, asset)


def rebind_material(studio, cache, descriptor, identifier, expected, categories, category_mapping):
    """Explicit migration to current MOCK taxonomy; never silently relabel a revision.

    Exact map required for every used instance category, including identity mappings.
    A new DRAFT revision is created if an annotation exists. Old snapshot stays intact.
    """
    with transaction(studio.db_path, write=True) as db:
        return _rebind_material_in_transaction(studio,db,cache,descriptor,identifier,expected,categories,category_mapping)

def _rebind_material_in_transaction(studio,db,cache,descriptor,identifier,expected,categories,category_mapping,*,intent_write=False):
    if not db.in_transaction:raise ValueError('GEOMETRY_INTENT_TRANSACTION_REQUIRED')
    if cache.studio is not studio:
        raise PermissionError("Foreign workspace cache")
    current, _ = TaxonomyAuthority(cache.authority).current(cache.session)
    if descriptor != current:
        raise ValueError("TAXONOMY_VERSION_CONFLICT: refresh classifier")
    asset = studio._asset(db, identifier)
    rev = studio._expect(db, asset, expected)
    old = binding(db, identifier)
    if old is None:
        raise ValueError("Explicit legacy adoption not implemented")
    if old["project_id"] != descriptor.project_id or old["taxonomy_id"] != descriptor.taxonomy_id:
        raise PermissionError("Foreign taxonomy family")
    if old["sha"] == descriptor.sha256:
        raise ValueError("Already bound to current taxonomy")
    from .db import has_geometry_intent
    if has_geometry_intent(db,identifier) and not intent_write:
        raise ValueError("GEOMETRY_INTENT_VERSIONED_REBIND_REQUIRED")
    if digest(asset["canonical_blob"]) != asset["canonical_sha"]:
        raise ValueError("Canonical checksum mismatch")
    if rev:
        revision_binding(db, identifier, expected)
    snapshot_for(db, old)
    new = snapshot_for(db, {"project_id":descriptor.project_id,"taxonomy_id":descriptor.taxonomy_id,
                           "version":descriptor.version,"sha":descriptor.sha256})
    material = validate_material(new, categories)
    if not material:
        raise ValueError("Explicit material classification required for rebind")
    objects = json.loads(rev["objects_json"]) if rev else []
    used = {o["categoryId"] for o in objects}
    valid = {c["id"]:c["name"] for c in instance_rows(new)}
    if not isinstance(category_mapping,dict) or set(category_mapping) != used or any(
            not isinstance(v,str) or v not in valid for v in category_mapping.values()):
        raise ValueError("Explicit valid mapping required for every used category")
    for obj in objects:
        obj["categoryId"] = category_mapping[obj["categoryId"]]
    checked = validate_objects(objects,asset["width"],asset["height"],valid)
    # Recheck authority under the existing local -> authority lock ordering.
    # No authority mutation here; a later activation is still fenced at send.
    with transaction(cache.authority.db) as authority_db:
        active = TaxonomyAuthority.current_row(authority_db,cache.session.project_id)
        if active["sha"] != descriptor.sha256:
            raise ValueError("TAXONOMY_VERSION_CONFLICT: refresh classifier")
    db.execute("""CREATE TABLE IF NOT EXISTS taxonomy_rebind_events (
        asset_id TEXT NOT NULL REFERENCES assets(id), from_revision INTEGER NOT NULL,
        to_revision INTEGER NOT NULL, old_sha TEXT NOT NULL, new_sha TEXT NOT NULL,
        mapping_json TEXT NOT NULL, old_material_json TEXT NOT NULL, new_material_json TEXT NOT NULL,
        actor TEXT NOT NULL, created_at TEXT NOT NULL,
        PRIMARY KEY(asset_id,old_sha,new_sha,from_revision))""")
    db.execute("INSERT INTO taxonomy_rebind_events VALUES (?,?,?,?,?,?,?,?,?,?)",
               (identifier,expected,expected+1 if rev else 0,old["sha"],descriptor.sha256,
                json.dumps(category_mapping,sort_keys=True),old["material_json"],
                json.dumps(material,ensure_ascii=False),cache.session.user_id,utc_now()))
    db.execute("""UPDATE material_taxonomy_bindings SET version=?,sha=?,material_json=?,
                  actor=?,created_at=? WHERE asset_id=?""",
               (descriptor.version,descriptor.sha256,json.dumps(material,ensure_ascii=False),
                cache.session.user_id,utc_now(),identifier))
    if rev is not None:
        studio._insert_revision(db,identifier,expected+1,"DRAFT",checked,cache.session.user_id,
                                **({"intent_write":True} if intent_write else {}))
    return studio._current(db,asset)


def image_disposition(db, identifier, revision, objects):
    """Old rows are inferred only as ANNOTATED or UNLABELED, never NEGATIVE."""
    exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='revision_dispositions'").fetchone()
    row = db.execute("SELECT disposition FROM revision_dispositions WHERE asset_id=? AND revision=?",
                     (identifier,revision)).fetchone() if exists else None
    state = row["disposition"] if row else ("ANNOTATED" if objects else "UNLABELED")
    if state not in ("ANNOTATED","NEGATIVE","UNLABELED") or (state == "ANNOTATED") != bool(objects):
        raise ValueError("Image disposition/geometry mismatch")
    return state


def validate_disposition(snapshot, state, objects):
    if state == "ANNOTATED" and objects:
        return
    if state == "NEGATIVE" and not objects and snapshot["materialRules"].get("negativeAllowed",False):
        return
    raise ValueError("IMAGE_DISPOSITION_BLOCKED: unresolved or not permitted by project")


def record_disposition(db, identifier, revision, objects, state):
    if state is None:
        state = "ANNOTATED" if objects else "UNLABELED"
    if state not in ("ANNOTATED","NEGATIVE","UNLABELED") or (state == "ANNOTATED") != bool(objects):
        raise ValueError("Image disposition/geometry mismatch")
    # Historical legacy rows remain readable without a new entry.
    if state != "NEGATIVE":
        return
    bound = binding(db,identifier)
    if bound is None:
        raise ValueError("Negative requires project taxonomy")
    validate_disposition(snapshot_for(db,bound),state,objects)
    db.execute("""CREATE TABLE IF NOT EXISTS revision_dispositions (
        asset_id TEXT NOT NULL, revision INTEGER NOT NULL,
        disposition TEXT NOT NULL CHECK(disposition='NEGATIVE'),
        PRIMARY KEY(asset_id,revision),
        FOREIGN KEY(asset_id,revision) REFERENCES annotation_revisions(asset_id,revision))""")
    db.execute("INSERT INTO revision_dispositions VALUES (?,?,?)",(identifier,revision,state))
