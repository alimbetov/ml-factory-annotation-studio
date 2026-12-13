"""Pinned project taxonomy and material binding for the existing geometry engine."""
from __future__ import annotations

import json
from .db import PROJECT_ID, latest_revision, transaction, utc_now
from .images import digest
from .project_taxonomy import Descriptor, parse_snapshot, fixture_snapshot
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


def validate_material(snapshot, categories):
    if not isinstance(categories, list) or any(not isinstance(c, str) for c in categories):
        raise ValueError("Invalid material category IDs")
    allowed = {c["categoryId"] for c in snapshot["categories"]
               if c["active"] and c["assignable"] and c["scope"] in ("MATERIAL", "BOTH")}
    if len(set(categories)) != len(categories) or not set(categories) <= allowed:
        raise ValueError("Invalid/foreign material category")
    # R2A supports explicit single/multi-selection, not policy-defined cardinality.
    return categories


def bind_material(studio, cache, descriptor, identifier, material_categories):
    if cache.studio is not studio:
        raise PermissionError("Foreign workspace cache")
    authority, _ = fixture_snapshot(cache.session)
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
            ("project_id", "taxonomy_id", "version", "sha", "canonical_sha", "material_json")):
        raise ValueError("Semantic revision binding mismatch")
    snapshot_for(db, bound)
    return dict(row)
