"""Regression tests for reporting.py Split 5 (reporting_summary_sections.py)."""
from __future__ import annotations

from pathlib import Path
import unittest

from tbdy_next import reporting, reporting_summary_sections

_SPLIT5_SYMBOLS = (
    "_faz3_beam_and_c29_tables",
    "_preflight_audit_section",
    "_column_axial_html",
    "_column_pmm_html",
)


class ReportingSplit5Tests(unittest.TestCase):
    def test_all_4_symbols_reexported_with_identity(self) -> None:
        self.assertEqual(tuple(reporting_summary_sections.__all__), _SPLIT5_SYMBOLS)
        for name in _SPLIT5_SYMBOLS:
            with self.subTest(symbol=name):
                self.assertIs(
                    getattr(reporting, name),
                    getattr(reporting_summary_sections, name),
                )

    def test_reporting_line_count_under_1720(self) -> None:
        reporting_path = Path(__file__).resolve().parents[1] / "src" / "tbdy_next" / "reporting.py"
        line_count = len(reporting_path.read_text(encoding="utf-8").splitlines())
        self.assertLess(line_count, 1720, f"reporting.py unexpectedly grew to {line_count} lines")

    def test_smoke_render_preflight_audit_section(self) -> None:
        html = reporting_summary_sections._preflight_audit_section(
            {
                "profile_id": "ETEX_<TEST>",
                "mode": "MODE_B_GENERAL",
                "scope": "upper",
                "gate_decision": "QUALIFIED_FOR_CALCULATION",
                "status_counts": {"PASS": 7},
                "checks": [
                    {
                        "id": "lock_units_generation",
                        "title": "Lock & Units",
                        "status": "PASS",
                        "reasons": [],
                    }
                ],
            }
        )
        self.assertIn("ETEX_&lt;TEST&gt;", html)
        self.assertNotIn("ETEX_<TEST>", html)
        self.assertIn("QUALIFIED_FOR_CALCULATION", html)


if __name__ == "__main__":
    unittest.main()
