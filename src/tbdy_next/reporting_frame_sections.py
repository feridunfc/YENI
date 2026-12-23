"""HTML section renderers for frame, column, beam, transition, and demand-source reports.

Extracted verbatim from ``reporting.py``; pure read-only presentation with zero recalculation.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from html import escape
from math import fsum
from typing import Any, Mapping

from .reporting_html_primitives import _table, _val

__all__ = [
    "_column_candidate_schedule_html",
    "_column_gates_html",
    "_recorded_capacity_shear_html",
    "_recorded_joint_calculations_html",
    "_column_r10_html",
    "_beam_r10_html",
    "_transition_design_html",
    "_coupled_transition_html",
    "_column_slenderness_html",
    "_adopted_second_order_html",
    "_alpha_feedback_html",
    "_recorded_static_pmm_html",
    "_column_r14_r15_html",
    "_analysis_setup_html",
    "build_column_127_gate_html",
    "_native_demand_sources_html",
    "_mixed_components_html",
]


def _column_candidate_schedule_html(schedule: Mapping[str, Any]) -> str:
    return (
        '<section class="percheck" id="column-candidate-schedule"><h2>Selected column reinforcement candidates</h2>'
        f'<p>{_val(schedule["bound_column_count"])}/{_val(schedule["expected_column_count"])} columns bound in the same run. '
        'Algorithm-selected candidates; approval pending. As ≥ 0.01 Ac: TBDY 2018 §7.3.2.1. '
        'Ties and crossties: TBDY 2018 §7.3.4.1–7.3.4.2. '
        'The selected-cage results below are distinct from the recorded ETABS template PMM results. '
        'Magnified PMM uses the recorded reference assumptions; spectral corners are independent bounds, not simultaneous force vectors.</p>'
        + _table((("member_id", "ETABS Unique ID"), ("story", "Story"), ("section", "Section"),
                  ("label", "Selected candidate"), ("bar_count", "Bars"), ("diameter_mm", "Bar Ø (mm)"),
                  ("area_mm2", "Selected As (mm²)"), ("rho_percent", "As / Ac (%)"),
                  ("minimum_area_mm2", "Minimum As (mm²)"), ("cover_to_tie_mm", "Cover to tie (mm)"),
                  ("minimum_clear_spacing_mm", "Clear bar spacing (mm)"),
                  ("tie_diameter_mm", "Tie Ø (mm)"), ("confinement_spacing_mm", "Confinement pitch (mm)"),
                  ("midspan_spacing_mm", "Midspan pitch (mm)"),
                  ("legs_v2", "Legs V2"), ("legs_v3", "Legs V3"),
                  ("crossties_parallel_v2", "Crossties V2"), ("crossties_parallel_v3", "Crossties V3"),
                  ("crosstie_max_spacing_a_mm", "Tied-bar spacing a (mm)"),
                  ("all_tbdy_checks_met", "Recorded transverse criteria met"),
                  ("pmm_max_utilization", "Selected static PMM utilization"),
                  ("magnified_pmm_utilization", "Magnified reference PMM utilization"),
                  ("spectral_bound_utilization", "Spectral bound utilization"),
                  ("binding_status", "Same-run cage binding"), ("selection_status", "Selection status")), schedule["rows"])
        + '<p>Hooks, anchorage, splice locations and physical confinement lengths remain subject to detailing verification.</p></section>'
    )


def _column_gates_html(gates: Mapping[str, Any]) -> str:
    axial, reinforcement = gates["axial_gates"], gates.get("reinforcement_gate")
    summary = [{
        "chk005": axial["chk005_exceedance_count"], "chk004": axial["chk004_proven_exceedance_count"],
        "unassigned": axial["chk004_exceeds_reference_but_role_unassigned_count"],
        "basis": axial["seismic_applicability_basis"], "pairs": axial["evaluated_pair_count"],
        "status": gates["status"], "formal": gates["formal_compliance"]}]
    return (
        '<section class="percheck"><h2>Recorded ETABS reinforcement gates · CHK-004 / CHK-005 / CHK-117</h2>'
        '<p>These gates retain the original ETABS reinforcement basis. Engine-selected candidates are listed separately above.</p>'
        '<p>Same axial and PMM results as above, evaluated against TS 500 Eq. (7.7), TBDY 7.3.1.2 and TBDY 7.3.2.1. '
        'A locally proven FAIL is never folded into NOT_PROVEN; no PASS or READY is issued.</p>'
        + _table((("pairs", "Evaluated pairs"), ("chk005", "CHK-005 exceedances"),
                  ("chk004", "CHK-004 proven exceedances"), ("unassigned", "CHK-004 reference exceedances, role unassigned"),
                  ("basis", "Seismic role basis"), ("status", "Gate status"), ("formal", "Formal compliance")), summary)
        + (_table((("role", "Reinforcement role"), ("rho", "ρ = Ast/Ac"), ("rho_min", "ρ min"),
                   ("would_fail_if_selected", "Would fail if selected"), ("status", "Gate status")), [reinforcement])
           if reinforcement else '')
        + _table((("code", "Open gate"), ("status", "Status")), gates["open_gates"])
        + _table((("code", "Local finding"), ("status", "Status"), ("count", "Count")), gates["local_findings"])
        + '</section>')


def _recorded_capacity_shear_html(uid, member: Mapping[str, Any]) -> str:
    shear = member.get("column_transverse_and_shear") or {}
    parts = []
    dependency = shear.get("capacity_shear_dependency") or {}
    if dependency:
        parts.append(f'<p>Column {_val(uid)} · capacity shear · {_val(dependency.get("status"))} · '
                     f'{_val(", ".join(dependency.get("reason_codes") or ()))}</p>')
    for key, label in (("capacity_shear_ve", "model reinforcement"),
                       ("engineer_capacity_shear_ve", "reinforcement selection")):
        result = shear.get(key) or {}
        spectral = result.get("assigned_spectral")
        if spectral:
            parts.append(f'<h4>Column {_val(uid)} · assigned seismic capacity shear</h4>')
            parts.append(f'<p>{_val(spectral["status"])} · offset-based clear length '
                         f'{_val(spectral["clear_length_m"])} m · {_val(", ".join(spectral["reasons"]))}</p>')
            spectral_rows = []
            for axis in spectral["axes"].values():
                for item in axis["cases"]:
                    ends = item.get("end_moments", {})
                    cap = item.get("cap_control", {})
                    spectral_rows.append({**item, "mp_i": ends.get("I", {}).get("mp_upper_knm"),
                                          "mp_j": ends.get("J", {}).get("mp_upper_knm"),
                                          "cap_case": cap.get("combination"), "cap_kn": cap.get("abs_max_kn"),
                                          "bounded_control": cap.get("bounded_ve_kn"),
                                          "cap_nd": cap.get("minimum_nd_kn"), "cap_zero_u": cap.get("zero_concrete_utilization")})
            parts.append(_table((("axis","Local shear"), ("combination","Assigned combination"),
                ("mp_i","I-end Mp upper (kN·m)"), ("mp_j","J-end Mp upper (kN·m)"), ("vd_floor_kn","Analysis floor (kN)"),
                ("ve_upper_kn","Unreduced design check (kN)"), ("cap_case","Model capacity combination"),
                ("cap_kn","Model control (kN)"), ("bounded_control","D-bounded scenario (kN)"),
                ("cap_nd","Control minimum Nd (kN)"), ("cap_zero_u","Control Ve/Vsw"),
                ("minimum_nd_kn","Minimum compression (kN)"), ("concrete_basis","Concrete basis"),
                ("vr_used_kn","Vr used (kN)"), ("tbdy_eq7_7_limit_kn","Eq. (7.7) limit (kN)"),
                ("resistance_utilization","Ve/Vr"), ("status","Case status"), ("reason","Unresolved input")), spectral_rows))
        rows = []
        for axis, values in (result.get("axes") or {}).items():
            for case in values.get("cases") or ():
                cut = case.get("vd_governing_cut") or {}
                rows.append({**case, "axis": axis, "element": cut.get("analysis_element_id"),
                             "object_station_m": cut.get("object_station_m"), "element_station_m": cut.get("element_station_m"),
                             "signed_shear_kn": cut.get("signed_shear_kn"), "step_type": cut.get("step_type"),
                             "step_number": cut.get("step_number"),
                             "reasons": ", ".join(case.get("reason_codes") or ()) or None})
        if rows:
            parts.append(f'<h4>Column {_val(uid)} · capacity shear · {label}</h4>')
            parts.append(_table((
                ("axis", "Local axis"), ("combination", "Combination"), ("ve_unreduced_kn", "Unreduced capacity term (kN)"),
                ("vd_floor_kn", "Analysis shear floor Vd (kN)"), ("ve_scwb_scenario_kn", "Final Ve (kN)"),
                ("status", "Case status"), ("reasons", "Open reasons")), rows))
            if any("vd_floor_kn" in row for row in rows):
                cols = (("axis", "Local axis"), ("combination", "Combination"), ("element", "Governing analysis element"),
                        ("object_station_m", "ObjSta (m)"), ("element_station_m", "ElmSta (m)"),
                        ("step_type", "Step type"), ("step_number", "Step number"), ("signed_shear_kn", "Signed shear (kN)"),
                        ("vd_expected_cut_count", "Expected cuts"), ("vd_observed_cut_count", "Observed cuts"))
                if any(row.get("alpha_demand_revision_sha256") for row in rows):
                    cols += (("alpha_demand_revision_sha256", "Alpha demand revision"),)
                parts.append(_table(cols, rows))
        elif result.get("execution_status") == "NOT_RUN":
            parts.append(f'<p>Column {_val(uid)} · capacity shear · {label} · '
                         f'{_val(result["status"])}</p>')
    return "".join(parts)


def _recorded_joint_calculations_html(r10: Mapping[str, Any]) -> str:
    """Display recorded member/end/axis results, including all-column captures."""
    members = r10.get("per_member")
    member_rows = (list(members.items()) if isinstance(members, Mapping) and members
                   else [(r10.get("member_id"), r10)])
    parts = ['<h3>Recorded joint calculation details</h3>'
             '<p>Values below belong to the saved calculation. A dash means the field was not recorded; '
             'missing legacy results and physical-axis mappings are not reconstructed by the report.</p>']
    for uid, member in member_rows:
        if not isinstance(member, Mapping):
            continue
        parts.append(_recorded_capacity_shear_html(uid, member))
        ends = member.get("member_joint_ends") or ()
        selection = (member.get("engineer_column_selection") or {}).get("selected") or {}
        if not ends:
            parts.append(f'<p>Column {_val(uid)}: joint calculation details were not recorded.</p>')
        for end in ends:
            parts.append(
                '<article class="calculation-trace">'
                f'<h4>Column {_val(end.get("member_id", uid))} · joint {_val(end.get("point_id"))} '
                f'· end {_val(end.get("end"))}</h4>'
                f'<p>Story {_val(end.get("story"))} · Section {_val(end.get("section_name"))} '
                f'· Selected candidate {_val(selection.get("label"))} '
                f'· AxisAngle {_val(member.get("local_axis_angle_deg"))} deg '
                f'· Enclosure {_val(end.get("enclosure_scenario"))} '
                f'· Status {_val(end.get("status"))} · Reason {_val(end.get("reason"))}</p>')
            axes = end.get("axes") or ()
            if not axes:
                parts.append('<p>Joint axis calculations were not recorded.</p></article>')
                continue
            geometry, identities, shears, ties, face_terms, shear_cases = [], [], [], [], [], []
            for axis in axes:
                key = axis.get("axis")
                calculation = axis.get("calculation") or {}
                shear = axis.get("joint_shear_ve") or {}
                tie = axis.get("joint_transverse_7_5_2_3") or {}
                geometry.append({**calculation, "axis": key, "axis_status": axis.get("status")})
                identities.append({
                    "axis": key,
                    "target_axis": tie.get("target_axis", shear.get("target_axis")),
                    "global_direction": tie.get("global_direction", shear.get("global_direction")),
                    "lower_column_id": tie.get("lower_column_id"), "lower_axis": tie.get("lower_axis"),
                    "axis_mapping_status": tie.get("axis_mapping_status"),
                })
                shears.append({**shear, "axis": key,
                               "status": shear.get("status", "NOT_RECORDED")})
                ties.append({**tie, "axis": key,
                             "record_status": tie.get("status", "RECORDED" if tie else "NOT_RECORDED")})
                for face, term in (shear.get("faces") or {}).items():
                    face_terms.append({**term, "axis": key, "face": face})
                for case in shear.get("column_shear_cases") or ():
                    shear_cases.append({**case, "axis": key})
            parts.append(_table((
                ("axis", "Target local axis"), ("target_axis", "Recorded target axis"),
                ("global_direction", "Global direction [X, Y, Z]"),
                ("lower_column_id", "Lower column"), ("lower_axis", "Lower local axis"),
                ("axis_mapping_status", "Physical-axis mapping")), identities))
            parts.append(_table((
                ("axis", "Axis"), ("b_mm", "b (mm)"), ("h_mm", "h (mm)"), ("bj_mm", "bj (mm)"),
                ("fck_mpa", "fck (MPa)"), ("centered_sections_assumed", "Centered sections assumed"),
                ("physical_geometry_proven", "Physical geometry proven"),
                ("axis_status", "Geometry status")), geometry))
            parts.append('<h5>Joint shear · TBDY 7.5.2.1–7.5.2.2</h5>' + _table((
                ("axis", "Axis"), ("sway_a_tension_kn", "Sway A beam tension (kN)"),
                ("sway_b_tension_kn", "Sway B beam tension (kN)"),
                ("v_kol_used_kn", "Column shear deduction (kN)"),
                ("sway_a_ve_kn", "Sway A Ve (kN)"), ("sway_b_ve_kn", "Sway B Ve (kN)")), shears))
            parts.append(_table((
                ("axis", "Axis"), ("v_kol_basis", "Deduction basis"),
                ("v_kol_applicability", "Deduction applicability and unresolved conditions")), shears))
            parts.append(_table((
                ("axis", "Axis"), ("governing_ve_kn", "Governing joint Ve (kN)"),
                ("geometric_limit_kn", "Joint limit (kN)"), ("utilization", "Utilization"),
                ("within_geometric_limit", "Within recorded limit"), ("status", "Shear status"),
                ("reason", "Reason"), ("formal_compliance", "Formal compliance")), shears))
            parts.append(_table((
                ("axis", "Axis"), ("upper_column_ids", "Upper columns"),
                ("lower_column_ids", "Lower columns"),
                ("expected_seismic_combinations", "Expected seismic combinations"),
                ("missing_column_shear_combinations", "Unresolved combinations"),
                ("column_shear_scope_complete", "Deduction scope complete"),
                ("column_topology_issues", "Topology issues")), shears))
            if face_terms:
                parts.append(_table((
                    ("axis", "Axis"), ("face", "Column face"), ("frame_id", "Beam"),
                    ("native_end", "Beam end"), ("present", "Beam present"),
                    ("fyk_mpa", "fyk (MPa)")), face_terms))
                parts.append(_table((
                    ("axis", "Axis"), ("face", "Column face"),
                    ("as_top_mm2", "Selected top As (mm²)"), ("as_bot_mm2", "Selected bottom As (mm²)"),
                    ("t_top_kn", "Top tension (kN)"), ("t_bot_kn", "Bottom tension (kN)")), face_terms))
            if shear_cases:
                parts.append(_table((
                    ("axis", "Axis"), ("combination", "Combination"),
                    ("upper_shear_kn", "Upper shear (kN)"), ("lower_shear_kn", "Lower shear (kN)"),
                    ("deduction_kn", "Deduction (kN)"), ("status", "Case status"),
                    ("missing_column_ids", "Columns without a bound cut")), shear_cases))
            parts.append('<h5>Joint transverse reinforcement · TBDY 7.5.2.3</h5>' + _table((
                ("axis", "Axis"), ("lower_required_ash_mm2", "Lower required Ash (mm²)"),
                ("lower_spacing_mm", "Lower pitch (mm)"),
                ("fraction_of_lower_required_density", "Required fraction of lower Ash/s"),
                ("required_ash_per_s_mm2_per_mm", "Required joint Ash/s (mm²/mm)"),
                ("axial_branch", "Axial branch"), ("record_status", "Record status"),
                ("reason", "Reason")), ties))
            parts.append(_table((
                ("axis", "Axis"), ("required_ash_at_joint_spacing_mm2", "Required joint Ash (mm²)"),
                ("proposed_ash_mm2", "Selected joint Ash (mm²)"),
                ("required_to_proposed_ratio", "Required / selected Ash"),
                ("all_references_met", "All recorded references met")), ties))
            parts.append(_table((
                ("axis", "Axis"), ("tie_diameter_mm", "Tie Ø (mm)"),
                ("joint_spacing_mm", "Selected pitch (mm)"), ("spacing_limit_mm", "Code pitch cap (mm)"),
                ("max_whole_spacing_for_selected_tie_mm", "Maximum whole-mm pitch for selected tie (mm)"),
                ("spacing_reference_met", "Spacing reference met"),
                ("diameter_reference_met", "Diameter reference met")), ties))
            parts.append('</article>')
    return ''.join(parts)


def _column_r10_html(r10: Mapping[str, Any]) -> str:
    enclosure = ", ".join(f"{k}:{v}" for k, v in (r10.get("enclosure_counts") or {}).items()) or None
    summary = [{
        "member_id": r10.get("member_id"),
        "angle": r10.get("local_axis_angle_deg"),
        "joint_ends": r10.get("joint_end_count"),
        "enclosure": enclosure,
        "narrow": r10.get("narrow_beam_joint_count"),
        "scwb_joints": len(r10.get("scwb_joints") or ()),
        "formal": r10.get("formal_compliance"),
    }]
    end_rows = []
    for end in r10.get("member_joint_ends") or ():
        v_lims = ", ".join(
            f"{a['axis']}:{a['calculation']['geometric_limit_kn']:.2f} kN"
            for a in end.get("axes") or ()
            if isinstance(a.get("calculation"), Mapping) and a["calculation"].get("geometric_limit_kn") is not None
        ) or None
        end_rows.append({
            "end": end.get("end"), "point_id": end.get("point_id"),
            "enclosure_scenario": end.get("enclosure_scenario"),
            "missing_faces": ", ".join(end.get("missing_faces") or ()) or None,
            "narrow_faces": ", ".join(end.get("narrow_faces") or ()) or None,
            "limits": v_lims, "status": end.get("status"),
        })
    has_eng_scwb = any(isinstance(j.get("engineer_selected_scwb"), Mapping) for j in r10.get("scwb_joints") or ())
    scwb_rows = []
    axial_ends = {}
    interval_checks = {}
    for j in r10.get("scwb_joints") or ():
        eng_s = j.get("engineer_selected_scwb") if isinstance(j.get("engineer_selected_scwb"), Mapping) else {}
        exception = j.get("low_axial_exception") or {}
        checked = j.get("seismic_axial_interval_check")
        if checked:
            identity = (j["joint_id"], j["direction"])
            interval_checks[identity] = {**checked, "joint": identity[0], "direction": identity[1],
                                         "reasons": ", ".join(checked.get("reasons") or ()) or None}
        for end in exception.get("column_ends", ()):
            axial_ends[j.get("joint_id"), end["member_id"]] = {
                "joint": j.get("joint_id"), "member": end["member_id"], "side": end["physical_side"],
                "end": end["end"], "station": end["configured_cut"][1], "seismic_case": end["governing_seismic_combination"],
                "seismic": end["max_seismic_nd_kn"],
                "case": end["governing_combination"], "nd": end["max_nd_kn"], "limit": end["limit_kn"],
                "decision": exception.get("status"),
            }
        scwb_rows.append({
            "joint_id": j.get("joint_id"), "target_end": j.get("target_end"), "direction": j.get("direction"),
            "column_ids": ", ".join(j.get("column_ids") or ()),
            "beam_ids": ", ".join(j.get("beam_ids") or ()) or None,
            "sampled_min_mrc": j.get("sampled_minimum_column_sum_knm"),
            "sampled_min_mrb": j.get("sampled_minimum_beam_sum_knm"),
            "min_scwb_ratio": j.get("sampled_minimum_normalized_ratio"),
            "eng_min_mrb": eng_s.get("sampled_minimum_beam_sum_knm"),
            "eng_scwb_ratio": eng_s.get("sampled_minimum_normalized_ratio"),
            "low_axial": exception.get("status"),
            "status": j.get("status"),
        })
    eng_col = r10.get("engineer_column_selection")
    eng_col_rows = []
    if isinstance(eng_col, Mapping):
        sel = eng_col.get("selected") or {}
        cands = eng_col.get("candidates_by_diameter") or {}
        for d_key, cand in cands.items():
            if not isinstance(cand, Mapping):
                continue
            tr = cand.get("selected_transverse") or {}
            eng_col_rows.append({
                "role": "SELECTED" if sel.get("diameter_mm") == cand.get("diameter_mm") and cand.get("eligible") else "CANDIDATE",
                "diam": f"Φ{d_key}",
                "cage": cand.get("label") or cand.get("pmm_error"),
                "rho": round(cand["rho_percent"], 2) if cand.get("rho_percent") is not None else None,
                "pmm": f"OK ({cand['pmm_max_utilization']:.3f})" if cand.get("pmm_satisfied") and cand.get("pmm_max_utilization") is not None else (
                    f"FAIL ({cand['pmm_max_utilization']:.3f})" if cand.get("pmm_max_utilization") is not None else cand.get("pmm_error")
                ),
                "stirrups": (f"{tr.get('confinement_label')} / {tr.get('midspan_label')}" if tr else None),
                "legs": (f"{tr.get('legs_v2')}/{tr.get('legs_v3')}" if tr else None),
                "alerts": ", ".join(tr.get("alerts") or ()) or ("OK" if cand.get("eligible") else "BLOCKED"),
            })
    trans = r10.get("column_transverse_and_shear")
    trans_rows = []
    if isinstance(trans, Mapping):
        conf = trans.get("confinement") or {}
        for axis in ("V2", "V3"):
            item = conf.get(axis)
            if isinstance(item, Mapping):
                trans_rows.append({
                    "axis": axis, "asw_mm2": item.get("asw_mm2"),
                    "provided_ash_mm2": item.get("ash_mm2"),
                    "req_ratio": item.get("eq71_a_mm2"),
                    "req_floor": item.get("eq71_b_mm2"),
                    "s_bound": item.get("high_axial_spacing_bound_mm"),
                    "max_util": trans.get("max_v2_ts500_utilization") if axis == "V2" else trans.get("max_v3_ts500_utilization"),
                    "status": trans.get("status"),
                })
    scwb_cols: tuple[tuple[str, str], ...] = (
        ("joint_id", "Joint"), ("target_end", "End"), ("direction", "Dir"),
        ("column_ids", "Columns"), ("beam_ids", "Beams"),
        ("sampled_min_mrc", "Min sum Mrc (kN·m)"), ("sampled_min_mrb", "Min sum Mrb (kN·m)"),
        ("min_scwb_ratio", "Min SCWB ratio"),
    )
    if has_eng_scwb:
        scwb_cols = scwb_cols + (
            ("eng_min_mrb", "Eng. min sum Mrb (kN·m)"),
            ("eng_scwb_ratio", "Eng. SCWB ratio"),
        )
    if any(row["low_axial"] for row in scwb_rows):
        scwb_cols += (("low_axial", "7.3.5.3(a) low-axial exception"),)
    scwb_cols = scwb_cols + (("status", "SCWB status"),)
    lengths = r10.get("physical_clear_lengths") or {}
    length_rows = []
    for row in (lengths.get("per_member") or {}).values():
        faces = row.get("faces") or {}
        i_face, j_face = faces.get("I") or {}, faces.get("J") or {}
        mesh = row.get("wall_mesh") or {}
        joints = mesh.get("joint_ids") or {}
        walls = mesh.get("walls") or i_face.get("walls_below") or []
        length_rows.append({**row, "i_point": i_face.get("joint_id") or joints.get("I"),
                            "j_point": j_face.get("joint_id") or joints.get("J"),
                            "i_top": i_face.get("top_z_m"), "j_soffit": j_face.get("soffit_z_m"),
                            "wall_ids": ", ".join(wall["wall_id"] for wall in walls),
                            "wall_segments": (f'{mesh["segments_with_common_shell_edge"]}/{mesh["element_count"]}'
                                              if mesh else None)})
    return (
        '<section class="percheck"><h2>Column R10 · Joints, SCWB and shear/confinement</h2>'
        '<p>Recorded joint, SCWB and transverse results from the saved pipeline run. '
        'Selected reinforcement and capacity references are shown where recorded; '
        'formal compliance stays NOT_PROVEN.</p>'
        + _table((("member_id", "Target column"), ("angle", "AxisAngle (deg)"), ("joint_ends", "Column ends checked"),
                  ("enclosure", "Enclosure counts"), ("narrow", "Narrow-beam ends"),
                  ("scwb_joints", "SCWB joint checks"), ("formal", "Formal compliance")), summary)
        + ('<h3>ETABS model support faces and column clear length</h3>' +
           _table((("member_id", "Column"), ("i_point", "Joint I"), ("i_top", "Lower support top Z (m)"),
                   ("j_point", "Joint J"), ("j_soffit", "Upper support soffit Z (m)"),
                   ("physical_length_m", "Physical clear length (m)"), ("offset_length_m", "Native cut span (m)"),
                   ("wall_ids", "Wall objects"), ("wall_segments", "Segments sharing shell edges"),
                   ("status", "Geometry status"), ("reason", "Open reason")), length_rows)
           if length_rows else '')
        + (f'<p>Support face source: {_val(lengths["source_error"])}</p>' if lengths.get("source_error") else '')
        + (_table((("end", "End"), ("point_id", "Point"), ("enclosure_scenario", "Enclosure"),
                   ("missing_faces", "Missing faces"), ("narrow_faces", "Narrow faces"),
                   ("limits", "Centered 7.5 limits"), ("status", "Status")), end_rows) if end_rows else '')
        + (_table(scwb_cols, scwb_rows) if scwb_rows else '')
        + ('<h3>Axial force at the connected column ends · TBDY 7.3.5.3(a)</h3>' +
           _table((("joint", "Joint"), ("member", "Column"), ("side", "Side"), ("end", "End"),
                   ("station", "Object station (m)"), ("seismic_case", "Governing seismic combination"),
                   ("seismic", "Max seismic Nd (kN)"), ("case", "Governing over all assignments"), ("nd", "Max assigned Nd (kN)"),
                   ("limit", "0.10 Ac fck (kN)"), ("decision", "Joint decision")), list(axial_ends.values()))
           if axial_ends else '')
        + ('<h3>Strong-column check over assigned seismic axial-force intervals · TBDY 7.3.5.2</h3>'
           '<p>Selected column cages and selected beam end capacities at N = 0. Both sway signs use the full '
           'axial-force interval at each connected column end. A ratio lower bound above 1 satisfies this reference.</p>'
           + _table((("joint", "Joint"), ("direction", "Direction"), ("governing_combination", "Governing combination"),
                     ("governing_sway", "Sway sign"), ("column_sum_lower_knm", "Lower ΣMr column (kN·m)"),
                     ("required_sum_upper_knm", "Upper 1.2 ΣMr beam (kN·m)"), ("minimum_ratio_lower", "Ratio lower bound"),
                     ("evaluated_checks", "Evaluated"), ("expected_checks", "Expected"), ("status", "Result"),
                     ("reasons", "Open reasons")), list(interval_checks.values())) if interval_checks else '')
        + (_table((("role", "Choice"), ("diam", "Φ (mm)"), ("cage", "Bar grid"), ("rho", "Rho (%)"),
                   ("pmm", "PMM (max util)"), ("stirrups", "Stirrups (conf/span)"),
                   ("legs", "Legs V2/V3"), ("alerts", "TBDY/TS500 checks")), eng_col_rows)
           if eng_col_rows else '')
        + (_table((("axis", "Axis"), ("asw_mm2", "Asw (mm²)"), ("provided_ash_mm2", "Provided Ash (mm²)"),
                   ("req_ratio", "7.3.4.1(a) Ash (mm²)"), ("req_floor", "7.3.4.1(b) Ash (mm²)"),
                   ("s_bound", "Max s bound (mm)"), ("max_util", "Max TS500 Vd/Vr"), ("status", "Status")), trans_rows) if trans_rows else '')
        + _recorded_joint_calculations_html(r10)
        + '<h3>Recorded stage open-basis codes</h3><ul>'
        + ''.join(f'<li>{_val(item)}</li>' for item in r10.get("open_basis") or ()) + '</ul>'
        + '</section>'
    )


def _beam_r10_html(beam_r10: Mapping[str, Any]) -> str:
    rows = []
    eng_rows = []
    for beam in beam_r10.get("beams") or ():
        st = beam.get("engineer_stirrups") or {}
        st_conf = (st.get("confinement") or {}).get("label")
        st_span = (st.get("span") or {}).get("label")
        st_label = f"{st_conf} / {st_span}" if st_conf and st_span else None
        st_alerts = ", ".join(st.get("alerts") or ()) or None
        eng_ve_eq = (beam.get("engineer_shear_ve") or {}).get("earthquake_capacity_shear_term_kn")
        for end_key in ("I", "J"):
            end = (beam.get("ends") or {}).get(end_key)
            if not isinstance(end, Mapping):
                continue
            cand = (end.get("candidates") or {}).get(str(end.get("default_diameter_mm", 20))) or {}
            cap = cand.get("capacity") or {}
            rows.append({
                "beam_id": beam.get("member_id"),
                "label": beam.get("label"),
                "section": beam.get("section_name"),
                "end": end_key,
                "top_label": cand.get("top_label"),
                "bottom_label": cand.get("bottom_label"),
                "layout": cand.get("layout_mode"),
                "pos_m3": cap.get("positive_m3_knm"),
                "neg_m3": cap.get("negative_m3_knm"),
                "ve_eq_kn": (beam.get("shear_ve") or {}).get("earthquake_capacity_shear_term_kn"),
                "status": end.get("status"),
            })
            eng = end.get("engineer_selection")
            if isinstance(eng, Mapping):
                e_cap = eng.get("capacity") or {}
                t_req = eng.get("effective_target_top_mm2")
                b_req = eng.get("effective_target_bottom_mm2")
                eng_rows.append({
                    "beam_id": beam.get("member_id"),
                    "label": beam.get("label"),
                    "station": end_key,
                    "top": eng.get("top_label"),
                    "top_area": (f"{eng['area_top_mm2']:.0f} / {t_req:.0f}" if eng.get("area_top_mm2") is not None and t_req is not None else None),
                    "bottom": eng.get("bottom_label"),
                    "bot_area": (f"{eng['area_bottom_mm2']:.0f} / {b_req:.0f}" if eng.get("area_bottom_mm2") is not None and b_req is not None else None),
                    "stirrups": st_label,
                    "mr": (f"{e_cap['positive_m3_knm']:.1f} / {e_cap['negative_m3_knm']:.1f}" if e_cap.get("positive_m3_knm") is not None and e_cap.get("negative_m3_knm") is not None else None),
                    "ve_eq_kn": eng_ve_eq,
                    "alerts": st_alerts or eng.get("selection_status"),
                })
        eng_mid = beam.get("engineer_midspan")
        if isinstance(eng_mid, Mapping):
            m_cap = eng_mid.get("capacity") or {}
            t_req = eng_mid.get("effective_target_top_mm2")
            b_req = eng_mid.get("effective_target_bottom_mm2")
            eng_rows.append({
                "beam_id": beam.get("member_id"),
                "label": beam.get("label"),
                "station": "MID",
                "top": eng_mid.get("top_label"),
                "top_area": (f"{eng_mid['area_top_mm2']:.0f} / {t_req:.0f}" if eng_mid.get("area_top_mm2") is not None and t_req is not None else None),
                "bottom": eng_mid.get("bottom_label"),
                "bot_area": (f"{eng_mid['area_bottom_mm2']:.0f} / {b_req:.0f}" if eng_mid.get("area_bottom_mm2") is not None and b_req is not None else None),
                "stirrups": st_label,
                "mr": (f"{m_cap['positive_m3_knm']:.1f} / {m_cap['negative_m3_knm']:.1f}" if m_cap.get("positive_m3_knm") is not None and m_cap.get("negative_m3_knm") is not None else None),
                "ve_eq_kn": eng_ve_eq,
                "alerts": st_alerts or eng_mid.get("selection_status"),
            })
    return (
        '<section class="percheck"><h2>Beam R10 · Required areas, CHK-132 cages and N=0 signed M3</h2>'
        f'<p>Status: {_val(beam_r10.get("status"))} · Beams evaluated: {_val(beam_r10.get("calculated_beam_count"))}/{_val(beam_r10.get("beam_count"))} '
        '· Candidate scenarios only; formal compliance remains NOT_PROVEN.</p>'
        + (_table((("beam_id", "Beam"), ("label", "Label"), ("station", "Zone"),
                   ("top", "Top (cont + ilave)"), ("top_area", "Top As prov/req (mm²)"),
                   ("bottom", "Bottom (cont + ilave)"), ("bot_area", "Bot As prov/req (mm²)"),
                   ("stirrups", "Stirrups (conf/span)"), ("mr", "+Mr / -Mr (kN·m)"),
                   ("ve_eq_kn", "Eng Eq Ve (kN)"), ("alerts", "Alerts / Status")), eng_rows)
           if eng_rows else '')
        + (_table((("beam_id", "Beam"), ("label", "Label"), ("section", "Section"), ("end", "End"),
                   ("top_label", "Top Φ20"), ("bottom_label", "Bottom Φ20"), ("layout", "CHK-132 layout"),
                   ("pos_m3", "+Mr (kN·m)"), ("neg_m3", "-Mr (kN·m)"), ("ve_eq_kn", "Eq Ve term (kN)"),
                   ("status", "Status")), rows) if rows else '<p>No bound beam design ends in capture.</p>')
        + '</section>'
    )


def _transition_design_html(trace: Mapping[str, Any]) -> str:
    case_rows = [{"case":case,"count":len(names),"assigned":", ".join(names)} for case,names in trace["case_roles"].items()]
    pairs = [{"from":r["from_combination"],"to":r["to_combination"],"cases":r["isolated_cases"],
              "matched":r["matched"],"expected":r["expected"]} for r in trace["signed_design_increments"]]
    directions = []
    for row in trace["scale"]:
        for idx,level in enumerate(("A","D")):
            current=row.get(level,{})
            directions.append({"axis":row["axis"],"mesh":level,"equivalent":row["equivalent_case"],"rs":row["spectrum_case"],
                               "vte":row["model_reference_shear_kn"][idx],"sf":row["scale_m_s2"],
                               "vrs":current.get("as_applied_spectrum_kn"),"status":row["qualification"]})
    soil_curves, edge = [], []
    for model in trace["models"]:
        for case,group in model["soffit"].items():
            for pos in group["stations"]:
                soil_curves.append({"pitch":model["pitch_m"],"case":case,**pos})
        live=model["native_interface"]
        if live:
            for case,owners in live["edge_cases"].items():
                for owner,action in owners.items():
                    edge.append({"pitch":model["pitch_m"],"case":case,"owner":owner,**action["global_at_origin"]})
    shared=(("pitch","Vertical pitch (m)"),("case","Case"))
    html=('<section class="percheck"><h2>Assigned C104 design demands and W22/W23 transfer</h2><p>'
          + _val(trace["within_budget"]) + ' of ' + _val(trace["expected"])
          + ' native component comparisons meet the fixed mesh budget. ' + _val(trace["decision"]) + '.</p>'
          + _table((("case","Case"),("count","Assigned combinations"),("assigned","Combination names")),case_rows)
          + '<h3>Directional modal scaling</h3><p>The ETABS case scale is in m/s². The native design rows carry that scale once.</p>'
          + _table((("mesh","Mesh"),("axis","Direction"),("equivalent","Reference case"),("vte","Global reference (kN)"),
                    ("rs","Spectrum case"),("sf","Case scale (m/s²)"),("vrs","As-applied shear (kN)"),("status","Project scale status")),directions)
          + '<h3>Signed increments isolated in assigned combinations</h3>'
          + _table((("from","From"),("to","To"),("cases","Signed case factors"),("matched","Both meshes matched"),("expected","Expected")),pairs)
          + '<h3>C104 frame at four common faces</h3><p>Frame P, V2 and V3 are in kN. T, M2 and M3 are in kN·m. Each spectral extremum retains its native step.</p>'
          + _table((("face","Face"),("case","Assigned combination"),("step","Step"),("component","Component"),("a","Mesh A"),
                    ("d","Mesh D"),("difference","D − A"),("limit","Budget"),("within_budget","Within budget")),trace["assigned_comparison"])
          + '<h3>W22 lower edge at the transition</h3>'
          + _table((*shared,("x_m","Global x (m)"),("cumulative_fz_kn","Cumulative Fz (kN)"),
                    ("cumulative_x_fz_knm","Cumulative (x − xO) Fz (kN·m)")),soil_curves))
    if edge:
        html += ('<h3>Measured point actions along the W22/W23 vertical edge</h3>'
                 + _table((*shared,("owner","Area object"),("FX","Fx (kN)"),("FY","Fy (kN)"),("FZ","Fz (kN)"),
                           ("MX","Mx (kN·m)"),("MY","My (kN·m)"),("MZ","Mz (kN·m)")),edge))
    scales=[]
    checks=[]
    for row in trace["scale"]:
        for name in ("A","D"):
            observed=row.get(name) or {}
            for cut,measurement in (("Whole model",observed),("Story cut at +0.00 m in the same solution",observed.get("same_solution_story_cut_at_0m") or {})):
                for choice in measurement.get("conditional_on_this_cut",[]):
                    scales.append({"mesh":name,"axis":row["axis"],"cut":cut,"eq":measurement["reference_kn"],
                                   "rs":measurement["as_applied_spectrum_kn"],**choice})
    for model in trace["models"]:
        data=model["native_interface"]
        balance=data["whole_wall_balance"] if data else model["retained_w22"]["whole_wall_balance"]
        for row in balance["cases"]:
            checks.append({"pitch":model["pitch_m"],"case":row["case"],"owner":row["owner"],"balanced":row["balanced"],
                           "force":max(abs(v) for v in row["residual"][:3]),"moment":max(abs(v) for v in row["residual"][3:])})
    if scales:
        html+=('<h3>Directional scale by load and cut</h3><p>The factors below multiply the as-applied response under each stated hypothesis. '
               'The story cut uses the full model mass source. An adopted upper-building analysis requires its own mass and boundary qualification.</p>'
               +_table((("mesh","Mesh"),("axis","Axis"),("cut","Physical boundary"),("eq","Static reference (kN)"),
                        ("rs","As-applied modal (kN)"),("gamma","Assumed gamma"),("additional_factor_on_observed","Additional factor")),scales))
    html+=('<h3>Complete wall free bodies</h3>'
           +_table((*shared,("owner","Physical wall"),("force","Max absolute force residual (kN)"),
                    ("moment","Max absolute moment residual (kN·m)"),("balanced","Within fixed budget")),checks))
    crossed=trace.get("crossed_meshes")
    if crossed:
        columns=(("face","Physical face"),("case","Case or combination"),("component","Component"),
                 ("a","A"),("b","B"),("c","C"),("d","D"),("b_minus_a_vertical","Vertical B − A"),
                 ("c_minus_a_horizontal","Horizontal C − A"),("interaction","Interaction D − B − C + A"))
        html+=('<details><summary>Four-mesh signed effects on assigned frame forces and moments</summary>'
               +_table((("step","Native step"),*columns),crossed["assigned_frame_components"])+'</details>'
               +'<details><summary>Four-mesh signed effects on coupled section resultants</summary>'
               +_table(columns,crossed["signed_coupled_components"])+'</details>')
    for name,model in trace.get("d_refinement",{}).get("models",{}).items():
        cols=(("face","Face"),("case","Case"),("component","Component"),("a","D reference"),("d","Refined"),
              ("previous_increment","Previous increment"),("difference","New increment"),("limit","Budget"),("within_budget","Within budget"))
        frame=model["assigned_frame_components"];sections=model["signed_sections"]
        bodies=model["whole_wall_balance"]["cases"]
        html+=(f'<h3>{escape(name)} relative to D</h3><p>Assigned frame components within budget: '
               f'{model["assigned_within_budget"]}/{len(frame)}. Signed section components within budget: '
               f'{model["section_within_budget"]}/{len(sections)}. Balanced W22, W23 and joint enclosures: '
               f'{sum(b["balanced"] for b in bodies)}/{len(bodies)}.</p>'
               +'<details><summary>Assigned frame components at matched faces</summary>'+_table((("step","ETABS step"),*cols),frame)+'</details>'
               +'<details><summary>Signed section resultants at matched faces</summary>'+_table(cols,sections)+'</details>')
    return html+'</section>'


def _coupled_transition_html(result: Mapping[str, Any]) -> str:
    components = (("N", "N (kN)"), ("V2", "V2 (kN)"), ("V3", "V3 (kN)"),
                  ("T", "T (kN·m)"), ("M2", "M2 (kN·m)"), ("M3", "M3 (kN·m)"))
    rows, balance = [], []
    for model in result["models"]:
        for case, record in model["cases"].items():
            identity = {"mesh": model["pitch_m"], "case": case}
            for cut, actions in record["cuts"].items():
                rows.append({**identity, "cut": cut, **actions})
            for field in ("lateral_and_soffit_transfer", "applied_body_load", "signed_residual"):
                balance.append({**identity, "term": field, "status": record["balance_status"], **record[field]})
    keys = (("mesh", "Vertical mesh pitch (m)"), ("case", "Signed static case"))
    trace = result.get("design_trace")
    return ('<section class="percheck"><h2>R08 · Coupled wall transition</h2>'
            + '<p>Column ' + _val(result["member_id"]) + '. Common global origin (m) '
            + _val(result["origin_global_m"]) + '. Bracketing elevations (m) '
            + _val(result["bracketing_cuts_m"]) + '. ' + _val(result["axes"]) + '</p>'
            + _table((*keys, ("cut", "Cut side"), *components), rows)
            + '<h3>Thin-body equilibrium</h3>'
            + _table((*keys, ("term", "Boundary or load"), *components, ("status", "Balance")), balance)
            + '<h3>Component convergence</h3>'
            + _table((("case", "Case"), ("face", "Cut side"), ("component", "Component"),
                      ("coarse", "50 mm"), ("fine", "25 mm"), ("delta", "Signed difference"),
                      ("tolerance", "Tolerance"), ("within_tolerance", "Within budget")), result["convergence"])
            + '<p>' + _val(result["second_order_status"]) + '. ' + _val(result["reinforcement_status"])
            + '.</p></section>' + (_transition_design_html(trace) if trace else ''))


def _column_slenderness_html(evidence: Mapping[str, Any], local: Mapping[str, Any] | None = None) -> str:
    scenario_rows = []
    if isinstance(local, Mapping):
        stiff = local.get("stiffness_and_euler") or {}
        for row in local.get("combination_scenarios") or ():
            for axis in ("M2", "M3"):
                ax = (row.get("axes") or {}).get(axis) or {}
                if ax.get("adopted_magnification") is not None:
                    continue  # The adopted calculation is displayed with its actual K/Rm below.
                slen_ns = ax.get("slenderness_sway_prevented_k1") or {}
                mag_ns = ax.get("magnification_sway_prevented_k1") or {}
                scenario_rows.append({
                    "combination": row.get("combination"),
                    "axis": axis,
                    "nd_kn": row.get("governing_nd_kn"),
                    "nk_kn": (stiff.get(axis) or {}).get("preferred_nk_kn"),
                    "end_ratio": ax.get("signed_end_moment_ratio"),
                    "lk_over_i": slen_ns.get("lk_over_i"),
                    "limit": slen_ns.get("neglect_limit"),
                    "beta_ref": mag_ns.get("beta"),
                    "status": slen_ns.get("status"),
                })
    stations = ", ".join(str(station) for station in evidence["observed_object_stations_m"]) or None
    inputs = "".join(f"<li>{_val(item)}</li>" for item in evidence["unverified_inputs"])
    span = (f'<p>Slenderness length {_val(local.get("candidate_span_mm"))} mm · '
            f'{_val(local.get("span_basis"))}</p>' if local else '')
    return (
        '<section class="percheck"><h2>4.5 · Slenderness and moment magnification</h2>'
        f'<p>ETABS Unique ID {_val(evidence["member_id"])} · {_val(evidence["story"])} · '
        f'{_val(evidence["section"])} · {_val(evidence["status"])}</p>'
        + span
        + _table((("frame_length_m", "Frame length I–J (m)"), ("i_joint_id", "Joint I"),
                  ("j_joint_id", "Joint J"), ("stations", "Observed object stations (m)"),
                  ("analysis_order", "Analysis order"), ("global_pdelta_status", "R08 story precheck")),
                 [{**evidence, "stations": stations}])
        + (_table((("combination", "Static combination"), ("axis", "Axis"), ("nd_kn", "Nd (kN)"),
                   ("nk_kn", "Nk ref k=1 (kN)"), ("end_ratio", "M1/M2"),
                   ("lk_over_i", "lk/i"), ("limit", "TS500 limit"),
                   ("beta_ref", "Beta ref (no-sway)"), ("status", "Reference status")),
                  scenario_rows) if scenario_rows else '')
        + '<h3>Inputs requiring verification</h3><ul>' + inputs + '</ul></section>'
    )


def _adopted_second_order_html(local: Mapping[str, Any]) -> str:
    """Project recorded adopted inputs and results; never rerun a calculation."""
    members = (local.get("per_member") or {"single": local}).values()
    basis_rows, factor_rows, balance_rows, pair_rows, pair_basis_rows = [], [], [], [], []
    refined_rows, refined_levels, mesh_changes = [], [], []
    deformation_rows, method_rows = [], []
    revised_factors, full_span_rows = [], []
    story_force_rows, story_stiffness_rows, story_balance_rows = [], [], []
    idealization_rows, idealization_cases, idealization_cuts = [], [], []
    for member in members:
        basis = member.get("adopted_second_order_basis") or {}
        if not basis:
            continue
        member_basis = basis.get("member") or {}
        stiffness = member.get("stiffness_and_euler") or {}
        application = member.get("axial_idealization_application") or {}
        if application:
            premises = member.get("axial_idealization_evidence") or {}
            idealization_rows.append({
                "member": member.get("member_id"), "method": application.get("method"),
                "status": application.get("status"), "premises": premises.get("status"),
                "requested": application.get("requested_combinations"),
                "variable": application.get("observed_variable_combinations"),
                "reason": premises.get("reason") or premises.get("reasons"),
                "reference": application.get("decision_reference"),
                "approval": application.get("engineering_approval"),
            })
            idealization_cases.extend({"member": member.get("member_id"), "combination": name, **item}
                                      for name, item in (application.get("combinations") or {}).items())
            idealization_cuts.extend({"member": member.get("member_id"), **row}
                for row in (member.get("magnified_selected_pmm") or {}).get("rows", ())
                if row.get("axial_idealization_method"))
        for axis, inputs in (member_basis.get("axes") or {}).items():
            actual = stiffness.get(axis) or {}
            basis_rows.append({"member": member.get("member_id"), "axis": axis,
                "basis_id": basis.get("basis_id"), "k": actual.get("effective_length_factor_k"),
                "rm": actual.get("reference_creep_ratio_rm"), "ei_method": inputs.get("ei_method"),
                "ln": actual.get("free_length_ln_mm"), "lk": actual.get("effective_length_lk_mm"),
                "ei": actual.get("selected_ei_nmm2"), "nk": actual.get("selected_nk_kn"),
                "sway": inputs.get("sway"), "global_policy": basis.get("global_factor_policy"),
                "status": member.get("second_order_basis_status"),
                "source_reference": inputs.get("decision_reference")})
        for combo in member.get("combination_scenarios") or ():
            for axis, row in (combo.get("axes") or {}).items():
                factors = row.get("adopted_magnification") or {}
                if factors:
                    factor_rows.append({"member": member.get("member_id"), "axis": axis,
                        "combination": combo.get("combination"), **factors})
        balance = member.get("gravity_axial_balance") or {}
        for name, combo in (balance.get("combinations") or {}).items():
            balance_rows.extend({
                "member": member.get("member_id"), "combination": name, "status": combo["status"],
                "start_m": interval["start_cut"][1], "end_m": interval["end_cut"][1],
                **interval,
            } for interval in combo["intervals"])
        paired = member.get("gravity_order_pair") or {}
        if paired:
            pair_basis_rows.append({"member": member.get("member_id"), "status": paired["status"],
                                    "mesh": paired.get("analysis_elements"), "reason": paired.get("reason"),
                                    "ei": paired.get("stiffness_comparison"), "governing": paired.get("governing"),
                                    "control_status": paired.get("control_status"), **(paired.get("cut_counts") or {})})
        for row in paired.get("rows", ()):
            pair_rows.append({"member": member.get("member_id"), **row,
                "etabs_utilization": row.get("second_pmm_utilization", (row.get("second_order_pmm") or {}).get("utilization")),
                "second_pmm_status": row.get("second_pmm_status", (row.get("second_order_pmm") or {}).get("status")),
                "second_pmm_reason": row.get("second_pmm_reason", (row.get("second_order_pmm") or {}).get("reason"))})
        refinement = paired.get("refinement") or {}
        uid = member.get("member_id")
        for change in refinement.get("changes", ()):
            common = change.get("common_node_deformation") or {}
            mesh_changes.append({"member": uid, "common_node_status": common.get("status"), **change})
            for name, case in common.get("cases", {}).items():
                deformation_rows.extend({"member": uid, "combination": name,
                    "before": change["before"], "after": change["after"], **row} for row in case["samples"])
            span = change.get("full_span_deformation_comparison") or {}
            if span:
                full_span_rows.extend({"member": uid, "before": change["before"], "after": change["after"],
                    "combination": name, "method": span.get("method"), "clear_length_m": span.get("clear_length_m"),
                    "status": span.get("status"), **case} for name, case in (span.get("cases") or {}).items())
        comparison = refinement.get("method_comparison") or {}
        for row in comparison.get("rows", ()):
            for cut in row["refined_cuts"] or [{}]:
                method_rows.append({"member": uid, **row, **cut,
                    "divisions": comparison["divisions"], "revised_ts500_status": comparison["revised_ts500_status"]})
        for level in refinement.get("levels", ()):
            refined_levels.append({"member": member.get("member_id"), "convergence": refinement["status"],
                                   **level, **(level.get("cut_counts") or {})})
            refined_rows.extend({"member": member.get("member_id"), "divisions": level["divisions"], **row}
                                for row in level.get("rows", ()))
            revised_factors.extend({"member": uid, "divisions": level["divisions"],
                                    "model": level["model_sha256"], "generation": level.get("analysis_generation"), **row}
                                   for row in level.get("revised_axis_factors", ()))
            story = level.get("revised_story_basis") or {}
            expected = Counter(r["kind"] for r in story.get("expected_contributors", ()))
            for case, result in story.get("cases", {}).items():
                external = result.get("free_body")
                if external is None:
                    continue
                forces = defaultdict(list)
                for contributor in result["contributors"]:
                    forces[contributor["kind"]].append(contributor["vertical_kn"])
                story_balance_rows.append({
                    "story": story.get("story"), "z": story.get("cut_z_m"), "divisions": level["divisions"],
                    "case": result.get("native_case", case), "count": [result["evaluated_count"], result["expected_count"]],
                    "column": fsum(forces["COLUMN"]) if len(forces["COLUMN"]) == expected["COLUMN"] else None,
                    "wall": fsum(forces["WALL"]) if len(forces["WALL"]) == expected["WALL"] else None,
                    "signed": result["signed_vertical_sum_kn"], "compression": result["supported_compression_kn"],
                    "applied": external["upper_external_applied_kn"], "weight": external["upper_self_weight_kn"],
                    "vertical_equilibrium_residual_kn": result["equilibrium_residual_kn"],
                    "status": {True: "PASS", False: "FAIL", None: "UNVERIFIED"}[result.get("equilibrium_within_tolerance")],
                })
            conditional = story.get("conditional_frame_basis")
            if conditional is not None:
                identity = {"member": uid, "divisions": level["divisions"], "story": story.get("story"),
                            "conditional_scope": conditional.get("scope"), "conditional_status": conditional.get("status"),
                            "conditional_reference": conditional.get("decision_reference")}
                for name, full in story.get("cases", {}).items():
                    frame = conditional.get("cases", {}).get(name, {})
                    story_force_rows.append({**identity, "combination": name,
                        "full_count": [full["evaluated_count"], full["expected_count"]],
                        "full_vertical_kn": full["signed_vertical_sum_kn"],
                        "full_equilibrium_kn": full.get("free_body_load_kn"),
                        "full_residual_kn": full.get("equilibrium_residual_kn"),
                        "full_status": full["status"], "full_reasons": full["reasons"],
                        "frame_count": [frame["evaluated_count"], frame["expected_count"]] if frame else None,
                        "frame_nd_kn": frame.get("nd_kn"), "frame_status": frame.get("status"),
                        "frame_reasons": frame.get("reasons") or conditional.get("reasons")})
                for axis, full in story.get("axes", {}).items():
                    frame = conditional.get("axes", {}).get(axis, {})
                    story_stiffness_rows.append({**identity, "axis": axis,
                        "full_count": [full["evaluated_count"], full["expected_count"]],
                        "full_status": full["status"], "full_reasons": full["reasons"],
                        "frame_count": [frame["evaluated_count"], frame["expected_count"]] if frame else None,
                        "frame_nk_kn": frame.get("nk_kn"), "frame_status": frame.get("status"),
                        "frame_reasons": frame.get("reasons") or conditional.get("reasons"),
                        "excluded_coupled_column_ids": conditional.get("excluded_coupled_column_ids"),
                        "excluded_wall_ids": conditional.get("excluded_wall_ids")})
    if not basis_rows:
        return ""
    return ('<section class="percheck"><h2>Second order · Adopted calculation basis</h2>'
        '<p>These inputs were supplied for the recorded calculation. Their use does not grant engineering approval. '
        'The selected section, effective stiffness, length and amplification below belong to the same recorded run.</p>'
        + _table((("member", "Column"), ("axis", "Axis"), ("basis_id", "Basis"),
                  ("k", "K used"), ("rm", "Rm used"), ("ln", "Clear length (mm)"),
                  ("lk", "Effective length (mm)"), ("ei_method", "EI method"),
                  ("ei", "Selected EI (N·mm²)"), ("nk", "Selected Nk (kN)"),
                  ("sway", "Sway assumption"), ("global_policy", "Global treatment"),
                  ("status", "Calculation status"), ("source_reference", "Decision reference")), basis_rows)
        + (_table((("member", "Column"), ("combination", "Combination"), ("axis", "Axis"),
                   ("beta", "Member factor"), ("beta_story", "Story factor"),
                   ("final_factor", "TS 500 factor used"), ("status", "Factor status")), factor_rows)
           if factor_rows else '')
        + ('<h3>Adopted self-weight axial idealization</h3>'
           '<p>Physical axial force varies along the member. For the explicitly named signed combinations, '
           'the existing coefficient calculation uses the maximum compression. Each section retains its own '
           'axial force for minimum eccentricity and PMM capacity. This is an adopted numerical idealization '
           'outside the constant-axial-force condition of TS 500 7.6.2; conservatism and engineering acceptance '
           'are not established. The source-premise checks do not grant method approval.</p>'
           + _table((("member", "Column"), ("method", "Idealization"), ("status", "Application"),
                     ("premises", "Source premises"), ("requested", "Declared combinations"),
                     ("variable", "Observed variable-N combinations"), ("reason", "Unresolved premise"),
                     ("reference", "Decision reference"), ("approval", "Engineering approval")), idealization_rows)
           + (_table((("member", "Column"), ("combination", "Combination"), ("nmin_kn", "Minimum N (kN)"),
                      ("nmax_kn", "Maximum N (kN)"), ("coefficient_nd_kn", "N used for coefficient (kN)"),
                      ("expected_cut_count", "Expected cuts"), ("evaluated_cut_count", "Evaluated cuts")),
                     idealization_cases) if idealization_cases else '')
           + (_table((("member", "Column"), ("combination", "Combination"), ("object_station_m", "Station (m)"),
                      ("analysis_element_id", "Element"), ("nd_kn", "Local N for section (kN)"),
                      ("coefficient_nd_kn", "N for coefficient (kN)"), ("beta_m2", "Local M2 factor"),
                      ("beta_m3", "Local M3 factor"), ("magnified_m2_design_knm", "Design M2 (kN·m)"),
                      ("magnified_m3_design_knm", "Design M3 (kN·m)"), ("utilization", "PMM utilization"),
                      ("status", "Section outcome")), idealization_cuts) if idealization_cuts else '')
           if idealization_rows else '')
        + ('<h3>Gravity axial equilibrium between signed cuts</h3>'
           + _table((("member", "Column"), ("combination", "Combination"), ("start_m", "Start (m)"),
                     ("end_m", "End (m)"), ("native_axial_change_kn", "Native ΔP (kN)"),
                     ("predicted_self_weight_change_kn", "Self-weight ΔP (kN)"),
                     ("residual_kn", "Residual (kN)"), ("status", "Balance status")), balance_rows)
           if balance_rows else '')
        + ('<h3>Matched ETABS gravity cases and TS 500</h3>'
           '<p>The ETABS pair is a comparison input. The TS 500 magnification remains the selected demand calculation. '
           'Native P uses tension-positive sign. Local P–δ mesh convergence requires a separate check.</p>'
           + _table((("member", "Column"), ("control_status", "First-order control"), ("status", "PMM status"),
                     ("expected", "Expected"), ("evaluated", "Evaluated"), ("failed", "Failed"), ("unresolved", "Unresolved"),
                     ("mesh", "Analysis elements"),
                     ("ei", "ETABS and TS 500 EI (N·mm²)"), ("governing", "Governing P–Delta PMM"),
                     ("reason", "Source issue")), pair_basis_rows)
           + _table((("member", "Column"), ("combination", "Combination"), ("object_station_m", "Station (m)"),
                     ("original", "Original force vector"), ("control", "Control force vector"),
                     ("control_difference", "Control minus original"), ("second", "P–Delta force vector"),
                     ("ts500_m2_knm", "TS 500 M2 (kN·m)"), ("ts500_m3_knm", "TS 500 M3 (kN·m)"),
                     ("etabs_utilization", "P–Delta PMM"), ("second_pmm_status", "P–Delta cut status"),
                     ("second_pmm_reason", "P–Delta cut reason"), ("ts500_utilization", "TS 500 PMM")), pair_rows)
           if pair_basis_rows else '')
        + ('<h3>Matched-stiffness gravity mesh comparison</h3>'
           + ('<h4>Upper free-body vertical equilibrium</h4>'
              + _table((("story", "Story"), ("z", "Cut elevation (m)"), ("divisions", "Partitions"),
                        ("case", "First-order case"), ("count", "Contributors [read, expected]"),
                        ("column", "Signed columns (kN)"), ("wall", "Signed walls (kN)"),
                        ("signed", "Signed sum read (kN)"), ("compression", "Compression read (kN)"),
                        ("applied", "Applied gravity, downward (kN)"), ("weight", "Self-weight, downward (kN)"),
                        ("vertical_equilibrium_residual_kn", "Upward minus downward (kN)"),
                        ("status", "Balance status")), story_balance_rows)
              if story_balance_rows else '')
           + ('<h4>Full story free body and conditional frame-column compression</h4>'
              + _table((("member", "Column"), ("story", "Story"), ("divisions", "Partitions"),
                        ("combination", "Combination"), ("full_count", "Full contributor count [read, expected]"),
                        ("full_vertical_kn", "Signed vertical resultants read (kN)"),
                        ("full_equilibrium_kn", "Upper free-body gravity (kN)"),
                        ("full_residual_kn", "Vertical equilibrium residual (kN)"),
                        ("full_status", "Full free-body status"), ("full_reasons", "Full free-body issues"),
                        ("frame_count", "Frame-column count [read, expected]"), ("frame_nd_kn", "Frame Nd (kN)"),
                        ("frame_status", "Frame force status"), ("frame_reasons", "Frame force issues")), story_force_rows)
              if story_force_rows else '')
           + ('<h4>Full story and conditional isolated-column critical loads</h4>'
              + _table((("member", "Column"), ("story", "Story"), ("divisions", "Partitions"), ("axis", "Axis"),
                        ("full_count", "Full contributor count [credited, expected]"),
                        ("full_status", "Full critical-load status"), ("full_reasons", "Full critical-load issues"),
                        ("frame_count", "Isolated column count [credited, expected]"), ("frame_nk_kn", "Isolated Nk (kN)"),
                        ("frame_status", "Isolated critical-load status"), ("frame_reasons", "Isolated critical-load issues"),
                        ("excluded_coupled_column_ids", "Coupled column IDs"), ("excluded_wall_ids", "Wall IDs"),
                        ("conditional_scope", "Conditional scope"), ("conditional_status", "Conditional basis status"),
                        ("conditional_reference", "Decision reference")), story_stiffness_rows)
              if story_stiffness_rows else '')
           + ('<h4>Revised TS 500 coefficients</h4>'
              + _table((("member", "Column"), ("divisions", "Partitions"), ("combination", "Combination"),
                        ("axis", "Axis"), ("ei_nmm2", "EI (N·mm²)"), ("k", "K"), ("ln_mm", "Clear length (mm)"),
                        ("lk_mm", "Effective length (mm)"), ("nk_kn", "Member Nk (kN)"),
                        ("coefficient_nd_kn", "Coefficient Nmax (kN)"), ("story_nd_kn", "Story Nd (kN)"),
                        ("story_nk_kn", "Story Nk (kN)"), ("member_denominator", "Member denominator"),
                        ("story_denominator", "Story denominator"), ("story_load_ratio_limit", "Story load ratio limit"),
                        ("final_factor", "Beta used"), ("eq729_selected_branch", "Eq. 7.29 branch"),
                        ("story_scope", "Story basis scope"), ("status", "Status"), ("reason", "Reason"),
                        ("generation", "Analysis generation"), ("model", "Model revision")), revised_factors)
              if revised_factors else '')
           + ('<h4>Full-span deformation</h4>'
              + _table((("member", "Column"), ("combination", "Combination"), ("before", "Coarser mesh"),
                        ("after", "Finer mesh"), ("method", "Recovery"), ("clear_length_m", "Compared length (m)"),
                        ("before_peak", "Coarser peak"), ("after_peak", "Finer peak"),
                        ("max_component_differences", "Signed component differences"),
                        ("max_vector_difference", "Vector difference"),
                        ("withheld_joint_max", "Residual at additional fine joints"),
                        ("error_budget", "Error budget (mm)"), ("status", "Outcome")), full_span_rows)
              if full_span_rows else '')
           + _table((("member", "Column"), ("divisions", "Partitions"), ("status", "PMM status"),
                     ("expected", "Expected"), ("evaluated", "Evaluated"), ("failed", "Failed"), ("unresolved", "Unresolved"),
                     ("common_original_physical_cuts", "Common cuts"), ("additional_physical_cuts", "Additional cuts"),
                     ("stiffness_comparison", "ETABS and TS 500 EI"), ("convergence", "Mesh convergence"),
                     ("governing", "Governing P–Delta cut"),
                     ("sampled_chord_peaks", "Native-node peak value and location"),
                     ("ts500_status", "Revised TS 500 scope"), ("ts500_reason", "Revised TS 500 issue"),
                     ("reason", "Source issue")), refined_levels)
           + (_table((("member", "Column"), ("before", "Coarser mesh"), ("after", "Finer mesh"),
                      ("shared_signed_cuts", "Shared signed cuts"),
                      ("max_common_absolute_difference", "Maximum common difference (kN or kN·m)"),
                      ("forces_within_tolerance", "Signed forces within tolerance"),
                      ("full_mesh_extrema_within_tolerance", "Full-mesh extrema within tolerance"),
                      ("full_mesh_pmm_within_tolerance", "Full-mesh PMM within tolerance"),
                      ("common_node_status", "Common joint deformation"),
                      ("node_chord_bow_within_tolerance", "Native-node peaks within tolerance"),
                      ("full_span_peak_status", "Full-span peak status")), mesh_changes)
              if mesh_changes else '')
           + ('<h4>Chord-relative displacements on common native joints</h4>'
              + _table((("member", "Column"), ("combination", "Combination"), ("before", "Coarser mesh"),
                        ("after", "Finer mesh"), ("station_m", "Station from I face (m)"),
                        ("before_xy_mm", "Coarser X/Y (mm)"), ("after_xy_mm", "Finer X/Y (mm)"),
                        ("difference_mm", "Vector difference (mm)")), deformation_rows)
              if deformation_rows else '')
           + ('<h4>Gravity methods at common physical cuts</h4>'
              + _table((("member", "Column"), ("combination", "Combination"), ("physical_station_m", "Station (m)"),
                        ("side", "Refined cut side"), ("original_nd_kn", "Original local N (kN)"),
                        ("original_coefficient_nd_kn", "Original coefficient N (kN)"),
                        ("original_first_m2_m3_knm", "Original first order M2/M3 (kN·m)"),
                        ("first_nd_kn", "Revised first order N (kN)"), ("revised_nmax_kn", "Revised first order Nmax (kN)"),
                        ("first_m2_m3_knm", "Revised first order M2/M3 (kN·m)"),
                        ("second_nd_kn", "Direct second order N (kN)"),
                        ("second_m2_m3_knm", "Direct second order M2/M3 (kN·m)"),
                        ("second_minus_first_signed_knm", "Signed change (kN·m)"),
                        ("second_minus_first_abs_knm", "Magnitude change (kN·m)"),
                        ("direct_design_m2_m3_knm", "Direct design M2/M3 (kN·m)"),
                        ("original_ts500_design_m2_m3_knm", "Original TS 500 design M2/M3 (kN·m)"),
                        ("revised_ts500_m2_m3_knm", "Revised TS 500 design M2/M3 (kN·m)"),
                        ("original_ts500_pmm", "Original TS 500 PMM"), ("direct_pmm", "Direct second order PMM"),
                        ("revised_ts500_pmm", "Revised TS 500 PMM"),
                        ("revised_ts500_pmm_status", "Revised PMM status"),
                        ("revised_ts500_story_scope", "Revised story basis scope"),
                        ("direct_minus_original_design_knm", "Direct minus original design M2/M3 (kN·m)"),
                        ("revised_ts500_minus_direct_design_knm", "Revised TS 500 minus direct M2/M3 (kN·m)"),
                        ("governing_comparison", "Governing method"), ("revised_ts500_status", "Revised TS 500 status")),
                       method_rows)
              if method_rows else '')
           + _table((("member", "Column"), ("divisions", "Partitions"), ("combination", "Combination"),
                     ("physical_station_m", "Physical station (m)"), ("analysis_element_id", "ETABS element"),
                     ("side", "Cut side"), ("control", "Revised first order"), ("second", "Revised P–Delta"),
                     ("second_pmm_utilization", "P–Delta PMM"), ("second_pmm_status", "P–Delta cut status"),
                     ("second_pmm_reason", "P–Delta cut reason"), ("ts500_utilization", "Revised TS 500 PMM"),
                     ("ts500_pmm_status", "Revised TS 500 cut status"),
                     ("ts500_story_scope", "Revised story basis scope"),
                     ("ts500_pmm_reason", "Revised TS 500 cut reason")), refined_rows)
           if refined_levels else '') + '</section>')


def _alpha_feedback_html(record: Mapping[str, Any]) -> str:
    """Display stored iteration evidence. No qualification, solver or arithmetic."""
    qualification = record.get("final_qualification") or {}
    feasibility = record.get("final_feasibility") or {}
    reasons = sorted(set(qualification.get("reason_codes") or ())
                     | set(feasibility.get("reason_codes") or ())
                     | set(feasibility.get("failure_codes") or ()))
    cases = [{**case, "eligible": ", ".join(case.get("eligible_member_ids", ())),
              "amplified": ", ".join(case.get("amplification_member_ids", case.get("eligible_member_ids", ()))),
              "low_n_credit": ", ".join(case.get("low_axial_credit_member_ids", ())),
              "reasons": ", ".join(case.get("reason_codes", ()))}
             for case in qualification.get("cases", ())]
    trace = [{"iteration": step["iteration"], "members": ", ".join(step["changed_member_ids"]),
              "demand_sha": step["demand_revision_sha256"],
              "joint_consumers": ", ".join((step.get("actions") or {}).get("joint_consumer_member_ids", ()))}
             for step in record.get("trace", ())]
    applicability = [{**row, "member_count": len(row["expected_member_ids"]), "end_count": len(row["ends"])}
                     for row in qualification.get("story_applicability", ())]
    static = record.get("supplementary_static_reference") or {}
    reference_rows = [{**r, "reasons": ", ".join(r["reason_codes"])} for r in static.get("cases", ())]
    static_html = ""
    if static:
        static_html = ('<h3>Supplementary signed static earthquake reference</h3>'
            '<p>Each assigned gravity combination is paired with both signs of one supplementary '
            'earthquake case at unit factor. Compression is checked at every captured cut. The signed '
            'earthquake shear is projected onto the global direction at the common column bottom. '
            'These reference combinations have no design assignment.</p>'
            + _table((("case", "Earthquake"), ("story", "Story"), ("direction", "Global direction"),
                      ("bound_count", "Bound"), ("expected_count", "Expected"), ("credited_count", "Low-N credit"),
                      ("vis_kn", "Vis (kN)"), ("vik_kn", "Vik (kN)"), ("alpha", "Alpha"), ("factor", "1/alpha"),
                      ("status", "Result"), ("reasons", "Open reasons")), reference_rows))
        if static.get("reason_codes"):
            static_html += '<p>' + escape(", ".join(static["reason_codes"])) + '</p>'
        for row in reference_rows:
            if row["status"] != "SIGNED_STATIC_REFERENCE":
                continue
            members = [{**t, "elm": t["source_cut"][2], "obj": t["source_cut"][1], "station": t["source_cut"][3],
                        "max_nd": t["governing_axial"]["max_nd_kn"]} for t in row["terms"]]
            label = escape(" / ".join((row["case"], row["story"], row["direction"])))
            static_html += ('<details><summary>' + label + ' · signed column shears</summary>'
                + _table((("member_id", "Column"), ("elm", "Element"), ("obj", "ObjSta (m)"), ("station", "ElmSta (m)"),
                          ("v2_kn", "V2 (kN)"), ("v3_kn", "V3 (kN)"), ("signed_shear_kn", "Global V (kN)"),
                          ("max_nd", "Maximum Nd (kN)"), ("limit_kn", "0.10 Ac fck (kN)")), members)
                + '</details>')
    return ('<section class="percheck"><h2>D3 · Recorded alpha demand feedback</h2>'
        '<p>The selected-cage calculation checks each physical column end in both directions. '
        'A required revision uses the original signed source.</p>'
        + _table((("status", "Terminal state"), ("iteration_count", "Iterations"),
                  ("max_iterations", "Limit"), ("feedback_consumed", "Reference feedback consumed"),
                  ("sha256", "Recorded revision")), [record])
        + ('<p>' + escape(", ".join(reasons)) + '</p>' if reasons else '')
        + (('<h3>Assigned seismic combinations · applicability of §7.3.6</h3>'
            + _table((("story", "Story"), ("direction", "Direction"), ("member_count", "Columns"),
                      ("end_count", "Ends"), ("status", "Alternative"), ("applied_demand_factor", "Demand factor")),
                     applicability)) if applicability else '')
        + static_html
        + _table((("story", "Story"), ("direction", "Direction"), ("combination", "Combination"),
                  ("alpha", "Alpha"), ("factor", "Factor"), ("eligible", "Vis columns"),
                  ("amplified", "1/alpha columns"), ("low_n_credit", "Optional low-N credit"),
                  ("status", "Input status"), ("reasons", "Open reasons")), cases)
        + _table((("iteration", "Iteration"), ("members", "Re-selected columns"),
                  ("joint_consumers", "Rechecked joint consumers"), ("demand_sha", "Demand revision")), trace)
        + '</section>')


def _recorded_static_pmm_html(columns: list[Mapping[str, Any]]) -> str:
    """Project the sealed governing cut; never derive a capacity from a ratio."""
    parts = ['<h3>Recorded governing static PMM calculations</h3>'
             '<p>N is compression-positive; M2 and M3 retain the recorded local axes. '
             'Radial capacity and reserve apply at the stated N, moment direction and selected cage. '
             'These reference results do not establish engineering acceptance. '
             'A dash means the field was not recorded.</p>']
    for column in columns:
        pillar = (column.get("pillars") or {}).get("second_order_selected_pmm") or {}
        station = pillar.get("governing_static_station")
        parts.append('<article class="calculation-trace">'
                     f'<h4>Column {_val(column.get("member_id"))} · story {_val(column.get("story"))}</h4>'
                     f'<p>Selected longitudinal cage {_val(pillar.get("longitudinal_label"))} '
                     f'· Selected transverse cage {_val(pillar.get("transverse_label"))} '
                     f'· Selection {_val(pillar.get("selection_status"))} '
                     f'· PMM status {_val(pillar.get("magnified_pmm_status"))}</p>')
        if not isinstance(station, Mapping) or not station:
            parts.append('<p>Governing static station was not recorded. '
                         'No force, capacity or reserve is reconstructed from the summary ratio.</p></article>')
            continue
        parts.append(_table((
            ("combination", "Governing combination"), ("object_station_m", "Object station (m)"),
            ("analysis_element_id", "Analysis element"), ("element_station_m", "Element station (m)"),
            ("step_type", "Step type"), ("step_number", "Step number"),
            ("nd_kn", "N, compression positive (kN)")), [station]))
        parts.append(_table((
            ("first_order_m2_knm", "Source M2 (kN·m)"), ("first_order_m3_knm", "Source M3 (kN·m)"),
            ("first_order_m2_design_knm", "M2 after eccentricity floor (kN·m)"),
            ("first_order_m3_design_knm", "M3 after eccentricity floor (kN·m)")), [station]))
        parts.append(_table((
            ("beta_m2", "Local M2 factor"), ("beta_m3", "Local M3 factor"),
            ("global_beta_ii_applied", "Applied global factor"),
            ("magnified_m2_design_knm", "Design M2 (kN·m)"),
            ("magnified_m3_design_knm", "Design M3 (kN·m)")), [station]))
        parts.append(_table((
            ("moment_demand_knm", "Resultant design moment (kN·m)"),
            ("radial_capacity_knm", "Radial capacity at recorded N (kN·m)"),
            ("moment_reserve_knm", "Moment reserve (kN·m)"), ("utilization", "Utilization"),
            ("status", "Station status")), [station]))
        parts.append('</article>')
    return ''.join(parts)


def _column_r14_r15_html(r14: Mapping[str, Any]) -> str:
    if r14.get("scope") == "ALL_COLUMNS":
        summary = [{
            "expected": r14.get("expected_column_count"),
            "evaluated": r14.get("evaluated_column_count"),
            "closed": r14.get("numerically_closed_count"),
            "failed": r14.get("normative_fail_count"),
            "partial": r14.get("partial_or_unbound_count"),
            "status": r14.get("status"),
            "formal": r14.get("formal_compliance"),
        }]
        cols_tbl = [
            {
                "member_id": c.get("member_id"),
                "story": c.get("story"),
                "section": c.get("section"),
                "status": c.get("status"),
                "pmm_util": (c.get("pillars") or {}).get("second_order_selected_pmm", {}).get("max_magnified_utilization"),
                "ve_util": (c.get("pillars") or {}).get("column_shear_ve", {}).get("max_ve_ts500_utilization"),
                "scwb_ratio": (c.get("pillars") or {}).get("scwb_and_story_alpha", {}).get("min_scwb_ratio"),
                "vj_util": (c.get("pillars") or {}).get("joint_shear_and_transverse", {}).get("max_vj_utilization"),
                "failures": ", ".join(c.get("normative_failures") or ()) or None,
            }
            for c in r14.get("columns") or ()
        ]
        sa = r14.get("story_alpha") or {}
        sa_rows = [
            {
                "story": s.get("story"),
                "direction": s.get("direction"),
                "denom": f"{s.get('evaluated_column_count')}/{s.get('story_column_count')} ({s.get('denominator_status')})",
                "combo": s.get("governing_combination"),
                "alpha_i": s.get("governing_alpha_i"),
                "action": s.get("demand_feedback_action"),
            }
            for s in sa.get("stories") or ()
        ]
        return (
            '<section class="percheck"><h2>R14 / R15 · Building-wide column closure &amp; story αi</h2>'
            '<p>Full population closure ledger across all columns (R15). Formal compliance remains NOT_PROVEN pending source approvals.</p>'
            + _table((("expected", "Expected"), ("evaluated", "Evaluated"), ("closed", "Numerically closed"),
                      ("failed", "Normative fails"), ("partial", "Partial/unbound"),
                      ("status", "Building status"), ("formal", "Compliance")), summary)
            + (_table((("story", "Story"), ("direction", "Dir"), ("denom", "Column denominator"),
                       ("combo", "Governing combo"), ("alpha_i", "αi (Eq. 7.4)"), ("action", "Demand feedback")), sa_rows)
               if sa_rows else '')
            + _table((("member_id", "Column"), ("story", "Story"), ("section", "Section"),
                      ("status", "R14 Status"), ("pmm_util", "2nd-Order PMM"),
                      ("ve_util", "Ve/Vr"), ("scwb_ratio", "Min normalized SCWB ratio"), ("vj_util", "Vj util"),
                      ("failures", "Normative failures")), cols_tbl)
            + _recorded_static_pmm_html(r14.get("columns") or [])
            + '</section>'
        )
    p = r14.get("pillars") or {}
    row = [{
        "member_id": r14.get("member_id"),
        "story": r14.get("story"),
        "status": r14.get("status"),
        "pmm_util": (p.get("second_order_selected_pmm") or {}).get("max_magnified_utilization"),
        "ve_util": (p.get("column_shear_ve") or {}).get("max_ve_ts500_utilization"),
        "scwb_ratio": (p.get("scwb_and_story_alpha") or {}).get("min_scwb_ratio"),
        "vj_util": (p.get("joint_shear_and_transverse") or {}).get("max_vj_utilization"),
        "failures": ", ".join(r14.get("normative_failures") or ()) or None,
    }]
    return (
        '<section class="percheck"><h2>R14 · Single-column end-to-end closure</h2>'
        + _table((("member_id", "Column"), ("story", "Story"), ("status", "R14 Status"),
                  ("pmm_util", "2nd-Order PMM"), ("ve_util", "Ve/Vr"), ("scwb_ratio", "Min normalized SCWB ratio"),
                  ("vj_util", "Vj util"), ("failures", "Normative failures")), row)
        + _recorded_static_pmm_html([r14])
        + '</section>'
    )


def _analysis_setup_html(setup: Mapping[str, Any], receipt_sha: str | None = None,
                         *, reconciliation: Mapping[str, Any] | None = None) -> str:
    selected = setup["design_selection_count"]
    summary = (
        f'Case definitions {_val(setup["case_definition_count"])} · '
        f'Combination definitions {_val(len(setup["defined_combination_names"]) if setup["typed_graph_source_sha256"] else None)} · '
        f'Design selection {_val(selected if selected is not None else "Source unavailable")}'
    )
    diagnostics = setup["diagnostics"]
    capture_scope = ("The archived combination selection and static case settings come from separate captures."
                     if setup["source_capture_scope"] == "SEPARATE_CAPTURES" else "")
    reconciled_html = ""
    if isinstance(reconciliation, Mapping):
        assigned = reconciliation.get("assigned_design_families") or {}
        stiff = reconciliation.get("cracked_section_stiffness_audit") or {}
        archive = reconciliation.get("archived_analysis_order") or {}
        catalog = assigned.get("project_role_catalog") or {}
        blockers = reconciliation.get("reconciled_blocker_codes") or setup["blocker_codes"]
        reconciled_html = (
            f'<p><strong>Force request roles</strong> '
            f'{_val(assigned.get("bound_families") or "None bound")} · '
            f'Complete native project roles {_val(sorted(catalog.get("available_groups") or []))} · '
            f'Unresolved catalog roles {_val(assigned.get("remaining_unassigned_families") or [])} · '
            f'Outside calculation {_val(reconciliation.get("project_roles_outside_calculation") or [])}</p>'
            + (f'<p><strong>Archived solver order</strong> {_val(archive["source_analysis_order"])} · '
               f'{len(archive["solved_case_guids"])} solved cases</p>' if archive else '')
            + f'<p><strong>TBDY Table 4.2 section modifiers</strong> '
            f'{_val(stiff.get("status"))} (columns 0.70: {_val(stiff.get("all_columns_match_0_70"))}, '
            f'beams 0.35: {_val(stiff.get("all_beams_match_0_35"))})</p>'
        )
    else:
        blockers = setup["blocker_codes"]
    return (
        '<section class="percheck" data-check-panel="ANALYSIS_BASIS_GATE">'
        '<h2>R03 · ETABS analysis and concrete design setup</h2>'
        f'<p><strong>{_val(setup["status"])}</strong> · {summary}</p>'
        '<p>Strength selection comes from the ETABS design list. Project load roles and analysis generation require separate verification.</p>'
        + (f'<p>{capture_scope}</p>' if capture_scope else '')
        + reconciled_html
        + _table((("design_type", "ETABS design list"), ("combination", "Combination")),
                 setup["design_selection"] or [])
        + _table((("combination", "Defined combination"), ("operator", "ETABS operation"),
                  ("spectral_case_references", "Spectrum case references"),
                  ("observed_design_types", "Design lists captured"),
                  ("nonconcurrent_source_reasons", "Vector restriction")),
                 setup["combination_audit"])
        + _table((("case", "Linear static case"), ("stiffness_setting", "StiffType"),
                  ("nonlinear_case", "NonlinCase")), setup["linear_static_settings"])
        + '<p>Open evidence</p><ul>' + ''.join('<li>' + _val(s) + '</li>' for s in blockers)
        + '</ul>'
        + ('<details><summary>Source diagnostic</summary><pre>' + _val(diagnostics) + '</pre></details>' if diagnostics else '')
        + '<p>Source table SHA-256 ' + _val(setup["source_tables_sha256"])
        + (' · R03 receipt SHA-256 ' + _val(receipt_sha) if receipt_sha else '')
        + '</p></section>'
    )


def build_column_127_gate_html(bundle: Mapping[str, Any]) -> str:
    """Render sealed P0 gate report for column 127/C88 without performing calculations."""
    p0 = bundle["p0_gate_report"]
    verdict = p0["verdict_summary"]
    reinf = p0["p0b_gates"]["f03_reinforcement_states"]
    trans = p0["p0b_gates"]["f07_transverse_topology"]
    setup = p0["p0c_model_analysis_setup_audit"]
    station_rows = [
        {
            "station_m": s["object_station_m"],
            "nd_kn": round(s["nd_compression_kn"], 4),
            "m2_raw": round(s["e_min_gate"]["m2_raw_knm"], 4),
            "m3_raw": round(s["e_min_gate"]["m3_raw_knm"], 4),
            "m2_design": round(s["e_min_gate"]["m2_design_knm"], 4),
            "m3_design": round(s["e_min_gate"]["m3_design_knm"], 4),
            "raw_pmm": round(s["raw_pmm_utilization"], 6),
            "emin_pmm": round(s["pmm_with_e_min_utilization"], 6),
            "axial_status": s["axial_cap_gate"]["status"],
        }
        for s in p0["p0b_gates"]["f02_grav_ult_stations"]
    ]
    reinf_rows = [
        reinf["etabs_template_12phi20"],
        reinf["proposed_scenario_16phi24"],
        reinf["selected_if_template_12phi20_used"],
    ]
    trans_rows = [
        {"case": "Proposed reinforcement", **trans["proposed_16phi24"]},
        {"case": "ETABS template (conditional)", **trans["etabs_template_12phi20_phi10_s150"]},
    ]
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<title>Column 127 / C88 — P0 engineering gates</title>"
        "<style>body{font:13px/1.5 system-ui,sans-serif;max-width:1280px;margin:28px auto;padding:0 20px;color:#1c3045}"
        "table{border-collapse:collapse;width:100%;margin:10px 0 20px;font-size:12px}"
        "th,td{border:1px solid #d4deea;padding:6px 8px;text-align:left}"
        "th{background:#e8eff7}.warn{padding:10px 14px;border-left:4px solid #986a16;background:#fbf4e9;margin:14px 0}</style>"
        "</head><body>"
        f"<h1>Column {_val(p0['member'])} ({_val(p0['label'])}) · Story {_val(p0['story'])} · Section {_val(p0['section_name'])}</h1>"
        "<div class='warn'><strong>FORMAL COMPLIANCE = NOT_PROVEN · ENGINEERING RELEASE = NOT_READY · PRODUCTION_READY = NO</strong></div>"
        "<h2>P0-B · Grav_Ult stations (F01 axial limit, F02 e_min and PMM)</h2>"
        + _table(
            (
                ("station_m", "Station (m)"),
                ("nd_kn", "Nd (kN)"),
                ("m2_raw", "Raw M2 (kN·m)"),
                ("m3_raw", "Raw M3 (kN·m)"),
                ("m2_design", "Design M2 (kN·m)"),
                ("m3_design", "Design M3 (kN·m)"),
                ("raw_pmm", "Raw PMM ratio"),
                ("emin_pmm", "PMM ratio with e_min"),
                ("axial_status", "CHK-005 / CHK-004"),
            ),
            station_rows,
        )
        + "<h2>P0-B · F03 longitudinal reinforcement</h2>"
        + _table(
            (
                ("role", "Role"),
                ("bar_count", "Count"),
                ("bar_diameter_mm", "Diameter (mm)"),
                ("rho", "ρ"),
                ("status", "Status"),
                ("diameter_basis", "Diameter source"),
                ("formal_compliance", "Compliance"),
                ("reason_codes", "Reason"),
            ),
            reinf_rows,
        )
        + "<h2>P0-B · F07 transverse reinforcement leg topology (CHK-123)</h2>"
        + _table(
            (
                ("case", "Cage"),
                ("max_ai_mm", "Maximum ai (mm)"),
                ("ai_limit_25_phi_e_mm", "25φe limit (mm)"),
                ("vertical_spacing_s_mm", "s (mm)"),
                ("s_max_limit_mm", "Maximum s (mm)"),
                ("status", "Status"),
                ("reason_codes", "Reason"),
            ),
            trans_rows,
        )
        + _analysis_setup_html(setup)
        + f"<p><strong>Sealed report SHA-256</strong> {_val(p0['result_sha256'])}</p>"
        + f"<p><strong>Summary decision</strong> {_val(verdict)}</p>"
        + "</body></html>"
    )


def _native_demand_sources_html(record):
    modal = record.get("spectral_modal_parameters") or {}
    precision = modal.get("native_numeric_precision") or {}
    torsion = modal.get("native_torsion_definitions") or {}
    spectrum = modal.get("spectrum_response_evidence") or {}
    diaphragm = spectrum.get("diaphragm_force_context") or {}
    cut_scope = record.get("torsion_cut_scope") or {}
    spectrum_html = ('<h4>Signed spectrum amplitude evidence</h4>'
        f'<p>Expected case–mode rows {_val(spectrum.get("expected_case_mode_count"))}. '
        f'Comparison at printed precision {_val(spectrum.get("display_status_counts"))}. '
        f'Unadjusted native-curve references {_val(spectrum.get("curve_reference_count"))}.</p>'
        '<p>The comparison uses the signed participation factor and eigenvalue for the same mode. '
        'Applied amplitudes, effective modal damping and accidental-torsion forces require separate evidence.</p>'
        + _table((("case", "Spectrum case"), ("modal_case", "Modal case"), ("axis", "Excitation axis"),
                  ("curve_status", "Native spectrum curve"), ("damping_status", "Case damping definition"),
                  ("constant_ratio", "Constant damping ratio"), ("overrides", "Mode overrides")),
                 [{**c, "damping_status": c["case_damping"]["status"],
                   "constant_ratio": c["case_damping"].get("constant_ratio"),
                   "overrides": c["case_damping"].get("overrides")} for c in spectrum.get("cases", [])])
        + ''.join('<details><summary>' + _val(c.get("case")) + ' · Modal amplitude comparisons</summary>'
                  + _table((("mode", "Mode"), ("status", "Display comparison"),
                            ("amplitude_from_displayed_acceleration_m", "Amplitude from displayed acceleration (m)"),
                            ("absolute_difference_m", "Absolute difference (m)"),
                            ("printed_interval_budget_m", "Printed interval allowance (m)"),
                            ("unadjusted_curve_amplitude_m", "Unadjusted native-curve amplitude (m)"),
                            ("case_damping_ratio", "Case damping ratio"), ("effective_display_ratio", "Displayed effective ratio"),
                            ("curve_error", "Curve input gap"), ("reason", "Source gap")), c.get("rows", []))
                  + '</details>' for c in spectrum.get("cases", []))
        + f'<p>Modal XML capture {_val(spectrum.get("modal_xml_status"))}. '
        f'Diaphragm forces {_val(diaphragm.get("status"))}. '
        f'Isolated contributions {_val(cut_scope.get("isolated_contribution_count"))} / '
        f'{_val(cut_scope.get("expected_case_cut_count"))} configured case–cuts.</p>') if spectrum else ''
    numeric_html = ('<h4>Native modal numeric precision</h4>'
        f'<p>{_val(precision.get("status"))} · {_val(precision.get("bound_mode_count"))} / '
        f'{_val(precision.get("expected_mode_count"))} modal modes. '
        'Available native period, frequency, eigenvalue and participation results retain API numeric values. '
        'Spectrum amplitudes and active damping still retain display precision; force reconstruction remains unqualified.</p>'
        + _table((("modal_case", "Modal case"), ("bound_mode_count", "Bound native modes"),
                  ("expected_mode_count", "Expected modes")), precision.get("cases", []))
        + f'<p>Source gaps: {_val(precision.get("reason_codes"))}</p>'
        + '<details><summary>Native modal precision evidence</summary>'
        + _table((("modal_case", "Modal case"), ("mode", "Mode"), ("status", "Status"),
                  ("participation_identity_basis", "Participation mode identity basis"),
                  ("period_api_values", "Native period / frequency / eigenvalue"),
                  ("participation_api_values", "Native participation / mass / stiffness"),
                  ("display_absolute_differences", "Differences from displayed source"),
                  ("reason_codes", "Source gaps")), precision.get("rows", [])) + '</details>') if precision else ''
    torsion_html = ('<h4>Accidental-torsion source limits</h4>'
        f'<p>{_val(torsion.get("status"))} · {_val(torsion.get("bound_case_count"))} / '
        f'{_val(torsion.get("expected_case_count"))} case definitions. '
        'Default eccentricity is a ratio; diaphragm overrides are absolute lengths in metres. '
        'An override requires story identity. These settings do not isolate applied torsion forces.</p>'
        + _table((("case", "Spectrum case"), ("default_ratio", "Native default ratio"),
                  ("override_count", "Length overrides"), ("override_lengths_m", "Native overwrite lengths (m)"),
                  ("status", "Definition status"), ("reason_codes", "Source gaps")), torsion.get("cases", []))
        + f'<p>{_val(torsion.get("contribution_status"))}</p>') if torsion else ''
    modal_html = ('<h3>Native response-spectrum modal parameters</h3>'
        f'<p>{_val(modal.get("status"))} · {_val(modal.get("bound_mode_rows"))} / '
        f'{_val(modal.get("expected_mode_rows"))} case–mode rows. '
        'Uses the recorded selected-case table; the failed initial unselected read remains unchanged.</p>'
        '<p>Amplitudes and active damping retain native display precision. They are not yet qualified '
        'for modal force reconstruction. Eccentricity definitions do not prove accidental-torsion '
        'contributions. No concurrent vector or story-alpha authority is granted.</p>'
        + _table((("case", "Spectrum case"), ("modal_case", "Modal case"), ("active_axis", "Local excitation axis"),
                  ("bound_mode_count", "Bound modes"), ("expected_mode_count", "Expected modes"),
                  ("active_damping_min", "Min active damping ratio"), ("active_damping_max", "Max active damping ratio"),
                  ("modal_combination", "Modal combination"), ("directional_combination", "Directional combination"),
                  ("eccentricity_ratio", "Defined eccentricity ratio"), ("accidental_torsion_status", "Torsion evidence"),
                  ("status", "Parameter status"), ("reason_codes", "Source gaps")), modal.get("cases", []))
        + numeric_html + spectrum_html + torsion_html
        + f'<p>Remaining requirements: {_val(modal.get("remaining_requirements"))}</p>') if modal else ''
    return ('<section class="percheck"><h2>Native load-case and modal force coverage</h2>'
            f'<p>{_val(record["status"])} · {_val(record.get("completed_member_case_count"))} / '
            f'{_val(record.get("expected_member_case_count"))} member–case pairs. '
            f'Load patterns captured: {_val(record.get("load_pattern_definitions_captured"))}.</p>'
            '<p>Coverage uses the configured analysis-element-side cuts and the independently captured '
            'modal period inventory. Complete source coverage does not prove spectral force concurrence, '
            'SCWB axial-demand policy, story shear allocation or engineering acceptance.</p>'
            '<p>Primitive response-spectrum cases retain native scalar Max results. No Min row or '
            'simultaneous six-component force vector is synthesized.</p>'
            f'<p>Source gaps: {_val(record.get("reason_codes"))}</p>'
            + _table((("member_id", "ETABS Unique ID"), ("case", "Native case"),
                      ("case_type", "Case type"), ("force_semantics", "Force semantics"),
                      ("expected_mode_count", "Expected modes"),
                      ("observed_mode_count", "Observed modes"),
                      ("expected_cut_slices", "Required cut/step rows"),
                      ("matched_cut_slices", "Matched cut/step rows"),
                      ("status", "Source status"), ("reason_codes", "Evidence gaps")), record.get("rows", []))
            + modal_html + '</section>')


def _mixed_components_html(record):
    """Read-only scalar-envelope evidence; no inference or recomputation."""
    replay = record.get("primitive_replay") or {}
    replay_text = ('<p>Same-capture primitive-case replay: ' + _val(replay.get("status"))
        + ' · matched cuts ' + _val(replay.get("matched_cut_count")) + ' / ' + _val(replay.get("expected_cut_count"))
        + ' · scalar comparisons ' + _val(replay.get("scalar_comparisons"))
        + ' · outside tolerance ' + _val(replay.get("over_tolerance_components"))
        + '. Static centers and spectral radii are reconstructed from the recorded case forces and '
        'combination coefficients, then compared with both native limits.</p>') if replay and replay.get("status") != "NOT_CAPTURED" else (
        '<p>Observed midpoint and radius only. Separate primitive case forces were not captured for this record.</p>')
    rows = [{"member_id": r["member_id"], "combination": r["combination"], "status": r["status"],
             "expected_cut_count": r["expected_cut_count"], "required_cut_count": r["required_cut_count"],
             "observed_interval_count": len(r["cuts"]), "reason_codes": r["reason_codes"],
             "primitive_replay_status": (r.get("primitive_replay") or {}).get("status", "NOT_CAPTURED"),
             "matched_cut_count": (r.get("primitive_replay") or {}).get("matched_cut_count"),
             "mismatched_cut_count": (r.get("primitive_replay") or {}).get("mismatched_cut_count"),
             "unresolved_cut_count": (r.get("primitive_replay") or {}).get("unresolved_cut_count")}
            for r in record.get("rows", ())]
    return ('<section class="percheck"><h2>Recorded mixed/spectral scalar intervals</h2>'
            '<p>Native local P/V2/V3/T/M2/M3 bounds. Compression N reverses the P limits. '
            'No additional 100/30 or spectrum factor is applied. These intervals are NOT concurrent force '
            'vectors, and do NOT authorize story alpha or final design.</p>'
            + replay_text
            + '<p>Expected member-combination pairs: ' + _val(record.get("expected_pair_count"))
            + ' · record SHA-256: ' + _val(record.get("sha256")) + '</p>'
            + _table((("member_id", "Column"), ("combination", "Combination"), ("status", "Evidence status"),
                      ("required_cut_count", "Configured required cuts"), ("expected_cut_count", "All scoped cuts"),
                      ("observed_interval_count", "Observed intervals"),
                      ("primitive_replay_status", "Primitive replay"), ("matched_cut_count", "Matched cuts"),
                      ("mismatched_cut_count", "Mismatched cuts"), ("unresolved_cut_count", "Unresolved cuts"),
                      ("reason_codes", "Gaps")), rows)
            + '</section>')
