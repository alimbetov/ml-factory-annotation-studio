"""Read-only QC preflight for exact saved local revisions, not submission admission."""
from __future__ import annotations

import io
from contextlib import nullcontext
import json
from PIL import Image

from backend.studio.db import PROJECT_ID, latest_revision, transaction
from backend.studio.export import video_lineage
from backend.studio.geometry import validate_objects, coco_stats
from backend.studio.images import digest
from backend.studio import typed_attributes
from backend.studio.taxonomy import catalog, revision_version
from backend.studio.semantic_binding import binding, revision_binding, labels_for, snapshot_for, validate_material, image_disposition, validate_disposition


def inspect_revision(studio, identifier, expected_revision, *, connection=None):
    checks = []
    def check(name, fn):
        try:
            result = fn()
            if isinstance(result, tuple):
                state, detail = result
                checks.append((name, state, detail))
            else:
                checks.append((name, "PASS", str(result or "")))
        except Exception as exc:
            checks.append((name, "FAIL", str(exc)))

    with (transaction(studio.db_path) if connection is None else nullcontext(connection)) as db:
        asset = db.execute("SELECT * FROM assets WHERE id=? AND project_id=?",
                           (identifier, PROJECT_ID)).fetchone()
        if asset is None:
            raise ValueError("QC: asset unavailable")
        revision = latest_revision(db, identifier)
        if (revision["revision"] if revision else 0) != expected_revision:
            raise ValueError("QC: revision changed")
        width, height = asset["width"], asset["height"]

        def image_check():
            data = asset["canonical_blob"]
            if digest(data) != asset["canonical_sha"]:
                raise ValueError("Canonical SHA-256 mismatch")
            with Image.open(io.BytesIO(data)) as image:
                image.load()
                if image.size != (width, height):
                    raise ValueError("Canonical dimensions mismatch")
            return f"{width}×{height}, SHA-256 {asset['canonical_sha']}"

        check("Canonical image", image_check)

        def geometry_check():
            if revision is None:
                raise ValueError("No saved revision")
            version = revision_version(db, identifier, expected_revision)
            bound = revision_binding(db, identifier, expected_revision)
            labels = (labels_for(db, identifier) if bound else
                      {c["id"]: c["name"] for c in catalog(db) if c["introduced_version"] <= version})
            objects = validate_objects(json.loads(revision["objects_json"]), width, height, labels)
            if bound:
                validate_disposition(snapshot_for(db,bound),image_disposition(db,identifier,expected_revision,objects),objects)
            elif not objects:
                raise ValueError("No annotation objects")
            for obj in objects:
                stats = coco_stats(obj, width, height)
                if stats["area"] <= 0 or stats["bbox"][2] <= 0 or stats["bbox"][3] <= 0:
                    raise ValueError("Empty COCO geometry")
            return f"{len(objects)} objects, taxonomy v{version}"

        check("Saved geometry / COCO raster", geometry_check)

        def semantic_check():
            bound = binding(db, identifier)
            if bound is None:
                if studio.project_scope(db) is not None:
                    raise ValueError("PROJECT_TAXONOMY_REQUIRED: material is unbound")
                return ("NA", "Standalone legacy only — not project semantic QC")
            if revision is None:
                raise ValueError("No saved semantic revision")
            revision_binding(db, identifier, expected_revision)
            studio.require_project_binding(db, identifier)
            snapshot = snapshot_for(db,bound)
            labels = validate_material(snapshot, json.loads(bound["material_json"]), complete=True)
            typed_attributes.check_payload(snapshot,labels,json.loads(revision["objects_json"]),
                typed_attributes.read(db,identifier,expected_revision,required_record=bool(typed_attributes.definitions(snapshot))),complete=True)
            return f"{bound['taxonomy_id']} v{bound['version']} SHA-256 {bound['sha']}"

        check("Project taxonomy binding", semantic_check)

        def lineage_check():
            if not asset["group_id"]:
                raise ValueError("Missing group")
            frame = video_lineage(db, asset, PROJECT_ID, set())
            if frame is not None:
                return "Verified video PTS and source/frame hashes"
            current = asset
            seen = set()
            while current["parent_id"]:
                if current["id"] in seen or len(seen) >= 100:
                    raise ValueError("Invalid parent chain")
                seen.add(current["id"])
                parent = db.execute("SELECT * FROM assets WHERE id=? AND project_id=?",
                                    (current["parent_id"], PROJECT_ID)).fetchone()
                if parent is None or parent["group_id"] != asset["group_id"]:
                    raise ValueError("Invalid parent/group")
                if digest(parent["canonical_blob"]) != parent["canonical_sha"]:
                    raise ValueError("Parent checksum mismatch")
                current = parent
            if not current["source_blob"] or digest(current["source_blob"]) != current["source_sha"]:
                raise ValueError("Original source checksum mismatch")
            return "Original image and parent hashes verified"

        check("Source / group lineage", lineage_check)
        from .augmentation_lineage import require_current
        if asset["kind"]=="AUGMENTED_IMAGE":
            check("Current augmentation lineage",lambda:require_current(db,asset))
            from .augmentation_replay import verify
            check("Augmentation recipe replay",lambda:verify(db,asset))
    return {"assetId": identifier, "revision": expected_revision,
            "mode": "MOCK", "checks": checks,
            "preflightPassed": all(status in ("PASS", "NA") for _, status, _ in checks),
            "fullQcQualified": False}
