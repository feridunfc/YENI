"""Phase R2 Engineer-Confirmed Remediation & Before/After Diff tests (offline, zero COM)."""
from __future__ import annotations

from http.client import HTTPConnection
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
import time
import unittest
from unittest.mock import MagicMock, patch

from tbdy_next import etabs_model_actions as ema
from tbdy_next.engineering.project_basis import (
    build_report_seed_project_basis,
    validate_and_seal_project_basis,
    verify_project_basis_record,
)
from tbdy_next.etabs_source_gateway_windows import SourceError
from tbdy_next.remediation_planner import (
    REMEDIATION_DIFF_SCHEMA,
    build_remediation_before_after_diff,
    build_remediation_plan,
)
from tbdy_next.web import WorkspaceHTTPServer, make_handler


def _verified_bblok_basis():
    return validate_and_seal_project_basis({
        "verified_by": "Eng. B-BLOK / 1001",
        "ss": 0.345,
        "s1": 0.111,
        "sds": 0.526,
        "sd1": 0.265,
        "tl_s": 6.0,
        "soil_class": "ZD",
        "dd_level": "DD-2",
        "bks": 1,
        "occupancy_class": "school_public",
        "hn_m": 19.65,
        "rx": 7.0,
        "ry": 7.0,
        "dx": 2.5,
        "dy": 2.5,
        "lambda_drift": 0.45,
        "drift_limit_class": "0.008",
        "load_pattern_roles": {
            "LC_DL": {"role": "dead", "mass_multiplier": 1.0},
            "LC_SDL": {"role": "super_dead", "mass_multiplier": 1.0},
            "LC_WDL": {"role": "wall_dead", "mass_multiplier": 1.0},
            "LC_LL": {"role": "live", "mass_multiplier": 0.6},
            "LC_DDL": {"role": "equipment_full_mass", "mass_multiplier": 1.0},
        },
    })


def _verified_tdv_basis():
    return validate_and_seal_project_basis({
        "verified_by": "Eng. TDV / 1002",
        "ss": 0.347,
        "s1": 0.120,
        "sds": 0.528,
        "sd1": 0.283,
        "tl_s": 8.0,
        "soil_class": "ZD",
        "dd_level": "DD-2",
        "bks": 3,
        "occupancy_class": "residential_office",
        "hn_m": 27.3,
        "rx": 6.0,
        "ry": 6.0,
        "dx": 2.5,
        "dy": 2.5,
        "lambda_drift": 0.45,
        "drift_limit_class": "0.008",
    })


class _Phase2FakeSap:
    def __init__(self, orig_path: Path) -> None:
        self.active_path = str(orig_path)
        self.locked = True
        self.saved_paths: list[str] = []
        self.opened_paths: list[str] = []
        self.added_patterns: list[tuple[str, int]] = []
        self.combos: dict[str, dict[str, float]] = {"WGHT": {"LC_DL": 1.0, "LC_LL": 0.3}}
        self.modal_modes: dict[str, tuple[int, int]] = {}
        self.rs_loads: dict[str, tuple[list[str], list[str], list[float], list[str], list[float]]] = {
            "SPECUSTX": (["U1", "U3"], ["TBDY_X", "TBDY_Z"], [9.81, 9.81], ["Global", "Global"], [0.0, 0.0]),
            "SPECUSTY": (["U2"], ["TBDY_Y"], [9.81], ["Global"], [0.0]),
        }
        self.written_tables: dict[str, tuple[list[str], int, list[str]]] = {}
        self.cancel_calls = 0
        self.analysis_runs = 0
        self.case_statuses: tuple[int, list[str], list[int], int] = (
            4,
            ["EQX_UST", "EQY_UST", "SPECUSTX", "SPECUSTY"],
            [4, 4, 4, 4],
            0,
        )

        self.File = MagicMock()
        self.File.Save.side_effect = self._save
        self.File.OpenFile.side_effect = self._open_file

        self.LoadPatterns = MagicMock()
        self.LoadPatterns.Add.side_effect = self._add_pattern

        self.RespCombo = MagicMock()
        self.RespCombo.Add.side_effect = self._add_combo
        self.RespCombo.SetCaseList.side_effect = self._set_combo_case
        self.RespCombo.DeleteCaseList.side_effect = self._del_combo_case
        self.RespCombo.GetCaseList.side_effect = self._get_combo_cases

        self.LoadCases = MagicMock()
        self.LoadCases.ResponseSpectrum = MagicMock()
        self.LoadCases.ResponseSpectrum.GetLoads.side_effect = self._get_rs_loads
        self.LoadCases.ResponseSpectrum.SetLoads.side_effect = self._set_rs_loads
        self.LoadCases.ModalEigen = MagicMock()
        self.LoadCases.ModalEigen.SetNumberModes.side_effect = self._set_modal_modes
        self.LoadCases.ModalRitz = MagicMock()
        self.LoadCases.ModalRitz.SetNumberModes.side_effect = self._set_modal_modes

        self.DatabaseTables = MagicMock()
        self.DatabaseTables.GetTableForEditingArray.side_effect = self._get_table
        self.DatabaseTables.SetTableForEditingArray.side_effect = self._set_table
        self.DatabaseTables.ApplyEditedTables.return_value = (0, 0, 0, 0, "", 0)
        self.DatabaseTables.CancelTableEditing.side_effect = self._cancel_table

        self.Analyze = MagicMock()
        self.Analyze.RunAnalysis.side_effect = self._run_analysis
        self.Analyze.GetCaseStatus.side_effect = lambda *_a: self.case_statuses

    def GetModelFilename(self, _full: bool = True) -> str:
        return self.active_path

    def SetPresentUnits(self, code: int) -> int:
        return 0 if code == 6 else 1

    def GetModelIsLocked(self) -> bool:
        return self.locked

    def SetModelIsLocked(self, val: bool) -> int:
        self.locked = bool(val)
        return 0

    def _save(self, path: str) -> int:
        p = Path(path) if path else Path(self.active_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"phase2-copy-" + str(len(self.saved_paths)).encode("ascii"))
        self.saved_paths.append(str(p))
        self.active_path = str(p)
        return 0

    def _open_file(self, path: str) -> int:
        self.opened_paths.append(str(path))
        self.active_path = str(path)
        return 0

    def _add_pattern(self, name: str, ptype: int, _sw: float, _add_case: bool) -> int:
        self.added_patterns.append((name, int(ptype)))
        return 0

    def _add_combo(self, name: str, _ctype: int) -> int:
        self.combos.setdefault(name, {})
        return 0

    def _set_combo_case(self, cname: str, _ctype: int, pat: str, sf: float) -> int:
        self.combos.setdefault(cname, {})[pat] = float(sf)
        return 0

    def _del_combo_case(self, cname: str, _ctype: int, pat: str) -> int:
        self.combos.get(cname, {}).pop(pat, None)
        return 0

    def _get_combo_cases(self, cname: str, *_a):
        items = list(self.combos.get(cname, {}).items())
        return (len(items), [0] * len(items), [k for k, _ in items], [v for _, v in items], 0)

    def _get_rs_loads(self, case: str, *_a):
        names, funcs, sfs, csys, angs = self.rs_loads[case]
        return (len(names), names, funcs, sfs, csys, angs, 0)

    def _set_rs_loads(self, case: str, cnt: int, names, funcs, sfs, csys, angs) -> int:
        assert cnt == len(sfs)
        self.rs_loads[case] = (list(names), list(funcs), [float(x) for x in sfs], list(csys), [float(a) for a in angs])
        return 0

    def _set_modal_modes(self, cname: str, max_m: int, min_m: int) -> int:
        self.modal_modes[cname] = (int(max_m), int(min_m))
        return 0

    def _get_table(self, key: str, *_a):
        if key == "Mass Source Definition":
            fields = ["Name", "IsDefault", "SourceSelf", "SourceLoads", "LoadPattern", "Multiplier"]
            data = [
                "MASS_ALT", "No", "No", "Yes", "SDLALT", "1",
                "", "", "", "", "LLALT", "0.3",
                "MsSrc1", "Yes", "Yes", "Yes", "LC_SDL", "1",
                "", "", "", "", "LC_LL", "0.3",
            ]
            return (1, fields, 4, data, 0)
        if key == "Load Pattern Definitions - Auto Seismic - TSC 2018":
            fields = ["Name", "XDir", "YDir", "EccRatio", "TopStory", "BotStory", "PeriodType", "Ss", "S1", "TL", "SiteClass", "R", "D", "I"]
            data = ["EXISTING_EQ", "Yes", "No", "0.05", "Roof", "Base", "Program Calc", "0.4", "0.1", "6.0", "ZC", "7", "2.5", "1"]
            return (1, fields, 1, data, 0)
        return (1, ["Name"], 0, [], 1)

    def _set_table(self, key: str, _ver: int, fields, cnt: int, data) -> int:
        self.written_tables[key] = (list(fields), int(cnt), list(data))
        return 0

    def _cancel_table(self) -> int:
        self.cancel_calls += 1
        return 0

    def _run_analysis(self) -> int:
        self.analysis_runs += 1
        self.locked = True
        return 0


class PhaseR2TableAndDiffTests(unittest.TestCase):
    def test_mass_source_and_auto_seismic_table_mergers_preserve_other_rows(self) -> None:
        fields_ms = ["Name", "IsDefault", "LoadPattern", "Multiplier"]
        existing_ms = [
            "MASS_ALT", "No", "SDLALT", "1",
            "", "", "LLALT", "0.3",
            "MASS_UST", "Yes", "SDL", "1",
            "", "", "LL", "0.3",
        ]
        cnt, flat = ema.build_mass_source_table_rows(
            fields_ms,
            existing_ms,
            mass_source_name="MASS_UST",
            pattern_multipliers={"SDL": 1.0, "WDL": 1.0, "LL": 0.6, "DDL": 1.0},
        )
        self.assertEqual(cnt, 6)  # 2 MASS_ALT + 4 MASS_UST
        self.assertIn("MASS_ALT", flat)
        self.assertIn("DDL", flat)
        self.assertIn("0.6", flat)

        with self.assertRaises(SourceError):
            ema.build_mass_source_table_rows(
                fields_ms, existing_ms, mass_source_name="UNKNOWN_MS", pattern_multipliers={"SDL": 1.0}
            )

        fields_eq = ["Name", "IsAuto", "XDir", "XDirPlusE", "XDirMinusE", "YDir", "YDirPlusE", "YDirMinusE", "EccRatio", "TopStory", "BotStory", "OverStory", "OverDiaph", "OverEcc", "PeriodType", "CtAndX", "UserT", "Ss", "S1", "TL", "SiteClass", "R", "D", "I"]
        existing_eq = ["OLD_EQ", "No", "Yes", "No", "No", "No", "No", "No", "0.05", "S10", "Base", "", "", "", "Program Calc", "", "", "0.3", "0.1", "6.0", "ZC", "7", "2.5", "1"]
        cnt_eq, flat_eq = ema.build_auto_seismic_tsc2018_rows(
            fields_eq,
            existing_eq,
            specs=[
                {"name": "EQX_UST", "axis": "X", "top_story": "900", "bot_story": "100", "ss": 0.347, "s1": 0.12, "tl_s": 8.0, "site_class": "ZD", "r": 6.0, "d": 2.5, "i_factor": 1.0},
                {"name": "EQY_UST", "axis": "Y", "top_story": "900", "bot_story": "100", "ss": 0.347, "s1": 0.12, "tl_s": 8.0, "site_class": "ZD", "r": 6.0, "d": 2.5, "i_factor": 1.0},
            ],
        )
        self.assertEqual(cnt_eq, 3)
        self.assertIn("OLD_EQ", flat_eq)
        self.assertIn("EQX_UST", flat_eq)
        self.assertIn("EQY_UST", flat_eq)

        # P0-1 regression: partial pattern update on 14-column live v23.3.2 Mass Source MUST preserve LC_SDL & LC_WDL
        live_ms_fields = ["Name", "IsDefault", "IncLateral", "IncVertical", "LumpMass", "SourceSelf", "SourceAdded", "SourceLoads", "MoveMass", "RatioX", "RatioY", "LoadPattern", "Multiplier", "GUID"]
        live_ms_data = [
            "MsSrc1", "Yes", "Yes", "Yes", "Yes", "Yes", "No", "Yes", "No", "", "", "LC_SDL", "1", "guid-ms-1",
            "MsSrc1", "", "", "", "", "", "", "", "", "", "", "LC_WDL", "1", "",
            "MsSrc1", "", "", "", "", "", "", "", "", "", "", "LC_LL", "0.3", "",
            "MsSrc1", "", "", "", "", "", "", "", "", "", "", "LC_DDL", "1", "",
        ]
        cnt_live, flat_live = ema.build_mass_source_table_rows(
            live_ms_fields,
            live_ms_data,
            mass_source_name="MsSrc1",
            pattern_multipliers={"LC_DDL": 1.0, "LC_LL": 0.6},
        )
        self.assertEqual(cnt_live, 4)
        self.assertIn("LC_SDL", flat_live)
        self.assertIn("LC_WDL", flat_live)
        self.assertIn("0.6", flat_live)
        # Continuation rows retain Name='MsSrc1' and clear GUID
        ncols_live = len(live_ms_fields)
        self.assertEqual(flat_live[0], "MsSrc1")
        self.assertEqual(flat_live[ncols_live - 1], "guid-ms-1")
        self.assertEqual(flat_live[ncols_live], "MsSrc1")
        self.assertEqual(flat_live[2 * ncols_live - 1], "")

        # P0-3 regression: missing canonical TSC 2018 column fails closed
        with self.assertRaises(SourceError) as ctx_col:
            ema.build_auto_seismic_tsc2018_rows(
                ["Name", "XDir", "YDir"],
                [],
                specs=[{"name": "EQX", "axis": "X", "top_story": "R", "bot_story": "B", "ss": 0.3, "s1": 0.1, "tl_s": 6.0, "site_class": "ZD", "r": 6.0, "d": 2.5, "i_factor": 1.0}],
            )
        self.assertIn("AUTO_SEISMIC_TSC2018_SCHEMA_MISSING_COLUMNS", str(ctx_col.exception))

    def test_p0_placeholder_verified_by_and_auto_seismic_specs_required(self) -> None:
        # P0-2: placeholder verified_by rejected fail-closed
        with self.assertRaises(ValueError) as ctx_ph:
            validate_and_seal_project_basis({
                "verified_by": "REPORT_SEED_PENDING_UI_CONFIRMATION",
                "sds": 0.526, "soil_class": "ZD", "bks": 1, "occupancy_class": "school_public",
                "hn_m": 19.65, "rx": 7.0, "ry": 7.0, "dx": 2.5, "dy": 2.5, "lambda_drift": 0.45,
            })
        self.assertIn("PROJECT_BASIS_PLACEHOLDER_VERIFIED_BY_FORBIDDEN", str(ctx_ph.exception))

        seed = build_report_seed_project_basis(
            {
                "ss": 0.347, "s1": 0.120, "sds": 0.528, "sd1": 0.283, "tl_s": 8.0,
                "soil_class": "ZD", "dd_level": "DD-2", "bks": 3, "occupancy_class": "residential_office",
                "hn_m": 27.3, "rx": 6.0, "ry": 6.0, "dx": 2.5, "dy": 2.5, "lambda_drift": 0.45,
            },
            source_report="TDV_HESAP_RAPORU_R3.docx",
        )
        self.assertEqual(seed["basis_status"], "REPORT_SEED_UNVERIFIED")
        self.assertFalse(seed["verified"])
        with self.assertRaises(ValueError):
            verify_project_basis_record(seed)

        # P0-3: Auto Seismic stays ready_for_apply=False without explicit story-split specs even when basis is verified
        tdv_audit = {
            "gate_decision": "HOLD_MISSING_INPUT",
            "checks": [
                {"id": "spectrum_axis_and_scaling", "status": "HOLD", "reasons": ["EQUIVALENT_STATIC_REFERENCE_CASE_ABSENT"], "details": {}}
            ],
        }
        plan_seed = build_remediation_plan(tdv_audit, project_basis=seed)
        self.assertFalse(plan_seed["basis_confirmation"]["verified"])
        self.assertFalse(plan_seed["phase2_engineer_decisions"][0]["ready_for_apply"])

        plan_no_specs = build_remediation_plan(tdv_audit, project_basis=_verified_tdv_basis())
        d_no = plan_no_specs["phase2_engineer_decisions"][0]
        self.assertFalse(d_no["ready_for_apply"])
        self.assertIn("AUTO_SEISMIC_STORY_SPLIT_AND_SPECS_REQUIRED", d_no["missing_prerequisites"])

        plan_with_specs = build_remediation_plan(
            tdv_audit,
            project_basis=_verified_tdv_basis(),
            auto_seismic_specs=[{"name": "EQX_UST", "axis": "X", "top_story": "900", "bot_story": "100", "spectrum_case": "SPECUSTX"}],
        )
        self.assertTrue(plan_with_specs["phase2_engineer_decisions"][0]["ready_for_apply"])

    def test_p0_active_model_strict_verify_and_required_cases_status(self) -> None:
        with TemporaryDirectory() as tmp:
            orig = Path(tmp) / "Orig.EDB"
            orig.write_bytes(b"orig")
            copy_p = Path(tmp) / "Copy.EDB"
            sap = _Phase2FakeSap(orig)

            # Tuple return from GetModelFilename works
            sap.GetModelFilename = lambda *_a: (str(copy_p), 0)
            ema._verify_active_model_matches(sap, copy_p, strict=True)

            # Missing/empty GetModelFilename fails closed under strict=True
            sap.GetModelFilename = lambda *_a: ""
            with self.assertRaises(SourceError) as ctx_empty:
                ema._verify_active_model_matches(sap, copy_p, strict=True)
            self.assertIn("ETABS_ACTIVE_MODEL_UNVERIFIABLE_AFTER_SAVE", str(ctx_empty.exception))

            # Dormant unrun cases (status=1) do NOT fail when scoped to required_cases
            sap.case_statuses = (4, ["EQX_UST", "SPECUSTX", "LC_S", "~Chinese"], [4, 4, 1, 1], 0)
            cs = ema._verify_finished_case_statuses(sap, required_cases=["EQX_UST", "SPECUSTX"])
            self.assertEqual(cs["not_finished_cases"], [])
            self.assertEqual(cs["finished_count"], 2)

            # Unrecognizable ABI fails closed
            sap.Analyze.GetCaseStatus.side_effect = lambda *_a: "bad-abi"
            with self.assertRaises(SourceError) as ctx_abi:
                ema._verify_finished_case_statuses(sap, required_cases=["EQX_UST"])
            self.assertIn("ETABS_GET_CASE_STATUS_ABI_UNKNOWN", str(ctx_abi.exception))

            # Missing File.OpenFile fails closed on restore
            sap.File.OpenFile = None
            with self.assertRaises(SourceError) as ctx_rst:
                ema._restore_original_model(sap, orig)
            self.assertIn("ETABS_RESTORE_ORIGINAL_MODEL_API_MISSING", str(ctx_rst.exception))

            # OpenFile returning 0 without actually switching active filename fails closed
            sap_bad = _Phase2FakeSap(orig)
            sap_bad.File.OpenFile = MagicMock(return_value=0)
            sap_bad.active_path = str(copy_p)
            with self.assertRaises(SourceError) as ctx_bad:
                ema._restore_original_model(sap_bad, orig)
            self.assertIn("ETABS_ACTIVE_MODEL_NOT_COPY_AFTER_SAVE", str(ctx_bad.exception))

    def test_phase2_plan_readiness_and_before_after_diff(self) -> None:
        before = {
            "run_id": "RUN-" + "1" * 32,
            "model": "B-BLOK_Revised.EDB",
            "provenance": {"input_sha256": "a" * 64},
            "preflight_model_audit": {
                "gate_decision": "REJECTED_MODEL_DEFECT",
                "status_counts": {"PASS": 6, "FAIL": 1},
                "checks": [
                    {
                        "id": "load_patterns_and_cases",
                        "status": "FAIL",
                        "reasons": ["TBDY_4_5_9_WEIGHT_COMBO_MASS_SOURCE_MISMATCH"],
                        "details": {"weight_combo_mass_source_mismatches": [{"combo": "WGHT", "mismatched_patterns": {"LC_DDL": {"combo_sf": 0.0, "mass_source_multiplier": 1.0}}}]},
                    },
                    {"id": "combination_book", "status": "PASS", "reasons": [], "details": {}},
                ],
            },
            "formal_report_sections": {
                "executive_control_gates": [
                    {"code": "C03", "control_en": "Base Shear", "status": "WITHIN_LIMIT", "exceedances": 0, "held": 0},
                    {"code": "C07", "control_en": "Columns", "status": "EXCEEDANCE", "exceedances": 107, "held": 153},
                ]
            },
        }
        after = {
            "run_id": "RUN-" + "2" * 32,
            "model": "B-BLOK_Revised_P2Copy.EDB",
            "provenance": {"input_sha256": "b" * 64},
            "preflight_model_audit": {
                "gate_decision": "QUALIFIED_FOR_CALCULATION",
                "status_counts": {"PASS": 7},
                "checks": [
                    {"id": "load_patterns_and_cases", "status": "PASS", "reasons": [], "details": {}},
                    {"id": "combination_book", "status": "PASS", "reasons": [], "details": {}},
                ],
            },
            "formal_report_sections": {
                "executive_control_gates": [
                    {"code": "C03", "control_en": "Base Shear", "status": "WITHIN_LIMIT", "exceedances": 0, "held": 0},
                    {"code": "C07", "control_en": "Columns", "status": "EXCEEDANCE", "exceedances": 112, "held": 153},
                ]
            },
        }

        plan_unverified = build_remediation_plan(before, summary=before)
        p2_u = {d["id"]: d for d in plan_unverified["phase2_engineer_decisions"]}
        self.assertFalse(p2_u["wght_mass_source_alignment"]["ready_for_apply"])
        self.assertIn("ENGINEER_VERIFIED_PROJECT_BASIS_REQUIRED", p2_u["wght_mass_source_alignment"]["missing_prerequisites"])

        plan_ready = build_remediation_plan(before, project_basis=_verified_bblok_basis(), summary=before)
        p2_r = {d["id"]: d for d in plan_ready["phase2_engineer_decisions"]}
        self.assertTrue(p2_r["wght_mass_source_alignment"]["ready_for_apply"])
        self.assertEqual(p2_r["wght_mass_source_alignment"]["proposed_pattern_multipliers"]["LC_DDL"], 1.0)
        self.assertEqual(p2_r["wght_mass_source_alignment"]["proposed_pattern_multipliers"]["LC_LL"], 0.6)

        diff = build_remediation_before_after_diff(before, after)
        self.assertEqual(diff["schema"], REMEDIATION_DIFF_SCHEMA)
        self.assertTrue(diff["distinct_source_identity"])
        self.assertEqual(diff["preflight_g1_diff"]["gate_before"], "REJECTED_MODEL_DEFECT")
        self.assertEqual(diff["preflight_g1_diff"]["gate_after"], "QUALIFIED_FOR_CALCULATION")
        self.assertEqual(diff["preflight_g1_diff"]["improved_checks"], ["load_patterns_and_cases"])
        self.assertEqual(diff["physical_controls_shifted"], ["C07"])
        self.assertEqual(diff["formal_compliance"], "NOT_PROVEN")
        self.assertEqual(diff["engineering_release"], "NOT_READY")


class PhaseR2ExecutorTests(unittest.TestCase):
    def test_phase2_bblok_wght_mass_and_fail_closed_guards(self) -> None:
        with TemporaryDirectory() as tmp:
            orig = Path(tmp) / "B-BLOK_Revised.EDB"
            orig.write_bytes(b"bblok-immutable-original")
            copy_edb = Path(tmp) / "B-BLOK_MassFixed.EDB"
            sap = _Phase2FakeSap(orig)
            basis = _verified_bblok_basis()

            # Unverified basis rejected
            with self.assertRaises(SourceError) as ctx_unv:
                ema.execute_phase2_remediation_on_copy(
                    sap,
                    save_as=copy_edb,
                    selected_actions=["wght_mass_source_alignment"],
                    project_basis={"basis_status": "UNVERIFIED_HINTS_ONLY"},
                    action_configs={"wght_mass_source_alignment": {"direction": "align_both_to_basis", "pattern_multipliers": {"LC_DDL": 1.0}}},
                )
            self.assertIn("PHASE2_REQUIRES_ENGINEER_VERIFIED_PROJECT_BASIS", str(ctx_unv.exception))

            # Auto seismic without run_analysis=True rejected (no HOLD->FAIL trap)
            with self.assertRaises(SourceError) as ctx_noan:
                ema.execute_phase2_remediation_on_copy(
                    sap,
                    save_as=copy_edb,
                    selected_actions=["equivalent_static_auto_seismic_v08"],
                    project_basis=basis,
                    action_configs={"equivalent_static_auto_seismic_v08": {"specs": [{"name": "EQX", "axis": "X", "top_story": "R", "bot_story": "B"}]}},
                    run_analysis=False,
                )
            self.assertIn("AUTO_SEISMIC_REQUIRES_ATOMIC_ANALYSIS_AND_V08", str(ctx_noan.exception))

            # Combo book & modal rejected when already PASS
            with self.assertRaises(SourceError) as ctx_cb:
                ema.execute_phase2_remediation_on_copy(
                    sap,
                    save_as=copy_edb,
                    selected_actions=["missing_combination_families"],
                    project_basis=basis,
                    action_configs={"missing_combination_families": {"combinations": [{"name": "C1", "items": [{"case_or_combo": "DL", "sf": 1.4}]}]}},
                    preflight_gate_statuses={"combination_book": "PASS"},
                )
            self.assertIn("COMBO_BOOK_ALREADY_PASS_DO_NOT_MUTATE", str(ctx_cb.exception))

            with self.assertRaises(SourceError) as ctx_mod:
                ema.execute_phase2_remediation_on_copy(
                    sap,
                    save_as=copy_edb,
                    selected_actions=["modal_max_modes_increase"],
                    project_basis=basis,
                    action_configs={"modal_max_modes_increase": {"cases": [{"case": "Modal", "max_modes": 120}]}},
                    preflight_gate_statuses={"modal_mass_participation": "PASS"},
                )
            self.assertIn("MODAL_ALREADY_PASS_DO_NOT_MUTATE", str(ctx_mod.exception))

            # Live pattern multiplier mismatching verified project_basis n_live (0.6 vs 0.3) fails closed
            with self.assertRaises(SourceError) as ctx_nlive:
                ema.execute_phase2_remediation_on_copy(
                    sap,
                    save_as=copy_edb,
                    selected_actions=["wght_mass_source_alignment"],
                    project_basis=basis,
                    action_configs={
                        "wght_mass_source_alignment": {
                            "direction": "align_wght_to_basis",
                            "pattern_multipliers": {"LC_DDL": 1.0, "LC_LL": 0.3},
                        }
                    },
                )
            self.assertIn("WGHT_MASS_LIVE_MULTIPLIER_BASIS_MISMATCH", str(ctx_nlive.exception))

            # Valid B-BLOK align_both_to_basis
            receipt = ema.execute_phase2_remediation_on_copy(
                sap,
                save_as=copy_edb,
                selected_actions=["wght_mass_source_alignment"],
                project_basis=basis,
                action_configs={
                    "wght_mass_source_alignment": {
                        "direction": "align_both_to_basis",
                        "weight_combo_name": "WGHT",
                        "mass_source_name": "MsSrc1",
                        "pattern_multipliers": {"LC_DL": 1.0, "LC_SDL": 1.0, "LC_WDL": 1.0, "LC_LL": 0.6, "LC_DDL": 1.0},
                    }
                },
                run_analysis=True,
                restore_original_open=True,
            )
            self.assertEqual(receipt["schema"], ema.PHASE2_REMEDIATION_RECEIPT_SCHEMA)
            self.assertEqual(receipt["status"], "PHASE2_REMEDIATION_APPLIED_AND_ANALYZED")
            self.assertTrue(receipt["original_model_restored"])
            self.assertEqual(receipt["original_edb_sha256_before"], receipt["original_edb_sha256_after"])
            self.assertEqual(sap.combos["WGHT"]["LC_DDL"], 1.0)
            self.assertEqual(sap.combos["WGHT"]["LC_LL"], 0.6)
            self.assertIn("MASS_ALT", sap.written_tables["Mass Source Definition"][2])
            self.assertEqual(sap.opened_paths[-1], str(orig))

    def test_phase2_tdv_auto_seismic_atomic_v08_and_single_beta_stamp(self) -> None:
        with TemporaryDirectory() as tmp:
            orig = Path(tmp) / "TDV_RV17_G1FIX.EDB"
            orig.write_bytes(b"tdv-immutable-original")
            copy_eq = Path(tmp) / "TDV_AutoSeismic.EDB"
            sap = _Phase2FakeSap(orig)
            basis = _verified_tdv_basis()

            br_tables = {
                "tables": {
                    "Base Reactions": {
                        "rows": [
                            {"OutputCase": "EQX_UST", "StepType": "", "FX": -12000.0, "FY": 0.0},
                            {"OutputCase": "EQY_UST", "StepType": "", "FX": 0.0, "FY": -12000.0},
                            {"OutputCase": "SPECUSTX", "StepType": "Max", "FX": 9000.0, "FY": 0.0},
                            {"OutputCase": "SPECUSTY", "StepType": "Max", "FX": 0.0, "FY": 11000.0},
                        ]
                    }
                }
            }
            with patch.object(ema, "capture", return_value=br_tables):
                receipt = ema.execute_phase2_remediation_on_copy(
                    sap,
                    save_as=copy_eq,
                    selected_actions=["equivalent_static_auto_seismic_v08"],
                    project_basis=basis,
                    action_configs={
                        "equivalent_static_auto_seismic_v08": {
                            "gamma_e_irregular": True,
                            "specs": [
                                {"name": "EQX_UST", "axis": "X", "top_story": "900", "bot_story": "100", "spectrum_case": "SPECUSTX"},
                                {"name": "EQY_UST", "axis": "Y", "top_story": "900", "bot_story": "100", "spectrum_case": "SPECUSTY"},
                            ],
                        }
                    },
                    run_analysis=True,
                    restore_original_open=True,
                )
            self.assertEqual(receipt["status"], "PHASE2_REMEDIATION_APPLIED_AND_ANALYZED")
            self.assertEqual(len(receipt["v08_post_analysis"]), 2)
            # X: 0.90*12000/9000 = 1.20 -> scaling required; Y: 0.90*12000/11000 < 1 -> beta = 1.0
            self.assertAlmostEqual(receipt["v08_post_analysis"][0]["beta"], 1.20, places=4)
            self.assertTrue(receipt["v08_post_analysis"][0]["scaling_required"])
            self.assertAlmostEqual(receipt["v08_post_analysis"][1]["beta"], 1.0, places=4)
            self.assertIn("EXISTING_EQ", sap.written_tables["Load Pattern Definitions - Auto Seismic - TSC 2018"][2])

            # Single-application beta scaling writes stamp and blocks second attempt
            copy_beta1 = Path(tmp) / "TDV_Beta1.EDB"
            rec_b = ema.execute_phase2_remediation_on_copy(
                sap,
                save_as=copy_beta1,
                selected_actions=["beta_scaling_single_application"],
                project_basis=basis,
                action_configs={
                    "beta_scaling_single_application": {
                        "pairs": [{"axis": "X", "spectrum_case": "SPECUSTX", "static_case": "EQX_UST", "beta": 1.20}]
                    }
                },
                run_analysis=False,
                restore_original_open=True,
            )
            self.assertTrue(Path(rec_b["beta_stamp_file"]).is_file())
            # U1 scaled, U3 untouched
            self.assertAlmostEqual(sap.rs_loads["SPECUSTX"][2][0], 11.772, places=3)
            self.assertAlmostEqual(sap.rs_loads["SPECUSTX"][2][1], 9.81, places=6)

            # Attempting a second beta scaling from the stamped copy must abort
            sap2 = _Phase2FakeSap(copy_beta1)
            with self.assertRaises(SourceError) as ctx_dbl:
                ema.execute_phase2_remediation_on_copy(
                    sap2,
                    save_as=Path(tmp) / "TDV_Beta2.EDB",
                    selected_actions=["beta_scaling_single_application"],
                    project_basis=basis,
                    action_configs={
                        "beta_scaling_single_application": {
                            "pairs": [{"axis": "X", "spectrum_case": "SPECUSTX", "static_case": "EQX_UST", "beta": 1.20}]
                        }
                    },
                    run_analysis=False,
                )
            self.assertIn("BETA_ALREADY_APPLIED_ON_COPY_ABORT", str(ctx_dbl.exception))

            # Unfinished case status fails closed and restores original
            sap_inc = _Phase2FakeSap(orig)
            sap_inc.case_statuses = (2, ["EQX_UST", "SPECUSTX"], [4, 2], 0)
            with self.assertRaises(SourceError) as ctx_inc:
                ema.execute_phase2_remediation_on_copy(
                    sap_inc,
                    save_as=Path(tmp) / "TDV_Incomplete.EDB",
                    selected_actions=["wght_mass_source_alignment"],
                    project_basis=basis,
                    action_configs={
                        "wght_mass_source_alignment": {
                            "direction": "align_wght_to_basis",
                            "pattern_multipliers": {"LC_DL": 1.0},
                        }
                    },
                    run_analysis=True,
                    restore_original_open=True,
                )
            self.assertIn("ETABS_ANALYSIS_INCOMPLETE_CASES", str(ctx_inc.exception))
            self.assertEqual(sap_inc.opened_paths[-1], str(orig))


class PhaseR2WebEndpointsTests(unittest.TestCase):
    def test_web_phase2_apply_guards_busy_lock_and_ui_markers(self) -> None:
        with TemporaryDirectory() as tmp:
            out_root = Path(tmp) / "receipts"
            out_root.mkdir()
            copy_path = Path(tmp) / "B-BLOK_Phase2Web.EDB"
            basis = _verified_bblok_basis()
            gate = Event()
            started = Event()

            def _fake_p2(**kwargs):
                started.set()
                gate.wait(timeout=3.0)
                return {
                    "schema": ema.PHASE2_REMEDIATION_RECEIPT_SCHEMA,
                    "status": "PHASE2_REMEDIATION_APPLIED_AND_ANALYZED",
                    "copy_edb_sha256": "c" * 64,
                    "original_model_restored": True,
                    "selected_actions": kwargs["selected_actions"],
                    "formal_compliance": "NOT_PROVEN",
                    "engineering_release": "NOT_READY",
                }

            handler_cls = make_handler(out_root, remediation_phase2_executor=_fake_p2)
            server = WorkspaceHTTPServer(("127.0.0.1", 0), handler_cls)
            port = server.server_port
            srv_thread = Thread(target=server.serve_forever, daemon=True)
            srv_thread.start()
            try:
                def _post(path: str, payload: dict, extra_headers: dict | None = None):
                    conn = HTTPConnection("127.0.0.1", port, timeout=5)
                    raw = json.dumps(payload).encode("utf-8")
                    hdrs = {
                        "Host": f"127.0.0.1:{port}",
                        "Origin": f"http://127.0.0.1:{port}",
                        "Content-Type": "application/json",
                        "Content-Length": str(len(raw)),
                    }
                    if extra_headers:
                        hdrs.update(extra_headers)
                    conn.request("POST", path, body=raw, headers=hdrs)
                    resp = conn.getresponse()
                    body = json.loads(resp.read().decode("utf-8"))
                    conn.close()
                    return resp.status, body

                def _get(path: str):
                    conn = HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request("GET", path, headers={"Host": f"127.0.0.1:{port}"})
                    resp = conn.getresponse()
                    raw = resp.read()
                    conn.close()
                    return resp.status, raw

                # 1. Cross-origin denied
                st, b = _post(
                    "/api/remediation-apply-phase2",
                    {"save_as": str(copy_path), "selected_actions": ["wght_mass_source_alignment"], "project_basis": basis},
                    extra_headers={"Origin": "http://evil.example"},
                )
                self.assertEqual(st, 403)

                # 2. Missing/unverified project basis rejected
                st, b = _post(
                    "/api/remediation-apply-phase2",
                    {"save_as": str(copy_path), "selected_actions": ["wght_mass_source_alignment"]},
                )
                self.assertEqual(st, 422)
                self.assertIn("PHASE2_REQUIRES_ENGINEER_VERIFIED_PROJECT_BASIS", b["reason"])

                # 3. Auto seismic without run_analysis rejected
                st, b = _post(
                    "/api/remediation-apply-phase2",
                    {
                        "save_as": str(copy_path),
                        "selected_actions": ["equivalent_static_auto_seismic_v08"],
                        "project_basis": basis,
                        "run_analysis": False,
                    },
                )
                self.assertEqual(st, 422)
                self.assertEqual(b["reason"], "AUTO_SEISMIC_REQUIRES_ATOMIC_ANALYSIS_AND_V08")

                # 4. Valid async Phase 2 apply -> 202 Accepted (REM2-...), concurrent -> 409
                st1, b1 = _post(
                    "/api/remediation-apply-phase2",
                    {
                        "save_as": str(copy_path),
                        "selected_actions": ["wght_mass_source_alignment"],
                        "project_basis": basis,
                        "action_configs": {"wght_mass_source_alignment": {"direction": "align_both_to_basis", "pattern_multipliers": {"LC_DDL": 1.0}}},
                    },
                )
                self.assertEqual(st1, 202)
                job_id = b1["job_id"]
                self.assertTrue(job_id.startswith("REM2-"))
                self.assertTrue(started.wait(timeout=2.0))

                st_busy, b_busy = _post(
                    "/api/remediation-apply-phase2",
                    {
                        "save_as": str(Path(tmp) / "Busy.EDB"),
                        "selected_actions": ["wght_mass_source_alignment"],
                        "project_basis": basis,
                    },
                )
                self.assertEqual(st_busy, 409)
                self.assertEqual(b_busy["reason"], "ETABS_SESSION_BUSY")

                gate.set()
                jbody = None
                for _ in range(30):
                    jst, jraw = _get(f"/api/remediation-job?job_id={job_id}")
                    self.assertEqual(jst, 200)
                    jbody = json.loads(jraw.decode("utf-8"))
                    if jbody["status"] != "RUNNING":
                        break
                    time.sleep(0.05)
                self.assertEqual(jbody["status"], "COMPLETED")
                self.assertEqual(jbody["formal_compliance"], "NOT_PROVEN")
                self.assertEqual(jbody["engineering_release"], "NOT_READY")

                # 5. P1 guards: client cannot fabricate FAIL to unlock combo book, and restore_original_open=False rejected
                st_cb, b_cb = _post(
                    "/api/remediation-apply-phase2",
                    {
                        "save_as": str(Path(tmp) / "ComboBypass.EDB"),
                        "selected_actions": ["missing_combination_families"],
                        "project_basis": basis,
                        "preflight_gate_statuses": {"combination_book": "FAIL"},
                    },
                )
                self.assertEqual(st_cb, 422)
                self.assertEqual(b_cb["reason"], "COMBO_BOOK_REQUIRES_SERVER_VERIFIED_FAIL_GATE")

                st_nr, b_nr = _post(
                    "/api/remediation-apply-phase2",
                    {
                        "save_as": str(Path(tmp) / "NoRestore.EDB"),
                        "selected_actions": ["wght_mass_source_alignment"],
                        "project_basis": basis,
                        "restore_original_open": False,
                    },
                )
                self.assertEqual(st_nr, 422)
                self.assertEqual(b_nr["reason"], "RESTORE_ORIGINAL_MODEL_REQUIRED_IN_WEB")

                # 6. Diff endpoint rejects invalid run IDs
                dst, draw = _get("/api/remediation-diff?before_run_id=BAD&after_run_id=BAD")
                self.assertEqual(dst, 400)

                # 6. Workspace HTML exposes Phase 2 & Diff UI controls
                hst, hraw = _get("/")
                self.assertEqual(hst, 200)
                html = hraw.decode("utf-8")
                for marker in (
                    'id="deskRemMassDir"',
                    'id="deskRemRunAnalysis"',
                    'id="deskApplyPhase2Remediation"',
                    'id="deskDiffAfterRunId"',
                    'id="deskCompareRunsBtn"',
                ):
                    self.assertIn(marker, html)
            finally:
                gate.set()
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
