"""Deterministic binding of sealed Phase 2 supplemental ETABS captures."""

from __future__ import annotations

import math
import re
from collections import defaultdict
from fractions import Fraction
from hashlib import sha256
from typing import Any, Iterable, Mapping

from ..etabs_geometry import FLOOR_CONNECTIVITY
from ..etabs_source_gateway_windows import SourceError, seal, verify
from .analysis_archive import _archive_bytes
from .column_clear_length import _floor_at_joint, _group, _index, _records
from .floor_openings import _declared_openings, _edges
from .slab_flexure import wood_armer_moments
from ..case_roles import REFERENCE_FAMILY_CASE_ROLES, resolve_case_roles
from ..model_profile import load_model_profile, resolve_model_profile

_TEMPLATE_PROFILE = load_model_profile("YENI_TEMPLATE_V1")
SCHEMA = "tbdy.next.phase2-sls-shell-inputs.v1"
FLOOR_OPENING_PLAN_SCHEMA = "tbdy.next.floor-opening-plan.v1"
DEAD_CASES = frozenset(_TEMPLATE_PROFILE["dead_load_patterns"])
LIVE_CASE = REFERENCE_FAMILY_CASE_ROLES["live_load_pattern"]
SLS_COMBO = _TEMPLATE_PROFILE["case_roles"]["gravity_service_combination"]
ULS_COMBO = _TEMPLATE_PROFILE["case_roles"]["gravity_ultimate_combination"]
DEFAULT_FCK_MPA = 35.0
DEFAULT_FYK_MPA = 420.0
DEFAULT_ES_MPA = 200000.0


def _field(row: Mapping[str, Any], names: Iterable[str], default: Any = None) -> Any:
    for name in names:
        if name in row and row[name] is not None:
            return row[name]
    return default


def _float(row: Mapping[str, Any], names: Iterable[str], default: float | None = None) -> float | None:
    value = _field(row, names)
    if value is None or value == "":
        return default
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def _rows(container: Mapping[str, Any] | None, table_name: str) -> list[Mapping[str, Any]]:
    if not isinstance(container, Mapping):
        return []
    table = container.get(table_name)
    if isinstance(table, (list, tuple)):
        return [row for row in table if isinstance(row, Mapping)]
    if isinstance(table, Mapping):
        for key in ("rows", "table", "data", "values"):
            rows = table.get(key)
            if isinstance(rows, (list, tuple)):
                return [row for row in rows if isinstance(row, Mapping)]
    return []


def _load_points(*containers: Mapping[str, Any] | None) -> dict[str, tuple[float, float, float]]:
    points: dict[str, tuple[float, float, float]] = {}
    for container in containers:
        for table_name in ("Point Object Connectivity", "POINT_CONNECTIVITY", "POINTS"):
            for row in _rows(container, table_name):
                uid = _field(row, ("UniqueName", "Unique Name", "Name", "UID"))
                x = _float(row, ("X", "XCoord", "X_m"), None)
                y = _float(row, ("Y", "YCoord", "Y_m"), None)
                z = _float(row, ("Z", "ZCoord", "Z_m"), None)
                if uid is not None and x is not None and y is not None and z is not None:
                    points[str(uid)] = (x, y, z)
    return points


def _edge_length_mm(ids: list[str], points: Mapping[str, tuple[float, float, float]]) -> float:
    valid = [uid for uid in ids if uid in points]
    if len(valid) < 2:
        return 0.0
    edges: list[float] = []
    for idx in range(len(valid) - 1):
        edges.append(math.dist(points[valid[idx]], points[valid[idx + 1]]) * 1000.0)
    if len(valid) >= 3:
        edges.append(math.dist(points[valid[-1]], points[valid[0]]) * 1000.0)
    return min((edge for edge in edges if edge > 0.0), default=0.0)


def _wall_object_uids(*containers: Mapping[str, Any] | None) -> set[str]:
    """Return UniqueName values belonging to vertical Wall Object Connectivity."""
    uids: set[str] = set()
    for container in containers:
        for table_name in ("Wall Object Connectivity", "WALL_CONNECTIVITY"):
            for row in _rows(container, table_name):
                uid = _field(row, ("UniqueName", "Unique Name", "Name"))
                if uid is not None and str(uid).strip():
                    uids.add(str(uid).strip())
    return uids


def _floor_polygon_points(shell_tables: Mapping[str, Any] | None) -> dict[str, list[str]]:
    """Aggregate multi-row ETABS Floor Object Connectivity ordered by Order."""
    grouped: dict[str, list[tuple[int, Mapping[str, Any]]]] = defaultdict(list)
    for row in _rows(shell_tables, "Floor Object Connectivity"):
        uid = _field(row, ("UniqueName", "Unique Name", "Name"))
        if uid is None or not str(uid).strip():
            continue
        raw_order = _field(row, ("Order",), None)
        try:
            order = int(raw_order) if raw_order not in (None, "", "None") else 0
        except (TypeError, ValueError):
            order = 0
        grouped[str(uid).strip()].append((order, row))
    polygons: dict[str, list[str]] = {}
    for uid, items in grouped.items():
        items.sort(key=lambda item: item[0])
        pts: list[str] = []
        for _order, row in items:
            for key in ("UniquePt1", "UniquePt2", "UniquePt3", "UniquePt4"):
                val = _field(row, (key,), None)
                if val is None:
                    continue
                pt_id = str(val).strip()
                if pt_id and pt_id != "None" and (not pts or pts[-1] != pt_id):
                    pts.append(pt_id)
        if pts:
            polygons[uid] = pts
    return polygons


def _panel_span_mm(ids: list[str], points: Mapping[str, tuple[float, float, float]]) -> float:
    """Short slab span in mm: exact edge length for <=4 vertices, bounding-box min for >4."""
    valid = [uid for uid in ids if uid in points]
    if len(valid) <= 4:
        return _edge_length_mm(ids, points)
    xs = [points[uid][0] for uid in valid]
    ys = [points[uid][1] for uid in valid]
    dx = (max(xs) - min(xs)) * 1000.0
    dy = (max(ys) - min(ys)) * 1000.0
    if dx > 0.0 and dy > 0.0:
        return min(dx, dy)
    if max(dx, dy) > 0.0:
        return max(dx, dy)
    return _edge_length_mm(ids, points)


def _build_diaphragm_transfer_inputs(
    *,
    parent_payload: Mapping[str, Any],
    shell_tables: Mapping[str, Any],
    eq_tables: Mapping[str, Any] | None,
    slab_props: Mapping[str, Mapping[str, Any]],
    fyd_mpa: float,
    d_overstrength: float = 2.5,
    diaphragm_rebar_map: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any] | None:
    if not isinstance(eq_tables, Mapping):
        return None
    sc_tbl = eq_tables.get("Section Cut Forces - Analysis")
    sc_rows = list(sc_tbl.get("rows") or []) if (isinstance(sc_tbl, Mapping) and sc_tbl.get("status") == "CAPTURED") else []

    roles = resolve_case_roles(parent_payload.get("case_roles"))
    cut_force: dict[tuple[str, str], tuple[float, float]] = {}
    for row in sc_rows:
        if not isinstance(row, Mapping):
            continue
        case = str(row.get("OutputCase", "")).strip()
        if case not in (roles["spectrum_case_x"], roles["spectrum_case_y"]):
            continue
        name = row.get("SectionCut") or row.get("Name") or row.get("Cut")
        if not name:
            continue
        try:
            f1 = abs(float(row.get("F1", 0.0)))
            f2 = abs(float(row.get("F2", 0.0)))
        except (TypeError, ValueError):
            continue
        cut_force[(str(name).strip(), case)] = (f1, f2)

    probe = (parent_payload.get("vs04_diaphragm_probe") or {}).get("diaphragm_tables") or {}
    dia_defs = _rows(shell_tables, "Diaphragm Definitions") or _rows(probe, "Diaphragm Definitions")
    area_a = _rows(shell_tables, "Area Assignments - Diaphragms") or _rows(probe, "Area Assignments - Diaphragms")
    joint_a = _rows(shell_tables, "Joint Assignments - Diaphragms") or _rows(probe, "Joint Assignments - Diaphragms")

    defined = {
        str(r.get("Name") or r.get("Diaphragm") or "").strip()
        for r in dia_defs
        if (r.get("Name") or r.get("Diaphragm"))
    }
    if not defined:
        return None

    pairs: set[tuple[str, str]] = set()
    for r in list(area_a) + list(joint_a):
        d = str(r.get("Diaphragm") or "").strip()
        s = str(r.get("Story") or "").strip()
        if d and s and d in defined:
            pairs.add((s, d))
    if not pairs:
        return None

    rebar_map = (
        diaphragm_rebar_map
        if isinstance(diaphragm_rebar_map, Mapping)
        else (
            parent_payload.get("diaphragm_collector_rebar")
            if isinstance(parent_payload.get("diaphragm_collector_rebar"), Mapping)
            else None
        )
    )

    interfaces: dict[str, Any] = {}
    for story, diaphragm in sorted(pairs):
        rebar = (
            (rebar_map.get(f"{story}:{diaphragm}") or rebar_map.get(diaphragm))
            if isinstance(rebar_map, Mapping)
            else None
        )
        asa_each = _float(rebar, ("asa_each_mm2",), None) if isinstance(rebar, Mapping) else None
        asb_val = _float(rebar, ("asb_mm2",), None) if isinstance(rebar, Mapping) else None
        rebar_ok = (
            asa_each is not None
            and asb_val is not None
            and asa_each >= 0.0
            and asb_val >= 0.0
            and (asa_each > 0.0 or asb_val > 0.0)
        )

        # Require compatible same-object/same-pier lower and upper cuts (never SC_DIAPH minus SC_STORY).
        lower_cut_name: str | None = None
        upper_cut_name: str | None = None
        if isinstance(rebar, Mapping):
            lc_raw = rebar.get("lower_cut_name")
            uc_raw = rebar.get("upper_cut_name")
            if isinstance(lc_raw, str) and lc_raw.strip() and isinstance(uc_raw, str) and uc_raw.strip():
                lower_cut_name = lc_raw.strip()
                upper_cut_name = uc_raw.strip()
        if lower_cut_name is None or upper_cut_name is None:
            cand_lower = f"SC_DIAPH_{story}_{diaphragm}_LOWER"
            cand_upper = f"SC_DIAPH_{story}_{diaphragm}_UPPER"
            if any(k[0] == cand_lower for k in cut_force) and any(k[0] == cand_upper for k in cut_force):
                lower_cut_name = cand_lower
                upper_cut_name = cand_upper

        gov: tuple[str, str, float, float, float] | None = None
        if rebar_ok and lower_cut_name and upper_cut_name and cut_force:
            for axis, case, idx in (("X", roles["spectrum_case_x"], 0), ("Y", roles["spectrum_case_y"], 1)):
                e_low = cut_force.get((lower_cut_name, case))
                e_up = cut_force.get((upper_cut_name, case))
                if e_low is None or e_up is None:
                    continue
                v_lower = e_low[idx]
                v_upper = e_up[idx]
                delta = abs(v_lower - v_upper)
                if gov is None or delta > gov[3]:
                    gov = (axis, case, v_lower, delta, v_upper)

        if gov is None:
            interfaces[f"{story}:{diaphragm}"] = {
                "interface_id": None,
                "direction": None,
                "load_state_id": None,
                "v_lower_kn": None,
                "v_upper_kn": None,
                "asa_each_mm2": None,
                "asb_mm2": None,
                "fyd_mpa": float(fyd_mpa),
                "status": "HOLD",
                "reason": "DIAPHRAGM_COMPATIBLE_PIER_CUTS_OR_COLLECTOR_REBAR_MISSING",
            }
            continue

        axis, case, v_lower, _delta, v_upper = gov
        mu_val = _float(rebar, ("mu",), 1.0) if isinstance(rebar, Mapping) else 1.0
        interfaces[f"{story}:{diaphragm}"] = {
            "interface_id": lower_cut_name,
            "upper_interface_id": upper_cut_name,
            "direction": axis,
            "load_state_id": case,
            "v_lower_kn": v_lower,
            "v_upper_kn": v_upper,
            "d_overstrength": float(d_overstrength),
            "already_d_amplified": bool(rebar.get("already_d_amplified", False)) if isinstance(rebar, Mapping) else False,
            "asa_each_mm2": float(asa_each),
            "asb_mm2": float(asb_val),
            "fyd_mpa": float(fyd_mpa),
            "mu": float(mu_val if mu_val is not None else 1.0),
            "asb_consumed_by_flexure": bool(rebar.get("asb_consumed_by_flexure", False)) if isinstance(rebar, Mapping) else False,
            "transfer_steel_role": "DECLARED_COLLECTOR_CHORD_STEEL",
        }

    if not interfaces:
        return None
    return {"interfaces": interfaces}


def _resolve_slab_rebar_override(
    slab_rebar_map: Mapping[str, Any] | None,
    *,
    uid: str,
    section_name: str | None,
) -> Mapping[str, Any] | None:
    """Resolve slab mesh override supporting flat {uid: ...} or structured by_uid/by_section/default."""
    if slab_rebar_map is None:
        return None
    if not isinstance(slab_rebar_map, Mapping):
        raise ValueError("SLAB_SELECTION_POLICY_INVALID")
    structured = any(key in slab_rebar_map for key in ("by_uid", "by_section", "default"))
    entry: Any = None
    if structured:
        by_uid = slab_rebar_map.get("by_uid")
        by_section = slab_rebar_map.get("by_section")
        if by_uid is not None and not isinstance(by_uid, Mapping):
            raise ValueError("SLAB_SELECTION_POLICY_INVALID")
        if by_section is not None and not isinstance(by_section, Mapping):
            raise ValueError("SLAB_SELECTION_POLICY_INVALID")
        if isinstance(by_uid, Mapping) and uid in by_uid:
            entry = by_uid[uid]
        elif section_name is not None and isinstance(by_section, Mapping) and section_name in by_section:
            entry = by_section[section_name]
        elif "default" in slab_rebar_map and slab_rebar_map["default"] is not None:
            entry = slab_rebar_map["default"]
        else:
            return None
        if not isinstance(entry, Mapping):
            raise ValueError("SLAB_SELECTION_POLICY_INVALID")
        phi = _float(entry, ("phi_mm",), None)
        spacing = _float(entry, ("s_mm",), None)
        if phi is None or phi <= 0.0 or spacing is None or spacing <= 0.0:
            raise ValueError("SLAB_SELECTION_POLICY_INVALID")
        return entry
    raw = slab_rebar_map.get(uid)
    if raw is None:
        return None
    if not isinstance(raw, Mapping):
        raise ValueError("SLAB_SELECTION_POLICY_INVALID")
    phi = _float(raw, ("phi_mm",), None)
    spacing = _float(raw, ("s_mm",), None)
    if phi is None or phi <= 0.0 or spacing is None or spacing <= 0.0:
        raise ValueError("SLAB_SELECTION_POLICY_INVALID")
    return raw


def _slab_section_map(parent_payload: Mapping[str, Any]) -> dict[str, str]:
    vs06 = (parent_payload.get("vs06_b1_geometry_source") or {}).get("table_reads") or {}
    r10 = ((parent_payload.get("column_axial") or {}).get("r10_source") or {}).get("table_reads") or {}
    rows = _rows(vs06, "Area Assignments - Section Properties") or _rows(r10, "Area Assignments - Section Properties")
    out: dict[str, str] = {}
    for row in rows:
        if _field(row, ("PropType", "PropertyType")) != "Slab":
            continue
        uid = _field(row, ("UniqueName", "Unique Name", "Name"))
        prop_name = _field(row, ("SectProp", "PropName", "Property", "SectionProperty", "SectionName"))
        if uid is not None and prop_name is not None:
            out[str(uid).strip()] = str(prop_name).strip()
    return out


def bind_phase2_sls_shell_inputs(
    parent_payload: Mapping[str, Any],
    parent_input_sha256: str,
    beam_sls_capture: Mapping[str, Any],
    shell_raft_capture: Mapping[str, Any],
    *,
    equivalent_static_capture: Mapping[str, Any] | None = None,
    d_overstrength: float = 2.5,
    fck_mpa: float = DEFAULT_FCK_MPA,
    fyk_mpa: float = DEFAULT_FYK_MPA,
    beam_rebar_map: Mapping[str, Mapping[str, Any]] | None = None,
    slab_rebar_map: Mapping[str, Mapping[str, Any]] | None = None,
    diaphragm_rebar_map: Mapping[str, Mapping[str, Any]] | None = None,
    partition_condition: str | None = None,
    environment_class: str | None = None,
) -> dict[str, Any]:
    """Bind sealed Phase 2 beam SLS and shell/diaphragm/raft captures into typed owner inputs."""
    verify(beam_sls_capture)
    verify(shell_raft_capture)

    if beam_sls_capture.get("parent_input_sha256") != parent_input_sha256:
        raise SourceError("SUPPLEMENTAL_PARENT_SHA256_MISMATCH")
    if shell_raft_capture.get("parent_input_sha256") != parent_input_sha256:
        raise SourceError("SUPPLEMENTAL_PARENT_SHA256_MISMATCH")
    if beam_sls_capture.get("model_sha256") != shell_raft_capture.get("model_sha256"):
        raise SourceError("SUPPLEMENTAL_MODEL_SHA256_MISMATCH")

    fck = float(fck_mpa)
    fyk = float(fyk_mpa)
    fcd_mpa = fck / 1.5
    fyd_mpa = fyk / 1.15
    ec_mpa = 3250.0 * math.sqrt(fck) + 14000.0
    fctd_mpa = 0.35 * math.sqrt(fck) / 1.5

    vs06_tables = (parent_payload.get("vs06_b1_geometry_source") or {}).get("table_reads") or {}
    geom_tables = (parent_payload.get("geometry_capture") or {}).get("tables") or {}
    shell_tables = (shell_raft_capture.get("tables") or {}).get("table_reads") or {}
    points = _load_points(vs06_tables, geom_tables)

    slab_props: dict[str, Mapping[str, Any]] = {}
    for row in _rows(shell_tables, "Slab Property Definitions"):
        name = _field(row, ("Name", "PropName", "Property", "SectionProperty"))
        if name is not None:
            slab_props[str(name)] = row

    wall_uids = _wall_object_uids(vs06_tables, geom_tables, shell_tables)
    slab_thickness: dict[str, float] = {}
    slab_section_by_uid: dict[str, str] = {}
    slab_uids: set[str] = set()
    excluded_wall_with_slab_section_count = 0
    for row in _rows(vs06_tables, "Area Assignments - Section Properties"):
        if _field(row, ("PropType", "PropertyType")) != "Slab":
            continue
        uid = _field(row, ("UniqueName", "Unique Name", "Name"))
        prop_name = _field(row, ("SectProp", "PropName", "Property", "SectionProperty", "SectionName"))
        if uid is None or prop_name is None:
            continue
        if str(uid).strip() in wall_uids:
            excluded_wall_with_slab_section_count += 1
            continue
        prop = slab_props.get(str(prop_name))
        if prop is None or _field(prop, ("PropType", "PropertyType")) == "Mat":
            continue
        raw_thk = _float(prop, ("Thickness", "ThicknessMm", "Thk", "t"), None)
        if raw_thk is None:
            raw_thk = _float(row, ("Thickness", "ThicknessMm", "Thk", "t"), None)
        if raw_thk is not None and raw_thk > 0.0:
            thickness_mm = raw_thk * 1000.0 if raw_thk <= 10.0 else raw_thk
            slab_uids.add(str(uid))
            slab_thickness[str(uid)] = thickness_mm
            slab_section_by_uid[str(uid)] = str(prop_name).strip()

    uls_governing: dict[str, tuple[float, Mapping[str, Any]]] = {}
    uls_wa_env: dict[str, dict[str, float]] = {}
    uls_wa_samples: dict[str, list[float]] = defaultdict(list)
    max_m_ser: dict[str, float] = {}
    ser_m_samples: dict[str, list[float]] = defaultdict(list)
    max_m_q: dict[str, float] = {}
    dead_sum: dict[tuple[str, str, str], list[float]] = defaultdict(lambda: [0.0, 0.0])

    prof = resolve_model_profile(parent_payload.get("model_profile"))
    explicit_roles = (
        resolve_case_roles(parent_payload.get("case_roles"))
        if parent_payload.get("case_roles") is not None
        else prof["case_roles"]
    )
    dead_cases = frozenset(prof["dead_load_patterns"])
    live_case = explicit_roles["live_load_pattern"]
    sls_combo = explicit_roles["gravity_service_combination"]
    uls_combo = explicit_roles["gravity_ultimate_combination"]

    wanted_cases = {uls_combo, sls_combo, live_case} | dead_cases
    for row in _rows(shell_tables, "Element Forces - Area Shells"):
        uid_raw = _field(row, ("UniqueName", "Unique Name"))
        if uid_raw is None:
            continue
        uid = str(uid_raw)
        if uid not in slab_uids:
            continue
        output_case = _field(row, ("OutputCase", "LoadCase"))
        if output_case not in wanted_cases:
            continue
        m11 = _float(row, ("M11",), None)
        m22 = _float(row, ("M22",), None)
        m12 = _float(row, ("M12",), None)
        if m11 is None or m22 is None or m12 is None:
            continue
        if output_case == uls_combo:
            wa = wood_armer_moments(m11, m22, m12)
            prev_wa = uls_wa_env.get(uid)
            if prev_wa is None:
                uls_wa_env[uid] = dict(wa)
            else:
                for wk, wv in wa.items():
                    if wv > prev_wa[wk]:
                        prev_wa[wk] = wv
            score = max(wa["mx_bot_knm_m"], wa["my_bot_knm_m"], wa["mx_top_knm_m"], wa["my_top_knm_m"])
            uls_wa_samples[uid].append(score)
            previous = uls_governing.get(uid)
            if previous is None or score > previous[0]:
                uls_governing[uid] = (score, row)
        elif output_case == sls_combo:
            m_abs = max(abs(m11), abs(m22))
            max_m_ser[uid] = max(max_m_ser.get(uid, 0.0), m_abs)
            ser_m_samples[uid].append(m_abs)
        elif output_case == live_case:
            max_m_q[uid] = max(max_m_q.get(uid, 0.0), abs(m11), abs(m22))
        else:
            shell_elm = str(_field(row, ("ShellElm", "ShellElmName", "Element"), ""))
            joint = str(_field(row, ("Joint", "JointName"), ""))
            dead_sum[(uid, shell_elm, joint)][0] += m11
            dead_sum[(uid, shell_elm, joint)][1] += m22

    max_m_g: dict[str, float] = {}
    for (uid, _shell, _joint), values in dead_sum.items():
        max_m_g[uid] = max(max_m_g.get(uid, 0.0), abs(values[0]), abs(values[1]))

    floor_polygons = _floor_polygon_points(shell_tables)

    slab_flexure_panels: dict[str, dict[str, Any]] = {}
    slab_serviceability_panels: dict[str, dict[str, Any]] = {}
    fe_singularity_suspected_count = 0
    uls_fe_singularity_suspected_count = 0
    ts500_min_rho_violated_count = 0

    for uid in sorted(slab_uids):
        thickness_mm = slab_thickness.get(uid)
        if thickness_mm is None or thickness_mm <= 0.0:
            continue
        slab_override = _resolve_slab_rebar_override(
            slab_rebar_map,
            uid=uid,
            section_name=slab_section_by_uid.get(uid),
        )
        phi = 10.0
        s = 150.0
        slab_rho_prime = 0.0
        slab_rebar_basis = "CANDIDATE_SLAB_MESH_PHI10_150_V1"
        if isinstance(slab_override, Mapping):
            ov_phi = _float(slab_override, ("phi_mm",), None)
            ov_s = _float(slab_override, ("s_mm",), None)
            if ov_phi is not None and ov_phi > 0.0 and ov_s is not None and ov_s > 0.0:
                phi = ov_phi
                s = ov_s
                ov_rp = _float(slab_override, ("rho_prime",), 0.0) or 0.0
                slab_rho_prime = min(max(0.0, ov_rp), 0.04)
                slab_rebar_basis = "DESIGN_SLAB_MESH"
        slab_lambda_lt = 2.0 / (1.0 + 50.0 * slab_rho_prime)
        d_mm = thickness_mm - 25.0
        if d_mm <= 0.0:
            continue
        as_mm2_m = (math.pi * phi * phi / 4.0) * (1000.0 / s)

        governing = uls_governing.get(uid)
        if governing is not None:
            governing_score, row = governing
            m11 = _float(row, ("M11",), 0.0) or 0.0
            m22 = _float(row, ("M22",), 0.0) or 0.0
            m12 = _float(row, ("M12",), 0.0) or 0.0
            shell_elm = str(_field(row, ("ShellElm", "ShellElmName", "Element"), ""))
            joint = str(_field(row, ("Joint", "JointName"), ""))
            uls_samples = sorted(uls_wa_samples.get(uid) or [])
            uls_node_count = len(uls_samples)
            uls_wa_p95 = (
                uls_samples[min(uls_node_count - 1, int(uls_node_count * 0.95))]
                if uls_node_count > 0
                else None
            )
            uls_peak_to_p95 = (
                (governing_score / uls_wa_p95)
                if (uls_wa_p95 is not None and uls_wa_p95 > 0.0)
                else None
            )
            uls_fe_singularity_suspected = bool(
                uls_node_count >= 16
                and uls_peak_to_p95 is not None
                and uls_peak_to_p95 > 2.0
            )
            m12_twisting_dominated = bool(
                abs(m12) > 100.0 and abs(m12) > 2.0 * max(abs(m11), abs(m22), 1.0)
            )
            if uls_fe_singularity_suspected:
                uls_fe_singularity_suspected_count += 1
            slab_flexure_panels[uid] = {
                "combination_id": uls_combo,
                "strip_or_cut": f"{shell_elm}/J{joint}",
                "face": "Top" if min(m11, m22) < 0.0 else "Bottom",
                "m11_knm_m": m11,
                "m22_knm_m": m22,
                "m12_knm_m": m12,
                "d_mm": d_mm,
                "fcd_mpa": fcd_mpa,
                "fyd_mpa": fyd_mpa,
                "phi_1_mm": phi,
                "s_1_mm": s,
                "phi_2_mm": phi,
                "s_2_mm": s,
                "phi_1_top_mm": phi,
                "s_1_top_mm": s,
                "phi_2_top_mm": phi,
                "s_2_top_mm": s,
                "top_steel_provided": True,
                "wood_armer_envelope": uls_wa_env[uid],
                "cage_revision": slab_rebar_basis,
                "shell_node_count": uls_node_count,
                "uls_wa_peak_knm_m": governing_score,
                "uls_wa_p95_knm_m": uls_wa_p95,
                "uls_wa_peak_to_p95_ratio": uls_peak_to_p95,
                "fe_singularity_suspected": uls_fe_singularity_suspected,
                "m12_twisting_dominated": m12_twisting_dominated,
            }

        polygon_ids = floor_polygons.get(uid)
        if polygon_ids is not None and uid in max_m_g and uid in max_m_ser:
            ln_mm = _panel_span_mm(polygon_ids, points)
            if ln_mm > 0.0:
                m_g = max_m_g[uid]
                m_q = max_m_q.get(uid, 0.0)
                m_ser = max(max_m_ser[uid], m_g + m_q)
                samples = sorted(ser_m_samples.get(uid) or [])
                shell_node_count = len(samples)
                m_ser_p95 = (
                    samples[min(shell_node_count - 1, int(shell_node_count * 0.95))]
                    if shell_node_count > 0
                    else None
                )
                peak_to_p95 = (
                    (m_ser / m_ser_p95)
                    if (m_ser_p95 is not None and m_ser_p95 > 0.0)
                    else None
                )
                fe_singularity_suspected = bool(
                    shell_node_count >= 16
                    and peak_to_p95 is not None
                    and peak_to_p95 > 2.0
                )
                ts500_min_rho_violated = bool(
                    (as_mm2_m / (1000.0 * thickness_mm)) < 0.002 - 1e-12
                )
                if fe_singularity_suspected:
                    fe_singularity_suspected_count += 1
                if ts500_min_rho_violated:
                    ts500_min_rho_violated_count += 1
                b = 1000.0
                h = thickness_mm
                d = d_mm
                as_area = as_mm2_m
                n_e = DEFAULT_ES_MPA / ec_mpa
                i_c = b * h**3 / 12.0
                x_cr = (-n_e * as_area + math.sqrt((n_e * as_area) ** 2 + 2.0 * b * n_e * as_area * d)) / b
                i_cr = b * x_cr**3 / 3.0 + n_e * as_area * (d - x_cr) ** 2
                m_cr = 2.5 * fctd_mpa * i_c / (0.5 * h)
                m_ser_nmm = m_ser * 1e6
                if m_ser_nmm <= m_cr or m_ser_nmm <= 0.0:
                    i_eff = i_c
                else:
                    ratio = m_cr / m_ser_nmm
                    i_eff = (ratio**3) * i_c + (1.0 - ratio**3) * i_cr
                if i_eff > 0.0:
                    delta_ig_mm = (5.0 / 48.0) * (m_g * 1e6) * (ln_mm**2) / (ec_mpa * i_eff)
                    delta_iq_mm = (5.0 / 48.0) * (m_q * 1e6) * (ln_mm**2) / (ec_mpa * i_eff)
                    crack_c_mm = 20.0
                    crack_at_mm2 = 2.0 * 25.0 * s
                    crack_sigma_s_mpa = m_ser_nmm / (0.87 * d * as_area)
                    fyk_ref_mpa = round(fyd_mpa * 1.15, 2)
                    slab_entry: dict[str, Any] = {
                        "combination_id": sls_combo,
                        "combination_role": "SLS",
                        "ln_mm": ln_mm,
                        "m_g_knm_m": m_g,
                        "m_q_knm_m": m_q,
                        "m_ser_knm_m": m_ser,
                        "ec_mpa": ec_mpa,
                        "i_eff_mm4_per_m": i_eff,
                        "delta_ig_mm": delta_ig_mm,
                        "delta_iq_mm": delta_iq_mm,
                        "lambda_delta_ig_mm": slab_lambda_lt * delta_ig_mm,
                        "crack_c_mm": crack_c_mm,
                        "crack_at_mm2": crack_at_mm2,
                        "crack_sigma_s_mpa": crack_sigma_s_mpa,
                        "fyk_mpa": fyk_ref_mpa,
                        "unrealistic_sls_steel_stress": bool(crack_sigma_s_mpa > fyk_ref_mpa),
                        "deflection_method": "MOMENT_CURVATURE_FROM_ETABS_SHELL_MOMENTS",
                        "rebar_basis": slab_rebar_basis,
                        "shell_node_count": shell_node_count,
                        "m_ser_p95_knm_m": m_ser_p95,
                        "m_ser_peak_to_p95_ratio": peak_to_p95,
                        "fe_singularity_suspected": fe_singularity_suspected,
                        "ts500_min_rho_violated": ts500_min_rho_violated,
                    }
                    if partition_condition is not None:
                        slab_entry["partition_condition"] = partition_condition
                    if environment_class is not None:
                        slab_entry["environment_class"] = environment_class
                    slab_serviceability_panels[uid] = slab_entry

    beam_connectivity: dict[str, Mapping[str, Any]] = {}
    for row in _rows(geom_tables, "BEAM_CONNECTIVITY"):
        uid = _field(row, ("UniqueName", "Unique Name", "Name"))
        if uid is not None:
            beam_connectivity[str(uid)] = row

    frame_assignments: dict[str, Mapping[str, Any]] = {}
    for row in _rows(geom_tables, "FRAME_ASSIGNMENTS"):
        uid = _field(row, ("UniqueName", "Unique Name", "Name"))
        if uid is not None:
            frame_assignments[str(uid)] = row

    rectangular_sections: dict[str, Mapping[str, Any]] = {}
    for row in _rows(geom_tables, "RECTANGULAR_SECTIONS"):
        name = _field(row, ("Name", "PropName", "SectionName", "Property"))
        if name is not None:
            rectangular_sections[str(name)] = row

    force_source = beam_sls_capture.get("force_source") or {}
    rowsets = force_source.get("rowsets") or {}
    errors = force_source.get("errors") or {}
    beam_serviceability_beams: dict[str, dict[str, Any]] = {}

    for uid in sorted(beam_connectivity):
        if uid in errors or uid not in rowsets:
            continue
        connectivity = beam_connectivity[uid]
        assignment = frame_assignments.get(uid, {})
        section_name = _field(
            assignment,
            ("AnalysisSect", "PropName", "SectionProperty", "SectionName", "Property"),
        )
        section = rectangular_sections.get(str(section_name)) if section_name is not None else None
        if section is None:
            continue
        t2 = _float(section, ("t2", "T2", "t2_m"), None)
        t3 = _float(section, ("t3", "T3", "t3_m"), None)
        if t2 is None or t3 is None:
            continue
        b_mm = t2 * 1000.0 if t2 <= 10.0 else t2
        h_mm = t3 * 1000.0 if t3 <= 10.0 else t3
        d_mm = h_mm - 50.0
        if b_mm <= 0.0 or h_mm <= 0.0 or d_mm <= 0.0:
            continue

        rs = rowsets[uid]
        if not isinstance(rs, Mapping):
            continue
        load_cases = rs.get("LoadCase") or []
        stations = rs.get("ObjSta") or []
        m3_values = rs.get("M3") or []

        point_i = _field(connectivity, ("UniquePtI", "PointI", "i"))
        point_j = _field(connectivity, ("UniquePtJ", "PointJ", "j"))
        clear_span_mm = 0.0
        if point_i is not None and point_j is not None:
            pi = points.get(str(point_i))
            pj = points.get(str(point_j))
            if pi is not None and pj is not None:
                clear_span_mm = math.dist(pi, pj) * 1000.0
        if clear_span_mm <= 0.0:
            station_values = [_float({"v": value}, ("v",), 0.0) or 0.0 for value in stations]
            clear_span_mm = max((abs(value) for value in station_values), default=0.0) * 1000.0
        if clear_span_mm <= 0.0:
            continue

        dead_m3: dict[float, float] = defaultdict(float)
        live_m3: dict[float, float] = {}
        max_beam_m_q = 0.0
        max_beam_m_ser = 0.0

        for load_case, station, m3 in zip(load_cases, stations, m3_values):
            lc = str(load_case)
            sta_value = _float({"v": station}, ("v",), None)
            m3_value = _float({"v": m3}, ("v",), None)
            if sta_value is None or m3_value is None:
                continue
            sta = round(sta_value, 4)
            if lc in dead_cases:
                dead_m3[sta] += m3_value
            elif lc == live_case:
                prev_l = live_m3.get(sta)
                if prev_l is None or abs(m3_value) > abs(prev_l):
                    live_m3[sta] = m3_value
                max_beam_m_q = max(max_beam_m_q, abs(m3_value))
            elif lc == sls_combo:
                max_beam_m_ser = max(max_beam_m_ser, abs(m3_value))

        m_g = max((abs(value) for value in dead_m3.values()), default=0.0)
        m_q = max_beam_m_q
        m_ser = max(max_beam_m_ser, m_g + m_q)
        w_g_n_per_mm = 8.0 * (m_g * 1e6) / (clear_span_mm**2)
        w_q_n_per_mm = 8.0 * (m_q * 1e6) / (clear_span_mm**2)

        signed_moments: dict[str, float] | None = None
        sorted_stas = sorted(set(dead_m3.keys()) | set(live_m3.keys()))
        if len(sorted_stas) >= 3:
            s_i, s_j = sorted_stas[0], sorted_stas[-1]
            s_mid = min(sorted_stas, key=lambda s_val: abs(s_val - 0.5 * (s_i + s_j)))
            if s_i < s_mid < s_j:
                mg_e1 = dead_m3.get(s_i, 0.0)
                mg_e2 = dead_m3.get(s_j, 0.0)
                mg_mid = dead_m3.get(s_mid, 0.0)
                mq_e1 = live_m3.get(s_i, 0.0)
                mq_e2 = live_m3.get(s_j, 0.0)
                mq_mid = live_m3.get(s_mid, 0.0)
                if (
                    (mg_mid > 0.0 or mq_mid > 0.0)
                    and mg_e1 <= 0.0
                    and mg_e2 <= 0.0
                    and mq_e1 <= 0.0
                    and mq_e2 <= 0.0
                ):
                    signed_moments = {
                        "m_g_end1_nmm": mg_e1 * 1e6,
                        "m_g_end2_nmm": mg_e2 * 1e6,
                        "m_g_mid_nmm": mg_mid * 1e6,
                        "m_q_end1_nmm": mq_e1 * 1e6,
                        "m_q_end2_nmm": mq_e2 * 1e6,
                        "m_q_mid_nmm": mq_mid * 1e6,
                    }

        bar_area = math.pi * (16.0**2) / 4.0
        beam_override = beam_rebar_map.get(uid) if isinstance(beam_rebar_map, Mapping) else None
        ov_as = _float(beam_override, ("as_mm2",), None) if isinstance(beam_override, Mapping) else None
        if ov_as is not None and ov_as > 0.0:
            as_mm2 = ov_as
            ov_as_prime = _float(beam_override, ("as_prime_mm2",), 0.0) or 0.0
            rho_prime = min(max(0.0, ov_as_prime) / (b_mm * d_mm), 0.04)
            ov_bars = beam_override.get("crack_bar_count")
            if isinstance(ov_bars, int) and not isinstance(ov_bars, bool) and ov_bars > 0:
                n_bars = ov_bars
            else:
                n_bars = max(2, math.ceil(as_mm2 / bar_area))
            rebar_basis = "DESIGN_REBAR"
        else:
            as_req = max(
                0.0025 * b_mm * d_mm,
                (m_ser * 1e6) / (0.87 * d_mm * 0.65 * fyd_mpa),
            )
            n_bars = max(2, math.ceil(as_req / bar_area))
            as_mm2 = n_bars * bar_area
            rho_prime = 0.0
            rebar_basis = "CANDIDATE_SLS_ESTIMATE"
        crack_sigma_s_mpa = (m_ser * 1e6) / (0.87 * d_mm * as_mm2)

        beam_entry: dict[str, Any] = {
            "combination_id": sls_combo,
            "combination_role": "SLS",
            "b_mm": b_mm,
            "h_mm": h_mm,
            "d_mm": d_mm,
            "clear_span_mm": clear_span_mm,
            "as_mm2": as_mm2,
            "rho_prime": rho_prime,
            "ec_mpa": ec_mpa,
            "es_mpa": DEFAULT_ES_MPA,
            "fck_mpa": fck,
            "fyk_mpa": fyk,
            "w_g_n_per_mm": w_g_n_per_mm,
            "w_q_n_per_mm": w_q_n_per_mm,
            "gamma_t": 2.0,
            "crack_a_mm": 50.0,
            "crack_c_mm": 30.0,
            "crack_bar_count": n_bars,
            "crack_sigma_s_mpa": crack_sigma_s_mpa,
            "reinforcement_role": rebar_basis,
            "deflection_method": (
                "SIGNED_END_MIDSPAN_MOMENT_AREA"
                if signed_moments is not None
                else "SIMPLY_SUPPORTED_FALLBACK"
            ),
        }
        if signed_moments is not None:
            beam_entry.update(signed_moments)
        if partition_condition is not None:
            beam_entry["partition_condition"] = partition_condition
        if environment_class is not None:
            beam_entry["environment_class"] = environment_class
        beam_serviceability_beams[uid] = beam_entry

    eq_tables = None
    if isinstance(equivalent_static_capture, Mapping):
        verify(equivalent_static_capture)
        eq_tables = ((equivalent_static_capture.get("capture") or {}).get("table_reads")) or None
    diaphragm_transfer_inputs = _build_diaphragm_transfer_inputs(
        parent_payload=parent_payload,
        shell_tables=shell_tables,
        eq_tables=eq_tables,
        slab_props=slab_props,
        fyd_mpa=fyd_mpa,
        d_overstrength=d_overstrength,
        diaphragm_rebar_map=diaphragm_rebar_map,
    )
    mat_foundation_inputs = build_mat_foundation_inputs(
        parent_payload,
        shell_raft_capture,
        slab_rebar_map=slab_rebar_map,
    )

    diaphragm_interfaces = (diaphragm_transfer_inputs or {}).get("interfaces") or {}
    summary: dict[str, Any] = {
        "slab_flexure_panel_count": len(slab_flexure_panels),
        "slab_serviceability_panel_count": len(slab_serviceability_panels),
        "beam_serviceability_beam_count": len(beam_serviceability_beams),
        "diaphragm_transfer_interface_count": sum(
            1 for v in diaphragm_interfaces.values() if isinstance(v, Mapping) and v.get("status") != "HOLD"
        ),
        "diaphragm_transfer_held_count": sum(
            1 for v in diaphragm_interfaces.values() if isinstance(v, Mapping) and v.get("status") == "HOLD"
        ),
        "skipped_error_beams": sorted(str(k) for k in errors),
        "fe_singularity_suspected_panel_count": fe_singularity_suspected_count,
        "uls_fe_singularity_suspected_panel_count": uls_fe_singularity_suspected_count,
        "ts500_min_rho_violated_panel_count": ts500_min_rho_violated_count,
    }
    if mat_foundation_inputs is not None:
        summary["mat_reaction_case_count"] = len(mat_foundation_inputs.get("joint_reactions") or {})
        summary["mat_node_count"] = len(mat_foundation_inputs.get("mat_node_ids") or ())
    if excluded_wall_with_slab_section_count > 0:
        summary["excluded_wall_with_slab_section_count"] = excluded_wall_with_slab_section_count

    slab_prop_table = shell_tables.get("Slab Property Definitions")
    packet_body: dict[str, Any] = {
        "schema": SCHEMA,
        "input_sha256": parent_input_sha256,
        "model_sha256": beam_sls_capture["model_sha256"],
        "beam_sls_sha256": beam_sls_capture["payload_sha256"],
        "shell_raft_sha256": shell_raft_capture["payload_sha256"],
        "generation": beam_sls_capture.get("generation"),
        "slab_property_definitions": slab_prop_table if isinstance(slab_prop_table, Mapping) else None,
        "slab_flexure_inputs": {"panels": slab_flexure_panels},
        "slab_serviceability_inputs": {"panels": slab_serviceability_panels},
        "beam_serviceability_inputs": {"beams": beam_serviceability_beams},
        "diaphragm_transfer_inputs": diaphragm_transfer_inputs,
        "summary": summary,
        "engineering_release": "NOT_READY",
    }
    if mat_foundation_inputs is not None:
        packet_body["mat_foundation_inputs"] = mat_foundation_inputs
    return seal(packet_body)


def _canonical_joint_id(row: Mapping[str, Any]) -> str | None:
    for key in ("UniqueName", "Label"):
        val = row.get(key)
        if val not in (None, "", "None"):
            return str(val).strip()
    return None


def _collect_mat_and_spring_node_ids(parent_payload: Mapping[str, Any]) -> tuple[int, set[str]]:
    """Collect analysis node IDs belonging to Mat panels or SPRINGPROP-assigned areas."""
    from shlex import split as shlex_split
    from ..etabs_geometry import SLAB_PROPERTIES

    r10 = (((parent_payload.get("column_axial") or {}).get("r10_source") or {}).get("table_reads")) or {}
    geom = ((parent_payload.get("vs06_b1_geometry_source") or {}).get("table_reads")) or r10
    assign_tbl = geom if "Area Assignments - Section Properties" in geom else r10
    if "Area Assignments - Section Properties" not in assign_tbl or SLAB_PROPERTIES not in r10:
        return 0, set()
    assigns = _records(assign_tbl, "Area Assignments - Section Properties", "UniqueName Label Story PropType SectProp")
    props = _index(_records(r10, SLAB_PROPERTIES, "Name PropType"), "Name")
    mat_uids = {a["UniqueName"] for a in assigns if (props.get(a["SectProp"]) or {}).get("PropType") == "Mat"}
    if not mat_uids:
        return 0, set()

    spring_pairs: set[tuple[str, str]] = set()
    archive = parent_payload.get("analysis_archive") or {}
    if archive.get("model_export_base64"):
        export_text = _archive_bytes(archive["model_export_base64"], 64_000_000).decode("utf-8-sig", errors="replace")
        for line in export_text.splitlines():
            stripped = line.lstrip()
            if stripped.startswith("AREAASSIGN ") and "SPRINGPROP" in stripped:
                toks = shlex_split(stripped)
                if len(toks) >= 4:
                    spring_pairs.add((toks[1], toks[2]))

    target_uids = set(mat_uids)
    for a in assigns:
        if (a["Label"], a["Story"]) in spring_pairs:
            target_uids.add(a["UniqueName"])

    node_ids: set[str] = set()
    if "Objects and Elements - Areas" in r10:
        for row in _records(r10, "Objects and Elements - Areas", "ObjName ElmJt1 ElmJt2 ElmJt3"):
            if row["ObjName"] not in target_uids:
                continue
            for i in range(1, 5):
                val = row.get(f"ElmJt{i}")
                if val not in (None, "", "None"):
                    node_ids.add(str(val).strip())
    return len(mat_uids), node_ids


def build_mat_foundation_inputs(
    parent_payload: Mapping[str, Any],
    shell_diaphragm_raft: Mapping[str, Any],
    *,
    slab_rebar_map: Mapping[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Extract compact Joint Reactions & Displacements for Mat/spring nodes from a supplemental capture."""
    if not isinstance(shell_diaphragm_raft, Mapping):
        return None
    mat_count, target_nodes = _collect_mat_and_spring_node_ids(parent_payload)
    if mat_count <= 0 or not target_nodes:
        return None

    tables_root = shell_diaphragm_raft.get("tables")
    if isinstance(tables_root, Mapping) and isinstance(tables_root.get("table_reads"), Mapping):
        table_reads = tables_root["table_reads"]
    elif isinstance(shell_diaphragm_raft.get("table_reads"), Mapping):
        table_reads = shell_diaphragm_raft["table_reads"]
    else:
        return None

    jr_rows = _rows(table_reads, "Joint Reactions")
    if not jr_rows:
        return None
    jd_rows = _rows(table_reads, "Joint Displacements")

    roles = resolve_case_roles(parent_payload.get("case_roles"))
    service_case = roles["gravity_service_combination"]
    ultimate_case = roles["gravity_ultimate_combination"]
    wanted_cases = {service_case, ultimate_case}

    joint_reactions: dict[str, dict[str, list[float]]] = {}
    for row in jr_rows:
        case = _field(row, ("OutputCase",))
        if case not in wanted_cases:
            continue
        nid = _canonical_joint_id(row)
        if not nid or nid not in target_nodes:
            continue
        vals = [_float(row, (k,), 0.0) for k in ("FX", "FY", "FZ", "MX", "MY", "MZ")]
        joint_reactions.setdefault(str(case), {})[nid] = [float(v or 0.0) for v in vals]

    if not joint_reactions:
        return None

    joint_displacements: dict[str, dict[str, float]] = {}
    for row in jd_rows:
        case = _field(row, ("OutputCase",))
        if case not in wanted_cases:
            continue
        nid = _canonical_joint_id(row)
        if not nid or nid not in target_nodes:
            continue
        uz = _float(row, ("Uz",), None)
        if uz is not None:
            joint_displacements.setdefault(str(case), {})[nid] = float(uz)

    result: dict[str, Any] = {
        "schema": "tbdy.next.mat-foundation-inputs.v1",
        "service_case": service_case,
        "ultimate_case": ultimate_case,
        "mat_panel_count": mat_count,
        "mat_node_count": len(target_nodes),
        "joint_reactions": joint_reactions,
        "joint_displacements": joint_displacements,
        "source_shell_raft_sha256": shell_diaphragm_raft.get("payload_sha256"),
    }
    restraint_rows = _rows(table_reads, "Joint Assignments - Restraints")
    if restraint_rows:
        norm_restraints: list[dict[str, Any]] = []
        for row in restraint_rows:
            nid = _canonical_joint_id(row)
            if not nid:
                continue
            def _rb(val: Any) -> bool:
                if isinstance(val, bool):
                    return val
                if isinstance(val, (int, float)):
                    return bool(val)
                return isinstance(val, str) and val.strip().casefold() in ("yes", "true", "1", "y")
            norm_restraints.append({
                "joint_id": nid,
                "ux": _rb(row.get("UX")),
                "uy": _rb(row.get("UY")),
                "uz": _rb(row.get("UZ")),
                "rx": _rb(row.get("RX")),
                "ry": _rb(row.get("RY")),
                "rz": _rb(row.get("RZ")),
            })
        if norm_restraints:
            norm_restraints.sort(key=lambda item: item["joint_id"])
            result["joint_restraints"] = norm_restraints
    if isinstance(slab_rebar_map, Mapping):
        result["mat_rebar_policy"] = dict(slab_rebar_map)
    return result


def build_v33_joint_reaction_packet(
    shell_diaphragm_raft: Mapping[str, Any],
) -> dict[str, Any]:
    """Extract direct V33 Joint Reactions & optional Joint Restraints from a raft capture."""
    from .raft_joint_transfer import extract_v33_direct_joint_reactions

    if not isinstance(shell_diaphragm_raft, Mapping):
        return extract_v33_direct_joint_reactions({})
    tables_root = shell_diaphragm_raft.get("tables")
    if isinstance(tables_root, Mapping) and isinstance(tables_root.get("table_reads"), Mapping):
        table_reads = tables_root["table_reads"]
    elif isinstance(shell_diaphragm_raft.get("table_reads"), Mapping):
        table_reads = shell_diaphragm_raft["table_reads"]
    else:
        return extract_v33_direct_joint_reactions({})
    return extract_v33_direct_joint_reactions(table_reads)


def attach_mat_foundation_on_sls_packet(
    sls_packet: Mapping[str, Any],
    parent_payload: Mapping[str, Any],
    shell_diaphragm_raft: Mapping[str, Any],
    *,
    slab_rebar_map: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Attach compact mat_foundation_inputs from a generation-matched raft capture and re-seal."""
    verify(sls_packet)
    verify(shell_diaphragm_raft)
    archive = parent_payload.get("analysis_archive") or {}
    gen = shell_diaphragm_raft.get("generation") or {}
    if archive.get("observed_edb_sha256") and gen.get("edb_sha256"):
        if gen.get("edb_sha256") != archive.get("observed_edb_sha256"):
            raise SourceError("RAFT_SHELL_EDB_SHA_MISMATCH")
    if archive.get("model_export_base64") and gen.get("export_sha256"):
        export_sha = sha256(_archive_bytes(archive["model_export_base64"], 64_000_000)).hexdigest()
        if gen.get("export_sha256") != export_sha:
            raise SourceError("RAFT_SHELL_EXPORT_SHA_MISMATCH")
    if archive.get("log_base64") and gen.get("solver_log_sha256"):
        log_sha = sha256(_archive_bytes(archive["log_base64"], 64_000_000)).hexdigest()
        if gen.get("solver_log_sha256") != log_sha:
            raise SourceError("RAFT_SHELL_LOG_SHA_MISMATCH")

    mat_inputs = build_mat_foundation_inputs(
        parent_payload,
        shell_diaphragm_raft,
        slab_rebar_map=slab_rebar_map,
    )
    updated = {k: v for k, v in sls_packet.items() if k != "payload_sha256"}
    summary = dict(updated.get("summary") or {})
    if mat_inputs is not None:
        updated["mat_foundation_inputs"] = mat_inputs
        summary["mat_reaction_case_count"] = len(mat_inputs.get("joint_reactions") or {})
        summary["mat_node_count"] = mat_inputs.get("mat_node_count", 0)
    updated["summary"] = summary
    return seal(updated)


def rebind_slab_rebar_on_sls_packet(
    sls_packet: Mapping[str, Any],
    parent_payload: Mapping[str, Any],
    slab_rebar_map: Mapping[str, Any],
) -> dict[str, Any]:
    """Re-apply a slab rebar selection policy onto an existing sealed phase2_sls_shell_inputs packet offline."""
    verify(sls_packet)
    if not isinstance(slab_rebar_map, Mapping):
        raise ValueError("SLAB_SELECTION_POLICY_INVALID")

    section_by_uid = _slab_section_map(parent_payload)
    flex_panels_in = (sls_packet.get("slab_flexure_inputs") or {}).get("panels") or {}
    svc_panels_in = (sls_packet.get("slab_serviceability_inputs") or {}).get("panels") or {}

    new_flex: dict[str, dict[str, Any]] = {str(k): dict(v) for k, v in flex_panels_in.items()}
    new_svc: dict[str, dict[str, Any]] = {str(k): dict(v) for k, v in svc_panels_in.items()}

    all_uids = sorted(set(new_flex) | set(new_svc))
    for uid in all_uids:
        ov = _resolve_slab_rebar_override(
            slab_rebar_map,
            uid=uid,
            section_name=section_by_uid.get(uid),
        )
        if ov is None:
            continue
        phi = float(ov["phi_mm"])
        s = float(ov["s_mm"])
        raw_rp = _float(ov, ("rho_prime",), 0.0) or 0.0
        rho_prime = min(max(0.0, raw_rp), 0.04)

        if uid in new_flex:
            fp = new_flex[uid]
            fp["phi_1_mm"] = phi
            fp["s_1_mm"] = s
            fp["phi_2_mm"] = phi
            fp["s_2_mm"] = s
            if "phi_1_top_mm" in fp or "top_steel_provided" in fp:
                fp["phi_1_top_mm"] = phi
                fp["s_1_top_mm"] = s
                fp["phi_2_top_mm"] = phi
                fp["s_2_top_mm"] = s
            fp["cage_revision"] = "DESIGN_SLAB_MESH"

        if uid in new_svc:
            sp = new_svc[uid]
            fp_ref = new_flex.get(uid) or {}
            d_mm = _float(fp_ref, ("d_mm",), None)
            if d_mm is None or d_mm <= 0.0:
                continue
            thickness_mm = d_mm + 25.0
            fcd_ref = _float(fp_ref, ("fcd_mpa",), None)
            fck = (fcd_ref * 1.5) if (fcd_ref is not None and fcd_ref > 0.0) else DEFAULT_FCK_MPA
            fctd_mpa = 0.35 * math.sqrt(fck) / 1.5
            ec_mpa = _float(sp, ("ec_mpa",), None) or (3250.0 * math.sqrt(fck) + 14000.0)
            m_g = _float(sp, ("m_g_knm_m",), 0.0) or 0.0
            m_q = _float(sp, ("m_q_knm_m",), 0.0) or 0.0
            m_ser = _float(sp, ("m_ser_knm_m",), 0.0) or 0.0
            ln_mm = _float(sp, ("ln_mm",), 0.0) or 0.0
            as_area = (math.pi * phi * phi / 4.0) * (1000.0 / s)
            slab_lambda_lt = 2.0 / (1.0 + 50.0 * rho_prime)
            b = 1000.0
            h = thickness_mm
            d = d_mm
            n_e = DEFAULT_ES_MPA / ec_mpa
            i_c = b * h**3 / 12.0
            x_cr = (-n_e * as_area + math.sqrt((n_e * as_area) ** 2 + 2.0 * b * n_e * as_area * d)) / b
            i_cr = b * x_cr**3 / 3.0 + n_e * as_area * (d - x_cr) ** 2
            m_cr = 2.5 * fctd_mpa * i_c / (0.5 * h)
            m_ser_nmm = m_ser * 1e6
            if m_ser_nmm <= m_cr or m_ser_nmm <= 0.0:
                i_eff = i_c
            else:
                ratio = m_cr / m_ser_nmm
                i_eff = (ratio**3) * i_c + (1.0 - ratio**3) * i_cr
            if i_eff > 0.0:
                delta_ig_mm = (5.0 / 48.0) * (m_g * 1e6) * (ln_mm**2) / (ec_mpa * i_eff)
                delta_iq_mm = (5.0 / 48.0) * (m_q * 1e6) * (ln_mm**2) / (ec_mpa * i_eff)
                sp["i_eff_mm4_per_m"] = i_eff
                sp["delta_ig_mm"] = delta_ig_mm
                sp["delta_iq_mm"] = delta_iq_mm
                sp["lambda_delta_ig_mm"] = slab_lambda_lt * delta_ig_mm
                sp["crack_at_mm2"] = 2.0 * 25.0 * s
                sp["crack_sigma_s_mpa"] = m_ser_nmm / (0.87 * d * as_area)
                fyk_ref = _float(sp, ("fyk_mpa",), None)
                if fyk_ref is None:
                    fyk_ref = round(fyd_mpa * 1.15, 2)
                    sp["fyk_mpa"] = fyk_ref
                sp["unrealistic_sls_steel_stress"] = bool(sp["crack_sigma_s_mpa"] > fyk_ref)
                sp["rebar_basis"] = "DESIGN_SLAB_MESH"
                sp["ts500_min_rho_violated"] = bool((as_area / (1000.0 * thickness_mm)) < 0.002 - 1e-12)

    updated = {k: v for k, v in sls_packet.items() if k != "payload_sha256"}
    updated["slab_flexure_inputs"] = {"panels": new_flex}
    updated["slab_serviceability_inputs"] = {"panels": new_svc}
    summary = dict(sls_packet.get("summary") or {})
    summary["ts500_min_rho_violated_panel_count"] = sum(
        1 for v in new_svc.values() if v.get("ts500_min_rho_violated") is True
    )
    updated["summary"] = summary
    return seal(updated)


def build_phase2_floor_opening_plan(
    source_payload: Mapping[str, Any],
    *,
    input_sha256: str | None = None,
) -> dict[str, Any]:
    """Deterministically build a multi-storey tbdy.next.floor-opening-plan.v1 packet."""

    class _StoryExcluded(Exception):
        pass

    def _orthogonal_ring(ring: list[tuple[Fraction, Fraction]]) -> bool:
        return all((a[0] == b[0]) != (a[1] == b[1]) for a, b in _edges(ring))

    def _point_in_ring(
        point: tuple[Fraction, Fraction],
        ring: list[tuple[Fraction, Fraction]],
    ) -> bool:
        x, y = point
        inside = False
        for (x1, y1), (x2, y2) in _edges(ring):
            if (y1 > y) != (y2 > y):
                x_cross = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
                if x_cross > x:
                    inside = not inside
        return inside

    def _simplify_ring(
        ring: list[tuple[Fraction, Fraction]],
    ) -> list[tuple[Fraction, Fraction]]:
        clean: list[tuple[Fraction, Fraction]] = []
        for point in ring:
            if not clean or point != clean[-1]:
                clean.append(point)
        if len(clean) > 1 and clean[0] == clean[-1]:
            clean.pop()
        changed = True
        while changed and len(clean) >= 3:
            changed = False
            simplified: list[tuple[Fraction, Fraction]] = []
            n = len(clean)
            for i in range(n):
                a, b, c = clean[(i - 1) % n], clean[i], clean[(i + 1) % n]
                v1 = (b[0] - a[0], b[1] - a[1])
                v2 = (c[0] - b[0], c[1] - b[1])
                cross = v1[0] * v2[1] - v1[1] * v2[0]
                dot = v1[0] * v2[0] + v1[1] * v2[1]
                if cross == 0 and dot > 0:
                    changed = True
                    continue
                simplified.append(b)
            clean = simplified
        return clean

    def _signed_area(ring: list[tuple[Fraction, Fraction]]) -> Fraction:
        return sum(a[0] * b[1] - b[0] * a[1] for a, b in _edges(ring)) / 2

    def _trace_loops(
        edges: list[tuple[tuple[Fraction, Fraction], tuple[Fraction, Fraction]]],
    ) -> list[list[tuple[Fraction, Fraction]]]:
        outgoing: dict[tuple[Fraction, Fraction], list[tuple[Fraction, Fraction]]] = {}
        for a, b in edges:
            outgoing.setdefault(a, []).append(b)
        unused = set(edges)
        loops: list[list[tuple[Fraction, Fraction]]] = []
        for start_edge in sorted(unused):
            if start_edge not in unused:
                continue
            a, b = start_edge
            loop = [a, b]
            prev, curr = a, b
            unused.remove(start_edge)
            while curr != a:
                candidates = [nxt for nxt in outgoing.get(curr, []) if (curr, nxt) in unused]
                if not candidates:
                    raise _StoryExcluded("OPEN_BOUNDARY_LOOP")
                if len(candidates) == 1:
                    nxt = candidates[0]
                else:
                    d = (curr[0] - prev[0], curr[1] - prev[1])

                    def _turn_key(end: tuple[Fraction, Fraction]):
                        out = (end[0] - curr[0], end[1] - curr[1])
                        cross = d[0] * out[1] - d[1] * out[0]
                        dot = d[0] * out[0] + d[1] * out[1]
                        if cross < 0:
                            category = 0
                        elif cross == 0 and dot > 0:
                            category = 1
                        elif cross == 0:
                            category = 2
                        else:
                            category = 3
                        return (category, cross, -dot, end)

                    nxt = min(candidates, key=_turn_key)
                unused.remove((curr, nxt))
                prev, curr = curr, nxt
                loop.append(curr)
            loops.append(loop[:-1])
        return loops

    raw = _archive_bytes(source_payload["analysis_archive"]["model_export_base64"], 2_000_000)
    export_sha = sha256(raw).hexdigest()
    geom = (source_payload.get("vs06_b1_geometry_source") or {}).get("table_reads") or {}
    native = (source_payload.get("column_axial") or {}).get("r10_source", {}).get("table_reads") or {}

    points = _index(
        _records(geom, "Point Object Connectivity", "UniqueName PointBay Story X Y Z", ("X", "Y", "Z")),
        "UniqueName",
    )
    assignments = _index(
        _records(geom, "Area Assignments - Section Properties", "UniqueName Label Story PropType SectProp"),
        "UniqueName",
    )
    properties = _index(_records(native, "Slab Property Definitions", "Name PropType"), "Name")
    floors = _group(
        _records(native, FLOOR_CONNECTIVITY, "UniqueName Story FloorBay Area UniquePt1 UniquePt2 UniquePt3"),
        "UniqueName",
    )

    candidate_stories: set[str] = set()
    for assignment in assignments.values():
        if assignment.get("PropType") != "Slab":
            continue
        if properties.get(assignment.get("SectProp"), {}).get("PropType") == "Slab":
            candidate_stories.add(assignment["Story"])

    def _candidate_elevation(story: str) -> Fraction:
        slab_uids = sorted(
            uid
            for uid, assignment in assignments.items()
            if assignment.get("Story") == story
            and assignment.get("PropType") == "Slab"
            and properties.get(assignment.get("SectProp"), {}).get("PropType") == "Slab"
        )
        for uid in slab_uids:
            for row in floors.get(uid, []):
                if row.get("Story") == story:
                    point = points.get(row.get("UniquePt1"))
                    if point is not None:
                        return Fraction(point["Z"])
        return Fraction(0)

    elev_by_story = {story: _candidate_elevation(story) for story in candidate_stories}
    ordered_stories = sorted(candidate_stories, key=lambda story: (elev_by_story[story], story))

    plan_stories: list[dict[str, Any]] = []
    excluded_stories: list[dict[str, str]] = []

    for story in ordered_stories:
        try:
            elev = elev_by_story[story]
            at_story = {uid: row for uid, row in assignments.items() if row["Story"] == story}
            if any(row["PropType"] not in ("Slab", "Wall", "Opening") for row in at_story.values()):
                raise _StoryExcluded("UNCLASSIFIED_AREA_OBJECT")
            slabs_uid = sorted(uid for uid, row in at_story.items() if row["PropType"] == "Slab")
            if any(properties.get(at_story[uid]["SectProp"], {}).get("PropType") != "Slab" for uid in slabs_uid):
                raise _StoryExcluded("NON_SLAB_PROPERTY")

            slab_rings: list[list[tuple[Fraction, Fraction]]] = []
            for uid in slabs_uid:
                rows = floors[uid]
                first, = [row for row in rows if row["Story"] == story]
                start = points[first["UniquePt1"]]
                ids = _floor_at_joint(rows, tuple(float(start[k]) for k in "XYZ"), points)
                if any(Fraction(points[i]["Z"]) != elev for i in ids):
                    raise _StoryExcluded("SLAB_ELEVATION_MISMATCH")
                ring = [(Fraction(points[i]["X"]), Fraction(points[i]["Y"])) for i in ids]
                if not _orthogonal_ring(ring):
                    raise _StoryExcluded("NON_ORTHOGONAL_SLAB")
                slab_rings.append(ring)

            declared = [row["Label"] for row in at_story.values() if row["PropType"] == "Opening"]
            bay_points = _index(
                [row for row in points.values() if row["Story"] == story and Fraction(row["Z"]) == elev],
                "PointBay",
            )
            native_voids = _declared_openings(
                raw.decode("latin1"),
                story,
                set(declared),
                {label: (Fraction(row["X"]), Fraction(row["Y"])) for label, row in bay_points.items()},
            ) or []
            for ring in native_voids:
                if not _orthogonal_ring(ring):
                    raise _StoryExcluded("NON_ORTHOGONAL_OPENING")

            all_rings = slab_rings + native_voids
            xs = sorted({point[0] for ring in all_rings for point in ring})
            ys = sorted({point[1] for ring in all_rings for point in ring})
            occupied_cells: set[tuple[int, int]] = set()
            for i in range(max(0, len(xs) - 1)):
                for j in range(max(0, len(ys) - 1)):
                    midpoint = ((xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2)
                    if not any(_point_in_ring(midpoint, ring) for ring in slab_rings):
                        continue
                    if not any(_point_in_ring(midpoint, ring) for ring in native_voids):
                        occupied_cells.add((i, j))

            boundary_edges: list[tuple[tuple[Fraction, Fraction], tuple[Fraction, Fraction]]] = []
            for i, j in sorted(occupied_cells):
                x0, x1 = xs[i], xs[i + 1]
                y0, y1 = ys[j], ys[j + 1]
                if (i, j - 1) not in occupied_cells:
                    boundary_edges.append(((x0, y0), (x1, y0)))
                if (i + 1, j) not in occupied_cells:
                    boundary_edges.append(((x1, y0), (x1, y1)))
                if (i, j + 1) not in occupied_cells:
                    boundary_edges.append(((x1, y1), (x0, y1)))
                if (i - 1, j) not in occupied_cells:
                    boundary_edges.append(((x0, y1), (x0, y0)))

            loops = [_simplify_ring(loop) for loop in _trace_loops(boundary_edges)]
            outers = [ring for ring in loops if _signed_area(ring) > 0]
            holes = [ring for ring in loops if _signed_area(ring) < 0]
            if len(outers) != 1:
                raise _StoryExcluded(f"DISCONNECTED_OUTER_LOOPS:{len(outers)}")
            outer = outers[0]
            pt_by_xy = {
                (Fraction(row["X"]), Fraction(row["Y"])): row["UniqueName"]
                for row in points.values()
                if row["Story"] == story and Fraction(row["Z"]) == elev
            }
            for ring in [outer, *holes]:
                for vertex in ring:
                    if vertex not in pt_by_xy:
                        raise _StoryExcluded("MISSING_NATIVE_POINT_VERTEX")
            holes.sort(key=lambda h: (min(h), h))
            plan_stories.append(
                {
                    "story": story,
                    "inventory_complete": True,
                    "outline": [pt_by_xy[p] for p in outer],
                    "openings": [
                        {
                            "id": f"{story}-O{idx + 1:02d}",
                            "points": [pt_by_xy[p] for p in h],
                        }
                        for idx, h in enumerate(holes)
                    ],
                }
            )
        except (_StoryExcluded, KeyError, ValueError, IndexError, TypeError, ZeroDivisionError) as exc:
            excluded_stories.append({"story": story, "reason": str(exc) or type(exc).__name__})

    if not plan_stories:
        raise SourceError("PHASE2_FLOOR_OPENING_PLAN_EMPTY")

    payload: dict[str, Any] = {
        "schema": FLOOR_OPENING_PLAN_SCHEMA,
        "model_export_sha256": export_sha,
        "inventory_complete": True,
        "stories": plan_stories,
        "excluded_stories": excluded_stories,
    }
    if input_sha256 is not None:
        payload["input_sha256"] = input_sha256
    return payload
