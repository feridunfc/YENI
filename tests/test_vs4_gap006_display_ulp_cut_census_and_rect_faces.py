"""Focused tests for Vertical Slice #4 (GAP-006):
- Exact ETABS 4/5/6-decimal display half-ULP rounding bound for cut census
- Strict 1-to-1 cut matching & fail-closed rejection of real shifts (>=0.2 mm)
- Rectangular & rotated-grid beam-column face binding in confinement_regions
"""
from __future__ import annotations

import math
import unittest

from tbdy_next.engineering.column_pmm import (
    _display_half_ulp_m,
    _required_cut_coverage,
    bind_configured_output_cuts,
)
from tbdy_next.engineering.confinement_regions import _beam, _column_half_width_along_beam


class TestVs4Gap006DisplayUlpCutCensusAndRectFaces(unittest.TestCase):
    def test_display_half_ulp_m_only_applies_to_4_5_6_decimals(self):
        self.assertEqual(_display_half_ulp_m("4.5"), 0.0)
        self.assertEqual(_display_half_ulp_m("0.7"), 0.0)
        self.assertEqual(_display_half_ulp_m("0"), 0.0)
        self.assertEqual(_display_half_ulp_m(None), 0.0)
        self.assertEqual(_display_half_ulp_m(True), 0.0)
        self.assertAlmostEqual(_display_half_ulp_m("2.1686"), 5e-5, places=12)
        self.assertAlmostEqual(_display_half_ulp_m("0.4491"), 5e-5, places=12)
        self.assertAlmostEqual(_display_half_ulp_m("1.54993"), 5e-6, places=12)
        self.assertAlmostEqual(_display_half_ulp_m("0.59999"), 5e-6, places=12)
        self.assertAlmostEqual(_display_half_ulp_m("1.123456"), 5e-7, places=12)

    def test_cut_census_accepts_display_rounding_and_rejects_real_shift(self):
        from tbdy_next.engineering.column_r10_live import END_OFFSETS
        from test_r03_analysis_setup import capture_table
        from test_r08_local_live import _r08_local_fixture

        # Case 1: 5-decimal OffsetJ='0.59999' (L='2.8') vs native double 2.200006
        source, _, _, _ = _r08_local_fixture()
        source["geometry_capture"]["schema"] = "tbdy.next.geometry.capture.v2"
        cc = source["geometry_capture"]["tables"]["COLUMN_CONNECTIVITY"]
        cc["field_metadata"]["table_version"] = 1
        cc["rows"][0]["Length"] = "2.8"
        offsets = capture_table(END_OFFSETS, ["UniqueName", "Story", "OffsetI", "OffsetJ"], [("127", "+4.50", "0", "0.59999")])
        offsets["field_metadata"].update(table_version=1)
        offsets["field_metadata"]["units_by_field"].update(OffsetI="m", OffsetJ="m")
        source["column_axial"]["r10_source"] = {
            "schema": "tbdy.next.r10-live-source.v1",
            "units_before": 6,
            "units_after": 6,
            "model_locked_before": True,
            "model_locked_after": True,
            "table_reads": {END_OFFSETS: offsets},
        }
        mesh = {"127": {"expected_analysis_element_ids": ["127"], "single_element_end_joints": ["1044", "412"],
                        "station_assignment": {"Story": "+4.50", "StationOpt": "Min Stations", "MinStations": "3", "MaxSpacing": "None"}}}
        grid5 = bind_configured_output_cuts(source, mesh)["127"]
        self.assertAlmostEqual(grid5["display_rounding_m"], 5e-6, places=12)
        nat5 = [("127", x, "127", x) for x in (0.0, 1.100003, 2.200006)]
        self.assertTrue(_required_cut_coverage(nat5, grid5)["exact_cut_census"])

        # Case 2: 4-decimal L='2.1686', OffsetJ='0.4491' vs native double 1.719465
        cc["rows"][0]["Length"] = "2.1686"
        offsets["rows"][0]["OffsetJ"] = "0.4491"
        grid4 = bind_configured_output_cuts(source, mesh)["127"]
        self.assertAlmostEqual(grid4["display_rounding_m"], 1e-4, places=12)
        nat4 = [("127", x, "127", x) for x in (0.0, 0.859733, 1.719465)]
        self.assertTrue(_required_cut_coverage(nat4, grid4)["exact_cut_census"])

        # Fail-closed: genuine 0.2 mm (0.0002 m) and 1 mm shifts MUST fail even with 4-decimal inputs
        shifted_02 = [("127", x, "127", x) for x in (0.0, 0.859733, 1.719665)]
        self.assertFalse(_required_cut_coverage(shifted_02, grid4)["exact_cut_census"])
        shifted_1 = [("127", x, "127", x) for x in (0.0, 0.859733, 1.720465)]
        self.assertFalse(_required_cut_coverage(shifted_1, grid4)["exact_cut_census"])

        # Exact-decimal Mode A inputs omit display_rounding_m
        cc["rows"][0]["Length"] = "4.5"
        offsets["rows"][0]["OffsetJ"] = "0.7"
        grid_exact = bind_configured_output_cuts(source, mesh)["127"]
        self.assertNotIn("display_rounding_m", grid_exact)

    def test_rectangular_and_rotated_column_face_binding(self):
        # Unrotated rectangular column [t2=400, t3=1800] -> t2 along local-2 (Y), wait verified CSI convention:
        # In test_vs4: e2=(cos(0), sin(0))=(1,0), e3=(0,1) => t2=400 along e2 (X), t3=1800 along e3 (Y)
        col_geom = {
            "C1": (400.0, 1800.0, 0.0),
            "C2": (500.0, 800.0, 13.6),
        }
        self.assertAlmostEqual(_column_half_width_along_beam(col_geom, "C1", 1.0, 0.0), 200.0, places=9)
        self.assertAlmostEqual(_column_half_width_along_beam(col_geom, "C1", 0.0, 1.0), 900.0, places=9)
        self.assertIsNone(_column_half_width_along_beam(col_geom, "C1", math.sqrt(0.5), math.sqrt(0.5)))

        rad = math.radians(13.6)
        self.assertAlmostEqual(_column_half_width_along_beam(col_geom, "C2", math.cos(rad), math.sin(rad)), 250.0, places=9)
        self.assertAlmostEqual(_column_half_width_along_beam(col_geom, "C2", -math.sin(rad), math.cos(rad)), 400.0, places=9)
        self.assertIsNone(_column_half_width_along_beam(col_geom, "C2", math.cos(math.radians(45)), math.sin(math.radians(45))))

        # End-to-end _beam face basis check on rotated column
        beam_rec = {
            "member_id": "B1",
            "point_i": "P1",
            "point_j": "P2",
            "width_mm": 300.0,
            "length_mm": 5000.0,
            "clear_span_mm": 4500.0,
            "horizontal_local2_up": True,
            "end_offsets_mm": {"I": 250.0, "J": 250.0},
            "engineer_stirrups": {
                "effective_depth_mm": 550.0,
                "confinement": {"label": "Φ8/100", "legs": 2, "spacing_mm": 100.0, "diameter_mm": 8, "tbdy_spacing_limit_mm": 100.0, "zone_length_mm": 1200.0},
                "span": {"label": "Φ8/200", "legs": 2, "spacing_mm": 200.0, "diameter_mm": 8},
            },
            "ends": {
                "I": {"target_station_m": 0.25},
                "J": {"target_station_m": 4.75},
            },
            "selected_design": {"status": "CONDITIONAL_DESIGN_CALCULATED"},
        }
        xyz = {
            "P1": (0.0, 0.0, 3.0),
            "P2": (5.0 * math.cos(rad), 5.0 * math.sin(rad), 3.0),
        }
        centered = {"B1": "10 (Centroid)"}
        out = _beam(beam_rec, {"P1": {"C2"}, "P2": {"C2"}}, col_geom, xyz, centered)
        self.assertEqual(out["faces"]["I"]["basis"], "COLUMN_JOINT_AND_NATIVE_FACE_CUT")
        self.assertEqual(out["faces"]["J"]["basis"], "COLUMN_JOINT_AND_NATIVE_FACE_CUT")
        self.assertAlmostEqual(out["faces"]["I"]["column_half_widths_mm"][0], 250.0, places=9)


if __name__ == "__main__":
    unittest.main()
