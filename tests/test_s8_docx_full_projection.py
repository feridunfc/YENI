"""Tests for Milestone C (S8 Dynamic Word Report Full Projection v1)."""
from __future__ import annotations

import importlib.util
import inspect
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tbdy_next.engineering import g2_contract

HAS_DOCX = importlib.util.find_spec("docx") is not None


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


def _mode_b_summary() -> dict:
    return {
        "run_id": "RUN-modeb-123",
        "model": "C:\\tmp\\B-BLOK_E226_R1.EDB",
        "engineering_release": "NOT_READY",
        "formal_compliance": "NOT_PROVEN",
        "provenance": {"results_sha256": "a" * 64},
        "preflight_model_audit": {
            "profile_id": "ETEX_TBDY2018_SINGLE_STAGE_V1",
            "gate_decision": "QUALIFIED_FOR_CALCULATION",
            "status_counts": {"PASS": 7},
            "result_sha256": "b" * 64,
        },
        "seismic_and_modal": {
            "seismic_params": [{"key": "HN", "value": 19.65}],
            "modal": {"rows": [["38", "0.96", "0.02", "95.88", "96.21", "—", "X"]]},
        },
        "global_behavior": {
            "modal_note": "Case Modal, 50 modes. Required mode count = 38.",
            "storey_shears": {"rows": [
                {"story": "+0.00", "v_modal_x_kn": "22470.0584", "v_modal_y_kn": "21455.8713"},
            ]},
            "modal_base_shear_scaling": {"status": "", "directions": []},
            "drifts_periods_diaphragm": {
                "period_table": {"rows": []},
                "drift_rows": [
                    {"story": "+14.5", "direction": "X", "height_m": 5.5, "delta_mm": 13.805, "effective_drift_ratio": 0.011713, "ratio_0008": 1.464},
                    {"story": "+14.5", "direction": "Y", "height_m": 5.5, "delta_mm": 15.9885, "effective_drift_ratio": 0.013566, "ratio_0008": 1.696},
                ],
            },
            "storey_theta": {"rows": [
                ["+4.50", "SPECX_UST / X", "6.700", "100000", "19780", "4.500", "0.008068", "0.08571429", "—", "—"],
                ["+4.50", "SPECY_UST / Y", "7.100", "100000", "18608", "4.500", "0.008283", "0.08571429", "—", "—"],
            ]},
        },
        "irregularities": {
            "a1": {"max_eta_bi": 1.912, "observed_count": 6, "total_count": 8},
            "b1": {"eta_ci_min": 1.1275, "status": "DÜZENSİZLİK YOK (≥0.80)"},
            "b2": {"threshold_exceeded_comparisons": 2, "evaluated_count": 8, "items": [{"eta_ki_candidate": "2.415"}]},
        },
    }


@unittest.skipUnless(HAS_DOCX, "optional docx-report dependency not installed")
class S8DocxFullProjectionTests(unittest.TestCase):
    def test_mode_b_populates_all_available_tables_and_keeps_missing_visible(self):
        import docx
        from tbdy_next.reporting_docx import render_docx_projection

        with TemporaryDirectory() as tmp:
            tpl = _build_synthetic_s8_template(Path(tmp) / "tpl.docx")
            before = tpl.read_bytes()
            out = Path(tmp) / "out.docx"
            report = render_docx_projection(_mode_b_summary(), tpl, out)

            # Template must stay byte-identical.
            self.assertEqual(tpl.read_bytes(), before)
            self.assertEqual(report["filled"]["[PROJE ADI]"], "B-BLOK_E226_R1")
            self.assertEqual(report["filled"]["[PROJE NO]"], "RUN-modeb-123")
            self.assertEqual(report["filled"]["[X.XX]"], "19.65")
            self.assertIn("dynamic_analysis", report["tables_populated"])
            self.assertIn("irregularities", report["tables_populated"])
            self.assertIn("story_drifts", report["tables_populated"])
            self.assertIn("second_order_pdelta", report["tables_populated"])
            self.assertIn("preflight_and_sealed_summary", report["tables_populated"])
            self.assertNotIn("base_shear_beta", report["tables_populated"])

            doc = docx.Document(str(out))
            # T0 identity/HN filled, LAT/LON still visible.
            self.assertEqual(doc.tables[0].cell(5, 1).text, "19.65 m")
            self.assertIn("[LAT]", doc.tables[0].cell(4, 1).text)
            # Dynamic table filled, T stays visibly unfilled when absent.
            self.assertEqual(doc.tables[1].cell(1, 1).text, "22470.06")
            self.assertEqual(doc.tables[1].cell(2, 1).text, "[Henüz Çözüm Yok]")
            self.assertEqual(doc.tables[1].cell(3, 1).text, "95.88")
            self.assertEqual(doc.tables[1].cell(4, 1).text, "38")
            # Beta table untouched (3 markers).
            self.assertEqual(doc.tables[2].cell(1, 1).text, "[Henüz Çözüm Yok]")
            # Irregularities filled.
            self.assertEqual(doc.tables[3].cell(1, 2).text, "1.912")
            self.assertEqual(doc.tables[3].cell(2, 2).text, "1.127")
            self.assertEqual(doc.tables[3].cell(3, 2).text, "2.415")
            # Drift + P-Delta filled.
            self.assertEqual(doc.tables[4].cell(1, 0).text, "+14.5")
            self.assertEqual(doc.tables[4].cell(1, 3).text, "5500")
            self.assertEqual(doc.tables[4].cell(1, 6).text, "> 0.008 (İnceleme)")
            self.assertEqual(doc.tables[5].cell(1, 2).text, "0.008068")
            # Appended preflight summary table present.
            self.assertIn("QUALIFIED_FOR_CALCULATION", doc.tables[6].cell(2, 1).text)
            self.assertIn("[Eklenecek]", doc.paragraphs[0].text)
            self.assertEqual(report["unfilled"]["[Henüz Çözüm Yok]"], 5)  # 2 T + 3 beta

    def test_mode_a_beta_and_periods_populated(self):
        import docx
        from tbdy_next.reporting_docx import render_docx_projection

        summary = _mode_b_summary()
        summary["global_behavior"]["modal_base_shear_scaling"] = {
            "status": "WITHIN_LIMIT",
            "directions": [
                {"axis": "X", "modal_to_equivalent_ratio": "0.909630"},
                {"axis": "Y", "modal_to_equivalent_ratio": "0.903485"},
            ],
        }
        summary["global_behavior"]["drifts_periods_diaphragm"]["period_table"] = {
            "rows": [
                ["X", "Modal", "2", "0.543"],
                ["Y", "Modal", "1", "0.547"],
            ]
        }
        summary["columns"] = {"expected_count": 260, "status_counts": {"conditional": 43, "hold": 212, "failed": 5}}
        with TemporaryDirectory() as tmp:
            tpl = _build_synthetic_s8_template(Path(tmp) / "tpl.docx")
            out = Path(tmp) / "out.docx"
            report = render_docx_projection(summary, tpl, out)
            self.assertIn("base_shear_beta", report["tables_populated"])
            self.assertEqual(report["unfilled"].get("[Henüz Çözüm Yok]", 0), 0)
            doc = docx.Document(str(out))
            self.assertEqual(doc.tables[1].cell(2, 1).text, "0.543")
            self.assertEqual(doc.tables[1].cell(2, 2).text, "0.547")
            self.assertEqual(doc.tables[2].cell(1, 1).text, "0.9096")
            self.assertEqual(doc.tables[2].cell(1, 4).text, "WITHIN_LIMIT")


class MilestoneCG2UnaffectedTests(unittest.TestCase):
    def test_reporting_docx_outside_g2_fingerprint_list(self):
        self.assertNotIn("reporting_docx.py", inspect.getsource(g2_contract.frame_implementation_sha256))


if __name__ == "__main__":
    unittest.main()
