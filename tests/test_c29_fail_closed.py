"""Fail-closed negative tests for C29 joint detail and support dispositions."""
from __future__ import annotations

import unittest
from copy import deepcopy

from tbdy_next.engineering.c29_joint_detail import evaluate_c29_joint_detail
from tbdy_next.engineering.support_disposition import HOLD, PASS, support_dispositions

C29_IDS = ("225", "142", "64")


def _passing_support_inputs():
    rows = [{
        "key": "B/i/n1/east", "column": "B", "end": "I", "node": "n1",
        "mat_id": "east", "label": "Col-B", "mat_label": "east", "case": "Gravity",
        "step_type": "Single Value", "step_number": 0, "solved_sha256": "solve1",
        "force_check": {"within_limit": True, "ratio": 0.65}, "corner_ratio": 0.7,
        "h_m": 0.9, "cover_mm": 50, "phi_mm": 20, "spacing_mm": 150,
        "layers": "both", "steel_material": "steel", "missing": [],
    }]
    inv = {
        "input_sha256": "input1", "solved_sha256": "solve1", "total": 1,
        "case": "Gravity", "step_type": "Single Value", "step_number": 0, "rows": rows,
        "model_slab_preferences": {
            "top_cover_mm": 15, "bottom_cover_mm": 15, "bar_size": "18", "inner_layer": "B",
        },
    }
    detailing = {"columns": [{
        "member_id": "B", "label": "Col-B", "face_joints": ["n1", "n2"],
        "foundation_continuation": {"interfaces": [{
            "end": "I", "joint": "n1", "mat_id": "east", "mat_label": "east",
            "available_mm": 900, "required_mm": 800, "sufficient": True,
        }]},
    }]}
    revs = {"input_sha256": "input1", "columns": {"B": {"candidate_revision_sha256": "cage-B"}}}
    return inv, detailing, revs


def _source_with_columns(rows, *, pt_status="CAPTURED"):
    table_reads = {}
    if pt_status is not None:
        table_reads["Point Object Connectivity"] = {"status": pt_status, "rows": []}
    return {
        "vs06_b1_geometry_source": {"table_reads": table_reads},
        "geometry_capture": {
            "tables": {
                "COLUMN_CONNECTIVITY": {"status": "CAPTURED", "rows": rows},
            }
        },
    }


def _r10_complete():
    return {
        "r10_live": {"per_member": {cid: {"member_id": cid} for cid in C29_IDS}},
        "beam_r10": {"beams": []},
    }


def _conf_complete():
    return {
        "columns": [
            {"member_id": cid, "foundation_continuation": {"model_depth_mm": 900}, "schedule": {"tie_count": 10}}
            for cid in C29_IDS
        ]
    }


class TestC29FailClosed(unittest.TestCase):
    def test_complete_model_without_c29_returns_not_applicable_and_does_not_hold(self):
        source = _source_with_columns([
            {"UniqueName": "C1", "ColumnBay": "C1"},
            {"UniqueName": "C2", "ColumnBay": "C2"},
        ])
        stages = {"r10_live": {"per_member": {}}, "beam_r10": {"beams": []}}
        confinement = {"columns": []}

        detail = evaluate_c29_joint_detail(source, stages, confinement)

        self.assertEqual(detail["status"], "NOT_APPLICABLE_OUTSIDE_C29_STACK")
        self.assertIs(detail["applicability_proven"], True)
        self.assertEqual(detail["reason"], "MODEL_HAS_NO_C29_STACK")

        inv, detailing, revs = _passing_support_inputs()
        out = support_dispositions(inv, detailing, detail, revs)
        self.assertEqual(out["status"], PASS)

    def test_c29_present_missing_point_connectivity_returns_unbound_and_forces_hold(self):
        source = _source_with_columns(
            [{"UniqueName": "225", "ColumnBay": "C29"}],
            pt_status=None,
        )
        stages = {"r10_live": {"per_member": {}}, "beam_r10": {"beams": []}}
        confinement = {"columns": []}

        detail = evaluate_c29_joint_detail(source, stages, confinement)

        self.assertEqual(detail["status"], "C29_GEOMETRY_OR_CAGE_UNBOUND")
        self.assertEqual(detail["reason"], "POINT_OBJECT_CONNECTIVITY_NOT_CAPTURED")
        self.assertIs(detail["applicability_proven"], False)

        inv, detailing, revs = _passing_support_inputs()
        out = support_dispositions(inv, detailing, detail, revs)
        self.assertEqual(out["status"], HOLD)

    def test_c29_present_missing_cage_or_r10_or_foundation_forces_hold(self):
        source = _source_with_columns([{"UniqueName": "225", "ColumnBay": "C29"}])

        missing_r10 = _r10_complete()
        del missing_r10["r10_live"]["per_member"]["64"]

        missing_foundation = _conf_complete()
        missing_foundation["columns"][0].pop("foundation_continuation")

        missing_schedule = _conf_complete()
        missing_schedule["columns"][1].pop("schedule")

        cases = [
            (missing_r10, _conf_complete(), "C29_R10_COLUMNS_INCOMPLETE:64"),
            (_r10_complete(), missing_foundation, "C29_FOUNDATION_CONTINUATION_MISSING:225"),
            (_r10_complete(), missing_schedule, "C29_CONFINEMENT_SCHEDULE_MISSING:142"),
        ]
        inv, detailing, revs = _passing_support_inputs()
        for stages, confinement, expected_reason in cases:
            with self.subTest(reason=expected_reason):
                detail = evaluate_c29_joint_detail(source, stages, confinement)
                self.assertEqual(detail["status"], "C29_GEOMETRY_OR_CAGE_UNBOUND")
                self.assertEqual(detail["reason"], expected_reason)
                self.assertIs(detail["applicability_proven"], False)
                out = support_dispositions(inv, detailing, detail, revs)
                self.assertEqual(out["status"], HOLD)

    def test_missing_column_connectivity_fails_closed(self):
        source = {"geometry_capture": {"tables": {}}}
        stages = {"r10_live": {"per_member": {}}, "beam_r10": {"beams": []}}
        confinement = {"columns": []}

        detail = evaluate_c29_joint_detail(source, stages, confinement)

        self.assertEqual(detail["status"], "C29_GEOMETRY_OR_CAGE_UNBOUND")
        self.assertEqual(detail["reason"], "COLUMN_CONNECTIVITY_NOT_CAPTURED")
        self.assertIs(detail["applicability_proven"], False)

        inv, detailing, revs = _passing_support_inputs()
        out = support_dispositions(inv, detailing, detail, revs)
        self.assertEqual(out["status"], HOLD)

    def test_support_dispositions_rejects_unproven_not_applicable(self):
        inv, detailing, revs = _passing_support_inputs()

        unproven = {
            "status": "NOT_APPLICABLE_OUTSIDE_C29_STACK",
            "applicability_proven": False,
        }
        self.assertEqual(support_dispositions(inv, detailing, unproven, revs)["status"], HOLD)

        proven = {"status": "NOT_APPLICABLE_OUTSIDE_C29_STACK", "applicability_proven": True}
        self.assertEqual(support_dispositions(inv, detailing, proven, revs)["status"], PASS)
        for detail in (
            {},
            {"status": "NOT_APPLICABLE_OUTSIDE_C29_STACK"},
        ):
            with self.subTest(detail=detail):
                self.assertEqual(support_dispositions(inv, detailing, detail, revs)["status"], HOLD)

    def test_partial_detail_rows_hold_instead_of_keyerror(self):
        inv, detailing, revs = _passing_support_inputs()
        cases = (
            {"status": "C29_GEOMETRY_OR_CAGE_UNBOUND", "joints": [{"joint_id": "x"}], "connected_beams": []},
            {"status": "C29_GEOMETRY_OR_CAGE_UNBOUND", "joints": [], "connected_beams": [{"member_id": "b"}]},
        )
        for detail in cases:
            with self.subTest(detail=detail):
                original = deepcopy(detail)
                self.assertEqual(support_dispositions(inv, detailing, detail, revs)["status"], HOLD)
                self.assertEqual(detail, original)

    def test_missing_corner_stress_holds(self):
        inv, detailing, revs = _passing_support_inputs()
        inv["rows"][0]["corner_ratio"] = None
        detail = {"status": "NOT_APPLICABLE_OUTSIDE_C29_STACK", "applicability_proven": True}
        out = support_dispositions(inv, detailing, detail, revs)
        self.assertEqual(out["status"], HOLD)
        self.assertIn("GRAVITY_PUNCHING_CORNER_STRESS_REQUIRED", out["supports"][0]["reasons"])


if __name__ == "__main__":
    unittest.main()
