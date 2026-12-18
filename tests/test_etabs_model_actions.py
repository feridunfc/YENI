"""Unit tests for explicit opt-in ETABS OAPI engineering actions."""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

from tbdy_next import etabs_model_actions as ema
from tbdy_next.etabs_source_gateway_windows import SourceError


class _FakeSap:
    def __init__(self, loads_by_case: dict[str, tuple[list[str], list[str], list[float], list[str], list[float]]]) -> None:
        self._loads = {
            case: (list(names), list(funcs), list(sfs), list(csys), list(angs))
            for case, (names, funcs, sfs, csys, angs) in loads_by_case.items()
        }
        self.locked = True
        self.saved_paths: list[str] = []
        self.groups: list[str] = []
        self.area_assigns: list[tuple[str, str]] = []
        self.frame_assigns: list[tuple[str, str]] = []
        self.analysis_runs = 0
        self.written_table: tuple[str, int, list[str], int, list[str]] | None = None

        self.File = MagicMock()
        self.File.Save.side_effect = self._save

        self.LoadCases = MagicMock()
        self.LoadCases.ResponseSpectrum = MagicMock()
        self.LoadCases.ResponseSpectrum.GetLoads.side_effect = self._get_loads
        self.LoadCases.ResponseSpectrum.SetLoads.side_effect = self._set_loads

        self.Analyze = MagicMock()
        self.Analyze.RunAnalysis.side_effect = self._run_analysis

        self.GroupDef = MagicMock()
        self.GroupDef.SetGroup.side_effect = self._set_group

        self.AreaObj = MagicMock()
        self.AreaObj.SetGroupAssign.side_effect = self._assign_area

        self.FrameObj = MagicMock()
        self.FrameObj.SetGroupAssign.side_effect = self._assign_frame

        self.DatabaseTables = MagicMock()
        self.DatabaseTables.GetTableForEditingArray.return_value = (
            1,
            [
                "Name", "DefinedBy", "Group", "ResultType", "ResultLoc",
                "LocX", "LocY", "LocZ", "RotAboutZ", "RotAboutY", "RotAboutX",
                "ElementSide", "NumQuads", "QuadNum", "PointNum", "QuadX", "QuadY", "QuadZ",
            ],
            0,
            [],
            0,
        )
        self.DatabaseTables.SetTableForEditingArray.side_effect = self._set_table
        self.DatabaseTables.ApplyEditedTables.return_value = (0, 0, 0, 0, "", 0)

    def GetModelIsLocked(self) -> bool:
        return self.locked

    def SetPresentUnits(self, code: int) -> int:
        return 0 if code == 6 else 1

    def SetModelIsLocked(self, locked: bool) -> int:
        self.locked = bool(locked)
        return 0

    def _save(self, path: str) -> int:
        self.saved_paths.append(path)
        return 0

    def _get_loads(self, case: str, *_args):
        names, funcs, sfs, csys, angs = self._loads[case]
        return (len(names), names, funcs, sfs, csys, angs, 0)

    def _set_loads(self, case: str, count: int, names, funcs, sfs, csys, angs) -> int:
        assert count == len(sfs)
        self._loads[case] = (list(names), list(funcs), [float(v) for v in sfs], list(csys), [float(a) for a in angs])
        return 0

    def _run_analysis(self) -> int:
        self.analysis_runs += 1
        return 0

    def _set_group(self, gname: str) -> int:
        self.groups.append(gname)
        return 0

    def _assign_area(self, uid: str, gname: str) -> int:
        self.area_assigns.append((uid, gname))
        return 0

    def _assign_frame(self, uid: str, gname: str) -> int:
        self.frame_assigns.append((uid, gname))
        return 0

    def _set_table(self, key: str, version: int, fields, count: int, data) -> int:
        self.written_table = (key, version, list(fields), count, list(data))
        return 0


class EtabsModelActionsTests(unittest.TestCase):
    def test_extract_base_shears_and_beta_b_blok_numbers(self) -> None:
        rows = [
            {"OutputCase": "LC_EQX", "StepType": "", "FX": -15468.90, "FY": 0.0},
            {"OutputCase": "LC_EQY", "StepType": "", "FX": 0.0, "FY": -15468.90},
            {"OutputCase": "RSX", "StepType": "Max", "FX": 11424.50, "FY": 0.0},
            {"OutputCase": "RSY", "StepType": "Max", "FX": 0.0, "FY": 11585.37},
        ]
        shears = ema.extract_base_shears(rows)
        beta = ema.compute_beta_from_base_shears(shears, gamma_e_irregular=True)
        self.assertEqual(beta["governing_gamma_e"], "0.90")
        self.assertTrue(beta["any_scaling_required"])
        self.assertAlmostEqual(beta["directions"]["X"]["beta"], 1.2186, places=4)
        self.assertAlmostEqual(beta["directions"]["Y"]["beta"], 1.2017, places=4)

        scaled_rows = [
            {"OutputCase": "LC_EQX", "StepType": "", "FX": -15468.90, "FY": 0.0},
            {"OutputCase": "LC_EQY", "StepType": "", "FX": 0.0, "FY": -15468.90},
            {"OutputCase": "RSX", "StepType": "Max", "FX": 14000.0, "FY": 0.0},
            {"OutputCase": "RSY", "StepType": "Max", "FX": 0.0, "FY": 14000.0},
        ]
        beta_ok = ema.compute_beta_from_base_shears(ema.extract_base_shears(scaled_rows), gamma_e_irregular=True)
        self.assertFalse(beta_ok["any_scaling_required"])
        self.assertAlmostEqual(beta_ok["directions"]["X"]["beta"], 1.0, places=6)
        self.assertAlmostEqual(beta_ok["directions"]["Y"]["beta"], 1.0, places=6)

        with self.assertRaises(SourceError):
            ema.extract_base_shears(rows[:-1])

    def test_extract_story_shears_bottom_only(self) -> None:
        rows = [
            {"Story": "+4.50", "Location": "Top", "OutputCase": "RSX", "StepType": "Max", "VX": 999.0, "VY": 0.0, "MX": 0.0, "MY": 0.0, "P": 0.0},
            {"Story": "+4.50", "Location": "Bottom", "OutputCase": "RSX", "StepType": "Max", "VX": 9714.87, "VY": 120.0, "MX": 1000.0, "MY": 45000.0, "P": 0.0},
            {"Story": "+0.00", "Location": "Bottom", "OutputCase": "LC_EQX", "StepType": "", "VX": -15468.90, "VY": 0.0, "MX": 0.0, "MY": 120000.0, "P": 0.0},
            {"Story": "+0.00", "Location": "Bottom", "OutputCase": "RSX", "StepType": "Min", "VX": -500.0, "VY": 0.0, "MX": 0.0, "MY": 0.0, "P": 0.0},
        ]
        out = ema.extract_story_shears(rows)
        self.assertEqual(len(out), 2)
        self.assertAlmostEqual(out[0]["vx_kn"], 9714.87, places=2)
        self.assertAlmostEqual(out[1]["vx_kn"], -15468.90, places=2)

    def test_compute_wall_overturning_alpha_s(self) -> None:
        sc_rows = [
            {"SectionCut": "Etex-Perde", "OutputCase": "RSX", "StepType": "Max", "MY": 80000.0, "MX": 1000.0},
            {"SectionCut": "Etex-Perde", "OutputCase": "RSY", "StepType": "Max", "MY": 1000.0, "MX": 78000.0},
            {"SectionCut": "SC_STORY_+0.00", "OutputCase": "RSX", "StepType": "Max", "MY": 100000.0, "MX": 0.0},
            {"SectionCut": "SC_STORY_+0.00", "OutputCase": "RSY", "StepType": "Max", "MY": 0.0, "MX": 100000.0},
        ]
        res = ema.compute_wall_overturning_alpha_s(sc_rows, [])
        self.assertEqual(res["status"], "CAPTURED")
        self.assertAlmostEqual(res["directions"]["X"]["alpha_s"], 0.80, places=4)
        self.assertEqual(res["directions"]["X"]["classification"], ">=0.75_WALL_SYSTEM")

        sf_rows = [
            {"Story": "+0.00", "Location": "Bottom", "OutputCase": "RSX", "StepType": "Max", "MY": 160000.0, "MX": 0.0},
            {"Story": "+0.00", "Location": "Bottom", "OutputCase": "RSY", "StepType": "Max", "MY": 0.0, "MX": 156000.0},
        ]
        res_dual = ema.compute_wall_overturning_alpha_s(sc_rows[:2], sf_rows)
        self.assertEqual(res_dual["status"], "CAPTURED")
        self.assertAlmostEqual(res_dual["directions"]["X"]["alpha_s"], 0.50, places=4)
        self.assertEqual(res_dual["directions"]["X"]["classification"], "0.40_TO_0.75_DUAL_SYSTEM")

    def test_build_section_cut_table_rows_merge_and_append(self) -> None:
        fields = ["Name", "DefinedBy", "Group", "ResultType", "ResultLoc"]
        existing = ["Etex-Perde", "Group", "OLD_GRP", "Analysis", "Default"]
        count, flat = ema.build_section_cut_table_rows(
            fields,
            existing,
            [
                {"Name": "Etex-Perde", "Group": "Etex-Perde"},
                {"Name": "SC_STORY_+0.00", "DefinedBy": "Group", "Group": "SC_STORY_+0.00", "ResultType": "Analysis", "ResultLoc": "Default"},
            ],
        )
        self.assertEqual(count, 2)
        self.assertEqual(flat[:5], ["Etex-Perde", "Group", "Etex-Perde", "Analysis", "Default"])
        self.assertEqual(flat[5:10], ["SC_STORY_+0.00", "Group", "SC_STORY_+0.00", "Analysis", "Default"])

        with self.assertRaises(SourceError):
            ema.build_section_cut_table_rows(["Group", "ResultType"], [], [])

    def test_apply_beta_scaling_safe_copy_and_verify(self) -> None:
        with TemporaryDirectory() as tmp:
            orig = Path(tmp) / "B-BLOK_Revised.EDB"
            orig.write_bytes(b"fake-edb")
            copy_edb = Path(tmp) / "B-BLOK_Scaled.EDB"

            pre_tables = {
                "tables": {
                    "Base Reactions": {
                        "rows": [
                            {"OutputCase": "LC_EQX", "StepType": "", "FX": -15468.90, "FY": 0.0},
                            {"OutputCase": "LC_EQY", "StepType": "", "FX": 0.0, "FY": -15468.90},
                            {"OutputCase": "RSX", "StepType": "Max", "FX": 11424.50, "FY": 0.0},
                            {"OutputCase": "RSY", "StepType": "Max", "FX": 0.0, "FY": 11585.37},
                        ]
                    },
                    "Story Forces": {"rows": []},
                }
            }
            post_tables = {
                "tables": {
                    "Base Reactions": {
                        "rows": [
                            {"OutputCase": "LC_EQX", "StepType": "", "FX": -15468.90, "FY": 0.0},
                            {"OutputCase": "LC_EQY", "StepType": "", "FX": 0.0, "FY": -15468.90},
                            {"OutputCase": "RSX", "StepType": "Max", "FX": 13922.50, "FY": 0.0},
                            {"OutputCase": "RSY", "StepType": "Max", "FX": 0.0, "FY": 13922.50},
                        ]
                    },
                    "Story Forces": {
                        "rows": [
                            {"Story": "+0.00", "Location": "Bottom", "OutputCase": "RSX", "StepType": "Max", "VX": 13922.50, "VY": 0.0, "MX": 0.0, "MY": 95000.0, "P": 0.0},
                        ]
                    },
                }
            }

            sap = _FakeSap({
                "RSX": (["U1", "U3"], ["TBDY_X", "TBDY_Z"], [10.0, 9.81], ["Global", "Global"], [0.0, 0.0]),
                "RSY": (["U2"], ["TBDY_Y"], [10.0], ["Global"], [0.0]),
            })

            with patch.object(ema, "model_file", return_value=str(orig)), patch.object(ema, "capture", return_value=pre_tables):
                with self.assertRaises(SourceError):
                    ema.apply_beta_scaling(sap, save_as=None)
                with self.assertRaises(SourceError):
                    ema.apply_beta_scaling(sap, save_as=orig)

            with patch.object(ema, "model_file", return_value=str(orig)), patch.object(
                ema, "capture", side_effect=[pre_tables, post_tables]
            ):
                receipt = ema.apply_beta_scaling(sap, save_as=copy_edb)

            self.assertEqual(receipt["schema"], ema.BETA_SCALING_RECEIPT_SCHEMA)
            self.assertEqual(receipt["status"], "SCALING_VERIFIED")
            self.assertEqual(sap.analysis_runs, 1)
            self.assertAlmostEqual(receipt["applied"]["X"]["scale_factors_after"][0], 12.1861, places=3)
            self.assertAlmostEqual(receipt["applied"]["X"]["scale_factors_after"][1], 9.81, places=6)
            self.assertAlmostEqual(receipt["applied"]["Y"]["scale_factors_after"][0], 12.0169, places=3)
            self.assertEqual(len(receipt["story_shears_after"]), 1)

    def test_define_standard_section_cuts_mocked(self) -> None:
        with TemporaryDirectory() as tmp:
            orig = Path(tmp) / "B-BLOK_Revised.EDB"
            orig.write_bytes(b"fake-edb")
            copy_edb = Path(tmp) / "B-BLOK_Cuts.EDB"

            topo = {
                "tables": {
                    "Story Definitions": {"rows": [{"Story": "+4.50", "Height": "4.5"}, {"Story": "+0.00", "Height": "5.15"}, {"Story": "Base", "Height": "0"}]},
                    "Area Assignments - Pier Labels": {
                        "rows": [
                            {"Story": "+4.50", "UniqueName": "W_SUPER_450"},
                            {"Story": "+0.00", "UniqueName": "W_SUPER_000"},
                            {"Story": "+0.00", "UniqueName": "W_BSMNT_000"},
                        ]
                    },
                    "Area Assignments - Section Properties": {
                        "rows": [
                            {"UniqueName": "W_SUPER_450", "SectProp": "Wall_40cm"},
                            {"UniqueName": "W_SUPER_000", "SectProp": "Wall_40cm"},
                            {"UniqueName": "W_BSMNT_000", "SectProp": "BsmntWall_40cm"},
                        ]
                    },
                    "Column Object Connectivity": {"rows": [{"Story": "+0.00", "UniqueName": "C1", "UniquePtI": "P1", "UniquePtJ": "P2"}]},
                    "Wall Object Connectivity": {
                        "rows": [
                            {"Story": "+4.50", "UniqueName": "W_SUPER_450", "UniquePt1": "P2", "UniquePt2": "P3", "UniquePt3": "P4", "UniquePt4": "P5"},
                            {"Story": "+0.00", "UniqueName": "W_SUPER_000", "UniquePt1": "P1", "UniquePt2": "P6", "UniquePt3": "P2", "UniquePt4": "P3"},
                            {"Story": "+0.00", "UniqueName": "W_BSMNT_000", "UniquePt1": "P1", "UniquePt2": "P6", "UniquePt3": "P2", "UniquePt4": "P3"},
                        ]
                    },
                    "Point Object Connectivity": {
                        "rows": [
                            {"UniqueName": "P1", "X": "0", "Y": "0", "Z": "-5.15"},
                            {"UniqueName": "P6", "X": "20", "Y": "15", "Z": "-5.15"},
                            {"UniqueName": "P2", "X": "0", "Y": "0", "Z": "0.0"},
                            {"UniqueName": "P3", "X": "20", "Y": "15", "Z": "0.0"},
                            {"UniqueName": "P4", "X": "0", "Y": "0", "Z": "4.5"},
                            {"UniqueName": "P5", "X": "20", "Y": "15", "Z": "4.5"},
                        ]
                    },
                    "Area Assignments - Diaphragms": {"rows": []},
                }
            }
            post = {
                "tables": {
                    "Section Cut Forces - Analysis": {
                        "rows": [
                            {"SectionCut": "Etex-Perde", "OutputCase": "RSX", "StepType": "Max", "F1": 7400.0, "F2": 0.0, "M2": 70000.0, "M1": 0.0},
                            {"SectionCut": "Etex-Perde", "OutputCase": "RSY", "StepType": "Max", "F1": 0.0, "F2": 7500.0, "M2": 0.0, "M1": 71000.0},
                            {"SectionCut": "Etex-Perde-Temel", "OutputCase": "RSX", "StepType": "Max", "F1": 8000.0, "F2": 0.0, "M2": 80000.0, "M1": 0.0},
                            {"SectionCut": "Etex-Perde-Temel", "OutputCase": "RSY", "StepType": "Max", "F1": 0.0, "F2": 8100.0, "M2": 0.0, "M1": 81000.0},
                            {"SectionCut": "SC_STORY_+4.50", "OutputCase": "RSX", "StepType": "Max", "F1": 9715.0, "F2": 0.0, "M2": 91397.0, "M1": 0.0},
                            {"SectionCut": "SC_STORY_+4.50", "OutputCase": "RSY", "StepType": "Max", "F1": 0.0, "F2": 9849.0, "M2": 0.0, "M1": 87217.0},
                            {"SectionCut": "SC_STORY_+0.00", "OutputCase": "RSX", "StepType": "Max", "F1": 11425.0, "F2": 0.0, "M2": 152092.0, "M1": 0.0},
                            {"SectionCut": "SC_STORY_+0.00", "OutputCase": "RSY", "StepType": "Max", "F1": 0.0, "F2": 11585.0, "M2": 0.0, "M1": 148588.0},
                        ]
                    },
                    "Story Forces": {
                        "rows": [
                            {"Story": "+4.50", "Location": "Bottom", "OutputCase": "RSX", "StepType": "Max", "VX": 9714.87, "VY": 0.0, "MX": 0.0, "MY": 91396.8, "P": 0.0},
                            {"Story": "+4.50", "Location": "Bottom", "OutputCase": "RSY", "StepType": "Max", "VX": 0.0, "VY": 9848.86, "MX": 87217.1, "MY": 0.0, "P": 0.0},
                            {"Story": "+0.00", "Location": "Bottom", "OutputCase": "RSX", "StepType": "Max", "VX": 11424.90, "VY": 0.0, "MX": 0.0, "MY": 152091.6, "P": 0.0},
                            {"Story": "+0.00", "Location": "Bottom", "OutputCase": "RSY", "StepType": "Max", "VX": 0.0, "VY": 11585.43, "MX": 148588.0, "MY": 0.0, "P": 0.0},
                        ]
                    },
                    "Base Reactions": {"rows": []},
                }
            }

            sap = _FakeSap({})
            with patch.object(ema, "model_file", return_value=str(orig)), patch.object(
                ema, "capture", side_effect=[topo, post]
            ):
                receipt = ema.define_standard_section_cuts(sap, save_as=copy_edb)

            self.assertEqual(receipt["schema"], ema.SECTION_CUTS_RECEIPT_SCHEMA)
            self.assertEqual(receipt["status"], "SECTION_CUTS_CAPTURED")
            self.assertTrue(receipt["has_basement"])
            self.assertEqual(receipt["superstructure_base_story"], "+4.50")
            self.assertIn("Etex-Perde", sap.groups)
            self.assertIn("Etex-Perde-Temel", sap.groups)
            # Basement perimeter wall must NOT be assigned to either wall overturning group
            self.assertNotIn(("W_BSMNT_000", "Etex-Perde"), sap.area_assigns)
            self.assertNotIn(("W_BSMNT_000", "Etex-Perde-Temel"), sap.area_assigns)
            self.assertIn(("W_SUPER_450", "Etex-Perde"), sap.area_assigns)
            self.assertIn(("W_SUPER_000", "Etex-Perde-Temel"), sap.area_assigns)
            self.assertEqual(receipt["wall_overturning_alpha_s"]["status"], "CAPTURED")
            self.assertEqual(receipt["wall_overturning_alpha_s_foundation"]["status"], "CAPTURED")
            self.assertEqual(receipt["story_equilibrium_check"]["status"], "EQUILIBRIUM_VERIFIED")
            self.assertLess(receipt["story_equilibrium_check"]["max_shear_rel_error"], 0.001)

    def test_verify_section_cut_story_equilibrium_detects_mismatch(self) -> None:
        sc = [{"SectionCut": "SC_STORY_+4.50", "OutputCase": "RSX", "StepType": "Max", "F1": 5000.0, "F2": 0.0}]
        sf = [{"Story": "+4.50", "Location": "Bottom", "OutputCase": "RSX", "StepType": "Max", "VX": 9714.87, "VY": 0.0}]
        res = ema.verify_section_cut_story_equilibrium(sc, sf, cases=("RSX",))
        self.assertEqual(res["status"], "SECTION_CUT_EQUILIBRIUM_MISMATCH")
        self.assertGreater(res["max_shear_rel_error"], 0.4)

    def test_compute_pier_overturning_alpha_s_projects_axis_angle(self) -> None:
        pf = [
            {"Story": "+4.50", "Pier": "P1", "Location": "Bottom", "OutputCase": "RSX", "StepType": "Max", "M3": 5000.0, "M2": 100.0},
            {"Story": "+4.50", "Pier": "P4", "Location": "Bottom", "OutputCase": "RSX", "StepType": "Max", "M3": 300.0, "M2": 80.0},
            {"Story": "+4.50", "Pier": "P1", "Location": "Bottom", "OutputCase": "RSY", "StepType": "Max", "M3": 600.0, "M2": 6000.0},
            {"Story": "+4.50", "Pier": "P4", "Location": "Bottom", "OutputCase": "RSY", "StepType": "Max", "M3": 3000.0, "M2": 10.0},
        ]
        psec = [
            {"Story": "+4.50", "Pier": "P1", "AxisAngle": "0"},
            {"Story": "+4.50", "Pier": "P4", "AxisAngle": "90"},
        ]
        sf = [
            {"Story": "+4.50", "Location": "Bottom", "OutputCase": "RSX", "StepType": "Max", "MY": 10000.0, "MX": 0.0},
            {"Story": "+4.50", "Location": "Bottom", "OutputCase": "RSY", "StepType": "Max", "MY": 0.0, "MX": 10000.0},
        ]
        res = ema.compute_pier_overturning_alpha_s(pf, psec, sf, story="+4.50", allowed_piers=["P1", "P4"])
        self.assertEqual(res["status"], "CAPTURED")
        # X: P1(0 deg)->M3=5000 + P4(90 deg)->M2=80 = 5080 / 10000 = 0.508
        self.assertAlmostEqual(res["directions"]["X"]["alpha_s"], 0.508, places=4)
        self.assertEqual(res["directions"]["X"]["classification"], "0.40_TO_0.75_DUAL_SYSTEM")
        # Y: P1(0 deg)->M2=6000 + P4(90 deg)->M3=3000 = 9000 / 10000 = 0.90
        self.assertAlmostEqual(res["directions"]["Y"]["alpha_s"], 0.90, places=4)
        self.assertEqual(res["directions"]["Y"]["classification"], ">=0.75_WALL_SYSTEM")


if __name__ == "__main__":
    unittest.main()
