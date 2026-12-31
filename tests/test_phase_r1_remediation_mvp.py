"""Phase R1 Safe Model Remediation MVP unit & integration tests (offline, zero COM)."""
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
    extract_runner_inputs_from_project_basis,
    infer_project_basis_hints,
    validate_and_seal_project_basis,
    verify_project_basis_record,
)
from tbdy_next.etabs_source_gateway_windows import SourceError
from tbdy_next.remediation_planner import (
    REMEDIATION_PLAN_SCHEMA,
    build_remediation_plan,
)
from tbdy_next.web import WorkspaceHTTPServer, make_handler


def _sample_basis_kwargs(**overrides):
    base = {
        "verified_by": "Eng. Test / 12345",
        "ss": 0.345,
        "s1": 0.111,
        "sds": 0.526,
        "sd1": 0.265,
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
    }
    base.update(overrides)
    return base


class _MvpFakeSap:
    """Deterministic fake SapModel covering PropArea, PropFrame, AreaObj, RS, SectionCuts, Save/OpenFile."""

    def __init__(self, orig_path: Path) -> None:
        self.active_path = str(orig_path)
        self.locked = True
        self.saved_paths: list[str] = []
        self.opened_paths: list[str] = []
        self.deleted_area_overrides: list[str] = []
        self.cancel_table_calls = 0
        self.analysis_runs = 0
        self.run_analysis_rc = 0
        self.lock_after_analysis = True
        self.apply_edited_return = (0, 0, 0, 0, "", 0)

        self.area_mods: dict[str, list[float]] = {
            "Wall_40cm": [1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.25, 1.25],
        }
        self.frame_mods: dict[str, list[float]] = {
            "C60x60": [1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.15, 1.15],
            "B30x60": [1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.05, 1.05],
        }
        self.rs_ecc: dict[str, float] = {
            "SPECUSTX": 0.0,
            "SPECUSTY": 0.0,
            "SPECALTX": 0.0,
            "SPECALTY": 0.0,
        }

        self.File = MagicMock()
        self.File.Save.side_effect = self._save
        self.File.OpenFile.side_effect = self._open_file

        self.PropArea = MagicMock()
        self.PropArea.GetModifiers.side_effect = lambda name: (list(self.area_mods[name]), 0)
        self.PropArea.SetModifiers.side_effect = self._set_area_mods

        self.PropFrame = MagicMock()
        self.PropFrame.GetModifiers.side_effect = lambda name: (list(self.frame_mods[name]), 0)
        self.PropFrame.SetModifiers.side_effect = self._set_frame_mods

        self.AreaObj = MagicMock()
        self.AreaObj.DeleteModifiers.side_effect = self._del_area_override

        self.LoadCases = MagicMock()
        self.LoadCases.ResponseSpectrum = MagicMock()
        self.LoadCases.ResponseSpectrum.GetEccentricity.side_effect = lambda c: (self.rs_ecc[c], 0)
        self.LoadCases.ResponseSpectrum.SetEccentricity.side_effect = self._set_rs_ecc

        self.DatabaseTables = MagicMock()
        self.DatabaseTables.GetTableForEditingArray.return_value = (
            1,
            ["Name", "DefinedBy", "Group", "ResultType", "ResultLoc"],
            1,
            ["EXISTING_USER_CUT", "Group", "All", "Analysis", "Default"],
            0,
        )
        self.DatabaseTables.SetTableForEditingArray.return_value = 0
        self.DatabaseTables.ApplyEditedTables.side_effect = lambda *a, **k: self.apply_edited_return
        self.DatabaseTables.CancelTableEditing.side_effect = self._cancel_table

        self.Analyze = MagicMock()
        self.Analyze.RunAnalysis.side_effect = self._run_analysis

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
        p.write_bytes(b"fake-copy-edb-bytes-" + str(len(self.saved_paths)).encode("ascii"))
        self.saved_paths.append(str(p))
        self.active_path = str(p)
        return 0

    def _open_file(self, path: str) -> int:
        self.opened_paths.append(str(path))
        self.active_path = str(path)
        return 0

    def _set_area_mods(self, name: str, mods: list[float]) -> int:
        self.area_mods[name] = [float(x) for x in mods]
        return 0

    def _set_frame_mods(self, name: str, mods: list[float]) -> int:
        self.frame_mods[name] = [float(x) for x in mods]
        return 0

    def _del_area_override(self, uid: str) -> int:
        self.deleted_area_overrides.append(uid)
        return 0

    def _set_rs_ecc(self, case: str, val: float) -> int:
        self.rs_ecc[case] = float(val)
        return 0

    def _cancel_table(self) -> int:
        self.cancel_table_calls += 1
        return 0

    def _run_analysis(self) -> int:
        self.analysis_runs += 1
        if self.lock_after_analysis:
            self.locked = True
        return self.run_analysis_rc


class PhaseR1ProjectBasisAndPlannerTests(unittest.TestCase):
    def test_project_basis_optional_tl_and_load_pattern_roles(self) -> None:
        sealed = validate_and_seal_project_basis(
            _sample_basis_kwargs(
                tl_s=8.0,
                load_pattern_roles={
                    "LC_DDL": {"role": "equipment_full_mass", "mass_multiplier": 1.0, "note": "MEP equipment"},
                    "LC_LL": {"role": "live", "mass_multiplier": 0.6},
                },
            )
        )
        verified = verify_project_basis_record(sealed)
        self.assertEqual(verified["project_parameters"]["TL"], 8.0)
        self.assertEqual(verified["project_parameters"]["n_live"], 0.6)
        self.assertEqual(
            verified["project_parameters"]["load_pattern_roles"]["LC_DDL"]["role"],
            "equipment_full_mass",
        )
        runner_in = extract_runner_inputs_from_project_basis(verified)
        self.assertEqual(runner_in["drift_basis"]["TL"], 8.0)
        self.assertIn("LC_DDL", runner_in["drift_basis"]["load_pattern_roles"])

        # Omitted optional fields remain absent (backward-compatible)
        minimal = validate_and_seal_project_basis(_sample_basis_kwargs())
        self.assertNotIn("TL", minimal["project_parameters"])
        self.assertNotIn("load_pattern_roles", minimal["project_parameters"])

        # Invalid values fail closed
        with self.assertRaises(ValueError):
            validate_and_seal_project_basis(_sample_basis_kwargs(tl_s=0.5))
        with self.assertRaises(ValueError):
            validate_and_seal_project_basis(_sample_basis_kwargs(load_pattern_roles={"LC_DDL": {"role": "bogus"}}))
        with self.assertRaises(ValueError):
            validate_and_seal_project_basis(
                _sample_basis_kwargs(load_pattern_roles={"LC_DDL": {"role": "dead", "mass_multiplier": 3.5}})
            )

        # Hints surface default DD-2 as unverified
        hints = infer_project_basis_hints({})
        self.assertEqual(hints["fields"]["dd_level"]["value"], "DD-2")
        self.assertFalse(hints["fields"]["dd_level"]["verified"])

    def test_remediation_planner_override_guard_phase2_and_unchanged_physical(self) -> None:
        audit = {
            "profile_id": "YENI_TEMPLATE_V1",
            "mode": "MODE_A",
            "scope": "upper",
            "gate_decision": "REJECTED_MODEL_DEFECT",
            "eligible_for_calculation": False,
            "status_counts": {"PASS": 5, "FAIL": 2},
            "checks": [
                {
                    "id": "cracked_section_modifiers",
                    "status": "FAIL",
                    "reasons": ["AREA_TABLE_4_2_MODIFIERS_MISMATCHED", "AREA_ASSIGNMENT_MODIFIER_OVERRIDE_MISMATCHED"],
                    "details": {
                        "mismatched_area_properties": [
                            {
                                "name": "Wall_40cm",
                                "role": "wall",
                                "observed": {"f11": 1.0, "f22": 1.0, "f12": 1.0, "m11": 1.0, "m22": 1.0, "m12": 1.0},
                                "expected": {"f11": 0.5, "f22": 0.5, "f12": 0.5, "m11": 0.25, "m22": 0.25, "m12": 0.25},
                                "mismatched_keys": ["f11", "m11"],
                            }
                        ],
                        "mismatched_area_assignment_overrides": [
                            {
                                "unique_name": "A101",
                                "section": "Wall_40cm",
                                "role": "wall",
                                "effective": {"f11": 0.25},
                                "expected": {"f11": 0.5},
                                "mismatched_keys": ["f11"],
                            }
                        ],
                        "mismatched_frame_properties": [
                            {"name": "C60x60", "role": "column", "observed": {"I22": 1.0, "I33": 1.0}}
                        ],
                    },
                },
                {
                    "id": "spectrum_axis_and_scaling",
                    "status": "HOLD",
                    "reasons": ["EQUIVALENT_STATIC_REFERENCE_CASE_ABSENT", "BETA_SCALING_PENDING_V08"],
                    "details": {"eccentricity_below_5_pct": ["SPECUSTX", "SPECUSTY", "SPECALTX", "SPECALTY"]},
                },
                {
                    "id": "load_patterns_and_cases",
                    "status": "FAIL",
                    "reasons": ["TBDY_4_5_9_WEIGHT_COMBO_MASS_SOURCE_MISMATCH"],
                    "details": {
                        "weight_combo_mass_source_mismatches": [
                            {"combo": "WGHT", "mismatched_patterns": {"LC_DDL": {"combo_sf": 0.0, "mass_source_multiplier": 1.0}}}
                        ]
                    },
                },
                {"id": "combination_book", "status": "PASS", "reasons": [], "details": {}},
                {"id": "modal_mass_participation", "status": "PASS", "reasons": [], "details": {}},
            ],
        }
        summary = {
            "controls": {
                "C07": {"label": "Columns", "status": "EXCEEDANCE", "exceedances": 107, "holds": 153, "note": "5 PMM, 7 shear, 39 fnd, 63 cascade"},
                "C08": {"label": "Beams", "status": "EXCEEDANCE", "exceedances": 161, "holds": 9, "note": "145 ULS, 18 SLS"},
            }
        }
        plan = build_remediation_plan(audit, summary=summary, model_name="B-BLOK_Revised.EDB")
        self.assertEqual(plan["schema"], REMEDIATION_PLAN_SCHEMA)
        self.assertEqual(plan["formal_compliance"], "NOT_PROVEN")
        self.assertEqual(plan["engineering_release"], "NOT_READY")
        self.assertFalse(plan["allow_in_place_supported"])
        self.assertTrue(plan["restore_original_open_default"])
        self.assertFalse(plan["will_mvp_alone_qualify_g1"])

        by_id = {a["id"]: a for a in plan["mvp_actions"]}
        self.assertTrue(by_id["table_4_2_area_modifiers"]["blocked_by_overrides"])
        self.assertFalse(by_id["table_4_2_area_modifiers"]["default_selected"])
        self.assertFalse(by_id["clear_area_assignment_overrides"]["default_selected"])
        self.assertTrue(by_id["clear_area_assignment_overrides"]["requires_explicit_opt_in"])
        self.assertEqual(by_id["table_4_2_frame_modifiers"]["target_count"], 1)
        self.assertEqual(by_id["spectrum_eccentricity_005"]["target_count"], 4)

        p2_ids = {d["id"] for d in plan["phase2_engineer_decisions"]}
        self.assertIn("wght_mass_source_alignment", p2_ids)
        self.assertIn("equivalent_static_auto_seismic_v08", p2_ids)
        self.assertNotIn("missing_combination_families", p2_ids)
        self.assertNotIn("modal_max_modes_increase", p2_ids)

        pending_codes = {p["code"] for p in plan["basis_confirmation"]["pending_confirmations"]}
        self.assertIn("LOAD_PATTERN_ROLE_UNCONFIRMED:LC_DDL", pending_codes)
        self.assertEqual(plan["unchanged_physical_failures"]["count"], 2)
        self.assertTrue(all(not x["closed_by_model_remediation"] for x in plan["unchanged_physical_failures"]["items"]))

        # Once engineer seals LC_DDL role + DD-2, LOAD_PATTERN_ROLE_UNCONFIRMED:LC_DDL clears
        sealed_pb = validate_and_seal_project_basis(
            _sample_basis_kwargs(
                tl_s=6.0,
                load_pattern_roles={"LC_DDL": {"role": "equipment_full_mass", "mass_multiplier": 1.0}},
            )
        )
        plan2 = build_remediation_plan(audit, project_basis=sealed_pb, summary=summary)
        pending2 = {p["code"] for p in plan2["basis_confirmation"]["pending_confirmations"]}
        self.assertNotIn("LOAD_PATTERN_ROLE_UNCONFIRMED:LC_DDL", pending2)
        self.assertNotIn("DD_LEVEL_UNCONFIRMED", pending2)

        # Also verify production formal_report_sections.executive_control_gates shape
        prod_summary = {
            "formal_report_sections": {
                "executive_control_gates": [
                    {"code": "C07", "control_en": "Column Design", "status": "EXCEEDANCE", "exceedances": 107, "held": 153, "note_en": "5 PMM, 7 shear"},
                    {"code": "C08", "control_en": "Beam Design", "status": "EXCEEDANCE", "exceedances": 161, "held": 9, "note_en": "145 ULS, 18 SLS"},
                ]
            }
        }
        plan3 = build_remediation_plan(audit, project_basis=sealed_pb, summary=prod_summary)
        self.assertEqual(plan3["unchanged_physical_failures"]["count"], 2)
        self.assertEqual(plan3["unchanged_physical_failures"]["items"][0]["holds"], 153)


class PhaseR1ExecutorHardeningTests(unittest.TestCase):
    def test_mvp_executor_batch_preserves_mass_weight_and_restores_original(self) -> None:
        with TemporaryDirectory() as tmp:
            orig = Path(tmp) / "B-BLOK_Revised.EDB"
            orig.write_bytes(b"immutable-original-edb")
            lock_et = Path(tmp) / "B-BLOK_Revised.$et"
            lock_et.write_text("etabs-lock", encoding="utf-8")
            copy_edb = Path(tmp) / "B-BLOK_Copy_MVP.EDB"

            sap = _MvpFakeSap(lock_et)

            # Reject Phase 2 action
            with self.assertRaises(SourceError) as ctx_p2:
                ema.execute_mvp_remediation_on_copy(
                    sap,
                    save_as=copy_edb,
                    selected_actions=["wght_mass_source_alignment"],
                )
            self.assertIn("PHASE2_ACTION_NOT_ENABLED_IN_MVP", str(ctx_p2.exception))

            # Reject area modifier when conflicting override exists without opt-in
            area_target = {
                "name": "Wall_40cm",
                "expected": {"f11": 0.5, "f22": 0.5, "f12": 0.5, "m11": 0.25, "m22": 0.25, "m12": 0.25},
                "has_conflicting_assignment_override": True,
            }
            with self.assertRaises(SourceError) as ctx_ov:
                ema.execute_mvp_remediation_on_copy(
                    sap,
                    save_as=copy_edb,
                    selected_actions=["table_4_2_area_modifiers"],
                    action_targets={"table_4_2_area_modifiers": [area_target]},
                )
            self.assertIn("AREA_MODIFIER_BLOCKED_BY_ASSIGNMENT_OVERRIDE", str(ctx_ov.exception))

            # Reject same-path as original .EDB (even when active file reported as .$et)
            with self.assertRaises(SourceError) as ctx_same:
                ema.execute_mvp_remediation_on_copy(
                    sap,
                    save_as=orig,
                    selected_actions=["spectrum_eccentricity_005"],
                    action_targets={"spectrum_eccentricity_005": [{"case": "SPECUSTX"}]},
                )
            self.assertIn("SAVE_AS_MUST_DIFFER_FROM_ORIGINAL_EDB", str(ctx_same.exception))

            # Execute full MVP batch on fresh copy with explicit opt-in for override clear
            receipt = ema.execute_mvp_remediation_on_copy(
                sap,
                save_as=copy_edb,
                selected_actions=[
                    "clear_area_assignment_overrides",
                    "table_4_2_area_modifiers",
                    "table_4_2_frame_modifiers",
                    "spectrum_eccentricity_005",
                    "standard_section_cuts",
                ],
                action_targets={
                    "table_4_2_area_modifiers": [area_target],
                    "table_4_2_frame_modifiers": [
                        {"name": "C60x60", "expected": {"I22": 0.70, "I33": 0.70}},
                        {"name": "B30x60", "expected": {"I22": 0.35, "I33": 0.35}},
                    ],
                    "spectrum_eccentricity_005": [
                        {"case": "SPECUSTX"},
                        {"case": "SPECUSTY"},
                        {"case": "SPECALTX"},
                        {"case": "SPECALTY"},
                    ],
                    "standard_section_cuts": [{"Name": "SC_STORY_+0.00", "Group": "All"}],
                },
                clear_override_unique_names=["A101"],
                run_analysis=False,
                restore_original_open=True,
            )

            self.assertEqual(receipt["schema"], ema.MVP_REMEDIATION_RECEIPT_SCHEMA)
            self.assertEqual(receipt["formal_compliance"], "NOT_PROVEN")
            self.assertEqual(receipt["engineering_release"], "NOT_READY")
            self.assertTrue(receipt["original_model_restored"])
            self.assertEqual(receipt["original_edb_sha256_before"], receipt["original_edb_sha256_after"])
            self.assertTrue(bool(receipt["copy_edb_sha256"]))
            self.assertEqual(sap.deleted_area_overrides, ["A101"])
            # Preserved Mass/Weight indices
            self.assertEqual(sap.area_mods["Wall_40cm"][6:], [1.0, 1.0, 1.25, 1.25])
            self.assertEqual(sap.frame_mods["C60x60"], [1.0, 1.0, 1.0, 1.0, 0.70, 0.70, 1.15, 1.15])
            self.assertEqual(sap.frame_mods["B30x60"], [1.0, 1.0, 1.0, 1.0, 0.35, 0.35, 1.05, 1.05])
            self.assertTrue(all(abs(v - 0.05) < 1e-9 for v in sap.rs_ecc.values()))
            self.assertIn("EXISTING_USER_CUT", receipt["changes"]["section_cuts"]["preserved_existing_names"])
            self.assertEqual(sap.opened_paths[-1], str(orig))

            # Pre-existing target copy must be rejected
            with self.assertRaises(SourceError) as ctx_exist:
                ema.execute_mvp_remediation_on_copy(
                    sap,
                    save_as=copy_edb,
                    selected_actions=["spectrum_eccentricity_005"],
                    action_targets={"spectrum_eccentricity_005": [{"case": "SPECUSTX"}]},
                )
            self.assertIn("SAVE_AS_TARGET_ALREADY_EXISTS", str(ctx_exist.exception))

    def test_apply_edited_tables_error_calls_cancel_and_restores_original(self) -> None:
        with TemporaryDirectory() as tmp:
            orig = Path(tmp) / "TDV_RV17.EDB"
            orig.write_bytes(b"tdv-original")
            copy_edb = Path(tmp) / "TDV_Copy_Err.EDB"
            sap = _MvpFakeSap(orig)
            # Non-zero num_err (index 1) even when num_fatal (index 0) and ret (index 5) are 0!
            sap.apply_edited_return = (0, 2, 0, 0, "Table import error", 0)

            with self.assertRaises(SourceError) as ctx:
                ema.execute_mvp_remediation_on_copy(
                    sap,
                    save_as=copy_edb,
                    selected_actions=["standard_section_cuts"],
                    action_targets={"standard_section_cuts": [{"Name": "SC_STORY_100", "Group": "All"}]},
                    restore_original_open=True,
                )
            self.assertIn("SECTION_CUT_APPLY_FAILED", str(ctx.exception))
            self.assertEqual(sap.cancel_table_calls, 1)
            self.assertEqual(sap.opened_paths[-1], str(orig))

    def test_run_analysis_nonzero_rc_fails_closed_even_when_locked(self) -> None:
        with TemporaryDirectory() as tmp:
            orig = Path(tmp) / "Model.EDB"
            orig.write_bytes(b"model-orig")
            copy_edb = Path(tmp) / "Model_RunFail.EDB"
            sap = _MvpFakeSap(orig)
            sap.run_analysis_rc = 1
            sap.lock_after_analysis = True
            # Non-zero RunAnalysis rc with unfinished case status must still fail closed even when locked
            sap.Analyze.GetCaseStatus.return_value = (1, ["RSX"], [2], 0)

            with self.assertRaises(SourceError) as ctx:
                ema.execute_mvp_remediation_on_copy(
                    sap,
                    save_as=copy_edb,
                    selected_actions=["spectrum_eccentricity_005"],
                    action_targets={"spectrum_eccentricity_005": [{"case": "SPECUSTX"}]},
                    run_analysis=True,
                )
            self.assertIn("ETABS_RUN_ANALYSIS_FAILED", str(ctx.exception))
            self.assertEqual(sap.opened_paths[-1], str(orig))


class PhaseR1WebEndpointsTests(unittest.TestCase):
    def test_web_remediation_apply_origin_in_place_busy_lock_and_job_poll(self) -> None:
        with TemporaryDirectory() as tmp:
            out_root = Path(tmp) / "receipts"
            out_root.mkdir()
            copy_path = Path(tmp) / "B-BLOK_WebCopy.EDB"
            gate = Event()
            started = Event()

            def _fake_exec(**kwargs):
                started.set()
                gate.wait(timeout=3.0)
                return {
                    "schema": ema.MVP_REMEDIATION_RECEIPT_SCHEMA,
                    "status": "MVP_REMEDIATION_APPLIED_ON_COPY_ANALYSIS_SKIPPED",
                    "copy_edb_sha256": "a" * 64,
                    "original_model_restored": True,
                    "selected_actions": kwargs["selected_actions"],
                    "formal_compliance": "NOT_PROVEN",
                    "engineering_release": "NOT_READY",
                }

            handler_cls = make_handler(out_root, remediation_executor=_fake_exec)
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
                    "/api/remediation-apply",
                    {"save_as": str(copy_path), "selected_actions": ["spectrum_eccentricity_005"]},
                    extra_headers={"Origin": "http://evil.example"},
                )
                self.assertEqual(st, 403)
                self.assertEqual(b["reason"], "CROSS_ORIGIN_DENIED")

                # 2. allow_in_place forbidden in Web UI
                st, b = _post(
                    "/api/remediation-apply",
                    {"save_as": str(copy_path), "selected_actions": ["spectrum_eccentricity_005"], "allow_in_place": True},
                )
                self.assertEqual(st, 422)
                self.assertEqual(b["reason"], "IN_PLACE_MUTATION_FORBIDDEN_IN_WEB")

                # 3. Phase 2 action rejected
                st, b = _post(
                    "/api/remediation-apply",
                    {"save_as": str(copy_path), "selected_actions": ["equivalent_static_auto_seismic_v08"]},
                )
                self.assertEqual(st, 422)
                self.assertIn("PHASE2_ACTION_NOT_ENABLED_IN_MVP", b["reason"])

                # 4. Valid async apply -> 202 Accepted, second concurrent apply -> 409 Busy
                st1, b1 = _post(
                    "/api/remediation-apply",
                    {"save_as": str(copy_path), "selected_actions": ["spectrum_eccentricity_005"]},
                )
                self.assertEqual(st1, 202)
                job_id = b1["job_id"]
                self.assertTrue(job_id.startswith("REM-"))
                self.assertTrue(started.wait(timeout=2.0))

                st_busy, b_busy = _post(
                    "/api/remediation-apply",
                    {"save_as": str(Path(tmp) / "Second.EDB"), "selected_actions": ["spectrum_eccentricity_005"]},
                )
                self.assertEqual(st_busy, 409)
                self.assertEqual(b_busy["reason"], "ETABS_SESSION_BUSY")

                # Release worker and poll job until COMPLETED
                gate.set()
                job_body = None
                for _ in range(30):
                    jst, jraw = _get(f"/api/remediation-job?job_id={job_id}")
                    self.assertEqual(jst, 200)
                    job_body = json.loads(jraw.decode("utf-8"))
                    if job_body["status"] != "RUNNING":
                        break
                    time.sleep(0.05)
                self.assertIsNotNone(job_body)
                self.assertEqual(job_body["status"], "COMPLETED")
                self.assertEqual(job_body["formal_compliance"], "NOT_PROVEN")
                self.assertEqual(job_body["engineering_release"], "NOT_READY")
                self.assertTrue(job_body["receipt"]["original_model_restored"])

                # 5. Workspace HTML exposes new confirmation & remediation UI hooks
                hst, hraw = _get("/")
                self.assertEqual(hst, 200)
                html_text = hraw.decode("utf-8")
                for marker in (
                    'id="pbTlS"',
                    'id="pbLoadRoles"',
                    'id="deskRemediationCard"',
                    'id="deskRemSaveAs"',
                    'id="deskRemRestoreOrig"',
                    'id="deskApplyRemediation"',
                ):
                    self.assertIn(marker, html_text)
            finally:
                gate.set()
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
