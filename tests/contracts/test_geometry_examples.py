"""Executable examples of the spec; these tests do not exercise Studio itself."""

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "docs/contracts/examples/augmentation-geometry-golden.json"


def rasterize(points, width, height):
    """Reference even/odd fill at pixel centers, for these non-boundary fixtures."""
    output = []
    for y in range(height):
        row = []
        for x in range(width):
            px, py = x + 0.5, y + 0.5
            inside = False
            previous = points[-1]
            for current in points:
                x1, y1 = previous
                x2, y2 = current
                if (y1 > py) != (y2 > py):
                    crossing = (x2 - x1) * (py - y1) / (y2 - y1) + x1
                    if px < crossing:
                        inside = not inside
                previous = current
            row.append("#" if inside else ".")
        output.append("".join(row))
    return output


def mask_statistics(rows):
    positions = [(x, y) for y, row in enumerate(rows) for x, value in enumerate(row) if value == "#"]
    if not positions:
        return None, 0
    xs, ys = zip(*positions)
    return [min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1], len(positions)


def transform_mask(rows, op, bounds=None):
    """Discrete image transform, independent of polygon formulas."""
    if op == "HFLIP":
        return [row[::-1] for row in rows]
    if op == "VFLIP":
        return rows[::-1]
    if op == "ROTATE_90_CW":
        return ["".join(row) for row in zip(*rows[::-1])]
    if op == "ROTATE_180":
        return [row[::-1] for row in rows[::-1]]
    if op == "ROTATE_270_CW":
        return ["".join(row) for row in zip(*rows)][::-1]
    if op == "CROP":
        left, top, right, bottom = bounds
        return [row[left:right] for row in rows[top:bottom]]
    if op == "RESIZE_2X":
        doubled = ["".join(ch * 2 for ch in row) for row in rows]
        return [row for row in doubled for _ in range(2)]
    raise ValueError(op)


def transform_points(points, width, height, op, bounds=None):
    """Only rectangle clipping is covered by this tiny reference fixture."""
    result = []
    for x, y in points:
        if op == "HFLIP":
            result.append([width - x, y])
        elif op == "VFLIP":
            result.append([x, height - y])
        elif op == "ROTATE_90_CW":
            result.append([height - y, x])
        elif op == "ROTATE_180":
            result.append([width - x, height - y])
        elif op == "ROTATE_270_CW":
            result.append([y, width - x])
        elif op == "RESIZE_2X":
            result.append([2 * x, 2 * y])
        elif op == "CROP":
            left, top, right, bottom = bounds
            result.append([min(max(x - left, 0), right - left), min(max(y - top, 0), bottom - top)])
        else:
            raise ValueError(op)
    return result


class GeometryExamples(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
        cls.source = cls.fixture["source"]

    def test_source_mask_matches_polygon(self):
        s = self.source
        self.assertEqual(rasterize(s["polygon"], s["width"], s["height"]), s["mask"])
        self.assertEqual(mask_statistics(s["mask"]), (s["bbox"], s["area"]))

    def test_gold_examples_and_image_annotation_alignment(self):
        s = self.source
        for case in self.fixture["cases"]:
            with self.subTest(case=case["name"]):
                actual_mask = transform_mask(s["mask"], case["operation"], case.get("bounds"))
                actual_points = transform_points(s["polygon"], s["width"], s["height"], case["operation"], case.get("bounds"))
                self.assertEqual(actual_mask, case["mask"])
                self.assertEqual(sorted(actual_points), sorted(case["polygon"]))
                self.assertEqual(rasterize(actual_points, case["width"], case["height"]), actual_mask)
                self.assertEqual(mask_statistics(actual_mask), (case["bbox"], case["area"]))
                self.assertEqual(len(actual_mask), case["height"])
                self.assertTrue(all(len(row) == case["width"] for row in actual_mask))

    def test_involutions_and_rotation_composition(self):
        source = self.source["mask"]
        for op in ("HFLIP", "VFLIP"):
            self.assertEqual(transform_mask(transform_mask(source, op), op), source)
        rotated = source
        for _ in range(4):
            rotated = transform_mask(rotated, "ROTATE_90_CW")
        self.assertEqual(rotated, source)
        self.assertEqual(transform_mask(transform_mask(source, "HFLIP"), "VFLIP"), transform_mask(source, "ROTATE_180"))

    def test_visible_fraction_is_per_instance_and_threshold(self):
        crop = next(case for case in self.fixture["cases"] if case["operation"] == "CROP")
        fraction = crop["area"] / self.source["area"]
        self.assertAlmostEqual(fraction, 4 / 6)
        self.assertGreaterEqual(fraction, 0.5)
        self.assertLess(fraction, 0.7)

    def test_two_objects_share_the_same_rotation(self):
        first = self.source["mask"]
        second = ["......", "......", "....##", "....##"]
        first_rotated = transform_mask(first, "ROTATE_90_CW")
        second_rotated = transform_mask(second, "ROTATE_90_CW")
        self.assertEqual(first_rotated, ["....", "..##", "..##", "..##", "....", "...."])
        self.assertEqual(second_rotated, ["....", "....", "....", "....", "##..", "##.."])
        self.assertEqual(mask_statistics(second_rotated), ([0, 4, 2, 2], 4))

    def test_viewport_round_trip_keeps_canonical_coordinates(self):
        point = (1.25, 2.75)
        scale, offset_x, offset_y = 3.25, 17.5, -8.75
        screen = (point[0] * scale + offset_x, point[1] * scale + offset_y)
        restored = ((screen[0] - offset_x) / scale, (screen[1] - offset_y) / scale)
        self.assertLessEqual(abs(restored[0] - point[0]), 1e-6)
        self.assertLessEqual(abs(restored[1] - point[1]), 1e-6)

    def test_resize_nearest_uses_defined_pixel_centers(self):
        def source_indices(source_size, dest_size):
            return [min(source_size - 1, ((2 * index + 1) * source_size) // (2 * dest_size))
                    for index in range(dest_size)]

        self.assertEqual(source_indices(6, 3), [1, 3, 5])
        self.assertEqual(source_indices(3, 6), [0, 0, 1, 1, 2, 2])
        self.assertEqual(source_indices(1, 3), [0, 0, 0])

    def test_hole_mask_survives_exact_rotations(self):
        mask = ["#####", "#.#.#", "#...#", "#####"]
        rotated = transform_mask(mask, "ROTATE_90_CW")
        self.assertEqual(rotated, ["####", "#..#", "#.##", "#..#", "####"])
        self.assertEqual(mask_statistics(rotated), ([0, 0, 4, 5], 15))
        self.assertEqual(rotated[1][2], ".")
        self.assertEqual(rotated[2][1], ".")
        self.assertEqual(rotated[2][2], "#")

    def test_concave_l_shape_rotates_consistently(self):
        points = [[0, 0], [4, 0], [4, 1], [1, 1], [1, 4], [0, 4]]
        source = ["####..", "#.....", "#.....", "#....."]
        self.assertEqual(rasterize(points, 6, 4), source)
        rotated_points = transform_points(points, 6, 4, "ROTATE_90_CW")
        self.assertEqual(rasterize(rotated_points, 4, 6), transform_mask(source, "ROTATE_90_CW"))


if __name__ == "__main__":
    unittest.main()
