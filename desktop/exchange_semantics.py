"""Bounded client-side semantic preflight for the draft LIVE exchange profile.

Uses the existing Studio geometry/taxonomy projection; this is not independent
consumer certification or proof of server authorization/review.
"""
from backend.studio.geometry import validate_objects
from backend.studio.images import MAX_PIXELS
from backend.studio.mock_submission import geometry_local, coco_for
from backend.studio.project_taxonomy import parse_snapshot
from backend.studio.semantic_binding import instance_rows, validate_disposition
from .exchange_context import require
from .rest_transport import identifier


def same_json(a, b):
    # JSON booleans must not compare equal to numerical IDs or coordinates.
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, dict) or isinstance(b, dict):
        return (isinstance(a, dict) and isinstance(b, dict) and a.keys() == b.keys()
                and all(same_json(a[k], b[k]) for k in a))
    if isinstance(a, list) or isinstance(b, list):
        return (isinstance(a, list) and isinstance(b, list) and len(a) == len(b)
                and all(same_json(x, y) for x, y in zip(a, b)))
    return a == b


def validate_semantics(context, ann, coco, qc):
    required = {"schemaVersion", "annotationId", "revision", "projectId", "image",
                "taxonomyVersion", "environment", "reviewStatus", "imageDisposition", "instances"}
    require(set(ann) == required and ann["schemaVersion"] == "1.0.0"
            and ann["environment"] == "LIVE" and ann["projectId"] == context.project_id
            and ann["taxonomyVersion"] == context.taxonomy_descriptor.version
            and ann["reviewStatus"] == "SUBMITTED", "Invalid LIVE annotation revision")
    identifier(ann["annotationId"])
    revision, image = ann["revision"], ann["image"]
    require(type(revision) is int and 1 <= revision <= 9007199254740991
            and isinstance(image, dict) and set(image) == {"imageId", "imageVersion", "sha256", "width", "height"}
            and all(type(image[k]) is int and image[k] > 0 for k in ("width", "height", "imageVersion"))
            and image["width"] * image["height"] <= MAX_PIXELS, "Invalid LIVE image or revision")
    identifier(image["imageId"])
    instances = ann["instances"]
    require(isinstance(instances, list) and len(instances) <= 200, "Invalid instance inventory")
    snap = parse_snapshot(context.taxonomy_descriptor, context.taxonomy_bytes)
    rows = instance_rows(snap)
    try:
        require(all(isinstance(i, dict) and type(i.get("iscrowd")) is int
                    and isinstance(i.get("geometry"), dict) for i in instances), "Invalid instance")
        objects = validate_objects([geometry_local(i) for i in instances], image["width"], image["height"],
                                   {c["id"]: c["name"] for c in rows})
    except (KeyError, TypeError, OverflowError) as exc:
        raise ValueError("Invalid LIVE instance geometry") from exc
    validate_disposition(snap, ann["imageDisposition"], objects)
    require(same_json(coco, coco_for(image, rows, objects)), "COCO semantic mismatch")
    require(qc.get("assetId") == image["imageId"] and type(qc.get("revision")) is int
            and qc["revision"] == revision and qc.get("mode") == "LIVE"
            and qc.get("preflightPassed") is True, "QC evidence mismatch")
