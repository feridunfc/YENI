"""Tests for Slice E1: Report Transparency Surfaces & Pure-Projection Invariants.

Zero project literals, zero G2 edits, S8 .docx template SHA & doc.tables[6]
preserved, zero medical tokens, fail-closed NOT_READY / NOT_PROVEN preserved.
"""

from __future__ import annotations

import hashlib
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
from tbdy_next.engineering import g2_contract
from tbdy_next.engineering.project_basis import validate_and_seal_project_basis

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


def _e1_synthetic_report() -> dict:
    rep = _synthetic_complete_report()
    rep["model"] = "C:\\synthetic\\TEST_E1_BUILDING.EDB"
    rep["seismic_project_profile"] = {
        "fields": {
            "DD": {"value": "DD-2", "origin": "PROJECT_INPUT"},
            "SiteClass": {"value": "ZD", "origin": "PROJECT_INPUT"},
            "Ss": {"value": 0.85, "origin": "PROJECT_INPUT"},
            "S1": {"value": 0.22, "origin": "PROJECT_INPUT"},
            "Fs": {"value": 1.16, "origin": "TBDY_TABLE_2_1"},
            "F1": {"value": 2.16, "origin": "TBDY_TABLE_2_2"},
            "SDS": {"value": 0.52578, "origin": "COMPUTED"},
            "SD1": {"value": 0.263958, "origin": "COMPUTED"},
            "TL": {"value": 6.0, "origin": "TBDY_2_3"},
            "BKS": {"value": 3, "origin": "PROJECT_INPUT"},
            "I": {"value": 1.0, "origin": "TBDY_TABLE_3_1"},
            "DTS": {"value": "2a", "origin": "TBDY_TABLE_3_2"},
            "HN": {"value": 18.0, "origin": "GEOMETRY"},
            "BYS": {"value": 5, "origin": "TBDY_TABLE_3_3"},
            "Rx": {"value": 7.0, "origin": "PROJECT_INPUT"},
            "Ry": {"value": 7.0, "origin": "PROJECT_INPUT"},
            "Dx": {"value": 2.5, "origin": "PROJECT_INPUT"},
            "Dy": {"value": 2.5, "origin": "PROJECT_INPUT"},
            "DampRatio": {"value": 0.05, "origin": "TBDY_4"},
        }
    }
    rep["preflight_model_audit"] = {
        "profile_id": "GENERIC_RC_SINGLE_STAGE_V1",
        "mode": "coefficient",
        "scope": "full_building",
        "gate_decision": "QUALIFIED_FOR_CALCULATION",
        "eligible_for_calculation": True,
        "status_counts": {"PASS": 7},
        "checks": [
            {
                "id": "mass_source_and_weight",
                "status": "PASS",
                "details": {
                    "mass_source_names": ["MSS_SEISMIC"],
                    "mass_source_multipliers": {"DEAD": 1.0, "LIVE": 0.3},
                    "live_factor": 0.3,
                },
            },
            {
                "id": "modal_mass_participation",
                "status": "PASS",
                "details": {
                    "case": "MOD_MAIN",
                    "ux_cumulative": 0.96,
                    "uy_cumulative": 0.97,
                },
            },
            {
                "id": "spectrum_axis_and_scaling",
                "status": "PASS",
                "details": {
                    "expected_axes": {"RS_X": "U1", "RS_Y": "U2"},
                    "spectrum_curves": {
                        "RS_X": {"function": "FN_DD2"},
                        "RS_Y": {"function": "FN_DD2"},
                    },
                },
            },
            {
                "id": "combination_book",
                "status": "PASS",
                "details": {
                    "available_groups": ["ductile", "gravity"],
                    "evaluated_seismic_combos": 32,
                    "coefficient_100_30_audit": {
                        "status": "EXACT_100_30_VERIFIED",
                        "evaluated_seismic_combos": 32,
                        "exact_100_30_count": 32,
                    },
                },
            },
        ],
    }
    rep["modal_base_shear_scaling"] = {
        "status": "WITHIN_LIMIT",
        "governing_gamma_e": "0.90",
        "evaluated_directions": 2,
        "beta_x": "1.000",
        "beta_y": "1.000",
        "directions": [
            {"axis": "X", "modal_case": "RS_X", "static_case": "ST_EQX", "required_scale_factor": "1.000", "status": "WITHIN_LIMIT"},
            {"axis": "Y", "modal_case": "RS_Y", "static_case": "ST_EQY", "required_scale_factor": "1.000", "status": "WITHIN_LIMIT"},
        ],
    }
    rep["checks"] = [
        {
            "check_id": "a1_torsion_x",
            "category": "A1_SOURCE_CLASSIFICATION",
            "items": [
                {"story": "+4.50", "direction": "X", "source_case": "RS_X", "eta_bi": "1.25", "limit": "1.2", "status": "A1_OBSERVED"},
            ],
        }
    ]
    rep["r08_local_slenderness"] = {
        "per_member": {
            "217": {"magnified_selected_pmm": {"governing_combination": "CMB_SEIS_X1"}},
        }
    }
    rep["building_design"]["beam_independent_design"]["beams"][1]["governing_stirrup"] = {
        "load_case": "CMB_BEAM_GOVERNING",
        "ratio": 0.88,
    }
    rep["building_design"]["mat_foundation"] = {
        "status": "HOLD",
        "total_mat_panels": 2,
        "horizontal_mat_panels": 2,
        "sloped_mat_panels": 0,
        "contact_pressure": {
            "status": "EVALUATED",
            "evaluated_panel_count": 2,
            "held_panel_count": 0,
            "service_qmin_kpa": 45.0,
            "service_qmax_kpa": 175.0,
            "service_qmax_location": "N12",
            "service_tension_node_count": 0,
            "bearing_limit_kpa": 250.0,
            "bearing_utilization": 0.70,
            "bearing_status": "WITHIN_LIMIT",
            "elastic_displacement_crosscheck": {"status": "MATCH", "checked_nodes": 10, "within_tolerance_count": 10, "max_relative_diff": 0.002},
        },
        "punching": {
            "status": "HOLD",
            "case": "COMB_MAT_ULT",
            "total_interfaces": 12,
            "evaluated_count": 8,
            "within_limit_count": 8,
            "exceedance_count": 0,
            "held_count": 4,
            "branch_counts": {"INTERIOR": 4, "EDGE": 3, "CORNER": 1},
            "hold_reason_counts": {
                "EDGE_WALL_COUPLED_HOLD": 3,
                "REENTRANT_CORNER_HOLD": 1,
            },
        },
    }
    return rep


def _seal_basis(**overrides) -> dict:
    payload = {
        "verified_by": "Eng Verification",
        "sds": 0.52578,
        "soil_class": "ZD",
        "bks": 3,
        "occupancy_class": "residential_office",
        "hn_m": 18.0,
        "rx": 7.0,
        "ry": 7.0,
        "dx": 2.5,
        "dy": 2.5,
        "lambda_drift": 0.45,
        "sae_dd2": 0.80,
        "sae_dd3": 0.36,
    }
    payload.update(overrides)
    return validate_and_seal_project_basis(payload)


class SliceE1TransparencyAndInvariantsTests(unittest.TestCase):
    def test_upgrade1_precision_disclosure_and_sae_ratio_cover(self) -> None:
        rep = _e1_synthetic_report()
        rep["project_basis"] = _seal_basis()
        summary = build_engineer_summary(rep)
        cov = summary["formal_report_sections"]["cover_and_spectrum"]

        self.assertAlmostEqual(cov["sds"], 0.52578, places=5)
        self.assertAlmostEqual(cov["sd1"], 0.263958, places=6)
        self.assertAlmostEqual(cov["sae_dd2"], 0.80, places=4)
        self.assertAlmostEqual(cov["sae_dd3"], 0.36, places=4)
        prec = cov["precision_disclosure"]
        self.assertAlmostEqual(prec["sds_exact"], 0.52578, places=5)
        self.assertAlmostEqual(prec["sd1_exact"], 0.263958, places=6)
        self.assertAlmostEqual(prec["tb_exact_s"], 0.263958 / 0.52578, places=6)
        self.assertAlmostEqual(prec["ta_exact_s"], 0.2 * (0.263958 / 0.52578), places=6)

        en_html = render_engineer_summary_html(summary, lang="en")
        tr_html = render_engineer_summary_html(summary, lang="tr")
        bi_html = render_engineer_summary_html(summary, lang="bilingual")

        self.assertIn("0.526 (calc: 0.52578)", en_html)
        self.assertIn("0.264 (calc: 0.263958)", en_html)
        self.assertIn("0.526 (hesap: 0.52578)", tr_html)
        self.assertIn("0.526 (calc: 0.52578)", bi_html)
        for rendered in (en_html, tr_html, bi_html):
            self.assertIn("λ = Sae(DD-3)/Sae(DD-2)", rendered)
            self.assertIn("0.3600 / 0.8000 = 0.4500", rendered)

        # When rounded == exact, no redundant calc note is appended
        rep_exact = _e1_synthetic_report()
        rep_exact["seismic_project_profile"]["fields"]["SDS"]["value"] = 1.0
        rep_exact["seismic_project_profile"]["fields"]["SD1"]["value"] = 0.5
        sum_exact = build_engineer_summary(rep_exact)
        html_exact = render_engineer_summary_html(sum_exact, lang="en")
        self.assertIn("SDS=1.000", html_exact)
        self.assertNotIn("1.000 (calc:", html_exact)

    def test_upgrade2_model_load_role_map_single_two_stage_and_non_seismic_a1(self) -> None:
        # 1. Single-stage with clean seismic A1 case
        rep = _e1_synthetic_report()
        summary = build_engineer_summary(rep)
        rmap = summary["formal_report_sections"]["model_load_role_map"]
        self.assertEqual(rmap["profile_id"], "GENERIC_RC_SINGLE_STAGE_V1")
        self.assertEqual(rmap["analysis_stage_mode"], "SINGLE_STAGE")
        self.assertIn("MSS_SEISMIC", rmap["mass_source_names"])
        self.assertIn("live_factor=0.3", rmap["mass_source_names"])
        self.assertIn("MOD_MAIN", rmap["modal_cases"])
        self.assertIn("RS_X [U1, FN_DD2]", rmap["spectrum_cases"])
        self.assertEqual(rmap["equivalent_static_cases"], ["ST_EQX", "ST_EQY"])
        self.assertEqual(rmap["combination_families"]["exact_100_30_count"], 32)
        self.assertEqual(rmap["a1_torsion_cases"], ["RS_X"])
        self.assertFalse(rmap["a1_non_seismic_case_flagged"])

        # 2. Two-stage basement modal + gravity case injected into A1
        rep2 = _e1_synthetic_report()
        rep2["preflight_model_audit"]["profile_id"] = "GENERIC_TWO_STAGE_BASEMENT_V1"
        rep2["preflight_model_audit"]["checks"][1]["details"] = {
            "two_stage": True,
            "lower_case": "MOD_LOWER",
            "upper_case": "MOD_UPPER",
            "by_case": {
                "MOD_LOWER": {"ux_cumulative": 0.96, "uy_cumulative": 0.96},
                "MOD_UPPER": {"ux_cumulative": 0.97, "uy_cumulative": 0.97},
            },
        }
        rep2["checks"][0]["items"].append(
            {"story": "+0.00", "direction": "X", "source_case": "LC_DL", "eta_bi": "1.95", "limit": "1.2", "status": "A1_OBSERVED"}
        )
        sum2 = build_engineer_summary(rep2)
        rmap2 = sum2["formal_report_sections"]["model_load_role_map"]
        self.assertEqual(rmap2["analysis_stage_mode"], "TWO_STAGE_BASEMENT_AND_UPPER")
        self.assertIn("MOD_LOWER", rmap2["modal_cases"])
        self.assertIn("MOD_UPPER", rmap2["modal_cases"])
        self.assertEqual(rmap2["a1_torsion_cases"], ["LC_DL", "RS_X"])
        self.assertTrue(rmap2["a1_non_seismic_case_flagged"])

        for lang_code, heading in (
            ("en", "1.1.1 · Model Load Cases &amp; Two-Stage Role Map"),
            ("tr", "1.1.1 · Model Yük Durumları ve İki Aşamalı Rol Haritası"),
            ("bilingual", "1.1.1 · Model Yük Durumları ve İki Aşamalı Rol Haritası / 1.1.1 · Model Load Cases &amp; Two-Stage Role Map"),
        ):
            rendered = render_engineer_summary_html(sum2, lang=lang_code)
            self.assertIn(heading, rendered)
            self.assertIn("TWO_STAGE_BASEMENT_AND_UPPER", rendered)
            self.assertIn("NON_SEISMIC_CASE_FLAGGED", rendered)
            self.assertIn("LC_DL", rendered)

        # 3. Undeclared when modal details absent
        rep3 = _synthetic_complete_report()
        rep3["modal_mass_table"] = {}
        sum3 = build_engineer_summary(rep3)
        self.assertEqual(sum3["formal_report_sections"]["model_load_role_map"]["analysis_stage_mode"], "UNDECLARED")

    def test_upgrade3_theta_basement_inclusion_states(self) -> None:
        # 1. Undeclared
        rep_u = _e1_synthetic_report()
        sum_u = build_engineer_summary(rep_u)
        tbi_u = sum_u["formal_report_sections"]["gamma_e_reconciliation"]["theta_basement_inclusion"]
        self.assertEqual(tbi_u["status"], "BASEMENT_INCLUSION_UNDECLARED")
        self.assertIsNone(tbi_u["has_rigid_basement_declared"])
        self.assertEqual(tbi_u["theta_stories"], ["+14.5", "+9.00"])

        # 2. Declared False
        rep_f = _e1_synthetic_report()
        rep_f["project_basis"] = _seal_basis(has_rigid_basement=False)
        sum_f = build_engineer_summary(rep_f)
        tbi_f = sum_f["formal_report_sections"]["gamma_e_reconciliation"]["theta_basement_inclusion"]
        self.assertEqual(tbi_f["status"], "NO_RIGID_BASEMENT_DECLARED")
        self.assertIs(tbi_f["has_rigid_basement_declared"], False)

        # 3. Declared True without basement story in theta table
        rep_t_sep = _e1_synthetic_report()
        rep_t_sep["project_basis"] = _seal_basis(has_rigid_basement=True)
        sum_t_sep = build_engineer_summary(rep_t_sep)
        tbi_t_sep = sum_t_sep["formal_report_sections"]["gamma_e_reconciliation"]["theta_basement_inclusion"]
        self.assertEqual(tbi_t_sep["status"], "BASEMENT_DECLARED_CHECK_SEPARATE_STORY_LIST")
        self.assertIs(tbi_t_sep["has_rigid_basement_declared"], True)

        # 4. Declared True with basement story present in theta table
        rep_t_inc = _e1_synthetic_report()
        rep_t_inc["project_basis"] = _seal_basis(has_rigid_basement=True)
        rep_t_inc["storey_theta_table"]["rows"].append(
            ["B1", "RS_X / X", "1.2", "20000", "3000", "3.5", "0.00110", "0.08571"]
        )
        sum_t_inc = build_engineer_summary(rep_t_inc)
        tbi_t_inc = sum_t_inc["formal_report_sections"]["gamma_e_reconciliation"]["theta_basement_inclusion"]
        self.assertEqual(tbi_t_inc["status"], "BASEMENT_INCLUDED_IN_THETA_TABLE")
        self.assertIn("B1", tbi_t_inc["theta_stories"])

        for lang_code, tok in (
            ("en", "θII Basement Scope Disclosure:"),
            ("tr", "θII Bodrum Kapsam Beyanı:"),
            ("bilingual", "θII Bodrum Kapsam Beyanı: / θII Basement Scope Disclosure:"),
        ):
            rendered = render_engineer_summary_html(sum_t_inc, lang=lang_code)
            self.assertIn(tok, rendered)
            self.assertIn("BASEMENT_INCLUDED_IN_THETA_TABLE", rendered)

    def test_upgrades_4_and_5_governing_combo_and_punching_holds_html(self) -> None:
        rep = _e1_synthetic_report()
        summary = build_engineer_summary(rep)

        crit = {r["member_id"]: r for r in summary["columns"]["critical_schedule_rows"]}
        self.assertEqual(crit["217"]["governing_case"], "CMB_SEIS_X1")
        self.assertEqual(crit["36"]["governing_case"], "—")

        beams = {r["member_id"]: r for r in summary["beams"]["top_governing_beams"]}
        self.assertEqual(beams["11"]["governing_case"], "CMB_BEAM_GOVERNING")
        self.assertEqual(beams["10"]["governing_case"], "—")

        en_html = render_engineer_summary_html(summary, lang="en")
        tr_html = render_engineer_summary_html(summary, lang="tr")
        bi_html = render_engineer_summary_html(summary, lang="bilingual")

        self.assertIn("<th>Load / Combo</th>", en_html)
        self.assertIn("<th>Yük / Komb.</th>", tr_html)
        self.assertIn("<th>Yük / Komb. / Load / Combo</th>", bi_html)
        self.assertIn("Punching Excluded / Held Interfaces Breakdown", en_html)
        self.assertIn("Zımbalama Dışarıda Kalan / Bekleyen Kolon Gerekçeleri", tr_html)

        for rendered in (en_html, tr_html, bi_html):
            self.assertIn("CMB_SEIS_X1", rendered)
            self.assertIn("CMB_BEAM_GOVERNING", rendered)
            self.assertIn("COMB_MAT_ULT", rendered)
            self.assertIn("EDGE_WALL_COUPLED_HOLD", rendered)
            self.assertIn("REENTRANT_CORNER_HOLD", rendered)
            self.assertIn("NOT_READY", rendered)
            self.assertIn("NOT_PROVEN", rendered)
            for token in _MEDICAL_FORBIDDEN:
                self.assertNotIn(token, rendered)

    @unittest.skipUnless(HAS_DOCX, "optional docx-report dependency not installed")
    def test_docx_projection_all_e1_upgrades_and_template_immutable(self) -> None:
        import docx
        from tbdy_next.reporting_docx import render_docx_projection

        rep = _e1_synthetic_report()
        rep["project_basis"] = _seal_basis(has_rigid_basement=True)
        summary = build_engineer_summary(rep)

        with TemporaryDirectory() as tmp:
            tpl = _build_synthetic_s8_template(Path(tmp) / "tpl.docx")
            before_bytes = tpl.read_bytes()
            before_sha = hashlib.sha256(before_bytes).hexdigest()
            out = Path(tmp) / "out.docx"

            res = render_docx_projection(summary, tpl, out)

            self.assertEqual(tpl.read_bytes(), before_bytes)
            self.assertEqual(hashlib.sha256(tpl.read_bytes()).hexdigest(), before_sha)
            self.assertIn("formal_model_load_roles", res["tables_populated"])
            self.assertIn("mat_foundation_summary", res["tables_populated"])
            self.assertEqual(res["engineering_release"], "NOT_READY")

            doc = docx.Document(str(out))
            # S8 doc.tables[6] contract preserved
            self.assertIn("QUALIFIED_FOR_CALCULATION", doc.tables[6].cell(2, 1).text)

            text = _extract_all_docx_text(doc)
            self.assertIn("0.526 (hesap: 0.52578)", text)
            self.assertIn("λ = Sae(DD-3)/Sae(DD-2)", text)
            self.assertIn("GENERIC_RC_SINGLE_STAGE_V1", text)
            self.assertIn("MSS_SEISMIC", text)
            self.assertIn("RS_X [U1, FN_DD2]", text)
            self.assertIn("BASEMENT_DECLARED_CHECK_SEPARATE_STORY_LIST", text)
            self.assertIn("CMB_SEIS_X1", text)
            self.assertIn("CMB_BEAM_GOVERNING", text)
            self.assertIn("COMB_MAT_ULT", text)
            self.assertIn("EDGE_WALL_COUPLED_HOLD: 3", text)
            self.assertIn("NOT_READY", text)
            self.assertIn("NOT_PROVEN", text)
            for token in _MEDICAL_FORBIDDEN:
                self.assertNotIn(token, text)

    def test_g2_non_overlap(self) -> None:
        src = inspect.getsource(g2_contract.frame_implementation_sha256)
        for rel in (
            "engineer_summary_formal_report.py",
            "engineer_summary_report.py",
            "reporting_docx.py",
        ):
            self.assertNotIn(rel, src)


if __name__ == "__main__":
    unittest.main()
