"""V32 / CHK-153: TBDY 2018 §7.11.5 diaphragm transfer benchmark and inventory holds."""
import math
import unittest

from tbdy_next.diaphragm_linkage import (
    bar_group_area_mm2, evaluate_building_diaphragm_transfer,
    evaluate_diaphragm_transfer_cut,
)

FYD = 420.0 / 1.15
ASA = 4 * math.pi * 16.0 ** 2 / 4.0

BENCHMARK = dict(v_lower_kn=400, v_upper_kn=150, d_overstrength=3.0,
                 asa_each_mm2=ASA, asb_mm2=ASA, fyd_mpa=FYD, mu=1.0)


def table(rows):
    return {"status": "CAPTURED", "rows": rows, "row_count": len(rows)}


def building_source(with_packet=False):
    source = {"vs04_diaphragm_probe": {"diaphragm_tables": {
        "Diaphragm Definitions": table([dict(Name="D1", Rigidity="Rigid")]),
        "Area Assignments - Diaphragms": table([
            dict(UniqueName="71", Story="Level", Diaphragm="D1"),
            dict(UniqueName="72", Story="Level", Diaphragm="D1")]),
        "Joint Assignments - Diaphragms": table([
            dict(UniqueName="1", Story="Level", Diaphragm="D1")]),
    }}}
    if with_packet:
        source["diaphragm_transfer_inputs"] = {"interfaces": {"Level:D1": dict(
            interface_id="W6/428 base", direction="X", load_state_id="Duct_SeisX Max",
            **BENCHMARK)}}
    return source


class TransferCutTests(unittest.TestCase):
    def test_ge_chk_153_benchmark(self):
        self.assertAlmostEqual(bar_group_area_mm2(4, 16), 804.247719318987, places=9)
        row = evaluate_diaphragm_transfer_cut(**BENCHMARK)
        self.assertAlmostEqual(row["transfer_demand_kn"], 750.0, places=10)
        self.assertAlmostEqual(row["transfer_capacity_kn"], 881.1757620364555, places=9)
        self.assertAlmostEqual(row["utilization"], 0.8511355308578852, places=12)
        self.assertAlmostEqual(row["two_asa_resistance_kn"], 587.4505080243037, places=7)
        self.assertAlmostEqual(row["friction_asb_resistance_kn"], 293.72525401215186, places=7)
        self.assertTrue(row["satisfied"])

    def test_consumed_interface_bars_fail(self):
        row = evaluate_diaphragm_transfer_cut(**BENCHMARK, asb_consumed_by_flexure=True)
        self.assertAlmostEqual(row["transfer_capacity_kn"], 587.450508, places=6)
        self.assertEqual(row["effective_asb_mm2"], 0.0)
        self.assertGreater(row["utilization"], 1.0)
        self.assertFalse(row["satisfied"])

    def test_already_amplified_forces_are_not_scaled_again(self):
        row = evaluate_diaphragm_transfer_cut(**BENCHMARK, already_d_amplified=True)
        self.assertEqual(row["applied_d"], 1.0)
        self.assertAlmostEqual(row["transfer_demand_kn"], 250.0, places=10)

    def test_zero_steel_and_invalid_inputs(self):
        empty = evaluate_diaphragm_transfer_cut(**{**BENCHMARK, "asa_each_mm2": 0.0,
                                                   "asb_mm2": 0.0})
        self.assertEqual(empty["transfer_capacity_kn"], 0.0)
        self.assertTrue(math.isinf(empty["utilization"]))
        self.assertFalse(empty["satisfied"])
        with self.assertRaises(ValueError):
            evaluate_diaphragm_transfer_cut(**{**BENCHMARK, "d_overstrength": 0.0})
        with self.assertRaises(ValueError):
            evaluate_diaphragm_transfer_cut(**{**BENCHMARK, "asb_mm2": -1.0})
        with self.assertRaises(ValueError):
            bar_group_area_mm2(-1, 16)


class BuildingTransferInventoryTests(unittest.TestCase):
    def test_missing_packet_stays_missing_input(self):
        data = evaluate_building_diaphragm_transfer(building_source())
        self.assertEqual(data["expected"], 1)
        self.assertEqual(data["evaluated"], 0)
        row, = data["rows"]
        self.assertEqual((row["story"], row["diaphragm"]), ("Level", "D1"))
        self.assertEqual((row["area_count"], row["joint_count"]), (2, 1))
        self.assertEqual(row["status"], "Missing input")
        self.assertIn("F11/F22/F12", row["reason"])
        self.assertIsNone(row["transfer_demand_kn"])

    def test_packet_row_binds_interface_identity(self):
        data = evaluate_building_diaphragm_transfer(building_source(with_packet=True))
        self.assertEqual(data["evaluated"], 1)
        row, = data["rows"]
        self.assertEqual(row["status"], "Within capacity")
        self.assertEqual(row["interface_id"], "W6/428 base")
        self.assertEqual(row["load_state_id"], "Duct_SeisX Max")
        self.assertAlmostEqual(row["transfer_demand_kn"], 750.0, places=10)

    def test_missing_diaphragm_tables(self):
        data = evaluate_building_diaphragm_transfer({})
        self.assertIsNone(data["expected"])
        self.assertEqual(data["rows"], [])
        self.assertIn("Diaphragm Definitions", data["missing_input"])


if __name__ == "__main__":
    unittest.main()