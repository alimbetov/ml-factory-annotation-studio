"""Frozen, authority-backed MOCK Keypoints COCO dataset publication."""
from pathlib import Path
import os
import tempfile
import zipfile

from .authority_recovery import _destination, _directory, _sync_tree
from .content_store import ContentStore, _publish_no_replace
from .cv2d_dataset_contract import SPLITS, validate_snapshot_inventory
from .cv2d_keypoint_augmentation import VERSIONS as DERIVED, _parent_intent
from .cv2d_keypoint_publication import _authority_writer, _current_approved_artifact, _fork
from .cv2d_keypoint_recipe import build_keypoint_recipe_candidate
from .cv2d_keypoint_storage import _selected_pair
from .cv2d_submission import _read
from .db import transaction, utc_now
from .mock_catalog import MockSession
from .mock_dataset import MockDatasetRegistry
from .mock_dataset_export import MAX_EXPORT
from .mock_review import REVIEWERS
from .training_class_mapping import canonical, digest, json_object, require


def approved_selections(root, session):
    """List approved receipt references in the current annotator scope.
    Selection is not admission: publication rechecks each complete artifact.
    """
    with _selected_pair(_directory(root), session) as (_, authority, _, _):
        with transaction(authority.db) as db:
            authority.check_member(session, db)
            rows = db.execute("""SELECT r.operation_id,r.receipt,r.archive FROM semantic_mock_receipts r
                JOIN semantic_review_decisions d USING(project,user_id,operation_id)
                WHERE r.project=? AND r.user_id=? AND d.decision='APPROVED'
                AND json_extract(CAST(r.receipt AS TEXT),'$.status')='MOCK_ACCEPTED'
                ORDER BY r.operation_id""", (session.project_id, session.user_id))
            from .cv2d_keypoint_wire import VERSION
            from .cv2d_submission import MAX_SET_BYTES
            from .mock_submission import MAX_PACKAGE
            import io
            candidates = []
            for row in rows:
                raw = row["archive"]
                require(type(raw) is bytes and len(raw) <= MAX_PACKAGE,"KEYPOINT_WIRE_SIZE")
                with zipfile.ZipFile(io.BytesIO(raw)) as package:
                    manifests = [i for i in package.infolist() if i.filename=="manifest.json"]
                    require(len(manifests)==1 and manifests[0].file_size<=MAX_SET_BYTES,"KEYPOINT_WIRE_MANIFEST")
                    if json_object(package.read(manifests[0])).get("schemaVersion")!=VERSION:
                        continue
                candidates.append(json_object(row["receipt"].encode()))
            return candidates


def _collect(root, project, selections, checkpoint, *, resolve_root=None):
    items, records, images, provenance = [], {}, {}, {}
    taxonomy = descriptor = None
    total = retained = 0
    for user, operation, receipt, split in sorted(selections):
        checkpoint()
        session = MockSession(user, project)
        selected_root=resolve_root(user,operation,receipt) if resolve_root else root
        with _current_approved_artifact(selected_root, session, operation, receipt) as (raw, _, image, pin):
            total += len(raw)
            require(total <= MAX_EXPORT, "Dataset export size limit")
            p = _read(raw)
            rev = json_object(p["annotation.json"])
            meta = json_object(p["metadata.json"])
            source = meta["source"]
            derived = source["schemaVersion"] in DERIVED
            with _selected_pair(selected_root, session) as (_, authority, d, tax):
                if derived:
                    require(split == "TRAIN", "SARA_TRAIN_ONLY")
                    from .cv2d_keypoint_publication import _receipt
                    with transaction(authority.db) as db:
                        parent, _ = _receipt(db, session, source["parentOperationId"])
                        origin = json_object(_read(parent["archive"])["metadata.json"])["source"]["sourceOrigin"]
                else:
                    origin = source["sourceOrigin"]
                if taxonomy is None:
                    taxonomy, descriptor = tax, d
                require(taxonomy == tax, "Mixed taxonomy snapshots")
            key = rev["imageId"]
            require(key not in records, "Duplicate canonical image ID")
            item = dict(userId=user, operationId=operation, receiptId=receipt,
                archiveSha256=pin["archiveSha256"], manifestDigest=pin["manifestDigest"],
                imageId=key, imageSha256=pin["imageSha256"], annotationRevision=rev["annotationRevision"],
                sourceId=source["sourceId"], sourceVersion=source["sourceVersion"],
                sourceSha256=rev["sourceSha256"], sourceOrigin=origin, groupId=rev["groupId"],
                split=split, reviewer=pin["reviewer"], reviewedAt=pin["reviewedAt"])
            items.append(item)
            records[key] = dict(revision=rev, evidence=p["task-evidence.json"],
                evidence_sha=pin["evidenceSha256"], pins={k:canonical(v) for k,v in json_object(p["task-policies.json"]).items()},
                policy_sha=pin["policySha256"], geometry_intent=_parent_intent(p), iste_ancestor=pin.get("isteAncestor"))
            images[key] = image
            provenance[key] = canonical(dict(datasetItem=item, submissionMetadata=meta, annotation=rev,
                sourceQC=pin, taskEvidence=json_object(p["task-evidence.json"]),
                taskPolicies=json_object(p["task-policies.json"])))
            retained += len(image) + len(provenance[key]) + sum(len(v) for v in records[key]["pins"].values()) + len(records[key]["evidence"])
            require(retained <= MAX_EXPORT, "Dataset export size limit")
    return items, records, images, provenance, descriptor, taxonomy


def _archive(path, snapshot, raw, candidate, images, provenance, descriptor, taxonomy):
    inventory = {}
    total = metadata_total = 0
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_STORED) as z:
        def member(name, data):
            entry = zipfile.ZipInfo(name, date_time=(1980,1,1,0,0,0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            z.writestr(entry, data)

        def add(name, data, kind, **fields):
            nonlocal total, metadata_total
            require(name not in inventory, "Duplicate export path")
            total += len(data)
            if kind not in ("CANONICAL_IMAGE", "AUGMENTED_IMAGE"):
                metadata_total += len(data)
            require(total <= MAX_EXPORT and metadata_total <= 64*1024**2, "Dataset export size limit")
            inventory[name] = dict(kind=kind, path=name, sizeBytes=len(data), sha256=digest(data), **fields)
            member(name, data)

        items = {i["imageId"]:i for i in snapshot["items"]}
        by_id = {i+1:key for i,key in enumerate(sorted(items))}
        full = {"images":[], "annotations":[], "categories":[]}
        for split in SPLITS:
            coco = json_object(candidate["cocoBytes"][split])
            full["categories"] = coco["categories"]
            for image in coco["images"]:
                key = by_id[image["id"]]
                item = items[key]
                name = f'images/{image["id"]:06d}.png'
                prov = f'provenance/{image["id"]:06d}.json'
                add(prov, provenance[key], "METADATA")
                data = json_object(provenance[key])
                derived = data["submissionMetadata"]["source"]["schemaVersion"] in DERIVED
                fields = dict(imageId=key, imageVersion=1, width=image["width"], height=image["height"],
                    sourceAssetId=item["sourceId"], groupId=item["groupId"], split=split,
                    provenancePath=prov, annotationRevision=item["annotationRevision"])
                if item["sourceOrigin"].endswith("VIDEO"):
                    fields["sourceVideoSha256"] = item["sourceSha256"]
                add(f"{split}/{name}", images[key], "AUGMENTED_IMAGE" if derived else "CANONICAL_IMAGE", **fields)
                image["file_name"] = name
                full["images"].append(dict(image, file_name=f"{split}/{name}"))
            full["annotations"].extend(coco["annotations"])
            add(f"{split}/instances.json", canonical(coco), "COCO")
        add("instances.json", canonical(full), "COCO")
        add("taxonomy.json", taxonomy, "OTHER")
        add("dataset-version.json", raw, "METADATA")
        qc = dict(candidate["manifest"], scope="MOCK_APPROVED_DATASET", mode="MOCK",
            qualification="PREPARATION_ONLY", datasetManifestSha256=digest(raw),
            groupCounts=snapshot["groupCounts"], limitations=["NO_TRAINING_ADMISSION","NO_NEAR_DUPLICATE_QUALIFICATION"])
        # Candidate hashes describe the pre-routing projections, not the ZIP members.
        qc["candidateCocoSha256"] = qc.pop("cocoSha256")
        qc["cocoSha256"] = {s:inventory[f"{s}/instances.json"]["sha256"] for s in SPLITS}
        add("qc-report.json", canonical(qc), "QC_REPORT")
        manifest = dict(schemaVersion="2.0.0", packageId="dataset-"+digest(raw),
            projectId=snapshot["projectId"], packageType="DATASET_EXPORT", createdAt=snapshot["createdAt"],
            taxonomyVersion=descriptor.version,
            files=[dict(assetId=f"payload-{i}", **inventory[key]) for i,key in enumerate(sorted(inventory),1)])
        data = canonical(manifest)
        member("manifest.json", data)
        hashes = {k:v["sha256"] for k,v in inventory.items()}
        hashes["manifest.json"] = digest(data)
        member("checksums.sha256", "".join(f"{hashes[k]}  {k}\n" for k in sorted(hashes)).encode())
    require(path.stat().st_size <= MAX_EXPORT, "Dataset archive size limit")
    with path.open("r+b") as stream:
        os.fsync(stream.fileno())


def _snapshot(project,reviewer,dataset_id,expected_version,items,records,descriptor,taxonomy):
    groups = {i["groupId"]:i["split"] for i in items}
    snapshot = dict(schemaVersion="MOCK_DATASET_SNAPSHOT_1", mode="MOCK", projectId=project,
        datasetId=dataset_id, version=expected_version+1, createdAt=utc_now(), createdBy=reviewer,
        taxonomySha256=descriptor.sha256, splitPolicy="EXPLICIT_PROJECT_SOURCE_SHA256_V1",
        qualification="PREPARATION_ONLY", trainingEligible=False,
        groupCounts={s:sum(v==s for v in groups.values()) for s in SPLITS}, items=items)
    validate_snapshot_inventory(snapshot)
    raw = canonical(snapshot)
    candidate = build_keypoint_recipe_candidate(raw,digest(raw),descriptor,taxonomy,records,
        {r["policy_sha"] for r in records.values()})
    return snapshot,raw,candidate


def _insert_snapshot(db,project,dataset_id,snapshot,raw):
    validate_snapshot_inventory(snapshot)
    require(canonical(snapshot)==raw and snapshot["projectId"]==project and snapshot["datasetId"]==dataset_id,
            "Dataset snapshot mismatch")
    for item in snapshot["items"]:
        for table,column,key in (("mock_dataset_group_splits","group_id",item["groupId"]),
                                 ("mock_dataset_image_splits","image_sha",item["imageSha256"])):
            MockDatasetRegistry._lock_split(db,table,column,project,dataset_id,key,item["split"])
    db.execute("INSERT INTO mock_dataset_versions VALUES (?,?,?,?,?)",
        (project,dataset_id,snapshot["version"],raw,digest(raw)))
    frozen=MockDatasetRegistry._read_snapshot(db,project,dataset_id,snapshot["version"])
    require(frozen["manifest"]==snapshot and frozen["manifestSha256"]==digest(raw),"Dataset snapshot mismatch")


def _freeze_registry(root,project,dataset_id,expected_version,snapshot,raw,*,history=None):
    with _authority_writer(root) as db:
        MockDatasetRegistry._initialize(db)
        previous=db.execute("SELECT COALESCE(MAX(version),0) FROM mock_dataset_versions WHERE project=? AND dataset_id=?",
            (project,dataset_id)).fetchone()[0]
        if history is not None:
            # Imported only from verified previous managed dataset publications.
            # Never silently merge an unrelated legacy registry using the same ID.
            require(previous==0 and len(history)==expected_version,"Dataset registry conflict")
            for i,old in enumerate(history,1):
                require(old["version"]==i,"Dataset version conflict")
                _insert_snapshot(db,project,dataset_id,old,canonical(old))
        else:
            require(previous==expected_version,"Dataset version conflict")
        _insert_snapshot(db,project,dataset_id,snapshot,raw)


def publish_keypoint_dataset(source, destination, *, owner, offline, reviewer, dataset_id,
                             expected_version, selections, checkpoint=lambda:None, before_publish=lambda:None):
    """Freeze registry and publish a ZIP plus its independently verified pair.
    Source is never changed, and partial publication is not visible.
    """
    project = REVIEWERS.get(reviewer)
    require(project is not None, "Independent MOCK reviewer required")
    MockDatasetRegistry._identity(dataset_id)
    require(type(expected_version) is int and expected_version >= 0, "Dataset version conflict")
    require(isinstance(selections,(tuple,list)) and 1 <= len(selections) <= 100, "Invalid dataset size")
    require(all(isinstance(x,(list,tuple)) and len(x)==4 and all(isinstance(v,str) for v in x)
                and x[0]!=reviewer and x[3] in SPLITS for x in selections), "Invalid receipt selection")
    require(len({tuple(x[:3]) for x in selections}) == len(selections), "Duplicate receipt selection")
    source = _directory(source)
    dest = _destination(destination, source)
    with tempfile.TemporaryDirectory(prefix=".keypoint-dataset-", dir=dest.parent) as tmp:
        stage = Path(tmp)/"dataset"
        stage.mkdir()

        def operation(root):
            items, records, images, provenance, descriptor, taxonomy = _collect(root,project,selections,checkpoint)
            snapshot,raw,candidate=_snapshot(project,reviewer,dataset_id,expected_version,items,records,descriptor,taxonomy)
            _freeze_registry(root,project,dataset_id,expected_version,snapshot,raw)
            checkpoint()
            _archive(stage/"dataset.zip",snapshot,raw,candidate,images,provenance,descriptor,taxonomy)
            return {"manifestSha256":digest(raw), "version":expected_version+1, "items":len(items)}

        result = _fork(source,stage/"authority",owner=owner,offline=offline,operation=operation,checkpoint=checkpoint)
        _sync_tree(stage)
        checkpoint()
        before_publish()
        _publish_no_replace(stage,dest)
        ContentStore._sync_directory(dest.parent)
    return dict(result, destination=str(dest), path=str(dest/"dataset.zip"), authority=str(dest/"authority"))
