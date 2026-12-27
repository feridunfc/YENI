"""Serviceability (SLS) checks for slabs and beams (TS 500 style evidence)."""

from collections import Counter
import math
from typing import Any, Mapping

from ..etabs_geometry import SLAB_PROPERTIES
from ..verification.rule_cards import rule_card_binding

SLAB_SERVICE_SCHEMA = "tbdy.next.slab-serviceability.v1"
BEAM_SERVICE_SCHEMA = "tbdy.next.beam-serviceability.v1"
SLAB_FE_SINGULARITY_HOLD_STATUS = "HOLD_FE_CORNER_SINGULARITY_STRIP_REQUIRED"


def _finite_or_none(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    f = float(value)
    return f if math.isfinite(f) else None


def _inventory(table: Any, key: str) -> dict[str, Any] | None:
    if not isinstance(table, Mapping):
        return None
    if table.get("status") != "CAPTURED":
        return None
    rows = table.get("rows")
    if not isinstance(rows, list):
        return None
    if table.get("row_count") != len(rows):
        return None
    seen: dict[str, Any] = {}
    for r in rows:
        if not isinstance(r, Mapping):
            return None
        ident = r.get(key)
        if not isinstance(ident, str) or not ident:
            return None
        if ident in seen:
            return None
        seen[ident] = r
    return seen


def ts500_crack_width_mm(
    at_mm2: Any, cover_c_mm: Any, sigma_s_mpa: Any
) -> float | None:
    if at_mm2 is None or cover_c_mm is None or sigma_s_mpa is None:
        return None
    if at_mm2 <= 0 or cover_c_mm <= 0 or sigma_s_mpa < 0:
        return None
    return (
        1.3
        * ((float(at_mm2) * float(cover_c_mm)) ** (1.0 / 3.0))
        * float(sigma_s_mpa)
        * 1e-5
    )


_TS500_DEFLECTION_DIVISORS: dict[str, tuple[float, float]] = {
    "roof_no_nonstructural": (180.0, 240.0),
    "floor_no_partition": (360.0, 240.0),
    "floor_with_partition": (480.0, 240.0),
    "strict_480_total_benchmark": (360.0, 480.0),
}

_TS500_CRACK_LIMITS_MM: dict[str, float] = {
    "indoor_normal": 0.40,
    "indoor_humid": 0.30,
    "outdoor_normal": 0.30,
    "outdoor_humid": 0.20,
    "aggressive": 0.10,
}


def ts500_deflection_divisors(partition_condition: str = "floor_no_partition") -> tuple[float, float]:
    """Return (instant_span_divisor, total_span_divisor) per TS 500 Table 13.3."""
    if not isinstance(partition_condition, str) or partition_condition not in _TS500_DEFLECTION_DIVISORS:
        raise ValueError(f"UNKNOWN_PARTITION_CONDITION:{partition_condition}")
    return _TS500_DEFLECTION_DIVISORS[partition_condition]


def ts500_crack_limit_mm(environment_class: str = "indoor_normal") -> float:
    """Return crack-width limit (mm) per TS 500 Table 13.1."""
    if not isinstance(environment_class, str) or environment_class not in _TS500_CRACK_LIMITS_MM:
        raise ValueError(f"UNKNOWN_ENVIRONMENT_CLASS:{environment_class}")
    return _TS500_CRACK_LIMITS_MM[environment_class]


def _finite_number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number")
    out = float(value)
    if not math.isfinite(out):
        raise ValueError(f"{name} must be a finite number")
    return out


def slab_serviceability_check(
    *,
    ln_mm: Any,
    combination_role: str = "SLS",
    delta_ig_mm: Any = None,
    delta_iq_mm: Any = None,
    lambda_delta_ig_mm: Any = None,
    instant_span_divisor: float | None = None,
    total_span_divisor: float | None = None,
    partition_condition: str | None = None,
    environment_class: str | None = None,
    crack_at_mm2: Any = None,
    crack_c_mm: Any = None,
    crack_sigma_s_mpa: Any = None,
    crack_limit_mm: float | None = None,
) -> dict[str, Any]:
    def_inst, def_tot = (
        ts500_deflection_divisors(partition_condition)
        if partition_condition is not None
        else (360.0, 240.0)
    )
    inst_div = def_inst if instant_span_divisor is None else float(instant_span_divisor)
    tot_div = def_tot if total_span_divisor is None else float(total_span_divisor)
    def_crack = (
        ts500_crack_limit_mm(environment_class)
        if environment_class is not None
        else 0.30
    )
    c_limit = def_crack if crack_limit_mm is None else float(crack_limit_mm)
    if not (ln_mm > 0):
        raise ValueError("ln_mm must be positive")
    if not (inst_div > 0):
        raise ValueError("instant_span_divisor must be positive")
    if not (tot_div > 0):
        raise ValueError("total_span_divisor must be positive")
    if not (c_limit > 0):
        raise ValueError("crack_limit_mm must be positive")

    instant_limit_mm = float(ln_mm) / inst_div
    total_limit_mm = float(ln_mm) / tot_div

    if combination_role != "SLS":
        return {
            "combination_role": combination_role,
            "partition_condition": partition_condition,
            "environment_class": environment_class,
            "ln_mm": float(ln_mm),
            "instant_limit_mm": instant_limit_mm,
            "total_limit_mm": total_limit_mm,
            "delta_ig_mm": None,
            "delta_iq_mm": None,
            "lambda_delta_ig_mm": None,
            "delta_total_mm": None,
            "instant_ok": None,
            "total_ok": None,
            "deflection_status": "Unavailable",
            "crack_width_mm": None,
            "crack_limit_mm": c_limit,
            "crack_ok": None,
            "crack_status": "Unavailable",
            "reason": "Serviceability check requires an unfactored SLS combination",
        }

    if (
        delta_ig_mm is not None
        and delta_iq_mm is not None
        and lambda_delta_ig_mm is not None
    ):
        delta_total_mm = (
            float(delta_ig_mm) + float(delta_iq_mm) + float(lambda_delta_ig_mm)
        )
        instant_ok = float(delta_iq_mm) <= instant_limit_mm + 1e-12
        total_ok = delta_total_mm <= total_limit_mm + 1e-12
        deflection_status = (
            "Within limit" if (instant_ok and total_ok) else "Exceeds limit"
        )
    else:
        delta_total_mm = instant_ok = total_ok = None
        deflection_status = "Unavailable"

    crack_width_mm = ts500_crack_width_mm(
        crack_at_mm2, crack_c_mm, crack_sigma_s_mpa
    )
    if crack_width_mm is not None:
        crack_ok = crack_width_mm <= c_limit + 1e-12
        crack_status = "Within limit" if crack_ok else "Exceeds limit"
    else:
        crack_ok = None
        crack_status = "Unavailable"

    return {
        "combination_role": combination_role,
        "partition_condition": partition_condition,
        "environment_class": environment_class,
        "ln_mm": float(ln_mm),
        "instant_limit_mm": instant_limit_mm,
        "total_limit_mm": total_limit_mm,
        "delta_ig_mm": delta_ig_mm,
        "delta_iq_mm": delta_iq_mm,
        "lambda_delta_ig_mm": lambda_delta_ig_mm,
        "delta_total_mm": delta_total_mm,
        "instant_ok": instant_ok,
        "total_ok": total_ok,
        "deflection_status": deflection_status,
        "crack_width_mm": crack_width_mm,
        "crack_limit_mm": c_limit,
        "crack_ok": crack_ok,
        "crack_status": crack_status,
        "reason": None,
    }


def beam_serviceability_check(
    *,
    b_mm: Any,
    h_mm: Any,
    d_mm: Any,
    length_mm: Any,
    as_mm2: Any,
    ec_mpa: float = 32000.0,
    es_mpa: float = 200000.0,
    fck_mpa: float = 30.0,
    fyk_mpa: float = 420.0,
    w_g_n_per_mm: Any = None,
    w_q_n_per_mm: Any = None,
    m_g_mid_nmm: Any = None,
    m_g_end1_nmm: Any = None,
    m_g_end2_nmm: Any = None,
    m_q_mid_nmm: Any = None,
    m_q_end1_nmm: Any = None,
    m_q_end2_nmm: Any = None,
    rho_prime: float = 0.0,
    gamma_t: float = 2.0,
    combination_role: str = "SLS",
    instant_span_divisor: float | None = None,
    total_span_divisor: float | None = None,
    partition_condition: str | None = None,
    environment_class: str | None = None,
    crack_a_mm: Any = None,
    crack_c_mm: Any = None,
    crack_bar_count: Any = None,
    crack_sigma_s_mpa: Any = None,
    use_approx_07_fyd: bool = False,
    crack_limit_mm: float | None = None,
    source_reported_omega_mm: Any = None,
) -> dict[str, Any]:
    def_inst, def_tot = (
        ts500_deflection_divisors(partition_condition)
        if partition_condition is not None
        else (360.0, 240.0)
    )
    inst_div = def_inst if instant_span_divisor is None else float(instant_span_divisor)
    tot_div = def_tot if total_span_divisor is None else float(total_span_divisor)
    def_crack = (
        ts500_crack_limit_mm(environment_class)
        if environment_class is not None
        else 0.40
    )
    c_limit = def_crack if crack_limit_mm is None else float(crack_limit_mm)
    for name, value in (
        ("b_mm", b_mm),
        ("h_mm", h_mm),
        ("d_mm", d_mm),
        ("length_mm", length_mm),
        ("as_mm2", as_mm2),
        ("ec_mpa", ec_mpa),
        ("es_mpa", es_mpa),
        ("fck_mpa", fck_mpa),
        ("fyk_mpa", fyk_mpa),
        ("instant_span_divisor", inst_div),
        ("total_span_divisor", tot_div),
        ("crack_limit_mm", c_limit),
    ):
        if not (value > 0):
            raise ValueError(f"{name} must be positive")

    ln_over_15_mm = float(length_mm) / 15.0
    h_exceeds_ln_over_15 = float(h_mm) > ln_over_15_mm
    source_omega_ratio = (
        (float(source_reported_omega_mm) / c_limit)
        if source_reported_omega_mm is not None
        else None
    )
    instant_limit_mm = float(length_mm) / inst_div
    total_limit_mm = float(length_mm) / tot_div

    if combination_role != "SLS":
        return {
            "combination_role": combination_role,
            "partition_condition": partition_condition,
            "environment_class": environment_class,
            "deflection_method": None,
            "ln_over_15_mm": ln_over_15_mm,
            "h_exceeds_ln_over_15": h_exceeds_ln_over_15,
            "source_omega_ratio": source_omega_ratio,
            "instant_limit_mm": instant_limit_mm,
            "total_limit_mm": total_limit_mm,
            "crack_limit_mm": c_limit,
            "x_cr_mm": None,
            "i_cr_mm4": None,
            "i_c_mm4": None,
            "m_cr_nmm": None,
            "m_max_nmm": None,
            "i_eff_mm4": None,
            "delta_g_mm": None,
            "delta_q_mm": None,
            "lambda_long_term": None,
            "delta_total_mm": None,
            "instant_ok": None,
            "total_ok": None,
            "deflection_status": "Unavailable",
            "crack_at_mm2": None,
            "crack_sigma_s_mpa": None,
            "omega_mm": None,
            "crack_ok": None,
            "crack_status": "Unavailable",
            "reason": "Serviceability check requires an unfactored SLS combination",
        }

    n_e = float(es_mpa) / float(ec_mpa)
    x_cr_mm = (
        -n_e * as_mm2
        + math.sqrt((n_e * as_mm2) ** 2 + 2.0 * b_mm * n_e * as_mm2 * d_mm)
    ) / b_mm
    i_cr_mm4 = b_mm * (x_cr_mm**3) / 3.0 + n_e * as_mm2 * ((d_mm - x_cr_mm) ** 2)
    i_c_mm4 = b_mm * (h_mm**3) / 12.0
    fctd_mpa = 0.35 * math.sqrt(fck_mpa) / 1.5
    m_cr_nmm = 2.5 * fctd_mpa * i_c_mm4 / (0.5 * h_mm)

    signed_inputs = (
        m_g_mid_nmm, m_g_end1_nmm, m_g_end2_nmm,
        m_q_mid_nmm, m_q_end1_nmm, m_q_end2_nmm,
    )
    deflection_method: str | None = None
    if all(v is not None for v in signed_inputs):
        mg_mid = _finite_number(m_g_mid_nmm, "m_g_mid_nmm")
        mg_e1 = _finite_number(m_g_end1_nmm, "m_g_end1_nmm")
        mg_e2 = _finite_number(m_g_end2_nmm, "m_g_end2_nmm")
        mq_mid = _finite_number(m_q_mid_nmm, "m_q_mid_nmm")
        mq_e1 = _finite_number(m_q_end1_nmm, "m_q_end1_nmm")
        mq_e2 = _finite_number(m_q_end2_nmm, "m_q_end2_nmm")
        m_max_nmm = max(abs(mg_mid + mq_mid), abs(mg_e1 + mq_e1), abs(mg_e2 + mq_e2))
        if m_max_nmm <= m_cr_nmm:
            i_eff_mm4 = i_c_mm4
        else:
            ratio3 = (m_cr_nmm / m_max_nmm) ** 3
            i_eff_mm4 = ratio3 * i_c_mm4 + (1.0 - ratio3) * i_cr_mm4
        m_eq_g = max(0.0, mg_mid + 0.1 * (mg_e1 + mg_e2))
        m_eq_q = max(0.0, mq_mid + 0.1 * (mq_e1 + mq_e2))
        delta_g_mm = (5.0 / 48.0) * m_eq_g * (length_mm**2) / (ec_mpa * i_eff_mm4)
        delta_q_mm = (5.0 / 48.0) * m_eq_q * (length_mm**2) / (ec_mpa * i_eff_mm4)
        lambda_long_term = gamma_t / (1.0 + 50.0 * rho_prime)
        delta_total_mm = delta_g_mm + delta_q_mm + lambda_long_term * delta_g_mm
        instant_ok = delta_q_mm <= instant_limit_mm + 1e-12
        total_ok = delta_total_mm <= total_limit_mm + 1e-12
        deflection_status = (
            "Within limit" if (instant_ok and total_ok) else "Exceeds limit"
        )
        deflection_method = "SIGNED_END_MIDSPAN_MOMENT_AREA"
    elif w_g_n_per_mm is not None and w_q_n_per_mm is not None:
        m_max_nmm = (w_g_n_per_mm + w_q_n_per_mm) * (length_mm**2) / 8.0
        if m_max_nmm <= m_cr_nmm:
            i_eff_mm4 = i_c_mm4
        else:
            ratio3 = (m_cr_nmm / m_max_nmm) ** 3
            i_eff_mm4 = ratio3 * i_c_mm4 + (1.0 - ratio3) * i_cr_mm4
        delta_g_mm = 5.0 * w_g_n_per_mm * (length_mm**4) / (
            384.0 * ec_mpa * i_eff_mm4
        )
        delta_q_mm = 5.0 * w_q_n_per_mm * (length_mm**4) / (
            384.0 * ec_mpa * i_eff_mm4
        )
        lambda_long_term = gamma_t / (1.0 + 50.0 * rho_prime)
        delta_total_mm = delta_g_mm + delta_q_mm + lambda_long_term * delta_g_mm
        instant_ok = delta_q_mm <= instant_limit_mm + 1e-12
        total_ok = delta_total_mm <= total_limit_mm + 1e-12
        deflection_status = (
            "Within limit" if (instant_ok and total_ok) else "Exceeds limit"
        )
        deflection_method = "SIMPLY_SUPPORTED_UDL"
    else:
        m_max_nmm = i_eff_mm4 = delta_g_mm = delta_q_mm = None
        lambda_long_term = delta_total_mm = instant_ok = total_ok = None
        deflection_status = "Unavailable"

    fyd_mpa = fyk_mpa / 1.15
    sigma_used = (
        float(crack_sigma_s_mpa)
        if crack_sigma_s_mpa is not None
        else (0.7 * fyd_mpa if use_approx_07_fyd else None)
    )
    if (
        crack_a_mm is not None
        and crack_c_mm is not None
        and crack_bar_count
        and crack_bar_count > 0
        and sigma_used is not None
    ):
        crack_at_mm2 = 2.0 * float(crack_a_mm) * float(b_mm) / int(crack_bar_count)
        omega_mm = ts500_crack_width_mm(crack_at_mm2, crack_c_mm, sigma_used)
        crack_ok = (
            (omega_mm <= c_limit + 1e-12)
            if omega_mm is not None
            else None
        )
        crack_status = (
            "Within limit"
            if crack_ok
            else ("Exceeds limit" if crack_ok is False else "Unavailable")
        )
    else:
        crack_at_mm2 = omega_mm = crack_ok = None
        crack_status = "Unavailable"

    return {
        "combination_role": combination_role,
        "partition_condition": partition_condition,
        "environment_class": environment_class,
        "deflection_method": deflection_method,
        "ln_over_15_mm": ln_over_15_mm,
        "h_exceeds_ln_over_15": h_exceeds_ln_over_15,
        "source_omega_ratio": source_omega_ratio,
        "instant_limit_mm": instant_limit_mm,
        "total_limit_mm": total_limit_mm,
        "crack_limit_mm": c_limit,
        "x_cr_mm": x_cr_mm,
        "i_cr_mm4": i_cr_mm4,
        "i_c_mm4": i_c_mm4,
        "m_cr_nmm": m_cr_nmm,
        "m_max_nmm": m_max_nmm,
        "i_eff_mm4": i_eff_mm4,
        "delta_g_mm": delta_g_mm,
        "delta_q_mm": delta_q_mm,
        "lambda_long_term": lambda_long_term,
        "delta_total_mm": delta_total_mm,
        "instant_ok": instant_ok,
        "total_ok": total_ok,
        "deflection_status": deflection_status,
        "crack_at_mm2": crack_at_mm2,
        "crack_sigma_s_mpa": sigma_used,
        "omega_mm": omega_mm,
        "crack_ok": crack_ok,
        "crack_status": crack_status,
        "reason": None,
    }


_EVALUATED = ("Within limit", "Exceeds limit")


def _pick(row: Mapping[str, Any], *keys: str) -> Any:
    for key in keys:
        value = row.get(key)
        if value is not None and value != "":
            return value
    return None


def _merge_status(deflection_status: str, crack_status: str) -> str:
    if deflection_status in _EVALUATED and crack_status in _EVALUATED:
        if deflection_status == "Within limit" and crack_status == "Within limit":
            return "Within limit"
        return "Exceeds limit"
    if deflection_status in _EVALUATED:
        return deflection_status
    if crack_status in _EVALUATED:
        return crack_status
    return "Unavailable"


def _slab_properties(source: Mapping[str, Any]) -> dict[str, Any] | None:
    """Native slab property definitions keyed by property name."""
    r10 = ((source.get("column_axial") or {}).get("r10_source") or {}).get("table_reads", {})
    return _inventory(r10.get(SLAB_PROPERTIES), "Name")


def _slab_thickness_mm(props: Mapping[str, Any]) -> float | None:
    raw = _pick(props, "Thickness", "thickness", "thickness_mm", "t_mm")
    if raw is None:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if value <= 0:
        return None
    return value * 1000.0


def _slab_assignments(source: Mapping[str, Any]) -> dict[str, Any] | None:
    key = "Area Assignments - Section Properties"
    area = (source.get("vs06_b1_geometry_source") or {}).get("table_reads", {})
    r10 = ((source.get("column_axial") or {}).get("r10_source") or {}).get("table_reads", {})
    return _inventory(area.get(key), "UniqueName") or _inventory(r10.get(key), "UniqueName")


def _wall_object_uids(source: Mapping[str, Any]) -> set[str]:
    """Return UniqueName values belonging to vertical Wall Object Connectivity."""
    uids: set[str] = set()
    area = (source.get("vs06_b1_geometry_source") or {}).get("table_reads", {})
    r10 = ((source.get("column_axial") or {}).get("r10_source") or {}).get("table_reads", {})
    for container in (area, r10):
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


def evaluate_slab_serviceability(
    source: Mapping[str, Any], stages: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    assignments = _slab_assignments(source)
    if assignments is None:
        return {"schema": SLAB_SERVICE_SCHEMA, "expected": None, "evaluated_deflection": 0,
                "evaluated_crack": 0, "evaluated": 0, "counts": {}, "rows": [],
                "missing_input": "Area Assignments - Section Properties table required"}
    properties = _slab_properties(source)
    props = properties or {}
    packets = (source.get("slab_serviceability_inputs") or {}).get("panels") or {}

    wall_uids = _wall_object_uids(source)
    raw_slabs = [r for r in assignments.values() if r.get("PropType") == "Slab"]
    slabs = [r for r in raw_slabs if str(r.get("UniqueName") or "").strip() not in wall_uids]
    excluded_wall_count = len(raw_slabs) - len(slabs)
    frozen: list[tuple[str, str, str, str, float | None]] = []
    for row in slabs:
        section = row.get("SectProp")
        prop = props.get(section) or {}
        if prop.get("PropType") == "Mat":
            continue
        uid = row["UniqueName"]
        frozen.append((str(row.get("Story") or ""), str(row.get("Label") or uid), uid,
                       section, _slab_thickness_mm(prop)))
    frozen.sort(key=lambda item: (item[0], item[1], item[2]))
    complete = properties is not None and all(
        (props.get(r.get("SectProp")) or {}).get("PropType") in {"Slab", "Mat", "Ribbed", "Waffle", "Drop"}
        for r in slabs)

    binding, rule_err = rule_card_binding("TS500_13_3_CRACK_AND_SLS")
    rows: list[dict[str, Any]] = []
    for story, label, uid, section, assigned_mm in frozen:
        packet = packets.get(uid)
        base = {
            "story": story,
            "label": label,
            "uid": uid,
            "section": section,
            "assigned_mm": assigned_mm,
            "combination_id": None,
            "ln_mm": None,
            "delta_iq_mm": None,
            "instant_limit_mm": None,
            "delta_total_mm": None,
            "total_limit_mm": None,
            "crack_width_mm": None,
            "crack_limit_mm": None,
            "deflection_status": "Missing input",
            "crack_status": "Missing input",
            "status": "Missing input",
            "reason": (
                "SLS service combination displacements, sustained-load factor "
                "and cover/stress evidence required"
            ),
        }
        if not isinstance(packet, Mapping):
            rows.append(base)
            continue

        if rule_err is not None:
            base["reason"] = rule_err
            base["rule_card_id"] = None
            base["normative_status"] = "UNRESOLVED"
            rows.append(base)
            continue

        base["combination_id"] = packet.get("combination_id")
        ln_mm = packet.get("ln_mm")
        try:
            result = slab_serviceability_check(
                ln_mm=ln_mm,
                combination_role=packet.get("combination_role", "SLS"),
                delta_ig_mm=packet.get("delta_ig_mm"),
                delta_iq_mm=packet.get("delta_iq_mm"),
                lambda_delta_ig_mm=packet.get("lambda_delta_ig_mm"),
                instant_span_divisor=packet.get("instant_span_divisor"),
                total_span_divisor=packet.get("total_span_divisor"),
                partition_condition=packet.get("partition_condition"),
                environment_class=packet.get("environment_class"),
                crack_at_mm2=packet.get("crack_at_mm2"),
                crack_c_mm=packet.get("crack_c_mm"),
                crack_sigma_s_mpa=packet.get("crack_sigma_s_mpa"),
                crack_limit_mm=packet.get("crack_limit_mm"),
            )
        except (TypeError, ValueError, ZeroDivisionError):
            rows.append(base)
            continue

        base.update(
            {
                "ln_mm": result["ln_mm"],
                "delta_iq_mm": result["delta_iq_mm"],
                "instant_limit_mm": result["instant_limit_mm"],
                "delta_total_mm": result["delta_total_mm"],
                "total_limit_mm": result["total_limit_mm"],
                "crack_width_mm": result["crack_width_mm"],
                "crack_limit_mm": result["crack_limit_mm"],
                "deflection_status": result["deflection_status"],
                "crack_status": result["crack_status"],
                "status": _merge_status(
                    result["deflection_status"], result["crack_status"]
                ),
                "reason": result["reason"],
                "rule_card_id": binding["rule_card_id"],
                "normative_status": binding["normative_status"],
                "clause_excerpt_ref": binding["clause_excerpt_ref"],
            }
        )
        for diag_key in (
            "shell_node_count",
            "m_ser_p95_knm_m",
            "m_ser_peak_to_p95_ratio",
            "fe_singularity_suspected",
            "ts500_min_rho_violated",
        ):
            if diag_key in packet:
                base[diag_key] = packet[diag_key]
        if packet.get("ts500_min_rho_violated") is True:
            if base["status"] == "Within limit":
                base["status"] = "Exceeds limit"
            existing_reason = base.get("reason")
            if existing_reason:
                base["reason"] = f"{existing_reason}; TS500_MIN_RHO_VIOLATED"
            else:
                base["reason"] = "TS500_MIN_RHO_VIOLATED"

        sigma_s = _finite_or_none(packet.get("crack_sigma_s_mpa"))
        fyk_ref = _finite_or_none(packet.get("fyk_mpa")) or 500.0
        peak_sing = packet.get("fe_singularity_suspected") is True
        stress_sing = bool(
            packet.get("unrealistic_sls_steel_stress") is True
            or (sigma_s is not None and sigma_s > fyk_ref)
        )
        has_sls_exc = (
            base["deflection_status"] == "Exceeds limit"
            or base["crack_status"] == "Exceeds limit"
        )
        if (peak_sing or stress_sing) and has_sls_exc:
            base["raw_deflection_status"] = base["deflection_status"]
            base["raw_crack_status"] = base["crack_status"]
            base["fe_singularity_held"] = True
            if base["deflection_status"] == "Exceeds limit":
                base["deflection_status"] = SLAB_FE_SINGULARITY_HOLD_STATUS
            if base["crack_status"] == "Exceeds limit":
                base["crack_status"] = SLAB_FE_SINGULARITY_HOLD_STATUS
            base["status"] = SLAB_FE_SINGULARITY_HOLD_STATUS
            sing_reasons: list[str] = []
            if peak_sing:
                sing_reasons.append("FE_CORNER_SINGULARITY_PEAK_OVER_P95_DESIGN_STRIP_REQUIRED")
            if stress_sing:
                sing_reasons.append("UNPHYSICAL_SLS_ELASTIC_STEEL_STRESS_EXCEEDS_FYK_DESIGN_STRIP_REQUIRED")
            if packet.get("ts500_min_rho_violated") is True:
                sing_reasons.append("TS500_MIN_RHO_VIOLATED")
            base["reason"] = "; ".join(sing_reasons)
        rows.append(base)

    expected = len(rows) if complete else None
    evaluated_deflection = sum(r["deflection_status"] in _EVALUATED for r in rows)
    evaluated_crack = sum(r["crack_status"] in _EVALUATED for r in rows)
    evaluated = sum(r["status"] in _EVALUATED for r in rows)
    payload: dict[str, Any] = {
        "schema": SLAB_SERVICE_SCHEMA,
        "expected": expected,
        "evaluated_deflection": evaluated_deflection,
        "evaluated_crack": evaluated_crack,
        "evaluated": evaluated,
        "counts": dict(Counter(r["status"] for r in rows)),
        "rows": rows,
        "rule_card": binding,
    }
    if excluded_wall_count > 0:
        payload["excluded_wall_with_slab_section_count"] = excluded_wall_count
    if any("fe_singularity_suspected" in r for r in rows):
        payload["fe_singularity_suspected_count"] = sum(
            1 for r in rows if r.get("fe_singularity_suspected") is True
        )
    fe_sing_held_count = sum(1 for r in rows if r.get("fe_singularity_held") is True)
    if fe_sing_held_count > 0 or any("fe_singularity_suspected" in r for r in rows):
        payload["fe_singularity_held_count"] = fe_sing_held_count
    if any("ts500_min_rho_violated" in r for r in rows):
        payload["ts500_min_rho_violated_count"] = sum(
            1 for r in rows if r.get("ts500_min_rho_violated") is True
        )
    if rule_err is not None:
        payload["rule_card_error"] = rule_err
    return payload


def _beam_geometry(
    uid: str,
    conn: Mapping[str, Any],
    r10: Mapping[str, Any],
    frame_assignments: Mapping[str, Any] | None,
    rectangular: Mapping[str, Any] | None,
) -> dict[str, Any]:
    geom: dict[str, Any] = {
        "section_name": None,
        "width_mm": None,
        "height_mm": None,
        "clear_span_mm": None,
        "d_mm": None,
    }
    beam = r10.get(uid)
    if isinstance(beam, Mapping):
        geom["section_name"] = _pick(beam, "section_name", "section")
        geom["width_mm"] = _pick(beam, "width_mm", "b_mm")
        geom["height_mm"] = _pick(beam, "height_mm", "h_mm")
        length = _pick(beam, "length_mm")
        offsets = beam.get("end_offsets_mm")
        if length is not None and isinstance(offsets, Mapping):
            try:
                geom["clear_span_mm"] = (
                    float(length)
                    - float(offsets.get("I") or 0.0)
                    - float(offsets.get("J") or 0.0)
                )
            except (TypeError, ValueError):
                geom["clear_span_mm"] = None
        stirrups = beam.get("engineer_stirrups")
        if isinstance(stirrups, Mapping):
            geom["d_mm"] = stirrups.get("effective_depth_mm")
    if geom["section_name"] is None or geom["width_mm"] is None or geom["height_mm"] is None:
        assignment = (frame_assignments or {}).get(uid)
        section = None
        if isinstance(assignment, Mapping):
            section = _pick(assignment, "AnalysisSect", "Section", "Property", "SectionProp")
        if geom["section_name"] is None:
            geom["section_name"] = section
        props = (rectangular or {}).get(section) if isinstance(section, str) else None
        if isinstance(props, Mapping):
            try:
                if geom["width_mm"] is None and props.get("t2") is not None:
                    geom["width_mm"] = float(props["t2"]) * 1000.0
                if geom["height_mm"] is None and props.get("t3") is not None:
                    geom["height_mm"] = float(props["t3"]) * 1000.0
            except (TypeError, ValueError):
                pass
    if geom["clear_span_mm"] is None:
        length = _pick(conn, "Length", "length_mm", "ClearSpan", "clear_span_mm")
        if length is not None:
            try:
                value = float(length)
                geom["clear_span_mm"] = value * 1000.0 if value <= 100.0 else value
            except (TypeError, ValueError):
                pass
    return geom


def evaluate_beam_serviceability(
    source: Mapping[str, Any], stages: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    tables = (source.get("geometry_capture") or {}).get("tables", {})
    connectivity = _inventory(tables.get("BEAM_CONNECTIVITY"), "UniqueName")
    if connectivity is None:
        return {
            "schema": BEAM_SERVICE_SCHEMA,
            "expected": None,
            "evaluated_deflection": 0,
            "evaluated_crack": 0,
            "evaluated": 0,
            "counts": {},
            "rows": [],
        }

    r10 = {
        b["member_id"]: b
        for b in ((stages or {}).get("beam_r10") or {}).get("beams", ())
        if isinstance(b, Mapping) and b.get("member_id")
    }
    frame_assignments = _inventory(tables.get("FRAME_ASSIGNMENTS"), "UniqueName")
    rectangular = _inventory(tables.get("RECTANGULAR_SECTIONS"), "Name")
    vs06_tables = (source.get("vs06_b1_geometry_source") or {}).get("table_reads") or {}
    section_shapes = _inventory(vs06_tables.get("Frame Assignments - Section Properties"), "UniqueName") or {}
    packets = (source.get("beam_serviceability_inputs") or {}).get("beams") or {}

    frozen: list[tuple[str, str, str]] = []
    for uid, conn in connectivity.items():
        story = _pick(conn, "Story", "story") or ""
        label = _pick(conn, "BeamBay", "Label", "label") or uid
        frozen.append((str(story), str(label), uid))
    frozen.sort(key=lambda item: (item[0], item[1], item[2]))

    binding, rule_err = rule_card_binding("TS500_13_3_CRACK_AND_SLS")
    rows: list[dict[str, Any]] = []
    for story, label, uid in frozen:
        conn = connectivity[uid]
        geom = _beam_geometry(uid, conn, r10, frame_assignments, rectangular)
        packet = packets.get(uid) if isinstance(packets.get(uid), Mapping) else None
        base = {
            "story": story,
            "label": label,
            "uid": uid,
            "section_name": geom["section_name"],
            "width_mm": geom["width_mm"],
            "height_mm": geom["height_mm"],
            "clear_span_mm": geom["clear_span_mm"],
            "ln_over_15_mm": (float(geom["clear_span_mm"]) / 15.0
                              if geom["clear_span_mm"] else None),
            "combination_id": None,
            "i_eff_mm4": None,
            "delta_q_mm": None,
            "instant_limit_mm": None,
            "delta_total_mm": None,
            "total_limit_mm": None,
            "omega_mm": None,
            "crack_limit_mm": None,
            "deflection_status": "Missing input",
            "crack_status": "Missing input",
            "status": "Missing input",
            "reason": (
                "Unfactored SLS service combination moments/loads, sustained-load "
                "duration and cover/stress evidence required"
            ),
        }
        if packet is None:
            shape_row = section_shapes.get(uid) or {}
            shape_text = str(shape_row.get("Shape") or "")
            if "steel" in shape_text.lower():
                sect_prop = shape_row.get("SectProp") or base["section_name"] or ""
                base["section_name"] = base["section_name"] or sect_prop or None
                base["deflection_status"] = "Outside scope"
                base["crack_status"] = "Outside scope"
                base["status"] = "Outside scope"
                base["reason"] = f"Non-RC steel section ({sect_prop} / {shape_text}) outside TS 500 RC beam SLS scope"
            rows.append(base)
            continue

        if rule_err is not None:
            base["reason"] = rule_err
            base["rule_card_id"] = None
            base["normative_status"] = "UNRESOLVED"
            rows.append(base)
            continue

        base["combination_id"] = packet.get("combination_id")
        clear_span = packet.get("clear_span_mm", geom["clear_span_mm"])
        d_mm = packet.get("d_mm", geom["d_mm"])
        base["clear_span_mm"] = clear_span
        try:
            result = beam_serviceability_check(
                b_mm=packet.get("b_mm", geom["width_mm"]),
                h_mm=packet.get("h_mm", geom["height_mm"]),
                d_mm=d_mm,
                length_mm=clear_span,
                as_mm2=packet.get("as_mm2"),
                ec_mpa=packet.get("ec_mpa", 32000.0),
                es_mpa=packet.get("es_mpa", 200000.0),
                fck_mpa=packet.get("fck_mpa", 30.0),
                fyk_mpa=packet.get("fyk_mpa", 420.0),
                w_g_n_per_mm=packet.get("w_g_n_per_mm"),
                w_q_n_per_mm=packet.get("w_q_n_per_mm"),
                m_g_mid_nmm=packet.get("m_g_mid_nmm"),
                m_g_end1_nmm=packet.get("m_g_end1_nmm"),
                m_g_end2_nmm=packet.get("m_g_end2_nmm"),
                m_q_mid_nmm=packet.get("m_q_mid_nmm"),
                m_q_end1_nmm=packet.get("m_q_end1_nmm"),
                m_q_end2_nmm=packet.get("m_q_end2_nmm"),
                rho_prime=packet.get("rho_prime", 0.0),
                gamma_t=packet.get("gamma_t", 2.0),
                combination_role=packet.get("combination_role", "SLS"),
                instant_span_divisor=packet.get("instant_span_divisor"),
                total_span_divisor=packet.get("total_span_divisor"),
                partition_condition=packet.get("partition_condition"),
                environment_class=packet.get("environment_class"),
                crack_a_mm=packet.get("crack_a_mm"),
                crack_c_mm=packet.get("crack_c_mm"),
                crack_bar_count=packet.get("crack_bar_count"),
                crack_sigma_s_mpa=packet.get("crack_sigma_s_mpa"),
                use_approx_07_fyd=packet.get("use_approx_07_fyd", False),
                crack_limit_mm=packet.get("crack_limit_mm"),
                source_reported_omega_mm=packet.get("source_reported_omega_mm"),
            )
        except (TypeError, ValueError, ZeroDivisionError):
            rows.append(base)
            continue

        base.update(
            {
                "ln_over_15_mm": result["ln_over_15_mm"],
                "deflection_method": result["deflection_method"],
                "i_eff_mm4": result["i_eff_mm4"],
                "delta_q_mm": result["delta_q_mm"],
                "instant_limit_mm": result["instant_limit_mm"],
                "delta_total_mm": result["delta_total_mm"],
                "total_limit_mm": result["total_limit_mm"],
                "omega_mm": result["omega_mm"],
                "crack_limit_mm": result["crack_limit_mm"],
                "deflection_status": result["deflection_status"],
                "crack_status": result["crack_status"],
                "status": _merge_status(
                    result["deflection_status"], result["crack_status"]
                ),
                "reason": result["reason"],
                "rule_card_id": binding["rule_card_id"],
                "normative_status": binding["normative_status"],
                "clause_excerpt_ref": binding["clause_excerpt_ref"],
            }
        )
        rows.append(base)

    payload = {
        "schema": BEAM_SERVICE_SCHEMA,
        "expected": len(rows),
        "evaluated_deflection": sum(
            r["deflection_status"] in _EVALUATED for r in rows
        ),
        "evaluated_crack": sum(r["crack_status"] in _EVALUATED for r in rows),
        "evaluated": sum(r["status"] in _EVALUATED for r in rows),
        "counts": dict(Counter(r["status"] for r in rows)),
        "rows": rows,
        "rule_card": binding,
    }
    if rule_err is not None:
        payload["rule_card_error"] = rule_err
    return payload
