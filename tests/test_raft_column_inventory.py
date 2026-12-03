import math
import unittest

from tbdy_next.engineering.raft_column_inventory import raft_column_inventory, ts500_interior_force
from tbdy_next.engineering.raft_joint_transfer import transfer_basis
from tbdy_next.engineering.raft_perimeter_geometry import boundary, critical_perimeter
from tbdy_next.raft_punching_report import _x_section


class RaftColumnInventoryTests(unittest.TestCase):
    def test_strength_equality_sign_and_independent_figure_83(self):
        n, mx, my = 1250., -70., 40.
        bx, by, d, up, fctd = 1.1, 1.4, .5, 5., 1.3
        result = ts500_interior_force(n, mx, my, bx, by, d, up, fctd, 1100.)
        dimension = math.sqrt(bx * by)
        expected = fctd * 1000 * up * d * n * dimension / (n * dimension + .6 * (abs(mx) + abs(my)))
        self.assertAlmostEqual(result["vpr_kn"], expected)
        self.assertAlmostEqual(result["ex_m"], .4 * 40 / 1250)
        self.assertAlmostEqual(result["ey_m"], .4 * 70 / 1250)
        self.assertEqual(result, ts500_interior_force(n, -mx, -my, bx, by, d, up, fctd, 1100.))
        concentric = ts500_interior_force(n, 0, 0, bx, by, d, up, fctd, 3250.)
        self.assertEqual(concentric["gamma"], 1.)
        self.assertTrue(concentric["within_limit"])
        self.assertFalse(ts500_interior_force(n, 0, 0, bx, by, d, up, fctd, 3250.001)["within_limit"])
        with self.assertRaises(ValueError):
            ts500_interior_force(float("nan"), mx, my, bx, by, d, up, fctd, 1100.)

    def test_shorter_free_edge_and_reduced_sections(self):
        args = (.8, .8, .83)
        interior, error = critical_perimeter(*args, [])
        self.assertIsNone(error)
        self.assertAlmostEqual(interior["up_m"], 6.52)
        edge, error = critical_perimeter(*args, [([-3,1.4],[3,1.4],"free")])
        self.assertIsNone(error)
        self.assertEqual(edge["open_sides"], [3])
        self.assertAlmostEqual(edge["up_m"], 6.06)
        self.assertAlmostEqual(edge["box"][3], 1.4)
        for segments in ([([.6,-3],[.6,3],"interface")], [([4.55,-1],[4.55,1],"opening")],
                         [([.7,-.1],[.7,.1],"free")]):
            self.assertIsNone(critical_perimeter(*args, segments)[0])
        self.assertIsNone(critical_perimeter(3.01,1,.5,[])[0])

    def test_interior_hole_boundary_and_rotated_section(self):
        points = {f"{x},{y}":(x,y,-2) for x in range(4) for y in range(4)}
        def square(x,y):
            return [f"{a},{b}" for a,b in ((x,y),(x+1,y),(x+1,y+1),(x,y+1))]
        cells = {(x,y):square(x,y) for x in range(3) for y in range(3) if (x,y)!=(1,1)}
        edges, rings, holes = boundary(cells,points)
        self.assertEqual((len(edges),len(rings),len(holes)), (16,2,4))
        self.assertEqual(_x_section([(0,-1),(1,0),(0,1),(-1,0)],.5),[-.5,.5])

    def test_an_unobserved_rotation_or_a_step_mismatch_cannot_supply_gamma(self):
        xyz = [0,0,-1]
        native = ({"pt":(1,xyz)}, {("pt","pt"):[["A"]*6]}, set())
        joint = {"cases":{"G":[0.,25.]}}
        actions = {name:[0.]*6 for name in ("joint","point_spring","restraint")}
        actions["spring_ends"]={"link":[0,0,-25,0,0,0]}
        observed = {"range":["pt","pt"],"cases":{"G":actions}}
        self.assertIsNone(transfer_basis("pt",xyz,observed,native,joint))
        native[2].add(14)
        self.assertIsNotNone(transfer_basis("pt",xyz,observed,native,joint))
        native[2].clear()
        del actions["restraint"]
        self.assertIsNotNone(transfer_basis("pt",xyz,observed,native,joint))
        packet = dict(schema="tbdy.next.raft-column-inventory.v1",step_number=0,
                      input_sha256="a",solved_sha256="b",case="strength",step_type="Single Value",axes="Global",units="kN_m")
        with self.assertRaisesRegex(ValueError, "same signed"):
            raft_column_inventory({},packet,{**packet,"case":"service"},{}, "a")
