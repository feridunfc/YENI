"""Faz 10A adversarial regression tests for P0 gate hardening and safety fixes.

Covers F-01, F-07, P0-1, P0-2, P0-3, P0-C, F-08, and F-09 without relying on
private models or live ETABS.
"""
from __future__ import annotations

from copy import deepcopy
import inspect
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from tbdy_next import cli, etabs_geometry, etabs_model_actions
from tbdy_next.engineer_summary_report import _build_columns
from tbdy_next.engineering.mat_foundation_eval import evaluate_mat_foundation
from tbdy_next.engineering.model_audit_gate import (
    _check,
    audit_tbdy_model_preflight,
)
from tbdy_next.engineering.release_gate import (
    DECISION_NOT_READY,
    DECISION_READY_FOR_SIGNOFF,
    evaluate_release_gate,
    validate_engineer_signoff,
)
from tbdy_next.project_runner import run_project
from tbdy_next.web import _is_allowed_local_origin


def _clean_summary() -> dict:
    return {
        "run_id": "RUN-10a00000000000000000000000000001",
        "model": "GenericRC.EDB",
        "engineering_release": "NOT_READY",
        "formal_compliance": "NOT_PROVEN",
        "provenance": {"input_sha256": "1" * 64, "results_sha256": "2" * 64},
        "preflight_model_audit": {
            "profile_id": "ETEX_TBDY2018_SINGLE_STAGE_V2",
            "gate_decision": "QUALIFIED_FOR_CALCULATION",
            "checks": [
                {"id": "lock_units_generation", "status": "PASS", "reasons": [], "details": {"analysis_generation_proven": True}},
                {"id": "story_and_basement_topology", "status": "PASS", "reasons": [], "details": {"story_count": 4}},
            ],
        },
        "physical_scope": {
            "story_count": 4,
            "stories": [{"name": f"S{i}"} for i in range(4)],
            "object_counts": {},
        },
        "global_behavior": {
            "drift_summary": {"evaluated_count": 8, "expected_count": 8},
            "drifts_periods_diaphragm": {
                "drift_rows": [{"direction": "X", "ratio_0008": 0.5}],
            },
            "storey_theta": {
                "expected_count": 1,
                "rows": [["S1", "RSX/X", "1", "1", "1", "1", "0.01", "0.08"]],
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
            "expected_count": 10,
            "evaluated_count": 10,
            "status_counts": {"conditional": 10},
            "failed_columns": [],
            "column_engineering": {"axial": {"total": 10, "exceedances": 0}},
        },
        "joints_and_scwb": {"scwb": {"total": 8, "below_1_0_count": 0}},
        "beams": {
            "beam_count": 20,
            "qualified_beam_count": 20,
            "concurrent_longitudinal_exceedances": 0,
            "concurrent_stirrup_exceedances": 0,
            "combined_web_crushing_exceedances": 0,
            "serviceability": {
                "expected": 20,
                "evaluated_deflection": 20,
                "evaluated_crack": 20,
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
            "slab_flexure": {"expected": 10, "evaluated": 10, "exceedance_count": 0},
            "slab_serviceability": {
                "expected": 10,
                "evaluated_deflection": 10,
                "evaluated_crack": 10,
                "deflection_exceedances": 0,
                "crack_exceedances": 0,
            },
            "failed_support_count": 0,
            "held_support_count": 0,
        },
    }


def _gate(res: dict, gate_id: str) -> dict:
    return next(g for g in res["gates"] if g["id"] == gate_id)


def _preflight_snap(area_mods=None, *, eccen: float = 0.05, with_beta: bool = True, extra_pre: dict | None = None) -> dict:
    from tbdy_next.engineering.design_assignments import load_combo_book_profile
    from tbdy_next.model_profile import load_model_profile

    prof = load_model_profile("ETEX_TBDY2018_SINGLE_STAGE_V1")
    book = load_combo_book_profile(prof["combo_book_profile"])
    names: list[str] = []
    audit: list[dict] = []
    for prim in book.get("primitives", ()):
        names.append(prim)
        audit.append({"combination": prim, "operator": "Linear Add", "spectral_case_references": []})
    seen = set(names)
    for fam in book["families"].values():
        for nm in fam["names"]:
            if nm in seen:
                continue
            seen.add(nm)
            names.append(nm)
            audit.append({"combination": nm, "operator": "Linear Add", "spectral_case_references": ["SPEC_X"] if fam["spectrum"] else []})
    for role in book.get("envelope_roles", {}).values():
        nm = role["name"]
        if nm in seen:
            continue
        seen.add(nm)
        names.append(nm)
        audit.append({"combination": nm, "operator": "Envelope", "spectral_case_references": []})
    roles = prof["case_roles"]
    dead_p = prof["dead_load_patterns"][0]
    live_p = roles["live_load_pattern"]
    combo_rows: list[dict] = []
    for nm in sorted(names):
        entry = next((r for r in audit if r["combination"] == nm), None)
        if not entry:
            continue
        if entry["operator"] == "Envelope":
            combo_rows.append({"Name": nm, "Type": "Envelope", "LoadName": dead_p, "SF": "1"})
        elif entry["spectral_case_references"]:
            combo_rows.append({"Name": nm, "Type": "Linear Add", "LoadName": dead_p, "SF": "1"})
            combo_rows.append({"Name": nm, "Type": "None", "LoadName": live_p, "SF": "1"})
            combo_rows.append({"Name": nm, "Type": "None", "LoadName": roles["spectrum_case_x"], "SF": "1"})
            combo_rows.append({"Name": nm, "Type": "None", "LoadName": roles["spectrum_case_y"], "SF": "0.3"})
        else:
            combo_rows.append({"Name": nm, "Type": "Linear Add", "LoadName": dead_p, "SF": "1.4"})
    pre: dict = {
        "defined_load_patterns": sorted({*prof["dead_load_patterns"], roles["live_load_pattern"]}),
        "defined_case_names": sorted({roles["spectrum_case_x"], roles["spectrum_case_y"], prof["vertical_seismic_case"]["name"]}),
        "modal_participation": {"ux_cumulative": 0.97, "uy_cumulative": 0.96},
        "spectrum_definitions": {
            roles["spectrum_case_x"]: {"axis": "U1", "eccen_ratio": eccen},
            roles["spectrum_case_y"]: {"axis": "U2", "eccen_ratio": eccen},
        },
        "combination_rows": combo_rows,
        "stories": [
            {"name": "Base", "is_base": True, "height_m": None},
            {"name": "S1", "is_base": False, "height_m": 3.5},
        ],
    }
    if with_beta:
        pre["base_shear_scaling"] = {"beta_x": 1.0, "beta_y": 1.0}
    if area_mods is not None:
        pre["area_property_modifiers"] = area_mods
        pre["area_assignment_modifier_overrides"] = []
        pre["area_assignment_modifier_table_status"] = "EMPTY_TABLE"
    if extra_pre:
        pre.update(extra_pre)
    tbl = lambda rows: {"status": "CAPTURED", "rows": rows, "row_count": len(rows)}
    return {
        "model_profile": prof["id"],
        "capture_metadata": {"units": 6, "model_locked": True, "analysis_generation_proven": True},
        "analysis_setup": {"definition_coverage_known": True, "defined_combination_names": sorted(names), "combination_audit": audit},
        "preflight_inputs": pre,
        "geometry_capture": {
            "tables": {
                "SECTION_SUMMARY": tbl([
                    {"Name": "C1", "DesignType": "Column", "I2Mod": 0.70, "I3Mod": 0.70, "AMod": 1.0, "JMod": 1.0},
                    {"Name": "B1", "DesignType": "Beam", "I2Mod": 0.35, "I3Mod": 0.35, "AMod": 1.0, "JMod": 1.0},
                ]),
                "RECTANGULAR_SECTIONS": tbl([]),
                "SECTION_ASSIGNMENTS": tbl([{"UniqueName": "1", "SectProp": "C1"}, {"UniqueName": "2", "SectProp": "B1"}]),
                "COLUMN_CONNECTIVITY": tbl([{"UniqueName": "1"}]),
                "BEAM_CONNECTIVITY": tbl([{"UniqueName": "2"}]),
            }
        },
    }


class TestFaz10AReleaseGateHardening(unittest.TestCase):
    def test_baseline_clean_summary_passes_all_7(self) -> None:
        res = evaluate_release_gate(_clean_summary())
        self.assertEqual(res["decision"], DECISION_READY_FOR_SIGNOFF)
        self.assertEqual(len(res["passed_gates"]), 7)

    def test_f01_adversarial_inputs_never_pass(self) -> None:
        # 1. G5: 87 expected, 0 evaluated
        s1 = _clean_summary()
        s1["columns"] = {"expected_count": 87}
        g5 = _gate(evaluate_release_gate(s1), "G5_COLUMNS_AND_SCWB")
        self.assertEqual(g5["status"], "HOLD")
        self.assertIn("COLUMN_COVERAGE_PARTIAL:0/87", g5["reasons"])

        # 2. G5: 87 expected, 1 evaluated
        s2 = _clean_summary()
        s2["columns"] = {
            "expected_count": 87,
            "status_counts": {"conditional": 1},
            "column_engineering": {"axial": {"exceedances": 0}},
        }
        g5_2 = _gate(evaluate_release_gate(s2), "G5_COLUMNS_AND_SCWB")
        self.assertEqual(g5_2["status"], "HOLD")
        self.assertEqual(g5_2["details"]["unevaluated"], 86)

        # 3. G6: 795 expected, 1 SLS deflection evaluated
        s3 = _clean_summary()
        s3["beams"]["beam_count"] = 795
        s3["beams"]["qualified_beam_count"] = 795
        s3["beams"]["serviceability"] = {
            "expected": 795,
            "evaluated_deflection": 1,
            "evaluated_crack": 1,
            "deflection_exceedances": 0,
            "crack_exceedances": 0,
        }
        g6 = _gate(evaluate_release_gate(s3), "G6_BEAMS_ULS_AND_SLS")
        self.assertEqual(g6["status"], "HOLD")
        self.assertIn("BEAM_SLS_DEFLECTION_COVERAGE_PARTIAL:1/795", g6["reasons"])

        # 4. G7: 467 slabs, 1 SLS evaluated + COVERAGE_93_OF_467
        s4 = _clean_summary()
        s4["slabs_and_supports"]["slab_thickness_status"] = "COVERAGE_93_OF_467"
        s4["slabs_and_supports"]["slab_serviceability"] = {
            "expected": 467,
            "evaluated_deflection": 1,
            "evaluated_crack": 1,
            "deflection_exceedances": 0,
            "crack_exceedances": 0,
        }
        g7 = _gate(evaluate_release_gate(s4), "G7_WALLS_SLABS_AND_SUPPORTS")
        self.assertEqual(g7["status"], "HOLD")
        self.assertIn("SLAB_STATUS_INCOMPLETE:COVERAGE_93_OF_467", g7["reasons"])
        self.assertIn("SLAB_SLS_DEFLECTION_COVERAGE_PARTIAL:1/467", g7["reasons"])

        # 5. G2: fake substring check id must not pass
        s5 = _clean_summary()
        s5["preflight_model_audit"]["checks"] = [{"check_id": "GENERATION_FAKE", "status": "PASS"}]
        g2 = _gate(evaluate_release_gate(s5), "G2_ANALYSIS_GENERATION")
        self.assertEqual(g2["status"], "HOLD")

        # 6. G4: short theta row must not be silently skipped
        s6 = _clean_summary()
        s6["global_behavior"]["storey_theta"]["rows"] = [["S1"]]
        g4 = _gate(evaluate_release_gate(s6), "G4_GLOBAL_SEISMIC_STABILITY")
        self.assertEqual(g4["status"], "HOLD")
        self.assertIn("SECOND_ORDER_THETA_ROW_MALFORMED:1", g4["reasons"])

        # 7. G1: PASS with non-empty reasons must HOLD
        s7 = _clean_summary()
        s7["preflight_model_audit"]["checks"][0]["reasons"] = ["WARN_SOMETHING"]
        g1 = _gate(evaluate_release_gate(s7), "G1_PREFLIGHT_AUDIT")
        self.assertEqual(g1["status"], "HOLD")

        # 8. G3: story_count mismatch vs stories list
        s8 = _clean_summary()
        s8["physical_scope"] = {"story_count": 4, "stories": [{"name": "S1"}]}
        g3 = _gate(evaluate_release_gate(s8), "G3_PHYSICAL_STORY_SCOPE")
        self.assertEqual(g3["status"], "HOLD")

        # 9. Circular fallback removed in engineer_summary_report._build_columns
        cols_out = _build_columns({"building_design": {"column_status_counts": {"conditional": 3}}})
        self.assertEqual(cols_out["expected_count"], 0)
        self.assertEqual(cols_out["evaluated_count"], 3)

        # 10. Minimal empty summary is NOT_READY
        self.assertEqual(evaluate_release_gate({"physical_scope": {"story_count": 1}})["decision"], DECISION_NOT_READY)

    def test_f07_signoff_docstring_does_not_overclaim(self) -> None:
        doc = validate_engineer_signoff.__doc__ or ""
        self.assertNotIn("cryptographically", doc.lower())
        self.assertIn("self-attestation", doc.lower())


class TestFaz10APreflightAndMatHardening(unittest.TestCase):
    def test_p0_1_pass_with_reasons_invariant_and_spectrum_fail_closed(self) -> None:
        with self.assertRaisesRegex(ValueError, "INVALID_AUDIT_CHECK_PASS_WITH_REASONS"):
            _check("sample", "PASS", ["SHOULD_NOT_PASS"])

        valid_area = [
            {"name": "W", "role": "wall", "f11": 0.5, "f22": 0.5, "f12": 0.5, "m11": 0.25, "m22": 0.25, "m12": 0.25},
            {"name": "S", "role": "slab", "f11": 0.25, "f22": 0.25, "f12": 0.25, "m11": 0.25, "m22": 0.25, "m12": 0.25},
        ]
        res_ecc = audit_tbdy_model_preflight(_preflight_snap(valid_area, eccen=0.0, with_beta=True))
        self.assertEqual(res_ecc["gate_decision"], "REJECTED_MODEL_DEFECT")
        sp_ecc = next(c for c in res_ecc["checks"] if c["id"] == "spectrum_axis_and_scaling")
        self.assertEqual(sp_ecc["status"], "FAIL")

        res_beta = audit_tbdy_model_preflight(_preflight_snap(valid_area, eccen=0.05, with_beta=False))
        self.assertEqual(res_beta["gate_decision"], "REJECTED_MODEL_DEFECT")
        sp_beta = next(c for c in res_beta["checks"] if c["id"] == "spectrum_axis_and_scaling")
        self.assertEqual(sp_beta["status"], "FAIL")
        self.assertIn("BETA_SCALING_PENDING_V08", sp_beta["reasons"])

    def test_p0_2_area_modifiers_required_and_basement_table_4_2(self) -> None:
        res_none = audit_tbdy_model_preflight(_preflight_snap(None))
        self.assertEqual(res_none["gate_decision"], "REJECTED_MODEL_DEFECT")
        mc_none = next(c for c in res_none["checks"] if c["id"] == "cracked_section_modifiers")
        self.assertIn("AREA_MODIFIERS_MISSING", mc_none["reasons"])

        res_pure = audit_tbdy_model_preflight(_preflight_snap(None, extra_pre={"pure_frame_no_area_elements": True}))
        self.assertEqual(res_pure["gate_decision"], "QUALIFIED_FOR_CALCULATION")

        # Conservative shear-wall Table 4.2 basement wall passes
        bw_t42 = [{"name": "BW", "role": "basement_wall", "f11": 0.5, "f22": 0.5, "f12": 0.5, "m11": 0.25, "m22": 0.25, "m12": 0.25}]
        self.assertEqual(audit_tbdy_model_preflight(_preflight_snap(bw_t42))["gate_decision"], "QUALIFIED_FOR_CALCULATION")

        # Exact TBDY 2018 Table 4.2 Bodrum Perdesi row (f11=f22=0.80, f12=0.50, m=0.50) passes directly
        bw_tbdy = [{"name": "BW", "role": "basement_wall", "f11": 0.8, "f22": 0.8, "f12": 0.5, "m11": 0.5, "m22": 0.5, "m12": 0.5}]
        res_tbdy = audit_tbdy_model_preflight(_preflight_snap(bw_tbdy))
        self.assertEqual(res_tbdy["gate_decision"], "QUALIFIED_FOR_CALCULATION")
        mc_tbdy = next(c for c in res_tbdy["checks"] if c["id"] == "cracked_section_modifiers")
        self.assertEqual(mc_tbdy["details"]["basement_wall_modifier_basis"], "TBDY_TABLE_4_2_BASEMENT_WALL")

        # Wrong in-plane shear f12=0.80 fails even with exception note (Table 4.2 requires f12=0.50)
        bw_bad_f12 = [{"name": "BW", "role": "basement_wall", "f11": 0.8, "f22": 0.8, "f12": 0.8, "m11": 0.5, "m22": 0.5, "m12": 0.5}]
        self.assertEqual(audit_tbdy_model_preflight(_preflight_snap(bw_bad_f12))["gate_decision"], "REJECTED_MODEL_DEFECT")
        self.assertEqual(
            audit_tbdy_model_preflight(
                _preflight_snap(bw_bad_f12, extra_pre={"basement_wall_modifier_exception": {"justification": "attempt"}})
            )["gate_decision"],
            "REJECTED_MODEL_DEFECT",
        )

    def test_p0_3_strict_preflight_is_default_in_runner_and_cli(self) -> None:
        self.assertIs(inspect.signature(run_project).parameters["strict_preflight"].default, True)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "input.source"
            src.write_text(json.dumps({"model_profile": "ETEX_TBDY2018_SINGLE_STAGE_V2", "preflight_inputs": {}}), encoding="utf-8")
            out_dir = root / "receipts"
            rc, payload = run_project(source_path=src, out_dir=out_dir)
            self.assertEqual(rc, 2)
            self.assertEqual(payload["status"], "PREFLIGHT_BLOCKED")
            self.assertFalse(out_dir.exists())

            rc_cli = cli.main(["run-project", "--source", str(src), "--out", str(out_dir)])
            self.assertEqual(rc_cli, 2)

    def test_p0_c_compression_only_linear_uplift_holds_mat_and_g7(self) -> None:
        from test_faz9_model_independent_raft_contact_punching import _synthetic_4panel_source

        res_uplift = evaluate_mat_foundation(
            _synthetic_4panel_source(
                spring_line='AREASPRING  "SPR_TEST"  U1  0.01  U2  0.01  U3  0.025  NONLINEAROPT3  "Compression Only"',
                service_fz_per_m2=-10.0,
                bearing_limit_kpa=200.0,
            )
        )
        cp = res_uplift["contact_pressure"]
        self.assertTrue(cp["compression_only_linear_uplift_detected"])
        self.assertGreater(cp["compression_only_linear_uplift_panel_count"], 0)
        self.assertEqual(cp["status"], "HOLD_COMPRESSION_ONLY_LINEAR_UPLIFT")
        self.assertNotEqual(res_uplift["status"], "EVALUATED_WITHIN_LIMIT")

        summary = _clean_summary()
        summary["slabs_and_supports"]["mat_foundation"] = {
            "total_mat_panels": 4,
            "contact_pressure": cp,
            "punching": {"exceedance_count": 0},
        }
        g7 = _gate(evaluate_release_gate(summary), "G7_WALLS_SLABS_AND_SUPPORTS")
        self.assertEqual(g7["status"], "HOLD")
        self.assertIn("MAT_COMPRESSION_ONLY_LINEAR_UPLIFT", g7["reasons"])

        res_lin = evaluate_mat_foundation(
            _synthetic_4panel_source(
                spring_line='AREASPRING  "SPR_TEST"  U1  0.01  U2  0.01  U3  0.025',
                service_fz_per_m2=-10.0,
                bearing_limit_kpa=200.0,
            )
        )
        self.assertFalse(res_lin["contact_pressure"]["compression_only_linear_uplift_detected"])

        res_comp = evaluate_mat_foundation(
            _synthetic_4panel_source(
                spring_line='AREASPRING  "SPR_TEST"  U1  0.01  U2  0.01  U3  0.025  NONLINEAROPT3  "Compression Only"',
                service_fz_per_m2=50.0,
                bearing_limit_kpa=200.0,
            )
        )
        self.assertFalse(res_comp["contact_pressure"]["compression_only_linear_uplift_detected"])


class TestFaz10AWebOriginAndLogging(unittest.TestCase):
    def test_f08_local_origin_allowlist_blocks_dns_rebinding(self) -> None:
        self.assertTrue(_is_allowed_local_origin({"Host": "127.0.0.1:8765", "Origin": "http://127.0.0.1:8765"}, 8765))
        self.assertTrue(_is_allowed_local_origin({"Host": "localhost:8765", "Origin": "http://localhost:8765"}, 8765))
        self.assertTrue(_is_allowed_local_origin({"Host": "[::1]:8765", "Origin": "http://[::1]:8765"}, 8765))
        self.assertFalse(_is_allowed_local_origin({"Host": "evil.test:8765", "Origin": "http://evil.test:8765"}, 8765))
        self.assertFalse(_is_allowed_local_origin({"Host": "127.0.0.1:8765", "Origin": "http://evil.test"}, 8765))
        self.assertFalse(_is_allowed_local_origin({"Host": "127.0.0.1:8765", "Sec-Fetch-Site": "cross-site"}, 8765))
        self.assertFalse(_is_allowed_local_origin({"Origin": "http://127.0.0.1:8765"}, 8765))

    def test_f09_silent_excepts_emit_warnings_and_record_error(self) -> None:
        fake_sap = mock.Mock()
        fake_sap.GetPresentUnits.return_value = 6
        fake_sap.DatabaseTables = mock.Mock()
        with (
            mock.patch.object(etabs_geometry, "_read_one", side_effect=[
                *[{"status": "CAPTURED", "rows": [], "fields": []} for _ in etabs_geometry.TABLES],
                RuntimeError("boom-wall"),
            ]),
            mock.patch.object(etabs_geometry, "_metadata", return_value={"status": "OK"}),
            mock.patch.object(etabs_geometry, "_capture_used_material_types", return_value={}),
            self.assertLogs(etabs_geometry.__name__, level="WARNING") as cm_geo,
        ):
            out = etabs_geometry.capture_geometry(fake_sap, include_wall_materials=True)
        self.assertIn("RuntimeError: boom-wall", out["wall_material_capture_error"])
        self.assertTrue(any("boom-wall" in line for line in cm_geo.output))

        bad_sap = mock.Mock()
        bad_sap.Analyze.GetCaseStatus.side_effect = RuntimeError("status-fail")
        with self.assertLogs(etabs_model_actions.__name__, level="WARNING") as cm_act:
            ordered = etabs_model_actions._ordered_cases(bad_sap, ("C1", "C2"))
        self.assertEqual(ordered, ("C1", "C2"))
        self.assertTrue(any("status-fail" in line for line in cm_act.output))

        with self.assertLogs(etabs_model_actions.__name__, level="WARNING") as cm_unp:
            res = etabs_model_actions._unpack_apply_edited(("not-int", 0, 0, 0, "", "bad", 0))
        self.assertEqual(res[0], 0)
        self.assertTrue(any("ApplyEditedTables" in line for line in cm_unp.output))


if __name__ == "__main__":
    unittest.main()
