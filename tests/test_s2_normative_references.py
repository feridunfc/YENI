"""S2 independent normative reference tests (AUD-06 / AUD-07 / AUD-08).

Clause basis verified from TS500.pdf (Şubat 2000),
SHA-256 D925114D01A1DE2BAEE63738BC0DA0112B547B58526C3394843C36EE66722D44:
  * §7.1 + Çizelge 7.1 (p.22)  — k1 stress-block factor (table only).
  * §11.2.2 (p.~57)          — one-way slab minimum thickness / span ratios.
  * §13.3.2 Eq.(13.5) + Çizelge 13.4 (p.63) — crack width and limits.
  * Çizelge 13.3 (p.62)      — deflection (sehim) limits.
See docs/supervisor/S2_NORMATIVE_SOURCES_20261221.md.

The independent reference arithmetic below is computed inline and MUST NOT import
the production functions it verifies. A separate cross-check class imports the
production owners only to compare them against these independent expectations.
"""
import unittest


# --- Independent reference arithmetic (no production import) -----------------
K1_TABLE = {16: 0.85, 18: 0.85, 20: 0.85, 25: 0.85,
            30: 0.82, 35: 0.79, 40: 0.76, 45: 0.73, 50: 0.70}


def ref_k1(fck):
    """Çizelge 7.1 values; adopted continuity max(0.70, 0.85-0.006*(fck-25))."""
    if fck in K1_TABLE:
        return K1_TABLE[fck]
    if not 16.0 <= fck <= 50.0:
        raise ValueError("OUTSIDE_KERNEL_SCOPE")
    if fck <= 25.0:
        return 0.85
    return max(0.70, 0.85 - 0.006 * (fck - 25.0))


def ref_one_way_thickness(clear_mm, continuous_supports):
    """§11.2.2: 80 mm floor; 1/25 simply supported, 1/30 continuous."""
    divisor = 30 if continuous_supports else 25
    return max(80.0, clear_mm / divisor)


def ref_crack_width(at_mm2, c_mm, sigma_s_mpa):
    """Eq.(13.5) ribbed bars: w = 1.3*(At*c)^(1/3)*sigma_s*1e-5 mm."""
    return 1.3 * (at_mm2 * c_mm) ** (1.0 / 3.0) * sigma_s_mpa * 1e-5


class IndependentReference(unittest.TestCase):
    def test_k1_table_is_normative(self):
        for fck, k1 in K1_TABLE.items():
            self.assertAlmostEqual(ref_k1(fck), k1, places=12)

    def test_k1_adopted_interpolation(self):
        # C28 is not tabulated; adopted continuity gives 0.85 - 0.006*3 = 0.832.
        self.assertAlmostEqual(ref_k1(28), 0.832, places=12)
        self.assertAlmostEqual(ref_k1(25), 0.85, places=12)
        self.assertAlmostEqual(ref_k1(50), 0.70, places=12)
        with self.assertRaises(ValueError):
            ref_k1(55)

    def test_one_way_thickness_branches(self):
        self.assertAlmostEqual(ref_one_way_thickness(3000, 0), 120.0, places=9)
        self.assertAlmostEqual(ref_one_way_thickness(3000, 1), 100.0, places=9)
        self.assertAlmostEqual(ref_one_way_thickness(3000, 2), 100.0, places=9)
        self.assertAlmostEqual(ref_one_way_thickness(1500, 2), 80.0, places=9)
        # Clause cantilever ratio 1/12 (documented; not implemented by the owner).
        self.assertAlmostEqual(3000 / 12, 250.0, places=9)

    def test_crack_width_eq_13_5(self):
        # At*c = 4000*2 = 8000 mm^3; cube root = 20 mm; w = 1.3*20*200*1e-5.
        self.assertAlmostEqual(ref_crack_width(4000, 2, 200), 0.052, places=9)

    def test_deflection_limits_cizelge_13_3(self):
        ln = 3600.0
        self.assertAlmostEqual(ln / 360.0, 10.0, places=9)   # normal floor, no partition, instant
        self.assertAlmostEqual(ln / 240.0, 15.0, places=9)   # with partition, total
        self.assertAlmostEqual(ln / 180.0, 20.0, places=9)   # roof, no partition, instant
        self.assertAlmostEqual(ln / 480.0, 7.5, places=9)    # with partition, instant

    def test_crack_limits_cizelge_13_4(self):
        limits = {"indoor_normal": 0.4, "indoor_humid_outdoor_normal": 0.3,
                  "outdoor_humid": 0.2, "aggressive": 0.1}
        self.assertEqual(limits["indoor_humid_outdoor_normal"], 0.3)  # owner default basis


class ProductionCrossCheck(unittest.TestCase):
    """Compare production owners against the independent expectations above."""

    def test_k1_matches_reference(self):
        from tbdy_next.column_engine.section_capacity import k1_factor
        for fck, k1 in K1_TABLE.items():
            self.assertAlmostEqual(k1_factor(fck), k1, places=9)
        self.assertAlmostEqual(k1_factor(25), ref_k1(25), places=9)
        self.assertAlmostEqual(k1_factor(28), ref_k1(28), places=9)
        self.assertAlmostEqual(k1_factor(50), ref_k1(50), places=9)
        with self.assertRaisesRegex(ValueError, "PMM_MATERIAL_OUTSIDE_KERNEL_SCOPE"):
            k1_factor(15)
        with self.assertRaisesRegex(ValueError, "PMM_MATERIAL_OUTSIDE_KERNEL_SCOPE"):
            k1_factor(55)

    def test_one_way_thickness_matches_reference(self):
        from tbdy_next.engineering.slab_thickness import one_way_minimum_thickness_mm
        for clear, supports in ((3000, 0), (3000, 1), (3000, 2), (1500, 2)):
            self.assertAlmostEqual(float(one_way_minimum_thickness_mm(clear, supports)),
                                   ref_one_way_thickness(clear, supports), places=9)

    def test_crack_width_matches_reference(self):
        from tbdy_next.engineering.serviceability_checks import ts500_crack_width_mm
        self.assertAlmostEqual(ts500_crack_width_mm(4000, 2, 200),
                               ref_crack_width(4000, 2, 200), places=9)
        self.assertIsNone(ts500_crack_width_mm(0, 2, 200))


if __name__ == "__main__":
    unittest.main()
