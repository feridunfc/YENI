"""Printed reference values keep their precision and never fill missing project rows."""
import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from copy import deepcopy
from decimal import Decimal

from tbdy_next.reporting import _drift_reference_table
from tbdy_next.verification.drift_report import compare_drift_reports


class DriftReportTest(unittest.TestCase):
    def setUp(self):
        doc = {"report": "Example", "project": "Reference", "pdf_sha256": "a" * 64, "page": 2,
               "basis_page": 1, "stories": ["L1"], "R": {"X": "8", "Y": "8"}, "I": "1",
               "lambda": {"X": "0.3999", "Y": "0.3999"}, "material": "RC",
               "connection": "ADHERED_BRITTLE", "reported_limit": "0.008"}
        self.row = {"story": "L1", "direction": "X", "eccentricity": "+5%", "member": "C1",
                    "height_m": "4.50", "reduced_mm": "5.61", "effective_mm": "44.91", "ratio": "0.00399"}
        doc["rows"] = [self.row]
        self.packet = {"schema": "tbdy.next.drift-report-input.v1", "documents": [doc]}

    def test_rounding_and_missing_eccentricities(self):
        result = compare_drift_reports(self.packet)
        self.assertEqual((result["expected"], result["compared"], result["agreed"]), (4, 1, 1))
        self.assertEqual(Decimal(result["rows"][0]["effective_mm"]), Decimal("44.88"))
        table = _drift_reference_table(result)
        self.assertEqual([len(row) for row in table["rows"]], [len(table["headers"])] * 4)
        self.assertEqual(table["rows"][1][-1], "Missing source row")

    def test_published_difference_does_not_change_the_calculated_ratio(self):
        before = compare_drift_reports(self.packet)["rows"][0]
        self.row["effective_mm"] = "44.49"
        after = compare_drift_reports(self.packet)["rows"][0]
        self.assertEqual(after["ratio"], before["ratio"])
        self.assertEqual(after["status"], "DISAGREES")
        self.assertTrue(after["within_limit"])

    def test_a_real_zero_and_an_exceedance(self):
        self.row.update(reduced_mm="0.00", effective_mm="0.00", ratio="0.00000")
        self.assertEqual(compare_drift_reports(self.packet)["agreed"], 1)
        self.row.update(reduced_mm="22.50", effective_mm="180.00", ratio="0.01600")
        row = compare_drift_reports(self.packet)["rows"][0]
        self.assertEqual(row["status"], "AGREES_AT_PRINTED_PRECISION")
        self.assertFalse(row["within_limit"])

    def test_duplicate_or_unknown_key(self):
        rows = self.packet["documents"][0]["rows"]
        rows.append(deepcopy(self.row))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            compare_drift_reports(self.packet)
        rows.pop()
        self.row["story"] = "L2"
        with self.assertRaisesRegex(ValueError, "unexpected"):
            compare_drift_reports(self.packet)

    def test_cli_seals_reference_for_the_report_without_the_original_reference_file(self):
        from tbdy_next.cli import main
        from tbdy_next.reporting import build_complete_report, build_printable_html
        from vertical_slice_fixture import source_and_request

        raw, request = source_and_request()
        with TemporaryDirectory() as temp:
            root = Path(temp)
            source, scenario, reference = (root / name for name in ("input.json", "scenario.json", "ref.json"))
            source.write_bytes(raw)
            scenario.write_text(json.dumps(request), encoding="utf8")
            reference.write_text(json.dumps(self.packet), encoding="utf8")
            archive = root / "runs"
            output = io.StringIO()
            with redirect_stdout(output):
                code = main(["run-pipeline", "--source", str(source), "--case", "Modal", "--out", str(archive),
                             "--design-scenario", str(scenario), "--drift-reference", str(reference)])
            self.assertEqual(code, 0, output.getvalue())
            run = Path(json.loads(output.getvalue())["run_dir"])
            reference.unlink()
            report = build_complete_report(archive, run.name)
            self.assertEqual(report["drift_report_comparison"]["input"], self.packet)
            self.assertEqual(len(report["drift_reference_table"]["rows"]), 4)
            self.assertIn("44.8800 / 44.91", build_printable_html(report))
