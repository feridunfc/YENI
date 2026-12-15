"""TBDY Table 3.6 A2-I for one reviewed, straight-sided orthogonal ETABS floor plan."""
from collections import defaultdict
from decimal import Decimal, localcontext
from fractions import Fraction
from hashlib import sha256
from itertools import pairwise
from pathlib import PureWindowsPath
from shlex import split

from ..etabs_geometry import FLOOR_CONNECTIVITY
from .analysis_archive import _archive_bytes
from .column_clear_length import _floor_at_joint, _group, _index, _records


def _edges(ring):
    return zip(ring, ring[1:] + ring[:1])


def _check_ring(ring):
    if len(ring) < 4 or len(set(ring)) != len(ring):
        raise ValueError("A simple closed polygon needs distinct corners")
    edges = list(_edges(ring))
    for i, (a, b) in enumerate(edges):
        if (a[0] == b[0]) == (a[1] == b[1]):
            raise ValueError("Only straight orthogonal plan edges are supported")
        for j in range(i + 2, len(edges)):
            if i == 0 and j == len(edges) - 1:
                continue
            c, d = edges[j]
            if all(max(min(a[k], b[k]), min(c[k], d[k])) <= min(max(a[k], b[k]), max(c[k], d[k]))
                   for k in (0, 1)):
                raise ValueError("A plan polygon crosses or touches itself")


def area_ratio(gross, openings):
    if not 0 <= openings <= gross or gross <= 0:
        raise ValueError("Gross and opening areas are inconsistent")
    return openings / gross, 3 * openings > gross


def measure_floor(outline, openings, slabs, native_openings):
    """Integrate occupied horizontal strips. Overlap contributes once per category."""
    families = ([outline], openings, slabs, native_openings)
    rings = [ring for family in families for ring in family]
    for ring in rings:
        _check_ring(ring)
    levels = sorted({y for ring in rings for _, y in ring})
    gross = void = 0
    for low, high in pairwise(levels):
        cuts = defaultdict(lambda: [0, 0, 0, 0])
        for family, polygons in enumerate(families):
            for ring in polygons:
                xs = sorted(a[0] for a, b in _edges(ring)
                            if min(a[1], b[1]) <= low < max(a[1], b[1]))
                for left, right in zip(xs[::2], xs[1::2], strict=True):
                    cuts[left][family] += 1
                    cuts[right][family] -= 1
        counts = [0, 0, 0, 0]
        for x, end in pairwise(sorted(cuts)):
            counts = [n + change for n, change in zip(counts, cuts[x])]
            inside, hole, panel, cut = map(bool, counts)
            if (hole and not inside) or (cut and not hole) or (inside and not hole) != (panel and not cut):
                raise ValueError("Reviewed outline and opening inventory disagree with ETABS near "
                                 f"({float(x):g}, {float(low):g}) m")
            strip = (end - x) * (high - low)
            if inside:
                gross += strip
            if hole:
                void += strip
    ratio, observed = area_ratio(gross, void)
    return gross, void, ratio, observed


def _declared_openings(deck, story, assigned, points):
    """Read explicit native cutouts, which are independent of gaps between slab objects."""
    geometry = {}
    labels = set()
    for line in deck.splitlines():
        tag = line.split(None, 1)[:1]
        if tag not in (["AREA"], ["AREAASSIGN"]):
            continue
        r = split(line)
        if r[0] == "AREA" and r[1] in assigned:
            if r[1] in geometry:
                raise ValueError("Duplicate opening definition")
            n = int(r[3])
            if r[2] != "AREA" or n < 3 or len(r) != 4 + 2*n or any(v != "0" for v in r[4+n:]):
                raise ValueError("Opening needs an ordered flat polygon on the selected storey")
            geometry[r[1]] = [points[k] for k in r[4:4+n]]
        if r[0] == "AREAASSIGN" and r[2] == story and "OPENING" in r and r[r.index("OPENING") + 1] == "Yes":
            if r[1] in labels:
                raise ValueError("Duplicate opening assignment")
            labels.add(r[1])
    if labels != assigned or set(geometry) != assigned:
        raise ValueError("Native opening roster differs from the model export")
    return list(geometry.values())


def _project_plan(source, scope, plan, result):
    if plan.get("schema") != "tbdy.next.floor-opening-plan.v1":
        raise ValueError("Complete reviewed floor outline and opening inventory required")
    raw = _archive_bytes(source["analysis_archive"]["model_export_base64"], 2_000_000)
    digest = sha256(raw).hexdigest()
    if digest != plan["model_export_sha256"]:
        raise ValueError("Floor plan and archived ETABS model revisions differ")
    result["model_export_sha256"] = digest
    if plan.get("inventory_complete") is not True:
        raise ValueError(plan.get("missing_input") or "Complete floor opening inventory required")
    story = plan["story"]
    levels = [r for r in scope["stories"] if r["story"] == story and r["applicability"] == "IN_SCOPE"]
    if len(levels) != 1 or scope.get("source_inventory_complete") is not True:
        raise ValueError("Selected storey must be in the physical storey roster")
    elevation = Fraction(levels[0]["upper_elevation_m"])
    geom = source["vs06_b1_geometry_source"]["table_reads"]
    native = source["column_axial"]["r10_source"]["table_reads"]
    points = _index(_records(geom, "Point Object Connectivity", "UniqueName PointBay Story X Y Z", ("X","Y","Z")), "UniqueName")
    assignments = _index(_records(geom, "Area Assignments - Section Properties",
                                  "UniqueName Label Story PropType SectProp"), "UniqueName")
    at_story = {uid: r for uid, r in assignments.items() if r["Story"] == story}
    if any(r["PropType"] not in ("Slab", "Wall", "Opening") for r in at_story.values()):
        raise ValueError("The selected floor contains an unclassified area object")
    expected = {uid for uid, r in at_story.items() if r["PropType"] == "Slab"}
    properties = _index(_records(native, "Slab Property Definitions", "Name PropType"), "Name")
    if any(properties[at_story[uid]["SectProp"]]["PropType"] != "Slab" for uid in expected):
        raise ValueError("Selected floor includes a foundation or an unsupported floor property")
    floors = _group(_records(native, FLOOR_CONNECTIVITY, "UniqueName Story FloorBay Area UniquePt1 UniquePt2 UniquePt3"), "UniqueName")
    found = {uid for uid, rows in floors.items() if any(r["Story"] == story for r in rows)}
    if not expected or found != expected or native[FLOOR_CONNECTIVITY]["field_metadata"]["units_by_field"].get("Area") != "m2":
        raise ValueError("Floor connectivity, section roster and area units must agree")

    def point(uid):
        p = points[uid]
        if Fraction(p["Z"]) != elevation:
            raise ValueError("Plan corner lies off the selected elevation")
        return Fraction(p["X"]), Fraction(p["Y"])

    slabs = []
    for uid in sorted(found):
        rows = floors[uid]
        first, = [r for r in rows if r["Story"] == story]
        if first["FloorBay"] != at_story[uid]["Label"]:
            raise ValueError("Slab label differs from the selected floor assignment")
        start = points[first["UniquePt1"]]
        ids = _floor_at_joint(rows, tuple(float(start[k]) for k in "XYZ"), points)
        ring = [point(i) for i in ids]
        area = sum(a[0]*b[1] - b[0]*a[1] for a, b in _edges(ring)) / 2
        # ETABS displays the native object area to 0.01 m².
        if abs(area - Fraction(first["Area"])) > Fraction("0.0050001"):
            raise ValueError("Slab polygon differs from its native area: " + uid)
        slabs.append(ring)
    declared = [r["Label"] for r in at_story.values() if r["PropType"] == "Opening"]
    bay_points = _index([r for r in points.values() if r["Story"] == story and Fraction(r["Z"]) == elevation], "PointBay")
    native_voids = _declared_openings(raw.decode("latin1"), story, set(declared),
                                      {label: point(r["UniqueName"]) for label, r in bay_points.items()})
    openings = plan["openings"]
    if not isinstance(openings, list) or len(set(declared)) != len(declared):
        raise ValueError("Unique opening identities required")
    _index(openings, "id")

    def corners(ids):
        if not isinstance(ids, list) or not all(isinstance(uid, str) for uid in ids):
            raise ValueError("Reviewed polygons require lists of native point IDs")
        if any(points[uid]["Story"] != story for uid in ids):
            raise ValueError("Reviewed polygon references a point on another storey")
        return [point(uid) for uid in ids]

    outer = corners(plan["outline"])
    holes = [corners(row["points"]) for row in openings]
    gross, void, ratio, observed = measure_floor(outer, holes, slabs, native_voids)
    with localcontext() as context:
        context.prec = max(28, *(len(str(v.numerator)) + len(str(v.denominator)) for v in (gross, void)))
        gross_text, void_text, ratio_text = [format(Decimal(v.numerator) / Decimal(v.denominator), "f")
                                            for v in (gross, void, ratio)]
    result.update(status="A2-I observed" if observed else "A2-I not observed", slab_count=len(slabs),
                  opening_ids=[o["id"] for o in openings], gross_m2=gross_text, opening_m2=void_text,
                  ratio=ratio_text, exceeds_one_third=observed)
    return list(zip(plan["outline"], outer, strict=True))


def reviewed_floor_plan(source, physical_scope, plan):
    """Return the A2-I record and the validated exterior with native point IDs."""
    plan = plan or {}
    model = PureWindowsPath((source.get("capture_metadata") or {}).get("model_filename") or "").name
    if not isinstance(plan.get("stories"), list):
        result = dict(story=plan.get("story"), model=model, status="HOLD", gross_m2=None,
                      opening_m2=None, ratio=None, exceeds_one_third=None)
        try:
            outline = _project_plan(source, physical_scope or {}, plan, result)
        except (KeyError, ValueError, IndexError, TypeError, ZeroDivisionError) as exc:
            result["reason"] = str(exc) or "Incomplete ETABS plan geometry"
            outline = None
        return result, outline
    return _reviewed_multi_storey_floor_plan(source, physical_scope, plan, model)


def _reviewed_multi_storey_floor_plan(source, physical_scope, plan, model):
    result = dict(story=None, model=model, status="HOLD", gross_m2=None, opening_m2=None,
                  ratio=None, exceeds_one_third=None, stories=[], expected_stories=0,
                  evaluated_stories=0)
    outlines = {}
    try:
        if plan.get("schema") != "tbdy.next.floor-opening-plan.v1":
            raise ValueError("Complete reviewed floor outline and opening inventory required")
        raw = _archive_bytes(source["analysis_archive"]["model_export_base64"], 2_000_000)
        digest = sha256(raw).hexdigest()
        if digest != plan["model_export_sha256"]:
            raise ValueError("Floor plan and archived ETABS model revisions differ")
        result["model_export_sha256"] = digest
        scope = physical_scope or {}
        if scope.get("source_inventory_complete") is not True:
            raise ValueError("Physical storey roster must be complete")
        in_scope = sorted((r for r in scope["stories"] if r["applicability"] == "IN_SCOPE"),
                          key=lambda r: Fraction(r["upper_elevation_m"]))
        scope_names = [r["story"] for r in in_scope]
        scope_set = set(scope_names)
        items = plan["stories"]
        item_names = []
        for item in items:
            name = item.get("story") if isinstance(item, dict) else None
            if not isinstance(name, str):
                raise ValueError("Each reviewed storey plan requires a story name")
            item_names.append(name)
        if len(set(item_names)) != len(item_names):
            raise ValueError("Duplicate reviewed storey names")
        extras = sorted(n for n in item_names if n not in scope_set)
        if extras:
            raise ValueError("Reviewed floor plan contains storeys outside the physical roster: "
                             + ", ".join(extras))
        item_map = {item["story"]: item for item in items}
        story_results = []
        for st_name in scope_names:
            entry_result = dict(story=st_name, model=model, model_export_sha256=digest,
                                status="HOLD", gross_m2=None, opening_m2=None, ratio=None,
                                exceeds_one_third=None)
            item = item_map.get(st_name)
            if item is None:
                entry_result["reason"] = f"No reviewed floor outline supplied for storey {st_name}"
                outlines[st_name] = None
                story_results.append(entry_result)
                continue
            sub_plan = {**plan, **item, "schema": plan["schema"],
                        "model_export_sha256": plan["model_export_sha256"]}
            if "inventory_complete" not in item and "inventory_complete" in plan:
                sub_plan["inventory_complete"] = plan["inventory_complete"]
            try:
                outlines[st_name] = _project_plan(source, scope, sub_plan, entry_result)
            except (KeyError, ValueError, IndexError, TypeError, ZeroDivisionError) as exc:
                entry_result["reason"] = str(exc) or "Incomplete ETABS plan geometry"
                outlines[st_name] = None
            story_results.append(entry_result)
        result["stories"] = story_results
        result["expected_stories"] = len(in_scope)
        evaluated = [r for r in story_results if r.get("exceeds_one_third") is not None]
        result["evaluated_stories"] = len(evaluated)
        any_observed = any(r.get("exceeds_one_third") is True for r in story_results)
        if any_observed:
            result["status"] = "A2-I observed"
        elif result["evaluated_stories"] == result["expected_stories"] > 0:
            result["status"] = "A2-I not observed"
        else:
            result["status"] = "HOLD"
        if result["evaluated_stories"] < result["expected_stories"]:
            unresolved = [r["story"] for r in story_results if r.get("exceeds_one_third") is None]
            result["reason"] = ("Unresolved storeys: " + ", ".join(unresolved)) if unresolved \
                else "Not all physical storeys were evaluated"
        if evaluated:
            def _ratio(entry):
                try:
                    return Fraction(entry["ratio"])
                except (KeyError, TypeError, ValueError):
                    return Fraction(-1)
            governing = max(evaluated, key=_ratio)
            result["story"] = ", ".join(r["story"] for r in story_results)
            result["gross_m2"] = governing.get("gross_m2")
            result["opening_m2"] = governing.get("opening_m2")
            result["ratio"] = governing.get("ratio")
            result["slab_count"] = governing.get("slab_count")
            result["opening_ids"] = governing.get("opening_ids")
            if any_observed:
                result["exceeds_one_third"] = True
            elif result["evaluated_stories"] == result["expected_stories"] > 0:
                result["exceeds_one_third"] = False
            else:
                result["exceeds_one_third"] = None
    except (KeyError, ValueError, IndexError, TypeError, ZeroDivisionError) as exc:
        result["status"] = "HOLD"
        result["reason"] = str(exc) or "Incomplete ETABS plan geometry"
        result["stories"] = result.get("stories") or []
        result["expected_stories"] = result.get("expected_stories", 0)
        result["evaluated_stories"] = result.get("evaluated_stories", 0)
    return result, outlines


def floor_opening_area(source, physical_scope, plan):
    return reviewed_floor_plan(source, physical_scope, plan)[0]
