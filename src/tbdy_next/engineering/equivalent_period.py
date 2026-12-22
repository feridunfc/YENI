"""Directional modal, empirical and as-configured equivalent-static periods (TBDY 4.7.3)."""
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from shlex import split

from ..canonical import digest
from ..drift_site import dominant_mode
from .analysis_archive import _archive_bytes

PERIOD_CAP_SCHEMA = "tbdy.next.period-cap-4-7-3.v1"
CT_BY_SYSTEM = {
    "RC_FRAME_AND_WALL": Decimal("0.07"),
    "RC_FRAME_ONLY": Decimal("0.10"),
    "STEEL_FRAME": Decimal("0.08"),
    "BRACED_STEEL_FRAME": Decimal("0.08"),
    "OTHER_WALL_SYSTEM": Decimal("0.05"),
}
_VALID_HN_ORIGINS = frozenset(("PROJECT_INPUT", "DERIVED_FROM_STORIES", "ETABS_PROJECT"))


def evaluate_period_cap_tbdy_4_7_3(
    *,
    hn_m: object,
    structural_system: str,
    t_x_s: object,
    t_y_s: object,
    hn_origin: str = "PROJECT_INPUT",
) -> dict:
    """Evaluate TBDY 2018 §4.7.3.4 / Eq. 4.28 period cap (1.4 * TpA) fail-closed."""
    reasons: list[str] = []
    if hn_origin not in _VALID_HN_ORIGINS:
        reasons.append("HN_ORIGIN_UNVERIFIED")
    hn = _positive(hn_m) if not isinstance(hn_m, bool) else None
    if hn is None:
        reasons.append("HN_INVALID_OR_NONPOSITIVE")
    ct = CT_BY_SYSTEM.get(structural_system)
    if ct is None:
        reasons.append(f"STRUCTURAL_SYSTEM_UNKNOWN:{structural_system}")
    tx = _positive(t_x_s) if not isinstance(t_x_s, bool) else None
    ty = _positive(t_y_s) if not isinstance(t_y_s, bool) else None
    if tx is None:
        reasons.append("TX_INVALID_OR_NONPOSITIVE")
    if ty is None:
        reasons.append("TY_INVALID_OR_NONPOSITIVE")

    if reasons:
        out: dict = {
            "schema": PERIOD_CAP_SCHEMA,
            "code_ref": "TBDY 2018 §4.7.3.4 / Eq. 4.28",
            "status": "HOLD",
            "reasons": reasons,
            "hn_m": str(hn) if hn is not None else None,
            "hn_origin": hn_origin,
            "structural_system": structural_system,
            "ct": str(ct) if ct is not None else None,
            "tpa_s": None,
            "cap_1_4_tpa_s": None,
            "axes": {},
            "formal_compliance": "NOT_PROVEN",
            "engineering_release": "NOT_READY",
        }
        out["result_sha256"] = digest(out)
        return out

    tpa, cap = period_limit(hn, ct)
    axes = {}
    for axis, t_val in (("X", tx), ("Y", ty)):
        governing = min(t_val, cap)
        axes[axis] = {
            "t_modal_s": str(t_val),
            "t_governing_s": str(governing),
            "exceeds_cap": t_val > cap,
            "ratio_to_cap": str(t_val / cap),
        }
    out = {
        "schema": PERIOD_CAP_SCHEMA,
        "code_ref": "TBDY 2018 §4.7.3.4 / Eq. 4.28",
        "status": "EVALUATED",
        "reasons": [],
        "hn_m": str(hn),
        "hn_origin": hn_origin,
        "structural_system": structural_system,
        "ct": str(ct),
        "tpa_s": str(tpa),
        "cap_1_4_tpa_s": str(cap),
        "axes": axes,
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }
    out["result_sha256"] = digest(out)
    return out


def _positive(value):
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() and number > 0 else None


def period_limit(height, ct):
    empirical = ct * height ** Decimal("0.75")
    return empirical, Decimal("1.4") * empirical


def static_pattern_definitions(deck, cases):
    patterns = defaultdict(list)
    loads = defaultdict(list)
    for line in deck.splitlines():
        tag = line.split(None, 1)[:1]
        if tag not in (["SEISMIC"], ["LOADCASE"]):
            continue
        tokens = split(line)
        if len(tokens) < 3:
            continue
        record, name, kind = tokens[:3]
        if record == "SEISMIC" and kind == "TSC-2018":
            keys, values = tokens[3::2], tokens[4::2]
            if len(keys) == len(values) and len(set(keys)) == len(keys):
                patterns[name].append(dict(zip(keys, values)))
        elif record == "LOADCASE" and name in cases and kind != "TYPE":
            loads[name].append(tokens[2:])

    return patterns, loads


def _period_patterns(deck, cases):
    patterns, loads = static_pattern_definitions(deck, cases)
    result = defaultdict(list)
    for case in sorted(cases):
        terms = loads[case]
        for term in terms:
            if len(term) < 2 or term[0] != "LOADPAT":
                continue
            pattern = term[1]
            for settings in patterns[pattern]:
                axis = settings.get("DIR")
                method = settings.get("PERIODTYPE")
                single = len(terms) == len(patterns[pattern]) == 1
                valid = single and len(term) == 4 and term[2] == "SF" and _positive(term[3]) is not None
                used = _positive(settings.get("USERT")) if valid and method == "USER" else None
                result[axis].append((case, pattern, method, used))
    return result


def equivalent_periods(source, profile, reconciliation):
    """Read only settings linked to static cases in the reconciled solved export."""
    archive = source.get("analysis_archive") or {}
    order = reconciliation.get("archived_analysis_order") or {}
    basis = reconciliation.get("calculation_basis") or {}
    if not (archive and order and basis):
        return None
    deck = _archive_bytes(archive.get("model_export_base64"), 2_000_000)
    if (sha256(deck).hexdigest() != order.get("model_export_sha256")
            or archive["observed_edb_sha256"] != order.get("observed_edb_sha256")
            or archive["source_data_sha256"] != basis.get("source_data_sha256")):
        return None
    cases = {name for name, role in basis["case_roles"].items() if role == "STATIC_SEISMIC"
             and name in order["solved_case_guids"] and name in order["configured_static_initial_conditions"]}
    settings = _period_patterns(deck.decode("latin-1"), cases)
    system = basis["model_profile"]["structural_system"]
    # Never apply the mixed-system coefficient to an unknown or all-wall system (Eq. 4.28).
    ct = {"RC_FRAME_AND_WALL": Decimal("0.07"), "RC_FRAME_ONLY": Decimal("0.1"),
          "STEEL_FRAME": Decimal("0.08"), "BRACED_STEEL_FRAME": Decimal("0.08")}.get(system)
    hn = profile["fields"]["HN"]
    height = _positive(hn["value"]) if hn["origin"] in {"DERIVED", "PROJECT_INPUT", "ETABS_PROJECT"} else None
    empirical, cap = period_limit(height, ct) if height and ct else (None, None)
    rows = []
    first_modes = {}
    for axis in ("X", "Y"):
        assigned = [a for a in profile["assignments"] if a["axis"] == axis and a["horizontal_tsc"]]
        parents = {order["spectrum_modal_parents"].get(a["case"]) for a in assigned}
        parent = next(iter(parents)) if len(parents) == 1 else None
        mode = modal = None
        issue = None
        count = order["modal_mode_counts"].get(parent)
        modes = [row for row in source["table"]["rows"] if row.get("Case") == parent]
        if not parent:
            issue = "No unique assigned modal case"
        elif (not isinstance(count, int) or count <= 0 or len(modes) != count or
              {str(row.get("Mode")) for row in modes} != {str(n) for n in range(1, count + 1)}):
            issue = "Modal participation does not cover the solved modes"
        else:
            first = next(row for row in modes if str(row["Mode"]) == "1")
            first_period = _positive(first.get("Period"))
            if first_period:
                first_modes[parent] = str(first_period)
            try:
                mode, modal, _ = dominant_mode(modes, parent, axis)
            except ValueError as exc:
                issue = str(exc)
        links = settings[axis]
        case, pattern, method, used = links[0] if len(links) == 1 else (None, None, None, None)
        comparison = min(modal, cap) if modal and cap else None
        position = None
        if used and cap:
            position = "Above cap" if used > cap else ("At cap" if used == cap else "Below cap")
        rows.append({"direction": axis, "modal_case": parent, "mode": mode, "modal_issue": issue,
                     "modal_s": str(modal) if modal else None,
                     "comparison_s": str(comparison) if comparison else None,
                     "static_case": case, "pattern": pattern, "period_type": method,
                     "used_s": str(used) if used else None, "cap_position": position})
    return {"height_m": str(height) if height else None, "system": system,
            "ct": str(ct) if ct else None, "empirical_s": str(empirical) if empirical else None,
            "cap_s": str(cap) if cap else None, "model_export_sha256": order["model_export_sha256"],
            "observed_edb_sha256": order["observed_edb_sha256"], "first_modes_s": first_modes, "rows": rows}
