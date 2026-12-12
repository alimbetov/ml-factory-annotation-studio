"""Synthetic policy checks. They do not execute the Annotation Studio."""

import sys
import unittest
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/simulations"))
from policy_reference import crop_decision, resize_decision, topology  # noqa: E402


class PolicyReferenceTests(unittest.TestCase):
    def test_crop_does_not_leave_visible_unlabelled_fragment(self):
        self.assertEqual(crop_decision(6, 4, Fraction(7, 10)), "REJECT_VARIANT")
        self.assertEqual(crop_decision(6, 4, Fraction(1, 2)), "KEEP_VISIBLE_INSTANCE")
        self.assertEqual(crop_decision(4, 1, Fraction(7, 10)), "REJECT_VARIANT")

    def test_zero_visibility_and_threshold_boundary(self):
        self.assertEqual(crop_decision(6, 0, Fraction(7, 10)), "REMOVE_INVISIBLE_INSTANCE")
        self.assertEqual(crop_decision(4, 2, Fraction(1, 2)), "KEEP_VISIBLE_INSTANCE")
        with self.assertRaises(ValueError):
            crop_decision(0, 0, Fraction(1, 2))

    def test_resize_rejects_hole_loss(self):
        before = ["###", "#.#", "###"]
        after = ["##", "##"]
        self.assertEqual(topology(before), (1, 1))
        self.assertEqual(topology(after), (1, 0))
        self.assertEqual(resize_decision(before, after), "REJECT_TOPOLOGY_CHANGE")

    def test_resize_rejects_object_loss_and_allows_unchanged_topology(self):
        self.assertEqual(resize_decision(["#.", ".."], ["."]), "REJECT_TOPOLOGY_CHANGE")
        self.assertEqual(resize_decision(["#.", ".."], ["##..", "##..", "....", "...."]), "KEEP_VARIANT")


if __name__ == "__main__":
    unittest.main()
