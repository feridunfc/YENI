"""Recover individual directional pier bending amplitudes at native centroids."""
from itertools import combinations
from math import isclose, isfinite

from .mixed_demands import linear_coefficients, native_graph
from .pier_seismic_shear import envelope


def directional_model(source, scope):
    """Read the two horizontal spectra and their coefficients from the model itself."""
    _, cases, graph = native_graph(source)
    table = source["vs04_basis_probe"]["table_reads"]["Load Case Definitions - Response Spectrum"]
    if table.get("status") != "CAPTURED" or table.get("row_count") != len(table["rows"]):
        raise ValueError("SPECTRUM_DEFINITIONS_REQUIRED")
    cases_used = {}
    names = set(scope["native_seismic"])
    names.update(c["combination"] for c in scope["controls"].values() if c.get("combination"))
    equations = {}
    for name in sorted(names):
        terms = linear_coefficients(name, graph, cases)
        if any(cases[k]["type"] not in ("Linear Static", "Response Spectrum") for k in terms):
            raise ValueError("LINEAR_STATIC_AND_SPECTRUM_TERMS_REQUIRED")
        pair = {"X": 0., "Y": 0.}
        for key, factor in terms.items():
            if cases[key]["type"] != "Response Spectrum":
                continue
            rows = [r for r in table["rows"] if r["Name"] == key]
            if len(rows) != 1 or rows[0]["CoordSys"] != "Global" or float(rows[0]["Angle"]) % 360 != 0:
                raise ValueError("SINGLE_GLOBAL_HORIZONTAL_SPECTRUM_REQUIRED")
            r = rows[0]
            direction = {"U1": "X", "U2": "Y"}.get(r.get("LoadName"))
            if not direction or r.get("GUID") != cases[key]["guid"] or cases_used.setdefault(direction, key) != key:
                raise ValueError("UNIQUE_DIRECTIONAL_SPECTRUM_REQUIRED")
            pair[direction] = abs(float(factor))
        equations[name] = pair["X"], pair["Y"]
    if set(cases_used) != {"X", "Y"}:
        raise ValueError("TWO_DIRECTIONAL_SPECTRA_REQUIRED")
    return cases_used, equations


def recover_amplitudes(equations, radii):
    """Invert two independent linear-add radii and validate every other combination.

    A symmetric scalar spectrum contributes |factor| times its magnitude on each
    side of the static centre. An interval error is carried through the inversion.
    """
    allowance = .0001  # kN·m, covers ETABS four-decimal display rounding of each radius
    if set(equations) != set(radii) or len(equations) < 3:
        raise ValueError("INDEPENDENT_SPECTRAL_AMPLITUDE_CONTROLS_REQUIRED")
    if any(not isfinite(v) or v < 0 for v in radii.values()):
        raise ValueError("INVALID_PIER_MOMENT_RADIUS")
    best = None
    for left, right in combinations(sorted(equations), 2):
        a, b = equations[left]
        c, d = equations[right]
        det = a*d-b*c
        if abs(det) > 1e-10:
            score = max(abs(b)+abs(d), abs(a)+abs(c))/abs(det)
            if best is None or score < best[0]:
                best = score, left, right, det
    if best is None:
        raise ValueError("DIRECTIONAL_SPECTRAL_RADII_NOT_IDENTIFIABLE")
    _, left, right, det = best
    a, b = equations[left]
    c, d = equations[right]
    x = (d*radii[left]-b*radii[right])/det
    y = (a*radii[right]-c*radii[left])/det
    ex, ey = allowance*(abs(d)+abs(b))/abs(det), allowance*(abs(c)+abs(a))/abs(det)
    if x < -ex or y < -ey:
        raise ValueError("INCONSISTENT_NEGATIVE_SPECTRAL_AMPLITUDE")
    residuals = []
    for name, (u, v) in equations.items():
        residual = abs(u*x+v*y-radii[name])
        if residual > allowance+u*ex+v*ey+1e-10:
            raise ValueError("PIER_SPECTRAL_AMPLITUDE_CONTROLS_DIFFER")
        residuals.append(residual)
    return {"X": max(0., x), "Y": max(0., y), "uncertainty_knm": {"X": ex, "Y": ey},
            "equations": len(radii), "solved_from": [left, right], "max_control_error_knm": max(residuals)}


def directional_components(angle):
    angle = float(angle)
    if not isfinite(angle) or not isclose(angle/90, round(angle/90), rel_tol=0, abs_tol=1e-7):
        raise ValueError("OBLIQUE_PIER_NEEDS_PROJECTED_MOMENT_BEFORE_MODAL_COMBINATION")
    along_x = round(angle/90) % 2 == 0
    return {"X": "M3" if along_x else "M2", "Y": "M2" if along_x else "M3"}


def pier_moments(model, groups, pier, storey, native):
    cases, equations = model
    components = directional_components(native["AxisAngle"])
    spectra = {k: envelope(groups[pier, storey, "Bottom", k]) for k in equations}
    result = {}
    for direction, component in components.items():
        radii = {k: (v["Max"][component]-v["Min"][component])/2 for k, v in spectra.items()}
        calc = recover_amplitudes(equations, radii)
        result[direction] = {"case": cases[direction], "component": component, "global_moment_axis": "Y" if direction=="X" else "X",
                             "magnitude_knm": calc[direction], "uncertainty_knm": calc["uncertainty_knm"][direction],
                             "combination_controls": calc["equations"], "solved_from": calc["solved_from"],
                             "max_control_error_knm": calc["max_control_error_knm"]}
    return result


def storey_reference(source, storey, direction, case):
    """Whole-storey diagnostic at the same bottom cut, in the archived global result axes."""
    spec = source["r08_second_order_source"]["spectrum_source"]["table_reads"]["Story Forces"]
    component = "MY" if direction == "X" else "MX"
    if (spec.get("status") != "CAPTURED" or spec.get("row_count") != len(spec["rows"])
            or spec["field_metadata"]["units_by_field"].get(component) != "kN-m"):
        raise ValueError("UNIT_VERIFIED_STOREY_MOMENT_REQUIRED")
    matches = [r for r in spec["rows"] if (r.get("Story"), r.get("Location"), r.get("OutputCase"),
        r.get("CaseType"), r.get("StepType")) == (storey, "Bottom", case, "LinRespSpec", "Max")]
    if len(matches) != 1:
        raise ValueError("UNIQUE_DIRECTIONAL_STOREY_MOMENT_REQUIRED")
    value = float(matches[0][component])
    if not isfinite(value) or value <= 0:
        raise ValueError("POSITIVE_STOREY_MOMENT_REQUIRED")
    return value


def evaluate_wall_overturning_rules(
    *,
    m_dev_by_wall_knm: dict[str, float],
    m_o_knm: float,
    edge_axis_wall_ids: dict[str, list[str]] | None = None,
    ductility_class: str = "HIGH_DUAL",
    compound_pier_hold_count: int = 0,
) -> dict[str, object]:
    """Evaluate TBDY 2018 §4.3.2.4 (1/3, 1/6) and §§4.3.4.5–4.3.4.6 (0.40/0.75 α_S) rules.

    Separates single-wall and edge-axis tipping-moment distribution checks (§4.3.2.4,
    which multiply R by 4/5 without modifying D) from high-ductile dual-system band
    checks (§4.3.4.5 Eq. 4.2: 0.40 < α_S < 0.75) and mixed-system checks
    (§4.3.4.6 Eq. 4.3: α_S >= 0.75). Fail-closed when compound piers remain unresolved.
    """
    if compound_pier_hold_count > 0:
        return {
            "status": "HOLD_COMPOUND_PIER_UNRESOLVED",
            "compound_pier_hold_count": int(compound_pier_hold_count),
            "r_factor_multiplier": None,
            "d_unchanged": True,
            "formal_compliance": "NOT_PROVEN",
            "engineering_release": "NOT_READY",
        }
    if isinstance(m_o_knm, bool) or not isinstance(m_o_knm, (int, float)) or not isfinite(float(m_o_knm)) or float(m_o_knm) <= 0.0:
        raise ValueError("POSITIVE_FINITE_M_O_REQUIRED")
    if not isinstance(m_dev_by_wall_knm, dict) or not m_dev_by_wall_knm:
        raise ValueError("NON_EMPTY_M_DEV_BY_WALL_REQUIRED")
    if ductility_class not in ("HIGH_DUAL", "MIXED_LIMITED"):
        raise ValueError(f"UNKNOWN_DUCTILITY_CLASS:{ductility_class}")

    cleaned: dict[str, float] = {}
    for wid, val in m_dev_by_wall_knm.items():
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not isfinite(float(val)) or float(val) < 0.0:
            raise ValueError(f"INVALID_M_DEV_VALUE:{wid}")
        cleaned[str(wid)] = float(val)

    mo = float(m_o_knm)
    sum_m_dev = sum(cleaned.values())
    alpha_s = sum_m_dev / mo
    max_single_ratio = max(cleaned.values()) / mo
    single_wall_le_one_third = max_single_ratio <= (1.0 / 3.0) + 1e-9

    edge_axis_ratios: dict[str, float] | None = None
    edge_axis_ge_one_sixth: bool | None = None
    if edge_axis_wall_ids is not None:
        edge_axis_ratios = {}
        for axis_name, wids in edge_axis_wall_ids.items():
            missing = [str(w) for w in wids if str(w) not in cleaned]
            if missing:
                raise ValueError(f"UNKNOWN_EDGE_AXIS_WALL_IDS:{axis_name}:{','.join(missing)}")
            edge_axis_ratios[str(axis_name)] = sum(cleaned[str(w)] for w in wids) / mo
        edge_axis_ge_one_sixth = all(r >= (1.0 / 6.0) - 1e-9 for r in edge_axis_ratios.values())

    penalty_4_3_2_4 = (not single_wall_le_one_third) or (edge_axis_ge_one_sixth is False)
    r_factor_multiplier = 0.8 if penalty_4_3_2_4 else 1.0

    if ductility_class == "HIGH_DUAL":
        if alpha_s >= 0.75 - 1e-9:
            band_status = "EXCEEDS_0_75_USE_WALL_ONLY_R_D_BYS"
        elif alpha_s <= 0.40 + 1e-9:
            band_status = "BELOW_0_40_BYS_STEP_PENALTY"
        else:
            band_status = "WITHIN_DUAL_BAND_4_3_4_5"
    else:
        if alpha_s >= 0.75 - 1e-9:
            band_status = "SATISFIES_MIXED_MIN_0_75_4_3_4_6"
        else:
            band_status = "FAIL_MIXED_BELOW_0_75_4_3_4_6"

    return {
        "status": "EVALUATED_NUMERIC_REFERENCE",
        "clause_4_3_2_4": {
            "single_wall_max_ratio": max_single_ratio,
            "single_wall_le_one_third": single_wall_le_one_third,
            "edge_axis_ratios": edge_axis_ratios,
            "edge_axis_ge_one_sixth": edge_axis_ge_one_sixth,
            "penalty_applied": penalty_4_3_2_4,
        },
        "r_factor_multiplier": r_factor_multiplier,
        "d_unchanged": True,
        "ductility_class": ductility_class,
        "sum_m_dev_knm": sum_m_dev,
        "m_o_knm": mo,
        "alpha_s": alpha_s,
        "system_band_status": band_status,
        "compound_pier_hold_count": 0,
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }
