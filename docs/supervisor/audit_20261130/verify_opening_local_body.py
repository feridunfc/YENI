"""Reconstruct the W22 Soil_Ult free bodies from the sealed, original-building archive."""
import argparse
import base64
from collections import defaultdict
from hashlib import sha256
import json
from math import fsum, isclose, isfinite
from pathlib import Path
import re

from tbdy_next.archive_blobs import archive_bytes
from tbdy_next.engineering.mixed_demands import _static_pattern_loads, linear_coefficients, native_graph
from tbdy_next.etabs_source_gateway_windows import verify

SOURCE = "10b2a06edbc656bc6e8972ec542209f8dd904cc9ee088165ab3c92f87a043033"
SOLVED = "317a70729bd6c160fcd1aa6a7803d781bc35f7d9a31aa6693680f6995161b38f"
CASE = "Soil_Ult"
P, Q = "~5163", "~5174"
O = (77.4, 0.4, -0.75)
X0, X1 = 76.975, 77.85
Z0, Z1 = -1.125, -0.375
CELLS = {"437-7", "437-8", "438-5", "438-6"}
IDENTITY = [1, 0, 0, 0, 1, 0, 0, 0, 1]
AXES = [1, 0, 0, 0, 0, -1, 0, 1, 0]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def add(rows):
    return [fsum(col) for col in zip(*rows, strict=True)]


def at_origin(action, point):
    fx, fy, fz, mx, my, mz = action
    x, y, z = (a - b for a, b in zip(point, O, strict=True))
    return [fx, fy, fz, mx + y*fz - z*fy, my + z*fx - x*fz, mz + x*fy - y*fx]


def same(a, b, tol=1e-7):
    return len(a) == len(b) and all(isclose(x, y, abs_tol=tol, rel_tol=1e-10) for x, y in zip(a, b))


def mesh_tables(source):
    tables = source["column_axial"]["r10_source"]["table_reads"]
    points = tables["Objects and Elements - Joints"]["rows"]
    coords = {r["ElmName"]: tuple(float(r[k]) for k in ("GlobalX", "GlobalY", "GlobalZ")) for r in points}
    require(len(coords) == len(points), "Ambiguous analysis point")
    for n, owner in ((P, "437"), (Q, "438")):
        row, = (r for r in points if r["ElmName"] == n)
        require((row["ObjType"], row["ObjName"]) == ("Shell", owner), "Expected generated shell joint")
    require(same(coords[P], O) and same(coords[Q], (O[0], O[1], -0.85833)), "Wrong moment datum")
    cells = {}
    for r in tables["Objects and Elements - Areas"]["rows"]:
        nodes = [r[k] for k in ("ElmJt1", "ElmJt2", "ElmJt3", "ElmJt4") if r.get(k) in coords]
        xs, ys, zs = zip(*(coords[n] for n in nodes))
        if (min(xs) < X1 and max(xs) > X0 and min(zs) < Z1 and max(zs) > Z0
                and min(ys) <= O[1]+0.2 and max(ys) >= O[1]-0.2):
            require(r["ObjType"] == "Wall" and r["Story"] == "+0.00" and len(nodes) == 4
                    and all(y == O[1] for y in ys), "Additional physical object intersects patch")
            require(r["ElmName"] not in cells, "Duplicate local cell")
            cells[r["ElmName"]] = (r["ObjName"], nodes)
    require(set(cells) == CELLS, "Patch shell roster changed")
    return coords, cells, tables["Objects and Elements - Frames"]["rows"]


def lines_at_patch(frames, coords):
    exterior, interior = [], []
    for row in frames:
        i, j = row["ElmJtI"], row["ElmJtJ"]
        a, b = coords[i], coords[j]
        # Clip the native line segment against the physical volume in all three axes.
        t0, t1 = 0., 1.
        for start, end, lo, hi in zip(a, b, (X0, O[1]-.2, Z0), (X1, O[1]+.2, Z1)):
            if start == end:
                if not lo < start < hi:
                    t1 = -1.
            else:
                p, q = sorted(((lo-start)/(end-start), (hi-start)/(end-start)))
                t0, t1 = max(t0, p), min(t1, q)
        if t1 <= t0:
            continue
        inner = [n for n in (i, j) if n in (P, Q)]
        require(row["ObjType"] == "Shell" and row["ElmName"].startswith("@LC-") and inner
                and a[:2] == b[:2] == O[:2], "Additional or unclassified line crosses patch")
        item = [row["ObjName"], row["ElmName"], i, j]
        (interior if len(inner) == 2 else exterior).append(item)
    require(len(interior) == 2 and len(exterior) == 6 and len(set(x[1] for x in exterior+interior)) == 8,
            "Unexpected native line topology")
    return {"crossing": exterior, "internal": interior}


def loads(source):
    tables, cases, graph = native_graph(source)
    factors = linear_coefficients(CASE, graph, cases)
    patterns, assignments = _static_pattern_loads(tables, factors, cases)
    require(all(cases[c]["type"] == "Linear Static" and assignments[c] == [(c, 1)] for c in factors),
            "Nonstatic or remapped pattern")
    deck = base64.b64decode(source["analysis_archive"]["model_export_base64"]).decode("latin1").splitlines()
    springs = source["vs04_diaphragm_probe"]["damping_source_context"]["tables"]["Area Assignments - Area Springs"]["rows"]
    restraints = [ln.strip() for ln in deck if ln.lstrip().startswith("POINTASSIGN") and "RESTRAINT" in ln]
    require(restraints and all(re.match(r'^POINTASSIGN\s+"[^"]+"\s+"Base"', ln) for ln in restraints)
            and springs and all(row["Story"] == "Base" for row in springs)
            and not any(ln.lstrip().startswith(("POINTLOAD ", "JOINTLOAD ")) for ln in deck),
            "An additional point, restraint or spring load requires binding")
    section, = (r for r in source["vs06_b1_geometry_source"]["table_reads"]["Wall Property Definitions - Specified"]["rows"]
                if r["Name"] == "BsmntWall_40cm")
    material, = (r.strip() for r in deck if re.match(r'^\s*MATERIAL\s+"C35/45"\s+TYPE\b', r)
                 and "WEIGHTPERVOLUME" in r)
    weight = float(re.search(r"WEIGHTPERVOLUME\s+([\d.]+)", material)[1])
    g = fsum(float(f) * float(patterns[c]["self_weight_multiplier"]) for c, f in factors.items())
    fy = {}
    for wall in ("W22", "W23"):
        group = [ln.strip() for ln in deck if re.match(rf'^\s*(AREAASSIGN|AREALOAD)\s+"{wall}"\s+"\+0\.00"', ln)]
        assign, = (ln for ln in group if ln.startswith("AREAASSIGN"))
        require(re.search(r'SECTION\s+"BsmntWall_40cm"', assign) and 'CARDINALPOINT "MIDDLE"' in assign
                and not re.search(r'SPRING|WMOD|WEIGHTMOD|OFFSET\s+[\d.-]', assign), "Unbound wall assignment")
        pressure = []
        for ln in group:
            if not ln.startswith("AREALOAD"):
                continue
            pattern = re.search(r'\bLC\s+"([^"]+)"', ln)[1]
            if pattern not in factors:
                continue
            m = re.search(r'TYPE\s+"UNIFF"\s+DIR\s+"3"\s+LC\s+"[^"]+"\s+FVAL\s+([-\d.]+)$', ln)
            require(m, "Unsupported direct patch load")
            pressure.append(-float(m[1]) * float(factors[pattern]))  # local +3 is global -Y
        fy[wall] = fsum(pressure)
    require(section["Material"] == "C35/45" and fy["W22"] == fy["W23"] and isclose(fy["W22"], 54.24)
            and isclose(g, 1.4) and float(section["Thickness"]) == .4 and float(section["WMod"]) == 1,
            "Wall weight or pressure control differs")
    return {k: float(v) for k, v in factors.items()}, (0., fy["W22"], -g*.4*weight)


def area_load(x0, x1, z0, z1, density):
    area = (x1-x0)*(z1-z0)
    return at_origin([area*v for v in density]+[0.]*3, ((x0+x1)/2, O[1], (z0+z1)/2))


def shell_patch(captured, coords, cells, density):
    faces = defaultdict(list)
    lengths = defaultdict(float)
    seam = defaultdict(list)
    for element, (uid, nodes) in cells.items():
        field = captured["members"][uid]
        require(field["axes"][element] == AXES, "Unexpected shell direction cosines")
        rows = dict(zip(map(tuple, field["corners"]), field["cases"][CASE]["Single Value"], strict=True))
        # The geometry table prints five decimals. Resolve each rectangular row's
        # height from the native coordinate of its corner on the common edge.
        seam_z = {coords[n][2]: captured["edge_actions"]["point_bases"][n][0][2]
                  for n in nodes if coords[n][0] == O[0]}
        require(len(seam_z) == 2 and all(abs(z-live) <= 5.1e-6 for z,live in seam_z.items()),
                "Shell row differs from the native elevation")
        corners = {(coords[n][0], seam_z[coords[n][2]]): rows[element, n] for n in nodes}
        xs, zs = zip(*corners)
        a, b, c, d = min(xs), max(xs), min(zs), max(zs)
        require(len(corners) == 4 and set(corners) == {(x,z) for x in (a,b) for z in (c,d)}, "Nonrectangular cell")
        left, right, low, high = max(a, X0), min(b, X1), max(c, Z0), min(d, Z1)

        def line(side, fixed, start, end, sign, vertical):
            values = []
            for t, w in ((start, 1), ((start+end)/2, 4), (end, 1)):
                x, z = (fixed, t) if vertical else (t, fixed)
                raw = add([[v * (b-x if xx == a else x-a) * (d-z if zz == c else z-c) / ((b-a)*(d-c))
                            for v in data] for (xx, zz), data in corners.items()])
                f11, f22, f12, m11, m22, m12, q13, q23 = raw
                normal_action = (f11, -q13, f12, m12, 0., -m11) if vertical else (f12, -q23, f22, m22, 0., -m12)
                values.append([sign*w*(end-start)*v/6 for v in at_origin(normal_action, (x, O[1], z))])
            (seam[uid] if side == "seam" else faces[side]).append(add(values))
            lengths[(side, uid) if side == "seam" else side] += end-start

        if left == X0:
            line("west", X0, low, high, -1, True)
        if right == X1:
            line("east", X1, low, high, 1, True)
        if low == Z0:
            line("bottom", Z0, left, right, -1, False)
        if high == Z1:
            line("top", Z1, left, right, 1, False)
        line("seam", O[0], low, high, 1 if uid == "437" else -1, True)

    for side, span in (("west", Z1-Z0), ("east", Z1-Z0), ("bottom", X1-X0), ("top", X1-X0),
                       (("seam", "437"), Z1-Z0), (("seam", "438"), Z1-Z0)):
        require(isclose(lengths[side], span) and len(seam[side[1]] if isinstance(side,tuple) else faces[side]) == 2,
                "Incomplete perimeter or seam")
    terms = {k: add(v) for k,v in faces.items()}
    terms["direct_load"] = area_load(X0, X1, Z0, Z1, density)
    return {"terms": terms, "known_sum": add(terms.values()), "internal_seam_by_owner": {k:add(v) for k,v in seam.items()}}


def validate(raw):
    require(sha256(raw).hexdigest() == SOURCE, "Unexpected building source bytes")
    source = json.loads(raw)
    read = source["pier_section_forces"]["read"]
    captured, transition = read["pressure_shells"], read["transition_shells"]
    for capture in (captured, transition):
        verify(capture)
    require(captured["solved_sha256"] == transition["solution"]["solved_sha256"] == SOLVED
            and captured["model_sha256"] == transition["solution"]["input_sha256"]
            and captured["solution_role"] == "INPUT_IDENTICAL_PRIVATE_REANALYSIS"
            and captured["selection_restored"] and captured["units"] == 6
            and captured["components"] == ["F11","F22","F12","M11","M22","M12","V13","V23"]
            and captured["pier_controls"]["outside_tolerance"] == 0, "Generation or field control differs")
    coords, cells, frames = mesh_tables(source)
    lines = lines_at_patch(frames, coords)
    factors, density = loads(source)
    edge = captured["edge_actions"]
    line_ids = {row[1] for row in lines["crossing"] + lines["internal"]}
    archived_ends = {elm for table in (edge["areas"], edge["frames"], transition["members"])
                     for panel in table.values() for elm, _ in panel["corners"]}
    require(line_ids.isdisjoint(archived_ends), "Generated actions are available and require evaluation")
    require(edge["components"] == ["F1","F2","F3","M1","M2","M3"], "Unknown point components")
    terms = {}
    for n in (P, Q):
        xyz, axes = edge["point_bases"][n]
        require(same(xyz, coords[n], 5.1e-6) and axes == IDENTITY, "Unexpected point datum or local axes")
        for family in ("areas", "frames"):
            for uid, item in edge[family].items():
                for idx, (element, pt) in enumerate(item["corners"]):
                    if pt != n:
                        continue
                    require(family == "areas" and element in cells and cells[element][0] == uid
                            and pt in cells[element][1] and element not in terms,
                            "Additional incident force row")
                    steps = item["cases"][CASE]
                    require(set(steps) == {"Single Value"} and len(steps["Single Value"]) == len(item["corners"]),
                            "Signed step or result population differs")
                    terms[element] = at_origin(steps["Single Value"][idx], xyz)
    require(set(terms) == CELLS, "Missing native shell end")
    # Positive sign and load control independent of the patch contour or joint-star sum.
    w22 = transition["members"]["437"]
    controls = {}
    for elm in ("437-7", "437-8"):
        corner_forces = []
        nodes = cells[elm][1]
        for n in nodes:
            idx = w22["corners"].index([elm, n])
            position, matrix = transition["point_bases"][n]
            require(matrix == IDENTITY and same(position,coords[n],5.1e-6), "Unverified transition point basis")
            action = add([[weight*v for v in w22["cases"][case][idx]] for case,weight in factors.items()])
            corner_forces.append(at_origin(action, position))
            if n == P:
                require(same(corner_forces[-1],terms[elm]), "Leaf reconstruction differs from signed combination")
        xs, _, zs = zip(*(coords[n] for n in nodes))
        controls[elm] = add([*corner_forces, area_load(min(xs),max(xs),min(zs),max(zs),density)])
        require(same(controls[elm], [0.]*6, 2e-6), "Whole-cell applied-load control fails")
    area = shell_patch(captured, coords, cells, density)
    demand = add(terms.values())
    require(all(isfinite(v) for v in demand+area["known_sum"]), "Invalid recovered vector")
    return {"source_sha256": SOURCE, "solved_sha256": SOLVED, "pressure_payload_sha256": captured["payload_sha256"],
            "case": CASE, "origin_m": O, "bounds_xz_m": [X0,X1,Z0,Z1], "case_factors": factors,
            "load_density_kn_m2": density, "whole_cell_control_kn_knm": controls, "generated_lines": lines,
            "native_shell_ends_at_O": terms, "native_known_sum": demand, "recovered_contour": area,
            "native_crossing_end_actions": None, "complete_six_component_residual": None,
            "outcome": "INCOMPLETE_GENERATED_LINE_ACTIONS"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="Sealed whole-building run containing input.source")
    args = parser.parse_args()
    print(json.dumps(validate(archive_bytes(args.run / "input.source")), indent=2, allow_nan=False))
