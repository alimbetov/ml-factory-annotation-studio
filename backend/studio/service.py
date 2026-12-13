"""Local application service. No listener, web server or remote transmission."""
from __future__ import annotations

import copy
import json
import os
import sqlite3
import tempfile
import uuid
from pathlib import Path

from filelock import FileLock, Timeout

from .db import PROJECT_ID, initialize, latest_revision, transaction, utc_now
from .export import build_dataset, collect_snapshot
from .geometry import OPERATIONS, transform_objects, validate_objects
from .images import MAX_BYTES, digest, import_image, transpose_png
from .segmentation import ImageIdentity
from .workspace_content import WorkspaceContent
from .preparation import render
from .taxonomy import catalog, labels, version
from .augmentation import apply


class ConflictError(ValueError):
    pass


class Studio:
    def __init__(self, workspace: Path):
        self.workspace = Path(workspace).expanduser().resolve()
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.lock = FileLock(str(self.workspace / ".studio.lock"))
        try:
            self.lock.acquire(timeout=0)
        except Timeout as exc:
            raise ConflictError("Эта рабочая папка уже открыта в другом экземпляре приложения") from exc
        self.db_path = self.workspace / "studio.sqlite3"
        try:
            initialize(self.db_path)
            self.content = WorkspaceContent(self.workspace,self.db_path)
        except Exception:
            self.lock.release()
            raise

    def close(self):
        self.lock.release()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    @staticmethod
    def _asset(db, identifier):
        asset = db.execute("SELECT * FROM assets WHERE id=? AND project_id=?", (identifier, PROJECT_ID)).fetchone()
        if not asset:
            raise ValueError("Изображение не найдено")
        return asset

    @staticmethod
    def _current(db, asset):
        rev = latest_revision(db, asset["id"])
        return {"id": asset["id"], "name": asset["name"], "kind": asset["kind"], "width": asset["width"],
                "height": asset["height"], "revision": rev["revision"] if rev else 0,
                "status": rev["status"] if rev else "DRAFT", "objects": json.loads(rev["objects_json"]) if rev else [],
                "parentId": asset["parent_id"], "operation": asset["operation"], "groupId": asset["group_id"]}

    def taxonomy(self):
        with transaction(self.db_path) as db:
            return catalog(db)

    def add_category(self,name,supercategory):
        name,supercategory=name.strip(),supercategory.strip()
        if not name or not supercategory or len(name)>80 or len(supercategory)>80 or any(ord(c)<32 for c in name+supercategory):
            raise ValueError("Invalid category name")
        with transaction(self.db_path,write=True) as db:
            existing=catalog(db)
            if len(existing)>=200 or any(row["name"].casefold()==name.casefold() for row in existing):
                raise ValueError("Duplicate category or taxonomy limit")
            number=max(row["coco_id"] for row in existing)+1
            db.execute("INSERT INTO taxonomy_categories VALUES (?,?,?,?,?)",
                       (f"class-{number}",number,name,supercategory,version(db)+1))
            return catalog(db)

    def list_assets(self):
        with transaction(self.db_path) as db:
            return [self._current(db, row) for row in db.execute(
                "SELECT id,name,kind,width,height,parent_id,operation,group_id FROM assets WHERE project_id=? ORDER BY created_at, id", (PROJECT_ID,)).fetchall()]

    def get_asset(self, identifier):
        with transaction(self.db_path) as db:
            return self._current(db, self._asset(db, identifier))

    def get_image(self, identifier):
        with transaction(self.db_path) as db:
            asset = self._asset(db, identifier)
            image = asset["canonical_blob"]
            if digest(image) != asset["canonical_sha"]:
                raise ValueError("Контрольная сумма изображения не совпадает")
            sha=asset["canonical_sha"]
            state=db.execute("SELECT state FROM content_publications WHERE sha=?",(sha,)).fetchone()
            if state and state["state"]=="COMMITTED" and self.content.store.path_for(sha).exists():
                # Validate the mirrored object; do not hide corruption.
                return self.content.store.read(sha)
            # A SQLite-only backup may be restored without the mirror.
            return image

    def import_file(self, path: Path, *, before_commit=lambda: None):
        path = Path(path)
        with path.open("rb") as src:
            data = src.read(MAX_BYTES + 1)
        decoded = import_image(data)
        identifier = str(uuid.uuid4())
        now = utc_now()
        before_commit()
        with transaction(self.db_path, write=True) as db:
            duplicate = db.execute("SELECT group_id FROM assets WHERE project_id=? AND source_sha=? ORDER BY created_at,id LIMIT 1",
                                   (PROJECT_ID, decoded["sourceSha256"])).fetchone()
            group = duplicate["group_id"] if duplicate else f"group-{identifier}"
            db.execute("""INSERT INTO assets
                (id,project_id,name,kind,source_id,source_blob,source_sha,source_format,
                 canonical_blob,canonical_sha,width,height,group_id,parent_id,parent_revision,operation,created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (identifier, PROJECT_ID, path.name[:200], "CANONICAL_IMAGE", f"source-{identifier}",
                 decoded["source"], decoded["sourceSha256"], decoded["sourceFormat"], decoded["canonical"],
                 decoded["canonicalSha256"], decoded["width"], decoded["height"], group,
                 None, None, None, now))
            return self._current(db, self._asset(db, identifier))

    @staticmethod
    def _expect(db, asset, expected):
        rev = latest_revision(db, asset["id"])
        if (rev["revision"] if rev else 0) != expected:
            raise ConflictError("Ревизия изменилась. Изменения не перезаписаны; откройте изображение заново.")
        return rev

    @staticmethod
    def _insert_revision(db, asset_id, number, status, objects, actor):
        db.execute("INSERT INTO annotation_revisions VALUES (?,?,?,?,?,?)",
                   (asset_id, number, status, json.dumps(objects, ensure_ascii=False, allow_nan=False), actor, utc_now()))
        db.execute("INSERT INTO revision_taxonomy VALUES (?,?,?)",(asset_id,number,version(db)))

    def save(self, identifier, expected, objects):
        with transaction(self.db_path, write=True) as db:
            asset = self._asset(db, identifier)
            previous = self._expect(db, asset, expected)
            # RLE is transformer-owned: without a mask editor, reject geometry edits that
            # would leave an old mask attached to a new polygon.
            old = {item["id"]: item for item in json.loads(previous["objects_json"])} if previous else {}
            for item in objects:
                prior = old.get(item.get("id"))
                if item.get("geometryType") == "MASK":
                    # Explicit conversion to canonical raster geometry; validated below.
                    continue
                if "maskRle" in item or (prior and "maskRle" in prior):
                    if not prior or prior.get("points") != item.get("points") or prior.get("maskRle") != item.get("maskRle"):
                        raise ValueError("Точную маску нельзя изменить без инструмента редактирования масок")
            checked = validate_objects(copy.deepcopy(objects), asset["width"], asset["height"], labels(db))
            self._insert_revision(db, identifier, expected + 1, "DRAFT", checked, "local-annotator")
            return self._current(db, asset)

    def prepare_image(self, identifier, expected, recipe, *, before_commit=lambda: None, preview_sha=None):
        identity,png=self.segmentation_input(identifier)
        if identity.revision!=expected or expected!=0:
            raise ConflictError("Подготовка допускается только до первой ревизии разметки")
        data,(w,h),metadata=render(png,recipe)
        if preview_sha is not None and metadata["outputSha256"]!=preview_sha:
            raise ConflictError("Результат не совпадает с предпросмотром")
        before_commit()
        with transaction(self.db_path,write=True) as db:
            parent=self._asset(db,identifier)
            self._expect(db,parent,expected)
            if parent["canonical_sha"]!=identity.sha256:
                raise ConflictError("Исходное изображение изменилось")
            child=str(uuid.uuid4())
            db.execute("""INSERT INTO assets
                (id,project_id,name,kind,source_id,source_blob,source_sha,source_format,
                 canonical_blob,canonical_sha,width,height,group_id,parent_id,parent_revision,operation,created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (child,PROJECT_ID,parent["name"][:160]+" · PREPARED","CANONICAL_IMAGE",parent["source_id"],
                 None,parent["source_sha"],parent["source_format"],data,digest(data),w,h,parent["group_id"],
                 identifier,None,"PREPARE",utc_now()))
            db.execute("INSERT INTO preparation_recipes VALUES (?,?,?)",
                       (child,identifier,json.dumps(metadata,sort_keys=True,allow_nan=False)))
            return self._current(db,self._asset(db,child))

    def segmentation_input(self, identifier):
        with transaction(self.db_path) as db:
            asset = self._asset(db, identifier)
            current = self._current(db, asset)
            png = asset["canonical_blob"]
            if digest(png) != asset["canonical_sha"]:
                raise ValueError("Canonical image checksum mismatch")
            return ImageIdentity(identifier, asset["canonical_sha"], current["revision"],
                                 asset["width"],asset["height"]), png

    def accept_proposal(self, proposal):
        """Explicit acceptance creates a draft only, atomically bound to source and revision."""
        image = proposal.image
        with transaction(self.db_path, write=True) as db:
            asset = self._asset(db, image.asset_id)
            if (asset["canonical_sha"] != image.sha256 or digest(asset["canonical_blob"]) != image.sha256
                    or (asset["width"],asset["height"]) != (image.width,image.height)):
                raise ConflictError("Canonical image changed")
            prior = self._expect(db, asset, image.revision)
            objects = json.loads(prior["objects_json"]) if prior else []
            objects.append(proposal.object())
            checked = validate_objects(objects,image.width,image.height,labels(db))
            self._insert_revision(db,image.asset_id,image.revision+1,"DRAFT",checked,"local-annotator")
            return self._current(db,asset)

    def approve_mock(self, identifier, expected):
        with transaction(self.db_path, write=True) as db:
            asset = self._asset(db, identifier)
            rev = self._expect(db, asset, expected)
            if not rev or rev["status"] != "DRAFT":
                raise ValueError("Сначала сохраните черновик, затем подтвердите его локально")
            objects = validate_objects(json.loads(rev["objects_json"]), asset["width"], asset["height"], labels(db))
            if not objects:
                raise ValueError("Добавьте хотя бы один объект: пустые изображения пока не поддерживаются")
            self._insert_revision(db, identifier, expected + 1, "APPROVED", objects, "mock-local-reviewer")
            return self._current(db, asset)

    def augment_parameterized(self,identifier,expected,operation,params,*,before_commit=lambda:None):
        with transaction(self.db_path,write=True) as db:
            asset=self._asset(db,identifier)
            rev=self._expect(db,asset,expected)
            if not rev or rev["status"]!="APPROVED": raise ValueError("Approval required")
            if digest(asset["canonical_blob"])!=asset["canonical_sha"]: raise ValueError("Source checksum mismatch")
            png,objects,w,h,recipe=apply(asset["canonical_blob"],json.loads(rev["objects_json"]),operation,params,labels(db))
            child=str(uuid.uuid4())
            before_commit()
            db.execute("""INSERT INTO assets
                (id,project_id,name,kind,source_id,source_blob,source_sha,source_format,
                 canonical_blob,canonical_sha,width,height,group_id,parent_id,parent_revision,operation,created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (child,PROJECT_ID,asset["name"][:160]+" · "+operation,"AUGMENTED_IMAGE",asset["source_id"],None,
                 asset["source_sha"],asset["source_format"],png,digest(png),w,h,asset["group_id"],identifier,expected,operation,utc_now()))
            db.execute("INSERT INTO augmentation_recipes VALUES (?,?)",(child,json.dumps(recipe,sort_keys=True,allow_nan=False)))
            self._insert_revision(db,child,1,"DRAFT",objects,"augmentation")
            return self._current(db,self._asset(db,child))

    def augment(self, identifier, expected, operation):
        return self.augment_batch(identifier,expected,[operation])[0]

    def augment_batch(self,identifier,expected,operations,*,checkpoint=lambda:None,before_commit=lambda:None):
        operations=list(operations)
        if not operations or len(operations)>len(OPERATIONS) or len(set(operations))!=len(operations) or any(o not in OPERATIONS for o in operations):
            raise ValueError("Invalid or duplicate augmentation operations")
        with transaction(self.db_path,write=True) as db:
            asset=self._asset(db,identifier)
            rev=self._expect(db,asset,expected)
            if not rev or rev["status"]!="APPROVED":
                raise ValueError("Аугментация возможна после локального подтверждения разметки")
            if digest(asset["canonical_blob"])!=asset["canonical_sha"]:
                raise ValueError("Исходное изображение повреждено")
            results=[]
            for operation in operations:
                checkpoint()
                changed, width, height = transform_objects(json.loads(rev["objects_json"]),
                                                           asset["width"], asset["height"], operation, labels(db))
                png = transpose_png(asset["canonical_blob"], OPERATIONS[operation][1])
                child = str(uuid.uuid4())
                db.execute("""INSERT INTO assets
                    (id,project_id,name,kind,source_id,source_blob,source_sha,source_format,
                     canonical_blob,canonical_sha,width,height,group_id,parent_id,parent_revision,operation,created_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (child, PROJECT_ID, f"{asset['name']} · {OPERATIONS[operation][0]}", "AUGMENTED_IMAGE",
                     asset["source_id"], None, asset["source_sha"], asset["source_format"], png, digest(png),
                     width, height, asset["group_id"], identifier, rev["revision"], operation, utc_now()))
                self._insert_revision(db, child, 1, "DRAFT", changed, "augmentation")
                results.append(self._current(db, self._asset(db, child)))
            before_commit()
            return results

    def export_counts(self):
        with transaction(self.db_path) as db:
            total, approved = db.execute("""SELECT count(*), coalesce(sum(CASE WHEN
                (SELECT status FROM annotation_revisions r WHERE r.asset_id=a.id ORDER BY revision DESC LIMIT 1)
                = 'APPROVED' THEN 1 ELSE 0 END),0) FROM assets a WHERE project_id=?""", (PROJECT_ID,)).fetchone()
            return approved, total - approved

    def export_bytes(self):
        with transaction(self.db_path) as db:
            approved, skipped, _ = collect_snapshot(db, PROJECT_ID)
            return build_dataset(PROJECT_ID, approved, skipped, catalog(db))

    def mock_submit(self, idempotency_key: str | None = None):
        if idempotency_key is not None and (not idempotency_key or len(idempotency_key) > 128):
            raise ValueError("Некорректный ключ операции")
        with transaction(self.db_path, write=True) as db:
            approved, skipped, fingerprint = collect_snapshot(db, PROJECT_ID)
            # A repeated UI submit of the same immutable snapshot reuses its receipt.
            if idempotency_key is None:
                idempotency_key = "snapshot:" + fingerprint
            stored = db.execute("SELECT * FROM mock_submissions WHERE project_id=? AND idempotency_key=?",
                                (PROJECT_ID, idempotency_key)).fetchone()
            if stored:
                if stored["snapshot_hash"] != fingerprint:
                    raise ConflictError("Этот ключ уже использован для другого набора данных")
                return json.loads(stored["receipt"])
            archive = build_dataset(PROJECT_ID, approved, skipped, catalog(db))
            receipt = {"mode": "MOCK", "status": "MOCK_ACCEPTED", "receiptId": str(uuid.uuid4()),
                       "createdAt": utc_now(), "includedImages": len(approved), "excludedDrafts": skipped}
            db.execute("INSERT INTO mock_submissions VALUES (?,?,?,?,?,?)", (PROJECT_ID, idempotency_key,
                       fingerprint, json.dumps(receipt, ensure_ascii=False), archive, receipt["createdAt"]))
            return receipt

    def _external_destination(self, path: Path) -> Path:
        requested = Path(path).expanduser()
        if requested.is_symlink():
            raise ValueError("Нельзя записывать результат через символическую ссылку")
        target = requested.resolve()
        if target == self.workspace or self.workspace in target.parents:
            raise ValueError("Нельзя записывать результат в служебную рабочую папку")
        if target.exists() and not target.is_file():
            raise ValueError("Путь результата не является файлом")
        return target

    def write_export(self, path: Path, data: bytes, *, before_commit=lambda: None):
        path = self._external_destination(path)
        fd, temporary = tempfile.mkstemp(prefix=".mlf-export-", dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as out:
                out.write(data)
                out.flush()
                os.fsync(out.fileno())
            before_commit()
            os.replace(temporary, path)
        except Exception:
            try:
                os.unlink(temporary)
            except OSError:
                pass
            raise

    def backup_workspace(self, path: Path):
        """Consistent SQLite backup, including committed WAL data; no raw file copy."""
        path = self._external_destination(path)
        fd, temporary = tempfile.mkstemp(prefix=".mlf-backup-", dir=path.parent)
        os.close(fd)
        try:
            with transaction(self.db_path) as source:
                target = sqlite3.connect(temporary)
                try:
                    source.backup(target)
                    if target.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                        raise ValueError("Резервная копия не прошла проверку целостности")
                finally:
                    target.close()
            with open(temporary, "rb") as result:
                os.fsync(result.fileno())
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def start_job_record(self, identifier: str, label: str):
        with transaction(self.db_path, write=True) as db:
            db.execute("INSERT INTO desktop_jobs VALUES (?,?, 'RUNNING', ?,NULL)", (identifier, label, utc_now()))

    def finish_job_record(self, identifier: str, state: str):
        if state not in {"SUCCEEDED", "CANCELLED", "FAILED", "INTERRUPTED_UNVERIFIED"}:
            raise ValueError("Invalid job state")
        with transaction(self.db_path, write=True) as db:
            changed = db.execute("UPDATE desktop_jobs SET state=?,finished_at=? WHERE id=? AND state='RUNNING'",
                                 (state, utc_now(), identifier)).rowcount
            if changed != 1:
                raise ConflictError("Не удалось зафиксировать статус задания")

    def interrupted_job_count(self):
        with transaction(self.db_path) as db:
            return db.execute("SELECT count(*) FROM desktop_jobs WHERE state='INTERRUPTED_UNVERIFIED'").fetchone()[0]

    def mirror_workspace(self, *, checkpoint=lambda: None, progress=lambda message: None):
        return self.content.mirror(checkpoint=checkpoint,progress=progress)
