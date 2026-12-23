"""Regression tests for ETABS 23.2 shell/AxisAngle hardening and reporting.py Split 4."""
from __future__ import annotations

from pathlib import Path
import unittest

from tbdy_next import reporting, reporting_tables
from tbdy_next.engineering.basement_pier_geometry import no_shell_translation
from tbdy_next.engineering.slab_thickness import _records

_SPLIT4_SYMBOLS = (
    "_column_candidate_schedule",
    "_modal_mass_table",
    "_equivalent_period_table",
    "_raft_punching_tables",
    "_raft_contact_table",
    "_slab_thickness_table",
    "_slab_flexure_table",
    "_slab_serviceability_table",
    "_beam_serviceability_table",
    "_diaphragm_transfer_table",
    "_floor_opening_table",
    "_floor_projection_table",
    "_vertical_support_table",
    "_equivalent_storey_tables",
    "_beam_end_table",
    "_beam_span_tables",
    "_storey_theta_table",
    "_storey_weight_table",
    "_project_seismic_axial_table",
    "_project_member_drift_table",
    "project_storey_drift_table",
    "_drift_reference_table",
)


class Etabs232HardeningTests(unittest.TestCase):
    def test_no_shell_translation_positive_variants(self) -> None:
        fields = ("Offset1", "Offset2", "Offset3")
        self.assertTrue(no_shell_translation({"CoordSys": "None", "Offset1": "None", "Offset2": "", "Offset3": "None"}, fields))
        self.assertTrue(no_shell_translation({"CoordSys": "Global", "Offset1": "0", "Offset2": "0.0", "Offset3": "0"}, fields))
        self.assertTrue(no_shell_translation({"CoordSys": "Global", "Offset1": "None"}, ()))

    def test_no_shell_translation_fail_closed_negative_variants(self) -> None:
        fields = ("Offset1", "Offset2", "Offset3")
        # Non-zero numeric offset with CoordSys == "None" must still fail closed
        self.assertFalse(no_shell_translation({"CoordSys": "None", "Offset1": "0.05", "Offset2": "None", "Offset3": "None"}, fields))
        with self.assertRaisesRegex(ValueError, "INVALID_SOURCE_NUMBER:Offset2"):
            no_shell_translation({"CoordSys": "None", "Offset1": "0", "Offset2": "None", "Offset3": "None"}, fields)
        self.assertFalse(no_shell_translation({"CoordSys": "None", "Offset1": "0.05", "Offset2": "0", "Offset3": "0"}, fields))
        # CoordSys == "Global" or missing CoordSys with "None" offset MUST raise
        with self.assertRaisesRegex(ValueError, "INVALID_SOURCE_NUMBER:Offset1"):
            no_shell_translation({"CoordSys": "Global", "Offset1": "None", "Offset2": "None", "Offset3": "None"}, fields)
        with self.assertRaisesRegex(ValueError, "INVALID_SOURCE_NUMBER:Offset1"):
            no_shell_translation({"Offset1": "None", "Offset2": "None", "Offset3": "None"}, fields)
        with self.assertRaisesRegex(ValueError, "INVALID_SOURCE_NUMBER:Offset2"):
            no_shell_translation({"CoordSys": "Global", "Offset1": "0", "Offset2": "bad", "Offset3": "0"}, fields)

    def test_slab_thickness_frame_assignments_without_axis_angle(self) -> None:
        tables = {
            "FRAME_ASSIGNMENTS": {
                "status": "CAPTURED",
                "fields": ["UniqueName", "Label", "Story", "Type", "AnalysisSect"],
                "rows": [
                    {"UniqueName": "1", "Label": "B1", "Story": "S1", "Type": "Beam", "AnalysisSect": "B30x60"},
                ],
                "row_count": 1,
                "field_metadata": {
                    "status": "OK",
                    "field_keys": ["UniqueName", "Label", "Story", "Type", "AnalysisSect"],
                    "units_by_field": {"AxisAngle": "deg"},
                },
            }
        }
        rows = _records(tables, "FRAME_ASSIGNMENTS", "UniqueName Label Story Type AnalysisSect")
        self.assertEqual(len(rows), 1)
        self.assertNotIn("AxisAngle", rows[0])
        self.assertIn(rows[0].get("AxisAngle"), (None, "", "None"))

    def test_basement_pier_geometry_omitted_axis_angle_safe_get(self) -> None:
        src = (Path(__file__).resolve().parents[1] / "src" / "tbdy_next" / "engineering" / "basement_pier_geometry.py").read_text(encoding="utf-8")
        self.assertIn('angle = angles[col].get("AxisAngle")', src)
        self.assertNotIn('angle = angles[col]["AxisAngle"]', src)


class ReportingSplit4Tests(unittest.TestCase):
    def test_all_22_symbols_reexported_with_identity(self) -> None:
        self.assertEqual(tuple(reporting_tables.__all__), _SPLIT4_SYMBOLS)
        for name in _SPLIT4_SYMBOLS:
            with self.subTest(symbol=name):
                self.assertIs(getattr(reporting, name), getattr(reporting_tables, name))

    def test_reporting_line_count_under_2050(self) -> None:
        reporting_path = Path(__file__).resolve().parents[1] / "src" / "tbdy_next" / "reporting.py"
        line_count = len(reporting_path.read_text(encoding="utf-8").splitlines())
        self.assertLess(line_count, 2050, f"reporting.py unexpectedly grew to {line_count} lines")

    def test_smoke_render_modal_mass_and_slab_thickness_tables(self) -> None:
        modal = reporting_tables._modal_mass_table(
            {"case": "Modal", "required_ratio": "0.95", "first_95_mode_x": 1, "first_95_mode_y": 1, "governing_mode_count": 1, "significant_modes_x": [1], "significant_modes_y": [1]},
            {"rows": [{"Case": "Modal", "Mode": "1", "Period": "0.5", "UX": "0.7", "UY": "0.1", "RZ": "0.0", "SumUX": "0.7", "SumUY": "0.1", "SumRZ": "0.0"}]},
        )
        self.assertIn("rows", modal)
        slab = reporting_tables._slab_thickness_table({"rows": [], "expected": 0, "evaluated": 0, "counts": {}})
        self.assertIn("title", slab)


if __name__ == "__main__":
    unittest.main()
