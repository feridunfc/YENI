"""Faz 3.3 tests: bit-exact section_capacity optimizations, caching & single G2 replay digest."""
from __future__ import annotations

import math
import unittest

from tbdy_next.column_engine.section_capacity import (
    Material,
    Section,
    k1_factor,
    perimeter,
    solver,
)
from tbdy_next.engineering import g2_contract
from tbdy_next.engineering.design_scenario import _digest
from tbdy_next.engineering.g2_contract import (
    FRAME_REPLAY_SHA256,
    _reference,
    frame_implementation_sha256,
)


class SectionCapacityPerformanceTests(unittest.TestCase):
    def test_material_k1_cached_and_preserves_hash_equality(self):
        for fck in (16.0, 20.0, 25.0, 28.0, 30.0, 35.0, 40.0, 45.0, 50.0):
            m1 = Material(fck=fck, fcd=fck / 1.5, fyd=420.0 / 1.15)
            m2 = Material(fck=fck, fcd=fck / 1.5, fyd=420.0 / 1.15)
            self.assertEqual(m1.k1, k1_factor(fck))
            self.assertEqual(m1, m2)
            self.assertEqual(hash(m1), hash(m2))

    def test_solver_cache_maxsize_and_axial_slice_cache_bit_exact(self):
        self.assertEqual(solver.cache_info().maxsize, 256)
        mat = Material(fck=35.0, fcd=35.0 / 1.5, fyd=420.0 / 1.15)
        bars, _, _ = perimeter(600.0, 600.0, 40.0, 10.0, 20.0, n2=4, n3=4)
        sec = Section(600.0, 600.0, bars, mat)
        rs = solver(sec)
        rs._axial_slices.clear()

        n_load = 1_250_000.0
        m2, m3 = 180_000_000.0, 120_000_000.0
        # First call populates cache; opposite corners must produce bit-identical dicts.
        r1 = rs.assess(n_load, m2, m3)
        r2 = rs.assess(n_load, -m2, m3)
        r3 = rs.assess(n_load, m2, -m3)
        r4 = rs.assess(n_load, -m2, -m3)
        for r in (r2, r3, r4):
            self.assertEqual(r["status"], r1["status"])
            self.assertEqual(r["utilization"], r1["utilization"])
            self.assertEqual(r["radial_capacity_kNm"], r1["radial_capacity_kNm"])
            self.assertEqual(
                r["refinement"]["max_axial_residual_n"],
                r1["refinement"]["max_axial_residual_n"],
            )
            self.assertEqual(
                r["refinement"]["direction_root"]["capacity_nmm"],
                r1["refinement"]["direction_root"]["capacity_nmm"],
            )
        # Verify bounded eviction at >128 distinct axial loads.
        for i in range(135):
            res = rs.assess(500_000.0 + i * 1_000.0, 100_000_000.0, 50_000_000.0)
            self.assertTrue(math.isfinite(res["radial_capacity_kNm"]))
        self.assertLessEqual(len(rs._axial_slices), 128)

    def test_single_replay_digest_matches_current_fingerprint(self):
        doc, _ = _reference("g2_frame_examples.json")
        replay = {**doc, "implementation_sha256": frame_implementation_sha256()}
        self.assertEqual(_digest(replay), FRAME_REPLAY_SHA256)
        names = [name for name in vars(g2_contract) if name.endswith("FRAME_REPLAY_SHA256")]
        self.assertEqual(names, ["FRAME_REPLAY_SHA256"])


if __name__ == "__main__":
    unittest.main()
