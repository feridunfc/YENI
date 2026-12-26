"""Focused tests for Vertical Slice #1 (GAP-012):
- Dynamic concrete fck & TS 500 Table 7.1 k1(fck) in beam_independent_design
- Independent native-force end-selection fallback (fail-closed, non-mutating)
- Serviceability status reconciliation with evaluate_beam_serviceability
"""
from __future__ import annotations

import copy
import math
import unittest

from tbdy_next.engineering.beam_independent_design import (
    _beam_fck_by_uid,
    _beam_mr_at_axial,
    _concurrent_longitudinal_flexure_torsion_ratio,
    _resolve_serviceability_status,
    _select_missing_beam_end_from_native_forces,
    _ts500_k1,
    evaluate_beam_independent_design,
)
from tbdy_next.engineering.rebar_selection import normalize_beam_selection_policy


def _sample_layers():
    # Symmetrical-ish 300x600 beam bars: top x2=+250, bottom x2=-250, 2Phi16 each face
    r = 8.0
    a = math.pi * r * r
    return (
        (-250.0, r, 2 * a),
        (250.0, r, 2 * a),
    )


def _sample_beam_record(*, end_i_bars=True, end_j_bars=False, mid_bars=True, has_offsets=True):
    bar = {"x2_mm": 250.0, "diameter_mm": 16.0, "area_mm2": math.pi * 64.0}
    sel_ok = {
        "selection_status": "ENGINEER_REBAR_SELECTED_NOT_PROVEN",
        "bars": [bar, {**bar, "x2_mm": -250.0}],
        "area_top_mm2": math.pi * 64.0,
        "area_bottom_mm2": math.pi * 64.0,
        "max_longitudinal_diameter_mm": 16.0,
        "effective_top_centroid_mm": 50.0,
        "effective_bottom_centroid_mm": 50.0,
    }
    return {
        "member_id": "B1",
        "label": "B101",
        "story": "S1",
        "section_name": "K30X60",
        "point_i": "P1",
        "point_j": "P2",
        "width_mm": 300.0,
        "height_mm": 600.0,
        "fyk_mpa": 420.0,
        "length_mm": 5000.0,
        "clear_span_mm": 4400.0,
        "end_offsets_mm": {"I": 300.0, "J": 300.0} if has_offsets else None,
        "engineer_midspan": {**sel_ok} if mid_bars else {"selection_status": "MIDSPAN_STATIONS_NOT_IN_SUMMARY"},
        "engineer_stirrups": {
            "effective_depth_mm": 550.0,
            "fywd_mpa": 420.0 / 1.15,
            "confinement": {"diameter_mm": 8, "asw_mm2": 100.53, "spacing_mm": 100.0, "zone_length_mm": 1200.0},
            "span": {"diameter_mm": 8, "asw_mm2": 100.53, "spacing_mm": 200.0},
        },
        "ends": {
            "I": {"engineer_selection": copy.deepcopy(sel_ok)} if end_i_bars else {"reason": "BEAM_DESIGN_MESSAGE_NOT_CLEAR"},
            "J": {"engineer_selection": copy.deepcopy(sel_ok)} if end_j_bars else {"reason": "BEAM_DESIGN_STATION_NOT_FOUND"},
        },
    }


def _native_force_row(uid: str, sta: float, elm: str, local: float, lc: str, m3: float, v2: float = 50.0, p: float = -10.0):
    # Matches native_frame_force_rows tuple order:
    # (uid, sta, elm, local, lc, step_type, step_num, p, v2, v3, t, m2, m3)
    return (uid, sta, elm, local, lc, "Single Value", 0, p, v2, 0.0, 1.0, 0.0, m3)


class TestVs1Gap012BeamFckNativeFallbackAndSls(unittest.TestCase):
    def test_ts500_k1_table_values_and_clamps(self):
        self.assertAlmostEqual(_ts500_k1(20.0), 0.85, places=9)
        self.assertAlmostEqual(_ts500_k1(25.0), 0.85, places=9)
        self.assertAlmostEqual(_ts500_k1(30.0), 0.82, places=9)
        self.assertAlmostEqual(_ts500_k1(35.0), 0.79, places=9)
        self.assertAlmostEqual(_ts500_k1(40.0), 0.76, places=9)
        self.assertAlmostEqual(_ts500_k1(50.0), 0.70, places=9)
        self.assertAlmostEqual(_ts500_k1(60.0), 0.64, places=9)
        self.assertAlmostEqual(_ts500_k1(80.0), 0.64, places=9)

    def test_beam_mr_at_axial_default_k1_and_c40_vs_c35(self):
        layers = _sample_layers()
        mr_default = _beam_mr_at_axial(300.0, 600.0, layers, 35.0 / 1.5, 420.0 / 1.15, 200000.0, 0.0, True)
        mr_c35 = _beam_mr_at_axial(300.0, 600.0, layers, 35.0 / 1.5, 420.0 / 1.15, 200000.0, 0.0, True, k1=0.79)
        self.assertEqual(mr_default, mr_c35)

        # Higher concrete strength with k1=0.76 gives higher capacity under compression
        mr_c30 = _beam_mr_at_axial(300.0, 600.0, layers, 30.0 / 1.5, 420.0 / 1.15, 200000.0, 600.0, True, k1=0.82)
        mr_c40 = _beam_mr_at_axial(300.0, 600.0, layers, 40.0 / 1.5, 420.0 / 1.15, 200000.0, 600.0, True, k1=0.76)
        self.assertGreater(mr_c40, mr_c30)

        # Torsion-flexure ratio accepts explicit k1 and preserves default
        r_def = _concurrent_longitudinal_flexure_torsion_ratio(
            300.0, 600.0, layers, 402.12, 402.12, 40.0, 40.0, 10.0, 35.0 / 1.5, 420.0 / 1.15
        )
        r_k1 = _concurrent_longitudinal_flexure_torsion_ratio(
            300.0, 600.0, layers, 402.12, 402.12, 40.0, 40.0, 10.0, 35.0 / 1.5, 420.0 / 1.15, k1=0.79
        )
        self.assertEqual(r_def, r_k1)

    def test_beam_fck_by_uid_resolution(self):
        source = {
            "geometry_capture": {
                "tables": {
                    "RECTANGULAR_SECTIONS": {
                        "rows": [
                            {"Name": "K30X60_C30", "Material": "C30"},
                            {"Name": "K30X60_C40", "Material": "C40/50"},
                            {"Name": "K30X60_UNKNOWN", "Material": "UNKNOWN"},
                        ]
                    },
                    "FRAME_ASSIGNMENTS": {
                        "rows": [
                            {"UniqueName": "B1", "AnalysisSect": "K30X60_C30"},
                            {"UniqueName": "B2", "AnalysisSect": "K30X60_C40"},
                            {"UniqueName": "B3", "AnalysisSect": "K30X60_UNKNOWN"},
                        ]
                    },
                }
            }
        }
        stages = {
            "extra": {
                "checks": [
                    {
                        "check_id": "concrete_fck_25",
                        "items": [
                            {"material_name": "C30", "fck_mpa": "30.0"},
                            {"material_name": "C40/50", "fck_mpa": "40.0"},
                        ],
                    }
                ]
            }
        }
        resolved = _beam_fck_by_uid(source, stages)
        self.assertEqual(resolved, {"B1": 30.0, "B2": 40.0})
        self.assertEqual(_beam_fck_by_uid(source, {}), {})

    def test_serviceability_status_all_three_states(self):
        self.assertEqual(
            _resolve_serviceability_status(None),
            "SLS_DEFLECTION_AND_CRACK_WIDTH_COMBINATIONS_NOT_CAPTURED",
        )
        self.assertEqual(
            _resolve_serviceability_status({"expected": 10, "evaluated_deflection": 0, "counts": {}}),
            "SLS_DEFLECTION_AND_CRACK_WIDTH_COMBINATIONS_NOT_CAPTURED",
        )
        self.assertEqual(
            _resolve_serviceability_status({"expected": 10, "evaluated_deflection": 10, "counts": {"Within limit": 10}}),
            "SLS_EVALUATED_WITHIN_LIMIT",
        )
        self.assertEqual(
            _resolve_serviceability_status({"expected": 10, "evaluated_deflection": 10, "counts": {"Within limit": 9, "Exceeds limit": 1}}),
            "SLS_EXCEEDANCE_DETECTED",
        )
        # Row-level exceedance caught even if counts omits it
        self.assertEqual(
            _resolve_serviceability_status({
                "expected": 1,
                "evaluated_deflection": 1,
                "counts": {},
                "rows": [{"deflection_status": "Within limit", "crack_status": "Exceeds limit"}],
            }),
            "SLS_EXCEEDANCE_DETECTED",
        )

    def test_native_force_end_fallback_positive_and_fail_closed(self):
        policy = normalize_beam_selection_policy(None)
        b = _sample_beam_record(end_i_bars=True, end_j_bars=False)
        rows = [
            _native_force_row("B1", 0.3, "E1", 0.0, "G1", m3=-120.0),
            _native_force_row("B1", 2.5, "E1", 2.2, "G1", m3=80.0),
            _native_force_row("B1", 4.7, "E1", 4.4, "G1", m3=-150.0),
        ]
        sel = _select_missing_beam_end_from_native_forces(b=b, side="J", rows=rows, fck_mpa=30.0, policy=policy)
        self.assertIsNotNone(sel)
        self.assertEqual(sel["selection_origin"], "INDEPENDENT_NATIVE_FORCE_FALLBACK")
        self.assertTrue(sel["bars"])
        self.assertGreater(sel["area_top_mm2"], 0.0)
        self.assertGreater(sel["area_bottom_mm2"], 0.0)

        # Fail-closed: infeasible moment exceeding rectangular stress-block capacity
        rows_huge = [_native_force_row("B1", 4.7, "E1", 4.4, "G1", m3=-50000.0)]
        self.assertIsNone(
            _select_missing_beam_end_from_native_forces(b=b, side="J", rows=rows_huge, fck_mpa=30.0, policy=policy)
        )

        # Fail-closed: missing end_offsets_mm
        b_no_off = _sample_beam_record(has_offsets=False)
        self.assertIsNone(
            _select_missing_beam_end_from_native_forces(b=b_no_off, side="J", rows=rows, fck_mpa=30.0, policy=policy)
        )

    def test_evaluate_beam_independent_design_incomplete_guard_and_sls(self):
        # Empty/missing connectivity returns sls_status properly without throwing
        out = evaluate_beam_independent_design(
            {},
            {},
            beam_serviceability={"expected": 3, "evaluated_deflection": 3, "counts": {"Exceeds limit": 1}},
        )
        self.assertEqual(out["serviceability_status"], "SLS_EXCEEDANCE_DETECTED")
        self.assertEqual(out["uls_axial_flexure_torsion_status"], "DEMAND_SCOPE_INCOMPLETE")

        # Complete synthetic single-beam input with missing J selection & incomplete coverage -> stays incomplete
        source = {
            "geometry_capture": {
                "tables": {
                    "BEAM_CONNECTIVITY": {
                        "status": "CAPTURED",
                        "row_count": 1,
                        "rows": [{"UniqueName": "B1", "BeamBay": "B101", "Story": "S1", "UniquePtI": "P1", "UniquePtJ": "P2"}],
                    },
                    "COLUMN_CONNECTIVITY": {"status": "CAPTURED", "row_count": 0, "rows": []},
                    "RECTANGULAR_SECTIONS": {"rows": [{"Name": "K30X60", "Material": "C30", "t3": 0.6, "t2": 0.3}]},
                    "FRAME_ASSIGNMENTS": {"rows": [{"UniqueName": "B1", "AnalysisSect": "K30X60"}]},
                }
            },
            "vs06_b1_geometry_source": {
                "table_reads": {
                    "Point Object Connectivity": {
                        "status": "CAPTURED",
                        "rows": [
                            {"UniqueName": "P1", "X": 0.0, "Y": 0.0, "Z": 3.0},
                            {"UniqueName": "P2", "X": 5.0, "Y": 0.0, "Z": 3.0},
                        ],
                    }
                }
            },
            "column_axial": {"r10_source": {"beam_force_source": {"api": "Results.FrameForce", "units_code": 6, "rowsets": {}}}},
        }
        beam_rec = _sample_beam_record(end_i_bars=True, end_j_bars=False)
        stages = {
            "beam_r10": {"beams": [beam_rec]},
            "extra": {"checks": [{"check_id": "concrete_fck_25", "items": [{"material_name": "C30", "fck_mpa": "30.0"}]}]},
        }
        snapshot = copy.deepcopy(stages)
        res = evaluate_beam_independent_design(
            source,
            stages,
            beam_serviceability={"expected": 1, "evaluated_deflection": 1, "counts": {"Within limit": 1}},
        )
        # Caller stages MUST NOT be mutated
        self.assertEqual(stages, snapshot)
        # Without complete native cut grid, beam stays DEMAND_SCOPE_INCOMPLETE and fallback does not fire
        self.assertEqual(res["beams"][0]["uls_status"], "DEMAND_SCOPE_INCOMPLETE")
        self.assertNotIn("independent_native_end_fallback_beams", res)
        self.assertEqual(res["serviceability_status"], "SLS_EVALUATED_WITHIN_LIMIT")


if __name__ == "__main__":
    unittest.main()
