"""Unit tests for Task 2: TS 500 §7.6.2.1 uncracked-section sway reconciliation."""
from __future__ import annotations

import math
from unittest import TestCase

from tbdy_next.engineering.story_sway_index import (
    BASIS_CRACKED_TABLE_4_2_BOUND,
    BASIS_DIRECT_UNCRACKED,
    CLAUSE_UNCRACKED_SWAY,
    DISPOSITION_DIRECT_UNCRACKED_PREVENTED,
    DISPOSITION_EXCEEDS_SWAY_LIMIT,
    DISPOSITION_HOLD_BRANCH_CHANGE,
    DISPOSITION_HOLD_UNQUALIFIED,
    DISPOSITION_REMAINS_NEAR_LIMIT_HOLD,
    DISPOSITION_UNCRACKED_MARGIN_VERIFIED,
    RECONCILIATION_SCHEMA,
    StorySwayIndexError,
    evaluate_story_sway_index,
    evaluate_uncracked_sway_reconciliation,
)

_TABLE_4_2 = {
    "basement_wall_in_plane": 0.80,
    "column_flexure": 0.70,
    "wall_in_plane": 0.50,
    "beam_flexure": 0.35,
}
_WALL_OK = {"total_rows": 4, "full_qualified_count": 4}
_BASEMENT_COLS = {"+0.00": ["271", "272", "274", "280", "281"]}


def _row(story: str, direction: str, q_target: float, *, combo: str = "Duct_SeisX") -> dict:
    # With h=1.0, N=1000, V=30000: phi_q = 1.5 * avg_drift * (1000/30000) = avg_drift * 0.05
    avg_drift = q_target / 0.05
    return {
        "story": story,
        "direction": direction,
        "combination_id": combo,
        "step_type": "Max",
        "drift_population": "AVERAGE_STORY_DRIFT",
        "avg_drift_ratio": avg_drift,
        "total_axial_load_kn": 1000.0,
        "total_story_shear_kn": 30000.0,
        "story_height_m": 1.0,
        "includes_walls": True,
    }


class UncrackedSwayReconciliationTests(TestCase):
    def test_backward_compatibility_without_reconciliation(self) -> None:
        res = evaluate_story_sway_index(
            [_row("+0.00", "X", 0.047107)],
            analysis_generation_proven=True,
            wall_qualification_summary=_WALL_OK,
        )
        self.assertNotIn("uncracked_reconciliation", res)
        self.assertFalse(res["motor_sway_policy_changed"])

    def test_cracked_table_4_2_bound_clears_basement_near_limit(self) -> None:
        sway = evaluate_story_sway_index(
            [_row("+0.00", "X", 0.047107), _row("+0.00", "Y", 0.040291, combo="Duct_SeisY")],
            analysis_generation_proven=True,
            wall_qualification_summary=_WALL_OK,
            stiffness_reconciliation={
                "basis": BASIS_CRACKED_TABLE_4_2_BOUND,
                "table_4_2_modifiers": _TABLE_4_2,
                "reviewed_members": _BASEMENT_COLS,
            },
        )
        rec = sway["uncracked_reconciliation"]
        self.assertEqual(rec["schema"], RECONCILIATION_SCHEMA)
        self.assertEqual(rec["clause_reference"], CLAUSE_UNCRACKED_SWAY)
        self.assertAlmostEqual(rec["max_effective_stiffness_factor"], 0.80)
        self.assertEqual(rec["blockers"], [])
        self.assertFalse(rec["motor_sway_policy_changed"])
        self.assertTrue(rec["policy_change_requires_engineer_signoff"])
        self.assertEqual(rec["formal_compliance"], "NOT_PROVEN")
        self.assertEqual(rec["engineering_release"], "NOT_READY")

        by_key = {(r["story"], r["direction"]): r for r in rec["by_story"]}
        x = by_key[("+0.00", "X")]
        self.assertAlmostEqual(x["phi_q_uncracked_upper_bound"], 0.047107 * 0.80, places=6)
        self.assertTrue(x["clears_near_limit_band"])
        self.assertEqual(x["disposition"], DISPOSITION_UNCRACKED_MARGIN_VERIFIED)
        self.assertEqual(x["reviewed_members"], ["271", "272", "274", "280", "281"])
        # Cracked classification must remain preserved!
        self.assertEqual(x["governing_cracked_classification"], "HOLD_NEAR_LIMIT_REVIEW_REQUIRED")

    def test_boundary_still_near_limit_stays_hold(self) -> None:
        sway = evaluate_story_sway_index(
            [_row("+0.00", "X", 0.049)],
            analysis_generation_proven=True,
            wall_qualification_summary=_WALL_OK,
        )
        rec = evaluate_uncracked_sway_reconciliation(
            sway,
            basis=BASIS_CRACKED_TABLE_4_2_BOUND,
            table_4_2_modifiers={"basement_wall": 0.95},
        )
        entry = rec["by_story"][0]
        self.assertAlmostEqual(entry["phi_q_uncracked_upper_bound"], 0.04655, places=6)
        self.assertFalse(entry["clears_near_limit_band"])
        self.assertEqual(entry["disposition"], DISPOSITION_REMAINS_NEAR_LIMIT_HOLD)

    def test_permitted_storey_never_flips_on_bound_alone(self) -> None:
        sway = evaluate_story_sway_index(
            [_row("+14.5", "X", 0.054679), _row("+4.50", "X", 0.090719)],
            analysis_generation_proven=True,
            wall_qualification_summary=_WALL_OK,
        )
        rec = evaluate_uncracked_sway_reconciliation(
            sway,
            basis=BASIS_CRACKED_TABLE_4_2_BOUND,
            table_4_2_modifiers=_TABLE_4_2,
        )
        by_key = {(r["story"], r["direction"]): r for r in rec["by_story"]}
        # 0.054679 * 0.80 = 0.0437432 < 0.05 -> MUST HOLD, never flip!
        self.assertEqual(by_key[("+14.5", "X")]["disposition"], DISPOSITION_HOLD_BRANCH_CHANGE)
        # 0.090719 * 0.80 = 0.0725752 > 0.05 -> SWAY_PERMITTED_OR_EXCEEDS_LIMIT
        self.assertEqual(by_key[("+4.50", "X")]["disposition"], DISPOSITION_EXCEEDS_SWAY_LIMIT)

    def test_invalid_modifiers_fail_closed(self) -> None:
        sway = evaluate_story_sway_index(
            [_row("+0.00", "X", 0.047107)],
            analysis_generation_proven=True,
            wall_qualification_summary=_WALL_OK,
        )
        for bad in ({}, {"a": 1.01}, {"a": 0.0}, {"a": -0.5}, {"a": True}, {"a": math.nan}, {"a": 1.0}):
            rec = evaluate_uncracked_sway_reconciliation(
                sway,
                basis=BASIS_CRACKED_TABLE_4_2_BOUND,
                table_4_2_modifiers=bad,
            )
            self.assertTrue(rec["blockers"], f"Expected blocker for {bad}")
            self.assertEqual(rec["by_story"][0]["disposition"], DISPOSITION_HOLD_UNQUALIFIED)

    def test_missing_rule_card_or_failed_wall_gate_holds(self) -> None:
        sway_no_rc = evaluate_story_sway_index(
            [_row("+0.00", "X", 0.047107)],
            analysis_generation_proven=True,
            wall_qualification_summary=_WALL_OK,
            rule_cards={},
        )
        rec = evaluate_uncracked_sway_reconciliation(
            sway_no_rc,
            basis=BASIS_CRACKED_TABLE_4_2_BOUND,
            table_4_2_modifiers=_TABLE_4_2,
        )
        self.assertIn("HOLD_RULE_CARD_UNAVAILABLE", rec["blockers"])
        self.assertEqual(rec["by_story"][0]["disposition"], DISPOSITION_HOLD_UNQUALIFIED)

        sway_no_wall = evaluate_story_sway_index(
            [_row("+0.00", "X", 0.047107)],
            analysis_generation_proven=True,
            wall_qualification_summary={"total_rows": 4, "full_qualified_count": 2},
        )
        rec2 = evaluate_uncracked_sway_reconciliation(
            sway_no_wall,
            basis=BASIS_CRACKED_TABLE_4_2_BOUND,
            table_4_2_modifiers=_TABLE_4_2,
        )
        self.assertEqual(rec2["by_story"][0]["disposition"], DISPOSITION_HOLD_UNQUALIFIED)

    def test_direct_uncracked_model_positive_and_negatives(self) -> None:
        cracked = evaluate_story_sway_index(
            [_row("+0.00", "X", 0.047107), _row("+0.00", "Y", 0.040291, combo="Duct_SeisY")],
            analysis_generation_proven=True,
            wall_qualification_summary=_WALL_OK,
        )
        uncracked_ok = evaluate_story_sway_index(
            [_row("+0.00", "X", 0.032)],
            analysis_generation_proven=True,
            wall_qualification_summary=_WALL_OK,
        )
        rec = evaluate_uncracked_sway_reconciliation(
            cracked,
            basis=BASIS_DIRECT_UNCRACKED,
            uncracked_sway_result=uncracked_ok,
        )
        by_key = {(r["story"], r["direction"]): r for r in rec["by_story"]}
        self.assertEqual(by_key[("+0.00", "X")]["disposition"], DISPOSITION_DIRECT_UNCRACKED_PREVENTED)
        self.assertEqual(by_key[("+0.00", "Y")]["disposition"], DISPOSITION_HOLD_UNQUALIFIED)

        uncracked_unproven = evaluate_story_sway_index(
            [_row("+0.00", "X", 0.032)],
            analysis_generation_proven=False,
            wall_qualification_summary=_WALL_OK,
        )
        rec_unp = evaluate_uncracked_sway_reconciliation(
            cracked,
            basis=BASIS_DIRECT_UNCRACKED,
            uncracked_sway_result=uncracked_unproven,
        )
        self.assertIn("DIRECT_UNCRACKED_GENERATION_NOT_PROVEN", rec_unp["blockers"])

    def test_unsupported_basis_raises(self) -> None:
        sway = evaluate_story_sway_index(
            [_row("+0.00", "X", 0.047107)],
            analysis_generation_proven=True,
            wall_qualification_summary=_WALL_OK,
        )
        with self.assertRaisesRegex(StorySwayIndexError, "SWAY_RECONCILIATION_UNSUPPORTED_BASIS"):
            evaluate_uncracked_sway_reconciliation(sway, basis="UNKNOWN_BASIS")
