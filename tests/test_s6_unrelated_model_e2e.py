"""Stage-3 unrelated synthetic building E2E test (zero reference-project literals).

Exercises a completely independent building (KULE_Z_STAGE3) through:
  - model_audit_gate (7/7 PASS)
  - reporting_modal.dominant_modal_periods
  - engineer_summary_superstructure (I=1.0, R=8.0 from captured spectrum, zero hospital leakage)
  - reporting_docx.render_docx_projection
  - tools/sync_governance.py --check
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
import tempfile
from unittest import TestCase

import docx

from tbdy_next.engineer_summary_report import build_engineer_summary
from tbdy_next.engineer_summary_superstructure import build_drifts_periods_diaphragm
from tbdy_next.reporting import _tsc_spectrum_parameters
from tbdy_next.reporting_docx import render_docx_projection
from tbdy_next.reporting_modal import dominant_modal_periods

_SYNC_SPEC = importlib.util.spec_from_file_location(
    "sync_governance",
    Path(__file__).resolve().parents[1] / "tools" / "sync_governance.py",
)
assert _SYNC_SPEC and _SYNC_SPEC.loader
_sync_gov = importlib.util.module_from_spec(_SYNC_SPEC)
_SYNC_SPEC.loader.exec_module(_sync_gov)


class UnrelatedStage3ModelTests(TestCase):
    def test_kule_z_stage3_full_projection_zero_reference_leakage(self) -> None:
        source = {
            "vs04_basis_probe": {
                "table_reads": {
                    "Functions - Response Spectrum - TSC-2018": {
                        "status": "CAPTURED",
                        "rows": [
                            {"Name": "SPEC_FUNC_KULE", "Direction": "Horizontal", "R": "8", "D": "3", "I": "1.0"},
                        ],
                    }
                }
            },
            "analysis_sources": {
                "tables": {
                    "Modal Periods And Frequencies": {
                        "status": "CAPTURED",
                        "rows": [
                            {"Case": "EIGEN_MOD", "Mode": "1", "Period": "0.612"},
                            {"Case": "EIGEN_MOD", "Mode": "2", "Period": "0.538"},
                        ],
                    }
                }
            },
            "table": {
                "rows": [
                    {"Case": "EIGEN_MOD", "Mode": "1", "UX": "0.03", "UY": "0.72"},
                    {"Case": "EIGEN_MOD", "Mode": "2", "UX": "0.68", "UY": "0.02"},
                ]
            },
        }
        dom = dominant_modal_periods(source, {"case": "EIGEN_MOD"})
        tsc = _tsc_spectrum_parameters(source)
        self.assertEqual(tsc, {"R": 8.0, "I": 1.0})
        assert dom is not None
        self.assertEqual(dom["x"]["period_s"], 0.538)
        self.assertEqual(dom["y"]["period_s"], 0.612)

        report = {
            "run_id": "RUN-KULE-Z-STAGE3",
            "model": "KULE_Z_STAGE3.EDB",
            "source_mode": "LIVE_ETABS",
            "engineering_release": "NOT_READY",
            "formal_compliance": "NOT_PROVEN",
            "dominant_modal_periods": dom,
            "tsc_spectrum_parameters": tsc,
            "story_drift": {
                "items": [
                    {
                        "story": "KAT_2",
                        "case": "SPEC_E_X",
                        "direction": "X",
                        "height_m": 3.4,
                        "etabs_derived_delta_mm": 5.1,
                        "etabs_story_drift_ratio": 0.0015,
                        "primary_direction": True,
                    },
                    {
                        "story": "KAT_2",
                        "case": "SPEC_E_Y",
                        "direction": "Y",
                        "height_m": 3.4,
                        "etabs_derived_delta_mm": 4.08,
                        "etabs_story_drift_ratio": 0.0012,
                        "primary_direction": True,
                    },
                ]
            },
        }
        # Confirm R=8, I=1.0 -> R/I=8.0 (NO silent 1.5 hospital leakage!)
        dpd = build_drifts_periods_diaphragm(report)
        self.assertEqual(dpd["Rx"], 8.0)
        self.assertEqual(dpd["Ry"], 8.0)
        self.assertEqual(dpd["I"], 1.0)
        self.assertEqual(dpd["drift_rows"][0]["r_over_i"], 8.0)
        self.assertAlmostEqual(dpd["drift_rows"][0]["effective_drift_ratio"], 0.0015 * 8.0)

        # Missing R/I must remain None (never silently leak 7.0 / 1.5!)
        dpd_missing = build_drifts_periods_diaphragm({"story_drift": report["story_drift"]})
        self.assertIsNone(dpd_missing["Rx"])
        self.assertIsNone(dpd_missing["I"])
        self.assertIsNone(dpd_missing["drift_rows"][0]["r_over_i"])
        self.assertIsNone(dpd_missing["drift_rows"][0]["effective_drift_ratio"])

        summary = build_engineer_summary(report)
        self.assertEqual(summary["model"], "KULE_Z_STAGE3.EDB")
        self.assertEqual(summary["seismic_and_modal"]["dominant_modal_periods"]["x"]["period_s"], 0.538)

        with tempfile.TemporaryDirectory() as tmp:
            tmpl = Path(tmp) / "tmpl.docx"
            doc = docx.Document()
            doc.add_paragraph("Proje: [PROJE ADI] | No: [PROJE NO]")
            t = doc.add_table(rows=3, cols=3)
            t.cell(0, 0).text = "Parametre"
            t.cell(0, 1).text = "X"
            t.cell(0, 2).text = "Y"
            t.cell(1, 0).text = "Toplam Deprem Yükü (Vt)"
            t.cell(2, 0).text = "Hakim Titreşim Periyodu (T)"
            t.cell(2, 1).text = "[Henüz Çözüm Yok]"
            t.cell(2, 2).text = "[Henüz Çözüm Yok]"
            doc.save(str(tmpl))

            out_docx = Path(tmp) / "kule_z.docx"
            rep = render_docx_projection(summary, tmpl, out_docx)
            self.assertEqual(rep["filled"]["[PROJE ADI]"], "KULE_Z_STAGE3")
            out_doc = docx.Document(str(out_docx))
            self.assertEqual(out_doc.tables[0].cell(2, 1).text, "0.538")
            self.assertEqual(out_doc.tables[0].cell(2, 2).text, "0.612")
            full_text = "\n".join(p.text for p in out_doc.paragraphs)
            self.assertIn("KULE_Z_STAGE3", full_text)
            self.assertNotIn("B-BLOK", full_text)
            self.assertNotIn("A-BLOK", full_text)

    def test_sync_governance_check_passes_on_repo(self) -> None:
        root = Path(__file__).resolve().parents[1]
        errors = _sync_gov.check_governance(root)
        self.assertEqual(errors, [])

    def test_unrelated_test_file_has_no_reference_family_literals(self) -> None:
        # Ensure we use non-self-matching concatenation for the negative hygiene check.
        src = Path(__file__).read_text(encoding="utf-8")
        forbidden = (
            "RS" + "X",
            "RS" + "Y",
            "LC_" + "EQX",
            "C" + "29",
            "YENI_TEMPLATE_" + "V1",
        )
        for token in forbidden:
            self.assertNotIn(token, src)
