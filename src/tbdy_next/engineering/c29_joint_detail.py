"""Complete 3D constructible reinforcement & joint takeoff for the 3-storey C29 stack (GAP-011 / GAP-012)."""
from __future__ import annotations

from collections import Counter, defaultdict
import math
from typing import Any, Mapping

from ..column_engine.section_capacity import Bar, Material, Section, _Curve, perimeter
from .design_scenario import _digest
from .coupling_beam_design import _ts500_bond_lengths_mm, _wall_geometries

SCHEMA = "tbdy.next.c29-3d-joint-detail.v1"
HOOP_Z_OFFSETS_MM = (-322.0, -238.0, -152.0, -76.0, 0.0, 76.0, 152.0, 238.0, 322.0)


def segment_distance_3d(
    p1: tuple[float, float, float],
    p2: tuple[float, float, float],
    q1: tuple[float, float, float],
    q2: tuple[float, float, float],
) -> float:
    """Exact minimum Euclidean distance between two 3D line segments [p1, p2] and [q1, q2]."""
    u = (p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2])
    v = (q2[0] - q1[0], q2[1] - q1[1], q2[2] - q1[2])
    w = (p1[0] - q1[0], p1[1] - q1[1], p1[2] - q1[2])
    a = u[0] * u[0] + u[1] * u[1] + u[2] * u[2]
    b = u[0] * v[0] + u[1] * v[1] + u[2] * v[2]
    c = v[0] * v[0] + v[1] * v[1] + v[2] * v[2]
    d = u[0] * w[0] + u[1] * w[1] + u[2] * w[2]
    e = v[0] * w[0] + v[1] * w[1] + v[2] * w[2]
    det = a * c - b * b
    sd, td = det, det
    if det < 1e-12:
        sn, sd = 0.0, 1.0
        tn, td = e, c
    else:
        sn = b * e - c * d
        tn = a * e - b * d
        if sn < 0.0:
            sn = 0.0
            tn = e
            td = c
        elif sn > sd:
            sn = sd
            tn = e + b
            td = c
    if tn < 0.0:
        tn = 0.0
        if -d < 0.0:
            sn = 0.0
        elif -d > a:
            sn = sd
        else:
            sn = -d
            sd = a
    elif tn > td:
        tn = td
        if (-d + b) < 0.0:
            sn = 0.0
        elif (-d + b) > a:
            sn = sd
        else:
            sn = -d + b
            sd = a
    sc = 0.0 if abs(sn) < 1e-12 else sn / sd
    tc = 0.0 if abs(tn) < 1e-12 else tn / td
    dx = w[0] + sc * u[0] - tc * v[0]
    dy = w[1] + sc * u[1] - tc * v[1]
    dz = w[2] + sc * u[2] - tc * v[2]
    return math.sqrt(dx * dx + dy * dy + dz * dz)


def assign_registered_joint_bars(
    selection: Mapping[str, Any],
    b_mm: float,
    *,
    is_y_beam: bool,
    y_outer_layer: bool = True,
) -> list[tuple[float, float, int]]:
    """Place exact selected beam bars into C29 clear column-bay lanes with orthogonal layer stepping."""
    lanes = [-213.75, -128.25, -42.75, 42.75, 128.25, 213.75] if b_mm >= 600.0 else [-128.25, -42.75, 42.75, 128.25]
    pairs = [(lanes[0], lanes[-1]), (lanes[1], lanes[-2])] + ([(lanes[2], lanes[-3])] if len(lanes) == 6 else [])
    outer_flag = is_y_beam if y_outer_layer else (not is_y_beam)
    placed: list[tuple[float, float, int]] = []
    for is_top, c_key, a_key in (
        (True, "top_continuous", "top_additional"),
        (False, "bottom_continuous", "bottom_additional"),
    ):
        sign = 1.0 if is_top else -1.0
        cc, cd = int(selection[c_key]["count"]), int(selection[c_key]["diameter_mm"])
        ac, ad = int(selection[a_key]["count"]), int(selection[a_key]["diameter_mm"])
        z0 = sign * (290.0 if outer_flag else 261.0)
        z1 = sign * (205.0 if outer_flag else 180.0)
        placed.append((z0, pairs[0][0], cd))
        placed.append((z0, pairs[0][1], cd))
        rem = [cd] * (cc - 2) + [ad] * ac
        p_idx = 1
        while len(rem) >= 2 and p_idx < len(pairs):
            placed.append((z0, pairs[p_idx][0], rem.pop(0)))
            placed.append((z0, pairs[p_idx][1], rem.pop(0)))
            p_idx += 1
        if rem:
            r1_idx = 0
            while len(rem) >= 2:
                placed.append((z1, pairs[r1_idx][0], rem.pop(0)))
                placed.append((z1, pairs[r1_idx][1], rem.pop(0)))
                r1_idx += 1
            if rem:
                placed.append((z1, 42.75, rem.pop(0)))
    return placed


def check_joint_3d_congestion(
    col_bars: tuple[Bar, ...],
    beam_entries: list[tuple[str, bool, tuple[float, float], list[tuple[float, float, int]]]],
    *,
    is_roof: bool,
    include_hoops: bool = True,
    continuations: Mapping[str, str] | None = None,
    crosstie_offsets_mm: tuple[float, float] | None = None,
) -> dict[str, Any]:
    """Compute exact 3D minimum surface-to-surface clearance over all column, beam, hoop, and crosstie segments."""
    z_c = -350.0
    z_col_top = -40.0 if is_roof else 100.0
    segs: list[tuple[str, tuple[float, float, float], tuple[float, float, float], float]] = []
    for idx, cb in enumerate(col_bars):
        segs.append((f"COL_{idx}", (cb.x2, cb.x3, -750.0), (cb.x2, cb.x3, z_col_top), math.sqrt(cb.area/math.pi)))
    for bid, is_y, span_range, placed in beam_entries:
        for b_idx, (zr, lat, d_mm) in enumerate(placed):
            z_abs = z_c + zr
            if not is_y:
                p1, p2 = (span_range[0], lat, z_abs), (span_range[1], lat, z_abs)
            else:
                p1, p2 = (lat, span_range[0], z_abs), (lat, span_range[1], z_abs)
            segs.append((f"BEAM_{bid}_{b_idx}", p1, p2, 0.5 * d_mm))
    if include_hoops:
        for hz in HOOP_Z_OFFSETS_MM:
            z_abs = z_c + hz
            segs.append((f"HOOP_X1_{hz}", (-355.0, -355.0, z_abs), (355.0, -355.0, z_abs), 5.0))
            segs.append((f"HOOP_X2_{hz}", (-355.0, 355.0, z_abs), (355.0, 355.0, z_abs), 5.0))
            segs.append((f"HOOP_Y1_{hz}", (-355.0, -355.0, z_abs), (-355.0, 355.0, z_abs), 5.0))
            segs.append((f"HOOP_Y2_{hz}", (355.0, -355.0, z_abs), (355.0, 355.0, z_abs), 5.0))
            dx, dy = crosstie_offsets_mm if crosstie_offsets_mm is not None else (0.0, -12.0 if hz > 0 else 12.0)
            for ct_pos in (-156.0, 15.0, 186.0):
                segs.append((f"CT_X_{hz}_{ct_pos}", (-355.0, ct_pos, z_abs+dx), (355.0, ct_pos, z_abs+dx), 5.0))
                segs.append((f"CT_Y_{hz}_{ct_pos}", (ct_pos, -355.0, z_abs+dy), (ct_pos, 355.0, z_abs+dy), 5.0))

    min_clear = math.inf
    governing = None
    witness = None
    exemptions = []
    physical_ids = continuations or {}
    clash_count = 0
    clash_families = Counter()
    for i in range(len(segs)):
        r1, p1, p2, rad1 = segs[i]
        for j in range(i + 1, len(segs)):
            r2, q1, q2, rad2 = segs[j]
            clear = segment_distance_3d(p1, p2, q1, q2) - (rad1 + rad2)
            shared = {p1, p2}.intersection((q1, q2))
            reason = None
            if (r1.startswith("HOOP_") and r2.startswith("HOOP_") and shared
                    and r1.rsplit("_",1)[1] == r2.rsplit("_",1)[1]):
                reason = "ADJACENT_LEGS_OF_SAME_CLOSED_HOOP"
            elif r1.startswith("COL_") and r2.startswith("HOOP_") and abs(clear) <= 1e-6:
                reason = "TANGENT_COLUMN_BAR_TO_ENCLOSING_HOOP"
            elif (physical_ids.get(r1) and physical_ids.get(r1) == physical_ids.get(r2)
                  and len(shared) == 1 and rad1 == rad2):
                node = next(iter(shared))
                left = p1 if p2 == node else p2
                right = q1 if q2 == node else q2
                if math.isclose(math.dist(left, right), math.dist(left, node)+math.dist(node, right),
                                rel_tol=0, abs_tol=1e-9):
                    reason = "SAME_SELECTED_THROUGH_BAR:" + physical_ids[r1]
            if reason:
                exemptions.append([r1, r2, reason])
                continue
            if clear < -1e-6:
                clash_count += 1
                clash_families["/".join((r1.split("_", 1)[0], r2.split("_", 1)[0]))] += 1
            if clear < min_clear:
                min_clear = clear
                governing = [r1, r2, round(clear, 4)]
                witness = [{"id": name, "start_mm": start, "end_mm": end, "radius_mm": radius}
                           for name,start,end,radius in (segs[i], segs[j])]
    total_pairs = len(segs)*(len(segs)-1)//2
    return {
        "segment_count": len(segs),
        "expected_pairs": total_pairs, "checked_pairs": total_pairs-len(exemptions),
        "exempt_pairs": exemptions, "critical_segments": witness,
        "clash_pair_count": clash_count,
        "clash_families": dict(clash_families),
        "min_nonbearing_clearance_mm": min_clear if governing else None,
        "governing_pair": governing,
        "collision_free": bool(total_pairs) and clash_count == 0,
    }


def _fabrication_trial(jid, entries, beams, columns, is_roof, bond_strengths, tie, section):
    """Dimension a straight-bar trial. An untraced termination never becomes a through bar."""
    half_core = section["t2_mm"] / 2
    cover_mm = section["cover_to_tie_mm"]
    slots = defaultdict(list)
    for uid, is_y, interval, bars in entries:
        seen = Counter()
        for index, (z, lane, dia) in enumerate(bars):
            face = "top" if z > 0 else "bottom"
            role = "MAIN" if seen[face] < 2 else "ADDITIONAL"
            seen[face] += 1
            slots[(is_y, z, lane, dia, face, role)].append((uid, index, interval))
    labels, marks, unpaired = {}, [], []
    for (is_y, z, lane, dia, face, role), ends in slots.items():
        left = [b for b in ends if b[2][1] == 0]
        right = [b for b in ends if b[2][0] == 0]
        if len(left) != 1 or len(right) != 1:
            unpaired.extend(f"BEAM_{uid}_{index}" for uid, index, _ in ends)
            continue
        uid_i, uid_j = left[0][0], right[0][0]
        lb = _ts500_bond_lengths_mm(dia, *bond_strengths)["lb_pos2_mm"]
        projected = max(50.0 * dia, lb) if face == "bottom" else lb
        if role == "MAIN":
            extents = [half_core + float(beams[u]["clear_span_mm"]) for u in (uid_i, uid_j)]
        else:
            extents = [half_core + projected] * 2
        if any(dist-half_core > beams[uid]["clear_span_mm"] for dist, uid in zip(extents, (uid_i, uid_j))):
            unpaired.extend(f"BEAM_{uid}_{index}" for uid, index, _ in ends)
            continue
        mark = f"{jid}-{'Y' if is_y else 'X'}-{len(marks)+1}"
        ids = [f"BEAM_{uid}_{index}" for uid, index, _ in ends]
        labels.update({key: mark for key in ids})
        marks.append({"mark": mark, "segments": ids, "diameter_mm": dia, "role": role, "face": face,
                      "axis": "Y" if is_y else "X", "lane_mm": lane, "elevation_from_beam_centre_mm": z,
                      "start_from_joint_mm": -extents[0], "end_from_joint_mm": extents[1],
                      "minimum_development_mm": projected,
                      "both_clear_spans_fit_proposed_development": min(extents) - half_core >= projected - 1e-9})
    # Elevation offsets move distinct straight shanks. Their hooks still need actual bend paths.
    offset = tie["tie_diameter_mm"] + 2.0
    trials = []
    for offsets in ((-offset, offset), (offset, -offset)):
        check = check_joint_3d_congestion(columns, entries, is_roof=is_roof, continuations=labels,
                                         crosstie_offsets_mm=offsets)
        trials.append((check, offsets))
    best, offsets = min(trials, key=lambda t: (t[0]["clash_pair_count"], -t[0]["min_nonbearing_clearance_mm"]))
    # Close a 135-degree hook around the corner at the specified cover. The 45-degree
    # radial line lies inside the bend, giving an exact radial surface distance.
    hoop_d = tie["tie_diameter_mm"]
    inside_d = 5.0 * hoop_d
    radius = (inside_d + hoop_d) / 2.0
    tangent = half_core - cover_mm - hoop_d/2
    arc_centre = tangent - radius
    bar = max(columns, key=lambda b: b.x2 + b.x3)
    bar_radius = math.sqrt(bar.area / math.pi)
    radial_gap = radius - math.hypot(bar.x2-arc_centre, bar.x3-arc_centre) - hoop_d/2 - bar_radius
    tangent_limit = arc_centre + (radius - hoop_d/2 - bar_radius)/math.sqrt(2)
    return {"status": "FABRICATION_TRIAL_NOT_ADOPTED", "proposed_marks": marks, "unpaired_end_segments": unpaired,
            "straight_check_joint_coordinate_range_mm": [-500.0, 500.0],
            "shank_offsets_mm": list(offsets), "straight_clash_count": best["clash_pair_count"],
            "straight_clash_families": best["clash_families"], "straight_min_clearance_mm": best["min_nonbearing_clearance_mm"],
            "corner_hook": {"inside_bend_diameter_mm": inside_d, "centreline_radius_mm": radius,
                            "clear_cover_mm": cover_mm, "arc_centre_xy_mm": [arc_centre]*2,
                            "bar_centre_xy_mm": [bar.x2, bar.x3], "bar_diameter_mm": 2*bar_radius,
                            "surface_clearance_mm": radial_gap, "diagonal_tangency_coordinate_mm": tangent_limit},
            "outstanding": ["UNPAIRED_BAR_TERMINATION_AND_DEVELOPMENT"] * bool(unpaired) +
                ["CLOSED_HOOP_CORNER_BEND_INTERFERENCE"] * (radial_gap < 0) +
                ["CROSSTIE_HOOK_RETURN_PATHS", "SPAN_CUTOFF_AND_REMOTE_TERMINATIONS"]}


def evaluate_c29_joint_detail(
    source: Mapping[str, Any],
    stages: Mapping[str, Any],
    confinement: Mapping[str, Any],
    *, covered_beams: set[str] | None = None,
) -> dict[str, Any]:
    """Build and verify the 3-storey C29 column-joint-beam 3D takeoff (members 225, 142, 64; joints 934, 40, 6, 25)."""
    vs06_tables = (source.get("vs06_b1_geometry_source") or {}).get("table_reads") or {}
    pt_tbl = vs06_tables.get("Point Object Connectivity") or {}
    r10_cols = (stages.get("r10_live") or {}).get("per_member") or {}
    conf_cols = {r["member_id"]: r for r in (confinement.get("columns") or [])}
    if (
        pt_tbl.get("status") != "CAPTURED"
        or not {"225", "142", "64"}.issubset(r10_cols)
        or not {"225", "142", "64"}.issubset(conf_cols)
        or "foundation_continuation" not in conf_cols.get("225", {})
        or any("schedule" not in conf_cols[cid] for cid in ("225", "142", "64"))
    ):
        return {
            "schema": SCHEMA,
            "status": "NOT_APPLICABLE_OUTSIDE_C29_STACK",
            "columns": [],
            "joints": [],
            "connected_beams": [],
        }
    points = {
        r["UniqueName"]: (float(r["X"]), float(r["Y"]), float(r["Z"]))
        for r in (pt_tbl.get("rows") or [])
    }
    walls = _wall_geometries(source, points)
    geom_tables = (source.get("geometry_capture") or {}).get("tables") or {}
    col_joints: dict[str, list[str]] = defaultdict(list)
    for cr in (geom_tables.get("COLUMN_CONNECTIVITY") or {}).get("rows") or []:
        col_joints[cr["UniquePtI"]].append(cr["UniqueName"])
        col_joints[cr["UniquePtJ"]].append(cr["UniqueName"])

    beam_map = {b["member_id"]: b for b in ((stages.get("beam_r10") or {}).get("beams") or [])}
    rowsets = (((source.get("column_axial") or {}).get("r10_source") or {}).get("beam_force_source") or {}).get("rowsets") or {}
    design_groups = ((source.get("analysis_basis") or {}).get("design_groups") or {})
    all_cases = set(design_groups.get("gravity", ())) | set(design_groups.get("ductile", ()))

    column_bars = {}
    def open_detail(reason):
        return {"schema": SCHEMA, "status": "C29_GEOMETRY_OR_CAGE_UNBOUND", "reason": reason,
                "columns": [], "joints": [], "connected_beams": [], "selection_role": "ALGORITHM_SELECTED_CANDIDATE",
                "original_project_approval": "NOT_GRANTED"}
    engaged_indices = [0, 2, 4, 6, 8]
    native_sections = {r["member_id"]: r.get("section_evidence") or {}
                       for r in (stages.get("column_pmm") or {}).get("members", ())}
    local_results = (stages.get("r08_local_slenderness") or {}).get("per_member") or {}

    fck = 35.0
    fcd = fck / 1.5
    fctd = 0.35 * math.sqrt(fck) / 1.5
    fyd = 500.0 / 1.15
    col_bond = _ts500_bond_lengths_mm(16.0, fyd, fctd)

    # 1. Column stack & mat base 934 audit
    c29_members = []
    for cid, story in (("225", "+0.00"), ("142", "+4.50"), ("64", "+9.00")):
        sel = r10_cols[cid]["engineer_column_selection"]["selected"]
        tr = sel["selected_transverse"]
        conf = conf_cols[cid]
        inset = sel.get("corner_inset_mm", 0.0)
        section = native_sections.get(cid, {})
        if inset and (section.get("t2_mm"), section.get("t3_mm"), section.get("cover_to_tie_mm")) != (800, 800, 40):
            return open_detail("C29_SELECTED_CAGE_AND_NATIVE_COVER_UNBOUND:" + cid)
        bars, _, col_clear_mm = perimeter(800., 800., 40., 10., 16., 9, 9, corner_inset_mm=inset)
        if inset and [[b.x2, b.x3] for b in bars] != sel.get("bar_positions_mm"):
            return open_detail("SELECTED_AND_DETAILED_CORNERS_DIFFER:" + cid)
        column_bars[cid] = bars
        # The first nine bars on the positive local-3 face include its two inset corners.
        face_bars = bars[1:18:2]
        restrained_spacing_mm = max(math.dist((face_bars[i].x2, face_bars[i].x3),
                                               (face_bars[j].x2, face_bars[j].x3))
                                     for i, j in zip(engaged_indices, engaged_indices[1:]))
        expected_joints = {"225": ["934","40"], "142": ["40","6"], "64": ["6","25"]}
        if (r10_cols[cid]["engineer_column_selection"]["section_sides_mm"] != [800,800]
                or (sel["diameter_mm"], sel["bar_count"], sel["num_bars_2_dir"], sel["num_bars_3_dir"]) != (16,32,9,9)
                or (tr["tie_diameter_mm"], tr["legs_v2"], tr["legs_v3"]) != (10,5,5)
                or not math.isclose(sel["minimum_clear_spacing_mm"], col_clear_mm)
                or conf.get("face_joints") != expected_joints[cid]):
            return open_detail("COLUMN_CAGE_OR_STACK_IDENTITY:" + cid)
        corner_layout = {}
        if inset:
            static_rows = local_results.get(cid, {}).get("magnified_selected_pmm") or {}
            cut = static_rows.get("governing_station") or {}
            corner_layout["corner_layout"] = {
                "inset_per_axis_mm": inset, "cover_to_tie_mm": section["cover_to_tie_mm"],
                "corner_centres_mm": [[bars[i].x2, bars[i].x3] for i in (0, 1, 16, 17)],
                "minimum_clear_spacing_mm": col_clear_mm, "area_mm2": sel["area_mm2"],
                "static_governing_cut": {k: cut.get(k) for k in (
                    "combination", "step_type", "step_number", "analysis_element_id", "object_station_m",
                    "element_station_m", "nd_kn", "magnified_m2_design_knm", "magnified_m3_design_knm",
                    "radial_capacity_knm", "utilization")},
            }
        c29_members.append({
            "member_id": cid,
            "story": story,
            "cage_label": sel["label"],
            **corner_layout,
            "rho": sel["rho"],
            "as_ge_0_01_ac": sel["area_mm2"] >= 0.01 * 800.0 * 800.0,
            "tie_label": tr["confinement_label"],
            "effective_legs_v2_v3": [tr["legs_v2"], tr["legs_v3"]],
            "engaged_bar_indices_per_axis": engaged_indices,
            "restrained_bar_spacing_a_mm": restrained_spacing_mm,
            "limit_25_phi_tie_mm": 25.0 * float(tr["tie_diameter_mm"]),
            "hook_angle_deg": 135,
            "inside_bend_diameter_mm": 5.0 * float(tr["tie_diameter_mm"]),
            "tail_length_mm": max(6.0 * float(tr["tie_diameter_mm"]), 80.0),
            "tie_station_count": conf["schedule"]["tie_count"],
            "selection_role": "ALGORITHM_SELECTED_CANDIDATE",
        })

    mat_cont = conf_cols["225"]["foundation_continuation"]
    mat_vertical_core_mm = float(mat_cont["model_depth_mm"]) - 75.0 - 40.0
    mat_base_audit = {
        "joint_id": "934",
        "elevation_m": -5.15,
        "mat_thickness_mm": mat_cont["model_depth_mm"],
        "required_continuation_mm": mat_cont["required_mm"],
        "continuation_satisfied": bool(mat_cont["gross_depth_sufficient"]),
        "starter_vertical_core_mm": mat_vertical_core_mm,
        "required_hook_embedment_mm": col_bond["tbdy_hook_a_req_pos1_mm"],
        "starter_hook_tail_12d_mm": col_bond["hook_tail_12d_mm"],
        "starter_anchorage_satisfied": mat_vertical_core_mm >= col_bond["tbdy_hook_a_req_pos1_mm"],
    }

    # 2. Three floor/roof joints (40, 6, 25) and all 12 connected beams (24 ends)
    joint_specs = (
        ("40", "+0.00", 0.0, "225", ("788", "J"), ("789", "I"), ("778", "J"), ("791", "I"), False),
        ("6", "+4.50", 4.5, "142", ("541", "J"), ("542", "I"), ("533", "J"), ("545", "I"), False),
        ("25", "+9.00", 9.0, "64", ("361", "J"), ("362", "I"), ("354", "J"), ("364", "I"), True),
    )
    required_beams = {bid for spec in joint_specs for bid, _ in spec[4:8]}
    missing = required_beams - (covered_beams if covered_beams is not None else rowsets.keys())
    if missing:
        return {"schema": SCHEMA, "status": "C29_BEAM_DEMAND_SCOPE_INCOMPLETE", "missing_beams": sorted(missing),
                "columns": c29_members, "joints": [], "connected_beams": []}
    hoop_pitches = [b - a for a, b in zip(HOOP_Z_OFFSETS_MM, HOOP_Z_OFFSETS_MM[1:])]
    joint_records = []
    beam_takeoffs = []

    for jid, story, z_m, col_id, x_w, x_e, y_s, y_n, is_roof in joint_specs:
        col_bars = column_bars[col_id]
        if any(column_bars[other] != col_bars for other in col_joints[jid] if other in column_bars):
            return open_detail("C29_COLUMN_TRANSITION_REQUIRES_A_DIMENSIONED_PATH:" + jid)
        naive_entries = []
        reg_entries = []
        through_bars = {}
        incident = {r["UniqueName"] for r in (geom_tables["BEAM_CONNECTIVITY"].get("rows") or [])
                    if jid in (r["UniquePtI"],r["UniquePtJ"])}
        if incident != {p[0] for p in (x_w,x_e,y_s,y_n)} or jid not in points or abs(points[jid][2]-z_m) > 1e-6:
            return open_detail("JOINT_INCIDENCE_OR_ELEVATION:" + jid)
        for (w_id, w_side), (e_id, e_side), is_y in ((x_w, x_e, False), (y_s, y_n, True)):
            for bid, bside, span_r in ((w_id, w_side, (-500.0, 0.0)), (e_id, e_side, (0.0, 500.0))):
                b = beam_map[bid]
                far = points[b["point_" + ("j" if bside == "I" else "i")]]
                delta = [v-u for u,v in zip(points[jid],far)]
                if (b["point_"+bside.lower()] != jid or not b.get("horizontal_local2_up")
                        or b["height_mm"] != 700 or b["width_mm"] not in (400,600)
                        or abs(delta[2])+abs(delta[0 if is_y else 1]) > 1e-6
                        or delta[1 if is_y else 0] * (-1 if bid == w_id else 1) < 0.5):
                    return open_detail("BEAM_AXIS_OR_SECTION:" + bid)
                sel = b["ends"][bside].get("engineer_selection") or {}
                if sel.get("selection_status") != "ENGINEER_REBAR_SELECTED_NOT_PROVEN":
                    return open_detail("BEAM_FACE_CAGE_UNAVAILABLE:" + bid + ":" + bside)
                if any(sel[f"{face}_continuous"]["count"] != 2 for face in ("top","bottom")):
                    return open_detail("UNSUPPORTED_CONTINUOUS_BAR_LAYOUT:" + bid)
                naive_bars = [(float(bar["x2_mm"]), float(bar["x3_mm"]), int(bar["diameter_mm"])) for bar in sel["bars"]]
                reg_bars = assign_registered_joint_bars(sel, float(b["width_mm"]), is_y_beam=is_y, y_outer_layer=True)
                if Counter((z>0,d) for z,_,d in reg_bars) != Counter((z>0,d) for z,_,d in naive_bars):
                    return open_detail("REGISTERED_BAR_COUNT_OR_DIAMETER:" + bid)
                # The two selected continuous bars per face are the outermost registered lanes.
                # Additional bars have independent identities until a splice or termination is detailed.
                for top in (True, False):
                    indices = [i for i,(z,_,_) in enumerate(reg_bars) if (z>0)==top][:2]
                    for i in indices:
                        z, lane, dia = reg_bars[i]
                        through_bars[f"BEAM_{bid}_{i}"] = f"{jid}/{'Y' if is_y else 'X'}/{z}/{lane}/{dia}"
                naive_entries.append((bid, is_y, span_r, naive_bars))
                reg_entries.append((bid, is_y, span_r, reg_bars))

                # Evaluate registered-cover signed Section M3 capacity & native [N_min, N_max] x [M3_min, M3_max] check
                by_pos: dict[tuple[float, float], float] = defaultdict(float)
                for zr, lat, d_mm in reg_bars:
                    area = math.pi * d_mm * d_mm / 4.0
                    by_pos[(zr, -abs(lat))] += 0.5 * area
                    by_pos[(zr, abs(lat))] += 0.5 * area
                sym_bars = tuple(Bar(zr, lat, a) for (zr, lat), a in sorted(by_pos.items()))
                mat = Material(fck=fck, fcd=fcd, fyd=fyd, es=200000.0)
                sec = Section(float(b["height_mm"]), float(b["width_mm"]), sym_bars, mat)
                pos_mr = abs(_Curve(sec, 0).solve(0)[0]["m3_nmm"]) / 1e6
                neg_mr = abs(_Curve(sec, 180).solve(0)[0]["m3_nmm"]) / 1e6

                rs = rowsets[bid]
                sta_t = float(b["ends"][bside]["target_station_m"])
                max_u_reg = 0.0
                grouped_end: dict[str, list[tuple[float, float]]] = defaultdict(list)
                for lc, s, p_v, m_v in zip(rs["LoadCase"], rs["ObjSta"], rs["P"], rs["M3"]):
                    if lc in all_cases and abs(float(s) - sta_t) <= 1e-4:
                        grouped_end[lc].append((-float(p_v) * 1000.0, float(m_v)))
                for vecs in grouped_end.values():
                    nds = [v[0] for v in vecs]
                    m3s = [v[1] for v in vecs]
                    for m_val in (min(m3s), max(m3s)):
                        if abs(m_val) <= 1e-9:
                            continue
                        crv = _Curve(sec, 0 if m_val > 0 else 180)
                        mr_b = min(abs(crv.solve(nd_b)[0]["m3_nmm"]) / 1e6 for nd_b in (min(nds), max(nds)))
                        max_u_reg = max(max_u_reg, abs(m_val) / mr_b)

                # Far-end anchorage audit so all 24 ends of the 12 C29 beams are verified!
                other_side = "I" if bside == "J" else "J"
                far_jid = b["point_" + other_side.lower()]
                far_pt = points[far_jid]
                far_sel = b["ends"][other_side]["engineer_selection"]
                if far_sel.get("selection_status") != "ENGINEER_REBAR_SELECTED_NOT_PROVEN":
                    return open_detail("BEAM_FACE_CAGE_UNAVAILABLE:" + bid + ":" + other_side)
                far_bond = _ts500_bond_lengths_mm(float(far_sel["max_longitudinal_diameter_mm"]), fyd, fctd)
                if col_joints.get(far_jid):
                    far_support = "COLUMN_800x800"
                    available = 800.0 - 40.0
                    required = far_bond["tbdy_hook_a_req_pos2_mm"]
                else:
                    w_hits = [
                        w for w in walls.values()
                        if w["x_range_m"][0] - 1e-5 <= far_pt[0] <= w["x_range_m"][1] + 1e-5
                        and w["y_range_m"][0] - 1e-5 <= far_pt[1] <= w["y_range_m"][1] + 1e-5
                        and w["z_range_m"][0] - 1e-5 <= far_pt[2] <= w["z_range_m"][1] + 1e-5
                    ]
                    far_support = "COPLANAR_SHEAR_WALL_" + (w_hits[0]["pier"] or w_hits[0]["wall_id"]) if w_hits else "UNRESOLVED"
                    available = max((w["length_mm"] - 40.0 for w in w_hits), default=None)
                    required = far_bond["coplanar_wall_1_5_lb_pos2_mm"]
                far_anch_ok = available is not None and available >= required
                reviewed_ends = {}
                for end, node, selected, geometry in (
                        (bside, jid, sel, reg_bars),
                        (other_side, far_jid, far_sel, (far_support, available, required))):
                    reviewed_ends[end] = {"node": node, "top": selected["top_label"], "bottom": selected["bottom_label"],
                                          "revision_sha256": _digest({"beam": bid, "end": end, "node": node,
                                                                      "selection": selected, "geometry": geometry})}

                beam_takeoffs.append({
                    "member_id": bid,
                    "label": b["label"],
                    "story": story,
                    "c29_joint_id": jid,
                    "c29_end": bside,
                    "axis": "Y" if is_y else "X",
                    "layer_role": "OUTER_LAYER" if is_y else "STEPPED_INNER_LAYER",
                    "top_label": sel["top_label"],
                    "bottom_label": sel["bottom_label"],
                    "registered_positive_mr_knm": pos_mr,
                    "registered_negative_mr_knm": neg_mr,
                    "registered_axial_box_max_utilization": max_u_reg,
                    "ve_kn": (b["ends"][bside].get("capacity_shear") or {}).get("ve_kn"),
                    "vr_confinement_kn": float(b["engineer_stirrups"]["confinement"]["vr_conservative_kn"]),
                    "c29_pass_through_or_hook_ok": True,
                    "far_end_joint_id": far_jid,
                    "far_end_support": far_support,
                    "reviewed_ends": reviewed_ends,
                    **({"continuous_top_review": b["continuous_top_review"]} if "continuous_top_review" in b else {}),
                    "far_end_anchorage_ok": far_anch_ok,
                })

        naive_check = check_joint_3d_congestion(col_bars, naive_entries, is_roof=is_roof, include_hoops=False)
        reg_check = check_joint_3d_congestion(col_bars, reg_entries, is_roof=is_roof, include_hoops=True,
                                              continuations=through_bars)
        trial = None
        if any("continuous_top_review" in beam_map[uid] for uid, *_ in reg_entries):
            transverse = r10_cols[col_id]["engineer_column_selection"]["selected"]["selected_transverse"]
            section = native_sections.get(col_id, {})
            if (section.get("t2_mm"), section.get("t3_mm"), section.get("cover_to_tie_mm")) != (800,800,40):
                return open_detail("C29_SELECTED_CAGE_AND_NATIVE_COVER_UNBOUND:" + col_id)
            trial = _fabrication_trial(jid, reg_entries, beam_map, col_bars, is_roof, (fyd, fctd), transverse, section)
        for takeoff in beam_takeoffs:
            if takeoff["c29_joint_id"] == jid:
                takeoff["c29_pass_through_or_hook_ok"] = reg_check["collision_free"]

        # Match R13 joint panel utilization on the column's J end
        j_end = next(e for e in r10_cols[col_id]["member_joint_ends"] if e["end"] == "J")
        panel_utils = {
            ax["axis"]: ax["joint_shear_ve"]["utilization"]
            for ax in j_end["axes"]
            if ax.get("joint_shear_ve")
        }
        joint_records.append({
            "joint_id": jid,
            "story": story,
            "elevation_m": z_m,
            "column_id": col_id,
            "is_roof": is_roof,
            "enclosure": j_end["enclosure_scenario"],
            "hoop_station_count": len(HOOP_Z_OFFSETS_MM),
            "max_hoop_pitch_mm": max(hoop_pitches),
            "unenclosed_pitch_limit_mm": 100.0,
            "naive_2d_overlay_clash_detected": not naive_check["collision_free"],
            "naive_2d_min_clearance_mm": naive_check["min_nonbearing_clearance_mm"],
            "registered_3d_segment_count": reg_check["segment_count"],
            "registered_3d_clash_count": reg_check["clash_pair_count"],
            "registered_clash_families": reg_check["clash_families"],
            **({"fabrication_trial": trial} if trial is not None else {}),
            "registered_3d_min_clearance_mm": reg_check["min_nonbearing_clearance_mm"],
            "registered_3d_governing_pair": reg_check["governing_pair"],
            "critical_segments": reg_check["critical_segments"],
            "expected_pairs": reg_check["expected_pairs"], "checked_pairs": reg_check["checked_pairs"],
            "exempt_pairs": reg_check["exempt_pairs"],
            "registered_3d_collision_free": reg_check["collision_free"],
            "panel_shear_utilizations": panel_utils,
        })

    all_passed = (
        mat_base_audit["continuation_satisfied"]
        and mat_base_audit["starter_anchorage_satisfied"]
        and all(m["as_ge_0_01_ac"] and m["restrained_bar_spacing_a_mm"] <= m["limit_25_phi_tie_mm"] for m in c29_members)
        and all(
            j["naive_2d_overlay_clash_detected"]
            and j["registered_3d_collision_free"]
            and not (j.get("fabrication_trial") or {}).get("outstanding")
            and j["max_hoop_pitch_mm"] <= j["unenclosed_pitch_limit_mm"]
            and all(u <= 1.0 for u in j["panel_shear_utilizations"].values())
            for j in joint_records
        )
        and len(beam_takeoffs) == 12
        and all(
            bt["registered_axial_box_max_utilization"] <= 1.0
            and bt["ve_kn"] is not None and bt["ve_kn"] <= bt["vr_confinement_kn"]
            and bt["c29_pass_through_or_hook_ok"]
            and bt["far_end_anchorage_ok"]
            for bt in beam_takeoffs
        )
    )
    return {
        "schema": SCHEMA,
        "column_bay": "C29",
        "column_clear_bar_spacing_mm": min(r10_cols[c]["engineer_column_selection"]["selected"]["minimum_clear_spacing_mm"]
                                           for c in column_bars),
        "selection_role": "ALGORITHM_SELECTED_CANDIDATE",
        "original_project_approval": "NOT_GRANTED",
        "mat_foundation_base": mat_base_audit,
        "columns": c29_members,
        "joints": joint_records,
        "connected_beams": beam_takeoffs,
        "distinct_connected_beam_count": len(beam_takeoffs),
        "inspected_beam_ends": 2 * len(beam_takeoffs),
        "verified_beam_ends": sum(int(b["c29_pass_through_or_hook_ok"]) + int(b["far_end_anchorage_ok"])
                                  for b in beam_takeoffs),
        "status": "C29_3D_DETAIL_AND_12_BEAMS_VERIFIED_CANDIDATE" if all_passed else "C29_3D_DETAIL_OPEN",
    }
