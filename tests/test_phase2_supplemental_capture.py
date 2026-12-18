"""Contract and fail-closed tests for Phase 2 supplemental ETABS capture."""
from __future__ import annotations

import base64
import hashlib
import tempfile
import unittest
from pathlib import Path

from tbdy_next.engineering.supplemental_sources import normalize_supplemental_inputs
from tbdy_next.etabs_source_gateway_windows import (
    DisplaySelectionRestoreError,
    SourceError,
    seal,
    verify,
)
from tbdy_next.phase2_supplemental_capture import (
    _live_edb_sha256,
    _read_raft_com_displ_and_react,
    capture_phase2_supplemental_bundle,
)

DEFAULT_LOAD_CASES = ["LC_EQX", "LC_EQY", "RSX", "RSY", "LC_DL", "LC_SDL", "LC_WDL", "LC_LL"]
DEFAULT_COMBINATIONS = ["Grav_Service", "Grav_Ult"]
MISSING_OPTIONAL_TABLE = "Section Cut Forces - Analysis"


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class _FakeLoadCases:
    def __init__(self, names=None):
        self.names = list(names if names is not None else DEFAULT_LOAD_CASES)

    def GetNameList(self, _count=0, _names=None):
        return len(self.names), list(self.names), 0


class _FakeRespCombo:
    def __init__(self, names=None):
        self.names = list(names if names is not None else DEFAULT_COMBINATIONS)

    def GetNameList(self, _count=0, _names=None):
        return len(self.names), list(self.names), 0


class _FakeDatabaseTables:
    def __init__(self, selected=None, ignore_restore=False):
        self.selected = list(selected if selected is not None else ["Duct_SeisX"])
        self.ignore_restore = ignore_restore
        self.set_calls: list[list[str]] = []

    def GetLoadCombinationsSelectedForDisplay(self, *_args):
        return len(self.selected), list(self.selected), 0

    def SetLoadCombinationsSelectedForDisplay(self, names):
        cleaned = [str(n) for n in names if str(n)]
        self.set_calls.append(list(cleaned))
        if self.ignore_restore and cleaned == ["Duct_SeisX"]:
            return 0
        self.selected = cleaned
        return 0


class _FakeSapModel:
    def __init__(
        self,
        edb_path: Path,
        *,
        locked: bool = True,
        units: int = 6,
        load_cases=None,
        combinations=None,
        database_tables=None,
    ):
        self.edb_path = Path(edb_path)
        self.locked = bool(locked)
        self.units = units
        self.LoadCases = _FakeLoadCases(load_cases)
        self.RespCombo = _FakeRespCombo(combinations)
        self.DatabaseTables = database_tables or _FakeDatabaseTables()

    def GetModelIsLocked(self):
        return self.locked

    def GetPresentUnits(self):
        return self.units

    def GetModelFilename(self, _include_path=True):
        return str(self.edb_path)


def _make_capture_fn():
    def capture_fn(_sap, *, action, exact, cases, max_rows):
        missing = [MISSING_OPTIONAL_TABLE] if MISSING_OPTIONAL_TABLE in exact else []
        table_reads = {
            name: {"table_key": name, "status": "CAPTURED", "row_count": 3, "rows": [{"k": "v"}] * 3}
            for name in exact
            if name not in missing
        }
        return seal(
            {
                "schema": "tbdy.next.etabs.generic-source-capture.v1",
                "action": action,
                "status": "SOURCE_PARTIAL" if missing else "CAPTURED",
                "cases": list(cases),
                "max_rows": max_rows,
                "table_queries_not_found": missing,
                "table_reads": table_reads,
            }
        )

    return capture_fn


def _fake_frame_force_fn(_sap, *, members, combinations, cases=()):
    return {
        "errors": [],
        "combinations": list(combinations),
        "cases": list(cases),
        "rowsets": {uid: {"rows": []} for uid in members},
    }


def _make_parent_payload():
    return {
        "geometry_capture": {
            "tables": {
                "BEAM_CONNECTIVITY": {
                    "status": "CAPTURED",
                    "rows": [
                        {"UniqueName": "10", "Story": "+4.50", "BeamBay": "B1"},
                        {"UniqueName": "11", "Story": "+4.50", "BeamBay": "B2"},
                    ],
                }
            }
        }
    }


class Phase2SupplementalCaptureTests(unittest.TestCase):
    def _make_env(self, temp_dir: str, **overrides):
        edb_path = Path(temp_dir) / "B-BLOK_Revised.EDB"
        edb_bytes = b"fake-etabs-edb-bytes-for-offline-test"
        edb_path.write_bytes(edb_bytes)
        edb_sha = _sha256_bytes(edb_bytes)

        analysis_archive = {
            "observed_edb_sha256": overrides.get("observed_edb_sha256", edb_sha),
            "model_export_base64": base64.b64encode(b"$ MODEL EXPORT\n").decode("ascii"),
            "log_base64": base64.b64encode(b"SOLVER LOG OK\n").decode("ascii"),
        }
        db = _FakeDatabaseTables(
            selected=overrides.get("selected", ["Duct_SeisX"]),
            ignore_restore=overrides.get("ignore_restore", False),
        )
        sap = _FakeSapModel(
            edb_path,
            locked=overrides.get("locked", True),
            units=overrides.get("units", 6),
            load_cases=overrides.get("load_cases", DEFAULT_LOAD_CASES),
            combinations=overrides.get("combinations", DEFAULT_COMBINATIONS),
            database_tables=db,
        )
        return {
            "sap": sap,
            "db": db,
            "analysis_archive": analysis_archive,
            "parent_sha": _sha256_bytes(b"fake-parent-input"),
            "parent_payload": _make_parent_payload(),
            "capture_fn": _make_capture_fn(),
            "frame_force_fn": _fake_frame_force_fn,
        }

    def test_happy_path_seals_all_artifacts_and_passes_equivalent_static_normalization(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = self._make_env(tmp)
            bundle = capture_phase2_supplemental_bundle(
                env["sap"],
                env["parent_payload"],
                env["parent_sha"],
                env["analysis_archive"],
                capture_fn=env["capture_fn"],
                frame_force_fn=env["frame_force_fn"],
            )

            verify(bundle["equivalent_static_tables"])
            verify(bundle["beam_sls_forces"])
            verify(bundle["shell_diaphragm_raft"])
            verify(bundle["manifest"])

            normalized = normalize_supplemental_inputs(
                {"equivalent_static_tables": bundle["equivalent_static_tables"]},
                input_sha=env["parent_sha"],
                source={"analysis_archive": env["analysis_archive"]},
            )
            self.assertEqual(
                normalized["equivalent-static-source"]["source_role"],
                "SAME_GENERATION",
            )
            self.assertEqual(env["db"].selected, ["Duct_SeisX"])
            self.assertIn(MISSING_OPTIONAL_TABLE, bundle["manifest"]["table_queries_not_found"])
            self.assertIn("Base Reactions", bundle["manifest"]["table_summary"])
            self.assertIn("Element Forces - Area Shells", bundle["manifest"]["table_summary"])

    def test_combinations_always_restored_when_capture_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = self._make_env(tmp)
            base_capture = env["capture_fn"]

            def failing_on_shell(sap, *, action, exact, cases, max_rows):
                if "Element Forces - Area Shells" in exact:
                    raise RuntimeError("boom")
                return base_capture(sap, action=action, exact=exact, cases=cases, max_rows=max_rows)

            with self.assertRaises(RuntimeError):
                capture_phase2_supplemental_bundle(
                    env["sap"],
                    env["parent_payload"],
                    env["parent_sha"],
                    env["analysis_archive"],
                    capture_fn=failing_on_shell,
                    frame_force_fn=env["frame_force_fn"],
                )
            self.assertEqual(env["db"].selected, ["Duct_SeisX"])

    def test_unlocked_wrong_units_or_edb_mismatch_fails_closed(self):
        cases = [
            ("MODEL_NOT_LOCKED", {"locked": False}),
            ("ETABS_UNITS_NOT_KN_M_C", {"units": 12}),
            ("LIVE_MODEL_SHA256_MISMATCH", {"observed_edb_sha256": "0" * 64}),
            ("GRAV_SERVICE_COMBINATION_MISSING", {"combinations": ["Grav_Ult"]}),
        ]
        for expected_code, overrides in cases:
            with self.subTest(expected_code=expected_code):
                with tempfile.TemporaryDirectory() as tmp:
                    env = self._make_env(tmp, **overrides)
                    with self.assertRaises(SourceError) as ctx:
                        capture_phase2_supplemental_bundle(
                            env["sap"],
                            env["parent_payload"],
                            env["parent_sha"],
                            env["analysis_archive"],
                            capture_fn=env["capture_fn"],
                            frame_force_fn=env["frame_force_fn"],
                        )
                    self.assertIn(expected_code, str(ctx.exception))

    def test_combination_restore_failure_raises_display_restore_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = self._make_env(tmp, ignore_restore=True)
            with self.assertRaises(DisplaySelectionRestoreError):
                capture_phase2_supplemental_bundle(
                    env["sap"],
                    env["parent_payload"],
                    env["parent_sha"],
                    env["analysis_archive"],
                    capture_fn=env["capture_fn"],
                    frame_force_fn=env["frame_force_fn"],
                )

    def test_raft_com_read_restores_selection_and_fails_closed(self):
        def make_sap(locked=True, units=6, fail_read=False):
            class LoadCases:
                def GetNameList(self, *args):
                    return (2, ("LC_DL", "LC_LL"), 0)

            class RespCombo:
                def GetNameList(self, *args):
                    return (1, ("Grav_Service",), 0)

            class Setup:
                def __init__(self):
                    self.selected_cases = {"LC_LL"}
                    self.selected_combos = {"Grav_Service"}

                def GetCaseSelectedForOutput(self, case):
                    return (case in self.selected_cases, 0)

                def GetComboSelectedForOutput(self, combo):
                    return (combo in self.selected_combos, 0)

                def DeselectAllCasesAndCombosForOutput(self):
                    self.selected_cases.clear()
                    self.selected_combos.clear()

                def SetCaseSelectedForOutput(self, case, flag):
                    (self.selected_cases.add if flag else self.selected_cases.discard)(case)

                def SetComboSelectedForOutput(self, combo, flag):
                    (self.selected_combos.add if flag else self.selected_combos.discard)(combo)

            class Results:
                def __init__(self):
                    self.Setup = Setup()

                def JointDispl(self, *args, **kwargs):
                    if fail_read:
                        raise RuntimeError("read failed")
                    return (2, ("~1", "99"), ("~1", "99"), ("LC_DL", "LC_DL"),
                            ("Single Value", "Single Value"), (0.0, 0.0), (0, 0),
                            (0, 0), (-0.002, -0.005), (0, 0), (0, 0), (0, 0), 0)

                def JointReact(self, *args, **kwargs):
                    return (2, ("~1", "99"), ("~1", "99"), ("LC_DL", "LC_DL"),
                            ("Single Value", "Single Value"), (0.0, 0.0), (1.0, 0),
                            (-0.5, 0), (29.0, 50.0), (0, 0), (0, 0), (0, 0), 0)

            class Sap:
                def __init__(self):
                    self.LoadCases = LoadCases()
                    self.RespCombo = RespCombo()
                    self.Results = Results()

                def GetModelIsLocked(self):
                    return locked

                def GetPresentUnits(self):
                    return units

            return Sap()

        with self.assertRaisesRegex(SourceError, "ETABS_MODEL_UNLOCKED"):
            _read_raft_com_displ_and_react(make_sap(locked=False), ["LC_DL"], {"~1"})

        with self.assertRaisesRegex(SourceError, "ETABS_UNITS_NOT_KN_M"):
            _read_raft_com_displ_and_react(make_sap(units=12), ["LC_DL"], {"~1"})

        sap = make_sap()
        uz_map, react_map = _read_raft_com_displ_and_react(sap, ["LC_DL"], {"~1"})
        self.assertEqual(uz_map, {"~1": {"LC_DL": -0.002}})
        self.assertEqual(react_map, {"~1": {"LC_DL": [1.0, -0.5, 29.0, 0.0, 0.0, 0.0]}})
        self.assertEqual(sap.Results.Setup.selected_cases, {"LC_LL"})
        self.assertEqual(sap.Results.Setup.selected_combos, {"Grav_Service"})

        sap_fail = make_sap(fail_read=True)
        with self.assertRaises(RuntimeError):
            _read_raft_com_displ_and_react(sap_fail, ["LC_DL"], {"~1"})
        self.assertEqual(sap_fail.Results.Setup.selected_cases, {"LC_LL"})
        self.assertEqual(sap_fail.Results.Setup.selected_combos, {"Grav_Service"})

    def test_live_edb_sha256_resolves_dollar_et_to_edb(self):
        from unittest.mock import MagicMock

        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir) / "foo"
            et_path = base.with_suffix(".$et")
            edb_path = base.with_suffix(".EDB")

            et_path.write_bytes(b"stale dollar-et contents")
            edb_bytes = b"binary edb model contents"
            edb_path.write_bytes(edb_bytes)

            sap = MagicMock()
            sap.GetModelFilename.return_value = str(et_path)

            result = _live_edb_sha256(sap)
            self.assertEqual(result, hashlib.sha256(edb_bytes).hexdigest())
            self.assertNotEqual(
                result, hashlib.sha256(b"stale dollar-et contents").hexdigest()
            )


if __name__ == "__main__":
    unittest.main()
