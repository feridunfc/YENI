"""Faz 10B regression tests for P0/P1 engineering correctness and transparency fixes."""
from __future__ import annotations

import base64
import inspect
import math
import unittest

from tbdy_next.column_engine import column_pmm_quality
from tbdy_next.diaphragm_linkage import (
    evaluate_building_diaphragm_transfer,
    evaluate_diaphragm_transfer_cut,
)
from tbdy_next.engineer_summary_report import _build_columns, _build_slabs_and_supports
from tbdy_next.engineer_summary_superstructure import (
    build_joints_and_scwb,
    render_joints_and_scwb_html,
)
from tbdy_next.engineering.beam_independent_design import evaluate_beam_independent_design
from tbdy_next.engineering.coupling_beam_design import evaluate_coupling_beams
from tbdy_next.engineering.mat_foundation_eval import _parse_e2k_material_fck_and_gamma_c
from tbdy_next.engineering.pier_seismic_shear import wall_capacity_shear_check
from tbdy_next.engineering import raft_punching
from tbdy_next.engineering.serviceability_checks import (
    evaluate_slab_serviceability,
    ts500_deflection_divisors,
)
from tbdy_next.engineering.slab_flexure import (
    evaluate_slab_flexure,
    principal_strip_flexure,
    wood_armer_moments,
    wood_armer_slab_flexure,
)
from tbdy_next.engineering.story_pdelta import review_story_pdelta
from tbdy_next.engineering.wall_section import _gravity_check
from tbdy_next.engineering import phase2_supplemental_binder
from tbdy_next.column_engine.section_capacity import Material, Section


class TestFaz10BSlabWoodArmerAndSLS(unittest.TestCase):
    def test_p0_b_negative_principal_moment_never_zero_steel_or_false_pass(self) -> None:
        res_neg = principal_strip_flexure(
            m11_knm_m=-40.0,
            m22_knm_m=-30.0,
            m12_knm_m=5.0,
            d_mm=120.0,
            fcd_mpa=20.0,
            fyd_mpa=365.0,
            phi_1_mm=10.0,
            s_1_mm=150.0,
            phi_2_mm=10.0,
            s_2_mm=150.0,
        )
        self.assertGreater(res_neg["as1_required_mm2_m"], 0.0)
        self.assertGreater(res_neg["as2_required_mm2_m"], 0.0)
        self.assertIs(res_neg["satisfied"], False)
        self.assertEqual(res_neg["m1_tension_face"], "Top")
        self.assertEqual(res_neg["m2_tension_face"], "Top")

        res_tor = principal_strip_flexure(
            m11_knm_m=0.0,
            m22_knm_m=0.0,
            m12_knm_m=20.0,
            d_mm=120.0,
            fcd_mpa=20.0,
            fyd_mpa=365.0,
            phi_1_mm=10.0,
            s_1_mm=150.0,
            phi_2_mm=10.0,
            s_2_mm=150.0,
        )
        self.assertGreater(res_tor["as1_required_mm2_m"], 450.0)
        self.assertGreater(res_tor["as2_required_mm2_m"], 450.0)
        self.assertEqual(res_tor["wood_armer"]["mx_bot_knm_m"], 20.0)
        self.assertEqual(res_tor["wood_armer"]["my_bot_knm_m"], 20.0)
        self.assertEqual(res_tor["wood_armer"]["mx_top_knm_m"], 20.0)
        self.assertEqual(res_tor["wood_armer"]["my_top_knm_m"], 20.0)

        res_no_top = principal_strip_flexure(
            m11_knm_m=-10.0,
            m22_knm_m=-10.0,
            m12_knm_m=0.0,
            d_mm=120.0,
            fcd_mpa=20.0,
            fyd_mpa=365.0,
            phi_1_mm=12.0,
            s_1_mm=100.0,
            phi_2_mm=12.0,
            s_2_mm=100.0,
            top_steel_provided=False,
        )
        self.assertIs(res_no_top["satisfied"], False)
        self.assertEqual(res_no_top["reason"], "TOP_FACE_REINFORCEMENT_NOT_PROVIDED")

    def test_p0_b_wood_armer_two_face_and_binder_envelope(self) -> None:
        wa = wood_armer_moments(-40.0, -30.0, 5.0)
        self.assertEqual(wa["mx_bot_knm_m"], 0.0)
        self.assertEqual(wa["my_bot_knm_m"], 0.0)
        self.assertAlmostEqual(wa["mx_top_knm_m"], 45.0, places=9)
        self.assertAlmostEqual(wa["my_top_knm_m"], 35.0, places=9)

        wa_chk = wood_armer_slab_flexure(
            mx_bot_knm_m=0.0,
            my_bot_knm_m=0.0,
            mx_top_knm_m=20.0,
            my_top_knm_m=20.0,
            d_mm=120.0,
            fcd_mpa=20.0,
            fyd_mpa=365.0,
            phi_1_mm=10.0,
            s_1_mm=150.0,
            phi_2_mm=10.0,
            s_2_mm=150.0,
        )
        self.assertIs(wa_chk["top_satisfied"], False)
        self.assertIs(wa_chk["satisfied"], False)
        self.assertEqual(wa_chk["reason"], "TOP_FACE_REINFORCEMENT_NOT_PROVIDED")

        # evaluate_slab_flexure honors wood_armer_envelope
        source = {
            "column_axial": {
                "r10_source": {
                    "table_reads": {
                        "Area Assignments - Section Properties": {
                            "status": "CAPTURED",
                            "row_count": 1,
                            "rows": [{"UniqueName": "71", "Story": "S1", "Label": "F1", "PropType": "Slab", "SectProp": "D20"}],
                        },
                        "Slab Property Definitions": {
                            "status": "CAPTURED",
                            "row_count": 1,
                            "rows": [{"Name": "D20", "PropType": "Slab", "Thickness": "0.20"}],
                        },
                    }
                }
            },
            "slab_flexure_inputs": {
                "panels": {
                    "71": {
                        "m11_knm_m": 5.0,
                        "m22_knm_m": 5.0,
                        "m12_knm_m": 0.0,
                        "d_mm": 120.0,
                        "fcd_mpa": 20.0,
                        "fyd_mpa": 365.0,
                        "phi_1_mm": 10.0,
                        "s_1_mm": 150.0,
                        "phi_2_mm": 10.0,
                        "s_2_mm": 150.0,
                        "top_steel_provided": True,
                        "wood_armer_envelope": {
                            "mx_bot_knm_m": 5.0,
                            "my_bot_knm_m": 5.0,
                            "mx_top_knm_m": 40.0,
                            "my_top_knm_m": 0.0,
                        },
                    }
                }
            },
        }
        res = evaluate_slab_flexure(source)
        self.assertEqual(res["rows"][0]["status"], "Exceeds strip capacity")
        self.assertIn("wood_armer_envelope", res["rows"][0])

    def test_p1_b_l480_total_and_mcr_2_5_intact_and_p1_c_min_rho(self) -> None:
        self.assertEqual(ts500_deflection_divisors("floor_with_partition"), (360.0, 480.0))
        binder_src = inspect.getsource(phase2_supplemental_binder)
        self.assertIn("2.5 * fctd_mpa * i_c / (0.5 * h)", binder_src)

        source = {
            "column_axial": {
                "r10_source": {
                    "table_reads": {
                        "Area Assignments - Section Properties": {
                            "status": "CAPTURED",
                            "row_count": 1,
                            "rows": [{"UniqueName": "71", "Story": "S1", "Label": "F1", "PropType": "Slab", "SectProp": "D30"}],
                        },
                        "Slab Property Definitions": {
                            "status": "CAPTURED",
                            "row_count": 1,
                            "rows": [{"Name": "D30", "PropType": "Slab", "Thickness": "0.30"}],
                        },
                    }
                }
            },
            "slab_serviceability_inputs": {
                "panels": {
                    "71": {
                        "combination_id": "SLS-1",
                        "combination_role": "SLS",
                        "ln_mm": 4000.0,
                        "delta_ig_mm": 1.0,
                        "delta_iq_mm": 1.0,
                        "lambda_delta_ig_mm": 1.0,
                        "crack_at_mm2": 7500.0,
                        "crack_c_mm": 20.0,
                        "crack_sigma_s_mpa": 100.0,
                        "ts500_min_rho_violated": True,
                    }
                }
            },
        }
        res = evaluate_slab_serviceability(source)
        row = res["rows"][0]
        self.assertEqual(row["status"], "Exceeds limit")
        self.assertIn("TS500_MIN_RHO_VIOLATED", row["reason"])


class TestFaz10BCouplingBeamsPDeltaAndMembers(unittest.TestCase):
    def test_p0_a_p1_d_p1_1_no_hardcoded_c35_or_428_176(self) -> None:
        from test_faz3_beams_coupling_g6 import _synthetic_wall_beam_fixture

        # Without Material / fck -> HOLD instead of silent 35 MPa
        src, stg = _synthetic_wall_beam_fixture(length_m=3.4, v2_kn=120.0)
        cb_hold = evaluate_coupling_beams(src, stg)
        self.assertEqual(cb_hold["blocked_count"], 1)
        b767_h = next(r for r in cb_hold["beams"] if r["member_id"] == "767")
        self.assertEqual(b767_h["status"], "HOLD")
        self.assertEqual(b767_h["reason"], "BEAM_CONCRETE_FCK_UNRESOLVED")
        self.assertNotIn("4.28", cb_hold["outcome"])
        self.assertNotIn("176", cb_hold["outcome"])

        bid_hold = evaluate_beam_independent_design(src, stg)
        self.assertEqual(bid_hold["qualified_beam_count"], 0)
        self.assertTrue(all(r["uls_status"] == "HOLD_MISSING_CONCRETE_FCK" for r in bid_hold["beams"]))

        # C30 explicit concrete: threshold for 300x550? Here 600x700 -> check fck_mpa=30 and dynamic outcome
        src_c30, stg_c30 = _synthetic_wall_beam_fixture(length_m=3.4, v2_kn=120.0)
        for row in src_c30["geometry_capture"]["tables"]["RECTANGULAR_SECTIONS"]["rows"]:
            row["Material"] = "C30"
        stg_c30["extra"] = {"checks": [{"check_id": "concrete_fck_25", "items": [{"material_name": "C30", "fck_mpa": "30.0"}]}]}
        cb_c30 = evaluate_coupling_beams(src_c30, stg_c30)
        self.assertEqual(cb_c30["satisfied_count"], 1)
        b767 = next(r for r in cb_c30["beams"] if r["member_id"] == "767")
        self.assertEqual(b767["fck_mpa"], 30.0)
        expected_c30_limit = 1.5 * 600.0 * 640.0 * (0.35 * math.sqrt(30.0) / 1.5) / 1000.0
        self.assertAlmostEqual(b767["tbdy_7_6_8_1_shear_threshold_kn"], expected_c30_limit, places=6)
        self.assertNotIn("176 non-wall-spanning", cb_c30["outcome"])
        self.assertIn("2 non-wall-spanning", cb_c30["outcome"])

    def test_p0_d_story_pdelta_computes_beta_ii_above_limit(self) -> None:
        from tbdy_next.case_roles import resolve_case_roles
        live_pat = resolve_case_roles(None)["live_load_pattern"]
        src = {
            "schema": "tbdy.next.r08.story-source.v1",
            "weight_basis": "G_PLUS_NQ",
            "weight_kind": "INDIVIDUAL_STORY_WEIGHT",
            "weight_units": "kN",
            "shear_units": "kN",
            "drift_units": "m",
            "height_units": "m",
            "combination_name": "G+0.3Q",
            "weight_operator": "Linear Add",
            "weight_terms": {"DL": 1.0, live_pat: 0.3},
            "n_live": 0.3,
            "directions": {
                "X": {"shear_case": "RSX", "drift_case": "RSX", "case_type": "LinRespSpec", "step_type": "Max"},
                "Y": {"shear_case": "RSY", "drift_case": "RSY", "case_type": "LinRespSpec", "step_type": "Max"},
            },
            "design_parameters": {"Ch": 0.5, "R_X": 7.0, "D_X": 2.5, "R_Y": 7.0, "D_Y": 2.5},
            "stories": [
                {
                    "story": "S1",
                    "level_m": 3.0,
                    "height_m": 3.0,
                    "individual_w_kN": 10000.0,
                    "shear_kN": {"X": 1000.0, "Y": 1000.0},
                    "average_reduced_drift_m": {"X": 0.04, "Y": 0.005},
                }
            ],
        }
        out = review_story_pdelta(src)
        ax = out["rows"][0]["axes"]["X"]
        theta = ax["theta_II_reference"]
        limit = ax["limit_reference"]
        self.assertGreater(theta, limit)
        self.assertIsNotNone(ax["beta_II_candidate"])
        self.assertAlmostEqual(ax["beta_II_candidate"], 0.88 + 0.12 * theta / limit, places=10)
        self.assertEqual(out["rows"][0]["axes"]["Y"]["beta_II_candidate"], 1.0)

    def test_p1_2_gamma_c_statutory_floor_1_50(self) -> None:
        e2k = "\n".join([
            '  UNITS "KN" "M" "C"',
            '  MATERIAL "C30" FC 30000',
            '  CONCRETESLABPREFERENCE CODE "TS 500-2000" GAMMACONCTS 1.0 GAMMASTEELTS 1.0',
        ])
        _, gc, src_lbl = _parse_e2k_material_fck_and_gamma_c(e2k)
        self.assertEqual(gc, 1.50)
        self.assertIn("STATUTORY_TS500_TABLE_6_1_FLOOR", src_lbl)
        rp_src = inspect.getsource(raft_punching)
        self.assertIn("gc, gs = max(model_gc, 1.50), max(model_gs, 1.15)", rp_src)

    def test_p1_4_pier_ve_floor_and_wall_v3_review(self) -> None:
        res = wall_capacity_shear_check(
            vd=100.0, mp_t=40.0, md_t=100.0, beta_v=1.5, vr=300.0, ve_max=500.0, ve_limit=None, hw_over_lw=3.0,
        )
        self.assertEqual(res["ve_final"], 100.0)
        self.assertEqual(res["governing_branch"], "RAW_VD_FLOOR")

        from tbdy_next.column_engine.section_capacity import Bar
        sec = Section(300.0, 2000.0, (Bar(-100.0, -900.0, 314.16), Bar(100.0, 900.0, 314.16)), Material(30.0, 20.0, 365.0, 200000.0))
        detail = {"vr_kn": 200.0, "solid_strut_limit_kn": 400.0, "coupled_strut_limit_kn": 300.0}
        # Stub solver to isolate V3 shear-axis check
        from unittest import mock
        fake_cap = {
            "status": "WITHIN_SCENARIO_SURFACE",
            "utilization": 0.4,
            "reason": None,
            "radial_capacity_kNm": 500.0,
            "axial_range_kN": [0.0, 1000.0],
        }
        with mock.patch("tbdy_next.engineering.wall_section.solver") as m_sol:
            m_sol.return_value.assess.return_value = fake_cap
            gc = _gravity_check(sec, detail, {"P": -100.0, "M2": 10.0, "M3": 0.0, "V2": 20.0, "V3": 250.0})
        self.assertEqual(gc["status"], "HOLD")
        self.assertEqual(gc["reason"], "OUT_OF_PLANE_V3_EXCEEDS_VR_SHEAR_AXIS_REVIEW")
        self.assertAlmostEqual(gc["v3_over_vr"], 1.25, places=9)

    def test_p1_5_diaphragm_requires_explicit_d_overstrength(self) -> None:
        with self.assertRaisesRegex(ValueError, "DIAPHRAGM_D_OVERSTRENGTH_REQUIRED_GT_1"):
            evaluate_diaphragm_transfer_cut(
                v_lower_kn=400.0, v_upper_kn=150.0, asa_each_mm2=800.0, asb_mm2=800.0, fyd_mpa=365.0,
            )
        with self.assertRaisesRegex(ValueError, "DIAPHRAGM_D_OVERSTRENGTH_REQUIRED_GT_1"):
            evaluate_diaphragm_transfer_cut(
                v_lower_kn=400.0, v_upper_kn=150.0, d_overstrength=1.0, asa_each_mm2=800.0, asb_mm2=800.0, fyd_mpa=365.0,
            )
        ok_amp = evaluate_diaphragm_transfer_cut(
            v_lower_kn=400.0, v_upper_kn=150.0, already_d_amplified=True, asa_each_mm2=800.0, asb_mm2=800.0, fyd_mpa=365.0,
        )
        self.assertEqual(ok_amp["applied_d"], 1.0)

        inv = evaluate_building_diaphragm_transfer({
            "vs04_diaphragm_probe": {
                "diaphragm_tables": {
                    "Diaphragm Definitions": {"status": "CAPTURED", "rows": [{"Name": "D1", "Rigidity": "Rigid"}], "row_count": 1},
                    "Area Assignments - Diaphragms": {"status": "CAPTURED", "rows": [{"UniqueName": "1", "Story": "S1", "Diaphragm": "D1"}], "row_count": 1},
                    "Joint Assignments - Diaphragms": {"status": "CAPTURED", "rows": [{"UniqueName": "J1", "Story": "S1", "Diaphragm": "D1"}], "row_count": 1},
                }
            },
            "diaphragm_transfer_inputs": {
                "interfaces": {
                    "S1:D1": {
                        "interface_id": "W1", "direction": "X", "load_state_id": "EX",
                        "v_lower_kn": 400.0, "v_upper_kn": 150.0,
                        "asa_each_mm2": 800.0, "asb_mm2": 800.0, "fyd_mpa": 365.0,
                    }
                }
            },
        })
        self.assertEqual(inv["rows"][0]["status"], "Missing input")
        self.assertIn("DIAPHRAGM_D_OVERSTRENGTH_REQUIRED_GT_1", inv["rows"][0]["reason"])


class TestFaz10BTransparencyAndSingleSources(unittest.TestCase):
    def test_k1_duplicate_removed_and_header_lookup_and_coverage_pct(self) -> None:
        self.assertFalse(hasattr(column_pmm_quality, "K1"))

        reordered_report = {
            "joint_shear_table": {
                "headers": ["Decision", "Ve / Vmax (%)", "Storey", "Column / ID · end", "Joint · axis", "Enclosure (γj)", "bj × h (mm)", "Governing Ve (kN)", "Vmax (kN)"],
                "rows": [
                    ["Within Vmax · proven geometry & Vkol", "105.50", "S1", "C1", "J1 · V2", "1.0", "400x400", "500", "474"],
                ],
                "status": "1/1",
            },
            "r10_live": {"scwb_joints": [{"joint_id": "J1", "direction": "X", "column_ids": ["C1"], "beam_ids": ["B1"], "scenario_reference_satisfied": True, "status": "OK"}]},
        }
        sec = build_joints_and_scwb(reordered_report)
        self.assertEqual(sec["joint_shear"]["exceedances"], 1)
        self.assertAlmostEqual(sec["joint_shear"]["max_pct"], 105.50, places=2)
        self.assertFalse(sec["joint_shear"]["slab_steel_participation_included"])
        self.assertFalse(sec["scwb"]["slab_steel_participation_included"])
        html = render_joints_and_scwb_html(sec)
        self.assertIn("slab_steel_participation_included=false", html)
        self.assertIn("§7.3.5", html)

        cols = _build_columns({"column_candidate_schedule": {"expected_column_count": 10, "rows": [{"member_id": "C1"}]}, "building_design": {"column_status_counts": {"conditional": 4}}})
        self.assertEqual(cols["coverage_pct"], 40.0)
        self.assertEqual(cols["rebar_basis"], "ENGINEER_SELECTED_CAGE_CANDIDATE")

        ss = _build_slabs_and_supports({"building_design": {"slab_flexure": {"expected": 100, "evaluated": 25}, "slab_serviceability": {"expected": 100, "evaluated_deflection": 50}}})
        self.assertEqual(ss["slab_flexure"]["coverage_pct"], 25.0)
        self.assertEqual(ss["slab_serviceability"]["coverage_pct"], 50.0)


if __name__ == "__main__":
    unittest.main()
