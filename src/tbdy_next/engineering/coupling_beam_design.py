"""Physical coupling-beam classification and TBDY 2018 §7.6.8 design owner (Family 56)."""
from __future__ import annotations

import math
from typing import Any, Mapping

from .g4_population import _coupling_roles

SCHEMA = "tbdy.next.coupling-beam-design.v1"


_DIAGONAL_CANDIDATE_BUNDLES: tuple[tuple[int, int], ...] = (
    (4, 14), (4, 16), (4, 18), (4, 20), (4, 22), (4, 25),
    (6, 22), (6, 25), (8, 25), (8, 28),
)


def size_coupling_beam_diagonal_rebar(
    *,
    ve_kn: float,
    ln_mm: float,
    h_mm: float,
    bw_mm: float,
    fyd_mpa: float,
    cover_mm: float = 40.0,
) -> dict[str, Any]:
    """Size TBDY 2018 §7.6.8.2 diagonal reinforcement bundles: Asd = Ve / (2 * fyd * sin(gamma))."""
    z_diag_mm = float(h_mm) - 2.0 * float(cover_mm)
    if (
        not all(math.isfinite(float(v)) for v in (ve_kn, ln_mm, h_mm, bw_mm, fyd_mpa, cover_mm))
        or float(ln_mm) <= 0.0
        or z_diag_mm <= 0.0
        or float(bw_mm) <= 0.0
        or float(fyd_mpa) <= 0.0
        or float(ve_kn) < 0.0
    ):
        return {
            "required": True,
            "tbdy_clause": "TBDY 2018 §7.6.8.2 / Eq. 7.21",
            "formula": "Asd = Ve / (2 * fyd * sin(gamma))",
            "status": "HOLD_INVALID_DIAGONAL_GEOMETRY",
            "formal_compliance": "NOT_PROVEN",
        }
    gamma_rad = math.atan2(z_diag_mm, float(ln_mm))
    sin_gamma = math.sin(gamma_rad)
    req_asd = (float(ve_kn) * 1000.0) / (2.0 * float(fyd_mpa) * sin_gamma)
    bundle_label = None
    provided_asd = None
    for n_bars, dia_mm in _DIAGONAL_CANDIDATE_BUNDLES:
        area = n_bars * math.pi * (dia_mm ** 2) / 4.0
        if area + 1e-9 >= req_asd:
            bundle_label = f"{n_bars}Ø{dia_mm}"
            provided_asd = area
            break
    if bundle_label is None:
        return {
            "required": True,
            "tbdy_clause": "TBDY 2018 §7.6.8.2 / Eq. 7.21",
            "formula": "Asd = Ve / (2 * fyd * sin(gamma))",
            "ve_design_kn": float(ve_kn),
            "ln_mm": float(ln_mm),
            "z_diag_mm": z_diag_mm,
            "inclination_angle_deg": math.degrees(gamma_rad),
            "sin_gamma": sin_gamma,
            "required_asd_per_bundle_mm2": req_asd,
            "candidate_bundle": "CANDIDATE_EXCEEDS_STANDARD_BUNDLES",
            "provided_asd_per_bundle_mm2": None,
            "status": "HOLD_DEMAND_EXCEEDS_STANDARD_BUNDLES",
            "formal_compliance": "NOT_PROVEN",
        }
    return {
        "required": True,
        "tbdy_clause": "TBDY 2018 §7.6.8.2 / Eq. 7.21",
        "formula": "Asd = Ve / (2 * fyd * sin(gamma))",
        "ve_design_kn": float(ve_kn),
        "ln_mm": float(ln_mm),
        "z_diag_mm": z_diag_mm,
        "inclination_angle_deg": math.degrees(gamma_rad),
        "sin_gamma": sin_gamma,
        "required_asd_per_bundle_mm2": req_asd,
        "candidate_bundle": bundle_label,
        "provided_asd_per_bundle_mm2": provided_asd,
        "status": "DIAGONAL_SIZING_CALCULATED_NOT_PROVEN",
        "formal_compliance": "NOT_PROVEN",
    }


def _ts500_bond_lengths_mm(diameter_mm: float, fyd_mpa: float, fctd_mpa: float) -> dict[str, float]:
    lb_pos1 = max(20.0 * diameter_mm, 0.12 * (fyd_mpa / fctd_mpa) * diameter_mm)
    lb_pos2 = 1.4 * lb_pos1
    return {
        "lb_pos1_mm": lb_pos1,
        "lb_pos2_mm": lb_pos2,
        "tbdy_hook_a_req_pos1_mm": max(0.4 * lb_pos1, 8.0 * diameter_mm, 150.0),
        "tbdy_hook_a_req_pos2_mm": max(0.4 * lb_pos2, 8.0 * diameter_mm, 150.0),
        "hook_tail_12d_mm": 12.0 * diameter_mm,
        "coplanar_wall_1_5_lb_pos2_mm": 1.5 * lb_pos2,
    }


def _is_finite_num(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _wall_geometries(source: Mapping[str, Any], points: Mapping[str, tuple[float, float, float]]) -> dict[str, dict[str, Any]]:
    tables = (source.get("vs06_b1_geometry_source") or {}).get("table_reads") or {}
    wrows = (tables.get("Wall Object Connectivity") or {}).get("rows") or []
    assigns = {
        r["UniqueName"]: r["SectProp"]
        for r in ((tables.get("Area Assignments - Section Properties") or {}).get("rows") or [])
        if r.get("PropType") == "Wall" and r.get("UniqueName")
    }
    thicks = {
        r["Name"]: float(r["Thickness"]) * 1000.0
        for r in ((tables.get("Wall Property Definitions - Specified") or {}).get("rows") or [])
        if r.get("Name")
    }
    pier_rows = (
        ((source.get("pier_section_forces") or {}).get("read") or {})
        .get("tables", {})
        .get("table_reads", {})
        .get("Area Assignments - Pier Labels", {})
        .get("rows")
        or []
    )
    piers = {r["UniqueName"]: (None if r.get("PierName") in ("", "None") else r.get("PierName")) for r in pier_rows if r.get("UniqueName")}
    out: dict[str, dict[str, Any]] = {}
    for wr in wrows:
        uid = wr.get("UniqueName")
        if not uid:
            continue
        pt_ids = [wr.get("UniquePt" + str(k)) for k in range(1, 5)]
        if any(pid not in points for pid in pt_ids):
            continue
        coords = [points[pid] for pid in pt_ids]
        xs = [c[0] for c in coords]
        ys = [c[1] for c in coords]
        zs = [c[2] for c in coords]
        dx = max(xs) - min(xs)
        dy = max(ys) - min(ys)
        horiz_len = math.hypot(dx, dy)
        ux, uy = (dx / horiz_len, dy / horiz_len) if horiz_len > 1e-9 else (0.0, 0.0)
        sect = assigns.get(uid, "")
        out[uid] = {
            "wall_id": uid,
            "label": wr.get("WallBay"),
            "story": wr.get("Story"),
            "pier": piers.get(uid),
            "section": sect,
            "thickness_mm": thicks.get(sect, 0.0),
            "length_mm": horiz_len * 1000.0,
            "x_range_m": [min(xs), max(xs)],
            "y_range_m": [min(ys), max(ys)],
            "z_range_m": [min(zs), max(zs)],
            "dir_xy": (ux, uy),
        }
    return out


def evaluate_coupling_beams(
    source: Mapping[str, Any],
    stages: Mapping[str, Any],
    *, covered_beams: set[str] | None = None,
) -> dict[str, Any]:
    """Classify and evaluate all 180 beams for coupling-beam role and TBDY 2018 §7.6.8 compliance."""
    geom_tables = (source.get("geometry_capture") or {}).get("tables") or {}
    b_conn = (geom_tables.get("BEAM_CONNECTIVITY") or {}).get("rows")
    c_conn = (geom_tables.get("COLUMN_CONNECTIVITY") or {}).get("rows") or []
    vs06_tables = (source.get("vs06_b1_geometry_source") or {}).get("table_reads") or {}
    w_tbl = vs06_tables.get("Wall Object Connectivity") or {}
    pt_tbl = vs06_tables.get("Point Object Connectivity") or {}
    if not b_conn or w_tbl.get("status") != "CAPTURED" or pt_tbl.get("status") != "CAPTURED":
        return {
            "schema": SCHEMA,
            "evaluated_count": 0,
            "satisfied_count": 0,
            "failed_count": 0,
            "blocked_count": 0,
            "outcome": "Physical coupling-beam classification and design required",
            "beams": [],
        }
    w_conn = w_tbl.get("rows") or []
    pt_rows = pt_tbl.get("rows") or []
    points = {r["UniqueName"]: (float(r["X"]), float(r["Y"]), float(r["Z"])) for r in pt_rows}

    roles = _coupling_roles(b_conn, w_conn, points)
    pre = source.get("preflight_inputs") if isinstance(source.get("preflight_inputs"), Mapping) else {}
    bd = source.get("building_design") if isinstance(source.get("building_design"), Mapping) else {}
    pb = source.get("project_basis") if isinstance(source.get("project_basis"), Mapping) else {}
    pb_pp = pb.get("project_parameters") if isinstance(pb.get("project_parameters"), Mapping) else {}
    cb_role_raw = bd.get("coupling_beam_role") or pre.get("coupling_beam_role")
    cb_role = str(cb_role_raw).strip().lower() if isinstance(cb_role_raw, str) else ""
    has_cb = pb_pp.get("has_coupling_beams") if "has_coupling_beams" in pb_pp else pb.get("has_coupling_beams")
    if cb_role == "none" or has_cb is False:
        b_conn_by_uid = {str(r.get("UniqueName")): r for r in b_conn if isinstance(r, Mapping) and r.get("UniqueName")}
        wall_to_wall_candidates = sorted(
            uid for uid, r in roles.items() if r.get("status") == "WALL_TO_WALL_ROLE_REVIEW"
        )
        na_records: list[dict[str, Any]] = []
        for uid in sorted(roles):
            role = roles[uid]
            if role.get("status") == "WALL_TO_WALL_ROLE_REVIEW":
                b_row = b_conn_by_uid.get(uid) or {}
                na_records.append({
                    "member_id": uid,
                    "label": str(b_row.get("BeamBay") or b_row.get("Label") or "").strip(),
                    "story": str(b_row.get("Story") or "").strip(),
                    "applicability": role["status"],
                    "structural_role": "WALL_TO_WALL_CANDIDATE_ROLE_NONE",
                    "status": "NOT_APPLICABLE",
                    "reason": "COUPLING_BEAM_ROLE_DECLARED_NONE",
                })
            else:
                na_records.append({
                    "member_id": uid,
                    "applicability": role["status"],
                    "status": "NOT_APPLICABLE",
                    "reason": "NO_TWO_DIRECT_WALL_SUPPORTS",
                })
        return {
            "schema": SCHEMA,
            "expected_beam_population": len(na_records),
            "not_applicable_count": len(na_records),
            "wall_to_wall_candidate_count": len(wall_to_wall_candidates),
            "role_review_count": 0,
            "coupling_beam_member_ids": [],
            "evaluated_count": 0,
            "satisfied_count": 0,
            "failed_count": 0,
            "blocked_count": 0,
            "coupling_beam_role": "NONE",
            "outcome": "NOT_APPLICABLE_NO_COUPLING_BEAMS",
            "beams": na_records,
        }
    walls = _wall_geometries(source, points)
    beam_r10 = (stages.get("beam_r10") or {}).get("beams") or []
    beam_map = {b["member_id"]: b for b in beam_r10}
    rowsets = (((source.get("column_axial") or {}).get("r10_source") or {}).get("beam_force_source") or {}).get("rowsets") or {}
    from .beam_independent_design import assigned_design_groups

    design_groups = assigned_design_groups(source, stages)
    all_cases = set(design_groups.get("gravity", ())) | set(design_groups.get("ductile", ()))
    seismic_cases = set(design_groups.get("ductile", ()))

    rect_sects = {
        r["Name"]: (float(r["t3"]) * 1000.0, float(r["t2"]) * 1000.0)
        for r in ((geom_tables.get("RECTANGULAR_SECTIONS") or {}).get("rows") or [])
    }
    f_assign = {
        r["UniqueName"]: r["AnalysisSect"]
        for r in ((geom_tables.get("FRAME_ASSIGNMENTS") or {}).get("rows") or [])
    }
    col_joints: dict[str, list[tuple[str, float]]] = {}
    for cr in c_conn:
        cid = cr.get("UniqueName")
        if not cid:
            continue
        dims = rect_sects.get(f_assign.get(cid, ""), (0.0, 0.0))
        min_side = min(dims)
        for end_k in ("UniquePtI", "UniquePtJ"):
            pt_id = cr.get(end_k)
            if pt_id:
                col_joints.setdefault(pt_id, []).append((cid, min_side))

    beam_vectors = {}
    for uid, b in beam_map.items():
        pi = points.get(b.get("point_i"))
        pj = points.get(b.get("point_j"))
        if pi is None or pj is None:
            continue
        dx, dy = pj[0] - pi[0], pj[1] - pi[1]
        L = math.hypot(dx, dy)
        beam_vectors[uid] = (pi, pj, dx / L if L > 0 else 0.0, dy / L if L > 0 else 0.0)

    from .beam_independent_design import _beam_fck_by_uid, _resolve_beam_fck

    records: list[dict[str, Any]] = []
    fck_by_uid = _beam_fck_by_uid(source, stages)
    evaluated_count = 0
    failed_count = 0
    blocked_count = 0

    b_conn_by_uid = {str(r.get("UniqueName")): r for r in b_conn if isinstance(r, Mapping) and r.get("UniqueName")}
    for uid in sorted(roles):
        role = roles[uid]
        if role["status"] != "WALL_TO_WALL_ROLE_REVIEW":
            records.append({
                "member_id": uid,
                "applicability": role["status"],
                "status": "NOT_APPLICABLE",
                "reason": "NO_TWO_DIRECT_WALL_SUPPORTS",
            })
            continue

        b = beam_map.get(uid)
        rs = rowsets.get(uid)

        def _beam_inputs_ready(member: Any, force_rs: Any) -> bool:
            if not isinstance(member, Mapping) or not isinstance(force_rs, Mapping):
                return False
            if uid not in beam_vectors:
                return False
            if covered_beams is not None and uid not in covered_beams:
                return False
            if not seismic_cases.intersection(force_rs.get("LoadCase") or ()):
                return False
            if not all(isinstance(force_rs.get(k), (list, tuple)) and force_rs.get(k) for k in ("LoadCase", "V2", "P", "T")):
                return False
            if (member.get("selected_design") or {}).get("status") not in {
                "CONDITIONAL_DESIGN_CALCULATED",
                "NUMERICAL_EXCEEDANCE",
            }:
                return False
            ends = member.get("ends")
            if not isinstance(ends, Mapping):
                return False
            for side in ("I", "J"):
                end_side = ends.get(side)
                if not isinstance(end_side, Mapping):
                    return False
                sel = end_side.get("engineer_selection")
                if not isinstance(sel, Mapping):
                    return False
                if "bars" in sel and not sel.get("bars"):
                    return False
                if not (_is_finite_num(sel.get("max_longitudinal_diameter_mm")) and float(sel["max_longitudinal_diameter_mm"]) > 0.0):
                    return False
                cap = sel.get("capacity")
                if not (
                    isinstance(cap, Mapping)
                    and _is_finite_num(cap.get("positive_m3_knm"))
                    and _is_finite_num(cap.get("negative_m3_knm"))
                ):
                    return False
            stirrups = member.get("engineer_stirrups")
            if not isinstance(stirrups, Mapping):
                return False
            if not (
                _is_finite_num(stirrups.get("effective_depth_mm"))
                and float(stirrups["effective_depth_mm"]) > 0.0
                and _is_finite_num(stirrups.get("vr_max_kn"))
                and float(stirrups["vr_max_kn"]) > 0.0
            ):
                return False
            for zone in ("confinement", "span"):
                z_map = stirrups.get(zone)
                if not (
                    isinstance(z_map, Mapping)
                    and _is_finite_num(z_map.get("vr_conservative_kn"))
                    and float(z_map["vr_conservative_kn"]) > 0.0
                ):
                    return False
            shear_ve = member.get("engineer_shear_ve")
            if not (isinstance(shear_ve, Mapping) and _is_finite_num(shear_ve.get("gravity_shear_vdy_kn"))):
                return False
            offs = member.get("end_offsets_mm")
            if not (isinstance(offs, Mapping) and _is_finite_num(offs.get("I")) and _is_finite_num(offs.get("J"))):
                return False
            if not (
                _is_finite_num(member.get("clear_span_mm"))
                and _is_finite_num(member.get("length_mm"))
                and _is_finite_num(member.get("width_mm"))
                and float(member["width_mm"]) > 0.0
                and _is_finite_num(member.get("height_mm"))
                and float(member["height_mm"]) > 0.0
                and _is_finite_num(member.get("fyk_mpa"))
                and float(member["fyk_mpa"]) > 0.0
            ):
                return False
            return True

        if not _beam_inputs_ready(b, rs):
            blocked_count += 1
            b_row = b_conn_by_uid.get(uid) or {}
            sect_name = str(b.get("section") or f_assign.get(uid) or "").strip() if b else str(f_assign.get(uid) or "").strip()
            w_mm = float(b["width_mm"]) if (b and b.get("width_mm")) else (rect_sects[sect_name][1] if sect_name in rect_sects else None)
            h_mm = float(b["height_mm"]) if (b and b.get("height_mm")) else (rect_sects[sect_name][0] if sect_name in rect_sects else None)
            ln_over_h_geom: float | None = None
            ln_basis: str | None = None
            if h_mm and h_mm > 0.0:
                if uid in beam_vectors:
                    pi_g, pj_g, _, _ = beam_vectors[uid]
                    cl_mm = math.dist(pi_g, pj_g) * 1000.0
                    offs = (b.get("end_offsets_mm") if b else None) or {}
                    ln_geom_mm = cl_mm - float(offs.get("I") or 0.0) - float(offs.get("J") or 0.0)
                    if ln_geom_mm > 0.0:
                        ln_over_h_geom = ln_geom_mm / h_mm
                        ln_basis = "GEOMETRIC_CENTERLINE_MINUS_OFFSETS"
                elif b_row.get("UniquePtI") in points and b_row.get("UniquePtJ") in points:
                    cl_mm = math.dist(points[b_row["UniquePtI"]], points[b_row["UniquePtJ"]]) * 1000.0
                    if cl_mm > 0.0:
                        ln_over_h_geom = cl_mm / h_mm
                        ln_basis = "GEOMETRIC_CENTERLINE_UNADJUSTED"
            records.append({
                "member_id": uid,
                "label": str((b.get("label") if b else None) or b_row.get("BeamBay") or b_row.get("Label") or "").strip(),
                "story": str((b.get("story") if b else None) or b_row.get("Story") or "").strip(),
                "section": sect_name,
                "width_mm": w_mm,
                "height_mm": h_mm,
                "end_wall_ids": {"I": list(role["ends"][0]), "J": list(role["ends"][1])},
                "ln_over_h_physical": ln_over_h_geom,
                "ln_over_h_basis": ln_basis,
                "applicability": role["status"],
                "status": "HOLD",
                "reason": "SELECTED_BEAM_DESIGN_OR_FORCES_UNAVAILABLE",
            })
            continue

        pi, pj, ux, uy = beam_vectors[uid]
        z_beam = pi[2]
        bw = float(b["width_mm"])
        h = float(b["height_mm"])
        fck = _resolve_beam_fck(uid, b, fck_by_uid)
        if fck is None:
            blocked_count += 1
            records.append({
                "member_id": uid,
                "applicability": role["status"],
                "status": "HOLD",
                "reason": "BEAM_CONCRETE_FCK_UNRESOLVED",
            })
            continue
        fcd = fck / 1.5
        fctd = 0.35 * math.sqrt(fck) / 1.5
        fyd = float(b["fyk_mpa"]) / 1.15
        d_eff = float(b["engineer_stirrups"]["effective_depth_mm"])

        end_details: dict[str, Any] = {}
        face_deductions_mm = {"I": 0.0, "J": 0.0}
        coplanar_above_floor = {"I": False, "J": False}

        for s_idx, side in enumerate(("I", "J")):
            jid = b["point_" + side.lower()]
            pt = pi if side == "I" else pj
            outward = (ux, uy) if side == "I" else (-ux, -uy)
            wids = role["ends"][s_idx]
            coplanar_walls = []
            perp_walls = []
            for wid in wids:
                w = walls.get(wid)
                if w is None:
                    continue
                dot = abs(ux * w["dir_xy"][0] + uy * w["dir_xy"][1])
                if dot >= 0.99:
                    coplanar_walls.append(w)
                    if w["z_range_m"][1] > z_beam + 1e-4:
                        coplanar_above_floor[side] = True
                elif dot <= 0.01:
                    perp_walls.append(w)
            col_hits = col_joints.get(jid, [])
            col_half = max((c_side / 2.0 for _, c_side in col_hits), default=0.0)
            perp_half = max((w["thickness_mm"] / 2.0 for w in perp_walls), default=0.0)
            face_deductions_mm[side] = max(float(b["end_offsets_mm"][side]), col_half, perp_half)

            # Check collinear opposite beam for straight pass-through continuity
            collinear_beams = []
            for obid, (opi, opj, oux, ouy) in beam_vectors.items():
                if obid == uid or abs(opi[2] - z_beam) > 1e-5:
                    continue
                if math.dist(pt, opi) < 1e-5:
                    ovec = (oux, ouy)
                elif math.dist(pt, opj) < 1e-5:
                    ovec = (-oux, -ouy)
                else:
                    continue
                if ovec[0] * outward[0] + ovec[1] * outward[1] < -0.99:
                    collinear_beams.append(obid)

            sel = b["ends"][side]["engineer_selection"]
            max_d = float(sel["max_longitudinal_diameter_mm"])
            bond = _ts500_bond_lengths_mm(max_d, fyd, fctd)
            if collinear_beams:
                anch_mode = "CONTINUOUS_THROUGH_WALL_INTO_COLLINEAR_BEAM"
                avail_mm = min(float(beam_map[obid]["length_mm"]) for obid in collinear_beams)
                req_mm = bond["lb_pos2_mm"]
                anch_ok = avail_mm >= req_mm
            elif col_hits and max(c_side for _, c_side in col_hits) - 40.0 >= bond["tbdy_hook_a_req_pos2_mm"]:
                anch_mode = "STANDARD_90_DEG_HOOK_IN_COLUMN_CORE"
                avail_mm = max(c_side for _, c_side in col_hits) - 40.0
                req_mm = bond["tbdy_hook_a_req_pos2_mm"]
                anch_ok = True
            elif coplanar_walls and max(w["length_mm"] for w in coplanar_walls) - 40.0 >= bond["coplanar_wall_1_5_lb_pos2_mm"]:
                anch_mode = "STRAIGHT_DEVELOPMENT_IN_COPLANAR_WALL"
                avail_mm = max(w["length_mm"] for w in coplanar_walls) - 40.0
                req_mm = bond["coplanar_wall_1_5_lb_pos2_mm"]
                anch_ok = True
            else:
                anch_mode = "INSUFFICIENT_WALL_EMBEDMENT"
                avail_mm = max([perp_half * 2.0 - 40.0, 0.0])
                req_mm = bond["tbdy_hook_a_req_pos2_mm"]
                anch_ok = False

            end_details[side] = {
                "joint_id": jid,
                "wall_ids": wids,
                "coplanar_wall_ids": [w["wall_id"] for w in coplanar_walls],
                "perpendicular_wall_ids": [w["wall_id"] for w in perp_walls],
                "column_ids": [cid for cid, _ in col_hits],
                "collinear_opposite_beam_ids": collinear_beams,
                "physical_face_deduction_mm": face_deductions_mm[side],
                "max_bar_diameter_mm": max_d,
                "anchorage_mode": anch_mode,
                "available_development_mm": avail_mm,
                "required_development_mm": req_mm,
                "anchorage_satisfied": anch_ok,
            }

        ln_model_mm = float(b["clear_span_mm"])
        ln_phys_mm = float(b["length_mm"]) - face_deductions_mm["I"] - face_deductions_mm["J"]
        if ln_phys_mm <= 0.0:
            blocked_count += 1
            records.append({
                "member_id": uid,
                "label": str(b.get("label") or "").strip(),
                "story": str(b.get("story") or "").strip(),
                "section": str(b.get("section") or b.get("section_name") or f_assign.get(uid) or "").strip(),
                "width_mm": bw,
                "height_mm": h,
                "end_wall_ids": {"I": list(role["ends"][0]), "J": list(role["ends"][1])},
                "ln_over_h_physical": None,
                "ln_over_h_basis": "NONPOSITIVE_PHYSICAL_CLEAR_SPAN",
                "applicability": role["status"],
                "status": "HOLD",
                "reason": "NONPOSITIVE_PHYSICAL_CLEAR_SPAN",
            })
            continue
        ln_over_h_phys = ln_phys_mm / h if h > 0 else 0.0
        coplanar_coupled_opening = coplanar_above_floor["I"] and coplanar_above_floor["J"]
        structural_role = (
            "IN_PLANE_COUPLED_SHEAR_WALL_SPANDREL"
            if coplanar_coupled_opening
            else "OUT_OF_PLANE_OR_BASEMENT_TOP_WALL_SUPPORTED_FRAME_BEAM"
        )

        # Native force checks across all 11 assigned combinations
        vd_max = max(abs(float(v)) for lc, v in zip(rs["LoadCase"], rs["V2"]) if lc in all_cases)
        vd_seis = max(abs(float(v)) for lc, v in zip(rs["LoadCase"], rs["V2"]) if lc in seismic_cases)
        p_max = max(abs(float(p)) for lc, p in zip(rs["LoadCase"], rs["P"]) if lc in all_cases)
        t_max = max(abs(float(t)) for lc, t in zip(rs["LoadCase"], rs["T"]) if lc in all_cases)

        # Physical clear-span capacity shear Ve_phys
        capi = b["ends"]["I"]["engineer_selection"]["capacity"]
        capj = b["ends"]["J"]["engineer_selection"]["capacity"]
        ve_sway_r = 1.4 * (abs(float(capi["negative_m3_knm"])) + abs(float(capj["positive_m3_knm"]))) / (ln_phys_mm / 1000.0)
        ve_sway_l = 1.4 * (abs(float(capi["positive_m3_knm"])) + abs(float(capj["negative_m3_knm"]))) / (ln_phys_mm / 1000.0)
        vdy = float(b["engineer_shear_ve"]["gravity_shear_vdy_kn"])
        ve_phys = max(ve_sway_r, ve_sway_l) + vdy

        # TBDY 2018 §7.6.8.2 Eq. (7.20): ln/h > 2.0 OR V <= 1.5 * bw * d * fctd allows Chapter 7.4 ductile beam rules.
        # Diagonal reinforcement (Eq. 7.21) is required only when BOTH conditions fail.
        tbdy_7_6_8_shear_limit_kn = 1.5 * bw * d_eff * fctd / 1000.0
        eq_7_22_shear_upper_limit_kn = 0.85 * bw * d_eff * math.sqrt(fck) / 1000.0
        gov_shear_kn = max(vd_max, ve_phys)
        qualifies_7_4_beam_rules = (ln_over_h_phys > 2.0) or (gov_shear_kn <= tbdy_7_6_8_shear_limit_kn)
        diagonal_bundle_required = not qualifies_7_4_beam_rules
        diagonal_reinforcement = (
            size_coupling_beam_diagonal_rebar(
                ve_kn=gov_shear_kn,
                ln_mm=ln_phys_mm,
                h_mm=h,
                bw_mm=bw,
                fyd_mpa=fyd,
            )
            if diagonal_bundle_required
            else {"required": False, "status": "NOT_REQUIRED_7_4_RULES_APPLY"}
        )

        vr_conf = float(b["engineer_stirrups"]["confinement"]["vr_conservative_kn"])
        vr_span = float(b["engineer_stirrups"]["span"]["vr_conservative_kn"])
        vr_web = float(b["engineer_stirrups"]["vr_max_kn"])
        st_mm3 = (min(bw, h) ** 2) * max(bw, h) / 3.0
        tcr_knm = 0.65 * fctd * st_mm3 / 1e6
        axial_limit_kn = 0.10 * bw * h * fck / 1000.0

        failures: list[str] = []
        if ln_phys_mm <= 0:
            failures.append("NONPOSITIVE_PHYSICAL_CLEAR_SPAN")
        if diagonal_bundle_required:
            failures.append("TBDY_7_6_8_2_DIAGONAL_CAGE_REQUIRED")
        if gov_shear_kn > eq_7_22_shear_upper_limit_kn:
            failures.append("TBDY_7_6_8_2_EQ_7_22_SHEAR_UPPER_LIMIT_EXCEEDED")
        if ve_phys > min(vr_conf, vr_span, vr_web):
            failures.append("PHYSICAL_CLEAR_SPAN_VE_EXCEEDS_VR")
        if p_max > axial_limit_kn:
            failures.append("TBDY_7_4_1_2_AXIAL_LIMIT_EXCEEDED")
        if t_max > tcr_knm:
            failures.append("CRACKING_TORSION_EXCEEDED_ON_WALL_BEAM")
        if not all(end_details[s]["anchorage_satisfied"] for s in ("I", "J")):
            failures.append("WALL_SUPPORT_ANCHORAGE_INSUFFICIENT")

        if failures:
            failed_count += 1
            status = "NUMERICAL_EXCEEDANCE"
        else:
            evaluated_count += 1
            status = "TBDY_7_6_8_QUALIFIED_FRAME_BEAM_DESIGN"

        records.append({
            "member_id": uid,
            "label": b["label"],
            "story": b["story"],
            "applicability": role["status"],
            "structural_role": structural_role,
            "width_mm": bw,
            "height_mm": h,
            "fck_mpa": fck,
            "model_clear_span_mm": ln_model_mm,
            "physical_clear_span_mm": ln_phys_mm,
            "ln_over_h_physical": ln_over_h_phys,
            "vd_max_kn": vd_max,
            "vd_seismic_max_kn": vd_seis,
            "ve_physical_kn": ve_phys,
            "tbdy_7_6_8_1_shear_threshold_kn": tbdy_7_6_8_shear_limit_kn,
            "eq_7_22_shear_upper_limit_kn": eq_7_22_shear_upper_limit_kn,
            "tbdy_7_6_8_1_shear_ratio": gov_shear_kn / tbdy_7_6_8_shear_limit_kn,
            "qualifies_for_tbdy_7_4_ductile_beam": qualifies_7_4_beam_rules,
            "diagonal_reinforcement_required": diagonal_bundle_required,
            "diagonal_reinforcement": diagonal_reinforcement,
            "vr_confinement_kn": vr_conf,
            "ve_over_vr_confinement": ve_phys / vr_conf,
            "max_axial_kn": p_max,
            "axial_over_0_10_ac_fck": p_max / axial_limit_kn,
            "max_torsion_knm": t_max,
            "tcr_ignore_knm": tcr_knm,
            "ends": end_details,
            "failures": failures,
            "status": status,
        })

    total_calculated = evaluated_count + failed_count
    na_count = sum(r["status"] == "NOT_APPLICABLE" for r in records)
    ln_h_vals = [float(r["ln_over_h_physical"]) for r in records if r.get("ln_over_h_physical") is not None]
    min_ln_h = min(ln_h_vals) if ln_h_vals else None
    ln_h_note = f"min ln/h = {min_ln_h:.2f}, " if min_ln_h is not None else ""
    outcome = (
        "NUMERICAL_EXCEEDANCE"
        if failed_count
        else "HOLD"
        if blocked_count
        else f"{evaluated_count} wall-to-wall beams classified and qualified under TBDY 7.6.8.1 / 7.4 ({ln_h_note}Ve <= 1.5 bw d fctd); {na_count} non-wall-spanning beams not applicable"
    )
    coupling_ids = sorted(
        uid for uid, r in roles.items() if r.get("status") == "WALL_TO_WALL_ROLE_REVIEW"
    )
    return {
        "schema": SCHEMA,
        "expected_beam_population": len(records),
        "not_applicable_count": na_count,
        "role_review_count": len(coupling_ids),
        "coupling_beam_member_ids": coupling_ids,
        "evaluated_count": total_calculated,
        "satisfied_count": evaluated_count,
        "failed_count": failed_count,
        "blocked_count": blocked_count,
        "outcome": outcome,
        "beams": records,
    }
