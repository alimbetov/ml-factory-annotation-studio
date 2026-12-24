"""Isolated, first R9 revision storage, not production or in-place migration.

The existing recovery bundle and independent manifest digest are the source.
The staged pair is never published until both version fences and exact evidence
have committed and been reopened. Normal Studio/MockCatalog paths still reject
R9. Every restored scope receives its corresponding sticky fence. Explicit
axis-aligned or contour intent can be carried with exact legacy policy facts.
An ISTE point-only successor references the prior verified operation; it never
claims a new geometry operation.
"""
from pathlib import Path
import tempfile

from .authority_recovery import (
    AUTHORITY, _destination, _directory, _key, _sync_tree, restore_authority,
    _scope_paths, _scope_inventory, _check_cross_scope, _verify_authority_receipts,
)
from .content_store import _publish_no_replace, ContentStore
from .db import (
    keypoint_readonly_scope, migrate_mock_archive_digest, preview_readonly_scope, transaction,
    KEYPOINT_SCHEMA_FAMILIES, workspace_schema_family, verify_geometry_intent_lifecycle, has_geometry_intent,
)
from .cv2d_revision_draft import (
    _context, _current_draft, _saved_fields, _scope, _policy_bundle,
    _insert_task_evidence, _task_evidence_row, _verify_iste_revision_rows,
    _keypoint_intent_context, _intent_payload_row, _keypoint_iste_ancestor,
)
from .cv2d_keypoint_policy import build_keypoint_evidence_set, verify_keypoint_evidence_set, PROFILE
from .cv2d_task_policy import _revision, build_geometry_intent
from .cv2d_policy_authority import verify_pins
from .mock_catalog import MockCatalog, workspace_for
from .project_taxonomy import TaxonomyAuthority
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


def read_keypoint_snapshot(root,session,identifier,expected,expected_evidence_sha):
    """Reopen the fenced pair using exact expected evidence, not legacy UI."""
    root=Path(root).expanduser().resolve()
    _verify_fenced_scopes(root)
    return _read_selected(root,session,identifier,expected,expected_evidence_sha)


def _read_selected(root,session,identifier,expected,expected_evidence_sha):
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
            with transaction(studio.db_path) as db:
                _integrity(db)
                _,revision,provenance=_context(studio,db,session,authority,identifier,expected,descriptor,taxonomy)
                row=_task_evidence_row(db,identifier,expected,provenance)
                require(row["evidence_sha"]==expected_evidence_sha,"KEYPOINT_EXPECTED_EVIDENCE")
                policies=json_object(row["policies"])
                pins={sha:canonical(value) for sha,value in policies.items()}
                intent=None
                ancestor=None
                if has_geometry_intent(db,identifier):
                    stored=_intent_payload_row(db,identifier,expected)
                    intent=(stored["payload"],stored["payload_sha"])
                    legacy={sha:value for sha,value in policies.items() if value.get("taskProfile")!=PROFILE}
                    with transaction(authority.db) as remote:
                        authority.check_member(session,remote)
                        legacy_pins=verify_pins(remote,session.project_id,descriptor.sha256,canonical(legacy),current=True)
                    ancestor=_keypoint_iste_ancestor(db,identifier,expected-1,descriptor,taxonomy,revision,
                        provenance,legacy_pins,intent,successor_evidence=row["evidence"])
                result=verify_keypoint_evidence_set(row["evidence"],row["evidence_sha"],
                    descriptor,taxonomy,revision,pins,geometry_intent=intent,iste_ancestor=ancestor)
                return {"evidence":row["evidence"],"evidenceSha256":row["evidence_sha"],
                        "results":result,"policyAuthority":"UNAPPROVED_DRAFT",
                        "reviewVerified":False,"trainingEligible":False,
                        **({"geometryIntentSha256":intent[1]} if intent is not None else {}),
                        **({"isteAncestor":ancestor} if ancestor is not None else {})}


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
