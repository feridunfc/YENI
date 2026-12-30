"""Slice 1 reader, V08 bind, and fail-closed preflight tests."""
from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tbdy_next.engineering.analysis_setup import (
    audit_seismic_100_30_combinations,
    normalize_coupling_beam_role,
)
from tbdy_next.preflight_capture import build_preflight_snapshot_from_tables
from tbdy_next.engineering.equivalent_storey_forces import (
    discover_equivalent_static_cases,
    evaluate_native_modal_base_shear_scaling,
    project_native_storey_forces,
)
from tbdy_next.engineering.model_audit_gate import (
    _check_generic_combinations,
    _check_generic_mass_source,
    _check_modal_mass_participation,
    audit_tbdy_model_by_coefficients,
    audit_tbdy_model_preflight,
)
from tbdy_next.engineering.release_gate import evaluate_release_gate
from tbdy_next.etabs_source_gateway_windows import seal
from tbdy_next.preflight_capture import (
    _bind_live_native_v08_scaling,
    _classify_load_patterns,
    _complete_load_pattern_definitions,
    _parse_mass_source,
)
from tbdy_next.project_runner import run_project
from tests.test_faz10a_p0_gates_and_hardening import _clean_summary, _preflight_snap
from tests.test_faz10c_coefficient_audit_and_wall_oracle import _office_generic_snapshot, _valid_curve


def _wrapper_combo_rows() -> list[dict]:
    rows = [
        {"Name": "G", "Type": "Linear Add", "LoadName": "DL", "SF": "1"},
        {"Name": "G", "Type": "None", "LoadName": "SDL", "SF": "1"},
        {"Name": "Q", "Type": "Linear Add", "LoadName": "LL", "SF": "1"},
        {"Name": "GRAV", "Type": "Linear Add", "LoadName": "G", "SF": "1.4"},
        {"Name": "GRAV", "Type": "None", "LoadName": "Q", "SF": "1.6"},
        {"Name": "SPEC_X", "Type": "Envelope", "LoadName": "RSX", "SF": "1"},
        {"Name": "SPEC_Y", "Type": "Envelope", "LoadName": "RSY", "SF": "1"},
        {"Name": "SPEC_XL", "Type": "Envelope", "LoadName": "RSXL", "SF": "1"},
        {"Name": "SPEC_YL", "Type": "Envelope", "LoadName": "RSYL", "SF": "1"},
    ]
    idx = 1
    for sx in (1, -1):
        for sy in (1, -1):
            nm_x = f"COMB_X_{idx}"
            rows.extend([
                {"Name": nm_x, "Type": "Linear Add", "LoadName": "G", "SF": "1"},
                {"Name": nm_x, "Type": "None", "LoadName": "Q", "SF": "1"},
                {"Name": nm_x, "Type": "None", "LoadName": "SPEC_X", "SF": f"{sx}"},
                {"Name": nm_x, "Type": "None", "LoadName": "SPEC_Y", "SF": f"{0.3 * sy:g}"},
            ])
            nm_y = f"COMB_Y_{idx}"
            rows.extend([
                {"Name": nm_y, "Type": "Linear Add", "LoadName": "G", "SF": "1"},
                {"Name": nm_y, "Type": "None", "LoadName": "Q", "SF": "1"},
                {"Name": nm_y, "Type": "None", "LoadName": "SPEC_X", "SF": f"{0.3 * sx:g}"},
                {"Name": nm_y, "Type": "None", "LoadName": "SPEC_Y", "SF": f"{sy}"},
            ])
            nm_xl = f"COMB_XL_{idx}"
            rows.extend([
                {"Name": nm_xl, "Type": "Linear Add", "LoadName": "G", "SF": "1"},
                {"Name": nm_xl, "Type": "None", "LoadName": "Q", "SF": "1"},
                {"Name": nm_xl, "Type": "None", "LoadName": "SPEC_XL", "SF": f"{sx}"},
                {"Name": nm_xl, "Type": "None", "LoadName": "SPEC_YL", "SF": f"{0.3 * sy:g}"},
            ])
            nm_yl = f"COMB_YL_{idx}"
            rows.extend([
                {"Name": nm_yl, "Type": "Linear Add", "LoadName": "G", "SF": "1"},
                {"Name": nm_yl, "Type": "None", "LoadName": "Q", "SF": "1"},
                {"Name": nm_yl, "Type": "None", "LoadName": "SPEC_XL", "SF": f"{0.3 * sx:g}"},
                {"Name": nm_yl, "Type": "None", "LoadName": "SPEC_YL", "SF": f"{sy}"},
            ])
            idx += 1
    rows.extend([
        {"Name": "COMB_X_09G", "Type": "Linear Add", "LoadName": "G", "SF": "0.9"},
        {"Name": "COMB_X_09G", "Type": "None", "LoadName": "SPEC_X", "SF": "1"},
        {"Name": "COMB_X_09G", "Type": "None", "LoadName": "SPEC_Y", "SF": "0.3"},
        {"Name": "COMB_Y_09G", "Type": "Linear Add", "LoadName": "G", "SF": "0.9"},
        {"Name": "COMB_Y_09G", "Type": "None", "LoadName": "SPEC_X", "SF": "0.3"},
        {"Name": "COMB_Y_09G", "Type": "None", "LoadName": "SPEC_Y", "SF": "1"},
        {"Name": "COMB_XL_09G", "Type": "Linear Add", "LoadName": "G", "SF": "0.9"},
        {"Name": "COMB_XL_09G", "Type": "None", "LoadName": "SPEC_XL", "SF": "1"},
        {"Name": "COMB_XL_09G", "Type": "None", "LoadName": "SPEC_YL", "SF": "0.3"},
        {"Name": "COMB_YL_09G", "Type": "Linear Add", "LoadName": "G", "SF": "0.9"},
        {"Name": "COMB_YL_09G", "Type": "None", "LoadName": "SPEC_XL", "SF": "0.3"},
        {"Name": "COMB_YL_09G", "Type": "None", "LoadName": "SPEC_YL", "SF": "1"},
    ])
    return rows


def _native_packet() -> dict:
    capture = seal({
        "status": "CAPTURED",
        "model_locked": True,
        "model_units_code": 6,
        "selection_restored": True,
        "case_selection_during": ["~StaticRSX", "~StaticRSY", "RSX", "RSY"],
        "table_reads": {
            "Base Reactions": {
                "table_key": "Base Reactions",
                "status": "CAPTURED",
                "row_count": 4,
                "field_metadata": {"status": "OK", "units_by_field": {"FX": "kN", "FY": "kN"}},
                "rows": [
                    {"OutputCase": "~StaticRSX", "CaseType": "LinStatic", "StepType": "Static", "FX": "-1000", "FY": "0"},
                    {"OutputCase": "~StaticRSY", "CaseType": "LinStatic", "StepType": "Static", "FX": "0", "FY": "-1100"},
                    {"OutputCase": "RSX", "CaseType": "LinRespSpec", "StepType": "Max", "FX": "950", "FY": "100"},
                    {"OutputCase": "RSY", "CaseType": "LinRespSpec", "StepType": "Max", "FX": "80", "FY": "980"},
                ],
            },
            "Story Forces": {
                "table_key": "Story Forces",
                "status": "CAPTURED",
                "row_count": 4,
                "field_metadata": {"status": "OK", "units_by_field": {"VX": "kN", "VY": "kN"}},
                "rows": [
                    {"OutputCase": "~StaticRSX", "CaseType": "LinStatic", "Location": "Bottom", "Story": "S1", "VX": "1000", "VY": "0"},
                    {"OutputCase": "~StaticRSX", "CaseType": "LinStatic", "Location": "Bottom", "Story": "S2", "VX": "400", "VY": "0"},
                    {"OutputCase": "~StaticRSY", "CaseType": "LinStatic", "Location": "Bottom", "Story": "S1", "VX": "0", "VY": "1100"},
                    {"OutputCase": "~StaticRSY", "CaseType": "LinStatic", "Location": "Bottom", "Story": "S2", "VX": "0", "VY": "450"},
                ],
            },
            "Load Case Definitions - Response Spectrum": {
                "table_key": "Load Case Definitions - Response Spectrum",
                "status": "CAPTURED",
                "row_count": 2,
                "rows": [
                    {"Name": "RSX", "LoadName": "U1", "TransAccSF": "1.0"},
                    {"Name": "RSY", "LoadName": "U2", "TransAccSF": "1.0"},
                ],
            },
        },
    })
    return seal({
        "generation": {"edb_sha256": "a" * 64, "export_sha256": "b" * 64, "solver_log_sha256": "c" * 64},
        "solved_cases": ["~StaticRSX", "~StaticRSY", "RSX", "RSY"],
        "combinations_restored": True,
        "capture": capture,
    })


class Slice1ReaderAndV08Tests(unittest.TestCase):
    def test_envelope_wrappers_flatten_and_zero_denominator_cannot_pass(self) -> None:
        rows = _wrapper_combo_rows()
        opened = audit_seismic_100_30_combinations(
            rows, spectrum_x="RSX", spectrum_y="RSY", require_unit_or_d_major=True, require_four_signs=True,
        )
        self.assertEqual(opened["status"], "EXACT_100_30_VERIFIED")
        self.assertGreater(opened["evaluated_seismic_combos"], 0)
        self.assertTrue(opened["flattened_seismic_combos"])
        self.assertEqual(opened["flattened_seismic_combos"][0]["opened_x"], "RSX")

        bare = [
            {"Name": "C1", "Type": "Linear Add", "LoadName": "SPEC_X", "SF": "1"},
            {"Name": "C1", "Type": "None", "LoadName": "SPEC_Y", "SF": "0.3"},
        ]
        closed = audit_seismic_100_30_combinations(bare, spectrum_x="RSX", spectrum_y="RSY")
        self.assertEqual(closed["status"], "NO_ORTHOGONAL_SEISMIC_COMBOS")
        self.assertEqual(closed["evaluated_seismic_combos"], 0)

        snap = _office_generic_snapshot()
        snap["preflight_inputs"]["combination_rows"] = bare
        res = audit_tbdy_model_by_coefficients(snap, sds=1.0, occupancy_class="office")
        combo = next(c for c in res["checks"] if c["id"] == "combination_coefficients")
        self.assertEqual(combo["status"], "FAIL")
        self.assertNotEqual(res["gate_decision"], "QUALIFIED_FOR_CALCULATION")

    def test_two_stage_pairs_are_audited_separately(self) -> None:
        snap = _office_generic_snapshot()
        snap["preflight_inputs"]["spectrum_definitions"] = {
            "RSXL": {"axis": "U1", "function": "F", "sf": 1.0, "eccen_ratio": 0.05, "curve_points": _valid_curve(), "modal_case": "ModalLower"},
            "RSYL": {"axis": "U2", "function": "F", "sf": 1.0, "eccen_ratio": 0.05, "curve_points": _valid_curve(), "modal_case": "ModalLower"},
            "RSX": {"axis": "U1", "function": "F", "sf": 1.0, "eccen_ratio": 0.05, "curve_points": _valid_curve(), "modal_case": "ModalUpper"},
            "RSY": {"axis": "U2", "function": "F", "sf": 1.0, "eccen_ratio": 0.05, "curve_points": _valid_curve(), "modal_case": "ModalUpper"},
        }
        snap["preflight_inputs"]["combination_rows"] = _wrapper_combo_rows()
        snap["preflight_inputs"]["dead_patterns"] = ["DL", "SDL"]
        snap["preflight_inputs"]["live_patterns"] = ["LL"]
        snap["preflight_inputs"].pop("vertical_seismic_case", None)
        snap["preflight_inputs"].pop("sds", None)
        chk = _check_generic_combinations(snap, spec_x="RSXL", spec_y="RSYL")
        self.assertEqual(chk["status"], "PASS")
        self.assertEqual(len(chk["details"]["spectrum_pairs"]), 2)
        self.assertTrue(chk["details"]["gravity_1_4g_1_6q_present"])

    def test_mass_reader_uses_multiplier_and_holds_without_pattern_definitions(self) -> None:
        parsed = _parse_mass_source(
            [
                {"Name": "MS", "IsDefault": "Yes", "SourceSelf": "Yes", "SourceLoads": "Yes", "LoadPattern": "DL", "Multiplier": 1.0},
                {"Name": "MS", "IsDefault": "Yes", "SourceSelf": "Yes", "SourceLoads": "Yes", "LoadPattern": "LL", "Multiplier": 0.3},
            ],
            ["DL"],
            [],
            [],
            load_pattern_rows=[{"Name": "DL", "Type": "Dead"}, {"Name": "LL", "Type": "Other"}],
        )
        self.assertEqual(parsed["live_factor"], 0.3)
        self.assertEqual(parsed["live_pattern_factors"]["LL"], 0.3)

        missing = _parse_mass_source(
            [
                {"Name": "MS", "IsDefault": "Yes", "SourceSelf": "Yes", "SourceLoads": "Yes", "LoadPattern": "LL", "Multiplier": 0.3},
            ],
            [],
            [],
            [],
            load_pattern_rows=[],
        )
        self.assertTrue(missing["load_pattern_definitions_missing"])
        hold = _check_generic_mass_source({
            "preflight_inputs": {
                "load_pattern_definitions_present": False,
                "mass_source": {**missing, "dead_factor": 1.0, "live_factor": None},
            }
        })
        self.assertEqual(hold["status"], "HOLD")
        self.assertIn("LOAD_PATTERN_DEFINITIONS_MISSING", hold["reasons"])

        class _Patterns:
            def GetNameList(self):
                return (3, ["DL", "LL", "SDL"], 0)

            def GetLoadType(self, name):
                return ({"DL": 1, "LL": 3, "SDL": 2}[name], 0)

            def GetSelfWTMultiplier(self, name):
                return ({"DL": 1.0, "LL": 0.0, "SDL": 0.0}[name], 0)

        class _Sap:
            LoadPatterns = _Patterns()

        merged = _complete_load_pattern_definitions(
            _Sap(),
            [{"Name": "~AutoX", "Type": "Other", "SelfWtMult": "0"}],
        )
        dead, live = _classify_load_patterns(merged)
        self.assertEqual(dead, ["DL", "SDL"])
        self.assertEqual(live, ["LL"])

        class _NamesOnly:
            def GetNameList(self):
                return (2, ["DL", "LL"], 0)

        class _SapNamesOnly:
            LoadPatterns = _NamesOnly()

        self.assertEqual(_complete_load_pattern_definitions(_SapNamesOnly(), []), [])
        snap = _office_generic_snapshot()
        snap["preflight_inputs"]["combination_rows"] = [
            {"Name": "G", "Type": "Linear Add", "LoadName": "DL", "SF": "1"},
            {"Name": "G", "Type": "None", "LoadName": "SDL", "SF": "1"},
            {"Name": "Q", "Type": "Linear Add", "LoadName": "LL", "SF": "1"},
            {"Name": "DSG2", "Type": "Linear Add", "LoadName": "G", "SF": "1.4"},
            {"Name": "DSG2", "Type": "None", "LoadName": "Q", "SF": "1.6"},
            *snap["preflight_inputs"]["combination_rows"],
        ]
        snap["preflight_inputs"]["dead_patterns"] = dead
        snap["preflight_inputs"]["live_patterns"] = live
        chk = _check_generic_combinations(snap, spec_x="RSX", spec_y="RSY")
        self.assertTrue(chk["details"]["gravity_1_4g_1_6q_present"])

    def test_equivalent_static_discovery_and_native_v08(self) -> None:
        discovered = discover_equivalent_static_cases(
            ["RSX", "RSY", "~StaticRSX", "~Static+EccRSX", "~StaticRSY"],
            ["RSX", "RSY"],
        )
        self.assertEqual(discovered, ("~StaticRSX", "~StaticRSY"))
        packet = _native_packet()
        forces = project_native_storey_forces(packet, spectrum_cases=("RSX", "RSY"))
        self.assertIsNotNone(forces)
        self.assertEqual(forces["directions"][0]["equivalent_base_shear_kn"], "1000")
        self.assertTrue(any(row.get("etabs_fi_kn") is not None for row in forces["directions"][0]["rows"]))
        scaling = evaluate_native_modal_base_shear_scaling(packet, forces)
        self.assertIsNotNone(scaling)
        self.assertEqual(scaling["governing_gamma_e"], "0.90")
        self.assertEqual(scaling["evaluated_directions"], 2)
        self.assertIsNotNone(scaling["beta_x"])
        self.assertIsNotNone(scaling["beta_y"])
        self.assertEqual(scaling["directions"][0]["static_case"], "~StaticRSX")
        self.assertEqual(scaling["directions"][1]["static_case"], "~StaticRSY")

    def test_native_v07_v08_accept_captured_named_static_cases(self) -> None:
        capture = seal({
            "status": "CAPTURED",
            "model_locked": True,
            "model_units_code": 6,
            "selection_restored": True,
            "case_selection_during": ["LC_EQX", "LC_EQY", "RSX", "RSY"],
            "table_reads": {
                "Base Reactions": {
                    "table_key": "Base Reactions",
                    "status": "CAPTURED",
                    "row_count": 4,
                    "field_metadata": {"status": "OK", "units_by_field": {"FX": "kN", "FY": "kN"}},
                    "rows": [
                        {"OutputCase": "LC_EQX", "CaseType": "LinStatic", "StepType": "None", "FX": "-1500", "FY": "0"},
                        {"OutputCase": "LC_EQY", "CaseType": "LinStatic", "StepType": "None", "FX": "0", "FY": "-1600"},
                        {"OutputCase": "RSX", "CaseType": "LinRespSpec", "StepType": "Max", "FX": "1400", "FY": "100"},
                        {"OutputCase": "RSY", "CaseType": "LinRespSpec", "StepType": "Max", "FX": "80", "FY": "1500"},
                    ],
                },
                "Story Forces": {
                    "table_key": "Story Forces",
                    "status": "CAPTURED",
                    "row_count": 2,
                    "field_metadata": {"status": "OK", "units_by_field": {"VX": "kN", "VY": "kN"}},
                    "rows": [
                        {"OutputCase": "LC_EQX", "CaseType": "LinStatic", "Location": "Bottom", "Story": "S1", "VX": "1500", "VY": "0"},
                        {"OutputCase": "LC_EQY", "CaseType": "LinStatic", "Location": "Bottom", "Story": "S1", "VX": "0", "VY": "1600"},
                    ],
                },
                "Load Case Definitions - Response Spectrum": {
                    "table_key": "Load Case Definitions - Response Spectrum",
                    "status": "CAPTURED",
                    "row_count": 2,
                    "rows": [
                        {"Name": "RSX", "LoadName": "U1", "TransAccSF": "1.0"},
                        {"Name": "RSY", "LoadName": "U2", "TransAccSF": "1.0"},
                    ],
                },
            },
        })
        packet = seal({
            "generation": {"edb_sha256": "a" * 64, "export_sha256": "b" * 64, "solver_log_sha256": "c" * 64},
            "solved_cases": ["RSX", "RSY", "LC_EQX", "LC_EQY"],
            "combinations_restored": True,
            "capture": capture,
        })
        self.assertEqual(discover_equivalent_static_cases(packet["solved_cases"], ["RSX", "RSY"]), ())
        forces = project_native_storey_forces(packet)
        self.assertIsNotNone(forces)
        self.assertEqual({row["case"] for row in forces["directions"]}, {"LC_EQX", "LC_EQY"})
        scaling = evaluate_native_modal_base_shear_scaling(packet, forces)
        self.assertIsNotNone(scaling)
        self.assertEqual(scaling["evaluated_directions"], 2)
        paired = {(row["modal_case"], row["static_case"], row["axis"]) for row in scaling["directions"]}
        self.assertEqual(paired, {("RSX", "LC_EQX", "X"), ("RSY", "LC_EQY", "Y")})
        from tbdy_next.reporting_tables import _equivalent_storey_tables
        tables = _equivalent_storey_tables(forces)
        self.assertEqual(len(tables["equivalent_storey_force_table"]["rows"]), 2)
        self.assertIn("NATIVE_EQUIVALENT_STATIC_TABLES", tables["equivalent_storey_force_table"]["note"])

    def test_two_stage_v08_pairs_each_spectrum_with_its_own_static_case(self) -> None:
        capture = seal({
            "status": "CAPTURED",
            "model_locked": True,
            "model_units_code": 6,
            "selection_restored": True,
            "case_selection_during": [
                "~StaticLOWERX", "~StaticLOWERY", "~StaticUPPERX", "~StaticUPPERY",
                "LOWERX", "LOWERY", "UPPERX", "UPPERY",
            ],
            "table_reads": {
                "Base Reactions": {
                    "table_key": "Base Reactions",
                    "status": "CAPTURED",
                    "row_count": 8,
                    "field_metadata": {"status": "OK", "units_by_field": {"FX": "kN", "FY": "kN"}},
                    "rows": [
                        {"OutputCase": "~StaticUPPERX", "CaseType": "LinStatic", "StepType": "Static", "FX": "-3000", "FY": "0"},
                        {"OutputCase": "~StaticUPPERY", "CaseType": "LinStatic", "StepType": "Static", "FX": "0", "FY": "-3800"},
                        {"OutputCase": "~StaticLOWERX", "CaseType": "LinStatic", "StepType": "Static", "FX": "-3047", "FY": "0"},
                        {"OutputCase": "~StaticLOWERY", "CaseType": "LinStatic", "StepType": "Static", "FX": "0", "FY": "-3127"},
                        {"OutputCase": "UPPERX", "CaseType": "LinRespSpec", "StepType": "Max", "FX": "3788", "FY": "100"},
                        {"OutputCase": "UPPERY", "CaseType": "LinRespSpec", "StepType": "Max", "FX": "80", "FY": "4297"},
                        {"OutputCase": "LOWERX", "CaseType": "LinRespSpec", "StepType": "Max", "FX": "3047", "FY": "90"},
                        {"OutputCase": "LOWERY", "CaseType": "LinRespSpec", "StepType": "Max", "FX": "70", "FY": "3127"},
                    ],
                },
                "Story Forces": {
                    "table_key": "Story Forces",
                    "status": "CAPTURED",
                    "row_count": 4,
                    "field_metadata": {"status": "OK", "units_by_field": {"VX": "kN", "VY": "kN"}},
                    "rows": [
                        {"OutputCase": "~StaticUPPERX", "CaseType": "LinStatic", "Location": "Bottom", "Story": "S1", "VX": "3000", "VY": "0"},
                        {"OutputCase": "~StaticUPPERY", "CaseType": "LinStatic", "Location": "Bottom", "Story": "S1", "VX": "0", "VY": "3800"},
                        {"OutputCase": "~StaticLOWERX", "CaseType": "LinStatic", "Location": "Bottom", "Story": "S1", "VX": "3047", "VY": "0"},
                        {"OutputCase": "~StaticLOWERY", "CaseType": "LinStatic", "Location": "Bottom", "Story": "S1", "VX": "0", "VY": "3127"},
                    ],
                },
                "Load Case Definitions - Response Spectrum": {
                    "table_key": "Load Case Definitions - Response Spectrum",
                    "status": "CAPTURED",
                    "row_count": 4,
                    "rows": [
                        {"Name": "LOWERX", "LoadName": "U1", "TransAccSF": "1.0"},
                        {"Name": "LOWERY", "LoadName": "U2", "TransAccSF": "1.0"},
                        {"Name": "UPPERX", "LoadName": "U1", "TransAccSF": "1.0"},
                        {"Name": "UPPERY", "LoadName": "U2", "TransAccSF": "1.0"},
                    ],
                },
            },
        })
        packet = seal({
            "generation": {"edb_sha256": "a" * 64, "export_sha256": "b" * 64, "solver_log_sha256": "c" * 64},
            "solved_cases": [
                "~StaticLOWERX", "~StaticLOWERY", "~StaticUPPERX", "~StaticUPPERY",
                "LOWERX", "LOWERY", "UPPERX", "UPPERY",
            ],
            "combinations_restored": True,
            "capture": capture,
        })
        forces = project_native_storey_forces(
            packet, spectrum_cases=("LOWERX", "LOWERY", "UPPERX", "UPPERY"),
        )
        scaling = evaluate_native_modal_base_shear_scaling(packet, forces)
        self.assertIsNotNone(scaling)
        self.assertEqual(scaling["evaluated_directions"], 4)
        self.assertEqual(scaling["expected_directions"], 4)
        paired = {(row["modal_case"], row["static_case"], row["axis"]) for row in scaling["directions"]}
        self.assertEqual(paired, {
            ("LOWERX", "~StaticLOWERX", "X"),
            ("LOWERY", "~StaticLOWERY", "Y"),
            ("UPPERX", "~StaticUPPERX", "X"),
            ("UPPERY", "~StaticUPPERY", "Y"),
        })
        # Independent Eq. 4.31: each correctly paired ratio is 1.0, so beta stays 1.
        # Mixing LOWERY modal 3127 with UPPERY static 3800 would have required scaling.
        self.assertEqual(scaling["beta_x"], "1")
        self.assertEqual(scaling["beta_y"], "1")
        self.assertEqual(scaling["status"], "WITHIN_LIMIT")
        mixed_ratio = 3127 / 3800
        self.assertLess(mixed_ratio, 0.90)

    def test_g4_holds_without_v08_and_runner_blocks_missing_preflight(self) -> None:
        summary = _clean_summary()
        summary["global_behavior"].pop("modal_base_shear_scaling")
        g4 = next(g for g in evaluate_release_gate(summary)["gates"] if g["id"] == "G4_GLOBAL_SEISMIC_STABILITY")
        self.assertEqual(g4["status"], "HOLD")
        self.assertIn("V08_BETA_MISSING", g4["reasons"])

        with TemporaryDirectory() as tmp:
            src = Path(tmp) / "input.source"
            src.write_text(json.dumps({"model_profile": "ETEX_TBDY2018_SINGLE_STAGE_V2"}), encoding="utf-8")
            rc, payload = run_project(source_path=src, out_dir=Path(tmp) / "out")
            self.assertEqual(rc, 2)
            self.assertEqual(payload["status"], "PREFLIGHT_BLOCKED")

    def test_two_modal_cases_require_separate_95_percent(self) -> None:
        snap = {
            "preflight_inputs": {
                "defined_case_names": ["ModalUpper", "ModalLower", "RSX"],
                "modal_participation": {"ux_cumulative": 0.96, "uy_cumulative": 0.97},
            }
        }
        chk = _check_modal_mass_participation(snap)
        self.assertEqual(chk["status"], "FAIL")
        self.assertIn("TBDY_4_8_5_TWO_STAGE_BASEMENT_MODAL_SEPARATION_REQUIRED", chk["reasons"])

        ok = {
            "preflight_inputs": {
                "defined_case_names": ["ModalUpper", "ModalLower"],
                "modal_participation": {
                    "two_stage_required": True,
                    "by_case": {
                        "ModalUpper": {"ux_cumulative": 0.96, "uy_cumulative": 0.97},
                        "ModalLower": {"ux_cumulative": 0.95, "uy_cumulative": 0.96},
                    },
                },
            }
        }
        self.assertEqual(_check_modal_mass_participation(ok)["status"], "PASS")

    def test_mode_b_combination_book_rejects_zero_evaluated(self) -> None:
        snap = _preflight_snap()
        snap["preflight_inputs"]["combination_rows"] = [
            {"Name": "C1", "Type": "Linear Add", "LoadName": "G", "SF": "1.4"},
        ]
        res = audit_tbdy_model_preflight(snap)
        book = next(c for c in res["checks"] if c["id"] == "combination_book")
        self.assertEqual(book["status"], "FAIL")
        self.assertTrue(any("NO_ORTHOGONAL" in r for r in book["reasons"]))

    def test_live_v08_bind_records_beta_and_missing_tables_stay_pending(self) -> None:
        class _MissingTablesSap:
            DatabaseTables = object()

            def GetModelIsLocked(self):
                return True

            def GetPresentUnits(self):
                return 6

            def GetModelFilename(self, _full=True):
                return "model.EDB"

        self.assertIsNone(
            _bind_live_native_v08_scaling(
                _MissingTablesSap(),
                ["RSX", "RSY"],
                [{"Name": "RSX", "LoadName": "U1"}, {"Name": "RSY", "LoadName": "U2"}],
            )
        )
        snap = _office_generic_snapshot()
        snap["preflight_inputs"]["base_shear_scaling"] = {
            "beta_x": "1",
            "beta_y": "1",
            "governing_gamma_e": "0.90",
            "status": "WITHIN_LIMIT",
        }
        res = audit_tbdy_model_by_coefficients(snap, sds=1.0, occupancy_class="office")
        spectrum = next(c for c in res["checks"] if c["id"] == "spectrum_axis_and_scaling")
        self.assertNotIn("BETA_SCALING_PENDING_V08", spectrum["reasons"])
        self.assertEqual(spectrum["details"]["beta_x"], "1")
        self.assertEqual(spectrum["details"]["governing_gamma_e"], "0.90")

    def test_wall_to_wall_beams_are_not_auto_coupling_and_role_none_keeps_0_35(self) -> None:
        self.assertEqual(normalize_coupling_beam_role("none"), "NONE")
        self.assertEqual(normalize_coupling_beam_role("present"), "PRESENT")
        snap = build_preflight_snapshot_from_tables(
            load_patterns=["DL", "LL"],
            load_cases=["Modal", "RSX", "RSY"],
            stories_rows=[{"Story": "S1", "Height": "3.0"}],
            tower_rows=[{"BSName": "Base"}],
            spectrum_def_rows=[
                {"Name": "RSX", "LoadName": "U1", "Function": "F1", "TransAccSF": "9.81", "ModalCase": "Modal"},
                {"Name": "RSY", "LoadName": "U2", "Function": "F1", "TransAccSF": "9.81", "ModalCase": "Modal"},
            ],
            combo_rows=[{"Name": "COMB1", "Type": "Linear Add", "LoadName": "DL", "SF": "1.4"}],
            section_summary_rows=[
                {"Name": "C50", "Shape": "Concrete Rectangular", "I2Mod": "0.70", "I3Mod": "0.70"},
                {"Name": "B30", "Shape": "Concrete Rectangular", "I2Mod": "0.35", "I3Mod": "0.35"},
            ],
            rect_section_rows=[
                {"Name": "C50", "DesignType": "Column"},
                {"Name": "B30", "DesignType": "Beam"},
            ],
            section_assignment_rows=[
                {"UniqueName": "1", "SectProp": "C50"},
                {"UniqueName": "2", "SectProp": "B30"},
            ],
            column_connectivity_rows=[{"UniqueName": "1"}],
            beam_connectivity_rows=[{"UniqueName": "2", "UniquePtI": "P2", "UniquePtJ": "P3"}],
            wall_connectivity_rows=[
                {"UniqueName": "W1", "UniquePt1": "P1", "UniquePt2": "P2", "UniquePt3": "P2T", "UniquePt4": "P1T"},
                {"UniqueName": "W2", "UniquePt1": "P3", "UniquePt2": "P4", "UniquePt3": "P4T", "UniquePt4": "P3T"},
            ],
            point_coordinates_rows=[
                {"UniqueName": "P1", "X": "0", "Y": "0", "Z": "3"},
                {"UniqueName": "P2", "X": "2", "Y": "0", "Z": "3"},
                {"UniqueName": "P1T", "X": "0", "Y": "0", "Z": "6"},
                {"UniqueName": "P2T", "X": "2", "Y": "0", "Z": "6"},
                {"UniqueName": "P3", "X": "3.5", "Y": "0", "Z": "3"},
                {"UniqueName": "P4", "X": "5.5", "Y": "0", "Z": "3"},
                {"UniqueName": "P3T", "X": "3.5", "Y": "0", "Z": "6"},
                {"UniqueName": "P4T", "X": "5.5", "Y": "0", "Z": "6"},
            ],
            wall_property_rows=[{"Name": "SW_30"}],
            slab_property_rows=[{"Name": "SL_15"}],
            area_assignment_rows=[
                {"UniqueName": "A1", "SectProp": "SW_30"},
                {"UniqueName": "A2", "SectProp": "SL_15"},
            ],
            area_modifiers_by_name={
                "SW_30": [0.50, 0.50, 0.50, 0.25, 0.25, 0.25],
                "SL_15": [0.25, 0.25, 0.25, 0.25, 0.25, 0.25],
            },
            coupling_beam_role="none",
        )
        pre = snap["preflight_inputs"]
        self.assertEqual(pre.get("wall_to_wall_beam_uids"), ["2"])
        self.assertNotIn("coupling_beam_uids", pre)
        self.assertEqual(pre.get("coupling_beam_role"), "none")
        modifiers = next(
            c for c in audit_tbdy_model_by_coefficients(snap, sds=1.0)["checks"]
            if c["id"] == "cracked_section_modifiers"
        )
        self.assertEqual(modifiers["status"], "PASS")
        self.assertEqual(modifiers["details"]["coupling_beam_role"], "NONE")
        self.assertEqual(modifiers["details"]["coupling_beam_section_count"], 0)
        self.assertTrue(modifiers["details"]["all_beams_match_0_35"])

    def test_complete_load_pattern_definitions_maps_extended_csi_types_and_fails_closed(self) -> None:
        expected = {
            "LC_T": (10, "Temperature"),
            "LC_NOT": (12, "Notional"),
            "LC_H": (20, "Horizontal Earth Pressure"),
            "LC_QD": (61, "Quake Drift"),
        }

        class _ExtendedPatterns:
            def __init__(self, mapping: dict[str, int]) -> None:
                self._mapping = mapping

            def GetNameList(self):
                names = list(self._mapping)
                return (len(names), names, 0)

            def GetLoadType(self, name):
                return (self._mapping[name], 0)

            def GetSelfWTMultiplier(self, _name):
                return (0.0, 0)

        class _Sap:
            def __init__(self, mapping: dict[str, int]) -> None:
                self.LoadPatterns = _ExtendedPatterns(mapping)

        rows = _complete_load_pattern_definitions(
            _Sap({name: code for name, (code, _) in expected.items()}),
            [],
        )
        by_name = {row["Name"]: row for row in rows}
        for name, (_, label) in expected.items():
            self.assertEqual(by_name[name]["Type"], label)
            self.assertEqual(by_name[name]["SelfWtMult"], 0.0)

        with self.assertRaisesRegex(RuntimeError, r"^LOAD_PATTERN_TYPE_UNKNOWN:LC_UNK:999$"):
            _complete_load_pattern_definitions(_Sap({"LC_UNK": 999}), [])
