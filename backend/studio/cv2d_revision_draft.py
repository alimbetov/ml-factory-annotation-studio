"""D1/D2 task drafts using existing Studio revisions and replayable provenance.

Explicit developer integration entry point only. No approval, submission or
policy publication. SARA remains blocked until parent review and lineage contracts are integrated.
"""
import copy
from .db import (workspace_schema_family, set_workspace_schema_family, transaction, utc_now, protect_cv2d_drafts,
                 geometry_intent_schema_statements,verify_geometry_intent_schema,
                 verify_geometry_intent_lifecycle,iste_revision_schema_statements,verify_iste_revision_schema)
from .images import digest, import_image
from .mock_catalog import workspace_for
from .project_taxonomy import TaxonomyAuthority
from .semantic_binding import revision_binding, snapshot_for, image_disposition
from .typed_attributes import read, definitions
from .source_local import resolve, raw_bytes
from .source_groups import group_for
from .training_class_mapping import canonical, json_object, require
from .cv2d_task_policy import (build_evidence_set, verify_evidence_set,
                               build_geometry_intent, verify_geometry_intent,
                               _intent_profile_checks,
                               MAX_POLICIES, MAX_SET_BYTES, MAX_BYTES, PROFILES, POLICY_VERSION)

TABLE="cv2d_revision_drafts"


def _scope(studio,session,authority):
    authority.check_member(session)
    require(studio.workspace==workspace_for(authority.root,session),"CV2D_FOREIGN_WORKSPACE")


def _current_draft(studio,db,session,identifier,expected):
    require(type(expected) is int and expected>0,"CV2D_REVISION_NUMBER")
    scope=studio.project_scope(db)
    require(scope is not None and (scope["project_id"],scope["user_id"])==
            (session.project_id,session.user_id),"CV2D_WORKSPACE_SCOPE")
    asset=studio._asset(db,identifier)
    rev=studio._expect(db,asset,expected)
    require(rev is not None and rev["status"]=="DRAFT","CV2D_CURRENT_DRAFT_REQUIRED")
    from .db import KEYPOINT_SCHEMA_FAMILIES
    fenced_child=(db.execute("PRAGMA user_version").fetchone()[0] in KEYPOINT_SCHEMA_FAMILIES
                  and asset["kind"]=="AUGMENTED_IMAGE" and asset["operation"] in ("HFLIP","VFLIP","ROTATE_90_CW","ROTATE_180","ROTATE_270_CW","CROP"))
    require(fenced_child or (asset["kind"]=="CANONICAL_IMAGE" and asset["parent_revision"] is None and
            asset["operation"] in (None,"PREPARE") and
            asset["source_format"] in ("PNG","JPEG","VIDEO_FRAME")),"CV2D_UNSUPPORTED_SOURCE_LINEAGE")
    return asset,rev


def _saved_fields(db,identifier,rev):
    pinned=revision_binding(db,identifier,rev["revision"])
    require(pinned is not None,"CV2D_CURRENT_TAXONOMY_REQUIRED")
    snap=snapshot_for(db,pinned)
    objects=json_object(b'{"objects":'+rev["objects_json"].encode("utf-8")+b'}')["objects"]
    labels=json_object(b'{"labels":'+pinned["material_json"].encode("utf-8")+b'}')["labels"]
    attributes=read(db,identifier,rev["revision"],required_record=bool(definitions(snap)))
    # The existing reader checks presence. Strict parsing also rejects
    # duplicate keys and nonfinite constants in persisted attribute JSON.
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='revision_attributes'").fetchone():
        row=db.execute("SELECT payload FROM revision_attributes WHERE asset_id=? AND revision=?",
                       (identifier,rev["revision"])).fetchone()
        if row is not None:
            attributes=json_object(row["payload"].encode("utf-8"))
    return pinned,objects,labels,attributes,image_disposition(db,identifier,rev["revision"],objects)


def _context(studio,db,session,authority,identifier,expected,descriptor,taxonomy,*,historical_parent=False):
    asset,rev=_current_draft(studio,db,session,identifier,expected)
    source=resolve(db,asset,session) if asset["parent_id"] is None and asset["source_format"]!="VIDEO_FRAME" else None
    if asset["kind"]=="AUGMENTED_IMAGE":
        remote=None;group=None;provenance=None
    elif source is not None:
        require(source is not None,"CV2D_REGISTERED_LOCAL_SOURCE_REQUIRED")
        remote=authority._source(session,source["source_id"],source["version"])
        original=raw_bytes(authority,session,remote)
        require(original==asset["source_blob"] and digest(original)==asset["source_sha"]==
                remote.sha256,"CV2D_SOURCE_BYTES_MISMATCH")
        decoded=import_image(original)
        require(decoded["sourceFormat"]==asset["source_format"],"CV2D_SOURCE_FORMAT_MISMATCH")
        require(digest(asset["canonical_blob"])==asset["canonical_sha"]==
                decoded["canonicalSha256"] and asset["canonical_blob"]==decoded["canonical"]
                and (asset["width"],asset["height"])==(decoded["width"],decoded["height"]),
                "CV2D_CANONICAL_BYTES_MISMATCH")
        group=group_for(authority,session,remote)
        provenance=canonical({"schemaVersion":"CV2D_LOCAL_ROOT_PROVENANCE_1",
            "projectId":session.project_id,"userId":session.user_id,
            "imageId":identifier,"sourceId":remote.id,"sourceVersion":remote.version,
            "sourceOrigin":"LOCAL_IMAGE","sourceSha256":remote.sha256,
            "imageSha256":asset["canonical_sha"],"groupId":group})
    else:
        from .cv2d_source_provenance import collect_extended
        remote,source=collect_extended(db,asset,session,authority)
        group=source["groupId"]
        provenance=canonical(source)
    pinned,objects,labels,attributes,disposition=_saved_fields(db,identifier,rev)
    require((pinned["project_id"],pinned["taxonomy_id"],pinned["version"],pinned["sha"])==
            (descriptor.project_id,descriptor.taxonomy_id,descriptor.version,descriptor.sha256),
            "CV2D_CURRENT_TAXONOMY_REQUIRED")
    cached=db.execute("""SELECT payload FROM project_taxonomy_snapshots
        WHERE project_id=? AND taxonomy_id=? AND version=?""",
        (descriptor.project_id,descriptor.taxonomy_id,descriptor.version)).fetchone()
    require(cached is not None and cached[0]==taxonomy,"CV2D_TAXONOMY_BYTES_MISMATCH")
    revision={"projectId":session.project_id,"userId":session.user_id,"imageId":identifier,
        "annotationRevision":expected,"imageSha256":asset["canonical_sha"],
        "taxonomySha256":descriptor.sha256,"width":asset["width"],"height":asset["height"],
        "materialCategoryIds":labels,"objects":objects,"attributes":attributes,
        "imageDisposition":disposition,
        "sourceSha256":None if remote is None else remote.sha256,"groupId":group,
        "provenanceSha256":None if provenance is None else digest(provenance),
        "saraProvenanceSha256":None}
    if asset["kind"]=="AUGMENTED_IMAGE":
        from .cv2d_keypoint_augmentation import local_context
        _,provenance=local_context(db,asset,session,authority,revision,current=not historical_parent)
    return asset,revision,provenance


def _policy_bundle(claims,*,keypoint_candidate=False):
    require(isinstance(claims,list) and 1<=len(claims)<=MAX_POLICIES,"CV2D_POLICY_COUNT")
    policies={}
    frozen_claims=[]
    size=0
    for claim in claims:
        require(isinstance(claim,(tuple,list)) and len(claim)==3,"CV2D_POLICY_CLAIM")
        raw,sha,facts=claim
        require(isinstance(raw,bytes) and isinstance(sha,str) and sha==digest(raw)
                and sha not in policies,"CV2D_POLICY_IDENTITY")
        size+=len(raw)
        require(size<=MAX_SET_BYTES,"CV2D_POLICY_BUNDLE_SIZE")
        policies[sha]=json_object(raw)
        require(canonical(policies[sha])==raw,"CV2D_POLICY_CANONICAL")
        if not keypoint_candidate:
            # Reject new profile/version before legacy context collection can
            # register source grouping or other authority-side facts.
            require(policies[sha].get("taskProfile") in PROFILES,"CV2D_UNKNOWN_PROFILE")
            require(policies[sha].get("schemaVersion")==POLICY_VERSION,"CV2D_POLICY_SEMANTIC_MISMATCH")
        facts_raw=canonical(facts)
        size+=len(facts_raw)
        require(size<=MAX_SET_BYTES,"CV2D_DRAFT_CLAIMS_SIZE")
        frozen_claims.append((raw,sha,json_object(facts_raw)))
    bundle=canonical(policies)
    require(len(bundle)<=MAX_SET_BYTES,"CV2D_POLICY_BUNDLE_SIZE")
    return bundle,frozen_claims


def _ensure_table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS cv2d_revision_drafts (
        asset_id TEXT NOT NULL, revision INTEGER NOT NULL,
        evidence BLOB NOT NULL, evidence_sha TEXT NOT NULL,
        policies BLOB NOT NULL, policies_sha TEXT NOT NULL,
        provenance BLOB NOT NULL, provenance_sha TEXT NOT NULL,
        created_at TEXT NOT NULL,
        PRIMARY KEY(asset_id,revision),
        FOREIGN KEY(asset_id,revision) REFERENCES annotation_revisions(asset_id,revision))""")
    protect_cv2d_drafts(db)


def _insert_task_evidence(db,identifier,number,raw,bundle,provenance):
    _ensure_table(db)
    db.execute("INSERT INTO cv2d_revision_drafts VALUES (?,?,?,?,?,?,?,?,?)",
        (identifier,number,raw,digest(raw),bundle,digest(bundle),
         provenance,digest(provenance),utc_now()))


def save_task_draft(studio,session,authority,identifier,expected,claims,*,checkpoint=None,before_commit=lambda:None):
    """Append a new DRAFT revision and immutable evidence atomically.

    Policies are user-proposed exact bytes, NOT approved project policy.
    Existing save/approval/outbox paths do not admit this as new wire format.
    """
    _scope(studio,session,authority)
    bundle,frozen_claims=_policy_bundle(claims)
    descriptor,taxonomy=TaxonomyAuthority(authority).current(session)
    with transaction(studio.db_path,write=True) as db:
        require(workspace_schema_family(db)==7,"GEOMETRY_INTENT_VERSIONED_SAVE_REQUIRED")
        asset,old=_current_draft(studio,db,session,identifier,expected)
        _,objects,_,attributes,disposition=_saved_fields(db,identifier,old)
        # Re-read actual inserted bytes; only one source decode. All failures
        # roll back the append because it is not yet committed.
        studio._insert_revision(db,identifier,expected+1,"DRAFT",objects,
            "local-annotator",disposition=disposition,attributes=attributes)
        _,revision,provenance=_context(studio,db,session,authority,identifier,expected+1,descriptor,taxonomy)
        raw,results=build_evidence_set(descriptor,taxonomy,revision,frozen_claims,checkpoint=checkpoint)
        _ensure_table(db)
        _scope(studio,session,authority)
        require(TaxonomyAuthority(authority).current(session)==(descriptor,taxonomy),
                "CV2D_TAXONOMY_CHANGED_DURING_DRAFT")
        before_commit()
        _scope(studio,session,authority)
        require(TaxonomyAuthority(authority).current(session)==(descriptor,taxonomy),
                "CV2D_TAXONOMY_CHANGED_DURING_DRAFT")
        _insert_task_evidence(db,identifier,expected+1,raw,bundle,provenance)
        return {"asset":studio._current(db,asset),"evidenceSha256":digest(raw),
                "results":results,"policyAuthority":"UNAPPROVED_DRAFT",
                "reviewVerified":False,"trainingEligible":False}


def _task_evidence_row(db,identifier,number,provenance):
    """Shared bounded persisted-evidence boundary; caller owns the snapshot."""
    require(db.in_transaction,"CV2D_DRAFT_TRANSACTION_REQUIRED")
    require(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(TABLE,)).fetchone()
            is not None,"CV2D_DRAFT_EVIDENCE_MISSING")
    # SQLite evaluates descriptors without transferring arbitrary payloads to
    # Python. A second SELECT is safe in the same read/write transaction.
    info=db.execute("""SELECT typeof(policies),length(policies),
                              typeof(evidence),length(evidence),
                              typeof(provenance),length(provenance)
                       FROM cv2d_revision_drafts WHERE asset_id=? AND revision=?""",
                    (identifier,number)).fetchone()
    require(info is not None,"CV2D_DRAFT_EVIDENCE_MISSING")
    require(info[0]=="blob" and 0<info[1]<=MAX_SET_BYTES
            and info[2]=="blob" and 0<info[3]<=MAX_SET_BYTES,"CV2D_DRAFT_SIZE")
    require(isinstance(provenance,bytes) and bool(provenance)
            and info[4]=="blob" and info[5]==len(provenance),"CV2D_DRAFT_CONTEXT_MISMATCH")
    row=db.execute("SELECT * FROM cv2d_revision_drafts WHERE asset_id=? AND revision=?",
                   (identifier,number)).fetchone()
    require(digest(row["policies"])==row["policies_sha"]
            and digest(row["evidence"])==row["evidence_sha"]
            and digest(row["provenance"])==row["provenance_sha"]
            and row["provenance"]==provenance,"CV2D_DRAFT_CONTEXT_MISMATCH")
    return row


def read_current_task_draft(studio,session,authority,identifier,expected):
    """Rebuild current draft from stored bytes; stale revision is rejected."""
    _scope(studio,session,authority)
    descriptor,taxonomy=TaxonomyAuthority(authority).current(session)
    with transaction(studio.db_path) as db:
        asset,revision,provenance=_context(studio,db,session,authority,identifier,expected,descriptor,taxonomy)
        row=_task_evidence_row(db,identifier,expected,provenance)
        policies=json_object(row["policies"])
        require(canonical(policies)==row["policies"],"CV2D_POLICY_CANONICAL")
        pins={sha:canonical(value) for sha,value in policies.items()}
        results=verify_evidence_set(row["evidence"],row["evidence_sha"],descriptor,taxonomy,revision,pins)
        value={"asset":studio._current(db,asset),"evidenceSha256":row["evidence_sha"],
               "results":results,"policyAuthority":"UNAPPROVED_DRAFT",
               "reviewVerified":False,"trainingEligible":False}
    # A coherent snapshot is not proof that a revision remains current.
    _scope(studio,session,authority)
    require(TaxonomyAuthority(authority).current(session)==(descriptor,taxonomy),
            "CV2D_TAXONOMY_CHANGED_DURING_DRAFT")
    with transaction(studio.db_path) as db:
        _current_draft(studio,db,session,identifier,expected)
    return value

def iste_empty_observations(snapshot,attributes):
    """Legacy geometry operations may create an optional observation schema's
    initial territory, but never transport, infer, or discard observed values."""
    from .typed_attributes import OBSERVATION_STATES,EMPTY
    return (attributes==EMPTY and all(d["scope"]=="INSTANCE" and not d["required"]
        and d["type"]=="ENUM" and set(d["constraints"]["options"])==set(OBSERVATION_STATES)
        and d.get("augmentationPolicy","REVIEW")=="REVIEW" for d in definitions(snapshot)))


def joint_iste_anchor(number,chain_sha,base_task_sha,intent_sha):
    """The same-revision operation binds the preceding task, avoiding a hash cycle."""
    return {"schemaVersion":"CV2D_KEYPOINT_ISTE_JOINT_1","revision":number,
            "isteEvidenceSha256":chain_sha,"baseTaskEvidenceSha256":base_task_sha,
            "geometryIntentSha256":intent_sha}


def _keypoint_iste_ancestor(db,identifier,number,descriptor,taxonomy,revision,provenance,
                            pins,intent,*,successor_evidence=None):
    """Replay the operation at or preceding the selected point revision.

    A joint revision pins its own chain and the preceding task digest.
    A point-only successor pins that same operation without changing geometry.
    Historical reads resolve their own predecessor, not the current head.
    """
    if workspace_schema_family(db)!=9:
        return None
    latest=db.execute("""SELECT revision,payload_sha FROM iste_revision_evidence
        WHERE asset_id=? AND revision<=? ORDER BY revision DESC LIMIT 1""",(identifier,number)).fetchone()
    if latest is None:
        return None
    require(latest["revision"]<=number,"KEYPOINT_ISTE_ANCESTOR_CURRENT")
    number=latest["revision"]
    _verify_iste_revision_rows(db,identifier=identifier)
    saved=db.execute("SELECT * FROM annotation_revisions WHERE asset_id=? AND revision=?",
                     (identifier,number)).fetchone()
    require(saved is not None and saved["status"]=="DRAFT","KEYPOINT_ISTE_ANCESTOR_REVISION")
    pinned,objects,labels,attributes,disposition=_saved_fields(db,identifier,saved)
    require(pinned["sha"]==descriptor.sha256 and
            canonical([objects,labels,disposition])==
            canonical([revision["objects"],revision["materialCategoryIds"],revision["imageDisposition"]]),"KEYPOINT_ISTE_GEOMETRY_CHANGED")
    prior_revision=dict(revision,annotationRevision=number,attributes=attributes)
    prior_task=_task_evidence_row(db,identifier,number,provenance)
    prior_intent=_intent_payload_row(db,identifier,number)
    from .cv2d_keypoint_policy import PROFILE, verify_keypoint_evidence_set
    historical_policies=json_object(prior_task["policies"])
    mixed=any(v.get("taskProfile")==PROFILE for v in historical_policies.values())
    legacy_policies={sha:v for sha,v in historical_policies.items() if v.get("taskProfile")!=PROFILE}
    require(canonical(legacy_policies)==canonical({sha:json_object(raw) for sha,raw in pins.items()}),
            "KEYPOINT_ISTE_POLICY_CHANGED")
    prior_proof=verify_geometry_intent(prior_intent["payload"],prior_intent["payload_sha"],
                                      descriptor,taxonomy,prior_revision,pins)
    require(intent is not None and prior_proof["objects"]==json_object(intent[0])["objects"],
            "KEYPOINT_ISTE_INTENT_CHANGED")
    if mixed:
        base_task=_task_evidence_row(db,identifier,number-1,provenance)
        anchor=joint_iste_anchor(number,latest["payload_sha"],base_task["evidence_sha"],prior_intent["payload_sha"])
        verify_keypoint_evidence_set(prior_task["evidence"],prior_task["evidence_sha"],descriptor,taxonomy,
            prior_revision,{k:canonical(v) for k,v in historical_policies.items()},
            geometry_intent=(prior_intent["payload"],prior_intent["payload_sha"]),iste_ancestor=anchor)
    else:
        verify_evidence_set(prior_task["evidence"],prior_task["evidence_sha"],descriptor,taxonomy,prior_revision,pins)
        anchor={"revision":number,"isteEvidenceSha256":latest["payload_sha"],
                "taskEvidenceSha256":prior_task["evidence_sha"],"geometryIntentSha256":prior_intent["payload_sha"]}
    if canonical(attributes)!=canonical(revision["attributes"]):
        from .typed_attributes import check_observation_transition
        require(successor_evidence is not None and (mixed or iste_empty_observations(json_object(taxonomy),attributes)),
                "KEYPOINT_ISTE_ATTRIBUTES")
        rows=json_object(successor_evidence)["landmarkContent"]["instances"]
        check_observation_transition(json_object(taxonomy),labels,objects,attributes,revision["attributes"],
                                     {row["instanceId"] for row in rows})
    if successor_evidence is not None:
        old_entries=json_object(prior_task["evidence"])["entries"]
        new_entries=json_object(successor_evidence)["entries"]
        require(all(sha in new_entries and
                    canonical(old_entries[sha]["evidence"]["facts"])==
                    canonical(new_entries[sha]["evidence"]["facts"]) for sha in pins),
                "KEYPOINT_ISTE_FACTS_CHANGED")
    return anchor


def _keypoint_intent_context(db,session,authority,identifier,number,descriptor,taxonomy,
                             revision,provenance,claims):
    """Derive immutable legacy claims from the actual current revision.

    Never let a point caller replace or silently omit the existing facts.
    All region proof is explicit; point-only carry does not synthesize
    operation-chain or segmentation semantics.
    """
    from .db import has_geometry_intent
    from .cv2d_policy_authority import verify_pins
    from .cv2d_keypoint_policy import PROFILE, INTENT_CARRY_PROFILES, _region_mode
    if not has_geometry_intent(db,identifier):
        return claims,None,{},{},None
    verify_geometry_intent_lifecycle(db,identifier)
    row=_task_evidence_row(db,identifier,number,provenance)
    with transaction(authority.db) as remote:
        authority.check_member(session,remote)
        pins=verify_pins(remote,session.project_id,descriptor.sha256,row["policies"],current=True)
    verify_evidence_set(row["evidence"],row["evidence_sha"],descriptor,taxonomy,revision,pins)
    require(all(json_object(raw)["taskProfile"] in INTENT_CARRY_PROFILES
                for raw in pins.values()),"KEYPOINT_INTENT_ASSET_CARRY_PENDING")
    intent=_intent_payload_row(db,identifier,number)
    pair=(intent["payload"],intent["payload_sha"])
    verified=verify_geometry_intent(*pair,descriptor,taxonomy,revision,pins)
    hints={key:{"intent":entry["intent"],"sourceTool":entry["sourceTool"]}
           for key,entry in verified["objects"].items()}
    role=_region_mode(verified,pins)
    ancestor=_keypoint_iste_ancestor(db,identifier,number,descriptor,taxonomy,revision,provenance,pins,pair)
    require(ancestor is None or role=="TRUE_SEGMENTATION","KEYPOINT_ISTE_ANCESTOR")
    entries=json_object(row["evidence"])["entries"]
    carried={sha:(raw,sha,entries[sha]["evidence"]["facts"]) for sha,raw in pins.items()}
    for raw,sha,facts in claims:
        if json_object(raw).get("taskProfile")!=PROFILE:
            require(sha in carried and carried[sha][0]==raw
                    and canonical(carried[sha][2])==canonical(facts),"KEYPOINT_LEGACY_CLAIM_REPLACEMENT")
        else:
            require(sha not in carried,"KEYPOINT_DUPLICATE_POLICY")
            carried[sha]=(raw,sha,facts)
    _,frozen=_policy_bundle(list(carried.values()),keypoint_candidate=True)
    return frozen,pair,hints,pins,ancestor


def prepare_keypoint_task_draft(studio,session,authority,identifier,expected,claims,content):
    """Read-only R9 draft candidate bound to the actual current Studio revision.

    The new policy is not published, and the evidence is not stored until the
    new workspace/authority version fence and relevant consumers are ready.
    No caller-supplied role, taxonomy, revision content or region bbox is
    considered an authority decision. Existing source and grouping readers
    execute under the read-only scope, including nested DB connections.
    """
    from .db import preview_readonly_scope
    from .cv2d_keypoint_policy import build_keypoint_evidence_set
    from .cv2d_policy_authority import verify_pins
    bundle,frozen_claims=_policy_bundle(claims,keypoint_candidate=True)

    def current(legacy_pins=None):
        with transaction(authority.db) as db:
            authority.check_member(session,db)
            active=TaxonomyAuthority.current_row(db,session.project_id)
            if legacy_pins:
                verify_pins(db,session.project_id,active["sha"],
                            canonical({sha:json_object(raw) for sha,raw in legacy_pins.items()}),current=True)
            return TaxonomyAuthority._verified(db,session.project_id,active["sha"])

    with preview_readonly_scope():
        _scope(studio,session,authority)
        descriptor,taxonomy=current()
        with transaction(studio.db_path) as db:
            _,revision,provenance=_context(studio,db,session,authority,identifier,expected,descriptor,taxonomy)
            merged,intent,_,legacy_pins,ancestor=_keypoint_intent_context(db,session,authority,identifier,expected,
                descriptor,taxonomy,revision,provenance,frozen_claims)
            bundle,merged=_policy_bundle(merged,keypoint_candidate=True)
            raw,results=build_keypoint_evidence_set(descriptor,taxonomy,revision,merged,content,
                                                  geometry_intent=intent,iste_ancestor=ancestor)
        _scope(studio,session,authority)
        require(current(legacy_pins)==(descriptor,taxonomy),"CV2D_TAXONOMY_CHANGED_DURING_DRAFT")
        with transaction(studio.db_path) as db:
            _current_draft(studio,db,session,identifier,expected)
    return {"evidence":raw,"evidenceSha256":digest(raw),"policies":bundle,
            "results":results,"policyAuthority":"UNAPPROVED_DRAFT",
            "reviewVerified":False,"trainingEligible":False}


# Revision-bound Geometry Intent storage. The same transaction kernel is
# used by the explicit versioned runtime save and disposable-copy fixtures.
def _intent_candidate_boundary(db, *, write=False):
    require(workspace_schema_family(db) in (8,9),
            "GEOMETRY_INTENT_CANDIDATE_REQUIRES_V8")
    if write:
        require(db.in_transaction and db.execute("PRAGMA foreign_keys").fetchone()[0]==1,
                "GEOMETRY_INTENT_TRANSACTION_REQUIRED")


def _ensure_intent_candidate_table(db):
    """Only an already fenced candidate v8 transaction may create this table."""
    _intent_candidate_boundary(db,write=True)
    for sql in geometry_intent_schema_statements().values():
        db.execute(sql)
    verify_geometry_intent_schema(db)


def _migrate_intent_candidate_copy(db,*,checkpoint=lambda:None):
    """Upgrade v7 in the caller's fenced write transaction.

    The caller owns the workspace/copy and final commit. Never backfill
    legacy intent; older runtimes with a version fence must refuse v8.
    """
    require(db.in_transaction and db.execute("PRAGMA foreign_keys").fetchone()[0]==1,
            "GEOMETRY_INTENT_TRANSACTION_REQUIRED")
    require(workspace_schema_family(db)==7,
            "GEOMETRY_INTENT_MIGRATION_REQUIRES_V7")
    require(db.execute("SELECT 1 FROM sqlite_master WHERE name='geometry_intent_evidence'").fetchone()
            is None,"GEOMETRY_INTENT_MIGRATION_UNEXPECTED_TABLE")
    require(db.execute("PRAGMA integrity_check").fetchone()[0]=="ok" and
            db.execute("PRAGMA foreign_key_check").fetchone() is None,
            "GEOMETRY_INTENT_MIGRATION_INTEGRITY")
    db.execute("SAVEPOINT geometry_intent_migration")
    try:
        checkpoint()
        set_workspace_schema_family(db,8)
        _ensure_intent_candidate_table(db)
        checkpoint()
        require(db.execute("PRAGMA foreign_key_check").fetchone() is None,
                "GEOMETRY_INTENT_MIGRATION_INTEGRITY")
        db.execute("RELEASE geometry_intent_migration")
    except BaseException:
        db.execute("ROLLBACK TO geometry_intent_migration")
        db.execute("RELEASE geometry_intent_migration")
        raise


def _intent_candidate_context(studio,db,session,authority,identifier,number,*,current=True):
    """Verify the exact current draft with current or historical authority pins.

    Historical verification does not grant current policy approval or permit
    a superseded annotation revision to be read as the current draft.
    """
    from .cv2d_policy_authority import verify_pins
    require(db.in_transaction,"GEOMETRY_INTENT_READ_SNAPSHOT_REQUIRED")
    _scope(studio,session,authority)
    if current:
        descriptor,taxonomy=TaxonomyAuthority(authority).current(session)
    else:
        _current_draft(studio,db,session,identifier,number)
        pinned=revision_binding(db,identifier,number)
        require(pinned is not None,"CV2D_CURRENT_TAXONOMY_REQUIRED")
        descriptor,taxonomy=TaxonomyAuthority(authority).historical(session,pinned["sha"])
    _,revision,provenance=_context(studio,db,session,authority,identifier,number,descriptor,taxonomy)
    row=_task_evidence_row(db,identifier,number,provenance)
    with transaction(authority.db) as remote:
        authority.check_member(session,remote)
        pins=verify_pins(remote,session.project_id,descriptor.sha256,row["policies"],current=current)
    verify_evidence_set(row["evidence"],row["evidence_sha"],descriptor,taxonomy,revision,pins)
    return descriptor,taxonomy,revision,pins


def _write_intent_candidate(studio,db,session,authority,identifier,number,claims):
    """Stage immutable intent in the caller's revision/evidence transaction.

    This does not begin, commit or migrate a workspace. The caller must roll
    back the whole transaction on failure; v7 cannot enter this boundary.
    """
    _intent_candidate_boundary(db,write=True)
    descriptor,taxonomy,revision,pins=_intent_candidate_context(
        studio,db,session,authority,identifier,number)
    raw=build_geometry_intent(descriptor,taxonomy,revision,pins,claims)
    _ensure_intent_candidate_table(db)
    db.execute("INSERT INTO geometry_intent_evidence VALUES (?,?,?,?)",
               (identifier,number,raw,digest(raw)))
    return digest(raw)


def _intent_payload_row(db,identifier,number):
    require(db.in_transaction,"GEOMETRY_INTENT_READ_SNAPSHOT_REQUIRED")
    require(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='geometry_intent_evidence'").fetchone()
            is not None,"GEOMETRY_INTENT_EVIDENCE_MISSING")
    info=db.execute("""SELECT typeof(payload),length(payload) FROM geometry_intent_evidence
        WHERE asset_id=? AND revision=?""",(identifier,number)).fetchone()
    require(info is not None,"GEOMETRY_INTENT_EVIDENCE_MISSING")
    require(info[0]=="blob" and 0<info[1]<=MAX_BYTES,"GEOMETRY_INTENT_SIZE")
    row=db.execute("""SELECT payload,payload_sha FROM geometry_intent_evidence
        WHERE asset_id=? AND revision=?""",(identifier,number)).fetchone()
    return row


def _read_intent_candidate(studio,db,session,authority,identifier,number,*,current=True):
    """Read one coherent SQLite snapshot without committing the caller's work.

    current=False is integrity-only verification of the still-current DRAFT
    against historical authority bytes. It is NOT admission, a history query
    for superseded revisions, or offline recovery without an authority.
    """
    require(type(current) is bool,"GEOMETRY_INTENT_CURRENT_FLAG")
    _intent_candidate_boundary(db)
    own_snapshot=not db.in_transaction
    if own_snapshot:
        db.execute("BEGIN")
    try:
        # Recheck inside the snapshot, including for existing transactions.
        _intent_candidate_boundary(db)
        descriptor,taxonomy,revision,pins=_intent_candidate_context(
            studio,db,session,authority,identifier,number,current=current)
        row=_intent_payload_row(db,identifier,number)
        value=verify_geometry_intent(row["payload"],row["payload_sha"],
                                     descriptor,taxonomy,revision,pins)
        # Currentness is a separate check, not part of immutable record bytes.
        # There is no distributed transaction across workspace and authority.
        from .cv2d_policy_authority import verify_pins
        _scope(studio,session,authority)
        bundle=canonical({sha:json_object(raw) for sha,raw in pins.items()})
        with transaction(authority.db) as remote:
            authority.check_member(session,remote)
            require(TaxonomyAuthority._verified(remote,session.project_id,descriptor.sha256)==
                    (descriptor,taxonomy),"CV2D_TAXONOMY_BYTES_MISMATCH")
            if current:
                require(TaxonomyAuthority.current_row(remote,session.project_id)["sha"]==descriptor.sha256,
                        "CV2D_TAXONOMY_CHANGED_DURING_DRAFT")
            verify_pins(remote,session.project_id,descriptor.sha256,bundle,current=current)
    finally:
        if own_snapshot:
            db.rollback()
    if own_snapshot:
        # A coherent read snapshot can become stale during verification.
        # Recheck against a fresh local snapshot; never commit a caller-owned
        # transaction. The consuming runtime still needs a use-time guard.
        db.execute("BEGIN")
        try:
            _intent_candidate_boundary(db)
            _current_draft(studio,db,session,identifier,number)
            latest=_intent_payload_row(db,identifier,number)
            require(latest["payload"]==row["payload"] and
                    latest["payload_sha"]==row["payload_sha"],
                    "GEOMETRY_INTENT_READ_SUPERSEDED")
        finally:
            db.rollback()
    return value


def _save_geometry_intent_candidate(studio,db,session,authority,identifier,expected,
                                    objects,task_claims,intent_claims,*,
                                    mask_operation=None,checkpoint=None,before_commit=lambda:None,
                                    mutation=None,taxonomy_cache=None,iste_pending=None,iste_policy_sha=None,iste_chain=None):
    """Candidate integration on an already fenced v8 transaction.

    One canonical DRAFT plus existing mask/task evidence and intent. The
    savepoint prevents a caller that handles an exception from committing a
    partial append. The caller still owns the outer transaction and migration.
    Not exposed to the active v7 application or wire/admission paths.
    """
    _intent_candidate_boundary(db,write=True)
    _scope(studio,session,authority)
    bundle,frozen_claims=_policy_bundle(task_claims)
    descriptor,taxonomy=TaxonomyAuthority(authority).current(session)
    # Snapshot input before any publication. Canonicalization rejects NaN and
    # duplicate/unknown structure is checked by the existing intent builder.
    frozen_intent=json_object(canonical(intent_claims))
    frozen_objects=copy.deepcopy(objects)
    frozen_mask=copy.deepcopy(mask_operation)
    frozen_iste=copy.deepcopy(iste_pending)
    # Chain input is immutable canonical bytes + expected digest, not a UI object.
    if iste_chain is not None:
        require(isinstance(iste_chain,tuple) and len(iste_chain)==2
                and isinstance(iste_chain[0],bytes) and isinstance(iste_chain[1],str)
                and mutation is None and frozen_mask is None and frozen_iste is None
                and iste_policy_sha is not None,"ISTE_CHAIN_SAVE_CONTEXT")
    version=workspace_schema_family(db)
    if version==9:
        verify_iste_revision_schema(db)
        if db.execute("SELECT 1 FROM iste_revision_evidence WHERE asset_id=? LIMIT 1",(identifier,)).fetchone():
            require(iste_chain is not None,"ISTE_CHAIN_VERSIONED_SAVE_REQUIRED")
            _verify_iste_revision_rows(db,identifier=identifier,checkpoint=checkpoint or (lambda:None))
    if frozen_iste is not None:
        require(mutation is None and frozen_mask is None and iste_policy_sha is not None,
                "ISTE_AI_SAVE_CONTEXT")
    db.execute("SAVEPOINT geometry_intent_candidate_save")
    try:
        _current_draft(studio,db,session,identifier,expected)
        verify_geometry_intent_lifecycle(db,identifier)
        if checkpoint is not None:checkpoint()
        if mutation is None:
            accepted_ai=None
            if iste_chain is not None:
                from .segmentation import ImageIdentity
                source,previous=_current_draft(studio,db,session,identifier,expected)
                require(digest(source["canonical_blob"])==source["canonical_sha"],"ISTE_CHAIN_IMAGE")
                before=json_object(b'{"objects":'+previous["objects_json"].encode("utf-8")+b'}')["objects"]
                prior=_read_intent_candidate(studio,db,session,authority,identifier,expected,current=False)
                prior_claims={key:{"intent":v["intent"],"sourceTool":v["sourceTool"]}
                              for key,v in prior["objects"].items()}
                policy=json_object(frozen_claims[0][0])
                codes={row["category_code"] for row in policy["classes"]}
                categories={row["categoryId"]:row["name"] for row in json_object(taxonomy)["categories"]
                            if row["code"] in codes}
                identity=ImageIdentity(identifier,source["canonical_sha"],expected,source["width"],source["height"])
                raw_chain,chain_sha=iste_chain
                require(0<len(raw_chain)<=ISTE_CHAIN_MAX_BYTES and digest(raw_chain)==chain_sha,"ISTE_CHAIN_CHECKSUM")
                chain_value=json_object(raw_chain)
                # Conservative local candidate scope: existing derived materials
                # may retain instance associations, so do not change identities
                # until their reference lifecycle has been qualified.
                if any(isinstance(entry,dict) and (entry.get("kind") in ("MERGE","SPLIT")
                       or (entry.get("kind")=="MANUAL" and isinstance(entry.get("evidence"),dict)
                           and entry["evidence"].get("tool")=="DELETE"))
                       for entry in chain_value.get("operations",[])):
                    require(not db.execute("SELECT 1 FROM assets WHERE parent_id=? LIMIT 1",(identifier,)).fetchone(),
                            "ISTE_IDENTITY_DEPENDENT_MATERIAL")
                protected=chain_value.get("protectedIds")
                require(isinstance(protected,list) and all(isinstance(i,str) for i in protected),
                        "ISTE_CHAIN_PROTECTION")
                verify_iste_operation_chain(raw_chain,chain_sha,identity,descriptor.sha256,iste_policy_sha,
                    categories,before,prior_claims,set(protected),frozen_objects,frozen_intent,
                    checkpoint=checkpoint or (lambda:None))
            if frozen_iste is not None:
                from .ai_provenance import replay_iste,iste_intent_claims
                from .segmentation import ImageIdentity
                source,previous=_current_draft(studio,db,session,identifier,expected)
                require(digest(source["canonical_blob"])==source["canonical_sha"],"ISTE_AI_IMAGE")
                before=json_object(b'{"objects":'+previous["objects_json"].encode("utf-8")+b'}')["objects"]
                prior=_read_intent_candidate(studio,db,session,authority,identifier,expected,current=False)
                prior_claims={key:{"intent":v["intent"],"sourceTool":v["sourceTool"]}
                              for key,v in prior["objects"].items()}
                policy=json_object(frozen_claims[0][0])
                codes={row["category_code"] for row in policy["classes"]}
                categories={row["categoryId"]:row["name"] for row in json_object(taxonomy)["categories"]
                            if row["code"] in codes}
                identity=ImageIdentity(identifier,source["canonical_sha"],expected,source["width"],source["height"])
                proposal,prompts=replay_iste(frozen_iste,before,frozen_objects,identity,categories,
                        prior_claims,iste_policy_sha,checkpoint=checkpoint or (lambda:None))
                require(frozen_intent==iste_intent_claims(before,frozen_objects,prior_claims,proposal,prompts),
                        "ISTE_AI_INTENT_MISMATCH")
                accepted_ai=(proposal,prompts)
            asset=studio._save_draft_in_transaction(db,identifier,expected,frozen_objects,
                                                   mask_operation=frozen_mask,intent_write=True,iste_chain_write=iste_chain is not None)
            if accepted_ai is not None:
                from .ai_provenance import record
                proposal,prompts=accepted_ai
                accepted=next(o for o in asset["objects"] if o["id"]==proposal.proposal_id)
                require(canonical({"objects":asset["objects"]})==canonical({"objects":frozen_objects}),
                        "ISTE_AI_PUBLISHED_GEOMETRY")
                record(db,proposal,asset["revision"],accepted,prompts,iste=frozen_iste)
        else:
            # Existing operation-specific validators remain the sole geometry
            # and semantic mutation authority. Derive unchanged-object claims
            # from the verified prior record, never from caller guesses.
            require(frozen_objects is None and not frozen_intent and frozen_mask is None,
                    "GEOMETRY_INTENT_MUTATION_INPUT")
            prior=_read_intent_candidate(studio,db,session,authority,identifier,expected,current=False)
            frozen_intent={key:{"intent":value["intent"],"sourceTool":value["sourceTool"]}
                           for key,value in prior["objects"].items()}
            kind,payload=mutation
            if kind in ("CLASSIFICATION","REBIND"):
                from .semantic_binding import _classify_material_in_transaction,_rebind_material_in_transaction
                require(taxonomy_cache is not None and taxonomy_cache.studio is studio
                        and taxonomy_cache.authority is authority and taxonomy_cache.session==session,
                        "GEOMETRY_INTENT_TAXONOMY_CACHE_SCOPE")
                if kind=="CLASSIFICATION":
                    asset=_classify_material_in_transaction(studio,db,taxonomy_cache,identifier,expected,
                                                           payload,intent_write=True)
                else:
                    labels,mapping=payload
                    previous_objects={o["id"]:o for o in studio._current(db,studio._asset(db,identifier))["objects"]}
                    asset=_rebind_material_in_transaction(studio,db,taxonomy_cache,descriptor,identifier,expected,
                                                          labels,mapping,intent_write=True)
                    # A changed canonical object/class must not inherit a claim.
                    frozen_intent={o["id"]:frozen_intent[o["id"]] if previous_objects.get(o["id"])==o
                                   else {"intent":"UNKNOWN","sourceTool":"UNKNOWN"} for o in asset["objects"]}
            elif kind=="ATTRIBUTES":
                asset=studio._set_semantic_attributes_in_transaction(db,identifier,expected,
                                                                    copy.deepcopy(payload),intent_write=True)
            elif kind=="NEGATIVE":
                require(payload is None,"GEOMETRY_INTENT_MUTATION_INPUT")
                asset=studio._mark_negative_in_transaction(db,identifier,expected,intent_write=True)
            elif kind=="AI":
                proposal,prompts,roi,source=payload
                require((proposal.image.asset_id,proposal.image.revision)==(identifier,expected),
                        "GEOMETRY_INTENT_AI_CONTEXT")
                require(prompts is not None,"GEOMETRY_INTENT_AI_PROMPTS_REQUIRED")
                asset=studio._accept_proposal_in_transaction(db,proposal,prompts=prompts,
                        roi=roi,prompt_source=source,intent_write=True)
                # Source is observed in the actual accepted prompt context.
                # Multiple prompt types have no single source unless contour
                # provenance exists; retain UNKNOWN instead of inventing it.
                if source is not None:tool="AI_CONTOUR"
                elif prompts.box is not None and not prompts.points:tool="AI_BOX"
                elif prompts.box is None and prompts.points and all(p[2]==1 for p in prompts.points):tool="AI_POS"
                elif prompts.box is None and prompts.points and all(p[2]==0 for p in prompts.points):tool="AI_NEG"
                else:tool="UNKNOWN"
                frozen_intent[proposal.proposal_id]={"intent":"REGION_CONTOUR" if tool!="UNKNOWN" else "UNKNOWN",
                                                      "sourceTool":tool}
            else:
                raise ValueError("GEOMETRY_INTENT_MUTATION_KIND")
        number=asset["revision"]
        require(number==expected+1,"GEOMETRY_INTENT_REVISION_APPEND_REQUIRED")
        ai_rows=lambda:tuple(tuple(row) for row in db.execute(
            "SELECT proposal_id,evidence_json,evidence_sha FROM ai_acceptance_events WHERE asset_id=? AND revision=? ORDER BY proposal_id",
            (identifier,number)))
        ai_record=ai_rows()
        require(len(ai_record)==(1 if frozen_iste is not None or (mutation is not None and mutation[0]=="AI") else 0),
                "GEOMETRY_INTENT_AI_EVIDENCE_MISMATCH")
        _,revision,provenance=_context(studio,db,session,authority,identifier,number,
                                       descriptor,taxonomy)
        raw,results=build_evidence_set(descriptor,taxonomy,revision,frozen_claims,
                                       checkpoint=checkpoint)
        _insert_task_evidence(db,identifier,number,raw,bundle,provenance)
        intent_sha=_write_intent_candidate(studio,db,session,authority,identifier,number,frozen_intent)
        if iste_chain is not None:
            if version==8:
                for sql in iste_revision_schema_statements().values():db.execute(sql)
                set_workspace_schema_family(db,9)
            db.execute("INSERT INTO iste_revision_evidence VALUES (?,?,?,?)",
                       (identifier,number,*iste_chain))
        # Capture the exact published operation sidecar, if present.
        mask_row=db.execute("SELECT evidence_json,evidence_sha FROM mask_operation_events WHERE asset_id=? AND revision=?",
                            (identifier,number)).fetchone()
        mask_record=tuple(mask_row) if mask_row is not None else None
        require((mask_record is not None)==(frozen_mask is not None),
                "GEOMETRY_INTENT_MASK_EVIDENCE_MISMATCH")
        if checkpoint is not None:checkpoint()
        before_commit()
        _scope(studio,session,authority)
        require(TaxonomyAuthority(authority).current(session)==(descriptor,taxonomy),
                "CV2D_TAXONOMY_CHANGED_DURING_DRAFT")
        # Recheck current pins at the candidate publication boundary. Separate
        # SQLite authority cannot guarantee a distributed atomic commit.
        from .cv2d_policy_authority import verify_pins
        with transaction(authority.db) as remote:
            authority.check_member(session,remote)
            require(TaxonomyAuthority.current_row(remote,session.project_id)["sha"]==descriptor.sha256,
                    "CV2D_TAXONOMY_CHANGED_DURING_DRAFT")
            pins=verify_pins(remote,session.project_id,descriptor.sha256,bundle,current=True)
        # A trusted publication callback is not a second mutation owner.
        # Reject a superseded revision or a changed version fence before
        # releasing the caller-owned savepoint.
        _intent_candidate_boundary(db,write=True)
        _,final_revision,final_provenance=_context(studio,db,session,authority,identifier,number,
                                                   descriptor,taxonomy)
        require(canonical(final_revision)==canonical(revision) and final_provenance==provenance,
                "GEOMETRY_INTENT_PUBLICATION_REVISION_MISMATCH")
        final_task=_task_evidence_row(db,identifier,number,final_provenance)
        require(final_task["evidence"]==raw and final_task["policies"]==bundle,
                "GEOMETRY_INTENT_PUBLICATION_TASK_MISMATCH")
        final_intent=_intent_payload_row(db,identifier,number)
        require(final_intent["payload_sha"]==intent_sha and digest(final_intent["payload"])==intent_sha,
                "GEOMETRY_INTENT_PUBLICATION_INTENT_MISMATCH")
        final_mask=db.execute("SELECT evidence_json,evidence_sha FROM mask_operation_events WHERE asset_id=? AND revision=?",
                              (identifier,number)).fetchone()
        require((tuple(final_mask) if final_mask is not None else None)==mask_record,
                "GEOMETRY_INTENT_MASK_EVIDENCE_MISMATCH")
        require(ai_rows()==ai_record,"GEOMETRY_INTENT_AI_EVIDENCE_MISMATCH")
        if frozen_iste is not None:
            from .ai_provenance import _verify_iste_record,encoded
            event=json_object(ai_record[0][1].encode("utf-8"))
            require(event.get("iste")==frozen_iste
                    and event.get("schemaVersion")=="LOCAL_AI_ACCEPTANCE_ISTE_1"
                    and event["acceptedRevision"]==number
                    and digest(encoded(event))==ai_record[0][2],"ISTE_AI_PUBLICATION_EVIDENCE")
            original=db.execute("SELECT objects_json FROM annotation_revisions WHERE asset_id=? AND revision=?",
                                (identifier,number)).fetchone()
            _verify_iste_record(db,event,original,checkpoint=checkpoint or (lambda:None))
        verify_geometry_intent_schema(db)
        verify_geometry_intent_lifecycle(db,identifier)
        if iste_chain is not None:
            require(workspace_schema_family(db)==9,"ISTE_CHAIN_VERSION_FENCE")
            verify_iste_revision_schema(db)
            stored=db.execute("SELECT payload,payload_sha FROM iste_revision_evidence WHERE asset_id=? AND revision=?",
                              (identifier,number)).fetchone()
            require(stored is not None and tuple(stored)==iste_chain,"ISTE_CHAIN_PUBLICATION_MISMATCH")
            _verify_iste_revision_rows(db,identifier=identifier,checkpoint=checkpoint or (lambda:None))
        intent_checks=_intent_profile_checks(pins,frozen_intent)
        db.execute("RELEASE geometry_intent_candidate_save")
    except BaseException:
        db.execute("ROLLBACK TO geometry_intent_candidate_save")
        db.execute("RELEASE geometry_intent_candidate_save")
        raise
    return {"asset":asset,"evidenceSha256":digest(raw),"geometryIntentSha256":intent_sha,
            "results":results,"intentProfileChecks":intent_checks,
            "reviewVerified":False,"trainingEligible":False,
            **({"isteEvidenceSha256":iste_chain[1]} if iste_chain is not None else {})}


def runtime_geometry_state(studio,session,authority,identifier,expected,*,include_presence=False):
    """Return (version, verified historical claims) for one current revision.

    Historical claims are not current policy approval. Legacy rows have no
    inferred origin; absence is allowed only before an asset enters v8 intent.
    """
    with transaction(studio.db_path) as db:
        version=workspace_schema_family(db)
        asset=studio._asset(db,identifier)
        studio._expect(db,asset,expected)
        if version==7:
            return (version,{},False) if include_presence else (version,{})
        _scope(studio,session,authority)
        verify_geometry_intent_lifecycle(db,identifier)
        if version==9:
            _verify_iste_revision_rows(db,identifier=identifier)
        row=db.execute("SELECT 1 FROM geometry_intent_evidence WHERE asset_id=? AND revision=?",
                       (identifier,expected)).fetchone()
        if row is None:
            require(not db.execute("SELECT 1 FROM geometry_intent_evidence WHERE asset_id=? LIMIT 1",
                                   (identifier,)).fetchone(),"GEOMETRY_INTENT_EVIDENCE_MISSING")
            return (version,{},False) if include_presence else (version,{})
        value=_read_intent_candidate(studio,db,session,authority,identifier,expected,current=False)
        claims={key:{"intent":entry["intent"],"sourceTool":entry["sourceTool"]}
                for key,entry in value["objects"].items()}
    with transaction(studio.db_path) as db:
        _current_draft(studio,db,session,identifier,expected)
        verify_geometry_intent_lifecycle(db,identifier)
    return (version,claims,True) if include_presence else (version,claims)


def save_runtime_geometry_draft(studio,session,authority,identifier,expected,
                                objects,task_claims,intent_claims,*,migrate=False,
                                mask_operation=None,checkpoint=None,before_commit=lambda:None,
                                iste_policy_sha=None,iste_pending=None,iste_chain=None):
    """Actual workspace writer: migration and first revision commit together."""
    _scope(studio,session,authority)
    require(studio.lock.is_locked,"GEOMETRY_INTENT_WORKSPACE_LOCK_REQUIRED")
    require(type(migrate) is bool,"GEOMETRY_INTENT_MIGRATION_FLAG")
    require((iste_pending is None and iste_chain is None) or iste_policy_sha is not None,"ISTE_AI_SAVE_POLICY")
    with transaction(studio.db_path,write=True) as db:
        source,_=_current_draft(studio,db,session,identifier,expected)
        version=workspace_schema_family(db)
        if iste_policy_sha is not None:
            from .cv2d_policy_authority import list_current
            from .cv2d_geometry import iste_validate_draft
            require(version in (8,9) and not migrate and mask_operation is None,
                    "ISTE_SAVE_CONTEXT")
            _,task_claims=_policy_bundle(task_claims)
            require(len(task_claims)==1 and task_claims[0][1]==iste_policy_sha,
                    "ISTE_SAVE_POLICY")
            objects=copy.deepcopy(objects)
            policy=json_object(task_claims[0][0])
            def check_policy():
                require((iste_policy_sha,policy) in list_current(authority,session)
                        and policy.get("taskProfile")=="SEMANTIC_SEGMENTATION"
                        and policy.get("semanticPolicy")=="UNION_REJECT_IGNORE_V1",
                        "ISTE_SAVE_POLICY")
            check_policy()
            descriptor,taxonomy=TaxonomyAuthority(authority).current(session)
            pinned=revision_binding(db,identifier,expected)
            require(pinned is not None and pinned["sha"]==descriptor.sha256==policy["taxonomySha256"],
                    "ISTE_SAVE_TAXONOMY")
            snapshot=json_object(taxonomy)
            require(iste_empty_observations(snapshot,read(db,identifier,expected,required_record=bool(definitions(snapshot)))),
                    "ISTE_SAVE_ATTRIBUTES")
            codes={row["category_code"] for row in policy["classes"]}
            categories={row["categoryId"]:row["name"] for row in snapshot["categories"]
                        if row["code"] in codes}
            require(bool(categories),"ISTE_SAVE_SCOPE")
            iste_validate_draft(objects,source["width"],source["height"],categories,
                                checkpoint=checkpoint or (lambda:None))
            publish=before_commit
            def before_commit():
                check_policy()
                publish()
        if version==7:
            require(migrate,"GEOMETRY_INTENT_EXPLICIT_MIGRATION_REQUIRED")
            _migrate_intent_candidate_copy(db,checkpoint=checkpoint or (lambda:None))
        elif migrate:
            raise ValueError("GEOMETRY_INTENT_SCHEMA_CHANGED")
        return _save_geometry_intent_candidate(studio,db,session,authority,identifier,expected,
            objects,task_claims,intent_claims,mask_operation=mask_operation,
            checkpoint=checkpoint,before_commit=before_commit,iste_pending=iste_pending,
            iste_policy_sha=iste_policy_sha,iste_chain=iste_chain)


def save_runtime_semantic_draft(studio,session,authority,identifier,expected,task_claims,
                                *,mutation,checkpoint=None,before_commit=lambda:None,taxonomy_cache=None):
    """Versioned existing semantic mutation, one outer commit."""
    _scope(studio,session,authority)
    require(studio.lock.is_locked,"GEOMETRY_INTENT_WORKSPACE_LOCK_REQUIRED")
    frozen=copy.deepcopy(mutation)
    with transaction(studio.db_path,write=True) as db:
        _intent_candidate_boundary(db,write=True)
        return _save_geometry_intent_candidate(studio,db,session,authority,identifier,expected,
            None,task_claims,{},mutation=frozen,checkpoint=checkpoint,before_commit=before_commit,
            taxonomy_cache=taxonomy_cache)

# Development-only serializable revision evidence candidate. Do not publish
# these bytes in an existing sidecar until the reader/writer fence is agreed.
ISTE_CHAIN_VERSION="ISTE_OPERATION_CHAIN_CANDIDATE_1"
ISTE_JOINT_CHAIN_VERSION="ISTE_OPERATION_CHAIN_KEYPOINT_JOINT_2"
ISTE_CHAIN_MAX_BYTES=16*1024*1024
ISTE_CHAIN_MAX_OPERATIONS=50


def build_iste_operation_chain(identity,taxonomy_sha,policy_sha,categories,base_objects,base_claims,
                               protected,operations,*,checkpoint=lambda:None,joint=False):
    """Replay explicit AI/identity operations in order; no database side effects.

    The caller supplies trusted material/policy/taxonomy context and a fixed
    protected-ID set. Changes of authority or protections require a new draft.
    Every event is checked against the preceding replay result, not snapshots
    supplied by the caller. Derived identities with changed geometry remain
    UNKNOWN until the lineage/intent policy is approved. No human approval,
    training admission, historical ID allocation or durable publication.
    """
    from .ai_provenance import rebuild_iste,iste_intent_claims
    from .cv2d_geometry import iste_validate_draft,iste_replay_identity,iste_identity_claims,iste_replay_spatial,iste_replay_manual
    from .cv2d_task_policy import GEOMETRY_INTENT_KINDS,GEOMETRY_ORIGIN_TOOLS
    def sha(value):
        return isinstance(value,str) and len(value)==64 and all(c in "0123456789abcdef" for c in value)
    require(sha(identity.sha256) and sha(taxonomy_sha) and sha(policy_sha)
            and type(identity.revision) is int and identity.revision>0
            and isinstance(identity.asset_id,str) and bool(identity.asset_id),
            "ISTE_CHAIN_CONTEXT")
    require(isinstance(operations,list) and 1<=len(operations)<=ISTE_CHAIN_MAX_OPERATIONS,
            "ISTE_CHAIN_COUNT")
    require(len(canonical(operations))<=ISTE_CHAIN_MAX_BYTES,"ISTE_CHAIN_SIZE")
    iste_validate_draft(base_objects,identity.width,identity.height,categories,checkpoint=checkpoint)
    seen={o["id"] for o in base_objects}
    require(isinstance(base_claims,dict) and set(base_claims)==seen
            and all(isinstance(v,dict) and set(v)=={"intent","sourceTool"}
                    and v["intent"] in GEOMETRY_INTENT_KINDS
                    and v["sourceTool"] in GEOMETRY_ORIGIN_TOOLS
                    and (v["intent"]=="UNKNOWN" or v["sourceTool"]!="UNKNOWN")
                    for v in base_claims.values()),"ISTE_CHAIN_INTENT")
    require(isinstance(protected,(set,frozenset)) and protected<=seen,"ISTE_CHAIN_PROTECTION")
    current=copy.deepcopy(base_objects);claims=copy.deepcopy(base_claims)
    entries=[]
    for index,operation in enumerate(operations,1):
        checkpoint()
        require(isinstance(operation,dict) and set(operation)=={"kind","evidence"}
                and isinstance(operation["evidence"],dict),"ISTE_CHAIN_OPERATION")
        kind=operation["kind"];evidence=operation["evidence"]
        if joint:
            require(kind=="MANUAL" and evidence.get("tool") in ("POLYGON_EDIT","REGION_CORRECTION"),
                    "KEYPOINT_ISTE_MANUAL_REQUIRED")
        before=current;before_claims=claims
        require(evidence.get("protectedIds")==sorted(protected),"ISTE_CHAIN_PROTECTION")
        if kind=="AI":
            proposal,prompts,current=rebuild_iste(evidence,before,identity,categories,
                                               before_claims,policy_sha,checkpoint=checkpoint)
            require(proposal.proposal_id not in seen,"ISTE_CHAIN_ID_REUSE")
            claims=iste_intent_claims(before,current,before_claims,proposal,prompts)
        elif kind in ("MERGE","SPLIT"):
            require(evidence.get("operation")==kind.lower(),"ISTE_CHAIN_OPERATION")
            current=iste_replay_identity(before,identity.width,identity.height,categories,
                                       before_claims,protected,evidence,checkpoint=checkpoint)
            claims=iste_identity_claims(before,current,before_claims)
        elif kind in ("SHARED","SHARED_GENERAL","EXPAND","SHRINK","GAP","FILL"):
            require(evidence.get("operation")==kind.lower(),"ISTE_CHAIN_OPERATION")
            current=iste_replay_spatial(before,identity.width,identity.height,categories,before_claims,
                                        protected,evidence,checkpoint=checkpoint)
            claims=copy.deepcopy(before_claims)
        elif kind=="MANUAL":
            current,claims=iste_replay_manual(before,identity.width,identity.height,categories,before_claims,
                                             protected,evidence,checkpoint=checkpoint,joint=joint)
        else:raise ValueError("ISTE_CHAIN_OPERATION")
        old_ids={o["id"] for o in before};new_ids={o["id"] for o in current}
        created=new_ids-old_ids
        require(not created.intersection(seen),"ISTE_CHAIN_ID_REUSE")
        seen.update(created)
        require(canonical(before)!=canonical(current),"ISTE_CHAIN_NO_OP")
        entries.append({"sequence":index,"kind":kind,"evidence":copy.deepcopy(evidence),
                        "beforeObjectsSha256":digest(canonical(before)),
                        "afterObjectsSha256":digest(canonical(current)),
                        "beforeIntentSha256":digest(canonical(before_claims)),
                        "afterIntentSha256":digest(canonical(claims))})
    value={"schemaVersion":ISTE_JOINT_CHAIN_VERSION if joint else ISTE_CHAIN_VERSION,"assetId":identity.asset_id,
           "canonicalSha256":identity.sha256,"baseRevision":identity.revision,
           "size":[identity.height,identity.width],"taxonomySha256":taxonomy_sha,
           "policySha256":policy_sha,"protectedIds":sorted(protected),
           "baseObjectsSha256":digest(canonical(base_objects)),
           "baseIntentSha256":digest(canonical(base_claims)),
           "operations":entries,"finalObjectsSha256":digest(canonical(current)),
           "finalIntentSha256":digest(canonical(claims))}
    raw=canonical(value)
    require(len(raw)<=ISTE_CHAIN_MAX_BYTES,"ISTE_CHAIN_SIZE")
    return raw,digest(raw),current,claims


def verify_iste_operation_chain(raw,expected_sha,identity,taxonomy_sha,policy_sha,categories,
                                base_objects,base_claims,protected,final_objects,final_claims,
                                *,checkpoint=lambda:None):
    """Exact canonical roundtrip with independently provided expected digest/context."""
    require(isinstance(raw,bytes) and 0<len(raw)<=ISTE_CHAIN_MAX_BYTES,"ISTE_CHAIN_SIZE")
    require(digest(raw)==expected_sha,"ISTE_CHAIN_CHECKSUM")
    value=json_object(raw)
    require(value.get("schemaVersion") in (ISTE_CHAIN_VERSION,ISTE_JOINT_CHAIN_VERSION),"ISTE_CHAIN_VERSION")
    entries=value.get("operations")
    require(isinstance(entries,list) and 1<=len(entries)<=ISTE_CHAIN_MAX_OPERATIONS,
            "ISTE_CHAIN_COUNT")
    try:
        operations=[{"kind":e["kind"],"evidence":e["evidence"]} for e in entries]
    except (KeyError,TypeError) as exc:
        raise ValueError("ISTE_CHAIN_OPERATION") from exc
    expected,_,objects,claims=build_iste_operation_chain(identity,taxonomy_sha,policy_sha,
        categories,base_objects,base_claims,protected,operations,checkpoint=checkpoint,
        joint=value["schemaVersion"]==ISTE_JOINT_CHAIN_VERSION)
    require(raw==expected,"ISTE_CHAIN_REPLAY_MISMATCH")
    require(canonical(objects)==canonical(final_objects) and canonical(claims)==canonical(final_claims),
            "ISTE_CHAIN_FINAL_MISMATCH")
    return objects,claims

def _verify_iste_revision_rows(db,*,identifier=None,checkpoint=lambda:None):
    """Historical local replay. Caller owns the snapshot and backup trust anchor."""
    from .segmentation import ImageIdentity
    import sqlite3
    require(workspace_schema_family(db)==9,"ISTE_CHAIN_VERSION_FENCE")
    verify_iste_revision_schema(db)
    old_factory=db.row_factory
    db.row_factory=sqlite3.Row
    try:
        scope="" if identifier is None else " WHERE asset_id=?"
        params=() if identifier is None else (identifier,)
        for row in db.execute("SELECT asset_id,revision,length(payload),typeof(payload),payload_sha FROM iste_revision_evidence"+scope+" ORDER BY asset_id,revision",params):
            checkpoint()
            aid,number,size,storage,sha=tuple(row)
            require(type(number) is int and number>1 and storage=="blob" and 0<size<=ISTE_CHAIN_MAX_BYTES,
                    "ISTE_CHAIN_DESCRIPTOR")
            raw=db.execute("SELECT payload FROM iste_revision_evidence WHERE asset_id=? AND revision=?",(aid,number)).fetchone()[0]
            require(digest(raw)==sha,"ISTE_CHAIN_CHECKSUM")
            value=json_object(raw)
            source=db.execute("SELECT canonical_sha,width,height FROM assets WHERE id=?",(aid,)).fetchone()
            require(source is not None,"ISTE_CHAIN_IMAGE")
            identity=ImageIdentity(aid,source["canonical_sha"],number-1,source["width"],source["height"])
            pins=[revision_binding(db,aid,n) for n in (number-1,number)]
            require(all(p is not None for p in pins) and pins[0]["sha"]==pins[1]["sha"],
                    "ISTE_CHAIN_TAXONOMY")
            snapshot=snapshot_for(db,pins[1])
            task=db.execute("""SELECT policies,policies_sha FROM cv2d_revision_drafts
                WHERE asset_id=? AND revision=? AND typeof(policies)='blob' AND length(policies) BETWEEN 1 AND ?""",
                            (aid,number,MAX_SET_BYTES)).fetchone()
            require(task is not None and digest(task["policies"])==task["policies_sha"],"ISTE_CHAIN_POLICY")
            policies=json_object(task["policies"]);policy_sha=value.get("policySha256")
            from .cv2d_keypoint_policy import PROFILE
            mixed=any(v.get("taskProfile")==PROFILE for v in policies.values())
            require(value.get("schemaVersion")== (ISTE_JOINT_CHAIN_VERSION if mixed else ISTE_CHAIN_VERSION),
                    "ISTE_CHAIN_VERSION")
            if mixed:
                require(db.execute("PRAGMA user_version").fetchone()[0]==15,"ISTE_CHAIN_POLICY")
                def mixed_task(n):
                    return db.execute("""SELECT policies,evidence,evidence_sha FROM cv2d_revision_drafts
                        WHERE asset_id=? AND revision=? AND typeof(policies)='blob' AND length(policies) BETWEEN 1 AND ?
                        AND typeof(evidence)='blob' AND length(evidence) BETWEEN 1 AND ?""",
                        (aid,n,MAX_SET_BYTES,MAX_SET_BYTES)).fetchone()
                prior_task=mixed_task(number-1)
                task=mixed_task(number)
                require(task is not None and prior_task is not None and prior_task["policies"]==task["policies"]
                        and digest(task["evidence"])==task["evidence_sha"]
                        and digest(prior_task["evidence"])==prior_task["evidence_sha"],"ISTE_CHAIN_POLICY")
                policies={k:v for k,v in policies.items() if v.get("taskProfile")!=PROFILE}
            else:
                for n in (number-1,number):
                    require(iste_empty_observations(snapshot,read(db,aid,n,required_record=bool(definitions(snapshot)))),
                            "ISTE_CHAIN_ATTRIBUTES")
            require(len(policies)==1 and policy_sha in policies,"ISTE_CHAIN_POLICY")
            policy=policies[policy_sha]
            require(digest(canonical(policy))==policy_sha and policy.get("taskProfile")=="SEMANTIC_SEGMENTATION"
                    and policy.get("semanticPolicy")=="UNION_REJECT_IGNORE_V1"
                    and policy.get("taxonomySha256")==pins[1]["sha"],"ISTE_CHAIN_POLICY")
            codes={r["category_code"] for r in policy["classes"]}
            categories={r["categoryId"]:r["name"] for r in snapshot["categories"] if r["code"] in codes}
            def state(n):
                saved=db.execute("SELECT objects_json,status FROM annotation_revisions WHERE asset_id=? AND revision=?",(aid,n)).fetchone()
                require(saved is not None and saved["status"]=="DRAFT","ISTE_CHAIN_REVISION")
                objects=json_object(b'{"objects":'+saved["objects_json"].encode("utf-8")+b'}')["objects"]
                intent=_intent_payload_row(db,aid,n) if db.in_transaction else db.execute(
                    "SELECT payload,payload_sha FROM geometry_intent_evidence WHERE asset_id=? AND revision=?",(aid,n)).fetchone()
                require(intent is not None and isinstance(intent["payload"],bytes)
                        and 0<len(intent["payload"])<=MAX_BYTES and digest(intent["payload"])==intent["payload_sha"],
                        "ISTE_CHAIN_INTENT_CHECKSUM")
                payload=json_object(intent["payload"])
                entries=payload["objects"]
                require(canonical(payload)==intent["payload"] and payload["annotationRevision"]==n
                        and payload["imageId"]==aid and payload["imageSha256"]==identity.sha256
                        and payload["taxonomySha256"]==pins[1]["sha"]
                        and set(entries)=={o["id"] for o in objects}
                        and all(entries[o["id"]]["canonicalObjectSha256"]==digest(canonical(o)) for o in objects),
                        "ISTE_CHAIN_INTENT_CONTEXT")
                return objects,{k:{"intent":v["intent"],"sourceTool":v["sourceTool"]} for k,v in entries.items()}
            before,prior=state(number-1);after,final=state(number)
            protected=value.get("protectedIds")
            require(isinstance(protected,list) and all(isinstance(i,str) for i in protected),"ISTE_CHAIN_PROTECTION")
            verify_iste_operation_chain(raw,sha,identity,pins[1]["sha"],policy_sha,categories,before,prior,
                                        set(protected),after,final,checkpoint=checkpoint)
            if mixed:
                from .typed_attributes import check_observation_transition
                from .cv2d_keypoint_storage import _region_delta
                point_task=json_object(task["evidence"])
                prior_point=json_object(prior_task["evidence"])
                ids={r["instanceId"] for r in prior_point["landmarkContent"]["instances"]}
                require(ids=={r["instanceId"] for r in point_task["landmarkContent"]["instances"]},
                        "KEYPOINT_ISTE_IDENTITY")
                require(bool(_region_delta(before,after,ids,identity.width,identity.height)),
                        "KEYPOINT_ISTE_GEOMETRY_CHANGED")
                require(all(e["kind"]=="MANUAL" and e["evidence"]["tool"] in ("POLYGON_EDIT","REGION_CORRECTION")
                            and e["evidence"]["candidate"]["id"] in ids for e in value["operations"]),
                        "KEYPOINT_ISTE_MANUAL_REQUIRED")
                require(all(canonical(prior_point["entries"][k]["evidence"]["facts"])==
                            canonical(point_task["entries"][k]["evidence"]["facts"]) for k in prior_point["entries"]),
                        "KEYPOINT_ISTE_FACTS_CHANGED")
                prev=db.execute("SELECT * FROM annotation_revisions WHERE asset_id=? AND revision=?",
                                (aid,number-1)).fetchone()
                curr=db.execute("SELECT * FROM annotation_revisions WHERE asset_id=? AND revision=?",
                                (aid,number)).fetchone()
                _,_,old_labels,old_attrs,old_disposition=_saved_fields(db,aid,prev)
                _,_,new_labels,new_attrs,new_disposition=_saved_fields(db,aid,curr)
                require(old_labels==new_labels and old_disposition==new_disposition,"KEYPOINT_ISTE_CONTEXT")
                check_observation_transition(snapshot,new_labels,after,old_attrs,new_attrs,ids)
                intent_sha=db.execute("SELECT payload_sha FROM geometry_intent_evidence WHERE asset_id=? AND revision=?",
                                     (aid,number)).fetchone()[0]
                require(point_task.get("isteAncestor")==joint_iste_anchor(number,sha,prior_task["evidence_sha"],intent_sha),
                        "KEYPOINT_ISTE_ANCHOR")
            for table in ("ai_acceptance_events","mask_operation_events"):
                require(not db.execute(f"SELECT 1 FROM {table} WHERE asset_id=? AND revision=?",(aid,number)).fetchone(),
                        "ISTE_CHAIN_DUPLICATE_AUTHORITY")
    finally:db.row_factory=old_factory


def read_runtime_iste_chain(studio,session,authority,identifier,expected):
    """Explicit versioned consumer; no projection into legacy AI events."""
    _scope(studio,session,authority)
    with transaction(studio.db_path) as db:
        _current_draft(studio,db,session,identifier,expected)
        require(workspace_schema_family(db)==9,"ISTE_CHAIN_VERSION_FENCE")
        _verify_iste_revision_rows(db,identifier=identifier)
        row=db.execute("SELECT payload,payload_sha FROM iste_revision_evidence WHERE asset_id=? AND revision=?",
                       (identifier,expected)).fetchone()
        require(row is not None,"ISTE_CHAIN_EVIDENCE_MISSING")
        return bytes(row["payload"]),row["payload_sha"]

