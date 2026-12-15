"""Bounded embedded image/frame submission v2 subset, offline MOCK only.

Supports server image/video and explicitly registered local images, direct and PREPARE descendants. No augmentation, LIVE, or dataset split admission.
The manifest/annotation schemas are unchanged; metadata is a proposed MOCK overlay.
"""
from __future__ import annotations

import io
import json
import re
import uuid
import zipfile
from datetime import datetime
from PIL import Image

from . import typed_attributes
from .db import transaction, utc_now, latest_revision
from .export import json_bytes
from .geometry import validate_objects, coco_stats
from .images import digest, MAX_PIXELS
from .mock_qc import inspect_revision
from .semantic_binding import binding, revision_binding, snapshot_for, instance_rows, validate_material, image_disposition, validate_disposition
from .project_taxonomy import TaxonomyAuthority, parse_snapshot, _unique, _invalid_constant
from .mock_catalog import workspace_for, _fixtures
from .source_preparation import collect, replay
from .sara_exchange import FORMAT as SARA_FORMAT, ORIGIN_FORMAT, collect_exchange, validate_exchange
from .source_video import resolve as resolve_video, replay_frame
from .source_groups import group_for
from .source_local import resolve as resolve_local, is_local, raw_bytes as registered_raw
from .source_local_video import is_local_video, raw_bytes as registered_video

MAX_PACKAGE = 128 * 1024 * 1024
NAMES = {"annotation.json", "instances.coco.json", "metadata.json", "taxonomy.json",
         "qc-report.json", "images/canonical.png", "manifest.json", "checksums.sha256"}
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z")


def strict_json(data):
    return json.loads(data.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_invalid_constant)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def geometry_wire(obj):
    if "maskRle" in obj:
        rle = obj["maskRle"]
        return {"type": "MASK_RLE", "encoding": "COCO_COMPRESSED_RLE",
                "size": rle["size"], "counts": rle["counts"]}
    return {"type": "POLYGON", "components": [obj["points"]]}


def geometry_local(instance):
    require(set(instance) == {"instanceId", "categoryId", "iscrowd", "geometry"}
            and instance["iscrowd"] == 0 and ID.fullmatch(instance["instanceId"]), "Instance fields invalid")
    g = instance["geometry"]
    obj = {"id": instance["instanceId"], "categoryId": instance["categoryId"]}
    if g["type"] == "POLYGON":
        require(set(g) == {"type", "components"} and len(g["components"]) == 1, "Unsupported polygon")
        obj["points"] = g["components"][0]
    elif g["type"] == "MASK_RLE":
        require(set(g) == {"type", "encoding", "size", "counts"}
                and g["encoding"] == "COCO_COMPRESSED_RLE", "Invalid RLE")
        obj.update(geometryType="MASK", maskRle={"size": g["size"], "counts": g["counts"]})
    else:
        raise ValueError("Unsupported geometry")
    return obj


def coco_for(image, rows, objects):
    mapping = {c["id"]: c["coco_id"] for c in rows}
    coco = {"images": [{"id": 1, "file_name": "images/canonical.png",
                        "width": image["width"], "height": image["height"]}],
            "categories": [{"id": c["coco_id"], "name": c["name"], "supercategory": c["supercategory"]} for c in rows],
            "annotations": []}
    for i, obj in enumerate(objects, 1):
        s = coco_stats(obj, image["width"], image["height"])
        coco["annotations"].append({"id": i, "image_id": 1, "category_id": mapping[obj["categoryId"]],
            "segmentation": s["segmentation"], "area": s["area"], "bbox": s["bbox"], "iscrowd": 0})
    return coco


def checksums(payload):
    return "".join(f"{digest(payload[p])}  {p}\n" for p in sorted(payload)).encode("utf-8")


def build(studio, session, authority, identifier, revision):
    require(studio.workspace == workspace_for(authority.root, session), "Foreign submission workspace")
    descriptor, taxonomy = TaxonomyAuthority(authority).current(session)
    with transaction(studio.db_path) as db:
        asset = studio._asset(db, identifier)
        rev = latest_revision(db, identifier)
        require(rev is not None and rev["revision"] == revision and rev["status"] == "APPROVED",
                "Select exact locally approved revision")
        root, preparation, sara = collect_exchange(db,asset,strict=studio.strict_standardization)
        video = root["source_format"] == "VIDEO_FRAME"
        frame = None
        if video:
            source, frame, original = resolve_video(db, root, session)
        else:
            source = db.execute("""SELECT * FROM mock_source_mapping WHERE asset_id=? AND project=? AND user_id=?""",
                                (root["id"], session.project_id, session.user_id)).fetchone()
            original = root["source_blob"]
            if source is None:
                source = resolve_local(db, root, session)
        require(source is not None, "Source not acquired or explicitly registered")
        remote = authority._source(session, source["source_id"], source["version"])
        require(remote.media_type.startswith("video/" if video else "image/")
                and source["sha"] == remote.sha256 == root["source_sha"] == asset["source_sha"],
                "Source identity mismatch")
        bound = binding(db, identifier)
        pinned = revision_binding(db, identifier, revision)
        require(bound is not None and pinned is not None and
                (pinned["project_id"], pinned["taxonomy_id"], pinned["version"], pinned["sha"]) ==
                (descriptor.project_id, descriptor.taxonomy_id, descriptor.version, descriptor.sha256),
                "Authorised project taxonomy required")
        snap = snapshot_for(db, bound)
        rows = instance_rows(snap)
        material = validate_material(snap, json.loads(pinned["material_json"]), complete=True)
        report = inspect_revision(studio, identifier, revision, connection=db)
        require(report["preflightPassed"], "QC preflight failed")
        objects = validate_objects(json.loads(rev["objects_json"]), asset["width"], asset["height"],
                                   {c["id"]:c["name"] for c in rows})
        disposition = image_disposition(db,identifier,revision,objects)
        validate_disposition(snap,disposition,objects)
        image = {"imageId": identifier, "imageVersion": 1, "sha256": asset["canonical_sha"],
                 "width": asset["width"], "height": asset["height"]}
        ann = {"schemaVersion":"1.0.0", "annotationId": identifier, "revision": revision,
               "projectId": session.project_id, "image": image, "taxonomyVersion": descriptor.version,
               "environment":"MOCK", "reviewStatus":"SUBMITTED", "imageDisposition":disposition,
               "instances":[{"instanceId":o["id"], "categoryId":o["categoryId"], "iscrowd":0,
                             "geometry":geometry_wire(o)} for o in objects]}
        meta = {"format":"MLF_MOCK_SEMANTIC_SUBMISSION_1", "projectId":session.project_id,
                "userId":session.user_id, "sourceOrigin":"SERVER_IMAGE", "sourceId":remote.id,
                "sourceVersion":remote.version, "sourceSha256":remote.sha256, "taskId":remote.task_id,
                "rawDisposition":"SERVER_EXISTING", "taxonomyId":descriptor.taxonomy_id,
                "taxonomyVersion":descriptor.version, "taxonomySha256":descriptor.sha256,
                "image":image, "annotationRevision":revision, "groupId":asset["group_id"],
                "split":"UNASSIGNED", "materialCategoryIds":material, "localReview":"LOCAL_ONLY"}
        if typed_attributes.definitions(snap):
            meta["format"] = "MLF_MOCK_SEMANTIC_SUBMISSION_2"
            meta["attributes"] = typed_attributes.read(db,identifier,revision,required_record=True)
            typed_attributes.check_payload(snap,material,objects,meta["attributes"],complete=True)
        if preparation is not None:
            meta["format"] = "MLF_MOCK_SEMANTIC_SUBMISSION_3"
            meta["preparation"] = preparation
        if video:
            meta["format"] = "MLF_MOCK_SEMANTIC_SUBMISSION_4"
            meta["sourceOrigin"] = "SERVER_VIDEO"
            meta["videoFrame"] = frame
            meta["preparation"] = preparation
            meta["groupId"] = group_for(authority, session, remote)
        if is_local(remote.id):
            require(not video, "Local video registration not supported")
            meta.update(format="MLF_MOCK_SEMANTIC_SUBMISSION_5", sourceOrigin="LOCAL_IMAGE",
                        rawDisposition="UPLOADED", preparation=preparation,
                        groupId=group_for(authority, session, remote))
            require(registered_raw(authority, session, remote) == original, "Registered raw mismatch")
        if is_local_video(remote.id):
            require(video, "Local video frame required")
            meta.update(format="MLF_MOCK_SEMANTIC_SUBMISSION_6", sourceOrigin="LOCAL_VIDEO",
                        rawDisposition="UPLOADED")
        if not video and not is_local(remote.id):
            meta.update(format="MLF_MOCK_SEMANTIC_SUBMISSION_7", preparation=preparation,
                        groupId=group_for(authority, session, remote))
        # Base submissions replay directly. SARA uses independently accepted base receipt.
        if sara is None:
            replay(original, preparation, image, asset["canonical_blob"])
        else:
            meta.update(format=SARA_FORMAT,sara=sara)
        from .category_wire import adapter_for, encode_package
        adapter = adapter_for(descriptor, taxonomy)
        if adapter is not None:
            ann, meta = encode_package(adapter, ann, meta)
        payload = {"annotation.json":json_bytes(ann), "instances.coco.json":json_bytes(coco_for(image, rows, objects), ascii_only=True),
                   "metadata.json":json_bytes(meta), "taxonomy.json":taxonomy, "qc-report.json":json_bytes(report),
                   "images/canonical.png":asset["canonical_blob"]}
    kinds = {"annotation.json":"ANNOTATION", "instances.coco.json":"COCO", "metadata.json":"METADATA",
             "taxonomy.json":"OTHER", "qc-report.json":"QC_REPORT", "images/canonical.png":"CANONICAL_IMAGE"}
    files = []
    for i, (path, data) in enumerate(sorted(payload.items()), 1):
        entry = {"assetId":f"payload-{i}", "kind":kinds[path], "path":path,
                 "sizeBytes":len(data), "sha256":digest(data)}
        if path == "images/canonical.png":
            entry.update(imageId=identifier, imageVersion=1, width=image["width"], height=image["height"],
                         sourceAssetId=remote.id, groupId=meta["groupId"], split="UNASSIGNED",
                         provenancePath="metadata.json", annotationRevision=revision)
        files.append(entry)
    manifest = {"schemaVersion":"2.0.0", "packageId":str(uuid.uuid4()), "projectId":session.project_id,
                "packageType":"ANNOTATION_SUBMISSION", "createdAt":utc_now(), "taxonomyVersion":descriptor.version,
                "files":files, "imageRefs":[dict(image, location="EMBEDDED", path="images/canonical.png")]}
    payload["manifest.json"] = json_bytes(manifest)
    payload["checksums.sha256"] = checksums(payload)
    out = io.BytesIO()
    # Stored entries avoid decompression bombs and ratio ambiguity in this subset.
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_STORED) as z:
        for path in sorted(payload):
            z.writestr(path, payload[path])
    raw = out.getvalue()
    require(len(raw) <= MAX_PACKAGE, "Package size limit")
    return raw


def validate(raw, session, authority):
    """Recompute wire geometry, mapping, checksums and authorised source context."""
    require(isinstance(raw, bytes) and len(raw) <= MAX_PACKAGE, "Package size limit")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        infos = z.infolist()
        require(len(infos) == len(NAMES) and {x.filename for x in infos} == NAMES, "Unexpected/missing ZIP paths")
        require(all(x.compress_type == zipfile.ZIP_STORED and not x.is_dir() and not (x.flag_bits & 1)
                    and (x.external_attr >> 16 & 0o170000) in (0, 0o100000) for x in infos)
                and sum(x.file_size for x in infos) <= MAX_PACKAGE, "Unsupported ZIP entry")
        payload = {x.filename:z.read(x) for x in infos}
    checksum = payload.pop("checksums.sha256")
    require(checksum == checksums(payload), "Checksum list mismatch")
    manifest_raw = payload.pop("manifest.json")
    m = strict_json(manifest_raw)
    require(set(m) == {"schemaVersion","packageId","projectId","packageType","createdAt","taxonomyVersion","files","imageRefs"}
            and m["schemaVersion"] == "2.0.0" and m["packageType"] == "ANNOTATION_SUBMISSION"
            and m["projectId"] == session.project_id and ID.fullmatch(m["packageId"]), "Manifest identity invalid")
    require(m["createdAt"].endswith("Z"), "UTC required")
    datetime.fromisoformat(m["createdAt"].replace("Z","+00:00"))
    descriptor, trusted_taxonomy = TaxonomyAuthority(authority).historical(session, digest(payload["taxonomy.json"]))
    require(payload["taxonomy.json"] == trusted_taxonomy and m["taxonomyVersion"] == descriptor.version,
            "Taxonomy not authorised")
    snap = parse_snapshot(descriptor, payload["taxonomy.json"])
    rows = instance_rows(snap)
    a = strict_json(payload["annotation.json"])
    meta = strict_json(payload["metadata.json"])
    from .category_wire import decode_package
    a, meta = decode_package(descriptor,payload["taxonomy.json"],a,meta)
    wire_format=meta.get("format")
    sara=None
    if wire_format==SARA_FORMAT:
        require(meta.get("sourceOrigin") in ORIGIN_FORMAT,"Invalid SARA source origin")
        sara=meta.get("sara")
        require(isinstance(sara,dict),"SARA provenance required")
        meta=dict(meta)
        del meta["sara"]
        meta["format"]=ORIGIN_FORMAT[meta["sourceOrigin"]]
    image = a["image"]
    require(set(a) == {"schemaVersion","annotationId","revision","projectId","image","taxonomyVersion",
                       "environment","reviewStatus","imageDisposition","instances"}
            and a["schemaVersion"] == "1.0.0" and a["projectId"] == session.project_id
            and a["taxonomyVersion"] == descriptor.version and a["environment"] == "MOCK"
            and a["reviewStatus"] == "SUBMITTED" and a["imageDisposition"] in ("ANNOTATED","NEGATIVE")
            and type(a["revision"]) is int and 1 <= a["revision"] <= 9007199254740991
            and ID.fullmatch(a["annotationId"]), "Annotation identity invalid")
    require(set(image) == {"imageId","imageVersion","sha256","width","height"} and ID.fullmatch(image["imageId"])
            and a["annotationId"] == image["imageId"] and type(image["imageVersion"]) is int and image["imageVersion"] == 1
            and all(type(image[k]) is int and image[k] > 0 for k in ("width","height"))
            and image["width"] * image["height"] <= MAX_PIXELS
            and image["sha256"] == digest(payload["images/canonical.png"]), "Image identity invalid")
    require(m["imageRefs"] == [dict(image, location="EMBEDDED", path="images/canonical.png")], "Image reference mismatch")
    with Image.open(io.BytesIO(payload["images/canonical.png"])) as im:
        require(im.format == "PNG" and im.size == (image["width"], image["height"]) and im.n_frames == 1, "Image decode mismatch")
        im.load()
    remote = authority._source(session, meta["sourceId"], meta["sourceVersion"])
    expected_meta = {"format":"MLF_MOCK_SEMANTIC_SUBMISSION_1","projectId":session.project_id,"userId":session.user_id,
                     "sourceOrigin":"SERVER_IMAGE","sourceId":remote.id,"sourceVersion":remote.version,
                     "sourceSha256":remote.sha256,"taskId":remote.task_id,"rawDisposition":"SERVER_EXISTING",
                     "taxonomyId":descriptor.taxonomy_id,"taxonomyVersion":descriptor.version,
                     "taxonomySha256":descriptor.sha256,"image":image,"annotationRevision":a["revision"],
                     "groupId":meta["groupId"],"split":"UNASSIGNED","materialCategoryIds":meta["materialCategoryIds"],
                     "localReview":"LOCAL_ONLY"}
    if typed_attributes.definitions(snap):
        expected_meta["format"] = "MLF_MOCK_SEMANTIC_SUBMISSION_2"
        expected_meta["attributes"] = meta.get("attributes")
    preparation = None
    if meta.get("format") == "MLF_MOCK_SEMANTIC_SUBMISSION_3":
        preparation = meta.get("preparation")
        require(isinstance(preparation, dict), "Preparation provenance required")
        expected_meta["format"] = "MLF_MOCK_SEMANTIC_SUBMISSION_3"
        expected_meta["preparation"] = preparation
    frame = None
    local_video = meta.get("format") == "MLF_MOCK_SEMANTIC_SUBMISSION_6"
    require(local_video == is_local_video(remote.id), "Local video origin mismatch")
    video = meta.get("format") == "MLF_MOCK_SEMANTIC_SUBMISSION_4" or local_video
    if video:
        frame = meta.get("videoFrame")
        preparation = meta.get("preparation")
        require(isinstance(frame, dict) and (preparation is None or isinstance(preparation, dict)),
                "Video frame provenance required")
        expected_meta.update(format="MLF_MOCK_SEMANTIC_SUBMISSION_6" if local_video else "MLF_MOCK_SEMANTIC_SUBMISSION_4",
                             sourceOrigin="LOCAL_VIDEO" if local_video else "SERVER_VIDEO",
                             rawDisposition="UPLOADED" if local_video else "SERVER_EXISTING",
                             videoFrame=frame, preparation=preparation,
                             groupId=group_for(authority, session, remote))
    local = meta.get("format") == "MLF_MOCK_SEMANTIC_SUBMISSION_5"
    require(local == is_local(remote.id), "Local source origin mismatch")
    if local:
        preparation = meta.get("preparation")
        require(preparation is None or isinstance(preparation, dict), "Invalid preparation provenance")
        expected_meta.update(format="MLF_MOCK_SEMANTIC_SUBMISSION_5", sourceOrigin="LOCAL_IMAGE",
                             rawDisposition="UPLOADED", preparation=preparation,
                             groupId=group_for(authority, session, remote))
    if meta.get("format") == "MLF_MOCK_SEMANTIC_SUBMISSION_7":
        preparation = meta.get("preparation")
        require(preparation is None or isinstance(preparation, dict), "Invalid preparation provenance")
        expected_meta.update(format="MLF_MOCK_SEMANTIC_SUBMISSION_7", preparation=preparation,
                             groupId=group_for(authority, session, remote))
    require(meta == expected_meta and remote.media_type.startswith("video/" if video else "image/")
            and ID.fullmatch(meta["groupId"]), "Metadata context mismatch")
    validate_material(snap,meta["materialCategoryIds"],complete=True)
    original = (registered_video(authority, session, remote) if local_video else
                registered_raw(authority, session, remote) if local else
                next(data for name, _, data in _fixtures(session.project_id) if name == remote.name))
    require(digest(original) == remote.sha256, "Authority source checksum mismatch")
    if video:
        original = replay_frame(original, remote, frame)
    if sara is None:
        replay(original, preparation, image, payload["images/canonical.png"])
    objects = validate_objects([geometry_local(o) for o in a["instances"]], image["width"], image["height"],
                               {c["id"]:c["name"] for c in rows})
    if sara is not None:
        require(a["imageDisposition"]=="ANNOTATED","SARA must retain positive annotation")
        validate_exchange(sara,session=session,authority=authority,original=original,preparation=preparation,
                          image=image,meta=meta,pixels=payload["images/canonical.png"],objects=objects,
                          snapshot=snap,labels={c["id"]:c["name"] for c in rows})
    attributes = meta.get("attributes",{"material":{},"instances":{}})
    typed_attributes.check_payload(snap,meta["materialCategoryIds"],objects,attributes,complete=True)
    validate_disposition(snap,a["imageDisposition"],objects)
    from .category_code_adapter import same_json
    wire_coco = strict_json(payload["instances.coco.json"])
    require(isinstance(wire_coco,dict) and isinstance(wire_coco.get("categories"),list)
            and isinstance(wire_coco.get("annotations"),list)
            and all(isinstance(c,dict) and type(c.get("id")) is int for c in wire_coco["categories"])
            and all(isinstance(a,dict) and type(a.get("category_id")) is int for a in wire_coco["annotations"]),
            "COCO category identity requires integer")
    require(same_json(wire_coco, coco_for(image, rows, objects)), "COCO semantic mismatch")
    report = strict_json(payload["qc-report.json"])
    require(report["assetId"] == image["imageId"] and report["revision"] == a["revision"]
            and report["mode"] == "MOCK" and report["preflightPassed"] is True
            and report["fullQcQualified"] is False, "QC evidence mismatch")
    require(len(m["files"]) == len(payload), "Manifest file count mismatch")
    kinds = {"annotation.json":"ANNOTATION","instances.coco.json":"COCO","metadata.json":"METADATA",
             "taxonomy.json":"OTHER","qc-report.json":"QC_REPORT","images/canonical.png":"CANONICAL_IMAGE"}
    seen, ids = set(), set()
    for entry in m["files"]:
        p = entry["path"]
        require(p in payload and p not in seen and ID.fullmatch(entry["assetId"]) and entry["assetId"] not in ids,
                "Duplicate/invalid manifest entry")
        seen.add(p); ids.add(entry["assetId"])
        expected = {"assetId":entry["assetId"],"kind":kinds[p],"path":p,"sizeBytes":len(payload[p]),"sha256":digest(payload[p])}
        if p == "images/canonical.png":
            expected.update(imageId=image["imageId"], imageVersion=1, width=image["width"], height=image["height"],
                            sourceAssetId=remote.id, groupId=meta["groupId"], split="UNASSIGNED",
                            provenancePath="metadata.json", annotationRevision=a["revision"])
        require(entry == expected, "Manifest entry mismatch")
    return {"manifestDigest":digest(manifest_raw),"archiveSha256":digest(raw),"packageId":m["packageId"],
            "assetId":image["imageId"],"revision":a["revision"],"taskId":remote.task_id,
            "sourceId":remote.id,"sourceVersion":remote.version,"taxonomySha256":descriptor.sha256,
            "imageSha256":image["sha256"], "groupId":meta["groupId"], "preparation":preparation,
            "sourceOrigin":meta["sourceOrigin"], "videoFrame":frame, "metadataFormat":wire_format, "sara":sara,
            "sourceSha256":remote.sha256,
            "materialCategoryIds":meta["materialCategoryIds"],
            "instances":a["instances"], "imageDisposition":a["imageDisposition"], "attributes":attributes}
