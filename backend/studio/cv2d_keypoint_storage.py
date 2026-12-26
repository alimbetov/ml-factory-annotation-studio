"""Isolated R9 point and observed-attribute revision history, not production migration.

The existing recovery bundle and independent manifest digest are the source.
The staged pair is never published until both version fences and exact evidence
have committed and been reopened. Normal Studio/MockCatalog paths still reject
R9. Every restored scope receives its corresponding sticky fence. Explicit
axis-aligned or contour intent can be carried with exact legacy policy facts.
An ISTE point-only successor references the prior verified operation.
Confirmed joint contour edits append replayable operation evidence atomically.
"""
from pathlib import Path
import tempfile
import math
from contextlib import closing, contextmanager
from itertools import groupby

from filelock import FileLock

from .authority_recovery import (
    AUTHORITY, _destination, _directory, _key, _sync_tree, restore_authority,
    _scope_paths, _scope_inventory, _check_cross_scope, _verify_authority_receipts,
    _backup_authority, _load_bundle, _copy_verified_database, _verify_authority, _owner, _file_hash,
)
from .content_store import _publish_no_replace, ContentStore
from .db import (
    keypoint_readonly_scope, migrate_mock_archive_digest, preview_readonly_scope, transaction,
    KEYPOINT_SCHEMA_FAMILIES, workspace_schema_family, verify_geometry_intent_lifecycle, has_geometry_intent,
    _keypoint_write_transaction, preview_readonly_active,
)
from .cv2d_revision_draft import (
    _context, _current_draft, _saved_fields, _scope, _policy_bundle,
    _insert_task_evidence, _task_evidence_row, _verify_iste_revision_rows,
    _keypoint_intent_context, _intent_payload_row, _keypoint_iste_ancestor,
)
from .cv2d_keypoint_policy import (build_keypoint_evidence_set, _verify_keypoint_evidence_set, PROFILE,
    EVIDENCE_SET_VERSION, INTENT_EVIDENCE_VERSION, MASK_EVIDENCE_VERSION, _rectangle, _mask_bbox, SEGMENTATION_PROFILES)
from .cv2d_task_policy import _revision, build_geometry_intent
from .cv2d_policy_authority import verify_pins
from .mock_catalog import MockCatalog, MockSession, workspace_for
from .project_taxonomy import TaxonomyAuthority, parse_snapshot
from .typed_attributes import check_observation_transition
from .service import Studio
from .training_class_mapping import canonical, digest, json_object, require

WORKSPACE_FENCES = {family+3:physical for physical,family in KEYPOINT_SCHEMA_FAMILIES.items()}
AUTHORITY_FENCE = 1


def _version(db):
    return db.execute("PRAGMA user_version").fetchone()[0]


def _integrity(db):
    require(db.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
            and db.execute("PRAGMA foreign_key_check").fetchone() is None,
            "KEYPOINT_STORAGE_INTEGRITY")


def _fence_workspace(db):
    """Retain the existing family and archive attestation in the caller transaction."""
    family=workspace_schema_family(db)
    require(family in (7,8,9),"KEYPOINT_WORKSPACE_FAMILY")
    migrate_mock_archive_digest(db)
    physical=_version(db)
    require(physical in WORKSPACE_FENCES and workspace_schema_family(db)==family,
            "KEYPOINT_LEGACY_ARCHIVE_FENCE")
    version=WORKSPACE_FENCES[physical]
    db.execute(f"PRAGMA user_version={version}")
    _integrity(db)
    return version


def _verify_fenced_scopes(root, *, expected_keys=None, checkpoint=lambda:None):
    """Reject mixed pairs and replay retained geometry lifecycles in every scope."""
    paths=_scope_paths(root)
    require(bool(paths) and (expected_keys is None or set(paths)==set(expected_keys)),
            "KEYPOINT_SCOPE_INVENTORY")
    versions={}
    for key,path in sorted(paths.items()):
        checkpoint()
        with keypoint_readonly_scope(path,root/AUTHORITY):
            with transaction(root/AUTHORITY) as authority,transaction(path) as db:
                _integrity(authority)
                _integrity(db)
                identity=_scope_inventory(db,key)
                _check_cross_scope(authority,db,identity["userId"],identity["projectId"])
                _verify_authority_receipts(authority,set(paths),checkpoint)
                family=workspace_schema_family(db)
                if family in (8,9):
                    verify_geometry_intent_lifecycle(db)
                if family==9:
                    _verify_iste_revision_rows(db,checkpoint=checkpoint)
                versions[key]=_version(db)
    return versions


def _verify_recovery_pair(root,*,checkpoint):
    """Verify all frozen local evidence and actual R9 source/authority bindings."""
    from .workspace_restore import _verify_database
    versions=_verify_fenced_scopes(root,checkpoint=checkpoint)
    count=0
    for key,path in sorted(_scope_paths(root).items()):
        checkpoint()
        with keypoint_readonly_scope(path,root/AUTHORITY):
            with transaction(root/AUTHORITY) as remote,transaction(path) as db:
                _verify_authority(remote,checkpoint,keypoint=True)
                tables,_,_=_verify_database(db,checkpoint=checkpoint,allow_candidate_v8=True,
                                             allow_candidate_v9=True,keypoint=True)
                identity=_scope_inventory(db,key)
                # R9 only originates from an isolated, sanitized legacy restore.
                # Never preserve an active retention action or an incomplete CAS
                # journal as if it had been safely recovered.
                require({tuple(row) for row in db.execute("SELECT sha,state FROM content_publications")}==
                        {(sha,"COMMITTED") for sha in identity["cas"]},"KEYPOINT_RECOVERY_CAS_JOURNAL")
                require(not db.execute("SELECT 1 FROM desktop_jobs WHERE state='RUNNING' LIMIT 1").fetchone(),
                        "KEYPOINT_RECOVERY_ACTIVE_JOB")
                if "retention_schedule" in tables:
                    require(not db.execute("SELECT 1 FROM retention_schedule WHERE enabled!=0 OR purge_enabled!=0").fetchone(),
                            "KEYPOINT_RECOVERY_ACTIVE_RETENTION")
                if "retention_scratch" in tables:
                    require(not db.execute("""SELECT 1 FROM retention_scratch
                        WHERE state NOT IN ('PURGED','RESTORED','RESTORED_MISSING_UNVERIFIED') LIMIT 1""").fetchone(),
                            "KEYPOINT_RECOVERY_ACTIVE_RETENTION")
                if "cv2d_revision_drafts" not in tables:
                    continue
                session=MockSession(identity["userId"],identity["projectId"])
                with closing(db.execute("""SELECT asset_id,revision,evidence_sha FROM cv2d_revision_drafts
                    WHERE json_extract(CAST(evidence AS TEXT),'$.schemaVersion') IN (?,?,?)
                    ORDER BY asset_id,revision""",(EVIDENCE_SET_VERSION,INTENT_EVIDENCE_VERSION,MASK_EVIDENCE_VERSION))) as rows:
                    for identifier,history in groupby(rows,key=lambda row:row[0]):
                        checkpoint()
                        head=db.execute("SELECT MAX(revision) FROM annotation_revisions WHERE asset_id=?",
                                        (identifier,)).fetchone()[0]
                        with _selected_pair(root,session) as (studio,authority,descriptor,taxonomy):
                            _,revision,provenance=_context(studio,db,session,authority,identifier,head,descriptor,taxonomy,historical_parent=True)
                            head_row=_task_evidence_row(db,identifier,head,provenance)
                            verified,_,_=_verified_revision(db,session,authority,identifier,revision,provenance,
                                                           descriptor,taxonomy,head_row["evidence_sha"])
                            observations=_observation_context(descriptor,taxonomy,revision,verified)
                            previous=None
                            for _,number,sha in history:
                                checkpoint()
                                require(previous is None or number==previous+1,"KEYPOINT_RECOVERY_HISTORY_GAP")
                                historical=_historical_revision(db,identifier,revision,number,observations)
                                _verified_revision(db,session,authority,identifier,historical,provenance,
                                                   descriptor,taxonomy,sha)
                                previous=number
                                count+=1
                            require(previous==head,"KEYPOINT_RECOVERY_HISTORY_GAP")
    require(count>0,"KEYPOINT_RECOVERY_NO_EVIDENCE")
    return versions,count


def backup_keypoint_authority(source,destination,*,owner,offline,checkpoint=lambda:None):
    """Reuse the offline authority recovery format without admitting legacy consumers."""
    if preview_readonly_active():
        raise PermissionError("COCO_PREVIEW_WRITE_FORBIDDEN")
    return _backup_authority(source,destination,owner=owner,offline=offline,checkpoint=checkpoint,keypoint=True)


def _rebuild_recovery_cas(workspace,db,refs,checkpoint):
    """Reconstruct only referenced CAS bytes; staging publication is atomic."""
    store=ContentStore(workspace/"objects")
    seen=set()
    for column,hash_column in (("source_blob","source_sha"),("canonical_blob","canonical_sha")):
        with closing(db.execute(f"SELECT rowid,{hash_column},length({column}) FROM assets WHERE {column} IS NOT NULL")) as rows:
            for rowid,sha,size in rows:
                checkpoint()
                require(refs.get(sha)==size,"KEYPOINT_RECOVERY_CAS_INVENTORY")
                if sha in seen:
                    continue
                with db.blobopen("assets",column,rowid,readonly=True) as blob:
                    require(store.put_stream(blob,expected_sha=sha,expected_size=size,checkpoint=checkpoint)==(sha,size),
                            "KEYPOINT_RECOVERY_CAS_DIGEST")
                store.verify(sha,expected_size=size,checkpoint=checkpoint)
                seen.add(sha)
    require(seen==set(refs),"KEYPOINT_RECOVERY_CAS_INVENTORY")
    return len(seen)


def restore_keypoint_authority(bundle,destination,expected_sha,*,owner,checkpoint=lambda:None):
    """Restore the complete fenced pair and referenced CAS into a new directory.

    The existing manifest SHA is independently retained by the operator.
    Database bytes remain exact; only disposable referenced CAS is rebuilt.
    No authority or workspace is opened through legacy mutable entry points.
    """
    from .storage_inventory import require_ingest_capacity
    from .retention import ordinary
    if preview_readonly_active():
        raise PermissionError("COCO_PREVIEW_WRITE_FORBIDDEN")
    _owner(owner)
    bundle=ordinary(_directory(bundle))
    dest=_destination(destination,bundle)
    manifest=_load_bundle(bundle,expected_sha,owner,checkpoint)
    entries=manifest["scopes"]
    estimate=manifest["authority"]["sizeBytes"]+sum(v["sizeBytes"]+sum(v["cas"].values()) for v in entries.values())
    require_ingest_capacity(dest.parent,estimated_bytes=2*estimate)
    with tempfile.TemporaryDirectory(prefix=".keypoint-recovery-",dir=dest.parent) as temporary:
        root=Path(temporary)/"pair"
        (root/"scopes").mkdir(parents=True)
        _copy_verified_database(bundle/AUTHORITY,root/AUTHORITY,manifest["authority"],checkpoint)
        for key,entry in sorted(entries.items()):
            workspace=root/"scopes"/key
            workspace.mkdir()
            _copy_verified_database(bundle/"scopes"/(key+".sqlite3"),workspace/"studio.sqlite3",entry,checkpoint)
        versions,count=_verify_recovery_pair(root,checkpoint=checkpoint)
        reports={}
        for key,path in sorted(_scope_paths(root).items()):
            entry=entries[key]
            with keypoint_readonly_scope(path,root/AUTHORITY),transaction(path) as db:
                require(_scope_inventory(db,key)=={k:entry[k] for k in ("userId","projectId","cas")},
                        "KEYPOINT_RECOVERY_SCOPE_INVENTORY")
                reports[key]={"verifiedCASObjects":_rebuild_recovery_cas(path.parent,db,entry["cas"],checkpoint),
                              "workspaceVersion":versions[key]}
        # All database bytes including history and prior receipt/journal facts
        # must remain identical to the independently anchored bundle.
        for path,entry in [(root/AUTHORITY,manifest["authority"]),
                           *((root/"scopes"/k/"studio.sqlite3",v) for k,v in entries.items())]:
            require(_file_hash(path,checkpoint)=={k:entry[k] for k in ("sha256","sizeBytes")},
                    "KEYPOINT_RECOVERY_DATABASE_CHANGED")
        _load_bundle(bundle,expected_sha,owner,checkpoint)
        _sync_tree(root)
        checkpoint()
        _publish_no_replace(root,dest)
        ContentStore._sync_directory(dest.parent)
        return {"status":"KEYPOINT_AUTHORITY_AND_REFERENCED_CAS_RESTORED_ISOLATED",
                "destination":str(dest),"manifestSha256":expected_sha,"owner":owner,
                "scopes":reports,"verifiedKeypointRevisions":count,"liveAuthorityOverwritten":False,
                "unreferencedAndExternalFilesRestored":False,"trainingEligible":False}


def read_keypoint_snapshot(root,session,identifier,expected,expected_evidence_sha):
    """Reopen the fenced pair using exact expected evidence, not legacy UI."""
    root=_directory(root)
    _verify_fenced_scopes(root)
    return _read_selected(root,session,identifier,expected,expected_evidence_sha)


@contextmanager
def _selected_pair(root,session):
    workspace=root/"scopes"/_key(session.user_id,session.project_id)
    with keypoint_readonly_scope(workspace/"studio.sqlite3",root/AUTHORITY):
        authority=MockCatalog(root,keypoint_readonly=True)
        require(workspace==workspace_for(root,session),"KEYPOINT_SCOPE_NOT_RESTORED")
        with Studio(workspace,keypoint_readonly=True) as studio:
            _scope(studio,session,authority)
            with transaction(authority.db) as remote:
                _integrity(remote)
                active=TaxonomyAuthority.current_row(remote,session.project_id)
                descriptor,taxonomy=TaxonomyAuthority._verified(remote,session.project_id,active["sha"])
            yield studio,authority,descriptor,taxonomy


def _read_selected(root,session,identifier,expected,expected_evidence_sha):
    with _selected_pair(root,session) as (studio,authority,descriptor,taxonomy):
        with transaction(studio.db_path) as db:
            _integrity(db)
            _,revision,provenance=_context(studio,db,session,authority,identifier,expected,descriptor,taxonomy)
            result,_,_=_verified_revision(db,session,authority,identifier,revision,provenance,
                                          descriptor,taxonomy,expected_evidence_sha)
            return result


def _verified_revision(db,session,authority,identifier,revision,provenance,descriptor,taxonomy,expected_sha,*,for_editor=False):
    number=revision["annotationRevision"]
    row=_task_evidence_row(db,identifier,number,provenance)
    require(row["evidence_sha"]==expected_sha,"KEYPOINT_EXPECTED_EVIDENCE")
    from .cv2d_keypoint_augmentation import VERSIONS
    hflip=json_object(provenance).get("schemaVersion") in VERSIONS
    if hflip:
        from .cv2d_keypoint_augmentation import require_same_policy_facts
        initial=_task_evidence_row(db,identifier,1,provenance)
        require(row["policies"]==initial["policies"],"KEYPOINT_HFLIP_POLICY_CHANGED")
        require_same_policy_facts(initial["evidence"],row["evidence"])
    policies=json_object(row["policies"])
    require(canonical(policies)==row["policies"],"CV2D_POLICY_CANONICAL")
    pins={sha:canonical(value) for sha,value in policies.items()}
    intent=None
    ancestor=None
    if has_geometry_intent(db,identifier):
        stored=_intent_payload_row(db,identifier,number)
        intent=(stored["payload"],stored["payload_sha"])
        if hflip:
            initial_intent=_intent_payload_row(db,identifier,1)
            require(json_object(initial_intent["payload"])["objects"]==json_object(intent[0])["objects"],
                    "KEYPOINT_HFLIP_INTENT_REPLAY")
        legacy={sha:value for sha,value in policies.items() if value.get("taskProfile")!=PROFILE}
        with transaction(authority.db) as remote:
            authority.check_member(session,remote)
            legacy_pins=verify_pins(remote,session.project_id,descriptor.sha256,canonical(legacy),current=True)
        ancestor=_keypoint_iste_ancestor(db,identifier,number,descriptor,taxonomy,revision,
            provenance,legacy_pins,intent,successor_evidence=row["evidence"])
    result,context=_verify_keypoint_evidence_set(row["evidence"],row["evidence_sha"],
        descriptor,taxonomy,revision,pins,geometry_intent=intent,iste_ancestor=ancestor)
    return ({"revision":number,"evidence":row["evidence"],"evidenceSha256":row["evidence_sha"],
             "results":result,"policyAuthority":"UNAPPROVED_DRAFT",
             "reviewVerified":False,"trainingEligible":False,
             **({"editorContext":context} if for_editor else {}),
             **({"geometryIntentSha256":intent[1]} if intent is not None else {}),
             **({"isteAncestor":ancestor} if ancestor is not None else {})},pins,intent)


def _observation_context(descriptor,taxonomy,revision,verified):
    snapshot=parse_snapshot(descriptor,taxonomy)
    ids={row["instanceId"] for row in json_object(verified["evidence"])["landmarkContent"]["instances"]}
    if verified.get("isteAncestor") is not None and not snapshot["attributeDefinitions"]:
        ids=set()  # no observed attributes; geometry scope is independent
    return {"snapshot":snapshot,"labels":revision["materialCategoryIds"],"objects":revision["objects"],
            "instance_ids":sorted(ids)}


def _check_observations(context,before,after):
    if canonical(before)!=canonical(after):
        check_observation_transition(**context,before=before,after=after)
    return after


def resolve_keypoint_head(root,session,identifier,*,legacy_revision=None,expected_taxonomy_sha=None):
    """Resolve the current verified DRAFT pin for the selected R9 material.

    Discovery and evidence verification share one read transaction. Subsequent
    editor admission must still recheck the exact returned revision and digest.
    """
    root=_directory(root)
    _verify_fenced_scopes(root)
    with _selected_pair(root,session) as (studio,authority,descriptor,taxonomy):
        if expected_taxonomy_sha is not None:
            require(descriptor.sha256==expected_taxonomy_sha,"KEYPOINT_BOOTSTRAP_TAXONOMY_CHANGED")
        with transaction(studio.db_path) as db:
            _integrity(db)
            number=db.execute("SELECT MAX(revision) FROM annotation_revisions WHERE asset_id=?",
                              (identifier,)).fetchone()[0]
            require(type(number) is int and number>0,"KEYPOINT_R9_HEAD_MISSING")
            if legacy_revision is not None:
                first=db.execute("""SELECT MIN(revision) FROM cv2d_revision_drafts WHERE asset_id=?
                    AND json_extract(CAST(evidence AS TEXT),'$.schemaVersion') IN (?,?,?)""",
                    (identifier,EVIDENCE_SET_VERSION,INTENT_EVIDENCE_VERSION,MASK_EVIDENCE_VERSION)).fetchone()[0]
                require(type(legacy_revision) is int and first==legacy_revision+1,
                        "KEYPOINT_BOOTSTRAP_LEGACY_REVISION_CHANGED")
            _,revision,provenance=_context(studio,db,session,authority,identifier,number,descriptor,taxonomy)
            row=_task_evidence_row(db,identifier,number,provenance)
            result,_,_=_verified_revision(db,session,authority,identifier,revision,provenance,
                                          descriptor,taxonomy,row["evidence_sha"])
            return result["revision"],result["evidenceSha256"]


def _support_correction_allowed(db,identifier,pins):
    """Only canonical, point-only bbox support. Intent/ISTE and derived replay are fenced."""
    asset=db.execute("SELECT kind FROM assets WHERE id=?",(identifier,)).fetchone()
    return (asset is not None and asset["kind"]=="CANONICAL_IMAGE"
            and not has_geometry_intent(db,identifier)
            and bool(pins) and all(json_object(raw)["taskProfile"]==PROFILE for raw in pins.values()))


def _region_correction_allowed(db,identifier,pins):
    """Existing true-contour semantics; ISTE uses the explicit native manual replay."""
    asset=db.execute("SELECT kind FROM assets WHERE id=?",(identifier,)).fetchone()
    return (asset is not None and asset["kind"]=="CANONICAL_IMAGE"
            and has_geometry_intent(db,identifier)
            and any(json_object(raw)["taskProfile"] in SEGMENTATION_PROFILES for raw in pins.values())
            and (workspace_schema_family(db)!=9 or db.execute(
                "SELECT 1 FROM iste_revision_evidence WHERE asset_id=? LIMIT 1",(identifier,)).fetchone() is None
                or (len([v for v in pins.values() if json_object(v)["taskProfile"]!=PROFILE])==1
                    and any(json_object(v)["taskProfile"]=="SEMANTIC_SEGMENTATION"
                            and json_object(v).get("semanticPolicy")=="UNION_REJECT_IGNORE_V1" for v in pins.values()))))


def _region_delta(before,after,ids,width,height):
    """Same-instance, same-class, same-representation contour correction."""
    from .geometry import validate_objects
    require(type(after) is list and len(before)==len(after),"KEYPOINT_REGION_IDENTITY")
    changed=set()
    for a,b in zip(before,after):
        if a==b:continue
        require(type(b) is dict and a["id"] in ids and
                (a["id"],a["categoryId"])==(b.get("id"),b.get("categoryId")),
                "KEYPOINT_REGION_IDENTITY")
        # No hidden conversion between canonical polygon and exact RLE.
        if a.get("geometryType")=="MASK":
            require(b.get("geometryType")=="MASK" and set(a)==set(b),"KEYPOINT_REGION_REPRESENTATION")
        else:
            require(set(a)==set(b)=={"id","categoryId","points"},"KEYPOINT_REGION_REPRESENTATION")
        require(validate_objects([b],width,height,{a["categoryId"]})==[b],"KEYPOINT_REGION_GEOMETRY")
        _mask_bbox(b,width,height)
        changed.add(a["id"])
    return changed


def _joint_iste_chain(descriptor,taxonomy,revision,objects,pins,intent,ids):
    """Replay explicitly confirmed same-instance contour corrections, not generic replacement."""
    from .cv2d_geometry import iste_manual_candidate
    from .cv2d_revision_draft import build_iste_operation_chain
    from .segmentation import ImageIdentity
    legacy={sha:json_object(raw) for sha,raw in pins.items() if json_object(raw)["taskProfile"]!=PROFILE}
    require(len(legacy)==1,"KEYPOINT_ISTE_POLICY")
    sha,policy=next(iter(legacy.items()))
    require(policy["taskProfile"]=="SEMANTIC_SEGMENTATION" and policy["semanticPolicy"]=="UNION_REJECT_IGNORE_V1",
            "KEYPOINT_ISTE_POLICY")
    categories={r["categoryId"]:r["name"] for r in json_object(taxonomy)["categories"]
                if r["code"] in {x["category_code"] for x in policy["classes"]}}
    before=revision["objects"]
    changed=_region_delta(before,objects,set(ids),revision["width"],revision["height"])
    protected={o["id"] for o in before}-changed
    hints={k:{"intent":v["intent"],"sourceTool":v["sourceTool"]} for k,v in json_object(intent[0])["objects"].items()}
    current=before;claims=hints;operations=[]
    width,height=revision["width"],revision["height"]
    for candidate in objects:
        if candidate["id"] not in changed:continue
        tool="REGION_CORRECTION" if candidate.get("geometryType")=="MASK" else "POLYGON_EDIT"
        after,new_claims,evidence=iste_manual_candidate(current,width,height,categories,claims,protected,
                                                       tool,candidate,joint=True)
        operations.append({"kind":"MANUAL","evidence":evidence})
        current,claims=after,new_claims
    require(current==objects,"KEYPOINT_ISTE_CONTOUR_REPLAY")
    identity=ImageIdentity(revision["imageId"],revision["imageSha256"],revision["annotationRevision"],width,height)
    raw,chain_sha,final,final_hints=build_iste_operation_chain(identity,descriptor.sha256,sha,categories,
        before,hints,protected,operations,joint=True)
    require(final==objects and final_hints==claims,"KEYPOINT_ISTE_CONTOUR_REPLAY")
    return raw,chain_sha,claims,final


def _support_delta(before,after,ids):
    """Keep exact instance identity, order, categories and non-support fields."""
    require(len(before)==len(after),"KEYPOINT_SUPPORT_IDENTITY")
    changed=set()
    for a,b in zip(before,after):
        if a==b:continue
        require(a["id"] in ids and {k:v for k,v in a.items() if k!="points"}==
                {k:v for k,v in b.items() if k!="points"},"KEYPOINT_SUPPORT_IDENTITY")
        _rectangle(a);_rectangle(b)
        changed.add(a["id"])
    return changed


def _correct_support_boxes(revision,points,boxes):
    require(type(boxes) is dict and bool(boxes) and all(type(box) is list for box in boxes.values()),
            "KEYPOINT_SUPPORT_BOXES")
    require(type(points) is dict and type(points.get("instances")) is list and
            all(type(row) is dict and type(row.get("instanceId")) is str and type(row.get("points")) is list
                for row in points["instances"]),"KEYPOINT_SUPPORT_CONTENT")
    rows={row["instanceId"]:row for row in points["instances"]}
    require(len(rows)==len(points["instances"]),"KEYPOINT_SUPPORT_CONTENT")
    require(set(boxes)<=set(rows),"KEYPOINT_SUPPORT_IDENTITY")
    objects=[]
    for obj in revision["objects"]:
        box=boxes.get(obj["id"])
        if box is not None:
            require(type(box) is list and len(box)==4 and all(type(v) in (float,int) and math.isfinite(v) for v in box),
                    "KEYPOINT_SUPPORT_BOXES")
            x0,y0,x1,y1=box
            require(0<=x0<x1<=revision["width"] and 0<=y0<y1<=revision["height"],"KEYPOINT_SUPPORT_BOXES")
            require(rows[obj["id"]].get("regionRole")=="BBOX_SUPPORT_ONLY","KEYPOINT_SUPPORT_ROLE")
            _rectangle(obj)
            for point in rows[obj["id"]]["points"]:
                require(type(point) is dict and "xy" in point,"KEYPOINT_SUPPORT_CONTENT")
                if point["xy"] is not None:
                    require(type(point["xy"]) is list and len(point["xy"])==2 and
                            all(type(v) in (float,int) and math.isfinite(v) for v in point["xy"]),
                            "KEYPOINT_SUPPORT_CONTENT")
                    x,y=point["xy"]
                    require(x0<=x<x1 and y0<=y<y1,"KEYPOINT_SUPPORT_POINT_OUTSIDE")
            obj=dict(obj,points=[[float(x0),float(y0)],[float(x1),float(y0)],
                                 [float(x1),float(y1)],[float(x0),float(y1)]])
        objects.append(obj)
    _support_delta(revision["objects"],objects,set(rows))
    return objects


def read_keypoint_editor(root,session,identifier,expected,expected_evidence_sha):
    """Exact isolated editor input; derive schema and geometry from verified evidence."""
    root=_directory(root)
    _verify_fenced_scopes(root)
    with _selected_pair(root,session) as (studio,authority,descriptor,taxonomy):
        with transaction(studio.db_path) as db:
            asset,revision,provenance=_context(studio,db,session,authority,identifier,expected,descriptor,taxonomy)
            result,pins,_=_verified_revision(db,session,authority,identifier,revision,provenance,
                                           descriptor,taxonomy,expected_evidence_sha,for_editor=True)
            observations=_observation_context(descriptor,taxonomy,revision,result)
            allowed=_support_correction_allowed(db,identifier,pins)
            region_allowed=_region_correction_allowed(db,identifier,pins)
            anchor=revision["objects"]
            if allowed or region_allowed:
                first=db.execute("""SELECT MIN(revision) FROM cv2d_revision_drafts WHERE asset_id=?
                    AND json_extract(CAST(evidence AS TEXT),'$.schemaVersion') IN (?,?,?)""",
                    (identifier,EVIDENCE_SET_VERSION,INTENT_EVIDENCE_VERSION,MASK_EVIDENCE_VERSION)).fetchone()[0]
                if first!=expected:
                    historical=_historical_revision(db,identifier,revision,first,observations)
                    proof=_task_evidence_row(db,identifier,first,provenance)
                    _verified_revision(db,session,authority,identifier,historical,provenance,
                                        descriptor,taxonomy,proof["evidence_sha"])
                    anchor=historical["objects"]
            from .cv2d_keypoint_policy import allowed_transform_operations
            return {**result,"image":asset["canonical_blob"],"objects":revision["objects"],
                    "transformOperations":sorted(allowed_transform_operations({k:json_object(v) for k,v in pins.items()})),
                    "anchorObjects":anchor,"supportCorrection":allowed,"regionCorrection":region_allowed,
                    "landmarks":json_object(result["evidence"])["landmarkContent"],
                    "attributes":revision["attributes"],
                    "observationContext":observations}


def _historical_revision(db,identifier,revision,number,observation_context):
    require(type(number) is int and 0<number<=revision["annotationRevision"],"KEYPOINT_HISTORY_REVISION")
    saved=db.execute("SELECT * FROM annotation_revisions WHERE asset_id=? AND revision=?",
                     (identifier,number)).fetchone()
    require(saved is not None and saved["status"]=="DRAFT","KEYPOINT_HISTORY_REVISION")
    pinned,objects,labels,attributes,disposition=_saved_fields(db,identifier,saved)
    require(pinned["sha"]==revision["taxonomySha256"] and
            canonical([labels,disposition])==
            canonical([revision["materialCategoryIds"],revision["imageDisposition"]]),
            "KEYPOINT_HISTORY_CONTEXT_CHANGED")
    if objects!=revision["objects"]:
        row=db.execute("SELECT policies,evidence FROM cv2d_revision_drafts WHERE asset_id=? AND revision=?",
                       (identifier,revision["annotationRevision"])).fetchone()
        pins={sha:canonical(value) for sha,value in json_object(row["policies"]).items()}
        ids={r["instanceId"] for r in json_object(row["evidence"])["landmarkContent"]["instances"]}
        if _support_correction_allowed(db,identifier,pins):
            _support_delta(revision["objects"],objects,ids)
        elif _region_correction_allowed(db,identifier,pins):
            # The historical revision is verified with its own intent and bbox.
            _region_delta(revision["objects"],objects,ids,revision["width"],revision["height"])
        else:raise ValueError("KEYPOINT_HISTORY_CONTEXT_CHANGED")
    _check_observations(observation_context,revision["attributes"],attributes)
    return dict(revision,annotationRevision=number,objects=objects,attributes=attributes)


def read_keypoint_history_revision(root,session,identifier,expected,expected_evidence_sha,
                                   *,target_revision,target_evidence_sha,include_observations=False):
    """Read a verified historical point revision against an exact current head."""
    root=_directory(root)
    _verify_fenced_scopes(root)
    with _selected_pair(root,session) as (studio,authority,descriptor,taxonomy):
        with transaction(studio.db_path) as db:
            _,revision,provenance=_context(studio,db,session,authority,identifier,expected,descriptor,taxonomy)
            verified,_,_=_verified_revision(db,session,authority,identifier,revision,provenance,descriptor,taxonomy,
                               expected_evidence_sha)
            observations=_observation_context(descriptor,taxonomy,revision,verified)
            historical=_historical_revision(db,identifier,revision,target_revision,observations)
            result,_,_=_verified_revision(db,session,authority,identifier,historical,provenance,
                                          descriptor,taxonomy,target_evidence_sha)
            if include_observations:
                from .typed_attributes import observation_definitions
                ids={r["instanceId"] for r in json_object(result["evidence"])["landmarkContent"]["instances"]}
                definitions=observation_definitions(observations["snapshot"],historical["objects"],ids)
                values=historical["attributes"]["instances"]
                result["observations"]={identifier:{d["attributeId"]:values.get(identifier,{}).get(d["attributeId"])
                    for d in fields} for identifier,fields in definitions.items() if fields}
            return result


def read_keypoint_history(root,session,identifier,expected,expected_evidence_sha,*,before=None,limit=10):
    """Bounded newest-first page of verified point revisions, excluding legacy history."""
    require(type(expected) is int and expected>0 and type(limit) is int and 1<=limit<=50
            and (before is None or type(before) is int and 1<before<=expected+1),
            "KEYPOINT_HISTORY_PAGE")
    root=_directory(root)
    _verify_fenced_scopes(root)
    with _selected_pair(root,session) as (studio,authority,descriptor,taxonomy):
        with transaction(studio.db_path) as db:
            _,revision,provenance=_context(studio,db,session,authority,identifier,expected,descriptor,taxonomy)
            verified,_,_=_verified_revision(db,session,authority,identifier,revision,provenance,descriptor,taxonomy,
                               expected_evidence_sha)
            observations=_observation_context(descriptor,taxonomy,revision,verified)
            entries=[]
            number=(before if before is not None else expected+1)-1
            while number>0 and len(entries)<=limit:
                stored=db.execute("SELECT evidence_sha FROM cv2d_revision_drafts WHERE asset_id=? AND revision=?",
                                  (identifier,number)).fetchone()
                if stored is None:
                    break
                row=_task_evidence_row(db,identifier,number,provenance)
                if json_object(row["evidence"]).get("schemaVersion") not in (
                    EVIDENCE_SET_VERSION,INTENT_EVIDENCE_VERSION,MASK_EVIDENCE_VERSION):
                    break
                historical=_historical_revision(db,identifier,revision,number,observations)
                proof,_,_=_verified_revision(db,session,authority,identifier,historical,provenance,
                                              descriptor,taxonomy,stored[0])
                entries.append({"revision":number,"evidenceSha256":proof["evidenceSha256"],
                                "createdAt":row["created_at"]})
                number-=1
            return {"entries":entries[:limit],"nextBefore":entries[limit-1]["revision"] if len(entries)>limit else None}


def save_keypoint_revision(root,session,identifier,expected,expected_evidence_sha,content,
                           *,attributes=None,support_boxes=None,region_objects=None,region_confirmed=False,checkpoint=lambda phase:None):
    """Append points, permitted support/contour corrections and observations in one DRAFT."""
    return _append_keypoint_revision(root,session,identifier,expected,expected_evidence_sha,
                                     content=content,attributes=attributes,support_boxes=support_boxes,region_objects=region_objects,
                                     region_confirmed=region_confirmed,checkpoint=checkpoint)


def restore_keypoint_revision(root,session,identifier,expected,expected_evidence_sha,*,
                              target_revision,target_evidence_sha,checkpoint=lambda phase:None):
    """Persistent undo/redo: append verified historical points and attributes, never rewrite history."""
    return _append_keypoint_revision(root,session,identifier,expected,expected_evidence_sha,
        target=(target_revision,target_evidence_sha),checkpoint=checkpoint)


def _append_keypoint_revision(root,session,identifier,expected,expected_evidence_sha,*,
                              content=None,target=None,attributes=None,support_boxes=None,region_objects=None,region_confirmed=False,
                              import_request=None,preview_sha=None,confirmed=False,checkpoint):
    if preview_readonly_active():
        raise PermissionError("COCO_PREVIEW_WRITE_FORBIDDEN")
    root=_directory(root)
    workspace=root/"scopes"/_key(session.user_id,session.project_id)
    require(workspace.is_dir() and _directory(workspace)==workspace,"KEYPOINT_SCOPE_NOT_RESTORED")
    lock_path=workspace/".studio.lock"
    require(not lock_path.is_symlink() and not getattr(lock_path,"is_junction",lambda:False)(),
            "KEYPOINT_UNSAFE_LOCK")
    with FileLock(str(lock_path),thread_local=False,timeout=0) as held:
        _verify_fenced_scopes(root)
        with _selected_pair(root,session) as (studio,authority,descriptor,taxonomy):
            with _keypoint_write_transaction(studio.db_path,lock=held) as db:
                asset,revision,provenance=_context(studio,db,session,authority,identifier,expected,descriptor,taxonomy)
                current,pins,intent=_verified_revision(db,session,authority,identifier,revision,provenance,
                                                      descriptor,taxonomy,expected_evidence_sha)
                observations=_observation_context(descriptor,taxonomy,revision,current)
                value=json_object(current["evidence"])
                point_ids={r["instanceId"] for r in value["landmarkContent"]["instances"]}
                claims=[(raw,sha,value["entries"][sha]["evidence"]["facts"]) for sha,raw in pins.items()]
                bundle,claims=_policy_bundle(claims,keypoint_candidate=True)
                if import_request is not None:
                    from .cv2d_keypoint_import import preview_keypoints_import
                    require(confirmed is True, "KEYPOINT_IMPORT_CONFIRMATION")
                    require(type(import_request) is dict and set(import_request)=={
                        "raw","reference_png","image_id","category_map","instance_map",
                        "source_definitions","policy_sha"}, "KEYPOINT_IMPORT_REQUEST")
                    preview=preview_keypoints_import(**import_request,canonical_png=asset["canonical_blob"],
                        evidence=current["evidence"],evidence_sha=expected_evidence_sha,
                        descriptor=descriptor,taxonomy=taxonomy,revision=revision,pins=pins,
                        geometry_intent=intent,iste_ancestor=current.get("isteAncestor"))
                    require(preview["previewSha256"]==preview_sha, "KEYPOINT_IMPORT_PREVIEW_STALE")
                    content=preview["content"]
                objects=revision["objects"]
                if target is not None:
                    historical=_historical_revision(db,identifier,revision,target[0],observations)
                    past,past_pins,_=_verified_revision(db,session,authority,identifier,historical,provenance,
                                                       descriptor,taxonomy,target[1])
                    past_value=json_object(past["evidence"])
                    require(past_pins==pins and canonical({k:v["evidence"]["facts"] for k,v in past_value["entries"].items()})==
                            canonical({k:v["evidence"]["facts"] for k,v in value["entries"].items()}),
                            "KEYPOINT_HISTORY_POLICY_CHANGED")
                    attributes=historical["attributes"]
                    objects=historical["objects"]
                    # The historical points were verified against their own support above.
                    # Revalidating them against the current box would reject a valid restore.
                    points=past_value["landmarkContent"]
                attributes=revision["attributes"] if attributes is None else _check_observations(observations,revision["attributes"],attributes)
                ancestor=current.get("isteAncestor")
                require(not (support_boxes is not None and region_objects is not None),"KEYPOINT_REGION_MUTATION_CONFLICT")
                if region_objects is not None:
                    require(target is None and import_request is None and region_confirmed is True
                            and _region_correction_allowed(db,identifier,pins),
                            "KEYPOINT_REGION_CORRECTION_FENCED")
                    require(bool(_region_delta(revision["objects"],region_objects,point_ids,
                                               revision["width"],revision["height"])),"KEYPOINT_REGION_UNCHANGED")
                    objects=region_objects
                joint=None
                if target is None:
                    # A draft's content pin must match the source revision. Geometry
                    # and landmark coordinates are then validated together against
                    # the proposed support, not the superseded bbox.
                    require(type(content) is dict and content.get("baseRevisionContentSha256")==_revision(descriptor,taxonomy,revision)[3],
                            "KEYPOINT_BASE_REVISION_MISMATCH")
                    if support_boxes is not None:
                        require(import_request is None and _support_correction_allowed(db,identifier,pins),
                                "KEYPOINT_SUPPORT_CORRECTION_FENCED")
                        objects=_correct_support_boxes(revision,content,support_boxes)
                    if ancestor is not None and objects!=revision["objects"]:
                        joint=_joint_iste_chain(descriptor,taxonomy,revision,objects,pins,intent,point_ids)
                        objects=joint[3]
                    proposed=dict(revision,objects=objects)
                    proposed_intent=intent
                    if intent is not None and objects!=revision["objects"]:
                        hints={k:{"intent":v["intent"],"sourceTool":v["sourceTool"]}
                               for k,v in json_object(intent[0])["objects"].items()}
                        if joint is not None:hints=joint[2]
                        legacy_pins={k:v for k,v in pins.items() if json_object(v)["taskProfile"]!=PROFILE}
                        proof=build_geometry_intent(descriptor,taxonomy,proposed,legacy_pins,hints)
                        proposed_intent=(proof,digest(proof))
                    content=dict(content,baseRevisionContentSha256=_revision(descriptor,taxonomy,proposed)[3])
                    raw,_=build_keypoint_evidence_set(descriptor,taxonomy,proposed,claims,content,
                                                     geometry_intent=proposed_intent,iste_ancestor=ancestor)
                    points=json_object(raw)["landmarkContent"]
                elif support_boxes is not None:
                    raise ValueError("KEYPOINT_SUPPORT_CORRECTION_FENCED")
                if target is not None and ancestor is not None and objects!=revision["objects"]:
                    joint=_joint_iste_chain(descriptor,taxonomy,revision,objects,pins,intent,point_ids)
                    objects=joint[3]
                number=expected+1
                studio._insert_revision(db,identifier,number,"DRAFT",objects,"local-annotator",
                     disposition=revision["imageDisposition"],attributes=attributes,
                     intent_write=intent is not None,iste_chain_write=joint is not None,
                     keypoint_iste_ancestor=ancestor if joint is None else None)
                _,new_revision,new_provenance=_context(studio,db,session,authority,identifier,number,descriptor,taxonomy)
                require(new_provenance==provenance,"KEYPOINT_HISTORY_CONTEXT_CHANGED")
                points["baseRevisionContentSha256"]=_revision(descriptor,taxonomy,new_revision)[3]
                new_intent=None
                if intent is not None:
                    hints={k:{"intent":v["intent"],"sourceTool":v["sourceTool"]}
                           for k,v in json_object(intent[0])["objects"].items()}
                    if joint is not None:hints=joint[2]
                    legacy_pins={k:v for k,v in pins.items() if json_object(v).get("taskProfile")!=PROFILE}
                    intent_raw=build_geometry_intent(descriptor,taxonomy,new_revision,legacy_pins,hints)
                    new_intent=(intent_raw,digest(intent_raw))
                    db.execute("INSERT INTO geometry_intent_evidence VALUES (?,?,?,?)",
                               (identifier,number,*new_intent))
                if joint is not None:
                    from .cv2d_revision_draft import joint_iste_anchor
                    ancestor=joint_iste_anchor(number,joint[1],expected_evidence_sha,new_intent[1])
                    db.execute("INSERT INTO iste_revision_evidence VALUES (?,?,?,?)",
                               (identifier,number,joint[0],joint[1]))
                raw,_=build_keypoint_evidence_set(descriptor,taxonomy,new_revision,claims,points,
                                                  geometry_intent=new_intent,iste_ancestor=ancestor)
                _insert_task_evidence(db,identifier,number,raw,bundle,provenance)
                if new_intent is not None:
                    verify_geometry_intent_lifecycle(db,identifier)
                _integrity(db)
                result,_,_=_verified_revision(db,session,authority,identifier,new_revision,provenance,
                                               descriptor,taxonomy,digest(raw))
                if joint is not None:
                    # Do not commit a new contour revision that cannot be published
                    # within the existing bounded wire proof.
                    from .cv2d_keypoint_wire import _collect_iste_lineage
                    _collect_iste_lineage(db,new_revision,provenance,ancestor,pins)
                checkpoint("BEFORE_COMMIT")
                return result


def persist_keypoint_snapshot(bundle_path,destination,manifest_sha,*,owner,session,
                              identifier,expected,claims,content,checkpoint=lambda phase:None):
    """Publish a new isolated fenced copy, preserving the original backup.

    The points belong to the existing saved revision. Append exactly one new
    DRAFT with unchanged region, bind its candidate evidence to its new base
    digest and commit local revision/evidence/fence together. Authority v1 is
    committed first, only inside the private restore directory; a failure
    leaves no published mixed pair. No policy publication or training.
    """
    source=_directory(bundle_path)
    dest=_destination(destination,source)
    policy_bundle,frozen=_policy_bundle(claims,keypoint_candidate=True)
    with tempfile.TemporaryDirectory(prefix=".keypoint-restore-",dir=dest.parent) as temporary:
        root=Path(temporary)/"pair"
        restored=restore_authority(source,root,manifest_sha,owner=owner,
                                   checkpoint=lambda:checkpoint("RESTORE"))
        paths=_scope_paths(root)
        require(set(paths)==set(restored["scopes"]),"KEYPOINT_SCOPE_INVENTORY")
        checkpoint("RESTORED")
        # Restore already attested bytes, identities and referenced CAS.
        # No authority or scope is published outside this staging directory.
        authority=MockCatalog(root)
        workspace=workspace_for(root,session)
        require((workspace/"studio.sqlite3").is_file(),"KEYPOINT_SCOPE_NOT_RESTORED")
        with Studio(workspace) as studio:
            _scope(studio,session,authority)
            descriptor,taxonomy=TaxonomyAuthority(authority).current(session)
            with transaction(studio.db_path,write=True) as db:
                require(workspace_schema_family(db) in (7,8,9),"KEYPOINT_WORKSPACE_FAMILY")
                _integrity(db)
                _,old=_current_draft(studio,db,session,identifier,expected)
                with preview_readonly_scope():
                    _,revision,provenance=_context(studio,db,session,authority,identifier,expected,descriptor,taxonomy)
                    merged,old_intent,hints,legacy_pins,ancestor=_keypoint_intent_context(db,session,authority,identifier,
                        expected,descriptor,taxonomy,revision,provenance,frozen)
                    policy_bundle,merged=_policy_bundle(merged,keypoint_candidate=True)
                    current_raw,_=build_keypoint_evidence_set(descriptor,taxonomy,revision,merged,content,
                                                            geometry_intent=old_intent,iste_ancestor=ancestor)
                # Reuse the existing immutable revision writer. No geometry
                # remap, no additional store, no profile or approval mutation.
                _,objects,_,attributes,disposition=_saved_fields(db,identifier,old)
                number=expected+1
                # An ISTE point-only successor is never a legacy v9 write.
                # Set the sticky R9 fence inside this uncommitted local
                # transaction before entering the guarded revision writer.
                # Authority still commits before the workspace transaction.
                workspace_version=_fence_workspace(db) if ancestor is not None else None
                studio._insert_revision(db,identifier,number,"DRAFT",objects,
                    "local-annotator",disposition=disposition,attributes=attributes,
                    intent_write=old_intent is not None,keypoint_iste_ancestor=ancestor)
                with preview_readonly_scope():
                    _,revision,provenance=_context(studio,db,session,authority,identifier,number,descriptor,taxonomy)
                    points=json_object(current_raw)["landmarkContent"]
                    points["baseRevisionContentSha256"]=_revision(descriptor,taxonomy,revision)[3]
                    new_intent=None
                    if old_intent is not None:
                        intent_raw=build_geometry_intent(descriptor,taxonomy,revision,legacy_pins,hints)
                        new_intent=(intent_raw,digest(intent_raw))
                    raw,results=build_keypoint_evidence_set(descriptor,taxonomy,revision,merged,points,
                                                           geometry_intent=new_intent,iste_ancestor=ancestor)
                _insert_task_evidence(db,identifier,number,raw,policy_bundle,provenance)
                if new_intent is not None:
                    db.execute("INSERT INTO geometry_intent_evidence VALUES (?,?,?,?)",
                               (identifier,number,*new_intent))
                    verify_geometry_intent_lifecycle(db,identifier)
                checkpoint("BEFORE_AUTHORITY_FENCE")
                with transaction(authority.db,write=True) as remote:
                    require(_version(remote)==0,"KEYPOINT_AUTHORITY_VERSION")
                    authority.check_member(session,remote)
                    active=TaxonomyAuthority.current_row(remote,session.project_id)
                    require(TaxonomyAuthority._verified(remote,session.project_id,active["sha"])==
                            (descriptor,taxonomy),"KEYPOINT_TAXONOMY_CHANGED")
                    if legacy_pins:
                        verify_pins(remote,session.project_id,descriptor.sha256,
                                    canonical({sha:json_object(raw) for sha,raw in legacy_pins.items()}),current=True)
                    _integrity(remote)
                    remote.execute(f"PRAGMA user_version={AUTHORITY_FENCE}")
                checkpoint("AFTER_AUTHORITY_FENCE")
                # Existing legacy readers reject all future physical versions.
                # The selected fence commits with the complete typed row.
                if workspace_version is None:
                    workspace_version=_fence_workspace(db)
                else:
                    _integrity(db)
            checkpoint("AFTER_WORKSPACE_COMMIT")
        for key,path in sorted(paths.items()):
            if path==workspace/"studio.sqlite3":
                continue
            with transaction(path,write=True) as db:
                _fence_workspace(db)
            checkpoint("AFTER_RETAINED_SCOPE_COMMIT")
        versions=_verify_fenced_scopes(root,expected_keys=restored["scopes"])
        replay=_read_selected(root,session,identifier,number,digest(raw))
        require(replay["evidence"]==raw and replay["results"]==results,"KEYPOINT_CONTEXT_REOPEN")
        checkpoint("REOPENED")
        _sync_tree(root)
        checkpoint("BEFORE_PUBLISH")
        _publish_no_replace(root,dest)
        ContentStore._sync_directory(dest.parent)
        return {"destination":str(dest),"revision":number,"evidenceSha256":digest(raw),
                "workspaceVersion":workspace_version,"authorityVersion":AUTHORITY_FENCE,
                "scopeVersions":versions,
                "results":results,"policyAuthority":"UNAPPROVED_DRAFT",
                "reviewVerified":False,"trainingEligible":False,
                **({"geometryIntentSha256":new_intent[1]} if new_intent is not None else {}),
                **({"isteAncestor":ancestor} if ancestor is not None else {})}
