"""Checks the example recipe's structural and selected semantic invariants."""

import copy
import json
import unittest
from pathlib import Path
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "docs/contracts/augmentation-recipe-1.0.0.schema.json"
EXAMPLE = ROOT / "docs/contracts/examples/augmentation-recipe-example.json"


def multiply(a, b):
    return [[sum(a[r][k] * b[k][c] for k in range(3)) for c in range(3)] for r in range(3)]


def check_example_chain(recipe):
    """Reference for the two operations in this example; not an augmentation engine."""
    w, h = recipe["source"]["width"], recipe["source"]["height"]
    total = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
    for step in recipe["steps"]:
        if (step["inputWidth"], step["inputHeight"]) != (w, h):
            raise ValueError("step input does not match previous output")
        if step["operation"] == "ROTATE_90_CW":
            expected, size = [[0, -1, h], [1, 0, 0], [0, 0, 1]], (h, w)
        elif step["operation"] == "HFLIP":
            expected, size = [[-1, 0, w], [0, 1, 0], [0, 0, 1]], (w, h)
        else:
            raise ValueError("outside this example's scope")
        if step["matrix"] != expected or (step["outputWidth"], step["outputHeight"]) != size:
            raise ValueError("matrix or output dimensions mismatch")
        w, h = size
        total = multiply(expected, total)
    if (recipe["output"]["width"], recipe["output"]["height"]) != (w, h):
        raise ValueError("final size mismatch")
    return total


class RecipeExamples(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        cls.example = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(cls.schema)
        cls.validator = Draft202012Validator(cls.schema)

    def test_example_and_composed_matrix(self):
        self.validator.validate(self.example)
        self.assertEqual(check_example_chain(self.example), [[0, 1, 0], [1, 0, 0], [0, 0, 1]])
        points = [[1, 0], [4, 0], [4, 2], [1, 2]]
        matrix = check_example_chain(self.example)
        actual = [[matrix[0][0] * x + matrix[0][1] * y + matrix[0][2],
                   matrix[1][0] * x + matrix[1][1] * y + matrix[1][2]] for x, y in points]
        self.assertEqual(actual, [[0, 1], [0, 4], [2, 4], [2, 1]])

    def test_step_mismatch_is_semantically_invalid(self):
        for field, value in (("inputWidth", 99), ("outputWidth", 99), ("matrix", [[0, -1, 3], [1, 0, 0], [0, 0, 1]])):
            candidate = copy.deepcopy(self.example)
            candidate["steps"][0][field] = value
            self.validator.validate(candidate)  # schema alone cannot verify matrix semantics
            with self.subTest(field=field), self.assertRaises(ValueError):
                check_example_chain(candidate)

    def test_mask_interpolation_must_not_be_linear(self):
        candidate = copy.deepcopy(self.example)
        candidate["steps"][0]["maskInterpolation"] = "LINEAR"
        self.assertFalse(self.validator.is_valid(candidate))

    def test_source_hash_and_matrix_shape_are_required(self):
        candidate = copy.deepcopy(self.example)
        candidate["source"]["sha256"] = "abc"
        self.assertFalse(self.validator.is_valid(candidate))
        candidate = copy.deepcopy(self.example)
        candidate["steps"][0]["matrix"] = [[1, 0], [0, 1]]
        self.assertFalse(self.validator.is_valid(candidate))


if __name__ == "__main__":
    unittest.main()
