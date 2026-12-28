"""Durable two-file MOCK delivery, reviewer-only, frozen dataset version.
Both payloads are retained in one staging row; acceptance is a separate atomic receipt.
No network, no RustFS and no training authorization.
"""
import io
import json
import zipfile
from .db import transaction,utc_now
from .images import digest
from .mock_submission import strict_json,require
from .mock_dataset_export import build,MAX_EXPORT
from .dataset_summary import new_package_id,filenames,summarize
from .storage_budget import sqlite_write_budget

MAX_SUMMARY=4*1024*1024

def validate_pair(archive,summary,project,package_id):
    """Read actual ZIP inventory and recompute summary from COCO and provenance."""
    require(isinstance(archive,bytes) and 0<len(archive)<=MAX_EXPORT and isinstance(summary,bytes) and 0<len(summary)<=MAX_SUMMARY,"Dual file size limit")
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        infos=z.infolist()
        require(len(infos)<=512,"Invalid ZIP inventory")
        manifests=[i for i in infos if i.filename=="manifest.json"]
        require(len(manifests)==1 and manifests[0].file_size<=64*1024**2
                and manifests[0].compress_type==zipfile.ZIP_STORED and not manifests[0].flag_bits&1
                and not manifests[0].is_dir(),"Invalid manifest inventory")
        from .cv2d_dataset_export import VERSION
        if strict_json(z.read(manifests[0])).get("schemaVersion")==VERSION:
            from .cv2d_dataset_reader import read
            return read(z,summary_raw=summary,project=project,package_id=package_id)
        infos=z.infolist();names=[i.filename for i in infos]
        require(len(names)==len(set(names)) and len(names)<=211 and
            all(not i.is_dir() and i.compress_type==zipfile.ZIP_STORED and not i.flag_bits&1 and
                not {"",".",".."}&set(i.filename.split("/")) and "\\" not in i.filename for i in infos) and
            sum(i.file_size for i in infos)<=MAX_EXPORT,"Invalid ZIP inventory")
        require(z.getinfo("dataset-summary.json").file_size<=MAX_SUMMARY and z.read("dataset-summary.json")==summary,"External summary differs from embedded summary")
        def read(name):
            require(z.getinfo(name).file_size<=64*1024*1024,"Oversized metadata")
            return strict_json(z.read(name))
        m=read("manifest.json")
        require(m["schemaVersion"]=="2.0.0" and m["packageType"]=="DATASET_EXPORT" and m["projectId"]==project and m["packageId"]==package_id,"Package identity mismatch")
        inventory={f["path"]:f for f in m["files"]}
        require(len(inventory)==len(m["files"]) and set(inventory)==set(names)-{"manifest.json","checksums.sha256"},"Manifest inventory mismatch")
        import hashlib
        hashes={"manifest.json":digest(z.read("manifest.json"))}
        for path,f in inventory.items():
            with z.open(path) as stream:actual=hashlib.file_digest(stream,"sha256").hexdigest()
            require(actual==f["sha256"] and f["sizeBytes"]==z.getinfo(path).file_size,"Payload checksum mismatch")
            hashes[path]=actual
        require(z.read("checksums.sha256")=="".join(f"{hashes[p]}  {p}\n" for p in sorted(hashes)).encode(),"Checksum inventory mismatch")
        frozen=read("dataset-version.json");tax=read("taxonomy.json");coco=read("instances.json")
        require(frozen["projectId"]==project and frozen["trainingEligible"] is False and frozen["taxonomySha256"]==hashes["taxonomy.json"],"Snapshot identity mismatch")
        image_files={p:f for p,f in inventory.items() if f["kind"] in ("CANONICAL_IMAGE","AUGMENTED_IMAGE")}
        metadata={};provenance_by_image={}
        from PIL import Image
        for path,f in image_files.items():
            with Image.open(io.BytesIO(z.read(path))) as im:
                require(im.format=="PNG" and im.size==(f["width"],f["height"]),"Image dimensions mismatch")
                im.load()
            provenance=read(f["provenancePath"])
            provenance_by_image[f["imageId"]]=provenance
            metadata[f["imageId"]]=dict(provenance["submissionMetadata"],imageDisposition=provenance["annotation"]["imageDisposition"])
        expected=summarize(package_id,frozen,tax,m["taxonomyVersion"],coco,image_files,metadata)
        # Exact canonical JSON equality also rejects bool/int substitution and extras.
        from .export import json_bytes
        require(json_bytes(expected)==summary,"Summary statistics mismatch")
        from .dataset_summary_oracle import verify_statistics
        verify_statistics(strict_json(summary),coco,image_files,frozen,tax,provenance_by_image)
        for split in ("TRAIN","VAL","TEST"):
            part=read(split+"/instances.json")
            rows=[i for i in coco["images"] if image_files[i["file_name"]]["split"]==split]
            ids={i["id"] for i in rows}
            require(part==dict(categories=coco["categories"],images=[dict(i,file_name=i["file_name"].split("/",1)[1]) for i in rows],
                annotations=[a for a in coco["annotations"] if a["image_id"] in ids]),"Split COCO mismatch")
        return expected

def _assert_recipe_delivery_current(registry,reviewer,snapshot,archive,db):
    from .cv2d_dataset_recipe import SNAPSHOT
    if snapshot["manifest"]["schemaVersion"]!=SNAPSHOT:return
    from .cv2d_dataset_export import assert_current
    from .training_class_mapping import canonical
    checked=[]
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        for idx,item in enumerate(snapshot["manifest"]["items"],1):
            proof=strict_json(z.read(f"provenance/{idx:06d}.json"))
            require(proof["datasetItem"]==item,"RECIPE_DELIVERY_ITEM_MISMATCH")
            source=proof["submissionMetadata"]["source"]
            info={"taskId":proof["submissionMetadata"]["taskId"],"taxonomySha256":snapshot["manifest"]["taxonomySha256"],
                  "policyBundle":canonical(proof["taskPolicies"])}
            checked.append((proof["receipt"],info,source))
    assert_current(registry,reviewer,snapshot,db,checked)


class MockDatasetDelivery:
    def __init__(self,registry,reviewer):
        self.registry=registry;self.reviewer=reviewer
        self.project=registry.review._project(reviewer);self.db=registry.authority.db
        with transaction(self.db,write=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS mock_dataset_delivery(
                package_id TEXT PRIMARY KEY,project TEXT NOT NULL,dataset_id TEXT NOT NULL,version INTEGER NOT NULL,
                snapshot_sha TEXT NOT NULL,archive_sha TEXT NOT NULL,summary_sha TEXT NOT NULL,
                archive BLOB NOT NULL,summary BLOB NOT NULL,created_at TEXT NOT NULL,
                UNIQUE(project,dataset_id,version),FOREIGN KEY(project,dataset_id,version)
                REFERENCES mock_dataset_versions(project,dataset_id,version))""")
            db.execute("""CREATE TABLE IF NOT EXISTS mock_dataset_delivery_receipt(
                package_id TEXT PRIMARY KEY REFERENCES mock_dataset_delivery(package_id),receipt TEXT NOT NULL)""")
            for table in ("mock_dataset_delivery","mock_dataset_delivery_receipt"):
                for action in ("UPDATE","DELETE"):
                    db.execute(f"""CREATE TRIGGER IF NOT EXISTS {table}_no_{action.lower()}
                        BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT,'Immutable dataset delivery'); END""")

    def _scope(self):
        require(self.registry.review._project(self.reviewer)==self.project,"Foreign delivery project")

    def _record(self,package_id):
        self._scope()
        with transaction(self.db) as db:
            row=db.execute("SELECT * FROM mock_dataset_delivery WHERE package_id=? AND project=?",(package_id,self.project)).fetchone()
            require(row is not None,"Unknown dataset delivery")
            return dict(row)

    def stage(self,dataset_id,version):
        self._scope()
        snap=self.registry.get(self.reviewer,dataset_id,version)
        with transaction(self.db) as db:
            old=db.execute("SELECT package_id FROM mock_dataset_delivery WHERE project=? AND dataset_id=? AND version=?",(self.project,dataset_id,version)).fetchone()
        if old:return self.preview(old[0])
        package_id=new_package_id()
        archive=build(self.registry,self.reviewer,dataset_id,version,package_id=package_id)
        with zipfile.ZipFile(io.BytesIO(archive)) as z:summary=z.read("dataset-summary.json")
        validate_pair(archive,summary,self.project,package_id)
        sqlite_write_budget(self.registry.authority.root,len(archive),len(summary))
        with transaction(self.db,write=True) as db:
            _assert_recipe_delivery_current(self.registry,self.reviewer,snap,archive,db)
            db.execute("""INSERT INTO mock_dataset_delivery VALUES (?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(project,dataset_id,version) DO NOTHING""",
                (package_id,self.project,dataset_id,version,snap["manifestSha256"],digest(archive),digest(summary),archive,summary,utc_now()))
            chosen=db.execute("SELECT package_id FROM mock_dataset_delivery WHERE project=? AND dataset_id=? AND version=?",(self.project,dataset_id,version)).fetchone()[0]
        return self.preview(chosen)

    def preview(self,package_id):
        row=self._record(package_id)
        require(digest(row["archive"])==row["archive_sha"] and digest(row["summary"])==row["summary_sha"],"Frozen delivery checksum mismatch")
        summary=validate_pair(row["archive"],row["summary"],self.project,package_id)
        snap=self.registry.get(self.reviewer,row["dataset_id"],row["version"])
        require(snap["manifestSha256"]==row["snapshot_sha"],"Frozen snapshot mismatch")
        with transaction(self.db) as db:
            receipt=db.execute("SELECT receipt FROM mock_dataset_delivery_receipt WHERE package_id=?",(package_id,)).fetchone()
        return dict(packageId=package_id,state="ACCEPTED" if receipt else "STAGED",
            files=filenames(self.project,package_id),archiveSha256=row["archive_sha"],summarySha256=row["summary_sha"],
            archiveSizeBytes=len(row["archive"]),summarySizeBytes=len(row["summary"]),summary=summary,
            receipt=json.loads(receipt[0]) if receipt else None)

    def send(self,package_id,*,after_commit=lambda:None):
        preview=self.preview(package_id)
        if preview["receipt"]:return preview["receipt"]
        row=self._record(package_id)
        # Independent authority admission: rebuild the expected archive from the
        # frozen, reviewed source receipts; reject forged statistics or payloads.
        expected=build(self.registry,self.reviewer,row["dataset_id"],row["version"],package_id=package_id)
        require(expected==row["archive"],"Delivery differs from authoritative reviewed snapshot")
        receipt=dict(packageId=package_id,projectId=self.project,datasetId=row["dataset_id"],datasetVersion=row["version"],
            status="MOCK_ACCEPTED",archiveSha256=row["archive_sha"],summarySha256=row["summary_sha"],
            receivedAt=utc_now(),trainingEligible=False)
        from .export import json_bytes
        snap=self.registry.get(self.reviewer,row["dataset_id"],row["version"])
        require(snap["manifestSha256"]==row["snapshot_sha"],"Frozen snapshot mismatch")
        with transaction(self.db,write=True) as db:
            _assert_recipe_delivery_current(self.registry,self.reviewer,snap,row["archive"],db)
            db.execute("INSERT OR IGNORE INTO mock_dataset_delivery_receipt VALUES (?,?)",(package_id,json_bytes(receipt)))
            saved=strict_json(db.execute("SELECT receipt FROM mock_dataset_delivery_receipt WHERE package_id=?",(package_id,)).fetchone()[0])
        after_commit()
        return saved

    def save_files(self,package_id,directory):
        """Export exact staged pair; no overwrite. Receipt is a separate operation."""
        self.preview(package_id)
        row=self._record(package_id)
        from pathlib import Path
        from .protected_paths import external_destination,publish_new
        import os,tempfile
        root=Path(directory)
        require(root.is_dir(),"Select existing output directory")
        names=filenames(self.project,package_id)
        paths={k:external_destination(root/name,roots=(self.registry.authority.root,),suffix=".zip" if k=="archive" else ".json",allow_existing=True) for k,name in names.items()}
        # A partial local copy may remain after an interrupted export; retry
        # accepts only exact already-present bytes, never overwrites.
        for key,path in paths.items():
            if path.exists():
                require(not path.is_symlink() and path.is_file() and path.stat().st_size==len(row[key]) and digest(path.read_bytes())==digest(row[key]),"Existing file differs")
        from .storage_inventory import require_ingest_capacity
        require_ingest_capacity(root,estimated_bytes=sum(len(row[key]) for key,path in paths.items() if not path.exists()))
        for key,path in paths.items():
            if path.exists():continue
            fd,name=tempfile.mkstemp(prefix=".mlf-delivery-",dir=path.parent)
            tmp=Path(name)
            try:
                with os.fdopen(fd,"wb") as stream:
                    stream.write(row[key]);stream.flush();os.fsync(stream.fileno())
                publish_new(tmp,external_destination(path,roots=(self.registry.authority.root,),suffix=path.suffix))
            finally:tmp.unlink(missing_ok=True)
        return {k:str(v) for k,v in paths.items()}
