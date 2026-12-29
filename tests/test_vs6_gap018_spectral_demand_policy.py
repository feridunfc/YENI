"""VS6 (GAP-018): spectral demand simultaneity policy, conservative-bound triage & sign-off gate."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from tbdy_next.engineer_summary_report import build_engineer_summary, render_engineer_summary_html
from tbdy_next.engineering.release_gate import (
    DECISION_NOT_READY,
    DECISION_SIGNED_CANDIDATE,
    SIGNOFF_SCHEMA,
    evaluate_release_gate,
)
from tbdy_next.engineering.spectral_demand_policy import (
    SCHEMA,
    SIMULTANEITY_BASIS,
    evaluate_spectral_demand_policy,
)
from tbdy_next.reporting_docx import render_docx_projection


def _all_clear_summary() -> dict:
    return {
        "run_id": "RUN-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
        "model": "TEST.EDB",
        "engineering_release": "NOT_READY",
        "formal_compliance": "NOT_PROVEN",
        "provenance": {"input_sha256": "1" * 64, "results_sha256": "2" * 64},
        "preflight_model_audit": {
            "profile_id": "ETEX_TBDY2018_SINGLE_STAGE_V2",
            "gate_decision": "QUALIFIED_FOR_CALCULATION",
            "checks": [{"check_id": "ANALYSIS_GENERATION", "status": "PASS"}],
        },
        "physical_scope": {"story_count": 3, "stories": [], "object_counts": {}},
        "global_behavior": {
            "drift_summary": {"evaluated_count": 12},
            "drifts_periods_diaphragm": {"drift_rows": [{"direction": "X", "ratio_0008": 0.4}]},
            "storey_theta": {"rows": [["S1", "RSX/X", "1", "1", "1", "1", "0.01", "0.085"]]},
            "modal_base_shear_scaling": {
                "evaluated_directions": 2,
                "governing_gamma_e": "0.90",
                "beta_x": 1.0,
                "beta_y": 1.0,
                "status": "WITHIN_LIMIT",
            },
        },
        "columns": {
            "expected_count": 4,
            "status_counts": {"conditional": 4},
            "failed_columns": [],
            "column_engineering": {"axial": {"total": 4, "exceedances": 0}},
        },
        "joints_and_scwb": {"scwb": {"total": 4, "below_1_0_count": 0}},
        "beams": {
            "beam_count": 4,
            "qualified_beam_count": 4,
            "concurrent_longitudinal_exceedances": 0,
            "concurrent_stirrup_exceedances": 0,
            "combined_web_crushing_exceedances": 0,
            "serviceability": {"deflection_exceedances": 0, "crack_exceedances": 0},
        },
        "walls_and_joints": {
            "wall_capacity_shear_status": "DELIVERED_SCOPED_RESULT",
            "wall_sections_summary": {"axial_limit_exceedances": 0},
        },
        "slabs_and_supports": {
            "slab_thickness_status": "DELIVERED_SCOPED_RESULT",
            "slab_serviceability": {"deflection_exceedances": 0, "crack_exceedances": 0},
            "failed_support_count": 0,
            "held_support_count": 0,
        },
    }


def _signoff(**extra) -> dict:
    base = {
        "schema": SIGNOFF_SCHEMA,
        "run_id": "RUN-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
        "results_sha256": "2" * 64,
        "input_sha256": "1" * 64,
        "profile_id": "ETEX_TBDY2018_SINGLE_STAGE_V2",
        "engineer_name": "Test Engineer",
        "license_id": "IMO-0001",
        "signed_at_utc": "2026-12-26T12:00:00Z",
        "approved_model_profile": True,
        "load_case_roles_approved": True,
    }
    base.update(extra)
    return base


class TestVs6Gap018SpectralDemandPolicy(unittest.TestCase):
    def test_mixed_population_triage_and_digest_determinism(self):
        stages = {
            "r08_local_slenderness": {
                "per_member": {
                    "C1": {
                        "spectral_envelope_pmm_scenario": {
                            "status": "BOUNDED_CORNER_ENVELOPE_WITHIN_CAPACITY_NOT_PROVEN",
                            "max_bounding_utilization": 0.72,
                        }
                    },
                    "C2": {
                        "spectral_envelope_pmm_scenario": {
                            "status": "CONSERVATIVE_CORNER_EXCEEDS_1_0_CONCURRENT_VECTOR_REQUIRED",
                            "max_bounding_utilization": 1.21,
                            "governing_combination": "EUH3",
                        }
                    },
                    "C3": {
                        "spectral_envelope_pmm_scenario": {
                            "status": "SPECTRAL_BOUNDING_NUMERIC_UNRESOLVED",
                        }
                    },
                    "C4": {},
                }
            }
        }
        column_rows = [
            {"member_id": "C1", "label": "COL1", "story": "S1"},
            {"member_id": "C2", "label": "COL2", "story": "S1"},
            {"member_id": "C3", "label": "COL3", "story": "S2"},
            {"member_id": "C4", "label": "COL4", "story": "S2"},
        ]
        beam_independent = {
            "beam_count": 5,
            "beams": [
                {"member_id": "B1", "label": "B1", "story": "S1", "uls_status": "ULS_QUALIFIED"},
                {"member_id": "B2", "label": "B2", "story": "S1", "uls_status": "EXCEEDANCE_DETECTED"},
                {
                    "member_id": "B3", "label": "B3", "story": "S1", "section_name": "B30x60",
                    "uls_status": "SPECTRAL_BOUND_REVIEW_REQUIRED",
                    "max_axial_interval_box_utilization": 1.13,
                    "concurrent_longitudinal_flexure_torsion_ratio": 0.4,
                    "concurrent_stirrup_shear_torsion_ratio": 0.7,
                    "web_crushing_shear_torsion_ratio": 0.3,
                },
                {
                    "member_id": "B4", "label": "B4", "story": "S2", "section_name": "B30x60",
                    "uls_status": "SPECTRAL_BOUND_REVIEW_REQUIRED",
                    "max_axial_interval_box_utilization": 0.85,
                    "concurrent_longitudinal_flexure_torsion_ratio": 1.05,
                    "concurrent_stirrup_shear_torsion_ratio": 1.18,
                    "web_crushing_shear_torsion_ratio": 0.9,
                },
                {"member_id": "B5", "label": "B5", "story": "S2", "uls_status": "DEMAND_SCOPE_INCOMPLETE"},
            ],
        }
        wall_sections = {
            "piers": [
                {
                    "pier": "P01",
                    "seismic_sections": [
                        {"story": "S1", "pmm": {"upper_utilization": 0.88, "status": "OK"}},
                        {"story": "S2", "pmm": {"upper_utilization": 1.06, "status": "PMM_BOX_INCONCLUSIVE"}},
                    ],
                }
            ]
        }

        res1 = evaluate_spectral_demand_policy(
            stages, beam_independent=beam_independent, wall_sections=wall_sections, column_rows=column_rows
        )
        res2 = evaluate_spectral_demand_policy(
            stages, beam_independent=beam_independent, wall_sections=wall_sections, column_rows=column_rows
        )
        self.assertEqual(res1["result_sha256"], res2["result_sha256"])
        self.assertEqual(res1["schema"], SCHEMA)
        self.assertEqual(res1["simultaneity_basis"], SIMULTANEITY_BASIS)
        self.assertIs(res1["physical_simultaneity_reconstructed"], False)
        self.assertIs(res1["failed_bound_is_physical_failure"], False)
        self.assertEqual(res1["engineer_policy_acceptance"], "PENDING")
        self.assertEqual(res1["status"], "CONSERVATIVE_BOUND_REVIEW_REQUIRED")
        self.assertEqual(res1["total_bound_review_items"], 4)

        cols = res1["columns_pmm_envelope"]
        self.assertEqual(cols["expected"], 4)
        self.assertEqual(cols["sufficient_bound_within_capacity"], 1)
        self.assertEqual(cols["bound_review_required"], 1)
        self.assertEqual(cols["numeric_unresolved"], 1)
        self.assertEqual(cols["absent_or_held"], 1)
        self.assertEqual(cols["review_members"][0]["label"], "COL2")

        beams = res1["beams_uls_spectral_bounds"]
        self.assertEqual(beams["expected"], 5)
        self.assertEqual(beams["uls_qualified"], 1)
        self.assertEqual(beams["proven_signed_exceedance"], 1)
        self.assertEqual(beams["bound_review_required"], 2)
        self.assertEqual(beams["bound_review_axial_box_only"], 1)
        self.assertEqual(beams["bound_review_shear_torsion_or_long"], 1)
        self.assertEqual(beams["scope_incomplete_or_unverified"], 1)
        self.assertEqual(beams["review_members"][0]["member_id"], "B4")
        self.assertFalse(beams["review_members"][0]["box_only"])
        self.assertTrue(beams["review_members"][1]["box_only"])

        walls = res1["walls_pmm_boxes"]
        self.assertEqual(walls["evaluated_boxes"], 2)
        self.assertEqual(walls["sufficient_bound_within_capacity"], 1)
        self.assertEqual(walls["bound_review_required"], 1)
        self.assertEqual(walls["review_sections"][0]["pier"], "P01")

    def test_all_within_and_empty_statuses(self):
        empty = evaluate_spectral_demand_policy({})
        self.assertEqual(empty["status"], "SPECTRAL_BOUNDS_NOT_EVALUATED")
        self.assertEqual(empty["total_bound_review_items"], 0)

        within = evaluate_spectral_demand_policy(
            {
                "r08_local_slenderness": {
                    "per_member": {
                        "C1": {
                            "spectral_envelope_pmm_scenario": {
                                "status": "BOUNDED_CORNER_ENVELOPE_WITHIN_CAPACITY_NOT_PROVEN",
                                "max_bounding_utilization": 0.65,
                            }
                        }
                    }
                }
            },
            beam_independent={"beam_count": 1, "beams": [{"member_id": "B1", "uls_status": "ULS_QUALIFIED"}]},
            wall_sections={"piers": [{"pier": "P1", "seismic_sections": [{"story": "S1", "pmm": {"upper_utilization": 0.5}}]}]},
            column_rows=[{"member_id": "C1", "label": "C1", "story": "S1"}],
        )
        self.assertEqual(within["status"], "ALL_EVALUATED_SPECTRAL_BOUNDS_WITHIN_CAPACITY")
        self.assertEqual(within["total_bound_review_items"], 0)

    def test_html_and_docx_projection_pure(self):
        policy = evaluate_spectral_demand_policy(
            {
                "r08_local_slenderness": {
                    "per_member": {
                        "C2": {
                            "spectral_envelope_pmm_scenario": {
                                "status": "CONSERVATIVE_CORNER_EXCEEDS_1_0_CONCURRENT_VECTOR_REQUIRED",
                                "max_bounding_utilization": 1.15,
                                "governing_combination": "EUH1",
                            }
                        }
                    }
                }
            },
            column_rows=[{"member_id": "C2", "label": "C2", "story": "S1"}],
        )
        report = {
            "run_id": "RUN-VS6-TEST",
            "model": "TEST.EDB",
            "engineering_release": "NOT_READY",
            "formal_compliance": "NOT_PROVEN",
            "building_design": {"spectral_demand_policy": policy},
        }
        snapshot = deepcopy(report)
        summary = build_engineer_summary(report)
        self.assertEqual(report, snapshot)
        html = render_engineer_summary_html(summary)
        self.assertIn("GAP-018", html)
        self.assertIn("Column 8-corner PMM", html)
        self.assertIn("NOT alone a proven physical failure", html)

        try:
            from docx import Document
        except ModuleNotFoundError:
            self.skipTest("optional python-docx extra not installed")

        with tempfile.TemporaryDirectory() as tmp:
            tpl = Path(tmp) / "tpl.docx"
            out = Path(tmp) / "out.docx"
            doc = Document()
            doc.add_heading("Template", level=1)
            doc.save(tpl)
            render_docx_projection(summary, tpl, out)
            joined = "\n".join(c.text for t in Document(out).tables for r in t.rows for c in r.cells)
            self.assertIn("Spektral Eşzamanlılık Politikası (GAP-018)", joined)
            self.assertIn("Kolon 1", joined)

    def test_release_gate_spectral_policy_acknowledgement(self):
        # 1. Absent spectral_demand_policy -> legacy signoff still valid
        legacy = evaluate_release_gate(_all_clear_summary(), signoff=_signoff())
        self.assertEqual(legacy["decision"], DECISION_SIGNED_CANDIDATE)
        self.assertNotIn("spectral_demand_policy_summary", legacy)

        # 2. Review items > 0 -> missing acknowledgement fails closed
        s_review = _all_clear_summary()
        s_review["global_behavior"]["spectral_demand_policy"] = {
            "status": "CONSERVATIVE_BOUND_REVIEW_REQUIRED",
            "total_bound_review_items": 4,
        }
        missing = evaluate_release_gate(s_review, signoff=_signoff())
        self.assertEqual(missing["decision"], DECISION_NOT_READY)
        self.assertIn("SPECTRAL_DEMAND_POLICY_ACCEPTANCE_REQUIRED", missing["signoff"]["reasons"])

        # 3. Review items > 0 + explicit True -> accepted
        accepted = evaluate_release_gate(s_review, signoff=_signoff(spectral_demand_policy_accepted=True))
        self.assertEqual(accepted["decision"], DECISION_SIGNED_CANDIDATE)
        self.assertTrue(accepted["signoff"]["spectral_policy_acknowledged"])
        self.assertEqual(accepted["spectral_demand_policy_summary"]["total_bound_review_items"], 4)

        # 4. Explicit False -> always rejected even when review items == 0
        s_zero = _all_clear_summary()
        s_zero["global_behavior"]["spectral_demand_policy"] = {
            "status": "ALL_EVALUATED_SPECTRAL_BOUNDS_WITHIN_CAPACITY",
            "total_bound_review_items": 0,
        }
        rejected = evaluate_release_gate(s_zero, signoff=_signoff(spectral_demand_policy_accepted=False))
        self.assertEqual(rejected["decision"], DECISION_NOT_READY)
        self.assertIn("SPECTRAL_DEMAND_POLICY_REJECTED", rejected["signoff"]["reasons"])


if __name__ == "__main__":
    unittest.main()
