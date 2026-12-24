"""Regression tests for reporting.py Split 6 (reporting_legacy.py)."""
from __future__ import annotations

from pathlib import Path
import unittest

from tbdy_next import reporting, reporting_legacy

_SPLIT6_SYMBOLS = (
    "_vs05_check_inventory",
    "_vs05_summary_row",
    "_build_legacy_report",
)


class ReportingSplit6Tests(unittest.TestCase):
    def test_all_3_symbols_reexported_with_identity(self) -> None:
        self.assertEqual(tuple(reporting_legacy.__all__), _SPLIT6_SYMBOLS)
        for name in _SPLIT6_SYMBOLS:
            with self.subTest(symbol=name):
                self.assertIs(getattr(reporting, name), getattr(reporting_legacy, name))

    def test_reporting_line_count_under_1400(self) -> None:
        reporting_path = Path(__file__).resolve().parents[1] / "src" / "tbdy_next" / "reporting.py"
        line_count = len(reporting_path.read_text(encoding="utf-8").splitlines())
        self.assertLess(line_count, 1400, f"reporting.py unexpectedly grew to {line_count} lines")

    def test_smoke_vs05_summary_and_inventory(self) -> None:
        row = reporting_legacy._vs05_summary_row(
            {
                "check_id": "STORY_DRIFT",
                "status": "NUMERIC_SOURCE_OBSERVED",
                "expected_story_case_direction_count": 8,
                "evaluated_story_case_direction_count": 8,
            }
        )
        self.assertEqual(row["check_id"], "STORY_DRIFT")
        inv = reporting_legacy._vs05_check_inventory([], None)
        self.assertEqual(inv, {"entries": [], "count": 0})


if __name__ == "__main__":
    unittest.main()
