"""TBDY-2018 pre-flight model audit gate (Mode A template & Mode B general models).

Reuses existing owners (``design_assignments``, ``project_role_catalog``,
``analysis_setup._audit_cracked_section_modifiers``, ``canonical.digest``) without
introducing a second solver. Fails closed: any ``FAIL`` -> ``REJECTED_MODEL_DEFECT``,
any ``HOLD`` -> ``HOLD_MISSING_INPUT``, all 7 ``PASS`` -> ``QUALIFIED_FOR_CALCULATION``.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
import math
from typing import Any

from ..canonical import digest
from ..model_profile import resolve_model_profile
from .analysis_setup import _audit_cracked_section_modifiers
from .design_assignments import design_assignments, project_role_catalog

SCHEMA = "tbdy.next.preflight-model-audit.v1"
MODAL_MASS_THRESHOLD = 0.95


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
    safe_units = units if (type(units) is int or units is None) else str(type(units).__name__)
    return _check(
        "lock_units_generation",
        status,
        reasons,
        {
            "units": safe_units,
            "model_locked": locked if type(locked) is bool else None,
            "analysis_generation_proven": gen_proven if type(gen_proven) is bool else None,
        },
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
    status = "FAIL" if reasons else "PASS"
    return _check(
        "load_patterns_and_cases",
        status,
        reasons,
        {
            "required_patterns": sorted(set(req_patterns)),
            "required_cases": sorted(set(req_cases)),
            "missing_patterns": missing_patterns,
            "missing_cases": missing_cases,
        },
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
    return _check("combination_book", "PASS", [], details)


_AREA_MOD_KEYS = ("f11", "f22", "f12", "m11", "m22", "m12")
_VALID_AREA_ROLES = frozenset(("wall", "basement_wall", "slab"))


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
    exc = (pre or {}).get("basement_wall_modifier_exception")
    has_exc = isinstance(exc, Mapping) and isinstance(exc.get("justification"), str) and bool(exc["justification"].strip())
    prof_bsmnt = prof.get("basement_wall_modifiers")
    if has_exc and isinstance(prof_bsmnt, Mapping):
        bsmnt_in = float(prof_bsmnt["in_plane"])
        bsmnt_out = float(prof_bsmnt["out_of_plane"])
        bsmnt_basis = "DOCUMENTED_EXCEPTION"
    else:
        bsmnt_in = float(t42["wall_in_plane"])
        bsmnt_out = float(t42["wall_out_of_plane"])
        bsmnt_basis = "TBDY_TABLE_4_2"
    targets_by_role: dict[str, dict[str, float]] = {
        "wall": {
            "f11": float(t42["wall_in_plane"]),
            "f22": float(t42["wall_in_plane"]),
            "f12": float(t42["wall_in_plane"]),
            "m11": float(t42["wall_out_of_plane"]),
            "m22": float(t42["wall_out_of_plane"]),
            "m12": float(t42["wall_out_of_plane"]),
        },
        "basement_wall": {
            "f11": bsmnt_in,
            "f22": bsmnt_in,
            "f12": bsmnt_in,
            "m11": bsmnt_out,
            "m22": bsmnt_out,
            "m12": bsmnt_out,
        },
        "slab": {
            "f11": float(t42["slab"]),
            "f22": float(t42["slab"]),
            "f12": float(t42["slab"]),
            "m11": float(t42["slab"]),
            "m22": float(t42["slab"]),
            "m12": float(t42["slab"]),
        },
    }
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
        tgt = targets_by_role[role]
        bad_keys = [k for k in _AREA_MOD_KEYS if abs(vals[k] - tgt[k]) > 1e-4]
        if bad_keys:
            mismatched.append({
                "name": name,
                "role": role,
                "mismatched_keys": bad_keys,
                "observed": vals,
                "expected": tgt,
            })
    if mismatched:
        return "FAIL", ["AREA_TABLE_4_2_MODIFIERS_MISMATCHED"], {
            "wall_slab_modifiers_audited": True,
            "basement_wall_modifier_basis": bsmnt_basis,
            "area_properties_checked": len(area_mods),
            "all_area_properties_match_table_4_2": False,
            "mismatched_area_properties": mismatched,
        }
    return "PASS", [], {
        "wall_slab_modifiers_audited": True,
        "basement_wall_modifier_basis": bsmnt_basis,
        "area_properties_checked": len(area_mods),
        "all_area_properties_match_table_4_2": True,
    }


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
        "non_rc_steel_section_count": len(audit.get("non_rc_steel_sections", ())),
        "all_steel_uncracked": audit.get("all_steel_uncracked", True),
        "missing_assignment_count": len(audit.get("missing_assignment_ids", ())),
    }
    reasons = [str(st or "MODIFIERS_INCOMPLETE_OR_MISMATCHED")]
    if area_mods is not None:
        _, a_reasons, a_details = _audit_area_modifiers(area_mods, prof, pre=pre)
        details.update(a_details)
        reasons.extend(a_reasons)
    return _check("cracked_section_modifiers", "FAIL", reasons, details)


def _check_modal_mass_participation(snapshot: Mapping[str, Any]) -> dict[str, Any]:
    pre = snapshot.get("preflight_inputs") if isinstance(snapshot.get("preflight_inputs"), Mapping) else {}
    modal = pre.get("modal_participation")
    if not isinstance(modal, Mapping):
        return _check("modal_mass_participation", "HOLD", ["MODAL_PARTICIPATION_MISSING"])
    ux = _finite(modal.get("ux_cumulative"))
    uy = _finite(modal.get("uy_cumulative"))
    if ux is None or uy is None or not (0.0 <= ux <= 1.0) or not (0.0 <= uy <= 1.0):
        return _check("modal_mass_participation", "HOLD", ["MODAL_PARTICIPATION_INVALID"])
    reasons: list[str] = []
    if ux < MODAL_MASS_THRESHOLD or uy < MODAL_MASS_THRESHOLD:
        reasons.append("TBDY_4_8_2_3_MODAL_MASS_BELOW_95_PCT")
    status = "FAIL" if reasons else "PASS"
    return _check(
        "modal_mass_participation",
        status,
        reasons,
        {"ux_cumulative": ux, "uy_cumulative": uy, "threshold": MODAL_MASS_THRESHOLD},
    )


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
    scaling = pre.get("base_shear_scaling")
    details: dict[str, Any] = {
        "expected_axes": expected_axes,
        "beta_scaling_recorded": isinstance(scaling, Mapping),
    }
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
    status = "FAIL" if reasons else "PASS"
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
        "gate_decision": decision,
        "eligible_for_calculation": eligible,
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }
    payload["result_sha256"] = digest(payload)
    return payload
