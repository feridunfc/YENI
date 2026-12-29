"""Tests for Slice C: formal-report Word (.docx) pure projection."""
from __future__ import annotations

import hashlib
import importlib.util
import inspect
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tbdy_next.engineer_summary_report import build_engineer_summary
from tbdy_next.engineering import g2_contract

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

_FORMAL_TAGS = (
    "formal_cover_and_spectrum",
    "formal_r_selection",
    "formal_materials_ts500",
    "formal_table42_matrix",
    "formal_executive_controls",
    "formal_hold_triage",
)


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


def _rich_synthetic_report() -> dict:
    return {
        "run_id": "RUN-slicec-synthetic-001",
        "model": "C:\\synthetic\\TEST_FRAME_WALL.EDB",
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
            ],
            "object_counts": {"Frame": 160, "Area": 64, "Joint": 128, "Wall": 16},
        },
        "v01_v36_accounting": {
            "card_count": 2,
            "disposition_counts": {
                "DELIVERED_SCOPED_RESULT": 1,
                "HOLD_MISSING_INPUT": 1,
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
                    "card": "V27",
                    "disposition": "HOLD_MISSING_INPUT",
                    "evaluated": 0,
                    "expected": 32,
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
            {"material_name": "C30/37", "member_type": "Column", "member_count": 40, "material_classification": "RESOLVED_CONCRETE_USAGE"},
            {"material_name": "C35/45", "member_type": "Beam", "member_count": 80, "material_classification": "RESOLVED_CONCRETE_USAGE"},
            {"material_name": "S355", "member_type": "Beam", "member_count": 4, "material_classification": "PROVEN_NON_CONCRETE"},
        ],
        "preflight_model_audit": {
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
        },
        "building_design": {
            "beam_independent_design": {
                "e2k_modifiers_and_releases": {
                    "sections": {
                        "B30X60": {"I2MOD": 0.35, "I3MOD": 0.35, "JMOD": 1.0},
                        "CB30X120": {"I2MOD": 0.35, "I3MOD": 0.35, "JMOD": 1.0},
                    }
                }
            }
        },
        "story_drift": {
            "evaluated_story_case_direction_count": 4,
            "expected_story_case_direction_count": 4,
            "items": [{"story": "S1", "case": "RSX", "direction": "X"}],
        },
        "storey_theta_table": {
            "title": "Storey second-order indicator",
            "headers": ["Storey", "Case", "Delta", "W", "V", "h", "theta_II", "limit"],
            "rows": [
                ["S1", "RSX / X", "5.4", "7553", "1636", "4.0", "0.00456", "0.08571"],
            ],
        },
    }


def _extract_all_docx_text(doc) -> str:
    parts: list[str] = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                parts.append(cell.text)
    return "\n".join(parts)


@unittest.skipUnless(HAS_DOCX, "optional docx-report dependency not installed")
class DocxFormalReportProjectionTests(unittest.TestCase):
    def test_formal_report_sections_projected_verbatim_and_template_immutable(self) -> None:
        import docx
        from tbdy_next.reporting_docx import SCHEMA, render_docx_projection

        summary = build_engineer_summary(_rich_synthetic_report())
        self.assertIn("formal_report_sections", summary)

        with TemporaryDirectory() as tmp:
            tpl = _build_synthetic_s8_template(Path(tmp) / "tpl.docx")
            before_bytes = tpl.read_bytes()
            before_sha = hashlib.sha256(before_bytes).hexdigest()
            out = Path(tmp) / "out.docx"

            report = render_docx_projection(summary, tpl, out)

            # Template immutable
            self.assertEqual(tpl.read_bytes(), before_bytes)
            self.assertEqual(hashlib.sha256(tpl.read_bytes()).hexdigest(), before_sha)
            self.assertEqual(report["schema"], SCHEMA)
            self.assertEqual(report["engineering_release"], "NOT_READY")

            # All 6 new formal-report tags present
            for tag in _FORMAL_TAGS:
                self.assertIn(tag, report["tables_populated"])

            doc = docx.Document(str(out))
            # Existing S8 table index contract preserved
            self.assertIn("REJECTED_MODEL_DEFECT", doc.tables[6].cell(2, 1).text)

            text = _extract_all_docx_text(doc)

            # Cover & Spectrum TA/TB/TL
            self.assertIn("TA=0.069 s", text)
            self.assertIn("TB=0.347 s", text)
            self.assertIn("TL=6.00 s", text)

            # Entered vs Selected R (fail-closed)
            self.assertIn("HOLD_ALPHA_S_OR_B1_UNCLOSED", text)
            self.assertIn("Rx=7.00", text)

            # TS 500 concrete k1 + non-concrete S355 modifier 1.00
            self.assertIn("0.820", text)
            self.assertIn("0.790", text)
            self.assertIn("S355", text)
            self.assertIn("EXCLUDED_NON_CONCRETE", text)

            # 9-row TBDY Table 4.2 incl. basement wall (0.80/0.50) & coupling beam (0.15)
            self.assertIn("Bodrum Perdesi (Düzlem İçi)", text)
            self.assertIn("0.80", text)
            self.assertIn("0.50", text)
            self.assertIn("Bağ Kirişi (Eğilme I2/I3)", text)
            self.assertIn("0.15", text)

            # Executive Controls C01..C12 with explicit denominators + γE
            for idx in range(1, 13):
                self.assertIn(f"C{idx:02d}", text)
            self.assertIn("γE", text)
            self.assertIn("4 / 4", text)

            # 3-Tier HOLD Triage
            self.assertIn("Kademe 1 — UI Proje Temeli", text)
            self.assertIn("Kademe 2 — ETABS / Model", text)
            self.assertIn("Kademe 3 — Normatif / Fiziksel Sınır", text)

            # Fail-closed release & compliance preserved verbatim
            self.assertIn("NOT_READY", text)
            self.assertIn("NOT_PROVEN", text)

            # Zero medical/clinical wording
            for forbidden in _MEDICAL_FORBIDDEN:
                self.assertNotIn(forbidden, text)

    def test_legacy_summary_without_formal_report_sections_appends_zero_formal_tags(self) -> None:
        from tbdy_next.reporting_docx import render_docx_projection

        legacy_summary = {
            "run_id": "RUN-legacy-001",
            "model": "C:\\synthetic\\LEGACY_MODEL.EDB",
            "engineering_release": "NOT_READY",
            "formal_compliance": "NOT_PROVEN",
            "provenance": {"results_sha256": "d" * 64},
            "preflight_model_audit": {
                "profile_id": "GENERIC_RC_FRAME_WALL",
                "gate_decision": "QUALIFIED_FOR_CALCULATION",
                "status_counts": {"PASS": 7},
            },
        }
        with TemporaryDirectory() as tmp:
            tpl = _build_synthetic_s8_template(Path(tmp) / "tpl.docx")
            out = Path(tmp) / "out.docx"
            report = render_docx_projection(legacy_summary, tpl, out)
            self.assertIn("preflight_and_sealed_summary", report["tables_populated"])
            for tag in _FORMAL_TAGS:
                self.assertNotIn(tag, report["tables_populated"])


class DocxFormalReportG2UnaffectedTests(unittest.TestCase):
    def test_reporting_docx_outside_g2_fingerprint_list(self) -> None:
        self.assertNotIn("reporting_docx.py", inspect.getsource(g2_contract.frame_implementation_sha256))


if __name__ == "__main__":
    unittest.main()
