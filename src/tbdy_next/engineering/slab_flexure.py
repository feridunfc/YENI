"""V27 / CHK-150 (GE-CHK-150) two-way slab strip flexural reinforcement.

This module implements two complementary checks for slab flexural design under
TBDY 2018 / TS 500:

* :func:`db212_support_steel_check` -- support (negative moment) cage check with
  explicit sign/face binding.  A negative design moment binds the ``Top`` face,
  a positive moment binds the ``Bottom`` face; a cage placed on the wrong face
  can never satisfy the demand regardless of the provided area.
* :func:`principal_strip_flexure` -- planar shell moment-tensor principal strip
  benchmark.  The ``M11 / M22 / M12`` tensor is diagonalised, each principal
  moment is converted to a required tension area with a rectangular compression
  block (0.85 fcd), and an optional selected cage is checked for moment
  resistance.
* :func:`evaluate_slab_flexure` -- inventory driven evaluation over captured
  ETABS area section assignments, using the same table paths as
  ``building_design.py``.

Only the standard library and :mod:`..etabs_geometry` are used.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping
from typing import Any

from ..etabs_geometry import SLAB_PROPERTIES

SCHEMA = "tbdy.next.slab-flexure.v1"
SLAB_FE_SINGULARITY_HOLD_STATUS = "HOLD_FE_CORNER_SINGULARITY_STRIP_REQUIRED"

__all__ = [
    "SCHEMA",
    "SLAB_FE_SINGULARITY_HOLD_STATUS",
    "db212_support_steel_check",
    "principal_strip_flexure",
    "evaluate_slab_flexure",
]

_AREA_SECTION_TABLE = "Area Assignments - Section Properties"
_SLAB_PROPERTY_TYPES = frozenset({"Slab", "Mat", "Ribbed", "Waffle", "Drop"})
_MISSING_STRIP_REASON = (
    "Shell M11/M22/M12 or design-strip moments and selected cage required"
)
_MISSING_ASSIGNMENTS = "Area Assignments - Section Properties table required"


# --------------------------------------------------------------------------- #
# small numeric helpers
# --------------------------------------------------------------------------- #
def _coerce_float(value: Any) -> float | None:
    """Return ``value`` as a finite float, or ``None`` when not parseable."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(out):
        return None
    return out


def _positive_float(value: Any) -> float | None:
    """Return ``value`` as a strictly positive finite float, else ``None``."""
    out = _coerce_float(value)
    if out is None or out <= 0.0:
        return None
    return out


def _bar_area_mm2(phi_mm: float) -> float:
    return math.pi * (phi_mm ** 2) / 4.0


# --------------------------------------------------------------------------- #
# CHK-150 / DB212 support steel check
# --------------------------------------------------------------------------- #
def db212_support_steel_check(
    *,
    moment_tfm: float,
    as_req_x_cm2_m: float,
    as_req_y_cm2_m: float,
    phi_x_mm: float,
    s_x_mm: float,
    phi_y_mm: float,
    s_y_mm: float,
    h_mm: float,
    placed_face: str | None = None,
) -> dict:
    """Check a support cage against a signed design moment (tfm).

    ``moment_tfm < 0`` binds ``"Top"`` (support tension on top), ``moment_tfm > 0``
    binds ``"Bottom"``.  ``moment_tfm == 0`` raises ``ValueError``.  Satisfaction
    requires the placed face to match the sign-bound face *and* the provided area
    to reach the required area in both directions.
    """
    if moment_tfm == 0:
        raise ValueError("NONZERO_MOMENT_REQUIRED")
    if moment_tfm < 0:
        required_face = "Top"
    else:
        required_face = "Bottom"

    for name, value in (
        ("as_req_x_cm2_m", as_req_x_cm2_m),
        ("as_req_y_cm2_m", as_req_y_cm2_m),
        ("phi_x_mm", phi_x_mm),
        ("s_x_mm", s_x_mm),
        ("phi_y_mm", phi_y_mm),
        ("s_y_mm", s_y_mm),
        ("h_mm", h_mm),
    ):
        if not value > 0:
            raise ValueError(f"{name.upper()}_MUST_BE_POSITIVE")

    actual_face = required_face if placed_face is None else placed_face
    if actual_face not in ("Top", "Bottom"):
        raise ValueError("INVALID_PLACED_FACE")

    face_matches_sign = actual_face == required_face

    as_provided_x_mm2_m = _bar_area_mm2(phi_x_mm) * (1000.0 / s_x_mm)
    as_provided_y_mm2_m = _bar_area_mm2(phi_y_mm) * (1000.0 / s_y_mm)
    as_provided_x_cm2_m = as_provided_x_mm2_m / 100.0
    as_provided_y_cm2_m = as_provided_y_mm2_m / 100.0

    provided_over_required_x = as_provided_x_cm2_m / as_req_x_cm2_m
    provided_over_required_y = as_provided_y_cm2_m / as_req_y_cm2_m

    satisfied_x = face_matches_sign and (
        as_provided_x_cm2_m >= as_req_x_cm2_m - 1e-12
    )
    satisfied_y = face_matches_sign and (
        as_provided_y_cm2_m >= as_req_y_cm2_m - 1e-12
    )
    satisfied = satisfied_x and satisfied_y

    return {
        "required_face": required_face,
        "placed_face": actual_face,
        "face_matches_sign": face_matches_sign,
        "h_mm": h_mm,
        "moment_tfm": moment_tfm,
        "as_req_x_cm2_m": as_req_x_cm2_m,
        "as_req_y_cm2_m": as_req_y_cm2_m,
        "as_provided_x_cm2_m": as_provided_x_cm2_m,
        "as_provided_y_cm2_m": as_provided_y_cm2_m,
        "as_provided_x_mm2_m": as_provided_x_mm2_m,
        "as_provided_y_mm2_m": as_provided_y_mm2_m,
        "provided_over_required_x": provided_over_required_x,
        "provided_over_required_y": provided_over_required_y,
        "satisfied_x": satisfied_x,
        "satisfied_y": satisfied_y,
        "satisfied": satisfied,
    }


# --------------------------------------------------------------------------- #
# CHK-150 principal strip benchmark
# --------------------------------------------------------------------------- #
def wood_armer_moments(
    m11_knm_m: float,
    m22_knm_m: float,
    m12_knm_m: float,
) -> dict[str, float]:
    """Compute exact Wood-Armer bottom (+) and top (-) orthogonal design moments.

    All returned magnitudes are ``>= 0.0``. ``mx_top`` / ``my_top`` are positive
    magnitudes of required hogging (top-face tension) design moments.
    """
    m11 = float(m11_knm_m)
    m22 = float(m22_knm_m)
    m12 = float(m12_knm_m)
    abs_m12 = abs(m12)

    # Bottom face (positive bending moments)
    mx_b = m11 + abs_m12
    my_b = m22 + abs_m12
    if mx_b < 0.0:
        mx_b = 0.0
        my_b = max(0.0, m22 + (m12 * m12) / abs(m11)) if m11 < 0.0 else max(0.0, my_b)
    elif my_b < 0.0:
        my_b = 0.0
        mx_b = max(0.0, m11 + (m12 * m12) / abs(m22)) if m22 < 0.0 else max(0.0, mx_b)

    # Top face (negative/hogging bending moments as positive magnitudes)
    mx_t = -m11 + abs_m12
    my_t = -m22 + abs_m12
    if mx_t < 0.0:
        mx_t = 0.0
        my_t = max(0.0, -m22 + (m12 * m12) / abs(m11)) if m11 > 0.0 else max(0.0, my_t)
    elif my_t < 0.0:
        my_t = 0.0
        mx_t = max(0.0, -m11 + (m12 * m12) / abs(m22)) if m22 > 0.0 else max(0.0, mx_t)

    return {
        "mx_bot_knm_m": mx_b,
        "my_bot_knm_m": my_b,
        "mx_top_knm_m": mx_t,
        "my_top_knm_m": my_t,
    }


def _solve_rect_strip(
    m_knm_m: float,
    *,
    b_mm: float,
    d_mm: float,
    fcd_mpa: float,
    fyd_mpa: float,
) -> tuple[float, float]:
    m_abs = abs(float(m_knm_m))
    if m_abs == 0.0:
        return 0.0, 0.0
    m_nmm = m_abs * 1e6
    disc = (d_mm ** 2) - 2.0 * m_nmm / (0.85 * fcd_mpa * b_mm)
    if disc < 0.0:
        raise ValueError("SECTION_COMPRESSION_LIMIT_EXCEEDED")
    a_req_mm = d_mm - math.sqrt(disc)
    as_req_mm2_m = 0.85 * fcd_mpa * b_mm * a_req_mm / fyd_mpa
    return a_req_mm, as_req_mm2_m


def _check_strip_mesh(
    phi_mm: float | None,
    s_mm: float | None,
    m_demand_knm_m: float,
    as_req_mm2_m: float,
    *,
    b_mm: float,
    d_mm: float,
    fcd_mpa: float,
    fyd_mpa: float,
) -> dict | None:
    if phi_mm is None or s_mm is None:
        return None
    if not phi_mm > 0 or not s_mm > 0:
        raise ValueError("INVALID_REINFORCEMENT")
    m_abs = abs(float(m_demand_knm_m))
    as_prov_mm2_m = _bar_area_mm2(phi_mm) * (1000.0 / s_mm)
    a_prov_mm = as_prov_mm2_m * fyd_mpa / (0.85 * fcd_mpa * b_mm)
    if a_prov_mm >= 2.0 * d_mm:
        raise ValueError("INVALID_COMPRESSION_DEPTH")
    mr_knm_m = as_prov_mm2_m * fyd_mpa * (d_mm - 0.5 * a_prov_mm) / 1e6
    return {
        "phi_mm": phi_mm,
        "s_mm": s_mm,
        "as_provided_mm2_m": as_prov_mm2_m,
        "a_provided_mm": a_prov_mm,
        "mr_knm_m": mr_knm_m,
        "satisfied": (
            mr_knm_m >= m_abs - 1e-9
            and as_prov_mm2_m >= as_req_mm2_m - 1e-9
        ),
    }


def wood_armer_slab_flexure(
    *,
    mx_bot_knm_m: float,
    my_bot_knm_m: float,
    mx_top_knm_m: float,
    my_top_knm_m: float,
    b_mm: float = 1000.0,
    d_mm: float,
    fcd_mpa: float,
    fyd_mpa: float,
    phi_1_mm: float | None = None,
    s_1_mm: float | None = None,
    phi_2_mm: float | None = None,
    s_2_mm: float | None = None,
    phi_1_top_mm: float | None = None,
    s_1_top_mm: float | None = None,
    phi_2_top_mm: float | None = None,
    s_2_top_mm: float | None = None,
    assume_symmetric_top_mesh: bool = False,
) -> dict:
    """Size and check both bottom and top orthogonal slab faces using Wood-Armer demands."""
    for name, value in (
        ("b_mm", b_mm),
        ("d_mm", d_mm),
        ("fcd_mpa", fcd_mpa),
        ("fyd_mpa", fyd_mpa),
    ):
        if not value > 0:
            raise ValueError(f"{name.upper()}_MUST_BE_POSITIVE")
    demands = {
        "mx_bot_knm_m": max(0.0, float(mx_bot_knm_m)),
        "my_bot_knm_m": max(0.0, float(my_bot_knm_m)),
        "mx_top_knm_m": max(0.0, float(mx_top_knm_m)),
        "my_top_knm_m": max(0.0, float(my_top_knm_m)),
    }
    ax_b, asx_b = _solve_rect_strip(demands["mx_bot_knm_m"], b_mm=b_mm, d_mm=d_mm, fcd_mpa=fcd_mpa, fyd_mpa=fyd_mpa)
    ay_b, asy_b = _solve_rect_strip(demands["my_bot_knm_m"], b_mm=b_mm, d_mm=d_mm, fcd_mpa=fcd_mpa, fyd_mpa=fyd_mpa)
    ax_t, asx_t = _solve_rect_strip(demands["mx_top_knm_m"], b_mm=b_mm, d_mm=d_mm, fcd_mpa=fcd_mpa, fyd_mpa=fyd_mpa)
    ay_t, asy_t = _solve_rect_strip(demands["my_top_knm_m"], b_mm=b_mm, d_mm=d_mm, fcd_mpa=fcd_mpa, fyd_mpa=fyd_mpa)

    if assume_symmetric_top_mesh:
        phi_1_top_mm = phi_1_mm if phi_1_top_mm is None else phi_1_top_mm
        s_1_top_mm = s_1_mm if s_1_top_mm is None else s_1_top_mm
        phi_2_top_mm = phi_2_mm if phi_2_top_mm is None else phi_2_top_mm
        s_2_top_mm = s_2_mm if s_2_top_mm is None else s_2_top_mm

    cx_b = _check_strip_mesh(phi_1_mm, s_1_mm, demands["mx_bot_knm_m"], asx_b, b_mm=b_mm, d_mm=d_mm, fcd_mpa=fcd_mpa, fyd_mpa=fyd_mpa)
    cy_b = _check_strip_mesh(phi_2_mm, s_2_mm, demands["my_bot_knm_m"], asy_b, b_mm=b_mm, d_mm=d_mm, fcd_mpa=fcd_mpa, fyd_mpa=fyd_mpa)
    cx_t = _check_strip_mesh(phi_1_top_mm, s_1_top_mm, demands["mx_top_knm_m"], asx_t, b_mm=b_mm, d_mm=d_mm, fcd_mpa=fcd_mpa, fyd_mpa=fyd_mpa)
    cy_t = _check_strip_mesh(phi_2_top_mm, s_2_top_mm, demands["my_top_knm_m"], asy_t, b_mm=b_mm, d_mm=d_mm, fcd_mpa=fcd_mpa, fyd_mpa=fyd_mpa)

    has_bot_demand = demands["mx_bot_knm_m"] > 0.0 or demands["my_bot_knm_m"] > 0.0
    has_top_demand = demands["mx_top_knm_m"] > 0.0 or demands["my_top_knm_m"] > 0.0
    bot_sat: bool | None
    if cx_b is None or cy_b is None:
        bot_sat = False if (has_bot_demand and (phi_1_mm is None or s_1_mm is None)) else None
    else:
        bot_sat = bool(cx_b["satisfied"] and cy_b["satisfied"])

    top_sat: bool | None
    if not has_top_demand:
        top_sat = True if (cx_t is not None and cy_t is not None) or (cx_b is not None and cy_b is not None) else None
    elif cx_t is None or cy_t is None:
        top_sat = False
    else:
        top_sat = bool(cx_t["satisfied"] and cy_t["satisfied"])

    if bot_sat is None or top_sat is None:
        satisfied: bool | None = None
    else:
        satisfied = bool(bot_sat and top_sat)

    return {
        **demands,
        "ax_bot_required_mm": ax_b,
        "asx_bot_required_mm2_m": asx_b,
        "ay_bot_required_mm": ay_b,
        "asy_bot_required_mm2_m": asy_b,
        "ax_top_required_mm": ax_t,
        "asx_top_required_mm2_m": asx_t,
        "ay_top_required_mm": ay_t,
        "asy_top_required_mm2_m": asy_t,
        "bottom_x_selected": cx_b,
        "bottom_y_selected": cy_b,
        "top_x_selected": cx_t,
        "top_y_selected": cy_t,
        "bottom_satisfied": bot_sat,
        "top_satisfied": top_sat,
        "satisfied": satisfied,
        "reason": "TOP_FACE_REINFORCEMENT_NOT_PROVIDED" if (has_top_demand and (cx_t is None or cy_t is None)) else None,
    }


def principal_strip_flexure(
    *,
    m11_knm_m: float,
    m22_knm_m: float,
    m12_knm_m: float,
    b_mm: float = 1000.0,
    d_mm: float,
    fcd_mpa: float,
    fyd_mpa: float,
    phi_1_mm: float | None = None,
    s_1_mm: float | None = None,
    phi_2_mm: float | None = None,
    s_2_mm: float | None = None,
    top_steel_provided: bool = True,
) -> dict:
    """Diagonalise a planar shell moment tensor and size/check principal strips.

    Principal moments follow the standard 2x2 symmetric eigen solution; the
    principal angle is measured from the local 1-axis.  Each principal demand is
    solved by magnitude with a rectangular compression block (``0.85 * fcd``) on
    a strip of width ``b_mm`` and effective depth ``d_mm`` so negative (hogging)
    demands never silently collapse to zero steel. Wood-Armer two-face moments
    are also computed and returned alongside the principal result.
    """
    for name, value in (
        ("b_mm", b_mm),
        ("d_mm", d_mm),
        ("fcd_mpa", fcd_mpa),
        ("fyd_mpa", fyd_mpa),
    ):
        if not value > 0:
            raise ValueError(f"{name.upper()}_MUST_BE_POSITIVE")

    mean_m = 0.5 * (m11_knm_m + m22_knm_m)
    radius_m = math.hypot(0.5 * (m11_knm_m - m22_knm_m), m12_knm_m)
    m1_knm_m = mean_m + radius_m
    m2_knm_m = mean_m - radius_m
    theta_deg = 0.5 * math.degrees(
        math.atan2(2.0 * m12_knm_m, m11_knm_m - m22_knm_m)
    )

    a1_required_mm, as1_required_mm2_m = _solve_rect_strip(
        m1_knm_m, b_mm=b_mm, d_mm=d_mm, fcd_mpa=fcd_mpa, fyd_mpa=fyd_mpa
    )
    a2_required_mm, as2_required_mm2_m = _solve_rect_strip(
        m2_knm_m, b_mm=b_mm, d_mm=d_mm, fcd_mpa=fcd_mpa, fyd_mpa=fyd_mpa
    )

    d1 = _check_strip_mesh(
        phi_1_mm, s_1_mm, m1_knm_m, as1_required_mm2_m,
        b_mm=b_mm, d_mm=d_mm, fcd_mpa=fcd_mpa, fyd_mpa=fyd_mpa,
    )
    d2 = _check_strip_mesh(
        phi_2_mm, s_2_mm, m2_knm_m, as2_required_mm2_m,
        b_mm=b_mm, d_mm=d_mm, fcd_mpa=fcd_mpa, fyd_mpa=fyd_mpa,
    )

    reason: str | None = None
    if top_steel_provided is False:
        if m1_knm_m < 0.0 and d1 is not None:
            d1["satisfied"] = False
            reason = "TOP_FACE_REINFORCEMENT_NOT_PROVIDED"
        if m2_knm_m < 0.0 and d2 is not None:
            d2["satisfied"] = False
            reason = "TOP_FACE_REINFORCEMENT_NOT_PROVIDED"

    mr1_selected_knm_m = None if d1 is None else d1["mr_knm_m"]
    mr2_selected_knm_m = None if d2 is None else d2["mr_knm_m"]
    if d1 is None or d2 is None:
        satisfied: bool | None = None
    else:
        satisfied = bool(d1["satisfied"] and d2["satisfied"])

    return {
        "m11_knm_m": m11_knm_m,
        "m22_knm_m": m22_knm_m,
        "m12_knm_m": m12_knm_m,
        "principal_m1_knm_m": m1_knm_m,
        "principal_m2_knm_m": m2_knm_m,
        "principal_angle_deg": theta_deg,
        "m1_tension_face": "Top" if m1_knm_m < 0.0 else "Bottom",
        "m2_tension_face": "Top" if m2_knm_m < 0.0 else "Bottom",
        "a1_required_mm": a1_required_mm,
        "as1_required_mm2_m": as1_required_mm2_m,
        "a2_required_mm": a2_required_mm,
        "as2_required_mm2_m": as2_required_mm2_m,
        "direction_1_selected": d1,
        "direction_2_selected": d2,
        "mr1_selected_knm_m": mr1_selected_knm_m,
        "mr2_selected_knm_m": mr2_selected_knm_m,
        "wood_armer": wood_armer_moments(m11_knm_m, m22_knm_m, m12_knm_m),
        "satisfied": satisfied,
        "reason": reason,
    }


# --------------------------------------------------------------------------- #
# inventory driven evaluation
# --------------------------------------------------------------------------- #
def _inventory(table: Any, key: str) -> dict | None:
    """Index a captured ETABS table by ``key``; ``None`` when not trustworthy."""
    if not isinstance(table, Mapping):
        return None
    if table.get("status") != "CAPTURED":
        return None
    rows = table.get("rows")
    if not isinstance(rows, list):
        return None
    if table.get("row_count") != len(rows):
        return None
    out: dict[str, Any] = {}
    for row in rows:
        if not isinstance(row, Mapping):
            return None
        name = row.get(key)
        if not isinstance(name, str) or not name.strip():
            return None
        if name in out:
            return None
        out[name] = row
    return out


def _missing_strip_row(base: dict) -> dict:
    row = dict(base)
    row.update(
        {
            "combination_id": None,
            "strip_or_cut": None,
            "face": None,
            "cage_revision": None,
            "m11_knm_m": None,
            "m22_knm_m": None,
            "m12_knm_m": None,
            "principal_m1_knm_m": None,
            "principal_m2_knm_m": None,
            "principal_angle_deg": None,
            "a1_required_mm": None,
            "a2_required_mm": None,
            "as1_required_mm2_m": None,
            "as2_required_mm2_m": None,
            "as1_provided_mm2_m": None,
            "as2_provided_mm2_m": None,
            "mr1_selected_knm_m": None,
            "mr2_selected_knm_m": None,
            "direction_1_selected": None,
            "direction_2_selected": None,
            "satisfied": None,
            "status": "Missing input",
            "reason": _MISSING_STRIP_REASON,
        }
    )
    return row


def _wall_object_uids(source: Mapping[str, Any]) -> set[str]:
    """Return UniqueName values belonging to vertical Wall Object Connectivity."""
    uids: set[str] = set()
    area_tables = (source.get("vs06_b1_geometry_source") or {}).get("table_reads", {})
    r10_tables = ((source.get("column_axial") or {}).get("r10_source") or {}).get("table_reads", {})
    for container in (area_tables, r10_tables):
        if not isinstance(container, Mapping):
            continue
        tbl = container.get("Wall Object Connectivity")
        rows = tbl.get("rows") if isinstance(tbl, Mapping) else (tbl if isinstance(tbl, list) else None)
        if not isinstance(rows, (list, tuple)):
            continue
        for row in rows:
            if isinstance(row, Mapping):
                uid = row.get("UniqueName")
                if uid is not None and str(uid).strip():
                    uids.add(str(uid).strip())
    return uids


def evaluate_slab_flexure(
    source: Mapping[str, Any],
    stages: Mapping[str, Any] | None = None,
) -> dict:
    """Evaluate CHK-150 over the captured slab inventory.

    ``stages`` is accepted for interface parity with the other ``tbdy_next``
    evaluators; the flexural check is driven purely by ``source``.
    """
    if not isinstance(source, Mapping):
        source = {}

    area_tables = (source.get("vs06_b1_geometry_source") or {}).get(
        "table_reads", {}
    )
    r10_tables = (source.get("column_axial") or {}).get("r10_source") or {}
    r10_tables = r10_tables.get("table_reads", {})
    if not isinstance(area_tables, Mapping):
        area_tables = {}
    if not isinstance(r10_tables, Mapping):
        r10_tables = {}

    assignments = _inventory(
        area_tables.get(_AREA_SECTION_TABLE), "UniqueName"
    ) or _inventory(r10_tables.get(_AREA_SECTION_TABLE), "UniqueName")
    properties = _inventory(r10_tables.get(SLAB_PROPERTIES), "Name")

    if assignments is None:
        return {
            "schema": SCHEMA,
            "expected": None,
            "evaluated": 0,
            "counts": {},
            "rows": [],
            "missing_input": _MISSING_ASSIGNMENTS,
        }

    props = properties or {}

    def _prop_of(obj: Mapping[str, Any]) -> dict:
        prop = props.get(obj.get("SectProp"))
        return prop if isinstance(prop, Mapping) else {}

    wall_uids = _wall_object_uids(source)
    raw_slab_assignments = [
        obj
        for obj in assignments.values()
        if isinstance(obj, Mapping) and obj.get("PropType") == "Slab"
    ]
    slab_assignments = [
        obj
        for obj in raw_slab_assignments
        if str(obj.get("UniqueName") or "").strip() not in wall_uids
    ]
    excluded_wall_count = len(raw_slab_assignments) - len(slab_assignments)
    slab_objs = [
        obj for obj in slab_assignments if _prop_of(obj).get("PropType") != "Mat"
    ]

    expected: int | None = None
    if properties is not None and all(
        obj.get("SectProp") in props
        and _prop_of(obj).get("PropType") in _SLAB_PROPERTY_TYPES
        for obj in slab_assignments
    ):
        expected = len(slab_objs)

    def _sort_key(obj: Mapping[str, Any]) -> tuple[str, str, str]:
        uid = str(obj.get("UniqueName") or "")
        story = str(obj.get("Story") or "")
        label = str(obj.get("Label") or uid)
        return (story, label, uid)

    slab_objs.sort(key=_sort_key)

    packets = (source.get("slab_flexure_inputs") or {}).get("panels") or {}
    if not isinstance(packets, Mapping):
        packets = {}

    rows: list[dict] = []
    for obj in slab_objs:
        uid = str(obj.get("UniqueName") or "")
        sect = obj.get("SectProp")
        thickness = _positive_float(_prop_of(obj).get("Thickness"))
        base = {
            "uid": uid,
            "story": str(obj.get("Story") or ""),
            "label": str(obj.get("Label") or uid),
            "section_property": sect,
            "thickness_mm": None if thickness is None else thickness * 1000.0,
        }

        packet = packets.get(uid)
        if not isinstance(packet, Mapping):
            rows.append(_missing_strip_row(base))
            continue

        m11 = _coerce_float(packet.get("m11_knm_m"))
        m22 = _coerce_float(packet.get("m22_knm_m"))
        m12 = _coerce_float(packet.get("m12_knm_m"))
        d_mm = _positive_float(packet.get("d_mm"))
        fcd = _positive_float(packet.get("fcd_mpa"))
        fyd = _positive_float(packet.get("fyd_mpa"))
        phi_1 = _positive_float(packet.get("phi_1_mm"))
        s_1 = _positive_float(packet.get("s_1_mm"))
        phi_2 = _positive_float(packet.get("phi_2_mm"))
        s_2 = _positive_float(packet.get("s_2_mm"))

        if (
            m11 is None
            or m22 is None
            or m12 is None
            or d_mm is None
            or fcd is None
            or fyd is None
        ):
            rows.append(_missing_strip_row(base))
            continue

        top_provided = packet.get("top_steel_provided", True)
        if not isinstance(top_provided, bool):
            top_provided = True
        wa_env_raw = packet.get("wood_armer_envelope")
        wa_calc: dict | None = None
        try:
            calc = principal_strip_flexure(
                m11_knm_m=m11,
                m22_knm_m=m22,
                m12_knm_m=m12,
                d_mm=d_mm,
                fcd_mpa=fcd,
                fyd_mpa=fyd,
                phi_1_mm=phi_1,
                s_1_mm=s_1,
                phi_2_mm=phi_2,
                s_2_mm=s_2,
                top_steel_provided=top_provided,
            )
            if isinstance(wa_env_raw, Mapping):
                mx_b = _coerce_float(wa_env_raw.get("mx_bot_knm_m"))
                my_b = _coerce_float(wa_env_raw.get("my_bot_knm_m"))
                mx_t = _coerce_float(wa_env_raw.get("mx_top_knm_m"))
                my_t = _coerce_float(wa_env_raw.get("my_top_knm_m"))
                if None not in (mx_b, my_b, mx_t, my_t):
                    phi_1t = _positive_float(packet.get("phi_1_top_mm"))
                    s_1t = _positive_float(packet.get("s_1_top_mm"))
                    phi_2t = _positive_float(packet.get("phi_2_top_mm"))
                    s_2t = _positive_float(packet.get("s_2_top_mm"))
                    if top_provided and None in (phi_1t, s_1t, phi_2t, s_2t):
                        phi_1t, s_1t, phi_2t, s_2t = phi_1, s_1, phi_2, s_2
                    elif not top_provided:
                        phi_1t = s_1t = phi_2t = s_2t = None
                    wa_calc = wood_armer_slab_flexure(
                        mx_bot_knm_m=mx_b,
                        my_bot_knm_m=my_b,
                        mx_top_knm_m=mx_t,
                        my_top_knm_m=my_t,
                        d_mm=d_mm,
                        fcd_mpa=fcd,
                        fyd_mpa=fyd,
                        phi_1_mm=phi_1,
                        s_1_mm=s_1,
                        phi_2_mm=phi_2,
                        s_2_mm=s_2,
                        phi_1_top_mm=phi_1t,
                        s_1_top_mm=s_1t,
                        phi_2_top_mm=phi_2t,
                        s_2_top_mm=s_2t,
                    )
        except ValueError as exc:
            raw_reason = str(exc)
            twist_dom = bool(
                packet.get("m12_twisting_dominated") is True
                or (abs(m12) > 100.0 and abs(m12) > 2.0 * max(abs(m11), abs(m22), 1.0))
            )
            is_fe_sing = bool(
                packet.get("fe_singularity_suspected") is True
                or (raw_reason == "SECTION_COMPRESSION_LIMIT_EXCEEDED" and twist_dom)
            )
            row = _missing_strip_row(base)
            row.update(
                {
                    "combination_id": packet.get("combination_id"),
                    "strip_or_cut": packet.get("strip_or_cut"),
                    "face": packet.get("face"),
                    "cage_revision": packet.get("cage_revision"),
                    "m11_knm_m": m11,
                    "m22_knm_m": m22,
                    "m12_knm_m": m12,
                    "status": SLAB_FE_SINGULARITY_HOLD_STATUS if is_fe_sing else "Exceeds strip capacity",
                    "reason": (
                        f"FE_CORNER_SINGULARITY_STRIP_REQUIRED:{raw_reason}"
                        if is_fe_sing
                        else raw_reason
                    ),
                }
            )
            if is_fe_sing:
                row["raw_status"] = "Exceeds strip capacity"
                row["raw_reason"] = raw_reason
                row["fe_singularity_held"] = True
            for diag_key in (
                "shell_node_count",
                "uls_wa_peak_knm_m",
                "uls_wa_p95_knm_m",
                "uls_wa_peak_to_p95_ratio",
                "fe_singularity_suspected",
                "m12_twisting_dominated",
            ):
                if diag_key in packet:
                    row[diag_key] = packet[diag_key]
            rows.append(row)
            continue

        d1 = calc["direction_1_selected"] or {}
        d2 = calc["direction_2_selected"] or {}
        satisfied = calc["satisfied"]
        reason = calc.get("reason")
        if wa_calc is not None:
            wa_sat = wa_calc["satisfied"]
            if satisfied is None or wa_sat is None:
                satisfied = None
            else:
                satisfied = bool(satisfied and wa_sat)
            if wa_calc.get("reason") and reason is None:
                reason = wa_calc["reason"]
        if satisfied:
            status = "Satisfies strip demand"
        elif satisfied is False:
            status = "Exceeds strip capacity"
        else:
            status = "Demand calculated"

        row = dict(base)
        row.update(
            {
                "combination_id": packet.get("combination_id"),
                "strip_or_cut": packet.get("strip_or_cut"),
                "face": packet.get("face"),
                "cage_revision": packet.get("cage_revision"),
                "m11_knm_m": calc["m11_knm_m"],
                "m22_knm_m": calc["m22_knm_m"],
                "m12_knm_m": calc["m12_knm_m"],
                "principal_m1_knm_m": calc["principal_m1_knm_m"],
                "principal_m2_knm_m": calc["principal_m2_knm_m"],
                "principal_angle_deg": calc["principal_angle_deg"],
                "m1_tension_face": calc["m1_tension_face"],
                "m2_tension_face": calc["m2_tension_face"],
                "a1_required_mm": calc["a1_required_mm"],
                "a2_required_mm": calc["a2_required_mm"],
                "as1_required_mm2_m": calc["as1_required_mm2_m"],
                "as2_required_mm2_m": calc["as2_required_mm2_m"],
                "as1_provided_mm2_m": d1.get("as_provided_mm2_m"),
                "as2_provided_mm2_m": d2.get("as_provided_mm2_m"),
                "mr1_selected_knm_m": calc["mr1_selected_knm_m"],
                "mr2_selected_knm_m": calc["mr2_selected_knm_m"],
                "direction_1_selected": calc["direction_1_selected"],
                "direction_2_selected": calc["direction_2_selected"],
                "wood_armer": calc["wood_armer"],
                **({"wood_armer_envelope": wa_calc} if wa_calc is not None else {}),
                "satisfied": satisfied,
                "status": status,
                "reason": reason,
            }
        )
        for diag_key in (
            "shell_node_count",
            "uls_wa_peak_knm_m",
            "uls_wa_p95_knm_m",
            "uls_wa_peak_to_p95_ratio",
            "fe_singularity_suspected",
            "m12_twisting_dominated",
        ):
            if diag_key in packet:
                row[diag_key] = packet[diag_key]
        if status == "Exceeds strip capacity" and packet.get("fe_singularity_suspected") is True:
            row["raw_status"] = status
            row["raw_reason"] = reason
            row["fe_singularity_held"] = True
            row["satisfied"] = None
            row["status"] = SLAB_FE_SINGULARITY_HOLD_STATUS
            row["reason"] = f"FE_CORNER_SINGULARITY_STRIP_REQUIRED:{reason or 'PEAK_OVER_P95'}"
        rows.append(row)

    counts = dict(Counter(r["status"] for r in rows))
    evaluated = sum(
        counts.get(k, 0)
        for k in ("Satisfies strip demand", "Exceeds strip capacity")
    )

    payload: dict[str, Any] = {
        "schema": SCHEMA,
        "expected": expected,
        "evaluated": evaluated,
        "counts": counts,
        "rows": rows,
    }
    fe_sing_held_count = sum(1 for r in rows if r.get("fe_singularity_held") is True)
    if fe_sing_held_count > 0 or any("fe_singularity_suspected" in r for r in rows):
        payload["fe_singularity_held_count"] = fe_sing_held_count
    if excluded_wall_count > 0:
        payload["excluded_wall_with_slab_section_count"] = excluded_wall_count
    return payload
