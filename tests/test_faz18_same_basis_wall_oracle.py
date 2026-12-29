"""Faz 18 tests: same-basis wall oracle reconciliation, ORACLE_INPUT_MISMATCH gate & CLI."""
from __future__ import annotations

from contextlib import redirect_stdout
import inspect
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile

from tbdy_next import cli
from tbdy_next.engineering import g2_contract
from tbdy_next.engineering.release_gate import (
    SIGNOFF_SCHEMA,
    STAGE4_NOT_READY,
    STAGE4_SIGNED_CANDIDATE,
    evaluate_stage4_signoff_readiness,
    sign_engineer_signoff,
)
from tbdy_next.engineering.wall_oracle_reconciliation import (
    SAME_BASIS_SCHEMA,
    TONF_TO_KN,
    parse_etex_wall_shear_xlsx,
    reconcile_wall_same_basis_oracle,
)


def _write_minimal_xlsx(path: Path, rows: list[list[str]]) -> None:
    def _col(idx: int) -> str:
        name = ""
        n = idx + 1
        while n:
            n, rem = divmod(n - 1, 26)
            name = chr(65 + rem) + name
        return name

    body = []
    for r_i, row in enumerate(rows, 1):
        cells = []
        for c_i, val in enumerate(row):
            if val == "":
                continue
            ref = f"{_col(c_i)}{r_i}"
            esc = str(val).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{esc}</t></is></c>')
        body.append(f'<row r="{r_i}">{"".join(cells)}</row>')
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(body)}</sheetData></worksheet>'
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("xl/worksheets/sheet1.xml", xml)


def _clean_summary() -> dict:
    return {
        "run_id": "RUN-18000000000000000000000000000001",
        "model": "GenericWallOracle.EDB",
        "provenance": {"input_sha256": "c" * 64, "results_sha256": "d" * 64},
        "preflight_model_audit": {
            "profile_id": "GENERIC_TBDY2018_COEFFICIENT_V1",
            "gate_decision": "QUALIFIED_FOR_CALCULATION",
            "checks": [
                {"id": "lock_units_generation", "status": "PASS", "reasons": [], "details": {"analysis_generation_proven": True}},
                {"id": "story_and_basement_topology", "status": "PASS", "reasons": [], "details": {"story_count": 3}},
            ],
        },
        "physical_scope": {"story_count": 3, "stories": [{"name": f"S{i}"} for i in range(3)], "object_counts": {}},
        "global_behavior": {
            "drift_summary": {"evaluated_count": 6, "expected_count": 6},
            "drifts_periods_diaphragm": {"drift_rows": [{"story": "S1", "direction": "X", "ratio_0008": 0.45}]},
            "storey_theta": {"expected_count": 1, "rows": [["S1", "X", "EQX", "1", "1", "1", "0.02", "0.08"]]},
            "modal_base_shear_scaling": {"evaluated_directions": 2, "governing_gamma_e": "0.90", "beta_x": 1.0, "beta_y": 1.0, "status": "WITHIN_LIMIT"},
        },
        "columns": {
            "expected_count": 12,
            "evaluated_count": 12,
            "failed_columns": [],
            "status_counts": {"WITHIN_LIMIT": 12},
            "column_engineering": {"axial": {"exceedances": 0}},
        },
        "joints_and_scwb": {"scwb": {"below_1_0_count": 0, "total": 12}},
        "beams": {
            "beam_count": 18,
            "qualified_beam_count": 18,
            "concurrent_longitudinal_exceedances": 0,
            "concurrent_stirrup_exceedances": 0,
            "combined_web_crushing_exceedances": 0,
            "serviceability": {"expected": 18, "evaluated_deflection": 18, "evaluated_crack": 18, "deflection_exceedances": 0, "crack_exceedances": 0},
        },
        "walls_and_joints": {
            "wall_capacity_shear_status": "WITHIN_LIMIT",
            "wall_sections_summary": {"axial_limit_exceedances": 0},
        },
        "slabs_and_supports": {
            "slab_thickness_status": "MEETS_MINIMUM",
            "failed_support_count": 0,
            "held_support_count": 0,
            "slab_flexure": {"expected": 6, "evaluated": 6, "exceedance_count": 0},
            "slab_serviceability": {"expected": 6, "evaluated_deflection": 6, "evaluated_crack": 6, "deflection_exceedances": 0, "crack_exceedances": 0},
        },
    }


def _wall_sections_fixture(
    *,
    beta_v: float = 1.5,
    vd_kn: float = 500.0,
    mp_over_md: float = 1.8,
    hw_over_lw: float = 3.0,
    ve_kn: float = 1350.0,
    vr_kn: float = 2200.0,
    rho_h: float = 0.00377,
    d_factor: float = 2.5,
) -> dict:
    return {
        "piers": [
            {
                "pier": "W1",
                "reinforcement": {"vr_kn": vr_kn, "rho_web_horizontal": rho_h},
                "seismic_shear": [{"story": "+3.0", "d": d_factor}],
                "seismic_sections": [
                    {
                        "story": "+3.0",
                        "ve_upper_kn": ve_kn,
                        "capacity_shear": {
                            "beta_v": beta_v,
                            "vd_raw_kn": vd_kn,
                            "moment_ratio": mp_over_md,
                            "hw_over_lw": hw_over_lw,
                            "ve_prime": beta_v * mp_over_md * vd_kn,
                            "ve_limit": None,
                            "governing_branch": "PRIMARY_EQ_7_16",
                        },
                    }
                ],
                "gravity_rows": [{"story": "+3.0", "compression_kn": 1200.0}],
            }
        ]
    }


class Faz18SameBasisWallOracleTests(unittest.TestCase):
    def test_same_basis_solid_and_coupled_exact_match(self) -> None:
        # Solid wall: beta_v=1.5, Mp/Md=1.8, Vd=500 -> 1350 kN; 1.2*D*Vd = 1.2*2.5*500 = 1500 (not governing)
        ws_solid = _wall_sections_fixture(beta_v=1.5, vd_kn=500.0, mp_over_md=1.8, ve_kn=1350.0, vr_kn=2200.0, rho_h=0.00377, d_factor=2.5)
        res_solid = reconcile_wall_same_basis_oracle(
            ws_solid,
            shear_oracle_rows=[{
                "pier": "W1", "story": "+3.0", "vd_kn": 500.0, "beta_v": 1.5,
                "mp_over_md": 1.8, "hw_over_lw": 3.0, "ve_kn": 1350.0,
                "vr_rebar_kn": 2200.0, "rho_h": 0.00377, "coupled": False, "d_cap_factor": 1.2,
            }],
            axial_oracle_rows=[{"pier": "W1", "story": "+3.0", "axial_kn": 1200.0}],
            d_overstrength=2.5,
            coupled=False,
        )
        self.assertEqual(res_solid["schema"], SAME_BASIS_SCHEMA)
        self.assertEqual(res_solid["status"], "ORACLE_VERIFIED")
        self.assertEqual(res_solid["basis_parity"]["input_mismatch_count"], 0)
        self.assertFalse(res_solid["steel_equalization_applied"])
        self.assertTrue(res_solid["silent_pass_forbidden"])
        self.assertEqual(res_solid["gap_015_status"], "PARTIAL")
        self.assertEqual(res_solid["formal_compliance"], "NOT_PROVEN")
        self.assertEqual(res_solid["engineering_release"], "NOT_READY")
        self.assertEqual(len(res_solid["result_sha256"]), 64)
        self.assertAlmostEqual(res_solid["shear"]["beta_v_comparison"][0]["same_basis_ve_kn"], 1350.0, places=4)

        # Coupled wall where 1.4*D*Vd governs: 1.4*1.5*500 = 1050 < 1.5*1.8*500 = 1350
        ws_coupled = _wall_sections_fixture(beta_v=1.5, vd_kn=500.0, mp_over_md=1.8, ve_kn=1050.0, vr_kn=2200.0, rho_h=0.00377, d_factor=1.5)
        res_coupled = reconcile_wall_same_basis_oracle(
            ws_coupled,
            shear_oracle_rows=[{
                "pier": "W1", "story": "+3.0", "vd_kn": 500.0, "beta_v": 1.5,
                "mp_over_md": 1.8, "hw_over_lw": 3.0, "ve_kn": 1050.0,
                "vr_rebar_kn": 2200.0, "rho_h": 0.00377, "coupled": True, "d_cap_factor": 1.4,
            }],
            d_overstrength=1.5,
            coupled=True,
        )
        self.assertEqual(res_coupled["status"], "ORACLE_VERIFIED")
        self.assertEqual(res_coupled["shear"]["beta_v_comparison"][0]["same_basis_branch"], "ALTERNATIVE_D_LIMIT")
        self.assertAlmostEqual(res_coupled["shear"]["beta_v_comparison"][0]["same_basis_ve_kn"], 1050.0, places=4)

        # Stage-4 readiness recognizes ORACLE_VERIFIED without auto-releasing
        summary = _clean_summary()
        signed = sign_engineer_signoff(
            {
                "schema": SIGNOFF_SCHEMA,
                "run_id": summary["run_id"],
                "input_sha256": summary["provenance"]["input_sha256"],
                "results_sha256": summary["provenance"]["results_sha256"],
                "profile_id": "GENERIC_TBDY2018_COEFFICIENT_V1",
                "engineer_name": "Jordan Engineer",
                "license_id": "LIC-90001",
                "signed_at_utc": "2026-12-27T07:00:00Z",
                "approved_model_profile": True,
                "load_case_roles_approved": True,
                "spectral_demand_policy_accepted": True,
            },
            "faz18-secret",
            key_id="k18",
        )
        bound_solid = {
            **res_solid,
            "run_id": summary["run_id"],
            "input_sha256": summary["provenance"]["input_sha256"],
            "results_sha256": summary["provenance"]["results_sha256"],
        }
        s4 = evaluate_stage4_signoff_readiness(summary, oracle_reconciliation=bound_solid, signoff=signed, signing_secret="faz18-secret")
        self.assertEqual(s4["stage4_status"], STAGE4_SIGNED_CANDIDATE)
        self.assertEqual(s4["formal_compliance"], "NOT_PROVEN")
        self.assertEqual(s4["engineering_release"], "NOT_READY")

    def test_steel_mismatch_stays_oracle_input_mismatch_never_equalized(self) -> None:
        # 2xD12/200 (rho_h=0.00377) vs 2xD10/200 (rho_h=0.00262) on 300 mm web
        ws = _wall_sections_fixture(rho_h=0.00377, vr_kn=2200.0)
        res = reconcile_wall_same_basis_oracle(
            ws,
            shear_oracle_rows=[{
                "pier": "W1", "story": "+3.0", "vd_kn": 500.0, "beta_v": 1.5,
                "mp_over_md": 1.8, "hw_over_lw": 3.0, "ve_kn": 1350.0,
                "vr_rebar_kn": 1728.0, "rho_h": 0.00262, "coupled": False, "d_cap_factor": 1.2,
                "rebar_spec": "2xD10/200",
            }],
            d_overstrength=2.5,
            coupled=False,
        )
        self.assertEqual(res["status"], "ORACLE_INPUT_MISMATCH")
        self.assertFalse(res["steel_equalization_applied"])
        self.assertEqual(res["shear"]["steel_mismatch_count"], 1)
        self.assertEqual(res["shear"]["input_mismatch_count"], 1)
        self.assertIn("STEEL_RHO_H_OR_VR_MISMATCH", res["basis_parity"]["reason_counts"])
        self.assertEqual(res["gap_015_status"], "PARTIAL")

        summary_mm = _clean_summary()
        bound_mm = {
            **res,
            "run_id": summary_mm["run_id"],
            "input_sha256": summary_mm["provenance"]["input_sha256"],
            "results_sha256": summary_mm["provenance"]["results_sha256"],
        }
        s4 = evaluate_stage4_signoff_readiness(summary_mm, oracle_reconciliation=bound_mm)
        self.assertEqual(s4["stage4_status"], STAGE4_NOT_READY)
        self.assertIn("ORACLE_NOT_CLOSED:FAIL_ORACLE_INPUT_MISMATCH", s4["blockers"])
        self.assertEqual(s4["oracle_closure"]["input_mismatch_count"], 1)

    def test_basis_mismatches_beta_mpmd_and_d_cap_emit_input_mismatch(self) -> None:
        ws = _wall_sections_fixture(beta_v=1.5, vd_kn=500.0, mp_over_md=2.0, ve_kn=1500.0, vr_kn=2200.0, rho_h=0.00377, d_factor=2.5)
        res = reconcile_wall_same_basis_oracle(
            ws,
            shear_oracle_rows=[{
                "pier": "W1", "story": "+3.0", "vd_kn": 500.0, "beta_v": 1.0,
                "mp_over_md": 1.5, "hw_over_lw": 3.0, "ve_kn": 750.0,
                "vr_rebar_kn": 2200.0, "rho_h": 0.00377, "coupled": True, "d_cap_factor": 1.4,
            }],
            d_overstrength=2.5,
            coupled=False,
        )
        self.assertEqual(res["status"], "ORACLE_INPUT_MISMATCH")
        reasons = res["basis_parity"]["reason_counts"]
        self.assertEqual(reasons.get("BETA_V_MISMATCH"), 1)
        self.assertEqual(reasons.get("MP_OVER_MD_MISMATCH"), 1)
        self.assertEqual(reasons.get("D_CAP_FACTOR_MISMATCH"), 1)
        # Diagnostic same-basis Ve still matches oracle_ve = 1.0 * 1.5 * 500 = 750 kN without clearing mismatch
        self.assertEqual(res["shear"]["same_basis_ve_diff_stats"]["within_tol_count"], 1)
        self.assertEqual(res["shear"]["same_basis_ve_diff_stats"]["max_rel_diff"], 0.0)

    def test_xlsx_basis_parsing_and_cli_roundtrip_into_release_gate(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            shear_xlsx = root / "wall_shear.xlsx"
            # Row 3/4 sheet basis: Boşluksuz (1.2D), βv Evet (1.0)
            _write_minimal_xlsx(shear_xlsx, [
                ["TITLE"],
                ["Beton Sınıfı", "Boşluk Durumu", "Dep. Yük. Tamamı Perdelerde (βv)"],
                ["C35", "Boşluksuz", "Evet"],
                ["Kat", "Perde", "Kalınlık", "Boy", "Yükseklik", "Vd", "Mp/Md", "βv", "Hw/Lw", "Ve", "Vr (kesit)", "Kol", "Çap", "Aralık", "Vr (Vc + Vw)", "Ve/Vr (Donatı)"],
                ["+3.0", "W1", "0.30", "4.0", "12.0", "50.0", "1.8", "", "3.0", "90.0", "500.0", "2", "10", "20", "176.207", "0.511"],
            ])
            parsed = parse_etex_wall_shear_xlsx(shear_xlsx)
            self.assertEqual(len(parsed), 1)
            row = parsed[0]
            self.assertFalse(row["coupled"])
            self.assertEqual(row["d_cap_factor"], 1.2)
            self.assertEqual(row["beta_v"], 1.0)
            self.assertAlmostEqual(row["mp_over_md"], 1.8, places=6)
            self.assertAlmostEqual(row["hw_over_lw"], 3.0, places=6)
            self.assertEqual(row["rebar_spec"], "2xD10/200")
            self.assertAlmostEqual(row["rho_h"], 0.0026179938, places=6)

            # Mismatched CLI run (YENI has beta_v=1.5 & rho_h=0.00377 vs Excel beta_v=1.0 & 2xD10/200) -> exit 3
            ws_mismatch = _wall_sections_fixture(beta_v=1.5, vd_kn=50.0 * TONF_TO_KN, mp_over_md=1.8, ve_kn=135.0 * TONF_TO_KN, vr_kn=2200.0, rho_h=0.00377)
            ws_mm_path = root / "ws_mm.json"
            ws_mm_path.write_text(json.dumps(ws_mismatch), encoding="utf-8")
            oracle_mm_path = root / "oracle_mm.json"
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc_mm = cli.main([
                    "reconcile-wall-oracle",
                    "--wall-sections-json", str(ws_mm_path),
                    "--shear-xlsx", str(shear_xlsx),
                    "--solid",
                    "--out-json", str(oracle_mm_path),
                ])
            self.assertEqual(rc_mm, 3)
            oracle_mm = json.loads(oracle_mm_path.read_text(encoding="utf-8"))
            self.assertEqual(oracle_mm["status"], "ORACLE_INPUT_MISMATCH")

            # Pipe into evaluate-release-gate -> fail-closed exit 3
            sum_path = root / "summary.json"
            summary = _clean_summary()
            oracle_mm.update({
                "run_id": summary["run_id"],
                "input_sha256": summary["provenance"]["input_sha256"],
                "results_sha256": summary["provenance"]["results_sha256"],
            })
            oracle_mm_path.write_text(json.dumps(oracle_mm), encoding="utf-8")
            sum_path.write_text(json.dumps(summary), encoding="utf-8")
            gate_buf = io.StringIO()
            with redirect_stdout(gate_buf):
                rc_gate = cli.main([
                    "evaluate-release-gate",
                    "--summary-json", str(sum_path),
                    "--oracle-json", str(oracle_mm_path),
                ])
            self.assertEqual(rc_gate, 3)
            gate_out = json.loads(gate_buf.getvalue())
            self.assertIn("ORACLE_NOT_CLOSED:FAIL_ORACLE_INPUT_MISMATCH", gate_out["blockers"])

            # Verified same-basis CLI run -> exit 0, and signed release gate -> exit 0 (still NOT_PROVEN/NOT_READY)
            ws_ok = _wall_sections_fixture(beta_v=1.0, vd_kn=50.0 * TONF_TO_KN, mp_over_md=1.8, ve_kn=90.0 * TONF_TO_KN, vr_kn=176.207 * TONF_TO_KN, rho_h=0.0026179938)
            ws_ok_path = root / "ws_ok.json"
            ws_ok_path.write_text(json.dumps(ws_ok), encoding="utf-8")
            oracle_ok_path = root / "oracle_ok.json"
            with redirect_stdout(io.StringIO()):
                rc_ok = cli.main([
                    "reconcile-wall-oracle",
                    "--wall-sections-json", str(ws_ok_path),
                    "--shear-xlsx", str(shear_xlsx),
                    "--solid",
                    "--out-json", str(oracle_ok_path),
                ])
            self.assertEqual(rc_ok, 0)
            oracle_ok = json.loads(oracle_ok_path.read_text(encoding="utf-8"))
            oracle_ok.update({
                "run_id": summary["run_id"],
                "input_sha256": summary["provenance"]["input_sha256"],
                "results_sha256": summary["provenance"]["results_sha256"],
            })
            oracle_ok_path.write_text(json.dumps(oracle_ok), encoding="utf-8")
            signed_path = root / "signed.json"
            signed = sign_engineer_signoff(
                {
                    "schema": SIGNOFF_SCHEMA,
                    "run_id": summary["run_id"],
                    "input_sha256": summary["provenance"]["input_sha256"],
                    "results_sha256": summary["provenance"]["results_sha256"],
                    "profile_id": "GENERIC_TBDY2018_COEFFICIENT_V1",
                    "engineer_name": "Jordan Engineer",
                    "license_id": "LIC-90001",
                    "signed_at_utc": "2026-12-27T07:00:00Z",
                    "approved_model_profile": True,
                    "load_case_roles_approved": True,
                    "spectral_demand_policy_accepted": True,
                },
                "cli-secret-18",
                key_id="k18",
            )
            signed_path.write_text(json.dumps(signed), encoding="utf-8")
            with patch.dict(os.environ, {"YENI_SIGNOFF_SECRET": "cli-secret-18"}):
                g_ok_buf = io.StringIO()
                with redirect_stdout(g_ok_buf):
                    rc_g_ok = cli.main([
                        "evaluate-release-gate",
                        "--summary-json", str(sum_path),
                        "--signoff", str(signed_path),
                        "--oracle-json", str(oracle_ok_path),
                        "--secret-env", "YENI_SIGNOFF_SECRET",
                    ])
            self.assertEqual(rc_g_ok, 0)
            g_ok = json.loads(g_ok_buf.getvalue())
            self.assertEqual(g_ok["stage4_status"], STAGE4_SIGNED_CANDIDATE)
            self.assertEqual(g_ok["formal_compliance"], "NOT_PROVEN")
            self.assertEqual(g_ok["engineering_release"], "NOT_READY")

    def test_cli_oracle_json_list_and_rows_wrapper_and_fail_closed(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            ws_doc = _wall_sections_fixture(
                beta_v=1.5, vd_kn=500.0, mp_over_md=1.8, ve_kn=1350.0,
                vr_kn=2200.0, rho_h=0.00377, d_factor=2.5,
            )
            ws_path = root / "ws.json"
            ws_path.write_text(json.dumps(ws_doc), encoding="utf-8")
            shear_row = {
                "pier": "W1", "story": "+3.0", "vd_kn": 500.0, "beta_v": 1.5,
                "mp_over_md": 1.8, "hw_over_lw": 3.0, "ve_kn": 1350.0,
                "vr_rebar_kn": 2200.0, "rho_h": 0.00377, "coupled": False, "d_cap_factor": 1.2,
            }
            axial_row = {"pier": "W1", "story": "+3.0", "axial_kn": 1200.0}

            # Top-level JSON lists -> exit 0, ORACLE_VERIFIED
            shear_list_path = root / "shear_list.json"
            axial_list_path = root / "axial_list.json"
            out_list_path = root / "oracle_list.json"
            shear_list_path.write_text(json.dumps([shear_row]), encoding="utf-8")
            axial_list_path.write_text(json.dumps([axial_row]), encoding="utf-8")
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli.main([
                    "reconcile-wall-oracle",
                    "--wall-sections-json", str(ws_path),
                    "--shear-json", str(shear_list_path),
                    "--axial-json", str(axial_list_path),
                    "--d-overstrength", "2.5",
                    "--solid",
                    "--out-json", str(out_list_path),
                ])
            self.assertEqual(rc, 0)
            payload = json.loads(out_list_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["status"], "ORACLE_VERIFIED")
            self.assertEqual(payload["formal_compliance"], "NOT_PROVEN")
            self.assertEqual(payload["engineering_release"], "NOT_READY")

            # Object wrapper {"rows": [...]} -> exit 0, ORACLE_VERIFIED
            shear_wrapped_path = root / "shear_wrapped.json"
            axial_wrapped_path = root / "axial_wrapped.json"
            out_wrapped_path = root / "oracle_wrapped.json"
            shear_wrapped_path.write_text(json.dumps({"rows": [shear_row]}), encoding="utf-8")
            axial_wrapped_path.write_text(json.dumps({"rows": [axial_row]}), encoding="utf-8")
            with redirect_stdout(io.StringIO()):
                rc_wrap = cli.main([
                    "reconcile-wall-oracle",
                    "--wall-sections-json", str(ws_path),
                    "--shear-json", str(shear_wrapped_path),
                    "--axial-json", str(axial_wrapped_path),
                    "--d-overstrength", "2.5",
                    "--solid",
                    "--out-json", str(out_wrapped_path),
                ])
            self.assertEqual(rc_wrap, 0)
            self.assertEqual(json.loads(out_wrapped_path.read_text(encoding="utf-8"))["status"], "ORACLE_VERIFIED")

            # Negative cases: non-list object, non-dict elements, malformed JSON -> exit 2
            bad_shear_obj = root / "bad_shear_obj.json"
            bad_shear_obj.write_text(json.dumps({"pier": "W1"}), encoding="utf-8")
            bad_axial_obj = root / "bad_axial_obj.json"
            bad_axial_obj.write_text(json.dumps({"pier": "W1"}), encoding="utf-8")
            bad_shear_elem = root / "bad_shear_elem.json"
            bad_shear_elem.write_text(json.dumps(["not-a-dict"]), encoding="utf-8")
            bad_axial_elem = root / "bad_axial_elem.json"
            bad_axial_elem.write_text(json.dumps({"rows": [123]}), encoding="utf-8")
            bad_json = root / "bad_json.json"
            bad_json.write_text("{broken", encoding="utf-8")

            cases = (
                ("--shear-json", bad_shear_obj, "--axial-json", axial_list_path, "SHEAR_JSON_MUST_BE_LIST"),
                ("--shear-json", shear_list_path, "--axial-json", bad_axial_obj, "AXIAL_JSON_MUST_BE_LIST"),
                ("--shear-json", bad_shear_elem, "--axial-json", axial_list_path, "SHEAR_JSON_MUST_BE_LIST"),
                ("--shear-json", shear_list_path, "--axial-json", bad_axial_elem, "AXIAL_JSON_MUST_BE_LIST"),
                ("--shear-json", bad_json, "--axial-json", axial_list_path, "Could not read oracle JSON"),
            )
            for s_flag, s_path, a_flag, a_path, expected_reason in cases:
                err_buf = io.StringIO()
                with redirect_stdout(err_buf):
                    rc_bad = cli.main([
                        "reconcile-wall-oracle",
                        "--wall-sections-json", str(ws_path),
                        s_flag, str(s_path),
                        a_flag, str(a_path),
                        "--d-overstrength", "2.5",
                        "--solid",
                    ])
                self.assertEqual(rc_bad, 2)
                err = json.loads(err_buf.getvalue())
                self.assertEqual(err["status"], "REJECTED")
                self.assertIn(expected_reason, err["reason"])

    def test_cli_reconcile_attaches_sealed_run_provenance_and_binds_stage4(self) -> None:
        from tbdy_next.canonical import digest as _digest

        summary = _clean_summary()
        run_id = summary["run_id"]
        input_sha = summary["provenance"]["input_sha256"]
        results_sha = summary["provenance"]["results_sha256"]
        ws_doc = _wall_sections_fixture(
            beta_v=1.5, vd_kn=500.0, mp_over_md=1.8, ve_kn=1350.0,
            vr_kn=2200.0, rho_h=0.00377, d_factor=2.5,
        )
        shear_row = {
            "pier": "W1", "story": "+3.0", "vd_kn": 500.0, "beta_v": 1.5,
            "mp_over_md": 1.8, "hw_over_lw": 3.0, "ve_kn": 1350.0,
            "vr_rebar_kn": 2200.0, "rho_h": 0.00377, "coupled": False, "d_cap_factor": 1.2,
        }
        axial_row = {"pier": "W1", "story": "+3.0", "axial_kn": 1200.0}
        sealed_report = {
            "run_id": run_id,
            "source_provenance": {"input_sha256": input_sha},
            "source_snapshot": {"results_sha256": results_sha},
            "design_stage_provenance": {"snapshot_results_sha256": results_sha},
            "engine_results": {"wall_sections": ws_doc},
        }
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            shear_path = root / "shear.json"
            axial_path = root / "axial.json"
            out_run_oracle = root / "oracle_run.json"
            out_bare_oracle = root / "oracle_bare.json"
            ws_bare_path = root / "ws_bare.json"
            out_rep_oracle = root / "oracle_rep.json"
            rep_path = root / "report.json"
            shear_path.write_text(json.dumps([shear_row]), encoding="utf-8")
            axial_path.write_text(json.dumps([axial_row]), encoding="utf-8")
            ws_bare_path.write_text(json.dumps(ws_doc), encoding="utf-8")
            rep_path.write_text(json.dumps({
                "run_id": run_id,
                "provenance": {"input_sha256": input_sha, "results_sha256": results_sha},
                "building_design": {"wall_sections": ws_doc},
            }), encoding="utf-8")

            # 1) --run-id path attaches run_id/input_sha256/results_sha256 and recomputes result_sha256
            with patch("tbdy_next.reporting.build_complete_report", return_value=sealed_report):
                with redirect_stdout(io.StringIO()):
                    rc = cli.main([
                        "reconcile-wall-oracle",
                        "--run-id", run_id,
                        "--out", str(root),
                        "--shear-json", str(shear_path),
                        "--axial-json", str(axial_path),
                        "--d-overstrength", "2.5",
                        "--solid",
                        "--out-json", str(out_run_oracle),
                    ])
            self.assertEqual(rc, 0)
            oracle_run = json.loads(out_run_oracle.read_text(encoding="utf-8"))
            self.assertEqual(oracle_run["run_id"], run_id)
            self.assertEqual(oracle_run["input_sha256"], input_sha)
            self.assertEqual(oracle_run["results_sha256"], results_sha)
            unsigned = {k: v for k, v in oracle_run.items() if k != "result_sha256"}
            self.assertEqual(oracle_run["result_sha256"], _digest(unsigned))

            # Without signoff: oracle closure is closed/ORACLE_VERIFIED, stage4 still NOT_READY
            s4_unsigned = evaluate_stage4_signoff_readiness(summary, oracle_reconciliation=oracle_run)
            self.assertTrue(s4_unsigned["oracle_closure"]["closed"])
            self.assertEqual(s4_unsigned["oracle_closure"]["status"], "ORACLE_VERIFIED")
            self.assertEqual(s4_unsigned["stage4_status"], STAGE4_NOT_READY)
            self.assertIn("SIGNOFF_INVALID_OR_MISSING", s4_unsigned["blockers"])

            # With mismatched results_sha256: fails closed
            oracle_bad = {**oracle_run, "results_sha256": "f" * 64}
            s4_bad = evaluate_stage4_signoff_readiness(summary, oracle_reconciliation=oracle_bad)
            self.assertFalse(s4_bad["oracle_closure"]["closed"])
            self.assertEqual(s4_bad["oracle_closure"]["status"], "FAIL_ORACLE_RUN_BINDING_MISMATCH")
            self.assertEqual(s4_bad["stage4_status"], STAGE4_NOT_READY)

            # With valid detached signoff: STAGE4_SIGNED_CANDIDATE (still NOT_PROVEN/NOT_READY)
            signed = sign_engineer_signoff(
                {
                    "schema": SIGNOFF_SCHEMA,
                    "run_id": run_id,
                    "input_sha256": input_sha,
                    "results_sha256": results_sha,
                    "profile_id": "GENERIC_TBDY2018_COEFFICIENT_V1",
                    "engineer_name": "Jordan Engineer",
                    "license_id": "LIC-90001",
                    "signed_at_utc": "2026-12-29T07:30:00Z",
                    "approved_model_profile": True,
                    "load_case_roles_approved": True,
                    "spectral_demand_policy_accepted": True,
                },
                "faz18-binding-secret",
                key_id="k18b",
            )
            s4_signed = evaluate_stage4_signoff_readiness(
                summary,
                oracle_reconciliation=oracle_run,
                signoff=signed,
                signing_secret="faz18-binding-secret",
            )
            self.assertEqual(s4_signed["stage4_status"], STAGE4_SIGNED_CANDIDATE)
            self.assertEqual(s4_signed["formal_compliance"], "NOT_PROVEN")
            self.assertEqual(s4_signed["engineering_release"], "NOT_READY")

            # 2) --wall-sections-json full report with provenance attaches binding
            with redirect_stdout(io.StringIO()):
                rc_rep = cli.main([
                    "reconcile-wall-oracle",
                    "--wall-sections-json", str(rep_path),
                    "--shear-json", str(shear_path),
                    "--axial-json", str(axial_path),
                    "--d-overstrength", "2.5",
                    "--solid",
                    "--out-json", str(out_rep_oracle),
                ])
            self.assertEqual(rc_rep, 0)
            oracle_rep = json.loads(out_rep_oracle.read_text(encoding="utf-8"))
            self.assertEqual(oracle_rep["run_id"], run_id)
            self.assertEqual(oracle_rep["input_sha256"], input_sha)
            self.assertEqual(oracle_rep["results_sha256"], results_sha)
            unsigned_rep = {k: v for k, v in oracle_rep.items() if k != "result_sha256"}
            self.assertEqual(oracle_rep["result_sha256"], _digest(unsigned_rep))

            # 3) --wall-sections-json bare wall_sections never fabricates provenance
            with redirect_stdout(io.StringIO()):
                rc_bare = cli.main([
                    "reconcile-wall-oracle",
                    "--wall-sections-json", str(ws_bare_path),
                    "--shear-json", str(shear_path),
                    "--axial-json", str(axial_path),
                    "--d-overstrength", "2.5",
                    "--solid",
                    "--out-json", str(out_bare_oracle),
                ])
            self.assertEqual(rc_bare, 0)
            oracle_bare = json.loads(out_bare_oracle.read_text(encoding="utf-8"))
            self.assertNotIn("run_id", oracle_bare)
            self.assertNotIn("input_sha256", oracle_bare)
            self.assertNotIn("results_sha256", oracle_bare)
            unsigned_bare = {k: v for k, v in oracle_bare.items() if k != "result_sha256"}
            self.assertEqual(oracle_bare["result_sha256"], _digest(unsigned_bare))

    def test_faz18_files_outside_g2_fingerprint_list(self) -> None:
        src = inspect.getsource(g2_contract.frame_implementation_sha256)
        for rel in ("engineering/wall_oracle_reconciliation.py", "engineering/release_gate.py", "cli.py"):
            self.assertNotIn(rel, src)


if __name__ == "__main__":
    unittest.main()
