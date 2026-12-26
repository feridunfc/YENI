"""Non-G2 audit owner for rotated column capacity shear HOLDs (P1-3, TBDY 2018 §7.3.7).

Ensures non-axis-aligned columns NEVER silently drop out as ``None`` when
capacity shear ``Ve`` cannot be evaluated along global axes, and documents the
TBDY §7.3.7.2 ``Mp = 1.4 * Mr`` basis separately from TBDY §7.3.5 SCWB design ``Mr``.
"""
from __future__ import annotations

from collections.abc import Mapping
import math
from typing import Any

from ..canonical import digest

SCHEMA = "tbdy.next.column-shear-audit.v1"
HOLD_ROTATED = "HOLD_ROTATED_COLUMN_CAPACITY_SHEAR_UNSUPPORTED"
REASON_ROTATED = "NON_AXIS_ALIGNED_COLUMN_CAPACITY_SHEAR_REQUIRES_OBLIQUE_PROJECTION"

MP_OVERSTRENGTH_BASIS: dict[str, Any] = {
    "factor": 1.4,
    "tbdy_clause": "TBDY 2018 §7.3.7.2",
    "formula": "Mp = 1.4 * Mr",
    "scwb_basis_distinct": (
        "TBDY 2018 §7.3.5 SCWB preserves design Mr (fcd, fyd) without 1.25*fyk or 1.4*Mr."
    ),
}


def _finite(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def is_rotated_angle(angle_deg: float | None, *, tol_deg: float = 1e-3) -> bool:
    """Return True when local-axis rotation is not aligned within tol_deg of 0/90/180/270°."""
    val = _finite(angle_deg)
    if val is None:
        return False
    rem = val % 90.0
    return min(abs(rem), abs(90.0 - rem)) > tol_deg


def _angle_map_from_geometry(source: Mapping[str, Any]) -> dict[str, float]:
    tables = (source.get("geometry_capture") or {}).get("tables") if isinstance(source.get("geometry_capture"), Mapping) else {}
    rows = (tables.get("FRAME_ASSIGNMENTS") or {}).get("rows") if isinstance(tables, Mapping) else ()
    out: dict[str, float] = {}
    for row in rows or ():
        if not isinstance(row, Mapping):
            continue
        uid = row.get("UniqueName")
        ang = _finite(row.get("Angle"))
        if uid is not None and ang is not None:
            out[str(uid)] = ang
    return out


def _shear_missing_or_empty(shear_obj: Any) -> bool:
    if not isinstance(shear_obj, Mapping):
        return True
    axes = shear_obj.get("axes")
    return not isinstance(axes, Mapping) or not axes


def evaluate_rotated_column_shear_holds(
    source: Mapping[str, Any],
    stages: Mapping[str, Any],
) -> dict[str, Any]:
    """Emit explicit HOLD records for rotated columns missing capacity shear Ve (P1-3)."""
    r10 = stages.get("r10_live") if isinstance(stages.get("r10_live"), Mapping) else {}
    per_member = r10.get("per_member") if isinstance(r10.get("per_member"), Mapping) else {}
    angle_fallback = _angle_map_from_geometry(source)

    entries: list[tuple[str, Mapping[str, Any]]] = []
    if per_member:
        for uid, data in sorted(per_member.items()):
            if isinstance(data, Mapping):
                entries.append((str(uid), data))
    elif r10 and r10.get("member_id") and str(r10.get("member_id")) != "ALL":
        entries.append((str(r10["member_id"]), r10))

    rotated_count = 0
    holds: list[dict[str, Any]] = []
    for uid, data in entries:
        ang = _finite(data.get("local_axis_angle_deg"))
        if ang is None:
            ang = angle_fallback.get(uid)
        if not is_rotated_angle(ang):
            continue
        rotated_count += 1
        base_missing = _shear_missing_or_empty(data.get("capacity_shear_ve"))
        eng_missing = _shear_missing_or_empty(data.get("engineer_capacity_shear_ve"))
        if base_missing and eng_missing:
            holds.append({
                "member_id": uid,
                "label": str(data.get("label") or ""),
                "story": str(data.get("story") or ""),
                "local_axis_angle_deg": ang,
                "status": HOLD_ROTATED,
                "reason": REASON_ROTATED,
                "tbdy_clause": "TBDY 2018 §7.3.7",
            })

    status = "HOLD_ROTATED_COLUMNS_PRESENT" if holds else "NO_ROTATED_COLUMN_SHEAR_HOLDS"
    payload: dict[str, Any] = {
        "schema": SCHEMA,
        "checked_column_count": len(entries),
        "rotated_column_count": rotated_count,
        "rotated_hold_count": len(holds),
        "rotated_holds": holds,
        "status": status,
        "mp_overstrength_basis": dict(MP_OVERSTRENGTH_BASIS),
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }
    payload["result_sha256"] = digest(payload)
    return payload


__all__ = [
    "HOLD_ROTATED",
    "MP_OVERSTRENGTH_BASIS",
    "REASON_ROTATED",
    "SCHEMA",
    "evaluate_rotated_column_shear_holds",
    "is_rotated_angle",
]
