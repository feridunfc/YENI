"""Unit tests for general two-stage Mode B model profile, combo book, and pre-flight hardening."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from tbdy_next.engineering.design_assignments import (
    design_assignments,
    project_role_catalog,
    resolve_combo_book_profile,
)
from tbdy_next.engineering.model_audit_gate import audit_tbdy_model_preflight
from tbdy_next.model_profile import ModelProfileError, resolve_model_profile
from tbdy_next.preflight_capture import (
    _resolve_modal_cases,
    build_preflight_snapshot_from_tables,
    classify_area_property_role,
)


def _synthetic_two_stage_combo_rows() -> list[dict[str, str]]:
    """Build a synthetic 89-combination two-stage space-delimited combo table."""
    rows: list[dict[str, str]] = []

    def add(name: str, op: str, refs: list[tuple[str, str]]) -> None:
        for idx, (ref, sf) in enumerate(refs):
            rows.append({
                "Name": name,
                "Type": op if idx == 0 else "None",
                "LoadName": ref,
                "SF": sf,
            })

    # Primitives and single-child envelope wrappers
    add("G", "Linear Add", [("DL", "1"), ("SDL", "1"), ("WDL", "1"), ("DLALT", "1"), ("SDLALT", "1"), ("WDLALT", "1"), ("DL_Temel", "1")])
    add("Q", "Linear Add", [("LL", "1"), ("LLALT", "1")])
    add("G+NQ", "Linear Add", [("G", "1"), ("Q", "0.3")])
    add("EQZ (2/3SdsG)", "Linear Add", [("G", "0.35")])
    add("EUX", "Envelope", [("SPECUSTX", "1")])
    add("EUY", "Envelope", [("SPECUSTY", "1")])
    add("EAX", "Envelope", [("SPECALTX", "1")])
    add("EAY", "Envelope", [("SPECALTY", "1")])

    # Static gravity / soil
    add("DSG1. G+Q", "Linear Add", [("G", "1"), ("Q", "1")])
    add("DSG2. 1.4G+1.6Q", "Linear Add", [("G", "1.4"), ("Q", "1.6")])
    add("DSG3. 1.4G+1.6Q+1.6Ho", "Linear Add", [("G", "1.4"), ("Q", "1.6"), ("Ho", "1.6")])
    add("DSG4. 0.9G+1.6Ho", "Linear Add", [("G", "0.9"), ("Ho", "1.6")])
    add("DSG5. G+1.2Q+1.2T", "Linear Add", [("G", "1"), ("Q", "1.2"), ("T", "1.2")])

    def add_seismic_block(zone_prefix: str, include_lower: bool) -> list[str]:
        created: list[str] = []
        base_refs = [("EAX", "1"), ("EAY", "0.3"), ("EUX", "1"), ("EUY", "0.3")] if include_lower else [("EUX", "1"), ("EUY", "0.3")]
        swap_refs = [("EAY", "1"), ("EAX", "0.3"), ("EUY", "1"), ("EUX", "0.3")] if include_lower else [("EUY", "1"), ("EUX", "0.3")]
        for h_tag, h_refs in (("", []), ("H", [("Hd", "1"), ("Ho", "1")])):
            specs = [
                (f"{zone_prefix}{h_tag}1", f"G+Q+{'H+' if h_tag else ''}EX+0.3EY+0.3EQZ", [("G", "1"), ("Q", "1"), *h_refs, *base_refs, ("EQZ (2/3SdsG)", "0.3")]),
                (f"{zone_prefix}{h_tag}2", f"G+Q+{'H+' if h_tag else ''}EY+0.3EX+0.3EQZ", [("G", "1"), ("Q", "1"), *h_refs, *swap_refs, ("EQZ (2/3SdsG)", "0.3")]),
                (f"{zone_prefix}{h_tag}3", f"0.9G+{'H+' if h_tag else ''}EX+0.3EY-0.3EQZ", [("G", "0.9"), *h_refs, *base_refs, ("EQZ (2/3SdsG)", "-0.3")]),
                (f"{zone_prefix}{h_tag}4", f"0.9G+{'H+' if h_tag else ''}EY+0.3EX-0.3EQZ", [("G", "0.9"), *h_refs, *swap_refs, ("EQZ (2/3SdsG)", "-0.3")]),
            ]
            for code, expr, refs in specs:
                nm = f"{code} {expr}"
                add(nm, "Linear Add", refs)
                created.append(nm)
            for idx_base, mult_tag in ((0, "D"), (4, "1.2D"), (8, "1.4D")):
                ov_specs = [
                    (f"{zone_prefix}{h_tag}D{idx_base + 1}", f"G+Q+{'H+' if h_tag else ''}{mult_tag}(EX+0.3EY)+0.3EQZ", [("G", "1"), ("Q", "1"), *h_refs, *base_refs, ("EQZ (2/3SdsG)", "0.3")]),
                    (f"{zone_prefix}{h_tag}D{idx_base + 2}", f"G+Q+{'H+' if h_tag else ''}{mult_tag}(EY+0.3EX)+0.3EQZ", [("G", "1"), ("Q", "1"), *h_refs, *swap_refs, ("EQZ (2/3SdsG)", "0.3")]),
                    (f"{zone_prefix}{h_tag}D{idx_base + 3}", f"0.9G+{'H+' if h_tag else ''}{mult_tag}(EX+0.3EY)-0.3EQZ", [("G", "0.9"), *h_refs, *base_refs, ("EQZ (2/3SdsG)", "-0.3")]),
                    (f"{zone_prefix}{h_tag}D{idx_base + 4}", f"0.9G+{'H+' if h_tag else ''}{mult_tag}(EY+0.3EX)-0.3EQZ", [("G", "0.9"), *h_refs, *swap_refs, ("EQZ (2/3SdsG)", "-0.3")]),
                ]
                for code, expr, refs in ov_specs:
                    nm = f"{code} {expr}"
                    add(nm, "Linear Add", refs)
                    created.append(nm)
        return created

    upper_all = add_seismic_block("EU", include_lower=False)
    lower_all = add_seismic_block("EA", include_lower=True)
    gravity_names = ["DSG1. G+Q", "DSG2. 1.4G+1.6Q", "DSG3. 1.4G+1.6Q+1.6Ho", "DSG4. 0.9G+1.6Ho", "DSG5. G+1.2Q+1.2T"]

    env_map = {
        "ENVE_Bap": gravity_names + [n for n in lower_all if "D" not in n.split()[0]],
        "ENVE_DosemeAlt": gravity_names + [n for n in lower_all if "D" not in n.split()[0]],
        "ENVE_DosemeUst": gravity_names + [n for n in upper_all if "D" not in n.split()[0]],
        "ENVE_EA-EAH": [n for n in lower_all if "D" not in n.split()[0]],
        "ENVE_EU-EUH": [n for n in upper_all if "D" not in n.split()[0]],
        "ENVE_EAD-EAHD": [n for n in lower_all if n.split()[0].endswith(("D1", "D2", "D3", "D4"))],
        "ENVE_EUD-EUHD": [n for n in upper_all if n.split()[0].endswith(("D1", "D2", "D3", "D4"))],
        "ENVE_PerdeAlt_1.2D": [n for n in lower_all if n.split()[0].endswith(("D5", "D6", "D7", "D8"))],
        "ENVE_PerdeAlt_1.4D": [n for n in lower_all if n.split()[0].endswith(("D9", "D10", "D11", "D12"))],
        "ENVE_PerdeUst_1.2D": [n for n in upper_all if n.split()[0].endswith(("D5", "D6", "D7", "D8"))],
        "ENVE_PerdeUst_1.4D": [n for n in upper_all if n.split()[0].endswith(("D9", "D10", "D11", "D12"))],
        "ENVE_Temel": gravity_names + [n for n in lower_all if n.split()[0].endswith(("D1", "D2", "D3", "D4"))],
    }
    for env_name, members in env_map.items():
        add(env_name, "Envelope", [(m, "1") for m in members])
    return rows


def _base_snapshot_kwargs(
    *,
    area_mods: dict[str, list[float]],
    area_assignment_rows: list[dict[str, str]] | None,
    modal_mass_rows: list[dict[str, str]],
    active_modal_case: str | None,
) -> dict:
    return {
        "load_patterns": ["DL", "SDL", "WDL", "LL", "DLALT", "SDLALT", "WDLALT", "DL_Temel", "Ho", "Hd", "T"],
        "load_cases": [
            "Modal_ÜstYapı", "Modal_Bodrum", "DL", "SDL", "WDL", "LL",
            "SPECUSTX", "SPECUSTY", "SPECALTX", "SPECALTY",
        ],
        "stories_rows": [{"Story": "100", "Height": "3.0"}, {"Story": "200", "Height": "3.0"}],
        "tower_rows": [{"BSName": "Base"}],
        "spectrum_def_rows": [
            {"Name": "SPECUSTX", "LoadName": "U1", "Function": "SPECT_UST_X", "TransAccSF": "12.0", "ModalCase": "Modal_ÜstYapı"},
            {"Name": "SPECUSTY", "LoadName": "U2", "Function": "SPECT_UST_Y", "TransAccSF": "13.0", "ModalCase": "Modal_ÜstYapı"},
            {"Name": "SPECALTX", "LoadName": "U1", "Function": "SPECT_ALT", "TransAccSF": "9.81", "ModalCase": "Modal_Bodrum"},
            {"Name": "SPECALTY", "LoadName": "U2", "Function": "SPECT_ALT", "TransAccSF": "9.81", "ModalCase": "Modal_Bodrum"},
        ],
        "combo_rows": _synthetic_two_stage_combo_rows(),
        "section_summary_rows": [
            {"Name": "S60x60", "Shape": "Concrete Rectangular", "I2Mod": "0.70", "I3Mod": "0.70", "AMod": "1.0", "JMod": "1.0"},
            {"Name": "K30x60", "Shape": "Concrete Rectangular", "I2Mod": "0.35", "I3Mod": "0.35", "AMod": "1.0", "JMod": "1.0"},
        ],
        "rect_section_rows": [
            {"Name": "S60x60", "DesignType": "Column"},
            {"Name": "K30x60", "DesignType": "Beam"},
        ],
        "section_assignment_rows": [
            {"UniqueName": "1", "SectProp": "S60x60"},
            {"UniqueName": "2", "SectProp": "K30x60"},
        ],
        "column_connectivity_rows": [{"UniqueName": "1"}],
        "beam_connectivity_rows": [{"UniqueName": "2"}],
        "wall_property_rows": [{"Name": "IP30"}, {"Name": "P30"}, {"Name": "P40"}],
        "slab_property_rows": [
            {"Name": "D20", "PropType": "Slab"},
            {"Name": "D30_UNUSED", "PropType": "Slab"},
            {"Name": "RADYE100", "PropType": "Slab"},
            {"Name": "BASE_MAT_A", "PropType": "Mat"},
        ],
        "area_modifiers_by_name": area_mods,
        "area_assignment_rows": area_assignment_rows,
        "modal_mass_rows": modal_mass_rows,
        "active_modal_case": active_modal_case,
        "model_locked": True,
        "units": 6,
        "generation_proof": {
            "status": "SINGLE_SESSION_GENERATION_PROVEN",
            "analysis_generation_proven": True,
        },
        "model_profile": "ETEX_TBDY2018_TWO_STAGE_V2",
    }


class TestStage3TwoStagePreflight(unittest.TestCase):
    def test_bundled_two_stage_profile_and_combo_book_validate(self) -> None:
        prof = resolve_model_profile("ETEX_TBDY2018_TWO_STAGE_V2")
        self.assertEqual(prof["id"], "ETEX_TBDY2018_TWO_STAGE_V2")
        self.assertEqual(prof["mode"], "MODE_B_GENERAL")
        self.assertEqual(prof["weight_combination"], "G+NQ")
        self.assertEqual(prof["two_stage_basement_spectrum"]["lower_x"], "SPECALTX")
        self.assertEqual(prof["two_stage_basement_spectrum"]["upper_y"], "SPECUSTY")
        book = resolve_combo_book_profile(prof["combo_book_profile"])
        self.assertEqual(book["id"], "ETEX_TBDY2018_TWO_STAGE_V2")
        self.assertEqual(len(book["groups"]), 12)
        self.assertEqual(len(book["envelope_roles"]), 12)

    def test_resolve_model_profile_from_json_file_and_fail_closed(self) -> None:
        prof = resolve_model_profile("ETEX_TBDY2018_TWO_STAGE_V2")
        with tempfile.TemporaryDirectory() as tmp:
            valid_path = Path(tmp) / "custom_profile.json"
            payload = dict(prof)
            payload["id"] = "CUSTOM_JSON_PROFILE"
            valid_path.write_text(json.dumps(payload), encoding="utf-8")
            loaded = resolve_model_profile(valid_path)
            self.assertEqual(loaded["id"], "CUSTOM_JSON_PROFILE")
            loaded_str = resolve_model_profile(str(valid_path))
            self.assertEqual(loaded_str["id"], "CUSTOM_JSON_PROFILE")

            bad_path = Path(tmp) / "broken_profile.json"
            bad_path.write_text("{not-json", encoding="utf-8")
            with self.assertRaises(ModelProfileError):
                resolve_model_profile(bad_path)

            missing_path = Path(tmp) / "missing_profile.json"
            with self.assertRaises(ModelProfileError):
                resolve_model_profile(missing_path)

    def test_two_stage_89_combo_catalog_matches_upper_and_lower(self) -> None:
        prof = resolve_model_profile("ETEX_TBDY2018_TWO_STAGE_V2")
        snap = build_preflight_snapshot_from_tables(
            **_base_snapshot_kwargs(
                area_mods={},
                area_assignment_rows=None,
                modal_mass_rows=[],
                active_modal_case=None,
            )
        )
        setup = snap["analysis_setup"]
        self.assertEqual(len(setup["defined_combination_names"]), 89)
        assigned = design_assignments(setup, profile=prof["combo_book_profile"])
        self.assertEqual(assigned["unassigned_combinations"], [])
        self.assertEqual(len(assigned["envelope_role_matches"]), 12)
        self.assertTrue(
            all(v["status"] == "MATCHED" for v in assigned["envelope_role_matches"].values())
        )
        for scope in ("upper", "lower"):
            cat = project_role_catalog(setup, scope=scope, profile=prof["combo_book_profile"])
            self.assertEqual(cat["incomplete_families"], [])

    def test_classify_area_property_role_ip_codes(self) -> None:
        self.assertEqual(classify_area_property_role("IP30", "wall"), "basement_wall")
        self.assertEqual(classify_area_property_role("ip40_alt", "wall"), "basement_wall")
        self.assertEqual(classify_area_property_role("P30", "wall"), "wall")
        self.assertEqual(classify_area_property_role("P40", "wall"), "wall")
        self.assertEqual(classify_area_property_role("D20", "slab"), "slab")

    def test_resolve_modal_cases_two_stage_and_fallback(self) -> None:
        prof = resolve_model_profile("ETEX_TBDY2018_TWO_STAGE_V2")
        spec_rows = [
            {"Name": "SPECUSTX", "ModalCase": "Modal_ÜstYapı"},
            {"Name": "SPECUSTY", "ModalCase": "Modal_ÜstYapı"},
            {"Name": "SPECALTX", "ModalCase": "Modal_Bodrum"},
            {"Name": "SPECALTY", "ModalCase": "Modal_Bodrum"},
        ]
        active_u, req_u = _resolve_modal_cases(prof, spec_rows, scope="upper")
        self.assertEqual(active_u, "Modal_ÜstYapı")
        self.assertEqual(req_u, ["Modal_ÜstYapı", "Modal_Bodrum"])

        active_l, req_l = _resolve_modal_cases(prof, spec_rows, scope="lower")
        self.assertEqual(active_l, "Modal_Bodrum")
        self.assertEqual(req_l, ["Modal_ÜstYapı", "Modal_Bodrum"])

        active_fb, req_fb = _resolve_modal_cases(prof, [], scope="upper")
        self.assertEqual(active_fb, "Modal")
        self.assertEqual(req_fb, ["Modal"])

    def test_audit_filters_modal_excludes_mats_unused_and_catches_assigned_p40(self) -> None:
        modal_rows = [
            {"Case": "Modal_ÜstYapı", "SumUX": "0.9603", "SumUY": "0.9679"},
            {"Case": "Modal_Bodrum", "SumUX": "0.9974", "SumUY": "0.9972"},
        ]
        assigned_rows = [
            {"SectProp": "IP30"},
            {"SectProp": "P30"},
            {"SectProp": "P40"},
            {"SectProp": "D20"},
            {"SectProp": "RADYE100"},
            {"SectProp": "BASE_MAT_A"},
        ]
        clean_mods = {
            "IP30": [0.5, 0.5, 0.5, 0.25, 0.25, 0.25],
            "P30": [0.5, 0.5, 0.5, 0.25, 0.25, 0.25],
            "P40": [0.5, 0.5, 0.5, 0.25, 0.25, 0.25],
            "D20": [0.25, 0.25, 0.25, 0.25, 0.25, 0.25],
            "D30_UNUSED": [0.25, 0.25, 0.25, 0.25, 0.25, 1.0],
            "RADYE100": [1.0, 1.0, 1.0, 1.0, 1.0, 1.0],
            "BASE_MAT_A": [1.0, 1.0, 1.0, 1.0, 1.0, 1.0],
        }
        snap_ok = build_preflight_snapshot_from_tables(
            **_base_snapshot_kwargs(
                area_mods=clean_mods,
                area_assignment_rows=assigned_rows,
                modal_mass_rows=modal_rows,
                active_modal_case="Modal_ÜstYapı",
            )
        )
        snap_ok["preflight_inputs"]["base_shear_scaling"] = {"beta_x": 1.0, "beta_y": 1.0}
        self.assertEqual(snap_ok["preflight_inputs"]["modal_participation"]["modal_case"], "Modal_ÜstYapı")
        self.assertAlmostEqual(snap_ok["preflight_inputs"]["modal_participation"]["ux_cumulative"], 0.9603)
        audit_ok = audit_tbdy_model_preflight(snap_ok, profile="ETEX_TBDY2018_TWO_STAGE_V2", scope="upper")
        self.assertEqual(audit_ok["gate_decision"], "QUALIFIED_FOR_CALCULATION")
        self.assertEqual(audit_ok["status_counts"], {"PASS": 7})

        # Missing requested modal case fails closed to HOLD (never borrows Modal_Bodrum).
        snap_missing_modal = build_preflight_snapshot_from_tables(
            **_base_snapshot_kwargs(
                area_mods=clean_mods,
                area_assignment_rows=assigned_rows,
                modal_mass_rows=modal_rows,
                active_modal_case="Modal_DoesNotExist",
            )
        )
        snap_missing_modal["preflight_inputs"]["base_shear_scaling"] = {"beta_x": 1.0, "beta_y": 1.0}
        self.assertIsNone(snap_missing_modal["preflight_inputs"]["modal_participation"])
        audit_hold = audit_tbdy_model_preflight(snap_missing_modal, profile="ETEX_TBDY2018_TWO_STAGE_V2", scope="upper")
        self.assertEqual(audit_hold["gate_decision"], "HOLD_MISSING_INPUT")

        # Assigned defective P40 (f11=1.0, m12=1.0) MUST fail closed and name ONLY P40.
        bad_mods = dict(clean_mods)
        bad_mods["P40"] = [1.0, 0.5, 0.5, 0.25, 0.25, 1.0]
        snap_bad = build_preflight_snapshot_from_tables(
            **_base_snapshot_kwargs(
                area_mods=bad_mods,
                area_assignment_rows=assigned_rows,
                modal_mass_rows=modal_rows,
                active_modal_case="Modal_ÜstYapı",
            )
        )
        snap_bad["preflight_inputs"]["base_shear_scaling"] = {"beta_x": 1.0, "beta_y": 1.0}
        audit_bad = audit_tbdy_model_preflight(snap_bad, profile="ETEX_TBDY2018_TWO_STAGE_V2", scope="upper")
        self.assertEqual(audit_bad["gate_decision"], "REJECTED_MODEL_DEFECT")
        self.assertEqual(audit_bad["status_counts"], {"FAIL": 1, "PASS": 6})
        mod_check = next(c for c in audit_bad["checks"] if c["id"] == "cracked_section_modifiers")
        self.assertEqual(mod_check["status"], "FAIL")
        self.assertIn("AREA_TABLE_4_2_MODIFIERS_MISMATCHED", mod_check["reasons"])
        mismatched = mod_check["details"]["mismatched_area_properties"]
        self.assertEqual([m["name"] for m in mismatched], ["P40"])
        self.assertEqual(mismatched[0]["mismatched_keys"], ["f11", "m12"])


if __name__ == "__main__":
    unittest.main()
