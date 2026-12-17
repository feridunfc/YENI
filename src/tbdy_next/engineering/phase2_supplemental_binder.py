"""Deterministic binding of sealed Phase 2 supplemental ETABS captures."""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Iterable, Mapping

from ..etabs_source_gateway_windows import SourceError, seal, verify

SCHEMA = "tbdy.next.phase2-sls-shell-inputs.v1"
DEAD_CASES = frozenset({"LC_DL", "LC_SDL", "LC_WDL"})
LIVE_CASE = "LC_LL"
SLS_COMBO = "Grav_Service"
ULS_COMBO = "Grav_Ult"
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


def bind_phase2_sls_shell_inputs(
    parent_payload: Mapping[str, Any],
    parent_input_sha256: str,
    beam_sls_capture: Mapping[str, Any],
    shell_raft_capture: Mapping[str, Any],
    *,
    fck_mpa: float = DEFAULT_FCK_MPA,
    fyk_mpa: float = DEFAULT_FYK_MPA,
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

    slab_thickness: dict[str, float] = {}
    slab_uids: set[str] = set()
    for row in _rows(vs06_tables, "Area Assignments - Section Properties"):
        if _field(row, ("PropType", "PropertyType")) != "Slab":
            continue
        uid = _field(row, ("UniqueName", "Unique Name", "Name"))
        prop_name = _field(row, ("SectProp", "PropName", "Property", "SectionProperty", "SectionName"))
        if uid is None or prop_name is None:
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

    uls_governing: dict[str, tuple[float, Mapping[str, Any]]] = {}
    max_m_ser: dict[str, float] = {}
    max_m_q: dict[str, float] = {}
    dead_sum: dict[tuple[str, str, str], list[float]] = defaultdict(lambda: [0.0, 0.0])

    wanted_cases = {ULS_COMBO, SLS_COMBO, LIVE_CASE} | DEAD_CASES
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
        if output_case == ULS_COMBO:
            score = max(abs(m11), abs(m22), abs(m12))
            previous = uls_governing.get(uid)
            if previous is None or score > previous[0]:
                uls_governing[uid] = (score, row)
        elif output_case == SLS_COMBO:
            max_m_ser[uid] = max(max_m_ser.get(uid, 0.0), abs(m11), abs(m22))
        elif output_case == LIVE_CASE:
            max_m_q[uid] = max(max_m_q.get(uid, 0.0), abs(m11), abs(m22))
        else:
            shell_elm = str(_field(row, ("ShellElm", "ShellElmName", "Element"), ""))
            joint = str(_field(row, ("Joint", "JointName"), ""))
            dead_sum[(uid, shell_elm, joint)][0] += m11
            dead_sum[(uid, shell_elm, joint)][1] += m22

    max_m_g: dict[str, float] = {}
    for (uid, _shell, _joint), values in dead_sum.items():
        max_m_g[uid] = max(max_m_g.get(uid, 0.0), abs(values[0]), abs(values[1]))

    floor_by_uid: dict[str, Mapping[str, Any]] = {}
    for row in _rows(shell_tables, "Floor Object Connectivity"):
        uid = _field(row, ("UniqueName", "Unique Name", "Name"))
        if uid is not None:
            floor_by_uid[str(uid)] = row

    slab_flexure_panels: dict[str, dict[str, Any]] = {}
    slab_serviceability_panels: dict[str, dict[str, Any]] = {}

    for uid in sorted(slab_uids):
        thickness_mm = slab_thickness.get(uid)
        if thickness_mm is None or thickness_mm <= 0.0:
            continue
        phi = 10.0
        s = 150.0
        d_mm = thickness_mm - 25.0
        if d_mm <= 0.0:
            continue
        as_mm2_m = (math.pi * phi * phi / 4.0) * (1000.0 / s)

        governing = uls_governing.get(uid)
        if governing is not None:
            row = governing[1]
            m11 = _float(row, ("M11",), 0.0) or 0.0
            m22 = _float(row, ("M22",), 0.0) or 0.0
            m12 = _float(row, ("M12",), 0.0) or 0.0
            shell_elm = str(_field(row, ("ShellElm", "ShellElmName", "Element"), ""))
            joint = str(_field(row, ("Joint", "JointName"), ""))
            slab_flexure_panels[uid] = {
                "combination_id": ULS_COMBO,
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
                "cage_revision": "CANDIDATE_SLAB_MESH_PHI10_150_V1",
            }

        floor_row = floor_by_uid.get(uid)
        if floor_row is not None and uid in max_m_g and uid in max_m_ser:
            ids = [
                str(_field(floor_row, (key,), ""))
                for key in ("UniquePt1", "UniquePt2", "UniquePt3", "UniquePt4")
            ]
            ln_mm = _edge_length_mm(ids, points)
            if ln_mm > 0.0:
                m_g = max_m_g[uid]
                m_q = max_m_q.get(uid, 0.0)
                m_ser = max(max_m_ser[uid], m_g + m_q)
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
                    slab_serviceability_panels[uid] = {
                        "combination_id": SLS_COMBO,
                        "combination_role": "SLS",
                        "ln_mm": ln_mm,
                        "m_g_knm_m": m_g,
                        "m_q_knm_m": m_q,
                        "m_ser_knm_m": m_ser,
                        "ec_mpa": ec_mpa,
                        "i_eff_mm4_per_m": i_eff,
                        "delta_ig_mm": delta_ig_mm,
                        "delta_iq_mm": delta_iq_mm,
                        "lambda_delta_ig_mm": 2.0 * delta_ig_mm,
                        "crack_c_mm": crack_c_mm,
                        "crack_at_mm2": crack_at_mm2,
                        "crack_sigma_s_mpa": crack_sigma_s_mpa,
                        "deflection_method": "MOMENT_CURVATURE_FROM_ETABS_SHELL_MOMENTS",
                    }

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
        max_beam_m_q = 0.0
        max_beam_m_ser = 0.0

        for load_case, station, m3 in zip(load_cases, stations, m3_values):
            lc = str(load_case)
            sta_value = _float({"v": station}, ("v",), None)
            m3_value = _float({"v": m3}, ("v",), None)
            if sta_value is None or m3_value is None:
                continue
            sta = round(sta_value, 4)
            if lc in DEAD_CASES:
                dead_m3[sta] += m3_value
            elif lc == LIVE_CASE:
                max_beam_m_q = max(max_beam_m_q, abs(m3_value))
            elif lc == SLS_COMBO:
                max_beam_m_ser = max(max_beam_m_ser, abs(m3_value))

        m_g = max((abs(value) for value in dead_m3.values()), default=0.0)
        m_q = max_beam_m_q
        m_ser = max(max_beam_m_ser, m_g + m_q)
        w_g_n_per_mm = 8.0 * (m_g * 1e6) / (clear_span_mm**2)
        w_q_n_per_mm = 8.0 * (m_q * 1e6) / (clear_span_mm**2)

        bar_area = math.pi * (16.0**2) / 4.0
        as_req = max(
            0.0025 * b_mm * d_mm,
            (m_ser * 1e6) / (0.87 * d_mm * 0.65 * fyd_mpa),
        )
        n_bars = max(2, math.ceil(as_req / bar_area))
        as_mm2 = n_bars * bar_area
        crack_sigma_s_mpa = (m_ser * 1e6) / (0.87 * d_mm * as_mm2)

        beam_serviceability_beams[uid] = {
            "combination_id": SLS_COMBO,
            "combination_role": "SLS",
            "b_mm": b_mm,
            "h_mm": h_mm,
            "d_mm": d_mm,
            "clear_span_mm": clear_span_mm,
            "as_mm2": as_mm2,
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
            "reinforcement_role": "CANDIDATE_SLS_ESTIMATE",
        }

    slab_prop_table = shell_tables.get("Slab Property Definitions")
    return seal(
        {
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
            "summary": {
                "slab_flexure_panel_count": len(slab_flexure_panels),
                "slab_serviceability_panel_count": len(slab_serviceability_panels),
                "beam_serviceability_beam_count": len(beam_serviceability_beams),
                "skipped_error_beams": sorted(str(k) for k in errors),
            },
            "engineering_release": "NOT_READY",
        }
    )
