"""Faz 10C tests: coefficient-based audit, 5 red-team attacks & wall oracle comparator."""
from __future__ import annotations

import copy
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
import zipfile

from tbdy_next.engineering.analysis_setup import audit_seismic_100_30_combinations
from tbdy_next.engineering.model_audit_gate import (
    GENERIC_MODE,
    GENERIC_PROFILE_ID,
    audit_tbdy_model_by_coefficients,
    audit_tbdy_model_preflight,
)
from tbdy_next.engineering.wall_oracle_reconciliation import (
    TONF_TO_KN,
    parse_etex_wall_axial_xlsx,
    parse_etex_wall_shear_xlsx,
    reconcile_wall_sections_with_oracle,
)


def _valid_generic_combos(spec_x: str = "EQ_SPEC_X", spec_y: str = "EQ_SPEC_Y", *, dead: str = "G_SELF", live: str = "Q_LIVE", ez: str = "EQ_Z", sds: float = 1.0) -> list[dict]:
    rows: list[dict] = [
        {"Name": "GRAV_ULS", "Type": "Linear Add", "LoadName": dead, "SF": "1.4"},
        {"Name": "GRAV_ULS", "Type": "None", "LoadName": live, "SF": "1.6"},
        {"Name": "EZ_CHECK", "Type": "Linear Add", "LoadName": dead, "SF": "1.0"},
        {"Name": "EZ_CHECK", "Type": "None", "LoadName": ez, "SF": f"{(2.0 / 3.0) * sds:.6f}"},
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


def _valid_curve(sds: float = 1.0) -> list[list[float]]:
    return [[0.0, 0.4 * sds], [0.1, sds], [0.4, sds], [1.0, 0.45 * sds]]


def _office_generic_snapshot(*, sds: float = 1.0) -> dict:
    return {
        "capture_metadata": {
            "units": 6,
            "model_locked": True,
            "analysis_generation_proven": True,
            "generation_proof": {
                "status": "SINGLE_SESSION_GENERATION_PROVEN",
                "analysis_generation_proven": True,
            },
        },
        "geometry_capture": {
            "tables": {
                "SECTION_SUMMARY": {
                    "rows": [
                        {"Name": "COL_50x50", "DesignType": "Column", "I2Mod": "0.7", "I3Mod": "0.7", "AMod": "1", "JMod": "1"},
                        {"Name": "BM_30x60", "DesignType": "Beam", "I2Mod": "0.35", "I3Mod": "0.35", "AMod": "1", "JMod": "1"},
                    ]
                },
                "RECTANGULAR_SECTIONS": {"rows": []},
                "SECTION_ASSIGNMENTS": {
                    "rows": [
                        {"UniqueName": "1", "SectProp": "COL_50x50"},
                        {"UniqueName": "2", "SectProp": "BM_30x60"},
                    ]
                },
                "COLUMN_CONNECTIVITY": {"rows": [{"UniqueName": "1"}]},
                "BEAM_CONNECTIVITY": {"rows": [{"UniqueName": "2"}]},
            }
        },
        "preflight_inputs": {
            "dead_patterns": ["G_SELF"],
            "live_patterns": ["Q_LIVE"],
            "vertical_seismic_case": "EQ_Z",
            "sds": sds,
            "modal_participation": {"ux_cumulative": 0.98, "uy_cumulative": 0.97},
            "area_property_modifiers": [
                {"name": "SW_30", "role": "wall", "f11": 0.50, "f22": 0.50, "f12": 0.50, "m11": 0.25, "m22": 0.25, "m12": 0.25},
                {"name": "BW_30", "role": "basement_wall", "f11": 0.50, "f22": 0.50, "f12": 0.50, "m11": 0.25, "m22": 0.25, "m12": 0.25},
                {"name": "SL_15", "role": "slab", "f11": 0.25, "f22": 0.25, "f12": 0.25, "m11": 0.25, "m22": 0.25, "m12": 0.25},
            ],
            "area_assignment_modifier_overrides": [],
            "area_assignment_modifier_table_status": "EMPTY_TABLE",
            "spectrum_definitions": {
                "EQ_SPEC_X": {"axis": "U1", "function": "DD2_SITE", "sf": 1.0, "eccen_ratio": 0.05, "curve_points": _valid_curve(sds)},
                "EQ_SPEC_Y": {"axis": "U2", "function": "DD2_SITE", "sf": 1.0, "eccen_ratio": 0.05, "curve_points": _valid_curve(sds)},
            },
            "base_shear_scaling": {"beta_x": 1.0, "beta_y": 1.0},
            "combination_rows": _valid_generic_combos(sds=sds),
            "mass_source": {"dead_factor": 1.0, "live_factor": 0.3, "weight_includes_live": False},
            "stories": [
                {"name": "STORY_1", "height_m": 3.0, "is_base": False},
                {"name": "FOUNDATION", "height_m": 0.0, "is_base": True},
            ],
        },
    }


def _check_map(res: dict) -> dict[str, dict]:
    return {c["id"]: c for c in res["checks"]}


def _write_minimal_xlsx(path: Path, rows: list[list[str]]) -> None:
    def _col_name(i: int) -> str:
        return chr(ord("A") + i)

    row_xml = []
    for r_idx, row in enumerate(rows, start=1):
        cells = []
        for c_idx, val in enumerate(row):
            ref = f"{_col_name(c_idx)}{r_idx}"
            esc = str(val).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{esc}</t></is></c>')
        row_xml.append(f'<row r="{r_idx}">' + "".join(cells) + "</row>")
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetData>' + "".join(row_xml) + "</sheetData></worksheet>"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)


class OrthogonalCombinationBoundaryTests(unittest.TestCase):
    def test_05_015_ratio_ok_but_major_scale_rejected_when_strict(self):
        rows = [
            {"Name": "C1", "Type": "Linear Add", "LoadName": "SX", "SF": "0.5"},
            {"Name": "C1", "Type": "None", "LoadName": "SY", "SF": "0.15"},
        ]
        loose = audit_seismic_100_30_combinations(rows, spectrum_x="SX", spectrum_y="SY")
        self.assertEqual(loose["status"], "EXACT_100_30_VERIFIED")
        self.assertEqual(len(loose["scale_mismatches"]), 1)
        strict = audit_seismic_100_30_combinations(
            rows, spectrum_x="SX", spectrum_y="SY", require_unit_or_d_major=True,
        )
        self.assertEqual(strict["status"], "MAJOR_COEFFICIENT_INVALID")
        self.assertFalse(strict["all_match_100_30"])

    def test_single_sign_100_30_rejected_when_four_signs_required(self):
        rows = [
            {"Name": "C1", "Type": "Linear Add", "LoadName": "SX", "SF": "1"},
            {"Name": "C1", "Type": "None", "LoadName": "SY", "SF": "0.3"},
            {"Name": "C2", "Type": "Linear Add", "LoadName": "SX", "SF": "0.3"},
            {"Name": "C2", "Type": "None", "LoadName": "SY", "SF": "1"},
        ]
        strict = audit_seismic_100_30_combinations(
            rows, spectrum_x="SX", spectrum_y="SY", require_unit_or_d_major=True, require_four_signs=True,
        )
        self.assertEqual(strict["status"], "INCOMPLETE_FOUR_SIGN_ENVELOPE")
        self.assertEqual(len(strict["missing_sign_patterns"]["X"]), 3)
        self.assertEqual(len(strict["missing_sign_patterns"]["Y"]), 3)

    def test_ez_coefficient_mismatch_gt_1_pct_rejected(self):
        rows = _valid_generic_combos(spec_x="SX", spec_y="SY", ez="EZ", sds=1.0)
        for r in rows:
            if r["Name"] == "EZ_CHECK" and r["LoadName"] == "EZ":
                r["SF"] = "0.60"  # expected 0.6667 (10% off)
        res = audit_seismic_100_30_combinations(
            rows, spectrum_x="SX", spectrum_y="SY",
            require_unit_or_d_major=True, require_four_signs=True,
            vertical_case="EZ", sds=1.0, dead_patterns=("G_SELF",),
        )
        self.assertEqual(res["status"], "EZ_COEFFICIENT_MISMATCH")
        self.assertEqual(len(res["ez_mismatches"]), 1)


class RedTeamCoefficientAuditTests(unittest.TestCase):
    def test_generic_office_named_model_qualifies_7_of_7(self):
        snap = _office_generic_snapshot(sds=1.0)
        res = audit_tbdy_model_by_coefficients(snap, sds=1.0, sd1=0.45, occupancy_class="office")
        self.assertEqual(res["profile_id"], GENERIC_PROFILE_ID)
        self.assertEqual(res["mode"], GENERIC_MODE)
        self.assertEqual(res["gate_decision"], "QUALIFIED_FOR_CALCULATION")
        self.assertTrue(res["eligible_for_calculation"])
        self.assertEqual(res["status_counts"], {"PASS": 7})
        self.assertEqual(res["formal_compliance"], "NOT_PROVEN")
        self.assertEqual(res["engineering_release"], "NOT_READY")

    def test_rt1_name_tbdy_ex_with_1_0_ex_plus_1_0_ey_rejected(self):
        snap = _office_generic_snapshot(sds=1.0)
        snap["preflight_inputs"]["spectrum_definitions"] = {
            "TBDY_EX": {"axis": "U1", "function": "SPEC_X", "sf": 1.0, "eccen_ratio": 0.05, "curve_points": _valid_curve(1.0)},
            "TBDY_EY": {"axis": "U2", "function": "SPEC_Y", "sf": 1.0, "eccen_ratio": 0.05, "curve_points": _valid_curve(1.0)},
        }
        snap["preflight_inputs"]["combination_rows"] = [
            {"Name": "GRAV_ULS", "Type": "Linear Add", "LoadName": "G_SELF", "SF": "1.4"},
            {"Name": "GRAV_ULS", "Type": "None", "LoadName": "Q_LIVE", "SF": "1.6"},
            {"Name": "TBDY_EX", "Type": "Linear Add", "LoadName": "TBDY_EX", "SF": "1.0"},
            {"Name": "TBDY_EX", "Type": "None", "LoadName": "TBDY_EY", "SF": "1.0"},
        ]
        res = audit_tbdy_model_by_coefficients(snap, sds=1.0)
        self.assertEqual(res["gate_decision"], "REJECTED_MODEL_DEFECT")
        self.assertEqual(_check_map(res)["combination_coefficients"]["status"], "FAIL")

    def test_rt2_empty_i22_i33_and_missing_area_modifiers_rejected(self):
        snap = _office_generic_snapshot(sds=1.0)
        snap["geometry_capture"]["tables"]["RECTANGULAR_SECTIONS"]["rows"] = [
            {"Name": "COL_50x50", "I2Mod": None, "I3Mod": None, "AMod": 1.0, "JMod": 1.0},
            {"Name": "BM_30x60", "I2Mod": None, "I3Mod": None, "AMod": 1.0, "JMod": 1.0},
        ]
        del snap["preflight_inputs"]["area_property_modifiers"]
        res = audit_tbdy_model_by_coefficients(snap, sds=1.0)
        self.assertEqual(res["gate_decision"], "REJECTED_MODEL_DEFECT")
        self.assertEqual(_check_map(res)["cracked_section_modifiers"]["status"], "FAIL")

    def test_rt3_flat_0_01_specx_curve_rejected(self):
        snap = _office_generic_snapshot(sds=1.0)
        flat = [[0.0, 0.01], [0.5, 0.01], [1.0, 0.01], [2.0, 0.01]]
        snap["preflight_inputs"]["spectrum_definitions"]["EQ_SPEC_X"]["curve_points"] = flat
        res = audit_tbdy_model_by_coefficients(snap, sds=1.0)
        self.assertEqual(res["gate_decision"], "REJECTED_MODEL_DEFECT")
        spec_chk = _check_map(res)["spectrum_axis_and_scaling"]
        self.assertEqual(spec_chk["status"], "FAIL")
        self.assertTrue(any("SPECTRUM_CURVE_DEGENERATE_FLAT" in r for r in spec_chk["reasons"]))

    def test_rt4_mass_source_n_zero_rejected(self):
        snap = _office_generic_snapshot(sds=1.0)
        snap["preflight_inputs"]["mass_source"] = {"dead_factor": 1.0, "live_factor": 0.0, "weight_includes_live": False}
        res = audit_tbdy_model_by_coefficients(snap, sds=1.0, occupancy_class="office")
        self.assertEqual(res["gate_decision"], "REJECTED_MODEL_DEFECT")
        ms_chk = _check_map(res)["mass_source_and_weight"]
        self.assertEqual(ms_chk["status"], "FAIL")
        self.assertTrue(any("TBDY_4_5_9_MASS_LIVE_FACTOR_BELOW_MIN" in r for r in ms_chk["reasons"]))

    def test_rt5_compression_only_linear_uplift_with_template_names_rejected(self):
        snap = _office_generic_snapshot(sds=1.0)
        snap["preflight_inputs"]["mat_compression_only_linear_uplift"] = True
        res = audit_tbdy_model_by_coefficients(snap, sds=1.0)
        self.assertEqual(res["gate_decision"], "REJECTED_MODEL_DEFECT")
        lock_chk = _check_map(res)["lock_units_generation"]
        self.assertEqual(lock_chk["status"], "FAIL")
        self.assertIn("MAT_COMPRESSION_ONLY_LINEAR_UPLIFT", lock_chk["reasons"])

    def test_profile_audit_also_rejects_wrong_100_30_rows_and_uplift(self):
        snap = copy.deepcopy(_office_generic_snapshot(sds=1.0))
        snap["preflight_inputs"]["combination_rows"] = [
            {"Name": "BAD_EQ", "Type": "Linear Add", "LoadName": "RSX", "SF": "1.0"},
            {"Name": "BAD_EQ", "Type": "None", "LoadName": "RSY", "SF": "1.0"},
        ]
        snap["preflight_inputs"]["mat_compression_only_linear_uplift"] = True
        snap["preflight_inputs"]["spectrum_definitions"] = {
            "RSX": {"axis": "U1", "eccen_ratio": 0.05},
            "RSY": {"axis": "U2", "eccen_ratio": 0.05},
        }
        snap["analysis_setup"] = {"definition_coverage_known": True, "combinations": []}
        res = audit_tbdy_model_preflight(snap, profile="YENI_TEMPLATE_V1")
        cm = _check_map(res)
        self.assertEqual(cm["lock_units_generation"]["status"], "FAIL")
        self.assertIn("MAT_COMPRESSION_ONLY_LINEAR_UPLIFT", cm["lock_units_generation"]["reasons"])
        self.assertEqual(res["gate_decision"], "REJECTED_MODEL_DEFECT")


class WallOracleReconciliationTests(unittest.TestCase):
    def _sample_wall_sections(self, ve_kn: float, comp_kn: float) -> dict:
        return {
            "piers": [
                {
                    "pier": "W1",
                    "reinforcement": {"vr_kn": 2000.0},
                    "seismic_sections": [
                        {
                            "story": "+3.00",
                            "ve_upper_kn": ve_kn,
                            "shear_upper_ratio": ve_kn / 2000.0,
                            "capacity_shear": {"vd_raw_kn": 1000.0, "beta_v": 1.0, "max_ve_over_vr": ve_kn / 2000.0},
                        }
                    ],
                    "gravity_rows": [{"story": "+3.00", "compression_kn": comp_kn}],
                }
            ]
        }

    def test_oracle_pending_verified_and_discrepancy(self):
        ws_ok = self._sample_wall_sections(ve_kn=100.0 * TONF_TO_KN, comp_kn=200.0 * TONF_TO_KN)
        pending = reconcile_wall_sections_with_oracle(ws_ok)
        self.assertEqual(pending["status"], "SATISFIED_ORACLE_PENDING")
        self.assertEqual(pending["formal_compliance"], "NOT_PROVEN")

        with TemporaryDirectory() as tmp:
            shear_fp = Path(tmp) / "shear.xlsx"
            axial_fp = Path(tmp) / "axial.xlsx"
            _write_minimal_xlsx(shear_fp, [
                ["Title"],
                ["Kat", "Perde", "Vd", "βv", "Ve", "Vr (kesit)", "Vr (Vc + Vw)", "Ve/Vr (Donatı)"],
                ["+3.0", "W1", "100.0", "1.0", "100.0", "500.0", "203.943", "0.490"],
            ])
            _write_minimal_xlsx(axial_fp, [
                ["Title"],
                ["Kat", "Perde", "Kombinasyon", "Kapasite", "Eksenel Yük (P)", "Oran"],
                ["+3.0", "W1", "1.4G+1.6Q", "1000.0", "200.0", "0.20"],
            ])
            shear_rows = parse_etex_wall_shear_xlsx(shear_fp)
            axial_rows = parse_etex_wall_axial_xlsx(axial_fp)
            verified = reconcile_wall_sections_with_oracle(ws_ok, shear_oracle_rows=shear_rows, axial_oracle_rows=axial_rows)
            self.assertEqual(verified["status"], "SATISFIED_ORACLE_VERIFIED")
            self.assertEqual(verified["shear"]["matched_count"], 1)
            self.assertEqual(verified["axial"]["matched_count"], 1)
            self.assertEqual(verified["engineering_release"], "NOT_READY")

            ws_diff = self._sample_wall_sections(ve_kn=150.0 * TONF_TO_KN, comp_kn=200.0 * TONF_TO_KN)
            disc = reconcile_wall_sections_with_oracle(ws_diff, shear_oracle_rows=shear_rows, axial_oracle_rows=axial_rows)
            self.assertEqual(disc["status"], "ORACLE_DISCREPANCY_DOCUMENTED")
            self.assertEqual(disc["shear"]["discrepancy_count"], 1)


if __name__ == "__main__":
    unittest.main()
