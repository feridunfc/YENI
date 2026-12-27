"""VS-A tests: hand-verified slab strip idealization & FE corner singularity fail-closed HOLD."""
from __future__ import annotations

import inspect
import math
import unittest

from tbdy_next.engineering import g2_contract
from tbdy_next.engineering.release_gate import evaluate_release_gate
from tbdy_next.engineering.serviceability_checks import (
    SLAB_FE_SINGULARITY_HOLD_STATUS,
    evaluate_slab_serviceability,
)
from tbdy_next.engineering.slab_flexure import (
    SLAB_FE_SINGULARITY_HOLD_STATUS as FLEX_FE_HOLD_STATUS,
    evaluate_slab_flexure,
)


def _slab_source(
    *,
    flex_panels: dict | None = None,
    sls_panels: dict | None = None,
    uid: str = "S100",
    label: str = "SL1",
    thickness_m: float = 0.25,
) -> dict:
    return {
        "geometry_capture": {
            "tables": {
                "SLAB_PROPERTIES": {
                    "status": "CAPTURED",
                    "row_count": 1,
                    "rows": [{"Name": "D25", "PropType": "Slab", "Thickness": str(thickness_m)}],
                },
            }
        },
        "vs06_b1_geometry_source": {
            "table_reads": {
                "Area Assignments - Section Properties": {
                    "status": "CAPTURED",
                    "row_count": 1,
                    "rows": [{"Story": "L2", "Label": label, "UniqueName": uid, "PropType": "Slab", "SectProp": "D25"}],
                },
                "Slab Property Definitions": {
                    "status": "CAPTURED",
                    "row_count": 1,
                    "rows": [{"Name": "D25", "PropType": "Slab", "Thickness": str(thickness_m)}],
                },
            }
        },
        "slab_flexure_inputs": {"panels": flex_panels or {}},
        "slab_serviceability_inputs": {"panels": sls_panels or {}},
    }


def _hand_sls_packet(
    *,
    m_g_knm_m: float,
    m_q_knm_m: float,
    ln_mm: float = 2900.0,
    h_mm: float = 250.0,
    fck_mpa: float = 35.0,
    fyk_mpa: float = 500.0,
    phi_mm: float = 10.0,
    s_mm: float = 150.0,
    fe_singularity_suspected: bool = False,
    m_ser_p95: float | None = None,
    peak_to_p95: float | None = None,
    shell_node_count: int | None = None,
) -> dict:
    b = 1000.0
    d = h_mm - 25.0
    ec = 33227.26
    es = 200000.0
    fctd = 0.35 * math.sqrt(fck_mpa) / 1.5
    as_area = (math.pi * phi_mm * phi_mm / 4.0) * (1000.0 / s_mm)
    n_e = es / ec
    i_c = b * h_mm**3 / 12.0
    x_cr = (-n_e * as_area + math.sqrt((n_e * as_area) ** 2 + 2.0 * b * n_e * as_area * d)) / b
    i_cr = b * x_cr**3 / 3.0 + n_e * as_area * (d - x_cr) ** 2
    m_cr = 2.5 * fctd * i_c / (0.5 * h_mm)
    m_ser = m_g_knm_m + m_q_knm_m
    m_ser_nmm = m_ser * 1e6
    if m_ser_nmm <= m_cr:
        i_eff = i_c
    else:
        r = m_cr / m_ser_nmm
        i_eff = (r**3) * i_c + (1.0 - r**3) * i_cr
    delta_ig = (5.0 / 48.0) * (m_g_knm_m * 1e6) * (ln_mm**2) / (ec * i_eff)
    delta_iq = (5.0 / 48.0) * (m_q_knm_m * 1e6) * (ln_mm**2) / (ec * i_eff)
    sigma_s = m_ser_nmm / (0.87 * d * as_area)
    pkt = {
        "combination_id": "SLS_GQ",
        "combination_role": "SLS",
        "ln_mm": ln_mm,
        "delta_ig_mm": delta_ig,
        "delta_iq_mm": delta_iq,
        "lambda_delta_ig_mm": 2.0 * delta_ig,
        "crack_at_mm2": 2.0 * 25.0 * s_mm,
        "crack_c_mm": 20.0,
        "crack_sigma_s_mpa": sigma_s,
        "fyk_mpa": fyk_mpa,
        "unrealistic_sls_steel_stress": sigma_s > fyk_mpa,
        "fe_singularity_suspected": fe_singularity_suspected,
    }
    if m_ser_p95 is not None:
        pkt["m_ser_p95_knm_m"] = m_ser_p95
    if peak_to_p95 is not None:
        pkt["m_ser_peak_to_p95_ratio"] = peak_to_p95
    if shell_node_count is not None:
        pkt["shell_node_count"] = shell_node_count
    return pkt


class VsASlabFeSingularityHoldTests(unittest.TestCase):
    def test_hand_oracle_2900mm_realistic_vs_fe_corner_spike(self) -> None:
        # Realistic uniform span (g+q ~ 12 kN/m2, M_g=8, M_q=2 kN.m/m < M_cr ~ 36 kN.m/m)
        ok_pkt = _hand_sls_packet(m_g_knm_m=8.0, m_q_knm_m=2.0)
        ok_res = evaluate_slab_serviceability(_slab_source(sls_panels={"S100": ok_pkt}))
        row_ok = ok_res["rows"][0]
        self.assertEqual(row_ok["status"], "Within limit")
        self.assertLess(row_ok["delta_total_mm"], 1.0)

        # Raw FE corner spike (analogous to 250/45 kN.m/m -> ~161 mm raw, sigma_s ~ 2890 MPa > fyk)
        spike_pkt = _hand_sls_packet(m_g_knm_m=251.142, m_q_knm_m=45.256)
        spike_res = evaluate_slab_serviceability(_slab_source(sls_panels={"S100": spike_pkt}))
        row_sp = spike_res["rows"][0]
        self.assertEqual(row_sp["status"], SLAB_FE_SINGULARITY_HOLD_STATUS)
        self.assertEqual(row_sp["deflection_status"], SLAB_FE_SINGULARITY_HOLD_STATUS)
        self.assertEqual(row_sp["crack_status"], SLAB_FE_SINGULARITY_HOLD_STATUS)
        self.assertTrue(row_sp["fe_singularity_held"])
        self.assertGreater(row_sp["delta_total_mm"], 150.0)  # raw forensic value preserved!
        self.assertIn("UNPHYSICAL_SLS_ELASTIC_STEEL_STRESS_EXCEEDS_FYK_DESIGN_STRIP_REQUIRED", row_sp["reason"])
        self.assertEqual(spike_res["fe_singularity_held_count"], 1)

    def test_genuine_sls_exceedance_stays_exceeds_limit(self) -> None:
        # Moderate physical stress (sigma_s <= 500 MPa) with genuine deflection exceedance on long span
        pkt = _hand_sls_packet(
            m_g_knm_m=28.0,
            m_q_knm_m=10.0,
            ln_mm=7000.0,
            h_mm=200.0,
            fe_singularity_suspected=False,
            m_ser_p95=34.0,
            peak_to_p95=1.12,
            shell_node_count=25,
        )
        self.assertLess(pkt["crack_sigma_s_mpa"], 500.0)
        res = evaluate_slab_serviceability(_slab_source(sls_panels={"S100": pkt}, thickness_m=0.20))
        row = res["rows"][0]
        self.assertEqual(row["deflection_status"], "Exceeds limit")
        self.assertEqual(row["status"], "Exceeds limit")
        self.assertFalse(row.get("fe_singularity_held", False))

    def test_uls_slab_twisting_singularity_held_vs_genuine_exceedance(self) -> None:
        # Corner twisting singularity: M12 = -2000 kN.m/m blows compression block limit
        twist_pkt = {
            "combination_id": "ULS_14G16Q",
            "strip_or_cut": "E1/J99",
            "face": "Top",
            "m11_knm_m": 374.5,
            "m22_knm_m": -33.8,
            "m12_knm_m": -1999.7,
            "d_mm": 225.0,
            "fcd_mpa": 23.33,
            "fyd_mpa": 434.78,
            "phi_1_mm": 10.0,
            "s_1_mm": 150.0,
            "phi_2_mm": 10.0,
            "s_2_mm": 150.0,
            "top_steel_provided": True,
        }
        res_tw = evaluate_slab_flexure(_slab_source(flex_panels={"S100": twist_pkt}))
        row_tw = res_tw["rows"][0]
        self.assertEqual(row_tw["status"], FLEX_FE_HOLD_STATUS)
        self.assertEqual(row_tw["raw_status"], "Exceeds strip capacity")
        self.assertEqual(row_tw["raw_reason"], "SECTION_COMPRESSION_LIMIT_EXCEEDED")
        self.assertTrue(row_tw["fe_singularity_held"])
        self.assertEqual(res_tw["fe_singularity_held_count"], 1)

        # Genuine ULS flexure exceedance (no twisting spike, no p95 spike)
        gen_pkt = {
            "combination_id": "ULS_14G16Q",
            "strip_or_cut": "E2/J12",
            "face": "Bottom",
            "m11_knm_m": 60.0,
            "m22_knm_m": 25.0,
            "m12_knm_m": 3.0,
            "d_mm": 225.0,
            "fcd_mpa": 23.33,
            "fyd_mpa": 434.78,
            "phi_1_mm": 10.0,
            "s_1_mm": 150.0,
            "phi_2_mm": 10.0,
            "s_2_mm": 150.0,
            "top_steel_provided": True,
            "fe_singularity_suspected": False,
        }
        res_gen = evaluate_slab_flexure(_slab_source(flex_panels={"S100": gen_pkt}))
        row_gen = res_gen["rows"][0]
        self.assertEqual(row_gen["status"], "Exceeds strip capacity")
        self.assertFalse(row_gen.get("fe_singularity_held", False))

    def test_g7_gate_blocks_on_fe_singularity_holds(self) -> None:
        summary = {
            "run_id": "RUN-VSA-01",
            "model": "GenericSlabTest.EDB",
            "provenance": {"input_sha256": "1" * 64, "results_sha256": "2" * 64},
            "slabs_and_supports": {
                "slab_thickness_status": "MEETS_MINIMUM",
                "failed_support_count": 0,
                "held_support_count": 0,
                "slab_flexure": {"expected": 10, "evaluated": 9, "exceedance_count": 0, "fe_singularity_held_count": 1},
                "slab_serviceability": {"expected": 10, "evaluated_deflection": 9, "evaluated_crack": 9, "deflection_exceedances": 0, "crack_exceedances": 0, "fe_singularity_held_count": 1},
            },
            "walls_and_joints": {"wall_capacity_shear_status": "WITHIN_LIMIT", "wall_sections_summary": {"axial_limit_exceedances": 0}},
        }
        gate = evaluate_release_gate(summary)
        g7 = next(g for g in gate["gates"] if g["id"] == "G7_WALLS_SLABS_AND_SUPPORTS")
        self.assertEqual(g7["status"], "HOLD")
        self.assertIn("SLAB_FLEXURE_FE_SINGULARITY_HOLD:1", g7["reasons"])
        self.assertIn("SLAB_SLS_FE_SINGULARITY_HOLD:1", g7["reasons"])
        self.assertEqual(gate["formal_compliance"], "NOT_PROVEN")
        self.assertEqual(gate["engineering_release"], "NOT_READY")

    def test_vsa_files_outside_g2_fingerprint_list(self) -> None:
        src = inspect.getsource(g2_contract.frame_implementation_sha256)
        for rel in (
            "engineering/phase2_supplemental_binder.py",
            "engineering/serviceability_checks.py",
            "engineering/slab_flexure.py",
            "engineer_summary_report.py",
            "engineering/release_gate.py",
        ):
            self.assertNotIn(rel, src)


if __name__ == "__main__":
    unittest.main()
