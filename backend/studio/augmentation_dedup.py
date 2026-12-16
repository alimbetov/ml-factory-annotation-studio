"""Exact, revision-scoped augmentation deduplication.

Never deduplicate independent sources, compare only current descendants of a
single canonical root revision. Geometry is the multiset of class + canonical
COCO mask, including dimensions and multiplicity, not IDs or polygon ordering.
SARA and photometric variants require equal decoded pixels to be duplicates.
Legacy fixture transforms keep their historical geometry-only contract.
All admission runs under the caller's SQLite write transaction.
"""
import io
import json
import hashlib
import numpy as np
from PIL import Image
from pycocotools import mask as cm
from .db import latest_revision
from .geometry import coco_stats
from .images import digest
from .augmentation_lineage import require_current

PHOTO={"BRIGHTNESS","CONTRAST","GAMMA","SATURATION","GAUSSIAN_BLUR","GAUSSIAN_NOISE"}
MAX_FAMILY=512
MAX_MASK_PIXELS=480_000_000
MAX_IMAGE_PIXELS=240_000_000

class DuplicateAugmentation(ValueError):
    pass

def is_photometric(operation,params=None):
    return operation in PHOTO or (operation=="ROTATE_AFFINE" and bool((params or {}).get("photometric")))

def geometry_key(objects,w,h):
    masks=[]
    for obj in objects:
        mask=cm.decode(coco_stats(obj,w,h)["rle"])
        canonical=cm.encode(np.asfortranarray(mask,dtype=np.uint8))
        masks.append((obj["categoryId"],digest(canonical["counts"])))
    return digest(json.dumps([w,h,sorted(masks)],separators=(",",":"),ensure_ascii=False).encode("utf-8"))

def pixel_key(png,w,h):
    with Image.open(io.BytesIO(png)) as im:
        if im.format!="PNG" or im.size!=(w,h):raise ValueError("Invalid canonical image in augmentation family")
        raw=im.convert("RGBA").tobytes()
    return hashlib.sha256(raw).hexdigest()

class Family:
    def __init__(self,db,asset,*,checkpoint=lambda:None):
        self.db=db;self.by_geometry={};self.pixel_cache={};self.mask_pixels=0;self.image_pixels=0;self.near_rows=[]
        self.checkpoint=checkpoint
        root=asset
        # Caller already checked lineage, but do not trust direct invocations.
        require_current(db,asset)
        while root["kind"]=="AUGMENTED_IMAGE":
            root=db.execute("SELECT id,project_id,kind,parent_id,parent_revision,source_id,source_sha,group_id,width,height,canonical_sha FROM assets WHERE id=?",(root["parent_id"],)).fetchone()
        self.root=root["id"]
        pending=[root];count=0
        while pending:
            self.checkpoint();a=pending.pop();count+=1
            if count>MAX_FAMILY:raise ValueError("Augmentation dedup family exceeds 512 assets")
            rev=latest_revision(db,a["id"])
            if rev is None:raise ValueError("Missing augmentation family revision")
            objects=json.loads(rev["objects_json"])
            if objects:
                self.remember(self.key(objects,a["width"],a["height"]),a["id"],a["width"],a["height"],a["canonical_sha"])
                self.near_rows.append((a["id"],a["width"],a["height"],objects))
            # Preserve immutable generated geometry as well as current edits.
            # The root revision and parent edge are already fixed by traversal.
            if a["kind"]=="AUGMENTED_IMAGE":
                recipe=db.execute("SELECT recipe_json FROM augmentation_recipes WHERE asset_id=?",(a["id"],)).fetchone()
                if recipe is not None and "sourceAware" in json.loads(recipe[0]):
                    first=db.execute("SELECT objects_json,actor,status FROM annotation_revisions WHERE asset_id=? AND revision=1",(a["id"],)).fetchone()
                    if first is None or first["actor"]!="augmentation" or first["status"]!="DRAFT":
                        raise ValueError("Missing immutable SARA generation")
                    initial=json.loads(first["objects_json"])
                    if initial!=objects:
                        self.remember(self.key(initial,a["width"],a["height"]),a["id"],a["width"],a["height"],a["canonical_sha"])
            if rev["status"]=="APPROVED":
                rows=db.execute("""SELECT id,project_id,kind,parent_id,parent_revision,source_id,source_sha,group_id,width,height,canonical_sha
                    FROM assets WHERE project_id=? AND parent_id=? AND parent_revision=? AND kind='AUGMENTED_IMAGE'
                    AND NOT EXISTS (SELECT 1 FROM discarded_derivatives d WHERE d.asset_id=assets.id)
                    AND NOT EXISTS (SELECT 1 FROM discarded_assets x WHERE x.asset_id=assets.id)
                    ORDER BY id LIMIT ?""",(a["project_id"],a["id"],rev["revision"],MAX_FAMILY+1)).fetchall()
                if len(rows)+len(pending)+count>MAX_FAMILY:raise ValueError("Augmentation dedup family exceeds 512 assets")
                for child in rows:
                    if child["group_id"]!=root["group_id"] or child["source_id"]!=root["source_id"] or child["source_sha"]!=root["source_sha"]:
                        raise ValueError("Invalid augmentation family identity")
                pending.extend(rows)
    def key(self,objects,w,h):
        self.mask_pixels+=w*h*len(objects)
        if self.mask_pixels>MAX_MASK_PIXELS:raise ValueError("Augmentation dedup mask work budget exceeded")
        return geometry_key(objects,w,h)
    def remember(self,key,identifier,w,h,sha):
        self.by_geometry.setdefault(key,[]).append((identifier,w,h,sha))
    def _pixel(self,png,w,h):
        self.image_pixels+=w*h
        if self.image_pixels>MAX_IMAGE_PIXELS:raise ValueError("Augmentation dedup image work budget exceeded")
        return pixel_key(png,w,h)
    def remember_transient(self,key,identifier,w,h,png,objects):
        self.remember(key,identifier,w,h,digest(png))
        self.pixel_cache[identifier]=self._pixel(png,w,h)
        self.near_rows.append((identifier,w,h,objects))
    def near(self,objects,w,h):
        # Advisory only: stable instance identities and equal canvas, no
        # resizing/alignment or global matching. Bound comparisons.
        index={o["id"]:o for o in objects}
        candidates=[]
        for identifier,ow,oh,other in self.near_rows:
            if (ow,oh)!=(w,h) or len(other)!=len(objects):continue
            if any(o["id"] not in index or index[o["id"]]["categoryId"]!=o["categoryId"] for o in other):continue
            candidates.append((identifier,other))
        if len(candidates)*len(objects)>2048:return {"status":"NOT_MEASURED","reason":"comparison budget"}
        if not candidates:return {"status":"NO_MATCH"}
        masks={k:coco_stats(v,w,h)["rle"] for k,v in index.items()}
        best=0;match=None
        for identifier,other in candidates:
            self.checkpoint()
            score=min(float(cm.iou([masks[o["id"]]],[coco_stats(o,w,h)["rle"]],[0])[0,0]) for o in other)
            if score>best:best=score;match=identifier
        return {"status":"NEAR_DUPLICATE" if best>=.95 else "NO_MATCH","minimumInstanceIoU":best,"match":match}
    def duplicate(self,key,*,photometric=False,source_aware=False,png=None,w=None,h=None):
        rows=self.by_geometry.get(key,[])
        if not rows:return False
        if not (photometric or source_aware):return True
        if png is None:raise ValueError("Pixel-aware dedup requires image")
        sha=digest(png)
        if any(row[3]==sha for row in rows):return True
        candidate=self._pixel(png,w,h)
        for identifier,ow,oh,old_sha in rows:
            self.checkpoint()
            if identifier not in self.pixel_cache:
                raw=self.db.execute("SELECT canonical_blob FROM assets WHERE id=?",(identifier,)).fetchone()[0]
                if digest(raw)!=old_sha:raise ValueError("Augmentation family image checksum mismatch")
                self.pixel_cache[identifier]=self._pixel(raw,ow,oh)
            if candidate==self.pixel_cache[identifier]:return True
        return False

def no_variants():
    return DuplicateAugmentation("AUGMENTATION_DUPLICATE: все варианты уже существуют в текущем семействе разметки")
