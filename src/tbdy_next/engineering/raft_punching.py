"""One original-solution gravity step at an interior square column on a horizontal mat."""
from collections import Counter
from decimal import Decimal
from hashlib import sha256
from math import floor, fsum, isclose, pi, sqrt
from pathlib import PureWindowsPath
from shlex import split

from ..column_engine.native_archive import finite
from ..column_engine.section_capacity import k1_factor
from ..column_engine.source_bank import native_frame_force_rows
from ..etabs_geometry import AREA_INSERTION, FRAME_INSERTION, SLAB_PROPERTIES
from ..verification.rule_cards import require_rule_card
from .analysis_archive import _archive_bytes, normalize_solver_archive
from .beam_independent_design import _req_flexural_steel_mm2
from .column_clear_length import _index, _records
from .frame_geometry import build_frame_catalog
from .mixed_demands import linear_coefficients, native_graph
from .perimeter_pressure import enclosed_soil
from .raft_contact import e2k_unit_scales, mat_pressure_field


def _original_export(source, packet, input_sha, *, schema="tbdy.next.raft-punching-source.v1"):
    archive = normalize_solver_archive(source["analysis_archive"], source_data_sha256=source["design_scenario"]["source_data_sha256"])
    model = archive["observed_edb_sha256"]
    stem = PureWindowsPath(source["capture_metadata"]["model_filename"]).stem
    files = packet["original_files"]
    if (packet["schema"] != schema or packet["input_sha256"] != input_sha
            or packet["solved_sha256"] != model or files[stem+".EDB"] != model
            or (packet["axes"], packet["units"], packet["step_type"], packet["step_number"]) !=
               ("Global", "kN,m", "Single Value", 0) or type(packet["step_number"]) is not int):
        raise ValueError("Punching requires the original model and one signed static step")
    for ext in ("OUT", "Y", "Y_", "Y$$", "Y00", "Y01", "Y02", "Y03", "Y04"):
        digest = files[stem+"."+ext]
        if len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest):
            raise ValueError("Incomplete original solver manifest")
    log = _archive_bytes(archive["log_base64"], 64_000_000)
    export = _archive_bytes(archive["model_export_base64"], 64_000_000)
    if sha256(log).hexdigest() != files[stem+".LOG"] or sha256(export).hexdigest() != packet["export_sha256"]:
        raise ValueError("Original solver log or exported model differs")
    control = packet["base_control"]
    readings = (
        (((source.get("r08_second_order_source") or {}).get("weight_source") or {}).get("table_reads") or {})
        .get("Base Reactions", {})
        .get("rows")
        or ((source.get("analysis_sources") or {}).get("tables") or {}).get("Base Reactions", {}).get("rows")
        or ((((source.get("pier_section_forces") or {}).get("read") or {}).get("wall_modes") or {}).get("tables") or {})
        .get("Base Reactions", {})
        .get("rows")
        or []
    )
    row, = [r for r in readings if r["OutputCase"] == control["case"]]
    if [float(row[k]) for k in "XYZ"] != control["xyz_m"]:
        raise ValueError("Base reaction control origin differs")
    for k, value in zip(("FX","FY","FZ","MX","MY","MZ"), control["values"], strict=True):
        precision = max(.02, .5 * 10**Decimal(row[k]).as_tuple().exponent)
        if abs(finite(value, k)-float(row[k])) > precision:
            raise ValueError("Original native base reaction differs from the archived table")
    return export.decode("utf-8-sig", errors="strict")


def _interior_cells(cells, rows, node, half_column, depth):
    xyzq = {r[0]: (*r[1], r[3]) for r in rows}
    x0, y0, z0, _ = xyzq[node]
    local = {n: (x-x0, y-y0, q) for n,(x,y,z,q) in xyzq.items()}
    edges = Counter(tuple(sorted((a,b))) for ns in cells.values() for a,b in zip(ns,ns[1:]+ns[:1]))
    margin = half_column + 5*depth
    for (a,b), count in edges.items():
        if count == 2:
            continue
        if count != 1:
            raise ValueError("Nonmanifold mat boundary")
        xa, ya, _ = local[a]
        xb, yb, _ = local[b]
        if min(xa,xb) <= margin and max(xa,xb) >= -margin and min(ya,yb) <= margin and max(ya,yb) >= -margin:
            raise ValueError("A free edge, mat interface or opening requires a reduced perimeter review")
    return (x0,y0,z0), {name: [local[n] for n in ns] for name,ns in cells.items()}


def _local_reaction(packet, node, factors):
    native = packet["enclosed_joint_actions"]
    if native["node"] != node or set(native["cases"]) != set(factors):
        raise ValueError("Enclosed joint action coverage differs from the column step")
    rows = []
    for case, weight in factors.items():
        item = native["cases"][case]
        for key in ("physical_joint_load", "ground_joint_load", "physical_point_spring", "ground_point_spring"):
            if len(item[key]) != 6 or any(abs(finite(v, key)) > 1e-8 for v in item[key]):
                raise ValueError("The perimeter contains an additional applied joint or point spring action")
        rx = item["physical_reaction"]
        gr = item["ground_reaction"]
        if len(rx) != 6 or len(gr) != 6 or any(abs(finite(v,"reaction")) > 1e-8 for v in (*rx[2:],gr[0],gr[1],*gr[3:])):
            raise ValueError("The free body requires additional reaction components")
        if not isclose(finite(gr[2],"ground reaction"), packet["joints"][node]["cases"][case][1], abs_tol=1e-8):
            raise ValueError("Soil spring and grounded point differ")
        rows.append([float(weight)*finite(v,"horizontal reaction") for v in rx[:2]])
    return list(map(fsum, zip(*rows)))


def corner_stresses(width, depth, vertical_kn, mx_knm, my_knm):
    """Square interior section. Positive stress acts down and x,y are global offsets."""
    if min(width,depth) <= 0:
        raise ValueError("Positive perimeter width and effective depth required")
    area = 4*width*depth
    j = 2*depth*width**3/3 + width*depth**3/6
    gamma_f = 1/(1+2/3)  # Eq. 7.28 for equal plan dimensions
    corners = []
    for sx, sy in ((-1,-1),(1,-1),(1,1),(-1,1)):
        x, y = sx*width/2, sy*width/2
        stress = (vertical_kn/area + (1-gamma_f)*(my_knm*x-mx_knm*y)/j)/1000
        corners.append({"x_m": x, "y_m": y, "stress_mpa": stress})
    return area, j, gamma_f, corners


def _local_steel(width_mm, dx, dy, diameter, spacing, fcd, fyd, k1, es_mpa, demands):
    area_bar = pi*diameter**2/4
    steel = floor(width_mm/spacing)*area_bar
    block = steel*fyd/(.85*fcd*width_mm)
    checks = []
    for axis, d, demand in zip(("Y", "X"), (dy, dx), demands):
        if steel <= 0 or .003*(d*k1/block-1) < fyd/es_mpa:
            raise ValueError("The selected transfer band requires a strain compatibility calculation")
        checks.append({"bars_along": axis, "d_mm": d, "md_knm": demand,
                       "required_mm2": _req_flexural_steel_mm2(demand, width_mm, d, fcd, fyd),
                       "provided_mm2": steel, "mr_knm": steel*fyd*(d-block/2)/1e6})
    return checks


def raft_punching(source, packet, input_sha):
    k1_binding = require_rule_card("TS500_7_1_K1")
    export = _original_export(source, packet, input_sha)
    case = packet["case"]
    _, cases, graph = native_graph(source)
    factors = linear_coefficients(case, graph, cases)
    if not factors or any(cases[k]["type"] != "Linear Static" for k in factors):
        raise ValueError("Use a strength combination with concurrent signed static components")
    prefixes = ("COMBO ", "MATERIAL ", "CONCRETESLABPREFERENCE ", "POINTLOAD ", "LINELOAD ", "AREALOAD ")
    deck = [split(l.strip()) for l in export.splitlines() if l.lstrip().startswith(prefixes)]
    if ["COMBO",case,"DESIGN","Concrete","COMBOTYPE","Strength"] not in deck:
        raise ValueError("The selected combination lacks its concrete strength assignment")
    mat, _, _, cells, rows, difference = mat_pressure_field(source, packet, factors)
    tables = source["column_axial"]["r10_source"]["table_reads"]
    uid = packet["column_id"]
    frame = build_frame_catalog(source)[0][uid]
    node = frame["point_i"]
    size = frame["dims"].local2_extent_mm
    if (frame["type"] != "Column" or node != packet["node"] or size != frame["dims"].local3_extent_mm
            or frame["axes_global"] != [[0,0,1],[1,0,0],[0,1,0]]):
        raise ValueError("The transfer model requires a square upright column with local 2 along global X")
    def assignment(table, fields, identity):
        return _index(_records(tables, table, "UniqueName "+fields), "UniqueName")[identity]
    col_insert = assignment(FRAME_INSERTION, "CardinalPt", uid)
    mat_insert = assignment(AREA_INSERTION, "CardinalPt Transform", packet["area_id"])
    if (col_insert["CardinalPt"] != "10 (Centroid)" or mat_insert["CardinalPt"] != "Top" or mat_insert["Transform"] != "No"
            or any(float(0 if col_insert.get(k) in (None, "", "None") else col_insert.get(k)) for k in ("XI","YI","ZI"))
            or any(float(0 if mat_insert.get(k) in (None, "", "None") else mat_insert.get(k)) for k in ("Offset1","Offset2","Offset3"))
            or float(assignment("Frame Assignments - End Length Offsets", "OffsetI", uid)["OffsetI"]) != 0):
        raise ValueError("Column cut or mat reference has an unsupported offset")
    props = _index(_records(tables,SLAB_PROPERTIES,"Name PropType Material Thickness",("Thickness",)), "Name")
    prop = props[mat["SectProp"]]
    h = float(prop["Thickness"])*1000
    concrete, steel = prop["Material"], packet["steel_material"]
    def property_value(material, key):
        record, = [t for t in deck if t[:2] == ["MATERIAL",material] and key in t]
        return finite(float(record[record.index(key)+1]), key)
    if property_value(concrete,"WEIGHTPERVOLUME") != 0 or any(t[0] in ("AREALOAD","LINELOAD","POINTLOAD") and mat["Story"] in t[1:3] for t in deck):
        raise ValueError("Resolve the applied mat, frame and point loads inside this contour")
    scales = e2k_unit_scales(export)
    stress_to_mpa = float(scales["stress_to_mpa"])
    ts500_prefs = [t for t in deck if t[:3] == ["CONCRETESLABPREFERENCE","CODE","TS 500-2000"]]
    if len(ts500_prefs) == 1:
        model_gc, model_gs = (float(ts500_prefs[0][ts500_prefs[0].index(k)+1]) for k in ("GAMMACONCTS","GAMMASTEELTS"))
    elif any(t[:2] == ["CONCRETESLABPREFERENCE","CODE"] for t in deck):
        # Non-TS500 slab design preference in model; adopt statutory TS 500-2000 Table 6.1 factors.
        model_gc, model_gs = 1.50, 1.15
    else:
        raise ValueError("Missing CONCRETESLABPREFERENCE CODE declaration")
    if min(model_gc, model_gs) <= 0:
        raise ValueError("Specify a clear cover and a physically spaced orthogonal cage")
    gc, gs = max(model_gc, 1.50), max(model_gs, 1.15)
    fck, fyk = property_value(concrete,"FC")*stress_to_mpa, property_value(steel,"FY")*stress_to_mpa
    cover, phi, spacing = [finite(packet[k],k) for k in ("clear_cover_mm","diameter_mm","spacing_mm")]
    if min(cover,phi,spacing-phi,gc,gs,fck,fyk) <= 0 or packet["layers"] != "X_OUTER_Y_INNER_TOUCHING_BOTH_FACES":
        raise ValueError("Specify a clear cover and a physically spaced orthogonal cage")
    dx, dy = h-cover-phi/2, h-cover-1.5*phi
    if h <= 2*(cover+2*phi):
        raise ValueError("The two full mats do not fit in the assigned thickness")
    depth = (dx+dy)/2000
    width = size/1000+depth
    top, local = _interior_cells(cells, rows, node, size/2000, depth)
    x0, y0, z0 = top
    points = _records(tables, "Objects and Elements - Joints", "ElmName GlobalX GlobalY GlobalZ")
    inside = {p["ElmName"] for p in points if abs(float(p["GlobalX"])-x0) <= width/2
              and abs(float(p["GlobalY"])-y0) <= width/2 and abs(float(p["GlobalZ"])-z0) < .0001}
    if inside != {node}:
        raise ValueError("Additional analysis joints require a larger free body")
    pieces, soil = enclosed_soil(local, width/2, width/2)
    frames = _records(tables,"Objects and Elements - Frames","ObjName ElmName ElmJtI ElmJtJ")
    elem, = [r for r in frames if node in (r["ElmJtI"],r["ElmJtJ"])]
    areas = _records(tables,"Objects and Elements - Areas","ObjName ElmJt1 ElmJt2 ElmJt3 ElmJt4")
    if (elem["ObjName"] != uid or elem["ElmJtI"] != node
            or any(r["ObjName"] != packet["area_id"] for r in areas if node in [r["ElmJt"+str(i)] for i in range(1,5)])):
        raise ValueError("The selected joint receives other frame or shell actions")
    ff = source["column_axial"]["force_source"]
    if ff["units_code"] != 6:
        raise ValueError("Column actions must use kN and m")
    cut, = [r for r in native_frame_force_rows(ff["rowsets"][uid],uid)
            if r[1:7] == (0.,elem["ElmName"],0.,case,"Single Value",0)]
    axial, v2, v3, torsion, m2, m3 = cut[7:]
    horizontal = _local_reaction(packet, node, factors)
    # Transport the enclosed forces from the top insertion plane to the centre of the effective shear area.
    vertical = -axial-soil[0]
    mx = -m2+soil[1]-(v3+horizontal[1])*depth/2
    my = m3+soil[2]+(v2+horizontal[0])*depth/2
    if axial >= 0 or vertical <= 0:
        raise ValueError("The selected step is outside the downward punching branch")
    shear_area, j, share, corners = corner_stresses(width,depth,vertical,mx,my)
    limit = .35*sqrt(fck)/gc
    peak = max(corners,key=lambda r: abs(r["stress_mpa"]))
    bars = _local_steel(size,dx,dy,phi,spacing,fck/gc,fyk/gs,k1_factor(fck),property_value(steel,"E")*stress_to_mpa,
                        (max(abs(m2),abs(mx)),max(abs(m3),abs(my))))
    return {"column_id": uid,"label": frame["label"],"node": node,"mat": mat["Label"],"area_id": packet["area_id"],
            "case": case,"step_type": "Single Value","step_number": 0,"solved_sha256": packet["solved_sha256"],
            "top_reference_m": top,"perimeter_centre_m": [x0,y0,z0-depth/2],"column_width_mm": size,
            "cover_mm": cover,"diameter_mm": phi,"spacing_mm": spacing,"height_mm": h,"dx_mm": dx,"dy_mm": dy,
            "depth_m": depth,"width_m": width,"perimeter_m": 4*width,"inside_area_m2": width**2,"shear_area_m2": shear_area,
            "j_m4": j,"gamma_f": share,"soil_fz_mx_my": soil,"soil_pieces": pieces,"sample_count": len(rows),
            "leaf_difference_kpa": difference,"cell_count": len(cells),"physical_horizontal_kN": horizontal,
            "column_f_m": [v2,v3,axial,-m2,m3,torsion],"vnet_kn": vertical,"mx_knm": mx,"my_knm": my,
            "corners": corners,"governing": peak,"fctd_mpa": limit,"utilization": abs(peak["stress_mpa"])/limit,
            "gamma_c_used": gc,"gamma_s_used": gs,
            "gamma_c_statutory_floor_applied": model_gc < 1.50,
            "steel_grade_mpa": fyk,"steel_mm2_per_m": pi*phi**2/4*1000/spacing,"transfer_band": bars,
            "scope": "ONE_STATIC_STRENGTH_STEP_PROPOSED_CAGE","formal_compliance":"NOT_PROVEN",
            "normative_rule_cards": {"k1": k1_binding}}
