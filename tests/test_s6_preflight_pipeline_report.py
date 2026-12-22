"""Tests for S6-Next: pre-flight audit gate in reconciliation, reports & audit-model CLI."""
from __future__ import annotations

from copy import deepcopy
import inspect
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from test_model_audit_gate import _valid_snapshot
from tbdy_next import cli
from tbdy_next.engineer_summary_report import build_engineer_summary, render_engineer_summary_html
from tbdy_next.engineering import g2_contract
from tbdy_next.engineering.analysis_setup import project_analysis_setup_reconciliation
from tbdy_next.engineering.model_audit_gate import audit_tbdy_model_preflight
from tbdy_next.reporting import build_printable_html, render_preflight_audit_html


def _minimal_report_with_preflight(preflight: dict | None) -> dict:
    report = {
        "run_id": "RUN-TEST-PREFLIGHT",
        "model": "TEST_MODEL.EDB",
        "captured_at_utc": "2026-12-22T00:00:00Z",
        "source_mode": "LIVE_ETABS",
        "modal_case": "Modal",
        "engineering_release": "NOT_READY",
        "formal_compliance": "NOT_PROVEN",
        "checks": [
            {"check_id": "MODAL", "status": "MEETS_NUMERICAL_CRITERION"},
            {"check_id": "G1", "status": "OK", "expected_count": 1, "evaluated_count": 1, "met_count": 1, "unmet_count": 0, "not_applicable_count": 0, "not_proven_count": 0},
            {"check_id": "G2", "status": "OK", "expected_count": 1, "evaluated_count": 1, "met_count": 1, "unmet_count": 0, "not_applicable_count": 0, "not_proven_count": 0},
            {"check_id": "G3", "status": "OK", "expected_count": 1, "evaluated_count": 1, "met_count": 1, "unmet_count": 0, "not_applicable_count": 0, "not_proven_count": 0},
            {"check_id": "G4", "status": "OK", "expected_count": 1, "evaluated_count": 1, "met_count": 1, "unmet_count": 0, "not_applicable_count": 0, "not_proven_count": 0},
        ],
        "source_tables": [],
        "modal_source_table": {"table_key": "Modal", "fields": [], "row_count": 0, "rows": []},
        "geometry_source_summary": {"element_counts": {}, "materials": [], "material_roster": []},
    }
    if preflight is not None:
        report["preflight_model_audit"] = preflight
    return report


class PreflightPipelineReconciliationTests(unittest.TestCase):
    def test_reconciliation_attaches_preflight_only_when_present(self):
        snap = _valid_snapshot("ETEX_TBDY2018_SINGLE_STAGE_V1")
        setup = {**snap["analysis_setup"], "blocker_codes": []}

        with_pf = project_analysis_setup_reconciliation(setup, snap)
        self.assertIn("preflight_model_audit", with_pf)
        self.assertEqual(with_pf["preflight_model_audit"]["gate_decision"], "QUALIFIED_FOR_CALCULATION")
        self.assertEqual(with_pf["preflight_model_audit"]["status_counts"], {"PASS": 7})

        snap_no_pf = deepcopy(snap)
        del snap_no_pf["preflight_inputs"]
        without_pf = project_analysis_setup_reconciliation(setup, snap_no_pf)
        self.assertNotIn("preflight_model_audit", without_pf)

    def test_invalid_model_profile_records_blocker_fail_closed(self):
        snap = _valid_snapshot("ETEX_TBDY2018_SINGLE_STAGE_V1")
        snap["model_profile"] = "NO_SUCH_PROFILE"
        setup = {**snap["analysis_setup"], "blocker_codes": []}
        out = project_analysis_setup_reconciliation(setup, snap)
        self.assertNotIn("preflight_model_audit", out)
        self.assertTrue(any("PREFLIGHT_MODEL_PROFILE_INVALID" in b for b in out["reconciled_blocker_codes"]))


class PreflightReportProjectionTests(unittest.TestCase):
    def test_standalone_and_printable_html_render_preflight_gate(self):
        audit = audit_tbdy_model_preflight(_valid_snapshot("ETEX_TBDY2018_SINGLE_STAGE_V1"))
        standalone = render_preflight_audit_html(audit, model_name="B-BLOK_E226_R1.EDB")
        self.assertIn("TBDY-2018 Pre-Flight Model Audit Gate", standalone)
        self.assertIn("QUALIFIED_FOR_CALCULATION", standalone)
        self.assertIn("B-BLOK_E226_R1.EDB", standalone)
        self.assertIn(audit["result_sha256"], standalone)

        summary = build_engineer_summary(_minimal_report_with_preflight(audit))
        self.assertEqual(summary["preflight_model_audit"]["gate_decision"], "QUALIFIED_FOR_CALCULATION")
        html = render_engineer_summary_html(summary)
        self.assertIn("Pre-Flight Audit Gate:", html)
        self.assertIn("ETEX_TBDY2018_SINGLE_STAGE_V1", html)

        summary_no_pf = build_engineer_summary(_minimal_report_with_preflight(None))
        self.assertNotIn("preflight_model_audit", summary_no_pf)


class AuditModelCliTests(unittest.TestCase):
    def test_cli_exit_codes_for_pass_hold_and_fail(self):
        with TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            for label, mutator, expected_rc in (
                ("pass", lambda s: None, 0),
                ("hold", lambda s: s["capture_metadata"].update(analysis_generation_proven=False), 2),
                ("fail", lambda s: s["preflight_inputs"]["modal_participation"].update(ux_cumulative=0.80), 3),
            ):
                snap = _valid_snapshot("ETEX_TBDY2018_SINGLE_STAGE_V1")
                mutator(snap)
                in_p = tdir / f"{label}.json"
                out_p = tdir / f"{label}.out.json"
                html_p = tdir / f"{label}.html"
                in_p.write_text(json.dumps(snap), encoding="utf-8")
                rc = cli.main([
                    "audit-model",
                    "--input", str(in_p),
                    "--profile", "ETEX_TBDY2018_SINGLE_STAGE_V1",
                    "--out", str(out_p),
                    "--html", str(html_p),
                ])
                self.assertEqual(rc, expected_rc, msg=label)
                self.assertTrue(out_p.is_file())
                self.assertTrue(html_p.is_file())
                self.assertIn("TBDY-2018 Pre-Flight Model Audit Gate", html_p.read_text(encoding="utf-8"))


class S6NextG2UnaffectedTests(unittest.TestCase):
    def test_s6_next_files_outside_g2_fingerprint_list(self):
        src = inspect.getsource(g2_contract.frame_implementation_sha256)
        for rel in (
            "engineering/analysis_setup.py",
            "reporting.py",
            "engineer_summary_report.py",
            "cli.py",
        ):
            self.assertNotIn(rel, src)


if __name__ == "__main__":
    unittest.main()
