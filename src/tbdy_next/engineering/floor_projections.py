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
