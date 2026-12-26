"""Unit tests for Faz 1: R08 mat/spring balance, profile auto-detect, EccenRatio audit, and project params."""
from __future__ import annotations

from decimal import Decimal
import hashlib
import json
import unittest

from tbdy_next.engineering.design_assignments import resolve_combo_book_profile
from tbdy_next.engineering.model_audit_gate import _check_spectrum_axis_and_scaling
from tbdy_next.model_profile import NAMED_MODEL_PROFILES, detect_model_profile, load_model_profile
from tbdy_next.story_second_order import CAPTURE_SCHEMA, bind_story_second_order
from test_r08_story_second_order import sealed


def _tbl(key: str, fields: list[str], rows: list[dict[str, str]], units: dict[str, str] | None = None) -> dict:
    return {
        "table_key": key,
        "status": "CAPTURED",
        "fields": fields,
        "field_metadata": {
            "status": "OK",
            "field_keys": fields,
            "units_by_field": units or {},
        },
        "row_count": len(rows),
        "rows": rows,
    }


def _build_r08_snapshot(
    *,
    profile_id: str,
    base_fz: str,
    story_rows_spec: list[tuple[str, str, str, str | None, str | None, str | None, str | None]],
    base_mass_ux: str | None = None,
) -> dict:
    """Build a synthetic R08 snapshot.

    story_rows_spec items:
      (story, elev_m, height_m, weight_p_kn, spec_x_vx, spec_y_vy, avg_drift_xy)
    """
    prof = load_model_profile(profile_id)
    roles = prof["case_roles"]
    x_case = roles["spectrum_case_x"]
    y_case = roles["spectrum_case_y"]
    w_combo = prof["weight_combination"]
    model = "C:/models/SYNTHETIC_BUILDING.EDB"

    story_defs = [
        {"Tower": "T1", "Story": s, "Height": h, "Elevation": e}
        for s, e, h, *_ in story_rows_spec
    ]
    tower_defs = [{"Tower": "T1", "BSName": "Base", "BSElev": "0"}]

    combo_rows = [
        {"Name": w_combo, "Type": "Linear Add", "LoadName": dp, "SF": "1"}
        for dp in prof["weight_dead_patterns"]
    ]
    for idx, row in enumerate(combo_rows):
        if idx > 0:
            row["Type"] = "None"
    combo_rows.append({"Name": w_combo, "Type": "None", "LoadName": roles["live_load_pattern"], "SF": "0.3"})

    w_story_rows = [
        {"Story": s, "OutputCase": w_combo, "CaseType": "Combination", "Location": "Bottom", "P": wp, "VX": "0", "VY": "0"}
        for s, _e, _h, wp, *_ in story_rows_spec
        if wp is not None
    ]
    rs_story_rows = []
    drift_rows = []
    for s, _e, _h, _wp, vx, vy, dr in story_rows_spec:
        if vx is not None:
            rs_story_rows.append({"Story": s, "OutputCase": x_case, "CaseType": "LinRespSpec", "StepType": "Max", "Location": "Bottom", "VX": vx, "VY": "0"})
        if vy is not None:
            rs_story_rows.append({"Story": s, "OutputCase": y_case, "CaseType": "LinRespSpec", "StepType": "Max", "Location": "Bottom", "VX": "0", "VY": vy})
        if dr is not None:
            drift_rows.append({"Story": s, "OutputCase": x_case, "CaseType": "LinRespSpec", "StepType": "Max", "Direction": "X", "Avg Drift": dr})
            drift_rows.append({"Story": s, "OutputCase": y_case, "CaseType": "LinRespSpec", "StepType": "Max", "Direction": "Y", "Avg Drift": dr})

    mass_rows = [{"Story": s, "UX": "100", "UY": "100"} for s, *_ in story_rows_spec]
    if base_mass_ux is not None:
        mass_rows.append({"Story": "Base", "UX": base_mass_ux, "UY": base_mass_ux})

    rs_src = sealed({
        "Story Definitions": _tbl("Story Definitions", ["Tower", "Story", "Height", "Elevation"], story_defs, {"Height": "m", "Elevation": "m"}),
        "Tower and Base Story Definitions": _tbl("Tower and Base Story Definitions", ["Tower", "BSName", "BSElev"], tower_defs, {"BSElev": "m"}),
        "Load Combination Definitions": _tbl("Load Combination Definitions", ["Name", "Type", "LoadName", "SF"], combo_rows),
        "Story Forces": _tbl("Story Forces", ["Story", "OutputCase", "CaseType", "StepType", "Location", "VX", "VY"], rs_story_rows, {"VX": "kN", "VY": "kN"}),
        "Story Max Over Avg Drifts": _tbl("Story Max Over Avg Drifts", ["Story", "OutputCase", "CaseType", "StepType", "Direction", "Avg Drift"], drift_rows, {"Avg Drift": "m"}),
        "Base Reactions": _tbl("Base Reactions", ["OutputCase", "CaseType", "StepType", "FZ"], [
            {"OutputCase": x_case, "CaseType": "LinRespSpec", "StepType": "Max", "FZ": "0"},
            {"OutputCase": y_case, "CaseType": "LinRespSpec", "StepType": "Max", "FZ": "0"},
        ], {"FZ": "kN"}),
        "Mass Summary by Story": _tbl("Mass Summary by Story", ["Story", "UX", "UY"], mass_rows, {"UX": "ton", "UY": "ton"}),
    }, model=model)

    w_src = sealed({
        "Story Forces": _tbl("Story Forces", ["Story", "OutputCase", "CaseType", "Location", "P"], w_story_rows, {"P": "kN"}),
        "Base Reactions": _tbl("Base Reactions", ["OutputCase", "CaseType", "FZ"], [
            {"OutputCase": w_combo, "CaseType": "Combination", "FZ": base_fz},
        ], {"FZ": "kN"}),
    }, model=model)

    capture = {
        "schema": CAPTURE_SCHEMA,
        "status": "CAPTURED",
        "same_sapmodel_session": True,
        "model_locked": True,
        "model_units_code": 6,
        "combination_selection_restored": True,
        "analysis_generation_proven": False,
        "configuration_approved": False,
        "model": model,
        "model_profile": profile_id,
        "case_roles": dict(roles),
        "configuration": {
            "x_case": x_case,
            "y_case": y_case,
            "weight_combo": w_combo,
            "R": "6",
            "D": "2.5",
            "Ch": "0.5",
            "live_model_basename": "SYNTHETIC_BUILDING.EDB",
        },
        "spectrum_source": rs_src,
        "weight_source": w_src,
    }
    return {
        "model_profile": profile_id,
        "case_roles": dict(roles),
        "r08_second_order_source": capture,
    }


class TestFaz1R08RadyeAutodetectAndParams(unittest.TestCase):
    def test_detect_model_profile_identifies_all_bundled_profiles(self) -> None:
        for pid in NAMED_MODEL_PROFILES:
            prof = load_model_profile(pid)
            book = resolve_combo_book_profile(prof["combo_book_profile"])
            roles = prof["case_roles"]
            specs = [roles["spectrum_case_x"], roles["spectrum_case_y"]]
            ts = prof.get("two_stage_basement_spectrum")
            if ts:
                specs.extend([ts["lower_x"], ts["lower_y"], ts["upper_x"], ts["upper_y"]])
            combos = {prof["weight_combination"]}
            for fam in book["families"].values():
                combos.update(fam["names"])
            pats = [*prof["dead_load_patterns"], roles["live_load_pattern"]]
            det = detect_model_profile(
                defined_combination_names=sorted(combos),
                spectrum_case_names=sorted(set(specs)),
                load_patterns=pats,
            )
            self.assertEqual(det["status"], "MATCHED", f"{pid}: {det}")
            self.assertEqual(det["profile_id"], pid)

        unmatched = detect_model_profile(
            defined_combination_names=["RANDOM_COMBO"],
            spectrum_case_names=["EQ_UNKNOWN_X", "EQ_UNKNOWN_Y"],
        )
        self.assertEqual(unmatched["status"], "UNMATCHED")
        self.assertIsNone(unmatched["profile_id"])

    def test_spectrum_eccentricity_diagnostic_check(self) -> None:
        prof = load_model_profile("ETEX_TBDY2018_SINGLE_STAGE_V2")
        # EccenRatio = 0 and missing beta scaling -> FAIL closed
        snap_zero = {
            "preflight_inputs": {
                "spectrum_definitions": {
                    "SPECUSTX": {"axis": "U1", "eccen_ratio": 0.0},
                    "SPECUSTY": {"axis": "U2", "eccen_ratio": 0.0},
                }
            }
        }
        res_zero = _check_spectrum_axis_and_scaling(snap_zero, prof)
        self.assertEqual(res_zero["status"], "FAIL")
        self.assertFalse(res_zero["details"]["all_eccentricity_ge_5_pct"])
        self.assertEqual(res_zero["details"]["eccentricity_below_5_pct"], ["SPECUSTX", "SPECUSTY"])
        self.assertTrue(any("TBDY_4_5_10_2_ECCENTRICITY_BELOW_5_PCT" in r for r in res_zero["reasons"]))
        self.assertIn("BETA_SCALING_PENDING_V08", res_zero["reasons"])

        # EccenRatio = 0.05 + recorded beta scaling -> clean PASS without reasons
        snap_ok = {
            "preflight_inputs": {
                "spectrum_definitions": {
                    "SPECUSTX": {"axis": "U1", "eccen_ratio": 0.05},
                    "SPECUSTY": {"axis": "U2", "eccen_ratio": 0.05},
                },
                "base_shear_scaling": {"beta_x": 1.0, "beta_y": 1.0},
            }
        }
        res_ok = _check_spectrum_axis_and_scaling(snap_ok, prof)
        self.assertEqual(res_ok["status"], "PASS")
        self.assertTrue(res_ok["details"]["all_eccentricity_ge_5_pct"])
        self.assertEqual(res_ok["reasons"], [])

        # Omitted eccen_ratio with recorded beta scaling -> legacy shape preserved
        snap_legacy = {
            "preflight_inputs": {
                "spectrum_definitions": {
                    "SPECUSTX": {"axis": "U1"},
                    "SPECUSTY": {"axis": "U2"},
                },
                "base_shear_scaling": {"beta_x": 1.0, "beta_y": 1.0},
            }
        }
        res_legacy = _check_spectrum_axis_and_scaling(snap_legacy, prof)
        self.assertEqual(res_legacy["status"], "PASS")
        self.assertNotIn("eccen_ratio_by_case", res_legacy["details"])

    def test_r08_mode_b_mat_spring_excess_and_trailing_substructure(self) -> None:
        # Mode B: base_fz > weight_last + trailing non-cumulative & missing substructure stories
        snap = _build_r08_snapshot(
            profile_id="ETEX_TBDY2018_SINGLE_STAGE_V2",
            base_fz="70000",
            base_mass_ux="2000",
            story_rows_spec=[
                ("S3", "9.0", "3.0", "15000", "2000", "2000", "0.002"),
                ("S2", "6.0", "3.0", "750", "500", "500", None),     # trailing substructure
                ("S1", "3.0", "3.0", None, None, None, None),        # missing base-mat story
            ],
        )
        res = bind_story_second_order(snap["r08_second_order_source"])
        self.assertEqual(res["status"], "NUMERIC_PRECHECK_UNAPPROVED")
        self.assertEqual(res["weight_balance_mode"], "MAT_OR_SPRING_SUBSTRUCTURE_EXCESS_OBSERVED")
        self.assertEqual(Decimal(res["substructure_gravity_kn"]), Decimal("55000"))
        self.assertEqual(res["base_mass_weight_kn"], "19613.30")
        self.assertEqual(res["evaluated_story_direction_count"], 2)
        self.assertEqual(len(res["missing_story_direction"]), 4)

        # Mode B: base_fz < weight_last MUST still fail closed
        snap_under = _build_r08_snapshot(
            profile_id="ETEX_TBDY2018_SINGLE_STAGE_V2",
            base_fz="10000",
            story_rows_spec=[
                ("S2", "6.0", "3.0", "15000", "2000", "2000", "0.002"),
            ],
        )
        res_under = bind_story_second_order(snap_under["r08_second_order_source"])
        self.assertEqual(res_under["status"], "BLOCKED_SOURCE_INVALID")
        self.assertEqual(res_under["reason_codes"], ["R08_WGHT_BASE_STORY_BALANCE_MISMATCH"])

        # Mode B: interior gap above a valid lower story MUST still fail closed
        snap_gap = _build_r08_snapshot(
            profile_id="ETEX_TBDY2018_SINGLE_STAGE_V2",
            base_fz="30000",
            story_rows_spec=[
                ("S3", "9.0", "3.0", "10000", "1000", "1000", "0.002"),
                ("S2", "6.0", "3.0", None, "1500", "1500", "0.002"),  # interior gap!
                ("S1", "3.0", "3.0", "25000", "2000", "2000", "0.002"),
            ],
        )
        res_gap = bind_story_second_order(snap_gap["r08_second_order_source"])
        self.assertEqual(res_gap["status"], "BLOCKED_SOURCE_INVALID")
        self.assertEqual(res_gap["reason_codes"], ["R08_INTERIOR_STORY_WEIGHT_GAP"])

        # Mode A: base_fz > weight_last MUST remain strictly fail-closed
        snap_mode_a = _build_r08_snapshot(
            profile_id="YENI_TEMPLATE_V1",
            base_fz="25000",
            story_rows_spec=[
                ("S1", "3.0", "3.0", "15000", "2000", "2000", "0.002"),
            ],
        )
        res_a = bind_story_second_order(snap_mode_a["r08_second_order_source"])
        self.assertEqual(res_a["status"], "BLOCKED_SOURCE_INVALID")
        self.assertEqual(res_a["reason_codes"], ["R08_WGHT_BASE_STORY_BALANCE_MISMATCH"])


if __name__ == "__main__":
    unittest.main()
