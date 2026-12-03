"""A2-I area, native coverage, and strict one-third comparisons."""
from fractions import Fraction as F
import unittest

from tbdy_next.engineering.floor_openings import area_ratio, floor_opening_area, measure_floor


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
        result = floor_opening_area(src,scope,plan)
        self.assertEqual((result["gross_m2"],result["opening_m2"],result["exceeds_one_third"]), ("3","1",False))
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
