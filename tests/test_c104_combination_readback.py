from contextlib import ExitStack
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from audit_c104_combination_readback import combo_graph
import read_c104_combination_results as reader
from read_c104_combination_results import matches_deck, read_definitions


class C104DefinitionTests(unittest.TestCase):
    def test_nested_definition_retains_types_scale_factors_and_repeated_terms(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "model.$et"
            path.write_text('  COMBO "A" TYPE "Linear Add"\n'
                            '  COMBO "A" LOADCOMBO "B" SF -0.5\n'
                            '  COMBO "A" LOADCASE "X" SF 1\n'
                            '  COMBO "A" LOADCASE "X" SF 1\n'
                            '  COMBO "B" TYPE "Linear Add"\n'
                            '  COMBO "B" LOADCASE "Y" SF 2\n', encoding="ascii")
            graph = combo_graph(path, ["A"])
        self.assertEqual(set(graph), {"A", "B"})
        sap = Mock()
        sap.RespCombo.GetTypeCombo.return_value = (0, 0)
        sap.RespCombo.GetCaseList.return_value = (3, [0, 1, 0], ["X", "B", "X"], [1, -0.5, 1], 0)
        native = read_definitions(sap, ["A"])["A"]
        self.assertTrue(matches_deck(native, graph["A"]))
        for changed in ({"type": 1}, {"terms": native["terms"][:-1]},
                        {"terms": [(0, "B", -0.5), (0, "X", 1), (0, "X", 1)]},
                        {"terms": [(1, "B", 0.5), (0, "X", 1), (0, "X", 1)]}):
            with self.subTest(changed=changed):
                self.assertFalse(matches_deck({**native, **changed}, graph["A"]))

    def test_missing_nested_and_incomplete_native_references_stay_missing(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "model.$et"
            path.write_text('  COMBO "A" TYPE "Linear Add"\n  COMBO "A" LOADCOMBO "B" SF 1\n', encoding="ascii")
            with self.assertRaisesRegex(ValueError, "MISSING_OR_DUPLICATE_COMBO_TYPE:B"):
                combo_graph(path, ["A"])
        sap = Mock()
        sap.RespCombo.GetTypeCombo.return_value = (0, 0)
        sap.RespCombo.GetCaseList.return_value = (2, [0], ["X"], [1], 0)
        with self.assertRaisesRegex(ValueError, "Incomplete native"):
            read_definitions(sap, ["A"])

    def test_unlocked_owner_attempt_reads_definitions_without_changing_the_model(self):
        names = ["C" + str(i) for i in range(11)]
        flags = {"combos": dict.fromkeys(names, True), "cases": {"DL": True}}
        files = {"frame_forces.json": {"output_selection_during": flags}, "analysis_mesh.json": {},
                 "analysis-requested.json": {"cases": ["DL"]},
                 "finished.json": dict.fromkeys(("model_sha_before_final_save", "frame_sha",
                                                  "analysis_mesh_sha256", "input_export_sha256"), "sealed")}
        cuts = {(face, 0, name, step, 0) for face in range(4) for i, name in enumerate(names)
                for step in (("Max", "Min") if i < 8 else ("Single Value",))}
        sap = Mock()
        sap.GetModelIsLocked.return_value = False
        sap.GetPresentUnits.return_value = 6
        sap.LoadCases.GetNameList.return_value = (1, ["DL"], 0)
        sap.RespCombo.GetNameList.return_value = (11, names, 0)
        sap.RespCombo.GetTypeCombo.return_value = (0, 0)
        sap.RespCombo.GetCaseList.return_value = (1, [0], ["DL"], [1], 0)
        sap.Analyze.GetCaseStatus.return_value = (1, ["DL"], [1], 0)
        with tempfile.TemporaryDirectory() as temp, ExitStack() as stack:
            out = Path(temp)
            horizontal = out / "D_horizontal"
            stack.enter_context(patch.object(reader, "load", side_effect=lambda p: files[p.name]))
            for method, value in {
                "model_file": str(horizontal / "C104_D_horizontal.EDB"), "digest": "sealed", "frame_cuts": cuts,
                "combo_graph": {n: [["TYPE", "Linear Add"], ["LOADCASE", "DL", "SF", "1"]] for n in names},
                "selected_cases": (), "selected_combinations": (), "get_results_setup_state": flags,
                "available_tables": [],
            }.items():
                stack.enter_context(patch.object(reader, method, return_value=value))
            reader.attempt(sap, horizontal, out / "reference", out)
            record = json.loads((out / "receipt.json").read_bytes())
        self.assertEqual(record["case_status"], {"DL": 1})
        self.assertTrue(all(record["definitions_match_sealed_export"].values()))
        self.assertIn("FRAME_FORCE_REQUIRES_LOCKED_KN_M_C", record["attempts"][0]["error"])
        self.assertTrue(record["selections_verified"])
        self.assertFalse(record["same_generation_design_recovered"])
        sap.RespCombo.GetNameList.assert_called_once_with(0, [])
        sap.Results.FrameForce.assert_not_called()
        sap.Analyze.RunAnalysis.assert_not_called()
        sap.File.OpenFile.assert_not_called()
        sap.File.Save.assert_not_called()
        sap.SetModelIsLocked.assert_not_called()
