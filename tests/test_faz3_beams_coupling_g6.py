"""Counterexample unit tests for Faz 3 coupling beams, independent beam N-M3/torsion, C29 3D detail, and G6 oracle."""
from __future__ import annotations

import base64
from hashlib import sha256
from copy import deepcopy
import math
import unittest

from tbdy_next.column_engine.section_capacity import Bar, Material, Section, _Curve, perimeter
from tbdy_next.engineering.beam_independent_design import evaluate_beam_independent_design
from tbdy_next.engineering.c29_joint_detail import (
    DETAILED_CROSSTIE_OFFSETS_MM,
    DETAILED_HOOP_Z_OFFSETS_MM,
    HOOP_Z_OFFSETS_MM,
    assign_registered_joint_bars,
    _fabrication_trial,
    check_joint_3d_congestion,
    coordinate_joint_beam_pair,
)
from tbdy_next.engineering.coupling_beam_design import evaluate_coupling_beams
from tbdy_next.engineering.g6_contract import _independent_beam_mr_knm, _require_beam_coverage, _require_beam_modifiers
from tbdy_next.engineering.beam_r10_live import BEAM_DESIGN_SUMMARY
from tbdy_next.reporting import _faz3_beam_and_c29_tables


def _synthetic_wall_beam_fixture(*, length_m: float = 3.4, v2_kn: float = 120.0, p_kn: float = 80.0, t_knm: float = 8.0, add_release: bool = False):
    e2k = (
        '$ FRAME SECTIONS\n'
        '  FRAMESECTION "B60x70" MATERIAL "C35/45" SHAPE "Concrete Rectangular" D 0.7 B 0.6\n'
        '  FRAMESECTION "B60x70" I2MOD 0.35 I3MOD 0.35\n'
        '$ LINE ASSIGNS\n'
        '  LINEASSIGN "B78" "+4.50" SECTION "B60x70"\n'
        '  LINEASSIGN "B32" "+4.50" SECTION "B60x70"\n'
        + ('  LINEASSIGN "B165" "+4.50" SECTION "B60x70" RELEASE "TI"\n' if add_release else '  LINEASSIGN "B165" "+4.50" SECTION "B60x70"\n')
    )
    b64 = base64.b64encode(e2k.encode("utf-8")).decode("ascii")
    source = {
        "analysis_archive": {"model_export_base64": b64, "source_data_sha256": "a"*64},
        "analysis_basis": {"source_data_sha256": "a"*64, "design_groups": {"gravity": ["Grav_Ult"], "ductile": ["Duct_SeisX"]}},
        "geometry_capture": {
            "tables": {
                "BEAM_CONNECTIVITY": {
                    "status": "CAPTURED",
                    "row_count": 2,
                    "rows": [
                        {"UniqueName": "767", "Story": "+4.50", "BeamBay": "B165", "UniquePtI": "P1", "UniquePtJ": "P2"},
                        {"UniqueName": "556", "Story": "+4.50", "BeamBay": "B78", "UniquePtI": "P2", "UniquePtJ": "P3"},
                    ],
                },
                "COLUMN_CONNECTIVITY": {
                    "status": "CAPTURED",
                    "row_count": 1,
                    "rows": [{"UniqueName": "C1", "Story": "+4.50", "ColumnBay": "C30", "UniquePtI": "P3B", "UniquePtJ": "P3"}],
                },
                "RECTANGULAR_SECTIONS": {
                    "status": "CAPTURED",
                    "row_count": 2,
                    "rows": [
                        {"Name": "B60x70", "t3": "0.7", "t2": "0.6"},
                        {"Name": "Column_80x80", "t3": "0.8", "t2": "0.8"},
                    ],
                },
                "FRAME_ASSIGNMENTS": {
                    "status": "CAPTURED",
                    "row_count": 3,
                    "rows": [
                        {"UniqueName": "767", "AnalysisSect": "B60x70"},
                        {"UniqueName": "556", "AnalysisSect": "B60x70"},
                        {"UniqueName": "C1", "AnalysisSect": "Column_80x80"},
                    ],
                },
            }
        },
        "vs06_b1_geometry_source": {
            "table_reads": {
                "Point Object Connectivity": {
                    "status": "CAPTURED",
                    "row_count": 12,
                    "rows": [
                        {"UniqueName": "P1", "X": "0.0", "Y": "2.0", "Z": "4.5"},
                        {"UniqueName": "P2", "X": str(length_m), "Y": "2.0", "Z": "4.5"},
                        {"UniqueName": "P3", "X": str(length_m + 5.0), "Y": "2.0", "Z": "4.5"},
                        {"UniqueName": "P3B", "X": str(length_m + 5.0), "Y": "2.0", "Z": "0.0"},
                        # Wall W1 along Y at X=0.0 (Y in [0, 4.4], Z in [0, 4.5] so top edge is at Z=4.5)
                        {"UniqueName": "W1A", "X": "0.0", "Y": "0.0", "Z": "0.0"},
                        {"UniqueName": "W1B", "X": "0.0", "Y": "4.4", "Z": "0.0"},
                        {"UniqueName": "W1C", "X": "0.0", "Y": "4.4", "Z": "4.5"},
                        {"UniqueName": "W1D", "X": "0.0", "Y": "0.0", "Z": "4.5"},
                        # Wall W2 along Y at X=length_m (Z in [0, 4.5])
                        {"UniqueName": "W2A", "X": str(length_m), "Y": "0.0", "Z": "0.0"},
                        {"UniqueName": "W2B", "X": str(length_m), "Y": "4.4", "Z": "0.0"},
                        {"UniqueName": "W2C", "X": str(length_m), "Y": "4.4", "Z": "4.5"},
                        {"UniqueName": "W2D", "X": str(length_m), "Y": "0.0", "Z": "4.5"},
                    ],
                },
                "Wall Object Connectivity": {
                    "status": "CAPTURED",
                    "row_count": 2,
                    "rows": [
                        {"UniqueName": "W1", "Story": "+4.50", "WallBay": "W1", "UniquePt1": "W1A", "UniquePt2": "W1B", "UniquePt3": "W1C", "UniquePt4": "W1D"},
                        {"UniqueName": "W2", "Story": "+4.50", "WallBay": "W2", "UniquePt1": "W2A", "UniquePt2": "W2B", "UniquePt3": "W2C", "UniquePt4": "W2D"},
                    ],
                },
                "Area Assignments - Section Properties": {
                    "status": "CAPTURED",
                    "row_count": 2,
                    "rows": [
                        {"UniqueName": "W1", "PropType": "Wall", "SectProp": "Wall_40cm"},
                        {"UniqueName": "W2", "PropType": "Wall", "SectProp": "Wall_40cm"},
                    ],
                },
                "Wall Property Definitions - Specified": {
                    "status": "CAPTURED",
                    "row_count": 1,
                    "rows": [{"Name": "Wall_40cm", "Thickness": "0.4"}],
                },
            }
        },
        "pier_section_forces": {
            "read": {
                "tables": {
                    "table_reads": {
                        "Area Assignments - Pier Labels": {
                            "rows": [
                                {"UniqueName": "W1", "PierName": "P4"},
                                {"UniqueName": "W2", "PierName": "P5"},
                            ]
                        }
                    }
                }
            }
        },
        "column_axial": {
            "r10_source": {
                "beam_force_source": {
                    "api": "Results.FrameForce", "units_code": 6, "errors": {}, "rowsets": {},
                }
            }
        },
    }

    bar_area_20 = math.pi * 20.0 * 20.0 / 4.0
    bars = [
        {"x2_mm": 290.0, "x3_mm": -250.0, "area_mm2": bar_area_20, "diameter_mm": 20},
        {"x2_mm": 290.0, "x3_mm": -80.0, "area_mm2": bar_area_20, "diameter_mm": 20},
        {"x2_mm": 290.0, "x3_mm": 80.0, "area_mm2": bar_area_20, "diameter_mm": 20},
        {"x2_mm": 290.0, "x3_mm": 250.0, "area_mm2": bar_area_20, "diameter_mm": 20},
        {"x2_mm": -290.0, "x3_mm": -250.0, "area_mm2": bar_area_20, "diameter_mm": 20},
        {"x2_mm": -290.0, "x3_mm": -80.0, "area_mm2": bar_area_20, "diameter_mm": 20},
        {"x2_mm": -290.0, "x3_mm": 80.0, "area_mm2": bar_area_20, "diameter_mm": 20},
        {"x2_mm": -290.0, "x3_mm": 250.0, "area_mm2": bar_area_20, "diameter_mm": 20},
    ]
    sel = {
        "bars": bars,
        "area_top_mm2": 4.0 * bar_area_20,
        "area_bottom_mm2": 4.0 * bar_area_20,
        "effective_top_centroid_mm": 60.0,
        "effective_bottom_centroid_mm": 60.0,
        "max_longitudinal_diameter_mm": 20,
        "capacity": {"positive_m3_knm": 310.0, "negative_m3_knm": -310.0},
    }

    def _beam_rec(uid: str, pi: str, pj: str, L_mm: float, off_j: float):
        ln = L_mm - off_j
        return {
            "member_id": uid,
            "label": {"767":"B165","555":"B32","556":"B78"}[uid],
            "story": "+4.50",
            "section_name": "B60x70",
            "point_i": pi,
            "point_j": pj,
            "width_mm": 600.0,
            "height_mm": 700.0,
            "fyk_mpa": 500.0,
            "length_mm": L_mm,
            "clear_span_mm": ln,
            "end_offsets_mm": {"I": 0.0, "J": off_j},
            "ends": {
                "I": {"target_station_m": 0.0, "engineer_selection": deepcopy(sel)},
                "J": {"target_station_m": (L_mm - off_j) / 1000.0, "engineer_selection": deepcopy(sel)},
            },
            "engineer_midspan": deepcopy(sel),
            "engineer_shear_ve": {
                "gravity_shear_vdy_kn": 50.0,
                "scenario_ve_kn": 50.0 + 1.4 * 620.0 / (ln / 1000.0),
            },
            "engineer_stirrups": {
                "fywd_mpa": 500.0 / 1.15,
                "effective_depth_mm": 640.0,
                "vr_max_kn": 1971.2,
                "confinement": {"diameter_mm": 10, "spacing_mm": 90.0, "asw_mm2": 314.159265,
                                "zone_length_mm": 1400.0, "vr_conservative_kn": 971.3},
                "span": {"diameter_mm": 10, "spacing_mm": 90.0, "asw_mm2": 314.159265, "vr_conservative_kn": 1247.0},
            },
            "selected_design": {"status": "CONDITIONAL_DESIGN_CALCULATED"},
        }

    # Add collinear beam on West side of W1 as well so both ends of 767 have continuity, or let W1 be coplanar/continuous!
    source["vs06_b1_geometry_source"]["table_reads"]["Point Object Connectivity"]["rows"].append(
        {"UniqueName": "P0", "X": "-5.0", "Y": "2.0", "Z": "4.5"}
    )
    source["geometry_capture"]["tables"]["BEAM_CONNECTIVITY"]["rows"].append(
        {"UniqueName": "555", "Story": "+4.50", "BeamBay": "B32", "UniquePtI": "P0", "UniquePtJ": "P1"}
    )
    source["geometry_capture"]["tables"]["FRAME_ASSIGNMENTS"]["rows"].append(
        {"UniqueName": "555", "AnalysisSect": "B60x70"}
    )
    for table in source["geometry_capture"]["tables"].values():
        table["row_count"] = len(table["rows"])
    r10 = source["column_axial"]["r10_source"]
    r10.update(schema="tbdy.next.r10-live-source.v1", model_locked_before=True, model_locked_after=True,
               units_before=6, units_after=6, table_reads={})

    def table(name, rows, units):
        r10["table_reads"][name] = {"table_key": name, "status": "CAPTURED", "fields": list(rows[0]),
            "row_count": len(rows), "rows": rows, "field_metadata": {"status": "OK", "table_version": 2 if name == BEAM_DESIGN_SUMMARY else 1,
            "units_by_field": {key: units.get(key, "") for key in rows[0]}}}

    mesh, design, station_assignments = [], [], []
    for member in source["geometry_capture"]["tables"]["BEAM_CONNECTIVITY"]["rows"]:
        uid = member["UniqueName"]
        elm = uid + "-1"
        mesh.append(dict(Story="+4.50", ObjType="Frame", ObjName=uid, ElmName=elm,
                         ElmJtI=member["UniquePtI"], ElmJtJ=member["UniquePtJ"]))
        station_assignments.append(dict(Story="+4.50", UniqueName=uid, StationOpt="Max Spacing",
                                        MaxSpacing="1.5", MinStations="None"))
        end = {"767": length_m, "556": 4.6, "555": 5.0}[uid]
        native = []
        for sta in (0.0, 1.5 if end > 1.5 else end/2, end):
            design.append(dict(UniqueName=uid, Station=str(sta), DesignSect="B60x70"))
            for lc, step, sign in (("Grav_Ult", "Single Value", 1), ("Duct_SeisX", "Max", 1), ("Duct_SeisX", "Min", -1)):
                native.append(dict(Obj=uid, ObjSta=sta, Elm=elm, ElmSta=sta, LoadCase=lc, StepType=step,
                                   StepNum=0.0, P=-sign*p_kn, V2=sign*(50.0 if lc == "Grav_Ult" else v2_kn),
                                   V3=0.0, T=sign*t_knm, M2=0.0, M3=sign*(140.0 if sta==end else -180.0)))
        r10["beam_force_source"]["rowsets"][uid] = {**{k: [row[k] for row in native] for k in native[0]},
                                                     "NumberResults": len(native), "pRetVal": 0}
    table(BEAM_DESIGN_SUMMARY, design, {"Station": "m"})
    table("Objects and Elements - Frames", mesh, {})
    table("Frame Assignments - Output Stations", station_assignments, {"MaxSpacing": "m"})
    table("Objects and Elements - Joints", [
        dict(ElmName=r["UniqueName"], GlobalX=r["X"], GlobalY=r["Y"], GlobalZ=r["Z"])
        for r in source["vs06_b1_geometry_source"]["table_reads"]["Point Object Connectivity"]["rows"]],
        dict.fromkeys(("GlobalX", "GlobalY", "GlobalZ"), "m"))

    stages = {
        "analysis_setup_reconciliation": {"archived_analysis_order": {"status":"ARCHIVED_SOLVER_FIRST_ORDER_MATCHED",
            "source_data_sha256":"a"*64,"model_export_sha256":sha256(e2k.encode()).hexdigest()}},
        "column_axial": {"combination_plan": {"combinations": [
            {"name": "Grav_Ult", "force_semantics": "STATIC_SIGNED_VECTOR"},
            {"name": "Duct_SeisX", "force_semantics": "SCALAR_COMPONENT_ENVELOPE"}]}},
        "beam_r10": {
            "beams": [
                _beam_rec("767", "P1", "P2", length_m * 1000.0, 0.0),
                _beam_rec("556", "P2", "P3", 5000.0, 400.0),
                _beam_rec("555", "P0", "P1", 5000.0, 0.0),
            ]
        }
    }
    return source, stages


class Faz3BeamsCouplingG6Tests(unittest.TestCase):
    @staticmethod
    def _with_c35(src: dict, stg: dict) -> tuple[dict, dict]:
        for row in src["geometry_capture"]["tables"]["RECTANGULAR_SECTIONS"]["rows"]:
            row["Material"] = "C35"
        stg["extra"] = {
            "checks": [{
                "check_id": "concrete_fck_25",
                "items": [{"material_name": "C35", "fck_mpa": "35.0"}],
            }]
        }
        return src, stg

    def test_coupling_beam_qualifies_7_6_8_1_and_rejects_short_or_high_shear_spandrel(self):
        src, stg = self._with_c35(*_synthetic_wall_beam_fixture(length_m=3.4, v2_kn=120.0))
        res = evaluate_coupling_beams(src, stg)
        self.assertEqual(res["role_review_count"], 1)
        self.assertEqual(res["satisfied_count"], 1)
        self.assertEqual(res["not_applicable_count"], 2)
        b767 = next(r for r in res["beams"] if r["member_id"] == "767")
        self.assertEqual(b767["status"], "TBDY_7_6_8_QUALIFIED_FRAME_BEAM_DESIGN")
        self.assertAlmostEqual(b767["physical_clear_span_mm"], 3000.0)
        self.assertGreater(b767["ln_over_h_physical"], 4.28)

        # TBDY 2018 §7.6.8.2 Eq. (7.20): ln/h > 2.0 OR V <= 1.5 * bw * d * fctd qualifies for Chapter 7.4 rules.
        # Short span with low shear (ln/h <= 2.0, V <= limit) does NOT require diagonal cage.
        src_short_low, stg_short_low = self._with_c35(*_synthetic_wall_beam_fixture(length_m=1.6, v2_kn=120.0))
        res_short_low = evaluate_coupling_beams(src_short_low, stg_short_low)
        b_short_low = next(r for r in res_short_low["beams"] if r["member_id"] == "767")
        self.assertTrue(b_short_low["qualifies_for_tbdy_7_4_ductile_beam"])
        self.assertFalse(b_short_low["diagonal_reinforcement_required"])
        self.assertNotIn("TBDY_7_6_8_2_DIAGONAL_CAGE_REQUIRED", b_short_low["failures"])

        # Long span with high shear (ln/h > 2.0, V > limit) does NOT require diagonal cage.
        src_long_high, stg_long_high = self._with_c35(*_synthetic_wall_beam_fixture(length_m=3.4, v2_kn=850.0))
        res_long_high = evaluate_coupling_beams(src_long_high, stg_long_high)
        b_long_high = next(r for r in res_long_high["beams"] if r["member_id"] == "767")
        self.assertTrue(b_long_high["qualifies_for_tbdy_7_4_ductile_beam"])
        self.assertFalse(b_long_high["diagonal_reinforcement_required"])
        self.assertNotIn("TBDY_7_6_8_2_DIAGONAL_CAGE_REQUIRED", b_long_high["failures"])

        # Counterexample: BOTH fail (short span ln/h <= 2.0 AND high shear V > limit) -> diagonal cage required.
        src_both, stg_both = self._with_c35(*_synthetic_wall_beam_fixture(length_m=1.6, v2_kn=850.0))
        res_both = evaluate_coupling_beams(src_both, stg_both)
        self.assertEqual(res_both["failed_count"], 1)
        b_both = next(r for r in res_both["beams"] if r["member_id"] == "767")
        self.assertEqual(b_both["status"], "NUMERICAL_EXCEEDANCE")
        self.assertTrue(b_both["diagonal_reinforcement_required"])
        self.assertIn("TBDY_7_6_8_2_DIAGONAL_CAGE_REQUIRED", b_both["failures"])
        self.assertEqual(b_both["diagonal_reinforcement"]["tbdy_clause"], "TBDY 2018 §7.6.8.2 / Eq. 7.21")

    def test_coupling_beam_evaluates_when_selected_design_already_exceeds(self):
        src, stg = self._with_c35(*_synthetic_wall_beam_fixture(length_m=3.4, v2_kn=120.0))
        stg["beam_r10"]["beams"][0]["selected_design"]["status"] = "NUMERICAL_EXCEEDANCE"
        res = evaluate_coupling_beams(src, stg)
        beam = next(r for r in res["beams"] if r["member_id"] == "767")
        self.assertNotEqual(beam["status"], "HOLD")
        self.assertNotEqual(beam.get("reason"), "SELECTED_BEAM_DESIGN_OR_FORCES_UNAVAILABLE")
        self.assertGreaterEqual(res["evaluated_count"], 1)

    def test_coupling_beam_uses_assigned_groups_when_analysis_basis_absent(self):
        src, stg = self._with_c35(*_synthetic_wall_beam_fixture(length_m=3.4, v2_kn=120.0))
        src.pop("analysis_basis")
        stg["column_axial"]["combination_plan"]["source"] = "ASSIGNED_DESIGN"
        stg["column_axial"]["combination_plan"]["design_assignment"] = {
            "groups": {"gravity": ["Grav_Ult"], "ductile": ["Duct_SeisX"]},
        }
        res = evaluate_coupling_beams(src, stg)
        beam = next(r for r in res["beams"] if r["member_id"] == "767")
        self.assertNotEqual(beam.get("reason"), "SELECTED_BEAM_DESIGN_OR_FORCES_UNAVAILABLE")
        self.assertGreaterEqual(res["evaluated_count"], 1)

    def test_coupling_beam_holds_when_no_design_groups_are_available(self):
        src, stg = self._with_c35(*_synthetic_wall_beam_fixture(length_m=3.4, v2_kn=120.0))
        src.pop("analysis_basis")
        res = evaluate_coupling_beams(src, stg)
        beam = next(r for r in res["beams"] if r["member_id"] == "767")
        self.assertEqual(beam["status"], "HOLD")
        self.assertEqual(beam.get("reason"), "SELECTED_BEAM_DESIGN_OR_FORCES_UNAVAILABLE")

    def test_beam_independent_design_catches_axial_torsion_crushing_and_e2k_release(self):
        src, stg = self._with_c35(*_synthetic_wall_beam_fixture(length_m=3.4, v2_kn=120.0, p_kn=100.0, t_knm=10.0))
        ok = evaluate_beam_independent_design(src, stg)
        self.assertEqual(ok["uls_axial_flexure_torsion_status"], "ALL_3_BEAMS_ULS_QUALIFIED")
        self.assertLess(ok["max_axial_interval_box_utilization"], 1.0)

        # Counterexample 1: axial force |P| > 0.10 * Ac * fck (0.10 * 600 * 700 * 35 / 1000 = 1470 kN)
        src_ax, stg_ax = self._with_c35(*_synthetic_wall_beam_fixture(p_kn=1600.0))
        bad_ax = evaluate_beam_independent_design(src_ax, stg_ax)
        self.assertEqual(bad_ax["uls_axial_flexure_torsion_status"], "EXCEEDANCE_DETECTED")
        self.assertLess(bad_ax["tbdy_7_4_1_2_axial_qualified_beams"], 3)

        # Counterexample 2: TS 500 Eq. 8.23 combined shear + torsion web crushing > 0.22 * fcd
        src_t, stg_t = self._with_c35(*_synthetic_wall_beam_fixture(v2_kn=900.0, t_knm=350.0))
        bad_t = evaluate_beam_independent_design(src_t, stg_t)
        self.assertEqual(bad_t["uls_axial_flexure_torsion_status"], "EXCEEDANCE_DETECTED")
        self.assertGreater(bad_t["combined_web_crushing_exceedances"], 0)

        # Counterexample 3: frame release in E2K invalidates zero-release audit
        src_rel, stg_rel = self._with_c35(*_synthetic_wall_beam_fixture(add_release=True))
        bad_rel = evaluate_beam_independent_design(src_rel, stg_rel)
        self.assertFalse(bad_rel["e2k_modifiers_and_releases"]["verified"])
        self.assertEqual(bad_rel["uls_axial_flexure_torsion_status"], "MODEL_ASSUMPTIONS_UNVERIFIED")

    def test_assigned_population_is_independent_of_force_success(self):
        src, stg = self._with_c35(*_synthetic_wall_beam_fixture())
        for mode in ("control", "mixed", "unassigned", "empty", "truncated", "absent_case", "cut", "missing_member"):
            with self.subTest(mode=mode):
                changed, stages = deepcopy(src), deepcopy(stg)
                row = changed["column_axial"]["r10_source"]["beam_force_source"]["rowsets"]["767"]
                if mode == "mixed":
                    for key, values in row.items():
                        if isinstance(values, list):
                            values.append("OTHER" if key == "LoadCase" else values[0])
                    row["NumberResults"] += 1
                    row["P"][-1] = 1e8
                elif mode == "unassigned":
                    row["LoadCase"] = ["OTHER-" + x for x in row["LoadCase"]]
                elif mode == "empty":
                    row["M3"] = []
                elif mode == "truncated":
                    row["ElmSta"].pop()
                elif mode in ("absent_case", "cut"):
                    keep = [i for i in range(row["NumberResults"])
                            if (row["LoadCase"][i] != "Grav_Ult" if mode == "absent_case" else row["ObjSta"][i] != 1.5)]
                    for key, values in list(row.items()):
                        if isinstance(values, list):
                            row[key] = [values[i] for i in keep]
                    row["NumberResults"] = len(keep)
                elif mode == "missing_member":
                    stages["beam_r10"]["beams"].pop(0)
                result = evaluate_beam_independent_design(changed, stages)
                html = _faz3_beam_and_c29_tables({"beam_independent_design": result})
                self.assertEqual(result["beam_count"], 3)
                if mode in ("control", "mixed"):
                    _require_beam_coverage(result, 3)
                    self.assertIn("ALL_3_BEAMS_ULS_QUALIFIED", html)
                    self.assertEqual(result["demand_coverage"]["imported"], 27 + int(mode == "mixed"))
                    self.assertEqual(result["native_force_vectors_checked"], 27)
                    self.assertAlmostEqual(result["max_axial_over_0_10_ac_fck"], 80/1470)
                else:
                    self.assertIn("DEMAND_SCOPE_INCOMPLETE", html)
                    self.assertEqual(result["qualified_beam_count"], 2)
                    self.assertGreater(result["demand_coverage"]["missing"], 0)
                    with self.assertRaisesRegex(ValueError, "G6_BEAM_DEMAND_SCOPE_INCOMPLETE"):
                        _require_beam_coverage(result, 3)

    def test_c29_3d_congestion_detector_catches_unshifted_clash_and_passes_registered_layers(self):
        col_bars, _, _ = perimeter(800.0, 800.0, 40.0, 10.0, 16.0, n2=9, n3=9)
        sel_x = {
            "top_continuous": {"count": 2, "diameter_mm": 12},
            "top_additional": {"count": 5, "diameter_mm": 20},
            "bottom_continuous": {"count": 2, "diameter_mm": 14},
            "bottom_additional": {"count": 4, "diameter_mm": 16},
        }
        sel_y = {
            "top_continuous": {"count": 2, "diameter_mm": 12},
            "top_additional": {"count": 3, "diameter_mm": 22},
            "bottom_continuous": {"count": 2, "diameter_mm": 14},
            "bottom_additional": {"count": 2, "diameter_mm": 22},
        }
        # Naive 2D overlay puts both X and Y at z=+290 and x3=-254 near column bar -256.5 -> clash!
        naive_x = [(290.0, -254.0, 20), (290.0, 0.0, 20), (-290.0, -254.0, 16)]
        naive_y = [(290.0, -254.0, 22), (-290.0, -254.0, 22)]
        clash_res = check_joint_3d_congestion(
            col_bars,
            [("541", False, (-500.0, 0.0), naive_x), ("533", True, (-500.0, 0.0), naive_y)],
            is_roof=False,
            include_hoops=False,
        )
        self.assertFalse(clash_res["collision_free"])
        self.assertLess(clash_res["min_nonbearing_clearance_mm"], 0.0)

        # Registered Y-outer / X-inner lanes + 9 Φ10 joint hoops & crossties (max pitch 86 mm <= 100 mm)
        reg_x = assign_registered_joint_bars(sel_x, 600.0, is_y_beam=False, y_outer_layer=True)
        reg_y = assign_registered_joint_bars(sel_y, 600.0, is_y_beam=True, y_outer_layer=True)
        clear_res = check_joint_3d_congestion(
            col_bars,
            [("541", False, (-500.0, 0.0), reg_x), ("533", True, (-500.0, 0.0), reg_y)],
            is_roof=False,
            include_hoops=True,
        )
        self.assertFalse(clear_res["collision_free"])
        self.assertLess(clear_res["min_nonbearing_clearance_mm"], 0)
        self.assertEqual(clear_res["expected_pairs"], clear_res["checked_pairs"] + len(clear_res["exempt_pairs"]))
        pitches = [b - a for a, b in zip(HOOP_Z_OFFSETS_MM, HOOP_Z_OFFSETS_MM[1:])]
        self.assertLessEqual(max(pitches), 90.0)

    def test_bar_pair_identity_tangency_continuation_and_orthogonal_geometry(self):
        for gap, expected in ((5,-15),(20,0),(30,10)):
            result = check_joint_3d_congestion((), [("A",False,(0,100),[(0,0,20),(0,gap,20)])],
                                               is_roof=False,include_hoops=False)
            self.assertEqual(result["checked_pairs"],1)
            self.assertAlmostEqual(result["min_nonbearing_clearance_mm"],expected)
            self.assertEqual(result["collision_free"],expected >= 0)
        pair = [("A",False,(-100,0),[(0,0,20)]),("B",False,(0,100),[(0,0,20)])]
        through = {"BEAM_A_0":"JOINT6/THROUGH1","BEAM_B_0":"JOINT6/THROUGH1"}
        for ids, count in ((None,1),(through,0)):
            out=check_joint_3d_congestion((),pair,is_roof=False,include_hoops=False,continuations=ids)
            self.assertEqual(out["clash_pair_count"],count)
        pair[1]=("B",True,(0,100),[(0,0,20)])
        out=check_joint_3d_congestion((),pair,is_roof=False,include_hoops=False,continuations=through)
        self.assertEqual(out["min_nonbearing_clearance_mm"],-20)

    def test_fabrication_trial_keeps_different_diameters_and_corner_bend_as_physical_conflicts(self):
        bars, _, _ = perimeter(800, 800, 40, 10, 16, n2=9, n3=9)
        entries = [("a", False, (-500,0), [(260,42,20),(-260,-42,20)]),
                   ("b", False, (0,500), [(260,42,20),(-260,-42,16)])]
        beams = {u: {"clear_span_mm": 5200} for u in ("a", "b")}
        trial = _fabrication_trial("joint", entries, beams, bars, False, (435,1.38),
                                   {"tie_diameter_mm":10}, {"t2_mm":800,"cover_to_tie_mm":40})
        self.assertEqual(len(trial["proposed_marks"]), 1)
        self.assertEqual(trial["proposed_marks"][0]["segments"], ["BEAM_a_0", "BEAM_b_0"])
        self.assertTrue(trial["proposed_marks"][0]["both_clear_spans_fit_proposed_development"])
        self.assertEqual(set(trial["unpaired_end_segments"]), {"BEAM_a_1", "BEAM_b_1"})
        self.assertGreater(trial["straight_clash_families"]["BEAM/BEAM"], 0)
        self.assertAlmostEqual(trial["corner_hook"]["surface_clearance_mm"], 17-(2*17**2)**0.5)
        self.assertIn("CLOSED_HOOP_CORNER_BEND_INTERFERENCE", trial["outstanding"])
        moved, _, spacing = perimeter(800, 800, 40, 10, 16, 9, 9, corner_inset_mm=7)
        self.assertEqual(sum(old != new for old,new in zip(bars, moved)), 4)
        self.assertAlmostEqual(spacing, (78.5**2 + 7**2)**.5 - 16)
        positive = _fabrication_trial("joint", entries, beams, moved, False, (435,1.38),
                                      {"tie_diameter_mm":10}, {"t2_mm":800,"cover_to_tie_mm":40})
        self.assertEqual(positive["corner_hook"]["bar_centre_xy_mm"], [335, 335])
        self.assertAlmostEqual(positive["corner_hook"]["surface_clearance_mm"], 17-10*2**.5)
        self.assertNotIn("CLOSED_HOOP_CORNER_BEND_INTERFERENCE", positive["outstanding"])
        self.assertIn("CROSSTIE_HOOK_RETURN_PATHS", positive["outstanding"])
        with self.assertRaisesRegex(ValueError, "CORNER_OUTSIDE"):
            perimeter(800, 800, 40, 10, 16, 9, 9, corner_inset_mm=86)

    def test_coordinated_c29_joint_detail_clears_clashes_hooks_and_rejects_short_span(self):
        col_bars, _, _ = perimeter(
            800.0, 800.0, 40.0, 10.0, 16.0,
            n2=9, n3=9, corner_inset_mm=7.0,
        )
        bond = (500.0 / 1.15, 0.35 * (35.0 ** 0.5) / 1.5)
        def _sel(tc, td, ta, tad, bc, bd, ba, bad):
            return {
                "top_continuous": {"count": tc, "diameter_mm": td},
                "top_additional": {"count": ta, "diameter_mm": tad},
                "bottom_continuous": {"count": bc, "diameter_mm": bd},
                "bottom_additional": {"count": ba, "diameter_mm": bad},
            }

        s788 = _sel(2, 20, 3, 22, 2, 14, 2, 22)
        s789 = _sel(2, 20, 2, 25, 2, 14, 2, 22)
        s778 = _sel(2, 16, 3, 20, 2, 14, 2, 22)
        s791 = _sel(2, 12, 1, 24, 2, 14, 1, 22)

        x_pair = coordinate_joint_beam_pair(
            "40", "788", s788, 600.0, 6200.0, "789", s789, 600.0, 6200.0,
            is_y_beam=False, bond_strengths=bond,
        )
        y_pair = coordinate_joint_beam_pair(
            "40", "778", s778, 600.0, 7200.0, "791", s791, 400.0, 3000.0,
            is_y_beam=True, bond_strengths=bond,
        )

        self.assertEqual(x_pair["unpaired_end_segments"], [])
        self.assertEqual(y_pair["unpaired_end_segments"], [])
        self.assertEqual(len(y_pair["hook_segments"]), 2)
        self.assertEqual(
            sum(1 for m in y_pair["bar_marks"] if m["route"] == "STANDARD_90_HOOK_IN_CORE"),
            2,
        )
        self.assertTrue(all(
            m["development_satisfied"]
            for m in x_pair["bar_marks"] + y_pair["bar_marks"]
        ))

        beam_entries = [
            ("788", False, (-500.0, 0.0), x_pair["w_placed"]),
            ("789", False, (0.0, 500.0), x_pair["e_placed"]),
            ("778", True, (-500.0, 0.0), y_pair["w_placed"]),
            ("791", True, (0.0, 500.0), y_pair["e_placed"]),
        ]
        res = check_joint_3d_congestion(
            col_bars,
            beam_entries,
            is_roof=False,
            include_hoops=True,
            continuations={**x_pair["continuations"], **y_pair["continuations"]},
            crosstie_offsets_mm=DETAILED_CROSSTIE_OFFSETS_MM,
            hoop_z_offsets_mm=DETAILED_HOOP_Z_OFFSETS_MM,
            include_crosstie_hooks=True,
            extra_segments=x_pair["hook_segments"] + y_pair["hook_segments"],
        )
        self.assertTrue(res["collision_free"])
        self.assertEqual(res["clash_pair_count"], 0)
        self.assertGreaterEqual(res["min_nonbearing_clearance_mm"], 1.0)
        self.assertLessEqual(
            max(b - a for a, b in zip(
                DETAILED_HOOP_Z_OFFSETS_MM,
                DETAILED_HOOP_Z_OFFSETS_MM[1:],
            )),
            90.0,
        )

        # Counterexample: colliding hook or insufficient opposite clear span must fail closed
        short = coordinate_joint_beam_pair(
            "40", "788", s788, 600.0, 6200.0, "789", s789, 600.0, 500.0,
            is_y_beam=False, bond_strengths=bond,
        )
        self.assertGreater(len(short["unpaired_end_segments"]), 0)
        self.assertTrue(any(not m["development_satisfied"] for m in short["bar_marks"]))

    def test_stiffness_defaults_mixed_missing_and_archive_identity(self):
        for mode in ("default","explicit","quarter","missing","mixed","object","stale_export","wrong_source"):
            with self.subTest(mode=mode):
                src, stages = self._with_c35(*_synthetic_wall_beam_fixture())
                arc = src["analysis_archive"]
                deck = base64.b64decode(arc["model_export_base64"]).decode()
                if mode in ("explicit","quarter","stale_export"):
                    deck = deck.replace("I3MOD 0.35", "I3MOD 0.35 JMOD " + ("0.25" if mode=="quarter" else "1.0"))
                elif mode == "missing":
                    deck = deck.replace('FRAMESECTION "B60x70" MATERIAL','FRAMESECTION "Removed" MATERIAL')
                elif mode == "mixed":
                    deck = deck.replace("$ LINE ASSIGNS", 'FRAMESECTION "S2" SHAPE "Concrete Rectangular"\n'
                        'FRAMESECTION "S2" I2MOD 0.35 I3MOD 0.35 JMOD 0.25\n$ LINE ASSIGNS')
                    deck = deck.replace('"B165" "+4.50" SECTION "B60x70"', '"B165" "+4.50" SECTION "S2"')
                    src["geometry_capture"]["tables"]["FRAME_ASSIGNMENTS"]["rows"][0]["AnalysisSect"] = "S2"
                    stages["beam_r10"]["beams"][0]["section_name"] = "S2"
                elif mode == "object":
                    deck = deck.replace('"B32" "+4.50"', '"B32" "+4.50" JMOD 0.25')
                elif mode == "wrong_source":
                    arc["source_data_sha256"] = "b"*64
                arc["model_export_base64"] = base64.b64encode(deck.encode()).decode()
                if mode != "stale_export":
                    stages["analysis_setup_reconciliation"]["archived_analysis_order"]["model_export_sha256"] = sha256(deck.encode()).hexdigest()
                res = evaluate_beam_independent_design(src,stages)
                audit = res["e2k_modifiers_and_releases"]
                if mode in ("default","explicit"):
                    _require_beam_modifiers(res, stages)
                    self.assertEqual(audit["sections"]["B60x70"]["jmod_origin"],
                                     "EXPLICIT" if mode=="explicit" else "CSI_SECTION_DEFAULT")
                    self.assertEqual(res["qualified_beam_count"],3)
                else:
                    self.assertIn("MODEL_ASSUMPTIONS_UNVERIFIED", _faz3_beam_and_c29_tables({"beam_independent_design":res}))
                    with self.assertRaisesRegex(ValueError, "G6_E2K_BEAM_RELEASES_OR_MODIFIERS"):
                        _require_beam_modifiers(res, stages)
                    if mode in ("mixed","object"):
                        self.assertEqual(res["qualified_beam_count"],2)

    def test_stirrup_station_selects_physical_zone_and_preserves_signed_witness(self):
        for station, zone in ((1.39999,"I"),(1.4,"I"),(1.40001,"SPAN"),(1.5,"SPAN"),
                              (1.99999,"SPAN"),(2.0,"J"),(2.00001,"J")):
            for asw, pitch in ((314.159265,90),(314.159265,200),(400,200)):
                with self.subTest(station=station, pitch=pitch, area=asw):
                    src, stg = self._with_c35(*_synthetic_wall_beam_fixture(v2_kn=20.0, t_knm=0.0))
                    r10 = src["column_axial"]["r10_source"]
                    row = r10["beam_force_source"]["rowsets"]["767"]
                    for i, sta in enumerate(row["ObjSta"]):
                        if sta == 1.5:
                            row["ObjSta"][i] = row["ElmSta"][i] = station
                            if row["LoadCase"][i] == "Grav_Ult":
                                row["V2"][i] = -490.0
                    for entry in r10["table_reads"][BEAM_DESIGN_SUMMARY]["rows"]:
                        if entry["UniqueName"] == "767" and entry["Station"] == "1.5":
                            entry["Station"] = str(station)
                    stg["beam_r10"]["beams"][0]["engineer_stirrups"]["span"].update(asw_mm2=asw, spacing_mm=pitch)
                    result = evaluate_beam_independent_design(src, stg)
                    beam = next(b for b in result["beams"] if b["member_id"] == "767")
                    w = beam["governing_stirrup"]
                    area, s = (asw,pitch) if zone == "SPAN" else (314.159265,90)
                    expected = 490000/(500/1.15*640)/(area/s)
                    self.assertAlmostEqual(w["ratio"], expected)
                    self.assertEqual((w["zone"], w["element_station_m"],w["v2_kn"],w["load_case"]),
                                     (zone,station,-490.0,"Grav_Ult"))
                    if expected > 1:
                        self.assertEqual(beam["uls_status"],"EXCEEDANCE_DETECTED")
                        self.assertIn("EXCEEDANCE_DETECTED", _faz3_beam_and_c29_tables({"beam_independent_design": result}))
                        with self.assertRaisesRegex(ValueError, "G6_BEAM_ULS_OUTCOME_UNQUALIFIED"):
                            _require_beam_coverage(result,3)

    def test_independent_g6_beam_bisection_matches_section_kernel(self):
        a20 = math.pi * 20.0 * 20.0 / 4.0
        a16 = math.pi * 16.0 * 16.0 / 4.0
        bars_dict = [
            {"x2_mm": 290.0, "x3_mm": -220.0, "area_mm2": a20, "diameter_mm": 20},
            {"x2_mm": 290.0, "x3_mm": 220.0, "area_mm2": a20, "diameter_mm": 20},
            {"x2_mm": 235.0, "x3_mm": -220.0, "area_mm2": a20, "diameter_mm": 20},
            {"x2_mm": 235.0, "x3_mm": 220.0, "area_mm2": a20, "diameter_mm": 20},
            {"x2_mm": -290.0, "x3_mm": -220.0, "area_mm2": a16, "diameter_mm": 16},
            {"x2_mm": -290.0, "x3_mm": 220.0, "area_mm2": a16, "diameter_mm": 16},
        ]
        mat = Material(fck=35.0, fcd=35.0 / 1.5, fyd=500.0 / 1.15, es=200000.0)
        sec = Section(700.0, 600.0, tuple(Bar(b["x2_mm"], b["x3_mm"], b["area_mm2"]) for b in bars_dict), mat)
        for nd_kn in (0.0, 350.0, -180.0):
            for pos_flag, angle in ((True, 0), (False, 180)):
                pt, _ = _Curve(sec, angle).solve(nd_kn * 1000.0)
                expected_knm = abs(pt["m3_nmm"]) / 1e6
                mr_ind, res_n = _independent_beam_mr_knm(
                    600.0, 700.0, bars_dict, 35.0 / 1.5, 500.0 / 1.15, 200000.0, nd_kn, pos_flag
                )
                self.assertAlmostEqual(mr_ind, expected_knm, places=3)
                self.assertLess(res_n, 0.01)

    def test_concurrent_longitudinal_flexure_torsion_doubly_reinforced_and_ts500_edges(self):
        from tbdy_next.engineering.beam_independent_design import (
            _beam_mr_at_axial,
            _concurrent_longitudinal_flexure_torsion_ratio,
        )

        bw, h = 600.0, 700.0
        fcd, fyd, es = 35.0 / 1.5, 500.0 / 1.15, 200000.0
        area_top, area_bot = 1112.123799, 1068.141502
        layers = (
            (-290.0, 8.0, area_bot),
            (290.0, 8.0, area_top),
        )

        mr_neg0 = _beam_mr_at_axial(bw, h, layers, fcd, fyd, es, 0.0, False)
        r_below_cr = _concurrent_longitudinal_flexure_torsion_ratio(
            bw, h, layers, area_top, area_bot, 299.663543, 0.0, 0.0, fcd, fyd, es
        )
        self.assertAlmostEqual(r_below_cr, 299.663543 / mr_neg0, places=12)
        self.assertLess(r_below_cr, 1.0)
        self.assertAlmostEqual(r_below_cr, 0.9975, places=3)

        r_above_mr = _concurrent_longitudinal_flexure_torsion_ratio(
            bw, h, layers, area_top, area_bot, 301.5, 0.0, 0.0, fcd, fyd, es
        )
        self.assertGreater(r_above_mr, 1.0)

        asl_face = 200.0
        top_scale = (area_top - asl_face) / area_top
        bot_scale = (area_bot - asl_face) / area_bot
        net_layers = (
            (-290.0, 8.0, round(area_bot * bot_scale, 6)),
            (290.0, 8.0, round(area_top * top_scale, 6)),
        )
        mr_neg_scaled = _beam_mr_at_axial(bw, h, net_layers, fcd, fyd, es, 0.0, False)
        r_torsion_active = _concurrent_longitudinal_flexure_torsion_ratio(
            bw, h, layers, area_top, area_bot, 260.0, 0.0, asl_face, fcd, fyd, es
        )
        r_torsion_zero = _concurrent_longitudinal_flexure_torsion_ratio(
            bw, h, layers, area_top, area_bot, 260.0, 0.0, 0.0, fcd, fyd, es
        )
        self.assertGreater(r_torsion_active, r_torsion_zero)
        self.assertAlmostEqual(r_torsion_active, 260.0 / mr_neg_scaled, places=12)

        self.assertEqual(
            _concurrent_longitudinal_flexure_torsion_ratio(
                bw, h, layers, area_top, area_bot, 10.0, 0.0, area_top, fcd, fyd, es
            ),
            999.0,
        )
        self.assertAlmostEqual(
            _concurrent_longitudinal_flexure_torsion_ratio(
                bw, h, layers, area_top, area_bot, 0.0, 0.0, area_top, fcd, fyd, es
            ),
            area_top / area_bot,
            places=12,
        )
        self.assertEqual(
            _concurrent_longitudinal_flexure_torsion_ratio(
                bw, h, layers, 0.0, area_bot, 10.0, 0.0, 0.0, fcd, fyd, es
            ),
            999.0,
        )


if __name__ == "__main__":
    unittest.main()
