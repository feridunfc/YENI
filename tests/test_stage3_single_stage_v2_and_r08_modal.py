"""Unit tests for ETEX_TBDY2018_SINGLE_STAGE_V2, dominant modal filtering, and nested R08 G+NQ."""
from __future__ import annotations

from decimal import Decimal
import unittest

from tbdy_next.engineering.design_assignments import (
    design_assignments,
    project_role_catalog,
    resolve_combo_book_profile,
)
from tbdy_next.model_profile import resolve_model_profile
from tbdy_next.preflight_capture import build_preflight_snapshot_from_tables
from tbdy_next.reporting_modal import dominant_modal_periods
from tbdy_next.story_second_order import DeltaSourceError, _combo_terms


def _synthetic_single_stage_50_combo_rows() -> list[dict[str, str]]:
    """Build a synthetic 50-combination single-stage space-delimited combo table."""
    rows: list[dict[str, str]] = []

    def add(name: str, op: str, refs: list[tuple[str, str]]) -> None:
        for idx, (ref, sf) in enumerate(refs):
            rows.append({
                "Name": name,
                "Type": op if idx == 0 else "None",
                "LoadName": ref,
                "SF": sf,
            })

    add("G", "Linear Add", [("DL", "1"), ("SDL", "1"), ("WDL", "1"), ("DL_Temel", "1")])
    add("Q", "Linear Add", [("LL", "1"), ("Snow", "0.2")])
    add("G+NQ", "Linear Add", [("G", "1"), ("Q", "0.3")])
    add("EQZ (2/3SdsG)", "Linear Add", [("G", "0.5")])
    add("EUX", "Envelope", [("SPECUSTX", "1")])
    add("EUY", "Envelope", [("SPECUSTY", "1")])
    add("E", "Envelope", [("SPECUSTX", "1"), ("SPECUSTY", "1")])

    gravity = ["DSG1. G+Q", "DSG2. 1.4G+1.6Q", "DSG3. 1.4G+1.6Q+1.6Ho", "DSG4. 0.9G+1.6Ho", "DSG5. G+1.2Q+1.2T"]
    add("DSG1. G+Q", "Linear Add", [("G", "1"), ("Q", "1")])
    add("DSG2. 1.4G+1.6Q", "Linear Add", [("G", "1.4"), ("Q", "1.6")])
    add("DSG3. 1.4G+1.6Q+1.6Ho", "Linear Add", [("G", "1.4"), ("Q", "1.6"), ("Ho", "1.6")])
    add("DSG4. 0.9G+1.6Ho", "Linear Add", [("G", "0.9"), ("Ho", "1.6")])
    add("DSG5. G+1.2Q+1.2T", "Linear Add", [("G", "1"), ("Q", "1.2"), ("T", "1.2")])

    upper_all: list[str] = []
    for h_tag, h_refs in (("", []), ("H", [("Hd", "1"), ("Ho", "1")])):
        for code, expr, refs in (
            (f"EU{h_tag}1", f"G+Q+{'H+' if h_tag else ''}EX+0.3EY+0.3EQZ", [("G", "1"), ("Q", "1"), *h_refs, ("EUX", "1"), ("EUY", "0.3"), ("EQZ (2/3SdsG)", "0.3")]),
            (f"EU{h_tag}2", f"G+Q+{'H+' if h_tag else ''}EY+0.3EX+0.3EQZ", [("G", "1"), ("Q", "1"), *h_refs, ("EUY", "1"), ("EUX", "0.3"), ("EQZ (2/3SdsG)", "0.3")]),
            (f"EU{h_tag}3", f"0.9G+{'H+' if h_tag else ''}EX+0.3EY-0.3EQZ", [("G", "0.9"), *h_refs, ("EUX", "1"), ("EUY", "0.3"), ("EQZ (2/3SdsG)", "-0.3")]),
            (f"EU{h_tag}4", f"0.9G+{'H+' if h_tag else ''}EY+0.3EX-0.3EQZ", [("G", "0.9"), *h_refs, ("EUY", "1"), ("EUX", "0.3"), ("EQZ (2/3SdsG)", "-0.3")]),
        ):
            nm = f"{code} {expr}"
            add(nm, "Linear Add", refs)
            upper_all.append(nm)
        for idx_base, mult_tag in ((0, "D"), (4, "1.2D"), (8, "1.4D")):
            for code, expr, refs in (
                (f"EU{h_tag}D{idx_base + 1}", f"G+Q+{'H+' if h_tag else ''}{mult_tag}(EX+0.3EY)+0.3EQZ", [("G", "1"), ("Q", "1"), *h_refs, ("EUX", "2.5"), ("EUY", "0.75"), ("EQZ (2/3SdsG)", "0.3")]),
                (f"EU{h_tag}D{idx_base + 2}", f"G+Q+{'H+' if h_tag else ''}{mult_tag}(EY+0.3EX)+0.3EQZ", [("G", "1"), ("Q", "1"), *h_refs, ("EUY", "2.5"), ("EUX", "0.75"), ("EQZ (2/3SdsG)", "0.3")]),
                (f"EU{h_tag}D{idx_base + 3}", f"0.9G+{'H+' if h_tag else ''}{mult_tag}(EX+0.3EY)-0.3EQZ", [("G", "0.9"), *h_refs, ("EUX", "2.5"), ("EUY", "0.75"), ("EQZ (2/3SdsG)", "-0.3")]),
                (f"EU{h_tag}D{idx_base + 4}", f"0.9G+{'H+' if h_tag else ''}{mult_tag}(EY+0.3EX)-0.3EQZ", [("G", "0.9"), *h_refs, ("EUY", "2.5"), ("EUX", "0.75"), ("EQZ (2/3SdsG)", "-0.3")]),
            ):
                nm = f"{code} {expr}"
                add(nm, "Linear Add", refs)
                upper_all.append(nm)

    add("ENVE_DosemeUst", "Envelope", [(m, "1") for m in gravity + [n for n in upper_all if "D" not in n.split()[0]]])
    add("ENVE_EU-EUH", "Envelope", [(m, "1") for n in upper_all if "D" not in n.split()[0] for m in (n,)])
    add("ENVE_EUD-EUHD", "Envelope", [(m, "1") for n in upper_all if n.split()[0].endswith(("D1", "D2", "D3", "D4")) for m in (n,)])
    add("ENVE_PerdeUst_1.2D", "Envelope", [(m, "1") for n in upper_all if n.split()[0].endswith(("D5", "D6", "D7", "D8")) for m in (n,)])
    add("ENVE_PerdeUst_1.4D", "Envelope", [(m, "1") for n in upper_all if n.split()[0].endswith(("D9", "D10", "D11", "D12")) for m in (n,)])
    add("ENVE_Temel", "Envelope", [(m, "1") for m in gravity + [n for n in upper_all if n.split()[0].endswith(("D1", "D2", "D3", "D4"))]])
    return rows


def _source_with_combos(rows: list[dict[str, str]]) -> dict:
    fields = ["Name", "Type", "LoadName", "SF"]
    return {
        "table_reads": {
            "Load Combination Definitions": {
                "table_key": "Load Combination Definitions",
                "status": "CAPTURED",
                "fields": fields,
                "field_metadata": {
                    "status": "OK",
                    "field_keys": fields,
                    "units_by_field": {},
                },
                "row_count": len(rows),
                "rows": rows,
            }
        }
    }


class TestStage3SingleStageV2AndR08Modal(unittest.TestCase):
    def test_single_stage_v2_profile_and_50_combo_catalog(self) -> None:
        prof = resolve_model_profile("ETEX_TBDY2018_SINGLE_STAGE_V2")
        self.assertEqual(prof["id"], "ETEX_TBDY2018_SINGLE_STAGE_V2")
        self.assertEqual(prof["mode"], "MODE_B_GENERAL")
        self.assertIsNone(prof["two_stage_basement_spectrum"])
        book = resolve_combo_book_profile(prof["combo_book_profile"])
        self.assertEqual(len(book["groups"]), 8)
        self.assertEqual(len(book["envelope_roles"]), 6)

        snap = build_preflight_snapshot_from_tables(
            load_patterns=["DL", "SDL", "WDL", "DL_Temel", "LL", "Snow", "Ho", "Hd", "T"],
            load_cases=["Modal_Upper", "DL", "SDL", "WDL", "LL", "SPECUSTX", "SPECUSTY"],
            stories_rows=[{"Story": "S1", "Height": "3.0"}],
            tower_rows=[{"BSName": "Base"}],
            spectrum_def_rows=[
                {"Name": "SPECUSTX", "LoadName": "U1", "Function": "SPEC_X", "TransAccSF": "9.81", "ModalCase": "Modal_Upper"},
                {"Name": "SPECUSTY", "LoadName": "U2", "Function": "SPEC_Y", "TransAccSF": "9.81", "ModalCase": "Modal_Upper"},
            ],
            combo_rows=_synthetic_single_stage_50_combo_rows(),
            section_summary_rows=[],
            rect_section_rows=[],
            section_assignment_rows=[],
            column_connectivity_rows=[],
            beam_connectivity_rows=[],
            model_profile="ETEX_TBDY2018_SINGLE_STAGE_V2",
        )
        setup = snap["analysis_setup"]
        self.assertEqual(len(setup["defined_combination_names"]), 50)
        assigned = design_assignments(setup, profile=prof["combo_book_profile"])
        self.assertEqual(assigned["unassigned_combinations"], [])
        self.assertEqual(len(assigned["envelope_role_matches"]), 6)
        self.assertTrue(all(v["status"] == "MATCHED" for v in assigned["envelope_role_matches"].values()))
        cat = project_role_catalog(setup, scope="upper", profile=prof["combo_book_profile"])
        self.assertEqual(cat["incomplete_families"], [])

    def test_dominant_modal_periods_filters_outer_receipt_payload_case(self) -> None:
        source = {
            "analysis_sources": {
                "tables": {
                    "Modal Periods And Frequencies": {
                        "status": "CAPTURED",
                        "rows": [
                            {"Case": "Modal_Upper", "Mode": "1", "Period": "1.05"},
                            {"Case": "Modal_Upper", "Mode": "2", "Period": "0.85"},
                            {"Case": "Modal_Other", "Mode": "1", "Period": "0.074"},
                            {"Case": "Modal_Other", "Mode": "2", "Period": "0.071"},
                        ],
                    }
                }
            },
            "table": {
                "rows": [
                    {"Case": "Modal_Upper", "Mode": "1", "UX": "0.32", "UY": "0.14"},
                    {"Case": "Modal_Upper", "Mode": "2", "UX": "0.17", "UY": "0.41"},
                    {"Case": "Modal_Other", "Mode": "1", "UX": "0.001", "UY": "0.82"},
                    {"Case": "Modal_Other", "Mode": "2", "UX": "0.79", "UY": "0.001"},
                ]
            },
        }
        outer_receipt = {"captured_at_utc": "2026-12-24T00:00:00Z", "payload": {"case": "Modal_Upper"}}
        dom = dominant_modal_periods(source, outer_receipt)
        self.assertIsNotNone(dom)
        assert dom is not None
        self.assertEqual(dom["x"]["case"], "Modal_Upper")
        self.assertAlmostEqual(dom["x"]["period_s"], 1.05)
        self.assertEqual(dom["y"]["case"], "Modal_Upper")
        self.assertAlmostEqual(dom["y"]["period_s"], 0.85)

    def test_r08_combo_terms_nested_single_and_two_stage(self) -> None:
        prof_single = resolve_model_profile("ETEX_TBDY2018_SINGLE_STAGE_V2")
        rows_single = [
            {"Name": "G", "Type": "Linear Add", "LoadName": "DL", "SF": "1"},
            {"Name": "G", "Type": "None", "LoadName": "SDL", "SF": "1"},
            {"Name": "G", "Type": "None", "LoadName": "WDL", "SF": "1"},
            {"Name": "G", "Type": "None", "LoadName": "DL_Temel", "SF": "1"},
            {"Name": "Q", "Type": "Linear Add", "LoadName": "LL", "SF": "1"},
            {"Name": "Q", "Type": "None", "LoadName": "Snow", "SF": "0.2"},
            {"Name": "G+NQ", "Type": "Linear Add", "LoadName": "G", "SF": "1"},
            {"Name": "G+NQ", "Type": "None", "LoadName": "Q", "SF": "0.3"},
        ]
        terms = _combo_terms(_source_with_combos(rows_single), prof_single["case_roles"], profile=prof_single)
        self.assertEqual(
            terms,
            {
                "DL": Decimal("1"),
                "SDL": Decimal("1"),
                "WDL": Decimal("1"),
                "DL_Temel": Decimal("1"),
                "LL": Decimal("0.3"),
                "Snow": Decimal("0.06"),
            },
        )

        # Two-stage with LLALT and *ALT dead loads
        prof_two = resolve_model_profile("ETEX_TBDY2018_TWO_STAGE_V2")
        rows_two = [
            {"Name": "G", "Type": "Linear Add", "LoadName": "DL", "SF": "1"},
            {"Name": "G", "Type": "None", "LoadName": "SDL", "SF": "1"},
            {"Name": "G", "Type": "None", "LoadName": "WDL", "SF": "1"},
            {"Name": "G", "Type": "None", "LoadName": "DLALT", "SF": "1"},
            {"Name": "G", "Type": "None", "LoadName": "SDLALT", "SF": "1"},
            {"Name": "G", "Type": "None", "LoadName": "WDLALT", "SF": "1"},
            {"Name": "G", "Type": "None", "LoadName": "DL_Temel", "SF": "1"},
            {"Name": "Q", "Type": "Linear Add", "LoadName": "LL", "SF": "1"},
            {"Name": "Q", "Type": "None", "LoadName": "LLALT", "SF": "1"},
            {"Name": "Q", "Type": "None", "LoadName": "Snow", "SF": "0.2"},
            {"Name": "G+NQ", "Type": "Linear Add", "LoadName": "G", "SF": "1"},
            {"Name": "G+NQ", "Type": "None", "LoadName": "Q", "SF": "0.3"},
        ]
        terms_two = _combo_terms(_source_with_combos(rows_two), prof_two["case_roles"], profile=prof_two)
        self.assertEqual(terms_two["LL"], Decimal("0.3"))
        self.assertEqual(terms_two["LLALT"], Decimal("0.3"))
        self.assertEqual(terms_two["Snow"], Decimal("0.06"))

        # Fail closed on non-Linear-Add nested child combo
        rows_env = [dict(r) for r in rows_single]
        rows_env[4]["Type"] = "Envelope"
        with self.assertRaises(DeltaSourceError):
            _combo_terms(_source_with_combos(rows_env), prof_single["case_roles"], profile=prof_single)

        # Fail closed on cycle
        rows_cycle = [
            {"Name": "G+NQ", "Type": "Linear Add", "LoadName": "G", "SF": "1"},
            {"Name": "G", "Type": "Linear Add", "LoadName": "G+NQ", "SF": "1"},
        ]
        with self.assertRaises(DeltaSourceError):
            _combo_terms(_source_with_combos(rows_cycle), prof_single["case_roles"], profile=prof_single)

        # Fail closed on disallowed snow factor
        rows_bad_snow = [dict(r) for r in rows_single]
        rows_bad_snow[5]["SF"] = "0.5"
        rows_bad_snow[7]["SF"] = "1"
        with self.assertRaises(DeltaSourceError):
            _combo_terms(_source_with_combos(rows_bad_snow), prof_single["case_roles"], profile=prof_single)

        # Fail closed on unknown pattern
        rows_unknown = [*rows_single, {"Name": "G+NQ", "Type": "None", "LoadName": "EXTRA_LOAD", "SF": "1"}]
        with self.assertRaises(DeltaSourceError):
            _combo_terms(_source_with_combos(rows_unknown), prof_single["case_roles"], profile=prof_single)


if __name__ == "__main__":
    unittest.main()
