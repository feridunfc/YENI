"""One building-wide wall calculation organised by physical pier, storey and face."""
from collections import defaultdict
from math import hypot, isclose, isfinite, pi, sqrt

from .basement_pier_design import _material
from .basement_pier_geometry import _column_footprints, _context, cut_web_area, panel_profile, pier_membership
from .pier_force_source import ORIGINAL, signed_vector
from .pier_height_design import joint_friction
from .pier_seismic_shear import envelope
from .column_r10_live import _materials_fck
from .wall_boundary import _catalog_proposal
from .wall_modal_balance import modal_wall_balance
from .wall_transition import transition_results
from ..wall_transition_report import transition_tables
from .wall_overturning import directional_model, pier_moments, storey_reference


def _source_cut(bound, key, static):
    rows = bound["groups"][key]
    if static:
        vec = signed_vector(rows, ORIGINAL)
        low, high = vec, vec
    else:
        bounds = envelope(rows)
        low, high = bounds["Min"], bounds["Max"]
    return {"compression_kn": max(0., -low["P"]), "tension_kn": max(0., high["P"]),
            "abs_v2_kn": max(abs(low["V2"]), abs(high["V2"])),
            "abs_v3_kn": max(abs(low["V3"]), abs(high["V3"])),
            "axial_interval_kn": [-high["P"], -low["P"]],
            "force_basis": "SIGNED_STATIC" if static else "COMPONENT_ENVELOPE"}


def _reference_friction(cut, area, material):
    # Explicit reference proposal for a roughened horizontal plane and 0.75%
    # anchored bars. Selected-cage design uses its own actual bars and design Ve.
    mat, fyk = material
    ac = area["net_m2"]*1e6
    detail = {"ach_mm2": ac, "fck_mpa": mat.fck, "fcd_mpa": mat.fcd, "fctd_mpa": .35*sqrt(mat.fck)*mat.fcd/mat.fck,
              "fyk_mpa": fyk, "fyd_mpa": mat.fyd, "steel_area_mm2": .0075*ac}
    shear = hypot(cut["abs_v2_kn"], cut["abs_v3_kn"])
    fr = joint_friction(detail, shear, cut["tension_kn"])
    return {"reference_plane_shear_kn": shear, "reference_friction": fr}


def _reference_web(cut, area, material, angle):
    """In-plane resultant check on parallel web concrete with two proposed Ø12/200 curtains."""
    if not isfinite(angle):
        raise ValueError("DIRECTIONAL_SHEAR_WEB_REQUIRES_ALIGNED_PIER")
    if isclose(angle/90, round(angle/90), abs_tol=1e-7, rel_tol=0):
        axis = "X" if round(angle/90) % 2 == 0 else "Y"
        web = area["directional_webs"][axis]
    else:
        web = (area.get("directional_webs") or {}).get("LOCAL_2")
        if not web or not isfinite(web.get("net_m2", 0.0)) or web["net_m2"] <= 0.0:
            raise ValueError("DIRECTIONAL_SHEAR_WEB_REQUIRES_ALIGNED_PIER")
        axis = f"LOCAL_2({round(angle, 2)}deg)"
    mat, _ = material
    ac = web["net_m2"]*1e6
    rho = 2*(pi*12**2/4)/(200*web["maximum_thickness_m"]*1000)
    vr = ac*(.65*.35*sqrt(mat.fck)*mat.fcd/mat.fck + rho*mat.fyd)/1000
    solid, coupled = (.85*ac*sqrt(mat.fck)/1000, .65*ac*sqrt(mat.fck)/1000)
    return {"axis": axis, "web_area_m2": web["net_m2"], "rho_h": rho, "vr_kn": vr,
            "solid_limit_kn": solid, "coupled_limit_kn": coupled,
            "source_v2_ratio": cut["abs_v2_kn"]/min(vr, solid, coupled)}


def _governing(rows, field, nested=None):
    values = []
    for row in rows:
        value = (row.get(nested) or {}).get(field) if nested else row.get(field)
        if isinstance(value, (int,float)) and isfinite(value):
            values.append((value, row))
    if not values:
        return None
    maximum, row = max(values, key=lambda item: item[0])
    return {"ratio": maximum, "combination": row.get("combination"), "face": row.get("face"), "evaluated": len(values)}


def _design_summary(row, sections, basement):
    pier, story = row["pier"], row["story"]
    rect = next((r for r in sections["piers"] if r["pier"] == pier), {})
    cuts = [r for r in rect.get("seismic_sections", []) if r["story"] == story]
    joints = [r for r in rect.get("construction_joints", []) if r["story"] == story]
    connections = [r for r in rect.get("strong_wall_connections", []) if r["story"] == story]
    panels = [r for r in rect.get("panel_details", []) if r["story"] == story]
    out = {"axial": _governing(cuts, "axial_ratio"), "shear": _governing(cuts, "shear_upper_ratio"),
           "horizontal_joint": _governing(joints, "upper_utilization"), "pmm": _governing(cuts, "upper_utilization", "pmm"),
           "wall_beam": _governing(connections, "upper_utilization"), "scheduled_panels": sum(
               p.get("web_crossties",{}).get("status") == "WEB_CROSSTIES_CALCULATED" and
               p.get("dimensions",{}).get("status") == "DIMENSIONS_SATISFIED" for p in panels),
           "conditional_faces": sum(r.get("chain_status") == "CONDITIONAL_SECTION_DESIGN" for r in cuts),
           "expected_faces": len(cuts), "panel_count": len(row["members"])}
    if basement:
        from .basement_pier_design import pressure_ends
        webs = basement.get("geometry", {}).get("panels", [])
        out.update(pmm=_governing([r for r in basement["cuts"] if r["role"] == "WALL_STRENGTH"], "pmm_upper"),
                   scheduled_panels=sum(p.get("schedule_status") == "PRESSURE_PANEL_SCHEDULE_QUALIFIED" for p in webs),
                   pressure_ends_checked=sum(len(pressure_ends(p)) for p in webs),
                   pressure_ends_satisfied=sum(e["status"] == "CONDITIONAL_PRESSURE_END_DESIGN" for p in webs
                       for e in pressure_ends(p).values()))
        out["reason"] = basement.get("reason") or next((p["reason"] for p in webs if p.get("reason")), None) or ("SHELL_BENDING_AND_INTERFACE_NORMAL_ACTION_REQUIRED" if webs and out["scheduled_panels"] < len(webs) else "MULTIPANEL_IN_PLANE_SHEAR_DISTRIBUTION_AND_HORIZONTAL_JOINT_DETAIL_REQUIRED")
    elif not cuts:
        out["reason"] = row.get("reason") or "PIER_SECTION_AND_CAGE_REQUIRED"
    elif out["conditional_faces"] < len(cuts):
        out["reason"] = next((r.get("reason") or ", ".join(r.get("open_section_checks",[]))
                              for r in cuts if r.get("chain_status") != "CONDITIONAL_SECTION_DESIGN"), None) or "SECTION_CHAIN_INCOMPLETE"
    return out


def _cut_rows(row, face, combos, bound, area, fck, material, angle):
    rows = []
    for name, role in combos.items():
        rec = {"face": face, "combination": name, "role": role}
        rows.append(rec)
        try:
            rec.update(_source_cut(bound, (row["pier"], row["story"], face, name), role == "ASSIGNED_STATIC"))
            if area and fck and isfinite(fck) and fck > 0:
                limit = .35 * area["net_m2"] * fck * 1000
                rec.update(axial_limit_kn=limit, axial_ratio=rec["compression_kn"]/limit)
            if area and material:
                rec.update(_reference_friction(rec, area, material))
                rec["reference_web"] = _reference_web(rec, area, material, angle)
        except (KeyError, TypeError, ValueError) as exc:
            rec["reason"] = str(exc)
    return rows


def wall_batch(source, stages, boundaries, sections, bound, scope):
    """Preserve the physical population even when inputs for individual checks are missing."""
    physical = defaultdict(list)
    for wall in boundaries["walls"]:
        physical[wall.get("pier"), wall["story"], None if wall.get("pier") else wall["member_id"]].append(wall)
    combos = {k: "ASSIGNED_STATIC" for k in scope["native_static"]}
    combos.update({k: "ASSIGNED_SEISMIC" for k in scope["native_seismic"]})
    combos.update({k: "ASSIGNED_OTHER" for k in scope["other"] if k not in combos})
    for c in scope["controls"].values():
        if c.get("combination"):
            combos.setdefault(c["combination"], "AMPLIFIED_CONTROL")
    groups = {(p["pier"], p["story"]): p for p in sections["basement_piers"]}
    transfer_scheduled = {tp["member"] for p in sections["basement_piers"]
                          for tp in (p.get("geometry") or {}).get("transfer_panels", ())
                          if tp.get("schedule_status") == "PRESSURE_PANEL_SCHEDULE_QUALIFIED"}
    try:
        context = _context(source)
    except (KeyError, ValueError, TypeError):
        context = None
    try:
        model = directional_model(source, scope)
        model_reason = None
    except (KeyError, ValueError, TypeError) as exc:
        model, model_reason = None, str(exc)
    strengths = _materials_fck(stages.get("extra"))
    rows = []
    for (pier, story, _), walls in sorted(physical.items(), key=lambda kv: tuple(str(v or "~") for v in kv[0])):
        ids = sorted(w["member_id"] for w in walls)
        row = {"pier": pier, "story": story, "members": ids, "wall_labels": [w.get("label") for w in walls],
               "faces": {}, "cuts": [], "overturning": {}}
        rows.append(row)
        if context is not None:
            try:
                columns, _ = _column_footprints(context, story, allow_oblique=True)
                row["physical_profile"] = panel_profile(context, columns, ids, material_strengths=strengths, allow_oblique=True)
            except (KeyError, ValueError, TypeError) as exc:
                row["profile_reason"] = str(exc)
        try:
            if not pier:
                raise ValueError("PIER_ASSIGNMENT_REQUIRED")
            if bound.get("kind") != ORIGINAL:
                raise ValueError(sections.get("source_reason") or "ORIGINAL_PIER_TABLES_REQUIRED")
            native = pier_membership(bound, pier, story, ids)
        except (KeyError, TypeError, ValueError) as exc:
            row["reason"] = str(exc)
            row["design"] = _design_summary(row, sections, groups.get((pier,story)))
            if not pier and transfer_scheduled:
                row["design"]["scheduled_panels"] = sum(m in transfer_scheduled for m in ids)
            continue
        try:
            if context is None:
                raise ValueError("PHYSICAL_WALL_FOOTPRINT_SOURCE_REQUIRED")
            columns, _ = _column_footprints(context, story, allow_oblique=True)
            for face in ("Bottom","Top"):
                row["faces"][face] = cut_web_area(context, columns, native, ids, face, material_strengths=strengths, allow_oblique=True)
        except (KeyError, TypeError, ValueError) as exc:
            row["area_reason"] = str(exc)
        try:
            mat, _ = _material(source, stages, native["Material"])
            material = mat, _catalog_proposal(source)["fywk_mpa"]
        except (KeyError, TypeError, ValueError) as exc:
            material = None
            row["material_reason"] = str(exc)
        try:
            row["transitions"] = transition_results(source, context, row, bound, scope, strengths.get(native["Material"]),
                                                   column_sections=(stages.get("column_pmm") or {}).get("members", ()), stages=stages)
        except (KeyError, TypeError, ValueError) as exc:
            row["transition_reason"] = str(exc)
        for face in ("Bottom", "Top"):
            row["cuts"].extend(_cut_rows(row, face, combos, bound, row["faces"].get(face), strengths.get(native["Material"]),
                                       material, float(native["AxisAngle"])))
        try:
            if not model:
                raise ValueError(model_reason)
            row["overturning"] = pier_moments(model, bound["groups"], pier, story, native)
        except (KeyError, TypeError, ValueError) as exc:
            row["overturning_reason"] = str(exc)
        row["native_bottom_z_m"] = float(native["CGBotZ"])
        row["design"] = _design_summary(row, sections, groups.get((pier,story)))
        assigned_rows = [c for c in row["cuts"] if c["role"].startswith("ASSIGNED_")]
        row["assigned"] = {"axial": _governing(assigned_rows, "axial_ratio"),
                           "web": _governing(assigned_rows, "source_v2_ratio", "reference_web"),
                           "friction": _governing(assigned_rows, "upper_utilization", "reference_friction")}
    modal = modal_wall_balance(source, stages, bound)
    signed_levels = {r["story"] for r in modal["storeys"] if r["directions"]}
    basement_reference = modal.get("basement_reference") or {}
    references = []
    for story in sorted({r["story"] for r in rows}):
        at_level = [r for r in rows if r["story"] == story]
        for direction in ("X","Y"):
            moments = [r["overturning"][direction] for r in at_level if direction in r["overturning"]]
            ref = {"story": story, "direction": direction, "expected_groups": len(at_level), "evaluated_groups": len(moments)}
            references.append(ref)
            if not moments:
                ref["reason"] = model_reason or "DIRECTIONAL_PIER_MOMENTS_REQUIRED"
                continue
            ref["case"] = moments[0]["case"]
            try:
                ref["storey_moment_knm"] = storey_reference(source, story, direction, ref["case"])
            except (KeyError, TypeError, ValueError) as exc:
                ref["reason"] = str(exc)
            ref["project_status"] = "HOLD"
            ref["project_reason"] = ("PROJECT_BASE_COUPLING_AND_DESIGN_SPECTRUM_BASIS_REQUIRED" if story in signed_levels
                                     else "PROJECT_BASE_WALL_POPULATION_COUPLING_AND_MODAL_WALL_TOTAL_REQUIRED")
            if story in signed_levels and "design_base_m" in basement_reference:
                cut = next(r for r in modal["storeys"] if r["story"] == story)
                ref["at_design_base"] = cut["cut_z_m"] == basement_reference["design_base_m"]
                ref["project_reason"] = ("WALL_COUPLING_AND_DESIGN_SPECTRUM_BASIS_REQUIRED" if ref["at_design_base"]
                                         else "CUT_ABOVE_DESIGN_BASE")
            elif story in signed_levels and basement_reference.get("period_status") == "SATISFIED":
                ref["project_reason"] = "ENCLOSURE_COUPLING_AND_DESIGN_SPECTRUM_BASIS_REQUIRED"
    named = [r for r in rows if r["pier"]]
    assigned = [c for r in named for c in r["cuts"] if c["role"].startswith("ASSIGNED_")]
    design = [r["design"] for r in named]
    counts = {"physical_walls": len(boundaries["walls"]), "pier_storeys": len(named), "unassigned_walls": len(rows)-len(named),
              "assigned_combinations": sum(role.startswith("ASSIGNED_") for role in combos.values()),
              "assigned_face_checks_expected": len(named)*2*sum(role.startswith("ASSIGNED_") for role in combos.values()),
              "native_assigned_faces": sum("compression_kn" in c for c in assigned),
              "net_area_axial_faces": sum("axial_ratio" in c for c in assigned),
              "net_area_axial_exceedances": sum(c.get("axial_ratio", 0) > 1 for c in assigned),
              "reference_friction_faces": sum("reference_friction" in c for c in assigned),
              "reference_friction_inconclusive": sum(c["reference_friction"]["status"] != "ROUGH_JOINT_BOUND_SATISFIED"
                                                     for c in assigned if "reference_friction" in c),
              "reference_web_shear_faces": sum("reference_web" in c for c in assigned),
              "reference_web_shear_over_limit": sum(c["reference_web"]["source_v2_ratio"] > 1
                                                    for c in assigned if "reference_web" in c),
              "directional_moments": sum(len(r["overturning"]) for r in named),
              "balanced_signed_modes": sum(r["modes_balanced"] for r in modal["storeys"]),
              "modal_storey_directions": sum(len(r["directions"]) for r in modal["storeys"]),
              "basement_period_directions": basement_reference.get("evaluated_directions", 0),
              "design_axial_storeys": sum(d["axial"] is not None for d in design),
              "design_shear_storeys": sum(d["shear"] is not None for d in design),
              "design_friction_storeys": sum(d["horizontal_joint"] is not None for d in design),
              "design_pmm_storeys": sum(d["pmm"] is not None for d in design),
              "scheduled_panels": sum(r["design"]["scheduled_panels"] for r in rows),
              "complete_rectangular_stacks": sections["conditional_piers"]}
    transitions = [t for row in rows for t in row.get("transitions", ())]
    counts.update(transition_planes_expected=sum(max(0,len(r.get("physical_profile",{}).get("bands",()))-1) for r in rows),
                  transition_planes_evaluated=len(transitions),
                  transition_section_limits=sum("axial_limit_kn" in s for t in transitions for s in t["sections"]),
                  transition_signed_frame_combinations=sum("above_minus_below" in c for t in transitions for j in t["jambs"]
                                                           for c in j.get("combinations", ())),
                  transition_seismic_frame_bounds=sum("minimum" in c for t in transitions for j in t["jambs"]
                                                      for c in j.get("seismic_bounds", ())),
                  transition_native_shell_sections=sum(len(t["shell_actions"]["sections"]) for t in transitions),
                  transition_recovered_shell_sections=sum(len(t["shell_actions"]["recovered"]) for t in transitions),
                  transition_field_controls_within_tolerance=sum(t["shell_actions"].get("field_control_within_tolerance", 0) for t in transitions),
                  transition_native_opening_edges=sum("opening_edge_kn_knm" in p for t in transitions for p in t["shell_actions"]["panel_zones"]),
                  transition_panel_balances=sum(p.get("balanced") is True for t in transitions for p in t["shell_actions"]["panel_zones"]),
                  transition_native_panel_transfers=sum(len(t["shell_actions"]["panel_zones"]) for t in transitions))
    return {"schema": "tbdy.next.wall-batch.v1", "counts": counts, "rows": rows, "overturning_storeys": references,
            "modal_base": modal, "transition_tables": transition_tables(rows, sections["basement_piers"]),
            "combinations": combos, "reference_web": {"curtains": 2, "horizontal_diameter_mm": 12, "pitch_mm": 200},
            "reference_joint": {"vertical_steel_ratio": .0075, "mu": 1.,
             "assumptions": "Anchored perpendicular bars, roughness at least 5 mm, zero compression credit, net direct tension reserved."},
            "source_model_sha256": bound.get("model_sha256"), "solution_reference": bound.get("solution_reference")}


def summarize_wall_qualification_gaps(batch, *, wall_sections=None):
    """Preserve exact wall denominator and group non-full-qualified blockers."""
    from collections import Counter

    ws_obj = wall_sections
    batch_obj = batch
    if ws_obj is None and isinstance(batch, dict) and "piers" in batch and "batch" in batch:
        ws_obj = batch
        batch_obj = batch.get("batch") or {}

    rows = list((batch_obj or {}).get("rows") or ())
    component_ok = 0
    conditional_design = 0
    full_qualified = 0
    blockers = Counter()
    for row in rows:
        design = row.get("design") or {}
        if row.get("component_status") == "OK" or design.get("axial") or design.get("shear"):
            component_ok += 1
        exp_faces = design.get("expected_faces") or 0
        cond_faces = design.get("conditional_faces") or 0
        is_cond = bool(exp_faces and cond_faces == exp_faces)
        if is_cond:
            conditional_design += 1
        if design.get("qualification_status") == "FULL_QUALIFIED":
            full_qualified += 1
        else:
            reason = design.get("reason") or row.get("reason") or "QUALIFICATION_INCOMPLETE"
            blockers[str(reason)] += 1
    out = {
        "schema": "tbdy.next.wall-qualification-gap-summary.v1",
        "total_rows": len(rows),
        "component_ok_count": component_ok,
        "conditional_design_count": conditional_design,
        "full_qualified_count": full_qualified,
        "blocker_counts": dict(sorted(blockers.items())),
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }
    if isinstance(ws_obj, dict):
        piers = ws_obj.get("piers") or ()
        out["section_metrics"] = {
            "expected_seismic": int(ws_obj.get("expected_seismic") or 0),
            "conditional_seismic_sections": int(ws_obj.get("conditional_seismic_sections") or 0),
            "conditional_piers": int(ws_obj.get("conditional_piers") or 0),
            "expected_piers": len(piers),
            "expected_strong_wall": int(ws_obj.get("expected_strong_wall") or 0),
            "evaluated_strong_wall": int(ws_obj.get("evaluated_strong_wall") or 0),
            "satisfied_strong_wall": int(ws_obj.get("satisfied_strong_wall") or 0),
            "axial_limit_exceedances": int(ws_obj.get("axial_limit_exceedances") or 0),
            "satisfied_sections": int(ws_obj.get("satisfied_sections") or 0),
        }
    return out
