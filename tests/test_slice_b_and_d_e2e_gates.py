"""Focused E2E verification gates for Slice B (Project Basis) and Slice D (Stage-4 Wall Oracle).

Zero G2 files touched, zero project literals, zero medical/clinical labels,
independent first-principles wall oracle arithmetic, and fail-closed
formal_compliance=NOT_PROVEN / engineering_release=NOT_READY boundaries.
"""
from __future__ import annotations

from contextlib import redirect_stdout
import hashlib
from http.server import ThreadingHTTPServer
import importlib.util
import io
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest import mock
from urllib.request import Request, urlopen

from tbdy_next import cli
from tbdy_next.engineer_summary_report import (
    build_engineer_summary,
    render_engineer_summary_html,
)
from tbdy_next.engineering.project_basis import (
    validate_and_seal_project_basis,
    verify_project_basis_record,
)
from tbdy_next.engineering.release_gate import (
    STAGE4_NOT_READY,
    build_engineer_signoff_draft,
    evaluate_stage4_signoff_readiness,
)
from tbdy_next.engineering.wall_oracle_reconciliation import (
    SAME_BASIS_SCHEMA,
    reconcile_wall_same_basis_oracle,
)
from tbdy_next.project_runner import _emit_outputs
from tbdy_next.reporting import _load_verified_project_basis_for_run
from tbdy_next.web import make_handler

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


def _generic_synthetic_report(run_id: str) -> dict:
    """Build a purely generic synthetic report with mat panels, physical FAILs, and Tier 1-3 HOLDs."""
    return {
        "run_id": run_id,
        "model": "GenericOffice.EDB",
        "captured_at_utc": "2026-12-29T07:00:00+00:00",
        "source_mode": "LIVE_ETABS",
        "engineering_release": "NOT_READY",
        "formal_compliance": "NOT_PROVEN",
        "source_provenance": {"input_sha256": "a" * 64},
        "source_snapshot": {"results_sha256": "b" * 64, "snapshot_sha256": "c" * 64},
        "physical_story_scope": {
            "physical_story_count": 4,
            "stories": [
                {"story": "S1", "frames": 40, "areas": 16, "joints": 32},
                {"story": "S2", "frames": 40, "areas": 16, "joints": 32},
                {"story": "S3", "frames": 40, "areas": 16, "joints": 32},
                {"story": "S4", "frames": 40, "areas": 16, "joints": 32},
            ],
            "object_counts": {"Frame": 160, "Area": 64, "Joint": 128, "Wall": 16},
        },
        "v01_v36_accounting": {
            "card_count": 3,
            "disposition_counts": {
                "DELIVERED_SCOPED_RESULT": 1,
                "HOLD_MISSING_INPUT": 2,
            },
            "supplemental_sources_supplied": [],
            "cards": [
                {
                    "card": "V04",
                    "disposition": "DELIVERED_SCOPED_RESULT",
                    "evaluated": 4,
                    "expected": 4,
                    "source": "input.source",
                    "result_path": "report_evidence.r08_second_order.results",
                    "detail": "Storeys with seismic weight",
                },
                {
                    "card": "V10",
                    "disposition": "HOLD_MISSING_INPUT",
                    "evaluated": 0,
                    "expected": 4,
                    "source": "input.source",
                    "result_path": "report_evidence.a2_openings",
                    "detail": "Plan opening packet pending",
                },
                {
                    "card": "V27",
                    "disposition": "HOLD_MISSING_INPUT",
                    "evaluated": 0,
                    "expected": 24,
                    "source": "input.source",
                    "result_path": "building_design.slab_flexure.rows",
                    "detail": "Slab strips pending",
                },
            ],
        },
        "seismic_project_profile": {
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
        },
        "material_member_groups": [
            {"material_name": "C35/45", "member_type": "Column", "member_count": 32, "material_classification": "RESOLVED_CONCRETE_USAGE"},
            {"material_name": "C35/45", "member_type": "Beam", "member_count": 64, "material_classification": "RESOLVED_CONCRETE_USAGE"},
        ],
        "preflight_model_audit": {
            "profile_id": "GENERIC_RC_FRAME_WALL",
            "mode": "coefficient",
            "scope": "full_building",
            "gate_decision": "QUALIFIED_FOR_CALCULATION",
            "eligible_for_calculation": True,
            "status_counts": {"PASS": 7, "HOLD": 0, "FAIL": 0},
            "checks": [
                {
                    "id": "cracked_section_modifiers",
                    "status": "PASS",
                    "details": {
                        "all_columns_match_0_70": True,
                        "wall_slab_modifiers_audited": True,
                        "all_area_properties_match_table_4_2": True,
                        "area_properties_checked": 4,
                        "basement_wall_modifiers_audited": True,
                        "all_basement_walls_match_table_4_2": True,
                        "all_coupling_beams_match_0_15": None,
                        "mixed_coupling_beam_sections": [],
                    },
                },
                {
                    "id": "modal_mass_participation",
                    "status": "PASS",
                    "details": {},
                },
            ],
        },
        "modal_mass_table": {"note": "Case Modal, 60 modes."},
        "story_drift": {
            "evaluated_story_case_direction_count": 8,
            "expected_story_case_direction_count": 8,
            "items": [
                {"story": "S1", "case": "RSX", "direction": "X", "height_m": 4.0, "delta_mm": 4.5, "drift_ratio": 0.001125, "effective_drift_ratio": 0.007875, "primary_direction": True},
                {"story": "S2", "case": "RSY", "direction": "Y", "height_m": 4.0, "delta_mm": 5.0, "drift_ratio": 0.00125, "effective_drift_ratio": 0.00875, "primary_direction": True},
            ],
        },
        "storey_theta_table": {
            "title": "Storey second-order indicator",
            "headers": ["Storey", "Case", "Delta", "W", "V", "h", "theta_II", "limit"],
            "rows": [
                ["S1", "RSX / X", "4.5", "8000", "1800", "4.0", "0.00500", "0.08571"],
            ],
        },
        "column_candidate_schedule": {
            "expected_column_count": 2,
            "bound_column_count": 2,
            "rows": [
                {
                    "member_id": "C101",
                    "label": "20D20",
                    "story": "S1",
                    "section": "COL_70X70",
                    "rho_percent": 1.2,
                    "pmm_max_utilization": 0.72,
                    "magnified_pmm_utilization": 0.76,
                    "pmm_satisfied": True,
                    "tie_diameter_mm": 10,
                    "confinement_spacing_mm": 90,
                    "legs_v2": 4,
                    "legs_v3": 4,
                    "all_tbdy_checks_met": True,
                    "selection_status": "SCHEDULE_CALCULATED",
                },
                {
                    "member_id": "C102",
                    "label": "20D20",
                    "story": "S2",
                    "section": "COL_70X70",
                    "rho_percent": 1.2,
                    "pmm_max_utilization": 1.08,
                    "magnified_pmm_utilization": 1.12,
                    "pmm_satisfied": False,
                    "tie_diameter_mm": 10,
                    "confinement_spacing_mm": 90,
                    "legs_v2": 4,
                    "legs_v3": 4,
                    "all_tbdy_checks_met": False,
                    "selection_status": "SCHEDULE_CALCULATED",
                },
            ],
        },
        "building_design": {
            "column_count": 2,
            "column_status_counts": {"failed": 1, "conditional": 1},
            "columns": [
                {
                    "member_id": "C101",
                    "label": "C101",
                    "story": "S1",
                    "status": "conditional",
                    "failures": [],
                    "reason": None,
                },
                {
                    "member_id": "C102",
                    "label": "C102",
                    "story": "S2",
                    "status": "failed",
                    "failures": ["PMM_UTILIZATION_EXCEEDED"],
                    "reason": "PMM ratio 1.12 > 1.00",
                },
            ],
            "beam_count": 2,
            "beam_status_counts": {"CONDITIONAL_DESIGN_CALCULATED": 1, "EXCEEDANCE_DETECTED": 1},
            "beam_independent_design": {
                "beam_count": 2,
                "qualified_beam_count": 1,
                "native_force_vectors_checked": 200,
                "uls_axial_flexure_torsion_status": "EXCEEDANCE_DETECTED",
                "max_n0_m3_utilization": 1.05,
                "max_axial_interval_box_utilization": 1.05,
                "max_combined_shear_torsion_web_ratio": 0.78,
                "concurrent_longitudinal_exceedances": 1,
                "concurrent_stirrup_exceedances": 0,
                "combined_web_crushing_exceedances": 0,
                "ts500_8_2_torsion_classification_counts": {"BELOW_TCR_NEGLECTED": 2},
                "e2k_modifiers_and_releases": {
                    "sections": {
                        "B30X60": {"I2MOD": 0.35, "I3MOD": 0.35, "JMOD": 1.0},
                    }
                },
                "beams": [
                    {
                        "member_id": "B101",
                        "label": "B101",
                        "story": "S1",
                        "section_name": "B30X60",
                        "uls_status": "ULS_QUALIFIED",
                        "max_n0_utilization": 0.65,
                        "web_crushing_shear_torsion_ratio": 0.42,
                        "torsion_classification": "BELOW_TCR_NEGLECTED",
                    },
                    {
                        "member_id": "B102",
                        "label": "B102",
                        "story": "S1",
                        "section_name": "B30X60",
                        "uls_status": "EXCEEDANCE_DETECTED",
                        "max_n0_utilization": 1.05,
                        "web_crushing_shear_torsion_ratio": 0.78,
                        "torsion_classification": "BELOW_TCR_NEGLECTED",
                    },
                ],
            },
            "mat_foundation": {
                "status": "EVALUATED",
                "total_mat_panels": 2,
                "horizontal_mat_panels": 2,
                "sloped_mat_panels": 0,
                "contact_pressure": {
                    "status": "EVALUATED",
                    "total_panel_count": 2,
                    "evaluated_panel_count": 2,
                    "held_panel_count": 0,
                    "service_qmin_kpa": 45.0,
                    "service_qmax_kpa": 185.0,
                    "bearing_status": "HOLD_BEARING_LIMIT_NOT_DECLARED",
                },
                "punching": {
                    "status": "EVALUATED",
                    "total_interfaces": 4,
                    "evaluated_count": 4,
                    "within_limit_count": 4,
                    "exceedance_count": 0,
                    "held_count": 0,
                },
            },
        },
        "support_decision_report": {
            "summary": "Physical support disposition — FAIL. 1 failed, 1 passed.",
            "headers": ["Support", "Continuation", "Overall", "Reasons"],
            "rows": [
                {"key": "C102/S1", "cells": ["C102", "600/800 FAIL", "FAIL", "FOUNDATION_DEPTH_BELOW_CONTINUATION"], "note": "TBDY 7.3.4.1"},
                {"key": "C101/S1", "cells": ["C101", "900/800 PASS", "PASS", "-"], "note": "OK"},
            ],
        },
    }


def _build_synthetic_s8_template(path: Path) -> Path:
    import docx

    doc = docx.Document()
    t0 = doc.add_table(rows=6, cols=2)
    for i, (k, v) in enumerate([
        ("Parametre", "Değer"),
        ("Proje Adı", "[PROJE ADI]"),
        ("Proje No", "[PROJE NO]"),
        ("Bina / Blok", "[BLOK ADI]"),
        ("Bina Koordinatı", "[LAT]° / [LON]°"),
        ("Toplam Bina Yüksekliği (Hn)", "[X.XX] m"),
    ]):
        t0.cell(i, 0).text = k
        t0.cell(i, 1).text = v

    t_dyn = doc.add_table(rows=5, cols=4)
    for i, row in enumerate([
        ("Parametre", "X Yönü", "Y Yönü", "Birim"),
        ("Toplam Deprem Yükü (Vt)", "[Henüz Çözüm Yok]", "[Henüz Çözüm Yok]", "kN"),
        ("Hakim Titreşim Periyodu (T)", "[Henüz Çözüm Yok]", "[Henüz Çözüm Yok]", "s"),
        ("Toplam Mod Katılım Oranı", "[Henüz Çözüm Yok]", "[Henüz Çözüm Yok]", "%"),
        ("Kullanılan Mod Sayısı (YM)", "[Henüz Çözüm Yok]", "[Henüz Çözüm Yok]", "adet"),
    ]):
        for j, val in enumerate(row):
            t_dyn.cell(i, j).text = val

    t_beta = doc.add_table(rows=2, cols=5)
    for j, val in enumerate(("Parametre", "X Yönü", "Y Yönü", "Sınır", "Durum")):
        t_beta.cell(0, j).text = val
    for j, val in enumerate(("β = Vt_modal / Vt_EYY", "[Henüz Çözüm Yok]", "[Henüz Çözüm Yok]", "≥ 0.90", "[Henüz Çözüm Yok]")):
        t_beta.cell(1, j).text = val

    t_irr = doc.add_table(rows=4, cols=5)
    for i, row in enumerate([
        ("Düzensizlik", "Parametre", "Değer", "Sınır", "Durum"),
        ("A1 – Burulma Düzensizliği", "ηbi = Δmax/Δort", "[Henüz Çözüm Yok]", "≤ 1.2", "[Henüz Çözüm Yok]"),
        ("B1 – Zayıf Kat", "ηci = (ΣAe)i/(ΣAe)i+1", "[Henüz Çözüm Yok]", "≥ 0.80", "[Henüz Çözüm Yok]"),
        ("B2 – Yumuşak Kat", "ηki = (Δi/hi)/(Δi+1/hi+1)", "[Henüz Çözüm Yok]", "≤ 2.0", "[Henüz Çözüm Yok]"),
    ]):
        for j, val in enumerate(row):
            t_irr.cell(i, j).text = val

    t_drift = doc.add_table(rows=3, cols=7)
    for i, row in enumerate([
        ("Kat", "Yön", "δeff,i (mm)", "hi (mm)", "δeff,i / hi", "Sınır (K=1)", "Durum"),
        ("[Henüz Çözüm Yok]", "X", "[Henüz Çözüm Yok]", "[Henüz Çözüm Yok]", "[Henüz Çözüm Yok]", "0.008", "[Henüz Çözüm Yok]"),
        ("[Henüz Çözüm Yok]", "Y", "[Henüz Çözüm Yok]", "[Henüz Çözüm Yok]", "[Henüz Çözüm Yok]", "0.008", "[Henüz Çözüm Yok]"),
    ]):
        for j, val in enumerate(row):
            t_drift.cell(i, j).text = val

    t_pd = doc.add_table(rows=3, cols=5)
    for i, row in enumerate([
        ("Kat", "Yön", "θi = Pi×Δi / Vi×hi", "Sınır (0.0857)", "Durum"),
        ("[Henüz Çözüm Yok]", "X", "[Henüz Çözüm Yok]", "≤ 0.0857", "[Henüz Çözüm Yok]"),
        ("[Henüz Çözüm Yok]", "Y", "[Henüz Çözüm Yok]", "≤ 0.0857", "[Henüz Çözüm Yok]"),
    ]):
        for j, val in enumerate(row):
            t_pd.cell(i, j).text = val

    doc.add_paragraph("Ek A: [Eklenecek]")
    doc.save(str(path))
    return path


def _extract_docx_text(doc) -> str:
    parts: list[str] = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                parts.append(cell.text)
    return "\n".join(parts)


def _independent_wall_shear_reference(
    *,
    fck_mpa: float,
    fyk_mpa: float,
    bw_mm: float,
    lw_mm: float,
    rho_h: float,
    vd_kn: float,
    mp_over_md: float,
    beta_v: float,
    d_factor: float,
    coupled: bool,
) -> dict[str, float | str]:
    """Compute TBDY 2018 §7.6.7.1 / §7.6.7.3 wall capacity & design shear from first principles."""
    fctd = 0.35 * math.sqrt(fck_mpa) / 1.5
    fyd = fyk_mpa / 1.15
    ach = bw_mm * lw_mm
    vr_kn = ach * (0.65 * fctd + rho_h * fyd) / 1000.0
    ve_max_kn = 0.85 * ach * math.sqrt(fck_mpa) / 1000.0
    d_cap_factor = 1.4 if coupled else 1.2
    d_cap = d_cap_factor * d_factor
    ve_primary = beta_v * mp_over_md * vd_kn
    ve_cap = d_cap * vd_kn
    ve_kn = max(vd_kn, min(ve_primary, ve_cap))
    branch = "ALTERNATIVE_D_LIMIT" if ve_cap < ve_primary else "PRIMARY_EQ_7_16"
    return {
        "fctd_mpa": fctd,
        "fyd_mpa": fyd,
        "ach_mm2": ach,
        "vr_kn": vr_kn,
        "ve_max_kn": ve_max_kn,
        "d_cap_factor": d_cap_factor,
        "ve_kn": ve_kn,
        "branch": branch,
    }


def _clean_stage4_summary(run_id: str) -> dict:
    return {
        "run_id": run_id,
        "model": "GenericOffice.EDB",
        "provenance": {"input_sha256": "a" * 64, "results_sha256": "b" * 64},
        "preflight_model_audit": {
            "profile_id": "GENERIC_TBDY2018_COEFFICIENT_V1",
            "gate_decision": "QUALIFIED_FOR_CALCULATION",
            "checks": [
                {"id": "lock_units_generation", "status": "PASS", "reasons": [], "details": {"analysis_generation_proven": True}},
                {"id": "story_and_basement_topology", "status": "PASS", "reasons": [], "details": {"story_count": 3}},
            ],
        },
        "physical_scope": {"story_count": 3, "stories": [{"name": "S1"}, {"name": "S2"}, {"name": "S3"}], "object_counts": {}},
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


class SliceBAndDE2EGatesTests(unittest.TestCase):
    def test_slice_b_http_project_basis_closes_tier1_holds_to_zero_preserving_tier3_and_fails(self) -> None:
        run_id = "RUN-0000000000000000000000000000b001"
        report = _generic_synthetic_report(run_id)
        summary_before = build_engineer_summary(report)
        triage_before = summary_before["formal_report_sections"]["hold_triage"]
        t1_codes_before = {item["code"] for item in triage_before["tier1_engineer_inputs"]}
        self.assertGreaterEqual(triage_before["counts"]["tier1_engineer_inputs"], 3)
        self.assertTrue({"PB-DD3", "PB-BEARING", "PB-A2A3", "PB-COUPLING"}.issubset(t1_codes_before))
        self.assertGreater(triage_before["counts"]["tier3_normative_scope"], 0)
        self.assertEqual(len(summary_before["columns"]["failed_columns"]), 1)
        self.assertEqual(summary_before["beams"]["non_qualified_total"], 1)
        self.assertEqual(summary_before["slabs_and_supports"]["failed_support_count"], 1)

        with TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            run_dir = tmp_root / run_id
            run_dir.mkdir(parents=True, exist_ok=True)
            server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(tmp_root))
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                payload = {
                    "run_id": run_id,
                    "verified_by": "Ada Engineer",
                    "sds": 1.08,
                    "sd1": 0.375,
                    "ss": 0.90,
                    "s1": 0.25,
                    "soil_class": "ZC",
                    "bks": 3,
                    "occupancy_class": "residential_office",
                    "hn_m": 24.0,
                    "rx": 7.0,
                    "ry": 7.0,
                    "dx": 2.5,
                    "dy": 2.5,
                    "lambda_drift": 0.45,
                    "drift_limit_class": "0.008",
                    "bearing_limit_kpa": 250.0,
                    "has_rigid_basement": True,
                    "has_coupling_beams": False,
                    "a2_a3_reviewed": True,
                    "a2_present": False,
                    "a3_present": False,
                    "a2_a3_note": "Plan reviewed",
                }
                req = Request(
                    f"http://127.0.0.1:{port}/api/project-basis",
                    data=json.dumps(payload).encode("utf-8"),
                    headers={
                        "Content-Type": "application/json",
                        "Origin": f"http://127.0.0.1:{port}",
                    },
                    method="POST",
                )
                with urlopen(req, timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    sealed = json.loads(resp.read().decode("utf-8"))
            finally:
                server.shutdown()
                server.server_close()

            verified = verify_project_basis_record(sealed)
            self.assertEqual(verified["verified_by"], "Ada Engineer")
            self.assertTrue((run_dir / "project_basis.verified.json").is_file())
            disk_verified = _load_verified_project_basis_for_run(run_dir)
            self.assertIsNotNone(disk_verified)
            self.assertEqual(disk_verified["result_sha256"], sealed["result_sha256"])

            # Attach sealed project_basis exactly as reporting.py does
            report_after = {**report, "project_basis": verified}
            summary_after = build_engineer_summary(report_after)
            triage_after = summary_after["formal_report_sections"]["hold_triage"]

            self.assertEqual(triage_after["counts"]["tier1_engineer_inputs"], 0)
            self.assertEqual(triage_after["tier1_engineer_inputs"], [])
            self.assertGreater(triage_after["counts"]["tier3_normative_scope"], 0)
            self.assertEqual(len(summary_after["columns"]["failed_columns"]), 1)
            self.assertEqual(summary_after["beams"]["non_qualified_total"], 1)
            self.assertEqual(summary_after["slabs_and_supports"]["failed_support_count"], 1)
            self.assertEqual(summary_after["formal_compliance"], "NOT_PROVEN")
            self.assertEqual(summary_after["engineering_release"], "NOT_READY")

            # Render EN, TR, and Bilingual HTML
            for lang in ("en", "tr", "bilingual"):
                rendered = render_engineer_summary_html(summary_after, lang=lang)
                self.assertIn("NOT_PROVEN", rendered)
                self.assertIn("NOT_READY", rendered)
                self.assertIn("Ada Engineer", rendered)
                self.assertIn("<td>0</td>", rendered)
                for forbidden in _MEDICAL_FORBIDDEN:
                    self.assertNotIn(forbidden, rendered)

            # Render S8 .docx and check template SHA immutability & content
            if HAS_DOCX:
                import docx
                from tbdy_next.reporting_docx import render_docx_projection

                tpl = _build_synthetic_s8_template(tmp_root / "s8_template.docx")
                before_bytes = tpl.read_bytes()
                before_sha = hashlib.sha256(before_bytes).hexdigest()
                out_docx = tmp_root / "out_s8.docx"
                docx_meta = render_docx_projection(summary_after, tpl, out_docx)
                self.assertEqual(tpl.read_bytes(), before_bytes)
                self.assertEqual(hashlib.sha256(tpl.read_bytes()).hexdigest(), before_sha)
                self.assertEqual(docx_meta["engineering_release"], "NOT_READY")

                doc = docx.Document(str(out_docx))
                docx_text = _extract_docx_text(doc)
                self.assertIn("Kademe 1: 0", docx_text)
                self.assertIn("Ada Engineer", docx_text)
                self.assertIn("NOT_PROVEN", docx_text)
                self.assertIn("NOT_READY", docx_text)
                for forbidden in _MEDICAL_FORBIDDEN:
                    self.assertNotIn(forbidden, docx_text)

            # Tampered sealed record must raise ValueError (fail-closed)
            tampered = json.loads(json.dumps(sealed))
            tampered["project_parameters"]["bearing_limit_kpa"] = 999.0
            with self.assertRaises(ValueError):
                verify_project_basis_record(tampered)
            (run_dir / "project_basis.verified.json").write_text(json.dumps(tampered), encoding="utf-8")
            self.assertIsNone(_load_verified_project_basis_for_run(run_dir))

    def test_slice_b_emit_outputs_persists_verified_project_basis_for_report_autoload(self) -> None:
        run_id = "RUN-0000000000000000000000000000b002"
        base_report = _generic_synthetic_report(run_id)
        triage_before = build_engineer_summary(base_report)["formal_report_sections"]["hold_triage"]
        t1_codes_before = {item["code"] for item in triage_before["tier1_engineer_inputs"]}
        self.assertTrue({"PB-DD3", "PB-BEARING", "PB-A2A3", "PB-COUPLING"}.issubset(t1_codes_before))

        sealed = validate_and_seal_project_basis(
            {
                "verified_by": "Ada Engineer",
                "sds": 1.08,
                "sd1": 0.375,
                "ss": 0.90,
                "s1": 0.25,
                "soil_class": "ZC",
                "bks": 3,
                "occupancy_class": "residential_office",
                "hn_m": 24.0,
                "rx": 7.0,
                "ry": 7.0,
                "dx": 2.5,
                "dy": 2.5,
                "lambda_drift": 0.45,
                "drift_limit_class": "0.008",
                "bearing_limit_kpa": 250.0,
                "has_rigid_basement": True,
                "has_coupling_beams": False,
                "a2_a3_reviewed": True,
                "a2_present": False,
                "a3_present": False,
                "a2_a3_note": "Plan reviewed",
            },
            run_id=run_id,
        )

        with TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            run_dir = out_dir / run_id
            run_dir.mkdir(parents=True, exist_ok=True)
            pb_path = run_dir / "project_basis.verified.json"
            pb_tmp = run_dir / ".project_basis.verified.json.tmp"
            self.assertFalse(pb_path.exists())

            with (
                mock.patch("tbdy_next.reporting._read_receipt", return_value={"input_sha256": "a" * 64}),
                mock.patch("tbdy_next.engineering.pipeline_snapshot.read_receipts", return_value={}),
                mock.patch("tbdy_next.engineering.pipeline_snapshot.read_snapshot", return_value=None),
                mock.patch("tbdy_next.reporting._load_source", return_value={}),
                mock.patch("tbdy_next.reporting._build_legacy_report", return_value=dict(base_report)),
                mock.patch("tbdy_next.reporting.build_printable_html", return_value="<html><body>ok</body></html>"),
            ):
                manifest = _emit_outputs(
                    out_dir=out_dir,
                    run_id=run_id,
                    input_sha="a" * 64,
                    profile_id="GENERIC_RC_FRAME_WALL",
                    mode="OFFLINE_SUITE",
                    stages={},
                    report_metadata={},
                    html_path=None,
                    summary_html_path=None,
                    summary_json_path=None,
                    docx_template=None,
                    docx_out=None,
                    project_basis_sha256=sealed["result_sha256"],
                    project_basis_record=sealed,
                )

            self.assertTrue(pb_path.is_file())
            self.assertFalse(pb_tmp.exists())
            disk_verified = _load_verified_project_basis_for_run(run_dir)
            self.assertIsNotNone(disk_verified)
            self.assertEqual(disk_verified["result_sha256"], sealed["result_sha256"])
            self.assertEqual(manifest["project_basis_sha256"], sealed["result_sha256"])

            summary = json.loads((run_dir / "engineer_summary.json").read_text(encoding="utf-8"))
            triage_after = summary["formal_report_sections"]["hold_triage"]
            self.assertEqual(triage_after["counts"]["tier1_engineer_inputs"], 0)
            self.assertEqual(triage_after["tier1_engineer_inputs"], [])
            self.assertEqual(summary["formal_compliance"], "NOT_PROVEN")
            self.assertEqual(summary["engineering_release"], "NOT_READY")

            for fname in ("engineer_summary.html", "engineer_summary_tr.html"):
                html_text = (run_dir / fname).read_text(encoding="utf-8")
                self.assertIn("Ada Engineer", html_text)
                self.assertIn("NOT_PROVEN", html_text)
                self.assertIn("NOT_READY", html_text)

            # Tampered record passed to _emit_outputs must fail closed without clobbering disk file
            tampered = json.loads(json.dumps(sealed))
            tampered["project_parameters"]["bearing_limit_kpa"] = 999.0
            with self.assertRaises(ValueError):
                _emit_outputs(
                    out_dir=out_dir,
                    run_id=run_id,
                    input_sha="a" * 64,
                    profile_id="GENERIC_RC_FRAME_WALL",
                    mode="OFFLINE_SUITE",
                    stages={},
                    report_metadata={},
                    html_path=None,
                    summary_html_path=None,
                    summary_json_path=None,
                    docx_template=None,
                    docx_out=None,
                    project_basis_sha256=sealed["result_sha256"],
                    project_basis_record=tampered,
                )
            self.assertFalse(pb_tmp.exists())
            still_valid = _load_verified_project_basis_for_run(run_dir)
            self.assertIsNotNone(still_valid)
            self.assertEqual(still_valid["result_sha256"], sealed["result_sha256"])

    def test_slice_d_independent_same_basis_wall_oracle_and_unsigned_stage4_boundary(self) -> None:
        fck = 35.0
        fyk = 500.0
        bw_mm = 300.0
        lw_mm = 4000.0
        rho_h = 0.00377
        self.assertGreaterEqual(rho_h, 0.0025)
        beta_v = 1.5
        d_factor = 2.5
        hw_over_lw = 3.0

        story_inputs = [
            ("S1", 650.0, 1.6, 1800.0),
            ("S2", 500.0, 2.2, 1200.0),
            ("S3", 320.0, 1.4, 600.0),
        ]
        oracle_refs = {
            st: _independent_wall_shear_reference(
                fck_mpa=fck,
                fyk_mpa=fyk,
                bw_mm=bw_mm,
                lw_mm=lw_mm,
                rho_h=rho_h,
                vd_kn=vd_kn,
                mp_over_md=mp_md,
                beta_v=beta_v,
                d_factor=d_factor,
                coupled=False,
            )
            for st, vd_kn, mp_md, _ in story_inputs
        }
        vr_kn = float(oracle_refs["S1"]["vr_kn"])
        for ref in oracle_refs.values():
            self.assertLessEqual(float(ref["ve_kn"]), float(ref["vr_kn"]))
            self.assertLessEqual(float(ref["ve_kn"]), float(ref["ve_max_kn"]))

        wall_sections = {
            "piers": [
                {
                    "pier": "P101",
                    "reinforcement": {"vr_kn": vr_kn, "rho_web_horizontal": rho_h},
                    "seismic_shear": [{"story": st, "d": d_factor} for st, _, _, _ in story_inputs],
                    "seismic_sections": [
                        {
                            "story": st,
                            "ve_upper_kn": float(oracle_refs[st]["ve_kn"]),
                            "capacity_shear": {
                                "beta_v": beta_v,
                                "vd_raw_kn": vd_kn,
                                "moment_ratio": mp_md,
                                "hw_over_lw": hw_over_lw,
                                "ve_prime": beta_v * mp_md * vd_kn,
                                "ve_limit": 1.2 * d_factor * vd_kn,
                                "governing_branch": str(oracle_refs[st]["branch"]),
                            },
                        }
                        for st, vd_kn, mp_md, _ in story_inputs
                    ],
                    "gravity_rows": [
                        {"story": st, "compression_kn": axial_kn}
                        for st, _, _, axial_kn in story_inputs
                    ],
                }
            ]
        }

        shear_oracle_rows = [
            {
                "pier": "P101",
                "story": st,
                "vd_kn": vd_kn,
                "beta_v": beta_v,
                "mp_over_md": mp_md,
                "hw_over_lw": hw_over_lw,
                "ve_kn": float(oracle_refs[st]["ve_kn"]),
                "vr_rebar_kn": float(oracle_refs[st]["vr_kn"]),
                "rho_h": rho_h,
                "coupled": False,
                "d_cap_factor": float(oracle_refs[st]["d_cap_factor"]),
            }
            for st, vd_kn, mp_md, _ in story_inputs
        ]
        axial_oracle_rows = [
            {"pier": "P101", "story": st, "axial_kn": axial_kn}
            for st, _, _, axial_kn in story_inputs
        ]

        res_ok = reconcile_wall_same_basis_oracle(
            wall_sections,
            shear_oracle_rows=shear_oracle_rows,
            axial_oracle_rows=axial_oracle_rows,
            d_overstrength=d_factor,
            coupled=False,
        )
        self.assertEqual(res_ok["schema"], SAME_BASIS_SCHEMA)
        self.assertEqual(res_ok["status"], "ORACLE_VERIFIED")
        self.assertIs(res_ok["basis_parity"]["steel_equalization_applied"], False)
        self.assertEqual(res_ok["shear"]["steel_mismatch_count"], 0)
        self.assertEqual(res_ok["shear"]["discrepancy_count"], 0)
        self.assertEqual(res_ok["shear"]["matched_count"], 3)
        self.assertEqual(res_ok["axial"]["matched_count"], 3)
        self.assertEqual(res_ok["axial"]["discrepancy_count"], 0)
        self.assertEqual(res_ok["formal_compliance"], "NOT_PROVEN")
        self.assertEqual(res_ok["engineering_release"], "NOT_READY")

        run_id = "RUN-0000000000000000000000000000d001"
        summary = _clean_stage4_summary(run_id)

        # Negative test: under-reinforced external sheet (rho_h=0.00196, mismatched Vr)
        rho_under = 0.00196
        under_refs = {
            st: _independent_wall_shear_reference(
                fck_mpa=fck,
                fyk_mpa=fyk,
                bw_mm=bw_mm,
                lw_mm=lw_mm,
                rho_h=rho_under,
                vd_kn=vd_kn,
                mp_over_md=mp_md,
                beta_v=beta_v,
                d_factor=d_factor,
                coupled=False,
            )
            for st, vd_kn, mp_md, _ in story_inputs
        }
        under_rows = [
            {
                **row,
                "rho_h": rho_under,
                "vr_rebar_kn": float(under_refs[row["story"]]["vr_kn"]),
            }
            for row in shear_oracle_rows
        ]
        res_mm = reconcile_wall_same_basis_oracle(
            wall_sections,
            shear_oracle_rows=under_rows,
            axial_oracle_rows=axial_oracle_rows,
            d_overstrength=d_factor,
            coupled=False,
        )
        self.assertEqual(res_mm["status"], "ORACLE_INPUT_MISMATCH")
        self.assertIs(res_mm["basis_parity"]["steel_equalization_applied"], False)
        self.assertEqual(res_mm["shear"]["steel_mismatch_count"], 3)

        bound_mm = {
            **res_mm,
            "run_id": summary["run_id"],
            "input_sha256": summary["provenance"]["input_sha256"],
            "results_sha256": summary["provenance"]["results_sha256"],
        }
        s4_mm = evaluate_stage4_signoff_readiness(summary, oracle_reconciliation=bound_mm)
        self.assertEqual(s4_mm["stage4_status"], STAGE4_NOT_READY)
        self.assertIn("ORACLE_NOT_CLOSED:FAIL_ORACLE_INPUT_MISMATCH", s4_mm["blockers"])
        self.assertEqual(s4_mm["formal_compliance"], "NOT_PROVEN")
        self.assertEqual(s4_mm["engineering_release"], "NOT_READY")

        # Unsigned draft boundary: verified oracle + unsigned draft -> STAGE4_NOT_READY
        unsigned_draft = build_engineer_signoff_draft(summary)
        self.assertEqual(unsigned_draft["engineer_name"], "")
        self.assertIs(unsigned_draft["approved_model_profile"], False)

        # Also verify CLI init-signoff emits the same unsigned fail-closed draft
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            sum_path = root / "summary.json"
            draft_path = root / "signoff_draft.json"
            sum_path.write_text(json.dumps(summary), encoding="utf-8")
            with redirect_stdout(io.StringIO()):
                rc_init = cli.main([
                    "init-signoff",
                    "--summary-json", str(sum_path),
                    "--out-signoff", str(draft_path),
                ])
            self.assertEqual(rc_init, 0)
            cli_draft = json.loads(draft_path.read_text(encoding="utf-8"))
            self.assertEqual(cli_draft, unsigned_draft)

        bound_ok = {
            **res_ok,
            "run_id": summary["run_id"],
            "input_sha256": summary["provenance"]["input_sha256"],
            "results_sha256": summary["provenance"]["results_sha256"],
        }
        s4_unsigned = evaluate_stage4_signoff_readiness(
            summary,
            oracle_reconciliation=bound_ok,
            signoff=unsigned_draft,
        )
        self.assertEqual(s4_unsigned["stage4_status"], STAGE4_NOT_READY)
        self.assertFalse(s4_unsigned["stage4_ready_for_external_release"])
        self.assertFalse(s4_unsigned["software_self_certification"])
        self.assertIn("SIGNOFF_INVALID_OR_MISSING", s4_unsigned["blockers"])
        self.assertIn("DETACHED_SIGNATURE_NOT_VERIFIED", s4_unsigned["blockers"])
        self.assertEqual(s4_unsigned["formal_compliance"], "NOT_PROVEN")
        self.assertEqual(s4_unsigned["engineering_release"], "NOT_READY")


if __name__ == "__main__":
    unittest.main()
