"""Tests for per-panel slab edge releases and Mode B pier seismic shear / D-controls."""
from __future__ import annotations

import base64
from fractions import Fraction
from hashlib import sha256
import unittest
from unittest.mock import patch

from tbdy_next.engineering.column_spectral_shear import _model_controls
from tbdy_next.engineering.pier_seismic_shear import (
    _attach_vertical_seismic_controls,
    upper_shear,
    vertical_component,
)
from tbdy_next.engineering.slab_thickness import slab_thickness
from tbdy_next.engineering.wall_section import wall_sections


def _tbl(rows, units=None, key=None):
    keys = list(rows[0]) if rows else []
    out = {
        "status": "CAPTURED",
        "fields": keys,
        "rows": rows,
        "row_count": len(rows),
        "field_metadata": {
            "status": "OK",
            "field_keys": keys,
            "units_by_field": units or {},
        },
    }
    if key is not None:
        out["table_key"] = key
    return out


def _three_bay_slab_source(release_middle_twisting: bool = True):
    # Three 4m x 4m square bays in a row: F1 (x=0..4), F2 (x=4..8, TWISTING), F3 (x=8..12)
    # Plus one isolated bay F4 (x=20..24) not sharing any edge with F2
    coords = {
        "1": (0, 0), "2": (4, 0), "3": (8, 0), "4": (12, 0),
        "5": (0, 4), "6": (4, 4), "7": (8, 4), "8": (12, 4),
        "9": (20, 0), "10": (24, 0), "11": (24, 4), "12": (20, 4),
    }
    beams = [
        ("B1", "1 2"), ("B2", "2 3"), ("B3", "3 4"),
        ("B4", "5 6"), ("B5", "6 7"), ("B6", "7 8"),
        ("B7", "1 5"), ("B8", "2 6"), ("B9", "3 7"), ("B10", "4 8"),
        ("B11", "9 10"), ("B12", "10 11"), ("B13", "11 12"), ("B14", "12 9"),
    ]
    areas = {
        "F1": "1 2 6 5",
        "F2": "2 3 7 6",
        "F3": "3 4 8 7",
        "F4": "9 10 11 12",
    }
    sections = {
        "CONTROLS": ['UNITS "KN" "M" "C"'],
        "STORIES - IN SEQUENCE FROM TOP": ["STORY Level HEIGHT 3"],
        "FRAME SECTIONS": ["FRAMESECTION R SHAPE \"Concrete Rectangular\" B 0.5 D 0.6"],
        "POINT COORDINATES": [f"POINT {k} {x} {y}" for k, (x, y) in coords.items()],
        "LINE CONNECTIVITIES": [f"LINE {k} BEAM {pts} 0" for k, pts in beams],
        "LINE ASSIGNS": [f"LINEASSIGN {k} Level SECTION R CARDINALPT 8" for k, _ in beams],
        "AREA CONNECTIVITIES": [],
        "AREA ASSIGNS": [],
        "SLAB PROPERTIES": ["SHELLPROP Plate PROPTYPE Slab SLABTHICKNESS 0.15"],
        "SHELL OBJECT LOADS": [
            f"AREALOAD {lbl} Level TYPE UNIFF DIR GRAV LC Service FVAL 3.0" for lbl in areas
        ],
        "POINT OBJECT LOADS": [],
        "END OF MODEL FILE": [],
    }
    objects = []
    for i, (lbl, pts) in enumerate(areas.items(), 1):
        sections["AREA CONNECTIVITIES"].append(f"AREA {lbl} FLOOR 4 {pts} 0 0 0 0")
        sections["AREA ASSIGNS"].append(f"AREAASSIGN {lbl} Level SECTION Plate CARDINALPOINT TOP")
        objects.append({"UniqueName": str(100 + i), "Label": lbl, "Story": "Level", "PropType": "Slab", "SectProp": "Plate"})
    if release_middle_twisting:
        sections["AREA ASSIGNS"].append("AREAEDGERELEASE F2 Level 1 TWISTING")
    raw = "\n".join(f"$ {name}\n" + "\n".join(rows) for name, rows in sections.items()).encode()
    frames = [
        {"UniqueName": str(500 + i), "Label": k, "Story": "Level", "Type": "Beam", "AnalysisSect": "R", "AxisAngle": "0"}
        for i, (k, _) in enumerate(beams)
    ]
    source = {
        "analysis_archive": {
            "model_export_base64": base64.b64encode(raw).decode(),
            "observed_edb_sha256": "a" * 64,
            "source_data_sha256": "b" * 64,
        },
        "vs06_b1_geometry_source": {"table_reads": {"Area Assignments - Section Properties": _tbl(objects)}},
        "geometry_capture": {
            "tables": {
                "RECTANGULAR_SECTIONS": _tbl([{"Name": "R", "DesignType": "Beam", "t2": "0.5"}], {"t2": "m"}),
                "FRAME_ASSIGNMENTS": _tbl(frames, {"AxisAngle": "deg"}),
            }
        },
        "column_axial": {
            "r10_source": {
                "table_reads": {
                    "Slab Property Definitions": _tbl(
                        [{"Name": "Plate", "PropType": "Slab", "ModelType": "Shell-Thin", "Thickness": "0.15"}],
                        {"Thickness": "m"},
                    )
                }
            }
        },
    }
    order = {
        "observed_edb_sha256": "a" * 64,
        "source_data_sha256": "b" * 64,
        "model_export_sha256": sha256(raw).hexdigest(),
    }
    return source, order


def _mode_b_graph():
    cases = {
        "DL": {"type": "Linear Static"},
        "LL": {"type": "Linear Static"},
        "SPECX_UST": {"type": "Response Spectrum"},
        "SPECY_UST": {"type": "Response Spectrum"},
    }
    graph = {
        "G": {"operator_etabs": "Linear Add", "rows": [{"ref": "DL", "ref_type": "CASE", "factor": "1"}]},
        "Q": {"operator_etabs": "Linear Add", "rows": [{"ref": "LL", "ref_type": "CASE", "factor": "1"}]},
        "DSG1": {
            "operator_etabs": "Linear Add",
            "rows": [
                {"ref": "G", "ref_type": "COMBO", "factor": "1"},
                {"ref": "Q", "ref_type": "COMBO", "factor": "1"},
            ],
        },
        "EQZ": {"operator_etabs": "Linear Add", "rows": [{"ref": "G", "ref_type": "COMBO", "factor": "0.6953"}]},
        "EU1": {
            "operator_etabs": "Linear Add",
            "rows": [
                {"ref": "G", "ref_type": "COMBO", "factor": "1"},
                {"ref": "Q", "ref_type": "COMBO", "factor": "1"},
                {"ref": "SPECX_UST", "ref_type": "CASE", "factor": "1"},
                {"ref": "SPECY_UST", "ref_type": "CASE", "factor": "0.3"},
                {"ref": "EQZ", "ref_type": "COMBO", "factor": "0.3"},
            ],
        },
        "EUD1": {
            "operator_etabs": "Linear Add",
            "rows": [
                {"ref": "G", "ref_type": "COMBO", "factor": "1"},
                {"ref": "Q", "ref_type": "COMBO", "factor": "1"},
                {"ref": "SPECX_UST", "ref_type": "CASE", "factor": "2.5"},
                {"ref": "SPECY_UST", "ref_type": "CASE", "factor": "0.75"},
                {"ref": "EQZ", "ref_type": "COMBO", "factor": "0.3"},
            ],
        },
    }
    return cases, graph


def _static_row(v2: float):
    return [{"CaseType": "Combination", "StepType": "None", "StepNumber": "", "P": 0.0, "V2": v2, "V3": 0.0, "T": 0.0, "M2": 0.0, "M3": 0.0}]


def _env_rows(lo_v2: float, hi_v2: float):
    return [
        {"CaseType": "Combination", "StepType": "Min", "P": 0.0, "V2": lo_v2, "V3": 0.0, "T": 0.0, "M2": 0.0, "M3": 0.0},
        {"CaseType": "Combination", "StepType": "Max", "P": 0.0, "V2": hi_v2, "V3": 0.0, "T": 0.0, "M2": 0.0, "M3": 0.0},
    ]


class SlabEdgeReleaseTests(unittest.TestCase):
    def test_twisting_release_holds_panel_and_neighbors_but_unlocks_isolated_panel(self) -> None:
        res = slab_thickness(*_three_bay_slab_source(release_middle_twisting=True))
        by_label = {r["label"]: r for r in res["rows"]}
        self.assertEqual(by_label["F2"]["status"], "Missing input")
        self.assertEqual(by_label["F2"]["reason"], "Unresolved area edge release")
        self.assertEqual(by_label["F1"]["status"], "Missing input")
        self.assertEqual(by_label["F1"]["reason"], "Unresolved area edge release at neighbor F2")
        self.assertEqual(by_label["F3"]["status"], "Missing input")
        self.assertEqual(by_label["F3"]["reason"], "Unresolved area edge release at neighbor F2")
        self.assertEqual(by_label["F4"]["status"], "Meets minimum")
        self.assertIsNone(res.get("missing_input"))


class ModeBControlsAndPierShearTests(unittest.TestCase):
    def _tables(self, curves_rows, load_name="U1"):
        return {
            "Load Case Definitions - Response Spectrum": _tbl([
                {"Name": "SPECX_UST", "Function": "SPECT_UST_X", "LoadName": load_name},
                {"Name": "SPECY_UST", "Function": "SPECT_UST_Y", "LoadName": "U2"},
            ], key="Load Case Definitions - Response Spectrum"),
            "Functions - Response Spectrum - TSC-2018": _tbl(curves_rows, key="Functions - Response Spectrum - TSC-2018"),
        }

    def test_model_controls_nested_linear_add_and_user_defined_unique_d(self) -> None:
        cases, graph = _mode_b_graph()
        tables = self._tables([{"Name": "RESP_YATAY", "D": "2.5", "Direction": "Horizontal"}])
        with patch("tbdy_next.engineering.column_spectral_shear.native_graph", return_value=(tables, cases, graph)):
            ctrls = _model_controls({}, ["EU1"])
        self.assertEqual(ctrls["EU1"]["combination"], "EUD1")
        self.assertEqual(ctrls["EU1"]["d_factor"], 2.5)

    def test_model_controls_fail_closed_negative_cases(self) -> None:
        cases, graph = _mode_b_graph()
        # Multiple distinct horizontal D values -> empty
        t_multi = self._tables([
            {"Name": "R1", "D": "2.5", "Direction": "Horizontal"},
            {"Name": "R2", "D": "3.0", "Direction": "Horizontal"},
        ])
        with patch("tbdy_next.engineering.column_spectral_shear.native_graph", return_value=(t_multi, cases, graph)):
            self.assertEqual(_model_controls({}, ["EU1"]), {})
        # Vertical-only TSC-2018 function -> empty
        t_vert = self._tables([{"Name": "R1", "D": "2.5", "Direction": "Vertical"}])
        with patch("tbdy_next.engineering.column_spectral_shear.native_graph", return_value=(t_vert, cases, graph)):
            self.assertEqual(_model_controls({}, ["EU1"]), {})
        # U3 load direction -> empty
        t_u3 = self._tables([{"Name": "R1", "D": "2.5", "Direction": "Horizontal"}], load_name="U3")
        with patch("tbdy_next.engineering.column_spectral_shear.native_graph", return_value=(t_u3, cases, graph)):
            self.assertEqual(_model_controls({}, ["EU1"]), {})
        # Ambiguous target combo -> empty
        graph_amb = dict(graph)
        graph_amb["EUD1_DUP"] = dict(graph["EUD1"])
        t_ok = self._tables([{"Name": "RESP_YATAY", "D": "2.5", "Direction": "Horizontal"}])
        with patch("tbdy_next.engineering.column_spectral_shear.native_graph", return_value=(t_ok, cases, graph_amb)):
            self.assertEqual(_model_controls({}, ["EU1"]), {})

    def test_vertical_seismic_discovery_cross_check_and_upper_shear(self) -> None:
        cases, graph = _mode_b_graph()
        native_seismic = {
            "EU1": {"DL": Fraction(120859, 100000), "LL": Fraction(1, 1)}
        }
        controls = {"EU1": {"combination": "EUD1", "d_factor": 2.5}}
        _attach_vertical_seismic_controls(controls, native_seismic, graph, cases)
        vs = controls["EU1"]["vertical_seismic"]
        self.assertEqual(vs["combination"], "EQZ")
        self.assertAlmostEqual(vs["factor"], 0.3)
        self.assertEqual(vs["gravity_controls"], ["DSG1"])

        scope = {"native_static": {}, "native_seismic": native_seismic, "other": [], "controls": controls}
        key = ("P1", "0", "Bottom")
        # EU1 center = DSG1(10.0) + 0.3 * EQZ(20.0) = 16.0; radius = 100.0
        groups = {
            (*key, "DSG1"): _static_row(10.0),
            (*key, "EQZ"): _static_row(20.0),
            (*key, "EU1"): _env_rows(-84.0, 116.0),
            (*key, "EUD1"): _env_rows(-234.0, 266.0),
        }
        val, err = vertical_component(scope, groups, key)
        self.assertAlmostEqual(val, 20.0)
        self.assertAlmostEqual(err, 0.001)

        detail = {"vr_kn": 5000.0, "solid_strut_limit_kn": 8000.0, "coupled_strut_limit_kn": 6000.0}
        res = upper_shear(scope, "EU1", groups, key, {"EUD1"}, detail, (val, err))
        self.assertEqual(res["status"], "SHEAR_BOUND_SATISFIED")
        self.assertAlmostEqual(res["edz_term_kn"], 6.0)

        # Diverging cross-check fails closed
        groups_bad = dict(groups)
        groups_bad[(*key, "DSG1")] = _static_row(15.0)
        with self.assertRaisesRegex(ValueError, "VERTICAL_EARTHQUAKE_COMPONENT_CONTROLS_DIFFER"):
            vertical_component(scope, groups_bad, key)

        # Missing gravity control fails closed
        groups_missing = {k: v for k, v in groups.items() if k[3] != "DSG1"}
        with self.assertRaisesRegex(ValueError, "VERTICAL_EARTHQUAKE_SHEAR_SOURCE_UNRESOLVED"):
            vertical_component(scope, groups_missing, key)

    def test_wall_sections_includes_capacity_upper_for_mode_b(self) -> None:
        stages = {
            "analysis_setup_reconciliation": {
                "assigned_design_families": {
                    "project_role_catalog": {
                        "available_groups": {
                            "capacity_upper": ["EUD1", "EUD2"],
                            "wall_solid_upper": ["EUD5"],
                        }
                    }
                }
            }
        }
        result = wall_sections({}, stages, {"piers": [], "walls": []})
        self.assertEqual(result["wall_seismic_combinations"], ["EUD1", "EUD2", "EUD5"])


if __name__ == "__main__":
    unittest.main()
