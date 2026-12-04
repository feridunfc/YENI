"""Offline CLI-to-HTTP regressions for whole-building supplemental source packets and method parity."""
import ast
from contextlib import redirect_stdout
from http.client import HTTPConnection
import io
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

from tbdy_next.cli import main
from tbdy_next.engineering.pipeline_snapshot import (
    DISPLAY_ONLY_MODULES, _digest, method_fingerprint, read_snapshot,
)
from tbdy_next.web import WorkspaceHTTPServer, make_handler
from vertical_slice_fixture import source_and_request


def _drift_reference_packet() -> dict:
    doc = {
        "report": "Example",
        "project": "Reference",
        "pdf_sha256": "a" * 64,
        "page": 2,
        "basis_page": 1,
        "stories": ["L"],
        "R": {"X": "8", "Y": "8"},
        "I": "1",
        "lambda": {"X": "0.3999", "Y": "0.3999"},
        "material": "RC",
        "connection": "ADHERED_BRITTLE",
        "reported_limit": "0.008",
        "rows": [{
            "story": "L",
            "direction": "X",
            "eccentricity": "+5%",
            "member": "C1",
            "height_m": "3.00",
            "reduced_mm": "3.75",
            "effective_mm": "30.00",
            "ratio": "0.00400",
        }],
    }
    return {"schema": "tbdy.next.drift-report-input.v1", "documents": [doc]}


def _foreign_static_tables_packet() -> dict:
    return {
        "capture": {"action": "capture", "table_reads": {}, "selection_restored": True, "model_locked": True, "model_units_code": 6},
        "combinations_restored": True,
        "generation": {"edb_sha256": "1" * 64, "export_sha256": "2" * 64, "solver_log_sha256": "3" * 64},
        "payload_sha256": "4" * 64,
        "solved_cases": {"LC_EQX": 4, "LC_EQY": 4},
    }


def _http_replay(output: Path, run_name: str, *, base_run_name: str | None = None, fetch_artifacts: bool = False):
    def forbid_capture(*args, **kwargs):
        raise AssertionError("Verified replay attempted live acquisition")

    with WorkspaceHTTPServer(("127.0.0.1", 0), make_handler(output, live_capture=forbid_capture)) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            client = HTTPConnection("127.0.0.1", server.server_port, timeout=30)
            try:
                body = {
                    "base_run_id": base_run_name or run_name,
                    "whole_building": True,
                    "verified_run_id": run_name,
                }
                client.request("POST", "/api/apply-rebar-selection", json.dumps(body),
                               {"Content-Type": "application/json"})
                response = client.getresponse()
                status, reply = response.status, json.load(response)
                exported = printed = None
                if fetch_artifacts and status == 200:
                    client.request("GET", f"/api/export-checks?run_id={run_name}")
                    exp_res = client.getresponse()
                    assert exp_res.status == 200
                    exported = json.load(exp_res)
                    client.request("GET", f"/report/print?run_id={run_name}")
                    prt_res = client.getresponse()
                    assert prt_res.status == 200
                    printed = prt_res.read()
                return status, reply, exported, printed
            finally:
                client.close()
        finally:
            server.shutdown()
            thread.join()


class WholeBuildingPacketReplayTests(unittest.TestCase):
    def setUp(self):
        # A genuinely incomplete plan is a valid source input with a scoped HOLD.
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        source, plan, output = self.work / "input.json", self.work / "plan.json", self.work / "runs"
        raw, _ = source_and_request()
        source.write_bytes(raw)
        packet = {"schema": "tbdy.next.floor-opening-plan.v1", "story": "L", "inventory_complete": False}
        plan.write_text(json.dumps(packet), encoding="utf-8")
        stream = io.StringIO()
        with redirect_stdout(stream):
            code = main(["run-pipeline", "--whole-building", "--source", str(source), "--case", "Modal",
                         "--floor-opening-plan", str(plan), "--out", str(output)])
        self.assertEqual(code, 0, stream.getvalue())
        self.summary = json.loads(stream.getvalue())
        self.directory = Path(self.summary["run_dir"])
        self.snapshot = read_snapshot(self.directory, input_sha=self.summary["input_sha256"])
        self.assertEqual(self.snapshot["method"], method_fingerprint())
        self.assertIn("building_design", self.snapshot["results"])
        self.assertIn("floor-opening-source", [item["stage"] for item in self.snapshot["stage_inventory"]])
        self.assertTrue((self.directory / "report.html").is_file())
        self.status, self.reply, self.exported, self.printed = _http_replay(
            output, self.directory.name, fetch_artifacts=True,
        )

    def test_verified_http_reopens_the_cli_run_with_its_floor_packet(self):
        self.assertEqual(self.status, 200, self.reply)
        self.assertEqual(self.reply["run_id"], self.directory.name)
        self.assertEqual(self.reply["source"], "VERIFIED_SAME_METHOD_ARCHIVE")
        self.assertEqual(
            self.reply["stage_projection"]["building_sha256"],
            _digest(self.snapshot["results"]["building_design"]),
        )
        cli_projection = json.loads((self.directory / "cli-stage-projection.json").read_text(encoding="utf-8"))
        self.assertEqual(cli_projection, self.reply["stage_projection"])
        self.assertIn("floor-opening-source", cli_projection["supplemental_sources"])
        self.assertEqual(self.printed, (self.directory / "report.html").read_bytes())
        accounting = self.exported["v01_v36_accounting"]
        self.assertEqual(accounting["card_count"], 36)
        cards = {row["card"]: row for row in accounting["cards"]}
        self.assertIsNone(cards["V36"]["expected"])
        self.assertEqual(cards["V36"]["disposition"], "HOLD_MISSING_INPUT")
        section = self.printed.split(b'id="building-card-coverage"', 1)[1].split(b"</section>", 1)[0]
        for card in cards:
            self.assertIn((">" + card + "<").encode(), section)
        self.assertEqual(accounting["supplemental_sources_supplied"], ["floor-opening-source"])

    def test_multi_packet_whole_building_cli_seals_and_replays_over_http(self):
        source = self.work / "input.json"
        plan = self.work / "plan.json"
        drift_ref = self.work / "drift-ref.json"
        drift_ref.write_text(json.dumps(_drift_reference_packet()), encoding="utf-8")
        out = self.work / "multi-runs"
        stream = io.StringIO()
        from tbdy_next.verification.drift_report import compare_drift_reports
        with (redirect_stdout(stream),
              patch("tbdy_next.verification.drift_report.compare_drift_reports",
                    wraps=compare_drift_reports) as compare):
            code = main([
                "run-pipeline", "--whole-building", "--source", str(source), "--case", "Modal",
                "--drift-reference", str(drift_ref),
                "--floor-opening-plan", str(plan),
                "--out", str(out),
            ])
        self.assertEqual(code, 0, stream.getvalue())
        compare.assert_called_once()
        summary = json.loads(stream.getvalue())
        run_dir = Path(summary["run_dir"])
        status, reply, exported, printed = _http_replay(out, run_dir.name, fetch_artifacts=True)
        self.assertEqual(status, 200, reply)
        self.assertEqual(
            list(reply["stage_projection"]["supplemental_sources"]),
            ["drift-reference-source", "floor-opening-source"],
        )
        self.assertEqual(exported["drift_report_comparison"]["agreed"], 1)
        reopened = io.StringIO()
        with redirect_stdout(reopened):
            self.assertEqual(main(["reopen-pipeline", "--out", str(out), "--run-id", run_dir.name]), 0)
        verified = json.loads(reopened.getvalue())
        self.assertEqual(verified["stage_projection"], reply["stage_projection"])
        self.assertEqual(verified["v01_v36_accounting"], exported["v01_v36_accounting"])
        self.assertEqual(verified["results_sha256"], summary["engine_snapshot"]["results_sha256"])
        self.assertEqual(printed, (run_dir / "report.html").read_bytes())

    def test_unbound_static_generation_is_rejected_even_without_storey_results(self):
        from tbdy_next.etabs_source_gateway_windows import seal
        from tbdy_next.engineering.supplemental_sources import normalize_supplemental_inputs

        packet = _foreign_static_tables_packet()
        del packet["payload_sha256"]
        seal(packet["capture"])
        seal(packet)
        with self.assertRaisesRegex(ValueError, "SUPPLEMENTAL_PRIMARY_GENERATION_UNAVAILABLE"):
            normalize_supplemental_inputs({"equivalent_static_tables": packet}, input_sha="0" * 64, source={})
        primary = {"analysis_archive": {"model_export_base64": "YQ==", "observed_edb_sha256": "1" * 64,
                                         "log_base64": "Yg=="}}
        with self.assertRaisesRegex(ValueError, "SUPPLEMENTAL_PRIMARY_GENERATION_MISMATCH"):
            normalize_supplemental_inputs({"equivalent_static_tables": packet}, input_sha="0" * 64, source=primary)
        readback = {**packet["generation"], "prior_export_sha256": "5" * 64, "rows": [{"direction": "X"}]}
        with self.assertRaisesRegex(ValueError, "SUPPLEMENTAL_PRIMARY_GENERATION_MISMATCH"):
            normalize_supplemental_inputs({"equivalent_static_tables": packet, "equivalent_static_readback": readback,
                                           "equivalent_static_export": b"revised"}, input_sha="0" * 64, source=primary)
        packet["solved_cases"] = {}
        with self.assertRaisesRegex(ValueError, "SOURCE_SHA256_MISMATCH"):
            normalize_supplemental_inputs({"equivalent_static_tables": packet}, input_sha="0" * 64, source={})

    def test_foreign_or_altered_supplemental_inputs_fail_closed(self):
        source = self.work / "input.json"
        bad_raft = self.work / "bad-raft.json"
        bad_raft.write_text(json.dumps({
            "schema": "tbdy.next.raft-contact-source.v1",
            "input_sha256": "f" * 64,
            "solved_sha256": "e" * 64,
            "case": "Grav_Service",
            "joints": {"1": {"xyz_m": [0, 0, 0], "support_area_m2": 1.0, "cases": {}}},
        }), encoding="utf-8")
        stream = io.StringIO()
        with redirect_stdout(stream):
            code = main([
                "run-pipeline", "--whole-building", "--source", str(source), "--case", "Modal",
                "--raft-contact-source", str(bad_raft), "--out", str(self.work / "rejected"),
            ])
        self.assertEqual(code, 2)
        self.assertIn("SUPPLEMENTAL_INPUT_SHA256_MISMATCH:raft-contact-source", stream.getvalue())

        # Tampering with a sealed supplemental receipt on disk must fail HTTP verification.
        clean_out = self.work / "runs"
        untampered_stream = io.StringIO()
        with redirect_stdout(untampered_stream):
            code = main(["run-pipeline", "--whole-building", "--source", str(source), "--case", "Modal",
                         "--out", str(clean_out)])
        self.assertEqual(code, 0)
        clean_base = Path(json.loads(untampered_stream.getvalue())["run_dir"]).name

        receipt_file = next(self.directory.glob("*-floor-opening-source.json"))
        tampered = json.loads(receipt_file.read_text(encoding="utf-8"))
        tampered["payload"]["story"] = "TAMPERED"
        receipt_file.write_text(json.dumps(tampered), encoding="utf-8")
        status_via_clean_base, reply_clean_base, _, _ = _http_replay(
            clean_out, self.directory.name, base_run_name=clean_base,
        )
        self.assertEqual(status_via_clean_base, 422, reply_clean_base)
        self.assertIn("PIPELINE_STAGE_RECEIPT_INVALID:floor-opening-source", reply_clean_base["reason"])
        status_self_base, _, _, _ = _http_replay(clean_out, self.directory.name)
        self.assertEqual(status_self_base, 404)

    def test_method_fingerprint_crlf_and_display_vs_calculation_sensitivity(self):
        import tbdy_next
        pkg_src = Path(tbdy_next.__file__).resolve().parent
        with TemporaryDirectory() as tmp:
            copied = Path(tmp) / "tbdy_next"
            shutil.copytree(pkg_src, copied, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            fake_snapshot_file = copied / "engineering" / "pipeline_snapshot.py"
            with patch("tbdy_next.engineering.pipeline_snapshot.__file__", str(fake_snapshot_file)):
                baseline = method_fingerprint()
                # Convert CRLF <-> LF on a calculation file and a config file: fingerprint must not change.
                calc_target = copied / "column_engine" / "ts500_column.py"
                cfg_target = copied / "config" / "design_combination_groups.json"
                for path in (calc_target, cfg_target):
                    lf = path.read_bytes().replace(b"\r\n", b"\n")
                    path.write_bytes(lf.replace(b"\n", b"\r\n"))
                self.assertEqual(method_fingerprint(), baseline)

                # Display-only change must NOT invalidate numerical method fingerprint.
                display_target = copied / "reporting.py"
                display_target.write_bytes(display_target.read_bytes() + b"\n# display-only css tweak\n")
                self.assertEqual(method_fingerprint(), baseline)

                # Numerical calculation change MUST invalidate method fingerprint.
                calc_orig = calc_target.read_bytes()
                calc_target.write_bytes(calc_orig + b"\n# numerical kernel revision\n")
                self.assertNotEqual(method_fingerprint()["package_sha256"], baseline["package_sha256"])
                calc_target.write_bytes(calc_orig)
                self.assertEqual(method_fingerprint(), baseline)

                # Packaged configuration change MUST invalidate method fingerprint.
                cfg_orig = cfg_target.read_bytes()
                cfg_data = json.loads(cfg_orig)
                cfg_data["_fingerprint_probe"] = True
                cfg_target.write_text(json.dumps(cfg_data), encoding="utf-8")
                self.assertNotEqual(method_fingerprint()["configuration_sha256"], baseline["configuration_sha256"])

        # Verify no fingerprinted calculation module imports a display-only module at module top level.
        display_stems = {Path(name).stem for name in DISPLAY_ONLY_MODULES}
        for py in sorted(pkg_src.rglob("*.py")):
            rel = py.relative_to(pkg_src).as_posix()
            if rel in DISPLAY_ONLY_MODULES or rel in ("web.py", "cli.py"):
                continue
            tree = ast.parse(py.read_text(encoding="utf-8"), filename=rel)
            for node in tree.body:
                if isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[-1] in display_stems:
                    self.fail(f"Calculation module {rel} imports display module {node.module} at top level")


if __name__ == "__main__":
    unittest.main()
