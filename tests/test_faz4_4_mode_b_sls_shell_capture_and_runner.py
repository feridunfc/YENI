"""Faz 4.4 unit & negative tests: Mode B supplemental SLS/shell capture & run-project wiring."""
from __future__ import annotations

import base64
from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from tbdy_next import cli
from tbdy_next.etabs_source_gateway_windows import SourceError, seal
from tbdy_next.phase2_supplemental_capture import capture_phase2_supplemental_bundle
from tbdy_next.project_runner import run_project
from tests.test_phase2_supplemental_capture import (
    _FakeSapModel,
    _fake_frame_force_fn,
    _make_capture_fn,
)


def _archive(edb_bytes: bytes) -> dict:
    return {
        "observed_edb_sha256": hashlib.sha256(edb_bytes).hexdigest(),
        "model_export_base64": base64.b64encode(b"$ File test.$et\n").decode("ascii"),
        "log_base64": base64.b64encode(b"ETABS LOG").decode("ascii"),
    }


def _parent_payload(profile_id: str) -> dict:
    return {
        "source_mode": "LIVE_ETABS",
        "model_profile": profile_id,
        "geometry_capture": {
            "tables": {
                "BEAM_CONNECTIVITY": {
                    "rows": [{"UniqueName": "B1"}, {"UniqueName": "B2"}],
                }
            }
        },
        "column_axial": {
            "request": {
                "pmm_member": "ALL",
                "combination_source": "ASSIGNED_DESIGN",
                "combinations": ["C1"],
            }
        },
    }


class ModeBSupplementalCaptureTests(unittest.TestCase):
    def test_single_stage_v2_succeeds_without_equivalent_static_cases(self):
        with TemporaryDirectory() as tmp:
            edb = Path(tmp) / "MESA.EDB"
            edb_bytes = b"mesa-edb"
            edb.write_bytes(edb_bytes)
            sap = _FakeSapModel(
                edb,
                load_cases=["SPECUSTX", "SPECUSTY", "DL", "SDL", "WDL", "LL"],
                combinations=["DSG1. G+Q", "DSG2. 1.4G+1.6Q"],
            )
            bundle = capture_phase2_supplemental_bundle(
                sap,
                _parent_payload("ETEX_TBDY2018_SINGLE_STAGE_V2"),
                "a" * 64,
                _archive(edb_bytes),
                capture_fn=_make_capture_fn(),
                frame_force_fn=_fake_frame_force_fn,
            )
            self.assertEqual(bundle["equivalent_static_tables"]["solved_cases"], ["SPECUSTX", "SPECUSTY"])
            self.assertEqual(bundle["beam_sls_forces"]["requested_combinations"], ["DSG1. G+Q"])
            self.assertEqual(bundle["shell_diaphragm_raft"]["combinations"], ["DSG1. G+Q", "DSG2. 1.4G+1.6Q"])

    def test_single_stage_v2_fails_closed_when_spectrum_cases_missing(self):
        with TemporaryDirectory() as tmp:
            edb = Path(tmp) / "MESA.EDB"
            edb_bytes = b"mesa-edb"
            edb.write_bytes(edb_bytes)
            sap = _FakeSapModel(
                edb,
                load_cases=["DL", "SDL", "WDL", "LL"],
                combinations=["DSG1. G+Q", "DSG2. 1.4G+1.6Q"],
            )
            with self.assertRaises(SourceError) as ctx:
                capture_phase2_supplemental_bundle(
                    sap,
                    _parent_payload("ETEX_TBDY2018_SINGLE_STAGE_V2"),
                    "a" * 64,
                    _archive(edb_bytes),
                    capture_fn=_make_capture_fn(),
                    frame_force_fn=_fake_frame_force_fn,
                )
            self.assertEqual(str(ctx.exception), "SPECTRUM_CASES_MISSING")

    def test_template_v1_still_requires_equivalent_static_cases(self):
        with TemporaryDirectory() as tmp:
            edb = Path(tmp) / "TPL.EDB"
            edb_bytes = b"tpl-edb"
            edb.write_bytes(edb_bytes)
            sap = _FakeSapModel(
                edb,
                load_cases=["RSX", "RSY", "LC_DL", "LC_SDL", "LC_WDL", "LC_LL"],
                combinations=["Grav_Service", "Grav_Ult"],
            )
            with self.assertRaises(SourceError) as ctx:
                capture_phase2_supplemental_bundle(
                    sap,
                    _parent_payload("YENI_TEMPLATE_V1"),
                    "a" * 64,
                    _archive(edb_bytes),
                    capture_fn=_make_capture_fn(),
                    frame_force_fn=_fake_frame_force_fn,
                )
            self.assertEqual(str(ctx.exception), "EQUIVALENT_STATIC_CASES_MISSING")


class RunProjectSlsWiringTests(unittest.TestCase):
    def test_run_project_attaches_sls_shell_source_before_pipeline(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            parent = _parent_payload("ETEX_TBDY2018_SINGLE_STAGE_V2")
            raw = json.dumps(parent, sort_keys=True, separators=(",", ":")).encode("utf-8")
            src = root / "input.source"
            src.write_bytes(raw)
            input_sha = hashlib.sha256(raw).hexdigest()
            sls_doc = seal({
                "schema": "tbdy.next.phase2-sls-shell-inputs.v1",
                "input_sha256": input_sha,
                "slab_flexure_inputs": {"panels": {}},
                "slab_serviceability_inputs": {"panels": {}},
                "beam_serviceability_inputs": {"beams": {}},
            })
            sls_path = root / "phase2_sls_shell_inputs.json"
            sls_path.write_text(json.dumps(sls_doc), encoding="utf-8")

            seen_runs: list = []

            def _fake_run(payload, **kwargs):
                seen_runs.append(kwargs["run"])
                return {}

            fake_manifest = {
                "schema": "tbdy.next.project-run-manifest.v1",
                "mode": "OFFLINE_WHOLE_BUILDING",
                "run_id": "RUN-sls",
                "engineering_release": "NOT_READY",
            }
            with mock.patch("tbdy_next.project_runner.prepare_pipeline_source") as mk_prep, \
                 mock.patch("tbdy_next.project_runner._resolve_offline_preflight", return_value={"gate_decision": "QUALIFIED_FOR_CALCULATION", "status_counts": {"PASS": 7}}), \
                 mock.patch("tbdy_next.project_runner.EnginePipelineRunner") as runner_cls, \
                 mock.patch("tbdy_next.project_runner._emit_outputs", return_value=fake_manifest):
                mk_prep.return_value = mock.MagicMock(raw=raw, payload=parent)
                runner_cls.return_value.run.side_effect = _fake_run
                code, manifest = run_project(
                    out_dir=root / "out",
                    source_path=src,
                    whole_building=True,
                    profile="ETEX_TBDY2018_SINGLE_STAGE_V2",
                    scope="upper",
                    sls_shell_source_path=sls_path,
                )
            self.assertEqual(code, 0)
            self.assertEqual(manifest["run_id"], "RUN-sls")
            self.assertEqual(len(seen_runs), 1)
            self.assertIn("sls-shell-source", seen_runs[0].supplemental_inputs)

    def test_cli_rejects_mismatched_sls_shell_source(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            parent = _parent_payload("ETEX_TBDY2018_SINGLE_STAGE_V2")
            raw = json.dumps(parent, sort_keys=True, separators=(",", ":")).encode("utf-8")
            src = root / "input.source"
            src.write_bytes(raw)
            bad_sls = seal({
                "schema": "tbdy.next.phase2-sls-shell-inputs.v1",
                "input_sha256": "0" * 64,
                "slab_flexure_inputs": {"panels": {}},
                "slab_serviceability_inputs": {"panels": {}},
                "beam_serviceability_inputs": {"beams": {}},
            })
            sls_path = root / "bad_sls.json"
            sls_path.write_text(json.dumps(bad_sls), encoding="utf-8")
            buf = io.StringIO()
            with mock.patch("tbdy_next.project_runner._resolve_offline_preflight", return_value={"gate_decision": "QUALIFIED_FOR_CALCULATION", "status_counts": {"PASS": 7}}), \
                 redirect_stdout(buf):
                rc = cli.main([
                    "run-project", "--source", str(src), "--out", str(root / "out"),
                    "--profile", "ETEX_TBDY2018_SINGLE_STAGE_V2",
                    "--sls-shell-source", str(sls_path),
                ])
            self.assertEqual(rc, 2)
            self.assertEqual(json.loads(buf.getvalue())["status"], "REJECTED")


if __name__ == "__main__":
    unittest.main()
