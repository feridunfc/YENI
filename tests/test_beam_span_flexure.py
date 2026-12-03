import math
import unittest

from tbdy_next.engineering.beam_span_flexure import _face_result


class SpanFlexureTests(unittest.TestCase):
    def face(self, moment, offset=50, count=3):
        area = math.pi * 16**2 / 4
        cage = {"bars": [{"x2_mm": sign * (300 - offset), "diameter_mm": 16, "area_mm2": area}
                         for sign in (1, -1) for _ in range(count)]}
        for face in ("top", "bottom"):
            cage[f"area_{face}_mm2"] = count * area
            cage[f"effective_{face}_centroid_mm"] = offset
        beam = {"width_mm": 400, "height_mm": 600, "engineer_midspan": cage}
        vector = ("beam", 4, "beam-1", 4, "G", "", 0, 0, 0, 0, 0, 0, moment)
        return _face_result(vector, beam, {"G": "STATIC_SIGNED_VECTOR"}, 20, 420 / 1.15)

    def test_rectangular_example_and_provided_steel_failure(self):
        point = self.face(218.884428, count=6)
        self.assertAlmostEqual(point["required_mm2"], 1154.7963219454905)
        self.assertAlmostEqual(point["provided_mm2"], 6 * math.pi * 16**2 / 4)
        self.assertEqual(point["decision"], "PROVIDED_MEETS_FLEXURAL_DEMAND")
        self.assertEqual(self.face(218.884428)["decision"], "INSUFFICIENT_FLEXURAL_STEEL")

    def test_moment_sign_centroid_and_rectangular_limit(self):
        self.assertEqual(self.face(-100)["tension_face"], "TOP")
        self.assertEqual(self.face(100)["tension_face"], "BOTTOM")
        self.assertAlmostEqual(self.face(-100)["required_mm2"], self.face(100)["required_mm2"])
        self.assertGreater(self.face(100, offset=100)["required_mm2"], self.face(100)["required_mm2"])
        limit = self.face(2000)
        self.assertIsNone(limit["required_mm2"])
        self.assertEqual(limit["decision"], "SECTION_LIMIT_EXCEEDED")
