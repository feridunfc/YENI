"""Regression tests for matched physical cuts on nonmatching shell edges."""
import unittest

from tbdy_next.column_engine.section_capacity import Material
from tbdy_next.engineering.wall_opening_anchorage import _control_rows, _edge_segments, _lower, _require_mat_top, _strip, _trace


def wall(side, heights, variation=None):
    nodes = [side + str(i) for i in range(len(heights))]
    coords = {node: ((4., 5., z), None) for node, z in zip(nodes, heights)}
    fields = []
    for i in range(len(nodes)-1):
        for j in (i, i+1):
            axial = 10 + 2*heights[j] + (variation or {}).get(i, 0.)
            fields.append((f"shell{i}", nodes[j], [(axial, axial), (9, 9), (2, 2)],
                           [(3, 3), (2, 2), (4, 4), (5, 5), (6, 6)]))
    panel = {"width_direction": (1., 0.), "native_support_edges": {side: {"nodes": nodes}}}
    return panel, coords, {"S": fields}


class TestOpeningAnchorage(unittest.TestCase):
    def test_nonmatching_edges_recover_signed_forces_and_moment_at_same_point(self):
        resultants = []
        for side, heights in (("J", [0., 1., 2.]), ("I", [0., .35, 1.6, 2.])):
            panel, points, fields = wall(side, heights)
            xy, segments = _edge_segments(panel, side, ["S"], fields, points)
            resultants.append(_strip(segments["S"], 0., 2., (*xy, 1.))["global_kn_knm"])
        # Integrate (10 + 2z, -5, 2) from 0 to 2 and transport to z=1.
        expected = [24., -10., 4., 8., 4/3, -6.]
        for own, opposite, value in zip(*resultants, expected, strict=True):
            self.assertAlmostEqual(own, value)
            self.assertAlmostEqual(opposite, -value)

    def test_below_and_above_retain_their_own_element_and_outside_is_absent(self):
        panel, points, fields = wall("J", [0., 1., 2.], {1: 7.})
        _, by_case = _edge_segments(panel, "J", ["S"], fields, points)
        below, above = (_trace(by_case["S"], 1., side) for side in (True, False))
        self.assertEqual((below["element"], above["element"]), ("shell0", "shell1"))
        self.assertEqual((below["outward_density"][0], above["outward_density"][0]), (12., 19.))
        self.assertIsNone(_trace(by_case["S"], -.1, False))
        with self.assertRaisesRegex(ValueError, "OPENING_CUT_COVERAGE"):
            _strip(by_case["S"], -.1, 1., (4.,5.,0.))

    def test_free_edge_node_preserves_null_and_clips_its_tributary_at_soffit(self):
        own, points, fields = wall("I", [-2., -1., 0.])
        _, right = _edge_segments(own, "I", ["S"], fields, points)
        peer, coords, fields = wall("J", [-.8, 0.])
        xy, left = _edge_segments(peer, "J", ["S"], fields, coords)
        node = own["native_support_edges"]["I"]["nodes"][1]
        edge = own["native_support_edges"]["I"]
        edge.update(checked_static_interior=1,native_joint_controls=[
            {"interior":True,"point":node,"combination":"S","balanced":False,"opposite_corner_count":0,
             "wall_kn_knm":[3.]*6,"adjacent_walls_kn_knm":None,
             "all_incident_residual_kn_knm":[3.]*6,"limits_kn_knm":[.02]*6}])
        row, = _control_rows(own,"I",points,{"left":left,"right":right},["S"],xy,[-.8,0.])
        self.assertIsNone(row["above"]["left"])
        self.assertIsNone(row["opposite_native_kn_knm"])
        self.assertEqual(row["tributary_m"],[-1.5,-.5])
        self.assertEqual(row["overlap_strip"]["bounds_m"],[-.8,-.5])
        self.assertTrue(all(abs(x)<1e-12 for x in row["overlap_strip"]["jump_kn_knm"]))
        self.assertFalse(row["native_balanced"])

    def test_incomplete_or_ambiguous_source_cannot_supply_an_edge(self):
        panel, points, fields = wall("J", [0., 1., 2.])
        fields["S"].pop()
        with self.assertRaisesRegex(ValueError, "OPENING_EDGE_POPULATION"):
            _edge_segments(panel,"J",["S"],fields,points)
        fields["S"].append(fields["S"][0])
        with self.assertRaisesRegex(ValueError,"OPENING_SIGNED_CORNER_REQUIRED"):
            _edge_segments(panel,"J",["S"],fields,points)

    def test_return_selects_tangent_on_real_vertical_and_keeps_unmatched_shoulder(self):
        panel = {"member":"full", "bottom_m":-5., "thickness_m":.4, "clear_length_m":3.}
        horizontal = {"diameter_mm":12,"curtain_inset_mm":12.,"cover_mm":40.,
                      "pitch_mm":50.,"layers":99,"first_station_mm":90.}
        vertical = {"diameter_mm":16,"pitch_mm":100.,"stations_per_face":30,"offset_mm":144.}
        upper = {"levels_m":[(-4910+50*i)/1000 for i in range(70,99)],
                 "band_m":[-1.5,0.],"dowelling":{"face_axes_mm":[-60.,60.],"bar_mm":25}}
        material = Material(35,35/1.5,500/1.15,200000)
        proposal = _lower(panel,{"horizontal":horizontal,"vertical":vertical},upper,material,20)
        self.assertEqual(proposal["tangent_inside_face_mm"],250.)
        self.assertEqual(proposal["outside_nose_cover_mm"],114.)
        self.assertEqual(proposal["transverse_link_crossing_stations_mm"],[150.])
        self.assertEqual(proposal["shoulder_levels_m"],[-1.46])
        self.assertEqual(proposal["soffit_clear_if_crossed_mm"],[34.])
        self.assertEqual(proposal["straight_leg_each_from_tangent_mm"],635.)
        with self.assertRaisesRegex(ValueError,"OPENING_RETURN_OR_TRIM_CLEARANCE"):
            _lower(dict(panel,clear_length_m=.8),{"horizontal":horizontal,"vertical":vertical},upper,material,20)

    def test_mat_top_requires_a_complete_offset_schema_and_correct_native_corners(self):
        name = "Area Assignments - Insertion Point"
        basic = ["UniqueName", "CardinalPt", "Transform"]
        offsets = ["Offset1", "Offset2", "Offset3"]
        detail = ["CoordSys", "PointLabel", "PointName", "PointNumber", *offsets]
        data = {"status": "CAPTURED", "api_signature": "seven_list", "fields": basic, "row_count": 1,
                "rows": [{"UniqueName": "M", "CardinalPt": "Top", "Transform": "No"}],
                "field_metadata": {"status": "OK", "table_version": 2, "field_keys": basic+detail,
                                   "units_by_field": dict.fromkeys(offsets, "m")}}
        nodes = ["a", "b", "c", "d"]
        _require_mat_top({name: data}, "M", nodes)
        with self.assertRaisesRegex(ValueError, "Incomplete insertion offset"):
            _require_mat_top({name: {**data, "fields": basic+["Offset1"]}}, "M", nodes)
        rows = [dict(data["rows"][0], CoordSys="Global", PointLabel=n, PointName=n, PointNumber=str(i),
                     **dict.fromkeys(offsets, "0.000")) for i, n in enumerate(nodes, 1)]
        explicit = {**data, "fields": basic+detail, "row_count": len(nodes), "rows": list(reversed(rows))}
        _require_mat_top({name: explicit}, "M", nodes)
        with self.assertRaisesRegex(ValueError, "OFFSET_CORNERS_UNVERIFIED"):
            _require_mat_top({name: {**explicit, "rows": rows[:-1], "row_count": 3}}, "M", nodes)
        rows[1]["Offset3"] = ".020"
        with self.assertRaisesRegex(ValueError, "TOP_FACE_UNVERIFIED"):
            _require_mat_top({name: explicit}, "M", nodes)
