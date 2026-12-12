#!/usr/bin/env python3
"""Synthetic process exploration of TЗ v1.4. This is not Studio or an acceptance suite."""

import concurrent.futures
import hashlib
import io
import json
import sqlite3
import subprocess
import tempfile
from fractions import Fraction
from pathlib import Path

from jsonschema import Draft202012Validator
from PIL import Image, ImageOps, __version__ as pillow_version
from policy_reference import crop_decision, resize_decision, topology

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / "docs/specs/annotation-studio-v1.4.md"
ANNOTATION_SCHEMA = ROOT / "docs/contracts/annotation-revision-1.0.0.schema.json"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def mask_from_points(size, points):
    """Pixel-center even-odd rasterizer for this simple synthetic example."""
    width, height = size
    image = Image.new("1", size)
    pixels = image.load()
    for y in range(height):
        for x in range(width):
            px, py = x + 0.5, y + 0.5
            inside = False
            previous = points[-1]
            for current in points:
                x1, y1 = previous
                x2, y2 = current
                if (y1 > py) != (y2 > py) and px < (x2 - x1) * (py - y1) / (y2 - y1) + x1:
                    inside = not inside
                previous = current
            pixels[x, y] = int(inside)
    return image


def mask_bbox_area(mask):
    bounds = mask.getbbox()
    if bounds is None:
        return None, 0
    left, top, right, bottom = bounds
    area = sum(bool(v) for v in mask.getdata())
    return [left, top, right - left, bottom - top], area


def submit_mock(db_path, key, digest):
    """Toy local emulation, not the product or actual backend."""
    db = sqlite3.connect(db_path, timeout=10, isolation_level=None)
    try:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT digest, receipt FROM submission WHERE key=?", (key,)).fetchone()
        if row:
            db.execute("COMMIT")
            return ("REPLAY", row[1]) if row[0] == digest else ("CONFLICT", None)
        receipt = "mock-receipt-001"
        db.execute("INSERT INTO submission(key,digest,receipt) VALUES(?,?,?)", (key, digest, receipt))
        db.execute("COMMIT")
        return "CREATED", receipt
    finally:
        db.close()


def video_case(folder):
    video = folder / "synthetic.mp4"
    subprocess.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
        "testsrc2=size=64x48:rate=2:duration=3", "-c:v", "libx264", "-preset", "ultrafast",
        "-bf", "0", "-pix_fmt", "yuv420p", str(video)
    ], check=True, timeout=30, capture_output=True)
    p = subprocess.run([
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_streams", "-show_frames",
        "-show_entries", "stream=time_base,codec_name,width,height:frame=pts,pts_time", "-of", "json", str(video)
    ], check=True, timeout=15, capture_output=True, text=True)
    probe = json.loads(p.stdout)
    stream, frames = probe["streams"][0], probe["frames"]
    tb = Fraction(stream["time_base"])
    start = int(frames[0]["pts"])
    times = [Fraction(int(frame["pts"]) - start) * tb for frame in frames]
    assert times == [Fraction(i, 2) for i in range(6)], times
    # Fixed interval 1 second, [0,3); no repeated source frame.
    chosen = []
    for target in (Fraction(0), Fraction(1), Fraction(2)):
        index = next((i for i, timestamp in enumerate(times) if timestamp >= target and timestamp < 3), None)
        if index is not None and index not in chosen:
            chosen.append(index)
    assert chosen == [0, 2, 4], chosen
    frame_dir = folder / "decoded"
    frame_dir.mkdir()
    subprocess.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(video),
        "-fps_mode", "passthrough", str(frame_dir / "frame-%03d.png")
    ], check=True, timeout=30, capture_output=True)
    decoded = sorted(frame_dir.glob("*.png"))
    assert len(decoded) == len(frames) == 6
    assert all(Image.open(f).size == (64, 48) for f in decoded)
    return {
        "status": "PASS_CFR_TOOL_SAMPLE", "codec": stream["codec_name"], "frames": len(frames),
        "time_base": str(tb), "presentation_ms": [int(t * 1000) for t in times],
        "selected_indices": chosen, "selected_ms": [int(times[i] * 1000) for i in chosen],
        "limitation": "Synthetic CFR without B-frames; no VFR, missing PTS or Studio pipeline verified."
    }


def main():
    observations = {}
    with tempfile.TemporaryDirectory(prefix="mlf-spec-simulation-") as temp:
        folder = Path(temp)
        # Import a real local JPEG with EXIF orientation. No actual Studio component is exercised.
        raw_jpeg = folder / "raw-oriented.jpg"
        exif = Image.Exif()
        exif[274] = 6
        Image.new("RGB", (6, 4), "orange").save(raw_jpeg, format="JPEG", exif=exif)
        original_hash = sha(raw_jpeg.read_bytes())
        with Image.open(raw_jpeg) as inp:
            normalized = ImageOps.exif_transpose(inp)
            assert inp.size == (6, 4) and normalized.size == (4, 6)
        assert sha(raw_jpeg.read_bytes()) == original_hash
        observations["exif_import"] = {"status": "PASS_TOOL_SAMPLE", "source_size": [6, 4], "canonical_size": [4, 6], "source_unchanged": True}

        # Independent toy image: two annotated instances with actual colored pixels.
        size = (6, 4)
        polygon_a = [(1, 0), (4, 0), (4, 2), (1, 2)]
        polygon_b = [(4, 2), (6, 2), (6, 4), (4, 4)]
        mask_a, mask_b = mask_from_points(size, polygon_a), mask_from_points(size, polygon_b)
        image = Image.new("RGB", size, "black")
        for y in range(size[1]):
            for x in range(size[0]):
                if mask_a.getpixel((x, y)):
                    image.putpixel((x, y), (255, 0, 0))
                elif mask_b.getpixel((x, y)):
                    image.putpixel((x, y), (0, 255, 0))
        raw = folder / "raw.png"
        canonical = folder / "canonical.png"
        image.save(raw)
        source_hash = sha(raw.read_bytes())
        with Image.open(raw) as inp:
            ImageOps.exif_transpose(inp).save(canonical, format="PNG")
        canonical_hash = sha(canonical.read_bytes())
        assert sha(raw.read_bytes()) == source_hash

        annotation = {
            "schemaVersion": "1.0.0", "annotationId": "simulation-annotation", "revision": 1,
            "projectId": "simulation-project", "image": {"imageId": "simulation-image", "imageVersion": 1,
            "sha256": canonical_hash, "width": 6, "height": 4}, "taxonomyVersion": "simulation-v1",
            "environment": "MOCK", "reviewStatus": "DRAFT", "imageDisposition": "ANNOTATED",
            "instances": [
                {"instanceId": "object-a", "categoryId": "red-object", "iscrowd": 0,
                 "geometry": {"type": "POLYGON", "components": [[list(p) for p in polygon_a]]}},
                {"instanceId": "object-b", "categoryId": "green-object", "iscrowd": 0,
                 "geometry": {"type": "POLYGON", "components": [[list(p) for p in polygon_b]]}}
            ]
        }
        Draft202012Validator(json.loads(ANNOTATION_SCHEMA.read_text(encoding="utf-8"))).validate(annotation)
        assert [mask_bbox_area(mask_a)[1], mask_bbox_area(mask_b)[1]] == [6, 4]
        observations["image_and_annotation"] = {"status": "PASS_SYNTHETIC", "image_size": [6, 4], "object_areas": [6, 4], "annotation_schema": "valid", "human_review": "toy_emulation"}

        # A deliberately small role/state model; no real UI, server or immutable audit log.
        state = "DRAFT"
        history = [state]
        allowed = {("DRAFT", "SUBMITTED", "ANNOTATOR"), ("SUBMITTED", "IN_REVIEW", "REVIEWER"),
                   ("IN_REVIEW", "APPROVED", "REVIEWER")}
        for target, role in (("SUBMITTED", "ANNOTATOR"), ("IN_REVIEW", "REVIEWER")):
            assert (state, target, role) in allowed
            state = target
            history.append(state)
        unauthorized_approval_rejected = (state, "APPROVED", "ANNOTATOR") not in allowed
        assert unauthorized_approval_rejected and (state, "APPROVED", "REVIEWER") in allowed
        state = "APPROVED"
        history.append(state)
        observations["review"] = {"status": "PASS_TOY_STATE_MODEL", "history": history,
                                  "annotator_approval_rejected": unauthorized_approval_rejected,
                                  "limitation": "No real permissions, UI, server or durable audit were exercised."}

        # Rotate real raster and binary masks; derive polygon separately from the specified matrix.
        rotation = Image.Transpose.ROTATE_270
        rotated_image = image.transpose(rotation)
        rotated = [mask.transpose(rotation) for mask in (mask_a, mask_b)]
        rotated_polygons = [[(size[1] - y, x) for x, y in poly] for poly in (polygon_a, polygon_b)]
        assert rotated_image.size == (4, 6)
        assert [mask_bbox_area(mask) for mask in rotated] == [([2, 1, 2, 3], 6), ([0, 4, 2, 2], 4)]
        for mask, polygon, color in zip(rotated, rotated_polygons, ((255, 0, 0), (0, 255, 0))):
            assert list(mask.getdata()) == list(mask_from_points(rotated_image.size, polygon).getdata())
            assert all(bool(mask.getpixel((x, y))) == (rotated_image.getpixel((x, y)) == color)
                       for y in range(rotated_image.height) for x in range(rotated_image.width))
        observations["rotate_two_instances"] = {"status": "PASS_PIL_SYNTHETIC", "output_size": [4, 6], "bboxes": [[2, 1, 2, 3], [0, 4, 2, 2]], "areas": [6, 4]}

        # Exact v1.4 policy at threshold .7: labels removed but original object pixels remain visible.
        cropped_image = image.crop((2, 0, 5, 3))
        cropped_masks = [mask.crop((2, 0, 5, 3)) for mask in (mask_a, mask_b)]
        areas_before = [mask_bbox_area(mask)[1] for mask in (mask_a, mask_b)]
        areas_after = [mask_bbox_area(mask)[1] for mask in cropped_masks]
        threshold = Fraction(7, 10)
        removed = [Fraction(after, before) < threshold for before, after in zip(areas_before, areas_after)]
        visible_pixels_after_removal = sum(after for after, drop in zip(areas_after, removed) if drop)
        assert areas_after == [4, 1] and removed == [True, True] and visible_pixels_after_removal == 5
        assert any(pixel != (0, 0, 0) for pixel in cropped_image.getdata())
        observations["crop_v14"] = {"status": "SPEC_GAP_CONFIRMED", "threshold": 0.7, "visible_pixels": areas_after, "source_pixels": areas_before, "removed_labels": removed, "visible_unlabeled_pixels": visible_pixels_after_removal}
        decisions = [crop_decision(before, after, threshold) for before, after in zip(areas_before, areas_after)]
        assert "REJECT_VARIANT" in decisions
        observations["crop_proposal"] = {"status": "PASS_RULE_SIMULATION", "result": "REJECT_VARIANT", "instance_decisions": decisions,
                                         "limitation": "Proposed rule, not approved implementation."}

        # A hole can disappear when resizing a binary mask with nearest neighbor.
        ring = Image.new("1", (3, 3), 1)
        ring.putpixel((1, 1), 0)
        reduced = ring.resize((2, 2), Image.Resampling.NEAREST)
        reduced_rows = ["".join("#" if reduced.getpixel((x, y)) else "." for x in range(2)) for y in range(2)]
        assert reduced_rows == ["##", "##"]
        source_ring = ["###", "#.#", "###"]
        assert topology(source_ring) == (1, 1) and topology(reduced_rows) == (1, 0)
        decision = resize_decision(source_ring, reduced_rows)
        assert decision == "REJECT_TOPOLOGY_CHANGE"
        observations["resize_hole"] = {"status": "SPEC_GAP_CONFIRMED", "source_mask": source_ring, "output_mask": reduced_rows,
                                      "hole_preserved": False, "proposed_rule_result": decision}

        # Structural schema intentionally cannot establish matrix correctness or int64 bounds.
        recipe_schema = json.loads((ROOT / "docs/contracts/augmentation-recipe-1.0.0.schema.json").read_text(encoding="utf-8"))
        recipe = json.loads((ROOT / "docs/contracts/examples/augmentation-recipe-example.json").read_text(encoding="utf-8"))
        recipe["steps"][0].update(operation="CROP", parameters={}, matrix=[[1, 0, 999], [0, 1, 999], [0, 0, 1]])
        schema_accepts_bad_recipe = Draft202012Validator(recipe_schema).is_valid(recipe)
        manifest_schema = json.loads((ROOT / "docs/contracts/annotation-package-manifest-2.0.0.schema.json").read_text(encoding="utf-8"))
        manifest = json.loads((ROOT / "docs/contracts/examples/manifest-v2-example.json").read_text(encoding="utf-8"))
        manifest["files"].append({
            "assetId": "simulation-frame", "kind": "VIDEO_FRAME", "path": "frames/f.png", "sizeBytes": 1,
            "sha256": "a" * 64, "sourceAssetId": "video-1", "sourceVideoSha256": "b" * 64,
            "groupId": "video-1", "split": "TRAIN", "provenancePath": "provenance/f.json",
            "processing": {"profileId": "VIDEO_FRAME", "profileVersion": 1, "engineVersion": "simulation"},
            "video": {"streamIndex": 0, "decodedFrameIndex": 0, "timestampStatus": "VERIFIED",
                      "sourcePts": "9223372036854775808", "sourceStreamStartPts": "0", "relativeTimestampUs": "0",
                      "timeBaseNumerator": 1, "timeBaseDenominator": 1, "sourceWidth": 64, "sourceHeight": 48,
                      "rotationDegrees": 0, "sampleAspectRatioNumerator": 1, "sampleAspectRatioDenominator": 1,
                      "ffmpegVersion": "simulation", "selectionMethod": "FIXED_INTERVAL"}})
        schema_accepts_int64_overflow = Draft202012Validator(manifest_schema).is_valid(manifest)
        assert schema_accepts_bad_recipe and schema_accepts_int64_overflow
        observations["semantic_recipe"] = {"status": "STRUCTURAL_ONLY_CONFIRMED", "invalid_crop_accepted_by_schema": True,
                                           "int64_overflow_accepted_by_schema": True,
                                           "limitation": "The spec requires a semantic validator; none is implemented here."}

        # Demonstrates the race concept only. A real RustFS target is not contacted.
        stage = {"key": b"original-object"}
        checked_hash = sha(stage["key"])
        frozen_final = bytes(stage["key"])
        stage["key"] = b"overwritten-after-check"
        race_possible_in_toy_model = sha(stage["key"]) != checked_hash
        assert race_possible_in_toy_model and sha(frozen_final) == checked_hash
        observations["staging_race"] = {"status": "TOY_RISK_MODEL", "mutable_key_can_change_after_check": True,
                                        "frozen_snapshot_keeps_checked_bytes": True,
                                        "limitation": "No real S3/RustFS service, versioning or permissions tested."}

        observations["video_cfr"] = video_case(folder)
        groups = [{"frame": i, "group": "video-1", "split": split} for i, split in ((0, "TRAIN"), (2, "VAL"), (4, "TEST"))]
        by_group = {}
        for entry in groups:
            by_group.setdefault(entry["group"], set()).add(entry["split"])
        conflict = any(len(splits) > 1 for splits in by_group.values())
        assert conflict
        observations["dataset_split"] = {"status": "PASS_RULE_SIMULATION", "frames": 3, "independent_groups": 1, "proposed_mixed_split_rejected": conflict, "note": "One group cannot populate independent TRAIN/VAL/TEST."}

        # Simplified COCO-like JSON; external pycocotools/CVAT validation remains blocked.
        coco = {"images": [{"id": 1, "file_name": "rotated.png", "width": 4, "height": 6}],
                "categories": [{"id": 1, "name": "red-object"}, {"id": 2, "name": "green-object"}],
                "annotations": []}
        for idx, (mask, polygon) in enumerate(zip(rotated, rotated_polygons), start=1):
            bbox, area = mask_bbox_area(mask)
            coco["annotations"].append({"id": idx, "image_id": 1, "category_id": idx, "bbox": bbox,
                                        "area": area, "iscrowd": 0, "segmentation": [[v for point in polygon for v in point]]})
        coco_bytes = json.dumps(coco, separators=(",", ":"), sort_keys=True).encode("utf-8")
        assert len({a["id"] for a in coco["annotations"]}) == 2
        assert all(a["image_id"] == 1 and a["area"] > 0 for a in coco["annotations"])
        observations["coco"] = {"status": "STRUCTURAL_SAMPLE_ONLY", "instances": 2, "areas": [a["area"] for a in coco["annotations"]], "pycocotools_roundtrip": "NOT_RUN", "cvat_roundtrip": "NOT_RUN"}

        # The following is a toy SQLite adapter, not the actual Mock/Live implementation.
        db_path = folder / "toy-mock.sqlite"
        db = sqlite3.connect(db_path)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=FULL")
        db.execute("CREATE TABLE submission(key TEXT PRIMARY KEY,digest TEXT NOT NULL,receipt TEXT NOT NULL)")
        db.commit()
        db.close()
        digest = sha(coco_bytes)
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: submit_mock(db_path, "same-key", digest), range(8)))
        conflict_result = submit_mock(db_path, "same-key", sha(b"different"))
        db = sqlite3.connect(db_path)
        count = db.execute("SELECT COUNT(*) FROM submission").fetchone()[0]
        db.close()
        assert sum(result[0] == "CREATED" for result in results) == 1
        assert sum(result[0] == "REPLAY" for result in results) == 7
        assert len({result[1] for result in results}) == 1 and conflict_result[0] == "CONFLICT" and count == 1
        observations["mock_sqlite"] = {"status": "PASS_TOY_EMULATION", "concurrent_attempts": 8, "created": 1, "replays": 7, "conflicting_payload": conflict_result[0], "rows_after_reopen": count, "limitation": "No actual Studio, network, server, filesystem crash or durability validation."}

    ffmpeg_version = subprocess.run(["ffmpeg", "-version"], check=True, capture_output=True, text=True).stdout.splitlines()[0]
    report = {"spec_sha256": sha(SPEC.read_bytes()), "environment": {"pillow": pillow_version, "sqlite": sqlite3.sqlite_version,
              "ffmpeg": ffmpeg_version, "target": "synthetic local Linux only"}, "observations": observations,
              "not_run": ["SAM Tiny/Small", "actual desktop UI", "actual Studio persistence", "pycocotools", "CVAT", "RustFS/LIVE", "CFR/VFR comprehensive suite", "Windows/macOS", "power-loss recovery"]}
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
