"""Physical support failures keep their end, load step and reinforcement revision."""
import copy
import unittest

from tbdy_next.engineering.support_disposition import FAIL, HOLD, PASS, support_dispositions
from tbdy_next.raft_punching_report import printable_support_summary, project_support_decisions


def punching(uid, mat, depth, *, node="n1", ratio=0.65):
    return {"key": f"{uid}/i/{node}/{mat}", "column": uid, "end": "I", "node": node,
            "mat_id": mat, "label": f"Col-{uid}", "mat_label": mat, "case": "Gravity",
            "step_type": "Single Value", "step_number": 0, "solved_sha256": "solve1",
            "force_check": {"within_limit": ratio <= 1, "ratio": ratio}, "corner_ratio": 0.7,
            "h_m": depth / 1000, "cover_mm": 50, "phi_mm": 20, "spacing_mm": 150,
            "layers": "both", "steel_material": "steel", "missing": []}


def physical(uid, faces):
    return {"member_id": uid, "label": f"Col-{uid}", "face_joints": ["n1", "n2"],
            "foundation_continuation": {"interfaces": [
                {"end": "I", "joint": "n1", "mat_id": mat, "mat_label": mat,
                 "available_mm": available, "required_mm": 800, "sufficient": available >= 800}
                for mat, available in faces]}}


def inventory(rows):
    return {"input_sha256": "input1", "solved_sha256": "solve1", "total": len(rows),
            "case": "Gravity", "step_type": "Single Value", "step_number": 0, "rows": rows,
            "model_slab_preferences": {"top_cover_mm": 15, "bottom_cover_mm": 15,
                                       "bar_size": "18", "inner_layer": "B"}}


class PhysicalSupportTests(unittest.TestCase):
    def setUp(self):
        self.rows = [punching("A", "west", 600), punching("A", "east", 800), punching("B", "east", 900)]
        self.detailing = {"columns": [physical("A", [("west", 600), ("east", 800)]),
                                      physical("B", [("east", 900)])]}
        self.revs = {"input_sha256": "input1", "columns": {
            x: {"candidate_revision_sha256": f"cage-{x}"} for x in ("A", "B")}}

    def evaluate(self, detail=None):
        return support_dispositions(inventory(self.rows), self.detailing, detail or {}, self.revs)

    def test_exact_interface_and_equality(self):
        result = self.evaluate()
        self.assertEqual(result["status"], FAIL)
        self.assertEqual(result["support_counts"], {FAIL: 1, PASS: 2})
        west, east = [next(x for x in result["supports"] if x["key"] == f"A/i/n1/{mat}") for mat in ("west", "east")]
        self.assertEqual((west["gravity_punching_status"], west["local_status"], west["status"]), (PASS, FAIL, FAIL))
        self.assertEqual(west["reasons"], ["FOUNDATION_DEPTH_BELOW_CONTINUATION"])
        self.assertEqual((east["available_mm"], east["required_mm"], east["status"]), (800, 800, PASS))
        self.assertEqual(result["engineering_release"], "NOT_READY")
        self.assertEqual(result["original_project_approval"], "NOT_GRANTED")
        view = project_support_decisions(result)
        rendered = next(r for r in view["rows"] if r["key"] == west["key"])
        self.assertEqual(rendered["cells"][-3:-1], [FAIL, FAIL])
        self.assertIn("15", rendered["note"])
        self.assertIn("50", rendered["note"])
        self.assertIn("FOUNDATION_DEPTH_BELOW_CONTINUATION", printable_support_summary(view))
        old = east["mat_revision_sha256"]
        self.rows[1]["spacing_mm"] = 175
        changed = next(r for r in self.evaluate()["supports"] if r["key"] == east["key"])
        self.assertNotEqual(old, changed["mat_revision_sha256"])

    def test_missing_punching_does_not_erase_a_known_failure(self):
        self.rows[0]["force_check"] = None
        self.rows[0]["corner_ratio"] = None
        self.rows[0]["missing"] = ["STEP_FORCES"]
        self.rows[2]["force_check"] = None
        self.revs["columns"].pop("B")
        members = {r["key"]: r for r in self.evaluate()["supports"]}
        failed = members["A/i/n1/west"]
        self.assertEqual((failed["status"], failed["force_ratio"]), (FAIL, None))
        self.assertEqual(failed["missing_punching_inputs"], ["STEP_FORCES"])
        self.assertEqual(members["B/i/n1/east"]["status"], HOLD)
        unknown = support_dispositions(None, self.detailing, {}, self.revs)
        self.assertIsNone(unknown["expected_supports"])
        self.assertEqual(unknown["status"], FAIL)

    def test_same_node_different_member_mat_or_end_never_substitutes(self):
        self.rows[2]["node"] = "other"
        self.rows[2]["key"] = "B/i/other/east"
        result = self.evaluate()
        self.assertIsNone(result["expected_supports"])
        self.assertEqual({r["status"] for r in result["supports"] if r["column"] == "B"}, {HOLD})
        self.rows[2]["end"] = "J"
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_foreign_solve_step_duplicates_and_inconsistent_dimensions(self):
        for field, value in (("case", "Wind"), ("step_type", "Max"), ("step_number", 1),
                             ("solved_sha256", "other"), ("h_m", 0.55)):
            with self.subTest(field=field):
                rows = copy.deepcopy(self.rows)
                rows[0][field] = value
                with self.assertRaises(ValueError):
                    support_dispositions(inventory(rows), self.detailing, {}, self.revs)
        with self.assertRaises(ValueError):
            support_dispositions(inventory(self.rows + [self.rows[0]]), self.detailing, {}, self.revs)
        with self.assertRaises(ValueError):
            support_dispositions(inventory(self.rows), self.detailing, {}, {**self.revs, "input_sha256": "foreign"})

    def test_force_and_corner_limits_remain_independent(self):
        self.rows[1]["force_check"] = {"ratio": 1.04, "within_limit": False}
        self.rows[2]["corner_ratio"] = 1.02
        members = {r["key"]: r for r in self.evaluate()["supports"]}
        self.assertIn("GRAVITY_PUNCHING_FORCE_EXCEEDED", members["A/i/n1/east"]["reasons"])
        self.assertIn("GRAVITY_PUNCHING_CORNER_STRESS_EXCEEDED", members["B/i/n1/east"]["reasons"])

    def test_joint_failure_is_at_the_incident_end_only(self):
        self.detailing["columns"][1]["face_joints"] = ["n1", "other"]
        joint = {"joint_id": "n2", "column_id": "A", "registered_3d_min_clearance_mm": -9,
                 "registered_3d_clash_count": 1, "registered_3d_collision_free": False}
        beam = {"member_id": "beam", "label": "Beam", "c29_end": "J", "c29_joint_id": "n2",
                "far_end_joint_id": "remote", "c29_pass_through_or_hook_ok": True,
                "far_end_anchorage_ok": True, "far_end_support": "COLUMN",
                "reviewed_ends": {"I": {"node": "remote", "revision_sha256": "local-bar-I"},
                                  "J": {"node": "n2", "revision_sha256": "local-bar-J"}}}
        detail = {"joints": [joint], "connected_beams": [beam]}
        result = self.evaluate(detail)
        self.assertEqual(result["joints"][0]["status"], FAIL)
        near, far = result["beam_ends"]
        self.assertEqual((near["role"], near["status"], near["node"]), ("INCIDENT", HOLD, "n2"))
        self.assertEqual((far["role"], far["status"], far["beam_selection_status"]), ("REMOTE", PASS, HOLD))
        self.assertNotEqual(near["end_revision_sha256"], far["end_revision_sha256"])
        members = {r["key"]: r for r in result["supports"]}
        self.assertEqual(members["B/i/n1/east"]["status"], PASS)
        self.assertEqual((members["A/i/n1/east"]["local_status"], members["A/i/n1/east"]["status"]), (PASS, HOLD))
        self.assertEqual(members["A/i/n1/east"]["linked_joints"], ["n2"])
        beam["far_end_anchorage_ok"] = False
        self.assertEqual(self.evaluate(detail)["beam_ends"][1]["status"], FAIL)
        beam["far_end_support"] = "UNRESOLVED"
        self.assertEqual(self.evaluate(detail)["beam_ends"][1]["status"], HOLD)
        beam["reviewed_ends"]["I"]["node"] = "n2"
        with self.assertRaises(ValueError):
            self.evaluate(detail)
