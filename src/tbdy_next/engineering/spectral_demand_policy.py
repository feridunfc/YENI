"""Model-independent GAP-018 spectral demand simultaneity policy & conservative-bound triage.

Pure aggregation/policy leaf module: performs NO structural calculation and
carries NO project-specific literals. RSA Max/Min outputs do not contain unique
simultaneous cross-component force vectors; a failed sufficient interval bound
is NOT alone a proven physical failure.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
import math
from typing import Any

from ..canonical import digest as _digest

SCHEMA = "tbdy.next.spectral-demand-policy.v1"
SIMULTANEITY_BASIS = "RSA_MAX_MIN_CONSERVATIVE_INTERVAL_BOUND"

_COL_WITHIN = "BOUNDED_CORNER_ENVELOPE_WITHIN_CAPACITY_NOT_PROVEN"
_COL_REVIEW = "CONSERVATIVE_CORNER_EXCEEDS_1_0_CONCURRENT_VECTOR_REQUIRED"
_COL_UNRESOLVED = "SPECTRAL_BOUNDING_NUMERIC_UNRESOLVED"


def _m(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _seq(value: Any) -> list[Any]:
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return list(value)
    return []


def _finite(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def evaluate_spectral_demand_policy(
    stages: Mapping[str, Any],
    *,
    beam_independent: Mapping[str, Any] | None = None,
    wall_sections: Mapping[str, Any] | None = None,
    column_rows: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Classify non-simultaneous spectral envelope bounds across columns, beams, and walls."""
    st = _m(stages)
    r08_members = _m(_m(st.get("r08_local_slenderness")).get("per_member"))

    col_meta: dict[str, Mapping[str, Any]] = {}
    for item in _seq(column_rows):
        row = _m(item)
        uid = row.get("member_id")
        if uid is not None:
            col_meta[str(uid)] = row

    col_expected = max(len(_seq(column_rows)), len(r08_members))
    col_within = 0
    col_review = 0
    col_unresolved = 0
    col_max_u: float | None = None
    col_review_members: list[dict[str, Any]] = []

    for uid, raw_member in r08_members.items():
        member = _m(raw_member)
        sp = _m(member.get("spectral_envelope_pmm_scenario"))
        if not sp:
            continue
        status = str(sp.get("status") or "").strip()
        u = _finite(sp.get("max_bounding_utilization"))
        if u is not None and (col_max_u is None or u > col_max_u):
            col_max_u = u
        if status == _COL_WITHIN:
            col_within += 1
        elif status == _COL_REVIEW:
            col_review += 1
            meta = col_meta.get(str(uid), {})
            col_review_members.append({
                "member_id": str(uid),
                "label": str(meta.get("label") or member.get("label") or ""),
                "story": str(meta.get("story") or member.get("story") or ""),
                "governing_combination": str(sp.get("governing_combination") or ""),
                "max_bounding_utilization": u,
                "status": status,
            })
        elif status == _COL_UNRESOLVED:
            col_unresolved += 1

    col_absent = max(col_expected - col_within - col_review - col_unresolved, 0)
    col_review_members.sort(
        key=lambda r: (-(r["max_bounding_utilization"] if r["max_bounding_utilization"] is not None else -1.0), r["member_id"])
    )

    bid = _m(beam_independent)
    beams = [_m(b) for b in _seq(bid.get("beams"))]
    beam_expected_raw = bid.get("beam_count")
    beam_expected = (
        int(beam_expected_raw)
        if isinstance(beam_expected_raw, int) and not isinstance(beam_expected_raw, bool) and beam_expected_raw >= 0
        else len(beams)
    )
    beam_qual = 0
    beam_signed_exc = 0
    beam_review = 0
    beam_box_only = 0
    beam_other_comb = 0
    beam_incomplete = 0
    beam_review_members: list[dict[str, Any]] = []

    for b in beams:
        ust = str(b.get("uls_status") or "").strip()
        if ust == "ULS_QUALIFIED":
            beam_qual += 1
        elif ust == "EXCEEDANCE_DETECTED":
            beam_signed_exc += 1
        elif ust == "SPECTRAL_BOUND_REVIEW_REQUIRED":
            beam_review += 1
            box = _finite(b.get("max_axial_interval_box_utilization"))
            lng = _finite(b.get("concurrent_longitudinal_flexure_torsion_ratio"))
            strp = _finite(b.get("concurrent_stirrup_shear_torsion_ratio"))
            web = _finite(b.get("web_crushing_shear_torsion_ratio"))
            box_only = bool(
                box is not None
                and box > 1.0 + 1e-6
                and all(v is None or v <= 1.0 + 1e-6 for v in (lng, strp, web))
            )
            if box_only:
                beam_box_only += 1
            else:
                beam_other_comb += 1
            ratios = [v for v in (box, lng, strp, web) if v is not None]
            gov_ratio = max(ratios) if ratios else None
            beam_review_members.append({
                "member_id": str(b.get("member_id") or ""),
                "label": str(b.get("label") or ""),
                "story": str(b.get("story") or ""),
                "section_name": str(b.get("section_name") or ""),
                "box_only": box_only,
                "governing_bound_ratio": gov_ratio,
                "max_n0_utilization": _finite(b.get("max_n0_utilization")),
                "max_axial_interval_box_utilization": box,
                "concurrent_longitudinal_flexure_torsion_ratio": lng,
                "concurrent_stirrup_shear_torsion_ratio": strp,
                "web_crushing_shear_torsion_ratio": web,
            })
        else:
            beam_incomplete += 1

    beam_review_members.sort(
        key=lambda r: (-(r["governing_bound_ratio"] if r["governing_bound_ratio"] is not None else -1.0), r["member_id"])
    )

    ws = _m(wall_sections)
    wall_eval = 0
    wall_within = 0
    wall_review = 0
    wall_max_u: float | None = None
    wall_review_sections: list[dict[str, Any]] = []

    for raw_pier in _seq(ws.get("piers")):
        pier = _m(raw_pier)
        pier_name = str(pier.get("pier") or "")
        for raw_sec in _seq(pier.get("seismic_sections")):
            sec = _m(raw_sec)
            pmm = _m(sec.get("pmm"))
            u = _finite(pmm.get("upper_utilization"))
            if u is None:
                continue
            wall_eval += 1
            if wall_max_u is None or u > wall_max_u:
                wall_max_u = u
            if u <= 1.0 + 1e-9:
                wall_within += 1
            else:
                wall_review += 1
                wall_review_sections.append({
                    "pier": pier_name,
                    "story": str(sec.get("story") or ""),
                    "upper_utilization": u,
                    "status": str(pmm.get("status") or "PMM_BOX_INCONCLUSIVE"),
                })

    wall_review_sections.sort(key=lambda r: (-r["upper_utilization"], r["pier"], r["story"]))

    total_review = col_review + beam_review + wall_review
    evaluated_any = (
        col_within + col_review + col_unresolved + beam_qual + beam_signed_exc + beam_review + wall_eval
    ) > 0

    if total_review > 0:
        policy_status = "CONSERVATIVE_BOUND_REVIEW_REQUIRED"
    elif not evaluated_any:
        policy_status = "SPECTRAL_BOUNDS_NOT_EVALUATED"
    elif col_unresolved == 0 and (col_within + beam_qual + wall_within) > 0:
        policy_status = "ALL_EVALUATED_SPECTRAL_BOUNDS_WITHIN_CAPACITY"
    else:
        policy_status = "PARTIAL_SPECTRAL_BOUND_COVERAGE"

    payload: dict[str, Any] = {
        "schema": SCHEMA,
        "status": policy_status,
        "simultaneity_basis": SIMULTANEITY_BASIS,
        "physical_simultaneity_reconstructed": False,
        "failed_bound_is_physical_failure": False,
        "engineer_policy_acceptance": "PENDING",
        "total_bound_review_items": total_review,
        "columns_pmm_envelope": {
            "expected": col_expected,
            "sufficient_bound_within_capacity": col_within,
            "bound_review_required": col_review,
            "numeric_unresolved": col_unresolved,
            "absent_or_held": col_absent,
            "max_bounding_utilization": col_max_u,
            "review_members": col_review_members,
        },
        "beams_uls_spectral_bounds": {
            "expected": beam_expected,
            "uls_qualified": beam_qual,
            "proven_signed_exceedance": beam_signed_exc,
            "bound_review_required": beam_review,
            "bound_review_axial_box_only": beam_box_only,
            "bound_review_shear_torsion_or_long": beam_other_comb,
            "scope_incomplete_or_unverified": beam_incomplete,
            "review_members": beam_review_members,
        },
        "walls_pmm_boxes": {
            "evaluated_boxes": wall_eval,
            "sufficient_bound_within_capacity": wall_within,
            "bound_review_required": wall_review,
            "max_box_utilization": wall_max_u,
            "review_sections": wall_review_sections,
        },
        "engineering_release": "NOT_READY",
        "formal_compliance": "NOT_PROVEN",
    }
    return {**payload, "result_sha256": _digest(payload)}


__all__ = [
    "SCHEMA",
    "SIMULTANEITY_BASIS",
    "evaluate_spectral_demand_policy",
]
