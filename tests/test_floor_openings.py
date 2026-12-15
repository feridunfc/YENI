"""A2-I area, native coverage, and strict one-third comparisons."""
from fractions import Fraction as F
import unittest

from tbdy_next.engineering.floor_openings import area_ratio, floor_opening_area, measure_floor, reviewed_floor_plan
from tbdy_next.engineering.floor_projections import floor_projections


def rect(x0, y0, x1, y1):
    return [(F(x), F(y)) for x, y in [(x0,y0),(x1,y0),(x1,y1),(x0,y1)]]


class FloorOpeningAreaTests(unittest.TestCase):
    def test_worked_example_and_strict_boundary(self):
        ratio, observed = area_ratio(F("3274.4050014"), F("91.4449986"))
        self.assertAlmostEqual(float(ratio) * 100, 2.7927210764)
        self.assertFalse(observed)
        self.assertTrue(area_ratio(F("3274.4050014"), F(1200))[1])
        self.assertEqual(area_ratio(F(3), F(1)), (F(1, 3), False))
        self.assertTrue(area_ratio(F(3), F(1) + F(1, 10**18))[1])

    def test_overlapping_openings_count_once_at_equality(self):
        outer = rect(0, 0, 6, 3)
        holes = [rect(1, 1, 4, 3), rect(2, 1, 3, 3)]
        # The two native openings are superimposed on one continuous slab object.
        self.assertEqual(measure_floor(outer, holes, [outer], holes), (18, 6, F(1, 3), False))
        self.assertEqual(measure_floor(outer, [], [outer, outer], []), (18, 0, 0, False))

    def test_reentrant_boundary_and_partially_overlapping_voids(self):
        outer = [(F(x),F(y)) for x,y in [(0,0),(5,0),(5,2),(3,2),(3,4),(0,4)]]
        holes = [rect(1, 0, 3, 2), rect(2, 1, 3, 3)]
        self.assertEqual(measure_floor(outer, holes, [outer], holes), (16, 5, F(5, 16), False))

    def test_omitted_void_and_equal_area_wrong_placement(self):
        outer, cut = rect(0, 0, 6, 2), rect(1, 0, 2, 2)
        for holes in ([], [rect(3, 0, 4, 2)], [rect(5, 0, 7, 2)]):
            with self.subTest(holes=holes), self.assertRaises(ValueError):
                measure_floor(outer, holes, [outer], [cut])
        with self.assertRaises(ValueError):
            measure_floor(outer, [], [rect(0,0,5,2)], [])

    def test_non_simple_or_oblique_ring_requires_review(self):
        for ring in ([(0,0),(1,1),(0,2),(-1,1)], [(0,0),(3,0),(3,3),(1,3),(1,-1),(0,-1)]):
            with self.subTest(ring=ring), self.assertRaises(ValueError):
                measure_floor(ring, [], [ring], [])

    def test_missing_inventory_has_no_numerical_verdict(self):
        result = floor_opening_area({}, {}, {"story":"L1", "inventory_complete":False})
        self.assertEqual(result["status"], "HOLD")
        self.assertIsNone(result["exceeds_one_third"])
        self.assertIsNone(result["ratio"])

    def test_reviewed_opening_geometry_binds_to_native_objects_and_revision(self):
        from base64 import b64encode
        from hashlib import sha256

        def table(name, rows, units):
            fields = list(rows[0])
            return {"table_key": name, "status": "CAPTURED", "rows": rows, "row_count": len(rows),
                    "fields": fields, "field_metadata": {"status":"OK", "field_keys": fields, "units_by_field":units}}
        outer = rect(0,0,3,1)
        hole = rect(0,0,1,1)
        coords = list(dict.fromkeys(outer + hole))
        ids = {p:str(i+1) for i,p in enumerate(coords)}
        point_rows = [dict(UniqueName=uid, PointBay="p"+uid, Story="L", X=str(p[0]), Y=str(p[1]), Z="4")
                      for p,uid in ids.items()]
        sections = [dict(UniqueName="s", Label="S", Story="L", PropType="Slab", SectProp="S15"),
                    dict(UniqueName="o", Label="O", Story="L", PropType="Opening", SectProp="None")]
        floor = dict(UniqueName="s", Story="L", FloorBay="S", Order="None", Area="3.00")
        floor.update({"UniquePt"+str(n):ids[p] for n,p in enumerate(outer,1)})
        geom = {"Point Object Connectivity":table("Point Object Connectivity", point_rows, dict.fromkeys("XYZ","m")),
                "Area Assignments - Section Properties":table("Area Assignments - Section Properties",sections,{})}
        native = {"Floor Object Connectivity":table("Floor Object Connectivity",[floor],{"Area":"m2"}),
                  "Slab Property Definitions":table("Slab Property Definitions",[dict(Name="S15", PropType="Slab")],{})}
        deck = ('AREA "O" AREA 4 ' + ' '.join("p"+ids[p] for p in hole) + ' 0 0 0 0\n'
                'AREAASSIGN "O" "L" OPENING "Yes"').encode()
        src = {"analysis_archive":{"model_export_base64":b64encode(deck).decode()},
               "vs06_b1_geometry_source":{"table_reads":geom}, "column_axial":{"r10_source":{"table_reads":native}}}
        plan = {"schema":"tbdy.next.floor-opening-plan.v1", "story":"L", "inventory_complete":True,
                "model_export_sha256":sha256(deck).hexdigest(), "outline":[ids[p] for p in outer],
                "openings":[{"id":"shaft", "points":[ids[p] for p in hole]}]}
        scope = {"source_inventory_complete":True, "stories":[dict(story="L", applicability="IN_SCOPE", upper_elevation_m="4")]}
        result, outline = reviewed_floor_plan(src, scope, plan)
        self.assertEqual((result["gross_m2"],result["opening_m2"],result["exceeds_one_third"]), ("3","1",False))
        projections = floor_projections(outline, result)
        self.assertEqual((projections["status"], projections["candidate_count"]), ("A3 not observed", 0))
        for changes in ({"openings":[]},{"model_export_sha256":"0"*64},{"outline":"1234"}):
            partial = floor_opening_area(src, scope, {**plan,**changes})
            self.assertEqual((partial["status"],partial["ratio"]), ("HOLD",None))

    def test_cli_archives_an_unresolved_plan_and_prints_its_hold(self):
        import io
        import json
        from contextlib import redirect_stdout
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from tbdy_next.cli import main
        from tbdy_next.reporting import build_complete_report, build_printable_html
        from vertical_slice_fixture import source_and_request

        raw, request = source_and_request()
        with TemporaryDirectory() as temp:
            root = Path(temp)
            source, scenario, plan = (root / name for name in ("input.json", "scenario.json", "plan.json"))
            source.write_bytes(raw)
            scenario.write_text(json.dumps(request), encoding="utf8")
            plan.write_text(json.dumps({"schema":"tbdy.next.floor-opening-plan.v1", "story":"L",
                                        "inventory_complete":False}), encoding="utf8")
            output = io.StringIO()
            with redirect_stdout(output):
                code = main(["run-pipeline","--source",str(source),"--case","Modal","--out",str(root/"runs"),
                             "--design-scenario",str(scenario),"--floor-opening-plan",str(plan)])
            self.assertEqual(code,0, output.getvalue())
            run = Path(json.loads(output.getvalue())["run_dir"])
            plan.unlink()
            report = build_complete_report(run.parent,run.name)
            self.assertEqual(report["floor_opening_table"]["rows"][0][-1],"HOLD")
            self.assertIsNone(report["floor_opening_area"]["ratio"])
            self.assertIn('id="floor-opening-area"',build_printable_html(report))
            self.assertEqual(report["floor_projections"]["status"], "HOLD")
            self.assertIsNone(report["floor_projections"]["candidate_count"])
            self.assertIn('id="floor-plan-projections"', build_printable_html(report))

    def test_multi_storey_floor_openings_and_projections_with_partial_hold(self):
        from base64 import b64encode
        from hashlib import sha256
        from tbdy_next.reporting import _floor_opening_table, _floor_projection_table

        def table(name, rows, units):
            fields = list(rows[0])
            return {"table_key": name, "status": "CAPTURED", "rows": rows, "row_count": len(rows),
                    "fields": fields, "field_metadata": {"status": "OK", "field_keys": fields, "units_by_field": units}}

        l1_outer = [(F(x), F(y)) for x, y in [(0, 0), (10, 0), (10, 4), (6, 4), (6, 6), (0, 6)]]
        s1a, s1b = rect(0, 0, 6, 6), rect(6, 0, 10, 4)
        l2_outer, o2 = rect(0, 0, 10, 6), rect(1, 1, 3, 3)

        point_rows = []
        ids = {}
        counter = 0

        def reg(story, z, pts):
            nonlocal counter
            for p in pts:
                key = (story, p)
                if key not in ids:
                    counter += 1
                    uid = str(counter)
                    ids[key] = uid
                    point_rows.append(dict(UniqueName=uid, PointBay="p" + uid, Story=story,
                                           X=str(p[0]), Y=str(p[1]), Z=str(z)))

        for poly in (l1_outer, s1a, s1b):
            reg("L1", 4, poly)
        for poly in (l2_outer, o2):
            reg("L2", 8, poly)

        sections = [
            dict(UniqueName="s1a", Label="S1a", Story="L1", PropType="Slab", SectProp="S15"),
            dict(UniqueName="s1b", Label="S1b", Story="L1", PropType="Slab", SectProp="S15"),
            dict(UniqueName="s2", Label="S2", Story="L2", PropType="Slab", SectProp="S15"),
            dict(UniqueName="o2", Label="O2", Story="L2", PropType="Opening", SectProp="None"),
        ]
        floors = []
        for uid, lbl, st, poly, area in (
            ("s1a", "S1a", "L1", s1a, "36.00"),
            ("s1b", "S1b", "L1", s1b, "16.00"),
            ("s2", "S2", "L2", l2_outer, "60.00"),
        ):
            row = dict(UniqueName=uid, Story=st, FloorBay=lbl, Order="None", Area=area)
            row.update({"UniquePt" + str(n): ids[(st, p)] for n, p in enumerate(poly, 1)})
            floors.append(row)

        geom = {
            "Point Object Connectivity": table("Point Object Connectivity", point_rows, dict.fromkeys("XYZ", "m")),
            "Area Assignments - Section Properties": table("Area Assignments - Section Properties", sections, {}),
        }
        native = {
            "Floor Object Connectivity": table("Floor Object Connectivity", floors, {"Area": "m2"}),
            "Slab Property Definitions": table("Slab Property Definitions", [dict(Name="S15", PropType="Slab")], {}),
        }
        deck = (
            'AREA "O2" AREA 4 ' + " ".join("p" + ids[("L2", p)] for p in o2) + ' 0 0 0 0\n'
            'AREAASSIGN "O2" "L2" OPENING "Yes"'
        ).encode()
        src = {
            "analysis_archive": {"model_export_base64": b64encode(deck).decode()},
            "vs06_b1_geometry_source": {"table_reads": geom},
            "column_axial": {"r10_source": {"table_reads": native}},
        }
        scope = {
            "source_inventory_complete": True,
            "stories": [
                dict(story="L1", applicability="IN_SCOPE", upper_elevation_m="4"),
                dict(story="L2", applicability="IN_SCOPE", upper_elevation_m="8"),
            ],
        }
        plan = {
            "schema": "tbdy.next.floor-opening-plan.v1",
            "story": "L1",
            "inventory_complete": True,
            "model_export_sha256": sha256(deck).hexdigest(),
            "stories": [
                {"story": "L1", "inventory_complete": True, "outline": [ids[("L1", p)] for p in l1_outer], "openings": []},
                {"story": "L2", "inventory_complete": True, "outline": [ids[("L2", p)] for p in l2_outer],
                 "openings": [{"id": "O2", "points": [ids[("L2", p)] for p in o2]}]},
            ],
        }
        result, outlines = reviewed_floor_plan(src, scope, plan)
        proj = floor_projections(outlines, result)
        self.assertEqual((result["evaluated_stories"], result["expected_stories"], result["status"]),
                         (2, 2, "A2-I not observed"))
        self.assertEqual((proj["evaluated_stories"], proj["expected_stories"], proj["candidate_count"],
                          proj["measured_count"], proj["status"]),
                         (2, 2, 1, 1, "A3 observed"))
        self.assertEqual(len(_floor_opening_table(result)["rows"]), 2)
        self.assertEqual(len(_floor_projection_table(proj)["rows"]), 2)

        partial = {**plan, "stories": plan["stories"][:1]}
        p_res, p_out = reviewed_floor_plan(src, scope, partial)
        p_proj = floor_projections(p_out, p_res)
        self.assertEqual((p_res["evaluated_stories"], p_res["expected_stories"], p_res["status"]), (1, 2, "HOLD"))
        self.assertEqual(p_res["stories"][1]["status"], "HOLD")
        self.assertIn("No reviewed floor outline", p_res["stories"][1]["reason"])
        self.assertEqual((p_proj["evaluated_stories"], p_proj["expected_stories"], p_proj["stories"][1]["status"]),
                         (1, 2, "HOLD"))


class FloorProjectionTests(unittest.TestCase):
    @staticmethod
    def outline(xy):
        return [(str(i), (F(x), F(y))) for i, (x, y) in enumerate(xy)]

    def test_recipe_both_directions_and_strict_equality(self):
        for ax, ay, expected in [("4.10", "3.10", True), ("4.00", "3.10", False),
                                 ("4.10", "3.00", False), ("4.000000000000001", "3.10", True)]:
            with self.subTest(ax=ax, ay=ay):
                ring = self.outline([(0, 0), (20-F(ax), 0), (20-F(ax), ay), (20, ay), (20, 15), (0, 15)])
                result = floor_projections(ring, {})
                self.assertEqual((result["candidate_count"], result["measured_count"]), (1, 1))
                row, = result["rows"]
                self.assertEqual((row["corner"], row["x_end"], row["y_end"]), ("2", "3", "1"))
                self.assertEqual(F(row["ax_m"]), F(ax))
                self.assertEqual(F(row["ay_m"]), F(ay))
                self.assertEqual((row["exceeds_both"], result["status"] == "A3 observed"), (expected, expected))

    def test_separate_corners_do_not_share_maxima(self):
        ring = self.outline([(0, 2), (6, 2), (6, 0), (18, 0), (18, 8), (20, 8), (20, 15), (0, 15)])
        result = floor_projections(ring, {})
        self.assertEqual((result["status"], result["candidate_count"], result["measured_count"]),
                         ("A3 not observed", 2, 2))
        left, right = result["rows"]
        self.assertGreater(F(left["ratio_x"]), F(1, 5))
        self.assertGreater(F(right["ratio_y"]), F(1, 5))
        self.assertEqual(result["governing_corners"], ["1"])
        split = [*ring[:1], ("extra", (F(3), F(2))), *ring[1:]]
        for equivalent in [list(reversed(split)), split[3:] + split[:3]]:
            self.assertEqual(floor_projections(equivalent, {}), result)

    def test_all_four_arms_and_tied_governing_corners(self):
        ring = self.outline([(2,0), (4,0), (4,2), (6,2), (6,4), (4,4),
                             (4,6), (2,6), (2,4), (0,4), (0,2), (2,2)])
        result = floor_projections(ring, {})
        self.assertEqual(result["status"], "A3 observed")
        self.assertEqual((result["candidate_count"], result["measured_count"]), (4, 4))
        self.assertEqual(set(result["governing_corners"]), {"2", "5", "8", "11"})

    def test_neighbouring_recesses_keep_their_place_in_the_floor_population(self):
        ring = self.outline([(0,0), (10,0), (10,10), (7,10), (7,5), (3,5), (3,10), (0,10)])
        result = floor_projections(ring, {})
        self.assertEqual((result["status"], result["candidate_count"], result["measured_count"]), ("HOLD", 2, 0))
        self.assertTrue(all(row["exceeds_both"] is None for row in result["rows"]))
