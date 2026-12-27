"""Faz 19 tests: single-session live restraints, reactions, float64 column precision & HOLD histogram."""
from __future__ import annotations

import base64
import hashlib
import inspect
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tbdy_next.engineering import g2_contract
from tbdy_next.engineering.column_pmm import bind_configured_output_cuts
from tbdy_next.engineering.hold_histogram import (
    STATUS_FAIL_DROP_STOP,
    STATUS_VALID,
    build_hold_histogram,
    compare_hold_histograms,
)
from tbdy_next.etabs_geometry import (
    COLUMN_FULL_PRECISION_SCHEMA,
    capture_column_full_precision_geometry,
)
from tbdy_next.phase2_supplemental_capture import (
    TARGETED_CAPTURE_SCHEMA,
    capture_targeted_live_precision_and_restraints,
)


def _fake_sap(*, units: int = 6, locked: bool = True, fail_uid: str | None = None):
    combo_state = {"selected": ["COMBO_INITIAL"]}
    coords = {
        "P1": (1.0, 2.0, 0.0),
        "P2": (1.0, 2.0, 3.123456789),
    }

    class _PointObj:
        def GetCoordCartesian(self, pt, x, y, z, csys):
            cx, cy, cz = coords[pt]
            return (cx, cy, cz, 0)

    class _FrameObj:
        def GetPoints(self, uid, pi, pj):
            if uid == fail_uid:
                return ("", "", 1)
            return ("P1", "P2", 0)

        def GetEndLengthOffset(self, uid, auto, l1, l2, rz):
            return (True, 0.0, 0.35001234, 0.5, 0)

    class _RespCombo:
        def GetNameList(self, count, names):
            return (2, ("G_ULT", "G_SLS"), 0)

    class _Db:
        def GetComboSelectedForDisplay(self, count, names):
            return (len(combo_state["selected"]), tuple(combo_state["selected"]), 0)

        def SetComboSelectedForDisplay(self, name, select):
            cur = set(combo_state["selected"])
            if select:
                cur.add(name)
            else:
                cur.discard(name)
            combo_state["selected"] = sorted(cur)
            return 0

        def GetOutputOptionsForDisplay(self):
            return (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)

    sap = SimpleNamespace(
        GetPresentUnits=lambda: units,
        GetModelIsLocked=lambda: locked,
        PointObj=_PointObj(),
        FrameObj=_FrameObj(),
        RespCombo=_RespCombo(),
        DatabaseTables=_Db(),
    )
    return sap, combo_state


class Faz19LivePrecisionAndRestraintsTests(unittest.TestCase):
    def test_capture_column_full_precision_geometry_float64_and_error(self) -> None:
        sap, _ = _fake_sap(fail_uid="C_BAD")
        res = capture_column_full_precision_geometry(sap, ["C1", "C_BAD", "C1"])
        self.assertEqual(res["schema"], COLUMN_FULL_PRECISION_SCHEMA)
        self.assertTrue(res["unit_state_unchanged"])
        self.assertEqual(res["column_count"], 2)
        self.assertEqual(res["captured_count"], 1)
        self.assertEqual(res["error_count"], 1)
        obs = res["observations"]["C1"]
        self.assertAlmostEqual(obs["length_m"], 3.123456789, places=9)
        self.assertAlmostEqual(obs["offset_j_m"], 0.35001234, places=8)
        self.assertEqual(obs["offset_i_m"], 0.0)
        self.assertTrue(obs["auto_offset"])
        self.assertIn("C_BAD", res["errors"])

    def test_bind_configured_output_cuts_uses_verified_float64_and_rejects_mismatch(self) -> None:
        def _snap(fp_len: float, fp_oj: float) -> dict:
            return {
                "geometry_capture": {
                    "schema": "tbdy.next.geometry.capture.v2",
                    "unit_state_unchanged": True,
                    "present_units": 6,
                    "present_units_after": 6,
                    "tables": {
                        "COLUMN_CONNECTIVITY": {
                            "table_key": "Column Object Connectivity",
                            "status": "CAPTURED",
                            "fields": ["Story", "UniqueName", "UniquePtI", "UniquePtJ", "Length"],
                            "row_count": 1,
                            "rows": [{"Story": "S1", "UniqueName": "C1", "UniquePtI": "P1", "UniquePtJ": "P2", "Length": "3.1235"}],
                            "field_metadata": {
                                "status": "OK",
                                "table_version": 1,
                                "units_by_field": {"Story": "", "UniqueName": "", "UniquePtI": "", "UniquePtJ": "", "Length": "m"},
                            },
                        }
                    },
                    "column_full_precision_geometry": {
                        "schema": COLUMN_FULL_PRECISION_SCHEMA,
                        "unit_state_unchanged": True,
                        "present_units": 6,
                        "present_units_after": 6,
                        "observations": {
                            "C1": {
                                "length_m": fp_len,
                                "offset_i_m": 0.0,
                                "offset_j_m": fp_oj,
                            }
                        },
                    },
                },
                "column_axial": {
                    "r10_source": {
                        "schema": "tbdy.next.r10-live-source.v1",
                        "model_locked_before": True,
                        "model_locked_after": True,
                        "units_before": 6,
                        "units_after": 6,
                        "table_reads": {
                            "Frame Assignments - End Length Offsets": {
                                "table_key": "Frame Assignments - End Length Offsets",
                                "status": "CAPTURED",
                                "fields": ["Story", "UniqueName", "OffsetI", "OffsetJ"],
                                "row_count": 1,
                                "rows": [{"Story": "S1", "UniqueName": "C1", "OffsetI": "0", "OffsetJ": "0.35"}],
                                "field_metadata": {
                                    "status": "OK",
                                    "table_version": 1,
                                    "units_by_field": {"Story": "", "UniqueName": "", "OffsetI": "m", "OffsetJ": "m"},
                                },
                            },
                            "Objects and Elements - Joints": {
                                "table_key": "Objects and Elements - Joints",
                                "status": "EMPTY_TABLE",
                                "fields": ["ElmName", "GlobalX", "GlobalY", "GlobalZ"],
                                "row_count": 0,
                                "rows": [],
                                "field_metadata": {
                                    "status": "OK",
                                    "table_version": 1,
                                    "units_by_field": {"ElmName": "", "GlobalX": "m", "GlobalY": "m", "GlobalZ": "m"},
                                },
                            },
                        },
                    }
                },
            }

        mesh = {
            "C1": {
                "expected_analysis_element_ids": ["E1"],
                "single_element_end_joints": ["P1", "P2"],
                "station_assignment": {"Story": "S1", "UniqueName": "C1", "StationOpt": "Min Stations", "MaxSpacing": "None", "MinStations": "3"},
            }
        }
        # Consistent (< 1 mm) -> uses native float64, display_rounding_m == 0.0
        ok = bind_configured_output_cuts(_snap(3.123456789, 0.35001234), mesh)["C1"]
        self.assertEqual(ok["status"], "REQUIRED_SUBSET_BOUND")
        self.assertEqual(ok["precision_source"], "NATIVE_COM_FLOAT64")
        self.assertAlmostEqual(ok["length_m"], 3.123456789, places=9)
        self.assertNotIn("display_rounding_m", ok)

        # Mismatch (> 1 mm) -> ignores native override and keeps display rounding bound
        mm = bind_configured_output_cuts(_snap(3.2500, 0.35), mesh)["C1"]
        self.assertNotIn("precision_source", mm)
        self.assertGreater(mm.get("display_rounding_m", 0.0), 0.0)

    def test_targeted_single_session_capture_and_restore(self) -> None:
        sap, combo_state = _fake_sap()
        calls: list[tuple[str, tuple[str, ...]]] = []

        def _fake_capture(sap_obj, *, action, exact, cases, max_rows):
            calls.append((action, tuple(exact)))
            tname = exact[0]
            return {"table_reads": {tname: {"status": "CAPTURED", "row_count": 2, "rows": [{"k": "1"}, {"k": "2"}]}}}

        parent_payload = {
            "geometry_capture": {
                "tables": {
                    "COLUMN_CONNECTIVITY": {
                        "rows": [{"UniqueName": "C1", "Length": "3.1235"}],
                    }
                }
            },
            "column_axial": {
                "combination_plan": {
                    "design_assignment": {"groups": {"gravity": ["G_ULT", "G_SLS"]}}
                }
            },
        }
        with TemporaryDirectory() as tmp:
            edb = Path(tmp) / "m.EDB"
            edb.write_bytes(b"fake-edb-bytes")
            edb_sha = hashlib.sha256(b"fake-edb-bytes").hexdigest()
            archive = {
                "observed_edb_sha256": edb_sha,
                "model_export_base64": base64.b64encode(b"e2k").decode("ascii"),
                "log_base64": base64.b64encode(b"log").decode("ascii"),
            }
            with (
                patch("tbdy_next.phase2_supplemental_capture._live_edb_sha256", return_value=edb_sha),
                patch("tbdy_next.phase2_supplemental_capture.selected_combinations", side_effect=lambda db: tuple(combo_state["selected"])),
                patch("tbdy_next.phase2_supplemental_capture.set_combinations", side_effect=lambda db, target: combo_state.__setitem__("selected", list(target))),
            ):
                pkt = capture_targeted_live_precision_and_restraints(
                    sap, parent_payload, "a" * 64, archive, capture_fn=_fake_capture
                )
        self.assertEqual(pkt["schema"], TARGETED_CAPTURE_SCHEMA)
        self.assertEqual(calls, [
            ("capture", ("Joint Assignments - Restraints",)),
            ("capture", ("Joint Reactions",)),
        ])
        self.assertEqual(combo_state["selected"], ["COMBO_INITIAL"])
        self.assertEqual(pkt["summary"]["restraints_row_count"], 2)
        self.assertEqual(pkt["summary"]["reactions_row_count"], 2)
        self.assertEqual(pkt["summary"]["column_precision_captured_count"], 1)
        self.assertEqual(pkt["formal_compliance"], "NOT_PROVEN")
        self.assertEqual(pkt["engineering_release"], "NOT_READY")

    def test_hold_histogram_detects_physical_fail_drop(self) -> None:
        def _summary(col_fail: int, col_hold: int, beam_stir: int) -> dict:
            return {
                "run_id": "RUN-19",
                "columns": {
                    "status_counts": {"failed": col_fail, "hold": col_hold},
                    "hold_reason_counts": {"MODEL_CLEAR_LENGTH_UNRESOLVED": col_hold},
                    "failed_columns": [{"id": f"C{i}"} for i in range(col_fail)],
                },
                "beams": {
                    "beam_count": 20,
                    "qualified_beam_count": 10,
                    "concurrent_longitudinal_exceedances": 2,
                    "concurrent_stirrup_exceedances": beam_stir,
                    "combined_web_crushing_exceedances": 1,
                },
                "walls_and_joints": {"wall_sections_summary": {"axial_limit_exceedances": 0}},
                "slabs_and_supports": {"held_support_count": 4, "failed_support_count": 0},
                "global_behavior": {
                    "story_sway_index": {
                        "basement_sway_policy_audit": {
                            "motor_sway_policy_changed": False,
                            "restraint_evidence": {
                                "status": "BASEMENT_RESTRAINT_EVIDENCE_CAPTURED_POLICY_HELD",
                                "restraint_table_captured": True,
                                "restrained_joint_count": 12,
                                "hold_released": False,
                            },
                        }
                    }
                },
            }

        before = build_hold_histogram(_summary(col_fail=12, col_hold=94, beam_stir=5))
        after_ok = build_hold_histogram(_summary(col_fail=12, col_hold=80, beam_stir=5))
        cmp_ok = compare_hold_histograms(before, after_ok)
        self.assertFalse(cmp_ok["relaxation_suspected"])
        self.assertEqual(cmp_ok["status"], STATUS_VALID)
        self.assertEqual(cmp_ok["hold_deltas"]["columns.hold_total"]["delta"], -14)

        after_drop = build_hold_histogram(_summary(col_fail=11, col_hold=80, beam_stir=5))
        cmp_drop = compare_hold_histograms(before, after_drop)
        self.assertTrue(cmp_drop["relaxation_suspected"])
        self.assertEqual(cmp_drop["status"], STATUS_FAIL_DROP_STOP)
        self.assertIn("columns.physical_fail_count", cmp_drop["physical_fail_drops"])

    def test_faz19_files_outside_g2_fingerprint_list(self) -> None:
        src = inspect.getsource(g2_contract.frame_implementation_sha256)
        for rel in (
            "etabs_geometry.py",
            "engineering/column_pmm.py",
            "phase2_supplemental_capture.py",
            "engineering/hold_histogram.py",
        ):
            self.assertNotIn(rel, src)


if __name__ == "__main__":
    unittest.main()
