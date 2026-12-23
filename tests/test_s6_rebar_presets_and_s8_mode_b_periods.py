"""Unit tests for named rebar presets and Mode B dominant modal period S8 projection."""
from __future__ import annotations

from pathlib import Path
import tempfile
from unittest import TestCase

import docx

from tbdy_next.engineering.rebar_presets import (
    SELECTION_ROLE,
    get_beam_preset,
    get_column_preset,
    list_rebar_presets,
)
from tbdy_next.engineering.rebar_selection import (
    normalize_beam_selection_policy,
    normalize_column_selection_policy,
)
from tbdy_next.reporting import _dominant_modal_periods
from tbdy_next.reporting_docx import render_docx_projection


class RebarPresetsTests(TestCase):
    def test_list_and_normalize_all_presets_with_fresh_copies(self) -> None:
        listing = list_rebar_presets()
        self.assertEqual(listing["selection_role"], SELECTION_ROLE)
        self.assertEqual(
            listing["beam_presets"],
            [
                "DEFAULT_BASELINE",
                "ETEX_REFERENCE_BEAM_16_10_100_2LEG",
                "ETEX_REFERENCE_BEAM_16_10_100_4LEG",
                "TBDY_DUCTILE_BEAM_16_10_80_4LEG",
            ],
        )
        self.assertEqual(
            listing["column_presets"],
            ["DEFAULT_BASELINE", "TBDY_DUCTILE_COLUMN_14_12_75"],
        )
        for pid in listing["beam_presets"]:
            pol = get_beam_preset(pid)
            self.assertEqual(normalize_beam_selection_policy(pol), pol)
            pol["stirrup_confinement"]["spacing_mm"] = 999.0
            self.assertNotEqual(get_beam_preset(pid)["stirrup_confinement"]["spacing_mm"], 999.0)
        for pid in listing["column_presets"]:
            pol = get_column_preset(pid)
            self.assertEqual(normalize_column_selection_policy(pol), pol)
            pol["allowed_longitudinal_diameters_mm"].append(32)
            self.assertNotIn(32, get_column_preset(pid)["allowed_longitudinal_diameters_mm"])

    def test_spacing_differences_vs_tbdy_7_4_4_3(self) -> None:
        default_p = get_beam_preset("DEFAULT_BASELINE")
        etex_4 = get_beam_preset("ETEX_REFERENCE_BEAM_16_10_100_4LEG")
        tbdy_80 = get_beam_preset("TBDY_DUCTILE_BEAM_16_10_80_4LEG")
        # 8 * 12 = 96 < 100 (violates confinement:spacing_ok), whereas 8 * 16 = 128 >= 100 >= 80
        self.assertLess(8 * default_p["top_continuous"]["diameter_mm"], default_p["stirrup_confinement"]["spacing_mm"])
        self.assertGreaterEqual(8 * etex_4["top_continuous"]["diameter_mm"], etex_4["stirrup_confinement"]["spacing_mm"])
        self.assertGreaterEqual(8 * tbdy_80["top_continuous"]["diameter_mm"], tbdy_80["stirrup_confinement"]["spacing_mm"])
        self.assertEqual(etex_4["stirrup_confinement"]["legs"], 4)
        self.assertEqual(tbdy_80["stirrup_confinement"]["spacing_mm"], 80.0)

    def test_unknown_or_non_string_preset_fails_closed(self) -> None:
        for bad in ("MISSING_PRESET", "", None, 123):
            with self.assertRaisesRegex(ValueError, "UNKNOWN_REBAR_PRESET"):
                get_beam_preset(bad)  # type: ignore[arg-type]
            with self.assertRaisesRegex(ValueError, "UNKNOWN_REBAR_PRESET"):
                get_column_preset(bad)  # type: ignore[arg-type]


class DominantModalPeriodsAndDocxTests(TestCase):
    def test_dominant_modal_periods_selects_max_ux_uy_and_fails_closed(self) -> None:
        source = {
            "analysis_sources": {
                "tables": {
                    "Modal Periods And Frequencies": {
                        "status": "CAPTURED",
                        "rows": [
                            {"Case": "Modal", "Mode": "1", "Period": "0.522"},
                            {"Case": "Modal", "Mode": "2", "Period": "0.485"},
                            {"Case": "Modal", "Mode": "3", "Period": "0.410"},
                        ],
                    }
                }
            },
            "table": {
                "rows": [
                    {"Case": "Modal", "Mode": "1", "UX": "0.02", "UY": "0.61"},
                    {"Case": "Modal", "Mode": "2", "UX": "0.55", "UY": "0.04"},
                    {"Case": "Modal", "Mode": "3", "UX": "0.10", "UY": "0.01"},
                ]
            },
        }
        dom = _dominant_modal_periods(source, {"case": "Modal"})
        assert dom is not None
        self.assertEqual(dom["x"]["mode"], 2)
        self.assertAlmostEqual(dom["x"]["period_s"], 0.485)
        self.assertEqual(dom["y"]["mode"], 1)
        self.assertAlmostEqual(dom["y"]["period_s"], 0.522)

        # Fail-closed checks
        self.assertIsNone(_dominant_modal_periods({}, {"case": "Modal"}))
        bad_period = {
            **source,
            "analysis_sources": {
                "tables": {
                    "Modal Periods And Frequencies": {
                        "status": "CAPTURED",
                        "rows": [{"Case": "Modal", "Mode": "1", "Period": "nan"}],
                    }
                }
            },
        }
        self.assertIsNone(_dominant_modal_periods(bad_period, {"case": "Modal"}))
        mismatch_case = _dominant_modal_periods(source, {"case": "OtherModal"})
        self.assertIsNone(mismatch_case)

    def test_docx_uses_dominant_modal_periods_fallback_and_preserves_period_table_priority(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmpl = Path(tmp) / "tmpl.docx"
            doc = docx.Document()
            t = doc.add_table(rows=3, cols=3)
            t.cell(0, 0).text = "Parametre"
            t.cell(0, 1).text = "X"
            t.cell(0, 2).text = "Y"
            t.cell(1, 0).text = "Toplam Deprem Yükü (Vt)"
            t.cell(2, 0).text = "Hakim Titreşim Periyodu (T)"
            t.cell(2, 1).text = "[Henüz Çözüm Yok]"
            t.cell(2, 2).text = "[Henüz Çözüm Yok]"
            doc.save(str(tmpl))

            # Mode B: no period_table, dominant_modal_periods present
            summary_b = {
                "run_id": "RUN-B",
                "model": "A-BLOK_E226_R1.EDB",
                "seismic_and_modal": {
                    "dominant_modal_periods": {
                        "x": {"mode": 2, "period_s": 0.4852, "ux_ratio": 0.55},
                        "y": {"mode": 1, "period_s": 0.5221, "uy_ratio": 0.61},
                    }
                },
                "global_behavior": {
                    "drifts_periods_diaphragm": {
                        "drift_rows": [{"direction": "X", "effective_drift_ratio": 0.012}]
                    },
                    "storey_theta": {"rows": [["+4.50", "SPECX/X", "", "", "", "", "0.0081", "0.0857"]]},
                },
                "engineering_release": "NOT_READY",
                "formal_compliance": "NOT_PROVEN",
            }
            out_b = Path(tmp) / "out_b.docx"
            rep_b = render_docx_projection(summary_b, tmpl, out_b)
            self.assertIn("dynamic_analysis", rep_b["tables_populated"])
            self.assertIn("preflight_and_sealed_summary", rep_b["tables_populated"])
            doc_b = docx.Document(str(out_b))
            self.assertEqual(doc_b.tables[0].cell(2, 1).text, "0.485")
            self.assertEqual(doc_b.tables[0].cell(2, 2).text, "0.522")
            appended_text = "\n".join(c.text for r in doc_b.tables[1].rows for c in r.cells)
            self.assertIn("0.485 / 0.522", appended_text)
            self.assertIn("0.012000 / —", appended_text)
            self.assertIn("0.008100 / —", appended_text)

            # Mode A: period_table takes precedence over dominant_modal_periods
            summary_a = {
                **summary_b,
                "global_behavior": {
                    "drifts_periods_diaphragm": {
                        "period_table": {
                            "rows": [
                                ["X", "Modal", "1", "0.612"],
                                ["Y", "Modal", "2", "0.734"],
                            ]
                        }
                    }
                },
            }
            out_a = Path(tmp) / "out_a.docx"
            render_docx_projection(summary_a, tmpl, out_a)
            doc_a = docx.Document(str(out_a))
            self.assertEqual(doc_a.tables[0].cell(2, 1).text, "0.612")
            self.assertEqual(doc_a.tables[0].cell(2, 2).text, "0.734")
