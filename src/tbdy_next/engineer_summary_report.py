"""Engineer Summary Report: single-authority, read-only projection layer.

Builds a compact JSON summary and a self-contained, A4-printable HTML
document from the payload returned by ``build_complete_report(root, run_id)``.

Design rules enforced here:
  * No recalculation of any engineering quantity.
  * No fabricated pass / compliance claims.
  * Missing or legacy sections degrade to empty values, never raise.
  * HTML is fully self-contained (inline CSS, no scripts, no external refs).
"""

from __future__ import annotations

import html
import math
import re
from typing import Any, Mapping, Sequence

from .case_roles import resolve_case_roles
from .engineering.preflight_diagnostics import build_diagnostic_panel
from .report_projection_labels import display_release_gate_reason, remap_diagnostic_panel_row
from .engineer_summary_global import (
    extract_beta_scaling as _extract_beta_scaling,
    extract_spectral_demand_policy as _extract_spectral_demand_policy,
    extract_story_sway_summary as _extract_story_sway_summary,
    extract_storey_shears as _extract_storey_shears,
    render_beta_and_shears_html as _render_beta_and_shears_html,
    render_spectral_policy_html as _render_spectral_policy_html,
    render_story_sway_html as _render_story_sway_html,
)

from .engineer_summary_formal_report import (
    build_formal_report_sections,
    normalize_report_lang,
    render_cover_and_r_page_html,
    render_formal_report_toc_html,
    render_gamma_e_and_sway_note_html,
    render_hold_triage_html,
    render_table42_full_matrix_html,
    render_ts500_materials_html,
    report_chrome_labels,
)
from .engineer_summary_superstructure import (
    build_beam_engineering,
    build_column_engineering,
    build_drifts_periods_diaphragm,
    build_irregularities,
    build_joints_and_scwb,
    build_seismic_and_modal,
    build_wall_boundaries_summary,
    build_wall_overturning_alpha_s,
    render_beam_engineering_html,
    render_column_engineering_html,
    render_drifts_periods_diaphragm_html,
    render_irregularities_html,
    render_joints_and_scwb_html,
    render_seismic_and_modal_html,
    render_wall_boundaries_html,
    render_wall_overturning_alpha_s_html,
)

SCHEMA = "tbdy.next.engineer-summary.v1"

RELEASE_NOT_READY = "NOT_READY"
COMPLIANCE_NOT_PROVEN = "NOT_PROVEN"

_DETAIL_LIMIT = 300
_TABLE_LIMIT = 150
_MAX_CRITICAL_COLUMNS = 40
_MAX_NON_QUALIFIED_BEAMS = 60
_MAX_GOVERNING_BEAMS = 25

_PASS_TOKENS = {
    "OK",
    "PASS",
    "PASSED",
    "SATISFIED",
    "SATISFIES",
    "TRUE",
    "MET",
    "ULS_QUALIFIED",
}


# ---------------------------------------------------------------------------
# Defensive primitive helpers
# ---------------------------------------------------------------------------
def _m(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _coverage_pct(evaluated: int, expected: int) -> float | None:
    if expected > 0:
        return round(100.0 * evaluated / expected, 1)
    return None


def _seq(value: Any) -> list[Any]:
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return list(value)
    return []


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return value
    return str(value)


def _short(value: Any, limit: int = _DETAIL_LIMIT) -> str:
    text = _text(value).strip()
    if len(text) <= limit:
        return text
    return text[: max(limit - 1, 0)] + "\u2026"


def _scalar(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return _text(value)


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _num(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    else:
        try:
            number = float(str(value).strip())
        except (TypeError, ValueError):
            return None
    return number if math.isfinite(number) else None


def _fmt(value: Any, digits: int = 3) -> str:
    number = _num(value)
    if number is None:
        return _text(value)
    if number.is_integer():
        return str(int(number))
    return f"{number:.{digits}f}"


def _is_failed(value: Any) -> bool:
    return "FAIL" in _text(value).strip().upper()


def _is_passed(value: Any) -> bool:
    return _text(value).strip().upper() in _PASS_TOKENS


def _join_detail(*values: Any) -> str:
    parts: list[str] = []
    for value in values:
        if isinstance(value, str):
            parts.append(value)
        else:
            parts.extend(_text(item) for item in _seq(value))
    return _short("; ".join(part.strip() for part in parts if part.strip()))


def _count_map(value: Any) -> dict[str, int]:
    return {str(key): _int(raw) for key, raw in _m(value).items()}


def _format_tie_label(row: Mapping[str, Any]) -> str:
    dia = _num(row.get("tie_diameter_mm"))
    spc = _num(row.get("confinement_spacing_mm"))
    legs2 = _int(row.get("legs_v2"))
    legs3 = _int(row.get("legs_v3"))
    if dia is None or spc is None:
        return ""
    base = f"Ø{int(dia)}/{int(spc)}"
    if legs2 and legs3:
        return f"{base} ({legs2}x{legs3}L)"
    return base


# ---------------------------------------------------------------------------
# Section builders (pure projections)
# ---------------------------------------------------------------------------
def _build_provenance(report: Mapping[str, Any]) -> dict[str, str]:
    provenance = _m(report.get("source_provenance"))
    snapshot = _m(report.get("source_snapshot"))
    dsp = _m(report.get("design_stage_provenance"))
    method = _m(dsp.get("method"))
    return {
        "input_sha256": _text(provenance.get("input_sha256")),
        "results_sha256": _text(snapshot.get("results_sha256") or dsp.get("snapshot_results_sha256")),
        "snapshot_sha256": _text(snapshot.get("snapshot_sha256") or method.get("package_sha256")),
        "configuration_sha256": _text(method.get("configuration_sha256")),
        "method_schema": _text(method.get("schema")),
        "python_version": _text(method.get("python_version")),
    }


def _build_supervisor_closure(report: Mapping[str, Any]) -> dict[str, Any]:
    building = _m(report.get("building_design"))
    g1 = _m(building.get("g1_contract"))
    g2 = _m(building.get("g2_contract"))
    g1_rows = []
    for gap, values in _m(g1.get("gaps")).items():
        row = _m(values)
        g1_rows.append({
            "gap": str(gap),
            "ready_for_review": row.get("closure_ready"),
            "supervisor_decision": row.get("supervisor_approval") or row.get("status") or "PENDING",
        })
    g2_rows = []
    for gap, values in _m(g2.get("gaps")).items():
        row = _m(values)
        g2_rows.append({
            "gap": str(gap),
            "status": row.get("status"),
            "ready_for_review": row.get("closure_ready"),
        })
    return {
        "g1_rows": g1_rows,
        "g2_rows": g2_rows,
        "note": "G1 pre-flight PASS is not GAP closure. Supervisor decisions remain PENDING unless the main report records otherwise.",
        "main_report_pointer": "report.html sections: G1 Supervisor closure candidates; G2 Supervisor review.",
    }


def _build_physical_scope(report: Mapping[str, Any]) -> dict[str, Any]:
    scope = _m(report.get("physical_story_scope"))
    stories: list[dict[str, Any]] = []
    for item in _seq(scope.get("stories")):
        row = _m(item)
        stories.append({
            "story": _text(row.get("story")),
            "frames": _int(row.get("frames")),
            "areas": _int(row.get("areas")),
            "joints": _int(row.get("joints")),
        })
    object_counts = {str(key): _scalar(value) for key, value in _m(scope.get("object_counts")).items()}
    return {
        "story_count": _int(scope.get("physical_story_count"), len(stories)),
        "stories": stories,
        "object_counts": object_counts,
    }


def _build_coverage(report: Mapping[str, Any]) -> dict[str, Any]:
    accounting = _m(report.get("v01_v36_accounting"))
    cards = _seq(accounting.get("cards"))
    disposition_counts = _count_map(accounting.get("disposition_counts"))

    delivered_cards: list[dict[str, str]] = []
    held_cards: list[dict[str, str]] = []
    for item in cards:
        card = _m(item)
        entry = {
            "card": _text(card.get("card")),
            "disposition": _text(card.get("disposition")),
            "evaluated": _text(card.get("evaluated")),
            "expected": _text(card.get("expected")),
            "source": _text(card.get("source")),
            "result_path": _text(card.get("result_path")),
            "detail": _short(card.get("detail")),
        }
        key = entry["disposition"].strip().upper()
        if key.startswith("HOLD") or "MISSING" in key:
            held_cards.append(entry)
        elif "DELIVER" in key or "LINKED" in key:
            delivered_cards.append(entry)
        else:
            held_cards.append(entry)

    delivered_count = sum(
        count
        for key, count in disposition_counts.items()
        if "DELIVER" in key.upper() or "LINKED" in key.upper()
    )
    held_count = sum(
        count
        for key, count in disposition_counts.items()
        if key.upper().startswith("HOLD") or "MISSING" in key.upper()
    )
    if not delivered_count and not held_count:
        delivered_count = len(delivered_cards)
        held_count = len(held_cards)

    supplied = [_text(item) for item in _seq(accounting.get("supplemental_sources_supplied")) if _text(item)]
    return {
        "card_count": _int(accounting.get("card_count"), len(cards)),
        "disposition_counts": disposition_counts,
        "delivered_count": delivered_count,
        "held_count": held_count,
        "supplemental_sources_supplied": supplied,
        "delivered_cards": delivered_cards,
        "held_cards": held_cards,
    }


def _build_global_behavior(report: Mapping[str, Any]) -> dict[str, Any]:
    modal = _m(report.get("modal_mass_table"))
    drift = _m(report.get("story_drift"))
    theta = _m(report.get("storey_theta_table"))
    drift_items = _seq(drift.get("items"))
    theta_rows = [[_text(cell) for cell in _seq(row)] for row in _seq(theta.get("rows"))]

    max_theta = None
    for row in theta_rows:
        if len(row) > 6:
            val = _num(row[6])
            if val is not None and (max_theta is None or val > max_theta):
                max_theta = val

    return {
        "modal_note": _short(modal.get("note")),
        "drift_summary": {
            "evaluated_count": _int(drift.get("evaluated_story_case_direction_count"), len(drift_items)),
            "expected_count": _int(drift.get("expected_story_case_direction_count")),
            "item_count": len(drift_items),
            "shown_row_count": len(drift_items),
            "primary_direction_count": sum(1 for item in drift_items if _m(item).get("primary_direction")),
        },
        "modal_base_shear_scaling": _extract_beta_scaling(report),
        "storey_shears": _extract_storey_shears(report, theta_rows),
        "storey_theta": {
            "title": _text(theta.get("title")),
            "headers": [_text(header) for header in _seq(theta.get("headers"))],
            "rows": theta_rows,
            "max_theta_ii": max_theta,
            "note": _short(theta.get("note")),
        },
        **({"story_sway_index": _extract_story_sway_summary(report)}
           if _m(_m(report.get("building_design")).get("story_sway_index")) else {}),
        **({"spectral_demand_policy": _extract_spectral_demand_policy(report)}
           if _m(_m(report.get("building_design")).get("spectral_demand_policy")) else {}),
    }


def _build_columns(report: Mapping[str, Any]) -> dict[str, Any]:
    design = _m(report.get("building_design"))
    schedule = _m(report.get("column_candidate_schedule"))
    schedule_rows = _seq(schedule.get("rows"))
    schedule_by_id = {_text(_m(r).get("member_id")): _m(r) for r in schedule_rows}
    status_counts = _count_map(design.get("column_status_counts"))

    columns = _seq(design.get("columns"))
    by_storey: dict[str, dict[str, int]] = {}
    failed_columns: list[dict[str, Any]] = []
    hold_reasons: dict[str, int] = {}
    for item in columns:
        column = _m(item)
        story = _text(column.get("story")) or "(unknown)"
        bucket = by_storey.setdefault(story, {"total": 0, "failed": 0, "hold": 0, "conditional": 0})
        bucket["total"] += 1
        st = _text(column.get("status")).strip().lower()
        if _is_failed(st):
            bucket["failed"] += 1
            uid = _text(column.get("member_id"))
            sched = schedule_by_id.get(uid, {})
            mag_pmm = _num(sched.get("magnified_pmm_utilization"))
            if mag_pmm is None:
                mag_pmm = _num(_m(column.get("magnified_selected_pmm")).get("max_utilization"))
            failed_columns.append({
                "member_id": uid,
                "label": _text(column.get("label")),
                "story": story,
                "section": _text(sched.get("section")),
                "rebar_label": _text(sched.get("label")),
                "tie_label": _format_tie_label(sched),
                "pmm_max_utilization": _num(sched.get("pmm_max_utilization")),
                "magnified_pmm_utilization": mag_pmm,
                "magnified_pmm_status": _text(sched.get("magnified_pmm_status")),
                "status": _text(column.get("status")),
                "reason": _join_detail(column.get("reason"), column.get("failures")),
            })
        elif st == "hold":
            bucket["hold"] += 1
            h_reason = _join_detail(column.get("reason")) or "POLICY_OR_DEPENDENCY_GATE"
            hold_reasons[h_reason] = hold_reasons.get(h_reason, 0) + 1
        else:
            bucket["conditional"] += 1

    evaluated_count = sum(status_counts.values())
    expected = _int(schedule.get("expected_column_count"))
    if not expected:
        expected = _int(schedule.get("bound_column_count"))
    if not expected:
        expected = _int(design.get("column_count"))

    scored: list[tuple[float, int, Mapping[str, Any]]] = []
    for index, item in enumerate(schedule_rows):
        row = _m(item)
        first_order = _num(row.get("pmm_max_utilization"))
        mag_util = _num(row.get("magnified_pmm_utilization"))
        candidates = [v for v in (first_order, mag_util) if v is not None]
        score = max(candidates) if candidates else -math.inf
        scored.append((score, index, row))
    scored.sort(key=lambda entry: (-entry[0], entry[1]))

    critical_rows = []
    for _score, _index, row in scored[:_MAX_CRITICAL_COLUMNS]:
        critical_rows.append({
            "member_id": _text(row.get("member_id")),
            "label": _text(row.get("label")),
            "story": _text(row.get("story")),
            "section": _text(row.get("section")),
            "tie_label": _format_tie_label(row),
            "rho_percent": _num(row.get("rho_percent")),
            "pmm_max_utilization": _num(row.get("pmm_max_utilization")),
            "magnified_pmm_utilization": _num(row.get("magnified_pmm_utilization")),
            "pmm_satisfied": row.get("pmm_satisfied"),
            "all_tbdy_checks_met": row.get("all_tbdy_checks_met"),
            "selection_status": _text(row.get("selection_status")),
        })

    pmm_exc_cnt = 0
    shear_exc_cnt = 0
    det_fail_cnt = 0
    casc_beam_cnt = 0
    clear_or_mesh_cnt = 0
    for fc in failed_columns:
        rs = _text(fc.get("reason"))
        u_vals = [v for v in (_num(fc.get("pmm_max_utilization")), _num(fc.get("magnified_pmm_utilization"))) if v is not None]
        if u_vals and max(u_vals) > 1.0:
            pmm_exc_cnt += 1
        if "COLUMN_CAPACITY_SHEAR_VE_EXCEEDS_TS500_VR" in rs:
            shear_exc_cnt += 1
        if "COLUMN_TRANSVERSE_AND_CROSSTIE_TBDY_RULES_NOT_MET" in rs:
            det_fail_cnt += 1
        if "CONNECTED_BEAM_" in rs:
            casc_beam_cnt += 1
        if "MODEL_CLEAR_LENGTH_UNRESOLVED" in rs or "ETABS_WALL_COUPLED_COLUMN_MESH" in rs:
            clear_or_mesh_cnt += 1
    failed_columns_breakdown = {
        "total": len(failed_columns),
        "pmm_exceeded": pmm_exc_cnt,
        "shear_exceeded": shear_exc_cnt,
        "detailing_crosstie": det_fail_cnt,
        "cascaded_connected_beam": casc_beam_cnt,
        "clear_length_or_mesh": clear_or_mesh_cnt,
    }

    cl_pm = _m(_m(_m(report.get("r10_live")).get("physical_clear_lengths")).get("per_member"))
    cl_counts: dict[str, int] = {}
    for _uid, entry in cl_pm.items():
        em = _m(entry)
        cl_status = _text(em.get("status")).strip()
        if not cl_status or cl_status == "MODEL_FACE_CLEAR_LENGTH":
            continue
        raw_reason = _text(em.get("reason")).strip()
        norm_reason = re.sub(r"\b\d+\b", "<ID>", raw_reason)
        norm_reason = re.sub(r"\([A-Za-z0-9_]+\)", "(<ID>)", norm_reason)
        key = f"[{cl_status}] {norm_reason}" if norm_reason else f"[{cl_status}]"
        cl_counts[key] = cl_counts.get(key, 0) + 1
    clear_length_reason_breakdown = dict(sorted(cl_counts.items(), key=lambda kv: (-kv[1], kv[0])))

    return {
        "expected_count": expected,
        "evaluated_count": evaluated_count,
        "coverage_pct": _coverage_pct(evaluated_count, expected),
        "rebar_basis": "ENGINEER_SELECTED_CAGE_CANDIDATE" if schedule_rows else "MODEL_EXISTING",
        "status_counts": status_counts,
        "by_storey": by_storey,
        "hold_reason_counts": dict(sorted(hold_reasons.items(), key=lambda kv: (-kv[1], kv[0]))),
        "clear_length_reason_breakdown": clear_length_reason_breakdown,
        "failed_columns": failed_columns,
        "failed_columns_breakdown": failed_columns_breakdown,
        "critical_schedule_rows": critical_rows,
        "total_schedule_rows": len(schedule_rows),
    }


def _beam_score(beam: Mapping[str, Any]) -> float:
    best = -math.inf
    for key in (
        "max_n0_utilization",
        "max_axial_interval_box_utilization",
        "web_crushing_shear_torsion_ratio",
        "concurrent_longitudinal_flexure_torsion_ratio",
    ):
        value = _num(beam.get(key))
        if value is not None and value > best:
            best = value
    return best


def _build_beams(report: Mapping[str, Any]) -> dict[str, Any]:
    design = _m(report.get("building_design"))
    independent = _m(design.get("beam_independent_design"))
    beams = [_m(item) for item in _seq(independent.get("beams"))]

    non_qualified: list[dict[str, Any]] = []
    nonq_status_counts: dict[str, int] = {}
    scored: list[tuple[float, int, Mapping[str, Any]]] = []
    for index, beam in enumerate(beams):
        status = _text(beam.get("uls_status"))
        if not _is_passed(status):
            st_key = status or "UNKNOWN"
            nonq_status_counts[st_key] = nonq_status_counts.get(st_key, 0) + 1
            non_qualified.append({
                "member_id": _text(beam.get("member_id")),
                "label": _text(beam.get("label")),
                "story": _text(beam.get("story")),
                "section_name": _text(beam.get("section_name")),
                "uls_status": status,
                "max_n0_utilization": _num(beam.get("max_n0_utilization")),
                "max_axial_interval_box_utilization": _num(beam.get("max_axial_interval_box_utilization")),
                "concurrent_longitudinal_flexure_torsion_ratio": _num(beam.get("concurrent_longitudinal_flexure_torsion_ratio")),
                "axial_over_0_10_ac_fck": _num(beam.get("axial_over_0_10_ac_fck")),
                "web_crushing_shear_torsion_ratio": _num(beam.get("web_crushing_shear_torsion_ratio")),
                "torsion_classification": _text(beam.get("torsion_classification")),
            })
        scored.append((_beam_score(beam), index, beam))
    scored.sort(key=lambda entry: (-entry[0], entry[1]))

    governing = []
    for score, _index, beam in scored[:_MAX_GOVERNING_BEAMS]:
        governing.append({
            "member_id": _text(beam.get("member_id")),
            "label": _text(beam.get("label")),
            "story": _text(beam.get("story")),
            "section_name": _text(beam.get("section_name")),
            "uls_status": _text(beam.get("uls_status")),
            "governing_ratio": None if score == -math.inf else score,
            "torsion_classification": _text(beam.get("torsion_classification")),
        })

    coupling_source = _m(design.get("coupling_beams"))
    coupling_beams: list[dict[str, Any]] = []
    for item in _seq(coupling_source.get("beams")):
        beam = _m(item)
        status = _text(beam.get("status"))
        if status.strip().upper() == "NOT_APPLICABLE":
            continue
        w_mm = _num(beam.get("width_mm"))
        h_mm = _num(beam.get("height_mm"))
        sec_txt = f"{int(w_mm)}×{int(h_mm)}" if (w_mm and h_mm) else ""
        coupling_beams.append({
            "member_id": _text(beam.get("member_id")),
            "label": _text(beam.get("label")),
            "story": _text(beam.get("story")),
            "section": _text(beam.get("section")) or sec_txt,
            "ln_over_h": _num(beam.get("ln_over_h_physical")),
            "ln_over_h_basis": _text(beam.get("ln_over_h_basis")),
            "end_wall_ids": dict(_m(beam.get("end_wall_ids"))) if isinstance(beam.get("end_wall_ids"), Mapping) else None,
            "ve_physical_kn": _num(beam.get("ve_physical_kn")),
            "v_768_threshold_kn": _num(beam.get("tbdy_7_6_8_1_shear_threshold_kn")),
            "tbdy_7_6_8_1_shear_ratio": _num(beam.get("tbdy_7_6_8_1_shear_ratio")),
            "ve_over_vr_confinement": _num(beam.get("ve_over_vr_confinement")),
            "max_torsion_knm": _num(beam.get("max_torsion_knm")),
            "tcr_ignore_knm": _num(beam.get("tcr_ignore_knm")),
            "axial_over_0_10_ac_fck": _num(beam.get("axial_over_0_10_ac_fck")),
            "diagonal_reinforcement_required": beam.get("diagonal_reinforcement_required"),
            "diagonal_reinforcement": dict(_m(beam.get("diagonal_reinforcement"))) if isinstance(beam.get("diagonal_reinforcement"), Mapping) else None,
            "failures": [_text(f) for f in _seq(beam.get("failures")) if _text(f)],
            "status": status,
        })

    beam_count = _int(independent.get("beam_count"), _int(design.get("beam_count")))
    qualified = _int(independent.get("qualified_beam_count"))
    non_qualified_total = max(beam_count - qualified, 0) if beam_count else 0
    non_qualified_total = max(non_qualified_total, len(non_qualified))

    beam_sls_raw = _m(design.get("beam_serviceability"))
    beam_sls_rows = [_m(r) for r in _seq(beam_sls_raw.get("rows"))]
    bsls_def_exc = sum(1 for r in beam_sls_rows if _text(r.get("deflection_status")) == "Exceeds limit")
    bsls_def_ok = sum(1 for r in beam_sls_rows if _text(r.get("deflection_status")) == "Within limit")
    bsls_crk_exc = sum(1 for r in beam_sls_rows if _text(r.get("crack_status")) == "Exceeds limit")
    bsls_crk_ok = sum(1 for r in beam_sls_rows if _text(r.get("crack_status")) == "Within limit")
    bsls_out = sum(1 for r in beam_sls_rows if _text(r.get("deflection_status")) == "Outside scope")
    bsls_miss = sum(1 for r in beam_sls_rows if _text(r.get("deflection_status")) == "Missing input")
    bsls_worst: list[tuple[float, dict[str, Any]]] = []
    for r in beam_sls_rows:
        if _text(r.get("deflection_status")) != "Exceeds limit" and _text(r.get("crack_status")) != "Exceeds limit":
            continue
        dt = _num(r.get("delta_total_mm"))
        dl = _num(r.get("total_limit_mm"))
        ratio = (dt / dl) if (dt is not None and dl and dl > 0) else 0.0
        bsls_worst.append((ratio, {
            "member_id": _text(r.get("uid")),
            "label": _text(r.get("label")),
            "story": _text(r.get("story")),
            "section_name": _text(r.get("section_name")),
            "clear_span_mm": _num(r.get("clear_span_mm")),
            "combination": _text(r.get("combination_id")),
            "delta_total_mm": dt,
            "total_limit_mm": dl,
            "deflection_ratio": ratio if dl else None,
            "omega_mm": _num(r.get("omega_mm")),
            "crack_limit_mm": _num(r.get("crack_limit_mm")),
            "deflection_status": _text(r.get("deflection_status")),
            "crack_status": _text(r.get("crack_status")),
        }))
    bsls_worst.sort(key=lambda x: -x[0])

    end_anchorage_counts = _count_map(independent.get("end_anchorage_counts"))
    end_topology_counts = _count_map(independent.get("end_topology_counts"))
    special_anchorage_required_ends = sum(
        v for k, v in end_anchorage_counts.items() if not k.endswith("_OK")
    )
    fc_beams = [_m(b) for b in _seq(_m(design.get("frame_confinement")).get("beams"))]
    confinement_schedule_counts = {
        "total": len(fc_beams),
        "scheduled": sum(1 for b in fc_beams if _text(b.get("status")) == "SCHEDULE_CALCULATED"),
        "exceedance": sum(1 for b in fc_beams if _text(b.get("status")) == "NUMERICAL_EXCEEDANCE"),
        "hold": sum(1 for b in fc_beams if _text(b.get("status")) == "HOLD"),
    }

    cb_ids_raw = coupling_source.get("coupling_beam_member_ids")
    if isinstance(cb_ids_raw, Sequence) and not isinstance(cb_ids_raw, (str, bytes)):
        cb_id_set = {_text(x) for x in cb_ids_raw if _text(x)}
    else:
        cb_id_set = {_text(cb_r.get("member_id")) for cb_r in coupling_beams if _text(cb_r.get("member_id"))}
    nonq_all_ids = {_text(item.get("member_id")) for item in non_qualified if _text(item.get("member_id"))}
    cb_uls_overlap_count = len(cb_id_set & nonq_all_ids)
    regular_frame_nonq_count = max(0, non_qualified_total - cb_uls_overlap_count)

    return {
        "beam_count": beam_count,
        "status_counts": _count_map(design.get("beam_status_counts")),
        "qualified_beam_count": qualified,
        "qualified_coverage_pct": _coverage_pct(qualified, beam_count),
        "rebar_basis": "ENGINEER_SELECTED_CAGE_CANDIDATE" if any((b.get("ends") or {}).get("I") for b in beams) else "MODEL_EXISTING",
        "native_force_vectors_checked": _int(independent.get("native_force_vectors_checked")),
        "uls_status": _text(independent.get("uls_axial_flexure_torsion_status")),
        "max_n0_m3_utilization": _num(independent.get("max_n0_m3_utilization")),
        "max_axial_interval_box_utilization": _num(independent.get("max_axial_interval_box_utilization")),
        "max_combined_shear_torsion_web_ratio": _num(independent.get("max_combined_shear_torsion_web_ratio")),
        "concurrent_longitudinal_exceedances": _int(independent.get("concurrent_longitudinal_exceedances")),
        "concurrent_stirrup_exceedances": _int(independent.get("concurrent_stirrup_exceedances")),
        "combined_web_crushing_exceedances": _int(independent.get("combined_web_crushing_exceedances")),
        "torsion_classification_counts": _count_map(independent.get("ts500_8_2_torsion_classification_counts")),
        "end_anchorage_counts": end_anchorage_counts,
        "end_topology_counts": end_topology_counts,
        "special_anchorage_required_ends": special_anchorage_required_ends,
        "confinement_schedule_counts": confinement_schedule_counts,
        "non_qualified_status_counts": dict(sorted(nonq_status_counts.items(), key=lambda kv: (-kv[1], kv[0]))),
        "non_qualified_beams": non_qualified[:_MAX_NON_QUALIFIED_BEAMS],
        "non_qualified_total": non_qualified_total,
        "coupling_beam_uls_overlap_count": cb_uls_overlap_count,
        "regular_frame_beam_uls_exceedances": regular_frame_nonq_count,
        "top_governing_beams": governing,
        "serviceability": {
            "expected": _int(beam_sls_raw.get("expected")),
            "evaluated_deflection": _int(beam_sls_raw.get("evaluated_deflection")),
            "deflection_coverage_pct": _coverage_pct(_int(beam_sls_raw.get("evaluated_deflection")), _int(beam_sls_raw.get("expected"))),
            "deflection_within_limit": bsls_def_ok,
            "deflection_exceedances": bsls_def_exc,
            "evaluated_crack": _int(beam_sls_raw.get("evaluated_crack")),
            "crack_within_limit": bsls_crk_ok,
            "crack_exceedances": bsls_crk_exc,
            "outside_scope_count": bsls_out,
            "missing_input_count": bsls_miss,
            "top_exceedances": [row for _, row in bsls_worst[:15]],
        },
        "coupling_beams": {
            "evaluated_count": _int(coupling_source.get("evaluated_count")),
            "satisfied_count": _int(coupling_source.get("satisfied_count")),
            "failed_count": _int(coupling_source.get("failed_count")),
            "blocked_count": _int(coupling_source.get("blocked_count")),
            "coupling_beam_member_ids": sorted(cb_id_set),
            "outcome": _text(coupling_source.get("outcome")),
            "beams": coupling_beams,
        },
    }


def _build_walls_and_joints(report: Mapping[str, Any]) -> dict[str, Any]:
    wall = _m(report.get("wall_capacity_shear_table"))
    joint = _m(report.get("joint_shear_table"))
    design = _m(report.get("building_design"))
    c29 = _m(design.get("c29_joint_detail"))
    ws = _m(design.get("wall_sections"))

    pier_rows: list[dict[str, Any]] = []
    for item in _seq(ws.get("piers")):
        p = _m(item)
        reinf = _m(p.get("reinforcement"))
        dia = _int(reinf.get("web_bar_diameter_mm"))
        pitch_h = _int(reinf.get("web_horizontal_pitch_mm"))
        web_label = f"Ø{dia}/{pitch_h}" if dia and pitch_h else ""
        sec_list = [_m(s) for s in _seq(p.get("seismic_sections"))]
        sec_axial = [val for val in (_num(s.get("axial_ratio")) for s in sec_list) if val is not None]
        sec_pmm = [val for val in (_num(_m(s.get("pmm")).get("upper_utilization")) for s in sec_list) if val is not None]
        sec_shear = [val for val in (_num(s.get("shear_upper_ratio")) for s in sec_list) if val is not None]
        gov_pmm = max(sec_pmm) if sec_pmm else (_num(_m(p.get("governing_pmm_ratio")).get("pmm_ratio")) if isinstance(p.get("governing_pmm_ratio"), Mapping) else _num(p.get("governing_pmm_ratio")))
        gov_shear = max(sec_shear) if sec_shear else (_num(_m(p.get("governing_seismic_shear")).get("upper_utilization")) if isinstance(p.get("governing_seismic_shear"), Mapping) else _num(p.get("governing_v2_over_vr")))
        cjoints = [_m(cj) for cj in _seq(p.get("construction_joints"))]
        joint_ok = sum(
            1 for cj in cjoints
            if cj.get("status") == "ROUGH_JOINT_BOUND_SATISFIED" or cj.get("satisfied") is True
        )
        pier_rows.append({
            "pier": _text(p.get("pier")),
            "web_rebar": web_label,
            "boundary_bars_per_end": _int(reinf.get("boundary_bars_per_end")),
            "total_vertical_bars": _int(reinf.get("total_vertical_bars")),
            "rho_web_horizontal_pct": (_num(reinf.get("rho_web_horizontal")) or 0.0) * 100.0 if _num(reinf.get("rho_web_horizontal")) is not None else None,
            "vr_kn": _num(reinf.get("vr_kn")),
            "max_axial_ratio": max(sec_axial) if sec_axial else None,
            "governing_pmm_ratio": gov_pmm,
            "governing_v2_over_vr": gov_shear,
            "construction_joints_satisfied": joint_ok,
            "construction_joints_total": len(cjoints),
        })

    wall_batch = _m(ws.get("batch"))
    basement_piers = _m(design.get("basement_piers"))
    basis_audit = _m(ws.get("capacity_shear_basis_audit"))
    wall_sections_summary = {
        "evaluated_axial": _int(ws.get("evaluated_axial")),
        "axial_limit_exceedances": _int(ws.get("axial_limit_exceedances")),
        "evaluated_capacity_shear": _int(ws.get("evaluated_capacity_shear")),
        "satisfied_capacity_shear": _int(ws.get("satisfied_capacity_shear")),
        "coverage_pct": _coverage_pct(_int(ws.get("evaluated_capacity_shear")), _int(ws.get("expected_capacity_shear"))),
        "evaluated_joints": _int(ws.get("evaluated_joints")),
        "satisfied_joints": _int(ws.get("satisfied_joints")),
        "evaluated_pmm_boxes": _int(ws.get("evaluated_pmm_boxes")),
        "satisfied_pmm_boxes": _int(ws.get("satisfied_pmm_boxes")),
        "evaluated_detail_panels": _int(ws.get("evaluated_detail_panels")),
        "satisfied_detail_panels": _int(ws.get("satisfied_detail_panels")),
        "conditional_seismic_sections": _int(ws.get("conditional_seismic_sections")),
        "conditional_piers": _int(ws.get("conditional_piers")),
        "physical_walls": _int(wall_batch.get("physical_walls")),
        "multi_panel_walls": _int(basement_piers.get("physical_panels")),
        "multi_panel_scheduled": _int(basement_piers.get("scheduled_panels")),
        "piers": pier_rows,
    }
    if basis_audit:
        wall_sections_summary["capacity_shear_basis_audit"] = dict(basis_audit)
        wall_sections_summary["compound_pier_hold_count"] = _int(basis_audit.get("compound_pier_hold_count"))
    return {
        "wall_capacity_shear_status": _text(wall.get("status")),
        "wall_capacity_shear_note": _short(wall.get("note")),
        "wall_sections_summary": wall_sections_summary,
        "joint_shear_status": _text(joint.get("status")),
        "joint_shear_note": _short(joint.get("note")),
        "c29_joint_detail_status": _text(c29.get("status")),
        "c29_joint_detail_reason": _short(c29.get("reason")),
    }


def _build_slabs_and_supports(report: Mapping[str, Any]) -> dict[str, Any]:
    slab = _m(report.get("slab_thickness_table"))
    support = _m(report.get("support_decision_report"))
    design = _m(report.get("building_design"))
    sf_raw = _m(design.get("slab_flexure"))
    sf_rows = [_m(r) for r in _seq(sf_raw.get("rows"))]
    sf_ok = sum(1 for r in sf_rows if _text(r.get("status")) in ("Within capacity", "Satisfied", "Meets demand", "OK") or "SATISF" in _text(r.get("status")).upper() or "WITHIN" in _text(r.get("status")).upper())
    sf_fe_sing_held = sum(1 for r in sf_rows if r.get("fe_singularity_held") is True or _text(r.get("status")) == "HOLD_FE_CORNER_SINGULARITY_STRIP_REQUIRED")
    sf_exc = sum(
        1 for r in sf_rows
        if (r.get("fe_singularity_held") is not True and _text(r.get("status")) != "HOLD_FE_CORNER_SINGULARITY_STRIP_REQUIRED")
        and ("EXCEED" in _text(r.get("status")).upper() or "FAIL" in _text(r.get("status")).upper())
    )
    ssls_raw = _m(design.get("slab_serviceability"))
    ssls_rows = [_m(r) for r in _seq(ssls_raw.get("rows"))]
    ssls_def_exc = sum(1 for r in ssls_rows if _text(r.get("deflection_status")) == "Exceeds limit")
    ssls_def_ok = sum(1 for r in ssls_rows if _text(r.get("deflection_status")) == "Within limit")
    ssls_crk_exc = sum(1 for r in ssls_rows if _text(r.get("crack_status")) == "Exceeds limit")
    ssls_crk_ok = sum(1 for r in ssls_rows if _text(r.get("crack_status")) == "Within limit")
    ssls_fe_sing_exc = 0
    ssls_fe_sing_held = 0
    ssls_rho_min_exc = 0
    ssls_worst: list[tuple[float, dict[str, Any]]] = []
    ssls_fe_holds: list[tuple[float, dict[str, Any]]] = []
    for r in ssls_rows:
        is_fe_held = r.get("fe_singularity_held") is True or _text(r.get("status")) == "HOLD_FE_CORNER_SINGULARITY_STRIP_REQUIRED"
        if not is_fe_held and _text(r.get("deflection_status")) != "Exceeds limit" and _text(r.get("crack_status")) != "Exceeds limit":
            continue
        if is_fe_held:
            ssls_fe_sing_held += 1
        if r.get("fe_singularity_suspected") is True:
            ssls_fe_sing_exc += 1
        if r.get("ts500_min_rho_violated") is True:
            ssls_rho_min_exc += 1
        dt = _num(r.get("delta_total_mm"))
        dl = _num(r.get("total_limit_mm"))
        ratio = (dt / dl) if (dt is not None and dl and dl > 0) else 0.0
        entry: dict[str, Any] = {
            "uid": _text(r.get("uid")),
            "label": _text(r.get("label")),
            "story": _text(r.get("story")),
            "thickness_mm": _num(r.get("assigned_mm")),
            "ln_mm": _num(r.get("ln_mm")),
            "delta_total_mm": dt,
            "total_limit_mm": dl,
            "crack_width_mm": _num(r.get("crack_width_mm")),
            "crack_limit_mm": _num(r.get("crack_limit_mm")),
            "deflection_status": _text(r.get("deflection_status")),
            "crack_status": _text(r.get("crack_status")),
            "reason": _text(r.get("reason")),
        }
        for opt_key in (
            "m_ser_p95_knm_m",
            "m_ser_peak_to_p95_ratio",
            "fe_singularity_suspected",
            "fe_singularity_held",
            "ts500_min_rho_violated",
        ):
            if opt_key in r:
                entry[opt_key] = r.get(opt_key)
        if is_fe_held:
            ssls_fe_holds.append((ratio, entry))
        else:
            ssls_worst.append((ratio, entry))
    ssls_worst.sort(key=lambda x: -x[0])
    ssls_fe_holds.sort(key=lambda x: -x[0])

    failed_supports: list[dict[str, Any]] = []
    held_support_count = 0
    satisfied_support_count = 0
    for item in _seq(support.get("rows")):
        row = _m(item)
        cells = [_text(cell) for cell in _seq(row.get("cells"))]
        if any(_is_failed(cell) for cell in cells):
            failed_supports.append({
                "key": _text(row.get("key")),
                "cells": cells,
                "note": _short(row.get("note")),
            })
        elif any("HOLD" in cell.upper() for cell in cells):
            held_support_count += 1
        elif any(_is_passed(cell) for cell in cells):
            satisfied_support_count += 1
    sf_dict: dict[str, Any] = {
        "evaluated": _int(sf_raw.get("evaluated")),
        "expected": _int(sf_raw.get("expected")),
        "coverage_pct": _coverage_pct(_int(sf_raw.get("evaluated")), _int(sf_raw.get("expected"))),
        "satisfied_count": sf_ok,
        "exceedance_count": sf_exc,
        "fe_singularity_held_count": sf_fe_sing_held,
        "method": _text(sf_raw.get("method")) or "WOOD_ARMER_TWO_FACE",
    }
    sf_excl = _int(sf_raw.get("excluded_wall_with_slab_section_count"))
    if sf_excl > 0:
        sf_dict["excluded_wall_with_slab_section_count"] = sf_excl
    ssls_dict: dict[str, Any] = {
        "expected": _int(ssls_raw.get("expected")),
        "evaluated_deflection": _int(ssls_raw.get("evaluated_deflection")),
        "coverage_pct": _coverage_pct(_int(ssls_raw.get("evaluated_deflection")), _int(ssls_raw.get("expected"))),
        "deflection_within_limit": ssls_def_ok,
        "deflection_exceedances": ssls_def_exc,
        "evaluated_crack": _int(ssls_raw.get("evaluated_crack")),
        "crack_within_limit": ssls_crk_ok,
        "crack_exceedances": ssls_crk_exc,
        "fe_singularity_held_count": ssls_fe_sing_held,
        "top_exceedances": [row for _, row in ssls_worst[:15]],
        "top_fe_singularity_holds": [row for _, row in ssls_fe_holds[:10]],
    }
    ssls_excl = _int(ssls_raw.get("excluded_wall_with_slab_section_count"))
    if ssls_excl > 0:
        ssls_dict["excluded_wall_with_slab_section_count"] = ssls_excl
    if any("fe_singularity_suspected" in r for r in ssls_rows):
        ssls_dict["fe_singularity_suspected_exceedances"] = ssls_fe_sing_exc
    if any("ts500_min_rho_violated" in r for r in ssls_rows):
        ssls_dict["ts500_min_rho_violated_exceedances"] = ssls_rho_min_exc
    fc_cols = [_m(c) for c in _seq(_m(design.get("frame_confinement")).get("columns"))]
    cont_rows = [
        _m(c.get("foundation_continuation"))
        for c in fc_cols
        if isinstance(c.get("foundation_continuation"), Mapping) and c.get("foundation_continuation")
    ]
    cont_margins = [
        _num(fc.get("model_depth_mm")) - _num(fc.get("required_mm"))
        for fc in cont_rows
        if _num(fc.get("model_depth_mm")) is not None and _num(fc.get("required_mm")) is not None
    ]
    foundation_continuation = {
        "evaluated_columns": len(cont_rows),
        "sufficient_columns": sum(1 for fc in cont_rows if fc.get("gross_depth_sufficient") is True),
        "failed_columns": sum(1 for fc in cont_rows if fc.get("gross_depth_sufficient") is False),
        "total_interfaces": sum(len(_seq(fc.get("interfaces"))) for fc in cont_rows),
        "failed_interfaces": sum(
            1 for fc in cont_rows for iface in _seq(fc.get("interfaces"))
            if _m(iface).get("sufficient") is False
        ),
        "min_margin_mm": min(cont_margins) if cont_margins else None,
    }
    mf_raw = _m(design.get("mat_foundation"))
    mf_cp = _m(mf_raw.get("contact_pressure"))
    mf_pu = _m(mf_raw.get("punching"))
    mf_xc = _m(mf_cp.get("elastic_displacement_crosscheck"))
    mat_foundation: dict[str, Any] = {
        "status": _text(mf_raw.get("status")),
        "total_mat_panels": _int(mf_raw.get("total_mat_panels")),
        "horizontal_mat_panels": _int(mf_raw.get("horizontal_mat_panels")),
        "sloped_mat_panels": _int(mf_raw.get("sloped_mat_panels")),
        "contact_pressure": {
            "status": _text(mf_cp.get("status")),
            "source_units": _text(mf_cp.get("source_units")),
            "service_case": _text(mf_cp.get("service_case")),
            "ultimate_case": _text(mf_cp.get("ultimate_case")),
            "total_panel_count": _int(mf_cp.get("total_panel_count")),
            "evaluated_panel_count": _int(mf_cp.get("evaluated_panel_count")),
            "held_panel_count": _int(mf_cp.get("held_panel_count")),
            "hold_reason_counts": _count_map(mf_cp.get("hold_reason_counts")),
            "total_evaluated_area_m2": _num(mf_cp.get("total_evaluated_area_m2")),
            "service_fz_total_kn": _num(mf_cp.get("service_fz_total_kn")),
            "service_qmin_kpa": _num(mf_cp.get("service_qmin_kpa")),
            "service_qmax_kpa": _num(mf_cp.get("service_qmax_kpa")),
            "service_qmax_location": _text(mf_cp.get("service_qmax_location")),
            "service_tension_node_count": _int(mf_cp.get("service_tension_node_count")),
            "ultimate_qmin_kpa": _num(mf_cp.get("ultimate_qmin_kpa")),
            "ultimate_qmax_kpa": _num(mf_cp.get("ultimate_qmax_kpa")),
            "ultimate_qmax_location": _text(mf_cp.get("ultimate_qmax_location")),
            "ultimate_tension_node_count": _int(mf_cp.get("ultimate_tension_node_count")),
            "bearing_limit_kpa": _num(mf_cp.get("bearing_limit_kpa")),
            "bearing_limit_source": _text(mf_cp.get("bearing_limit_source")),
            "bearing_utilization": _num(mf_cp.get("bearing_utilization")),
            "bearing_status": _text(mf_cp.get("bearing_status")),
            "compression_only_linear_uplift_detected": bool(mf_cp.get("compression_only_linear_uplift_detected")),
            "compression_only_linear_uplift_panel_count": _int(mf_cp.get("compression_only_linear_uplift_panel_count")),
            "elastic_displacement_crosscheck": {
                "status": _text(mf_xc.get("status")),
                "checked_nodes": _int(mf_xc.get("checked_nodes")),
                "within_tolerance_count": _int(mf_xc.get("within_tolerance_count")),
                "max_relative_diff": _num(mf_xc.get("max_relative_diff")),
                "outlier_count": _int(mf_xc.get("outlier_count")),
            },
            "top_panels": [
                {
                    "uid": _text(_m(p).get("uid")),
                    "label": _text(_m(p).get("label")),
                    "story": _text(_m(p).get("story")),
                    "sect_prop": _text(_m(p).get("sect_prop")),
                    "thickness_m": _num(_m(p).get("thickness_m")),
                    "area_m2": _num(_m(p).get("area_m2")),
                    "service_qmin_kpa": _num(_m(p).get("service_qmin_kpa")),
                    "service_qmax_kpa": _num(_m(p).get("service_qmax_kpa")),
                    "ultimate_qmax_kpa": _num(_m(p).get("ultimate_qmax_kpa")),
                    "service_tension_nodes": _int(_m(p).get("service_tension_nodes")),
                }
                for p in _seq(mf_cp.get("top_panels"))[:15]
            ],
        } if mf_cp else None,
        "punching": {
            "status": _text(mf_pu.get("status")),
            "case": _text(mf_pu.get("case")),
            "gamma_c": _num(mf_pu.get("gamma_c")),
            "gamma_c_source": _text(mf_pu.get("gamma_c_source")),
            "total_interfaces": _int(mf_pu.get("total_interfaces")),
            "evaluated_count": _int(mf_pu.get("evaluated_count")),
            "within_limit_count": _int(mf_pu.get("within_limit_count")),
            "exceedance_count": _int(mf_pu.get("exceedance_count")),
            "held_count": _int(mf_pu.get("held_count")),
            "branch_counts": _count_map(mf_pu.get("branch_counts")),
            "seismic_punching": dict(_m(mf_pu.get("seismic_punching"))) if mf_pu.get("seismic_punching") else None,
            "hold_reason_counts": _count_map(mf_pu.get("hold_reason_counts")),
        } if mf_pu else None,
        "flexure": {
            "status": _text(_m(mf_raw.get("flexure")).get("status")),
            "method": _text(_m(mf_raw.get("flexure")).get("method")),
            "total_panel_count": _int(_m(mf_raw.get("flexure")).get("total_panel_count")),
            "evaluated_panel_count": _int(_m(mf_raw.get("flexure")).get("evaluated_panel_count")),
            "within_limit_count": _int(_m(mf_raw.get("flexure")).get("within_limit_count")),
            "exceedance_count": _int(_m(mf_raw.get("flexure")).get("exceedance_count")),
            "held_panel_count": _int(_m(mf_raw.get("flexure")).get("held_panel_count")),
            "max_utilization": _num(_m(mf_raw.get("flexure")).get("max_utilization")),
        } if mf_raw.get("flexure") else None,
    }
    st_raw = _m(design.get("slab_thickness"))
    slab_thickness_cats = _count_map(st_raw.get("reason_category_counts"))
    if not slab_thickness_cats and _seq(st_raw.get("rows")):
        from .engineering.slab_thickness import _classify_slab_thickness_reason
        cat_acc: dict[str, int] = {}
        for row_item in _seq(st_raw.get("rows")):
            cat = _classify_slab_thickness_reason(_m(row_item))
            cat_acc[cat] = cat_acc.get(cat, 0) + 1
        slab_thickness_cats = dict(sorted(cat_acc.items(), key=lambda kv: (-kv[1], kv[0])))
    return {
        "slab_thickness_status": _text(slab.get("status")),
        "slab_thickness_note": _short(slab.get("note")),
        "slab_thickness_reason_categories": slab_thickness_cats,
        "slab_flexure": sf_dict,
        "slab_serviceability": ssls_dict,
        "foundation_continuation": foundation_continuation,
        "mat_foundation": mat_foundation,
        "support_decision_summary": _short(support.get("summary")),
        "support_headers": [_text(header) for header in _seq(support.get("headers"))],
        "failed_supports": failed_supports,
        "failed_support_count": len(failed_supports),
        "held_support_count": held_support_count,
        "satisfied_support_count": satisfied_support_count,
    }


def build_engineer_summary(report: Mapping[str, Any]) -> dict[str, Any]:
    """Project a complete report payload into the engineer summary structure."""
    source = _m(report)
    release = _text(source.get("engineering_release")).strip() or RELEASE_NOT_READY
    compliance = _text(source.get("formal_compliance")).strip() or COMPLIANCE_NOT_PROVEN
    global_behavior = _build_global_behavior(source)
    global_behavior["drifts_periods_diaphragm"] = build_drifts_periods_diaphragm(source)
    columns_sec = _build_columns(source)
    columns_sec["column_engineering"] = build_column_engineering(source)
    col_shear_audit = _m(_m(source.get("building_design")).get("column_shear_audit"))
    if col_shear_audit:
        columns_sec["column_shear_audit"] = dict(col_shear_audit)
    native_pmm = _m(source.get("column_pmm"))
    if native_pmm:
        native_members = [_m(item) for item in _seq(native_pmm.get("members"))]
        native_exceed = [
            {
                "member_id": _text(item.get("member_id")),
                "story": _text(item.get("story")),
                "observed_exceedance_count": _int(item.get("observed_exceedance_count")),
            }
            for item in native_members
            if _int(item.get("observed_exceedance_count")) > 0
        ]
        columns_sec["native_etabs_pmm"] = {
            "evaluated_column_count": _int(native_pmm.get("evaluated_column_count"), len(native_members)),
            "expected_column_count": _int(native_pmm.get("expected_column_count"), len(native_members)),
            "evaluated_station_count": _int(native_pmm.get("evaluated_station_count")),
            "expected_station_count": _int(native_pmm.get("expected_station_count")),
            "status": _text(native_pmm.get("status")),
            "exceedance_row_count": sum(item["observed_exceedance_count"] for item in native_exceed),
            "exceedance_members": native_exceed,
        }
    beams_sec = _build_beams(source)
    beams_sec["beam_engineering"] = build_beam_engineering(source)
    walls_sec = _build_walls_and_joints(source)
    walls_sec["wall_boundaries"] = build_wall_boundaries_summary(source)
    walls_sec["wall_overturning_alpha_s"] = build_wall_overturning_alpha_s(source)
    raw_preflight = report.get("preflight_model_audit") or _m(
        source.get("analysis_setup_reconciliation")
    ).get("preflight_model_audit")
    preflight_summary = None
    if isinstance(raw_preflight, Mapping) and raw_preflight.get("checks"):
        panel = raw_preflight.get("diagnostic_panel")
        if not isinstance(panel, list) or not panel:
            panel = build_diagnostic_panel(raw_preflight)
        panel = [remap_diagnostic_panel_row(item) for item in panel if isinstance(item, Mapping)]
        preflight_summary = {
            "profile_id": _text(raw_preflight.get("profile_id")),
            "mode": _text(raw_preflight.get("mode")),
            "scope": _text(raw_preflight.get("scope")),
            "gate_decision": _text(raw_preflight.get("gate_decision")),
            "eligible_for_calculation": bool(raw_preflight.get("eligible_for_calculation")),
            "status_counts": dict(_m(raw_preflight.get("status_counts"))),
            "checks": list(raw_preflight.get("checks") or ()),
            "diagnostic_panel": panel,
            "result_sha256": _text(raw_preflight.get("result_sha256")),
        }
    seismic_and_modal = build_seismic_and_modal(source)
    dom_periods = source.get("dominant_modal_periods")
    if isinstance(dom_periods, Mapping) and (dom_periods.get("x") or dom_periods.get("y")):
        seismic_and_modal = {**seismic_and_modal, "dominant_modal_periods": dict(dom_periods)}
    summary_doc = {
        "schema": SCHEMA,
        "run_id": _text(source.get("run_id")),
        "model": _text(source.get("model")),
        "captured_at_utc": _text(source.get("captured_at_utc")),
        "source_mode": _text(source.get("source_mode")),
        "engineering_release": release,
        "formal_compliance": compliance,
        **({"preflight_model_audit": preflight_summary} if preflight_summary is not None else {}),
        **({"project_basis": dict(_m(source.get("project_basis")))} if _m(source.get("project_basis")) else {}),
        "provenance": _build_provenance(source),
        "physical_scope": _build_physical_scope(source),
        "coverage": _build_coverage(source),
        "seismic_and_modal": seismic_and_modal,
        "global_behavior": global_behavior,
        "irregularities": build_irregularities(source),
        "columns": columns_sec,
        "beams": beams_sec,
        "walls_and_joints": walls_sec,
        "joints_and_scwb": build_joints_and_scwb(source),
        "slabs_and_supports": _build_slabs_and_supports(source),
        "supervisor_closure": _build_supervisor_closure(source),
    }
    summary_doc["formal_report_sections"] = build_formal_report_sections(summary_doc)
    return summary_doc


# ---------------------------------------------------------------------------
# HTML rendering (self-contained, CSP-safe)
# ---------------------------------------------------------------------------
_CSS = """
:root{color-scheme:light}
@page{size:A4;margin:14mm 12mm}
*{box-sizing:border-box}
body{font-family:"Helvetica Neue",Arial,"Segoe UI",sans-serif;font-size:10.5px;
line-height:1.42;color:#15202b;background:#fff;margin:0;padding:18px 22px}
h1{font-size:19px;margin:0 0 2px;letter-spacing:.2px}
h2{font-size:12.5px;margin:16px 0 8px;padding-bottom:4px;border-bottom:2px solid #1f3a5f;
color:#1f3a5f;text-transform:uppercase;letter-spacing:.7px}
h3{font-size:11px;margin:12px 0 5px;color:#24466f;letter-spacing:.3px}
p{margin:4px 0}
.muted{color:#5a6b80;font-size:9.5px}
.sub{color:#5a6b80;font-size:10px;margin:0 0 6px}
.banner{border:2px solid #b23b3b;background:#fdf1f1;border-radius:4px;padding:8px 12px;margin:12px 0}
.banner strong{color:#8d2020}
.kpi{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0}
.tile{flex:1 1 138px;border:1px solid #d5dce6;border-left:4px solid #1f3a5f;border-radius:3px;
padding:6px 8px;background:#fbfcfe}
.tile .v{font-size:15px;font-weight:700}
.tile .l{font-size:8.5px;text-transform:uppercase;letter-spacing:.7px;color:#5a6b80}
.tile.bad{border-left-color:#b23b3b}
.tile.bad .v{color:#8d2020}
table.grid{width:100%;border-collapse:collapse;margin:4px 0 10px;font-size:9.3px}
table.grid th{background:#eef2f7;border:1px solid #c3ccd8;padding:3px 5px;
text-align:left;font-weight:600}
table.grid td{border:1px solid #d5dce6;padding:3px 5px;vertical-align:top;word-break:break-word}
table.grid tbody tr:nth-child(even) td{background:#fafbfd}
table.kv th{width:30%}
.part{margin-top:22px;border-bottom-width:3px}
.part-hold{color:#8a4b08;border-bottom-color:#c67d1b}
.toc{border:1px solid #d5dce6;background:#f7f9fc;border-radius:4px;padding:8px 10px;margin:10px 0 14px}
.toc-title{font-size:9px;text-transform:uppercase;letter-spacing:.7px;color:#1f3a5f;font-weight:700;margin-bottom:5px}
.toc-links{display:flex;flex-wrap:wrap;gap:5px 10px}
.toc-links a{color:#1f3a5f;text-decoration:none;font-size:9.3px;border-bottom:1px dotted #9ab0cc}
.toc-links a:hover{border-bottom-style:solid}
.foot{margin-top:22px;border-top:1px solid #d5dce6;padding-top:6px;color:#5a6b80;font-size:9px}
@media print{
body{padding:0;font-size:9.3px}
.toc{display:none}
h2{break-after:avoid}
h3{break-after:avoid}
tr{break-inside:avoid}
table.grid{break-inside:auto}
}
"""


def _esc(value: Any) -> str:
    return html.escape(_text(value), quote=True)


def _table(headers: Sequence[Any], rows: Sequence[Sequence[Any]], empty: str = "No rows.") -> str:
    if not rows:
        return f'<p class="muted">{_esc(empty)}</p>'
    head = "".join(f"<th>{_esc(header)}</th>" for header in headers)
    body: list[str] = []
    for row in rows:
        cells = "".join(f"<td>{_esc(cell)}</td>" for cell in _seq(row))
        body.append(f"<tr>{cells}</tr>")
    return (
        '<table class="grid"><thead><tr>' + head + "</tr></thead><tbody>"
        + "".join(body) + "</tbody></table>"
    )


def _kv(pairs: Sequence[tuple[str, Any]]) -> str:
    rows = "".join(f"<tr><th>{_esc(key)}</th><td>{_esc(value)}</td></tr>" for key, value in pairs)
    return f'<table class="grid kv"><tbody>{rows}</tbody></table>'


def _truncation_note(shown: int, total: int, label: str) -> str:
    if total <= shown:
        return ""
    return f'<p class="muted">Showing first {shown} of {total} {_esc(label)}.</p>'


def _section(title: str, body: list[str], *, section_id: str | None = None) -> str:
    id_attr = f' id="{_esc(section_id)}"' if section_id else ""
    return f'<section{id_attr}><h2>{_esc(title)}</h2>{"".join(body)}</section>'


def _render_header(summary: Mapping[str, Any], *, lang: str = "en") -> str:
    chrome = report_chrome_labels(lang)
    physical = _m(summary.get("physical_scope"))
    prov = _m(summary.get("provenance"))
    return "".join([
        "<header>",
        f"<h1>{_esc(chrome['h1'])}</h1>",
        f'<p class="sub">{_esc(chrome["subtitle"])}</p>',
        _kv([
            ("Model", summary.get("model")),
            ("Run ID", summary.get("run_id")),
            ("Captured (UTC)", summary.get("captured_at_utc")),
            ("Source mode", summary.get("source_mode")),
            ("Schema", summary.get("schema")),
            ("Physical storeys", physical.get("story_count")),
            ("Input sha256", prov.get("input_sha256")),
            ("Results sha256", prov.get("results_sha256")),
            ("Snapshot sha256", prov.get("snapshot_sha256")),
            *(
                [("Config / Method", f'{prov.get("configuration_sha256")} ({prov.get("method_schema")}; Python {prov.get("python_version")})')]
                if prov.get("configuration_sha256")
                else []
            ),
        ]),
        "</header>",
    ])


def _render_banner(summary: Mapping[str, Any], *, lang: str = "en") -> str:
    chrome = report_chrome_labels(lang)
    pf = summary.get("preflight_model_audit")
    pf_html = ""
    if isinstance(pf, Mapping) and pf.get("checks"):
        counts = _m(pf.get("status_counts"))
        counts_txt = " / ".join(f"{k}:{v}" for k, v in sorted(counts.items()))
        panel = pf.get("diagnostic_panel")
        if not isinstance(panel, list) or not panel:
            panel = build_diagnostic_panel(pf)
        bp_rows = [
            [
                remap_diagnostic_panel_row(_m(p)).get("biomarker") or _m(p).get("check_id"),
                _m(p).get("tbdy_clause") or "TBDY 2018",
                _m(p).get("measured_value") or "—",
                _m(p).get("reference_range") or "—",
                remap_diagnostic_panel_row(_m(p)).get("status"),
                _m(p).get("remediation_hint") or (", ".join(_seq(_m(p).get("reasons"))) or "—"),
            ]
            for p in panel
        ]
        pf_html = (
            '<div class="preflight-box">'
            f'<strong>{_esc(chrome["preflight_heading"])}</strong> {_esc(pf.get("gate_decision"))} '
            f'({_esc(pf.get("profile_id"))} · {_esc(counts_txt)})'
            '<p class="muted">Stiffness-profile PASS means the Table 4.2 template is configured. '
            'Object-level column, wall, and slab verification stays incomplete while those families await .e2k. '
            'Overall stiffness compliance is not PASS. G1 PASS is not GAP closure.</p>'
            + _table(
                ["Check", "TBDY Clause", "Measured Value", "Reference Range", "Status", "Remediation / Notes"],
                bp_rows,
            )
            + '</div>'
        )
    return (
        '<div class="banner">'
        f'<strong>Engineering release:</strong> {_esc(summary.get("engineering_release"))} '
        f'&nbsp;|&nbsp; <strong>Formal compliance:</strong> {_esc(summary.get("formal_compliance"))}'
        '<p class="muted">This summary presents the sealed results already recorded in the source run. '
        "Delivered checks are shown in Part A; missing ETABS inputs are isolated in Part B.</p>"
        "</div>"
        + pf_html
    )


def _v22_partition_text(summary: Mapping[str, Any]) -> str:
    cats = _m(_m(_m(summary.get("joints_and_scwb")).get("joint_shear")).get("category_counts"))
    total = _int(_m(_m(summary.get("joints_and_scwb")).get("joint_shear")).get("total"))
    proven = _int(cats.get("proven_vkol"))
    screening = _int(cats.get("screening_vkol_zero"))
    wall = _int(cats.get("wall_coupled_hold"))
    offset = _int(cats.get("unverified_face_offsets"))
    geometry = proven + screening
    return (
        f"{total} joint-axis checks = {proven} full Vkol + {screening} conservative Vkol=0 "
        f"+ {wall} wall-connected HOLD + {offset} offset uncertainty; "
        f"geometry-proven {geometry} = {proven} + {screening}"
    )


def _render_supervisor_closure(summary: Mapping[str, Any], *, lang: str = "en") -> str:
    chrome = report_chrome_labels(lang)
    closure = _m(summary.get("supervisor_closure"))
    g1_rows = [
        [_m(row).get("gap"), _m(row).get("ready_for_review"), _m(row).get("supervisor_decision")]
        for row in _seq(closure.get("g1_rows"))
    ]
    g2_rows = [
        [_m(row).get("gap"), _m(row).get("status"), _m(row).get("ready_for_review")]
        for row in _seq(closure.get("g2_rows"))
    ]
    if not g1_rows and not g2_rows:
        return _section(
            chrome["supervisor_title"],
            [f'<p class="muted">{_esc(closure.get("note") or "G1 PASS is not GAP closure.")} '
             f'{_esc(closure.get("main_report_pointer") or "See report.html supervisor sections.")}</p>'],
        )
    return _section(
        chrome["supervisor_title"],
        [
            f'<p class="muted">{_esc(closure.get("note"))} {_esc(closure.get("main_report_pointer"))}</p>',
            "<h3>G1 Supervisor closure candidates</h3>",
            _table(["GAP", "Ready for review", "Supervisor decision"], g1_rows, "No G1 supervisor rows recorded."),
            "<h3>G2 Supervisor review</h3>",
            _table(["GAP", "Project status", "Ready for review"], g2_rows, "No G2 supervisor rows recorded."),
        ],
    )


def _render_release_gate_card(summary: Mapping[str, Any], *, lang: str = "en") -> str:
    from .engineering.release_gate import evaluate_release_gate

    chrome = report_chrome_labels(lang)
    gate = evaluate_release_gate(summary)
    rows = [
        [
            _m(g).get("id"),
            _m(g).get("title"),
            _m(g).get("status"),
            ", ".join(display_release_gate_reason(reason, summary) for reason in _seq(_m(g).get("reasons"))) or "—",
        ]
        for g in _seq(gate.get("gates"))
    ]
    sp = _m(gate.get("spectral_demand_policy_summary"))
    sp_txt = (
        f" · Spectral bound review items: {_int(sp.get('total_bound_review_items'))}"
        if sp
        else ""
    )
    return _section(
        chrome["release_gate_title"],
        [
            _kv([
                ("Decision", gate.get("decision")),
                ("Passed / Held / Failed", f"{len(_seq(gate.get('passed_gates')))} / {len(_seq(gate.get('held_gates')))} / {len(_seq(gate.get('failed_gates')))}{sp_txt}"),
            ]),
            _table(["Gate", "Title", "Status", "Reasons"], rows),
        ],
        section_id="sec-gates",
    )


def _beta_kpi_tile(summary: Mapping[str, Any]) -> tuple[str, str, bool]:
    scaling = _m(_m(summary.get("global_behavior")).get("modal_base_shear_scaling"))
    by_axis = {_text(_m(item).get("axis")): _m(item) for item in _seq(scaling.get("directions"))}
    if "X" in by_axis and "Y" in by_axis:
        bx = by_axis["X"].get("required_scale_factor")
        by = by_axis["Y"].get("required_scale_factor")
        return ("V08 Beta (X / Y)", f"{_fmt(bx, 3)} / {_fmt(by, 3)}", bool(scaling.get("any_scaling_required")))
    return ("V08 Beta (X / Y)", "—", False)


def _render_kpi(summary: Mapping[str, Any]) -> str:
    coverage = _m(summary.get("coverage"))
    columns = _m(summary.get("columns"))
    beams = _m(summary.get("beams"))
    supports = _m(summary.get("slabs_and_supports"))
    coupling = _m(beams.get("coupling_beams"))
    pmm_failed = len(_seq(columns.get("failed_columns")))
    shear_failed = _int(_m(_m(columns.get("column_engineering")).get("shear_confinement")).get("exceedances"))
    brk = _m(columns.get("failed_columns_breakdown"))
    if brk and pmm_failed > 0:
        col_fail_label = (
            f"{pmm_failed} FAIL ({_int(brk.get('pmm_exceeded'))} direct magnified PMM · "
            f"{shear_failed} capacity shear · {_int(brk.get('detailing_crosstie'))} detailing · "
            f"{_int(brk.get('cascaded_connected_beam'))} connected-beam cascade)"
        )
    else:
        col_fail_label = f"{pmm_failed} PMM / {shear_failed} Shear" if shear_failed > 0 else str(pmm_failed)
    sup_failed = _int(supports.get("failed_support_count"))
    sup_held = _int(supports.get("held_support_count"))
    sup_sat = _int(supports.get("satisfied_support_count"))
    sup_summary_upper = _text(supports.get("support_decision_summary")).upper()
    if sup_failed > 0:
        sup_val: Any = sup_failed
        sup_bad = True
    elif sup_held > 0 and sup_sat == 0:
        sup_val = f"0 fail · {sup_held} HOLD"
        sup_bad = True
    elif "0 SATISFIED" in sup_summary_upper and "HELD" in sup_summary_upper:
        sup_val = "0 fail · HOLD (V33–V36)"
        sup_bad = True
    else:
        sup_val = sup_failed
        sup_bad = False
    bsls = _m(beams.get("serviceability"))
    bsls_eval = _int(bsls.get("evaluated_deflection"))
    bsls_exc = _int(bsls.get("deflection_exceedances"))
    sf = _m(supports.get("slab_flexure"))
    sf_eval = _int(sf.get("evaluated"))
    sf_exc = _int(sf.get("exceedance_count"))
    ssls = _m(supports.get("slab_serviceability"))
    ssls_eval = _int(ssls.get("evaluated_deflection"))
    ssls_def_exc = _int(ssls.get("deflection_exceedances"))
    ssls_crk_exc = _int(ssls.get("crack_exceedances"))
    ssls_fe_hold = _int(ssls.get("fe_singularity_held_count"))
    slab_tile = (
        [(
            "Slabs (V27 Flexure / V28–V31 SLS)",
            f"{sf_exc} flex · {ssls_def_exc} defl · {ssls_crk_exc} crack"
            + (f" · {ssls_fe_hold} FE-HOLD" if ssls_fe_hold > 0 else ""),
            (sf_exc > 0 or ssls_def_exc > 0 or ssls_crk_exc > 0),
        )]
        if (sf_eval > 0 or ssls_eval > 0)
        else []
    )
    tiles = [
        ("V-Cards Delivered (Scoped)", f'{_int(coverage.get("delivered_count"))} / {_int(coverage.get("card_count"))}', False),
        ("V-Cards Missing Input", _int(coverage.get("held_count")), _int(coverage.get("held_count")) > 0),
        _beta_kpi_tile(summary),
        ("Columns Scheduled", f'{_int(columns.get("total_schedule_rows"))} / {_int(columns.get("expected_count"))}', False),
        ("Columns Failed / Hold", f"{col_fail_label} · {_int(_m(columns.get('status_counts')).get('hold'))} HOLD", pmm_failed > 0 or shear_failed > 0),
        ("Beams ULS Qualified", f'{_int(beams.get("qualified_beam_count"))} / {_int(beams.get("beam_count"))}', False),
        ("Beams Non-Qualified", _int(beams.get("non_qualified_total")), _int(beams.get("non_qualified_total")) > 0),
        *(
            [("Beam SLS Deflection (V29)", f"{bsls_exc} fail / {bsls_eval}", bsls_exc > 0)]
            if bsls_eval > 0
            else []
        ),
        *slab_tile,
        ("Coupling Beams (V26)", f'{_int(coupling.get("satisfied_count"))} pass / {_int(coupling.get("failed_count"))} fail', _int(coupling.get("failed_count")) > 0),
        ("Supports / Foundation", sup_val, sup_bad),
    ]
    html_tiles = "".join(
        f'<div class="tile{" bad" if bad else ""}"><div class="l">{_esc(label)}</div>'
        f'<div class="v">{_esc(value)}</div></div>'
        for label, value, bad in tiles
    )
    return f'<div class="kpi">{html_tiles}</div>'


def _render_global(summary: Mapping[str, Any], *, lang: str = "en") -> str:
    chrome = report_chrome_labels(lang)
    behavior = _m(summary.get("global_behavior"))
    theta = _m(behavior.get("storey_theta"))
    rows = [_seq(row) for row in _seq(theta.get("rows"))]
    headers = [_text(header) for header in _seq(theta.get("headers"))]
    if not headers and rows:
        width = max((len(row) for row in rows), default=0)
        headers = [f"Col {index + 1}" for index in range(width)]

    drift = _m(behavior.get("drift_summary"))
    body = [
        f'<p class="muted">{_esc(behavior.get("modal_note")) or "No modal-mass note supplied."}</p>',
        render_gamma_e_and_sway_note_html(summary, lang=lang),
        _kv([
            ("Drift story-case-directions evaluated", drift.get("evaluated_count")),
            ("Drift story-case-directions expected", drift.get("expected_count")),
            ("Drift rows shown in section 2.3", drift.get("shown_row_count") or drift.get("item_count")),
            ("Primary-direction drift rows", drift.get("primary_direction_count")),
            ("Max V04 theta_II", _fmt(theta.get("max_theta_ii"), 5) or "—"),
        ]),
        *_render_beta_and_shears_html(behavior),
        *render_drifts_periods_diaphragm_html(_m(behavior.get("drifts_periods_diaphragm"))),
        f"<h3>{_esc(theta.get('title')) or 'V04 Storey Second-Order Indicator (theta_II)'}</h3>",
        _table(headers, rows[:_TABLE_LIMIT], "No storey second-order table supplied."),
        _truncation_note(min(len(rows), _TABLE_LIMIT), len(rows), "storey theta_II rows"),
        f'<p class="muted">{_esc(theta.get("note"))}</p>' if _text(theta.get("note")) else "",
        *_render_story_sway_html(behavior),
        *_render_spectral_policy_html(behavior),
    ]
    return _section(chrome["sec_2"], body, section_id="sec-2")


def _render_columns(summary: Mapping[str, Any], *, lang: str = "en") -> str:
    chrome = report_chrome_labels(lang)
    columns = _m(summary.get("columns"))
    status_rows = [[key, value] for key, value in _m(columns.get("status_counts")).items()]
    storey_rows = []
    for story, counts in _m(columns.get("by_storey")).items():
        cm = _m(counts)
        storey_rows.append([
            story,
            _int(cm.get("total")),
            _int(cm.get("conditional")),
            _int(cm.get("failed")),
            _int(cm.get("hold")),
        ])
    failed = [_m(item) for item in _seq(columns.get("failed_columns"))]
    critical = [_m(item) for item in _seq(columns.get("critical_schedule_rows"))]

    failed_rows = [[
        item.get("member_id"),
        item.get("label"),
        item.get("story"),
        item.get("section"),
        item.get("rebar_label"),
        item.get("tie_label"),
        _fmt(item.get("pmm_max_utilization")),
        _fmt(item.get("magnified_pmm_utilization")),
        item.get("reason"),
    ] for item in failed]

    critical_rows = [[
        item.get("member_id"),
        item.get("label"),
        item.get("story"),
        item.get("section"),
        item.get("tie_label"),
        _fmt(item.get("rho_percent"), 2),
        _fmt(item.get("pmm_max_utilization")),
        _fmt(item.get("magnified_pmm_utilization")),
        item.get("pmm_satisfied"),
        item.get("all_tbdy_checks_met"),
    ] for item in critical]

    col_eng = _m(columns.get("column_engineering"))
    shear_eng = _m(col_eng.get("shear_confinement"))
    axial_eng = _m(col_eng.get("axial"))
    gate_fail_ids = sorted({_text(item.get("member_id")) for item in failed if _text(item.get("member_id"))})
    pmm_fail_ids = sorted({
        _text(item.get("member_id"))
        for item in failed
        if _text(item.get("member_id"))
        and (_num(item.get("magnified_pmm_utilization")) or 0) > 1.0
    })
    beam_design_ids = sorted({
        _text(item.get("member_id"))
        for item in failed
        if "CONNECTED_BEAM_SELECTED_DESIGN_EXCEEDED" in _text(item.get("reason"))
    })
    beam_shear_ids = sorted({
        _text(item.get("member_id"))
        for item in failed
        if "CONNECTED_BEAM_STIRRUP_OR_VE_FAIL" in _text(item.get("reason"))
    })
    confinement_ids = sorted({
        _text(item.get("member_id"))
        for item in failed
        if "COLUMN_CONFINEMENT" in _text(item.get("reason"))
    })
    shear_fail_ids = sorted({_text(mid) for mid in _seq(shear_eng.get("exceedance_member_ids")) if _text(mid)})
    union_fail_ids = sorted(set(gate_fail_ids) | set(shear_fail_ids))
    native = _m(columns.get("native_etabs_pmm"))
    native_ids = ", ".join(_text(item.get("member_id")) for item in _seq(native.get("exceedance_members"))) or "—"
    unified_rows = [
        ["Axial load (Nd ≤ 0.40 Ac fck)", _int(axial_eng.get("exceedances")), "—"],
        ["Direct magnified PMM utilization > 1.00", len(pmm_fail_ids), ", ".join(pmm_fail_ids) or "—"],
        ["Column gate FAIL rows", len(gate_fail_ids), ", ".join(gate_fail_ids) or "—"],
        ["Connected-beam design exceedance among FAIL rows", len(beam_design_ids), ", ".join(beam_design_ids) or "—"],
        ["Connected-beam shear/stirrup among FAIL rows", len(beam_shear_ids), ", ".join(beam_shear_ids) or "—"],
        ["Column confinement among FAIL rows", len(confinement_ids), ", ".join(confinement_ids) or "—"],
        [f"Capacity shear Ve/Vr ({_text(shear_eng.get('basis')) or 'r10_live'})", len(shear_fail_ids), ", ".join(shear_fail_ids) or "—"],
        [
            "Native ETABS PMM station-row exceedances",
            _int(native.get("exceedance_row_count")),
            native_ids,
        ],
        ["Union of column-gate FAIL and capacity-shear exceedance", len(union_fail_ids), ", ".join(union_fail_ids) or "—"],
    ]

    rot_audit = _m(columns.get("column_shear_audit"))
    rot_holds = _seq(rot_audit.get("rotated_holds"))
    rot_block: list[str] = []
    if rot_holds:
        mp_basis = _m(rot_audit.get("mp_overstrength_basis"))
        rot_block = [
            f"<h3>Rotated Column Capacity Shear Holds (TBDY §7.3.7 — P1-3 · {len(rot_holds)} holds)</h3>",
            _table(
                ["Member", "Label", "Storey", "Angle (°)", "Status", "Reason"],
                [[
                    _m(h).get("member_id"),
                    _m(h).get("label"),
                    _m(h).get("story"),
                    _fmt(_m(h).get("local_axis_angle_deg"), 2),
                    _m(h).get("status"),
                    _m(h).get("reason"),
                ] for h in rot_holds],
            ),
            f'<p class="muted">Basis note: {_esc(mp_basis.get("formula") or "Mp = 1.4 * Mr")} ({_esc(mp_basis.get("tbdy_clause") or "TBDY 2018 §7.3.7.2")}). {_esc(mp_basis.get("scwb_basis_distinct") or "")}</p>',
        ]

    grav_ve_review = 0
    for tm in _seq(shear_eng.get("top_members")):
        tm_m = _m(tm)
        combo_u = _text(tm_m.get("combination")).upper()
        ve_v = _num(tm_m.get("ve_kn"))
        vd_v = _num(tm_m.get("vd_floor_kn"))
        ratio_v = _num(tm_m.get("max_ve_vr"))
        is_grav = ("G+" in combo_u or "GRAV" in combo_u or "1.4G" in combo_u) and not any(
            tok in combo_u for tok in ("EQ", "SPEC", "EX", "EY", "SEIS")
        )
        if is_grav and ratio_v is not None and ratio_v > 1.0 and ve_v and vd_v is not None and vd_v < 0.25 * ve_v:
            grav_ve_review += 1
    grav_ve_note: list[str] = []
    if grav_ve_review > 0:
        grav_ve_note = [
            f'<p class="muted"><strong>Gravity-combo Ve &gt;&gt; Vd review ({grav_ve_review} shown in top shear rows):</strong> '
            "Capacity-shear Ve significantly exceeds raw gravity shear Vd on a non-seismic combination; verify beam ΣMp capping and wall-pier modeling before increasing transverse steel.</p>"
        ]

    body = [
        _kv([
            ("Expected columns", columns.get("expected_count")),
            ("Scheduled rows", columns.get("total_schedule_rows")),
        ]),
        *render_column_engineering_html(col_eng),
        *grav_ve_note,
        *rot_block,
        "<h3>Unified Column Check Reconciliation (Axial + PMM + Capacity Shear)</h3>",
        '<p class="muted">Column gate FAIL is not a second-order PMM count. Direct magnified PMM exceedance is counted only where magnified utilization exceeds 1.00. Native ETABS PMM is a separate station check.</p>',
        _table(["Check family", "Count", "Affected column IDs"], unified_rows),
        *(
            [
                "<h3>Native ETABS PMM (separate from magnified design PMM)</h3>",
                _kv([
                    ("Columns", f"{_int(native.get('evaluated_column_count'))}/{_int(native.get('expected_column_count'))}"),
                    ("Stations", f"{_int(native.get('evaluated_station_count'))}/{_int(native.get('expected_station_count'))}"),
                    ("Status", native.get("status") or "—"),
                    ("Station-row exceedances", _int(native.get("exceedance_row_count"))),
                    ("Columns with native exceedance", native_ids),
                ]),
            ]
            if native
            else []
        ),
        "<h3>Column Gate Status Counts</h3>",
        _table(["Status", "Count"], status_rows, "No column status counts supplied."),
        "<h3>Columns by storey</h3>",
        _table(["Storey", "Total", "Conditional/OK", "Failed", "Hold"], storey_rows, "No column storey data supplied."),
        *(
            [
                "<h3>Hold reasons breakdown (Policy / Scope Gates vs Structural Failures)</h3>",
                _table(
                    ["Hold Reason", "Columns"],
                    [[key, val] for key, val in _m(columns.get("hold_reason_counts")).items()],
                ),
                '<p class="muted">Columns held by policy/scope gates still have PMM and reinforcement computed in the schedule below.</p>',
            ]
            if _m(columns.get("hold_reason_counts"))
            else []
        ),
        *(
            [
                "<h3>Column Clear-Length Atomic Root Causes (r10_live physical_clear_lengths)</h3>",
                _table(
                    ["Status / Atomic Root Cause", "Columns"],
                    [[key, val] for key, val in _m(columns.get("clear_length_reason_breakdown")).items()],
                ),
                '<p class="muted">ETABS default slab CARDINALPOINT=MIDDLE or beam non-Top Center insertion points prevent proven clear-length face cuts without changing G2 contracts.</p>',
            ]
            if _m(columns.get("clear_length_reason_breakdown"))
            else []
        ),
        f"<h3>Failed columns ({len(failed_rows)})</h3>",
        _table(
            ["Member", "Label", "Storey", "Section", "Rebar", "Ties", "First-order PMM utilization", "Magnified PMM utilization", "Failure Reason"],
            failed_rows,
            "No failed columns recorded.",
        ),
        f"<h3>Critical column schedule rows (top {len(critical_rows)} of {_int(columns.get('total_schedule_rows'))} by utilization)</h3>",
        _table(
            ["Member", "Rebar Label", "Storey", "Section", "Ties", "rho %", "Maximum PMM utilization", "Magnified PMM utilization", "PMM OK", "TBDY Ties OK"],
            critical_rows,
            "No column candidate schedule supplied.",
        ),
    ]
    return _section(chrome["sec_4"], body, section_id="sec-4")


def _render_beams(summary: Mapping[str, Any], *, lang: str = "en") -> str:
    chrome = report_chrome_labels(lang)
    beams = _m(summary.get("beams"))
    coupling = _m(beams.get("coupling_beams"))
    torsion_rows = [[key, value] for key, value in _m(beams.get("torsion_classification_counts")).items()]

    nonq = [_m(item) for item in _seq(beams.get("non_qualified_beams"))]
    nonq_rows = [[
        item.get("member_id"),
        item.get("label"),
        item.get("story"),
        item.get("section_name"),
        item.get("uls_status"),
        _fmt(item.get("max_n0_utilization"), 4),
        _fmt(item.get("max_axial_interval_box_utilization"), 4),
        _fmt(item.get("axial_over_0_10_ac_fck"), 3),
        _fmt(item.get("web_crushing_shear_torsion_ratio"), 3),
    ] for item in nonq]

    gov = [_m(item) for item in _seq(beams.get("top_governing_beams"))]
    gov_rows = [[
        item.get("member_id"),
        item.get("label"),
        item.get("story"),
        item.get("section_name"),
        item.get("uls_status"),
        _fmt(item.get("governing_ratio"), 4),
        item.get("torsion_classification"),
    ] for item in gov]

    coupling_rows = []
    for item in _seq(coupling.get("beams")):
        it = _m(item)
        diag = _m(it.get("diagonal_reinforcement"))
        if it.get("diagonal_reinforcement_required") is True:
            asd_v = _num(diag.get("required_asd_per_bundle_mm2"))
            gam_v = _num(diag.get("inclination_angle_deg"))
            bnd_v = _text(diag.get("candidate_bundle"))
            if asd_v is not None and gam_v is not None:
                diag_txt = f"ZORUNLU (Asd={asd_v:.0f} mm², γ={gam_v:.1f}°{f', {bnd_v}' if bnd_v else ''})"
            else:
                diag_txt = "ZORUNLU"
        elif it.get("diagonal_reinforcement_required") is False:
            diag_txt = "Hayır"
        else:
            diag_txt = "—"
        coupling_rows.append([
            it.get("member_id"),
            it.get("label"),
            it.get("story"),
            it.get("section") or "—",
            _fmt(it.get("ln_over_h"), 2) or "—",
            _fmt(it.get("ve_physical_kn"), 1) or "—",
            _fmt(it.get("tbdy_7_6_8_1_shear_ratio"), 3) or "—",
            _fmt(it.get("ve_over_vr_confinement"), 3) or "—",
            (
                f"{_fmt(it.get('max_torsion_knm'), 1)} / {_fmt(it.get('tcr_ignore_knm'), 1)}"
                if it.get("max_torsion_knm") is not None and it.get("tcr_ignore_knm") is not None
                else "—"
            ),
            diag_txt,
            it.get("status"),
            ", ".join(_seq(it.get("failures"))) or "—",
        ])

    materials = _seq(_m(summary.get("seismic_and_modal")).get("materials"))
    rc_beams = next((_int(_m(row).get("member_count")) for row in materials if _text(_m(row).get("member_type")).lower() == "beam" and "CONCRETE" in _text(_m(row).get("classification")).upper()), None)
    steel_beams = next((_int(_m(row).get("member_count")) for row in materials if _text(_m(row).get("member_type")).lower() == "beam" and "NON_CONCRETE" in _text(_m(row).get("classification")).upper()), None)
    long_n = _int(beams.get("concurrent_longitudinal_exceedances"))
    stir_n = _int(beams.get("concurrent_stirrup_exceedances"))
    web_n = _int(beams.get("combined_web_crushing_exceedances"))
    concurrent_uls = long_n + stir_n + web_n
    shear_eng = _m(_m(beams.get("beam_engineering")).get("rebar_and_shear"))
    body = [
        _kv([
            ("Physical beams", beams.get("beam_count")),
            ("Reinforced-concrete beams", rc_beams if rc_beams is not None else "—"),
            ("Steel beams (PROVEN_NON_CONCRETE)", steel_beams if steel_beams is not None else "—"),
            ("ULS qualified beams", f"{_int(beams.get('qualified_beam_count'))} / {_int(beams.get('beam_count'))} physical beams"),
            ("Native force vectors checked", beams.get("native_force_vectors_checked")),
            ("ULS axial/flexure/torsion status", beams.get("uls_status")),
            ("Max N=0 M3 utilization", _fmt(beams.get("max_n0_m3_utilization"))),
            ("Max axial interval-box utilization", _fmt(beams.get("max_axial_interval_box_utilization"))),
            ("Max combined shear-torsion web ratio", _fmt(beams.get("max_combined_shear_torsion_web_ratio"))),
            ("Concurrent longitudinal exceedance counts", long_n),
            ("Concurrent stirrup exceedance counts", stir_n),
            ("Combined web crushing exceedance counts", web_n),
            ("Concurrent ULS exceedance-count sum", f"{concurrent_uls} = {long_n} + {stir_n} + {web_n}; unit = concurrent ULS checks, not unique beams"),
            ("Unique non-qualified beams", f"{_int(beams.get('non_qualified_total'))}; unit = beams"),
            ("Selected-cage shear Ve/Vr > 1", f"{_int(shear_eng.get('shear_exceedances'))}; unit = beams"),
        ]),
        *render_beam_engineering_html(_m(beams.get("beam_engineering"))),
        "<h3>TS 500 §8.2 torsion classification counts</h3>",
        _table(["Classification", "Count"], torsion_rows, "No torsion classifications supplied."),
        *(
            [
                "<h3>Beam-End Anchorage &amp; Joint Bar Detailing (TBDY 7.4.3.1 / TS 500 §9.1)</h3>",
                _kv([
                    ("Total classified ends", sum(_int(v) for v in _m(beams.get("end_anchorage_counts")).values())),
                    ("Special anchorage / bar-diameter review required", _int(beams.get("special_anchorage_required_ends"))),
                ]),
                _table(
                    ["Classification", "Ends"],
                    [[k, v] for k, v in sorted(_m(beams.get("end_anchorage_counts")).items(), key=lambda kv: (-_int(kv[1]), kv[0]))],
                    "No beam-end anchorage classifications supplied.",
                ),
            ]
            if _m(beams.get("end_anchorage_counts"))
            else []
        ),
        f"<h3>Non-qualified / exceedance beams ({_int(beams.get('non_qualified_total'))})</h3>",
        *(
            [
                _kv([("Status Breakdown", " · ".join(f"{k}: {v}" for k, v in _m(beams.get("non_qualified_status_counts")).items()))]),
            ]
            if _m(beams.get("non_qualified_status_counts"))
            else []
        ),
        _table(
            ["Member", "Label", "Storey", "Section", "ULS Status", "N=0 M3", "Axial Box", "Nd / 0.10Ac fck", "Web Crush"],
            nonq_rows,
            "All evaluated beams are ULS qualified.",
        ),
        (
            f'<p class="muted">Truncated table: showing the first {len(nonq_rows)} of '
            f'{_int(beams.get("non_qualified_total"))} non-qualified beams in sealed source order. '
            'This is not a utilization ranking.</p>'
            if _int(beams.get("non_qualified_total")) > len(nonq_rows)
            else ""
        ),
        f"<h3>Top governing beams (top {len(gov_rows)} by utilization)</h3>",
        _table(
            ["Member", "Label", "Storey", "Section", "ULS Status", "Governing Ratio", "Torsion Class"],
            gov_rows,
            "No beam ULS records supplied.",
        ),
        "<h3>Coupling beams (V26 — TBDY 7.6.8)</h3>",
        _kv([
            ("Evaluated", coupling.get("evaluated_count")),
            ("Satisfied", coupling.get("satisfied_count")),
            ("Failed", coupling.get("failed_count")),
            ("Blocked", coupling.get("blocked_count")),
            ("Outcome", coupling.get("outcome")),
        ]),
        _table(
            ["Member", "Label", "Storey", "Section", "ln/h", "Ve (kN)", "Ve / V_7.6.8.1", "Ve / Vr", "T / Tcr (kNm)", "Çapraz", "Status", "TBDY 7.6.8 / Ankraj Gerekçesi"],
            coupling_rows,
            "No coupling beams evaluated.",
        ),
        *(
            [
                "<h3>Beam Serviceability — Deflection &amp; Crack Width (V29 / V30 · TS 500 §§13.2–13.3)</h3>",
                _kv([
                    ("Deflection (V29)", f"{_int(_m(beams.get('serviceability')).get('deflection_within_limit'))} within limit · {_int(_m(beams.get('serviceability')).get('deflection_exceedances'))} EXCEEDANCES / {_int(_m(beams.get('serviceability')).get('evaluated_deflection'))} evaluated ({_int(_m(beams.get('serviceability')).get('outside_scope_count'))} steel excluded, {_int(_m(beams.get('serviceability')).get('missing_input_count'))} missing SLS)"),
                    ("Crack Width (V30)", f"{_int(_m(beams.get('serviceability')).get('crack_within_limit'))} within limit · {_int(_m(beams.get('serviceability')).get('crack_exceedances'))} exceedances / {_int(_m(beams.get('serviceability')).get('evaluated_crack'))} evaluated"),
                ]),
                _table(
                    ["Member", "Label", "Storey", "Section", "Span (mm)", "Combo", "δ_tot / Lim (mm)", "Ratio", "ω / Lim (mm)", "Defl.", "Crack"],
                    [[
                        _m(r).get("member_id"),
                        _m(r).get("label"),
                        _m(r).get("story"),
                        _m(r).get("section_name"),
                        _fmt(_m(r).get("clear_span_mm"), 0),
                        _m(r).get("combination"),
                        f"{_fmt(_m(r).get('delta_total_mm'), 2)} / {_fmt(_m(r).get('total_limit_mm'), 2)}",
                        _fmt(_m(r).get("deflection_ratio"), 2),
                        f"{_fmt(_m(r).get('omega_mm'), 4)} / {_fmt(_m(r).get('crack_limit_mm'), 2)}",
                        _m(r).get("deflection_status"),
                        _m(r).get("crack_status"),
                    ] for r in _seq(_m(beams.get("serviceability")).get("top_exceedances"))],
                    "No beam SLS exceedances recorded.",
                ),
            ]
            if _int(_m(beams.get("serviceability")).get("evaluated_deflection")) > 0
            else []
        ),
    ]
    return _section(chrome["sec_5"], body, section_id="sec-5")


def _render_walls_joints_slabs(summary: Mapping[str, Any], *, lang: str = "en") -> str:
    chrome = report_chrome_labels(lang)
    wj = _m(summary.get("walls_and_joints"))
    ss = _m(summary.get("slabs_and_supports"))
    headers = _seq(ss.get("support_headers")) or [
        "Support", "Punching", "Corner", "Force Ratio", "Continuation", "Local", "Overall", "Reasons",
    ]
    failed_rows = [_seq(_m(item).get("cells")) for item in _seq(ss.get("failed_supports"))]
    ws_sum = _m(wj.get("wall_sections_summary"))
    pier_rows = [[
        _m(p).get("pier"),
        _m(p).get("web_rebar"),
        f"{_int(_m(p).get('boundary_bars_per_end'))} / {_int(_m(p).get('total_vertical_bars'))}",
        _fmt(_m(p).get("rho_web_horizontal_pct"), 3),
        _fmt(_m(p).get("vr_kn"), 1),
        _fmt(_m(p).get("max_axial_ratio"), 3),
        _fmt(_m(p).get("governing_pmm_ratio"), 3),
        _fmt(_m(p).get("governing_v2_over_vr"), 3),
        f"{_int(_m(p).get('construction_joints_satisfied'))} / {_int(_m(p).get('construction_joints_total'))}",
    ] for p in _seq(ws_sum.get("piers"))]
    wall_block: list[str] = []
    if _int(ws_sum.get("evaluated_axial")) or pier_rows or _m(ws_sum.get("capacity_shear_basis_audit")):
        basis_audit = _m(ws_sum.get("capacity_shear_basis_audit"))
        wall_kv = [
            ("Component Checks — Axial / Shear / Friction / PMM", f"Axial {_int(ws_sum.get('evaluated_axial'))} ({_int(ws_sum.get('axial_limit_exceedances'))} exc) · Shear {_int(ws_sum.get('satisfied_capacity_shear'))}/{_int(ws_sum.get('evaluated_capacity_shear'))} · Friction {_int(ws_sum.get('satisfied_joints'))}/{_int(ws_sum.get('evaluated_joints'))} · PMM {_int(ws_sum.get('satisfied_pmm_boxes'))}/{_int(ws_sum.get('evaluated_pmm_boxes'))} · Detail {_int(ws_sum.get('satisfied_detail_panels'))}/{_int(ws_sum.get('evaluated_detail_panels'))}"),
            ("Full Project-Qualified Pier Design (Tam Onay Ayrımı)", f"Conditional seismic {_int(ws_sum.get('conditional_seismic_sections'))}/{_int(ws_sum.get('evaluated_capacity_shear'))} · Full qualified 0/{_int(ws_sum.get('evaluated_capacity_shear'))} · Approved pier rebar 0/{_int(ws_sum.get('physical_walls'))} · Multi-panel web {_int(ws_sum.get('multi_panel_scheduled'))}/{_int(ws_sum.get('multi_panel_walls'))}"),
        ]
        comp_banner: list[str] = []
        if basis_audit:
            sens = _m(basis_audit.get("beta_v_sensitivity"))
            bvs = ", ".join(str(v) for v in _seq(basis_audit.get("beta_v_values"))) or "—"
            branches = " · ".join(f"{k}:{v}" for k, v in sorted(_m(basis_audit.get("governing_branch_counts")).items())) or "—"
            sens_txt = (
                f" · βv=1.5 Ve={_fmt(sens.get('max_ve_kn'), 1)} kN vs βv=1.0≈{_fmt(sens.get('max_ve_beta_1_0_sensitivity_kn'), 1)} kN"
                if _num(sens.get("max_ve_beta_1_0_sensitivity_kn")) is not None
                else ""
            )
            wall_kv.append(("Capacity Shear Basis (TBDY §7.6.6.3)", f"βv=[{bvs}] · Branches: {branches}{sens_txt}"))
            sw = _m(basis_audit.get("strong_wall_summary"))
            if _int(sw.get("expected")) > 0 or _int(sw.get("held")) > 0:
                sw_blk = " · ".join(f"{k}:{v}" for k, v in sorted(_m(sw.get("blocker_counts")).items())) or "—"
                wall_kv.append(("Strong-Wall Blockers (TBDY §7.6.6.2)", f"{_int(sw.get('satisfied'))}/{_int(sw.get('expected'))} satisfied, {_int(sw.get('held'))} held · {sw_blk}"))
            comp_cnt = _int(basis_audit.get("compound_pier_hold_count"))
            if comp_cnt > 0:
                comp_banner.append(
                    f'<div class="banner"><strong>UNSUPPORTED_COMPOUND_PIER_GEOMETRY:</strong> '
                    f'{comp_cnt} non-collinear (L/U/T) compound pier(s) held fail-closed pending 2D biaxial compound-section solver.</div>'
                )
        wall_block = [
            "<h3>6.1 · Shear Wall Checks — Component vs Full Qualified Design (Perde Bileşen &amp; Tam Tasarım Ayrımı)</h3>",
            *comp_banner,
            _kv(wall_kv),
            f'<p class="muted">Not: Bileşen kontrolleri ({_int(ws_sum.get("evaluated_capacity_shear"))} kesit; atanmış kombinasyonlarda eksenel, kesme, sürtünme ve PMM) ile tam proje onaylı perde tasarımı (0/{_int(ws_sum.get("evaluated_capacity_shear"))}) ayrı kabul seviyeleridir.</p>',
            _table(
                ["Pier", "Web Rebar", "Boundary / Total", "rho_h (%)", "Vr (kN)", "Max Axial", "Max PMM", "Max V2/Vr", "Shear Friction"],
                pier_rows,
                "No rectangular pier schedules supplied.",
            ),
        ]
    sf = _m(ss.get("slab_flexure"))
    ssls = _m(ss.get("slab_serviceability"))
    slab_block: list[str] = []
    if _int(sf.get("evaluated")) > 0 or _int(ssls.get("evaluated_deflection")) > 0:
        slab_kv = [
            ("Slab Strip Flexure Component (V27)", f"{_int(sf.get('evaluated'))} / {_int(sf.get('expected'))} calculated ({_int(sf.get('satisfied_count'))} satisfied, {_int(sf.get('exceedance_count'))} exceeded, {_int(sf.get('fe_singularity_held_count'))} FE-singularity HOLD) — Full slab design incl. punching remains 0/{_int(sf.get('expected'))}"),
            ("Slab Deflection (V28)", f"{_int(ssls.get('deflection_within_limit'))} within limit · {_int(ssls.get('deflection_exceedances'))} EXCEEDANCES · {_int(ssls.get('fe_singularity_held_count'))} FE-singularity HOLD / {_int(ssls.get('evaluated_deflection'))} evaluated"),
            ("Slab Crack Width (V31)", f"{_int(ssls.get('crack_within_limit'))} within limit · {_int(ssls.get('crack_exceedances'))} EXCEEDANCES / {_int(ssls.get('evaluated_crack'))} evaluated"),
        ]
        excl_walls = _int(ssls.get("excluded_wall_with_slab_section_count"))
        if excl_walls > 0:
            slab_kv.append(("Excluded Walls w/ Slab Section", str(excl_walls)))
        if "fe_singularity_suspected_exceedances" in ssls or "ts500_min_rho_violated_exceedances" in ssls:
            slab_kv.append((
                "SLS Triage (Fail-Closed)",
                f"{_int(ssls.get('fe_singularity_suspected_exceedances'))} FE peak singularity suspected (n>=16, peak/p95>2.0) · {_int(ssls.get('ts500_min_rho_violated_exceedances'))} TS 500 rho_min<0.002 (exceedances NOT clipped)",
            ))

        def _slab_diag(row: Mapping[str, Any]) -> str:
            tags: list[str] = []
            if row.get("fe_singularity_suspected") is True:
                p_ratio = _num(row.get("m_ser_peak_to_p95_ratio"))
                tags.append(f"FE-spike ({p_ratio:.1f}x)" if p_ratio is not None else "FE-spike")
            if row.get("ts500_min_rho_violated") is True:
                tags.append("rho<0.002")
            return " · ".join(tags) if tags else "—"

        slab_block = [
            "<h3>6.4 · Slab Strip Flexure &amp; Serviceability (V27 / V28 / V31 · TS 500)</h3>",
            _kv(slab_kv),
            _table(
                ["Slab / ID", "Storey", "h (mm)", "ln (mm)", "δ_tot / Lim (mm)", "ω / Lim (mm)", "Defl.", "Crack", "Diag."],
                [[
                    f"{_m(r).get('label')} / {_m(r).get('uid')}",
                    _m(r).get("story"),
                    _fmt(_m(r).get("thickness_mm"), 0),
                    _fmt(_m(r).get("ln_mm"), 0),
                    f"{_fmt(_m(r).get('delta_total_mm'), 2)} / {_fmt(_m(r).get('total_limit_mm'), 2)}",
                    f"{_fmt(_m(r).get('crack_width_mm'), 4)} / {_fmt(_m(r).get('crack_limit_mm'), 2)}",
                    _m(r).get("deflection_status"),
                    _m(r).get("crack_status"),
                    _slab_diag(_m(r)),
                ] for r in _seq(ssls.get("top_exceedances"))],
                "No slab SLS exceedances recorded.",
            ),
        ]
        if _seq(ssls.get("top_fe_singularity_holds")):
            slab_block.extend([
                "<h4>FE Corner Singularity HOLDs (Design Strip Required — NOT Physical PASS)</h4>",
                _table(
                    ["Slab / ID", "Storey", "h (mm)", "ln (mm)", "Raw δ_tot / Lim (mm)", "Raw ω / Lim (mm)", "Status", "Diag."],
                    [[
                        f"{_m(r).get('label')} / {_m(r).get('uid')}",
                        _m(r).get("story"),
                        _fmt(_m(r).get("thickness_mm"), 0),
                        _fmt(_m(r).get("ln_mm"), 0),
                        f"{_fmt(_m(r).get('delta_total_mm'), 2)} / {_fmt(_m(r).get('total_limit_mm'), 2)}",
                        f"{_fmt(_m(r).get('crack_width_mm'), 4)} / {_fmt(_m(r).get('crack_limit_mm'), 2)}",
                        _m(r).get("deflection_status"),
                        _slab_diag(_m(r)),
                    ] for r in _seq(ssls.get("top_fe_singularity_holds"))],
                    "No FE singularity holds recorded.",
                ),
            ])
    fc_cont = _m(ss.get("foundation_continuation"))
    fc_cont_kv = []
    if _int(fc_cont.get("evaluated_columns")) > 0:
        margin_txt = (
            f", min margin {_fmt(fc_cont.get('min_margin_mm'), 0)} mm"
            if fc_cont.get("min_margin_mm") is not None
            else ""
        )
        fc_cont_kv.append((
            "Foundation continuation (TBDY 7.3.4.1)",
            f"{_int(fc_cont.get('sufficient_columns'))} / {_int(fc_cont.get('evaluated_columns'))} columns, "
            f"{_int(fc_cont.get('failed_columns'))} failed, "
            f"{_int(fc_cont.get('total_interfaces'))} interfaces{margin_txt}",
        ))
    mf = _m(ss.get("mat_foundation"))
    mat_block: list[str] = []
    if _int(mf.get("total_mat_panels")) > 0:
        mf_cp = _m(mf.get("contact_pressure"))
        mf_pu = _m(mf.get("punching"))
        mf_xc = _m(mf_cp.get("elastic_displacement_crosscheck"))
        bearing_lim = _num(mf_cp.get("bearing_limit_kpa"))
        bearing_util = _num(mf_cp.get("bearing_utilization"))
        bearing_txt = (
            f"{_fmt(bearing_lim, 2)} kPa · util {_fmt(bearing_util, 3)} ({mf_cp.get('bearing_status')})"
            if bearing_lim is not None
            else str(mf_cp.get("bearing_status") or "HOLD_BEARING_LIMIT_NOT_DECLARED")
        )
        qmax_s = _num(mf_cp.get("service_qmax_kpa"))
        qmin_s = _num(mf_cp.get("service_qmin_kpa"))
        xc_rel = _num(mf_xc.get("max_relative_diff"))
        xc_txt = (
            f"{mf_xc.get('status')} ({_int(mf_xc.get('within_tolerance_count'))}/{_int(mf_xc.get('checked_nodes'))}, max rel {_fmt((xc_rel or 0.0) * 100.0, 3)}%)"
            if _int(mf_xc.get("checked_nodes")) > 0
            else str(mf_xc.get("status") or "—")
        )
        bc = _m(mf_pu.get("branch_counts"))
        branch_txt = f" · Int {_int(bc.get('INTERIOR'))} / Edge {_int(bc.get('EDGE'))} / Corner {_int(bc.get('CORNER'))}" if bc else ""
        mat_kv = [
            ("Mat Status / Panels", f"{mf.get('status') or '—'} · {_int(mf_cp.get('evaluated_panel_count'))}/{_int(mf.get('total_mat_panels'))} evaluated ({_int(mf.get('sloped_mat_panels'))} sloped, {_int(mf_cp.get('held_panel_count'))} held)"),
            ("Service Soil Pressure (V34)", f"min {_fmt(qmin_s, 2)} kPa · max {_fmt(qmax_s, 2)} kPa ({mf_cp.get('service_qmax_location') or '—'}) · tension nodes {_int(mf_cp.get('service_tension_node_count'))}"),
            ("Bearing Limit Check", bearing_txt),
            ("Spring vs Reaction Cross-Check (-K·Uz vs FZ/A)", xc_txt),
            ("Column-Mat Punching (V35/V36 · TS 500)", f"{_int(mf_pu.get('evaluated_count'))}/{_int(mf_pu.get('total_interfaces'))} evaluated ({_int(mf_pu.get('within_limit_count'))} OK, {_int(mf_pu.get('exceedance_count'))} exc, {_int(mf_pu.get('held_count'))} held){branch_txt}"),
        ]
        sp = _m(mf_pu.get("seismic_punching"))
        if sp:
            mat_kv.append(("Seismic Punching", str(sp.get("status") or "HOLD_SEISMIC_PUNCHING_CASE_REQUIRED")))
        mf_fl = _m(mf.get("flexure"))
        if mf_fl:
            fl_util = _num(mf_fl.get("max_utilization"))
            fl_util_txt = f" · max util {_fmt(fl_util, 3)}" if fl_util is not None else ""
            mat_kv.append((
                "Mat Flexure (Wood–Armer As)",
                f"{mf_fl.get('status') or '—'} · {_int(mf_fl.get('evaluated_panel_count'))}/{_int(mf_fl.get('total_panel_count'))} evaluated ({_int(mf_fl.get('within_limit_count'))} OK, {_int(mf_fl.get('exceedance_count'))} exc){fl_util_txt}",
            ))
        hold_reasons = _m(mf_pu.get("hold_reason_counts"))
        if hold_reasons:
            mat_kv.append(("Punching Hold Breakdown", " · ".join(f"{k}:{v}" for k, v in sorted(hold_reasons.items()))))
        uplift_banner = (
            [
                '<div class="banner"><strong>MAT_COMPRESSION_ONLY_LINEAR_UPLIFT:</strong> '
                f'Linear analysis tension/uplift detected on {_int(mf_cp.get("compression_only_linear_uplift_panel_count"))} '
                'Compression Only mat panel(s). Replace with nonlinear static uplift verification before release.</div>'
            ]
            if mf_cp.get("compression_only_linear_uplift_detected") is True
            else []
        )
        mat_block = [
            "<h3>6.5 · Mat Foundation Contact Pressure &amp; Punching (V34 / V35 / V36 · TS 500)</h3>",
            *uplift_banner,
            _kv(mat_kv),
            _table(
                ["Mat / ID", "Storey", "Section", "h (m)", "Area (m²)", "q_serv min/max (kPa)", "q_ult max (kPa)", "Tension"],
                [[
                    f"{_m(r).get('label')} / {_m(r).get('uid')}",
                    _m(r).get("story"),
                    _m(r).get("sect_prop"),
                    _fmt(_m(r).get("thickness_m"), 2),
                    _fmt(_m(r).get("area_m2"), 1),
                    f"{_fmt(_m(r).get('service_qmin_kpa'), 2)} / {_fmt(_m(r).get('service_qmax_kpa'), 2)}",
                    _fmt(_m(r).get("ultimate_qmax_kpa"), 2),
                    str(_int(_m(r).get("service_tension_nodes"))),
                ] for r in _seq(mf_cp.get("top_panels"))],
                "No evaluated horizontal mat panels recorded.",
            ),
        ]
    body = [
        _kv([
            ("Wall capacity shear (V25)", wj.get("wall_capacity_shear_status") or "—"),
            ("Beam-column joint shear (V22)", _v22_partition_text(summary) or wj.get("joint_shear_status") or "—"),
            ("C29 3D joint detail", wj.get("c29_joint_detail_status") or "—"),
            ("Slab minimum thickness (CHK-149)", ss.get("slab_thickness_status") or "—"),
            ("Physical support disposition", ss.get("support_decision_summary") or "—"),
            *fc_cont_kv,
        ]),
        *wall_block,
        *render_wall_boundaries_html(_m(wj.get("wall_boundaries"))),
        *render_wall_overturning_alpha_s_html(_m(wj.get("wall_overturning_alpha_s"))),
        *(
            [
                "<h3>Slab Thickness Scope &amp; Geometry Breakdown (TS 500 §11.4.2 / §11.2.2)</h3>",
                _table(
                    ["Category", "Panels"],
                    [[k, v] for k, v in _m(ss.get("slab_thickness_reason_categories")).items()],
                ),
            ]
            if _m(ss.get("slab_thickness_reason_categories"))
            else []
        ),
        *slab_block,
        *mat_block,
        f"<h3>Failed foundation supports ({_int(ss.get('failed_support_count'))})</h3>",
        _table(headers, failed_rows[:_TABLE_LIMIT], "No failed foundation supports recorded."),
        _truncation_note(min(len(failed_rows), _TABLE_LIMIT), len(failed_rows), "failed support rows"),
    ]
    return _section(chrome["sec_6"], body, section_id="sec-6")


def _render_cards(summary: Mapping[str, Any], *, lang: str = "en") -> tuple[str, str]:
    chrome = report_chrome_labels(lang)
    cov = _m(summary.get("coverage"))
    headers = ["Card", "Disposition", "Evaluated", "Expected", "Source", "Detail"]

    delivered_rows = [[
        _m(item).get("card"),
        _m(item).get("disposition"),
        _m(item).get("evaluated"),
        _m(item).get("expected"),
        _m(item).get("source"),
        _m(item).get("detail"),
    ] for item in _seq(cov.get("delivered_cards"))]

    held_rows = [[
        _m(item).get("card"),
        _m(item).get("disposition"),
        _m(item).get("evaluated"),
        _m(item).get("expected"),
        _m(item).get("source"),
        _m(item).get("detail"),
    ] for item in _seq(cov.get("held_cards"))]

    delivered_html = _section(
        f"{chrome['delivered_cards_prefix']} ({len(delivered_rows)})",
        [_table(headers, delivered_rows, "No delivered V-cards recorded.")],
    )

    supplied = _seq(cov.get("supplemental_sources_supplied"))
    sup_note = (
        f"Supplemental sources supplied: {', '.join(_text(s) for s in supplied)}"
        if supplied
        else "Supplemental sources supplied: none ([]). Capture the missing ETABS tables in Phase 2 to populate these cards."
    )
    held_html = _section(
        f"{chrome['held_cards_prefix']} ({len(held_rows)} cards)",
        [
            f'<p class="muted">{_esc(sup_note)}</p>',
            _table(headers, held_rows, "No cards held for missing inputs."),
        ],
    )
    return delivered_html, held_html


def render_engineer_summary_html(summary: Mapping[str, Any], *, lang: str = "en") -> str:
    """Render a compact, self-contained, A4-printable HTML summary document."""
    report_lang = normalize_report_lang(lang)
    chrome = report_chrome_labels(report_lang)
    run_id = _text(summary.get("run_id"))
    model = _text(summary.get("model"))
    title = f"{chrome['doc_title_prefix']} — {model or run_id or 'TBDY-Next'}"
    delivered_cards, held_cards = _render_cards(summary, lang=report_lang)
    print_link = f"/report/print?run_id={_esc(run_id)}" if run_id else "/report/print"
    sec1_base = render_seismic_and_modal_html(_m(summary.get("seismic_and_modal")))
    ts500_html = render_ts500_materials_html(summary, lang=report_lang)
    t42_full_html = render_table42_full_matrix_html(summary, lang=report_lang)
    sec1_extra = (
        f'<div class="formal-supplement">{ts500_html}{t42_full_html}</div>'
        if (ts500_html or t42_full_html)
        else ""
    )
    sec1_html = f'<div id="sec-1">{sec1_base}{sec1_extra}</div>'
    sec3_html = f'<div id="sec-3">{render_irregularities_html(_m(summary.get("irregularities")))}</div>'
    sec7_html = f'<div id="sec-7">{render_joints_and_scwb_html(_m(summary.get("joints_and_scwb")))}</div>'
    return (
        "<!DOCTYPE html>\n"
        f'<html lang="{_esc(chrome["html_lang"])}">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{_esc(title)}</title>\n"
        f"<style>{_CSS}</style>\n</head>\n<body>\n"
        f"{_render_header(summary, lang=report_lang)}\n"
        f"{_render_banner(summary, lang=report_lang)}\n"
        f"{render_formal_report_toc_html(report_lang)}\n"
        f"{render_cover_and_r_page_html(summary, lang=report_lang)}\n"
        f"{render_hold_triage_html(summary, lang=report_lang)}\n"
        f"{_render_release_gate_card(summary, lang=report_lang)}\n"
        f"{_render_supervisor_closure(summary, lang=report_lang)}\n"
        f"{_render_kpi(summary)}\n"
        f'<h2 class="part">{_esc(chrome["part_a"])}</h2>\n'
        f"{sec1_html}\n"
        f"{_render_global(summary, lang=report_lang)}\n"
        f"{sec3_html}\n"
        f"{_render_columns(summary, lang=report_lang)}\n"
        f"{_render_beams(summary, lang=report_lang)}\n"
        f"{_render_walls_joints_slabs(summary, lang=report_lang)}\n"
        f"{sec7_html}\n"
        f"{delivered_cards}\n"
        f'<h2 id="sec-part-b" class="part part-hold">{_esc(chrome["part_b"])}</h2>\n'
        f"{held_cards}\n"
        f'<footer class="foot">{_esc(chrome["footer_prefix"])} ({_esc(summary.get("schema"))} · lang={_esc(report_lang)}). '
        f'{_esc(chrome["footer_audit_link"])} <a href="{print_link}">{print_link}</a>.</footer>\n'
        "</body>\n</html>\n"
    )


def build_engineer_summary_html(report: Mapping[str, Any], *, lang: str = "en") -> str:
    """Build and render the Engineer Summary HTML from a complete report dict."""
    return render_engineer_summary_html(build_engineer_summary(report), lang=lang)
