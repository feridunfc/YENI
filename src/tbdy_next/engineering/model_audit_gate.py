"""TBDY-2018 pre-flight model audit gate (Mode A template & Mode B general models).

Reuses existing owners (``design_assignments``, ``project_role_catalog``,
``analysis_setup._audit_cracked_section_modifiers``, ``canonical.digest``) without
introducing a second solver. Fails closed: any ``FAIL`` -> ``REJECTED_MODEL_DEFECT``,
any ``HOLD`` -> ``HOLD_MISSING_INPUT``, all 7 ``PASS`` -> ``QUALIFIED_FOR_CALCULATION``.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from fractions import Fraction
import math
from typing import Any

from ..canonical import digest
from ..model_profile import resolve_model_profile
from .analysis_setup import _audit_cracked_section_modifiers, audit_seismic_100_30_combinations
from .design_assignments import design_assignments, project_role_catalog
from .preflight_diagnostics import build_diagnostic_panel

SCHEMA = "tbdy.next.preflight-model-audit.v1"
GENERIC_PROFILE_ID = "GENERIC_TBDY2018_COEFFICIENT_V1"
GENERIC_MODE = "MODE_C_COEFFICIENT_INDEPENDENT"
MODAL_MASS_THRESHOLD = 0.95
_GENERIC_TABLE_4_2_PROFILE: dict[str, Any] = {
    "id": GENERIC_PROFILE_ID,
    "mode": GENERIC_MODE,
    "table_4_2_modifiers": {
        "column": 0.70,
        "beam": 0.35,
        "coupling_beam": 0.15,
        "wall_in_plane": 0.50,
        "wall_out_of_plane": 0.25,
        "slab": 0.25,
    },
    "basement_wall_modifiers": {
        "in_plane_axial": 0.80,
        "in_plane_shear": 0.50,
        "out_of_plane": 0.50,
    },
}


def _check(check_id: str, status: str, reasons: list[str], details: dict[str, Any] | None = None) -> dict[str, Any]:
    if status == "PASS" and reasons:
        raise ValueError("INVALID_AUDIT_CHECK_PASS_WITH_REASONS")
    return {
        "id": check_id,
        "status": status,
        "reasons": reasons,
        "details": details or {},
    }


def _finite(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    val = float(value)
    return val if math.isfinite(val) else None


def _check_lock_units_generation(snapshot: Mapping[str, Any]) -> dict[str, Any]:
    meta = snapshot.get("capture_metadata")
    if not isinstance(meta, Mapping):
        return _check("lock_units_generation", "HOLD", ["CAPTURE_METADATA_MISSING"])
    reasons: list[str] = []
    status = "PASS"
    units = meta.get("units")
    locked = meta.get("model_locked")
    gen_proven = meta.get("analysis_generation_proven")
    if locked is False:
        reasons.append("MODEL_NOT_LOCKED")
        status = "FAIL"
    if units is not None and not (type(units) is int and units == 6):
        reasons.append("UNITS_NOT_KN_M_C")
        status = "FAIL"
    if status != "FAIL":
        if locked is not True:
            reasons.append("MODEL_LOCK_STATUS_MISSING")
            status = "HOLD"
        if units is None:
            reasons.append("UNITS_MISSING")
            status = "HOLD"
        if gen_proven is not True:
            reasons.append("ANALYSIS_GENERATION_UNPROVEN")
            status = "HOLD"
        elif "generation_proof" in meta:
            gp = meta.get("generation_proof")
            if (
                not isinstance(gp, Mapping)
                or gp.get("status") != "SINGLE_SESSION_GENERATION_PROVEN"
                or gp.get("analysis_generation_proven") is not True
            ):
                reasons.append("ANALYSIS_GENERATION_PROOF_INVALID")
                status = "HOLD"
    pre = snapshot.get("preflight_inputs") if isinstance(snapshot.get("preflight_inputs"), Mapping) else {}
    pdelta_conflict = (
        pre.get("geometric_pdelta_enabled") is True
        and pre.get("beta_ii_amplification_applied") is True
    )
    if pdelta_conflict:
        reasons.append("TBDY_4_9_2_PDELTA_AND_BETA_II_DOUBLE_AMPLIFICATION")
        status = "FAIL"
    uplift = pre.get("mat_compression_only_linear_uplift")
    mat_springs = pre.get("mat_area_springs")
    if uplift is True:
        reasons.append("MAT_COMPRESSION_ONLY_LINEAR_UPLIFT")
        status = "FAIL"
    elif (
        isinstance(mat_springs, Mapping)
        and mat_springs.get("has_compression_only_springs") is True
        and mat_springs.get("uplift_checked") is not True
        and mat_springs.get("nonlinear_static_cases_present") is not True
        and status != "FAIL"
    ):
        reasons.append("MAT_COMPRESSION_ONLY_UPLIFT_UNVERIFIED")
        status = "HOLD"
    safe_units = units if (type(units) is int or units is None) else str(type(units).__name__)
    details: dict[str, Any] = {
        "units": safe_units,
        "model_locked": locked if type(locked) is bool else None,
        "analysis_generation_proven": gen_proven if type(gen_proven) is bool else None,
        "mat_compression_only_linear_uplift": uplift if type(uplift) is bool else None,
    }
    if isinstance(mat_springs, Mapping):
        details["mat_area_springs"] = dict(mat_springs)
    if pdelta_conflict:
        details["pdelta_beta_ii_conflict"] = True
    return _check(
        "lock_units_generation",
        status,
        reasons,
        details,
    )


def _check_load_patterns_and_cases(snapshot: Mapping[str, Any], prof: Mapping[str, Any]) -> dict[str, Any]:
    pre = snapshot.get("preflight_inputs") if isinstance(snapshot.get("preflight_inputs"), Mapping) else {}
    setup = snapshot.get("analysis_setup") if isinstance(snapshot.get("analysis_setup"), Mapping) else {}
    patterns = pre.get("defined_load_patterns")
    if patterns is None:
        patterns = setup.get("defined_load_patterns")
    cases = pre.get("defined_case_names")
    if cases is None:
        cases = setup.get("defined_case_names")
    if not isinstance(patterns, Sequence) or isinstance(patterns, (str, bytes)):
        return _check("load_patterns_and_cases", "HOLD", ["DEFINED_LOAD_PATTERNS_MISSING"])
    if not isinstance(cases, Sequence) or isinstance(cases, (str, bytes)):
        return _check("load_patterns_and_cases", "HOLD", ["DEFINED_CASE_NAMES_MISSING"])

    pat_set = {str(x) for x in patterns}
    case_set = {str(x) for x in cases}
    roles = prof["case_roles"]
    req_patterns = [*prof["dead_load_patterns"], roles["live_load_pattern"]]
    req_cases = [
        roles["spectrum_case_x"],
        roles["spectrum_case_y"],
    ]
    eq_cases = prof.get("equivalent_static_cases")
    if isinstance(eq_cases, Mapping):
        req_cases.extend((eq_cases["X"], eq_cases["Y"]))
    vert = prof.get("vertical_seismic_case")
    if isinstance(vert, Mapping):
        req_cases.append(vert["name"])
    two_stage = prof.get("two_stage_basement_spectrum")
    if isinstance(two_stage, Mapping):
        for k in ("lower_x", "lower_y", "upper_x", "upper_y"):
            req_cases.append(two_stage[k])
        if two_stage.get("vertical"):
            req_cases.append(two_stage["vertical"])

    missing_patterns = sorted({p for p in req_patterns if p not in pat_set})
    missing_cases = sorted({c for c in req_cases if c not in case_set})
    reasons = []
    if missing_patterns:
        reasons.append("MISSING_LOAD_PATTERNS:" + ",".join(missing_patterns))
    if missing_cases:
        reasons.append("MISSING_LOAD_CASES:" + ",".join(missing_cases))
    details: dict[str, Any] = {
        "required_patterns": sorted(set(req_patterns)),
        "required_cases": sorted(set(req_cases)),
        "missing_patterns": missing_patterns,
        "missing_cases": missing_cases,
    }
    ms = pre.get("mass_source")
    if isinstance(ms, Mapping):
        doubled = _detect_self_mass_double_count(ms)
        if doubled:
            reasons.append("MASS_SOURCE_SELF_MASS_DOUBLE_COUNT")
            details["self_mass_double_count_patterns"] = doubled
    status = "FAIL" if reasons else "PASS"
    return _check(
        "load_patterns_and_cases",
        status,
        reasons,
        details,
    )


def _check_combination_book(snapshot: Mapping[str, Any], prof: Mapping[str, Any], scope: str) -> dict[str, Any]:
    setup = snapshot.get("analysis_setup")
    if not isinstance(setup, Mapping) or setup.get("definition_coverage_known") is not True:
        return _check("combination_book", "HOLD", ["COMBINATION_AUDIT_COVERAGE_UNKNOWN"])
    combo_prof = prof["combo_book_profile"]
    try:
        assigned = design_assignments(dict(setup), profile=combo_prof)
        catalog = project_role_catalog(dict(setup), scope=scope, profile=combo_prof)
    except (KeyError, TypeError, AttributeError):
        return _check("combination_book", "HOLD", ["COMBINATION_AUDIT_MALFORMED"])
    incomplete = catalog["incomplete_families"]
    details: dict[str, Any] = {
        "profile": catalog["profile"],
        "scope": scope,
        "available_groups": sorted(catalog["available_groups"]),
        "incomplete_families": incomplete,
        "unassigned_count": len(assigned["unassigned_combinations"]),
    }
    if "envelope_role_matches" in assigned:
        details["envelope_roles_matched"] = sum(
            1 for v in assigned["envelope_role_matches"].values() if v["status"] == "MATCHED"
        )
        details["envelope_roles_total"] = len(assigned["envelope_role_matches"])
    if incomplete:
        return _check(
            "combination_book",
            "FAIL",
            ["INCOMPLETE_COMBO_FAMILIES:" + ",".join(incomplete)],
            details,
        )
    pre = snapshot.get("preflight_inputs") if isinstance(snapshot.get("preflight_inputs"), Mapping) else {}
    combo_rows = pre.get("combination_rows")
    if combo_rows is None:
        combo_rows = setup.get("combination_rows")
    if isinstance(combo_rows, Sequence) and not isinstance(combo_rows, (str, bytes)) and combo_rows:
        roles = prof["case_roles"]
        enforce_coeff = pre.get("enforce_coefficient_audit") is True
        sds_val = _finite(pre.get("sds"))
        vert_cfg = prof.get("vertical_seismic_case")
        vert_case = vert_cfg["name"] if (enforce_coeff and isinstance(vert_cfg, Mapping)) else None
        ortho = audit_seismic_100_30_combinations(
            combo_rows,
            spectrum_x=roles["spectrum_case_x"],
            spectrum_y=roles["spectrum_case_y"],
            declared_overstrength_d=_finite(pre.get("declared_overstrength_d")),
            require_unit_or_d_major=enforce_coeff,
            require_four_signs=enforce_coeff,
            vertical_case=vert_case,
            sds=sds_val if enforce_coeff else None,
            dead_patterns=tuple(prof.get("dead_load_patterns", ())) if enforce_coeff else (),
        )
        details["coefficient_100_30_audit"] = {
            "status": ortho["status"],
            "evaluated_seismic_combos": ortho["evaluated_seismic_combos"],
            "exact_100_30_count": ortho["exact_100_30_count"],
            "non_100_30_count": len(ortho["non_100_30_combos"]),
            "scale_mismatch_count": len(ortho["scale_mismatches"]),
            "missing_sign_patterns": ortho["missing_sign_patterns"],
            "ez_mismatch_count": len(ortho["ez_mismatches"]),
        }
        if ortho["non_100_30_combos"]:
            return _check(
                "combination_book",
                "FAIL",
                [f"SEISMIC_100_30_{ortho['status']}"],
                details,
            )
        if enforce_coeff and ortho["status"] != "EXACT_100_30_VERIFIED":
            return _check(
                "combination_book",
                "FAIL",
                [f"SEISMIC_COEFFICIENT_AUDIT_{ortho['status']}"],
                details,
            )
    return _check("combination_book", "PASS", [], details)


_AREA_MOD_KEYS = ("f11", "f22", "f12", "m11", "m22", "m12")
_VALID_AREA_ROLES = frozenset(("wall", "basement_wall", "slab"))
# TBDY 2018 Table 4.2 Bodrum Perdesi row: in-plane axial 0.80, in-plane shear 0.50, out-of-plane bending 0.50.
_TBDY_TABLE_4_2_BASEMENT_WALL: dict[str, float] = {
    "f11": 0.80,
    "f22": 0.80,
    "f12": 0.50,
    "m11": 0.50,
    "m22": 0.50,
    "m12": 0.50,
}


def _match_area_target(vals: Mapping[str, float], targets: Sequence[Mapping[str, float]]) -> tuple[int | None, list[str]]:
    """Return (matched_target_index, bad_keys). First target is reported on mismatch."""
    for idx, tgt in enumerate(targets):
        bad = [k for k in _AREA_MOD_KEYS if abs(vals[k] - tgt[k]) > 1e-4]
        if not bad:
            return idx, []
    return None, [k for k in _AREA_MOD_KEYS if abs(vals[k] - targets[0][k]) > 1e-4]


def _audit_area_modifiers(
    area_mods: Any,
    prof: Mapping[str, Any],
    *,
    pre: Mapping[str, Any] | None = None,
) -> tuple[str, list[str], dict[str, Any]]:
    if not isinstance(area_mods, Sequence) or isinstance(area_mods, (str, bytes)) or not area_mods:
        return "HOLD", ["AREA_MODIFIERS_MALFORMED"], {
            "wall_slab_modifiers_audited": False,
        }
    t42 = prof["table_4_2_modifiers"]
    wall_target = {
        "f11": float(t42["wall_in_plane"]),
        "f22": float(t42["wall_in_plane"]),
        "f12": float(t42["wall_in_plane"]),
        "m11": float(t42["wall_out_of_plane"]),
        "m22": float(t42["wall_out_of_plane"]),
        "m12": float(t42["wall_out_of_plane"]),
    }
    slab_target = {k: float(t42["slab"]) for k in _AREA_MOD_KEYS}
    targets_by_role: dict[str, list[dict[str, float]]] = {
        "wall": [wall_target],
        "basement_wall": [dict(_TBDY_TABLE_4_2_BASEMENT_WALL), wall_target],
        "slab": [slab_target],
    }
    used_basement_t42 = False
    mismatched: list[dict[str, Any]] = []
    for entry in area_mods:
        if not isinstance(entry, Mapping):
            return "HOLD", ["AREA_MODIFIERS_MALFORMED"], {"wall_slab_modifiers_audited": False}
        name = entry.get("name")
        role = entry.get("role")
        if not isinstance(name, str) or not name.strip() or role not in _VALID_AREA_ROLES:
            return "HOLD", ["AREA_MODIFIERS_MALFORMED"], {"wall_slab_modifiers_audited": False}
        vals: dict[str, float] = {}
        for k in _AREA_MOD_KEYS:
            fv = _finite(entry.get(k))
            if fv is None:
                return "HOLD", ["AREA_MODIFIERS_MALFORMED"], {"wall_slab_modifiers_audited": False}
            vals[k] = fv
        role_targets = targets_by_role[role]
        matched_idx, bad_keys = _match_area_target(vals, role_targets)
        if matched_idx is not None:
            if role == "basement_wall" and matched_idx == 0:
                used_basement_t42 = True
        else:
            mismatched.append({
                "name": name,
                "role": role,
                "mismatched_keys": bad_keys,
                "observed": vals,
                "expected": role_targets[0],
            })
    bsmnt_basis = "TBDY_TABLE_4_2_BASEMENT_WALL" if used_basement_t42 else "TBDY_TABLE_4_2"
    prop_by_name = {str(entry["name"]): entry for entry in area_mods}
    overrides = (pre or {}).get("area_assignment_modifier_overrides")
    overrides_checked = 0
    mismatched_overrides: list[dict[str, Any]] = []
    if overrides is not None:
        if not isinstance(overrides, Sequence) or isinstance(overrides, (str, bytes)):
            return "HOLD", ["AREA_ASSIGNMENT_OVERRIDES_MALFORMED"], {
                "wall_slab_modifiers_audited": True,
                "basement_wall_modifier_basis": bsmnt_basis,
                "area_properties_checked": len(area_mods),
                "all_area_properties_match_table_4_2": not mismatched,
            }
        for ov in overrides:
            if not isinstance(ov, Mapping):
                return "HOLD", ["AREA_ASSIGNMENT_OVERRIDES_MALFORMED"], {
                    "wall_slab_modifiers_audited": True,
                    "basement_wall_modifier_basis": bsmnt_basis,
                    "area_properties_checked": len(area_mods),
                    "all_area_properties_match_table_4_2": not mismatched,
                }
            unique_name = ov.get("unique_name")
            if not isinstance(unique_name, str) or not unique_name.strip():
                return "HOLD", ["AREA_ASSIGNMENT_OVERRIDES_MALFORMED"], {
                    "wall_slab_modifiers_audited": True,
                    "basement_wall_modifier_basis": bsmnt_basis,
                    "area_properties_checked": len(area_mods),
                    "all_area_properties_match_table_4_2": not mismatched,
                }
            sec_name = ov.get("section")
            prop_entry = prop_by_name.get(str(sec_name)) if sec_name is not None else None
            role = ov.get("role") or (prop_entry.get("role") if prop_entry is not None else None)
            if role not in _VALID_AREA_ROLES:
                return "HOLD", ["AREA_ASSIGNMENT_OVERRIDES_MALFORMED"], {
                    "wall_slab_modifiers_audited": True,
                    "basement_wall_modifier_basis": bsmnt_basis,
                    "area_properties_checked": len(area_mods),
                    "all_area_properties_match_table_4_2": not mismatched,
                }
            eff_src = ov.get("effective")
            ov_src = ov.get("override")
            eff_vals: dict[str, float] = {}
            if isinstance(eff_src, Mapping):
                for k in _AREA_MOD_KEYS:
                    fv = _finite(eff_src.get(k))
                    if fv is None:
                        return "HOLD", ["AREA_ASSIGNMENT_OVERRIDES_MALFORMED"], {
                            "wall_slab_modifiers_audited": True,
                            "basement_wall_modifier_basis": bsmnt_basis,
                            "area_properties_checked": len(area_mods),
                            "all_area_properties_match_table_4_2": not mismatched,
                        }
                    eff_vals[k] = fv
            elif isinstance(ov_src, Mapping) and prop_entry is not None:
                for k in _AREA_MOD_KEYS:
                    ov_f = _finite(ov_src.get(k))
                    base_f = _finite(prop_entry.get(k))
                    if ov_f is None or base_f is None:
                        return "HOLD", ["AREA_ASSIGNMENT_OVERRIDES_MALFORMED"], {
                            "wall_slab_modifiers_audited": True,
                            "basement_wall_modifier_basis": bsmnt_basis,
                            "area_properties_checked": len(area_mods),
                            "all_area_properties_match_table_4_2": not mismatched,
                        }
                    eff_vals[k] = base_f * ov_f
            else:
                return "HOLD", ["AREA_ASSIGNMENT_OVERRIDES_MALFORMED"], {
                    "wall_slab_modifiers_audited": True,
                    "basement_wall_modifier_basis": bsmnt_basis,
                    "area_properties_checked": len(area_mods),
                    "all_area_properties_match_table_4_2": not mismatched,
                }
            overrides_checked += 1
            role_targets = targets_by_role[role]
            matched_idx, bad_keys = _match_area_target(eff_vals, role_targets)
            if matched_idx is not None:
                if role == "basement_wall" and matched_idx == 0:
                    used_basement_t42 = True
            else:
                mismatched_overrides.append({
                    "unique_name": unique_name,
                    "section": str(sec_name) if sec_name is not None else None,
                    "role": role,
                    "mismatched_keys": bad_keys,
                    "effective": eff_vals,
                    "expected": role_targets[0],
                })
    bsmnt_basis = "TBDY_TABLE_4_2_BASEMENT_WALL" if used_basement_t42 else "TBDY_TABLE_4_2"

    base_details: dict[str, Any] = {
        "wall_slab_modifiers_audited": True,
        "basement_wall_modifier_basis": bsmnt_basis,
        "area_properties_checked": len(area_mods),
        "all_area_properties_match_table_4_2": not mismatched and not mismatched_overrides,
    }
    if overrides_checked:
        base_details["area_assignment_overrides_checked"] = overrides_checked
    reasons: list[str] = []
    if mismatched:
        reasons.append("AREA_TABLE_4_2_MODIFIERS_MISMATCHED")
        base_details["mismatched_area_properties"] = mismatched
    if mismatched_overrides:
        reasons.append("AREA_ASSIGNMENT_MODIFIER_OVERRIDE_MISMATCHED")
        base_details["mismatched_area_assignment_overrides"] = mismatched_overrides
    if reasons:
        return "FAIL", reasons, base_details
    return "PASS", [], base_details


def _check_cracked_section_modifiers(snapshot: Mapping[str, Any], prof: Mapping[str, Any]) -> dict[str, Any]:
    try:
        audit = _audit_cracked_section_modifiers(snapshot)
    except (KeyError, TypeError, AttributeError):
        return _check("cracked_section_modifiers", "HOLD", ["GEOMETRY_CAPTURE_MALFORMED"])
    st = audit.get("status")
    pre = snapshot.get("preflight_inputs") if isinstance(snapshot.get("preflight_inputs"), Mapping) else {}
    area_mods = pre.get("area_property_modifiers")

    if st == "NO_GEOMETRY_CAPTURE_TABLES":
        details: dict[str, Any] = {"status": st}
        reasons = [st]
        status = "HOLD"
        if area_mods is not None:
            a_st, a_reasons, a_details = _audit_area_modifiers(area_mods, prof, pre=pre)
            details.update(a_details)
            reasons.extend(a_reasons)
            if a_st == "FAIL":
                status = "FAIL"
        return _check("cracked_section_modifiers", status, reasons, details)

    if st == "ETABS_TABLE_4_2_MODIFIERS_VERIFIED":
        details = {
            "status": st,
            "all_columns_match_0_70": audit.get("all_columns_match_0_70"),
            "all_beams_match_0_35": audit.get("all_beams_match_0_35"),
            "coupling_beam_section_count": len(audit.get("coupling_beam_sections", ())),
            "all_coupling_beams_match_0_15": audit.get("all_coupling_beams_match_0_15", True),
            "mixed_coupling_beam_sections": list(audit.get("mixed_coupling_beam_sections", ())),
            "non_rc_steel_section_count": len(audit.get("non_rc_steel_sections", ())),
            "all_steel_uncracked": audit.get("all_steel_uncracked", True),
            "wall_slab_modifiers_audited": False,
        }
        if area_mods is None:
            if pre.get("pure_frame_no_area_elements") is True:
                return _check("cracked_section_modifiers", "PASS", [], details)
            return _check("cracked_section_modifiers", "FAIL", ["AREA_MODIFIERS_MISSING"], details)
        a_st, a_reasons, a_details = _audit_area_modifiers(area_mods, prof, pre=pre)
        details.update(a_details)
        return _check("cracked_section_modifiers", a_st, a_reasons, details)

    details = {
        "status": st,
        "all_columns_match_0_70": audit.get("all_columns_match_0_70"),
        "all_beams_match_0_35": audit.get("all_beams_match_0_35"),
        "coupling_beam_section_count": len(audit.get("coupling_beam_sections", ())),
        "all_coupling_beams_match_0_15": audit.get("all_coupling_beams_match_0_15", True),
        "mixed_coupling_beam_sections": list(audit.get("mixed_coupling_beam_sections", ())),
        "non_rc_steel_section_count": len(audit.get("non_rc_steel_sections", ())),
        "all_steel_uncracked": audit.get("all_steel_uncracked", True),
        "missing_assignment_count": len(audit.get("missing_assignment_ids", ())),
    }
    reasons = [str(st or "MODIFIERS_INCOMPLETE_OR_MISMATCHED")]
    if audit.get("mixed_coupling_beam_sections"):
        reasons.append("MIXED_REGULAR_AND_COUPLING_BEAM_SECTION")
    if audit.get("all_coupling_beams_match_0_15") is False:
        reasons.append("COUPLING_BEAM_MODIFIER_NOT_0_15")
    if area_mods is not None:
        _, a_reasons, a_details = _audit_area_modifiers(area_mods, prof, pre=pre)
        details.update(a_details)
        reasons.extend(a_reasons)
    return _check("cracked_section_modifiers", "FAIL", reasons, details)


def _normalize_modal_pair(entry: Mapping[str, Any]) -> tuple[float, float, bool] | None:
    raw_ux = _finite(entry.get("ux_cumulative"))
    raw_uy = _finite(entry.get("uy_cumulative"))
    if raw_ux is None or raw_uy is None:
        return None
    unit_raw = str(entry.get("unit") or "").strip().casefold()
    is_pct = entry.get("is_percent") is True or unit_raw in ("%", "percent", "pct")
    if is_pct:
        if not (0.0 <= raw_ux <= 100.0) or not (0.0 <= raw_uy <= 100.0):
            return None
        return raw_ux / 100.0, raw_uy / 100.0, True
    if not (0.0 <= raw_ux <= 1.0) or not (0.0 <= raw_uy <= 1.0):
        return None
    return raw_ux, raw_uy, entry.get("normalized_from_percent") is True


def _check_modal_mass_participation(snapshot: Mapping[str, Any]) -> dict[str, Any]:
    pre = snapshot.get("preflight_inputs") if isinstance(snapshot.get("preflight_inputs"), Mapping) else {}
    modal = pre.get("modal_participation")
    if not isinstance(modal, Mapping):
        return _check("modal_mass_participation", "HOLD", ["MODAL_PARTICIPATION_MISSING"])
    two_stage_req = pre.get("rigid_basement_present") is True or modal.get("two_stage_required") is True
    if two_stage_req:
        upper_raw = modal.get("upper")
        bsmnt_raw = modal.get("basement")
        if not isinstance(upper_raw, Mapping) or not isinstance(bsmnt_raw, Mapping):
            return _check(
                "modal_mass_participation",
                "FAIL",
                ["TBDY_4_8_5_TWO_STAGE_BASEMENT_MODAL_SEPARATION_REQUIRED"],
                {"two_stage_basement_verified": False, "threshold": MODAL_MASS_THRESHOLD},
            )
        upper_pair = _normalize_modal_pair(upper_raw)
        bsmnt_pair = _normalize_modal_pair(bsmnt_raw)
        if upper_pair is None or bsmnt_pair is None:
            return _check("modal_mass_participation", "HOLD", ["MODAL_PARTICIPATION_INVALID"])
        u_ux, u_uy, u_pct = upper_pair
        b_ux, b_uy, b_pct = bsmnt_pair
        reasons: list[str] = []
        if u_ux < MODAL_MASS_THRESHOLD or u_uy < MODAL_MASS_THRESHOLD:
            reasons.append("TBDY_4_8_2_3_UPPER_MODAL_MASS_BELOW_95_PCT")
        if b_ux < MODAL_MASS_THRESHOLD or b_uy < MODAL_MASS_THRESHOLD:
            reasons.append("TBDY_4_8_5_BASEMENT_MODAL_MASS_BELOW_95_PCT")
        details: dict[str, Any] = {
            "two_stage_basement_verified": not reasons,
            "upper": {"ux_cumulative": u_ux, "uy_cumulative": u_uy},
            "basement": {"ux_cumulative": b_ux, "uy_cumulative": b_uy},
            "ux_cumulative": u_ux,
            "uy_cumulative": u_uy,
            "threshold": MODAL_MASS_THRESHOLD,
        }
        if u_pct or b_pct:
            details["normalized_from_percent"] = True
        return _check("modal_mass_participation", "FAIL" if reasons else "PASS", reasons, details)

    norm = _normalize_modal_pair(modal)
    if norm is None:
        return _check("modal_mass_participation", "HOLD", ["MODAL_PARTICIPATION_INVALID"])
    ux, uy, from_pct = norm
    reasons = []
    if ux < MODAL_MASS_THRESHOLD or uy < MODAL_MASS_THRESHOLD:
        reasons.append("TBDY_4_8_2_3_MODAL_MASS_BELOW_95_PCT")
    status = "FAIL" if reasons else "PASS"
    details = {
        "ux_cumulative": ux,
        "uy_cumulative": uy,
        "threshold": MODAL_MASS_THRESHOLD,
    }
    if from_pct:
        details["normalized_from_percent"] = True
    return _check(
        "modal_mass_participation",
        status,
        reasons,
        details,
    )


def _extract_curve_sa_values(points: Any) -> list[float] | None:
    if not isinstance(points, Sequence) or isinstance(points, (str, bytes)):
        return None
    sa_vals: list[float] = []
    for pt in points:
        if isinstance(pt, Mapping):
            t_val = _finite(pt.get("period") if "period" in pt else pt.get("T"))
            sa = _finite(pt.get("sa") if "sa" in pt else pt.get("Sa") if "Sa" in pt else pt.get("value"))
        elif isinstance(pt, Sequence) and not isinstance(pt, (str, bytes)) and len(pt) >= 2:
            t_val = _finite(pt[0])
            sa = _finite(pt[1])
        else:
            return None
        if t_val is None or sa is None or t_val < 0.0 or sa < 0.0:
            return None
        sa_vals.append(sa)
    return sa_vals


def _audit_spectrum_curve_shape(
    defs: Mapping[str, Any],
    pre: Mapping[str, Any],
    case_names: Sequence[str],
    *,
    sds: float | None = None,
) -> tuple[list[str], dict[str, Any]]:
    curve_map = pre.get("spectrum_curves") if isinstance(pre.get("spectrum_curves"), Mapping) else {}
    reasons: list[str] = []
    summaries: dict[str, dict[str, Any]] = {}
    for case_name in sorted(set(case_names)):
        entry = defs.get(case_name)
        if not isinstance(entry, Mapping):
            continue
        raw_pts = entry.get("curve_points")
        if raw_pts is None:
            func_name = entry.get("function")
            if isinstance(func_name, str) and func_name in curve_map:
                raw_pts = curve_map[func_name]
            elif case_name in curve_map:
                raw_pts = curve_map[case_name]
        if raw_pts is None:
            continue
        sa_vals = _extract_curve_sa_values(raw_pts)
        if sa_vals is None:
            reasons.append(f"SPECTRUM_CURVE_INVALID_VALUES:{case_name}")
            summaries[case_name] = {"status": "INVALID"}
            continue
        if len(sa_vals) < 3:
            reasons.append(f"SPECTRUM_CURVE_INSUFFICIENT_POINTS:{case_name}")
            summaries[case_name] = {"status": "INSUFFICIENT_POINTS", "point_count": len(sa_vals)}
            continue
        sa_min = min(sa_vals)
        sa_max = max(sa_vals)
        sa_span = sa_max - sa_min
        summaries[case_name] = {
            "point_count": len(sa_vals),
            "sa_min": sa_min,
            "sa_max": sa_max,
            "sa_span": sa_span,
        }
        if sa_max <= 0.05 or sa_span < 1e-3:
            reasons.append(f"SPECTRUM_CURVE_DEGENERATE_FLAT:{case_name}")
            summaries[case_name]["status"] = "DEGENERATE_FLAT"
            continue
        if sds is not None and sds > 0.0 and entry.get("curve_is_elastic", True) is not False:
            if abs(sa_max - sds) / sds > 0.05:
                reasons.append(f"SPECTRUM_CURVE_SDS_MISMATCH:{case_name}")
                summaries[case_name]["status"] = "SDS_MISMATCH"
                continue
        summaries[case_name]["status"] = "OK"
    return reasons, summaries


def _detect_self_mass_double_count(ms: Mapping[str, Any]) -> list[str]:
    explicit = ms.get("self_mass_double_count_patterns")
    if isinstance(explicit, Sequence) and not isinstance(explicit, (str, bytes)) and explicit:
        return sorted({str(p) for p in explicit if str(p).strip()})
    if (
        ms.get("source_self") is True
        and isinstance(ms.get("multipliers"), Mapping)
        and isinstance(ms.get("self_weight_patterns"), Sequence)
        and not isinstance(ms.get("self_weight_patterns"), (str, bytes))
    ):
        found = []
        for pat in ms["self_weight_patterns"]:
            fv = _finite(ms["multipliers"].get(str(pat)))
            if fv is not None and fv > 1e-9:
                found.append(str(pat))
        if found:
            return sorted(set(found))
    if ms.get("self_mass_double_counted") is True:
        return ["SELF_MASS_AND_DEAD"]
    return []


def evaluate_gamma_e_requirement(
    irregularities: Mapping[str, Any] | None,
    *,
    observed_gamma_e: float | None = None,
    engineer_selected_gamma_e: float | None = None,
) -> dict[str, Any]:
    """TBDY 2018 §4.8.4.1 gamma_E requirement from Table 3.6 irregularities."""
    irr = irregularities if isinstance(irregularities, Mapping) else {}
    eta_bi = _finite(irr.get("eta_bi_max"))
    eta_ki = _finite(irr.get("eta_ki_max"))
    eta_ci = _finite(irr.get("eta_ci_min"))
    has_a1 = bool(irr.get("a1")) or (eta_bi is not None and eta_bi > 1.2 + 1e-9)
    has_b2 = bool(irr.get("b2")) or (eta_ki is not None and eta_ki > 2.0 + 1e-9)
    has_b3 = bool(irr.get("b3"))
    has_a2 = bool(irr.get("a2"))
    has_a3 = bool(irr.get("a3"))
    has_b1 = bool(irr.get("b1")) or (eta_ci is not None and eta_ci < 0.80 - 1e-9)

    reason: str | None = None
    if has_a1 or has_b2 or has_b3:
        required: float | None = 0.90
        basis = "TBDY_4_8_4_1_A1_B2_B3_PRESENT"
        if observed_gamma_e is not None and observed_gamma_e < 0.90 - 1e-6:
            status = "FAIL"
            reason = "TBDY_4_8_4_1_GAMMA_E_BELOW_0_90"
        else:
            status = "PASS"
    elif has_a2 or has_a3 or has_b1:
        required = None
        basis = "TBDY_4_8_4_1_ONLY_A2_A3_B1_PRESENT"
        if engineer_selected_gamma_e is not None and engineer_selected_gamma_e >= 0.80 - 1e-6:
            if observed_gamma_e is not None and observed_gamma_e < engineer_selected_gamma_e - 1e-6:
                status = "FAIL"
                reason = "TBDY_4_8_4_1_GAMMA_E_BELOW_ENGINEER_SELECTION"
            else:
                status = "PASS"
        else:
            status = "HOLD"
            reason = "TBDY_4_8_4_1_GAMMA_E_AMBIGUOUS_A2_A3_B1_ENGINEER_CONFIRMATION_REQUIRED"
    else:
        required = 0.80
        basis = "TBDY_4_8_4_1_NO_TABLE_3_6_IRREGULARITY"
        if observed_gamma_e is not None and observed_gamma_e < 0.80 - 1e-6:
            status = "FAIL"
            reason = "TBDY_4_8_4_1_GAMMA_E_BELOW_0_80"
        else:
            status = "PASS"
    return {
        "status": status,
        "required_gamma_e": required,
        "observed_gamma_e": observed_gamma_e,
        "basis": basis,
        "reason": reason,
        "flags": {
            "A1": has_a1,
            "A2": has_a2,
            "A3": has_a3,
            "B1": has_b1,
            "B2": has_b2,
            "B3": has_b3,
        },
    }


def _audit_scaling_and_eccentricity_pairs(
    pre: Mapping[str, Any],
    scaling: Any,
    details: dict[str, Any],
) -> tuple[list[str], list[str]]:
    fail_reasons: list[str] = []
    hold_reasons: list[str] = []
    if isinstance(scaling, Mapping):
        if scaling.get("beta_double_applied") is True:
            fail_reasons.append("TBDY_4_8_4_1_BETA_DOUBLE_APPLIED")
        bx = _finite(scaling.get("beta_x")) or 1.0
        by = _finite(scaling.get("beta_y")) or 1.0
        if max(bx, by) > 1.0 + 1e-6 and scaling.get("beta_applied_to_drifts") is False:
            fail_reasons.append("TBDY_4_8_4_1_BETA_NOT_APPLIED_TO_DRIFTS")
        if isinstance(pre.get("irregularity_flags"), Mapping):
            ge = evaluate_gamma_e_requirement(
                pre["irregularity_flags"],
                observed_gamma_e=_finite(scaling.get("gamma_e")),
                engineer_selected_gamma_e=_finite(scaling.get("engineer_selected_gamma_e")),
            )
            details["gamma_e_audit"] = ge
            if ge["status"] == "FAIL" and ge["reason"]:
                fail_reasons.append(ge["reason"])
            elif ge["status"] == "HOLD" and ge["reason"]:
                hold_reasons.append(ge["reason"])
    ecc_pairs = pre.get("eccentricity_response_pairs")
    if isinstance(ecc_pairs, Mapping) and pre.get("symmetric_plan_verified") is not True:
        identical_dirs: list[str] = []
        for d_key, pair in sorted(ecc_pairs.items()):
            if not isinstance(pair, Mapping):
                continue
            p_val = _finite(pair.get("plus_5_pct"))
            m_val = _finite(pair.get("minus_5_pct"))
            if p_val is None or m_val is None:
                continue
            scale = max(abs(p_val), abs(m_val))
            if scale > 1e-6 and abs(p_val - m_val) <= 1e-6 * scale:
                identical_dirs.append(str(d_key))
        if identical_dirs:
            details["eccentricity_identical_directions"] = identical_dirs
            hold_reasons.append("TBDY_4_5_10_ECCENTRICITY_PLUS_MINUS_IDENTICAL:" + ",".join(identical_dirs))
    return fail_reasons, hold_reasons


def _check_spectrum_axis_and_scaling(snapshot: Mapping[str, Any], prof: Mapping[str, Any]) -> dict[str, Any]:
    pre = snapshot.get("preflight_inputs") if isinstance(snapshot.get("preflight_inputs"), Mapping) else {}
    defs = pre.get("spectrum_definitions")
    if not isinstance(defs, Mapping) or not defs:
        return _check("spectrum_axis_and_scaling", "HOLD", ["SPECTRUM_DEFINITIONS_MISSING"])
    roles = prof["case_roles"]
    expected_axes = {
        roles["spectrum_case_x"]: "U1",
        roles["spectrum_case_y"]: "U2",
    }
    vert = prof.get("vertical_seismic_case")
    if isinstance(vert, Mapping) and vert.get("kind") == "spectrum":
        expected_axes[vert["name"]] = "U3"
    two_stage = prof.get("two_stage_basement_spectrum")
    if isinstance(two_stage, Mapping):
        expected_axes[two_stage["lower_x"]] = "U1"
        expected_axes[two_stage["lower_y"]] = "U2"
        expected_axes[two_stage["upper_x"]] = "U1"
        expected_axes[two_stage["upper_y"]] = "U2"
        if two_stage.get("vertical"):
            expected_axes[two_stage["vertical"]] = "U3"
    reasons: list[str] = []
    eccen_by_case: dict[str, float] = {}
    eccen_below_5: list[str] = []
    for case_name, axis in sorted(expected_axes.items()):
        entry = defs.get(case_name)
        if not isinstance(entry, Mapping):
            reasons.append(f"SPECTRUM_DEF_MISSING:{case_name}")
        else:
            if entry.get("axis") != axis:
                reasons.append(f"SPECTRUM_AXIS_MISMATCH:{case_name}:{entry.get('axis')}!={axis}")
            ecc = _finite(entry.get("eccen_ratio"))
            if ecc is not None:
                eccen_by_case[case_name] = ecc
                if ecc < 0.05 - 1e-6:
                    eccen_below_5.append(case_name)
    curve_reasons, curve_details = _audit_spectrum_curve_shape(
        defs, pre, list(expected_axes.keys()), sds=_finite(pre.get("sds")),
    )
    reasons.extend(curve_reasons)
    scaling = pre.get("base_shear_scaling")
    details: dict[str, Any] = {
        "expected_axes": expected_axes,
        "beta_scaling_recorded": isinstance(scaling, Mapping),
    }
    if curve_details:
        details["spectrum_curves"] = curve_details
    if eccen_by_case:
        details["eccen_ratio_by_case"] = eccen_by_case
        details["eccentricity_below_5_pct"] = eccen_below_5
        details["all_eccentricity_ge_5_pct"] = not eccen_below_5
    if eccen_below_5:
        reasons.append(
            "TBDY_4_5_10_2_ECCENTRICITY_BELOW_5_PCT:"
            + ",".join(f"{c}={eccen_by_case[c]:g}" for c in eccen_below_5)
        )
    if not isinstance(scaling, Mapping):
        reasons.append("BETA_SCALING_PENDING_V08")
    sc_fails, sc_holds = _audit_scaling_and_eccentricity_pairs(pre, scaling, details)
    reasons.extend(sc_fails)
    if reasons:
        status = "FAIL"
        reasons.extend(sc_holds)
    elif sc_holds:
        status = "HOLD"
        reasons.extend(sc_holds)
    else:
        status = "PASS"
    return _check("spectrum_axis_and_scaling", status, reasons, details)


def _check_story_and_basement_topology(snapshot: Mapping[str, Any]) -> dict[str, Any]:
    pre = snapshot.get("preflight_inputs") if isinstance(snapshot.get("preflight_inputs"), Mapping) else {}
    stories = pre.get("stories")
    if not isinstance(stories, Sequence) or isinstance(stories, (str, bytes)):
        return _check("story_and_basement_topology", "HOLD", ["STORY_TOPOLOGY_MISSING"])
    if not stories:
        return _check("story_and_basement_topology", "FAIL", ["STORY_LIST_EMPTY"])
    seen: set[str] = set()
    names: list[str] = []
    reasons: list[str] = []
    base_story: str | None = None
    base_count = 0
    for s in stories:
        if not isinstance(s, Mapping):
            return _check("story_and_basement_topology", "FAIL", ["STORY_ENTRY_INVALID"])
        name = s.get("name")
        if not isinstance(name, str) or not name.strip():
            reasons.append("STORY_NAME_INVALID")
            continue
        if name in seen:
            reasons.append(f"STORY_NAME_DUPLICATE:{name}")
        seen.add(name)
        names.append(name)
        is_base = bool(s.get("is_base"))
        if is_base:
            base_count += 1
            base_story = name
        else:
            h = _finite(s.get("height_m"))
            if h is None or h <= 0.0:
                reasons.append(f"STORY_HEIGHT_INVALID:{name}")
    if base_count != 1:
        reasons.append(f"BASE_STORY_COUNT_INVALID:{base_count}")
    status = "FAIL" if reasons else "PASS"
    return _check(
        "story_and_basement_topology",
        status,
        reasons,
        {"story_count": len(names), "story_names": names, "base_story": base_story},
    )


def audit_tbdy_model_preflight(
    snapshot: Mapping[str, Any],
    *,
    profile: Any = None,
    scope: str = "upper",
) -> dict[str, Any]:
    """Run all 7 TBDY-2018 pre-flight qualification checks against a model snapshot."""
    if not isinstance(snapshot, Mapping):
        raise TypeError("snapshot must be a mapping")
    selected = profile if profile is not None else snapshot.get("model_profile")
    prof = resolve_model_profile(selected)
    checks = [
        _check_lock_units_generation(snapshot),
        _check_load_patterns_and_cases(snapshot, prof),
        _check_combination_book(snapshot, prof, scope),
        _check_cracked_section_modifiers(snapshot, prof),
        _check_modal_mass_participation(snapshot),
        _check_spectrum_axis_and_scaling(snapshot, prof),
        _check_story_and_basement_topology(snapshot),
    ]
    counts = dict(sorted(Counter(c["status"] for c in checks).items()))
    if counts.get("FAIL", 0) > 0:
        decision = "REJECTED_MODEL_DEFECT"
        eligible = False
    elif counts.get("HOLD", 0) > 0:
        decision = "HOLD_MISSING_INPUT"
        eligible = False
    else:
        decision = "QUALIFIED_FOR_CALCULATION"
        eligible = True
    payload: dict[str, Any] = {
        "schema": SCHEMA,
        "profile_id": prof["id"],
        "mode": prof["mode"],
        "scope": scope,
        "check_count": len(checks),
        "status_counts": counts,
        "checks": checks,
        "diagnostic_panel": build_diagnostic_panel(checks),
        "gate_decision": decision,
        "eligible_for_calculation": eligible,
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }
    payload["result_sha256"] = digest(payload)
    return payload


def _discover_horizontal_spectrum_cases(defs: Mapping[str, Any]) -> tuple[str | None, str | None]:
    x_cases = sorted(str(k) for k, v in defs.items() if isinstance(v, Mapping) and v.get("axis") == "U1")
    y_cases = sorted(str(k) for k, v in defs.items() if isinstance(v, Mapping) and v.get("axis") == "U2")
    return (x_cases[0] if x_cases else None, y_cases[0] if y_cases else None)


def _check_generic_spectrum(
    snapshot: Mapping[str, Any],
    *,
    sds: float | None = None,
    sd1: float | None = None,
) -> tuple[dict[str, Any], str | None, str | None]:
    pre = snapshot.get("preflight_inputs") if isinstance(snapshot.get("preflight_inputs"), Mapping) else {}
    defs = pre.get("spectrum_definitions")
    if not isinstance(defs, Mapping) or not defs:
        return _check("spectrum_axis_and_scaling", "HOLD", ["SPECTRUM_DEFINITIONS_MISSING"]), None, None
    spec_x, spec_y = _discover_horizontal_spectrum_cases(defs)
    reasons: list[str] = []
    if spec_x is None:
        reasons.append("SPECTRUM_U1_MISSING")
    if spec_y is None:
        reasons.append("SPECTRUM_U2_MISSING")
    checked_cases = [c for c in (spec_x, spec_y) if c is not None]
    eccen_by_case: dict[str, float] = {}
    for case_name in checked_cases:
        entry = defs[case_name]
        ecc = _finite(entry.get("eccen_ratio"))
        if ecc is None:
            reasons.append(f"TBDY_4_5_10_2_ECCENTRICITY_MISSING:{case_name}")
        else:
            eccen_by_case[case_name] = ecc
            if ecc < 0.05 - 1e-6:
                reasons.append(f"TBDY_4_5_10_2_ECCENTRICITY_BELOW_5_PCT:{case_name}={ecc:g}")
    eff_sds = _finite(sds) if sds is not None else _finite(pre.get("sds"))
    curve_reasons, curve_details = _audit_spectrum_curve_shape(defs, pre, checked_cases, sds=eff_sds)
    reasons.extend(curve_reasons)
    if eff_sds is not None and checked_cases and not curve_details:
        reasons.append("SPECTRUM_CURVE_POINTS_MISSING")
    scaling = pre.get("base_shear_scaling")
    if not isinstance(scaling, Mapping):
        reasons.append("BETA_SCALING_PENDING_V08")
    details: dict[str, Any] = {
        "discovered_u1_case": spec_x,
        "discovered_u2_case": spec_y,
        "eccen_ratio_by_case": eccen_by_case,
        "beta_scaling_recorded": isinstance(scaling, Mapping),
        "sds": eff_sds,
        "sd1": _finite(sd1) if sd1 is not None else _finite(pre.get("sd1")),
    }
    if curve_details:
        details["spectrum_curves"] = curve_details
    sc_fails, sc_holds = _audit_scaling_and_eccentricity_pairs(pre, scaling, details)
    hard_reasons = list(reasons) + sc_fails
    if hard_reasons and all(r == "SPECTRUM_CURVE_POINTS_MISSING" for r in hard_reasons):
        status = "HOLD"
        all_reasons = hard_reasons + sc_holds
    elif hard_reasons:
        status = "FAIL"
        all_reasons = hard_reasons + sc_holds
    elif sc_holds:
        status = "HOLD"
        all_reasons = sc_holds
    else:
        status = "PASS"
        all_reasons = []
    return _check("spectrum_axis_and_scaling", status, all_reasons, details), spec_x, spec_y


def _has_gravity_1_4g_1_6q(
    combo_rows: Sequence[Mapping[str, Any]],
    dead_patterns: Sequence[str],
    live_patterns: Sequence[str],
) -> bool:
    if not dead_patterns or not live_patterns:
        return False
    dead_set = set(dead_patterns)
    live_set = set(live_patterns)
    combo_op: dict[str, str] = {}
    combo_terms: dict[str, list[tuple[str, Fraction]]] = {}
    for row in combo_rows:
        nm = row.get("Name")
        if not nm:
            continue
        name = str(nm)
        op = row.get("Type")
        if op and str(op) != "None":
            combo_op[name] = str(op)
        ref = row.get("LoadName")
        sf = row.get("SF")
        if ref and str(ref) != "None" and sf not in (None, "", "None"):
            try:
                fac = Fraction(str(sf))
            except (ValueError, ZeroDivisionError):
                continue
            combo_terms.setdefault(name, []).append((str(ref), fac))
    t_dead = Fraction(7, 5)
    t_live = Fraction(8, 5)
    for name, terms in combo_terms.items():
        if combo_op.get(name) != "Linear Add":
            continue
        acc: dict[str, Fraction] = {}
        for ref, fac in terms:
            acc[ref] = acc.get(ref, Fraction(0)) + fac
        dead_ok = all(acc.get(d) == t_dead for d in dead_set)
        live_ok = all(acc.get(l) == t_live for l in live_set)
        if dead_ok and live_ok:
            return True
    return False


def _check_generic_combinations(
    snapshot: Mapping[str, Any],
    *,
    spec_x: str | None,
    spec_y: str | None,
    sds: float | None = None,
    declared_d: float | None = None,
) -> dict[str, Any]:
    pre = snapshot.get("preflight_inputs") if isinstance(snapshot.get("preflight_inputs"), Mapping) else {}
    setup = snapshot.get("analysis_setup") if isinstance(snapshot.get("analysis_setup"), Mapping) else {}
    combo_rows = pre.get("combination_rows")
    if combo_rows is None:
        combo_rows = setup.get("combination_rows")
    if not isinstance(combo_rows, Sequence) or isinstance(combo_rows, (str, bytes)) or not combo_rows:
        return _check("combination_coefficients", "HOLD", ["COMBINATION_ROWS_MISSING"])
    if spec_x is None or spec_y is None:
        return _check("combination_coefficients", "FAIL", ["SPECTRUM_PAIR_MISSING_FOR_COMBINATION_AUDIT"])
    dead_pats = tuple(str(x) for x in pre.get("dead_patterns", ()) if x)
    live_pats = tuple(str(x) for x in pre.get("live_patterns", ()) if x)
    vert_case = pre.get("vertical_seismic_case")
    eff_sds = _finite(sds) if sds is not None else _finite(pre.get("sds"))
    reasons: list[str] = []
    gravity_ok = _has_gravity_1_4g_1_6q(combo_rows, dead_pats, live_pats)
    if dead_pats and live_pats and not gravity_ok:
        reasons.append("MISSING_GRAVITY_1_4G_1_6Q")
    ortho = audit_seismic_100_30_combinations(
        combo_rows,
        spectrum_x=spec_x,
        spectrum_y=spec_y,
        declared_overstrength_d=declared_d if declared_d is not None else _finite(pre.get("declared_overstrength_d")),
        require_unit_or_d_major=True,
        require_four_signs=True,
        vertical_case=str(vert_case) if isinstance(vert_case, str) and vert_case.strip() else None,
        sds=eff_sds,
        dead_patterns=dead_pats,
    )
    if ortho["status"] != "EXACT_100_30_VERIFIED":
        reasons.append(f"SEISMIC_COEFFICIENT_AUDIT_{ortho['status']}")
    details: dict[str, Any] = {
        "spectrum_x": spec_x,
        "spectrum_y": spec_y,
        "gravity_1_4g_1_6q_present": gravity_ok,
        "orthogonal_audit": ortho,
    }
    status = "FAIL" if reasons else "PASS"
    return _check("combination_coefficients", status, reasons, details)


# TBDY 2018 §4.5.9 Table 4.3 seismic live-load mass participation factors (n).
# Separate from TS 498 Table 8 vertical live-load reduction factors for columns/walls/foundations.
TBDY_TABLE_4_3_LIVE_PARTICIPATION: dict[str, float] = {
    "residential": 0.30,
    "office": 0.30,
    "hotel": 0.30,
    "hospital": 0.30,
    "parking": 0.30,
    "school": 0.60,
    "dormitory": 0.60,
    "sports": 0.60,
    "cinema": 0.60,
    "worship": 0.60,
    "restaurant": 0.60,
    "shop": 0.60,
    "warehouse": 0.80,
    "depot": 0.80,
    "archive": 0.80,
}


def tbdy_table_4_3_min_n(occupancy_class: str) -> float:
    """Return TBDY 2018 §4.5.9 Table 4.3 seismic live-load participation factor n."""
    if not isinstance(occupancy_class, str):
        raise ValueError(f"UNKNOWN_TBDY_TABLE_4_3_OCCUPANCY:{occupancy_class}")
    key = occupancy_class.strip().lower()
    if key not in TBDY_TABLE_4_3_LIVE_PARTICIPATION:
        raise ValueError(f"UNKNOWN_TBDY_TABLE_4_3_OCCUPANCY:{occupancy_class}")
    return TBDY_TABLE_4_3_LIVE_PARTICIPATION[key]


def _check_generic_mass_source(
    snapshot: Mapping[str, Any],
    *,
    occupancy_min_n: float = 0.3,
    occupancy_class: str | None = None,
) -> dict[str, Any]:
    pre = snapshot.get("preflight_inputs") if isinstance(snapshot.get("preflight_inputs"), Mapping) else {}
    ms = pre.get("mass_source")
    if not isinstance(ms, Mapping):
        return _check("mass_source_and_weight", "HOLD", ["MASS_SOURCE_MISSING"])
    if ms.get("default_ambiguous") is True:
        return _check("mass_source_and_weight", "HOLD", ["MASS_SOURCE_DEFAULT_AMBIGUOUS"])
    dead_f = _finite(ms.get("dead_factor"))
    if dead_f is None and ms.get("source_self") is False:
        dead_f = 0.0
    live_f = _finite(ms.get("live_factor"))
    reasons: list[str] = []
    if dead_f is None:
        reasons.append("MASS_SOURCE_DEAD_FACTOR_MISSING")
    elif abs(dead_f - 1.0) > 1e-4:
        reasons.append(f"MASS_SOURCE_DEAD_FACTOR_INVALID:{dead_f:g}")
    if live_f is None:
        reasons.append("MASS_SOURCE_LIVE_FACTOR_MISSING")
    elif live_f < occupancy_min_n - 1e-6:
        reasons.append(f"TBDY_4_5_9_MASS_LIVE_FACTOR_BELOW_MIN:{live_f:g}<{occupancy_min_n:g}")
    if ms.get("weight_includes_live") is True or ms.get("live_only_weight_excluded") is False:
        reasons.append("WEIGHT_MUST_EXCLUDE_LIVE")
    doubled = _detect_self_mass_double_count(ms)
    if doubled:
        reasons.append("MASS_SOURCE_SELF_MASS_DOUBLE_COUNT")
    status = "FAIL" if reasons else "PASS"
    details: dict[str, Any] = {
        "dead_factor": dead_f,
        "live_factor": live_f,
        "occupancy_class": occupancy_class,
        "occupancy_min_n": occupancy_min_n,
        "weight_includes_live": ms.get("weight_includes_live"),
    }
    if doubled:
        details["self_mass_double_count_patterns"] = doubled
    return _check(
        "mass_source_and_weight",
        status,
        reasons,
        details,
    )


def audit_tbdy_model_by_coefficients(
    snapshot: Mapping[str, Any],
    *,
    sds: float | None = None,
    sd1: float | None = None,
    declared_d: float | None = None,
    occupancy_min_n: float | None = None,
    occupancy_class: str | None = None,
    scope: str = "upper",
) -> dict[str, Any]:
    """Model-independent TBDY-2018 pre-flight audit using numerical coefficients only."""
    if not isinstance(snapshot, Mapping):
        raise TypeError("snapshot must be a mapping")
    eff_min_n = (
        float(occupancy_min_n)
        if occupancy_min_n is not None
        else (tbdy_table_4_3_min_n(occupancy_class) if occupancy_class is not None else 0.3)
    )
    spec_check, spec_x, spec_y = _check_generic_spectrum(snapshot, sds=sds, sd1=sd1)
    checks = [
        _check_lock_units_generation(snapshot),
        _check_cracked_section_modifiers(snapshot, _GENERIC_TABLE_4_2_PROFILE),
        _check_modal_mass_participation(snapshot),
        spec_check,
        _check_generic_combinations(snapshot, spec_x=spec_x, spec_y=spec_y, sds=sds, declared_d=declared_d),
        _check_generic_mass_source(snapshot, occupancy_min_n=eff_min_n, occupancy_class=occupancy_class),
        _check_story_and_basement_topology(snapshot),
    ]
    counts = dict(sorted(Counter(c["status"] for c in checks).items()))
    if counts.get("FAIL", 0) > 0:
        decision = "REJECTED_MODEL_DEFECT"
        eligible = False
    elif counts.get("HOLD", 0) > 0:
        decision = "HOLD_MISSING_INPUT"
        eligible = False
    else:
        decision = "QUALIFIED_FOR_CALCULATION"
        eligible = True
    payload: dict[str, Any] = {
        "schema": SCHEMA,
        "profile_id": GENERIC_PROFILE_ID,
        "mode": GENERIC_MODE,
        "scope": scope,
        "check_count": len(checks),
        "status_counts": counts,
        "checks": checks,
        "diagnostic_panel": build_diagnostic_panel(checks),
        "gate_decision": decision,
        "eligible_for_calculation": eligible,
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }
    payload["result_sha256"] = digest(payload)
    return payload
