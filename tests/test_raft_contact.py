import unittest

from tbdy_next.engineering.raft_contact import _resultant, _samples, corner_areas


class RaftContactTests(unittest.TestCase):
    def test_distorted_element_has_unequal_corner_areas_in_both_orders(self):
        pts = [(0, 0, 0), (4, 0, 0), (2, 2, 0), (0, 2, 0)]
        expected = [5/3, 5/3, 4/3, 4/3]
        for ring, weights in [(pts, expected), (pts[::-1], expected[::-1])]:
            for actual, target in zip(corner_areas(ring), weights):
                self.assertAlmostEqual(actual, target)
        self.assertEqual(corner_areas([pts[0], pts[2], pts[3]]), [2/3]*3)
        with self.assertRaises(ValueError):
            corner_areas([pts[0], pts[2], pts[1], pts[3]])

    def test_shared_support_counts_only_selected_area_and_keeps_tension(self):
        joint = {"xyz_m": [3, 4, 0], "support_area_m2": 4, "cases": {"a": [-0.01, 40], "b": [0.02, -80]}}
        rows, error = _samples({"A": joint}, {"A": [1, 2]}, {"a": 1, "b": 1}, 1000)
        self.assertEqual(error, 0)
        self.assertEqual(rows[0][3:], (-10, -10))
        for pressure in (3, 4):
            self.assertEqual(_resultant(rows, [1, 1, 0], pressure), [-30, -90, 60])

    def test_missing_or_opposite_signed_reaction_cannot_qualify(self):
        base = {"xyz_m": [0, 0, 0], "support_area_m2": 2, "cases": {"a": [-0.01, 20]}}
        for updates in [{"cases": {}}, {"cases": {"a": [-0.01, -20]}}, {"support_area_m2": 0.5}]:
            with self.assertRaises(ValueError):
                _samples({"A": {**base, **updates}}, {"A": [1]}, {"a": 1}, 1000)
