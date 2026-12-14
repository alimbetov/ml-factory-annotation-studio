"""Strict SARA preparation admission. Historical Recipe v1 replay is unchanged."""
import io
from PIL import Image
from .images import digest, import_image
from .preparation import render
from .rotation_augmentation import MAX_PIXELS

POLICY = "SARA_DIRECT_SOURCE_CROP_1_TO_1_V1"

def reject(reason):
    raise ValueError("STANDARDIZATION_QUALITY_GATE: " + reason)

def render_strict(png, recipe):
    """Only original-source pixels, no interpolation, padding or scaling."""
    recipe.validate()
    with Image.open(io.BytesIO(png)) as source:
        if source.format != "PNG" or source.mode not in ("RGB", "RGBA"):
            reject("CANONICAL_FORMAT")
        sw, sh = source.size
        source.load()
    if recipe.rotation != 0:
        reject("ROTATION_NOT_ALLOWED_BEFORE_ANNOTATION")
    if (recipe.brightness, recipe.contrast, recipe.gamma) != (1, 1, 1):
        reject("ENHANCEMENT_NOT_ALLOWED_BEFORE_ANNOTATION")
    if recipe.crop is None:
        reject("EXPLICIT_ROI_REQUIRED")
    x, y, w, h = recipe.crop
    if x+w > sw or y+h > sh:
        reject("SOURCE_PIXEL_COVERAGE")
    if max(w,h)>8192 or w*h>MAX_PIXELS:
        reject("TARGET_DIMENSION_LIMIT")
    if recipe.output is not None and tuple(recipe.output)!=(w,h):
        reject("NO_RESAMPLING_OR_PADDING")
    data, size, meta = render(png, recipe)
    if size!=(w,h):
        reject("TARGET_DIMENSION_MISMATCH")
    with Image.open(io.BytesIO(png)) as source, Image.open(io.BytesIO(data)) as out:
        if out.mode!=source.mode or out.size!=(w,h) or out.tobytes()!=source.crop((x,y,x+w,y+h)).tobytes():
            reject("SOURCE_PIXEL_COVERAGE")
    return data, size, meta

def require_original(db, asset):
    """Verify byte identity, not just the stored canonical digest."""
    if asset["parent_id"] is not None or asset["kind"]!="CANONICAL_IMAGE":
        reject("DIRECT_ORIGINAL_REQUIRED")
    png=asset["canonical_blob"]
    if digest(png)!=asset["canonical_sha"]:
        reject("CANONICAL_CHECKSUM")
    if asset["source_format"]=="VIDEO_FRAME":
        from .export import video_lineage
        video_lineage(db,asset,asset["project_id"],set())
        row=db.execute("SELECT frame_blob FROM video_frames WHERE asset_id=?",(asset["id"],)).fetchone()
        if row is None:
            reject("SOURCE_FRAME_MISSING")
        raw=row[0]
    else:
        raw=asset["source_blob"]
        if not raw or digest(raw)!=asset["source_sha"]:
            reject("SOURCE_CHECKSUM")
    original=import_image(raw)
    if original["canonical"]!=png or (original["width"],original["height"])!=(asset["width"],asset["height"]):
        reject("SOURCE_CANONICAL_MISMATCH")

def require_prepared(db, asset):
    if asset["operation"]!="PREPARE":
        return
    from .sara import context
    try:
        ctx, _ = context(db,asset)
        w,h=ctx["targetSize"]
        if max(w,h)>8192 or w*h>MAX_PIXELS:
            reject("TARGET_DIMENSION_LIMIT")
    except ValueError as exc:
        reject("PREPARED_SOURCE_REPLAY: "+str(exc))
