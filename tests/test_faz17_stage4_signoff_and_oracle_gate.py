"""Faz 17: Stage-4 independent engineer sign-off workflow & oracle closure gate."""
from __future__ import annotations

from contextlib import redirect_stdout
import inspect
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tbdy_next import cli
from tbdy_next.engineering import g2_contract
from tbdy_next.engineering.release_gate import (
    STAGE4_NOT_READY,
    STAGE4_SIGNED_CANDIDATE,
    SIGNOFF_SCHEMA,
    audit_stage4_evidence_pack,
    build_closure_dashboard,
    evaluate_stage4_signoff_readiness,
    sign_engineer_signoff,
)


def _clean_summary() -> dict:
    return {
        "run_id": "RUN-17000000000000000000000000000001",
        "model": "GenericStage4Building.EDB",
        "provenance": {"input_sha256": "a" * 64, "results_sha256": "b" * 64},
        "preflight_model_audit": {
            "profile_id": "GENERIC_TBDY2018_COEFFICIENT_V1",
            "gate_decision": "QUALIFIED_FOR_CALCULATION",
            "checks": [
                {"id": "lock_units_generation", "status": "PASS", "reasons": [], "details": {"analysis_generation_proven": True}},
                {"id": "story_and_basement_topology", "status": "PASS", "reasons": [], "details": {"story_count": 3}},
            ],
        },
        "physical_scope": {"story_count": 3, "stories": [{"name": f"S{i}"} for i in range(3)], "object_counts": {}},
        "global_behavior": {
            "drift_summary": {"evaluated_count": 6, "expected_count": 6},
            "drifts_periods_diaphragm": {"drift_rows": [{"story": "S1", "direction": "X", "ratio_0008": 0.45}]},
            "storey_theta": {"expected_count": 1, "rows": [["S1", "X", "EQX", "1", "1", "1", "0.02", "0.08"]]},
            "modal_base_shear_scaling": {"evaluated_directions": 2, "governing_gamma_e": "0.90", "beta_x": 1.0, "beta_y": 1.0, "status": "WITHIN_LIMIT"},
        },
        "columns": {
            "expected_count": 12,
            "evaluated_count": 12,
            "failed_columns": [],
            "status_counts": {"WITHIN_LIMIT": 12},
            "column_engineering": {"axial": {"exceedances": 0}},
        },
        "joints_and_scwb": {"scwb": {"below_1_0_count": 0, "total": 12}},
        "beams": {
            "beam_count": 18,
            "qualified_beam_count": 18,
            "concurrent_longitudinal_exceedances": 0,
            "concurrent_stirrup_exceedances": 0,
            "combined_web_crushing_exceedances": 0,
            "serviceability": {"expected": 18, "evaluated_deflection": 18, "evaluated_crack": 18, "deflection_exceedances": 0, "crack_exceedances": 0},
        },
        "walls_and_joints": {
            "wall_capacity_shear_status": "WITHIN_LIMIT",
            "wall_sections_summary": {"axial_limit_exceedances": 0},
        },
        "slabs_and_supports": {
            "slab_thickness_status": "MEETS_MINIMUM",
            "failed_support_count": 0,
            "held_support_count": 0,
            "slab_flexure": {"expected": 6, "evaluated": 6, "exceedance_count": 0},
            "slab_serviceability": {"expected": 6, "evaluated_deflection": 6, "evaluated_crack": 6, "deflection_exceedances": 0, "crack_exceedances": 0},
        },
    }


def _bound_oracle(summary: dict, oracle: dict) -> dict:
    return {
        **oracle,
        "run_id": summary["run_id"],
        "input_sha256": summary["provenance"]["input_sha256"],
        "results_sha256": summary["provenance"]["results_sha256"],
    }


def _signoff_payload(summary: dict) -> dict:
    return {
        "schema": SIGNOFF_SCHEMA,
        "run_id": summary["run_id"],
        "input_sha256": summary["provenance"]["input_sha256"],
        "results_sha256": summary["provenance"]["results_sha256"],
        "profile_id": "GENERIC_TBDY2018_COEFFICIENT_V1",
        "engineer_name": "Alex Engineer",
        "license_id": "LIC-42000",
        "signed_at_utc": "2026-12-27T06:30:00Z",
        "approved_model_profile": True,
        "load_case_roles_approved": True,
        "spectral_demand_policy_accepted": True,
    }


class Faz17Stage4SignoffAndOracleGateTests(unittest.TestCase):
    def test_stage4_readiness_full_matrix_never_auto_releases(self) -> None:
        summary = _clean_summary()
        raw = _signoff_payload(summary)
        secret = "stage4-test-secret-key"
        signed = sign_engineer_signoff(raw, secret, key_id="eng-stage4-k1")
        oracle_ok = _bound_oracle(summary, {"status": "ORACLE_VERIFIED", "shear": {"matched_count": 8, "steel_mismatch_count": 0, "discrepancy_count": 0}, "axial": {"matched_count": 8, "discrepancy_count": 0}})
        oracle_steel = _bound_oracle(summary, {"status": "ORACLE_STEEL_MISMATCH", "shear": {"matched_count": 8, "steel_mismatch_count": 2, "discrepancy_count": 0}, "axial": {"matched_count": 8, "discrepancy_count": 0}})
        oracle_disc = _bound_oracle(summary, {"status": "ORACLE_DISCREPANCY_DOCUMENTED", "shear": {"matched_count": 8, "steel_mismatch_count": 0, "discrepancy_count": 1}, "axial": {"matched_count": 8, "discrepancy_count": 0}})

        # Missing oracle -> HOLD
        r_miss = evaluate_stage4_signoff_readiness(summary, oracle_reconciliation=None, signoff=signed, signing_secret=secret)
        self.assertEqual(r_miss["stage4_status"], STAGE4_NOT_READY)
        self.assertIn("ORACLE_NOT_CLOSED:HOLD_ORACLE_RECONCILIATION_MISSING", r_miss["blockers"])

        # Steel mismatch -> FAIL
        r_st = evaluate_stage4_signoff_readiness(summary, oracle_reconciliation=oracle_steel, signoff=signed, signing_secret=secret)
        self.assertEqual(r_st["stage4_status"], STAGE4_NOT_READY)
        self.assertIn("ORACLE_NOT_CLOSED:FAIL_ORACLE_STEEL_MISMATCH", r_st["blockers"])

        # Discrepancy -> FAIL
        r_disc = evaluate_stage4_signoff_readiness(summary, oracle_reconciliation=oracle_disc, signoff=signed, signing_secret=secret)
        self.assertEqual(r_disc["stage4_status"], STAGE4_NOT_READY)
        self.assertIn("ORACLE_NOT_CLOSED:FAIL_ORACLE_DISCREPANCY_OPEN", r_disc["blockers"])

        # Unsigned sign-off blocked when detached signature required
        r_unsig = evaluate_stage4_signoff_readiness(summary, oracle_reconciliation=oracle_ok, signoff=raw, signing_secret=secret, require_detached_signature=True)
        self.assertEqual(r_unsig["stage4_status"], STAGE4_NOT_READY)
        self.assertIn("DETACHED_SIGNATURE_NOT_VERIFIED", r_unsig["blockers"])

        # Held technical gate blocks even with verified oracle and valid detached signature
        held_sum = _clean_summary()
        held_sum["slabs_and_supports"]["held_support_count"] = 2
        r_held = evaluate_stage4_signoff_readiness(held_sum, oracle_reconciliation=oracle_ok, signoff=signed, signing_secret=secret)
        self.assertEqual(r_held["stage4_status"], STAGE4_NOT_READY)
        self.assertIn("TECHNICAL_GATES_NOT_CLEAR", r_held["blockers"])

        # All 3 clear -> STAGE4_SIGNED_CANDIDATE_NOT_AUTO_RELEASED, still NOT_PROVEN / NOT_READY
        r_ok = evaluate_stage4_signoff_readiness(summary, oracle_reconciliation=oracle_ok, signoff=signed, signing_secret=secret)
        self.assertEqual(r_ok["stage4_status"], STAGE4_SIGNED_CANDIDATE)
        self.assertTrue(r_ok["stage4_ready_for_external_release"])
        self.assertEqual(r_ok["blockers"], [])
        self.assertFalse(r_ok["software_self_certification"])
        self.assertEqual(r_ok["formal_compliance"], "NOT_PROVEN")
        self.assertEqual(r_ok["engineering_release"], "NOT_READY")

    def test_cli_init_sign_and_evaluate_stage4_workflow(self) -> None:
        summary = _clean_summary()
        oracle_disc = _bound_oracle(summary, {"status": "ORACLE_DISCREPANCY_DOCUMENTED", "matched_pairs": 4, "discrepancy_count": 1, "steel_mismatch_count": 0})
        oracle_ok = _bound_oracle(summary, {"status": "ORACLE_VERIFIED", "matched_pairs": 4, "discrepancy_count": 0, "steel_mismatch_count": 0})

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            sum_path = root / "summary.json"
            draft_path = root / "draft.json"
            ready_path = root / "ready.json"
            signed_path = root / "signed.json"
            or_disc_path = root / "oracle_disc.json"
            or_ok_path = root / "oracle_ok.json"
            sum_path.write_text(json.dumps(summary), encoding="utf-8")
            or_disc_path.write_text(json.dumps(oracle_disc), encoding="utf-8")
            or_ok_path.write_text(json.dumps(oracle_ok), encoding="utf-8")

            with redirect_stdout(io.StringIO()):
                rc_init = cli.main(["init-signoff", "--summary-json", str(sum_path), "--out-signoff", str(draft_path)])
            self.assertEqual(rc_init, 0)

            with patch.dict(os.environ, {"YENI_SIGNOFF_SECRET": "cli-secret-2026"}):
                # Blank draft rejected by sign-signoff
                with redirect_stdout(io.StringIO()):
                    rc_bad = cli.main(["sign-signoff", "--signoff", str(draft_path), "--out-signed", str(signed_path)])
                self.assertEqual(rc_bad, 2)

                # Populated sign-off signs cleanly
                filled = json.loads(draft_path.read_text(encoding="utf-8"))
                filled.update({
                    "engineer_name": "Alex Engineer",
                    "license_id": "LIC-42000",
                    "signed_at_utc": "2026-12-27T06:30:00Z",
                    "approved_model_profile": True,
                    "load_case_roles_approved": True,
                    "spectral_demand_policy_accepted": True,
                })
                ready_path.write_text(json.dumps(filled), encoding="utf-8")
                with redirect_stdout(io.StringIO()):
                    rc_sign = cli.main(["sign-signoff", "--signoff", str(ready_path), "--key-id", "k-cli-1", "--out-signed", str(signed_path)])
                self.assertEqual(rc_sign, 0)
                self.assertTrue(signed_path.is_file())

                # Open oracle discrepancy -> exit 3
                with redirect_stdout(io.StringIO()):
                    rc_disc = cli.main([
                        "evaluate-release-gate", "--summary-json", str(sum_path),
                        "--signoff", str(signed_path), "--oracle-json", str(or_disc_path),
                        "--secret-env", "YENI_SIGNOFF_SECRET",
                    ])
                self.assertEqual(rc_disc, 3)

                # Verified oracle + valid secret -> exit 0, still NOT_READY / NOT_PROVEN
                buf_ok = io.StringIO()
                with redirect_stdout(buf_ok):
                    rc_ok = cli.main([
                        "evaluate-release-gate", "--summary-json", str(sum_path),
                        "--signoff", str(signed_path), "--oracle-json", str(or_ok_path),
                        "--secret-env", "YENI_SIGNOFF_SECRET",
                    ])
                self.assertEqual(rc_ok, 0)
                out_ok = json.loads(buf_ok.getvalue())
                self.assertEqual(out_ok["stage4_status"], STAGE4_SIGNED_CANDIDATE)
                self.assertEqual(out_ok["formal_compliance"], "NOT_PROVEN")
                self.assertEqual(out_ok["engineering_release"], "NOT_READY")

            # Wrong secret -> exit 3
            with patch.dict(os.environ, {"YENI_SIGNOFF_SECRET": "wrong-secret"}):
                with redirect_stdout(io.StringIO()):
                    rc_wrong = cli.main([
                        "evaluate-release-gate", "--summary-json", str(sum_path),
                        "--signoff", str(signed_path), "--oracle-json", str(or_ok_path),
                        "--secret-env", "YENI_SIGNOFF_SECRET",
                    ])
                self.assertEqual(rc_wrong, 3)

    def test_closure_dashboard_includes_stage4_oracle_closure(self) -> None:
        summary = _clean_summary()
        dash_miss = build_closure_dashboard(summary)
        self.assertEqual(dash_miss["stage4_oracle_closure"]["status"], "HOLD_ORACLE_RECONCILIATION_MISSING")
        dash_ok = build_closure_dashboard(
            summary,
            oracle_reconciliation=_bound_oracle(summary, {"status": "ORACLE_VERIFIED", "matched_pairs": 10, "discrepancy_count": 0, "steel_mismatch_count": 0}),
        )
        self.assertTrue(dash_ok["stage4_oracle_closure"]["closed"])
        self.assertEqual(dash_ok["stage4_oracle_closure"]["status"], "ORACLE_VERIFIED")

    def test_audit_stage4_evidence_pack_requires_e4(self) -> None:
        e2_only = audit_stage4_evidence_pack([{"evidence_class": "E2"}, {"evidence_class": "E1"}])
        self.assertFalse(e2_only["has_independent_e4"])
        self.assertEqual(e2_only["status"], "HOLD_E4_INDEPENDENT_EVIDENCE_REQUIRED")
        self.assertEqual(e2_only["engineering_release"], "NOT_READY")

        e4_ok = {
            "evidence_class": "E4",
            "source": "independent-wall-oracle.xlsx",
            "run_id": "RUN-17000000000000000000000000000001",
            "input_sha256": "a" * 64,
            "results_sha256": "b" * 64,
        }
        with_e4 = audit_stage4_evidence_pack([{"evidence_class": "E2"}, e4_ok])
        self.assertTrue(with_e4["has_independent_e4"])
        self.assertEqual(with_e4["status"], "E4_INDEPENDENT_EVIDENCE_PRESENT_NOT_RELEASED")
        self.assertEqual(with_e4["formal_compliance"], "NOT_PROVEN")
        self.assertEqual(with_e4["engineering_release"], "NOT_READY")

        unbound_e4 = audit_stage4_evidence_pack([{"evidence_class": "E4"}])
        self.assertFalse(unbound_e4["has_independent_e4"])
        self.assertEqual(unbound_e4["status"], "HOLD_E4_INDEPENDENT_EVIDENCE_REQUIRED")

        bad = audit_stage4_evidence_pack([e4_ok, {"evidence_class": "UNKNOWN"}])
        self.assertEqual(bad["invalid_count"], 1)
        self.assertEqual(bad["status"], "HOLD_E4_INDEPENDENT_EVIDENCE_REQUIRED")

    def test_faz17_files_outside_g2_fingerprint_list(self) -> None:
        src = inspect.getsource(g2_contract.frame_implementation_sha256)
        for rel in ("engineering/release_gate.py", "cli.py"):
            self.assertNotIn(rel, src)


if __name__ == "__main__":
    unittest.main()
