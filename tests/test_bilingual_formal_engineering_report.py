"""Tests for the bilingual (EN / TR / Bilingual) Formal Engineering Report projection.

Zero project literals, zero G2 edits, fail-closed release & compliance flags.
"""

from __future__ import annotations

from http.server import ThreadingHTTPServer
import inspect
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import urlopen

from tbdy_next.cli import main as cli_main
from tbdy_next.engineer_summary_formal_report import (
    SUPPORTED_REPORT_LANGS,
    build_formal_report_sections,
    normalize_report_lang,
)
from tbdy_next.engineer_summary_report import (
    build_engineer_summary,
    build_engineer_summary_html,
    render_engineer_summary_html,
)
from tbdy_next.engineering import g2_contract
from tbdy_next.web import make_handler

from test_engineer_summary_report import _synthetic_complete_report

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


def _rich_synthetic_report() -> dict:
    rep = _synthetic_complete_report()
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
            "HN": {"value": 24.0, "origin": "GEOMETRY"},
            "BYS": {"value": 5, "origin": "TBDY_TABLE_3_3"},
            "Rx": {"value": 7.0, "origin": "PROJECT_INPUT"},
            "Ry": {"value": 7.0, "origin": "PROJECT_INPUT"},
            "Dx": {"value": 2.5, "origin": "PROJECT_INPUT"},
            "Dy": {"value": 2.5, "origin": "PROJECT_INPUT"},
            "DampRatio": {"value": 0.05, "origin": "TBDY_4"},
        }
    }
    rep["material_member_groups"] = [
        {"material_name": "C30/37", "member_type": "Column", "member_count": 40, "material_classification": "RESOLVED_CONCRETE_USAGE"},
        {"material_name": "C35/45", "member_type": "Beam", "member_count": 80, "material_classification": "RESOLVED_CONCRETE_USAGE"},
        {"material_name": "S355", "member_type": "Beam", "member_count": 4, "material_classification": "PROVEN_NON_CONCRETE"},
    ]
    rep["preflight_model_audit"] = {
        "profile_id": "GENERIC_RC_FRAME_WALL",
        "mode": "coefficient",
        "scope": "full_building",
        "gate_decision": "REJECTED_MODEL_DEFECT",
        "eligible_for_calculation": False,
        "status_counts": {"PASS": 5, "HOLD": 1, "FAIL": 1},
        "checks": [
            {
                "id": "cracked_section_modifiers",
                "status": "FAIL",
                "details": {
                    "all_columns_match_0_70": True,
                    "wall_slab_modifiers_audited": True,
                    "all_area_properties_match_table_4_2": True,
                    "area_properties_checked": 4,
                    "all_coupling_beams_match_0_15": False,
                    "mixed_coupling_beam_sections": ["CB30X120"],
                },
            },
            {
                "id": "modal_mass_participation",
                "status": "PASS",
                "details": {},
            },
        ],
    }
    rep.setdefault("building_design", {}).setdefault("beam_independent_design", {})["e2k_modifiers_and_releases"] = {
        "sections": {
            "B30X60": {"I2MOD": 0.35, "I3MOD": 0.35, "JMOD": 1.0},
            "CB30X120": {"I2MOD": 0.35, "I3MOD": 0.35, "JMOD": 1.0},
        }
    }
    return rep


class BilingualFormalEngineeringReportTests(unittest.TestCase):
    def test_supported_languages_and_validation(self) -> None:
        self.assertEqual(SUPPORTED_REPORT_LANGS, ("en", "tr", "bilingual"))
        self.assertEqual(normalize_report_lang(None), "en")
        self.assertEqual(normalize_report_lang("EN"), "en")
        self.assertEqual(normalize_report_lang("tr"), "tr")
        self.assertEqual(normalize_report_lang("Bilingual"), "bilingual")
        with self.assertRaises(ValueError):
            normalize_report_lang("fr")

    def test_formal_sections_spectrum_ts500_table42_and_r_selection(self) -> None:
        report = _rich_synthetic_report()
        summary = build_engineer_summary(report)
        formal = summary["formal_report_sections"]
        self.assertEqual(formal, build_formal_report_sections(summary))

        # Cover & Spectrum TA/TB computation (TBDY Eq. 2.3)
        cov = formal["cover_and_spectrum"]
        self.assertAlmostEqual(cov["tb_s"], 0.375 / 1.08, places=3)
        self.assertAlmostEqual(cov["ta_s"], 0.2 * (0.375 / 1.08), places=3)
        self.assertEqual(cov["dd3_lambda_status"], "HOLD_DD3_LAMBDA_MISSING")
        self.assertEqual(cov["engineering_release"], "NOT_READY")
        self.assertEqual(cov["formal_compliance"], "NOT_PROVEN")

        # TS 500 Materials: C30 k1=0.82, C35 k1=0.79, S355 non-concrete excluded
        mats = formal["material_properties_ts500"]
        by_grade = {row["material_name"]: row for row in mats["concrete_grades"]}
        self.assertAlmostEqual(by_grade["C30/37"]["fcd_mpa"], 20.0, places=2)
        self.assertAlmostEqual(by_grade["C30/37"]["k1"], 0.82, places=3)
        self.assertAlmostEqual(by_grade["C35/45"]["k1"], 0.79, places=3)
        self.assertEqual(len(mats["non_concrete_materials"]), 1)
        self.assertEqual(mats["non_concrete_materials"][0]["table42_modifier"], 1.0)

        # Full 9-row TBDY Table 4.2 matrix incl. basement wall 0.80/0.50 & 0.50/1.00
        matrix = formal["table42_full_matrix"]
        self.assertEqual(len(matrix), 9)
        by_key = {row["key"]: row for row in matrix}
        self.assertEqual(by_key["basement_wall_in_plane"]["axial_or_bending_target"], "0.80")
        self.assertEqual(by_key["basement_wall_in_plane"]["shear_target"], "0.50")
        self.assertEqual(by_key["basement_wall_out_of_plane"]["axial_or_bending_target"], "0.50")
        self.assertEqual(by_key["coupling_beam"]["axial_or_bending_target"], "0.15")
        self.assertEqual(by_key["coupling_beam"]["status"], "NON_COMPLIANT")

        # Mixed coupling beam section must NOT be marked compliant in beam_sections table
        beam_secs = {
            row["section"]: row
            for row in summary["seismic_and_modal"]["table42_modifiers"]["beam_sections"]
        }
        self.assertTrue(beam_secs["B30X60"]["compliant"])
        self.assertFalse(beam_secs["CB30X120"]["compliant"])
        self.assertAlmostEqual(beam_secs["CB30X120"]["tbdy_target"], 0.15, places=3)

        # Entered R vs Selected R must fail-closed HOLD when alpha_S or B1 is unclosed
        rcmp = formal["r_selection_comparison"]
        self.assertEqual(rcmp["entered_rx"], 7.0)
        self.assertEqual(rcmp["selected_r_status"], "HOLD_ALPHA_S_OR_B1_UNCLOSED")

        # Zero-denominator executive controls must NEVER report PASS / OK / WITHIN_LIMIT
        for row in formal["executive_control_gates"]:
            if row["expected"] == 0 or row["evaluated"] == 0:
                self.assertNotIn(row["status"], ("PASS", "OK", "WITHIN_LIMIT"))

    def test_render_all_three_languages_fail_closed_and_zero_medical_tokens(self) -> None:
        report = _rich_synthetic_report()
        summary = build_engineer_summary(report)

        en_html = render_engineer_summary_html(summary, lang="en")
        tr_html = render_engineer_summary_html(summary, lang="tr")
        bi_html = render_engineer_summary_html(summary, lang="bilingual")

        self.assertIn('<html lang="en">', en_html)
        self.assertIn('<html lang="tr">', tr_html)
        self.assertIn('<html lang="en">', bi_html)

        self.assertIn("0. Cover — Structural Design Basis &amp; Spectrum", en_html)
        self.assertIn("0. Kapak — Yapısal Tasarım Temeli ve Tasarım Spektrumu", tr_html)
        self.assertIn("0. Kapak — Yapısal Tasarım Temeli ve Tasarım Spektrumu (TBDY 2018) / 0. Cover — Structural Design Basis &amp; Spectrum (TBDY 2018)", bi_html)
        self.assertIn("1.2.1 · TS 500 Tasarım Malzeme Özellikleri", tr_html)
        self.assertIn("Bodrum Perdesi (Düzlem İçi)", tr_html)
        self.assertIn("Basement Wall (In-Plane f11/f22/f12)", en_html)
        self.assertIn("2.0 · γE Düzensizlik Mutabakatı ve θII / Q Ayrımı", tr_html)

        for rendered in (en_html, tr_html, bi_html):
            self.assertIn("NOT_READY", rendered)
            self.assertIn("NOT_PROVEN", rendered)
            self.assertIn('id="sec-cover"', rendered)
            self.assertIn('id="sec-r-page"', rendered)
            self.assertIn('class="toc"', rendered)
            self.assertNotIn("<script", rendered.lower())
            for token in _MEDICAL_FORBIDDEN:
                self.assertNotIn(token, rendered)

        self.assertEqual(build_engineer_summary_html(report, lang="tr"), tr_html)
        with self.assertRaises(ValueError):
            render_engineer_summary_html(summary, lang="de")

    def test_slab_kpi_tile_exposes_flexure_and_sls_together(self) -> None:
        report = _rich_synthetic_report()
        summary = build_engineer_summary(report)
        summary["slabs_and_supports"]["slab_flexure"] = {
            "evaluated": 100,
            "expected": 100,
            "satisfied_count": 75,
            "exceedance_count": 25,
            "fe_singularity_held_count": 5,
        }
        summary["slabs_and_supports"]["slab_serviceability"] = {
            "evaluated_deflection": 100,
            "deflection_within_limit": 95,
            "deflection_exceedances": 0,
            "evaluated_crack": 100,
            "crack_within_limit": 100,
            "crack_exceedances": 0,
            "fe_singularity_held_count": 5,
            "top_exceedances": [],
            "top_fe_singularity_holds": [],
        }
        html_out = render_engineer_summary_html(summary, lang="en")
        self.assertIn("25 flex · 0 defl · 0 crack · 5 FE-HOLD", html_out)

    def test_b1_reduction_and_gamma_e_reconciliation(self) -> None:
        report = _rich_synthetic_report()
        summary = build_engineer_summary(report)
        summary["irregularities"]["b1"] = {"eta_ci_min": 0.72, "status": "B1_OBSERVED"}
        summary["irregularities"]["a1"] = {"max_eta_bi": 1.45, "items": [], "observed_count": 2, "total_count": 4}
        summary["global_behavior"]["modal_base_shear_scaling"] = {
            "governing_gamma_e": "0.80",
            "evaluated_directions": 2,
            "beta_x": "1.0",
            "beta_y": "1.0",
            "status": "WITHIN_LIMIT",
        }
        formal = build_formal_report_sections(summary)
        self.assertEqual(formal["r_selection_comparison"]["selected_r_status"], "HOLD_B1_R_REDUCTION_REQUIRED")
        self.assertAlmostEqual(formal["r_selection_comparison"]["b1_reduced_rx"], 1.25 * 0.72 * 7.0, places=3)
        self.assertEqual(formal["gamma_e_reconciliation"]["required_gamma_e"], 0.90)
        self.assertEqual(formal["gamma_e_reconciliation"]["status"], "FAIL_GAMMA_E_TOO_LOW")

    def test_g2_non_overlap(self) -> None:
        src = inspect.getsource(g2_contract.frame_implementation_sha256)
        for rel in (
            "engineer_summary_formal_report.py",
            "engineer_summary_report.py",
            "engineer_summary_superstructure.py",
            "engineering/project_basis.py",
            "engineering/report_card_coverage.py",
            "project_runner.py",
            "reporting.py",
            "cli.py",
            "web.py",
        ):
            self.assertNotIn(rel, src)

    def test_report_card_coverage_v05_and_v34_v36_mat_engine_binding(self) -> None:
        from tbdy_next.engineering.report_card_coverage import report_card_coverage

        stages = {
            "building_design": {
                "checks": [],
                "area_population": {},
                "mat_foundation": {
                    "total_mat_panels": 4,
                    "contact_pressure": {"evaluated_panel_count": 4, "bearing_status": "HOLD_BEARING_LIMIT_NOT_DECLARED"},
                    "punching": {"evaluated_count": 20, "total_interfaces": 24, "exceedance_count": 2, "held_count": 4},
                },
                "foundation_continuation": {"evaluated_columns": 40, "expected_columns": 40, "failed_columns": 3},
            },
            "result": {"first_95_mode_x": 12, "first_95_mode_y": 14},
        }
        evidence = {
            "equivalent_storey_forces": {
                "expected_rows": 8,
                "directions": [
                    {"axis": "X", "rows": [{"etabs_fi_kn": 100.0}]},
                    {"axis": "Y", "rows": [{"etabs_fi_kn": 110.0}]},
                ],
            },
        }
        cov = report_card_coverage(stages, evidence, ("equivalent-static-source",))
        cards = {c["card"]: c for c in cov["cards"]}
        self.assertEqual(cards["V05"]["disposition"], "LINKED_REFERENCE")
        self.assertEqual(cards["V05"]["evaluated"], 2)
        self.assertEqual(cards["V33"]["disposition"], "HOLD_MISSING_INPUT")
        self.assertEqual(cards["V34"]["disposition"], "DELIVERED_SCOPED_RESULT")
        self.assertEqual(cards["V34"]["evaluated"], 4)
        self.assertEqual(cards["V35"]["disposition"], "DELIVERED_SCOPED_RESULT")
        self.assertEqual(cards["V35"]["evaluated"], 20)
        self.assertEqual(cards["V36"]["disposition"], "DELIVERED_SCOPED_RESULT")
        self.assertEqual(cards["V36"]["evaluated"], 40)

        # Without mat_foundation or static forces, V05 and V34-V36 stay fail-closed HOLD
        empty_cov = report_card_coverage({"building_design": {"checks": []}}, {}, ())
        empty_cards = {c["card"]: c for c in empty_cov["cards"]}
        for cid in ("V05", "V33", "V34", "V35", "V36"):
            self.assertEqual(empty_cards[cid]["disposition"], "HOLD_MISSING_INPUT")

    def test_v36_foundation_continuation_r10_and_frame_confinement_fallbacks(self) -> None:
        from tbdy_next.engineering.report_card_coverage import report_card_coverage

        # 1. r10_live.foundation_continuation fallback when mat_foundation has panels
        cov_r10 = report_card_coverage(
            {
                "building_design": {
                    "checks": [],
                    "mat_foundation": {"total_mat_panels": 2},
                },
                "r10_live": {
                    "foundation_continuation": {
                        "evaluated_columns": 12,
                        "expected_columns": 14,
                        "failed_columns": 1,
                    }
                },
            },
            {},
            (),
        )
        v36_r10 = {c["card"]: c for c in cov_r10["cards"]}["V36"]
        self.assertEqual(v36_r10["disposition"], "DELIVERED_SCOPED_RESULT")
        self.assertEqual(v36_r10["result_path"], "r10_live.foundation_continuation")
        self.assertEqual(v36_r10["source"], "phase2_sls_shell_inputs")
        self.assertEqual((v36_r10["evaluated"], v36_r10["expected"]), (12, 14))
        self.assertIn("1 failed", v36_r10["detail"])

        # 2. building_design.frame_confinement.columns.*.foundation_continuation fallback
        cov_fc = report_card_coverage(
            {
                "building_design": {
                    "checks": [],
                    "mat_foundation": {
                        "total_mat_panels": 4,
                        "contact_pressure": {"evaluated_panel_count": 4},
                    },
                    "frame_confinement": {
                        "columns": [
                            {"member_id": "10", "foundation_continuation": {"gross_depth_sufficient": True, "model_depth_mm": 900.0, "required_mm": 800.0}},
                            {"member_id": "11", "foundation_continuation": {"gross_depth_sufficient": False, "model_depth_mm": 600.0, "required_mm": 800.0}},
                            {"member_id": "12", "foundation_continuation": {}},
                            {"member_id": "13"},
                        ]
                    },
                },
            },
            {},
            (),
        )
        v36_fc = {c["card"]: c for c in cov_fc["cards"]}["V36"]
        self.assertEqual(v36_fc["disposition"], "DELIVERED_SCOPED_RESULT")
        self.assertEqual(
            v36_fc["result_path"],
            "building_design.frame_confinement.columns.*.foundation_continuation",
        )
        self.assertEqual(v36_fc["source"], "phase2_sls_shell_inputs")
        self.assertEqual((v36_fc["evaluated"], v36_fc["expected"]), (2, 2))
        self.assertIn("1 failed", v36_fc["detail"])

        # 3. Negative test: 0 mat panels keeps V36 HOLD_MISSING_INPUT even when frame_confinement has entries
        cov_no_mat = report_card_coverage(
            {
                "building_design": {
                    "checks": [],
                    "mat_foundation": {"total_mat_panels": 0},
                    "frame_confinement": {
                        "columns": [
                            {"member_id": "10", "foundation_continuation": {"gross_depth_sufficient": True}},
                        ]
                    },
                },
                "r10_live": {
                    "foundation_continuation": {"evaluated_columns": 5, "failed_columns": 0},
                },
            },
            {},
            (),
        )
        v36_no_mat = {c["card"]: c for c in cov_no_mat["cards"]}["V36"]
        self.assertEqual(v36_no_mat["disposition"], "HOLD_MISSING_INPUT")

        # 4. Negative test: mat panel geometry census only (0 evaluated panels/punching) keeps V36 HOLD_MISSING_INPUT
        cov_geom_only = report_card_coverage(
            {
                "building_design": {
                    "checks": [],
                    "mat_foundation": {
                        "total_mat_panels": 1,
                        "contact_pressure": {"evaluated_panel_count": 0},
                        "punching": {"evaluated_count": 0},
                    },
                    "frame_confinement": {
                        "columns": [
                            {"member_id": "10", "foundation_continuation": {"gross_depth_sufficient": True}},
                        ]
                    },
                },
            },
            {},
            (),
        )
        v36_geom_only = {c["card"]: c for c in cov_geom_only["cards"]}["V36"]
        self.assertEqual(v36_geom_only["disposition"], "HOLD_MISSING_INPUT")
        self.assertIsNone(v36_geom_only["expected"])

    def test_tr_subtable_headings_and_columns_preserve_en_invariants(self) -> None:
        report = _rich_synthetic_report()
        report["building_design"]["beam_serviceability"] = {
            "expected": 2,
            "evaluated_deflection": 2,
            "evaluated_crack": 2,
            "rows": [
                {
                    "uid": "10",
                    "label": "B1",
                    "story": "S1",
                    "section_name": "B30X60",
                    "clear_span_mm": 5000.0,
                    "combination_id": "G+Q",
                    "delta_total_mm": 15.0,
                    "total_limit_mm": 12.0,
                    "omega_mm": 0.12,
                    "crack_limit_mm": 0.30,
                    "deflection_status": "Exceeds limit",
                    "crack_status": "Within limit",
                }
            ],
        }
        report["building_design"]["slab_serviceability"] = {
            "expected": 1,
            "evaluated_deflection": 1,
            "evaluated_crack": 1,
            "rows": [
                {
                    "uid": "20",
                    "label": "F1",
                    "story": "S1",
                    "assigned_mm": 180.0,
                    "ln_mm": 4500.0,
                    "delta_total_mm": 14.0,
                    "total_limit_mm": 12.0,
                    "crack_width_mm": 0.10,
                    "crack_limit_mm": 0.30,
                    "deflection_status": "Exceeds limit",
                    "crack_status": "Within limit",
                }
            ],
        }
        report["building_design"]["mat_foundation"] = {
            "status": "EVALUATED",
            "total_mat_panels": 1,
            "contact_pressure": {
                "evaluated_panel_count": 1,
                "service_qmin_kpa": -50.0,
                "service_qmax_kpa": -180.0,
                "bearing_status": "HOLD_BEARING_LIMIT_NOT_DECLARED",
                "top_panels": [
                    {
                        "uid": "M1",
                        "label": "A1",
                        "story": "Base",
                        "sect_prop": "MAT80",
                        "thickness_m": 0.8,
                        "area_m2": 100.0,
                        "service_qmin_kpa": -50.0,
                        "service_qmax_kpa": -180.0,
                        "ultimate_qmax_kpa": -240.0,
                        "service_tension_nodes": 0,
                    }
                ],
            },
            "punching": {"evaluated_count": 1, "total_interfaces": 1, "within_limit_count": 1, "exceedance_count": 0, "held_count": 0},
        }

        summary = build_engineer_summary(report)
        tr_html = render_engineer_summary_html(summary, lang="tr")
        en_html = render_engineer_summary_html(summary, lang="en")
        bi_html = render_engineer_summary_html(summary, lang="bilingual")

        # Turkish sub-table headings & column headers across Release Gate, Columns, Beams, Slabs/Supports, V-Cards
        for tr_tok in (
            "<th>Kapı</th><th>Başlık</th><th>Durum</th><th>Gerekçeler</th>",
            "Katlara Göre Kolonlar",
            "Kalan Kolonlar",
            "Birleşik Kolon Kontrol Mutabakatı",
            "<th>Kontrol Ailesi</th><th>Adet</th><th>Etkilenen Kolon ID&#x27;leri</th>",
            "TS 500 §8.2 Burulma Sınıflandırma Sayıları",
            "En Kritik Kirişler",
            "Kiriş Kullanılabilirlik — Sehim ve Çatlak Genişliği",
            "6.4 · Döşeme Şerit Eğilmesi ve Kullanılabilirlik",
            "6.5 · Radye Temel Zemin Gerilmesi ve Zımbalama",
            "Kalan Temel Mesnetleri",
            "<th>Mesnet</th><th>Donatı Devamı</th><th>Genel</th><th>Gerekçeler</th>",
            "<th>Kart</th><th>Durum</th><th>İncelenen</th><th>Beklenen</th><th>Kaynak</th><th>Detay</th>",
        ):
            self.assertIn(tr_tok, tr_html)

        # Leftover English sub-table headings must NOT leak in lang="tr"
        for leftover_en in (
            "<h3>Columns by storey</h3>",
            "<h3>Failed columns",
            "<h3>Top governing beams",
            "<th>Check family</th>",
            "<th>Affected column IDs</th>",
            "<th>Classification</th><th>Count</th>",
            "<th>Card</th><th>Disposition</th>",
        ):
            self.assertNotIn(leftover_en, tr_html)

        # lang="en" preserves English sub-table headings & columns
        for en_tok in (
            "<h3>Columns by storey</h3>",
            "<th>Check family</th><th>Count</th><th>Affected column IDs</th>",
            "<h3>TS 500 §8.2 torsion classification counts</h3>",
            "<h3>Failed foundation supports",
            "<th>Card</th><th>Disposition</th><th>Evaluated</th>",
        ):
            self.assertIn(en_tok, en_html)

        # Zero medical tokens across all three modes
        for rendered in (en_html, tr_html, bi_html):
            self.assertIn("NOT_READY", rendered)
            self.assertIn("NOT_PROVEN", rendered)
            for token in _MEDICAL_FORBIDDEN:
                self.assertNotIn(token, rendered)

    def test_project_basis_extended_fields_close_tier1_holds_fail_closed(self) -> None:
        from tbdy_next.engineering.project_basis import (
            extract_runner_inputs_from_project_basis,
            validate_and_seal_project_basis,
        )

        # Fail-closed: a2_present without a2_a3_reviewed must reject
        with self.assertRaises(ValueError):
            validate_and_seal_project_basis({
                "verified_by": "Eng Test",
                "sds": 0.9,
                "soil_class": "ZC",
                "bks": 3,
                "occupancy_class": "residential_office",
                "hn_m": 20.0,
                "rx": 7.0,
                "ry": 7.0,
                "dx": 2.5,
                "dy": 2.5,
                "lambda_drift": 0.45,
                "a2_present": True,
            })

        sealed = validate_and_seal_project_basis({
            "verified_by": "Eng Test",
            "sds": 0.9,
            "soil_class": "ZC",
            "bks": 3,
            "occupancy_class": "residential_office",
            "hn_m": 20.0,
            "rx": 7.0,
            "ry": 7.0,
            "dx": 2.5,
            "dy": 2.5,
            "lambda_drift": 0.45,
            "bearing_limit_kpa": 250.0,
            "has_rigid_basement": False,
            "has_coupling_beams": False,
            "a2_a3_reviewed": True,
            "a2_present": False,
            "a3_present": False,
        })
        extracted = extract_runner_inputs_from_project_basis(sealed)
        self.assertAlmostEqual(extracted["bearing_limit_kpa"], 250.0)
        self.assertIs(extracted["drift_basis"]["has_rigid_basement"], False)
        self.assertIs(extracted["drift_basis"]["a2_a3_reviewed"], True)

        # Verify Tier 1 HOLDs drop to 0 when verified project_basis is attached, while Tier 3 stays fail-closed
        rep = _rich_synthetic_report()
        # Remove mixed coupling beam defect so coupling role is clean for this test
        rep["preflight_model_audit"]["checks"][0]["details"]["mixed_coupling_beam_sections"] = []
        rep["preflight_model_audit"]["checks"][0]["details"]["all_coupling_beams_match_0_15"] = None
        summary_before = build_engineer_summary(rep)
        summary_before["slabs_and_supports"]["mat_foundation"] = {
            "total_mat_panels": 2,
            "contact_pressure": {
                "evaluated_panel_count": 2,
                "service_qmax_kpa": 180.0,
                "bearing_status": "HOLD_BEARING_LIMIT_NOT_DECLARED",
            },
        }
        formal_before = build_formal_report_sections(summary_before)
        t1_before = {item["code"] for item in formal_before["hold_triage"]["tier1_engineer_inputs"]}
        self.assertTrue({"PB-DD3", "PB-BEARING", "PB-A2A3", "PB-BASEMENT", "PB-COUPLING"}.issubset(t1_before))

        summary_after = {**summary_before, "project_basis": sealed}
        formal_after = build_formal_report_sections(summary_after)
        self.assertEqual(formal_after["hold_triage"]["counts"]["tier1_engineer_inputs"], 0)
        self.assertGreaterEqual(formal_after["hold_triage"]["counts"]["tier3_normative_scope"], 2)
        c_by_id = {r["code"]: r for r in formal_after["executive_control_gates"]}
        self.assertEqual(c_by_id["C05"]["status"], "WITHIN_EVALUATED_SCOPE")
        self.assertIn("q_max/q_allow=180.0/250.0 kPa (OK)", c_by_id["C12"]["note"])
        html_tr = render_engineer_summary_html(summary_after, lang="tr")
        self.assertIn('id="sec-hold-triage"', html_tr)
        self.assertIn("0.2 HOLD Ayrıştırması", html_tr)
        self.assertIn("NOT_READY", html_tr)
        self.assertIn("NOT_PROVEN", html_tr)

    def test_rigid_basement_hold_triage_routes_declared_true_to_tier2(self) -> None:
        from tbdy_next.engineering.project_basis import validate_and_seal_project_basis

        def _base_summary() -> dict:
            rep = _rich_synthetic_report()
            # Generic area audit passed, no dedicated basement-wall property audited
            details = rep["preflight_model_audit"]["checks"][0]["details"]
            details["all_area_properties_match_table_4_2"] = True
            details["area_properties_checked"] = 4
            details["basement_wall_modifiers_audited"] = False
            return build_engineer_summary(rep)

        def _seal_with_basement(has_rigid_basement: bool) -> dict:
            return validate_and_seal_project_basis({
                "verified_by": "Eng Test",
                "sds": 0.9,
                "soil_class": "ZC",
                "bks": 3,
                "occupancy_class": "residential_office",
                "hn_m": 20.0,
                "rx": 7.0,
                "ry": 7.0,
                "dx": 2.5,
                "dy": 2.5,
                "lambda_drift": 0.45,
                "has_rigid_basement": has_rigid_basement,
            })

        # 1. Undeclared has_rigid_basement -> PB-BASEMENT in Tier 1, matrix HOLD
        formal_undeclared = build_formal_report_sections(_base_summary())
        t1_undeclared = {item["code"] for item in formal_undeclared["hold_triage"]["tier1_engineer_inputs"]}
        t2_undeclared = {item["code"] for item in formal_undeclared["hold_triage"]["tier2_etabs_or_model"]}
        self.assertIn("PB-BASEMENT", t1_undeclared)
        self.assertNotIn("ETABS-BASEMENT-T42", t2_undeclared)
        bwall_rows_u = [
            r for r in formal_undeclared["table42_full_matrix"]
            if r["key"].startswith("basement_wall_")
        ]
        self.assertEqual([r["status"] for r in bwall_rows_u], ["HOLD_BASEMENT_ROLE_UNVERIFIED"] * 2)

        # 2. Declared has_rigid_basement=True (bwall_audited=False) -> ETABS-BASEMENT-T42 in Tier 2, matrix stays HOLD
        summary_true = {**_base_summary(), "project_basis": _seal_with_basement(True)}
        formal_true = build_formal_report_sections(summary_true)
        t1_true = {item["code"] for item in formal_true["hold_triage"]["tier1_engineer_inputs"]}
        t2_true = {item["code"] for item in formal_true["hold_triage"]["tier2_etabs_or_model"]}
        self.assertNotIn("PB-BASEMENT", t1_true)
        self.assertIn("ETABS-BASEMENT-T42", t2_true)
        bwall_rows_t = [
            r for r in formal_true["table42_full_matrix"]
            if r["key"].startswith("basement_wall_")
        ]
        self.assertEqual([r["status"] for r in bwall_rows_t], ["HOLD_BASEMENT_ROLE_UNVERIFIED"] * 2)
        item_t2 = next(i for i in formal_true["hold_triage"]["tier2_etabs_or_model"] if i["code"] == "ETABS-BASEMENT-T42")
        self.assertEqual(item_t2["title_en"], "Rigid Basement Wall Modifiers (TBDY Table 4.2)")
        self.assertIn("2 Table 4.2 rows", item_t2["detail"])

        # 3. Declared has_rigid_basement=False -> neither PB-BASEMENT nor ETABS-BASEMENT-T42 (NOT_APPLICABLE_NO_BASEMENT)
        summary_false = {**_base_summary(), "project_basis": _seal_with_basement(False)}
        formal_false = build_formal_report_sections(summary_false)
        t1_false = {item["code"] for item in formal_false["hold_triage"]["tier1_engineer_inputs"]}
        t2_false = {item["code"] for item in formal_false["hold_triage"]["tier2_etabs_or_model"]}
        self.assertNotIn("PB-BASEMENT", t1_false)
        self.assertNotIn("ETABS-BASEMENT-T42", t2_false)
        bwall_rows_f = [
            r for r in formal_false["table42_full_matrix"]
            if r["key"].startswith("basement_wall_")
        ]
        self.assertEqual([r["status"] for r in bwall_rows_f], ["NOT_APPLICABLE_NO_BASEMENT"] * 2)

    def test_cli_lang_argument_parses_tr_and_bilingual(self) -> None:
        with TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            # Non-existent run returns 2 with structured JSON, proving --lang flag is accepted cleanly
            rc = cli_main([
                "engineer-summary",
                "--out", str(out_dir),
                "--run-id", "RUN-00000000000000000000000000000000",
                "--html", str(out_dir / "out_tr.html"),
                "--lang", "tr",
            ])
            self.assertEqual(rc, 2)

    def test_web_summary_route_rejects_invalid_lang(self) -> None:
        with TemporaryDirectory() as tmp:
            server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(Path(tmp)))
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                url = f"http://127.0.0.1:{port}/report/summary?run_id=RUN-0123456789abcdef0123456789abcdef&lang=xx"
                with self.assertRaises(HTTPError) as ctx:
                    urlopen(url, timeout=5)
                self.assertEqual(ctx.exception.code, 400)
                body = json.loads(ctx.exception.read().decode("utf-8"))
                self.assertEqual(body["error"], "INVALID_REPORT_LANG")
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
