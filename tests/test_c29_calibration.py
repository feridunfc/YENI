"""S6 slice 4 (AUD-04): C29 reference identities + EDB seals centralized.

The original-building C29 stack is a frozen reference fixture (like kompakt_b),
not a generic profile. Its project identities and archive seals are declared
once in ``tbdy_next/c29_calibration.py``; the kernels read that declaration
instead of compiling literals inline. These tests pin the declaration, prove
the kernels consume it, and gate against re-introducing bare project literals.
The sealed G2/C29 byte-identity is enforced by test_bridge_g2 / test_c29_fail_closed
/ test_faz3_beams_coupling_g6 (their frozen digests must survive unchanged).
"""
from pathlib import Path
import unittest

from tbdy_next import c29_calibration as cal
from tbdy_next.engineering import c29_joint_detail, g2_contract

ROOT = Path(__file__).resolve().parents[1] / "src" / "tbdy_next"


class C29CalibrationDeclaration(unittest.TestCase):
    def test_reference_identities_are_pinned(self):
        self.assertEqual(cal.C29_STACK_IDS, ("225", "142", "64"))
        self.assertEqual(cal.C29_COLUMN_BAY, "C29")
        self.assertEqual(cal.C29_FOUNDATION_MEMBER, "225")
        self.assertEqual(cal.C29_MEMBER_STORIES,
                         (("225", "+0.00"), ("142", "+4.50"), ("64", "+9.00")))
        self.assertEqual(cal.C29_EXPECTED_FACE_JOINTS,
                         {"225": ["934", "40"], "142": ["40", "6"], "64": ["6", "25"]})
        self.assertEqual(cal.C29_MAT_BASE_JOINT_ID, "934")
        self.assertEqual(cal.C29_MAT_BASE_ELEVATION_M, -5.15)
        self.assertEqual(cal.C29_CALIBRATION_MEMBERS, ("142", "225"))
        self.assertEqual(cal.C29_JOINT_SPECS[0][:4], ("40", "+0.00", 0.0, "225"))
        self.assertEqual(cal.C29_JOINT_SPECS[2][:4], ("25", "+9.00", 9.0, "64"))
        self.assertTrue(cal.C29_JOINT_SPECS[2][8])  # roof joint
        self.assertEqual(cal.HOOP_Z_OFFSETS_MM[0], -322.0)
        self.assertEqual(cal.DETAILED_HOOP_Z_OFFSETS_MM[0], -320.0)
        self.assertEqual(cal.DETAILED_CROSSTIE_OFFSETS_MM, (-11.0, 11.0))

    def test_archive_seals_are_pinned(self):
        self.assertEqual(cal.C29_ORIGINAL_EDB_SHA256,
                         "0ce0e970988def9776f9d4804b8897f6e08d6ac3e4937aa72ebec941314cfb15")
        self.assertEqual(cal.C29_INDEPENDENT_MODEL_SHA256,
                         "685f5f45e7448c8c471a2c041c65c681447cc02175846bbf82ae172139a8c283")
        self.assertEqual(cal.C29_REFERENCE_DIGEST,
                         "9ad3e6faa6cc6facb3aa5a6cc757e9e35b1b0704375ba2b806cb3e340a2c8bb1")
        self.assertEqual(cal.C29_INDEPENDENT_RECEIPT_SHA256,
                         "3e5cd9361b889400502be143931eecb8fe56d1bef50e4c9be27aca8ad9280e3a")
        self.assertEqual(cal.C29_GRAVITY_ORDER_PAIR_DIGEST,
                         "c71ec940b1cb367a2aa799a556f5d1c9807de41e8474cf2f25044da2d3d5efeb")
        self.assertEqual(cal.C29_ORIGINAL_REFERENCE_RESULTS_SHA256,
                         "998c1098a8fdaab11a4789c30564dc8ab31dac949a59294377769b1d317d5565")
        self.assertEqual(set(cal.C29_CALIBRATION_EXPECTED), {"142", "225"})

    def test_kernels_consume_the_single_declaration_site(self):
        self.assertIs(c29_joint_detail._cal, cal)
        self.assertIs(g2_contract._c29_cal, cal)
        # Hoop constants stay importable from the kernel for existing consumers,
        # and are the very objects declared in the calibration module.
        self.assertIs(c29_joint_detail.HOOP_Z_OFFSETS_MM, cal.HOOP_Z_OFFSETS_MM)
        self.assertIs(c29_joint_detail.DETAILED_HOOP_Z_OFFSETS_MM, cal.DETAILED_HOOP_Z_OFFSETS_MM)
        self.assertIs(c29_joint_detail.DETAILED_CROSSTIE_OFFSETS_MM, cal.DETAILED_CROSSTIE_OFFSETS_MM)


class C29DriftGate(unittest.TestCase):
    def test_no_bare_c29_project_literals_in_kernels(self):
        c29_literals = ('"225"', '"142"', '"64"', '"934"', '"40"', '"6"', '"25"',
                        '"C29"', '"788"', '"789"', '"778"', '"791"',
                        '"541"', '"542"', '"533"', '"545"',
                        '"361"', '"362"', '"354"', '"364"')
        g2_literals = ('"142"', '"225"',
                       "685f5f45e7448c8c471a2c041c65c681447cc02175846bbf82ae172139a8c283",
                       "0ce0e970988def9776f9d4804b8897f6e08d6ac3e4937aa72ebec941314cfb15",
                       "9ad3e6faa6cc6facb3aa5a6cc757e9e35b1b0704375ba2b806cb3e340a2c8bb1",
                       "3e5cd9361b889400502be143931eecb8fe56d1bef50e4c9be27aca8ad9280e3a",
                       "c71ec940b1cb367a2aa799a556f5d1c9807de41e8474cf2f25044da2d3d5efeb",
                       "998c1098a8fdaab11a4789c30564dc8ab31dac949a59294377769b1d317d5565",
                       "97c070f420c0c76ec23e4b3c844da89953a94acd3a1178201941b65fd0d7311f",
                       "c0d01a5b8e0f6c2bf77ec1a3f90697e5fa0600365f8cc42d989b68af4782b7c3")
        offenders = []
        for name, literals in (("engineering/c29_joint_detail.py", c29_literals),
                               ("engineering/g2_contract.py", g2_literals)):
            text = (ROOT / name).read_text(encoding="utf-8")
            for literal in literals:
                if literal in text:
                    offenders.append(name + ":" + literal)
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()