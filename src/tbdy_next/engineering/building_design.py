"""Building results from the physical inventory and the outputs of this same engine run."""
from collections import Counter

from ..etabs_geometry import SLAB_PROPERTIES
from .beam_independent_design import evaluate_beam_independent_design
from .c29_joint_detail import evaluate_c29_joint_detail
from .support_disposition import support_dispositions
from .slab_thickness import slab_thickness
from .slab_flexure import evaluate_slab_flexure
from .serviceability_checks import evaluate_beam_serviceability, evaluate_slab_serviceability
from ..diaphragm_linkage import evaluate_building_diaphragm_transfer
from .confinement_regions import frame_confinement
from .coupling_beam_design import evaluate_coupling_beams
from .mat_foundation_eval import evaluate_mat_foundation
from .story_sway_index import evaluate_building_story_sway_index
from .spectral_demand_policy import evaluate_spectral_demand_policy
from .wall_boundary import wall_boundaries
from .wall_section import wall_sections


def _inventory(table, key):
    if not table or table.get("status") != "CAPTURED":
        return None
    rows = table.get("rows")
    if not isinstance(rows, list) or table.get("row_count") != len(rows):
        return None
    by_id = {r[key]: r for r in rows if isinstance(r, dict) and isinstance(r.get(key), str) and r[key]}
    return by_id if len(by_id) == len(rows) else None


def _area_population(source):
    tables = (source.get("column_axial", {}).get("r10_source") or {}).get("table_reads", {})
    geometry = (source.get("vs06_b1_geometry_source") or {}).get("table_reads", {})
    assignments = _inventory(geometry.get("Area Assignments - Section Properties"), "UniqueName")
    if assignments is None:
        assignments = _inventory(tables.get("Area Assignments - Section Properties"), "UniqueName")
    properties = _inventory(tables.get(SLAB_PROPERTIES), "Name")
    result = {"wall": None, "slab": None, "mat": None, "diaphragm": None}
    if assignments is not None:
        result["wall"] = sum(r.get("PropType") == "Wall" for r in assignments.values())
        floors = [r for r in assignments.values() if r.get("PropType") == "Slab"]
        if properties is not None and all(r.get("SectProp") in properties for r in floors):
            types = Counter(properties[r["SectProp"]].get("PropType") for r in floors)
            result["mat"] = types["Mat"]
            if set(types) <= {"Slab", "Mat", "Ribbed", "Waffle", "Drop"}:
                result["slab"] = len(floors) - types["Mat"]
    diaphragms = (source.get("vs04_diaphragm_probe") or {}).get("diaphragm_tables", {})
    assignments = [_inventory(diaphragms.get(key), "UniqueName") for key in
                   ("Area Assignments - Diaphragms", "Joint Assignments - Diaphragms")]
    definitions = _inventory(diaphragms.get("Diaphragm Definitions"), "Name")
    if definitions is not None and all(a is not None for a in assignments):
        # Include a joint-only assignment. Automatic floor assignments carry no additional named diaphragm.
        pairs = {(r.get("Story"), r.get("Diaphragm")) for a in assignments for r in a.values()
                 if r.get("Diaphragm") in definitions}
        result["diaphragm"] = len(pairs)
    return result


def building_results(source, stages, evidence):
    tables = (source.get("geometry_capture") or {}).get("tables", {})
    columns = _inventory(tables.get("COLUMN_CONNECTIVITY"), "UniqueName")
    beams = _inventory(tables.get("BEAM_CONNECTIVITY"), "UniqueName")
    closure = {r["member_id"]: r for r in (stages.get("r14_closure") or {}).get("columns", ())}
    frames = (stages.get("r08_local_slenderness") or {}).get("building_frame_design") or {}
    storeys, column_rows = {}, []
    for uid, physical in (columns or {}).items():
        story = physical.get("Story") or ""
        outcome = closure.get(uid, {})
        frame = frames.get("storeys", {}).get(story, {}).get("columns", {}).get(uid, {})
        counts = storeys.setdefault(story, {"expected": 0, "conditional": 0, "hold": 0, "failed": 0})
        counts["expected"] += 1
        state = ("failed" if outcome.get("normative_failures") else "conditional"
                 if outcome.get("status") == "R14_NUMERICALLY_CLOSED_WITH_OPEN_SOURCE_GATES" else "hold")
        counts[state] += 1
        column_rows.append({"member_id": uid, "label": physical.get("ColumnBay") or physical.get("Label") or uid, "story": story, "status": state,
            "basis": frame.get("basis"), "reason": frame.get("reason") or frames.get("hold"),
            "failures": outcome.get("normative_failures", []),
            "open_gates": outcome.get("open_gates", ["COLUMN_DESIGN_INPUT_UNAVAILABLE"])})
    calculated = {b["member_id"]: b for b in (stages.get("beam_r10") or {}).get("beams", ())}
    beam_counts = Counter()
    governing = None
    for uid, physical in (beams or {}).items():
        selected = calculated.get(uid, {}).get("selected_design") or {}
        beam_counts[selected.get("status", "HOLD")] += 1
        resistances = selected.get("resistances_kn") or {}
        for check, utilization in selected.get("utilizations", {}).items():
            if governing is None or utilization > governing["utilization"]:
                governing = {"member_id": uid, "label": physical.get("BeamBay") or physical.get("Label") or uid,
                             "story": physical.get("Story") or "",
                             "check": check, "utilization": utilization, "full_ve_kn": selected.get("full_ve_kn"),
                             "resistance_kn": resistances.get(check)}
    checks = []
    def add(name, expected, evaluated, outcome):
        checks.append({"name": name, "expected": expected, "evaluated": evaluated, "outcome": outcome})

    modal = stages.get("result") or {}
    add("Modal participating mass X/Y", 2, sum(modal.get(k) is not None for k in ("sum_ux", "sum_uy")),
        modal.get("status", "HOLD"))
    for group in (stages.get("geometry"), stages.get("extra")):
        for item in (group or {}).get("checks", ()):
            add(item["check_id"], item.get("expected_count"), item.get("evaluated_count"), item.get("status"))
    seismic = stages.get("vs04_pipeline") or {}
    for item in seismic.get("checks", ()):
        add(item["check_id"], item.get("expected_count"), item.get("evaluated_count"), item.get("status"))
    for item in (evidence.get("earthquake_combinations") or {}).get("checks", ()):
        add(item["check_id"], item.get("expected_count"), item.get("evaluated_count"), item.get("status"))
    for key, name, shape in (("story_drift", "Occupied-storey drift", "story_case_direction"),
                             ("r08_second_order", "Global second-order precheck", "story_direction")):
        item = evidence.get(key) or {}
        add(name, item.get("expected_" + shape + "_count"), item.get("evaluated_" + shape + "_count", 0),
            item.get("status", "HOLD"))
    b1 = (evidence.get("vs06_b1_result") or {}).get("b1_numerical") or {}
    add("B1 weak-storey comparisons", b1.get("expected_story_direction_pairs"),
        b1.get("computed_story_direction_pairs", 0), b1.get("numeric_condition", "HOLD"))
    for key, name in (("soft_story_b2", "B2 soft-storey comparisons"), ("wall_geometry", "Wall geometry")):
        item = evidence.get(key) or {}
        add(name, item.get("expected_count"), item.get("evaluated_count", 0), item.get("numeric_condition", "HOLD"))
    axial = stages.get("column_axial") or {}
    add("Column axial compression by assigned combination", axial.get("expected_member_combination_count"),
        axial.get("evaluated_member_combination_count", 0), axial.get("status", "HOLD"))
    beam_count = None if beams is None else len(beams)
    column_count = None if columns is None else len(columns)
    add("Selected beam flexure and capacity shear", beam_count, beam_counts["CONDITIONAL_DESIGN_CALCULATED"] +
        beam_counts["NUMERICAL_EXCEEDANCE"], "NUMERICAL_EXCEEDANCE" if beam_counts["NUMERICAL_EXCEEDANCE"] else
        "HOLD" if beams is None or beam_counts["HOLD"] else "CONDITIONAL_DESIGN_CALCULATED")
    states = Counter(r["status"] for r in column_rows)
    add("End-to-end column design", column_count, states["conditional"] + states["failed"],
        "NUMERICAL_EXCEEDANCE" if states["failed"] else "HOLD" if columns is None or states["hold"] else "CONDITIONAL_DESIGN_CALCULATED")
    areas = _area_population(source)
    archive_order = (stages.get("analysis_setup_reconciliation") or {}).get("archived_analysis_order") or {}
    detailing = frame_confinement(source, columns, beams, stages)
    section_table = (source.get("vs06_b1_geometry_source") or {}).get("table_reads", {})
    assignments = _inventory(section_table.get("Area Assignments - Section Properties"), "UniqueName")
    walls = None if assignments is None else {uid: row for uid, row in assignments.items() if row.get("PropType") == "Wall"}
    boundaries = wall_boundaries(source, stages, evidence, walls)
    pier_design = wall_sections(source, stages, boundaries)
    bulk = pier_design["batch"]["counts"]
    for family, key in (("Native assigned pier forces", "native_assigned_faces"),
                        ("Wall compression on concrete clear of columns", "net_area_axial_faces"),
                        ("Wall web shear with two proposed Ø12/200 curtains", "reference_web_shear_faces"),
                        ("Rough construction plane with 0.75% proposed crossing steel", "reference_friction_faces")):
        add(family, bulk["assigned_face_checks_expected"], bulk[key], "Both physical faces and each assigned combination")
    add("Directional pier bending at bottom-cut centroids", 2*bulk["pier_storeys"], bulk["directional_moments"],
        "Individual X and Y spectrum bending amplitudes checked against native combination envelopes")
    add("Wall panels with proposed reinforcement schedules", bulk["physical_walls"], bulk["scheduled_panels"],
        "Physical rectangular and multi-panel wall objects with calculated reinforcement")
    for family, population, title in (("columns", column_count, "Column confinement schedules"),
                                      ("beams", beam_count, "Beam confinement schedules on model cuts")):
        rows = detailing[family]
        evaluated = sum(r["status"] in {"SCHEDULE_CALCULATED", "NUMERICAL_EXCEEDANCE"} for r in rows)
        status = ("NUMERICAL_EXCEEDANCE" if any(r["status"] == "NUMERICAL_EXCEEDANCE" for r in rows)
                  else "SCHEDULE_CALCULATED" if population is not None and evaluated == population
                  else "PHYSICAL_FACES_OR_SELECTED_CAGE_REQUIRED")
        add(title, population, evaluated, status)
    face_count = sum(f["basis"] == "COLUMN_JOINT_AND_NATIVE_FACE_CUT" for row in detailing["beams"]
                     if "schedule" in row for f in row["faces"].values())
    add("Beam confinement ends at a connected column face", 2 * beam_count if beam_count is not None else None,
        face_count, "Column half width, native offset and selected design cut agree")
    wall_count = sum(r["status"] == "BOUNDARY_MINIMA_CALCULATED" for r in boundaries["walls"])
    add("Wall objects with two calculated pier boundary zones", areas["wall"], wall_count,
        "Constant rectangular pier detail under two model-base scenarios")
    add("Wall objects with proposed boundary hoops and crossties", areas["wall"],
        sum(r.get("cage_status") == "CONDITIONAL_TRANSVERSE_CAGE_CALCULATED" for r in boundaries["walls"]),
        "Two directions at both ends, TBDY 7.6.5.2")
    gravity_status = ("NUMERICAL_EXCEEDANCE" if pier_design["gravity_exceedances"] else "GRAVITY_CUTS_CALCULATED"
                      if pier_design["expected_gravity"] and pier_design["expected_gravity"] == pier_design["evaluated_gravity"]
                      else pier_design["source_reason"] or "SIGNED_CASE_OR_PIER_SECTION_INCOMPLETE")
    add("Pier gravity PMM and in-plane shear on rectangular stacks", pier_design["expected_gravity"],
        pier_design["evaluated_gravity"], gravity_status)
    add("Wall in-plane seismic shear upper bounds", pier_design["expected_shear_bounds"],
        pier_design["evaluated_shear_bounds"], f"{pier_design['satisfied_shear_bounds']} below both resistance limits")
    for title, evaluated, outcome in (
            ("Assigned pier axial compression against 0.35 fck Ac", "evaluated_axial",
             f"{pier_design['axial_limit_exceedances']} exceed the compression limit under native strength combinations"),
            ("Pier design moment diagrams under both base scenarios", "evaluated_height_cuts",
             "TBDY 7.6.6.1, local face demand retained"),
            ("Heightwise in-plane pier shear", "evaluated_height_shear",
             f"{pier_design['satisfied_height_shear']} satisfy the strength bound under both bases and wall types"),
            ("Pier PMM over the full assigned axial and moment intervals", "evaluated_pmm_boxes",
             f"{pier_design['satisfied_pmm_boxes']} boxes bounded inside proposed cage capacity")):
        add(title, pier_design["expected_height_cuts"], pier_design[evaluated], outcome)
    add("Pier construction joint in-plane shear friction", pier_design["expected_joints"], pier_design["evaluated_joints"],
        f"{pier_design['satisfied_joints']} satisfy the anchored rough-joint proposal")
    add("Rectangular wall dimensions and two-curtain web crossties", pier_design["expected_detail_panels"],
        pier_design["evaluated_detail_panels"], f"{pier_design['satisfied_detail_panels']} satisfy dimensions and critical web tie density")
    add("Strong-axis wall and selected beam end moment comparison", pier_design["expected_strong_wall"],
        pier_design["evaluated_strong_wall"], f"{pier_design['satisfied_strong_wall']} cover both beam rotation signs")
    add("Conditional seismic wall design on assigned physical cuts", pier_design["expected_height_cuts"],
        pier_design["conditional_seismic_sections"], f"{pier_design['conditional_piers']} complete rectangular pier stacks")
    add("Full project-qualified seismic pier design on rectangular stacks", pier_design["expected_seismic"],
        pier_design["evaluated_seismic_design"], pier_design["seismic_design_reason"])
    basement = pier_design["basement_coverage"]
    add("Multi-panel pier net-web P–M checks at native cuts", basement["assigned_cuts_expected"],
        basement["assigned_cuts_evaluated"], "Assigned wall combinations at two pier ends, concrete in columns reserved")
    add(("Basement combined membrane, two-way bending and shear by panel and combination"
         if basement["combined_membrane_checks"] else "Multi-panel wall pressure-strip bending and cracking shear"),
        basement["assigned_pressure_panel_combinations_expected"], basement["assigned_pressure_panel_combinations_evaluated"],
        (f"{basement['combined_membrane_checks']} membrane/plate and {basement['same_cage_plate_checks']} plate checks, "
         f"including {basement['independent_shell_body_reference_combinations']} panel/combinations with a reference curtain"
         if basement["combined_membrane_checks"] else "Uniform normal load on horizontal strips between column axes"))
    add("Multi-panel walls with a proposed web schedule", basement["physical_panels"], basement["scheduled_panels"],
        "Two curtains, physical vertical stations, horizontal layers and crossties")
    add("Basement bar development and joint clearance at column and wall supports", basement["physical_pressure_ends_expected"],
        basement["physical_pressure_ends_checked"],
        f"{basement['physical_pressure_ends_satisfied']} ends satisfy the proposed pressure detail; "
        f"{basement['initial_column_only_shortfalls']} initial straight layouts exceed the column depth allowance")
    add("Basement edge shear friction and normal tension", basement["assigned_pressure_end_combinations_expected"],
        basement["assigned_pressure_end_combinations_evaluated"], (f"{basement['native_edge_combinations']} native edge actions. "
         f"{basement['balanced_interior_nodal_states']}/{basement['checked_interior_nodal_states']} signed interior nodal balances"
         if basement["native_edge_combinations"] else "Perpendicular dowels under assigned normal pressure"))
    sls_bundle = (evidence or {}).get("sls_shell_inputs")
    if isinstance(sls_bundle, dict):
        sls_source = dict(source)
        for key in (
            "slab_flexure_inputs",
            "slab_serviceability_inputs",
            "beam_serviceability_inputs",
            "diaphragm_transfer_inputs",
            "mat_foundation_inputs",
        ):
            if sls_bundle.get(key) is not None and key not in sls_source:
                sls_source[key] = sls_bundle[key]
        prop_tbl = sls_bundle.get("slab_property_definitions")
        if isinstance(prop_tbl, dict):
            vs06 = dict(sls_source.get("vs06_b1_geometry_source") or {})
            reads = dict(vs06.get("table_reads") or {})
            if "Slab Property Definitions" not in reads:
                reads["Slab Property Definitions"] = prop_tbl
                vs06["table_reads"] = reads
                sls_source["vs06_b1_geometry_source"] = vs06
            col_ax = dict(sls_source.get("column_axial") or {})
            r10_src = dict(col_ax.get("r10_source") or {})
            r10_reads = dict(r10_src.get("table_reads") or {})
            if "Slab Property Definitions" not in r10_reads:
                r10_reads["Slab Property Definitions"] = prop_tbl
                r10_src["table_reads"] = r10_reads
                col_ax["r10_source"] = r10_src
                sls_source["column_axial"] = col_ax
    else:
        sls_source = source
    beam_sls = evaluate_beam_serviceability(sls_source, stages)
    beam_independent = evaluate_beam_independent_design(source, stages, beam_serviceability=beam_sls)
    covered_beams = {b["member_id"] for b in beam_independent["beams"] if b["demand_coverage"]["complete"]}
    coupling_beams = evaluate_coupling_beams(source, stages, covered_beams=covered_beams)
    c29_detail = evaluate_c29_joint_detail(source, stages, detailing, covered_beams=covered_beams)
    supports = support_dispositions(evidence.get("raft_column_inventory"), detailing, c29_detail,
                                    evidence.get("design_revisions"))
    sls_status = beam_independent["serviceability_status"]
    sls_note = (
        "SLS deflection and crack-width combinations not captured."
        if sls_status == "SLS_DEFLECTION_AND_CRACK_WIDTH_COMBINATIONS_NOT_CAPTURED"
        else f"SLS {sls_status} ({beam_sls.get('evaluated_deflection', 0)}/{beam_sls.get('expected', 0)} deflection, "
             f"{beam_sls.get('evaluated_crack', 0)}/{beam_sls.get('expected', 0)} crack)."
    )
    torsion_reason = (f"ULS {beam_independent['uls_axial_flexure_torsion_status']} "
                      f"({beam_independent['qualified_beam_count']}/{beam_independent['beam_count']} beams, "
                      f"{beam_independent['native_force_vectors_checked']} native rows consumed). "
                      f"{sls_note}")
    mat_foundation = evaluate_mat_foundation(sls_source, stages)
    mat_cp = mat_foundation.get("contact_pressure") or {}
    mat_pu = mat_foundation.get("punching") or {}
    mat_eval_count = int(mat_cp.get("evaluated_panel_count") or 0)
    if mat_eval_count > 0:
        qmax_val = mat_cp.get("service_qmax_kpa")
        qmax_txt = f"{qmax_val:.2f} kPa" if isinstance(qmax_val, (int, float)) else "—"
        mat_reason = (
            f"V34 contact {mat_eval_count}/{mat_cp.get('total_panel_count', 0)} panels "
            f"(qmax={qmax_txt}, bearing={mat_cp.get('bearing_status')}); "
            f"V35/V36 punching {mat_pu.get('evaluated_count', 0)}/{mat_pu.get('total_interfaces', 0)} interior "
            f"({mat_pu.get('held_count', 0)} held)"
        )
    else:
        mat_reason = "Soil contact and mat design required"
    for name, population, reason in (
            ("Project-approved wall reinforcement", areas["wall"], "Project reinforcement approval and anchorage detailing"),
            ("Diaphragm collectors and chords", areas["diaphragm"], "Force path and design resistance required"),
            ("Slab flexure and punching", areas["slab"], "Slab design-strip and punching calculations required"),
            ("Beam torsion and serviceability", beam_count, torsion_reason)):
        add(name, population, 0, reason)
    add("Mat contact and reinforced concrete design", areas["mat"], mat_eval_count, mat_reason)
    add("Coupling-beam design", None, coupling_beams["evaluated_count"], coupling_beams["outcome"])
    from .column_shear_audit import evaluate_rotated_column_shear_holds
    from .frame_storey_design import wall_compression_scope
    column_shear_audit = evaluate_rotated_column_shear_holds(source, stages)
    wall_scope = wall_compression_scope(frames, (pier_design.get("batch") or {}).get("rows", []))
    story_sway = evaluate_building_story_sway_index(source, stages, evidence, wall_sections=pier_design)
    spectral_policy = evaluate_spectral_demand_policy(
        stages,
        beam_independent=beam_independent,
        wall_sections=pier_design,
        column_rows=column_rows,
    )
    return {"schema": "tbdy.next.building-results.v1", "checks": checks, "column_count": column_count,
            "column_shear_audit": column_shear_audit,
            "frame_wall_compression_scope": wall_scope,
            "story_sway_index": story_sway,
            "spectral_demand_policy": spectral_policy,
            "frame_sway_bounds": {s:r["frame_sway_bound"] for s,r in frames.get("storeys",{}).items() if "frame_sway_bound" in r},
            "column_status_counts": dict(states), "columns": column_rows, "storeys": storeys,
            "beam_count": beam_count, "beam_status_counts": dict(beam_counts), "governing_beam": governing,
            "slab_thickness": slab_thickness(sls_source, archive_order),
            # Sprint 06 owners. Their G4 families stay BLOCKED until a source packet supplies demand.
            "slab_flexure": evaluate_slab_flexure(sls_source, stages),
            "slab_serviceability": evaluate_slab_serviceability(sls_source, stages),
            "beam_serviceability": beam_sls,
            "diaphragm_transfer": evaluate_building_diaphragm_transfer(sls_source, stages),
            "mat_foundation": mat_foundation,
            "area_population": areas, "frame_confinement": detailing, "wall_boundaries": boundaries,
            "wall_sections": pier_design, "coupling_beams": coupling_beams,
            "beam_independent_design": beam_independent, "c29_joint_detail": c29_detail,
            "support_dispositions": supports,
            "engineering_release": "NOT_READY"}
