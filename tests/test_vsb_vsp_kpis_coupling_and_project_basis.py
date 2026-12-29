"""VS-B + VS-P tests: Blood Panel details, column KPI breakdown, coupling beam metadata & project seismic basis UI/API."""
from __future__ import annotations

import inspect
import json
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from tbdy_next.engineer_summary_report import build_engineer_summary, render_engineer_summary_html
from tbdy_next.engineering import g2_contract
from tbdy_next.engineering.coupling_beam_design import evaluate_coupling_beams
from tbdy_next.engineering.preflight_diagnostics import build_diagnostic_panel
from tbdy_next.engineering.project_basis import (
    SCHEMA as BASIS_SCHEMA,
    compute_bys,
    compute_dts,
    infer_project_basis_hints,
    validate_and_seal_project_basis,
)
from tbdy_next.web import make_handler


class VsbVspTests(unittest.TestCase):
    def test_blood_panel_area_mismatch_names_exact_property(self) -> None:
        panel = build_diagnostic_panel([{
            "id": "cracked_section_modifiers",
            "status": "FAIL",
            "reasons": ["AREA_TABLE_4_2_MODIFIERS_MISMATCHED"],
            "details": {
                "all_columns_match_0_70": True,
                "all_beams_match_0_35": True,
                "wall_slab_modifiers_audited": True,
                "all_area_properties_match_table_4_2": False,
                "area_properties_checked": 7,
                "mismatched_area_properties": [{"name": "WALL_BASE_30"}],
            },
        }])
        self.assertIn("area_ok=False(1/7: WALL_BASE_30)", panel[0]["measured_value"])

    def test_column_kpi_breakdown_and_gravity_ve_disclosure(self) -> None:
        rep = {
            "building_design": {
                "column_count": 3,
                "column_status_counts": {"failed": 3},
                "columns": [
                    {
                        "member_id": "10",
                        "label": "C1",
                        "story": "L1",
                        "status": "failed",
                        "reason": "MODEL_CLEAR_LENGTH_UNRESOLVED; CONNECTED_BEAM_SELECTED_DESIGN_EXCEEDED:20",
                    },
                    {
                        "member_id": "11",
                        "label": "C2",
                        "story": "L1",
                        "status": "failed",
                        "reason": "COLUMN_CAPACITY_SHEAR_VE_EXCEEDS_TS500_VR",
                    },
                    {
                        "member_id": "12",
                        "label": "C3",
                        "story": "L1",
                        "status": "failed",
                        "reason": "COLUMN_TRANSVERSE_AND_CROSSTIE_TBDY_RULES_NOT_MET",
                    },
                ],
                "beam_count": 2,
                "beam_independent_design": {
                    "beam_count": 2,
                    "qualified_beam_count": 0,
                    "beams": [
                        {"member_id": "20", "status": "EXCEEDANCE"},
                        {"member_id": "21", "status": "EXCEEDANCE"},
                    ],
                },
                "coupling_beams": {
                    "evaluated_count": 0,
                    "satisfied_count": 0,
                    "failed_count": 0,
                    "blocked_count": 1,
                    "coupling_beam_member_ids": ["20"],
                    "outcome": "HOLD",
                    "beams": [{
                        "member_id": "20",
                        "label": "CB1",
                        "story": "L1",
                        "section": "B30x60",
                        "width_mm": 300.0,
                        "height_mm": 600.0,
                        "ln_over_h_physical": 2.1,
                        "ln_over_h_basis": "GEOMETRIC_CENTERLINE_MINUS_OFFSETS",
                        "end_wall_ids": {"I": ["W1"], "J": ["W2"]},
                        "status": "HOLD",
                    }],
                },
            },
            "column_candidate_schedule": {
                "expected_column_count": 3,
                "bound_column_count": 3,
                "rows": [
                    {"member_id": "10", "pmm_max_utilization": 0.45, "section": "S40x180"},
                    {"member_id": "11", "pmm_max_utilization": 0.55, "section": "S40x180"},
                    {"member_id": "12", "pmm_max_utilization": 0.40, "section": "S30x120"},
                ],
            },
            "column_engineering": {
                "shear_confinement": {
                    "exceedances": 1,
                    "exceedance_member_ids": ["11"],
                    "top_members": [{
                        "member_id": "11",
                        "vd_floor_kn": 100.0,
                        "ve_kn": 4900.0,
                        "vr_kn": 2800.0,
                        "max_ve_vr": 1.75,
                        "combination": "1.4G+1.6Q",
                    }],
                }
            },
        }
        summary = build_engineer_summary(rep)
        summary["columns"]["column_engineering"] = rep["column_engineering"]
        brk = summary["columns"]["failed_columns_breakdown"]
        self.assertEqual(brk["pmm_exceeded"], 0)
        self.assertEqual(brk["shear_exceeded"], 1)
        self.assertEqual(brk["detailing_crosstie"], 1)
        self.assertEqual(brk["cascaded_connected_beam"], 1)
        self.assertEqual(summary["beams"]["coupling_beam_uls_overlap_count"], 1)
        self.assertEqual(summary["beams"]["regular_frame_beam_uls_exceedances"], 1)
        html = render_engineer_summary_html(summary)
        self.assertIn("0 direct magnified PMM · 1 capacity shear · 1 detailing · 1 connected-beam cascade", html)
        self.assertIn("Gravity-combo Ve &gt;&gt; Vd review", html)

    def test_coupling_beam_hold_populates_metadata_and_ids(self) -> None:
        source = {
            "geometry_capture": {
                "tables": {
                    "COLUMN_CONNECTIVITY": {"rows": []},
                    "BEAM_CONNECTIVITY": {
                        "rows": [{"UniqueName": "B1", "Story": "L1", "BeamBay": "KB1", "UniquePtI": "P1", "UniquePtJ": "P2"}]
                    },
                    "FRAME_ASSIGNMENTS": {"rows": [{"UniqueName": "B1", "AnalysisSect": "B30x60"}]},
                    "RECTANGULAR_SECTIONS": {"rows": [{"Name": "B30x60", "t3": "0.60", "t2": "0.30"}]},
                }
            },
            "vs06_b1_geometry_source": {
                "table_reads": {
                    "Wall Object Connectivity": {
                        "status": "CAPTURED",
                        "rows": [
                            {"UniqueName": "W1", "UniquePt1": "P1", "UniquePt2": "P0", "UniquePt3": "P0T", "UniquePt4": "P1T"},
                            {"UniqueName": "W2", "UniquePt1": "P2", "UniquePt2": "P3", "UniquePt3": "P3T", "UniquePt4": "P2T"},
                        ],
                    },
                    "Point Object Connectivity": {
                        "status": "CAPTURED",
                        "rows": [
                            {"UniqueName": "P0", "X": "-2", "Y": "0", "Z": "0"},
                            {"UniqueName": "P1", "X": "0", "Y": "0", "Z": "0"},
                            {"UniqueName": "P2", "X": "1.5", "Y": "0", "Z": "0"},
                            {"UniqueName": "P3", "X": "3.5", "Y": "0", "Z": "0"},
                            {"UniqueName": "P0T", "X": "-2", "Y": "0", "Z": "3"},
                            {"UniqueName": "P1T", "X": "0", "Y": "0", "Z": "3"},
                            {"UniqueName": "P2T", "X": "1.5", "Y": "0", "Z": "3"},
                            {"UniqueName": "P3T", "X": "3.5", "Y": "0", "Z": "3"},
                        ],
                    },
                }
            },
        }
        res = evaluate_coupling_beams(source, {"beam_r10": {"beams": []}})
        self.assertEqual(res["coupling_beam_member_ids"], ["B1"])
        b1 = res["beams"][0]
        self.assertEqual(b1["status"], "HOLD")
        self.assertEqual(b1["label"], "KB1")
        self.assertEqual(b1["story"], "L1")
        self.assertEqual(b1["section"], "B30x60")
        self.assertAlmostEqual(b1["ln_over_h_physical"], 2.5, places=6)
        self.assertEqual(b1["end_wall_ids"], {"I": ["W1"], "J": ["W2"]})

    def test_project_basis_hints_and_sealer_tbdy_tables(self) -> None:
        hints = infer_project_basis_hints({
            "preflight_model_audit": {
                "checks": [
                    {"id": "mass_source_and_weight", "details": {"live_factor": 0.30}},
                    {"id": "spectrum_axis_and_scaling", "details": {"spectrum_curves": {"FUNC1": {"peak_sa": 0.85}}}},
                ]
            },
            "physical_scope": {"total_height_m": 24.0},
        })
        self.assertEqual(hints["spectrum_source"], "CUSTOM_USER_CURVE")
        self.assertEqual(hints["fields"]["occupancy_class"]["value"], "residential_office")
        self.assertEqual(hints["fields"]["occupancy_class"]["provenance"], "INFERRED_FROM_MASS_SOURCE")
        self.assertFalse(hints["fields"]["occupancy_class"]["verified"])
        self.assertAlmostEqual(hints["fields"]["sds"]["value"], 0.85, places=4)
        self.assertEqual(hints["fields"]["sds"]["provenance"], "INFERRED_FROM_SPECTRUM_CURVE")

        self.assertEqual(compute_dts(0.85, 1), "1a")
        self.assertEqual(compute_dts(0.85, 2), "1")
        self.assertEqual(compute_dts(0.85, 3), "1")
        self.assertEqual(compute_bys("1", 24.0), 5)

        with self.assertRaisesRegex(ValueError, "DRIFT_0_016_REQUIRES_SECTION_1_4"):
            validate_and_seal_project_basis({
                "sds": 0.85, "soil_class": "ZC", "bks": 3, "occupancy_class": "residential_office",
                "hn_m": 24.0, "rx": 7.0, "ry": 7.0, "dx": 2.5, "dy": 2.5, "lambda_drift": 0.45,
                "drift_limit_class": "0.016", "flexible_infill_certified": False, "verified_by": "A. Engineer",
            })

        sealed = validate_and_seal_project_basis({
            "sds": 0.85, "soil_class": "ZC", "bks": 2, "occupancy_class": "school_public",
            "hn_m": 24.0, "rx": 6.0, "ry": 6.0, "dx": 2.5, "dy": 2.5, "lambda_drift": 0.45,
            "drift_limit_class": "0.008", "verified_by": "A. Engineer",
        })
        self.assertEqual(sealed["schema"], BASIS_SCHEMA)
        self.assertEqual(sealed["derived"], {"i_factor": 1.2, "n_live": 0.60, "dts": "1", "bys": 5})
        self.assertEqual(sealed["formal_compliance"], "NOT_PROVEN")
        self.assertEqual(sealed["engineering_release"], "NOT_READY")

    def test_project_basis_http_roundtrip_and_origin_guard(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(root))
            port = server.server_port
            t = threading.Thread(target=server.serve_forever, daemon=True)
            t.start()
            try:
                with urlopen(f"http://127.0.0.1:{port}/api/project-basis") as resp:
                    self.assertEqual(resp.status, 200)
                    data = json.loads(resp.read().decode("utf-8"))
                    self.assertIn("hints", data)

                payload = json.dumps({
                    "sds": 0.72, "soil_class": "ZD", "bks": 3, "occupancy_class": "residential_office",
                    "hn_m": 18.0, "rx": 7.0, "ry": 7.0, "dx": 2.5, "dy": 2.5, "lambda_drift": 0.42,
                    "drift_limit_class": "0.008", "verified_by": "B. Engineer",
                }).encode("utf-8")
                req = Request(
                    f"http://127.0.0.1:{port}/api/project-basis",
                    data=payload,
                    headers={"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{port}"},
                    method="POST",
                )
                with urlopen(req) as resp:
                    self.assertEqual(resp.status, 200)
                    sealed = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(sealed["derived"]["dts"], "2")
                    self.assertEqual(sealed["derived"]["bys"], 5)

                bad_origin = Request(
                    f"http://127.0.0.1:{port}/api/project-basis",
                    data=payload,
                    headers={"Content-Type": "application/json", "Origin": "https://evil.example"},
                    method="POST",
                )
                with self.assertRaises(HTTPError) as ctx:
                    urlopen(bad_origin)
                self.assertEqual(ctx.exception.code, 403)
            finally:
                server.shutdown()
                server.server_close()

    def test_vsb_vsp_files_outside_g2_fingerprint_list(self) -> None:
        src = inspect.getsource(g2_contract.frame_implementation_sha256)
        for rel in (
            "engineering/preflight_diagnostics.py",
            "engineering/coupling_beam_design.py",
            "engineer_summary_report.py",
            "engineering/project_basis.py",
            "web.py",
        ):
            self.assertNotIn(rel, src)


if __name__ == "__main__":
    unittest.main()
