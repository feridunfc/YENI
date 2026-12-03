"""Native-ID geometry checks and the two declared GE-CHK-111 support arrangements."""
import unittest

from tbdy_next.engineering.vertical_supports import column_on_beam_rule, vertical_support_paths
from tbdy_next.physical_story_scope import review_physical_story_scope
from test_vs07_physical_story_scope import with_inventory
from test_vs07_soft_story_b2 import b2_source


def support_model(points, frames, areas=None):
    source = b2_source()
    table = source["table_reads"]["Point Object Connectivity"]
    for name, (x, z, storey) in points.items():
        table["rows"].append({"UniqueName": name, "X": str(x), "Y": "0", "Z": str(z), "Story": storey})
    table["row_count"] = len(table["rows"])
    return with_inventory(source, frames, areas or {})


def run_geometry(source):
    scope = review_physical_story_scope(source)
    assert scope["source_inventory_complete"], scope["reason_codes"]
    return vertical_support_paths(source, scope)


class VerticalSupportTests(unittest.TestCase):
    def test_recipe_free_end_and_two_supported_legs(self):
        points = {"B": (5, 0, "Lower"), "upper": (5, 3, "Middle"),
                  "C": (10, 0, "Lower"), "foot": (10, -4, "Base")}
        frames = {"left-support": ("Column", ["0", "1"]), "left-beam": ("Beam", ["1", "B"]),
                  "loaded-column": ("Column", ["upper", "B"])}
        one = run_geometry(support_model(points, frames))
        row, = one["rows"]
        self.assertEqual(row["joints"], ["B"])
        self.assertIn("left-support", row["connections"][0])
        self.assertIn("Verify free-end", row["finding"])
        # The worked example independently declares B free. The native frame-only
        # census has no release or point-restraint record proving that condition.
        self.assertIn("prohibited", column_on_beam_rule(at_end=True, supported_ends=1, free_end_confirmed=True))
        self.assertNotIn("prohibited", column_on_beam_rule(at_end=True, supported_ends=1))
        frames.update({"right-beam": ("Beam", ["C", "B"]), "right-support": ("Column", ["foot", "C"])})
        row, = run_geometry(support_model(points, frames))["rows"]
        self.assertEqual(len(row["connections"]), 2)
        self.assertIn("3.6.2.4(b)", row["finding"])
        self.assertIn("4.4.3", row["finding"])
        self.assertIn("Verify span continuity", row["finding"])

    def test_coincident_but_distinct_column_nodes_and_partial_inventory(self):
        source = support_model({"copy": (0, 0, "Lower")}, {
            "below": ("Column", ["1","0"]), "above": ("Column", ["copy","2"])})
        result = run_geometry(source)
        self.assertEqual((result["expected_interfaces"],result["direct_interfaces"]), (1,0))
        self.assertEqual(result["rows"][0]["receiver_ids"], [])
        bad = dict(review_physical_story_scope(source), scope_sha256="unrelated")
        self.assertIsNone(vertical_support_paths(source, bad)["vertical_members"])
        self.assertIsNone(vertical_support_paths(source, {})["vertical_members"])

    def test_full_wall_edge_junction_and_suspended_panel(self):
        points = {"w0":(4,-4,"Base"), "w1":(4,0,"Lower"), "w2":(4,3,"Middle"),
                  "end0":(-2,-4,"Base"), "end1":(-2,0,"Lower"),
                  "far":(7,3,"Middle"), "low-left":(4,1,"Middle"), "low-right":(7,1,"Middle")}
        areas = {"below":("Wall",["0","w0","w1","1"]), "return":("Wall",["end0","0","1","end1"]),
                 "above":("Wall",["w2","2","1","w1"]), "raised":("Wall",["low-left","low-right","far","w2"])}
        result = run_geometry(support_model(points,{},areas))
        rows = {x["id"]:x for x in result["rows"]}
        self.assertEqual((result["vertical_members"],result["expected_interfaces"], result["direct_interfaces"]), (4,2,1))
        self.assertEqual((rows["above"]["status"],rows["above"]["receiver_ids"],rows["above"]["edge_length_m"]),
                         ("Supported wall junction",["Wall below"],4.0))
        self.assertIn("return",rows["above"]["connections"][0])
        self.assertEqual(rows["raised"]["receiver_ids"], [])
        self.assertEqual(rows["raised"]["connections"], ["Wall above at upper joint w2, down to joint w1"])
        self.assertEqual(result["formal_compliance"], "NOT_PROVEN")
