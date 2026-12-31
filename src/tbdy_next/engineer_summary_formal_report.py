"""Formal Engineering Report sections & bilingual (EN / TR / Bilingual) projection.

Pure, read-only projection built exclusively from an already-sealed
``engineer_summary`` payload. Zero recalculation of structural demands,
zero fabricated compliance claims, zero external assets, CSP-safe HTML.

Hard invariants:
  * ``formal_compliance`` and ``engineering_release`` remain fail-closed.
  * Never renders a green/pass badge when an evaluated denominator is 0.
  * Never alters normative formulas (Mcr=2.5*fctd*Ic/yt, SCWB design Mr,
    theta_II limit = 0.12*D/(Ch*R), joint Vmax = (1.7|1.0)*bj*h*sqrt(fck)).
  * Zero medical/clinical wording in any language mode.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import html
import math
import re
from typing import Any, Mapping, Sequence

from .column_engine.section_capacity import k1_factor
from .engineering.model_audit_gate import evaluate_gamma_e_requirement
from .engineering.release_gate import evaluate_release_gate
from .report_projection_labels import display_release_gate_reason

SUPPORTED_REPORT_LANGS: tuple[str, ...] = ("en", "tr", "bilingual")

_CONCRETE_GRADE_RE = re.compile(r"\bC(\d{2})(?:/\d{2})?\b", re.IGNORECASE)


def normalize_report_lang(lang: str | None) -> str:
    """Validate and normalize report language code ('en', 'tr', or 'bilingual')."""
    if lang is None:
        return "en"
    cleaned = str(lang).strip().lower()
    if cleaned in SUPPORTED_REPORT_LANGS:
        return cleaned
    raise ValueError(f"UNSUPPORTED_REPORT_LANGUAGE:{lang}")


def _m(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _seq(value: Any) -> Sequence[Any]:
    return value if isinstance(value, Sequence) and not isinstance(value, (str, bytes)) else ()


def _text(value: Any) -> str:
    return "" if value is None else str(value)


def _int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float) and math.isfinite(value):
        return int(value)
    try:
        return int(str(value).strip())
    except (ValueError, TypeError):
        return default


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value) if math.isfinite(float(value)) else None
    try:
        parsed = float(str(value).strip())
        return parsed if math.isfinite(parsed) else None
    except (ValueError, TypeError):
        return None


def _fmt(value: Any, digits: int = 3) -> str:
    n = _num(value)
    if n is None:
        return "—"
    return f"{n:.{digits}f}"


def _fmt_with_exact(
    value: Any,
    exact: Any,
    digits: int = 3,
    *,
    lang: str = "en",
    unit: str = "",
) -> str:
    """Format rounded value alongside exact calculation value when they differ."""
    val = _num(value)
    ex = _num(exact)
    if val is None and ex is None:
        return "—"
    disp_num = val if val is not None else ex
    exact_num = ex if ex is not None else val
    assert disp_num is not None and exact_num is not None
    rounded_str = f"{disp_num:.{digits}f}"
    rounded_num = float(rounded_str)
    if abs(exact_num - rounded_num) > 1e-7:
        exact_str = f"{exact_num:.6f}".rstrip("0").rstrip(".")
        calc_lbl = "hesap" if lang == "tr" else "calc"
        return f"{rounded_str}{unit} ({calc_lbl}: {exact_str}{unit})"
    return f"{rounded_str}{unit}"


def _esc(value: Any) -> str:
    return html.escape(_text(value), quote=True)


def _lbl(lang: str, en: str, tr: str) -> str:
    if lang == "tr":
        return tr
    if lang == "bilingual":
        return f"{tr} / {en}" if tr != en else en
    return en


def _html_table(headers: Sequence[str], rows: Sequence[Sequence[Any]], empty: str) -> str:
    if not rows:
        return f'<p class="muted">{_esc(empty)}</p>'
    head = "".join(f"<th>{_esc(h)}</th>" for h in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{_esc(cell)}</td>" for cell in row) + "</tr>"
        for row in rows
    )
    return f'<table class="grid"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


def _html_kv(pairs: Sequence[tuple[str, Any]]) -> str:
    body = "".join(f"<tr><th>{_esc(k)}</th><td>{_esc(v)}</td></tr>" for k, v in pairs)
    return f'<table class="grid kv"><tbody>{body}</tbody></table>'


def _seismic_map(summary: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    params = _seq(_m(summary.get("seismic_and_modal")).get("seismic_params"))
    out: dict[str, Mapping[str, Any]] = {}
    for item in params:
        row = _m(item)
        key = _text(row.get("key")).strip()
        if key:
            out[key] = row
    return out


def _preflight_check_details(summary: Mapping[str, Any], check_id: str) -> Mapping[str, Any]:
    pf = _m(summary.get("preflight_model_audit"))
    for item in _seq(pf.get("checks")):
        row = _m(item)
        if _text(row.get("id") or row.get("check_id")) == check_id:
            return _m(row.get("details"))
    return {}


def _verified_project_basis_params(summary: Mapping[str, Any]) -> tuple[Mapping[str, Any], str]:
    """Return (project_parameters_or_basis, verified_by) if an engineer-verified basis exists."""
    pb = _m(summary.get("project_basis"))
    if not pb:
        return {}, ""
    pp = _m(pb.get("project_parameters"))
    if pp:
        return pp, _text(pb.get("verified_by"))
    return pb, _text(pb.get("verified_by"))


def _format_timestamp_with_istanbul(ts: Any) -> str:
    raw = _text(ts).strip()
    if not raw:
        return ""
    norm = raw[:-1] + "+00:00" if raw.endswith(("Z", "z")) else raw
    try:
        dt = datetime.fromisoformat(norm)
    except ValueError:
        return raw
    if dt.tzinfo is None:
        return raw
    utc_dt = dt.astimezone(timezone.utc)
    ist_dt = dt.astimezone(timezone(timedelta(hours=3)))
    return f"{ist_dt.strftime('%Y-%m-%d %H:%M:%S')} Europe/Istanbul ({utc_dt.strftime('%H:%M:%S')} UTC)"


def _build_cover_and_spectrum(summary: Mapping[str, Any]) -> dict[str, Any]:
    smap = _seismic_map(summary)
    pb_pp, pb_by = _verified_project_basis_params(summary)
    prov = _m(summary.get("provenance"))
    pf = _m(summary.get("preflight_model_audit"))
    pb = _m(summary.get("project_basis"))
    ms_details = _preflight_check_details(summary, "mass_source_and_weight")
    topo_details = _preflight_check_details(summary, "story_and_basement_topology")
    sds = _num(_m(smap.get("SDS")).get("value")) or _num(pb_pp.get("SDS"))
    sd1 = _num(_m(smap.get("SD1")).get("value")) or _num(pb_pp.get("SD1"))
    tb = (sd1 / sds) if (sds is not None and sds > 0 and sd1 is not None and sd1 > 0) else None
    ta = (0.2 * tb) if tb is not None else None
    tl = _num(_m(smap.get("TL")).get("value"))
    dpd = _m(_m(summary.get("global_behavior")).get("drifts_periods_diaphragm"))
    lambda_dd3 = (
        _num(dpd.get("lambda_drift_verified"))
        or _num(pb_pp.get("lambda_drift"))
        or _num(dpd.get("lambda_dd3"))
    )
    sae_dd2 = _num(pb_pp.get("sae_dd2")) or _num(dpd.get("sae_dd2"))
    sae_dd3 = _num(pb_pp.get("sae_dd3")) or _num(dpd.get("sae_dd3"))
    drift_limit_class = _text(dpd.get("drift_limit_class_verified") or dpd.get("drift_limit_class") or pb_pp.get("drift_limit_class")) or None
    physical = _m(summary.get("physical_scope"))
    etabs_version = (
        _text(prov.get("etabs_version")).strip()
        or _text(pf.get("etabs_version")).strip()
        or _text(summary.get("etabs_version")).strip()
        or None
    )
    pb_n = _num(pb_pp.get("n_live"))
    ms_n = _num(ms_details.get("live_factor"))
    n_live = pb_n if pb_n is not None else ms_n
    occupancy_class = (
        _text(pb_pp.get("occupancy_class")).strip()
        or _text(ms_details.get("occupancy_class")).strip()
        or None
    )
    if pb_n is not None:
        n_live_status = "VERIFIED_PROJECT_BASIS"
    elif ms_n is not None:
        n_live_status = "MODEL_MASS_SOURCE"
    else:
        n_live_status = "HOLD_N_LIVE_UNDECLARED"
    etabs_story_num = _num(topo_details.get("story_count"))
    etabs_story_count = int(etabs_story_num) if etabs_story_num is not None else None
    base_story = _text(topo_details.get("base_story")).strip() or ("Base" if etabs_story_count is not None else None)
    pb_dd = _text(pb_pp.get("DD") or pb_pp.get("dd_level")).strip()
    smap_dd_entry = _m(smap.get("DD"))
    smap_dd = _text(smap_dd_entry.get("value")).strip()
    smap_dd_origin = _text(smap_dd_entry.get("origin")).strip()
    if pb_dd:
        earthquake_level = pb_dd
        earthquake_level_origin = "ENGINEER_VERIFIED_INPUT"
    elif smap_dd and smap_dd_origin == "PROJECT_DEFAULT":
        earthquake_level = f"HOLD_DD_UNDECLARED (unverified default {smap_dd})"
        earthquake_level_origin = "PROJECT_DEFAULT"
    elif smap_dd:
        earthquake_level = smap_dd
        earthquake_level_origin = smap_dd_origin or "PROJECT_INPUT"
    else:
        earthquake_level = "HOLD_DD_UNDECLARED"
        earthquake_level_origin = "HOLD_DD_UNDECLARED"
    if earthquake_level_origin in ("HOLD_DD_UNDECLARED", "PROJECT_DEFAULT") or earthquake_level.startswith("HOLD_DD_UNDECLARED"):
        code_basis = "TBDY 2018 (DD: HOLD, DGT) + TS 500"
    else:
        code_basis = f"TBDY 2018 ({earthquake_level}, DGT) + TS 500"
    exec_mode = _text(summary.get("execution_mode") or prov.get("execution_mode")).strip()
    proj_ts = _text(summary.get("projection_generated_at_utc") or prov.get("projection_generated_at_utc")).strip()
    model_warn = _text(summary.get("model_filename_warning") or prov.get("model_filename_warning")).strip()
    return {
        "code_basis": code_basis,
        "performance_target": "Controlled Damage (KH)",
        "etabs_version": etabs_version,
        "captured_at_utc": _text(summary.get("captured_at_utc")).strip() or None,
        "project_basis_verified_at_utc": _text(pb.get("verified_at_utc")).strip() or None,
        **({"execution_mode": exec_mode} if exec_mode else {}),
        **({"projection_generated_at_utc": proj_ts} if proj_ts else {}),
        **({"model_filename_warning": model_warn} if model_warn else {}),
        "earthquake_level": earthquake_level,
        "earthquake_level_origin": earthquake_level_origin,
        "site_class": _m(smap.get("SiteClass")).get("value") or pb_pp.get("site_class"),
        "ss": _num(_m(smap.get("Ss")).get("value")) or _num(pb_pp.get("Ss")),
        "s1": _num(_m(smap.get("S1")).get("value")) or _num(pb_pp.get("S1")),
        "fs": _num(_m(smap.get("Fs")).get("value")),
        "f1": _num(_m(smap.get("F1")).get("value")),
        "sds": sds,
        "sd1": sd1,
        "ta_s": round(ta, 4) if ta is not None else None,
        "tb_s": round(tb, 4) if tb is not None else None,
        "tl_s": tl,
        "sae_dd2": sae_dd2,
        "sae_dd3": sae_dd3,
        "precision_disclosure": {
            "sds_exact": sds,
            "sd1_exact": sd1,
            "ta_exact_s": ta,
            "tb_exact_s": tb,
        },
        "dd3_lambda": lambda_dd3,
        "drift_limit_class": drift_limit_class,
        "dd3_lambda_status": "VERIFIED_DD3_LAMBDA" if lambda_dd3 is not None else "HOLD_DD3_LAMBDA_MISSING",
        "n_live": n_live,
        "occupancy_class": occupancy_class,
        "n_live_status": n_live_status,
        "project_basis_verified_by": pb_by or None,
        "bks": _m(smap.get("BKS")).get("value") or pb_pp.get("BKS"),
        "importance_i": _num(_m(smap.get("I")).get("value")) or _num(pb_pp.get("I")),
        "dts": _m(smap.get("DTS")).get("value") or pb_pp.get("DTS"),
        "hn_m": _num(_m(smap.get("HN")).get("value")) or _num(pb_pp.get("H_N")),
        "bys": _m(smap.get("BYS")).get("value") or pb_pp.get("BYS"),
        "damping_ratio": _num(_m(smap.get("DampRatio")).get("value")),
        "story_count": physical.get("story_count"),
        "etabs_story_count": etabs_story_count,
        "base_story": base_story,
        "engineering_release": _text(summary.get("engineering_release")) or "NOT_READY",
        "formal_compliance": _text(summary.get("formal_compliance")) or "NOT_PROVEN",
    }


def _build_r_selection_comparison(summary: Mapping[str, Any]) -> dict[str, Any]:
    smap = _seismic_map(summary)
    rx = _num(_m(smap.get("Rx")).get("value"))
    ry = _num(_m(smap.get("Ry")).get("value"))
    dx = _num(_m(smap.get("Dx")).get("value"))
    dy = _num(_m(smap.get("Dy")).get("value"))

    irr = _m(summary.get("irregularities"))
    b1 = _m(irr.get("b1"))
    eta_ci_min = _num(b1.get("eta_ci_min"))
    b1_status = _text(b1.get("status")) or "HOLD_B1_NOT_EVALUATED"

    alpha = _m(_m(summary.get("walls_and_joints")).get("wall_overturning_alpha_s"))
    alpha_rows = [_seq(r) for r in _seq(alpha.get("rows"))]
    parsed_pcts: list[float] = []
    alpha_class = "HOLD_ALPHA_S_UNRESOLVED"
    for row in alpha_rows:
        ax = _num(row[4] if len(row) > 4 else None)
        ay = _num(row[7] if len(row) > 7 else None)
        if ax is not None:
            parsed_pcts.append(ax)
        if ay is not None:
            parsed_pcts.append(ay)
        cls = _text(row[8] if len(row) > 8 else "").strip()
        if cls and cls != "—":
            alpha_class = cls
    alpha_closed = len(parsed_pcts) >= 2

    b1_reduced_rx: float | None = None
    b1_reduced_ry: float | None = None
    if eta_ci_min is not None and eta_ci_min < 0.60 - 1e-9:
        selected_status = "FAIL_B1_BELOW_0_60_SECTION_INCREASE_REQUIRED"
    elif eta_ci_min is not None and eta_ci_min < 0.80 - 1e-9:
        selected_status = "HOLD_B1_R_REDUCTION_REQUIRED"
        if rx is not None:
            b1_reduced_rx = round(1.25 * eta_ci_min * rx, 3)
        if ry is not None:
            b1_reduced_ry = round(1.25 * eta_ci_min * ry, 3)
    elif rx is None or ry is None:
        selected_status = "HOLD_ENTERED_R_MISSING"
    elif not alpha_closed or eta_ci_min is None:
        selected_status = "HOLD_ALPHA_S_OR_B1_UNCLOSED"
    else:
        selected_status = "RECONCILED_PENDING_ENGINEER_CONFIRMATION"

    return {
        "entered_rx": rx,
        "entered_ry": ry,
        "entered_dx": dx,
        "entered_dy": dy,
        "b1_eta_ci_min": eta_ci_min,
        "b1_status": b1_status,
        "b1_reduced_rx": b1_reduced_rx,
        "b1_reduced_ry": b1_reduced_ry,
        "alpha_s_closed": alpha_closed,
        "alpha_s_min_pct": min(parsed_pcts) if parsed_pcts else None,
        "alpha_s_max_pct": max(parsed_pcts) if parsed_pcts else None,
        "alpha_s_classification": alpha_class,
        "selected_r_status": selected_status,
    }


def _build_material_properties_ts500(summary: Mapping[str, Any]) -> dict[str, Any]:
    raw_materials = [_m(item) for item in _seq(_m(summary.get("seismic_and_modal")).get("materials"))]
    concrete_groups: dict[str, list[str]] = {}
    steel_rows: list[dict[str, Any]] = []
    for item in raw_materials:
        name = _text(item.get("material_name")).strip()
        mtype = _text(item.get("member_type")).strip()
        cnt = _int(item.get("member_count"))
        cls = _text(item.get("classification")).upper()
        if not name:
            continue
        if "NON_CONCRETE" in cls:
            steel_rows.append({
                "material_name": name,
                "member_type": mtype,
                "member_count": cnt,
                "table42_modifier": 1.00,
                "rc_design_scope": "EXCLUDED_NON_CONCRETE",
            })
        elif "CONCRETE" in cls:
            concrete_groups.setdefault(name, []).append(f"{mtype} ({cnt})")

    concrete_rows: list[dict[str, Any]] = []
    for name, groups in sorted(concrete_groups.items()):
        match = _CONCRETE_GRADE_RE.search(name)
        fck = float(int(match.group(1))) if match else None
        if fck is not None and fck > 0:
            gamma_c = 1.50
            fcd = round(fck / gamma_c, 2)
            fctk = round(0.35 * math.sqrt(fck), 3)
            fctd = round(fctk / gamma_c, 3)
            k1 = round(float(k1_factor(fck)), 3)
            ec_mpa = round(3250.0 * math.sqrt(fck) + 14000.0, 1)
            nu = 0.20
            g_mpa = round(ec_mpa / (2.0 * (1.0 + nu)), 1)
            concrete_rows.append({
                "material_name": name,
                "member_groups": ", ".join(groups),
                "fck_mpa": fck,
                "gamma_c": gamma_c,
                "fcd_mpa": fcd,
                "fctk_mpa": fctk,
                "fctd_mpa": fctd,
                "k1": k1,
                "ec_mpa": ec_mpa,
                "nu": nu,
                "g_mpa": g_mpa,
                "unit_weight_kn_m3": 25.0,
                "tbdy_c25_compliant": fck >= 25.0,
            })
        else:
            concrete_rows.append({
                "material_name": name,
                "member_groups": ", ".join(groups),
                "fck_mpa": None,
                "gamma_c": 1.50,
                "fcd_mpa": None,
                "fctk_mpa": None,
                "fctd_mpa": None,
                "k1": None,
                "ec_mpa": None,
                "nu": 0.20,
                "g_mpa": None,
                "unit_weight_kn_m3": 25.0,
                "tbdy_c25_compliant": None,
            })

    rebar_ref = {
        "gamma_s": 1.15,
        "es_mpa": 200000.0,
        "basis": "TS 500 §6.2 (design yield fyd = fyk / 1.15 per member schedule)",
    }
    return {
        "concrete_grades": concrete_rows,
        "non_concrete_materials": steel_rows,
        "rebar_reference": rebar_ref,
    }


def _build_table42_full_matrix(summary: Mapping[str, Any]) -> list[dict[str, Any]]:
    stiff = _preflight_check_details(summary, "cracked_section_modifiers")
    pb_pp, pb_by = _verified_project_basis_params(summary)
    has_basement_decl = pb_pp.get("has_rigid_basement")
    has_coupling_decl = pb_pp.get("has_coupling_beams")
    t42 = _m(_m(summary.get("seismic_and_modal")).get("table42_modifiers"))
    beam_secs = [_m(b) for b in _seq(t42.get("beam_sections"))]
    beam_total = len(beam_secs)
    beam_ok = sum(1 for b in beam_secs if b.get("compliant") is True)
    mixed_cb = _seq(stiff.get("mixed_coupling_beam_sections"))
    cb_checked = _int(stiff.get("coupling_beam_sections_checked"))
    cb_ok = stiff.get("all_coupling_beams_match_0_15")
    col_ok = stiff.get("all_columns_match_0_70")
    area_audited = stiff.get("wall_slab_modifiers_audited") is True
    area_ok = stiff.get("all_area_properties_match_table_4_2") is True
    area_n = _int(stiff.get("area_properties_checked"))
    bwall_audited = stiff.get("basement_wall_modifiers_audited") is True
    bwall_ok = stiff.get("all_basement_walls_match_table_4_2") is True

    def _area_row(key: str, en: str, tr: str, ax_bend: str, shear: str, is_basement: bool = False) -> dict[str, Any]:
        if is_basement:
            if has_basement_decl is False and not bwall_audited:
                obs = f"Not applicable (engineer confirmed no rigid basement walls: {pb_by or 'project_basis'})"
                st = "NOT_APPLICABLE_NO_BASEMENT"
            elif bwall_audited and bwall_ok:
                obs, st = f"Verified ({area_n} area properties)", "VERIFIED_FROM_AUDIT"
            elif bwall_audited:
                obs, st = "Table 4.2 mismatch in sealed audit", "NON_COMPLIANT"
            elif area_audited and area_ok:
                obs, st = f"Generic area audit passed ({area_n}); basement-wall distinction unverified", "HOLD_BASEMENT_ROLE_UNVERIFIED"
            else:
                obs, st = "Pending ETABS .e2k / property audit", "HOLD_E2K_VERIFICATION_PENDING"
        else:
            if area_audited and area_ok:
                obs, st = f"Verified from sealed area-property audit ({area_n} properties)", "VERIFIED_FROM_AUDIT"
            elif area_audited:
                obs, st = f"Non-compliant area property in sealed audit ({area_n} properties)", "NON_COMPLIANT"
            else:
                obs, st = "Pending ETABS .e2k / property audit", "HOLD_E2K_VERIFICATION_PENDING"
        return {
            "key": key,
            "family_en": en,
            "family_tr": tr,
            "axial_or_bending_target": ax_bend,
            "shear_target": shear,
            "observed": obs,
            "status": st,
        }

    if mixed_cb:
        cb_obs = f"Non-compliant mixed sections ({', '.join(_text(s) for s in mixed_cb)})"
        cb_st = "NON_COMPLIANT"
    elif cb_ok is True and cb_checked > 0:
        cb_obs = f"0.15 verified ({cb_checked} coupling beam sections)"
        cb_st = "VERIFIED_FROM_AUDIT"
    elif cb_ok is False:
        cb_obs = "Coupling beam I2/I3 != 0.15 in sealed audit"
        cb_st = "NON_COMPLIANT"
    elif (
        has_coupling_decl is False
        or _text(stiff.get("coupling_beam_role")).strip().lower() == "none"
        or _text(_m(_m(summary.get("beams")).get("coupling_beams")).get("outcome")).strip() == "NOT_APPLICABLE_NO_COUPLING_BEAMS"
    ):
        cb_obs = f"Not applicable (engineer confirmed no coupling beams: {pb_by or 'coupling_beam_role=none'})"
        cb_st = "NOT_APPLICABLE_NO_COUPLING_BEAMS"
    else:
        cb_obs = "No dedicated coupling-beam section verified"
        cb_st = "HOLD_COUPLING_ROLE_UNVERIFIED"

    if beam_total > 0:
        bm_obs = f"{beam_ok}/{beam_total} sections at 0.35"
        bm_st = "VERIFIED_FROM_AUDIT" if beam_ok == beam_total and not mixed_cb else "NON_COMPLIANT"
    else:
        bm_obs = "Pending ETABS .e2k beam section audit"
        bm_st = "HOLD_E2K_VERIFICATION_PENDING"

    if col_ok is True:
        col_obs, col_st = "0.70 verified from sealed Table 4.2 audit", "VERIFIED_FROM_AUDIT"
    elif col_ok is False:
        col_obs, col_st = "Column I2/I3 != 0.70 in sealed audit", "NON_COMPLIANT"
    else:
        col_obs, col_st = "Pending ETABS .e2k column audit", "HOLD_E2K_VERIFICATION_PENDING"

    return [
        _area_row("wall_in_plane", "Shear Wall (In-Plane f11/f22/f12)", "Perde (Düzlem İçi f11/f22/f12)", "0.50", "0.50"),
        _area_row("wall_out_of_plane", "Shear Wall (Out-of-Plane m11/m22/m12)", "Perde (Düzlem Dışı m11/m22/m12)", "0.25", "1.00"),
        _area_row("basement_wall_in_plane", "Basement Wall (In-Plane f11/f22/f12)", "Bodrum Perdesi (Düzlem İçi)", "0.80", "0.50", is_basement=True),
        _area_row("basement_wall_out_of_plane", "Basement Wall (Out-of-Plane m11/m22/m12)", "Bodrum Perdesi (Düzlem Dışı)", "0.50", "1.00", is_basement=True),
        _area_row("slab_in_plane", "Slab (In-Plane f11/f22/f12)", "Döşeme (Düzlem İçi f11/f22/f12)", "0.25", "0.25"),
        _area_row("slab_out_of_plane", "Slab (Out-of-Plane m11/m22/m12)", "Döşeme (Düzlem Dışı m11/m22/m12)", "0.25", "1.00"),
        {
            "key": "coupling_beam",
            "family_en": "Coupling Beam (Bending I2/I3)",
            "family_tr": "Bağ Kirişi (Eğilme I2/I3)",
            "axial_or_bending_target": "0.15",
            "shear_target": "1.00",
            "observed": cb_obs,
            "status": cb_st,
        },
        {
            "key": "frame_beam",
            "family_en": "Frame Beam (Bending I2/I3)",
            "family_tr": "Çerçeve Kirişi (Eğilme I2/I3)",
            "axial_or_bending_target": "0.35",
            "shear_target": "1.00",
            "observed": bm_obs,
            "status": bm_st,
        },
        {
            "key": "column",
            "family_en": "Column (Bending I2/I3)",
            "family_tr": "Kolon (Eğilme I2/I3)",
            "axial_or_bending_target": "0.70",
            "shear_target": "1.00",
            "observed": col_obs,
            "status": col_st,
        },
    ]


_BASEMENT_STORY_RE = re.compile(r"(?:bodrum|basement|bsmt|^-\d|^b\d+(?:\b|_))", re.IGNORECASE)
_NON_SEISMIC_A1_RE = re.compile(r"(?:^|[^a-z0-9])(dead|live|grav[a-z0-9_]*|lc_dl|lc_ll|dl|ll|selfweight)(?:$|[^a-z0-9])", re.IGNORECASE)


def _dedup_preserve(items: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for raw in items:
        s = _text(raw).strip()
        if s and s not in seen:
            seen.add(s)
            out.append(s)
    return out


def _build_model_load_role_map(summary: Mapping[str, Any]) -> dict[str, Any]:
    """Extract the model's own load-case and two-stage basement role map from sealed fields."""
    pf = _m(summary.get("preflight_model_audit"))
    profile_id = _text(pf.get("profile_id")).strip() or None
    modal_details = (
        _preflight_check_details(summary, "modal_mass_participation")
        or _preflight_check_details(summary, "modal_mass_95_percent")
    )
    ms_details = _preflight_check_details(summary, "mass_source_and_weight")
    spec_details = _preflight_check_details(summary, "spectrum_axis_and_scaling")
    combo_details = (
        _preflight_check_details(summary, "combination_book")
        or _preflight_check_details(summary, "combination_coefficients")
    )
    sm = _m(summary.get("seismic_and_modal"))
    modal_sec = _m(sm.get("modal"))
    gb = _m(summary.get("global_behavior"))
    mbs = _m(gb.get("modal_base_shear_scaling"))
    dpd = _m(gb.get("drifts_periods_diaphragm"))

    # Analysis stage mode
    by_case = _m(modal_details.get("by_case"))
    has_two_stage_modal = (
        modal_details.get("two_stage") is True
        or bool(modal_details.get("lower_case") or modal_details.get("upper_case"))
        or (isinstance(modal_details.get("upper"), Mapping) and isinstance(modal_details.get("basement"), Mapping))
        or ("two_stage_basement_verified" in modal_details and (len(by_case) >= 2 or bool(modal_details.get("upper"))))
        or len(by_case) >= 2
        or bool(_seq(combo_details.get("two_stage_coefficient_audits")))
        or len(_seq(spec_details.get("discovered_spectrum_pairs"))) >= 2
    )
    if has_two_stage_modal:
        stage_mode = "TWO_STAGE_BASEMENT_AND_UPPER"
    elif modal_details or _seq(modal_sec.get("rows")) or _text(modal_sec.get("note")).strip():
        stage_mode = "SINGLE_STAGE"
    else:
        stage_mode = "UNDECLARED"

    # Mass source names / live_factor
    mass_names: list[str] = []
    for item in _seq(ms_details.get("mass_source_names")):
        mass_names.append(_text(item))
    if _text(ms_details.get("mass_source_name")).strip():
        mass_names.append(_text(ms_details.get("mass_source_name")))
    for pat_k, pat_v in sorted(_m(ms_details.get("mass_source_multipliers")).items()):
        mass_names.append(f"{pat_k}={pat_v}")
    if not _m(ms_details.get("mass_source_multipliers")):
        for pat_k, pat_v in sorted(_m(ms_details.get("live_pattern_factors")).items()):
            mass_names.append(f"{pat_k}={pat_v}")
    live_f = _num(ms_details.get("live_factor"))
    if live_f is not None:
        mass_names.append(f"live_factor={live_f:g}")
    mass_source_names = _dedup_preserve(mass_names)

    # Modal cases
    m_cases: list[str] = []
    for k in ("lower_case", "upper_case", "case"):
        if _text(modal_details.get(k)).strip():
            m_cases.append(_text(modal_details.get(k)))
    for item in _seq(modal_details.get("modal_cases")):
        m_cases.append(_text(item))
    for k in sorted(by_case.keys()):
        m_cases.append(_text(k))
    for stage_key in ("upper", "basement"):
        st_m = _m(modal_details.get(stage_key))
        if st_m:
            m_cases.append(_text(st_m.get("case") or stage_key))
    if _text(modal_sec.get("case")).strip():
        m_cases.append(_text(modal_sec.get("case")))
    modal_note = _text(modal_sec.get("note"))
    m_note = re.search(r"\bCase\s+([A-Za-z0-9_.-]+)", modal_note)
    if m_note:
        m_cases.append(m_note.group(1))
    for p_row in _seq(_m(dpd.get("period_table")).get("rows")):
        pr = _seq(p_row)
        if len(pr) > 1 and _text(pr[1]).strip() not in ("", "—"):
            m_cases.append(_text(pr[1]))
    modal_cases = _dedup_preserve(m_cases)

    # Spectrum cases
    s_cases: list[str] = []
    curves = _m(spec_details.get("spectrum_curves"))
    exp_axes = _m(spec_details.get("expected_axes"))
    for cname, axis in sorted(exp_axes.items()):
        c_info = _m(curves.get(cname))
        fn = _text(c_info.get("function") or c_info.get("function_name")).strip()
        s_cases.append(f"{cname} [{axis}, {fn}]" if fn else f"{cname} [{axis}]")
    if not exp_axes:
        for pair in _seq(spec_details.get("discovered_spectrum_pairs")):
            pm = _m(pair)
            if _text(pm.get("spectrum_x")).strip():
                s_cases.append(f"{pm['spectrum_x']} [U1]")
            if _text(pm.get("spectrum_y")).strip():
                s_cases.append(f"{pm['spectrum_y']} [U2]")
        for k, axis in (("discovered_u1_case", "U1"), ("discovered_u2_case", "U2")):
            if _text(spec_details.get(k)).strip():
                s_cases.append(f"{spec_details[k]} [{axis}]")
    for d in _seq(mbs.get("directions")):
        dm = _m(d)
        mc = _text(dm.get("modal_case")).strip()
        ax = _text(dm.get("axis")).strip()
        if mc and not any(mc in existing for existing in s_cases):
            s_cases.append(f"{mc} [{ax}]" if ax else mc)
    if not s_cases:
        for p in _seq(sm.get("seismic_params")):
            pm = _m(p)
            basis = _text(pm.get("basis")).strip()
            if basis and _text(pm.get("key")) in ("SDS", "SD1", "Rx", "Ry"):
                s_cases.append(basis)
    spectrum_cases = _dedup_preserve(s_cases)

    # Equivalent static cases
    eq_cases: list[str] = []
    for d in _seq(mbs.get("directions")):
        sc = _text(_m(d).get("static_case")).strip()
        if sc:
            eq_cases.append(sc)
    for p_row in _seq(_m(dpd.get("period_table")).get("rows")):
        pr = _seq(p_row)
        if len(pr) > 9 and _text(pr[9]).strip() not in ("", "—"):
            eq_cases.append(_text(pr[9]))
    equivalent_static_cases = _dedup_preserve(eq_cases)

    # Combination families & 100/30 audit summary
    avail_groups = [_text(g) for g in _seq(combo_details.get("available_groups")) if _text(g).strip()]
    coeff_audit = _m(combo_details.get("coefficient_100_30_audit")) or _m(combo_details.get("orthogonal_audit"))
    two_stage_audits = [_m(a) for a in _seq(combo_details.get("two_stage_coefficient_audits"))]
    if two_stage_audits:
        eval_combos = sum(_int(a.get("evaluated_seismic_combos")) for a in two_stage_audits)
        exact_100_30 = sum(_int(a.get("exact_100_30_count")) for a in two_stage_audits)
        combo_status = ", ".join(sorted({_text(a.get("status")) for a in two_stage_audits if _text(a.get("status"))})) or "EVALUATED"
    else:
        eval_combos = _int(combo_details.get("evaluated_seismic_combos") or coeff_audit.get("evaluated_seismic_combos"))
        exact_100_30 = _int(coeff_audit.get("exact_100_30_count"))
        combo_status = _text(coeff_audit.get("status")) or ("CONFIGURED" if avail_groups else "UNDECLARED")
    if combo_details:
        parts: list[str] = []
        if avail_groups:
            parts.append(f"groups=[{', '.join(avail_groups)}]")
        if eval_combos > 0 or exact_100_30 > 0:
            parts.append(f"seismic_combos={eval_combos} · exact_100_30={exact_100_30}")
        if combo_status and combo_status != "UNDECLARED":
            parts.append(combo_status)
        combo_summary = " · ".join(parts) if parts else "—"
    else:
        combo_summary = "—"

    # A1 torsion observed load cases
    a1_items = _seq(_m(_m(summary.get("irregularities")).get("a1")).get("items"))
    a1_cases = sorted({
        _text(_m(it).get("source_case")).strip()
        for it in a1_items
        if _text(_m(it).get("source_case")).strip()
    })
    a1_non_seismic = any(bool(_NON_SEISMIC_A1_RE.search(c)) for c in a1_cases)

    return {
        "profile_id": profile_id,
        "analysis_stage_mode": stage_mode,
        "mass_source_names": mass_source_names,
        "modal_cases": modal_cases,
        "spectrum_cases": spectrum_cases,
        "equivalent_static_cases": equivalent_static_cases,
        "combination_families": {
            "available_groups": avail_groups,
            "evaluated_seismic_combos": eval_combos,
            "exact_100_30_count": exact_100_30,
            "status": combo_status,
            "summary": combo_summary,
        },
        "a1_torsion_cases": a1_cases,
        "a1_non_seismic_case_flagged": a1_non_seismic,
    }


def _build_theta_basement_inclusion(summary: Mapping[str, Any], pb_pp: Mapping[str, Any]) -> dict[str, Any]:
    """Disclose honestly whether rigid basement storeys are included in the theta_II table."""
    theta_rows = _seq(_m(_m(summary.get("global_behavior")).get("storey_theta")).get("rows"))
    theta_stories = _dedup_preserve([_text(_seq(r)[0]) for r in theta_rows if _seq(r)])
    phys_stories = _dedup_preserve([
        _text(_m(s).get("story"))
        for s in _seq(_m(summary.get("physical_scope")).get("stories"))
    ])
    raw_has_basement = pb_pp.get("has_rigid_basement") if "has_rigid_basement" in pb_pp else None
    has_rigid_basement = raw_has_basement if isinstance(raw_has_basement, bool) else None
    if has_rigid_basement is False:
        status = "NO_RIGID_BASEMENT_DECLARED"
    elif has_rigid_basement is None:
        status = "BASEMENT_INCLUSION_UNDECLARED"
    elif any(_BASEMENT_STORY_RE.search(st) for st in theta_stories):
        status = "BASEMENT_INCLUDED_IN_THETA_TABLE"
    else:
        status = "BASEMENT_DECLARED_CHECK_SEPARATE_STORY_LIST"
    return {
        "status": status,
        "has_rigid_basement_declared": has_rigid_basement,
        "theta_stories": theta_stories,
        "physical_story_count": len(phys_stories),
    }


_B3_CONTINUOUS_STATUSES = frozenset((
    "direct column",
    "direct wall",
    "supported wall junction",
    "continuous",
    "no discontinuity",
))
_B3_UNVERIFIED_TOKENS = ("unverified", "unresolved", "hold", "incomplete", "not_proven", "pending")


def _classify_b3_rows(b3: Mapping[str, Any]) -> tuple[bool, bool]:
    """Return (has_proven_b3_discontinuity, b3_inventory_complete) without false B3=True."""
    b3_rows = [_seq(r) for r in _seq(b3.get("rows"))]
    b3_note = _text(b3.get("note")).strip().lower()
    has_b3 = False
    has_unverified = False
    for r in b3_rows:
        if not r:
            continue
        if len(r) >= 8:
            geom_status = _text(r[7]).strip()
            direct_recv = _text(r[5]).strip()
        else:
            geom_status = _text(r[-1]).strip()
            direct_recv = ""
        geom_low = geom_status.lower()
        row_low = " ".join(_text(c).strip().lower() for c in r)
        if geom_low in _B3_CONTINUOUS_STATUSES or any(st in row_low for st in ("direct column", "direct wall", "supported wall junction")):
            continue
        if (
            any(tok in geom_low for tok in _B3_UNVERIFIED_TOKENS)
            or (not geom_low and any(tok in row_low for tok in _B3_UNVERIFIED_TOKENS))
            or (direct_recv.lower() == "unverified" and geom_low not in _B3_CONTINUOUS_STATUSES)
        ):
            has_unverified = True
            continue
        if geom_low or "discontinuity" in row_low or "3.6.2.4" in row_low:
            has_b3 = True
    inventory_complete = bool(b3_rows) and not has_unverified and ("incomplete" not in b3_note)
    return has_b3, inventory_complete


def _build_gamma_e_reconciliation(summary: Mapping[str, Any]) -> dict[str, Any]:
    pb_pp, _pb_by = _verified_project_basis_params(summary)
    irr = _m(summary.get("irregularities"))
    a1 = _m(irr.get("a1"))
    b1 = _m(irr.get("b1"))
    b2 = _m(irr.get("b2"))
    b3 = _m(irr.get("b3"))
    a2 = _m(irr.get("a2"))
    a3 = _m(irr.get("a3"))
    eta_bi_max = _num(a1.get("max_eta_bi"))
    eta_ci_min = _num(b1.get("eta_ci_min"))
    has_b2 = _int(b2.get("threshold_exceeded_comparisons")) > 0
    has_b3, b3_inventory_complete = _classify_b3_rows(b3)
    a2_status = " ".join(_text(c) for r in _seq(irr.get("summary_rows")) for c in _seq(r) if _text(_seq(r)[0]) == "A2").upper()
    a2_a3_reviewed = pb_pp.get("a2_a3_reviewed") is True
    has_a2 = (pb_pp.get("a2_present") is True) if a2_a3_reviewed else ("GÖZLEN" in a2_status or "EXCEED" in a2_status)
    a3_rows = _seq(a3.get("rows"))
    has_a3 = (pb_pp.get("a3_present") is True) if a2_a3_reviewed else (len(a3_rows) > 0 and any("EXCEED" in _text(r).upper() or "GÖZLEN" in _text(r).upper() for r in a3_rows))
    a2_hold = False if a2_a3_reviewed else ("HOLD" in a2_status or not _seq(a2.get("rows")))

    mbs = _m(_m(summary.get("global_behavior")).get("modal_base_shear_scaling"))
    obs_gamma_e = _num(mbs.get("governing_gamma_e"))
    ge = evaluate_gamma_e_requirement(
        {
            "eta_bi_max": eta_bi_max,
            "eta_ci_min": eta_ci_min,
            "b2": has_b2,
            "b3": has_b3,
            "a2": has_a2,
            "a3": has_a3,
        },
        observed_gamma_e=obs_gamma_e,
    )
    req_gamma_e = ge["required_gamma_e"]
    basis = ge["basis"]
    reason = ge["reason"]
    ge_status = ge["status"]
    if not b3_inventory_complete and (req_gamma_e is None or req_gamma_e < 0.90):
        req_gamma_e = 0.90
        basis = f"{basis} · CONSERVATIVE_B3_INVENTORY_INCOMPLETE"
        if obs_gamma_e is not None and obs_gamma_e < 0.90 - 1e-6:
            ge_status = "FAIL"
            reason = "TBDY_4_8_4_1_GAMMA_E_BELOW_0_90_INCOMPLETE_INVENTORY"
        elif obs_gamma_e is not None:
            ge_status = "PASS"
            reason = None
    if obs_gamma_e is None:
        recon_status = "HOLD_V08_BETA_AND_GAMMA_E_MISSING"
    elif ge_status == "FAIL":
        recon_status = "FAIL_GAMMA_E_TOO_LOW"
    elif ge_status == "HOLD":
        recon_status = "HOLD_GAMMA_E_ENGINEER_CONFIRMATION"
    else:
        recon_status = "RECONCILED_CONSERVATIVE"
    return {
        "required_gamma_e": req_gamma_e,
        "observed_gamma_e": obs_gamma_e,
        "basis": basis,
        "reason": reason,
        "flags": ge["flags"],
        "inventory_complete": b3_inventory_complete,
        "a2_input_held": a2_hold,
        "status": recon_status,
        "beta_x": _num(mbs.get("beta_x")),
        "beta_y": _num(mbs.get("beta_y")),
        "theta_ii_vs_q_sway_separate": True,
        "theta_basement_inclusion": _build_theta_basement_inclusion(summary, pb_pp),
    }


_POSITIVE_EXECUTIVE_STATUSES = frozenset((
    "PASS",
    "OK",
    "WITHIN_LIMIT",
    "WITHIN_EVALUATED_SCOPE",
    "EVALUATED",
    "VERIFIED_FROM_AUDIT",
))


def _eval_c02_modal_mass(
    summary: Mapping[str, Any],
    modal_pf: Mapping[str, Any],
) -> tuple[int, int, int, int, str, str]:
    """Evaluate C02 modal mass participation >= 95% without trusting bare mode counts."""
    modal_sec = _m(_m(summary.get("seismic_and_modal")).get("modal"))
    modal_modes = _int(modal_sec.get("total_modes"))
    pf_status = _text(modal_pf.get("status")).strip().upper()
    pf_det = _m(modal_pf.get("details"))
    pf_reasons = [_text(r).strip() for r in _seq(modal_pf.get("reasons")) if _text(r).strip()]

    def _norm_ratio(val: Any) -> float | None:
        num = _num(val)
        if num is None or num < 0:
            return None
        return num / 100.0 if (num > 1.0 and num <= 100.0) else num

    observed_pairs: list[tuple[str, float, float]] = []
    by_case = _m(pf_det.get("by_case"))
    if by_case:
        for cname, raw_pair in sorted(by_case.items()):
            pm = _m(raw_pair)
            ux = _norm_ratio(pm.get("ux_cumulative"))
            uy = _norm_ratio(pm.get("uy_cumulative"))
            if ux is not None and uy is not None:
                observed_pairs.append((_text(cname), ux, uy))
    elif isinstance(pf_det.get("upper"), Mapping) and isinstance(pf_det.get("basement"), Mapping):
        for stage_lbl in ("upper", "basement"):
            pm = _m(pf_det.get(stage_lbl))
            ux = _norm_ratio(pm.get("ux_cumulative"))
            uy = _norm_ratio(pm.get("uy_cumulative"))
            if ux is not None and uy is not None:
                observed_pairs.append((stage_lbl, ux, uy))
    else:
        ux = _norm_ratio(pf_det.get("ux_cumulative"))
        uy = _norm_ratio(pf_det.get("uy_cumulative"))
        if ux is not None and uy is not None:
            observed_pairs.append(("modal", ux, uy))

    if not observed_pairs:
        modal_rows = [_seq(r) for r in _seq(modal_sec.get("rows"))]
        max_ux: float | None = None
        max_uy: float | None = None
        for r in modal_rows:
            if len(r) >= 5:
                ux_p = _num(r[3])
                uy_p = _num(r[4])
                if ux_p is not None:
                    ux_r = ux_p / 100.0 if ux_p > 1.0 else ux_p
                    max_ux = ux_r if max_ux is None else max(max_ux, ux_r)
                if uy_p is not None:
                    uy_r = uy_p / 100.0 if uy_p > 1.0 else uy_p
                    max_uy = uy_r if max_uy is None else max(max_uy, uy_r)
        if max_ux is not None and max_uy is not None:
            observed_pairs.append(("modal_table", max_ux, max_uy))

    pairs_below = sum(1 for _, ux, uy in observed_pairs if ux < 0.95 - 1e-9 or uy < 0.95 - 1e-9)
    pair_notes = [
        f"{lbl}: SumUX={ux * 100:.1f}%, SumUY={uy * 100:.1f}%"
        if lbl != "modal" and lbl != "modal_table"
        else f"SumUX={ux * 100:.1f}%, SumUY={uy * 100:.1f}%"
        for lbl, ux, uy in observed_pairs
    ]
    ratio_summary = "; ".join(pair_notes) if pair_notes else "SumUX/SumUY missing"
    evaluated = modal_modes if modal_modes > 0 else len(observed_pairs)
    expected = max(modal_modes, len(observed_pairs), 1) if (modal_modes > 0 or observed_pairs) else 0

    if pairs_below > 0:
        c02_st = "EXCEEDANCE"
        c02_exc = pairs_below
        c02_held = 0
    elif pf_status == "FAIL":
        is_below_reason = any("BELOW_95" in rs for rs in pf_reasons)
        c02_st = "EXCEEDANCE" if is_below_reason else "HOLD_PARTIAL_AUDIT"
        c02_exc = 1 if is_below_reason else 0
        c02_held = 0 if is_below_reason else 1
    elif not observed_pairs:
        c02_st = "HOLD_PARTIAL_AUDIT" if (modal_modes > 0 or modal_pf) else "HOLD_MISSING_INPUT"
        c02_exc = 0
        c02_held = 1
    elif pf_status == "PASS":
        c02_st = "PASS"
        c02_exc = 0
        c02_held = 0
    elif pf_status in ("HOLD", ""):
        c02_st = "HOLD_PARTIAL_AUDIT" if pf_status == "" else "HOLD_MISSING_INPUT"
        c02_exc = 0
        c02_held = 1
    else:
        c02_st = pf_status
        c02_exc = 0
        c02_held = 1

    note = f"{modal_modes} modes captured; {ratio_summary}"
    if pf_reasons and c02_st != "PASS":
        note += f" ({', '.join(pf_reasons[:2])})"
    return evaluated, expected, c02_exc, c02_held, c02_st, note


def _build_executive_control_gates(
    summary: Mapping[str, Any],
    table42_matrix: Sequence[Mapping[str, Any]],
    gamma_e: Mapping[str, Any],
) -> list[dict[str, Any]]:
    pf = _m(summary.get("preflight_model_audit"))
    gb = _m(summary.get("global_behavior"))
    dpd = _m(gb.get("drifts_periods_diaphragm"))
    mbs = _m(gb.get("modal_base_shear_scaling"))
    irr = _m(summary.get("irregularities"))
    cols = _m(summary.get("columns"))
    beams = _m(summary.get("beams"))
    coupling = _m(beams.get("coupling_beams"))
    wj = _m(summary.get("walls_and_joints"))
    ws = _m(wj.get("wall_sections_summary"))
    js = _m(summary.get("joints_and_scwb"))
    ss = _m(summary.get("slabs_and_supports"))
    sf = _m(ss.get("slab_flexure"))
    ssls = _m(ss.get("slab_serviceability"))
    mf = _m(ss.get("mat_foundation"))

    def _row(
        code: str,
        en: str,
        tr: str,
        clause: str,
        evaluated: int,
        expected: int,
        exceedances: int,
        held: int,
        status: str,
        note: str,
    ) -> dict[str, Any]:
        safe_status = status
        if expected <= 0 or evaluated <= 0:
            if safe_status.strip().upper() in _POSITIVE_EXECUTIVE_STATUSES:
                safe_status = "HOLD_ZERO_DENOMINATOR"
        return {
            "code": code,
            "control_en": en,
            "control_tr": tr,
            "clause": clause,
            "evaluated": evaluated,
            "expected": expected,
            "exceedances": exceedances,
            "held": held,
            "status": safe_status,
            "note": note,
        }

    pb_pp, pb_by = _verified_project_basis_params(summary)
    t42_verified = sum(1 for r in table42_matrix if r.get("status") in ("VERIFIED_FROM_AUDIT", "NOT_APPLICABLE_NO_BASEMENT", "NOT_APPLICABLE_NO_COUPLING_BEAMS"))
    t42_bad = sum(1 for r in table42_matrix if r.get("status") == "NON_COMPLIANT")
    t42_hold = sum(1 for r in table42_matrix if str(r.get("status", "")).startswith("HOLD"))
    t42_st = "NON_COMPLIANT" if t42_bad > 0 else ("HOLD_PARTIAL_AUDIT" if t42_hold > 0 else "VERIFIED_FROM_AUDIT")

    modal_pf = next(
        (
            _m(c)
            for c in _seq(pf.get("checks"))
            if _text(_m(c).get("id") or _m(c).get("check_id")) in ("modal_mass_participation", "modal_mass_95_percent")
        ),
        {},
    )
    c02_eval, c02_exp, c02_exc, c02_held, c02_st, c02_note = _eval_c02_modal_mass(summary, modal_pf)

    spec_details = _preflight_check_details(summary, "spectrum_axis_and_scaling")
    pf_bx = _num(spec_details.get("beta_x"))
    pf_by = _num(spec_details.get("beta_y"))
    beta_eval = _int(mbs.get("evaluated_directions"))
    beta_st = _text(mbs.get("status")) if beta_eval >= 2 else "HOLD_MISSING_INPUT"
    c03_note = f"γE obs={_fmt(gamma_e.get('observed_gamma_e'), 2)}, req={_fmt(gamma_e.get('required_gamma_e'), 2)}"
    if beta_st == "HOLD_MISSING_INPUT" and (pf_bx is not None or pf_by is not None):
        bx_s = f"{pf_bx:g}" if pf_bx is not None else "—"
        by_s = f"{pf_by:g}" if pf_by is not None else "—"
        c03_note += (
            f"; Preflight observed beta_x={bx_s}, beta_y={by_s} (diagnostic read only); "
            "pipeline V08 requires sealed equivalent-static-source binding -> HOLD_MISSING_INPUT (binding)."
        )

    irr_summary = _seq(irr.get("summary_rows"))
    a2_a3_reviewed = pb_pp.get("a2_a3_reviewed") is True
    irr_obs = sum(
        1 for r in irr_summary
        if "GÖZLEN" in _text(_seq(r)[3] if len(_seq(r)) > 3 else "").upper()
        and not (a2_a3_reviewed and _text(_seq(r)[0]) in ("A2", "A3"))
    )
    irr_hold = sum(
        1 for r in irr_summary
        if "HOLD" in _text(_seq(r)[3] if len(_seq(r)) > 3 else "").upper()
        and not (a2_a3_reviewed and _text(_seq(r)[0]) in ("A2", "A3"))
    )
    if a2_a3_reviewed:
        if pb_pp.get("a2_present") is True:
            irr_obs += 1
        if pb_pp.get("a3_present") is True:
            irr_obs += 1
    irr_st = "IRREGULARITIES_PRESENT_HOLD" if (irr_obs > 0 and irr_hold > 0) else ("IRREGULARITIES_PRESENT" if irr_obs > 0 else ("HOLD_MISSING_INPUT" if irr_hold > 0 else "EVALUATED"))

    drift_sum = _m(gb.get("drift_summary"))
    drift_eval = _int(drift_sum.get("evaluated_count"))
    drift_exp = _int(drift_sum.get("expected_count"))
    drift_rows = [_m(r) for r in _seq(dpd.get("drift_rows"))]
    lam_val = _num(dpd.get("lambda_drift_verified")) or _num(pb_pp.get("lambda_drift")) or _num(dpd.get("lambda_dd3"))
    drift_lim_cls = _text(dpd.get("drift_limit_class_verified") or dpd.get("drift_limit_class") or pb_pp.get("drift_limit_class")) or "0.008"
    drift_lim_num = 0.016 if drift_lim_cls == "0.016" else 0.008
    if lam_val is not None:
        scaled_vals = [
            _num(r.get("effective_drift_ratio")) * lam_val
            for r in drift_rows
            if _num(r.get("effective_drift_ratio")) is not None
        ]
        drift_exc = sum(1 for v in scaled_vals if v > drift_lim_num)
        max_scaled = max(scaled_vals) if scaled_vals else None
        unscaled_exc = sum(1 for r in drift_rows if (_num(r.get("ratio_0008")) or 0.0) > 1.0)
        drift_st = "EXCEEDANCE" if drift_exc > 0 else "WITHIN_EVALUATED_SCOPE"
        drift_note = f"DD-3 λ={lam_val:.3f} (limit {drift_lim_cls}, verified{f' by {pb_by}' if pb_by else ''})"
        gate_eval = evaluate_release_gate(summary)
        g4 = next(
            (
                _m(g)
                for g in _seq(gate_eval.get("gates"))
                if _text(_m(g).get("id")) == "G4_GLOBAL_SEISMIC_STABILITY"
            ),
            {},
        )
        g4_status = _text(g4.get("status")).upper()
        if g4_status == "FAIL":
            drift_st = "FAIL_G4_BINDING"
            g4_drift_exc = 0
            for raw_reason in _seq(g4.get("reasons")):
                rs_text = _text(raw_reason).strip()
                for prefix in (
                    "STORY_DRIFT_EXCEEDANCE:",
                    "SOURCE_SCENARIO_EFFECTIVE_DRIFT_RATIO_ABOVE_0_008:",
                ):
                    if rs_text.startswith(prefix):
                        m_cnt = re.match(r"(\d+)", rs_text[len(prefix):].strip())
                        if m_cnt:
                            g4_drift_exc = max(g4_drift_exc, int(m_cnt.group(1)))
            if drift_exc == 0 and max_scaled is not None:
                drift_note += (
                    f"; λ-scaled max={max_scaled:.6f} <= {drift_lim_cls} (0 scaled exc), "
                    f"while G4 pre-check flags {max(unscaled_exc, g4_drift_exc or 1)} unscaled (R/I)·Δ/h > 0.008"
                )
            drift_exc = max(drift_exc, g4_drift_exc or 1)
        if g4_status in ("FAIL", "HOLD"):
            g4_reasons = [display_release_gate_reason(rs, summary) for rs in _seq(g4.get("reasons"))]
            reason_hint = f" [G4={g4_status}: {', '.join(g4_reasons[:2])}]" if g4_reasons else f" [G4={g4_status}]"
            if pb_pp.get("lambda_drift") is not None:
                drift_note += f"; Project Basis lambda verified; G4 / TBDY 4.9 gate remains binding (NOT_PROVEN).{reason_hint}"
            else:
                drift_note += f"; G4 / TBDY 4.9 gate remains binding (NOT_PROVEN).{reason_hint}"
    else:
        drift_exc = sum(1 for r in drift_rows if (_num(r.get("ratio_0008")) or 0.0) > 1.0)
        drift_st = "NOT_PROVEN_DD3_LAMBDA_MISSING"
        drift_note = "DD-3 λ=MISSING (NOT_PROVEN)"

    theta = _m(gb.get("storey_theta"))
    theta_rows = _seq(theta.get("rows"))
    max_theta = _num(theta.get("max_theta_ii"))
    theta_st = "NUMERIC_REFERENCE_NOT_DESIGN_ACCEPTANCE" if theta_rows else "HOLD_MISSING_INPUT"

    col_exp = _int(cols.get("expected_count"))
    col_eval = _int(cols.get("total_schedule_rows"))
    col_fail = len(_seq(cols.get("failed_columns")))
    col_hold = _int(_m(cols.get("status_counts")).get("hold"))
    col_brk = _m(cols.get("failed_columns_breakdown"))
    col_shear_eng = _m(_m(cols.get("column_engineering")).get("shear_confinement"))
    col_pmm_cnt = _int(col_brk.get("pmm_exceeded"))
    col_shear_cnt = _int(col_shear_eng.get("exceedances")) or _int(col_brk.get("shear_exceeded"))
    col_det_cnt = _int(col_brk.get("detailing_crosstie"))
    col_fnd_cnt = _int(col_brk.get("foundation_continuation")) or _int(_m(ss.get("foundation_continuation")).get("failed_columns"))
    col_casc_cnt = _int(col_brk.get("cascaded_connected_beam"))
    col_8c_cnt = _int(cols.get("seismic_8corner_review_count")) or _int(
        _m(_m(gb.get("spectral_demand_policy")).get("columns_pmm_envelope")).get("bound_review_required")
    )
    col_st = "EXCEEDANCE" if (col_fail > 0 or col_shear_cnt > 0) else ("HOLD_MISSING_INPUT" if col_eval == 0 or col_hold > 0 else "WITHIN_EVALUATED_SCOPE")
    pmm_tag = "static/gravity PMM" if col_8c_cnt > 0 else "PMM"
    c07_note = (
        f"{col_pmm_cnt} {pmm_tag}, {col_shear_cnt} shear, {col_det_cnt} detailing, "
        f"{col_fnd_cnt} fnd-cont, {col_casc_cnt} beam-cascade (gate FAIL={col_fail}, HOLD={col_hold})"
    )
    if col_8c_cnt > 0:
        c07_note += f"; {col_8c_cnt} seismic 8-corner >1.0 (GAP-018 review, not gate FAIL)"
    if col_shear_eng.get("non_seismic_governing_only") is True:
        c07_note += "; Ve/Vr governing combo=non-seismic static"

    t42_cb_row = next((_m(r) for r in table42_matrix if _m(r).get("key") == "coupling_beam"), {})
    stiff_details = _preflight_check_details(summary, "cracked_section_modifiers")
    cb_role = _text(stiff_details.get("coupling_beam_role")).strip().lower()
    cb_not_applicable = (
        pb_pp.get("has_coupling_beams") is False
        or cb_role == "none"
        or t42_cb_row.get("status") == "NOT_APPLICABLE_NO_COUPLING_BEAMS"
        or _text(coupling.get("outcome")).strip() == "NOT_APPLICABLE_NO_COUPLING_BEAMS"
    )
    cb_effective_fail = 0 if cb_not_applicable else _int(coupling.get("failed_count"))
    cb_effective_blocked = 0 if cb_not_applicable else _int(coupling.get("blocked_count"))
    bm_exp = _int(beams.get("beam_count"))
    bm_eval = _int(beams["uls_evaluated_count"]) if "uls_evaluated_count" in beams else bm_exp
    bm_incomp = _int(beams.get("uls_incomplete_count"))
    bm_spec_rev = _int(beams.get("uls_spectral_review_count"))
    bm_uls_exc = _int(beams["uls_proven_exceedance_count"]) if "uls_proven_exceedance_count" in beams else _int(beams.get("non_qualified_total"))
    bm_sls_def_exc = _int(_m(beams.get("serviceability")).get("deflection_exceedances"))
    bm_sls_crk_exc = _int(_m(beams.get("serviceability")).get("crack_exceedances"))
    bm_sls_exc = bm_sls_def_exc + bm_sls_crk_exc
    uls_id_set = set(_seq(beams.get("uls_proven_exceedance_ids")))
    sls_id_set = set(_seq(beams.get("sls_exceedance_member_ids")))
    cb_id_set = set() if cb_not_applicable else set(_seq(beams.get("coupling_beam_failed_member_ids")))
    ids_complete = (
        (bm_uls_exc == 0 or bool(uls_id_set))
        and (bm_sls_exc == 0 or bool(sls_id_set))
        and (cb_effective_fail == 0 or bool(cb_id_set))
    )
    if ids_complete and (uls_id_set or sls_id_set or cb_id_set):
        c08_exc = len(uls_id_set | sls_id_set | cb_id_set)
        sls_disp_cnt = len(sls_id_set)
    else:
        reg_uls_exc = (
            _int(beams["regular_frame_beam_uls_exceedances"])
            if (cb_effective_fail > 0 and "regular_frame_beam_uls_exceedances" in beams and "uls_proven_exceedance_count" not in beams)
            else bm_uls_exc
        )
        c08_exc = reg_uls_exc + bm_sls_exc + cb_effective_fail
        sls_disp_cnt = bm_sls_exc
    c08_held = bm_incomp + cb_effective_blocked
    bm_st = (
        "EXCEEDANCE"
        if c08_exc > 0
        else (
            "HOLD_MISSING_INPUT"
            if (bm_exp == 0 or bm_eval == 0)
            else ("HOLD_PARTIAL_AUDIT" if (c08_held > 0 or bm_spec_rev > 0) else "WITHIN_EVALUATED_SCOPE")
        )
    )
    cb_note_part = "coupling beams: N/A (role=none)" if cb_not_applicable else f"coupling fail={cb_effective_fail}"
    additive_sum = bm_uls_exc + sls_disp_cnt + cb_effective_fail
    overlap_tag = ", overlap-deduplicated" if c08_exc != additive_sum else ""
    c08_note = (
        f"{c08_exc} exceeded ({bm_uls_exc} proven ULS, {sls_disp_cnt} SLS, {cb_note_part}{overlap_tag}; "
        f"{bm_spec_rev} GAP-018 spectral-bound review [not physical exceedance], {bm_incomp} incomplete)"
    )

    w_eval = _int(ws.get("evaluated_capacity_shear"))
    w_exp_cuts = _int(ws.get("expected_capacity_shear"))
    w_phys = _int(ws.get("physical_walls"))
    w_exp = w_exp_cuts or w_phys or w_eval
    w_sat = _int(ws.get("satisfied_capacity_shear"))
    w_exc = max(0, w_eval - w_sat)
    w_hold = max(0, w_exp - w_eval)
    w_st = (
        "EXCEEDANCE"
        if w_exc > 0
        else (
            "HOLD_PARTIAL_PIER_SCOPE"
            if (w_hold > 0 or w_exp == 0 or (w_phys > 0 and w_eval == 0))
            else "COMPONENT_ONLY_NOT_FULL_APPROVAL"
        )
    )

    sf_eval = _int(sf.get("evaluated"))
    sf_exp = _int(sf.get("expected"))
    sf_exc = _int(sf.get("exceedance_count"))
    ssls_exc = _int(ssls.get("deflection_exceedances")) + _int(ssls.get("crack_exceedances"))
    ssls_fe_hold = _int(ssls.get("fe_singularity_held_count"))
    slab_st = "EXCEEDANCE" if (sf_exc > 0 or ssls_exc > 0) else ("HOLD_MISSING_OR_FE_SINGULARITY" if (sf_eval == 0 or ssls_fe_hold > 0) else "WITHIN_EVALUATED_SCOPE")

    scwb = _m(js.get("scwb"))
    jsh = _m(js.get("joint_shear"))
    scwb_tot = _int(scwb.get("total"))
    scwb_excl = _m(scwb.get("exclusive_disposition_counts"))
    scwb_below = _int(scwb_excl.get("BELOW_1_0"))
    scwb_non_seis_only = scwb.get("non_seismic_governing_only") is True
    scwb_single_col = _int(scwb.get("single_column_joint_count"))
    scwb_sai = _m(scwb.get("seismic_axial_interval_summary"))
    scwb_sai_eval = _int(scwb_sai.get("evaluated_count"))
    jsh_tot = _int(jsh.get("total"))
    jsh_cats = _m(jsh.get("category_counts"))
    jsh_hold = _int(jsh_cats.get("wall_coupled_hold")) + _int(jsh_cats.get("unverified_face_offsets"))
    if scwb_below > 0:
        j_st = "EXCEEDANCE_NON_SEISMIC_BASIS" if scwb_non_seis_only else "EXCEEDANCE"
    elif scwb_non_seis_only:
        j_st = "HOLD_NON_SEISMIC_SCWB_BASIS"
    elif (scwb_tot + jsh_tot) > 0:
        j_st = "HOLD_CONDITIONAL_SLAB_AND_OFFSET"
    else:
        j_st = "HOLD_MISSING_INPUT"
    c11_note = f"SCWB below 1.0={scwb_below}; slab steel excluded (conditional)"
    if scwb_non_seis_only:
        c11_tag = "EXCEEDANCE_NON_SEISMIC_BASIS" if scwb_below > 0 else "HOLD_NON_SEISMIC_SCWB_BASIS"
        c11_note += f"; {c11_tag} (combos: {', '.join(_seq(scwb.get('governing_combos')))})"
    if scwb_single_col > 0:
        c11_note += f"; single-col/top joints={scwb_single_col}"
    if scwb_sai_eval > 0:
        c11_note += f"; seismic axial interval={_int(scwb_sai.get('sufficient_count'))}/{scwb_sai_eval} sufficient"

    mat_tot = _int(mf.get("total_mat_panels"))
    mat_cp = _m(mf.get("contact_pressure"))
    mat_eval = _int(mat_cp.get("evaluated_panel_count"))
    q_allow = _num(mat_cp.get("bearing_limit_kpa")) or _num(pb_pp.get("bearing_limit_kpa"))
    q_max_s = _num(mat_cp.get("service_qmax_kpa"))
    bearing_exc = 1 if (q_allow is not None and q_allow > 0 and q_max_s is not None and q_max_s > q_allow) else 0
    bearing_note = (
        f", q_max/q_allow={q_max_s:.1f}/{q_allow:.1f} kPa ({'EXCEEDED' if bearing_exc else 'OK'})"
        if (q_allow is not None and q_max_s is not None)
        else (", q_allow missing (HOLD)" if mat_eval > 0 else "")
    )
    sup_fail = _int(ss.get("failed_support_count")) + bearing_exc
    sup_hold = _int(ss.get("held_support_count"))
    fnd_st = "EXCEEDANCE" if sup_fail > 0 else ("HOLD_MISSING_INPUT" if mat_eval == 0 or sup_hold > 0 else ("HOLD_BEARING_OR_SEISMIC_PUNCHING" if q_allow is None else "HOLD_SEISMIC_PUNCHING_OR_FLEXURE"))

    return [
        _row("C01", "Effective Stiffness Modifiers", "Etkin Kesit Rijitlik Çarpanları", "TBDY §4.5.8 / Tablo 4.2", t42_verified, len(table42_matrix), t42_bad, t42_hold, t42_st, f"{t42_verified}/{len(table42_matrix)} matrix rows verified/scoped"),
        _row("C02", "Modal Mass Participation (≥95%)", "Modal Kütle Katılımı (≥%95)", "TBDY §4.8.2 / Ek 4B", c02_eval, c02_exp, c02_exc, c02_held, c02_st, c02_note),
        _row("C03", "Base Shear Scaling (β & γE)", "Taban Kesme Ölçeği (β ve γE)", "TBDY §4.8.4.1 (Eq. 4.31)", beta_eval, 2, 1 if gamma_e.get("status") == "FAIL_GAMMA_E_TOO_LOW" else 0, max(0, 2 - beta_eval), beta_st, c03_note),
        _row("C04", "Irregularities (A1–A3, B1–B3)", "Düzensizlikler (A1–A3, B1–B3)", "TBDY §3.6 / Tablo 3.6", len(irr_summary) - irr_hold, len(irr_summary), irr_obs, irr_hold, irr_st, f"{irr_obs} observed, {irr_hold} HOLD" + (" (A2/A3 engineer-reviewed)" if a2_a3_reviewed else "")),
        _row("C05", "Interstorey Drift (λ·δ/h)", "Göreli Kat Ötelemesi (λ·δ/h)", "TBDY §4.9.1", drift_eval, drift_exp, drift_exc, max(0, drift_exp - drift_eval), drift_st, drift_note),
        _row("C06", "Second-Order Effects (θII)", "İkinci Mertebe Etkileri (θII)", "TBDY §4.9.2", len(theta_rows), len(theta_rows), 0, 0 if theta_rows else 1, theta_st, f"max θII={_fmt(max_theta, 5)}; separate from TS 500 Q sway"),
        _row("C07", "Columns (Axial / PMM / Shear)", "Kolonlar (Eksenel / PMM / Kesme)", "TBDY §7.3 / TS 500", col_eval, col_exp, col_fail if col_fail > 0 else col_shear_cnt, col_hold, col_st, c07_note),
        _row("C08", "Beams & Coupling Beams", "Kirişler ve Bağ Kirişleri", "TBDY §7.4 / §7.6.8", bm_eval, bm_exp, c08_exc, c08_held, bm_st, c08_note),
        _row("C09", "Shear Walls (Component Checks)", "Perdeler (Bileşen Kontrolleri)", "TBDY §7.6", w_eval, w_exp, w_exc, w_hold, w_st, f"Full qualified 0/{w_exp}; component shear {w_sat}/{w_eval}" + (f" (physical walls={w_phys})" if w_phys else "")),
        _row("C10", "Slabs (Flexure V27 + SLS V28/V31)", "Döşemeler (Eğilme + Sehim/Çatlak)", "TS 500 §11 / §13", sf_eval, sf_exp, sf_exc + ssls_exc, ssls_fe_hold, slab_st, f"Flexure exc={sf_exc}, SLS exc={ssls_exc}, FE-HOLD={ssls_fe_hold}"),
        _row("C11", "Joints & SCWB (V22 / V21)", "Birleşim Bölgeleri ve Güçlü Kolon", "TBDY §7.3.5 / §7.5.2", scwb_tot + jsh_tot, scwb_tot + jsh_tot, scwb_below, jsh_hold, j_st, c11_note),
        _row("C12", "Foundation & Supports (V33–V36)", "Temel, Radye ve Mesnetler", "TBDY §16 / TS 500 §8.3", mat_eval, mat_tot, sup_fail, sup_hold if sup_hold else (1 if mat_eval == 0 else 0), fnd_st, f"mat panels {mat_eval}/{mat_tot}, failed supports={sup_fail}{bearing_note}"),
    ]


def build_hold_triage(
    summary: Mapping[str, Any],
    *,
    cover: Mapping[str, Any],
    table42_matrix: Sequence[Mapping[str, Any]],
    gamma_e: Mapping[str, Any],
) -> dict[str, Any]:
    """Classify open HOLDs into 3 transparent engineering buckets (never relaxes gates)."""
    pb_pp, _pb_by = _verified_project_basis_params(summary)
    cov = _m(summary.get("coverage"))
    held_cards = {_text(_m(c).get("card")): _m(c) for c in _seq(cov.get("held_cards"))}
    cols = _m(summary.get("columns"))
    col_holds = _m(cols.get("hold_reason_counts"))
    wj = _m(summary.get("walls_and_joints"))
    ws = _m(wj.get("wall_sections_summary"))
    basis_audit = _m(ws.get("capacity_shear_basis_audit"))
    js = _m(summary.get("joints_and_scwb"))
    jsh_cats = _m(_m(js.get("joint_shear")).get("category_counts"))
    ss = _m(summary.get("slabs_and_supports"))
    ssls = _m(ss.get("slab_serviceability"))
    mf = _m(ss.get("mat_foundation"))
    mf_cp = _m(mf.get("contact_pressure"))
    mf_pu = _m(mf.get("punching"))
    mf_fl = _m(mf.get("flexure"))
    gb = _m(summary.get("global_behavior"))
    mbs = _m(gb.get("modal_base_shear_scaling"))
    sp_pol = _m(gb.get("spectral_demand_policy"))

    tier1_engineer_inputs: list[dict[str, Any]] = []
    tier2_etabs_or_model: list[dict[str, Any]] = []
    tier3_normative_scope: list[dict[str, Any]] = []

    def _item(code: str, en: str, tr: str, detail: str, action_en: str, action_tr: str) -> dict[str, Any]:
        return {
            "code": code,
            "title_en": en,
            "title_tr": tr,
            "detail": detail,
            "action_en": action_en,
            "action_tr": action_tr,
        }

    # --- Tier 1: Closable directly by engineer Project Basis input in UI ---
    if cover.get("dd3_lambda") is None:
        tier1_engineer_inputs.append(_item(
            "PB-DD3", "DD-3 Spectrum / λ Drift Factor (§4.9.1)", "DD-3 Spektrumu / λ Öteleme Katsayısı (§4.9.1)",
            "Missing DD-3 λ; effective drift remains NOT_PROVEN.",
            "Enter λ = Sae(DD-3)/Sae(DD-2) and infill class (0.008/0.016) in Project Basis.",
            "Arayüz > Proje Deprem Parametreleri formundan λ ve dolgu tipini (0.008/0.016) mühürleyin.",
        ))
    q_allow = _num(mf_cp.get("bearing_limit_kpa")) or _num(pb_pp.get("bearing_limit_kpa"))
    if _int(mf_cp.get("evaluated_panel_count")) > 0 and q_allow is None:
        tier1_engineer_inputs.append(_item(
            "PB-BEARING", "Soil Bearing Capacity Limit q_allow (V34)", "Zemin Taşıma Gücü Sınırı q_allow (V34)",
            f"Mat contact pressure computed (q_max={_fmt(mf_cp.get('service_qmax_kpa'), 1)} kPa) but q_allow is undeclared.",
            "Enter soil bearing capacity q_allow (kPa) in Project Basis.",
            "Proje Temeli formundan zemin taşıma gücü q_allow (kPa) değerini girin.",
        ))
    if gamma_e.get("a2_input_held") or "V10" in held_cards or "V11" in held_cards:
        if pb_pp.get("a2_a3_reviewed") is not True:
            tier1_engineer_inputs.append(_item(
                "PB-A2A3", "Plan Opening (A2) & Projection (A3) Review (V10/V11)", "Kat Boşluğu (A2) ve Çıkıntı (A3) İncelemesi (V10/V11)",
                "No floor opening/projection plan packet or signed engineer declaration.",
                "Review architectural plans and seal A2/A3 declaration in Project Basis (or attach floor-opening-source).",
                "Proje Temeli formunda A2/A3 plan inceleme onayını mühürleyin veya boşluk planı dosyası ekleyin.",
            ))
    bwall_holds = [r for r in table42_matrix if r.get("status") == "HOLD_BASEMENT_ROLE_UNVERIFIED"]
    if bwall_holds:
        has_basement_decl = pb_pp.get("has_rigid_basement")
        if has_basement_decl is True:
            tier2_etabs_or_model.append(_item(
                "ETABS-BASEMENT-T42",
                "Rigid Basement Wall Modifiers (TBDY Table 4.2)",
                "Rijit Bodrum Perdesi Rijitlik Çarpanları (TBDY Tablo 4.2)",
                f"Engineer declared rigid basement walls ({len(bwall_holds)} Table 4.2 rows), but no dedicated basement-wall property (0.80/0.50 & 0.50/1.00) was audited in ETABS.",
                "Define/assign a dedicated basement-wall area property in ETABS with Table 4.2 modifiers (f11=f22=0.80, f12=0.50, m=0.50) and re-audit.",
                "ETABS modelinde rijit bodrum perdeleri için ayrı kesit tanımlayıp Tablo 4.2 çarpanlarını (f11=f22=0.80, f12=0.50, m=0.50) atayarak yeniden denetleyin.",
            ))
        else:
            tier1_engineer_inputs.append(_item(
                "PB-BASEMENT", "Rigid Basement Wall Role (Table 4.2)", "Rijit Bodrum Perdesi Rolü (Tablo 4.2)",
                f"{len(bwall_holds)} basement-wall rows held pending role confirmation.",
                "Declare whether rigid perimeter basement walls exist in Project Basis.",
                "Proje Temeli formundan rijit bodrum perdesi var/yok bilgisini onaylayın.",
            ))
    if any(r.get("status") == "HOLD_COUPLING_ROLE_UNVERIFIED" for r in table42_matrix):
        tier1_engineer_inputs.append(_item(
            "PB-COUPLING", "Coupling Beam Role (I=0.15, Table 4.2)", "Bağ Kirişi Rolü (I=0.15, Tablo 4.2)",
            "No dedicated coupling-beam section or confirmation recorded.",
            "Confirm whether coupling beams exist in Project Basis (or pass --coupling-beam-role).",
            "Proje Temeli formundan bağ kirişi var/yok bilgisini seçin (veya --coupling-beam-role verin).",
        ))

    # --- Tier 2: Missing ETABS tables or ETABS model fixes ---
    if _int(mbs.get("evaluated_directions")) < 2:
        spec_details = _preflight_check_details(summary, "spectrum_axis_and_scaling")
        pf_bx = _num(spec_details.get("beta_x"))
        pf_by = _num(spec_details.get("beta_y"))
        if pf_bx is not None or pf_by is not None:
            bx_s = f"{pf_bx:g}" if pf_bx is not None else "—"
            by_s = f"{pf_by:g}" if pf_by is not None else "—"
            v08_detail = (
                f"Preflight observed beta_x={bx_s}, beta_y={by_s} (diagnostic read only); "
                "pipeline V08 requires sealed equivalent-static-source binding -> HOLD_MISSING_INPUT (binding)."
            )
            v08_action_en = "Capture sealed equivalent-static-source (LinStatic X/Y) for V08 and re-run."
            v08_action_tr = (
                f"Ön-denetimde tanısal olarak beta_x={bx_s}, beta_y={by_s} okunmuş olsa da boru hattı V08 için "
                "mühürlü eşdeğer statik kaynak (equivalent-static-source) bağlaması zorunludur; X/Y statik yüklemelerini yakalayıp yeniden koşun."
            )
        else:
            v08_detail = "Static base reactions / story forces not captured for both X and Y."
            v08_action_en = "Capture equivalent static cases (LinStatic X/Y) from ETABS and re-run."
            v08_action_tr = "ETABS'tan X ve Y eşdeğer statik yüklemelerini yakalayıp yeniden koşun."
        tier2_etabs_or_model.append(_item(
            "ETABS-V07V08", "Equivalent Static Forces & Base Shear β (V07/V08)", "Eşdeğer Statik Kat Kuvveti ve Taban Kesme β (V07/V08)",
            v08_detail,
            v08_action_en,
            v08_action_tr,
        ))
    if any(r.get("status") == "HOLD_E2K_VERIFICATION_PENDING" for r in table42_matrix):
        tier2_etabs_or_model.append(_item(
            "ETABS-E2K", "Object-Level Table 4.2 Stiffness Audit (.e2k)", "Obje Bazlı Tablo 4.2 Rijitlik Doğrulaması (.e2k)",
            "Column/wall/slab object modifiers await ETABS .e2k export verification.",
            "Export .e2k from the same ETABS session and attach to the run.",
            "Aynı ETABS oturumundan .e2k dışa aktarıp koşuya ekleyin.",
        ))
    if _int(col_holds.get("MODEL_CLEAR_LENGTH_UNRESOLVED")) > 0:
        tier2_etabs_or_model.append(_item(
            "ETABS-CLEARLEN", "Unresolved Column Clear Lengths", "Çözümlenemeyen Kolon Serbest Boyları",
            f"{_int(col_holds.get('MODEL_CLEAR_LENGTH_UNRESOLVED'))} columns held due to non-Top slab/beam insertion points.",
            "Verify slab CARDINALPOINT=TOP / beam Top Center insertion offsets in ETABS.",
            "ETABS'ta döşeme CARDINALPOINT=TOP ve kiriş Top Center yerleşim ofsetlerini düzeltin.",
        ))
    if _int(jsh_cats.get("unverified_face_offsets")) > 0:
        tier2_etabs_or_model.append(_item(
            "ETABS-V22OFF", "Unverified Joint Face Offsets (V22)", "Doğrulanmamış Birleşim Yüz Ofsetleri (V22)",
            f"{_int(jsh_cats.get('unverified_face_offsets'))} joint axes lack proven face geometry.",
            "Verify end-length offsets / framing geometry in ETABS.",
            "ETABS'ta çubuk uç ofsetlerini (end length offsets) doğrulayın.",
        ))
    if _text(mf_fl.get("status")) == "HOLD_MISSING_MAT_SHELL_MOMENTS":
        tier2_etabs_or_model.append(_item(
            "ETABS-MATFLEX", "Mat Foundation Shell Moments (M11/M22/M12)", "Radye Kabuk Momentleri (M11/M22/M12)",
            "Mat flexure cannot be verified without mat shell bending moments.",
            "Capture Element Forces - Area Shells for mat foundation panels.",
            "Radye panelleri için Element Forces - Area Shells tablosunu yakalayın.",
        ))
    if _text(_m(mf_pu.get("seismic_punching")).get("status")) == "HOLD_SEISMIC_PUNCHING_CASE_REQUIRED":
        tier2_etabs_or_model.append(_item(
            "ETABS-SEISPUNCH", "Seismic Punching Combination (V35)", "Depremli Zımbalama Kombinasyonu (V35)",
            "Only gravity punching verified; seismic punching case missing.",
            "Capture seismic joint reactions / column-mat forces for seismic punching.",
            "Depremli kombinasyonlar için temel mesnet / kolon ucu kuvvetlerini yakalayın.",
        ))
    if "V33" in held_cards:
        tier2_etabs_or_model.append(_item(
            "ETABS-V33", "6-Component Support-to-Mat Transfer (V33)", "6 Bileşenli Mesnet-Radye Aktarımı (V33)",
            "Bound Joint Reactions FZ/MX/MY packet not supplied for V33.",
            "Capture Joint Reactions table for the same static step.",
            "Aynı statik adım için Joint Reactions tablosunu yakalayın.",
        ))
    if _int(mf_cp.get("evaluated_panel_count")) == 0 and ("V34" in held_cards or "V35" in held_cards):
        tier2_etabs_or_model.append(_item(
            "ETABS-MAT", "Mat Foundation Capture Packet (V34–V36)", "Radye Temel Yakalama Paketi (V34–V36)",
            "No mat foundation panels or spring reactions captured in this run.",
            "Capture mat area springs, shell displacements, and support reactions.",
            "Radye alan yayları, kabuk yerdeğiştirmeleri ve mesnet tepkilerini yakalayın.",
        ))
    elif _int(mf_cp.get("evaluated_panel_count")) > 0 and any(k in held_cards for k in ("V34", "V35", "V36")):
        tier2_etabs_or_model.append(_item(
            "REPLAY-V34V36", "Legacy Run Card Accounting (V34–V36)", "Eski Koşu V-Kart Muhasebesi (V34–V36)",
            "Mat foundation checks ARE evaluated in this run, but sealed v01_v36_accounting predates V34–V36 mat-engine binding.",
            "Re-run / replay once on current engine to move V34–V36 from held to delivered.",
            "Güncel motorla tek bir yeniden koşu / replay yapıldığında V34–V36 otomatik teslim kartına geçer.",
        ))

    # --- Tier 3: Permanent normative / physics fail-closed scope boundaries ---
    tier3_normative_scope.append(_item(
        "NORM-SCWB", "SCWB & Joint Shear Slab Steel Excluded (§7.3.5 / §7.5.2)", "Güçlü Kolon ve Birleşimde Tabla Donatısı Hariç (§7.3.5 / §7.5.2)",
        "Rectangular web Mr only; slab reinforcement participation is not proven from ETABS.",
        "Remains CONDITIONAL_SATISFIED (never full PASS) unless verified slab top steel is supplied.",
        "Doğrulanmış döşeme üst donatısı eklenmedikçe KOŞULLU (CONDITIONAL) kalır; gevşetilmez.",
    ))
    comp_cnt = _int(basis_audit.get("compound_pier_hold_count"))
    if comp_cnt > 0:
        tier3_normative_scope.append(_item(
            "NORM-COMPOUND", "Compound L/U/T Shear Walls (GAP-015)", "Bileşik L/U/T Perdeler (GAP-015)",
            f"{comp_cnt} non-collinear compound pier(s) held fail-closed.",
            "Requires dedicated 2D biaxial compound-section solver; never approximated as single rectangle.",
            "2B iki eksenli bileşik kesit çözücüsü gerekir; tek dikdörtgen diye yakınsanmaz.",
        ))
    wc_col = _int(col_holds.get("ETABS_WALL_COUPLED_COLUMN_MESH"))
    wc_jnt = _int(jsh_cats.get("wall_coupled_hold"))
    if wc_col > 0 or wc_jnt > 0:
        tier3_normative_scope.append(_item(
            "NORM-WALLMESH", "Wall-Coupled Column Mesh & Joints", "Perdeye Bitişik Kolon Ağı ve Birleşimler",
            f"{wc_col} columns and {wc_jnt} joint axes coupled to shell wall mesh.",
            "Standalone frame clear length / joint shear is physically inapplicable; engineer review required.",
            "Bağımsız çerçeve serbest boyu fiziksel olarak uygulanmaz; mühendis değerlendirmesi gerekir.",
        ))
    fe_hold = _int(ssls.get("fe_singularity_held_count"))
    if fe_hold > 0:
        tier3_normative_scope.append(_item(
            "NORM-SLABFE", "Slab FE Corner Singularity HOLD (V27/V28)", "Döşeme Sonlu Eleman Köşe Tekilliği HOLD (V27/V28)",
            f"{fe_hold} slab panels held where local FE corner spike (peak/p95 > 2.0) prevents valid strip deflection.",
            "Evaluate via physical design strip integration; never silently clip peaks to PASS.",
            "Fiziksel tasarım şeridi entegrasyonu ile değerlendirin; pik kırpıp sahte PASS üretilmez.",
        ))
    if sp_pol or _int(_m(sp_pol).get("total_bound_review_items")) > 0:
        tier3_normative_scope.append(_item(
            "NORM-GAP018", "Non-Simultaneous Spectral Max/Min Envelope (GAP-018)", "Eşzamanlı Olmayan Spektral Max/Min Zarfı (GAP-018)",
            "Response-spectrum Max/Min components are not concurrent force vectors.",
            "Boundary review items remain explicit; synthetic concurrency is never fabricated.",
            "Eşzamanlılık uydurulmaz; sınır inceleme kalemleri mühendis onayına sunulur.",
        ))
    tier3_normative_scope.append(_item(
        "NORM-THETA", "Second-Order θII & Release Authority (§4.9.2)", "İkinci Mertebe θII ve Serbest Bırakma Otoritesi (§4.9.2)",
        "θII numeric reference and formal_compliance=NOT_PROVEN / engineering_release=NOT_READY remain fail-closed until engineer sign-off.",
        "Complete Stage-4 independent oracle review and licensed engineer sign-off.",
        "Aşama-4 bağımsız oracle ve yetkili mühendis imzası olmadan NOT_READY kalır.",
    ))

    return {
        "counts": {
            "tier1_engineer_inputs": len(tier1_engineer_inputs),
            "tier2_etabs_or_model": len(tier2_etabs_or_model),
            "tier3_normative_scope": len(tier3_normative_scope),
        },
        "tier1_engineer_inputs": tier1_engineer_inputs,
        "tier2_etabs_or_model": tier2_etabs_or_model,
        "tier3_normative_scope": tier3_normative_scope,
    }


def build_formal_report_sections(summary: Mapping[str, Any]) -> dict[str, Any]:
    """Build structured formal-report sections from an already-built engineer summary."""
    cover = _build_cover_and_spectrum(summary)
    role_map = _build_model_load_role_map(summary)
    r_cmp = _build_r_selection_comparison(summary)
    materials = _build_material_properties_ts500(summary)
    t42_matrix = _build_table42_full_matrix(summary)
    gamma_e = _build_gamma_e_reconciliation(summary)
    exec_gates = _build_executive_control_gates(summary, t42_matrix, gamma_e)
    hold_triage = build_hold_triage(
        summary,
        cover=cover,
        table42_matrix=t42_matrix,
        gamma_e=gamma_e,
    )
    return {
        "cover_and_spectrum": cover,
        "model_load_role_map": role_map,
        "r_selection_comparison": r_cmp,
        "material_properties_ts500": materials,
        "table42_full_matrix": t42_matrix,
        "gamma_e_reconciliation": gamma_e,
        "executive_control_gates": exec_gates,
        "hold_triage": hold_triage,
    }


def render_hold_triage_html(summary: Mapping[str, Any], *, lang: str = "en") -> str:
    """Render the 3-tier HOLD triage section separating UI inputs, ETABS fixes, and normative scope."""
    lang = normalize_report_lang(lang)
    formal = _m(summary.get("formal_report_sections")) or build_formal_report_sections(summary)
    triage = _m(formal.get("hold_triage"))
    counts = _m(triage.get("counts"))

    def _rows(items: Sequence[Any]) -> list[list[Any]]:
        out: list[list[Any]] = []
        for raw in items:
            it = _m(raw)
            out.append([
                it.get("code"),
                _lbl(lang, _text(it.get("title_en")), _text(it.get("title_tr"))),
                it.get("detail"),
                _lbl(lang, _text(it.get("action_en")), _text(it.get("action_tr"))),
            ])
        return out

    headers = [
        _lbl(lang, "Code", "Kod"),
        _lbl(lang, "HOLD Item", "HOLD Kalemi"),
        _lbl(lang, "Observed Reason", "Gözlenen Sebep"),
        _lbl(lang, "Closure Path", "Kapatma Yolu"),
    ]
    return "".join([
        '<section id="sec-hold-triage">',
        f'<h2>{_esc(_lbl(lang, "0.2 HOLD Triage — Actionable Inputs vs ETABS Model vs Normative Scope", "0.2 HOLD Ayrıştırması — Kullanıcı Girdisi / ETABS Modeli / Yönetmelik Sınırı"))}</h2>',
        _html_kv([
            (_lbl(lang, "Tier 1 — Closable via UI Project Basis", "Kademe 1 — Arayüz Proje Temeli Girdisiyle Kapanır"), _int(counts.get("tier1_engineer_inputs"))),
            (_lbl(lang, "Tier 2 — Requires ETABS Capture / Model Fix", "Kademe 2 — ETABS Yakalama veya Model Düzeltmesi Gerektirir"), _int(counts.get("tier2_etabs_or_model"))),
            (_lbl(lang, "Tier 3 — Normative / Physics Scope Boundary (Do Not Relax)", "Kademe 3 — Yönetmelik / Fizik Kapsam Sınırı (Gevşetilmez)"), _int(counts.get("tier3_normative_scope"))),
        ]),
        f'<h3>{_esc(_lbl(lang, "Tier 1 · Engineer Project-Basis Inputs (Closable in UI)", "Kademe 1 · Mühendis Proje Temeli Girdileri (Arayüzden Kapanır)"))}</h3>',
        _html_table(headers, _rows(_seq(triage.get("tier1_engineer_inputs"))), _lbl(lang, "All engineer project-basis inputs are supplied.", "Tüm proje temeli girdileri sağlanmış.")),
        f'<h3>{_esc(_lbl(lang, "Tier 2 · ETABS Capture or Model Fixes Required", "Kademe 2 · ETABS Yakalama veya Model Düzeltmesi Gerekenler"))}</h3>',
        _html_table(headers, _rows(_seq(triage.get("tier2_etabs_or_model"))), _lbl(lang, "No ETABS capture/model HOLDs detected.", "ETABS yakalama/model kaynaklı HOLD yok.")),
        f'<h3>{_esc(_lbl(lang, "Tier 3 · Permanent Normative & Physics Scope Boundaries", "Kademe 3 · Kalıcı Yönetmelik ve Fizik Kapsam Sınırları"))}</h3>',
        _html_table(headers, _rows(_seq(triage.get("tier3_normative_scope"))), _lbl(lang, "None.", "Yok.")),
        "</section>",
    ])


def render_formal_report_toc_html(lang: str = "en") -> str:
    lang = normalize_report_lang(lang)
    items = [
        ("#sec-cover", _lbl(lang, "Cover & Seismic Basis", "Kapak ve Deprem Tasarım Temeli")),
        ("#sec-r-page", _lbl(lang, "R Selection & Control Summary", "R Seçimi ve Özet Kontroller")),
        ("#sec-hold-triage", _lbl(lang, "HOLD Triage (3 Tiers)", "HOLD Ayrıştırması (3 Kademe)")),
        ("#sec-gates", _lbl(lang, "Release Gate (G1–G7)", "Serbest Bırakma Kapısı (G1–G7)")),
        ("#sec-1", _lbl(lang, "1. Seismic, TS 500 Materials & Table 4.2", "1. Depremsellik, TS 500 Malzeme ve Tablo 4.2")),
        ("#sec-2", _lbl(lang, "2. Global, β/γE, Drifts & θII", "2. Global, β/γE, Öteleme ve θII")),
        ("#sec-3", _lbl(lang, "3. Irregularities (A1–B3)", "3. Düzensizlikler (A1–B3)")),
        ("#sec-4", _lbl(lang, "4. Columns", "4. Kolonlar")),
        ("#sec-5", _lbl(lang, "5. Beams & Coupling", "5. Kirişler ve Bağ Kirişleri")),
        ("#sec-6", _lbl(lang, "6. Walls, Slabs & Foundation", "6. Perdeler, Döşemeler ve Temel")),
        ("#sec-7", _lbl(lang, "7. Joints & SCWB", "7. Birleşim ve Güçlü Kolon")),
        ("#sec-part-b", _lbl(lang, "Part B — Missing Inputs (HOLD)", "Bölüm B — Eksik Girdiler (HOLD)")),
    ]
    links = "".join(f'<a href="{href}">{_esc(label)}</a>' for href, label in items)
    title = _lbl(lang, "Report Contents", "Rapor İçindekiler")
    return f'<nav class="toc" aria-label="{_esc(title)}"><div class="toc-title">{_esc(title)}</div><div class="toc-links">{links}</div></nav>'


def render_cover_and_r_page_html(summary: Mapping[str, Any], *, lang: str = "en") -> str:
    lang = normalize_report_lang(lang)
    formal = _m(summary.get("formal_report_sections"))
    if not formal:
        formal = build_formal_report_sections(summary)
    cov = _m(formal.get("cover_and_spectrum"))
    rcmp = _m(formal.get("r_selection_comparison"))
    exec_rows = [_m(r) for r in _seq(formal.get("executive_control_gates"))]

    prec = _m(cov.get("precision_disclosure"))
    sds_txt = _fmt_with_exact(cov.get("sds"), prec.get("sds_exact") if prec else cov.get("sds"), 3, lang=lang)
    sd1_txt = _fmt_with_exact(cov.get("sd1"), prec.get("sd1_exact") if prec else cov.get("sd1"), 3, lang=lang)
    ta_txt = _fmt_with_exact(cov.get("ta_s"), prec.get("ta_exact_s") if prec else cov.get("ta_s"), 3, lang=lang, unit=" s")
    tb_txt = _fmt_with_exact(cov.get("tb_s"), prec.get("tb_exact_s") if prec else cov.get("tb_s"), 3, lang=lang, unit=" s")
    sae2 = _num(cov.get("sae_dd2"))
    sae3 = _num(cov.get("sae_dd3"))
    dd3_txt = f"{_fmt(cov.get('dd3_lambda'), 4)} ({cov.get('dd3_lambda_status')})"
    if sae2 is not None and sae2 > 0 and sae3 is not None:
        dd3_txt += f" · λ = Sae(DD-3)/Sae(DD-2) = {_fmt(sae3, 4)} / {_fmt(sae2, 4)} = {_fmt(sae3 / sae2, 4)}"

    n_live_val = _num(cov.get("n_live"))
    occ_cls = _text(cov.get("occupancy_class")).strip()
    n_live_status = _text(cov.get("n_live_status")).strip() or "HOLD_N_LIVE_UNDECLARED"
    if n_live_val is not None:
        n_txt = f"n={_fmt(n_live_val, 2)} ({occ_cls or '—'} · {n_live_status})"
    else:
        n_txt = f"— ({n_live_status})"

    phys_cnt = cov.get("story_count")
    etabs_cnt = cov.get("etabs_story_count")
    base_name = _text(cov.get("base_story")).strip() or "Base"
    if (
        isinstance(phys_cnt, int)
        and isinstance(etabs_cnt, int)
        and etabs_cnt == phys_cnt + 1
    ):
        story_disp = _lbl(
            lang,
            f"{phys_cnt} physical storeys (+ {base_name} = {etabs_cnt} ETABS levels)",
            f"{phys_cnt} fiziksel kat (+ {base_name} = {etabs_cnt} ETABS katı)",
        )
    else:
        story_disp = _text(phys_cnt if phys_cnt is not None else "—")

    ts_disp = _format_timestamp_with_istanbul(cov.get("captured_at_utc"))
    pb_ts_disp = _format_timestamp_with_istanbul(cov.get("project_basis_verified_at_utc"))
    proj_ts_disp = _format_timestamp_with_istanbul(cov.get("projection_generated_at_utc"))

    cover_pairs = [
        (_lbl(lang, "Code Basis", "Yönetmelik Temeli"), cov.get("code_basis")),
        (_lbl(lang, "ETABS Version", "ETABS Sürümü"), cov.get("etabs_version") or "—"),
        *(
            [(_lbl(lang, "Execution Mode", "Çalıştırma Modu"), cov.get("execution_mode"))]
            if cov.get("execution_mode")
            else []
        ),
        *(
            [(_lbl(lang, "Model File Warning", "Model Dosyası Uyarısı"), cov.get("model_filename_warning"))]
            if cov.get("model_filename_warning")
            else []
        ),
        *(
            [(_lbl(lang, "Captured", "Yakalama Zamanı"), ts_disp)]
            if ts_disp
            else []
        ),
        *(
            [(_lbl(lang, "Projection Generated", "Projeksiyon Üretim Zamanı"), proj_ts_disp)]
            if proj_ts_disp
            else []
        ),
        *(
            [(_lbl(lang, "Project Basis Verified", "Proje Temeli Doğrulama Zamanı"), pb_ts_disp)]
            if pb_ts_disp
            else []
        ),
        (_lbl(lang, "Earthquake Level / Performance", "Deprem Düzeyi / Performans Hedefi"), f"{cov.get('earthquake_level') or 'HOLD_DD_UNDECLARED'} · {cov.get('performance_target')}"),
        (_lbl(lang, "Site Class / Spectrum (Ss, S1)", "Zemin Sınıfı / Spektrum (Ss, S1)"), f"{cov.get('site_class') or '—'} · Ss={_fmt(cov.get('ss'), 3)} · S1={_fmt(cov.get('s1'), 3)}"),
        (_lbl(lang, "Site Factors & Design Spectrum (Fs, F1, SDS, SD1)", "Zemin Katsayıları ve Tasarım Spektrumu"), f"Fs={_fmt(cov.get('fs'), 3)} · F1={_fmt(cov.get('f1'), 3)} · SDS={sds_txt} · SD1={sd1_txt}"),
        (_lbl(lang, "Corner Periods (TA, TB, TL · TBDY Eq. 2.3)", "Köşe Periyotları (TA, TB, TL · TBDY Denk. 2.3)"), f"TA={ta_txt} · TB={tb_txt} · TL={_fmt(cov.get('tl_s'), 2)} s"),
        (_lbl(lang, "DD-3 / λ Drift Factor (§4.9.1)", "DD-3 / λ Göreli Öteleme Katsayısı (§4.9.1)"), dd3_txt),
        (_lbl(lang, "Live-Load Participation (n / Occupancy)", "Hareketli Yük Katılımı (n / Kullanım)"), n_txt),
        (_lbl(lang, "Building Classification (BKS, I, DTS, HN, BYS)", "Bina Sınıflandırması (BKS, I, DTS, HN, BYS)"), f"BKS={cov.get('bks') or '—'} · I={_fmt(cov.get('importance_i'), 2)} · DTS={cov.get('dts') or '—'} · HN={_fmt(cov.get('hn_m'), 2)} m · BYS={cov.get('bys') or '—'} · {_lbl(lang, 'Storeys', 'Katlar')}={story_disp}"),
        (_lbl(lang, "Release / Compliance Status", "Serbest Bırakma / Uygunluk Durumu"), f"{cov.get('engineering_release')} · {cov.get('formal_compliance')}"),
    ]

    b1_st_raw = _text(rcmp.get("b1_status"))
    b1_st_disp = b1_st_raw
    if lang != "tr":
        en_b1 = (
            b1_st_raw
            .replace("DÜZENSİZLİK YOK (≥0.80)", "NO IRREGULARITY (≥0.80)")
            .replace("DÜZENSİZLİK YOK", "NO IRREGULARITY")
            .replace("B1 GÖZLENİYOR", "B1 OBSERVED")
        )
        b1_st_disp = f"{b1_st_raw} / {en_b1}" if (lang == "bilingual" and en_b1 != b1_st_raw) else en_b1

    alpha_cls_raw = _text(rcmp.get("alpha_s_classification"))
    alpha_cls_disp = alpha_cls_raw
    if lang != "tr":
        en_alpha = (
            alpha_cls_raw
            .replace("≥0.75 Perdeli", "≥0.75 Wall System")
            .replace("0.40–0.75 Karma", "0.40–0.75 Dual System")
            .replace("<0.40 Çerçeve Baskın (TBDY 4.3.4.5)", "<0.40 Frame-Dominant (TBDY 4.3.4.5)")
        )
        alpha_cls_disp = f"{alpha_cls_raw} / {en_alpha}" if (lang == "bilingual" and en_alpha != alpha_cls_raw) else en_alpha

    r_pairs = [
        (_lbl(lang, "Entered R / D (X & Y)", "Girilen R / D (X ve Y)"), f"Rx={_fmt(rcmp.get('entered_rx'), 2)}, Ry={_fmt(rcmp.get('entered_ry'), 2)} · Dx={_fmt(rcmp.get('entered_dx'), 2)}, Dy={_fmt(rcmp.get('entered_dy'), 2)}"),
        (_lbl(lang, "B1 Weak-Storey Check (ηci,min ≥ 0.80)", "B1 Zayıf Kat Kontrolü (ηci,min ≥ 0.80)"), f"ηci,min={_fmt(rcmp.get('b1_eta_ci_min'), 3)} ({b1_st_disp})"),
        (_lbl(lang, "Wall Overturning Ratio (αS = ΣMDEV / M0 · §4.3.4.5)", "Perde Devrilme Momenti Oranı (αS · §4.3.4.5)"), f"{alpha_cls_disp} (min={_fmt(rcmp.get('alpha_s_min_pct'), 1)}%, max={_fmt(rcmp.get('alpha_s_max_pct'), 1)}%)"),
        (_lbl(lang, "Selected R Disposition (Fail-Closed)", "Seçilen R Kararı (Güvenli-Kapalı)"), rcmp.get("selected_r_status")),
    ]
    if rcmp.get("b1_reduced_rx") is not None or rcmp.get("b1_reduced_ry") is not None:
        r_pairs.append((
            _lbl(lang, "B1 Reduced R Reference (1.25·ηci·R)", "B1 Azaltılmış R Referansı (1.25·ηci·R)"),
            f"Rx'={_fmt(rcmp.get('b1_reduced_rx'), 3)} · Ry'={_fmt(rcmp.get('b1_reduced_ry'), 3)}",
        ))

    exec_table_rows = [
        [
            r.get("code"),
            _lbl(lang, _text(r.get("control_en")), _text(r.get("control_tr"))),
            r.get("clause"),
            f"{_int(r.get('evaluated'))} / {_int(r.get('expected'))}",
            _int(r.get("exceedances")),
            _int(r.get("held")),
            r.get("status"),
            r.get("note"),
        ]
        for r in exec_rows
    ]

    return "".join([
        '<section id="sec-cover">',
        f'<h2>{_esc(_lbl(lang, "0. Cover — Structural Design Basis & Spectrum (TBDY 2018)", "0. Kapak — Yapısal Tasarım Temeli ve Tasarım Spektrumu (TBDY 2018)"))}</h2>',
        _html_kv(cover_pairs),
        "</section>",
        '<section id="sec-r-page">',
        f'<h2>{_esc(_lbl(lang, "0.1 Entered R vs Selected R & Executive Control Summary", "0.1 Girilen R / Seçilen R Karşılaştırması ve Özet Kontrol Tablosu"))}</h2>',
        _html_kv(r_pairs),
        f'<h3>{_esc(_lbl(lang, "Executive Control Summary (With Explicit Denominators)", "Özet Kontrol Tablosu (Açık Payda ve Kapsam ile)"))}</h3>',
        f'<p class="muted">{_esc(_lbl(lang, "Zero-denominator controls are never reported as PASS; missing inputs remain HOLD.", "Paydası sıfır olan kontroller asla GEÇ/PASS olarak işaretlenmez; eksik girdiler HOLD olarak tutulur."))}</p>',
        _html_table(
            [
                _lbl(lang, "ID", "Kod"),
                _lbl(lang, "Control Family", "Kontrol Grubu"),
                _lbl(lang, "Clause", "Madde"),
                _lbl(lang, "Evaluated / Expected", "İncelenen / Beklenen"),
                _lbl(lang, "Exceedances", "Aşım"),
                _lbl(lang, "HOLD", "HOLD"),
                _lbl(lang, "Disposition", "Durum"),
                _lbl(lang, "Notes", "Açıklama"),
            ],
            exec_table_rows,
            _lbl(lang, "No control summary rows.", "Özet kontrol satırı yok."),
        ),
        "</section>",
    ])


def render_model_load_role_map_html(summary: Mapping[str, Any], *, lang: str = "en") -> str:
    """Render the model's sealed load-case and two-stage basement role map."""
    lang = normalize_report_lang(lang)
    formal = _m(summary.get("formal_report_sections")) or build_formal_report_sections(summary)
    rmap = _m(formal.get("model_load_role_map"))
    if not rmap:
        return ""
    cf = _m(rmap.get("combination_families"))
    a1_cases = ", ".join(_seq(rmap.get("a1_torsion_cases"))) or "—"
    if rmap.get("a1_non_seismic_case_flagged") is True:
        a1_cases += f" · {_lbl(lang, 'WARNING: NON_SEISMIC_CASE_FLAGGED', 'UYARI: NON_SEISMIC_CASE_FLAGGED')}"
    rows = [
        [_lbl(lang, "Preflight Profile ID", "Ön-Denetim Profil Kimliği"), rmap.get("profile_id") or "—"],
        [_lbl(lang, "Analysis Stage Mode", "Analiz Aşama Modu"), rmap.get("analysis_stage_mode") or "UNDECLARED"],
        [_lbl(lang, "Mass Source & Live Factor", "Kütle Kaynağı ve Hareketli Yük Çarpanı"), ", ".join(_seq(rmap.get("mass_source_names"))) or "—"],
        [_lbl(lang, "Modal Analysis Cases", "Modal Analiz Durumları"), ", ".join(_seq(rmap.get("modal_cases"))) or "—"],
        [_lbl(lang, "Spectrum Cases (Axes / Functions)", "Tepki Spektrumu Durumları (Eksen / Fonksiyon)"), ", ".join(_seq(rmap.get("spectrum_cases"))) or "—"],
        [_lbl(lang, "Equivalent Static Cases", "Eşdeğer Statik Deprem Durumları"), ", ".join(_seq(rmap.get("equivalent_static_cases"))) or "—"],
        [_lbl(lang, "Combination Families / 100-30 Audit", "Kombinasyon Aileleri / 100-30 Denetimi"), cf.get("summary") or "—"],
        [_lbl(lang, "A1 Torsion Source Cases", "A1 Burulma Kaynak Durumları"), a1_cases],
    ]
    return "".join([
        f'<h3>{_esc(_lbl(lang, "1.1.1 · Model Load Cases & Two-Stage Role Map", "1.1.1 · Model Yük Durumları ve İki Aşamalı Rol Haritası"))}</h3>',
        _html_table(
            [_lbl(lang, "Role / Parameter", "Rol / Parametre"), _lbl(lang, "Sealed Model Value", "Mühürlü Model Değeri")],
            rows,
            _lbl(lang, "No model load roles declared.", "Model yük rolü beyan edilmedi."),
        ),
    ])


def render_ts500_materials_html(summary: Mapping[str, Any], *, lang: str = "en") -> str:
    lang = normalize_report_lang(lang)
    formal = _m(summary.get("formal_report_sections")) or build_formal_report_sections(summary)
    mats = _m(formal.get("material_properties_ts500"))
    concretes = [_m(c) for c in _seq(mats.get("concrete_grades"))]
    steels = [_m(s) for s in _seq(mats.get("non_concrete_materials"))]
    rebar = _m(mats.get("rebar_reference"))
    if not concretes and not steels:
        return ""
    out: list[str] = [
        f'<h3>{_esc(_lbl(lang, "1.2.1 · TS 500 Design Material Properties (fck, fcd, fctd, k1, Ec, G)", "1.2.1 · TS 500 Tasarım Malzeme Özellikleri (fck, fcd, fctd, k1, Ec, G)"))}</h3>'
    ]
    if concretes:
        rows = [
            [
                c.get("material_name"),
                c.get("member_groups"),
                _fmt(c.get("fck_mpa"), 1),
                _fmt(c.get("gamma_c"), 2),
                _fmt(c.get("fcd_mpa"), 2),
                _fmt(c.get("fctk_mpa"), 3),
                _fmt(c.get("fctd_mpa"), 3),
                _fmt(c.get("k1"), 3),
                _fmt(c.get("ec_mpa"), 0),
                _fmt(c.get("nu"), 2),
                _fmt(c.get("g_mpa"), 0),
            ]
            for c in concretes
        ]
        out.append(_html_table(
            [
                _lbl(lang, "Concrete", "Beton Sınıfı"),
                _lbl(lang, "Members", "Eleman Grupları"),
                "fck (MPa)",
                "γc",
                "fcd (MPa)",
                "fctk (MPa)",
                "fctd (MPa)",
                "k1",
                "Ec (MPa)",
                "ν",
                "G (MPa)",
            ],
            rows,
            _lbl(lang, "No resolved concrete grades.", "Çözümlenmiş beton sınıfı yok."),
        ))
    if steels:
        s_rows = [
            [
                s.get("material_name"),
                s.get("member_type"),
                _int(s.get("member_count")),
                _fmt(s.get("table42_modifier"), 2),
                s.get("rc_design_scope"),
            ]
            for s in steels
        ]
        out.append(_html_table(
            [
                _lbl(lang, "Non-Concrete Material", "Betonarme Dışı Malzeme"),
                _lbl(lang, "Member Type", "Eleman Tipi"),
                _lbl(lang, "Count", "Adet"),
                _lbl(lang, "Table 4.2 Modifier", "Tablo 4.2 Çarpanı"),
                _lbl(lang, "RC Scope", "Betonarme Kapsamı"),
            ],
            s_rows,
            "",
        ))
    out.append(
        f'<p class="muted">{_esc(_lbl(lang, "Reinforcement steel reference:", "Donatı çeliği referansı:"))} '
        f'γs={_fmt(rebar.get("gamma_s"), 2)}, Es={_fmt(rebar.get("es_mpa"), 0)} MPa — {_esc(rebar.get("basis"))}</p>'
    )
    return "".join(out)


def render_table42_full_matrix_html(summary: Mapping[str, Any], *, lang: str = "en") -> str:
    lang = normalize_report_lang(lang)
    formal = _m(summary.get("formal_report_sections")) or build_formal_report_sections(summary)
    matrix = [_m(r) for r in _seq(formal.get("table42_full_matrix"))]
    if not matrix:
        return ""
    rows = [
        [
            _lbl(lang, _text(r.get("family_en")), _text(r.get("family_tr"))),
            r.get("axial_or_bending_target"),
            r.get("shear_target"),
            r.get("observed"),
            r.get("status"),
        ]
        for r in matrix
    ]
    return "".join([
        f'<h3>{_esc(_lbl(lang, "1.4.1 · Full TBDY 2018 Table 4.2 Effective Stiffness Matrix (9 Element Families)", "1.4.1 · Tam TBDY 2018 Tablo 4.2 Etkin Rijitlik Matrisi (9 Eleman Ailesi)"))}</h3>',
        _html_table(
            [
                _lbl(lang, "Element Family", "Eleman Ailesi"),
                _lbl(lang, "Axial / Bending Target", "Eksenel / Eğilme Hedefi"),
                _lbl(lang, "Shear Target", "Kesme Hedefi"),
                _lbl(lang, "Sealed Model Observation", "Mühürlü Model Gözlemi"),
                _lbl(lang, "Audit Status", "Denetim Durumu"),
            ],
            rows,
            _lbl(lang, "No Table 4.2 matrix rows.", "Tablo 4.2 matris satırı yok."),
        ),
    ])


def render_gamma_e_and_sway_note_html(summary: Mapping[str, Any], *, lang: str = "en") -> str:
    lang = normalize_report_lang(lang)
    formal = _m(summary.get("formal_report_sections")) or build_formal_report_sections(summary)
    ge = _m(formal.get("gamma_e_reconciliation"))
    flags = _m(ge.get("flags"))
    active_flags = ", ".join(k for k in ("A1", "A2", "A3", "B1", "B2", "B3") if flags.get(k)) or _lbl(lang, "None observed", "Gözlenen yok")
    pairs = [
        (_lbl(lang, "Table 3.6 Irregularities Triggered", "Tetiklenen Tablo 3.6 Düzensizlikleri"), active_flags),
        (_lbl(lang, "Required vs Observed γE (§4.8.4.1)", "Gerekli ve Gözlenen γE (§4.8.4.1)"), f"Required={_fmt(ge.get('required_gamma_e'), 2)} · Observed={_fmt(ge.get('observed_gamma_e'), 2)} ({ge.get('status')})"),
        (_lbl(lang, "Base Shear Scaling β (X / Y)", "Taban Kesme Ölçeği β (X / Y)"), f"βx={_fmt(ge.get('beta_x'), 3)} · βy={_fmt(ge.get('beta_y'), 3)}"),
        (_lbl(lang, "θII (TBDY §4.9.2) vs Q Sway (TS 500 §7.6)", "θII (TBDY §4.9.2) ve Q Ötelenme İndeksi (TS 500 §7.6)"), _lbl(lang, "Evaluated independently: θII_lim = 0.12·D/(Ch·R) governs seismic second-order amplification; TS 500 Q ≤ 0.05 governs column slenderness sway classification (no double amplification).", "Bağımsız değerlendirilir: θII_lim = 0.12·D/(Ch·R) deprem ikinci mertebe büyütmesini; TS 500 Q ≤ 0.05 kolon narinlik ötelenme sınıfını belirler (çifte büyütme yapılmaz).")),
    ]
    return "".join([
        f'<h3>{_esc(_lbl(lang, "2.0 · γE Irregularity Reconciliation & θII / Q Separation", "2.0 · γE Düzensizlik Mutabakatı ve θII / Q Ayrımı"))}</h3>',
        _html_kv(pairs),
    ])


def report_chrome_labels(lang: str = "en") -> dict[str, str]:
    """Localized chrome titles & headings while preserving strict machine invariants."""
    lang = normalize_report_lang(lang)
    return {
        "html_lang": "tr" if lang == "tr" else "en",
        "doc_title_prefix": _lbl(lang, "Engineer Summary", "Mühendis Hesap Özeti Raporu"),
        "h1": _lbl(lang, "Engineer Summary Report", "TBDY 2018 & TS 500 Mühendis Hesap Özeti Raporu"),
        "subtitle": _lbl(
            lang,
            "Read-only single-authority projection of the sealed TBDY-Next report payload. No recalculation is performed by this document.",
            "Mühürlü TBDY-Next rapor yükünün salt-okunur tek-otorite projeksiyonu. Bu belge herhangi bir yeniden hesaplama yapmaz.",
        ),
        "preflight_heading": _lbl(lang, "Pre-Flight Audit Gate:", "Analiz Öncesi Denetim Kapısı:"),
        "release_gate_title": _lbl(lang, "Formal Release Gate (G1–G7 · Fail-Closed)", "Resmî Serbest Bırakma Kapısı (G1–G7 · Güvenli-Kapalı)"),
        "supervisor_title": _lbl(lang, "Supervisor / GAP closure status", "Denetçi / GAP Kapanış Durumu"),
        "part_a": _lbl(lang, "Part A — Delivered Engineering Scope & Calculations", "Bölüm A — Teslim Edilen Mühendislik Kapsamı ve Hesaplar"),
        "part_b": _lbl(lang, "Part B — Pending / Missing ETABS Inputs (HOLD_MISSING_INPUT)", "Bölüm B — Bekleyen / Eksik ETABS Girdileri (HOLD_MISSING_INPUT)"),
        "sec_2": _lbl(lang, "2. Global Response, Base Shear (V08 Beta), Storey Shears & Drifts", "2. Global Davranış, Taban Kesme (V08 Beta), Kat Kesmeleri ve Ötelemeler"),
        "sec_4": _lbl(lang, "4. Columns — Axial, Shear, PMM & Reinforcement Schedule", "4. Kolonlar — Eksenel, Kesme, PMM ve Donatı Çizelgesi"),
        "sec_5": _lbl(lang, "5. Beams & Coupling Beams", "5. Kirişler ve Bağ Kirişleri"),
        "sec_6": _lbl(lang, "6. Shear Walls (Boundary Zone, Axial, Shear, Friction, PMM) & Supports", "6. Perdeler (Başlık Bölgesi, Eksenel, Kesme, Sürtünme, PMM), Döşemeler ve Temel"),
        "delivered_cards_prefix": _lbl(lang, "8. Delivered & Linked V-Cards", "8. Teslim Edilen ve Bağlı V-Kartları"),
        "held_cards_prefix": _lbl(lang, "Pending / Missing ETABS Inputs", "Bekleyen / Eksik ETABS Girdileri"),
        "footer_prefix": _lbl(lang, "Read-only engineer summary", "Salt-okunur mühendis hesap özeti"),
        "footer_audit_link": _lbl(lang, "Full forensic audit print remains available at", "Tam adli denetim çıktısı için bağlantı:"),
    }
