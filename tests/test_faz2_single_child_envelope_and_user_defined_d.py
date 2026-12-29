"""Unit tests for single-child Response Spectrum Envelope wrappers and User-Defined D fallback."""
from __future__ import annotations

from fractions import Fraction
import unittest
from unittest.mock import Mock

from tbdy_next.column_engine.demand_chain import classify_combinations
from tbdy_next.engineering.column_spectral_shear import _model_controls
from tbdy_next.engineering.mixed_demands import linear_coefficients
from tbdy_next.live_etabs import _prepare_etabs_session
from tbdy_next.model_profile import load_model_profile
from tools.capture_phase2_full_building import build_profile_design_assignment


def _tbl(key: str, fields: list[str], rows: list[dict[str, str]]) -> dict:
    return {
        "table_key": key,
        "status": "CAPTURED",
        "fields": fields,
        "field_metadata": {"status": "OK", "field_keys": fields, "units_by_field": {}},
        "row_count": len(rows),
        "rows": rows,
    }


def _combo_rows_for_user_defined() -> list[dict[str, str]]:
    return [
        {"Name": "G", "Type": "Linear Add", "LoadName": "DL", "SF": "1", "GUID": "g1"},
        {"Name": "Q", "Type": "Linear Add", "LoadName": "LL", "SF": "1", "GUID": "g2"},
        {"Name": "EUX", "Type": "Envelope", "LoadName": "SPECUSTX", "SF": "1", "GUID": "g3"},
        {"Name": "EUY", "Type": "Envelope", "LoadName": "SPECUSTY", "SF": "1", "GUID": "g4"},
        {"Name": "EU1", "Type": "Linear Add", "LoadName": "G", "SF": "1", "GUID": "g5"},
        {"Name": "EU1", "Type": "None", "LoadName": "Q", "SF": "1", "GUID": "None"},
        {"Name": "EU1", "Type": "None", "LoadName": "EUX", "SF": "1", "GUID": "None"},
        {"Name": "EU1", "Type": "None", "LoadName": "EUY", "SF": "0.3", "GUID": "None"},
        {"Name": "EUD1", "Type": "Linear Add", "LoadName": "G", "SF": "1", "GUID": "g6"},
        {"Name": "EUD1", "Type": "None", "LoadName": "Q", "SF": "1", "GUID": "None"},
        {"Name": "EUD1", "Type": "None", "LoadName": "EUX", "SF": "2.5", "GUID": "None"},
        {"Name": "EUD1", "Type": "None", "LoadName": "EUY", "SF": "0.75", "GUID": "None"},
    ]


class TestFaz2SingleChildEnvelopeAndUserDefinedD(unittest.TestCase):
    def test_linear_coefficients_allows_only_single_positive_rs_envelope(self) -> None:
        cases = {
            "DL": {"type": "Linear Static"},
            "SPECUSTX": {"type": "Response Spectrum"},
            "SPECUSTY": {"type": "Response Spectrum"},
        }
        graph = {
            "EUX": {"operator_etabs": "Envelope", "rows": [{"ref_type": "CASE", "ref": "SPECUSTX", "factor": "1"}]},
            "EUY": {"operator_etabs": "Envelope", "rows": [{"ref_type": "CASE", "ref": "SPECUSTY", "factor": "1"}]},
            "C1": {
                "operator_etabs": "Linear Add",
                "rows": [
                    {"ref_type": "CASE", "ref": "DL", "factor": "1"},
                    {"ref_type": "COMBO", "ref": "EUX", "factor": "1"},
                    {"ref_type": "COMBO", "ref": "EUY", "factor": "0.3"},
                ],
            },
            "BAD_MULTI": {
                "operator_etabs": "Envelope",
                "rows": [
                    {"ref_type": "CASE", "ref": "SPECUSTX", "factor": "1"},
                    {"ref_type": "CASE", "ref": "SPECUSTY", "factor": "1"},
                ],
            },
            "BAD_STATIC": {
                "operator_etabs": "Envelope",
                "rows": [{"ref_type": "CASE", "ref": "DL", "factor": "1"}],
            },
            "BAD_NEG": {
                "operator_etabs": "Envelope",
                "rows": [{"ref_type": "CASE", "ref": "SPECUSTX", "factor": "-1"}],
            },
        }
        got = linear_coefficients("C1", graph, cases)
        self.assertEqual(
            got,
            {"DL": Fraction(1), "SPECUSTX": Fraction(1), "SPECUSTY": Fraction("0.3")},
        )
        for bad in ("BAD_MULTI", "BAD_STATIC", "BAD_NEG"):
            with self.assertRaises(ValueError):
                linear_coefficients(bad, graph, cases)

    def test_model_controls_user_defined_d_fallback_and_fail_closed(self) -> None:
        base_tables = {
            "Load Case Definitions - Summary": _tbl("Load Case Definitions - Summary", ["Name", "Type", "GUID"], [
                {"Name": "DL", "Type": "Linear Static", "GUID": "c1"},
                {"Name": "LL", "Type": "Linear Static", "GUID": "c2"},
                {"Name": "SPECUSTX", "Type": "Response Spectrum", "GUID": "c3"},
                {"Name": "SPECUSTY", "Type": "Response Spectrum", "GUID": "c4"},
            ]),
            "Load Combination Definitions": _tbl("Load Combination Definitions", ["Name", "Type", "LoadName", "SF", "GUID"], _combo_rows_for_user_defined()),
            "Load Case Definitions - Response Spectrum": _tbl("Load Case Definitions - Response Spectrum", ["Name", "Function", "LoadName"], [
                {"Name": "SPECUSTX", "Function": "SPEC_UD_X", "LoadName": "U1"},
                {"Name": "SPECUSTY", "Function": "SPEC_UD_Y", "LoadName": "U2"},
            ]),
            "Functions - Response Spectrum - TSC-2018": _tbl("Functions - Response Spectrum - TSC-2018", ["Name", "D", "Direction"], []),
        }
        src_ok = {
            "vs04_basis_probe": {"table_reads": base_tables},
            "project_parameter_inputs": {"values": {"Dx": 2.5, "Dy": 2.5}},
        }
        ctrl = _model_controls(src_ok, ["EU1"])
        self.assertIn("EU1", ctrl)
        self.assertEqual(ctrl["EU1"]["combination"], "EUD1")
        self.assertEqual(ctrl["EU1"]["d_factor"], 2.5)

        # Unequal Dx != Dy fails closed
        src_unequal = {
            "vs04_basis_probe": {"table_reads": base_tables},
            "project_parameter_inputs": {"values": {"Dx": 2.5, "Dy": 3.0}},
        }
        self.assertEqual(_model_controls(src_unequal, ["EU1"]), {})

        # Missing D fails closed
        src_missing = {"vs04_basis_probe": {"table_reads": base_tables}}
        self.assertEqual(_model_controls(src_missing, ["EU1"]), {})

    def test_build_profile_design_assignment_single_stage_v2(self) -> None:
        from test_stage3_single_stage_v2_and_r08_modal import _synthetic_single_stage_50_combo_rows

        combo_rows = [
            {**r, "GUID": f"g{i}" if r["Type"] != "None" else "None"}
            for i, r in enumerate(_synthetic_single_stage_50_combo_rows())
        ]
        probe = {
            "table_reads": {
                "Load Case Definitions - Summary": _tbl("Load Case Definitions - Summary", ["Name", "Type", "GUID"], [
                    {"Name": "DL", "Type": "Linear Static", "GUID": "c1"},
                    {"Name": "SDL", "Type": "Linear Static", "GUID": "c2"},
                    {"Name": "WDL", "Type": "Linear Static", "GUID": "c3"},
                    {"Name": "DL_Temel", "Type": "Linear Static", "GUID": "c4"},
                    {"Name": "LL", "Type": "Linear Static", "GUID": "c5"},
                    {"Name": "Snow", "Type": "Linear Static", "GUID": "c6"},
                    {"Name": "Ho", "Type": "Linear Static", "GUID": "c7"},
                    {"Name": "Hd", "Type": "Linear Static", "GUID": "c8"},
                    {"Name": "T", "Type": "Linear Static", "GUID": "c9"},
                    {"Name": "SPECUSTX", "Type": "Response Spectrum", "GUID": "c10"},
                    {"Name": "SPECUSTY", "Type": "Response Spectrum", "GUID": "c11"},
                ]),
                "Load Combination Definitions": _tbl("Load Combination Definitions", ["Name", "Type", "LoadName", "SF", "GUID"], combo_rows),
                "Concrete Frame Design Load Combination Data": _tbl("Concrete Frame Design Load Combination Data", ["ComboName", "ComboType"], []),
                "Load Case Definitions - Linear Static": _tbl("Load Case Definitions - Linear Static", ["Name", "StiffType", "NonlinCase"], [
                    {"Name": nm, "StiffType": "Zero Initial Conditions", "NonlinCase": "None"}
                    for nm in ("DL", "SDL", "WDL", "DL_Temel", "LL", "Snow", "Ho", "Hd", "T")
                ]),
            }
        }
        prof = load_model_profile("ETEX_TBDY2018_SINGLE_STAGE_V2")
        assignment, ref_cases = build_profile_design_assignment(probe, model_profile=prof)
        self.assertEqual(assignment["profile"], "ETEX_TBDY2018_SINGLE_STAGE_V2")
        self.assertEqual(len(assignment["groups"]["ductile"]), 8)
        self.assertEqual(len(assignment["groups"]["gravity"]), 2)
        self.assertEqual(ref_cases, ())

    def test_prepare_etabs_session_forces_set_present_units_when_database_units_differ(self) -> None:
        def _make_sap(present_code: int, db_code: int | None):
            sap = Mock()
            sap.GetModelFilename.return_value = r"C:\tmp\sample.EDB"
            sap.GetModelIsLocked.return_value = True
            sap.GetPresentUnits.return_value = present_code
            sap.GetPresentUnits_2.return_value = (4 if present_code == 6 else 3, 6 if present_code == 6 else 4, 2, 0)
            sap.SetPresentUnits.return_value = 0
            if db_code is None:
                sap.GetDatabaseUnits.side_effect = AttributeError("missing")
            else:
                sap.GetDatabaseUnits.return_value = db_code
            return sap

        sap_db9 = _make_sap(present_code=6, db_code=9)
        _prepare_etabs_session(sap_db9, 1234)
        sap_db9.SetPresentUnits.assert_called_once_with(6)

        sap_db6 = _make_sap(present_code=6, db_code=6)
        _prepare_etabs_session(sap_db6, 1234)
        sap_db6.SetPresentUnits.assert_called_once_with(6)

        sap_none = _make_sap(present_code=6, db_code=None)
        _prepare_etabs_session(sap_none, 1234)
        sap_none.SetPresentUnits.assert_called_once_with(6)

    def test_classify_combinations_single_child_rs_envelope(self) -> None:
        cases = {
            "DL": {"status": "OBSERVED", "case_type": 1},
            "RSX": {"status": "OBSERVED", "case_type": 4},
            "RSY": {"status": "OBSERVED", "case_type": 4},
        }
        combos = {
            "EUX": {"status": "OBSERVED", "operator": 1, "terms": [{"type": 0, "name": "RSX", "factor": 1.0}]},
            "EUY": {"status": "OBSERVED", "operator": 1, "terms": [{"type": 0, "name": "RSY", "factor": 1.0}]},
            "EU1": {"status": "OBSERVED", "operator": 0, "terms": [
                {"type": 0, "name": "DL", "factor": 1.0},
                {"type": 1, "name": "EUX", "factor": 1.0},
                {"type": 1, "name": "EUY", "factor": 0.3},
            ]},
            "MULTI_ENV": {"status": "OBSERVED", "operator": 1, "terms": [
                {"type": 0, "name": "RSX", "factor": 1.0},
                {"type": 0, "name": "RSY", "factor": 1.0},
            ]},
            "PARENT_MULTI": {"status": "OBSERVED", "operator": 0, "terms": [
                {"type": 0, "name": "DL", "factor": 1.0},
                {"type": 1, "name": "MULTI_ENV", "factor": 1.0},
            ]},
            "STATIC_ENV": {"status": "OBSERVED", "operator": 1, "terms": [{"type": 0, "name": "DL", "factor": 1.0}]},
            "PARENT_STATIC": {"status": "OBSERVED", "operator": 0, "terms": [{"type": 1, "name": "STATIC_ENV", "factor": 1.0}]},
            "NEG_ENV": {"status": "OBSERVED", "operator": 1, "terms": [{"type": 0, "name": "RSX", "factor": -1.0}]},
            "PARENT_NEG": {"status": "OBSERVED", "operator": 0, "terms": [{"type": 1, "name": "NEG_ENV", "factor": 1.0}]},
        }
        got = classify_combinations(cases, combos)
        self.assertEqual(got["EUX"]["classification"], "ENVELOPE")
        self.assertEqual(got["EU1"]["classification"], "RESPONSE_SPECTRUM_LINEAR_ADD")
        self.assertEqual(got["PARENT_MULTI"]["classification"], "NON_LINEAR_ADD_ROUTE")
        self.assertEqual(got["PARENT_STATIC"]["classification"], "NON_LINEAR_ADD_ROUTE")
        self.assertEqual(got["PARENT_NEG"]["classification"], "NON_LINEAR_ADD_ROUTE")


if __name__ == "__main__":
    unittest.main()
