"""Faz 14A: zero-literal Stage-4 synthetic oracles, V33 equilibrium, and detached HMAC sign-off."""
from __future__ import annotations

import inspect
import math
import unittest

from tbdy_next.column_engine.csi_geometry import LocalSectionDims
from tbdy_next.column_engine.section_capacity import Bar, Material, Section
from tbdy_next.engineering import g2_contract
from tbdy_next.engineering.analysis_setup import audit_seismic_100_30_combinations
from tbdy_next.engineering.column_gates import assess_section_with_core_protections
from tbdy_next.engineering.coupling_beam_design import size_coupling_beam_diagonal_rebar
from tbdy_next.engineering.mat_foundation_eval import evaluate_mat_flexure_wood_armer
from tbdy_next.engineering.raft_joint_transfer import check_v33_column_joint_reaction_equilibrium
from tbdy_next.engineering.release_gate import (
    DECISION_NOT_READY,
    DECISION_SIGNED_CANDIDATE,
    SIGNOFF_SCHEMA,
    evaluate_release_gate,
    sign_engineer_signoff,
    verify_detached_signoff_signature,
)
from tbdy_next.engineering.slab_flexure import wood_armer_moments
from tbdy_next.engineering.story_pdelta import directional_beta_references
from tbdy_next.engineering.wall_oracle_reconciliation import reconcile_wall_sections_with_oracle


class _PassSolver:
    def assess(self, _n: float, _m2: float, _m3: float) -> dict:
        return {"status": "WITHIN_SCENARIO_SURFACE", "reason": None, "utilization": 0.42}


def _clean_summary() -> dict:
    return {
        "run_id": "RUN-14000000000000000000000000000001",
        "model": "SyntheticFrame.EDB",
        "provenance": {"input_sha256": "1" * 64, "results_sha256": "2" * 64},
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
            "drifts_periods_diaphragm": {
                "drift_rows": [{"story": "S1", "direction": "X", "ratio_0008": 0.50}],
            },
            "storey_theta": {
                "expected_count": 1,
                "rows": [["S1", "X", "EQX", "1", "1", "1", "0.02", "0.08"]],
            },
            "modal_base_shear_scaling": {
                "evaluated_directions": 2,
                "governing_gamma_e": "0.90",
                "beta_x": 1.0,
                "beta_y": 1.0,
                "status": "WITHIN_LIMIT",
            },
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
            "serviceability": {
                "expected": 18,
                "evaluated_deflection": 18,
                "evaluated_crack": 18,
                "deflection_exceedances": 0,
                "crack_exceedances": 0,
            },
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
            "slab_serviceability": {
                "expected": 6,
                "evaluated_deflection": 6,
                "evaluated_crack": 6,
                "deflection_exceedances": 0,
                "crack_exceedances": 0,
            },
        },
    }


def _signoff_payload(summary: dict) -> dict:
    return {
        "schema": SIGNOFF_SCHEMA,
        "run_id": summary["run_id"],
        "input_sha256": summary["provenance"]["input_sha256"],
        "results_sha256": summary["provenance"]["results_sha256"],
        "profile_id": "GENERIC_TBDY2018_COEFFICIENT_V1",
        "engineer_name": "Jane Doe",
        "license_id": "LIC-10001",
        "signed_at_utc": "2026-12-26T20:00:00Z",
        "approved_model_profile": True,
        "load_case_roles_approved": True,
        "spectral_demand_policy_accepted": True,
    }


class TestFaz14AStage4SyntheticOracles(unittest.TestCase):
    def test_oracle_1_column_axial_caps_and_emin(self) -> None:
        # 500x500 mm, C30 (fck=30, fcd=20), S420 (fyd=420/1.15)
        # Seismic cap = 0.40 * 30 * 250000 / 1000 = 3000 kN
        # Gravity cap = 0.90 * 20 * 250000 / 1000 = 4500 kN
        # e_min = 15 + 0.03 * 500 = 30 mm -> M_min(N=2000) = 60 kN.m
        mat = Material(fck=30.0, fcd=20.0, fyd=420.0 / 1.15)
        a_bar = math.pi * (20.0 ** 2) / 4.0
        bars = tuple(Bar(x, y, a_bar) for x in (-190.0, 190.0) for y in (-190.0, 190.0))
        sec = Section(t2=500.0, t3=500.0, bars=bars, material=mat)
        dims = LocalSectionDims(500.0, 500.0)

        r_ok = assess_section_with_core_protections(
            sec, nd_kn=2000.0, m2_knm=10.0, m3_knm=5.0, dims=dims,
            is_seismic_combo=True, capacity_solver=_PassSolver(),
        )
        self.assertEqual(r_ok["status"], "WITHIN_SCENARIO_SURFACE")
        self.assertAlmostEqual(r_ok["minimum_eccentricity_mm"][0], 30.0, places=4)
        self.assertAlmostEqual(r_ok["minimum_eccentricity_mm"][1], 30.0, places=4)
        self.assertAlmostEqual(r_ok["m2_design_knm"], 60.0, places=4)
        self.assertAlmostEqual(r_ok["m3_design_knm"], 60.0, places=4)

        r_seis = assess_section_with_core_protections(
            sec, nd_kn=3100.0, m2_knm=80.0, m3_knm=80.0, dims=dims,
            is_seismic_combo=True, capacity_solver=_PassSolver(),
        )
        self.assertEqual(r_seis["status"], "AXIAL_CAP_EXCEEDED")

        r_grav_ok = assess_section_with_core_protections(
            sec, nd_kn=3100.0, m2_knm=80.0, m3_knm=80.0, dims=dims,
            is_seismic_combo=False, capacity_solver=_PassSolver(),
        )
        self.assertEqual(r_grav_ok["status"], "WITHIN_SCENARIO_SURFACE")

        r_grav_fail = assess_section_with_core_protections(
            sec, nd_kn=4600.0, m2_knm=80.0, m3_knm=80.0, dims=dims,
            is_seismic_combo=False, capacity_solver=_PassSolver(),
        )
        self.assertEqual(r_grav_fail["status"], "AXIAL_CAP_EXCEEDED")

    def test_oracle_2_coupling_beam_diagonal_asd_units(self) -> None:
        ve_kn = 850.0
        ln_mm = 1100.0
        h_mm = 750.0
        bw_mm = 350.0
        cover_mm = 40.0
        fyd_mpa = 420.0 / 1.15
        gamma = math.atan2(h_mm - 2.0 * cover_mm, ln_mm)
        asd_expected = (ve_kn * 1000.0) / (2.0 * fyd_mpa * math.sin(gamma))

        res = size_coupling_beam_diagonal_rebar(
            ve_kn=ve_kn, ln_mm=ln_mm, h_mm=h_mm, bw_mm=bw_mm, fyd_mpa=fyd_mpa, cover_mm=cover_mm
        )
        self.assertEqual(res["status"], "DIAGONAL_SIZING_CALCULATED_NOT_PROVEN")
        self.assertLessEqual(abs(res["required_asd_per_bundle_mm2"] - asd_expected), 1.0)
        self.assertGreaterEqual(res["provided_asd_per_bundle_mm2"], asd_expected)

        bad = size_coupling_beam_diagonal_rebar(
            ve_kn=ve_kn, ln_mm=0.0, h_mm=h_mm, bw_mm=bw_mm, fyd_mpa=fyd_mpa, cover_mm=cover_mm
        )
        self.assertEqual(bad["status"], "HOLD_INVALID_DIAGONAL_GEOMETRY")

    def test_oracle_3_wood_armer_two_face_and_min_floor(self) -> None:
        # Pure twisting case: M11=0, M22=0, M12=40 -> both faces require 40 kNm/m
        wa = wood_armer_moments(0.0, 0.0, 40.0)
        self.assertAlmostEqual(wa["mx_bot_knm_m"], 40.0, places=6)
        self.assertAlmostEqual(wa["my_bot_knm_m"], 40.0, places=6)
        self.assertAlmostEqual(wa["mx_top_knm_m"], 40.0, places=6)
        self.assertAlmostEqual(wa["my_top_knm_m"], 40.0, places=6)

        # TS 500 §11.4.5 floor: h=500 mm -> 0.001 * 1000 * 500 = 500 mm2/m per face
        mat_res = evaluate_mat_flexure_wood_armer(
            {"P1": {"m11": 5.0, "m22": 5.0, "m12": 0.0}},
            mat_info={"P1": {"label": "M1", "thickness_m": 0.50, "material": "C30", "sect_prop": "M50"}},
            fck_by_mat={"C30": 30.0},
            gamma_c=1.50,
            rebar_policy={"cover_mm": 50.0, "phi_mm": 14.0, "spacing_mm": 150.0},
        )
        self.assertEqual(mat_res["status"], "WITHIN_LIMIT")
        self.assertAlmostEqual(mat_res["rows"][0]["as_min_per_face_mm2_m"], 500.0, places=6)
        self.assertAlmostEqual(mat_res["rows"][0]["max_req_mm2_m"], 500.0, places=6)

    def test_oracle_4_wall_steel_mismatch_and_dual_beta_v(self) -> None:
        ws = {
            "piers": [{
                "pier": "PW1",
                "reinforcement": {"vr_kn": 2000.0, "rho_web_horizontal": 0.0038},
                "seismic_sections": [{
                    "story": "+3.0",
                    "ve_upper_kn": 1500.0,
                    "capacity_shear": {"beta_v": 1.5, "vd_raw_kn": 400.0, "ve_prime": 1500.0},
                }],
                "gravity_rows": [{"story": "+3.0", "compression_kn": 1000.0}],
            }]
        }
        # Matching steel and Ve -> dual beta_v sensitivity = 1000.0 kN
        ok = reconcile_wall_sections_with_oracle(
            ws,
            shear_oracle_rows=[{"pier": "PW1", "story": "+3.0", "ve_kn": 1500.0, "vd_kn": 400.0, "vr_rebar_kn": 2000.0, "rho_h": 0.0038, "beta_v": 1.5}],
        )
        self.assertEqual(ok["status"], "SATISFIED_ORACLE_VERIFIED")
        self.assertAlmostEqual(ok["shear"]["beta_v_comparison"][0]["yeni_ve_beta_1_0_sensitivity_kn"], 1000.0, places=4)

        # Mismatched rho_h (Ø12/200 vs Ø10/200 analogue) -> ORACLE_STEEL_MISMATCH
        mismatch = reconcile_wall_sections_with_oracle(
            ws,
            shear_oracle_rows=[{"pier": "PW1", "story": "+3.0", "ve_kn": 1500.0, "vd_kn": 400.0, "vr_rebar_kn": 1640.0, "rho_h": 0.0026, "beta_v": 1.5}],
        )
        self.assertEqual(mismatch["status"], "ORACLE_STEEL_MISMATCH")
        self.assertEqual(mismatch["shear"]["steel_mismatch_count"], 1)

    def test_oracle_5_second_order_theta_2x_limit_gives_beta_1_12(self) -> None:
        screening = {
            "direction_results": {
                "X": {"theta_max_candidate": "0.16", "theta_limit_reference": "0.08"},
                "Y": {"theta_max_candidate": "0.08", "theta_limit_reference": "0.08"},
            }
        }
        betas = directional_beta_references(screening)
        self.assertAlmostEqual(float(betas["X"]), 1.12, places=9)
        self.assertAlmostEqual(float(betas["Y"]), 1.00, places=9)

    def test_oracle_6_strict_100_30_red_team(self) -> None:
        good_rows = []
        for idx, (sx, sy) in enumerate(((1.0, 0.3), (1.0, -0.3), (-1.0, 0.3), (-1.0, -0.3)), 1):
            good_rows.append({"Name": f"EQX_{idx}", "Type": "Linear Add", "LoadName": "EX", "SF": str(sx)})
            good_rows.append({"Name": f"EQX_{idx}", "Type": "Linear Add", "LoadName": "EY", "SF": str(sy)})
            good_rows.append({"Name": f"EQY_{idx}", "Type": "Linear Add", "LoadName": "EY", "SF": str(sx)})
            good_rows.append({"Name": f"EQY_{idx}", "Type": "Linear Add", "LoadName": "EX", "SF": str(sy)})
        good = audit_seismic_100_30_combinations(
            good_rows,
            spectrum_x="EX",
            spectrum_y="EY",
            require_unit_or_d_major=True,
            require_four_signs=True,
        )
        self.assertEqual(good["status"], "EXACT_100_30_VERIFIED")

        bad = audit_seismic_100_30_combinations(
            [
                {"Name": "EQ_BAD", "Type": "Linear Add", "LoadName": "EX", "SF": "1.0"},
                {"Name": "EQ_BAD", "Type": "Linear Add", "LoadName": "EY", "SF": "0.5"},
            ],
            spectrum_x="EX",
            spectrum_y="EY",
            require_unit_or_d_major=True,
            require_four_signs=True,
        )
        self.assertNotEqual(bad["status"], "EXACT_100_30_VERIFIED")

    def test_oracle_7_v33_column_joint_reaction_equilibrium(self) -> None:
        cols = [
            {"column_id": "C1", "node": "N1", "case": "CASE_A", "n_compression_kn": 1000.0},
            {"column_id": "C2", "node": "N2", "case": "CASE_A", "n_compression_kn": 500.0},
        ]
        ok = check_v33_column_joint_reaction_equilibrium(cols, {("N1", "CASE_A"): 1002.0, ("N2", "CASE_A"): 499.5})
        self.assertEqual(ok["status"], "EQUILIBRIUM_VERIFIED")
        self.assertEqual(ok["verified"], 2)

        missing = check_v33_column_joint_reaction_equilibrium(cols, {("N1", "CASE_A"): 1000.0})
        self.assertEqual(missing["status"], "HOLD_MISSING_DIRECT_JOINTREACT")
        self.assertEqual(missing["held"], 1)

        bad = check_v33_column_joint_reaction_equilibrium(cols, {("N1", "CASE_A"): 1000.0, ("N2", "CASE_A"): 620.0})
        self.assertEqual(bad["status"], "DISCREPANCY_DETECTED")
        self.assertEqual(bad["discrepancy_count"], 1)

    def test_oracle_8_f07_detached_hmac_signoff_and_g2_guard(self) -> None:
        summary = _clean_summary()
        raw = _signoff_payload(summary)
        secret = "unit-test-signing-key-2026"
        signed = sign_engineer_signoff(raw, secret, key_id="eng-k1")

        # Valid signature passes
        gate_ok = evaluate_release_gate(summary, signoff=signed, signing_secret=secret)
        self.assertEqual(gate_ok["decision"], DECISION_SIGNED_CANDIDATE)
        self.assertTrue(gate_ok["signoff"]["detached_signature_verified"])
        self.assertEqual(gate_ok["signoff"]["signature_key_id"], "eng-k1")

        # Wrong key rejected
        gate_wrong = evaluate_release_gate(summary, signoff=signed, signing_secret="wrong-key")
        self.assertEqual(gate_wrong["decision"], DECISION_NOT_READY)
        self.assertIn("DETACHED_SIGNATURE_INVALID", gate_wrong["signoff"]["reasons"])

        # Tampered payload rejected
        tampered = {**signed, "engineer_name": "Mallory"}
        self.assertEqual(verify_detached_signoff_signature(tampered, secret)["reason"], "DETACHED_SIGNATURE_PAYLOAD_MISMATCH")

        # Missing signature rejected when signing_secret is enforced
        gate_unsigned = evaluate_release_gate(summary, signoff=raw, signing_secret=secret)
        self.assertEqual(gate_unsigned["decision"], DECISION_NOT_READY)
        self.assertIn("DETACHED_SIGNATURE_REQUIRED", gate_unsigned["signoff"]["reasons"])

        # G2 boundary invariant
        src = inspect.getsource(g2_contract.frame_implementation_sha256)
        for rel in (
            "engineering/wall_oracle_reconciliation.py",
            "engineering/raft_joint_transfer.py",
            "engineering/release_gate.py",
        ):
            self.assertNotIn(rel, src)


if __name__ == "__main__":
    unittest.main()
