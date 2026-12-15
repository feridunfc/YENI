import importlib.util
import json
import re
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import Mock, patch

from tbdy_next.archive_blobs import archive_bytes
from tbdy_next.etabs_source_gateway_windows import SourceError


_SPEC = importlib.util.spec_from_file_location(
    "capture_phase2_full_building",
    Path(__file__).resolve().parents[1] / "tools" / "capture_phase2_full_building.py",
)
assert _SPEC is not None and _SPEC.loader is not None
capture_tool = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(capture_tool)


def _table(key, rows):
    fields = sorted(rows[0].keys()) if rows else []
    return {
        "table_key": key,
        "status": "CAPTURED",
        "row_count": len(rows),
        "fields": fields,
        "rows": rows,
        "field_metadata": {
            "status": "OK",
            "field_keys": fields,
            "units_by_field": {k: "" for k in fields},
        },
    }


def _make_basis_probe(*, include_grav_service=True, drop_combo=None, drop_case=None):
    case_specs = [
        ("Modal", "Modal - Eigen"),
        ("RSX", "Response Spectrum"),
        ("RSY", "Response Spectrum"),
        ("LC_DL", "Linear Static"),
        ("LC_EQX", "Linear Static"),
        ("LC_EQY", "Linear Static"),
    ]
    case_rows = [
        {"Name": name, "Type": case_type, "GUID": f"case-guid-{name}"}
        for name, case_type in case_specs
        if name != drop_case
    ]
    static_rows = [
        {"Name": name, "StiffType": "Zero Initial Conditions", "NonlinCase": "None"}
        for name in ("LC_DL", "LC_EQX", "LC_EQY")
        if name != drop_case
    ]
    combo_names = sorted(
        {
            name
            for group in capture_tool.DEFAULT_DESIGN_ASSIGNMENT["groups"].values()
            for name in group
        }
    )
    if include_grav_service and "Grav_Service" not in combo_names:
        combo_names.append("Grav_Service")
    if drop_combo is not None:
        combo_names = [name for name in combo_names if name != drop_combo]

    combo_rows = [
        {
            "Name": name,
            "Type": "Linear Add",
            "LoadName": "LC_DL",
            "SF": "1.4",
            "IsAuto": "No",
            "GUID": f"combo-guid-{name}",
        }
        for name in combo_names
    ]
    design_rows = [{"ComboType": "Strength", "ComboName": "Grav_Ult"}]

    return {
        "schema": "tbdy.next.vs04e.basis-source-probe.v1",
        "source_mode": "LIVE_ETABS",
        "read_only_invariant_proven": True,
        "units_before": 6,
        "units_after": 6,
        "display_cases_before": ["Modal"],
        "display_cases_after": ["Modal"],
        "table_reads": {
            "Load Case Definitions - Summary": _table(
                "Load Case Definitions - Summary", case_rows
            ),
            "Load Case Definitions - Linear Static": _table(
                "Load Case Definitions - Linear Static", static_rows
            ),
            "Load Combination Definitions": _table(
                "Load Combination Definitions", combo_rows
            ),
            "Concrete Frame Design Load Combination Data": _table(
                "Concrete Frame Design Load Combination Data", design_rows
            ),
        },
    }


class Phase2CaptureContractTests(unittest.TestCase):
    def test_build_column_axial_request_binds_hash_and_clears_column_strength_plan(self):
        edb_path = r"C:\tmp\B-BLOK_Revised.EDB"
        probe = _make_basis_probe()

        req = capture_tool.build_column_axial_request(edb_path, probe)

        self.assertEqual(req["combination_source"], "ASSIGNED_DESIGN")
        self.assertEqual(req["pmm_member"], "ALL")
        self.assertEqual(req["reference_static_cases"], ["LC_EQX", "LC_EQY"])

        digest = req["combination_graph_sha256"]
        self.assertIsNotNone(re.fullmatch(r"[0-9a-f]{64}", digest))

        snapshot = {
            "source_mode": "LIVE_ETABS",
            "capture_metadata": {
                "model_filename": edb_path,
                "vs04_same_session_capture": True,
            },
            "vs04_basis_probe": probe,
        }
        plan = capture_tool.column_strength_plan(snapshot, req)
        self.assertEqual(plan["blockers"], [])

    def test_build_column_axial_request_rejects_missing_inputs(self):
        edb_path = r"C:\tmp\B-BLOK_Revised.EDB"

        with self.assertRaisesRegex(ValueError, "ASSIGNED_COMBINATIONS_MISSING"):
            capture_tool.build_column_axial_request(
                edb_path,
                _make_basis_probe(drop_combo="Grav_Ult"),
            )

        with self.assertRaisesRegex(ValueError, "REFERENCE_STATIC_CASES_MISSING"):
            capture_tool.build_column_axial_request(
                edb_path,
                _make_basis_probe(drop_case="LC_EQX"),
            )

        probe = _make_basis_probe()
        probe["table_reads"] = {}
        with self.assertRaisesRegex(ValueError, "COMBINATION_DEFINITIONS_UNVERIFIED"):
            capture_tool.build_column_axial_request(edb_path, probe)

    def test_build_analysis_archive_and_sidecar_fallback(self):
        source_sha = "a" * 64
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            edb = root / "B-BLOK.EDB"
            et = root / "B-BLOK.$et"
            log = root / "B-BLOK.LOG"
            edb.write_bytes(b"edb-bytes")
            et.write_bytes(b"export-bytes")
            log.write_bytes(b"log-bytes")

            archive = capture_tool.build_analysis_archive(edb, source_sha)
            self.assertEqual(archive["schema"], "tbdy.next.etabs-solver-archive.v1")
            self.assertEqual(archive["source_data_sha256"], source_sha)
            self.assertEqual(
                archive["observed_edb_sha256"], sha256(b"edb-bytes").hexdigest()
            )

            sidecar = root / "sidecar"
            sidecar.mkdir()
            edb2 = root / "B-BLOK_SIDECAR.EDB"
            edb2.write_bytes(b"edb2")
            (sidecar / "B-BLOK_SIDECAR.$et").write_bytes(b"et2")
            (sidecar / "B-BLOK_SIDECAR.LOG").write_bytes(b"log2")

            archive2 = capture_tool.build_analysis_archive(
                edb2, source_sha, sidecar_dir=sidecar
            )
            self.assertEqual(archive2["schema"], "tbdy.next.etabs-solver-archive.v1")

            edb3 = root / "B-BLOK_MISSING_LOG.EDB"
            edb3.write_bytes(b"edb3")
            (root / "B-BLOK_MISSING_LOG.$et").write_bytes(b"et3")

            with self.assertRaises(FileNotFoundError):
                capture_tool.build_analysis_archive(edb3, source_sha)

            edb4 = root / "B-BLOK_BIN_ET.EDB"
            edb4.write_bytes(b"edb4")
            (root / "B-BLOK_BIN_ET.LOG").write_bytes(b"log4")
            (root / "B-BLOK_BIN_ET.$et").write_bytes(b"ETABS           23.05\x00\x89PNG")
            with self.assertRaisesRegex(ValueError, "MODEL_EXPORT_IS_BINARY_NOT_TEXT_E2K"):
                capture_tool.build_analysis_archive(edb4, source_sha)
            (sidecar / "B-BLOK_BIN_ET.$et").write_bytes(b"$ text export\n")
            archive4 = capture_tool.build_analysis_archive(
                edb4, source_sha, sidecar_dir=sidecar
            )
            self.assertEqual(archive4["schema"], "tbdy.next.etabs-solver-archive.v1")

    def test_verify_cases_solved_rejects_unsolved_cases(self):
        sap = Mock()
        sap.Analyze.GetCaseStatus.return_value = (
            3,
            ["Modal", "RSX", "RSY"],
            [4, 1, 1],
            0,
        )

        self.assertEqual(
            capture_tool.verify_cases_solved(sap, {"Modal"}),
            {"Modal": 4},
        )
        with self.assertRaisesRegex(SourceError, "UNSOLVED_LOAD_CASES: RSX, RSY"):
            capture_tool.verify_cases_solved(sap, {"Modal", "RSX", "RSY"})

    def test_run_phase2_capture_end_to_end_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            edb_path = root / "B-BLOK_Revised.EDB"
            edb_path.write_bytes(b"edb")
            (root / "B-BLOK_Revised.$et").write_bytes(b"export")
            (root / "B-BLOK_Revised.LOG").write_bytes(b"log")
            out_dir = root / "full-capture"

            probe = _make_basis_probe()
            fake_sap = Mock()
            fake_sap.Analyze.GetCaseStatus.return_value = (
                6,
                ["Modal", "RSX", "RSY", "LC_DL", "LC_EQX", "LC_EQY"],
                [4, 4, 4, 4, 4, 4],
                0,
            )
            fake_payload = {
                "source_mode": "LIVE_ETABS",
                "capture_metadata": {
                    "model_filename": str(edb_path),
                    "vs04_same_session_capture": True,
                },
                "vs04_basis_probe": probe,
                "column_axial": {
                    "force_source": {
                        "schema": "tbdy.next.etabs-frame-force-source.v1"
                    }
                },
            }

            with (
                patch.object(
                    capture_tool,
                    "_with_etabs",
                    side_effect=lambda pid, fn: fn(fake_sap),
                ) as with_etabs_mock,
                patch.object(
                    capture_tool,
                    "_prepare_etabs_session",
                    return_value=(str(edb_path), {}, {}),
                ),
                patch.object(capture_tool, "capture_basis_probe", return_value=probe),
                patch.object(
                    capture_tool,
                    "read_quick_suite_from_running_etabs",
                    return_value=fake_payload,
                ),
                patch.object(
                    capture_tool,
                    "capture_assigned_pier_forces",
                    return_value={
                        "schema": "tbdy.next.original-pier-read.v1",
                        "status": "CAPTURED",
                    },
                ),
                patch("tbdy_next.archive_blobs.PACK_THRESHOLD", 10),
            ):
                summary = capture_tool.run_phase2_capture(
                    etabs_pid=57856,
                    out_dir=out_dir,
                    modal_case="Modal",
                    wall_modes=True,
                )

                run_dir = Path(summary["run_dir"])
                self.assertTrue(run_dir.name.startswith("RUN-"))
                for filename in capture_tool.OUTPUT_FILENAMES:
                    self.assertTrue((run_dir / filename).exists(), filename)
                self.assertTrue(
                    (out_dir / ".archive-blobs" / f"{summary['parent_input_sha256']}.gz").exists()
                )

                self.assertEqual(
                    sha256(archive_bytes(run_dir / "input.source")).hexdigest(),
                    summary["parent_input_sha256"],
                )
                archive = json.loads(
                    (run_dir / "analysis_archive.json").read_text(encoding="utf-8")
                )
                self.assertEqual(
                    archive["source_data_sha256"],
                    summary["parent_input_sha256"],
                )

            self.assertEqual(
                capture_tool.main(["--etabs-pid", "0", "--out", str(root)]),
                2,
            )


if __name__ == "__main__":
    unittest.main()
