"""Read-only live ETABS pre-flight capture & offline snapshot builder for TBDY-2018 audit gate.

Reuses existing COM attachment (``live_etabs._with_etabs``), table gateway
(``etabs_source_gateway_windows``), model audit owner
(``engineering.model_audit_gate.audit_tbdy_model_preflight``) and ``canonical.digest``.
Never runs analysis, mutates model data, or saves the ETABS model.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import re
from typing import Any

from .canonical import digest
from .engineering.analysis_setup import detect_coupling_beam_uids_from_geometry
from .engineering.generation_proof import verify_analysis_generation_proof
from .engineering.model_audit_gate import (
    GENERIC_PROFILE_ID,
    audit_tbdy_model_by_coefficients,
    audit_tbdy_model_preflight,
)
from .etabs_source_gateway_windows import (
    field_schema,
    read_table,
    seal,
    selected_cases,
    selected_combinations,
    set_cases,
    set_combinations,
)
from .live_etabs import CAPTURE_UNIT_CODE, _with_etabs
from .model_profile import ModelProfileError, detect_model_profile, resolve_model_profile

SCHEMA = "tbdy.next.preflight-live-capture.v1"

_BASEMENT_WALL_KEYWORDS = ("bsmnt", "bodrum", "retain", "perde_alt", "istinat")
_BASEMENT_WALL_CODE_RE = re.compile(r"^ip\d+(?:[^a-z0-9].*)?$")
_MAT_SLAB_PREFIXES = ("radye", "mat_", "mat ", "raft", "temel", "rdt")


def classify_area_property_role(name: str, kind: str) -> str:
    """Classify an ETABS area property into wall, basement_wall, or slab."""
    norm_kind = str(kind or "").strip().casefold()
    if norm_kind == "slab":
        return "slab"
    if norm_kind == "wall":
        folded = str(name or "").strip().casefold()
        if any(kw in folded for kw in _BASEMENT_WALL_KEYWORDS) or _BASEMENT_WALL_CODE_RE.match(folded):
            return "basement_wall"
        return "wall"
    raise ValueError(f"UNKNOWN_AREA_PROPERTY_KIND:{kind}")


def _is_mat_foundation_slab_row(row: Mapping[str, Any]) -> bool:
    if str(row.get("PropType") or "").strip().casefold() == "mat":
        return True
    if str(row.get("SlabType") or "").strip().casefold() == "mat":
        return True
    folded = str(row.get("Name") or "").strip().casefold()
    return folded.startswith(_MAT_SLAB_PREFIXES)


def _assigned_area_property_names(
    area_assignment_rows: Sequence[Mapping[str, Any]] | None,
) -> set[str] | None:
    if area_assignment_rows is None:
        return None
    out: set[str] = set()
    for row in area_assignment_rows:
        val = row.get("SectProp") or row.get("SectionProperty")
        if val not in (None, "", "None", "N.A."):
            out.add(str(val))
    return out


def _to_float_or_none(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _read_optional_table(db: Any, key: str) -> list[dict[str, Any]]:
    try:
        res = read_table(db, key)
    except Exception:
        return []
    if isinstance(res, Mapping) and res.get("status") == "CAPTURED":
        rows = res.get("rows")
        if isinstance(rows, list):
            return rows
    return []


def _read_table_with_status(db: Any, key: str) -> dict[str, Any]:
    """Read a DatabaseTables key and keep EMPTY_TABLE distinct from CAPTURE_ERROR."""
    try:
        res = read_table(db, key)
    except Exception as exc:
        return {
            "table_key": key,
            "status": "CAPTURE_ERROR",
            "rows": [],
            "error": f"{type(exc).__name__}: {exc}",
        }
    if not isinstance(res, Mapping):
        return {
            "table_key": key,
            "status": "CAPTURE_ERROR",
            "rows": [],
            "error": "TABLE_READ_RESULT_MALFORMED",
        }
    status = str(res.get("status") or "CAPTURE_ERROR")
    rows = res.get("rows") if isinstance(res.get("rows"), list) else []
    if status == "CAPTURED":
        return {"table_key": key, "status": "CAPTURED", "rows": rows}
    if status == "EMPTY_TABLE":
        return {"table_key": key, "status": "EMPTY_TABLE", "rows": []}
    return {
        "table_key": key,
        "status": "CAPTURE_ERROR",
        "rows": [],
        "error": res.get("error") or status,
    }


def _available_table_names(db: Any) -> list[str] | None:
    getter = getattr(db, "GetAvailableTables", None)
    if getter is None:
        return None
    try:
        raw = getter()
    except Exception:
        return None
    names: list[str] = []
    if isinstance(raw, (list, tuple)) and len(raw) >= 2 and isinstance(raw[1], (list, tuple)):
        names = [str(x) for x in raw[1]]
    elif isinstance(raw, (list, tuple)):
        names = [str(x) for x in raw if isinstance(x, str)]
    return names or None


def _read_catalog_table_with_status(
    db: Any,
    key: str,
    available: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Read a table while distinguishing catalog-absent from actual CAPTURE_ERROR."""
    if available is not None and key not in available:
        return {"table_key": key, "status": "EMPTY_TABLE", "rows": [], "absent_from_catalog": True}
    res = _read_table_with_status(db, key)
    if (
        available is None
        and res.get("status") == "CAPTURE_ERROR"
        and getattr(db, "GetAvailableTables", None) is None
        and "ETABS_RET_CODE_1" in str(res.get("error") or "")
    ):
        return {"table_key": key, "status": "EMPTY_TABLE", "rows": [], "absent_from_catalog": True}
    return res


def _resolve_canonical_edb_path(model_filename: Any) -> str:
    """Resolve sibling .EDB when ETABS reports a .$et text export path."""
    raw = str(model_filename or "")
    if not raw.strip():
        return raw
    path = Path(raw)
    if path.suffix.lower() == ".$et":
        for ext in (".EDB", ".edb"):
            cand = path.with_suffix(ext)
            if cand.is_file():
                return str(cand)
    return raw


def _discover_seismic_static_cases(
    sap: Any,
    defined_cases: Sequence[str],
    load_pattern_rows: Sequence[Mapping[str, Any]],
    *,
    db: Any = None,
    case_statuses: Mapping[str, int] | None = None,
    available_tables: Sequence[str] | None = None,
) -> list[str]:
    """Discover pure-seismic solved LinearStatic cases via CSI API without project literals."""
    seismic_patterns = {
        str(row["Name"]).strip()
        for row in load_pattern_rows
        if isinstance(row, Mapping)
        and row.get("Name")
        and str(row.get("Type") or "").strip().casefold() in ("quake", "seismic")
    }
    if not seismic_patterns:
        return []

    static_linear = getattr(getattr(sap, "LoadCases", None), "StaticLinear", None)
    get_loads = getattr(static_linear, "GetLoads", None) if static_linear is not None else None
    discovered: list[str] = []
    if callable(get_loads):
        for name in defined_cases:
            cname = str(name or "").strip()
            if not cname:
                continue
            if case_statuses and case_statuses.get(cname) != 4:
                continue
            try:
                raw = get_loads(cname)
            except Exception:
                continue
            if not isinstance(raw, (tuple, list)) or len(raw) < 5:
                continue
            n_loads, load_types, load_names, _sfs, ret = raw[:5]
            if ret != 0 or type(n_loads) is not int or n_loads <= 0:
                continue
            if (
                not isinstance(load_types, (tuple, list))
                or not isinstance(load_names, (tuple, list))
                or len(load_types) != n_loads
                or len(load_names) != n_loads
            ):
                continue
            if all(
                str(lt).strip() == "Load" and str(ln).strip() in seismic_patterns
                for lt, ln in zip(load_types, load_names)
            ):
                if cname not in discovered:
                    discovered.append(cname)
        return discovered

    if db is None:
        return []
    lin_tbl = _read_catalog_table_with_status(db, "Load Case Definitions - Linear Static", available_tables)
    if lin_tbl.get("status") != "CAPTURED":
        return []
    by_case: dict[str, list[Mapping[str, Any]]] = {}
    for row in lin_tbl.get("rows") or ():
        if isinstance(row, Mapping) and row.get("Name"):
            by_case.setdefault(str(row["Name"]).strip(), []).append(row)
    name_set = {str(c).strip() for c in defined_cases if c}
    for cname, rows in by_case.items():
        if name_set and cname not in name_set:
            continue
        if case_statuses and case_statuses.get(cname) != 4:
            continue
        if rows and all(
            str(r.get("LoadType") or "").strip() == "Load"
            and str(r.get("LoadName") or "").strip() in seismic_patterns
            for r in rows
        ):
            if cname not in discovered:
                discovered.append(cname)
    return discovered


def _read_area_modifier_override_table(db: Any) -> dict[str, Any]:
    """Read assignment-level area modifiers; an absent catalog table is empty, not unread."""
    key = "Area Assignments - Property Modifiers"
    available = _available_table_names(db)
    if available is not None and key not in available:
        return {"table_key": key, "status": "EMPTY_TABLE", "rows": [], "absent_from_catalog": True}
    return _read_table_with_status(db, key)


def _area_override_unique_name(row: Mapping[str, Any]) -> str | None:
    for key in ("UniqueName", "Unique Name", "unique_name"):
        raw = row.get(key)
        if raw not in (None, "", "None"):
            text = str(raw).strip()
            if text:
                return text
    return None


_CSI_LOAD_PATTERN_TYPES = {
    1: "Dead",
    2: "Super Dead",
    3: "Live",
    4: "Reducible Live",
    5: "Quake",
    6: "Wind",
    7: "Snow",
    8: "Other",
    9: "Move",
    10: "Temperature",
    11: "Roof Live",
    12: "Notional",
    13: "Pattern Live",
    14: "Wave",
    15: "Braking",
    16: "Centrifugal",
    17: "Friction",
    18: "Ice",
    19: "Wind On Live Load",
    20: "Horizontal Earth Pressure",
    21: "Vertical Earth Pressure",
    22: "Earth Surcharge",
    23: "Down Drag",
    26: "Temperature Gradient",
    27: "Settlement",
    28: "Shrinkage",
    29: "Creep",
    30: "Waterload Pressure",
    31: "Live Load Surcharge",
    32: "Locked In Forces",
    33: "Pedestrian LL",
    34: "Prestress",
    35: "Hyperstatic",
    36: "Buoyancy",
    37: "Stream Flow",
    38: "Impact",
    39: "Construction",
    40: "Dead Wearing",
    41: "Dead Water",
    42: "Dead Manufacture",
    43: "Earth Hydrostatic",
    44: "Passive Earth Pressure",
    45: "Active Earth Pressure",
    46: "Pedestrian LL Reduced",
    47: "Snow High Altitude",
    59: "Prestress Transfer",
    60: "Pattern Auto",
    61: "Quake Drift",
    62: "Quake Vertical Only",
}


def _api_pair(raw: Any, label: str) -> tuple[Any, int]:
    if not isinstance(raw, (tuple, list)) or len(raw) != 2:
        raise RuntimeError(f"{label}_ABI_UNKNOWN")
    value, ret = raw
    if ret != 0:
        raise RuntimeError(f"{label}_FAILED:ret={ret}")
    return value, ret


def _complete_load_pattern_definitions(
    sap: Any,
    table_rows: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Fill user load-pattern types from the API when DatabaseTables omits them."""
    by_name: dict[str, dict[str, Any]] = {}
    for row in table_rows:
        if not isinstance(row, Mapping) or not row.get("Name"):
            continue
        by_name[str(row["Name"])] = dict(row)
    names = _read_api_name_list(sap.LoadPatterns, "LOAD_PATTERNS")
    type_getter = getattr(sap.LoadPatterns, "GetLoadType", None)
    selfwt_getter = getattr(sap.LoadPatterns, "GetSelfWTMultiplier", None)
    completed: list[dict[str, Any]] = []
    for name in names:
        row = dict(by_name.get(name) or {"Name": name})
        type_name = str(row.get("Type") or "").strip()
        if not type_name:
            if type_getter is None:
                # Keep table-backed rows; do not invent untyped API-only patterns.
                if name in by_name:
                    completed.append(row)
                continue
            raw_type, _ = _api_pair(type_getter(name), "LOAD_PATTERN_TYPE")
            type_name = _CSI_LOAD_PATTERN_TYPES.get(int(raw_type), "")
            if not type_name:
                raise RuntimeError(f"LOAD_PATTERN_TYPE_UNKNOWN:{name}:{raw_type}")
            row["Type"] = type_name
        if row.get("SelfWtMult") in (None, "", "None") and selfwt_getter is not None:
            raw_sw, _ = _api_pair(selfwt_getter(name), "LOAD_PATTERN_SELFWT")
            row["SelfWtMult"] = raw_sw
        completed.append(row)
    return completed


def _bind_live_native_v08_scaling(
    sap: Any,
    defined_cases: Sequence[str],
    spectrum_def_rows: Sequence[Mapping[str, Any]],
    *,
    profile_static_cases: Sequence[str] = (),
    seismic_static_cases: Sequence[str] = (),
    diagnostics: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Read solved equivalent-static/spectrum tables and bind native V08 beta once."""
    from .engineering.equivalent_storey_forces import (
        discover_equivalent_static_cases,
        evaluate_native_modal_base_shear_scaling,
        project_native_storey_forces,
    )

    def _diag(status: str, detail: str | None = None) -> None:
        if diagnostics is not None:
            diagnostics["status"] = status
            if detail:
                diagnostics["error"] = detail

    spectrum_cases = [
        str(row["Name"])
        for row in spectrum_def_rows
        if isinstance(row, Mapping) and row.get("Name") and str(row.get("LoadName") or "") in ("U1", "U2")
    ]
    static_cases = discover_equivalent_static_cases(
        defined_cases,
        spectrum_cases,
        profile_static_cases=profile_static_cases,
        seismic_static_cases=seismic_static_cases,
    )
    if not static_cases or not spectrum_cases:
        _diag("EQUIVALENT_STATIC_CASES_ABSENT")
        return None
    db = sap.DatabaseTables
    try:
        orig_cases = selected_cases(db)
    except Exception as exc:
        _diag("SELECTED_CASES_READ_FAILED", f"{type(exc).__name__}: {exc}")
        return None
    orig_combos: tuple[str, ...] | None = None
    has_combo_api = hasattr(db, "GetLoadCombinationsSelectedForDisplay") and hasattr(
        db, "SetLoadCombinationsSelectedForDisplay"
    )
    if has_combo_api:
        try:
            orig_combos = selected_combinations(db)
        except Exception as exc:
            _diag("SELECTED_COMBOS_READ_FAILED", f"{type(exc).__name__}: {exc}")
            orig_combos = None
    target_cases = tuple(dict.fromkeys([*static_cases, *spectrum_cases]))
    changed_cases = False
    changed_combos = False
    try:
        set_cases(db, target_cases)
        changed_cases = True
        got_cases = selected_cases(db)
        if len(got_cases) != len(target_cases) or set(got_cases) != set(target_cases):
            _diag("TEMPORARY_CASE_SELECTION_NOT_CONFIRMED")
            return None
        if orig_combos is not None and orig_combos:
            set_combinations(db, ())
            changed_combos = True
            if selected_combinations(db):
                _diag("TEMPORARY_COMBO_CLEAR_NOT_CONFIRMED")
                return None
        base_reactions = read_table(db, "Base Reactions")
        story_forces = read_table(db, "Story Forces")
        if base_reactions.get("status") != "CAPTURED" or story_forces.get("status") != "CAPTURED":
            _diag(
                "NATIVE_FORCE_TABLES_NOT_CAPTURED",
                f"base={base_reactions.get('status')}, story={story_forces.get('status')}",
            )
            return None
        capture = seal({
            "status": "CAPTURED",
            "model_locked": bool(sap.GetModelIsLocked()),
            "model_units_code": sap.GetPresentUnits(),
            "selection_restored": True,
            "case_selection_during": list(target_cases),
            "table_reads": {
                "Base Reactions": base_reactions,
                "Story Forces": story_forces,
                "Load Case Definitions - Response Spectrum": {
                    "table_key": "Load Case Definitions - Response Spectrum",
                    "status": "CAPTURED",
                    "row_count": len(list(spectrum_def_rows)),
                    "rows": [dict(row) for row in spectrum_def_rows if isinstance(row, Mapping)],
                },
            },
        })
        packet = seal({
            "generation": {"model_filename": str(sap.GetModelFilename(True))},
            "solved_cases": list(target_cases),
            "combinations_restored": True,
            "capture": capture,
        })
        forces = project_native_storey_forces(
            packet,
            spectrum_cases=spectrum_cases,
            static_cases=static_cases,
        )
        scaling = evaluate_native_modal_base_shear_scaling(packet, forces)
        if not isinstance(scaling, Mapping):
            _diag("V08_EVALUATION_EMPTY")
            return None
        _diag("CAPTURED")
        return dict(scaling)
    except Exception as exc:
        _diag("V08_BIND_EXCEPTION", f"{type(exc).__name__}: {exc}")
        return None
    finally:
        restore_failed = False
        if changed_cases:
            try:
                set_cases(db, orig_cases)
                restored_cases = selected_cases(db)
                if len(restored_cases) != len(orig_cases) or set(restored_cases) != set(orig_cases):
                    restore_failed = True
            except Exception:
                restore_failed = True
        if changed_combos and orig_combos is not None:
            try:
                set_combinations(db, orig_combos)
                restored_combos = selected_combinations(db)
                if len(restored_combos) != len(orig_combos) or set(restored_combos) != set(orig_combos):
                    restore_failed = True
            except Exception:
                restore_failed = True
        if restore_failed:
            raise RuntimeError("CRITICAL_ETABS_DISPLAY_SELECTION_RESTORE_FAILED")


def _classify_load_patterns(load_pattern_rows: Sequence[Mapping[str, Any]]) -> tuple[list[str], list[str]]:
    dead_types = {"dead", "super dead"}
    live_types = {"live", "reducible live", "roof live"}
    dead: list[str] = []
    live: list[str] = []
    for row in load_pattern_rows:
        if not isinstance(row, Mapping):
            continue
        nm = row.get("Name")
        if not nm:
            continue
        name = str(nm)
        ltype = str(row.get("Type") or "").strip().casefold()
        if ltype in dead_types and name not in dead:
            dead.append(name)
        elif ltype in live_types and name not in live:
            live.append(name)
    return dead, live


def _parse_mass_source(
    mass_source_rows: Sequence[Mapping[str, Any]],
    dead_patterns: Sequence[str],
    live_patterns: Sequence[str],
    combo_rows: Sequence[Mapping[str, Any]],
    *,
    load_pattern_rows: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any] | None:
    if not mass_source_rows:
        return None
    grouped: dict[str, list[Mapping[str, Any]]] = {}
    default_names: list[str] = []
    current_name: str | None = None
    for row in mass_source_rows:
        if not isinstance(row, Mapping):
            continue
        raw_nm = row.get("Name")
        if raw_nm not in (None, "", "None"):
            current_name = str(raw_nm)
        if current_name is None:
            continue
        grouped.setdefault(current_name, []).append(row)
        if str(row.get("IsDefault") or "").strip().casefold() == "yes" and current_name not in default_names:
            default_names.append(current_name)
    if len(default_names) > 1:
        return {"default_ambiguous": True, "default_names": sorted(default_names)}
    if len(default_names) == 1:
        sel_name = default_names[0]
    elif len(grouped) == 1:
        sel_name = next(iter(grouped))
    else:
        return {"default_ambiguous": True, "default_names": sorted(grouped)}

    sel_rows = grouped[sel_name]
    source_self: bool | None = None
    source_loads: bool | None = None
    multipliers: dict[str, float] = {}
    for row in sel_rows:
        ss = str(row.get("SourceSelf") or "").strip().casefold()
        if ss == "yes":
            source_self = True
        elif ss == "no":
            source_self = False
        sl = str(row.get("SourceLoads") or "").strip().casefold()
        if sl == "yes":
            source_loads = True
        elif sl == "no":
            source_loads = False
        lp = row.get("LoadPattern")
        if lp not in (None, "", "None"):
            mult = _to_float_or_none(row.get("Multiplier"))
            if mult is not None:
                multipliers[str(lp)] = mult

    dead_set = set(dead_patterns)
    live_set = set(live_patterns)
    dead_mults = [multipliers[p] for p in dead_patterns if p in multipliers]
    if dead_mults:
        non_unit = [m for m in dead_mults if abs(m - 1.0) > 1e-4]
        dead_factor: float | None = non_unit[0] if non_unit else 1.0
    elif source_self is True:
        dead_factor = 1.0
    elif source_self is False:
        dead_factor = 0.0
    else:
        dead_factor = None

    live_pattern_factors: dict[str, float] = {}
    if live_set:
        live_mults = [multipliers[p] for p in live_patterns if p in multipliers]
        live_pattern_factors = {p: multipliers[p] for p in live_patterns if p in multipliers}
        live_factor: float | None = min(live_mults) if live_mults else 0.0
    else:
        remainder = {
            name: mult for name, mult in multipliers.items()
            if name not in dead_set and mult > 0.0
        }
        live_pattern_factors = dict(remainder)
        live_factor = min(remainder.values()) if remainder else None

    from .engineering.analysis_setup import flatten_combination_leaves, index_combination_rows

    ms_nonzero = {k: float(v) for k, v in multipliers.items() if float(v) > 1e-9}
    weight_combinations: list[dict[str, Any]] = []
    weight_mismatches: list[dict[str, Any]] = []
    if combo_rows and dead_set and (live_pattern_factors or ms_nonzero):
        combo_op, combo_terms = index_combination_rows(combo_rows)
        all_live_keys = live_set | set(live_pattern_factors)
        allowed_leaves = dead_set | all_live_keys | set(ms_nonzero)
        for nm in sorted(combo_terms):
            if combo_op.get(nm) != "Linear Add":
                continue
            leaves = flatten_combination_leaves(nm, combo_op, combo_terms)
            if not leaves or not set(leaves).issubset(allowed_leaves):
                continue
            if not all(abs(float(leaves.get(d, 0)) - 1.0) <= 1e-4 for d in dead_set):
                continue
            live_leaves = {k: float(v) for k, v in leaves.items() if k in all_live_keys}
            if (
                not live_leaves
                or not any(0.0 < v < 1.0 - 1e-9 for v in live_leaves.values())
                or not all(v > 0.0 for v in live_leaves.values())
            ):
                continue
            mismatched_pat: dict[str, dict[str, float]] = {}
            for k, ms_val in ms_nonzero.items():
                combo_sf = float(leaves.get(k, 0.0))
                if abs(combo_sf - ms_val) > 1e-4:
                    mismatched_pat[k] = {"combo_sf": combo_sf, "mass_source_multiplier": ms_val}
            for k, v in live_leaves.items():
                if k not in ms_nonzero:
                    mismatched_pat[k] = {
                        "combo_sf": v,
                        "mass_source_multiplier": float(multipliers.get(k, 0.0)),
                    }
            matches_ms = not mismatched_pat
            weight_combinations.append({
                "name": nm,
                "live_factors": live_leaves,
                "matches_mass_source": matches_ms,
            })
            if not matches_ms:
                weight_mismatches.append({"combination": nm, "mismatches": mismatched_pat})

    out: dict[str, Any] = {
        "name": sel_name,
        "source_self": source_self,
        "source_loads": source_loads,
        "dead_factor": dead_factor,
        "live_factor": live_factor,
        "live_pattern_factors": live_pattern_factors,
        "weight_combinations": weight_combinations,
        "weight_combo_mass_source_mismatches": weight_mismatches,
        "multipliers": multipliers,
        "load_pattern_definitions_missing": load_pattern_rows is not None and not bool(load_pattern_rows),
    }
    if load_pattern_rows is not None:
        sw_patterns: list[str] = []
        for lp_row in load_pattern_rows:
            if not isinstance(lp_row, Mapping):
                continue
            lp_name = lp_row.get("Name")
            if lp_name in (None, "", "None"):
                continue
            sw_raw = (
                lp_row.get("SelfWtMult")
                if "SelfWtMult" in lp_row
                else lp_row.get("SelfWtMultiplier")
                if "SelfWtMultiplier" in lp_row
                else lp_row.get("Self Weight Multiplier")
            )
            sw_val = _to_float_or_none(sw_raw)
            if sw_val is not None and sw_val > 1e-9:
                sw_patterns.append(str(lp_name))
        sw_sorted = sorted(set(sw_patterns))
        out["self_weight_patterns"] = sw_sorted
        out["self_mass_double_count_patterns"] = sorted(
            p for p in sw_sorted if source_self is True and multipliers.get(p, 0.0) > 1e-9
        )
    return out


def _parse_spectrum_curves(
    spectrum_function_rows: Sequence[Mapping[str, Any]],
) -> tuple[dict[str, list[list[float]]], dict[str, bool], dict[str, dict[str, float]]]:
    curves: dict[str, list[list[float]]] = {}
    elastic_flags: dict[str, bool] = {}
    params: dict[str, dict[str, float]] = {}
    current_name: str | None = None
    for row in spectrum_function_rows:
        if not isinstance(row, Mapping):
            continue
        raw_nm = row.get("Name")
        if raw_nm not in (None, "", "None"):
            current_name = str(raw_nm)
        if current_name is None:
            continue
        if current_name not in elastic_flags:
            r_val = _to_float_or_none(row.get("R"))
            elastic_flags[current_name] = not (r_val is not None and abs(r_val - 1.0) > 1e-6)
        if current_name not in params:
            sds_v = _to_float_or_none(row.get("SDS"))
            sd1_v = _to_float_or_none(row.get("SD1"))
            p_entry: dict[str, float] = {}
            if sds_v is not None and sds_v > 0.0:
                p_entry["sds"] = sds_v
            if sd1_v is not None and sd1_v > 0.0:
                p_entry["sd1"] = sd1_v
            if p_entry:
                params[current_name] = p_entry
        t_val = _to_float_or_none(row.get("Period") if "Period" in row else row.get("T"))
        sa_val = _to_float_or_none(row.get("Value") if "Value" in row else row.get("Sa"))
        if t_val is not None and sa_val is not None:
            curves.setdefault(current_name, []).append([t_val, sa_val])
    return curves, elastic_flags, params


def _extract_area_mod_value(row: Mapping[str, Any], key: str) -> float | None:
    lowered = {str(k).casefold(): v for k, v in row.items()}
    for cand in (key, f"{key}mod", f"{key}_mod"):
        if cand in lowered:
            return _to_float_or_none(lowered[cand])
    return None


def _parse_area_modifier_overrides(
    override_rows: Sequence[Mapping[str, Any]],
    area_assignment_rows: Sequence[Mapping[str, Any]] | None,
    wall_property_rows: Sequence[Mapping[str, Any]],
    slab_property_rows: Sequence[Mapping[str, Any]],
    area_modifiers_by_name: Mapping[str, Sequence[Any]] | None,
) -> tuple[list[dict[str, Any]], str | None]:
    if not override_rows:
        return [], None
    mat_names = {
        str(r["Name"]) for r in slab_property_rows
        if r.get("Name") and _is_mat_foundation_slab_row(r)
    }
    kind_by_prop: dict[str, str] = {}
    for row in wall_property_rows:
        if row.get("Name"):
            kind_by_prop[str(row["Name"])] = "wall"
    for row in slab_property_rows:
        if row.get("Name"):
            kind_by_prop[str(row["Name"])] = "slab"
    uid_to_prop: dict[str, str] = {}
    for row in (area_assignment_rows or ()):
        uid = row.get("UniqueName")
        prop = row.get("SectProp") or row.get("SectionProperty")
        if uid not in (None, "", "None") and prop not in (None, "", "None", "N.A."):
            uid_to_prop[str(uid)] = str(prop)
    out: list[dict[str, Any]] = []
    keys = ("f11", "f22", "f12", "m11", "m22", "m12")
    for row in override_rows:
        if not isinstance(row, Mapping):
            return [], "AREA_ASSIGNMENT_OVERRIDES_MALFORMED"
        uid = _area_override_unique_name(row)
        if uid is None:
            return [], "AREA_ASSIGNMENT_OVERRIDE_UNIQUE_ID_MISSING"
        sec_name = uid_to_prop.get(uid) or (
            str(row.get("SectProp")) if row.get("SectProp") not in (None, "", "None") else None
        )
        if sec_name and sec_name in mat_names:
            continue
        role: str | None = None
        if sec_name and sec_name in kind_by_prop:
            role = classify_area_property_role(sec_name, kind_by_prop[sec_name])
        ov_vals = {k: _extract_area_mod_value(row, k) for k in keys}
        entry: dict[str, Any] = {
            "unique_name": uid,
            "section": sec_name,
            "role": role,
            "override": ov_vals,
        }
        base_mods = (area_modifiers_by_name or {}).get(sec_name) if sec_name else None
        if base_mods is not None and not isinstance(base_mods, (str, bytes)) and len(base_mods) >= 6:
            eff: dict[str, float | None] = {}
            for idx, k in enumerate(keys):
                bv = _to_float_or_none(base_mods[idx])
                ov = ov_vals[k]
                eff[k] = (bv * ov) if (bv is not None and ov is not None) else None
            entry["effective"] = eff
        out.append(entry)
    return out, None


def _parse_mat_area_springs(
    spring_property_rows: Sequence[Mapping[str, Any]],
    area_spring_assignment_rows: Sequence[Mapping[str, Any]],
    load_case_summary_rows: Sequence[Mapping[str, Any]],
    mat_uplift_rows: Sequence[Mapping[str, Any]],
) -> tuple[bool | None, dict[str, Any] | None]:
    if not (spring_property_rows or area_spring_assignment_rows or mat_uplift_rows):
        return None, None
    comp_only_names: list[str] = []
    for row in spring_property_rows:
        if not isinstance(row, Mapping):
            continue
        nm = row.get("Name")
        opt3 = str(
            row.get("NonlinOpt3")
            or row.get("NonlinearOpt3")
            or row.get("NONLINEAROPT3")
            or ""
        ).strip().casefold()
        if nm and "compression" in opt3:
            comp_only_names.append(str(nm))
    comp_set = set(comp_only_names)
    assigned_comp: list[str] = []
    for row in area_spring_assignment_rows:
        if not isinstance(row, Mapping):
            continue
        sp = str(row.get("SpringProp") or row.get("PropName") or row.get("SpringProperty") or "")
        if sp in comp_set and sp not in assigned_comp:
            assigned_comp.append(sp)
    has_comp_only = bool(assigned_comp) if area_spring_assignment_rows else bool(comp_only_names)
    nonlinear_present = any(
        "nonlinear static" in str(r.get("Type") or "").casefold()
        for r in load_case_summary_rows
        if isinstance(r, Mapping)
    )
    uplift_detected: bool | None = None
    if mat_uplift_rows:
        uplift_detected = False
        for row in mat_uplift_rows:
            if not isinstance(row, Mapping):
                continue
            uz = _to_float_or_none(row.get("Uz") if "Uz" in row else row.get("U3"))
            fz = _to_float_or_none(row.get("Fz") if "Fz" in row else row.get("F3"))
            if (uz is not None and uz > 1e-9) or (fz is not None and fz < -1e-6):
                uplift_detected = True
                break
    info: dict[str, Any] = {
        "has_compression_only_springs": has_comp_only,
        "compression_only_spring_names": sorted(assigned_comp or comp_only_names),
        "assigned_area_count": len(area_spring_assignment_rows),
        "uplift_checked": bool(mat_uplift_rows),
        "nonlinear_static_cases_present": nonlinear_present,
    }
    return uplift_detected, info


def _parse_modal_ratio_value(value: Any) -> tuple[float | None, bool]:
    if isinstance(value, bool) or value is None:
        return None, False
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.endswith("%"):
            return _to_float_or_none(stripped[:-1].strip()), True
        return _to_float_or_none(stripped), False
    return _to_float_or_none(value), False


def _build_combination_audit(
    combo_rows: Sequence[Mapping[str, Any]],
    spectrum_case_names: set[str],
) -> tuple[list[str], list[dict[str, Any]]]:
    combo_op: dict[str, str] = {}
    combo_refs: dict[str, list[str]] = {}
    for row in combo_rows:
        name = row.get("Name")
        if not name:
            continue
        nm = str(name)
        op = row.get("Type")
        if op and str(op) != "None":
            combo_op[nm] = str(op)
        ref = row.get("LoadName")
        if ref and str(ref) != "None":
            combo_refs.setdefault(nm, []).append(str(ref))

    def _spec_refs(target: str, seen: set[str] | None = None) -> set[str]:
        if seen is None:
            seen = set()
        if target in seen:
            return set()
        seen.add(target)
        out: set[str] = set()
        for ref in combo_refs.get(target, ()):
            if ref in spectrum_case_names:
                out.add(ref)
            elif ref in combo_refs:
                out |= _spec_refs(ref, seen)
        return out

    names = sorted(combo_refs.keys())
    audit = [
        {
            "combination": nm,
            "operator": combo_op.get(nm, ""),
            "spectral_case_references": sorted(_spec_refs(nm)),
        }
        for nm in names
    ]
    return names, audit


def _build_area_modifiers_list(
    wall_property_rows: Sequence[Mapping[str, Any]],
    slab_property_rows: Sequence[Mapping[str, Any]],
    area_modifiers_by_name: Mapping[str, Sequence[Any]] | None,
    *,
    area_assignment_rows: Sequence[Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]] | None:
    if area_modifiers_by_name is None:
        return None
    assigned = _assigned_area_property_names(area_assignment_rows)
    entries: list[dict[str, Any]] = []
    for kind, rows in (("wall", wall_property_rows), ("slab", slab_property_rows)):
        for row in rows:
            name = row.get("Name")
            if not name:
                continue
            nm = str(name)
            if kind == "slab" and _is_mat_foundation_slab_row(row):
                continue
            if assigned and nm not in assigned:
                continue
            mods = area_modifiers_by_name.get(nm)
            if mods is None or isinstance(mods, (str, bytes)) or len(mods) < 6:
                entries.append({
                    "name": nm,
                    "role": classify_area_property_role(nm, kind),
                    "f11": None, "f22": None, "f12": None,
                    "m11": None, "m22": None, "m12": None,
                })
                continue
            entries.append({
                "name": nm,
                "role": classify_area_property_role(nm, kind),
                "f11": mods[0],
                "f22": mods[1],
                "f12": mods[2],
                "m11": mods[3],
                "m22": mods[4],
                "m12": mods[5],
            })
    return entries


def _to_restraint_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().casefold() in ("yes", "true", "1", "y")
    return False


def _parse_joint_restraints(
    rows: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]] | None:
    """Normalize ETABS 'Joint Assignments - Restraints' rows (optional, read-only)."""
    if not rows:
        return None
    parsed: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        raw_id = row.get("UniqueName")
        if raw_id in (None, "", "None"):
            raw_id = row.get("Joint")
        if raw_id in (None, "", "None"):
            raw_id = row.get("Name")
        if raw_id in (None, "", "None"):
            continue
        jid = str(raw_id).strip()
        if not jid:
            continue
        parsed.append({
            "joint_id": jid,
            "ux": _to_restraint_bool(row.get("UX")),
            "uy": _to_restraint_bool(row.get("UY")),
            "uz": _to_restraint_bool(row.get("UZ")),
            "rx": _to_restraint_bool(row.get("RX")),
            "ry": _to_restraint_bool(row.get("RY")),
            "rz": _to_restraint_bool(row.get("RZ")),
        })
    if not parsed:
        return None
    parsed.sort(key=lambda item: item["joint_id"])
    return parsed


def build_preflight_snapshot_from_tables(
    *,
    load_patterns: Sequence[str],
    load_cases: Sequence[str],
    stories_rows: Sequence[Mapping[str, Any]],
    tower_rows: Sequence[Mapping[str, Any]],
    spectrum_def_rows: Sequence[Mapping[str, Any]],
    combo_rows: Sequence[Mapping[str, Any]],
    section_summary_rows: Sequence[Mapping[str, Any]],
    rect_section_rows: Sequence[Mapping[str, Any]],
    section_assignment_rows: Sequence[Mapping[str, Any]],
    column_connectivity_rows: Sequence[Mapping[str, Any]],
    beam_connectivity_rows: Sequence[Mapping[str, Any]],
    wall_property_rows: Sequence[Mapping[str, Any]] = (),
    slab_property_rows: Sequence[Mapping[str, Any]] = (),
    area_modifiers_by_name: Mapping[str, Sequence[Any]] | None = None,
    area_assignment_rows: Sequence[Mapping[str, Any]] | None = None,
    modal_mass_rows: Sequence[Mapping[str, Any]] = (),
    modal_mass_units: Mapping[str, str] | None = None,
    active_modal_case: str | None = None,
    load_pattern_rows: Sequence[Mapping[str, Any]] = (),
    mass_source_rows: Sequence[Mapping[str, Any]] = (),
    spectrum_function_rows: Sequence[Mapping[str, Any]] = (),
    area_modifier_override_rows: Sequence[Mapping[str, Any]] = (),
    area_modifier_override_table_status: str | None = None,
    spring_property_rows: Sequence[Mapping[str, Any]] = (),
    area_spring_assignment_rows: Sequence[Mapping[str, Any]] = (),
    load_case_summary_rows: Sequence[Mapping[str, Any]] = (),
    mat_uplift_rows: Sequence[Mapping[str, Any]] = (),
    wall_connectivity_rows: Sequence[Mapping[str, Any]] = (),
    point_coordinates_rows: Sequence[Mapping[str, Any]] = (),
    joint_restraint_rows: Sequence[Mapping[str, Any]] = (),
    coupling_beam_sections: Sequence[str] = (),
    coupling_beam_uids: Sequence[str] = (),
    coupling_beam_role: str | None = None,
    model_locked: bool | None = None,
    units: int | None = None,
    analysis_generation_proven: bool = False,
    generation_proof: Mapping[str, Any] | None = None,
    base_shear_scaling: Mapping[str, Any] | None = None,
    model_profile: Any = None,
    etabs_version: str | None = None,
    seismic_static_cases: Sequence[str] | None = None,
    load_case_types: Mapping[str, str] | None = None,
    table_capture_errors: Mapping[str, str] | None = None,
    v08_bind_diagnostic: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble a normalized pre-flight audit snapshot from ETABS API lists and tables."""
    spec_case_names = {str(r["Name"]) for r in spectrum_def_rows if r.get("Name")}
    defined_combo_names, combo_audit = _build_combination_audit(combo_rows, spec_case_names)

    stories: list[dict[str, Any]] = []
    for row in stories_rows:
        story_name = row.get("Story")
        if story_name is None:
            continue
        stories.append({
            "name": str(story_name),
            "height_m": _to_float_or_none(row.get("Height")),
            "is_base": False,
        })
    base_name = "Base"
    if tower_rows:
        candidate = tower_rows[0].get("BSName")
        if isinstance(candidate, str) and candidate.strip():
            base_name = candidate
    stories.append({"name": base_name, "height_m": 0.0, "is_base": True})

    modal_participation: dict[str, Any] | None = None
    if modal_mass_rows:
        explicit_modal = (
            active_modal_case.strip()
            if isinstance(active_modal_case, str) and active_modal_case.strip()
            else None
        )
        has_case_col = any(str(r.get("Case") or "").strip() not in ("", "None") for r in modal_mass_rows)
        last_modal: Mapping[str, Any] | None = None
        by_case_rows: dict[str, Mapping[str, Any]] = {}
        if has_case_col:
            for row in modal_mass_rows:
                case_name = str(row.get("Case") or "").strip()
                if case_name and case_name != "None":
                    by_case_rows[case_name] = row
        if explicit_modal is not None and has_case_col:
            filtered = [r for r in modal_mass_rows if str(r.get("Case") or "") == explicit_modal]
            if filtered:
                last_modal = filtered[-1]
        elif by_case_rows:
            last_modal = next(reversed(list(by_case_rows.values())))
        else:
            last_modal = modal_mass_rows[-1]
        if last_modal is not None:
            ux_val, ux_pct_sign = _parse_modal_ratio_value(last_modal.get("SumUX"))
            uy_val, uy_pct_sign = _parse_modal_ratio_value(last_modal.get("SumUY"))
            ux_unit = str((modal_mass_units or {}).get("SumUX") or "").strip().casefold()
            uy_unit = str((modal_mass_units or {}).get("SumUY") or "").strip().casefold()
            unit_is_pct = (
                ux_pct_sign or uy_pct_sign
                or ux_unit in ("%", "percent", "pct")
                or uy_unit in ("%", "percent", "pct")
            )
            normalized_auto_pct = False
            if unit_is_pct:
                modal_participation = {
                    "ux_cumulative": ux_val,
                    "uy_cumulative": uy_val,
                    "unit": "%",
                }
            elif (
                modal_mass_units is None
                and ux_val is not None and uy_val is not None
                and 10.0 <= ux_val <= 100.0
                and 10.0 <= uy_val <= 100.0
            ):
                normalized_auto_pct = True
                modal_participation = {
                    "ux_cumulative": ux_val / 100.0,
                    "uy_cumulative": uy_val / 100.0,
                    "normalized_from_percent": True,
                }
            else:
                modal_participation = {
                    "ux_cumulative": ux_val,
                    "uy_cumulative": uy_val,
                }
            if explicit_modal is not None and has_case_col:
                modal_participation["modal_case"] = explicit_modal
            if normalized_auto_pct:
                modal_participation["normalized_from_percent"] = True
            if len(by_case_rows) >= 2:
                by_case: dict[str, dict[str, Any]] = {}
                for case_name, row in by_case_rows.items():
                    c_ux, c_ux_pct = _parse_modal_ratio_value(row.get("SumUX"))
                    c_uy, c_uy_pct = _parse_modal_ratio_value(row.get("SumUY"))
                    entry = {"ux_cumulative": c_ux, "uy_cumulative": c_uy}
                    if unit_is_pct or c_ux_pct or c_uy_pct:
                        entry["unit"] = "%"
                    elif (
                        modal_mass_units is None
                        and c_ux is not None and c_uy is not None
                        and 10.0 <= c_ux <= 100.0
                        and 10.0 <= c_uy <= 100.0
                    ):
                        entry["ux_cumulative"] = c_ux / 100.0
                        entry["uy_cumulative"] = c_uy / 100.0
                        entry["normalized_from_percent"] = True
                    by_case[case_name] = entry
                modal_participation["by_case"] = by_case
                modal_participation["two_stage_required"] = True

    curve_map, elastic_map, discovered_spec_params = _parse_spectrum_curves(spectrum_function_rows)
    spectrum_defs: dict[str, dict[str, Any]] = {}
    for row in spectrum_def_rows:
        nm = row.get("Name")
        if not nm:
            continue
        func_name = row.get("Function")
        entry: dict[str, Any] = {
            "axis": row.get("LoadName"),
            "function": func_name,
            "sf": _to_float_or_none(row.get("TransAccSF")),
        }
        if "EccenRatio" in row:
            entry["eccen_ratio"] = _to_float_or_none(row.get("EccenRatio"))
        modal_case_name = row.get("ModalCase")
        if modal_case_name not in (None, "", "None"):
            entry["modal_case"] = str(modal_case_name)
        if isinstance(func_name, str) and func_name in curve_map:
            entry["curve_points"] = curve_map[func_name]
            entry["curve_is_elastic"] = elastic_map.get(func_name, True)
        spectrum_defs[str(nm)] = entry

    dead_patterns, live_patterns = _classify_load_patterns(load_pattern_rows)
    mass_source = _parse_mass_source(
        mass_source_rows,
        dead_patterns,
        live_patterns,
        combo_rows,
        load_pattern_rows=load_pattern_rows,
    )
    if mass_source is not None and not live_patterns and mass_source.get("live_pattern_factors"):
        live_patterns = sorted(str(name) for name in mass_source["live_pattern_factors"])
    area_mods = _build_area_modifiers_list(
        wall_property_rows,
        slab_property_rows,
        area_modifiers_by_name,
        area_assignment_rows=area_assignment_rows,
    )
    override_status = (
        str(area_modifier_override_table_status).strip().upper()
        if area_modifier_override_table_status
        else ("CAPTURED" if area_modifier_override_rows else "EMPTY_TABLE")
    )
    area_overrides: list[dict[str, Any]] | None
    override_hold: str | None = None
    if override_status in ("CAPTURE_ERROR", "UNREAD"):
        area_overrides = None
        override_hold = "AREA_ASSIGNMENT_MODIFIER_TABLE_UNREAD"
        override_status = "CAPTURE_ERROR"
    else:
        area_overrides, override_hold = _parse_area_modifier_overrides(
            area_modifier_override_rows,
            area_assignment_rows,
            wall_property_rows,
            slab_property_rows,
            area_modifiers_by_name,
        )
    mat_uplift, mat_springs = _parse_mat_area_springs(
        spring_property_rows,
        area_spring_assignment_rows,
        load_case_summary_rows,
        mat_uplift_rows,
    )
    wall_to_wall_uids = detect_coupling_beam_uids_from_geometry(
        beam_connectivity_rows, wall_connectivity_rows, point_coordinates_rows,
    )
    explicit_cb_uids = sorted({str(x) for x in coupling_beam_uids if x})
    merged_cb_secs = sorted({str(x) for x in coupling_beam_sections if x})

    preflight_inputs: dict[str, Any] = {
        "defined_load_patterns": [str(x) for x in load_patterns],
        "defined_case_names": [str(x) for x in load_cases],
        "modal_participation": modal_participation,
        "spectrum_definitions": spectrum_defs,
        "stories": stories,
        "load_pattern_definitions_present": bool(load_pattern_rows),
    }
    if dead_patterns:
        preflight_inputs["dead_patterns"] = dead_patterns
    if live_patterns:
        preflight_inputs["live_patterns"] = live_patterns
    if mass_source is not None:
        preflight_inputs["mass_source"] = mass_source
    if curve_map:
        preflight_inputs["spectrum_curves"] = curve_map
    if discovered_spec_params:
        preflight_inputs["discovered_spectrum_params"] = discovered_spec_params
    if base_shear_scaling is not None:
        preflight_inputs["base_shear_scaling"] = dict(base_shear_scaling)
    if seismic_static_cases is not None:
        preflight_inputs["defined_seismic_static_cases"] = [str(c) for c in seismic_static_cases if c]
    if load_case_types:
        preflight_inputs["load_case_types"] = {str(k): str(v) for k, v in load_case_types.items()}
    if table_capture_errors:
        preflight_inputs["table_capture_errors"] = {str(k): str(v) for k, v in table_capture_errors.items()}
    if v08_bind_diagnostic:
        preflight_inputs["v08_bind_diagnostic"] = dict(v08_bind_diagnostic)
    if area_mods is not None:
        preflight_inputs["area_property_modifiers"] = area_mods
    preflight_inputs["area_assignment_modifier_table_status"] = override_status
    if override_hold == "AREA_ASSIGNMENT_MODIFIER_TABLE_UNREAD":
        preflight_inputs["area_assignment_modifier_table_unread"] = True
    elif override_hold:
        preflight_inputs["area_assignment_modifier_overrides_hold"] = override_hold
        preflight_inputs["area_assignment_modifier_overrides"] = area_overrides or []
    elif area_overrides is not None:
        preflight_inputs["area_assignment_modifier_overrides"] = area_overrides
    if mat_uplift is not None:
        preflight_inputs["mat_compression_only_linear_uplift"] = mat_uplift
    if mat_springs is not None:
        preflight_inputs["mat_area_springs"] = mat_springs
    if wall_to_wall_uids:
        preflight_inputs["wall_to_wall_beam_uids"] = sorted(wall_to_wall_uids)
    if explicit_cb_uids:
        preflight_inputs["coupling_beam_uids"] = explicit_cb_uids
    if merged_cb_secs:
        preflight_inputs["coupling_beam_sections"] = merged_cb_secs
    if coupling_beam_role is not None and str(coupling_beam_role).strip():
        preflight_inputs["coupling_beam_role"] = str(coupling_beam_role).strip()
    joint_restraints = _parse_joint_restraints(joint_restraint_rows)
    if joint_restraints is not None:
        preflight_inputs["joint_restraints"] = joint_restraints
    if combo_rows:
        preflight_inputs["combination_rows"] = [
            {
                "Name": r.get("Name"),
                "Type": r.get("Type"),
                "LoadName": r.get("LoadName"),
                "SF": r.get("SF"),
            }
            for r in combo_rows
            if isinstance(r, Mapping)
        ]

    def _tbl(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        as_list = list(rows)
        return {"status": "CAPTURED", "row_count": len(as_list), "rows": as_list}

    if generation_proof is not None:
        proven_flag = bool(
            isinstance(generation_proof, Mapping)
            and generation_proof.get("analysis_generation_proven") is True
            and generation_proof.get("status") == "SINGLE_SESSION_GENERATION_PROVEN"
        )
    else:
        proven_flag = bool(analysis_generation_proven)

    capture_meta: dict[str, Any] = {
        "model_locked": model_locked,
        "units": units,
        "analysis_generation_proven": proven_flag,
    }
    if generation_proof is not None:
        capture_meta["generation_proof"] = dict(generation_proof)

    geom_tables: dict[str, Any] = {
        "SECTION_SUMMARY": _tbl(section_summary_rows),
        "RECTANGULAR_SECTIONS": _tbl(rect_section_rows),
        "SECTION_ASSIGNMENTS": _tbl(section_assignment_rows),
        "COLUMN_CONNECTIVITY": _tbl(column_connectivity_rows),
        "BEAM_CONNECTIVITY": _tbl(beam_connectivity_rows),
    }
    if wall_connectivity_rows:
        geom_tables["WALL_CONNECTIVITY"] = _tbl(wall_connectivity_rows)
    if point_coordinates_rows:
        geom_tables["POINT_COORDINATES"] = _tbl(point_coordinates_rows)

    snapshot: dict[str, Any] = {
        "capture_metadata": capture_meta,
        "analysis_setup": {
            "definition_coverage_known": True,
            "defined_load_patterns": [str(x) for x in load_patterns],
            "defined_case_names": [str(x) for x in load_cases],
            "defined_combination_names": defined_combo_names,
            "combination_audit": combo_audit,
        },
        "geometry_capture": {
            "tables": geom_tables,
        },
        "preflight_inputs": preflight_inputs,
    }
    if model_profile is not None:
        snapshot["model_profile"] = model_profile
    if isinstance(etabs_version, str) and etabs_version.strip():
        snapshot["etabs_version"] = etabs_version.strip()
    return snapshot


def _read_etabs_version(sap: Any) -> str | None:
    """Safely read ETABS version via SapModel.GetVersion() without mutating model."""
    try:
        getter = getattr(sap, "GetVersion", None)
        if not callable(getter):
            return None
        raw = getter()
    except Exception:
        return None
    candidate: Any = None
    if isinstance(raw, str):
        candidate = raw
    elif isinstance(raw, (tuple, list)):
        if not raw:
            return None
        # CSI OAPI returns (Version, MyVersionNumber, ret) or (Version, ret)
        if len(raw) >= 2 and isinstance(raw[-1], int) and raw[-1] != 0:
            return None
        candidate = raw[0]
    if isinstance(candidate, str):
        cleaned = candidate.strip()
        return cleaned if cleaned else None
    return None


def _read_api_name_list(api_obj: Any, label: str) -> list[str]:
    raw = api_obj.GetNameList()
    if not isinstance(raw, (tuple, list)) or len(raw) != 3:
        raise RuntimeError(f"{label}_ABI_UNKNOWN")
    count, names, ret = raw
    if ret != 0 or type(count) is not int or count < 0:
        raise RuntimeError(f"{label}_FAILED:ret={ret}")
    if count == 0 and names is None:
        return []
    if not isinstance(names, (tuple, list)) or len(names) != count:
        raise RuntimeError(f"{label}_INVALID_ARRAY")
    return [str(n) for n in names]


def _read_case_statuses(sap: Any) -> dict[str, int]:
    raw = sap.Analyze.GetCaseStatus()
    if not isinstance(raw, (tuple, list)) or len(raw) != 4:
        raise RuntimeError("GET_CASE_STATUS_ABI_UNKNOWN")
    count, names, statuses, ret = raw
    if ret != 0 or type(count) is not int or count < 0:
        raise RuntimeError(f"GET_CASE_STATUS_FAILED:ret={ret}")
    if count == 0:
        return {}
    if (
        not isinstance(names, (tuple, list))
        or not isinstance(statuses, (tuple, list))
        or len(names) != count
        or len(statuses) != count
    ):
        raise RuntimeError("GET_CASE_STATUS_INVALID_ARRAY")
    return {str(n): int(s) for n, s in zip(names, statuses)}


def _file_sha256_or_none(path_str: Any) -> str | None:
    if not isinstance(path_str, str) or not path_str.strip():
        return None
    path = Path(path_str)
    if not path.is_file():
        return None
    return sha256(path.read_bytes()).hexdigest()


def _resolve_modal_cases(
    prof: Mapping[str, Any],
    spectrum_def_rows: Sequence[Mapping[str, Any]],
    *,
    scope: str = "upper",
    modal_case: str | None = None,
) -> tuple[str, list[str]]:
    spec_modal_map = {
        str(r["Name"]): str(r["ModalCase"])
        for r in spectrum_def_rows
        if r.get("Name") and r.get("ModalCase") not in (None, "", "None")
    }
    roles = prof["case_roles"]
    declared_specs: list[str] = [roles["spectrum_case_x"], roles["spectrum_case_y"]]
    two_stage = prof.get("two_stage_basement_spectrum")
    if isinstance(two_stage, Mapping):
        for k in ("lower_x", "lower_y", "upper_x", "upper_y"):
            declared_specs.append(two_stage[k])
        if two_stage.get("vertical"):
            declared_specs.append(two_stage["vertical"])
    explicit_modal = modal_case.strip() if isinstance(modal_case, str) and modal_case.strip() else None
    ordered_req: list[str] = []
    if explicit_modal:
        ordered_req.append(explicit_modal)
    for sc in declared_specs:
        mc = spec_modal_map.get(sc)
        if mc and mc not in ordered_req:
            ordered_req.append(mc)
    required_modal_cases = ordered_req if ordered_req else ["Modal"]

    active_modal_case: str | None = explicit_modal
    if active_modal_case is None:
        if scope == "lower" and isinstance(two_stage, Mapping):
            active_modal_case = spec_modal_map.get(two_stage["lower_x"]) or spec_modal_map.get(two_stage["lower_y"])
        else:
            active_modal_case = spec_modal_map.get(roles["spectrum_case_x"]) or spec_modal_map.get(roles["spectrum_case_y"])
    if active_modal_case is None:
        active_modal_case = required_modal_cases[0]
    return active_modal_case, required_modal_cases


def _required_cases_for_profile(
    prof: Mapping[str, Any],
    *,
    modal_cases: Sequence[str] | None = None,
) -> list[str]:
    roles = prof["case_roles"]
    req = [
        *(modal_cases if modal_cases else ("Modal",)),
        roles["spectrum_case_x"],
        roles["spectrum_case_y"],
        *prof["dead_load_patterns"],
        roles["live_load_pattern"],
    ]
    eq_cases = prof.get("equivalent_static_cases")
    if isinstance(eq_cases, Mapping):
        req.extend((eq_cases["X"], eq_cases["Y"]))
    vert = prof.get("vertical_seismic_case")
    if isinstance(vert, Mapping):
        req.append(vert["name"])
    two_stage = prof.get("two_stage_basement_spectrum")
    if isinstance(two_stage, Mapping):
        for k in ("lower_x", "lower_y", "upper_x", "upper_y"):
            req.append(two_stage[k])
        if two_stage.get("vertical"):
            req.append(two_stage["vertical"])
    return sorted(set(req))


def _resolve_generic_modal_and_cases(
    spectrum_def_rows: Sequence[Mapping[str, Any]],
    load_pattern_rows: Sequence[Mapping[str, Any]],
    *,
    modal_case: str | None = None,
) -> tuple[str, list[str], list[str]]:
    explicit_modal = modal_case.strip() if isinstance(modal_case, str) and modal_case.strip() else None
    ordered_modals: list[str] = []
    if explicit_modal:
        ordered_modals.append(explicit_modal)
    spec_names: list[str] = []
    for r in spectrum_def_rows:
        axis = str(r.get("LoadName") or "")
        nm = r.get("Name")
        mc = r.get("ModalCase")
        if axis in ("U1", "U2") and nm:
            spec_names.append(str(nm))
            if mc not in (None, "", "None") and str(mc) not in ordered_modals:
                ordered_modals.append(str(mc))
    if not ordered_modals:
        ordered_modals.append("Modal")
    dead_pats, live_pats = _classify_load_patterns(load_pattern_rows)
    required_cases = sorted(set([*ordered_modals, *spec_names, *dead_pats, *live_pats]))
    return ordered_modals[0], ordered_modals, required_cases


def capture_preflight_on_sap(
    sap: Any,
    *,
    prof: Mapping[str, Any] | None = None,
    mode: str = "profile",
    scope: str = "upper",
    include_response_tables: bool = False,
    process_id: int | None = None,
    modal_case: str | None = None,
    sds: float | None = None,
    sd1: float | None = None,
    declared_d: float | None = None,
    occupancy_min_n: float | None = None,
    occupancy_class: str | None = None,
    coupling_beam_role: str | None = None,
) -> dict[str, Any]:
    """Run read-only pre-flight capture & audit on an already-connected SapModel."""
    use_coeff = (mode == "coefficient") or (prof is None)
    model_filename = sap.GetModelFilename(True)
    canonical_model_filename = _resolve_canonical_edb_path(model_filename)
    sha_before = _file_sha256_or_none(canonical_model_filename)
    locked_before = sap.GetModelIsLocked()
    units_before = sap.GetPresentUnits()
    if locked_before is True:
        # Refresh even when the enum already reads as 6: COM length getters can
        # otherwise stay 1000x smaller than the metre tables.
        ret = sap.SetPresentUnits(CAPTURE_UNIT_CODE)
        if ret != 0:
            raise RuntimeError(f"SET_UNITS_KN_M_C_FAILED:ret={ret}")
        units_now = sap.GetPresentUnits()
        if units_now != CAPTURE_UNIT_CODE:
            raise RuntimeError(f"UNITS_VERIFY_FAILED:got={units_now}")
    else:
        units_now = units_before

    db = sap.DatabaseTables
    # Direct API avoids ETABS DatabaseTables display-filter omission of user patterns.
    lp_names = _read_api_name_list(sap.LoadPatterns, "LOAD_PATTERNS")
    lc_names = _read_api_name_list(sap.LoadCases, "LOAD_CASES")

    t_stories = read_table(db, "Story Definitions")["rows"]
    t_tower = read_table(db, "Tower and Base Story Definitions")["rows"]
    t_spec_defs = read_table(db, "Load Case Definitions - Response Spectrum")["rows"]
    t_combos = read_table(db, "Load Combination Definitions")["rows"]
    t_sec_sum = read_table(db, "Frame Section Property Definitions - Summary")["rows"]
    t_sec_rect = read_table(db, "Frame Section Property Definitions - Concrete Rectangular")["rows"]
    t_sec_asgn = read_table(db, "Frame Assignments - Section Properties")["rows"]
    t_col_conn = read_table(db, "Column Object Connectivity")["rows"]
    t_beam_conn = read_table(db, "Beam Object Connectivity")["rows"]
    t_wall_prop = read_table(db, "Wall Property Definitions - Specified")["rows"]
    t_slab_prop = read_table(db, "Slab Property Definitions")["rows"]
    t_area_asgn = read_table(db, "Area Assignments - Section Properties")["rows"]
    t_modal_mass = read_table(db, "Modal Participating Mass Ratios")["rows"]

    modal_schema = field_schema(db, "Modal Participating Mass Ratios")
    modal_units = (
        modal_schema.get("units_by_field")
        if isinstance(modal_schema, Mapping) and modal_schema.get("status") == "OK"
        else None
    )

    available_tables = _available_table_names(db)
    table_capture_errors: dict[str, str] = {}

    def _read_critical_opt(key: str) -> list[dict[str, Any]]:
        res = _read_catalog_table_with_status(db, key, available_tables)
        if res.get("status") == "CAPTURE_ERROR":
            table_capture_errors[key] = str(res.get("error") or "CAPTURE_ERROR")
            return []
        return list(res.get("rows") or [])

    t_lp_defs = _complete_load_pattern_definitions(
        sap, _read_optional_table(db, "Load Pattern Definitions"),
    )
    t_mass_src = _read_optional_table(db, "Mass Source Definition")
    t_spec_funcs = _read_optional_table(db, "Functions - Response Spectrum - TSC-2018")
    if not t_spec_funcs:
        t_spec_funcs = _read_optional_table(db, "Functions - Response Spectrum - User Defined")
    t_area_mod_ov_read = _read_area_modifier_override_table(db)
    t_area_mod_ov = t_area_mod_ov_read["rows"] if t_area_mod_ov_read["status"] in ("CAPTURED", "EMPTY_TABLE") else []
    t_spring_props = _read_critical_opt("Spring Property Definitions - Area Springs")
    t_area_springs = _read_optional_table(db, "Area Assignments - Area Springs")
    t_lc_summary = _read_critical_opt("Load Case Definitions - Summary")
    t_wall_conn = _read_critical_opt("Wall Object Connectivity")
    t_pt_coords = _read_critical_opt("Point Object Connectivity")
    t_joint_restraints = _read_optional_table(db, "Joint Assignments - Restraints")

    if use_coeff:
        active_modal_case, required_modal_cases, required_cases = _resolve_generic_modal_and_cases(
            t_spec_defs, t_lp_defs, modal_case=modal_case,
        )
        profile_id_for_snap: Any = GENERIC_PROFILE_ID
    else:
        assert prof is not None
        active_modal_case, required_modal_cases = _resolve_modal_cases(
            prof, t_spec_defs, scope=scope, modal_case=modal_case,
        )
        required_cases = _required_cases_for_profile(prof, modal_cases=required_modal_cases)
        profile_id_for_snap = prof["id"]
    assigned_area_names = _assigned_area_property_names(t_area_asgn)

    area_modifiers_by_name: dict[str, list[Any]] = {}
    for kind, rows in (("wall", t_wall_prop), ("slab", t_slab_prop)):
        for row in rows:
            nm = row.get("Name")
            if not nm:
                continue
            name_str = str(nm)
            if kind == "slab" and _is_mat_foundation_slab_row(row):
                continue
            if assigned_area_names and name_str not in assigned_area_names:
                continue
            mods, ret = sap.PropArea.GetModifiers(name_str)
            if ret != 0:
                raise RuntimeError(f"PROP_AREA_GET_MODIFIERS_FAILED:{name_str}:ret={ret}")
            area_modifiers_by_name[name_str] = list(mods)

    response_tables: dict[str, Any] = {}
    selection_restored = True
    if include_response_tables:
        orig_cases = selected_cases(db)
        if use_coeff:
            desired_candidates = list(required_cases)
        else:
            assert prof is not None
            roles = prof["case_roles"]
            desired_candidates = [
                *prof["dead_load_patterns"],
                *prof["weight_dead_patterns"],
                roles["live_load_pattern"],
                roles["spectrum_case_x"],
                roles["spectrum_case_y"],
                *required_modal_cases,
            ]
            vert = prof.get("vertical_seismic_case")
            if isinstance(vert, Mapping):
                desired_candidates.append(vert["name"])
            eq_cases = prof.get("equivalent_static_cases")
            if isinstance(eq_cases, Mapping):
                desired_candidates.extend((eq_cases["X"], eq_cases["Y"]))
            two_stage = prof.get("two_stage_basement_spectrum")
            if isinstance(two_stage, Mapping):
                for k in ("lower_x", "lower_y", "upper_x", "upper_y"):
                    desired_candidates.append(two_stage[k])
                if two_stage.get("vertical"):
                    desired_candidates.append(two_stage["vertical"])
        lc_set = set(lc_names)
        target_cases = tuple(dict.fromkeys(c for c in desired_candidates if c in lc_set))
        try:
            set_cases(db, target_cases)
            got_cases = selected_cases(db)
            if len(got_cases) != len(target_cases) or set(got_cases) != set(target_cases):
                raise RuntimeError("TEMPORARY_CASE_SELECTION_NOT_CONFIRMED")
            for key in (
                "Base Reactions",
                "Story Forces",
                "Story Drifts",
                "Story Max Over Avg Drifts",
                "Mass Summary by Story",
            ):
                response_tables[key] = read_table(db, key)
        finally:
            set_cases(db, orig_cases)
            restored_cases = selected_cases(db)
            if len(restored_cases) != len(orig_cases) or set(restored_cases) != set(orig_cases):
                selection_restored = False
                raise RuntimeError("CRITICAL_ETABS_DISPLAY_SELECTION_RESTORE_FAILED")

    case_statuses = _read_case_statuses(sap)
    locked_after = sap.GetModelIsLocked()
    units_after = sap.GetPresentUnits()
    sha_after = _file_sha256_or_none(canonical_model_filename)
    if locked_before != locked_after or (locked_before is True and units_after != CAPTURE_UNIT_CODE):
        raise RuntimeError("CRITICAL_ETABS_LOCK_OR_UNITS_CHANGED")

    gen_proof = verify_analysis_generation_proof(
        {
            "model_locked_before": locked_before,
            "model_locked_after": locked_after,
            "units": units_after,
            "same_session_capture": True,
            "selection_restored": selection_restored,
            "model_sha_before": sha_before,
            "model_sha_after": sha_after,
            "case_statuses": case_statuses,
        },
        required_cases=required_cases,
    )

    seismic_static_cases = _discover_seismic_static_cases(
        sap,
        lc_names,
        t_lp_defs,
        db=db,
        case_statuses=case_statuses,
        available_tables=available_tables,
    )
    eq_map = prof.get("equivalent_static_cases") if (not use_coeff and isinstance(prof, Mapping)) else None
    profile_static_cases = tuple(eq_map.values()) if isinstance(eq_map, Mapping) else ()
    v08_diag: dict[str, Any] = {}
    base_shear_scaling = _bind_live_native_v08_scaling(
        sap,
        lc_names,
        t_spec_defs,
        profile_static_cases=profile_static_cases,
        seismic_static_cases=seismic_static_cases,
        diagnostics=v08_diag,
    )
    load_case_types = {
        str(row["Name"]).strip(): str(row["Type"]).strip()
        for row in t_lc_summary
        if isinstance(row, Mapping) and row.get("Name") and row.get("Type")
    }

    etabs_version = _read_etabs_version(sap)
    snapshot = build_preflight_snapshot_from_tables(
        load_patterns=lp_names,
        load_cases=lc_names,
        stories_rows=t_stories,
        tower_rows=t_tower,
        spectrum_def_rows=t_spec_defs,
        combo_rows=t_combos,
        section_summary_rows=t_sec_sum,
        rect_section_rows=t_sec_rect,
        section_assignment_rows=t_sec_asgn,
        column_connectivity_rows=t_col_conn,
        beam_connectivity_rows=t_beam_conn,
        wall_property_rows=t_wall_prop,
        slab_property_rows=t_slab_prop,
        area_modifiers_by_name=area_modifiers_by_name,
        area_assignment_rows=t_area_asgn,
        modal_mass_rows=t_modal_mass,
        modal_mass_units=modal_units,
        active_modal_case=active_modal_case,
        load_pattern_rows=t_lp_defs,
        mass_source_rows=t_mass_src,
        spectrum_function_rows=t_spec_funcs,
        area_modifier_override_rows=t_area_mod_ov,
        area_modifier_override_table_status=t_area_mod_ov_read["status"],
        spring_property_rows=t_spring_props,
        area_spring_assignment_rows=t_area_springs,
        load_case_summary_rows=t_lc_summary,
        wall_connectivity_rows=t_wall_conn,
        point_coordinates_rows=t_pt_coords,
        joint_restraint_rows=t_joint_restraints,
        coupling_beam_role=coupling_beam_role,
        model_locked=locked_before,
        units=units_now,
        generation_proof=gen_proof,
        base_shear_scaling=base_shear_scaling,
        model_profile=profile_id_for_snap,
        etabs_version=etabs_version,
        seismic_static_cases=seismic_static_cases,
        load_case_types=load_case_types or None,
        table_capture_errors=table_capture_errors or None,
        v08_bind_diagnostic=v08_diag if (base_shear_scaling is None and v08_diag) else None,
    )
    if str(canonical_model_filename) != str(model_filename):
        snapshot["capture_metadata"]["raw_model_filename"] = str(model_filename)
        snapshot["capture_metadata"]["model_filename"] = str(canonical_model_filename)
    if use_coeff:
        audit = audit_tbdy_model_by_coefficients(
            snapshot,
            sds=sds,
            sd1=sd1,
            declared_d=declared_d,
            occupancy_min_n=occupancy_min_n,
            occupancy_class=occupancy_class,
            scope=scope,
        )
    else:
        audit = audit_tbdy_model_preflight(snapshot, profile=prof, scope=scope)
    payload: dict[str, Any] = {
        "schema": SCHEMA,
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "model_filename": str(canonical_model_filename),
        **({"raw_model_filename": str(model_filename)} if str(canonical_model_filename) != str(model_filename) else {}),
        "process_id": process_id,
        "model_locked_before": locked_before,
        "model_locked_after": locked_after,
        "units_before": units_before,
        "units_after": units_after,
        "selection_restored": selection_restored,
        "generation_proof": gen_proof,
        "snapshot": snapshot,
        "preflight_audit": audit,
        "response_tables": response_tables,
        "analysis_generation_proven": gen_proof["analysis_generation_proven"],
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }
    payload["payload_sha256"] = digest(payload)
    return payload


def detect_live_model_profile(sap: Any) -> dict[str, Any]:
    """Inspect a connected ETABS SapModel (read-only) and detect its matching bundled profile."""
    db = sap.DatabaseTables
    lp_names = _read_api_name_list(sap.LoadPatterns, "LOAD_PATTERNS")
    t_spec_defs = read_table(db, "Load Case Definitions - Response Spectrum")["rows"]
    t_combos = read_table(db, "Load Combination Definitions")["rows"]
    spec_names = sorted({str(r["Name"]) for r in t_spec_defs if r.get("Name")})
    combo_names = sorted({str(r["Name"]) for r in t_combos if r.get("Name")})
    return detect_model_profile(
        defined_combination_names=combo_names,
        spectrum_case_names=spec_names,
        load_patterns=lp_names,
    )


def detect_live_model_profile_by_pid(process_id: int | None = None) -> dict[str, Any]:
    """Attach read-only to a running ETABS process and detect its matching bundled profile."""
    return _with_etabs(process_id, detect_live_model_profile)


def capture_live_preflight_snapshot(
    process_id: int | None = None,
    *,
    profile: Any = None,
    mode: str = "profile",
    scope: str = "upper",
    include_response_tables: bool = False,
    modal_case: str | None = None,
    sds: float | None = None,
    sd1: float | None = None,
    declared_d: float | None = None,
    occupancy_min_n: float | None = None,
    occupancy_class: str | None = None,
    coupling_beam_role: str | None = None,
) -> dict[str, Any]:
    """Read-only live ETABS pre-flight capture, audit and sealed receipt."""
    is_auto_profile = isinstance(profile, str) and profile.strip().casefold() == "auto"
    is_coeff_profile = isinstance(profile, str) and profile.strip().casefold() in (
        "coefficient",
        GENERIC_PROFILE_ID.casefold(),
    )

    def _run(sap: Any) -> dict[str, Any]:
        if mode == "coefficient" or is_coeff_profile:
            return capture_preflight_on_sap(
                sap,
                prof=None,
                mode="coefficient",
                scope=scope,
                include_response_tables=include_response_tables,
                process_id=process_id,
                modal_case=modal_case,
                sds=sds,
                sd1=sd1,
                declared_d=declared_d,
                occupancy_min_n=occupancy_min_n,
                occupancy_class=occupancy_class,
                coupling_beam_role=coupling_beam_role,
            )
        if mode == "auto" or is_auto_profile:
            det = detect_live_model_profile(sap)
            if det["status"] == "MATCHED" and det.get("profile_id"):
                prof = resolve_model_profile(det["profile_id"])
                return capture_preflight_on_sap(
                    sap,
                    prof=prof,
                    mode="profile",
                    scope=scope,
                    include_response_tables=include_response_tables,
                    process_id=process_id,
                    modal_case=modal_case,
                    sds=sds,
                    sd1=sd1,
                    declared_d=declared_d,
                    occupancy_min_n=occupancy_min_n,
                    occupancy_class=occupancy_class,
                    coupling_beam_role=coupling_beam_role,
                )
            if det["status"] == "UNMATCHED" and mode == "auto":
                return capture_preflight_on_sap(
                    sap,
                    prof=None,
                    mode="coefficient",
                    scope=scope,
                    include_response_tables=include_response_tables,
                    process_id=process_id,
                    modal_case=modal_case,
                    sds=sds,
                    sd1=sd1,
                    declared_d=declared_d,
                    occupancy_min_n=occupancy_min_n,
                    occupancy_class=occupancy_class,
                    coupling_beam_role=coupling_beam_role,
                )
            raise ModelProfileError(f"MODEL_PROFILE_AUTO_DETECT_{det['status']}")
        prof = resolve_model_profile(profile)
        return capture_preflight_on_sap(
            sap,
            prof=prof,
            mode="profile",
            scope=scope,
            include_response_tables=include_response_tables,
            process_id=process_id,
            modal_case=modal_case,
            sds=sds,
            sd1=sd1,
            declared_d=declared_d,
            occupancy_min_n=occupancy_min_n,
            occupancy_class=occupancy_class,
            coupling_beam_role=coupling_beam_role,
        )

    return _with_etabs(process_id, _run)
