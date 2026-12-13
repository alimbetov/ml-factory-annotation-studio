"""Physical, bounded MOCK COCO dataset export from frozen reviewed receipts."""
from __future__ import annotations

import io
import os
from pathlib import Path
import tempfile
import zipfile

from .db import transaction
from .export import json_bytes
from .images import digest
from .mock_dataset import MockDatasetRegistry, SPLITS
from .mock_submission import strict_json, checksums, require

MAX_EXPORT = 512 * 1024 * 1024


def build(registry: MockDatasetRegistry, reviewer, dataset_id, version):
    snapshot = registry.get(reviewer,dataset_id,version)
    frozen = snapshot["manifest"]
    project = frozen["projectId"]
    payload = {}
    kinds = {}
    extra = {}
    total = 0

    def add(path, data, kind, **fields):
        nonlocal total
        require(path not in payload, "Duplicate export path")
        total += len(data)
        require(total <= MAX_EXPORT, "Dataset export size limit")
        payload[path] = data
        kinds[path] = kind
        extra[path] = fields

    coco = {"images":[],"annotations":[],"categories":[]}
    by_split = {s:{"images":[],"annotations":[],"categories":[]} for s in sorted(SPLITS)}
    taxonomy = None
    taxonomy_version = None
    groups, sources, hashes, image_ids = {}, {}, {}, set()
    qc_items = []
    for idx,item in enumerate(frozen["items"],1):
        # Preview revalidates the original package. If the retained runtime/taxonomy
        # cannot verify it today, fail closed instead of exporting unverifiable bytes.
        receipt,raw = registry.review.preview(reviewer,item["userId"],item["operationId"])
        require(receipt["receiptId"] == item["receiptId"] and digest(raw) == item["archiveSha256"]
                and receipt["manifestDigest"] == item["manifestDigest"]
                and receipt["assetId"] == item["imageId"]
                and receipt["revision"] == item["annotationRevision"], "Frozen receipt identity mismatch")
        with transaction(registry.authority.db) as db:
            decision = db.execute("""SELECT * FROM semantic_review_decisions
                WHERE project=? AND user_id=? AND operation_id=?""",
                (project,item["userId"],item["operationId"])).fetchone()
            require(decision is not None and decision["decision"] == "APPROVED"
                    and decision["receipt_id"] == item["receiptId"]
                    and decision["archive_sha"] == item["archiveSha256"]
                    and decision["manifest_sha"] == item["manifestDigest"]
                    and decision["reviewer"] == item["reviewer"]
                    and decision["decided_at"] == item["reviewedAt"], "Frozen review identity mismatch")
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            image = z.read("images/canonical.png")
            meta = strict_json(z.read("metadata.json"))
            ann = strict_json(z.read("annotation.json"))
            single = strict_json(z.read("instances.coco.json"))
            tax = z.read("taxonomy.json")
            source_qc = strict_json(z.read("qc-report.json"))
        require(digest(tax) == frozen["taxonomySha256"], "Frozen taxonomy checksum mismatch")
        if taxonomy is None:
            taxonomy, taxonomy_version = tax, ann["taxonomyVersion"]
            coco["categories"] = single["categories"]
            for part in by_split.values():
                part["categories"] = single["categories"]
        require(tax == taxonomy and ann["taxonomyVersion"] == taxonomy_version
                and single["categories"] == coco["categories"], "Mixed taxonomy")
        split = item["split"]
        require(split in SPLITS and meta["groupId"] == item["groupId"]
                and meta["sourceSha256"] == item["sourceSha256"]
                and meta["sourceId"] == item["sourceId"]
                and meta["sourceVersion"] == item["sourceVersion"]
                and meta["sourceOrigin"] == item["sourceOrigin"]
                and digest(image) == item["imageSha256"], "Frozen image/source mismatch")
        for mapping,key in ((groups,item["groupId"]),(sources,item["sourceSha256"]),(hashes,item["imageSha256"])):
            require(mapping.setdefault(key,split) == split, "Dataset split leakage")
        require(item["imageId"] not in image_ids, "Duplicate canonical image ID")
        image_ids.add(item["imageId"])
        require(len(single["images"]) == 1, "Single-image receipt required")
        src_image = single["images"][0]
        path = f"{split}/images/{idx:06d}.png"
        provenance = f"provenance/{idx:06d}.json"
        add(provenance,json_bytes({"datasetItem":item,"submissionMetadata":meta,
                                   "annotation":ann,"sourceQC":source_qc}),"METADATA")
        fields = dict(imageId=item["imageId"],imageVersion=ann["image"]["imageVersion"],
                      width=src_image["width"],height=src_image["height"],
                      sourceAssetId=item["sourceId"],groupId=item["groupId"],split=split,
                      provenancePath=provenance,annotationRevision=item["annotationRevision"])
        if item["sourceOrigin"].endswith("VIDEO"):
            fields["sourceVideoSha256"] = item["sourceSha256"]
        add(path,image,"CANONICAL_IMAGE",**fields)
        record = dict(src_image,id=idx,file_name=path)
        coco["images"].append(record)
        # Split-specific COCO paths are relative to that split's directory.
        by_split[split]["images"].append(dict(record,file_name=f"images/{idx:06d}.png"))
        for original in single["annotations"]:
            require(original["image_id"] == src_image["id"], "COCO image reference mismatch")
            annotation = dict(original,id=len(coco["annotations"])+1,image_id=idx)
            coco["annotations"].append(annotation)
            by_split[split]["annotations"].append(annotation)
        qc_items.append({"imageId":item["imageId"],"split":split,"sourcePreflight":True,
                         "receiptId":item["receiptId"]})
    require(taxonomy is not None, "Empty dataset")
    add("taxonomy.json",taxonomy,"OTHER")
    add("dataset-version.json",json_bytes(frozen),"METADATA")
    require(digest(payload["dataset-version.json"]) == snapshot["manifestSha256"], "Snapshot serialization mismatch")
    add("instances.json",json_bytes(coco,ascii_only=True),"COCO")
    for split,part in by_split.items():
        add(f"{split}/instances.json",json_bytes(part,ascii_only=True),"COCO")
    add("qc-report.json",json_bytes({"mode":"MOCK","qualification":"PREPARATION_ONLY",
        "trainingEligible":False,"datasetManifestSha256":snapshot["manifestSha256"],
        "groupCounts":frozen["groupCounts"],"items":qc_items,
        "limitations":["D6_UNAPPROVED","NO_NEAR_DUPLICATE_QUALIFICATION","NO_TRAINING_ADMISSION"]}),"QC_REPORT")
    files = [dict(assetId=f"payload-{i}",kind=kinds[path],path=path,sizeBytes=len(payload[path]),
                  sha256=digest(payload[path]),**extra[path]) for i,path in enumerate(sorted(payload),1)]
    manifest = {"schemaVersion":"2.0.0","packageId":"dataset-"+snapshot["manifestSha256"],
                "projectId":project,"packageType":"DATASET_EXPORT","createdAt":frozen["createdAt"],
                "taxonomyVersion":taxonomy_version,"files":files}
    payload["manifest.json"] = json_bytes(manifest)
    payload["checksums.sha256"] = checksums(payload)
    out = io.BytesIO()
    with zipfile.ZipFile(out,"w",compression=zipfile.ZIP_STORED) as z:
        for path in sorted(payload):
            entry = zipfile.ZipInfo(path,date_time=(1980,1,1,0,0,0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            z.writestr(entry,payload[path])
    require(out.tell() <= MAX_EXPORT,"Dataset archive size limit")
    return out.getvalue()


def write(registry, reviewer, dataset_id, version, destination):
    """Atomic no-overwrite publication on a filesystem supporting hard links."""
    destination = Path(destination)
    require(destination.suffix.lower() == ".zip", "Choose ZIP destination")
    require(not destination.exists() and not destination.is_symlink(), "Destination already exists")
    raw = build(registry,reviewer,dataset_id,version)
    fd, name = tempfile.mkstemp(prefix=".mlf-dataset-",suffix=".tmp",dir=destination.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd,"wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary,destination)  # Atomic create; never replace another file.
    finally:
        temporary.unlink(missing_ok=True)
    return {"path":str(destination),"sha256":digest(raw),"sizeBytes":len(raw)}
