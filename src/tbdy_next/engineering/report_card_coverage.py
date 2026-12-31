"""V01–V36 coverage of one run. Count only the results supplied by the calculation owners."""
from collections import Counter
from collections.abc import Mapping


def report_card_coverage(stages, evidence, supplemental):
    building = stages["building_design"]
    checks = {row["name"]: row for row in building.get("checks", ())}
    physical = evidence.get("physical_story_scope") or {}
    stories = physical.get("physical_story_count") if physical.get("source_inventory_complete") else None
    areas = building.get("area_population") or {}
    cards = []

    def add(card, path, detail, evaluated=None, expected=None, *, source="input.source", linked=False):
        status = "HOLD_MISSING_INPUT"
        if evaluated is not None and evaluated > 0:
            status = "LINKED_REFERENCE" if linked else "DELIVERED_SCOPED_RESULT"
        elif expected == 0:
            status = "NOT_APPLICABLE"
        cards.append({"card": card, "result_path": path, "source": source, "detail": detail,
                      "evaluated": evaluated, "expected": expected, "disposition": status})

    drift = (evidence.get("story_drift") or {}).get("items", ())
    primary = {(row["story"], row["direction"]) for row in drift
               if row.get("primary_direction") and row.get("etabs_derived_delta_mm") is not None}
    add("V01", "report_evidence.story_drift.items", "Primary ETABS storey–direction maxima",
        len(primary), 2 * stories if stories is not None else None)
    axial = stages.get("column_axial") or {}
    add("V02", "column_axial.columns", "Assigned TS 500 member–combination pairs",
        axial.get("evaluated_member_combination_count"), axial.get("expected_member_combination_count"))
    seismic = evidence.get("project_seismic_axial") or {}
    add("V03", "report_evidence.project_seismic_axial.columns", "Columns with an assigned seismic compression ratio",
        sum(row.get("ratio") is not None for row in seismic.get("columns", ())), axial.get("expected_column_count"))
    r08 = evidence.get("r08_second_order") or {}
    weights = {row["story"] for row in r08.get("results", ()) if row.get("individual_seismic_weight_kn_candidate") is not None}
    add("V04", "report_evidence.r08_second_order.results", "Storeys with a seismic weight",
        len(weights), stories)
    periods = evidence.get("equivalent_periods") or {}
    reference = (evidence.get("period_report_edition") or {}).get("current_native_readback")
    static_source = "equivalent-static-source" if "equivalent-static-source" in supplemental else "input.source"
    modal = stages.get("result") or {}
    forces = evidence.get("equivalent_storey_forces") or {}
    measured = sum(row.get("etabs_fi_kn") is not None for axis in forces.get("directions", ()) for row in axis["rows"])
    period_rows = (reference or periods).get("rows", ())
    if period_rows:
        add("V05", "report_evidence.equivalent_periods", "Directional periods and any explicitly linked static readback",
            len(period_rows), 2, source=static_source, linked=bool(reference))
    elif (
        measured > 0
        and len(forces.get("directions", ())) >= 2
        and modal.get("first_95_mode_x") is not None
        and modal.get("first_95_mode_y") is not None
    ):
        add("V05", "result+equivalent_storey_forces",
            "Directional dominant modal periods linked with native equivalent-static cases (explicit period-cap table pending)",
            2, 2, source=static_source, linked=True)
    else:
        add("V05", "report_evidence.equivalent_periods", "Directional periods and any explicitly linked static readback",
            0, 2, source=static_source, linked=bool(reference))
    add("V06", "result", "Horizontal directions reaching the cumulative effective-mass threshold",
        sum(modal.get(key) is not None for key in ("first_95_mode_x", "first_95_mode_y")), 2)
    add("V07", "report_evidence.equivalent_storey_forces", forces.get("source_issue") or "Storey forces with a signed ETABS comparison",
        measured, forces.get("expected_rows"), source=static_source, linked=bool(reference))
    scaling = evidence.get("modal_base_shear_scaling") or {}
    if scaling.get("evaluated_directions"):
        add("V08", "report_evidence.modal_base_shear_scaling",
            f"TBDY 4.8.3.1 modal base shear scaling (gamma_E={scaling.get('governing_gamma_e')}, status={scaling.get('status')})",
            scaling.get("evaluated_directions"), scaling.get("expected_directions", 2),
            source=static_source, linked=bool(reference))
    else:
        add("V08", "vs04_numerics", "Requires modal shear at the design cut and the applied scale history")
    a1 = [checks.get("a1_torsion_" + axis) or {} for axis in ("x", "y")]
    add("V09", "building_design.checks", "A1 source storey–direction rows",
        sum(row.get("evaluated") or 0 for row in a1),
        sum(row["expected"] for row in a1) if all(row.get("expected") is not None for row in a1) else None)
    opening = evidence.get("floor_opening_area") or {}
    plan_source = "floor-opening-source" if "floor-opening-source" in supplemental else "input.source"
    if opening.get("stories"):
        v10_measured = opening.get("evaluated_stories", 0)
        v10_candidate = opening.get("expected_stories", stories or 1)
    else:
        v10_measured = int(opening.get("exceeds_one_third") is not None)
        v10_candidate = 1
    add("V10", "report_evidence.floor_opening_area", opening.get("reason") or "Reviewed storey opening ratio",
        v10_measured, v10_candidate, source=plan_source)
    outline = evidence.get("floor_projections") or {}
    if outline.get("stories"):
        outline_detail = outline.get("reason") or (
            f"Reviewed outline projections across {outline.get('evaluated_stories', 0)}/"
            f"{outline.get('expected_stories', 0)} physical storeys")
    else:
        outline_detail = outline.get("reason") or "Reviewed outline projections"
    add("V11", "report_evidence.floor_projections", outline_detail,
        outline.get("measured_count"), outline.get("candidate_count"), source=plan_source)
    b1 = (evidence.get("vs06_b1_result") or {}).get("b1_numerical") or {}
    add("V12", "report_evidence.vs06_b1_result.b1_numerical", "Conditional B1 adjacent-storey comparisons",
        b1.get("computed_story_direction_pairs"), b1.get("expected_story_direction_pairs"))
    b2 = (evidence.get("soft_story_b2") or {}).get("comparison_coverage") or {}
    add("V13", "report_evidence.soft_story_b2.comparison_coverage", "Conditional B2 directed comparisons",
        b2.get("resolved"), b2.get("expected"))
    vertical = evidence.get("vertical_support_paths") or {}
    add("V14", "report_evidence.vertical_support_paths.rows", "Above-base interfaces with a recorded path review",
        len(vertical.get("rows", ())), vertical.get("expected_interfaces"))
    add("V15", "report_evidence.r08_second_order.results", "Storey–direction second-order indicators",
        r08.get("evaluated_story_direction_count"), r08.get("expected_story_direction_count"))
    members = (stages.get("r08_local_slenderness") or {}).get("per_member") or {}
    cuts = [cut for member in members.values() for cut in (member.get("magnified_selected_pmm") or {}).get("rows", ())]
    expected_cuts = [member["magnified_selected_pmm"]["expected_row_count"] for member in members.values()
                     if (member.get("magnified_selected_pmm") or {}).get("expected_row_count") is not None]
    expected = sum(expected_cuts) if expected_cuts else None
    cut_path = "r08_local_slenderness.per_member.*.magnified_selected_pmm.rows"
    add("V16", cut_path, "Selected cuts with first-order moment, magnification factor and magnified moment",
        sum(all(c.get(k) is not None for k in ("first_order_m2_knm", "beta_m2", "magnified_m2_design_knm",
                                                "first_order_m3_knm", "beta_m3", "magnified_m3_design_knm")) for c in cuts), expected)
    add("V17", cut_path, "Selected cuts with signed demand and a radial capacity at fixed axial force",
        sum(all(c.get(k) is not None for k in ("nd_kn", "magnified_m2_design_knm", "magnified_m3_design_knm",
                                                "radial_capacity_knm", "utilization")) for c in cuts), expected)
    span = evidence.get("beam_span_flexure") or {}
    add("V18", "report_evidence.beam_span_flexure", "Span cut with required and provided tension steel",
        int(span.get("required_mm2") is not None and span.get("provided_mm2") is not None), 1)
    beam_count = building.get("beam_count")
    beam_r10 = stages.get("beam_r10") or {}
    ends = [end.get("capacity_shear") or {} for beam in beam_r10.get("beams", ()) for end in beam.get("ends", {}).values()]
    add("V19", "beam_r10.beams.*.ends.*.capacity_shear", "Beam ends with their own demand and shear resistance",
        sum(c.get("ve_kn") is not None and c.get("vr_kn") is not None for c in ends),
        2 * beam_count if beam_count is not None else None)
    beam_uls = building.get("beam_independent_design") or {}
    add("V20", "building_design.beam_independent_design.beams", "Beams with a torsion classification",
        sum(bool(b.get("torsion_classification")) for b in beam_uls.get("beams", ())), beam_count)
    r10 = stages.get("r10_live") or {}
    joints = r10.get("scwb_joints", ())
    add("V21", "r10_live.scwb_joints", "Joint rows with a selected-reinforcement strong-column ratio",
        sum(any(c.get("normalized_reference_ratio") is not None for c in (j.get("engineer_selected_scwb") or {}).get("cases", ())) for j in joints))
    r10_members = r10.get("per_member")
    joint_ends = ([e for m in r10_members.values() for e in (m.get("member_joint_ends") or ())]
                  if isinstance(r10_members, dict) else list(r10.get("member_joint_ends") or ()))
    joint_axes = [a for e in joint_ends for a in (e.get("axes") or ()) if a.get("calculation") is not None]
    full_vkol_axes = sum(
        (a.get("calculation") or {}).get("physical_geometry_proven") is True
        and (a.get("joint_shear_ve") or {}).get("governing_ve_kn") is not None
        and (a.get("joint_shear_ve") or {}).get("geometric_limit_kn") is not None
        and (a.get("joint_shear_ve") or {}).get("column_shear_scope_complete") is True
        for a in joint_axes
    )
    conservative_zero_vkol_axes = sum(
        (a.get("calculation") or {}).get("physical_geometry_proven") is True
        and (a.get("joint_shear_ve") or {}).get("governing_ve_kn") is not None
        and (a.get("joint_shear_ve") or {}).get("geometric_limit_kn") is not None
        and (a.get("joint_shear_ve") or {}).get("column_shear_scope_complete") is not True
        and (a.get("joint_shear_ve") or {}).get("v_kol_basis") == "CONSERVATIVE_ZERO_VKOL_INCOMPLETE_SEISMIC_SHEAR"
        and (a.get("joint_shear_ve") or {}).get("v_kol_used_kn") == 0.0
        for a in joint_axes
    )
    proven_joint_axes = full_vkol_axes + conservative_zero_vkol_axes
    v22_detail = (
        f"Joint-axis checks with proven face geometry and Ve/Vmax ({full_vkol_axes} full Vkol, {conservative_zero_vkol_axes} conservative Vkol=0)"
        if conservative_zero_vkol_axes
        else "Joint-axis checks with proven face geometry, complete Vkol scope and Ve/Vmax"
    )
    add("V22", "r10_live.per_member.*.member_joint_ends.*.axes",
        v22_detail,
        proven_joint_axes, len(joint_axes) if joint_ends else None)
    walls = building.get("wall_sections") or {}
    add("V23", "building_design.wall_sections.piers", "Assigned pier axial–moment interval checks",
        walls.get("evaluated_pmm_boxes"), walls.get("expected_seismic"))
    piers = walls.get("piers", ())
    add("V24", "building_design.wall_sections.piers.*.reinforcement", "Pier schedules with horizontal and vertical web ratios",
        sum(all((pier.get("reinforcement") or {}).get(k) is not None for k in ("rho_web_horizontal", "rho_web_vertical")) for pier in piers))
    exp_v25 = walls.get("expected_capacity_shear")
    has_walls = bool(areas.get("wall")) or bool((building.get("wall_boundaries") or {}).get("walls"))
    add("V25", "building_design.wall_sections.piers.*.seismic_sections.*.capacity_shear",
        "Pier cuts with base (Mp)t/(Md)t Eq. 7.16 primary shear, D-limit selection, Vr and Ve,max",
        walls.get("evaluated_capacity_shear"),
        exp_v25 if (exp_v25 or (areas.get("wall") == 0 and not has_walls)) else None)
    coupling = building.get("coupling_beams") or {}
    if (
        coupling.get("outcome") == "NOT_APPLICABLE_NO_COUPLING_BEAMS"
        or str(coupling.get("coupling_beam_role") or "").strip().upper() == "NONE"
    ):
        cand_n = coupling.get("wall_to_wall_candidate_count")
        cand_note = f"; {cand_n} wall-to-wall candidates evaluated as regular frame beams" if cand_n is not None else ""
        add(
            "V26",
            "building_design.coupling_beams.beams",
            f"Not applicable (coupling_beam_role=none{cand_note})",
            0,
            0,
        )
    else:
        add("V26", "building_design.coupling_beams.beams", "Beams evaluated for coupling action",
            coupling.get("evaluated_count"), coupling.get("role_review_count"))
    slab_flex = building.get("slab_flexure") or {}
    slab_svc = building.get("slab_serviceability") or {}
    beam_svc = building.get("beam_serviceability") or {}
    transfer = building.get("diaphragm_transfer") or {}
    for card, path, owner, key, total, reason in (
        ("V27", "building_design.slab_flexure.rows", slab_flex, "evaluated", areas.get("slab"),
         "Slab strips with principal shell demand and selected bars"),
        ("V28", "building_design.slab_serviceability.rows", slab_svc, "evaluated_deflection", areas.get("slab"),
         "Slabs with SLS deflection against both span limits"),
        ("V29", "building_design.beam_serviceability.rows", beam_svc, "evaluated_deflection", beam_count,
         "Beams with cracked-inertia SLS deflection"),
        ("V30", "building_design.beam_serviceability.rows", beam_svc, "evaluated_crack", beam_count,
         "Beams with SLS crack width"),
        ("V31", "building_design.slab_serviceability.rows", slab_svc, "evaluated_crack", areas.get("slab"),
         "Slabs with SLS crack width"),
        ("V32", "building_design.diaphragm_transfer.rows", transfer, "evaluated", areas.get("diaphragm"),
         "Diaphragm–wall interfaces with transfer demand and resistance"),
    ):
        add(card, path, reason, owner.get(key, 0), total)
    add("V33", None, "Requires a bound, six-component support-to-mat transfer and reference point")
    mat_fnd = building.get("mat_foundation") or {}
    mat_cp = mat_fnd.get("contact_pressure") or {}
    mat_pu = mat_fnd.get("punching") or {}
    fc_cont = building.get("foundation_continuation") or {}
    has_mat_engine = (mat_fnd.get("total_mat_panels") or 0) > 0
    has_mat_eval = has_mat_engine and (
        (mat_cp.get("evaluated_panel_count") or 0) > 0
        or (mat_pu.get("evaluated_count") or 0) > 0
    )

    contact = evidence.get("raft_contact") or {}
    if contact.get("qmax_kpa") is not None and bool(contact.get("reaction_resultant")):
        add("V34", "report_evidence.raft_contact", "Contact patch with signed pressure extrema and a reaction resultant",
            1, 1, source="raft-contact-source")
    elif has_mat_engine and (mat_cp.get("evaluated_panel_count") or 0) > 0:
        add("V34", "building_design.mat_foundation.contact_pressure",
            f"Model-independent mat contact pressure extrema ({mat_cp.get('bearing_status') or 'bearing limit pending'})",
            mat_cp.get("evaluated_panel_count"), mat_fnd.get("total_mat_panels"),
            source="phase2_sls_shell_inputs")
    else:
        add("V34", "report_evidence.raft_contact", "Contact patch with signed pressure extrema and a reaction resultant",
            0, 1, source="raft-contact-source")

    punching = evidence.get("raft_punching") or {}
    if punching.get("vnet_kn") is not None and punching.get("utilization") is not None:
        add("V35", "report_evidence.raft_punching", "Punching perimeter with a measured reaction and corner utilization",
            1, 1, source="raft-punching-source")
    elif has_mat_engine and (mat_pu.get("evaluated_count") or 0) > 0:
        add("V35", "building_design.mat_foundation.punching",
            f"TS 500 column-mat punching perimeters ({mat_pu.get('exceedance_count', 0)} exc, {mat_pu.get('held_count', 0)} held)",
            mat_pu.get("evaluated_count"), mat_pu.get("total_interfaces"),
            source="phase2_sls_shell_inputs")
    else:
        add("V35", "report_evidence.raft_punching", "Punching perimeter with a measured reaction and corner utilization",
            0, 1, source="raft-punching-source")

    inventory = evidence.get("raft_column_inventory") or {}
    r10_fc_cont = r10.get("foundation_continuation") or {}
    building_fc_cols = (building.get("frame_confinement") or {}).get("columns") or ()
    r10_fc_cols = (r10.get("frame_confinement") or {}).get("columns") or ()
    cont_rows = [
        c["foundation_continuation"]
        for c in (building_fc_cols or r10_fc_cols)
        if isinstance(c, Mapping)
        and isinstance(c.get("foundation_continuation"), Mapping)
        and c["foundation_continuation"]
    ]
    if not cont_rows and building_fc_cols and r10_fc_cols:
        cont_rows = [
            c["foundation_continuation"]
            for c in r10_fc_cols
            if isinstance(c, Mapping)
            and isinstance(c.get("foundation_continuation"), Mapping)
            and c["foundation_continuation"]
        ]

    if (inventory.get("calculated") or 0) > 0:
        add("V36", "report_evidence.raft_column_inventory.rows", "Mat connections with a TS 500 force check for the recorded step",
            inventory.get("calculated"), inventory.get("total"), source="raft-column-source")
    elif has_mat_engine and (fc_cont.get("evaluated_columns") or 0) > 0:
        add("V36", "building_design.foundation_continuation",
            f"TBDY 7.3.4.1 column-to-mat continuation checks ({fc_cont.get('failed_columns', 0)} failed)",
            fc_cont.get("evaluated_columns"), fc_cont.get("expected_columns") or fc_cont.get("evaluated_columns"),
            source="phase2_sls_shell_inputs")
    elif has_mat_engine and (r10_fc_cont.get("evaluated_columns") or 0) > 0:
        add("V36", "r10_live.foundation_continuation",
            f"TBDY 7.3.4.1 column-to-mat continuation checks ({r10_fc_cont.get('failed_columns', 0)} failed)",
            r10_fc_cont.get("evaluated_columns"), r10_fc_cont.get("expected_columns") or r10_fc_cont.get("evaluated_columns"),
            source="phase2_sls_shell_inputs")
    elif has_mat_eval and cont_rows:
        failed_cont = sum(1 for fc in cont_rows if fc.get("gross_depth_sufficient") is False)
        add("V36", "building_design.frame_confinement.columns.*.foundation_continuation",
            f"TBDY 7.3.4.1 column-to-mat continuation checks ({failed_cont} failed)",
            len(cont_rows), len(cont_rows),
            source="phase2_sls_shell_inputs")
    else:
        add("V36", "report_evidence.raft_column_inventory.rows", "Mat connections with a TS 500 force check for the recorded step",
            inventory.get("calculated"), inventory.get("total"), source="raft-column-source")
    return {"schema": "tbdy.next.v01-v36-run-accounting.v1", "card_count": len(cards),
            "disposition_counts": dict(sorted(Counter(c["disposition"] for c in cards).items())),
            "supplemental_sources_supplied": list(supplemental), "cards": cards}
