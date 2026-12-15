"""TBDY Table 3.6 A3 on the reviewed exterior, in the ETABS global X and Y axes."""
from decimal import Decimal, localcontext
from fractions import Fraction


def _text(value):
    with localcontext() as context:
        context.prec = max(32, len(str(value.numerator)) + len(str(value.denominator)))
        return format(Decimal(value.numerator) / Decimal(value.denominator), "f")


def _turn(previous, current, following):
    x, y = current
    return (x - previous[0]) * (following[1] - y) - (y - previous[1]) * (following[0] - x)


def floor_projections(outline, floor):
    """Measure both legs of each exterior re-entrant corner per Figure 3.3."""
    if not isinstance(outline, dict):
        return _single_floor_projections(outline, floor)
    return _multi_storey_floor_projections(outline, floor)


def _multi_storey_floor_projections(outline, floor):
    result = {"story": floor.get("story"), "model": floor.get("model"),
              "model_export_sha256": floor.get("model_export_sha256"), "status": "HOLD",
              "candidate_count": None, "measured_count": 0, "governing_corners": [], "rows": [],
              "stories": [], "expected_stories": 0, "evaluated_stories": 0}
    per_story = []
    for st_floor in floor.get("stories") or ():
        st_floor = st_floor or {}
        per_story.append(_single_floor_projections(outline.get(st_floor.get("story")), st_floor))
    result["stories"] = per_story
    result["expected_stories"] = len(per_story)
    evaluated = [st for st in per_story
                 if st.get("status") in ("A3 observed", "A3 not observed")]
    result["evaluated_stories"] = len(evaluated)

    flat_rows = []
    for st in per_story:
        for row in st.get("rows") or ():
            flat_rows.append({**row, "story": st.get("story"),
                              "lx_m": st.get("lx_m"), "ly_m": st.get("ly_m")})
    result["rows"] = flat_rows

    counts = [st.get("candidate_count") for st in per_story]
    if per_story and all(c is not None for c in counts):
        result["candidate_count"] = sum(counts)
    elif any(c is not None for c in counts):
        result["candidate_count"] = sum(c for c in counts if c is not None)
    else:
        result["candidate_count"] = None
    result["measured_count"] = sum(st.get("measured_count") or 0 for st in per_story)

    scored = []
    for st in per_story:
        for row in st.get("rows") or ():
            try:
                rx = Fraction(row["ratio_x"])
                ry = Fraction(row["ratio_y"])
            except (KeyError, TypeError, ValueError):
                continue
            scored.append((min(rx, ry), st.get("story"), row.get("corner")))
    if scored:
        peak = max(score for score, _, _ in scored)
        result["governing_corners"] = sorted(
            f"{name}:{cid}" for score, name, cid in scored if score == peak)

    if any(st.get("status") == "A3 observed" for st in per_story):
        result["status"] = "A3 observed"
    elif result["evaluated_stories"] == result["expected_stories"] > 0:
        result["status"] = "A3 not observed"
    else:
        result["status"] = "HOLD"

    hold_reasons = []
    for st in per_story:
        if st.get("status") == "HOLD":
            reason = st.get("reason") or "A reviewed ETABS floor outline is required."
            hold_reasons.append(f"{st.get('story')}: {reason}")
    if hold_reasons:
        result["reason"] = "; ".join(hold_reasons)
    elif result["status"] == "HOLD":
        result["reason"] = floor.get("reason") or \
            "No reviewed storey outlines were supplied for projection measurement."
    return result


def _single_floor_projections(outline, floor):
    """Measure both legs of each exterior re-entrant corner per Figure 3.3."""
    result = {"story": floor.get("story"), "model": floor.get("model"),
              "model_export_sha256": floor.get("model_export_sha256"), "status": "HOLD",
              "candidate_count": None, "measured_count": 0, "governing_corners": [], "rows": []}
    if outline is None:
        result["reason"] = floor.get("reason") or "A reviewed ETABS floor outline is required."
        return result

    # Collinear native joints along a side do not terminate its dimension line.
    nodes = {uid: xy for uid, xy in outline}
    corners = [uid for i, (uid, xy) in enumerate(outline)
               if _turn(outline[i - 1][1], xy, outline[(i + 1) % len(outline)][1])]
    xs, ys = zip(*nodes.values())
    bounds = [(min(xs), max(xs)), (min(ys), max(ys))]
    lx, ly = (high - low for low, high in bounds)
    area2 = sum(nodes[a][0] * nodes[b][1] - nodes[b][0] * nodes[a][1]
                for a, b in zip(corners, corners[1:] + corners[:1]))
    reflex = {uid for i, uid in enumerate(corners)
              if _turn(nodes[corners[i - 1]], nodes[uid], nodes[corners[(i + 1) % len(corners)]]) * area2 < 0}
    result.update(candidate_count=len(reflex), lx_m=_text(lx), ly_m=_text(ly),
                  bounds_m=[[_text(low), _text(high)] for low, high in bounds])

    scores = {}
    for i, uid in enumerate(corners):
        if uid not in reflex:
            continue
        a, b = corners[i - 1], corners[(i + 1) % len(corners)]
        x, y = nodes[uid]
        x_end, y_end = (a, b) if nodes[a][1] == y else (b, a)
        row = {"corner": uid, "x_end": x_end, "y_end": y_end, "ax_m": None, "ay_m": None,
               "ratio_x": None, "ratio_y": None, "exceeds_both": None}
        result["rows"].append(row)
        # A return ending at another recess or an intermediate step needs a
        # reviewed pair of dimensions to identify the full extent of the same projection.
        if x_end in reflex or y_end in reflex or nodes[x_end][0] not in bounds[0] or nodes[y_end][1] not in bounds[1]:
            continue
        ax, ay = abs(nodes[x_end][0] - x), abs(nodes[y_end][1] - y)
        rx, ry = Fraction(ax, lx), Fraction(ay, ly)
        row.update(ax_m=_text(ax), ay_m=_text(ay), ratio_x=_text(rx), ratio_y=_text(ry),
                   exceeds_both=(5 * ax > lx and 5 * ay > ly))
        scores[uid] = min(rx, ry)

    result["rows"].sort(key=lambda row: nodes[row["corner"]])
    result["measured_count"] = len(scores)
    if scores:
        peak = max(scores.values())
        result["governing_corners"] = sorted(uid for uid, score in scores.items() if score == peak)
    if any(row["exceeds_both"] for row in result["rows"]):
        result["status"] = "A3 observed"
    elif len(scores) == len(reflex):
        result["status"] = "A3 not observed"
    if len(scores) < len(reflex):
        result["reason"] = "Nested setbacks require reviewed endpoints for both dimensions of each unresolved projection."
    return result
