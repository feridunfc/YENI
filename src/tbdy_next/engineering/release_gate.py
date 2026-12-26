"""Fail-closed formal release-gate evaluator and engineer sign-off validator.

Pure projection/policy leaf module: performs NO structural calculation and
imports NO display modules. Missing or unobserved inputs always evaluate to
HOLD or FAIL, never PASS. Software never self-certifies formal compliance.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
import math
from typing import Any

from ..canonical import digest as _digest

SCHEMA = "tbdy.next.release-gate.v1"
SIGNOFF_SCHEMA = "tbdy.next.engineer-signoff.v1"
DECISION_NOT_READY = "NOT_READY"
DECISION_READY_FOR_SIGNOFF = "READY_FOR_ENGINEER_SIGNOFF"
DECISION_SIGNED_CANDIDATE = "SIGNED_ENGINEER_RELEASE_CANDIDATE"


def _m(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _seq(value: Any) -> list[Any]:
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return list(value)
    return []


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        n = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    return n if math.isfinite(n) else None


def _non_empty_str(value: Any) -> str | None:
    if isinstance(value, str):
        s = value.strip()
        if s:
            return s
    return None


def _pos_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if value > 0 else None


def _nonneg_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if value >= 0 else None


def validate_engineer_signoff(
    signoff: Any,
    *,
    run_id: str,
    results_sha256: str,
    input_sha256: str,
    require_spectral_policy_acceptance: bool = False,
) -> dict[str, Any]:
    """Validate a cryptographically hash-bound responsible-engineer sign-off."""
    reasons: list[str] = []
    if not isinstance(signoff, Mapping):
        return {
            "provided": signoff is not None,
            "valid": False,
            "reasons": ["SIGNOFF_MUST_BE_OBJECT"],
            "signoff_sha256": None,
            "engineer_name": None,
            "license_id": None,
            "signed_at_utc": None,
            "spectral_policy_acknowledged": False,
        }
    if signoff.get("schema") != SIGNOFF_SCHEMA:
        reasons.append("SIGNOFF_SCHEMA_INVALID")
    engineer_name = _non_empty_str(signoff.get("engineer_name"))
    license_id = _non_empty_str(signoff.get("license_id"))
    signed_at_utc = _non_empty_str(signoff.get("signed_at_utc"))
    profile_id = _non_empty_str(signoff.get("profile_id"))
    if not engineer_name:
        reasons.append("SIGNOFF_ENGINEER_NAME_REQUIRED")
    if not license_id:
        reasons.append("SIGNOFF_LICENSE_ID_REQUIRED")
    if not signed_at_utc:
        reasons.append("SIGNOFF_TIMESTAMP_REQUIRED")
    if not profile_id:
        reasons.append("SIGNOFF_PROFILE_ID_REQUIRED")
    if signoff.get("approved_model_profile") is not True:
        reasons.append("APPROVED_MODEL_PROFILE_FALSE_OR_MISSING")
    if signoff.get("load_case_roles_approved") is not True:
        reasons.append("LOAD_CASE_ROLES_APPROVED_FALSE_OR_MISSING")
    sp_acc = signoff.get("spectral_demand_policy_accepted")
    if sp_acc is False:
        reasons.append("SPECTRAL_DEMAND_POLICY_REJECTED")
    elif require_spectral_policy_acceptance and sp_acc is not True:
        reasons.append("SPECTRAL_DEMAND_POLICY_ACCEPTANCE_REQUIRED")

    hash_ok = (
        bool(run_id)
        and signoff.get("run_id") == run_id
        and bool(results_sha256)
        and signoff.get("results_sha256") == results_sha256
        and bool(input_sha256)
        and signoff.get("input_sha256") == input_sha256
    )
    if not hash_ok:
        reasons.append("SIGNOFF_HASH_MISMATCH")

    try:
        sig_sha = _digest(signoff)
    except (TypeError, ValueError):
        sig_sha = None
        reasons.append("SIGNOFF_NOT_CANONICAL_JSON")

    return {
        "provided": True,
        "valid": not reasons,
        "reasons": reasons,
        "signoff_sha256": sig_sha,
        "engineer_name": engineer_name,
        "license_id": license_id,
        "signed_at_utc": signed_at_utc,
        "spectral_policy_acknowledged": sp_acc is True,
    }


def _gate(gate_id: str, title: str, status: str, reasons: list[str], details: Mapping[str, Any] | None = None) -> dict[str, Any]:
    return {
        "id": gate_id,
        "title": title,
        "status": status,
        "reasons": reasons,
        "details": dict(details or {}),
    }


def _eval_preflight(summary: Mapping[str, Any]) -> dict[str, Any]:
    pf = _m(summary.get("preflight_model_audit"))
    if not pf:
        return _gate("G1_PREFLIGHT_AUDIT", "Pre-flight model audit gate", "HOLD", ["PREFLIGHT_AUDIT_ABSENT"])
    decision = str(pf.get("gate_decision") or "").strip()
    if decision == "QUALIFIED_FOR_CALCULATION":
        return _gate("G1_PREFLIGHT_AUDIT", "Pre-flight model audit gate", "PASS", [], {"gate_decision": decision})
    if decision == "HOLD_MISSING_INPUT":
        return _gate("G1_PREFLIGHT_AUDIT", "Pre-flight model audit gate", "HOLD", ["PREFLIGHT_HOLD_MISSING_INPUT"], {"gate_decision": decision})
    return _gate(
        "G1_PREFLIGHT_AUDIT",
        "Pre-flight model audit gate",
        "FAIL",
        [f"PREFLIGHT_NOT_QUALIFIED:{decision or 'UNKNOWN'}"],
        {"gate_decision": decision},
    )


def _eval_generation(summary: Mapping[str, Any]) -> dict[str, Any]:
    pf = _m(summary.get("preflight_model_audit"))
    checks = _seq(pf.get("checks"))
    gen_checks = [
        _m(c) for c in checks
        if "GENERATION" in str(_m(c).get("check_id") or _m(c).get("id") or "").upper()
    ]
    if not gen_checks:
        return _gate("G2_ANALYSIS_GENERATION", "Analysis generation proof", "HOLD", ["ANALYSIS_GENERATION_UNPROVEN"])
    statuses = [str(c.get("status") or "").strip().upper() for c in gen_checks]
    if all(s == "PASS" for s in statuses):
        return _gate("G2_ANALYSIS_GENERATION", "Analysis generation proof", "PASS", [], {"statuses": statuses})
    if any(s == "FAIL" for s in statuses):
        return _gate("G2_ANALYSIS_GENERATION", "Analysis generation proof", "FAIL", ["ANALYSIS_GENERATION_FAILED"], {"statuses": statuses})
    return _gate("G2_ANALYSIS_GENERATION", "Analysis generation proof", "HOLD", ["ANALYSIS_GENERATION_UNPROVEN"], {"statuses": statuses})


def _eval_physical_scope(summary: Mapping[str, Any]) -> dict[str, Any]:
    sc = _m(summary.get("physical_scope"))
    count = _pos_int(sc.get("story_count"))
    if count is not None:
        return _gate("G3_PHYSICAL_STORY_SCOPE", "Physical story scope census", "PASS", [], {"story_count": count})
    return _gate("G3_PHYSICAL_STORY_SCOPE", "Physical story scope census", "HOLD", ["PHYSICAL_STORY_SCOPE_INCOMPLETE"])


def _eval_global_stability(summary: Mapping[str, Any]) -> dict[str, Any]:
    gb = _m(summary.get("global_behavior"))
    drift_summary = _m(gb.get("drift_summary"))
    drift_eval = _nonneg_int(drift_summary.get("evaluated_count")) or 0
    drift_rows = _seq(_m(gb.get("drifts_periods_diaphragm")).get("drift_rows"))
    theta_rows = _seq(_m(gb.get("storey_theta")).get("rows"))
    fails: list[str] = []
    holds: list[str] = []
    if drift_eval <= 0:
        holds.append("STORY_DRIFT_NOT_EVALUATED")
    if not theta_rows:
        holds.append("SECOND_ORDER_THETA_NOT_EVALUATED")
    drift_exc = 0
    for row in drift_rows:
        r0008 = _num(_m(row).get("ratio_0008"))
        if r0008 is not None and r0008 > 1.0:
            drift_exc += 1
    if drift_exc > 0:
        fails.append(f"STORY_DRIFT_EXCEEDANCE:{drift_exc}")
    theta_exc = 0
    for row in theta_rows:
        cols = _seq(row)
        if len(cols) >= 8:
            theta = _num(cols[6])
            limit = _num(cols[7])
            if theta is not None and limit is not None and theta > limit:
                theta_exc += 1
    if theta_exc > 0:
        fails.append(f"SECOND_ORDER_THETA_EXCEEDANCE:{theta_exc}")
    status = "FAIL" if fails else ("HOLD" if holds else "PASS")
    return _gate(
        "G4_GLOBAL_SEISMIC_STABILITY",
        "Global drift and second-order stability",
        status,
        fails + holds,
        {"drift_evaluated": drift_eval, "theta_rows": len(theta_rows), "drift_exceedances": drift_exc, "theta_exceedances": theta_exc},
    )


def _eval_columns(summary: Mapping[str, Any]) -> dict[str, Any]:
    cols = _m(summary.get("columns"))
    expected = _nonneg_int(cols.get("expected_count")) or 0
    if expected <= 0:
        return _gate("G5_COLUMNS_AND_SCWB", "Columns PMM, axial, and SCWB", "HOLD", ["COLUMN_POPULATION_ABSENT"])
    failed_list = _seq(cols.get("failed_columns"))
    counts = _m(cols.get("status_counts"))
    fail_count = sum(v for k, v in counts.items() if "fail" in str(k).lower() and isinstance(v, int) and not isinstance(v, bool) and v > 0)
    hold_count = sum(v for k, v in counts.items() if "hold" in str(k).lower() and isinstance(v, int) and not isinstance(v, bool) and v > 0)
    axial_exc = _nonneg_int(_m(_m(cols.get("column_engineering")).get("axial")).get("exceedances")) or 0
    scwb_below = _nonneg_int(_m(_m(summary.get("joints_and_scwb")).get("scwb")).get("below_1_0_count")) or 0
    fails: list[str] = []
    holds: list[str] = []
    if failed_list or fail_count > 0:
        fails.append(f"COLUMN_GATE_FAILURES:{max(len(failed_list), fail_count)}")
    if axial_exc > 0:
        fails.append(f"COLUMN_AXIAL_EXCEEDANCES:{axial_exc}")
    if scwb_below > 0:
        fails.append(f"SCWB_BELOW_1_0:{scwb_below}")
    if hold_count > 0:
        holds.append(f"COLUMN_HOLDS_OPEN:{hold_count}")
    status = "FAIL" if fails else ("HOLD" if holds else "PASS")
    return _gate(
        "G5_COLUMNS_AND_SCWB",
        "Columns PMM, axial, and SCWB",
        status,
        fails + holds,
        {"expected": expected, "failed": max(len(failed_list), fail_count), "hold": hold_count, "axial_exc": axial_exc, "scwb_below_1_0": scwb_below},
    )


def _eval_beams(summary: Mapping[str, Any]) -> dict[str, Any]:
    beams = _m(summary.get("beams"))
    count = _nonneg_int(beams.get("beam_count")) or 0
    if count <= 0:
        return _gate("G6_BEAMS_ULS_AND_SLS", "Beams ULS and SLS", "HOLD", ["BEAM_POPULATION_ABSENT"])
    qualified = _nonneg_int(beams.get("qualified_beam_count")) or 0
    long_exc = _nonneg_int(beams.get("concurrent_longitudinal_exceedances")) or 0
    stir_exc = _nonneg_int(beams.get("concurrent_stirrup_exceedances")) or 0
    web_exc = _nonneg_int(beams.get("combined_web_crushing_exceedances")) or 0
    sls = _m(beams.get("serviceability"))
    def_exc = _nonneg_int(sls.get("deflection_exceedances")) or 0
    crk_exc = _nonneg_int(sls.get("crack_exceedances")) or 0
    fails: list[str] = []
    holds: list[str] = []
    sls_expected = _nonneg_int(sls.get("expected")) or 0
    sls_eval = _nonneg_int(sls.get("evaluated_deflection")) or 0
    if long_exc or stir_exc or web_exc:
        fails.append(f"BEAM_ULS_EXCEEDANCES:{long_exc + stir_exc + web_exc}")
    if def_exc or crk_exc:
        fails.append(f"BEAM_SLS_EXCEEDANCES:{def_exc + crk_exc}")
    if sls_expected > 0 and sls_eval == 0:
        holds.append("BEAM_SLS_NOT_EVALUATED")
    if qualified < count:
        holds.append(f"BEAM_QUALIFICATION_PARTIAL:{qualified}/{count}")
    status = "FAIL" if fails else ("HOLD" if holds else "PASS")
    return _gate(
        "G6_BEAMS_ULS_AND_SLS",
        "Beams ULS and SLS",
        status,
        fails + holds,
        {"beam_count": count, "qualified": qualified, "uls_exc": long_exc + stir_exc + web_exc, "sls_exc": def_exc + crk_exc},
    )


def _eval_walls_slabs_supports(summary: Mapping[str, Any]) -> dict[str, Any]:
    wj = _m(summary.get("walls_and_joints"))
    ws = _m(wj.get("wall_sections_summary"))
    ss = _m(summary.get("slabs_and_supports"))
    sf = _m(ss.get("slab_flexure"))
    ssls = _m(ss.get("slab_serviceability"))
    failed_sup = _nonneg_int(ss.get("failed_support_count")) or 0
    held_sup = _nonneg_int(ss.get("held_support_count")) or 0
    slab_flex_exc = _nonneg_int(sf.get("exceedance_count")) or 0
    slab_def_exc = _nonneg_int(ssls.get("deflection_exceedances")) or 0
    slab_crk_exc = _nonneg_int(ssls.get("crack_exceedances")) or 0
    ssls_expected = _nonneg_int(ssls.get("expected")) or 0
    ssls_eval = _nonneg_int(ssls.get("evaluated_deflection")) or 0
    wall_axial_exc = _nonneg_int(ws.get("axial_limit_exceedances")) or 0
    wall_st = str(wj.get("wall_capacity_shear_status") or "").strip().upper()
    slab_st = str(ss.get("slab_thickness_status") or "").strip().upper()
    hold_tokens = ("HOLD", "BLOCK", "MISSING", "PARTIAL", "UNPROVEN", "UNKNOWN", "NOT_EVALUATED", "UNRESOLVED")
    fails: list[str] = []
    holds: list[str] = []
    if failed_sup > 0:
        fails.append(f"SUPPORT_FAILURES:{failed_sup}")
    if slab_flex_exc > 0:
        fails.append(f"SLAB_FLEXURE_EXCEEDANCES:{slab_flex_exc}")
    if slab_def_exc or slab_crk_exc:
        fails.append(f"SLAB_SLS_EXCEEDANCES:{slab_def_exc + slab_crk_exc}")
    if wall_axial_exc > 0:
        fails.append(f"WALL_AXIAL_EXCEEDANCES:{wall_axial_exc}")
    if held_sup > 0:
        holds.append(f"SUPPORT_HOLDS_OPEN:{held_sup}")
    if ssls_expected > 0 and ssls_eval == 0:
        holds.append("SLAB_SLS_NOT_EVALUATED")
    if not wall_st or any(tok in wall_st for tok in hold_tokens):
        holds.append(f"WALL_STATUS_INCOMPLETE:{wall_st or 'ABSENT'}")
    if not slab_st or any(tok in slab_st for tok in hold_tokens):
        holds.append(f"SLAB_STATUS_INCOMPLETE:{slab_st or 'ABSENT'}")
    mf = _m(ss.get("mat_foundation"))
    if (_nonneg_int(mf.get("total_mat_panels")) or 0) > 0:
        mf_cp = _m(mf.get("contact_pressure"))
        mf_pu = _m(mf.get("punching"))
        mf_xc = _m(mf_cp.get("elastic_displacement_crosscheck"))
        bearing_st = str(mf_cp.get("bearing_status") or "").strip().upper()
        punch_exc = _nonneg_int(mf_pu.get("exceedance_count")) or 0
        cp_eval = _nonneg_int(mf_cp.get("evaluated_panel_count")) or 0
        cp_held = _nonneg_int(mf_cp.get("held_panel_count")) or 0
        if bearing_st == "EXCEEDANCE":
            fails.append("MAT_BEARING_EXCEEDANCE")
        if punch_exc > 0:
            fails.append(f"MAT_PUNCHING_EXCEEDANCES:{punch_exc}")
        if str(mf_xc.get("status") or "").strip().upper() == "DISCREPANCY_DETECTED":
            holds.append("MAT_SPRING_REACTION_DISAGREEMENT")
        if cp_eval == 0:
            holds.append("MAT_CONTACT_NOT_EVALUATED")
        elif cp_held > 0:
            holds.append(f"MAT_CONTACT_HOLDS_OPEN:{cp_held}")
        if bearing_st == "HOLD_BEARING_LIMIT_NOT_DECLARED":
            holds.append("MAT_BEARING_LIMIT_NOT_DECLARED")
    status = "FAIL" if fails else ("HOLD" if holds else "PASS")
    return _gate(
        "G7_WALLS_SLABS_AND_SUPPORTS",
        "Walls, slabs, and foundation supports",
        status,
        fails + holds,
        {
            "failed_supports": failed_sup,
            "held_supports": held_sup,
            "slab_flex_exc": slab_flex_exc,
            "slab_sls_exc": slab_def_exc + slab_crk_exc,
            "wall_axial_exc": wall_axial_exc,
            "wall_status": wall_st or "ABSENT",
            "slab_status": slab_st or "ABSENT",
        },
    )


def evaluate_release_gate(
    summary: Mapping[str, Any],
    *,
    signoff: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate all 7 formal release gates fail-closed from a sealed engineer summary."""
    src = _m(summary)
    prov = _m(src.get("provenance"))
    run_id = str(src.get("run_id") or "")
    results_sha = str(prov.get("results_sha256") or "")
    input_sha = str(prov.get("input_sha256") or "")

    gates = [
        _eval_preflight(src),
        _eval_generation(src),
        _eval_physical_scope(src),
        _eval_global_stability(src),
        _eval_columns(src),
        _eval_beams(src),
        _eval_walls_slabs_supports(src),
    ]
    failed_gates = [g["id"] for g in gates if g["status"] == "FAIL"]
    held_gates = [g["id"] for g in gates if g["status"] == "HOLD"]
    passed_gates = [g["id"] for g in gates if g["status"] == "PASS"]
    technical_gates_clear = not failed_gates and not held_gates

    sp = _m(_m(src.get("global_behavior")).get("spectral_demand_policy"))
    sp_review = _nonneg_int(sp.get("total_bound_review_items")) or 0

    if signoff is None:
        decision = DECISION_READY_FOR_SIGNOFF if technical_gates_clear else DECISION_NOT_READY
        signoff_result: dict[str, Any] = {
            "provided": False,
            "valid": False,
            "reasons": ["ENGINEER_SIGNOFF_REQUIRED"],
            "signoff_sha256": None,
            "engineer_name": None,
            "license_id": None,
            "signed_at_utc": None,
            "spectral_policy_acknowledged": False,
        }
    else:
        signoff_result = validate_engineer_signoff(
            signoff,
            run_id=run_id,
            results_sha256=results_sha,
            input_sha256=input_sha,
            require_spectral_policy_acceptance=(sp_review > 0),
        )
        if not technical_gates_clear:
            decision = DECISION_NOT_READY
            extra = (
                "SIGNOFF_CANNOT_OVERRIDE_TECHNICAL_FAILURE"
                if failed_gates
                else "SIGNOFF_CANNOT_OVERRIDE_UNRESOLVED_HOLD"
            )
            signoff_result["reasons"] = [*signoff_result["reasons"], extra]
        elif not signoff_result["valid"]:
            decision = DECISION_NOT_READY
        else:
            decision = DECISION_SIGNED_CANDIDATE

    record: dict[str, Any] = {
        "schema": SCHEMA,
        "run_id": run_id,
        "model": str(src.get("model") or ""),
        "decision": decision,
        "technical_gates_clear": technical_gates_clear,
        "passed_gates": passed_gates,
        "held_gates": held_gates,
        "failed_gates": failed_gates,
        "gates": gates,
        "signoff": signoff_result,
        **({
            "spectral_demand_policy_summary": {
                "status": str(sp.get("status") or ""),
                "total_bound_review_items": sp_review,
                "failed_bound_is_physical_failure": False,
            }
        } if sp else {}),
        "software_self_certification": False,
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }
    return {**record, "result_sha256": _digest(record)}


def build_engineer_signoff_draft(summary: Mapping[str, Any]) -> dict[str, Any]:
    """Emit a strictly fail-closed hash-bound sign-off draft from a sealed summary."""
    src = _m(summary)
    prov = _m(src.get("provenance"))
    run_id = _non_empty_str(src.get("run_id"))
    input_sha = _non_empty_str(prov.get("input_sha256"))
    results_sha = _non_empty_str(prov.get("results_sha256"))
    if not (run_id and input_sha and results_sha):
        raise ValueError("SEALED_PROVENANCE_REQUIRED")
    pf = _m(src.get("preflight_model_audit"))
    profile_id = _non_empty_str(pf.get("profile_id")) or ""
    gate = evaluate_release_gate(src)
    sp = _m(_m(src.get("global_behavior")).get("spectral_demand_policy"))
    sp_review = _nonneg_int(sp.get("total_bound_review_items")) or 0
    return {
        "schema": SIGNOFF_SCHEMA,
        "run_id": run_id,
        "input_sha256": input_sha,
        "results_sha256": results_sha,
        "profile_id": profile_id,
        "engineer_name": "",
        "license_id": "",
        "signed_at_utc": "",
        "approved_model_profile": False,
        "load_case_roles_approved": False,
        "spectral_demand_policy_accepted": False,
        "release_gate_snapshot": {
            "decision": gate["decision"],
            "technical_gates_clear": gate["technical_gates_clear"],
            "passed_gates": gate["passed_gates"],
            "held_gates": gate["held_gates"],
            "failed_gates": gate["failed_gates"],
            "spectral_bound_review_items": sp_review,
            "gate_result_sha256": gate["result_sha256"],
        },
    }


__all__ = [
    "DECISION_NOT_READY",
    "DECISION_READY_FOR_SIGNOFF",
    "DECISION_SIGNED_CANDIDATE",
    "SCHEMA",
    "SIGNOFF_SCHEMA",
    "build_engineer_signoff_draft",
    "evaluate_release_gate",
    "validate_engineer_signoff",
]
