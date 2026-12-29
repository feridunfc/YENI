"""Faz 16: capture-gap closure for direct V33 JointReact FZ & basement restraint evidence."""
from __future__ import annotations

import inspect
import unittest

from tbdy_next.engineering import g2_contract
from tbdy_next.engineering.model_audit_gate import audit_tbdy_model_by_coefficients
from tbdy_next.engineering.phase2_supplemental_binder import (
    build_mat_foundation_inputs,
    build_v33_joint_reaction_packet,
)
from tbdy_next.engineering.raft_joint_transfer import (
    evaluate_v33_from_tables,
    extract_v33_direct_joint_reactions,
)
from tbdy_next.engineering.story_sway_index import (
    audit_basement_restraint_evidence,
    evaluate_building_story_sway_index,
)
from tbdy_next.phase2_supplemental_capture import SHELL_DIAPHRAGM_RAFT_TABLES
from tbdy_next.preflight_capture import build_preflight_snapshot_from_tables, capture_preflight_on_sap


def _minimal_sway_inputs() -> tuple[dict, dict]:
    stages = {
        "analysis_setup_reconciliation": {
            "cracked_section_stiffness_audit": {
                "status": "ETABS_TABLE_4_2_MODIFIERS_VERIFIED",
                "all_columns_match_0_70": True,
                "all_beams_match_0_35": True,
            },
            "preflight_model_audit": {
                "checks": [{"id": "lock_units_generation", "status": "PASS"}],
            },
        }
    }
    evidence = {
        "r08_second_order": {
            "model": "GenericTower.EDB",
            "results": [
                {
                    "story": "B1",
                    "direction": "X",
                    "case": "EQ_X",
                    "story_height_m": 3.0,
                    "etabs_avg_drift_m_candidate": 0.002,
                    "cumulative_seismic_weight_kn_candidate": 5000.0,
                    "reduced_story_shear_kn_candidate": 1200.0,
                }
            ],
            "missing_story_direction": [],
        }
    }
    return stages, evidence


class _FakeDb:
    def __init__(self, tables: dict):
        self._tables = tables

    def GetTableForDisplayArray(self, key, *_args):
        if key not in self._tables:
            return ("", 0, [], 0, [], 0, 1)
        fields, rows, _ = self._tables[key]
        return (key, 1, fields, len(rows), [str(r.get(f, "")) for r in rows for f in fields], 0, 0)

    def GetAllFieldsInTable(self, key):
        if key not in self._tables:
            return (1, 0, [], [], [], [], [], 1)
        fields, _, units = self._tables[key]
        return (1, len(fields), fields, fields, fields, [units.get(f, "") for f in fields], [False] * len(fields), 0)


class _FakeNames:
    def __init__(self, names: list[str]):
        self._names = names

    def GetNameList(self):
        return (len(self._names), list(self._names), 0)


class _FakePropArea:
    def __init__(self, mods: dict[str, list[float]]):
        self._mods = mods

    def GetModifiers(self, name: str):
        return (list(self._mods[name]), 0)


class _FakeAnalyze:
    def __init__(self, statuses: dict[str, int]):
        self._statuses = statuses

    def GetCaseStatus(self):
        ks = list(self._statuses)
        return (len(ks), ks, [self._statuses[k] for k in ks], 0)


class _FakeSap:
    def __init__(self, path: str, *, include_restraints: bool):
        self._path = path
        combos = [
            {"Name": "GRAV_ULS", "Type": "Linear Add", "LoadName": "DL", "SF": "1.4"},
            {"Name": "GRAV_ULS", "Type": "None", "LoadName": "LL", "SF": "1.6"},
        ]
        idx = 1
        for sx in (1, -1):
            for sy in (1, -1):
                combos.extend([
                    {"Name": f"SX_{idx}", "Type": "Linear Add", "LoadName": "DL", "SF": "1.0"},
                    {"Name": f"SX_{idx}", "Type": "None", "LoadName": "LL", "SF": "0.3"},
                    {"Name": f"SX_{idx}", "Type": "None", "LoadName": "EX", "SF": f"{sx}"},
                    {"Name": f"SX_{idx}", "Type": "None", "LoadName": "EY", "SF": f"{0.3 * sy:g}"},
                    {"Name": f"SY_{idx}", "Type": "Linear Add", "LoadName": "DL", "SF": "1.0"},
                    {"Name": f"SY_{idx}", "Type": "None", "LoadName": "LL", "SF": "0.3"},
                    {"Name": f"SY_{idx}", "Type": "None", "LoadName": "EX", "SF": f"{0.3 * sx:g}"},
                    {"Name": f"SY_{idx}", "Type": "None", "LoadName": "EY", "SF": f"{sy}"},
                ])
                idx += 1
        tables = {
            "Story Definitions": (["Story", "Height"], [{"Story": "B1", "Height": "3.0"}], {"Height": "m"}),
            "Tower and Base Story Definitions": (["BSName"], [{"BSName": "Base"}], {}),
            "Load Pattern Definitions": (["Name", "Type"], [{"Name": "DL", "Type": "Dead"}, {"Name": "LL", "Type": "Live"}], {}),
            "Mass Source Definition": (
                ["Name", "IsDefault", "SourceSelf", "SourceLoads", "LoadPattern", "Multiplier"],
                [{"Name": "MS_GEN", "IsDefault": "Yes", "SourceSelf": "Yes", "SourceLoads": "Yes", "LoadPattern": "LL", "Multiplier": "0.3"}],
                {},
            ),
            "Load Case Definitions - Response Spectrum": (
                ["Name", "LoadName", "Function", "TransAccSF", "EccenRatio", "ModalCase"],
                [
                    {"Name": "EX", "LoadName": "U1", "Function": "DD2_F", "TransAccSF": "9.81", "EccenRatio": "0.05", "ModalCase": "Modal"},
                    {"Name": "EY", "LoadName": "U2", "Function": "DD2_F", "TransAccSF": "9.81", "EccenRatio": "0.05", "ModalCase": "Modal"},
                ],
                {},
            ),
            "Functions - Response Spectrum - TSC-2018": (
                ["Name", "Period", "Value", "SDS", "SD1", "R"],
                [
                    {"Name": "DD2_F", "Period": "0.0", "Value": "0.40", "SDS": "1.0", "SD1": "0.45", "R": "1.0"},
                    {"Name": "DD2_F", "Period": "0.4", "Value": "1.00", "SDS": "None", "SD1": "None", "R": "None"},
                    {"Name": "DD2_F", "Period": "1.0", "Value": "0.45", "SDS": "None", "SD1": "None", "R": "None"},
                ],
                {},
            ),
            "Load Combination Definitions": (["Name", "Type", "LoadName", "SF"], combos, {}),
            "Frame Section Property Definitions - Summary": (
                ["Name", "Shape", "I2Mod", "I3Mod", "AMod", "JMod"],
                [
                    {"Name": "COL1", "Shape": "Concrete Rectangular", "I2Mod": "0.70", "I3Mod": "0.70", "AMod": "1.0", "JMod": "1.0"},
                    {"Name": "BM1", "Shape": "Concrete Rectangular", "I2Mod": "0.35", "I3Mod": "0.35", "AMod": "1.0", "JMod": "1.0"},
                ],
                {},
            ),
            "Frame Section Property Definitions - Concrete Rectangular": (["Name", "DesignType"], [], {}),
            "Frame Assignments - Section Properties": (["UniqueName", "SectProp"], [{"UniqueName": "1", "SectProp": "COL1"}, {"UniqueName": "2", "SectProp": "BM1"}], {}),
            "Column Object Connectivity": (["UniqueName", "Story"], [{"UniqueName": "1", "Story": "B1"}], {}),
            "Beam Object Connectivity": (["UniqueName", "Story"], [{"UniqueName": "2", "Story": "B1"}], {}),
            "Wall Property Definitions - Specified": (["Name"], [{"Name": "W1"}], {}),
            "Slab Property Definitions": (["Name"], [{"Name": "S1"}], {}),
            "Area Assignments - Section Properties": (["UniqueName", "SectProp"], [{"UniqueName": "A1", "SectProp": "W1"}, {"UniqueName": "A2", "SectProp": "S1"}], {}),
            "Area Assignments - Property Modifiers": (["UniqueName", "F11Mod", "F22Mod", "F12Mod", "M11Mod", "M22Mod", "M12Mod"], [], {}),
            "Modal Participating Mass Ratios": (["Case", "SumUX", "SumUY"], [{"Case": "Modal", "SumUX": "0.97", "SumUY": "0.96"}], {}),
        }
        if include_restraints:
            tables["Joint Assignments - Restraints"] = (
                ["UniqueName", "UX", "UY", "UZ", "RX", "RY", "RZ"],
                [
                    {"UniqueName": "N2", "UX": "Yes", "UY": "Yes", "UZ": "Yes", "RX": "No", "RY": "No", "RZ": "No"},
                    {"UniqueName": "N1", "UX": "Yes", "UY": "Yes", "UZ": "Yes", "RX": "Yes", "RY": "Yes", "RZ": "Yes"},
                ],
                {},
            )
        self.DatabaseTables = _FakeDb(tables)
        self.LoadPatterns = _FakeNames(["DL", "LL"])
        lc = ["DL", "LL", "Modal", "EX", "EY"]
        self.LoadCases = _FakeNames(lc)
        self.PropArea = _FakePropArea({"W1": [0.5, 0.5, 0.5, 0.25, 0.25, 0.25], "S1": [0.25, 0.25, 0.25, 0.25, 0.25, 0.25]})
        self.Analyze = _FakeAnalyze({c: 4 for c in lc})

    def GetModelFilename(self, _full: bool = True):
        return self._path

    def GetModelIsLocked(self):
        return True

    def GetPresentUnits(self):
        return 6

    def SetPresentUnits(self, code: int):
        return 0 if code == 6 else 1


class Faz16V33AndBasementRestraintTests(unittest.TestCase):
    def test_v33_extract_and_evaluate_direct_vs_distributed_and_missing(self) -> None:
        cols = [
            {"column_id": "C1", "node": "N1", "case": "STATIC_ULS", "n_compression_kn": 1200.0},
            {"column_id": "C2", "node": "N2", "case": "STATIC_ULS", "n_compression_kn": 800.0},
        ]
        # Missing Joint Reactions -> HOLD count never decreases
        miss = evaluate_v33_from_tables(cols, {})
        self.assertEqual(miss["status"], "HOLD_MISSING_DIRECT_JOINTREACT")
        self.assertEqual(miss["held"], 2)
        self.assertEqual(miss["evaluated"], 0)
        self.assertFalse(miss["restraint_table_captured"])

        # Direct UZ-restrained base joints matching N, with Max/Min envelope rows skipped
        tables_ok = {
            "Joint Assignments - Restraints": {
                "status": "CAPTURED",
                "rows": [
                    {"UniqueName": "N1", "UZ": "Yes"},
                    {"UniqueName": "N2", "UZ": "Yes"},
                ],
            },
            "Joint Reactions": {
                "status": "CAPTURED",
                "rows": [
                    {"UniqueName": "N1", "OutputCase": "STATIC_ULS", "StepType": "Single Value", "FZ": "1200.4"},
                    {"UniqueName": "N2", "OutputCase": "STATIC_ULS", "StepType": "Single Value", "FZ": "799.2"},
                    {"UniqueName": "N1", "OutputCase": "SPEC_X", "StepType": "Max", "FZ": "9999.0"},
                    {"UniqueName": "N2", "OutputCase": "SPEC_X", "StepType": "Min", "FZ": "-9999.0"},
                ],
            },
        }
        ext = extract_v33_direct_joint_reactions(tables_ok)
        self.assertTrue(ext["captured"])
        self.assertEqual(ext["skipped_envelope_rows"], 2)
        self.assertEqual(ext["restrained_uz_nodes"], ["N1", "N2"])
        ok = evaluate_v33_from_tables(cols, tables_ok)
        self.assertEqual(ok["status"], "EQUILIBRIUM_VERIFIED")
        self.assertEqual(ok["verified"], 2)
        self.assertEqual(ok["skipped_envelope_rows"], 2)

        # Mismatch on direct UZ-restrained base joint -> DISCREPANCY_DETECTED
        tables_bad = {
            **tables_ok,
            "Joint Reactions": {
                "status": "CAPTURED",
                "rows": [
                    {"UniqueName": "N1", "OutputCase": "STATIC_ULS", "FZ": "1200.0"},
                    {"UniqueName": "N2", "OutputCase": "STATIC_ULS", "FZ": "650.0"},
                ],
            },
        }
        bad = evaluate_v33_from_tables(cols, tables_bad)
        self.assertEqual(bad["status"], "DISCREPANCY_DETECTED")
        self.assertEqual(bad["discrepancy_count"], 1)

        # Distributed Winkler mat spring nodes (no UZ restraint) -> NOT_APPLICABLE_DISTRIBUTED_MAT_SPRINGS
        tables_mat = {
            "Joint Assignments - Restraints": {
                "status": "CAPTURED",
                "rows": [{"UniqueName": "N9", "UZ": "No"}],
            },
            "Joint Reactions": {
                "status": "CAPTURED",
                "rows": [
                    {"UniqueName": "N1", "OutputCase": "STATIC_ULS", "FZ": "250.0"},
                    {"UniqueName": "N2", "OutputCase": "STATIC_ULS", "FZ": "180.0"},
                ],
            },
        }
        dist = evaluate_v33_from_tables(cols, tables_mat, is_distributed_mat_spring_nodes={"N1", "N2"})
        self.assertEqual(dist["status"], "NOT_APPLICABLE_DISTRIBUTED_MAT_SPRINGS")
        self.assertEqual(dist["distributed_mat_spring_count"], 2)
        self.assertEqual(dist["discrepancy_count"], 0)
        self.assertEqual(dist["formal_compliance"], "NOT_PROVEN")
        self.assertEqual(dist["engineering_release"], "NOT_READY")

    def test_basement_restraint_evidence_holds_when_missing_and_never_relaxes_policy(self) -> None:
        stages, evidence = _minimal_sway_inputs()

        # Table missing -> HOLD_BASEMENT_RESTRAINT_TABLE_MISSING
        res_miss = evaluate_building_story_sway_index({}, stages, evidence)
        audit_miss = res_miss["basement_sway_policy_audit"]
        self.assertFalse(audit_miss["motor_sway_policy_changed"])
        self.assertTrue(audit_miss["physical_restraint_audit_required"])
        ev_miss = audit_miss["restraint_evidence"]
        self.assertEqual(ev_miss["status"], "HOLD_BASEMENT_RESTRAINT_TABLE_MISSING")
        self.assertFalse(ev_miss["restraint_table_captured"])
        self.assertFalse(ev_miss["motor_sway_policy_changed"])
        self.assertFalse(ev_miss["hold_released"])

        # Table present -> captured counts, policy STILL held
        source_with = {
            "preflight_inputs": {
                "joint_restraints": [
                    {"joint_id": "N1", "ux": True, "uy": True, "uz": True, "rx": True, "ry": True, "rz": True},
                    {"joint_id": "N2", "ux": True, "uy": True, "uz": True, "rx": False, "ry": False, "rz": False},
                    {"joint_id": "N3", "ux": False, "uy": False, "uz": False, "rx": False, "ry": False, "rz": False},
                ]
            },
            "vs06_b1_geometry_source": {
                "table_reads": {
                    "Wall Object Connectivity": {"status": "CAPTURED", "rows": [{"UniqueName": "W1", "Story": "B1"}, {"UniqueName": "W2", "Story": "S1"}]},
                    "Column Object Connectivity": {"status": "CAPTURED", "rows": [{"UniqueName": "C1", "Story": "B1"}, {"UniqueName": "C2", "Story": "B1"}]},
                }
            },
        }
        res_cap = evaluate_building_story_sway_index(source_with, stages, evidence)
        ev_cap = res_cap["basement_sway_policy_audit"]["restraint_evidence"]
        self.assertEqual(ev_cap["status"], "BASEMENT_RESTRAINT_EVIDENCE_CAPTURED_POLICY_HELD")
        self.assertTrue(ev_cap["restraint_table_captured"])
        self.assertEqual(ev_cap["restrained_joint_count"], 2)
        self.assertEqual(ev_cap["fixed_base_joint_count"], 1)
        self.assertEqual(ev_cap["pinned_base_joint_count"], 1)
        self.assertEqual(ev_cap["lowest_story_wall_panel_count"], 1)
        self.assertEqual(ev_cap["lowest_story_column_count"], 2)
        self.assertFalse(ev_cap["motor_sway_policy_changed"])
        self.assertFalse(ev_cap["hold_released"])

        # Direct helper with empty list stays HOLD
        self.assertEqual(audit_basement_restraint_evidence([])["status"], "HOLD_BASEMENT_RESTRAINT_TABLE_MISSING")

    def test_preflight_capture_optional_joint_restraints_without_altering_biomarkers(self) -> None:
        sap_with = _FakeSap("C:\\synthetic\\OfficeA.EDB", include_restraints=True)
        sap_without = _FakeSap("C:\\synthetic\\OfficeB.EDB", include_restraints=False)

        rec_with = capture_preflight_on_sap(sap_with, prof=None, mode="coefficient", sds=1.0, sd1=0.45)
        rec_without = capture_preflight_on_sap(sap_without, prof=None, mode="coefficient", sds=1.0, sd1=0.45)

        self.assertEqual(len(rec_with["snapshot"]["preflight_inputs"]["joint_restraints"]), 2)
        self.assertEqual(rec_with["snapshot"]["preflight_inputs"]["joint_restraints"][0]["joint_id"], "N1")
        self.assertTrue(rec_with["snapshot"]["preflight_inputs"]["joint_restraints"][0]["rx"])
        self.assertFalse(rec_with["snapshot"]["preflight_inputs"]["joint_restraints"][1]["rx"])
        self.assertNotIn("joint_restraints", rec_without["snapshot"]["preflight_inputs"])

        # Biomarker status counts are identical regardless of optional restraint capture
        self.assertEqual(rec_with["preflight_audit"]["status_counts"], rec_without["preflight_audit"]["status_counts"])
        snap_direct = build_preflight_snapshot_from_tables(
            load_patterns=["DL"],
            load_cases=["DL"],
            stories_rows=[{"Story": "S1", "Height": "3.0"}],
            tower_rows=[{"BSName": "Base"}],
            spectrum_def_rows=[],
            combo_rows=[],
            section_summary_rows=[],
            rect_section_rows=[],
            section_assignment_rows=[],
            column_connectivity_rows=[],
            beam_connectivity_rows=[],
            joint_restraint_rows=[{"Joint": "J1", "UX": "Yes", "UY": "Yes", "UZ": "Yes"}],
        )
        self.assertEqual(snap_direct["preflight_inputs"]["joint_restraints"][0]["joint_id"], "J1")
        self.assertIn("Joint Assignments - Restraints", SHELL_DIAPHRAGM_RAFT_TABLES)
        audit_direct = audit_tbdy_model_by_coefficients(snap_direct)
        self.assertFalse(audit_direct["eligible_for_calculation"])
        self.assertIn(audit_direct["gate_decision"], ("HOLD_MISSING_INPUT", "REJECTED_MODEL_DEFECT"))

    def test_binder_v33_packet_and_mat_foundation_v33_equilibrium(self) -> None:
        empty_pkt = build_v33_joint_reaction_packet({})
        self.assertFalse(empty_pkt["captured"])
        self.assertEqual(empty_pkt["status"], "HOLD_MISSING_DIRECT_JOINTREACT")

        raft_pkt = {
            "tables": {
                "table_reads": {
                    "Joint Assignments - Restraints": {"status": "CAPTURED", "rows": [{"UniqueName": "N1", "UZ": "Yes"}]},
                    "Joint Reactions": {"status": "CAPTURED", "rows": [{"UniqueName": "N1", "OutputCase": "STATIC_1", "FZ": "500.0"}]},
                }
            }
        }
        pkt = build_v33_joint_reaction_packet(raft_pkt)
        self.assertTrue(pkt["captured"])
        self.assertEqual(pkt["restrained_uz_nodes"], ["N1"])
        self.assertAlmostEqual(pkt["reactions"][("N1", "STATIC_1")], 500.0)

        # Verify build_mat_foundation_inputs returns None cleanly on empty inputs
        self.assertIsNone(build_mat_foundation_inputs({}, {}))

    def test_faz16_files_outside_g2_fingerprint_list(self) -> None:
        src = inspect.getsource(g2_contract.frame_implementation_sha256)
        for rel in (
            "preflight_capture.py",
            "engineering/raft_joint_transfer.py",
            "engineering/phase2_supplemental_binder.py",
            "engineering/mat_foundation_eval.py",
            "engineering/story_sway_index.py",
            "phase2_supplemental_capture.py",
        ):
            self.assertNotIn(rel, src)


if __name__ == "__main__":
    unittest.main()
