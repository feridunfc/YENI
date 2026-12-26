"""TBDY 7.6.6.3 / 7.6.7.1 primary capacity shear, D-limit branch and resistance checks for slender piers."""
from math import isclose, isfinite
import re

from ..column_engine.native_archive import BankError
from ..column_engine.scwb_kernel import column_axis_interval_bound
from ..column_engine.section_capacity import Material, Section
from .analysis_archive import _archive_bytes
from .column_spectral_shear import _model_controls
from .mixed_demands import linear_coefficients, native_graph
from .pier_force_source import ORIGINAL, force_vector, signed_vector

# Outward allowance in kN per displayed ordinate. The model capture displays four decimals.
DISPLAY_KN = 0.001
DISPLAY_KNM = 0.001


def _finite_number(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError(f"NONFINITE_WALL_SHEAR_INPUT:{name}")
    return float(value)


def wall_capacity_shear_check(
    *,
    vd,
    mp_t,
    md_t,
    beta_v,
    ve_limit,
    vr,
    ve_max,
    hw_over_lw=None,
    wall_id=None,
    base_wall_id=None,
    base_cut_key=None,
    demand_base_cut_key=None,
    vd_already_d_amplified=False,
    cage_revision=None,
    demand_cage_revision=None,
):
    """Evaluate TBDY 2018 §§7.6.6.3 & 7.6.7.1 (Eqs. 7.16–7.18) on consistent force/moment units."""
    if vd_already_d_amplified:
        raise ValueError("PRIMARY_EQ_7_16_VD_MUST_BE_UNAMPLIFIED")
    if wall_id is not None and base_wall_id is not None and wall_id != base_wall_id:
        raise ValueError("CAPACITY_SHEAR_WALL_IDENTITY_MISMATCH")
    if base_cut_key is not None and demand_base_cut_key is not None and base_cut_key != demand_base_cut_key:
        raise ValueError("CAPACITY_SHEAR_BASE_CUT_MISMATCH")
    if cage_revision is not None and demand_cage_revision is not None and cage_revision != demand_cage_revision:
        raise ValueError("CAPACITY_SHEAR_CAGE_REVISION_MISMATCH")

    vd_val = _finite_number(vd, "vd")
    mp_val = _finite_number(mp_t, "mp_t")
    md_val = _finite_number(md_t, "md_t")
    beta_val = _finite_number(beta_v, "beta_v")
    vr_val = _finite_number(vr, "vr")
    vmax_val = _finite_number(ve_max, "ve_max")
    if vd_val < 0:
        raise ValueError("NEGATIVE_WALL_RAW_SHEAR")
    if mp_val <= 0 or md_val <= 0:
        raise ValueError("NONPOSITIVE_BASE_MOMENT_FOR_CAPACITY_SHEAR")
    if vr_val <= 0 or vmax_val <= 0:
        raise ValueError("NONPOSITIVE_WALL_SHEAR_RESISTANCE")
    if not (isclose(beta_val, 1.0, rel_tol=0.0, abs_tol=1e-9) or isclose(beta_val, 1.5, rel_tol=0.0, abs_tol=1e-9)):
        raise ValueError("INVALID_TBDY_7_6_6_3_BETA_V")

    limit_val = None
    if ve_limit is not None:
        limit_val = _finite_number(ve_limit, "ve_limit")
        if limit_val < 0:
            raise ValueError("NEGATIVE_WALL_SHEAR_LIMIT")

    aspect = None
    slender = True
    if hw_over_lw is not None:
        aspect = _finite_number(hw_over_lw, "hw_over_lw")
        if aspect <= 0:
            raise ValueError("NONPOSITIVE_WALL_ASPECT_RATIO")
        slender = aspect > 2.0

    moment_ratio = mp_val / md_val
    if not slender:
        ve_prime = vd_val
        ve_final = vd_val
        governing_branch = "SQUAT_WALL_VE_EQUALS_VD"
    else:
        ve_eq_7_16 = beta_val * moment_ratio * vd_val
        ve_prime = max(vd_val, ve_eq_7_16)
        if limit_val is not None and limit_val < ve_prime:
            ve_final = max(vd_val, limit_val)
            governing_branch = "ALTERNATIVE_D_LIMIT" if ve_final > vd_val else "RAW_VD_FLOOR"
        else:
            ve_final = ve_prime
            governing_branch = "PRIMARY_EQ_7_16" if ve_eq_7_16 >= vd_val else "RAW_VD_FLOOR"

    ve_over_vr = ve_final / vr_val
    ve_over_ve_max = ve_final / vmax_val
    within_vr = ve_final <= vr_val
    within_ve_max = ve_final <= vmax_val
    satisfied = within_vr and within_ve_max
    status = (
        "CAPACITY_SHEAR_SATISFIED"
        if satisfied
        else "EXCEEDS_SECTION_UPPER_LIMIT"
        if not within_ve_max
        else "EXCEEDS_WEB_SHEAR_RESISTANCE"
    )
    return {
        "vd": vd_val,
        "mp_t": mp_val,
        "md_t": md_val,
        "moment_ratio": moment_ratio,
        "beta_v": beta_val,
        "hw_over_lw": aspect,
        "slender_eq_7_16_applicable": slender,
        "ve_prime": ve_prime,
        "ve_limit": limit_val,
        "ve_final": ve_final,
        "governing_branch": governing_branch,
        "vr": vr_val,
        "ve_max": vmax_val,
        "ve_over_vr": ve_over_vr,
        "ve_over_ve_max": ve_over_ve_max,
        "within_vr": within_vr,
        "within_ve_max": within_ve_max,
        "satisfied": satisfied,
        "status": status,
    }


def plastic_wall_section(section, detail):
    """TBDY 2018 §7.0 / §7.6.6.3 hardened plastic section (fck, 1.25 fyk, gamma = 1.0)."""
    material = Material(detail["fck_mpa"], detail["fck_mpa"], 1.25 * detail["fyk_mpa"], section.material.es)
    return Section(section.t2, section.t3, section.bars, material)


def _ordinate_value(rows, z, getter):
    by_member = {}
    for row in rows:
        by_member.setdefault(row["member"], {})[row["face"]] = row
    candidates = []
    for faces in by_member.values():
        a, b = faces["Bottom"], faces["Top"]
        za, zb = a["z_m"], b["z_m"]
        if za >= zb:
            raise ValueError("POSITIVE_PHYSICAL_PANEL_HEIGHT_REQUIRED")
        if za - 1e-8 <= z <= zb + 1e-8:
            f = min(1.0, max(0.0, (z - za) / (zb - za)))
            candidates.append((1.0 - f) * getter(a) + f * getter(b))
    if not candidates:
        raise ValueError("REFERENCE_ELEVATION_OUTSIDE_PIER")
    return max(candidates)


def _height_envelope_value(rows, site, base_z, top_z, getter):
    h = top_z - base_z
    third = base_z + h / 3.0
    f = min(1.0, max(0.0, (site["z_m"] - third) / (top_z - third)))

    def upper_at(level):
        native = _ordinate_value(rows, level, getter)
        return max([native] + [getter(r) for r in rows if r["z_m"] >= level - 1e-8])

    bottom = upper_at(base_z)
    knee = upper_at(third)
    upper = upper_at(max(base_z, site["z_m"]))
    if site["z_m"] >= third:
        upper = max(upper, (1.0 - f) * knee + f * max(0.5 * bottom, _ordinate_value(rows, top_z, getter)))
    return max(upper, getter(site)), bottom, knee


def pier_capacity_shear(pier, section, detail, bound, designs, seismic_shear, *, beta_v=1.5):
    """Bind base (Mp)t/(Md)t, Eq. 7.16 Ve', 1.2D/1.4D limits, Vr and Ve,max across all height cuts."""
    if section is None or not detail or not designs:
        reason = "VERIFIED_PIER_SECTION_AND_HEIGHT_CUTS_REQUIRED"
        for row in designs or ():
            row["capacity_shear"] = {"status": "HOLD", "reason": row.get("reason") or reason}
        return {"status": "HOLD", "reason": reason, "base_scenarios": {}, "evaluated_cuts": 0, "satisfied_cuts": 0}

    hard_section = plastic_wall_section(section, detail)
    local_by_cut = {(r["member"], r["face"], r["combination"]): r for r in seismic_shear}
    by_combo = {}
    for row in designs:
        by_combo.setdefault(row["combination"], []).append(row)

    expected_faces = 2 * len(pier["member_ids"])
    base_scenarios = {}
    evaluated_cuts = 0
    satisfied_cuts = 0
    beta_basis = "FRAME_WALL_SYSTEM_BETA_V_1_5" if isclose(beta_v, 1.5, abs_tol=1e-9) else "ALL_SHEAR_BY_WALLS_BETA_V_1_0"

    for combo, combo_rows in sorted(by_combo.items()):
        if len(combo_rows) != expected_faces or any(
            "z_m" not in r or "height_branches" not in r or "solid" not in r or "coupled" not in r for r in combo_rows
        ):
            for row in combo_rows:
                row["capacity_shear"] = {
                    "status": "HOLD",
                    "reason": row.get("reason") or "COMPLETE_STACK_SHEAR_CONTROLS_REQUIRED",
                }
            continue

        combo_bases = {}
        base_error = None
        for bname, bmeta in pier["height_branches"].items():
            matches = [
                r for r in combo_rows
                if r["face"] == "Bottom" and isclose(r["z_m"], bmeta["reference_z_m"], rel_tol=0.0, abs_tol=1e-8)
            ]
            if len(matches) != 1:
                base_error = f"UNIQUE_BASE_BOTTOM_CUT_REQUIRED:{bname}"
                break
            bcut = matches[0]
            try:
                base_env = envelope(bound["groups"][pier["pier"], bcut["story"], "Bottom", combo])
                nd_lo = -base_env["Max"]["P"] - DISPLAY_KN
                nd_hi = -base_env["Min"]["P"] + DISPLAY_KN
                md_raw = max(abs(base_env["Min"]["M3"]), abs(base_env["Max"]["M3"]))
                md_lo = max(0.0, md_raw - DISPLAY_KNM)
                md_hi = md_raw + DISPLAY_KNM
                if md_lo <= 0.0:
                    raise ValueError("BASE_MOMENT_ENVELOPE_INCLUDES_ZERO")
                mp_bounds = column_axis_interval_bound(hard_section, "M3", nd_lo, nd_hi, include_upper=True)
                mr_bounds = column_axis_interval_bound(section, "M3", nd_lo, nd_hi, include_upper=True)
            except (KeyError, TypeError, ValueError, BankError) as exc:
                base_error = str(exc)
                break
            mp_lo, mp_hi = mp_bounds["mr_lower_bound_knm"], mp_bounds["mr_upper_bound_knm"]
            mr_lo, mr_hi = mr_bounds["mr_lower_bound_knm"], mr_bounds["mr_upper_bound_knm"]
            base_key = f"{pier['pier']}:{bcut['member']}:Bottom"
            combo_bases[bname] = {
                "base_member": bcut["member"],
                "base_story": bcut["story"],
                "base_face": "Bottom",
                "base_z_m": bcut["z_m"],
                "base_cut_key": base_key,
                "hw_over_lw": bmeta["hw_over_lw"],
                "wall_height_mm": bmeta["wall_height_mm"],
                "beta_v": float(beta_v),
                "beta_v_basis": beta_basis,
                "nd_interval_kn": [nd_lo, nd_hi],
                "md_raw_knm": md_raw,
                "md_interval_knm": [md_lo, md_hi],
                "mp_interval_knm": [mp_lo, mp_hi],
                "mr_interval_knm": [mr_lo, mr_hi],
                "approx_125_mr_interval_knm": [1.25 * mr_lo, 1.25 * mr_hi],
                "moment_ratio_interval": [mp_lo / md_hi, mp_hi / md_lo],
                "moment_ratio_raw_ordinals": [mp_lo / md_raw, mp_hi / md_raw],
                "force_basis": "COMPONENT_ENVELOPE_ORDINATES",
            }
        if base_error is not None:
            for row in combo_rows:
                row["capacity_shear"] = {"status": "HOLD", "reason": base_error}
            continue

        for bname, bdata in combo_bases.items():
            base_scenarios.setdefault(bname, {})[combo] = bdata

        cut_locals = {}
        cut_error = None
        for row in combo_rows:
            try:
                cut_env = envelope(bound["groups"][pier["pier"], row["story"], row["face"], combo])
                local_sh = local_by_cut[row["member"], row["face"], combo]
                vd_raw = max(abs(cut_env["Min"]["V2"]), abs(cut_env["Max"]["V2"]))
                vd_lo = max(0.0, vd_raw - DISPLAY_KN)
                vd_hi = vd_raw + DISPLAY_KN
                per_branch = {}
                for bname, bdata in combo_bases.items():
                    kinds = {}
                    for kind, strut_key in (("solid", "solid_strut_limit_kn"), ("coupled", "coupled_strut_limit_kn")):
                        lim_kn = local_sh["branches"][kind]["ve_upper_kn"]
                        vr_kn = detail["vr_kn"]
                        vmax_kn = detail[strut_key]
                        upper_chk = wall_capacity_shear_check(
                            vd=vd_hi,
                            mp_t=bdata["mp_interval_knm"][1],
                            md_t=bdata["md_interval_knm"][0],
                            beta_v=beta_v,
                            ve_limit=lim_kn,
                            vr=vr_kn,
                            ve_max=vmax_kn,
                            hw_over_lw=bdata["hw_over_lw"],
                            wall_id=pier["pier"],
                            base_wall_id=pier["pier"],
                            base_cut_key=bdata["base_cut_key"],
                            demand_base_cut_key=bdata["base_cut_key"],
                        )
                        lower_chk = wall_capacity_shear_check(
                            vd=vd_lo,
                            mp_t=bdata["mp_interval_knm"][0],
                            md_t=bdata["md_interval_knm"][1],
                            beta_v=beta_v,
                            ve_limit=lim_kn,
                            vr=vr_kn,
                            ve_max=vmax_kn,
                            hw_over_lw=bdata["hw_over_lw"],
                            wall_id=pier["pier"],
                            base_wall_id=pier["pier"],
                            base_cut_key=bdata["base_cut_key"],
                            demand_base_cut_key=bdata["base_cut_key"],
                        )
                        raw_mp_lo_chk = wall_capacity_shear_check(
                            vd=vd_raw,
                            mp_t=bdata["mp_interval_knm"][0],
                            md_t=bdata["md_raw_knm"],
                            beta_v=beta_v,
                            ve_limit=lim_kn,
                            vr=vr_kn,
                            ve_max=vmax_kn,
                            hw_over_lw=bdata["hw_over_lw"],
                            wall_id=pier["pier"],
                            base_wall_id=pier["pier"],
                            base_cut_key=bdata["base_cut_key"],
                            demand_base_cut_key=bdata["base_cut_key"],
                        )
                        certain = lower_chk["governing_branch"] == upper_chk["governing_branch"]
                        kinds[kind] = {
                            "ve_prime_interval_kn": [lower_chk["ve_prime"], upper_chk["ve_prime"]],
                            "ve_prime_raw_mp_lower_kn": raw_mp_lo_chk["ve_prime"],
                            "ve_limit_local_kn": lim_kn,
                            "ve_selected_local_kn": upper_chk["ve_final"],
                            "governing_branch_local": (
                                upper_chk["governing_branch"] if certain else "INTERVAL_STRADDLES_D_LIMIT_UPPER_BOUND"
                            ),
                            "branch_certain_local": certain,
                            "vr_kn": vr_kn,
                            "ve_max_kn": vmax_kn,
                            "local_ve_over_vr": upper_chk["ve_over_vr"],
                            "local_ve_over_ve_max": upper_chk["ve_over_ve_max"],
                            "local_within_vr": upper_chk["within_vr"],
                            "local_within_ve_max": upper_chk["within_ve_max"],
                        }
                    per_branch[bname] = kinds
                cut_locals[row["member"], row["face"]] = {
                    "vd_raw_kn": vd_raw,
                    "vd_interval_kn": [vd_lo, vd_hi],
                    "control_combination": local_sh["control_combination"],
                    "d_factor": local_sh["d"],
                    "per_branch": per_branch,
                }
            except (KeyError, TypeError, ValueError, BankError) as exc:
                cut_error = str(exc)
                break

        if cut_error is not None:
            for row in combo_rows:
                row["capacity_shear"] = {"status": "HOLD", "reason": cut_error}
            continue

        for row in combo_rows:
            loc = cut_locals[row["member"], row["face"]]
            height_branches_out = {}
            governing_vr_ratio = 0.0
            governing_vmax_ratio = 0.0
            governing_scenario = None
            all_within_vr = True
            all_within_vmax = True
            for bname, bdata in combo_bases.items():
                kinds_out = {}
                for kind in ("solid", "coupled"):
                    ve_height, base_ve, third_ve = _height_envelope_value(
                        combo_rows,
                        row,
                        bdata["base_z_m"],
                        pier["top_z_m"],
                        lambda r, bn=bname, kd=kind: cut_locals[r["member"], r["face"]]["per_branch"][bn][kd][
                            "ve_selected_local_kn"
                        ],
                    )
                    kdata = dict(loc["per_branch"][bname][kind])
                    vr_kn = kdata["vr_kn"]
                    vmax_kn = kdata["ve_max_kn"]
                    h_over_vr = ve_height / vr_kn
                    h_over_vmax = ve_height / vmax_kn
                    w_vr = ve_height <= vr_kn
                    w_vmax = ve_height <= vmax_kn
                    kdata.update(
                        ve_height_kn=ve_height,
                        base_ve_kn=base_ve,
                        third_height_ve_kn=third_ve,
                        ve_limit_height_kn=row["height_branches"][bname][kind]["ve_upper_kn"],
                        ve_over_vr=h_over_vr,
                        ve_over_ve_max=h_over_vmax,
                        within_vr=w_vr,
                        within_ve_max=w_vmax,
                    )
                    kinds_out[kind] = kdata
                    all_within_vr = all_within_vr and w_vr
                    all_within_vmax = all_within_vmax and w_vmax
                    peak_ratio = max(h_over_vr, h_over_vmax)
                    if governing_scenario is None or peak_ratio > governing_scenario[2]:
                        governing_scenario = (bname, kind, peak_ratio)
                    governing_vr_ratio = max(governing_vr_ratio, h_over_vr)
                    governing_vmax_ratio = max(governing_vmax_ratio, h_over_vmax)
                height_branches_out[bname] = {
                    "base_cut_key": bdata["base_cut_key"],
                    "base_member": bdata["base_member"],
                    "base_story": bdata["base_story"],
                    "base_z_m": bdata["base_z_m"],
                    "hw_over_lw": bdata["hw_over_lw"],
                    "beta_v": bdata["beta_v"],
                    "nd_interval_kn": bdata["nd_interval_kn"],
                    "mp_interval_knm": bdata["mp_interval_knm"],
                    "approx_125_mr_interval_knm": bdata["approx_125_mr_interval_knm"],
                    "md_raw_knm": bdata["md_raw_knm"],
                    "md_interval_knm": bdata["md_interval_knm"],
                    "moment_ratio_interval": bdata["moment_ratio_interval"],
                    "branches": kinds_out,
                }
            satisfied = all_within_vr and all_within_vmax
            status = (
                "CAPACITY_SHEAR_SATISFIED"
                if satisfied
                else "EXCEEDS_SECTION_UPPER_LIMIT"
                if not all_within_vmax
                else "EXCEEDS_WEB_SHEAR_RESISTANCE"
            )
            gov_bname = governing_scenario[0] if governing_scenario else next(iter(combo_bases))
            gov_kind = governing_scenario[1] if governing_scenario else "coupled"
            row["capacity_shear"] = {
                "status": status,
                "force_basis": "COMPONENT_ENVELOPE_ORDINATES",
                "beta_v": float(beta_v),
                "beta_v_basis": beta_basis,
                "control_combination": loc["control_combination"],
                "d_factor": loc["d_factor"],
                "vd_raw_kn": loc["vd_raw_kn"],
                "vd_interval_kn": loc["vd_interval_kn"],
                "height_branches": height_branches_out,
                "governing_base_scenario": gov_bname,
                "governing_wall_type": gov_kind,
                "max_ve_over_vr": governing_vr_ratio,
                "max_ve_over_ve_max": governing_vmax_ratio,
                "within_vr": all_within_vr,
                "within_ve_max": all_within_vmax,
            }
            evaluated_cuts += 1
            satisfied_cuts += int(satisfied)

    return {
        "status": "CAPACITY_SHEAR_CALCULATED" if evaluated_cuts == len(designs) else "PARTIAL_OR_HOLD",
        "beta_v": float(beta_v),
        "beta_v_basis": beta_basis,
        "force_basis": "COMPONENT_ENVELOPE_ORDINATES",
        "base_scenarios": base_scenarios,
        "evaluated_cuts": evaluated_cuts,
        "satisfied_cuts": satisfied_cuts,
    }


def wall_strength_assignments(source):
    text = _archive_bytes(source["analysis_archive"]["model_export_base64"], 2_000_000).decode("latin-1")
    return sorted(set(re.findall(r'^\s*COMBO\s+"([^"]+)"\s+DESIGN\s+"Wall"\s+COMBOTYPE\s+"Strength"', text, re.M)))


def _attach_vertical_seismic_controls(controls, native_seismic, graph, cases):
    """Discover unique scaled static vertical-seismic combo (e.g. EQZ = k*G) inside Mode B controls."""
    if not controls:
        return
    static_graph = {}
    for name, group in graph.items():
        terms = group.get("rows") or []
        if group.get("operator_etabs") != "Linear Add" or not terms:
            continue
        try:
            coeffs = linear_coefficients(name, graph, cases)
        except ValueError:
            continue
        if coeffs and all(cases[k]["type"] == "Linear Static" for k in coeffs):
            static_graph[name] = coeffs
    for combo, ctrl in controls.items():
        combo_static = native_seismic.get(combo)
        if not combo_static or "EDZ" in combo_static:
            continue
        children = [
            (row["ref"], row["factor"])
            for row in (graph.get(combo) or {}).get("rows") or ()
            if row.get("ref_type") == "COMBO" and row.get("ref") in static_graph
        ]
        found = []
        for vs_ref, vs_factor in children:
            vs_coeffs = static_graph[vs_ref]
            for base_ref, _ in children:
                if base_ref == vs_ref:
                    continue
                base_coeffs = static_graph[base_ref]
                if set(vs_coeffs) != set(base_coeffs):
                    continue
                ratios = {vs_coeffs[k] / base_coeffs[k] for k in base_coeffs if base_coeffs[k] != 0}
                if len(ratios) == 1:
                    ratio = next(iter(ratios))
                    if 0 < ratio < 1:
                        found.append((vs_ref, vs_coeffs, vs_factor))
                        break
        unique_refs = {(r, str(f)): c for r, c, f in found}
        if len(unique_refs) != 1:
            continue
        (vs_ref, vs_factor_str), vs_coeffs = next(iter(unique_refs.items()))
        from fractions import Fraction
        vs_factor = Fraction(vs_factor_str)
        rest_static = {
            k: combo_static.get(k, Fraction(0)) - vs_factor * vs_coeffs.get(k, Fraction(0))
            for k in set(combo_static) | set(vs_coeffs)
        }
        rest_static = {k: v for k, v in rest_static.items() if v != 0}
        grav_controls = sorted(k for k, v in static_graph.items() if v == rest_static)
        ctrl["vertical_seismic"] = {
            "combination": vs_ref,
            "factor": float(vs_factor),
            "gravity_controls": grav_controls,
        }


def wall_load_scope(source):
    names = wall_strength_assignments(source)
    if not names:
        profile = source.get("combo_book_profile")
        if isinstance(profile, str) and profile and profile != "YENI_DESIGN_GROUPS_V1":
            basis_probe = source.get("vs04_basis_probe")
            if isinstance(basis_probe, dict):
                from .analysis_setup import audit_model_analysis_setup
                from .design_assignments import design_assignments

                setup = audit_model_analysis_setup(basis_probe)
                assigned = design_assignments(setup, profile=profile)
                upper = (assigned.get("defaults") or {}).get("upper") or {}
                names = sorted(
                    {
                        combo_name
                        for key in ("gravity", "ductile_upper", "wall")
                        for combo_name in upper.get(key, ())
                    }
                )
    _, cases, graph = native_graph(source)
    static, seismic, other = {}, {}, []
    for name in names:
        try:
            terms = linear_coefficients(name, graph, cases)
        except ValueError:
            other.append(name)
            continue
        kinds = {cases[n]["type"] for n in terms}
        if kinds == {"Linear Static"}:
            static[name] = terms
        elif "Response Spectrum" in kinds and kinds <= {"Linear Static", "Response Spectrum"}:
            seismic[name] = {n: v for n, v in terms.items() if cases[n]["type"] == "Linear Static"}
        else:
            other.append(name)
    try:
        controls = _model_controls(source, seismic)
    except (KeyError, ValueError, TypeError):
        controls = {}
    _attach_vertical_seismic_controls(controls, seismic, graph, cases)
    return {"native_static": static, "native_seismic": seismic, "other": other, "controls": controls}


def envelope(rows):
    if (len(rows) != 2 or any(r.get("CaseType") != "Combination" for r in rows)
            or {r.get("StepType") for r in rows} != {"Min", "Max"}):
        raise ValueError("NATIVE_MIN_MAX_ENVELOPE_REQUIRED")
    bounds = {r["StepType"]: force_vector(r) for r in rows}
    if any(bounds["Max"][k] < v for k, v in bounds["Min"].items()):
        raise ValueError("NATIVE_PIER_ENVELOPE_REVERSED")
    return bounds


def _center_radius(bounds):
    lo, hi = bounds["Min"]["V2"], bounds["Max"]["V2"]
    return (lo + hi)/2, (hi - lo)/2


def vertical_component(scope, groups, key):
    """Isolate the EDZ shear from a native envelope centre and a matching signed gravity sum."""
    estimates = []
    for name, terms in scope["native_seismic"].items():
        factor = terms.get("EDZ")
        if not factor:
            continue
        rest = {k: v for k, v in terms.items() if k != "EDZ"}
        for gravity, loads in scope["native_static"].items():
            if loads == rest:
                center, _ = _center_radius(envelope(groups[*key, name]))
                static = signed_vector(groups[*key, gravity], ORIGINAL)["V2"]
                estimates.append(((center-static)/float(factor), 2*DISPLAY_KN/abs(float(factor))))
    if not estimates:
        cross_checked = False
        for combo, ctrl in sorted((scope.get("controls") or {}).items()):
            vs = ctrl.get("vertical_seismic")
            if not vs or not vs.get("factor") or (*key, vs["combination"]) not in groups:
                continue
            vs_v2 = signed_vector(groups[*key, vs["combination"]], ORIGINAL)["V2"]
            factor_z = float(vs["factor"])
            for grav_name in vs.get("gravity_controls") or ():
                if (*key, grav_name) in groups and (*key, combo) in groups:
                    center, _ = _center_radius(envelope(groups[*key, combo]))
                    static_v2 = signed_vector(groups[*key, grav_name], ORIGINAL)["V2"]
                    if abs(center - static_v2 - factor_z * vs_v2) > (2 + abs(factor_z)) * DISPLAY_KN:
                        raise ValueError("VERTICAL_EARTHQUAKE_COMPONENT_CONTROLS_DIFFER")
                    cross_checked = True
                    estimates.append((vs_v2, DISPLAY_KN))
        if not estimates or not cross_checked:
            raise ValueError("VERTICAL_EARTHQUAKE_SHEAR_SOURCE_UNRESOLVED")
    lo, hi = max(v-e for v, e in estimates), min(v+e for v, e in estimates)
    if lo > hi:
        raise ValueError("VERTICAL_EARTHQUAKE_COMPONENT_CONTROLS_DIFFER")
    return (lo+hi)/2, (hi-lo)/2


def upper_shear(scope, combo, groups, key, cap_roles, detail, edz):
    control = scope["controls"].get(combo) or {}
    cap = control.get("combination")
    if cap not in cap_roles:
        raise ValueError("NATIVE_WALL_COMBINATION_HAS_NO_MATCHED_D_CONTROL")
    native, amplified = envelope(groups[*key, combo]), envelope(groups[*key, cap])
    center, radius = _center_radius(native)
    cap_center, cap_radius = _center_radius(amplified)
    d = control["d_factor"]
    if abs(cap_center-center) > 2*DISPLAY_KN or abs(cap_radius - d*radius) > (1+d)*DISPLAY_KN:
        raise ValueError("AMPLIFIED_PIER_V2_ENVELOPE_CONTROL_DIFFERS")
    edz_raw = scope["native_seismic"][combo].get("EDZ")
    if edz_raw is None:
        edz_raw = (control.get("vertical_seismic") or {}).get("factor", 0)
    factor_z = float(edz_raw)
    contribution, error = factor_z*edz[0], abs(factor_z)*edz[1]
    limits = {}
    for classification, factor, strut in (("solid", 1.2, "solid_strut_limit_kn"), ("coupled", 1.4, "coupled_strut_limit_kn")):
        # cap_radius already contains the horizontal D. Retain both possible treatments
        # of the signed vertical-earthquake term and use the larger upper bound.
        fixed_z = abs(cap_center) + factor*cap_radius
        scaled_z = abs(cap_center + (factor*d-1)*contribution) + factor*cap_radius
        allowance = (1+factor)*DISPLAY_KN + abs(factor*d-1)*error
        upper = max(fixed_z, scaled_z) + allowance
        resistance = min(detail["vr_kn"], detail[strut])
        limits[classification] = {"fixed_edz_upper_kn": fixed_z, "scaled_edz_upper_kn": scaled_z,
                                  "outward_allowance_kn": allowance, "ve_upper_kn": upper,
                                  "resistance_kn": resistance, "upper_utilization": upper/resistance}
    return {"combination": combo, "control_combination": cap, "d": d, "center_kn": center,
            "radius_kn": radius, "cap_radius_kn": cap_radius, "edz_term_kn": contribution, "branches": limits,
            "upper_utilization": max(r["upper_utilization"] for r in limits.values()),
            "status": "SHEAR_BOUND_SATISFIED" if all(r["upper_utilization"] <= 1 for r in limits.values())
                      else "EXACT_CAPACITY_SHEAR_OR_WALL_TYPE_REQUIRED"}


def audit_wall_capacity_shear_basis(wall_sections_payload, *, compound_pier_holds=None):
    """Audit TBDY §7.6.6.3 Ve/beta_v basis, beta_v=1.5 vs 1.0 sensitivity, strong-wall blockers, and compound holds."""
    from collections import Counter

    payload = wall_sections_payload if isinstance(wall_sections_payload, dict) else {}
    branch_counts = Counter()
    beta_v_seen = set()
    sw_blockers = Counter()
    sw_expected = 0
    sw_evaluated = 0
    sw_satisfied = 0
    sw_held = 0
    max_ve = None
    max_vd = None
    max_ve_b10 = None

    def _opt_f(val):
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            return None
        f = float(val)
        return f if isfinite(f) else None

    for pier in payload.get("piers") or ():
        if not isinstance(pier, dict):
            continue
        cap_sum = pier.get("capacity_shear_summary") or {}
        for scenario_map in (cap_sum.get("base_scenarios") or {}).values():
            if isinstance(scenario_map, dict):
                for bdata in scenario_map.values():
                    if isinstance(bdata, dict):
                        bv = _opt_f(bdata.get("beta_v"))
                        if bv is not None:
                            beta_v_seen.add(bv)
        for sec in pier.get("seismic_sections") or ():
            if not isinstance(sec, dict):
                continue
            cap = sec.get("capacity_shear") if isinstance(sec.get("capacity_shear"), dict) else {}
            branch = cap.get("governing_branch")
            if branch:
                branch_counts[str(branch)] += 1
            elif cap.get("status") == "HOLD":
                branch_counts["HOLD"] += 1
            bv = _opt_f(cap.get("beta_v"))
            if bv is not None:
                beta_v_seen.add(bv)
            ve = _opt_f(sec.get("ve_upper_kn"))
            if ve is None:
                ve = _opt_f(cap.get("ve_final"))
            if ve is not None:
                max_ve = ve if max_ve is None else max(max_ve, ve)
            vd = _opt_f(cap.get("vd_raw_kn"))
            if vd is None:
                vd = _opt_f(cap.get("vd"))
            if vd is not None:
                max_vd = abs(vd) if max_vd is None else max(max_vd, abs(vd))
            ve_prime = _opt_f(cap.get("ve_prime"))
            if bv is not None and isclose(bv, 1.5, abs_tol=1e-9) and ve_prime is not None and vd is not None:
                vd_abs = abs(vd)
                ve_b10 = max(vd_abs, ve_prime / 1.5)
                ve_lim = _opt_f(cap.get("ve_limit"))
                if ve_lim is not None and ve_lim < ve_b10 and ve_lim > vd_abs:
                    ve_b10 = ve_lim
                max_ve_b10 = ve_b10 if max_ve_b10 is None else max(max_ve_b10, ve_b10)
        for conn in pier.get("strong_wall_connections") or ():
            if not isinstance(conn, dict):
                continue
            sw_expected += 1
            if "upper_utilization" in conn:
                sw_evaluated += 1
            st = conn.get("status")
            if st == "STRONG_WALL_BOUND_SATISFIED":
                sw_satisfied += 1
            elif st == "HOLD":
                sw_held += 1
                sw_blockers[str(conn.get("reason") or "STRONG_WALL_HOLD")] += 1

    holds_list = list(compound_pier_holds or ())
    return {
        "schema": "tbdy.next.wall-capacity-shear-audit.v1",
        "beta_v_default_basis": "TBDY_2018_7_6_6_3_DUAL_SYSTEM_BETA_V_1_5",
        "beta_v_values": sorted(beta_v_seen),
        "governing_branch_counts": dict(sorted(branch_counts.items())),
        "beta_v_sensitivity": {
            "max_ve_kn": max_ve,
            "max_vd_kn": max_vd,
            "max_ve_beta_1_0_sensitivity_kn": max_ve_b10,
        },
        "strong_wall_summary": {
            "expected": sw_expected,
            "evaluated": sw_evaluated,
            "satisfied": sw_satisfied,
            "held": sw_held,
            "blocker_counts": dict(sorted(sw_blockers.items())),
        },
        "compound_pier_hold_count": len(holds_list),
        "compound_pier_holds": holds_list,
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }
