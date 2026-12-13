"""Create a local, immutable COCO dataset snapshot, not a LIVE submission."""
from __future__ import annotations

import io
import json
import sqlite3
import uuid
import zipfile

from .db import latest_revision, utc_now
from .geometry import CATEGORIES, coco_stats, validate_objects
from .images import digest
from .taxonomy import catalog, labels, revision_version
from .augmentation import EXTRA_OPERATIONS


def json_bytes(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def collect_snapshot(db: sqlite3.Connection, project_id: str):
    assets = db.execute("SELECT * FROM assets WHERE project_id=? ORDER BY created_at, id", (project_id,)).fetchall()
    approved = []
    skipped = 0
    for asset in assets:
        revision = latest_revision(db, asset["id"])
        if revision is None or revision["status"] != "APPROVED":
            skipped += 1
            continue
        objects = validate_objects(json.loads(revision["objects_json"]), asset["width"], asset["height"], labels(db))
        if not objects:
            raise ValueError("Подтверждённая ревизия не содержит объектов")
        if digest(asset["canonical_blob"]) != asset["canonical_sha"]:
            raise ValueError("Контрольная сумма изображения не совпадает; экспорт остановлен")
        preparation = None
        if asset["operation"] == "PREPARE":
            row=db.execute("SELECT * FROM preparation_recipes WHERE asset_id=?",(asset["id"],)).fetchone()
            parent=db.execute("SELECT canonical_sha,group_id FROM assets WHERE id=? AND project_id=?",(asset["parent_id"],project_id)).fetchone()
            if row is None or parent is None or row["parent_id"]!=asset["parent_id"]:
                raise ValueError("Missing preparation lineage")
            preparation=json.loads(row["recipe_json"])
            if (preparation["inputSha256"]!=parent["canonical_sha"] or preparation["outputSha256"]!=asset["canonical_sha"]
                    or parent["group_id"]!=asset["group_id"]):
                raise ValueError("Invalid preparation lineage")
        elif asset["parent_id"]:
            parent = db.execute("SELECT status FROM annotation_revisions WHERE asset_id=? AND revision=?",
                                (asset["parent_id"], asset["parent_revision"])).fetchone()
            if parent is None or parent["status"] != "APPROVED":
                raise ValueError("Исходная ревизия аугментации не подтверждена")
        augmentation=None
        if asset["operation"] in EXTRA_OPERATIONS:
            row=db.execute("SELECT recipe_json FROM augmentation_recipes WHERE asset_id=?",(asset["id"],)).fetchone()
            parent=db.execute("SELECT canonical_sha,group_id FROM assets WHERE id=?",(asset["parent_id"],)).fetchone()
            if row is None or parent is None: raise ValueError("Missing augmentation recipe")
            augmentation=json.loads(row[0])
            if augmentation["inputSha256"]!=parent["canonical_sha"] or augmentation["outputSha256"]!=asset["canonical_sha"] or parent["group_id"]!=asset["group_id"]:
                raise ValueError("Invalid augmentation lineage")
        approved.append((dict(asset, preparation=preparation, augmentation=augmentation, taxonomy_version=revision_version(db,asset["id"],revision["revision"])), revision, objects))
    if not approved:
        raise ValueError("Нет локально подтверждённых изображений для экспорта")
    fingerprint = digest(json_bytes({"included": [[a["id"], r["revision"], a["canonical_sha"], digest(json_bytes(objects))]
                                                  for a, r, objects in approved], "skipped": skipped,"taxonomy":catalog(db)}))
    return approved, skipped, fingerprint


def build_dataset(project_id: str, approved, skipped: int, categories=None) -> bytes:
    categories=categories if categories is not None else [{"id":key,"coco_id":n,"name":name,"supercategory":"object","introduced_version":1} for n,(key,name) in enumerate(CATEGORIES.items(),1)]
    payload: dict[str, bytes] = {}
    files: list[dict] = []
    coco: dict = {"info": {"description": "ML Factory MOCK preparation dataset; TRAIN only"},
                  "licenses": [], "images": [], "annotations": [],
                  "categories": [{"id": row["coco_id"],"name":row["name"],"supercategory":row["supercategory"]} for row in categories]}
    category_ids = {row["id"]:row["coco_id"] for row in categories}

    def add(path: str, content: bytes, identifier: str, kind: str, **fields):
        if path in payload:
            raise ValueError("Повторяющийся путь в экспортируемом пакете")
        payload[path] = content
        files.append({"assetId": identifier, "kind": kind, "path": path, "sizeBytes": len(content),
                      "sha256": digest(content), **fields})

    for image_id, (asset, revision, objects) in enumerate(approved, 1):
        identifier = asset["id"]
        image_path = f"images/{identifier}.png"
        prov_path = f"provenance/{identifier}.json"
        provenance = {"imageId": identifier, "imageSha256": asset["canonical_sha"],
                      "sourceAssetId": asset["source_id"], "sourceSha256": asset["source_sha"],
                      "parentImageId": asset["parent_id"], "parentAnnotationRevision": asset["parent_revision"],
                      "operation": asset["operation"], "annotationRevision": revision["revision"], "taxonomyVersion": asset.get("taxonomy_version",1),
                      "review": "MOCK_LOCAL", "split": "TRAIN", "groupId": asset["group_id"]}
        if asset.get("augmentation") is not None:
            provenance["augmentation"]=asset["augmentation"]
        if asset.get("preparation") is not None:
            provenance["preparation"]=asset["preparation"]
        add(prov_path, json_bytes(provenance), f"provenance-{identifier}", "OTHER")
        add(image_path, asset["canonical_blob"], f"image-{identifier}", asset["kind"],
            imageId=identifier, imageVersion=1, width=asset["width"], height=asset["height"],
            sourceAssetId=asset["parent_id"] or asset["source_id"], groupId=asset["group_id"],
            split="TRAIN", provenancePath=prov_path, annotationRevision=revision["revision"])
        coco["images"].append({"id": image_id, "file_name": image_path, "width": asset["width"],
                               "height": asset["height"]})
        for obj in objects:
            stats = coco_stats(obj, asset["width"], asset["height"])
            coco["annotations"].append({"id": len(coco["annotations"]) + 1, "image_id": image_id,
                                        "category_id": category_ids[obj["categoryId"]], "iscrowd": 0,
                                        "segmentation": stats["segmentation"], "area": stats["area"],
                                        "bbox": stats["bbox"]})
    add("instances.json", json_bytes(coco), "coco", "COCO")
    add("qc-report.json", json_bytes({"mode": "MOCK", "review": "LOCAL_ONLY", "split": "TRAIN_ONLY",
                                       "includedImages": len(approved), "excludedDrafts": skipped,
                                       "limitations": ["No independent review", "No validation or test split"]}),
        "qc-report", "QC_REPORT")
    manifest = {"schemaVersion": "2.0.0", "packageId": f"dataset-{uuid.uuid4()}",
                "projectId": project_id, "packageType": "DATASET_EXPORT", "createdAt": utc_now(),
                "taxonomyVersion": f"mock-v{max(row['introduced_version'] for row in categories)}", "files": files}
    payload["manifest.json"] = json_bytes(manifest)
    checksums = "".join(f"{digest(payload[path])}  {path}\n" for path in sorted(payload, key=lambda s: s.encode("utf-8")))
    payload["checksums.sha256"] = checksums.encode("utf-8")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(payload):
            archive.writestr(path, payload[path])
    return out.getvalue()
