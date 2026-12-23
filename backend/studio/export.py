"""Create a local, immutable COCO dataset snapshot, not a LIVE submission."""
from __future__ import annotations

import hashlib
import io
import json
import re
import sqlite3
import struct
import uuid
import zipfile
import zlib

MAX_METADATA_BYTES=64*1024*1024
MAX_LEGACY_BYTES=128*1024*1024
MAX_ASSETS=10000
MAX_MOCK_ARCHIVE_BYTES=512*1024*1024
# Two members per asset plus four package members. The existing producer
# uses short generated asset IDs; 16 MiB comfortably bounds its ZIP
# directory, manifest and checksum ledger without buffering payloads.
MAX_MOCK_INDEX_BYTES=MAX_METADATA_BYTES//4
from fractions import Fraction

from .db import latest_revision, utc_now
from .geometry import CATEGORIES, coco_stats, validate_objects
from .images import digest
from .taxonomy import catalog, labels, revision_version
from .semantic_binding import binding, revision_binding, labels_for
from .augmentation import EXTRA_OPERATIONS
from .augmentation_lineage import stale_reason
from .video import MAX_SOURCE_BYTES, int64


def json_bytes(value: object, *, ascii_only: bool = False) -> bytes:
    return (json.dumps(value, ensure_ascii=ascii_only, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def video_lineage(db: sqlite3.Connection, asset, project_id: str, verified_sources: set[str]):
    """Follow preparation/augmentation parents to the verified source video frame."""
    current = asset
    visited = set()
    while current is not None:
        if current["id"] in visited or len(visited) >= 100:
            raise ValueError("Video lineage contains a cycle")
        visited.add(current["id"])
        row = db.execute("""SELECT f.*, v.source_sha, v.size_bytes, v.group_id,
                                   v.metadata_json AS video_metadata_json, v.rowid AS video_rowid
                            FROM video_frames f JOIN video_sources v ON v.id=f.video_id
                            WHERE f.asset_id=? AND v.project_id=?""", (current["id"], project_id)).fetchone()
        if row is not None:
            metadata = json.loads(row["metadata_json"])
            source_metadata = json.loads(row["video_metadata_json"])
            shared = ("sourceVideoId", "sourceVideoSha256", "sourceSizeBytes", "streamIndex", "sourceWidth",
                      "sourceHeight", "sourceStreamStartPts", "timeBaseNumerator", "timeBaseDenominator",
                      "displayRotation", "sampleAspectRatio", "ffmpegVersion", "ffprobeVersion", "selectionMethod", "intervalUs")
            if (any(metadata.get(key) != source_metadata.get(key) for key in shared)
                    or row["video_id"] != asset["source_id"] or row["source_sha"] != asset["source_sha"]
                    or row["group_id"] != asset["group_id"] or digest(row["frame_blob"]) != row["frame_sha"]
                    or digest(current["canonical_blob"]) != current["canonical_sha"]
                    or metadata.get("sourceVideoId") != row["video_id"]
                    or metadata.get("sourceVideoSha256") != row["source_sha"]
                    or metadata.get("decodedFrameIndex") != row["decoded_index"]
                    or metadata.get("frameSha256") != row["frame_sha"]
                    or metadata.get("canonicalSha256") != current["canonical_sha"]):
                raise ValueError("Video frame lineage or checksum mismatch")
            try:
                pts = int64(metadata["sourcePts"], "sourcePts")
                start = int64(metadata["sourceStreamStartPts"], "sourceStreamStartPts")
                actual_us = int64(metadata["relativeTimestampUs"], "relativeTimestampUs")
                numerator, denominator = metadata["timeBaseNumerator"], metadata["timeBaseDenominator"]
                if (type(numerator) is not int or type(denominator) is not int or numerator < 1 or denominator < 1
                        or metadata["timestampStatus"] != "VERIFIED"
                        or round(Fraction((pts - start) * numerator * 1_000_000, denominator)) != actual_us
                        or actual_us < 0):
                    raise ValueError("Invalid video timestamp")
            except (KeyError, ValueError, TypeError, ZeroDivisionError) as exc:
                raise ValueError("Video timestamp mismatch") from exc
            if row["video_id"] not in verified_sources:
                hasher = hashlib.sha256()
                total = 0
                with db.blobopen("video_sources", "source_blob", row["video_rowid"], readonly=True) as blob:
                    if not 0 < row["size_bytes"] <= MAX_SOURCE_BYTES or len(blob) != row["size_bytes"]:
                        raise ValueError("Source video checksum mismatch")
                    while chunk := blob.read(1024 * 1024):
                        hasher.update(chunk)
                        total += len(chunk)
                if total != row["size_bytes"] or hasher.hexdigest() != row["source_sha"]:
                    raise ValueError("Source video checksum mismatch")
                verified_sources.add(row["video_id"])
            return metadata
        parent_id = current["parent_id"]
        current = (db.execute("SELECT * FROM assets WHERE id=? AND project_id=?", (parent_id, project_id)).fetchone()
                   if parent_id else None)
    if asset["source_format"] == "VIDEO_FRAME":
        raise ValueError("Missing video frame lineage")
    return None


def collect_snapshot(db: sqlite3.Connection, project_id: str, *, metadata_only=False, checkpoint=lambda:None, stale_excluded=None):
    # Select only metadata for all rows; load one approved image at a time.
    assets = db.execute("""SELECT id,project_id,name,kind,source_id,source_sha,source_format,
        canonical_sha,width,height,group_id,parent_id,parent_revision,operation,created_at,
        length(canonical_blob) AS canonical_size FROM assets WHERE project_id=?
        AND NOT EXISTS (SELECT 1 FROM discarded_derivatives d WHERE d.asset_id=assets.id)
        AND NOT EXISTS (SELECT 1 FROM discarded_assets x WHERE x.asset_id=assets.id)
        ORDER BY created_at,id""",(project_id,))
    approved = []
    skipped = 0
    metadata_bytes=0
    binary_bytes=0
    verified_sources: set[str] = set()
    for asset in assets:
        checkpoint()
        revision = latest_revision(db, asset["id"])
        if revision is None or revision["status"] != "APPROVED":
            skipped += 1
            continue
        reason=stale_reason(db,asset)
        if reason:
            if stale_excluded is not None:stale_excluded.append(asset["id"])
            skipped+=1
            continue
        if binding(db, asset["id"]) is not None:
            revision_binding(db, asset["id"], revision["revision"])
            raise ValueError("Project-bound annotations require semantic export; legacy TRAIN/MOCK export is blocked")
        if len(approved)>=MAX_ASSETS:raise ValueError("Dataset image limit exceeded")
        metadata_bytes+=len(revision["objects_json"].encode("utf-8"))+8192
        if metadata_bytes>MAX_METADATA_BYTES:raise ValueError("Dataset annotation metadata budget exceeded")
        binary_bytes+=asset["canonical_size"]
        if not metadata_only and binary_bytes>MAX_LEGACY_BYTES:raise ValueError("In-memory export limit; use file export")
        objects = validate_objects(json.loads(revision["objects_json"]), asset["width"], asset["height"], labels(db))
        if not objects:
            raise ValueError("Подтверждённая ревизия не содержит объектов")
        rowid=db.execute("SELECT rowid FROM assets WHERE id=?",(asset["id"],)).fetchone()[0]
        with db.blobopen("assets","canonical_blob",rowid,readonly=True) as blob:
            sha=hashlib.sha256()
            while chunk:=blob.read(1024*1024):
                checkpoint();sha.update(chunk)
            if sha.hexdigest()!=asset["canonical_sha"]:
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
        if asset["kind"]=="AUGMENTED_IMAGE":
            from .augmentation_replay import verify
            verify(db,asset)
        augmentation=None
        edit_review=None
        if asset["operation"] in EXTRA_OPERATIONS:
            row=db.execute("SELECT recipe_json FROM augmentation_recipes WHERE asset_id=?",(asset["id"],)).fetchone()
            parent=db.execute("SELECT canonical_sha,group_id FROM assets WHERE id=?",(asset["parent_id"],)).fetchone()
            if row is None or parent is None: raise ValueError("Missing augmentation recipe")
            augmentation=json.loads(row[0])
            if "sourceAware" in augmentation:
                from .sara_review import read
                edit_review=read(db,asset["id"],revision["revision"])
                metadata_bytes+=len(json_bytes(edit_review))
                if metadata_bytes>MAX_METADATA_BYTES:raise ValueError("Dataset annotation metadata budget exceeded")
            if augmentation["inputSha256"]!=parent["canonical_sha"] or augmentation["outputSha256"]!=asset["canonical_sha"] or parent["group_id"]!=asset["group_id"]:
                raise ValueError("Invalid augmentation lineage")
        # video_lineage needs the canonical bytes of a frame, but only one
        # source/ancestor at a time; do not retain it in the snapshot.
        current=dict(asset)
        if asset["source_format"]=="VIDEO_FRAME":
            current["canonical_blob"]=db.execute("SELECT canonical_blob FROM assets WHERE id=?",(asset["id"],)).fetchone()[0]
            video=video_lineage(db,current,project_id,verified_sources)
        else:
            video=video_lineage(db,current,project_id,verified_sources)
        current.pop("canonical_blob",None)
        if not metadata_only:
            current["canonical_blob"]=db.execute("SELECT canonical_blob FROM assets WHERE id=?",(asset["id"],)).fetchone()[0]
        approved.append((dict(current, preparation=preparation, augmentation=augmentation, video_frame=video,
                              edit_review=edit_review,taxonomy_version=revision_version(db,asset["id"],revision["revision"])), {"revision":revision["revision"]}, objects))
    if not approved:
        raise ValueError("Нет локально подтверждённых изображений для экспорта")
    fingerprint = digest(json_bytes({"included": [[a["id"], r["revision"], a["canonical_sha"], digest(json_bytes(objects))] + ([digest(json_bytes(a["edit_review"]))] if a.get("edit_review") is not None else [])
                                                  for a, r, objects in approved], "skipped": skipped,"taxonomy":catalog(db)}))
    if stale_excluded:
        fingerprint=digest(json_bytes({"snapshot":fingerprint,"staleExcluded":sorted(stale_excluded)}))
    return approved, skipped, fingerprint


def build_dataset(project_id: str, approved, skipped: int, categories=None, *, output=None, db=None,
                  checkpoint=lambda:None, stale_count=0):
    """Write directly to a seekable file when supplied; legacy bytes are bounded."""
    if output is None:
        out=io.BytesIO()
    else:out=output
    with zipfile.ZipFile(out,"w",compression=zipfile.ZIP_DEFLATED,allowZip64=True) as archive:
        _write_dataset(archive,project_id,approved,skipped,categories,db=db,checkpoint=checkpoint,stale_count=stale_count)
    if output is None:
        if out.tell()>MAX_LEGACY_BYTES:raise ValueError("In-memory export limit; use file export")
        return out.getvalue()

class _MockArchiveReader:
    """Seekable SQLite BLOB reader with a bounded ZIP metadata read."""
    def __init__(self, blob):
        self.blob = blob

    def tell(self):
        return self.blob.tell()

    def seekable(self):
        return True

    def seek(self, offset, whence=0):
        try:
            self.blob.seek(offset, whence)
        except ValueError as exc:
            raise OSError("Invalid ZIP seek") from exc
        return self.tell()

    def read(self, size=-1):
        if size < 0:
            size = len(self.blob) - self.tell()
        if size > MAX_MOCK_INDEX_BYTES:
            raise ValueError("Invalid legacy MOCK archive: oversized ZIP index")
        return self.blob.read(size)


def verify_legacy_mock_archive(db, rowid, *, checkpoint=lambda:None):
    """Verify the persisted legacy ZIP without regenerating its old snapshot.

    Return True only if the independent stored whole-archive SHA also matches.
    Historical NULL digest rows remain explicitly unverified.
    """
    row = db.execute("SELECT project_id,typeof(archive),length(archive) "
                     "FROM mock_submissions WHERE rowid=?", (rowid,)).fetchone()
    if row is None or row[1] != "blob" or not 0 < row[2] <= MAX_MOCK_ARCHIVE_BYTES:
        raise ValueError("Invalid legacy MOCK archive: BLOB descriptor")

    from .db import verify_mock_archive_schema
    extended = verify_mock_archive_schema(db,db.execute("PRAGMA user_version").fetchone()[0])
    archive_sha = db.execute("SELECT archive_sha FROM mock_submissions WHERE rowid=?",(rowid,)).fetchone()[0] if extended else None
    if archive_sha is not None:
        if not isinstance(archive_sha,str) or not re.fullmatch(r"[0-9a-f]{64}",archive_sha):
            raise ValueError("Invalid legacy MOCK archive: independent SHA-256 descriptor")
        sha = hashlib.sha256()
        with db.blobopen("mock_submissions","archive",rowid,readonly=True) as blob:
            while chunk:=blob.read(1024*1024):
                checkpoint()
                sha.update(chunk)
        if sha.hexdigest()!=archive_sha:
            raise ValueError("Invalid legacy MOCK archive: independent SHA-256 mismatch")

    def require(condition, detail):
        if not condition:
            raise ValueError("Invalid legacy MOCK archive: " + detail)

    def index_bytes(archive, info):
        require(0 < info.file_size <= MAX_MOCK_INDEX_BYTES, "index size")
        data = bytearray()
        with archive.open(info) as stream:
            while chunk := stream.read(1024*1024):
                checkpoint()
                data.extend(chunk)
                require(len(data) <= MAX_MOCK_INDEX_BYTES, "index size")
        require(len(data) == info.file_size, "index length")
        return bytes(data)

    checkpoint()
    try:
        with db.blobopen("mock_submissions", "archive", rowid, readonly=True) as blob, \
                zipfile.ZipFile(_MockArchiveReader(blob)) as archive:
            infos = archive.infolist()
            by_name = {info.filename: info for info in infos}
            require(len(by_name) == len(infos) <= 2*MAX_ASSETS+4, "ZIP inventory")
            for info in infos:
                name = info.filename
                require(name == info.orig_filename and 0 < len(name) <= 512
                        and not info.is_dir() and not info.flag_bits & 1
                        and info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                        and not {"", ".", ".."} & set(name.split("/"))
                        and "\\" not in name and not re.match(r"^[A-Za-z]:", name)
                        and all(ord(c) >= 32 for c in name)
                        and info.file_size > 0, "ZIP member descriptor")
            require({"manifest.json", "checksums.sha256", "instances.json", "qc-report.json"}
                    <= set(by_name), "missing required member")
            raw = index_bytes(archive, by_name["manifest.json"])
            from .mock_submission import strict_json
            try:
                manifest = strict_json(raw)
            except (ValueError, RecursionError) as exc:
                raise ValueError("Invalid legacy MOCK archive: manifest JSON") from exc
            require(isinstance(manifest, dict)
                    and manifest.get("schemaVersion") in ("1.0.0", "2.0.0")
                    and manifest.get("packageType") == "DATASET_EXPORT"
                    and manifest.get("projectId") == row[0], "manifest identity")
            files = manifest.get("files")
            require(isinstance(files, list) and len(files) == len(infos)-2, "manifest inventory")
            hashes = {"manifest.json": digest(raw)}
            for entry in files:
                require(isinstance(entry, dict), "manifest entry")
                name, sha, size = entry.get("path"), entry.get("sha256"), entry.get("sizeBytes")
                require(isinstance(name, str) and name in by_name and name not in hashes
                        and name != "checksums.sha256" and isinstance(sha, str)
                        and re.fullmatch(r"[0-9a-f]{64}", sha)
                        and type(size) is int and size == by_name[name].file_size,
                        "manifest entry")
                hashes[name] = sha
            require(set(hashes) == set(by_name)-{"checksums.sha256"}, "manifest inventory")
            ledger = "".join(f"{hashes[name]}  {name}\n"
                             for name in sorted(hashes, key=lambda name:name.encode("utf-8"))).encode("utf-8")
            require(index_bytes(archive, by_name["checksums.sha256"]) == ledger, "checksum ledger")
            for name, expected in hashes.items():
                if name == "manifest.json":
                    continue
                checkpoint()
                sha = hashlib.sha256()
                size = 0
                with archive.open(by_name[name]) as stream:
                    while chunk := stream.read(1024*1024):
                        checkpoint()
                        sha.update(chunk)
                        size += len(chunk)
                require(size == by_name[name].file_size and sha.hexdigest() == expected,
                        "payload checksum")
    except (zipfile.BadZipFile, zlib.error, EOFError, UnicodeError, struct.error,
            NotImplementedError, OverflowError) as exc:
        raise ValueError("Invalid legacy MOCK archive: ZIP integrity") from exc
    return archive_sha is not None


def project_coco_image(asset, objects, category_ids, *, image_id, first_annotation_id, image_path):
    """Pure per-image projection shared by dataset export and prospective preview.

    IDs and paths must be supplied by the caller's export context.
    No database, image bytes, or archive writes are required.
    """
    image = {"id": image_id, "file_name": image_path, "width": asset["width"],
             "height": asset["height"]}
    annotations = []
    for offset, obj in enumerate(objects):
        stats = coco_stats(obj, asset["width"], asset["height"])
        annotations.append({"id": first_annotation_id + offset, "image_id": image_id,
                            "category_id": category_ids[obj["categoryId"]], "iscrowd": 0,
                            "segmentation": stats["segmentation"], "area": stats["area"],
                            "bbox": stats["bbox"]})
    return image, annotations


def _write_dataset(archive,project_id,approved,skipped,categories,*,db,checkpoint,stale_count):
    categories=categories if categories is not None else [{"id":key,"coco_id":n,"name":name,"supercategory":"object","introduced_version":1} for n,(key,name) in enumerate(CATEGORIES.items(),1)]
    hashes: dict[str,str] = {}
    files: list[dict] = []
    coco: dict = {"info": {"description": "ML Factory MOCK preparation dataset; TRAIN only"},
                  "licenses": [], "images": [], "annotations": [],
                  "categories": [{"id": row["coco_id"],"name":row["name"],"supercategory":row["supercategory"]} for row in categories]}
    category_ids = {row["id"]:row["coco_id"] for row in categories}

    def add(path: str, content: bytes, identifier: str, kind: str, *, asset=None, **fields):
        checkpoint()
        if path in hashes:
            raise ValueError("Повторяющийся путь в экспортируемом пакете")
        if asset is not None and db is not None:
            rowid=db.execute("SELECT rowid FROM assets WHERE id=?",(asset["id"],)).fetchone()[0]
            sha=hashlib.sha256();size=0
            with db.blobopen("assets","canonical_blob",rowid,readonly=True) as blob, archive.open(path,"w",force_zip64=True) as writer:
                while chunk:=blob.read(1024*1024):
                    checkpoint();writer.write(chunk);sha.update(chunk);size+=len(chunk)
            checksum=sha.hexdigest()
            if checksum!=asset["canonical_sha"] or size!=asset["canonical_size"]:
                raise ValueError("Canonical export bytes changed")
        else:
            size=len(content);checksum=digest(content);archive.writestr(path,content)
        hashes[path]=checksum
        files.append({"assetId": identifier, "kind": kind, "path": path, "sizeBytes": size,
                      "sha256": checksum, **fields})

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
        if asset.get("edit_review") is not None:
            provenance["editReview"]=asset["edit_review"]
        if asset.get("preparation") is not None:
            provenance["preparation"]=asset["preparation"]
        if asset.get("video_frame") is not None:
            provenance["videoFrame"] = asset["video_frame"]
        add(prov_path, json_bytes(provenance), f"provenance-{identifier}", "OTHER")
        video_fields = ({"sourceVideoSha256": asset["video_frame"]["sourceVideoSha256"]}
                        if asset.get("video_frame") is not None else {})
        add(image_path, asset.get("canonical_blob"), f"image-{identifier}", asset["kind"], asset=asset, **video_fields,
            imageId=identifier, imageVersion=1, width=asset["width"], height=asset["height"],
            sourceAssetId=asset["parent_id"] or asset["source_id"], groupId=asset["group_id"],
            split="TRAIN", provenancePath=prov_path, annotationRevision=revision["revision"])
        image, annotations = project_coco_image(
            asset, objects, category_ids, image_id=image_id,
            first_annotation_id=len(coco["annotations"]) + 1, image_path=image_path)
        coco["images"].append(image)
        coco["annotations"].extend(annotations)
    add("instances.json", json_bytes(coco, ascii_only=True), "coco", "COCO")
    add("qc-report.json", json_bytes({"mode": "MOCK", "review": "LOCAL_ONLY", "split": "TRAIN_ONLY",
                                       "includedImages": len(approved), "excludedDrafts": skipped-stale_count,
                                       "excludedStaleAugmentations":stale_count,
                                       "limitations": ["No independent review", "No validation or test split"]}),
        "qc-report", "QC_REPORT")
    manifest = {"schemaVersion": "2.0.0", "packageId": f"dataset-{uuid.uuid4()}",
                "projectId": project_id, "packageType": "DATASET_EXPORT", "createdAt": utc_now(),
                "taxonomyVersion": f"mock-v{max(row['introduced_version'] for row in categories)}", "files": files}
    raw=json_bytes(manifest)
    archive.writestr("manifest.json",raw)
    hashes["manifest.json"]=digest(raw)
    checksums = "".join(f"{hashes[path]}  {path}\n" for path in sorted(hashes,key=lambda s:s.encode("utf-8")))
    archive.writestr("checksums.sha256",checksums.encode("utf-8"))
