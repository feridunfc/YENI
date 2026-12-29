"""Faz 3.4 tests: fail-closed release-gate evaluator, hash-bound sign-off, CLI & manifest integration."""
from __future__ import annotations

from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from tbdy_next import cli
from tbdy_next.engineering.release_gate import (
    DECISION_NOT_READY,
    DECISION_READY_FOR_SIGNOFF,
    DECISION_SIGNED_CANDIDATE,
    SIGNOFF_SCHEMA,
    evaluate_release_gate,
)


def _all_clear_summary() -> dict:
    return {
        "run_id": "RUN-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        "model": "C:/models/CleanBuilding.EDB",
        "engineering_release": "NOT_READY",
        "formal_compliance": "NOT_PROVEN",
        "provenance": {
            "input_sha256": "1" * 64,
            "results_sha256": "2" * 64,
        },
        "preflight_model_audit": {
            "profile_id": "ETEX_TBDY2018_SINGLE_STAGE_V2",
            "gate_decision": "QUALIFIED_FOR_CALCULATION",
            "checks": [
                {"check_id": "ANALYSIS_GENERATION", "status": "PASS"},
            ],
        },
        "physical_scope": {"story_count": 4, "stories": [], "object_counts": {}},
        "global_behavior": {
            "drift_summary": {"evaluated_count": 16},
            "drifts_periods_diaphragm": {
                "drift_rows": [{"direction": "X", "ratio_0008": 0.55}],
            },
            "storey_theta": {
                "rows": [["S1", "RSX/X", "1", "1", "1", "1", "0.012", "0.085"]],
            },
            "modal_base_shear_scaling": {
                "evaluated_directions": 2,
                "governing_gamma_e": "0.90",
                "beta_x": 1.0,
                "beta_y": 1.0,
                "status": "WITHIN_LIMIT",
            },
        },
        "columns": {
            "expected_count": 12,
            "status_counts": {"conditional": 12},
            "failed_columns": [],
            "column_engineering": {"axial": {"total": 12, "exceedances": 0}},
        },
        "joints_and_scwb": {
            "scwb": {"total": 10, "below_1_0_count": 0},
        },
        "beams": {
            "beam_count": 20,
            "qualified_beam_count": 20,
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


def _valid_signoff() -> dict:
    return {
        "schema": SIGNOFF_SCHEMA,
        "run_id": "RUN-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        "results_sha256": "2" * 64,
        "input_sha256": "1" * 64,
        "profile_id": "ETEX_TBDY2018_SINGLE_STAGE_V2",
        "engineer_name": "Ada Lovelace",
        "license_id": "TR-IMO-12345",
        "signed_at_utc": "2026-12-25T17:00:00Z",
        "approved_model_profile": True,
        "load_case_roles_approved": True,
    }


class ReleaseGateTests(unittest.TestCase):
    def test_empty_summary_fails_closed_never_pass(self):
        res = evaluate_release_gate({})
        self.assertEqual(res["decision"], DECISION_NOT_READY)
        self.assertFalse(res["technical_gates_clear"])
        self.assertEqual(res["passed_gates"], [])
        self.assertEqual(len(res["held_gates"]), 7)
        self.assertFalse(res["software_self_certification"])
        self.assertEqual(res["formal_compliance"], "NOT_PROVEN")
        self.assertEqual(res["engineering_release"], "NOT_READY")

    def test_all_clear_without_signoff_is_ready_for_signoff_and_with_signoff_is_signed_candidate(self):
        summary = _all_clear_summary()
        r_no_sig = evaluate_release_gate(summary)
        self.assertEqual(r_no_sig["decision"], DECISION_READY_FOR_SIGNOFF)
        self.assertTrue(r_no_sig["technical_gates_clear"])
        self.assertEqual(len(r_no_sig["passed_gates"]), 7)

        r_sig = evaluate_release_gate(summary, signoff=_valid_signoff())
        self.assertEqual(r_sig["decision"], DECISION_SIGNED_CANDIDATE)
        self.assertTrue(r_sig["signoff"]["valid"])
        self.assertIsNotNone(r_sig["signoff"]["signoff_sha256"])
        self.assertFalse(r_sig["software_self_certification"])
        self.assertEqual(r_sig["formal_compliance"], "NOT_PROVEN")
        self.assertEqual(r_sig["engineering_release"], "NOT_READY")

    def test_tampered_hashes_and_missing_approvals_rejected(self):
        summary = _all_clear_summary()
        for key, bad_val in (
            ("results_sha256", "9" * 64),
            ("input_sha256", "8" * 64),
            ("run_id", "RUN-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"),
        ):
            sig = _valid_signoff()
            sig[key] = bad_val
            res = evaluate_release_gate(summary, signoff=sig)
            self.assertEqual(res["decision"], DECISION_NOT_READY)
            self.assertIn("SIGNOFF_HASH_MISMATCH", res["signoff"]["reasons"])

        for key in ("engineer_name", "license_id"):
            sig = _valid_signoff()
            sig[key] = "   "
            res = evaluate_release_gate(summary, signoff=sig)
            self.assertEqual(res["decision"], DECISION_NOT_READY)
            self.assertFalse(res["signoff"]["valid"])

        for flag in ("approved_model_profile", "load_case_roles_approved"):
            sig = _valid_signoff()
            sig[flag] = False
            res = evaluate_release_gate(summary, signoff=sig)
            self.assertEqual(res["decision"], DECISION_NOT_READY)
            self.assertFalse(res["signoff"]["valid"])

    def test_signoff_cannot_override_technical_fail_or_hold(self):
        fail_sum = _all_clear_summary()
        fail_sum["columns"]["failed_columns"] = [{"member_id": "C1"}]
        r_fail = evaluate_release_gate(fail_sum, signoff=_valid_signoff())
        self.assertEqual(r_fail["decision"], DECISION_NOT_READY)
        self.assertIn("G5_COLUMNS_AND_SCWB", r_fail["failed_gates"])
        self.assertIn("SIGNOFF_CANNOT_OVERRIDE_TECHNICAL_FAILURE", r_fail["signoff"]["reasons"])

        hold_sum = _all_clear_summary()
        hold_sum["columns"]["status_counts"] = {"hold": 1}
        r_hold = evaluate_release_gate(hold_sum, signoff=_valid_signoff())
        self.assertEqual(r_hold["decision"], DECISION_NOT_READY)
        self.assertIn("G5_COLUMNS_AND_SCWB", r_hold["held_gates"])
        self.assertIn("SIGNOFF_CANNOT_OVERRIDE_UNRESOLVED_HOLD", r_hold["signoff"]["reasons"])

    def test_cli_evaluate_release_gate_exit_codes(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            s_path = root / "summary.json"
            sig_path = root / "signoff.json"
            s_path.write_text(json.dumps(_all_clear_summary()), encoding="utf-8")
            sig_path.write_text(json.dumps(_valid_signoff()), encoding="utf-8")

            # Without signoff -> exit 2 (READY_FOR_ENGINEER_SIGNOFF)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc_no = cli.main(["evaluate-release-gate", "--summary-json", str(s_path)])
            self.assertEqual(rc_no, 2)
            self.assertEqual(json.loads(buf.getvalue())["decision"], DECISION_READY_FOR_SIGNOFF)

            # With valid signoff -> exit 0 (SIGNED_ENGINEER_RELEASE_CANDIDATE)
            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                rc_ok = cli.main([
                    "evaluate-release-gate", "--summary-json", str(s_path), "--signoff", str(sig_path),
                ])
            self.assertEqual(rc_ok, 0)
            self.assertEqual(json.loads(buf2.getvalue())["decision"], DECISION_SIGNED_CANDIDATE)

            # Tampered signoff -> exit 3 (NOT_READY)
            bad_sig = deepcopy(_valid_signoff())
            bad_sig["results_sha256"] = "0" * 64
            bad_path = root / "bad_signoff.json"
            bad_path.write_text(json.dumps(bad_sig), encoding="utf-8")
            buf3 = io.StringIO()
            with redirect_stdout(buf3):
                rc_bad = cli.main([
                    "evaluate-release-gate", "--summary-json", str(s_path), "--signoff", str(bad_path),
                ])
            self.assertEqual(rc_bad, 3)
            self.assertEqual(json.loads(buf3.getvalue())["decision"], DECISION_NOT_READY)

    def test_run_project_manifest_includes_release_gate(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "input.source"
            src.write_text(json.dumps({"model_profile": "ETEX_TBDY2018_SINGLE_STAGE_V2"}), encoding="utf-8")
            out_dir = root / "receipts"
            run_id = "RUN-00000000000000000000000000000002"
            run_dir = out_dir / run_id
            run_dir.mkdir(parents=True, exist_ok=True)
            fake_prepared = mock.Mock(
                raw=b'{"model_profile":"ETEX_TBDY2018_SINGLE_STAGE_V2"}',
                payload={"model_profile": "ETEX_TBDY2018_SINGLE_STAGE_V2", "geometry_capture": {}},
            )
            fake_prepared.archive_parent = mock.Mock()

            class _FakeRunner:
                def run(self, payload, *, case, run, input_sha, suite):
                    return {"result": {"status": "OK"}}

            with (
                mock.patch("tbdy_next.project_runner.prepare_pipeline_source", return_value=fake_prepared),
                mock.patch("tbdy_next.project_runner._resolve_offline_preflight", return_value={"gate_decision": "QUALIFIED_FOR_CALCULATION", "status_counts": {"PASS": 7}}),
                mock.patch("tbdy_next.project_runner.EnginePipelineRunner", _FakeRunner),
                mock.patch("tbdy_next.reporting.build_complete_report", return_value={"run_id": run_id, "model": "S.EDB"}),
                mock.patch("tbdy_next.reporting.build_printable_html", return_value="<html></html>"),
                mock.patch("tbdy_next.project_runner.ReceiptRun") as mock_run_cls,
            ):
                mock_run_cls.return_value = mock.Mock(run_id=run_id, root=run_dir)
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = cli.main(["run-project", "--source", str(src), "--out", str(out_dir)])
            self.assertEqual(rc, 0)
            manifest = json.loads((run_dir / "project_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["engineering_release"], "NOT_READY")
            self.assertEqual(manifest["release_gate"]["decision"], DECISION_NOT_READY)
            self.assertFalse(manifest["release_gate"]["technical_gates_clear"])


if __name__ == "__main__":
    unittest.main()
