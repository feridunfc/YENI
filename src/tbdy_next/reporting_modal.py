"""Pure read-only extraction of dominant modal periods from captured ETABS tables.

Extracted from ``reporting.py`` as a cohesive leaf helper with zero side effects,
zero recalculation, and fail-closed validation.
"""
from __future__ import annotations

from collections.abc import Mapping
from math import isfinite
from typing import Any


def dominant_modal_periods(
    source: Mapping[str, Any],
    modal_result: Mapping[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Derive dominant X/Y modal periods from captured period + participation tables (fail-closed)."""
    if not isinstance(source, Mapping):
        return None
    period_table = ((source.get("analysis_sources") or {}).get("tables") or {}).get("Modal Periods And Frequencies")
    if not isinstance(period_table, Mapping) or period_table.get("status") != "CAPTURED":
        return None
    p_rows = period_table.get("rows")
    if not isinstance(p_rows, list) or not p_rows:
        return None

    m_table = source.get("table")
    m_rows = m_table.get("rows") if isinstance(m_table, Mapping) else None
    if not isinstance(m_rows, list) or not m_rows:
        m_rows = (modal_result or {}).get("rows") if isinstance(modal_result, Mapping) else None
    if not isinstance(m_rows, list) or not m_rows:
        return None

    active_case = None
    if isinstance(modal_result, Mapping):
        direct_case = modal_result.get("case")
        if isinstance(direct_case, str) and direct_case.strip():
            active_case = direct_case.strip()
        elif isinstance(modal_result.get("payload"), Mapping):
            payload_case = modal_result["payload"].get("case")
            if isinstance(payload_case, str) and payload_case.strip():
                active_case = payload_case.strip()
    if active_case is None:
        for key in ("case", "modal_case"):
            src_case = source.get(key)
            if isinstance(src_case, str) and src_case.strip():
                active_case = src_case.strip()
                break

    periods: dict[tuple[str, int], float] = {}
    for row in p_rows:
        if not isinstance(row, Mapping):
            continue
        case = row.get("Case")
        if not isinstance(case, str) or not case.strip():
            continue
        case = case.strip()
        if active_case is not None and case != active_case:
            continue
        try:
            mode = int(str(row.get("Mode", "")).strip())
            period = float(str(row.get("Period", "")).strip())
        except (TypeError, ValueError):
            return None
        if mode <= 0 or not isfinite(period) or period <= 0.0:
            return None
        periods[(case, mode)] = period

    if not periods:
        return None

    best_x: dict[str, Any] | None = None
    best_y: dict[str, Any] | None = None
    for row in m_rows:
        if not isinstance(row, Mapping):
            continue
        case = row.get("Case")
        if not isinstance(case, str) or not case.strip():
            case = active_case
        if not isinstance(case, str) or not case.strip():
            continue
        case = case.strip()
        if active_case is not None and case != active_case:
            continue
        try:
            mode = int(str(row.get("Mode", "")).strip())
            ux = float(str(row.get("UX", "")).strip())
            uy = float(str(row.get("UY", "")).strip())
        except (TypeError, ValueError):
            continue
        period = periods.get((case, mode))
        if period is None or not isfinite(ux) or not isfinite(uy):
            continue
        if best_x is None or ux > best_x["ux_ratio"]:
            best_x = {"case": case, "mode": mode, "period_s": period, "ux_ratio": ux}
        if best_y is None or uy > best_y["uy_ratio"]:
            best_y = {"case": case, "mode": mode, "period_s": period, "uy_ratio": uy}

    if best_x is None and best_y is None:
        return None
    out: dict[str, Any] = {"basis": "MAX_MODAL_PARTICIPATION_UX_UY"}
    if best_x is not None:
        out["x"] = best_x
    if best_y is not None:
        out["y"] = best_y
    return out


# Backward-compatible private alias used by reporting.py and existing tests.
_dominant_modal_periods = dominant_modal_periods


def tsc_spectrum_parameters(source: Mapping[str, Any]) -> dict[str, float] | None:
    """Extract unique horizontal R and I values from captured TSC-2018 spectrum rows (pure read-only)."""
    table = ((source.get("vs04_basis_probe") or {}).get("table_reads") or {}).get(
        "Functions - Response Spectrum - TSC-2018"
    )
    if not isinstance(table, Mapping) or table.get("status") != "CAPTURED":
        return None
    rows = table.get("rows")
    if not isinstance(rows, list):
        return None
    out: dict[str, float] = {}
    for key in ("R", "I"):
        vals: set[float] = set()
        for row in rows:
            if not isinstance(row, Mapping):
                continue
            direction = row.get("Direction")
            if direction not in ("Horizontal", None, "", "None"):
                continue
            raw = row.get(key)
            if raw in (None, "", "None"):
                continue
            try:
                num = float(str(raw).strip())
            except (TypeError, ValueError):
                continue
            if isfinite(num) and num > 0.0:
                vals.add(num)
        if len(vals) == 1:
            out[key] = next(iter(vals))
    return out or None


_tsc_spectrum_parameters = tsc_spectrum_parameters
