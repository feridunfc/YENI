"""Tests for Faz 9: Model-independent mat foundation contact (V34) and punching (V35/V36)."""
from __future__ import annotations

import base64
import math
from pathlib import Path
import tempfile
import unittest

from tbdy_next.column_engine import source_bank
from tbdy_next.engineer_summary_report import _build_slabs_and_supports, _render_walls_joints_slabs
from tbdy_next.engineering.mat_foundation_eval import (
    _parse_e2k_material_fck_and_gamma_c,
    cell_corner_areas_3d,
    evaluate_mat_foundation,
)
from tbdy_next.engineering.raft_contact import e2k_unit_scales, parse_e2k_area_springs
from tbdy_next.engineering.release_gate import evaluate_release_gate
from tbdy_next.etabs_geometry import AREA_INSERTION, FRAME_INSERTION, SLAB_PROPERTIES


def _table(rows: list[dict[str, object]], fields: list[str] | None = None) -> dict[str, object]:
    inferred = fields if fields is not None else (sorted(rows[0].keys()) if rows else [])
    return {
        "status": "CAPTURED",
        "fields": inferred,
        "field_metadata": {"status": "OK", "field_keys": inferred},
        "row_count": len(rows),
        "rows": rows,
    }


def _b64(text: str) -> str:
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def _make_force_rowset(
    *,
    obj_name: str = "COL1",
    elm_name: str,
    case: str,
    p: float,
    m2: float = 0.0,
    m3: float = 0.0,
) -> dict[str, object]:
    return {
        "pRetVal": 0,
        "NumberResults": 1,
        "Obj": [obj_name],
        "ObjSta": [0.0],
        "Elm": [elm_name],
        "ElmSta": [0.0],
        "LoadCase": [case],
        "StepType": ["Single Value"],
        "StepNum": [0.0],
        "P": [p],
        "V2": [0.0],
        "V3": [0.0],
        "T": [0.0],
        "M2": [m2],
        "M3": [m3],
    }


def _synthetic_4panel_source(
    *,
    units_line: str = 'UNITS  "N"  "MM"  "C"',
    spring_line: str = 'AREASPRING  "SPR_TEST"  U1  0.01  U2  0.01  U3  0.025  NONLINEAROPT3  "Compression Only"',
    mat_line: str = 'MATERIAL  "C30"  FC  30.0',
    pref_line: str = 'CONCRETESLABPREFERENCE  CODE "ACI 318-19"',
    service_uz: float = -0.002,  # m -> -25000 * (-0.002) = 50 kPa
    service_fz_per_m2: float = 50.0,  # kN/m²
    ultimate_fz_per_m2: float = 70.0,  # kN/m²
    col_p_ult: float = -1800.0,  # kN compression
    col_m2_ult: float = 40.0,
    col_m3_ult: float = -20.0,
    panel4_thickness: float = 0.50,
    panel4_spring: bool = True,
    add_sloped_panel: bool = False,
    add_coupled_beam: bool = False,
    bearing_limit_kpa: float | None = None,
) -> dict[str, object]:
    """Build a 4-panel coplanar horizontal mat (6m x 6m) with an interior column at (3, 3, 0)."""
    # 9 nodes on 3x3 grid with 3 m spacing -> each panel is 3x3 m = 9 m², center node has tributary 9 m²
    coords = {
        "n00": (0.0, 0.0, 0.0), "n10": (3.0, 0.0, 0.0), "n20": (6.0, 0.0, 0.0),
        "n01": (0.0, 3.0, 0.0), "n11": (3.0, 3.0, 0.0), "n21": (6.0, 3.0, 0.0),
        "n02": (0.0, 6.0, 0.0), "n12": (3.0, 6.0, 0.0), "n22": (6.0, 6.0, 0.0),
        "ntop": (3.0, 3.0, 3.0),
    }
    if add_sloped_panel:
        coords["s0"] = (10.0, 0.0, 0.0)
        coords["s1"] = (12.0, 0.0, 0.0)
        coords["s2"] = (12.0, 2.0, 0.5)
        coords["s3"] = (10.0, 2.0, 0.5)
    if add_coupled_beam:
        coords["b_far"] = (6.0, 3.0, 0.0)

    # Tributary area on 3x3 grid with 3 m x 3 m cells
    trib = {
        "n00": 2.25, "n10": 4.5, "n20": 2.25,
        "n01": 4.5,  "n11": 9.0, "n21": 4.5,
        "n02": 2.25, "n12": 4.5, "n22": 2.25,
    }

    assigns = [
        {"UniqueName": "M1", "Label": "A1", "Story": "Base", "PropType": "Slab", "SectProp": "MAT50"},
        {"UniqueName": "M2", "Label": "A2", "Story": "Base", "PropType": "Slab", "SectProp": "MAT50"},
        {"UniqueName": "M3", "Label": "A3", "Story": "Base", "PropType": "Slab", "SectProp": "MAT50"},
        {"UniqueName": "M4", "Label": "A4", "Story": "Base", "PropType": "Slab", "SectProp": "MAT_P4"},
    ]
    area_elms = [
        {"ObjName": "M1", "ElmName": "e1", "ElmJt1": "n00", "ElmJt2": "n10", "ElmJt3": "n11", "ElmJt4": "n01"},
        {"ObjName": "M2", "ElmName": "e2", "ElmJt1": "n10", "ElmJt2": "n20", "ElmJt3": "n21", "ElmJt4": "n11"},
        {"ObjName": "M3", "ElmName": "e3", "ElmJt1": "n01", "ElmJt2": "n11", "ElmJt3": "n12", "ElmJt4": "n02"},
        {"ObjName": "M4", "ElmName": "e4", "ElmJt1": "n11", "ElmJt2": "n21", "ElmJt3": "n22", "ElmJt4": "n12"},
    ]
    e2k_lines = [
        units_line,
        mat_line,
        pref_line,
        spring_line,
        'AREAASSIGN  "A1"  "Base"  SECTION "MAT50"  SPRINGPROP "SPR_TEST"',
        'AREAASSIGN  "A2"  "Base"  SECTION "MAT50"  SPRINGPROP "SPR_TEST"',
        'AREAASSIGN  "A3"  "Base"  SECTION "MAT50"  SPRINGPROP "SPR_TEST"',
    ]
    if panel4_spring:
        e2k_lines.append('AREAASSIGN  "A4"  "Base"  SECTION "MAT_P4"  SPRINGPROP "SPR_TEST"')
    if add_sloped_panel:
        assigns.append({"UniqueName": "MS", "Label": "AS", "Story": "Base", "PropType": "Slab", "SectProp": "MAT50"})
        area_elms.append({"ObjName": "MS", "ElmName": "es", "ElmJt1": "s0", "ElmJt2": "s1", "ElmJt3": "s2", "ElmJt4": "s3"})
        e2k_lines.append('AREAASSIGN  "AS"  "Base"  SECTION "MAT50"  SPRINGPROP "SPR_TEST"')

    slab_props = [
        {"Name": "MAT50", "PropType": "Mat", "Material": "C30", "Thickness": "0.50"},
        {"Name": "MAT_P4", "PropType": "Mat", "Material": "C30", "Thickness": str(panel4_thickness)},
    ]
    joints_tbl = [
        {"ElmName": k, "GlobalX": str(v[0]), "GlobalY": str(v[1]), "GlobalZ": str(v[2])}
        for k, v in coords.items()
    ]
    frame_elms = [{"ObjName": "COL1", "ElmName": "CE1", "ElmJtI": "n11", "ElmJtJ": "ntop"}]
    frame_assigns = [{"UniqueName": "COL1", "Label": "C1", "Story": "S1", "DesignType": "Column", "SectProp": "C50x50"}]
    if add_coupled_beam:
        frame_elms.append({"ObjName": "BM1", "ElmName": "BE1", "ElmJtI": "n11", "ElmJtJ": "b_far"})
        frame_assigns.append({"UniqueName": "BM1", "Label": "B1", "Story": "Base", "DesignType": "Beam", "SectProp": "C50x50"})

    r10_tables = {
        "Area Assignments - Section Properties": _table(assigns),
        SLAB_PROPERTIES: _table(slab_props),
        "Objects and Elements - Areas": _table(area_elms),
        "Objects and Elements - Joints": _table(joints_tbl),
        "Objects and Elements - Frames": _table(frame_elms),
        "Frame Assignments - Section Properties": _table(frame_assigns),
        "Frame Section Property Definitions - Concrete Rectangular": _table([
            {"Name": "C50x50", "Material": "C30", "t3": "0.50", "t2": "0.50"},
        ]),
        "Point Object Connectivity": _table([
            {"UniqueName": k, "X": str(v[0]), "Y": str(v[1]), "Z": str(v[2])}
            for k, v in coords.items()
        ]),
        "Frame Assignments - Local Axes": _table([
            {"UniqueName": "COL1", "Angle": "0", "AdvancedAxes": "No"},
        ]),
        FRAME_INSERTION: _table([
            {"UniqueName": "COL1", "CardinalPt": "10 (Centroid)", "XI": "0", "YI": "0", "ZI": "0"},
        ]),
        "Frame Assignments - End Length Offsets": _table([
            {"UniqueName": "COL1", "OffsetI": "0", "OffsetJ": "0"},
        ]),
        AREA_INSERTION: _table([
            {"UniqueName": uid, "CardinalPt": "Middle", "Transform": "No", "Offset1": "0", "Offset2": "0", "Offset3": "0"}
            for uid in ("M1", "M2", "M3", "M4")
        ]),
    }

    service_jr = {n: [0.0, 0.0, service_fz_per_m2 * a, 0.0, 0.0, 0.0] for n, a in trib.items()}
    ultimate_jr = {n: [0.0, 0.0, ultimate_fz_per_m2 * a, 0.0, 0.0, 0.0] for n, a in trib.items()}
    service_jd = {n: service_uz for n in trib}

    mat_inputs: dict[str, object] = {
        "schema": "tbdy.next.mat-foundation-inputs.v1",
        "service_case": "SERV_G_Q",
        "ultimate_case": "ULT_14G_16Q",
        "joint_reactions": {"SERV_G_Q": service_jr, "ULT_14G_16Q": ultimate_jr},
        "joint_displacements": {"SERV_G_Q": service_jd},
    }
    if bearing_limit_kpa is not None:
        mat_inputs["bearing_limit_kpa"] = bearing_limit_kpa

    col_conn = [{"UniqueName": "COL1", "UniqueNameLabel": "C1", "Label": "C1", "Story": "S1", "UniquePtI": "n11", "UniquePtJ": "ntop"}]
    beam_conn = (
        [{"UniqueName": "BM1", "UniqueNameLabel": "B1", "Label": "B1", "Story": "Base", "UniquePtI": "n11", "UniquePtJ": "b_far"}]
        if add_coupled_beam else []
    )
    geom_fa = [{"UniqueName": "COL1", "Label": "C1", "Story": "S1", "DesignType": "Column", "AnalysisSect": "C50x50", "AxisAngle": "0"}]
    if add_coupled_beam:
        geom_fa.append({"UniqueName": "BM1", "Label": "B1", "Story": "Base", "DesignType": "Beam", "AnalysisSect": "C50x50", "AxisAngle": "0"})

    return {
        "case_roles": {
            "gravity_service_combination": "SERV_G_Q",
            "gravity_ultimate_combination": "ULT_14G_16Q",
            "live_load_pattern": "LL",
            "spectrum_case_x": "SPECX",
            "spectrum_case_y": "SPECY",
        },
        "geometry_capture": {
            "tables": {
                "FRAME_ASSIGNMENTS": _table(geom_fa),
                "COLUMN_CONNECTIVITY": _table(col_conn),
                "BEAM_CONNECTIVITY": _table(beam_conn) if beam_conn else {"status": "CAPTURED", "row_count": 0, "rows": []},
                "RECTANGULAR_SECTIONS": _table([
                    {"Name": "C50x50", "Material": "C30", "t3": "0.50", "t2": "0.50"},
                ]),
            }
        },
        "vs06_b1_geometry_source": {
            "table_reads": {
                "Point Object Connectivity": _table([
                    {"UniqueName": k, "X": str(v[0]), "Y": str(v[1]), "Z": str(v[2])}
                    for k, v in coords.items()
                ]),
            }
        },
        "analysis_archive": {
            "model_export_base64": _b64("\n".join(e2k_lines) + "\n"),
        },
        "column_axial": {
            "r10_source": {"table_reads": r10_tables},
            "force_source": {
                "units_code": 6,
                "rowsets": {
                    "COL1": _make_force_rowset(
                        elm_name="CE1",
                        case="ULT_14G_16Q",
                        p=col_p_ult,
                        m2=col_m2_ult,
                        m3=col_m3_ult,
                    ),
                },
            },
        },
        "mat_foundation_inputs": mat_inputs,
    }


class Faz9MatFoundationTests(unittest.TestCase):
    def test_e2k_unit_scales_and_area_springs_parsing(self) -> None:
        s_kn_m = e2k_unit_scales('UNITS  "KN"  "M"  "C"\n')
        self.assertEqual(s_kn_m["subgrade_to_kn_m3"], 1.0)
        self.assertEqual(s_kn_m["stress_to_mpa"], 1e-3)

        s_n_mm = e2k_unit_scales('UNITS  "N"  "MM"  "C"\n')
        self.assertAlmostEqual(s_n_mm["subgrade_to_kn_m3"], 1e6, places=3)
        self.assertAlmostEqual(s_n_mm["stress_to_mpa"], 1.0, places=9)

        s_tonf_m = e2k_unit_scales('UNITS  "TONF"  "M"  "C"\n')
        self.assertAlmostEqual(s_tonf_m["subgrade_to_kn_m3"], 9.80665, places=6)

        deck = (
            'UNITS  "N"  "MM"  "C"\n'
            'AREASPRING  "SPR_A"  U1  0.0123565  U2  0.0123565  U3  0.024713  NONLINEAROPT3  "Compression Only"\n'
            'AREAASSIGN  "P1"  "Base"  SECTION "R50"  SPRINGPROP "SPR_A"\n'
        )
        props, assigns = parse_e2k_area_springs(deck)
        self.assertAlmostEqual(props["SPR_A"]["stiffness_kn_m3"], 24713.0, places=3)
        self.assertEqual(props["SPR_A"]["nonlinear_u3"], "Compression Only")
        self.assertEqual(assigns[("P1", "Base")], "SPR_A")

        with self.assertRaises(ValueError):
            e2k_unit_scales('MATERIAL "C30" FC 30\n')
        with self.assertRaises(ValueError):
            e2k_unit_scales('UNITS "BAD" "M" "C"\n')
        with self.assertRaises(ValueError):
            parse_e2k_area_springs('UNITS "KN" "M" "C"\nAREASPRING "S0" U3 0\n')
        with self.assertRaises(ValueError):
            parse_e2k_area_springs('UNITS "KN" "M" "C"\nAREASPRING "S1" U1 100\n')

    def test_e2k_material_fck_and_gamma_c_unit_aware(self) -> None:
        fck_mm, gc_mm, src_mm = _parse_e2k_material_fck_and_gamma_c(
            'UNITS "N" "MM" "C"\nMATERIAL "C30" FC 30\nCONCRETESLABPREFERENCE CODE "ACI 318-19"\n'
        )
        self.assertAlmostEqual(fck_mm["C30"], 30.0)
        self.assertAlmostEqual(gc_mm, 1.50)
        self.assertIn("ACI 318-19", src_mm)

        fck_m, gc_m, src_m = _parse_e2k_material_fck_and_gamma_c(
            'UNITS "KN" "M" "C"\nMATERIAL "C35" FC 35000\nCONCRETESLABPREFERENCE CODE "TS 500-2000" GAMMACONCTS 1.45\n'
        )
        self.assertAlmostEqual(fck_m["C35"], 35.0)
        self.assertAlmostEqual(gc_m, 1.50)
        self.assertIn("STATUTORY_TS500_TABLE_6_1_FLOOR", src_m)

        fck_hi, gc_hi, src_hi = _parse_e2k_material_fck_and_gamma_c(
            'UNITS "KN" "M" "C"\nMATERIAL "C35" FC 35000\nCONCRETESLABPREFERENCE CODE "TS 500-2000" GAMMACONCTS 1.60\n'
        )
        self.assertAlmostEqual(fck_hi["C35"], 35.0)
        self.assertAlmostEqual(gc_hi, 1.60)
        self.assertEqual(src_hi, "MODEL_TS500_2000")

    def test_cell_corner_areas_3d_matches_horizontal_and_sloped(self) -> None:
        horiz = [(0, 0, 0), (2, 0, 0), (2, 3, 0), (0, 3, 0)]
        self.assertEqual(cell_corner_areas_3d(horiz), [1.5, 1.5, 1.5, 1.5])
        sloped = [(0, 0, 0), (3, 0, 0), (3, 0, 4), (0, 0, 4)]  # 3x4 rectangle tilted vertically = 12 m²
        areas = cell_corner_areas_3d(sloped)
        self.assertAlmostEqual(sum(areas), 12.0, places=9)
        self.assertTrue(all(abs(a - 3.0) < 1e-9 for a in areas))

    def test_no_mat_slabs_returns_not_applicable(self) -> None:
        source = {
            "column_axial": {
                "r10_source": {
                    "table_reads": {
                        "Area Assignments - Section Properties": _table([
                            {"UniqueName": "S1", "Label": "D1", "Story": "S1", "PropType": "Slab", "SectProp": "SL15"},
                        ]),
                        SLAB_PROPERTIES: _table([
                            {"Name": "SL15", "PropType": "Slab", "Material": "C30", "Thickness": "0.15"},
                        ]),
                    }
                }
            }
        }
        res = evaluate_mat_foundation(source)
        self.assertEqual(res["status"], "NOT_APPLICABLE_NO_MAT_SLABS")
        self.assertEqual(res["total_mat_panels"], 0)
        self.assertIsNone(res["contact_pressure"])
        self.assertIsNone(res["punching"])

    def test_mat_without_reactions_holds_fail_closed(self) -> None:
        source = _synthetic_4panel_source()
        del source["mat_foundation_inputs"]
        res = evaluate_mat_foundation(source)
        self.assertEqual(res["status"], "HOLD_MAT_REACTIONS_NOT_CAPTURED")
        self.assertEqual(res["total_mat_panels"], 4)
        self.assertEqual(res["contact_pressure"]["evaluated_panel_count"], 0)

    def test_coplanar_4panel_mat_contact_and_punching_exact_hand_check(self) -> None:
        source = _synthetic_4panel_source(bearing_limit_kpa=200.0)
        res = evaluate_mat_foundation(source)
        self.assertEqual(res["status"], "EVALUATED_WITHIN_LIMIT")
        cp = res["contact_pressure"]
        self.assertEqual(cp["evaluated_panel_count"], 4)
        self.assertEqual(cp["held_panel_count"], 0)
        self.assertAlmostEqual(cp["service_qmin_kpa"], 50.0, places=6)
        self.assertAlmostEqual(cp["service_qmax_kpa"], 50.0, places=6)
        self.assertAlmostEqual(cp["bearing_utilization"], 0.25, places=6)
        self.assertEqual(cp["bearing_status"], "WITHIN_LIMIT")
        self.assertEqual(cp["elastic_displacement_crosscheck"]["status"], "CONSISTENT")
        self.assertEqual(cp["elastic_displacement_crosscheck"]["checked_nodes"], 9)

        pu = res["punching"]
        self.assertEqual(pu["evaluated_count"], 1)
        self.assertEqual(pu["within_limit_count"], 1)
        self.assertEqual(pu["exceedance_count"], 0)
        row = pu["rows"][0]
        # Independent hand arithmetic:
        # h = 0.50 m, default cover=50 mm, phi=16 mm -> d = 0.50 - 0.066 = 0.434 m
        # bx = by = 0.50 m -> perimeter box = 0.50 + 0.434 = 0.934 m square -> up = 4 * 0.934 = 3.736 m
        # uniform ultimate soil pressure = 70 kPa -> Fa = 70 * 0.934² = 61.06492 kN
        # Vpd = 1800 - 61.06492 = 1738.93508 kN
        # fctd = 0.35 * sqrt(30) / 1.5 = 1.2780193008... MPa
        # ex = 0.4 * 20 / 1800, ey = 0.4 * 40 / 1800 -> gamma = 1 / (1 + 1.5 * (ex+ey)/0.934)
        d_exp = 0.434
        side = 0.50 + d_exp
        up_exp = 4.0 * side
        fa_exp = 70.0 * side * side
        vpd_exp = 1800.0 - fa_exp
        fctd_exp = 0.35 * math.sqrt(30.0) / 1.5
        ex = 0.4 * 20.0 / 1800.0
        ey = 0.4 * 40.0 / 1800.0
        gamma_exp = 1.0 / (1.0 + 1.5 * (ex + ey) / side)
        vpr_exp = gamma_exp * fctd_exp * 1000.0 * up_exp * d_exp
        self.assertAlmostEqual(row["fa_kn"], fa_exp, places=4)
        self.assertAlmostEqual(row["vpd_kn"], vpd_exp, places=4)
        self.assertAlmostEqual(row["gamma"], gamma_exp, places=6)
        self.assertAlmostEqual(row["vpr_kn"], vpr_exp, places=3)
        self.assertAlmostEqual(row["ratio"], vpd_exp / vpr_exp, places=6)

    def test_fail_closed_holds_and_exceedances(self) -> None:
        # 1. Bearing limit not declared -> HOLD
        r_nb = evaluate_mat_foundation(_synthetic_4panel_source(bearing_limit_kpa=None))
        self.assertEqual(r_nb["contact_pressure"]["bearing_status"], "HOLD_BEARING_LIMIT_NOT_DECLARED")

        # 2. Bearing exceedance -> EXCEEDANCE_DETECTED
        r_be = evaluate_mat_foundation(_synthetic_4panel_source(bearing_limit_kpa=40.0))
        self.assertEqual(r_be["status"], "EXCEEDANCE_DETECTED")
        self.assertEqual(r_be["contact_pressure"]["bearing_status"], "EXCEEDANCE")

        # 3. Spring / displacement disagreement -> DISCREPANCY_DETECTED
        r_xc = evaluate_mat_foundation(_synthetic_4panel_source(service_uz=-0.010, bearing_limit_kpa=200.0))
        self.assertEqual(r_xc["contact_pressure"]["elastic_displacement_crosscheck"]["status"], "DISCREPANCY_DETECTED")
        self.assertEqual(r_xc["status"], "EXCEEDANCE_DETECTED")

        # 4. Thickness step at column junction -> HOLD_MAT_THICKNESS_OR_ELEVATION_STEP
        r_ts = evaluate_mat_foundation(_synthetic_4panel_source(panel4_thickness=0.60, bearing_limit_kpa=200.0))
        self.assertEqual(r_ts["punching"]["rows"][0]["reason"], "HOLD_MAT_THICKNESS_OR_ELEVATION_STEP")

        # 5. Missing spring on panel 4 -> HOLD_NO_VERTICAL_SPRING + punching hold
        r_ns = evaluate_mat_foundation(_synthetic_4panel_source(panel4_spring=False, bearing_limit_kpa=200.0))
        self.assertEqual(r_ns["contact_pressure"]["evaluated_panel_count"], 3)
        self.assertEqual(r_ns["contact_pressure"]["hold_reason_counts"]["HOLD_NO_VERTICAL_SPRING"], 1)
        self.assertEqual(r_ns["punching"]["rows"][0]["reason"], "HOLD_MAT_PANEL_NOT_EVALUATED")

        # 6. Sloped mat panel -> HOLD_SLOPED_MAT_PANEL
        r_sl = evaluate_mat_foundation(_synthetic_4panel_source(add_sloped_panel=True, bearing_limit_kpa=200.0))
        self.assertEqual(r_sl["contact_pressure"]["hold_reason_counts"]["HOLD_SLOPED_MAT_PANEL"], 1)
        self.assertEqual(r_sl["contact_pressure"]["evaluated_panel_count"], 4)

        # 7. Coupled beam node -> HOLD_COUPLED_NODE_LOAD_TRANSFER_REQUIRED
        r_cp = evaluate_mat_foundation(_synthetic_4panel_source(add_coupled_beam=True, bearing_limit_kpa=200.0))
        self.assertEqual(r_cp["punching"]["rows"][0]["reason"], "HOLD_COUPLED_NODE_LOAD_TRANSFER_REQUIRED")

        # 8. Punching exceedance -> EXCEEDANCE_DETECTED
        r_pe = evaluate_mat_foundation(_synthetic_4panel_source(col_p_ult=-5000.0, bearing_limit_kpa=200.0))
        self.assertEqual(r_pe["punching"]["exceedance_count"], 1)
        self.assertEqual(r_pe["status"], "EXCEEDANCE_DETECTED")

    def test_release_gate_and_summary_html_projection(self) -> None:
        mf = evaluate_mat_foundation(_synthetic_4panel_source(col_p_ult=-5000.0, bearing_limit_kpa=40.0))
        report = {
            "building_design": {
                "mat_foundation": mf,
            }
        }
        ss = _build_slabs_and_supports(report)
        self.assertEqual(ss["mat_foundation"]["contact_pressure"]["bearing_status"], "EXCEEDANCE")
        summary = {
            "run_id": "RUN-TEST",
            "provenance": {"results_sha256": "a" * 64, "input_sha256": "b" * 64},
            "walls_and_joints": {"wall_capacity_shear_status": "WITHIN_LIMIT"},
            "slabs_and_supports": ss,
        }
        gate = evaluate_release_gate(summary)
        g7 = next(g for g in gate["gates"] if g["id"] == "G7_WALLS_SLABS_AND_SUPPORTS")
        self.assertEqual(g7["status"], "FAIL")
        self.assertIn("MAT_BEARING_EXCEEDANCE", g7["reasons"])
        self.assertIn("MAT_PUNCHING_EXCEEDANCES:1", g7["reasons"])

        html = _render_walls_joints_slabs(summary)
        self.assertIn("6.5 · Mat Foundation Contact Pressure", html)
        self.assertIn("HOLD" if False else "EXCEEDANCE", html)

    def test_docx_projection_adds_mat_foundation_summary(self) -> None:
        try:
            from docx import Document  # type: ignore
        except ModuleNotFoundError:
            self.skipTest("optional python-docx dependency not installed")
        from tbdy_next.reporting_docx import render_docx_projection

        mf = evaluate_mat_foundation(_synthetic_4panel_source(bearing_limit_kpa=200.0))
        ss = _build_slabs_and_supports({"building_design": {"mat_foundation": mf}})
        summary = {
            "run_id": "RUN-DOCX-TEST",
            "provenance": {"results_sha256": "c" * 64, "input_sha256": "d" * 64},
            "walls_and_joints": {},
            "slabs_and_supports": ss,
        }
        with tempfile.TemporaryDirectory() as tmp:
            tpl = Path(tmp) / "tpl.docx"
            out = Path(tmp) / "out.docx"
            d = Document()
            d.add_paragraph("Stub template")
            d.save(str(tpl))
            res = render_docx_projection(summary, tpl, out)
            self.assertIn("mat_foundation_summary", res["tables_populated"])


if __name__ == "__main__":
    unittest.main()
