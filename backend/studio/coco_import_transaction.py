"""Local transactional COCO import. No server authority or source registration."""
from __future__ import annotations
import hashlib
import json

from .coco_import_preview import catalog,preview,require
from .images import MAX_BYTES,digest
from .semantic_binding import binding,rows_for
from .db import utc_now

def fingerprint(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,
        separators=(",",":"),allow_nan=False).encode("utf-8")).hexdigest()


def prepare(studio,db,identifier,expected,raw,reference_png,image_id,category_map):
    asset=studio._asset(db,identifier)
    studio.require_project_binding(db,identifier)
    studio._expect(db,asset,expected)
    require(type(expected) is int and expected==0,
            "COCO import only into an image without saved revisions")
    require(isinstance(reference_png,bytes) and 0<len(reference_png)<=MAX_BYTES and
            digest(reference_png)==asset["canonical_sha"] and
            digest(asset["canonical_blob"])==asset["canonical_sha"] and
            reference_png==asset["canonical_blob"],"Exact canonical PNG bytes required")
    bound=binding(db,identifier)
    taxonomy=rows_for(db,identifier)
    allowed={row["id"] for row in taxonomy}
    images,categories,anns=catalog(raw)
    selected=[row for row in anns.values() if row["image_id"]==image_id]
    require(all(set(row)<={"id","image_id","category_id","segmentation","bbox","area","iscrowd"}
                for row in selected),"Unsupported annotation fields; no silent data loss")
    require(set(category_map)=={row["category_id"] for row in selected},
            "Explicit mapping for each used category required")
    result=preview(raw,image_id=image_id,canonical_size=(asset["width"],asset["height"]),
                   canonical_sha256=asset["canonical_sha"],category_map=category_map,
                   allowed_categories=allowed)
    result["assetId"]=identifier
    result["expectedRevision"]=expected
    result["taxonomyFingerprint"]=fingerprint({"rows":taxonomy,"binding":bound})
    result["canCommit"]=bool(result["objects"]) and not result["detectionOnly"]
    result["scope"]="LOCAL_DRAFT_PREVIEW_NOT_AUTHORITY_ADMISSION"
    result["previewSha256"]=fingerprint(result)
    return result


def commit(studio,db,identifier,expected,raw,reference_png,image_id,category_map,
           preview_sha,confirmed,before_commit):
    require(confirmed is True,"Explicit confirmation required")
    result=prepare(studio,db,identifier,expected,raw,reference_png,image_id,category_map)
    require(result["canCommit"] and result["previewSha256"]==preview_sha,
            "Preview changed or unsupported/empty geometry")
    before_commit()
    # Reuse the existing revision, taxonomy and typed-attribute machinery.
    studio._insert_revision(db,identifier,1,"DRAFT",result["objects"],"local-annotator")
    evidence={k:result[k] for k in ("documentSha256","canonicalSha256","imageId","fileName",
        "mapping","warnings","taxonomyFingerprint","previewSha256")}
    evidence.update(scope="LOCAL_COCO_IMPORT",explicitImageAssociation=True,
                    revision=1,assetId=identifier,createdAt=utc_now())
    payload=json.dumps(evidence,ensure_ascii=False,sort_keys=True,allow_nan=False)
    db.execute("""CREATE TABLE IF NOT EXISTS coco_import_events (
        asset_id TEXT NOT NULL,revision INTEGER NOT NULL,evidence_json TEXT NOT NULL,
        evidence_sha TEXT NOT NULL,PRIMARY KEY(asset_id,revision),
        FOREIGN KEY(asset_id,revision) REFERENCES annotation_revisions(asset_id,revision))""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS coco_import_events_no_update
        BEFORE UPDATE ON coco_import_events BEGIN SELECT RAISE(ABORT,'Immutable COCO import evidence'); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS coco_import_events_no_delete
        BEFORE DELETE ON coco_import_events BEGIN SELECT RAISE(ABORT,'Immutable COCO import evidence'); END""")
    db.execute("INSERT INTO coco_import_events VALUES (?,?,?,?)",
               (identifier,1,payload,digest(payload.encode("utf-8"))))
    return studio._current(db,studio._asset(db,identifier))


def evidence(db,identifier,revision):
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='coco_import_events'").fetchone() is None:
        return None
    row=db.execute("SELECT evidence_json,evidence_sha FROM coco_import_events WHERE asset_id=? AND revision=?",
                   (identifier,revision)).fetchone()
    if row is None:
        return None
    require(digest(row["evidence_json"].encode("utf-8"))==row["evidence_sha"],"COCO evidence checksum")
    return json.loads(row["evidence_json"])
