"""V27 / CHK-150: DB212 support cage, principal-strip benchmark and inventory holds."""
import unittest

from tbdy_next.engineering.slab_flexure import (
    db212_support_steel_check, evaluate_slab_flexure, principal_strip_flexure,
)

FYD = 420.0 / 1.15


def table(rows):
    return {"status": "CAPTURED", "rows": rows, "row_count": len(rows)}


def inventory_source(with_packet=False):
    assignments = [
        dict(UniqueName="71", Label="F1", Story="Level", PropType="Slab", SectProp="Plate"),
        dict(UniqueName="72", Label="F2", Story="Level", PropType="Slab", SectProp="Plate"),
        dict(UniqueName="73", Label="F185", Story="Base", PropType="Slab", SectProp="Mat"),
    ]
    properties = [dict(Name="Plate", PropType="Slab", Thickness="0.18"),
                  dict(Name="Mat", PropType="Mat", Thickness="0.6")]
    source = {
        "vs06_b1_geometry_source": {"table_reads": {
            "Area Assignments - Section Properties": table(assignments)}},
        "column_axial": {"r10_source": {"table_reads": {
            "Slab Property Definitions": table(properties)}}},
    }
    if with_packet:
        source["slab_flexure_inputs"] = {"panels": {"71": dict(
            m11_knm_m=40.0, m22_knm_m=20.0, m12_knm_m=10.0, d_mm=160.0,
            fcd_mpa=20.0, fyd_mpa=FYD, phi_1_mm=12.0, s_1_mm=130.0,
            phi_2_mm=12.0, s_2_mm=200.0, combination_id="ULS-1",
            strip_or_cut="middle strip X", face="Bottom", cage_revision="rev-1")}}
    return source


class Db212SupportSteelTests(unittest.TestCase):
    def test_ge_chk_150_support_cage(self):
        row = db212_support_steel_check(
            moment_tfm=-4.59, as_req_x_cm2_m=8.17, as_req_y_cm2_m=5.49,
            phi_x_mm=12, s_x_mm=130, phi_y_mm=12, s_y_mm=200, h_mm=180)
        self.assertEqual(row["required_face"], "Top")
        self.assertTrue(row["face_matches_sign"])
        self.assertAlmostEqual(row["as_provided_x_cm2_m"], 8.699795040710196, places=8)
        self.assertAlmostEqual(row["as_provided_y_cm2_m"], 5.654866776461628, places=8)
        self.assertAlmostEqual(row["provided_over_required_x"], 1.0648463942117743, places=8)
        self.assertTrue(row["satisfied"])

    def test_phi12_150_counterexample_and_wrong_face(self):
        thin = db212_support_steel_check(
            moment_tfm=-4.59, as_req_x_cm2_m=8.17, as_req_y_cm2_m=5.49,
            phi_x_mm=12, s_x_mm=150, phi_y_mm=12, s_y_mm=200, h_mm=180)
        self.assertAlmostEqual(thin["as_provided_x_cm2_m"], 7.539822368615503, places=8)
        self.assertFalse(thin["satisfied_x"])
        self.assertFalse(thin["satisfied"])
        wrong_face = db212_support_steel_check(
            moment_tfm=-4.59, as_req_x_cm2_m=8.17, as_req_y_cm2_m=5.49,
            phi_x_mm=12, s_x_mm=130, phi_y_mm=12, s_y_mm=200, h_mm=180,
            placed_face="Bottom")
        self.assertFalse(wrong_face["face_matches_sign"])
        self.assertFalse(wrong_face["satisfied"])
        positive = db212_support_steel_check(
            moment_tfm=4.59, as_req_x_cm2_m=8.17, as_req_y_cm2_m=5.49,
            phi_x_mm=12, s_x_mm=130, phi_y_mm=12, s_y_mm=200, h_mm=180)
        self.assertEqual(positive["required_face"], "Bottom")

    def test_zero_moment_and_invalid_inputs_raise(self):
        args = dict(moment_tfm=-4.59, as_req_x_cm2_m=8.17, as_req_y_cm2_m=5.49,
                    phi_x_mm=12, s_x_mm=130, phi_y_mm=12, s_y_mm=200, h_mm=180)
        with self.assertRaises(ValueError):
            db212_support_steel_check(**{**args, "moment_tfm": 0})
        with self.assertRaises(ValueError):
            db212_support_steel_check(**{**args, "placed_face": "Side"})
        with self.assertRaises(ValueError):
            db212_support_steel_check(**{**args, "s_x_mm": 0})


class PrincipalStripTests(unittest.TestCase):
    def test_bench_slab_tensor_01(self):
        row = principal_strip_flexure(
            m11_knm_m=40, m22_knm_m=20, m12_knm_m=10, d_mm=160,
            fcd_mpa=20, fyd_mpa=FYD, phi_1_mm=12, s_1_mm=130, phi_2_mm=12, s_2_mm=200)
        self.assertAlmostEqual(row["principal_m1_knm_m"], 44.14213562373095, places=8)
        self.assertAlmostEqual(row["principal_m2_knm_m"], 15.85786437626905, places=8)
        self.assertAlmostEqual(row["principal_angle_deg"], 22.5, places=8)
        self.assertAlmostEqual(row["as1_required_mm2_m"], 798.180052102507, places=8)
        self.assertAlmostEqual(row["as2_required_mm2_m"], 276.510185, places=5)
        self.assertAlmostEqual(row["mr1_selected_knm_m"], 47.867845599934185, places=8)
        self.assertAlmostEqual(row["mr2_selected_knm_m"], 31.789596643, places=6)
        self.assertTrue(row["satisfied"])

    def test_omitting_m12_changes_demand(self):
        row = principal_strip_flexure(
            m11_knm_m=40, m22_knm_m=20, m12_knm_m=0, d_mm=160, fcd_mpa=20, fyd_mpa=FYD)
        self.assertAlmostEqual(row["principal_m1_knm_m"], 40.0, places=8)
        self.assertAlmostEqual(row["as1_required_mm2_m"], 719.254881, places=5)
        self.assertIsNone(row["satisfied"])

    def test_compression_limit_and_invalid_steel(self):
        with self.assertRaises(ValueError):
            principal_strip_flexure(m11_knm_m=4000, m22_knm_m=20, m12_knm_m=10,
                                    d_mm=160, fcd_mpa=20, fyd_mpa=FYD)
        with self.assertRaises(ValueError):
            principal_strip_flexure(m11_knm_m=40, m22_knm_m=20, m12_knm_m=10,
                                    d_mm=160, fcd_mpa=20, fyd_mpa=FYD,
                                    phi_1_mm=12, s_1_mm=0)


class SlabFlexureInventoryTests(unittest.TestCase):
    def test_missing_packets_stay_missing_input(self):
        data = evaluate_slab_flexure(inventory_source())
        self.assertEqual(data["expected"], 2)
        self.assertEqual(data["evaluated"], 0)
        self.assertEqual(data["counts"], {"Missing input": 2})
        for row in data["rows"]:
            self.assertEqual(row["status"], "Missing input")
            self.assertIn("M11/M22/M12", row["reason"])
            self.assertIsNone(row["as1_required_mm2_m"])
        self.assertNotIn("73", [r["uid"] for r in data["rows"]])

    def test_packet_row_binds_identity_and_benchmark(self):
        data = evaluate_slab_flexure(inventory_source(with_packet=True))
        self.assertEqual(data["evaluated"], 1)
        row = next(r for r in data["rows"] if r["uid"] == "71")
        self.assertEqual(row["status"], "Satisfies strip demand")
        self.assertEqual(row["combination_id"], "ULS-1")
        self.assertEqual(row["cage_revision"], "rev-1")
        self.assertAlmostEqual(row["thickness_mm"], 180.0, places=6)
        self.assertAlmostEqual(row["principal_m1_knm_m"], 44.14213562373095, places=8)

    def test_incomplete_packet_and_missing_table(self):
        source = inventory_source(with_packet=True)
        del source["slab_flexure_inputs"]["panels"]["71"]["m12_knm_m"]
        data = evaluate_slab_flexure(source)
        self.assertEqual(data["evaluated"], 0)
        self.assertEqual(data["counts"], {"Missing input": 2})
        empty = evaluate_slab_flexure({})
        self.assertIsNone(empty["expected"])
        self.assertEqual(empty["rows"], [])
        self.assertIn("Area Assignments", empty["missing_input"])


if __name__ == "__main__":
    unittest.main()