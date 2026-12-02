"""The static pattern's period and the directional comparison have independent owners."""
from base64 import b64encode
from decimal import Decimal
from hashlib import sha256
import unittest

from tbdy_next.engineering.equivalent_period import equivalent_periods, period_limit
from tbdy_next.reporting import _equivalent_period_table


class EquivalentPeriodTests(unittest.TestCase):
    def project(self, *, x_setting="USER", repeated=False, solved=True, height_origin="PROJECT_INPUT",
                system="RC_FRAME_ONLY", height="10", north_period="0.70"):
        deck = ['SEISMIC "east" "TSC-2018" DIR "X" PERIODTYPE "%s" USERT 0.90' % x_setting,
                f'SEISMIC "north" "TSC-2018" DIR "Y" PERIODTYPE "USER" USERT {north_period}',
                'LOADCASE "static e" LOADPAT "east" SF 1', 'LOADCASE "static n" LOADPAT "north" SF 1']
        if repeated:
            deck.append(deck[0])
        raw = "\n".join(deck).encode()
        self.source = {"analysis_archive": {"model_export_base64": b64encode(raw).decode(),
                       "observed_edb_sha256": "a" * 64, "source_data_sha256": "b" * 64},
                       "table": {"rows": [{"Case": "modes", "Mode": "1", "Period": "1.24879", "UX": ".9", "UY": ".01"},
                                          {"Case": "modes", "Mode": "2", "Period": ".70", "UX": ".01", "UY": ".9"}]}}
        self.profile = {"fields": {"HN": {"value": height, "origin": height_origin}},
                        "assignments": [{"axis": axis, "case": "rsp " + axis, "horizontal_tsc": True} for axis in "XY"]}
        names = ["static e", "static n"]
        self.rec = {"archived_analysis_order": {"model_export_sha256": sha256(raw).hexdigest(),
                    "observed_edb_sha256": "a" * 64, "solved_case_guids": dict.fromkeys(names if solved else names[1:]),
                    "configured_static_initial_conditions": dict.fromkeys(names),
                    "spectrum_modal_parents": {"rsp X": "modes", "rsp Y": "modes"}, "modal_mode_counts": {"modes": 2}},
                    "calculation_basis": {"case_roles": dict.fromkeys(names, "STATIC_SEISMIC"),
                    "source_data_sha256": "b" * 64, "model_profile": {"structural_system": system}}}
        return equivalent_periods(self.source, self.profile, self.rec)

    def test_recipe_cap_and_actual_override(self):
        result = self.project()
        x, y = result["rows"]
        self.assertAlmostEqual(float(result["cap_s"]), 0.7872778552664886)
        self.assertEqual((x["modal_s"], x["comparison_s"], x["used_s"], x["cap_position"]),
                         ("1.24879", result["cap_s"], "0.90", "Above cap"))
        self.assertEqual((y["comparison_s"], y["used_s"], y["cap_position"]), ("0.70", "0.70", "Below cap"))
        self.assertEqual(_equivalent_period_table(result)["rows"][0][1:4], ["modes", "1", "1.24879"])
        note = "Use the active model's first-mode period for this User Defined input."
        annotated = _equivalent_period_table(result, {"model_note": note})
        self.assertIn(note, annotated["note"])
        self.assertEqual(annotated["rows"], _equivalent_period_table(result)["rows"])

    def test_new_static_readback_is_bound_to_the_compared_export_and_exact_case(self):
        result = self.project()
        reading = {"prior_export_sha256": result["model_export_sha256"], "rows": [
            {"direction": "X", "case": "static e", "pattern": "east", "period_type": "USER",
             "used_s": ".7", "cap_position": "Below cap"}]}
        edition = {"current_native_readback": reading}
        x, y = _equivalent_period_table(result, edition)["rows"]
        self.assertEqual(x[-2:], ["0.700", "Below cap"])
        self.assertEqual(y[-2:], ["—", "Unresolved"])
        self.assertEqual(result["rows"][0]["used_s"], "0.90")
        reading["prior_export_sha256"] = "a" * 64
        self.assertEqual(_equivalent_period_table(result, edition)["rows"][0][-2:], ["0.900", "Above cap"])

    def test_first_mode_note_follows_mode_number_even_if_both_axes_peak_elsewhere(self):
        self.project()
        modes = self.source["table"]["rows"]
        modes[0]["UX"], modes[1]["UX"] = ".01", ".9"
        modes.reverse()
        result = equivalent_periods(self.source, self.profile, self.rec)
        self.assertEqual([r["mode"] for r in result["rows"]], ["2", "2"])
        self.assertEqual(result["first_modes_s"], {"modes": "1.24879"})
        self.assertIn("modes mode 1 = 1.24879 s.", _equivalent_period_table(result)["note"])

    def test_unavailable_period_keeps_both_directions_and_modal_value(self):
        for options in ({"x_setting": "PROGRAM"}, {"repeated": True}, {"solved": False}):
            with self.subTest(options=options):
                x, y = self.project(**options)["rows"]
                self.assertIsNone(x["used_s"])
                self.assertEqual((x["mode"], y["used_s"]), ("1", "0.70"))

    def test_unqualified_cap_or_modal_data_preserves_observed_setting(self):
        for options in ({"height_origin": "PROJECT_DEFAULT"}, {"system": "ALL_RC_WALLS"}):
            result = self.project(**options)
            self.assertIsNone(result["cap_s"])
            self.assertEqual(result["rows"][0]["used_s"], "0.90")
        self.project()
        self.source["table"]["rows"][1]["UX"] = ".9"
        result = equivalent_periods(self.source, self.profile, self.rec)
        self.assertIsNone(result["rows"][0]["modal_s"])
        self.assertEqual(result["rows"][1]["mode"], "2")
        self.source["table"]["rows"].pop()
        self.assertIsNone(equivalent_periods(self.source, self.profile, self.rec)["rows"][1]["mode"])
        self.rec["archived_analysis_order"]["model_export_sha256"] = "c" * 64
        self.assertIsNone(equivalent_periods(self.source, self.profile, self.rec))

    def test_equality(self):
        self.assertEqual(period_limit(Decimal(1), Decimal(".1")), (Decimal(".1"), Decimal(".14")))
        self.assertEqual(self.project(height="1", north_period="0.14")["rows"][1]["cap_position"], "At cap")
