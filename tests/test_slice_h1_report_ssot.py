"""Tests for Slice H1: Report SSOT, 3 Grok P0s, Zero-Denominator Guards & Provenance.

Zero project literals, zero G2 edits, zero medical labels, reporting.py < 1,400 lines,
fail-closed formal_compliance=NOT_PROVEN & engineering_release=NOT_READY preserved.
"""
from __future__ import annotations

import inspect
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tbdy_next.engineer_summary_formal_report import build_formal_report_sections
from tbdy_next.engineer_summary_global import render_beta_and_shears_html
from tbdy_next.engineer_summary_report import (
    build_engineer_summary,
    render_engineer_summary_html,
)
from tbdy_next.engineer_summary_superstructure import (
    build_column_engineering,
    build_irregularities,
    build_joints_and_scwb,
    render_column_engineering_html,
    render_irregularities_html,
    render_joints_and_scwb_html,
)
from tbdy_next.engineering import g2_contract
from tbdy_next.engineering.preflight_diagnostics import build_diagnostic_panel
from tbdy_next.engineering.project_basis import validate_and_seal_project_basis
from tbdy_next.engineering.release_gate import evaluate_release_gate
from tbdy_next.report_projection_labels import (
    display_preflight_status,
    remap_diagnostic_panel_row,
)
from tbdy_next.reporting import build_complete_report, build_printable_html
from tbdy_next.web import make_handler

from test_engineer_summary_report import _synthetic_complete_report
from test_faz3_4_release_gate_and_signoff import _all_clear_summary
from test_quick_suite import fake_live_suite
from test_slice_f1_e2_report_clarity import _base_f1_report

ROOT = Path(__file__).resolve().parents[1]

_MEDICAL_FORBIDDEN = (
    "Biomarker",
    "Patient ID",
    "Hemoglobin",
    "Glucose",
    "Vitals",
    "ALT/AST",
    "Lipids",
    "CRP/ESR",
)


class SliceH1ReportSsotTests(unittest.TestCase):
    # ------------------------------------------------------------------
    # 1. Three Grok P0 fixes (non-G2)
    # ------------------------------------------------------------------
    def test_p0_1_cover_code_basis_never_hardcodes_dd2_when_undeclared_or_default(self) -> None:
        # Missing DD -> HOLD_DD_UNDECLARED -> TBDY 2018 (DD: HOLD, DGT) + TS 500
        rep_missing = _base_f1_report()
        rep_missing["seismic_project_profile"]["fields"].pop("DD", None)
        cov_missing = build_engineer_summary(rep_missing)["formal_report_sections"]["cover_and_spectrum"]
        self.assertEqual(cov_missing["earthquake_level"], "HOLD_DD_UNDECLARED")
        self.assertEqual(cov_missing["code_basis"], "TBDY 2018 (DD: HOLD, DGT) + TS 500")

        # PROJECT_DEFAULT DD -> unverified -> TBDY 2018 (DD: HOLD, DGT) + TS 500
        rep_def = _base_f1_report()
        rep_def["seismic_project_profile"]["fields"]["DD"] = {"value": "DD-2", "origin": "PROJECT_DEFAULT"}
        cov_def = build_engineer_summary(rep_def)["formal_report_sections"]["cover_and_spectrum"]
        self.assertEqual(cov_def["code_basis"], "TBDY 2018 (DD: HOLD, DGT) + TS 500")

        # Verified PROJECT_INPUT or ENGINEER_VERIFIED_INPUT -> shows verified DD
        rep_ok = _base_f1_report()
        rep_ok["seismic_project_profile"]["fields"].pop("DD", None)
        rep_ok["project_basis"] = validate_and_seal_project_basis({
            "dd_level": "DD-1",
            "sds": 1.08,
            "sd1": 0.375,
            "soil_class": "ZC",
            "bks": 3,
            "occupancy_class": "residential_office",
            "hn_m": 16.0,
            "rx": 7.0,
            "ry": 7.0,
            "dx": 2.5,
            "dy": 2.5,
            "lambda_drift": 0.45,
            "drift_limit_class": "0.008",
            "verified_by": "Lead Engineer",
        })
        cov_ok = build_engineer_summary(rep_ok)["formal_report_sections"]["cover_and_spectrum"]
        self.assertEqual(cov_ok["code_basis"], "TBDY 2018 (DD-1, DGT) + TS 500")

    def test_p0_2_c02_modal_mass_requires_actual_95_pct_and_surfaces_ratios(self) -> None:
        # 1. modal_modes > 0 with empty preflight details must NOT emit PASS
        rep_empty = _base_f1_report()
        rep_empty["modal_mass_table"] = {
            "headers": ["Mode", "UX", "UY", "SumUX", "SumUY"],
            "rows": [],
            "note": "10 modes",
        }
        rep_empty["seismic_and_modal"] = None
        summary_empty = build_engineer_summary(rep_empty)
        summary_empty["seismic_and_modal"]["modal"]["total_modes"] = 10
        gates_empty = {r["code"]: r for r in build_formal_report_sections(summary_empty)["executive_control_gates"]}
        self.assertNotEqual(gates_empty["C02"]["status"], "PASS")
        self.assertEqual(gates_empty["C02"]["status"], "HOLD_PARTIAL_AUDIT")
        self.assertIn("SumUX/SumUY missing", gates_empty["C02"]["note"])

        # 2. Participation < 0.95 emits EXCEEDANCE even if preflight status claims PASS
        rep_low = _base_f1_report()
        for c in rep_low["preflight_model_audit"]["checks"]:
            if c["id"] == "modal_mass_participation":
                c["details"] = {"ux_cumulative": 0.92, "uy_cumulative": 0.97}
        gates_low = {r["code"]: r for r in build_engineer_summary(rep_low)["formal_report_sections"]["executive_control_gates"]}
        self.assertEqual(gates_low["C02"]["status"], "EXCEEDANCE")
        self.assertEqual(gates_low["C02"]["exceedances"], 1)
        self.assertIn("SumUX=92.0%, SumUY=97.0%", gates_low["C02"]["note"])

        # 3. Two-stage modal participation surfaces both stages and fails if basement < 0.95
        rep_2s = _base_f1_report()
        for c in rep_2s["preflight_model_audit"]["checks"]:
            if c["id"] == "modal_mass_participation":
                c["status"] = "FAIL"
                c["reasons"] = ["TBDY_4_8_5_BASEMENT_MODAL_MASS_BELOW_95_PCT"]
                c["details"] = {
                    "upper": {"ux_cumulative": 0.962, "uy_cumulative": 0.971},
                    "basement": {"ux_cumulative": 0.895, "uy_cumulative": 0.960},
                }
        gates_2s = {r["code"]: r for r in build_engineer_summary(rep_2s)["formal_report_sections"]["executive_control_gates"]}
        self.assertEqual(gates_2s["C02"]["status"], "EXCEEDANCE")
        self.assertIn("upper: SumUX=96.2%, SumUY=97.1%", gates_2s["C02"]["note"])
        self.assertIn("basement: SumUX=89.5%, SumUY=96.0%", gates_2s["C02"]["note"])

        # 4. PASS only when preflight is PASS and both SumUX/SumUY >= 0.95
        rep_pass = _base_f1_report()
        for c in rep_pass["preflight_model_audit"]["checks"]:
            if c["id"] == "modal_mass_participation":
                c["details"] = {"ux_cumulative": 0.965, "uy_cumulative": 0.972}
        gates_pass = {r["code"]: r for r in build_engineer_summary(rep_pass)["formal_report_sections"]["executive_control_gates"]}
        self.assertEqual(gates_pass["C02"]["status"], "PASS")
        self.assertEqual(gates_pass["C02"]["exceedances"], 0)
        self.assertIn("SumUX=96.5%, SumUY=97.2%", gates_pass["C02"]["note"])

    def test_p0_3_foundation_continuation_fails_never_masked_in_breakdown_kpi_or_c07(self) -> None:
        rep = _synthetic_complete_report()
        rep["building_design"]["column_count"] = 39
        rep["building_design"]["column_status_counts"] = {"failed": 39}
        rep["building_design"]["columns"] = [
            {
                "member_id": str(100 + i),
                "label": f"C{i}",
                "story": "+0.00",
                "status": "failed",
                "failures": ["COLUMN_CONFINEMENT:FOUNDATION_DEPTH_BELOW_CONTINUATION"],
                "reason": "FOUNDATION_DEPTH_BELOW_CONTINUATION",
            }
            for i in range(39)
        ]
        summary = build_engineer_summary(rep)
        brk = summary["columns"]["failed_columns_breakdown"]
        self.assertEqual(brk["total"], 39)
        self.assertEqual(brk["foundation_continuation"], 39)

        gates = {r["code"]: r for r in summary["formal_report_sections"]["executive_control_gates"]}
        self.assertEqual(gates["C07"]["status"], "EXCEEDANCE")
        self.assertIn("39 fnd-cont", gates["C07"]["note"])

        en_html = render_engineer_summary_html(summary, lang="en")
        tr_html = render_engineer_summary_html(summary, lang="tr")
        self.assertIn("39 fnd-cont", en_html)
        self.assertIn("39 temel devamı", tr_html)
        self.assertIn("Foundation continuation among FAIL rows", en_html)

    # ------------------------------------------------------------------
    # 2. Cover <-> Body SSOT Contradictions
    # ------------------------------------------------------------------
    def test_c08_overlap_dedup_incomplete_denominator_and_coupling_role_none(self) -> None:
        rep = _synthetic_complete_report()
        rep["project_basis"] = validate_and_seal_project_basis({
            "sds": 1.08,
            "sd1": 0.375,
            "soil_class": "ZC",
            "bks": 3,
            "occupancy_class": "residential_office",
            "hn_m": 16.0,
            "rx": 7.0,
            "ry": 7.0,
            "dx": 2.5,
            "dy": 2.5,
            "lambda_drift": 0.45,
            "has_coupling_beams": False,
            "verified_by": "Lead Engineer",
        })
        # 6 beams: 3 ULS_QUALIFIED, 1 EXCEEDANCE_DETECTED, 1 SPECTRAL_BOUND_REVIEW_REQUIRED, 1 DEMAND_SCOPE_INCOMPLETE
        beams_list = [
            {"member_id": "1", "uls_status": "ULS_QUALIFIED"},
            {"member_id": "2", "uls_status": "ULS_QUALIFIED"},
            {"member_id": "3", "uls_status": "ULS_QUALIFIED"},
            {"member_id": "4", "uls_status": "EXCEEDANCE_DETECTED"},
            {"member_id": "5", "uls_status": "SPECTRAL_BOUND_REVIEW_REQUIRED"},
            {"member_id": "6", "uls_status": "DEMAND_SCOPE_INCOMPLETE"},
        ]
        rep["building_design"]["beam_count"] = 6
        rep["building_design"]["beam_independent_design"] = {
            "beam_count": 6,
            "qualified_beam_count": 3,
            "beams": beams_list,
        }
        # Beam "4" also exceeds SLS, plus beam "2" exceeds SLS -> unique exceeded = {"4", "2"} = 2
        rep["building_design"]["beam_serviceability"] = {
            "expected": 6,
            "evaluated_deflection": 6,
            "evaluated_crack": 6,
            "rows": [
                {"uid": "4", "deflection_status": "Exceeds limit", "crack_status": "Within limit"},
                {"uid": "2", "deflection_status": "Exceeds limit", "crack_status": "Within limit"},
            ],
        }
        # Coupling beams failed_count=15 MUST be ignored (0) when has_coupling_beams=False
        rep["building_design"]["coupling_beams"] = {
            "evaluated_count": 15,
            "satisfied_count": 0,
            "failed_count": 15,
            "blocked_count": 3,
            "outcome": "FAIL",
            "beams": [{"member_id": str(500 + i), "status": "FAIL"} for i in range(15)],
        }
        summary = build_engineer_summary(rep)
        gates = {r["code"]: r for r in summary["formal_report_sections"]["executive_control_gates"]}
        c08 = gates["C08"]
        self.assertEqual(c08["evaluated"], 5)
        self.assertEqual(c08["expected"], 6)
        self.assertEqual(c08["exceedances"], 2)  # unique {"4", "2"}, NOT 15 coupling fails!
        self.assertEqual(c08["held"], 1)  # 1 DEMAND_SCOPE_INCOMPLETE, NOT 3 blocked coupling
        self.assertIn("coupling beams: N/A (role=none)", c08["note"])
        self.assertIn("1 GAP-018 spectral-bound review [not physical exceedance]", c08["note"])
        self.assertIn("2 exceeded", c08["note"])

        html_en = render_engineer_summary_html(summary, lang="en")
        self.assertIn("Coupling beams: N/A (role=none)", html_en)

    def test_c04_and_section_3_1_a2_a3_sync(self) -> None:
        rep = _base_f1_report()
        rep["floor_opening_table"] = {"headers": ["Storey", "Status"], "rows": [["S1", "HOLD"]]}
        rep["floor_projection_table"] = {"headers": ["Storey", "Status"], "rows": [["S1", "HOLD"]]}
        rep["project_basis"] = validate_and_seal_project_basis({
            "sds": 1.08,
            "sd1": 0.375,
            "soil_class": "ZC",
            "bks": 3,
            "occupancy_class": "residential_office",
            "hn_m": 16.0,
            "rx": 7.0,
            "ry": 7.0,
            "dx": 2.5,
            "dy": 2.5,
            "lambda_drift": 0.45,
            "a2_a3_reviewed": True,
            "a2_present": False,
            "a3_present": True,
            "verified_by": "Lead Engineer",
        })
        summary = build_engineer_summary(rep)
        irr_html_en = render_irregularities_html(summary["irregularities"], lang="en")
        sec3_1 = irr_html_en.split("3.3")[0]
        self.assertNotIn("<td>HOLD</td>", sec3_1)
        self.assertIn("NO IRREGULARITY (engineer-reviewed)", sec3_1)
        self.assertIn("A3 OBSERVED (engineer-reviewed)", sec3_1)

        c04 = {r["code"]: r for r in summary["formal_report_sections"]["executive_control_gates"]}["C04"]
        self.assertEqual(c04["exceedances"], 1)  # A3 observed once (not double counted)
        self.assertEqual(c04["held"], 0)
        self.assertIn("A2/A3 engineer-reviewed", c04["note"])

    def test_c07_critical_table_never_shows_pmm_satisfied_true_on_mag_exceeded_and_8corner_policy(self) -> None:
        rep = _synthetic_complete_report()
        rep["column_candidate_schedule"]["rows"][0]["magnified_pmm_utilization"] = 1.32
        rep["column_candidate_schedule"]["rows"][0]["pmm_satisfied"] = True
        rep["column_candidate_schedule"]["rows"][0]["all_tbdy_checks_met"] = True
        # Add 6 columns in GAP-018 8-corner review while static/gravity PMM = 0
        rep["building_design"]["columns"] = [
            {"member_id": "217", "label": "C21", "story": "+0.00", "status": "conditional", "failures": []},
            {"member_id": "36", "label": "C1", "story": "+14.5", "status": "conditional", "failures": []},
        ]
        rep["building_design"]["column_status_counts"] = {"conditional": 2}
        rep["building_design"]["spectral_demand_policy"] = {
            "status": "SPECTRAL_BOUND_REVIEW_ITEMS_PRESENT",
            "total_bound_review_items": 6,
            "columns_pmm_envelope": {
                "expected": 2,
                "sufficient_bound_within_capacity": 0,
                "bound_review_required": 6,
                "numeric_unresolved": 0,
                "absent_or_held": 0,
                "review_members": [],
            },
        }
        summary = build_engineer_summary(rep)
        en_html = render_engineer_summary_html(summary, lang="en")
        self.assertIn("1st-order only (2nd-order EXCEEDED)", en_html)
        self.assertIn("False (2nd-order PMM EXCEEDED)", en_html)
        self.assertIn("6 seismic 8-corner &gt;1.0 (GAP-018 review)", en_html)
        self.assertIn("static/gravity PMM", en_html)

        c07 = {r["code"]: r for r in summary["formal_report_sections"]["executive_control_gates"]}["C07"]
        self.assertEqual(c07["status"], "WITHIN_EVALUATED_SCOPE")  # GAP-018 corner envelope is NOT physical gate FAIL
        self.assertIn("static/gravity PMM", c07["note"])
        self.assertIn("6 seismic 8-corner >1.0 (GAP-018 review, not gate FAIL)", c07["note"])

    def test_c05_drift_limit_class_verified_and_lambda_scaled_vs_g4_note(self) -> None:
        rep = _base_f1_report()
        rep["project_basis"] = validate_and_seal_project_basis({
            "sds": 1.08,
            "sd1": 0.375,
            "soil_class": "ZC",
            "bks": 3,
            "occupancy_class": "residential_office",
            "hn_m": 16.0,
            "rx": 7.0,
            "ry": 7.0,
            "dx": 2.5,
            "dy": 2.5,
            "lambda_drift": 0.45,
            "drift_limit_class": "0.016",
            "flexible_infill_certified": True,
            "verified_by": "Lead Engineer",
        })
        rep["story_drift"] = {
            "evaluated_story_case_direction_count": 2,
            "expected_story_case_direction_count": 2,
            "items": [
                {"story": "S1", "case": "RSX", "direction": "X", "height_m": 4.0, "etabs_story_drift_ratio": 0.0020},
                {"story": "S1", "case": "RSY", "direction": "Y", "height_m": 4.0, "etabs_story_drift_ratio": 0.0020},
            ],
        }
        summary = build_engineer_summary(rep)
        # Drop project_basis copy from summary to prove C05 reads drift_limit_class_verified from dpd!
        summary_no_pb = dict(summary)
        summary_no_pb.pop("project_basis", None)
        formal = build_formal_report_sections(summary_no_pb)
        self.assertEqual(formal["cover_and_spectrum"]["drift_limit_class"], "0.016")
        c05 = {r["code"]: r for r in formal["executive_control_gates"]}["C05"]
        self.assertEqual(c05["status"], "FAIL_G4_BINDING")
        self.assertIn("limit 0.016", c05["note"])
        self.assertIn("λ-scaled max=", c05["note"])
        self.assertIn("0 scaled exc", c05["note"])
        self.assertIn("unscaled (R/I)·Δ/h > 0.008", c05["note"])

    def test_b3_unproven_true_and_tbdy_4_8_4_1_clause(self) -> None:
        rep = _base_f1_report()
        rep["vertical_support_table"] = {
            "rows": [
                ["C1 / 1", "S1", "4.5", "10", "—", "Column 2", "—", "Direct column", "Continuous"],
                ["W1 / 2", "S1", "4.5", "11, 12", "3.0", "Wall 3", "Joint 11", "Supported wall junction", "OK"],
                ["W2 / 4", "S1", "4.5", "13, 14", "2.0", "Unverified", "—", "Receiver unverified", "Verify support"],
                ["C2 / 5", "S1", "4.5", "15", "—", "Unverified", "Beam 9", "Unresolved geometry", "Verify"],
            ],
            "note": "Physical support paths reviewed. Building B3 classification: NOT_PROVEN.",
        }
        summary = build_engineer_summary(rep)
        ge = summary["formal_report_sections"]["gamma_e_reconciliation"]
        self.assertIs(ge["flags"]["B3"], False)
        self.assertIs(ge["inventory_complete"], False)
        self.assertEqual(ge["required_gamma_e"], 0.90)

        # Proven discontinuity row flips B3 = True and inventory_complete = True
        rep_proven = _base_f1_report()
        rep_proven["vertical_support_table"] = {
            "rows": [
                ["C1 / 1", "S1", "4.5", "10", "—", "Column 2", "—", "Direct column", "Continuous"],
                ["C9 / 9", "S1", "4.5", "19", "—", "Beam 99", "—", "3.6.2.4(b) transfer beam", "Proven discontinuity"],
            ],
            "note": "Physical support paths reviewed.",
        }
        ge_proven = build_engineer_summary(rep_proven)["formal_report_sections"]["gamma_e_reconciliation"]
        self.assertIs(ge_proven["flags"]["B3"], True)
        self.assertIs(ge_proven["inventory_complete"], True)

        # Clause 4.8.4.1 across C03, global renderer, and preflight diagnostics
        c03 = {r["code"]: r for r in summary["formal_report_sections"]["executive_control_gates"]}["C03"]
        self.assertIn("4.8.4.1", c03["clause"])
        self.assertNotIn("4.8.3.1", c03["clause"])

        global_html = "".join(render_beta_and_shears_html({
            "modal_base_shear_scaling": {"directions": [{"axis": "X", "modal_case": "RSX", "static_case": "EX", "status": "WITHIN_LIMIT"}]}
        }, lang="en"))
        self.assertIn("4.8.4.1", global_html)
        self.assertNotIn("4.8.3.1", global_html)

        diag = build_diagnostic_panel([{"id": "spectrum_axis_and_scaling", "status": "HOLD", "reasons": ["BETA_SCALING_PENDING_V08"], "details": {}}])
        self.assertIn("4.8.4.1", diag[0]["remediation_hint"])
        self.assertNotIn("4.8.3.1", diag[0]["remediation_hint"])

    # ------------------------------------------------------------------
    # 3. Zero-Denominator 0/0 PASS Closure
    # ------------------------------------------------------------------
    def test_zero_denominator_executive_and_combination_book_closures(self) -> None:
        # 1. All positive statuses in executive_control_gates downgrade to HOLD_ZERO_DENOMINATOR on 0/0
        rep = _base_f1_report()
        rep["story_drift"] = {"evaluated_story_case_direction_count": 0, "expected_story_case_direction_count": 0, "items": []}
        rep["project_basis"] = validate_and_seal_project_basis({
            "sds": 1.08,
            "sd1": 0.375,
            "soil_class": "ZC",
            "bks": 3,
            "occupancy_class": "residential_office",
            "hn_m": 16.0,
            "rx": 7.0,
            "ry": 7.0,
            "dx": 2.5,
            "dy": 2.5,
            "lambda_drift": 0.45,
            "verified_by": "Lead Engineer",
        })
        gates = {r["code"]: r for r in build_engineer_summary(rep)["formal_report_sections"]["executive_control_gates"]}
        for row in gates.values():
            if row["evaluated"] == 0 or row["expected"] == 0:
                self.assertNotIn(row["status"], ("PASS", "OK", "WITHIN_LIMIT", "WITHIN_EVALUATED_SCOPE", "EVALUATED", "VERIFIED_FROM_AUDIT"))
        self.assertEqual(gates["C05"]["status"], "HOLD_ZERO_DENOMINATOR")

        # 2. Archived combination_book with status="PASS" and 0/0 seismic combos -> HOLD_ZERO_DENOMINATOR
        chk_zero = {
            "id": "combination_book",
            "status": "PASS",
            "details": {
                "coefficient_100_30_audit": {"evaluated_seismic_combos": 0, "exact_100_30_count": 0},
            },
        }
        panel_zero = build_diagnostic_panel([chk_zero])
        self.assertEqual(panel_zero[0]["status"], "HOLD_ZERO_DENOMINATOR")
        self.assertEqual(display_preflight_status("combination_book", "PASS", chk_zero["details"]), "HOLD_ZERO_DENOMINATOR")
        self.assertEqual(remap_diagnostic_panel_row({"check_id": "combination_book", "status": "PASS", "measured_value": "incomplete=0, 100/30=0/0"})["status"], "HOLD_ZERO_DENOMINATOR")

        s_zero = _all_clear_summary()
        s_zero["preflight_model_audit"]["checks"].append(chk_zero)
        g_zero = evaluate_release_gate(s_zero)
        self.assertIn("G1_PREFLIGHT_AUDIT", g_zero["held_gates"])

        # 3. Archived combination_book with status="PASS" and NO_ORTHOGONAL_SEISMIC_COMBOS -> FAIL
        chk_no_ortho = {
            "id": "combination_book",
            "status": "PASS",
            "details": {
                "coefficient_100_30_audit": {"status": "NO_ORTHOGONAL_SEISMIC_COMBOS", "evaluated_seismic_combos": 0, "exact_100_30_count": 0},
            },
        }
        panel_no_ortho = build_diagnostic_panel([chk_no_ortho])
        self.assertEqual(panel_no_ortho[0]["status"], "FAIL")
        self.assertEqual(display_preflight_status("combination_book", "PASS", chk_no_ortho["details"]), "FAIL")

        s_fail = _all_clear_summary()
        s_fail["preflight_model_audit"]["checks"].append(chk_no_ortho)
        g_fail = evaluate_release_gate(s_fail)
        self.assertIn("G1_PREFLIGHT_AUDIT", g_fail["failed_gates"])

        # 4. End-to-end summary HTML banner never shows PASS for 0/0 combination_book
        rep_banner = _base_f1_report()
        rep_banner["preflight_model_audit"]["checks"][2] = chk_zero
        html_banner = render_engineer_summary_html(build_engineer_summary(rep_banner), lang="en")
        self.assertIn("HOLD_ZERO_DENOMINATOR", html_banner)

    # ------------------------------------------------------------------
    # 4. SCWB & Column Shear Non-Seismic Governing Combo Disclosure
    # ------------------------------------------------------------------
    def test_scwb_and_column_shear_non_seismic_governing_combo_disclosure(self) -> None:
        rep = _base_f1_report()
        rep["column_axial"] = {
            "combination_plan": {
                "source": "ASSIGNED_DESIGN",
                "design_assignment": {
                    "groups": {
                        "ductile": ["SPEC_X_POS", "SPEC_Y_POS"],
                        "gravity": ["GRAV_ULT", "GRAV_TEMP_POS"],
                    }
                },
                "combinations": [
                    {"name": "GRAV_ULT", "force_semantics": "STATIC_SIGNED_VECTOR"},
                    {"name": "GRAV_TEMP_POS", "force_semantics": "STATIC_SIGNED_VECTOR"},
                    {"name": "SPEC_X_POS", "force_semantics": "SCALAR_COMPONENT_ENVELOPE"},
                    {"name": "SPEC_Y_POS", "force_semantics": "SCALAR_COMPONENT_ENVELOPE"},
                ],
            }
        }
        rep["r10_live"] = {
            "per_member": {
                "10": {
                    "confinement_regions": {"longitudinal": "16Φ16", "end_ties": "Φ10/90", "middle_ties": "Φ10/150", "lateral_leg_spacing_mm": 180.0, "lateral_leg_limit_mm": 250.0},
                    "column_transverse_and_shear": {
                        "engineer_capacity_shear_ve": {
                            "axes": {
                                "V2": {
                                    "cases": [{"combination": "GRAV_ULT", "utilization_ts500": 0.45, "vd_floor_kn": 50.0, "ve_scwb_scenario_kn": 180.0, "vr_ts500_min_kn": 400.0}]
                                }
                            },
                            "spectral_shear": {"d_reduction_applied": True, "axes": {}},
                        }
                    },
                }
            },
            "scwb_joints": [
                {
                    "joint_id": "201",
                    "column_ids": ["10", "11"],
                    "beam_ids": ["51", "52"],
                    "direction": "X",
                    "low_axial_exception": {
                        "exempt": False,
                        "status": "LOW_AXIAL_LIMIT_EXCEEDED",
                        "seismic_combinations": ["SPEC_X_POS", "SPEC_Y_POS"],
                    },
                    "engineer_selected_scwb": {
                        "cases": [
                            {"output_case": "GRAV_TEMP_POS", "rotation_sign": 1, "sum_mrc_reference_knm": 900.0, "sum_mrb_reference_knm": 600.0, "normalized_reference_ratio": 1.25, "reference_satisfied": True, "status": "CONDITIONAL_SATISFIED"},
                        ]
                    },
                    "seismic_axial_interval_check": {
                        "status": "SCWB_EQ_7_3_INTERVAL_SUFFICIENT",
                        "sufficient": True,
                        "minimum_ratio_lower": 1.18,
                        "governing_combination": "SPEC_X_POS",
                    },
                    "status": "SCWB_EQ_7_3_INTERVAL_SUFFICIENT",
                },
                {
                    "joint_id": "301",
                    "column_ids": ["11"],
                    "beam_ids": ["61"],
                    "direction": "X",
                    "low_axial_exception": {"exempt": False, "status": "NOT_A_TWO_COLUMN_JOINT"},
                    "engineer_selected_scwb": {
                        "cases": [
                            {"output_case": "GRAV_ULT", "rotation_sign": -1, "sum_mrc_reference_knm": 450.0, "sum_mrb_reference_knm": 300.0, "normalized_reference_ratio": 1.25, "reference_satisfied": True, "status": "CONDITIONAL_SATISFIED"},
                        ]
                    },
                    "status": "SCENARIO_SCWB_EVALUATED_NOT_PROVEN",
                },
            ],
        }
        summary = build_engineer_summary(rep)
        scwb = summary["joints_and_scwb"]["scwb"]
        self.assertTrue(scwb["non_seismic_governing_only"])
        self.assertEqual(scwb["single_column_joint_count"], 1)
        self.assertEqual(scwb["scwb_basis_status"], "HOLD_NON_SEISMIC_SCWB_BASIS")
        self.assertEqual(scwb["seismic_axial_interval_summary"]["sufficient_count"], 1)

        col_sh = summary["columns"]["column_engineering"]["shear_confinement"]
        self.assertTrue(col_sh["non_seismic_governing_only"])
        self.assertEqual(col_sh["spectral_shear_d_limited_count"], 1)

        c11 = {r["code"]: r for r in summary["formal_report_sections"]["executive_control_gates"]}["C11"]
        self.assertEqual(c11["status"], "HOLD_NON_SEISMIC_SCWB_BASIS")
        self.assertIn("HOLD_NON_SEISMIC_SCWB_BASIS", c11["note"])
        self.assertIn("seismic axial interval=1/1 sufficient", c11["note"])

        en_html = render_engineer_summary_html(summary, lang="en")
        self.assertIn("HOLD_NON_SEISMIC_SCWB_BASIS", en_html)
        self.assertIn("NOT_A_TWO_COLUMN_JOINT", en_html)
        self.assertIn("SCWB_EQ_7_3_INTERVAL_SUFFICIENT", en_html)
        self.assertIn("NON_SEISMIC_STATIC_SHEAR_BASIS", en_html)

    # ------------------------------------------------------------------
    # 5. Provenance: execution_mode, projection_generated_at_utc & .$et warning
    # ------------------------------------------------------------------
    def test_provenance_manifest_execution_mode_and_et_lock_warning(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Create a real run directory via web handler using fake_live_suite
            handler = make_handler(root, live_capture=lambda case: fake_live_suite(case))
            # Trigger a modal run via Reporting / Web or build via TestReportExport route
            from http.server import ThreadingHTTPServer
            from threading import Thread
            from urllib.request import Request, urlopen

            srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
            th = Thread(target=srv.serve_forever, daemon=True)
            th.start()
            try:
                req = Request(f"http://127.0.0.1:{srv.server_port}/api/live-suite?case=Modal", data=b"", method="POST")
                with urlopen(req, timeout=8) as res:
                    run_id = json.loads(res.read())["run_id"]
            finally:
                srv.shutdown()
                srv.server_close()
                th.join(timeout=4)

            # Without project_manifest.json -> execution_mode = ARCHIVED_REPLAY
            rep_arch = build_complete_report(root, run_id)
            self.assertEqual(rep_arch["source_mode"], "LIVE_ETABS")
            self.assertEqual(rep_arch["execution_mode"], "ARCHIVED_REPLAY")
            self.assertTrue(rep_arch["projection_generated_at_utc"].endswith("Z"))

            # With project_manifest.json -> execution_mode = OFFLINE_WHOLE_BUILDING
            run_dir = root / run_id
            (run_dir / "project_manifest.json").write_text(
                json.dumps({"mode": "OFFLINE_WHOLE_BUILDING", "projection_generated_at_utc": "2026-12-30T12:00:00Z"}),
                encoding="utf-8",
            )
            rep_off = build_complete_report(root, run_id)
            self.assertEqual(rep_off["source_mode"], "LIVE_ETABS")
            self.assertEqual(rep_off["execution_mode"], "OFFLINE_WHOLE_BUILDING")
            self.assertEqual(rep_off["projection_generated_at_utc"], "2026-12-30T12:00:00Z")

            # .$et warning across report.html, engineer_summary.json, and engineer_summary.html
            rep_et = dict(rep_off)
            rep_et["model"] = "SampleBuilding.$et"
            report_html = build_printable_html(rep_et)
            self.assertIn("MODEL_FILENAME_IS_ET_TEXT_LOCK_NOT_EDB", report_html)
            self.assertIn("OFFLINE_WHOLE_BUILDING", report_html)

            summary_et = build_engineer_summary(rep_et)
            self.assertEqual(summary_et["execution_mode"], "OFFLINE_WHOLE_BUILDING")
            self.assertEqual(summary_et["model_filename_warning"], "MODEL_FILENAME_IS_ET_TEXT_LOCK_NOT_EDB")
            summary_html = render_engineer_summary_html(summary_et, lang="en")
            self.assertIn("MODEL_FILENAME_IS_ET_TEXT_LOCK_NOT_EDB", summary_html)
            self.assertIn("OFFLINE_WHOLE_BUILDING", summary_html)

    def test_reporting_line_budget_zero_g2_overlap_and_zero_medical_labels(self) -> None:
        reporting_lines = len((ROOT / "src" / "tbdy_next" / "reporting.py").read_text(encoding="utf-8").splitlines())
        self.assertLess(reporting_lines, 1400)

        g2_src = inspect.getsource(g2_contract.frame_implementation_sha256)
        for rel in (
            "engineer_summary_formal_report.py",
            "engineer_summary_superstructure.py",
            "engineer_summary_report.py",
            "engineer_summary_global.py",
            "reporting.py",
            "preflight_diagnostics.py",
            "report_projection_labels.py",
            "release_gate.py",
        ):
            self.assertNotIn(rel, g2_src)

        rep = _base_f1_report()
        summary = build_engineer_summary(rep)
        for lang in ("en", "tr", "bilingual"):
            rendered = render_engineer_summary_html(summary, lang=lang)
            for bad in _MEDICAL_FORBIDDEN:
                self.assertNotIn(bad, rendered)


if __name__ == "__main__":
    unittest.main()
