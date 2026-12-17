"""Signed contact pressure of one horizontal mat on linear vertical area springs."""
from collections import defaultdict
from math import dist, fsum, isclose
import re
from shlex import split

from ..column_engine.native_archive import finite
from ..etabs_geometry import SLAB_PROPERTIES
from ..etabs_source_gateway_windows import verify
from .analysis_archive import _archive_bytes
from .column_clear_length import _index, _records
from .mixed_demands import linear_coefficients, native_graph


def corner_areas(points):
    """Integrals of the linear triangle or bilinear quadrilateral shape functions."""
    if len(points) not in (3, 4):
        raise ValueError("Contact cells require three or four ordered corners")
    turns = []
    for i, (x, y, _) in enumerate(points):
        before, after = points[i-1], points[(i+1) % len(points)]
        turns.append((after[0]-x)*(before[1]-y) - (after[1]-y)*(before[0]-x))
    if not (all(t > 0 for t in turns) or all(t < 0 for t in turns)):
        raise ValueError("Degenerate or folded contact cell")
    if len(points) == 3:
        return [abs(turns[0])/6] * 3
    # The Jacobian is affine on a straight-sided bilinear cell. Its value
    # at each corner is one quarter of the cross product of its incident edges.
    area = abs(fsum(turns))/4
    return [area/6 + abs(turn)/12 for turn in turns]


def _spring(archive, label, story):
    export = _archive_bytes(archive["model_export_base64"], 64_000_000).decode("utf-8-sig", errors="replace")
    tokens = [split(line.strip()) for line in export.splitlines()
              if line.lstrip().startswith(("UNITS ", "AREAASSIGN ", "AREASPRING "))]
    if [t[1:3] for t in tokens if t[0] == "UNITS"] != [["KN", "M"]]:
        raise ValueError("Read the vertical area stiffness in kN/m³")
    assignment, = [t for t in tokens if t[:3] == ["AREAASSIGN", label, story] and "SPRINGPROP" in t]
    prop = assignment[assignment.index("SPRINGPROP")+1]
    definition, = [t for t in tokens if t[:2] == ["AREASPRING", prop]]
    if len(definition) != 4 or definition[2] != "U3":
        raise ValueError("The report supports a linear local-3 area spring on a horizontal mat")
    stiffness = finite(float(definition[3]), "spring stiffness")
    if stiffness <= 0:
        raise ValueError("The vertical subgrade modulus must be positive")
    return prop, stiffness


def _point(values):
    if not isinstance(values, (list, tuple)) or len(values) != 3:
        raise ValueError("Expected a global point in metres")
    return tuple(finite(component, "global coordinate") for component in values)


def _samples(joints, weights, factors, stiffness):
    rows = []
    max_difference = 0.0
    for node, contributions in weights.items():
        read = joints[node]
        area = fsum(contributions)
        supported = finite(read["support_area_m2"], "total area on the grounded point")
        values = read["cases"]
        if supported <= 0 or supported + 1e-8 < area or set(values) != set(factors):
            raise ValueError("Spring area or signed static case coverage differs at " + node)
        elastic, recorded = [], []
        for case, factor in factors.items():
            relative_uz, ground_fz = values[case]
            p = -stiffness * finite(relative_uz, "relative vertical displacement in m")
            q = finite(ground_fz, "grounded reaction in kN") / supported
            if not isclose(p, q, rel_tol=1e-7, abs_tol=1e-6):
                raise ValueError("Spring displacement and reaction disagree at " + node + "/" + case)
            max_difference = max(max_difference, abs(p-q))
            elastic.append(float(factor)*p)
            recorded.append(float(factor)*q)
        rows.append((node, _point(read["xyz_m"]), area, fsum(elastic), fsum(recorded)))
    return rows, max_difference


def _resultant(rows, reference, pressure_index):
    forces = [row[2]*row[pressure_index] for row in rows]
    return [fsum(forces), fsum((row[1][1]-reference[1])*f for row,f in zip(rows,forces)),
            fsum((reference[0]-row[1][0])*f for row,f in zip(rows,forces))]


def raft_contact(source, packet, input_sha):
    """Reconcile same-step support response. Full-patch applied loads are a separate observation."""
    archive = source["analysis_archive"]
    model = archive["observed_edb_sha256"]
    read = (source.get("pier_section_forces") or {}).get("read") or {}
    shell_read = read.get("pressure_shells") or {}
    solved = None
    if shell_read.get("model_sha256") == read.get("model_sha256") == model:
        verify(shell_read)
        if shell_read.get("solution_role") == "SOLVED_ORIGINAL":
            solved = model
        elif shell_read.get("solution_role") == "INPUT_IDENTICAL_PRIVATE_REANALYSIS":
            generation = (read.get("transition_shells") or {}).get("solution") or {}
            if generation.get("frame_control_matched") is True:
                solved = generation.get("solved_sha256")
    elif packet.get("original_files") and packet.get("base_control") and packet.get("export_sha256"):
        from .raft_punching import _original_export
        _original_export(source, packet, input_sha, schema="tbdy.next.raft-contact-source.v1")
        solved = model
        shell_read = {"solved_sha256": model}
    if (packet.get("schema") != "tbdy.next.raft-contact-source.v1" or packet.get("input_sha256") != input_sha
            or not solved or packet.get("model_sha256") != model
            or packet.get("solved_sha256") != solved or shell_read.get("solved_sha256") != solved
            or not re.fullmatch("[0-9a-f]{64}", str(packet.get("source_manifest_sha256", "")))):
        raise ValueError("Raft contact observations must identify this input and solved model")
    if (packet.get("axes"), packet.get("units"), packet.get("step_type"), packet.get("step_number")) != (
            "Global", "kN,m", "Single Value", 0) or type(packet["step_number"]) is not int:
        raise ValueError("Use signed global kN/m observations from one static step")
    case = packet["case"]
    _, cases, graph = native_graph(source)
    factors = linear_coefficients(case, graph, cases)
    if not factors or any(cases[k]["type"] != "Linear Static" for k in factors):
        raise ValueError("The pressure field requires linear static component cases")

    mat, prop, stiffness, cells, rows, difference = mat_pressure_field(source, packet, factors)
    reference = _point(packet["reference_m"])
    low, high = (func(rows, key=lambda r: r[3]) for func in (min, max))
    return {"area_id": packet["area_id"], "label": mat["Label"], "story": mat["Story"], "case": case,
            "step_type": packet["step_type"], "step_number": packet["step_number"], "model_sha256": model,
            "solved_sha256": packet["solved_sha256"], "source_manifest_sha256": packet["source_manifest_sha256"],
            "spring": prop, "stiffness_kn_m3": stiffness, "case_factors": {k: float(v) for k,v in factors.items()},
            "cell_count": len(cells), "node_count": len(rows), "area_m2": fsum(r[2] for r in rows),
            "qmin_kpa": low[3], "qmin_node": low[0], "qmax_kpa": high[3], "qmax_node": high[0],
            "tension_nodes": sum(r[3] < 0 for r in rows), "zero_nodes": sum(r[3] == 0 for r in rows),
            "reference_m": reference, "pressure_resultant": _resultant(rows, reference, 3),
            "reaction_resultant": _resultant(rows, reference, 4), "max_leaf_difference_kpa": difference,
            "patch_applied_residual": None, "bearing_limit_kpa": None, "bearing_utilization": None}


def mat_pressure_field(source, packet, factors):
    """Resolve the mat mesh and reconcile both signed observations at every joint."""
    tables = source["column_axial"]["r10_source"]["table_reads"]
    geometry = (source.get("vs06_b1_geometry_source") or {}).get("table_reads") or {}
    section_key = "Area Assignments - Section Properties"
    assignments = _records(geometry if section_key in geometry else tables, section_key,
                           "UniqueName Label Story PropType SectProp")
    member = packet["area_id"]
    mat = _index(assignments, "UniqueName")[member]
    properties = _index(_records(tables, SLAB_PROPERTIES, "Name PropType"), "Name")
    if mat["PropType"] != "Slab" or properties[mat["SectProp"]]["PropType"] != "Mat":
        raise ValueError("The selected area must be a mat")
    prop, stiffness = _spring(source["analysis_archive"], mat["Label"], mat["Story"])
    elements = _records(tables, "Objects and Elements - Areas", "ObjName ElmName ElmJt1 ElmJt2 ElmJt3 ElmJt4")
    cells = _index([r for r in elements if r["ObjName"] == member], "ElmName")
    xyz = _index(_records(tables, "Objects and Elements - Joints", "ElmName GlobalX GlobalY GlobalZ",
                          ("GlobalX", "GlobalY", "GlobalZ")), "ElmName")
    joints = packet["joints"]
    weights = defaultdict(list)
    cell_nodes = {}
    for cell in cells.values():
        nodes = [cell[k] for k in ("ElmJt1", "ElmJt2", "ElmJt3")]
        if cell["ElmJt4"] not in (None, "", "None"):
            nodes.append(cell["ElmJt4"])
        cell_nodes[cell["ElmName"]] = nodes
        if any(n not in joints for n in nodes):
            raise ValueError("Missing contact node in cell " + cell["ElmName"])
        coords = [_point(joints[n]["xyz_m"]) for n in nodes]
        for n, point, area in zip(nodes, coords, corner_areas(coords)):
            printed = [float(xyz[n][k]) for k in ("GlobalX", "GlobalY", "GlobalZ")]
            if dist(printed, point) > 0.0001 or abs(point[2] - coords[0][2]) > 1e-8:
                raise ValueError("Contact coordinates or horizontal plane differ at " + n)
            weights[n].append(area)
    if not cells or weights.keys() != joints.keys():
        raise ValueError("Contact observations must cover exactly the selected mat mesh")
    rows, difference = _samples(joints, weights, factors, stiffness)
    if max(r[1][2] for r in rows) - min(r[1][2] for r in rows) > 1e-8:
        raise ValueError("The contact region must occupy one horizontal plane")
    return mat, prop, stiffness, cell_nodes, rows, difference
