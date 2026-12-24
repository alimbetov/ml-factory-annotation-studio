"""Local application service. No listener, web server or remote transmission."""
from __future__ import annotations

import copy
import hashlib
import json
import os
import sqlite3
import tempfile
import uuid
from pathlib import Path

from filelock import FileLock, Timeout

from .db import migrate_mock_archive_digest, workspace_schema_family, PROJECT_ID, initialize, latest_revision, transaction, utc_now
from .export import build_dataset, collect_snapshot, verify_legacy_mock_archive, MAX_MOCK_ARCHIVE_BYTES
from .geometry import OPERATIONS, transform_objects, validate_objects
from .images import MAX_BYTES, digest, import_image, transpose_png
from .segmentation import ImageIdentity
from .workspace_content import WorkspaceContent
from .preparation import render
from .taxonomy import catalog, version
from .semantic_binding import (binding, bind_material, rows_for, labels_for,
    inherit_binding, record_revision_binding, revision_binding, classify_material, rebind_material, image_disposition, record_disposition, validate_disposition, snapshot_for)
from .augmentation import apply
from .augmentation_lineage import require_current,stale_reason
from .augmentation_dedup import Family,is_photometric,no_variants
from .material_contract import require_output,require_operation,validate_output,require_inherited_instances
from . import typed_attributes, ai_provenance
from .video import CHUNK, VideoError, extract_frames, stage_video


class ConflictError(ValueError):
    pass


class Studio:
    @staticmethod
    def project_scope(db):
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='project_workflow_scope'").fetchone() is None:
            return None
        return db.execute("SELECT project_id,user_id FROM project_workflow_scope WHERE singleton=1").fetchone()

    def enable_project_workflow(self, project_id, user_id):
        """Persist the workflow boundary; reopening via the legacy launcher cannot downgrade it."""
        with transaction(self.db_path, write=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS project_workflow_scope (
                singleton INTEGER PRIMARY KEY CHECK(singleton=1), project_id TEXT NOT NULL, user_id TEXT NOT NULL)""")
            old = self.project_scope(db)
            if old is None:
                db.execute("INSERT INTO project_workflow_scope VALUES (1,?,?)", (project_id,user_id))
            elif (old['project_id'],old['user_id']) != (project_id,user_id):
                raise PermissionError("Project workflow scope mismatch")

    def is_project_workflow(self):
        with transaction(self.db_path) as db:
            return self.project_scope(db) is not None

    @classmethod
    def require_project_binding(cls, db, identifier):
        scope = cls.project_scope(db)
        if scope is None:
            return
        bound = binding(db, identifier)
        if bound is None or bound['project_id'] != scope['project_id']:
            raise ValueError("PROJECT_TAXONOMY_REQUIRED: bind the project classifier before editing")
        # Re-read and verify pinned snapshot, not merely the presence of a row.
        rows_for(db, identifier)

    @classmethod
    def require_legacy_workflow(cls, db):
        if cls.project_scope(db) is not None:
            raise ValueError("PROJECT_WORKFLOW: legacy batch export is disabled; use project submission")

    def __init__(self, workspace: Path, *, keypoint_readonly=False):
        self.workspace = Path(workspace).expanduser().resolve()
        if keypoint_readonly:
            from .db import keypoint_readonly_path
            self.db_path=self.workspace/"studio.sqlite3"
            if not keypoint_readonly_path(self.db_path):
                raise PermissionError("KEYPOINT_READ_SCOPE_REQUIRED")
            with transaction(self.db_path):
                pass
            self.lock=None
            return
        self.workspace.mkdir(parents=True, exist_ok=True)
        # The UI owner acquires/releases the process-held lock; workers only inspect
        # its state. A thread-local FileLock context hides ownership from Qt workers.
        self.lock = FileLock(str(self.workspace / ".studio.lock"), thread_local=False)
        try:
            self.lock.acquire(timeout=0)
        except Timeout as exc:
            raise ConflictError("Эта рабочая папка уже открыта в другом экземпляре приложения") from exc
        self.db_path = self.workspace / "studio.sqlite3"
        self.protected_roots={self.workspace}
        if self.workspace.parent.name=="scopes":
            self.protected_roots.add(self.workspace.parent.parent)
        self.protected_roots.add(Path(os.environ.get("MLF_MODELS",str(Path.home()/"MLF_Models"))).expanduser().resolve())
        try:
            if self.db_path.is_symlink() or getattr(self.db_path,"is_junction",lambda:False)():
                raise ValueError("Unsafe workspace database")
            initialize(self.db_path)
            self.content = WorkspaceContent(self.workspace,self.db_path)
        except Exception:
            self.lock.release()
            raise

    def close(self):
        if self.lock is not None:
            self.lock.release()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    @staticmethod
    def _asset(db, identifier, *, metadata_only=False):
        projection = ("id,project_id,name,kind,source_id,source_sha,source_format,"
                      "canonical_sha,width,height,group_id,parent_id,parent_revision,operation,created_at"
                      if metadata_only else "*")
        asset = db.execute(f"SELECT {projection} FROM assets WHERE id=? AND project_id=?", (identifier, PROJECT_ID)).fetchone()
        if not asset:
            raise ValueError("Изображение не найдено")
        if db.execute("SELECT 1 FROM discarded_derivatives WHERE asset_id=?",(identifier,)).fetchone():
            raise ValueError("Производное изображение удалено из рабочей области")
        if db.execute("SELECT 1 FROM discarded_assets WHERE asset_id=?",(identifier,)).fetchone():
            raise ValueError("Файл убран из рабочего списка")
        return asset

    @staticmethod
    def _current(db, asset, *, revision_row=None, prefetched=False):
        rev = revision_row if prefetched else latest_revision(db, asset["id"])
        objects = json.loads(rev["objects_json"]) if rev else []
        disposition = image_disposition(db,asset["id"],rev["revision"],objects) if rev else "UNLABELED"
        return {"imageDisposition": disposition, "id": asset["id"], "name": asset["name"], "kind": asset["kind"], "width": asset["width"],
                "height": asset["height"], "revision": rev["revision"] if rev else 0,
                "status": rev["status"] if rev else "DRAFT", "objects": objects,
                "parentId": asset["parent_id"], "operation": asset["operation"], "groupId": asset["group_id"]}

    def bind_project_taxonomy(self, cache, descriptor, identifier, material_categories, *, material_only=False):
        return bind_material(self, cache, descriptor, identifier, material_categories,material_only=material_only)

    def set_material_categories(self, cache, identifier, expected, categories):
        return classify_material(self, cache, identifier, expected, categories)

    def rebind_project_taxonomy(self, cache, descriptor, identifier, expected, categories, mapping):
        return rebind_material(self, cache, descriptor, identifier, expected, categories, mapping)

    def augmentation_stale_reason(self, identifier):
        with transaction(self.db_path) as db:
            return stale_reason(db,self._asset(db,identifier))

    def material_binding(self, identifier):
        with transaction(self.db_path) as db:
            self._asset(db, identifier, metadata_only=True)
            return binding(db, identifier)

    def taxonomy_for(self, identifier):
        with transaction(self.db_path) as db:
            self._asset(db, identifier, metadata_only=True)
            return rows_for(db, identifier)

    def pinned_taxonomy_for(self, identifier):
        """Verified asset-bound snapshot for presentation; no current-taxonomy fallback."""
        with transaction(self.db_path) as db:
            self._asset(db, identifier, metadata_only=True)
            bound = binding(db, identifier)
            return snapshot_for(db, bound) if bound is not None else None

    def taxonomy(self):
        with transaction(self.db_path) as db:
            return catalog(db)

    def add_category(self,name,supercategory):
        name,supercategory=name.strip(),supercategory.strip()
        if not name or not supercategory or len(name)>80 or len(supercategory)>80 or any(ord(c)<32 for c in name+supercategory):
            raise ValueError("Invalid category name")
        with transaction(self.db_path,write=True) as db:
            self.require_legacy_workflow(db)
            existing=catalog(db)
            if len(existing)>=200 or any(row["name"].casefold()==name.casefold() for row in existing):
                raise ValueError("Duplicate category or taxonomy limit")
            number=max(row["coco_id"] for row in existing)+1
            db.execute("INSERT INTO taxonomy_categories VALUES (?,?,?,?,?)",
                       (f"class-{number}",number,name,supercategory,version(db)+1))
            return catalog(db)

    def list_assets(self):
        # Preserve the legacy full-list contract for existing consumers.
        with transaction(self.db_path) as db:
            return self._asset_page(db)

    def list_asset_metadata(self):
        """One consistent snapshot for existing full-list GUI consumers.

        Read bounded pages without transferring geometry to Python.
        """
        with transaction(self.db_path) as db:
            items=[]
            cursor=None
            while True:
                page=self._asset_page(db,after=cursor,limit=128,metadata_only=True)
                items.extend(page["items"])
                cursor=page["nextCursor"]
                if cursor is None:
                    return items

    def list_assets_page(self, *, after=None, limit=128, metadata_only=False):
        """Bounded page with an exclusive (created_at, id) cursor.

        Each call is a separate read snapshot; refresh after workspace mutations.
        """
        if type(limit) is not int or not 1<=limit<=200:
            raise ValueError("Invalid asset page limit")
        if after is not None and (not isinstance(after,(tuple,list)) or
                len(after)!=2 or not all(isinstance(x,str) for x in after)):
            raise ValueError("Invalid asset page cursor")
        with transaction(self.db_path) as db:
            return self._asset_page(db,after=after,limit=limit,metadata_only=metadata_only)

    def _asset_page(self, db, *, after=None, limit=None, metadata_only=False):
        query="""SELECT a.id,a.name,a.kind,a.width,a.height,a.parent_id,a.operation,a.group_id,
            a.created_at,r.revision,r.status,{geometry}
            FROM assets a LEFT JOIN annotation_revisions r ON r.asset_id=a.id
            AND r.revision=(SELECT MAX(q.revision) FROM annotation_revisions q WHERE q.asset_id=a.id)
            WHERE a.project_id=? AND NOT EXISTS
            (SELECT 1 FROM discarded_derivatives d WHERE d.asset_id=a.id)
            AND NOT EXISTS (SELECT 1 FROM discarded_assets x WHERE x.asset_id=a.id)"""
        geometry=("CASE WHEN r.objects_json IS NULL THEN 0 "
                  "ELSE json_array_length(r.objects_json) END AS object_count"
                  if metadata_only else "r.objects_json")
        query=query.format(geometry=geometry)
        params=(PROJECT_ID,)
        if after is not None:
            query+=" AND (a.created_at,a.id)>(?,?)"
            params+=tuple(after)
        query+=" ORDER BY a.created_at,a.id"
        if limit is not None:
            query+=" LIMIT ?"
            params+=(limit+1,)
        rows=db.execute(query,params).fetchall()
        more=limit is not None and len(rows)>limit
        if more:
            rows=rows[:limit]
        if metadata_only:
            items=[]
            for row in rows:
                count=row["object_count"]
                disposition=(image_disposition(db,row["id"],row["revision"],bool(count))
                             if row["revision"] is not None else "UNLABELED")
                items.append({"id":row["id"],"name":row["name"],"kind":row["kind"],
                              "width":row["width"],"height":row["height"],
                              "revision":row["revision"] if row["revision"] is not None else 0,
                              "status":row["status"] if row["revision"] is not None else "DRAFT",
                              "imageDisposition":disposition,"objectCount":count,
                              "parentId":row["parent_id"],"operation":row["operation"],
                              "groupId":row["group_id"]})
        else:
            items=[self._current(db,row,revision_row=row if row["revision"] is not None else None,
                                 prefetched=True) for row in rows]
        if limit is None:
            return items
        return {"items":items,"nextCursor":(rows[-1]["created_at"],rows[-1]["id"]) if more else None}

    @staticmethod
    def _discard_derivative_reason(db,asset):
        identifier=asset["id"]
        if asset["kind"]!="AUGMENTED_IMAGE" or asset["parent_id"] is None:
            return "Можно удалить только производное изображение SARA."
        recipe=db.execute("SELECT recipe_json FROM augmentation_recipes WHERE asset_id=?",(identifier,)).fetchone()
        if asset["operation"]!="ROTATE_AFFINE" or recipe is None or "sourceAware" not in json.loads(recipe[0]):
            return "Можно удалить только производное изображение SARA."
        if db.execute("SELECT 1 FROM annotation_revisions WHERE asset_id=? AND status='APPROVED'",(identifier,)).fetchone():
            return "Подтверждённое изображение защищено от удаления."
        if db.execute("SELECT 1 FROM assets WHERE parent_id=?",(identifier,)).fetchone():
            return "У изображения есть зависимые материалы."
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='semantic_outbox'").fetchone():
            if db.execute("SELECT 1 FROM semantic_outbox WHERE asset_id=?",(identifier,)).fetchone():
                return "Изображение связано с пакетом отправки."
        if db.execute("SELECT 1 FROM desktop_jobs WHERE state='RUNNING'").fetchone():
            return "Дождитесь завершения текущей операции."
        rev=latest_revision(db,identifier)
        if rev is None or rev["status"]!="DRAFT":
            return "Удалять можно только локальные черновики."
        return None

    def discard_derivative_reason(self,identifier):
        with transaction(self.db_path) as db:
            return self._discard_derivative_reason(db,self._asset(db,identifier))

    def discard_derivative(self,identifier,expected):
        """Remove a never-approved SARA draft from the active workspace.
        Keep all bytes and immutable lineage; never purge or cascade.
        """
        if not self.lock.is_locked:raise PermissionError("Workspace lock required")
        with transaction(self.db_path,write=True) as db:
            asset=self._asset(db,identifier)
            rev=self._expect(db,asset,expected)
            reason=self._discard_derivative_reason(db,asset)
            if reason:raise ValueError(reason)
            db.execute("INSERT INTO discarded_derivatives VALUES (?,?,?)",
                       (identifier,rev["revision"],utc_now()))
            return asset["parent_id"]

    @staticmethod
    def _discard_asset_reason(db,asset):
        if asset["kind"]!="CANONICAL_IMAGE" or asset["parent_id"] is not None or asset["source_format"]=="VIDEO_FRAME":
            return "Можно убрать только исходное загруженное фото; кадры и производные защищены."
        if not asset["source_id"].startswith("source-"):
            return "Можно убрать только фото, импортированное с этого устройства."
        if db.execute("SELECT 1 FROM annotation_revisions WHERE asset_id=? AND status='APPROVED'",(asset["id"],)).fetchone():
            return "Подтверждённое изображение защищено от удаления."
        if db.execute("SELECT 1 FROM assets WHERE parent_id=?",(asset["id"],)).fetchone():
            return "У изображения есть зависимые материалы."
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='semantic_outbox'").fetchone():
            if db.execute("SELECT 1 FROM semantic_outbox WHERE asset_id=?",(asset["id"],)).fetchone():
                return "Изображение связано с пакетом отправки."
        if db.execute("SELECT 1 FROM desktop_jobs WHERE state='RUNNING'").fetchone():
            return "Дождитесь завершения текущей операции."
        rev=latest_revision(db,asset["id"])
        if rev is None or rev["status"]!="DRAFT":
            return "Убирать можно только локальные черновики."
        return None

    def discard_asset_reason(self,identifier):
        with transaction(self.db_path) as db:
            return self._discard_asset_reason(db,self._asset(db,identifier))

    def discard_asset(self,identifier,expected):
        """Hide a local imported image draft while preserving its bytes and history."""
        if not self.lock.is_locked:raise PermissionError("Workspace lock required")
        with transaction(self.db_path,write=True) as db:
            asset=self._asset(db,identifier)
            rev=self._expect(db,asset,expected)
            reason=self._discard_asset_reason(db,asset)
            if reason:raise ValueError(reason)
            db.execute("INSERT INTO discarded_assets VALUES (?,?,?)",
                       (identifier,rev["revision"],utc_now()))
            return None

    def get_asset(self, identifier):
        with transaction(self.db_path) as db:
            return self._current(db, self._asset(db, identifier, metadata_only=True))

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
                return self.content.store.read(sha,expected_size=len(image))
            # A SQLite-only backup may be restored without the mirror.
            return image

    def import_file(self, path: Path, *, before_commit=lambda: None, on_import=None):
        path = Path(path)
        from .storage_inventory import require_ingest_capacity
        require_ingest_capacity(self.workspace,estimated_bytes=3*min(path.stat().st_size,MAX_BYTES+1))
        with path.open("rb") as src:
            data = src.read(MAX_BYTES + 1)
        decoded = import_image(data)
        from .storage_budget import sqlite_write_budget
        sqlite_write_budget(self.workspace,len(decoded["source"]),len(decoded["canonical"]))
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
            if on_import is not None:
                on_import(db, identifier, decoded["sourceSha256"])
            return self._current(db, self._asset(db, identifier, metadata_only=True))

    def import_video(self, path: Path, interval_seconds: int, *, checkpoint=lambda: None,
                     progress=lambda message: None, before_commit=lambda: None, on_import=None):
        """Stage one video and publish all selected canonical frames atomically."""
        if isinstance(interval_seconds, bool) or not isinstance(interval_seconds, int) or not 1 <= interval_seconds <= 600:
            raise VideoError("Интервал должен быть от 1 до 600 секунд")
        path = Path(path)
        from .storage_inventory import require_ingest_capacity
        size=path.stat().st_size
        require_ingest_capacity(self.workspace,estimated_bytes=2*size)
        from .storage_budget import sqlite_write_budget,video_temp_budget
        from .video import MAX_OUTPUT_BYTES,MAX_SOURCE_BYTES
        if not 0<size<=MAX_SOURCE_BYTES:raise VideoError("Invalid source video size")
        video_temp_budget(Path(tempfile.gettempdir()),size,MAX_OUTPUT_BYTES)
        with tempfile.TemporaryDirectory(prefix="mlf-video-") as temporary:
            snapshot, sha, size = stage_video(path, Path(temporary), checkpoint=checkpoint, progress=progress)
            plan = extract_frames(snapshot, sha, size, interval_seconds * 1_000_000,
                                  checkpoint=checkpoint, progress=progress)
            checkpoint()
            # Bound frame expansion before the write transaction. PNG re-encoding
            # may differ; use raw RGBA pixels plus conservative PNG overhead.
            frame_bound=5*plan.source_width*plan.source_height+65536
            sqlite_write_budget(self.workspace,size,sum(p.stat().st_size for p in plan.output_files),
                                len(plan.output_files)*frame_bound)
            video_id = str(uuid.uuid4())
            video_meta = {"sourceVideoId": video_id, "sourceVideoSha256": sha, "sourceSizeBytes": size,
                          "streamIndex": plan.stream_index, "sourceWidth": plan.source_width,
                          "sourceHeight": plan.source_height, "sourceStreamStartPts": str(plan.stream_start_pts),
                          "timeBaseNumerator": plan.time_base_num, "timeBaseDenominator": plan.time_base_den,
                          "displayRotation": plan.display_rotation, "sampleAspectRatio": plan.sample_aspect_ratio,
                          "ffmpegVersion": plan.ffmpeg_version, "ffprobeVersion": plan.ffprobe_version,
                          "selectionMethod": "FIXED_INTERVAL", "intervalUs": str(plan.interval_us)}
            before_commit()
            with transaction(self.db_path, write=True) as db:
                previous = db.execute("SELECT group_id FROM video_sources WHERE project_id=? AND source_sha=? LIMIT 1",
                                      (PROJECT_ID, sha)).fetchone()
                group = previous["group_id"] if previous else f"group-video-{video_id}"
                cursor = db.execute("""INSERT INTO video_sources
                    (id,project_id,name,source_sha,size_bytes,group_id,container,codec,metadata_json,source_blob,created_at)
                    VALUES (?,?,?,?,?,?,?,?,?,zeroblob(?),?)""",
                    (video_id, PROJECT_ID, path.name[:200], sha, size, group, plan.container, plan.codec,
                     json.dumps(video_meta, ensure_ascii=False), size, utc_now()))
                copied = hashlib.sha256()
                with db.blobopen("video_sources", "source_blob", cursor.lastrowid, readonly=False) as blob, snapshot.open("rb") as source:
                    while True:
                        chunk = source.read(CHUNK)
                        if not chunk:
                            break
                        copied.update(chunk)
                        blob.write(chunk)
                if copied.hexdigest() != sha:
                    raise VideoError("Контрольная сумма исходного видео изменилась")
                imported = []
                for frame, frame_path in zip(plan.frames, plan.output_files, strict=True):
                    with frame_path.open("rb") as frame_file:
                        frame_bytes = frame_file.read(MAX_BYTES + 1)
                    decoded = import_image(frame_bytes)
                    expected_size = ((plan.source_height, plan.source_width) if plan.display_rotation % 180
                                     else (plan.source_width, plan.source_height))
                    if (decoded["width"], decoded["height"]) != expected_size:
                        raise VideoError("Размер или ориентация кадра не совпадают с метаданными потока")
                    frame_id = str(uuid.uuid4())
                    metadata = {**video_meta, "decodedFrameIndex": frame.index, "sourcePts": str(frame.pts),
                                "relativeTimestampUs": str(frame.relative_us), "timestampStatus": "VERIFIED",
                                "frameSha256": decoded["sourceSha256"],
                                "canonicalSha256": decoded["canonicalSha256"]}
                    label = f"{path.name[:140]} · кадр {frame.index} · {frame.relative_us / 1_000_000:.3f} с"
                    db.execute("""INSERT INTO assets
                        (id,project_id,name,kind,source_id,source_blob,source_sha,source_format,
                         canonical_blob,canonical_sha,width,height,group_id,parent_id,parent_revision,operation,created_at)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (frame_id, PROJECT_ID, label, "CANONICAL_IMAGE", video_id, None, sha, "VIDEO_FRAME",
                         decoded["canonical"], decoded["canonicalSha256"], decoded["width"], decoded["height"],
                         group, None, None, None, utc_now()))
                    db.execute("INSERT INTO video_frames VALUES (?,?,?,?,?,?)",
                               (frame_id, video_id, frame.index, decoded["sourceSha256"], frame_bytes,
                                json.dumps(metadata, ensure_ascii=False)))
                    imported.append(self._current(db, self._asset(db, frame_id, metadata_only=True)))
                if on_import is not None:
                    on_import(db, video_id, sha, imported)
                return imported

    @staticmethod
    def _expect(db, asset, expected):
        rev = latest_revision(db, asset["id"])
        if (rev["revision"] if rev else 0) != expected:
            raise ConflictError("Ревизия изменилась. Изменения не перезаписаны; откройте изображение заново.")
        if rev is not None:
            revision_binding(db, asset["id"], rev["revision"])
        return rev

    @staticmethod
    def _insert_revision(db, asset_id, number, status, objects, actor, disposition=None, attributes=None,*,intent_write=False,iste_chain_write=False,keypoint_iste_ancestor=None):
        # All existing revision writers share this boundary. An intent-bearing
        # asset cannot escape the versioned workflow by appending a legacy row.
        if workspace_schema_family(db) in (8,9) and not intent_write:
            if db.execute("SELECT 1 FROM geometry_intent_evidence WHERE asset_id=? LIMIT 1",(asset_id,)).fetchone():
                raise ValueError("GEOMETRY_INTENT_VERSIONED_SAVE_REQUIRED")
        if workspace_schema_family(db)==9 and db.execute(
                "SELECT 1 FROM iste_revision_evidence WHERE asset_id=? LIMIT 1",(asset_id,)).fetchone():
            if keypoint_iste_ancestor is not None:
                from .training_class_mapping import canonical
                latest=db.execute("""SELECT revision,payload_sha FROM iste_revision_evidence
                    WHERE asset_id=? ORDER BY revision DESC LIMIT 1""",(asset_id,)).fetchone()
                previous=db.execute("SELECT status,objects_json FROM annotation_revisions WHERE asset_id=? AND revision=?",
                                    (asset_id,number-1)).fetchone()
                if not (intent_write and not iste_chain_write and db.in_transaction and status=="DRAFT"
                        and db.execute("PRAGMA user_version").fetchone()[0]==15
                        and type(keypoint_iste_ancestor) is dict
                        and type(keypoint_iste_ancestor.get("revision")) is int
                        and keypoint_iste_ancestor["revision"]<number
                        and tuple(latest)==(keypoint_iste_ancestor["revision"],keypoint_iste_ancestor.get("isteEvidenceSha256"))
                        and previous is not None and previous[0]=="DRAFT"
                        and canonical(json.loads(previous[1]))==canonical(objects)):
                    raise ValueError("KEYPOINT_ISTE_POINT_ONLY_REQUIRED")
            elif not (intent_write and iste_chain_write):
                raise ValueError("ISTE_CHAIN_VERSIONED_SAVE_REQUIRED")
        elif keypoint_iste_ancestor is not None:
            raise ValueError("KEYPOINT_ISTE_ANCESTOR_MISSING")
        db.execute("INSERT INTO annotation_revisions VALUES (?,?,?,?,?,?)",
                   (asset_id, number, status, json.dumps(objects, ensure_ascii=False, allow_nan=False), actor, utc_now()))
        db.execute("INSERT INTO revision_taxonomy VALUES (?,?,?)",(asset_id,number,version(db)))
        record_revision_binding(db, asset_id, number)
        record_disposition(db,asset_id,number,objects,disposition)
        typed_attributes.record(db,asset_id,number,objects,attributes)

    def semantic_attributes(self, identifier):
        with transaction(self.db_path) as db:
            asset = self._asset(db,identifier)
            bound = binding(db,identifier)
            if bound is None: raise ValueError("Project taxonomy required")
            rev = latest_revision(db,identifier)
            snapshot = snapshot_for(db,bound)
            return {"snapshot":snapshot,"labels":json.loads(bound["material_json"]),
                    "revision":rev["revision"] if rev else 0,
                    "objects":json.loads(rev["objects_json"]) if rev else [],
                    "values":typed_attributes.read(db,identifier,rev["revision"],required_record=bool(typed_attributes.definitions(snapshot))) if rev else {"material":{},"instances":{}}}

    def set_semantic_attributes(self, identifier, expected, values):
        with transaction(self.db_path,write=True) as db:
            return self._set_semantic_attributes_in_transaction(db,identifier,expected,values)

    def _set_semantic_attributes_in_transaction(self,db,identifier,expected,values,*,intent_write=False):
        if not db.in_transaction:
            raise ValueError("DRAFT_TRANSACTION_REQUIRED")
        asset = self._asset(db,identifier)
        self.require_project_binding(db,identifier)
        rev = self._expect(db,asset,expected)
        bound = binding(db,identifier)
        if bound is None: raise ValueError("Project taxonomy required")
        objects = json.loads(rev["objects_json"]) if rev else []
        state = image_disposition(db,identifier,expected,objects) if rev else "UNLABELED"
        typed_attributes.check_payload(snapshot_for(db,bound),json.loads(bound["material_json"]),objects,values)
        self._insert_revision(db,identifier,expected+1,"DRAFT",objects,"local-annotator",disposition=state,attributes=values,**({"intent_write":True} if intent_write else {}))
        return self._current(db,asset)

    def save(self, identifier, expected, objects, *, mask_operation=None):
        with transaction(self.db_path, write=True) as db:
            return self._save_draft_in_transaction(db,identifier,expected,objects,mask_operation=mask_operation)

    def _save_draft_in_transaction(self,db,identifier,expected,objects,*,mask_operation=None,intent_write=False,iste_chain_write=False):
        """Existing DRAFT mutation; caller owns the transaction and rollback."""
        if not db.in_transaction:
            raise ValueError("DRAFT_TRANSACTION_REQUIRED")
        if iste_chain_write and not intent_write:
            raise ValueError("ISTE_CHAIN_VERSIONED_SAVE_REQUIRED")
        asset = self._asset(db, identifier)
        self.require_project_binding(db, identifier)
        previous = self._expect(db, asset, expected)
        # RLE is transformer-owned. Only the versioned caller that has
        # independently replayed the ordered evidence may publish a changed
        # RLE representation, including the exact Polygon recovery route.
        old = {item["id"]: item for item in json.loads(previous["objects_json"])} if previous else {}
        for item in objects:
            prior = old.get(item.get("id"))
            if item.get("geometryType") == "MASK":
                # Explicit conversion to canonical raster geometry; validated below.
                continue
            if "maskRle" in item or (prior and "maskRle" in prior):
                if not prior or prior.get("points") != item.get("points") or prior.get("maskRle") != item.get("maskRle"):
                    if not (iste_chain_write and intent_write):
                        raise ValueError("Точную маску нельзя изменить без инструмента редактирования масок")
        checked = validate_objects(copy.deepcopy(objects), asset["width"], asset["height"], labels_for(db, identifier))
        # Task Evidence refresh of identical geometry preserves an explicit
        # negative decision. Changed geometry follows the existing invalidation.
        disposition=image_disposition(db,identifier,expected,checked) if intent_write and previous and checked==list(old.values()) else None
        if intent_write:
            self._insert_revision(db,identifier,expected+1,"DRAFT",checked,"local-annotator",
                                  disposition=disposition,intent_write=True,iste_chain_write=iste_chain_write)
        else:
            self._insert_revision(db,identifier,expected+1,"DRAFT",checked,"local-annotator")
        if mask_operation is not None:
            from .mask_operation_evidence import record
            record(db,asset,expected+1,old,checked,mask_operation)
        return self._current(db, asset)

    def mask_operation_evidence(self,identifier,revision):
        from .mask_operation_evidence import read
        if type(revision)is not int or revision<0:raise ValueError("Invalid revision")
        with transaction(self.db_path) as db:
            self._asset(db,identifier)
            return read(db,identifier,revision)

    def preview_coco_import(self, identifier, expected, raw, reference_png, image_id, category_map):
        from .coco_import_transaction import prepare
        with transaction(self.db_path) as db:
            return prepare(self,db,identifier,expected,raw,reference_png,image_id,category_map)

    def commit_coco_import(self, identifier, expected, raw, reference_png, image_id, category_map,
                           preview_sha, *, confirmed=False, before_commit=lambda: None):
        from .coco_import_transaction import commit
        with transaction(self.db_path,write=True) as db:
            return commit(self,db,identifier,expected,raw,reference_png,image_id,category_map,
                          preview_sha,confirmed,before_commit)

    def coco_import_evidence(self, identifier, revision):
        from .coco_import_transaction import evidence
        with transaction(self.db_path) as db:
            self._asset(db,identifier)
            return evidence(db,identifier,revision)

    # Compatibility fixtures retain historical rendering; Desktop overrides these hooks.
    strict_standardization = False

    def _require_preparation_source(self, db, identifier):
        pass

    def _render_preparation(self, png, recipe):
        return render(png, recipe)

    def _require_prepared_export(self, db):
        pass

    def preparation_policy(self, identifier):
        """Return verified project policy for user choices; commit rechecks in transaction."""
        if not self.strict_standardization:
            return False,None
        from .project_augmentation_policy import pinned
        with transaction(self.db_path) as db:
            bound,policy=pinned(db,identifier)
            return bound is not None,policy

    def _require_preparation_target(self, db, identifier, w, h):
        pass

    def _require_sara_candidate(self, db, identifier, w, h, params):
        pass

    def prepare_image(self, identifier, expected, recipe, *, before_commit=lambda: None, preview_sha=None):
        from .storage_inventory import require_ingest_capacity
        require_ingest_capacity(self.workspace)
        with transaction(self.db_path) as db:
            self.require_project_binding(db, identifier)
            self._require_preparation_source(db, identifier)
        identity,png=self.segmentation_input(identifier)
        if identity.revision!=expected or expected!=0:
            raise ConflictError("Подготовка допускается только до первой ревизии разметки")
        data,(w,h),metadata=self._render_preparation(png,recipe)
        with transaction(self.db_path) as db:
            self._require_preparation_target(db,identifier,w,h)
        from .storage_budget import sqlite_write_budget
        sqlite_write_budget(self.workspace,len(data))
        if preview_sha is not None and metadata["outputSha256"]!=preview_sha:
            raise ConflictError("Результат не совпадает с предпросмотром")
        before_commit()
        with transaction(self.db_path,write=True) as db:
            parent=self._asset(db,identifier)
            self.require_project_binding(db, identifier)
            self._require_preparation_source(db, identifier)
            self._expect(db,parent,expected)
            if parent["canonical_sha"]!=identity.sha256:
                raise ConflictError("Исходное изображение изменилось")
            self._require_preparation_target(db,identifier,w,h)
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
            inherit_binding(db, identifier, child)
            return self._current(db,self._asset(db,child,metadata_only=True))

    def prepare_tiles(self, identifier, expected, size, overlap, *, checkpoint=lambda:None,
                      progress=lambda message:None, before_commit=lambda:None):
        """Atomically create unannotated PREPARE children, preserving source/group identity."""
        from .dimensionality import plan_tiles
        from .preparation import Recipe
        from .storage_budget import sqlite_write_budget
        with transaction(self.db_path) as db:
            self.require_project_binding(db, identifier)
            self._require_preparation_source(db, identifier)
        identity,png=self.segmentation_input(identifier)
        if expected!=0 or identity.revision!=expected:
            raise ConflictError("Tiling is available only before annotation")
        tiles=plan_tiles(identity.width,identity.height,size,overlap)
        if self.strict_standardization and any((tile.width,tile.height)!=(size,size) for tile in tiles):
            raise ValueError("STANDARDIZATION_QUALITY_GATE: TILE_DIMENSION_PROFILE_MISMATCH")
        if len(tiles)<2:
            raise ValueError("Image fits one tile; use Crop/Preparation")
        with transaction(self.db_path) as db:
            for tile in tiles:
                self._require_preparation_target(db,identifier,tile.width,tile.height)
        # Bound both decoded pixel work and encoded staging memory.
        if sum(t.width*t.height for t in tiles)>60_000_000:
            raise ValueError("Tile pixel budget exceeded")
        sqlite_write_budget(self.workspace,sum(t.width*t.height*4 for t in tiles))
        staged=[];total=0
        for i,tile in enumerate(tiles,1):
            checkpoint()
            progress(f"Tiling {i}/{len(tiles)}")
            data,(w,h),metadata=self._render_preparation(png,Recipe(crop=tile.crop))
            total+=len(data)
            if total>128*1024**2:
                raise ValueError("Tile staging limit exceeded (128 MiB)")
            staged.append((tile,data,w,h,metadata))
        checkpoint()
        sqlite_write_budget(self.workspace,total)
        before_commit()
        with transaction(self.db_path,write=True) as db:
            parent=self._asset(db,identifier)
            self.require_project_binding(db,identifier)
            self._expect(db,parent,expected)
            if parent["canonical_sha"]!=identity.sha256:
                raise ConflictError("Source image changed")
            children=[]
            for tile,data,w,h,metadata in staged:
                self._require_preparation_target(db,identifier,w,h)
                child=str(uuid.uuid4())
                db.execute("""INSERT INTO assets
                    (id,project_id,name,kind,source_id,source_blob,source_sha,source_format,
                     canonical_blob,canonical_sha,width,height,group_id,parent_id,parent_revision,operation,created_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (child,PROJECT_ID,parent["name"][:120]+f" · TILE {tile.x},{tile.y}","CANONICAL_IMAGE",
                     parent["source_id"],None,parent["source_sha"],parent["source_format"],data,digest(data),
                     w,h,parent["group_id"],identifier,None,"PREPARE",utc_now()))
                db.execute("INSERT INTO preparation_recipes VALUES (?,?,?)",
                           (child,identifier,json.dumps(metadata,sort_keys=True,allow_nan=False)))
                inherit_binding(db,identifier,child)
                children.append(self._current(db,self._asset(db,child,metadata_only=True)))
            return children

    def segmentation_input(self, identifier):
        with transaction(self.db_path) as db:
            asset = self._asset(db, identifier)
            current = self._current(db, asset)
            png = asset["canonical_blob"]
            if digest(png) != asset["canonical_sha"]:
                raise ValueError("Canonical image checksum mismatch")
            return ImageIdentity(identifier, asset["canonical_sha"], current["revision"],
                                 asset["width"],asset["height"]), png

    def accept_proposal(self, proposal, *, prompts=None, roi=None, prompt_source=None, concept_prompt=None):
        """Explicit acceptance creates a draft only, atomically bound to source and revision."""
        with transaction(self.db_path,write=True) as db:
            return self._accept_proposal_in_transaction(db,proposal,prompts=prompts,roi=roi,prompt_source=prompt_source,concept_prompt=concept_prompt)

    def _accept_proposal_in_transaction(self,db,proposal,*,prompts=None,roi=None,prompt_source=None,concept_prompt=None,intent_write=False):
        if not db.in_transaction:
            raise ValueError("DRAFT_TRANSACTION_REQUIRED")
        if prompt_source not in (None,"SMART_CONTOUR_V2","SMART_CONTOUR_V2_EDITED","SMART_CONTOUR_V2_1","SMART_CONTOUR_V2_1_EDITED") or (prompt_source and prompts is None):
            raise ValueError("Invalid AI prompt source")
        image = proposal.image
        from .concept_segmentation import ConceptBatch,SAM3_MODEL
        if concept_prompt is not None:
            if prompts is not None or roi is not None or prompt_source is not None or proposal.model!=SAM3_MODEL:
                raise ValueError("Invalid concept acceptance contract")
            ConceptBatch(image,proposal.category,proposal.model,proposal.model_sha256,concept_prompt,(proposal,)).validate()
        elif proposal.model==SAM3_MODEL:
            raise ValueError("Concept prompt required for SAM3 acceptance")
        asset = self._asset(db, image.asset_id)
        self.require_project_binding(db, image.asset_id)
        if (asset["canonical_sha"] != image.sha256 or digest(asset["canonical_blob"]) != image.sha256
                or (asset["width"],asset["height"]) != (image.width,image.height)):
            raise ConflictError("Canonical image changed")
        prior = self._expect(db, asset, image.revision)
        if prompts is not None:
            from .segmentation import require_consistent_proposal
            require_consistent_proposal(proposal,prompts)
        if roi is not None:
            from .roi_inference import crop_input
            from .geometry import coco_stats
            from pycocotools import mask as cm
            if prompts is None:raise ValueError("ROI prompts required")
            _,_,_,expected_roi=crop_input(image,asset["canonical_blob"],prompts)
            if roi!=expected_roi:raise ValueError("ROI provenance mismatch")
            l,t,r,b=roi["xyxy"]
            mask=cm.decode(coco_stats(proposal.object(),image.width,image.height)["rle"])
            if (mask.sum()!=mask[t:b,l:r].sum() or any(int(mask[int(y),int(x)])!=label for x,y,label in prompts.points)):
                raise ValueError("ROI mask outside bounds or inconsistent with prompts")
        objects = json.loads(prior["objects_json"]) if prior else []
        obj=proposal.object()
        if prompt_source or concept_prompt is not None:
            from .smart_contour_geometry import polygon_or_rle
            from .geometry import coco_stats
            from pycocotools import mask as cm
            mask=cm.decode(coco_stats(obj,image.width,image.height)["rle"])
            obj=polygon_or_rle(mask,identifier=proposal.proposal_id,category=proposal.category)
        objects.append(obj)
        checked = validate_objects(objects,image.width,image.height,labels_for(db, image.asset_id))
        self._insert_revision(db,image.asset_id,image.revision+1,"DRAFT",checked,"local-annotator",**({"intent_write":True} if intent_write else {}))
        accepted=next(o for o in checked if o["id"]==proposal.proposal_id)
        ai_provenance.record(db,proposal,image.revision+1,accepted,prompts,roi=roi,prompt_source=prompt_source,concept_prompt=concept_prompt)
        return self._current(db,asset)

    def ai_provenance(self, identifier, revision):
        """Local inspection of actual accepted proposals; no inferred legacy provenance."""
        if type(revision) is not int or revision<0:
            raise ValueError("Invalid annotation revision")
        with transaction(self.db_path) as db:
            self._asset(db,identifier)
            return ai_provenance.read(db,identifier,revision)

    def mark_negative(self, identifier, expected):
        """Explicit human decision only; never deletes existing annotation geometry."""
        with transaction(self.db_path,write=True) as db:
            return self._mark_negative_in_transaction(db,identifier,expected)

    def _mark_negative_in_transaction(self,db,identifier,expected,*,intent_write=False):
        if not db.in_transaction:
            raise ValueError("DRAFT_TRANSACTION_REQUIRED")
        asset = self._asset(db,identifier)
        rev = self._expect(db,asset,expected)
        objects = json.loads(rev["objects_json"]) if rev else []
        bound = binding(db,identifier)
        if bound is None or objects:
            raise ValueError("Negative requires bound material with no annotation objects")
        self.require_project_binding(db,identifier)
        validate_disposition(snapshot_for(db,bound),"NEGATIVE",objects)
        self._insert_revision(db,identifier,expected+1,"DRAFT",[],"local-annotator",disposition="NEGATIVE",**({"intent_write":True} if intent_write else {}))
        return self._current(db,asset)

    def approve_mock(self, identifier, expected, *, coverage_confirmed=False, edit_reason=None):
        with transaction(self.db_path, write=True) as db:
            asset = self._asset(db, identifier)
            require_current(db,asset)
            self.require_project_binding(db, identifier)
            rev = self._expect(db, asset, expected)
            if not rev or rev["status"] != "DRAFT":
                raise ValueError("Сначала сохраните черновик, затем подтвердите его локально")
            # A Universal2D evidence-bearing draft must not be promoted by
            # the old path, which cannot carry its task evidence to the reviewer.
            if (db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cv2d_revision_drafts'").fetchone()
                    and db.execute("SELECT 1 FROM cv2d_revision_drafts WHERE asset_id=? AND revision=?",
                                   (identifier,expected)).fetchone()):
                raise ValueError("CV2D_SUBMISSION_CONTRACT_REQUIRED: use the versioned task workflow")
            objects = validate_objects(json.loads(rev["objects_json"]), asset["width"], asset["height"], labels_for(db, identifier))
            disposition = image_disposition(db,identifier,expected,objects)
            if not objects and disposition != "NEGATIVE":
                raise ValueError("Добавьте объект или явно подтвердите отрицательный пример по политике проекта")
            if self.project_scope(db) is not None or binding(db, identifier) is not None:
                from .mock_qc import inspect_revision
                report = inspect_revision(self, identifier, expected, connection=db)
                if not report["preflightPassed"]:
                    raise ValueError("PROJECT_QC_BLOCKED: " + "; ".join(name + ": " + detail for name, state, detail in report["checks"] if state == "FAIL"))
            sara_review=self._sara_coverage_required(db,asset)
            if sara_review and coverage_confirmed is not True:
                raise ValueError("SARA_COVERAGE_REVIEW_REQUIRED: проверьте весь кадр и разметьте новые объекты")
            review_evidence=None
            if sara_review:
                require_inherited_instances(db,asset,objects)
                from .augmentation_replay import verify
                from .sara_review import local_report,evidence
                verify(db,asset)
                review_evidence=evidence(local_report(db,asset,expected,objects),edit_reason)
            if asset["kind"]=="AUGMENTED_IMAGE":
                require_output(db,asset,asset["width"],asset["height"])
            self._insert_revision(db, identifier, expected + 1, "APPROVED", objects,
                                  "mock-local-reviewer-sara-coverage" if sara_review else "mock-local-reviewer", disposition=disposition)
            if review_evidence is not None:
                from .sara_review import record
                record(db,identifier,expected+1,review_evidence)
            return self._current(db, asset)

    @staticmethod
    def _sara_coverage_required(db,asset):
        if asset["operation"]!="ROTATE_AFFINE":return False
        row=db.execute("SELECT recipe_json FROM augmentation_recipes WHERE asset_id=?",(asset["id"],)).fetchone()
        if row is None:raise ValueError("Missing rotation recipe")
        return "sourceAware" in json.loads(row[0])

    def sara_review_info(self,identifier,expected):
        from .sara_review import new_area,local_report
        with transaction(self.db_path) as db:
            asset=self._asset(db,identifier)
            rev=self._expect(db,asset,expected)
            if not self._sara_coverage_required(db,asset) or rev is None:
                raise ValueError("SARA review requires saved derivative")
            recipe=json.loads(db.execute("SELECT recipe_json FROM augmentation_recipes WHERE asset_id=?",(identifier,)).fetchone()[0])
            return new_area(recipe),local_report(db,asset,expected,json.loads(rev["objects_json"]))

    def sara_coverage_required(self,identifier):
        with transaction(self.db_path) as db:
            return self._sara_coverage_required(db,self._asset(db,identifier))

    def augment_parameterized(self,identifier,expected,operation,params,*,before_commit=lambda:None,legacy_expanded=False):
        from .storage_inventory import require_ingest_capacity
        require_ingest_capacity(self.workspace)
        with transaction(self.db_path,write=True) as db:
            asset=self._asset(db,identifier)
            require_current(db,asset)
            self.require_project_binding(db, identifier)
            rev=self._expect(db,asset,expected)
            if not rev or rev["status"]!="APPROVED": raise ValueError("Approval required")
            if image_disposition(db,identifier,expected,json.loads(rev["objects_json"])) == "NEGATIVE":
                raise ValueError("Negative augmentation deferred until dataset split policy")
            if digest(asset["canonical_blob"])!=asset["canonical_sha"]: raise ValueError("Source checksum mismatch")
            if operation=="ROTATE_AFFINE" and asset["kind"]!="CANONICAL_IMAGE":
                raise ValueError("Affine rotation must start from an approved canonical parent")
            require_operation(db,asset,operation,legacy_expanded)
            family=Family(db,asset)
            render_candidate=apply
            if operation=="ROTATE_AFFINE" and not legacy_expanded:
                gate=getattr(self,"_mock_review_gate",None)
                if gate is not None:gate(db,identifier,expected)
                self._require_sara_candidate(db,identifier,asset["width"],asset["height"],params)
                from .sara import renderer
                render_candidate=renderer(db,asset)
            png,objects,w,h,recipe=render_candidate(asset["canonical_blob"],json.loads(rev["objects_json"]),operation,params,labels_for(db, identifier))
            require_output(db,asset,w,h)
            objects=validate_output(png,objects,w,h,labels_for(db,identifier))
            key=family.key(objects,w,h)
            if family.duplicate(key,photometric=is_photometric(operation,params),source_aware="sourceAware" in recipe,png=png,w=w,h=h):
                raise no_variants()
            from .storage_budget import sqlite_write_budget
            sqlite_write_budget(self.workspace,len(png),len(json.dumps(objects).encode("utf-8")))
            child=str(uuid.uuid4())
            before_commit()
            db.execute("""INSERT INTO assets
                (id,project_id,name,kind,source_id,source_blob,source_sha,source_format,
                 canonical_blob,canonical_sha,width,height,group_id,parent_id,parent_revision,operation,created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (child,PROJECT_ID,asset["name"][:160]+" · "+operation,"AUGMENTED_IMAGE",asset["source_id"],None,
                 asset["source_sha"],asset["source_format"],png,digest(png),w,h,asset["group_id"],identifier,expected,operation,utc_now()))
            db.execute("INSERT INTO augmentation_recipes VALUES (?,?)",(child,json.dumps(recipe,sort_keys=True,allow_nan=False)))
            inherit_binding(db, identifier, child)
            attributes=typed_attributes.sara_inheritance(db,identifier,expected,child,objects) if "sourceAware" in recipe else None
            self._insert_revision(db,child,1,"DRAFT",objects,"augmentation",attributes=attributes)
            return self._current(db,self._asset(db,child,metadata_only=True))

    def _rotation_plan(self,db,identifier,expected,profile,step,variants,legacy_expanded=False):
        from .rotation_augmentation import plan
        asset=self._asset(db,identifier)
        require_current(db,asset)
        self.require_project_binding(db,identifier)
        rev=self._expect(db,asset,expected)
        if asset["kind"]!="CANONICAL_IMAGE" or not rev or rev["status"]!="APPROVED":
            raise ValueError("Approved canonical parent required")
        objects=json.loads(rev["objects_json"])
        if image_disposition(db,identifier,expected,objects)!="ANNOTATED":
            raise ValueError("Positive approved annotation required")
        if digest(asset["canonical_blob"])!=asset["canonical_sha"]:
            raise ValueError("Source checksum mismatch")
        require_operation(db,asset,"ROTATE_AFFINE",legacy_expanded)
        render_candidate=apply
        if not legacy_expanded:
            gate=getattr(self,"_mock_review_gate",None)
            if gate is not None:gate(db,identifier,expected)
            from .sara import renderer
            render_candidate=renderer(db,asset)
        p=plan(asset["width"],asset["height"],len(objects),profile,step=step,variants=variants,fixed_canvas=not legacy_expanded)
        p["mode"]="LEGACY_EXPAND" if legacy_expanded else "SARA"
        if not legacy_expanded:
            for params in p["entries"]:
                self._require_sara_candidate(db,identifier,asset["width"],asset["height"],params)
        return asset,objects,p,render_candidate

    def preview_rotation_profile(self,identifier,expected,profile,*,step=None,variants=None,legacy_expanded=False):
        with transaction(self.db_path) as db:
            _,_,plan,_=self._rotation_plan(db,identifier,expected,profile,step,variants,legacy_expanded)
            return plan

    def preview_rotation_sample(self,identifier,expected,profile,*,step=None,variants=None,legacy_expanded=False):
        from .rotation_augmentation import preview_thumbnails
        with transaction(self.db_path) as db:
            asset,objects,plan,render_candidate=self._rotation_plan(db,identifier,expected,profile,step,variants,legacy_expanded)
            labels=labels_for(db,identifier)
            png=asset["canonical_blob"]
        params=next((p for p in plan["entries"] if p["degrees"] and p["photometric"]),
                    next(p for p in plan["entries"] if p["degrees"]))
        data,changed,w,h,recipe=render_candidate(png,objects,"ROTATE_AFFINE",params,labels)
        raw,overlay=preview_thumbnails(data,changed,w,h)
        return {"plan":plan,"parameters":params,"size":[w,h],"image":raw,"overlay":overlay,
                "geometryChanges":recipe["geometryChanges"]}

    def inspect_rotation_profile(self,identifier,expected,profile,*,step=None,variants=None,checkpoint=lambda:None,legacy_expanded=False):
        from .material_preflight import inspect
        with transaction(self.db_path) as db:
            asset,objects,plan,render_candidate=self._rotation_plan(db,identifier,expected,profile,step,variants,legacy_expanded)
            report,confirmation,sample=inspect(db,asset,expected,objects,plan,labels_for(db,identifier),checkpoint,render_candidate=render_candidate)
            return {"plan":plan,"report":report,"confirmationToken":confirmation,"sample":sample}

    def augment_rotation_profile(self,identifier,expected,profile,*,step=None,variants=None,confirmation_token=None,checkpoint=lambda:None,before_commit=lambda:None,legacy_expanded=False):
        from .rotation_augmentation import MAX_ENCODED_BYTES
        from .storage_budget import sqlite_write_budget
        with transaction(self.db_path,write=True) as db:
            asset,objects,plan,render_candidate=self._rotation_plan(db,identifier,expected,profile,step,variants,legacy_expanded)
            sqlite_write_budget(self.workspace,plan["estimatedBytes"])
            if confirmation_token is not None:
                from .material_preflight import inspect
                report,actual,_=inspect(db,asset,expected,objects,plan,labels_for(db,identifier),checkpoint,render_candidate=render_candidate)
                if actual!=confirmation_token:raise ConflictError("Augmentation preflight changed; review the plan again")
                plan["entries"]=[r["parameters"] for r in report["entries"] if r["status"]=="ADMITTED"]
                if not plan["entries"]:raise ValueError("No safe unique augmentation variants")
            family=Family(db,asset,checkpoint=checkpoint)
            results=[];used=0;labels=labels_for(db,identifier)
            for params in plan["entries"]:
                checkpoint()
                png,changed,w,h,recipe=render_candidate(asset["canonical_blob"],objects,"ROTATE_AFFINE",params,labels)
                require_output(db,asset,w,h)
                changed=validate_output(png,changed,w,h,labels)
                key=family.key(changed,w,h)
                if family.duplicate(key,photometric=is_photometric("ROTATE_AFFINE",params),source_aware="sourceAware" in recipe,png=png,w=w,h=h):
                    continue
                raw=json.dumps(changed,allow_nan=False).encode("utf-8")
                recipe_raw=json.dumps(recipe,sort_keys=True,allow_nan=False)
                used+=len(png)+len(raw)+len(recipe_raw.encode("utf-8"))
                if used>MAX_ENCODED_BYTES:raise ValueError("Encoded rotation batch exceeds 256 MiB")
                sqlite_write_budget(self.workspace,len(png),len(raw),len(recipe_raw.encode("utf-8")))
                child=str(uuid.uuid4())
                db.execute("""INSERT INTO assets
                    (id,project_id,name,kind,source_id,source_blob,source_sha,source_format,
                     canonical_blob,canonical_sha,width,height,group_id,parent_id,parent_revision,operation,created_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (child,PROJECT_ID,asset["name"][:140]+" · "+str(params["degrees"])+"°","AUGMENTED_IMAGE",asset["source_id"],None,
                     asset["source_sha"],asset["source_format"],png,digest(png),w,h,asset["group_id"],identifier,expected,"ROTATE_AFFINE",utc_now()))
                db.execute("INSERT INTO augmentation_recipes VALUES (?,?)",(child,recipe_raw))
                inherit_binding(db,identifier,child)
                attributes=typed_attributes.sara_inheritance(db,identifier,expected,child,changed) if "sourceAware" in recipe else None
                self._insert_revision(db,child,1,"DRAFT",changed,"augmentation",attributes=attributes)
                family.remember(key,child,w,h,digest(png))
                results.append(self._current(db,self._asset(db,child,metadata_only=True)))
            if not results:raise no_variants()
            before_commit()
            return results

    def augment(self, identifier, expected, operation):
        return self.augment_batch(identifier,expected,[operation])[0]

    def augment_batch(self,identifier,expected,operations,*,checkpoint=lambda:None,before_commit=lambda:None):
        from .storage_inventory import require_ingest_capacity
        require_ingest_capacity(self.workspace)
        operations=list(operations)
        if not operations or len(operations)>len(OPERATIONS) or len(set(operations))!=len(operations) or any(o not in OPERATIONS for o in operations):
            raise ValueError("Invalid or duplicate augmentation operations")
        with transaction(self.db_path,write=True) as db:
            asset=self._asset(db,identifier)
            require_current(db,asset)
            self.require_project_binding(db, identifier)
            rev=self._expect(db,asset,expected)
            if not rev or rev["status"]!="APPROVED":
                raise ValueError("Аугментация возможна после локального подтверждения разметки")
            if image_disposition(db,identifier,expected,json.loads(rev["objects_json"])) == "NEGATIVE":
                raise ValueError("Negative augmentation deferred until dataset split policy")
            if digest(asset["canonical_blob"])!=asset["canonical_sha"]:
                raise ValueError("Исходное изображение повреждено")
            from .storage_budget import sqlite_write_budget
            sqlite_write_budget(self.workspace,len(operations)*(5*asset["width"]*asset["height"]+65536+len(rev["objects_json"].encode("utf-8"))))
            family=Family(db,asset,checkpoint=checkpoint)
            results=[]
            for operation in operations:
                checkpoint()
                changed, width, height = transform_objects(json.loads(rev["objects_json"]),
                                                           asset["width"], asset["height"], operation, labels_for(db, identifier))
                require_output(db,asset,width,height)
                key=family.key(changed,width,height)
                if family.duplicate(key):continue
                png = transpose_png(asset["canonical_blob"], OPERATIONS[operation][1])
                changed=validate_output(png,changed,width,height,labels_for(db,identifier))
                sqlite_write_budget(self.workspace,len(png),len(json.dumps(changed).encode("utf-8")))
                child = str(uuid.uuid4())
                db.execute("""INSERT INTO assets
                    (id,project_id,name,kind,source_id,source_blob,source_sha,source_format,
                     canonical_blob,canonical_sha,width,height,group_id,parent_id,parent_revision,operation,created_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (child, PROJECT_ID, f"{asset['name']} · {OPERATIONS[operation][0]}", "AUGMENTED_IMAGE",
                     asset["source_id"], None, asset["source_sha"], asset["source_format"], png, digest(png),
                     width, height, asset["group_id"], identifier, rev["revision"], operation, utc_now()))
                inherit_binding(db, identifier, child)
                self._insert_revision(db, child, 1, "DRAFT", changed, "augmentation")
                family.remember(key,child,width,height,digest(png))
                results.append(self._current(db, self._asset(db, child, metadata_only=True)))
            if not results:raise no_variants()
            before_commit()
            return results

    def export_counts(self):
        with transaction(self.db_path) as db:
            total, approved = db.execute("""SELECT count(*), coalesce(sum(CASE WHEN
                (SELECT status FROM annotation_revisions r WHERE r.asset_id=a.id ORDER BY revision DESC LIMIT 1)
                = 'APPROVED' THEN 1 ELSE 0 END),0) FROM assets a WHERE project_id=?
                AND NOT EXISTS (SELECT 1 FROM discarded_derivatives d WHERE d.asset_id=a.id)
                AND NOT EXISTS (SELECT 1 FROM discarded_assets x WHERE x.asset_id=a.id)""", (PROJECT_ID,)).fetchone()
            for asset in db.execute("""SELECT id,project_id,kind,parent_id,parent_revision,group_id,source_id,source_sha
                    FROM assets WHERE project_id=? AND kind='AUGMENTED_IMAGE' AND
                    (SELECT status FROM annotation_revisions WHERE asset_id=assets.id ORDER BY revision DESC LIMIT 1)='APPROVED'""",(PROJECT_ID,)):
                if stale_reason(db,asset):approved-=1
            return approved, total - approved

    def export_bytes(self):
        with transaction(self.db_path) as db:
            self.require_legacy_workflow(db)
            self._require_prepared_export(db)
            stale=[]
            approved, skipped, _ = collect_snapshot(db, PROJECT_ID,stale_excluded=stale)
            return build_dataset(PROJECT_ID, approved, skipped, catalog(db),stale_count=len(stale))

    def write_dataset_file(self, path, *, checkpoint=lambda:None):
        """Internal writer for an already-owned empty temporary file."""
        from .storage_inventory import require_ingest_capacity
        path=Path(path)
        with transaction(self.db_path) as db:
            self.require_legacy_workflow(db)
            self._require_prepared_export(db)
            stale=[]
            approved,skipped,_=collect_snapshot(db,PROJECT_ID,metadata_only=True,checkpoint=checkpoint,stale_excluded=stale)
            require_ingest_capacity(path.parent,estimated_bytes=sum(a["canonical_size"] for a,_,_ in approved)+128*1024**2)
            from .retention import file_stat
            if file_stat(path).st_size!=0:raise ValueError("Dataset writer requires empty owned temporary file")
            with path.open("r+b") as out:
                if os.fstat(out.fileno()).st_size!=0:raise ValueError("Dataset temporary file changed")
                build_dataset(PROJECT_ID,approved,skipped,catalog(db),output=out,db=db,checkpoint=checkpoint,stale_count=len(stale))
                out.flush();os.fsync(out.fileno())

    def export_to(self,path,*,checkpoint=lambda:None,before_commit=lambda:None):
        from .protected_paths import publish_new
        path=self._external_destination(path)
        fd,temporary=tempfile.mkstemp(prefix=".mlf-export-",dir=path.parent)
        os.close(fd)
        try:
            self.write_dataset_file(temporary,checkpoint=checkpoint)
            before_commit()
            publish_new(temporary,self._external_destination(path))
        finally:Path(temporary).unlink(missing_ok=True)

    def mock_submit(self, idempotency_key: str | None = None):
        if idempotency_key is not None and (not idempotency_key or len(idempotency_key) > 128):
            raise ValueError("Некорректный ключ операции")
        with transaction(self.db_path, write=True) as db:
            self.require_legacy_workflow(db)
            self._require_prepared_export(db)
            stale=[]
            approved, skipped, fingerprint = collect_snapshot(db, PROJECT_ID,metadata_only=True,stale_excluded=stale)
            # A repeated UI submit of the same immutable snapshot reuses its receipt.
            if idempotency_key is None:
                idempotency_key = "snapshot:" + fingerprint
            stored = db.execute("SELECT rowid,snapshot_hash,receipt FROM mock_submissions WHERE project_id=? AND idempotency_key=?",
                                (PROJECT_ID, idempotency_key)).fetchone()
            if stored:
                if stored["snapshot_hash"] != fingerprint:
                    raise ConflictError("Этот ключ уже использован для другого набора данных")
                if not verify_legacy_mock_archive(db,stored["rowid"]):
                    raise ValueError("LEGACY_MOCK_ARCHIVE_UNVERIFIED: historical receipt has no independent SHA-256")
                return json.loads(stored["receipt"])
            from .storage_inventory import require_ingest_capacity
            from .storage_budget import sqlite_write_budget
            require_ingest_capacity(self.workspace,estimated_bytes=3*sum(a["canonical_size"] for a,_,_ in approved)+128*1024**2)
            with tempfile.TemporaryFile(dir=self.workspace) as archive:
                build_dataset(PROJECT_ID,approved,skipped,catalog(db),output=archive,db=db,stale_count=len(stale))
                size=archive.tell()
                # SQLite's BLOB limit is finite; do not attempt an oversized insert.
                if size>MAX_MOCK_ARCHIVE_BYTES:raise ValueError("MOCK archive exceeds 512 MiB; export to file instead")
                sqlite_write_budget(self.workspace,size)
                receipt = {"mode": "MOCK", "status": "MOCK_ACCEPTED", "receiptId": str(uuid.uuid4()),
                           "createdAt": utc_now(), "includedImages": len(approved), "excludedDrafts": skipped-len(stale), "excludedStaleAugmentations":len(stale)}
                sha=hashlib.sha256()
                archive.seek(0)
                while chunk:=archive.read(1024*1024):sha.update(chunk)
                migrate_mock_archive_digest(db)
                cursor=db.execute("""INSERT INTO mock_submissions
                    (project_id,idempotency_key,snapshot_hash,receipt,archive,created_at,archive_sha)
                    VALUES (?,?,?,?,zeroblob(?),?,?)""",(PROJECT_ID,idempotency_key,
                    fingerprint,json.dumps(receipt,ensure_ascii=False),size,receipt["createdAt"],sha.hexdigest()))
                archive.seek(0)
                with db.blobopen("mock_submissions","archive",cursor.lastrowid,readonly=False) as blob:
                    while chunk:=archive.read(1024*1024):blob.write(chunk)
                verify_legacy_mock_archive(db,cursor.lastrowid)
                return receipt

    def _external_destination(self, path: Path, *, suffix=".zip") -> Path:
        from .protected_paths import external_destination
        return external_destination(path,roots=self.protected_roots,suffix=suffix)

    def write_export(self, path: Path, data: bytes, *, before_commit=lambda: None):
        from .protected_paths import publish_new
        from .storage_inventory import require_ingest_capacity
        path = self._external_destination(path)
        require_ingest_capacity(path.parent,estimated_bytes=len(data))
        fd, temporary = tempfile.mkstemp(prefix=".mlf-export-", dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as out:
                out.write(data)
                out.flush()
                os.fsync(out.fileno())
            before_commit()
            publish_new(temporary,self._external_destination(path))
        finally:
            Path(temporary).unlink(missing_ok=True)

    def backup_workspace(self, path: Path):
        """Consistent SQLite backup, including committed WAL data; no raw file copy."""
        from .protected_paths import publish_new
        from .storage_inventory import require_ingest_capacity
        path = self._external_destination(path,suffix=".sqlite3")
        with transaction(self.db_path) as db:
            logical=db.execute("PRAGMA page_count").fetchone()[0]*db.execute("PRAGMA page_size").fetchone()[0]
        require_ingest_capacity(path.parent,estimated_bytes=2*logical)
        fd, temporary = tempfile.mkstemp(prefix=".mlf-backup-", dir=path.parent)
        os.close(fd)
        try:
            with transaction(self.db_path) as source:
                target = sqlite3.connect(temporary)
                try:
                    source.backup(target)
                    if target.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or target.execute("PRAGMA foreign_key_check").fetchone() is not None:
                        raise ValueError("Резервная копия не прошла проверку целостности")
                    target.execute("PRAGMA journal_mode=DELETE")
                    from .workspace_restore import verify_database
                    verify_database(target,allow_candidate_v8=True,allow_candidate_v9=True)
                finally:
                    target.close()
            with open(temporary, "r+b") as result:
                os.fsync(result.fileno())
            publish_new(temporary,self._external_destination(path,suffix=".sqlite3"))
        finally:
            Path(temporary).unlink(missing_ok=True)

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
        if not self.lock.is_locked:
            raise PermissionError("Workspace lock required")
        return self.content.mirror(checkpoint=checkpoint,progress=progress)


class DesktopStudio(Studio):
    """Production desktop creation boundary: SARA is the only augmentation.

    Studio retains compatibility operations for historical standalone
    engineering fixtures; neither application launcher instantiates it.
    Historical recipes remain readable/replayable without generating new
    legacy material in the desktop product.
    """
    strict_standardization = True

    def _require_preparation_source(self, db, identifier):
        from .standardization import require_original
        require_original(db,self._asset(db,identifier))

    def _render_preparation(self, png, recipe):
        from .standardization import render_strict
        return render_strict(png,recipe)

    def _require_preparation_target(self, db, identifier, w, h):
        from .project_augmentation_policy import require_target
        require_target(db,identifier,w,h)

    def _require_sara_candidate(self, db, identifier, w, h, params):
        from .project_augmentation_policy import require_candidate
        require_candidate(db,identifier,w,h,params,creation=True)

    @staticmethod
    def _insert_revision(db, asset_id, number, status, objects, actor, disposition=None, attributes=None,*,intent_write=False,iste_chain_write=False,keypoint_iste_ancestor=None):
        from .standardization import require_prepared
        require_prepared(db,Studio._asset(db,asset_id))
        return Studio._insert_revision(db,asset_id,number,status,objects,actor,disposition=disposition,
                                       attributes=attributes,intent_write=intent_write,iste_chain_write=iste_chain_write,
                                       keypoint_iste_ancestor=keypoint_iste_ancestor)

    def _require_prepared_export(self, db):
        from .standardization import require_prepared
        for row in db.execute("""SELECT id FROM assets WHERE project_id=? AND operation='PREPARE'
                AND (SELECT status FROM annotation_revisions WHERE asset_id=assets.id ORDER BY revision DESC LIMIT 1)='APPROVED'""",(PROJECT_ID,)):
            require_prepared(db,self._asset(db,row["id"]))

    @staticmethod
    def _require_sara(operation="ROTATE_AFFINE",legacy_expanded=False):
        if operation!="ROTATE_AFFINE" or legacy_expanded:
            raise ValueError("SARA_ONLY: доступна только Source-Aware ROI Augmentation")

    def augment_parameterized(self,identifier,expected,operation,params,*,before_commit=lambda:None,legacy_expanded=False):
        self._require_sara(operation,legacy_expanded)
        return super().augment_parameterized(identifier,expected,operation,params,before_commit=before_commit)

    def _rotation_plan(self,db,identifier,expected,profile,step,variants,legacy_expanded=False):
        self._require_sara(legacy_expanded=legacy_expanded)
        return super()._rotation_plan(db,identifier,expected,profile,step,variants)

    def augment(self,identifier,expected,operation):
        raise ValueError("SARA_ONLY: используйте профиль SARA")

    def augment_batch(self,identifier,expected,operations,*,checkpoint=lambda:None,before_commit=lambda:None):
        raise ValueError("SARA_ONLY: используйте профиль SARA")
