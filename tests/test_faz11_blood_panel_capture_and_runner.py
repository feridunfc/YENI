"""Faz 11 tests: live blood-panel biomarkers, diagnostic panel, coefficient CLI & generic runner."""
from __future__ import annotations

from contextlib import redirect_stdout
from copy import deepcopy
from decimal import Decimal, localcontext
import inspect
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from tbdy_next import cli
from tbdy_next.base_shear_screening import review_base_shear_screening
from tbdy_next.engineering import g2_contract
from tbdy_next.engineering.model_audit_gate import (
    GENERIC_MODE,
    GENERIC_PROFILE_ID,
    audit_tbdy_model_by_coefficients,
)
from tbdy_next.engineering.preflight_diagnostics import build_diagnostic_panel
from tbdy_next.preflight_capture import (
    build_preflight_snapshot_from_tables,
    capture_live_preflight_snapshot,
    capture_preflight_on_sap,
)
from tbdy_next.project_runner import run_project
from tbdy_next.reporting import render_preflight_audit_html
from tbdy_next.spectrum_reconstruction import (
    SOURCE_ONLY,
    review_spectrum_reconstruction,
)


def _check_map(audit: dict) -> dict[str, dict]:
    return {c["id"]: c for c in audit["checks"]}


def _valid_generic_combos(
    spec_x: str = "EQ_SPEC_X",
    spec_y: str = "EQ_SPEC_Y",
    *,
    dead: str = "G_SELF",
    live: str = "Q_LIVE",
) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = [
        {"Name": "GRAV_ULS", "Type": "Linear Add", "LoadName": dead, "SF": "1.4"},
        {"Name": "GRAV_ULS", "Type": "None", "LoadName": live, "SF": "1.6"},
    ]
    idx = 1
    for sx in (1, -1):
        for sy in (1, -1):
            nm_x = f"SEIS_X_{idx}"
            rows.append({"Name": nm_x, "Type": "Linear Add", "LoadName": dead, "SF": "1"})
            rows.append({"Name": nm_x, "Type": "None", "LoadName": live, "SF": "1"})
            rows.append({"Name": nm_x, "Type": "None", "LoadName": spec_x, "SF": f"{sx}"})
            rows.append({"Name": nm_x, "Type": "None", "LoadName": spec_y, "SF": f"{0.3 * sy:g}"})
            nm_y = f"SEIS_Y_{idx}"
            rows.append({"Name": nm_y, "Type": "Linear Add", "LoadName": dead, "SF": "1"})
            rows.append({"Name": nm_y, "Type": "None", "LoadName": live, "SF": "1"})
            rows.append({"Name": nm_y, "Type": "None", "LoadName": spec_x, "SF": f"{0.3 * sx:g}"})
            rows.append({"Name": nm_y, "Type": "None", "LoadName": spec_y, "SF": f"{sy}"})
            idx += 1
    rows.extend([
        {"Name": "SEIS_X_09G", "Type": "Linear Add", "LoadName": dead, "SF": "0.9"},
        {"Name": "SEIS_X_09G", "Type": "None", "LoadName": spec_x, "SF": "1"},
        {"Name": "SEIS_X_09G", "Type": "None", "LoadName": spec_y, "SF": "0.3"},
        {"Name": "SEIS_Y_09G", "Type": "Linear Add", "LoadName": dead, "SF": "0.9"},
        {"Name": "SEIS_Y_09G", "Type": "None", "LoadName": spec_x, "SF": "0.3"},
        {"Name": "SEIS_Y_09G", "Type": "None", "LoadName": spec_y, "SF": "1"},
    ])
    return rows


def _base_table_kwargs() -> dict:
    return {
        "load_patterns": ["G_SELF", "Q_LIVE"],
        "load_cases": ["G_SELF", "Q_LIVE", "Modal_Off", "EQ_SPEC_X", "EQ_SPEC_Y"],
        "load_pattern_rows": [
            {"Name": "G_SELF", "Type": "Dead"},
            {"Name": "Q_LIVE", "Type": "Live"},
        ],
        "mass_source_rows": [
            {
                "Name": "OfficeMass",
                "IsDefault": "Yes",
                "SourceSelf": "Yes",
                "SourceLoads": "Yes",
                "LoadPattern": "Q_LIVE",
                "Multiplier": "0.3",
            }
        ],
        "stories_rows": [{"Story": "STORY_1", "Height": "3.0"}],
        "tower_rows": [{"BSName": "FOUNDATION"}],
        "spectrum_def_rows": [
            {
                "Name": "EQ_SPEC_X",
                "LoadName": "U1",
                "Function": "DD2_FUNC",
                "TransAccSF": "9.81",
                "EccenRatio": "0.05",
                "ModalCase": "Modal_Off",
            },
            {
                "Name": "EQ_SPEC_Y",
                "LoadName": "U2",
                "Function": "DD2_FUNC",
                "TransAccSF": "9.81",
                "EccenRatio": "0.05",
                "ModalCase": "Modal_Off",
            },
        ],
        "spectrum_function_rows": [
            {"Name": "DD2_FUNC", "Period": "0.0", "Value": "0.40", "SDS": "1.0", "SD1": "0.45", "R": "1.0"},
            {"Name": "DD2_FUNC", "Period": "0.1", "Value": "1.00"},
            {"Name": "DD2_FUNC", "Period": "0.4", "Value": "1.00"},
            {"Name": "DD2_FUNC", "Period": "1.0", "Value": "0.45"},
        ],
        "combo_rows": _valid_generic_combos(),
        "section_summary_rows": [
            {"Name": "COL_50x50", "Shape": "Concrete Rectangular", "I2Mod": "0.70", "I3Mod": "0.70", "AMod": "1.0", "JMod": "1.0"},
            {"Name": "BM_30x60", "Shape": "Concrete Rectangular", "I2Mod": "0.35", "I3Mod": "0.35", "AMod": "1.0", "JMod": "1.0"},
        ],
        "rect_section_rows": [],
        "section_assignment_rows": [
            {"UniqueName": "1", "SectProp": "COL_50x50"},
            {"UniqueName": "2", "SectProp": "BM_30x60"},
        ],
        "column_connectivity_rows": [{"UniqueName": "1"}],
        "beam_connectivity_rows": [{"UniqueName": "2"}],
        "wall_property_rows": [{"Name": "SW_30"}],
        "slab_property_rows": [{"Name": "SL_15"}],
        "area_assignment_rows": [
            {"UniqueName": "A1", "SectProp": "SW_30"},
            {"UniqueName": "A2", "SectProp": "SL_15"},
        ],
        "area_modifiers_by_name": {
            "SW_30": [0.50, 0.50, 0.50, 0.25, 0.25, 0.25],
            "SL_15": [0.25, 0.25, 0.25, 0.25, 0.25, 0.25],
        },
        "modal_mass_rows": [{"Case": "Modal_Off", "SumUX": "0.97", "SumUY": "0.96"}],
        "active_modal_case": "Modal_Off",
        "model_locked": True,
        "units": 6,
        "generation_proof": {
            "status": "SINGLE_SESSION_GENERATION_PROVEN",
            "analysis_generation_proven": True,
        },
        "base_shear_scaling": {"beta_x": 1.0, "beta_y": 1.0},
        "model_profile": GENERIC_PROFILE_ID,
    }


class _FakeDb:
    def __init__(self, tables: dict[str, tuple[list[str], list[dict], dict[str, str]]]):
        self._tables = tables
        self._selected = ()

    def GetTableForDisplayArray(self, key, *_args):
        if key not in self._tables:
            return ("", 0, [], 0, [], 0, 1)
        fields, rows, _units = self._tables[key]
        flat = [str(r.get(f, "")) for r in rows for f in fields]
        return (key, 1, fields, len(rows), flat, 0, 0)

    def GetAvailableTables(self):
        names = tuple(self._tables)
        return (len(names), names, 0)

    def GetAllFieldsInTable(self, key):
        if key not in self._tables:
            return (1, 0, [], [], [], [], [], 1)
        fields, _rows, units = self._tables[key]
        u_list = [units.get(f, "") for f in fields]
        return (1, len(fields), fields, fields, fields, u_list, [False] * len(fields), 0)

    def GetLoadCasesSelectedForDisplay(self, *_args):
        return (len(self._selected), list(self._selected), 0)

    def SetLoadCasesSelectedForDisplay(self, cases):
        self._selected = tuple(cases)
        return 0


class _FakeNameApi:
    def __init__(self, names: list[str]):
        self._names = names

    def GetNameList(self):
        return (len(self._names), list(self._names), 0)


class _FakePropArea:
    def __init__(self, mods: dict[str, list[float]]):
        self._mods = mods

    def GetModifiers(self, name: str):
        return (list(self._mods[name]), 0)


class _FakeAnalyze:
    def __init__(self, statuses: dict[str, int]):
        self._statuses = statuses

    def GetCaseStatus(self):
        names = list(self._statuses.keys())
        vals = [self._statuses[n] for n in names]
        return (len(names), names, vals, 0)


class _FakeSap:
    def __init__(self, model_path: str, db: _FakeDb, lp: list[str], lc: list[str], mods: dict[str, list[float]], statuses: dict[str, int]):
        self._path = model_path
        self.DatabaseTables = db
        self.LoadPatterns = _FakeNameApi(lp)
        self.LoadCases = _FakeNameApi(lc)
        self.PropArea = _FakePropArea(mods)
        self.Analyze = _FakeAnalyze(statuses)

    def GetModelFilename(self, _with_path: bool = True):
        return self._path

    def GetModelIsLocked(self):
        return True

    def GetPresentUnits(self):
        return 6

    def SetPresentUnits(self, code: int):
        return 0 if code == 6 else 1


def _make_generic_stub_sap(model_path: str, *, extra_tables: dict | None = None, modal_units: dict | None = None, modal_rows: list | None = None) -> _FakeSap:
    tables = {
        "Story Definitions": (["Story", "Height"], [{"Story": "STORY_1", "Height": "3.0"}], {"Height": "m"}),
        "Tower and Base Story Definitions": (["BSName"], [{"BSName": "FOUNDATION"}], {}),
        "Load Pattern Definitions": (["Name", "Type"], [{"Name": "G_SELF", "Type": "Dead"}, {"Name": "Q_LIVE", "Type": "Live"}], {}),
        "Mass Source Definition": (
            ["Name", "IsDefault", "SourceSelf", "SourceLoads", "LoadPattern", "Multiplier"],
            [{"Name": "OfficeMass", "IsDefault": "Yes", "SourceSelf": "Yes", "SourceLoads": "Yes", "LoadPattern": "Q_LIVE", "Multiplier": "0.3"}],
            {},
        ),
        "Load Case Definitions - Response Spectrum": (
            ["Name", "LoadName", "Function", "TransAccSF", "EccenRatio", "ModalCase"],
            [
                {"Name": "EQ_SPEC_X", "LoadName": "U1", "Function": "DD2_FUNC", "TransAccSF": "9.81", "EccenRatio": "0.05", "ModalCase": "Modal_Off"},
                {"Name": "EQ_SPEC_Y", "LoadName": "U2", "Function": "DD2_FUNC", "TransAccSF": "9.81", "EccenRatio": "0.05", "ModalCase": "Modal_Off"},
            ],
            {},
        ),
        "Functions - Response Spectrum - TSC-2018": (
            ["Name", "Period", "Value", "SDS", "SD1", "R"],
            [
                {"Name": "DD2_FUNC", "Period": "0.0", "Value": "0.40", "SDS": "1.0", "SD1": "0.45", "R": "1.0"},
                {"Name": "DD2_FUNC", "Period": "0.1", "Value": "1.00", "SDS": "None", "SD1": "None", "R": "None"},
                {"Name": "DD2_FUNC", "Period": "0.4", "Value": "1.00", "SDS": "None", "SD1": "None", "R": "None"},
                {"Name": "DD2_FUNC", "Period": "1.0", "Value": "0.45", "SDS": "None", "SD1": "None", "R": "None"},
            ],
            {},
        ),
        "Load Combination Definitions": (["Name", "Type", "LoadName", "SF"], _valid_generic_combos(), {}),
        "Frame Section Property Definitions - Summary": (
            ["Name", "Shape", "I2Mod", "I3Mod", "AMod", "JMod"],
            [
                {"Name": "COL_50x50", "Shape": "Concrete Rectangular", "I2Mod": "0.70", "I3Mod": "0.70", "AMod": "1.0", "JMod": "1.0"},
                {"Name": "BM_30x60", "Shape": "Concrete Rectangular", "I2Mod": "0.35", "I3Mod": "0.35", "AMod": "1.0", "JMod": "1.0"},
            ],
            {},
        ),
        "Frame Section Property Definitions - Concrete Rectangular": (["Name", "DesignType"], [], {}),
        "Frame Assignments - Section Properties": (
            ["UniqueName", "SectProp"],
            [{"UniqueName": "1", "SectProp": "COL_50x50"}, {"UniqueName": "2", "SectProp": "BM_30x60"}],
            {},
        ),
        "Column Object Connectivity": (["UniqueName"], [{"UniqueName": "1"}], {}),
        "Beam Object Connectivity": (["UniqueName"], [{"UniqueName": "2"}], {}),
        "Wall Property Definitions - Specified": (["Name"], [{"Name": "SW_30"}], {}),
        "Slab Property Definitions": (["Name"], [{"Name": "SL_15"}], {}),
        "Area Assignments - Section Properties": (
            ["UniqueName", "SectProp"],
            [{"UniqueName": "A1", "SectProp": "SW_30"}, {"UniqueName": "A2", "SectProp": "SL_15"}],
            {},
        ),
        "Area Assignments - Property Modifiers": (
            ["UniqueName", "F11Mod", "F22Mod", "F12Mod", "M11Mod", "M22Mod", "M12Mod"],
            [],
            {},
        ),
        "Modal Participating Mass Ratios": (
            ["Case", "SumUX", "SumUY"],
            modal_rows if modal_rows is not None else [{"Case": "Modal_Off", "SumUX": "0.97", "SumUY": "0.96"}],
            modal_units if modal_units is not None else {},
        ),
    }
    if extra_tables:
        tables.update(extra_tables)
    lp = ["G_SELF", "Q_LIVE"]
    lc = ["G_SELF", "Q_LIVE", "Modal_Off", "EQ_SPEC_X", "EQ_SPEC_Y"]
    mods = {"SW_30": [0.5, 0.5, 0.5, 0.25, 0.25, 0.25], "SL_15": [0.25, 0.25, 0.25, 0.25, 0.25, 0.25]}
    statuses = {c: 4 for c in lc}
    return _FakeSap(model_path, _FakeDb(tables), lp, lc, mods, statuses)


class TestFaz11LiveBiomarkers(unittest.TestCase):
    def test_baseline_table_snapshot_qualifies_7_of_7_with_diagnostic_panel(self) -> None:
        snap = build_preflight_snapshot_from_tables(**_base_table_kwargs())
        res = audit_tbdy_model_by_coefficients(snap, sds=1.0, sd1=0.45, occupancy_class="office")
        self.assertEqual(res["gate_decision"], "QUALIFIED_FOR_CALCULATION")
        self.assertEqual(res["status_counts"], {"PASS": 7})
        self.assertEqual(len(res["diagnostic_panel"]), 7)
        self.assertTrue(all(row["status"] == "PASS" for row in res["diagnostic_panel"]))
        self.assertTrue(all("Within TBDY reference range." in row["remediation_hint"] for row in res["diagnostic_panel"]))

    def test_spectrum_curve_reduced_elastic_flat_and_sds_mismatch(self) -> None:
        # Reduced curve (R=7) is NOT penalized by elastic SDS check
        kw = _base_table_kwargs()
        kw["spectrum_function_rows"] = [
            {"Name": "DD2_FUNC", "Period": "0.0", "Value": "0.08", "SDS": "1.0", "R": "7.0"},
            {"Name": "DD2_FUNC", "Period": "0.1", "Value": "0.18"},
            {"Name": "DD2_FUNC", "Period": "0.5", "Value": "0.12"},
        ]
        res_red = audit_tbdy_model_by_coefficients(build_preflight_snapshot_from_tables(**kw), sds=1.0)
        self.assertEqual(_check_map(res_red)["spectrum_axis_and_scaling"]["status"], "PASS")

        # Degenerate flat curve fails
        kw_flat = _base_table_kwargs()
        kw_flat["spectrum_function_rows"] = [
            {"Name": "DD2_FUNC", "Period": "0.0", "Value": "0.01", "R": "1.0"},
            {"Name": "DD2_FUNC", "Period": "0.5", "Value": "0.01"},
            {"Name": "DD2_FUNC", "Period": "1.0", "Value": "0.01"},
        ]
        res_flat = audit_tbdy_model_by_coefficients(build_preflight_snapshot_from_tables(**kw_flat), sds=1.0)
        self.assertEqual(_check_map(res_flat)["spectrum_axis_and_scaling"]["status"], "FAIL")

        # Elastic SDS mismatch fails
        kw_sds = _base_table_kwargs()
        kw_sds["spectrum_function_rows"] = [
            {"Name": "DD2_FUNC", "Period": "0.0", "Value": "0.40", "R": "1.0"},
            {"Name": "DD2_FUNC", "Period": "0.2", "Value": "0.50"},
            {"Name": "DD2_FUNC", "Period": "1.0", "Value": "0.20"},
        ]
        res_sds = audit_tbdy_model_by_coefficients(build_preflight_snapshot_from_tables(**kw_sds), sds=1.0)
        sp_chk = _check_map(res_sds)["spectrum_axis_and_scaling"]
        self.assertEqual(sp_chk["status"], "FAIL")
        self.assertTrue(any("SPECTRUM_CURVE_SDS_MISMATCH" in r for r in sp_chk["reasons"]))

    def test_mass_source_dead_live_wght_and_ambiguous_default(self) -> None:
        # Live multiplier 0.0 -> FAIL
        kw_zero = _base_table_kwargs()
        kw_zero["mass_source_rows"][0]["Multiplier"] = "0.0"
        res_zero = audit_tbdy_model_by_coefficients(build_preflight_snapshot_from_tables(**kw_zero), sds=1.0)
        self.assertEqual(_check_map(res_zero)["mass_source_and_weight"]["status"], "FAIL")

        # Valid G + 0.3Q seismic weight combo matching Mass Source -> PASS
        kw_w = _base_table_kwargs()
        kw_w["combo_rows"] = [
            *_valid_generic_combos(),
            {"Name": "G+0.3Q", "Type": "Linear Add", "LoadName": "G_SELF", "SF": "1.0"},
            {"Name": "G+0.3Q", "Type": "None", "LoadName": "Q_LIVE", "SF": "0.3"},
        ]
        res_w = audit_tbdy_model_by_coefficients(
            build_preflight_snapshot_from_tables(**kw_w), sds=1.0, occupancy_class="office",
        )
        ms_w = _check_map(res_w)["mass_source_and_weight"]
        self.assertEqual(ms_w["status"], "PASS")
        self.assertEqual(ms_w["reasons"], [])

        # Mismatched weight combo vs Mass Source (0.6 vs 0.3) -> FAIL
        kw_wm = _base_table_kwargs()
        kw_wm["combo_rows"] = [
            *_valid_generic_combos(),
            {"Name": "G+0.6Q", "Type": "Linear Add", "LoadName": "G_SELF", "SF": "1.0"},
            {"Name": "G+0.6Q", "Type": "None", "LoadName": "Q_LIVE", "SF": "0.6"},
        ]
        res_wm = audit_tbdy_model_by_coefficients(
            build_preflight_snapshot_from_tables(**kw_wm), sds=1.0, occupancy_class="office",
        )
        ms_wm = _check_map(res_wm)["mass_source_and_weight"]
        self.assertEqual(ms_wm["status"], "FAIL")
        self.assertIn("TBDY_4_5_9_WEIGHT_COMBO_MASS_SOURCE_MISMATCH", ms_wm["reasons"])

        # Ambiguous default mass source -> HOLD
        kw_amb = _base_table_kwargs()
        kw_amb["mass_source_rows"] = [
            {"Name": "MS_A", "IsDefault": "Yes", "SourceSelf": "Yes", "SourceLoads": "Yes", "LoadPattern": "Q_LIVE", "Multiplier": "0.3"},
            {"Name": "MS_B", "IsDefault": "Yes", "SourceSelf": "Yes", "SourceLoads": "Yes", "LoadPattern": "Q_LIVE", "Multiplier": "0.3"},
        ]
        res_amb = audit_tbdy_model_by_coefficients(build_preflight_snapshot_from_tables(**kw_amb), sds=1.0)
        ms_amb = _check_map(res_amb)["mass_source_and_weight"]
        self.assertEqual(ms_amb["status"], "HOLD")
        self.assertIn("MASS_SOURCE_DEFAULT_AMBIGUOUS", ms_amb["reasons"])

    def test_area_assignment_modifier_overrides(self) -> None:
        # Neutral 1.0 override -> PASS
        kw_ok = _base_table_kwargs()
        kw_ok["area_modifier_override_rows"] = [
            {"UniqueName": "A1", "F11Mod": "1.0", "F22Mod": "1.0", "F12Mod": "1.0", "M11Mod": "1.0", "M22Mod": "1.0", "M12Mod": "1.0"},
        ]
        res_ok = audit_tbdy_model_by_coefficients(build_preflight_snapshot_from_tables(**kw_ok), sds=1.0)
        mc_ok = _check_map(res_ok)["cracked_section_modifiers"]
        self.assertEqual(mc_ok["status"], "PASS")
        self.assertEqual(mc_ok["details"]["area_assignment_overrides_checked"], 1)

        # 2.0 override making wall f11 effective = 1.0 -> FAIL
        kw_bad = _base_table_kwargs()
        kw_bad["area_modifier_override_rows"] = [
            {"UniqueName": "A1", "F11Mod": "2.0", "F22Mod": "1.0", "F12Mod": "1.0", "M11Mod": "1.0", "M22Mod": "1.0", "M12Mod": "1.0"},
        ]
        res_bad = audit_tbdy_model_by_coefficients(build_preflight_snapshot_from_tables(**kw_bad), sds=1.0)
        mc_bad = _check_map(res_bad)["cracked_section_modifiers"]
        self.assertEqual(mc_bad["status"], "FAIL")
        self.assertIn("AREA_ASSIGNMENT_MODIFIER_OVERRIDE_MISMATCHED", mc_bad["reasons"])

        # Malformed override -> HOLD
        snap_mal = build_preflight_snapshot_from_tables(**_base_table_kwargs())
        snap_mal["preflight_inputs"]["area_assignment_modifier_overrides"] = [{"unique_name": "", "role": "wall"}]
        res_mal = audit_tbdy_model_by_coefficients(snap_mal, sds=1.0)
        mc_mal = _check_map(res_mal)["cracked_section_modifiers"]
        self.assertEqual(mc_mal["status"], "HOLD")
        self.assertIn("AREA_ASSIGNMENT_OVERRIDES_MALFORMED", mc_mal["reasons"])

    def test_mat_compression_only_springs_and_uplift(self) -> None:
        spring_props = [{"Name": "MAT_SPR", "NonlinOpt3": "Compression Only"}]
        area_springs = [{"UniqueName": "M1", "SpringProp": "MAT_SPR"}]

        # Unverified without nonlinear static case -> HOLD
        kw_hold = _base_table_kwargs()
        kw_hold["spring_property_rows"] = spring_props
        kw_hold["area_spring_assignment_rows"] = area_springs
        kw_hold["load_case_summary_rows"] = [{"Name": "G_SELF", "Type": "Linear Static"}]
        res_hold = audit_tbdy_model_by_coefficients(build_preflight_snapshot_from_tables(**kw_hold), sds=1.0)
        lk_hold = _check_map(res_hold)["lock_units_generation"]
        self.assertEqual(lk_hold["status"], "HOLD")
        self.assertIn("MAT_COMPRESSION_ONLY_UPLIFT_UNVERIFIED", lk_hold["reasons"])

        # Verified compression only -> PASS
        kw_ok = deepcopy(kw_hold)
        kw_ok["mat_uplift_rows"] = [{"UniqueName": "J1", "Uz": "-0.002", "Fz": "120.0"}]
        res_ok = audit_tbdy_model_by_coefficients(build_preflight_snapshot_from_tables(**kw_ok), sds=1.0)
        self.assertEqual(_check_map(res_ok)["lock_units_generation"]["status"], "PASS")

        # Uplift detected -> FAIL
        kw_fail = deepcopy(kw_hold)
        kw_fail["mat_uplift_rows"] = [{"UniqueName": "J1", "Uz": "0.005", "Fz": "-12.0"}]
        res_fail = audit_tbdy_model_by_coefficients(build_preflight_snapshot_from_tables(**kw_fail), sds=1.0)
        lk_fail = _check_map(res_fail)["lock_units_generation"]
        self.assertEqual(lk_fail["status"], "FAIL")
        self.assertIn("MAT_COMPRESSION_ONLY_LINEAR_UPLIFT", lk_fail["reasons"])

        # Linear spring -> PASS
        kw_lin = _base_table_kwargs()
        kw_lin["spring_property_rows"] = [{"Name": "LIN_SPR", "NonlinOpt3": "None"}]
        kw_lin["area_spring_assignment_rows"] = [{"UniqueName": "M1", "SpringProp": "LIN_SPR"}]
        res_lin = audit_tbdy_model_by_coefficients(build_preflight_snapshot_from_tables(**kw_lin), sds=1.0)
        self.assertEqual(_check_map(res_lin)["lock_units_generation"]["status"], "PASS")

    def test_modal_percent_normalization_and_mixed_invalid_still_hold(self) -> None:
        # 96.5 / 97.2 with explicit unit '%' -> PASS
        kw_pct = _base_table_kwargs()
        kw_pct["modal_mass_rows"] = [{"Case": "Modal_Off", "SumUX": "96.5", "SumUY": "97.2"}]
        kw_pct["modal_mass_units"] = {"SumUX": "%", "SumUY": "%"}
        res_pct = audit_tbdy_model_by_coefficients(build_preflight_snapshot_from_tables(**kw_pct), sds=1.0)
        mm_pct = _check_map(res_pct)["modal_mass_participation"]
        self.assertEqual(mm_pct["status"], "PASS")
        self.assertAlmostEqual(mm_pct["details"]["ux_cumulative"], 0.965, places=4)
        self.assertTrue(mm_pct["details"]["normalized_from_percent"])

        # 91.0% with suffix -> FAIL
        kw_low = _base_table_kwargs()
        kw_low["modal_mass_rows"] = [{"Case": "Modal_Off", "SumUX": "91.0%", "SumUY": "96.0%"}]
        res_low = audit_tbdy_model_by_coefficients(build_preflight_snapshot_from_tables(**kw_low), sds=1.0)
        self.assertEqual(_check_map(res_low)["modal_mass_participation"]["status"], "FAIL")

        # Mixed 1.05 / 0.96 without unit -> STILL HOLD (preserves test_model_audit_gate:253 contract)
        kw_mix = _base_table_kwargs()
        kw_mix["modal_mass_rows"] = [{"Case": "Modal_Off", "SumUX": "1.05", "SumUY": "0.96"}]
        res_mix = audit_tbdy_model_by_coefficients(build_preflight_snapshot_from_tables(**kw_mix), sds=1.0)
        mm_mix = _check_map(res_mix)["modal_mass_participation"]
        self.assertEqual(mm_mix["status"], "HOLD")
        self.assertIn("MODAL_PARTICIPATION_INVALID", mm_mix["reasons"])

    def test_coupling_beam_0_15_role_explicit_geometry_and_mixed_section(self) -> None:
        def _with_cb(cb_imod: str, *, mode: str = "explicit_section", mixed: bool = False):
            kw = _base_table_kwargs()
            kw["section_summary_rows"].append(
                {"Name": "CB_40x60", "Shape": "Concrete Rectangular", "I2Mod": cb_imod, "I3Mod": cb_imod, "AMod": "1.0", "JMod": "1.0"}
            )
            if mode == "explicit_section":
                kw["beam_connectivity_rows"].append({"UniqueName": "3"})
                kw["section_assignment_rows"].append({"UniqueName": "3", "SectProp": "CB_40x60"})
                kw["coupling_beam_sections"] = ["CB_40x60"]
            elif mode == "geometry":
                kw["beam_connectivity_rows"].append({"UniqueName": "3", "UniquePtI": "P2", "UniquePtJ": "P3"})
                kw["section_assignment_rows"].append({"UniqueName": "3", "SectProp": "CB_40x60"})
                kw["wall_connectivity_rows"] = [
                    {"UniqueName": "W1", "UniquePt1": "P1", "UniquePt2": "P2", "UniquePt3": "P2T", "UniquePt4": "P1T"},
                    {"UniqueName": "W2", "UniquePt1": "P3", "UniquePt2": "P4", "UniquePt3": "P4T", "UniquePt4": "P3T"},
                ]
                kw["point_coordinates_rows"] = [
                    {"UniqueName": "P1", "X": "0", "Y": "0", "Z": "3"},
                    {"UniqueName": "P2", "X": "2", "Y": "0", "Z": "3"},
                    {"UniqueName": "P1T", "X": "0", "Y": "0", "Z": "6"},
                    {"UniqueName": "P2T", "X": "2", "Y": "0", "Z": "6"},
                    {"UniqueName": "P3", "X": "3.5", "Y": "0", "Z": "3"},
                    {"UniqueName": "P4", "X": "5.5", "Y": "0", "Z": "3"},
                    {"UniqueName": "P3T", "X": "3.5", "Y": "0", "Z": "6"},
                    {"UniqueName": "P4T", "X": "5.5", "Y": "0", "Z": "6"},
                ]
            if mixed:
                kw["beam_connectivity_rows"].append({"UniqueName": "4"})
                kw["section_assignment_rows"].append({"UniqueName": "4", "SectProp": "BM_30x60"})
                kw["coupling_beam_uids"] = ["4"]
            return audit_tbdy_model_by_coefficients(build_preflight_snapshot_from_tables(**kw), sds=1.0)

        # Explicit section with 0.15 -> PASS
        ok_exp = _check_map(_with_cb("0.15", mode="explicit_section"))["cracked_section_modifiers"]
        self.assertEqual(ok_exp["status"], "PASS")
        self.assertEqual(ok_exp["details"]["coupling_beam_section_count"], 1)
        self.assertTrue(ok_exp["details"]["all_coupling_beams_match_0_15"])

        # Wall-to-wall geometry alone does not prove a coupled-wall coupling-beam role.
        undeclared = _check_map(_with_cb("0.35", mode="geometry"))["cracked_section_modifiers"]
        self.assertEqual(undeclared["status"], "HOLD")
        self.assertIn("COUPLING_BEAM_ROLE_UNDECLARED", undeclared["reasons"])
        self.assertEqual(undeclared["details"]["wall_to_wall_beam_count"], 1)
        self.assertEqual(undeclared["details"]["coupling_beam_section_count"], 0)

        def _geo_with_role(cb_imod: str, role: str):
            kw = _base_table_kwargs()
            kw["section_summary_rows"].append(
                {"Name": "CB_40x60", "Shape": "Concrete Rectangular", "I2Mod": cb_imod, "I3Mod": cb_imod, "AMod": "1.0", "JMod": "1.0"}
            )
            kw["beam_connectivity_rows"].append({"UniqueName": "3", "UniquePtI": "P2", "UniquePtJ": "P3"})
            kw["section_assignment_rows"].append({"UniqueName": "3", "SectProp": "CB_40x60"})
            kw["wall_connectivity_rows"] = [
                {"UniqueName": "W1", "UniquePt1": "P1", "UniquePt2": "P2", "UniquePt3": "P2T", "UniquePt4": "P1T"},
                {"UniqueName": "W2", "UniquePt1": "P3", "UniquePt2": "P4", "UniquePt3": "P4T", "UniquePt4": "P3T"},
            ]
            kw["point_coordinates_rows"] = [
                {"UniqueName": "P1", "X": "0", "Y": "0", "Z": "3"},
                {"UniqueName": "P2", "X": "2", "Y": "0", "Z": "3"},
                {"UniqueName": "P1T", "X": "0", "Y": "0", "Z": "6"},
                {"UniqueName": "P2T", "X": "2", "Y": "0", "Z": "6"},
                {"UniqueName": "P3", "X": "3.5", "Y": "0", "Z": "3"},
                {"UniqueName": "P4", "X": "5.5", "Y": "0", "Z": "3"},
                {"UniqueName": "P3T", "X": "3.5", "Y": "0", "Z": "6"},
                {"UniqueName": "P4T", "X": "5.5", "Y": "0", "Z": "6"},
            ]
            kw["coupling_beam_role"] = role
            return audit_tbdy_model_by_coefficients(build_preflight_snapshot_from_tables(**kw), sds=1.0)

        ok_none = _check_map(_geo_with_role("0.35", "none"))["cracked_section_modifiers"]
        self.assertEqual(ok_none["status"], "PASS")
        self.assertEqual(ok_none["details"]["coupling_beam_role"], "NONE")
        self.assertEqual(ok_none["details"]["coupling_beam_section_count"], 0)
        self.assertTrue(ok_none["details"]["all_beams_match_0_35"])

        present_missing = _check_map(_geo_with_role("0.35", "present"))["cracked_section_modifiers"]
        self.assertEqual(present_missing["status"], "HOLD")
        self.assertIn("COUPLING_BEAM_IDENTITIES_MISSING", present_missing["reasons"])

        # Mixed section (regular beam + coupling beam sharing BM_30x60) -> FAIL
        bad_mix = _check_map(_with_cb("0.15", mode="explicit_section", mixed=True))["cracked_section_modifiers"]
        self.assertEqual(bad_mix["status"], "FAIL")
        self.assertIn("MIXED_REGULAR_AND_COUPLING_BEAM_SECTION", bad_mix["reasons"])


class TestFaz11CliHtmlAndRunner(unittest.TestCase):
    def test_audit_model_cli_coefficient_and_auto_modes_and_html(self) -> None:
        snap_ok = build_preflight_snapshot_from_tables(**_base_table_kwargs())
        with TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            in_ok = tdir / "office_ok.json"
            out_ok = tdir / "office_ok.out.json"
            html_ok = tdir / "office_ok.html"
            in_ok.write_text(json.dumps(snap_ok), encoding="utf-8")

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc_ok = cli.main([
                    "audit-model",
                    "--input", str(in_ok),
                    "--mode", "coefficient",
                    "--occupancy-class", "office",
                    "--sds", "1.0",
                    "--sd1", "0.45",
                    "--out", str(out_ok),
                    "--html", str(html_ok),
                ])
            self.assertEqual(rc_ok, 0, buf.getvalue())
            summary = json.loads(buf.getvalue())
            self.assertEqual(summary["profile_id"], GENERIC_PROFILE_ID)
            self.assertEqual(summary["mode"], GENERIC_MODE)
            self.assertEqual(len(summary["diagnostic_panel"]), 7)
            html_txt = html_ok.read_text(encoding="utf-8")
            self.assertIn(">Check<", html_txt)
            self.assertIn("Remediation / Notes", html_txt)
            self.assertIn("Model lock, units, and analysis generation", html_txt)
            self.assertNotIn("Biomarker", html_txt)
            self.assertNotIn("Patient ID / Lab Lock", html_txt)

            # --mode auto falls back to coefficient audit on unmatched office model
            buf_auto = io.StringIO()
            with redirect_stdout(buf_auto):
                rc_auto = cli.main([
                    "audit-model",
                    "--input", str(in_ok),
                    "--mode", "auto",
                    "--occupancy-class", "office",
                    "--sds", "1.0",
                    "--out", str(tdir / "auto.out.json"),
                ])
            self.assertEqual(rc_auto, 0, buf_auto.getvalue())
            self.assertEqual(json.loads(buf_auto.getvalue())["profile_id"], GENERIC_PROFILE_ID)

            # Fail exit code 3 on modal < 95%
            snap_fail = deepcopy(snap_ok)
            snap_fail["preflight_inputs"]["modal_participation"] = {"ux_cumulative": 0.80, "uy_cumulative": 0.96}
            in_fail = tdir / "office_fail.json"
            in_fail.write_text(json.dumps(snap_fail), encoding="utf-8")
            rc_fail = cli.main([
                "audit-model", "--input", str(in_fail), "--mode", "coefficient", "--out", str(tdir / "fail.out.json"),
            ])
            self.assertEqual(rc_fail, 3)

            # Hold exit code 2 when mass source is missing
            snap_hold = deepcopy(snap_ok)
            del snap_hold["preflight_inputs"]["mass_source"]
            in_hold = tdir / "office_hold.json"
            in_hold.write_text(json.dumps(snap_hold), encoding="utf-8")
            rc_hold = cli.main([
                "audit-model", "--input", str(in_hold), "--mode", "coefficient", "--out", str(tdir / "hold.out.json"),
            ])
            self.assertEqual(rc_hold, 2)

    def test_capture_live_preflight_snapshot_auto_and_coefficient_stub(self) -> None:
        with TemporaryDirectory() as tmp:
            edb = Path(tmp) / "OfficeBuilding.EDB"
            edb.write_bytes(b"office-edb-bytes")
            sap = _make_generic_stub_sap(
                str(edb),
                modal_rows=[{"Case": "Modal_Off", "SumUX": "96.8", "SumUY": "95.9"}],
                modal_units={"SumUX": "%", "SumUY": "%"},
            )
            with mock.patch("tbdy_next.preflight_capture._with_etabs", side_effect=lambda _pid, fn: fn(sap)):
                rec = capture_live_preflight_snapshot(99, profile="auto", mode="auto", sds=1.0, sd1=0.45, occupancy_class="office")
            self.assertEqual(rec["preflight_audit"]["profile_id"], GENERIC_PROFILE_ID)
            self.assertEqual(rec["preflight_audit"]["mode"], GENERIC_MODE)
            self.assertEqual(rec["preflight_audit"]["status_counts"], {"PASS": 6, "HOLD": 1})
            # Pure Response Spectrum model without static reference cases emits HOLD pending V08.
            sp = _check_map(rec["preflight_audit"])["spectrum_axis_and_scaling"]
            self.assertEqual(sp["status"], "HOLD")
            self.assertEqual(sp["reasons"], ["EQUIVALENT_STATIC_REFERENCE_CASE_ABSENT", "BETA_SCALING_PENDING_V08"])
            mm = _check_map(rec["preflight_audit"])["modal_mass_participation"]
            self.assertEqual(mm["status"], "PASS")
            self.assertTrue(mm["details"]["normalized_from_percent"])

            # Direct capture_preflight_on_sap in coefficient mode matches
            direct = capture_preflight_on_sap(sap, prof=None, mode="coefficient", process_id=99, sds=1.0, sd1=0.45, occupancy_class="office")
            self.assertEqual(direct["preflight_audit"], rec["preflight_audit"])

    def test_project_runner_auto_fallback_blocks_and_proceeds(self) -> None:
        snap_ok = build_preflight_snapshot_from_tables(**_base_table_kwargs())
        snap_bad = deepcopy(snap_ok)
        snap_bad["preflight_inputs"]["modal_participation"] = {"ux_cumulative": 0.85, "uy_cumulative": 0.90}

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            src_bad = root / "bad_office.source"
            src_bad.write_text(json.dumps(snap_bad), encoding="utf-8")
            rc_bad, payload_bad = run_project(
                out_dir=root / "out_bad",
                source_path=src_bad,
                profile="auto",
                project_parameters={"SDS": 1.0},
            )
            self.assertEqual(rc_bad, 3)
            self.assertEqual(payload_bad["status"], "PREFLIGHT_BLOCKED")
            self.assertEqual(payload_bad["profile_id"], GENERIC_PROFILE_ID)
            self.assertEqual(len(payload_bad["diagnostic_panel"]), 7)

            # Unqualified model without preflight_inputs still blocks fail-closed (exit 2)
            src_empty = root / "empty_office.source"
            src_empty.write_text(json.dumps({"analysis_setup": {}}), encoding="utf-8")
            rc_empty, payload_empty = run_project(
                out_dir=root / "out_empty",
                source_path=src_empty,
                profile="auto",
            )
            self.assertEqual(rc_empty, 2)
            self.assertEqual(payload_empty["status"], "PREFLIGHT_BLOCKED")
            self.assertEqual(payload_empty["profile_id"], GENERIC_PROFILE_ID)

            # Qualified 7/7 generic model proceeds past preflight
            src_ok = root / "ok_office.source"
            raw_ok = json.dumps(snap_ok).encode("utf-8")
            src_ok.write_bytes(raw_ok)
            fake_manifest = {
                "schema": "tbdy.next.project-run-manifest.v1",
                "profile_id": GENERIC_PROFILE_ID,
                "engineering_release": "NOT_READY",
            }
            with mock.patch("tbdy_next.project_runner.prepare_pipeline_source") as mk_prep, \
                 mock.patch("tbdy_next.project_runner.EnginePipelineRunner") as runner_cls, \
                 mock.patch("tbdy_next.project_runner._emit_outputs", return_value=fake_manifest):
                mk_prep.return_value = mock.MagicMock(raw=raw_ok, payload=snap_ok)
                runner_cls.return_value.run.return_value = {}
                rc_ok, manifest = run_project(
                    out_dir=root / "out_ok",
                    source_path=src_ok,
                    profile="auto",
                    occupancy_class="office",
                    project_parameters={"SDS": 1.0, "SD1": 0.45},
                )
            self.assertEqual(rc_ok, 0)
            self.assertEqual(manifest["profile_id"], GENERIC_PROFILE_ID)

            # Live quick-suite auto-fallback blocks on defect
            fake_audit = {
                "profile_id": GENERIC_PROFILE_ID,
                "gate_decision": "REJECTED_MODEL_DEFECT",
                "status_counts": {"FAIL": 1, "PASS": 6},
                "diagnostic_panel": [{"check_id": "modal_mass_participation", "status": "FAIL"}],
                "result_sha256": "deadbeef",
            }
            with mock.patch(
                "tbdy_next.preflight_capture.capture_live_preflight_snapshot",
                return_value={"preflight_audit": fake_audit},
            ) as mk_cap:
                rc_live, pay_live = run_project(out_dir=root / "out_live", etabs_pid=55, profile="auto")
            self.assertEqual(rc_live, 3)
            self.assertEqual(pay_live["status"], "PREFLIGHT_BLOCKED")
            self.assertEqual(mk_cap.call_args.kwargs["mode"], "auto")

    def test_render_preflight_audit_html_handles_legacy_audit_without_panel(self) -> None:
        legacy = {
            "profile_id": "LEGACY",
            "mode": "MODE_A_TEMPLATE",
            "scope": "upper",
            "gate_decision": "HOLD_MISSING_INPUT",
            "status_counts": {"HOLD": 1},
            "checks": [{"id": "mass_source_and_weight", "status": "HOLD", "reasons": ["MASS_SOURCE_MISSING"], "details": {}}],
            "result_sha256": "abc123",
        }
        html = render_preflight_audit_html(legacy, model_name="Legacy.EDB")
        self.assertIn("Mass source and seismic weight", html)
        self.assertNotIn("Mass Source (ALT/AST)", html)
        self.assertIn("Capture Mass Source Definition table from ETABS.", html)


class TestFaz11F11LiteralCleanupAndG2(unittest.TestCase):
    def test_spectrum_reconstruction_and_base_shear_work_with_office_names(self) -> None:
        from test_vs04j_base_shear import fixture as vs04j_fixture

        basis, selected, modal = vs04j_fixture()
        office_ms = "OfficeMassSrc"
        office_modal = "OfficeModal"
        office_fn = "OfficeSpecDD2"

        # Rename mass source, modal case, and spectrum function across all three receipts
        tr = basis["source"]["table_reads"]
        for row in tr["Mass Source Definition"]["rows"]:
            row["Name"] = office_ms
        for row in tr["Modal Case Definitions - Ritz"]["rows"]:
            row["Name"] = office_modal
            row["MassSource"] = office_ms
        for row in tr["Load Case Definitions - Summary"]["rows"]:
            if row["Name"] == "Modal":
                row["Name"] = office_modal
        for row in tr["Load Case Definitions - Response Spectrum"]["rows"]:
            row["ModalCase"] = office_modal
            row["MassSource"] = f"Previous  ({office_ms})"
            row["Function"] = office_fn
        for row in tr["Functions - Response Spectrum - TSC-2018"]["rows"]:
            row["Name"] = office_fn
        for row in selected["source"]["spectrum_modal_selected_cases"]["rows"]:
            row["ModalCase"] = office_modal

        spec_res = review_spectrum_reconstruction(basis, selected, modal)
        self.assertEqual(spec_res["status"], SOURCE_ONLY)
        self.assertEqual(spec_res["reconstructed_modal_rows"], 200)

        rb = {"mass_source": office_ms, "modal_case": office_modal}
        bs_res = review_base_shear_screening(basis, selected, modal, role_book=rb)
        self.assertEqual(bs_res["status"], "CONDITIONAL_MINIMUM_TERM_SOURCE_SCREENING")

        # Inconsistent function name between case and curve still fails closed
        bad_basis = deepcopy(basis)
        bad_basis["source"]["table_reads"]["Functions - Response Spectrum - TSC-2018"]["rows"][0]["Name"] = "OTHER_FUNC"
        self.assertEqual(review_spectrum_reconstruction(bad_basis, selected, modal)["status"], "NOT_PROVEN")

    def test_faz11_files_outside_g2_fingerprint_list(self) -> None:
        src = inspect.getsource(g2_contract.frame_implementation_sha256)
        for rel in (
            "engineering/analysis_setup.py",
            "engineering/model_audit_gate.py",
            "engineering/preflight_diagnostics.py",
            "preflight_capture.py",
            "reporting_summary_sections.py",
            "reporting.py",
            "cli.py",
            "project_runner.py",
            "spectrum_reconstruction.py",
            "base_shear_screening.py",
        ):
            self.assertNotIn(rel, src)


if __name__ == "__main__":
    unittest.main()
