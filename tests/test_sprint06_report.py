"""Sprint 06 sealed-report wiring: V27–V32 owners surface explicit missing-input rows.

The public synthetic fixture carries no shell/SLS/diaphragm demand packets, so
every slab, beam and diaphragm row must stay an open HOLD_MISSING_INPUT record
in the sealed report and the printable sections, never a silent zero verdict.
"""
from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tbdy_next.cli import main
from tbdy_next.engineering.design_scenario import _digest, _source_data
from tbdy_next.engineering.pipeline_snapshot import read_snapshot
from tbdy_next.reporting import build_complete_report, build_printable_html
from vertical_slice_fixture import source_and_request


def slab_panel_source():
    """Add one cast-in-place slab panel to the fixture without any demand packet."""
    raw, request = source_and_request()
    source = json.loads(raw)
    b1 = source["vs06_b1_geometry_source"]
    areas = b1["table_reads"]["Area Assignments - Section Properties"]
    areas["rows"].append(dict(UniqueName="S1", Story="S1", Label="S1", PropType="Slab", SectProp="S15"))
    areas["row_count"] = len(areas["rows"])
    b1["payload_sha256"] = _digest({k: v for k, v in b1.items() if k != "payload_sha256"})
    props = source["column_axial"]["r10_source"]["table_reads"]["Slab Property Definitions"]
    props["rows"].append(dict(Name="S15", PropType="Slab", ModelType="Shell-Thin", Thickness=".15"))
    props["row_count"] = len(props["rows"])
    raw = json.dumps(source, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    request = deepcopy(request)
    request["parent_input_sha256"] = sha256(raw).hexdigest()
    for key in ("analysis_basis", "second_order_basis"):
        request[key]["source_data_sha256"] = _digest(_source_data(source))
    return raw, request


class Sprint06ReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        root = Path(cls.temporary.name)
        raw, request = slab_panel_source()
        (root / "input.json").write_bytes(raw)
        (root / "scenario.json").write_text(json.dumps(request), encoding="utf-8")
        stream = io.StringIO()
        with redirect_stdout(stream):
            code = main(["run-pipeline", "--source", str(root / "input.json"), "--case", "Modal",
                         "--out", str(root / "runs"), "--design-scenario", str(root / "scenario.json"),
                         "--whole-building"])
        if code != 0:
            raise AssertionError(stream.getvalue())
        summary = json.loads(stream.getvalue())
        cls.run_dir = Path(summary["run_dir"])
        cls.snapshot = read_snapshot(cls.run_dir, input_sha=summary["input_sha256"])
        cls.report = build_complete_report(cls.run_dir.parent, cls.run_dir.name)
        cls.html = build_printable_html(cls.report)

    def test_building_stage_seals_the_four_sprint06_owners(self):
        building = self.snapshot["results"]["building_design"]
        for key in ("slab_flexure", "slab_serviceability", "beam_serviceability", "diaphragm_transfer"):
            self.assertIn(key, building)
        self.assertEqual(building["slab_flexure"]["expected"], 1)
        self.assertEqual(building["slab_flexure"]["evaluated"], 0)
        self.assertEqual(building["beam_serviceability"]["expected"], 2)
        self.assertIsNone(building["diaphragm_transfer"]["expected"])

    def test_slab_and_beam_rows_stay_missing_input_with_reasons(self):
        flexure = self.report["slab_flexure_table"]
        self.assertEqual(len(flexure["rows"]), 1)
        row, = flexure["rows"]
        self.assertEqual(row[1], "S1 / S1")
        self.assertEqual(row[2], "150.0")
        self.assertIn("Missing input", row[-1])
        self.assertIn("Shell M11/M22/M12", row[-1])
        slab = self.report["slab_serviceability_table"]
        self.assertEqual(len(slab["rows"]), 1)
        self.assertEqual((slab["rows"][0][-3], slab["rows"][0][-2]), ("Missing input", "Missing input"))
        beam = self.report["beam_serviceability_table"]
        self.assertEqual(len(beam["rows"]), 2)
        self.assertTrue(all(r[-3] == r[-2] == "Missing input" for r in beam["rows"]))
        self.assertIn("2 beams", beam["status"])
        transfer = self.report["diaphragm_transfer_table"]
        self.assertEqual(transfer["rows"], [])
        self.assertIn("unknown", transfer["status"])

    def test_printable_report_contains_the_four_new_sections(self):
        for section in ("slab-strip-flexure", "slab-serviceability",
                        "beam-serviceability", "diaphragm-transfer"):
            self.assertIn('id="%s"' % section, self.html)

    def test_v27_to_v32_cards_are_hold_missing_input_not_planned(self):
        accounting = self.report["v01_v36_accounting"]
        cards = {row["card"]: row for row in accounting["cards"]}
        expected = {"V27": 1, "V28": 1, "V29": 2, "V30": 2, "V31": 1, "V32": None}
        for card, population in expected.items():
            row = cards[card]
            self.assertEqual(row["disposition"], "HOLD_MISSING_INPUT", card)
            self.assertEqual(row["evaluated"], 0, card)
            self.assertEqual(row["expected"], population, card)
            self.assertTrue(row["result_path"].startswith("building_design."), card)


if __name__ == "__main__":
    unittest.main()