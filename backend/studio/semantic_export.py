"""Local, single-image semantic COCO snapshot (not LIVE submission or package v2)."""
from __future__ import annotations

import io
import json
import zipfile

from . import typed_attributes
from .db import transaction, latest_revision
from .export import json_bytes
from .geometry import validate_objects, coco_stats
from .images import digest
from .mock_qc import inspect_revision
from .semantic_binding import binding, revision_binding, snapshot_for, instance_rows, image_disposition


def export_semantic_revision(studio, identifier, expected_revision):
    with transaction(studio.db_path) as db:
        asset = studio._asset(db, identifier)
        rev = latest_revision(db, identifier)
        if rev is None or rev["revision"] != expected_revision or rev["status"] != "APPROVED":
            raise ValueError("Select exact locally approved revision")
        bound = binding(db, identifier)
        pinned = revision_binding(db, identifier, expected_revision)
        if bound is None or pinned is None:
            raise ValueError("Project taxonomy binding required")
        snapshot = snapshot_for(db, bound)
        report = inspect_revision(studio, identifier, expected_revision, connection=db)
        if not report["preflightPassed"]:
            raise ValueError("Semantic export preflight failed")
        rows = instance_rows(snapshot)
        categories = {c["id"]: c for c in rows}
        objects = validate_objects(json.loads(rev["objects_json"]), asset["width"], asset["height"], categories)
        path = "images/" + identifier + ".png"
        coco = {"info": {"description": "MLF local semantic preview; not a server-approved dataset"},
                "licenses": [],
                "images": [{"id": 1, "file_name": path, "width": asset["width"], "height": asset["height"]}],
                "categories": [{"id": c["coco_id"], "name": c["name"], "supercategory": c["supercategory"]}
                               for c in rows], "annotations": []}
        instances = []
        for i, obj in enumerate(objects, 1):
            stats = coco_stats(obj, asset["width"], asset["height"])
            category = categories[obj["categoryId"]]
            coco["annotations"].append({"id": i, "image_id": 1, "category_id": category["coco_id"],
                "segmentation": stats["segmentation"], "area": stats["area"], "bbox": stats["bbox"], "iscrowd": 0})
            instances.append({"instanceId": obj["id"], "categoryId": obj["categoryId"],
                              "cocoCategoryId": category["coco_id"], "cocoAnnotationId": i})
        metadata = {"format": "MLF_LOCAL_SEMANTIC_PREVIEW_1", "mode": "MOCK",
            "serverAccepted": False, "review": "LOCAL_ONLY", "split": "UNASSIGNED",
            "projectId": pinned["project_id"], "taxonomyId": pinned["taxonomy_id"],
            "taxonomyVersion": pinned["version"], "taxonomySha256": pinned["sha"],
            "imageId": identifier, "imageSha256": pinned["canonical_sha"],
            "sourceSha256": asset["source_sha"], "groupId": asset["group_id"],
            "parentImageId": asset["parent_id"], "parentAnnotationRevision": asset["parent_revision"],
            "annotationRevision": expected_revision,
            "imageDisposition": image_disposition(db,identifier,expected_revision,objects),
            "materialClassification": {"categoryIds": json.loads(pinned["material_json"])},
            "instances": instances}
        if typed_attributes.definitions(snapshot):
            metadata["format"] = "MLF_LOCAL_SEMANTIC_PREVIEW_2"
            metadata["attributes"] = typed_attributes.read(db,identifier,expected_revision,required_record=True)
        taxonomy_raw = db.execute("""SELECT payload FROM project_taxonomy_snapshots
            WHERE project_id=? AND taxonomy_id=? AND version=?""",
            (pinned["project_id"], pinned["taxonomy_id"], pinned["version"])).fetchone()[0]
        from .category_wire import adapter_for
        from .project_taxonomy import Descriptor
        adapter = adapter_for(Descriptor(pinned["project_id"],pinned["taxonomy_id"],pinned["version"],pinned["sha"],len(taxonomy_raw)),taxonomy_raw)
        if adapter is not None:
            metadata["format"] = "MLF_LOCAL_SEMANTIC_PREVIEW_CODE_TITLE_2"
            if adapter.profile_code is not None:
                metadata["categoryContractVersion"] = "2.0.0"
                metadata["categoryCodeProfile"] = adapter.profile_code
            metadata["materialClassification"] = adapter.encode_material(metadata["materialClassification"]["categoryIds"])
            for instance in metadata["instances"]:
                instance.update(adapter.reference(instance.pop("categoryId"),"INSTANCE"))
        payload = {path: asset["canonical_blob"], "instances.json": json_bytes(coco, ascii_only=True),
                   "metadata.json": json_bytes(metadata), "taxonomy.json": taxonomy_raw,
                   "qc-preflight.json": json_bytes(report)}
        if asset["operation"]=="ROTATE_AFFINE":
            recipe=db.execute("SELECT recipe_json FROM augmentation_recipes WHERE asset_id=?",(identifier,)).fetchone()
            if recipe is None:raise ValueError("Missing rotation provenance")
            recipe=json.loads(recipe[0])
            if "sourceAware" in recipe:
                payload["sara-provenance.json"]=json_bytes({"format":"MLF_SARA_LOCAL_PROVENANCE_1",
                    "imageId":identifier,"imageSha256":asset["canonical_sha"],"annotationRevision":expected_revision,
                    "annotationCoordinateSpace":"OUTPUT_PIXEL_EDGES","outputSize":[asset["width"],asset["height"]],
                    "coverageReview":"LOCAL_CONFIRMED","recipe":recipe})
        payload["checksums.sha256"] = "".join(
            f"{digest(data)}  {name}\n" for name, data in sorted(payload.items())).encode("utf-8")
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, data in sorted(payload.items()):
                archive.writestr(name, data)
        return out.getvalue()
