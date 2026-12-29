"""Faz 4.2 unit & negative tests: N-MM-C basement pier pressure units and run-project selection CLI."""
from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from tbdy_next import cli
from tbdy_next.engineering.basement_pier_geometry import deck_pressure_scale_to_kn_m2
from tbdy_next.engineering.basement_wall_pressure import pressure_cases
from tbdy_next.project_runner import run_project


def _minimal_live_parent() -> bytes:
    doc = {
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
    return json.dumps(doc, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _tbl(key: str, fields: list[str], rows: list[dict[str, str]]) -> dict:
    return {
        "table_key": key,
        "status": "CAPTURED",
        "fields": fields,
        "field_metadata": {"status": "OK", "field_keys": fields, "units_by_field": {}},
        "row_count": len(rows),
        "rows": rows,
    }


def _fake_pressure_inputs(units_line: str, fval: str):
    source = {
        "vs04_basis_probe": {
            "table_reads": {
                "Load Case Definitions - Summary": _tbl(
                    "Load Case Definitions - Summary",
                    ["Name", "Type", "GUID"],
                    [{"Name": "HO", "Type": "Linear Static", "GUID": "g1"}],
                ),
                "Load Case Definitions - Linear Static": _tbl(
                    "Load Case Definitions - Linear Static",
                    ["Name", "StiffType", "LoadType", "LoadName", "LoadSF"],
                    [{"Name": "HO", "StiffType": "Zero Initial Conditions", "LoadType": "Load", "LoadName": "HO", "LoadSF": "1"}],
                ),
                "Load Pattern Definitions": _tbl(
                    "Load Pattern Definitions",
                    ["Name", "Type", "SelfWtMult"],
                    [{"Name": "HO", "Type": "Other", "SelfWtMult": "0"}],
                ),
                "Load Combination Definitions": _tbl(
                    "Load Combination Definitions",
                    ["Name", "Type", "IsAuto", "LoadName", "SF", "GUID"],
                    [{"Name": "SOIL1", "Type": "Linear Add", "IsAuto": "No", "LoadName": "HO", "SF": "1.6", "GUID": "c1"}],
                ),
            }
        }
    }
    bound = {
        "deck": (
            f'{units_line}\n'
            'AREALOAD "W1" "100" TYPE "UNIFF" DIR "3" LC "HO" FVAL ' + fval + '\n'
        ),
        "groups": [("KP01", "100", "Design", "SOIL1")],
    }
    scope = {
        "native_static": {"SOIL1": {"HO": 1.6}},
        "native_seismic": {},
        "other": {},
    }
    panels = [{"member": "47", "wall": "W1"}]
    return source, bound, scope, panels


class DeckPressureScaleTests(unittest.TestCase):
    def test_supported_units(self):
        self.assertEqual(deck_pressure_scale_to_kn_m2('UNITS "KN" "M" "C"\n'), 1.0)
        self.assertEqual(deck_pressure_scale_to_kn_m2('UNITS "N" "MM" "C"\n'), 1000.0)
        self.assertEqual(deck_pressure_scale_to_kn_m2('  UNITS "n" "mm" "c"\n'), 1000.0)

    def test_missing_mixed_and_unsupported_units_fail_closed(self):
        for bad in (
            "",
            'UNITS "TONF" "M" "C"\n',
            'UNITS "KN" "M" "C"\nUNITS "N" "MM" "C"\n',
            'UNITS "N" "M" "C"\n',
        ):
            with self.assertRaises(ValueError) as ctx:
                deck_pressure_scale_to_kn_m2(bad)
            self.assertEqual(str(ctx.exception), "ARCHIVED_DECK_UNITS_REQUIRED")

    def test_pressure_cases_converts_nmm_fval_to_kn_m2_exact(self):
        src_kn, bound_kn, scope, panels = _fake_pressure_inputs('UNITS "KN" "M" "C"', "25.0")
        src_nmm, bound_nmm, _, _ = _fake_pressure_inputs('UNITS "N" "MM" "C"', "0.025")

        res_kn, pat_kn = pressure_cases(src_kn, bound_kn, scope, "KP01", "100", panels)
        res_nmm, pat_nmm = pressure_cases(src_nmm, bound_nmm, scope, "KP01", "100", panels)

        self.assertAlmostEqual(pat_kn["W1"]["HO"], 25.0, places=9)
        self.assertAlmostEqual(pat_nmm["W1"]["HO"], 25.0, places=9)
        self.assertAlmostEqual(res_nmm["SOIL1"]["pressure_kn_m2"]["47"], 40.0, places=9)
        self.assertAlmostEqual(
            res_kn["SOIL1"]["pressure_kn_m2"]["47"],
            res_nmm["SOIL1"]["pressure_kn_m2"]["47"],
            places=9,
        )


class RunProjectSelectionCliTests(unittest.TestCase):
    def _run_with_paths(self, root: Path, col_path: Path | None, beam_path: Path | None):
        src = root / "input.source"
        src.write_bytes(_minimal_live_parent())
        captured_kwargs: dict = {}

        def _fake_prepare(src_raw, **kwargs):
            captured_kwargs.update(kwargs)
            return mock.MagicMock(raw=src_raw, payload=json.loads(src_raw.decode("utf-8")))

        fake_manifest = {
            "schema": "tbdy.next.project-run-manifest.v1",
            "mode": "OFFLINE_WHOLE_BUILDING",
            "run_id": "RUN-sel",
            "engineering_release": "NOT_READY",
        }
        with mock.patch("tbdy_next.project_runner.prepare_pipeline_source", side_effect=_fake_prepare), \
             mock.patch("tbdy_next.project_runner._resolve_offline_preflight", return_value={"gate_decision": "QUALIFIED_FOR_CALCULATION", "status_counts": {"PASS": 7}}), \
             mock.patch("tbdy_next.project_runner.EnginePipelineRunner") as runner_cls, \
             mock.patch("tbdy_next.project_runner._emit_outputs", return_value=fake_manifest):
            runner_cls.return_value.run.return_value = {}
            code, manifest = run_project(
                out_dir=root / "out",
                source_path=src,
                whole_building=True,
                profile="ETEX_TBDY2018_TWO_STAGE_V2",
                scope="all",
                column_selection_path=col_path,
                beam_selection_path=beam_path,
            )
        return code, manifest, captured_kwargs

    def test_column_only_preserves_default_beam(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            col_pol = {"schema": "tbdy.next.column-selection-policy.v1", "min_rho": 0.014}
            col_path = root / "col.json"
            col_path.write_text(json.dumps(col_pol), encoding="utf-8")

            code, _, kwargs = self._run_with_paths(root, col_path, None)
            self.assertEqual(code, 0)
            self.assertEqual(kwargs["selection_overrides"], {"column_selection": col_pol, "beam_selection": "default"})

    def test_beam_only_preserves_default_column(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            beam_pol = {"schema": "tbdy.next.beam-selection-policy.v1", "max_rows_per_face": 3}
            beam_path = root / "beam.json"
            beam_path.write_text(json.dumps(beam_pol), encoding="utf-8")

            code, _, kwargs = self._run_with_paths(root, None, beam_path)
            self.assertEqual(code, 0)
            self.assertEqual(kwargs["selection_overrides"], {"column_selection": "default", "beam_selection": beam_pol})

    def test_both_policies_forwarded(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            col_pol = {"schema": "tbdy.next.column-selection-policy.v1", "min_rho": 0.014}
            beam_pol = {"schema": "tbdy.next.beam-selection-policy.v1", "max_rows_per_face": 3}
            col_path = root / "col.json"
            beam_path = root / "beam.json"
            col_path.write_text(json.dumps(col_pol), encoding="utf-8")
            beam_path.write_text(json.dumps(beam_pol), encoding="utf-8")

            code, _, kwargs = self._run_with_paths(root, col_path, beam_path)
            self.assertEqual(code, 0)
            self.assertEqual(kwargs["selection_overrides"], {"column_selection": col_pol, "beam_selection": beam_pol})

    def test_cli_invalid_selection_json_exits_2(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "input.source"
            src.write_bytes(_minimal_live_parent())
            bad = root / "bad.json"
            bad.write_text("{not-json", encoding="utf-8")
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli.main([
                    "run-project", "--source", str(src), "--out", str(root / "out"),
                    "--whole-building", "--beam-selection", str(bad),
                ])
            self.assertEqual(rc, 2)
            self.assertEqual(json.loads(buf.getvalue())["status"], "REJECTED")


if __name__ == "__main__":
    unittest.main()
