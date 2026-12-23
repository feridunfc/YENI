"""Regression tests for reporting.py Split 3 (reporting_frame_sections.py)."""
from __future__ import annotations

from pathlib import Path
import unittest

from tbdy_next import reporting, reporting_frame_sections

_SPLIT3_SYMBOLS = (
    "_column_candidate_schedule_html",
    "_column_gates_html",
    "_recorded_capacity_shear_html",
    "_recorded_joint_calculations_html",
    "_column_r10_html",
    "_beam_r10_html",
    "_transition_design_html",
    "_coupled_transition_html",
    "_column_slenderness_html",
    "_adopted_second_order_html",
    "_alpha_feedback_html",
    "_recorded_static_pmm_html",
    "_column_r14_r15_html",
    "_analysis_setup_html",
    "build_column_127_gate_html",
    "_native_demand_sources_html",
    "_mixed_components_html",
)


class ReportingSplit3Tests(unittest.TestCase):
    def test_all_17_symbols_reexported_with_identity(self) -> None:
        self.assertEqual(tuple(reporting_frame_sections.__all__), _SPLIT3_SYMBOLS)
        for name in _SPLIT3_SYMBOLS:
            with self.subTest(symbol=name):
                self.assertIs(
                    getattr(reporting, name),
                    getattr(reporting_frame_sections, name),
                )

    def test_reporting_line_count_under_2900(self) -> None:
        reporting_path = Path(__file__).resolve().parents[1] / "src" / "tbdy_next" / "reporting.py"
        line_count = len(reporting_path.read_text(encoding="utf-8").splitlines())
        self.assertLess(line_count, 2900, f"reporting.py unexpectedly grew to {line_count} lines")

    def test_smoke_render_column_candidate_schedule_html(self) -> None:
        html = reporting_frame_sections._column_candidate_schedule_html(
            {
                "bound_column_count": 2,
                "expected_column_count": 2,
                "rows": [
                    {
                        "story": "S1",
                        "label": "C1<test>",
                        "member_id": "101",
                        "section": "COL_40X60",
                        "bar_count": 12,
                        "diameter_mm": 16,
                        "tie_diameter_mm": 10,
                        "confinement_spacing_mm": 75,
                        "midspan_spacing_mm": 150,
                        "binding_status": "BOUND",
                        "selection_status": "CANDIDATE",
                    }
                ],
            }
        )
        self.assertIn('id="column-candidate-schedule"', html)
        self.assertIn("2/2 columns bound in the same run.", html)
        self.assertIn("C1&lt;test&gt;", html)
        self.assertNotIn("C1<test>", html)

    def test_smoke_render_mixed_components_html(self) -> None:
        html = reporting_frame_sections._mixed_components_html(
            {
                "status": "MIXED_COMPONENTS_RECORDED",
                "replay_status": "REPLAY_NOT_RUN",
                "expected_pair_count": 1,
                "sha256": "abc<123>",
                "rows": [
                    {
                        "member_id": "201",
                        "combination": "EQ<X>",
                        "status": "HOLD",
                        "required_cut_count": 2,
                        "expected_cut_count": 2,
                        "cuts": [],
                        "reason_codes": ["MISSING_SIGN"],
                    }
                ],
            }
        )
        self.assertIn("Recorded mixed/spectral scalar intervals", html)
        self.assertIn("abc&lt;123&gt;", html)
        self.assertIn("EQ&lt;X&gt;", html)
        self.assertNotIn("EQ<X>", html)


if __name__ == "__main__":
    unittest.main()
