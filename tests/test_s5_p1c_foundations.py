"""Unit tests for S5 P1-C engine foundations (generation proof, H_N/1.4TpA, 100/30, wall gaps)."""
from __future__ import annotations

from decimal import Decimal
import inspect
import unittest

from tbdy_next.engineering import g2_contract
from tbdy_next.engineering.analysis_setup import audit_seismic_100_30_combinations
from tbdy_next.engineering.equivalent_period import evaluate_period_cap_tbdy_4_7_3
from tbdy_next.engineering.generation_proof import (
    CASE_STATUS_FINISHED,
    verify_analysis_generation_proof,
)
from tbdy_next.engineering.model_audit_gate import audit_tbdy_model_preflight
from tbdy_next.engineering.wall_batch import summarize_wall_qualification_gaps


def _valid_proof_evidence():
    sha = "a" * 64
    return {
        "model_locked_before": True,
        "model_locked_after": True,
        "units": 6,
        "same_session_capture": True,
        "selection_restored": True,
        "model_sha_before": sha,
        "model_sha_after": sha,
        "case_statuses": {"Modal": 4, "SPECX_UST": 4, "SPECY_UST": 4, "DL": 4, "LL": 4},
    }


class GenerationProofTests(unittest.TestCase):
    def test_valid_single_session_proof_passes(self):
        out = verify_analysis_generation_proof(
            _valid_proof_evidence(),
            required_cases=("Modal", "SPECX_UST", "SPECY_UST", "DL", "LL"),
        )
        self.assertEqual(out["status"], "SINGLE_SESSION_GENERATION_PROVEN")
        self.assertTrue(out["analysis_generation_proven"])
        self.assertEqual(out["verified_case_count"], 5)
        self.assertEqual(out["formal_compliance"], "NOT_PROVEN")
        self.assertEqual(out["engineering_release"], "NOT_READY")

    def test_each_missing_or_invalid_condition_fails_closed(self):
        req = ("Modal", "SPECX_UST")
        for mut in (
            lambda e: e.update(model_locked_after=False),
            lambda e: e.update(units=12),
            lambda e: e.update(units=6.0),
            lambda e: e.update(same_session_capture=False),
            lambda e: e.update(selection_restored=False),
            lambda e: e.update(model_sha_after="b" * 64),
            lambda e: e.update(model_sha_before=None),
            lambda e: e["case_statuses"].update(SPECX_UST=1),
            lambda e: e["case_statuses"].pop("Modal"),
        ):
            ev = _valid_proof_evidence()
            mut(ev)
            out = verify_analysis_generation_proof(ev, required_cases=req)
            self.assertEqual(out["status"], "GENERATION_UNPROVEN")
            self.assertFalse(out["analysis_generation_proven"])
            self.assertTrue(out["reasons"])
        self.assertEqual(CASE_STATUS_FINISHED, 4)

    def test_contradictory_generation_proof_holds_in_audit_gate(self):
        from tests.test_model_audit_gate import _valid_snapshot

        snap = _valid_snapshot("ETEX_TBDY2018_SINGLE_STAGE_V1")
        snap["capture_metadata"]["analysis_generation_proven"] = True
        snap["capture_metadata"]["generation_proof"] = {
            "status": "GENERATION_UNPROVEN",
            "analysis_generation_proven": False,
        }
        out = audit_tbdy_model_preflight(snap)
        self.assertEqual(out["gate_decision"], "HOLD_MISSING_INPUT")
        chk = next(c for c in out["checks"] if c["id"] == "lock_units_generation")
        self.assertIn("ANALYSIS_GENERATION_PROOF_INVALID", chk["reasons"])


class PeriodCapTests(unittest.TestCase):
    def test_tbdy_4_7_3_period_cap_and_clamping(self):
        out = evaluate_period_cap_tbdy_4_7_3(
            hn_m="19.65",
            structural_system="RC_FRAME_AND_WALL",
            t_x_s="0.485",
            t_y_s="1.150",
            hn_origin="PROJECT_INPUT",
        )
        self.assertEqual(out["status"], "EVALUATED")
        expected_tpa = Decimal("0.07") * (Decimal("19.65") ** Decimal("0.75"))
        expected_cap = Decimal("1.4") * expected_tpa
        self.assertAlmostEqual(float(out["tpa_s"]), float(expected_tpa), places=6)
        self.assertAlmostEqual(float(out["cap_1_4_tpa_s"]), float(expected_cap), places=6)
        self.assertFalse(out["axes"]["X"]["exceeds_cap"])
        self.assertEqual(out["axes"]["X"]["t_governing_s"], "0.485")
        self.assertTrue(out["axes"]["Y"]["exceeds_cap"])
        self.assertAlmostEqual(float(out["axes"]["Y"]["t_governing_s"]), float(expected_cap), places=6)

    def test_invalid_hn_origin_or_system_holds(self):
        bad_origin = evaluate_period_cap_tbdy_4_7_3(
            hn_m=19.65, structural_system="RC_FRAME_AND_WALL", t_x_s=0.5, t_y_s=0.5, hn_origin="GUESSED"
        )
        self.assertEqual(bad_origin["status"], "HOLD")
        self.assertIn("HN_ORIGIN_UNVERIFIED", bad_origin["reasons"])

        bad_sys = evaluate_period_cap_tbdy_4_7_3(
            hn_m=19.65, structural_system="UNKNOWN", t_x_s=0.5, t_y_s=0.5
        )
        self.assertEqual(bad_sys["status"], "HOLD")
        self.assertTrue(any("STRUCTURAL_SYSTEM_UNKNOWN" in r for r in bad_sys["reasons"]))


class Orthogonal10030AuditTests(unittest.TestCase):
    def test_exact_100_30_nested_and_mismatch(self):
        ok_rows = [
            {"Name": "G", "Type": "Linear Add", "LoadName": "DL", "SF": "1"},
            {"Name": "EU1", "Type": "Linear Add", "LoadName": "G", "SF": "1"},
            {"Name": "EU1", "Type": "None", "LoadName": "SPECX_UST", "SF": "1"},
            {"Name": "EU1", "Type": "None", "LoadName": "SPECY_UST", "SF": "0.3"},
            {"Name": "EUD2", "Type": "Linear Add", "LoadName": "SPECX_UST", "SF": "0.75"},
            {"Name": "EUD2", "Type": "None", "LoadName": "SPECY_UST", "SF": "2.5"},
            {"Name": "ENVE_EU", "Type": "Envelope", "LoadName": "EU1", "SF": "1"},
        ]
        ok = audit_seismic_100_30_combinations(ok_rows, spectrum_x="SPECX_UST", spectrum_y="SPECY_UST")
        self.assertEqual(ok["status"], "EXACT_100_30_VERIFIED")
        self.assertEqual(ok["evaluated_seismic_combos"], 2)
        self.assertEqual(ok["exact_100_30_count"], 2)
        self.assertTrue(ok["all_match_100_30"])

        bad_rows = [
            {"Name": "BAD", "Type": "Linear Add", "LoadName": "SPECX_UST", "SF": "1"},
            {"Name": "BAD", "Type": "None", "LoadName": "SPECY_UST", "SF": "0.4"},
        ]
        bad = audit_seismic_100_30_combinations(bad_rows, spectrum_x="SPECX_UST", spectrum_y="SPECY_UST")
        self.assertEqual(bad["status"], "ORTHOGONAL_RATIO_MISMATCH")
        self.assertEqual(len(bad["non_100_30_combos"]), 1)
        self.assertFalse(bad["all_match_100_30"])


class WallQualificationGapTests(unittest.TestCase):
    def test_denominator_and_blockers_preserved(self):
        batch = {
            "rows": [
                {"component_status": "OK", "design": {"expected_faces": 2, "conditional_faces": 2, "reason": "NO_PMM_APPROVAL"}},
                {"component_status": "OK", "design": {"expected_faces": 2, "conditional_faces": 0, "reason": "PIER_SECTION_AND_CAGE_REQUIRED"}},
                {"component_status": "OK", "design": {"expected_faces": 2, "conditional_faces": 0, "reason": "PIER_SECTION_AND_CAGE_REQUIRED"}},
            ]
        }
        out = summarize_wall_qualification_gaps(batch)
        self.assertEqual(out["total_rows"], 3)
        self.assertEqual(out["component_ok_count"], 3)
        self.assertEqual(out["conditional_design_count"], 1)
        self.assertEqual(out["full_qualified_count"], 0)
        self.assertEqual(out["blocker_counts"], {"NO_PMM_APPROVAL": 1, "PIER_SECTION_AND_CAGE_REQUIRED": 2})
        self.assertEqual(out["formal_compliance"], "NOT_PROVEN")


class S5G2UnaffectedTests(unittest.TestCase):
    def test_s5_files_outside_g2_fingerprint_list(self):
        src = inspect.getsource(g2_contract.frame_implementation_sha256)
        for rel in (
            "engineering/generation_proof.py",
            "engineering/equivalent_period.py",
            "engineering/analysis_setup.py",
            "engineering/wall_batch.py",
            "preflight_capture.py",
            "engineering/model_audit_gate.py",
        ):
            self.assertNotIn(rel, src)


if __name__ == "__main__":
    unittest.main()
