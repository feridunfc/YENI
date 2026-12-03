"""End-specific shear regression and the KB201 reported alternatives."""
import unittest

from tbdy_next.engineering.beam_end_shear import _end_check, _face_rows, _sways


def row(case, step, v2, *, x=7.2, element="span", local=7.2):
    return ("B", x, element, local, case, step, 0, 0, v2, 0, 0, 0, 0)


def capacities(positive, negative):
    return {"engineer_selection": {"capacity": {
        "status": "BEAM_CAPACITY_REFERENCE", "positive_m3_knm": positive, "negative_m3_knm": negative}}}


class PhysicalEndShear(unittest.TestCase):
    def setUp(self):
        self.steps = {"G": ("Single Value",), "EQ": ("Max", "Min")}
        self.controls = {"EQ": {"combination": "CAP", "d_factor": 2.5}}
        self.beam = {"clear_span_mm": 7200, "end_offsets_applied": True,
                     "ends": {"I": capacities(33.19, -24.0), "J": capacities(12.0, -43.65)}}
        self.sways = _sways(self.beam, 1)

    def check_end(self, rows, vr=40):
        return _end_check((7.2, "span", 7.2), rows, self.steps, {"G"}, {"EQ"},
                          self.controls, self.sways, vr)

    def test_kb201_candidates_and_raw_floor(self):
        rows = [row("G", "", 16.92), row("EQ", "Max", 24.39), row("EQ", "Min", -19)]
        control = [row("CAP", "Max", 23.89), row("CAP", "Min", -20)]
        without = self.check_end(rows)
        self.assertAlmostEqual(without["ve_kn"], 27.5922222222)
        self.assertEqual(without["branch"], "END_MOMENT_MECHANISM")
        self.assertEqual((without["mechanism"]["mp_i_knm"], without["mechanism"]["mp_j_knm"]), (33.19, -43.65))
        partial = self.check_end(rows + control[:1])
        self.assertEqual((partial["controls_observed"], partial["ve_kn"]), (0, without["ve_kn"]))
        capped = self.check_end(rows + control)
        self.assertEqual((capped["d_control"]["v2_kn"], capped["ve_kn"], capped["branch"]),
                         (23.89, 24.39, "RAW_SEISMIC_VD_FLOOR"))
        rows[1] = row("EQ", "Max", 21)
        self.assertEqual(self.check_end(rows + control)["branch"], "SAME_CUT_D_CONTROL")
        rows[1] = row("EQ", "Max", 30)
        high = self.check_end(rows + control, vr=29)
        self.assertEqual((high["ve_kn"], high["status"]), (30, "EXCEEDS_CONFINEMENT_VR"))
        self.assertEqual(self.check_end(rows, vr=30)["status"], "WITHIN_CONFINEMENT_VR")

    def test_signed_sway_depends_on_the_gravity_at_each_face(self):
        rows = [row("G", "", -20), row("EQ", "Max", 9), row("EQ", "Min", -8)]
        first = self.check_end(rows)
        self.assertEqual(first["mechanism"]["signed_ve_kn"], -25)
        self.assertEqual((first["mechanism"]["mp_i_knm"], first["mechanism"]["mp_j_knm"]), (-24, 12))
        rows[0] = row("G", "", 16.92)
        second = self.check_end(rows)
        self.assertAlmostEqual(second["mechanism"]["signed_ve_kn"], 27.5922222222)
        self.assertEqual(_sways({**self.beam, "end_offsets_applied": False}, 1.4), [])
        self.assertAlmostEqual(_sways(self.beam, 1.4)[0]["mp_i_knm"], 1.4 * 33.19)

    def test_cut_requires_the_span_side_and_both_station_coordinates(self):
        grid = {(0, "left", 0): 1, (0.3, "left", 0.3): 1, (0.3, "span", 0): 1, (7.2, "span", 6.9): 1}
        a = row("G", "", -200, x=0.3, element="left", local=0.3)
        b = row("G", "", -150, x=0.3, local=0)
        wrong = row("CAP", "Max", 1, x=0.3, local=0.3)
        self.assertEqual(_face_rows("I", 0.3, grid, [a, b, wrong]), ((0.3, "span", 0), [b]))
        self.assertEqual(_face_rows("J", 0.3, grid, [a, b, wrong]), ((0.3, "left", 0.3), [a]))
        self.assertEqual(_face_rows("I", 0.3, grid, [a, wrong]), (None, []))

    def test_missing_or_duplicate_nongoverning_step_blocks_the_end(self):
        rows = [row("G", "", 18), row("EQ", "Max", 12)]
        for incomplete in (rows, rows + [rows[-1]], rows + [row("EQ", "Min", -7), rows[0]]):
            with self.subTest(rows=len(incomplete)):
                self.assertIsNone(self.check_end(incomplete)["ve_kn"])
