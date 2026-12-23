"""Standalone HTML table projections for walls, piers, joints, and confinement.

Extracted from ``reporting.py``; pure read-only presentation with zero recalculation.
"""
from __future__ import annotations

from typing import Any, Mapping

from .engineering.basement_pier_design import pressure_ends
from .reporting_html_primitives import _table, _val


def _joint_shear_tables(r10, c29_detail=None):
    if not isinstance(r10, Mapping):
        return {}
    members = r10.get("per_member")
    ends_src = ([e for m in members.values() if isinstance(m, Mapping) for e in (m.get("member_joint_ends") or ())]
                if isinstance(members, Mapping) else list(r10.get("member_joint_ends") or ()))
    beam_ends = [e for e in ends_src if isinstance(e, Mapping) and e.get("status") == "JOINT_GEOMETRIC_REFERENCES_CALCULATED"]
    if not beam_ends:
        return {}
    beam_ends.sort(key=lambda e: (
        str(e.get("story") or ""),
        str(e.get("label") or ""),
        int(e["member_id"]) if str(e.get("member_id", "")).isdigit() else str(e.get("member_id") or ""),
        str(e.get("end") or ""),
    ))
    c29_open = {
        str(j["joint_id"])
        for j in ((c29_detail or {}).get("joints") or ())
        if isinstance(j, Mapping) and j.get("joint_id") and (
            not j.get("registered_3d_collision_free")
            or (j.get("fabrication_trial") or {}).get("outstanding")
        )
    }
    confinement_rows, shear_rows = [], []
    proven_ends = wall_ends = narrow_ends = enclosed_ends = 0
    proven_complete_axes = proven_axes = wall_axes = 0
    for end in beam_ends:
        col_tag = (f"{end['label']} / {end['member_id']} · {end['end']}"
                   if end.get("label") else f"{end['member_id']} · {end['end']}")
        pt_id = str(end.get("point_id") or "—")
        faces = end.get("faces") or {}
        face_list = [f"{face}: {info['frame_id']}/{info['native_end']} ({info['beam_width_mm']:.0f})"
                     for face in ("2+", "2-", "3+", "3-")
                     for info in (faces.get(face),) if isinstance(info, Mapping)]
        gaps = []
        if end.get("missing_faces"):
            gaps.append("missing " + ", ".join(end["missing_faces"]))
        if end.get("narrow_faces"):
            narrow_ends += 1
            gaps.append("narrow " + ", ".join(end["narrow_faces"]))
        enclosure = end.get("enclosure_scenario") or "—"
        if enclosure == "ENCLOSED":
            enclosed_ends += 1
        gamma = "1.7" if enclosure == "ENCLOSED" else ("1.0" if enclosure == "UNENCLOSED" else "—")
        enclosure_cell = f"{enclosure} ({gamma})"
        end_axes = [a for a in (end.get("axes") or ()) if isinstance(a.get("calculation"), Mapping)]
        first_calc = end_axes[0]["calculation"] if end_axes else {}
        col_dims = (f"{first_calc['b_mm']:.0f} × {first_calc['h_mm']:.0f}"
                    if first_calc.get("b_mm") is not None and first_calc.get("h_mm") is not None else "—")
        geom_hold = end.get("geometry_hold")
        end_proven = bool(end_axes) and all(a["calculation"].get("physical_geometry_proven") is True for a in end_axes)
        if geom_hold == "WALL_PANEL_AT_JOINT":
            wall_ends += 1
            basis_cell = "Hold · wall panel at joint"
        elif end_proven:
            proven_ends += 1
            basis_cell = "Proven (.e2k centered faces)"
        else:
            basis_cell = "Assumed centered sections"
        confinement_rows.append([str(end.get("story") or "—"), col_tag, pt_id, col_dims,
                                 ", ".join(face_list) or "—", "; ".join(gaps) or "None (4 faces ≥ 0.75b)",
                                 enclosure_cell, basis_cell])
        for axis_entry in end_axes:
            axis = str(axis_entry.get("axis") or "—")
            calc = axis_entry["calculation"]
            sh = axis_entry.get("joint_shear_ve") or {}
            digit = axis[-1] if axis in ("V2", "V3") else ""
            axis_beams = [f"{f}: {faces[f]['frame_id']}/{faces[f]['native_end']}"
                          for f in (f"{digit}+", f"{digit}-") if isinstance(faces.get(f), Mapping)]
            proven = calc.get("physical_geometry_proven") is True
            if geom_hold == "WALL_PANEL_AT_JOINT":
                wall_axes += 1
                face_cell = "Hold · wall panel"
            elif proven:
                proven_axes += 1
                face_cell = "Proven (.e2k)"
            else:
                face_cell = "Assumed centered"
            bj_h = f"{calc['bj_mm']:.1f} × {calc['h_mm']:.1f}"
            sway = (f"{sh['sway_a_ve_kn']:.3f} / {sh['sway_b_ve_kn']:.3f}"
                    if sh.get("sway_a_ve_kn") is not None and sh.get("sway_b_ve_kn") is not None else "—")
            vkol = sh.get("v_kol_used_kn")
            scope_ok = sh.get("column_shear_scope_complete") is True
            exp_n = len(sh.get("expected_seismic_combinations") or ())
            miss_n = len(sh.get("missing_column_shear_combinations") or ())
            vkol_tag = (f"Roof ({exp_n}/{exp_n})"
                        if sh.get("v_kol_basis") == "ROOF_JOINT_NO_UPPER_COLUMN_VKOL_ZERO"
                        else f"Signed ({exp_n - miss_n}/{exp_n})" if scope_ok
                        else f"Vkol=0 bound ({exp_n - miss_n}/{exp_n} signed)")
            vkol_cell = f"{vkol:.3f} · {vkol_tag}" if vkol is not None else "—"
            ve = sh.get("governing_ve_kn")
            vmax = sh.get("geometric_limit_kn", calc.get("geometric_limit_kn"))
            util = sh.get("utilization")
            within = sh.get("within_geometric_limit")
            if proven and ve is not None and vmax is not None and scope_ok:
                proven_complete_axes += 1
            holds = []
            if geom_hold == "WALL_PANEL_AT_JOINT":
                holds.append("wall panel at joint")
            elif not proven:
                holds.append("face offsets unverified")
            if ve is None:
                holds.append("joint shear Ve unrecorded")
            elif not scope_ok:
                holds.append("signed column Vkol open")
            if pt_id in c29_open:
                holds.append("C29 bar-clash hold")
            if ve is not None and within is False:
                decision = "Exceeds Vmax" + (" · " + "; ".join(holds) if holds else "")
            elif ve is not None and not holds:
                decision = "Within Vmax · proven geometry & Vkol"
            elif ve is not None:
                decision = "Within Vmax (screening) · " + "; ".join(holds)
            else:
                decision = "Hold · " + ("; ".join(holds) or "inputs unavailable")
            shear_rows.append([str(end.get("story") or "—"), col_tag, f"{pt_id} · {axis}",
                               ", ".join(axis_beams) or "—", enclosure_cell, bj_h, face_cell,
                               sway, vkol_cell,
                               f"{ve:.3f}" if ve is not None else "—",
                               f"{vmax:.3f}" if vmax is not None else "—",
                               f"{100.0 * util:.2f}" if util is not None else "—",
                               decision])
    conf_summary = (f"{proven_ends} geometry-proven / {len(confinement_rows)} beam-connected column ends "
                    f"({enclosed_ends} enclosed, {len(confinement_rows) - enclosed_ends} unenclosed, "
                    f"{narrow_ends} with narrow faces, {wall_ends} wall-coupled holds).")
    shear_summary = (f"{proven_complete_axes} proven geometry & Vkol / {len(shear_rows)} joint-axis checks "
                     f"({proven_axes} geometry-proven, {wall_axes} wall-coupled holds).")
    return {
        "joint_confinement_table": {
            "title": "6.1 · Beam–column joint confinement and effective width",
            "headers": ["Storey", "Column / ID · end", "Joint", "Column b × h (mm)",
                        "Incident beams (face: ID/end bw mm)", "Missing / narrow faces",
                        "Enclosure (γj)", "Geometry basis"],
            "rows": confinement_rows,
            "status": conf_summary,
            "note": (conf_summary + " TBDY 2018 §§7.5.1–7.5.2.2, Fig. 7.10. Enclosed joints (γj = 1.7) require "
                     "beams framing into all four column faces with bw ≥ 0.75 b; all other joints take γj = 1.0. "
                     "Standalone centered joints verify offset-free cardinal points in the reconciled .e2k export; "
                     "wall-coupled joints remain separate holds."),
        },
        "joint_shear_table": {
            "title": "6.2 / 6.3 · Beam–column joint shear demand Ve and limit Vmax",
            "headers": ["Storey", "Column / ID · end", "Joint · axis", "Incident beams", "Enclosure (γj)",
                        "bj × h (mm)", "Face geometry", "Sway A / B Ve (kN)", "Vkol (kN) · basis",
                        "Governing Ve (kN)", "Vmax (kN)", "Ve / Vmax (%)", "Decision"],
            "rows": shear_rows,
            "status": shear_summary,
            "note": (shear_summary + " TBDY 2018 §§7.5.2.1–7.5.2.2, Eqs. 7.11–7.13. Ve = 1.25 fyk (As1 + As2) − Vkol "
                     "against Vmax = γj bj h √fck. Roof joints resolve Vkol = 0 across all assigned seismic cases; "
                     "interior joints without signed seismic column cuts retain the conservative Vkol = 0 screening "
                     "bound. Anchorage and transverse ties (§7.5.2.3) remain separate checks. NOT_PROVEN."),
        },
    }


def _wall_capacity_shear_table(building):
    if not isinstance(building, Mapping):
        return {}
    walls = building.get("wall_sections") or {}
    boundaries = building.get("wall_boundaries") or {}
    piers = walls.get("piers") or ()
    batch_rows = (walls.get("batch") or {}).get("rows") or ()
    wall_items = boundaries.get("walls") or ()
    if not piers and not batch_rows and not wall_items:
        return {}

    branch_labels = {
        "ALTERNATIVE_D_LIMIT": "Alt. D-limit",
        "PRIMARY_EQ_7_16": "Primary Eq. 7.16",
        "SQUAT_WALL_VE_EQUALS_VD": "Squat Ve = Vd",
        "INTERVAL_STRADDLES_D_LIMIT_UPPER_BOUND": "Alt. D-limit (upper bound)",
    }
    rows = []
    evaluated_rows = satisfied_rows = hold_rows = 0
    rect_members = set()

    for pier in piers:
        pier_name = str(pier.get("pier") or "—")
        for mid in pier.get("members") or ():
            rect_members.add(mid)
        detail = pier.get("reinforcement") or {}
        vr_kn = detail.get("vr_kn")
        vmax_s = detail.get("solid_strut_limit_kn")
        vmax_c = detail.get("coupled_strut_limit_kn")
        vr_cell = f"{vr_kn:.3f}" if isinstance(vr_kn, (int, float)) else "—"
        vmax_cell = (
            f"{vmax_s:.3f} / {vmax_c:.3f}"
            if isinstance(vmax_s, (int, float)) and isinstance(vmax_c, (int, float))
            else "—"
        )
        sections = list(pier.get("seismic_sections") or ())
        if not sections:
            hold_reason = walls.get("source_reason") or pier.get("cage_reason") or "pier section forces unavailable"
            for mid in pier.get("members") or ("—",):
                hold_rows += 1
                rows.append([
                    pier_name, str(mid), "—", "—", "—", "—", "—", "—", "—", "—",
                    vr_cell, vmax_cell, "—", f"Hold · {hold_reason}",
                ])
            continue

        member_order = {m: idx for idx, m in enumerate(reversed(pier.get("members") or ()))}
        sections.sort(key=lambda r: (
            r.get("z_m") if isinstance(r.get("z_m"), (int, float)) else float("inf"),
            member_order.get(r.get("member"), 999),
            0 if r.get("face") == "Bottom" else 1,
            str(r.get("combination") or ""),
        ))
        for cut in sections:
            z_val = cut.get("z_m")
            z_txt = f" ({z_val:+.2f} m)" if isinstance(z_val, (int, float)) else ""
            cut_cell = f"{cut.get('story') or '—'} · {cut.get('member') or '—'} · {cut.get('face') or '—'}{z_txt}"
            combo = str(cut.get("combination") or "—")
            cap = cut.get("capacity_shear") or {}
            hbs = cap.get("height_branches") or {}
            if cap.get("status") in {
                "CAPACITY_SHEAR_SATISFIED",
                "EXCEEDS_WEB_SHEAR_RESISTANCE",
                "EXCEEDS_SECTION_UPPER_LIMIT",
            } and hbs:
                evaluated_rows += 1
                if cap["status"] == "CAPACITY_SHEAR_SATISFIED":
                    satisfied_rows += 1
                bkey = (
                    "LOWEST_MODELLED_WALL_BASE"
                    if isinstance(z_val, (int, float)) and z_val < 0.0 and "LOWEST_MODELLED_WALL_BASE" in hbs
                    else cap.get("governing_base_scenario") or next(iter(hbs))
                )
                hb = hbs[bkey]
                sb = hb["branches"]["solid"]
                cb = hb["branches"]["coupled"]
                solid_lim = max(b["branches"]["solid"]["ve_limit_height_kn"] for b in hbs.values())
                coupled_lim = max(b["branches"]["coupled"]["ve_limit_height_kn"] for b in hbs.values())
                solid_ve = max(b["branches"]["solid"]["ve_height_kn"] for b in hbs.values())
                coupled_ve = max(b["branches"]["coupled"]["ve_height_kn"] for b in hbs.values())
                solid_vr_r = max(b["branches"]["solid"]["ve_over_vr"] for b in hbs.values())
                coupled_vr_r = max(b["branches"]["coupled"]["ve_over_vr"] for b in hbs.values())
                solid_vm_r = max(b["branches"]["solid"]["ve_over_ve_max"] for b in hbs.values())
                coupled_vm_r = max(b["branches"]["coupled"]["ve_over_ve_max"] for b in hbs.values())
                b_codes = {
                    b["branches"][kd]["governing_branch_local"]
                    for b in hbs.values()
                    for kd in ("solid", "coupled")
                }
                if len(b_codes) == 1:
                    branch_txt = branch_labels.get(next(iter(b_codes)), next(iter(b_codes)))
                else:
                    branch_txt = " / ".join(branch_labels.get(c, c) for c in sorted(b_codes))
                base_cell = f"{hb['base_member']} Bot ({hb['base_z_m']:+.2f} m) · {hb['hw_over_lw']:.2f} · {hb['beta_v']:.1f}"
                nd_cell = f"[{hb['nd_interval_kn'][0]:.2f}, {hb['nd_interval_kn'][1]:.2f}]"
                mp_md_cell = (
                    f"[{hb['mp_interval_knm'][0]:.2f}, {hb['mp_interval_knm'][1]:.2f}] / "
                    f"{hb['md_raw_knm']:.2f} ({hb['moment_ratio_interval'][0]:.2f}–{hb['moment_ratio_interval'][1]:.2f})"
                )
                vd_cell = f"{cap['vd_raw_kn']:.3f}"
                ve_prime_cell = f"{sb['ve_prime_interval_kn'][0]:.3f}–{sb['ve_prime_interval_kn'][1]:.3f}"
                lim_cell = f"{solid_lim:.3f} / {coupled_lim:.3f}"
                sel_cell = f"{solid_ve:.3f} / {coupled_ve:.3f} · {branch_txt}"
                ratio_cell = (
                    f"{100.0 * solid_vr_r:.2f}/{100.0 * coupled_vr_r:.2f}% · "
                    f"{100.0 * solid_vm_r:.2f}/{100.0 * coupled_vm_r:.2f}%"
                )
                if cap.get("within_vr") and cap.get("within_ve_max"):
                    decision = f"Within Vr & Ve,max · {branch_txt} (envelope ordinates)"
                elif not cap.get("within_ve_max"):
                    decision = f"Exceeds Ve,max · {branch_txt}"
                else:
                    decision = f"Exceeds Vr (within Ve,max) · {branch_txt}"
                rows.append([
                    pier_name, cut_cell, combo, base_cell, nd_cell, mp_md_cell,
                    vd_cell, ve_prime_cell, lim_cell, sel_cell,
                    f"{sb['vr_kn']:.3f}", f"{sb['ve_max_kn']:.3f} / {cb['ve_max_kn']:.3f}",
                    ratio_cell, decision,
                ])
            else:
                hold_rows += 1
                hold_reason = cap.get("reason") or cut.get("reason") or walls.get("source_reason") or "inputs unavailable"
                rows.append([
                    pier_name, cut_cell, combo, "—", "—", "—", "—", "—", "—", "—",
                    vr_cell, vmax_cell, "—", f"Hold · {hold_reason}",
                ])

    if batch_rows:
        for group in batch_rows:
            members = group.get("members") or ()
            if group.get("pier") and any(m in rect_members for m in members):
                continue
            hold_rows += 1
            p_label = str(group.get("pier") or "Unassigned")
            cut_cell = f"{group.get('story') or '—'} · {', '.join(str(m) for m in members) or '—'}"
            if group.get("pier"):
                decision = "Hold · multi-panel basement pier (net-web/shell checks in 7.11 & 7.22)"
            else:
                decision = f"Hold · unassigned wall panel ({group.get('reason') or 'pier assignment required'})"
            rows.append([
                p_label, cut_cell, "—", "—", "—", "—", "—", "—", "—", "—", "—", "—", "—", decision,
            ])
    else:
        for item in wall_items:
            if item.get("member_id") in rect_members:
                continue
            hold_rows += 1
            p_label = str(item.get("pier") or "Unassigned")
            cut_cell = f"{item.get('story') or '—'} · {item.get('member_id') or '—'}"
            reason = item.get("reason") or item.get("status") or "pier stack and forces required"
            rows.append([
                p_label, cut_cell, "—", "—", "—", "—", "—", "—", "—", "—", "—", "—", "—", f"Hold · {reason}",
            ])

    if not rows:
        return {}
    exp_cuts = walls.get("expected_capacity_shear") or 0
    summary = (
        f"{satisfied_rows} satisfied / {evaluated_rows} evaluated rectangular pier cuts "
        f"(expected {exp_cuts}; {hold_rows} separate multi-panel or unassigned wall hold rows)."
    )
    return {
        "wall_capacity_shear_table": {
            "title": "7.4 · Wall capacity shear and resistance (TBDY Eqs. 7.16–7.18)",
            "headers": [
                "Pier", "Storey · Wall · Face", "Combination", "Base · Hw/lw · βv",
                "Base Nd (kN)", "(Mp)t / (Md)t (kN·m · ratio)", "Raw Vd (kN)",
                "Eq. 7.16 Ve' (kN)", "1.2D / 1.4D Ve,lim (kN)", "Selected Ve (kN) · branch",
                "Web Vr (kN)", "Ve,max solid / coupled (kN)", "Ve / Vr · Ve / Ve,max (%)", "Decision",
            ],
            "rows": rows,
            "status": summary,
            "note": (
                summary + " TBDY 2018 §§7.6.6.3 & 7.6.7.1, Eqs. 7.16–7.18, Fig. 7.12c. "
                "Hardened base plastic moment (Mp)t uses fck and 1.25 fyk over the base compression interval; "
                "primary candidate Ve' = βv ((Mp)t / (Md)t) Vd is compared against the 1.2D (solid) and 1.4D (coupled) "
                "limits under both modelled-base (-5.15 m) and rigid-basement (0.00 m) scenarios, then checked "
                "separately against web Vr (Eq. 7.17) and section upper limit Ve,max (Eq. 7.18: 0.85 / 0.65 Ach √fck). "
                "Native response-spectrum combinations supply component envelope ordinates; multi-panel basement piers "
                "and unassigned wall panels remain explicit separate holds. NOT_PROVEN."
            ),
        },
    }




def _opening_anchorage_table(panel):
    evidence = panel["opening_anchorage"]
    title = _val(f'{panel["wall"]} / {evidence["joint"]} · {evidence["side"]} end')
    upper = evidence.get("upper_detail") or {}
    lower = evidence.get("lower_detail") or {}
    dowel = upper.get("dowelling", {})
    rows = []
    if upper:
        rows.append({"zone":"Upper overlap", "bar":upper["bar_mm"], "shape":"Continuous across both webs",
            "levels":len(upper["levels_m"]), "axes":upper["face_axes_mm"], "lb":upper["required_full_yield_mm"],
            "length":upper["minimum_straight_each_side_mm"], "open":upper["coordination"]})
        web = upper.get("receiving_web_check")
        if web:
            rows[-1]["open"] += f' Receiving web, {web["checks"]} signed or bounded checks, maximum steel ratio {web["steel_max"]:.3f}.'
        rows.append({"zone":"Dedicated transfer steel", "bar":dowel["bar_mm"], "shape":"Two straight dowels per level",
            "levels":len(dowel["levels_m"]), "axes":dowel["face_axes_mm"], "lb":dowel["ld_mm"],
            "length":dowel["straight_each_side_mm"], "open":f'Steel demand / capacity {dowel["steel_ratio"]:.3f}'})
    if lower:
        rows.append({"zone":"Free edge and soffit shoulder", "bar":lower["bar_mm"], "shape":"Integral U in plan",
            "levels":len(lower["levels_m"]), "axes":lower["face_axes_mm"], "lb":lower["required_full_yield_mm"],
            "length":lower["straight_leg_each_from_tangent_mm"],
            "open":f'Tangent {lower["tangent_inside_face_mm"]:.1f} mm, inside bend Ø {lower["inside_bend_diameter_mm"]:.1f} mm. '+lower["coordination"]})
        trim = lower["trim_bars"]
        hook = trim.get("foundation_hook")
        if hook:
            rows.append({"zone":"Mat " + hook["object"], "bar":trim["diameter_mm"], "shape":"Opposed 90° trimming-bar hooks",
                "levels":1, "axes":trim["x_from_open_edge_mm"], "lb":hook["required_hook_projection_mm"],
                "length":hook["projection_mm"], "open":f'Tail {hook["tail_mm"]:.0f} mm, bottom cover {hook["available_bottom_cover_mm"]:.0f} mm. '+hook["limits"]})
    forces = []
    for control in evidence.get("local_controls", []):
        strip = control["overlap_strip"] or {}
        sides = strip.get("sides", {})
        forces.append({**control, "strip":strip.get("bounds_m"), "sides":{k:v["global_kn_knm"] for k,v in sides.items()},
                       "jump":strip.get("jump_kn_knm")})
    return (f"<details><summary>{title} · proposed opening anchorage · HOLD</summary><p>"
            + _val(evidence.get("open_input") or "Dimensions are proposed. Original nodal equilibrium and common-strip shell resultants are reported separately.")
            + "</p>" + _table((("zone","Zone"),("shape","Path"),("bar","Ø (mm)"),("levels","Levels"),
                ("axes","Bar offsets (mm)"),("lb","Required length or hook projection (mm)"),("length","Proposed length or projection (mm)"),
                ("open","Coordination")),rows)
            + "<p>Global FX, FY, FZ (kN) and MX, MY, MZ (kN·m) about the audit node. Each strip uses the two outward shell faces over identical elevations. An empty strip lies outside the overlap.</p>"
            + _table((("case","Signed combination"),("point","Node"),("z_m","z (m)"),
                ("opposite_corner_count","Opposite native corners"),("native_balanced","Native balance"),
                ("strip","Overlap strip (m)"),("sides","Resultants by wall ID"),("jump","Sum")), forces) + "</details>")


def _basement_pier_tables(piers):
    groups = piers.get("basement_piers", [])
    if not groups:
        return ""
    inventory, cuts, layouts, pressure, ends, shells, alternatives = [], [], [], [], [], [], []
    membrane, edge_rows, through_bars = [], [], []
    returns, bridge_rows, bridge_series, bridge_phases, starters = [], [], [], [], []
    remote_walls = []
    opening_details = []
    for pier in groups:
        name = pier["pier"]
        geom = pier.get("geometry", {})
        inventory.append({**pier, **geom})
        for layout in pier.get("two_way_support_layouts", []):
            transfer = layout.get("transfer_connection") or {}
            if transfer and layout["column"] == "joint " + transfer["shared_joints"][0]:
                channel = transfer.get("coordinated_trial") or {}
                remote = channel.get("remote_endpoint_comparisons") or {}
                column = remote.get("column") or {}
                lap = column.get("zoned_transition") or {}
                if lap:
                    corner = remote["corner"]
                    overlap = remote.get("overlap") or {}
                    shell = lap["regional_shell"]
                    ties = lap["crank_tie_equilibrium"]
                    rows = [
                        (corner["joint"],"Corner and crosstie clear distance (mm)",overlap.get("clear_mm"),
                         overlap.get("required_mm"),channel["checks"]["remote_corner_and_overlap"]),
                        (column["joint"],"Regional shell corners within selection limit",
                         sum(r["satisfied"] for r in shell["stations"]),shell["corner_count"],shell["satisfied"]),
                        (column["joint"],"Outward bends with individually balanced transverse ties",
                         ties["balanced_hook_pairs"],ties["bar_count"],not ties["unbraced"]),
                        (column["joint"],"Intersections in simultaneous bend-tie layout",
                         ties["common_plane_assembly"]["interfering_pairs"],0,ties["common_plane_assembly"]["satisfied"])]
                    for face, val in sorted(lap["straight_lap_enclosure"].items()):
                        rows.append((column["joint"],"Longitudinal bars enclosing straight lap, face "+face,
                                     val["installed_outside_verticals"],val["minimum_count"],val["satisfied"]))
                    remote_walls.extend(dict(zip(("joint","check","observed","criterion","satisfied"),row)) for row in rows)
                trial = transfer.get("synchronized_trial", {})
                for case in trial.get("series_interface_checks", {}).get("combinations", []):
                    bridge_series.append({**case,"link":transfer["link"]})
                for phase in trial.get("phase_trials", []):
                    hoop = phase.get("boundary_hoop_checks") or []
                    bridge_phases.append({"link":transfer["link"],"pitch":trial["hoop_pitch_mm"],
                        "straight":"all" if phase["straight_phase"] is None else phase["straight_phase"],
                        "turn":"all" if phase["turn_phase"] is None else phase["turn_phase"],
                        "paths":phase["checked_bar_paths"],"clear":min((r["clear_lower_mm"] for r in hoop),default=None),
                        "dowel":phase["W55_dowel_ratio"],"limit":trial["selection_limit"],
                        "mutual":(phase.get("mutual_governing") or {}).get("margin_mm"),
                        "vertical":(phase.get("link_vertical_governing") or {}).get("margin_mm"),
                        "ties":(phase.get("link_crosstie_governing") or {}).get("surface_separation_mm")})
                for member, clearance in transfer.get("receiving_clearance_by_member", {}).items():
                    bridge_rows.append({**clearance, "member": member, "link": transfer["link"],
                                        "receiving": transfer["receiving_panel"], "status": transfer["status"]})
            proof=layout.get("continuous_web")
            for starter in (proof or {}).get("straight_starters", []):
                if starter not in starters:
                    starters.append(starter)
            if proof:
                through_bars.append({**proof,**proof["governing"],"checked":len(proof["reversal_checks"])})
        for cut in pier["cuts"]:
            native = cut.get("native_kn_knm", {})
            bounds = {key: [native["Min"][key], native["Max"][key]] for key in native.get("Min", {})}
            cuts.append({"pier": name, **cut, **bounds})
        for panel in geom.get("panels", []):
            h, v = panel.get("horizontal", {}), panel.get("vertical", {})
            if panel.get("opening_anchorage"):
                opening_details.append(_opening_anchorage_table(panel))
            field = panel.get("two_way_shell") or {}
            for check in field.get("checks") or ([{"status": field.get("reason")}] if field else []):
                shells.append({"pier":name,"wall":panel["wall"], **check})
            proposal = field.get("proposed_detail") or {}
            combined = proposal.get("membrane_and_plate") or {}
            for check in combined.get("checks", []):
                membrane.append({"pier":name,"wall":panel["wall"],**check})
            for side, edge in panel.get("native_support_edges", {}).items():
                transfer = (proposal.get("ends", {}).get(side, {}).get("transfer") or {})
                for cut in edge["cuts"]:
                    edge_rows.append({"pier":name,"wall":panel["wall"],"end":side,"column":edge["column"] or panel["support_sections"][side]["joint"],**cut,
                        "checks":f'{edge["balanced_static_interior"]}/{edge["checked_static_interior"]}',
                        "steel":transfer.get("steel_resistance_kn_m"),"concrete":transfer.get("concrete_limit_kn_m"),
                        "status":edge["status"]})
            if "native_support_edges" in panel:
                h,v = proposal.get("horizontal", {}),proposal.get("vertical", {})
            if proposal:
                for side, end in (proposal.get("ends") or {"":{}}).items():
                    if end.get("bar_paths"):
                        returns.append({"wall": panel["wall"], "joint": end["joint"], "shape": end["return_shape"],
                                        "receivers": end["receiving_members"], "cover": end["nominal_cover_mm"],
                                        "required": end["required_straight_development_mm"],
                                        "tail": end["specified_straight_development_mm"], "status": end["status"]})
                    bar = proposal.get("horizontal", {})
                    upright = proposal.get("vertical", {})
                    pmms = proposal.get("cut_pmm", [])
                    alternatives.append({"wall":panel["wall"],"side":side,"column":end.get("column") or end.get("joint"),
                        "h":bar.get("diameter_mm"),"hp":bar.get("pitch_mm"),"v":upright.get("diameter_mm"),
                        "vp":upright.get("pitch_mm"),"pmm_count":len(pmms),
                        "pmm":max((c["upper_utilization"] for c in pmms),default=None),
                        "provided":end.get("specified_embedment_mm"),"available":end.get("column_available_mm"),
                        "clear":end.get("template_longitudinal_clearance_mm"),"limit":end.get("entry_required_mm"),
                        "joint":end.get("layout_status") or end.get("status"),"cover":bar.get("cover_mm"),"stagger":bar.get("curtain_inset_mm"),
                        "anchor":end.get("bar_path") or end.get("anchorage_type"),"schedule":panel.get("schedule_status"),
                        "open":panel.get("reason") or proposal.get("open_input") or proposal.get("reason")})
            from .engineering.basement_pier_design import pressure_ends
            for side, end in pressure_ends(panel).items():
                transfer = end["transfer"]
                ends.append({"pier": name, "wall": panel["wall"], "side": side, "column": end["column"] or end.get("joint"),
                             "aggregate":end.get("maximum_aggregate_mm"), "clear":end.get("template_longitudinal_clearance_mm"),
                             "limit":end.get("entry_required_mm"),
                             "diameter": h["diameter_mm"], "required": (end.get("hook") or end).get("required_projection_mm",end["position_i_mm"]),
                             "available": end["column_available_mm"], "provided": end["specified_embedment_mm"],
                             "dowel": transfer.get("diameter_mm"), "pitch": transfer.get("pitch_mm"),
                             "reaction": transfer.get("peak_reaction_kn_m"), "resistance": transfer.get("resistance_kn_m"),
                             "ratio": transfer.get("peak_ratio"), "status": end["status"]})
            layouts.append({"pier": name, **panel, **v, "h_dia": h.get("diameter_mm"), "h_pitch": h.get("pitch_mm"),
                            "v_dia": v.get("diameter_mm"), "v_pitch": v.get("pitch_mm")})
            for row in h.get("cuts", []):
                pressure.append({"pier": name, "wall": panel["wall"], **row,
                                 "mr": h["design_moment_resistance_knm_m"], "vcr": h["diagonal_cracking_kn_m"]})
    return "".join(("<h4>Basement pier sections and pressure design</h4>", "".join(opening_details),
        "<p>Each pier-end resultant is resolved over the clear webs with an affine vertical stress distribution. "
        "Supporting columns keep their concrete and reinforcement. The proposed two-curtain grids carry vertical "
        "section demand and horizontal bending from the assigned uniform pressure. The one-metre strips span "
        "between columns with zero relative transverse support displacement. The two-way comparison uses the native "
        "shell bending and transverse shear where available. The combined design uses signed or bounded membrane, plate "
        "and shear actions at each native corner. A schedule requires two developed ends and a compatible shared support layout.</p>",
        _table((("pier","Pier"),("story","Storey"),("members","Shell IDs"),("reserved_column_ids","Reserved column IDs"),
                ("nominal_area_m2","ETABS nominal area (m²)"),("shell_footprint_union_m2","Footprint union (m²)"),
                ("clear_web_area_m2","Clear webs (m²)"),("evaluated_cut_combinations","Satisfied end combinations"),
                ("expected_cut_combinations","Expected end combinations"),("status","Conditional scope"),("reason","Open input")), inventory),
        "<details><summary>Native forces and net-web PMM at both pier ends</summary>",
        _table((("pier","Pier"),("face","End"),("combination","Combination"),("basis","Force basis"),
                ("P","P (kN)"),("V2","V2 (kN)"),("V3","V3 (kN)"),("T","T (kN·m)"),("M2","M2 (kN·m)"),
                ("M3","M3 (kN·m)"),("pmm_upper","PMM upper ratio"),
                ("equilibrium_error_kn_knm","Max. N / first moment residuals (kN, kN·m, kN·m)"),("status","Result")), cuts),
        "</details><details><summary>Proposed reinforcement on each web face</summary>",
        _table((("pier","Pier"),("wall","Wall"),("member","Shell ID"),("span_m","Column centres (m)"),
                ("clear_length_m","Column faces (m)"),("h_dia","Horizontal Ø (mm)"),("h_pitch","Horizontal pitch (mm)"),
                ("v_dia","Vertical Ø (mm)"),("v_pitch","Vertical pitch (mm)"),("stations_per_face","Vertical bars per face"),
                ("crossties","Crossties"),("governing_face","PMM end"),("governing_combination","PMM combination"),
                ("pmm_upper","PMM upper ratio"),("reason","Open input")), layouts),
        "</details><details><summary>Uniform pressure by panel and combination</summary>",
        _table((("pier","Pier"),("wall","Wall"),("combination","Combination"),("pressure_kn_m2","Pressure (kN/m²)"),
                ("moment_bound_knm_m","Moment upper (kN·m/m)"),("mr","Moment resistance (kN·m/m)"),
                ("moment_ratio","Bending ratio"),("reaction_bound_kn_m","Reaction upper (kN/m)"),
                ("vcr","Diagonal cracking resistance (kN/m)"),("cracking_shear_ratio","Cracking ratio")), pressure), "</details>",
        ("<details><summary>Two-way shell bending and transverse shear per metre</summary>" +
         _table((("pier","Pier"),("wall","Wall"),("combination","Combination"),("axis","Direction"),("action","Check"),
                 ("element","Element"),("point","Point"),("basis","Demand basis"),("demand","Demand"),("resistance","Section resistance"),
                 ("unit","Unit"),("ratio","Original cage ratio"),("proposed_resistance","Two-way cage resistance"),
                 ("proposed_ratio","Two-way cage ratio"),("status","Original cage result")), shells) +
         "<p>Symmetric layers at zero membrane force. Bending includes twisting at the same corner.</p>" +
         _table((("wall","Wall"),("side","End"),("column","Column ID"),("h","Horizontal Ø (mm)"),("hp","Pitch (mm)"),
                 ("v","Vertical Ø (mm)"),("vp","Pitch (mm)"),("pmm_count","Pier PMM cuts"),("pmm","Highest PMM ratio"),
                 ("cover","Nominal cover (mm)"),("stagger","Curtain stagger (mm)"),("anchor","Anchor"),
                 ("provided","Provided projection (mm)"),("available","Available (mm)"),("clear","Entry clear (mm)"),
                 ("limit","Required (mm)"),("joint","Shared support layout"),("schedule","Panel schedule"),("open","Open design input")), alternatives) +
         "</details>" if shells else ""),
        ("<details><summary>Combined membrane, bending and transverse shear at shell corners</summary>" +
         _table((("pier","Pier"),("wall","Wall"),("combination","Combination"),("action","Check"),("element","Shell"),
                 ("point","Point"),("local_3_face","Local 3 face"),("demand_kn_m","Demand (kN/m)"),
                 ("resistance_kn_m","Resistance (kN/m)"),("utilization","Utilization")), membrane) + "</details>" if membrane else ""),
        ("<details><summary>Wall return development along receiving webs</summary>" +
         _table((("wall","Wall"),("joint","Joint"),("shape","Bar shape"),("receivers","Receiving shell IDs"),
                 ("cover","Cover (mm)"),("required","Full bond length (mm)"),("tail","Straight length provided (mm)"),
                 ("status","End result")), returns) + "</details>" if returns else ""),
        ("<details><summary>Serial interface friction and differential bond by combination</summary>" +
         _table((("link","Link"),("combination","Combination"),("i_kn_m","I (kN/m)"),("j_kn_m","J (kN/m)"),
                 ("series_demand_kn_m","Serial demand (kN/m)"),("friction_ratio","Friction ratio"),
                 ("face_envelope_difference_kn_m","Difference of face peaks (kN/m)"),
                 ("tension_difference_upper_equivalent_kn_m","Same-height difference bound (kN/m)"),
                 ("bond_required_mm","Required bond (mm)"),("bond_ratio","Bond ratio")), bridge_series)
         + "</details>" if bridge_series else ""),
        ("<details><summary>Hoop-synchronized transfer reinforcement trials</summary>" +
         _table((("link","Link"),("pitch","Hoop pitch (mm)"),("straight","W31 phase"),("turn","W55 phase"),
                 ("paths","Bar paths"),("clear","Hoop clearance (mm)"),("dowel","W55 dowel ratio"),
                 ("limit","Selection limit"),("mutual","Mutual margin (mm)"),("vertical","Link vertical margin (mm)"),
                 ("ties","Crosstie separation (mm)")), bridge_phases) + "</details>" if bridge_phases else ""),
        ("<details><summary>Transfer panel and receiving boundary cage</summary>" +
         _table((("member","Incident shell"),("link","Transfer shell"),("receiving","Receiving shell"),
                 ("role","Bar"),("clear_mm","Clearance (mm)"),("required_mm","Required (mm)"),
                 ("status","Joint result")), bridge_rows) + "</details>" if bridge_rows else ""),
        ("<details><summary>Bridge continuity at the remote wall ends</summary>" +
         _table((("joint","Joint"),("check","Check"),("observed","Observed"),("criterion","Required"),
                 ("satisfied","Satisfied")),remote_walls) + "</details>" if remote_walls else ""),
        ("<details><summary>Developed terminations of scheduled spans</summary>" +
         _table((("member","Receiving shell"),("through_column","Column"),("full_bond_mm","Full bond (mm)"),
                 ("straight_starter_mm","Starter beyond column face (mm)"),("available_mm","Available (mm)")),
                starters) + "</details>" if starters else ""),
        ("<details><summary>Continuous horizontal bars through interior columns</summary>" +
         _table((("column","Column"),("members","Wall IDs"),("diameter_mm","Diameter (mm)"),("pitch_mm","Pitch (mm)"),
                 ("one_piece_length_mm","Unspliced length (mm)"),("checked","Point–combination checks"),
                 ("combination","Governing combination"),("point","Node"),("required_bond_mm","Reversal bond demand (mm)"),
                 ("available_bond_mm","Available bond (mm)"),("ratio","Bond utilization")), through_bars) + "</details>"
         if through_bars else ""),
        ("<details><summary>Vertical wall–column edge tractions and nodal equilibrium</summary>" +
         _table((("pier","Pier"),("wall","Wall"),("end","End"),("column","Column"),("combination","Combination"),
                 ("element","Shell"),("point","Point"),("traction_source","Governing extraction"),
                 ("field_bound_kn_m","Corner bound (kN/m)"),("nodal_bound_kn_m","Interior nodal bound (kN/m)"),
                 ("normal_tension_kn_m","Normal tension bound (kN/m)"),
                 ("native_shear_kn_m","Shear (kN/m)"),("equivalent_friction_demand_kn_m","Shear + μ tension (kN/m)"),
                 ("steel","Steel limit (kN/m)"),("concrete","Concrete limit (kN/m)"),("checks","Balanced interior static states"),
                 ("status","Edge result")), edge_rows) + "</details>" if edge_rows else ""),
        ("<details><summary>Pressure transfer and bar development at columns</summary>" +
         _table((("pier","Pier"),("wall","Wall"),("side","End"),("column","Support column"),("diameter","Web Ø (mm)"),
                 ("required","Required bond (mm)"),("available","Available (mm)"),("provided","Proposed embedment (mm)"),
                 ("dowel","Dowel Ø (mm)"),("pitch","Pitch (mm)"),("reaction","Reaction (kN/m)"),
                 ("resistance","Resistance (kN/m)"),("ratio","Utilization"),("aggregate","Dmax (mm)"),("clear","Entry clear (mm)"),
                 ("limit","Required clear (mm)"),("status","Result")), ends) +
         "</details>" if ends else "")))


def _basement_reference_tables(base):
    if not base:
        return ""
    periods = [{**r, "decision": r.get("status") or base.get("period_reason")} for r in base["periods"]]
    perimeter = base.get("perimeter") or {}
    paths = [{**p, "from_m": b["bottom_m"], "to_m": b["top_m"],
              "route": " → ".join(perimeter["wall_labels"][wall] for wall in p["wall_ids"]) if p["connected"] else "Disconnected"}
             for b in perimeter.get("bands", ()) for p in b.get("open_side_paths", ())]
    sides = [{**side, "from_m": b["bottom_m"], "to_m": b["top_m"]}
             for b in (base.get("perimeter") or {}).get("bands", ()) for side in b["sides"]]
    return "".join(("<h3>Basement periods and design base</h3><p>", _val(base["status"]), "</p>",
        _val(base.get("period_reason") or base.get("reason") or ""), _table((("direction","Direction"),
        ("full_period_s","Native full T (s)"),("matrix_full_period_s","Full matrix T (s)"),("upper_period_s","Upper T (s)"),
        ("period_ratio","Full / upper"),("limit","Limit"),("matrix_full_mass_ratio","Full effective mass fraction"),
        ("upper_mass_ratio","Upper effective mass fraction"),("decision","Period condition")), periods),
        "<p>Foundation (m) ", _val(base.get("foundation_m")), " · Candidate (m) ", _val(base.get("candidate_m")),
        " · Design base (m) ", _val(base.get("design_base_m")), "</p>",
        "<details><summary>Basement perimeter by elevation</summary>", _table((("from_m","From (m)"),("to_m","To (m)"),
        ("side","Side"),("span_m","Projected length (m)"),("on_outline_m","Wall centreline (m)"),
        ("gap_m","Remaining projected length (m)")), sides),
        _table((("from_m","From (m)"),("to_m","To (m)"),("side","Open side"),("route","Wall path between its ends")), paths),
        _val(perimeter.get("interpretation")),
        "</details>"))


def _wall_batch_tables(batch, calculations=None):
    if not batch:
        return ""
    overview, forces, moments = [], [], []
    for wall in batch["rows"]:
        key = {"pier": wall.get("pier"), "storey": wall["story"], "members": ", ".join(wall["members"])}
        design, assigned = wall["design"], wall.get("assigned", {})
        overview.append({**key, **{k: (design.get(k) or {}).get("ratio") for k in ("shear","horizontal_joint","pmm","wall_beam")},
                         "compression": (assigned.get("axial") or {}).get("ratio"), "scheduled": design["scheduled_panels"],
                         "reason": wall.get("reason") or wall.get("area_reason") or wall.get("material_reason") or design.get("reason")
                         or "Conditional proposed design"})
        for direction, moment in wall["overturning"].items():
            moments.append({**key, **moment, "direction": direction, "z": wall["native_bottom_z_m"]})
        for c in wall["cuts"]:
            fr = c.get("reference_friction", {})
            web = c.get("reference_web", {})
            forces.append({**key, **c, "vr": web.get("vr_kn"), "shear_ratio": web.get("source_v2_ratio"),
                           "vs": fr.get("resistance_kn"), "friction_ratio": fr.get("upper_utilization"), "joint_result": fr.get("status")})
    identity = (("pier","Pier"),("storey","Storey"),("members","Wall IDs"))
    governing = []
    if calculations:
        columns = tuple((name, name) for name in calculations["headers"])
        for group in calculations["groups"]:
            key = {"pier": group.get("pier") or "Unassigned", "storey": group["story"], "members": ", ".join(group["members"])}
            governing.extend({**key, **dict(zip(calculations["headers"], row, strict=True))} for row in group["rows"])
        governing_html = '<h4 id="wall-design-calculations">Governing wall design calculations</h4>' + _table(identity + columns, governing)
    else:
        governing_html = ""
    transition_views = []
    for view in batch.get("transition_tables", {}).values():
        columns = view["columns"]
        transition_views.append("<details><summary>" + _val(view["title"]) + "</summary><p>" + _val(view["note"])
                                + "</p>" + _table(tuple((key,key) for key in columns),
                                                  [dict(zip(columns,row,strict=True)) for row in view["rows"]]) + "</details>")
    modal = batch.get("modal_base") or {}
    modal_rows, panels, bands = [], [], []
    for st in modal.get("storeys", ()):
        for item in st["directions"] or [{}]:
            modal_rows.append({**item, "story": st["story"], "z": st["cut_z_m"], "state": st.get("reason") or st["status"],
                               "modes": f'{st["modes_balanced"]}/{st["modes_expected"]}', "walls": st.get("walls"),
                               "columns": st.get("columns")})
    for wall in batch["rows"]:
        profile = wall.get("physical_profile") or {}
        group = {"pier": wall.get("pier") or "Unassigned", "storey": wall["story"]}
        panels.extend({**group, **p} for p in profile.get("panels", ()))
        bands.extend({**group, **b} for b in profile.get("bands", ()))
    return "".join(("<h3>All wall checks</h3><p>One row per pier and storey. Unassigned wall objects are listed individually. "
                    "Values in this table are utilization ratios.</p>",
        _table(identity+(("compression","Net-area compression"),("shear","Design shear"),
               ("horizontal_joint","Design joint friction"),("pmm","Section PMM"),("wall_beam","Wall–beam strength"),
               ("scheduled","Scheduled panels"),("reason","Design result or open input")), overview),
        governing_html,
        "<details><summary>Wall forces, reference reinforcement and resistance by combination</summary>"
        "<p>Two Ø12/200 horizontal curtains on parallel net webs. Horizontal plane reference uses 0.75% anchored vertical steel, "
        "μ = 1, tension reservation and two shear components. Ratios use the source combination at the indicated face. "
        "The design table uses its selected reinforcement and design shear.</p>",
        _table(identity+(("face","Face"),("combination","Combination"),("role","Role"),("compression_kn","Compression (kN)"),
               ("axial_limit_kn","Axial limit (kN)"),("abs_v2_kn","|V2| (kN)"),("vr","Eq. 7.17 Vr (kN)"),
               ("shear_ratio","Web ratio incl. strut cap"),("reference_plane_shear_kn","Plane shear bound (kN)"),
               ("vs","Plane resistance (kN)"),("friction_ratio","Plane ratio"),("joint_result","Joint result"),("reason","Open input")), forces),
        "</details><details><summary>Directional wall moments and whole-storey references</summary>",
        _table(identity+(("z","Bottom z (m)"),("direction","Excitation"),("case","Spectrum"),("component","Pier component"),
               ("magnitude_knm","Centroid moment (kN·m)"),("uncertainty_knm","Rounding bound (kN·m)"),
               ("combination_controls","Native equations")), moments),
        _table((("story","Storey"),("direction","Excitation"),("storey_moment_knm","Whole-storey bottom moment (kN·m)"),
                ("evaluated_groups","Recovered groups"),("expected_groups","Physical groups"),("project_reason","Project decision")),
               batch["overturning_storeys"]), "</details>",
        "<h3>Signed wall and storey actions</h3><p>Six signed components are summed at (0, 0, cut elevation) in every mode. "
        "The separate-wall comparison sums individual centroid amplitudes. The two common-origin columns diagnose equilibrium. The floor-load moment uses horizontal floor forces and their "
        "heights above the cut. A project overturning classification requires the adopted base and wall coupling model.</p>",
        _val(modal.get("spectrum_reason") or modal.get("reason") or modal.get("status")),
        _table((("story","Storey"),("z","Cut z (m)"),("walls","Walls"),("columns","Columns"),("modes","Balanced modes"),
                ("direction","Direction"),("wall_cqc_shear_kn","Wall shear (kN)"),("storey_cqc_shear_kn","Storey shear (kN)"),
                ("wall_to_storey_shear","Shear ratio"),("sum_individual_centroid_cqc_knm","Sum of individual wall centroid moments (periodic CQC, kN·m)"),
                ("horizontal_floor_mo_cqc_knm","Horizontal floor-load moment Mo (kN·m)"),
                ("individual_centroid_sum_to_floor_mo","Individual wall sum / Mo"),
                ("separate_piers_native_to_floor_mo","Native separate piers / Mo"),
                ("wall_common_origin_cqc_knm","Equilibrium at (0, 0, z): walls (kN·m)"),
                ("storey_common_origin_cqc_knm","Equilibrium at (0, 0, z): whole cut (kN·m)"),("state","Cut result")), modal_rows),
        _basement_reference_tables(modal.get("basement_reference")),
        *transition_views,
        "<details><summary>Assigned shell sections and pier geometry by elevation</summary>",
        _table((("pier","Pier"),("storey","Storey"),("member","Wall ID"),("label","Wall"),("section","Assigned section"),
                ("thickness_m","Thickness (m)"),("length_m","Length (m)"),("bottom_m","Bottom (m)"),("top_m","Top (m)"),
                ("i_edge_wall_ids","Shared full edge I"),("j_edge_wall_ids","Shared full edge J")), panels),
        _table((("pier","Pier"),("storey","Storey"),("bottom_m","From (m)"),("top_m","To (m)"),("members","Active wall IDs"),
                ("shell_area_m2","Gross shell area (m²)"),("net_area_m2","Net web area (m²)")), bands), "</details>"))


def _confinement_tables(building, wall_calculations=None):
    frames = building.get("frame_confinement")
    if not frames:
        return ""
    section = ["<h3>Confinement and wall boundary regions</h3><p>", _val(frames["scope"]), "</p>"]
    for family in ("columns", "beams"):
        rows = []
        for member in frames[family]:
            schedule = member.get("schedule") or {}
            rows.append({**member, **schedule, "stations": [
                f"{r['from_mm']:.1f} to {r['to_mm']:.1f}: {r['intervals']} × {r['pitch_mm']:.2f}"
                for r in schedule.get("runs", [])],
                "support": [f.get("basis") for f in member.get("faces", {}).values()] or member.get("face_z_m")})
        section.extend(["<details><summary>", family.capitalize(), " · tie schedules</summary>",
                        _table((("story", "Storey"), ("label", "Member"), ("member_id", "ETABS ID"),
                                ("required_end_length_mm", "Zone per end (mm)"), ("end_ties", "End ties"),
                                ("middle_ties", "Middle ties"), ("tie_count", "Distinct tie stations"),
                                ("stations", "Station ranges and pitches from I (mm)"),
                                ("support", "End basis or column face elevations (m)"), ("reason", "Open input")), rows),
                        "</details>"])
    wall = building.get("wall_boundaries") or {}
    section.extend(["<h4>Rectangular pier boundary proposal</h4><p>", _val(wall.get("scope")), "</p>"])
    pier_rows = [{**p, **p["adopted_constant_detail"]} for p in wall.get("piers", [])]
    section.append(_table((("pier", "Pier"), ("member_ids", "ETABS wall IDs"), ("bottom_z_m", "Base (m)"),
                           ("top_z_m", "Top (m)"), ("end_width_mm", "Width per end (mm)"),
                           ("minimum_as_per_end_mm2", "Minimum As per end (mm²)"),
                           ("bars_per_end", "Ø14 bars per end"), ("provided_as_per_end_mm2", "Proposed As (mm²)"),
                           ("pitch_limit_mm", "Maximum critical tie pitch (mm)")), pier_rows))
    directions = [{"pier": p["pier"], "direction": axis, **p["transverse_cage"], **detail}
                  for p in wall.get("piers", []) for axis, detail in p["transverse_cage"].get("directions", {}).items()]
    section.append(_table((("pier", "Pier"), ("direction", "Hoop leg direction"), ("grade", "Proposed steel"),
                           ("cover_mm", "Cover (mm)"), ("tie_diameter_mm", "Tie Ø (mm)"), ("spacing_mm", "Pitch (mm)"),
                           ("legs", "Legs"), ("largest_leg_gap_mm", "Max leg gap (mm)"),
                           ("required_ash_mm2", "Required Ash (mm²)"), ("provided_ash_mm2", "Provided Ash (mm²)")),
                          directions))
    section.extend(["<details><summary>Wall object coverage</summary>",
                    _table((("story", "Storey"), ("label", "Wall"), ("member_id", "ETABS ID"), ("pier", "Pier"),
                            ("status", "Boundary result"), ("reason", "Open input")), wall.get("walls", [])), "</details>"])
    piers = building.get("wall_sections")
    if piers:
        section.append(_wall_batch_tables(piers.get("batch"), wall_calculations))
        section.extend(["<h3>Pier section design</h3><p>Signed gravity demand · ",
                        _val(piers.get("basis") or piers.get("source_reason")), " · ",
                        _val(piers["evaluated_gravity"]), " / ", _val(piers["expected_gravity"]),
                        " cut combinations. Full project-qualified seismic design · ", _val(piers["evaluated_seismic_design"]),
                        " / ", _val(piers["expected_seismic"]), ". Native seismic component envelopes · ",
                        _val(piers["observed_seismic_envelopes"]), ".</p>"])
        details = [{"pier": p["pier"], **(p.get("reinforcement") or {}), "reason": p.get("cage_reason")}
                   for p in piers["piers"]]
        section.append(_table((("pier", "Pier"), ("boundary_bars_per_end", "Ø14 per end"),
            ("web_bar_diameter_mm", "Web Ø (mm)"), ("web_stations_per_face", "Vertical bars per web face"),
            ("web_vertical_pitch_mm", "Vertical bars at (mm)"), ("web_horizontal_pitch_mm", "Horizontal bars at (mm)"),
            ("steel_area_mm2", "Full vertical steel (mm²)"), ("vr_kn", "In-plane Vr (kN)"), ("reason", "Open input")), details))
        rows = [{"pier": p["pier"], **r, **(r.get("forces_kn_knm") or {})}
                for p in piers["piers"] for r in p["gravity_rows"]]
        section.extend(["<details><summary>Signed pier section results</summary>",
            _table((("pier", "Pier"), ("member", "Wall ID"), ("story", "Storey"), ("face", "End"),
                    ("combination", "Combination"), ("output_case", "ETABS output"), ("step", "State"),
                    ("compression_kn", "N, compression positive (kN)"), ("M2", "M2 (kN·m)"), ("M3", "M3 (kN·m)"),
                    ("radial_capacity_knm", "Capacity at N (kN·m)"), ("pmm_ratio", "PMM utilization"),
                    ("V2", "V2 (kN)"), ("v2_over_vr", "|V2| / Vr"), ("status", "Result"), ("reason", "Open input")),
                   rows), "</details>"])
        shear = []
        for p in piers["piers"]:
            for r in p.get("seismic_shear", []):
                bounds = r.get("branches", {})
                shear.append({"pier": p["pier"], **r, "solid_kn": bounds.get("solid", {}).get("ve_upper_kn"),
                              "coupled_kn": bounds.get("coupled", {}).get("ve_upper_kn")})
        section.extend(["<h4>In-plane seismic shear</h4><p>", _val(piers.get("satisfied_shear_bounds")),
            " / ", _val(piers.get("expected_shear_bounds")), " cut combinations satisfy the upper bound for both wall types. ",
            "The amplified native horizontal response is used once. Both treatments of the vertical earthquake term are included.</p>",
            "<details><summary>Seismic shear by wall end and assigned combination</summary>",
            _table((("pier", "Pier"), ("story", "Storey"), ("member", "Wall ID"), ("face", "End"),
                    ("combination", "ETABS wall assignment"), ("control_combination", "Amplified control"), ("d", "D"),
                    ("solid_kn", "Solid wall upper Ve (kN)"), ("coupled_kn", "Coupled wall upper Ve (kN)"),
                    ("upper_utilization", "Governing upper ratio"), ("status", "Outcome"), ("reason", "Open input")), shear),
            "</details>"])
        if "expected_height_cuts" in piers:
            panel_rows, joint_rows, design_rows, connections = [], [], [], []
            for p in piers["piers"]:
                for panel in p.get("panel_details", []):
                    panel_rows.append({"pier": p["pier"], **panel, **panel.get("dimensions", {}),
                                       **panel.get("web_crossties", {})})
                for joint in p.get("construction_joints", []):
                    joint_rows.append({"pier": p["pier"], **joint})
                for conn in p.get("strong_wall_connections", []):
                    connections.append({"pier": p["pier"], **conn, "beams": ", ".join(
                        term["beam"] + "/" + term["face"] for term in conn.get("selected_beam_ends", []))})
                for cut in p.get("seismic_sections", []):
                    design_rows.append({"pier": p["pier"], **cut,
                        "pmm_bound": cut.get("pmm", {}).get("upper_utilization")})
            section.extend(["<h4>Seismic wall sections and horizontal joints</h4><p>",
                _val(piers.get("conditional_seismic_sections")), " / ", _val(piers["expected_height_cuts"]),
                " assigned cut combinations satisfy the conditional section, connection and detailing checks. ",
                "Both foundation and rigid-basement reference levels are checked. The shear ordinate at one-third ",
                "height uses linear interpolation between the two ends of its own panel. Axial demand uses the ",
                "model live load. The PMM upper utilization includes the full axial interval and both bending signs.</p>",
                "<details><summary>Heightwise design at physical faces</summary>",
                _table((("pier","Pier"),("member","Wall ID"),("story","Storey"),("face","Face"),("z_m","z (m)"),
                        ("combination","Assigned strength combination"),("nd_interval_kn","N interval (kN)"),
                        ("axial_ratio","Compression / 0.35 fck Ac"),("m2_design_knm","Design |M2| (kN·m)"),
                        ("m3_design_knm","Design |M3| (kN·m)"),("pmm_bound","PMM upper ratio"),
                        ("ve_upper_kn","In-plane Ve upper (kN)"),("shear_upper_ratio","Shear upper ratio"),
                        ("status","Section result"),("chain_status","Conditional design"),("open_section_checks","Open checks"),
                        ("reason","Open input")), design_rows),
                "</details><details><summary>Proposed roughened, anchored horizontal joints</summary>",
                _table((("pier","Pier"),("upper_member","Upper wall ID"),("z_m","z (m)"),("combination","Combination"),
                        ("ve_in_plane_upper_kn","In-plane Ve upper (kN)"),("available_friction_steel_mm2","Available As (mm²)"),
                        ("resistance_kn","Joint resistance (kN)"),("upper_utilization","Upper ratio"),("status","Outcome")),
                       joint_rows), "</details><details><summary>Physical web crosstie layout</summary>",
                _table((("pier","Pier"),("member","Wall ID"),("story","Storey"),("required_thickness_mm","Required bw (mm)"),
                        ("provided_thickness_mm","Proposed bw (mm)"),("diameter_mm","Crosstie Ø (mm)"),
                        ("stations_per_layer","Stations"),("layers","Layers"),("vertical_pitch_mm","Layer spacing (mm)"),
                        ("count","Crossties"),("minimum_ties_in_full_m2","Minimum in 1 m²"),("status","Outcome")),
                       panel_rows), "</details><details><summary>Strong-axis wall and selected beam end moments</summary>",
                _table((("pier","Pier"),("story","Storey"),("combination","Combination"),("beams","Beam ID / end"),
                        ("mr_wall_lower_knm","Wall Mr lower sum (kN·m)"),("required_mr_knm","1.2 × beam Mr upper sum (kN·m)"),
                        ("upper_utilization","Upper ratio"),("status","Outcome"),("reason","Open input")), connections),
                "</details>"])
        section.append(_basement_pier_tables(piers))
    return "".join(section)


