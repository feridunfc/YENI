"""Tests for vertical planar trapezoidal wall checks and reporting_wall_and_joint_tables split."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase, mock

from tbdy_next import reporting, reporting_wall_and_joint_tables
from tbdy_next.wall_modal_capture import _is_vertical_planar_wall, wall_cut_plan


def _trapezoid_source(pts_dict: dict[str, tuple[float, float, float]], *, wall_uid: str = "458") -> dict:
    point_rows = [{"UniqueName": k, "X": str(v[0]), "Y": str(v[1]), "Z": str(v[2])} for k, v in pts_dict.items()]
    return {
        "vs06_b1_geometry_source": {
            "table_reads": {
                "Point Object Connectivity": {"rows": point_rows},
                "Wall Object Connectivity": {
                    "rows": [
                        {
                            "UniqueName": wall_uid,
                            "Story": "0",
                            "UniquePt1": "1",
                            "UniquePt2": "2",
                            "UniquePt3": "3",
                            "UniquePt4": "4",
                        }
                    ]
                },
            }
        },
        "column_axial": {
            "r10_source": {
                "table_reads": {
                    "Objects and Elements - Joints": {
                        "rows": [
                            {"ElmName": "j1", "GlobalX": str(pts_dict["1"][0]), "GlobalY": str(pts_dict["1"][1]), "GlobalZ": str(pts_dict["1"][2])},
                            {"ElmName": "j2", "GlobalX": str(pts_dict["2"][0]), "GlobalY": str(pts_dict["2"][1]), "GlobalZ": str(pts_dict["2"][2])},
                            {"ElmName": "j3", "GlobalX": str(pts_dict["3"][0]), "GlobalY": str(pts_dict["3"][1]), "GlobalZ": str(pts_dict["3"][2])},
                            {"ElmName": "j4", "GlobalX": str(pts_dict["4"][0]), "GlobalY": str(pts_dict["4"][1]), "GlobalZ": str(pts_dict["4"][2])},
                        ]
                    },
                    "Objects and Elements - Areas": {
                        "rows": [
                            {
                                "ObjType": "Wall",
                                "ObjName": wall_uid,
                                "ElmName": "a1",
                                "ElmJt1": "j1",
                                "ElmJt2": "j2",
                                "ElmJt3": "j3",
                                "ElmJt4": "j4",
                            }
                        ]
                    },
                }
            }
        },
        "vs04_basis_probe": {},
    }


class VerticalPlanarWallTests(TestCase):
    def test_accepts_rectangular_and_a_blok_trapezoidal_walls(self) -> None:
        # Standard vertical rectangular wall
        self.assertTrue(_is_vertical_planar_wall((0.0, 0.0, -5.0), (4.0, 0.0, -5.0), (4.0, 0.0, 0.0), (0.0, 0.0, 0.0)))
        # A-BLOK W44 (10 cm taper along Y at x=51.0)
        w44 = {"1": (51.0, 11.5, -5.15), "2": (51.0, 15.2, -5.15), "3": (51.0, 15.1, 0.0), "4": (51.0, 11.5, 0.0)}
        self.assertTrue(_is_vertical_planar_wall(w44["1"], w44["2"], w44["3"], w44["4"]))
        # A-BLOK W50 (20 cm taper along X at y=0.0)
        w50 = {"1": (0.0, 0.0, -5.15), "2": (3.0, 0.0, -5.15), "3": (2.8, 0.0, 0.0), "4": (0.0, 0.0, 0.0)}
        self.assertTrue(_is_vertical_planar_wall(w50["1"], w50["2"], w50["3"], w50["4"]))

        fake_level = [SimpleNamespace(story="0", elevation_m=0.0, height_m=5.15)]
        with mock.patch("tbdy_next.wall_modal_capture.read_story_levels", return_value=(fake_level, None)):
            plans, _ = wall_cut_plan(_trapezoid_source(w44, wall_uid="458"))
        self.assertIn("458", plans)
        self.assertAlmostEqual(plans["458"]["length_m"], 3.7, places=6)
        self.assertAlmostEqual(plans["458"]["origin_m"][1], 13.35, places=6)

    def test_rejects_tilted_warped_non_horizontal_inverted_degenerate_and_bowtie_walls(self) -> None:
        bad_cases = [
            # Out-of-plane tilted wall (top shifted in Y)
            {"1": (0.0, 0.0, -5.0), "2": (4.0, 0.0, -5.0), "3": (4.0, 0.2, 0.0), "4": (0.0, 0.2, 0.0)},
            # Warped / non-coplanar single corner
            {"1": (0.0, 0.0, -5.0), "2": (4.0, 0.0, -5.0), "3": (4.0, 0.01, 0.0), "4": (0.0, 0.0, 0.0)},
            # Non-horizontal bottom edge
            {"1": (0.0, 0.0, -5.0), "2": (4.0, 0.0, -4.9), "3": (4.0, 0.0, 0.0), "4": (0.0, 0.0, 0.0)},
            # Non-horizontal top edge
            {"1": (0.0, 0.0, -5.0), "2": (4.0, 0.0, -5.0), "3": (4.0, 0.0, 0.1), "4": (0.0, 0.0, 0.0)},
            # Inverted height (top <= bottom)
            {"1": (0.0, 0.0, 0.0), "2": (4.0, 0.0, 0.0), "3": (4.0, 0.0, -5.0), "4": (0.0, 0.0, -5.0)},
            # Zero-length bottom edge
            {"1": (2.0, 0.0, -5.0), "2": (2.0, 0.0, -5.0), "3": (4.0, 0.0, 0.0), "4": (0.0, 0.0, 0.0)},
            # Bowtie-crossed top edge (d -> c opposite direction to a -> b)
            {"1": (0.0, 0.0, -5.0), "2": (4.0, 0.0, -5.0), "3": (0.0, 0.0, 0.0), "4": (4.0, 0.0, 0.0)},
        ]
        fake_level = [SimpleNamespace(story="0", elevation_m=0.0, height_m=5.0)]
        for pts in bad_cases:
            with mock.patch("tbdy_next.wall_modal_capture.read_story_levels", return_value=(fake_level, None)):
                with self.assertRaisesRegex(ValueError, "VERTICAL_RECTANGULAR_WALL_AT_IDENTIFIED_CUT_REQUIRED"):
                    wall_cut_plan(_trapezoid_source(pts))


class ReportingSplit2Tests(TestCase):
    def test_reexport_identities_and_line_count_guard(self) -> None:
        names = (
            "_joint_shear_tables",
            "_wall_capacity_shear_table",
            "_opening_anchorage_table",
            "_basement_pier_tables",
            "_basement_reference_tables",
            "_wall_batch_tables",
            "_confinement_tables",
        )
        for name in names:
            self.assertIs(getattr(reporting, name), getattr(reporting_wall_and_joint_tables, name))
        rep_path = Path(__file__).resolve().parents[1] / "src" / "tbdy_next" / "reporting.py"
        line_count = len(rep_path.read_text(encoding="utf-8").splitlines())
        self.assertLess(line_count, 4300, f"reporting.py grew back to {line_count} lines")


class BasementPierAxisAngleTests(TestCase):
    def _tbl(self, fields: list[str], rows: list[dict], units: dict[str, str] | None = None, *, table_version: int | None = None) -> dict:
        meta: dict = {"status": "OK", "field_keys": list(fields), "units_by_field": units or {}}
        if table_version is not None:
            meta["table_version"] = table_version
        return {
            "status": "CAPTURED",
            "fields": fields,
            "row_count": len(rows),
            "rows": rows,
            "field_metadata": meta,
        }

    def _minimal_context_source(self, frame_assign_row: dict, frame_assign_fields: list[str]) -> dict:
        return {
            "geometry_capture": {
                "tables": {
                    "FRAME_ASSIGNMENTS": self._tbl(frame_assign_fields, [frame_assign_row]),
                }
            },
            "vs06_b1_geometry_source": {
                "table_reads": {
                    "Point Object Connectivity": self._tbl(
                        ["UniqueName", "X", "Y", "Z"],
                        [
                            {"UniqueName": "p1", "X": "0", "Y": "0", "Z": "0"},
                            {"UniqueName": "p2", "X": "0", "Y": "0", "Z": "4"},
                        ],
                        {"X": "m", "Y": "m", "Z": "m"},
                    ),
                    "Wall Object Connectivity": self._tbl(
                        ["UniqueName", "WallBay", "Story", "UniquePt1", "UniquePt2", "UniquePt3", "UniquePt4"],
                        [{"UniqueName": "w1", "WallBay": "W1", "Story": "S1", "UniquePt1": "p1", "UniquePt2": "p2", "UniquePt3": "p2", "UniquePt4": "p1"}],
                    ),
                    "Area Assignments - Section Properties": self._tbl(
                        ["UniqueName", "SectProp"],
                        [{"UniqueName": "w1", "SectProp": "WS1"}],
                    ),
                    "Wall Property Definitions - Specified": self._tbl(
                        ["Name", "Material", "Thickness"],
                        [{"Name": "WS1", "Material": "C35", "Thickness": "0.3"}],
                        {"Thickness": "m"},
                    ),
                    "Frame Section Property Definitions - Concrete Rectangular": self._tbl(
                        ["Name", "t2", "t3"],
                        [{"Name": "C60x80", "t2": "0.6", "t3": "0.8"}],
                        {"t2": "m", "t3": "m"},
                    ),
                    "Frame Assignments - Section Properties": self._tbl(
                        ["UniqueName", "SectProp"],
                        [{"UniqueName": "1", "SectProp": "C60x80"}],
                    ),
                    "Column Object Connectivity": self._tbl(
                        ["UniqueName", "Story", "UniquePtI", "UniquePtJ"],
                        [{"UniqueName": "1", "Story": "S1", "UniquePtI": "p1", "UniquePtJ": "p2"}],
                    ),
                }
            },
            "column_axial": {
                "r10_source": {
                    "table_reads": {
                        "Frame Assignments - Insertion Point": self._tbl(
                            ["UniqueName", "CardinalPt", "Story", "OffsetCSys", "XI", "YI", "ZI", "XJ", "YJ", "ZJ"],
                            [{"UniqueName": "1", "CardinalPt": "10 (Centroid)", "Story": "S1", "OffsetCSys": "Global",
                              "XI": "0", "YI": "0", "ZI": "0", "XJ": "0", "YJ": "0", "ZJ": "0"}],
                            {"XI": "m", "YI": "m", "ZI": "m", "XJ": "m", "YJ": "m", "ZJ": "m"},
                            table_version=1,
                        ),
                        "Area Assignments - Insertion Point": self._tbl(
                            ["UniqueName", "CardinalPt", "Story", "CoordSys", "PointLabel", "PointName", "PointNumber", "Offset1", "Offset2", "Offset3"],
                            [{"UniqueName": "w1", "CardinalPt": "Middle", "Story": "S1", "CoordSys": "Global", "PointLabel": "1", "PointName": "p1", "PointNumber": "1",
                              "Offset1": "0", "Offset2": "0", "Offset3": "0"}],
                            {"Offset1": "m", "Offset2": "m", "Offset3": "m"},
                            table_version=2,
                        ),
                    }
                }
            },
        }

    def test_missing_axis_angle_defaults_to_zero_and_non_orthogonal_fails_closed(self) -> None:
        from tbdy_next.engineering.basement_pier_geometry import _column_footprints, _context

        src_no_angle = self._minimal_context_source({"UniqueName": "1"}, ["UniqueName"])
        ctx = _context(src_no_angle)
        footprints, _ = _column_footprints(ctx, "S1")
        self.assertEqual(footprints["1"], (-0.4, 0.4, -0.3, 0.3))

        src_missing_uid = self._minimal_context_source({"Story": "S1"}, ["Story"])
        with self.assertRaises(ValueError):
            _context(src_missing_uid)

        src_oblique = self._minimal_context_source({"UniqueName": "1", "AxisAngle": "45"}, ["UniqueName", "AxisAngle"])
        ctx_oblique = _context(src_oblique)
        with self.assertRaisesRegex(ValueError, "ORTHOGONAL_COLUMN_FOOTPRINT_REQUIRED"):
            _column_footprints(ctx_oblique, "S1")
