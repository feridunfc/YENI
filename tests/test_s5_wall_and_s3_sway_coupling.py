"""Tests for Milestone B: S5 wall strong-wall clearance fix & S3 TS500_7_13 sway coupling."""
from __future__ import annotations

import inspect
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from tbdy_next.engineering import g2_contract
from tbdy_next.engineering.pier_joint_strength import _beam_ends
from tbdy_next.engineering.story_sway_index import (
    CONDITIONAL_PERMITTED,
    CONDITIONAL_PREVENTED,
    CONDITIONAL_SYSTEM,
    CONDITIONAL_SYSTEM_WITH_HOLDS,
    HOLD_CLASSIFICATION,
    HOLD_NEAR_LIMIT,
    HOLD_RULE_CARD_UNAVAILABLE,
    evaluate_story_sway_index,
)
from tbdy_next.engineering.wall_batch import summarize_wall_qualification_gaps
from tbdy_next.etabs_geometry import FRAME_INSERTION
from tbdy_next.verification.rule_cards import load_rule_cards


def _pier_fixture(*, beam_x_start: float, beam_x_end: float, beam_y: float = 0.0,
                  cardinal: str = "8 (Top Center)", zi: str = "0", xj: str = "0",
                  width_mm: str | float | None = 400.0):
    source = {
        "vs06_b1_geometry_source": {
            "table_reads": {
                "Wall Object Connectivity": {
                    "table_key": "Wall Object Connectivity", "status": "CAPTURED",
                    "fields": ["UniqueName", "UniquePt3", "UniquePt4", "Story"],
                    "row_count": 1,
                    "rows": [{"UniqueName": "W1", "UniquePt3": "P_L", "UniquePt4": "P_R", "Story": "+9.00"}],
                    "field_metadata": {"status": "OK", "field_keys": ["UniqueName", "UniquePt3", "UniquePt4", "Story"], "units_by_field": {}},
                },
                "Point Object Connectivity": {
                    "table_key": "Point Object Connectivity", "status": "CAPTURED",
                    "fields": ["UniqueName", "X", "Y", "Z"],
                    "row_count": 4,
                    "rows": [
                        {"UniqueName": "P_L", "X": "0", "Y": "0", "Z": "9.0"},
                        {"UniqueName": "P_R", "X": "4", "Y": "0", "Z": "9.0"},
                        {"UniqueName": "BI", "X": str(beam_x_start), "Y": str(beam_y), "Z": "9.0"},
                        {"UniqueName": "BJ", "X": str(beam_x_end), "Y": str(beam_y), "Z": "9.0"},
                    ],
                    "field_metadata": {"status": "OK", "field_keys": ["UniqueName", "X", "Y", "Z"], "units_by_field": {"X": "m", "Y": "m", "Z": "m"}},
                },
            }
        },
        "column_axial": {
            "r10_source": {
                "table_reads": {
                    FRAME_INSERTION: {
                        "table_key": FRAME_INSERTION, "status": "CAPTURED",
                        "fields": ["UniqueName", "CardinalPt", "Story", "XI", "YI", "ZI", "XJ", "YJ", "ZJ", "OffsetCSys"],
                        "row_count": 1,
                        "rows": [{
                            "UniqueName": "B1", "CardinalPt": cardinal, "Story": "+9.00",
                            "XI": "0", "YI": "0", "ZI": zi, "XJ": xj, "YJ": "0", "ZJ": "0",
                            "OffsetCSys": "Local",
                        }],
                        "field_metadata": {
                            "status": "OK",
                            "table_version": 1,
                            "field_keys": ["UniqueName", "CardinalPt", "Story", "XI", "YI", "ZI", "XJ", "YJ", "ZJ", "OffsetCSys"],
                            "units_by_field": {"XI": "m", "YI": "m", "ZI": "m", "XJ": "m", "YJ": "m", "ZJ": "m"},
                        },
                    }
                }
            }
        },
        "geometry_capture": {
            "tables": {
                "BEAM_CONNECTIVITY": {
                    "table_key": "BEAM_CONNECTIVITY", "status": "CAPTURED",
                    "fields": ["UniqueName", "Story", "UniquePtI", "UniquePtJ"],
                    "row_count": 1,
                    "rows": [{"UniqueName": "B1", "Story": "+9.00", "UniquePtI": "BI", "UniquePtJ": "BJ"}],
                    "field_metadata": {"status": "OK", "field_keys": ["UniqueName", "Story", "UniquePtI", "UniquePtJ"], "units_by_field": {}},
                }
            }
        },
    }
    entry = {"member_id": "B1", "label": "B1", "horizontal_local2_up": True}
    if width_mm is not None:
        entry["width_mm"] = width_mm
    stages = {"beam_r10": {"beams": [entry]}}
    panel = {"member": "W1", "story": "+9.00", "top_z_m": 9.0}
    return source, stages, panel


class PierBeamClearanceTests(unittest.TestCase):
    def test_far_away_dropped_beam_does_not_block_pier(self):
        src, stages, panel = _pier_fixture(beam_x_start=4.0, beam_x_end=10.0, beam_y=4.6, zi="-0.3")
        with self.assertRaisesRegex(ValueError, "NO_STRONG_AXIS_BEAM_END_BOUND_TO_PIER"):
            _beam_ends(src, stages, panel, 400.0)

    def test_nearby_displaced_or_non_center_beam_still_raises(self):
        src_disp, stages_disp, panel_disp = _pier_fixture(beam_x_start=4.0, beam_x_end=7.0, beam_y=0.0, zi="-0.3")
        with self.assertRaisesRegex(ValueError, "BEAM_PLACEMENT_OR_HORIZONTAL_AXIS_UNBOUND"):
            _beam_ends(src_disp, stages_disp, panel_disp, 400.0)

        src_card, stages_card, panel_card = _pier_fixture(beam_x_start=4.0, beam_x_end=7.0, beam_y=0.5, cardinal="7 (Top Left)")
        with self.assertRaisesRegex(ValueError, "BEAM_PLACEMENT_OR_HORIZONTAL_AXIS_UNBOUND"):
            _beam_ends(src_card, stages_card, panel_card, 400.0)

        # Far-away beam whose shift reaches the pier MUST still fail closed.
        src_reach, stages_reach, panel_reach = _pier_fixture(beam_x_start=4.0, beam_x_end=7.0, beam_y=2.0, xj="2.0")
        with self.assertRaisesRegex(ValueError, "BEAM_PLACEMENT_OR_HORIZONTAL_AXIS_UNBOUND"):
            _beam_ends(src_reach, stages_reach, panel_reach, 400.0)

    def test_unparseable_translation_field_always_raises(self):
        src, stages, panel = _pier_fixture(beam_x_start=40.0, beam_x_end=45.0, beam_y=40.0, zi="bad_num")
        with self.assertRaisesRegex(ValueError, "BEAM_PLACEMENT_OR_HORIZONTAL_AXIS_UNBOUND"):
            _beam_ends(src, stages, panel, 400.0)


class SwayRuleCardAndWallGateTests(unittest.TestCase):
    def _row(self, **over):
        r = {
            "story": "+0.00", "direction": "X", "combination_id": "Duct_SeisX",
            "step_type": "Max", "drift_population": "AVERAGE_STORY_DRIFT",
            "avg_drift_ratio": 0.002145, "total_axial_load_kn": 208224.0,
            "total_story_shear_kn": 14222.0, "story_height_m": 4.5, "includes_walls": True,
        }
        r.update(over)
        return r

    def _satisfied_wall_summary(self):
        return {
            "total_rows": 30,
            "full_qualified_count": 0,
            "section_metrics": {
                "expected_seismic": 320,
                "conditional_seismic_sections": 320,
                "conditional_piers": 6,
                "expected_piers": 6,
                "expected_strong_wall": 160,
                "evaluated_strong_wall": 160,
                "satisfied_strong_wall": 160,
                "axial_limit_exceedances": 0,
                "satisfied_sections": 320,
            },
        }

    def test_ts500_7_13_card_loaded_and_sway1_reference_matched(self):
        cards = load_rule_cards()
        self.assertIn("TS500_7_13", cards)
        self.assertEqual(cards["TS500_7_13"]["normative_status"], "CLAUSE_NORMATIVE")

        # Independent TS 500 Eq. 7.13 check against Drive sway1.docx Dir 2 Table 2:
        # Storey 1: h=300 cm, delta=2.20 mm, sumNd=967.512 t, sumVf=23.996 t -> Prevented (~0.0443)
        # Storey 2: h=300 cm, delta=2.94 mm, sumNd=739.175 t, sumVf=19.059 t -> Permitted (~0.0570)
        rows = [
            self._row(story="1", direction="Y", avg_drift_ratio=2.20e-3 / 3.0, total_axial_load_kn=967.512 * 9.80665, total_story_shear_kn=23.996 * 9.80665, story_height_m=3.0),
            self._row(story="2", direction="Y", avg_drift_ratio=2.94e-3 / 3.0, total_axial_load_kn=739.175 * 9.80665, total_story_shear_kn=19.059 * 9.80665, story_height_m=3.0),
            self._row(story="3", direction="Y", avg_drift_ratio=2.35e-3 / 3.0, total_axial_load_kn=498.309 * 9.80665, total_story_shear_kn=13.472 * 9.80665, story_height_m=3.0),
            self._row(story="4", direction="Y", avg_drift_ratio=1.44e-3 / 3.0, total_axial_load_kn=249.709 * 9.80665, total_story_shear_kn=7.166 * 9.80665, story_height_m=3.0),
        ]
        out = evaluate_story_sway_index(rows, model_id="SWAY1_DOCX")
        self.assertEqual(out["rule_card"]["rule_card_id"], "TS500_7_13")
        self.assertEqual(out["engineering_classification"], HOLD_CLASSIFICATION)
        self.assertTrue(out["mixed_storey_system"])
        expected_q = [0.044348, 0.057011, 0.043462, 0.025091]
        expected_b = ["SWAY_PREVENTED_NUMERICAL", "SWAY_PERMITTED_NUMERICAL", "SWAY_PREVENTED_NUMERICAL", "SWAY_PREVENTED_NUMERICAL"]
        for row, q_exp, b_exp in zip(out["rows"], expected_q, expected_b):
            self.assertAlmostEqual(row["phi_q"], q_exp, places=3)
            self.assertEqual(row["numerical_branch"], b_exp)

    def test_missing_rule_card_and_incomplete_wall_gate_hold(self):
        rows = [self._row()]
        no_card = evaluate_story_sway_index(rows, rule_cards={})
        self.assertEqual(no_card["engineering_classification"], HOLD_RULE_CARD_UNAVAILABLE)
        self.assertFalse(no_card["wall_qualification_gate"]["passed"])

        unproven = evaluate_story_sway_index(
            rows, analysis_generation_proven=False, wall_qualification_summary=self._satisfied_wall_summary(),
        )
        self.assertEqual(unproven["engineering_classification"], HOLD_CLASSIFICATION)
        self.assertIn("ANALYSIS_GENERATION_NOT_PROVEN", unproven["wall_qualification_gate"]["blockers"])

        incomplete_wall = self._satisfied_wall_summary()
        incomplete_wall["section_metrics"]["satisfied_strong_wall"] = 159
        held_wall = evaluate_story_sway_index(
            rows, analysis_generation_proven=True, wall_qualification_summary=incomplete_wall,
        )
        self.assertEqual(held_wall["engineering_classification"], HOLD_CLASSIFICATION)
        self.assertIn("S5_WALL_QUALIFICATION_INCOMPLETE", held_wall["wall_qualification_gate"]["blockers"])

    def test_satisfied_wall_gate_classifies_conditionally_and_holds_near_limit(self):
        rows = [
            self._row(story="+0.00", direction="X", avg_drift_ratio=0.002145, total_story_shear_kn=14222.0),  # ~0.0471 near limit
            self._row(story="+0.00", direction="Y", avg_drift_ratio=0.001835, total_story_shear_kn=14225.0),  # ~0.0403 prevented
            self._row(story="+4.50", direction="X", avg_drift_ratio=0.003400, total_story_shear_kn=14160.0),  # ~0.0750 permitted
        ]
        out = evaluate_story_sway_index(
            rows,
            analysis_generation_proven=True,
            wall_qualification_summary=self._satisfied_wall_summary(),
        )
        self.assertTrue(out["wall_qualification_gate"]["passed"])
        self.assertEqual(out["engineering_classification"], CONDITIONAL_SYSTEM_WITH_HOLDS)
        by_key = {(r["story"], r["direction"]): r for r in out["by_story"]}
        self.assertEqual(by_key[("+0.00", "X")]["engineering_classification"], HOLD_NEAR_LIMIT)
        self.assertEqual(by_key[("+0.00", "Y")]["engineering_classification"], CONDITIONAL_PREVENTED)
        self.assertEqual(by_key[("+4.50", "X")]["engineering_classification"], CONDITIONAL_PERMITTED)
        self.assertFalse(out["motor_sway_policy_changed"])
        self.assertEqual(out["formal_compliance"], "NOT_PROVEN")
        self.assertEqual(out["engineering_release"], "NOT_READY")

        # Without near-limit storeys:
        out_clean = evaluate_story_sway_index(
            rows[1:],
            analysis_generation_proven=True,
            wall_qualification_summary=self._satisfied_wall_summary(),
        )
        self.assertEqual(out_clean["engineering_classification"], CONDITIONAL_SYSTEM)

    def test_summarize_wall_qualification_gaps_accepts_wall_sections(self):
        ws = {
            "expected_seismic": 320, "conditional_seismic_sections": 320,
            "conditional_piers": 6, "piers": [{}] * 6,
            "expected_strong_wall": 160, "evaluated_strong_wall": 160, "satisfied_strong_wall": 160,
            "axial_limit_exceedances": 0, "satisfied_sections": 320,
            "batch": {"rows": [{"design": {"expected_faces": 2, "conditional_faces": 2, "axial": {"ratio": 0.1}}}]},
        }
        gap = summarize_wall_qualification_gaps(ws)
        self.assertEqual(gap["total_rows"], 1)
        self.assertEqual(gap["section_metrics"]["satisfied_strong_wall"], 160)
        self.assertEqual(gap["section_metrics"]["expected_piers"], 6)


class MilestoneBG2UnaffectedTests(unittest.TestCase):
    def test_modified_files_outside_g2_fingerprint_list(self):
        src = inspect.getsource(g2_contract.frame_implementation_sha256)
        for rel in (
            "engineering/pier_joint_strength.py",
            "engineering/wall_batch.py",
            "engineering/story_sway_index.py",
            "verification/golden_gate.py",
        ):
            self.assertNotIn(rel, src)


if __name__ == "__main__":
    unittest.main()
