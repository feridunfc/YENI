"""Read-only HTML/table summary sections extracted verbatim from ``reporting.py``."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Mapping

from .engineering.preflight_diagnostics import build_diagnostic_panel
from .report_projection_labels import remap_diagnostic_panel_row
from .reporting_html_primitives import _table, _val

__all__ = [
    "_faz3_beam_and_c29_tables",
    "_preflight_audit_section",
    "_column_axial_html",
    "_column_pmm_html",
]


def _format_timestamp_with_istanbul(ts: Any) -> str:
    raw = "" if ts is None else str(ts).strip()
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


def _faz3_beam_and_c29_tables(building: Mapping[str, Any]) -> str:
    parts: list[str] = []
    coup = building.get("coupling_beams") or {}
    c_rows = [r for r in (coup.get("beams") or ()) if r.get("applicability") == "WALL_TO_WALL_ROLE_REVIEW"]
    if c_rows:
        parts.extend([
            "<h3>Coupling-beam classification and TBDY 7.6.8 qualification</h3>",
            _table((
                ("story", "Storey"), ("label", "Beam"), ("member_id", "ETABS ID"),
                ("structural_role", "Physical role"), ("physical_clear_span_mm", "Clear span ln (mm)"),
                ("ln_over_h_physical", "ln / h"), ("ve_physical_kn", "Physical Ve (kN)"),
                ("tbdy_7_6_8_1_shear_threshold_kn", "1.5 bw d fctd (kN)"),
                ("vr_confinement_kn", "Vr conf (kN)"), ("status", "Result"),
            ), c_rows),
        ])
    indep = building.get("beam_independent_design") or {}
    if indep:
        coverage = indep.get("demand_coverage") or {}
        summary_row = [{
            "beam_count": indep.get("beam_count"),
            "qualified": indep.get("qualified_beam_count"),
            "imported": coverage.get("imported"), "selected": coverage.get("selected"),
            "expected": coverage.get("expected"), "missing": coverage.get("missing"),
            "vectors": indep.get("native_force_vectors_checked"),
            "max_p_ratio": indep.get("max_axial_over_0_10_ac_fck"),
            "max_n0": indep.get("max_n0_m3_utilization"),
            "max_box": indep.get("max_axial_interval_box_utilization"),
            "max_web_tau": indep.get("max_combined_shear_torsion_web_ratio"),
            "uls_status": indep.get("uls_axial_flexure_torsion_status"),
            "sls_status": indep.get("serviceability_status"),
        }]
        parts.extend([
            "<h3>Independent beam axial-flexure, TS 500 8.2 torsion and end topology</h3>",
            _table((
                ("beam_count", "Physical beams"), ("qualified", "ULS qualified"),
                ("expected", "Expected rows"), ("imported", "Imported rows"), ("selected", "Assigned rows"),
                ("vectors", "Native rows checked"), ("missing", "Missing required rows"),
                ("max_p_ratio", "Max |P| / (0.10 Ac fck)"), ("max_n0", "Max N=0 ratio"),
                ("max_box", "Max [Nmin, Nmax] box ratio"), ("max_web_tau", "Max (V+T) web ratio"),
                ("uls_status", "ULS outcome"), ("sls_status", "Serviceability scope"),
            ), summary_row),
            "<p>Physical beam count is the ULS denominator. Reinforced-concrete and "
            "PROVEN_NON_CONCRETE steel beams are separate material populations. "
            "Concurrent ULS exceedance counts, unique non-qualified beams, and selected-cage "
            "shear Ve/Vr exceedances are different units and must not be added together.</p>",
        ])
        held = [{"member_id": b["member_id"], "status": b["uls_status"],
                 "issues": ", ".join(b["demand_coverage"]["issues"])}
                for b in indep.get("beams", ()) if b.get("uls_status") not in (None, "ULS_QUALIFIED")]
        if held:
            parts.append(_table((("member_id", "Beam ID"), ("status", "ULS outcome"), ("issues", "Coverage issues")), held))
        ties = [{**b["governing_stirrup"], "status": b["uls_status"]} for b in indep.get("beams", ())
                if b.get("governing_stirrup")]
        if ties:
            parts.extend(["<details><summary>Governing beam stirrup demands by physical station</summary>",
                _table((("member_id", "Beam ID"), ("load_case", "Combination"), ("basis", "Demand basis"),
                        ("element", "Element"), ("object_station_m", "Object station (m)"),
                        ("element_station_m", "Element station (m)"), ("zone", "Tie zone"),
                        ("asw_mm2", "Asw (mm²)"), ("pitch_mm", "Pitch (mm)"), ("v2_kn", "V2 (kN)"),
                        ("v2_step", "V2 step"), ("t_knm", "T (kN·m)"), ("t_step", "T step"),
                        ("ratio", "Stirrup ratio"), ("status", "ULS outcome")), ties), "</details>"])
    c29 = building.get("c29_joint_detail") or {}
    if c29.get("status") and c29["status"] != "NOT_APPLICABLE_OUTSIDE_C29_STACK":
        parts.append(_table((("status", "C29 detailing outcome"), ("reason", "Applicability"),
                             ("inspected_beam_ends", "Inspected ends"), ("verified_beam_ends", "Verified ends")), [c29]))
    if c29.get("joints"):
        j_rows = [{
            **j,
            "selection_role": c29.get("selection_role"),
            "approval": c29.get("original_project_approval"),
        } for j in c29["joints"]]
        parts.extend([
            "<h3>C29 three-storey 3D joint and reinforcement takeoff</h3>",
            _table((
                ("story", "Storey"), ("joint_id", "Joint"), ("column_id", "Column"),
                ("enclosure", "Enclosure"), ("hoop_station_count", "Joint hoops"),
                ("max_hoop_pitch_mm", "Max pitch (mm)"),
                ("naive_2d_min_clearance_mm", "2D overlay min clear (mm)"),
                ("registered_3d_min_clearance_mm", "3D registered min clear (mm)"),
                ("registered_3d_governing_pair", "Governing pair and clearance (mm)"),
                ("checked_pairs", "Pairs checked"), ("expected_pairs", "All pairs"),
                ("registered_3d_clash_count", "Clashing pairs"),
                ("selection_role", "Role"), ("approval", "Project approval"),
            ), j_rows),
        ])
    return "".join(parts)


def _preflight_audit_section(preflight: Mapping[str, Any] | None) -> str:
    if not isinstance(preflight, Mapping) or not preflight.get("checks"):
        return ""
    counts = preflight.get("status_counts") or {}
    counts_txt = " · ".join(f"{k}: {v}" for k, v in sorted(counts.items()))
    panel = preflight.get("diagnostic_panel")
    if not isinstance(panel, list) or not panel:
        panel = build_diagnostic_panel(preflight)
    rows = [
        remap_diagnostic_panel_row({
            "check_id": p.get("check_id"),
            "biomarker": p.get("biomarker") or p.get("check_id"),
            "tbdy_clause": p.get("tbdy_clause") or "TBDY 2018",
            "measured_value": p.get("measured_value") or "—",
            "reference_range": p.get("reference_range") or "—",
            "status": p.get("status"),
            "remediation_hint": p.get("remediation_hint") or (
                ", ".join(p.get("reasons") or ()) or "—"
            ),
        })
        for p in panel
        if isinstance(p, Mapping)
    ]
    return (
        '<section class="preflight-audit"><h2>TBDY-2018 Pre-Flight Model Audit Gate</h2>'
        f'<p><strong>Profile:</strong> {_val(preflight.get("profile_id"))} '
        f'({_val(preflight.get("mode"))}, scope={_val(preflight.get("scope"))}) · '
        f'<strong>Gate decision:</strong> {_val(preflight.get("gate_decision"))} · '
        f'<strong>Counts:</strong> {_val(counts_txt or "—")} · '
        f'<strong>Result SHA-256:</strong> {_val(preflight.get("result_sha256"))}</p>'
        '<p>Stiffness-profile PASS means the Table 4.2 template/profile is configured. '
        'It is not object-level verification of every column, wall, or slab. '
        'Object-level stiffness remains incomplete while those families still await .e2k evidence.</p>'
        + _table(
            (
                ("biomarker", "Check"),
                ("tbdy_clause", "TBDY Clause"),
                ("measured_value", "Measured Value"),
                ("reference_range", "Reference Range"),
                ("status", "Status"),
                ("remediation_hint", "Remediation / Notes"),
            ),
            rows,
        )
        + '</section>'
    )


def _column_axial_html(result: Mapping[str, Any], receipt_sha: str,
                       ledger: Mapping[str, Any] | None = None) -> str:
    plan = result["combination_plan"]
    columns = [{**item, **(item.get("governing") or {}), "column_status": item["status"]}
               for item in result["columns"]]
    combinations = []
    for item in result["columns"]:
        for check in item.get("combination_checks", []):
            combinations.append({"story": item["story"], "element_id": item["element_id"], **check})
    basis = {"ETABS_STRENGTH": "ETABS Strength selections", "ASSIGNED_DESIGN": "Assigned design combinations",
             "SAVED_DEFAULTS": "Recorded custom combination list"}.get(plan["source"], "Combination source unavailable")
    assignment = plan.get("design_assignment")
    coverage = ""
    if ledger is not None:
        coverage = (f'<p>Expected column–combination coverage: {_val(ledger["evaluated_count"])} / '
                    f'{_val(ledger["expected_count"])} · {_val(ledger["not_proven_count"])} unresolved'
                    + (' · Scope evidence incomplete' if not ledger["scope_complete"] else '')
                    + '</p>')
        if ledger["dependency_blockers"]:
            coverage += '<p>Source issues: ' + _val(', '.join(ledger["dependency_blockers"])) + '</p>'
    return (
        '<section class="percheck"><h2>Column axial compression · TS 500 Eq. (7.7)</h2>'
        + coverage
        + f'<p><strong>{_val(result["status"])}</strong> · {_val(basis)} · '
        f'{_val(result["completed_column_count"])}/{_val(result["expected_column_count"])} columns · '
        f'{_val(result["evaluated_member_combination_count"])}/{_val(result["expected_member_combination_count"])} '
        f'column–combination pairs · {_val(result["native_force_row_count"])} native rows.</p>'
        f'<p>ETABS concrete factor γc {_val(result["gamma_c"])}. The selected combinations and native output '
        'stations define the TS 500 numerical comparison. The JSON export includes the signed native force arrays.</p>'
        + (_table((("group", "Design group"), ("names", "Assigned ETABS combinations")),
                  [{"group": group, "names": ", ".join(names)} for group, names in assignment["groups"].items()])
           if assignment else '')
        + ('<ul>' + ''.join('<li>' + _val(code) + '</li>' for code in plan["blockers"]) + '</ul>'
           if plan["blockers"] else '')
        + _table((("name", "Combination"), ("operator", "Operator"), ("force_semantics", "Native force type")),
                 plan["combinations"])
        + _table((("story", "Story"), ("element_id", "ETABS Unique ID"), ("section", "Section"),
                  ("material_name", "Material"), ("combination", "Governing observed combination"),
                  ("object_station_m", "Object station (m)"), ("analysis_element", "Analysis element ID"),
                  ("element_station_m", "Element station (m)"), ("step_type", "Step"),
                  ("nd_kn", "Nd (kN)"), ("ts500_limit_kn", "TS 500 limit (kN)"),
                  ("ratio", "Nd / limit"), ("column_status", "Status"), ("reason", "Evidence gap")), columns)
        + ('<details><summary>Check results by combination</summary>'
           + _table((("element_id", "ETABS Unique ID"), ("combination", "Combination"), ("force_row_count", "Rows"),
                     ("object_station_m", "Object station (m)"), ("step_type", "Step"),
                     ("nd_kn", "Nd (kN)"), ("ratio", "Nd / limit"), ("status", "Status"),
                     ("reason", "Evidence gap")), combinations) + '</details>' if combinations else '')
        + f'<p>Calculation receipt SHA-256 {_val(receipt_sha)}</p></section>'
    )


def _column_pmm_html(result: Mapping[str, Any], receipt_sha: str, reinforcement: dict | None = None,
                     selection: Mapping[str, Any] | None = None) -> str:
    if result.get("scope") == "ALL_COLUMNS" or result.get("member_id") == "ALL":
        members = list(result.get("members") or ())
        native_exceed_members = [
            m for m in members
            if isinstance(m, Mapping) and int(m.get("observed_exceedance_count") or 0) > 0
        ]
        native_exceed_rows = sum(int(m.get("observed_exceedance_count") or 0) for m in native_exceed_members)
        native_ids = ", ".join(str(m.get("member_id")) for m in native_exceed_members) or "none"
        member_rows = [
            {
                "member_id": m.get("member_id"),
                "story": m.get("story"),
                "section": m.get("section"),
                "status": m.get("status"),
                "stations": f"{m.get('evaluated_station_count', 0)}/{m.get('expected_station_count', 0)}",
                "exceed": m.get("observed_exceedance_count", 0),
                "reason": m.get("reason"),
            }
            for m in members
        ]
        return (
            '<section class="percheck"><h2>4.4 · Column PMM (all columns population)</h2>'
            f'<p>{_val(result.get("evaluated_column_count"))}/{_val(result.get("expected_column_count"))} columns · '
            f'{_val(result["status"])} · {_val(result["evaluated_station_count"])}/{_val(result["expected_station_count"])} stations. '
            f'Native ETABS PMM station-row exceedances: {_val(native_exceed_rows)} '
            f'on {_val(len(native_exceed_members))} columns ({_val(native_ids)}). '
            'This native check is separate from the postprocessor magnified design PMM and connected-beam cascade.</p>'
            + _table(
                (("member_id", "Member ID"), ("story", "Story"), ("section", "Section"),
                 ("status", "Status"), ("stations", "Stations"), ("exceed", "Exceedances"), ("reason", "Note")),
                member_rows,
            )
            + f'<p>Calculation receipt SHA-256 {_val(receipt_sha)}</p></section>'
        )
    section = reinforcement or result["section_evidence"]
    minimum = (section or {}).get("tbdy_longitudinal_minimum")
    minimum_summary = ''
    if isinstance(minimum, Mapping):
        minimum_label = {
            "BELOW_MINIMUM": "Does not satisfy As ≥ 0.01 Ac",
            "MEETS_MINIMUM": "Satisfies As ≥ 0.01 Ac",
        }.get(minimum.get("status"), "Minimum reinforcement evidence unavailable")
        minimum_summary = (
            '<p>TBDY 2018 §7.3.2.1 requires As ≥ 0.01 Ac for column longitudinal reinforcement.</p>'
            + _table((("as_mm2", "Recorded As (mm²)"), ("ac_mm2", "Gross Ac (mm²)"),
                      ("rho_percent", "Recorded As / Ac (%)"), ("minimum_percent", "TBDY minimum (%)"),
                      ("minimum_area_mm2", "Required As (mm²)"), ("minimum_check", "TBDY requirement")), [{
                "as_mm2": section.get("longitudinal_steel_area_mm2"),
                "ac_mm2": section.get("gross_section_area_mm2"),
                "rho_percent": section.get("longitudinal_reinforcement_percent"),
                "minimum_percent": minimum.get("minimum_percent"),
                "minimum_area_mm2": minimum.get("minimum_area_mm2"),
                "minimum_check": minimum_label,
            }])
        )
    candidate_summary = ''
    if selection and selection.get("member_id") == result["member_id"] and selection.get("selected"):
        candidate = selection["selected"]
        required = selection.get("tbdy_minimum_longitudinal_area_mm2")
        if required is None and isinstance(minimum, Mapping):
            required = minimum.get("minimum_area_mm2")
        policy_floor = selection.get("minimum_longitudinal_area_mm2")
        candidate_summary = (
            '<h3>Engine-selected column reinforcement candidate</h3>'
            '<p>Approval pending. The PMM station results above use the recorded ETABS reinforcement basis.</p>'
            + _table((("label", "Proposed cage"), ("area_mm2", "Candidate As (mm²)"),
                      ("rho_percent", "Candidate As / Ac (%)"), ("required_as_mm2", "TBDY required As (mm²)")), [{
                **candidate, "required_as_mm2": required,
            }])
            + (f'<p>Selection policy floor As {_val(policy_floor)} mm².</p>'
               if policy_floor is not None and policy_floor != required else '')
        )
    return (
        '<section class="percheck"><h2>4.4 · Column PMM and minimum eccentricity</h2>'
        f'<p>ETABS Unique ID {_val(result["member_id"])} · {_val(result["story"])} · {_val(result["section"])} · '
        f'{_val(result["status"])} · {_val(result["evaluated_station_count"])}/{_val(result["expected_station_count"])} '
        'static combination stations.</p>'
        '<p>Signed ETABS station forces and the TS 500 minimum eccentricity floor define this section comparison. '
        'Analysis order, verification of selected reinforcement and engineering approval remain open.</p>'
        + (f'<p>{_val(result["reason"])}</p>' if result["reason"] else '')
        + _table((("name", "Combination"), ("expected_station_count", "Expected stations"),
                  ("evaluated_station_count", "Evaluated stations"), ("status", "Status"), ("reason", "Evidence gap")),
                 result["combinations"])
        + (_table((("combination", "Combination"), ("analysis_element_id", "Analysis element ID"),
                   ("object_station_m", "Object station (m)"), ("element_station_m", "Element station (m)"),
                   ("nd_kn", "Nd (kN)"), ("m2_knm", "M2 (kN·m)"), ("m3_knm", "M3 (kN·m)"),
                   ("m2_design_knm", "M2 with e_min (kN·m)"), ("m3_design_knm", "M3 with e_min (kN·m)"),
                   ("utilization", "Section utilization"), ("status", "Status"), ("reason", "Evidence gap")),
                  result["rows"]) if result["rows"] else '')
        + ('<h3>Column section and reinforcement</h3>'
           + _table((("reinforcement_role", "ETABS reinforcement basis"), ("t2_mm", "Local 2 extent (mm)"),
                     ("t3_mm", "Local 3 extent (mm)"), ("bar_count", "Longitudinal bars"),
                     ("longitudinal_bar_diameter_mm", "Bar diameter (mm)"),
                     ("cover_to_tie_mm", "Cover to tie (mm)"), ("tie_diameter_mm", "Tie diameter (mm)"),
                     ("tie_spacing_mm", "Tie spacing (mm)"), ("tie_bars_parallel_2", "Tie bars parallel to local 2"),
                     ("tie_bars_parallel_3", "Tie bars parallel to local 3")), [section])
           + minimum_summary
           + '<p>Crosstie placement, anchorage and maximum unsupported leg spacing require verified detailing.</p>'
           if section else '')
        + candidate_summary
        + f'<p>Calculation receipt SHA-256 {_val(receipt_sha)}</p></section>'
    )


def _verified_project_basis(
    report: Mapping[str, Any],
) -> tuple[Mapping[str, Any] | None, Mapping[str, Any], str]:
    pb = report.get("project_basis")
    if not (isinstance(pb, Mapping) and pb.get("basis_status") == "ENGINEER_VERIFIED_INPUT"):
        return None, {}, "—"
    pp = pb.get("project_parameters")
    pb_pp = pp if isinstance(pp, Mapping) else {}
    pb_sha_short = str(pb.get("result_sha256") or "")[:16] or "—"
    return pb, pb_pp, pb_sha_short


def _printable_top_banners(report: Mapping[str, Any]) -> tuple[str, str]:
    top_release_banner = (
        '<div class="top-release-banner">'
        '<strong>Formal compliance:</strong> NOT_PROVEN · '
        '<strong>Engineering release:</strong> NOT_READY'
        '</div>'
    )
    pb, pb_pp, pb_sha_short = _verified_project_basis(report)
    if pb is None:
        return top_release_banner, ""
    rx_v = pb_pp.get("R_X")
    ry_v = pb_pp.get("R_Y")
    r_disp = f"{rx_v}/{ry_v}" if rx_v is not None or ry_v is not None else "—"
    dx_v = pb_pp.get("D_X")
    dy_v = pb_pp.get("D_Y")
    d_disp = f"{dx_v}/{dy_v}" if dx_v is not None or dy_v is not None else "—"
    pb_parts = [
        f"<strong>Project Basis:</strong> {_val(pb.get('basis_status'))}",
        f"<strong>Verified by:</strong> {_val(pb.get('verified_by') or '—')}",
        f"<strong>DD:</strong> {_val(pb_pp.get('DD') or pb_pp.get('dd_level') or 'HOLD')}",
        f"<strong>SiteClass:</strong> {_val(pb_pp.get('site_class') or '—')}",
        f"<strong>R:</strong> {_val(r_disp)}",
        f"<strong>I/BKS:</strong> {_val(pb_pp.get('I') or '—')}/{_val(pb_pp.get('BKS') or '—')}",
        f"<strong>D:</strong> {_val(d_disp)}",
        f"<strong>n:</strong> {_val(pb_pp.get('n_live') if pb_pp.get('n_live') is not None else '—')}",
        f"<strong>λ:</strong> {_val(pb_pp.get('lambda_drift') if pb_pp.get('lambda_drift') is not None else '—')}",
        f"<strong>has_rigid_basement:</strong> {_val(pb_pp.get('has_rigid_basement') if pb_pp.get('has_rigid_basement') is not None else '—')}",
        f"<strong>bearing_limit_kpa:</strong> {_val(pb_pp.get('bearing_limit_kpa') if pb_pp.get('bearing_limit_kpa') is not None else '—')}",
        f"<strong>sha256:</strong> {_val(pb_sha_short)}",
    ]
    return top_release_banner, '<div class="project-basis-bar">' + " · ".join(pb_parts) + "</div>"


def _printable_seismic_review_and_rows(
    report: Mapping[str, Any],
    profile: Mapping[str, Any],
) -> tuple[list[str], list[dict[str, Any]]]:
    pb, pb_pp, pb_sha_short = _verified_project_basis(report)
    review = profile.get("review") or {}
    review_lines: list[str] = []
    if pb is not None:
        review_lines.append(
            f'<p>Strength-design input review · ENGINEER_VERIFIED_INPUT '
            f'(verified by {_val(pb.get("verified_by") or "—")} · sealed {_val(pb_sha_short)})</p>'
        )
        if review:
            review_lines.extend('<p>' + _val(issue) + '</p>' for issue in review.get("issues", ()))
    elif review:
        review_lines.append('<p>Strength-design input review · ' + _val(review["status"]) + '</p>')
        review_lines.extend('<p>' + _val(issue) + '</p>' for issue in review["issues"])
    param_rows = [dict(key=k, **v) for k, v in profile["fields"].items()]
    if pb is not None and pb_pp.get("n_live") is not None and "n" not in profile["fields"]:
        param_rows.append({
            "key": "n",
            "value": pb_pp.get("n_live"),
            "origin": "ENGINEER_VERIFIED_INPUT",
            "basis": f"TBDY Table 4.3 ({pb_pp.get('occupancy_class') or 'declared'})",
        })
    return review_lines, param_rows
