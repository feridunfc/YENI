"""Fail-closed formal release-gate evaluator and engineer sign-off validator.

Pure projection/policy leaf module: performs NO structural calculation and
imports NO display modules. Missing or unobserved inputs always evaluate to
HOLD or FAIL, never PASS. Software never self-certifies formal compliance.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
import hashlib
import hmac
import json
import math
from typing import Any

from ..canonical import digest as _digest

SCHEMA = "tbdy.next.release-gate.v1"
SIGNOFF_SCHEMA = "tbdy.next.engineer-signoff.v1"
DECISION_NOT_READY = "NOT_READY"
DECISION_READY_FOR_SIGNOFF = "READY_FOR_ENGINEER_SIGNOFF"
DECISION_SIGNED_CANDIDATE = "SIGNED_ENGINEER_RELEASE_CANDIDATE"
STAGE4_SCHEMA = "tbdy.next.stage4-readiness.v1"
STAGE4_NOT_READY = "NOT_READY"
STAGE4_SIGNED_CANDIDATE = "STAGE4_SIGNED_CANDIDATE_NOT_AUTO_RELEASED"
EVIDENCE_CLASSES = frozenset(("E0", "E1", "E2", "E3", "E4"))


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


_ALLOWED_GENERATION_CHECK_IDS = frozenset(("ANALYSIS_GENERATION", "LOCK_UNITS_GENERATION"))
_ALLOWED_PASS_WALL_STATUSES = frozenset((
    "DELIVERED_SCOPED_RESULT",
    "WITHIN_LIMIT",
    "SATISFIED",
    "NOT_APPLICABLE",
))
_ALLOWED_PASS_SLAB_STATUSES = frozenset((
    "DELIVERED_SCOPED_RESULT",
    "WITHIN_LIMIT",
    "SATISFIED",
    "MEETS_MINIMUM",
    "NOT_APPLICABLE",
))


def _canonical_signoff_bytes(signoff: Mapping[str, Any]) -> tuple[bytes, str]:
    payload = {k: v for k, v in signoff.items() if k != "detached_signature"}
    payload_sha = _digest(payload)
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
    return raw, payload_sha


def _secret_bytes(secret_key: str | bytes) -> bytes:
    raw = secret_key.encode("utf-8") if isinstance(secret_key, str) else bytes(secret_key)
    if not raw:
        raise ValueError("SIGNING_SECRET_REQUIRED")
    return raw


def sign_engineer_signoff(
    signoff: Mapping[str, Any],
    secret_key: str | bytes,
    *,
    key_id: str = "engineer-key-1",
) -> dict[str, Any]:
    """Attach a detached HMAC-SHA256 signature block over canonical sign-off payload bytes."""
    if not isinstance(signoff, Mapping):
        raise ValueError("SIGNOFF_MUST_BE_OBJECT")
    kid = _non_empty_str(key_id)
    if not kid:
        raise ValueError("SIGNING_KEY_ID_REQUIRED")
    key_bytes = _secret_bytes(secret_key)
    raw_bytes, payload_sha = _canonical_signoff_bytes(signoff)
    mac_hex = hmac.new(key_bytes, raw_bytes, hashlib.sha256).hexdigest()
    return {
        **dict(signoff),
        "detached_signature": {
            "algorithm": "HMAC-SHA256",
            "key_id": kid,
            "payload_sha256": payload_sha,
            "signature_hex": mac_hex,
        },
    }


def verify_detached_signoff_signature(
    signoff: Mapping[str, Any],
    secret_key: str | bytes,
) -> dict[str, Any]:
    """Verify the detached HMAC-SHA256 signature block against canonical payload bytes."""
    if not isinstance(signoff, Mapping):
        return {"verified": False, "reason": "DETACHED_SIGNATURE_REQUIRED", "key_id": None, "algorithm": "HMAC-SHA256"}
    sig = signoff.get("detached_signature")
    if not isinstance(sig, Mapping):
        return {"verified": False, "reason": "DETACHED_SIGNATURE_REQUIRED", "key_id": None, "algorithm": "HMAC-SHA256"}
    alg = str(sig.get("algorithm") or "").strip().upper()
    kid = _non_empty_str(sig.get("key_id"))
    if alg != "HMAC-SHA256":
        return {"verified": False, "reason": "DETACHED_SIGNATURE_ALGORITHM_UNSUPPORTED", "key_id": kid, "algorithm": alg or "UNKNOWN"}
    sig_hex = _non_empty_str(sig.get("signature_hex"))
    declared_sha = _non_empty_str(sig.get("payload_sha256"))
    if not kid or not sig_hex or not declared_sha:
        return {"verified": False, "reason": "DETACHED_SIGNATURE_MALFORMED", "key_id": kid, "algorithm": "HMAC-SHA256"}
    try:
        key_bytes = _secret_bytes(secret_key)
        raw_bytes, payload_sha = _canonical_signoff_bytes(signoff)
    except (TypeError, ValueError):
        return {"verified": False, "reason": "DETACHED_SIGNATURE_MALFORMED", "key_id": kid, "algorithm": "HMAC-SHA256"}
    if not hmac.compare_digest(declared_sha.lower(), payload_sha.lower()):
        return {"verified": False, "reason": "DETACHED_SIGNATURE_PAYLOAD_MISMATCH", "key_id": kid, "algorithm": "HMAC-SHA256"}
    expected_hex = hmac.new(key_bytes, raw_bytes, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected_hex.lower(), sig_hex.lower()):
        return {"verified": False, "reason": "DETACHED_SIGNATURE_INVALID", "key_id": kid, "algorithm": "HMAC-SHA256"}
    return {"verified": True, "reason": None, "key_id": kid, "algorithm": "HMAC-SHA256"}


def validate_engineer_signoff(
    signoff: Any,
    *,
    run_id: str,
    results_sha256: str,
    input_sha256: str,
    require_spectral_policy_acceptance: bool = False,
    signing_secret: str | bytes | None = None,
) -> dict[str, Any]:
    """Validate a SHA-256 content-bound responsible-engineer self-attestation with optional detached HMAC-SHA256 verification."""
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

    detached_verified = False
    signature_key_id: str | None = None
    if signing_secret is not None:
        sig_ver = verify_detached_signoff_signature(signoff, signing_secret)
        detached_verified = bool(sig_ver["verified"])
        signature_key_id = sig_ver["key_id"]
        if not detached_verified and sig_ver["reason"]:
            reasons.append(sig_ver["reason"])

    return {
        "provided": True,
        "valid": not reasons,
        "reasons": reasons,
        "signoff_sha256": sig_sha,
        "engineer_name": engineer_name,
        "license_id": license_id,
        "signed_at_utc": signed_at_utc,
        "spectral_policy_acknowledged": sp_acc is True,
        "detached_signature_verified": detached_verified,
        **({"signature_key_id": signature_key_id} if signature_key_id is not None else {}),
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
    if decision == "HOLD_MISSING_INPUT":
        return _gate("G1_PREFLIGHT_AUDIT", "Pre-flight model audit gate", "HOLD", ["PREFLIGHT_HOLD_MISSING_INPUT"], {"gate_decision": decision})
    if decision != "QUALIFIED_FOR_CALCULATION":
        return _gate(
            "G1_PREFLIGHT_AUDIT",
            "Pre-flight model audit gate",
            "FAIL",
            [f"PREFLIGHT_NOT_QUALIFIED:{decision or 'UNKNOWN'}"],
            {"gate_decision": decision},
        )
    checks = _seq(pf.get("checks"))
    fails: list[str] = []
    holds: list[str] = []
    for raw in checks:
        chk = _m(raw)
        cid = str(chk.get("check_id") or chk.get("id") or "UNKNOWN").strip()
        st = str(chk.get("status") or "").strip().upper()
        reasons = _seq(chk.get("reasons"))
        if cid == "combination_book" and st == "PASS":
            det = _m(chk.get("details"))
            c100 = _m(det.get("coefficient_100_30_audit"))
            two_stage = _seq(det.get("two_stage_coefficient_audits"))
            c100_st = str(c100.get("status") or "").strip().upper()
            c100_ev = c100.get("evaluated_seismic_combos")
            ts_no_ortho = any(
                str(_m(it).get("status") or "").strip().upper() == "NO_ORTHOGONAL_SEISMIC_COMBOS"
                for it in two_stage
            )
            ts_ev_vals = [
                _m(it).get("evaluated_seismic_combos")
                for it in two_stage
                if isinstance(_m(it).get("evaluated_seismic_combos"), int)
                and not isinstance(_m(it).get("evaluated_seismic_combos"), bool)
            ]
            if c100_st == "NO_ORTHOGONAL_SEISMIC_COMBOS" or ts_no_ortho:
                fails.append("PREFLIGHT_CHECK_FAILED:combination_book:NO_ORTHOGONAL_SEISMIC_COMBOS")
                continue
            if (isinstance(c100_ev, int) and not isinstance(c100_ev, bool) and c100_ev <= 0) or (
                ts_ev_vals and sum(ts_ev_vals) <= 0
            ):
                holds.append("PREFLIGHT_CHECK_NOT_PASS:combination_book:HOLD_ZERO_DENOMINATOR")
                continue
        if st == "FAIL":
            fails.append(f"PREFLIGHT_CHECK_FAILED:{cid}")
        elif st != "PASS":
            holds.append(f"PREFLIGHT_CHECK_NOT_PASS:{cid}:{st or 'ABSENT'}")
        elif reasons:
            holds.append(f"PREFLIGHT_CHECK_PASS_WITH_REASONS:{cid}")
    if fails:
        return _gate("G1_PREFLIGHT_AUDIT", "Pre-flight model audit gate", "FAIL", fails + holds, {"gate_decision": decision})
    if holds:
        return _gate("G1_PREFLIGHT_AUDIT", "Pre-flight model audit gate", "HOLD", holds, {"gate_decision": decision})
    return _gate("G1_PREFLIGHT_AUDIT", "Pre-flight model audit gate", "PASS", [], {"gate_decision": decision})


def _eval_generation(summary: Mapping[str, Any]) -> dict[str, Any]:
    pf = _m(summary.get("preflight_model_audit"))
    if pf.get("analysis_generation_proven") is False:
        return _gate("G2_ANALYSIS_GENERATION", "Analysis generation proof", "FAIL", ["ANALYSIS_GENERATION_FAILED"])
    checks = _seq(pf.get("checks"))
    gen_checks = [
        _m(c) for c in checks
        if str(_m(c).get("check_id") or _m(c).get("id") or "").strip().upper() in _ALLOWED_GENERATION_CHECK_IDS
    ]
    if not gen_checks:
        return _gate("G2_ANALYSIS_GENERATION", "Analysis generation proof", "HOLD", ["ANALYSIS_GENERATION_UNPROVEN"])
    statuses: list[str] = []
    details_unproven = False
    details_failed = False
    for chk in gen_checks:
        st = str(chk.get("status") or "").strip().upper()
        statuses.append(st)
        det = _m(chk.get("details"))
        if "analysis_generation_proven" in det:
            if det.get("analysis_generation_proven") is False:
                details_failed = True
            elif det.get("analysis_generation_proven") is not True:
                details_unproven = True
    if any(s == "FAIL" for s in statuses) or details_failed:
        return _gate("G2_ANALYSIS_GENERATION", "Analysis generation proof", "FAIL", ["ANALYSIS_GENERATION_FAILED"], {"statuses": statuses})
    if all(s == "PASS" for s in statuses) and not details_unproven:
        return _gate("G2_ANALYSIS_GENERATION", "Analysis generation proof", "PASS", [], {"statuses": statuses})
    return _gate("G2_ANALYSIS_GENERATION", "Analysis generation proof", "HOLD", ["ANALYSIS_GENERATION_UNPROVEN"], {"statuses": statuses})


def _eval_physical_scope(summary: Mapping[str, Any]) -> dict[str, Any]:
    sc = _m(summary.get("physical_scope"))
    count = _pos_int(sc.get("story_count"))
    if count is None:
        return _gate("G3_PHYSICAL_STORY_SCOPE", "Physical story scope census", "HOLD", ["PHYSICAL_STORY_SCOPE_INCOMPLETE"])
    holds: list[str] = []
    stories = _seq(sc.get("stories"))
    if stories and len(stories) != count:
        holds.append(f"PHYSICAL_STORY_SCOPE_MISMATCH:{len(stories)}/{count}")
    pf = _m(summary.get("preflight_model_audit"))
    for raw in _seq(pf.get("checks")):
        chk = _m(raw)
        cid = str(chk.get("check_id") or chk.get("id") or "").strip().lower()
        if cid == "story_and_basement_topology":
            pf_sc = _pos_int(_m(chk.get("details")).get("story_count"))
            if pf_sc is not None and count < max(pf_sc - 1, 1):
                holds.append(f"PHYSICAL_STORY_SCOPE_BELOW_PREFLIGHT:{count}<{max(pf_sc - 1, 1)}")
    status = "HOLD" if holds else "PASS"
    return _gate("G3_PHYSICAL_STORY_SCOPE", "Physical story scope census", status, holds, {"story_count": count})


def _eval_global_stability(summary: Mapping[str, Any]) -> dict[str, Any]:
    gb = _m(summary.get("global_behavior"))
    drift_summary = _m(gb.get("drift_summary"))
    drift_eval = _nonneg_int(drift_summary.get("evaluated_count")) or 0
    drift_expected = _pos_int(drift_summary.get("expected_count"))
    drift_rows = _seq(_m(gb.get("drifts_periods_diaphragm")).get("drift_rows"))
    theta_obj = _m(gb.get("storey_theta"))
    theta_rows = _seq(theta_obj.get("rows"))
    theta_expected = _pos_int(theta_obj.get("expected_count"))
    fails: list[str] = []
    holds: list[str] = []
    if drift_eval <= 0:
        holds.append("STORY_DRIFT_NOT_EVALUATED")
    elif not drift_rows:
        holds.append("STORY_DRIFT_ROWS_MISSING")
    if drift_expected is not None and drift_eval < drift_expected:
        holds.append(f"STORY_DRIFT_COVERAGE_PARTIAL:{drift_eval}/{drift_expected}")
    if not theta_rows:
        holds.append("SECOND_ORDER_THETA_NOT_EVALUATED")
    elif theta_expected is not None and len(theta_rows) < theta_expected:
        holds.append(f"SECOND_ORDER_THETA_COVERAGE_PARTIAL:{len(theta_rows)}/{theta_expected}")
    drift_exc = 0
    drift_missing_ratio = 0
    for row in drift_rows:
        r0008 = _num(_m(row).get("ratio_0008"))
        if r0008 is None:
            drift_missing_ratio += 1
        elif r0008 > 1.0:
            drift_exc += 1
    if drift_missing_ratio > 0:
        holds.append(f"STORY_DRIFT_RATIO_MISSING:{drift_missing_ratio}")
    if drift_exc > 0:
        fails.append(f"STORY_DRIFT_EXCEEDANCE:{drift_exc}")
    theta_exc = 0
    theta_malformed = 0
    for row in theta_rows:
        cols = _seq(row)
        if len(cols) < 8:
            theta_malformed += 1
            continue
        theta = _num(cols[6])
        limit = _num(cols[7])
        if theta is None or limit is None:
            theta_malformed += 1
            continue
        if theta > limit:
            theta_exc += 1
    if theta_malformed > 0:
        holds.append(f"SECOND_ORDER_THETA_ROW_MALFORMED:{theta_malformed}")
    if theta_exc > 0:
        fails.append(f"SECOND_ORDER_THETA_EXCEEDANCE:{theta_exc}")
    scaling = _m(gb.get("modal_base_shear_scaling"))
    if not scaling:
        scaling = _m(summary.get("modal_base_shear_scaling"))
    evaluated_v08 = _nonneg_int(scaling.get("evaluated_directions")) or 0
    beta_x = _num(scaling.get("beta_x"))
    beta_y = _num(scaling.get("beta_y"))
    if evaluated_v08 <= 0 and beta_x is None and beta_y is None:
        holds.append("V08_BETA_MISSING")
    status = "FAIL" if fails else ("HOLD" if holds else "PASS")
    return _gate(
        "G4_GLOBAL_SEISMIC_STABILITY",
        "Global drift and second-order stability",
        status,
        fails + holds,
        {
            "drift_evaluated": drift_eval,
            "drift_rows": len(drift_rows),
            "theta_rows": len(theta_rows),
            "theta_malformed": theta_malformed,
            "drift_exceedances": drift_exc,
            "theta_exceedances": theta_exc,
            "v08_evaluated_directions": evaluated_v08,
            "gamma_e": scaling.get("governing_gamma_e"),
        },
    )


def _eval_columns(summary: Mapping[str, Any]) -> dict[str, Any]:
    cols = _m(summary.get("columns"))
    expected = _nonneg_int(cols.get("expected_count"))
    if expected is None or expected <= 0:
        return _gate("G5_COLUMNS_AND_SCWB", "Columns PMM, axial, and SCWB", "HOLD", ["COLUMN_POPULATION_ABSENT"])
    failed_list = _seq(cols.get("failed_columns"))
    counts = _m(cols.get("status_counts"))
    evaluated_raw = _nonneg_int(cols.get("evaluated_count"))
    if evaluated_raw is not None:
        evaluated = evaluated_raw
    else:
        evaluated = sum(v for v in counts.values() if isinstance(v, int) and not isinstance(v, bool) and v >= 0)
    unevaluated = max(expected - evaluated, 0)
    fail_count = sum(v for k, v in counts.items() if "fail" in str(k).lower() and isinstance(v, int) and not isinstance(v, bool) and v > 0)
    hold_count = sum(v for k, v in counts.items() if "hold" in str(k).lower() and isinstance(v, int) and not isinstance(v, bool) and v > 0)
    axial_exc_raw = _nonneg_int(_m(_m(cols.get("column_engineering")).get("axial")).get("exceedances"))
    joints_scwb = _m(summary.get("joints_and_scwb"))
    scwb_obj = _m(joints_scwb.get("scwb"))
    js_obj = _m(joints_scwb.get("joint_shear"))
    scwb_below_raw = _nonneg_int(scwb_obj.get("below_1_0_count"))
    scwb_total = _nonneg_int(scwb_obj.get("total")) or 0
    js_total = _nonneg_int(js_obj.get("total")) or 0
    rot_holds = _nonneg_int(_m(cols.get("column_shear_audit")).get("rotated_hold_count"))
    fails: list[str] = []
    holds: list[str] = []
    if failed_list or fail_count > 0:
        fails.append(f"COLUMN_GATE_FAILURES:{max(len(failed_list), fail_count)}")
    if axial_exc_raw is None:
        holds.append("COLUMN_AXIAL_EXCEEDANCE_MISSING")
    elif axial_exc_raw > 0:
        fails.append(f"COLUMN_AXIAL_EXCEEDANCES:{axial_exc_raw}")
    if scwb_below_raw is None:
        holds.append("SCWB_BELOW_COUNT_MISSING")
    elif scwb_below_raw > 0:
        fails.append(f"SCWB_BELOW_1_0:{scwb_below_raw}")
    if scwb_obj.get("slab_steel_participation_included") is False and scwb_total > 0:
        holds.append("SCWB_SLAB_STEEL_PARTICIPATION_EXCLUDED")
    if js_obj.get("slab_steel_participation_included") is False and js_total > 0:
        holds.append("JOINT_SHEAR_SLAB_STEEL_PARTICIPATION_EXCLUDED")
    if rot_holds is not None and rot_holds > 0:
        holds.append(f"ROTATED_COLUMN_CAPACITY_SHEAR_HOLD:{rot_holds}")
    if hold_count > 0:
        holds.append(f"COLUMN_HOLDS_OPEN:{hold_count}")
    if evaluated < expected:
        holds.append(f"COLUMN_COVERAGE_PARTIAL:{evaluated}/{expected}")
    elif evaluated > expected:
        holds.append(f"COLUMN_COUNT_INCONSISTENT:{evaluated}/{expected}")
    status = "FAIL" if fails else ("HOLD" if holds else "PASS")
    return _gate(
        "G5_COLUMNS_AND_SCWB",
        "Columns PMM, axial, and SCWB",
        status,
        fails + holds,
        {
            "expected": expected,
            "evaluated": evaluated,
            "unevaluated": unevaluated,
            "failed": max(len(failed_list), fail_count),
            "hold": hold_count,
            "axial_exc": axial_exc_raw,
            "scwb_below_1_0": scwb_below_raw,
        },
    )


def _eval_beams(summary: Mapping[str, Any]) -> dict[str, Any]:
    beams = _m(summary.get("beams"))
    count = _nonneg_int(beams.get("beam_count"))
    if count is None or count <= 0:
        return _gate("G6_BEAMS_ULS_AND_SLS", "Beams ULS and SLS", "HOLD", ["BEAM_POPULATION_ABSENT"])
    qualified_raw = _nonneg_int(beams.get("qualified_beam_count"))
    long_raw = _nonneg_int(beams.get("concurrent_longitudinal_exceedances"))
    stir_raw = _nonneg_int(beams.get("concurrent_stirrup_exceedances"))
    web_raw = _nonneg_int(beams.get("combined_web_crushing_exceedances"))
    sls = _m(beams.get("serviceability"))
    def_raw = _nonneg_int(sls.get("deflection_exceedances"))
    crk_raw = _nonneg_int(sls.get("crack_exceedances"))
    fails: list[str] = []
    holds: list[str] = []
    if long_raw is None or stir_raw is None or web_raw is None:
        holds.append("BEAM_ULS_EXCEEDANCE_COUNTS_MISSING")
    else:
        uls_exc = long_raw + stir_raw + web_raw
        if uls_exc > 0:
            fails.append(f"BEAM_ULS_EXCEEDANCES:{uls_exc}")
    if def_raw is None or crk_raw is None:
        holds.append("BEAM_SLS_EXCEEDANCE_COUNTS_MISSING")
    else:
        sls_exc = def_raw + crk_raw
        if sls_exc > 0:
            fails.append(f"BEAM_SLS_EXCEEDANCES:{sls_exc}")
    sls_expected = _nonneg_int(sls.get("expected")) or 0
    sls_eval_def = _nonneg_int(sls.get("evaluated_deflection")) or 0
    sls_eval_crk = _nonneg_int(sls.get("evaluated_crack")) or 0
    if sls_expected > 0:
        if sls_eval_def == 0:
            holds.append("BEAM_SLS_NOT_EVALUATED")
        elif sls_eval_def < sls_expected:
            holds.append(f"BEAM_SLS_DEFLECTION_COVERAGE_PARTIAL:{sls_eval_def}/{sls_expected}")
        if sls_eval_crk < sls_expected:
            holds.append(f"BEAM_SLS_CRACK_COVERAGE_PARTIAL:{sls_eval_crk}/{sls_expected}")
    if qualified_raw is None:
        holds.append("BEAM_QUALIFIED_COUNT_MISSING")
        qualified = 0
    else:
        qualified = qualified_raw
        if qualified < count:
            holds.append(f"BEAM_QUALIFICATION_PARTIAL:{qualified}/{count}")
    status = "FAIL" if fails else ("HOLD" if holds else "PASS")
    uls_total = (long_raw + stir_raw + web_raw) if (long_raw is not None and stir_raw is not None and web_raw is not None) else None
    sls_total = (def_raw + crk_raw) if (def_raw is not None and crk_raw is not None) else None
    return _gate(
        "G6_BEAMS_ULS_AND_SLS",
        "Beams ULS and SLS",
        status,
        fails + holds,
        {
            "beam_count": count,
            "qualified": qualified,
            "unevaluated": max(count - qualified, 0),
            "uls_exc": uls_total,
            "sls_exc": sls_total,
            "sls_expected": sls_expected,
            "sls_evaluated_deflection": sls_eval_def,
            "sls_evaluated_crack": sls_eval_crk,
        },
    )


def _eval_walls_slabs_supports(summary: Mapping[str, Any]) -> dict[str, Any]:
    wj = _m(summary.get("walls_and_joints"))
    ws = _m(wj.get("wall_sections_summary"))
    ss = _m(summary.get("slabs_and_supports"))
    sf = _m(ss.get("slab_flexure"))
    ssls = _m(ss.get("slab_serviceability"))
    failed_sup_raw = _nonneg_int(ss.get("failed_support_count"))
    held_sup_raw = _nonneg_int(ss.get("held_support_count"))
    slab_flex_exc_raw = _nonneg_int(sf.get("exceedance_count"))
    slab_def_exc_raw = _nonneg_int(ssls.get("deflection_exceedances"))
    slab_crk_exc_raw = _nonneg_int(ssls.get("crack_exceedances"))
    sf_expected = _nonneg_int(sf.get("expected")) or 0
    sf_eval = _nonneg_int(sf.get("evaluated")) or 0
    ssls_expected = _nonneg_int(ssls.get("expected")) or 0
    ssls_eval_def = _nonneg_int(ssls.get("evaluated_deflection")) or 0
    ssls_eval_crk = _nonneg_int(ssls.get("evaluated_crack")) or 0
    wall_axial_exc_raw = _nonneg_int(ws.get("axial_limit_exceedances"))
    wall_st = str(wj.get("wall_capacity_shear_status") or "").strip().upper()
    slab_st = str(ss.get("slab_thickness_status") or "").strip().upper()
    fails: list[str] = []
    holds: list[str] = []
    if failed_sup_raw is None:
        holds.append("SUPPORT_FAILURE_COUNT_MISSING")
    elif failed_sup_raw > 0:
        fails.append(f"SUPPORT_FAILURES:{failed_sup_raw}")
    if slab_flex_exc_raw is not None and slab_flex_exc_raw > 0:
        fails.append(f"SLAB_FLEXURE_EXCEEDANCES:{slab_flex_exc_raw}")
    elif sf_expected > 0 and slab_flex_exc_raw is None:
        holds.append("SLAB_FLEXURE_EXCEEDANCE_COUNT_MISSING")
    sf_fe_sing_held = _nonneg_int(sf.get("fe_singularity_held_count")) or 0
    if sf_fe_sing_held > 0:
        holds.append(f"SLAB_FLEXURE_FE_SINGULARITY_HOLD:{sf_fe_sing_held}")
    if sf_expected > 0:
        if sf_eval == 0:
            holds.append("SLAB_FLEXURE_NOT_EVALUATED")
        elif sf_eval < sf_expected:
            holds.append(f"SLAB_FLEXURE_COVERAGE_PARTIAL:{sf_eval}/{sf_expected}")
    if slab_def_exc_raw is None or slab_crk_exc_raw is None:
        holds.append("SLAB_SLS_EXCEEDANCE_COUNTS_MISSING")
    elif slab_def_exc_raw or slab_crk_exc_raw:
        fails.append(f"SLAB_SLS_EXCEEDANCES:{slab_def_exc_raw + slab_crk_exc_raw}")
    ssls_fe_sing_held = _nonneg_int(ssls.get("fe_singularity_held_count")) or 0
    if ssls_fe_sing_held > 0:
        holds.append(f"SLAB_SLS_FE_SINGULARITY_HOLD:{ssls_fe_sing_held}")
    if wall_axial_exc_raw is None:
        holds.append("WALL_AXIAL_EXCEEDANCE_COUNT_MISSING")
    elif wall_axial_exc_raw > 0:
        fails.append(f"WALL_AXIAL_EXCEEDANCES:{wall_axial_exc_raw}")
    if held_sup_raw is None:
        holds.append("SUPPORT_HOLD_COUNT_MISSING")
    elif held_sup_raw > 0:
        holds.append(f"SUPPORT_HOLDS_OPEN:{held_sup_raw}")
    if ssls_expected > 0:
        if ssls_eval_def == 0:
            holds.append("SLAB_SLS_NOT_EVALUATED")
        elif ssls_eval_def < ssls_expected:
            holds.append(f"SLAB_SLS_DEFLECTION_COVERAGE_PARTIAL:{ssls_eval_def}/{ssls_expected}")
        if ssls_eval_crk < ssls_expected:
            holds.append(f"SLAB_SLS_CRACK_COVERAGE_PARTIAL:{ssls_eval_crk}/{ssls_expected}")
    if wall_st not in _ALLOWED_PASS_WALL_STATUSES:
        holds.append(f"WALL_STATUS_INCOMPLETE:{wall_st or 'ABSENT'}")
    comp_holds = _nonneg_int(ws.get("compound_pier_hold_count"))
    if comp_holds is not None and comp_holds > 0:
        holds.append(f"UNSUPPORTED_COMPOUND_PIER_GEOMETRY:{comp_holds}")
    fc_cont = _m(ss.get("foundation_continuation"))
    if (_nonneg_int(fc_cont.get("evaluated_columns")) or 0) > 0:
        fc_failed = _nonneg_int(fc_cont.get("failed_columns")) or 0
        if fc_failed > 0:
            fails.append(f"FOUNDATION_CONTINUATION_FAILURES:{fc_failed}")
    if slab_st not in _ALLOWED_PASS_SLAB_STATUSES:
        holds.append(f"SLAB_STATUS_INCOMPLETE:{slab_st or 'ABSENT'}")
    mf = _m(ss.get("mat_foundation"))
    if (_nonneg_int(mf.get("total_mat_panels")) or 0) > 0:
        mf_cp = _m(mf.get("contact_pressure"))
        mf_pu = _m(mf.get("punching"))
        mf_fl = _m(mf.get("flexure"))
        mf_xc = _m(mf_cp.get("elastic_displacement_crosscheck"))
        bearing_st = str(mf_cp.get("bearing_status") or "").strip().upper()
        cp_st = str(mf_cp.get("status") or "").strip().upper()
        punch_exc = _nonneg_int(mf_pu.get("exceedance_count")) or 0
        cp_eval = _nonneg_int(mf_cp.get("evaluated_panel_count")) or 0
        cp_held = _nonneg_int(mf_cp.get("held_panel_count")) or 0
        if bearing_st == "EXCEEDANCE":
            fails.append("MAT_BEARING_EXCEEDANCE")
        if punch_exc > 0:
            fails.append(f"MAT_PUNCHING_EXCEEDANCES:{punch_exc}")
        if str(mf_xc.get("status") or "").strip().upper() == "DISCREPANCY_DETECTED":
            holds.append("MAT_SPRING_REACTION_DISAGREEMENT")
        if (
            mf_cp.get("compression_only_linear_uplift_detected") is True
            or cp_st == "HOLD_COMPRESSION_ONLY_LINEAR_UPLIFT"
        ):
            holds.append("MAT_COMPRESSION_ONLY_LINEAR_UPLIFT")
        if cp_eval == 0:
            holds.append("MAT_CONTACT_NOT_EVALUATED")
        elif cp_held > 0:
            holds.append(f"MAT_CONTACT_HOLDS_OPEN:{cp_held}")
        if bearing_st == "HOLD_BEARING_LIMIT_NOT_DECLARED":
            holds.append("MAT_BEARING_LIMIT_NOT_DECLARED")
        if mf_fl:
            fl_exc = _nonneg_int(mf_fl.get("exceedance_count")) or 0
            fl_st = str(mf_fl.get("status") or "").strip().upper()
            if fl_exc > 0:
                fails.append(f"MAT_FLEXURE_EXCEEDANCES:{fl_exc}")
            elif fl_st == "HOLD_MISSING_MAT_SHELL_MOMENTS":
                holds.append("MAT_FLEXURE_SHELL_MOMENTS_MISSING")
    status = "FAIL" if fails else ("HOLD" if holds else "PASS")
    slab_sls_total = (slab_def_exc_raw + slab_crk_exc_raw) if (slab_def_exc_raw is not None and slab_crk_exc_raw is not None) else None
    return _gate(
        "G7_WALLS_SLABS_AND_SUPPORTS",
        "Walls, slabs, and foundation supports",
        status,
        fails + holds,
        {
            "failed_supports": failed_sup_raw,
            "held_supports": held_sup_raw,
            "slab_flex_exc": slab_flex_exc_raw,
            "slab_sls_exc": slab_sls_total,
            "wall_axial_exc": wall_axial_exc_raw,
            "wall_status": wall_st or "ABSENT",
            "slab_status": slab_st or "ABSENT",
        },
    )


def evaluate_release_gate(
    summary: Mapping[str, Any],
    *,
    signoff: Mapping[str, Any] | None = None,
    signing_secret: str | bytes | None = None,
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
            signing_secret=signing_secret,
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


def _eval_oracle_closure(oracle_reconciliation: Mapping[str, Any] | None) -> dict[str, Any]:
    """Evaluate Stage-4 oracle reconciliation closure from flat or wall_oracle_reconciliation dicts."""
    if not isinstance(oracle_reconciliation, Mapping):
        return {
            "closed": False,
            "status": "HOLD_ORACLE_RECONCILIATION_MISSING",
            "source_status": None,
            "matched_pairs": 0,
            "discrepancy_count": 0,
            "steel_mismatch_count": 0,
        }
    src_status = str(oracle_reconciliation.get("status") or "").strip().upper() or None
    shear_m = _m(oracle_reconciliation.get("shear"))
    axial_m = _m(oracle_reconciliation.get("axial"))
    if shear_m or axial_m:
        matched_pairs = (
            (_nonneg_int(shear_m.get("matched_count")) or 0)
            + (_nonneg_int(axial_m.get("matched_count")) or 0)
        )
        discrepancy_count = (
            (_nonneg_int(shear_m.get("discrepancy_count")) or 0)
            + (_nonneg_int(axial_m.get("discrepancy_count")) or 0)
        )
        steel_mismatch_count = _nonneg_int(shear_m.get("steel_mismatch_count")) or 0
    else:
        matched_pairs = (
            _nonneg_int(oracle_reconciliation.get("matched_pairs"))
            if "matched_pairs" in oracle_reconciliation
            else (_nonneg_int(oracle_reconciliation.get("matched_count")) or 0)
        ) or 0
        if "discrepancy_count" in oracle_reconciliation:
            discrepancy_count = _nonneg_int(oracle_reconciliation.get("discrepancy_count")) or 0
        else:
            discrepancy_count = len(_seq(oracle_reconciliation.get("discrepancies")))
        if "steel_mismatch_count" in oracle_reconciliation:
            steel_mismatch_count = _nonneg_int(oracle_reconciliation.get("steel_mismatch_count")) or 0
        else:
            steel_mismatch_count = len(_seq(oracle_reconciliation.get("steel_mismatches")))

    basis_parity = _m(oracle_reconciliation.get("basis_parity"))
    input_mismatch_count = (
        _nonneg_int(shear_m.get("input_mismatch_count"))
        or _nonneg_int(basis_parity.get("input_mismatch_count"))
        or _nonneg_int(oracle_reconciliation.get("input_mismatch_count"))
        or 0
    )

    if src_status == "ORACLE_INPUT_MISMATCH" or (input_mismatch_count > 0 and src_status != "ORACLE_STEEL_MISMATCH"):
        closed = False
        status = "FAIL_ORACLE_INPUT_MISMATCH"
    elif src_status == "ORACLE_STEEL_MISMATCH" or steel_mismatch_count > 0:
        closed = False
        status = "FAIL_ORACLE_STEEL_MISMATCH"
    elif src_status == "ORACLE_DISCREPANCY_DOCUMENTED" or discrepancy_count > 0:
        closed = False
        status = "FAIL_ORACLE_DISCREPANCY_OPEN"
    elif (
        src_status in ("ORACLE_VERIFIED", "SATISFIED_ORACLE_VERIFIED")
        and matched_pairs > 0
        and discrepancy_count == 0
        and steel_mismatch_count == 0
        and input_mismatch_count == 0
    ):
        closed = True
        status = "ORACLE_VERIFIED"
    else:
        closed = False
        status = "HOLD_ORACLE_PENDING"

    return {
        "closed": closed,
        "status": status,
        "source_status": src_status,
        "matched_pairs": matched_pairs,
        "discrepancy_count": discrepancy_count,
        "steel_mismatch_count": steel_mismatch_count,
        "input_mismatch_count": input_mismatch_count,
    }


def _sha256_hex(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(ch in "0123456789abcdef" for ch in value)
    )


def _bind_oracle_to_run(
    oracle_reconciliation: Mapping[str, Any] | None,
    summary: Mapping[str, Any],
    closure: dict[str, Any],
) -> dict[str, Any]:
    """Require the Stage-4 oracle to carry the same run id, input hash and result hash."""
    if not isinstance(oracle_reconciliation, Mapping):
        return closure
    src = _m(summary)
    prov = _m(src.get("provenance"))
    run_id = str(src.get("run_id") or "").strip()
    input_sha = prov.get("input_sha256")
    results_sha = prov.get("results_sha256")
    oracle_run = str(oracle_reconciliation.get("run_id") or "").strip()
    oracle_input = oracle_reconciliation.get("input_sha256")
    oracle_results = oracle_reconciliation.get("results_sha256")
    bound = dict(closure)
    bound["run_id"] = oracle_run or None
    bound["input_sha256"] = oracle_input
    bound["results_sha256"] = oracle_results
    if not run_id or not _sha256_hex(input_sha) or not _sha256_hex(results_sha):
        bound["closed"] = False
        bound["status"] = "HOLD_ORACLE_RUN_BINDING_MISSING"
        return bound
    if not oracle_run or not _sha256_hex(oracle_input) or not _sha256_hex(oracle_results):
        bound["closed"] = False
        bound["status"] = "HOLD_ORACLE_RUN_BINDING_MISSING"
        return bound
    if oracle_run != run_id or oracle_input != input_sha or oracle_results != results_sha:
        bound["closed"] = False
        bound["status"] = "FAIL_ORACLE_RUN_BINDING_MISMATCH"
        return bound
    return bound


def evaluate_stage4_signoff_readiness(
    summary: Mapping[str, Any],
    *,
    oracle_reconciliation: Mapping[str, Any] | None = None,
    signoff: Any = None,
    signing_secret: str | bytes | None = None,
    require_detached_signature: bool = True,
) -> dict[str, Any]:
    """Combine G1–G7 technical gates, oracle closure, and detached engineer sign-off.

    Never auto-promotes ``formal_compliance`` or ``engineering_release``: even when all
    checks pass and the detached HMAC-SHA256 signature verifies, release remains an
    external human decision.
    """
    src = _m(summary)
    gate = evaluate_release_gate(src, signoff=signoff, signing_secret=signing_secret)
    oracle = _bind_oracle_to_run(oracle_reconciliation, src, _eval_oracle_closure(oracle_reconciliation))
    blockers: list[str] = []
    if not gate["technical_gates_clear"]:
        blockers.append("TECHNICAL_GATES_NOT_CLEAR")
    if not oracle["closed"]:
        blockers.append(f"ORACLE_NOT_CLOSED:{oracle['status']}")
    if not gate["signoff"]["valid"]:
        blockers.append("SIGNOFF_INVALID_OR_MISSING")
    if require_detached_signature and not gate["signoff"].get("detached_signature_verified"):
        blockers.append("DETACHED_SIGNATURE_NOT_VERIFIED")
    stage4_ready = not blockers
    record: dict[str, Any] = {
        "schema": STAGE4_SCHEMA,
        "run_id": str(src.get("run_id") or ""),
        "model": str(src.get("model") or ""),
        "stage4_status": STAGE4_SIGNED_CANDIDATE if stage4_ready else STAGE4_NOT_READY,
        "stage4_ready_for_external_release": stage4_ready,
        "blockers": blockers,
        "release_gate": gate,
        "oracle_closure": oracle,
        "detached_signature_required": bool(require_detached_signature),
        "software_self_certification": False,
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }
    return {**record, "result_sha256": _digest(record)}


def _e4_source_hash_run_ok(
    rec: Mapping[str, Any],
    *,
    expected_run_id: str | None = None,
    expected_input_sha256: str | None = None,
    expected_results_sha256: str | None = None,
) -> bool:
    source = str(rec.get("source") or "").strip()
    run_id = str(rec.get("run_id") or "").strip()
    input_sha = rec.get("input_sha256")
    results_sha = rec.get("results_sha256") or rec.get("result_sha256")
    if not source or not run_id or not _sha256_hex(input_sha) or not _sha256_hex(results_sha):
        return False
    if expected_run_id and run_id != expected_run_id:
        return False
    if expected_input_sha256 and input_sha != expected_input_sha256:
        return False
    if expected_results_sha256 and results_sha != expected_results_sha256:
        return False
    return True


def audit_stage4_evidence_pack(
    evidence_items: Sequence[Mapping[str, Any]],
    *,
    expected_run_id: str | None = None,
    expected_input_sha256: str | None = None,
    expected_results_sha256: str | None = None,
) -> dict[str, Any]:
    """Audit E0–E4 evidence class distribution; E4 independent verification never auto-releases."""
    counts: dict[str, int] = {cls: 0 for cls in sorted(EVIDENCE_CLASSES)}
    invalid_count = 0
    verified_e4 = 0
    for item in _seq(evidence_items):
        rec = _m(item)
        cls = str(rec.get("evidence_class") or "").strip().upper()
        if cls not in EVIDENCE_CLASSES:
            invalid_count += 1
            continue
        if cls == "E4" and not _e4_source_hash_run_ok(
            rec,
            expected_run_id=expected_run_id,
            expected_input_sha256=expected_input_sha256,
            expected_results_sha256=expected_results_sha256,
        ):
            invalid_count += 1
            continue
        counts[cls] += 1
        if cls == "E4":
            verified_e4 += 1
    has_independent_e4 = verified_e4 > 0
    status = (
        "E4_INDEPENDENT_EVIDENCE_PRESENT_NOT_RELEASED"
        if (has_independent_e4 and invalid_count == 0)
        else "HOLD_E4_INDEPENDENT_EVIDENCE_REQUIRED"
    )
    return {
        "schema": "tbdy.next.stage4-evidence-audit.v1",
        "status": status,
        "counts_by_class": counts,
        "invalid_count": invalid_count,
        "has_independent_e4": has_independent_e4,
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }


def build_closure_dashboard(
    summary: Mapping[str, Any],
    *,
    gate_result: Mapping[str, Any] | None = None,
    oracle_reconciliation: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a structured walls/foundations/holds closure status dashboard (read-only)."""
    src = _m(summary)
    gate = dict(gate_result) if isinstance(gate_result, Mapping) else evaluate_release_gate(src)
    wj = _m(src.get("walls_and_joints"))
    ws = _m(wj.get("wall_sections_summary"))
    ss = _m(src.get("slabs_and_supports"))
    mf = _m(ss.get("mat_foundation"))
    mf_cp = _m(mf.get("contact_pressure"))
    mf_pu = _m(mf.get("punching"))
    mf_fl = _m(mf.get("flexure"))
    sp = _m(mf_pu.get("seismic_punching"))
    fc_cont = _m(ss.get("foundation_continuation"))
    gates = list(_seq(gate.get("gates")))
    open_holds_by_gate: dict[str, list[str]] = {}
    total_hold_reasons = 0
    total_fail_reasons = 0
    for g in gates:
        gm = _m(g)
        gid = str(gm.get("id") or "")
        st = str(gm.get("status") or "").upper()
        reasons = [str(r) for r in _seq(gm.get("reasons"))]
        if st == "HOLD":
            open_holds_by_gate[gid] = reasons
            total_hold_reasons += len(reasons)
        elif st == "FAIL":
            total_fail_reasons += len(reasons)
    return {
        "schema": "tbdy.next.closure-dashboard.v1",
        "run_id": str(src.get("run_id") or ""),
        "model": str(src.get("model") or ""),
        "gate_decision": str(gate.get("decision") or DECISION_NOT_READY),
        "passed_gates": list(_seq(gate.get("passed_gates"))),
        "held_gates": list(_seq(gate.get("held_gates"))),
        "failed_gates": list(_seq(gate.get("failed_gates"))),
        "total_hold_reasons": total_hold_reasons,
        "total_fail_reasons": total_fail_reasons,
        "open_holds_by_gate": open_holds_by_gate,
        "walls_closure": {
            "evaluated_capacity_shear": _nonneg_int(ws.get("evaluated_capacity_shear")) or 0,
            "satisfied_capacity_shear": _nonneg_int(ws.get("satisfied_capacity_shear")) or 0,
            "conditional_seismic_sections": _nonneg_int(ws.get("conditional_seismic_sections")) or 0,
            "compound_pier_hold_count": _nonneg_int(ws.get("compound_pier_hold_count")) or 0,
            "capacity_shear_basis_audit": dict(_m(ws.get("capacity_shear_basis_audit"))) if ws.get("capacity_shear_basis_audit") else None,
        },
        "foundations_closure": {
            "mat_status": str(mf.get("status") or "NOT_EVALUATED"),
            "contact_status": str(mf_cp.get("status") or "NOT_EVALUATED"),
            "bearing_status": str(mf_cp.get("bearing_status") or "NOT_EVALUATED"),
            "punching_status": str(mf_pu.get("status") or "NOT_EVALUATED"),
            "punching_branch_counts": dict(_m(mf_pu.get("branch_counts"))),
            "seismic_punching_status": str(sp.get("status") or "HOLD_SEISMIC_PUNCHING_CASE_REQUIRED") if mf_pu else "NOT_EVALUATED",
            "flexure_status": str(mf_fl.get("status") or "NOT_EVALUATED"),
            "flexure_exceedance_count": _nonneg_int(mf_fl.get("exceedance_count")) or 0,
            "foundation_continuation": {
                "evaluated_columns": _nonneg_int(fc_cont.get("evaluated_columns")) or 0,
                "sufficient_columns": _nonneg_int(fc_cont.get("sufficient_columns")) or 0,
                "failed_columns": _nonneg_int(fc_cont.get("failed_columns")) or 0,
            },
        },
        "stage4_oracle_closure": _bind_oracle_to_run(
            oracle_reconciliation, src, _eval_oracle_closure(oracle_reconciliation),
        ),
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }


__all__ = [
    "DECISION_NOT_READY",
    "DECISION_READY_FOR_SIGNOFF",
    "DECISION_SIGNED_CANDIDATE",
    "EVIDENCE_CLASSES",
    "SCHEMA",
    "SIGNOFF_SCHEMA",
    "STAGE4_NOT_READY",
    "STAGE4_SCHEMA",
    "STAGE4_SIGNED_CANDIDATE",
    "audit_stage4_evidence_pack",
    "build_closure_dashboard",
    "build_engineer_signoff_draft",
    "evaluate_release_gate",
    "evaluate_stage4_signoff_readiness",
    "sign_engineer_signoff",
    "validate_engineer_signoff",
    "verify_detached_signoff_signature",
]
