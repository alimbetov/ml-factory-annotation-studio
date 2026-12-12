"""Schema and cross-reference examples; no application, review service, or COCO parser."""

import copy
import json
import unittest
from pathlib import Path
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "docs/contracts/annotation-revision-1.0.0.schema.json"
EXAMPLE = ROOT / "docs/contracts/examples/annotation-revision-example.json"
GOLDEN = ROOT / "docs/contracts/examples/augmentation-geometry-golden.json"
PACKAGE = ROOT / "docs/contracts/examples/minimal-submission"


class AnnotationExamples(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        cls.example = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(cls.schema)
        cls.validator = Draft202012Validator(cls.schema)

    def test_polygon_example_matches_golden_source(self):
        self.validator.validate(self.example)
        golden = json.loads(GOLDEN.read_text(encoding="utf-8"))["source"]
        self.assertEqual(self.example["instances"][0]["geometry"]["components"][0], golden["polygon"])
        self.assertEqual((self.example["image"]["width"], self.example["image"]["height"]), (golden["width"], golden["height"]))

    def test_negative_fixture_references_exact_image_version_and_hash(self):
        annotation = json.loads((PACKAGE / "annotation.json").read_text(encoding="utf-8"))
        manifest = json.loads((PACKAGE / "manifest.json").read_text(encoding="utf-8"))
        self.validator.validate(annotation)
        reference = manifest["imageRefs"][0]
        for key in ("imageId", "imageVersion", "sha256", "width", "height"):
            self.assertEqual(annotation["image"][key], reference[key])
        self.assertEqual(annotation["imageDisposition"], "NEGATIVE")
        self.assertEqual(annotation["instances"], [])

    def test_missing_points_or_invalid_bbox_are_rejected(self):
        candidate = copy.deepcopy(self.example)
        candidate["instances"][0]["geometry"]["components"][0] = [[0, 0], [1, 1]]
        self.assertFalse(self.validator.is_valid(candidate))
        candidate = copy.deepcopy(self.example)
        candidate["instances"][0]["geometry"] = {"type": "BBOX", "xywh": [0, 0, 0, 2]}
        self.assertFalse(self.validator.is_valid(candidate))

    def test_negative_cannot_silently_contain_instances(self):
        candidate = copy.deepcopy(self.example)
        candidate["imageDisposition"] = "NEGATIVE"
        self.assertFalse(self.validator.is_valid(candidate))
        candidate["instances"] = []
        self.validator.validate(candidate)

    def test_unlabeled_cannot_be_approved(self):
        candidate = copy.deepcopy(self.example)
        candidate.update(imageDisposition="UNLABELED", reviewStatus="APPROVED")
        self.assertFalse(self.validator.is_valid(candidate))

    def test_lossless_mask_rle_can_describe_noncrowd_instance(self):
        candidate = copy.deepcopy(self.example)
        candidate["instances"][0]["geometry"] = {"type": "MASK_RLE", "encoding": "COCO_COMPRESSED_RLE",
                                                   "size": [4, 6], "counts": "example-not-a-real-rle"}
        candidate["instances"][0]["iscrowd"] = 0
        self.validator.validate(candidate)  # structure only: actual COCO RLE must be decoded separately


if __name__ == "__main__":
    unittest.main()
