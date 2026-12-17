"""Model-driven TS 500 Eq. 11.1, support continuity and incomplete-input coverage."""
import base64
from decimal import Decimal
from hashlib import sha256
import unittest

from tbdy_next.engineering.slab_thickness import (
    minimum_thickness_mm, one_way_minimum_thickness_mm, slab_thickness,
)


def table(rows, units=None):
    fields = list(rows[0])
    return {"status": "CAPTURED", "fields": fields, "rows": rows, "row_count": len(rows),
            "field_metadata": {"status": "OK", "field_keys": fields, "units_by_field": units or {}}}


def source_and_order(thickness="0.1", neighbors=False, opening=False, release=False, missing_beam=False,
                     rotated=False, upper_column=False, load_type="UNIFF", split_beam=False, wide_neighbor=False):
    coords = {"A": (0, 0), "B": (4, 0), "C": (4, 4), "D": (0, 4), "E": (2, 4),
              "F": (4, 6), "G": (2, 6), "H": (0, 6), "V1": (1, 1), "V2": (2, 1), "V3": (1, 2),
              "K": (2, 0), "U": (-1, 4), "T": (5, 4), "S": (5, 5), "R": (-1, 5)}
    if rotated:
        coords = {k: ((3*x-4*y)/5 + 13, (4*x+3*y)/5 - 12) for k, (x, y) in coords.items()}
    areas = {"P": ("A B C D", "Slab")}
    if neighbors:
        areas.update(left=("D E G H", "Slab"), right=("E C F G", "Slab"))
    if wide_neighbor:
        areas["wide"] = ("U T S R", "Slab")
    if opening:
        areas["cut"] = ("V1 V2 V3", "Opening")
    beams = list(zip("wxyz", ("A B", "B C", "C D", "D A")))
    if split_beam:
        beams[:1] = [("w1", "A K"), ("w2", "K B")]
    if missing_beam:
        beams.pop()
    sections = {
        "CONTROLS": ["UNITS KN M C"],
        "STORIES - IN SEQUENCE FROM TOP": ["STORY Attic HEIGHT 3", "STORY Level HEIGHT 3", "STORY Base ELEV 0"],
        "FRAME SECTIONS": ["FRAMESECTION R SHAPE \"Concrete Rectangular\" D 0.6 B 0.5"],
        "POINT COORDINATES": [f"POINT {k} {x} {y}" for k, (x, y) in coords.items()],
        "LINE CONNECTIVITIES": [f"LINE {k} BEAM {pts} 0" for k, pts in beams],
        "LINE ASSIGNS": [f"LINEASSIGN {k} Level SECTION R CARDINALPT 8" for k, _ in beams],
        "AREA CONNECTIVITIES": [],
        "AREA ASSIGNS": [],
        "SLAB PROPERTIES": [f"SHELLPROP Plate PROPTYPE Slab SLABTHICKNESS {thickness}"],
        "SHELL OBJECT LOADS": [f"AREALOAD P Level TYPE {load_type} DIR GRAV LC Service FVAL 3.0"],
        "POINT OBJECT LOADS": [],
        "END OF MODEL FILE": [],
    }
    objects = []
    for index, (name, (points, role)) in enumerate(areas.items()):
        is_open = role == "Opening"
        n = len(points.split())
        sections["AREA CONNECTIVITIES"].append(
            f"AREA {name} {'AREA' if is_open else 'FLOOR'} {n} {points}" + " 0"*n)
        assign = "OPENING Yes" if is_open else "SECTION Plate CARDINALPOINT TOP"
        sections["AREA ASSIGNS"].append(f"AREAASSIGN {name} Level {assign}")
        objects.append(dict(UniqueName=str(71 + index), Label=name, Story="Level", PropType=role, SectProp="Plate"))
    if release:
        sections["AREA ASSIGNS"].append("AREAEDGERELEASE P Level 3 MOMENT")
    if upper_column:
        sections["LINE CONNECTIVITIES"].append("LINE Stub COLUMN V1 V1 1")
        sections["LINE ASSIGNS"].append("LINEASSIGN Stub Attic SECTION RC")
    raw = "\n".join(f"$ {name}\n" + "\n".join(rows) for name, rows in sections.items()).encode()
    frames = [dict(UniqueName=str(500 + i), Label=k, Story="Level", Type="Beam", AnalysisSect="R", AxisAngle="0")
              for i, (k, _) in enumerate(beams)]
    source = {"analysis_archive": {"model_export_base64": base64.b64encode(raw).decode(),
                                   "observed_edb_sha256": "a"*64, "source_data_sha256": "b"*64},
              "vs06_b1_geometry_source": {"table_reads": {"Area Assignments - Section Properties": table(objects)}},
              "geometry_capture": {"tables": {
                  "RECTANGULAR_SECTIONS": table([dict(Name="R", DesignType="Beam", t2="0.5")], {"t2": "m"}),
                  "FRAME_ASSIGNMENTS": table(frames, {"AxisAngle": "deg"})}},
              "column_axial": {"r10_source": {"table_reads": {"Slab Property Definitions": table(
                  [dict(Name="Plate", PropType="Slab", ModelType="Shell-Thin", Thickness=thickness)], {"Thickness": "m"})}}}}
    order = {k: source["analysis_archive"][k] for k in ("observed_edb_sha256", "source_data_sha256")}
    return source, {**order, "model_export_sha256": sha256(raw).hexdigest()}


class SlabThicknessTests(unittest.TestCase):
    def test_d101_and_absolute_floor(self):
        self.assertEqual(minimum_thickness_mm(4700, 1, "0.5"), Decimal("117.5"))
        self.assertEqual(minimum_thickness_mm(1000, 2, 0), 80)
        with self.assertRaises(ValueError):
            minimum_thickness_mm(4700, "2.0001", 1)

    def test_actual_faces_and_unrounded_limit(self):
        for h, decision in (("0.1", "Meets minimum"), ("0.0999999", "Below minimum")):
            with self.subTest(thickness=h):
                data = slab_thickness(*source_and_order(thickness=h, rotated=True))
                self.assertEqual((data["expected"], data["evaluated"]), (1, 1))
                row, = data["rows"]
                self.assertEqual((row["uid"], row["clear_short_m"], row["required_mm"], row["status"]),
                                 ("71", 3.5, 100, decision))
                self.assertEqual(row["edge_beam_ids"], [["500"], ["501"], ["502"], ["503"]])

    def test_collinear_support_and_unjoined_continuation(self):
        row, = slab_thickness(*source_and_order(split_beam=True))["rows"]
        self.assertEqual(row["edge_beam_ids"][0], ["500", "501"])
        self.assertEqual(row["required_mm"], 100)
        data = slab_thickness(*source_and_order(wide_neighbor=True))
        row = next(r for r in data["rows"] if r["uid"] == "71")
        self.assertEqual(row["status"], "Missing input")
        self.assertIn("Shared panel corner", row["reason"])
        self.assertNotIn("required_mm", row)

    def test_two_neighbors_share_a_side_and_a_hinge_removes_its_credit(self):
        for released, length, limit in ((False, 4, 93.75), (True, 0, 100)):
            with self.subTest(released=released):
                data = slab_thickness(*source_and_order(neighbors=True, release=released))
                row = next(r for r in data["rows"] if r["uid"] == "71")
                self.assertEqual((row["continuous_m"], row["perimeter_m"], row["required_mm"]), (length, 16, limit))
                self.assertEqual(data["expected"], 3)

    def test_opening_missing_support_interior_column_and_nonuniform_load(self):
        for opts, reason in (({"opening": True}, "opening"), ({"missing_beam": True}, "beam support"),
                             ({"upper_column": True}, "interior support"), ({"load_type": "NONUNIFORM"}, "loading")):
            with self.subTest(options=opts):
                data = slab_thickness(*source_and_order(**opts))
                self.assertEqual((data["expected"], data["evaluated"]), (1, 0))
                row, = data["rows"]
                self.assertEqual(row["status"], "Missing input")
                self.assertIn(reason, row["reason"])
                self.assertNotIn("required_mm", row)

    def test_foreign_export_and_unavailable_section(self):
        source, order = source_and_order()
        data = slab_thickness(source, {**order, "model_export_sha256": "e"*64})
        self.assertEqual((data["evaluated"], data["expected"]), (0, 1))
        self.assertIn("reconciled model", data["rows"][0]["reason"])
        source["column_axial"]["r10_source"]["table_reads"].clear()
        data = slab_thickness(source, order)
        self.assertIsNone(data["expected"])
        self.assertEqual(len(data["rows"]), 1)
        self.assertIn("Slab Property Definitions", data["rows"][0]["reason"])

    def test_one_way_minimum_thickness_formula_and_boundaries(self):
        self.assertEqual(one_way_minimum_thickness_mm(3000, 0), Decimal("120"))
        self.assertEqual(one_way_minimum_thickness_mm(3000, 1), Decimal("100"))
        self.assertEqual(one_way_minimum_thickness_mm(3000, 2), Decimal("100"))
        self.assertEqual(one_way_minimum_thickness_mm(1500, 0), Decimal("80"))
        self.assertEqual(one_way_minimum_thickness_mm(1500, 2), Decimal("80"))
        for supports in (-1, 3, "1.5"):
            with self.assertRaises(ValueError):
                one_way_minimum_thickness_mm(3000, supports)
        for clear_mm in (0, -1, Decimal("-0.1")):
            with self.assertRaises(ValueError):
                one_way_minimum_thickness_mm(clear_mm, 0)

    def test_one_way_panel_long_edge_continuity_and_short_edge_overhang(self):
        def one_way_source(thickness="0.12", long_neighbor=False, release_long=False,
                           short_wide_neighbor=True, partial_long_neighbor=False):
            coords = {
                "A": (0, 0), "B": (8.5, 0), "C": (8.5, 3.5), "D": (0, 3.5),
                "N1": (0, 7), "N2": (8.5, 7), "M": (4, 3.5), "N3": (4, 7),
                "S1": (8.5, -1), "S2": (10, -1), "S3": (10, 5), "S4": (8.5, 5),
            }
            areas = {"P": ("A B C D", "Slab")}
            if short_wide_neighbor:
                areas["S"] = ("S1 S2 S3 S4", "Slab")
            if long_neighbor:
                areas["N"] = ("D C N2 N1", "Slab")
            if partial_long_neighbor:
                areas["Part"] = ("D M N3 N1", "Slab")
            beams = list(zip("wxyz", ("A B", "B C", "C D", "D A")))
            sections = {
                "CONTROLS": ["UNITS KN M C"],
                "STORIES - IN SEQUENCE FROM TOP": ["STORY Level HEIGHT 3", "STORY Base ELEV 0"],
                "FRAME SECTIONS": ["FRAMESECTION R SHAPE \"Concrete Rectangular\" D 0.6 B 0.5"],
                "POINT COORDINATES": [f"POINT {k} {x} {y}" for k, (x, y) in coords.items()],
                "LINE CONNECTIVITIES": [f"LINE {k} BEAM {pts} 0" for k, pts in beams],
                "LINE ASSIGNS": [f"LINEASSIGN {k} Level SECTION R CARDINALPT 8" for k, _ in beams],
                "AREA CONNECTIVITIES": [],
                "AREA ASSIGNS": [],
                "SLAB PROPERTIES": [f"SHELLPROP Plate PROPTYPE Slab SLABTHICKNESS {thickness}"],
                "SHELL OBJECT LOADS": ["AREALOAD P Level TYPE UNIFF DIR GRAV LC Service FVAL 3.0"],
                "POINT OBJECT LOADS": [],
                "END OF MODEL FILE": [],
            }
            objects = []
            for index, (name, (points, role)) in enumerate(areas.items()):
                n = len(points.split())
                sections["AREA CONNECTIVITIES"].append(f"AREA {name} FLOOR {n} {points}" + " 0" * n)
                sections["AREA ASSIGNS"].append(f"AREAASSIGN {name} Level SECTION Plate CARDINALPOINT TOP")
                objects.append(dict(UniqueName=str(71 + index), Label=name, Story="Level", PropType=role, SectProp="Plate"))
            if release_long:
                sections["AREA ASSIGNS"].append("AREAEDGERELEASE P Level 3 MOMENT")
            raw = "\n".join(f"$ {name}\n" + "\n".join(rows) for name, rows in sections.items()).encode()
            frames = [dict(UniqueName=str(500 + i), Label=k, Story="Level", Type="Beam", AnalysisSect="R", AxisAngle="0")
                      for i, (k, _) in enumerate(beams)]
            source = {
                "analysis_archive": {"model_export_base64": base64.b64encode(raw).decode(),
                                     "observed_edb_sha256": "a" * 64, "source_data_sha256": "b" * 64},
                "vs06_b1_geometry_source": {"table_reads": {"Area Assignments - Section Properties": table(objects)}},
                "geometry_capture": {"tables": {
                    "RECTANGULAR_SECTIONS": table([dict(Name="R", DesignType="Beam", t2="0.5")], {"t2": "m"}),
                    "FRAME_ASSIGNMENTS": table(frames, {"AxisAngle": "deg"}),
                }},
                "column_axial": {"r10_source": {"table_reads": {"Slab Property Definitions": table(
                    [dict(Name="Plate", PropType="Slab", ModelType="Shell-Thin", Thickness=thickness)], {"Thickness": "m"})}}},
            }
            order = {k: source["analysis_archive"][k] for k in ("observed_edb_sha256", "source_data_sha256")}
            return source, {**order, "model_export_sha256": sha256(raw).hexdigest()}

        def panel_p(**kwargs):
            data = slab_thickness(*one_way_source(**kwargs))
            return next(r for r in data["rows"] if r["label"] == "P")

        row = panel_p(thickness="0.12", short_wide_neighbor=True)
        self.assertEqual((row["slab_action"], row["continuous_supports"], row["clear_short_m"], row["required_mm"], row["status"]),
                         ("one_way", 0, 3.0, 120.0, "Meets minimum"))

        row = panel_p(thickness="0.1199", short_wide_neighbor=True)
        self.assertEqual(row["status"], "Below minimum")

        row = panel_p(thickness="0.10", long_neighbor=True, short_wide_neighbor=True)
        self.assertEqual((row["continuous_supports"], row["required_mm"], row["status"]), (1, 100.0, "Meets minimum"))

        row = panel_p(thickness="0.10", long_neighbor=True, release_long=True)
        self.assertEqual((row["continuous_supports"], row["required_mm"], row["status"]), (0, 120.0, "Below minimum"))

        row = panel_p(thickness="0.12", partial_long_neighbor=True)
        self.assertEqual(row["status"], "Missing input")
        self.assertIn("partly continuous", row["reason"].lower())

    def test_multiline_lineassign_merges_offsets_and_rejects_duplicate_section(self):
        def build(extra_lines):
            coords = {"A": (0, 0), "B": (8.5, 0), "C": (8.5, 3.5), "D": (0, 3.5), "E": (12, 0), "F": (12, 3.5)}
            beams = [("w", "A B"), ("x", "B C"), ("y", "C D"), ("z", "D A"), ("u", "E F")]
            sections = {
                "CONTROLS": ["UNITS KN M C"],
                "STORIES - IN SEQUENCE FROM TOP": ["STORY Level HEIGHT 3", "STORY Base ELEV 0"],
                "FRAME SECTIONS": ['FRAMESECTION R SHAPE "Concrete Rectangular" D 0.6 B 0.5'],
                "POINT COORDINATES": [f"POINT {k} {x} {y}" for k, (x, y) in coords.items()],
                "LINE CONNECTIVITIES": [f"LINE {k} BEAM {pts} 0" for k, pts in beams],
                "LINE ASSIGNS": [f"LINEASSIGN {k} Level SECTION R CARDINALPT 8" for k, _ in beams] + list(extra_lines),
                "AREA CONNECTIVITIES": ["AREA P FLOOR 4 A B C D 0 0 0 0"],
                "AREA ASSIGNS": ["AREAASSIGN P Level SECTION Plate CARDINALPOINT TOP"],
                "SLAB PROPERTIES": ["SHELLPROP Plate PROPTYPE Slab SLABTHICKNESS 0.12"],
                "SHELL OBJECT LOADS": ["AREALOAD P Level TYPE UNIFF DIR GRAV LC Service FVAL 3.0"],
                "POINT OBJECT LOADS": [],
                "END OF MODEL FILE": [],
            }
            raw = "\n".join(f"$ {name}\n" + "\n".join(rows) for name, rows in sections.items()).encode()
            frames = [dict(UniqueName=str(500 + i), Label=k, Story="Level", Type="Beam", AnalysisSect="R", AxisAngle="0")
                      for i, (k, _) in enumerate(beams)]
            source = {
                "analysis_archive": {"model_export_base64": base64.b64encode(raw).decode(),
                                     "observed_edb_sha256": "a" * 64, "source_data_sha256": "b" * 64},
                "vs06_b1_geometry_source": {"table_reads": {"Area Assignments - Section Properties": table(
                    [dict(UniqueName="71", Label="P", Story="Level", PropType="Slab", SectProp="Plate")])}},
                "geometry_capture": {"tables": {
                    "RECTANGULAR_SECTIONS": table([dict(Name="R", DesignType="Beam", t2="0.5")], {"t2": "m"}),
                    "FRAME_ASSIGNMENTS": table(frames, {"AxisAngle": "deg"}),
                }},
                "column_axial": {"r10_source": {"table_reads": {"Slab Property Definitions": table(
                    [dict(Name="Plate", PropType="Slab", ModelType="Shell-Thin", Thickness="0.12")], {"Thickness": "m"})}}},
            }
            order = {"observed_edb_sha256": "a" * 64, "source_data_sha256": "b" * 64, "model_export_sha256": sha256(raw).hexdigest()}
            return slab_thickness(source, order)["rows"][0]

        self.assertEqual(build(["LINEASSIGN u Level OFFSETZI -0.3 OFFSETSYS LOCAL"])["status"], "Meets minimum")
        row_off = build(["LINEASSIGN w Level OFFSETZI -0.3 OFFSETSYS LOCAL"])
        self.assertEqual(row_off["status"], "Missing input")
        self.assertNotIn("Duplicate beam assignment", row_off.get("reason") or "")
        row_dup = build(["LINEASSIGN w Level SECTION R"])
        self.assertEqual(row_dup["status"], "Missing input")
        self.assertIn("Duplicate beam assignment at w", row_dup.get("reason") or "")
