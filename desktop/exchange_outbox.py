"""Draft durable file exchange outbox; no UI or production LIVE admission.

Uses proposed fixture DTOs, stable mutation keys and status reconciliation. It
accepts only explicit local raw registration or a LIVE per-image package.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import tempfile
import shutil
import re

from filelock import FileLock, Timeout

from backend.studio.db import transaction
from backend.studio.images import import_image
from .exchange_context import data, key_for, require, verify_active
from .exchange_download import file_digest, IMAGE_TYPES, VIDEO_TYPES, probe_video, bounded_image_bytes, unsafe_link
from .rest_transport import identifier, strict_object
from .signed_storage import expected_integrity, signed_target, MAX_BYTES
from .exchange_semantics import validate_semantics

MAX_FILES=32
PATH=re.compile(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*\Z")
REQUIRED={"annotation.json","instances.coco.json","metadata.json","taxonomy.json",
          "qc-report.json","images/canonical.png","manifest.json","checksums.sha256"}

def safe_path(name):
    require(isinstance(name,str) and len(name)<=200 and PATH.fullmatch(name)
            and not any(p in (".","..") for p in PurePosixPath(name).parts),"Unsafe payload path")
    return name

def encoded(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False)

def file_entry(name,path,media):
    safe_path(name)
    size,sha=file_digest(path)
    expected_integrity(size,sha)
    return {"path":name,"sizeBytes":size,"sha256":sha,"contentType":media}

def checked_json(path):
    with Path(path).open("rb") as stream:
        raw=stream.read(4*1024*1024+1)
    require(len(raw)<=4*1024*1024,"Metadata too large")
    return strict_object(raw)

def require_base_submission(meta,manifest):
    """The draft transport has no qualified LIVE SARA admission contract."""
    require(not str(meta.get("format","")).startswith("MLF_MOCK_")
            and not any(k in meta for k in ("sara","augmentation","augmentationRun","sourceAware","baseReceiptId"))
            and meta.get("split")=="UNASSIGNED"
            and not any(isinstance(f,dict) and f.get("kind")=="AUGMENTED_IMAGE" for f in manifest.get("files",[])),
            "LIVE_SARA_UNQUALIFIED: only base image submission supported")

class ExchangeOutbox:
    def __init__(self, root, context, api, storage):
        require(frozenset(storage.origins)==context.storage_origins,"Storage policy mismatch")
        self.context,self.api,self.storage=context,api,storage
        self.root=Path(root).resolve()/context.scope_key
        self.root.mkdir(parents=True,exist_ok=True)
        require(not self.root.is_symlink(),"Unsafe outbox scope")
        self.db=self.root/"exchange.sqlite3"
        with transaction(self.db,write=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS exchange_jobs(
                operation_id TEXT PRIMARY KEY, kind TEXT NOT NULL, request_json TEXT NOT NULL,
                state TEXT NOT NULL, remote_id TEXT, receipt_json TEXT)""")
            db.execute("""CREATE TABLE IF NOT EXISTS exchange_failures(
                operation_id TEXT PRIMARY KEY REFERENCES exchange_jobs(operation_id),diagnostic TEXT NOT NULL)""")

    def stage_raw(self, source, source_id, media_type, *, confirmed=False, video_probe=None):
        self.context.require_capability("RAW_REGISTER")
        require(confirmed is True and self.context.raw_policy in ("REQUIRED","OPTIONAL"),
                "Explicit authorised raw registration required")
        source=Path(source)
        require(source.is_file() and not source.is_symlink(),"Invalid source file")
        require(media_type in IMAGE_TYPES.keys()|VIDEO_TYPES.keys(),"Unsupported source media")
        entry=file_entry("original"+(IMAGE_TYPES|VIDEO_TYPES)[media_type],source,media_type)
        if media_type in IMAGE_TYPES:
            image=import_image(bounded_image_bytes(source))
            require(image["sourceSha256"]==entry["sha256"] and
                    image["sourceFormat"]==("PNG" if media_type=="image/png" else "JPEG"),"Source media mismatch")
        else:
            (video_probe or probe_video)(source,media_type)
        operation=key_for("raw",self.context.scope_key,identifier(source_id),entry["sha256"])
        return self._stage(operation,"ASSET",{"clientSourceId":source_id,"rawDisposition":"UPLOADED"},
                           [(entry,source)])

    def stage_submission(self, folder):
        self.context.require_capability("SUBMISSION_UPLOAD")
        folder=Path(folder)
        require(folder.is_dir() and not folder.is_symlink(),"Invalid package folder")
        files={str(x.relative_to(folder).as_posix()):x for x in folder.rglob("*") if x.is_file()}
        require(set(files)==REQUIRED and not any(x.is_symlink() for x in folder.rglob("*")),
                "Unexpected or unsafe submission paths")
        require(all(0<x.stat().st_size<=MAX_BYTES for x in files.values())
                and sum(x.stat().st_size for x in files.values())<=MAX_BYTES,"Package size limit")
        require(files["taxonomy.json"].stat().st_size==len(self.context.taxonomy_bytes)
                and files["checksums.sha256"].stat().st_size<=8192,"Metadata size mismatch")
        ann=checked_json(files["annotation.json"])
        meta=checked_json(files["metadata.json"])
        manifest=checked_json(files["manifest.json"])
        require(ann.get("environment")=="LIVE" and meta.get("mode")=="LIVE"
                and ann.get("projectId")==self.context.project_id
                and all(meta.get(k)==v for k,v in self.context.scope_fields().items()),
                "Only scope-bound LIVE packages may be staged")
        require(manifest.get("schemaVersion")=="2.0.0" and manifest.get("packageType")=="ANNOTATION_SUBMISSION"
                and manifest.get("projectId")==self.context.project_id
                and manifest.get("taxonomyVersion")==self.context.taxonomy_descriptor.version
                and ann.get("taxonomyVersion")==self.context.taxonomy_descriptor.version,"Submission context mismatch")
        require(files["taxonomy.json"].read_bytes()==self.context.taxonomy_bytes,"Taxonomy bytes mismatch")
        require_base_submission(meta,manifest)
        refs=manifest.get("imageRefs")
        require(isinstance(refs,list) and len(refs)==1 and refs[0].get("location")=="EMBEDDED"
                and refs[0].get("path")=="images/canonical.png","Single embedded image required")
        entries=[(file_entry(name,path,"image/png" if name.endswith(".png") else
                            "application/json" if name.endswith(".json") else "application/octet-stream"),path)
                 for name,path in sorted(files.items())]
        by_name={entry["path"]:entry for entry,_ in entries}
        image=by_name["images/canonical.png"]
        image_ref=ann.get("image",{})
        require(all(refs[0].get(k)==image_ref.get(k) for k in ("imageId","imageVersion","sha256","width","height"))
                and refs[0].get("sha256")==image["sha256"],"Canonical image reference mismatch")
        identifier(image_ref.get("imageId"))
        require(type(image_ref.get("imageVersion")) is int and image_ref["imageVersion"]>0
                and all(type(image_ref.get(k)) is int and image_ref[k]>0 for k in ("width","height")),
                "Invalid image identity")
        from PIL import Image
        with Image.open(files["images/canonical.png"]) as decoded:
            require(decoded.format=="PNG" and decoded.size==(image_ref["width"],image_ref["height"]),
                    "Canonical image media mismatch")
            decoded.verify()
        payload=manifest.get("files")
        require(isinstance(payload,list) and len(payload)==len(REQUIRED)-2,"Manifest inventory mismatch")
        names=[f.get("path") for f in payload]
        require(set(names)==REQUIRED-{"manifest.json","checksums.sha256"} and len(names)==len(set(names)),
                "Manifest inventory mismatch")
        for f in payload:
            entry=by_name[f["path"]]
            require(f.get("sizeBytes")==entry["sizeBytes"] and f.get("sha256")==entry["sha256"],"Manifest checksum mismatch")
        expected="".join(by_name[n]["sha256"]+"  "+n+"\n" for n in sorted(REQUIRED-{"checksums.sha256"})).encode()
        require(files["checksums.sha256"].read_bytes()==expected,"Checksum inventory mismatch")
        validate_semantics(self.context,ann,checked_json(files["instances.coco.json"]),
                           checked_json(files["qc-report.json"]))
        digest=by_name["manifest.json"]["sha256"]
        operation=key_for("submission",self.context.scope_key,digest)
        return self._stage(operation,"SUBMISSION",{"manifestDigest":digest},entries)

    def _stage(self,operation,kind,extra,entries):
        require(len(entries)<=MAX_FILES and sum(x["sizeBytes"] for x,_ in entries)<=MAX_BYTES,
                "Outbox operation size limit")
        request=dict(self.context.scope_fields(),operationId=operation,kind=kind,
                     files=[x for x,_ in entries],**extra)
        value=encoded(request)
        destination=self.root/operation
        with transaction(self.db,write=True) as db:
            existing=db.execute("SELECT request_json FROM exchange_jobs WHERE operation_id=?",(operation,)).fetchone()
            if existing:
                require(existing[0]==value,"Operation identity conflict")
                self._verify_files(request)
                return operation
            # Explicit repeat of stage supplies the same scoped request and
            # freshly validated input hashes. Recover only an exact frozen tree.
            require(not unsafe_link(destination),"Unsafe local staging directory")
            if destination.exists():
                self._verify_files(request)
                db.execute("INSERT INTO exchange_jobs VALUES (?,?,?,'STAGED',NULL,NULL)",(operation,kind,value))
                return operation
            temporary=Path(tempfile.mkdtemp(prefix=".stage-",dir=self.root))
            try:
                for entry,source in entries:
                    target=temporary/entry["path"]
                    target.parent.mkdir(parents=True,exist_ok=True)
                    with source.open("rb") as inp,target.open("xb") as out:
                        copied=0
                        while block:=inp.read(1024*1024):
                            copied+=len(block)
                            require(copied<=entry["sizeBytes"],"Source grew during freeze")
                            out.write(block)
                        out.flush(); os.fsync(out.fileno())
                    require(file_digest(target)==(entry["sizeBytes"],entry["sha256"]),"Source changed during freeze")
                temporary.rename(destination)
                db.execute("INSERT INTO exchange_jobs VALUES (?,?,?,'STAGED',NULL,NULL)",(operation,kind,value))
            finally:
                if temporary.exists(): shutil.rmtree(temporary)
        return operation

    def _verify_files(self,request):
        folder=self.root/identifier(request["operationId"])
        require(folder.is_dir() and not unsafe_link(folder),"Frozen operation unavailable")
        expected={safe_path(f["path"]) for f in request["files"]}
        directories={p.as_posix() for name in expected for p in PurePosixPath(name).parents if p.as_posix()!="."}
        actual=set()
        for current,dirs,files in os.walk(folder,followlinks=False):
            for name in dirs:
                path=Path(current)/name
                require(not unsafe_link(path) and path.relative_to(folder).as_posix() in directories,
                        "Unexpected frozen directory")
            for name in files:
                path=Path(current)/name
                require(not unsafe_link(path) and path.is_file(),"Unsafe frozen payload")
                actual.add(path.relative_to(folder).as_posix())
        require(actual==expected,"Frozen payload inventory changed")
        for f in request["files"]:
            path=folder/safe_path(f["path"])
            require(not unsafe_link(path) and path.resolve().is_relative_to(folder.resolve())
                    and file_digest(path)==(f["sizeBytes"],f["sha256"]),"Frozen payload changed")
        return folder

    def jobs(self):
        with transaction(self.db) as db:
            return [{"operationId":r["operation_id"],"kind":r["kind"],"state":r["state"],
                     "remoteId":r["remote_id"],"receipt":json.loads(r["receipt_json"]) if r["receipt_json"] else None}
                    for r in db.execute("SELECT * FROM exchange_jobs ORDER BY rowid")]

    def last_failure(self,operation):
        with transaction(self.db) as db:
            row=db.execute("SELECT diagnostic FROM exchange_failures WHERE operation_id=?",(identifier(operation),)).fetchone()
            return json.loads(row[0]) if row else None

    def _bound(self,response,request,remote,*,receipt=False):
        result=data(response)
        require(all(result.get(k)==v for k,v in self.context.scope_fields().items())
                and result.get("operationId")==request["operationId"]
                and result.get("remoteId")==remote,"Remote operation identity mismatch")
        if receipt:
            require(result.get("status")==("REGISTERED" if request["kind"]=="ASSET" else "ACCEPTED")
                    and isinstance(result.get("receiptId"),str),"Authoritative receipt not confirmed")
            identifier(result["receiptId"])
            if request["kind"]=="SUBMISSION":
                require(result.get("manifestDigest")==request["manifestDigest"],"Receipt manifest mismatch")
            require(result.get("files")==request["files"],"Receipt file identity mismatch")
        return result

    def _missing(self,status,request):
        records=status.get("files")
        require(isinstance(records,list) and len(records)==len(request["files"]),"Status inventory mismatch")
        by_path={x.get("path"):x for x in records}
        require(len(by_path)==len(records),"Duplicate status entry")
        missing=[]
        for f in request["files"]:
            remote=by_path.get(f["path"],{})
            require(all(remote.get(k)==v for k,v in f.items()) and type(remote.get("verified")) is bool,
                    "Status file identity mismatch")
            if not remote["verified"]: missing.append(f)
        return missing

    def run(self,operation,*,checkpoint=lambda:None):
        """Serialize attempts per operation across processes without a network-held SQL lock.

        Stable server keys reconcile a lost reservation or commit response. A
        process crash releases the OS lock; the next attempt queries the server
        before sending again. No optimistic ACCEPTED state.
        """
        operation=identifier(operation)
        require(re.fullmatch(r"[0-9a-f]{64}",operation),"Invalid operation identity")
        lock=FileLock(str(self.root/(".transfer-"+operation+".lock")))
        try:
            lock.acquire(timeout=0)
        except Timeout as exc:
            raise RuntimeError("Transfer already running") from exc
        try:
            return self._run_locked(operation,checkpoint)
        finally:
            lock.release()

    def _run_locked(self,operation,checkpoint):
        with transaction(self.db) as db:
            row=db.execute("SELECT * FROM exchange_jobs WHERE operation_id=?",(operation,)).fetchone()
            require(row is not None,"Unknown operation")
            request=json.loads(row["request_json"]); remote=row["remote_id"]
            require(request.get("operationId")==operation
                    and all(request.get(k)==v for k,v in self.context.scope_fields().items()),
                    "Frozen operation context changed")
            if row["state"]=="ACCEPTED":
                return json.loads(row["receipt_json"])
            require(row["state"] in ("STAGED","UNRESOLVED"),"Invalid operation state")
        try:
            folder=self._verify_files(request)
            verify_active(self.api,self.context)
            checkpoint()
            asset=request["kind"]=="ASSET"
            require(asset or request["kind"]=="SUBMISSION","Invalid operation kind")
            self.context.require_capability("RAW_REGISTER" if asset else "SUBMISSION_UPLOAD")
            if not asset:
                # Previously staged transport-only packages are not grandfathered.
                require_base_submission(checked_json(folder/"metadata.json"),checked_json(folder/"manifest.json"))
                validate_semantics(self.context,checked_json(folder/"annotation.json"),
                                   checked_json(folder/"instances.coco.json"),checked_json(folder/"qc-report.json"))
            reserve=self.api.register_asset if asset else self.api.reserve_submission
            urls=self.api.asset_upload_urls if asset else self.api.submission_upload_urls
            status=self.api.asset_upload_status if asset else self.api.submission_upload_status
            complete=self.api.complete_asset if asset else self.api.complete_submission
            if remote is None:
                reservation=reserve(self.context.project_id,request,key_for(operation,"reserve"))
                candidate=identifier(data(reservation).get("remoteId"))
                self._bound(reservation,request,candidate)
                # Persist the validated remote identity before any file transfer.
                with transaction(self.db,write=True) as db:
                    changed=db.execute("""UPDATE exchange_jobs SET remote_id=?
                        WHERE operation_id=? AND remote_id IS NULL AND state!='ACCEPTED'""",
                        (candidate,operation)).rowcount
                    require(changed==1,"Reservation journal conflict")
                remote=candidate
            current=self._bound(status(remote),request,remote)
            final_status="REGISTERED" if asset else "ACCEPTED"
            if current.get("status")!=final_status:
                require(current.get("status")=="STAGED","Remote operation blocked or unknown")
                missing=self._missing(current,request)
                if missing:
                    grant=self._bound(urls(remote,{"files":missing},key_for(operation,"urls",missing)),request,remote)
                    grants=grant.get("files")
                    require(isinstance(grants,list) and len(grants)==len(missing),"Upload grant inventory mismatch")
                    by_path={g.get("path"):g for g in grants}
                    require(len(by_path)==len(grants),"Duplicate upload grant")
                    for f in missing:
                        checkpoint()
                        g=by_path.get(f["path"],{})
                        require(all(g.get(k)==v for k,v in f.items()),"Upload grant identity mismatch")
                        signed_target(g.get("url"),self.context.storage_origins)
                        self.storage.upload(g["url"],folder/f["path"],f["sizeBytes"],f["sha256"],
                                            f["contentType"],checkpoint=checkpoint)
                current=self._bound(status(remote),request,remote)
                if current.get("status")!=final_status:
                    require(current.get("status")=="STAGED" and not self._missing(current,request),
                            "Server has not verified all staged files")
                    verify_active(self.api,self.context)
                    checkpoint()
                    complete(remote,{"operationId":operation,"files":request["files"],
                                     **({"manifestDigest":request["manifestDigest"]} if not asset else {})},
                             key_for(operation,"complete"))
            receipt=status(remote) if asset else self.api.submission(remote)
            verified=self._bound(receipt,request,remote,receipt=True)
            answer={k:verified[k] for k in ("receiptId","status","remoteId","operationId")}
            answer["files"]=request["files"]
            if not asset: answer["manifestDigest"]=request["manifestDigest"]
            with transaction(self.db,write=True) as db:
                changed=db.execute("""UPDATE exchange_jobs SET state='ACCEPTED',receipt_json=?
                    WHERE operation_id=? AND remote_id=? AND state!='ACCEPTED'""",
                    (encoded(answer),operation,remote)).rowcount
                require(changed==1,"Receipt journal conflict")
                db.execute("DELETE FROM exchange_failures WHERE operation_id=?",(operation,))
            return answer
        except Exception as exc:
            from .connection_recovery import failure
            diagnostic=failure(exc)
            # UNRESOLVED is conservative even when the failure was before sending.
            diagnostic["reconciliationRequired"]=True
            with transaction(self.db,write=True) as db:
                db.execute("UPDATE exchange_jobs SET state='UNRESOLVED' WHERE operation_id=? AND state!='ACCEPTED'",(operation,))
                db.execute("INSERT OR REPLACE INTO exchange_failures VALUES (?,?)",(operation,encoded(diagnostic)))
            raise
