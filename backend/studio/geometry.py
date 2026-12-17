"""Polygon validation, exact orthogonal transforms, and COCO raster geometry."""
from __future__ import annotations

import math
from typing import Any

import numpy as np
from pycocotools import mask as coco_mask
from shapely.geometry import Polygon
from PIL import Image

CATEGORIES = {"class-1": "Объект 1", "class-2": "Объект 2"}
OPERATIONS = {
    "HFLIP": ("Отразить по горизонтали", Image.Transpose.FLIP_LEFT_RIGHT),
    "VFLIP": ("Отразить по вертикали", Image.Transpose.FLIP_TOP_BOTTOM),
    "ROTATE_90_CW": ("Повернуть на 90°", Image.Transpose.ROTATE_270),
    "ROTATE_180": ("Повернуть на 180°", Image.Transpose.ROTATE_180),
    "ROTATE_270_CW": ("Повернуть на 270°", Image.Transpose.ROTATE_90),
}


class GeometryError(ValueError):
    pass


def checked_rle(encoded, width, height):
    """Validate compressed COCO runs before calling native mask decoder."""
    if (not isinstance(encoded, dict) or encoded.get("size") != [height, width]
            or not isinstance(encoded.get("counts"), str) or not encoded["counts"]):
        raise GeometryError("Некорректная размерность сохранённой маски")
    counts = encoded["counts"]
    limit = width * height
    if not 0 < limit <= 60_000_000 or len(counts) > 2 * limit + 16:
        raise GeometryError("Размер RLE превышает допустимый предел")
    previous = [0, 0]
    offset = total = runs = 0
    while offset < len(counts):
        value = shift = 0
        while True:
            if offset >= len(counts) or shift > 35:
                raise GeometryError("Некорректное кодирование маски")
            c = ord(counts[offset]) - 48
            offset += 1
            if not 0 <= c <= 63:
                raise GeometryError("Некорректное кодирование маски")
            value |= (c & 31) << shift
            shift += 5
            if not c & 32:
                if c & 16:
                    value -= 1 << shift
                break
        if runs > 2:
            value += previous[runs % 2]
        if value < 0 or (value == 0 and runs != 0) or total + value > limit:
            raise GeometryError("Некорректные длины RLE")
        previous[runs % 2] = value
        total += value
        runs += 1
    if total != limit:
        raise GeometryError("RLE не покрывает размер изображения")
    return {"size": [height, width], "counts": counts}


def mask_from_array(mask, width, height):
    """Model-neutral binary mask: canonical image pixels, no polygon conversion."""
    array = np.asarray(mask)
    if array.shape != (height, width) or not 0 < width * height <= 60_000_000:
        raise GeometryError("Размер маски не совпадает с изображением")
    if array.dtype.kind not in "bui" or not np.all((array == 0) | (array == 1)) or not np.any(array):
        raise GeometryError("Ожидается непустая бинарная маска")
    rle = coco_mask.encode(np.asfortranarray(array, dtype=np.uint8))
    return checked_rle({"size": [height, width], "counts": rle["counts"].decode("ascii")}, width, height)


def validate_objects(objects: list[dict[str, Any]], width: int, height: int, categories=None, *, decode_mask=True) -> list[dict[str, Any]]:
    categories = CATEGORIES if categories is None else categories
    if len(objects) > 200:
        raise GeometryError("Максимум 200 объектов на изображении")
    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    for obj in objects:
        identifier = str(obj.get("id", ""))
        category = str(obj.get("categoryId", ""))
        points = obj.get("points")
        if not identifier or len(identifier) > 128 or identifier in seen:
            raise GeometryError("Некорректный или повторяющийся идентификатор объекта")
        if category not in categories:
            raise GeometryError("Неизвестная категория объекта")
        if obj.get("geometryType") == "MASK":
            if points not in (None, []):
                raise GeometryError("У растровой маски нет авторитетного полигона")
            item = {"id": identifier, "categoryId": category, "geometryType": "MASK",
                    "maskRle": checked_rle(obj.get("maskRle"), width, height)}
            if coco_stats(item, width, height, decode_mask=decode_mask)["area"] <= 0:
                raise GeometryError("Пустая маска")
            normalized.append(item)
            seen.add(identifier)
            continue
        if obj.get("geometryType") not in (None, "POLYGON"):
            raise GeometryError("Неизвестный тип геометрии")
        if not isinstance(points, list) or not 3 <= len(points) <= 5000:
            raise GeometryError("Полигон должен содержать от 3 до 5000 точек")
        normalized_points: list[list[float]] = []
        for point in points:
            if not isinstance(point, (tuple, list)) or len(point) != 2:
                raise GeometryError("Некорректная координата полигона")
            if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in point):
                raise GeometryError("Координаты должны быть числами")
            x, y = float(point[0]), float(point[1])
            if not math.isfinite(x) or not math.isfinite(y) or not (0 <= x <= width and 0 <= y <= height):
                raise GeometryError("Точка полигона находится за пределами изображения")
            normalized_points.append([x, y])
        if len({tuple(p) for p in normalized_points}) != len(normalized_points):
            raise GeometryError("Полигон содержит повторяющиеся вершины")
        polygon = Polygon(normalized_points)
        if not polygon.is_valid or polygon.is_empty or polygon.area <= 0:
            raise GeometryError("Полигон пересекает себя или имеет нулевую площадь")
        item = {"id": identifier, "categoryId": category, "points": normalized_points}
        if "maskRle" in obj:
            item["maskRle"] = checked_rle(obj["maskRle"], width, height)
        if int(coco_stats(item, width, height, decode_mask=decode_mask)["area"]) == 0:
            raise GeometryError("Полигон не покрывает ни одного пикселя")
        normalized.append(item)
        seen.add(identifier)
    return normalized


def coco_stats(obj: dict[str, Any], width: int, height: int, *, decode_mask=True) -> dict[str, Any]:
    flat = [number for point in obj.get("points", []) for number in point]
    try:
        if "maskRle" in obj:
            stored = checked_rle(obj["maskRle"], width, height)
            rle = {"size": [height, width], "counts": stored["counts"].encode("ascii")}
            # The existing strict compressed-run validator above verifies
            # alphabet, run lengths and exact full-image coverage. A sparse
            # ISTE consumer may explicitly avoid the extra dense allocation;
            # all other callers retain the original independent decode check.
            if decode_mask:
                decoded = coco_mask.decode(rle)
                if decoded.shape != (height, width):
                    raise GeometryError("Размер маски не совпадает с изображением")
            segmentation = {"size": [height, width], "counts": stored["counts"]}
        else:
            rle = coco_mask.merge(coco_mask.frPyObjects([flat], height, width))
            segmentation = [flat]
        return {"segmentation": segmentation, "area": int(coco_mask.area(rle)),
                "bbox": [float(x) for x in coco_mask.toBbox(rle)], "rle": rle}
    except (TypeError, ValueError, OverflowError) as exc:
        raise GeometryError("Не удалось построить маску COCO") from exc


def transform_point(x: float, y: float, width: int, height: int, operation: str) -> list[float]:
    if operation == "HFLIP":
        return [width - x, y]
    if operation == "VFLIP":
        return [x, height - y]
    if operation == "ROTATE_90_CW":
        return [height - y, x]
    if operation == "ROTATE_180":
        return [width - x, height - y]
    if operation == "ROTATE_270_CW":
        return [y, width - x]
    raise GeometryError("Неизвестное преобразование")


def transform_objects(objects: list[dict[str, Any]], width: int, height: int,
                      operation: str, categories=None) -> tuple[list[dict[str, Any]], int, int]:
    if operation not in OPERATIONS:
        raise GeometryError("Это преобразование пока не поддерживается")
    objects = validate_objects(objects, width, height, categories)
    new_width, new_height = (height, width) if operation in {"ROTATE_90_CW", "ROTATE_270_CW"} else (width, height)
    result = []
    for obj in objects:
        changed = {"id": obj["id"], "categoryId": obj["categoryId"]}
        before = coco_mask.decode(coco_stats(obj, width, height)["rle"])
        expected = {
            "HFLIP": lambda m: np.fliplr(m), "VFLIP": lambda m: np.flipud(m),
            "ROTATE_90_CW": lambda m: np.rot90(m, -1), "ROTATE_180": lambda m: np.rot90(m, 2),
            "ROTATE_270_CW": lambda m: np.rot90(m, 1),
        }[operation](before)
        if obj.get("geometryType") == "MASK":
            changed["geometryType"] = "MASK"
            changed["maskRle"] = mask_from_array(expected, new_width, new_height)
            result.append(changed)
            continue
        changed["points"] = [transform_point(x, y, width, height, operation) for x, y in obj["points"]]
        actual = coco_mask.decode(coco_stats(changed, new_width, new_height)["rle"])
        if not np.array_equal(expected, actual):
            # COCO polygon rasterization has asymmetric edge tie-breaking. Keep the exact
            # transformed outline for editing, and lossless RLE for the exported pixels.
            rle = coco_mask.encode(np.asfortranarray(expected.astype(np.uint8)))
            changed["maskRle"] = {"size": [new_height, new_width], "counts": rle["counts"].decode("ascii")}
        result.append(changed)
    return validate_objects(result, new_width, new_height, categories), new_width, new_height
