"""Non-mutating HOLD histogram and fail-relaxation guardrail comparator.

Tracks HOLD distributions and physical failure counts across model captures or
replays. If ANY physical failure count decreases between ``before`` and ``after``,
flags ``relaxation_suspected=True`` and emits
``FAIL_PHYSICAL_FAILURE_COUNT_DROPPED_STOP`` so capture improvements can never
masquerade as silent relaxation.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..canonical import digest
from .release_gate import evaluate_release_gate

SCHEMA = "tbdy.next.hold-histogram.v1"
COMPARISON_SCHEMA = "tbdy.next.hold-histogram-comparison.v1"
STATUS_VALID = "HISTOGRAM_COMPARISON_VALID_NO_FAIL_RELAXATION"
STATUS_FAIL_DROP_STOP = "FAIL_PHYSICAL_FAILURE_COUNT_DROPPED_STOP"


def _m(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return default
    return value


def build_hold_histogram(
    summary: Mapping[str, Any],
    *,
    v33_result: Mapping[str, Any] | None = None,
    native_precision_count: int | None = None,
) -> dict[str, Any]:
    """Build a canonical HOLD and physical-failure histogram from an engineer summary."""
    src = _m(summary)
    cols = _m(src.get("columns"))
    col_status = {str(k): _int(v) for k, v in _m(cols.get("status_counts")).items()}
    col_hold_reasons = {str(k): _int(v) for k, v in _m(cols.get("hold_reason_counts")).items()}
    failed_cols = cols.get("failed_columns")
    col_fail_cnt = len(failed_cols) if isinstance(failed_cols, list) else col_status.get("failed", 0)
    col_hold_cnt = col_status.get("hold", sum(col_hold_reasons.values()))

    beams = _m(src.get("beams"))
    beam_total = _int(beams.get("beam_count"))
    beam_qual = _int(beams.get("qualified_beam_count"))
    beam_non_qual = _int(beams.get("non_qualified_total"), max(0, beam_total - beam_qual))

    wj = _m(src.get("walls_and_joints"))
    ws = _m(wj.get("wall_sections_summary"))
    basis_audit = _m(ws.get("capacity_shear_basis_audit"))
    sw_sum = _m(basis_audit.get("strong_wall_summary"))

    ss = _m(src.get("slabs_and_supports"))
    sf = _m(ss.get("slab_flexure"))
    ssl = _m(ss.get("slab_serviceability"))
    mf = _m(ss.get("mat_foundation"))

    sway = _m(_m(src.get("global_behavior")).get("story_sway_index"))
    bpa = _m(sway.get("basement_sway_policy_audit"))
    re_ev = _m(bpa.get("restraint_evidence"))

    v33 = _m(v33_result) if v33_result is not None else _m(mf.get("v33_equilibrium"))

    gate = evaluate_release_gate(src)
    gate_statuses: dict[str, str] = {}
    for g in gate.get("gates") or ():
        if isinstance(g, Mapping) and g.get("id"):
            gate_statuses[str(g["id"])] = str(g.get("status") or "")
    gate_hold_cnt = sum(1 for st in gate_statuses.values() if st == "HOLD")
    gate_fail_cnt = sum(1 for st in gate_statuses.values() if st == "FAIL")
    gate_pass_cnt = sum(1 for st in gate_statuses.values() if st == "PASS")

    record: dict[str, Any] = {
        "schema": SCHEMA,
        "run_id": str(src.get("run_id") or ""),
        "columns": {
            "status_counts": col_status,
            "hold_reason_counts": dict(sorted(col_hold_reasons.items())),
            "hold_total": col_hold_cnt,
            "physical_fail_count": col_fail_cnt,
            "native_precision_count": native_precision_count,
        },
        "beams": {
            "total": beam_total,
            "qualified": beam_qual,
            "non_qualified": beam_non_qual,
            "physical_fail_counts": {
                "longitudinal": _int(beams.get("concurrent_longitudinal_exceedances")),
                "stirrup": _int(beams.get("concurrent_stirrup_exceedances")),
                "web_crushing": _int(beams.get("combined_web_crushing_exceedances")),
            },
        },
        "walls": {
            "axial_exceedances": _int(ws.get("axial_limit_exceedances")),
            "compound_pier_holds": _int(ws.get("compound_pier_hold_count"), _int(basis_audit.get("compound_pier_hold_count"))),
            "strong_wall_held": _int(sw_sum.get("held")),
        },
        "slabs_and_supports": {
            "slab_flexure_exceedances": _int(sf.get("exceedance_count")),
            "slab_defl_exceedances": _int(ssl.get("deflection_exceedances")),
            "slab_crack_exceedances": _int(ssl.get("crack_exceedances")),
            "support_held_count": _int(ss.get("held_support_count")),
            "support_failed_count": _int(ss.get("failed_support_count")),
        },
        "sway_restraint_audit": {
            "status": str(re_ev.get("status") or ""),
            "restraint_table_captured": bool(re_ev.get("restraint_table_captured")),
            "restrained_joint_count": _int(re_ev.get("restrained_joint_count")),
            "motor_sway_policy_changed": bool(bpa.get("motor_sway_policy_changed")),
            "hold_released": bool(re_ev.get("hold_released")),
        },
        "v33_equilibrium": {
            "status": str(v33.get("status") or ""),
            "matched_joints": _int(v33.get("matched_joint_count", v33.get("matched_joints"))),
            "mismatched_joints": _int(v33.get("mismatch_count", v33.get("mismatched_joints"))),
        },
        "release_gates": {
            "hold_count": gate_hold_cnt,
            "fail_count": gate_fail_cnt,
            "pass_count": gate_pass_cnt,
            "gate_statuses": dict(sorted(gate_statuses.items())),
        },
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }
    return {**record, "result_sha256": digest(record)}


def compare_hold_histograms(
    before: Mapping[str, Any],
    after: Mapping[str, Any],
) -> dict[str, Any]:
    """Compare before/after HOLD histograms; fail closed if ANY physical FAIL count dropped."""
    b = _m(before)
    a = _m(after)

    tracked_fails: dict[str, tuple[int, int]] = {
        "columns.physical_fail_count": (
            _int(_m(b.get("columns")).get("physical_fail_count")),
            _int(_m(a.get("columns")).get("physical_fail_count")),
        ),
        "beams.longitudinal": (
            _int(_m(_m(b.get("beams")).get("physical_fail_counts")).get("longitudinal")),
            _int(_m(_m(a.get("beams")).get("physical_fail_counts")).get("longitudinal")),
        ),
        "beams.stirrup": (
            _int(_m(_m(b.get("beams")).get("physical_fail_counts")).get("stirrup")),
            _int(_m(_m(a.get("beams")).get("physical_fail_counts")).get("stirrup")),
        ),
        "beams.web_crushing": (
            _int(_m(_m(b.get("beams")).get("physical_fail_counts")).get("web_crushing")),
            _int(_m(_m(a.get("beams")).get("physical_fail_counts")).get("web_crushing")),
        ),
        "walls.axial_exceedances": (
            _int(_m(b.get("walls")).get("axial_exceedances")),
            _int(_m(a.get("walls")).get("axial_exceedances")),
        ),
        "slabs_and_supports.support_failed_count": (
            _int(_m(b.get("slabs_and_supports")).get("support_failed_count")),
            _int(_m(a.get("slabs_and_supports")).get("support_failed_count")),
        ),
    }
    physical_fail_deltas: dict[str, dict[str, int]] = {}
    physical_fail_drops: dict[str, dict[str, int]] = {}
    for key, (vb, va) in tracked_fails.items():
        delta = va - vb
        entry = {"before": vb, "after": va, "delta": delta}
        physical_fail_deltas[key] = entry
        if delta < 0:
            physical_fail_drops[key] = entry

    tracked_holds: dict[str, tuple[int, int]] = {
        "columns.hold_total": (
            _int(_m(b.get("columns")).get("hold_total")),
            _int(_m(a.get("columns")).get("hold_total")),
        ),
        "walls.compound_pier_holds": (
            _int(_m(b.get("walls")).get("compound_pier_holds")),
            _int(_m(a.get("walls")).get("compound_pier_holds")),
        ),
        "walls.strong_wall_held": (
            _int(_m(b.get("walls")).get("strong_wall_held")),
            _int(_m(a.get("walls")).get("strong_wall_held")),
        ),
        "slabs_and_supports.support_held_count": (
            _int(_m(b.get("slabs_and_supports")).get("support_held_count")),
            _int(_m(a.get("slabs_and_supports")).get("support_held_count")),
        ),
        "release_gates.hold_count": (
            _int(_m(b.get("release_gates")).get("hold_count")),
            _int(_m(a.get("release_gates")).get("hold_count")),
        ),
    }
    hold_deltas = {
        key: {"before": vb, "after": va, "delta": va - vb}
        for key, (vb, va) in tracked_holds.items()
    }

    all_col_reasons = sorted(
        set(_m(_m(b.get("columns")).get("hold_reason_counts")).keys())
        | set(_m(_m(a.get("columns")).get("hold_reason_counts")).keys())
    )
    column_hold_reason_deltas = {
        r: {
            "before": _int(_m(_m(b.get("columns")).get("hold_reason_counts")).get(r)),
            "after": _int(_m(_m(a.get("columns")).get("hold_reason_counts")).get(r)),
            "delta": _int(_m(_m(a.get("columns")).get("hold_reason_counts")).get(r))
            - _int(_m(_m(b.get("columns")).get("hold_reason_counts")).get(r)),
        }
        for r in all_col_reasons
    }

    relaxation_suspected = bool(physical_fail_drops)
    record: dict[str, Any] = {
        "schema": COMPARISON_SCHEMA,
        "status": STATUS_FAIL_DROP_STOP if relaxation_suspected else STATUS_VALID,
        "relaxation_suspected": relaxation_suspected,
        "physical_fail_drops": physical_fail_drops,
        "physical_fail_deltas": physical_fail_deltas,
        "hold_deltas": hold_deltas,
        "column_hold_reason_deltas": column_hold_reason_deltas,
        "motor_sway_policy_changed": bool(_m(a.get("sway_restraint_audit")).get("motor_sway_policy_changed")),
        "hold_released": bool(_m(a.get("sway_restraint_audit")).get("hold_released")),
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }
    return {**record, "result_sha256": digest(record)}
