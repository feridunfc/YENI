"""Phase 2 G2 core engineering regression tests (TBDY 2018 / TS 500).

Verifies:
1. Dynamic legal beam stirrup auto-upgrade (Phi8/10/12, 2/4 legs for b>=400 mm)
   with fail-closed web/excess alerts and preservation of Phi8/100 spacing checks.
2. SCWB TBDY §7.3.5.3(b) top single-column joint exemption and non-seismic
   static-combo isolation (no false seismic failure from Grav_Temp / DSG5).
3. Column capacity shear Ve TBDY §7.3.7.1 gravity Vd vs seismic D-bounded Ve
   separation in column_r14_closure and engineer_summary_superstructure.
4. Column rebar selection inclusion of seismic SCALAR_COMPONENT_ENVELOPE
   8-corner demand vectors.
"""
from __future__ import annotations

import unittest

from tbdy_next.engineering.column_r14_closure import _evaluate_single_r14_column
from tbdy_next.engineering.rebar_selection import (
    evaluate_beam_stirrups,
    normalize_beam_selection_policy,
)
from tbdy_next.engineer_summary_superstructure import (
    build_column_engineering,
    build_joints_and_scwb,
)


class Phase2G2CoreFixesTests(unittest.TestCase):
    def test_g2_1_beam_stirrups_auto_upgrade_4leg_wide_beam_and_fail_closed_extreme(self) -> None:
        policy = normalize_beam_selection_policy("default")
        # Wide B60x70 beam with Ve = 1016 kN (previously failed 3.63x on locked Phi8/100 2-leg)
        res_wide = evaluate_beam_stirrups(
            b_mm=600.0,
            h_mm=700.0,
            d_eff_mm=650.0,
            min_long_diameter_mm=16,
            fctd_mpa=1.38,
            fcd_mpa=23.33,
            fywk_mpa=420.0,
            gamma_s=1.15,
            ve_eq_kn=820.0,
            ve_total_kn=1016.0,
            policy=policy,
        )
        conf = res_wide["confinement"]
        self.assertTrue(conf.get("auto_upgraded"))
        self.assertEqual(conf.get("initial_label"), "Φ8/100")
        self.assertTrue(conf["spacing_ok"])
        self.assertLessEqual(conf["utilization_conservative"], 1.0)
        self.assertIn(conf["legs"], (2, 4))
        self.assertEqual(conf["alerts"], [])

        # Narrow B30x60 beam (<400 mm) stays 2-leg while upgrading diameter/spacing
        res_narrow = evaluate_beam_stirrups(
            b_mm=300.0,
            h_mm=600.0,
            d_eff_mm=550.0,
            min_long_diameter_mm=16,
            fctd_mpa=1.38,
            fcd_mpa=23.33,
            fywk_mpa=420.0,
            gamma_s=1.15,
            ve_eq_kn=310.0,
            ve_total_kn=390.0,
            policy=policy,
        )
        self.assertEqual(res_narrow["confinement"]["legs"], 2)
        self.assertTrue(res_narrow["confinement"].get("auto_upgraded"))
        self.assertLessEqual(res_narrow["confinement"]["utilization_conservative"], 1.0)

        # Extreme unsolvable Ve stays fail-closed with SHEAR_DEMAND_EXCEEDS_CONSERVATIVE_VR
        res_extreme = evaluate_beam_stirrups(
            b_mm=300.0,
            h_mm=500.0,
            d_eff_mm=450.0,
            min_long_diameter_mm=16,
            fctd_mpa=1.38,
            fcd_mpa=23.33,
            fywk_mpa=420.0,
            gamma_s=1.15,
            ve_eq_kn=3200.0,
            ve_total_kn=3500.0,
            policy=policy,
        )
        self.assertGreater(res_extreme["confinement"]["utilization_conservative"], 1.0)
        self.assertIn("SHEAR_DEMAND_EXCEEDS_CONSERVATIVE_VR", res_extreme["confinement"]["alerts"])

    def _base_member_closure_inputs(self, *, ve_block: dict, scwb_joints: list[dict]) -> dict:
        axial_col = {
            "element_id": "C1",
            "label": "C1",
            "story": "S1",
            "section_name": "C60x60",
            "all_within_limit": True,
            "max_utilization": 0.30,
        }
        pmm_col = {"member_id": "C1", "story": "S1", "status": "OK"}
        r08_item = {
            "magnified_selected_pmm": {
                "status": "SCENARIO_MAGNIFIED_PMM_WITHIN_CAPACITY",
                "governing_utilization": 0.45,
                "max_utilization": 0.45,
                "expected_row_count": 1,
                "resolved_row_count": 1,
                "rows": [{"combination": "DSG2", "utilization": 0.45}],
            }
        }
        det = {
            "engineer_column_selection": {
                "status": "ENGINEER_COLUMN_SELECTED_NOT_PROVEN",
                "selected": {
                    "label": "12Φ16",
                    "rho_percent": 1.05,
                    "pmm_satisfied": True,
                    "pmm_max_utilization": 0.40,
                    "selected_transverse": {"all_tbdy_checks_met": True},
                },
            },
            "confinement_regions": {"status": "SCHEDULE_CALCULATED", "reason": None},
            "column_transverse_and_shear": {"engineer_capacity_shear_ve": ve_block},
            "scwb_joints": scwb_joints,
            "member_joint_ends": [],
        }
        return _evaluate_single_r14_column(
            uid="C1",
            axial={"combination_plan": {"combinations": []}},
            axial_col=axial_col,
            pmm_col=pmm_col,
            r08_global={"status": "WITHIN_LIMIT"},
            r08_local_col=r08_item,
            beam_by_id={},
            r10_det=det,
            story_alpha=None,
        )

    def test_g2_2_column_shear_gravity_vd_vs_seismic_d_bounded_ve(self) -> None:
        # Gravity-only static combo DSG2 has huge artificial plastic-hinge Ve=4989 kN vs Vd=110 kN,
        # while D-bounded seismic assigned_spectral bounded_ve_kn = 650 kN <= Vr = 1200 kN -> NO FAIL!
        ve_ok = {
            "gravity_only_static_combos": True,
            "seismic_static_combo_count": 0,
            "axes": {
                "V2": {
                    "max_utilization_ts500": 4.15,
                    "max_utilization_zero_concrete": 5.0,
                    "cases": [
                        {
                            "combination": "DSG2",
                            "vd_floor_kn": 110.0,
                            "ve_scwb_scenario_kn": 4989.0,
                            "vr_ts500_min_kn": 1200.0,
                            "vr_zero_concrete_min_kn": 900.0,
                            "utilization_ts500": 4.15,
                        }
                    ],
                }
            },
            "assigned_spectral": {
                "axes": {
                    "V2": {
                        "cases": [
                            {
                                "combination": "EUH1",
                                "vd_floor_kn": 210.0,
                                "ve_upper_kn": 2800.0,
                                "vr_used_kn": 1200.0,
                                "vr_zero_concrete_kn": 900.0,
                                "cap_control": {
                                    "status": "SAME_SOURCE_MODEL_CONTROL",
                                    "bounded_ve_kn": 650.0,
                                },
                            }
                        ]
                    }
                }
            },
        }
        res_ok = self._base_member_closure_inputs(ve_block=ve_ok, scwb_joints=[])
        self.assertNotIn("COLUMN_CAPACITY_SHEAR_VE_EXCEEDS_TS500_VR", res_ok["normative_failures"])

        # Negative: when D-bounded seismic Ve exceeds Vr (1400 > 1200) -> MUST FAIL!
        ve_fail = {
            **ve_ok,
            "assigned_spectral": {
                "axes": {
                    "V2": {
                        "cases": [
                            {
                                "combination": "EUH1",
                                "vd_floor_kn": 210.0,
                                "ve_upper_kn": 2800.0,
                                "vr_used_kn": 1200.0,
                                "vr_zero_concrete_kn": 900.0,
                                "cap_control": {
                                    "status": "SAME_SOURCE_MODEL_CONTROL",
                                    "bounded_ve_kn": 1400.0,
                                },
                            }
                        ]
                    }
                }
            },
        }
        res_fail = self._base_member_closure_inputs(ve_block=ve_fail, scwb_joints=[])
        self.assertIn("COLUMN_CAPACITY_SHEAR_VE_EXCEEDS_TS500_VR", res_fail["normative_failures"])

        # Projection in engineer_summary_superstructure reads assigned_spectral & D-bound cleanly
        rep = {
            "column_axial": {
                "combination_plan": {
                    "combinations": [
                        {"name": "DSG2", "role": "gravity", "force_semantics": "STATIC_SIGNED_VECTOR"},
                        {"name": "EUH1", "role": "seismic", "force_semantics": "SCALAR_COMPONENT_ENVELOPE"},
                    ]
                }
            },
            "r10_live": {
                "per_member": {
                    "C1": {
                        "confinement_regions": {"longitudinal": "12Φ16"},
                        "column_transverse_and_shear": {"engineer_capacity_shear_ve": ve_ok},
                    }
                }
            },
        }
        col_eng = build_column_engineering(rep)
        sh = col_eng["shear_confinement"]
        self.assertEqual(sh["spectral_shear_evaluated"], 1)
        self.assertEqual(sh["spectral_shear_d_limited_count"], 1)
        self.assertEqual(sh["exceedances"], 0)
        self.assertEqual(sh["top_members"][0]["combination"], "EUH1")
        self.assertAlmostEqual(sh["top_members"][0]["max_ve_vr"], 650.0 / 1200.0, places=6)

    def test_g2_3_scwb_roof_exemption_and_non_seismic_isolation(self) -> None:
        roof_joint = {
            "joint_id": "1056",
            "direction": "X",
            "column_ids": ["287"],
            "beam_ids": ["B1"],
            "tbdy_7_3_5_3_b_exempt": True,
            "static_combos_include_seismic": False,
            "low_axial_exception": {"status": "NOT_A_TWO_COLUMN_JOINT", "exempt": None},
            "engineer_selected_scwb": {
                "sampled_minimum_normalized_ratio": 0.945,
                "reference_satisfied": False,
                "cases": [
                    {
                        "output_case": "Grav_TempPos",
                        "rotation_sign": 1,
                        "normalized_reference_ratio": 0.945,
                        "reference_satisfied": False,
                        "status": "CONDITIONAL_BELOW_1_0",
                    }
                ],
            },
        }
        res_roof = self._base_member_closure_inputs(ve_block={}, scwb_joints=[roof_joint])
        self.assertNotIn("SCWB_JOINT_RATIO_REQUIRES_7_3_6_BRANCH_REVIEW", res_roof["open_gates"])

        # Summary projection counts roof single-column joint as EXEMPT (not BELOW_1_0)
        rep = {
            "column_axial": {
                "combination_plan": {
                    "combinations": [{"name": "Grav_TempPos", "role": "gravity", "force_semantics": "STATIC_SIGNED_VECTOR"}]
                }
            },
            "r10_live": {"scwb_joints": [roof_joint]},
        }
        scwb_data = build_joints_and_scwb(rep)["scwb"]
        self.assertEqual(scwb_data["exclusive_disposition_counts"]["BELOW_1_0"], 0)
        self.assertEqual(scwb_data["exclusive_disposition_counts"]["EXEMPT"], 1)

        # Non-seismic static combo on a 2-column joint stays HOLD (not seismic SCWB failure)
        non_seis_2col = {
            **roof_joint,
            "joint_id": "2001",
            "column_ids": ["287", "288"],
            "tbdy_7_3_5_3_b_exempt": False,
            "static_combos_include_seismic": False,
            "low_axial_exception": {"status": "LOW_AXIAL_LIMIT_EXCEEDED", "exempt": False},
        }
        res_non_seis = self._base_member_closure_inputs(ve_block={}, scwb_joints=[non_seis_2col])
        self.assertNotIn("SCWB_JOINT_RATIO_REQUIRES_7_3_6_BRANCH_REVIEW", res_non_seis["open_gates"])
        self.assertIn("SCWB_SEISMIC_GOVERNING_ND_UNQUALIFIED", res_non_seis["open_gates"])

        # Seismic static combo on a 2-column joint with ratio < 1.0 MUST still flag SCWB review
        seis_2col = {**non_seis_2col, "static_combos_include_seismic": True}
        res_seis = self._base_member_closure_inputs(ve_block={}, scwb_joints=[seis_2col])
        self.assertIn("SCWB_JOINT_RATIO_REQUIRES_7_3_6_BRANCH_REVIEW", res_seis["open_gates"])

    def test_g2_4_column_rebar_selection_upgrades_for_seismic_rsa_envelope(self) -> None:
        from unittest.mock import patch
        from tbdy_next.column_engine.section_capacity import Material, Section, perimeter
        from tbdy_next.engineering.column_r10_live import _evaluate_engineer_column_selection
        from tbdy_next.engineering.rebar_selection import DEFAULT_COLUMN_SELECTION_POLICY

        mat = Material(fck=30.0, fcd=20.0, fyd=420.0 / 1.15, es=200_000.0)
        bars, _, _ = perimeter(400.0, 400.0, 40.0, 8.0, 14.0, n2=3, n3=3)
        base_sec = Section(400.0, 400.0, bars, mat)
        base_ev = {
            "cover_to_tie_mm": 40.0,
            "fck_mpa": 30.0,
            "fcd_mpa": 20.0,
            "fy_mpa": 420.0,
            "fyd_mpa": 420.0 / 1.15,
            "gamma_s": 1.15,
            "tie_material_name": "B420C",
        }
        pmm_source = {
            "table_reads": {
                "Material Properties - Rebar Data": {
                    "rows": [{"Material": "B420C", "Fy": "420000", "Es": "200000000"}]
                }
            }
        }
        rowset_grav_only = {
            "pRetVal": 0,
            "NumberResults": 2,
            "Obj": ["C1", "C1"],
            "ObjSta": [0.0, 3.0],
            "Elm": ["C1-1", "C1-1"],
            "ElmSta": [0.0, 3.0],
            "LoadCase": ["DSG2", "DSG2"],
            "StepType": ["Single Value", "Single Value"],
            "StepNum": [0.0, 0.0],
            "P": [-500.0, -500.0],
            "V2": [10.0, 10.0],
            "V3": [10.0, 10.0],
            "T": [0.0, 0.0],
            "M2": [15.0, 15.0],
            "M3": [15.0, 15.0],
        }
        rowset_with_rsa = {
            "pRetVal": 0,
            "NumberResults": 6,
            "Obj": ["C1"] * 6,
            "ObjSta": [0.0, 3.0, 0.0, 0.0, 3.0, 3.0],
            "Elm": ["C1-1"] * 6,
            "ElmSta": [0.0, 3.0, 0.0, 0.0, 3.0, 3.0],
            "LoadCase": ["DSG2", "DSG2", "EUH1", "EUH1", "EUH1", "EUH1"],
            "StepType": ["Single Value", "Single Value", "Min", "Max", "Min", "Max"],
            "StepNum": [0.0] * 6,
            "P": [-500.0, -500.0, -1200.0, -200.0, -1200.0, -200.0],
            "V2": [10.0, 10.0, -90.0, 90.0, -90.0, 90.0],
            "V3": [10.0, 10.0, -60.0, 60.0, -60.0, 60.0],
            "T": [0.0] * 6,
            "M2": [15.0, 15.0, -160.0, 160.0, -110.0, 110.0],
            "M3": [15.0, 15.0, -140.0, 140.0, -100.0, 100.0],
        }
        geometry = {"checks": [{"check_id": "column_rect_min", "items": [{"element_id": "C1"}]}]}
        axial_col = {"element_id": "C1", "fcd_mpa": 20.0}
        prefs = {"GammaC": 1.5, "GammaS": 1.15}
        base_axial = {
            "columns": [axial_col],
            "combination_plan": {
                "combinations": [
                    {"name": "DSG2", "role": "gravity", "force_semantics": "STATIC_SIGNED_VECTOR"},
                    {"name": "EUH1", "role": "seismic", "force_semantics": "SCALAR_COMPONENT_ENVELOPE"},
                ]
            },
        }
        src_grav = {
            "column_selection": dict(DEFAULT_COLUMN_SELECTION_POLICY),
            "column_axial": {
                "pmm_section_source": pmm_source,
                "design_preferences": prefs,
                "force_source": {"rowsets": {"C1": rowset_grav_only}},
            },
        }
        src_rsa = {
            "column_selection": dict(DEFAULT_COLUMN_SELECTION_POLICY),
            "column_axial": {
                "pmm_section_source": pmm_source,
                "design_preferences": prefs,
                "force_source": {"rowsets": {"C1": rowset_with_rsa}},
            },
        }
        with patch("tbdy_next.engineering.column_pmm_section.build_pmm_section", return_value=(base_sec, base_ev)):
            res_grav, _ = _evaluate_engineer_column_selection(
                uid="C1",
                source=src_grav,
                geometry=geometry,
                axial={**base_axial, "combination_plan": {"combinations": [base_axial["combination_plan"]["combinations"][0]]}},
                angle_deg=0.0,
            )
            res_rsa, _ = _evaluate_engineer_column_selection(
                uid="C1",
                source=src_rsa,
                geometry=geometry,
                axial=base_axial,
                angle_deg=0.0,
            )
        self.assertEqual(res_grav["status"], "ENGINEER_COLUMN_SELECTED_NOT_PROVEN")
        self.assertEqual(res_rsa["status"], "ENGINEER_COLUMN_SELECTED_NOT_PROVEN")
        self.assertGreater(res_rsa["selected"]["area_mm2"], res_grav["selected"]["area_mm2"])
        self.assertTrue(res_rsa["selected"]["pmm_satisfied"])


if __name__ == "__main__":
    unittest.main()
