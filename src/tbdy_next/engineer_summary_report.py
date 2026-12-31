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

from datetime import datetime, timedelta, timezone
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
    _lbl,
    build_formal_report_sections,
    normalize_report_lang,
    render_cover_and_r_page_html,
    render_formal_report_toc_html,
    render_gamma_e_and_sway_note_html,
    render_hold_triage_html,
    render_model_load_role_map_html,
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
    raw_pf = _m(
        report.get("preflight_model_audit")
        or _m(report.get("analysis_setup_reconciliation")).get("preflight_model_audit")
    )
    etabs_ver = _text(
        provenance.get("etabs_version")
        or raw_pf.get("etabs_version")
        or _m(snapshot.get("capture_metadata")).get("etabs_version")
        or report.get("etabs_version")
    ).strip()
    exec_mode = _text(report.get("execution_mode")).strip() or ("ARCHIVED_REPLAY" if report.get("source_mode") else "")
    proj_ts = _text(report.get("projection_generated_at_utc")).strip()
    model_name = _text(report.get("model")).strip()
    return {
        "input_sha256": _text(provenance.get("input_sha256")),
        "results_sha256": _text(snapshot.get("results_sha256") or dsp.get("snapshot_results_sha256")),
        "snapshot_sha256": _text(snapshot.get("snapshot_sha256") or method.get("package_sha256")),
        "configuration_sha256": _text(method.get("configuration_sha256")),
        "method_schema": _text(method.get("schema")),
        "python_version": _text(method.get("python_version")),
        **({"etabs_version": etabs_ver} if etabs_ver else {}),
        **({"execution_mode": exec_mode} if exec_mode else {}),
        **({"projection_generated_at_utc": proj_ts} if proj_ts else {}),
        **({"model_filename_warning": "MODEL_FILENAME_IS_ET_TEXT_LOCK_NOT_EDB"} if model_name.lower().endswith(".$et") else {}),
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
    r08_members = _m(_m(report.get("r08_local_slenderness")).get("per_member"))
    status_counts = _count_map(design.get("column_status_counts"))

    columns = _seq(design.get("columns"))
    col_by_id = {_text(_m(c).get("member_id")): _m(c) for c in columns}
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
        uid = _text(row.get("member_id"))
        col_item = _m(col_by_id.get(uid))
        r08_item = _m(r08_members.get(uid))
        gov_case = (
            _text(row.get("governing_case")).strip()
            or _text(row.get("governing_combo")).strip()
            or _text(row.get("governing_combination")).strip()
            or _text(row.get("pmm_governing_case")).strip()
            or _text(row.get("axial_governing_case")).strip()
            or _text(_m(r08_item.get("magnified_selected_pmm")).get("governing_combination")).strip()
            or _text(col_item.get("governing_combination")).strip()
            or _text(col_item.get("governing_case")).strip()
            or _text(_m(col_item.get("magnified_selected_pmm")).get("governing_combination")).strip()
            or "—"
        )
        critical_rows.append({
            "member_id": uid,
            "label": _text(row.get("label")),
            "story": _text(row.get("story")),
            "section": _text(row.get("section")),
            "tie_label": _format_tie_label(row),
            "rho_percent": _num(row.get("rho_percent")),
            "pmm_max_utilization": _num(row.get("pmm_max_utilization")),
            "magnified_pmm_utilization": _num(row.get("magnified_pmm_utilization")),
            "governing_case": gov_case,
            "pmm_satisfied": row.get("pmm_satisfied"),
            "all_tbdy_checks_met": row.get("all_tbdy_checks_met"),
            "selection_status": _text(row.get("selection_status")),
        })

    pmm_exc_cnt = 0
    shear_exc_cnt = 0
    det_fail_cnt = 0
    fnd_cont_cnt = 0
    casc_beam_cnt = 0
    clear_or_mesh_cnt = 0
    for fc in failed_columns:
        rs = _text(fc.get("reason"))
        u_vals = [v for v in (_num(fc.get("pmm_max_utilization")), _num(fc.get("magnified_pmm_utilization"))) if v is not None]
        if u_vals and max(u_vals) > 1.0:
            pmm_exc_cnt += 1
        if "COLUMN_CAPACITY_SHEAR_VE_EXCEEDS_TS500_VR" in rs:
            shear_exc_cnt += 1
        if (
            "COLUMN_TRANSVERSE_AND_CROSSTIE_TBDY_RULES_NOT_MET" in rs
            or "SELECTED_COLUMN_TRANSVERSE_CHECK_FAILED" in rs
            or ("COLUMN_CONFINEMENT:" in rs and "FOUNDATION_DEPTH_BELOW_CONTINUATION" not in rs)
        ):
            det_fail_cnt += 1
        if "FOUNDATION_DEPTH_BELOW_CONTINUATION" in rs or "FOUNDATION_CONTINUATION" in rs:
            fnd_cont_cnt += 1
        if "CONNECTED_BEAM_" in rs:
            casc_beam_cnt += 1
        if "MODEL_CLEAR_LENGTH_UNRESOLVED" in rs or "ETABS_WALL_COUPLED_COLUMN_MESH" in rs:
            clear_or_mesh_cnt += 1
    failed_columns_breakdown = {
        "total": len(failed_columns),
        "pmm_exceeded": pmm_exc_cnt,
        "shear_exceeded": shear_exc_cnt,
        "detailing_crosstie": det_fail_cnt,
        "foundation_continuation": fnd_cont_cnt,
        "cascaded_connected_beam": casc_beam_cnt,
        "clear_length_or_mesh": clear_or_mesh_cnt,
    }
    sp_col_env = _m(_m(design.get("spectral_demand_policy")).get("columns_pmm_envelope"))
    if sp_col_env:
        col_8corner_rev = _int(sp_col_env.get("bound_review_required"))
    else:
        col_8corner_rev = sum(
            1
            for rm in r08_members.values()
            if _text(_m(_m(rm).get("spectral_envelope_pmm_scenario")).get("status")) == "CONSERVATIVE_CORNER_EXCEEDS_1_0_CONCURRENT_VECTOR_REQUIRED"
        )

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
        "seismic_8corner_review_count": col_8corner_rev,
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
        gov_case = (
            _text(beam.get("governing_case")).strip()
            or _text(beam.get("governing_combo")).strip()
            or _text(beam.get("governing_combination")).strip()
            or _text(_m(beam.get("governing_stirrup")).get("load_case")).strip()
            or "—"
        )
        governing.append({
            "member_id": _text(beam.get("member_id")),
            "label": _text(beam.get("label")),
            "story": _text(beam.get("story")),
            "section_name": _text(beam.get("section_name")),
            "uls_status": _text(beam.get("uls_status")),
            "governing_ratio": None if score == -math.inf else score,
            "governing_case": gov_case,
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

    if beams:
        uls_incomplete_count = sum(
            1
            for b in beams
            if _text(b.get("uls_status")).strip().upper() in ("DEMAND_SCOPE_INCOMPLETE", "HOLD", "UNRESOLVED", "")
        )
        uls_evaluated_count = max(0, len(beams) - uls_incomplete_count)
        uls_proven_ids = sorted({
            _text(b.get("member_id"))
            for b in beams
            if _text(b.get("uls_status")).strip().upper() in ("EXCEEDANCE_DETECTED", "EXCEEDANCE", "FAIL", "FAILED")
            and _text(b.get("member_id"))
        })
        uls_proven_exceedance_count = sum(
            1
            for b in beams
            if _text(b.get("uls_status")).strip().upper() in ("EXCEEDANCE_DETECTED", "EXCEEDANCE", "FAIL", "FAILED")
        )
        uls_spectral_review_count = sum(
            1
            for b in beams
            if _text(b.get("uls_status")).strip().upper() == "SPECTRAL_BOUND_REVIEW_REQUIRED"
        )
    else:
        uls_evaluated_count = qualified if (beam_count > 0 and qualified > 0) else 0
        uls_incomplete_count = max(0, beam_count - uls_evaluated_count)
        uls_proven_ids = []
        uls_proven_exceedance_count = 0
        uls_spectral_review_count = 0
    bsls_exc_ids = sorted({
        _text(r.get("uid"))
        for r in beam_sls_rows
        if (_text(r.get("deflection_status")) == "Exceeds limit" or _text(r.get("crack_status")) == "Exceeds limit")
        and _text(r.get("uid"))
    })
    cb_fail_ids = sorted({
        _text(cb.get("member_id"))
        for cb in coupling_beams
        if _is_failed(cb.get("status")) and _text(cb.get("member_id"))
    })

    return {
        "beam_count": beam_count,
        "status_counts": _count_map(design.get("beam_status_counts")),
        "qualified_beam_count": qualified,
        "qualified_coverage_pct": _coverage_pct(qualified, beam_count),
        "uls_evaluated_count": uls_evaluated_count,
        "uls_incomplete_count": uls_incomplete_count,
        "uls_proven_exceedance_count": uls_proven_exceedance_count,
        "uls_spectral_review_count": uls_spectral_review_count,
        "uls_proven_exceedance_ids": uls_proven_ids,
        "sls_exceedance_member_ids": bsls_exc_ids,
        "coupling_beam_failed_member_ids": cb_fail_ids,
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
            "role_review_count": _int(coupling_source.get("role_review_count")),
            "wall_to_wall_candidate_count": _int(coupling_source.get("wall_to_wall_candidate_count")),
            "not_applicable_count": _int(coupling_source.get("not_applicable_count")),
            "coupling_beam_role": _text(coupling_source.get("coupling_beam_role")),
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
        "expected_capacity_shear": _int(ws.get("expected_capacity_shear")),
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
        "physical_walls": _int(wall_batch.get("physical_walls")) or _int(_m(wall_batch.get("counts")).get("physical_walls")),
        "unassigned_walls": _int(_m(wall_batch.get("counts")).get("unassigned_walls")),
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
        checks_list = list(raw_preflight.get("checks") or ())
        check_details_by_id = {
            _text(_m(c).get("id") or _m(c).get("check_id")): _m(_m(c).get("details"))
            for c in checks_list
            if isinstance(c, Mapping)
        }
        panel = raw_preflight.get("diagnostic_panel")
        if not isinstance(panel, list) or not panel:
            panel = build_diagnostic_panel(raw_preflight)
        panel = [
            remap_diagnostic_panel_row(
                item,
                details=check_details_by_id.get(_text(item.get("check_id") or item.get("id"))),
            )
            for item in panel
            if isinstance(item, Mapping)
        ]
        preflight_summary = {
            "profile_id": _text(raw_preflight.get("profile_id")),
            "mode": _text(raw_preflight.get("mode")),
            "scope": _text(raw_preflight.get("scope")),
            "gate_decision": _text(raw_preflight.get("gate_decision")),
            "eligible_for_calculation": bool(raw_preflight.get("eligible_for_calculation")),
            "status_counts": dict(_m(raw_preflight.get("status_counts"))),
            "checks": checks_list,
            "diagnostic_panel": panel,
            "result_sha256": _text(raw_preflight.get("result_sha256")),
            **(
                {"etabs_version": _text(raw_preflight.get("etabs_version")).strip()}
                if _text(raw_preflight.get("etabs_version")).strip()
                else {}
            ),
        }
    seismic_and_modal = build_seismic_and_modal(source)
    dom_periods = source.get("dominant_modal_periods")
    if isinstance(dom_periods, Mapping) and (dom_periods.get("x") or dom_periods.get("y")):
        seismic_and_modal = {**seismic_and_modal, "dominant_modal_periods": dict(dom_periods)}
    prov_doc = _build_provenance(source)
    model_str = _text(source.get("model"))
    exec_mode = _text(prov_doc.get("execution_mode")).strip()
    proj_ts = _text(prov_doc.get("projection_generated_at_utc")).strip()
    summary_doc = {
        "schema": SCHEMA,
        "run_id": _text(source.get("run_id")),
        "model": model_str,
        "captured_at_utc": _text(source.get("captured_at_utc")),
        "source_mode": _text(source.get("source_mode")),
        **({"execution_mode": exec_mode} if exec_mode else {}),
        **({"projection_generated_at_utc": proj_ts} if proj_ts else {}),
        **({"model_filename_warning": "MODEL_FILENAME_IS_ET_TEXT_LOCK_NOT_EDB"} if model_str.strip().lower().endswith(".$et") else {}),
        "engineering_release": release,
        "formal_compliance": compliance,
        **({"preflight_model_audit": preflight_summary} if preflight_summary is not None else {}),
        **({"project_basis": dict(_m(source.get("project_basis")))} if _m(source.get("project_basis")) else {}),
        "provenance": prov_doc,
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


def _truncation_note(shown: int, total: int, label: str, *, lang: str = "en") -> str:
    if total <= shown:
        return ""
    msg = _lbl(
        lang,
        f"Showing first {shown} of {total} {label}.",
        f"Toplam {total} {label} içinden ilk {shown} satır gösteriliyor.",
    )
    return f'<p class="muted">{_esc(msg)}</p>'


def _section(title: str, body: list[str], *, section_id: str | None = None) -> str:
    id_attr = f' id="{_esc(section_id)}"' if section_id else ""
    return f'<section{id_attr}><h2>{_esc(title)}</h2>{"".join(body)}</section>'


_PREFLIGHT_CHECK_TR: dict[str, str] = {
    "lock_units_generation": "Model kilidi, birimler ve analiz üretimi",
    "load_patterns_and_cases": "Yükleme desenleri ve yük durumları",
    "combination_book": "Yük kombinasyonları (profil)",
    "combination_coefficients": "Yük kombinasyon katsayıları",
    "cracked_section_modifiers": "Etkin kesit rijitlik profili (Tablo 4.2)",
    "modal_mass_participation": "Modal kütle katılımı",
    "spectrum_axis_and_scaling": "DD-2 spektrum ekseni ve ölçekleme",
    "mass_source_and_weight": "Kütle kaynağı ve deprem ağırlığı",
    "story_and_basement_topology": "Kat ve bodrum topolojisi",
}

_PREFLIGHT_REMEDIATION_TR: dict[str, str] = {
    "Within TBDY reference range.": "TBDY referans aralığında.",
    "Run analysis in ETABS so the model is locked before auditing.": "Denetim öncesi modelin kilitlenmesi için ETABS'ta analizi çalıştırın.",
    "Re-capture model lock status from the active ETABS session.": "Aktif ETABS oturumundan model kilit durumunu yeniden yakalayın.",
    "Switch ETABS units to kN-m-C (API code 6) and re-audit.": "ETABS birimlerini kN-m-C (API kodu 6) yapıp yeniden denetleyin.",
    "Provide ETABS present units code (6 for kN-m-C).": "ETABS mevcut birim kodunu sağlayın (kN-m-C için 6).",
    "Run a single-session read-only capture to prove analysis generation.": "Analiz üretimini kanıtlamak için tek oturumlu salt-okunur yakalama çalıştırın.",
    "Compute and record TBDY §4.8.3.1 base-shear scaling beta factors (V08).": "TBDY §4.8.4.1 taban kesme ölçeği β katsayılarını (V08) hesaplayıp kaydedin.",
    "Compute and record TBDY §4.8.4.1 base-shear scaling beta factors (V08).": "TBDY §4.8.4.1 taban kesme ölçeği β katsayılarını (V08) hesaplayıp kaydedin.",
    "Assign TBDY Table 4.2 modifiers: wall 0.50/0.25, basement_wall f11=f22=0.80 f12=0.50 m=0.50 (or conservative 0.50/0.25), slab 0.25.": "TBDY Tablo 4.2 çarpanlarını atayın: perde 0.50/0.25, bodrum perdesi f11=f22=0.80 f12=0.50 m=0.50 (veya muhafazakâr 0.50/0.25), döşeme 0.25.",
    "Set column I2/I3=0.70, beam I2/I3=0.35, coupling=0.15, and steel=1.00.": "Kolon I2/I3=0.70, kiriş I2/I3=0.35, bağ kirişi=0.15 ve çelik=1.00 olarak ayarlayın.",
    "Increase modal modes until cumulative SumUX and SumUY both reach >= 95%.": "Kümülatif SumUX ve SumUY >= %95 olana kadar modal mod sayısını artırın.",
    "Capture equivalent static cases (LinStatic X/Y) from ETABS and re-run.": "ETABS'tan X ve Y eşdeğer statik yüklemelerini yakalayıp yeniden koşun.",
    "Review reason codes and correct the ETABS model before re-running audit-model.": "Gerekçe kodlarını inceleyip ETABS modelini düzelttikten sonra audit-model çalıştırın.",
    "Provide missing pre-flight input and re-run audit-model.": "Eksik ön-denetim girdisini sağlayıp audit-model'i yeniden çalıştırın.",
}


def _localize_preflight_remediation(hint: Any, *, lang: str) -> str:
    txt = _text(hint).strip() or "—"
    if lang == "en" or txt == "—":
        return txt
    parts = [p.strip() for p in re.split(r"(?<=\.)\s+", txt) if p.strip()]
    tr_parts = [_PREFLIGHT_REMEDIATION_TR.get(p, p) for p in parts]
    tr_txt = " ".join(tr_parts) if tr_parts else _PREFLIGHT_REMEDIATION_TR.get(txt, txt)
    if lang == "tr":
        return tr_txt
    return f"{tr_txt} / {txt}" if tr_txt != txt else txt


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


def _localize_preflight_check_label(row: Mapping[str, Any], *, lang: str) -> str:
    remapped = remap_diagnostic_panel_row(row)
    en_label = _text(remapped.get("biomarker") or row.get("check_id") or row.get("id"))
    if lang == "en":
        return en_label
    cid = _text(row.get("check_id") or row.get("id")).strip()
    tr_label = _PREFLIGHT_CHECK_TR.get(cid)
    if not tr_label:
        return en_label
    if lang == "tr":
        return tr_label
    return f"{tr_label} / {en_label}" if tr_label != en_label else en_label


def _render_header(summary: Mapping[str, Any], *, lang: str = "en") -> str:
    chrome = report_chrome_labels(lang)
    physical = _m(summary.get("physical_scope"))
    prov = _m(summary.get("provenance"))
    phys_cnt = physical.get("story_count")
    cov = _m(_m(summary.get("formal_report_sections")).get("cover_and_spectrum"))
    etabs_cnt = cov.get("etabs_story_count")
    base_name = _text(cov.get("base_story")).strip() or "Base"
    if etabs_cnt is None:
        pf = _m(summary.get("preflight_model_audit"))
        for chk in _seq(pf.get("checks")):
            cm = _m(chk)
            if _text(cm.get("id") or cm.get("check_id")) == "story_and_basement_topology":
                det = _m(cm.get("details"))
                etabs_num = _num(det.get("story_count"))
                if etabs_num is not None:
                    etabs_cnt = int(etabs_num)
                if _text(det.get("base_story")).strip():
                    base_name = _text(det.get("base_story")).strip()
                break
    if isinstance(phys_cnt, int) and isinstance(etabs_cnt, int) and etabs_cnt == phys_cnt + 1:
        story_disp: Any = _lbl(
            lang,
            f"{phys_cnt} (+ {base_name} = {etabs_cnt} ETABS levels)",
            f"{phys_cnt} (+ {base_name} = {etabs_cnt} ETABS katı)",
        )
    else:
        story_disp = phys_cnt
    model_disp = summary.get("model")
    if summary.get("model_filename_warning") or _text(model_disp).strip().lower().endswith(".$et"):
        model_disp = f"{model_disp} [WARNING: MODEL_FILENAME_IS_ET_TEXT_LOCK_NOT_EDB]"
    exec_mode = _text(summary.get("execution_mode") or prov.get("execution_mode")).strip()
    proj_ts = _text(summary.get("projection_generated_at_utc") or prov.get("projection_generated_at_utc")).strip()
    return "".join([
        "<header>",
        f"<h1>{_esc(chrome['h1'])}</h1>",
        f'<p class="sub">{_esc(chrome["subtitle"])}</p>',
        _kv([
            (_lbl(lang, "Model", "Model"), model_disp),
            (_lbl(lang, "Run ID", "Koşu Kimliği (Run ID)"), summary.get("run_id")),
            (_lbl(lang, "Captured", "Yakalama Zamanı"), _format_timestamp_with_istanbul(summary.get("captured_at_utc"))),
            *(
                [(_lbl(lang, "Projection generated", "Projeksiyon Üretim Zamanı"), _format_timestamp_with_istanbul(proj_ts))]
                if proj_ts
                else []
            ),
            (_lbl(lang, "Source mode", "Kaynak Modu"), summary.get("source_mode")),
            *(
                [(_lbl(lang, "Execution mode", "Çalıştırma Modu"), exec_mode)]
                if exec_mode
                else []
            ),
            (_lbl(lang, "Schema", "Şema"), summary.get("schema")),
            (_lbl(lang, "Physical storeys", "Fiziksel Kat Sayısı"), story_disp),
            (_lbl(lang, "Input sha256", "Girdi sha256"), prov.get("input_sha256")),
            (_lbl(lang, "Results sha256", "Sonuçlar sha256"), prov.get("results_sha256")),
            (_lbl(lang, "Snapshot sha256", "Anlık Görüntü (Snapshot) sha256"), prov.get("snapshot_sha256")),
            *(
                [(_lbl(lang, "Config / Method", "Yapılandırma / Yöntem"), f'{prov.get("configuration_sha256")} ({prov.get("method_schema")}; Python {prov.get("python_version")})')]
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
        check_details_by_id = {
            _text(_m(c).get("id") or _m(c).get("check_id")): _m(_m(c).get("details"))
            for c in _seq(pf.get("checks"))
        }
        panel = pf.get("diagnostic_panel")
        if not isinstance(panel, list) or not panel:
            panel = build_diagnostic_panel(pf)
        bp_rows = []
        for p in panel:
            pm = _m(p)
            cid = _text(pm.get("check_id") or pm.get("id"))
            rem = remap_diagnostic_panel_row(pm, details=check_details_by_id.get(cid))
            bp_rows.append([
                _localize_preflight_check_label(rem, lang=lang),
                rem.get("tbdy_clause") or "TBDY 2018",
                rem.get("measured_value") or "—",
                rem.get("reference_range") or "—",
                rem.get("status"),
                _localize_preflight_remediation(
                    rem.get("remediation_hint") or (", ".join(_seq(rem.get("reasons"))) or "—"),
                    lang=lang,
                ),
            ])
        pf_note = _lbl(
            lang,
            "Stiffness-profile PASS means the Table 4.2 template is configured. "
            "Object-level column, wall, and slab verification stays incomplete while those families await .e2k. "
            "Overall stiffness compliance is not PASS. G1 PASS is not GAP closure.",
            "Rijitlik profili PASS sonucu yalnızca Tablo 4.2 şablonunun tanımlı olduğunu gösterir. "
            "Kolon, perde ve döşeme aileleri .e2k doğrulaması beklerken obje bazlı doğrulama eksiktir. "
            "Genel rijitlik uygunluğu PASS değildir. G1 PASS durumu GAP kapanışı anlamına gelmez.",
        )
        pf_html = (
            '<div class="preflight-box">'
            f'<strong>{_esc(chrome["preflight_heading"])}</strong> {_esc(pf.get("gate_decision"))} '
            f'({_esc(pf.get("profile_id"))} · {_esc(counts_txt)})'
            f'<p class="muted">{_esc(pf_note)}</p>'
            + _table(
                [
                    _lbl(lang, "Check", "Kontrol"),
                    _lbl(lang, "TBDY Clause", "TBDY Maddesi"),
                    _lbl(lang, "Measured Value", "Ölçülen Değer"),
                    _lbl(lang, "Reference Range", "Referans Aralık"),
                    _lbl(lang, "Status", "Durum"),
                    _lbl(lang, "Remediation / Notes", "Düzeltme / Notlar"),
                ],
                bp_rows,
            )
            + '</div>'
        )
    rel_lbl = _lbl(lang, "Engineering release:", "Mühendislik serbest bırakma:")
    comp_lbl = _lbl(lang, "Formal compliance:", "Resmî uygunluk:")
    banner_note = _lbl(
        lang,
        "This summary presents the sealed results already recorded in the source run. "
        "Delivered checks are shown in Part A; missing ETABS inputs are isolated in Part B.",
        "Bu özet yalnızca kaynak koşuda mühürlenmiş sonuçları yansıtır. "
        "Teslim edilen kontroller Bölüm A'da, eksik ETABS girdileri Bölüm B'de ayrıştırılmıştır.",
    )
    return (
        '<div class="banner">'
        f'<strong>{_esc(rel_lbl)}</strong> {_esc(summary.get("engineering_release"))} '
        f'&nbsp;|&nbsp; <strong>{_esc(comp_lbl)}</strong> {_esc(summary.get("formal_compliance"))}'
        f'<p class="muted">{_esc(banner_note)}</p>'
        "</div>"
        + pf_html
    )


def _v22_partition_text(summary: Mapping[str, Any], *, lang: str = "en") -> str:
    cats = _m(_m(_m(summary.get("joints_and_scwb")).get("joint_shear")).get("category_counts"))
    total = _int(_m(_m(summary.get("joints_and_scwb")).get("joint_shear")).get("total"))
    proven = _int(cats.get("proven_vkol"))
    screening = _int(cats.get("screening_vkol_zero"))
    wall = _int(cats.get("wall_coupled_hold"))
    offset = _int(cats.get("unverified_face_offsets"))
    geometry = proven + screening
    return _lbl(
        lang,
        f"{total} joint-axis checks = {proven} full Vkol + {screening} conservative Vkol=0 "
        f"+ {wall} wall-connected HOLD + {offset} offset uncertainty; "
        f"geometry-proven {geometry} = {proven} + {screening}",
        f"{total} birleşim-eksen kontrolü = {proven} tam Vkol + {screening} muhafazakâr Vkol=0 "
        f"+ {wall} perde-bağlı HOLD + {offset} yüz ofseti belirsizliği; "
        f"geometrisi kanıtlı {geometry} = {proven} + {screening}",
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
    note_txt = _lbl(
        lang,
        _text(closure.get("note")) or "G1 PASS is not GAP closure.",
        "G1 PASS durumu GAP kapanışı değildir. Denetçi kararları ana raporda aksi belirtilmedikçe PENDING (beklemede) kalır.",
    )
    ptr_txt = _lbl(
        lang,
        _text(closure.get("main_report_pointer")) or "See report.html supervisor sections.",
        "Ana rapor bölümleri: report.html (G1/G2 denetçi bölümleri).",
    )
    if not g1_rows and not g2_rows:
        return _section(
            chrome["supervisor_title"],
            [f'<p class="muted">{_esc(note_txt)} {_esc(ptr_txt)}</p>'],
        )
    return _section(
        chrome["supervisor_title"],
        [
            f'<p class="muted">{_esc(note_txt)} {_esc(ptr_txt)}</p>',
            f'<h3>{_esc(_lbl(lang, "G1 Supervisor closure candidates", "G1 Denetçi Kapanış Adayları"))}</h3>',
            _table(
                [_lbl(lang, "GAP", "GAP"), _lbl(lang, "Ready for review", "İncelemeye Hazır"), _lbl(lang, "Supervisor decision", "Denetçi Kararı")],
                g1_rows,
                _lbl(lang, "No G1 supervisor rows recorded.", "Kayıtlı G1 denetçi satırı yok."),
            ),
            f'<h3>{_esc(_lbl(lang, "G2 Supervisor review", "G2 Denetçi İncelemesi"))}</h3>',
            _table(
                [_lbl(lang, "GAP", "GAP"), _lbl(lang, "Project status", "Proje Durumu"), _lbl(lang, "Ready for review", "İncelemeye Hazır")],
                g2_rows,
                _lbl(lang, "No G2 supervisor rows recorded.", "Kayıtlı G2 denetçi satırı yok."),
            ),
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
        f" · {_lbl(lang, 'Spectral bound review items', 'Spektral sınır inceleme kalemi')}: {_int(sp.get('total_bound_review_items'))}"
        if sp
        else ""
    )
    return _section(
        chrome["release_gate_title"],
        [
            _kv([
                (_lbl(lang, "Decision", "Karar"), gate.get("decision")),
                (_lbl(lang, "Passed / Held / Failed", "Geçen / Bekleyen (HOLD) / Kalan"), f"{len(_seq(gate.get('passed_gates')))} / {len(_seq(gate.get('held_gates')))} / {len(_seq(gate.get('failed_gates')))}{sp_txt}"),
            ]),
            _table(
                [_lbl(lang, "Gate", "Kapı"), _lbl(lang, "Title", "Başlık"), _lbl(lang, "Status", "Durum"), _lbl(lang, "Reasons", "Gerekçeler")],
                rows,
            ),
        ],
        section_id="sec-gates",
    )


def _beta_kpi_tile(summary: Mapping[str, Any], *, lang: str = "en") -> tuple[str, str, bool]:
    scaling = _m(_m(summary.get("global_behavior")).get("modal_base_shear_scaling"))
    by_axis = {_text(_m(item).get("axis")): _m(item) for item in _seq(scaling.get("directions"))}
    label = _lbl(lang, "V08 Beta (X / Y)", "V08 Beta Ölçeği (X / Y)")
    if "X" in by_axis and "Y" in by_axis:
        bx = by_axis["X"].get("required_scale_factor")
        by = by_axis["Y"].get("required_scale_factor")
        return (label, f"{_fmt(bx, 3)} / {_fmt(by, 3)}", bool(scaling.get("any_scaling_required")))
    pf = _m(summary.get("preflight_model_audit"))
    pf_bx: float | None = None
    pf_by: float | None = None
    for chk in _seq(pf.get("checks")):
        cm = _m(chk)
        if _text(cm.get("id") or cm.get("check_id")) == "spectrum_axis_and_scaling":
            det = _m(cm.get("details"))
            pf_bx = _num(det.get("beta_x"))
            pf_by = _num(det.get("beta_y"))
            break
    if pf_bx is not None or pf_by is not None:
        bx_s = f"{pf_bx:g}" if pf_bx is not None else "—"
        by_s = f"{pf_by:g}" if pf_by is not None else "—"
        val = _lbl(
            lang,
            f"HOLD (preflight β={bx_s}/{by_s})",
            f"HOLD (ön-denetim β={bx_s}/{by_s})",
        )
        return (label, val, True)
    return (label, "HOLD", True)


def _render_kpi(summary: Mapping[str, Any], *, lang: str = "en") -> str:
    coverage = _m(summary.get("coverage"))
    columns = _m(summary.get("columns"))
    beams = _m(summary.get("beams"))
    supports = _m(summary.get("slabs_and_supports"))
    coupling = _m(beams.get("coupling_beams"))
    pmm_failed = len(_seq(columns.get("failed_columns")))
    shear_failed = _int(_m(_m(columns.get("column_engineering")).get("shear_confinement")).get("exceedances"))
    brk = _m(columns.get("failed_columns_breakdown"))
    fnd_cont_cnt = _int(brk.get("foundation_continuation"))
    col_8corner_rev = _int(columns.get("seismic_8corner_review_count")) or _int(
        _m(_m(_m(summary.get("global_behavior")).get("spectral_demand_policy")).get("columns_pmm_envelope")).get("bound_review_required")
    )
    if brk and pmm_failed > 0:
        pmm_lbl_en = "direct magnified static/gravity PMM" if col_8corner_rev > 0 else "direct magnified PMM"
        pmm_lbl_tr = "doğrudan büyütülmüş statik/düşey PMM" if col_8corner_rev > 0 else "doğrudan büyütülmüş PMM"
        fnd_part_en = f" · {fnd_cont_cnt} fnd-cont" if fnd_cont_cnt > 0 else ""
        fnd_part_tr = f" · {fnd_cont_cnt} temel devamı" if fnd_cont_cnt > 0 else ""
        corner_part_en = f" · {col_8corner_rev} seismic 8-corner >1.0 (GAP-018 review)" if col_8corner_rev > 0 else ""
        corner_part_tr = f" · {col_8corner_rev} deprem 8-köşe >1.0 (GAP-018 inceleme)" if col_8corner_rev > 0 else ""
        col_fail_label = _lbl(
            lang,
            f"{pmm_failed} FAIL ({_int(brk.get('pmm_exceeded'))} {pmm_lbl_en} · "
            f"{shear_failed} capacity shear · {_int(brk.get('detailing_crosstie'))} detailing"
            f"{fnd_part_en} · {_int(brk.get('cascaded_connected_beam'))} connected-beam cascade{corner_part_en})",
            f"{pmm_failed} KALAN ({_int(brk.get('pmm_exceeded'))} {pmm_lbl_tr} · "
            f"{shear_failed} kapasite kesmesi · {_int(brk.get('detailing_crosstie'))} etriye/detay"
            f"{fnd_part_tr} · {_int(brk.get('cascaded_connected_beam'))} bağlı kiriş kaynaklı{corner_part_tr})",
        )
    elif col_8corner_rev > 0:
        col_fail_label = _lbl(
            lang,
            f"0 gate FAIL · {col_8corner_rev} seismic 8-corner >1.0 (GAP-018 review)",
            f"0 kapı KALAN · {col_8corner_rev} deprem 8-köşe >1.0 (GAP-018 inceleme)",
        )
    else:
        col_fail_label = (
            _lbl(lang, f"{pmm_failed} PMM / {shear_failed} Shear", f"{pmm_failed} PMM / {shear_failed} Kesme")
            if shear_failed > 0
            else str(pmm_failed)
        )
    sup_failed = _int(supports.get("failed_support_count"))
    sup_held = _int(supports.get("held_support_count"))
    sup_sat = _int(supports.get("satisfied_support_count"))
    sup_summary_upper = _text(supports.get("support_decision_summary")).upper()
    if sup_failed > 0:
        sup_val: Any = sup_failed
        sup_bad = True
    elif sup_held > 0 and sup_sat == 0:
        sup_val = _lbl(lang, f"0 fail · {sup_held} HOLD", f"0 kalan · {sup_held} HOLD")
        sup_bad = True
    elif "0 SATISFIED" in sup_summary_upper and "HELD" in sup_summary_upper:
        sup_val = _lbl(lang, "0 fail · HOLD (V33–V36)", "0 kalan · HOLD (V33–V36)")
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
    slab_val = _lbl(
        lang,
        f"{sf_exc} flex · {ssls_def_exc} defl · {ssls_crk_exc} crack"
        + (f" · {ssls_fe_hold} FE-HOLD" if ssls_fe_hold > 0 else ""),
        f"{sf_exc} eğilme · {ssls_def_exc} sehim · {ssls_crk_exc} çatlak"
        + (f" · {ssls_fe_hold} FE-HOLD" if ssls_fe_hold > 0 else ""),
    )
    slab_tile = (
        [(
            _lbl(lang, "Slabs (V27 Flexure / V28–V31 SLS)", "Döşemeler (V27 Eğilme / V28–V31 SLS)"),
            slab_val,
            (sf_exc > 0 or ssls_def_exc > 0 or ssls_crk_exc > 0),
        )]
        if (sf_eval > 0 or ssls_eval > 0)
        else []
    )
    t42_cb_row = next(
        (
            _m(r)
            for r in _seq(_m(summary.get("formal_report_sections")).get("table42_full_matrix"))
            if _m(r).get("key") == "coupling_beam"
        ),
        {},
    )
    cb_na = (
        t42_cb_row.get("status") == "NOT_APPLICABLE_NO_COUPLING_BEAMS"
        or _text(coupling.get("outcome")).strip() == "NOT_APPLICABLE_NO_COUPLING_BEAMS"
        or _text(coupling.get("coupling_beam_role")).strip().lower() == "none"
    )
    cb_tile_val: Any = (
        _lbl(lang, "N/A (role=none)", "Uygulanmaz (role=none)")
        if cb_na
        else _lbl(
            lang,
            f'{_int(coupling.get("satisfied_count"))} pass / {_int(coupling.get("failed_count"))} fail',
            f'{_int(coupling.get("satisfied_count"))} uygun / {_int(coupling.get("failed_count"))} kalan',
        )
    )
    tiles = [
        (_lbl(lang, "V-Cards Delivered (Scoped)", "Teslim Edilen V-Kartları (Kapsamlı)"), f'{_int(coverage.get("delivered_count"))} / {_int(coverage.get("card_count"))}', False),
        (_lbl(lang, "V-Cards Missing Input", "Eksik Girdili V-Kartları"), _int(coverage.get("held_count")), _int(coverage.get("held_count")) > 0),
        _beta_kpi_tile(summary, lang=lang),
        (_lbl(lang, "Columns Scheduled", "Donatısı Planlanan Kolonlar"), f'{_int(columns.get("total_schedule_rows"))} / {_int(columns.get("expected_count"))}', False),
        (_lbl(lang, "Columns Failed / Hold", "Kolonlar Kalan / Bekleyen (HOLD)"), f"{col_fail_label} · {_int(_m(columns.get('status_counts')).get('hold'))} HOLD", pmm_failed > 0 or shear_failed > 0),
        (_lbl(lang, "Beams ULS Qualified", "TSU/ULS Yeterli Kirişler"), f'{_int(beams.get("qualified_beam_count"))} / {_int(beams.get("beam_count"))}', False),
        (_lbl(lang, "Beams Non-Qualified", "Yetersiz / Kapsam Dışı Kirişler"), _int(beams.get("non_qualified_total")), _int(beams.get("non_qualified_total")) > 0),
        *(
            [(_lbl(lang, "Beam SLS Deflection (V29)", "Kiriş SLS Sehim (V29)"), _lbl(lang, f"{bsls_exc} fail / {bsls_eval}", f"{bsls_exc} aşım / {bsls_eval}"), bsls_exc > 0)]
            if bsls_eval > 0
            else []
        ),
        *slab_tile,
        (_lbl(lang, "Coupling Beams (V26)", "Bağ Kirişleri (V26)"), cb_tile_val, (not cb_na) and _int(coupling.get("failed_count")) > 0),
        (_lbl(lang, "Supports / Foundation", "Mesnetler / Temel"), sup_val, sup_bad),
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
        headers = [f"{_lbl(lang, 'Col', 'Sütun')} {index + 1}" for index in range(width)]

    drift = _m(behavior.get("drift_summary"))
    theta_heading = _lbl(
        lang,
        _text(theta.get("title")) or "V04 Storey Second-Order Indicator (theta_II)",
        "V04 Kat İkinci Mertebe Göstergesi (θII)",
    )
    formal = _m(summary.get("formal_report_sections")) or build_formal_report_sections(summary)
    tbi = _m(_m(formal.get("gamma_e_reconciliation")).get("theta_basement_inclusion"))
    tbi_status = _text(tbi.get("status")) or "BASEMENT_INCLUSION_UNDECLARED"
    tbi_stories = ", ".join(_seq(tbi.get("theta_stories"))) or "—"
    tbi_decl = tbi.get("has_rigid_basement_declared")
    tbi_decl_txt = (
        _lbl(lang, "Yes", "Var")
        if tbi_decl is True
        else (_lbl(lang, "No", "Yok") if tbi_decl is False else _lbl(lang, "Undeclared", "Beyan Edilmedi"))
    )
    theta_basement_note = (
        f'<p class="muted"><strong>{_esc(_lbl(lang, "θII Basement Scope Disclosure:", "θII Bodrum Kapsam Beyanı:"))}</strong> '
        f'{_esc(tbi_status)} · '
        f'{_esc(_lbl(lang, "Rigid basement declared", "Rijit bodrum beyanı"))}: {_esc(tbi_decl_txt)} · '
        f'{_esc(_lbl(lang, "θII storeys", "θII katları"))}: {_esc(tbi_stories)}</p>'
    )
    body = [
        f'<p class="muted">{_esc(behavior.get("modal_note") or _lbl(lang, "No modal-mass note supplied.", "Modal kütle notu sağlanmadı."))}</p>',
        render_gamma_e_and_sway_note_html(summary, lang=lang),
        _kv([
            (_lbl(lang, "Drift story-case-directions evaluated", "Değerlendirilen kat-yük-yön ötelemeleri"), drift.get("evaluated_count")),
            (_lbl(lang, "Drift story-case-directions expected", "Beklenen kat-yük-yön ötelemeleri"), drift.get("expected_count")),
            (_lbl(lang, "Drift rows shown in section 2.3", "Bölüm 2.3'te gösterilen öteleme satırları"), drift.get("shown_row_count") or drift.get("item_count")),
            (_lbl(lang, "Primary-direction drift rows", "Ana yön göreli öteleme satırları"), drift.get("primary_direction_count")),
            (_lbl(lang, "Max V04 theta_II", "Maks V04 θII"), _fmt(theta.get("max_theta_ii"), 5) or "—"),
        ]),
        *_render_beta_and_shears_html(behavior, lang=lang),
        *render_drifts_periods_diaphragm_html(_m(behavior.get("drifts_periods_diaphragm")), lang=lang),
        f"<h3>{_esc(theta_heading)}</h3>",
        _table(headers, rows[:_TABLE_LIMIT], _lbl(lang, "No storey second-order table supplied.", "Kat ikinci mertebe tablosu sağlanmadı.")),
        _truncation_note(min(len(rows), _TABLE_LIMIT), len(rows), _lbl(lang, "storey theta_II rows", "kat θII satırı"), lang=lang),
        theta_basement_note,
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

    critical_rows = []
    for item in critical:
        mag_u = _num(item.get("magnified_pmm_utilization"))
        pmm_sat = item.get("pmm_satisfied")
        tbdy_ok = item.get("all_tbdy_checks_met")
        if mag_u is not None and mag_u > 1.0:
            pmm_sat_disp: Any = (
                _lbl(lang, "1st-order only (2nd-order EXCEEDED)", "Yalnızca 1. mertebe (2. mertebe AŞILDI)")
                if pmm_sat is True
                else pmm_sat
            )
            tbdy_ok_disp: Any = (
                _lbl(lang, "False (2nd-order PMM EXCEEDED)", "False (2. mertebe PMM AŞILDI)")
                if tbdy_ok is True
                else tbdy_ok
            )
        else:
            pmm_sat_disp = pmm_sat
            tbdy_ok_disp = tbdy_ok
        critical_rows.append([
            item.get("member_id"),
            item.get("label"),
            item.get("story"),
            item.get("section"),
            item.get("tie_label"),
            _fmt(item.get("rho_percent"), 2),
            _fmt(item.get("pmm_max_utilization")),
            _fmt(item.get("magnified_pmm_utilization")),
            item.get("governing_case") or item.get("governing_combo") or "—",
            pmm_sat_disp,
            tbdy_ok_disp,
        ])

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
    fnd_cont_ids = sorted({
        _text(item.get("member_id"))
        for item in failed
        if "FOUNDATION_DEPTH_BELOW_CONTINUATION" in _text(item.get("reason"))
        or "FOUNDATION_CONTINUATION" in _text(item.get("reason"))
    })
    shear_fail_ids = sorted({_text(mid) for mid in _seq(shear_eng.get("exceedance_member_ids")) if _text(mid)})
    union_fail_ids = sorted(set(gate_fail_ids) | set(shear_fail_ids))
    native = _m(columns.get("native_etabs_pmm"))
    native_ids = ", ".join(_text(item.get("member_id")) for item in _seq(native.get("exceedance_members"))) or "—"
    col_8corner_rev = _int(columns.get("seismic_8corner_review_count")) or _int(
        _m(_m(_m(summary.get("global_behavior")).get("spectral_demand_policy")).get("columns_pmm_envelope")).get("bound_review_required")
    )
    pmm_row_lbl = (
        _lbl(lang, "Direct magnified static/gravity PMM utilization > 1.00", "Doğrudan büyütülmüş statik/düşey PMM oranı > 1.00")
        if col_8corner_rev > 0
        else _lbl(lang, "Direct magnified PMM utilization > 1.00", "Doğrudan büyütülmüş PMM oranı > 1.00")
    )
    unified_rows = [
        [_lbl(lang, "Axial load (Nd ≤ 0.40 Ac fck)", "Eksenel yük (Nd ≤ 0.40 Ac fck)"), _int(axial_eng.get("exceedances")), "—"],
        [pmm_row_lbl, len(pmm_fail_ids), ", ".join(pmm_fail_ids) or "—"],
        *(
            [[_lbl(lang, "Seismic 8-corner envelope > 1.00 (GAP-018 review, not gate FAIL)", "Deprem 8-köşe zarfı > 1.00 (GAP-018 inceleme, kapı FAIL değil)"), col_8corner_rev, "—"]]
            if col_8corner_rev > 0
            else []
        ),
        [_lbl(lang, "Column gate FAIL rows", "Kolon kapısı FAIL satırları"), len(gate_fail_ids), ", ".join(gate_fail_ids) or "—"],
        [_lbl(lang, "Connected-beam design exceedance among FAIL rows", "FAIL satırları içinde bağlı kiriş tasarım aşımı"), len(beam_design_ids), ", ".join(beam_design_ids) or "—"],
        [_lbl(lang, "Connected-beam shear/stirrup among FAIL rows", "FAIL satırları içinde bağlı kiriş kesme/etriye aşımı"), len(beam_shear_ids), ", ".join(beam_shear_ids) or "—"],
        [_lbl(lang, "Column confinement among FAIL rows", "FAIL satırları içinde kolon sarılma bölgesi aşımı"), len(confinement_ids), ", ".join(confinement_ids) or "—"],
        [_lbl(lang, "Foundation continuation among FAIL rows (TBDY §7.3.4.1)", "FAIL satırları içinde temel donatı devamı aşımı (TBDY §7.3.4.1)"), len(fnd_cont_ids), ", ".join(fnd_cont_ids) or "—"],
        [_lbl(lang, f"Capacity shear Ve/Vr ({_text(shear_eng.get('basis')) or 'r10_live'})", f"Kapasite kesmesi Ve/Vr ({_text(shear_eng.get('basis')) or 'r10_live'})"), len(shear_fail_ids), ", ".join(shear_fail_ids) or "—"],
        [
            _lbl(lang, "Native ETABS PMM station-row exceedances", "Doğal ETABS PMM istasyon-satırı aşımları"),
            _int(native.get("exceedance_row_count")),
            native_ids,
        ],
        [_lbl(lang, "Union of column-gate FAIL and capacity-shear exceedance", "Kolon kapısı FAIL ve kapasite kesme aşımı birleşimi"), len(union_fail_ids), ", ".join(union_fail_ids) or "—"],
    ]

    rot_audit = _m(columns.get("column_shear_audit"))
    rot_holds = _seq(rot_audit.get("rotated_holds"))
    rot_block: list[str] = []
    if rot_holds:
        mp_basis = _m(rot_audit.get("mp_overstrength_basis"))
        rot_h3 = _lbl(
            lang,
            f"Rotated Column Capacity Shear Holds (TBDY §7.3.7 — P1-3 · {len(rot_holds)} holds)",
            f"Dönmüş Eksenli Kolon Kapasite Kesmesi HOLD Kayıtları (TBDY §7.3.7 — P1-3 · {len(rot_holds)} bekleyen)",
        )
        rot_block = [
            f"<h3>{_esc(rot_h3)}</h3>",
            _table(
                [
                    _lbl(lang, "Member", "Eleman"),
                    _lbl(lang, "Label", "Etiket"),
                    _lbl(lang, "Storey", "Kat"),
                    _lbl(lang, "Angle (°)", "Açı (°)"),
                    _lbl(lang, "Status", "Durum"),
                    _lbl(lang, "Reason", "Gerekçe"),
                ],
                [[
                    _m(h).get("member_id"),
                    _m(h).get("label"),
                    _m(h).get("story"),
                    _fmt(_m(h).get("local_axis_angle_deg"), 2),
                    _m(h).get("status"),
                    _m(h).get("reason"),
                ] for h in rot_holds],
            ),
            f'<p class="muted">{_esc(_lbl(lang, "Basis note:", "Dayanak notu:"))} {_esc(mp_basis.get("formula") or "Mp = 1.4 * Mr")} ({_esc(mp_basis.get("tbdy_clause") or "TBDY 2018 §7.3.7.2")}). {_esc(mp_basis.get("scwb_basis_distinct") or "")}</p>',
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
        grav_title = _lbl(
            lang,
            f"Gravity-combo Ve >> Vd review ({grav_ve_review} shown in top shear rows):",
            f"Düşey-yük kombinasyonu Ve >> Vd incelemesi (en kritik kesme satırlarında {grav_ve_review} adet):",
        )
        grav_body = _lbl(
            lang,
            "Capacity-shear Ve significantly exceeds raw gravity shear Vd on a non-seismic combination; verify beam ΣMp capping and wall-pier modeling before increasing transverse steel.",
            "Kapasite kesme kuvveti Ve, deprem dışı bir kombinasyonda ham düşey kesme kuvveti Vd'yi belirgin biçimde aşmaktadır; enine donatıyı artırmadan önce kiriş ΣMp sınırlandırmasını ve perde modellemesini doğrulayın.",
        )
        grav_ve_note = [f'<p class="muted"><strong>{_esc(grav_title)}</strong> {_esc(grav_body)}</p>']

    reconcil_h3 = _lbl(
        lang,
        "Unified Column Check Reconciliation (Axial + PMM + Capacity Shear)",
        "Birleşik Kolon Kontrol Mutabakatı (Eksenel + PMM + Kapasite Kesmesi)",
    )
    reconcil_note = _lbl(
        lang,
        "Column gate FAIL is not a second-order PMM count. Direct magnified PMM exceedance is counted only where magnified utilization exceeds 1.00. Native ETABS PMM is a separate station check.",
        "Kolon kapısı FAIL sayısı ikinci mertebe PMM aşım sayısı değildir. Doğrudan büyütülmüş PMM aşımı yalnızca büyütülmüş oran 1.00'i aştığında sayılır. Doğal ETABS PMM ayrı bir istasyon kontrolüdür.",
    )
    native_h3 = _lbl(
        lang,
        "Native ETABS PMM (separate from magnified design PMM)",
        "Doğal ETABS PMM (Büyütülmüş Tasarım PMM'den Ayrı)",
    )
    hold_note = _lbl(
        lang,
        "Columns held by policy/scope gates still have PMM and reinforcement computed in the schedule below.",
        "Kapsam/politika kapıları nedeniyle HOLD durumundaki kolonların PMM ve donatı hesapları aşağıdaki çizelgede yer almaktadır.",
    )
    cl_note = _lbl(
        lang,
        "ETABS default slab CARDINALPOINT=MIDDLE or beam non-Top Center insertion points prevent proven clear-length face cuts without changing G2 contracts.",
        "ETABS varsayılan döşeme CARDINALPOINT=MIDDLE veya kiriş Üst-Orta dışı ekleme noktaları, G2 sözleşmeleri değiştirilmeden serbest boy yüz kesimlerinin kanıtlanmasını engeller.",
    )
    failed_h3 = _lbl(lang, f"Failed columns ({len(failed_rows)})", f"Kalan Kolonlar ({len(failed_rows)})")
    critical_h3 = _lbl(
        lang,
        f"Critical column schedule rows (top {len(critical_rows)} of {_int(columns.get('total_schedule_rows'))} by utilization)",
        f"Kritik Kolon Donatı Çizelgesi Satırları (orana göre en kritik ilk {len(critical_rows)} / {_int(columns.get('total_schedule_rows'))})",
    )
    body = [
        _kv([
            (_lbl(lang, "Expected columns", "Beklenen kolon sayısı"), columns.get("expected_count")),
            (_lbl(lang, "Scheduled rows", "Donatı çizelgesi satırları"), columns.get("total_schedule_rows")),
        ]),
        *render_column_engineering_html(col_eng, lang=lang),
        *grav_ve_note,
        *rot_block,
        f"<h3>{_esc(reconcil_h3)}</h3>",
        f'<p class="muted">{_esc(reconcil_note)}</p>',
        _table(
            [_lbl(lang, "Check family", "Kontrol Ailesi"), _lbl(lang, "Count", "Adet"), _lbl(lang, "Affected column IDs", "Etkilenen Kolon ID'leri")],
            unified_rows,
        ),
        *(
            [
                f"<h3>{_esc(native_h3)}</h3>",
                _kv([
                    (_lbl(lang, "Columns", "Kolonlar"), f"{_int(native.get('evaluated_column_count'))}/{_int(native.get('expected_column_count'))}"),
                    (_lbl(lang, "Stations", "İstasyonlar"), f"{_int(native.get('evaluated_station_count'))}/{_int(native.get('expected_station_count'))}"),
                    (_lbl(lang, "Status", "Durum"), native.get("status") or "—"),
                    (_lbl(lang, "Station-row exceedances", "İstasyon satırı aşımları"), _int(native.get("exceedance_row_count"))),
                    (_lbl(lang, "Columns with native exceedance", "Doğal aşım gözlenen kolonlar"), native_ids),
                ]),
            ]
            if native
            else []
        ),
        f'<h3>{_esc(_lbl(lang, "Column Gate Status Counts", "Kolon Kapısı Durum Sayıları"))}</h3>',
        _table(
            [_lbl(lang, "Status", "Durum"), _lbl(lang, "Count", "Adet")],
            status_rows,
            _lbl(lang, "No column status counts supplied.", "Kolon durum sayısı sağlanmadı."),
        ),
        f'<h3>{_esc(_lbl(lang, "Columns by storey", "Katlara Göre Kolonlar"))}</h3>',
        _table(
            [_lbl(lang, "Storey", "Kat"), _lbl(lang, "Total", "Toplam"), _lbl(lang, "Conditional/OK", "Koşullu/Uygun"), _lbl(lang, "Failed", "Kalan"), _lbl(lang, "Hold", "Bekleyen (HOLD)")],
            storey_rows,
            _lbl(lang, "No column storey data supplied.", "Kat bazlı kolon verisi sağlanmadı."),
        ),
        *(
            [
                f'<h3>{_esc(_lbl(lang, "Hold reasons breakdown (Policy / Scope Gates vs Structural Failures)", "Bekleme (HOLD) Gerekçeleri Dağılımı (Kapsam Kapıları vs Yapısal Yetersizlikler)"))}</h3>',
                _table(
                    [_lbl(lang, "Hold Reason", "Bekleme Gerekçesi"), _lbl(lang, "Columns", "Kolon")],
                    [[key, val] for key, val in _m(columns.get("hold_reason_counts")).items()],
                ),
                f'<p class="muted">{_esc(hold_note)}</p>',
            ]
            if _m(columns.get("hold_reason_counts"))
            else []
        ),
        *(
            [
                f'<h3>{_esc(_lbl(lang, "Column Clear-Length Atomic Root Causes (r10_live physical_clear_lengths)", "Kolon Serbest Boyu Kök Nedenleri (r10_live physical_clear_lengths)"))}</h3>',
                _table(
                    [_lbl(lang, "Status / Atomic Root Cause", "Durum / Kök Neden"), _lbl(lang, "Columns", "Kolon")],
                    [[key, val] for key, val in _m(columns.get("clear_length_reason_breakdown")).items()],
                ),
                f'<p class="muted">{_esc(cl_note)}</p>',
            ]
            if _m(columns.get("clear_length_reason_breakdown"))
            else []
        ),
        f"<h3>{_esc(failed_h3)}</h3>",
        _table(
            [
                _lbl(lang, "Member", "Eleman"),
                _lbl(lang, "Label", "Etiket"),
                _lbl(lang, "Storey", "Kat"),
                _lbl(lang, "Section", "Kesit"),
                _lbl(lang, "Rebar", "Donatı"),
                _lbl(lang, "Ties", "Etriye"),
                _lbl(lang, "First-order PMM utilization", "Birinci Mertebe PMM Oranı"),
                _lbl(lang, "Magnified PMM utilization", "Büyütülmüş PMM Oranı"),
                _lbl(lang, "Failure Reason", "Yetersizlik Gerekçesi"),
            ],
            failed_rows,
            _lbl(lang, "No failed columns recorded.", "Kalan kolon kaydı yok."),
        ),
        f"<h3>{_esc(critical_h3)}</h3>",
        _table(
            [
                _lbl(lang, "Member", "Eleman"),
                _lbl(lang, "Rebar Label", "Donatı Etiketi"),
                _lbl(lang, "Storey", "Kat"),
                _lbl(lang, "Section", "Kesit"),
                _lbl(lang, "Ties", "Etriye"),
                _lbl(lang, "rho %", "Donatı Oranı ρ (%)"),
                _lbl(lang, "Maximum PMM utilization", "Maksimum PMM Oranı"),
                _lbl(lang, "Magnified PMM utilization", "Büyütülmüş PMM Oranı"),
                _lbl(lang, "Load / Combo", "Yük / Komb."),
                _lbl(lang, "PMM OK", "PMM Uygun"),
                _lbl(lang, "TBDY Ties OK", "TBDY Etriye Uygun"),
            ],
            critical_rows,
            _lbl(lang, "No column candidate schedule supplied.", "Kolon aday donatı çizelgesi sağlanmadı."),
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
        item.get("governing_case") or item.get("governing_combo") or "—",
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
                req_lbl = _lbl(lang, "REQUIRED", "ZORUNLU")
                diag_txt = f"{req_lbl} (Asd={asd_v:.0f} mm², γ={gam_v:.1f}°{f', {bnd_v}' if bnd_v else ''})"
            else:
                diag_txt = _lbl(lang, "REQUIRED", "ZORUNLU")
        elif it.get("diagonal_reinforcement_required") is False:
            diag_txt = _lbl(lang, "No", "Hayır")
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
            (_lbl(lang, "Physical beams", "Fiziksel kiriş sayısı"), beams.get("beam_count")),
            (_lbl(lang, "Reinforced-concrete beams", "Betonarme kirişler"), rc_beams if rc_beams is not None else "—"),
            (_lbl(lang, "Steel beams (PROVEN_NON_CONCRETE)", "Çelik kirişler (PROVEN_NON_CONCRETE)"), steel_beams if steel_beams is not None else "—"),
            (
                _lbl(lang, "ULS qualified beams", "TSU/ULS yeterli kirişler"),
                _lbl(
                    lang,
                    f"{_int(beams.get('qualified_beam_count'))} / {_int(beams.get('beam_count'))} physical beams",
                    f"{_int(beams.get('qualified_beam_count'))} / {_int(beams.get('beam_count'))} fiziksel kiriş",
                ),
            ),
            (_lbl(lang, "Native force vectors checked", "Kontrol edilen doğal kuvvet vektörü"), beams.get("native_force_vectors_checked")),
            (_lbl(lang, "ULS axial/flexure/torsion status", "ULS eksenel/eğilme/burulma durumu"), beams.get("uls_status")),
            (_lbl(lang, "Max N=0 M3 utilization", "Maks N=0 M3 kullanım oranı"), _fmt(beams.get("max_n0_m3_utilization"))),
            (_lbl(lang, "Max axial interval-box utilization", "Maks eksenel aralık-kutu kullanım oranı"), _fmt(beams.get("max_axial_interval_box_utilization"))),
            (_lbl(lang, "Max combined shear-torsion web ratio", "Maks birleşik kesme-burulma gövde oranı"), _fmt(beams.get("max_combined_shear_torsion_web_ratio"))),
            (_lbl(lang, "Concurrent longitudinal exceedance counts", "Eşzamanlı boyuna donatı aşım sayısı"), long_n),
            (_lbl(lang, "Concurrent stirrup exceedance counts", "Eşzamanlı etriye aşım sayısı"), stir_n),
            (_lbl(lang, "Combined web crushing exceedance counts", "Birleşik gövde ezilmesi aşım sayısı"), web_n),
            (
                _lbl(lang, "Concurrent ULS exceedance-count sum", "Eşzamanlı ULS aşım sayısı toplamı"),
                _lbl(
                    lang,
                    f"{concurrent_uls} = {long_n} + {stir_n} + {web_n}; unit = concurrent ULS checks, not unique beams",
                    f"{concurrent_uls} = {long_n} + {stir_n} + {web_n}; birim = eşzamanlı ULS kontrolleri (tekil kiriş sayısı değildir)",
                ),
            ),
            (
                _lbl(lang, "Unique non-qualified beams", "Tekil yetersiz kiriş sayısı"),
                _lbl(lang, f"{_int(beams.get('non_qualified_total'))}; unit = beams", f"{_int(beams.get('non_qualified_total'))}; birim = kiriş"),
            ),
            (
                _lbl(lang, "Selected-cage shear Ve/Vr > 1", "Seçilen kafes kesme oranı Ve/Vr > 1"),
                _lbl(lang, f"{_int(shear_eng.get('shear_exceedances'))}; unit = beams", f"{_int(shear_eng.get('shear_exceedances'))}; birim = kiriş"),
            ),
        ]),
        *render_beam_engineering_html(_m(beams.get("beam_engineering")), lang=lang),
        f'<h3>{_esc(_lbl(lang, "TS 500 §8.2 torsion classification counts", "TS 500 §8.2 Burulma Sınıflandırma Sayıları"))}</h3>',
        _table(
            [_lbl(lang, "Classification", "Sınıflandırma"), _lbl(lang, "Count", "Adet")],
            torsion_rows,
            _lbl(lang, "No torsion classifications supplied.", "Burulma sınıflandırması sağlanmadı."),
        ),
        *(
            [
                f'<h3>{_esc(_lbl(lang, "Beam-End Anchorage & Joint Bar Detailing (TBDY 7.4.3.1 / TS 500 §9.1)", "Kiriş Ucu Kenetlenme ve Birleşim Donatı Detayı (TBDY 7.4.3.1 / TS 500 §9.1)"))}</h3>',
                _kv([
                    (_lbl(lang, "Total classified ends", "Toplam sınıflandırılan uç"), sum(_int(v) for v in _m(beams.get("end_anchorage_counts")).values())),
                    (_lbl(lang, "Special anchorage / bar-diameter review required", "Özel kenetlenme / donatı çapı incelemesi gereken"), _int(beams.get("special_anchorage_required_ends"))),
                ]),
                _table(
                    [_lbl(lang, "Classification", "Sınıflandırma"), _lbl(lang, "Ends", "Uç Sayısı")],
                    [[k, v] for k, v in sorted(_m(beams.get("end_anchorage_counts")).items(), key=lambda kv: (-_int(kv[1]), kv[0]))],
                    _lbl(lang, "No beam-end anchorage classifications supplied.", "Kiriş ucu kenetlenme sınıflandırması sağlanmadı."),
                ),
            ]
            if _m(beams.get("end_anchorage_counts"))
            else []
        ),
        f'<h3>{_esc(_lbl(lang, f"Non-qualified / exceedance beams ({_int(beams.get("non_qualified_total"))})", f"Yetersiz / Aşım Gözlenen Kirişler ({_int(beams.get("non_qualified_total"))})"))}</h3>',
        *(
            [
                _kv([(_lbl(lang, "Status Breakdown", "Durum Dağılımı"), " · ".join(f"{k}: {v}" for k, v in _m(beams.get("non_qualified_status_counts")).items()))]),
            ]
            if _m(beams.get("non_qualified_status_counts"))
            else []
        ),
        _table(
            [
                _lbl(lang, "Member", "Eleman"),
                _lbl(lang, "Label", "Etiket"),
                _lbl(lang, "Storey", "Kat"),
                _lbl(lang, "Section", "Kesit"),
                _lbl(lang, "ULS Status", "ULS Durumu"),
                "N=0 M3",
                _lbl(lang, "Axial Box", "Eksenel Kutu"),
                "Nd / 0.10Ac fck",
                _lbl(lang, "Web Crush", "Gövde Ezilmesi"),
            ],
            nonq_rows,
            _lbl(lang, "All evaluated beams are ULS qualified.", "Değerlendirilen tüm kirişler ULS açısından yeterlidir."),
        ),
        (
            f'<p class="muted">{_esc(_lbl(lang, f"Truncated table: showing the first {len(nonq_rows)} of {_int(beams.get("non_qualified_total"))} non-qualified beams in sealed source order. This is not a utilization ranking.", f"Kısaltılmış tablo: mühürlü kaynak sırasına göre toplam {_int(beams.get("non_qualified_total"))} yetersiz kirişten ilk {len(nonq_rows)} tanesi gösteriliyor. Bu sıralama kullanım oranına göre değildir."))}</p>'
            if _int(beams.get("non_qualified_total")) > len(nonq_rows)
            else ""
        ),
        f'<h3>{_esc(_lbl(lang, f"Top governing beams (top {len(gov_rows)} by utilization)", f"En Kritik Kirişler (kullanım oranına göre ilk {len(gov_rows)})"))}</h3>',
        _table(
            [
                _lbl(lang, "Member", "Eleman"),
                _lbl(lang, "Label", "Etiket"),
                _lbl(lang, "Storey", "Kat"),
                _lbl(lang, "Section", "Kesit"),
                _lbl(lang, "ULS Status", "ULS Durumu"),
                _lbl(lang, "Governing Ratio", "Yönetici Oran"),
                _lbl(lang, "Load / Combo", "Yük / Komb."),
                _lbl(lang, "Torsion Class", "Burulma Sınıfı"),
            ],
            gov_rows,
            _lbl(lang, "No beam ULS records supplied.", "Kiriş ULS kaydı sağlanmadı."),
        ),
        f'<h3>{_esc(_lbl(lang, "Coupling beams (V26 — TBDY 7.6.8)", "Bağ Kirişleri (V26 — TBDY 7.6.8)"))}</h3>',
        *(
            [f'<p class="muted"><strong>{_esc(_lbl(lang, "Coupling beams: N/A (role=none) — wall-to-wall beams are evaluated as regular frame beams.", "Bağ kirişleri: Uygulanmaz (role=none) — perde arası kirişler normal çerçeve kirişi olarak değerlendirilir."))}</strong></p>']
            if (
                _text(coupling.get("outcome")).strip() == "NOT_APPLICABLE_NO_COUPLING_BEAMS"
                or _text(coupling.get("coupling_beam_role")).strip().lower() == "none"
                or any(
                    _m(r).get("key") == "coupling_beam" and _m(r).get("status") == "NOT_APPLICABLE_NO_COUPLING_BEAMS"
                    for r in _seq(_m(summary.get("formal_report_sections")).get("table42_full_matrix"))
                )
            )
            else []
        ),
        _kv([
            (_lbl(lang, "Evaluated", "Değerlendirilen"), coupling.get("evaluated_count")),
            (_lbl(lang, "Satisfied", "Sağlayan"), coupling.get("satisfied_count")),
            (_lbl(lang, "Failed", "Kalan"), coupling.get("failed_count")),
            (_lbl(lang, "Blocked", "Engellenen"), coupling.get("blocked_count")),
            (_lbl(lang, "Outcome", "Sonuç"), coupling.get("outcome")),
        ]),
        _table(
            [
                _lbl(lang, "Member", "Eleman"),
                _lbl(lang, "Label", "Etiket"),
                _lbl(lang, "Storey", "Kat"),
                _lbl(lang, "Section", "Kesit"),
                "ln/h",
                "Ve (kN)",
                "Ve / V_7.6.8.1",
                "Ve / Vr",
                "T / Tcr (kNm)",
                _lbl(lang, "Diagonal", "Çapraz"),
                _lbl(lang, "Status", "Durum"),
                _lbl(lang, "TBDY 7.6.8 / Anchorage Reason", "TBDY 7.6.8 / Ankraj Gerekçesi"),
            ],
            coupling_rows,
            _lbl(lang, "No coupling beams evaluated.", "Değerlendirilen bağ kirişi yok."),
        ),
        *(
            [
                f'<h3>{_esc(_lbl(lang, "Beam Serviceability — Deflection & Crack Width (V29 / V30 · TS 500 §§13.2–13.3)", "Kiriş Kullanılabilirlik — Sehim ve Çatlak Genişliği (V29 / V30 · TS 500 §§13.2–13.3)"))}</h3>',
                _kv([
                    (
                        _lbl(lang, "Deflection (V29)", "Sehim (V29)"),
                        _lbl(
                            lang,
                            f"{_int(_m(beams.get('serviceability')).get('deflection_within_limit'))} within limit · {_int(_m(beams.get('serviceability')).get('deflection_exceedances'))} EXCEEDANCES / {_int(_m(beams.get('serviceability')).get('evaluated_deflection'))} evaluated ({_int(_m(beams.get('serviceability')).get('outside_scope_count'))} steel excluded, {_int(_m(beams.get('serviceability')).get('missing_input_count'))} missing SLS)",
                            f"{_int(_m(beams.get('serviceability')).get('deflection_within_limit'))} sınır içinde · {_int(_m(beams.get('serviceability')).get('deflection_exceedances'))} AŞIM / {_int(_m(beams.get('serviceability')).get('evaluated_deflection'))} değerlendirilen ({_int(_m(beams.get('serviceability')).get('outside_scope_count'))} çelik hariç, {_int(_m(beams.get('serviceability')).get('missing_input_count'))} eksik SLS)",
                        ),
                    ),
                    (
                        _lbl(lang, "Crack Width (V30)", "Çatlak Genişliği (V30)"),
                        _lbl(
                            lang,
                            f"{_int(_m(beams.get('serviceability')).get('crack_within_limit'))} within limit · {_int(_m(beams.get('serviceability')).get('crack_exceedances'))} exceedances / {_int(_m(beams.get('serviceability')).get('evaluated_crack'))} evaluated",
                            f"{_int(_m(beams.get('serviceability')).get('crack_within_limit'))} sınır içinde · {_int(_m(beams.get('serviceability')).get('crack_exceedances'))} aşım / {_int(_m(beams.get('serviceability')).get('evaluated_crack'))} değerlendirilen",
                        ),
                    ),
                ]),
                _table(
                    [
                        _lbl(lang, "Member", "Eleman"),
                        _lbl(lang, "Label", "Etiket"),
                        _lbl(lang, "Storey", "Kat"),
                        _lbl(lang, "Section", "Kesit"),
                        _lbl(lang, "Span (mm)", "Açıklık (mm)"),
                        _lbl(lang, "Combo", "Kombinasyon"),
                        _lbl(lang, "δ_tot / Lim (mm)", "δ_top / Sınır (mm)"),
                        _lbl(lang, "Ratio", "Oran"),
                        _lbl(lang, "ω / Lim (mm)", "ω / Sınır (mm)"),
                        _lbl(lang, "Defl.", "Sehim"),
                        _lbl(lang, "Crack", "Çatlak"),
                    ],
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
                    _lbl(lang, "No beam SLS exceedances recorded.", "Kayıtlı kiriş SLS aşımı yok."),
                ),
            ]
            if _int(_m(beams.get("serviceability")).get("evaluated_deflection")) > 0
            else []
        ),
    ]
    return _section(chrome["sec_5"], body, section_id="sec-5")


_SUPPORT_HEADER_TR: dict[str, str] = {
    "Support": "Mesnet",
    "Punching": "Zımbalama",
    "Corner": "Köşe",
    "Force Ratio": "Kuvvet Oranı",
    "Continuation": "Donatı Devamı",
    "Local": "Yerel",
    "Overall": "Genel",
    "Reasons": "Gerekçeler",
}


def _render_walls_joints_slabs(summary: Mapping[str, Any], *, lang: str = "en") -> str:
    chrome = report_chrome_labels(lang)
    wj = _m(summary.get("walls_and_joints"))
    ss = _m(summary.get("slabs_and_supports"))
    raw_headers = _seq(ss.get("support_headers")) or [
        "Support", "Punching", "Corner", "Force Ratio", "Continuation", "Local", "Overall", "Reasons",
    ]
    headers = [
        _lbl(lang, _text(h), _SUPPORT_HEADER_TR.get(_text(h), _text(h)))
        for h in raw_headers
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
            (
                _lbl(lang, "Component Checks — Axial / Shear / Friction / PMM", "Bileşen Kontrolleri — Eksenel / Kesme / Sürtünme / PMM"),
                _lbl(
                    lang,
                    f"Axial {_int(ws_sum.get('evaluated_axial'))} ({_int(ws_sum.get('axial_limit_exceedances'))} exc) · Shear {_int(ws_sum.get('satisfied_capacity_shear'))}/{_int(ws_sum.get('evaluated_capacity_shear'))} · Friction {_int(ws_sum.get('satisfied_joints'))}/{_int(ws_sum.get('evaluated_joints'))} · PMM {_int(ws_sum.get('satisfied_pmm_boxes'))}/{_int(ws_sum.get('evaluated_pmm_boxes'))} · Detail {_int(ws_sum.get('satisfied_detail_panels'))}/{_int(ws_sum.get('evaluated_detail_panels'))}",
                    f"Eksenel {_int(ws_sum.get('evaluated_axial'))} ({_int(ws_sum.get('axial_limit_exceedances'))} aşım) · Kesme {_int(ws_sum.get('satisfied_capacity_shear'))}/{_int(ws_sum.get('evaluated_capacity_shear'))} · Sürtünme {_int(ws_sum.get('satisfied_joints'))}/{_int(ws_sum.get('evaluated_joints'))} · PMM {_int(ws_sum.get('satisfied_pmm_boxes'))}/{_int(ws_sum.get('evaluated_pmm_boxes'))} · Detay {_int(ws_sum.get('satisfied_detail_panels'))}/{_int(ws_sum.get('evaluated_detail_panels'))}",
                ),
            ),
            (
                _lbl(lang, "Full Project-Qualified Pier Design", "Tam Proje Onaylı Perde Tasarımı (Kabul Seviyesi Ayrımı)"),
                _lbl(
                    lang,
                    f"Conditional seismic {_int(ws_sum.get('conditional_seismic_sections'))}/{_int(ws_sum.get('evaluated_capacity_shear'))} · Full qualified 0/{_int(ws_sum.get('evaluated_capacity_shear'))} · Approved pier rebar 0/{_int(ws_sum.get('physical_walls'))} · Multi-panel web {_int(ws_sum.get('multi_panel_scheduled'))}/{_int(ws_sum.get('multi_panel_walls'))}",
                    f"Koşullu deprem kesiti {_int(ws_sum.get('conditional_seismic_sections'))}/{_int(ws_sum.get('evaluated_capacity_shear'))} · Tam onaylı 0/{_int(ws_sum.get('evaluated_capacity_shear'))} · Onaylı perde donatısı 0/{_int(ws_sum.get('physical_walls'))} · Çok-panelli gövde {_int(ws_sum.get('multi_panel_scheduled'))}/{_int(ws_sum.get('multi_panel_walls'))}",
                ),
            ),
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
            wall_kv.append((_lbl(lang, "Capacity Shear Basis (TBDY §7.6.6.3)", "Kapasite Kesmesi Dayanağı (TBDY §7.6.6.3)"), f"βv=[{bvs}] · {_lbl(lang, 'Branches', 'Dallar')}: {branches}{sens_txt}"))
            sw = _m(basis_audit.get("strong_wall_summary"))
            if _int(sw.get("expected")) > 0 or _int(sw.get("held")) > 0:
                sw_blk = " · ".join(f"{k}:{v}" for k, v in sorted(_m(sw.get("blocker_counts")).items())) or "—"
                wall_kv.append((
                    _lbl(lang, "Strong-Wall Blockers (TBDY §7.6.6.2)", "Güçlü Perde Engelleri (TBDY §7.6.6.2)"),
                    _lbl(
                        lang,
                        f"{_int(sw.get('satisfied'))}/{_int(sw.get('expected'))} satisfied, {_int(sw.get('held'))} held · {sw_blk}",
                        f"{_int(sw.get('satisfied'))}/{_int(sw.get('expected'))} sağlayan, {_int(sw.get('held'))} bekleyen · {sw_blk}",
                    ),
                ))
            comp_cnt = _int(basis_audit.get("compound_pier_hold_count"))
            if comp_cnt > 0:
                comp_msg = _lbl(
                    lang,
                    f"{comp_cnt} non-collinear (L/U/T) compound pier(s) held fail-closed pending 2D biaxial compound-section solver.",
                    f"{comp_cnt} adet doğrusal olmayan (L/U/T) bileşik perde, 2B iki eksenli bileşik kesit çözücüsü beklediği için güvenli-kapalı HOLD tutuldu.",
                )
                comp_banner.append(
                    f'<div class="banner"><strong>UNSUPPORTED_COMPOUND_PIER_GEOMETRY:</strong> {_esc(comp_msg)}</div>'
                )
        wall_h3 = _lbl(
            lang,
            "6.1 · Shear Wall Checks — Component vs Full Qualified Design",
            "6.1 · Perde Kontrolleri — Bileşen ve Tam Proje Onaylı Tasarım Ayrımı",
        )
        wall_note = _lbl(
            lang,
            f"Note: Component checks ({_int(ws_sum.get('evaluated_capacity_shear'))} sections; axial, shear, friction & PMM on assigned combinations) and full project-qualified pier design (0/{_int(ws_sum.get('evaluated_capacity_shear'))}) are separate acceptance levels.",
            f"Not: Bileşen kontrolleri ({_int(ws_sum.get('evaluated_capacity_shear'))} kesit; atanmış kombinasyonlarda eksenel, kesme, sürtünme ve PMM) ile tam proje onaylı perde tasarımı (0/{_int(ws_sum.get('evaluated_capacity_shear'))}) ayrı kabul seviyeleridir.",
        )
        wall_block = [
            f"<h3>{_esc(wall_h3)}</h3>",
            *comp_banner,
            _kv(wall_kv),
            f'<p class="muted">{_esc(wall_note)}</p>',
            _table(
                [
                    _lbl(lang, "Pier", "Perde"),
                    _lbl(lang, "Web Rebar", "Gövde Donatısı"),
                    _lbl(lang, "Boundary / Total", "Başlık / Toplam"),
                    "rho_h (%)",
                    "Vr (kN)",
                    _lbl(lang, "Max Axial", "Maks Eksenel"),
                    _lbl(lang, "Max PMM", "Maks PMM"),
                    _lbl(lang, "Max V2/Vr", "Maks V2/Vr"),
                    _lbl(lang, "Shear Friction", "Kesme Sürtünmesi"),
                ],
                pier_rows,
                _lbl(lang, "No rectangular pier schedules supplied.", "Dikdörtgen perde donatı çizelgesi sağlanmadı."),
            ),
        ]
    sf = _m(ss.get("slab_flexure"))
    ssls = _m(ss.get("slab_serviceability"))
    slab_block: list[str] = []
    if _int(sf.get("evaluated")) > 0 or _int(ssls.get("evaluated_deflection")) > 0:
        slab_kv = [
            (
                _lbl(lang, "Slab Strip Flexure Component (V27)", "Döşeme Şerit Eğilme Bileşeni (V27)"),
                _lbl(
                    lang,
                    f"{_int(sf.get('evaluated'))} / {_int(sf.get('expected'))} calculated ({_int(sf.get('satisfied_count'))} satisfied, {_int(sf.get('exceedance_count'))} exceeded, {_int(sf.get('fe_singularity_held_count'))} FE-singularity HOLD) — Full slab design incl. punching remains 0/{_int(sf.get('expected'))}",
                    f"{_int(sf.get('evaluated'))} / {_int(sf.get('expected'))} hesaplandı ({_int(sf.get('satisfied_count'))} sağlayan, {_int(sf.get('exceedance_count'))} aşım, {_int(sf.get('fe_singularity_held_count'))} SE-tekillik HOLD) — Zımbalama dahil tam döşeme tasarımı 0/{_int(sf.get('expected'))} kalır",
                ),
            ),
            (
                _lbl(lang, "Slab Deflection (V28)", "Döşeme Sehimi (V28)"),
                _lbl(
                    lang,
                    f"{_int(ssls.get('deflection_within_limit'))} within limit · {_int(ssls.get('deflection_exceedances'))} EXCEEDANCES · {_int(ssls.get('fe_singularity_held_count'))} FE-singularity HOLD / {_int(ssls.get('evaluated_deflection'))} evaluated",
                    f"{_int(ssls.get('deflection_within_limit'))} sınır içinde · {_int(ssls.get('deflection_exceedances'))} AŞIM · {_int(ssls.get('fe_singularity_held_count'))} SE-tekillik HOLD / {_int(ssls.get('evaluated_deflection'))} değerlendirilen",
                ),
            ),
            (
                _lbl(lang, "Slab Crack Width (V31)", "Döşeme Çatlak Genişliği (V31)"),
                _lbl(
                    lang,
                    f"{_int(ssls.get('crack_within_limit'))} within limit · {_int(ssls.get('crack_exceedances'))} EXCEEDANCES / {_int(ssls.get('evaluated_crack'))} evaluated",
                    f"{_int(ssls.get('crack_within_limit'))} sınır içinde · {_int(ssls.get('crack_exceedances'))} AŞIM / {_int(ssls.get('evaluated_crack'))} değerlendirilen",
                ),
            ),
        ]
        excl_walls = _int(ssls.get("excluded_wall_with_slab_section_count"))
        if excl_walls > 0:
            slab_kv.append((_lbl(lang, "Excluded Walls w/ Slab Section", "Döşeme Kesitli Hariç Perdeler"), str(excl_walls)))
        if "fe_singularity_suspected_exceedances" in ssls or "ts500_min_rho_violated_exceedances" in ssls:
            slab_kv.append((
                _lbl(lang, "SLS Triage (Fail-Closed)", "SLS Ayrıştırması (Güvenli-Kapalı)"),
                _lbl(
                    lang,
                    f"{_int(ssls.get('fe_singularity_suspected_exceedances'))} FE peak singularity suspected (n>=16, peak/p95>2.0) · {_int(ssls.get('ts500_min_rho_violated_exceedances'))} TS 500 rho_min<0.002 (exceedances NOT clipped)",
                    f"{_int(ssls.get('fe_singularity_suspected_exceedances'))} olası SE pik tekilliği (n>=16, pik/p95>2.0) · {_int(ssls.get('ts500_min_rho_violated_exceedances'))} TS 500 rho_min<0.002 (aşımlar kırpılmaz)",
                ),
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
            f'<h3>{_esc(_lbl(lang, "6.4 · Slab Strip Flexure & Serviceability (V27 / V28 / V31 · TS 500)", "6.4 · Döşeme Şerit Eğilmesi ve Kullanılabilirlik (V27 / V28 / V31 · TS 500)"))}</h3>',
            _kv(slab_kv),
            _table(
                [
                    _lbl(lang, "Slab / ID", "Döşeme / ID"),
                    _lbl(lang, "Storey", "Kat"),
                    "h (mm)",
                    "ln (mm)",
                    _lbl(lang, "δ_tot / Lim (mm)", "δ_top / Sınır (mm)"),
                    _lbl(lang, "ω / Lim (mm)", "ω / Sınır (mm)"),
                    _lbl(lang, "Defl.", "Sehim"),
                    _lbl(lang, "Crack", "Çatlak"),
                    _lbl(lang, "Diag.", "Tanı"),
                ],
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
                _lbl(lang, "No slab SLS exceedances recorded.", "Kayıtlı döşeme SLS aşımı yok."),
            ),
        ]
        if _seq(ssls.get("top_fe_singularity_holds")):
            slab_block.extend([
                f'<h4>{_esc(_lbl(lang, "FE Corner Singularity HOLDs (Design Strip Required — NOT Physical PASS)", "Sonlu Eleman Köşe Tekilliği HOLD Kayıtları (Tasarım Şeridi Gerekir — Fiziksel PASS Değildir)"))}</h4>',
                _table(
                    [
                        _lbl(lang, "Slab / ID", "Döşeme / ID"),
                        _lbl(lang, "Storey", "Kat"),
                        "h (mm)",
                        "ln (mm)",
                        _lbl(lang, "Raw δ_tot / Lim (mm)", "Ham δ_top / Sınır (mm)"),
                        _lbl(lang, "Raw ω / Lim (mm)", "Ham ω / Sınır (mm)"),
                        _lbl(lang, "Status", "Durum"),
                        _lbl(lang, "Diag.", "Tanı"),
                    ],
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
                    _lbl(lang, "No FE singularity holds recorded.", "Kayıtlı sonlu eleman tekilliği HOLD yok."),
                ),
            ])
    fc_cont = _m(ss.get("foundation_continuation"))
    fc_cont_kv = []
    if _int(fc_cont.get("evaluated_columns")) > 0:
        margin_txt = (
            f", {_lbl(lang, 'min margin', 'min pay')} {_fmt(fc_cont.get('min_margin_mm'), 0)} mm"
            if fc_cont.get("min_margin_mm") is not None
            else ""
        )
        fc_cont_kv.append((
            _lbl(lang, "Foundation continuation (TBDY 7.3.4.1)", "Temel donatı devamı (TBDY 7.3.4.1)"),
            _lbl(
                lang,
                f"{_int(fc_cont.get('sufficient_columns'))} / {_int(fc_cont.get('evaluated_columns'))} columns, "
                f"{_int(fc_cont.get('failed_columns'))} failed, "
                f"{_int(fc_cont.get('total_interfaces'))} interfaces{margin_txt}",
                f"{_int(fc_cont.get('sufficient_columns'))} / {_int(fc_cont.get('evaluated_columns'))} kolon, "
                f"{_int(fc_cont.get('failed_columns'))} kalan, "
                f"{_int(fc_cont.get('total_interfaces'))} arayüz{margin_txt}",
            ),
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
            f"{_fmt(bearing_lim, 2)} kPa · {_lbl(lang, 'util', 'oran')} {_fmt(bearing_util, 3)} ({mf_cp.get('bearing_status')})"
            if bearing_lim is not None
            else str(mf_cp.get("bearing_status") or "HOLD_BEARING_LIMIT_NOT_DECLARED")
        )
        qmax_s = _num(mf_cp.get("service_qmax_kpa"))
        qmin_s = _num(mf_cp.get("service_qmin_kpa"))
        xc_rel = _num(mf_xc.get("max_relative_diff"))
        xc_txt = (
            f"{mf_xc.get('status')} ({_int(mf_xc.get('within_tolerance_count'))}/{_int(mf_xc.get('checked_nodes'))}, {_lbl(lang, 'max rel', 'maks bağıl fark')} {_fmt((xc_rel or 0.0) * 100.0, 3)}%)"
            if _int(mf_xc.get("checked_nodes")) > 0
            else str(mf_xc.get("status") or "—")
        )
        bc = _m(mf_pu.get("branch_counts"))
        branch_txt = (
            _lbl(
                lang,
                f" · Int {_int(bc.get('INTERIOR'))} / Edge {_int(bc.get('EDGE'))} / Corner {_int(bc.get('CORNER'))}",
                f" · İç {_int(bc.get('INTERIOR'))} / Kenar {_int(bc.get('EDGE'))} / Köşe {_int(bc.get('CORNER'))}",
            )
            if bc
            else ""
        )
        pu_case = _text(mf_pu.get("case")).strip()
        pu_case_txt = (
            _lbl(lang, f" · case {pu_case or '—'}", f" · yük {pu_case or '—'}")
        )
        mat_kv = [
            (
                _lbl(lang, "Mat Status / Panels", "Radye Durumu / Paneller"),
                _lbl(
                    lang,
                    f"{mf.get('status') or '—'} · {_int(mf_cp.get('evaluated_panel_count'))}/{_int(mf.get('total_mat_panels'))} evaluated ({_int(mf.get('sloped_mat_panels'))} sloped, {_int(mf_cp.get('held_panel_count'))} held)",
                    f"{mf.get('status') or '—'} · {_int(mf_cp.get('evaluated_panel_count'))}/{_int(mf.get('total_mat_panels'))} değerlendirilen ({_int(mf.get('sloped_mat_panels'))} eğimli, {_int(mf_cp.get('held_panel_count'))} HOLD)",
                ),
            ),
            (
                _lbl(lang, "Service Soil Pressure (V34)", "Kullanım Zemin Gerilmesi (V34)"),
                _lbl(
                    lang,
                    f"min {_fmt(qmin_s, 2)} kPa · max {_fmt(qmax_s, 2)} kPa ({mf_cp.get('service_qmax_location') or '—'}) · tension nodes {_int(mf_cp.get('service_tension_node_count'))}",
                    f"min {_fmt(qmin_s, 2)} kPa · maks {_fmt(qmax_s, 2)} kPa ({mf_cp.get('service_qmax_location') or '—'}) · çekme düğümü {_int(mf_cp.get('service_tension_node_count'))}",
                ),
            ),
            (_lbl(lang, "Bearing Limit Check", "Zemin Emniyet Gerilmesi Kontrolü"), bearing_txt),
            (_lbl(lang, "Spring vs Reaction Cross-Check (-K·Uz vs FZ/A)", "Yay - Tepki Çapraz Kontrolü (-K·Uz vs FZ/A)"), xc_txt),
            (
                _lbl(lang, "Column-Mat Punching (V35/V36 · TS 500)", "Kolon-Radye Zımbalama (V35/V36 · TS 500)"),
                _lbl(
                    lang,
                    f"{_int(mf_pu.get('evaluated_count'))}/{_int(mf_pu.get('total_interfaces'))} evaluated ({_int(mf_pu.get('within_limit_count'))} OK, {_int(mf_pu.get('exceedance_count'))} exc, {_int(mf_pu.get('held_count'))} held){branch_txt}{pu_case_txt}",
                    f"{_int(mf_pu.get('evaluated_count'))}/{_int(mf_pu.get('total_interfaces'))} değerlendirilen ({_int(mf_pu.get('within_limit_count'))} uygun, {_int(mf_pu.get('exceedance_count'))} aşım, {_int(mf_pu.get('held_count'))} HOLD){branch_txt}{pu_case_txt}",
                ),
            ),
        ]
        sp = _m(mf_pu.get("seismic_punching"))
        if sp:
            mat_kv.append((_lbl(lang, "Seismic Punching", "Depremli Zımbalama"), str(sp.get("status") or "HOLD_SEISMIC_PUNCHING_CASE_REQUIRED")))
        mf_fl = _m(mf.get("flexure"))
        if mf_fl:
            fl_util = _num(mf_fl.get("max_utilization"))
            fl_util_txt = f" · {_lbl(lang, 'max util', 'maks oran')} {_fmt(fl_util, 3)}" if fl_util is not None else ""
            mat_kv.append((
                _lbl(lang, "Mat Flexure (Wood–Armer As)", "Radye Eğilme (Wood–Armer As)"),
                _lbl(
                    lang,
                    f"{mf_fl.get('status') or '—'} · {_int(mf_fl.get('evaluated_panel_count'))}/{_int(mf_fl.get('total_panel_count'))} evaluated ({_int(mf_fl.get('within_limit_count'))} OK, {_int(mf_fl.get('exceedance_count'))} exc){fl_util_txt}",
                    f"{mf_fl.get('status') or '—'} · {_int(mf_fl.get('evaluated_panel_count'))}/{_int(mf_fl.get('total_panel_count'))} değerlendirilen ({_int(mf_fl.get('within_limit_count'))} uygun, {_int(mf_fl.get('exceedance_count'))} aşım){fl_util_txt}",
                ),
            ))
        hold_reasons = _m(mf_pu.get("hold_reason_counts"))
        if hold_reasons:
            mat_kv.append((_lbl(lang, "Punching Hold Breakdown", "Zımbalama HOLD Dağılımı"), " · ".join(f"{k}:{v}" for k, v in sorted(hold_reasons.items()))))
        uplift_txt = _lbl(
            lang,
            f"Linear analysis tension/uplift detected on {_int(mf_cp.get('compression_only_linear_uplift_panel_count'))} Compression Only mat panel(s). Replace with nonlinear static uplift verification before release.",
            f"{_int(mf_cp.get('compression_only_linear_uplift_panel_count'))} adet Yalnızca Basınç (Compression Only) radye panelinde doğrusal analiz çekme/kalkması saptandı. Serbest bırakma öncesi doğrusal olmayan statik kalkma doğrulaması ile değiştirin.",
        )
        uplift_banner = (
            [f'<div class="banner"><strong>MAT_COMPRESSION_ONLY_LINEAR_UPLIFT:</strong> {_esc(uplift_txt)}</div>']
            if mf_cp.get("compression_only_linear_uplift_detected") is True
            else []
        )
        punch_hold_rows = (
            [[k, v, pu_case or "—"] for k, v in sorted(hold_reasons.items(), key=lambda kv: (-_int(kv[1]), kv[0]))]
            if hold_reasons
            else ([["UNSPECIFIED_HOLD_REASON", _int(mf_pu.get("held_count")), pu_case or "—"]] if _int(mf_pu.get("held_count")) > 0 else [])
        )
        punch_hold_block = (
            [
                f'<h3>{_esc(_lbl(lang, "Punching Excluded / Held Interfaces Breakdown", "Zımbalama Dışarıda Kalan / Bekleyen Kolon Gerekçeleri"))}</h3>',
                _table(
                    [_lbl(lang, "Reason Code", "Gerekçe"), _lbl(lang, "Count", "Adet"), _lbl(lang, "Load / Combo", "Yük / Komb.")],
                    punch_hold_rows,
                ),
            ]
            if punch_hold_rows
            else []
        )
        def _mat_case_label(row_m: Mapping[str, Any]) -> str:
            sc = _text(row_m.get("service_case") or mf_cp.get("service_case")).strip()
            uc = _text(row_m.get("ultimate_case") or mf_cp.get("ultimate_case")).strip()
            if sc and uc and sc != uc:
                return f"{sc} / {uc}"
            return sc or uc or "—"

        mat_block = [
            f'<h3>{_esc(_lbl(lang, "6.5 · Mat Foundation Contact Pressure & Punching (V34 / V35 / V36 · TS 500)", "6.5 · Radye Temel Zemin Gerilmesi ve Zımbalama (V34 / V35 / V36 · TS 500)"))}</h3>',
            *uplift_banner,
            _kv(mat_kv),
            *punch_hold_block,
            _table(
                [
                    _lbl(lang, "Mat / ID", "Radye / ID"),
                    _lbl(lang, "Storey", "Kat"),
                    _lbl(lang, "Section", "Kesit"),
                    _lbl(lang, "Load / Case", "Yük Durumu"),
                    "h (m)",
                    _lbl(lang, "Area (m²)", "Alan (m²)"),
                    _lbl(lang, "q_serv min/max (kPa)", "q_kull min/maks (kPa)"),
                    _lbl(lang, "q_ult max (kPa)", "q_taşıma maks (kPa)"),
                    _lbl(lang, "Tension", "Çekme"),
                ],
                [[
                    f"{_m(r).get('label')} / {_m(r).get('uid')}",
                    _m(r).get("story"),
                    _m(r).get("sect_prop"),
                    _mat_case_label(_m(r)),
                    _fmt(_m(r).get("thickness_m"), 2),
                    _fmt(_m(r).get("area_m2"), 1),
                    f"{_fmt(_m(r).get('service_qmin_kpa'), 2)} / {_fmt(_m(r).get('service_qmax_kpa'), 2)}",
                    _fmt(_m(r).get("ultimate_qmax_kpa"), 2),
                    str(_int(_m(r).get("service_tension_nodes"))),
                ] for r in _seq(mf_cp.get("top_panels"))],
                _lbl(lang, "No evaluated horizontal mat panels recorded.", "Değerlendirilmiş yatay radye paneli kaydı yok."),
            ),
        ]
    body = [
        _kv([
            (_lbl(lang, "Wall capacity shear (V25)", "Perde kapasite kesmesi (V25)"), wj.get("wall_capacity_shear_status") or "—"),
            (_lbl(lang, "Beam-column joint shear (V22)", "Kolon-kiriş birleşim kesmesi (V22)"), _v22_partition_text(summary, lang=lang) or wj.get("joint_shear_status") or "—"),
            (_lbl(lang, "C29 3D joint detail", "C29 3B birleşim detayı"), wj.get("c29_joint_detail_status") or "—"),
            (_lbl(lang, "Slab minimum thickness (CHK-149)", "Döşeme minimum kalınlık (CHK-149)"), ss.get("slab_thickness_status") or "—"),
            (_lbl(lang, "Physical support disposition", "Fiziksel mesnet kararı"), ss.get("support_decision_summary") or "—"),
            *fc_cont_kv,
        ]),
        *wall_block,
        *render_wall_boundaries_html(_m(wj.get("wall_boundaries")), lang=lang),
        *render_wall_overturning_alpha_s_html(_m(wj.get("wall_overturning_alpha_s")), lang=lang),
        *(
            [
                f'<h3>{_esc(_lbl(lang, "Slab Thickness Scope & Geometry Breakdown (TS 500 §11.4.2 / §11.2.2)", "Döşeme Kalınlığı Kapsam ve Geometri Dağılımı (TS 500 §11.4.2 / §11.2.2)"))}</h3>',
                _table(
                    [_lbl(lang, "Category", "Kategori"), _lbl(lang, "Panels", "Paneller")],
                    [[k, v] for k, v in _m(ss.get("slab_thickness_reason_categories")).items()],
                ),
            ]
            if _m(ss.get("slab_thickness_reason_categories"))
            else []
        ),
        *slab_block,
        *mat_block,
        f'<h3>{_esc(_lbl(lang, f"Failed foundation supports ({_int(ss.get("failed_support_count"))})", f"Kalan Temel Mesnetleri ({_int(ss.get("failed_support_count"))})"))}</h3>',
        _table(
            headers,
            failed_rows[:_TABLE_LIMIT],
            _lbl(lang, "No failed foundation supports recorded.", "Kalan temel mesnedi kaydı yok."),
        ),
        _truncation_note(min(len(failed_rows), _TABLE_LIMIT), len(failed_rows), _lbl(lang, "failed support rows", "kalan mesnet satırı"), lang=lang),
    ]
    return _section(chrome["sec_6"], body, section_id="sec-6")


def _render_cards(summary: Mapping[str, Any], *, lang: str = "en") -> tuple[str, str]:
    chrome = report_chrome_labels(lang)
    cov = _m(summary.get("coverage"))
    headers = [
        _lbl(lang, "Card", "Kart"),
        _lbl(lang, "Disposition", "Durum"),
        _lbl(lang, "Evaluated", "İncelenen"),
        _lbl(lang, "Expected", "Beklenen"),
        _lbl(lang, "Source", "Kaynak"),
        _lbl(lang, "Detail", "Detay"),
    ]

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
        [_table(headers, delivered_rows, _lbl(lang, "No delivered V-cards recorded.", "Teslim edilen V-kartı kaydı yok."))],
    )

    supplied = _seq(cov.get("supplemental_sources_supplied"))
    sup_list = ", ".join(_text(s) for s in supplied)
    sup_note = (
        _lbl(lang, f"Supplemental sources supplied: {sup_list}", f"Sağlanan ek kaynaklar: {sup_list}")
        if supplied
        else _lbl(
            lang,
            "Supplemental sources supplied: none ([]). Capture the missing ETABS tables in Phase 2 to populate these cards.",
            "Sağlanan ek kaynak yok ([]). Bu kartları doldurmak için Faz 2'de eksik ETABS tablolarını yakalayın.",
        )
    )
    held_html = _section(
        f"{chrome['held_cards_prefix']} ({len(held_rows)} {_lbl(lang, 'cards', 'kart')})",
        [
            f'<p class="muted">{_esc(sup_note)}</p>',
            _table(headers, held_rows, _lbl(lang, "No cards held for missing inputs.", "Eksik girdi nedeniyle bekleyen kart yok.")),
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
    sec1_base = render_seismic_and_modal_html(_m(summary.get("seismic_and_modal")), lang=report_lang)
    role_map_html = render_model_load_role_map_html(summary, lang=report_lang)
    ts500_html = render_ts500_materials_html(summary, lang=report_lang)
    t42_full_html = render_table42_full_matrix_html(summary, lang=report_lang)
    sec1_extra = (
        f'<div class="formal-supplement">{role_map_html}{ts500_html}{t42_full_html}</div>'
        if (role_map_html or ts500_html or t42_full_html)
        else ""
    )
    sec1_html = f'<div id="sec-1">{sec1_base}{sec1_extra}</div>'
    sec3_html = f'<div id="sec-3">{render_irregularities_html(_m(summary.get("irregularities")), lang=report_lang)}</div>'
    sec7_html = f'<div id="sec-7">{render_joints_and_scwb_html(_m(summary.get("joints_and_scwb")), lang=report_lang)}</div>'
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
        f"{_render_kpi(summary, lang=report_lang)}\n"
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
