"""Model-independent mat foundation contact pressure (V34) and punching (V35/V36)."""
from __future__ import annotations

from collections import Counter, defaultdict
from math import fsum, hypot, isfinite, pi, sqrt
from shlex import split
from typing import Any, Mapping, Sequence

from ..case_roles import resolve_case_roles
from ..column_engine.native_archive import finite
from ..column_engine.source_bank import native_frame_force_rows
from ..etabs_geometry import AREA_INSERTION, FRAME_INSERTION, SLAB_PROPERTIES
from .analysis_archive import _archive_bytes
from .column_clear_length import _index, _records
from .frame_geometry import build_frame_catalog
from .perimeter_pressure import enclosed_soil
from .raft_column_inventory import ts500_interior_force
from .raft_contact import corner_areas, e2k_unit_scales, parse_e2k_area_springs
from .raft_perimeter_geometry import critical_perimeter, local_xy

SCHEMA = "tbdy.next.mat-foundation-eval.v1"
_TONF_TO_KN = 9.80665
_HORIZ_Z_TOL = 1e-4
_DEFAULT_PROPOSED_MAT_LAYOUT = {
    "cover_mm": 50.0,
    "phi_mm": 16.0,
    "spacing_mm": 150.0,
    "layers": "X_OUTER_Y_INNER_TOUCHING_BOTH_FACES",
    "mat_layout_role": "PROPOSED",
}
_TS500_DEFAULT_GAMMA_C = 1.50
_CROSSCHECK_REL_TOL = 0.05


def _safe_float(value: Any) -> float | None:
    if value is None or value == "" or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if isfinite(parsed) else None


def cell_corner_areas_3d(points: Sequence[Sequence[float]]) -> list[float]:
    """Corner shape-function tributary areas (m²) for horizontal or sloped 3/4-node cells."""
    if len(points) not in (3, 4):
        raise ValueError("Contact cells require three or four ordered corners")
    zs = [float(p[2]) for p in points]
    if max(zs) - min(zs) <= 1e-6:
        return corner_areas(points)

    def _sub(a: Sequence[float], b: Sequence[float]) -> tuple[float, float, float]:
        return (float(a[0]) - float(b[0]), float(a[1]) - float(b[1]), float(a[2]) - float(b[2]))

    def _cross_mag(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
        return sqrt(
            (a[1] * b[2] - a[2] * b[1]) ** 2
            + (a[2] * b[0] - a[0] * b[2]) ** 2
            + (a[0] * b[1] - a[1] * b[0]) ** 2
        )

    mags = [
        _cross_mag(_sub(points[(i + 1) % len(points)], p), _sub(points[i - 1], p))
        for i, p in enumerate(points)
    ]
    if any(m <= 0.0 for m in mags):
        raise ValueError("Degenerate sloped contact cell")
    if len(points) == 3:
        return [mags[0] / 6.0] * 3
    area = fsum(mags) / 4.0
    return [area / 6.0 + m / 12.0 for m in mags]


def _parse_e2k_material_fck_and_gamma_c(export_text: str) -> tuple[dict[str, float], float, str]:
    """Parse concrete FC (converted to MPa) and TS 500 gamma_c from an .e2k export."""
    scales = e2k_unit_scales(export_text)
    stress_to_mpa = float(scales["stress_to_mpa"])
    fck_by_mat: dict[str, float] = {}
    ts500_gamma_c: float | None = None
    has_any_slab_code = False
    slab_code_label = ""
    for line in export_text.splitlines():
        stripped = line.lstrip()
        if stripped.startswith("MATERIAL "):
            tokens = split(stripped)
            if len(tokens) >= 4 and "FC" in tokens:
                idx = tokens.index("FC")
                if idx + 1 < len(tokens):
                    val = _safe_float(tokens[idx + 1])
                    if val is not None and val > 0.0:
                        fck_by_mat[tokens[1]] = val * stress_to_mpa
        elif stripped.startswith("CONCRETESLABPREFERENCE "):
            tokens = split(stripped)
            if tokens[:2] == ["CONCRETESLABPREFERENCE", "CODE"] and len(tokens) >= 3:
                has_any_slab_code = True
                slab_code_label = tokens[2]
                if tokens[2] == "TS 500-2000" and "GAMMACONCTS" in tokens:
                    idx = tokens.index("GAMMACONCTS")
                    if idx + 1 < len(tokens):
                        gc = _safe_float(tokens[idx + 1])
                        if gc is not None and gc > 0.0:
                            ts500_gamma_c = gc
    if ts500_gamma_c is not None:
        if ts500_gamma_c < _TS500_DEFAULT_GAMMA_C:
            return (
                fck_by_mat,
                _TS500_DEFAULT_GAMMA_C,
                f"STATUTORY_TS500_TABLE_6_1_FLOOR(model_gamma_c={ts500_gamma_c})",
            )
        return fck_by_mat, ts500_gamma_c, "MODEL_TS500_2000"
    if has_any_slab_code:
        return fck_by_mat, _TS500_DEFAULT_GAMMA_C, f"ADOPTED_TS500_TABLE_6_1(model_code={slab_code_label})"
    return fck_by_mat, _TS500_DEFAULT_GAMMA_C, "ADOPTED_TS500_TABLE_6_1(code_absent)"


def _resolve_bearing_limit_kpa(source: Mapping[str, Any]) -> tuple[float | None, str | None]:
    """Read explicit declared bearing capacity without inventing defaults."""
    mat_inputs = source.get("mat_foundation_inputs")
    if isinstance(mat_inputs, Mapping):
        direct = _safe_float(mat_inputs.get("bearing_limit_kpa"))
        if direct is not None and direct > 0.0:
            return direct, "mat_foundation_inputs.bearing_limit_kpa"
        t_m2 = _safe_float(mat_inputs.get("soil_bearing_t_m2"))
        if t_m2 is not None and t_m2 > 0.0:
            return t_m2 * _TONF_TO_KN, "mat_foundation_inputs.soil_bearing_t_m2"
    containers: list[Mapping[str, Any]] = []
    for candidate in (
        source.get("project_parameters"),
        ((source.get("design_scenario") or {}).get("project_parameters")),
        source.get("report_metadata"),
    ):
        if isinstance(candidate, Mapping):
            containers.append(candidate)
    for params in containers:
        direct = _safe_float(params.get("bearing_limit_kpa"))
        if direct is not None and direct > 0.0:
            return direct, "project_parameters.bearing_limit_kpa"
    for params in containers:
        t_m2 = _safe_float(params.get("soil_bearing_t_m2"))
        if t_m2 is not None and t_m2 > 0.0:
            return t_m2 * _TONF_TO_KN, "project_parameters.soil_bearing_t_m2"
    return None, None


def _resolve_mat_rebar_layout(
    policy: Any,
    *,
    mat_uid: str,
    sect_prop: str,
) -> dict[str, Any]:
    """Resolve mat rebar parameters from optional policy or explicit PROPOSED defaults."""
    layout = dict(_DEFAULT_PROPOSED_MAT_LAYOUT)
    if not isinstance(policy, Mapping):
        return layout
    candidates: list[Mapping[str, Any]] = []
    default_entry = policy.get("default")
    if isinstance(default_entry, Mapping):
        candidates.append(default_entry)
    elif any(k in policy for k in ("cover_mm", "phi_mm", "bar_diameter_mm", "spacing_mm", "bar_spacing_mm")):
        candidates.append(policy)
    by_section = policy.get("by_section")
    if isinstance(by_section, Mapping) and isinstance(by_section.get(sect_prop), Mapping):
        candidates.append(by_section[sect_prop])
    by_uid = policy.get("by_uid")
    if isinstance(by_uid, Mapping) and isinstance(by_uid.get(mat_uid), Mapping):
        candidates.append(by_uid[mat_uid])
    if not candidates:
        return layout
    chosen = False
    for entry in candidates:
        cover = _safe_float(entry.get("cover_mm") if "cover_mm" in entry else entry.get("clear_cover_mm"))
        phi = _safe_float(entry.get("phi_mm") if "phi_mm" in entry else entry.get("bar_diameter_mm"))
        spacing = _safe_float(entry.get("spacing_mm") if "spacing_mm" in entry else entry.get("bar_spacing_mm"))
        if cover is not None and cover > 0.0:
            layout["cover_mm"] = cover
            chosen = True
        if phi is not None and phi > 0.0:
            layout["phi_mm"] = phi
            chosen = True
        if spacing is not None and spacing > 0.0:
            layout["spacing_mm"] = spacing
            chosen = True
        if isinstance(entry.get("layers"), str) and entry["layers"].strip():
            layout["layers"] = entry["layers"].strip()
    if chosen:
        layout["mat_layout_role"] = "USER_POLICY_PROPOSED"
    return layout


def _canonical_node_id(row: Mapping[str, Any]) -> str | None:
    for key in ("UniqueName", "Label"):
        val = row.get(key)
        if val not in (None, "", "None"):
            return str(val).strip()
    return None


def _table_container(source: Mapping[str, Any]) -> tuple[Mapping[str, Any], Mapping[str, Any]]:
    r10 = (((source.get("column_axial") or {}).get("r10_source") or {}).get("table_reads")) or {}
    geom = ((source.get("vs06_b1_geometry_source") or {}).get("table_reads")) or r10
    return r10, geom


def _safe_records(tables: Mapping[str, Any], name: str, fields: str) -> list[dict[str, Any]]:
    if name not in tables:
        return []
    return _records(tables, name, fields)


def _column_end_forces_at_end(
    frame: Mapping[str, Any],
    end: str,
    elements: Sequence[Mapping[str, Any]],
    force_source: Mapping[str, Any] | None,
    case: str,
) -> tuple[list[float] | None, list[float] | None]:
    """Return (global [N, Mx, My], local [N, Ml2, Ml3]) for column bottom I-end or J-end (P1-E)."""
    if not isinstance(force_source, Mapping) or force_source.get("units_code") != 6:
        return None, None
    uid = frame["frame_id"]
    node = frame["point_" + end]
    rowsets = force_source.get("rowsets") or {}
    if uid not in rowsets or end not in ("i", "j"):
        return None, None
    key = "ElmJt" + end.upper()
    at_end = [r["ElmName"] for r in elements if r["ObjName"] == uid and r[key] == node]
    if len(at_end) != 1 or not frame.get("axes_global"):
        return None, None
    z, u, v = frame["axes_global"]
    if end == "i":
        if tuple(z) != (0, 0, 1):
            return None, None
        records = [
            r for r in native_frame_force_rows(rowsets[uid], uid)
            if r[2] == at_end[0] and r[4:7] == (case, "Single Value", 0) and r[1] == 0 and r[3] == 0
        ]
    else:
        if tuple(z) not in ((0, 0, 1), (0, 0, -1)):
            return None, None
        candidates = [
            r for r in native_frame_force_rows(rowsets[uid], uid)
            if r[2] == at_end[0] and r[4:7] == (case, "Single Value", 0)
        ]
        if not candidates:
            return None, None
        max_obj_sta = max(r[1] for r in candidates)
        if max_obj_sta <= 0.0:
            return None, None
        at_max_obj = [r for r in candidates if abs(r[1] - max_obj_sta) <= 1e-6]
        max_elm_sta = max(r[3] for r in at_max_obj)
        records = [r for r in at_max_obj if abs(r[3] - max_elm_sta) <= 1e-6]
    if len(records) != 1:
        return None, None
    p, _v2, _v3, _t, m2, m3 = records[0][7:]
    n_kn = -p
    mx_g = -m2 * u[0] + m3 * v[0]
    my_g = -m2 * u[1] + m3 * v[1]
    ml2 = mx_g * u[0] + my_g * u[1]
    ml3 = mx_g * v[0] + my_g * v[1]
    return [n_kn, mx_g, my_g], [n_kn, ml2, ml3]


_column_end_forces_at_i = _column_end_forces_at_end


def ts500_open_perimeter_punching(
    n_kn: float,
    ml2_knm: float,
    ml3_knm: float,
    box: Sequence[float],
    open_sides: Sequence[int],
    d_m: float,
    up_m: float,
    fctd_mpa: float,
    vpd_kn: float,
) -> dict[str, Any]:
    """TS 500 §8.3 edge (1 open side) / corner (2 open sides) punching with centroid-shift eccentricity."""
    if (
        not all(isfinite(float(val)) for val in (n_kn, ml2_knm, ml3_knm, d_m, up_m, fctd_mpa, vpd_kn))
        or min(float(n_kn), float(d_m), float(up_m), float(fctd_mpa)) <= 0.0
        or float(vpd_kn) < 0.0
    ):
        raise ValueError("Positive compression, geometry, and resistance required for open-perimeter punching")
    opened = sorted({int(s) for s in open_sides})
    if len(opened) not in (1, 2) or any(s not in (0, 1, 2, 3) for s in opened):
        raise ValueError("Open-perimeter punching requires 1 (edge) or 2 (corner) open sides")
    x0, x1, y0, y1 = [float(v) for v in box]
    lx, ly = x1 - x0, y1 - y0
    if lx <= 0.0 or ly <= 0.0:
        raise ValueError("Positive critical perimeter box dimensions required")
    side_specs = {
        0: (ly, x0, (y0 + y1) / 2.0),
        1: (ly, x1, (y0 + y1) / 2.0),
        2: (lx, (x0 + x1) / 2.0, y0),
        3: (lx, (x0 + x1) / 2.0, y1),
    }
    active = [side_specs[s] for s in (0, 1, 2, 3) if s not in opened]
    total_len = fsum(length for length, _, _ in active)
    if total_len <= 0.0:
        raise ValueError("Degenerate active critical perimeter")
    cx = fsum(length * sx for length, sx, _ in active) / total_len
    cy = fsum(length * sy for length, _, sy in active) / total_len
    my_eff = abs(float(ml3_knm)) + abs(float(vpd_kn) * cx)
    mx_eff = abs(float(ml2_knm)) + abs(float(vpd_kn) * cy)
    ex = 0.40 * my_eff / float(n_kn)
    ey = 0.40 * mx_eff / float(n_kn)
    gamma = 1.0 / (1.0 + 1.5 * (ex + ey) / sqrt(lx * ly))
    vpr_kn = gamma * float(fctd_mpa) * 1000.0 * float(up_m) * float(d_m)
    ratio = float(vpd_kn) / vpr_kn
    return {
        "branch": ("EDGE" if len(opened) == 1 else "CORNER"),
        "open_sides": opened,
        "perimeter_centroid_m": [cx, cy],
        "ex_m": ex,
        "ey_m": ey,
        "gamma": gamma,
        "vpr_kn": vpr_kn,
        "ratio": ratio,
        "within_limit": float(vpd_kn) <= vpr_kn,
        "basis": "TS500_8_3_OPEN_PERIMETER_CENTROID_ECCENTRICITY",
    }


def evaluate_mat_flexure_wood_armer(
    shell_moments: Any,
    *,
    mat_info: Mapping[str, Mapping[str, Any]],
    fck_by_mat: Mapping[str, float],
    gamma_c: float,
    fyk_mpa: float = 420.0,
    gamma_s: float = 1.15,
    rebar_policy: Any = None,
) -> dict[str, Any]:
    """Evaluate two-face Wood-Armer mat flexural reinforcement As (TS 500 §11.4.5 floor)."""
    from .beam_independent_design import _req_flexural_steel_mm2
    from .slab_flexure import wood_armer_moments

    gc = max(float(gamma_c), _TS500_DEFAULT_GAMMA_C)
    gs = max(float(gamma_s), 1.15)
    fyd = float(fyk_mpa) / gs
    total_panels = len(mat_info)

    entries: list[Mapping[str, Any]] = []
    if isinstance(shell_moments, Mapping):
        for k, v in shell_moments.items():
            if isinstance(v, Mapping):
                row_copy = dict(v)
                row_copy.setdefault("uid", str(k))
                entries.append(row_copy)
    elif isinstance(shell_moments, Sequence) and not isinstance(shell_moments, (str, bytes)):
        entries = [e for e in shell_moments if isinstance(e, Mapping)]

    if not entries:
        return {
            "status": "HOLD_MISSING_MAT_SHELL_MOMENTS",
            "method": "WOOD_ARMER_TWO_FACE",
            "gamma_c": gc,
            "gamma_s": gs,
            "total_panel_count": total_panels,
            "evaluated_panel_count": 0,
            "within_limit_count": 0,
            "exceedance_count": 0,
            "held_panel_count": total_panels,
            "max_utilization": None,
            "rows": [],
        }

    by_uid: dict[str, Mapping[str, Any]] = {}
    for entry in entries:
        uid = str(entry.get("uid") or entry.get("area_id") or "").strip()
        if uid:
            by_uid[uid] = entry

    rows: list[dict[str, Any]] = []
    evaluated = 0
    within_ok = 0
    exceeded = 0
    max_util: float | None = None

    for uid in sorted(mat_info):
        info = mat_info[uid]
        rec = by_uid.get(uid)
        h_mm = float(info.get("thickness_m") or 0.0) * 1000.0
        fck = _safe_float(fck_by_mat.get(str(info.get("material") or "")))
        if rec is None:
            rows.append({"uid": uid, "label": info.get("label"), "status": "HOLD", "reason": "HOLD_MISSING_MAT_SHELL_MOMENTS"})
            continue
        m11 = _safe_float(rec.get("m11") if "m11" in rec else rec.get("m11_knm_m"))
        m22 = _safe_float(rec.get("m22") if "m22" in rec else rec.get("m22_knm_m"))
        m12 = _safe_float(rec.get("m12") if "m12" in rec else rec.get("m12_knm_m"))
        if m11 is None or m22 is None or m12 is None:
            rows.append({"uid": uid, "label": info.get("label"), "status": "HOLD", "reason": "HOLD_INVALID_MAT_SHELL_MOMENTS"})
            continue
        if h_mm <= 0.0 or fck is None or fck <= 0.0:
            rows.append({"uid": uid, "label": info.get("label"), "status": "HOLD", "reason": "HOLD_MISSING_CONCRETE_FCK_OR_THICKNESS"})
            continue
        layout = _resolve_mat_rebar_layout(rebar_policy, mat_uid=uid, sect_prop=str(info.get("sect_prop") or ""))
        cover_mm = float(layout["cover_mm"])
        phi_mm = float(layout["phi_mm"])
        spacing_mm = float(layout["spacing_mm"])
        dx = h_mm - cover_mm - 0.5 * phi_mm
        dy = h_mm - cover_mm - 1.5 * phi_mm
        if min(dx, dy) <= 0.0 or spacing_mm <= phi_mm:
            rows.append({"uid": uid, "label": info.get("label"), "status": "HOLD", "reason": "HOLD_INVALID_MAT_REBAR_GEOMETRY"})
            continue
        fcd = fck / gc
        wa = wood_armer_moments(m11, m22, m12)
        as_min_face = 0.001 * 1000.0 * h_mm  # Total two faces >= 0.002 * 1000 * h_mm (TS 500 §11.4.5)
        as_req = {
            "x_bot": max(as_min_face, _req_flexural_steel_mm2(wa["mx_bot_knm_m"], 1000.0, dx, fcd, fyd)),
            "y_bot": max(as_min_face, _req_flexural_steel_mm2(wa["my_bot_knm_m"], 1000.0, dy, fcd, fyd)),
            "x_top": max(as_min_face, _req_flexural_steel_mm2(wa["mx_top_knm_m"], 1000.0, dx, fcd, fyd)),
            "y_top": max(as_min_face, _req_flexural_steel_mm2(wa["my_top_knm_m"], 1000.0, dy, fcd, fyd)),
        }
        as_prov = (pi * (phi_mm ** 2) / 4.0) * (1000.0 / spacing_mm)
        max_req = max(as_req.values())
        util = max_req / as_prov
        is_ok = util <= 1.0
        evaluated += 1
        if is_ok:
            within_ok += 1
        else:
            exceeded += 1
        max_util = util if max_util is None else max(max_util, util)
        rows.append({
            "uid": uid,
            "label": info.get("label"),
            "status": "WITHIN_LIMIT" if is_ok else "EXCEEDANCE",
            "h_mm": h_mm,
            "wood_armer_knm_m": wa,
            "as_min_per_face_mm2_m": as_min_face,
            "as_req_mm2_m": as_req,
            "as_prov_per_face_mm2_m": as_prov,
            "max_req_mm2_m": max_req,
            "utilization": util,
            "mat_layout": layout,
        })

    held = total_panels - evaluated
    status = (
        "EXCEEDANCE" if exceeded > 0
        else "EVALUATED_WITH_HOLDS" if (evaluated > 0 and held > 0)
        else "WITHIN_LIMIT" if (evaluated > 0 and held == 0)
        else "HOLD_MISSING_MAT_SHELL_MOMENTS"
    )
    return {
        "status": status,
        "method": "WOOD_ARMER_TWO_FACE",
        "gamma_c": gc,
        "gamma_s": gs,
        "total_panel_count": total_panels,
        "evaluated_panel_count": evaluated,
        "within_limit_count": within_ok,
        "exceedance_count": exceeded,
        "held_panel_count": held,
        "max_utilization": max_util,
        "rows": rows,
    }


def evaluate_mat_foundation(
    source: Mapping[str, Any],
    stages: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate model-independent mat foundation contact pressure (V34) and punching (V35/V36)."""
    del stages
    r10, geom = _table_container(source)
    assign_tables = geom if "Area Assignments - Section Properties" in geom else r10
    if "Area Assignments - Section Properties" not in assign_tables or SLAB_PROPERTIES not in r10:
        return {
            "schema": SCHEMA,
            "status": "HOLD_MAT_CENSUS_UNAVAILABLE",
            "total_mat_panels": 0,
            "horizontal_mat_panels": 0,
            "sloped_mat_panels": 0,
            "contact_pressure": None,
            "punching": None,
            "formal_compliance": "NOT_PROVEN",
            "engineering_release": "NOT_READY",
        }

    assigns = _records(assign_tables, "Area Assignments - Section Properties", "UniqueName Label Story PropType SectProp")
    props = _index(_records(r10, SLAB_PROPERTIES, "Name PropType"), "Name")
    mats = [a for a in assigns if (props.get(a["SectProp"]) or {}).get("PropType") == "Mat"]
    if not mats:
        return {
            "schema": SCHEMA,
            "status": "NOT_APPLICABLE_NO_MAT_SLABS",
            "total_mat_panels": 0,
            "horizontal_mat_panels": 0,
            "sloped_mat_panels": 0,
            "contact_pressure": None,
            "punching": None,
            "formal_compliance": "NOT_PROVEN",
            "engineering_release": "NOT_READY",
        }

    areas = _safe_records(r10, "Objects and Elements - Areas", "ObjName ElmName ElmJt1 ElmJt2 ElmJt3")
    joints_tbl = _safe_records(r10, "Objects and Elements - Joints", "ElmName GlobalX GlobalY GlobalZ")
    xyz: dict[str, tuple[float, float, float]] = {}
    for j in joints_tbl:
        gx, gy, gz = _safe_float(j.get("GlobalX")), _safe_float(j.get("GlobalY")), _safe_float(j.get("GlobalZ"))
        if gx is not None and gy is not None and gz is not None:
            xyz[j["ElmName"]] = (gx, gy, gz)

    cells_by_obj: dict[str, dict[str, list[str]]] = defaultdict(dict)
    for a in areas:
        nodes = [a[f"ElmJt{i}"] for i in range(1, 5) if a.get(f"ElmJt{i}") not in (None, "", "None")]
        if nodes:
            cells_by_obj[a["ObjName"]][a["ElmName"]] = nodes

    horiz_count = 0
    sloped_count = 0
    for m in mats:
        cs = cells_by_obj.get(m["UniqueName"], {})
        nodes = {n for ns in cs.values() for n in ns}
        zs = [xyz[n][2] for n in nodes if n in xyz]
        if zs and (max(zs) - min(zs) <= _HORIZ_Z_TOL):
            horiz_count += 1
        else:
            sloped_count += 1

    mat_inputs = source.get("mat_foundation_inputs")
    if not isinstance(mat_inputs, Mapping) or not mat_inputs.get("joint_reactions"):
        return {
            "schema": SCHEMA,
            "status": "HOLD_MAT_REACTIONS_NOT_CAPTURED",
            "total_mat_panels": len(mats),
            "horizontal_mat_panels": horiz_count,
            "sloped_mat_panels": sloped_count,
            "contact_pressure": {
                "status": "HOLD_MAT_REACTIONS_NOT_CAPTURED",
                "total_panel_count": len(mats),
                "evaluated_panel_count": 0,
                "held_panel_count": len(mats),
                "bearing_limit_kpa": None,
                "bearing_utilization": None,
                "bearing_status": "HOLD_MAT_REACTIONS_NOT_CAPTURED",
            },
            "punching": {
                "status": "HOLD_MAT_REACTIONS_NOT_CAPTURED",
                "total_interfaces": 0,
                "evaluated_count": 0,
                "within_limit_count": 0,
                "exceedance_count": 0,
                "held_count": 0,
                "hold_reason_counts": {},
                "rows": [],
            },
            "formal_compliance": "NOT_PROVEN",
            "engineering_release": "NOT_READY",
        }

    # Parse unit-aware .e2k spring definitions, concrete FC, and slab preference factors.
    archive = source.get("analysis_archive") or {}
    if not archive.get("model_export_base64"):
        return {
            "schema": SCHEMA,
            "status": "HOLD_E2K_EXPORT_MISSING",
            "total_mat_panels": len(mats),
            "horizontal_mat_panels": horiz_count,
            "sloped_mat_panels": sloped_count,
            "contact_pressure": {
                "status": "HOLD_E2K_EXPORT_MISSING",
                "total_panel_count": len(mats),
                "evaluated_panel_count": 0,
                "held_panel_count": len(mats),
                "bearing_limit_kpa": None,
                "bearing_utilization": None,
                "bearing_status": "HOLD_E2K_EXPORT_MISSING",
            },
            "punching": {
                "status": "HOLD_E2K_EXPORT_MISSING",
                "total_interfaces": 0,
                "evaluated_count": 0,
                "within_limit_count": 0,
                "exceedance_count": 0,
                "held_count": 0,
                "hold_reason_counts": {},
                "rows": [],
            },
            "formal_compliance": "NOT_PROVEN",
            "engineering_release": "NOT_READY",
        }

    export_text = _archive_bytes(archive["model_export_base64"], 64_000_000).decode("utf-8-sig", errors="replace")
    unit_scales = e2k_unit_scales(export_text)
    spring_props, spring_assigns = parse_e2k_area_springs(export_text)
    fck_by_mat, gamma_c, gamma_c_source = _parse_e2k_material_fck_and_gamma_c(export_text)

    roles = resolve_case_roles(source.get("case_roles"))
    service_case = str(mat_inputs.get("service_case") or roles["gravity_service_combination"])
    ultimate_case = str(mat_inputs.get("ultimate_case") or roles["gravity_ultimate_combination"])

    jr_by_case: dict[str, dict[str, float]] = defaultdict(dict)
    raw_jr = mat_inputs.get("joint_reactions") or {}
    if isinstance(raw_jr, Mapping):
        for case_name, node_map in raw_jr.items():
            if not isinstance(node_map, Mapping):
                continue
            for node_id, val in node_map.items():
                if isinstance(val, (list, tuple)) and len(val) >= 3:
                    fz = _safe_float(val[2])
                elif isinstance(val, Mapping):
                    fz = _safe_float(val.get("FZ"))
                else:
                    fz = _safe_float(val)
                if fz is not None:
                    jr_by_case[str(case_name)][str(node_id)] = fz

    jd_by_case: dict[str, dict[str, float]] = defaultdict(dict)
    raw_jd = mat_inputs.get("joint_displacements") or {}
    if isinstance(raw_jd, Mapping):
        for case_name, node_map in raw_jd.items():
            if not isinstance(node_map, Mapping):
                continue
            for node_id, val in node_map.items():
                uz = _safe_float(val.get("Uz")) if isinstance(val, Mapping) else _safe_float(val)
                if uz is not None:
                    jd_by_case[str(case_name)][str(node_id)] = uz

    # Global tributary area across ALL spring-assigned area objects (horizontal + sloped).
    global_support_area: dict[str, float] = defaultdict(float)
    bad_spring_area_uids: set[str] = set()
    for a in assigns:
        if (a["Label"], a["Story"]) not in spring_assigns:
            continue
        uid = a["UniqueName"]
        for ns in cells_by_obj.get(uid, {}).values():
            if any(n not in xyz for n in ns):
                bad_spring_area_uids.add(uid)
                continue
            try:
                cas = cell_corner_areas_3d([xyz[n] for n in ns])
            except ValueError:
                bad_spring_area_uids.add(uid)
                continue
            for n, ca in zip(ns, cas):
                global_support_area[n] += ca

    # Classify and evaluate contact pressure (V34) per mat panel.
    panel_rows: list[dict[str, Any]] = []
    evaluated_mat_uids: set[str] = set()
    mat_info: dict[str, dict[str, Any]] = {}
    service_jr = jr_by_case.get(service_case, {})
    ultimate_jr = jr_by_case.get(ultimate_case, {})
    service_jd = jd_by_case.get(service_case, {})

    serv_q_all: list[tuple[float, str, str, str]] = []
    ult_q_all: list[tuple[float, str, str, str]] = []
    serv_tension_nodes: set[str] = set()
    ult_tension_nodes: set[str] = set()
    total_evaluated_area_m2 = 0.0
    total_service_fz_kn = 0.0
    total_ultimate_fz_kn = 0.0
    crosscheck_nodes: dict[str, float] = {}  # node_id -> vertical stiffness k_s (kN/m³)
    hold_panel_counts: Counter[str] = Counter()
    panel_rows: list[dict[str, Any]] = []
    compression_only_uplift_panels: list[str] = []

    for m in mats:
        uid = m["UniqueName"]
        label = m["Label"]
        story = m["Story"]
        sect = m["SectProp"]
        prop = props[sect]
        thick_m = _safe_float(prop.get("Thickness")) or 0.0
        material = str(prop.get("Material") or "")
        cs = cells_by_obj.get(uid, {})
        nodes = {n for ns in cs.values() for n in ns}
        zs = [xyz[n][2] for n in nodes if n in xyz]
        is_horiz = bool(cs and len(zs) == len(nodes) and (max(zs) - min(zs) <= _HORIZ_Z_TOL))
        z0 = round(zs[0], 4) if is_horiz else None

        spring_prop = spring_assigns.get((label, story))
        spring_def = spring_props.get(spring_prop) if spring_prop else None
        k_s = float(spring_def["stiffness_kn_m3"]) if spring_def else None

        mat_info[uid] = {
            "uid": uid,
            "label": label,
            "story": story,
            "sect_prop": sect,
            "material": material,
            "thickness_m": thick_m,
            "is_horizontal": is_horiz,
            "z_m": z0,
            "spring_prop": spring_prop,
            "stiffness_kn_m3": k_s,
            "cells": cs,
            "nodes": nodes,
        }

        if not cs:
            status = "HOLD_MISSING_MAT_MESH"
            hold_panel_counts[status] += 1
            panel_rows.append({"uid": uid, "label": label, "story": story, "sect_prop": sect, "status": status})
            continue
        if not is_horiz:
            status = "HOLD_SLOPED_MAT_PANEL"
            hold_panel_counts[status] += 1
            panel_rows.append({"uid": uid, "label": label, "story": story, "sect_prop": sect, "status": status})
            continue
        if not spring_def or k_s is None:
            status = "HOLD_NO_VERTICAL_SPRING"
            hold_panel_counts[status] += 1
            panel_rows.append({"uid": uid, "label": label, "story": story, "sect_prop": sect, "status": status})
            continue
        if uid in bad_spring_area_uids:
            status = "HOLD_DEGENERATE_MAT_CELL"
            hold_panel_counts[status] += 1
            panel_rows.append({"uid": uid, "label": label, "story": story, "sect_prop": sect, "status": status})
            continue
        missing_nodes = [n for n in nodes if n not in service_jr or n not in ultimate_jr or global_support_area.get(n, 0.0) <= 0.0]
        if missing_nodes:
            status = "HOLD_MISSING_JOINT_REACTIONS"
            hold_panel_counts[status] += 1
            panel_rows.append({
                "uid": uid, "label": label, "story": story, "sect_prop": sect,
                "status": status, "missing_node_count": len(missing_nodes),
            })
            continue

        node_area_in_panel: dict[str, float] = defaultdict(float)
        for ns in cs.values():
            for n, ca in zip(ns, corner_areas([xyz[x] for x in ns])):
                node_area_in_panel[n] += ca

        panel_area = fsum(node_area_in_panel.values())
        serv_vals: list[tuple[float, str]] = []
        ult_vals: list[tuple[float, str]] = []
        panel_serv_fz = 0.0
        panel_ult_fz = 0.0
        panel_serv_tension = 0
        panel_ult_tension = 0
        for n, na in node_area_in_panel.items():
            a_glob = global_support_area[n]
            qs = service_jr[n] / a_glob
            qu = ultimate_jr[n] / a_glob
            serv_vals.append((qs, n))
            ult_vals.append((qu, n))
            serv_q_all.append((qs, label, n, uid))
            ult_q_all.append((qu, label, n, uid))
            panel_serv_fz += qs * na
            panel_ult_fz += qu * na
            if qs < 0.0:
                panel_serv_tension += 1
                serv_tension_nodes.add(n)
            if qu < 0.0:
                panel_ult_tension += 1
                ult_tension_nodes.add(n)
            if n in service_jd:
                crosscheck_nodes[n] = k_s

        nonlinear_u3 = str(spring_def.get("nonlinear_u3") or "").strip()
        is_comp_only = nonlinear_u3.casefold() == "compression only"
        panel_comp_only_uplift = bool(is_comp_only and (panel_serv_tension > 0 or panel_ult_tension > 0))
        if panel_comp_only_uplift:
            compression_only_uplift_panels.append(uid)
        evaluated_mat_uids.add(uid)
        total_evaluated_area_m2 += panel_area
        total_service_fz_kn += panel_serv_fz
        total_ultimate_fz_kn += panel_ult_fz
        panel_rows.append({
            "uid": uid,
            "label": label,
            "story": story,
            "sect_prop": sect,
            "z_m": z0,
            "thickness_m": thick_m,
            "spring_prop": spring_prop,
            "stiffness_kn_m3": k_s,
            "nonlinear_u3": nonlinear_u3 or None,
            "compression_only_linear_uplift": panel_comp_only_uplift,
            "area_m2": panel_area,
            "node_count": len(node_area_in_panel),
            "service_qmin_kpa": min(serv_vals)[0],
            "service_qmax_kpa": max(serv_vals)[0],
            "service_fz_kn": panel_serv_fz,
            "service_tension_nodes": panel_serv_tension,
            "ultimate_qmin_kpa": min(ult_vals)[0],
            "ultimate_qmax_kpa": max(ult_vals)[0],
            "ultimate_fz_kn": panel_ult_fz,
            "ultimate_tension_nodes": panel_ult_tension,
            "status": "EVALUATED",
        })

    # Independent elastic displacement cross-check (-K_s * Uz vs FZ / A_trib).
    xc_checked = 0
    xc_within = 0
    xc_max_rel = 0.0
    xc_outliers: list[dict[str, Any]] = []
    for n, k_s in sorted(crosscheck_nodes.items()):
        uz = service_jd[n]
        a_glob = global_support_area[n]
        p_elastic = -k_s * finite(uz, "Uz")
        q_react = finite(service_jr[n], "FZ") / a_glob
        rel = abs(p_elastic - q_react) / max(abs(q_react), 1e-6)
        xc_checked += 1
        if rel <= _CROSSCHECK_REL_TOL:
            xc_within += 1
        else:
            xc_outliers.append({
                "node": n,
                "p_elastic_kpa": p_elastic,
                "q_reaction_kpa": q_react,
                "relative_diff": rel,
            })
        xc_max_rel = max(xc_max_rel, rel)
    if xc_checked == 0:
        xc_status = "NO_DISPLACEMENT_OVERLAP"
    elif xc_outliers:
        xc_status = "DISCREPANCY_DETECTED"
    else:
        xc_status = "CONSISTENT"

    # Bearing capacity comparison (strictly opt-in; never invent a soil bearing limit).
    bearing_limit_kpa, bearing_source = _resolve_bearing_limit_kpa(source)
    serv_qmin = min(serv_q_all)[0] if serv_q_all else None
    serv_qmax_entry = max(serv_q_all) if serv_q_all else None
    serv_qmax = serv_qmax_entry[0] if serv_qmax_entry else None
    ult_qmin = min(ult_q_all)[0] if ult_q_all else None
    ult_qmax_entry = max(ult_q_all) if ult_q_all else None
    ult_qmax = ult_qmax_entry[0] if ult_qmax_entry else None
    if bearing_limit_kpa is None:
        bearing_util = None
        bearing_status = "HOLD_BEARING_LIMIT_NOT_DECLARED"
    elif serv_qmax is None:
        bearing_util = None
        bearing_status = "HOLD_MAT_CONTACT_NOT_EVALUATED"
    else:
        bearing_util = serv_qmax / bearing_limit_kpa
        bearing_status = "EXCEEDANCE" if bearing_util > 1.0 else "WITHIN_LIMIT"

    evaluated_panels = [r for r in panel_rows if r["status"] == "EVALUATED"]
    top_contact_panels = sorted(evaluated_panels, key=lambda r: -(r["service_qmax_kpa"]))[:15]
    held_panel_count = len(panel_rows) - len(evaluated_panels)
    comp_only_uplift_detected = bool(compression_only_uplift_panels)
    contact_status = (
        "EXCEEDANCE" if bearing_status == "EXCEEDANCE"
        else "HOLD_COMPRESSION_ONLY_LINEAR_UPLIFT" if comp_only_uplift_detected
        else "EVALUATED_WITH_HOLDS" if (evaluated_panels and (held_panel_count > 0 or bearing_status != "WITHIN_LIMIT" or xc_status == "DISCREPANCY_DETECTED"))
        else "WITHIN_LIMIT" if (evaluated_panels and held_panel_count == 0 and bearing_status == "WITHIN_LIMIT" and xc_status != "DISCREPANCY_DETECTED")
        else "HOLD_MAT_CONTACT_NOT_EVALUATED"
    )
    contact_pressure = {
        "status": contact_status,
        "compression_only_linear_uplift_detected": comp_only_uplift_detected,
        "compression_only_linear_uplift_panel_count": len(compression_only_uplift_panels),
        "compression_only_linear_uplift_panel_uids": compression_only_uplift_panels[:50],
        "source_units": f"{unit_scales['force_unit']},{unit_scales['length_unit']}",
        "service_case": service_case,
        "ultimate_case": ultimate_case,
        "total_panel_count": len(mats),
        "evaluated_panel_count": len(evaluated_panels),
        "held_panel_count": held_panel_count,
        "hold_reason_counts": dict(hold_panel_counts),
        "total_evaluated_area_m2": total_evaluated_area_m2,
        "service_fz_total_kn": total_service_fz_kn,
        "service_qmin_kpa": serv_qmin,
        "service_qmax_kpa": serv_qmax,
        "service_qmax_location": f"{serv_qmax_entry[1]}/{serv_qmax_entry[2]}" if serv_qmax_entry else None,
        "service_tension_node_count": len(serv_tension_nodes),
        "ultimate_fz_total_kn": total_ultimate_fz_kn,
        "ultimate_qmin_kpa": ult_qmin,
        "ultimate_qmax_kpa": ult_qmax,
        "ultimate_qmax_location": f"{ult_qmax_entry[1]}/{ult_qmax_entry[2]}" if ult_qmax_entry else None,
        "ultimate_tension_node_count": len(ult_tension_nodes),
        "bearing_limit_kpa": bearing_limit_kpa,
        "bearing_limit_source": bearing_source,
        "bearing_utilization": bearing_util,
        "bearing_status": bearing_status,
        "elastic_displacement_crosscheck": {
            "status": xc_status,
            "tolerance_relative": _CROSSCHECK_REL_TOL,
            "checked_nodes": xc_checked,
            "within_tolerance_count": xc_within,
            "max_relative_diff": xc_max_rel if xc_checked > 0 else None,
            "outlier_count": len(xc_outliers),
            "outliers": xc_outliers[:10],
        },
        "top_panels": top_contact_panels,
        "panels": panel_rows,
    }

    # --- Multi-panel coplanar mat column gravity punching (V35/V36, TS 500 §8.3) ---
    group_cells: dict[tuple[float, float], dict[str, list[str]]] = defaultdict(dict)
    group_meta: dict[tuple[float, float], dict[str, Any]] = {}
    for uid in sorted(evaluated_mat_uids):
        info = mat_info[uid]
        z0 = info["z_m"]
        th = round(float(info["thickness_m"]), 4)
        gk = (z0, th)
        group_meta.setdefault(gk, {
            "z_m": z0,
            "thickness_m": th,
            "material": info["material"],
            "sect_prop": info["sect_prop"],
            "uids": [],
        })
        group_meta[gk]["uids"].append(uid)
        for eid, ns in info["cells"].items():
            group_cells[gk][f"{uid}:{eid}"] = ns

    group_boundary_edges: dict[tuple[float, float], set[tuple[str, str]]] = {}
    z_boundary_edge_counts: dict[float, Counter[tuple[str, str]]] = defaultdict(Counter)
    for gk, gcells in group_cells.items():
        ec = Counter(
            tuple(sorted((a, b)))
            for ns in gcells.values()
            for a, b in zip(ns, ns[1:] + ns[:1])
        )
        b_edges = {e for e, cnt in ec.items() if cnt == 1}
        group_boundary_edges[gk] = b_edges
        for e in b_edges:
            z_boundary_edge_counts[gk[0]][e] += 1

    # Structural topology lookups for punching isolation checks.
    frame_elements = _safe_records(r10, "Objects and Elements - Frames", "ObjName ElmName ElmJtI ElmJtJ")
    conn_frames: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for el in frame_elements:
        conn_frames[el["ElmJtI"]].append(el)
        conn_frames[el["ElmJtJ"]].append(el)

    att_areas: dict[str, set[str]] = defaultdict(set)
    for a in areas:
        for i in range(1, 5):
            v = a.get(f"ElmJt{i}")
            if v not in (None, "", "None"):
                att_areas[v].add(a["ObjName"])

    all_mat_uids = set(mat_info)
    support_nodes: set[str] = {
        n
        for n in global_support_area
        if conn_frames.get(n) or (att_areas.get(n, set()) - all_mat_uids)
    }

    inserts = _index(_safe_records(r10, FRAME_INSERTION, "UniqueName CardinalPt"), "UniqueName") if FRAME_INSERTION in r10 else {}
    offsets = _index(_safe_records(r10, "Frame Assignments - End Length Offsets", "UniqueName OffsetI OffsetJ"), "UniqueName") if "Frame Assignments - End Length Offsets" in r10 else {}
    mat_inserts = _index(_safe_records(r10, AREA_INSERTION, "UniqueName CardinalPt Transform"), "UniqueName") if AREA_INSERTION in r10 else {}

    frames_catalog = build_frame_catalog(source)[0] if "Objects and Elements - Frames" in r10 else {}
    force_source = (source.get("column_axial") or {}).get("force_source")
    rebar_policy = mat_inputs.get("mat_rebar_policy")

    punch_rows: list[dict[str, Any]] = []
    punch_holds: Counter[str] = Counter()
    branch_counts: dict[str, int] = {"INTERIOR": 0, "EDGE": 0, "CORNER": 0}
    punch_eval = 0
    punch_ok = 0
    punch_exc = 0

    for fuid in sorted(frames_catalog, key=lambda k: (0, int(k)) if str(k).isdigit() else (1, str(k))):
        frame = frames_catalog[fuid]
        if frame.get("type") != "Column":
            continue
        for end in ("i", "j"):
            node = frame["point_" + end]
            touching_mats = sorted(att_areas.get(node, set()) & all_mat_uids)
            if not touching_mats:
                continue
            primary_mat = mat_info[touching_mats[0]]
            forces_global, forces_local = _column_end_forces_at_i(
                frame, end, conn_frames.get(node, ()), force_source, ultimate_case
            )
            row: dict[str, Any] = {
                "key": f"{fuid}/{end}/{node}",
                "column_id": fuid,
                "label": frame.get("label"),
                "end": end.upper(),
                "node": node,
                "mat_uids": touching_mats,
                "mat_labels": sorted({mat_info[mid]["label"] for mid in touching_mats}),
                "case": ultimate_case,
                "forces_global_n_mx_my": forces_global,
                "fa_kn": None,
                "vpd_kn": None,
                "vpr_kn": None,
                "gamma": None,
                "ratio": None,
                "d_m": None,
                "up_m": None,
                "fctd_mpa": None,
                "status": "HOLD",
                "reason": None,
            }

            # 1. Sloped mat interface
            if any(not mat_info[mid]["is_horizontal"] for mid in touching_mats):
                row["reason"] = "HOLD_SLOPED_MAT_INTERFACE"
                punch_holds[row["reason"]] += 1
                punch_rows.append(row)
                continue
            # 2. Unevaluated horizontal mat panel
            if any(mid not in evaluated_mat_uids for mid in touching_mats):
                row["reason"] = "HOLD_MAT_PANEL_NOT_EVALUATED"
                punch_holds[row["reason"]] += 1
                punch_rows.append(row)
                continue
            # 3. Thickness or elevation step across touching mats
            gks = {(mat_info[mid]["z_m"], round(float(mat_info[mid]["thickness_m"]), 4)) for mid in touching_mats}
            if len(gks) != 1:
                row["reason"] = "HOLD_MAT_THICKNESS_OR_ELEVATION_STEP"
                punch_holds[row["reason"]] += 1
                punch_rows.append(row)
                continue
            gk = next(iter(gks))
            z0, h_m = gk
            # 4. Coupled with non-mat areas (walls/slabs) or other frame elements (tie beams/columns)
            non_mat_areas = sorted(att_areas.get(node, set()) - all_mat_uids)
            other_frames = [el["ObjName"] for el in conn_frames.get(node, ()) if el["ObjName"] != fuid]
            if non_mat_areas or other_frames:
                row["reason"] = "HOLD_COUPLED_NODE_LOAD_TRANSFER_REQUIRED"
                punch_holds[row["reason"]] += 1
                row["adjacent_non_mat_areas"] = non_mat_areas
                row["other_frame_ids"] = sorted(set(other_frames))
                punch_rows.append(row)
                continue
            # 5. Insertion / offset / upright checks
            col_ins = inserts.get(fuid, {})
            off_val = _safe_float(offsets.get(fuid, {}).get("Offset" + end.upper()))
            bad_col_offset = (
                col_ins.get("CardinalPt") not in ("10 (Centroid)", "5 (Middle Center)")
                or any((_safe_float(col_ins.get(k)) or 0.0) != 0.0 for k in ("XI", "YI", "ZI"))
                or (off_val is not None and off_val != 0.0)
            )
            bad_mat_ins = any(
                mat_inserts.get(mid, {}).get("CardinalPt") not in ("Top", "Middle")
                or mat_inserts.get(mid, {}).get("Transform") != "No"
                or any((_safe_float(mat_inserts.get(mid, {}).get(k)) or 0.0) != 0.0 for k in ("Offset1", "Offset2", "Offset3"))
                for mid in touching_mats
            )
            axes_g = frame.get("axes_global") or ()
            if len(axes_g) != 3 or tuple(axes_g[0]) != (0, 0, 1) or bad_col_offset or bad_mat_ins:
                row["reason"] = "HOLD_UNSUPPORTED_OFFSET_OR_INSERTION"
                punch_holds[row["reason"]] += 1
                punch_rows.append(row)
                continue
            axes_xy = [ax[:2] for ax in axes_g[1:]]
            if not all(isclose_unit := abs(hypot(*ax) - 1.0) <= 1e-8 for ax in axes_xy):
                row["reason"] = "HOLD_UNSUPPORTED_OFFSET_OR_INSERTION"
                punch_holds[row["reason"]] += 1
                punch_rows.append(row)
                continue
            # 6. Column forces check
            if forces_global is None or forces_local is None or forces_global[0] <= 0.0:
                row["reason"] = "HOLD_MISSING_COLUMN_ULTIMATE_FORCES"
                punch_holds[row["reason"]] += 1
                punch_rows.append(row)
                continue
            dims = frame.get("dims")
            if dims is None:
                row["reason"] = "HOLD_MISSING_COLUMN_DIMENSIONS"
                punch_holds[row["reason"]] += 1
                punch_rows.append(row)
                continue
            bx = dims.local2_extent_mm / 1000.0
            by = dims.local3_extent_mm / 1000.0
            layout = _resolve_mat_rebar_layout(rebar_policy, mat_uid=touching_mats[0], sect_prop=primary_mat["sect_prop"])
            cover_mm, phi_mm, spacing_mm = float(layout["cover_mm"]), float(layout["phi_mm"]), float(layout["spacing_mm"])
            if h_m * 1000.0 <= 2.0 * (cover_mm + 2.0 * phi_mm) or spacing_mm <= phi_mm:
                row["reason"] = "HOLD_INVALID_MAT_REBAR_GEOMETRY"
                punch_holds[row["reason"]] += 1
                punch_rows.append(row)
                continue
            d_m = h_m - (cover_mm + phi_mm) / 1000.0
            row["d_m"] = d_m
            row["h_m"] = h_m
            row["mat_layout"] = layout

            # 7. Critical perimeter against merged coplanar equal-thickness boundary
            b_edges = group_boundary_edges[gk]
            segs = [
                (
                    xyz[a][:2],
                    xyz[b][:2],
                    "interface" if z_boundary_edge_counts[z0][(a, b)] > 1 else "free",
                )
                for a, b in sorted(b_edges)
            ]
            origin = xyz[node]
            lsegs = [(local_xy(a, origin, axes_xy), local_xy(b, origin, axes_xy), kind) for a, b, kind in segs]
            cand, perim_err = critical_perimeter(bx, by, d_m, lsegs)
            if perim_err or cand is None:
                row["reason"] = "HOLD_PERIMETER_GEOMETRY_REDUCED"
                row["perimeter_detail"] = perim_err
                punch_holds[row["reason"]] += 1
                punch_rows.append(row)
                continue
            row["up_m"] = cand["up_m"]
            # 8. Open perimeter (edge/corner) eccentricity check
            open_sides = list(cand.get("open_sides") or ())
            if len(open_sides) >= 3:
                row["reason"] = "HOLD_OPEN_PERIMETER_ECCENTRICITY_REQUIRED"
                row["open_sides"] = open_sides
                punch_holds[row["reason"]] += 1
                punch_rows.append(row)
                continue
            perim_branch = "INTERIOR" if not open_sides else ("EDGE" if len(open_sides) == 1 else "CORNER")
            row["perimeter_branch"] = perim_branch
            row["open_sides"] = open_sides
            # 9. Other support inside critical perimeter box
            x0, x1, y0, y1 = cand["box"]
            other_inside = []
            for snode in support_nodes:
                if snode == node or snode not in xyz:
                    continue
                if abs(xyz[snode][2] - z0) > _HORIZ_Z_TOL:
                    continue
                sx, sy = local_xy(xyz[snode], origin, axes_xy)
                if x0 - 1e-7 <= sx <= x1 + 1e-7 and y0 - 1e-7 <= sy <= y1 + 1e-7:
                    other_inside.append(snode)
            if other_inside:
                row["reason"] = "HOLD_OTHER_SUPPORT_INSIDE_PERIMETER"
                row["other_supports"] = sorted(other_inside)
                punch_holds[row["reason"]] += 1
                punch_rows.append(row)
                continue

            mat_fck = fck_by_mat.get(primary_mat["material"])
            if mat_fck is None or mat_fck <= 0.0:
                row["reason"] = "HOLD_MISSING_CONCRETE_FCK"
                punch_holds[row["reason"]] += 1
                punch_rows.append(row)
                continue
            fctd_mpa = 0.35 * sqrt(mat_fck) / gamma_c
            row["fctd_mpa"] = fctd_mpa

            ox, oy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
            local_cells: dict[str, list[tuple[float, float, float]]] = {}
            missing_cell_jr = False
            for cname, cnodes in group_cells[gk].items():
                pts = [local_xy(xyz[cn], origin, axes_xy) for cn in cnodes]
                if (
                    max(pt[0] for pt in pts) <= x0
                    or min(pt[0] for pt in pts) >= x1
                    or max(pt[1] for pt in pts) <= y0
                    or min(pt[1] for pt in pts) >= y1
                ):
                    continue
                if any(cn not in ultimate_jr or global_support_area.get(cn, 0.0) <= 0.0 for cn in cnodes):
                    missing_cell_jr = True
                    break
                local_cells[cname] = [
                    (pt[0] - ox, pt[1] - oy, ultimate_jr[cn] / global_support_area[cn])
                    for pt, cn in zip(pts, cnodes)
                ]
            if missing_cell_jr or not local_cells:
                row["reason"] = "HOLD_MISSING_JOINT_REACTIONS"
                punch_holds[row["reason"]] += 1
                punch_rows.append(row)
                continue
            try:
                _pieces, soil = enclosed_soil(local_cells, (x1 - x0) / 2.0, (y1 - y0) / 2.0)
            except ValueError as exc:
                row["reason"] = "HOLD_SOIL_INTEGRATION_ERROR"
                row["detail"] = str(exc)
                punch_holds[row["reason"]] += 1
                punch_rows.append(row)
                continue
            fa_kn = float(soil[0])
            n_kn, ml2, ml3 = forces_local
            vpd_kn = n_kn - fa_kn
            row["fa_kn"] = fa_kn
            row["vpd_kn"] = vpd_kn
            if vpd_kn < 0.0:
                row["reason"] = "HOLD_UPWARD_NET_PUNCHING"
                punch_holds[row["reason"]] += 1
                punch_rows.append(row)
                continue
            if open_sides:
                check = ts500_open_perimeter_punching(
                    n_kn, ml2, ml3, cand["box"], open_sides, d_m, cand["up_m"], fctd_mpa, vpd_kn
                )
                row["perimeter_centroid_m"] = check["perimeter_centroid_m"]
                row["punching_basis"] = check["basis"]
            else:
                check = ts500_interior_force(n_kn, ml2, ml3, x1 - x0, y1 - y0, d_m, cand["up_m"], fctd_mpa, vpd_kn)
            branch_counts[perim_branch] = branch_counts.get(perim_branch, 0) + 1
            row.update({
                "vpr_kn": check["vpr_kn"],
                "gamma": check["gamma"],
                "ratio": check["ratio"],
                "within_limit": check["within_limit"],
                "status": "WITHIN_LIMIT" if check["within_limit"] else "EXCEEDANCE",
                "reason": None,
            })
            punch_eval += 1
            if check["within_limit"]:
                punch_ok += 1
            else:
                punch_exc += 1
            punch_rows.append(row)

    # Seismic punching evaluation (explicit disclosure when omitted)
    raw_seis_cases = mat_inputs.get("seismic_punching_cases")
    seis_cases = [str(c).strip() for c in raw_seis_cases if str(c).strip()] if isinstance(raw_seis_cases, Sequence) and not isinstance(raw_seis_cases, (str, bytes)) else []
    if not seis_cases:
        seismic_punching: dict[str, Any] = {
            "evaluated": False,
            "status": "HOLD_SEISMIC_PUNCHING_CASE_REQUIRED",
            "cases": [],
            "reason": "Static gravity ultimate punching evaluated; seismic punching cases not supplied",
        }
    else:
        sp_eval = 0
        sp_exc = 0
        sp_max_ratio: float | None = None
        for sc in seis_cases:
            for pr in punch_rows:
                if pr.get("status") not in ("WITHIN_LIMIT", "EXCEEDANCE"):
                    continue
                fuid = pr["column_id"]
                end_l = str(pr.get("end") or "I").lower()
                frame = frames_catalog.get(fuid)
                if not frame:
                    continue
                fg, fl = _column_end_forces_at_end(frame, end_l, conn_frames.get(pr["node"], ()), force_source, sc)
                if fg is None or fl is None or fg[0] <= 0.0:
                    continue
                fa_val = float(pr.get("fa_kn") or 0.0)
                vpd_s = fg[0] - fa_val
                if vpd_s < 0.0 or not pr.get("vpr_kn"):
                    continue
                r_s = vpd_s / float(pr["vpr_kn"])
                sp_eval += 1
                if r_s > 1.0:
                    sp_exc += 1
                sp_max_ratio = r_s if sp_max_ratio is None else max(sp_max_ratio, r_s)
        seismic_punching = {
            "evaluated": sp_eval > 0,
            "status": (
                "EXCEEDANCE" if sp_exc > 0
                else "WITHIN_LIMIT" if sp_eval > 0
                else "HOLD_SEISMIC_PUNCHING_FORCES_UNAVAILABLE"
            ),
            "cases": seis_cases,
            "evaluated_count": sp_eval,
            "exceedance_count": sp_exc,
            "max_ratio": sp_max_ratio,
        }

    flexure_result = evaluate_mat_flexure_wood_armer(
        mat_inputs.get("shell_moments"),
        mat_info=mat_info,
        fck_by_mat=fck_by_mat,
        gamma_c=gamma_c,
        fyk_mpa=float(_safe_float(mat_inputs.get("fyk_mpa")) or 420.0),
        rebar_policy=rebar_policy,
    )

    # V33 equilibrium summary: only compare single-node JointReact FZ against column N
    # for directly UZ-restrained base joints; keep distributed Winkler mat springs separate.
    raw_restraints = mat_inputs.get("joint_restraints")
    restraint_table_captured = isinstance(raw_restraints, Sequence) and not isinstance(raw_restraints, (str, bytes))
    uz_restrained_nodes: set[str] = set()
    if restraint_table_captured:
        for jr_item in raw_restraints:
            if not isinstance(jr_item, Mapping):
                continue
            if jr_item.get("uz") is True or (
                isinstance(jr_item.get("UZ"), str) and jr_item["UZ"].strip().casefold() in ("yes", "true", "1", "y")
            ):
                jid = str(jr_item.get("joint_id") or jr_item.get("UniqueName") or jr_item.get("Joint") or "").strip()
                if jid:
                    uz_restrained_nodes.add(jid)
    direct_v33_cols: list[dict[str, Any]] = []
    for pr in punch_rows:
        node = str(pr.get("node") or "").strip()
        fg = pr.get("forces_global_n_mx_my")
        if node in uz_restrained_nodes and isinstance(fg, (list, tuple)) and fg and _safe_float(fg[0]) is not None:
            direct_v33_cols.append({
                "column_id": pr.get("column_id"),
                "node": node,
                "case": ultimate_case,
                "n_compression_kn": float(fg[0]),
            })
    if direct_v33_cols:
        from .raft_joint_transfer import check_v33_column_joint_reaction_equilibrium

        jr_pair_map = {(str(n).strip(), ultimate_case): float(fz) for n, fz in ultimate_jr.items()}
        v33_equilibrium = check_v33_column_joint_reaction_equilibrium(direct_v33_cols, jr_pair_map)
        v33_equilibrium["restraint_table_captured"] = True
    else:
        v33_equilibrium = {
            "schema": "tbdy.next.v33-joint-reaction-equilibrium.v1",
            "status": (
                "NOT_APPLICABLE_DISTRIBUTED_MAT_SPRINGS"
                if restraint_table_captured
                else "HOLD_MISSING_DIRECT_JOINTREACT"
            ),
            "restraint_table_captured": restraint_table_captured,
            "global_joint_react_fz_kn": float(sum(ultimate_jr.values())),
            "formal_compliance": "NOT_PROVEN",
            "engineering_release": "NOT_READY",
        }

    punch_held = len(punch_rows) - punch_eval
    punch_status = (
        "EXCEEDANCE" if (punch_exc > 0 or seismic_punching.get("exceedance_count", 0) > 0)
        else "EVALUATED_WITH_HOLDS" if (punch_eval > 0 and punch_held > 0)
        else "WITHIN_LIMIT" if (punch_eval > 0 and punch_held == 0)
        else "HOLD_ALL_INTERFACES_HELD" if punch_rows
        else "NOT_APPLICABLE_NO_COLUMN_MAT_INTERFACES"
    )
    punching = {
        "status": punch_status,
        "case": ultimate_case,
        "gamma_c": gamma_c,
        "gamma_c_source": gamma_c_source,
        "total_interfaces": len(punch_rows),
        "evaluated_count": punch_eval,
        "within_limit_count": punch_ok,
        "exceedance_count": punch_exc,
        "held_count": punch_held,
        "branch_counts": branch_counts,
        "seismic_punching": seismic_punching,
        "hold_reason_counts": dict(punch_holds),
        "rows": punch_rows,
    }

    if (
        bearing_status == "EXCEEDANCE"
        or punch_exc > 0
        or seismic_punching.get("exceedance_count", 0) > 0
        or flexure_result.get("exceedance_count", 0) > 0
        or xc_status == "DISCREPANCY_DETECTED"
        or v33_equilibrium.get("discrepancy_count", 0) > 0
    ):
        top_status = "EXCEEDANCE_DETECTED"
    elif evaluated_panels and (held_panel_count > 0 or bearing_status != "WITHIN_LIMIT" or punch_held > 0 or comp_only_uplift_detected):
        top_status = "EVALUATED_WITH_HOLDS"
    elif evaluated_panels and held_panel_count == 0 and bearing_status == "WITHIN_LIMIT" and punch_held == 0 and punch_exc == 0:
        top_status = "EVALUATED_WITHIN_LIMIT"
    else:
        top_status = "HOLD_MAT_EVALUATION_INCOMPLETE"

    return {
        "schema": SCHEMA,
        "status": top_status,
        "total_mat_panels": len(mats),
        "horizontal_mat_panels": horiz_count,
        "sloped_mat_panels": sloped_count,
        "contact_pressure": contact_pressure,
        "punching": punching,
        "flexure": flexure_result,
        "v33_equilibrium": v33_equilibrium,
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }
