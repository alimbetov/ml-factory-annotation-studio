"""Explicit MOCK v3 submission; registered local root images only."""
from datetime import datetime
import io
import zipfile
from .db import workspace_schema_family, transaction, KEYPOINT_SCHEMA_FAMILIES
from .images import digest,import_image
from .project_taxonomy import TaxonomyAuthority,parse_snapshot
from .source_local import is_local,raw_bytes
from .source_groups import group_for
from .semantic_binding import instance_rows
from .mock_submission import MAX_PACKAGE,checksums,coco_for
from .training_class_mapping import canonical,json_object,require
from .cv2d_task_policy import verify_evidence_set,MAX_SET_BYTES
from .cv2d_policy_authority import verify_pins
from .cv2d_revision_draft import _context,_scope,_task_evidence_row
from .cv2d_submission_schema import validate_documents

VERSION="3.0.0"
EXTENDED_VERSION="3.1.0"
VERSIONS=(VERSION,EXTENDED_VERSION)
NAMES={"annotation.json","instances.coco.json","metadata.json","taxonomy.json",
       "task-policies.json","task-evidence.json","images/canonical.png","manifest.json","checksums.sha256"}


def _json(raw):
    value=json_object(raw)
    require(canonical(value)==raw,"CV2D_NONCANONICAL_PACKAGE_JSON")
    return value


def _metadata(snapshot,rev,source,task_id):
    by_id={c["categoryId"]:c for c in snapshot["categories"]}
    def ref(key):
        c=by_id[key]
        return {"category_code":c["code"],"category_title":c["name"]}
    return {"schemaVersion":"CV2D_SUBMISSION_METADATA_1","source":source,"taskId":task_id,
            "categoryReferences":{"materialCategories":[ref(k) for k in rev["materialCategoryIds"]],
            "instanceCategories":[dict(ref(o["categoryId"]),objectId=o["id"]) for o in rev["objects"]]},
            "mode":"MOCK","trainingEligible":False}


def _manifest(rev,created,payload,version=VERSION):
    return {"schemaVersion":version,"packageType":"CV2D_ANNOTATION_SUBMISSION",
            "projectId":rev["projectId"],"userId":rev["userId"],"imageId":rev["imageId"],
            "annotationRevision":rev["annotationRevision"],"createdAt":created,
            "files":{p:{"sha256":digest(data),"size":len(data)} for p,data in sorted(payload.items())}}


def _pack(payload):
    require(sum(map(len,payload.values()))<=MAX_PACKAGE,"CV2D_PACKAGE_SIZE")
    out=io.BytesIO()
    with zipfile.ZipFile(out,"w",compression=zipfile.ZIP_STORED) as z:
        for name in sorted(payload):z.writestr(zipfile.ZipInfo(name),payload[name])
    raw=out.getvalue()
    require(len(raw)<=MAX_PACKAGE,"CV2D_PACKAGE_SIZE")
    return raw


def _read(raw):
    require(isinstance(raw,bytes) and 0<len(raw)<=MAX_PACKAGE,"CV2D_PACKAGE_SIZE")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        infos=z.infolist()
        require(len(infos)==len(NAMES) and {x.filename for x in infos}==NAMES,"CV2D_PACKAGE_INVENTORY")
        require(all(x.compress_type==zipfile.ZIP_STORED and not x.is_dir() and not x.flag_bits&1
                    and (x.external_attr>>16&0o170000) in (0,0o100000) for x in infos)
                and sum(x.file_size for x in infos)<=MAX_PACKAGE,"CV2D_PACKAGE_ENTRY")
        require(all(x.file_size<=MAX_SET_BYTES for x in infos if x.filename in
                    ("manifest.json","task-policies.json","task-evidence.json")),"CV2D_EVIDENCE_SIZE")
        payload={x.filename:z.read(x) for x in infos}
    require(payload.pop("checksums.sha256")==checksums(payload),"CV2D_CHECKSUM_MISMATCH")
    return payload


def is_v3(raw):
    require(isinstance(raw,bytes) and len(raw)<=MAX_PACKAGE,"Package size limit")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        manifests=[x for x in z.infolist() if x.filename=="manifest.json"]
        require(len(manifests)==1 and manifests[0].file_size<=MAX_SET_BYTES,"Manifest inventory")
        return json_object(z.read(manifests[0])).get("schemaVersion") in VERSIONS


def require_submission_schema(db):
    # Existing v3/v3.1 wire cannot carry Geometry Intent. Keep the approved
    # whole-workspace v8 denial, including the archive freeze boundary.
    require(db.execute("PRAGMA user_version").fetchone()[0] not in KEYPOINT_SCHEMA_FAMILIES,
            "KEYPOINT_SUBMISSION_NOT_ADMITTED")
    require(workspace_schema_family(db)==7,
            "GEOMETRY_INTENT_SUBMISSION_NOT_ADMITTED")


def build_from_db(studio,db,session,authority,identifier,number,d,t):
    require_submission_schema(db)
    asset,rev,provenance=_context(studio,db,session,authority,identifier,number,d,t)
    row=_task_evidence_row(db,identifier,number,provenance)
    with transaction(authority.db) as remote:
        authority.check_member(session,remote)
        pins=verify_pins(remote,session.project_id,d.sha256,row["policies"],current=True)
    results=verify_evidence_set(row["evidence"],row["evidence_sha"],d,t,rev,pins)
    require(all(v["status"]=="CANDIDATE_READY" for v in results.values()),"CV2D_BLOCKED_TASK")
    source=_json(provenance);remote=authority._source(session,source["sourceId"],source["sourceVersion"])
    snap=parse_snapshot(d,t)
    payload={"annotation.json":canonical(rev),"taxonomy.json":t,"task-policies.json":row["policies"],
             "task-evidence.json":row["evidence"],"images/canonical.png":asset["canonical_blob"],
             "metadata.json":canonical(_metadata(snap,rev,source,remote.task_id)),
             "instances.coco.json":canonical(coco_for(rev,instance_rows(snap),rev["objects"]))}
    version=VERSION if source["schemaVersion"]=="CV2D_LOCAL_ROOT_PROVENANCE_1" else EXTENDED_VERSION
    payload["manifest.json"]=canonical(_manifest(rev,row["created_at"],payload,version))
    validate_documents({name:_json(payload[name]) for name in
                        ("manifest.json","annotation.json","metadata.json")})
    payload["checksums.sha256"]=checksums(payload)
    return _pack(payload)


def build(studio,session,authority,identifier,number):
    _scope(studio,session,authority)
    d,t=TaxonomyAuthority(authority).current(session)
    with transaction(studio.db_path) as db:
        return build_from_db(studio,db,session,authority,identifier,number,d,t)


def validate(raw,session,authority):
    """Recompute exact evidence, category refs, COCO and source pixels without workspace."""
    payload=_read(raw);manifest_raw=payload.pop("manifest.json")
    m=_json(manifest_raw);rev=_json(payload["annotation.json"]);meta=_json(payload["metadata.json"])
    validate_documents({"manifest.json":m,"annotation.json":rev,"metadata.json":meta})
    require(manifest_raw==canonical(_manifest(rev,m["createdAt"],payload,m["schemaVersion"])) and isinstance(m["createdAt"],str)
            and m["createdAt"].endswith("Z"),"CV2D_MANIFEST_MISMATCH")
    datetime.fromisoformat(m["createdAt"].replace("Z","+00:00"))
    require(rev["projectId"]==session.project_id and rev["userId"]==session.user_id,"CV2D_PACKAGE_SCOPE")
    d,t=TaxonomyAuthority(authority).historical(session,digest(payload["taxonomy.json"]))
    require(t==payload["taxonomy.json"] and rev["taxonomySha256"]==d.sha256,"CV2D_TAXONOMY_BYTES")
    with transaction(authority.db) as db:
        if not session.replay:authority.check_member(session,db)
        pins=verify_pins(db,session.project_id,d.sha256,payload["task-policies.json"],current=False)
    results=verify_evidence_set(payload["task-evidence.json"],digest(payload["task-evidence.json"]),d,t,rev,pins)
    require(all(v["status"]=="CANDIDATE_READY" for v in results.values()),"CV2D_BLOCKED_TASK")
    source=meta["source"]
    if m["schemaVersion"]==VERSION:
        require(isinstance(source,dict) and is_local(source["sourceId"]) and type(source["sourceVersion"]) is int
                and source["sourceVersion"]==1 and rev["saraProvenanceSha256"] is None,"CV2D_ROOT_LOCAL_IMAGE_ONLY")
        remote=authority._source(session,source["sourceId"],source["sourceVersion"])
        decoded=import_image(raw_bytes(authority,session,remote));group=group_for(authority,session,remote)
        expected={"schemaVersion":"CV2D_LOCAL_ROOT_PROVENANCE_1","projectId":session.project_id,"userId":session.user_id,
            "imageId":rev["imageId"],"sourceId":remote.id,"sourceVersion":remote.version,"sourceOrigin":"LOCAL_IMAGE",
            "sourceSha256":remote.sha256,"imageSha256":decoded["canonicalSha256"],"groupId":group}
        require(source==expected and digest(canonical(expected))==rev["provenanceSha256"]
                and rev["sourceSha256"]==remote.sha256 and rev["groupId"]==group
                and rev["imageSha256"]==decoded["canonicalSha256"]
                and (rev["width"],rev["height"])==(decoded["width"],decoded["height"])
                and payload["images/canonical.png"]==decoded["canonical"],"CV2D_SOURCE_REPLAY_MISMATCH")
    else:
        from .cv2d_source_provenance import replay_extended
        require(m["schemaVersion"]==EXTENDED_VERSION and rev["saraProvenanceSha256"] is None,
                "CV2D_UNSUPPORTED_SOURCE_LINEAGE")
        remote,expected=replay_extended(authority,session,source,
            {"imageId":rev["imageId"],"sha256":rev["imageSha256"],
             "width":rev["width"],"height":rev["height"]},payload["images/canonical.png"])
        require(digest(canonical(expected))==rev["provenanceSha256"]
                and rev["sourceSha256"]==remote.sha256 and rev["groupId"]==expected["groupId"],
                "CV2D_SOURCE_REPLAY_MISMATCH")
    snap=parse_snapshot(d,t)
    require(payload["metadata.json"]==canonical(_metadata(snap,rev,expected,remote.task_id)),
            "CV2D_METADATA_MISMATCH")
    require(payload["instances.coco.json"]==canonical(coco_for(rev,instance_rows(snap),rev["objects"])),"CV2D_COCO_MISMATCH")
    return {"cv2d":True,"manifestDigest":digest(manifest_raw),"archiveSha256":digest(raw),
            "assetId":rev["imageId"],"revision":rev["annotationRevision"],"taskId":remote.task_id,
            "taxonomySha256":d.sha256,"policyBundle":payload["task-policies.json"],
            "evidenceSha256":digest(payload["task-evidence.json"]),"sara":None}


def assert_current(db,authority,session,info):
    authority.check_member(session,db)
    authority._check_task_access(db,session,info["taskId"])
    verify_pins(db,session.project_id,info["taxonomySha256"],info["policyBundle"],current=True)


def validate_any(raw,session,authority):
    if is_v3(raw):return validate(raw,session,authority)
    from .mock_submission import validate as legacy
    return legacy(raw,session,authority)
