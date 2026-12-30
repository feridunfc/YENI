"""Tests for model profiles, TBDY pre-flight model audit gate, and Mode B hardcode removal."""
from copy import deepcopy
import inspect
from pathlib import Path
import re
import unittest

from tbdy_next.engineering import g2_contract
from tbdy_next.engineering.design_assignments import load_combo_book_profile
from tbdy_next.engineering.model_audit_gate import audit_tbdy_model_preflight
from tbdy_next.engineer_summary_superstructure import build_wall_overturning_alpha_s
from tbdy_next.model_profile import (
    ModelProfileError,
    load_model_profile,
    resolve_model_profile,
    validate_model_profile,
)
from tbdy_next.preflight_capture import (
    build_preflight_snapshot_from_tables,
    classify_area_property_role,
)
from tbdy_next.etabs_source_gateway_windows import capture as gateway_capture
from tbdy_next.story_second_order import _weight_terms

ROOT = Path(__file__).resolve().parents[1]


def _tbl(rows):
    return {"status": "CAPTURED", "rows": rows, "row_count": len(rows)}


def _combo_setup_for(combo_profile_id: str) -> dict:
    prof = load_combo_book_profile(combo_profile_id)
    names = []
    audit = []
    for prim in prof.get("primitives", ()):
        names.append(prim)
        audit.append({"combination": prim, "operator": "Linear Add", "spectral_case_references": []})
    seen = set(names)
    for fam in prof["families"].values():
        for name in fam["names"]:
            if name in seen:
                continue
            seen.add(name)
            names.append(name)
            refs = ["SPEC_X"] if fam["spectrum"] else []
            audit.append({"combination": name, "operator": "Linear Add", "spectral_case_references": refs})
    for role in prof.get("envelope_roles", {}).values():
        env_name = role["name"]
        if env_name in seen:
            continue
        seen.add(env_name)
        names.append(env_name)
        audit.append({"combination": env_name, "operator": "Envelope", "spectral_case_references": []})
    return {
        "definition_coverage_known": True,
        "defined_combination_names": sorted(names),
        "combination_audit": audit,
    }


def _valid_snapshot(profile_id: str, *, col_imod: float = 0.70, beam_imod: float = 0.35) -> dict:
    prof = load_model_profile(profile_id)
    roles = prof["case_roles"]
    req_patterns = [*prof["dead_load_patterns"], roles["live_load_pattern"]]
    req_cases = [
        roles["spectrum_case_x"],
        roles["spectrum_case_y"],
    ]
    eq_cases = prof.get("equivalent_static_cases")
    if isinstance(eq_cases, dict):
        req_cases.extend((eq_cases["X"], eq_cases["Y"]))
    vert = prof.get("vertical_seismic_case")
    if isinstance(vert, dict):
        req_cases.append(vert["name"])
    spec_defs = {
        roles["spectrum_case_x"]: {"axis": "U1"},
        roles["spectrum_case_y"]: {"axis": "U2"},
    }
    if isinstance(vert, dict) and vert.get("kind") == "spectrum":
        spec_defs[vert["name"]] = {"axis": "U3"}
    ts = prof.get("two_stage_basement_spectrum")
    if ts:
        for k, ax in (("lower_x", "U1"), ("lower_y", "U2"), ("upper_x", "U1"), ("upper_y", "U2")):
            req_cases.append(ts[k])
            spec_defs[ts[k]] = {"axis": ax}
        if ts.get("vertical"):
            req_cases.append(ts["vertical"])
            spec_defs[ts["vertical"]] = {"axis": "U3"}
    stories = (
        [
            {"name": "BODRUM", "is_base": True, "height_m": None},
            {"name": "ZEMIN", "is_base": False, "height_m": 4.0},
            {"name": "KAT1", "is_base": False, "height_m": 3.5},
        ]
        if profile_id == "ETEX_TBDY2018_V1"
        else [
            {"name": "Base", "is_base": True, "height_m": None},
            {"name": "+0.00", "is_base": False, "height_m": 4.5},
            {"name": "+4.50", "is_base": False, "height_m": 4.5},
        ]
    )
    setup = _combo_setup_for(prof["combo_book_profile"])
    names = setup["defined_combination_names"]
    audit = setup["combination_audit"]
    ts = prof.get("two_stage_basement_spectrum")
    lower_x = ts["lower_x"] if ts else roles["spectrum_case_x"]
    lower_y = ts["lower_y"] if ts else roles["spectrum_case_y"]
    spec_x = roles["spectrum_case_x"]
    spec_y = roles["spectrum_case_y"]
    dead_p = prof["dead_load_patterns"][0]
    live_p = roles["live_load_pattern"]
    combo_rows: list[dict[str, str]] = []
    seis_idx = 0
    for nm in sorted(names):
        entry = next((r for r in audit if r["combination"] == nm), None)
        if not entry:
            continue
        if entry["operator"] == "Envelope":
            combo_rows.append({"Name": nm, "Type": "Envelope", "LoadName": dead_p, "SF": "1"})
        elif entry["spectral_case_references"]:
            use_lower = bool(ts and (nm.startswith("EA") or "Alt" in nm or "Bap" in nm or "Temel" in nm))
            sx_name = lower_x if use_lower else spec_x
            sy_name = lower_y if use_lower else spec_y
            sx_sf, sy_sf = ("1", "0.3") if (seis_idx % 2 == 0) else ("0.3", "1")
            seis_idx += 1
            combo_rows.append({"Name": nm, "Type": "Linear Add", "LoadName": dead_p, "SF": "1"})
            combo_rows.append({"Name": nm, "Type": "None", "LoadName": live_p, "SF": "1"})
            combo_rows.append({"Name": nm, "Type": "None", "LoadName": sx_name, "SF": sx_sf})
            combo_rows.append({"Name": nm, "Type": "None", "LoadName": sy_name, "SF": sy_sf})
        else:
            combo_rows.append({"Name": nm, "Type": "Linear Add", "LoadName": dead_p, "SF": "1.4"})
    return {
        "model_profile": profile_id,
        "capture_metadata": {
            "units": 6,
            "model_locked": True,
            "analysis_generation_proven": True,
        },
        "analysis_setup": setup,
        "preflight_inputs": {
            "defined_load_patterns": sorted(set(req_patterns)),
            "defined_case_names": sorted(set(req_cases)),
            "modal_participation": {"ux_cumulative": 0.96, "uy_cumulative": 0.955},
            "spectrum_definitions": spec_defs,
            "base_shear_scaling": {"beta_x": 1.0, "beta_y": 1.0},
            "combination_rows": combo_rows,
            "area_property_modifiers": [
                {"name": "Wall_30cm", "role": "wall", "f11": 0.5, "f22": 0.5, "f12": 0.5, "m11": 0.25, "m22": 0.25, "m12": 0.25},
                {"name": "BsmntWall_40cm", "role": "basement_wall", "f11": 0.5, "f22": 0.5, "f12": 0.5, "m11": 0.25, "m22": 0.25, "m12": 0.25},
                {"name": "Slab_d=20", "role": "slab", "f11": 0.25, "f22": 0.25, "f12": 0.25, "m11": 0.25, "m22": 0.25, "m12": 0.25},
            ],
            "area_assignment_modifier_overrides": [],
            "area_assignment_modifier_table_status": "EMPTY_TABLE",
            "stories": stories,
        },
        "geometry_capture": {
            "tables": {
                "SECTION_SUMMARY": _tbl([
                    {"Name": "C1", "DesignType": "Column", "I2Mod": col_imod, "I3Mod": col_imod, "AMod": 1.0, "JMod": 1.0},
                    {"Name": "B1", "DesignType": "Beam", "I2Mod": beam_imod, "I3Mod": beam_imod, "AMod": 1.0, "JMod": 1.0},
                ]),
                "RECTANGULAR_SECTIONS": _tbl([]),
                "SECTION_ASSIGNMENTS": _tbl([
                    {"UniqueName": "1", "SectProp": "C1"},
                    {"UniqueName": "2", "SectProp": "B1"},
                ]),
                "COLUMN_CONNECTIVITY": _tbl([{"UniqueName": "1"}]),
                "BEAM_CONNECTIVITY": _tbl([{"UniqueName": "2"}]),
            }
        },
    }


class ModelProfileTests(unittest.TestCase):
    def test_named_profiles_load_and_default_is_mode_a(self):
        self.assertEqual(resolve_model_profile(None)["id"], "YENI_TEMPLATE_V1")
        etex = load_model_profile("ETEX_TBDY2018_V1")
        self.assertEqual(etex["mode"], "MODE_B_GENERAL")
        self.assertEqual(etex["weight_combination"], "G+0.3Q")
        self.assertEqual(etex["two_stage_basement_spectrum"]["lower_x"], "SPECX_ALT")

    def test_invalid_profiles_rejected(self):
        with self.assertRaisesRegex(ModelProfileError, "UNKNOWN_MODEL_PROFILE"):
            load_model_profile("NO_SUCH")
        with self.assertRaisesRegex(ModelProfileError, "MODEL_PROFILE_INVALID_TYPE"):
            resolve_model_profile(42)
        base = deepcopy(load_model_profile("YENI_TEMPLATE_V1"))
        with self.assertRaisesRegex(ModelProfileError, "MODE_INVALID"):
            validate_model_profile({**base, "mode": "OTHER"})
        with self.assertRaisesRegex(ModelProfileError, "MODIFIER_RANGE_INVALID"):
            validate_model_profile({**base, "table_4_2_modifiers": {**base["table_4_2_modifiers"], "beam": 1.5}})
        with self.assertRaisesRegex(ModelProfileError, "DEAD_PATTERNS_INVALID"):
            validate_model_profile({**base, "dead_load_patterns": ["DL", "DL"]})
        with self.assertRaisesRegex(ModelProfileError, "EQ_STATIC_CASES_INVALID"):
            validate_model_profile({**base, "equivalent_static_cases": {"X": "EX", "Y": "EX"}})
        with self.assertRaisesRegex(ModelProfileError, "VERTICAL_SEISMIC_INVALID"):
            validate_model_profile({**base, "vertical_seismic_case": {"name": "EDZ", "kind": "modal"}})
        with self.assertRaisesRegex(ModelProfileError, "BASEMENT_WALL_MODIFIERS_INVALID"):
            validate_model_profile({**base, "basement_wall_modifiers": {"in_plane": 1.2, "out_of_plane": 0.5}})
        with self.assertRaisesRegex(ModelProfileError, "BASEMENT_WALL_MODIFIERS_INVALID"):
            validate_model_profile({**base, "basement_wall_modifiers": {"in_plane": True, "out_of_plane": 0.5}})

    def test_single_stage_etex_profile_loads(self):
        single = load_model_profile("ETEX_TBDY2018_SINGLE_STAGE_V1")
        self.assertEqual(single["mode"], "MODE_B_GENERAL")
        self.assertIsNone(single["equivalent_static_cases"])
        self.assertIsNone(single["two_stage_basement_spectrum"])
        self.assertEqual(single["vertical_seismic_case"], {"name": "EDZ", "kind": "static"})
        self.assertEqual(single["basement_wall_modifiers"], {"in_plane": 0.8, "out_of_plane": 0.5})
        self.assertEqual(single["weight_combination"], "G+nQ")


class PreflightAuditGateTests(unittest.TestCase):
    def test_mode_a_and_mode_b_qualify_when_complete(self):
        for pid in ("YENI_TEMPLATE_V1", "ETEX_TBDY2018_V1", "ETEX_TBDY2018_SINGLE_STAGE_V1"):
            out = audit_tbdy_model_preflight(_valid_snapshot(pid))
            self.assertEqual(out["check_count"], 7)
            self.assertEqual(out["status_counts"], {"PASS": 7}, msg=str(out["checks"]))
            self.assertEqual(out["gate_decision"], "QUALIFIED_FOR_CALCULATION")
            self.assertTrue(out["eligible_for_calculation"])
            self.assertEqual(out["formal_compliance"], "NOT_PROVEN")
            self.assertEqual(out["engineering_release"], "NOT_READY")

    def test_single_stage_missing_static_vertical_case_rejected(self):
        snap = _valid_snapshot("ETEX_TBDY2018_SINGLE_STAGE_V1")
        snap["preflight_inputs"]["defined_case_names"].remove("EDZ")
        out = audit_tbdy_model_preflight(snap)
        self.assertEqual(out["gate_decision"], "REJECTED_MODEL_DEFECT")
        lc_check = next(c for c in out["checks"] if c["id"] == "load_patterns_and_cases")
        self.assertIn("MISSING_LOAD_CASES:EDZ", lc_check["reasons"])

    def test_area_property_modifiers_pass_fail_and_malformed(self):
        valid_area = [
            {"name": "Wall_30cm", "role": "wall", "f11": 0.5, "f22": 0.5, "f12": 0.5, "m11": 0.25, "m22": 0.25, "m12": 0.25},
            {"name": "BsmntWall_40cm", "role": "basement_wall", "f11": 0.5, "f22": 0.5, "f12": 0.5, "m11": 0.25, "m22": 0.25, "m12": 0.25},
            {"name": "Slab_d=20", "role": "slab", "f11": 0.25, "f22": 0.25, "f12": 0.25, "m11": 0.25, "m22": 0.25, "m12": 0.25},
        ]
        snap = _valid_snapshot("ETEX_TBDY2018_SINGLE_STAGE_V1")
        snap["preflight_inputs"]["area_property_modifiers"] = valid_area
        out = audit_tbdy_model_preflight(snap)
        self.assertEqual(out["gate_decision"], "QUALIFIED_FOR_CALCULATION")
        mod_check = next(c for c in out["checks"] if c["id"] == "cracked_section_modifiers")
        self.assertTrue(mod_check["details"]["wall_slab_modifiers_audited"])
        self.assertTrue(mod_check["details"]["all_area_properties_match_table_4_2"])
        self.assertEqual(mod_check["details"]["area_properties_checked"], 3)
        self.assertEqual(mod_check["details"]["basement_wall_modifier_basis"], "TBDY_TABLE_4_2")

        for bad_idx, bad_field, bad_val in ((0, "f11", 1.0), (1, "f12", 0.8), (2, "m11", 1.0)):
            s_bad = deepcopy(snap)
            s_bad["preflight_inputs"]["area_property_modifiers"][bad_idx][bad_field] = bad_val
            res = audit_tbdy_model_preflight(s_bad)
            self.assertEqual(res["gate_decision"], "REJECTED_MODEL_DEFECT")
            mc = next(c for c in res["checks"] if c["id"] == "cracked_section_modifiers")
            self.assertIn("AREA_TABLE_4_2_MODIFIERS_MISMATCHED", mc["reasons"])

        for malformed in ([], [{"name": "W", "role": "roof", "f11": 0.5, "f22": 0.5, "f12": 0.5, "m11": 0.25, "m22": 0.25, "m12": 0.25}],
                          [{**valid_area[0], "f11": float("nan")}], [{**valid_area[0], "m12": True}]):
            s_mal = deepcopy(snap)
            s_mal["preflight_inputs"]["area_property_modifiers"] = malformed
            res = audit_tbdy_model_preflight(s_mal)
            self.assertEqual(res["gate_decision"], "HOLD_MISSING_INPUT")
            mc = next(c for c in res["checks"] if c["id"] == "cracked_section_modifiers")
            self.assertIn("AREA_MODIFIERS_MALFORMED", mc["reasons"])

    def test_missing_generation_or_tables_hold(self):
        snap = _valid_snapshot("ETEX_TBDY2018_V1")
        snap["capture_metadata"]["analysis_generation_proven"] = False
        del snap["geometry_capture"]
        out = audit_tbdy_model_preflight(snap)
        self.assertEqual(out["gate_decision"], "HOLD_MISSING_INPUT")
        self.assertFalse(out["eligible_for_calculation"])

    def test_each_defect_triggers_rejection(self):
        def decision(mutator):
            s = _valid_snapshot("ETEX_TBDY2018_V1")
            mutator(s)
            out = audit_tbdy_model_preflight(s)
            self.assertFalse(out["eligible_for_calculation"])
            return out["gate_decision"]

        self.assertEqual(decision(lambda s: s["capture_metadata"].update(model_locked=False)), "REJECTED_MODEL_DEFECT")
        self.assertEqual(decision(lambda s: s["capture_metadata"].update(units=12)), "REJECTED_MODEL_DEFECT")
        self.assertEqual(decision(lambda s: s["capture_metadata"].update(units=6.0)), "REJECTED_MODEL_DEFECT")
        self.assertEqual(decision(lambda s: s["capture_metadata"].update(units=float("nan"))), "REJECTED_MODEL_DEFECT")
        self.assertEqual(decision(lambda s: s["preflight_inputs"].update(modal_participation={"ux_cumulative": 1.05, "uy_cumulative": 0.96})), "HOLD_MISSING_INPUT")
        self.assertEqual(decision(lambda s: s["preflight_inputs"]["stories"].append({"name": "BASE2", "is_base": True, "height_m": None})), "REJECTED_MODEL_DEFECT")
        self.assertEqual(decision(lambda s: s["preflight_inputs"]["defined_load_patterns"].remove("SDL")), "REJECTED_MODEL_DEFECT")
        self.assertEqual(decision(lambda s: s["preflight_inputs"]["modal_participation"].update(uy_cumulative=0.91)), "REJECTED_MODEL_DEFECT")
        self.assertEqual(decision(lambda s: s["preflight_inputs"]["spectrum_definitions"]["SPECX_UST"].update(axis="U2")), "REJECTED_MODEL_DEFECT")
        self.assertEqual(decision(lambda s: s["preflight_inputs"]["stories"].append({"name": "KAT1", "is_base": False, "height_m": 3.0})), "REJECTED_MODEL_DEFECT")
        self.assertEqual(decision(lambda s: s["preflight_inputs"]["stories"].append({"name": "BAD", "is_base": False, "height_m": 0.0})), "REJECTED_MODEL_DEFECT")
        self.assertEqual(decision(lambda s: s["analysis_setup"]["combination_audit"].clear()), "REJECTED_MODEL_DEFECT")
        bad_mod = audit_tbdy_model_preflight(_valid_snapshot("ETEX_TBDY2018_V1", beam_imod=1.0))
        self.assertEqual(bad_mod["gate_decision"], "REJECTED_MODEL_DEFECT")


class ModeBHardcodeRemovalTests(unittest.TestCase):
    def test_weight_terms_follow_model_profile(self):
        mode_a = load_model_profile("YENI_TEMPLATE_V1")
        etex = load_model_profile("ETEX_TBDY2018_V1")
        self.assertIn("LC_DL", _weight_terms(mode_a["case_roles"], mode_a))
        etex_terms = _weight_terms(etex["case_roles"], etex)
        self.assertIn("DL", etex_terms)
        self.assertIn("DL_Temel", etex_terms)
        self.assertIn("LL", etex_terms)
        self.assertNotIn("LC_DL", etex_terms)

    def test_overturning_alpha_s_uses_dynamic_storey_names(self):
        report = {
            "building_design": {"wall_sections": {"batch": {
                "rows": [
                    {"pier": "P1", "story": "BODRUM", "overturning": {"X": {"magnitude_knm": 100.0}, "Y": {"magnitude_knm": 120.0}}},
                    {"pier": "P1", "story": "ZEMIN", "overturning": {"X": {"magnitude_knm": 80.0}, "Y": {"magnitude_knm": 90.0}}},
                ],
                "modal_base": {"base_reactions": [
                    {"direction": "X", "native_moment_knm": 200.0},
                    {"direction": "Y", "native_moment_knm": 200.0},
                ]},
            }}},
            "equivalent_storey_forces": {"directions": [
                {"axis": "X", "rows": [
                    {"story": "BODRUM", "height_above_base_m": 0.0, "fi_kn": 10.0},
                    {"story": "ZEMIN", "height_above_base_m": 4.0, "fi_kn": 50.0},
                ]},
                {"axis": "Y", "rows": [
                    {"story": "BODRUM", "height_above_base_m": 0.0, "fi_kn": 10.0},
                    {"story": "ZEMIN", "height_above_base_m": 4.0, "fi_kn": 50.0},
                ]},
            ]},
            "modal_base_shear_scaling": {"directions": []},
        }
        out = build_wall_overturning_alpha_s(report)
        self.assertTrue(any("BODRUM" in str(b) for b in out.get("bases", ())) or "BODRUM" in str(out))
        self.assertNotIn("+0.00", str(out))

    def test_drift_gate_no_bare_literals_in_refactored_files(self):
        rx_case = re.compile(r'["\'](LC_DL|LC_SDL|LC_WDL|LC_EQX|LC_EQY|WGHT|Grav_Service|Grav_Ult)["\']')
        for rel in (
            "src/tbdy_next/phase2_supplemental_capture.py",
            "src/tbdy_next/engineering/phase2_supplemental_binder.py",
        ):
            txt = (ROOT / rel).read_text(encoding="utf-8")
            self.assertEqual(rx_case.findall(txt), [], f"Bare literal left in {rel}")
        rx_story = re.compile(r'["\'](\+0\.00|\+4\.50)["\']')
        txt_rep = (ROOT / "src/tbdy_next/engineer_summary_superstructure.py").read_text(encoding="utf-8")
        self.assertEqual(rx_story.findall(txt_rep), [], "Bare +0.00/+4.50 left in engineer_summary_superstructure.py")


class PreflightCaptureAndGatewayTests(unittest.TestCase):
    def test_classify_area_property_role(self):
        self.assertEqual(classify_area_property_role("Wall_30cm", "wall"), "wall")
        self.assertEqual(classify_area_property_role("BsmntWall_40cm", "wall"), "basement_wall")
        self.assertEqual(classify_area_property_role("Bodrum_Perde", "wall"), "basement_wall")
        self.assertEqual(classify_area_property_role("MAT90", "slab"), "slab")

    def test_build_preflight_snapshot_offline_nested_combos_and_area_mods(self):
        combo_prof = load_combo_book_profile("ETEX_TBDY2018_V1")
        combo_rows = [
            {"Name": "G", "Type": "Linear Add", "LoadName": "DL", "SF": "1"},
            {"Name": "G", "Type": "None", "LoadName": "SDL", "SF": "1"},
            {"Name": "Q", "Type": "Linear Add", "LoadName": "LL", "SF": "1"},
            {"Name": "EQZ (2/3SdsG)", "Type": "Linear Add", "LoadName": "EDZ", "SF": "1"},
        ]
        for fam_name, fam in combo_prof["families"].items():
            if fam.get("zone") == "lower":
                continue
            for nm in fam["names"]:
                combo_rows.append({"Name": nm, "Type": "Linear Add", "LoadName": "G", "SF": "1"})
                if fam["spectrum"]:
                    combo_rows.append({"Name": nm, "Type": "None", "LoadName": "SPECX_UST", "SF": "1"})
                    combo_rows.append({"Name": nm, "Type": "None", "LoadName": "SPECY_UST", "SF": "0.3"})
        for role in combo_prof["envelope_roles"].values():
            if role["scope"] == "upper":
                combo_rows.append({"Name": role["name"], "Type": "Envelope", "LoadName": "G", "SF": "1"})

        snap = build_preflight_snapshot_from_tables(
            load_patterns=["DL", "SDL", "WDL", "LL"],
            load_cases=["DL", "SDL", "WDL", "LL", "SPECX_UST", "SPECY_UST", "EDZ", "Modal"],
            stories_rows=[{"Story": "+4.5", "Height": "4.5"}, {"Story": "0", "Height": "5.0"}],
            tower_rows=[{"BSName": "Base"}],
            spectrum_def_rows=[
                {"Name": "SPECX_UST", "LoadName": "U1", "Function": "SPECT_UST_X", "TransAccSF": "9.81"},
                {"Name": "SPECY_UST", "LoadName": "U2", "Function": "SPECT_UST_Y", "TransAccSF": "9.81"},
            ],
            combo_rows=combo_rows,
            section_summary_rows=[
                {"Name": "Column_80x80", "DesignType": "Column", "I2Mod": "0.7", "I3Mod": "0.7", "AMod": "1", "JMod": "1"},
                {"Name": "B40x70", "DesignType": "Beam", "I2Mod": "0.35", "I3Mod": "0.35", "AMod": "1", "JMod": "1"},
            ],
            rect_section_rows=[],
            section_assignment_rows=[
                {"UniqueName": "C1", "SectProp": "Column_80x80"},
                {"UniqueName": "B1", "SectProp": "B40x70"},
            ],
            column_connectivity_rows=[{"UniqueName": "C1"}],
            beam_connectivity_rows=[{"UniqueName": "B1"}],
            wall_property_rows=[{"Name": "Wall_30cm"}, {"Name": "BsmntWall_40cm"}],
            slab_property_rows=[{"Name": "Slab_d=20"}],
            area_modifiers_by_name={
                "Wall_30cm": [0.5, 0.5, 0.5, 0.25, 0.25, 0.25, 1.0, 1.0, 1.0, 1.0],
                "BsmntWall_40cm": [0.5, 0.5, 0.5, 0.25, 0.25, 0.25, 1.0, 1.0, 1.0, 1.0],
                "Slab_d=20": [0.25, 0.25, 0.25, 0.25, 0.25, 0.25, 1.0, 1.0, 1.0, 1.0],
            },
            modal_mass_rows=[{"SumUX": "0.99", "SumUY": "0.98"}],
            model_locked=True,
            units=6,
            analysis_generation_proven=False,
            model_profile="ETEX_TBDY2018_SINGLE_STAGE_V1",
        )
        snap["preflight_inputs"]["base_shear_scaling"] = {"beta_x": 1.0, "beta_y": 1.0}
        out_hold = audit_tbdy_model_preflight(snap, profile="ETEX_TBDY2018_SINGLE_STAGE_V1", scope="upper")
        self.assertEqual(out_hold["status_counts"], {"HOLD": 1, "PASS": 6}, msg=str(out_hold["checks"]))
        self.assertEqual(out_hold["gate_decision"], "HOLD_MISSING_INPUT")
        mc = next(c for c in out_hold["checks"] if c["id"] == "cracked_section_modifiers")
        self.assertTrue(mc["details"]["wall_slab_modifiers_audited"])

        snap["capture_metadata"]["analysis_generation_proven"] = True
        out_pass = audit_tbdy_model_preflight(snap, profile="ETEX_TBDY2018_SINGLE_STAGE_V1", scope="upper")
        self.assertEqual(out_pass["status_counts"], {"PASS": 7}, msg=str(out_pass["checks"]))
        self.assertEqual(out_pass["gate_decision"], "QUALIFIED_FOR_CALCULATION")

    def test_gateway_accepts_reordered_case_selection_and_restores(self):
        class ReorderingDb:
            def __init__(self):
                self.selected = ("Z_ORIG", "A_ORIG")
                self.keys = ("Story Definitions",)
            def GetAvailableTables(self):
                return (1, self.keys, self.keys, [0], [1], 0)
            def GetAllFieldsInTable(self, key):
                return (1, 1, ("Story",), ("Story",), ("Story",), ("",), [False], 0)
            def GetTableForDisplayArray(self, *args):
                return (1, 0, ("Story",), 1, ["0"], 0, 0)
            def GetLoadCasesSelectedForDisplay(self, *args):
                return (len(self.selected), list(self.selected), 0)
            def SetLoadCasesSelectedForDisplay(self, cases):
                self.selected = tuple(sorted(cases)) if cases != [""] else ()
                return 0

        class FakeSap:
            def __init__(self):
                self.DatabaseTables = ReorderingDb()
            def GetPresentUnits(self): return 6
            def GetModelIsLocked(self): return True
            def GetModelFilename(self, with_path): return "C:/models/test.EDB"

        sap = FakeSap()
        res = gateway_capture(sap, action="capture", exact=("Story Definitions",), cases=("Y_CASE", "X_CASE"))
        self.assertEqual(res["status"], "CAPTURED")
        self.assertTrue(res["selection_restored"])
        self.assertEqual(set(sap.DatabaseTables.selected), {"Z_ORIG", "A_ORIG"})


class G2FingerprintUnaffectedTests(unittest.TestCase):
    def test_mixed_rc_and_steel_beams_verified_and_fail_closed(self):
        snap = _valid_snapshot("ETEX_TBDY2018_SINGLE_STAGE_V1")
        tables = snap["geometry_capture"]["tables"]
        tables["SECTION_SUMMARY"]["rows"].append({
            "Name": "HE160A",
            "Material": "S355",
            "Shape": "Steel I/Wide Flange",
            "I2Mod": 1.0,
            "I3Mod": 1.0,
            "AMod": 1.0,
            "JMod": 1.0,
        })
        tables["SECTION_ASSIGNMENTS"]["rows"].append({"UniqueName": "3", "SectProp": "HE160A"})
        tables["BEAM_CONNECTIVITY"]["rows"].append({"UniqueName": "3"})

        res_ok = audit_tbdy_model_preflight(snap)
        self.assertEqual(res_ok["gate_decision"], "QUALIFIED_FOR_CALCULATION")
        mc_ok = next(c for c in res_ok["checks"] if c["id"] == "cracked_section_modifiers")
        self.assertEqual(mc_ok["details"]["non_rc_steel_section_count"], 1)
        self.assertTrue(mc_ok["details"]["all_steel_uncracked"])

        snap_cracked = deepcopy(snap)
        snap_cracked["geometry_capture"]["tables"]["SECTION_SUMMARY"]["rows"][-1]["I2Mod"] = 0.35
        res_cracked = audit_tbdy_model_preflight(snap_cracked)
        self.assertEqual(res_cracked["gate_decision"], "REJECTED_MODEL_DEFECT")
        mc_cracked = next(c for c in res_cracked["checks"] if c["id"] == "cracked_section_modifiers")
        self.assertFalse(mc_cracked["details"]["all_steel_uncracked"])

        snap_unknown = deepcopy(snap)
        snap_unknown["geometry_capture"]["tables"]["SECTION_SUMMARY"]["rows"][-1]["Shape"] = ""
        res_unknown = audit_tbdy_model_preflight(snap_unknown)
        self.assertEqual(res_unknown["gate_decision"], "REJECTED_MODEL_DEFECT")
        mc_unknown = next(c for c in res_unknown["checks"] if c["id"] == "cracked_section_modifiers")
        self.assertEqual(mc_unknown["details"]["non_rc_steel_section_count"], 0)
        self.assertFalse(mc_unknown["details"]["all_beams_match_0_35"])

    def test_durak1_files_outside_g2_fingerprint_list(self):
        src = inspect.getsource(g2_contract.frame_implementation_sha256)
        for rel in (
            "model_profile.py",
            "engineering/analysis_setup.py",
            "engineering/model_audit_gate.py",
            "preflight_capture.py",
            "etabs_source_gateway_windows.py",
            "story_second_order.py",
            "engineering/phase2_supplemental_binder.py",
            "phase2_supplemental_capture.py",
            "engineer_summary_superstructure.py",
        ):
            self.assertNotIn(rel, src)


if __name__ == "__main__":
    unittest.main()
