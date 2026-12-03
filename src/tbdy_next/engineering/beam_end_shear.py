"""TBDY 7.4.5.1 capacity shear at the span side of each selected beam end."""
from math import isfinite

from ..column_engine.native_archive import BankError
from ..column_engine.source_bank import native_frame_force_rows
from .beam_independent_design import _assigned_case_steps, _expected_beam_cuts
from .column_spectral_shear import _model_controls


def _sways(beam, factor):
    capacities = [(beam["ends"][end].get("engineer_selection") or {}).get("capacity") or {}
                  for end in ("I", "J")]
    if not beam.get("end_offsets_applied") or not (beam.get("clear_span_mm") or 0) > 0:
        return []
    for cap in capacities:
        positive, negative = cap.get("positive_m3_knm"), cap.get("negative_m3_knm")
        if (cap.get("status") != "BEAM_CAPACITY_REFERENCE" or positive is None or negative is None
                or not (isfinite(positive) and isfinite(negative) and negative <= 0 <= positive)):
            return []
    ci, cj = capacities
    span_m = beam["clear_span_mm"] / 1000
    sways = []
    for i, j in (("positive", "negative"), ("negative", "positive")):
        mpi = factor * ci[i + "_m3_knm"]
        mpj = factor * cj[j + "_m3_knm"]
        # Native internal V2 = -dM3/dx, at both I and J in the same local axes.
        sways.append({"mp_i_knm": mpi, "mp_j_knm": mpj, "delta_v2_kn": (mpi - mpj) / span_m})
    return sways


def _face_rows(end, station, grid, native):
    # At an offset that coincides with a mesh node, only the span-side element acts on this cut.
    keys = [k for k, count in grid.items() if count == 1 and abs(k[0] - station) <= 5.01e-6]
    if len(keys) > 1:
        sign = 1 if end == "I" else -1
        keys = [k for k in keys if any(el == k[1] and sign * (x - station) > 2e-5 for x, el, _ in grid)]
    if len(keys) != 1:
        return None, []
    x, el, loc = keys[0]
    rows = [r for r in native if r[2] == el and abs(r[1] - x) <= 5.01e-6 and abs(r[3] - loc) <= 2e-5]
    cuts = {r[1:4] for r in rows}
    return (next(iter(cuts)), rows) if len(cuts) == 1 else (None, [])


def _ordinate(r):
    return {"case": r[4], "step": r[5] or "Single Value", "number": r[6], "v2_kn": r[8]}


def _complete_steps(rows, expected):
    keys = {(r[4], r[5] or "Single Value", r[6]) for r in rows}
    return len(rows) == len(keys) and keys == expected


def _end_check(cut, rows, steps, gravity, seismic, controls, sways, vr):
    expected = {(c, step, 0) for c, types in steps.items() for step in types}
    assigned = [r for r in rows if r[4] in steps]
    result = {"cut": cut, "expected": len(expected), "observed": len(assigned), "ve_kn": None,
              "vr_kn": vr, "status": "END_CUT_OR_ASSIGNED_ROWS_INCOMPLETE"}
    if not cut or not _complete_steps(assigned, expected):
        return result
    if not sways:
        return {**result, "status": "SIGNED_END_CAPACITIES_OR_CLEAR_LENGTH_UNAVAILABLE"}
    # Envelope the actual signed sum for each gravity row and both mechanisms.
    mechanisms = []
    for sway in sways:
        row = max((r for r in assigned if r[4] in gravity), key=lambda r: abs(r[8] + sway["delta_v2_kn"]))
        mechanisms.append({**sway, "gravity": _ordinate(row), "signed_ve_kn": row[8] + sway["delta_v2_kn"]})
    mechanism = max(mechanisms, key=lambda m: abs(m["signed_ve_kn"]))
    floor = _ordinate(max((r for r in assigned if r[4] in seismic), key=lambda r: abs(r[8])))
    control_rows = []
    for case, model in controls.items():
        name = model["combination"]
        observed = [r for r in rows if r[4] == name]
        if _complete_steps(observed, {(name, s, 0) for s in steps[case]}):
            witness = _ordinate(max(observed, key=lambda r: abs(r[8])))
            control_rows.append({**witness, "assigned_case": case, "factor": model["d_factor"]})
    qualified = len(control_rows) == len(seismic)
    control = max(control_rows, key=lambda r: abs(r["v2_kn"])) if qualified else None
    ve = abs(mechanism["signed_ve_kn"])
    branch = "END_MOMENT_MECHANISM"
    if control and abs(control["v2_kn"]) < ve:
        branch, ve = "SAME_CUT_D_CONTROL", abs(control["v2_kn"])
    if abs(floor["v2_kn"]) > ve:
        branch, ve = "RAW_SEISMIC_VD_FLOOR", abs(floor["v2_kn"])
    ratio = ve / vr if vr is not None and isfinite(vr) and vr > 0 else None
    return {**result, "mechanisms": mechanisms, "mechanism": mechanism, "raw_floor": floor,
            "control_definitions": len(controls), "controls_observed": len(control_rows),
            "control_required": len(seismic), "d_control": control, "branch": branch,
            "d_basis": ("MATCHED_MODEL_DEFINITIONS_AND_END_FORCES" if qualified else
                        "END_CONTROL_FORCES_INCOMPLETE" if len(controls) == len(seismic) else
                        "MODEL_D_DEFINITIONS_UNQUALIFIED"),
            "ve_kn": ve, "utilization": ratio,
            "status": ("CONFINEMENT_VR_UNAVAILABLE" if ratio is None else
                       "EXCEEDS_CONFINEMENT_VR" if ratio > 1 else "WITHIN_CONFINEMENT_VR")}


def bind_beam_end_shear(source, axial, beams, factor):
    """Bind selected cages to the independently identified end cuts in this source."""
    plan = axial.get("combination_plan") or {}
    groups = (plan.get("design_assignment") or {}).get("groups") or {}
    gravity, seismic = set(groups.get("gravity", ())), set(groups.get("ductile", ()))
    _, steps = _assigned_case_steps(source, {"column_axial": axial})
    basis = (source.get("analysis_basis") or {}).get("design_groups") or {}
    if (plan.get("source") != "ASSIGNED_DESIGN" or plan.get("blockers") or not gravity or not seismic
            or gravity & seismic or gravity != set(basis.get("gravity", ()))
            or seismic != set(basis.get("ductile", ())) or not all(steps.values())):
        return
    try:
        controls = _model_controls(source, seismic)
    except (KeyError, TypeError, ValueError, ArithmeticError):
        controls = {}
    table = (source.get("geometry_capture") or {}).get("tables", {}).get("BEAM_CONNECTIVITY") or {}
    members = {r["UniqueName"]: r for r in table.get("rows", ())
               if all(r.get(key) for key in ("UniqueName", "Story", "UniquePtI", "UniquePtJ"))}
    grids = _expected_beam_cuts(source, members) if members and len(members) == table.get("row_count") else {}
    force = ((source.get("column_axial") or {}).get("r10_source") or {}).get("beam_force_source") or {}
    for beam in beams:
        uid = beam["member_id"]
        ends = beam["ends"]
        if not ends or "engineer_stirrups" not in beam:
            continue
        grid = grids.get(uid, {})
        native = []
        if (grid and force.get("api") == "Results.FrameForce" and force.get("units_code") == 6
                and uid not in (force.get("errors") or {})):
            try:
                native = list(native_frame_force_rows((force.get("rowsets") or {}).get(uid) or {}, uid))
            except (BankError, TypeError, ValueError):
                native = []
        sways = _sways(beam, factor)
        vr = (beam["engineer_stirrups"].get("confinement") or {}).get("vr_conservative_kn")
        for end, section in ends.items():
            cut, rows = _face_rows(end, section["target_station_m"], grid, native)
            section["capacity_shear"] = _end_check(cut, rows, steps, gravity, seismic, controls, sways, vr)
