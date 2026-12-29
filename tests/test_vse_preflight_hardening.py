"""VS-E tests: TBDY 2018 Table 4.2 basement wall, self-mass double count, gamma_E, two-stage modal, +/-5% separation, and P-Delta/beta_II."""
from __future__ import annotations

import inspect
import unittest

from tbdy_next.engineering import g2_contract
from tbdy_next.engineering.model_audit_gate import (
    _check_generic_mass_source,
    _check_generic_spectrum,
    _check_lock_units_generation,
    _check_modal_mass_participation,
    audit_tbdy_model_by_coefficients,
    evaluate_gamma_e_requirement,
)
from tbdy_next.engineering.preflight_diagnostics import build_diagnostic_panel
from tbdy_next.preflight_capture import _parse_mass_source


def _base_coeff_snap(**extra_pre):
    sds = 0.80
    curve = [[0.0, 0.32], [0.1, 0.80], [0.5, 0.80], [1.0, 0.40]]
    pre = {
        "dead_patterns": ["DL"],
        "live_patterns": ["LL"],
        "vertical_seismic_case": "EZ",
        "sds": sds,
        "modal_participation": {"ux_cumulative": 0.97, "uy_cumulative": 0.96},
        "area_property_modifiers": [
            {"name": "SW", "role": "wall", "f11": 0.5, "f22": 0.5, "f12": 0.5, "m11": 0.25, "m22": 0.25, "m12": 0.25},
            {"name": "BW", "role": "basement_wall", "f11": 0.8, "f22": 0.8, "f12": 0.5, "m11": 0.5, "m22": 0.5, "m12": 0.5},
            {"name": "SL", "role": "slab", "f11": 0.25, "f22": 0.25, "f12": 0.25, "m11": 0.25, "m22": 0.25, "m12": 0.25},
        ],
        "area_assignment_modifier_overrides": [],
        "area_assignment_modifier_table_status": "EMPTY_TABLE",
        "spectrum_definitions": {
            "SX": {"axis": "U1", "function": "F1", "sf": 1.0, "eccen_ratio": 0.05, "curve_points": curve},
            "SY": {"axis": "U2", "function": "F1", "sf": 1.0, "eccen_ratio": 0.05, "curve_points": curve},
        },
        "base_shear_scaling": {"beta_x": 1.0, "beta_y": 1.0},
        "mass_source": {"dead_factor": 1.0, "live_factor": 0.3, "weight_includes_live": False},
        "stories": [
            {"name": "S1", "height_m": 3.0, "is_base": False},
            {"name": "BASE", "height_m": 0.0, "is_base": True},
        ],
    }
    pre.update(extra_pre)
    return {
        "capture_metadata": {"units": 6, "model_locked": True, "analysis_generation_proven": True},
        "geometry_capture": {
            "tables": {
                "SECTION_SUMMARY": {
                    "rows": [
                        {"Name": "COL_50x50", "DesignType": "Column", "I2Mod": "0.7", "I3Mod": "0.7", "AMod": "1", "JMod": "1"},
                        {"Name": "BM_30x60", "DesignType": "Beam", "I2Mod": "0.35", "I3Mod": "0.35", "AMod": "1", "JMod": "1"},
                    ]
                },
                "RECTANGULAR_SECTIONS": {"rows": []},
                "SECTION_ASSIGNMENTS": {
                    "rows": [
                        {"UniqueName": "1", "SectProp": "COL_50x50"},
                        {"UniqueName": "2", "SectProp": "BM_30x60"},
                    ]
                },
                "COLUMN_CONNECTIVITY": {"rows": [{"UniqueName": "1"}]},
                "BEAM_CONNECTIVITY": {"rows": [{"UniqueName": "2"}]},
            }
        },
        "preflight_inputs": pre,
    }


class VsePreflightHardeningTests(unittest.TestCase):
    def test_basement_wall_table_4_2_and_override_double_multiplication(self) -> None:
        # Exact Table 4.2 Bodrum Perdesi passes directly
        res = audit_tbdy_model_by_coefficients(_base_coeff_snap(), occupancy_class="office")
        mc = next(c for c in res["checks"] if c["id"] == "cracked_section_modifiers")
        self.assertEqual(mc["status"], "PASS")
        self.assertEqual(mc["details"]["basement_wall_modifier_basis"], "TBDY_TABLE_4_2_BASEMENT_WALL")

        # Wrong in-plane shear f12=0.80 fails
        bad_f12 = [
            {"name": "BW", "role": "basement_wall", "f11": 0.8, "f22": 0.8, "f12": 0.8, "m11": 0.5, "m22": 0.5, "m12": 0.5}
        ]
        res_bad = audit_tbdy_model_by_coefficients(_base_coeff_snap(area_property_modifiers=bad_f12), occupancy_class="office")
        mc_bad = next(c for c in res_bad["checks"] if c["id"] == "cracked_section_modifiers")
        self.assertEqual(mc_bad["status"], "FAIL")
        self.assertIn("AREA_TABLE_4_2_MODIFIERS_MISMATCHED", mc_bad["reasons"])

        # Section x element override double-multiplication fails
        ov_double = [{
            "unique_name": "A1",
            "section": "SW",
            "role": "wall",
            "override": {"f11": 0.5, "f22": 0.5, "f12": 0.5, "m11": 0.25, "m22": 0.25, "m12": 0.25},
        }]
        res_ov = audit_tbdy_model_by_coefficients(_base_coeff_snap(area_assignment_modifier_overrides=ov_double), occupancy_class="office")
        mc_ov = next(c for c in res_ov["checks"] if c["id"] == "cracked_section_modifiers")
        self.assertEqual(mc_ov["status"], "FAIL")
        self.assertIn("AREA_ASSIGNMENT_MODIFIER_OVERRIDE_MISMATCHED", mc_ov["reasons"])

    def test_self_mass_double_counting_capture_and_gate(self) -> None:
        ms_rows = [
            {"Name": "MS1", "IsDefault": "Yes", "SourceSelf": "Yes", "SourceLoads": "Yes", "LoadPattern": "DL", "Multiplier": 1.0},
            {"Name": "MS1", "IsDefault": "Yes", "SourceSelf": "Yes", "SourceLoads": "Yes", "LoadPattern": "LL", "Multiplier": 0.3},
        ]
        lp_rows = [
            {"Name": "DL", "SelfWtMult": 1.0},
            {"Name": "SDL", "SelfWtMult": 0.0},
            {"Name": "LL", "SelfWtMult": 0.0},
        ]
        parsed_bad = _parse_mass_source(ms_rows, ["DL", "SDL"], ["LL"], [], load_pattern_rows=lp_rows)
        self.assertEqual(parsed_bad["self_mass_double_count_patterns"], ["DL"])
        chk_bad = _check_generic_mass_source({"preflight_inputs": {"mass_source": parsed_bad}})
        self.assertEqual(chk_bad["status"], "FAIL")
        self.assertIn("MASS_SOURCE_SELF_MASS_DOUBLE_COUNT", chk_bad["reasons"])

        ms_rows_ok = [
            {"Name": "MS1", "IsDefault": "Yes", "SourceSelf": "Yes", "SourceLoads": "Yes", "LoadPattern": "SDL", "Multiplier": 1.0},
            {"Name": "MS1", "IsDefault": "Yes", "SourceSelf": "Yes", "SourceLoads": "Yes", "LoadPattern": "LL", "Multiplier": 0.3},
        ]
        parsed_ok = _parse_mass_source(ms_rows_ok, ["DL", "SDL"], ["LL"], [], load_pattern_rows=lp_rows)
        self.assertEqual(parsed_ok["self_mass_double_count_patterns"], [])
        chk_ok = _check_generic_mass_source(
            {"preflight_inputs": {"mass_source": parsed_ok}},
            occupancy_class="office",
            occupancy_min_n=0.30,
        )
        self.assertEqual(chk_ok["status"], "PASS")

    def test_gamma_e_and_beta_single_application_rules(self) -> None:
        self.assertEqual(evaluate_gamma_e_requirement({"eta_bi_max": 1.25}, observed_gamma_e=0.80)["status"], "FAIL")
        self.assertEqual(evaluate_gamma_e_requirement({"eta_bi_max": 1.25}, observed_gamma_e=0.90)["status"], "PASS")
        self.assertEqual(evaluate_gamma_e_requirement({"a2": True}, observed_gamma_e=0.80)["status"], "HOLD")
        self.assertEqual(evaluate_gamma_e_requirement({"a2": True}, observed_gamma_e=0.90, engineer_selected_gamma_e=0.90)["status"], "PASS")
        self.assertEqual(evaluate_gamma_e_requirement({}, observed_gamma_e=0.80)["status"], "PASS")
        self.assertEqual(evaluate_gamma_e_requirement({}, observed_gamma_e=0.75)["status"], "FAIL")

        snap_no_drift_beta = _base_coeff_snap(
            base_shear_scaling={"beta_x": 1.15, "beta_y": 1.0, "beta_applied_to_drifts": False}
        )
        sp_chk, _, _ = _check_generic_spectrum(snap_no_drift_beta)
        self.assertEqual(sp_chk["status"], "FAIL")
        self.assertIn("TBDY_4_8_4_1_BETA_NOT_APPLIED_TO_DRIFTS", sp_chk["reasons"])

        snap_double_beta = _base_coeff_snap(
            base_shear_scaling={"beta_x": 1.15, "beta_y": 1.0, "beta_double_applied": True}
        )
        sp_dbl, _, _ = _check_generic_spectrum(snap_double_beta)
        self.assertEqual(sp_dbl["status"], "FAIL")
        self.assertIn("TBDY_4_8_4_1_BETA_DOUBLE_APPLIED", sp_dbl["reasons"])

    def test_two_stage_basement_modal_separation_and_eccentricity_and_pdelta(self) -> None:
        # Single modal case rejected when rigid basement is present
        chk_missing_sep = _check_modal_mass_participation(_base_coeff_snap(rigid_basement_present=True))
        self.assertEqual(chk_missing_sep["status"], "FAIL")
        self.assertIn("TBDY_4_8_5_TWO_STAGE_BASEMENT_MODAL_SEPARATION_REQUIRED", chk_missing_sep["reasons"])

        # Both upper and basement >= 0.95 passes
        modal_ok = {
            "upper": {"ux_cumulative": 0.96, "uy_cumulative": 0.97},
            "basement": {"ux_cumulative": 95.5, "uy_cumulative": 96.0, "is_percent": True},
        }
        chk_sep_ok = _check_modal_mass_participation(_base_coeff_snap(rigid_basement_present=True, modal_participation=modal_ok))
        self.assertEqual(chk_sep_ok["status"], "PASS")
        self.assertTrue(chk_sep_ok["details"]["two_stage_basement_verified"])

        # Basement < 0.95 fails
        modal_bad = {
            "upper": {"ux_cumulative": 0.97, "uy_cumulative": 0.96},
            "basement": {"ux_cumulative": 0.91, "uy_cumulative": 0.96},
        }
        chk_sep_bad = _check_modal_mass_participation(_base_coeff_snap(rigid_basement_present=True, modal_participation=modal_bad))
        self.assertEqual(chk_sep_bad["status"], "FAIL")
        self.assertIn("TBDY_4_8_5_BASEMENT_MODAL_MASS_BELOW_95_PCT", chk_sep_bad["reasons"])

        # Identical +/-5% eccentricity holds unless plan symmetry is verified
        ecc_same = {"X": {"plus_5_pct": 1250.0, "minus_5_pct": 1250.0}}
        sp_same, _, _ = _check_generic_spectrum(_base_coeff_snap(eccentricity_response_pairs=ecc_same))
        self.assertEqual(sp_same["status"], "HOLD")
        self.assertIn("TBDY_4_5_10_ECCENTRICITY_PLUS_MINUS_IDENTICAL:X", sp_same["reasons"])

        sp_sym, _, _ = _check_generic_spectrum(_base_coeff_snap(eccentricity_response_pairs=ecc_same, symmetric_plan_verified=True))
        self.assertEqual(sp_sym["status"], "PASS")

        # P-Delta + beta_II double amplification fails
        lk_bad = _check_lock_units_generation(
            _base_coeff_snap(geometric_pdelta_enabled=True, beta_ii_amplification_applied=True)
        )
        self.assertEqual(lk_bad["status"], "FAIL")
        self.assertIn("TBDY_4_9_2_PDELTA_AND_BETA_II_DOUBLE_AMPLIFICATION", lk_bad["reasons"])

        panel = build_diagnostic_panel([lk_bad, chk_sep_bad])
        self.assertTrue(all("remediation_hint" in row for row in panel))

    def test_vse_files_outside_g2_fingerprint_list(self) -> None:
        src = inspect.getsource(g2_contract.frame_implementation_sha256)
        for rel in (
            "engineering/model_audit_gate.py",
            "engineering/preflight_diagnostics.py",
            "preflight_capture.py",
        ):
            self.assertNotIn(rel, src)


if __name__ == "__main__":
    unittest.main()
