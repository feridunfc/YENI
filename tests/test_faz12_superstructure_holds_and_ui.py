"""Faz 12 tests: superstructure HOLDs, core hardening (F-06/P1-3), and Faz 10/11/12 UI parity."""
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
from tbdy_next.column_engine.section_capacity import Bar, Material, Section
from tbdy_next.engineer_summary_report import build_engineer_summary, render_engineer_summary_html
from tbdy_next.engineer_summary_superstructure import render_joints_and_scwb_html
from tbdy_next.engineering import g2_contract
from tbdy_next.engineering.column_gates import assess_section_with_core_protections
from tbdy_next.engineering.column_pmm import _station_result
from tbdy_next.engineering.column_shear_audit import (
    HOLD_ROTATED,
    MP_OVERSTRENGTH_BASIS,
    evaluate_rotated_column_shear_holds,
    is_rotated_angle,
)
from tbdy_next.engineering.coupling_beam_design import size_coupling_beam_diagonal_rebar
from tbdy_next.engineering.release_gate import evaluate_release_gate
from tbdy_next.engineering.story_sway_index import evaluate_building_story_sway_index

_RUN_ID = "RUN-12000000000000000000000000000001"
_ROOT = Path(__file__).resolve().parents[1]


def _make_section() -> Section:
    mat = Material(fck=30.0, fcd=20.0, fyd=420.0 / 1.15)
    t2 = 400.0
    t3 = 400.0
    a_bar = math.pi * (20.0 ** 2) / 4.0
    bars = (
        Bar(-150.0, -150.0, a_bar),
        Bar(150.0, -150.0, a_bar),
        Bar(-150.0, 150.0, a_bar),
        Bar(150.0, 150.0, a_bar),
        Bar(0.0, -150.0, a_bar),
        Bar(0.0, 150.0, a_bar),
        Bar(-150.0, 0.0, a_bar),
        Bar(150.0, 0.0, a_bar),
    )
    return Section(t2=t2, t3=t3, material=mat, bars=bars)


class _DummySolver:
    def assess(self, _n_n: float, _m2_nmm: float, _m3_nmm: float) -> dict:
        return {
            "status": "WITHIN_SCENARIO_SURFACE",
            "reason": None,
            "utilization": 0.45,
        }


def _http_call(url: str, *, method: str = "GET", payload: dict | None = None, headers: dict | None = None):
    req_hdrs = dict(headers or {})
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        req_hdrs.setdefault("Content-Type", "application/json")
    req = Request(url, data=data, headers=req_hdrs, method=method)
    try:
        with urlopen(req, timeout=5) as resp:
            raw = resp.read().decode("utf-8")
            ctype = resp.headers.get("Content-Type", "")
            return resp.status, ctype, (json.loads(raw) if "json" in ctype else raw)
    except HTTPError as err:
        raw = err.read().decode("utf-8")
        return err.code, err.headers.get("Content-Type", ""), json.loads(raw)


class TestFaz12CoreHardeningAndHolds(unittest.TestCase):
    def test_p1_3_rotated_column_capacity_shear_holds_and_basis(self) -> None:
        self.assertFalse(is_rotated_angle(0.0))
        self.assertFalse(is_rotated_angle(90.0))
        self.assertFalse(is_rotated_angle(180.0))
        self.assertTrue(is_rotated_angle(30.0))
        self.assertTrue(is_rotated_angle(45.0))
        self.assertTrue(is_rotated_angle(-22.5))

        stages = {
            "r10_live": {
                "per_member": {
                    "10": {"label": "C1", "story": "S1", "local_axis_angle_deg": 0.0, "capacity_shear_ve": None},
                    "11": {"label": "C2", "story": "S1", "local_axis_angle_deg": 90.0, "capacity_shear_ve": None},
                    "12": {"label": "C3", "story": "S1", "local_axis_angle_deg": 35.0, "capacity_shear_ve": None, "engineer_capacity_shear_ve": None},
                    "13": {"label": "C4", "story": "S1", "local_axis_angle_deg": 45.0, "capacity_shear_ve": {"axes": {"V2": {}}}},
                }
            }
        }
        res = evaluate_rotated_column_shear_holds({}, stages)
        self.assertEqual(res["status"], "HOLD_ROTATED_COLUMNS_PRESENT")
        self.assertEqual(res["checked_column_count"], 4)
        self.assertEqual(res["rotated_column_count"], 2)
        self.assertEqual(res["rotated_hold_count"], 1)
        self.assertEqual(res["rotated_holds"][0]["member_id"], "12")
        self.assertEqual(res["rotated_holds"][0]["status"], HOLD_ROTATED)
        self.assertEqual(res["mp_overstrength_basis"]["factor"], MP_OVERSTRENGTH_BASIS["factor"])
        self.assertIn("§7.3.5", res["mp_overstrength_basis"]["scwb_basis_distinct"])
        self.assertEqual(res["formal_compliance"], "NOT_PROVEN")

    def test_f06_core_protection_unification_and_column_pmm(self) -> None:
        sec = _make_section()
        dims = LocalSectionDims(sec.t2, sec.t3)
        # fck=30, fcd=20, Ac=160,000 mm2 -> 0.40*fck*Ac = 1920 kN, 0.90*fcd*Ac = 2880 kN.
        ok = assess_section_with_core_protections(
            sec, nd_kn=1000.0, m2_knm=50.0, m3_knm=40.0, dims=dims,
            is_seismic_combo=True, capacity_solver=_DummySolver(),
        )
        self.assertEqual(ok["status"], "WITHIN_SCENARIO_SURFACE")
        self.assertFalse(ok["axial_cap_exceeded"])

        # Gravity between 1920 kN and 2880 kN stays within caps
        grav_mid = assess_section_with_core_protections(
            sec, nd_kn=2200.0, m2_knm=50.0, m3_knm=40.0, dims=dims,
            is_seismic_combo=False, capacity_solver=_DummySolver(),
        )
        self.assertEqual(grav_mid["status"], "WITHIN_SCENARIO_SURFACE")

        # Seismic combo > 1920 kN overrides raw PMM pass
        seis_exc = assess_section_with_core_protections(
            sec, nd_kn=2200.0, m2_knm=50.0, m3_knm=40.0, dims=dims,
            is_seismic_combo=True, capacity_solver=_DummySolver(),
        )
        self.assertEqual(seis_exc["status"], "AXIAL_CAP_EXCEEDED")
        self.assertTrue(seis_exc["axial_cap_exceeded"])
        self.assertIn("CHK004_TBDY_7_3_1_2_AXIAL_LIMIT_EXCEEDED", seis_exc["reason"])

        # Gravity combo > 2880 kN overrides raw PMM pass
        grav_exc = assess_section_with_core_protections(
            sec, nd_kn=3000.0, m2_knm=50.0, m3_knm=40.0, dims=dims,
            is_seismic_combo=False, capacity_solver=_DummySolver(),
        )
        self.assertEqual(grav_exc["status"], "AXIAL_CAP_EXCEEDED")
        self.assertIn("CHK005_TS500_7_7_AXIAL_LIMIT_EXCEEDED", grav_exc["reason"])

        # column_pmm._station_result also enforces caps when section is supplied
        native_row = ("1", 0.0, "1-1", 0.0, "SEIS_X", "Max", 0.0, -2200.0, 0.0, 0.0, 0.0, 50.0, 40.0)
        st = _station_result(native_row, dims, _DummySolver(), section=sec, is_seismic_combo=True)
        self.assertEqual(st["status"], "AXIAL_CAP_EXCEEDED")
        self.assertIn("axial_cap_gate", st)

    def test_coupling_beam_diagonal_rebar_sizing_eq_7_18(self) -> None:
        ve_kn = 900.0
        ln_mm = 1200.0
        h_mm = 800.0
        bw_mm = 300.0
        fyd = 420.0 / 1.15
        cover = 40.0
        z_diag = h_mm - 2.0 * cover
        expected_sin = math.sin(math.atan2(z_diag, ln_mm))
        expected_asd = (ve_kn * 1000.0) / (2.0 * fyd * expected_sin)

        res = size_coupling_beam_diagonal_rebar(
            ve_kn=ve_kn, ln_mm=ln_mm, h_mm=h_mm, bw_mm=bw_mm, fyd_mpa=fyd, cover_mm=cover,
        )
        self.assertEqual(res["status"], "DIAGONAL_SIZING_CALCULATED_NOT_PROVEN")
        self.assertAlmostEqual(res["required_asd_per_bundle_mm2"], expected_asd, places=6)
        self.assertGreaterEqual(res["provided_asd_per_bundle_mm2"], expected_asd)
        self.assertEqual(res["formal_compliance"], "NOT_PROVEN")

        bad = size_coupling_beam_diagonal_rebar(
            ve_kn=500.0, ln_mm=0.0, h_mm=600.0, bw_mm=300.0, fyd_mpa=fyd,
        )
        self.assertEqual(bad["status"], "HOLD_INVALID_DIAGONAL_GEOMETRY")

    def test_scwb_slab_steel_hold_and_release_gate_g5(self) -> None:
        scwb_sec = {
            "scwb": {
                "total": 2,
                "exempt_count": 0,
                "satisfied_count": 2,
                "below_1_0_count": 0,
                "boundary_review_count": 0,
                "min_ratio_non_exempt": 1.25,
                "slab_steel_participation_included": False,
                "bottom_rows": [{
                    "joint_id": "J1", "column_ids": "1", "beam_ids": "2",
                    "direction": "X", "governing_case": "SX (+)",
                    "sum_mrc": 500.0, "sum_mrb": 350.0, "norm_ratio": 1.19,
                    "exempt": False, "satisfied": True, "case_status": "OK",
                }],
            }
        }
        scwb_html_en = render_joints_and_scwb_html(scwb_sec, lang="en")
        self.assertIn("conditionally satisfied (HOLD — slab steel excluded)", scwb_html_en)
        self.assertIn("CONDITIONAL (HOLD)", scwb_html_en)
        scwb_html_tr = render_joints_and_scwb_html(scwb_sec, lang="tr")
        self.assertIn("koşullu sağlayan (HOLD — döşeme donatısı hariç)", scwb_html_tr)
        self.assertIn("KOŞULLU (HOLD)", scwb_html_tr)

        summary = {
            "columns": {
                "expected_count": 4,
                "evaluated_count": 4,
                "status_counts": {"conditional": 4},
                "failed_columns": [],
                "column_engineering": {"axial": {"exceedances": 0}},
                "column_shear_audit": {"rotated_hold_count": 2},
            },
            "joints_and_scwb": {
                "scwb": {"total": 4, "below_1_0_count": 0, "slab_steel_participation_included": False},
                "joint_shear": {"total": 4, "slab_steel_participation_included": False},
            },
        }
        g5 = next(g for g in evaluate_release_gate(summary)["gates"] if g["id"] == "G5_COLUMNS_AND_SCWB")
        self.assertEqual(g5["status"], "HOLD")
        self.assertIn("SCWB_SLAB_STEEL_PARTICIPATION_EXCLUDED", g5["reasons"])
        self.assertIn("JOINT_SHEAR_SLAB_STEEL_PARTICIPATION_EXCLUDED", g5["reasons"])
        self.assertIn("ROTATED_COLUMN_CAPACITY_SHEAR_HOLD:2", g5["reasons"])

    def test_story_sway_index_reads_model_audit_gate_id_key(self) -> None:
        stages = {
            "analysis_setup_reconciliation": {
                "preflight_model_audit": {
                    "checks": [
                        {"id": "lock_units_generation", "status": "PASS"},
                        {"id": "cracked_section_modifiers", "status": "PASS"},
                    ]
                },
                "cracked_section_stiffness_audit": {
                    "status": "ETABS_TABLE_4_2_MODIFIERS_VERIFIED",
                    "all_columns_match_0_70": True,
                    "all_beams_match_0_35": True,
                },
            }
        }
        evidence = {
            "r08_second_order": {
                "model": "Generic.EDB",
                "results": [{
                    "story": "S1", "direction": "X", "case": "RSX",
                    "story_height_m": "3.0",
                    "etabs_avg_drift_m_candidate": "0.006",
                    "cumulative_seismic_weight_kn_candidate": "10000.0",
                    "reduced_story_shear_kn_candidate": "1500.0",
                }],
            }
        }
        res = evaluate_building_story_sway_index({}, stages, evidence)
        self.assertTrue(res["analysis_generation_proven"])
        self.assertEqual(res["uncracked_reconciliation"]["table_4_2_modifiers"]["wall_inplane"], 0.50)
        self.assertIn("basement_sway_policy_audit", res)
        self.assertIsNotNone(res["basement_sway_policy_audit"]["phi_q_max"])
        self.assertFalse(res["basement_sway_policy_audit"]["motor_sway_policy_changed"])


class TestFaz12UiParityAndWebApis(unittest.TestCase):
    def test_engineer_summary_renders_blood_panel_gate_card_diagonal_and_uplift(self) -> None:
        report = {
            "run_id": _RUN_ID,
            "model": "Office.EDB",
            "source_mode": "LIVE_ETABS",
            "engineering_release": "NOT_READY",
            "formal_compliance": "NOT_PROVEN",
            "preflight_model_audit": {
                "profile_id": "GENERIC_TBDY2018_COEFFICIENT_V1",
                "mode": "MODE_C_COEFFICIENT_INDEPENDENT",
                "scope": "upper",
                "gate_decision": "HOLD_MISSING_INPUT",
                "eligible_for_calculation": False,
                "status_counts": {"PASS": 1, "HOLD": 1},
                "checks": [
                    {"id": "lock_units_generation", "status": "PASS", "reasons": [], "details": {"units": 6, "model_locked": True, "analysis_generation_proven": True}},
                    {"id": "mass_source_and_weight", "status": "HOLD", "reasons": ["MASS_SOURCE_MISSING"], "details": {}},
                ],
                "result_sha256": "a" * 64,
            },
            "building_design": {
                "column_count": 2,
                "column_shear_audit": {
                    "rotated_hold_count": 1,
                    "rotated_holds": [{
                        "member_id": "99", "label": "C9", "story": "S1",
                        "local_axis_angle_deg": 30.0, "status": HOLD_ROTATED,
                        "reason": "NON_AXIS_ALIGNED_COLUMN_CAPACITY_SHEAR_REQUIRES_OBLIQUE_PROJECTION",
                    }],
                    "mp_overstrength_basis": MP_OVERSTRENGTH_BASIS,
                },
                "coupling_beams": {
                    "evaluated_count": 1, "satisfied_count": 0, "failed_count": 1, "blocked_count": 0,
                    "outcome": "NUMERICAL_EXCEEDANCE",
                    "beams": [{
                        "member_id": "55", "label": "CB1", "story": "S1", "width_mm": 300, "height_mm": 700,
                        "ln_over_h_physical": 1.6, "ve_physical_kn": 850.0, "tbdy_7_6_8_1_shear_threshold_kn": 200.0,
                        "tbdy_7_6_8_1_shear_ratio": 4.25, "ve_over_vr_confinement": 1.1,
                        "diagonal_reinforcement_required": True,
                        "diagonal_reinforcement": {
                            "required": True, "required_asd_per_bundle_mm2": 2410.5,
                            "inclination_angle_deg": 28.6, "candidate_bundle": "8Ø20",
                        },
                        "failures": ["TBDY_7_6_8_2_DIAGONAL_CAGE_REQUIRED"],
                        "status": "NUMERICAL_EXCEEDANCE",
                    }],
                },
                "mat_foundation": {
                    "status": "HOLD_COMPRESSION_ONLY_LINEAR_UPLIFT",
                    "total_mat_panels": 2,
                    "contact_pressure": {
                        "status": "HOLD_COMPRESSION_ONLY_LINEAR_UPLIFT",
                        "total_panel_count": 2, "evaluated_panel_count": 2,
                        "compression_only_linear_uplift_detected": True,
                        "compression_only_linear_uplift_panel_count": 1,
                    },
                },
            },
        }
        summary = build_engineer_summary(report)
        self.assertIn("diagnostic_panel", summary["preflight_model_audit"])
        self.assertEqual(summary["columns"]["column_shear_audit"]["rotated_hold_count"], 1)
        self.assertTrue(summary["slabs_and_supports"]["mat_foundation"]["contact_pressure"]["compression_only_linear_uplift_detected"])

        html = render_engineer_summary_html(summary)
        self.assertIn(">Check<", html)
        self.assertNotIn("Biomarker", html)
        self.assertIn("Remediation / Notes", html)
        self.assertIn("Formal Release Gate (G1–G7", html)
        self.assertIn("Rotated Column Capacity Shear Holds", html)
        self.assertIn("Asd=2410", html)
        self.assertIn("MAT_COMPRESSION_ONLY_LINEAR_UPLIFT", html)

    def test_web_preflight_and_audit_model_endpoints_and_origin_guard(self) -> None:
        with TemporaryDirectory() as tmp:
            handler = web.make_handler(Path(tmp))
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{server.server_address[1]}"
            try:
                fake_report = {
                    "run_id": _RUN_ID,
                    "model_name": "Office.EDB",
                    "preflight_model_audit": {
                        "profile_id": "GENERIC_TBDY2018_COEFFICIENT_V1",
                        "mode": "MODE_C_COEFFICIENT_INDEPENDENT",
                        "scope": "upper",
                        "gate_decision": "HOLD_MISSING_INPUT",
                        "status_counts": {"HOLD": 1},
                        "checks": [{"id": "mass_source_and_weight", "status": "HOLD", "reasons": ["MASS_SOURCE_MISSING"], "details": {}}],
                        "result_sha256": "b" * 64,
                    },
                }
                with mock.patch.object(web, "build_complete_report", return_value=fake_report):
                    code, ctype, body = _http_call(f"{base}/api/preflight-audit?run_id={_RUN_ID}")
                    self.assertEqual(code, 200)
                    self.assertIn("json", ctype)
                    self.assertEqual(body["diagnostic_panel"][0]["biomarker"], "Mass source and seismic weight")

                    code_h, ctype_h, html = _http_call(f"{base}/report/preflight?run_id={_RUN_ID}")
                    self.assertEqual(code_h, 200)
                    self.assertIn("html", ctype_h)
                    self.assertIn("Mass source and seismic weight", html)
                    self.assertNotIn("Mass Source (ALT/AST)", html)

                    # POST /api/audit-model with inline snapshot
                    code_p, _, res_p = _http_call(
                        f"{base}/api/audit-model",
                        method="POST",
                        payload={"snapshot": {"preflight_inputs": {}}, "mode": "coefficient"},
                    )
                    self.assertEqual(code_p, 200)
                    self.assertEqual(res_p["audit"]["gate_decision"], "HOLD_MISSING_INPUT")
                    self.assertEqual(len(res_p["diagnostic_panel"]), 7)

                    # Cross-origin denied on POST /api/audit-model and POST /api/release-gate
                    code_x1, _, body_x1 = _http_call(
                        f"{base}/api/audit-model",
                        method="POST",
                        payload={"snapshot": {}},
                        headers={"Origin": "http://evil.test"},
                    )
                    self.assertEqual(code_x1, 403)
                    self.assertEqual(body_x1["error"], "CROSS_ORIGIN_DENIED")

                    code_x2, _, body_x2 = _http_call(
                        f"{base}/api/release-gate",
                        method="POST",
                        payload={"run_id": _RUN_ID},
                        headers={"Origin": "http://evil.test"},
                    )
                    self.assertEqual(code_x2, 403)
                    self.assertEqual(body_x2["error"], "CROSS_ORIGIN_DENIED")
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2)

    def test_workspace_ui_assets_expose_gates_and_blood_panel(self) -> None:
        html = (_ROOT / "src/tbdy_next/static/workspace.html").read_text(encoding="utf-8")
        js = (_ROOT / "src/tbdy_next/static/workspace.js").read_text(encoding="utf-8")
        for token in ("settingsGatesTab", "deskGatesSettings", "deskPreflightTable", "deskReleaseGateTable", "deskPreflightQuickLink", "deskSummaryQuickLink"):
            self.assertIn(token, html)
        for token in ("/api/preflight-audit", "/api/release-gate", "/api/signoff-draft", "/report/preflight", "/report/summary", "gates"):
            self.assertIn(token, js)

    def test_faz12_files_outside_g2_fingerprint_list(self) -> None:
        src = inspect.getsource(g2_contract.frame_implementation_sha256)
        for rel in (
            "engineering/column_shear_audit.py",
            "engineering/column_gates.py",
            "engineering/column_pmm.py",
            "engineering/coupling_beam_design.py",
            "engineering/story_sway_index.py",
            "engineering/building_design.py",
            "engineering/release_gate.py",
            "engineer_summary_superstructure.py",
            "engineer_summary_report.py",
            "web.py",
        ):
            self.assertNotIn(rel, src)


if __name__ == "__main__":
    unittest.main()
