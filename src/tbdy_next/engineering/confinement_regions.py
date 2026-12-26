"""Detailing schedules on the final selected frame cages, measured from the clear I face."""
from math import ceil, cos, hypot, isclose, isfinite, radians, sin

from ..etabs_geometry import AREA_ELEMENTS, FLOOR_CONNECTIVITY, FRAME_INSERTION, SLAB_PROPERTIES
from .column_clear_length import (_FRAME_TRANSLATION, _floor_at_joint, _group, _index,
                                  _no_translation, _records, _translation_fields, _xyz,
                                  proven_clear_length_m)


def tie_schedule(length, zone, end_spacing, middle_spacing, *, minimum_pitch=0.0):
    """Two symmetric end zones. Runs share their endpoint tie at each transition."""
    if not all(isfinite(x) and x > 0 for x in (length, zone, end_spacing, middle_spacing)):
        raise ValueError("POSITIVE_CLEAR_LENGTH_ZONE_AND_SPACING_REQUIRED")
    face_gap = min(50.0, end_spacing / 2, length / 2)
    last = length - face_gap
    confined = min(zone, length)
    result = {"clear_length_mm": length, "required_end_length_mm": zone,
              "end_intervals_mm": {"I": [0.0, confined], "J": [length - confined, length]},
              "confined_union_mm": min(length, 2 * zone), "first_tie_mm": face_gap,
              "last_tie_mm": last, "overlap_mm": max(0.0, 2 * confined - length)}
    if face_gap == last:
        return {**result, "runs": [], "tie_count": 1}
    boundaries = ([(face_gap, last, end_spacing, "BOTH_ENDS")] if length <= 2 * zone
                  else [(face_gap, zone, end_spacing, "I"), (zone, length - zone, middle_spacing, "MIDDLE"),
                        (length - zone, last, end_spacing, "J")])
    # Very short transition pieces can violate the column's 50 mm minimum pitch.
    # Use end detailing throughout with the smaller specified pitch in that case.
    if any(b <= a or (b - a) / ceil((b - a) / pitch) < minimum_pitch
           for a, b, pitch, _ in boundaries):
        boundaries = [(face_gap, last, min(end_spacing, middle_spacing), "FULL_LENGTH_TIGHTER_PITCH")]
    runs, count = [], 1
    for start, stop, limit, region in boundaries:
        intervals = ceil((stop - start) / limit)
        actual = (stop - start) / intervals
        if actual < minimum_pitch - 1e-8:
            raise ValueError("INSUFFICIENT_ROOM_FOR_MINIMUM_TIE_PITCH")
        runs.append({"region": region, "from_mm": start, "to_mm": stop, "intervals": intervals,
                     "pitch_mm": actual})
        count += intervals
    return {**result, "runs": runs, "tie_count": count}


def _hook(diameter):
    return {"hook_angle_deg": 135, "minimum_inside_bend_diameter_mm": 5 * diameter,
            "minimum_ribbed_tail_mm": max(6 * diameter, 80)}


def beam_tie_zone(station_from_i_face_mm, clear_length_mm, end_length_mm):
    """The transition tie belongs to the confined zone on either face."""
    if station_from_i_face_mm <= end_length_mm + 1e-8:
        return "I"
    if clear_length_mm - station_from_i_face_mm <= end_length_mm + 1e-8:
        return "J"
    return "SPAN"


def column_confinement(uid, member, clear):
    length = proven_clear_length_m(clear, uid)
    if not length:
        return {"status": "HOLD", "reason": (clear or {}).get("status", "COLUMN_SUPPORT_FACES_UNAVAILABLE")}
    cage = member.get("engineer_column_selection") or {}
    selected = cage.get("selected") or {}
    ties = selected.get("selected_transverse")
    if not ties or not cage.get("section_sides_mm"):
        return {"status": "HOLD", "reason": "FINAL_SELECTED_COLUMN_CAGE_UNAVAILABLE"}
    faces = clear["faces"]
    if not faces["J"].get("beams"):
        return {"status": "HOLD", "reason": "UPPER_FRAMING_BEAM_OR_CANTILEVER_CLASSIFICATION_REQUIRED"}
    length *= 1000
    sides = cage["section_sides_mm"]
    zone = max(length / 6, 1.5 * max(sides), 500.0)
    row = {"longitudinal": selected["label"], "end_ties": ties["confinement_label"],
           "middle_ties": ties["midspan_label"], "legs_v2_v3": [ties["legs_v2"], ties["legs_v3"]],
           "crossties_v2_v3_per_station": [ties["crossties_parallel_v2"], ties["crossties_parallel_v3"]],
           "face_z_m": [faces["I"]["top_z_m"], faces["J"]["soffit_z_m"]],
           "face_joints": [faces[end]["joint_id"] for end in ("I", "J")],
           "lateral_leg_spacing_mm": ties["crosstie_max_spacing_a_mm"],
           "lateral_leg_limit_mm": ties["crosstie_limit_25_phi_mm"], "hook": _hook(ties["tie_diameter_mm"])}
    if not ties["all_tbdy_checks_met"]:
        return {**row, "status": "NUMERICAL_EXCEEDANCE", "reason": "SELECTED_COLUMN_TRANSVERSE_CHECK_FAILED"}
    try:
        schedule = tie_schedule(length, zone, ties["confinement_spacing_mm"], ties["midspan_spacing_mm"],
                                minimum_pitch=50.0)
    except ValueError as exc:
        return {**row, "status": "HOLD", "reason": str(exc)}
    mat = [slab for slab in faces["I"]["slabs"] if slab["type"] == "Mat"]
    if mat:
        thickness = min(slab["thickness_m"] for slab in mat) * 1000
        row["foundation_continuation"] = {"required_mm": min(sides), "model_depth_mm": thickness,
                                          "gross_depth_sufficient": thickness >= min(sides)}
        row["foundation_continuation"]["interfaces"] = [
            {"joint": faces["I"]["joint_id"], "end": "I", "mat_id": slab["floor_id"],
             "mat_label": slab.get("label"), "available_mm": slab["thickness_m"] * 1000,
             "required_mm": min(sides), "sufficient": slab["thickness_m"] * 1000 >= min(sides)}
            for slab in mat if slab.get("floor_id")
        ]
    fail = mat and not row["foundation_continuation"]["gross_depth_sufficient"]
    return {**row, "status": "NUMERICAL_EXCEEDANCE" if fail else "SCHEDULE_CALCULATED",
            "reason": "FOUNDATION_DEPTH_BELOW_CONTINUATION" if fail else None, "schedule": schedule}


def _face_geometry(source):
    tables = ((source.get("column_axial") or {}).get("r10_source") or {}).get("table_reads", {})
    geometry = (source.get("vs06_b1_geometry_source") or {}).get("table_reads", {})
    try:
        points = _index(_records(geometry, "Point Object Connectivity", "UniqueName X Y Z", ("X", "Y", "Z")),
                        "UniqueName")
        frames = _index(_records(tables, FRAME_INSERTION, "UniqueName CardinalPt"), "UniqueName")
        translations = _translation_fields(tables[FRAME_INSERTION], 1, _FRAME_TRANSLATION, ("OffsetCSys",))
        xyz = {uid: tuple(float(r[k]) for k in "XYZ") for uid, r in points.items()}
        centered = {uid: r["CardinalPt"] for uid, r in frames.items() if _no_translation(r, translations)}
        return xyz, centered
    except (ValueError, KeyError, TypeError):
        return {}, {}


def _column_half_width_along_beam(column_geom, uid, ux, uy):
    """Return column half-width along beam unit vector (ux, uy) if aligned with CSI local 2/3."""
    geom = column_geom.get(uid)
    if geom is None:
        return None
    t2_mm, t3_mm, angle_deg = geom
    rad = radians(angle_deg)
    e2_x, e2_y = cos(rad), sin(rad)
    e3_x, e3_y = -sin(rad), cos(rad)
    if abs(ux * e2_x + uy * e2_y) >= 1.0 - 1e-5:
        return t2_mm / 2.0
    if abs(ux * e3_x + uy * e3_y) >= 1.0 - 1e-5:
        return t3_mm / 2.0
    return None


def _beam(beam, column_joints, column_geom, xyz, centered):
    ties = beam.get("engineer_stirrups") or {}
    offsets = beam.get("end_offsets_mm") or {}
    clear = beam.get("clear_span_mm")
    if not ties or len(offsets) != 2 or clear is None or clear <= 0:
        return {"status": "HOLD", "reason": "SELECTED_TIES_AND_NATIVE_CLEAR_SPAN_REQUIRED"}
    end, mid = ties["confinement"], ties["span"]
    p, q = (xyz.get(beam["point_" + side]) for side in ("i", "j"))
    span = hypot(q[0] - p[0], q[1] - p[1]) if (p and q) else 0.0
    aligned = bool(
        p and q and isclose(p[2], q[2], abs_tol=1e-8) and span > 1e-8
        and beam.get("horizontal_local2_up")
        and centered.get(beam["member_id"]) in {"5 (Middle Center)", "8 (Top Center)", "10 (Centroid)"}
    )
    ux, uy = ((q[0] - p[0]) / span, (q[1] - p[1]) / span) if aligned else (0.0, 0.0)
    faces = {}
    for side in ("I", "J"):
        joint = beam["point_" + side.lower()]
        station = beam["ends"].get(side, {}).get("target_station_m")
        expected = offsets[side] if side == "I" else beam["length_mm"] - offsets[side]
        supports = sorted(column_joints.get(joint, ()))
        widths = (
            [_column_half_width_along_beam(column_geom, uid, ux, uy) for uid in supports]
            if aligned
            else [None for _ in supports]
        )
        bound = (aligned and widths and all(w is not None and isclose(w, offsets[side], abs_tol=0.1) for w in widths)
                 and station is not None
                 and isclose(station * 1000, expected, abs_tol=0.1))
        faces[side] = {"joint_id": joint, "object_station_mm": expected,
                       "column_ids": supports, "column_half_widths_mm": widths,
                       "basis": "COLUMN_JOINT_AND_NATIVE_FACE_CUT" if bound else "MODEL_CUT_ONLY"}
    # An equal-spaced leg layout across the entire gross width bounds the pitch
    # across the narrower actual hoop. Bar engagement and hook fit need a drawing.
    spacing = {name: beam["width_mm"] / (zone["legs"] - 1)
               for name, zone in (("end", end), ("middle", mid)) if zone["legs"] >= 2}
    row = {"faces": faces, "effective_depth_mm": ties["effective_depth_mm"],
           "end_ties": end["label"], "middle_ties": mid["label"], "end_legs": end["legs"],
           "middle_legs": mid["legs"], "equal_leg_spacing_upper_bound_mm": spacing,
           "end_pitch_limit_mm": end["tbdy_spacing_limit_mm"], "end_hook": _hook(end["diameter_mm"]),
           "middle_hook": _hook(mid["diameter_mm"])}
    selected = beam.get("selected_design") or {}
    if selected.get("status") != "CONDITIONAL_DESIGN_CALCULATED":
        return {**row, "status": selected.get("status", "HOLD"), "reason": "SELECTED_BEAM_DESIGN_UNRESOLVED"}
    if len(spacing) != 2 or max(spacing.values()) > 350:
        return {**row, "status": "HOLD", "reason": "TRANSVERSE_LEG_POSITIONS_REQUIRED_FOR_350_MM_CHECK"}
    if end["diameter_mm"] < 8:
        return {**row, "status": "NUMERICAL_EXCEEDANCE", "reason": "END_HOOP_BELOW_8_MM"}
    schedule = tie_schedule(clear, end["zone_length_mm"], end["spacing_mm"], mid["spacing_mm"])
    return {**row, "status": "SCHEDULE_CALCULATED", "schedule": schedule}


def _independent_mat_continuations(source, columns, members):
    """Evaluate TBDY 2018 §7.3.4.1 column-to-mat depth continuation from native mesh contact."""
    if not columns or not isinstance(source, dict):
        return {}
    r10_tables = ((source.get("column_axial") or {}).get("r10_source") or {}).get("table_reads") or {}
    geom_tables = (source.get("vs06_b1_geometry_source") or {}).get("table_reads") or {}
    gc_tables = (source.get("geometry_capture") or {}).get("tables") or {}
    try:
        points = _index(_records(geom_tables, "Point Object Connectivity", "UniqueName Story X Y Z", "XYZ"),
                        "UniqueName")
        assignments = _index(_records(geom_tables, "Area Assignments - Section Properties",
                                      "UniqueName Story Label PropType SectProp"), "UniqueName")
        slabs = _index(_records(r10_tables, SLAB_PROPERTIES, "Name PropType ModelType Thickness", ("Thickness",)),
                       "Name")
        floors = _group(_records(r10_tables, FLOOR_CONNECTIVITY,
                                 "UniqueName Story FloorBay UniquePt1 UniquePt2 UniquePt3"), "UniqueName")
        area_elements = _records(r10_tables, AREA_ELEMENTS,
                                 "Story ElmName ObjType ObjName ObjLabel ElmJt1 ElmJt2 ElmJt3")
    except (KeyError, TypeError, ValueError):
        return {}

    fallback_sides = {}
    try:
        frame_ass = _index(_records(gc_tables, "FRAME_ASSIGNMENTS", "UniqueName AnalysisSect"), "UniqueName")
        rect_secs = _index(_records(gc_tables, "RECTANGULAR_SECTIONS", "Name t2 t3", ("t2", "t3")), "Name")
        for uid, frow in frame_ass.items():
            srow = rect_secs.get(frow.get("AnalysisSect"))
            if srow is not None:
                t2_mm = float(srow["t2"]) * 1000.0
                t3_mm = float(srow["t3"]) * 1000.0
                if isfinite(t2_mm) and isfinite(t3_mm) and t2_mm > 0 and t3_mm > 0:
                    fallback_sides[uid] = (t2_mm, t3_mm)
    except (KeyError, TypeError, ValueError):
        fallback_sides = {}

    node_to_mat_floors = {}
    for row in area_elements:
        if row.get("ObjType") != "Floor":
            continue
        fid = row.get("ObjName")
        assignment = assignments.get(fid)
        if not assignment or assignment.get("PropType") != "Slab":
            continue
        slab_def = slabs.get(assignment.get("SectProp"))
        if not slab_def or slab_def.get("PropType") != "Mat":
            continue
        if assignment.get("Story") != row.get("Story"):
            continue
        try:
            thk_m = float(slab_def["Thickness"])
        except (KeyError, TypeError, ValueError):
            continue
        if not (isfinite(thk_m) and thk_m > 0):
            continue
        entry = (fid, assignment.get("Story"), assignment.get("Label"), thk_m)
        for key in ("ElmJt1", "ElmJt2", "ElmJt3", "ElmJt4"):
            jt = row.get(key)
            if jt not in (None, "", "None"):
                node_to_mat_floors.setdefault(jt, set()).add(entry)

    out = {}
    for uid, item in columns.items():
        pt_i = item.get("UniquePtI")
        pt_j = item.get("UniquePtJ")
        if pt_i not in points or pt_j not in points:
            continue
        try:
            xyz_i = _xyz(points[pt_i], "XYZ")
            xyz_j = _xyz(points[pt_j], "XYZ")
        except (KeyError, TypeError, ValueError):
            continue
        if not (xyz_i[2] < xyz_j[2]):
            continue
        member_sides = ((members.get(uid) or {}).get("engineer_column_selection") or {}).get("section_sides_mm")
        if (isinstance(member_sides, (list, tuple)) and len(member_sides) == 2
                and all(isinstance(s, (int, float)) and isfinite(s) and s > 0 for s in member_sides)):
            sides_mm = (float(member_sides[0]), float(member_sides[1]))
        elif uid in fallback_sides:
            sides_mm = fallback_sides[uid]
        else:
            continue
        pt_story = points[pt_i].get("Story")
        candidates = sorted(
            (fid, label, thk_m)
            for fid, story, label, thk_m in node_to_mat_floors.get(pt_i, ())
            if story == pt_story
        )
        if not candidates:
            continue
        valid_mats = []
        failed_poly = False
        for fid, label, thk_m in candidates:
            polys = floors.get(fid)
            if not polys:
                failed_poly = True
                break
            try:
                _floor_at_joint(polys, xyz_i, points)
            except (KeyError, TypeError, ValueError):
                failed_poly = True
                break
            valid_mats.append((fid, label, thk_m))
        if failed_poly or not valid_mats:
            continue
        required_mm = min(sides_mm)
        min_depth_mm = min(thk_m * 1000.0 for _, _, thk_m in valid_mats)
        out[uid] = {
            "required_mm": required_mm,
            "model_depth_mm": min_depth_mm,
            "gross_depth_sufficient": min_depth_mm >= required_mm,
            "basis": "INDEPENDENT_MAT_MESH_CONTACT",
            "interfaces": [
                {
                    "joint": pt_i,
                    "end": "I",
                    "mat_id": fid,
                    "mat_label": label,
                    "available_mm": thk_m * 1000.0,
                    "required_mm": required_mm,
                    "sufficient": thk_m * 1000.0 >= required_mm,
                }
                for fid, label, thk_m in valid_mats
            ],
        }
    return out


def frame_confinement(source, columns, beams, stages):
    r10 = stages.get("r10_live") or {}
    members = r10.get("per_member", {})
    beam_records = {b["member_id"]: b for b in (stages.get("beam_r10") or {}).get("beams", ())}
    column_joints, col_rows, beam_rows = {}, [], []
    xyz, centered = _face_geometry(source)
    mat_continuations = _independent_mat_continuations(source, columns, members)
    column_geom = {}
    for uid, item in (columns or {}).items():
        member = members.get(uid, {})
        sides = (member.get("engineer_column_selection") or {}).get("section_sides_mm") or []
        angle = member.get("local_axis_angle_deg")
        i, j = (xyz.get(item.get("UniquePt" + end)) for end in ("I", "J"))
        if (i and j and i[:2] == j[:2] and i[2] < j[2] and len(sides) == 2
                and all(isinstance(s, (int, float)) and isfinite(s) and s > 0 for s in sides)
                and isinstance(angle, (int, float)) and isfinite(angle)
                and centered.get(uid) in {"5 (Middle Center)", "10 (Centroid)"}):
            column_geom[uid] = (float(sides[0]), float(sides[1]), float(angle))
        for end in ("I", "J"):
            column_joints.setdefault(item.get("UniquePt" + end), set()).add(uid)
        col_row = {"member_id": uid, "label": item["ColumnBay"], "story": item["Story"],
                   **(member.get("confinement_regions") or
                      {"status": "HOLD", "reason": "COLUMN_R10_SCHEDULE_UNAVAILABLE"})}
        if ("foundation_continuation" not in col_row
                and col_row.get("reason") != "ETABS_WALL_COUPLED_COLUMN_MESH"
                and uid in mat_continuations):
            cont = mat_continuations[uid]
            col_row["foundation_continuation"] = cont
            if not cont["gross_depth_sufficient"]:
                if col_row.get("reason") is not None:
                    col_row["tie_schedule_hold_reason"] = col_row.get("reason")
                col_row["status"] = "NUMERICAL_EXCEEDANCE"
                col_row["reason"] = "FOUNDATION_DEPTH_BELOW_CONTINUATION"
        col_rows.append(col_row)
    for uid, item in (beams or {}).items():
        beam_rows.append({"member_id": uid, "label": item["BeamBay"], "story": item["Story"],
                          **_beam(beam_records.get(uid, {}), column_joints, column_geom, xyz, centered)})
    return {"columns": col_rows, "beams": beam_rows,
            "scope": "High-ductility rectangular frame proposal. Column faces use floor top and upper support soffit. "
                     "The two-end beam layout extends to model cuts at other supports. Infill short-column effects, "
                     "joint interiors, anchorage, splice positions and installed hook fit require separate detailing."}
