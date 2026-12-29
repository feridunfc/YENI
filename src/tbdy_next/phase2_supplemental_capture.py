"""Phase 2 supplemental ETABS capture.

Extends the existing read-only ETABS gateway to capture the remaining
Phase 2 supplemental tables in one session cryptographically bound to the
parent capture.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping as MappingABC, Sequence
from pathlib import Path
from typing import Any, Mapping

from .engineering.analysis_archive import _archive_bytes
from .etabs_geometry import capture_column_full_precision_geometry
from .etabs_source_gateway_windows import (
    DisplaySelectionRestoreError,
    SourceError,
    capture,
    model_file,
    seal,
    selected_combinations,
    set_combinations,
    verify,
)
from .frame_force_capture import capture_frame_forces
from .case_roles import REFERENCE_FAMILY_CASE_ROLES, resolve_case_roles
from .model_profile import load_model_profile, resolve_model_profile

_TEMPLATE_PROFILE = load_model_profile("YENI_TEMPLATE_V1")
_TEMPLATE_ROLES = _TEMPLATE_PROFILE["case_roles"]
EQUIVALENT_STATIC_CASES = (
    _TEMPLATE_PROFILE["equivalent_static_cases"]["X"],
    _TEMPLATE_PROFILE["equivalent_static_cases"]["Y"],
    REFERENCE_FAMILY_CASE_ROLES["spectrum_case_x"],
    REFERENCE_FAMILY_CASE_ROLES["spectrum_case_y"],
)
EQUIVALENT_STATIC_TABLES = (
    "Base Reactions",
    "Story Forces",
    "Load Case Definitions - Response Spectrum",
    "Section Cut Forces - Analysis",
)
BEAM_SLS_COMBINATIONS = (
    _TEMPLATE_ROLES["gravity_service_combination"],
    *_TEMPLATE_PROFILE["dead_load_patterns"],
    REFERENCE_FAMILY_CASE_ROLES["live_load_pattern"],
)
SHELL_COMBINATIONS = (
    _TEMPLATE_ROLES["gravity_service_combination"],
    _TEMPLATE_ROLES["gravity_ultimate_combination"],
)
SHELL_CASES = (
    *_TEMPLATE_PROFILE["dead_load_patterns"],
    REFERENCE_FAMILY_CASE_ROLES["live_load_pattern"],
)
SHELL_DIAPHRAGM_RAFT_TABLES = (
    "Slab Property Definitions",
    "Floor Object Connectivity",
    "Area Assignments - Springs",
    "Element Forces - Area Shells",
    "Joint Displacements",
    "Joint Reactions",
    "Joint Assignments - Restraints",
    "Element Joint Forces - Areas",
    "Diaphragm Definitions",
    "Area Assignments - Diaphragms",
    "Joint Assignments - Diaphragms",
    "Section Cut Forces - Analysis",
)
BEAM_SLS_SCHEMA = "tbdy.next.phase2-beam-sls-forces.v1"
SHELL_RAFT_SCHEMA = "tbdy.next.phase2-shell-diaphragm-raft.v1"
MANIFEST_SCHEMA = "tbdy.next.phase2-supplemental-manifest.v1"
TARGETED_CAPTURE_SCHEMA = "tbdy.next.phase2-targeted-restraints-reactions-precision.v1"

_SHA256_HEX_LENGTH = 64


def _is_sha256(value: Any) -> bool:
    if not isinstance(value, str) or len(value) != _SHA256_HEX_LENGTH:
        return False
    return all(ch in "0123456789abcdefABCDEF" for ch in value)


def _sha256_hexdigest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _live_edb_sha256(sap: Any) -> str:
    try:
        path = Path(model_file(sap))
        if path.suffix.lower() == ".$et":
            edb_path = path.with_suffix(".EDB")
            if not edb_path.exists():
                lower_edb_path = path.with_suffix(".edb")
                if lower_edb_path.exists():
                    edb_path = lower_edb_path
            path = edb_path
        return _sha256_hexdigest(path.read_bytes())
    except OSError as exc:
        raise SourceError("LIVE_MODEL_FILE_UNREADABLE") from exc


def _with_combinations(
    db: Any,
    target_combos: Sequence[str],
    action: Callable[[], Any],
) -> Any:
    """Run an action with a temporary response-combination display selection."""
    target = tuple(target_combos)
    before = selected_combinations(db)
    changed = set(before) != set(target)
    try:
        if changed:
            set_combinations(db, target)
            if set(selected_combinations(db)) != set(target):
                raise SourceError("COMBINATION_DISPLAY_SELECTION_NOT_CONFIRMED")
        return action()
    finally:
        if changed:
            set_combinations(db, before)
            if set(selected_combinations(db)) != set(before):
                raise DisplaySelectionRestoreError(
                    "COMBINATION_DISPLAY_RESTORE_FAILED"
                )


def generation_from_archive(analysis_archive: Mapping[str, Any]) -> dict[str, str]:
    """Derive the model generation hashes from the parent analysis archive."""
    try:
        observed_edb = analysis_archive["observed_edb_sha256"]
        export_b64 = analysis_archive["model_export_base64"]
        log_b64 = analysis_archive["log_base64"]
    except (KeyError, TypeError) as exc:
        raise SourceError("ARCHIVE_GENERATION_INCOMPLETE") from exc

    if not _is_sha256(observed_edb):
        raise SourceError("ARCHIVE_GENERATION_INCOMPLETE")

    try:
        export_bytes = _archive_bytes(export_b64, 5_000_000)
        log_bytes = _archive_bytes(log_b64, 2_000_000)
    except Exception as exc:
        raise SourceError("ARCHIVE_GENERATION_INCOMPLETE") from exc

    if not isinstance(export_bytes, (bytes, bytearray)) or not export_bytes:
        raise SourceError("ARCHIVE_GENERATION_INCOMPLETE")
    if not isinstance(log_bytes, (bytes, bytearray)) or not log_bytes:
        raise SourceError("ARCHIVE_GENERATION_INCOMPLETE")

    return {
        "edb_sha256": str(observed_edb).lower(),
        "export_sha256": _sha256_hexdigest(bytes(export_bytes)),
        "solver_log_sha256": _sha256_hexdigest(bytes(log_bytes)),
    }


def extract_beam_ids(parent_payload: Mapping[str, Any]) -> tuple[str, ...]:
    """Extract unique beam member names from the parent geometry capture."""
    try:
        rows = parent_payload["geometry_capture"]["tables"]["BEAM_CONNECTIVITY"]["rows"]
    except (KeyError, TypeError) as exc:
        raise SourceError("PARENT_BEAM_CONNECTIVITY_MISSING") from exc

    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)):
        raise SourceError("PARENT_BEAM_CONNECTIVITY_MISSING")

    beam_ids: set[str] = set()
    for row in rows:
        if not isinstance(row, MappingABC):
            continue
        unique_name = row.get("UniqueName")
        if unique_name is None:
            continue
        name = str(unique_name).strip()
        if name:
            beam_ids.add(name)

    if not beam_ids:
        raise SourceError("PARENT_BEAM_CONNECTIVITY_MISSING")
    return tuple(sorted(beam_ids))


def _catalog_names(raw: Any) -> list[str]:
    """Extract a name list from an ETABS GetNameList(0, []) result."""
    if not isinstance(raw, (tuple, list)) or len(raw) < 3:
        raise SourceError("ETABS_NAME_LIST_MALFORMED")

    names = raw[1]
    ret = raw[2]
    if ret != 0:
        raise SourceError("ETABS_NAME_LIST_FAILED")
    if not isinstance(names, (tuple, list)):
        raise SourceError("ETABS_NAME_LIST_MALFORMED")

    return [str(name) for name in names if str(name)]


def _sealed_sha256(packet: Mapping[str, Any]) -> str:
    """Return the packet digest, preferring the gateway payload_sha256 digest."""
    for key in ("payload_sha256", "sha256"):
        sealed_digest = packet.get(key)
        if _is_sha256(sealed_digest):
            return str(sealed_digest).lower()

    canonical = json.dumps(
        packet,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    return _sha256_hexdigest(canonical)


def _row_count(info: Any) -> int:
    if isinstance(info, MappingABC):
        row_count = info.get("row_count")
        if isinstance(row_count, int) and row_count >= 0:
            return row_count
        rows = info.get("rows")
        if isinstance(rows, Sequence) and not isinstance(rows, (str, bytes)):
            return len(rows)
    if isinstance(info, Sequence) and not isinstance(info, (str, bytes)):
        return len(info)
    return 0


def _status(info: Any) -> str:
    if isinstance(info, MappingABC):
        status = info.get("status")
        if isinstance(status, str) and status:
            return status
        if info.get("error") is not None:
            return "error"
    if info is None:
        return "missing"
    return "captured"


def _summarize_capture(
    capture_payload: Mapping[str, Any],
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    summary: dict[str, dict[str, Any]] = {}
    not_found: list[str] = []

    tables = capture_payload.get("table_reads")
    if not isinstance(tables, MappingABC):
        tables = capture_payload.get("tables")
    if isinstance(tables, MappingABC):
        for name, info in tables.items():
            summary[str(name)] = {
                "status": _status(info),
                "row_count": _row_count(info),
            }

    raw_not_found = capture_payload.get("table_queries_not_found")
    if isinstance(raw_not_found, Sequence) and not isinstance(raw_not_found, (str, bytes)):
        not_found = [str(name) for name in raw_not_found if str(name)]

    return summary, not_found


def capture_phase2_supplemental_bundle(
    sap: Any,
    parent_payload: Mapping[str, Any],
    parent_input_sha256: str,
    analysis_archive: Mapping[str, Any],
    *,
    max_rows: int = 2_000_000,
    capture_fn: Any = capture,
    frame_force_fn: Any = capture_frame_forces,
) -> dict[str, dict[str, Any]]:
    """Capture all Phase 2 supplemental artifacts in one read-only session."""
    if sap.GetModelIsLocked() is not True:
        raise SourceError("MODEL_NOT_LOCKED")
    if sap.GetPresentUnits() != 6:
        raise SourceError("ETABS_UNITS_NOT_KN_M_C")

    generation = generation_from_archive(analysis_archive)

    if _live_edb_sha256(sap) != generation["edb_sha256"]:
        raise SourceError("LIVE_MODEL_SHA256_MISMATCH")

    defined_cases = _catalog_names(sap.LoadCases.GetNameList(0, []))
    defined_combos = _catalog_names(sap.RespCombo.GetNameList(0, []))

    prof = resolve_model_profile(parent_payload.get("model_profile"))
    roles = (
        resolve_case_roles(parent_payload.get("case_roles"))
        if parent_payload.get("case_roles") is not None
        else prof["case_roles"]
    )
    sls_name = roles["gravity_service_combination"]
    uls_name = roles["gravity_ultimate_combination"]
    from .engineering.equivalent_storey_forces import discover_equivalent_static_cases

    spectrum_cases = [roles["spectrum_case_x"], roles["spectrum_case_y"]]
    two_stage = prof.get("two_stage_basement_spectrum")
    if isinstance(two_stage, MappingABC):
        spectrum_cases.extend(
            two_stage[k] for k in ("lower_x", "lower_y", "upper_x", "upper_y") if two_stage.get(k)
        )
    eq_cfg = prof.get("equivalent_static_cases")
    if isinstance(eq_cfg, MappingABC):
        eq_x = eq_cfg["X"]
        eq_y = eq_cfg["Y"]
        eq_allowed = (eq_x, eq_y, *spectrum_cases)
        eq_cases = tuple(c for c in defined_cases if c in eq_allowed)
        if eq_x not in eq_cases or eq_y not in eq_cases:
            raise SourceError("EQUIVALENT_STATIC_CASES_MISSING")
    else:
        discovered = discover_equivalent_static_cases(defined_cases, spectrum_cases)
        eq_allowed = (*discovered, *spectrum_cases) if discovered else tuple(spectrum_cases)
        eq_cases = tuple(c for c in defined_cases if c in eq_allowed)
        if not eq_cases:
            raise SourceError("SPECTRUM_CASES_MISSING")
    sls_allowed = (sls_name, *prof["dead_load_patterns"], roles["live_load_pattern"])
    shell_allowed = (sls_name, uls_name)
    shell_case_allowed = (*prof["dead_load_patterns"], roles["live_load_pattern"])

    sls_combos = tuple(c for c in defined_combos if c in sls_allowed)
    sls_cases = tuple(c for c in defined_cases if c in sls_allowed)
    if sls_name not in sls_combos:
        raise SourceError("GRAV_SERVICE_COMBINATION_MISSING")

    shell_combos = tuple(c for c in defined_combos if c in shell_allowed)
    if sls_name not in shell_combos or uls_name not in shell_combos:
        raise SourceError("SHELL_COMBINATIONS_MISSING")

    shell_cases = tuple(c for c in defined_cases if c in shell_case_allowed)

    eq_capture = _with_combinations(
        sap.DatabaseTables,
        (),
        lambda: capture_fn(
            sap,
            action="capture",
            exact=EQUIVALENT_STATIC_TABLES,
            cases=eq_cases,
            max_rows=max_rows,
        ),
    )
    eq_packet = seal(
        {
            "generation": generation,
            "solved_cases": list(eq_cases),
            "combinations_restored": True,
            "capture": eq_capture,
        }
    )

    beam_ids = extract_beam_ids(parent_payload)
    beam_sls_raw = frame_force_fn(
        sap,
        members=beam_ids,
        combinations=sls_combos,
        cases=sls_cases,
    )
    beam_sls_packet = seal(
        {
            "schema": BEAM_SLS_SCHEMA,
            "parent_input_sha256": parent_input_sha256,
            "model_sha256": generation["edb_sha256"],
            "generation": generation,
            "requested_combinations": list(sls_combos),
            "requested_cases": list(sls_cases),
            "beam_count": len(beam_ids),
            "force_source": beam_sls_raw,
        }
    )

    shell_capture = _with_combinations(
        sap.DatabaseTables,
        shell_combos,
        lambda: capture_fn(
            sap,
            action="capture",
            exact=SHELL_DIAPHRAGM_RAFT_TABLES,
            cases=shell_cases,
            max_rows=max_rows,
        ),
    )
    shell_packet = seal(
        {
            "schema": SHELL_RAFT_SCHEMA,
            "parent_input_sha256": parent_input_sha256,
            "model_sha256": generation["edb_sha256"],
            "generation": generation,
            "combinations": list(shell_combos),
            "cases": list(shell_cases),
            "tables": shell_capture,
        }
    )

    if sap.GetPresentUnits() != 6:
        raise SourceError("ETABS_UNITS_NOT_KN_M_C")
    if _live_edb_sha256(sap) != generation["edb_sha256"]:
        raise SourceError("LIVE_MODEL_SHA256_CHANGED")

    eq_summary, eq_not_found = _summarize_capture(eq_capture)
    shell_summary, shell_not_found = _summarize_capture(shell_capture)

    table_summary = {**eq_summary, **shell_summary}
    table_queries_not_found = sorted(set(eq_not_found + shell_not_found))

    manifest = seal(
        {
            "schema": MANIFEST_SCHEMA,
            "parent_input_sha256": parent_input_sha256,
            "generation": generation,
            "equivalent_static_sha256": _sealed_sha256(eq_packet),
            "beam_sls_sha256": _sealed_sha256(beam_sls_packet),
            "shell_diaphragm_raft_sha256": _sealed_sha256(shell_packet),
            "table_summary": table_summary,
            "table_queries_not_found": table_queries_not_found,
            "engineering_release": "NOT_READY",
        }
    )

    return {
        "equivalent_static_tables": eq_packet,
        "beam_sls_forces": beam_sls_packet,
        "shell_diaphragm_raft": shell_packet,
        "manifest": manifest,
    }


def _read_raft_com_displ_and_react(
    sap: Any,
    comp_cases: Sequence[str],
    all_mat_nodes: set[str],
) -> tuple[dict[str, dict[str, float]], dict[str, dict[str, list[float]]]]:
    if not sap.GetModelIsLocked():
        raise SourceError("ETABS_MODEL_UNLOCKED")
    if sap.GetPresentUnits() != 6:
        raise SourceError("ETABS_UNITS_NOT_KN_M")

    def _is_selected(result: Any) -> bool:
        if isinstance(result, (tuple, list)):
            return bool(result[0]) if result else False
        return bool(result)

    all_cases = _catalog_names(sap.LoadCases.GetNameList(0, []))
    all_combos = _catalog_names(sap.RespCombo.GetNameList(0, []))
    saved_cases = [
        c for c in all_cases
        if _is_selected(sap.Results.Setup.GetCaseSelectedForOutput(c))
    ]
    saved_combos = [
        c for c in all_combos
        if _is_selected(sap.Results.Setup.GetComboSelectedForOutput(c))
    ]

    target_set = {str(c) for c in comp_cases}
    uz_map: dict[str, dict[str, float]] = {}
    react_map: dict[str, dict[str, list[float]]] = {}

    try:
        sap.Results.Setup.DeselectAllCasesAndCombosForOutput()
        for c in comp_cases:
            sap.Results.Setup.SetCaseSelectedForOutput(c, True)

        raw_d = sap.Results.JointDispl(
            "All", 2, 0, [], [], [], [], [], [], [], [], [], [], []
        )
        if raw_d[-1] != 0:
            raise SourceError("ETABS_JOINT_DISPL_READ_FAILED")
        n_d, _obj, elms, lcs, stypes, snums, _u1, _u2, u3s, _r1, _r2, _r3, _ret = raw_d
        for i in range(int(n_d)):
            node = str(elms[i])
            case = str(lcs[i])
            if (
                node in all_mat_nodes
                and case in target_set
                and str(stypes[i]) == "Single Value"
                and int(round(float(snums[i]))) == 0
            ):
                uz_map.setdefault(node, {})[case] = float(u3s[i])

        raw_r = sap.Results.JointReact(
            "All", 2, 0, [], [], [], [], [], [], [], [], [], [], []
        )
        if raw_r[-1] != 0:
            raise SourceError("ETABS_JOINT_REACT_READ_FAILED")
        n_r, _obj, elms, lcs, stypes, snums, f1s, f2s, f3s, m1s, m2s, m3s, _ret = raw_r
        for i in range(int(n_r)):
            node = str(elms[i])
            case = str(lcs[i])
            if (
                node in all_mat_nodes
                and case in target_set
                and str(stypes[i]) == "Single Value"
                and int(round(float(snums[i]))) == 0
            ):
                react_map.setdefault(node, {})[case] = [
                    float(f1s[i]),
                    float(f2s[i]),
                    float(f3s[i]),
                    float(m1s[i]),
                    float(m2s[i]),
                    float(m3s[i]),
                ]
    finally:
        sap.Results.Setup.DeselectAllCasesAndCombosForOutput()
        for c in saved_cases:
            sap.Results.Setup.SetCaseSelectedForOutput(c, True)
        for c in saved_combos:
            sap.Results.Setup.SetComboSelectedForOutput(c, True)

    return uz_map, react_map


def _raft_mesh_support_areas(source_payload: Mapping[str, Any], *, exact_xyz: Mapping[str, Sequence[float]] | None = None):
    from collections import defaultdict
    from .engineering.column_clear_length import _index, _records
    from .engineering.raft_contact import corner_areas
    from .etabs_geometry import SLAB_PROPERTIES

    r10 = source_payload["column_axial"]["r10_source"]["table_reads"]
    geom = (source_payload.get("vs06_b1_geometry_source") or {}).get("table_reads") or r10
    assigns = _records(geom, "Area Assignments - Section Properties", "UniqueName Label Story PropType SectProp")
    props = _index(_records(r10, SLAB_PROPERTIES, "Name PropType"), "Name")
    mat_ids = [a["UniqueName"] for a in assigns if props.get(a["SectProp"], {}).get("PropType") == "Mat"]
    elements = _records(r10, "Objects and Elements - Areas", "ObjName ElmName ElmJt1 ElmJt2 ElmJt3 ElmJt4")
    xyz_rows = _index(_records(r10, "Objects and Elements - Joints", "ElmName GlobalX GlobalY GlobalZ"), "ElmName")
    xyz = {
        k: (
            [float(exact_xyz[k][0]), float(exact_xyz[k][1]), float(exact_xyz[k][2])]
            if exact_xyz and k in exact_xyz
            else [float(v["GlobalX"]), float(v["GlobalY"]), float(v["GlobalZ"])]
        )
        for k, v in xyz_rows.items()
    }

    mat_node_area: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    global_support_area: dict[str, float] = defaultdict(float)
    for mid in mat_ids:
        for e in elements:
            if e.get("ObjName") != mid:
                continue
            nodes = [e[k] for k in ("ElmJt1", "ElmJt2", "ElmJt3", "ElmJt4") if e.get(k) not in (None, "", "None")]
            if not nodes:
                continue
            for n, area in zip(nodes, corner_areas([xyz[n] for n in nodes]), strict=True):
                mat_node_area[mid][n] += float(area)
                global_support_area[n] += float(area)
    return mat_ids, mat_node_area, global_support_area, xyz


def _raft_hash_original_files(model_dir: Path, stem: str, exts: Sequence[str]) -> dict[str, str]:
    root = Path(model_dir)
    result: dict[str, str] = {}
    for ext in exts:
        name = f"{stem}.{ext}"
        path = root / name
        if path.exists():
            result[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def _raft_base_control(source_payload: Mapping[str, Any]) -> dict[str, Any]:
    roles = resolve_case_roles(source_payload.get("case_roles"))
    roots = [
        ((source_payload.get("r08_second_order_source") or {}).get("weight_source") or {}),
        (source_payload.get("analysis_sources") or {}),
        (((source_payload.get("pier_section_forces") or {}).get("read") or {}).get("wall_modes") or {}),
    ]
    rows: list[Mapping[str, Any]] = []
    for root in roots:
        tables = root.get("table_reads") or root.get("tables") or {}
        if isinstance(tables, Mapping):
            tbl = tables.get("Base Reactions")
            if isinstance(tbl, Mapping) and isinstance(tbl.get("rows"), list):
                rows.extend(tbl["rows"])
    if not rows:
        raise SourceError("RAFT_BASE_CONTROL_MISSING")
    chosen = next((r for r in rows if r.get("OutputCase") == roles["spectrum_case_x"]), None)
    if chosen is None:
        chosen = next((r for r in rows if r.get("OutputCase") and r.get("OutputCase") != "Modal"), None)
    if chosen is None:
        raise SourceError("RAFT_BASE_CONTROL_MISSING")
    return {
        "case": chosen["OutputCase"],
        "xyz_m": [float(chosen["X"]), float(chosen["Y"]), float(chosen["Z"])],
        "values": [float(chosen[k]) for k in ("FX", "FY", "FZ", "MX", "MY", "MZ")],
    }


def build_phase2_raft_packets(
    *,
    source_payload: Mapping[str, Any],
    input_sha256: str,
    model_dir: Path,
    uz_map: Mapping[str, Mapping[str, float]],
    react_map: Mapping[str, Mapping[str, Sequence[float]]],
    contact_area_id: str = "9A",
    punching_area_id: str = "9A",
    punching_column_id: str = "220",
    punching_node: str = "929",
    contact_case: str | None = None,
    punching_case: str | None = None,
    steel_material: str = "DefaultRebar_500",
    clear_cover_mm: float = 50.0,
    diameter_mm: float = 20.0,
    spacing_mm: float = 150.0,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    import base64
    import zlib
    from pathlib import PureWindowsPath
    from .engineering.analysis_archive import _archive_bytes
    from .engineering.mixed_demands import linear_coefficients, native_graph
    from .engineering.raft_joint_transfer import original_joint_dofs

    stem = PureWindowsPath(source_payload["capture_metadata"]["model_filename"]).stem
    exts = ("EDB", "LOG", "OUT", "Y", "Y_", "Y$$", "Y00", "Y01", "Y02", "Y03", "Y04", "K_E", "K_G")
    original_files = _raft_hash_original_files(Path(model_dir), stem, exts)
    edb_key = f"{stem}.EDB"
    observed_edb_sha = source_payload["analysis_archive"]["observed_edb_sha256"]
    if original_files.get(edb_key) != observed_edb_sha:
        raise SourceError("RAFT_ORIGINAL_EDB_SHA_MISMATCH")

    model_sha = original_files[edb_key]
    export_sha = hashlib.sha256(
        _archive_bytes(source_payload["analysis_archive"]["model_export_base64"], 64_000_000)
    ).hexdigest()
    manifest_sha = hashlib.sha256(
        json.dumps(original_files, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    base_control = _raft_base_control(source_payload)

    _, cases_meta, graph = native_graph(source_payload)
    roles = resolve_case_roles(source_payload.get("case_roles"))
    contact_case = contact_case if contact_case is not None else roles["gravity_service_combination"]
    punching_case = punching_case if punching_case is not None else roles["gravity_ultimate_combination"]
    contact_cases = sorted(linear_coefficients(contact_case, graph, cases_meta))
    punching_cases = sorted(linear_coefficients(punching_case, graph, cases_meta))
    files_b64 = {
        ext: base64.b64encode(zlib.compress((Path(model_dir) / f"{stem}.{ext}").read_bytes())).decode("ascii")
        for ext in ("OUT", "Y_", "K_E", "K_G")
    }
    dofs = original_joint_dofs({"files": files_b64}, original_files)
    exact_xyz = {name: coords for name, (_ord, coords) in dofs[0].items()} if dofs is not None else None
    mat_ids, mat_node_area, global_support_area, xyz = _raft_mesh_support_areas(source_payload, exact_xyz=exact_xyz)

    def _mat_joints(mid: str, clist: Sequence[str]) -> dict[str, Any]:
        joints: dict[str, Any] = {}
        for n in sorted(mat_node_area.get(mid, {})):
            if n not in xyz or n not in uz_map or n not in react_map:
                raise SourceError(f"RAFT_MISSING_NODE_DATA:{n}")
            cases: dict[str, list[float]] = {}
            for c in clist:
                if c not in uz_map[n] or c not in react_map[n] or len(react_map[n][c]) < 3:
                    raise SourceError(f"RAFT_MISSING_NODE_DATA:{n}:{c}")
                cases[c] = [float(uz_map[n][c]), float(react_map[n][c][2])]
            joints[n] = {
                "xyz_m": xyz[n],
                "support_area_m2": float(global_support_area[n]),
                "cases": cases,
            }
        return joints

    contact_nodes = mat_node_area.get(contact_area_id, {})
    total_area = sum(float(v) for v in contact_nodes.values())
    if total_area <= 0.0:
        raise SourceError("RAFT_CONTACT_AREA_MISSING")
    reference_m = [
        sum(float(a) * xyz[n][idx] for n, a in contact_nodes.items()) / total_area
        for idx in range(3)
    ]

    common = {
        "input_sha256": input_sha256,
        "model_sha256": model_sha,
        "solved_sha256": model_sha,
        "export_sha256": export_sha,
        "original_files": original_files,
        "base_control": base_control,
        "axes": "Global",
        "units": "kN,m",
        "step_type": "Single Value",
        "step_number": 0,
    }
    contact_packet = {
        **common,
        "schema": "tbdy.next.raft-contact-source.v1",
        "source_manifest_sha256": manifest_sha,
        "case": contact_case,
        "area_id": contact_area_id,
        "reference_m": reference_m,
        "joints": _mat_joints(contact_area_id, contact_cases),
    }
    punching_packet = {
        **common,
        "schema": "tbdy.next.raft-punching-source.v1",
        "case": punching_case,
        "area_id": punching_area_id,
        "column_id": punching_column_id,
        "node": punching_node,
        "steel_material": steel_material,
        "clear_cover_mm": float(clear_cover_mm),
        "diameter_mm": float(diameter_mm),
        "spacing_mm": float(spacing_mm),
        "layers": "X_OUTER_Y_INNER_TOUCHING_BOTH_FACES",
        "joints": _mat_joints(punching_area_id, punching_cases),
        "enclosed_joint_actions": {
            "node": punching_node,
            "cases": {
                c: {
                    "physical_joint_load": [0.0] * 6,
                    "ground_joint_load": [0.0] * 6,
                    "physical_point_spring": [0.0] * 6,
                    "ground_point_spring": [0.0] * 6,
                    "physical_reaction": [float(react_map[punching_node][c][0]), float(react_map[punching_node][c][1]), 0.0, 0.0, 0.0, 0.0],
                    "ground_reaction": [0.0, 0.0, float(react_map[punching_node][c][2]), 0.0, 0.0, 0.0],
                }
                for c in punching_cases
            },
        },
    }
    column_packet = {
        **common,
        "schema": "tbdy.next.raft-column-inventory.v1",
        "case": punching_case,
        "steel_material": steel_material,
        "clear_cover_mm": float(clear_cover_mm),
        "diameter_mm": float(diameter_mm),
        "spacing_mm": float(spacing_mm),
        "layers": "X_OUTER_Y_INNER_TOUCHING_BOTH_FACES",
        "mats": {mid: _mat_joints(mid, punching_cases) for mid in mat_ids},
        "files": files_b64,
        "joints": {},
    }
    if dofs is not None:
        names, ranges, _ = dofs
        range_intervals = sorted(
            (names[a][0], names[b][0], a, b)
            for (a, b) in ranges
            if a in names and b in names
        )
        for n in sorted(global_support_area):
            if n in names and n in react_map:
                match = next(((a, b) for lo, hi, a, b in range_intervals if lo <= names[n][0] <= hi), None)
                if match is not None:
                    a, b = match
                    column_packet["joints"][n] = {
                        "range": [a, b],
                        "cases": {
                            c: {
                                "joint": [0.0] * 6,
                                "point_spring": [0.0] * 6,
                                "restraint": [float(react_map[n][c][0]), float(react_map[n][c][1]), 0.0, 0.0, 0.0, 0.0],
                                "spring_ends": {"soil": [0.0, 0.0, -float(react_map[n][c][2]), 0.0, 0.0, 0.0]},
                            }
                            for c in punching_cases
                        },
                    }
    return contact_packet, punching_packet, column_packet


def capture_phase2_raft_bundle(
    sap: Any,
    *,
    source_payload: Mapping[str, Any],
    input_sha256: str,
    model_dir: Path,
    out_dir: Path,
    contact_case: str | None = None,
    punching_case: str | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    from .engineering.mixed_demands import linear_coefficients, native_graph

    roles = resolve_case_roles(source_payload.get("case_roles"))
    contact_case = contact_case if contact_case is not None else roles["gravity_service_combination"]
    punching_case = punching_case if punching_case is not None else roles["gravity_ultimate_combination"]
    _, cases_meta, graph = native_graph(source_payload)
    comp_cases = sorted(
        set(linear_coefficients(contact_case, graph, cases_meta))
        | set(linear_coefficients(punching_case, graph, cases_meta))
    )
    _mat_ids, _, global_support_area, _ = _raft_mesh_support_areas(source_payload)
    uz_map, react_map = _read_raft_com_displ_and_react(sap, comp_cases, set(global_support_area))
    contact_pkt, punching_pkt, column_pkt = build_phase2_raft_packets(
        source_payload=source_payload,
        input_sha256=input_sha256,
        model_dir=model_dir,
        uz_map=uz_map,
        react_map=react_map,
        contact_case=contact_case,
        punching_case=punching_case,
        **kwargs,
    )
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    files = {
        "raft_contact_source.json": contact_pkt,
        "raft_punching_source.json": punching_pkt,
        "raft_column_source.json": column_pkt,
    }
    for name, payload in files.items():
        (out_path / name).write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    return {
        "out_dir": str(out_path),
        "files": sorted(files),
        "contact_case": contact_case,
        "punching_case": punching_case,
        "joint_counts": {
            "contact": len(contact_pkt.get("joints", {})),
            "punching": len(punching_pkt.get("joints", {})),
            "column": len(column_pkt.get("joints", {})),
        },
    }


def extract_column_ids(parent_payload: Mapping[str, Any]) -> tuple[str, ...]:
    """Extract unique column member names from the parent geometry capture."""
    try:
        rows = parent_payload["geometry_capture"]["tables"]["COLUMN_CONNECTIVITY"]["rows"]
    except (KeyError, TypeError) as exc:
        raise SourceError("PARENT_COLUMN_CONNECTIVITY_MISSING") from exc
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)):
        raise SourceError("PARENT_COLUMN_CONNECTIVITY_MISSING")
    col_ids: set[str] = set()
    for row in rows:
        if not isinstance(row, MappingABC):
            continue
        nm = str(row.get("UniqueName") or "").strip()
        if nm:
            col_ids.add(nm)
    if not col_ids:
        raise SourceError("PARENT_COLUMN_CONNECTIVITY_MISSING")
    return tuple(sorted(col_ids))


def capture_targeted_live_precision_and_restraints(
    sap: Any,
    parent_payload: Mapping[str, Any],
    parent_input_sha256: str,
    analysis_archive: Mapping[str, Any],
    *,
    max_rows: int = 500_000,
    capture_fn: Any = capture,
    precision_fn: Any = capture_column_full_precision_geometry,
) -> dict[str, Any]:
    """Capture ONLY restraints, static joint reactions, and float64 column geometry in one read-only session."""
    if sap.GetModelIsLocked() is not True:
        raise SourceError("MODEL_NOT_LOCKED")
    if sap.GetPresentUnits() != 6:
        raise SourceError("ETABS_UNITS_NOT_KN_M_C")

    generation = generation_from_archive(analysis_archive)
    if _live_edb_sha256(sap) != generation["edb_sha256"]:
        raise SourceError("LIVE_MODEL_SHA256_MISMATCH")

    defined_combos = _catalog_names(sap.RespCombo.GetNameList(0, []))
    col_ids = extract_column_ids(parent_payload)

    # Prefer static/gravity combinations for direct V33 joint reactions (never Max/Min envelopes).
    candidate_combos: list[str] = []
    plan_groups = (
        ((parent_payload.get("column_axial") or {}).get("combination_plan") or {})
        .get("design_assignment", {})
        .get("groups", {})
    )
    if isinstance(plan_groups, MappingABC):
        for nm in plan_groups.get("gravity") or ():
            s = str(nm or "").strip()
            if s and s in defined_combos and s not in candidate_combos:
                candidate_combos.append(s)
    if not candidate_combos:
        prof = resolve_model_profile(parent_payload.get("model_profile"))
        roles = (
            resolve_case_roles(parent_payload.get("case_roles"))
            if parent_payload.get("case_roles") is not None
            else prof["case_roles"]
        )
        for key in ("gravity_ultimate_combination", "gravity_service_combination"):
            nm = str(roles.get(key) or "").strip()
            if nm and nm in defined_combos and nm not in candidate_combos:
                candidate_combos.append(nm)
    reaction_combos = tuple(candidate_combos)

    db = sap.DatabaseTables
    restraints_capture = capture_fn(
        sap,
        action="capture",
        exact=("Joint Assignments - Restraints",),
        cases=(),
        max_rows=max_rows,
    )
    if reaction_combos:
        reactions_capture = _with_combinations(
            db,
            reaction_combos,
            lambda: capture_fn(
                sap,
                action="capture",
                exact=("Joint Reactions",),
                cases=(),
                max_rows=max_rows,
            ),
        )
    else:
        reactions_capture = capture_fn(
            sap,
            action="capture",
            exact=("Joint Reactions",),
            cases=(),
            max_rows=max_rows,
        )

    precision_geom = precision_fn(sap, col_ids)

    if sap.GetModelIsLocked() is not True:
        raise SourceError("MODEL_UNLOCKED_AFTER_CAPTURE")
    if sap.GetPresentUnits() != 6:
        raise SourceError("ETABS_UNITS_CHANGED_AFTER_CAPTURE")

    # Compute aggregate display-vs-native delta stats (no raw member IDs in summary)
    disp_lengths: dict[str, float] = {}
    for row in parent_payload["geometry_capture"]["tables"]["COLUMN_CONNECTIVITY"]["rows"]:
        if isinstance(row, MappingABC) and row.get("UniqueName") and row.get("Length") not in (None, ""):
            try:
                disp_lengths[str(row["UniqueName"]).strip()] = float(row["Length"])
            except (TypeError, ValueError):
                pass
    length_deltas: list[float] = []
    for uid, obs in (precision_geom.get("observations") or {}).items():
        if uid in disp_lengths and isinstance(obs, MappingABC):
            try:
                length_deltas.append(abs(float(obs["length_m"]) - disp_lengths[uid]))
            except (KeyError, TypeError, ValueError):
                pass

    r_table_reads = restraints_capture.get("table_reads") or restraints_capture.get("tables") or {}
    jr_table_reads = reactions_capture.get("table_reads") or reactions_capture.get("tables") or {}
    summary = {
        "restraints_row_count": _row_count(r_table_reads.get("Joint Assignments - Restraints")),
        "reactions_row_count": _row_count(jr_table_reads.get("Joint Reactions")),
        "reaction_combination_count": len(reaction_combos),
        "column_count": precision_geom.get("column_count", 0),
        "column_precision_captured_count": precision_geom.get("captured_count", 0),
        "column_precision_error_count": precision_geom.get("error_count", 0),
        "max_length_delta_vs_display_m": max(length_deltas) if length_deltas else None,
        "nonzero_length_delta_count": sum(1 for d in length_deltas if d > 0.0),
    }

    return seal({
        "schema": TARGETED_CAPTURE_SCHEMA,
        "parent_input_sha256": str(parent_input_sha256).lower(),
        "generation": generation,
        "reaction_combinations": list(reaction_combos),
        "restraints_capture": restraints_capture,
        "reactions_capture": reactions_capture,
        "column_full_precision_geometry": precision_geom,
        "summary": summary,
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    })
