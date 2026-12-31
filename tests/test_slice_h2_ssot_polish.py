"""Tests for Slice H2: SSOT Polish (V26/C08, Archive Run1/C09/physical_walls, Diaphragm HOLD, Mass Source, C11).

Zero project literals, zero G2 edits, zero medical labels, reporting.py < 1,400 lines,
fail-closed formal_compliance=NOT_PROVEN & engineering_release=NOT_READY preserved.
"""
from __future__ import annotations

import base64
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tbdy_next.canonical import canonical_bytes
from tbdy_next.diaphragm_linkage import evaluate_building_diaphragm_transfer
from tbdy_next.engineer_summary_formal_report import build_formal_report_sections
from tbdy_next.engineer_summary_report import (
    build_engineer_summary,
    render_engineer_summary_html,
)
from tbdy_next.engineering.analysis_archive import reconcile_archived_order
from tbdy_next.engineering.analysis_setup import (
    bind_analysis_setup,
    project_analysis_setup_reconciliation,
)
from tbdy_next.engineering.coupling_beam_design import evaluate_coupling_beams
from tbdy_next.engineering.design_scenario import prepare_pipeline_source
from tbdy_next.engineering.frame_storey_design import (
    BUILDING_SCHEMA,
    FRAME_METHOD,
    normalize_building_design,
)
from tbdy_next.engineering.model_audit_gate import (
    _check_generic_mass_source,
    _check_load_patterns_and_cases,
)
from tbdy_next.engineering.project_basis import validate_and_seal_project_basis
from tbdy_next.engineering.report_card_coverage import report_card_coverage
from tbdy_next.model_profile import resolve_model_profile
from tbdy_next.preflight_capture import _parse_mass_source

from test_diaphragm_transfer import building_source as diaphragm_building_source
from test_engineer_summary_report import _synthetic_complete_report
from test_faz3_beams_coupling_g6 import _synthetic_wall_beam_fixture
from test_slice_f1_e2_report_clarity import _base_f1_report

ROOT = Path(__file__).resolve().parents[1]


def _archive_fixture_inputs(*, second_run_zero_forming: int = 0, second_run_extra_static: str = "", single_run_zero: int = 1):
    model_name = "SYNTH_MODEL.EDB"
    e2k = "\n".join([
        'PDELTA METHOD "NONE"',
        'LOADCASE "DL" TYPE "Linear Static" INITCOND "NONE"',
        'LOADCASE "STG1" TYPE "Nonlinear Static Staged Construction" INITCOND "NONE"',
        'LOADCASE "MOD1" TYPE "Modal - Eigen" INITCOND "STG1"',
        'LOADCASE "SPECX" TYPE "Response Spectrum" MODALCASE "MOD1"',
    ])
    export_bytes = e2k.encode("utf-8")

    run0_lines = [
        "B E G I N   A N A L Y S I S",
        "NUMBER OF FRAME/TENDON ELEMENTS = 10",
    ]
    if single_run_zero:
        run0_lines.append("FORMING STIFFNESS AT ZERO (UNSTRESSED) INITIAL CONDITIONS")
    run0_lines.extend([
        "L I N E A R   S T A T I C   C A S E S",
        "USING STIFFNESS AT ZERO (UNSTRESSED) INITIAL CONDITIONS",
        "CASE: DL",
        "N O N L I N E A R   S T A T I C   A N A L Y S I S",
        "CASE: STG1",
        "TYPE OF GEOMETRIC NONLINEARITY = NONE",
        "NUMBER OF NEGATIVE EIGENVALUES = 0",
        "FORMING STIFFNESS AT THE END OF CASE: STG1",
        "E I G E N   M O D A L   A N A L Y S I S",
        "CASE: MOD1",
        "USING STIFFNESS AT THE END OF CASE: STG1",
        "NUMBER OF EIGEN MODES FOUND = 3",
        "R E S P O N S E - S P E C T R U M   A N A L Y S I S",
        "CASE: SPECX",
        "USING MODES FROM CASE: MOD1",
        "NUMBER OF DYNAMIC MODES TO BE USED = 3",
        "A N A L Y S I S   C O M P L E T E",
        "File: SYNTH_MODEL.LOG",
    ])
    log_lines = list(run0_lines)
    if second_run_zero_forming >= 0:
        run1_lines = [
            "B E G I N   A N A L Y S I S",
            "NUMBER OF FRAME/TENDON ELEMENTS = 10",
        ]
        for _ in range(second_run_zero_forming):
            run1_lines.append("FORMING STIFFNESS AT ZERO (UNSTRESSED) INITIAL CONDITIONS")
        run1_lines.extend([
            "L I N E A R   S T A T I C   C A S E S",
            "USING STIFFNESS AT THE END OF CASE: STG1",
            "CASE: ~TORSIONSPECX",
        ])
        if second_run_extra_static:
            run1_lines.append(second_run_extra_static)
        run1_lines.extend([
            "R E S P O N S E - S P E C T R U M   A N A L Y S I S",
            "CASE: SPECX",
            "USING MODES FROM CASE: MOD1",
            "NUMBER OF DYNAMIC MODES TO BE USED = 3",
            "A N A L Y S I S   C O M P L E T E",
            "File: SYNTH_MODEL.LOG",
        ])
        log_lines.extend(run1_lines)

    log_bytes = "\n".join(log_lines).encode("utf-8")
    source = {
        "capture_metadata": {"model_filename": model_name},
        "analysis_archive": {
            "schema": "tbdy.next.etabs-solver-archive.v1",
            "source_data_sha256": "a" * 64,
            "observed_edb_sha256": "b" * 64,
            "log_base64": base64.b64encode(log_bytes).decode("ascii"),
            "model_export_base64": base64.b64encode(export_bytes).decode("ascii"),
        },
        "vs04_basis_probe": {
            "table_reads": {
                "Load Case Definitions - Summary": {
                    "status": "CAPTURED",
                    "table_key": "Load Case Definitions - Summary",
                    "fields": ["Name", "Type", "GUID"],
                    "field_metadata": {
                        "status": "OK",
                        "field_keys": ["Name", "Type", "GUID"],
                        "units_by_field": {},
                    },
                    "row_count": 4,
                    "rows": [
                        {"Name": "DL", "Type": "Linear Static", "GUID": "g1"},
                        {"Name": "STG1", "Type": "Nonlinear Static Staged Construction", "GUID": "g2"},
                        {"Name": "MOD1", "Type": "Modal - Eigen", "GUID": "g3"},
                        {"Name": "SPECX", "Type": "Response Spectrum", "GUID": "g4"},
                    ],
                },
                "Load Case Definitions - Response Spectrum": {
                    "status": "CAPTURED",
                    "table_key": "Load Case Definitions - Response Spectrum",
                    "fields": ["Name", "ModalCase"],
                    "field_metadata": {
                        "status": "OK",
                        "field_keys": ["Name", "ModalCase"],
                        "units_by_field": {},
                    },
                    "row_count": 1,
                    "rows": [{"Name": "SPECX", "ModalCase": "MOD1"}],
                },
            }
        },
        "analysis_sources": {
            "tables": {
                "Modal Periods And Frequencies": {
                    "rows": [
                        {"Case": "MOD1", "Mode": "1"},
                        {"Case": "MOD1", "Mode": "2"},
                        {"Case": "MOD1", "Mode": "3"},
                    ]
                }
            }
        },
        "column_axial": {
            "r10_source": {
                "table_reads": {
                    "Objects and Elements - Frames": {"row_count": 10},
                }
            }
        },
    }
    setup = {
        "source_capture_scope": "SAME_CAPTURE",
        "definition_coverage_known": True,
        "linear_static_settings": [
            {"case": "DL", "stiffness_setting": "Zero Initial Conditions", "nonlinear_case": None},
        ],
    }
    return source, setup


class SliceH2SsotPolishTests(unittest.TestCase):
    # ------------------------------------------------------------------
    # Fix 1: V26 / coupling_beam_design.py <-> C08 SSOT
    # ------------------------------------------------------------------
    def test_fix1_coupling_beams_declared_none_emits_not_applicable_across_motor_v26_and_c08(self) -> None:
        source, _ = _synthetic_wall_beam_fixture(length_m=3.4, v2_kn=120.0)
        stages = {"beam_r10": {"beams": []}}

        # Via preflight_inputs.coupling_beam_role = "none"
        src_pre = deepcopy(source)
        src_pre["preflight_inputs"] = {"coupling_beam_role": "none"}
        res_pre = evaluate_coupling_beams(src_pre, stages)
        self.assertEqual(res_pre["outcome"], "NOT_APPLICABLE_NO_COUPLING_BEAMS")
        self.assertEqual(res_pre["coupling_beam_role"], "NONE")
        self.assertEqual(res_pre["evaluated_count"], 0)
        self.assertEqual(res_pre["failed_count"], 0)
        self.assertEqual(res_pre["blocked_count"], 0)
        self.assertEqual(res_pre["role_review_count"], 0)
        self.assertEqual(res_pre["wall_to_wall_candidate_count"], 1)
        w2w = [b for b in res_pre["beams"] if b["member_id"] == "767"][0]
        self.assertEqual(w2w["status"], "NOT_APPLICABLE")
        self.assertEqual(w2w["reason"], "COUPLING_BEAM_ROLE_DECLARED_NONE")

        # Via building_design.coupling_beam_role = "NONE"
        src_bd = deepcopy(source)
        src_bd["building_design"] = {"coupling_beam_role": "NONE"}
        res_bd = evaluate_coupling_beams(src_bd, stages)
        self.assertEqual(res_bd["outcome"], "NOT_APPLICABLE_NO_COUPLING_BEAMS")
        self.assertEqual(res_bd["failed_count"], 0)

        # Via project_basis.has_coupling_beams = False
        src_pb = deepcopy(source)
        src_pb["project_basis"] = {"project_parameters": {"has_coupling_beams": False}}
        res_pb = evaluate_coupling_beams(src_pb, stages)
        self.assertEqual(res_pb["outcome"], "NOT_APPLICABLE_NO_COUPLING_BEAMS")
        self.assertEqual(res_pb["failed_count"], 0)

        # V26 card in report_card_coverage must be NOT_APPLICABLE (0/0)
        cov = report_card_coverage({"building_design": {"coupling_beams": res_pre}}, {}, {})
        v26 = {c["card"]: c for c in cov["cards"]}["V26"]
        self.assertEqual(v26["disposition"], "NOT_APPLICABLE")
        self.assertEqual(v26["evaluated"], 0)
        self.assertEqual(v26["expected"], 0)
        self.assertIn("coupling_beam_role=none", v26["detail"])

        # Summary KPI, Table 4.2, and C08 stay 100% consistent when outcome is NOT_APPLICABLE_NO_COUPLING_BEAMS
        rep = _base_f1_report()
        rep["building_design"]["coupling_beams"] = res_pre
        summary = build_engineer_summary(rep)
        formal = summary["formal_report_sections"]
        t42_cb = {r["key"]: r for r in formal["table42_full_matrix"]}["coupling_beam"]
        self.assertEqual(t42_cb["status"], "NOT_APPLICABLE_NO_COUPLING_BEAMS")
        c08 = {r["code"]: r for r in formal["executive_control_gates"]}["C08"]
        # _base_f1_report() has 1 regular non-qualified beam and 0 from coupling beams
        self.assertEqual(c08["exceedances"], 1)
        self.assertIn("coupling beams: N/A (role=none)", c08["note"])
        en_html = render_engineer_summary_html(summary, lang="en")
        self.assertIn("N/A (role=none)", en_html)

    def test_fix1_prepare_pipeline_source_preserves_parent_sha_and_propagates_cb_role(self) -> None:
        raw_payload = {
            "source_mode": "LIVE_ETABS",
            "column_axial": {"request": {"pmm_member": "ALL", "combination_source": "ASSIGNED_DESIGN"}},
            "preflight_inputs": {},
        }
        raw_bytes = canonical_bytes(raw_payload)
        parent_sha = sha256(raw_bytes).hexdigest()

        prep = prepare_pipeline_source(
            raw_bytes,
            whole_building=True,
            coupling_beam_role="none",
        )
        self.assertEqual(prep.payload["design_scenario"]["parent_input_sha256"], parent_sha)
        self.assertEqual(prep.payload["building_design"]["coupling_beam_role"], "NONE")
        # Normalized building_design allows optional coupling_beam_role and rejects invalid values
        bd = prep.payload["building_design"]
        self.assertEqual(
            normalize_building_design(bd, source_data_sha256=bd["source_data_sha256"])["coupling_beam_role"],
            "NONE",
        )
        with self.assertRaises(ValueError):
            normalize_building_design(
                {**bd, "coupling_beam_role": "invalid"},
                source_data_sha256=bd["source_data_sha256"],
            )

    # ------------------------------------------------------------------
    # Fix 2: Incremental Run 1 in analysis_archive + physical_walls + C09
    # ------------------------------------------------------------------
    def test_fix2_analysis_archive_allows_incremental_torsion_spectral_followup_run(self) -> None:
        source, setup = _archive_fixture_inputs(second_run_zero_forming=0)
        res = reconcile_archived_order(source, setup)
        self.assertEqual(res["status"], "ARCHIVED_SOLVER_FIRST_ORDER_MATCHED")

        # Fail-closed: single run with 0 zero-forming MUST still reject
        src_bad0, setup_bad0 = _archive_fixture_inputs(second_run_zero_forming=-1, single_run_zero=0)
        with self.assertRaisesRegex(ValueError, "SOLVER_ARCHIVE_RUN_NOT_COMPLETE_AT_ZERO_STIFFNESS"):
            reconcile_archived_order(src_bad0, setup_bad0)

        # Fail-closed: follow-up run with non-torsion linear static case without ZERO MUST reject
        src_bad_lin, setup_bad_lin = _archive_fixture_inputs(
            second_run_zero_forming=0,
            second_run_extra_static="CASE: DL",
        )
        with self.assertRaisesRegex(ValueError, "SOLVER_ARCHIVE_CASE_ZERO_STIFFNESS_UNPROVEN"):
            reconcile_archived_order(src_bad_lin, setup_bad_lin)

    def test_fix2_physical_walls_from_batch_counts_and_c09_non_zero_denominator(self) -> None:
        rep = _synthetic_complete_report()
        rep["building_design"]["wall_sections"] = {
            "evaluated_axial": 0,
            "axial_limit_exceedances": 0,
            "evaluated_capacity_shear": 0,
            "expected_capacity_shear": 0,
            "satisfied_capacity_shear": 0,
            "evaluated_joints": 0,
            "satisfied_joints": 0,
            "evaluated_pmm_boxes": 0,
            "satisfied_pmm_boxes": 0,
            "evaluated_detail_panels": 0,
            "satisfied_detail_panels": 0,
            "conditional_seismic_sections": 0,
            "conditional_piers": 0,
            "piers": [],
            "batch": {
                "counts": {
                    "physical_walls": 473,
                    "unassigned_walls": 473,
                },
                "rows": [],
            },
        }
        summary = build_engineer_summary(rep)
        ws_sum = summary["walls_and_joints"]["wall_sections_summary"]
        self.assertEqual(ws_sum["physical_walls"], 473)
        self.assertEqual(ws_sum["unassigned_walls"], 473)

        c09 = {r["code"]: r for r in summary["formal_report_sections"]["executive_control_gates"]}["C09"]
        self.assertEqual(c09["evaluated"], 0)
        self.assertEqual(c09["expected"], 473)
        self.assertEqual(c09["held"], 473)
        self.assertEqual(c09["status"], "HOLD_PARTIAL_PIER_SCOPE")
        self.assertIn("physical walls=473", c09["note"])

        # When rectangular piers ARE evaluated (64/64) with 473 physical walls
        rep["building_design"]["wall_sections"].update({
            "evaluated_capacity_shear": 64,
            "expected_capacity_shear": 64,
            "satisfied_capacity_shear": 64,
        })
        summary2 = build_engineer_summary(rep)
        c09_2 = {r["code"]: r for r in summary2["formal_report_sections"]["executive_control_gates"]}["C09"]
        self.assertEqual(c09_2["evaluated"], 64)
        self.assertEqual(c09_2["expected"], 64)
        self.assertEqual(c09_2["status"], "COMPONENT_ONLY_NOT_FULL_APPROVAL")
        self.assertIn("physical walls=473", c09_2["note"])

    # ------------------------------------------------------------------
    # Fix 3: Diaphragm HOLD guard (no NoneType exception leak)
    # ------------------------------------------------------------------
    def test_fix3_diaphragm_hold_packet_does_not_leak_nonetype_traceback(self) -> None:
        src = diaphragm_building_source(with_packet=False)
        src["diaphragm_transfer_inputs"] = {
            "interfaces": {
                "Level:D1": {
                    "interface_id": None,
                    "direction": None,
                    "load_state_id": None,
                    "v_lower_kn": None,
                    "v_upper_kn": None,
                    "asa_each_mm2": None,
                    "asb_mm2": None,
                    "fyd_mpa": 365.217,
                    "status": "HOLD",
                    "reason": "DIAPHRAGM_COMPATIBLE_PIER_CUTS_OR_COLLECTOR_REBAR_MISSING",
                }
            }
        }
        res = evaluate_building_diaphragm_transfer(src)
        self.assertEqual(res["evaluated"], 0)
        self.assertEqual(res["expected"], 1)
        row = res["rows"][0]
        self.assertEqual(row["status"], "Missing input")
        self.assertNotIn("NoneType", row["reason"])
        self.assertNotIn("float()", row["reason"])
        self.assertIn("TBDY §7.11.5", row["reason"])

    # ------------------------------------------------------------------
    # Fix 4: Non-zero unit Live pattern in Mass Source vs Weight Combo
    # ------------------------------------------------------------------
    def test_fix4_mass_source_unit_live_pattern_missing_from_weight_combo_is_flagged(self) -> None:
        lp_rows = [
            {"Name": "G", "Type": "Dead", "SelfWtMult": "1"},
            {"Name": "Q", "Type": "Live", "SelfWtMult": "0"},
            {"Name": "Q_UNRED", "Type": "Live", "SelfWtMult": "0"},
        ]
        ms_rows = [
            {"Name": "MS1", "IsDefault": "Yes", "SourceSelf": "Yes", "SourceLoads": "Yes", "LoadPattern": "G", "Multiplier": "1"},
            {"Name": "MS1", "IsDefault": "Yes", "SourceSelf": "Yes", "SourceLoads": "Yes", "LoadPattern": "Q", "Multiplier": "0.3"},
            {"Name": "MS1", "IsDefault": "Yes", "SourceSelf": "Yes", "SourceLoads": "Yes", "LoadPattern": "Q_UNRED", "Multiplier": "1.0"},
        ]
        # Weight combo misses Q_UNRED=1.0 -> MUST detect mismatch!
        combos_missing = [
            {"Name": "SEIS_WT", "Type": "Linear Add", "LoadName": "G", "SF": "1"},
            {"Name": "SEIS_WT", "Type": "Linear Add", "LoadName": "Q", "SF": "0.3"},
        ]
        parsed_bad = _parse_mass_source(ms_rows, ["G"], ["Q", "Q_UNRED"], combos_missing, load_pattern_rows=lp_rows)
        self.assertEqual(len(parsed_bad["weight_combo_mass_source_mismatches"]), 1)
        mism = parsed_bad["weight_combo_mass_source_mismatches"][0]["mismatches"]
        self.assertIn("Q_UNRED", mism)
        self.assertEqual(mism["Q_UNRED"], {"combo_sf": 0.0, "mass_source_multiplier": 1.0})

        # Even when live_patterns list is omitted, Q_UNRED=1.0 must still be detected!
        parsed_bad_nolive = _parse_mass_source(ms_rows, ["G"], [], combos_missing, load_pattern_rows=lp_rows)
        self.assertEqual(len(parsed_bad_nolive["weight_combo_mass_source_mismatches"]), 1)
        self.assertIn("Q_UNRED", parsed_bad_nolive["weight_combo_mass_source_mismatches"][0]["mismatches"])

        # Coefficient-mode check flags TBDY_4_5_9_WEIGHT_COMBO_MASS_SOURCE_MISMATCH
        chk_coeff = _check_generic_mass_source(
            {"preflight_inputs": {"mass_source": parsed_bad, "live_patterns": ["Q", "Q_UNRED"]}},
            occupancy_class="office",
            occupancy_min_n=0.30,
        )
        self.assertEqual(chk_coeff["status"], "FAIL")
        self.assertIn("TBDY_4_5_9_WEIGHT_COMBO_MASS_SOURCE_MISMATCH", chk_coeff["reasons"])

        # Matching weight combo (G=1.0, Q=0.3, Q_UNRED=1.0) MUST pass with zero mismatches
        combos_ok = [
            {"Name": "SEIS_WT", "Type": "Linear Add", "LoadName": "G", "SF": "1"},
            {"Name": "SEIS_WT", "Type": "Linear Add", "LoadName": "Q", "SF": "0.3"},
            {"Name": "SEIS_WT", "Type": "Linear Add", "LoadName": "Q_UNRED", "SF": "1.0"},
        ]
        parsed_ok = _parse_mass_source(ms_rows, ["G"], ["Q", "Q_UNRED"], combos_ok, load_pattern_rows=lp_rows)
        self.assertEqual(parsed_ok["weight_combo_mass_source_mismatches"], [])
        self.assertTrue(parsed_ok["weight_combinations"][0]["matches_mass_source"])

    # ------------------------------------------------------------------
    # Fix 5: C11 EXCEEDANCE_NON_SEISMIC_BASIS & docs/guardrails
    # ------------------------------------------------------------------
    def test_fix5_c11_status_clarity_for_non_seismic_scwb_exceedance_vs_hold(self) -> None:
        rep = _base_f1_report()
        rep["column_axial"] = {
            "combination_plan": {
                "source": "ASSIGNED_DESIGN",
                "design_assignment": {"groups": {"ductile": ["EX_SPEC"], "gravity": ["GRAV_1"]}},
                "combinations": [
                    {"name": "GRAV_1", "force_semantics": "STATIC_SIGNED_VECTOR"},
                    {"name": "EX_SPEC", "force_semantics": "SCALAR_COMPONENT_ENVELOPE"},
                ],
            }
        }
        rep["r10_live"] = {
            "per_member": {},
            "scwb_joints": [
                {
                    "joint_id": "101",
                    "column_ids": ["1"],
                    "beam_ids": ["2"],
                    "direction": "X",
                    "low_axial_exception": {"exempt": False, "status": "NOT_A_TWO_COLUMN_JOINT"},
                    "engineer_selected_scwb": {
                        "cases": [
                            {
                                "output_case": "GRAV_1",
                                "rotation_sign": 1,
                                "sum_mrc_reference_knm": 150.0,
                                "sum_mrb_reference_knm": 200.0,
                                "normalized_reference_ratio": 0.90,
                                "reference_satisfied": False,
                                "status": "CONDITIONAL_BELOW_1_0",
                            }
                        ]
                    },
                    "status": "SCENARIO_SCWB_EVALUATED_NOT_PROVEN",
                }
            ],
        }
        c11_exc = {r["code"]: r for r in build_engineer_summary(rep)["formal_report_sections"]["executive_control_gates"]}["C11"]
        self.assertEqual(c11_exc["status"], "EXCEEDANCE_NON_SEISMIC_BASIS")
        self.assertIn("EXCEEDANCE_NON_SEISMIC_BASIS", c11_exc["note"])
        self.assertNotIn("HOLD_NON_SEISMIC_SCWB_BASIS", c11_exc["note"])

        # When scwb_below == 0 and non_seismic_governing_only == True -> HOLD_NON_SEISMIC_SCWB_BASIS
        rep["r10_live"]["scwb_joints"][0]["engineer_selected_scwb"]["cases"][0].update({
            "sum_mrc_reference_knm": 300.0,
            "normalized_reference_ratio": 1.25,
            "reference_satisfied": True,
            "status": "CONDITIONAL_SATISFIED",
        })
        c11_hold = {r["code"]: r for r in build_engineer_summary(rep)["formal_report_sections"]["executive_control_gates"]}["C11"]
        self.assertEqual(c11_hold["status"], "HOLD_NON_SEISMIC_SCWB_BASIS")
        self.assertIn("HOLD_NON_SEISMIC_SCWB_BASIS", c11_hold["note"])

    def test_h2b_stale_snapshot_mass_source_mismatch_reconciled_from_multipliers(self) -> None:
        from tbdy_next.engineering.model_audit_gate import _check_generic_mass_source

        # Simulates a pre-H2 captured snapshot where weight_combo_mass_source_mismatches was stored empty
        # even though multipliers contains a unit live pattern omitted from WGHT.
        stale_snap = {
            "preflight_inputs": {
                "dead_patterns": ["G_SELF", "G_SUPER"],
                "live_patterns": ["Q_LIVE", "Q_UNIT"],
                "load_pattern_definitions_present": True,
                "combination_rows": [
                    {"Name": "WGHT", "Type": "Linear Add", "LoadName": "G_SELF", "SF": "1.0"},
                    {"Name": "WGHT", "Type": "Linear Add", "LoadName": "G_SUPER", "SF": "1.0"},
                    {"Name": "WGHT", "Type": "Linear Add", "LoadName": "Q_LIVE", "SF": "0.3"},
                ],
                "mass_source": {
                    "dead_factor": 1.0,
                    "live_factor": 0.3,
                    "multipliers": {"G_SELF": 1.0, "G_SUPER": 1.0, "Q_LIVE": 0.3, "Q_UNIT": 1.0},
                    "weight_combo_mass_source_mismatches": [],
                },
            }
        }
        chk = _check_generic_mass_source(stale_snap, occupancy_min_n=0.30, occupancy_class="office")
        self.assertEqual(chk["status"], "FAIL")
        self.assertIn("TBDY_4_5_9_WEIGHT_COMBO_MASS_SOURCE_MISMATCH", chk["reasons"])

    def test_h2b_diaphragm_typeerror_sanitized_while_d_overstrength_preserved(self) -> None:
        src = diaphragm_building_source(with_packet=False)
        src["diaphragm_transfer_inputs"] = {
            "interfaces": {
                "Level:D1": {
                    "interface_id": "INT-1",
                    "direction": "X",
                    "load_state_id": "EQX",
                    "v_lower_kn": 100.0,
                    "v_upper_kn": 40.0,
                    "d_overstrength": 2.5,
                    "asa_each_mm2": 500.0,
                    "asb_mm2": 800.0,
                    "fyd_mpa": 435.0,
                    "mu": None,
                }
            }
        }
        inv_type_err = evaluate_building_diaphragm_transfer(src)
        r0 = inv_type_err["rows"][0]
        self.assertEqual(r0["status"], "Missing input")
        self.assertNotIn("NoneType", r0["reason"])
        self.assertNotIn("float()", r0["reason"])
        self.assertIn("TBDY", r0["reason"])

    def test_fix5_docs_header_deprecation_and_hard_guardrails(self) -> None:
        current_state = (ROOT / "docs" / "CURRENT_STATE.md").read_text(encoding="utf-8")
        first_line = current_state.splitlines()[0]
        self.assertTrue(first_line.startswith("# YENI current state checkpoint · "))
        self.assertNotIn("22 December 2026", first_line)

        handoff = (ROOT / "docs" / "context" / "WORKER_HANDOFF_20261229.md").read_text(encoding="utf-8")
        self.assertIn("SUPERSEDED DOCUMENT", handoff)

        reporting_lines = len((ROOT / "src" / "tbdy_next" / "reporting.py").read_text(encoding="utf-8").splitlines())
        self.assertLess(reporting_lines, 1400)


if __name__ == "__main__":
    unittest.main()
