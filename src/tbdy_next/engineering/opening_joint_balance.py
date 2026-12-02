"""Signed force and moment balance for generated joints at a stepped wall opening."""
from collections import defaultdict
from math import dist, fsum, isclose
import re

from .basement_pier_geometry import required
from .gravity_wall_cut import joint_action_at_origin
from ..etabs_source_gateway_windows import verify

COMPONENTS = ["F1", "F2", "F3", "M1", "M2", "M3"]
STEP = "Single Value"
SOURCE_KEY = "opening_line_end_read"


def end_plan(tables, owners, point_bases):
    """Freeze incidences from analysis connectivity before consulting any force rows."""
    nodes = set(owners)
    roster = {}
    def rows(group):
        table = tables["Objects and Elements - " + group]
        required(table["status"] == "CAPTURED" and table["row_count"] == len(table["rows"]),
                 "OPENING_CONNECTIVITY_INCOMPLETE")
        return table["rows"]

    joints = [r for r in rows("Joints") if r["ElmName"] in nodes]
    required(len(joints) == len(nodes) == len({r["ElmName"] for r in joints}), "OPENING_JOINT_IDENTITY")
    for r in joints:
        n = r["ElmName"]
        xyz = [float(r["Global"+d]) for d in "XYZ"]
        required(r["ObjType"] == "Shell" and r["ObjName"] == owners[n]
                 and max(abs(x-y) for x,y in zip(xyz, point_bases[n][0], strict=True)) <= 5.1e-6,
                 "OPENING_GENERATED_JOINT_REQUIRED")
    def add(group, row, node, end):
        key = (row["ObjName"], row["ElmName"], node)
        required(key not in roster, "OPENING_DUPLICATE_INCIDENCE")
        roster[key] = {"group": group, "owner": key[0], "element": key[1], "point": node, "end": end}

    for r in rows("Areas"):
        corners = [r.get("ElmJt"+str(i)) for i in range(1,5)]
        for n in corners:
            if n in nodes:
                required(r["ObjType"] == "Wall" and r["ObjName"] in owners.values(),
                         "OPENING_ADDITIONAL_SHELL_AT_JOINT")
                add("shell", r, n, "corner")
    for r in rows("Frames"):
        ends = [r["ElmJtI"], r["ElmJtJ"]]
        touched = nodes.intersection(ends)
        if touched:
            required(r["ObjType"] == "Shell" and r["ObjName"] in owners.values()
                     and r["ElmName"].startswith("@LC-") and ends[0] != ends[1], "OPENING_UNKNOWN_LINE_ACTION")
            group = "internal" if len(touched) == 2 else "crossing"
            for side,n in zip("IJ", ends, strict=True):
                if n in touched:
                    add(group, r, n, side)
    for n in nodes:
        required(any(r["group"] == "shell" and r["point"] == n for r in roster.values()),
                 "OPENING_SHELL_INCIDENCE_REQUIRED")
    return roster


def archived_actions(edge, roster, case):
    required(edge["components"] == COMPONENTS, "OPENING_POINT_COMPONENTS_DIFFER")
    result = {}
    nodes = {r["point"] for r in roster.values()}
    for family in ("areas", "frames"):
        for owner,item in edge[family].items():
            for idx,(element,node) in enumerate(item["corners"]):
                if node not in nodes:
                    continue
                key = (owner,element,node)
                required(key in roster and (roster[key]["group"] == "shell") == (family == "areas")
                         and key not in result, "OPENING_FORCE_INCIDENCE_DIFFERS")
                steps = item["cases"].get(case, {})
                if STEP in steps:
                    required(set(steps) == {STEP} and len(steps[STEP]) == len(item["corners"]),
                             "OPENING_SIGNED_STEP_AMBIGUOUS")
                    result[key] = steps[STEP][idx]
    return result


def supplemental_actions(record, captured, case, roster):
    if record is None:
        return {}
    verify(record)
    required(record["schema"] == "tbdy.next.opening-line-ends.v1" and record["units"] == 6
             and record["selection_restored"] is True and record["shell_witness_verified"] is True
             and record["solved_sha256"] == captured["solved_sha256"]
             and record["pressure_payload_sha256"] == captured["payload_sha256"]
             and record["components"] == COMPONENTS, "OPENING_LINE_SOURCE_GENERATION_DIFFERS")
    found = {}
    for row in record["rows"]:
        if row["case"] != case:
            continue
        key = (row["owner"], row["element"], row["point"])
        if key not in roster:
            continue
        required(roster[key]["end"] == row["end"] and roster[key]["group"] != "shell"
                 and row["step"] == STEP and row["step_number"] == 0 and key not in found
                 and row["method"] in ("FrameJointForce", "AreaJointForceShell",
                                       "Element Joint Forces - Frame", "Element Joint Forces - Shells"),
                 "OPENING_LINE_SOURCE_IDENTITY_DIFFERS")
        found[key] = row["local_kn_knm"]
    return found


def balance(terms):
    if not terms or any(t is None for t in terms):
        return {"residual_kn_knm": None, "limits_kn_knm": None, "balanced": None}
    cols = list(zip(*terms, strict=True))
    sums = [fsum(c) for c in cols]
    limits = [max(.020, 1e-6*fsum(map(abs,c))) for c in cols]
    return {"residual_kn_knm": sums, "limits_kn_knm": limits,
            "balanced": all(abs(s) <= l for s,l in zip(sums,limits,strict=True))}


def evaluate(roster, local, bases, origin):
    """Sum external ends once. Check each internal pair and each node about the same datum."""
    terms, by_node, by_line = [], defaultdict(list), defaultdict(list)
    groups = {"shell": [], "crossing": [], "internal": []}
    for key,row in sorted(roster.items()):
        xyz,matrix = bases[row["point"]]
        value = joint_action_at_origin(local[key],matrix,xyz,origin) if key in local else None
        terms.append({**row,"global_kn_knm": value})
        groups[row["group"]].append(value)
        by_node[row["point"]].append(value)
        if row["group"] == "internal":
            by_line[row["element"]].append(value)
    required(all(len(pair) == 2 for pair in by_line.values()), "OPENING_INTERNAL_LINE_INCIDENCE")
    exterior = balance(groups["shell"] + groups["crossing"])
    nodes = {n: balance(v) for n,v in by_node.items()}
    pairs = {e: balance(v) for e,v in by_line.items()}
    checks = [r["balanced"] for r in (exterior,*nodes.values(),*pairs.values())]
    status = "FAIL" if False in checks else "HOLD" if None in checks else "BALANCED"
    return {"status": status, "terms": terms, "nodes": nodes, "internal_lines": pairs, "body": exterior,
            "coverage": {g: [sum(v is not None for v in vals),len(vals)] for g,vals in groups.items()},
            "shell_subtotal_kn_knm": balance(groups["shell"])["residual_kn_knm"]}


def primary_joint_balance(source, captured, short, full, controls, deck):
    """Start at the short wall's single interior control under the signed soil combination."""
    case = "Soil_Ult"
    selected = [r for r in controls if r["case"] == case]
    required(len(selected) == 1, "One short-wall interior Soil_Ult control is required")
    row = selected[0]
    p = row["point"]
    edge = captured["edge_actions"]
    bases = edge["point_bases"]
    origin = bases[p][0]
    low,high = row["tributary_m"]
    opposite = [n for n in full["native_support_edges"]["I"]["nodes"][1:-1]
          if n != p and low < bases[n][0][2] < high and dist(origin[:2],bases[n][0][:2]) < 1e-7]
    required(len(opposite) == 1, "One opposing interior joint within the tributary is required")
    owners = {p:short["member"], opposite[0]:full["member"]}
    # The native shell end actions include their consistent element loading.
    # A discrete point load, support or additional element needs its own incident row.
    springs = source["vs04_diaphragm_probe"]["damping_source_context"]["tables"]["Area Assignments - Area Springs"]
    mesh = source["column_axial"]["r10_source"]["table_reads"]
    stories = {r["Story"] for r in mesh["Objects and Elements - Joints"]["rows"] if r["ElmName"] in owners}
    required(springs["status"] in ("CAPTURED", "EMPTY_TABLE") and springs["row_count"] == len(springs["rows"])
             and not any(r["Story"] in stories for r in springs["rows"])
             and not re.search(r'^\s*(?:POINTLOAD|JOINTLOAD|LINKOBJ|LINK|SOLID|TENDON)\s',deck,re.M)
             and not any(re.search(r'^\s*POINTASSIGN\s+"[^"]+"\s+"'+re.escape(story)+r'".*\b(?:RESTRAINT|SPRING)\b',deck,re.M)
                         for story in stories), "OPENING_EXTERNAL_NODAL_ACTIONS_REQUIRE_BINDING")
    roster = end_plan(mesh,owners,bases)
    required({v["group"] for v in roster.values()} == {"shell", "crossing", "internal"},
             "Opening requires an identified internal connection and crossing ends")
    local = archived_actions(edge,roster,case)
    supplement = supplemental_actions(source.get(SOURCE_KEY),captured,case,roster)
    for key,value in supplement.items():
        required(key not in local or all(isclose(a,b,abs_tol=1e-8,rel_tol=1e-10)
                 for a,b in zip(local[key],value,strict=True)), "OPENING_ARCHIVE_AND_READ_DISAGREE")
        local[key] = value
    return {**evaluate(roster,local,bases,origin), "case":case, "step":STEP, "origin_m":origin,
            "tributary_m":[low,high], "point_owners":owners, "panels":[short["wall"],full["wall"]],
            "solved_sha256":captured["solved_sha256"], "pressure_payload_sha256":captured["payload_sha256"]}
