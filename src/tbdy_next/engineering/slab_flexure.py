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

__all__ = [
    "SCHEMA",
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
) -> dict:
    """Diagonalise a planar shell moment tensor and size/check principal strips.

    Principal moments follow the standard 2x2 symmetric eigen solution; the
    principal angle is measured from the local 1-axis.  Each principal demand is
    solved with a rectangular compression block (``0.85 * fcd``) on a strip of
    width ``b_mm`` and effective depth ``d_mm``.  Optional cages per principal
    direction are checked for both moment resistance and area sufficiency.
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

    def _solve_strip(m_knm_m: float) -> tuple[float, float]:
        if m_knm_m <= 0:
            return 0.0, 0.0
        m_nmm = m_knm_m * 1e6
        disc = (d_mm ** 2) - 2.0 * m_nmm / (0.85 * fcd_mpa * b_mm)
        if disc < 0:
            raise ValueError("SECTION_COMPRESSION_LIMIT_EXCEEDED")
        a_req_mm = d_mm - math.sqrt(disc)
        as_req_mm2_m = 0.85 * fcd_mpa * b_mm * a_req_mm / fyd_mpa
        return a_req_mm, as_req_mm2_m

    def _resistance(
        phi_mm: float | None,
        s_mm: float | None,
        m_demand_knm_m: float,
        as_req_mm2_m: float,
    ) -> dict | None:
        if phi_mm is None or s_mm is None:
            return None
        if not phi_mm > 0 or not s_mm > 0:
            raise ValueError("INVALID_REINFORCEMENT")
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
                mr_knm_m >= m_demand_knm_m - 1e-9
                and as_prov_mm2_m >= as_req_mm2_m - 1e-9
            ),
        }

    a1_required_mm, as1_required_mm2_m = _solve_strip(m1_knm_m)
    a2_required_mm, as2_required_mm2_m = _solve_strip(m2_knm_m)

    d1 = _resistance(phi_1_mm, s_1_mm, m1_knm_m, as1_required_mm2_m)
    d2 = _resistance(phi_2_mm, s_2_mm, m2_knm_m, as2_required_mm2_m)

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
        "a1_required_mm": a1_required_mm,
        "as1_required_mm2_m": as1_required_mm2_m,
        "a2_required_mm": a2_required_mm,
        "as2_required_mm2_m": as2_required_mm2_m,
        "direction_1_selected": d1,
        "direction_2_selected": d2,
        "mr1_selected_knm_m": mr1_selected_knm_m,
        "mr2_selected_knm_m": mr2_selected_knm_m,
        "satisfied": satisfied,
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
            )
        except ValueError as exc:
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
                    "status": "Exceeds strip capacity",
                    "reason": str(exc),
                }
            )
            rows.append(row)
            continue

        d1 = calc["direction_1_selected"] or {}
        d2 = calc["direction_2_selected"] or {}
        satisfied = calc["satisfied"]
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
                "satisfied": satisfied,
                "status": status,
                "reason": None,
            }
        )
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
    if excluded_wall_count > 0:
        payload["excluded_wall_with_slab_section_count"] = excluded_wall_count
    return payload
