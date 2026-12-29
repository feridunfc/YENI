"""Slice G1 tests: auto-bind equivalent_static_tables.json in project_runner & cli."""
from __future__ import annotations

import base64
from contextlib import redirect_stdout
import hashlib
import inspect
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from tbdy_next import cli
from tbdy_next.engineering import g2_contract
from tbdy_next.engineering.equivalent_storey_forces import (
    evaluate_native_modal_base_shear_scaling,
    project_native_storey_forces,
)
from tbdy_next.engineering.supplemental_sources import normalize_supplemental_inputs
from tbdy_next.etabs_source_gateway_windows import seal
from tbdy_next.project_runner import run_project


def _generation_and_archive() -> tuple[dict, dict]:
    edb_bytes = b"synthetic-edb-model"
    export_bytes = b"$ File synthetic.$et\nUNITS KN M C\n"
    log_bytes = b"ETABS synthetic solver log"
    generation = {
        "edb_sha256": hashlib.sha256(edb_bytes).hexdigest(),
        "export_sha256": hashlib.sha256(export_bytes).hexdigest(),
        "solver_log_sha256": hashlib.sha256(log_bytes).hexdigest(),
    }
    archive = {
        "observed_edb_sha256": generation["edb_sha256"],
        "model_export_base64": base64.b64encode(export_bytes).decode("ascii"),
        "log_base64": base64.b64encode(log_bytes).decode("ascii"),
    }
    return generation, archive


def _equivalent_static_tables_packet(generation: dict) -> dict:
    capture = seal({
        "action": "capture",
        "analysis_generation_proven": False,
        "captured_at_utc": "2026-12-29T00:00:00+00:00",
        "case_selection_before": [],
        "case_selection_during": ["RSX", "RSY", "EQX_ST", "EQY_ST"],
        "case_selection_after": [],
        "engineering_release": "NOT_READY",
        "table_reads": {
            "Base Reactions": {
                "table_key": "Base Reactions",
                "status": "CAPTURED",
                "row_count": 4,
                "field_metadata": {"status": "OK", "units_by_field": {"FX": "kN", "FY": "kN"}},
                "rows": [
                    {"OutputCase": "EQX_ST", "CaseType": "LinStatic", "StepType": "Static", "FX": "-1000", "FY": "0"},
                    {"OutputCase": "EQY_ST", "CaseType": "LinStatic", "StepType": "Static", "FX": "0", "FY": "-1100"},
                    {"OutputCase": "RSX", "CaseType": "LinRespSpec", "StepType": "Max", "FX": "960", "FY": "80"},
                    {"OutputCase": "RSY", "CaseType": "LinRespSpec", "StepType": "Max", "FX": "70", "FY": "1040"},
                ],
            },
            "Story Forces": {
                "table_key": "Story Forces",
                "status": "CAPTURED",
                "row_count": 4,
                "field_metadata": {"status": "OK", "units_by_field": {"VX": "kN", "VY": "kN"}},
                "rows": [
                    {"OutputCase": "EQX_ST", "CaseType": "LinStatic", "Location": "Bottom", "Story": "S1", "VX": "1000", "VY": "0"},
                    {"OutputCase": "EQX_ST", "CaseType": "LinStatic", "Location": "Bottom", "Story": "S2", "VX": "400", "VY": "0"},
                    {"OutputCase": "EQY_ST", "CaseType": "LinStatic", "Location": "Bottom", "Story": "S1", "VX": "0", "VY": "1100"},
                    {"OutputCase": "EQY_ST", "CaseType": "LinStatic", "Location": "Bottom", "Story": "S2", "VX": "0", "VY": "450"},
                ],
            },
            "Load Case Definitions - Response Spectrum": {
                "table_key": "Load Case Definitions - Response Spectrum",
                "status": "CAPTURED",
                "row_count": 2,
                "rows": [
                    {"Name": "RSX", "LoadName": "U1", "TransAccSF": "1.0"},
                    {"Name": "RSY", "LoadName": "U2", "TransAccSF": "1.0"},
                ],
            },
            "Section Cut Forces - Analysis": {
                "table_key": "Section Cut Forces - Analysis",
                "status": "NOT_FOUND",
                "row_count": 0,
                "rows": [],
            },
        },
    })
    return seal({
        "capture": capture,
        "combinations_restored": True,
        "generation": generation,
        "solved_cases": ["RSX", "RSY", "EQX_ST", "EQY_ST"],
    })


def _parent_payload(archive: dict) -> dict:
    return {
        "source_mode": "LIVE_ETABS",
        "model_profile": "GENERIC_TBDY2018_COEFFICIENTS",
        "analysis_archive": archive,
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


def _sls_packet(input_sha: str) -> dict:
    return seal({
        "schema": "tbdy.next.phase2-sls-shell-inputs.v1",
        "input_sha256": input_sha,
        "slab_flexure_inputs": {"panels": {}},
        "slab_serviceability_inputs": {"panels": {}},
        "beam_serviceability_inputs": {"beams": {}},
    })


class SliceG1EquivStaticBindTests(unittest.TestCase):
    def test_live_with_supplemental_auto_discovers_and_binds_both_sources(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            generation, archive = _generation_and_archive()
            parent = _parent_payload(archive)
            raw = json.dumps(parent, sort_keys=True, separators=(",", ":")).encode("utf-8")
            input_sha = hashlib.sha256(raw).hexdigest()

            cap_dir = root / "capture_run"
            sup_dir = cap_dir / "supplemental"
            sup_dir.mkdir(parents=True)
            (cap_dir / "input.source").write_bytes(raw)
            (cap_dir / "pier_forces.json").write_text(json.dumps({"schema": "pier", "piers": {}}), encoding="utf-8")
            (cap_dir / "analysis_archive.json").write_text(json.dumps(archive), encoding="utf-8")
            (sup_dir / "phase2_sls_shell_inputs.json").write_text(
                json.dumps(_sls_packet(input_sha)), encoding="utf-8"
            )
            (sup_dir / "equivalent_static_tables.json").write_text(
                json.dumps(_equivalent_static_tables_packet(generation)), encoding="utf-8"
            )

            seen_runs: list = []

            def _fake_run(payload, **kwargs):
                seen_runs.append(kwargs["run"])
                return {}

            fake_manifest = {
                "schema": "tbdy.next.project-run-manifest.v1",
                "mode": "LIVE_WHOLE_BUILDING",
                "run_id": "RUN-live-g1",
                "formal_compliance": "NOT_PROVEN",
                "engineering_release": "NOT_READY",
            }
            with mock.patch("tbdy_next.phase2_capture.run_phase2_capture", return_value={
                "run_dir": str(cap_dir),
                "model_profile": "GENERIC_TBDY2018_COEFFICIENTS",
            }), \
                 mock.patch("tbdy_next.project_runner._resolve_offline_preflight", return_value={
                     "gate_decision": "QUALIFIED_FOR_CALCULATION", "status_counts": {"PASS": 7}
                 }), \
                 mock.patch("tbdy_next.project_runner.prepare_pipeline_source") as mk_prep, \
                 mock.patch("tbdy_next.project_runner.EnginePipelineRunner") as runner_cls, \
                 mock.patch("tbdy_next.project_runner._emit_outputs", return_value=fake_manifest), \
                 mock.patch(
                     "tbdy_next.engineering.supplemental_sources.normalize_supplemental_inputs",
                     wraps=normalize_supplemental_inputs,
                 ) as norm_spy:
                mk_prep.return_value = mock.MagicMock(raw=raw, payload=parent)
                runner_cls.return_value.run.side_effect = _fake_run
                code, manifest = run_project(
                    out_dir=root / "out",
                    etabs_pid=12345,
                    whole_building=True,
                    with_supplemental=True,
                    profile="GENERIC_TBDY2018_COEFFICIENTS",
                )

            self.assertEqual(code, 0)
            self.assertEqual(manifest["engineering_release"], "NOT_READY")
            self.assertEqual(norm_spy.call_count, 1)
            raw_sup = norm_spy.call_args.args[0]
            self.assertIn("phase2_sls_shell_inputs", raw_sup)
            self.assertIn("equivalent_static_tables", raw_sup)
            self.assertEqual(len(seen_runs), 1)
            self.assertIn("sls-shell-source", seen_runs[0].supplemental_inputs)
            self.assertIn("equivalent-static-source", seen_runs[0].supplemental_inputs)
            self.assertEqual(
                seen_runs[0].supplemental_inputs["equivalent-static-source"]["source_role"],
                "SAME_GENERATION",
            )

    def test_offline_cli_equivalent_static_source_binds_without_sls_source(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            generation, archive = _generation_and_archive()
            parent = _parent_payload(archive)
            raw = json.dumps(parent, sort_keys=True, separators=(",", ":")).encode("utf-8")
            src = root / "input.source"
            src.write_bytes(raw)
            eq_path = root / "equivalent_static_tables.json"
            eq_path.write_text(json.dumps(_equivalent_static_tables_packet(generation)), encoding="utf-8")

            seen_runs: list = []

            def _fake_run(payload, **kwargs):
                seen_runs.append(kwargs["run"])
                return {}

            fake_manifest = {
                "schema": "tbdy.next.project-run-manifest.v1",
                "mode": "OFFLINE_WHOLE_BUILDING",
                "run_id": "RUN-off-g1",
                "formal_compliance": "NOT_PROVEN",
                "engineering_release": "NOT_READY",
            }
            buf = io.StringIO()
            with mock.patch("tbdy_next.project_runner._resolve_offline_preflight", return_value={
                "gate_decision": "QUALIFIED_FOR_CALCULATION", "status_counts": {"PASS": 7}
            }), \
                 mock.patch("tbdy_next.project_runner.prepare_pipeline_source") as mk_prep, \
                 mock.patch("tbdy_next.project_runner.EnginePipelineRunner") as runner_cls, \
                 mock.patch("tbdy_next.project_runner._emit_outputs", return_value=fake_manifest), \
                 redirect_stdout(buf):
                mk_prep.return_value = mock.MagicMock(raw=raw, payload=parent)
                runner_cls.return_value.run.side_effect = _fake_run
                rc = cli.main([
                    "run-project",
                    "--source", str(src),
                    "--out", str(root / "out"),
                    "--profile", "GENERIC_TBDY2018_COEFFICIENTS",
                    "--whole-building",
                    "--equivalent-static-source", str(eq_path),
                ])

            self.assertEqual(rc, 0)
            out = json.loads(buf.getvalue())
            self.assertEqual(out["formal_compliance"], "NOT_PROVEN")
            self.assertEqual(out["engineering_release"], "NOT_READY")
            self.assertEqual(len(seen_runs), 1)
            self.assertIn("equivalent-static-source", seen_runs[0].supplemental_inputs)
            self.assertNotIn("sls-shell-source", seen_runs[0].supplemental_inputs)

    def test_missing_or_symlink_equivalent_static_source_fails_closed(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            generation, archive = _generation_and_archive()
            parent = _parent_payload(archive)
            raw = json.dumps(parent, sort_keys=True, separators=(",", ":")).encode("utf-8")
            src = root / "input.source"
            src.write_bytes(raw)
            missing = root / "does_not_exist.json"

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli.main([
                    "run-project",
                    "--source", str(src),
                    "--out", str(root / "out_missing"),
                    "--profile", "GENERIC_TBDY2018_COEFFICIENTS",
                    "--equivalent-static-source", str(missing),
                ])
            self.assertEqual(rc, 2)
            rejected = json.loads(buf.getvalue())
            self.assertEqual(rejected["status"], "REJECTED")
            self.assertEqual(rejected["engineering_release"], "NOT_READY")

            target = root / "real_eq.json"
            target.write_text(json.dumps(_equivalent_static_tables_packet(generation)), encoding="utf-8")
            link = root / "link_eq.json"
            try:
                os.symlink(target, link)
                symlink_patch = mock.nullcontext()
            except OSError:
                link.write_text(target.read_text(encoding="utf-8"), encoding="utf-8")
                symlink_patch = mock.patch.object(
                    Path, "is_symlink", autospec=True, side_effect=lambda p: p == link
                )

            buf2 = io.StringIO()
            with symlink_patch, redirect_stdout(buf2):
                rc_sym = cli.main([
                    "run-project",
                    "--source", str(src),
                    "--out", str(root / "out_symlink"),
                    "--profile", "GENERIC_TBDY2018_COEFFICIENTS",
                    "--equivalent-static-source", str(link),
                ])
            self.assertEqual(rc_sym, 2)
            rejected_sym = json.loads(buf2.getvalue())
            self.assertEqual(rejected_sym["status"], "REJECTED")
            self.assertIn("SOURCE_PATH_MISSING_OR_UNSAFE", rejected_sym["reason"])

            # Without equivalent-static-source, supplemental_inputs must remain None (never fabricated).
            seen_runs: list = []
            with mock.patch("tbdy_next.project_runner._resolve_offline_preflight", return_value={
                "gate_decision": "QUALIFIED_FOR_CALCULATION", "status_counts": {"PASS": 7}
            }), \
                 mock.patch("tbdy_next.project_runner.prepare_pipeline_source") as mk_prep, \
                 mock.patch("tbdy_next.project_runner.EnginePipelineRunner") as runner_cls, \
                 mock.patch("tbdy_next.project_runner._emit_outputs", return_value={
                     "formal_compliance": "NOT_PROVEN", "engineering_release": "NOT_READY"
                 }):
                mk_prep.return_value = mock.MagicMock(raw=raw, payload=parent)
                runner_cls.return_value.run.side_effect = lambda p, **kw: seen_runs.append(kw["run"]) or {}
                code_none, _ = run_project(
                    out_dir=root / "out_none",
                    source_path=src,
                    profile="GENERIC_TBDY2018_COEFFICIENTS",
                )
            self.assertEqual(code_none, 0)
            self.assertIsNone(seen_runs[0].supplemental_inputs)

    def test_real_equivalent_static_schema_normalizes_and_computes_native_v07_v08(self) -> None:
        generation, archive = _generation_and_archive()
        packet = _equivalent_static_tables_packet(generation)
        input_sha = "a" * 64
        normalized = normalize_supplemental_inputs(
            {"equivalent_static_tables": packet},
            input_sha=input_sha,
            source={"analysis_archive": archive},
        )
        self.assertIn("equivalent-static-source", normalized)
        eq_src = normalized["equivalent-static-source"]
        self.assertEqual(eq_src["source_role"], "SAME_GENERATION")

        forces = project_native_storey_forces(eq_src["packet"])
        self.assertIsNotNone(forces)
        self.assertEqual(forces["expected_rows"], 4)
        scaling = evaluate_native_modal_base_shear_scaling(eq_src["packet"], forces)
        self.assertIsNotNone(scaling)
        self.assertEqual(scaling["status"], "WITHIN_LIMIT")
        self.assertEqual(scaling["governing_gamma_e"], "0.90")
        self.assertEqual(scaling["formal_compliance"], "NOT_PROVEN")
        self.assertEqual(scaling["engineering_release"], "NOT_READY")

    def test_g1_modified_files_not_in_g2_contract_fingerprint(self) -> None:
        src = inspect.getsource(g2_contract.frame_implementation_sha256)
        for rel in ("project_runner.py", "cli.py"):
            self.assertNotIn(rel, src)


if __name__ == "__main__":
    unittest.main()
