"""MOCK-only initialization of an isolated, unapproved Keypoints draft.

Reuse the source-qualified candidate report, legacy authority recovery and
the existing fenced snapshot writer. Never publish a policy or infer anatomy.
"""
from pathlib import Path
from tempfile import TemporaryDirectory

from .authority_recovery import _backup_authority, _directory
from .cv2d_keypoint_storage import persist_keypoint_snapshot, resolve_keypoint_head
from .cv2d_keypoint_policy import build_keypoint_policy, build_keypoint_evidence_set, _region_mode
from .cv2d_keypoints import (DEFINITION_VERSION, CONTENT_VERSION, normalize_definition,
                             MAX_INSTANCES, MAX_IMAGE_SLOTS, MAX_IMAGE_EDGES)
from .cv2d_revision_draft import (_context, _scope, _current_draft, _keypoint_intent_context,
                                  _task_evidence_row)
from .cv2d_task_policy import _revision, verify_geometry_intent, verify_evidence_set, MAX_POLICIES
from .db import transaction, preview_readonly_scope, has_geometry_intent
from .project_taxonomy import TaxonomyAuthority
from .training_class_mapping import canonical, digest, json_object, require

SOURCE_SHA="3fa36327f42f9a2750d6f6079ac5bc77d090d3ebe1136042816321dae31a1562"
SOURCE=Path(__file__).resolve().parents[2]/"docs/qualification/keypoints-g0-face-hand-sources.json"
PRESETS={
    "body17":"Body · 17 (COCO source candidate)",
    "hand21-mediapipe":"Hand · 21 (MediaPipe source candidate)",
    "hand21-mmpose":"Hand · 21 (MMPose source candidate)",
    "faceBasic":"Face · 5 (local candidate)",
    "face68":"Face · 68 (300W source candidate)",
    "face468":"Face · 468 (sparse contours)",
    "face478":"Face · 478 (sparse contours + iris)",
}


def preset_definitions(category_code):
    raw=SOURCE.read_bytes()
    require(digest(raw)==SOURCE_SHA,"KEYPOINT_PRESET_SOURCE_DIGEST")
    data=json_object(raw)
    require(data["status"]=="SOURCE_VALIDATION_ONLY_NOT_ADMITTED","KEYPOINT_PRESET_SOURCE_STATUS")
    definitions={}
    for key in PRESETS:
        row=data["hand21"][key.split("-")[1]] if key.startswith("hand21-") else data[key]
        names=row.get("slots")
        if names is None:
            require(row["orderedIds"]==f'0..{row["count"]-1}',"KEYPOINT_PRESET_SLOT_ORDER")
            names=[str(i) for i in range(row["count"])]
        ids=[str(i) for i in range(len(names))]
        flip=None if key.startswith("hand21-") else row["flip"]
        definitions[key]=normalize_definition({
            "schemaVersion":DEFINITION_VERSION,"categoryCode":category_code,
            "definitionId":key+"-source-candidate","version":1,"minSupervised":1,
            "slots":[{"id":i,"name":name,"required":False,"allowNA":False} for i,name in zip(ids,names)],
            "edges":[[ids[a],ids[b]] for a,b in row["edges"]],
            "hflip":None if flip is None else [ids[i] for i in flip]})
    return definitions


def managed_root(authority,session,identifier):
    source=_directory(authority.root)
    # No arbitrary path interpolation from user/project/material identifiers.
    key=digest(canonical([session.user_id,session.project_id,identifier]))
    return _directory(source.parent/(source.name+"-keypoints")/key)


def local_registration_required(studio,session,authority,identifier,expected):
    """Identify only an unregistered raw LOCAL_IMAGE root, not incoming sources."""
    from .source_local import resolve
    from .source_preparation import collect
    with preview_readonly_scope():
        _scope(studio,session,authority)
        with transaction(studio.db_path) as db:
            asset,_=_current_draft(studio,db,session,identifier,expected)
            root,_=collect(db,asset)
            return (root["source_format"] in ("PNG","JPEG")
                    and resolve(db,root,session) is None and db.execute(
                       "SELECT 1 FROM mock_source_mapping WHERE asset_id=?",(root["id"],)).fetchone() is None)


def _candidate(studio,session,authority,identifier,expected,selection,coverage,transform_operations=None):
    require(type(selection) is dict and 0<len(selection)<=MAX_POLICIES,"KEYPOINT_PRESET_SELECTION_REQUIRED")
    require(type(coverage) is bool,"KEYPOINT_PRESET_COVERAGE")
    with preview_readonly_scope():
        _scope(studio,session,authority)
        with transaction(authority.db) as remote:
            authority.check_member(session,remote)
            row=TaxonomyAuthority.current_row(remote,session.project_id)
            descriptor,taxonomy=TaxonomyAuthority._verified(remote,session.project_id,row["sha"])
        with transaction(studio.db_path) as db:
            _,revision,provenance=_context(studio,db,session,authority,identifier,expected,descriptor,taxonomy)
            _,categories,objects,base_sha,_=_revision(descriptor,taxonomy,revision)
            present={obj["categoryId"] for obj in objects}
            require(set(selection)<=present,"KEYPOINT_PRESET_CATEGORY_NOT_PRESENT")
            claims=[];definitions={}
            for cid,key in sorted(selection.items()):
                require(key in PRESETS,"KEYPOINT_PRESET_UNKNOWN")
                code=categories[cid]["code"]
                definition=preset_definitions(code)[key]
                policy=build_keypoint_policy(descriptor,taxonomy,domain="mock-"+key+"-"+code+("-transforms" if transform_operations else ""),
                    selection_mode="EXACT",category_code=code,guideline_version="1",
                    guideline_text="Unapproved manual source candidate; "+SOURCE_SHA+
                        ". Verify anatomy and project suitability before independent admission.",
                    definitions={code:definition},transform_operations=transform_operations)
                claims.append((policy,digest(policy),{"objectCoverage":"COMPLETE" if coverage else "UNKNOWN",
                                                    "negativeConfirmed":False}))
                definitions[cid]=definition
            # In the no-intent family retain existing exact task facts too.
            # Only CLASSIFICATION is currently supported alongside point-only
            # bbox evidence; the existing compiler rejects other profiles.
            if (not has_geometry_intent(db,identifier) and db.execute(
                    "SELECT 1 FROM sqlite_master WHERE name='cv2d_revision_drafts'").fetchone()
                    and db.execute("SELECT 1 FROM cv2d_revision_drafts WHERE asset_id=? AND revision=?",
                                   (identifier,expected)).fetchone()):
                from .cv2d_policy_authority import verify_pins
                saved=_task_evidence_row(db,identifier,expected,provenance)
                with transaction(authority.db) as remote:
                    authority.check_member(session,remote)
                    pins=verify_pins(remote,session.project_id,descriptor.sha256,saved["policies"],current=True)
                verify_evidence_set(saved["evidence"],saved["evidence_sha"],descriptor,taxonomy,revision,pins)
                entries=json_object(saved["evidence"])["entries"]
                claims.extend((raw,sha,entries[sha]["evidence"]["facts"]) for sha,raw in sorted(pins.items()))
            merged,intent,_,legacy,ancestor=_keypoint_intent_context(db,session,authority,identifier,expected,
                descriptor,taxonomy,revision,provenance,claims)
            role="BBOX_SUPPORT_ONLY" if intent is None else _region_mode(
                verify_geometry_intent(*intent,descriptor,taxonomy,revision,legacy),legacy)
            rows=[];total_slots=total_edges=0
            for obj in objects:
                schema=definitions.get(obj["categoryId"])
                if schema is not None:
                    total_slots+=len(schema["slots"]);total_edges+=len(schema["edges"])
                    require(len(rows)<MAX_INSTANCES and total_slots<=MAX_IMAGE_SLOTS
                            and total_edges<=MAX_IMAGE_EDGES,"KEYPOINT_PRESET_IMAGE_LIMIT")
                    rows.append({"instanceId":obj["id"],"definitionSha256":digest(canonical(schema)),
                        "regionRole":role,"points":[{"id":slot["id"],"state":"UNKNOWN","xy":None}
                                                  for slot in schema["slots"]]})
            content={"schemaVersion":CONTENT_VERSION,"baseRevisionContentSha256":base_sha,"instances":rows}
            # Preflight every existing region, policy and numeric cap before an expensive copy.
            _,results=build_keypoint_evidence_set(descriptor,taxonomy,revision,merged,content,
                                                  geometry_intent=intent,iste_ancestor=ancestor)
            require(all(not r["trainingEligible"] for r in results.values()),"KEYPOINT_PRESET_DRAFT_ONLY")
            return claims,content


def initialize_mock_keypoints(studio,session,authority,identifier,expected,selection,coverage,*,confirmed,
                              register_local=False,transform_operations=None,checkpoint=lambda:None,before_publish=lambda:None):
    """Caller owns the Studio lock and a modal, quiescent MOCK editor.

    Confirmation covers all other clients stopped, not policy approval.
    Snapshot and final publication are both no-replace and isolated.
    """
    require(confirmed is True,"KEYPOINT_BOOTSTRAP_CONFIRMATION_REQUIRED")
    require(studio.lock is not None and studio.lock.is_locked,"KEYPOINT_BOOTSTRAP_ACTIVE_STUDIO_LOCK")
    destination=managed_root(authority,session,identifier)
    require(not destination.exists(),"KEYPOINT_BOOTSTRAP_ALREADY_EXISTS")
    require(type(register_local) is bool,"KEYPOINT_LOCAL_REGISTRATION_CONFIRMATION")
    if local_registration_required(studio,session,authority,identifier,expected):
        require(register_local,"KEYPOINT_LOCAL_REGISTRATION_CONFIRMATION")
        # Same explicit, idempotent LOCAL_IMAGE registration as the MOCK
        # outgoing page; a successful registration is durable independently
        # of subsequent draft creation/cancellation.
        require(type(selection) is dict and 0<len(selection)<=MAX_POLICIES
                and all(key in PRESETS for key in selection.values()),"KEYPOINT_PRESET_SELECTION_REQUIRED")
        checkpoint()
        from .source_local import register
        source=register(studio,session,authority,identifier,confirmed=True)
        lease=authority.lease(session,source.task_id)
        authority.change_lease(session,source.task_id,lease["revision"],"claim")
    claims,content=_candidate(studio,session,authority,identifier,expected,selection,coverage,transform_operations)
    checkpoint()
    destination.parent.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix=".bootstrap-",dir=destination.parent) as temporary:
        bundle=Path(temporary)/"backup"
        anchor=_backup_authority(authority.root,bundle,owner=session.user_id,offline=True,
            checkpoint=checkpoint,keypoint=False,active_studio=studio)["manifestSha256"]
        def step(phase):
            checkpoint()
            if phase=="BEFORE_PUBLISH":
                require(_candidate(studio,session,authority,identifier,expected,selection,coverage,transform_operations)==(claims,content),
                        "KEYPOINT_BOOTSTRAP_LIVE_CONTEXT_CHANGED")
                before_publish()
        result=persist_keypoint_snapshot(bundle,destination,anchor,owner=session.user_id,
            session=session,identifier=identifier,expected=expected,claims=claims,content=content,checkpoint=step)
    return destination,result["revision"],result["evidenceSha256"]


def reopen_mock_keypoints(authority,session,identifier,legacy_revision):
    from .cv2d_keypoint_managed import latest
    root,_=latest(managed_root(authority,session,identifier))
    with transaction(authority.db) as remote:
        authority.check_member(session,remote)
        current=TaxonomyAuthority.current_row(remote,session.project_id)
        descriptor,_=TaxonomyAuthority._verified(remote,session.project_id,current["sha"])
    number,sha=resolve_keypoint_head(root,session,identifier,legacy_revision=legacy_revision,
                                     expected_taxonomy_sha=descriptor.sha256)
    return root,session,identifier,number,sha
