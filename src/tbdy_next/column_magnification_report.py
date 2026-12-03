"""Present one signed TS 500 cut from a sealed first-/second-order comparison."""


def _governing_cut(member):
    levels = ((member.get("gravity_order_pair") or {}).get("refinement") or {}).get("levels") or []
    if not levels:
        return None
    level = max(levels, key=lambda item: item["divisions"])
    basis = level.get("revised_story_basis") or {}
    rows = level.get("rows") or []
    if (level.get("control_status") != "REVISED_MODEL_FIRST_ORDER_PAIRED"
            or not level.get("paired_case_steps") or not level.get("analysis_generation")
            or any(basis.get(key) != level[key] for key in ("model_sha256", "analysis_generation"))
            or not rows or len(rows) != level["cut_counts"]["expected"]
            or any(row.get("ts500_utilization") is None for row in rows)):
        return None
    cut = max(rows, key=lambda row: row["ts500_utilization"])
    axis = max(("M2", "M3"), key=lambda key: abs(cut[f"ts500_{key.lower()}_knm"]))
    case = cut["combination"]
    pair = level["paired_case_steps"][case]
    case_basis = basis["cases"][case]
    if (case_basis.get("native_case") != pair["first"] or pair["first"] == pair["second"]
            or case_basis.get("equilibrium_within_tolerance") is not True
            or cut.get("global_beta_ii_applied") != 1):
        return None
    scope = basis.get("conditional_frame_basis") if level.get("ts500_story_scope") else basis
    contributions = (scope or {}).get("axes", {}).get(axis, {}).get("contributors", [])
    contributor = next((row for row in contributions if row["member_id"] == member["member_id"]), None)
    if not contributor:
        return None
    ends = (contributor.get("restraint") or {}).get("ends") or []
    faces = (member.get("physical_clear_length") or {}).get("faces") or {}
    if (len(ends) != 2 or {end["joint_id"] for end in ends} !=
            {faces.get(side, {}).get("joint_id") for side in ("I", "J")}
            or not all(end.get("column_terms") and end.get("beam_terms") for end in ends)):
        return None
    factor = next((row for row in level["revised_axis_factors"]
                   if (row["combination"], row["axis"]) == (case, axis)), None)
    if (not factor or factor.get("eq729_selected_branch") not in ("MAXIMUM", "PRODUCT")
            or not factor.get("eq729_comparison") or factor.get("final_factor") != cut[f"ts500_beta_{axis.lower()}"]):
        return None
    return member, level, cut, axis, factor, ends


def _section_capacity_point(member, level, cut, candidate_schedule, results_sha256):
    capacity = cut.get("ts500_radial_capacity_knm")
    applied_cage = (member.get("second_order_basis_application") or {}).get("selected_cage_sha256")
    candidate = next((row for row in (candidate_schedule or {}).get("rows", [])
                      if row["member_id"] == member["member_id"]), None)
    if (capacity is None or not applied_cage or not results_sha256 or not candidate
            or candidate["binding_status"] != "SAME_RUN_CANDIDATE_BOUND"
            or candidate["candidate_sha256"] != applied_cage
            or (candidate["section"], candidate["story"]) != (member["section"], member["story"])
            or any(candidate.get(key) is None for key in ("label", "tie_diameter_mm", "confinement_spacing_mm",
                                                         "t2_mm", "t3_mm", "cover_to_tie_mm", "area_mm2"))):
        return {}
    case = cut["combination"]
    pair = level["paired_case_steps"][case]
    station = (f"{cut['analysis_element_id']} / {cut['side']} / "
               f"{cut['object_station_m']:.3f} / {cut['element_station_m']:.3f}")
    cage = (f"{candidate['label']} · Ø{candidate['tie_diameter_mm']:g} / "
            f"{candidate['confinement_spacing_mm']:g} mm")
    point = {
        "title": "4.4 · Biaxial section capacity at fixed axial force",
        "headers": ["Column / section / story", "Combination / first-order case / step",
                    "Element / side / ObjSta / ElmSta (m)", "Selected cage", "Nd (kN, compression +)",
                    "Design M2 (kN·m)", "Design M3 (kN·m)", "Radial capacity (kN·m)", "Utilization (%)", "Decision"],
        "rows": [[f"{member['member_id']} / {member['section']} / {member['story']}",
                  f"{case} / {pair['first']} / {pair['step_type']} {pair['step_number']}", station, cage,
                  f"{-cut['control']['p_kn']:+.6f}", f"{cut['ts500_m2_knm']:+.6f}", f"{cut['ts500_m3_knm']:+.6f}",
                  f"{capacity:.6f}", f"{100 * cut['ts500_utilization']:.6f}", cut["ts500_pmm_status"]]],
        "note": ("Signed gravity forces at one physical cut. Both local moments include minimum eccentricity "
                 "and the recorded TS 500 factors. Capacity is on that moment ray at the same Nd. "
                 "Algorithm-selected reinforcement. Formal compliance NOT_PROVEN."),
    }
    inputs = {
        "title": "4.4 · Demand and reinforcement revisions", "headers": ["Input", "Value"],
        "rows": [
            ["Physical station from the lower clear face (m)", f"{cut['physical_station_m']:.3f}"],
            ["First-order M2 / M3 (kN·m)", f"{cut['control']['m2_knm']:+.6f} / {cut['control']['m3_knm']:+.6f}"],
            ["M2 / M3 after minimum eccentricity (kN·m)",
             f"{cut['first_order_m2_design_knm']:+.6f} / {cut['first_order_m3_design_knm']:+.6f}"],
            ["Local M2 / M3 factors", f"{cut['ts500_beta_m2']:.9f} / {cut['ts500_beta_m3']:.9f}"],
            ["Section t2 × t3 / cover to outside of tie (mm)",
             f"{candidate['t2_mm']:g} × {candidate['t3_mm']:g} / {candidate['cover_to_tie_mm']:g}"],
            ["Longitudinal As (mm²)", f"{candidate['area_mm2']:.3f}"],
            ["Selected cage revision", applied_cage], ["Sealed design results SHA-256", results_sha256],
            ["ETABS model SHA-256", level["model_sha256"]], ["Analysis generation", level["analysis_generation"]],
        ],
        "note": "The section and candidate revisions belong to this demand. The reinforcement schedule gives the selected layout.",
    }
    return {"column_capacity_point_table": point, "column_capacity_point_inputs": inputs}


def column_magnification_tables(local, *, candidate_schedule=None, results_sha256=None):
    """Select the largest TS 500 PMM utilization among complete frame-ended members."""
    candidates = [match for member in ((local or {}).get("per_member") or {}).values()
                  if (match := _governing_cut(member)) is not None]
    if not candidates:
        return {}
    member, level, cut, axis, factor, ends = max(candidates, key=lambda item: item[2]["ts500_utilization"])
    name = axis.lower()
    case = cut["combination"]
    pair = level["paired_case_steps"][case]
    basis = level["revised_story_basis"]
    comparison = factor["eq729_comparison"]
    stiffness = member["stiffness_and_euler"][axis]
    adopted = stiffness["adopted_axis_basis"]
    conditional = basis.get("conditional_frame_basis") if level.get("ts500_story_scope") else None
    scope = (f"{len(conditional['credited_column_ids'])} credited frame columns, "
             f"{len(conditional['excluded_coupled_column_ids'])} coupled columns and "
             f"{len(conditional['excluded_wall_ids'])} walls excluded" if conditional else basis["status"])
    first = cut["control"][f"{name}_knm"]
    design = cut[f"first_order_{name}_design_knm"]
    final = cut[f"ts500_{name}_knm"]
    station = (f"{cut['analysis_element_id']} / {cut['side']} / "
               f"{cut['object_station_m']:.3f} / {cut['element_station_m']:.3f}")
    summary = {
        "title": "4.5 · Column moment magnification",
        "headers": ["Column / story / axis", "Combination / first-order case / step",
                    "Element / side / ObjSta / ElmSta (m)", "First-order M (kN·m)", "M after e-min (kN·m)",
                    "Member β", "Storey βs", "Eq. 7.29", "Applied factor", "Final M (kN·m)"],
        "rows": [[f"{member['member_id']} / {member['story']} / {axis}",
                  f"{case} / {pair['first']} / {pair['step_type']} {pair['step_number']}", station,
                  f"{first:+.6f}", f"{design:+.6f}", f"{factor['beta']:.9f}", f"{factor['beta_story']:.9f}",
                  factor["eq729_selected_branch"], f"{factor['final_factor']:.9f}", f"{final:+.6f}"]],
        "note": (f"Governing TS 500 PMM cut among complete frame-ended comparisons, larger design moment axis. "
                 f"Member {member['member_id']} has {len(level['rows'])} paired cuts. "
                 f"Storey basis uses {scope}. Formal compliance NOT_PROVEN."),
    }
    details = [
        ["Physical cut", f"{member['section']} · {cut['physical_station_m']:.3f} m from the lower clear face"],
        ["Native P / member Nd for β (kN)", f"{cut['control']['p_kn']:+.6f} / {factor['coefficient_nd_kn']:.6f}"],
        ["Effective EI (N·mm²) / method / creep Rm",
         f"{factor['ei_nmm2']:.9e} / {adopted['ei_method']} / {adopted['creep_ratio_rm']:g}"],
        ["Clear ln (mm) / k / effective lk (mm)",
         f"{factor['ln_mm']:.3f} / {factor['k']:.9f} / {factor['lk_mm']:.6f}"],
        ["Euler Nk (kN) / Cm", f"{factor['nk_kn']:.6f} / {factor['cm']:g} ({factor['cm_policy']})"],
        ["Storey ΣNd / ΣNk (kN)", f"{factor['story_nd_kn']:.6f} / {factor['story_nk_kn']:.6f}"],
        ["Eq. 7.29 · ln/i / lk/i / threshold",
         f"{comparison['ln_over_i']:.6f} / {comparison['lk_over_i']:.6f} / {comparison['threshold']:.6f}"],
    ]
    for side, station_m in (("I", 0.0), ("J", level["clear_length_m"])):
        end_moments = {row["control"][f"{name}_knm"] for row in level["rows"]
                       if row["combination"] == case and row["physical_station_m"] == station_m}
        moment_text = " / ".join(f"{value:+.6f}" for value in sorted(end_moments)) or "Unavailable"
        details.append([f"{side} clear face · signed first-order {axis} (kN·m)", moment_text])
    for side in ("I", "J"):
        joint = member["physical_clear_length"]["faces"][side]["joint_id"]
        end = next(item for item in ends if item["joint_id"] == joint)
        columns = ", ".join(item["object_id"] for item in end["column_terms"])
        beams = ", ".join(item["object_id"] for item in end["beam_terms"])
        details.append([f"{side} restraint · joint / columns / beams / α",
                        f"{joint} / {columns} / {beams} / {end['resolved_value']:.9f}"])
    details.extend([
        ["Second-order control at the same cut",
         f"{pair['second']} / {pair['step_type']} {pair['step_number']} / {cut['second'][f'{name}_knm']:+.6f} kN·m"],
        ["Global βII applied", f"{cut['global_beta_ii_applied']:.6f}"],
        ["ETABS model SHA-256", level["model_sha256"]], ["Analysis generation", level["analysis_generation"]],
    ])
    return {**_section_capacity_point(member, level, cut, candidate_schedule, results_sha256),
            "column_magnification_table": summary,
            "column_magnification_inputs": {"title": "4.5 · Cut and factor inputs", "headers": ["Input", "Value"],
                                           "rows": details, "note": "The local factor acts once on the first-order design moment. "
                                           "The paired second-order analysis supplies an independent comparison."}}
