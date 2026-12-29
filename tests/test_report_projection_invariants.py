"""Invariant checks between report.html and engineer_summary.html projections."""
from __future__ import annotations

import unittest
from pathlib import Path

from tbdy_next.engineer_summary_report import build_engineer_summary, render_engineer_summary_html
from tbdy_next.engineering.release_gate import evaluate_release_gate
from tbdy_next.reporting import build_complete_report, build_printable_html

from test_engineer_summary_report import RUN_ID, _synthetic_complete_report

ROOT = Path(__file__).resolve().parents[1]
SEALED_ROOT = ROOT / ".receipts" / "audit_bblok_model_ri_20261228b"
SEALED_RUN = "RUN-f5aadc7c2d6b4e999e1ef1cb6e2c4bed"

_MEDICAL = (
    "Biomarker",
    "Patient ID",
    "Hemoglobin",
    "Glucose",
    "Vitals",
    "ALT/AST",
    "Lipids",
    "CRP/ESR",
)


def _project_summary(report: dict) -> tuple[dict, str]:
    summary = build_engineer_summary(report)
    return summary, render_engineer_summary_html(summary)


def _project(report: dict) -> tuple[dict, str, str]:
    summary, summary_html = _project_summary(report)
    return summary, build_printable_html(report), summary_html


class ReportProjectionInvariantTests(unittest.TestCase):
    def test_synthetic_reports_share_identity_and_release_flags(self) -> None:
        report = _synthetic_complete_report()
        summary, summary_html = _project_summary(report)
        self.assertEqual(summary["run_id"], RUN_ID)
        self.assertIn(RUN_ID, summary_html)
        self.assertIn(summary["provenance"]["input_sha256"], summary_html)
        self.assertIn(summary["provenance"]["results_sha256"], summary_html)
        self.assertEqual(summary["engineering_release"], "NOT_READY")
        self.assertEqual(summary["formal_compliance"], "NOT_PROVEN")
        self.assertIn("NOT_READY", summary_html)
        self.assertIn("NOT_PROVEN", summary_html)
        for token in _MEDICAL:
            self.assertNotIn(token, summary_html)
        self.assertNotIn("Beam-Casc", summary_html)
        self.assertNotIn("PMM Mag.", summary_html)
        self.assertNotIn("2. Mertebe Büyütülmüş PMM", summary_html)

    def test_synthetic_column_and_gate_labels_do_not_equate_fail_count_with_pmm(self) -> None:
        report = _synthetic_complete_report()
        summary, summary_html = _project_summary(report)
        failed = summary["columns"]["failed_columns"]
        magnified = [
            row for row in failed
            if (row.get("magnified_pmm_utilization") or 0) > 1.0
        ]
        self.assertIn("Direct magnified PMM utilization &gt; 1.00", summary_html)
        self.assertIn("Column gate FAIL rows", summary_html)
        self.assertNotIn("2. Mertebe Büyütülmüş PMM (building_design)", summary_html)
        if failed:
            self.assertIn(str(len(failed)), summary_html)
        self.assertEqual(summary["columns"]["failed_columns_breakdown"]["pmm_exceeded"], len(magnified))

    @unittest.skipUnless((SEALED_ROOT / SEALED_RUN).is_dir(), "sealed B-BLOK run is not on this machine")
    def test_sealed_bblok_reports_match_payload_counts(self) -> None:
        report = build_complete_report(SEALED_ROOT, SEALED_RUN)
        summary, report_html, summary_html = _project(report)
        gate = evaluate_release_gate(summary)

        self.assertEqual(summary["run_id"], SEALED_RUN)
        self.assertEqual(report.get("run_id"), SEALED_RUN)
        self.assertEqual(summary["engineering_release"], "NOT_READY")
        self.assertEqual(summary["formal_compliance"], "NOT_PROVEN")
        self.assertEqual(gate["decision"], "NOT_READY")
        self.assertIn(summary["provenance"]["input_sha256"], report_html)
        self.assertIn(summary["provenance"]["input_sha256"], summary_html)
        self.assertIn(summary["provenance"]["results_sha256"], report_html)
        self.assertIn(summary["provenance"]["results_sha256"], summary_html)

        columns = summary["columns"]
        self.assertEqual(columns["status_counts"]["failed"], 254)
        self.assertEqual(columns["status_counts"]["hold"], 6)
        self.assertEqual(columns["failed_columns_breakdown"]["pmm_exceeded"], 5)
        self.assertEqual(columns["failed_columns_breakdown"]["cascaded_connected_beam"], 254)
        native = columns["native_etabs_pmm"]
        self.assertEqual(native["evaluated_column_count"], 260)
        self.assertEqual(native["evaluated_station_count"], 3270)
        self.assertEqual(native["exceedance_row_count"], 3)
        self.assertEqual(
            sorted(item["member_id"] for item in native["exceedance_members"]),
            ["123", "124", "125"],
        )
        self.assertIn("254 FAIL", summary_html)
        self.assertIn("6 HOLD", summary_html)
        self.assertIn("Direct magnified PMM utilization &gt; 1.00", summary_html)
        self.assertIn("Native ETABS PMM station-row exceedances: 3", report_html)
        self.assertIn("123, 124, 125", report_html)
        self.assertNotIn("2. Mertebe Büyütülmüş PMM", summary_html)

        drift_rows = summary["global_behavior"]["drifts_periods_diaphragm"]["drift_rows"]
        self.assertEqual(len(drift_rows), 16)
        self.assertEqual(summary["global_behavior"]["drift_summary"]["evaluated_count"], 16)
        self.assertEqual(summary["global_behavior"]["drift_summary"]["shown_row_count"], 16)
        self.assertIn("Drift rows shown in section 2.3", summary_html)
        self.assertIn("HOLD_MISSING_INPUT", summary_html)
        self.assertIn("SOURCE_SCENARIO_EFFECTIVE_DRIFT_RATIO_ABOVE_0_008:1", summary_html)
        self.assertIn("V08_BETA_MISSING", summary_html)
        self.assertNotIn("STORY_DRIFT_EXCEEDANCE:1", summary_html)
        self.assertIn("TBDY 4.9 compliance remains NOT_PROVEN", report_html)

        beams = summary["beams"]
        self.assertEqual(beams["beam_count"], 666)
        self.assertEqual(beams["non_qualified_total"], 493)
        self.assertEqual(
            beams["concurrent_longitudinal_exceedances"]
            + beams["concurrent_stirrup_exceedances"]
            + beams["combined_web_crushing_exceedances"],
            449,
        )
        self.assertEqual(beams["beam_engineering"]["rebar_and_shear"]["shear_exceedances"], 569)
        self.assertIn("Physical beams", summary_html)
        self.assertIn("Reinforced-concrete beams", summary_html)
        self.assertIn("Steel beams (PROVEN_NON_CONCRETE)", summary_html)
        self.assertIn("unit = concurrent ULS checks, not unique beams", summary_html)
        self.assertIn("unique non-qualified beams=493", summary_html)
        self.assertIn("selected-cage shear Ve/Vr&gt;1 beams=569", summary_html)
        self.assertIn("showing the first 60 of 493 non-qualified beams in sealed source order", summary_html)
        self.assertNotIn("BEAM_ULS_EXCEEDANCES:449", summary_html)

        scwb = summary["joints_and_scwb"]["scwb"]
        exclusive = scwb["exclusive_disposition_counts"]
        self.assertEqual(scwb["raw_entry_count"], 796)
        self.assertEqual(scwb["total"], 484)
        self.assertEqual(sum(exclusive.values()), 484)
        self.assertEqual(exclusive["EXEMPT"], 210)
        self.assertEqual(exclusive["CONDITIONAL_SATISFIED"], 269)
        self.assertEqual(exclusive["BELOW_1_0"], 1)
        self.assertEqual(exclusive["BLOCKED_DEPENDENCY"], 4)
        self.assertEqual(scwb["exempt_and_satisfied_count"], 206)
        self.assertIn("Raw column-end rows", summary_html)
        self.assertIn("EXEMPT=210", summary_html)
        self.assertIn("CONDITIONAL_SATISFIED=269", summary_html)

        cats = summary["joints_and_scwb"]["joint_shear"]["category_counts"]
        self.assertEqual(cats["proven_vkol"], 166)
        self.assertEqual(cats["screening_vkol_zero"], 542)
        self.assertEqual(cats["wall_coupled_hold"], 64)
        self.assertEqual(cats["unverified_face_offsets"], 12)
        self.assertEqual(
            cats["proven_vkol"] + cats["screening_vkol_zero"] + cats["wall_coupled_hold"] + cats["unverified_face_offsets"],
            784,
        )
        self.assertIn("12 offset uncertainty", summary_html)
        self.assertIn("PASS_PROFILE_CONFIGURED", summary_html)
        self.assertIn("PASS_PROFILE_CONFIGURED", report_html)
        self.assertIn("Overall stiffness compliance is not PASS", summary_html)
        self.assertIn("GAP-001", summary_html)
        self.assertIn("GAP-013", summary_html)
        self.assertIn("G1 PASS is not GAP closure", summary_html)
        for html in (report_html, summary_html):
            for token in _MEDICAL:
                self.assertNotIn(token, html)
