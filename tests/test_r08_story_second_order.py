"""R08 engine-level regressions: exact source seals, typed roles and fail-closed.

No Windows/COM and no parallel exploratory calculation implementation.
"""
from __future__ import annotations
import copy
from decimal import Decimal
import unittest

from tbdy_next.physical_story_scope import review_physical_story_scope
from tbdy_next.engineering.story_pdelta import directional_beta_references
from tbdy_next.story_second_order import bind_story_second_order, scope_story_second_order, CAPTURE_SCHEMA
from tbdy_next.story_second_order import _weight_component_reactions
from test_vs07_physical_story_scope import with_inventory
from test_vs07_soft_story_b2 import reseal
from tools.etabs_source_gateway_windows import seal

MODEL = r"C:\tmp\kompakt_b.EDB"
CONFIG = dict(live_model_basename="kompakt_b.EDB", x_case="RSX", y_case="RSY",
              weight_combo="WGHT", R="7", D="2.5", Ch="0.5")


def table(name, fields, rows, units=None):
    return {
        "table_key": name, "status": "CAPTURED", "fields": fields,
        "rows": rows, "row_count": len(rows),
        "field_metadata": {"status": "OK", "field_keys": fields,
                           "units_by_field": units or {}},
    }


def sealed(reads, model=MODEL):
    return seal({
        "schema": "tbdy.next.etabs.generic-source-capture.v1",
        "action": "capture", "status": "CAPTURED",
        "model": model, "model_locked": True, "model_units_code": 6,
        "model_units_unchanged": True, "selection_restored": True,
        "analysis_generation_proven": False, "table_reads": reads,
    })


def fixture():
    defs = table("Story Definitions", ["Story", "Tower", "Height"], [
        {"Story": "+9.00", "Tower": "T1", "Height": "4.5"},
        {"Story": "+4.50", "Tower": "T1", "Height": "4.5"},
    ], {"Height": "m"})
    base_level = table("Tower and Base Story Definitions",
        ["Tower", "BSName", "BSElev"], [
            {"Tower": "T1", "BSName": "Base", "BSElev": "0"}
        ], {"BSElev": "m"})
    rs_base = table("Base Reactions",
        ["OutputCase", "CaseType", "StepType"], [
            {"OutputCase": case, "CaseType": "LinRespSpec", "StepType": "Max"}
            for case in ("RSX", "RSY")
        ])
    forces = table("Story Forces",
        ["Story", "OutputCase", "CaseType", "Location", "VX", "VY"], [
            {"Story": story, "OutputCase": case, "CaseType": "LinRespSpec",
             "Location": "Bottom", "VX": vx, "VY": vy}
            for story, vx, vy in (("+4.50", "100", "105"), ("+9.00", "60", "63"))
            for case in ("RSX", "RSY")
        ], {"VX": "kN", "VY": "kN"})
    drifts = table("Story Max Over Avg Drifts",
        ["Story", "OutputCase", "CaseType", "Direction", "Avg Drift"], [
            {"Story": story, "OutputCase": case, "CaseType": "LinRespSpec",
             "Direction": axis, "Avg Drift": d}
            for story, d in (("+4.50", "0.001"), ("+9.00", "0.002"))
            for case, axis in (("RSX", "X"), ("RSY", "Y"))
        ], {"Avg Drift": "m"})
    combo = table("Load Combination Definitions",
        ["Name", "LoadName", "SF", "Type"], [
            {"Name": "WGHT", "LoadName": name, "SF": factor,
             "Type": "Linear Add" if idx == 0 else "None"}
            for idx, (name, factor) in enumerate((
                ("LC_DL", "1"), ("LC_SDL", "1"), ("LC_WDL", "1"),
                ("LC_LL", "0.3"), ("LC_DDL", "1")
            ))
        ])
    weight_forces = table("Story Forces",
        ["Story", "OutputCase", "CaseType", "Location", "P"], [
            {"Story": "+4.50", "OutputCase": "WGHT", "CaseType": "Combination",
             "Location": "Bottom", "P": "2000"},
            {"Story": "+9.00", "OutputCase": "WGHT", "CaseType": "Combination",
             "Location": "Bottom", "P": "1000"},
        ], {"P": "kN"})
    base = table("Base Reactions", ["OutputCase", "CaseType", "FZ"], [
        {"OutputCase": "WGHT", "CaseType": "Combination", "FZ": "2000"}
    ], {"FZ": "kN"})
    return {
        "schema": CAPTURE_SCHEMA, "status": "CAPTURED",
        "same_sapmodel_session": True, "combination_selection_restored": True,
        "analysis_generation_proven": False, "configuration_approved": False,
        "configuration": dict(CONFIG), "model": MODEL,
        "spectrum_source": sealed({
            "Story Definitions": defs,
            "Tower and Base Story Definitions": base_level,
            "Base Reactions": rs_base, "Story Forces": forces,
            "Story Max Over Avg Drifts": drifts,
            "Load Combination Definitions": combo
        }), "weight_source": sealed({
            "Story Forces": weight_forces, "Base Reactions": base
        })
    }


class StorySecondOrderEngineTests(unittest.TestCase):
    def test_storey_max_steps_must_agree_with_the_base_case_max(self):
        for source, name, bad_step in (
            ("spectrum_source", "Story Forces", "Min"),
            ("spectrum_source", "Story Max Over Avg Drifts", "Min"),
            ("weight_source", "Story Forces", "Max"),
            ("weight_source", "Base Reactions", "Max"),
        ):
            with self.subTest(source=source, table=name):
                data = fixture()
                tables = data[source]["table_reads"]
                target = tables[name]
                target["fields"] = [*target["fields"], "StepType"]
                target["field_metadata"]["field_keys"] = target["fields"]
                for row in target["rows"]:
                    row["StepType"] = "Max" if source == "spectrum_source" else "Single Value"
                target["rows"][0]["StepType"] = bad_step
                data[source] = sealed(tables)
                result = bind_story_second_order(data)
                self.assertEqual(result["evaluated_story_direction_count"], 0)
                self.assertIn("STEP_NOT_", result["reason_codes"][0])

    def test_directional_report_factor_is_separate_from_design_forces(self):
        data = fixture()
        data["configuration"].update(R="8", D="3", Ch="0.5")
        tables = data["spectrum_source"]["table_reads"]
        roof = next(row for row in tables["Story Forces"]["rows"]
                    if row["OutputCase"] == "RSX" and row["Story"] == "+9.00")
        # Eq. 4.35 is invariant if both forces have the same unit. Use kN in this fixture.
        roof["VX"] = "187.26"
        weight = data["weight_source"]["table_reads"]
        for row in weight["Story Forces"]["rows"]:
            row["P"] = "2050.03" if row["Story"] == "+9.00" else "3000"
        weight["Base Reactions"]["rows"][0]["FZ"] = "3000"
        data["weight_source"] = sealed(weight)
        drift = next(row for row in tables["Story Max Over Avg Drifts"]["rows"]
                     if row["OutputCase"] == "RSX" and row["Story"] == "+9.00")
        for mean, expected_theta, expected_beta in [
            ("0.00485", .011798978841064713, 1.), ("0.040", .097311166, 1.009748221),
        ]:
            drift["Avg Drift"] = mean
            data["spectrum_source"] = sealed(tables)
            result = bind_story_second_order(data)
            direction = result["direction_results"]["X"]
            self.assertAlmostEqual(float(direction["theta_max_candidate"]), expected_theta, places=8)
            factors = directional_beta_references(result)
            self.assertAlmostEqual(float(factors["X"]), expected_beta, places=8)
            self.assertEqual(factors["Y"], "1")
            self.assertFalse(direction["applied_to_design_forces"])
            self.assertFalse(result["global_p_delta_design_applied"])
            if expected_beta > 1:
                self.assertAlmostEqual(float(direction["beta_ii_candidate"]), expected_beta, places=8)
        at_limit = {"theta_max_candidate": "0.090000", "theta_limit_reference": "0.09"}
        self.assertEqual(directional_beta_references({"direction_results": {"X": at_limit}}), {"X": "1"})

    def test_only_verified_empty_story_is_excluded_from_the_reported_coverage(self):
        data = fixture()
        tables = data["spectrum_source"]["table_reads"]
        levels = tables["Story Definitions"]
        levels["rows"].insert(0, {"Tower": "T1", "Story": "+14.50", "Height": "5.5"})
        levels["row_count"] = len(levels["rows"])
        data["spectrum_source"] = sealed(tables)

        inventory = sealed({
            name: tables[name] for name in ("Story Definitions", "Tower and Base Story Definitions",
                                            "Story Max Over Avg Drifts")
        })
        points = [
            {"UniqueName": "1", "Story": "+4.50", "X": "0", "Y": "0", "Z": "4.5"},
            {"UniqueName": "2", "Story": "+9.00", "X": "0", "Y": "0", "Z": "9"},
        ]
        inventory["table_reads"]["Point Object Connectivity"] = table(
            "Point Object Connectivity", list(points[0]), points, {axis: "m" for axis in "XYZ"})
        inventory = with_inventory(inventory, {"C1": ("Column", ["1", "2"])}, {})
        declared = bind_story_second_order(data)
        scope = review_physical_story_scope(inventory)
        projected = scope_story_second_order(declared, data, inventory, scope)
        self.assertEqual(declared["expected_story_direction_count"], 6)
        self.assertEqual(projected["expected_story_direction_count"], 4)
        self.assertEqual(projected["excluded_stories"][0]["story"], "+14.50")
        self.assertEqual(projected["not_applicable_story_direction_count"], 2)
        self.assertEqual(projected["formal_compliance"], "NOT_PROVEN")
        self.assertEqual(projected["results"], declared["results"])

        changed = copy.deepcopy(inventory)
        changed["table_reads"]["Story Max Over Avg Drifts"]["rows"][0]["Avg Drift"] = "0.0011"
        changed = reseal(changed)
        self.assertEqual(scope_story_second_order(
            declared, data, changed, review_physical_story_scope(changed)), declared)

    def test_all_stories_calculated_without_regulatory_approval(self):
        result = bind_story_second_order(fixture())
        self.assertEqual(result["status"], "NUMERIC_PRECHECK_UNAPPROVED")
        self.assertEqual(result["expected_story_direction_count"], 4)
        self.assertEqual(result["evaluated_story_direction_count"], 4)
        self.assertAlmostEqual(float(result["direction_results"]["X"]["beta_ii_candidate"]), 1.0)
        self.assertAlmostEqual(float(result["direction_results"]["Y"]["beta_ii_candidate"]), 1.0)
        self.assertAlmostEqual(float(result["direction_results"]["X"]["theta_limit_reference"]),
                               .12 * 2.5 / (.5 * 7))
        self.assertEqual(result["formal_compliance"], "NOT_PROVEN")
        self.assertEqual(result["engineering_release"], "NOT_READY")
        self.assertIs(result["global_p_delta_design_applied"], False)

    def test_changed_wght_factor_rejected(self):
        data = fixture()
        t = data["spectrum_source"]["table_reads"]["Load Combination Definitions"]
        t["rows"][3]["SF"] = "1"
        data["spectrum_source"] = sealed(data["spectrum_source"]["table_reads"])
        result = bind_story_second_order(data)
        self.assertEqual(result["status"], "BLOCKED_SOURCE_INVALID")
        self.assertIn("R08_WGHT_G_PLUS_NQ_COMPONENTS_NOT_AS_DECLARED", result["reason_codes"][0])

    def test_translating_the_datum_preserves_all_four_numerical_checks(self):
        data = fixture()
        reference = bind_story_second_order(data)
        tables = data["spectrum_source"]["table_reads"]
        tables["Tower and Base Story Definitions"]["rows"][0]["BSElev"] = "-10"
        data["spectrum_source"] = sealed(tables)
        translated = bind_story_second_order(data)
        self.assertEqual(translated["expected_story_direction_count"], 4)
        self.assertEqual(translated["evaluated_story_direction_count"], 4)
        self.assertEqual(translated["results"], reference["results"])
        self.assertEqual(translated["direction_results"], reference["direction_results"])

    def test_invalid_values_keep_the_independently_declared_story_directions(self):
        for table_name, field, value in (
            ("Story Definitions", "Height", "0"),
            ("Tower and Base Story Definitions", "BSElev", "NaN"),
            ("Story Forces", "VX", "0"),
        ):
            with self.subTest(field=field):
                data = fixture()
                tables = data["spectrum_source"]["table_reads"]
                tables[table_name]["rows"][0][field] = value
                data["spectrum_source"] = sealed(tables)
                result = bind_story_second_order(data)
                self.assertEqual(result["status"], "BLOCKED_SOURCE_INVALID")
                self.assertEqual(result["expected_story_direction_count"], 4)
                self.assertEqual(result["evaluated_story_direction_count"], 0)
                self.assertEqual(result["missing_story_direction"], [
                    {"story": story, "direction": axis, "reason": result["reason_codes"][0]}
                    for story in ("+9.00", "+4.50") for axis in ("X", "Y")])

    def test_ambiguous_story_roster_cannot_define_the_denominator(self):
        data = fixture()
        tables = data["spectrum_source"]["table_reads"]
        tables["Story Definitions"]["rows"][1]["Story"] = "+9.00"
        data["spectrum_source"] = sealed(tables)
        result = bind_story_second_order(data)
        self.assertEqual(result["status"], "BLOCKED_SOURCE_INVALID")
        self.assertEqual(result["expected_story_direction_count"], 0)
        self.assertEqual(result["missing_story_direction"], [])

    def test_a_missing_base_datum_keeps_the_named_story_obligations(self):
        data = fixture()
        tables = data["spectrum_source"]["table_reads"]
        del tables["Tower and Base Story Definitions"]
        data["spectrum_source"] = sealed(tables)
        result = bind_story_second_order(data)
        self.assertEqual(result["status"], "BLOCKED_SOURCE_INVALID")
        self.assertEqual((result["expected_story_direction_count"], result["evaluated_story_direction_count"]),
                         (4, 0))
        self.assertEqual(len(result["missing_story_direction"]), 4)

    def test_sha_tamper_rejected(self):
        data = fixture()
        data["weight_source"]["table_reads"]["Base Reactions"]["rows"][0]["FZ"] = "4000"
        result = bind_story_second_order(data)
        self.assertEqual(result["status"], "BLOCKED_SOURCE_INVALID")
        self.assertIn("GENERIC_SOURCE_SEAL_MISMATCH", result["reason_codes"][0])

    def test_missing_story_direction_preserved(self):
        data = fixture()
        table_obj = data["spectrum_source"]["table_reads"]["Story Max Over Avg Drifts"]
        table_obj["rows"] = [r for r in table_obj["rows"]
                            if not (r["Story"] == "+9.00" and r["Direction"] == "Y")]
        table_obj["row_count"] = len(table_obj["rows"])
        data["spectrum_source"] = sealed(data["spectrum_source"]["table_reads"])
        result = bind_story_second_order(data)
        self.assertEqual(result["status"], "BLOCKED_SOURCE_INVALID")
        self.assertIn("R08_SPECTRAL_STORY_MISSING_NO_INFERRED_ZERO",
                      result["reason_codes"][0])
        self.assertEqual(result["formal_compliance"], "NOT_PROVEN")

    def test_wrong_model_rejected(self):
        data = fixture()
        data["weight_source"] = sealed(data["weight_source"]["table_reads"],
                                       model="C:\\tmp\\another.EDB")
        result = bind_story_second_order(data)
        self.assertEqual(result["status"], "BLOCKED_SOURCE_INVALID")

    def test_weight_base_balance_rejected(self):
        data = fixture()
        data["weight_source"]["table_reads"]["Base Reactions"]["rows"][0]["FZ"] = "2100"
        data["weight_source"] = sealed(data["weight_source"]["table_reads"])
        result = bind_story_second_order(data)
        self.assertEqual(result["status"], "BLOCKED_SOURCE_INVALID")
        self.assertIn("R08_WGHT_BASE_STORY_BALANCE_MISMATCH", result["reason_codes"][0])

    def test_storey_and_base_component_reactions_keep_sign_missing_rows_and_factors(self):
        cases = {"G": Decimal(1), "Q": Decimal("0.3")}
        rows = [{"Story": story, "Location": "Bottom", "OutputCase": name, "P": value,
                 "CaseType": "Combination" if name == "W" else "LinStatic"}
                for story, values in [("Roof", ("100.00", "-10.00", "97.00")), ("Lower", ("200.00", "10.00", "203.00"))]
                for name, value in zip(("G", "Q", "W"), values)]
        base = [{**r, "FZ": r["P"]} for r in rows if r["Story"] == "Lower"]
        def check():
            return _weight_component_reactions(cases, rows, base, ["Roof", "Lower"], "W")
        self.assertEqual([r["sum_kn"] for r in check()["storeys"]], ["97.000", "106.000"])
        self.assertEqual(check()["base"]["status"], "AGREES")
        base[0]["FZ"] = "400.00"  # double-counted dead load
        self.assertEqual(check()["base"]["status"], "DIFFERS")
        rows[:] = [r for r in rows if (r["Story"], r["OutputCase"]) != ("Roof", "Q")]
        self.assertEqual([r["sum_kn"] for r in check()["storeys"]], [None, None])
        base.append(base[0])
        self.assertIsNone(check()["base"]["sum_kn"])

    def test_mass_source_fallback_computes_theta_ii_and_fails_closed_on_bad_live_factor(self):
        data = fixture()
        rs_reads = data["spectrum_source"]["table_reads"]
        snapshot = {
            "capture_metadata": {"model_filename": "C:\\tmp\\B-BLOK_Revised.EDB"},
            "vs04_basis_probe": {"table_reads": {
                "Story Definitions": rs_reads["Story Definitions"],
                "Tower and Base Story Definitions": rs_reads["Tower and Base Story Definitions"],
                "Mass Source Definition": table(
                    "Mass Source Definition",
                    ["Name", "IsDefault", "SourceSelf", "SourceLoads", "LoadPattern", "Multiplier"],
                    [{"Name": "MsSrc1", "IsDefault": "Yes", "SourceSelf": "Yes",
                      "SourceLoads": "Yes", "LoadPattern": "LC_LL", "Multiplier": "0.3"}],
                ),
                "Mass Summary by Story": table(
                    "Mass Summary by Story", ["Story", "UX", "UY"],
                    [{"Story": "+9.00", "UX": "100.0", "UY": "100.0"},
                     {"Story": "+4.50", "UX": "200.0", "UY": "200.0"}],
                    {"UX": "ton", "UY": "ton"},
                ),
            }},
            "vs05_delta_source": {"table_reads": {
                "Story Max Over Avg Drifts": rs_reads["Story Max Over Avg Drifts"],
            }},
            "pier_section_forces": {"read": {"wall_modes": {"tables": {
                "Story Forces": rs_reads["Story Forces"],
            }}}},
        }
        project_profile = {"fields": {
            "Rx": {"value": 7.0}, "Ry": {"value": 7.0},
            "Dx": {"value": 2.5}, "Dy": {"value": 2.5},
        }}
        res = bind_story_second_order(
            None, capture_error="R08_PROJECT_MODEL_CONFIGURATION_MISMATCH",
            project_profile=project_profile, snapshot=snapshot,
        )
        self.assertEqual(res["execution_status"], "SOURCE_NUMERICAL_ONLY")
        self.assertEqual(res["evaluated_story_direction_count"], 4)
        self.assertEqual(res["weight_source_basis"], "ETABS_MASS_SUMMARY_BY_STORY")
        self.assertEqual(res["configuration"]["weight_combo"], "MASS_SOURCE:MsSrc1")
        self.assertIs(res["direction_results"]["X"]["within_reference_limit_candidate"], True)
        from tbdy_next.reporting import _storey_theta_table
        table_out = _storey_theta_table(res, {"X": "1.0", "Y": "1.0"})
        self.assertEqual(len(table_out["rows"]), 4)
        snapshot["vs04_basis_probe"]["table_reads"]["Mass Source Definition"]["rows"][0]["Multiplier"] = "0.5"
        bad = bind_story_second_order(
            None, capture_error="R08_PROJECT_MODEL_CONFIGURATION_MISMATCH",
            project_profile=project_profile, snapshot=snapshot,
        )
        self.assertEqual(bad["status"], "BLOCKED_SOURCE_UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
