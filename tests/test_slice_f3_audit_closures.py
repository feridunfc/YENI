"""Tests for Slice F3 Audit Closures:
1. Eliminate silent DD-2 invention (project_basis, Cover, report.html, docx).
2. Clean EN/TR/Bilingual separation in superstructure chapters + TR preflight remediation.
3. C05 vs G4 FAIL_G4_BINDING consistency & V08 KPI tile HOLD (never bare '—').
4. Header physical vs ETABS story count + report.html Europe/Istanbul timestamp.
5. Explicit Load / Case (Yük Durumu) column in Mat Foundation & Punching tables.
6. reporting.py < 1,400 lines & 0/17 G2 non-overlap.
"""
from __future__ import annotations

import importlib.util
import inspect
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tbdy_next.engineer_summary_report import (
    build_engineer_summary,
    render_engineer_summary_html,
)
from tbdy_next.engineer_summary_superstructure import (
    render_beam_engineering_html,
    render_column_engineering_html,
    render_drifts_periods_diaphragm_html,
    render_irregularities_html,
    render_joints_and_scwb_html,
    render_seismic_and_modal_html,
    render_table42_modifiers_html,
    render_wall_boundaries_html,
    render_wall_overturning_alpha_s_html,
)
from tbdy_next.engineering import g2_contract
from tbdy_next.engineering.project_basis import (
    extract_runner_inputs_from_project_basis,
    validate_and_seal_project_basis,
    verify_project_basis_record,
)
from tbdy_next.reporting import build_printable_html

from test_docx_formal_report_projection import _build_synthetic_s8_template, _extract_all_docx_text
from test_engineer_summary_report import _synthetic_complete_report
from test_slice_f1_e2_report_clarity import _base_f1_report

HAS_DOCX = importlib.util.find_spec("docx") is not None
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


def _basis_kwargs(**overrides: object) -> dict:
    base: dict[str, object] = {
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
    }
    base.update(overrides)
    return base


class SliceF3AuditClosuresTests(unittest.TestCase):
    def test_dd_fail_closed_and_explicit_dd_level_sealing(self) -> None:
        # 1. Invalid dd_level fails closed
        with self.assertRaises(ValueError) as ctx:
            validate_and_seal_project_basis(_basis_kwargs(dd_level="DD-9"))
        self.assertIn("INVALID_DD_LEVEL", str(ctx.exception))

        # 2. Omitted dd_level does NOT invent DD-2 in project_basis
        sealed_omitted = validate_and_seal_project_basis(_basis_kwargs())
        self.assertNotIn("DD", sealed_omitted["project_parameters"])
        verify_project_basis_record(sealed_omitted)
        extracted_omitted = extract_runner_inputs_from_project_basis(sealed_omitted)
        self.assertNotIn("DD", extracted_omitted["seismic_parameters"])

        # 3. Explicit dd_level seals, verifies, and propagates
        sealed_dd1 = validate_and_seal_project_basis(_basis_kwargs(dd_level="dd-1"))
        self.assertEqual(sealed_dd1["project_parameters"]["DD"], "DD-1")
        verify_project_basis_record(sealed_dd1)
        extracted_dd1 = extract_runner_inputs_from_project_basis(sealed_dd1)
        self.assertEqual(extracted_dd1["seismic_parameters"]["DD"], "DD-1")

        # 4. Cover & report.html when DD is absent everywhere -> HOLD_DD_UNDECLARED / DD: HOLD
        rep = _base_f1_report()
        rep["seismic_project_profile"]["fields"].pop("DD", None)
        rep["project_basis"] = sealed_omitted
        summary_hold = build_engineer_summary(rep)
        cov_hold = summary_hold["formal_report_sections"]["cover_and_spectrum"]
        self.assertEqual(cov_hold["earthquake_level"], "HOLD_DD_UNDECLARED")
        self.assertIn("HOLD_DD_UNDECLARED", render_engineer_summary_html(summary_hold, lang="en"))

        rep_print = {
            "run_id": rep["run_id"],
            "model": rep["model"],
            "captured_at_utc": rep["captured_at_utc"],
            "source_mode": "LIVE_ETABS",
            "modal_case": "Modal",
            "checks": rep["checks"],
            "modal_source_table": rep["modal_source_table"],
            "geometry_source_summary": rep["geometry_source_summary"],
            "source_provenance": rep["source_provenance"],
            "seismic_project_profile": rep["seismic_project_profile"],
            "project_basis": sealed_omitted,
        }
        report_html_hold = build_printable_html(rep_print)
        self.assertIn("<strong>DD:</strong> HOLD", report_html_hold)
        self.assertNotIn("<strong>DD:</strong> DD-2", report_html_hold)

        # 5. PROJECT_DEFAULT origin surfaces explicitly as HOLD_DD_UNDECLARED in Cover
        rep_def = _base_f1_report()
        rep_def["seismic_project_profile"]["fields"]["DD"] = {"value": "DD-2", "origin": "PROJECT_DEFAULT"}
        summary_def = build_engineer_summary(rep_def)
        cov_def = summary_def["formal_report_sections"]["cover_and_spectrum"]
        self.assertTrue(cov_def["earthquake_level"].startswith("HOLD_DD_UNDECLARED"))
        self.assertEqual(cov_def["earthquake_level"], "HOLD_DD_UNDECLARED (unverified default DD-2)")
        self.assertIn("HOLD_DD_UNDECLARED (unverified default DD-2)", render_engineer_summary_html(summary_def, lang="en"))

        # 6. Explicit sealed project_basis DD overrides missing smap DD
        rep_dd1 = _base_f1_report()
        rep_dd1["seismic_project_profile"]["fields"].pop("DD", None)
        rep_dd1["project_basis"] = sealed_dd1
        summary_dd1 = build_engineer_summary(rep_dd1)
        self.assertEqual(summary_dd1["formal_report_sections"]["cover_and_spectrum"]["earthquake_level"], "DD-1")
        rep_print["project_basis"] = sealed_dd1
        self.assertIn("<strong>DD:</strong> DD-1", build_printable_html(rep_print))

    def test_lang_en_zero_turkish_headings_and_tr_preflight_remediation(self) -> None:
        rep = _base_f1_report()
        rep["checks"] = [
            {"check_id": "a1_torsion_x", "category": "A1_SOURCE_CLASSIFICATION", "items": [{"story": "S1", "direction": "X", "source_case": "RSX", "eta_bi": "1.10", "limit": "1.2", "status": "NOT_OBSERVED"}]},
        ]
        rep["vs06_b1_result"] = {
            "b1_numerical": {"eta_ci_min": 1.05, "active_physical_stories": 4, "computed_story_direction_pairs": 6, "expected_story_direction_pairs": 6}
        }
        rep["material_member_groups"] = [
            {"material_name": "C35/45", "member_type": "Column", "member_count": 20, "material_classification": "RESOLVED_CONCRETE_USAGE"}
        ]
        rep["modal_mass_table"] = {
            "headers": ["Mode", "UX (%)", "UY (%)", "SumUX (%)", "SumUY (%)"],
            "rows": [["1", "60.0", "20.0", "60.0", "20.0"]],
            "note": "Case Modal, 12 modes.",
        }
        rep["story_drift"] = {
            "evaluated_story_case_direction_count": 2,
            "expected_story_case_direction_count": 2,
            "items": [
                {"story": "S1", "case": "RSX", "direction": "X", "primary_direction": True, "height_m": 4.0, "etabs_derived_delta_mm": 4.0, "etabs_story_drift_ratio": 0.0010},
            ],
        }
        rep["diaphragm_transfer_table"] = {
            "headers": ["Storey", "Demand (kN)", "Capacity (kN)", "Status"],
            "rows": [["S1", "100.0", "200.0", "OK"]],
        }
        rep["project_seismic_axial_table"] = {
            "rows": [["S1", "10", "C50x50", "250000", "35.0", "G+Q+EX", "0", "10", "0", "Min", "-1200", "1200", "3500", "34.2", "4/4", "16/16", "Within limit", "—"]]
        }
        rep["r10_live"] = {
            "per_member": {
                "10": {
                    "confinement_regions": {"longitudinal": "16Φ16", "end_ties": "Φ10/90", "middle_ties": "Φ10/150", "lateral_leg_spacing_mm": 180.0, "lateral_leg_limit_mm": 250.0},
                    "column_transverse_and_shear": {"capacity_shear_ve": {"axes": {"V2": {"cases": [{"utilization_ts500": 0.55, "vd_floor_kn": 40.0}]}}}},
                }
            },
            "scwb_joints": [
                {
                    "joint_id": "201",
                    "column_ids": ["10"],
                    "beam_ids": ["51", "52"],
                    "direction": "X",
                    "low_axial_exception": {"exempt": False},
                    "engineer_selected_scwb": {"sampled_minimum_column_sum_knm": 800.0, "sampled_minimum_beam_sum_knm": 500.0, "sampled_minimum_normalized_ratio": 1.33, "reference_satisfied": True},
                    "status": "CONDITIONAL_SATISFIED",
                }
            ],
        }
        rep["beam_r10"] = {
            "beams": [
                {
                    "member_id": "51",
                    "label": "B1",
                    "story": "S1",
                    "section_name": "B30x60",
                    "ends": {"I": {"engineer_selection": {"top_label": "4Φ16", "bottom_label": "3Φ14"}}, "J": {"engineer_selection": {"top_label": "4Φ16", "bottom_label": "3Φ14"}}},
                    "engineer_shear_ve": {"scenario_ve_kn": 180.0},
                    "engineer_stirrups": {"confinement": {"label": "Φ8/100", "utilization_conservative": 0.42}},
                }
            ]
        }
        rep["building_design"]["beam_independent_design"]["e2k_modifiers_and_releases"] = {
            "sections": {"B30x60": {"I2MOD": 0.35, "I3MOD": 0.35, "JMOD": 1.0}}
        }
        rep["building_design"]["wall_boundaries"] = {
            "piers": [
                {
                    "pier": "P1",
                    "length_mm": 3000.0,
                    "thickness_mm": 300.0,
                    "foundation_tie_continuation_min_mm": 300.0,
                    "height_branches": {"LOWEST_MODELLED_WALL_BASE": {"hw_over_lw": 3.0, "minimum_hcr_mm": 3000.0, "ends_required": True}},
                    "adopted_constant_detail": {"end_width_mm": 600.0, "bars_per_end": 8, "diameter_mm": 20.0, "provided_as_per_end_mm2": 2513.0, "minimum_as_per_end_mm2": 1800.0, "pitch_limit_mm": 120.0},
                }
            ]
        }
        rep["equivalent_storey_forces"] = {
            "directions": [
                {
                    "axis": "X",
                    "rows": [{"story": "S1", "height_above_base_m": 4.0, "weight_kn": 1000.0, "fi_kn": 120.0, "cut_kn": 120.0}],
                },
                {
                    "axis": "Y",
                    "rows": [{"story": "S1", "height_above_base_m": 4.0, "weight_kn": 1000.0, "fi_kn": 115.0, "cut_kn": 115.0}],
                },
            ]
        }
        rep["building_design"]["wall_sections"] = {
            "evaluated_axial": 1,
            "axial_limit_exceedances": 0,
            "evaluated_capacity_shear": 1,
            "satisfied_capacity_shear": 1,
            "expected_capacity_shear": 1,
            "batch": {"physical_walls": 1},
        }
        rep["joint_shear_table"] = {
            "status": "PROVEN",
            "rows": [["S1", "C1 / 10 · J", "201 · V2", "2+", "UNENCLOSED (1.0)", "500 × 500", "Proven", "400", "0", "400.0", "1200.0", "33.3", "Within Vmax"]],
        }
        rep["project_basis"] = validate_and_seal_project_basis(_basis_kwargs(dd_level="DD-2"))

        summary = build_engineer_summary(rep)
        en_html = render_engineer_summary_html(summary, lang="en")
        tr_html = render_engineer_summary_html(summary, lang="tr")
        bi_html = render_engineer_summary_html(summary, lang="bilingual")

        # Zero Turkish section headings in lang="en"
        for tr_leak in (
            "Deprem Parametreleri",
            "DÜZENSİZLİK YOK",
            "Birleşim",
            "Göreli Kat Ötelemesi",
            "Depremsellik",
            "Etkin Kesit Rijitlik Çarpanları",
            "Bina Düzensizlikleri",
            "Kolon Eksenel Yük Kontrolü",
            "Kiriş Seçilen Donatılar",
            "Perde Başlık Bölgesi",
            "Perde Devrilme Momenti",
            "Güçlü Kolon–Zayıf Kiriş",
            "Hareketli Yük Katılım Katsayısı",
            "Kat Kesmeleri",
            "Tam Onay Ayrımı",
            "Kabul Seviyesi Ayrımı",
        ):
            self.assertNotIn(tr_leak, en_html, f"Turkish leak {tr_leak!r} found in lang='en'")

        self.assertIn("1.2 · Storey Shears (V07 Static &amp; Modal Bottom V)", en_html)
        self.assertIn("Kat Kesmeleri", tr_html)
        self.assertIn("<th>Full Project-Qualified Pier Design</th>", en_html)
        self.assertIn("Tam Proje Onaylı Perde Tasarımı (Kabul Seviyesi Ayrımı)", tr_html)

        # Expected English headings in lang="en"
        for en_tok in (
            "1.1 · Seismic Design Parameters",
            "1.4 · Cracked Section Stiffness Modifiers",
            "2.3 · Interstorey Drifts",
            "2.5 · Diaphragm In-Plane Force Transfer",
            "4.1 · Column Axial Load Check",
            "4.2 · Column Shear Safety &amp; Confinement Zone",
            "5.1 · Beam Selected Reinforcement &amp; Shear Safety",
            "7.1 · Beam-Column Joint Shear Safety",
            "7.2 · Strong-Column Weak-Beam Check",
            "Live-Load Mass Participation Factor (n)",
        ):
            self.assertIn(en_tok, en_html)

        # lang="tr" localizes preflight remediation hint
        self.assertIn("TBDY referans aralığında.", tr_html)
        self.assertNotIn("Within TBDY reference range.", tr_html)
        self.assertIn("Within TBDY reference range.", en_html)
        self.assertIn("TBDY referans aralığında. / Within TBDY reference range.", bi_html)

        # Direct superstructure renderers honor lang="en" vs lang="tr"
        self.assertIn("1.1 · Seismic Design Parameters", render_seismic_and_modal_html(summary["seismic_and_modal"], lang="en"))
        self.assertIn("1.4 · Cracked Section Stiffness Modifiers", "".join(render_table42_modifiers_html(summary["seismic_and_modal"]["table42_modifiers"], lang="en")))
        self.assertIn("2.3 · Interstorey Drifts", "".join(render_drifts_periods_diaphragm_html(summary["global_behavior"]["drifts_periods_diaphragm"], lang="en")))
        self.assertIn("3. Structural Irregularities", render_irregularities_html(summary["irregularities"], lang="en"))
        self.assertIn("4.1 · Column Axial Load Check", "".join(render_column_engineering_html(summary["columns"]["column_engineering"], lang="en")))
        self.assertIn("5.1 · Beam Selected Reinforcement", "".join(render_beam_engineering_html(summary["beams"]["beam_engineering"], lang="en")))
        self.assertIn("6.2 · Wall Boundary Zone", "".join(render_wall_boundaries_html(summary["walls_and_joints"]["wall_boundaries"], lang="en")))
        self.assertIn("7. Beam-Column Joint Shear", render_joints_and_scwb_html(summary["joints_and_scwb"], lang="en"))

        for rendered in (en_html, tr_html, bi_html):
            for bad in _MEDICAL_FORBIDDEN:
                self.assertNotIn(bad, rendered)

    def test_c05_g4_fail_binding_and_v08_kpi_hold(self) -> None:
        rep = _base_f1_report()
        rep["modal_base_shear_scaling"] = None
        rep["project_basis"] = validate_and_seal_project_basis(_basis_kwargs(dd_level="DD-2", lambda_drift=0.45))
        # Large ETABS drift causes ratio_0008 > 1.0 -> G4_GLOBAL_SEISMIC_STABILITY = FAIL
        rep["story_drift"] = {
            "evaluated_story_case_direction_count": 2,
            "expected_story_case_direction_count": 2,
            "items": [
                {"story": "S1", "case": "RSX", "direction": "X", "height_m": 4.0, "etabs_story_drift_ratio": 0.0020},
                {"story": "S1", "case": "RSY", "direction": "Y", "height_m": 4.0, "etabs_story_drift_ratio": 0.0020},
            ],
        }
        summary = build_engineer_summary(rep)
        gates = {r["code"]: r for r in summary["formal_report_sections"]["executive_control_gates"]}
        self.assertEqual(gates["C05"]["status"], "FAIL_G4_BINDING")
        self.assertEqual(gates["C05"]["exceedances"], 2)

        # Explicit SOURCE_SCENARIO_EFFECTIVE_DRIFT_RATIO_ABOVE_0_008:1 syncs C05 exceedances == 1
        rep_single = _base_f1_report()
        rep_single["project_basis"] = validate_and_seal_project_basis(_basis_kwargs(dd_level="DD-2", lambda_drift=0.45))
        rep_single["story_drift"] = {
            "evaluated_story_case_direction_count": 1,
            "expected_story_case_direction_count": 1,
            "items": [
                {"story": "S1", "case": "RSX", "direction": "X", "height_m": 4.0, "etabs_story_drift_ratio": 0.0005},
            ],
        }
        with patch(
            "tbdy_next.engineer_summary_formal_report.evaluate_release_gate",
            return_value={
                "gates": [
                    {
                        "id": "G4_GLOBAL_SEISMIC_STABILITY",
                        "status": "FAIL",
                        "reasons": ["SOURCE_SCENARIO_EFFECTIVE_DRIFT_RATIO_ABOVE_0_008:1"],
                    }
                ]
            },
        ):
            sum_single = build_engineer_summary(rep_single)
        gates_single = {r["code"]: r for r in sum_single["formal_report_sections"]["executive_control_gates"]}
        self.assertEqual(gates_single["C05"]["status"], "FAIL_G4_BINDING")
        self.assertEqual(gates_single["C05"]["exceedances"], 1)

        en_html = render_engineer_summary_html(summary, lang="en")
        tr_html = render_engineer_summary_html(summary, lang="tr")
        # V08 Beta KPI tile shows HOLD with preflight note, never bare "—"
        self.assertIn("HOLD (preflight β=1/1)", en_html)
        self.assertIn("HOLD (ön-denetim β=1/1)", tr_html)
        self.assertNotIn('<div class="l">V08 Beta (X / Y)</div><div class="v">—</div>', en_html)

        # Without preflight beta_x/beta_y -> bare HOLD, still never "—"
        rep_no_pf = _base_f1_report()
        rep_no_pf["modal_base_shear_scaling"] = None
        rep_no_pf["preflight_model_audit"]["checks"] = [
            c for c in rep_no_pf["preflight_model_audit"]["checks"]
            if c["id"] != "spectrum_axis_and_scaling"
        ]
        sum_no_pf = build_engineer_summary(rep_no_pf)
        html_no_pf = render_engineer_summary_html(sum_no_pf, lang="en")
        self.assertIn('<div class="l">V08 Beta (X / Y)</div><div class="v">HOLD</div>', html_no_pf)

    def test_header_etabs_story_count_and_report_html_istanbul_time(self) -> None:
        rep = _base_f1_report()
        summary = build_engineer_summary(rep)
        en_html = render_engineer_summary_html(summary, lang="en")
        tr_html = render_engineer_summary_html(summary, lang="tr")
        self.assertIn("<th>Physical storeys</th><td>4 (+ Base = 5 ETABS levels)</td>", en_html)
        self.assertIn("<th>Fiziksel Kat Sayısı</th><td>4 (+ Base = 5 ETABS katı)</td>", tr_html)

        rep_print = {
            "run_id": rep["run_id"],
            "model": rep["model"],
            "captured_at_utc": rep["captured_at_utc"],
            "source_mode": "LIVE_ETABS",
            "modal_case": "Modal",
            "checks": rep["checks"],
            "modal_source_table": rep["modal_source_table"],
            "geometry_source_summary": rep["geometry_source_summary"],
            "source_provenance": rep["source_provenance"],
            "seismic_project_profile": rep["seismic_project_profile"],
        }
        report_html = build_printable_html(rep_print)
        self.assertIn("2026-12-29 10:32:52 Europe/Istanbul (07:32:52 UTC)", report_html)

    def test_mat_foundation_explicit_case_column_and_docx(self) -> None:
        rep = _synthetic_complete_report()
        rep["building_design"]["mat_foundation"] = {
            "status": "EVALUATED",
            "total_mat_panels": 2,
            "horizontal_mat_panels": 2,
            "sloped_mat_panels": 0,
            "contact_pressure": {
                "status": "WITHIN_BEARING",
                "service_case": "COMB_SERV",
                "ultimate_case": "COMB_ULT",
                "total_panel_count": 2,
                "evaluated_panel_count": 2,
                "held_panel_count": 0,
                "service_qmin_kpa": 45.0,
                "service_qmax_kpa": 160.0,
                "bearing_limit_kpa": 250.0,
                "bearing_utilization": 0.64,
                "bearing_status": "WITHIN_LIMIT",
                "elastic_displacement_crosscheck": {"status": "MATCHED", "checked_nodes": 10, "within_tolerance_count": 10, "max_relative_diff": 0.002},
                "top_panels": [
                    {
                        "uid": "M1",
                        "label": "F1",
                        "story": "Base",
                        "sect_prop": "RADYE80",
                        "thickness_m": 0.80,
                        "area_m2": 120.0,
                        "service_qmin_kpa": 45.0,
                        "service_qmax_kpa": 160.0,
                        "ultimate_qmax_kpa": 225.0,
                        "service_tension_nodes": 0,
                    }
                ],
            },
            "punching": {
                "status": "WITHIN_LIMIT",
                "case": "COMB_PUNCH",
                "total_interfaces": 4,
                "evaluated_count": 3,
                "within_limit_count": 3,
                "exceedance_count": 0,
                "held_count": 1,
                "hold_reason_counts": {"EDGE_WALL_COUPLED_HOLD": 1},
            },
        }
        summary = build_engineer_summary(rep)
        en_html = render_engineer_summary_html(summary, lang="en")
        tr_html = render_engineer_summary_html(summary, lang="tr")
        self.assertIn("<th>Load / Case</th>", en_html)
        self.assertIn("<th>Yük Durumu</th>", tr_html)
        self.assertIn("COMB_SERV / COMB_ULT", en_html)
        self.assertIn("<th>Load / Combo</th>", en_html)
        self.assertIn("<th>Yük / Komb.</th>", tr_html)
        self.assertIn("COMB_PUNCH", en_html)

        if HAS_DOCX:
            import docx
            from tbdy_next.reporting_docx import render_docx_projection

            with TemporaryDirectory() as tmp:
                tpl = _build_synthetic_s8_template(Path(tmp) / "tpl.docx")
                out = Path(tmp) / "out.docx"
                render_docx_projection(summary, tpl, out)
                text = _extract_all_docx_text(docx.Document(str(out)))
                self.assertIn("Yük Durumu (V34 Kullanım / Taşıma)", text)
                self.assertIn("COMB_SERV / COMB_ULT", text)

    def test_reporting_line_budget_and_g2_non_overlap(self) -> None:
        line_count = len((ROOT / "src" / "tbdy_next" / "reporting.py").read_text(encoding="utf-8").splitlines())
        self.assertLess(line_count, 1400)
        src = inspect.getsource(g2_contract.frame_implementation_sha256)
        for rel in (
            "project_basis.py",
            "engineer_summary_formal_report.py",
            "engineer_summary_report.py",
            "engineer_summary_superstructure.py",
            "reporting_summary_sections.py",
            "reporting.py",
            "reporting_docx.py",
        ):
            self.assertNotIn(rel, src)


if __name__ == "__main__":
    unittest.main()
