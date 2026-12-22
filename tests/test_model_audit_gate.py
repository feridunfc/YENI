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
        prof["equivalent_static_cases"]["X"],
        prof["equivalent_static_cases"]["Y"],
    ]
    spec_defs = {
        roles["spectrum_case_x"]: {"axis": "U1"},
        roles["spectrum_case_y"]: {"axis": "U2"},
    }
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
    return {
        "model_profile": profile_id,
        "capture_metadata": {
            "units": 6,
            "model_locked": True,
            "analysis_generation_proven": True,
        },
        "analysis_setup": _combo_setup_for(prof["combo_book_profile"]),
        "preflight_inputs": {
            "defined_load_patterns": sorted(set(req_patterns)),
            "defined_case_names": sorted(set(req_cases)),
            "modal_participation": {"ux_cumulative": 0.96, "uy_cumulative": 0.955},
            "spectrum_definitions": spec_defs,
            "base_shear_scaling": {"beta_x": 1.0, "beta_y": 1.0},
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


class PreflightAuditGateTests(unittest.TestCase):
    def test_mode_a_and_mode_b_qualify_when_complete(self):
        for pid in ("YENI_TEMPLATE_V1", "ETEX_TBDY2018_V1"):
            out = audit_tbdy_model_preflight(_valid_snapshot(pid))
            self.assertEqual(out["check_count"], 7)
            self.assertEqual(out["status_counts"], {"PASS": 7}, msg=str(out["checks"]))
            self.assertEqual(out["gate_decision"], "QUALIFIED_FOR_CALCULATION")
            self.assertTrue(out["eligible_for_calculation"])
            self.assertEqual(out["formal_compliance"], "NOT_PROVEN")
            self.assertEqual(out["engineering_release"], "NOT_READY")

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


class G2FingerprintUnaffectedTests(unittest.TestCase):
    def test_durak1_files_outside_g2_fingerprint_list(self):
        src = inspect.getsource(g2_contract.frame_implementation_sha256)
        for rel in (
            "model_profile.py",
            "engineering/model_audit_gate.py",
            "story_second_order.py",
            "engineering/phase2_supplemental_binder.py",
            "phase2_supplemental_capture.py",
            "engineer_summary_superstructure.py",
        ):
            self.assertNotIn(rel, src)


if __name__ == "__main__":
    unittest.main()
