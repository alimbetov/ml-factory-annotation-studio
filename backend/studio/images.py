"""Bounded local image import. Preserve source bytes and construct a PNG canonical copy."""
from __future__ import annotations

import hashlib
import io
import warnings
from typing import Any

from PIL import Image, ImageCms, ImageOps, UnidentifiedImageError

MAX_BYTES = 50 * 1024 * 1024
MAX_PIXELS = 60_000_000
Image.MAX_IMAGE_PIXELS = MAX_PIXELS


class ImageImportError(ValueError):
    pass


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def import_image(data: bytes) -> dict[str, Any]:
    if not data or len(data) > MAX_BYTES:
        raise ImageImportError("Пустой файл или размер превышает 50 МиБ")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as image:
                file_format = image.format
                if file_format not in {"PNG", "JPEG"}:
                    raise ImageImportError("В этом этапе поддерживаются PNG и JPEG")
                if image.width * image.height > MAX_PIXELS:
                    raise ImageImportError("Изображение превышает 60 мегапикселей")
                if getattr(image, "n_frames", 1) != 1:
                    raise ImageImportError("Многокадровое изображение пока не поддерживается")
                if image.mode not in {"RGB", "RGBA", "L", "LA", "P"}:
                    raise ImageImportError("Этот вариант глубины цвета или формата пока не поддерживается")
                icc = image.info.get("icc_profile")
                oriented = ImageOps.exif_transpose(image)
                oriented.load()
                mode = "RGBA" if "A" in oriented.getbands() or (oriented.mode == "P" and "transparency" in image.info) else "RGB"
                rendered = oriented.convert(mode)
                if icc:
                    try:
                        src = ImageCms.ImageCmsProfile(io.BytesIO(icc))
                        target = ImageCms.createProfile("sRGB")
                        rendered = ImageCms.profileToProfile(rendered, src, target, outputMode=mode)
                    except (ImageCms.PyCMSError, OSError, ValueError) as exc:
                        raise ImageImportError("Не удалось преобразовать цветовой профиль в sRGB") from exc
                clean = Image.new(mode, rendered.size)
                clean.paste(rendered)
                output = io.BytesIO()
                clean.save(output, format="PNG")
                canonical = output.getvalue()
                return {"source": data, "sourceSha256": digest(data), "sourceFormat": file_format,
                        "canonical": canonical, "canonicalSha256": digest(canonical),
                        "width": clean.width, "height": clean.height, "hadIcc": bool(icc)}
    except ImageImportError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError,
            Image.DecompressionBombWarning) as exc:
        raise ImageImportError("Файл повреждён или не является поддерживаемым изображением") from exc


def transpose_png(data: bytes, operation: Image.Transpose) -> bytes:
    with Image.open(io.BytesIO(data)) as image:
        changed = image.transpose(operation)
        out = io.BytesIO()
        changed.save(out, format="PNG")
        return out.getvalue()
