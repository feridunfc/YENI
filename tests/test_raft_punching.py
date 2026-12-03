import math
import unittest

from tbdy_next.engineering.perimeter_pressure import enclosed_soil
from tbdy_next.engineering.raft_punching import corner_stresses, _interior_cells


class PerimeterPressureTest(unittest.TestCase):
    def test_linear_field_split_across_skew_triangle_and_quad_edges(self):
        def corners(xy):
            return [(x,y,40+2*x-3*y) for x,y in xy]
        cells = {"left": corners([(-3,-2),(0,-2),(.5,2),(-3,2)]),
                 "right1": corners([(0,-2),(1.5,-2),(.5,2)]),
                 "right2": corners([(1.5,-2),(1.5,2),(.5,2)])}
        pieces, (force, mx, my) = enclosed_soil(cells,1.,.75)
        self.assertEqual(len(pieces), 3)
        self.assertAlmostEqual(force,120)
        self.assertAlmostEqual(mx,-3*(2*1.5**3/12))
        self.assertAlmostEqual(my,-2*(1.5*2**3/12))
        with self.assertRaisesRegex(ValueError, "cover"):
            enclosed_soil({"left": cells["left"]}, 1.,.75)
        with self.assertRaisesRegex(ValueError, "cover"):
            enclosed_soil({**cells,"duplicate":cells["left"]},1.,.75)

    def test_tension_or_nearby_boundary_requires_a_different_perimeter(self):
        with self.assertRaisesRegex(ValueError, "tensile"):
            enclosed_soil({"one":[(-1,-1,-1),(1,-1,1),(1,1,1),(-1,1,1)]},.5,.5)
        rows = [(str(i),(x,y,0),1.,40.) for i,(x,y) in enumerate([(0,0),(1,0),(1,1),(0,1)])]
        with self.assertRaisesRegex(ValueError,"boundary|edge|opening"):
            _interior_cells({"cell":["0","1","2","3"]}, rows,"0",.2,.3)

    def test_sb302_print_and_reversed_moment(self):
        # TF is converted by the same scale for shear, bending and the printed concrete limit.
        k = 9.80665
        area, j, share, corners = corner_stresses(1.135,.535,96.2*k,-22.62*k,33.62*k)
        self.assertAlmostEqual(area,2.4289)
        self.assertAlmostEqual(j,.55046211,places=8)
        self.assertAlmostEqual(share,.6)
        values = [r["stress_mpa"]*1000/k for r in corners]
        self.assertAlmostEqual(max(values),62.8,places=2)
        self.assertAlmostEqual(min(values),16.41,places=2)
        self.assertEqual(corners[2]["stress_mpa"], max(r["stress_mpa"] for r in corners))
        rev = corner_stresses(1.135,.535,96.2*k,22.62*k,-33.62*k)[-1]
        self.assertAlmostEqual(rev[0]["stress_mpa"],corners[2]["stress_mpa"])
        uniform = corner_stresses(1.135,.535,96.2*k,0.,0.)[-1]
        self.assertTrue(all(math.isclose(r["stress_mpa"],96.2*k/area/1000) for r in uniform))
