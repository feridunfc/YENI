"""Bind one physical span station to the existing G6 rectangular flexure calculation."""
from collections import Counter
from math import isclose, pi

from .beam_independent_design import _assigned_beam_rows, _assigned_case_steps, _expected_beam_cuts, _req_flexural_steel_mm2
from .beam_r10_live import _design_factors
from .column_r10_live import _materials_fck
from .design_scenario import _digest
from .frame_geometry import build_frame_catalog


def _face_result(vector, beam, case_semantics, fcd, fyd):
    moment = vector[12]
    face = "bottom" if moment > 0 else "top"
    cage = beam["engineer_midspan"]
    depth = beam["height_mm"] - cage[f"effective_{face}_centroid_mm"]
    bars = [bar for bar in cage["bars"] if (bar["x2_mm"] < 0 if face == "bottom" else bar["x2_mm"] > 0)]
    counts = Counter(bar["diameter_mm"] for bar in bars)
    provided = sum(count * pi * diameter**2 / 4 for diameter, count in counts.items())
    if (depth <= 0 or not bars or not isclose(provided, cage[f"area_{face}_mm2"], abs_tol=1e-6)):
        return None
    centroid = sum(bar["x2_mm"] * pi * bar["diameter_mm"]**2 / 4 for bar in bars) / provided
    if not isclose(depth, beam["height_mm"] / 2 + abs(centroid), abs_tol=1e-5):
        return None
    required = _req_flexural_steel_mm2(abs(moment), beam["width_mm"], depth, fcd, fyd)
    # The G6 owner uses a large demand to flag exhaustion of the rectangular block.
    finite_area = required < 1e9
    decision = ("SECTION_LIMIT_EXCEEDED" if not finite_area else
                "PROVIDED_MEETS_FLEXURAL_DEMAND" if provided >= required else "INSUFFICIENT_FLEXURAL_STEEL")
    return {"case": vector[4], "step": vector[5] or "Single Value", "step_number": vector[6],
            "case_semantics": case_semantics[vector[4]], "element": vector[2],
            "obj_sta_m": vector[1], "elm_sta_m": vector[3], "md_knm": moment, "tension_face": face.upper(),
            "d_mm": depth, "required_mm2": required if finite_area else None, "provided_mm2": provided,
            "bars": [{"count": count, "diameter_mm": dia} for dia, count in sorted(counts.items())],
            "cage_target_mm2": cage.get(f"effective_target_{face}_mm2"), "decision": decision}


def project_span_flexure(source, stages):
    building = stages.get("building_design") or {}
    independent = building.get("beam_independent_design") or {}
    ordinary = {r["member_id"] for r in (building.get("coupling_beams") or {}).get("beams", ())
                if r.get("status") == "NOT_APPLICABLE"}
    beams = (stages.get("beam_r10") or {}).get("beams", ())
    beam = min((b for b in beams if b.get("member_id") in ordinary and (b.get("clear_span_mm") or 0) > 0),
               key=lambda b: (-b["clear_span_mm"], b["member_id"]), default=None)
    if not beam or not beam.get("horizontal_local2_up") or not (beam.get("engineer_midspan") or {}).get("bars"):
        return None
    uid = beam["member_id"]
    bound = next((r for r in independent.get("beams", ()) if r["member_id"] == uid), {})
    if not (bound.get("demand_coverage") or {}).get("complete"):
        return None
    connectivity = (source.get("geometry_capture") or {}).get("tables", {}).get("BEAM_CONNECTIVITY") or {}
    physical = {r["UniqueName"]: r for r in connectivity.get("rows", ()) if r["UniqueName"] == uid}
    if not physical:
        return None
    grid = _expected_beam_cuts(source, physical).get(uid, {})
    semantics, steps = _assigned_case_steps(source, stages)
    axial = source.get("column_axial") or {}
    forces = (axial.get("r10_source") or {}).get("beam_force_source") or {}
    vectors, coverage = _assigned_beam_rows(uid, forces, grid, steps)
    if not coverage["complete"] or coverage["expected"] != bound["demand_coverage"]["consumed"]:
        return None
    lo = beam["end_offsets_mm"]["I"] / 1000
    hi = lo + beam["clear_span_mm"] / 1000
    midpoint = (lo + hi) / 2
    station = min((x for x, _, _ in grid if lo + 1e-4 < x < hi - 1e-4),
                  key=lambda x: (abs(x - midpoint), x), default=None)
    if station is None:
        return None
    selected = [v for v in vectors if abs(v[1] - station) <= 5.01e-6]
    sides = sum(n for (x, _, _), n in grid.items() if x == station)
    expected = sides * sum(map(len, steps.values()))
    if len(selected) != expected:
        return None
    frames, _, _ = build_frame_catalog(source)
    frame = frames.get(uid) or {}
    concrete = frame.get("material_name")
    fck = _materials_fck(stages.get("extra")).get(concrete)
    gc, gs = _design_factors(axial.get("design_preferences"))
    if frame.get("section_name") != beam["section_name"] or not all((fck, gc, gs, beam.get("fyk_mpa"))):
        return None
    fcd, fyd = fck / gc, beam["fyk_mpa"] / gs
    # At a fixed face and depth the required area increases with the absolute moment.
    extreme = [min(selected, key=lambda v: v[12]), max(selected, key=lambda v: v[12])]
    faces = [_face_result(v, beam, semantics, fcd, fyd) for v in extreme if v[12] != 0]
    if not faces or any(face is None for face in faces):
        return None
    governing = max(faces, key=lambda face: (face["required_mm2"] is None,
                                             (face["required_mm2"] or 0) / face["provided_mm2"]))
    return {**governing, "member_id": uid, "label": beam["label"], "story": beam["story"],
            "section": beam["section_name"], "width_mm": beam["width_mm"], "height_mm": beam["height_mm"],
            "clear_span_mm": beam["clear_span_mm"], "midpoint_m": midpoint, "concrete": concrete,
            "fck_mpa": fck, "fyk_mpa": beam["fyk_mpa"], "fcd_mpa": fcd, "fyd_mpa": fyd,
            "assigned_cases": sorted(steps), "element_sides": sides, "expected": expected, "evaluated": len(selected),
            "cage_sha256": _digest(beam["engineer_midspan"]), "formal_compliance": "NOT_PROVEN"}
