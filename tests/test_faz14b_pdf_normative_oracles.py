"""Faz 14B: official PDF normative fixes (TBDY 2018 / TS 500 / TS 498) and synthetic oracles."""
from __future__ import annotations

import inspect
import math
import unittest

from tbdy_next.column_engine.csi_geometry import LocalSectionDims
from tbdy_next.column_engine.scwb_kernel import JointCase, MemberMomentCapacity, compute_scwb_joint_result
from tbdy_next.column_engine.section_capacity import Bar, Material, Section
from tbdy_next.column_engine.ts500_column import axial_compression_caps_kn, sway_phi_reference
from tbdy_next.engineering import g2_contract, phase2_supplemental_binder
from tbdy_next.engineering.column_gates import assess_section_with_core_protections
from tbdy_next.engineering.coupling_beam_design import evaluate_coupling_beams, size_coupling_beam_diagonal_rebar
from tbdy_next.engineering.model_audit_gate import (
    TBDY_TABLE_4_3_LIVE_PARTICIPATION,
    audit_tbdy_model_by_coefficients,
    tbdy_table_4_3_min_n,
)
from tbdy_next.engineering.pier_height_design import joint_friction, section_dimensions
from tbdy_next.engineering.pier_seismic_shear import wall_capacity_shear_check
from tbdy_next.engineering.serviceability_checks import ts500_deflection_divisors
from tbdy_next.engineering.wall_boundary import _section_minima
from tbdy_next.engineering.wall_overturning import evaluate_wall_overturning_rules
from tbdy_next.normative_basis import eq_4_9_lambda, eq_4_34_effective_drift


class _PassSolver:
    def assess(self, _n: float, _m2: float, _m3: float) -> dict:
        return {"status": "WITHIN_SCENARIO_SURFACE", "reason": None, "utilization": 0.42}


def _synthetic_coupling_fixture(*, length_m: float, v2_kn: float, fck_mpa: float = 35.0) -> tuple[dict, dict]:
    x_p2 = 4.0 + length_m
    pts = [
        {"UniqueName": "P0", "X": "0.0", "Y": "0.0", "Z": "3.0"},
        {"UniqueName": "P1", "X": "4.0", "Y": "0.0", "Z": "3.0"},
        {"UniqueName": "P2", "X": f"{x_p2:.4f}", "Y": "0.0", "Z": "3.0"},
        {"UniqueName": "P3", "X": f"{5.0 + x_p2:.4f}", "Y": "0.0", "Z": "3.0"},
        {"UniqueName": "W1a", "X": "3.0", "Y": "0.0", "Z": "0.0"},
        {"UniqueName": "W1b", "X": "4.0", "Y": "0.0", "Z": "0.0"},
        {"UniqueName": "W1c", "X": "3.0", "Y": "0.0", "Z": "3.0"},
        {"UniqueName": "W1e", "X": "3.0", "Y": "0.0", "Z": "6.0"},
        {"UniqueName": "W1f", "X": "4.0", "Y": "0.0", "Z": "6.0"},
        {"UniqueName": "W2a", "X": f"{x_p2:.4f}", "Y": "0.0", "Z": "0.0"},
        {"UniqueName": "W2b", "X": f"{1.0 + x_p2:.4f}", "Y": "0.0", "Z": "0.0"},
        {"UniqueName": "W2d", "X": f"{1.0 + x_p2:.4f}", "Y": "0.0", "Z": "3.0"},
        {"UniqueName": "W2e", "X": f"{x_p2:.4f}", "Y": "0.0", "Z": "6.0"},
        {"UniqueName": "W2f", "X": f"{1.0 + x_p2:.4f}", "Y": "0.0", "Z": "6.0"},
    ]
    w_conn = [
        {"UniqueName": "W1", "WallBay": "PW1", "Story": "S1", "UniquePt1": "W1a", "UniquePt2": "W1b", "UniquePt3": "P1", "UniquePt4": "W1c"},
        {"UniqueName": "W1U", "WallBay": "PW1", "Story": "S2", "UniquePt1": "W1c", "UniquePt2": "P1", "UniquePt3": "W1f", "UniquePt4": "W1e"},
        {"UniqueName": "W2", "WallBay": "PW2", "Story": "S1", "UniquePt1": "W2a", "UniquePt2": "W2b", "UniquePt3": "W2d", "UniquePt4": "P2"},
        {"UniqueName": "W2U", "WallBay": "PW2", "Story": "S2", "UniquePt1": "P2", "UniquePt2": "W2d", "UniquePt3": "W2f", "UniquePt4": "W2e"},
    ]
    b_conn = [
        {"UniqueName": "101", "Story": "S1", "UniquePtI": "P1", "UniquePtJ": "P2"},
    ]
    rs = {
        "LoadCase": ["Grav_Ult", "Duct_SeisX"],
        "V2": [v2_kn, v2_kn],
        "P": [0.0, 0.0],
        "T": [0.0, 0.0],
    }
    source = {
        "geometry_capture": {
            "tables": {
                "BEAM_CONNECTIVITY": {"rows": b_conn},
                "COLUMN_CONNECTIVITY": {"rows": []},
                "RECTANGULAR_SECTIONS": {"rows": [{"Name": "B60x70", "t3": "0.70", "t2": "0.60", "Material": "C35"}]},
                "FRAME_ASSIGNMENTS": {"rows": [{"UniqueName": "101", "AnalysisSect": "B60x70"}]},
            }
        },
        "vs06_b1_geometry_source": {
            "table_reads": {
                "Wall Object Connectivity": {"status": "CAPTURED", "rows": w_conn},
                "Point Object Connectivity": {"status": "CAPTURED", "rows": pts},
                "Area Assignments - Section Properties": {
                    "rows": [
                        {"UniqueName": wid, "PropType": "Wall", "SectProp": "SW30"}
                        for wid in ("W1", "W1U", "W2", "W2U")
                    ]
                },
                "Wall Property Definitions - Specified": {"rows": [{"Name": "SW30", "Thickness": "0.30"}]},
            }
        },
        "analysis_basis": {"design_groups": {"gravity": ["Grav_Ult"], "ductile": ["Duct_SeisX"]}},
        "column_axial": {"r10_source": {"beam_force_source": {"rowsets": {"101": rs}}}},
    }
    beam_entry = {
        "member_id": "101",
        "label": "CB1",
        "story": "S1",
        "point_i": "P1",
        "point_j": "P2",
        "width_mm": 600.0,
        "height_mm": 700.0,
        "fyk_mpa": 420.0,
        "length_mm": length_m * 1000.0,
        "clear_span_mm": length_m * 1000.0 - 400.0,
        "end_offsets_mm": {"I": 200.0, "J": 200.0},
        "selected_design": {"status": "CONDITIONAL_DESIGN_CALCULATED"},
        "engineer_shear_ve": {"gravity_shear_vdy_kn": 40.0},
        "engineer_stirrups": {
            "effective_depth_mm": 650.0,
            "confinement": {"vr_conservative_kn": 2500.0},
            "span": {"vr_conservative_kn": 2500.0},
            "vr_max_kn": 2500.0,
        },
        "ends": {
            "I": {"engineer_selection": {"max_longitudinal_diameter_mm": 16.0, "capacity": {"positive_m3_knm": 120.0, "negative_m3_knm": 120.0}}},
            "J": {"engineer_selection": {"max_longitudinal_diameter_mm": 16.0, "capacity": {"positive_m3_knm": 120.0, "negative_m3_knm": 120.0}}},
        },
    }
    stages = {
        "beam_r10": {"beams": [beam_entry]},
        "extra": {
            "checks": [{
                "check_id": "concrete_fck_25",
                "items": [{"material_name": "C35", "fck_mpa": f"{fck_mpa:.1f}"}],
            }]
        },
    }
    return source, stages


def _generic_coeff_snapshot(*, live_factor: float) -> dict:
    return {
        "preflight_inputs": {
            "mass_source": {
                "dead_factor": 1.0,
                "live_factor": live_factor,
                "weight_includes_live": False,
            }
        }
    }


class Faz14BPdfNormativeOraclesTests(unittest.TestCase):
    def test_coupling_beam_eq_7_20_or_7_21_label_and_eq_7_22_upper_limit(self) -> None:
        # Short + low shear: qualifies for §7.4 (ln/h <= 2.0, but V <= 1.5*bw*d*fctd)
        src_sl, stg_sl = _synthetic_coupling_fixture(length_m=1.6, v2_kn=120.0)
        res_sl = evaluate_coupling_beams(src_sl, stg_sl)
        b_sl = res_sl["beams"][0]
        self.assertTrue(b_sl["qualifies_for_tbdy_7_4_ductile_beam"])
        self.assertFalse(b_sl["diagonal_reinforcement_required"])
        self.assertNotIn("TBDY_7_6_8_2_DIAGONAL_CAGE_REQUIRED", b_sl["failures"])
        expected_eq_7_22 = 0.85 * 600.0 * 650.0 * math.sqrt(35.0) / 1000.0
        self.assertAlmostEqual(b_sl["eq_7_22_shear_upper_limit_kn"], expected_eq_7_22, delta=1.0)

        # Long + high shear: qualifies for §7.4 (ln/h > 2.0 even though V > 1.5*bw*d*fctd)
        src_lh, stg_lh = _synthetic_coupling_fixture(length_m=3.4, v2_kn=900.0)
        res_lh = evaluate_coupling_beams(src_lh, stg_lh)
        b_lh = res_lh["beams"][0]
        self.assertTrue(b_lh["qualifies_for_tbdy_7_4_ductile_beam"])
        self.assertFalse(b_lh["diagonal_reinforcement_required"])
        self.assertNotIn("TBDY_7_6_8_2_DIAGONAL_CAGE_REQUIRED", b_lh["failures"])

        # Short + high shear: BOTH fail -> diagonal cage required with Eq. 7.21 label
        src_sh, stg_sh = _synthetic_coupling_fixture(length_m=1.6, v2_kn=900.0)
        res_sh = evaluate_coupling_beams(src_sh, stg_sh)
        b_sh = res_sh["beams"][0]
        self.assertFalse(b_sh["qualifies_for_tbdy_7_4_ductile_beam"])
        self.assertTrue(b_sh["diagonal_reinforcement_required"])
        self.assertIn("TBDY_7_6_8_2_DIAGONAL_CAGE_REQUIRED", b_sh["failures"])
        self.assertEqual(b_sh["diagonal_reinforcement"]["tbdy_clause"], "TBDY 2018 §7.6.8.2 / Eq. 7.21")

        # Eq. (7.22) shear crushing limit exceedance
        src_crush, stg_crush = _synthetic_coupling_fixture(length_m=1.6, v2_kn=2100.0)
        b_crush = evaluate_coupling_beams(src_crush, stg_crush)["beams"][0]
        self.assertIn("TBDY_7_6_8_2_EQ_7_22_SHEAR_UPPER_LIMIT_EXCEEDED", b_crush["failures"])

        # Direct sizing helper also reports Eq. 7.21 on all paths
        sized = size_coupling_beam_diagonal_rebar(ve_kn=900.0, ln_mm=1200.0, h_mm=700.0, bw_mm=600.0, fyd_mpa=365.2)
        self.assertEqual(sized["tbdy_clause"], "TBDY 2018 §7.6.8.2 / Eq. 7.21")
        bad = size_coupling_beam_diagonal_rebar(ve_kn=-1.0, ln_mm=1200.0, h_mm=700.0, bw_mm=600.0, fyd_mpa=365.2)
        self.assertEqual(bad["tbdy_clause"], "TBDY 2018 §7.6.8.2 / Eq. 7.21")
        huge = size_coupling_beam_diagonal_rebar(ve_kn=5000.0, ln_mm=1200.0, h_mm=700.0, bw_mm=600.0, fyd_mpa=365.2)
        self.assertEqual(huge["tbdy_clause"], "TBDY 2018 §7.6.8.2 / Eq. 7.21")

    def test_ts500_table_13_3_and_mcr_2_5_preserved(self) -> None:
        self.assertEqual(ts500_deflection_divisors("floor_with_partition"), (480.0, 240.0))
        self.assertEqual(ts500_deflection_divisors("strict_480_total_benchmark"), (360.0, 480.0))
        self.assertEqual(ts500_deflection_divisors("floor_no_partition"), (360.0, 240.0))
        self.assertIn("2.5 * fctd_mpa * i_c / (0.5 * h)", inspect.getsource(phase2_supplemental_binder))

    def test_wall_overturning_4_3_2_4_and_4_3_4_5_6_and_compound_hold(self) -> None:
        # Compound pier unresolved -> fail-closed HOLD
        held = evaluate_wall_overturning_rules(
            m_dev_by_wall_knm={"W1": 300.0, "W2": 200.0},
            m_o_knm=1000.0,
            compound_pier_hold_count=2,
        )
        self.assertEqual(held["status"], "HOLD_COMPOUND_PIER_UNRESOLVED")
        self.assertIsNone(held["r_factor_multiplier"])
        self.assertEqual(held["formal_compliance"], "NOT_PROVEN")
        self.assertEqual(held["engineering_release"], "NOT_READY")

        # Valid HIGH_DUAL: α_S = 0.50 in (0.40, 0.75), single max 0.25 <= 1/3, each edge axis >= 1/6
        ok = evaluate_wall_overturning_rules(
            m_dev_by_wall_knm={"W1": 250.0, "W2": 250.0},
            m_o_knm=1000.0,
            edge_axis_wall_ids={"LEFT": ["W1"], "RIGHT": ["W2"]},
            ductility_class="HIGH_DUAL",
        )
        self.assertEqual(ok["r_factor_multiplier"], 1.0)
        self.assertTrue(ok["d_unchanged"])
        self.assertEqual(ok["system_band_status"], "WITHIN_DUAL_BAND_4_3_4_5")
        self.assertAlmostEqual(ok["alpha_s"], 0.50, places=6)

        # Single wall > Mo/3 -> R multiplied by 0.8, D unchanged
        single_pen = evaluate_wall_overturning_rules(
            m_dev_by_wall_knm={"W1": 400.0, "W2": 200.0},
            m_o_knm=1000.0,
            ductility_class="HIGH_DUAL",
        )
        self.assertFalse(single_pen["clause_4_3_2_4"]["single_wall_le_one_third"])
        self.assertEqual(single_pen["r_factor_multiplier"], 0.8)
        self.assertTrue(single_pen["d_unchanged"])

        # Edge axis < Mo/6 -> R multiplied by 0.8, D unchanged
        edge_pen = evaluate_wall_overturning_rules(
            m_dev_by_wall_knm={"W1": 100.0, "W2": 250.0, "W3": 250.0},
            m_o_knm=1000.0,
            edge_axis_wall_ids={"LEFT": ["W1"], "RIGHT": ["W2"]},
            ductility_class="HIGH_DUAL",
        )
        self.assertFalse(edge_pen["clause_4_3_2_4"]["edge_axis_ge_one_sixth"])
        self.assertEqual(edge_pen["r_factor_multiplier"], 0.8)
        self.assertTrue(edge_pen["d_unchanged"])

        # α_S bands: HIGH_DUAL >= 0.75, HIGH_DUAL <= 0.40, MIXED_LIMITED >= 0.75 / < 0.75
        hi = evaluate_wall_overturning_rules(m_dev_by_wall_knm={"W1": 300.0, "W2": 300.0, "W3": 200.0}, m_o_knm=1000.0, ductility_class="HIGH_DUAL")
        self.assertEqual(hi["system_band_status"], "EXCEEDS_0_75_USE_WALL_ONLY_R_D_BYS")
        lo = evaluate_wall_overturning_rules(m_dev_by_wall_knm={"W1": 200.0, "W2": 150.0}, m_o_knm=1000.0, ductility_class="HIGH_DUAL")
        self.assertEqual(lo["system_band_status"], "BELOW_0_40_BYS_STEP_PENALTY")
        mix_ok = evaluate_wall_overturning_rules(m_dev_by_wall_knm={"W1": 300.0, "W2": 300.0, "W3": 200.0}, m_o_knm=1000.0, ductility_class="MIXED_LIMITED")
        self.assertEqual(mix_ok["system_band_status"], "SATISFIES_MIXED_MIN_0_75_4_3_4_6")
        mix_fail = evaluate_wall_overturning_rules(m_dev_by_wall_knm={"W1": 250.0, "W2": 250.0}, m_o_knm=1000.0, ductility_class="MIXED_LIMITED")
        self.assertEqual(mix_fail["system_band_status"], "FAIL_MIXED_BELOW_0_75_4_3_4_6")

    def test_tbdy_table_4_3_live_participation_and_coefficient_audit(self) -> None:
        for occ in ("residential", "office", "hotel", "hospital", "parking"):
            self.assertEqual(tbdy_table_4_3_min_n(occ), 0.30)
        for occ in ("school", "dormitory", "sports", "cinema", "worship", "restaurant", "shop"):
            self.assertEqual(tbdy_table_4_3_min_n(occ), 0.60)
        for occ in ("warehouse", "depot", "archive"):
            self.assertEqual(tbdy_table_4_3_min_n(occ), 0.80)
        self.assertEqual(set(TBDY_TABLE_4_3_LIVE_PARTICIPATION.keys()), {
            "residential", "office", "hotel", "hospital", "parking",
            "school", "dormitory", "sports", "cinema", "worship", "restaurant", "shop",
            "warehouse", "depot", "archive",
        })
        with self.assertRaisesRegex(ValueError, "UNKNOWN_TBDY_TABLE_4_3_OCCUPANCY"):
            tbdy_table_4_3_min_n("unknown_building")

        res_fail = audit_tbdy_model_by_coefficients(_generic_coeff_snapshot(live_factor=0.30), occupancy_class="school")
        ms_fail = next(c for c in res_fail["checks"] if c["id"] == "mass_source_and_weight")
        self.assertEqual(ms_fail["status"], "FAIL")
        self.assertTrue(any("0.3<0.6" in r for r in ms_fail["reasons"]))
        self.assertEqual(ms_fail["details"]["occupancy_class"], "school")

        res_pass = audit_tbdy_model_by_coefficients(_generic_coeff_snapshot(live_factor=0.80), occupancy_class="warehouse")
        ms_pass = next(c for c in res_pass["checks"] if c["id"] == "mass_source_and_weight")
        self.assertEqual(ms_pass["status"], "PASS")
        self.assertEqual(ms_pass["details"]["occupancy_min_n"], 0.80)

    def test_table_c_pdf_verified_oracles_1_6_9_10_12_14_15(self) -> None:
        # Oracle #1: Ac=0.64 m^2, fck=35 MPa -> 0.40*fck*Ac=8960 kN, 0.90*fcd*Ac=13440 kN; tension does not consume compression cap
        caps = axial_compression_caps_kn(fck_mpa=35.0, fcd_mpa=35.0 / 1.5, fyd_mpa=420.0 / 1.15, ac_mm2=640_000.0)
        self.assertAlmostEqual(caps["tbdy_7_3_1_2_max_ndm_kn"], 8960.0, delta=1.0)
        self.assertAlmostEqual(caps["ts500_eq_7_7_max_nd_kn"], 13440.0, delta=1.0)
        mat = Material(fck=35.0, fcd=35.0 / 1.5, fyd=420.0 / 1.15)
        a_bar = math.pi * (20.0 ** 2) / 4.0
        bars = tuple(Bar(x, y, a_bar) for x in (-340.0, 340.0) for y in (-340.0, 340.0))
        sec = Section(t2=800.0, t3=800.0, bars=bars, material=mat)
        dims = LocalSectionDims(800.0, 800.0)
        r_comp = assess_section_with_core_protections(
            sec, nd_kn=8000.0, m2_knm=100.0, m3_knm=100.0, dims=dims,
            is_seismic_combo=True, capacity_solver=_PassSolver(),
        )
        self.assertEqual(r_comp["status"], "WITHIN_SCENARIO_SURFACE")
        r_tens = assess_section_with_core_protections(
            sec, nd_kn=-8000.0, m2_knm=100.0, m3_knm=100.0, dims=dims,
            is_seismic_combo=True, capacity_solver=_PassSolver(),
        )
        self.assertNotEqual(r_tens["status"], "AXIAL_CAP_EXCEEDED")

        # Oracle #6: Squat wall Hw/lw=1.5, beta_v=1.0, Vd=1000 kN -> Ve=Vd=1000 kN
        squat = wall_capacity_shear_check(
            vd=1000.0, mp_t=3000.0, md_t=1000.0, beta_v=1.0, ve_limit=None, vr=2000.0, ve_max=3000.0, hw_over_lw=1.5
        )
        self.assertAlmostEqual(squat["ve_final"], 1000.0, delta=1.0)
        self.assertEqual(squat["governing_branch"], "SQUAT_WALL_VE_EQUALS_VD")

        # Oracle #9: Effective drift with lambda=0.34/0.76, brittle 0.008 exceeds, documented flexible 0.016 passes
        lam = eq_4_9_lambda(sae_dd3_m_s2="0.34", sae_dd2_m_s2="0.76")
        self.assertAlmostEqual(float(lam), 0.34 / 0.76, delta=0.001)
        brittle = eq_4_34_effective_drift(
            reduced_relative_displacement_m="0.010", story_height_m="3.0", R="7", importance_factor="1",
            lambda_dd3_dd2=lam, material="RC", wall_connection="ADHERED_BRITTLE",
        )
        self.assertAlmostEqual(float(brittle["lambda_effective_drift_over_height"]), 0.01044, delta=0.001)
        self.assertEqual(brittle["condition_satisfied_if_all_input_proofs_accepted"], "false")
        flex = eq_4_34_effective_drift(
            reduced_relative_displacement_m="0.010", story_height_m="3.0", R="7", importance_factor="1",
            lambda_dd3_dd2=lam, material="RC", wall_connection="DOCUMENTED_FLEXIBLE",
            flexible_wall_capacity_documented=True,
        )
        self.assertEqual(flex["condition_satisfied_if_all_input_proofs_accepted"], "true")

        # Oracle #10: TS 500 sway index phi = 1.5 * 0.001 * (1000/3) / 100 = 0.005 <= 0.05
        phi = sway_phi_reference(drift_m=0.001, sum_nd_over_length_kn_per_m=1000.0 / 3.0, story_shear_kn=100.0)
        self.assertAlmostEqual(phi, 0.005, delta=0.001)

        # Oracle #12: TBDY Eq. (7.19) concrete cap min(0.2*30, 3.3+0.08*30)*1.0e6/1000 = 5700 kN
        fric = joint_friction(
            {"ach_mm2": 1_000_000.0, "fck_mpa": 30.0, "fcd_mpa": 20.0, "fctd_mpa": 1.278, "fyk_mpa": 420.0, "fyd_mpa": 365.2, "steel_area_mm2": 5000.0},
            ve=1000.0,
            tension=0.0,
        )
        self.assertAlmostEqual(fric["tbdy_7_19_concrete_cap_kn"], 5700.0, delta=1.0)

        # Oracle #14: Wall thickness & boundary length minima
        dim = section_dimensions(length=2000.0, thick=200.0, height=3200.0)
        self.assertEqual(dim["required_thickness_mm"], 250.0)
        self.assertEqual(dim["status"], "DIMENSIONS_REQUIRE_REVIEW")
        bmin = _section_minima(length=5000.0, thickness=300.0)
        self.assertAlmostEqual(bmin["critical"]["end_width_mm"], 1000.0, delta=1.0)

        # Oracle #15: SCWB with design Mr (fcd/fyd, NO 1.25*fyk / 1.4*Mr): 120 / 100 = 1.20
        ctx = JointCase("RUN-ORACLE", "a" * 64, "J1", "X", 1, "EQX", "DESIGN_MR_ORACLE")
        scwb = compute_scwb_joint_result(
            ctx,
            expected_columns=[("C1", "I"), ("C2", "J")],
            expected_beams=[("B1", "I"), ("B2", "J")],
            capacities=[
                MemberMomentCapacity(ctx, "C1", "I", "COLUMN", 60.0, "SRC_C1"),
                MemberMomentCapacity(ctx, "C2", "J", "COLUMN", 60.0, "SRC_C2"),
                MemberMomentCapacity(ctx, "B1", "I", "BEAM", 50.0, "SRC_B1"),
                MemberMomentCapacity(ctx, "B2", "J", "BEAM", 50.0, "SRC_B2"),
            ],
        )
        self.assertAlmostEqual(scwb["raw_capacity_ratio"], 1.20, delta=0.001)
        self.assertAlmostEqual(scwb["normalized_reference_ratio"], 1.00, delta=0.001)
        self.assertTrue(scwb["reference_satisfied"])
        self.assertEqual(scwb["status"], "CONDITIONAL_REFERENCE_SATISFIED")

    def test_g2_frame_boundary_unchanged(self) -> None:
        src = inspect.getsource(g2_contract.frame_implementation_sha256)
        self.assertEqual(len(g2_contract.frame_implementation_sha256()), 64)
        for rel in (
            "engineering/coupling_beam_design.py",
            "engineering/serviceability_checks.py",
            "engineering/wall_overturning.py",
            "engineering/model_audit_gate.py",
        ):
            self.assertNotIn(rel, src)


if __name__ == "__main__":
    unittest.main()
