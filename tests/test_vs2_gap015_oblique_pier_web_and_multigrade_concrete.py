"""Focused tests for Vertical Slice #2 (GAP-015):
- Exact 2D convex-polygon union & overlap area (rotation invariance & axis-aligned parity)
- Opt-in oblique column footprints (_column_footprints allow_oblique=True/False)
- Oblique wall net-web area and LOCAL_2 reference web shear
- Conservative multi-grade concrete core pier support (fail-closed on weaker/unresolved grades)
"""
from __future__ import annotations

import math
import unittest

from tbdy_next.column_engine.section_capacity import Material
from tbdy_next.engineering.basement_pier_geometry import (
    _bounds,
    _column_footprints,
    _context,
    _oriented_rect_poly,
    _overlap_area,
    _poly_area,
    _poly_overlap_area,
    _poly_union_area,
    _rect_as_poly,
    _strip_poly,
    _union,
    panel_profile,
    web_area_at,
)
from tbdy_next.engineering.wall_batch import _reference_web


def _rot(pt, angle_deg):
    rad = math.radians(angle_deg)
    c, s = math.cos(rad), math.sin(rad)
    return (pt[0] * c - pt[1] * s, pt[0] * s + pt[1] * c)


def _table(rows, fields, units=None, table_version=1):
    meta = {"status": "OK", "field_keys": list(fields), "units_by_field": dict(units or {})}
    if table_version is not None:
        meta["table_version"] = table_version
    return {
        "status": "CAPTURED",
        "fields": list(fields),
        "row_count": len(rows),
        "rows": rows,
        "field_metadata": meta,
    }


def _make_context(
    *,
    col_angle_deg: str = "0",
    wall_a=(0.0, 0.0),
    wall_b=(4.0, 0.0),
    wall_mat="C35",
    wall_a2=None,
    wall_b2=None,
    wall_mat2="C40/50",
    col_at=(0.0, 0.0),
    col_t2=0.6,
    col_t3=0.8,
    thickness=0.4,
):
    pts = [
        {"UniqueName": "P1", "X": str(wall_a[0]), "Y": str(wall_a[1]), "Z": "0"},
        {"UniqueName": "P2", "X": str(wall_b[0]), "Y": str(wall_b[1]), "Z": "0"},
        {"UniqueName": "P3", "X": str(wall_b[0]), "Y": str(wall_b[1]), "Z": "3"},
        {"UniqueName": "P4", "X": str(wall_a[0]), "Y": str(wall_a[1]), "Z": "3"},
        {"UniqueName": "C1", "X": str(col_at[0]), "Y": str(col_at[1]), "Z": "0"},
        {"UniqueName": "C2", "X": str(col_at[0]), "Y": str(col_at[1]), "Z": "3"},
    ]
    walls = [
        {"UniqueName": "W1", "WallBay": "W1", "Story": "S1", "UniquePt1": "P1", "UniquePt2": "P2", "UniquePt3": "P3", "UniquePt4": "P4"},
    ]
    assigns = [{"UniqueName": "W1", "SectProp": "SEC1"}]
    props = [{"Name": "SEC1", "Material": wall_mat, "Thickness": str(thickness)}]
    inserts = [{
        "UniqueName": "W1", "CardinalPt": "Middle", "Story": "S1", "CoordSys": "Global",
        "PointLabel": "1", "PointName": "P1", "PointNumber": "1",
        "Offset1": "0", "Offset2": "0", "Offset3": "0",
    }]

    if wall_a2 is not None and wall_b2 is not None:
        pts.extend([
            {"UniqueName": "P5", "X": str(wall_a2[0]), "Y": str(wall_a2[1]), "Z": "0"},
            {"UniqueName": "P6", "X": str(wall_b2[0]), "Y": str(wall_b2[1]), "Z": "0"},
            {"UniqueName": "P7", "X": str(wall_b2[0]), "Y": str(wall_b2[1]), "Z": "3"},
            {"UniqueName": "P8", "X": str(wall_a2[0]), "Y": str(wall_a2[1]), "Z": "3"},
        ])
        walls.append({"UniqueName": "W2", "WallBay": "W2", "Story": "S1", "UniquePt1": "P5", "UniquePt2": "P6", "UniquePt3": "P7", "UniquePt4": "P8"})
        assigns.append({"UniqueName": "W2", "SectProp": "SEC2"})
        props.append({"Name": "SEC2", "Material": wall_mat2, "Thickness": str(thickness)})
        inserts.append({
            "UniqueName": "W2", "CardinalPt": "Middle", "Story": "S1", "CoordSys": "Global",
            "PointLabel": "5", "PointName": "P5", "PointNumber": "1",
            "Offset1": "0", "Offset2": "0", "Offset3": "0",
        })

    src = {
        "geometry_capture": {
            "tables": {
                "FRAME_ASSIGNMENTS": _table(
                    [{"UniqueName": "COL1", "AxisAngle": col_angle_deg}],
                    ["UniqueName", "AxisAngle"],
                    {"AxisAngle": "deg"},
                )
            }
        },
        "vs06_b1_geometry_source": {
            "table_reads": {
                "Point Object Connectivity": _table(
                    pts, ["UniqueName", "X", "Y", "Z"], {"X": "m", "Y": "m", "Z": "m"}
                ),
                "Wall Object Connectivity": _table(
                    walls, ["UniqueName", "WallBay", "Story", "UniquePt1", "UniquePt2", "UniquePt3", "UniquePt4"]
                ),
                "Area Assignments - Section Properties": _table(
                    assigns, ["UniqueName", "SectProp"]
                ),
                "Wall Property Definitions - Specified": _table(
                    props, ["Name", "Material", "Thickness"], {"Thickness": "m"}
                ),
                "Frame Section Property Definitions - Concrete Rectangular": _table(
                    [{"Name": "CS1", "t2": str(col_t2), "t3": str(col_t3)}],
                    ["Name", "t2", "t3"],
                    {"t2": "m", "t3": "m"},
                ),
                "Frame Assignments - Section Properties": _table(
                    [{"UniqueName": "COL1", "SectProp": "CS1"}], ["UniqueName", "SectProp"]
                ),
                "Column Object Connectivity": _table(
                    [{"UniqueName": "COL1", "Story": "S1", "UniquePtI": "C1", "UniquePtJ": "C2"}],
                    ["UniqueName", "Story", "UniquePtI", "UniquePtJ"],
                ),
            }
        },
        "column_axial": {
            "r10_source": {
                "table_reads": {
                    "Frame Assignments - Insertion Point": _table(
                        [{
                            "UniqueName": "COL1", "CardinalPt": "10 (Centroid)", "Story": "S1",
                            "OffsetCSys": "Global", "XI": "0", "YI": "0", "ZI": "0", "XJ": "0", "YJ": "0", "ZJ": "0",
                        }],
                        ["UniqueName", "CardinalPt", "Story", "OffsetCSys", "XI", "YI", "ZI", "XJ", "YJ", "ZJ"],
                        {"XI": "m", "YI": "m", "ZI": "m", "XJ": "m", "YJ": "m", "ZJ": "m"},
                        table_version=1,
                    ),
                    "Area Assignments - Insertion Point": _table(
                        inserts,
                        ["UniqueName", "CardinalPt", "Story", "CoordSys", "PointLabel", "PointName", "PointNumber", "Offset1", "Offset2", "Offset3"],
                        {"Offset1": "m", "Offset2": "m", "Offset3": "m"},
                        table_version=2,
                    ),
                }
            }
        },
    }
    return _context(src)


class TestVs2Gap015ObliquePierWebAndMultigradeConcrete(unittest.TestCase):
    def test_poly_union_and_overlap_parity_and_rotation_invariance(self):
        # Axis-aligned L-corner + overlapping column matches legacy _union/_overlap_area to 1e-12
        w1 = _bounds((0.0, 0.0), (4.0, 0.0), 0.4)
        w2 = _bounds((2.0, 0.0), (2.0, 2.0), 0.4)
        col = (1.6, 2.4, -0.4, 0.4)
        expected_gross = _union([w1, w2])
        expected_overlap = _overlap_area([w1, w2], [col])
        expected_net = expected_gross - expected_overlap

        for angle in (0.0, 13.6, 45.0, -76.4):
            p1 = _strip_poly(_rot((0.0, 0.0), angle), _rot((4.0, 0.0), angle), 0.4)
            p2 = _strip_poly(_rot((2.0, 0.0), angle), _rot((2.0, 2.0), angle), 0.4)
            c_center = _rot((2.0, 0.0), angle)
            cp = _oriented_rect_poly(c_center[0], c_center[1], 0.8, 0.8, angle)
            gross = _poly_union_area([p1, p2])
            overlap = _poly_overlap_area([p1, p2], [cp])
            self.assertAlmostEqual(gross, expected_gross, places=10, msg=f"angle={angle}")
            self.assertAlmostEqual(overlap, expected_overlap, places=10, msg=f"angle={angle}")
            self.assertAlmostEqual(gross - overlap, expected_net, places=10, msg=f"angle={angle}")

        # Collinear multi-panel pier union area
        s_a = _strip_poly(_rot((0.0, 0.0), 27.5), _rot((2.5, 0.0), 27.5), 0.35)
        s_b = _strip_poly(_rot((2.5, 0.0), 27.5), _rot((6.0, 0.0), 27.5), 0.35)
        self.assertAlmostEqual(_poly_union_area([s_a, s_b]), 6.0 * 0.35, places=10)
        self.assertAlmostEqual(_poly_area(_rect_as_poly(col)), 0.64, places=12)

    def test_column_footprints_opt_in_oblique(self):
        ctx = _make_context(col_angle_deg="-76.403", col_t2=0.5, col_t3=0.8)
        with self.assertRaisesRegex(ValueError, "ORTHOGONAL_COLUMN_FOOTPRINT_REQUIRED"):
            _column_footprints(ctx, "S1")
        fps, _ = _column_footprints(ctx, "S1", allow_oblique=True)
        poly = fps["COL1"]
        self.assertEqual(len(poly), 4)
        self.assertAlmostEqual(_poly_area(poly), 0.5 * 0.8, places=10)

    def test_oblique_web_area_and_local2_reference_web_shear(self):
        # Reference 0-degree pier
        ctx0 = _make_context(col_angle_deg="0", wall_a=(0.0, 0.0), wall_b=(4.0, 0.0), col_at=(0.0, 0.0), col_t2=0.6, col_t3=0.8)
        fp0, _ = _column_footprints(ctx0, "S1")
        area0 = web_area_at(ctx0, fp0, ["W1"], 0.0, "Bottom", "C35", axis_angle_deg=0.0)
        self.assertNotIn("geometry_basis", area0)  # Mode A orthogonal exact keys preserved

        # Identical geometry rotated by -76.403 degrees
        ang = -76.403
        ctx_r = _make_context(
            col_angle_deg=str(ang),
            wall_a=_rot((0.0, 0.0), ang),
            wall_b=_rot((4.0, 0.0), ang),
            col_at=_rot((0.0, 0.0), ang),
            col_t2=0.6,
            col_t3=0.8,
        )
        fp_r, _ = _column_footprints(ctx_r, "S1", allow_oblique=True)
        with self.assertRaisesRegex(ValueError, "ORTHOGONAL_FULL_HEIGHT_WEB_REQUIRED"):
            web_area_at(ctx_r, fp_r, ["W1"], 0.0, "Bottom", "C35", allow_oblique=False, axis_angle_deg=ang)

        area_r = web_area_at(ctx_r, fp_r, ["W1"], 0.0, "Bottom", "C35", allow_oblique=True, axis_angle_deg=ang)
        self.assertEqual(area_r.get("geometry_basis"), "ORIENTED_2D_POLYGON")
        self.assertAlmostEqual(area_r["net_m2"], area0["net_m2"], places=10)
        self.assertAlmostEqual(area_r["directional_webs"]["LOCAL_2"]["net_m2"], area0["directional_webs"]["X"]["net_m2"], places=10)

        mat = Material(35.0, 35.0 / 1.5, 500.0 / 1.15), 500.0
        cut = {"abs_v2_kn": 300.0, "abs_v3_kn": 40.0, "tension_kn": 0.0}
        w0 = _reference_web(cut, area0, mat, 0.0)
        wr = _reference_web(cut, area_r, mat, ang)
        self.assertTrue(wr["axis"].startswith("LOCAL_2("))
        self.assertAlmostEqual(wr["source_v2_ratio"], w0["source_v2_ratio"], places=10)

        # Fail-closed when LOCAL_2 web is absent on an oblique angle
        with self.assertRaisesRegex(ValueError, "DIRECTIONAL_SHEAR_WEB_REQUIRES_ALIGNED_PIER"):
            _reference_web(cut, {"net_m2": 1.0, "directional_webs": {}}, mat, 45.0)

    def test_multigrade_concrete_conservative_and_fail_closed(self):
        ctx = _make_context(
            wall_a=(0.0, 0.0), wall_b=(3.0, 0.0), wall_mat="C35",
            wall_a2=(3.0, 0.0), wall_b2=(6.0, 0.0), wall_mat2="C40/50",
            col_at=(0.0, 0.0),
        )
        fp, _ = _column_footprints(ctx, "S1")
        strengths = {"C30": 30.0, "C35": 35.0, "C40/50": 40.0}

        area = web_area_at(ctx, fp, ["W1", "W2"], 0.0, "Bottom", "C35", material_strengths=strengths, axis_angle_deg=0.0)
        self.assertEqual(area["material_grades_observed"], ["C35", "C40/50"])
        self.assertEqual(area["conservative_governing_material"], "C35")
        self.assertAlmostEqual(area["shell_union_m2"], 6.0 * 0.4, places=10)

        prof = panel_profile(ctx, fp, ["W1", "W2"], material_strengths=strengths)
        self.assertEqual(len(prof["bands"]), 1)

        # Fail-closed: governing grade C40/50 is NOT covered by weaker panel C35
        with self.assertRaisesRegex(ValueError, "WALL_MATERIAL_THICKNESS_OR_INSERTION_UNQUALIFIED"):
            web_area_at(ctx, fp, ["W1", "W2"], 0.0, "Bottom", "C40/50", material_strengths=strengths)

        # Fail-closed: unresolved material map still raises
        with self.assertRaisesRegex(ValueError, "WALL_MATERIAL_THICKNESS_OR_INSERTION_UNQUALIFIED"):
            web_area_at(ctx, fp, ["W1", "W2"], 0.0, "Bottom", "C35", material_strengths={"C35": 35.0})
        with self.assertRaisesRegex(ValueError, "SINGLE_WEB_MATERIAL_REQUIRED"):
            panel_profile(ctx, fp, ["W1", "W2"])


if __name__ == "__main__":
    unittest.main()
