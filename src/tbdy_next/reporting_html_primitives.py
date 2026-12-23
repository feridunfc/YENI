"""Pure stateless HTML formatting primitives shared by reporting modules."""
from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from html import escape
import json
import re
from typing import Any

_DECIMAL_TEXT = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
_DIMENSION_FIELDS = re.compile(r"(?:^|_)(?:knm?|nmm\d*|mpa|mm\d*|cm\d*|m[234]|ton)(?:_|$)", re.I)
_ETABS_MASS_FIELDS = frozenset(("UX", "UY", "UZ", "RX", "RY", "RZ",
                                "SumUX", "SumUY", "SumUZ", "SumRX", "SumRY", "SumRZ"))
_ETABS_OTHER_NUMERIC = frozenset(("Period", "Frequency", "CircFreq", "Eigenvalue",
                                  "FX", "FY", "FZ", "MX", "MY", "MZ", "Drift", "K_proxy"))


def _val(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, (dict, list, tuple)):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return escape(str(value), quote=True)


def _number_html(value: Any, places: int) -> str:
    raw = str(value)
    if type(value) not in (float, int, Decimal, str) or not _DECIMAL_TEXT.fullmatch(raw):
        return _val(value)
    number = Decimal(raw)
    if number.is_zero():
        shown = "0"
    elif number.adjusted() > 14 or number.adjusted() < -places:
        mantissa, power = format(number, ".2E").split("E")
        shown = f"{mantissa.rstrip('0').rstrip('.')}e{power}"
    else:
        shown = format(number, f".{places}f").rstrip("0").rstrip(".")
    if shown == raw:
        return _val(value)
    return f'<span title="{_val(value)}">{escape(shown)}</span>'


def _cell_html(key: str, value: Any) -> str:
    if key == "vertical_equilibrium_residual_kn":
        return _number_html(value, 8)
    if key == "members_by_story" and isinstance(value, list):
        return "<br>".join(f"{_val(row['story'])} · {_val(row['member_ids_text'])}" for row in value)
    if (key.startswith(("theta_", "normalized_", "adjacent_normalized_", "relative_error_"))
            or key in ("Drift", "drift_raw", "etabs_story_drift_ratio", "average_drift_m",
                       "adjacent_average_drift_m", "etabs_avg_drift_m_candidate",
                       "etabs_reconciliation_residual_mm", "maximum_absolute_difference",
                       "lambda_effective_ratio")):
        return _number_html(value, 6)
    if (_DIMENSION_FIELDS.search(key)
            or key in ("FX", "FY", "FZ", "MX", "MY", "MZ", "K_proxy")):
        return _number_html(value, 2)
    if (type(value) in (float, Decimal) or key in _ETABS_MASS_FIELDS
            or key in _ETABS_OTHER_NUMERIC or key.endswith(("_m", "_s"))
            or key.startswith(("eta_", "beta_", "candidate_", "coefficient_"))
            or "ratio" in key
            or key in ("value", "limit", "factor", "common_factor", "threshold", "b2", "b3",
                       "fc", "fy", "length", "j_offset", "face_span",
                       "circular_frequency_rad_sec", "eigenvalue_rad2_sec2",
                       "expected_circular_frequency_rad_sec", "expected_eigenvalue_rad2_sec2",
                       "expected_frequency_cyc_sec", "observed_reciprocal_product")):
        return _number_html(value, 4)
    return _val(value)


def _table(columns: tuple[tuple[str, str], ...], rows: list[Mapping[str, Any]], cls: str = "") -> str:
    header = "".join(f"<th>{escape(title)}</th>" for _, title in columns)
    body = "".join(
        "<tr>" + "".join(f"<td>{_cell_html(key, item.get(key))}</td>" for key, _ in columns) + "</tr>"
        for item in rows
    )
    return f'<table class="{cls}"><thead><tr>{header}</tr></thead><tbody>{body}</tbody></table>'
