"""V28–V31 / CHK-152 and CHK-138: SLS deflection, crack width and inventory holds."""
import unittest

from tbdy_next.engineering.serviceability_checks import (
    beam_serviceability_check, evaluate_beam_serviceability,
    evaluate_slab_serviceability, slab_serviceability_check, ts500_crack_limit_mm,
    ts500_crack_width_mm, ts500_deflection_divisors,
)

BEAM_BENCHMARK = dict(
    b_mm=400, h_mm=600, d_mm=550, length_mm=7200,
    as_mm2=1206.3715789784806, ec_mpa=32000, es_mpa=200000,
    fck_mpa=30, fyk_mpa=420, w_g_n_per_mm=10, w_q_n_per_mm=5,
    rho_prime=0.0, gamma_t=2.0,
)
GE_CHK_138_BENCHMARK = {**BEAM_BENCHMARK, "total_span_divisor": 480.0}


def table(rows):
    return {"status": "CAPTURED", "rows": rows, "row_count": len(rows)}


def slab_source(with_packet=False):
    source = {
        "vs06_b1_geometry_source": {"table_reads": {
            "Area Assignments - Section Properties": table([
                dict(UniqueName="71", Label="F1", Story="Level", PropType="Slab", SectProp="Plate"),
                dict(UniqueName="72", Label="F2", Story="Level", PropType="Slab", SectProp="Plate")])}},
        "column_axial": {"r10_source": {"table_reads": {
            "Slab Property Definitions": table([dict(Name="Plate", PropType="Slab", Thickness="0.18")])}}},
    }
    if with_packet:
        source["slab_serviceability_inputs"] = {"panels": {"71": dict(
            combination_id="SLS-1", ln_mm=5400, delta_ig_mm=0.53, delta_iq_mm=0.44,
            lambda_delta_ig_mm=0.93, crack_at_mm2=6000, crack_c_mm=25,
            crack_sigma_s_mpa=210, crack_limit_mm=0.30)}}
    return source


def beam_source(with_packet=False):
    source = {"geometry_capture": {"tables": {"BEAM_CONNECTIVITY": table([
        dict(UniqueName="349", Label="B53", Story="Level", Length="7.2")])}}}
    if with_packet:
        source["beam_serviceability_inputs"] = {"beams": {"349": dict(
            combination_id="SLS-1", **BEAM_BENCHMARK,
            crack_a_mm=50, crack_c_mm=50, crack_bar_count=6,
            use_approx_07_fyd=True, source_reported_omega_mm=0.22)}}
    return source


class SlabServiceabilityTests(unittest.TestCase):
    def test_ge_chk_152_deflection_components(self):
        row = slab_serviceability_check(ln_mm=5400, delta_ig_mm=0.53,
                                        delta_iq_mm=0.44, lambda_delta_ig_mm=0.93)
        self.assertAlmostEqual(row["delta_total_mm"], 1.9, places=10)
        self.assertAlmostEqual(row["instant_limit_mm"], 15.0, places=10)
        self.assertAlmostEqual(row["total_limit_mm"], 22.5, places=10)
        self.assertEqual(row["deflection_status"], "Within limit")

    def test_bench_crack_01(self):
        self.assertAlmostEqual(ts500_crack_width_mm(6000, 25, 210),
                               0.1450528946934264, places=12)
        row = slab_serviceability_check(ln_mm=5400, crack_at_mm2=6000,
                                        crack_c_mm=25, crack_sigma_s_mpa=210)
        self.assertEqual(row["crack_status"], "Within limit")
        self.assertIsNone(row["delta_total_mm"])
        self.assertEqual(row["deflection_status"], "Unavailable")

    def test_strength_combination_keeps_deflection_unavailable(self):
        row = slab_serviceability_check(ln_mm=5400, combination_role="ULS",
                                        delta_ig_mm=0.53, delta_iq_mm=0.44,
                                        lambda_delta_ig_mm=0.93)
        self.assertEqual(row["deflection_status"], "Unavailable")
        self.assertIsNone(row["delta_total_mm"])
        self.assertIn("SLS", row["reason"])

    def test_missing_components_and_exceeding_limit(self):
        partial = slab_serviceability_check(ln_mm=5400, delta_ig_mm=0.53)
        self.assertEqual(partial["deflection_status"], "Unavailable")
        over = slab_serviceability_check(ln_mm=5400, delta_ig_mm=10,
                                         delta_iq_mm=16, lambda_delta_ig_mm=9)
        self.assertFalse(over["instant_ok"])
        self.assertFalse(over["total_ok"])
        self.assertEqual(over["deflection_status"], "Exceeds limit")
        with self.assertRaises(ValueError):
            slab_serviceability_check(ln_mm=0)

    def test_inventory_hold_and_packet_rows(self):
        held = evaluate_slab_serviceability(slab_source())
        self.assertEqual(held["expected"], 2)
        self.assertEqual(held["evaluated_deflection"], 0)
        self.assertEqual(held["evaluated_crack"], 0)
        self.assertEqual(held["counts"], {"Missing input": 2})
        self.assertIn("SLS", held["rows"][0]["reason"])
        live = evaluate_slab_serviceability(slab_source(with_packet=True))
        self.assertEqual(live["evaluated_deflection"], 1)
        self.assertEqual(live["evaluated_crack"], 1)
        row = next(r for r in live["rows"] if r["uid"] == "71")
        self.assertEqual(row["status"], "Within limit")
        self.assertEqual(row["combination_id"], "SLS-1")
        self.assertAlmostEqual(row["assigned_mm"], 180.0, places=6)
        empty = evaluate_slab_serviceability({})
        self.assertIsNone(empty["expected"])
        self.assertIn("Area Assignments", empty["missing_input"])


class BeamServiceabilityTests(unittest.TestCase):
    def test_ge_chk_138_cracked_inertia_deflection(self):
        row = beam_serviceability_check(**GE_CHK_138_BENCHMARK)
        self.assertAlmostEqual(row["x_cr_mm"], 126.37377991720257, places=8)
        self.assertAlmostEqual(row["i_cr_mm4"], 1622187797.3592992, places=4)
        self.assertAlmostEqual(row["i_eff_mm4"], 4360803427.017007, places=4)
        self.assertAlmostEqual(row["delta_g_mm"], 2.507565448204587, places=10)
        self.assertAlmostEqual(row["delta_q_mm"], 1.2537827241022934, places=10)
        self.assertAlmostEqual(row["delta_total_mm"], 8.776479068716053, places=10)
        self.assertAlmostEqual(row["instant_limit_mm"], 20.0, places=10)
        self.assertAlmostEqual(row["total_limit_mm"], 15.0, places=10)
        self.assertEqual(row["deflection_status"], "Within limit")
        self.assertEqual(row["deflection_method"], "SIMPLY_SUPPORTED_UDL")

    def test_ts500_table_13_3_default_and_resolvers(self):
        row = beam_serviceability_check(**BEAM_BENCHMARK)
        self.assertAlmostEqual(row["instant_limit_mm"], 7200.0 / 360.0, places=10)
        self.assertAlmostEqual(row["total_limit_mm"], 7200.0 / 240.0, places=10)
        self.assertEqual(ts500_deflection_divisors("roof_no_nonstructural"), (180.0, 240.0))
        self.assertEqual(ts500_deflection_divisors("floor_no_partition"), (360.0, 240.0))
        self.assertEqual(ts500_deflection_divisors("floor_with_partition"), (360.0, 480.0))
        self.assertEqual(ts500_deflection_divisors("strict_480_total_benchmark"), (360.0, 480.0))
        with self.assertRaisesRegex(ValueError, "UNKNOWN_PARTITION_CONDITION"):
            ts500_deflection_divisors("other")
        self.assertEqual(ts500_crack_limit_mm("indoor_normal"), 0.40)
        self.assertEqual(ts500_crack_limit_mm("indoor_humid"), 0.30)
        self.assertEqual(ts500_crack_limit_mm("outdoor_normal"), 0.30)
        self.assertEqual(ts500_crack_limit_mm("outdoor_humid"), 0.20)
        self.assertEqual(ts500_crack_limit_mm("aggressive"), 0.10)
        with self.assertRaisesRegex(ValueError, "UNKNOWN_ENVIRONMENT_CLASS"):
            ts500_crack_limit_mm("marine_unknown")

    def test_signed_moment_area_exact_cases_and_rho_prime(self):
        L = 7200.0
        w_g, w_q = 10.0, 5.0
        ss_udl = beam_serviceability_check(**BEAM_BENCHMARK)
        ss_ma = beam_serviceability_check(
            **{**BEAM_BENCHMARK, "w_g_n_per_mm": None, "w_q_n_per_mm": None},
            m_g_end1_nmm=0.0, m_g_end2_nmm=0.0, m_g_mid_nmm=w_g * L**2 / 8.0,
            m_q_end1_nmm=0.0, m_q_end2_nmm=0.0, m_q_mid_nmm=w_q * L**2 / 8.0,
        )
        self.assertEqual(ss_ma["deflection_method"], "SIGNED_END_MIDSPAN_MOMENT_AREA")
        self.assertAlmostEqual(ss_ma["delta_g_mm"], ss_udl["delta_g_mm"], places=10)
        self.assertAlmostEqual(ss_ma["delta_q_mm"], ss_udl["delta_q_mm"], places=10)

        ff_ma = beam_serviceability_check(
            **{**BEAM_BENCHMARK, "w_g_n_per_mm": None, "w_q_n_per_mm": None},
            m_g_end1_nmm=-w_g * L**2 / 12.0, m_g_end2_nmm=-w_g * L**2 / 12.0, m_g_mid_nmm=w_g * L**2 / 24.0,
            m_q_end1_nmm=-w_q * L**2 / 12.0, m_q_end2_nmm=-w_q * L**2 / 12.0, m_q_mid_nmm=w_q * L**2 / 24.0,
        )
        self.assertAlmostEqual(
            ff_ma["delta_g_mm"],
            w_g * L**4 / (384.0 * BEAM_BENCHMARK["ec_mpa"] * ff_ma["i_eff_mm4"]),
            places=10,
        )

        pc_ma = beam_serviceability_check(
            **{**BEAM_BENCHMARK, "w_g_n_per_mm": None, "w_q_n_per_mm": None},
            m_g_end1_nmm=-w_g * L**2 / 8.0, m_g_end2_nmm=0.0, m_g_mid_nmm=w_g * L**2 / 16.0,
            m_q_end1_nmm=-w_q * L**2 / 8.0, m_q_end2_nmm=0.0, m_q_mid_nmm=w_q * L**2 / 16.0,
        )
        self.assertAlmostEqual(
            pc_ma["delta_g_mm"],
            2.0 * w_g * L**4 / (384.0 * BEAM_BENCHMARK["ec_mpa"] * pc_ma["i_eff_mm4"]),
            places=10,
        )

        with_comp = beam_serviceability_check(**{**BEAM_BENCHMARK, "rho_prime": 0.01})
        self.assertAlmostEqual(with_comp["lambda_long_term"], 2.0 / 1.5, places=10)
        self.assertLess(with_comp["delta_total_mm"], ss_udl["delta_total_mm"])

    def test_ge_chk_138_crack_width_and_source_row(self):
        row = beam_serviceability_check(**BEAM_BENCHMARK, crack_a_mm=50, crack_c_mm=50,
                                        crack_bar_count=6, use_approx_07_fyd=True,
                                        source_reported_omega_mm=0.22)
        self.assertAlmostEqual(row["omega_mm"], 0.23043711222331534, places=12)
        self.assertAlmostEqual(row["crack_sigma_s_mpa"], 0.7 * 420 / 1.15, places=10)
        self.assertEqual(row["crack_status"], "Within limit")
        self.assertAlmostEqual(row["source_omega_ratio"], 0.55, places=10)
        self.assertTrue(row["h_exceeds_ln_over_15"])
        self.assertAlmostEqual(row["ln_over_15_mm"], 480.0, places=10)

    def test_strength_combination_and_missing_crack_evidence(self):
        strength = beam_serviceability_check(**BEAM_BENCHMARK, combination_role="ULS")
        self.assertEqual(strength["deflection_status"], "Unavailable")
        self.assertIsNone(strength["i_eff_mm4"])
        no_cover = beam_serviceability_check(**BEAM_BENCHMARK, crack_a_mm=50,
                                             crack_bar_count=6, use_approx_07_fyd=True)
        self.assertEqual(no_cover["crack_status"], "Unavailable")
        self.assertIsNone(no_cover["omega_mm"])
        no_stress = beam_serviceability_check(**BEAM_BENCHMARK, crack_a_mm=50,
                                              crack_c_mm=50, crack_bar_count=6)
        self.assertEqual(no_stress["crack_status"], "Unavailable")

    def test_uncracked_branch_and_invalid_geometry(self):
        light = beam_serviceability_check(**{**BEAM_BENCHMARK, "w_g_n_per_mm": 0.1,
                                             "w_q_n_per_mm": 0.05})
        self.assertAlmostEqual(light["i_eff_mm4"], light["i_c_mm4"], places=4)
        with self.assertRaises(ValueError):
            beam_serviceability_check(**{**BEAM_BENCHMARK, "d_mm": 0})

    def test_inventory_hold_and_packet_rows(self):
        held = evaluate_beam_serviceability(beam_source())
        self.assertEqual(held["expected"], 1)
        self.assertEqual(held["evaluated_deflection"], 0)
        row, = held["rows"]
        self.assertEqual(row["status"], "Missing input")
        self.assertAlmostEqual(row["clear_span_mm"], 7200.0, places=6)
        live = evaluate_beam_serviceability(beam_source(with_packet=True))
        self.assertEqual(live["evaluated_deflection"], 1)
        self.assertEqual(live["evaluated_crack"], 1)
        row, = live["rows"]
        self.assertEqual(row["status"], "Within limit")
        self.assertAlmostEqual(row["omega_mm"], 0.23043711222331534, places=12)
        empty = evaluate_beam_serviceability({})
        self.assertIsNone(empty["expected"])
        self.assertEqual(empty["rows"], [])


if __name__ == "__main__":
    unittest.main()