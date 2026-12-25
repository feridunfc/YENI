"""Faz 3.2 unit & negative tests: wall census, Mode B beam ULS, Membrane slabs, wall materials, collinear piers, sloped wall skip."""
from __future__ import annotations

import base64
from copy import deepcopy
from hashlib import sha256
import unittest
from unittest import mock

from tbdy_next.engineering.beam_independent_design import _assigned_case_steps
from tbdy_next.engineering.slab_thickness import slab_thickness
from tbdy_next.engineering.wall_boundary import _stack
from tbdy_next.etabs_geometry import _capture_used_material_types
from tbdy_next.physical_story_scope import review_physical_story_scope
from tbdy_next.wall_modal_capture import wall_cut_plan
from tests.test_vs07_soft_story_b2 import b2_source, reseal


def _tbl(key, rows, units=None, fields=None):
    fields = list(fields) if fields is not None else (list(rows[0].keys()) if rows else [])
    return {
        "table_key": key,
        "status": "CAPTURED",
        "fields": fields,
        "rows": rows,
        "row_count": len(rows),
        "field_metadata": {"status": "OK", "field_keys": fields, "units_by_field": units or {}},
    }


def _physical_scope_source(*, extra_area_proptype: str | None = None):
    src = b2_source()
    pts = [
        {"UniqueName": "1", "Story": "Lower", "X": "0", "Y": "0", "Z": "0"},
        {"UniqueName": "2", "Story": "Lower", "X": "4", "Y": "0", "Z": "0"},
        {"UniqueName": "3", "Story": "Middle", "X": "0", "Y": "0", "Z": "3"},
        {"UniqueName": "4", "Story": "Middle", "X": "4", "Y": "0", "Z": "3"},
    ]
    src["table_reads"]["Story Definitions"] = _tbl(
        "Story Definitions",
        [{"Tower": "T1", "Story": "Middle", "Height": "3"}],
        {"Height": "m"},
    )
    src["table_reads"]["Tower and Base Story Definitions"] = _tbl(
        "Tower and Base Story Definitions",
        [{"Tower": "T1", "BSName": "Base", "BSElev": "0"}],
        {"BSElev": "m"},
    )
    src["table_reads"]["Point Object Connectivity"] = _tbl(
        "Point Object Connectivity", pts, {"X": "m", "Y": "m", "Z": "m"}
    )
    areas = [{"UniqueName": "W1", "Story": "Middle", "SectProp": "P30", "PropType": "Wall"}]
    wall_conn = [{"UniqueName": "W1", "Story": "Middle", "UniquePt1": "1", "UniquePt2": "2", "UniquePt3": "4", "UniquePt4": "3"}]
    area_objs = [{"name": "W1", "point_names": ["1", "2", "4", "3"], "return_code": 0}]
    area_ids = ["W1"]
    if extra_area_proptype is not None:
        areas.append({"UniqueName": "WX", "Story": "Middle", "SectProp": "MER20", "PropType": extra_area_proptype})
        wall_conn.append({"UniqueName": "WX", "Story": "Middle", "UniquePt1": "1", "UniquePt2": "2", "UniquePt3": "4", "UniquePt4": "3"})
        area_objs.append({"name": "WX", "point_names": ["1", "2", "4", "3"], "return_code": 0})
        area_ids.append("WX")
    src["physical_object_inventory"] = {
        "schema": "tbdy.next.etabs.physical-object-inventory.v1",
        "status": "CAPTURED",
        "scope": "ALL_MODEL_OBJECTS",
        "model_locked_before": True,
        "model_locked_after": True,
        "names_before": {
            "Frame": {"count": 0, "names": [], "return_code": 0},
            "Area": {"count": len(area_ids), "names": area_ids, "return_code": 0},
            "Joint": {"count": 4, "names": ["1", "2", "3", "4"], "return_code": 0},
        },
        "names_after": {
            "Frame": {"count": 0, "names": [], "return_code": 0},
            "Area": {"count": len(area_ids), "names": area_ids, "return_code": 0},
            "Joint": {"count": 4, "names": ["1", "2", "3", "4"], "return_code": 0},
        },
        "table_reads": {
            "Frame Assignments - Summary": _tbl("Frame Assignments - Summary", []),
            "Area Assignments - Section Properties": _tbl("Area Assignments - Section Properties", areas),
            "Wall Object Connectivity": _tbl("Wall Object Connectivity", wall_conn),
        },
        "objects": {"Frame": [], "Area": area_objs},
    }
    return reseal(src)


class PhysicalWallCensusTests(unittest.TestCase):
    def test_standard_wall_census_keeps_exact_object_count_keys(self):
        scope = review_physical_story_scope(_physical_scope_source())
        self.assertEqual(scope["status"], "PHYSICAL_SOURCE_CENSUS_COMPLETE")
        self.assertNotIn("WallWithSlabSection", scope["object_counts"])
        self.assertEqual(scope["object_counts"]["Wall"], 1)

    def test_slab_section_wall_object_allowed_and_tracked(self):
        scope = review_physical_story_scope(_physical_scope_source(extra_area_proptype="Slab"))
        self.assertEqual(scope["status"], "PHYSICAL_SOURCE_CENSUS_COMPLETE")
        self.assertEqual(scope["object_counts"]["Wall"], 1)
        self.assertEqual(scope["object_counts"]["WallWithSlabSection"], 1)

    def test_opening_or_missing_wall_object_still_fails_closed(self):
        bad_open = review_physical_story_scope(_physical_scope_source(extra_area_proptype="Opening"))
        self.assertEqual(bad_open["status"], "PHYSICAL_SCOPE_UNKNOWN")
        self.assertEqual(bad_open["reason_codes"], ["PHYSICAL_WALL_CENSUS_MISMATCH"])

        missing_src = _physical_scope_source(extra_area_proptype="Slab")
        missing_src["physical_object_inventory"]["table_reads"]["Wall Object Connectivity"] = _tbl(
            "Wall Object Connectivity",
            [{"UniqueName": "WX", "Story": "Middle", "UniquePt1": "1", "UniquePt2": "2", "UniquePt3": "4", "UniquePt4": "3"}],
        )
        bad_miss = review_physical_story_scope(reseal(missing_src))
        self.assertEqual(bad_miss["status"], "PHYSICAL_SCOPE_UNKNOWN")
        self.assertEqual(bad_miss["reason_codes"], ["PHYSICAL_WALL_CENSUS_MISMATCH"])


class BeamModeBScopeTests(unittest.TestCase):
    def test_falls_back_to_design_assignment_groups_in_mode_b(self):
        stages = {
            "column_axial": {
                "combination_plan": {
                    "design_assignment": {
                        "groups": {"gravity": ["DSG2"], "ductile": ["EU1"]},
                    },
                    "combinations": [
                        {"name": "DSG2", "force_semantics": "STATIC_SIGNED_VECTOR"},
                        {"name": "EU1", "force_semantics": "SCALAR_COMPONENT_ENVELOPE"},
                    ],
                }
            }
        }
        sem, steps = _assigned_case_steps({}, stages)
        self.assertEqual(sem, {"DSG2": "STATIC_SIGNED_VECTOR", "EU1": "SCALAR_COMPONENT_ENVELOPE"})
        self.assertEqual(steps, {"DSG2": ("Single Value",), "EU1": ("Max", "Min")})

        # Mode A analysis_basis takes precedence when present.
        mode_a = {"analysis_basis": {"design_groups": {"gravity": ["DSG2"], "ductile": []}}}
        _, steps_a = _assigned_case_steps(mode_a, stages)
        self.assertEqual(steps_a, {"DSG2": ("Single Value",)})

        # Absent everywhere -> empty steps.
        _, steps_empty = _assigned_case_steps({}, {})
        self.assertEqual(steps_empty, {})


class MembraneSlabThicknessTests(unittest.TestCase):
    def _single_slab(self, model_type: str, cardinal: str = "TOP"):
        sections = {
            "CONTROLS": ["UNITS KN M C"],
            "STORIES - IN SEQUENCE FROM TOP": ["STORY Level HEIGHT 3", "STORY Base ELEV 0"],
            "FRAME SECTIONS": ['FRAMESECTION R SHAPE "Concrete Rectangular" D 0.6 B 0.5'],
            "POINT COORDINATES": ["POINT A 0 0", "POINT B 4 0", "POINT C 4 4", "POINT D 0 4"],
            "LINE CONNECTIVITIES": [
                "LINE w BEAM A B 0", "LINE x BEAM B C 0", "LINE y BEAM C D 0", "LINE z BEAM D A 0"
            ],
            "LINE ASSIGNS": [
                f"LINEASSIGN {k} Level SECTION R CARDINALPT 8" for k in "wxyz"
            ],
            "AREA CONNECTIVITIES": ["AREA P FLOOR 4 A B C D 0 0 0 0"],
            "AREA ASSIGNS": [f"AREAASSIGN P Level SECTION Plate CARDINALPOINT {cardinal}"],
            "SLAB PROPERTIES": ["SHELLPROP Plate PROPTYPE Slab SLABTHICKNESS 0.15"],
            "SHELL OBJECT LOADS": ["AREALOAD P Level TYPE UNIFF DIR GRAV LC Service FVAL 3.0"],
            "POINT OBJECT LOADS": [],
            "END OF MODEL FILE": [],
        }
        raw = "\n".join(f"$ {k}\n" + "\n".join(v) for k, v in sections.items()).encode()
        source = {
            "analysis_archive": {
                "model_export_base64": base64.b64encode(raw).decode(),
                "observed_edb_sha256": "a" * 64,
                "source_data_sha256": "b" * 64,
            },
            "vs06_b1_geometry_source": {"table_reads": {
                "Area Assignments - Section Properties": _tbl(
                    "Area Assignments - Section Properties",
                    [{"UniqueName": "71", "Label": "P", "Story": "Level", "PropType": "Slab", "SectProp": "Plate"}],
                )
            }},
            "geometry_capture": {"tables": {
                "RECTANGULAR_SECTIONS": _tbl("RECTANGULAR_SECTIONS", [{"Name": "R", "DesignType": "Beam", "t2": "0.5"}], {"t2": "m"}),
                "FRAME_ASSIGNMENTS": _tbl("FRAME_ASSIGNMENTS", [
                    {"UniqueName": str(500 + i), "Label": k, "Story": "Level", "Type": "Beam", "AnalysisSect": "R", "AxisAngle": "0"}
                    for i, k in enumerate("wxyz")
                ], {"AxisAngle": "deg"}),
            }},
            "column_axial": {"r10_source": {"table_reads": {
                "Slab Property Definitions": _tbl(
                    "Slab Property Definitions",
                    [{"Name": "Plate", "PropType": "Slab", "ModelType": model_type, "Thickness": "0.15"}],
                    {"Thickness": "m"},
                )
            }}},
        }
        order = {"observed_edb_sha256": "a" * 64, "source_data_sha256": "b" * 64, "model_export_sha256": sha256(raw).hexdigest()}
        return source, order

    def test_membrane_slab_evaluates_with_model_type_tag(self):
        src, order = self._single_slab("Membrane")
        res = slab_thickness(src, order)
        self.assertEqual(res["evaluated"], 1)
        row = res["rows"][0]
        self.assertEqual(row["status"], "Meets minimum")
        self.assertEqual(row["model_type"], "Membrane")

    def test_shifted_membrane_still_rejected_and_shell_thin_unchanged(self):
        src_shift, order_shift = self._single_slab("Membrane", cardinal="MIDDLE")
        res_shift = slab_thickness(src_shift, order_shift)
        self.assertEqual(res_shift["evaluated"], 0)
        self.assertIn("unshifted top face", res_shift["rows"][0]["reason"])

        src_shell, order_shell = self._single_slab("Shell-Thin")
        res_shell = slab_thickness(src_shell, order_shell)
        self.assertEqual(res_shell["evaluated"], 1)
        self.assertNotIn("model_type", res_shell["rows"][0])


class WallMaterialAndCollinearPierTests(unittest.TestCase):
    def test_extra_material_names_queried_via_oapi(self):
        fake_sap = mock.Mock()
        fake_sap.PropMaterial.GetTypeOAPI.side_effect = lambda name: (
            (2, 0, 0) if name in ("C35", "C40/50") else (0, 0, 1)
        )
        tables = {
            "SECTION_ASSIGNMENTS": _tbl("SECTION_ASSIGNMENTS", [{"SectProp": "C60"}]),
            "SECTION_SUMMARY": _tbl("SECTION_SUMMARY", [{"Name": "C60", "Material": "C35"}]),
        }
        res = _capture_used_material_types(fake_sap, tables, extra_material_names={"C40/50", "BADMAT"})
        self.assertEqual(res["facts"]["C35"]["is_concrete"], True)
        self.assertEqual(res["facts"]["C40/50"]["is_concrete"], True)
        self.assertEqual(res["facts"]["BADMAT"]["status"], "TYPE_UNRESOLVED")
        self.assertEqual(res["status"], "PARTIAL")

    def test_collinear_two_segment_pier_merges_and_non_collinear_fails(self):
        # Two contiguous collinear segments (0..2) + (2..4) stacked over 2 stories (0..3) and (3..6).
        panels = [
            {"bottom_z_m": 0.0, "top_z_m": 3.0, "lower_edge": ["n1", "n2"], "upper_edge": ["n4", "n5"], "outline": [(0.0, 0.0), (2.0, 0.0)], "length_mm": 2000.0, "thickness_mm": 300.0},
            {"bottom_z_m": 0.0, "top_z_m": 3.0, "lower_edge": ["n2", "n3"], "upper_edge": ["n5", "n6"], "outline": [(2.0, 0.0), (4.0, 0.0)], "length_mm": 2000.0, "thickness_mm": 300.0},
            {"bottom_z_m": 3.0, "top_z_m": 6.0, "lower_edge": ["n4", "n5"], "upper_edge": ["n7", "n8"], "outline": [(0.0, 0.0), (2.0, 0.0)], "length_mm": 2000.0, "thickness_mm": 300.0},
            {"bottom_z_m": 3.0, "top_z_m": 6.0, "lower_edge": ["n5", "n6"], "upper_edge": ["n8", "n9"], "outline": [(2.0, 0.0), (4.0, 0.0)], "length_mm": 2000.0, "thickness_mm": 300.0},
        ]
        # Make slender: extend height to 10 m (> 2 * 4 m = 8 m).
        panels_slender = deepcopy(panels)
        panels_slender.extend([
            {"bottom_z_m": 6.0, "top_z_m": 10.0, "lower_edge": ["n7", "n8"], "upper_edge": ["n10", "n11"], "outline": [(0.0, 0.0), (2.0, 0.0)], "length_mm": 2000.0, "thickness_mm": 300.0},
            {"bottom_z_m": 6.0, "top_z_m": 10.0, "lower_edge": ["n8", "n9"], "upper_edge": ["n11", "n12"], "outline": [(2.0, 0.0), (4.0, 0.0)], "length_mm": 2000.0, "thickness_mm": 300.0},
        ])
        sec = _stack(panels_slender)
        self.assertEqual(sec["length_mm"], 4000.0)
        self.assertEqual(sec["thickness_mm"], 300.0)

        # L-shaped (90 deg non-collinear) -> still fails closed with exact legacy message.
        l_panels = deepcopy(panels_slender)
        l_panels[1]["outline"] = [(2.0, 0.0), (2.0, 2.0)]
        with self.assertRaisesRegex(ValueError, "^MULTIPLE_WALL_PANELS_AT_SAME_ELEVATION$"):
            _stack(l_panels)


class SlopedWallModalExclusionTests(unittest.TestCase):
    def test_allow_nonvertical_exclusions_skips_sloped_wall_and_keeps_vertical(self):
        fake_level = [mock.Mock(story="S1", elevation_m=3.0, height_m=3.0)]
        source = {
            "vs04_basis_probe": {},
            "vs06_b1_geometry_source": {"table_reads": {
                "Point Object Connectivity": {"rows": [
                    {"UniqueName": "1", "X": "0", "Y": "0", "Z": "0"},
                    {"UniqueName": "2", "X": "4", "Y": "0", "Z": "0"},
                    {"UniqueName": "3", "X": "4", "Y": "0", "Z": "3"},
                    {"UniqueName": "4", "X": "0", "Y": "0", "Z": "3"},
                    {"UniqueName": "5", "X": "0", "Y": "1", "Z": "3"},
                ]},
                "Wall Object Connectivity": {"rows": [
                    {"UniqueName": "V1", "Story": "S1", "UniquePt1": "1", "UniquePt2": "2", "UniquePt3": "3", "UniquePt4": "4"},
                    {"UniqueName": "SLOPE", "Story": "S1", "UniquePt1": "1", "UniquePt2": "2", "UniquePt3": "3", "UniquePt4": "5"},
                ]},
            }},
            "column_axial": {"r10_source": {"table_reads": {
                "Objects and Elements - Joints": {"rows": [
                    {"ElmName": "1", "GlobalX": "0", "GlobalY": "0", "GlobalZ": "0"},
                    {"ElmName": "2", "GlobalX": "4", "GlobalY": "0", "GlobalZ": "0"},
                    {"ElmName": "3", "GlobalX": "4", "GlobalY": "0", "GlobalZ": "3"},
                    {"ElmName": "4", "GlobalX": "0", "GlobalY": "0", "GlobalZ": "3"},
                ]},
                "Objects and Elements - Areas": {"rows": [
                    {"ObjName": "V1", "ObjType": "Wall", "ElmName": "E1", "ElmJt1": "1", "ElmJt2": "2", "ElmJt3": "3", "ElmJt4": "4"},
                ]},
            }}},
        }
        with mock.patch("tbdy_next.wall_modal_capture.read_story_levels", return_value=(fake_level, None)):
            with self.assertRaisesRegex(ValueError, "VERTICAL_RECTANGULAR_WALL_AT_IDENTIFIED_CUT_REQUIRED"):
                wall_cut_plan(source)
            plans, _ = wall_cut_plan(source, allow_nonvertical_exclusions=True)
            self.assertEqual(list(plans.keys()), ["V1"])


if __name__ == "__main__":
    unittest.main()
