"""Versioned physical CV2D recipe projection, separate from legacy dataset bytes.

MOCK preparation only: no training authorization, SARA or LIVE admission.
Every included frozen item is revalidated against its exact current authority.
"""
from collections import Counter
import io
import zipfile
import numpy as np
from PIL import Image
from pycocotools import mask as coco_mask

from . import cv2d_submission as wire
from .cv2d_dataset_recipe import (SNAPSHOT, SPLITS, _check, _previous_state,
    _vector, _near_duplicate_warnings, perceptual_hash)
from .cv2d_geometry import aabb_views, oriented_box, semantic_mask
from .cv2d_task_policy import build_evidence, verify_policy
from .db import transaction
from .geometry import coco_stats
from .project_taxonomy import TaxonomyAuthority, parse_snapshot
from .training_class_mapping import (canonical, digest, json_object, require,
    build_cv2d_mapping, verify_cv2d_mapping, cv2d_encode, cv2d_classification_target)

VERSION = "CV2D_DATASET_EXPORT_1"
PROJECTION = "CV2D_DATASET_PROJECTION_1"
SUMMARY = "CV2D_DATASET_SUMMARY_1"
ADAPTERS = {
    "OBJECT_DETECTION": "TORCHVISION_FASTER_RCNN",
    "INSTANCE_SEGMENTATION": "TORCHVISION_MASK_RCNN",
    "SEMANTIC_SEGMENTATION": "SEMANTIC_MASK",
    "ANOMALY_DETECTION": "ANOMALY_CONDITION",
    "ORIENTED_BOUNDING_BOX": "YOLO_OBB",
}


def adapter_for(policy):
    if policy["taskProfile"] == "CLASSIFICATION":
        return {"SINGLE_LABEL": "CLASSIFICATION_SINGLE",
                "MULTI_LABEL": "CLASSIFICATION_MULTI"}[policy["classificationMode"]]
    return ADAPTERS[policy["taskProfile"]]


def _identity(item, receipt, info, rev, source):
    require(all(item[k] == v for k, v in {
        "receiptId": receipt["receiptId"], "archiveSha256": info["archiveSha256"],
        "manifestDigest": info["manifestDigest"], "imageId": rev["imageId"],
        "imageSha256": rev["imageSha256"], "annotationRevision": info["revision"],
        "sourceId": source["sourceId"], "sourceVersion": source["sourceVersion"],
        "sourceSha256": source["sourceSha256"], "sourceOrigin": source["sourceOrigin"],
        "groupId": source["groupId"],
    }.items()), "RECIPE_EXPORT_RECEIPT_IDENTITY")


def _review_identity(item, decision):
    require(item["reviewer"] == decision["reviewer"]
            and item["reviewedAt"] == decision["decided_at"],
            "RECIPE_EXPORT_REVIEW_IDENTITY")


def assert_current(registry, reviewer, snapshot, db, checked):
    """Call under the existing authority write reservation at publication."""
    frozen = snapshot["manifest"]
    project = registry.review._project(reviewer)
    require(project == frozen["projectId"], "RECIPE_EXPORT_SCOPE")
    require(registry._read_snapshot(db, project, frozen["datasetId"], frozen["version"])
            == snapshot, "RECIPE_EXPORT_SNAPSHOT_CHANGED")
    _previous_state(registry, db, project, frozen["datasetId"], frozen["policySha256"])
    require(len(checked) == len(frozen["items"]), "RECIPE_EXPORT_INVENTORY")
    for item, (receipt, info, source) in zip(frozen["items"], checked):
        decision = _check(registry, db, project, item["userId"], item["operationId"],
                          receipt, info, source)
        _review_identity(item, decision)


def _png(array):
    stream = io.BytesIO()
    Image.fromarray(array).save(stream, format="PNG")
    return stream.getvalue()


def _target(policy, facts, result, rev, mapping, tax, split, mask_path):
    """Return explicit adapter target and optional lossless indexed/binary PNG."""
    profile = policy["taskProfile"]
    w, h = rev["width"], rev["height"]
    by_id = {c["categoryId"]: c["code"] for c in tax["categories"]}
    objects = rev["objects"]
    if profile == "CLASSIFICATION":
        return {"classification": cv2d_classification_target(mapping, facts["classStates"])}, None
    if profile == "SEMANTIC_SEGMENTATION":
        selected = {r["category_code"] for r in mapping["classes"]}
        indices = {k: cv2d_encode(mapping, code) for k, code in by_id.items()
                   if code in selected}
        mask, stats = semantic_mask(objects, w, h, indices,
            background_confirmed=facts["pixelCoverage"] == "WHOLE_DOMAIN")
        require(stats == result["details"] and stats["ignoreIndex"] == mapping["ignore_index"],
                "RECIPE_EXPORT_SEMANTIC_MISMATCH")
        return {"maskPath": mask_path, "pixelCoverage": facts["pixelCoverage"],
                "backgroundIndex": 0, "ignoreIndex": stats["ignoreIndex"],
                "dtype": str(mask.dtype)}, _png(mask)
    if profile == "ANOMALY_DETECTION":
        condition, truth = facts["conditionStatus"], facts["pixelTruth"]
        require(split != "TRAIN" or condition == "NORMAL", "RECIPE_EXPORT_ANOMALY_TRAIN")
        full = truth in ("VERIFIED_EMPTY", "VERIFIED_COMPLETE_MASK")
        target = {"conditionStatus": condition, "conditionIndex": mapping["condition_indices"][condition],
                  "pixelTruth": truth, "normalFitCandidate": split == "TRAIN",
                  "pixelEvaluationCandidate": split != "TRAIN" and full}
        if not full:
            return target, None
        selected = {r["category_code"] for r in mapping["classes"]}
        mask = np.zeros((h, w), dtype=np.uint8)
        for obj in objects:
            if by_id[obj["categoryId"]] in selected:
                mask |= coco_mask.decode(coco_stats(obj, w, h)["rle"])
        require(bool(mask.any()) == (truth == "VERIFIED_COMPLETE_MASK"),
                "RECIPE_EXPORT_ANOMALY_MASK")
        return dict(target, maskPath=mask_path, dtype="uint8"), _png(mask)
    rows = []
    for obj in objects:
        row = {"objectId": obj["id"], "classIndex": cv2d_encode(mapping, by_id[obj["categoryId"]])}
        if profile == "OBJECT_DETECTION":
            row["boxXYXY"] = aabb_views(obj, w, h,by_id)["torchvisionXYXY"]
        elif profile == "INSTANCE_SEGMENTATION":
            stats = coco_stats(obj, w, h)
            rle = stats["rle"]
            row.update(maskRle={"size": list(rle["size"]), "counts": rle["counts"].decode("ascii")},
                       bboxXYWH=stats["bbox"], area=stats["area"])
        else:
            box = oriented_box(obj, w, h,by_id)
            require(box["withinImage"], "RECIPE_EXPORT_OBB_OUTSIDE_IMAGE")
            row["cornersXY"] = box["cornersXY"]
            row["normalizedCorners"] = [v for x, y in box["cornersXY"] for v in (x/w, y/h)]
        rows.append(row)
    return {"objects": rows}, None


def build_recipe(registry, reviewer, snapshot, *, output=None, package_id=None, publish=None):
    """Same bounded ZIP budget and deterministic members as the existing export.

    publish is only used by the atomic physical writer (after all bytes close).
    """
    from .mock_dataset_export import MAX_EXPORT
    frozen = snapshot["manifest"]
    require(frozen["schemaVersion"] == SNAPSHOT, "RECIPE_EXPORT_CONTRACT")
    project, policy_sha = frozen["projectId"], frozen["policySha256"]
    if package_id is not None:
        from .dataset_summary import filenames
        filenames(project,package_id)
    require(registry.review._project(reviewer) == project, "RECIPE_EXPORT_SCOPE")
    out = io.BytesIO() if output is None else output
    checked, fingerprints, strata = [], [], {s: Counter() for s in SPLITS}
    inventory, rows = {}, []
    total = metadata = 0
    coco = {"images": [], "annotations": [], "categories": []}
    splits = {s: {"images": [], "annotations": [], "categories": []} for s in SPLITS}
    frozen_raw = canonical(frozen)
    require(digest(frozen_raw) == snapshot["manifestSha256"], "RECIPE_EXPORT_SNAPSHOT_BYTES")
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_STORED) as z:
        def member(path, raw):
            entry = zipfile.ZipInfo(path, date_time=(1980,1,1,0,0,0))
            entry.external_attr = 0o100644 << 16
            z.writestr(entry, raw)

        def add(path, raw, kind):
            nonlocal total, metadata
            require(path not in inventory, "RECIPE_EXPORT_DUPLICATE_PATH")
            total += len(raw)
            if kind not in ("CANONICAL_IMAGE", "TARGET_MASK"):
                metadata += len(raw)
            require(total <= MAX_EXPORT and metadata <= 64*1024**2,
                    "RECIPE_EXPORT_BUDGET")
            inventory[path] = {"path": path, "kind": kind, "sizeBytes": len(raw), "sha256": digest(raw)}
            member(path, raw)
            return dict(inventory[path])

        with transaction(registry.authority.db) as db:
            _previous_state(registry, db, project, frozen["datasetId"], policy_sha)
        mapping = policy = None
        for idx, item in enumerate(frozen["items"], 1):
            user, operation = item["userId"], item["operationId"]
            receipt, raw = registry.review.preview(reviewer, user, operation, cv2d=True)
            session = registry.authority.replay_session(user, project)
            info = wire.validate(raw, session, registry.authority)
            payload = wire._read(raw)
            rev = json_object(payload["annotation.json"])
            meta = json_object(payload["metadata.json"])
            source = meta["source"]
            _identity(item, receipt, info, rev, source)
            with transaction(registry.authority.db) as db:
                decision = _check(registry, db, project, user, operation, receipt, info, source)
                _review_identity(item, decision)
            checked.append((receipt, info, source))
            d,t = TaxonomyAuthority(registry.authority).historical(session, info["taxonomySha256"])
            require(d.sha256 == frozen["taxonomySha256"] and t == payload["taxonomy.json"],
                    "RECIPE_EXPORT_TAXONOMY")
            bundle = json_object(payload["task-policies.json"])
            require(policy_sha in bundle, "RECIPE_EXPORT_POLICY_MISSING")
            p_raw = canonical(bundle[policy_sha])
            p = verify_policy(p_raw, policy_sha, d, t)
            require(p["taskProfile"] == frozen["taskProfile"], "RECIPE_EXPORT_PROFILE")
            tax = parse_snapshot(d,t)
            single = json_object(payload["instances.coco.json"])
            if mapping is None:
                policy = p
                adapter = adapter_for(p)
                map_raw = build_cv2d_mapping(d,t,frozen_raw,snapshot["manifestSha256"],p_raw,policy_sha,adapter)
                mapping = verify_cv2d_mapping(map_raw,digest(map_raw),d,t,frozen_raw,
                           snapshot["manifestSha256"],p_raw,policy_sha,adapter)
                add("taxonomy.json", t, "METADATA")
                add("task-policy.json", p_raw, "METADATA")
                add("class-mapping.json", map_raw, "METADATA")
                coco["categories"] = single["categories"]
                for part in splits.values(): part["categories"] = coco["categories"]
            require(policy == p and single["categories"] == coco["categories"], "RECIPE_EXPORT_MIXED_POLICY")
            evidence = json_object(payload["task-evidence.json"])
            claim = evidence["entries"][policy_sha]
            facts = claim["evidence"]["facts"]
            _, result = build_evidence(d,t,p_raw,policy_sha,rev,facts)
            require(result["status"] == "CANDIDATE_READY", "RECIPE_EXPORT_TASK_BLOCKED")
            split = item["split"]
            strata[split].update(_vector(p,rev,facts,result,tax))
            image = payload["images/canonical.png"]
            require(digest(image) == item["imageSha256"], "RECIPE_EXPORT_IMAGE_SHA")
            fingerprints.append({"dhash": perceptual_hash(image)})
            stem = f"{idx:06d}"
            image_path = f"{split}/images/{stem}.png"
            target_path = f"{split}/targets/{stem}.json"
            mask_path = f"{split}/targets/{stem}.png"
            provenance_path = f"provenance/{stem}.json"
            image_file = add(image_path,image,"CANONICAL_IMAGE")
            target, mask = _target(p,facts,result,rev,mapping,tax,split,mask_path)
            artifacts = [add(target_path,canonical(target),"TARGET")]
            if mask is not None: artifacts.append(add(mask_path,mask,"TARGET_MASK"))
            # Exact immutable source documents, including the entire reviewed
            # evidence set, not just the selected claim.
            provenance = {"datasetItem": item, "receipt": receipt, "annotation": rev,
                          "submissionMetadata": meta, "taskPolicies": bundle,
                          "taskEvidence": evidence,
                          "submissionManifest": json_object(payload["manifest.json"])}
            provenance_file = add(provenance_path,canonical(provenance),"METADATA")
            rows.append({"datasetItem":item,"evidenceSetSha256":info["evidenceSha256"],
                         "evidenceSha256":claim["evidenceSha256"],"status":"INCLUDED",
                         "image":image_file,"provenance":provenance_file,"artifacts":artifacts})
            src = single["images"][0]
            record = dict(src,id=idx,file_name=image_path)
            coco["images"].append(record)
            splits[split]["images"].append(dict(record,file_name=f"images/{stem}.png"))
            for original in single["annotations"]:
                ann = dict(original,id=len(coco["annotations"])+1,image_id=idx)
                coco["annotations"].append(ann)
                splits[split]["annotations"].append(ann)
        require(mapping is not None and {s:dict(v) for s,v in strata.items()} == frozen["strata"],
                "RECIPE_EXPORT_STRATA")
        require(not _near_duplicate_warnings(fingerprints,frozen["items"],lambda:None),
                "RECIPE_EXPORT_NEAR_DUPLICATE")
        add("dataset-version.json",frozen_raw,"METADATA")
        add("instances.json",canonical(coco),"COCO")
        for split,part in splits.items():
            add(f"{split}/instances.json",canonical(part),"COCO")
        identity = {"projectId":project,"datasetId":frozen["datasetId"],"datasetVersion":frozen["version"],
                    "datasetManifestSha256":snapshot["manifestSha256"],"policySha256":policy_sha,
                    "mappingSha256":digest(mapping.raw),"taskProfile":frozen["taskProfile"],
                    "adapter":mapping["model_adapter"],"mode":"MOCK","qualification":"PREPARATION_ONLY","trainingEligible":False}
        # COCO is exact source geometry when the selected adapter uses a
        # different target type. Never present it as semantic/anomaly truth.
        coco_role = "TASK_GEOMETRY" if frozen["taskProfile"] in (
            "OBJECT_DETECTION","INSTANCE_SEGMENTATION") else "SOURCE_GEOMETRY_ONLY"
        projection = dict(identity,schemaVersion=PROJECTION,cocoRole=coco_role,items=rows)
        proj_file = add("projection.json",canonical(projection),"METADATA")
        counts = {s:sum(i["split"]==s for i in frozen["items"]) for s in SPLITS}
        summary = dict(identity,schemaVersion=SUMMARY,packageId=package_id or "dataset-"+snapshot["manifestSha256"],
                       projectionSha256=proj_file["sha256"],cocoRole=coco_role,
                       materialCounts=counts,groupCounts=frozen["groupCounts"],strata=frozen["strata"],
                       exclusions=frozen["excluded"],
                       limitations=["NO_TRAINING_ADMISSION","NEAR_DUPLICATE_SCREENING_ONLY",
                                    "NO_CV2D_SARA_ADMISSION"])
        summary_raw=canonical(summary)
        require(len(summary_raw)<=4*1024**2,"RECIPE_EXPORT_SUMMARY_BUDGET")
        add("dataset-summary.json",summary_raw,"METADATA")
        add("qc-report.json",canonical(dict(summary,reviewedItems=len(rows))),"QC_REPORT")
        manifest = {"schemaVersion":VERSION,"packageId":summary["packageId"],"projectId":project,
                    "packageType":"DATASET_EXPORT","createdAt":frozen["createdAt"],
                    "files":[inventory[p] for p in sorted(inventory)]}
        manifest_raw = canonical(manifest)
        member("manifest.json",manifest_raw)
        hashes = {p:r["sha256"] for p,r in inventory.items()}
        hashes["manifest.json"] = digest(manifest_raw)
        member("checksums.sha256","".join(f"{hashes[p]}  {p}\n" for p in sorted(hashes)).encode())
    end=out.tell()
    require(end <= MAX_EXPORT, "RECIPE_EXPORT_ARCHIVE_BUDGET")
    # Read the actual finished archive, independently of the target writer.
    from .cv2d_dataset_reader import read
    out.seek(0)
    with zipfile.ZipFile(out) as exported:
        read(exported,project=project,package_id=summary["packageId"])
    out.seek(end)
    # Freeze/review/policy/receipt is re-read under one writer reservation,
    # not a stale UI snapshot. No persistent authority state is changed.
    with transaction(registry.authority.db,write=True) as db:
        assert_current(registry,reviewer,snapshot,db,checked)
        if publish is not None: publish()
    if output is None: return out.getvalue()
