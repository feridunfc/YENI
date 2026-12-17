"""TBDY equivalent-load example and signed same-generation ETABS comparison."""
from copy import deepcopy
from decimal import Decimal as D
import unittest

from tbdy_next.engineering.equivalent_storey_forces import (
    _compare, _gravity_deck, _native_tables, _storeys, evaluate_modal_base_shear_scaling,
)
from tbdy_next.etabs_source_gateway_windows import seal
from tbdy_next.normative_basis import eq_4_19_equivalent_base_shear_kn, equivalent_storey_loads

LEVELS = [("Lower", "1449.14", "5"), ("Roof", "1519.64", "10")]


def table(key, field, rows):
    return {"table_key": key, "status": "CAPTURED", "row_count": len(rows), "rows": rows,
            "field_metadata": {"status": "OK", "units_by_field": {field: "kN"}}}


def signed_tables():
    case = {"OutputCase": "Static X", "CaseType": "LinStatic"}
    base = [{**case, "FX": "-90.1300"}]
    cut = [{**case, "Location": "Bottom", "Story": story, "VX": force}
           for story, force in (("Lower", "-90.1300"), ("Roof", "-61.4669"))]
    return {"Base Reactions": table("Base Reactions", "FX", base),
            "Story Forces": table("Story Forces", "VX", cut)}


class EquivalentStoreyLoads(unittest.TestCase):
    def test_recipe_and_minimum_shear(self):
        rows = equivalent_storey_loads(LEVELS, "90.13")
        self.assertEqual([round(D(r["fi_kn"]), 4) for r in rows], [D("28.6631"), D("61.4669")])
        self.assertEqual(D(rows[1]["roof_extra_kn"]), D("1.35195"))
        floor = eq_4_19_equivalent_base_shear_kn(seismic_mass_kg=D("2968.78") * 1000 / D("9.80665"),
                    reduced_spectral_acceleration_m_s2=D(".02") * D("9.80665"), importance_factor=1, sds_dd2=".6592")
        self.assertEqual(round(D(floor["equivalent_base_shear_kn"]), 8), D("78.28079104"))
        self.assertEqual(round(sum(D(r["fi_kn"]) for r in equivalent_storey_loads(LEVELS, floor["equivalent_base_shear_kn"])), 8),
                         D("78.28079104"))
        with self.assertRaises(ValueError):
            equivalent_storey_loads(LEVELS[::-1], "90.13")

    def test_nominal_top_can_change_only_the_roof_rule(self):
        physical = equivalent_storey_loads(LEVELS, "100")
        nominal = equivalent_storey_loads(LEVELS, "100", roof_storey_count=3)
        self.assertEqual(D(physical[-1]["roof_extra_kn"]), D("1.50"))
        self.assertEqual(D(nominal[-1]["roof_extra_kn"]), D("2.25"))
        self.assertEqual([r["wihi_share"] for r in physical], [r["wihi_share"] for r in nominal])
        self.assertEqual(sum(D(r["fi_kn"]) for r in nominal), 100)

    def test_same_side_static_cuts_and_free_roof(self):
        rows = equivalent_storey_loads(LEVELS, "90.13")
        reaction = _compare("Static X", "X", rows, signed_tables(), ["Empty"])
        self.assertEqual([D(r["etabs_fi_kn"]) for r in rows], [D("28.6631"), D("61.4669")])
        self.assertEqual(sum(D(r["etabs_fi_kn"]) for r in rows) + reaction, 0)
        self.assertTrue(all(r["agrees_at_printed_precision"] for r in rows))
        t = signed_tables()
        story = t["Story Forces"]
        story["rows"].append({**story["rows"][1], "Story": "Empty", "VX": "-1.0000"})
        story["row_count"] += 1
        _compare("Static X", "X", rows, t, ["Empty"])
        self.assertEqual(D(rows[1]["etabs_fi_kn"]), D("60.4669"))
        self.assertFalse(rows[1]["agrees_at_printed_precision"])

    def test_one_missing_duplicate_wrong_step_cut_or_unit_keeps_expected_rows(self):
        for problem in ("missing", "duplicate", "envelope", "wrong cut", "wrong units"):
            with self.subTest(problem=problem):
                t = signed_tables()
                story = t["Story Forces"]
                if problem == "missing":
                    story["rows"].pop()
                elif problem == "duplicate":
                    story["rows"].append(dict(story["rows"][-1]))
                elif problem == "envelope":
                    story["rows"][-1]["StepType"] = "Max"
                elif problem == "wrong cut":
                    story["rows"][-1]["Location"] = "Top"
                else:
                    story["field_metadata"]["units_by_field"]["VX"] = "N"
                story["row_count"] = len(story["rows"])
                rows = equivalent_storey_loads(LEVELS, "90.13")
                self.assertEqual(_compare("Static X", "X", rows, t, []), D("-90.1300"))
                self.assertEqual([r["difference_kn"] for r in rows], [None, None])

    def test_wrong_solution_and_modified_gravity_cannot_supply_observations(self):
        cases = {"A", "B"}
        identity = dict(edb_sha256="1"*64, export_sha256="2"*64, solver_log_sha256="3"*64)
        receipt = seal({"model_locked": True, "selection_restored": True, "model_units_code": 6,
                        "case_selection_during": ["A","B"], "table_reads": signed_tables()})
        packet = seal({"capture": receipt, "generation": identity, "combinations_restored": True,
                       "solved_cases": dict.fromkeys(cases, 4)})
        self.assertIsNone(_native_tables(packet, identity, cases)[1])
        self.assertEqual(_native_tables(packet, {**identity, "edb_sha256": "4"*64}, cases)[0], {})
        changed = deepcopy(packet)
        changed["generation"]["edb_sha256"] = "5"*64
        with self.assertRaises(ValueError):
            _native_tables(changed, identity, cases)
        old = 'SEISMIC "P" "TSC-2018" DIR "X" PERIODTYPE "USER" USERT .55\nLOADPAT "Q" TYPE "Live"'
        self.assertEqual(_gravity_deck(old, {"P"}), _gravity_deck(old.replace(".55", ".47"), {"P"}))
        self.assertNotEqual(_gravity_deck(old, {"P"}), _gravity_deck(old.replace("Live", "Dead"), {"P"}))

    def test_superset_single_session_capture_and_mass_summary_basis(self):
        cases = {"LC_EQX", "LC_EQY"}
        identity = dict(edb_sha256="1"*64, export_sha256="2"*64, solver_log_sha256="3"*64)
        receipt = seal({"model_locked": True, "selection_restored": True, "model_units_code": 6,
                        "case_selection_during": ["LC_EQX", "LC_EQY", "RSX", "RSY"], "table_reads": signed_tables()})
        packet = seal({"capture": receipt, "generation": identity, "combinations_restored": True,
                       "solved_cases": {"LC_EQX": 4, "LC_EQY": 4, "RSX": 4, "RSY": 4}})
        self.assertIsNone(_native_tables(packet, identity, cases)[1])
        unsolved = seal({"capture": receipt, "generation": identity, "combinations_restored": True,
                         "solved_cases": {"LC_EQX": 4, "LC_EQY": 1, "RSX": 4, "RSY": 4}})
        self.assertEqual(_native_tables(unsolved, identity, cases)[0], {})
        scope = {"status": "PHYSICAL_SOURCE_CENSUS_COMPLETE", "source_inventory_complete": True,
                 "scope_sha256": "a"*64,
                 "stories": [{"story": "S1", "applicability": "IN_SCOPE", "lower_elevation_m": "0", "upper_elevation_m": "3", "height_m": "3"},
                             {"story": "S2", "applicability": "IN_SCOPE", "lower_elevation_m": "3", "upper_elevation_m": "6", "height_m": "3"}]}
        weights = {"weight_source_basis": "ETABS_MASS_SUMMARY_BY_STORY", "source_sha256": "b"*64,
                   "execution_status": "SOURCE_NUMERICAL_ONLY",
                   "physical_story_source_scope": {"point_story_span_counts": [
                       {"story": "S1", "lower_elevation_m": "0.00", "upper_elevation_m": "3.00"},
                       {"story": "S2", "lower_elevation_m": "3.00", "upper_elevation_m": "6.00"}]},
                   "results": [{"story": "S1", "direction": "X", "individual_seismic_weight_kn_candidate": "1000"},
                               {"story": "S1", "direction": "Y", "individual_seismic_weight_kn_candidate": "1000"},
                               {"story": "S2", "direction": "X", "individual_seismic_weight_kn_candidate": "800"},
                               {"story": "S2", "direction": "Y", "individual_seismic_weight_kn_candidate": "800"}]}
        levels, base, empty = _storeys(scope, weights)
        self.assertEqual(base, D("0"))
        self.assertEqual(empty, [])
        self.assertEqual(levels, [("S1", D("1000"), D("3")), ("S2", D("800"), D("6"))])

    def test_modal_base_shear_scaling_fail_closed_and_within_limit(self):
        identity = dict(edb_sha256="1"*64, export_sha256="2"*64, solver_log_sha256="3"*64)
        forces = {
            "generation": identity,
            "directions": [
                {"axis": "X", "case": "LC_EQX", "equivalent_base_shear_kn": "1000"},
                {"axis": "Y", "case": "LC_EQY", "equivalent_base_shear_kn": "1000"},
            ],
        }
        evidence = {
            "seismic_project_profile": {
                "assignments": [
                    {"axis": "X", "case": "RSX", "horizontal_tsc": True},
                    {"axis": "Y", "case": "RSY", "horizontal_tsc": True},
                ]
            }
        }

        def make_packet(fx, fy, gen=None):
            base_rows = [
                {"OutputCase": "RSX", "CaseType": "LinRespSpec", "FX": fx, "FY": "0"},
                {"OutputCase": "RSY", "CaseType": "LinRespSpec", "FX": "0", "FY": fy},
            ]
            tables = {
                "Base Reactions": {
                    "table_key": "Base Reactions",
                    "status": "CAPTURED",
                    "row_count": 2,
                    "rows": base_rows,
                    "field_metadata": {"status": "OK", "units_by_field": {"FX": "kN", "FY": "kN"}},
                },
                "Load Case Definitions - Response Spectrum": {
                    "status": "CAPTURED",
                    "rows": [
                        {"Name": "RSX", "TransAccSF": "10"},
                        {"Name": "RSY", "TransAccSF": "10"},
                    ],
                },
            }
            receipt = seal({
                "model_locked": True, "selection_restored": True, "model_units_code": 6,
                "case_selection_during": ["RSX", "RSY", "LC_EQX", "LC_EQY"], "table_reads": tables,
            })
            return seal({
                "capture": receipt, "generation": gen or identity, "combinations_restored": True,
                "solved_cases": {"RSX": 4, "RSY": 4, "LC_EQX": 4, "LC_EQY": 4},
            })

        r1 = evaluate_modal_base_shear_scaling({}, evidence, {}, forces, packet=make_packet("750", "950"))
        self.assertEqual(r1["status"], "SCALING_REQUIRED")
        self.assertEqual(r1["evaluated_directions"], 2)
        self.assertEqual(r1["governing_gamma_e"], "0.90")
        dx, dy = r1["directions"]
        self.assertTrue(dx["scaling_required"])
        self.assertEqual(D(dx["required_scale_factor"]), D("1.2"))
        self.assertEqual(D(dx["recommended_trans_acc_sf"]), D("12"))
        self.assertFalse(dy["scaling_required"])
        self.assertEqual(D(dy["required_scale_factor"]), D("1"))

        r2 = evaluate_modal_base_shear_scaling({}, evidence, {}, forces, packet=make_packet("950", "950"))
        self.assertEqual(r2["status"], "WITHIN_LIMIT")
        self.assertFalse(r2["any_scaling_required"])

        r3 = evaluate_modal_base_shear_scaling(
            {}, evidence, {}, forces, packet=make_packet("750", "950", gen={**identity, "edb_sha256": "9"*64}),
        )
        self.assertIsNone(r3)
