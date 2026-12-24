"""Isolated, first R9 revision storage, not production or in-place migration.

The existing recovery bundle and independent manifest digest are the source.
The staged pair is never published until both version fences and exact evidence
have committed and been reopened. Normal Studio/MockCatalog paths still reject
R9. Current write admission is deliberately restricted to one family-7 scope:
intent/ISTE and multi-scope preservation require their own consumer proof.
"""
from pathlib import Path
import tempfile

from .authority_recovery import (
    AUTHORITY, _destination, _directory, _key, _sync_tree, restore_authority,
)
from .content_store import _publish_no_replace, ContentStore
from .db import (
    keypoint_readonly_scope, migrate_mock_archive_digest, preview_readonly_scope, transaction,
    KEYPOINT_SCHEMA_FAMILIES,
)
from .cv2d_revision_draft import (
    _context, _current_draft, _saved_fields, _scope, _policy_bundle,
    _insert_task_evidence, _task_evidence_row,
)
from .cv2d_keypoint_policy import build_keypoint_evidence_set, verify_keypoint_evidence_set
from .cv2d_task_policy import _revision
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


def read_keypoint_snapshot(root,session,identifier,expected,expected_evidence_sha):
    """Reopen the fenced pair using exact expected evidence, not legacy UI."""
    root=Path(root).expanduser().resolve()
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
                result=verify_keypoint_evidence_set(row["evidence"],row["evidence_sha"],
                    descriptor,taxonomy,revision,pins)
                return {"evidence":row["evidence"],"evidenceSha256":row["evidence_sha"],
                        "results":result,"policyAuthority":"UNAPPROVED_DRAFT",
                        "reviewVerified":False,"trainingEligible":False}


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
        require(len(restored["scopes"])==1,"KEYPOINT_MULTI_SCOPE_MIGRATION_PENDING")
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
                require(_version(db) in (7,10),"KEYPOINT_INTENT_ISTE_MIGRATION_PENDING")
                _integrity(db)
                asset,old=_current_draft(studio,db,session,identifier,expected)
                with preview_readonly_scope():
                    _,revision,_=_context(studio,db,session,authority,identifier,expected,descriptor,taxonomy)
                    current_raw,_=build_keypoint_evidence_set(descriptor,taxonomy,revision,frozen,content)
                # Reuse the existing immutable revision writer. No geometry
                # remap, no additional store, no profile or approval mutation.
                _,objects,_,attributes,disposition=_saved_fields(db,identifier,old)
                number=expected+1
                studio._insert_revision(db,identifier,number,"DRAFT",objects,
                    "local-annotator",disposition=disposition,attributes=attributes)
                with preview_readonly_scope():
                    _,revision,provenance=_context(studio,db,session,authority,identifier,number,descriptor,taxonomy)
                    points=json_object(current_raw)["landmarkContent"]
                    points["baseRevisionContentSha256"]=_revision(descriptor,taxonomy,revision)[3]
                    raw,results=build_keypoint_evidence_set(descriptor,taxonomy,revision,frozen,points)
                _insert_task_evidence(db,identifier,number,raw,policy_bundle,provenance)
                migrate_mock_archive_digest(db)
                require(_version(db)==10,"KEYPOINT_LEGACY_ARCHIVE_FENCE")
                workspace_version=WORKSPACE_FENCES[10]
                # Existing legacy readers reject both future physical versions.
                # The capability is written only after the complete typed row.
                db.execute(f"PRAGMA user_version={workspace_version}")
                _integrity(db)
                checkpoint("BEFORE_AUTHORITY_FENCE")
                with transaction(authority.db,write=True) as remote:
                    require(_version(remote)==0,"KEYPOINT_AUTHORITY_VERSION")
                    authority.check_member(session,remote)
                    active=TaxonomyAuthority.current_row(remote,session.project_id)
                    require(TaxonomyAuthority._verified(remote,session.project_id,active["sha"])==
                            (descriptor,taxonomy),"KEYPOINT_TAXONOMY_CHANGED")
                    _integrity(remote)
                    remote.execute(f"PRAGMA user_version={AUTHORITY_FENCE}")
                checkpoint("AFTER_AUTHORITY_FENCE")
            checkpoint("AFTER_WORKSPACE_COMMIT")
        replay=read_keypoint_snapshot(root,session,identifier,number,digest(raw))
        require(replay["evidence"]==raw and replay["results"]==results,"KEYPOINT_CONTEXT_REOPEN")
        checkpoint("REOPENED")
        _sync_tree(root)
        checkpoint("BEFORE_PUBLISH")
        _publish_no_replace(root,dest)
        ContentStore._sync_directory(dest.parent)
        return {"destination":str(dest),"revision":number,"evidenceSha256":digest(raw),
                "workspaceVersion":workspace_version,"authorityVersion":AUTHORITY_FENCE,
                "results":results,"policyAuthority":"UNAPPROVED_DRAFT",
                "reviewVerified":False,"trainingEligible":False}
