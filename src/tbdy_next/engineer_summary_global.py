"""Chapter 2 global-response pure-projection helpers and HTML renderers.

Extracted from ``engineer_summary_report.py`` without altering any output byte:
  * V08 modal base-shear scaling (beta_E) and V07 storey shears
  * TS 500 §7.6.2.1 Eq. (7.13) story sway index (phi / Q) and uncracked bounds
  * GAP-018 non-simultaneous RSA Max/Min spectral demand policy & triage
"""
from __future__ import annotations

import html
import math
from typing import Any, Mapping, Sequence

from .case_roles import resolve_case_roles

_TABLE_LIMIT = 150


def _m(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _seq(value: Any) -> list[Any]:
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return list(value)
    return []


def _text(value: Any) -> str:
    if value is None:
        return ""
    return str(value)


def _short(value: Any, limit: int = 320) -> str:
    text = " ".join(_text(value).split())
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value) if math.isfinite(float(value)) else None
    text = str(value).strip().replace("%", "").replace(",", ".")
    if not text:
        return None
    try:
        parsed = float(text)
    except ValueError:
        return None
    return parsed if math.isfinite(parsed) else None


def _int(value: Any, default: int = 0) -> int:
    parsed = _num(value)
    return int(round(parsed)) if parsed is not None else default


def _count_map(value: Any) -> dict[str, int]:
    return {str(key): _int(val) for key, val in _m(value).items()}


def _esc(value: Any) -> str:
    return html.escape(_text(value), quote=True)


def _fmt(value: Any, digits: int = 4) -> str:
    parsed = _num(value)
    if parsed is None:
        return _text(value)
    return f"{parsed:.{digits}f}"


def _kv(pairs: Sequence[tuple[str, Any]]) -> str:
    rows = "".join(f"<tr><th>{_esc(key)}</th><td>{_esc(val)}</td></tr>" for key, val in pairs)
    return f'<table class="kv"><tbody>{rows}</tbody></table>'


def _table(headers: Sequence[str], rows: Sequence[Sequence[Any]], empty: str = "None.") -> str:
    if not rows:
        return f'<p class="muted">{_esc(empty)}</p>'
    head = "".join(f"<th>{_esc(header)}</th>" for header in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{_esc(cell)}</td>" for cell in row) + "</tr>"
        for row in rows
    )
    return f'<table class="data"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


def _truncation_note(shown: int, total: int, label: str) -> str:
    if total > shown:
        return f'<p class="muted">Showing {shown} of {total} {label}.</p>'
    return ""


def extract_beta_scaling(report: Mapping[str, Any]) -> dict[str, Any]:
    scaling = _m(report.get("modal_base_shear_scaling"))
    directions: list[dict[str, Any]] = []
    for item in _seq(scaling.get("directions")):
        d = _m(item)
        directions.append({
            "axis": _text(d.get("axis")),
            "modal_case": _text(d.get("modal_case")),
            "static_case": _text(d.get("static_case")),
            "equivalent_base_shear_kn": _text(d.get("equivalent_base_shear_kn")),
            "minimum_modal_base_shear_kn": _text(d.get("minimum_modal_base_shear_kn")),
            "modal_base_shear_kn": _text(d.get("modal_base_shear_kn")),
            "modal_to_equivalent_ratio": _text(d.get("modal_to_equivalent_ratio")),
            "required_scale_factor": _text(d.get("required_scale_factor")),
            "applied_trans_acc_sf": _text(d.get("applied_trans_acc_sf")),
            "recommended_trans_acc_sf": _text(d.get("recommended_trans_acc_sf")),
            "scaling_required": bool(d.get("scaling_required")),
            "status": _text(d.get("status")),
        })
    return {
        "status": _text(scaling.get("status")),
        "code_ref": _text(scaling.get("code_ref")),
        "governing_gamma_e": _text(scaling.get("governing_gamma_e")),
        "gamma_e_basis": _short(scaling.get("gamma_e_basis")),
        "any_scaling_required": bool(scaling.get("any_scaling_required")),
        "evaluated_directions": scaling.get("evaluated_directions"),
        "beta_x": scaling.get("beta_x"),
        "beta_y": scaling.get("beta_y"),
        "directions": directions,
    }


def extract_storey_shears(report: Mapping[str, Any], theta_rows: Sequence[Sequence[str]]) -> dict[str, Any]:
    roles = resolve_case_roles(_m(report.get("source_snapshot")).get("case_roles"))
    eq = _m(report.get("equivalent_storey_forces"))
    by_story: dict[str, dict[str, Any]] = {}

    def entry(story: str) -> dict[str, Any]:
        return by_story.setdefault(story, {
            "story": story,
            "height_m": "",
            "weight_kn": "",
            "fi_x_kn": "",
            "v_static_x_kn": "",
            "v_modal_x_kn": "",
            "fi_y_kn": "",
            "v_static_y_kn": "",
            "v_modal_y_kn": "",
        })

    for item in _seq(eq.get("directions")):
        d = _m(item)
        axis = _text(d.get("axis")).upper()
        for row_item in _seq(d.get("rows")):
            r = _m(row_item)
            story = _text(r.get("story"))
            if not story:
                continue
            e = entry(story)
            if not e["height_m"]:
                e["height_m"] = _text(r.get("height_above_base_m"))
            if not e["weight_kn"]:
                e["weight_kn"] = _text(r.get("weight_kn") or r.get("wi_kn"))
            fi = r.get("fi_kn") if r.get("fi_kn") is not None else r.get("etabs_fi_kn")
            if axis == "X":
                e["fi_x_kn"] = _text(fi)
                e["v_static_x_kn"] = _text(r.get("cut_kn"))
            elif axis == "Y":
                e["fi_y_kn"] = _text(fi)
                e["v_static_y_kn"] = _text(r.get("cut_kn"))

    for row in theta_rows:
        if len(row) < 5:
            continue
        story = _text(row[0])
        if not story:
            continue
        e = entry(story)
        label = _text(row[1])
        if label.startswith(roles["spectrum_case_x"]):
            e["v_modal_x_kn"] = _text(row[4])
        elif label.startswith(roles["spectrum_case_y"]):
            e["v_modal_y_kn"] = _text(row[4])

    for item in _seq(_m(report.get("story_drift")).get("items")):
        row = _m(item)
        story = _text(row.get("story"))
        if not story:
            continue
        e = entry(story)
        if not e["height_m"] and row.get("height_m") is not None:
            e["height_m"] = _text(row.get("height_m"))

    weight = _text(eq.get("weight_kn"))
    if not weight:
        weights = [_num(_m(row).get("weight_kn")) for row in by_story.values()]
        if weights and all(value is not None for value in weights):
            weight = str(sum(weights))
    return {"weight_kn": weight, "rows": list(by_story.values())}


def _lbl(lang: str, en: str, tr: str) -> str:
    norm = str(lang or "en").strip().lower()
    if norm == "tr":
        return tr
    if norm == "bilingual":
        return f"{tr} / {en}" if tr != en else en
    return en


def render_beta_and_shears_html(behavior: Mapping[str, Any], *, lang: str = "en") -> list[str]:
    out: list[str] = []
    scaling = _m(behavior.get("modal_base_shear_scaling"))
    directions = _seq(scaling.get("directions"))

    if directions:
        out.append("<h3>1.1 · TBDY 4.8.3.1 Base Shear &amp; Modal Scaling (V08 &beta;<sub>E</sub>)</h3>")
        rows: list[list[str]] = []
        for item in directions:
            d = _m(item)
            gamma_e = d.get("gamma_e") or scaling.get("governing_gamma_e")
            rows.append([
                _text(d.get("axis")),
                f"{_text(d.get('modal_case'))} / {_text(d.get('static_case'))}",
                _fmt(d.get("equivalent_base_shear_kn"), 2),
                _fmt(gamma_e, 2),
                _fmt(d.get("minimum_modal_base_shear_kn"), 2),
                _fmt(d.get("modal_base_shear_kn"), 2),
                _fmt(d.get("modal_to_equivalent_ratio"), 4),
                _fmt(d.get("required_scale_factor"), 4),
                _fmt(d.get("applied_trans_acc_sf"), 4),
                _fmt(d.get("recommended_trans_acc_sf"), 4),
                _text(d.get("status")),
            ])
        out.append(_table(["Axis", "Modal / Static", "VtE (kN)", "gamma_E", "gamma_E * VtE (kN)", "Vt Modal (kN)", "Vt / VtE", "Beta_E", "Current SF", "Recommended SF", "Status"], rows))
        basis = _short(scaling.get("gamma_e_basis"))
        if basis:
            out.append(f'<p class="muted"><strong>gamma_E basis:</strong> {_esc(basis)}</p>')

    shears = _m(behavior.get("storey_shears"))
    shear_rows = _seq(shears.get("rows"))
    if shear_rows:
        out.append(
            f"<h3>{_esc(_lbl(lang, '1.2 · Storey Shears (V07 Static & Modal Bottom V)', '1.2 · Kat Kesmeleri (V07 Statik ve Modal Taban V)'))}</h3>"
        )
        rows = []
        for item in shear_rows:
            r = _m(item)
            def _shear_cell(value: Any, *, missing: str) -> str:
                text = _text(value).strip()
                return text if text else missing

            static_missing = any(
                not _text(r.get(key)).strip()
                for key in ("height_m", "weight_kn", "fi_x_kn", "v_static_x_kn", "fi_y_kn", "v_static_y_kn")
            )
            rows.append([
                _text(r.get("story")),
                _shear_cell(r.get("height_m"), missing="HOLD_MISSING_INPUT"),
                _shear_cell(r.get("weight_kn"), missing="HOLD_MISSING_INPUT"),
                _shear_cell(r.get("fi_x_kn"), missing="HOLD_MISSING_INPUT"),
                _shear_cell(r.get("v_static_x_kn"), missing="HOLD_MISSING_INPUT"),
                _fmt(r.get("v_modal_x_kn"), 2),
                _shear_cell(r.get("fi_y_kn"), missing="HOLD_MISSING_INPUT"),
                _shear_cell(r.get("v_static_y_kn"), missing="HOLD_MISSING_INPUT"),
                _fmt(r.get("v_modal_y_kn"), 2),
            ])
        out.append(_table(["Storey", "h (m)", "Wi (kN)", "Fi,X (kN)", "V_static,X (kN)", "V_modal,X (kN)", "Fi,Y (kN)", "V_static,Y (kN)", "V_modal,Y (kN)"], rows))
        if any(
            not _text(_m(item).get(key)).strip()
            for item in shear_rows
            for key in ("height_m", "weight_kn", "fi_x_kn", "v_static_x_kn", "fi_y_kn", "v_static_y_kn")
        ):
            out.append(
                '<p class="muted">V07 static storey-shear fields are incomplete on this sealed run. '
                'Empty static cells are HOLD_MISSING_INPUT, not a completed V07 comparison. Modal bottom shears remain source observations.</p>'
            )

    return out


def extract_story_sway_summary(report: Mapping[str, Any]) -> dict[str, Any]:
    sway = _m(_m(report.get("building_design")).get("story_sway_index"))
    if not sway:
        return {}
    unc = _m(sway.get("uncracked_reconciliation"))
    unc_by_key: dict[tuple[str, str], Mapping[str, Any]] = {}
    for row in _seq(unc.get("by_story")):
        rm = _m(row)
        s, d = _text(rm.get("story")), _text(rm.get("direction"))
        if s and d:
            unc_by_key[(s, d)] = rm
    projected_rows: list[dict[str, Any]] = []
    max_phi_q: float | None = None
    for row in _seq(sway.get("by_story")):
        rm = _m(row)
        s, d = _text(rm.get("story")), _text(rm.get("direction"))
        phi_q = _num(rm.get("phi_q_max"))
        if phi_q is not None and (max_phi_q is None or phi_q > max_phi_q):
            max_phi_q = phi_q
        um = unc_by_key.get((s, d), {})
        projected_rows.append({
            "story": s,
            "direction": d,
            "phi_q_max": phi_q,
            "numerical_branch": _text(rm.get("numerical_branch")),
            "status": _text(rm.get("status")),
            "engineering_classification": _text(rm.get("engineering_classification")),
            "phi_q_uncracked_upper_bound": _num(um.get("phi_q_uncracked_upper_bound")),
            "uncracked_disposition": _text(um.get("disposition")),
        })
    wall_gate = _m(sway.get("wall_qualification_gate"))
    return {
        "expected": _int(sway.get("expected")),
        "evaluated": _int(sway.get("evaluated")),
        "held": _int(sway.get("held")),
        "phi_limit": _num(unc.get("threshold")) or 0.05,
        "max_phi_q": max_phi_q,
        "engineering_classification": _text(sway.get("engineering_classification")),
        "motor_sway_policy_changed": bool(sway.get("motor_sway_policy_changed", False)),
        "analysis_generation_proven": bool(sway.get("analysis_generation_proven", False)),
        "wall_gate_passed": bool(wall_gate.get("passed", False)),
        "wall_gate_blockers": [_text(b) for b in _seq(wall_gate.get("blockers"))],
        "uncracked_basis": _text(unc.get("basis")),
        "uncracked_max_factor": _num(unc.get("max_effective_stiffness_factor")),
        "uncracked_disposition_counts": _count_map(unc.get("disposition_counts")),
        "by_story": projected_rows,
    }


def render_story_sway_html(behavior: Mapping[str, Any]) -> list[str]:
    sway = _m(behavior.get("story_sway_index"))
    if _int(sway.get("expected")) <= 0:
        return []
    limit = _num(sway.get("phi_limit")) or 0.05
    kv = _kv([
        ("Sway rows evaluated / expected", f"{_int(sway.get('evaluated'))} / {_int(sway.get('expected'))} (held: {_int(sway.get('held'))})"),
        ("Max phi_Q (cracked)", f"{_fmt(sway.get('max_phi_q'), 5) or '—'} (limit: {_fmt(limit, 3)})"),
        ("Classification", sway.get("engineering_classification") or "—"),
        ("Motor sway policy changed", "Yes" if sway.get("motor_sway_policy_changed") else "No"),
        ("Wall gate", "PASS" if sway.get("wall_gate_passed") else (", ".join(_seq(sway.get("wall_gate_blockers"))) or "HOLD")),
        ("Uncracked bound basis", f"{sway.get('uncracked_basis')} (max factor: {_fmt(sway.get('uncracked_max_factor'), 2)})" if sway.get("uncracked_basis") else "—"),
    ])
    table_rows = []
    for row in _seq(sway.get("by_story")):
        rm = _m(row)
        table_rows.append([
            rm.get("story"),
            rm.get("direction"),
            _fmt(rm.get("phi_q_max"), 5) if rm.get("phi_q_max") is not None else "—",
            _fmt(limit, 3),
            rm.get("numerical_branch") or "—",
            _fmt(rm.get("phi_q_uncracked_upper_bound"), 5) if rm.get("phi_q_uncracked_upper_bound") is not None else "—",
            rm.get("uncracked_disposition") or "—",
            rm.get("status") or "—",
        ])
    return [
        "<h3>TS 500 §7.6.2.1 Eq. (7.13) Story Sway Index (φ / Q) &amp; Uncracked Reconciliation</h3>",
        kv,
        _table(
            ["Storey", "Dir", "φ_Q (Cracked)", "Limit", "Branch", "φ_Q Uncracked Bound", "Uncracked Disposition", "Status"],
            table_rows[:_TABLE_LIMIT],
            "No story sway index rows supplied.",
        ),
        _truncation_note(min(len(table_rows), _TABLE_LIMIT), len(table_rows), "story sway index rows"),
    ]


def extract_spectral_demand_policy(report: Mapping[str, Any]) -> dict[str, Any]:
    sp = _m(_m(report.get("building_design")).get("spectral_demand_policy"))
    cols = _m(sp.get("columns_pmm_envelope"))
    beams = _m(sp.get("beams_uls_spectral_bounds"))
    walls = _m(sp.get("walls_pmm_boxes"))
    return {
        "schema": _text(sp.get("schema")),
        "status": _text(sp.get("status")),
        "simultaneity_basis": _text(sp.get("simultaneity_basis")),
        "physical_simultaneity_reconstructed": bool(sp.get("physical_simultaneity_reconstructed")),
        "failed_bound_is_physical_failure": bool(sp.get("failed_bound_is_physical_failure")),
        "engineer_policy_acceptance": _text(sp.get("engineer_policy_acceptance")) or "PENDING",
        "total_bound_review_items": _int(sp.get("total_bound_review_items")),
        "result_sha256": _text(sp.get("result_sha256")),
        "columns_pmm_envelope": {
            "expected": _int(cols.get("expected")),
            "sufficient_bound_within_capacity": _int(cols.get("sufficient_bound_within_capacity")),
            "bound_review_required": _int(cols.get("bound_review_required")),
            "numeric_unresolved": _int(cols.get("numeric_unresolved")),
            "absent_or_held": _int(cols.get("absent_or_held")),
            "max_bounding_utilization": _num(cols.get("max_bounding_utilization")),
            "review_members": [_m(r) for r in _seq(cols.get("review_members"))[:15]],
        },
        "beams_uls_spectral_bounds": {
            "expected": _int(beams.get("expected")),
            "uls_qualified": _int(beams.get("uls_qualified")),
            "proven_signed_exceedance": _int(beams.get("proven_signed_exceedance")),
            "bound_review_required": _int(beams.get("bound_review_required")),
            "bound_review_axial_box_only": _int(beams.get("bound_review_axial_box_only")),
            "bound_review_shear_torsion_or_long": _int(beams.get("bound_review_shear_torsion_or_long")),
            "scope_incomplete_or_unverified": _int(beams.get("scope_incomplete_or_unverified")),
            "review_members": [_m(r) for r in _seq(beams.get("review_members"))[:15]],
        },
        "walls_pmm_boxes": {
            "evaluated_boxes": _int(walls.get("evaluated_boxes")),
            "sufficient_bound_within_capacity": _int(walls.get("sufficient_bound_within_capacity")),
            "bound_review_required": _int(walls.get("bound_review_required")),
            "max_box_utilization": _num(walls.get("max_box_utilization")),
            "review_sections": [_m(r) for r in _seq(walls.get("review_sections"))[:15]],
        },
    }


def render_spectral_policy_html(behavior: Mapping[str, Any]) -> list[str]:
    sp = _m(behavior.get("spectral_demand_policy"))
    if not sp or _text(sp.get("status")) == "SPECTRAL_BOUNDS_NOT_EVALUATED":
        return []
    cols = _m(sp.get("columns_pmm_envelope"))
    beams = _m(sp.get("beams_uls_spectral_bounds"))
    walls = _m(sp.get("walls_pmm_boxes"))
    review_rows: list[tuple[float, list[Any]]] = []
    for r in _seq(cols.get("review_members")):
        rm = _m(r)
        ratio = _num(rm.get("max_bounding_utilization"))
        lbl = f"{rm.get('label')} / {rm.get('member_id')}" if rm.get("label") else str(rm.get("member_id") or "")
        review_rows.append((
            ratio if ratio is not None else -1.0,
            ["Column 8-corner PMM", lbl, rm.get("story") or "—", _fmt(ratio, 3) or "—", rm.get("governing_combination") or rm.get("status") or "—"],
        ))
    for r in _seq(beams.get("review_members")):
        rm = _m(r)
        ratio = _num(rm.get("governing_bound_ratio"))
        lbl = f"{rm.get('label')} / {rm.get('member_id')}" if rm.get("label") else str(rm.get("member_id") or "")
        cls = "Axial interval-box only" if rm.get("box_only") is True else "Shear/torsion/longitudinal bound"
        review_rows.append((
            ratio if ratio is not None else -1.0,
            ["Beam ULS bound", lbl, rm.get("story") or "—", _fmt(ratio, 3) or "—", cls],
        ))
    for r in _seq(walls.get("review_sections")):
        rm = _m(r)
        ratio = _num(rm.get("upper_utilization"))
        review_rows.append((
            ratio if ratio is not None else -1.0,
            ["Wall pier PMM box", rm.get("pier") or "—", rm.get("story") or "—", _fmt(ratio, 3) or "—", rm.get("status") or "PMM_BOX_INCONCLUSIVE"],
        ))
    review_rows.sort(key=lambda x: -x[0])
    return [
        "<h3>Spectral Demand Simultaneity &amp; Conservative Bound Policy (GAP-018 · RSA Max/Min)</h3>",
        _kv([
            ("Policy status", sp.get("status") or "—"),
            ("Basis (non-simultaneous)", "RSA Max/Min interval bound — conservative bound exceedance is NOT alone a proven physical failure"),
            ("Columns 8-corner PMM", f"{_int(cols.get('sufficient_bound_within_capacity'))} within · {_int(cols.get('bound_review_required'))} review · {_int(cols.get('numeric_unresolved'))} unresolved / {_int(cols.get('expected'))}"),
            ("Beams ULS spectral bounds", f"{_int(beams.get('uls_qualified'))} qual · {_int(beams.get('proven_signed_exceedance'))} signed exc · {_int(beams.get('bound_review_required'))} review ({_int(beams.get('bound_review_axial_box_only'))} box-only, {_int(beams.get('bound_review_shear_torsion_or_long'))} shear/torsion/long) / {_int(beams.get('expected'))}"),
            ("Walls pier PMM boxes", f"{_int(walls.get('sufficient_bound_within_capacity'))} within · {_int(walls.get('bound_review_required'))} review / {_int(walls.get('evaluated_boxes'))}"),
            ("Engineer policy acceptance", sp.get("engineer_policy_acceptance") or "PENDING"),
        ]),
        _table(
            ["Family", "Member / Pier", "Storey", "Governing Ratio", "Classification / Note"],
            [row for _, row in review_rows[:15]],
            "No conservative spectral-bound review items recorded.",
        ),
    ]


__all__ = [
    "extract_beta_scaling",
    "extract_spectral_demand_policy",
    "extract_story_sway_summary",
    "extract_storey_shears",
    "render_beta_and_shears_html",
    "render_spectral_policy_html",
    "render_story_sway_html",
]
