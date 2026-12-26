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
from .engineering.generation_proof import verify_analysis_generation_proof
from .engineering.model_audit_gate import audit_tbdy_model_preflight
from .etabs_source_gateway_windows import read_table, selected_cases, set_cases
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
    active_modal_case: str | None = None,
    model_locked: bool | None = None,
    units: int | None = None,
    analysis_generation_proven: bool = False,
    generation_proof: Mapping[str, Any] | None = None,
    base_shear_scaling: Mapping[str, Any] | None = None,
    model_profile: Any = None,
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
        if explicit_modal is not None and has_case_col:
            filtered = [r for r in modal_mass_rows if str(r.get("Case") or "") == explicit_modal]
            if filtered:
                last_modal = filtered[-1]
                modal_participation = {
                    "modal_case": explicit_modal,
                    "ux_cumulative": _to_float_or_none(last_modal.get("SumUX")),
                    "uy_cumulative": _to_float_or_none(last_modal.get("SumUY")),
                }
        else:
            last_modal = modal_mass_rows[-1]
            modal_participation = {
                "ux_cumulative": _to_float_or_none(last_modal.get("SumUX")),
                "uy_cumulative": _to_float_or_none(last_modal.get("SumUY")),
            }

    spectrum_defs: dict[str, dict[str, Any]] = {}
    for row in spectrum_def_rows:
        nm = row.get("Name")
        if not nm:
            continue
        entry: dict[str, Any] = {
            "axis": row.get("LoadName"),
            "function": row.get("Function"),
            "sf": _to_float_or_none(row.get("TransAccSF")),
        }
        if "EccenRatio" in row:
            entry["eccen_ratio"] = _to_float_or_none(row.get("EccenRatio"))
        spectrum_defs[str(nm)] = entry

    area_mods = _build_area_modifiers_list(
        wall_property_rows,
        slab_property_rows,
        area_modifiers_by_name,
        area_assignment_rows=area_assignment_rows,
    )
    preflight_inputs: dict[str, Any] = {
        "defined_load_patterns": [str(x) for x in load_patterns],
        "defined_case_names": [str(x) for x in load_cases],
        "modal_participation": modal_participation,
        "spectrum_definitions": spectrum_defs,
        "stories": stories,
    }
    if base_shear_scaling is not None:
        preflight_inputs["base_shear_scaling"] = dict(base_shear_scaling)
    if area_mods is not None:
        preflight_inputs["area_property_modifiers"] = area_mods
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
            "tables": {
                "SECTION_SUMMARY": _tbl(section_summary_rows),
                "RECTANGULAR_SECTIONS": _tbl(rect_section_rows),
                "SECTION_ASSIGNMENTS": _tbl(section_assignment_rows),
                "COLUMN_CONNECTIVITY": _tbl(column_connectivity_rows),
                "BEAM_CONNECTIVITY": _tbl(beam_connectivity_rows),
            }
        },
        "preflight_inputs": preflight_inputs,
    }
    if model_profile is not None:
        snapshot["model_profile"] = model_profile
    return snapshot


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


def capture_preflight_on_sap(
    sap: Any,
    *,
    prof: Mapping[str, Any],
    scope: str = "upper",
    include_response_tables: bool = False,
    process_id: int | None = None,
    modal_case: str | None = None,
) -> dict[str, Any]:
    """Run read-only pre-flight capture & audit on an already-connected SapModel."""
    model_filename = sap.GetModelFilename(True)
    sha_before = _file_sha256_or_none(model_filename)
    locked_before = sap.GetModelIsLocked()
    units_before = sap.GetPresentUnits()
    if units_before != CAPTURE_UNIT_CODE:
        ret = sap.SetPresentUnits(CAPTURE_UNIT_CODE)
        if ret != 0:
            raise RuntimeError(f"SET_UNITS_KN_M_C_FAILED:ret={ret}")
    units_now = sap.GetPresentUnits()
    if units_now != CAPTURE_UNIT_CODE:
        raise RuntimeError(f"UNITS_VERIFY_FAILED:got={units_now}")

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

    active_modal_case, required_modal_cases = _resolve_modal_cases(
        prof, t_spec_defs, scope=scope, modal_case=modal_case,
    )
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
    sha_after = _file_sha256_or_none(model_filename)
    if locked_before != locked_after or units_after != CAPTURE_UNIT_CODE:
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
        required_cases=_required_cases_for_profile(prof, modal_cases=required_modal_cases),
    )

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
        active_modal_case=active_modal_case,
        model_locked=locked_before,
        units=units_now,
        generation_proof=gen_proof,
        model_profile=prof["id"],
    )
    audit = audit_tbdy_model_preflight(snapshot, profile=prof, scope=scope)
    payload: dict[str, Any] = {
        "schema": SCHEMA,
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "model_filename": str(model_filename),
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
    scope: str = "upper",
    include_response_tables: bool = False,
    modal_case: str | None = None,
) -> dict[str, Any]:
    """Read-only live ETABS pre-flight capture, audit and sealed receipt."""
    is_auto = isinstance(profile, str) and profile.strip().casefold() == "auto"

    def _run(sap: Any) -> dict[str, Any]:
        if is_auto:
            det = detect_live_model_profile(sap)
            if det["status"] != "MATCHED" or not det.get("profile_id"):
                raise ModelProfileError(f"MODEL_PROFILE_AUTO_DETECT_{det['status']}")
            prof = resolve_model_profile(det["profile_id"])
        else:
            prof = resolve_model_profile(profile)
        return capture_preflight_on_sap(
            sap,
            prof=prof,
            scope=scope,
            include_response_tables=include_response_tables,
            process_id=process_id,
            modal_case=modal_case,
        )

    return _with_etabs(process_id, _run)
