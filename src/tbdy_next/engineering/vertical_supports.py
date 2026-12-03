"""TBDY Table 3.6 B3. Trace physical vertical-member connections in a sealed ETABS census."""
from collections import defaultdict
from decimal import Decimal
from math import hypot

from ..physical_story_scope import verified_excluded_stories
from ..story_geometry import read_source_table, read_story_levels


def column_on_beam_rule(*, at_end, supported_ends, free_end_confirmed=False):
    """Use the declared support roles of a span. A missing connection does not establish a free end."""
    if at_end and supported_ends == 1 and free_end_confirmed:
        return "3.6.2.4(a): column on a cantilever is prohibited"
    if not at_end and supported_ends == 2:
        return "3.6.2.4(b): vertical earthquake calculation under 4.4.3 required"
    return "Support roles require verification"


def _wall_edges(nodes, xyz):
    # Only a vertical four-sided panel with two actual horizontal boundary edges.
    if len(nodes) != 4:
        return None
    low, high = min(xyz[n][2] for n in nodes), max(xyz[n][2] for n in nodes)
    if low == high:
        return None
    boundary = list(zip(nodes, nodes[1:] + nodes[:1]))
    if any(xyz[a][2] != xyz[b][2] and xyz[a][:2] != xyz[b][:2] for a, b in boundary):
        return None
    edges = [(a, b) for a, b in boundary if xyz[a][2] == xyz[b][2]]
    if len(edges) != 2:
        return None
    bottom, top = sorted(edges, key=lambda e: xyz[e[0]][2])
    bottom, top = (tuple(sorted(e, key=lambda n: xyz[n][:2])) for e in (bottom, top))
    if xyz[bottom[0]][:2] == xyz[bottom[1]][:2] or any(xyz[a][:2] != xyz[b][:2] for a, b in zip(bottom, top)):
        return None
    return bottom, top


def _beam_at_joint(joint, beams, xyz, lower_columns, lower_walls):
    legs = []
    for uid, (a, b) in beams:
        other = b if a == joint else a
        attached = [f"column {k}" for k in lower_columns[other]] + [f"wall {k}" for k in lower_walls[other]]
        legs.append((uid, other, attached))
    ends = [f"Beam {uid}: {joint} → {other} ({', '.join(attached) or 'support unverified'})"
            for uid, other, attached in legs]
    if len(legs) == 2 and all(attached for _, _, attached in legs):
        p = xyz[joint]
        a, b = (tuple(value-origin for value, origin in zip(xyz[n], p)) for _, n, _ in legs)
        if (a[2] == b[2] == 0 and a[0]*b[1] == a[1]*b[0] and a[0]*b[0]+a[1]*b[1] < 0):
            rule = column_on_beam_rule(at_end=False, supported_ends=2)
            return ends, "Two supported collinear beam legs. Verify span continuity. " + rule
    if len(legs) == 1 and legs[0][2]:
        return ends, "One supported beam leg. Verify free-end and restraint conditions for 3.6.2.4(a)"
    return ends, "Receiving span and end support roles unverified"


def vertical_support_paths(source, scope):
    result = {"schema": "tbdy.next.vertical-support-paths.v1", "status": "Source inventory incomplete",
              "source_sha256": None, "scope_sha256": None, "vertical_members": None,
              "base_members": [], "rows": [], "witnesses": [], "formal_compliance": "NOT_PROVEN",
              "engineering_release": "NOT_READY"}
    if not source or not scope or not scope.get("source_inventory_complete"):
        return result
    try:
        verified_excluded_stories(scope, source)
        levels, _ = read_story_levels(source)
        datum = levels[0].elevation_m - levels[0].height_m
        inv = source["physical_object_inventory"]
        points = read_source_table(source, "Point Object Connectivity", ("UniqueName","X","Y","Z"),
                                   {axis:"m" for axis in "XYZ"})
        xyz = {p["UniqueName"]: tuple(Decimal(p[k]) for k in "XYZ") for p in points}
        objects = {kind: {row["name"]: row["point_names"] for row in rows}
                   for kind, rows in inv["objects"].items()}
        frames = (read_source_table(inv, "Frame Assignments - Summary", ("UniqueName", "Type"), {})
                  if objects["Frame"] else [])
        areas = (read_source_table(inv, "Area Assignments - Section Properties", ("UniqueName", "PropType"), {})
                 if objects["Area"] else [])
    except (ValueError, KeyError, TypeError, IndexError, ArithmeticError) as exc:
        result["reason"] = str(exc)
        return result

    columns, walls, beams = {}, {}, defaultdict(list)
    lower_columns, lower_walls, upper_walls = defaultdict(list), defaultdict(list), defaultdict(list)
    wall_tops = defaultdict(list)
    verticals = []
    for frame in frames:
        uid = frame["UniqueName"]
        nodes = objects["Frame"][uid]
        if frame["Type"] == "Beam":
            for node in nodes:
                beams[node].append((uid, nodes))
        elif frame["Type"] == "Column":
            verticals.append(("Column", frame, nodes))
            a, b = sorted(nodes, key=lambda n: xyz[n][2])
            if xyz[a][:2] == xyz[b][:2] and xyz[a][2] < xyz[b][2]:
                columns[uid] = (a, b)
                lower_columns[b].append(uid)
    for area in areas:
        if area["PropType"] != "Wall":
            continue
        uid = area["UniqueName"]
        nodes = objects["Area"][uid]
        verticals.append(("Wall", area, nodes))
        edges = _wall_edges(nodes, xyz)
        if edges:
            bottom, top = walls[uid] = edges
            wall_tops[frozenset(top)].append(uid)
            for n in bottom:
                upper_walls[n].append(uid)
            for n in top:
                lower_walls[n].append(uid)

    result.update(source_sha256=source["payload_sha256"], scope_sha256=scope["scope_sha256"],
                  vertical_members=len(verticals), base_elevation_m=str(datum))
    rows = result["rows"]
    for kind, data, nodes in sorted(verticals, key=lambda v: (v[0], v[1].get("Label") or "", v[1]["UniqueName"])):
        uid = data["UniqueName"]
        z = min(xyz[n][2] for n in nodes)
        if z == datum:
            result["base_members"].append({"kind":kind, "id":uid})
            continue
        row = {"kind": kind, "id": uid, "label": data.get("Label") or kind,
               "story": data.get("Story") or "Unassigned", "z_m": str(z),
               "joints":[], "receiver_ids":[], "connections":[], "edge_length_m":None,
               "status":"Unresolved geometry", "finding":"Vertical member geometry requires review"}
        rows.append(row)
        if kind == "Column" and uid in columns:
            node = columns[uid][0]
            row["joints"] = [node]
            receivers = lower_columns[node]
            if len(receivers) == 1:
                row.update(receiver_ids=[f"Column {receivers[0]}"], status="Direct column",
                           finding="Upper and lower vertical axes meet at the same native joint")
            else:
                legs, finding = _beam_at_joint(node, beams[node], xyz, lower_columns, lower_walls)
                if receivers or lower_walls[node]:
                    finding = "Multiple or wall support paths require independent verification"
                row.update(receiver_ids=[f"Column {x}" for x in receivers] + [f"Wall {x}" for x in lower_walls[node]],
                           connections=legs, finding=finding)
        elif kind == "Wall" and uid in walls:
            bottom, top = walls[uid]
            row["joints"] = list(bottom)
            a, b = (xyz[n] for n in bottom)
            row["edge_length_m"] = hypot(a[0]-b[0], a[1]-b[1])
            receivers = wall_tops[frozenset(bottom)]
            if len(receivers) == 1:
                row.update(receiver_ids=[f"Wall {receivers[0]}"], status="Direct wall",
                           finding="Full lower edge shares both native joints with the wall below")
                for n in bottom:
                    if len(lower_walls[n]) != len(upper_walls[n]):
                        row["connections"].append(f"Joint {n} · lower walls {', '.join(sorted(lower_walls[n]))} / "
                                                  f"upper walls {', '.join(sorted(upper_walls[n]))}")
                if row["connections"]:
                    row["status"] = "Supported wall junction"
            else:
                row.update(status="Receiver unverified", finding="Verify a lower column or in-plane beam support for 3.6.2.4(c)/(d).")
                # A shared upper joint and a collinear side continuing below the soffit establish side geometry only.
                for foot, head in zip(bottom, top):
                    for other in lower_walls[head]:
                        if other != uid:
                            ob, ot = walls[other]
                            opposite = ob[ot.index(head)]
                            if xyz[opposite][:2] == xyz[foot][:2] and xyz[opposite][2] < z:
                                row["connections"].append(f"Wall {other} at upper joint {head}, down to joint {opposite}")
                for foot in bottom:
                    row["connections"].extend(f"Column {k} at lower joint {foot}" for k in lower_columns[foot])
                    row["connections"].extend(f"Beam {k} at lower joint {foot}" for k, _ in beams[foot])
                row["receiver_ids"] = [f"Wall {k}" for k in receivers]

    controls = [row for row in rows if row["status"] == "Direct column"]
    if not controls:
        controls = [row for row in rows if row["status"] == "Direct wall"]
    result["witnesses"] = [row for row in rows if row["status"] not in ("Direct column","Direct wall")] + controls[:1]
    result.update(status="Physical support paths reviewed", expected_interfaces=len(rows),
                  direct_interfaces=sum(row["status"] in ("Direct column","Direct wall","Supported wall junction") for row in rows))
    return result
