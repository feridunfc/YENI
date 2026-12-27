"""TS 500 minimum thickness for rectangular, uniformly loaded two-way (Eq. 11.1) and one-way (cl. 11.2.2) slab bays on beams."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from shlex import split

from ..etabs_geometry import SLAB_PROPERTIES
from ..verification.rule_cards import require_rule_card
from .analysis_archive import _archive_bytes
from .column_clear_length import _index, _records
from .perimeter_pressure import _clip
from .raft_perimeter_geometry import pairs


def _number(value):
    result = Decimal(str(value))
    if not result.is_finite():
        raise ValueError("Nonfinite model dimension")
    return result


def minimum_thickness_mm(clear_mm, aspect, continuity):
    """TS 500 §11.4.2, Eq. 11.1. All lengths use mm."""
    clear, m, alpha = map(_number, (clear_mm, aspect, continuity))
    if clear <= 0 or not 1 <= m <= 2 or not 0 <= alpha <= 1:
        raise ValueError("Invalid short clear span, two-way aspect ratio or continuity")
    return max(Decimal(80), clear * (1 - alpha / 4) / (15 + 20 / m))


def one_way_minimum_thickness_mm(clear_mm, continuous_supports):
    """TS 500 §11.2.2 one-way slab minimum thickness. All lengths use mm."""
    clear = _number(clear_mm)
    supports = _number(continuous_supports)
    if (clear <= 0 or supports not in (0, 1, 2)
            or supports != supports.to_integral_value()):
        raise ValueError("Invalid short clear span or one-way support continuity")
    return max(Decimal(80), clear / (Decimal(30) if supports else Decimal(25)))


def _value(tokens, key):
    return tokens[tokens.index(key) + 1]


def _unique(rows, key):
    index = {}
    for row in rows:
        identity = key(row)
        if identity in index:
            raise ValueError(f"Duplicate export record {identity}")
        index[identity] = row
    return index


def _mm_to_m_str(token):
    return format(_number(token) / Decimal(1000), "f")


def _normalize_nmm_sections(sections):
    for row in sections["POINT COORDINATES"]:
        if row and row[0] == "POINT" and len(row) in (4, 5):
            for idx in range(2, len(row)):
                row[idx] = _mm_to_m_str(row[idx])
    for row in sections["FRAME SECTIONS"]:
        if row and row[0] == "FRAMESECTION":
            for idx in range(len(row) - 1):
                if row[idx] in ("B", "D", "TF", "TW"):
                    row[idx + 1] = _mm_to_m_str(row[idx + 1])
    for row in sections["SLAB PROPERTIES"]:
        if row and row[0] == "SHELLPROP":
            for idx in range(len(row) - 1):
                if row[idx] == "SLABTHICKNESS":
                    row[idx + 1] = _mm_to_m_str(row[idx + 1])
    return sections


def _sections(raw):
    required = {"CONTROLS", "STORIES - IN SEQUENCE FROM TOP", "FRAME SECTIONS",
                "POINT COORDINATES", "LINE CONNECTIVITIES", "LINE ASSIGNS",
                "AREA CONNECTIVITIES", "AREA ASSIGNS", "SLAB PROPERTIES", "SHELL OBJECT LOADS",
                "POINT OBJECT LOADS", "END OF MODEL FILE"}
    sections = {}
    section = None
    try:
        deck = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        deck = raw.decode("cp1254")
    for line in deck.splitlines():
        if line.startswith("$"):
            section = line[1:].strip()
            if section in required:
                if section in sections:
                    raise ValueError(f"Repeated model export section {section}")
                sections[section] = []
        elif section in sections and line.strip():
            sections[section].append(split(line))
    missing = required - sections.keys()
    units_set = {tuple(r) for r in sections.get("CONTROLS", []) if r and r[0] == "UNITS"}
    if missing or units_set not in ({("UNITS", "KN", "M", "C")}, {("UNITS", "N", "MM", "C")}):
        raise ValueError(f"Complete kN-m or N-mm model export required. Missing sections {sorted(missing)}")
    if units_set == {("UNITS", "N", "MM", "C")}:
        return _normalize_nmm_sections(sections)
    return sections


def _tagged(rows, tag):
    return (r for r in rows if r[0] == tag)


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1]


def _delta(a, b):
    return a[0] - b[0], a[1] - b[1]


def _in_square(points):
    """Clip a polygon or a two-point segment to the candidate's local unit square."""
    for axis, bound, sign in ((0, 0, 1), (0, 1, -1), (1, 0, 1), (1, 1, -1)):
        if not points:
            break
        points = _clip(points, axis, bound, sign)
    return points


def _positive_area(poly):
    return bool(poly) and sum(x * b - y * a for (x, y), (a, b) in pairs(poly)) != 0


def _inside_segment(coords):
    points = _in_square(coords)
    return bool(points) and all(0 < sum(p[j] for p in points) < len(points) for j in (0, 1))


@dataclass
class _Beam:
    uid: str
    nodes: tuple
    points: tuple
    width: Decimal | None
    meshes_intersections: bool


def _simplify_collinear_ring(nodes, ring):
    """Collapse strictly collinear interior edge vertices on a closed polygon ring.

    Returns (corner_nodes, corner_ring, side_edge_indices) where
    side_edge_indices[k] lists the original edge indices along reduced side k.
    Raises ValueError("Requires one rectangular physical bay") if duplicate nodes
    exist or the simplified boundary does not have exactly 4 corners.
    """
    n = len(nodes)
    if n < 4 or len(set(nodes)) != n:
        raise ValueError("Requires one rectangular physical bay")
    corner_indices = []
    for i in range(n):
        p0, p1, p2 = ring[i - 1], ring[i], ring[(i + 1) % n]
        d1 = _delta(p1, p0)
        d2 = _delta(p2, p1)
        cross = d1[0] * d2[1] - d1[1] * d2[0]
        dot = _dot(d1, d2)
        # Keep vertex unless it lies strictly between its neighbors on the same line.
        if cross == 0 and dot > 0:
            continue
        corner_indices.append(i)
    if len(corner_indices) != 4:
        raise ValueError("Requires one rectangular physical bay")
    c_nodes = [nodes[i] for i in corner_indices]
    c_ring = [ring[i] for i in corner_indices]
    side_edge_indices = []
    for k in range(4):
        start = corner_indices[k]
        end = corner_indices[(k + 1) % 4]
        span = []
        idx = start
        while idx != end:
            span.append(idx)
            idx = (idx + 1) % n
        side_edge_indices.append(tuple(span))
    return c_nodes, c_ring, tuple(side_edge_indices)


def _classify_slab_thickness_reason(row):
    """Bucket a slab_thickness row into a deterministic diagnostic category."""
    status = str(row.get("status") or "").strip()
    if status == "Meets minimum":
        return "evaluated_meets_minimum"
    if status == "Below minimum":
        return "evaluated_below_minimum"
    if status == "Outside scope":
        return "outside_scope"
    reason = str(row.get("reason") or "").strip()
    low = reason.lower()
    if reason.startswith("Sloped or vertically offset") or reason.startswith("Overlapping sloped or vertically offset"):
        return "sloped_or_vertically_offset"
    if "rectangular" in low:
        return "non_rectangular_or_multibay"
    if "unshifted top face" in low:
        return "cardinal_point_not_top_or_offset"
    if "interior support" in low or "opening" in low or "interior point loading" in low:
        return "interior_support_or_opening"
    if "beam" in low or "continuity" in low or "shared panel corner" in low or "partly continuous" in low:
        return "incomplete_or_non_beam_edge_support"
    return "other_missing_input"


def _coverage(intervals):
    """An entire continuous side may abut multiple physical slab objects."""
    end = Decimal(0)
    last_node = None
    for low, high, first, last in sorted(intervals):
        if low != end or (last_node is not None and first != last_node):
            raise ValueError("Overlapping or partly continuous support edge")
        end, last_node = high, last
    if end not in (0, 1):
        raise ValueError("Partly continuous support edge")
    return end == 1


class _Floor:
    """Physical panel boundaries, floor loads and supports on a single storey."""

    def __init__(self, story, deck, area_objects, frames, points, lines, area_shapes, sections):
        levels = [row[1] for row in _tagged(deck["STORIES - IN SEQUENCE FROM TOP"], "STORY")]
        level = levels.index(story)
        self.xy = {k: tuple(map(_number, v[2:4])) for k, v in points.items()}
        self.z = {k: _number(v[4]) if len(v) == 5 else Decimal(0) for k, v in points.items()}
        if any(len(v) not in (4, 5) for v in points.values()):
            raise ValueError("Unresolved point coordinate format")
        self.panels, self.openings, self.supports = {}, {}, []
        self.beams = []
        for row in _tagged(deck["AREA ASSIGNS"], "AREAASSIGN"):
            distance = level - levels.index(row[2])
            shape = area_shapes[row[1]]
            if distance > 0 and shape[2] == "PANEL":
                count = int(shape[3])
                offsets = [int(offset) for offset in shape[4 + count:]]
                if min(offsets) <= distance <= max(offsets):
                    self.supports.extend(pairs([self.xy[node] for node in shape[4:4 + count]]))
        area_assigns = _unique((v for v in _tagged(deck["AREA ASSIGNS"], "AREAASSIGN") if v[2] == story),
                               lambda v: v[1])
        if set(area_assigns) != set(area_objects):
            raise ValueError("Native and export area rosters differ on this storey")
        releases = defaultdict(set)
        self.unresolved_releases = {}
        self.unresolved_geometry = {}
        self.unresolved_polys = {}
        for tag in deck["AREA ASSIGNS"]:
            if tag[2] == story and tag[0] == "AREAEDGERELEASE":
                if len(tag) != 5 or tag[4] != "MOMENT":
                    self.unresolved_releases[tag[1]] = "Unresolved area edge release"
                    continue
                releases[tag[1]].add(int(tag[3]) - 1)
        self.loads = defaultdict(list)
        for row in deck["SHELL OBJECT LOADS"]:
            if row[2] == story:
                self.loads[row[1]].append(row)
        self.loaded_points = [self.xy[r[1]] for r in deck["POINT OBJECT LOADS"] if r[2] == story]
        for label, native in area_objects.items():
            shape = area_shapes[label]
            n = int(shape[3])
            nodes = shape[4:4 + n]
            if n < 3 or len(shape) != 4 + 2*n:
                raise ValueError(f"Unresolved area outline at {label}")
            ring = [self.xy[k] for k in nodes]
            assigned = area_assigns[label]
            if native["PropType"] == "Wall":
                self.supports.extend(pairs(ring))
                continue
            if native["PropType"] == "Deck":
                # Composite deck areas are outside the TS 500 Eq. 11.1 cast-in-place panel branch.
                continue
            if native["PropType"] not in ("Slab", "Opening"):
                raise ValueError(f"Unresolved area role at {label}")
            if any(v != "0" for v in shape[4 + n:]) or any(self.z[k] for k in nodes):
                if native["PropType"] == "Slab":
                    self.unresolved_geometry[label] = f"Sloped or vertically offset panel geometry at {label}"
                    self.unresolved_polys[label] = ring
                    continue
                if native["PropType"] == "Opening":
                    if _value(assigned, "OPENING") != "Yes":
                        raise ValueError(f"Opening assignment differs at {label}")
                    self.openings[label] = ring
                    continue
                raise ValueError(f"Sloped or vertically offset panel geometry at {label}")
            if native["PropType"] == "Opening":
                if _value(assigned, "OPENING") != "Yes":
                    raise ValueError(f"Opening assignment differs at {label}")
                self.openings[label] = ring
                continue
            if shape[2] != "FLOOR" or _value(assigned, "SECTION") != native["SectProp"]:
                raise ValueError(f"Area type or section mismatch at {label}")
            if any(i < 0 or i >= n for i in releases[label]):
                raise ValueError(f"Invalid released edge at {label}")
            self.panels[label] = (nodes, ring, releases[label], assigned)
        beam_labels = set()
        export_sections = _unique((r for r in deck["FRAME SECTIONS"] if "SHAPE" in r), lambda r: r[1])
        grouped, order, seen = {}, [], {}
        for raw in _tagged(deck["LINE ASSIGNS"], "LINEASSIGN"):
            key = (raw[1], raw[2])
            if key not in grouped:
                grouped[key] = [raw[0], raw[1], raw[2]]
                order.append(key)
                seen[key] = {}
            for p in range(3, len(raw) - 1, 2):
                name, value = raw[p], raw[p + 1]
                if name in ("SECTION", "CARDINALPT", "AUTOMESH", "MESHATINTERSECTIONS"):
                    if name in seen[key] and (name == "SECTION" or seen[key][name] != value):
                        raise ValueError(f"Duplicate beam assignment at {raw[1]}")
                    seen[key][name] = value
            grouped[key].extend(raw[3:])
        for key in order:
            assigned = grouped[key]
            label, assigned_story = key
            line = lines[label]
            i, j = line[3:5]
            if assigned_story != story:
                distance = level - levels.index(assigned_story)
                if 0 < distance <= int(line[5]):
                    self.supports.append((self.xy[i], self.xy[j]))
                continue
            self.supports.append((self.xy[i], self.xy[j]))
            if line[2] == "BEAM":
                if label in beam_labels:
                    raise ValueError(f"Duplicate beam assignment at {label}")
                beam_labels.add(label)
                native = frames.get((story, label), {})
                section = sections.get(native.get("AnalysisSect"), {})
                exported = export_sections.get(native.get("AnalysisSect"), ())
                centred = ("SHAPE" in exported and _value(exported, "SHAPE") == "Concrete Rectangular"
                           and "B" in exported and "t2" in section
                           and _number(_value(exported, "B")) == _number(section["t2"])
                           and "CARDINALPT" in assigned and _value(assigned, "CARDINALPT") == "8"
                           and not any("OFFSET" in token for token in assigned)
                           and (native.get("AxisAngle") in (None, "", "None") or _number(native.get("AxisAngle")) == 0)
                           and native.get("Type") == "Beam" and section.get("DesignType") == "Beam"
                           and _value(assigned, "SECTION") == section.get("Name")
                           and len(line) == 6 and line[5] == "0" and self.z[i] == self.z[j] == 0)
                meshes = ("AUTOMESH" in assigned and _value(assigned, "AUTOMESH") == "YES"
                          and "MESHATINTERSECTIONS" in assigned and _value(assigned, "MESHATINTERSECTIONS") == "YES")
                self.beams.append(_Beam(native.get("UniqueName"), (i, j), (self.xy[i], self.xy[j]),
                                       _number(section["t2"]) if centred else None, meshes))
        if beam_labels != {k[1] for k, r in frames.items() if k[0] == story and r["Type"] == "Beam"}:
            raise ValueError("Native and export beam rosters differ on this storey")

    def evaluate(self, label, shell, result):
        if label in self.unresolved_releases:
            raise ValueError(self.unresolved_releases[label])
        if label in self.unresolved_geometry:
            raise ValueError(self.unresolved_geometry[label])
        nodes, ring, released, assignment = self.panels[label]
        c_nodes, c_ring, side_edge_indices = _simplify_collinear_ring(nodes, ring)
        u, v = _delta(c_ring[1], c_ring[0]), _delta(c_ring[3], c_ring[0])
        uu, vv = _dot(u, u), _dot(v, v)
        if not uu or not vv or _dot(u, v) != 0 or _delta(c_ring[2], c_ring[3]) != u:
            raise ValueError("Requires a rectangular panel")
        released_sides = {
            side_idx for side_idx, orig_edges in enumerate(side_edge_indices)
            if any(e in released for e in orig_edges)
        }
        panel_node_set = set(nodes)

        def local(p):
            offset = _delta(p, c_ring[0])
            return _dot(offset, u) / uu, _dot(offset, v) / vv

        lengths = (uu.sqrt(), vv.sqrt())
        aspect = max(lengths) / min(lengths)
        result.update(axis_short_m=float(min(lengths)), axis_long_m=float(max(lengths)), aspect=float(aspect))
        if not self._centred_slab(assignment) or shell["ModelType"] not in ("Shell-Thin", "Shell-Thick", "Membrane"):
            raise ValueError("Requires a horizontal flexural slab with an unshifted top face")
        if any(_in_square([local(p) for p in hole]) for hole in self.openings.values()):
            raise ValueError("An explicit opening intersects the panel")
        for other, poly in self.unresolved_polys.items():
            if _positive_area(_in_square([local(p) for p in poly])):
                raise ValueError(f"Overlapping sloped or vertically offset panel {other}")
        if any(_inside_segment([local(a), local(b)]) for a, b in self.supports):
            raise ValueError("An interior support or frame divides this panel")
        if any(all(0 < x < 1 for x in local(p)) for p in self.loaded_points):
            raise ValueError("Interior point loading requires a separate assessment")
        gravity = []
        for load in self.loads[label]:
            kind = _value(load, "TYPE")
            if kind == "TEMP":
                continue
            if load[0] != "AREALOAD" or kind != "UNIFF" or _value(load, "DIR") not in ("GRAV", "Z"):
                raise ValueError("Nonuniform or unidentified area loading")
            if _number(_value(load, "FVAL")):
                gravity.append(_value(load, "LC"))
        if not gravity:
            raise ValueError("Uniform gravity area load required")
        widths, beam_ids = [], []
        mesh_at_beams = ("OBJMESHTYPE" in assignment and _value(assignment, "OBJMESHTYPE") == "AUTOMESH"
                         and any(field == "MESHAT" and value == "BEAMS" for field, value in zip(assignment, assignment[1:])))
        for a, b in pairs(c_nodes):
            width, ids = self._edge_beams(a, b, mesh_at_beams)
            widths.append(width)
            beam_ids.append(ids)
        result["edge_beam_ids"] = beam_ids
        clear = [lengths[0] - (widths[1] + widths[3]) / 2, lengths[1] - (widths[0] + widths[2]) / 2]
        if min(clear) <= 0:
            raise ValueError("Beam faces leave no clear span")
        short_clear = max(x for x, l in zip(clear, lengths) if l == min(lengths))
        thickness = _number(shell["Thickness"]) * 1000
        if aspect > 2:
            binding = require_rule_card("TS500_11_2_2_ONE_WAY_THICKNESS")
            long_edges = (0, 2) if lengths[0] > lengths[1] else (1, 3)
            continuous_edges, neighbors = self._continuous_edges(
                label, c_nodes, released_sides, shell, local, edges=long_edges, panel_nodes=panel_node_set
            )
            continuous_supports = sum(1 for i in long_edges if continuous_edges[i])
            support_length = 2 * max(lengths)
            continuous = continuous_supports * max(lengths)
            required = one_way_minimum_thickness_mm(short_clear * 1000, continuous_supports)
            result.update(slab_action="one_way", code_clause="TS 500 §11.2.2",
                          rule_card_id=binding["rule_card_id"],
                          normative_status=binding["normative_status"],
                          clause_excerpt_ref=binding["clause_excerpt_ref"],
                          continuous_supports=continuous_supports,
                          clear_short_m=float(short_clear), continuous_m=float(continuous),
                          perimeter_m=float(support_length), continuity=float(continuous / support_length),
                          required_mm=float(required), neighbors=neighbors, load_patterns=sorted(set(gravity)),
                          status="Meets minimum" if thickness >= required else "Below minimum")
            if shell["ModelType"] == "Membrane":
                result["model_type"] = "Membrane"
            return
        continuous_edges, neighbors = self._continuous_edges(
            label, c_nodes, released_sides, shell, local, panel_nodes=panel_node_set
        )
        perimeter = 2 * sum(lengths)
        continuous = sum((lengths[i % 2] for i, is_continuous in enumerate(continuous_edges) if is_continuous), Decimal(0))
        required = minimum_thickness_mm(short_clear * 1000, aspect, continuous / perimeter)
        result.update(slab_action="two_way", code_clause="TS 500 §11.4.2 Eq. 11.1",
                      clear_short_m=float(short_clear), continuous_m=float(continuous), perimeter_m=float(perimeter),
                      continuity=float(continuous / perimeter), required_mm=float(required),
                      neighbors=neighbors, load_patterns=sorted(set(gravity)),
                      status="Meets minimum" if thickness >= required else "Below minimum")
        if shell["ModelType"] == "Membrane":
            result["model_type"] = "Membrane"

    def _continuous_edges(self, label, nodes, released, shell, local, edges=(0, 1, 2, 3), panel_nodes=None):
        """Identify opposite slabs on the same physical edge, preserving moment releases."""
        allowed_nodes = panel_nodes if panel_nodes is not None else set(nodes)
        intervals = [[], [], [], []]
        neighbors = [[] for _ in intervals]
        # Edge 0 lies at local y=0, then x=1, y=1 and x=0.
        sides = ((1, 0), (0, 1), (1, 1), (0, 0))
        for other, (ids, poly, hinges, assign) in self.panels.items():
            if other == label:
                continue
            mapped = [local(p) for p in poly]
            if _positive_area(_in_square(mapped)):
                raise ValueError(f"Overlapping area object {other}")
            for j, (a, b) in enumerate(pairs(mapped)):
                for edge, (axis, level) in enumerate(sides):
                    if edge not in edges or a[axis] != level or b[axis] != level:
                        continue
                    low, high = sorted((a[1 - axis], b[1 - axis]))
                    if min(1, high) <= max(0, low) or edge in released or j in hinges:
                        continue
                    if other in self.unresolved_releases:
                        raise ValueError(f"Unresolved area edge release at neighbor {other}")
                    if low < 0 or high > 1:
                        raise ValueError(f"Shared panel corner and continuity at {other} need qualification")
                    for idx, p in ((j, a), ((j + 1) % len(ids), b)):
                        if p in ((0, 0), (1, 0), (1, 1), (0, 1)) and ids[idx] not in allowed_nodes:
                            raise ValueError(f"Coincident unjoined corner at {other}")
                    if not self._centred_slab(assign) or _value(assign, "SECTION") != shell["Name"]:
                        raise ValueError(f"Continuity at the interface with {other} needs qualification")
                    first, last = ids[j], ids[(j + 1) % len(ids)]
                    if a[1 - axis] > b[1 - axis]:
                        first, last = last, first
                    intervals[edge].append((low, high, first, last))
                    neighbors[edge].append(other)
        for other, poly in self.unresolved_polys.items():
            mapped = [local(p) for p in poly]
            for j, (a, b) in enumerate(pairs(mapped)):
                for edge, (axis, level) in enumerate(sides):
                    if edge not in edges or a[axis] != level or b[axis] != level:
                        continue
                    low, high = sorted((a[1 - axis], b[1 - axis]))
                    if min(1, high) <= max(0, low) or edge in released:
                        continue
                    raise ValueError(f"Sloped or vertically offset neighbor {other} needs qualification")
        return [_coverage(parts) for parts in intervals], neighbors

    def _edge_beams(self, start, end, mesh_at_beams):
        """Follow the beam faces along one side, including collinear subdivisions."""
        origin = self.xy[start]
        axis = _delta(self.xy[end], origin)
        length2 = _dot(axis, axis)
        intervals = []
        for beam in self.beams:
            offsets = [_delta(point, origin) for point in beam.points]
            if any(axis[0] * y != axis[1] * x for x, y in offsets):
                continue
            (a, i), (b, j) = sorted((_dot(p, axis) / length2, n) for p, n in zip(offsets, beam.nodes))
            low, high = max(a, 0), min(b, 1)
            if high <= low:
                continue
            if beam.width is None or beam.width <= 0:
                raise ValueError(f"Centred rectangular beam width required on edge {start}–{end}")
            if (a == 0 and i != start) or (b == 1 and j != end):
                raise ValueError(f"Coincident unjoined beam endpoint on edge {start}–{end}")
            if (a < 0 or b > 1) and not (mesh_at_beams and beam.meshes_intersections):
                raise ValueError(f"Beam-to-panel intersection assignment required on edge {start}–{end}")
            intervals.append((low, high, i, j, beam))
        position, last_node = 0, None
        widths, ids = set(), []
        for low, high, i, j, beam in sorted(intervals, key=lambda part: part[0]):
            if low != position or (last_node is not None and i != last_node):
                raise ValueError(f"Incomplete or overlapping beam support on edge {start}–{end}")
            position, last_node = high, j
            widths.add(beam.width)
            ids.append(beam.uid)
        if position != 1 or len(widths) != 1:
            raise ValueError(f"Full beam support with uniform face width required on edge {start}–{end}")
        return widths.pop(), ids

    @staticmethod
    def _centred_slab(assignment):
        return ("CARDINALPOINT" in assignment and _value(assignment, "CARDINALPOINT") == "TOP"
                and not any("OFFSET" in t and t != "TRANSFORMSTIFFNESSFOROFFSETS" for t in assignment))


def slab_thickness(source, archive_order):
    """Freeze the native panel roster before evaluating any geometry or formula."""
    native = (source.get("column_axial", {}).get("r10_source") or {}).get("table_reads", {})
    geometry = (source.get("geometry_capture") or {}).get("tables", {})
    area_tables = (source.get("vs06_b1_geometry_source") or {}).get("table_reads", {})
    result = {"expected": None, "rows": [], "evaluated": 0, "counts": {}}
    errors = (KeyError, IndexError, ValueError, TypeError, InvalidOperation)
    try:
        areas = _index(_records(area_tables, "Area Assignments - Section Properties",
                                "UniqueName Label Story PropType SectProp"), "UniqueName")
    except errors as exc:
        result["missing_input"] = str(exc)
        return result
    try:
        props = _index(_records(native, SLAB_PROPERTIES, "Name ModelType PropType Thickness", ("Thickness", )), "Name")
    except errors:
        props = {}
    storeys = defaultdict(list)
    for obj in areas.values():
        storeys[obj["Story"]].append(obj)
        if obj["PropType"] != "Slab" or props.get(obj["SectProp"], {}).get("PropType") == "Mat":
            continue
        result["rows"].append(dict(story=obj["Story"], label=obj["Label"], uid=obj["UniqueName"],
                                   section=obj["SectProp"], status="Missing input"))
    if all(a["SectProp"] in props for a in areas.values() if a["PropType"] == "Slab"):
        result["expected"] = len(result["rows"])
    result["rows"].sort(key=lambda r: (r["story"], r["label"], r["uid"]))
    try:
        archive = source["analysis_archive"]
        raw = _archive_bytes(archive["model_export_base64"], 2_000_000)
        digest = sha256(raw).hexdigest()
        bound = ("observed_edb_sha256", "source_data_sha256")
        if (digest != archive_order.get("model_export_sha256") or any(
                not isinstance(archive.get(key), str) or len(archive[key]) != 64
                or any(c not in "0123456789abcdef" for c in archive[key])
                or archive[key] != archive_order.get(key) for key in bound)):
            raise ValueError("Geometry requires the reconciled model export")
        result["model_export_sha256"] = digest
        deck = _sections(raw)
        points = _unique(deck["POINT COORDINATES"], lambda r:r[1])
        lines = _unique(deck["LINE CONNECTIVITIES"], lambda r:r[1])
        shapes = _unique(deck["AREA CONNECTIVITIES"], lambda r:r[1])
        sections = _index(_records(geometry, "RECTANGULAR_SECTIONS", "Name DesignType t2", ("t2", )), "Name")
        if geometry["FRAME_ASSIGNMENTS"]["field_metadata"]["units_by_field"].get("AxisAngle") != "deg":
            raise ValueError("Beam local-axis angles require degrees")
        native_frames = _index(_records(geometry, "FRAME_ASSIGNMENTS",
                                        "UniqueName Label Story Type AnalysisSect"), "UniqueName")
        frames = _unique(native_frames.values(), lambda r: (r["Story"], r["Label"]))
        export_shells = _unique((v for v in deck["SLAB PROPERTIES"] if "SLABTHICKNESS" in v), lambda r:r[1])
        floors = {}
        for story in {row["story"] for row in result["rows"]}:
            try:
                by_label = _unique(storeys[story], lambda obj: obj["Label"])
                floors[story] = _Floor(story, deck, by_label, frames, points, lines, shapes, sections)
            except errors as exc:
                floors[story] = str(exc)
        for row in result["rows"]:
            try:
                if row["section"] not in props:
                    raise ValueError(f"Slab Property Definitions needs section {row['section']}")
                shell = props[row["section"]]
                if shell["PropType"] != "Slab":
                    row.update(status="Outside scope", reason=f"Slab property type {shell['PropType']}")
                    continue
                thickness = _number(shell["Thickness"])
                if thickness <= 0 or thickness != _number(_value(export_shells[shell["Name"]], "SLABTHICKNESS")):
                    raise ValueError("Positive slab thickness must match the export")
                row["assigned_mm"] = float(1000 * thickness)
                floor = floors[row["story"]]
                if isinstance(floor, str):
                    raise ValueError(floor)
                floor.evaluate(row["label"], shell, row)
            except errors as exc:
                row["reason"] = str(exc)
    except errors as exc:
        result["missing_input"] = str(exc)
        for row in result["rows"]:
            row["reason"] = str(exc)
    result["counts"] = dict(Counter(r["status"] for r in result["rows"]))
    cat_counts = Counter(_classify_slab_thickness_reason(r) for r in result["rows"])
    result["reason_category_counts"] = dict(
        sorted(((k, v) for k, v in cat_counts.items() if v > 0), key=lambda kv: (-kv[1], kv[0]))
    )
    result["evaluated"] = sum(result["counts"].get(k, 0) for k in ("Meets minimum", "Below minimum"))
    return result
