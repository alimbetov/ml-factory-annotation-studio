"""Restore-time independent local evidence integrity; no inference or OpenCV replay."""
import hashlib
import json


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def object_digest(obj):
    return sha(json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode("utf-8"))


def verify(db,tables,checkpoint):
    for table in ("ai_acceptance_events","mask_operation_events"):
        # v7 predates these additive sidecars. Missing legacy table is not evidence.
        if table not in tables:continue
        ai=table=="ai_acceptance_events"
        extra=",proposal_id" if ai else ""
        for row in db.execute(f"SELECT asset_id,revision,evidence_json,evidence_sha{extra} FROM {table} ORDER BY asset_id,revision"):
            checkpoint()
            asset,revision,raw,expected=row[:4]
            if not isinstance(raw,str) or len(raw)>1_000_000 or sha(raw.encode("utf-8"))!=expected:
                raise ValueError("Restore provenance checksum mismatch: "+table)
            try:
                event=json.loads(raw)
                canonical=db.execute("SELECT canonical_sha FROM assets WHERE id=?",(asset,)).fetchone()
                if (not canonical or event["canonicalSha256"]!=canonical[0] or
                    event["assetId"]!=asset or type(event["inputRevision"]) is not int or
                    event["inputRevision"]!=revision-1 or type(revision)is not int or revision<1):
                    raise ValueError("Restore provenance identity mismatch")
                if ai:
                    if (event["schemaVersion"]!="LOCAL_AI_ACCEPTANCE_1" or event["acceptedRevision"]!=revision
                            or event["proposalId"]!=row[4] or event["humanAccepted"] is not True):
                        raise ValueError("Restore AI provenance identity mismatch")
                    refs=[(revision,event["proposalId"],event["acceptedObjectSha256"])]
                else:
                    if (event["schemaVersion"]!="LOCAL_MASK_OPERATION_1" or event["savedRevision"]!=revision
                            or event["humanConfirmed"] is not True or revision<2 or
                            not isinstance(event["outputs"],list) or not 1<=len(event["outputs"])<=8):
                        raise ValueError("Restore mask provenance identity mismatch")
                    refs=[(revision-1,event["sourceId"],event["sourceObjectSha256"])]
                    refs.extend((revision,o["id"],o["sha256"]) for o in event["outputs"])
                    if len({o["id"] for o in event["outputs"]})!=len(event["outputs"]):
                        raise ValueError("Restore provenance duplicate output")
                for rev,identifier,digest in refs:
                    checkpoint()
                    saved=db.execute("SELECT objects_json FROM annotation_revisions WHERE asset_id=? AND revision=?",(asset,rev)).fetchone()
                    matches=[o for o in json.loads(saved[0]) if o["id"]==identifier] if saved else []
                    if len(matches)!=1 or object_digest(matches[0])!=digest:
                        raise ValueError("Restore provenance geometry mismatch")
            except (KeyError,TypeError,IndexError,AttributeError) as exc:
                raise ValueError("Invalid restore provenance record") from exc

    if "sara_edit_reviews" in tables:
        import sqlite3
        old_factory=db.row_factory
        db.row_factory=sqlite3.Row
        try:
            from .sara_review import local_report,validate_evidence
            for identifier,revision,raw in db.execute("SELECT asset_id,revision,evidence FROM sara_edit_reviews"):
                checkpoint()
                asset=db.execute("SELECT * FROM assets WHERE id=?",(identifier,)).fetchone()
                row=db.execute("SELECT * FROM annotation_revisions WHERE asset_id=? AND revision=?",(identifier,revision)).fetchone()
                if (asset is None or row is None or asset["operation"]!="ROTATE_AFFINE"
                        or row["status"]!="APPROVED" or row["actor"]!="mock-local-reviewer-sara-coverage"
                        or not isinstance(raw,str) or len(raw)>1_000_000):
                    raise ValueError("Restore SARA edit review identity mismatch")
                validate_evidence(local_report(db,asset,revision,json.loads(row["objects_json"])),json.loads(raw))
        finally:
            db.row_factory=old_factory
