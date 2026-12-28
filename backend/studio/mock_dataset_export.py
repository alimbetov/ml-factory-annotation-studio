"""Physical, bounded MOCK COCO dataset export from frozen reviewed receipts."""
from __future__ import annotations

import io
import os
import hashlib
from pathlib import Path
import tempfile
import zipfile

from .db import transaction
from .export import json_bytes
from .images import digest
from .mock_dataset import MockDatasetRegistry, SPLITS
from .mock_submission import strict_json, require

MAX_EXPORT = 512 * 1024 * 1024


def build(registry: MockDatasetRegistry, reviewer, dataset_id, version, *, output=None, package_id=None):
    from .cv2d_dataset_recipe import SNAPSHOT
    snapshot=registry.get(reviewer,dataset_id,version)
    if snapshot["manifest"]["schemaVersion"]==SNAPSHOT:
        from .cv2d_dataset_export import build_recipe
        return build_recipe(registry,reviewer,snapshot,output=output,package_id=package_id)
    out=io.BytesIO() if output is None else output
    with zipfile.ZipFile(out,"w",compression=zipfile.ZIP_STORED) as archive:
        _write_archive(archive,registry,reviewer,dataset_id,version,package_id=package_id)
    require(out.tell() <= MAX_EXPORT,"Dataset archive size limit")
    if output is None:return out.getvalue()

def _write_archive(archive,registry,reviewer,dataset_id,version,*,package_id=None):
    snapshot = registry.get(reviewer,dataset_id,version)
    frozen = snapshot["manifest"]
    require(frozen["schemaVersion"]=="MOCK_DATASET_SNAPSHOT_1","CV2D recipe export contract not admitted")
    project = frozen["projectId"]
    inventory={}
    total=0
    metadata_total=0

    def member(path,data):
        entry=zipfile.ZipInfo(path,date_time=(1980,1,1,0,0,0))
        entry.create_system=3
        entry.external_attr=0o100644 << 16
        archive.writestr(entry,data)

    def add(path, data, kind, **fields):
        nonlocal total,metadata_total
        require(path not in inventory,"Duplicate export path")
        total+=len(data)
        require(total<=MAX_EXPORT,"Dataset export size limit")
        if kind not in ("CANONICAL_IMAGE","AUGMENTED_IMAGE"):
            metadata_total+=len(data)
            require(metadata_total<=64*1024**2,"Dataset metadata budget exceeded")
        inventory[path]=dict(kind=kind,path=path,sizeBytes=len(data),sha256=digest(data),**fields)
        member(path,data)

    coco = {"images":[],"annotations":[],"categories":[]}
    by_split = {s:{"images":[],"annotations":[],"categories":[]} for s in sorted(SPLITS)}
    taxonomy = None
    taxonomy_version = None
    groups, sources, hashes, image_ids = {}, {}, {}, set()
    qc_items = []
    summary_metadata = {}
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
        if package_id is not None:
            summary_metadata[item["imageId"]]=dict(meta,imageDisposition=ann["imageDisposition"])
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
        derived=meta.get("format")=="MLF_MOCK_SEMANTIC_SUBMISSION_8"
        require(not derived or split=="TRAIN","SARA_TRAIN_ONLY")
        add(path,image,"AUGMENTED_IMAGE" if derived else "CANONICAL_IMAGE",**fields)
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
    require(inventory["dataset-version.json"]["sha256"] == snapshot["manifestSha256"], "Snapshot serialization mismatch")
    add("instances.json",json_bytes(coco,ascii_only=True),"COCO")
    for split,part in by_split.items():
        add(f"{split}/instances.json",json_bytes(part,ascii_only=True),"COCO")
    add("qc-report.json",json_bytes({"mode":"MOCK","qualification":"PREPARATION_ONLY",
        "trainingEligible":False,"datasetManifestSha256":snapshot["manifestSha256"],
        "groupCounts":frozen["groupCounts"],"items":qc_items,
        "limitations":["D6_UNAPPROVED","NO_NEAR_DUPLICATE_QUALIFICATION","NO_TRAINING_ADMISSION"]}),"QC_REPORT")
    if package_id is not None:
        from .dataset_summary import summarize
        passport=summarize(package_id,frozen,strict_json(taxonomy),taxonomy_version,coco,
            {p:f for p,f in inventory.items() if f["kind"] in ("CANONICAL_IMAGE","AUGMENTED_IMAGE")},summary_metadata)
        add("dataset-summary.json",json_bytes(passport),"METADATA")
    files = [dict(assetId=f"payload-{i}",**inventory[path]) for i,path in enumerate(sorted(inventory),1)]
    manifest = {"schemaVersion":"2.0.0","packageId":package_id or "dataset-"+snapshot["manifestSha256"],
                "projectId":project,"packageType":"DATASET_EXPORT","createdAt":frozen["createdAt"],
                "taxonomyVersion":taxonomy_version,"files":files}
    raw=json_bytes(manifest)
    member("manifest.json",raw)
    hashes={path:row["sha256"] for path,row in inventory.items()}
    hashes["manifest.json"]=digest(raw)
    member("checksums.sha256","".join(f"{hashes[path]}  {path}\n" for path in sorted(hashes)).encode("utf-8"))


def write(registry, reviewer, dataset_id, version, destination):
    """Atomic no-overwrite publication on a filesystem supporting hard links."""
    from .protected_paths import external_destination,publish_new
    from .storage_inventory import require_ingest_capacity
    destination = Path(destination)
    require(not destination.exists() and not destination.is_symlink(), "Destination already exists")
    roots=(registry.authority.root,)
    destination=external_destination(destination,roots=roots,suffix=".zip")
    require_ingest_capacity(destination.parent,estimated_bytes=MAX_EXPORT)
    fd,name=tempfile.mkstemp(prefix=".mlf-dataset-",suffix=".tmp",dir=destination.parent)
    temporary=Path(name)
    try:
        with os.fdopen(fd,"w+b") as stream:
            from .cv2d_dataset_recipe import SNAPSHOT
            snapshot=registry.get(reviewer,dataset_id,version)
            if snapshot["manifest"]["schemaVersion"]==SNAPSHOT:
                from .cv2d_dataset_export import build_recipe
                def publish():
                    nonlocal size,sha
                    stream.flush();os.fsync(stream.fileno())
                    size=stream.tell();stream.seek(0)
                    sha=hashlib.file_digest(stream,"sha256").hexdigest()
                    # Close explicitly before the no-overwrite link on Windows.
                    stream.close()
                    publish_new(temporary,external_destination(destination,roots=roots,suffix=".zip"))
                size=sha=None
                build_recipe(registry,reviewer,snapshot,output=stream,publish=publish)
            else:
                build(registry,reviewer,dataset_id,version,output=stream)
                stream.flush();os.fsync(stream.fileno())
                size=stream.tell();stream.seek(0)
                sha=hashlib.file_digest(stream,"sha256").hexdigest()
        if snapshot["manifest"]["schemaVersion"]!=SNAPSHOT:
            publish_new(temporary,external_destination(destination,roots=roots,suffix=".zip"))
    finally:temporary.unlink(missing_ok=True)
    return {"path":str(destination),"sha256":sha,"sizeBytes":size}
