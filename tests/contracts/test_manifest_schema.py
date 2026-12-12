"""Structural schema tests; these do not validate storage, COCO, ACL or lineage."""

import copy
import json
import unittest
from datetime import datetime
from fractions import Fraction
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "docs/contracts/annotation-package-manifest-2.0.0.schema.json"
EXAMPLE = ROOT / "docs/contracts/examples/manifest-v2-example.json"


class ManifestSchemaExamples(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        cls.example = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(cls.schema)
        checker = FormatChecker()

        @checker.checks("date-time", raises=ValueError)
        def check_datetime(value):
            return not isinstance(value, str) or bool(datetime.fromisoformat(value.replace("Z", "+00:00")))

        cls.validator = Draft202012Validator(cls.schema, format_checker=checker)

    def candidate(self):
        return copy.deepcopy(self.example)

    def assert_valid(self, value):
        errors = list(self.validator.iter_errors(value))
        self.assertFalse(errors, [f"{list(e.path)}: {e.message}" for e in errors])

    def test_valid_manifest(self):
        self.assert_valid(self.example)

    def test_rejects_unassigned_or_missing_split(self):
        for value in ("UNASSIGNED", None):
            with self.subTest(value=value):
                item = self.candidate()
                if value is None:
                    del item["files"][2]["split"]
                else:
                    item["files"][2]["split"] = value
                self.assertFalse(self.validator.is_valid(item))

    def test_augmented_image_cannot_be_validation_or_test(self):
        for split in ("VAL", "TEST"):
            item = self.candidate()
            item["files"][2].update(kind="AUGMENTED_IMAGE", split=split)
            self.assertFalse(self.validator.is_valid(item))

    def test_paths_must_be_normalized_relative_paths(self):
        for path in ("../escape", "/abs", "a/./b", "a/../b", "a//b", "a/", "C:\\data", "foo\x00bar"):
            with self.subTest(path=path):
                item = self.candidate()
                item["files"][0]["path"] = path
                self.assertFalse(self.validator.is_valid(item))

    def test_rejects_bad_hash_schema_and_date(self):
        variants = (("hash", "deadbeef"), ("schema", "1.0.0"), ("date", "2026-99-12T12:00:00Z"))
        for key, value in variants:
            item = self.candidate()
            if key == "hash":
                item["files"][0]["sha256"] = value
            elif key == "schema":
                item["schemaVersion"] = value
            else:
                item["createdAt"] = value
            with self.subTest(kind=key):
                self.assertFalse(self.validator.is_valid(item))

    @staticmethod
    def frame():
        return {
            "assetId": "frame-1", "kind": "VIDEO_FRAME", "path": "frames/f.png", "sizeBytes": 50,
            "sha256": "e" * 64, "sourceAssetId": "video-1", "sourceVideoSha256": "f" * 64,
            "groupId": "video-1", "split": "TRAIN", "provenancePath": "provenance/f.json",
            "processing": {"profileId": "VIDEO_FRAME", "profileVersion": 1, "engineVersion": "test"},
            "video": {
                "streamIndex": 0, "decodedFrameIndex": 10, "timestampStatus": "VERIFIED",
                "sourcePts": "9007199254740993", "sourceStreamStartPts": "0",
                "relativeTimestampUs": "100079991719344367", "timeBaseNumerator": 1, "timeBaseDenominator": 90000,
                "sourceWidth": 1920, "sourceHeight": 1080, "rotationDegrees": 0,
                "sampleAspectRatioNumerator": 1, "sampleAspectRatioDenominator": 1,
                "ffmpegVersion": "test", "selectionMethod": "FIXED_INTERVAL"
            }
        }

    def test_intermediate_frame_alone_cannot_form_dataset(self):
        item = self.candidate()
        item["files"][2] = self.frame()
        self.assertFalse(self.validator.is_valid(item))
        item["files"].append(copy.deepcopy(self.example["files"][2]))
        self.assert_valid(item)

    def test_timestamp_wire_type_is_lossless_decimal_string(self):
        item = self.candidate()
        item["files"].append(self.frame())
        self.assert_valid(item)
        for bad in (9007199254740993, "0001", "-0"):
            candidate = copy.deepcopy(item)
            candidate["files"][-1]["video"]["sourcePts"] = bad
            with self.subTest(value=bad):
                self.assertFalse(self.validator.is_valid(candidate))

    def test_timestamp_reference_rounding_is_exact_for_signed_values(self):
        def relative_us(pts, start, numerator, denominator):
            return round(Fraction((int(pts) - int(start)) * numerator * 1_000_000, denominator))

        self.assertEqual(relative_us("9007199254740993", "0", 1, 90000), 100079991719344367)
        self.assertEqual(relative_us("5", "0", 1, 2_000_000), 2)
        self.assertEqual(relative_us("3", "0", 1, 2_000_000), 2)
        self.assertEqual(relative_us("-5", "0", 1, 2_000_000), -2)
        self.assertEqual(relative_us("-3", "0", 1, 2_000_000), -2)
        self.assertEqual(relative_us("-1", "-3", 1, 1_000_000), 2)

    def test_unsafe_integer_dimensions_are_rejected(self):
        item = self.candidate()
        item["files"][0]["sizeBytes"] = 9007199254740992
        self.assertFalse(self.validator.is_valid(item))

    def test_submission_requires_authorized_image_reference(self):
        item = self.candidate()
        item["packageType"] = "ANNOTATION_SUBMISSION"
        item["files"] = [
            {"assetId": "a", "kind": "ANNOTATION", "path": "annotation.json", "sizeBytes": 1, "sha256": "a" * 64},
            {"assetId": "c", "kind": "COCO", "path": "instances.coco.json", "sizeBytes": 1, "sha256": "b" * 64},
            {"assetId": "m", "kind": "METADATA", "path": "metadata.json", "sizeBytes": 1, "sha256": "c" * 64},
        ]
        self.assertFalse(self.validator.is_valid(item))
        item["imageRefs"] = [{"imageId": "image-1", "imageVersion": 1, "sha256": "d" * 64,
                              "width": 6, "height": 4, "location": "REMOTE_AUTHORIZED", "objectId": "object-1"}]
        self.assert_valid(item)
        item["imageRefs"][0].pop("objectId")
        self.assertFalse(self.validator.is_valid(item))


if __name__ == "__main__":
    unittest.main()
