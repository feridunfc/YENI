"""Faz 13 tests: walls & foundations closure (GAP-015/GAP-011/P1-E) and closure dashboard UI."""
from __future__ import annotations

from http.server import ThreadingHTTPServer
import inspect
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest import mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from tbdy_next import web
from tbdy_next.column_engine.csi_geometry import LocalSectionDims
from tbdy_next.engineer_summary_report import build_engineer_summary, render_engineer_summary_html
from tbdy_next.engineering import g2_contract
from tbdy_next.engineering.mat_foundation_eval import (
    _column_end_forces_at_end,
    evaluate_mat_foundation,
    evaluate_mat_flexure_wood_armer,
    ts500_open_perimeter_punching,
)
from tbdy_next.engineering.pier_joint_strength import _beam_ends
from tbdy_next.engineering.pier_seismic_shear import audit_wall_capacity_shear_basis
from tbdy_next.engineering.release_gate import build_closure_dashboard, evaluate_release_gate
from tbdy_next.engineering.wall_boundary import classify_compound_pier_geometry

_ROOT = Path(__file__).resolve().parents[1]
_RUN_ID = "RUN-13000000000000000000000000000001"


def _http_get(url: str):
    req = Request(url, method="GET")
    try:
        with urlopen(req, timeout=5) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw)
    except HTTPError as err:
        raw = err.read().decode("utf-8")
        return err.code, json.loads(raw)


class TestFaz13WallsClosure(unittest.TestCase):
    def test_compound_pier_classification_fail_closed(self) -> None:
        # Collinear two-panel wall -> not compound
        collinear = [
            {"bottom_z_m": 0.0, "top_z_m": 3.0, "outline": [[0.0, 0.0], [2.0, 0.0]]},
            {"bottom_z_m": 0.0, "top_z_m": 3.0, "outline": [[2.0, 0.0], [4.0, 0.0]]},
        ]
        res_col = classify_compound_pier_geometry(collinear)
        self.assertFalse(res_col["is_compound"])
        self.assertEqual(res_col["shape"], "COLLINEAR_OR_SINGLE")
        self.assertIsNone(res_col["disposition"])

        # L-shaped corner pier -> UNSUPPORTED_COMPOUND_PIER_GEOMETRY
        l_shape = [
            {"bottom_z_m": 0.0, "top_z_m": 3.0, "outline": [[0.0, 0.0], [3.0, 0.0]]},
            {"bottom_z_m": 0.0, "top_z_m": 3.0, "outline": [[3.0, 0.0], [3.0, 2.0]]},
        ]
        res_l = classify_compound_pier_geometry(l_shape)
        self.assertTrue(res_l["is_compound"])
        self.assertEqual(res_l["shape"], "L_CORNER")
        self.assertEqual(res_l["disposition"], "UNSUPPORTED_COMPOUND_PIER_GEOMETRY")
        self.assertGreater(res_l["max_perp_offset_m"], 0.1)

        # U/T branched 3-panel pier
        u_shape = [
            {"bottom_z_m": 0.0, "top_z_m": 3.0, "outline": [[0.0, 0.0], [0.0, 2.0]]},
            {"bottom_z_m": 0.0, "top_z_m": 3.0, "outline": [[0.0, 2.0], [4.0, 2.0]]},
            {"bottom_z_m": 0.0, "top_z_m": 3.0, "outline": [[4.0, 2.0], [4.0, 0.0]]},
        ]
        res_u = classify_compound_pier_geometry(u_shape)
        self.assertTrue(res_u["is_compound"])
        self.assertEqual(res_u["shape"], "T_OR_C_OR_U_BRANCHED")
        self.assertEqual(res_u["disposition"], "UNSUPPORTED_COMPOUND_PIER_GEOMETRY")

    def test_strong_wall_clear_face_offset_station_supported_and_bad_rejected(self) -> None:
        def _tbl(fields, rows, units_by_field=None, table_version=None):
            meta = {"status": "OK", "field_keys": fields}
            if units_by_field:
                meta["units_by_field"] = units_by_field
            if table_version is not None:
                meta["table_version"] = table_version
            return {
                "status": "CAPTURED",
                "fields": fields,
                "rows": rows,
                "row_count": len(rows),
                "field_metadata": meta,
            }

        def _make_inputs(offset_i_mm: float, target_station_m: float):
            source = {
                "vs06_b1_geometry_source": {
                    "table_reads": {
                        "Wall Object Connectivity": _tbl(
                            ["UniqueName", "UniquePt3", "UniquePt4", "Story"],
                            [{"UniqueName": "W1", "UniquePt3": "P1", "UniquePt4": "P2", "Story": "S1"}],
                        ),
                        "Point Object Connectivity": _tbl(
                            ["UniqueName", "X", "Y", "Z"],
                            [
                                {"UniqueName": "P1", "X": "0", "Y": "0", "Z": "3"},
                                {"UniqueName": "P2", "X": "4", "Y": "0", "Z": "3"},
                                {"UniqueName": "P3", "X": "9", "Y": "0", "Z": "3"},
                            ],
                            units_by_field={"X": "m", "Y": "m", "Z": "m"},
                        ),
                    }
                },
                "column_axial": {
                    "r10_source": {
                        "table_reads": {
                            "Frame Assignments - Insertion Point": _tbl(
                                ["UniqueName", "CardinalPt", "Story", "OffsetCSys", "XI", "YI", "ZI", "XJ", "YJ", "ZJ"],
                                [{"UniqueName": "B1", "CardinalPt": "10 (Centroid)", "Story": "S1", "OffsetCSys": "Global",
                                  "XI": "0", "YI": "0", "ZI": "0", "XJ": "0", "YJ": "0", "ZJ": "0"}],
                                units_by_field={"XI": "m", "YI": "m", "ZI": "m", "XJ": "m", "YJ": "m", "ZJ": "m"},
                                table_version=1,
                            )
                        }
                    }
                },
                "geometry_capture": {
                    "tables": {
                        "BEAM_CONNECTIVITY": _tbl(
                            ["UniqueName", "Story", "UniquePtI", "UniquePtJ"],
                            [{"UniqueName": "B1", "Story": "S1", "UniquePtI": "P2", "UniquePtJ": "P3"}],
                        )
                    }
                },
            }
            stages = {
                "beam_r10": {
                    "beams": [{
                        "member_id": "B1",
                        "label": "B101",
                        "width_mm": 300.0,
                        "length_mm": 5000.0,
                        "horizontal_local2_up": True,
                        "point_i": "P2",
                        "point_j": "P3",
                        "end_offsets_mm": {"I": offset_i_mm, "J": 0.0},
                        "selected_design": {"status": "CONDITIONAL_DESIGN_CALCULATED"},
                        "ends": {
                            "I": {
                                "released_for_bending": False,
                                "target_station_m": target_station_m,
                                "engineer_selection": {
                                    "status": "BEAM_SELECTED_CALCULATED",
                                    "capacity": {
                                        "status": "BEAM_CAPACITY_REFERENCE",
                                        "axial_force_scenario_n": 0,
                                        "positive_m3_knm": 150.0,
                                        "negative_m3_knm": -200.0,
                                        "points": [
                                            {"rotation_sign": 1, "tolerance_knm": 0.5},
                                            {"rotation_sign": -1, "tolerance_knm": 0.5},
                                        ],
                                    },
                                },
                            }
                        },
                    }]
                }
            }
            return source, stages

        panel = {"member": "W1", "story": "S1", "top_z_m": 3.0}
        # Clear-face offset = 250 mm -> face station = 0.25 m
        src_ok, st_ok = _make_inputs(250.0, 0.25)
        ends = _beam_ends(src_ok, st_ok, panel, 300.0)
        self.assertEqual(len(ends), 1)
        self.assertEqual(ends[0]["station_basis"], "CLEAR_FACE_OFFSET_STATION")
        self.assertAlmostEqual(ends[0]["face_offset_mm"], 250.0)

        # Mismatched target station -> fail-closed
        src_bad, st_bad = _make_inputs(250.0, 0.0)
        with self.assertRaisesRegex(ValueError, "ACTUAL_WALL_FACE_BEAM_DESIGN_STATION_REQUIRED"):
            _beam_ends(src_bad, st_bad, panel, 300.0)

    def test_audit_wall_capacity_shear_basis_sensitivity(self) -> None:
        ws = {
            "piers": [{
                "pier": "PW1",
                "capacity_shear_summary": {
                    "base_scenarios": {"LOW": {"EX": {"beta_v": 1.5}}}
                },
                "seismic_sections": [
                    {
                        "ve_upper_kn": 1800.0,
                        "capacity_shear": {
                            "governing_branch": "PRIMARY_EQ_7_16",
                            "beta_v": 1.5,
                            "vd_raw_kn": 500.0,
                            "ve_prime": 1800.0,
                            "ve_final": 1800.0,
                        },
                    },
                    {
                        "capacity_shear": {"status": "HOLD"},
                    },
                ],
                "strong_wall_connections": [
                    {"status": "STRONG_WALL_BOUND_SATISFIED", "upper_utilization": 0.65},
                    {"status": "HOLD", "reason": "ACTUAL_WALL_FACE_BEAM_DESIGN_STATION_REQUIRED"},
                ],
            }]
        }
        holds = [{"pier": "PL1", "shape": "L_CORNER", "disposition": "UNSUPPORTED_COMPOUND_PIER_GEOMETRY"}]
        audit = audit_wall_capacity_shear_basis(ws, compound_pier_holds=holds)
        self.assertEqual(audit["beta_v_values"], [1.5])
        self.assertEqual(audit["governing_branch_counts"], {"HOLD": 1, "PRIMARY_EQ_7_16": 1})
        self.assertAlmostEqual(audit["beta_v_sensitivity"]["max_ve_beta_1_0_sensitivity_kn"], 1200.0)
        self.assertEqual(audit["strong_wall_summary"]["satisfied"], 1)
        self.assertEqual(audit["strong_wall_summary"]["held"], 1)
        self.assertEqual(audit["compound_pier_hold_count"], 1)
        self.assertEqual(audit["formal_compliance"], "NOT_PROVEN")


class TestFaz13MatFoundationsClosure(unittest.TestCase):
    def test_j_end_column_support_forces_p1e(self) -> None:
        frame = {
            "frame_id": "C9",
            "point_i": "N_TOP",
            "point_j": "N_BOT",
            "axes_global": [[0, 0, -1], [1, 0, 0], [0, -1, 0]],
            "dims": LocalSectionDims(500.0, 500.0),
        }
        elements = [{"ObjName": "C9", "ElmName": "C9-1", "ElmJtI": "N_TOP", "ElmJtJ": "N_BOT"}]
        force_source = {
            "units_code": 6,
            "rowsets": {
                "C9": {
                    "NumberResults": 2,
                    "pRetVal": 0,
                    "Obj": ["C9", "C9"],
                    "ObjSta": [0.0, 3.5],
                    "Elm": ["C9-1", "C9-1"],
                    "ElmSta": [0.0, 3.5],
                    "LoadCase": ["ULS", "ULS"],
                    "StepType": ["Single Value", "Single Value"],
                    "StepNum": [0, 0],
                    "P": [-900.0, -1200.0],
                    "V2": [10.0, 12.0],
                    "V3": [5.0, 6.0],
                    "T": [0.0, 0.0],
                    "M2": [20.0, 40.0],
                    "M3": [30.0, 60.0],
                }
            },
        }
        g_vec, l_vec = _column_end_forces_at_end(frame, "j", elements, force_source, "ULS")
        self.assertIsNotNone(g_vec)
        self.assertIsNotNone(l_vec)
        self.assertAlmostEqual(g_vec[0], 1200.0)
        self.assertAlmostEqual(g_vec[1], -40.0)
        self.assertAlmostEqual(g_vec[2], -60.0)
        self.assertAlmostEqual(l_vec[1], -40.0)
        self.assertAlmostEqual(l_vec[2], 60.0)

    def test_ts500_open_perimeter_edge_and_corner_punching(self) -> None:
        # Box [-0.5, 0.5, -0.5, 0.5], d=0.5 m, open side 0 (x=-0.5) -> active sides 1,2,3 (length 3.0 m)
        edge = ts500_open_perimeter_punching(
            n_kn=1000.0,
            ml2_knm=50.0,
            ml3_knm=80.0,
            box=(-0.5, 0.5, -0.5, 0.5),
            open_sides=[0],
            d_m=0.5,
            up_m=3.0,
            fctd_mpa=1.278,
            vpd_kn=900.0,
        )
        cx_exp = (1.0 * 0.5 + 1.0 * 0.0 + 1.0 * 0.0) / 3.0
        cy_exp = 0.0
        ex_exp = 0.40 * (80.0 + 900.0 * cx_exp) / 1000.0
        ey_exp = 0.40 * 50.0 / 1000.0
        gamma_exp = 1.0 / (1.0 + 1.5 * (ex_exp + ey_exp) / math.sqrt(1.0 * 1.0))
        vpr_exp = gamma_exp * 1.278 * 1000.0 * 3.0 * 0.5
        self.assertEqual(edge["branch"], "EDGE")
        self.assertAlmostEqual(edge["perimeter_centroid_m"][0], cx_exp, places=6)
        self.assertAlmostEqual(edge["perimeter_centroid_m"][1], cy_exp, places=6)
        self.assertAlmostEqual(edge["gamma"], gamma_exp, places=6)
        self.assertAlmostEqual(edge["vpr_kn"], vpr_exp, places=4)

        corner = ts500_open_perimeter_punching(
            n_kn=1000.0,
            ml2_knm=50.0,
            ml3_knm=80.0,
            box=(-0.5, 0.5, -0.5, 0.5),
            open_sides=[0, 2],
            d_m=0.5,
            up_m=2.0,
            fctd_mpa=1.278,
            vpd_kn=900.0,
        )
        self.assertEqual(corner["branch"], "CORNER")
        self.assertAlmostEqual(corner["perimeter_centroid_m"][0], 0.25, places=6)
        self.assertAlmostEqual(corner["perimeter_centroid_m"][1], 0.25, places=6)

    def test_mat_flexure_wood_armer_and_ts500_floor(self) -> None:
        mat_info = {
            "M1": {"label": "F1", "thickness_m": 0.60, "material": "C30", "sect_prop": "MAT60"},
            "M2": {"label": "F2", "thickness_m": 0.60, "material": "C30", "sect_prop": "MAT60"},
        }
        # Absent shell moments -> HOLD
        hold_res = evaluate_mat_flexure_wood_armer(None, mat_info=mat_info, fck_by_mat={"C30": 30.0}, gamma_c=1.50)
        self.assertEqual(hold_res["status"], "HOLD_MISSING_MAT_SHELL_MOMENTS")
        self.assertEqual(hold_res["held_panel_count"], 2)

        # Moderate & high bending moments
        res = evaluate_mat_flexure_wood_armer(
            {
                "M1": {"m11": 80.0, "m22": 60.0, "m12": 20.0},
                "M2": {"m11": 650.0, "m22": 400.0, "m12": 80.0},
            },
            mat_info=mat_info,
            fck_by_mat={"C30": 30.0},
            gamma_c=1.20,  # statutory floor lifts to 1.50
            rebar_policy={"cover_mm": 50.0, "phi_mm": 16.0, "spacing_mm": 150.0},
        )
        self.assertEqual(res["gamma_c"], 1.50)
        self.assertEqual(res["evaluated_panel_count"], 2)
        self.assertEqual(res["within_limit_count"], 1)
        self.assertEqual(res["exceedance_count"], 1)
        self.assertEqual(res["status"], "EXCEEDANCE")
        m1_row = next(r for r in res["rows"] if r["uid"] == "M1")
        self.assertAlmostEqual(m1_row["as_min_per_face_mm2_m"], 600.0)


class TestFaz13ClosureDashboardReportAndWeb(unittest.TestCase):
    def test_release_gate_g7_closure_dashboard_and_html(self) -> None:
        report = {
            "run_id": _RUN_ID,
            "model": "Generic.EDB",
            "source_mode": "LIVE_ETABS",
            "engineering_release": "NOT_READY",
            "formal_compliance": "NOT_PROVEN",
            "building_design": {
                "wall_sections": {
                    "evaluated_axial": 4,
                    "axial_limit_exceedances": 0,
                    "evaluated_capacity_shear": 4,
                    "expected_capacity_shear": 4,
                    "satisfied_capacity_shear": 4,
                    "capacity_shear_basis_audit": {
                        "beta_v_values": [1.5],
                        "governing_branch_counts": {"PRIMARY_EQ_7_16": 4},
                        "beta_v_sensitivity": {"max_ve_kn": 1500.0, "max_vd_kn": 450.0, "max_ve_beta_1_0_sensitivity_kn": 1000.0},
                        "strong_wall_summary": {"expected": 2, "evaluated": 1, "satisfied": 1, "held": 1, "blocker_counts": {"ACTUAL_WALL_FACE_BEAM_DESIGN_STATION_REQUIRED": 1}},
                        "compound_pier_hold_count": 1,
                        "compound_pier_holds": [{"pier": "PL1", "shape": "L_CORNER"}],
                    },
                },
                "mat_foundation": {
                    "status": "EVALUATED_WITH_HOLDS",
                    "total_mat_panels": 2,
                    "horizontal_mat_panels": 2,
                    "sloped_mat_panels": 0,
                    "contact_pressure": {
                        "status": "WITHIN_LIMIT",
                        "evaluated_panel_count": 2,
                        "held_panel_count": 0,
                        "bearing_status": "WITHIN_LIMIT",
                        "bearing_limit_kpa": 250.0,
                        "bearing_utilization": 0.5,
                        "service_qmin_kpa": 40.0,
                        "service_qmax_kpa": 125.0,
                    },
                    "punching": {
                        "status": "WITHIN_LIMIT",
                        "total_interfaces": 3,
                        "evaluated_count": 3,
                        "within_limit_count": 3,
                        "exceedance_count": 0,
                        "held_count": 0,
                        "branch_counts": {"INTERIOR": 1, "EDGE": 1, "CORNER": 1},
                        "seismic_punching": {"evaluated": False, "status": "HOLD_SEISMIC_PUNCHING_CASE_REQUIRED"},
                    },
                    "flexure": {
                        "status": "HOLD_MISSING_MAT_SHELL_MOMENTS",
                        "method": "WOOD_ARMER_TWO_FACE",
                        "total_panel_count": 2,
                        "evaluated_panel_count": 0,
                        "within_limit_count": 0,
                        "exceedance_count": 0,
                        "held_panel_count": 2,
                    },
                },
                "frame_confinement": {
                    "columns": [{
                        "foundation_continuation": {
                            "model_depth_mm": 500.0,
                            "required_mm": 600.0,
                            "gross_depth_sufficient": False,
                            "interfaces": [{"sufficient": False}],
                        }
                    }]
                },
            },
        }
        summary = build_engineer_summary(report)
        gate = evaluate_release_gate(summary)
        g7 = next(g for g in gate["gates"] if g["id"] == "G7_WALLS_SLABS_AND_SUPPORTS")
        self.assertEqual(g7["status"], "FAIL")
        self.assertIn("UNSUPPORTED_COMPOUND_PIER_GEOMETRY:1", g7["reasons"])
        self.assertIn("FOUNDATION_CONTINUATION_FAILURES:1", g7["reasons"])
        self.assertIn("MAT_FLEXURE_SHELL_MOMENTS_MISSING", g7["reasons"])

        dash = build_closure_dashboard(summary, gate_result=gate)
        self.assertEqual(dash["walls_closure"]["compound_pier_hold_count"], 1)
        self.assertEqual(dash["foundations_closure"]["punching_branch_counts"]["EDGE"], 1)
        self.assertEqual(dash["foundations_closure"]["seismic_punching_status"], "HOLD_SEISMIC_PUNCHING_CASE_REQUIRED")
        self.assertEqual(dash["foundations_closure"]["flexure_status"], "HOLD_MISSING_MAT_SHELL_MOMENTS")
        self.assertEqual(dash["formal_compliance"], "NOT_PROVEN")

        html = render_engineer_summary_html(summary)
        self.assertIn("UNSUPPORTED_COMPOUND_PIER_GEOMETRY", html)
        self.assertIn("Capacity Shear Basis (TBDY §7.6.6.3)", html)
        self.assertIn("HOLD_SEISMIC_PUNCHING_CASE_REQUIRED", html)
        self.assertIn("Mat Flexure (Wood–Armer As)", html)

    def test_web_closure_status_endpoint_and_ui_assets(self) -> None:
        html = (_ROOT / "src/tbdy_next/static/workspace.html").read_text(encoding="utf-8")
        js = (_ROOT / "src/tbdy_next/static/workspace.js").read_text(encoding="utf-8")
        for token in ("deskClosureCard", "deskRefreshClosure", "deskClosureStatus", "deskClosureTable"):
            self.assertIn(token, html)
        for token in ("/api/closure-status", "renderClosurePanel", "deskRefreshClosure"):
            self.assertIn(token, js)

        fake_report = {
            "run_id": _RUN_ID,
            "model": "Office.EDB",
            "engineering_release": "NOT_READY",
            "formal_compliance": "NOT_PROVEN",
            "provenance": {"input_sha256": "a" * 64, "results_sha256": "b" * 64},
            "building_design": {},
        }
        with TemporaryDirectory() as tmp:
            handler = web.make_handler(Path(tmp))
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{port}"
            try:
                bad_code, bad_body = _http_get(f"{base}/api/closure-status?run_id=invalid")
                self.assertEqual(bad_code, 400)
                self.assertEqual(bad_body["error"], "EXACT_RUN_ID_REQUIRED")

                with mock.patch.object(web, "build_complete_report", return_value=fake_report):
                    code, body = _http_get(f"{base}/api/closure-status?run_id={_RUN_ID}")
                self.assertEqual(code, 200)
                self.assertEqual(body["schema"], "tbdy.next.closure-dashboard.v1")
                self.assertEqual(body["run_id"], _RUN_ID)
                self.assertEqual(body["engineering_release"], "NOT_READY")
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2)

    def test_faz13_files_outside_g2_fingerprint_list(self) -> None:
        src = inspect.getsource(g2_contract.frame_implementation_sha256)
        for rel in (
            "engineering/wall_boundary.py",
            "engineering/pier_joint_strength.py",
            "engineering/pier_seismic_shear.py",
            "engineering/wall_section.py",
            "engineering/mat_foundation_eval.py",
            "engineering/release_gate.py",
            "engineer_summary_report.py",
            "web.py",
        ):
            self.assertNotIn(rel, src)


if __name__ == "__main__":
    unittest.main()
