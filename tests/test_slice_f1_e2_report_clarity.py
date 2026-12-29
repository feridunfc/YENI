"""Tests for Slice F1 + E2: Report Clarity, Language Separation, report.html Top Sync & Read-Only ETABS Version."""
from __future__ import annotations

import importlib.util
import inspect
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tbdy_next.engineer_summary_formal_report import build_formal_report_sections
from tbdy_next.engineer_summary_report import (
    build_engineer_summary,
    render_engineer_summary_html,
)
from tbdy_next.engineer_summary_superstructure import (
    build_seismic_and_modal,
    render_irregularities_html,
    render_wall_overturning_alpha_s_html,
)
from tbdy_next.engineering import g2_contract
from tbdy_next.engineering.project_basis import validate_and_seal_project_basis
from tbdy_next.preflight_capture import (
    _read_etabs_version,
    build_preflight_snapshot_from_tables,
)
from tbdy_next.reporting import build_printable_html

from test_docx_formal_report_projection import _build_synthetic_s8_template, _extract_all_docx_text
from test_engineer_summary_report import _synthetic_complete_report

HAS_DOCX = importlib.util.find_spec("docx") is not None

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


def _base_f1_report() -> dict:
    rep = _synthetic_complete_report()
    rep["model"] = "C:\\synthetic\\TEST_FRAME_WALL.EDB"
    rep["captured_at_utc"] = "2026-12-29T07:32:52Z"
    rep["modal_case"] = "Modal"
    rep["checks"] = [
        {"check_id": "modal_participation", "status": "MEETS_NUMERICAL_CRITERION"},
    ]
    rep["modal_source_table"] = {"row_count": 0, "fields": [], "rows": []}
    rep["geometry_source_summary"] = {
        "frame_types": {"Column": 10},
        "material_types": {"facts": {}},
        "tables": {},
    }
    rep["source_provenance"] = {
        "input_sha256": "a" * 64,
        "modal_receipt_sha256": "b" * 64,
        "geometry_receipt_sha256": "c" * 64,
    }
    rep["physical_story_scope"] = {
        "physical_story_count": 4,
        "stories": [
            {"story": "S1", "frames": 10, "areas": 4, "joints": 8},
            {"story": "S2", "frames": 10, "areas": 4, "joints": 8},
            {"story": "S3", "frames": 10, "areas": 4, "joints": 8},
            {"story": "S4", "frames": 10, "areas": 4, "joints": 8},
        ],
        "object_counts": {"Frame": 40, "Area": 16, "Joint": 32},
    }
    rep["seismic_project_profile"] = {
        "fields": {
            "DD": {"value": "DD-2", "origin": "PROJECT_INPUT"},
            "SiteClass": {"value": "ZC", "origin": "PROJECT_INPUT"},
            "Ss": {"value": 0.90, "origin": "PROJECT_INPUT"},
            "S1": {"value": 0.25, "origin": "PROJECT_INPUT"},
            "Fs": {"value": 1.20, "origin": "TBDY_TABLE_2_1"},
            "F1": {"value": 1.50, "origin": "TBDY_TABLE_2_2"},
            "SDS": {"value": 1.08, "origin": "COMPUTED"},
            "SD1": {"value": 0.375, "origin": "COMPUTED"},
            "TL": {"value": 6.0, "origin": "TBDY_2_3"},
            "BKS": {"value": 3, "origin": "PROJECT_INPUT"},
            "I": {"value": 1.0, "origin": "TBDY_TABLE_3_1"},
            "DTS": {"value": "1", "origin": "TBDY_TABLE_3_2"},
            "HN": {"value": 16.0, "origin": "GEOMETRY"},
            "BYS": {"value": 5, "origin": "TBDY_TABLE_3_3"},
            "Rx": {"value": 7.0, "origin": "PROJECT_INPUT"},
            "Ry": {"value": 7.0, "origin": "PROJECT_INPUT"},
            "Dx": {"value": 2.5, "origin": "PROJECT_INPUT"},
            "Dy": {"value": 2.5, "origin": "PROJECT_INPUT"},
            "DampRatio": {"value": 0.05, "origin": "TBDY_4"},
        },
        "review": {"status": "AWAITING_CONFIRMATION", "issues": []},
    }
    rep["preflight_model_audit"] = {
        "profile_id": "GENERIC_RC_SINGLE_STAGE_V1",
        "mode": "coefficient",
        "scope": "full_building",
        "gate_decision": "QUALIFIED_FOR_CALCULATION",
        "eligible_for_calculation": True,
        "status_counts": {"PASS": 7},
        "etabs_version": "ETABS 21.2.0",
        "checks": [
            {"id": "lock_units_generation", "status": "PASS", "details": {}},
            {"id": "load_patterns_and_cases", "status": "PASS", "details": {}},
            {"id": "combination_book", "status": "PASS", "details": {}},
            {"id": "cracked_section_modifiers", "status": "PASS", "details": {}},
            {"id": "modal_mass_participation", "status": "PASS", "details": {}},
            {
                "id": "spectrum_axis_and_scaling",
                "status": "PASS",
                "details": {"beta_x": 1.0, "beta_y": 1.0},
            },
            {
                "id": "mass_source_and_weight",
                "status": "PASS",
                "details": {"live_factor": 0.30},
            },
            {
                "id": "story_and_basement_topology",
                "status": "PASS",
                "details": {"story_count": 5, "base_story": "Base"},
            },
        ],
    }
    return rep


class SliceF1E2ReportClarityTests(unittest.TestCase):
    def test_e2_read_etabs_version_mock_com_and_snapshot_projection(self) -> None:
        class _SapTuple3:
            def GetVersion(self):
                return ("21.2.0", 21.2, 0)

        class _SapTuple2:
            def GetVersion(self):
                return ("22.0.1 ", 0)

        class _SapStr:
            def GetVersion(self):
                return "20.3.0"

        class _SapNonZeroRet:
            def GetVersion(self):
                return ("21.2.0", 21.2, 1)

        class _SapRaises:
            def GetVersion(self):
                raise RuntimeError("COM unavailable")

        class _SapMissing:
            pass

        self.assertEqual(_read_etabs_version(_SapTuple3()), "21.2.0")
        self.assertEqual(_read_etabs_version(_SapTuple2()), "22.0.1")
        self.assertEqual(_read_etabs_version(_SapStr()), "20.3.0")
        self.assertIsNone(_read_etabs_version(_SapNonZeroRet()))
        self.assertIsNone(_read_etabs_version(_SapRaises()))
        self.assertIsNone(_read_etabs_version(_SapMissing()))

        snap = build_preflight_snapshot_from_tables(
            load_patterns=["Dead", "Live"],
            load_cases=["Dead", "Live", "Modal"],
            stories_rows=[{"Story": "S1", "Height": 3.0}],
            tower_rows=[{"BSName": "Base"}],
            spectrum_def_rows=[],
            combo_rows=[],
            section_summary_rows=[],
            rect_section_rows=[],
            section_assignment_rows=[],
            column_connectivity_rows=[],
            beam_connectivity_rows=[],
            etabs_version="21.2.0",
        )
        self.assertEqual(snap["etabs_version"], "21.2.0")

        snap_empty = build_preflight_snapshot_from_tables(
            load_patterns=["Dead"],
            load_cases=["Dead"],
            stories_rows=[{"Story": "S1", "Height": 3.0}],
            tower_rows=[{"BSName": "Base"}],
            spectrum_def_rows=[],
            combo_rows=[],
            section_summary_rows=[],
            rect_section_rows=[],
            section_assignment_rows=[],
            column_connectivity_rows=[],
            beam_connectivity_rows=[],
            etabs_version=None,
        )
        self.assertNotIn("etabs_version", snap_empty)

        rep = _base_f1_report()
        summary = build_engineer_summary(rep)
        self.assertEqual(summary["formal_report_sections"]["cover_and_spectrum"]["etabs_version"], "ETABS 21.2.0")
        html_en = render_engineer_summary_html(summary, lang="en")
        html_tr = render_engineer_summary_html(summary, lang="tr")
        self.assertIn("ETABS Version", html_en)
        self.assertIn("ETABS 21.2.0", html_en)
        self.assertIn("ETABS Sürümü", html_tr)

        # Absent ETABS version shows "—" fail-closed in Cover HTML
        rep_no_ver = _base_f1_report()
        rep_no_ver["preflight_model_audit"].pop("etabs_version", None)
        sum_no_ver = build_engineer_summary(rep_no_ver)
        self.assertIsNone(sum_no_ver["formal_report_sections"]["cover_and_spectrum"]["etabs_version"])
        self.assertIn("<th>ETABS Version</th><td>—</td>", render_engineer_summary_html(sum_no_ver, lang="en"))

        if HAS_DOCX:
            import docx
            from tbdy_next.reporting_docx import render_docx_projection

            with TemporaryDirectory() as tmp:
                tpl = _build_synthetic_s8_template(Path(tmp) / "tpl.docx")
                out = Path(tmp) / "out.docx"
                render_docx_projection(summary, tpl, out)
                doc_text = _extract_all_docx_text(docx.Document(str(out)))
                self.assertIn("ETABS Sürümü", doc_text)
                self.assertIn("ETABS 21.2.0", doc_text)

    def test_n_live_and_occupancy_class_verified_vs_hold_when_absent(self) -> None:
        rep = _base_f1_report()
        # With sealed project_basis -> VERIFIED_PROJECT_BASIS
        sealed_pb = validate_and_seal_project_basis({
            "sds": 1.08,
            "sd1": 0.375,
            "soil_class": "ZC",
            "bks": 3,
            "occupancy_class": "school_public",
            "hn_m": 16.0,
            "rx": 7.0,
            "ry": 7.0,
            "dx": 2.5,
            "dy": 2.5,
            "lambda_drift": 0.45,
            "drift_limit_class": "0.008",
            "verified_by": "Lead Engineer",
        })
        rep["project_basis"] = sealed_pb
        summary = build_engineer_summary(rep)
        cov = summary["formal_report_sections"]["cover_and_spectrum"]
        self.assertEqual(cov["n_live"], 0.6)
        self.assertEqual(cov["occupancy_class"], "school_public")
        self.assertEqual(cov["n_live_status"], "VERIFIED_PROJECT_BASIS")

        smap = {p["key"]: p for p in summary["seismic_and_modal"]["seismic_params"]}
        self.assertIn("n", smap)
        self.assertEqual(smap["n"]["value"], 0.6)
        self.assertEqual(smap["n"]["origin"], "ENGINEER_VERIFIED_INPUT")

        html_en = render_engineer_summary_html(summary, lang="en")
        self.assertIn("Live-Load Participation (n / Occupancy)", html_en)
        self.assertIn("n=0.60 (school_public · VERIFIED_PROJECT_BASIS)", html_en)

        # Absent everywhere -> fail-closed HOLD_N_LIVE_UNDECLARED, never fabricated
        rep_missing = _base_f1_report()
        rep_missing["preflight_model_audit"]["checks"] = [
            {"id": "story_and_basement_topology", "status": "PASS", "details": {"story_count": 5, "base_story": "Base"}}
        ]
        sum_missing = build_engineer_summary(rep_missing)
        cov_missing = sum_missing["formal_report_sections"]["cover_and_spectrum"]
        self.assertIsNone(cov_missing["n_live"])
        self.assertEqual(cov_missing["n_live_status"], "HOLD_N_LIVE_UNDECLARED")
        self.assertNotIn("n", {p["key"] for p in sum_missing["seismic_and_modal"]["seismic_params"]})
        self.assertIn("HOLD_N_LIVE_UNDECLARED", render_engineer_summary_html(sum_missing, lang="en"))

        # From model mass_source_and_weight alone -> MODEL_MASS_SOURCE
        rep_ms = _base_f1_report()
        sm_ms = build_seismic_and_modal(rep_ms)
        self.assertEqual({p["key"]: p for p in sm_ms["seismic_params"]}["n"]["value"], 0.3)

    def test_istanbul_timestamp_and_physical_vs_etabs_story_count(self) -> None:
        rep = _base_f1_report()
        summary = build_engineer_summary(rep)
        # Raw ISO field preserved unchanged
        self.assertEqual(summary["captured_at_utc"], "2026-12-29T07:32:52Z")
        html_en = render_engineer_summary_html(summary, lang="en")
        html_tr = render_engineer_summary_html(summary, lang="tr")
        self.assertIn("2026-12-29 10:32:52 Europe/Istanbul (07:32:52 UTC)", html_en)
        self.assertIn("2026-12-29 10:32:52 Europe/Istanbul (07:32:52 UTC)", html_tr)
        self.assertIn("4 physical storeys (+ Base = 5 ETABS levels)", html_en)
        self.assertIn("4 fiziksel kat (+ Base = 5 ETABS katı)", html_tr)

    def test_beta_preflight_vs_v08_and_lambda_vs_g4_binding_disclosures(self) -> None:
        rep = _base_f1_report()
        # Pipeline V08 missing while preflight observed beta_x=1.0, beta_y=1.0
        rep["modal_base_shear_scaling"] = None
        # Project basis has lambda_drift verified, while G4 remains FAIL/HOLD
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
            "drift_limit_class": "0.008",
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
        formal = summary["formal_report_sections"]
        gates = {r["code"]: r for r in formal["executive_control_gates"]}

        c03 = gates["C03"]
        self.assertEqual(c03["status"], "HOLD_MISSING_INPUT")
        self.assertIn("Preflight observed beta_x=1, beta_y=1 (diagnostic read only)", c03["note"])
        self.assertIn("HOLD_MISSING_INPUT (binding)", c03["note"])

        triage_t2 = {it["code"]: it for it in formal["hold_triage"]["tier2_etabs_or_model"]}
        self.assertIn("ETABS-V07V08", triage_t2)
        self.assertIn("Preflight observed beta_x=1, beta_y=1", triage_t2["ETABS-V07V08"]["detail"])

        c05 = gates["C05"]
        self.assertIn("Project Basis lambda verified; G4 / TBDY 4.9 gate remains binding (NOT_PROVEN).", c05["note"])

    def test_language_separation_en_no_duzensizlik_yok_and_tr_preflight_titles(self) -> None:
        rep = _base_f1_report()
        rep["checks"] = [
            {"check_id": "a1_torsion_x", "category": "A1_SOURCE_CLASSIFICATION", "items": [{"story": "S1", "direction": "X", "source_case": "RSX", "eta_bi": "1.35", "limit": "1.2", "status": "A1_OBSERVED"}]},
        ]
        rep["vs06_b1_result"] = {
            "b1_numerical": {"eta_ci_min": 1.05, "active_physical_stories": 4, "computed_story_direction_pairs": 6, "expected_story_direction_pairs": 6}
        }
        rep["soft_story_b2"] = {"status": "WITHIN_LIMIT", "evaluated_count": 6, "expected_count": 6, "threshold_exceeded_comparisons": 0}
        summary = build_engineer_summary(rep)

        # JSON dict retains backward-compatible b1 status
        self.assertEqual(summary["irregularities"]["b1"]["status"], "DÜZENSİZLİK YOK (≥0.80)")

        en_html = render_engineer_summary_html(summary, lang="en")
        tr_html = render_engineer_summary_html(summary, lang="tr")
        bi_html = render_engineer_summary_html(summary, lang="bilingual")

        # lang="en" must not leak Turkish irregularity status/labels
        self.assertNotIn("DÜZENSİZLİK YOK", en_html)
        self.assertNotIn("A1 GÖZLENİYOR", en_html)
        self.assertIn("NO IRREGULARITY (≥0.80)", en_html)
        self.assertIn("A1 OBSERVED", en_html)

        # lang="tr" keeps Turkish labels & localizes preflight check titles
        self.assertIn("DÜZENSİZLİK YOK (≥0.80)", tr_html)
        self.assertIn("Model kilidi, birimler ve analiz üretimi", tr_html)
        self.assertIn("Etkin kesit rijitlik profili (Tablo 4.2)", tr_html)
        self.assertIn("Kat ve bodrum topolojisi", tr_html)

        # lang="en" preserves English preflight check titles verbatim
        self.assertIn("Model lock, units, and analysis generation", en_html)
        self.assertIn("Story and basement topology", en_html)

        # Wall overturning alpha_s helper handles lang="en" & lang="tr"
        alpha_data = {
            "rows": [["+0.00", "P1", "100.0", "200.0", "50.0", "80.0", "200.0", "40.0", "0.40–0.75 Karma"]],
            "bases": ["+0.00: Modal Taban Reaksiyonu (M_0)"],
        }
        alpha_en = "".join(render_wall_overturning_alpha_s_html(alpha_data, lang="en"))
        self.assertIn("0.40–0.75 Dual System", alpha_en)
        self.assertIn("Modal Base Reaction (M_0)", alpha_en)
        self.assertNotIn("0.40–0.75 Karma", alpha_en)

        # Direct render_irregularities_html handles lang="bilingual"
        irreg_bi = render_irregularities_html(summary["irregularities"], lang="bilingual")
        self.assertIn("DÜZENSİZLİK YOK (≥0.80) / NO IRREGULARITY (≥0.80)", irreg_bi)

        for rendered in (en_html, tr_html, bi_html):
            for bad in _MEDICAL_FORBIDDEN:
                self.assertNotIn(bad, rendered)

    def test_report_html_top_banner_and_project_basis_sync(self) -> None:
        base = _base_f1_report()
        rep = {
            "run_id": base["run_id"],
            "model": base["model"],
            "captured_at_utc": base["captured_at_utc"],
            "source_mode": "LIVE_ETABS",
            "modal_case": "Modal",
            "checks": base["checks"],
            "modal_source_table": base["modal_source_table"],
            "geometry_source_summary": base["geometry_source_summary"],
            "source_provenance": base["source_provenance"],
            "seismic_project_profile": base["seismic_project_profile"],
        }
        # Unsealed: keeps AWAITING_CONFIRMATION, shows top release banner
        unsealed_html = build_printable_html(rep)
        body_start = unsealed_html.index("<body>")
        top_slice = unsealed_html[body_start : body_start + 600]
        self.assertIn("Formal compliance:", top_slice)
        self.assertIn("NOT_PROVEN", top_slice)
        self.assertIn("Engineering release:", top_slice)
        self.assertIn("NOT_READY", top_slice)
        self.assertIn("AWAITING_CONFIRMATION", unsealed_html)
        self.assertNotIn('class="project-basis-bar"', unsealed_html)

        # Sealed project_basis: shows verified bar under top banner & ENGINEER_VERIFIED_INPUT in seismic table
        sealed_pb = validate_and_seal_project_basis({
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
            "has_rigid_basement": True,
            "bearing_limit_kpa": 250.0,
            "verified_by": "Lead Engineer",
        })
        rep["project_basis"] = sealed_pb
        sealed_html = build_printable_html(rep)
        self.assertIn('class="project-basis-bar"', sealed_html)
        self.assertIn("ENGINEER_VERIFIED_INPUT", sealed_html)
        self.assertIn("Lead Engineer", sealed_html)
        self.assertIn(sealed_pb["result_sha256"][:16], sealed_html)
        self.assertNotIn("AWAITING_CONFIRMATION", sealed_html)
        self.assertIn("FORMAL COMPLIANCE = NOT_PROVEN · ENGINEERING RELEASE = NOT_READY.", sealed_html)

    def test_g2_non_overlap(self) -> None:
        src = inspect.getsource(g2_contract.frame_implementation_sha256)
        for rel in (
            "preflight_capture.py",
            "reporting.py",
            "engineer_summary_formal_report.py",
            "engineer_summary_report.py",
            "engineer_summary_superstructure.py",
            "reporting_docx.py",
        ):
            self.assertNotIn(rel, src)


if __name__ == "__main__":
    unittest.main()
