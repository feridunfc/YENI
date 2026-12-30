"""Independent native Results.FrameForce beam axial-flexure, TS 500 §8.2 torsion, and 360-end topology."""
from __future__ import annotations

from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
import math
import re
from typing import Any, Mapping

from ..column_engine.source_bank import native_frame_force_rows
from .analysis_archive import _archive_bytes
from .column_r10_live import BEAM_DESIGN_SUMMARY, _materials_fck
from .column_pmm import _oriented_element_chain, _source_rows, bind_pmm_mesh_source
from .confinement_regions import beam_tie_zone
from .coupling_beam_design import _ts500_bond_lengths_mm, _wall_geometries
from .design_scenario import _digest
from .rebar_selection import normalize_beam_selection_policy, select_beam_station_rebar

SCHEMA = "tbdy.next.beam-independent-design.v1"


def assigned_design_groups(source, stages=None, plan=None):
    """Prefer adopted analysis-basis groups; otherwise use the sealed assigned design groups."""
    plan = plan or ((stages or {}).get("column_axial") or {}).get("combination_plan") or {}
    basis = (source.get("analysis_basis") or {}).get("design_groups") or {}
    if basis.get("gravity") or basis.get("ductile"):
        return basis
    return (plan.get("design_assignment") or {}).get("groups") or {}


def _assigned_case_steps(source, stages):
    plan = (stages.get("column_axial") or {}).get("combination_plan") or {}
    groups = assigned_design_groups(source, stages, plan)
    cases = set(groups.get("gravity", ())) | set(groups.get("ductile", ()))
    semantics = {case["name"]: case.get("force_semantics") for case in plan.get("combinations", ())}
    step_types = {"STATIC_SIGNED_VECTOR": ("Single Value",), "SCALAR_COMPONENT_ENVELOPE": ("Max", "Min")}
    return semantics, {case: step_types.get(semantics.get(case), ()) for case in sorted(cases)}


def _expected_beam_cuts(source, members):
    """Bind design-table station multiplicity to oriented analysis-element sides before reading forces."""
    r10 = source.get("column_axial", {}).get("r10_source") or {}
    design, _ = _source_rows(r10, BEAM_DESIGN_SUMMARY, {"UniqueName": "", "Station": "m", "DesignSect": ""}, version=2)
    joints, _ = _source_rows(r10, "Objects and Elements - Joints",
                             {"ElmName": "", "GlobalX": "m", "GlobalY": "m", "GlobalZ": "m"})
    xyz = {r["ElmName"]: tuple(float(r[k]) for k in ("GlobalX", "GlobalY", "GlobalZ")) for r in joints or ()}
    if not design or not xyz or len(xyz) != len(joints):
        return {}
    stations = defaultdict(Counter)
    for r in design:
        stations[r["UniqueName"]][float(r["Station"])] += 1
    meshes = bind_pmm_mesh_source(source, {uid: r["Story"] for uid, r in members.items()})["members"]
    grids = {}
    for uid, mesh in meshes.items():
        m = members[uid]
        chain = _oriented_element_chain(mesh["expected_analysis_element_ids"], mesh["analysis_element_end_joints"],
                                        m["UniquePtI"], m["UniquePtJ"])
        if not chain or not stations[uid] or not set(chain[1]) <= xyz.keys():
            continue
        elements, nodes = chain
        lengths = [math.dist(xyz[nodes[0]], xyz[n]) for n in nodes]
        if any(b <= a or abs(math.dist(xyz[i], xyz[j]) - (b-a)) > 2e-5
               for i, j, a, b in zip(nodes, nodes[1:], lengths, lengths[1:])):
            continue
        lo, hi = min(stations[uid]), max(stations[uid])
        if lo >= hi:
            continue
        grid = {}
        for sta, count in stations[uid].items():
            # Native design stations and global coordinates are displayed to 0.00001 m.
            sides = [(el, start) for el, start, end in zip(elements, lengths, lengths[1:])
                     if start-2e-5 <= sta <= end+2e-5 and min(end, hi)-max(start, lo) > 2e-5]
            # A physical face can fall a few ULP beyond an internal node (original beam 361).
            # The design table retains two node sides plus a separate face cut on the end element.
            if count == 3 and len(sides) == 1 and sta in (lo, hi):
                for el, start, end in zip(elements, lengths, lengths[1:]):
                    if (sta == hi and abs(start-hi) <= 2e-5) or (sta == lo and abs(end-lo) <= 2e-5):
                        sides.extend([(el, start), (el, start)])
            if len(sides) != count:
                break
            for el, start in sides:
                key = (sta, el, sta-start)
                grid[key] = grid.get(key, 0) + 1
        else:
            grids[uid] = grid
    return grids


def _assigned_beam_rows(uid, force, grid, steps):
    rs = force.get("rowsets", {}).get(uid) or {}
    labels = rs.get("LoadCase") or []
    expected = sum(grid.values()) * sum(map(len, steps.values()))
    coverage = {"imported": len(labels), "selected": sum(k in steps for k in labels), "consumed": 0,
                "expected": expected, "missing": expected, "expected_cut_count": sum(grid.values()),
                "complete": False, "issues": []}
    issues = coverage["issues"]
    if not grid or not steps or not all(steps.values()):
        issues.append("EXPECTED_CUT_OR_CASE_STEP_CONTRACT_UNAVAILABLE")
    if force.get("api") != "Results.FrameForce" or force.get("units_code") != 6 or uid in (force.get("errors") or {}):
        issues.append("FRAME_FORCE_SOURCE_OR_UNITS_UNVERIFIED")
        return [], coverage
    try:
        rows = [r for r in native_frame_force_rows(rs, uid) if r[4] in steps]
    except (TypeError, ValueError) as exc:
        issues.append(str(exc))
        return [], coverage
    per_case = defaultdict(set)
    for r in rows:
        per_case[r[4], r[5] or "Single Value", r[6]].add(r[1:4])
    matched = 0
    reference = None
    by_element = defaultdict(list)
    for key in grid:
        by_element[key[1]].append(key)
    for case, required in sorted(steps.items()):
        for step in required:
            observed = per_case.pop((case, step, 0), set())
            if reference is None:
                reference = observed
            elif observed != reference:
                issues.append(f"NATIVE_CUT_IDENTITY_MISMATCH:{case}:{step}")
            counts = Counter()
            for sta, el, local in observed:
                keys = [k for k in by_element[el] if abs(sta-k[0]) <= 5.01e-6 and abs(local-k[2]) <= 2e-5]
                if len(keys) == 1:
                    counts[keys[0]] += 1
            matched += sum((counts & Counter(grid)).values())
            if not observed or counts != grid or len(observed) != sum(counts.values()):
                issues.append(f"ASSIGNED_CASE_STEP_CUT_INCOMPLETE:{case}:{step}")
    if per_case:
        issues.append("UNEXPECTED_NATIVE_STEP")
    coverage.update(missing=expected-matched, complete=not issues)
    return rows, coverage


def _ts500_k1(fck_mpa: float) -> float:
    """TS 500 Table 7.1 rectangular stress-block factor k1 (0.85 <=C25, -0.006/MPa, floor 0.64)."""
    return max(0.64, min(0.85, 0.85 - 0.006 * max(0.0, float(fck_mpa) - 25.0)))


def _beam_fck_by_uid(
    source: Mapping[str, Any],
    stages: Mapping[str, Any] | None = None,
) -> dict[str, float]:
    """Resolve concrete characteristic strength fck (MPa) per beam from native section & material tables."""
    fck_map = _materials_fck((stages or {}).get("extra"))
    if not fck_map:
        fck_map = _materials_fck(source.get("extra"))
    if not fck_map:
        return {}
    geom_tables = (source.get("geometry_capture") or {}).get("tables") or {}
    rect_mat = {
        r["Name"]: r["Material"]
        for r in ((geom_tables.get("RECTANGULAR_SECTIONS") or {}).get("rows") or ())
        if isinstance(r, Mapping) and r.get("Name") and r.get("Material")
    }
    f_assign = {
        r["UniqueName"]: r["AnalysisSect"]
        for r in ((geom_tables.get("FRAME_ASSIGNMENTS") or {}).get("rows") or ())
        if isinstance(r, Mapping) and r.get("UniqueName") and r.get("AnalysisSect")
    }
    resolved: dict[str, float] = {}
    for uid, sect in f_assign.items():
        mat = rect_mat.get(sect)
        if mat in fck_map:
            val = float(fck_map[mat])
            if math.isfinite(val) and val > 0.0:
                resolved[uid] = val
    return resolved


def _resolve_beam_fck(
    uid: str,
    b: Mapping[str, Any],
    fck_by_uid: Mapping[str, float],
) -> float | None:
    """Resolve beam fck (MPa) from native tables or beam record; never invent 35 MPa."""
    candidates: list[Any] = [
        fck_by_uid.get(uid),
        b.get("fck_mpa"),
    ]
    ends = b.get("ends")
    if isinstance(ends, Mapping):
        for side in ("I", "J"):
            cap = ((ends.get(side) or {}).get("engineer_selection") or {}).get("capacity")
            if isinstance(cap, Mapping) and isinstance(cap.get("material"), Mapping):
                candidates.append(cap["material"].get("fck"))
    for raw in candidates:
        if isinstance(raw, bool) or raw is None:
            continue
        try:
            val = float(raw)
        except (TypeError, ValueError):
            continue
        if math.isfinite(val) and val > 0.0:
            return val
    return None


def _select_missing_beam_end_from_native_forces(
    *,
    b: Mapping[str, Any],
    side: str,
    rows: list[Any],
    fck_mpa: float,
    policy: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Conservatively select missing end rebar from complete native Results.FrameForce M3 rows."""
    bw = float(b["width_mm"])
    h = float(b["height_mm"])
    fyk = float(b["fyk_mpa"])
    fyd = fyk / 1.15
    fcd = fck_mpa / 1.5
    fctd = 0.35 * math.sqrt(fck_mpa) / 1.5
    ties = b.get("engineer_stirrups") or {}
    d_eff = float(ties["effective_depth_mm"])
    zone_len_m = float(ties["confinement"]["zone_length_mm"]) / 1000.0
    end_offsets = b.get("end_offsets_mm") or {}
    if "I" not in end_offsets or "J" not in end_offsets or b.get("length_mm") is None:
        return None
    off_i_m = float(end_offsets["I"]) / 1000.0
    off_j_m = (float(b["length_mm"]) - float(end_offsets["J"])) / 1000.0
    if side == "I":
        end_rows = [r for r in rows if off_i_m - 1e-4 <= r[1] <= off_i_m + zone_len_m + 1e-4]
    else:
        end_rows = [r for r in rows if off_j_m - zone_len_m - 1e-4 <= r[1] <= off_j_m + 1e-4]
    if not end_rows:
        end_rows = [r for r in rows if off_i_m - 1e-4 <= r[1] <= off_j_m + 1e-4] or rows
    if not end_rows:
        return None

    m_neg_knm = max((max(0.0, -float(r[12])) for r in end_rows), default=0.0)
    m_pos_knm = max((max(0.0, float(r[12])) for r in end_rows), default=0.0)
    top_req = _req_flexural_steel_mm2(m_neg_knm, bw, d_eff, fcd, fyd)
    bot_req = _req_flexural_steel_mm2(m_pos_knm, bw, d_eff, fcd, fyd)
    if top_req >= 1e8 or bot_req >= 1e8:
        return None

    mid = b.get("engineer_midspan") or {}
    cov_candidates = [
        h - d_eff,
        float(mid.get("effective_top_centroid_mm") or 0.0),
        float(mid.get("effective_bottom_centroid_mm") or 0.0),
    ]
    cov = max((c for c in cov_candidates if math.isfinite(c) and c > 0.0), default=50.0)
    profile = {
        "section_name": b.get("section_name") or "",
        "local2_height_mm": h,
        "local3_width_mm": bw,
        "cover_top_centroid_mm": cov,
        "cover_bottom_centroid_mm": cov,
        "material": {
            "fck": fck_mpa,
            "fcd": fcd,
            "fyd": fyd,
            "es": 200000.0,
            "ecu": 0.003,
        },
    }
    rho_bounds = {
        "fctd_mpa": fctd,
        "rho_min": 0.8 * fctd / fyd,
        "rho_max": 0.02,
    }
    sel = select_beam_station_rebar(
        profile=profile,
        top_req_mm2=top_req,
        bot_req_mm2=bot_req,
        rho_bounds=rho_bounds,
        policy=policy,
        is_support=True,
    )
    if sel.get("selection_status") != "ENGINEER_REBAR_SELECTED_NOT_PROVEN" or not sel.get("bars"):
        return None
    return {
        **sel,
        "selection_origin": "INDEPENDENT_NATIVE_FORCE_FALLBACK",
    }


def _resolve_serviceability_status(beam_serviceability: Mapping[str, Any] | None) -> str:
    if not isinstance(beam_serviceability, Mapping):
        return "SLS_DEFLECTION_AND_CRACK_WIDTH_COMBINATIONS_NOT_CAPTURED"
    if int(beam_serviceability.get("evaluated_deflection") or 0) <= 0:
        return "SLS_DEFLECTION_AND_CRACK_WIDTH_COMBINATIONS_NOT_CAPTURED"
    counts = beam_serviceability.get("counts") or {}
    if int(counts.get("Exceeds limit") or 0) > 0:
        return "SLS_EXCEEDANCE_DETECTED"
    for row in beam_serviceability.get("rows") or ():
        if isinstance(row, Mapping) and (
            row.get("deflection_status") == "Exceeds limit"
            or row.get("crack_status") == "Exceeds limit"
            or row.get("status") == "Exceeds limit"
        ):
            return "SLS_EXCEEDANCE_DETECTED"
    return "SLS_EVALUATED_WITHIN_LIMIT"


@lru_cache(maxsize=16384)
def _beam_mr_at_axial(
    bw_mm: float,
    h_mm: float,
    layers: tuple[tuple[float, float, float], ...],
    fcd_mpa: float,
    fyd_mpa: float,
    es_mpa: float,
    nd_kn: float,
    positive_bending: bool,
    k1: float = 0.79,
) -> float:
    """TS 500 rectangular stress block (k1(fck)) + displaced bar circular segments at fixed Nd (kN)."""
    # For negative bending, mirror x2 -> -x2 so compression face is always +h/2.
    sign = 1.0 if positive_bending else -1.0
    oriented = tuple((sign * x2, radius, area) for x2, radius, area in layers)
    stress = 0.85 * fcd_mpa
    target_n = nd_kn * 1000.0
    low, high = 1e-6, 16.0 * h_mm
    force = 0.0
    moment = 0.0
    for _ in range(52):
        neutral = 0.5 * (low + high)
        thickness = min(h_mm, k1 * neutral)
        line = 0.5 * h_mm - thickness
        force = stress * bw_mm * thickness
        moment = force * (0.5 * h_mm - 0.5 * thickness)
        for y, radius, area in oriented:
            strain = 0.003 * (1.0 - (0.5 * h_mm - y) / neutral)
            steel = max(-fyd_mpa, min(fyd_mpa, strain * es_mpa)) * area
            dist = line - y
            removed = 0.0
            first = 0.0
            if dist <= -radius:
                removed = area
            elif dist < radius:
                chord = math.sqrt(max(0.0, radius * radius - dist * dist))
                count = area / (math.pi * radius * radius)
                seg_area = radius * radius * math.acos(max(-1.0, min(1.0, dist / radius))) - dist * chord
                removed = count * seg_area
                first = count * (2.0 * (chord ** 3) / 3.0)
            bar_f = steel - stress * removed
            force += bar_f
            moment += bar_f * y - stress * first
        if force < target_n:
            low = neutral
        else:
            high = neutral
    return max(0.0, moment / 1e6)


def _group_bar_layers(bars: list[Mapping[str, Any]]) -> tuple[tuple[float, float, float], ...]:
    grouped: dict[tuple[float, float], float] = defaultdict(float)
    for b in bars:
        x2 = round(float(b["x2_mm"]), 6)
        rad = round(0.5 * float(b["diameter_mm"]), 6)
        grouped[(x2, rad)] += float(b["area_mm2"])
    return tuple((x2, rad, round(area, 6)) for (x2, rad), area in sorted(grouped.items()))


def _req_flexural_steel_mm2(m_knm: float, bw_mm: float, d_mm: float, fcd_mpa: float, fyd_mpa: float) -> float:
    if m_knm <= 1e-9:
        return 0.0
    m_nmm = m_knm * 1e6
    disc = 1.0 - (2.0 * m_nmm) / (0.85 * fcd_mpa * bw_mm * (d_mm ** 2))
    if disc <= 0.0:
        return 1e9
    a = d_mm * (1.0 - math.sqrt(disc))
    return (0.85 * fcd_mpa * bw_mm * a) / fyd_mpa


def _concurrent_longitudinal_flexure_torsion_ratio(
    bw_mm: float,
    h_mm: float,
    layers: tuple[tuple[float, float, float], ...],
    area_top_mm2: float,
    area_bot_mm2: float,
    m_neg_knm: float,
    m_pos_knm: float,
    asl_face_mm2: float,
    fcd_mpa: float,
    fyd_mpa: float,
    es_mpa: float = 200000.0,
    k1: float = 0.79,
) -> float:
    """TS 500 §7.1 + §8.2.2/§8.2.3 doubly-reinforced longitudinal flexure-torsion ratio."""
    if area_top_mm2 <= 1e-9 or area_bot_mm2 <= 1e-9:
        return 999.0

    torsion_only = 0.0
    if asl_face_mm2 > 0.0:
        torsion_only = max(
            asl_face_mm2 / area_top_mm2,
            asl_face_mm2 / area_bot_mm2,
        )

    if asl_face_mm2 >= area_top_mm2 - 1e-9 or asl_face_mm2 >= area_bot_mm2 - 1e-9:
        if m_neg_knm > 1e-9 or m_pos_knm > 1e-9:
            return 999.0
        return torsion_only

    net_layers = layers
    if asl_face_mm2 > 0.0:
        top_scale = (area_top_mm2 - asl_face_mm2) / area_top_mm2
        bot_scale = (area_bot_mm2 - asl_face_mm2) / area_bot_mm2
        net_layers = tuple(
            (x2, rad, round(area * top_scale, 6)) if x2 > 0.0
            else (x2, rad, round(area * bot_scale, 6)) if x2 < 0.0
            else (x2, rad, area)
            for x2, rad, area in layers
        )

    neg_ratio = 0.0
    if m_neg_knm > 1e-9:
        mr_neg = _beam_mr_at_axial(
            bw_mm, h_mm, net_layers, fcd_mpa, fyd_mpa, es_mpa, 0.0, False, k1=k1
        )
        neg_ratio = m_neg_knm / mr_neg if mr_neg > 1e-9 else 999.0

    pos_ratio = 0.0
    if m_pos_knm > 1e-9:
        mr_pos = _beam_mr_at_axial(
            bw_mm, h_mm, net_layers, fcd_mpa, fyd_mpa, es_mpa, 0.0, True, k1=k1
        )
        pos_ratio = m_pos_knm / mr_pos if mr_pos > 1e-9 else 999.0

    return max(torsion_only, neg_ratio, pos_ratio)


def _e2k_factors(lines):
    # CSI GetModifiers: unspecified factors on a defined property or object default to unity.
    factors = {}
    for match in re.finditer(r'\b(I2MOD|I3MOD|JMOD)\b(?:\s+([^\s]+))?', " ".join(lines)):
        key, token = match.groups()
        try:
            value = float(token)
        except (TypeError, ValueError):
            return None
        if key in factors or not math.isfinite(value):
            return None
        factors[key] = value
    return factors


def _verify_e2k_beam_modifiers_and_releases(source, stages, physical, beam_map):
    archive = source.get("analysis_archive") or {}
    matched = (stages.get("analysis_setup_reconciliation") or {}).get("archived_analysis_order") or {}
    try:
        raw = _archive_bytes(archive.get("model_export_base64"), 2_000_000)
    except ValueError as exc:
        return {"verified": False, "source_bound": False, "reason": str(exc)}
    export_hash = sha256(raw).hexdigest()
    source_hash = (source.get("analysis_basis") or {}).get("source_data_sha256") or archive.get("source_data_sha256")
    bound = (matched.get("status") == "ARCHIVED_SOLVER_FIRST_ORDER_MATCHED"
             and export_hash == matched.get("model_export_sha256")
             and isinstance(source_hash, str) and re.fullmatch("[0-9a-f]{64}", source_hash) is not None
             and source_hash == matched.get("source_data_sha256") == archive.get("source_data_sha256"))
    section_lines, line_assignments = defaultdict(list), defaultdict(list)
    block = ""
    for line in raw.decode("latin-1").splitlines():
        line = line.strip()
        if line.startswith("$"):
            block = line
        elif block == "$ FRAME SECTIONS":
            if m := re.fullmatch(r'FRAMESECTION\s+"([^"]+)"\s+(.*)', line):
                section_lines[m[1]].append(m[2])
        elif block == "$ LINE ASSIGNS":
            if m := re.fullmatch(r'LINEASSIGN\s+"([^"]+)"\s+"([^"]+)"\s+(.*)', line):
                line_assignments[m[1], m[2]].append(m[3])

    native = defaultdict(list)
    for r in source["geometry_capture"]["tables"].get("FRAME_ASSIGNMENTS", {}).get("rows", ()):
        native[r.get("UniqueName")].append(r.get("AnalysisSect"))
    sections, issues = {}, {}
    all_i = all_j = True
    releases = 0
    for uid, member in physical.items():
        name = (beam_map.get(uid) or {}).get("section_name")
        definition = section_lines.get(name, ())
        assignment = line_assignments.get((member["BeamBay"], member["Story"]), ())
        assigned = re.findall(r'\bSECTION\s+"([^"]+)"', " ".join(assignment))
        if (not name or native[uid] != [name] or assigned != [name]
                or sum(bool(re.search(r'\bSHAPE\s+"', line)) for line in definition) != 1):
            issues[uid] = "MISSING_OR_CONFLICTING_BEAM_SECTION"
            all_i = all_j = False
            continue
        prop = _e2k_factors(definition)
        obj = _e2k_factors(assignment)
        if prop is None or obj is None:
            issues[uid] = "INVALID_OR_DUPLICATE_MODIFIER"
            all_i = all_j = False
            continue
        sections[name] = {k: prop.get(k, 1.0) for k in ("I2MOD","I3MOD","JMOD")}
        sections[name]["jmod_origin"] = "EXPLICIT" if "JMOD" in prop else "CSI_SECTION_DEFAULT"
        i_ok = all(math.isclose(prop.get(k,1.0)*obj.get(k,1.0),0.35,abs_tol=1e-6) for k in ("I2MOD","I3MOD"))
        j_ok = math.isclose(prop.get("JMOD",1.0),1.0,abs_tol=1e-6) and math.isclose(obj.get("JMOD",1.0),1.0,abs_tol=1e-6)
        released = any(re.search(r'\bRELEASE\w*\b', line) for line in assignment)
        all_i &= i_ok
        all_j &= j_ok
        releases += int(released)
        if not (i_ok and j_ok) or released:
            issues[uid] = "BEAM_SECTION_OR_OBJECT_MODIFIER_OR_RELEASE"
    return {"verified": bool(physical) and bound and not issues, "source_bound": bound,
            "model_export_sha256": export_hash, "source_data_sha256": source_hash,
            "all_beams_i2_i3_mod_0_35": bool(physical) and all_i, "all_beams_jmod_1_0_uncracked": bool(physical) and all_j,
            "frame_release_assignments_in_e2k": releases, "checked_beam_section_count": len(sections),
            "sections": sections, "member_issues": issues}


def evaluate_beam_independent_design(
    source: Mapping[str, Any],
    stages: Mapping[str, Any],
    *,
    beam_serviceability: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate assigned native demands against the frozen physical beam population."""
    sls_status = _resolve_serviceability_status(beam_serviceability)
    geom_tables = (source.get("geometry_capture") or {}).get("tables") or {}
    c_conn = (geom_tables.get("COLUMN_CONNECTIVITY") or {}).get("rows") or []
    vs06_tables = (source.get("vs06_b1_geometry_source") or {}).get("table_reads") or {}
    pt_tbl = vs06_tables.get("Point Object Connectivity") or {}
    beam_stage = stages.get("beam_r10") or {}
    beam_r10 = beam_stage.get("beams") or []
    force = ((source.get("column_axial") or {}).get("r10_source") or {}).get("beam_force_source") or {}
    roster = geom_tables.get("BEAM_CONNECTIVITY") or {}
    physical = {r["UniqueName"]: r for r in roster.get("rows", ()) if r.get("UniqueName")}
    if (pt_tbl.get("status") != "CAPTURED" or not physical or roster.get("status") != "CAPTURED"
            or len(physical) != roster.get("row_count") or len(physical) != len(roster.get("rows", ()))):
        return {
            "schema": SCHEMA,
            "beam_count": len(physical), "qualified_beam_count": 0, "native_force_vectors_checked": 0,
            "uls_axial_flexure_torsion_status": "DEMAND_SCOPE_INCOMPLETE",
            "serviceability_status": sls_status,
            "beams": [],
        }
    pt_rows = pt_tbl.get("rows") or []
    points = {r["UniqueName"]: (float(r["X"]), float(r["Y"]), float(r["Z"])) for r in pt_rows}
    walls = _wall_geometries(source, points)
    semantics, steps = _assigned_case_steps(source, stages)
    grids = _expected_beam_cuts(source, physical)
    fck_by_uid = _beam_fck_by_uid(source, stages)
    beam_policy = normalize_beam_selection_policy(beam_stage.get("beam_selection_policy"))
    stage_counts = Counter(b.get("member_id") for b in beam_r10)
    stage_members = {b["member_id"]: b for b in beam_r10}
    beam_map = {}
    coverage_by_id = {}
    selected_by_id = {}
    fallback_sides_by_uid: dict[str, list[str]] = {}
    for uid, member in sorted(physical.items()):
        b = stage_members.get(uid, {})
        rows, coverage = _assigned_beam_rows(uid, force, grids.get(uid, {}), steps)
        coverage_by_id[uid] = coverage
        ties = b.get("engineer_stirrups") or {}
        def positive(value):
            return type(value) in (int, float) and math.isfinite(value) and value > 0
        def finite_num(value):
            return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))
        offs = b.get("end_offsets_mm")
        offsets_ok = (
            isinstance(offs, Mapping)
            and finite_num(offs.get("I"))
            and finite_num(offs.get("J"))
        )
        base_ok = (
            stage_counts[uid] == 1
            and positive((ties.get("confinement") or {}).get("zone_length_mm"))
            and all(positive((ties.get(zone) or {}).get(k)) for zone in ("confinement", "span")
                    for k in ("diameter_mm", "asw_mm2", "spacing_mm"))
            and positive(ties.get("fywd_mpa"))
            and positive(ties.get("effective_depth_mm"))
            and positive(b.get("width_mm"))
            and positive(b.get("height_mm"))
            and positive(b.get("length_mm"))
            and positive(b.get("fyk_mpa"))
            and offsets_ok
            and bool((b.get("engineer_midspan") or {}).get("bars"))
            and all(b.get("point_" + side.lower()) == member.get("UniquePt" + side)
                    and member.get("UniquePt" + side) in points for side in ("I", "J"))
        )
        if base_ok and not all((b.get("ends", {}).get(side, {}).get("engineer_selection") or {}).get("bars") for side in ("I", "J")):
            if coverage["complete"] and b.get("end_offsets_mm"):
                fck_b = _resolve_beam_fck(uid, b, fck_by_uid)
                if fck_b is None:
                    coverage["issues"].append("BEAM_CONCRETE_FCK_UNRESOLVED")
                    coverage["complete"] = False
                    coverage["missing"] = coverage["expected"]
                    continue
                ends_clone = dict(b.get("ends") or {})
                fb_sides: list[str] = []
                for side in ("I", "J"):
                    if (ends_clone.get(side, {}).get("engineer_selection") or {}).get("bars"):
                        continue
                    sel_fb = _select_missing_beam_end_from_native_forces(
                        b=b, side=side, rows=rows, fck_mpa=fck_b, policy=beam_policy,
                    )
                    if sel_fb is None:
                        fb_sides = []
                        break
                    ends_clone[side] = {**dict(ends_clone.get(side) or {}), "engineer_selection": sel_fb}
                    fb_sides.append(side)
                if fb_sides:
                    b = {**b, "ends": ends_clone}
                    fallback_sides_by_uid[uid] = fb_sides
        if (not base_ok
                or not all((b.get("ends", {}).get(side, {}).get("engineer_selection") or {}).get("bars") for side in ("I", "J"))):
            coverage["issues"].append("BEAM_STAGE_SELECTION_OR_IDENTITY_UNAVAILABLE")
            coverage["complete"] = False
            coverage["missing"] = coverage["expected"]
            continue
        beam_map[uid] = b
        selected_by_id[uid] = rows

    e2k_audit = _verify_e2k_beam_modifiers_and_releases(source, stages, physical, beam_map)

    rect_sects = {
        r["Name"]: (float(r["t3"]) * 1000.0, float(r["t2"]) * 1000.0)
        for r in ((geom_tables.get("RECTANGULAR_SECTIONS") or {}).get("rows") or [])
    }
    f_assign = {
        r["UniqueName"]: r["AnalysisSect"]
        for r in ((geom_tables.get("FRAME_ASSIGNMENTS") or {}).get("rows") or [])
    }
    col_joints: dict[str, list[tuple[str, float]]] = {}
    col_footprints: list[tuple[str, float, float, float, float, float, float]] = []
    for cr in c_conn:
        cid = cr.get("UniqueName")
        if not cid:
            continue
        dims = rect_sects.get(f_assign.get(cid, ""), (0.0, 0.0))
        min_side = min(dims)
        p1 = points.get(cr.get("UniquePtI"))
        p2 = points.get(cr.get("UniquePtJ"))
        if p1 is None or p2 is None:
            continue
        col_footprints.append((
            cid,
            p1[0] - min_side / 2000.0, p1[0] + min_side / 2000.0,
            p1[1] - min_side / 2000.0, p1[1] + min_side / 2000.0,
            min(p1[2], p2[2]), max(p1[2], p2[2]),
        ))
        for end_k in ("UniquePtI", "UniquePtJ"):
            pt_id = cr.get(end_k)
            if pt_id:
                col_joints.setdefault(pt_id, []).append((cid, min_side))

    beam_segs = []
    for uid, b in beam_map.items():
        p1, p2 = points[b["point_i"]], points[b["point_j"]]
        dx, dy = p2[0] - p1[0], p2[1] - p1[1]
        L = math.hypot(dx, dy)
        beam_segs.append((uid, p1, p2, dx / L if L > 0 else 0.0, dy / L if L > 0 else 0.0, float(b["width_mm"])))

    # Map girders receiving interior secondary beams (equilibrium torsion candidates)
    girders_with_secondary: dict[str, list[str]] = defaultdict(list)
    secondary_support: dict[tuple[str, str], tuple[str, float]] = {}
    for uid, p1, p2, ux, uy, _ in beam_segs:
        for side, pt in (("I", p1), ("J", p2)):
            for ouid, op1, op2, oux, ouy, obw in beam_segs:
                if ouid == uid or abs(pt[2] - op1[2]) > 1e-5:
                    continue
                if math.dist(pt, op1) < 1e-5 or math.dist(pt, op2) < 1e-5:
                    continue
                oL = math.hypot(op2[0] - op1[0], op2[1] - op1[1])
                along = (pt[0] - op1[0]) * oux + (pt[1] - op1[1]) * ouy
                norm = abs((pt[0] - op1[0]) * ouy - (pt[1] - op1[1]) * oux)
                if 1e-5 < along < oL - 1e-5 and norm < 1e-4:
                    girders_with_secondary[ouid].append(uid)
                    secondary_support[(uid, side)] = (ouid, obw)

    beam_rows: list[dict[str, Any]] = []
    end_topology_counts: Counter[str] = Counter()
    anchorage_counts: Counter[str] = Counter()
    torsion_class_counts: Counter[str] = Counter()
    max_axial_ratio = 0.0
    max_n0_util = 0.0
    max_box_util = 0.0
    max_web_crush_ratio = 0.0
    axial_exceedances = 0
    box_exceedances = 0
    web_crush_exceedances = 0
    concurrent_long_exceedances = 0
    concurrent_stirrup_exceedances = 0

    for uid in sorted(beam_map):
        b = beam_map[uid]
        fck = _resolve_beam_fck(uid, b, fck_by_uid)
        if fck is None:
            beam_rows.append({
                "member_id": uid,
                "label": b.get("label"),
                "story": b.get("story"),
                "section_name": b.get("section_name"),
                "fck_mpa": None,
                "demand_coverage": coverage_by_id[uid],
                "uls_status": "HOLD_MISSING_CONCRETE_FCK",
                "qualified": False,
                "reason": "BEAM_CONCRETE_FCK_UNRESOLVED",
            })
            continue
        fcd = fck / 1.5
        fctd = 0.35 * math.sqrt(fck) / 1.5
        k1 = _ts500_k1(fck)
        bw = float(b["width_mm"])
        h = float(b["height_mm"])
        fyk = float(b["fyk_mpa"])
        fyd = fyk / 1.15
        fywd = float(b["engineer_stirrups"]["fywd_mpa"])
        d_eff = float(b["engineer_stirrups"]["effective_depth_mm"])
        off_i_m = float(b["end_offsets_mm"]["I"]) / 1000.0
        off_j_m = (float(b["length_mm"]) - float(b["end_offsets_mm"]["J"])) / 1000.0

        # 1. Axial & [N_min, N_max] x [M3_min, M3_max] box + TS 500 §8.2 Torsion across all assigned vectors
        st_mm3 = (min(bw, h) ** 2) * max(bw, h) / 3.0
        tcr_ignore_knm = 0.65 * fctd * st_mm3 / 1e6
        tcr_compat_knm = 1.35 * fctd * st_mm3 / 1e6
        ties = b["engineer_stirrups"]
        end_length = ties["confinement"]["zone_length_mm"]

        layers_by_zone = {
            "I": _group_bar_layers(b["ends"]["I"]["engineer_selection"]["bars"]),
            "J": _group_bar_layers(b["ends"]["J"]["engineer_selection"]["bars"]),
            "SPAN": _group_bar_layers(b["engineer_midspan"]["bars"]),
        }
        sel_by_zone = {
            "I": b["ends"]["I"]["engineer_selection"],
            "J": b["ends"]["J"]["engineer_selection"],
            "SPAN": b["engineer_midspan"],
        }

        grouped_cuts = defaultdict(list)
        beam_p_max = 0.0
        beam_t_max = 0.0
        beam_web_crush_max = 0.0
        beam_stirrup_comb_max = 0.0
        beam_long_comb_max = 0.0
        req_web_mm2 = 0.0
        governing = None
        signed_failure = False
        for row in selected_by_id[uid]:
            _, sta, elm, local, lc = row[:5]
            if off_i_m - 1e-4 <= sta <= off_j_m + 1e-4:
                grouped_cuts[lc, elm, sta, local].append(row)
        beam_u_n0 = 0.0
        beam_u_box = 0.0
        for (lc, elm, sta_r, local), vecs in grouped_cuts.items():
            zname = "I" if abs(sta_r - off_i_m) <= 1e-4 else ("J" if abs(sta_r - off_j_m) <= 1e-4 else "SPAN")
            layers = layers_by_zone[zname]
            sel = sel_by_zone[zname]
            nds = [-v[7] for v in vecs]
            m3s = [v[12] for v in vecs]
            # A signed row is concurrent. For a spectral combination take component bounds
            # only within this exact element side and retain the native step of each extreme.
            v_row = max(vecs, key=lambda v: abs(v[8]))
            t_row = max(vecs, key=lambda v: abs(v[10]))
            va, ta = abs(v_row[8]), abs(t_row[10])
            beam_p_max = max(beam_p_max, max(map(abs, nds)))
            beam_t_max = max(beam_t_max, ta)
            comb_tau = (va*1000/(bw*d_eff) + ta*1e6/st_mm3) / (0.22*fcd)
            beam_web_crush_max = max(beam_web_crush_max, comb_tau)
            zone = beam_tie_zone((sta_r-off_i_m)*1000, b["clear_span_mm"], end_length)
            tie = ties["span" if zone == "SPAN" else "confinement"]
            b1, h1 = (dim - 60.0 - tie["diameter_mm"] for dim in (bw, h))
            ae, ue = b1*h1, 2*(b1+h1)
            aot_s = ta*1e6/(2*ae*fywd) if ta > tcr_ignore_knm else 0.0
            asl = ta*1e6*ue/(2*ae*fyd) if ta > tcr_ignore_knm else 0.0
            req_web_mm2 = max(req_web_mm2, (h1/ue)*asl)
            stir_ratio = (va*1000/(fywd*d_eff) + 2*aot_s) / (tie["asw_mm2"]/tie["spacing_mm"])
            if governing is None or stir_ratio > beam_stirrup_comb_max:
                governing = {"member_id": uid, "load_case": lc, "object_station_m": sta_r, "element": elm,
                             "element_station_m": local, "basis": semantics.get(lc), "zone": zone,
                             "asw_mm2": tie["asw_mm2"], "pitch_mm": tie["spacing_mm"], "ratio": stir_ratio,
                             "v2_kn": v_row[8], "v2_step": list(v_row[5:7]), "t_knm": t_row[10],
                             "t_step": list(t_row[5:7])}
            beam_stirrup_comb_max = max(beam_stirrup_comb_max, stir_ratio)
            long_ratio = _concurrent_longitudinal_flexure_torsion_ratio(
                bw, h, layers, sel["area_top_mm2"], sel["area_bottom_mm2"],
                max(0.0, -min(m3s)), max(0.0, max(m3s)), (b1/ue)*asl, fcd, fyd, k1=k1,
            )
            beam_long_comb_max = max(beam_long_comb_max, long_ratio)
            signed = semantics.get(lc) == "STATIC_SIGNED_VECTOR"
            signed_failure |= signed and max(comb_tau, stir_ratio, long_ratio) > 1.0 + 1e-6
            nd_bounds = (min(nds), max(nds)) if len(nds) > 1 else (nds[0],)
            for m_val in (min(m3s), max(m3s)):
                if abs(m_val) <= 1e-9:
                    continue
                pos_flag = m_val > 0
                mr0 = _beam_mr_at_axial(bw, h, layers, fcd, fyd, 200000.0, 0.0, pos_flag, k1=k1)
                mr_box = min(_beam_mr_at_axial(bw, h, layers, fcd, fyd, 200000.0, nd_b, pos_flag, k1=k1) for nd_b in nd_bounds)
                beam_u_n0 = max(beam_u_n0, abs(m_val) / mr0 if mr0 > 0 else 999.0)
                box_ratio = abs(m_val) / mr_box if mr_box > 0 else 999.0
                beam_u_box = max(beam_u_box, box_ratio)
                signed_failure |= signed and box_ratio > 1.0 + 1e-6

        axial_lim_kn = 0.10 * bw * h * fck / 1000.0
        p_ratio = beam_p_max / axial_lim_kn
        max_axial_ratio = max(max_axial_ratio, p_ratio)
        max_n0_util = max(max_n0_util, beam_u_n0)
        max_box_util = max(max_box_util, beam_u_box)
        max_web_crush_ratio = max(max_web_crush_ratio, beam_web_crush_max)
        if p_ratio > 1.0 + 1e-9:
            axial_exceedances += 1
        if beam_u_box > 1.0 + 1e-6:
            box_exceedances += 1
        if beam_web_crush_max > 1.0 + 1e-6:
            web_crush_exceedances += 1
        if beam_long_comb_max > 1.0 + 1e-6:
            concurrent_long_exceedances += 1
        if beam_stirrup_comb_max > 1.0 + 1e-6:
            concurrent_stirrup_exceedances += 1

        has_secondary = uid in girders_with_secondary
        if beam_t_max <= tcr_ignore_knm:
            torsion_class = "BELOW_TCR_NEGLECTED"
            side_web_bars = None
        elif has_secondary:
            torsion_class = "EQUILIBRIUM_OR_GIRDER_TORSION"
            n_layers = max(1, math.ceil((h-60-min(ties[z]["diameter_mm"] for z in ("span","confinement"))) / 300.0) - 1)
            bar_d_web = next((d for d in (12, 14, 16, 20) if 2 * n_layers * (math.pi * d * d / 4.0) >= req_web_mm2), 20)
            side_web_bars = f"2x{n_layers}Φ{bar_d_web}"
        else:
            torsion_class = "COMPATIBILITY_TORSION_MONOLITHIC_FRAME"
            n_layers = max(1, math.ceil((h-60-min(ties[z]["diameter_mm"] for z in ("span","confinement"))) / 300.0) - 1)
            bar_d_web = next((d for d in (12, 14, 16, 20) if 2 * n_layers * (math.pi * d * d / 4.0) >= req_web_mm2), 20)
            side_web_bars = f"2x{n_layers}Φ{bar_d_web}"
        if selected_by_id[uid]:
            torsion_class_counts[torsion_class] += 1

        # 2. Physical 360-end support & bar anchorage classification
        pi, pj = points[b["point_i"]], points[b["point_j"]]
        dx, dy = pj[0] - pi[0], pj[1] - pi[1]
        L = math.hypot(dx, dy)
        ux, uy = (dx / L, dy / L) if L > 0 else (0.0, 0.0)
        end_topologies: dict[str, Any] = {}

        for side, pt, jid in (("I", pi, b["point_i"]), ("J", pj, b["point_j"])):
            outward = (ux, uy) if side == "I" else (-ux, -uy)
            sel = b["ends"][side]["engineer_selection"]
            max_d = float(sel["max_longitudinal_diameter_mm"])
            bond = _ts500_bond_lengths_mm(max_d, fyd, fctd)

            col_hits = col_joints.get(jid, [])
            w_hits = [
                w for w in walls.values()
                if w["x_range_m"][0] - 1e-5 <= pt[0] <= w["x_range_m"][1] + 1e-5
                and w["y_range_m"][0] - 1e-5 <= pt[1] <= w["y_range_m"][1] + 1e-5
                and w["z_range_m"][0] - 1e-5 <= pt[2] <= w["z_range_m"][1] + 1e-5
            ]
            sec_hit = secondary_support.get((uid, side))
            collinear = []
            corner_beams = []
            for ouid, op1, op2, oux, ouy, obw in beam_segs:
                if ouid == uid or abs(pt[2] - op1[2]) > 1e-5:
                    continue
                if math.dist(pt, op1) < 1e-5:
                    ovec = (oux, ouy)
                elif math.dist(pt, op2) < 1e-5:
                    ovec = (-oux, -ouy)
                else:
                    continue
                if ovec[0] * outward[0] + ovec[1] * outward[1] < -0.99:
                    collinear.append(ouid)
                else:
                    corner_beams.append((ouid, obw))

            if col_hits:
                support_kind = "COLUMN_FACE"
                col_depth = max(c_side for _, c_side in col_hits)
                hk_over_d = col_depth / max_d
                if collinear:
                    anch_status = "CONTINUOUS_THROUGH_COLUMN_OK" if hk_over_d >= 20.0 - 1e-6 else "JOINT_BAR_DIAMETER_EXCEEDS_HK_OVER_20"
                else:
                    anch_status = (
                        "STANDARD_90_DEG_HOOK_IN_COLUMN_OK"
                        if col_depth - 40.0 >= bond["tbdy_hook_a_req_pos2_mm"]
                        else "HEADED_BAR_REQUIRED_IN_COLUMN"
                    )
            elif w_hits:
                support_kind = "WALL_SUPPORT"
                coplanar = [w for w in w_hits if abs(ux * w["dir_xy"][0] + uy * w["dir_xy"][1]) >= 0.99]
                perp = [w for w in w_hits if abs(ux * w["dir_xy"][0] + uy * w["dir_xy"][1]) <= 0.01]
                if collinear:
                    anch_status = "CONTINUOUS_THROUGH_WALL_OK"
                elif coplanar and max(w["length_mm"] for w in coplanar) - 40.0 >= bond["coplanar_wall_1_5_lb_pos2_mm"]:
                    anch_status = "STRAIGHT_IN_COPLANAR_WALL_OK"
                elif perp and max(w["thickness_mm"] for w in perp) - 40.0 >= bond["tbdy_hook_a_req_pos2_mm"]:
                    anch_status = "STANDARD_90_DEG_HOOK_IN_WALL_OK"
                else:
                    anch_status = "HEADED_OR_U_HAIRPIN_REQUIRED_AT_THIN_WALL"
            elif sec_hit is not None:
                support_kind = "SUPPORTING_GIRDER_INTERIOR"
                girder_bw = sec_hit[1]
                anch_status = (
                    "STANDARD_90_DEG_HOOK_IN_GIRDER_OK"
                    if girder_bw - 40.0 >= bond["tbdy_hook_a_req_pos2_mm"]
                    else "HEADED_OR_U_HAIRPIN_REQUIRED_AT_GIRDER"
                )
            elif corner_beams:
                support_kind = "BEAM_CORNER_JUNCTION"
                max_obw = max(obw for _, obw in corner_beams)
                anch_status = (
                    "CONTINUOUS_INTO_COLLINEAR_BEAM_OK"
                    if collinear
                    else (
                        "STANDARD_90_DEG_HOOK_IN_CORNER_BEAM_OK"
                        if max_obw - 40.0 >= bond["tbdy_hook_a_req_pos2_mm"]
                        else "CORNER_U_HAIRPIN_SPLICE_REQUIRED"
                    )
                )
            else:
                # Check eccentric footprint overlap with column or wall thickness!
                ecc_cols = [
                    cid for cid, x0, x1, y0, y1, z0, z1 in col_footprints
                    if x0 - 1e-5 <= pt[0] <= x1 + 1e-5 and y0 - 1e-5 <= pt[1] <= y1 + 1e-5 and z0 - 1e-5 <= pt[2] <= z1 + 1e-5
                ]
                if ecc_cols:
                    support_kind = "ECCENTRIC_WALL_COLUMN_FOOTPRINT"
                    anch_status = "STANDARD_90_DEG_HOOK_IN_ECCENTRIC_COLUMN_FOOTPRINT_OK"
                else:
                    support_kind = "FREE_CANTILEVER_TIP"
                    anch_status = "CANTILEVER_U_CAP_DETAIL"

            end_topology_counts[support_kind] += 1
            anchorage_counts[anch_status] += 1
            end_topologies[side] = {
                "joint_id": jid,
                "support_kind": support_kind,
                "anchorage_status": anch_status,
                "max_bar_diameter_mm": max_d,
                "required_hook_embedment_mm": bond["tbdy_hook_a_req_pos2_mm"],
            }

        coverage = coverage_by_id[uid]
        coverage["consumed"] = len(selected_by_id[uid])
        coverage["physical_span_rows"] = sum(map(len, grouped_cuts.values()))
        if not grouped_cuts or coverage["consumed"] != coverage["physical_span_rows"]:
            coverage["issues"].append("DEMAND_OUTSIDE_OR_MISSING_AT_PHYSICAL_SPAN")
            coverage["complete"] = False
        failed = (p_ratio > 1.0+1e-9 or max(beam_u_box, beam_web_crush_max,
                                              beam_stirrup_comb_max, beam_long_comb_max) > 1.0+1e-6)
        beam_rows.append({
            "member_id": uid,
            "label": b["label"],
            "story": b["story"],
            "section_name": b["section_name"],
            "fck_mpa": fck,
            "ts500_k1": k1,
            **({"independent_native_end_fallback_sides": fallback_sides_by_uid[uid]}
               if uid in fallback_sides_by_uid else {}),
            "demand_coverage": coverage,
            "uls_status": ("EXCEEDANCE_DETECTED" if signed_failure or p_ratio > 1.0+1e-9
                           else "SPECTRAL_BOUND_REVIEW_REQUIRED" if failed else "DEMAND_SCOPE_INCOMPLETE" if not coverage["complete"]
                           else "ULS_QUALIFIED" if e2k_audit["source_bound"] and uid not in e2k_audit["member_issues"]
                           else "MODEL_ASSUMPTIONS_UNVERIFIED"),
            "max_axial_kn": beam_p_max,
            "axial_over_0_10_ac_fck": p_ratio,
            "max_n0_utilization": beam_u_n0,
            "max_axial_interval_box_utilization": beam_u_box,
            "max_torsion_knm": beam_t_max,
            "tcr_ignore_knm": tcr_ignore_knm,
            "tcr_compatibility_knm": tcr_compat_knm,
            "torsion_classification": torsion_class,
            "web_crushing_shear_torsion_ratio": beam_web_crush_max,
            "concurrent_stirrup_shear_torsion_ratio": beam_stirrup_comb_max,
            "governing_stirrup": governing,
            "concurrent_longitudinal_flexure_torsion_ratio": beam_long_comb_max,
            "proposed_torsion_side_web_bars": side_web_bars,
            "ends": end_topologies,
        })

    for uid in sorted(physical.keys() - beam_map.keys()):
        beam_rows.append({"member_id": uid, "demand_coverage": coverage_by_id[uid], "uls_status": "DEMAND_SCOPE_INCOMPLETE"})
    totals = {key: sum(c[key] for c in coverage_by_id.values())
              for key in ("expected", "imported", "selected", "consumed", "missing")}
    for b in beam_rows:
        if not b["demand_coverage"]["consumed"]:
            for k in ("max_axial_kn", "axial_over_0_10_ac_fck", "max_n0_utilization", "max_axial_interval_box_utilization",
                      "max_torsion_knm", "web_crushing_shear_torsion_ratio", "concurrent_stirrup_shear_torsion_ratio",
                      "concurrent_longitudinal_flexure_torsion_ratio", "torsion_classification"):
                b[k] = None
    qualified = sum(b["uls_status"] == "ULS_QUALIFIED" for b in beam_rows)
    roster_match = set(stage_counts) == physical.keys() == force.get("rowsets", {}).keys()
    complete = roster_match and all(c["complete"] for c in coverage_by_id.values())
    verdict = ("EXCEEDANCE_DETECTED" if any(b["uls_status"] == "EXCEEDANCE_DETECTED" for b in beam_rows)
               else "SPECTRAL_BOUND_REVIEW_REQUIRED" if any(b["uls_status"] == "SPECTRAL_BOUND_REVIEW_REQUIRED" for b in beam_rows)
               else "DEMAND_SCOPE_INCOMPLETE" if not complete else "MODEL_ASSUMPTIONS_UNVERIFIED"
               if not e2k_audit["verified"] else f"ALL_{qualified}_BEAMS_ULS_QUALIFIED")
    return {
        "schema": SCHEMA,
        "beam_count": len(physical), "qualified_beam_count": qualified,
        "demand_coverage": {**totals, "complete": complete, "roster_match": roster_match,
                            "assigned_cases": sorted(steps), "expected_cuts_sha256": _digest(
                                [[uid, sorted((*k, n) for k, n in g.items())] for uid, g in sorted(grids.items())])},
        "native_force_vectors_checked": totals["consumed"],
        "e2k_modifiers_and_releases": e2k_audit,
        "tbdy_7_4_1_2_axial_qualified_beams": sum(
            b["demand_coverage"]["complete"]
            and b.get("axial_over_0_10_ac_fck") is not None
            and b["axial_over_0_10_ac_fck"] <= 1.0 + 1e-9
            for b in beam_rows
        ),
        "max_axial_over_0_10_ac_fck": max_axial_ratio if totals["consumed"] else None,
        "max_n0_m3_utilization": max_n0_util if totals["consumed"] else None,
        "max_axial_interval_box_utilization": max_box_util if totals["consumed"] else None,
        "axial_interval_box_exceedances": box_exceedances,
        "ts500_8_2_torsion_classification_counts": dict(sorted(torsion_class_counts.items())),
        "max_combined_shear_torsion_web_ratio": max_web_crush_ratio if totals["consumed"] else None,
        "combined_web_crushing_exceedances": web_crush_exceedances,
        "concurrent_stirrup_exceedances": concurrent_stirrup_exceedances,
        "concurrent_longitudinal_exceedances": concurrent_long_exceedances,
        "end_topology_counts": dict(sorted(end_topology_counts.items())),
        "end_anchorage_counts": dict(sorted(anchorage_counts.items())),
        "uls_axial_flexure_torsion_status": verdict,
        "serviceability_status": sls_status,
        **({"independent_native_end_fallback_beams": len(fallback_sides_by_uid)}
           if fallback_sides_by_uid else {}),
        "beams": beam_rows,
    }
