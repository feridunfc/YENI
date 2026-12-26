"""Focused tests for Vertical Slice #3 (GAP-009):
- End-to-end wiring of evaluate_building_story_sway_index from r08_second_order
- Full expected story-direction denominator including missing_story_direction holds
- Verified Table 4.2 uncracked stiffness reconciliation (fail-closed when unverified)
- Pure-projection JSON/HTML reporting in engineer_summary_report Ch.2
"""
from __future__ import annotations

import unittest

from tbdy_next.column_engine.ts500_column import sway_phi_reference
from tbdy_next.engineer_summary_report import build_engineer_summary, render_engineer_summary_html
from tbdy_next.engineering.story_sway_index import (
    BASIS_CRACKED_TABLE_4_2_BOUND,
    evaluate_building_story_sway_index,
)


def _sample_evidence(*, include_missing=True):
    missing = [
        {"story": "S0", "direction": "X", "reason": "STORY_WEIGHT_ROW_MISSING"},
        {"story": "S0", "direction": "Y", "reason": "STORY_WEIGHT_ROW_MISSING"},
    ] if include_missing else []
    return {
        "r08_second_order": {
            "model": "TEST_MODEL.EDB",
            "results": [
                {
                    "story": "S1",
                    "direction": "X",
                    "case": "RSX",
                    "story_height_m": "4.0",
                    "etabs_avg_drift_m_candidate": "0.0020",
                    "cumulative_seismic_weight_kn_candidate": "10000.0",
                    "reduced_story_shear_kn_candidate": "1000.0",
                },
                {
                    "story": "S1",
                    "direction": "Y",
                    "case": "RSY",
                    "story_height_m": "4.0",
                    "etabs_avg_drift_m_candidate": "0.0015",
                    "cumulative_seismic_weight_kn_candidate": "10000.0",
                    "reduced_story_shear_kn_candidate": "1000.0",
                },
            ],
            "missing_story_direction": missing,
        }
    }


def _verified_stages(*, gen_pass=True, mod_verified=True, pma_mod_pass=True):
    checks = []
    if gen_pass:
        checks.append({"check_id": "analysis_generation", "status": "PASS"})
    if pma_mod_pass:
        checks.append({"check_id": "cracked_section_modifiers", "status": "PASS"})
    cmod = {
        "status": "ETABS_TABLE_4_2_MODIFIERS_VERIFIED" if mod_verified else "MODIFIERS_INCOMPLETE_OR_MISMATCHED",
        "all_columns_match_0_70": mod_verified,
        "all_beams_match_0_35": mod_verified,
    }
    return {
        "analysis_setup_reconciliation": {
            "preflight_model_audit": {"checks": checks},
            "cracked_section_stiffness_audit": cmod,
        }
    }


class TestVs3Gap009StorySwayIndexWiring(unittest.TestCase):
    def test_empty_or_missing_r08_returns_fail_closed_empty_payload(self):
        out = evaluate_building_story_sway_index({}, {}, None)
        self.assertEqual(out["expected"], 0)
        self.assertEqual(out["evaluated"], 0)
        self.assertEqual(out["held"], 0)
        self.assertFalse(out["motor_sway_policy_changed"])
        self.assertEqual(out["engineering_release"], "NOT_READY")
        self.assertEqual(out["formal_compliance"], "NOT_PROVEN")
        self.assertIn("result_sha256", out)

    def test_denominator_preserved_exact_phi_q_and_wall_gate_hold(self):
        ev = _sample_evidence(include_missing=True)
        stages = _verified_stages(gen_pass=True, mod_verified=True, pma_mod_pass=True)
        wall_sections = {
            "batch": {"rows": [{"pier": "P1", "story": "S1", "design": {}}]},
            "expected_seismic": 10,
            "conditional_seismic_sections": 0,
        }
        out = evaluate_building_story_sway_index({}, stages, ev, wall_sections=wall_sections)
        self.assertEqual(out["expected"], 4)
        self.assertEqual(out["evaluated"], 2)
        self.assertEqual(out["held"], 2)
        self.assertTrue(out["analysis_generation_proven"])
        self.assertFalse(out["motor_sway_policy_changed"])

        expected_x = sway_phi_reference(drift_m=0.0020, sum_nd_over_length_kn_per_m=10000.0 / 4.0, story_shear_kn=1000.0)
        by_key = {(r["story"], r["direction"]): r for r in out["by_story"]}
        self.assertAlmostEqual(by_key[("S1", "X")]["phi_q_max"], expected_x, places=12)
        self.assertEqual(by_key[("S0", "X")]["status"], "HOLD")
        self.assertEqual(by_key[("S0", "Y")]["status"], "HOLD")

        blockers = set(out["wall_qualification_gate"]["blockers"])
        self.assertFalse(out["wall_qualification_gate"]["passed"])
        self.assertIn("SWAY_ROWS_HELD", blockers)
        self.assertIn("S5_WALL_QUALIFICATION_INCOMPLETE", blockers)

        # Verified Table 4.2 modifiers produce conservative uncracked bound
        unc = out["uncracked_reconciliation"]
        self.assertEqual(unc["basis"], BASIS_CRACKED_TABLE_4_2_BOUND)
        self.assertAlmostEqual(unc["max_effective_stiffness_factor"], 0.70, places=12)
        unc_x = next(r for r in unc["by_story"] if r["story"] == "S1" and r["direction"] == "X")
        self.assertAlmostEqual(unc_x["phi_q_uncracked_upper_bound"], 0.70 * expected_x, places=12)
        self.assertFalse(unc["motor_sway_policy_changed"])

    def test_unverified_modifiers_omit_uncracked_reconciliation(self):
        ev = _sample_evidence(include_missing=False)
        stages = _verified_stages(gen_pass=False, mod_verified=False, pma_mod_pass=False)
        out = evaluate_building_story_sway_index({}, stages, ev)
        self.assertEqual(out["expected"], 2)
        self.assertEqual(out["evaluated"], 2)
        self.assertEqual(out["held"], 0)
        self.assertFalse(out["analysis_generation_proven"])
        self.assertNotIn("uncracked_reconciliation", out)

    def test_engineer_summary_pure_projection_json_and_html(self):
        ev = _sample_evidence(include_missing=True)
        stages = _verified_stages(gen_pass=True, mod_verified=True, pma_mod_pass=True)
        sway = evaluate_building_story_sway_index({}, stages, ev)
        report = {"building_design": {"story_sway_index": sway}}
        summary = build_engineer_summary(report)
        proj = summary["global_behavior"]["story_sway_index"]
        self.assertEqual(proj["expected"], 4)
        self.assertEqual(proj["evaluated"], 2)
        self.assertEqual(proj["held"], 2)
        self.assertEqual(proj["uncracked_basis"], BASIS_CRACKED_TABLE_4_2_BOUND)
        self.assertAlmostEqual(proj["uncracked_max_factor"], 0.70, places=12)
        self.assertFalse(proj["motor_sway_policy_changed"])

        html = render_engineer_summary_html(summary)
        self.assertIn("Story Sway Index", html)
        self.assertIn("0.050", html)
        self.assertIn("CRACKED_TABLE_4_2_CONSERVATIVE_BOUND", html)
        self.assertIn("SWAY_PREVENTED_NUMERICAL", html)


if __name__ == "__main__":
    unittest.main()
