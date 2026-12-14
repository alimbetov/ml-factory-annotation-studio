"""Independent service/export invariants for prepared material families.

No DB migration: the canonical PREPARE ancestor is the fixed-size contract.
Legacy standalone raw assets retain their historical operation semantics.
"""
import io,json
from PIL import Image
from .geometry import validate_objects,coco_stats
from .images import digest
from .augmentation_lineage import require_current

def prepared_root(db,asset):
    require_current(db,asset)
    root=asset
    while root["kind"]=="AUGMENTED_IMAGE":
        root=db.execute("""SELECT id,project_id,kind,parent_id,parent_revision,source_id,source_sha,
                            group_id,width,height,operation FROM assets WHERE id=? AND project_id=?""",
                        (root["parent_id"],root["project_id"])).fetchone()
    return root if root["operation"]=="PREPARE" else None

def require_output(db,asset,w,h):
    root=prepared_root(db,asset)
    if root is not None and ((asset["width"],asset["height"])!=(root["width"],root["height"]) or
            (w,h)!=(root["width"],root["height"])):
        raise ValueError("MATERIAL_DIMENSION_LOCK: выбранная размерность неизменна")
    return root

def require_operation(db,asset,operation,legacy_expanded=False):
    root=require_output(db,asset,asset["width"],asset["height"])
    if root is not None and (operation in ("CROP","RESIZE") or
            operation=="ROTATE_AFFINE" and legacy_expanded):
        raise ValueError("MATERIAL_DIMENSION_LOCK: используйте новую подготовку до разметки")
    return root

def validate_output(data,objects,w,h,labels):
    with Image.open(io.BytesIO(data)) as im:
        if im.format!="PNG" or im.size!=(w,h):
            raise ValueError("MATERIAL_OUTPUT_DIMENSIONS: image/metadata mismatch")
        im.load()
    checked=validate_objects(objects,w,h,labels)
    for obj in checked:
        stats=coco_stats(obj,w,h)
        x,y,bw,bh=stats["bbox"]
        if stats["area"]<=0 or not (0<=x<x+bw<=w and 0<=y<y+bh<=h):
            raise ValueError("MATERIAL_OUTPUT_GEOMETRY: bbox/area outside output")
    return checked

def require_inherited_instances(db,asset,objects):
    """Explicit coverage review can add or refine instances, not silently drop/relabel them."""
    initial=db.execute("SELECT objects_json FROM annotation_revisions WHERE asset_id=? AND revision=1",(asset["id"],)).fetchone()
    if initial is None:raise ValueError("SARA_INITIAL_REVISION_MISSING")
    required={o["id"]:o["categoryId"] for o in json.loads(initial["objects_json"])}
    current={o["id"]:o["categoryId"] for o in objects}
    if not required or any(current.get(k)!=v for k,v in required.items()):
        raise ValueError("SARA_INHERITED_INSTANCE_LOSS: исходный объект удалён или изменена категория")
