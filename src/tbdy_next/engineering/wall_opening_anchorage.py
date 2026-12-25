"""Signed section traces and proposed reinforcement at a collinear basement opening."""
from collections import defaultdict
from math import ceil, dist, floor, fsum, hypot, isclose, pi
import re

from .basement_pier_geometry import required
from .basement_wall_connection import tension_development
from .basement_wall_pressure import clear_limit
from .opening_joint_balance import primary_joint_balance
from .wall_shell_section import _traction, integrate_line_actions

EPS = 1e-7


def _edge_segments(panel, side, cases, fields, points):
    nodes = panel["native_support_edges"][side]["nodes"]
    coordinates = {n: points[n][0] for n in nodes}
    origin_xy = coordinates[nodes[0]][:2]
    required(all(dist(xyz[:2], origin_xy) < EPS for xyz in coordinates.values()),
             "OPENING_VERTICAL_EDGE_REQUIRED")
    dx, dy = panel["width_direction"]
    axes = ((dx, dy, 0.), (0., 0., 1.), (dy, -dx, 0.))
    inward = axes[0] if side == "I" else tuple(-v for v in axes[0])
    expected = list(zip(nodes, nodes[1:]))
    result = {}
    for case in cases:
        corners = defaultdict(dict)
        for element, node, membrane, plate in fields[case]:
            if node in coordinates:
                components = (*membrane, *plate)
                required(node not in corners[element] and all(isclose(lo, hi, rel_tol=1e-10, abs_tol=1e-8)
                         for lo, hi in components), "OPENING_SIGNED_CORNER_REQUIRED")
                corners[element][node] = _traction([lo for lo, _ in components], axes, inward)
        by_pair = {}
        for element, values in corners.items():
            if len(values) == 1:  # A corner at a node, without a segment on this cut.
                continue
            required(len(values) == 2, "OPENING_AMBIGUOUS_SHELL_EDGE")
            a, b = sorted(values, key=lambda n: coordinates[n][2])
            za, zb = coordinates[a][2], coordinates[b][2]
            required((a, b) not in by_pair and za + EPS < zb, "OPENING_DUPLICATE_OR_ZERO_EDGE")
            by_pair[a, b] = (za, zb, element, values[a], values[b])
        required(set(expected) == set(by_pair) and len(expected) == len(by_pair), "OPENING_EDGE_POPULATION")
        result[case] = [by_pair[pair] for pair in expected]
    return origin_xy, result


def _at(segment, z):
    lo, hi, _, lower, upper = segment
    t = min(1., max(0., (z-lo)/(hi-lo)))
    return [(1.-t)*a + t*b for a, b in zip(lower, upper, strict=True)]


def _trace(segments, z, below):
    found = [s for s in segments if (s[0]+EPS < z <= s[1]+EPS if below else s[0]-EPS <= z < s[1]-EPS)]
    required(len(found) <= 1, "OPENING_OVERLAPPING_SHELL_EDGES")
    if found:
        segment, = found
        return {"element": segment[2], "z_endpoints_m": list(segment[:2]), "outward_density": _at(segment, z)}
    return None


def _strip(segments, lower, upper, origin):
    terms, elements, spans = [], [], []
    for segment in segments:
        a, b = max(lower, segment[0]), min(upper, segment[1])
        if b <= a:
            continue
        ends = [(*origin[:2], a), (*origin[:2], b)]
        terms.append(integrate_line_actions(ends, [_at(segment, a), _at(segment, b)], origin))
        spans.append(b-a)
        elements.append(segment[2])
    required(isclose(fsum(spans), upper-lower, rel_tol=1e-9, abs_tol=1e-8), "OPENING_CUT_COVERAGE")
    return {"elements": elements, "global_kn_knm": [fsum(v) for v in zip(*terms, strict=True)]}


def _control_rows(panel, side, points, fields, cases, xy, overlap):
    edge = panel["native_support_edges"][side]
    controls = {(r["point"], r["combination"]): r for r in edge["native_joint_controls"] if r["interior"]}
    nodes = edge["nodes"]
    expected = {(n, case) for n in nodes[1:-1] for case in cases}
    required(set(controls) == expected and len(controls) == edge["checked_static_interior"],
             "OPENING_NATIVE_CASE_POPULATION")
    result = []
    for previous, node, following in zip(nodes, nodes[1:], nodes[2:]):
        before, z, after = (points[n][0][2] for n in (previous, node, following))
        low, high = (before+z)/2, (after+z)/2
        a, b = max(low, overlap[0]), min(high, overlap[1])
        for case in cases:
            native = controls[node, case]
            row = {"point": node, "z_m": z, "case": case, "native_balanced": native["balanced"],
                   "opposite_corner_count": native["opposite_corner_count"],
                   "own_native_kn_knm":native["wall_kn_knm"], "opposite_native_kn_knm":native["adjacent_walls_kn_knm"],
                   "native_residual_kn_knm": native["all_incident_residual_kn_knm"],
                   "limits_kn_knm": native["limits_kn_knm"], "tributary_m": [low, high]}
            for label, below in (("below", True), ("above", False)):
                row[label] = {uid: _trace(by_case[case], z, below) for uid, by_case in fields.items()}
            row["overlap_strip"] = None
            if b-a > EPS:
                sides = {uid: _strip(by_case[case], a, b, (*xy, z)) for uid, by_case in fields.items()}
                row["overlap_strip"] = {"bounds_m": [a, b], "origin_m": [*xy, z], "sides": sides,
                    "jump_kn_knm": [fsum(v) for v in zip(*(s["global_kn_knm"] for s in sides.values()), strict=True)]}
            result.append(row)
    return result


def _levels(panel, horizontal):
    return [1000*panel["bottom_m"] + horizontal["first_station_mm"] + i*horizontal["pitch_mm"]
            for i in range(horizontal["layers"])]


def _lane(panel, horizontal):
    return (500*panel["thickness_m"] - horizontal["cover_mm"]
            - horizontal.get("curtain_inset_mm", 0.) - 1.5*horizontal["diameter_mm"])


def _bond(diameter, material, cover, spacing):
    return tension_development(diameter, material.fyd, material.fck, material.fcd, cover, spacing)["position_i_mm"]


def _upper(short, full, designs, mat, aggregate, overlap):
    left, right = (designs[p["member"]] for p in (short, full))
    bars, receiver = left["horizontal"], right["horizontal"]
    dia, old_dia = bars["diameter_mm"], receiver["diameter_mm"]
    cover = max(bars["cover_mm"], receiver["cover_mm"])
    left_z, right_z = _levels(short, bars), _levels(full, receiver)
    required(not bars.get("opposite_face_levels") and not receiver.get("opposite_face_levels") and
             dia >= old_dia and len(left_z) > 1 and
             all(sum(abs(z-other) < EPS for other in right_z) == 1 for z in left_z),
             "OPENING_SHARED_BAR_GRID_REQUIRED")
    lane = _lane(short, bars)
    required(isclose(full["thickness_m"], short["thickness_m"], abs_tol=EPS), "OPENING_THICKNESS_CHANGE")
    right_vertical = right["vertical"]
    required("offset_mm" in right_vertical, "OPENING_RECEIVING_CURTAIN_POSITION_REQUIRED")
    touch = right_vertical["offset_mm"]-lane-(right_vertical["diameter_mm"]+dia)/2
    required(abs(touch) < EPS, "OPENING_RECEIVING_VERTICAL_CROSSING_UNRESOLVED")
    clear = clear_limit(aggregate, dia)
    bond = _bond(dia, mat, cover, bars["pitch_mm"]-dia)
    available = [1000*p["clear_length_m"] for p in (short, full)]
    side_cover = 500*full["thickness_m"]-lane-dia/2
    bottom_cover = min(left_z)-overlap[0]*1000-dia/2
    top_cover = overlap[1]*1000-max(left_z)-dia/2
    required(min(available) >= bond and min(side_cover, bottom_cover, top_cover) >= cover-EPS
             and bars["pitch_mm"]-dia >= clear-EPS, "OPENING_THROUGH_BAR_GEOMETRY")
    # Use the stronger independently sized end proposal on the common overlap.
    transfers = [design["ends"][side]["transfer"] for design, side in ((left, "J"), (right, "I"))]
    selected = max(transfers, key=lambda t: t["as_mm2_m"])
    dowel = selected["diameter_mm"]
    actual_levels = [z for z in _levels(full, selected) if overlap[0]*1000+cover+dowel/2 <= z
                     <= overlap[1]*1000-cover-dowel/2] if selected is transfers[1] else _levels(short, selected)
    spacing = selected["pitch_mm"]
    # For a finite array a full metre must also fit at each end of the overlap.
    required(len(actual_levels) > 1, "OPENING_DOWEL_POPULATION")
    per_m = min(floor(1000/spacing+EPS), len(actual_levels),
                1+floor((1000-max(min(actual_levels)-overlap[0]*1000,
                                   overlap[1]*1000-max(actual_levels)))/spacing+EPS))
    required(per_m > 0, "OPENING_DOWEL_POPULATION")
    strength = selected["mu"]*(2*per_m*pi*dowel**2/4)*mat.fyd/1000
    demand = max(r["peak_reaction_kn_m"] for r in transfers)
    governing = max(((row["equivalent_friction_demand_kn_m"], p["member"], row["combination"])
                     for p,t in zip((short,full),transfers,strict=True) for row in t["combinations"]))
    concrete = min(r["concrete_limit_kn_m"] for r in transfers)
    shear = max(row["max_native_shear_kn_m"] for t in transfers for row in t["combinations"])
    ld = _bond(dowel, mat, cover, spacing-dowel)
    embed = 5*ceil(ld/5)
    dowel_lane = 60.  # Proposed symmetric axes about the wall midplane, in mm.
    left_vertical = left["vertical"]
    vert_lanes = (left_vertical.get("offset_mm", lane-(dia+left_vertical["diameter_mm"])/2),
                  right_vertical["offset_mm"])
    parallel_clear = min(2*dowel_lane-dowel, lane-dowel_lane-(dia+dowel)/2,
                         *(vl-dowel_lane-(v["diameter_mm"]+dowel)/2
                           for vl,v in zip(vert_lanes,(left_vertical,right_vertical),strict=True)))
    kept_links = left_z[1::2]
    if any(abs(z-d) < EPS for z in kept_links for d in actual_levels):
        kept_links = left_z[::2]
    tie_clear = min(abs(z-d) for z in kept_links for d in actual_levels) - (dia+dowel)/2
    stations_per_side = [sum((i+.5)*v["pitch_mm"] <= embed for i in range(v["stations_per_face"]))
                         for v in (left_vertical,right_vertical)]
    original_crossings = sum(stations_per_side)*2*sum(any(abs(z-d)<EPS for z in left_z) for d in actual_levels)
    return {"status": "PROPOSED_LOCAL_DETAIL_HOLD", "type": "ONE_PIECE_UPPER_CURTAINS",
            "members": [short["member"],full["member"]], "band_m": overlap,
            "bar_mm": dia, "replaced_upper_bar_mm": old_dia, "levels_m": [z/1000 for z in left_z],
            "pitch_mm": bars["pitch_mm"], "face_axes_mm": [-lane,lane],
            "clear_run_from_seam_mm": available, "required_full_yield_mm": bond,
            "minimum_straight_each_side_mm": 5*ceil(bond/5), "bar_yield_kn": pi*dia**2/4*mat.fyd/1000,
            "receiving_vertical_mm": right_vertical["diameter_mm"], "receiving_vertical_pitch_mm": right_vertical["pitch_mm"],
            "receiving_vertical_face_axis_mm": right_vertical["offset_mm"], "crossing_surface_gap_mm": touch,
            "side_soffit_top_cover_mm": [side_cover,bottom_cover,top_cover], "clear_layer_spacing_mm": bars["pitch_mm"]-dia,
            "required_clear_mm": clear, "dowelling": {"bar_mm": dowel, "bars_per_level": 2, "face_axes_mm": [-dowel_lane,dowel_lane],
                "levels_m": [z/1000 for z in actual_levels], "pitch_mm": spacing, "guaranteed_pairs_per_m": per_m,
                "ld_mm": ld, "straight_each_side_mm": embed, "steel_capacity_kn_m": strength,
                "governing_member":governing[1], "governing_combination":governing[2],
                "demand_kn_m": demand, "shear_kn_m": shear, "concrete_cap_kn_m": concrete,
                "steel_ratio": demand/strength, "concrete_ratio": shear/concrete,
                "crossing_steel_geometry_fits": embed <= min(available) and parallel_clear >= clear_limit(aggregate,dowel),
                "minimum_clear_to_main_cages_mm": parallel_clear, "required_clear_mm": clear_limit(aggregate,dowel),
                "selection_limit": selected["steel_selection_limit"],
                "envelope_fits": demand <= selected["steel_selection_limit"]*strength and shear <= concrete},
            "transverse_links": {"original_straight_stem_crossings":original_crossings, "proposed_bar_mm":dia,
                "proposed_levels_m":[z/1000 for z in kept_links], "proposed_pitch_mm":2*bars["pitch_mm"],
                "clear_to_dowel_mm":tie_clear, "required_clear_mm":clear_limit(aggregate,dowel,dia)},
            "coordination": "Upper bars continue to the remote clear faces. Qualify the transition to the existing through-run at the far column and the hooks and start/end rows of the revised transverse links."}


def _lower(full, design, upper, mat, aggregate):
    h, v = design["horizontal"], design["vertical"]
    dia, vertical = h["diameter_mm"], v["diameter_mm"]
    cover, lane = h["cover_mm"], _lane(full,h)
    shared = [z*1000 for z in upper["levels_m"]]
    levels = [z for z in _levels(full,h) if all(abs(z-u)>EPS for u in shared)]
    soffit = 1000*upper["band_m"][0]
    shoulder = [z for z in levels if z >= soffit]
    clear = clear_limit(aggregate,dia,vertical)
    pitch = v["pitch_mm"]
    # Select a tangent on an existing exterior vertical. Check every earlier station
    # against the exact circular arc. Tangencies on the straight legs are intentional.
    stations = [(i+.5)*pitch for i in range(v["stations_per_face"])]
    outer = v["offset_mm"]
    required(abs(outer-lane-(vertical+dia)/2) < EPS, "OPENING_RETURN_FACE_LANES")
    for tangent in stations:
        nose = tangent-lane-dia/2
        if cover-EPS <= nose <= 150.+EPS:
            gaps = [hypot(tangent-x,outer)-lane-(dia+vertical)/2 for x in stations if x < tangent-EPS]
            if gaps and min(gaps) >= clear-EPS:
                break
    else:
        raise ValueError("OPENING_RETURN_BEND_CLEARANCE")
    bond = _bond(dia,mat,cover,h["pitch_mm"]-dia)
    tail = 5*ceil(bond/5)
    trim = vertical
    trim_at = [tangent-70.,tangent-10.]
    trim_clear = min(trim_at[1]-trim_at[0]-trim, lane-70.-(trim+dia)/2,
                     upper["dowelling"]["face_axes_mm"][1]-(trim+upper["dowelling"]["bar_mm"])/2)
    required(lane*2-dia >= 12*dia and tangent+tail <= 1000*full["clear_length_m"] and
             trim_clear >= clear_limit(aggregate,trim)-EPS, "OPENING_RETURN_OR_TRIM_CLEARANCE")
    trim_ld = 5*ceil(_bond(trim,mat,cover,trim_at[1]-trim_at[0]-trim)/5)
    conflicts = [x for x in stations if tangent-lane-EPS < x < tangent-EPS]
    return {"status":"PROPOSED_LOCAL_DETAIL_HOLD","type":"INTEGRAL_PLAN_U_IN_FULL_HEIGHT_WALL",
            "bar_mm":dia,"owning_member":full["member"],"band_m":[full["bottom_m"],soffit/1000],
            "free_edge_levels":sum(z < soffit for z in levels),"shoulder_levels_m":[z/1000 for z in shoulder],
            "soffit_clear_if_crossed_mm":[z-soffit-dia/2 for z in shoulder],
            "levels_m":[z/1000 for z in levels],"face_axes_mm":[-lane,lane],"tangent_inside_face_mm":tangent,
            "centreline_radius_mm":lane,"inside_bend_diameter_mm":2*lane-dia,"outside_nose_cover_mm":nose,
            "side_cover_mm":500*full["thickness_m"]-lane-dia/2,"required_full_yield_mm":bond,
            "straight_leg_each_from_tangent_mm":tail,"minimum_tip_station_mm":tangent+tail,
            "nearest_noncontact_vertical_clear_mm":min(gaps),"required_clear_mm":clear,
            "trim_bars":{"count":2,"diameter_mm":trim,"x_from_open_edge_mm":trim_at,"y_from_midplane_mm":0.,
                        "minimum_clear_mm":trim_clear,"straight_development_mm":trim_ld,
                        "straight_trial_z_range_m":[full["bottom_m"]-trim_ld/1000,(max(levels)+trim_ld)/1000]},
            "transverse_link_crossing_stations_mm":conflicts,
            "coordination":"Check local bend bearing, edge collector forces and end anchorage into the mat and upper cage. Existing straight crossties cross the bend at the listed stations."}


def _require_mat_top(tables, uid, nodes):
    from ..etabs_geometry import AREA_INSERTION
    from .basement_pier_geometry import no_shell_translation
    from .column_clear_length import _SHELL_TRANSLATION, _index, _records, _translation_fields

    offsets = _translation_fields(tables[AREA_INSERTION], 2, _SHELL_TRANSLATION,
                                  ("CoordSys", "PointLabel", "PointName", "PointNumber"))
    rows = [row for row in _records(tables, AREA_INSERTION, "UniqueName CardinalPt Transform")
            if row["UniqueName"] == uid]
    if offsets:
        by_number = _index(rows, "PointNumber")
        expected = {str(i): node for i, node in enumerate(nodes, 1)}
        required({i: row["PointName"] for i, row in by_number.items()} == expected,
                 "OPENING_MAT_OFFSET_CORNERS_UNVERIFIED")
    else:
        required(len(rows) == 1, "OPENING_MAT_INSERTION_ROW_REQUIRED")
    required(all(row["CardinalPt"] == "Top" and row["Transform"] == "No"
                 and no_shell_translation(row, offsets) for row in rows), "OPENING_MAT_TOP_FACE_UNVERIFIED")


def _foundation_hook(source, deck, panel, xy, lower, material):
    """Bind the proposed trimming hooks to the top-inserted mat under both legs."""
    from .column_clear_length import _floor_at_joint, _group, _index, _records
    native = source["column_axial"]["r10_source"]["table_reads"]
    geom = source["vs06_b1_geometry_source"]["table_reads"]
    points = _index(_records(geom,"Point Object Connectivity","UniqueName X Y Z",("X","Y","Z")),"UniqueName")
    floors = _group(_records(native,"Floor Object Connectivity","UniqueName Story UniquePt1 UniquePt2 UniquePt3"),"UniqueName")
    sections = _index(_records(geom,"Area Assignments - Section Properties","UniqueName SectProp"),"UniqueName")
    props = _index(_records(native,"Slab Property Definitions","Name PropType Material Thickness",("Thickness",)),"Name")
    trim = lower["trim_bars"]
    dia = trim["diameter_mm"]
    radius, tail, reserve = 3.5*dia, 12*dia, 75.
    x0,x1 = trim["x_from_open_edge_mm"]
    dx,dy = panel["width_direction"]
    bottom = panel["bottom_m"]
    # A rectangle encloses both oppositely directed bends and their cover allowance.
    margin = reserve+dia/2
    envelope = [(xy[0]+(dx*x-dy*y)/1000, xy[1]+(dy*x+dx*y)/1000, bottom)
                for x in (x0-margin,x1+margin) for y in (-radius-tail-margin,radius+tail+margin)]
    matches = []
    for uid, poly in floors.items():
        prop = props[sections[uid]["SectProp"]]
        if prop["PropType"] != "Mat":
            continue
        try:
            for corner in envelope:
                nodes = _floor_at_joint(poly,corner,points)
        except ValueError:
            continue
        vertices = {(float(points[n]["X"]),float(points[n]["Y"])) for n in nodes}
        required(len(vertices)==4 and len({x for x,y in vertices})==len({y for x,y in vertices})==2,
                 "OPENING_HOOK_RECTANGULAR_MAT_REQUIRED")
        _require_mat_top(native, uid, nodes)
        matches.append((uid,prop))
    unit_matches = re.findall(r'^\s*UNITS\s+"([^"]+)"\s+"([^"]+)"\s+"([^"]+)"\s*$', deck, re.M)
    units_set = {(f.upper(), ln.upper(), t.upper()) for f, ln, t in unit_matches}
    if units_set == {("KN", "M", "C")}:
        fc_divisor = 1000.0
    elif units_set == {("N", "MM", "C")}:
        fc_divisor = 1.0
    else:
        fc_divisor = 0.0
    required(len(matches)==1 and fc_divisor > 0.0,
             "OPENING_MAT_IDENTITY_OR_UNITS")
    uid,prop = matches[0]
    fc = re.findall(r'^\s*MATERIAL\s+"'+re.escape(prop["Material"])+r'"\s+FC\s+([.\deE+-]+)\s*$',deck,re.M)
    required(len(fc)==1 and isclose(float(fc[0])/fc_divisor,material.fck,abs_tol=1e-7),
             "OPENING_MAT_CONCRETE_BOND_REQUIRED")
    dev = tension_development(dia,material.fyd,material.fck,material.fcd,
                              reserve,x1-x0-dia)["position_ii_mm"]
    projection = 5*ceil(.75*dev/5)
    thickness = 1000*float(prop["Thickness"])
    return {"status":"PROPOSED_HOOK_MAT_CAGE_REVIEW","object":uid,"section":prop["Name"],
            "material":prop["Material"],"fck_mpa":material.fck,"top_m":bottom,"bottom_m":bottom-thickness/1000,
            "straight_trial_overrun_mm":trim["straight_development_mm"]-thickness,
            "vertical_position_ii_mm":dev,"required_hook_projection_mm":.75*dev,
            "projection_mm":projection,"straight_to_tangent_mm":projection-radius-dia/2,
            "proposed_lowest_steel_m":bottom-projection/1000,
            "inside_bend_diameter_mm":6*dia,"radius_mm":radius,"tail_mm":tail,
            "tail_directions_local_transverse":[1,-1],"pair_clear_mm":x1-x0-dia,
            "available_bottom_cover_mm":thickness-projection,"proposed_cover_reserve_mm":reserve,
            "envelope_fits":projection >= radius+dia/2 and thickness-projection >= reserve,
            "limits":"The native mat dimensions bind the envelope. Bottom mat steel, bend bearing, confinement and construction tolerances require coordination."}


def opening_anchorage(geometry, designs, corner_fields, captured, combos, material, aggregate, source, deck):
    """Attach paired calculations to the two held panel results on the ordinary building path."""
    from .wall_membrane_design import check_curtains
    panels = {p["member"]:p for p in geometry["panels"]}
    for short in panels.values():
        profile = short["support_sections"]["J"]
        if profile.get("kind") != "STEPPED_WALL_SEAM" or len(profile["incident_walls"]) != 1:
            continue
        leg, = profile["incident_walls"]
        full = panels.get(leg["member"])
        if not full or leg["across"] or not short["bottom_m"] > full["bottom_m"]+EPS:
            continue
        owners = (short,full)
        outputs = [p.setdefault("opening_anchorage", {"status":"HOLD","side":s,
                   "joint":p["joint_"+s.lower()]}) for p,s in zip(owners,("J","I"),strict=True)]
        try:
            other = full["support_sections"]["I"]
            required(other.get("kind") == "STEPPED_WALL_SEAM" and
                     [x["member"] for x in other["incident_walls"]] == [short["member"]] and
                     dist(short["width_direction"], full["width_direction"]) < EPS and
                     dist(other["incident_walls"][0]["overlap_z_m"],leg["overlap_z_m"]) < EPS and
                     abs(short["top_m"]-full["top_m"]) < EPS, "OPENING_OPPOSITE_EDGE_GEOMETRY")
            cases = sorted(n for n,spec in combos.items() if not spec["spectral"])
            required(bool(cases),"OPENING_SIGNED_CASES_REQUIRED")
            bounds = leg["overlap_z_m"]
            required(dist(bounds,[short["bottom_m"],short["top_m"]]) < EPS,"OPENING_PHYSICAL_OVERLAP")
            points = captured["edge_actions"]["point_bases"]
            edges = {}
            xy = None
            for p,side in zip(owners,("J","I"),strict=True):
                coord, edges[p["member"]] = _edge_segments(p,side,cases,corner_fields[p["member"]],points)
                required(xy is None or dist(xy,coord) < EPS,"OPENING_DIFFERENT_INTERFACE_LINES")
                xy = coord
            for out,p,side in zip(outputs,owners,("J","I"),strict=True):
                out.update(solved_sha256=captured["solved_sha256"],solution_role=captured["solution_role"],
                           signed_cases=cases,local_controls=_control_rows(p,side,points,edges,cases,xy,bounds))
            try:
                outputs[0]["local_equilibrium"] = primary_joint_balance(
                    source, captured, short, full, outputs[0]["local_controls"], deck)
            except (ValueError, KeyError, TypeError, ArithmeticError) as exc:
                outputs[0]["local_equilibrium"] = {"status":"HOLD", "case":"Soil_Ult", "reason":str(exc),
                                                  "panels":[short["wall"],full["wall"]]}
            upper = _upper(short,full,designs,material,aggregate,bounds)
            receiver = designs[full["member"]]
            trial = dict(receiver["horizontal"], diameter_mm=upper["bar_mm"],
                         guaranteed_bars_per_m=min(designs[short["member"]]["horizontal"]["guaranteed_bars_per_m"],
                                                   receiver["horizontal"]["guaranteed_bars_per_m"]))
            required(set(corner_fields[full["member"]]) == set(combos), "OPENING_RECEIVER_LOAD_POPULATION")
            checks = check_curtains(corner_fields[full["member"]], {}, 1000*full["thickness_m"], trial,
                                    receiver["vertical"], material, upper["face_axes_mm"][1],
                                    vertical_offset_mm=receiver["vertical"]["offset_mm"])
            upper["receiving_web_check"] = {"member":full["member"], "scope":"ALL_NATIVE_CORNERS_FULL_PANEL",
                "checks":len(checks["checks"]), "cases":len(combos), "steel_max":checks["steel_max"],
                "governing":checks["governing"], "satisfied":checks["satisfied"]}
            outputs[0]["upper_detail"] = upper
            outputs[1]["upper_detail"] = upper
        except (ValueError, KeyError, TypeError, ArithmeticError) as exc:
            for out in outputs:
                out["open_input"] = str(exc)
            continue
        try:
            lower = _lower(full,designs[full["member"]],upper,material,aggregate)
            outputs[1]["lower_detail"] = lower
            lower["trim_bars"]["foundation_hook"] = _foundation_hook(source,deck,full,xy,lower,material)
        except (ValueError, KeyError, TypeError, ArithmeticError) as exc:
            outputs[1]["open_input"] = str(exc)
