"""Faz 4 unit & negative tests: analysis_archive binding and safe-copy G1 remediation."""
from __future__ import annotations

from base64 import b64encode
from hashlib import sha256
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from contextlib import redirect_stdout
from unittest import mock

from tbdy_next import cli
from tbdy_next.canonical import digest
from tbdy_next.engineering.analysis_archive import SCHEMA as SOLVER_ARCHIVE_SCHEMA
from tbdy_next.engineering.design_scenario import prepare_pipeline_source
from tbdy_next.etabs_model_actions import (
    PREFLIGHT_REMEDIATION_RECEIPT_SCHEMA,
    remediate_preflight_on_copy,
)
from tbdy_next.etabs_source_gateway_windows import SourceError
from tbdy_next.project_runner import _resolve_offline_preflight, run_project


def _minimal_live_parent() -> tuple[bytes, str]:
    parent = {
        "source_mode": "LIVE_ETABS",
        "model_profile": "ETEX_TBDY2018_TWO_STAGE_V2",
        "column_axial": {
            "request": {
                "pmm_member": "ALL",
                "combination_source": "ASSIGNED_DESIGN",
                "combinations": ["C1"],
            }
        },
        "table_reads": {},
    }
    raw = json.dumps(parent, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return raw, digest(parent)


def _minimal_archive(edb_sha: str) -> dict:
    return {
        "schema": SOLVER_ARCHIVE_SCHEMA,
        "source_data_sha256": "0" * 64,
        "observed_edb_sha256": edb_sha,
        "log_base64": b64encode(b"ETABS LOG").decode("ascii"),
        "model_export_base64": b64encode(b"$ File test.$et\n").decode("ascii"),
    }


class AnalysisArchiveBindingTests(unittest.TestCase):
    def test_prepare_pipeline_source_binds_analysis_archive(self):
        raw, native_sha = _minimal_live_parent()
        edb_sha = "a" * 64
        archive = _minimal_archive(edb_sha)

        prepared = prepare_pipeline_source(
            raw,
            whole_building=True,
            analysis_archive=archive,
        )
        bound = prepared.payload["analysis_archive"]
        self.assertEqual(bound["schema"], SOLVER_ARCHIVE_SCHEMA)
        self.assertEqual(bound["observed_edb_sha256"], edb_sha)
        self.assertEqual(bound["source_data_sha256"], native_sha)
        self.assertIn("analysis_archive", prepared.payload["design_scenario"]["calculation_bases"])

    def test_prepare_pipeline_source_rejects_archive_without_whole_building(self):
        raw, _ = _minimal_live_parent()
        with self.assertRaises(ValueError) as ctx:
            prepare_pipeline_source(
                raw,
                whole_building=False,
                analysis_archive=_minimal_archive("b" * 64),
            )
        self.assertEqual(str(ctx.exception), "BUILDING_SCOPE_OPTION_INVALID")

    def test_run_project_live_whole_building_forwards_analysis_archive(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cap_dir = root / "out" / "_capture" / "RUN-cap"
            cap_dir.mkdir(parents=True)
            raw, _ = _minimal_live_parent()
            (cap_dir / "input.source").write_bytes(raw)
            (cap_dir / "pier_forces.json").write_text(json.dumps({"stub": True}), encoding="utf-8")
            archive = _minimal_archive("c" * 64)
            (cap_dir / "analysis_archive.json").write_text(json.dumps(archive), encoding="utf-8")

            captured_kwargs: dict = {}

            def _fake_prepare(src_raw, **kwargs):
                captured_kwargs.update(kwargs)
                return mock.MagicMock(raw=src_raw, payload=json.loads(src_raw.decode("utf-8")))

            fake_manifest = {
                "schema": "tbdy.next.project-run-manifest.v1",
                "mode": "LIVE_WHOLE_BUILDING",
                "run_id": "RUN-mock",
                "engineering_release": "NOT_READY",
            }
            with mock.patch("tbdy_next.phase2_capture.run_phase2_capture", return_value={"run_dir": str(cap_dir), "model_profile": "ETEX_TBDY2018_TWO_STAGE_V2"}), \
                 mock.patch("tbdy_next.project_runner.prepare_pipeline_source", side_effect=_fake_prepare), \
                 mock.patch("tbdy_next.project_runner._resolve_offline_preflight", return_value={"gate_decision": "QUALIFIED_FOR_CALCULATION", "status_counts": {"PASS": 7}}), \
                 mock.patch("tbdy_next.project_runner.EnginePipelineRunner") as runner_cls, \
                 mock.patch("tbdy_next.project_runner._emit_outputs", return_value=fake_manifest):
                runner_cls.return_value.run.return_value = {}
                code, manifest = run_project(
                    out_dir=root / "out",
                    etabs_pid=1234,
                    whole_building=True,
                    profile="auto",
                    scope="all",
                    case="Modal_Test",
                    wall_modes=False,
                )
            self.assertEqual(code, 0)
            self.assertEqual(manifest["run_id"], "RUN-mock")
            self.assertEqual(captured_kwargs["analysis_archive"], archive)


class _FakePropArea:
    def __init__(self, mods: dict[str, list[float]]):
        self.mods = {k: list(v) for k, v in mods.items()}
        self.calls: list[tuple[str, list[float]]] = []

    def GetModifiers(self, name: str):
        return tuple(self.mods[name]), 0

    def SetModifiers(self, name: str, values):
        vals = [float(x) for x in values]
        self.mods[name] = vals
        self.calls.append((name, vals))
        return vals, 0


class _FakeRS:
    def __init__(self, ecc: dict[str, float]):
        self.ecc = dict(ecc)
        self.calls: list[tuple[str, float]] = []

    def GetEccentricity(self, case_name: str):
        return float(self.ecc[case_name]), 0

    def SetEccentricity(self, case_name: str, value: float):
        self.ecc[case_name] = float(value)
        self.calls.append((case_name, float(value)))
        return 0


class _FakeSap:
    def __init__(self, orig_path: Path):
        self.active_path = orig_path
        self.locked = True
        self.saved_paths: list[str] = []
        self.analysis_runs = 0
        self.PropArea = _FakePropArea({"P40": [1.0, 0.5, 0.5, 0.25, 0.25, 1.0, 1.0, 1.0, 1.0, 1.0]})
        self.LoadCases = SimpleNamespace(
            ResponseSpectrum=_FakeRS({"SPECUSTX": 0.0, "SPECUSTY": 0.0})
        )
        self.File = SimpleNamespace(Save=self._save)
        self.Analyze = SimpleNamespace(RunAnalysis=self._run_analysis)

    def GetModelFilename(self, _full: bool = True):
        return str(self.active_path)

    def GetModelIsLocked(self):
        return self.locked

    def SetModelIsLocked(self, flag: bool):
        self.locked = bool(flag)
        return 0

    def _save(self, path: str):
        if path:
            target = Path(path)
            target.write_bytes(b"copy-edb")
            self.active_path = target
        self.saved_paths.append(path)
        return 0

    def _run_analysis(self):
        self.analysis_runs += 1
        self.locked = True
        return 0


def _fake_preflight_cap(sap, **_kwargs):
    p40 = sap.PropArea.mods["P40"]
    ecc = sap.LoadCases.ResponseSpectrum.ecc
    bad_area = (
        abs(p40[0] - 0.5) > 1e-4 or abs(p40[5] - 0.25) > 1e-4
    )
    ecc_low = [k for k, v in sorted(ecc.items()) if v < 0.05 - 1e-6]
    checks = [
        {
            "id": "cracked_section_modifiers",
            "status": "FAIL" if bad_area else "PASS",
            "reasons": ["AREA_TABLE_4_2_MODIFIERS_MISMATCHED"] if bad_area else [],
            "details": {
                "mismatched_area_properties": (
                    [{
                        "name": "P40",
                        "role": "wall",
                        "expected": {"f11": 0.5, "f22": 0.5, "f12": 0.5, "m11": 0.25, "m22": 0.25, "m12": 0.25},
                    }] if bad_area else []
                )
            },
        },
        {
            "id": "spectrum_axis_and_scaling",
            "status": "PASS",
            "reasons": ["TBDY_4_5_10_2_ECCENTRICITY_BELOW_5_PCT"] if ecc_low else [],
            "details": {"eccentricity_below_5_pct": ecc_low},
        },
    ]
    decision = "REJECTED_MODEL_DEFECT" if bad_area else "QUALIFIED_FOR_CALCULATION"
    return {
        "preflight_audit": {
            "profile_id": "ETEX_TBDY2018_TWO_STAGE_V2",
            "scope": "upper",
            "gate_decision": decision,
            "status_counts": {"FAIL": 1, "PASS": 1} if bad_area else {"PASS": 2},
            "eligible_for_calculation": not bad_area,
            "result_sha256": "1" * 64 if bad_area else "2" * 64,
            "checks": checks,
        }
    }


class SafeCopyPreflightRemediationTests(unittest.TestCase):
    def test_refuses_save_as_equal_to_original_edb(self):
        with TemporaryDirectory() as tmp:
            orig = Path(tmp) / "MODEL.EDB"
            orig.write_bytes(b"original-edb")
            sap = _FakeSap(orig)
            with self.assertRaises(SourceError) as ctx:
                remediate_preflight_on_copy(sap, save_as=orig, profile="ETEX_TBDY2018_TWO_STAGE_V2")
            self.assertEqual(str(ctx.exception), "SAVE_AS_MUST_DIFFER_FROM_ORIGINAL_EDB")
            self.assertEqual(orig.read_bytes(), b"original-edb")

    def test_fixes_area_modifiers_and_eccentricity_preserving_original(self):
        with TemporaryDirectory() as tmp:
            orig = Path(tmp) / "MODEL.EDB"
            orig.write_bytes(b"original-edb-bytes")
            orig_sha = sha256(orig.read_bytes()).hexdigest()
            copy_path = Path(tmp) / "MODEL_G1FIX.EDB"
            sap = _FakeSap(orig)

            with mock.patch("tbdy_next.preflight_capture.capture_preflight_on_sap", side_effect=_fake_preflight_cap):
                receipt = remediate_preflight_on_copy(
                    sap,
                    save_as=copy_path,
                    profile="ETEX_TBDY2018_TWO_STAGE_V2",
                    scope="upper",
                    run_analysis=True,
                )

            self.assertEqual(receipt["schema"], PREFLIGHT_REMEDIATION_RECEIPT_SCHEMA)
            self.assertEqual(receipt["status"], "REMEDIATION_VERIFIED_QUALIFIED")
            self.assertEqual(receipt["original_edb_sha256_before"], orig_sha)
            self.assertEqual(receipt["original_edb_sha256_after"], orig_sha)
            self.assertEqual(orig.read_bytes(), b"original-edb-bytes")
            self.assertTrue(copy_path.is_file())
            self.assertEqual(sap.PropArea.mods["P40"], [0.5, 0.5, 0.5, 0.25, 0.25, 0.25, 1.0, 1.0, 1.0, 1.0])
            self.assertEqual(sap.LoadCases.ResponseSpectrum.ecc, {"SPECUSTX": 0.05, "SPECUSTY": 0.05})
            self.assertEqual(sap.analysis_runs, 1)
            self.assertEqual(receipt["before_audit"]["gate_decision"], "REJECTED_MODEL_DEFECT")
            self.assertEqual(receipt["after_audit"]["gate_decision"], "QUALIFIED_FOR_CALCULATION")
            self.assertEqual(receipt["formal_compliance"], "NOT_PROVEN")
            self.assertEqual(receipt["engineering_release"], "NOT_READY")

    def test_cli_fix_preflight_copy_dispatches_and_writes_receipt(self):
        with TemporaryDirectory() as tmp:
            out_json = Path(tmp) / "receipt.json"
            fake = {"status": "REMEDIATION_VERIFIED_QUALIFIED", "engineering_release": "NOT_READY"}
            buf = io.StringIO()
            with mock.patch("tbdy_next.etabs_model_actions.remediate_preflight_on_copy_by_pid", return_value=fake) as fn, \
                 redirect_stdout(buf):
                rc = cli.main([
                    "fix-preflight-copy", "--etabs-pid", "999", "--save-as", str(Path(tmp) / "copy.EDB"),
                    "--profile", "auto", "--scope", "upper", "--out", str(out_json),
                ])
            self.assertEqual(rc, 0)
            fn.assert_called_once()
            self.assertEqual(json.loads(out_json.read_text(encoding="utf-8"))["status"], "REMEDIATION_VERIFIED_QUALIFIED")


class OfflinePreflightBasisProbeTests(unittest.TestCase):
    def test_resolve_offline_preflight_derives_analysis_setup_from_basis_probe(self):
        payload = {
            "model_profile": "ETEX_TBDY2018_TWO_STAGE_V2",
            "preflight_inputs": {},
            "vs04_basis_probe": {"table_reads": {}},
        }
        fake_setup = {"definition_coverage_known": True, "stub": True}
        fake_audit = {"gate_decision": "QUALIFIED_FOR_CALCULATION", "status_counts": {"PASS": 7}}
        with mock.patch("tbdy_next.engineering.analysis_setup.audit_model_analysis_setup", return_value=fake_setup) as mk_setup, \
             mock.patch("tbdy_next.project_runner.audit_tbdy_model_preflight", return_value=fake_audit) as mk_audit:
            res = _resolve_offline_preflight(payload, profile_id="ETEX_TBDY2018_TWO_STAGE_V2", scope="all")
        self.assertEqual(res, fake_audit)
        mk_setup.assert_called_once_with(payload["vs04_basis_probe"])
        passed_snap = mk_audit.call_args.args[0]
        self.assertEqual(passed_snap["analysis_setup"], fake_setup)
        self.assertEqual(mk_audit.call_args.kwargs["scope"], "upper")


def _staged_with_extra_static_block(block_text: str):
    from base64 import b64decode
    from tests.test_faz2b_archive_nmm_staged_and_turkish import _staged_fixture

    source, setup = _staged_fixture()
    log_txt = b64decode(source["analysis_archive"]["log_base64"]).decode("cp1254")
    marker = "CASE: ~STATICSPEC_X\n"
    idx = log_txt.index(marker) + len(marker)
    patched = log_txt[:idx] + block_text + log_txt[idx:]
    source["analysis_archive"]["log_base64"] = b64encode(patched.encode("cp1254")).decode("ascii")
    return source, setup


class StagedTorsionHelperArchiveTests(unittest.TestCase):
    def test_torsion_helper_at_solved_staged_end_passes(self):
        from tbdy_next.engineering.analysis_archive import reconcile_archived_order

        source, setup = _staged_with_extra_static_block(
            "L I N E A R   S T A T I C   C A S E S\n"
            "USING STIFFNESS AT THE END OF CASE: NSC_ÜSTYAPı\n"
            "CASE: ~TORSIONSPEC_X\n"
        )
        res = reconcile_archived_order(source, setup)
        self.assertEqual(res["status"], "ARCHIVED_SOLVER_FIRST_ORDER_MATCHED")

    def test_user_linear_static_without_zero_still_rejected(self):
        from tbdy_next.engineering.analysis_archive import reconcile_archived_order

        source, setup = _staged_with_extra_static_block(
            "L I N E A R   S T A T I C   C A S E S\n"
            "USING STIFFNESS AT THE END OF CASE: NSC_ÜSTYAPı\n"
            "CASE: DL\n"
        )
        with self.assertRaises(ValueError) as ctx:
            reconcile_archived_order(source, setup)
        self.assertEqual(str(ctx.exception), "SOLVER_ARCHIVE_CASE_ZERO_STIFFNESS_UNPROVEN")

    def test_torsion_helper_referencing_unsolved_staged_case_rejected(self):
        from tbdy_next.engineering.analysis_archive import reconcile_archived_order

        source, setup = _staged_with_extra_static_block(
            "L I N E A R   S T A T I C   C A S E S\n"
            "USING STIFFNESS AT THE END OF CASE: NSC_MISSING\n"
            "CASE: ~TORSIONSPEC_X\n"
        )
        with self.assertRaises(ValueError) as ctx:
            reconcile_archived_order(source, setup)
        self.assertEqual(str(ctx.exception), "SOLVER_ARCHIVE_CASE_ZERO_STIFFNESS_UNPROVEN")

    def test_non_torsion_internal_helper_without_zero_rejected(self):
        from tbdy_next.engineering.analysis_archive import reconcile_archived_order

        source, setup = _staged_with_extra_static_block(
            "L I N E A R   S T A T I C   C A S E S\n"
            "USING STIFFNESS AT THE END OF CASE: NSC_ÜSTYAPı\n"
            "CASE: ~STATICSPEC_X\n"
        )
        with self.assertRaises(ValueError) as ctx:
            reconcile_archived_order(source, setup)
        self.assertEqual(str(ctx.exception), "SOLVER_ARCHIVE_CASE_ZERO_STIFFNESS_UNPROVEN")


if __name__ == "__main__":
    unittest.main()
