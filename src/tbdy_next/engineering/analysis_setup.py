"""R03 source audit for concrete design selections and analysis settings."""
from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy
from hashlib import sha256
import math
import re
from collections.abc import Sequence
from typing import Any, Mapping

from ..compiled_dag import canonical_json
from ..vs05_d4_source_authority import COMBOS, SUMMARY, _case_summary, _combo_source, _source_table, _text

DESIGN_COMBOS = "Concrete Frame Design Load Combination Data"
STATIC_CASES = "Load Case Definitions - Linear Static"
GATE = "ANALYSIS_BASIS_GATE"
STAGE = "r03-analysis-setup"
ADOPTED_ANALYSIS_SCHEMA = "tbdy.next.adopted-analysis-basis.v1"
ADOPTED_ANALYSIS_PENDING = "ADOPTED_ANALYSIS_BASIS_ENGINEERING_ACCEPTANCE_PENDING"
_ADMISSION_CODES = frozenset({"APPROVED_MODEL_PROFILE_MISSING",
    "APPROVED_LOAD_ROLES_AND_DESIGN_FAMILIES_MISSING", "LOAD_CASE_ROLES_UNAPPROVED",
    "LOAD_CASE_ROLES_AND_REMAINING_DESIGN_FAMILIES_UNAPPROVED",
    "ANALYSIS_GENERATION_NOT_PROVEN"})


def normalize_analysis_basis(raw: Any, *, source_data_sha256: str) -> dict[str, Any]:
    """Validate explicit calculation assumptions, never infer engineering approval.

    This is an input contract for a source-bound scenario. A supplied review
    reference is an attribution, not an independently verified solver log.
    Native source validation and formal acceptance remain separate outcomes.
    """
    keys = {"schema", "basis_id", "basis_role", "engineering_approval", "source_data_sha256",
            "decision_reference", "model_profile", "case_roles", "design_groups", "generation"}
    if (not isinstance(raw, Mapping) or set(raw) != keys or raw["schema"] != ADOPTED_ANALYSIS_SCHEMA
            or raw["basis_role"] != "ADOPTED_CALCULATION_ASSUMPTIONS"
            or raw["engineering_approval"] != "NOT_GRANTED"):
        raise ValueError("ANALYSIS_BASIS_SCHEMA_INVALID")
    if (not isinstance(source_data_sha256, str) or re.fullmatch(r"[0-9a-f]{64}", source_data_sha256) is None
            or raw["source_data_sha256"] != source_data_sha256):
        raise ValueError("ANALYSIS_BASIS_NATIVE_SOURCE_MISMATCH")

    def label(value):
        return isinstance(value, str) and bool(value.strip()) and value == value.strip() and len(value) <= 2048

    def names(value):
        return (isinstance(value, list) and bool(value) and all(label(x) for x in value)
                and len(value) == len(set(value)))

    if not all(label(raw[key]) for key in ("basis_id", "decision_reference")):
        raise ValueError("ANALYSIS_BASIS_DECISION_REFERENCE_REQUIRED")
    profile = raw["model_profile"]
    if (not isinstance(profile, Mapping)
            or set(profile) != {"profile_id", "structural_system", "ductility_level", "decision_reference"}
            or not all(label(value) for value in profile.values())):
        raise ValueError("ANALYSIS_BASIS_MODEL_PROFILE_INVALID")
    roles, groups, generation = raw["case_roles"], raw["design_groups"], raw["generation"]
    allowed_roles = {"GRAVITY", "STATIC_SEISMIC", "RESPONSE_SPECTRUM", "MODAL", "WIND", "OTHER_STATIC"}
    if (not isinstance(roles, Mapping) or not roles or not all(label(k) for k in roles)
            or any(not isinstance(value, str) or value not in allowed_roles for value in roles.values())):
        raise ValueError("ANALYSIS_BASIS_CASE_ROLES_INVALID")
    if (not isinstance(groups, Mapping) or not groups or not all(label(k) for k in groups)
            or not all(names(value) for value in groups.values())):
        raise ValueError("ANALYSIS_BASIS_DESIGN_GROUPS_INVALID")
    if (not isinstance(generation, Mapping)
            or set(generation) != {"analysis_run_id", "source_analysis_order", "completed_case_names", "decision_reference"}
            or not all(label(generation[key]) for key in ("analysis_run_id", "decision_reference"))
            or generation["source_analysis_order"] != "FIRST_ORDER"
            or not names(generation["completed_case_names"])):
        raise ValueError("ANALYSIS_BASIS_GENERATION_INVALID_OR_UNSUPPORTED")
    result = deepcopy(dict(raw))
    result["generation"]["completed_case_names"] = sorted(generation["completed_case_names"])
    result["design_groups"] = {key: sorted(values) for key, values in sorted(groups.items())}
    result["case_roles"] = dict(sorted(roles.items()))
    return result


def _has_verified_seismic_mass_source(combo_source: Mapping[str, Any]) -> bool:
    try:
        tables = combo_source.get("table_reads") or {}
        if not isinstance(tables, Mapping):
            return False

        def positive_finite(value: Any) -> bool:
            try:
                num = float(value)
            except (TypeError, ValueError):
                return False
            return num > 0 and num < float("inf")

        mass_def = tables.get("Mass Source Definition") or {}
        if not isinstance(mass_def, Mapping) or mass_def.get("status") != "CAPTURED":
            return False
        rows = mass_def.get("rows")
        if not isinstance(rows, list) or not rows:
            return False
        if not any(
            isinstance(row, Mapping)
            and row.get("IsDefault") == "Yes"
            and row.get("SourceSelf") == "Yes"
            and row.get("SourceLoads") == "Yes"
            for row in rows
        ):
            return False
        for row in rows:
            if not isinstance(row, Mapping):
                continue
            load_pattern = row.get("LoadPattern")
            if load_pattern is not None and str(load_pattern).strip() not in ("", "None"):
                if not positive_finite(row.get("Multiplier")):
                    return False

        summary = tables.get("Mass Summary by Story") or {}
        if not isinstance(summary, Mapping) or summary.get("status") != "CAPTURED":
            return False
        units = ((summary.get("field_metadata") or {}).get("units_by_field") or {})
        if not isinstance(units, Mapping):
            return False
        allowed_units = {"ton", "kN-s2/m"}
        if units.get("UX") not in allowed_units or units.get("UY") not in allowed_units:
            return False
        rows = summary.get("rows")
        if not isinstance(rows, list) or not rows:
            return False
        for row in rows:
            if not isinstance(row, Mapping):
                continue
            story = row.get("Story")
            if story is None or str(story).strip().lower() == "base":
                continue
            if positive_finite(row.get("UX")) and positive_finite(row.get("UY")):
                return True
        return False
    except Exception:
        return False


def _adopt_calculation_basis(snapshot, analysis_setup, assigned, archived_order):
    """Require complete native definitions and exact assigned scope before use."""
    from .design_scenario import _digest, _source_data, validate_design_scenario
    lineage = validate_design_scenario(snapshot)
    if lineage is None:
        raise ValueError("ANALYSIS_BASIS_REQUIRES_PREPARED_SCENARIO")
    if snapshot.get("analysis_archive") is not None and not archived_order:
        raise ValueError("ANALYSIS_BASIS_REQUESTED_SOLVER_ARCHIVE_UNBOUND")
    basis = normalize_analysis_basis(snapshot["analysis_basis"], source_data_sha256=_digest(_source_data(snapshot)))
    if (not analysis_setup.get("definition_coverage_known")
            or analysis_setup.get("source_capture_scope") != "SAME_CAPTURE"):
        raise ValueError("ANALYSIS_BASIS_NATIVE_DEFINITIONS_UNRESOLVED")
    combo_source = snapshot.get("vs04_basis_probe") or {}
    cases = _case_summary(combo_source.get("table_reads") or {}, require_key=True)
    if (set(basis["case_roles"]) != set(cases)
            or set(basis["generation"]["completed_case_names"]) != set(cases)):
        raise ValueError("ANALYSIS_BASIS_CASE_POPULATION_MISMATCH")
    for name, case in cases.items():
        kind, role = case["type"], basis["case_roles"][name]
        modal_kinds = {"Modal", "Modal - Ritz", "Modal - Eigen"}
        if ((kind == "Response Spectrum" and role != "RESPONSE_SPECTRUM")
                or (kind in modal_kinds and role != "MODAL")
                or (kind == "Linear Static" and role not in {"GRAVITY", "STATIC_SEISMIC", "WIND", "OTHER_STATIC"})
                or kind not in {"Response Spectrum", "Linear Static"} | modal_kinds):
            raise ValueError("ANALYSIS_BASIS_CASE_ROLE_OR_TYPE_UNSUPPORTED:" + name)
    force_groups = {k: sorted(v) for k, v in ((assigned or {}).get("assigned_groups") or {}).items() if v}
    declared = basis["design_groups"]
    if (not force_groups or any(declared.get(key) != value for key, value in force_groups.items())
            or not {name for values in declared.values() for name in values}
                   <= set(analysis_setup.get("defined_combination_names") or ())):
        raise ValueError("ANALYSIS_BASIS_ASSIGNED_GROUP_POPULATION_MISMATCH")
    catalog = assigned["project_role_catalog"]
    if catalog["scope"] != "upper":
        raise ValueError("ANALYSIS_BASIS_COLUMN_SCOPE_UNSUPPORTED")
    # Full explicitly assigned books already supported by the existing contract
    # retain their exact force-request roles. A scoped PMM request can supplement
    # those roles only from the configured, complete same-capture catalog.
    required_slice = set(catalog["column_slice_families"])
    if ("weight" in catalog.get("incomplete_families", ())
            and _has_verified_seismic_mass_source(combo_source)):
        required_slice.discard("weight")
    if set(force_groups) != set(catalog["active_families"]):
        if (assigned["profile"] != catalog["profile"]
                or not required_slice <= declared.keys()
                or not declared.keys() <= set(catalog["active_families"])
                or any(catalog["available_groups"].get(key) != declared[key]
                       for key in declared.keys() - force_groups.keys())):
            raise ValueError("ANALYSIS_BASIS_PROJECT_ROLE_POPULATION_MISMATCH")
    elif declared != force_groups:
        raise ValueError("ANALYSIS_BASIS_ASSIGNED_GROUP_POPULATION_MISMATCH")
    # A named nonlinear stiffness predecessor contradicts this supported route.
    # NonlinCase=None, in contrast, is never treated as proof of first order.
    if any(row.get("nonlinear_case") not in (None, "", "None")
           for row in analysis_setup.get("linear_static_settings") or ()):
        raise ValueError("ANALYSIS_BASIS_FIRST_ORDER_CONFLICTS_WITH_NATIVE_PREDECESSOR")
    # An explicit P-Delta stiffness record cannot be relabelled first order.
    # A Nonlinear Case / None entry is an unresolved initial condition, so it
    # may only accompany the explicit adopted assumption, never source proof.
    if not archived_order and any(
        row.get("stiffness_setting") not in {"Unstressed", "Zero Initial Conditions", "Nonlinear Case"}
        for row in analysis_setup.get("linear_static_settings") or ()
    ):
        raise ValueError("ANALYSIS_BASIS_FIRST_ORDER_STIFFNESS_SETTING_CONFLICT_OR_UNSUPPORTED")
    second = snapshot.get("second_order_basis")
    if second is not None and second.get("source_analysis_order") != basis["generation"]["source_analysis_order"]:
        raise ValueError("ANALYSIS_BASIS_SECOND_ORDER_INPUT_CONFLICT")
    return basis


def audit_model_analysis_setup(
    gateway_capture: Mapping[str, Any], *,
    combo_capture: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Inspect native definitions and selections without assigning project roles."""
    gateway_tables = gateway_capture.get("table_reads") or {}
    combo_tables = gateway_tables if combo_capture is None else combo_capture.get("table_reads") or {}
    if not isinstance(gateway_tables, Mapping):
        gateway_tables = {}
    if not isinstance(combo_tables, Mapping):
        combo_tables = {}
    blockers, diagnostics = [], {}
    cases, graph, selections, settings = {}, None, None, []
    try:
        cases = _case_summary(combo_tables, require_key=True)
        parsed = _combo_source(combo_tables, cases, include_graph=True, require_key=True)
        if not parsed["candidate_operator_reference_shape_observed"]:
            diagnostics["combination_graph"] = {
                key: parsed[key] for key in ("source_warnings", "cycle_candidates",
                    "unknown_reference_count", "unknown_references", "unsupported_operator_combinations")
            }
            blockers.append("COMBINATION_GRAPH_UNRESOLVED")
        graph = parsed
    except (ValueError, KeyError, TypeError, RecursionError) as exc:
        diagnostics["combination_graph"] = str(exc)
        blockers.append("COMBINATION_GRAPH_UNAVAILABLE")

    try:
        rows = _source_table(combo_tables, DESIGN_COMBOS, {"ComboName", "ComboType"},
                             allow_empty=True, require_key=True)
        seen = set()
        selections = []
        for row in rows:
            name = _text(row["ComboName"], "DESIGN_COMBINATION_NAME")
            role = _text(row["ComboType"], "DESIGN_COMBINATION_TYPE")
            if name == "None" or role == "None" or (name, role) in seen:
                raise ValueError("DESIGN_COMBINATION_SELECTION_DUPLICATE_OR_INVALID")
            seen.add((name, role))
            selections.append({"combination": name, "design_type": role})
    except (ValueError, KeyError, TypeError) as exc:
        diagnostics["design_selection"] = str(exc)
        blockers.append("CONCRETE_DESIGN_COMBINATIONS_NOT_OBSERVED")
        selections = None

    if graph and selections is not None:
        unknown = sorted({r["combination"] for r in selections} - graph["typed_graph"].keys())
        if unknown:
            blockers.append("DESIGN_SELECTION_DEFINITION_UNRESOLVED")
            diagnostics["unresolved_selections"] = unknown

    try:
        raw_settings = _source_table(gateway_tables, STATIC_CASES, {"Name", "StiffType"},
                                     require_key=True)
        observed = {}
        for row in raw_settings:
            name = _text(row["Name"], "STATIC_CASE_NAME")
            stiffness = row["StiffType"]
            nonlin = row.get("NonlinCase")
            if stiffness not in (None, "", "None"):
                if "NonlinCase" not in row and stiffness == "Nonlinear Case":
                    raise ValueError("STATIC_CASE_NONLINEAR_PREDECESSOR_MISSING:" + name)
                # Each case has one header followed by rows for additional load terms.
                if name in observed:
                    raise ValueError("STATIC_CASE_DUPLICATE_HEADER:" + name)
                observed[name] = {"case": name, "stiffness_setting": stiffness,
                                  "nonlinear_case": nonlin}
            elif name not in observed or nonlin not in (None, "", "None", observed[name]["nonlinear_case"]):
                raise ValueError("STATIC_CASE_SETTINGS_HEADER_UNRESOLVED:" + name)
        settings = list(observed.values())
        if cases and combo_capture is None:
            expected = {name for name, case in cases.items() if case["type"] == "Linear Static"}
            if expected != observed.keys():
                blockers.append("LINEAR_STATIC_SETTINGS_COVERAGE_UNRESOLVED")
                diagnostics["static_settings_coverage"] = {
                    "missing_cases": sorted(expected - observed.keys()),
                    "unknown_cases": sorted(observed.keys() - expected),
                }
    except (ValueError, KeyError, TypeError) as exc:
        diagnostics["static_settings"] = str(exc)
        blockers.append("LINEAR_STATIC_SETTINGS_NOT_OBSERVED")

    # Model scope, engineering load roles and demand authority require approval
    # external to table capture. Presence in Strength is an ETABS fact only.
    blockers.extend(("APPROVED_MODEL_PROFILE_MISSING", "APPROVED_LOAD_ROLES_AND_DESIGN_FAMILIES_MISSING",
                     "ANALYSIS_GENERATION_NOT_PROVEN"))
    strength = sorted(r["combination"] for r in selections or [] if r["design_type"] == "Strength")
    if selections is not None and not strength:
        blockers.append("STRENGTH_DESIGN_COMBINATION_SELECTION_EMPTY")
    risk = {r["combo"]: r for r in (graph or {}).get("nonconcurrent_vector_risks", [])}
    roles_by_combination = defaultdict(list)
    for r in selections or []:
        roles_by_combination[r["combination"]].append(r["design_type"])
    strength_names = set(strength)
    combination_audit = []
    for name, group in sorted((graph or {}).get("typed_graph", {}).items()):
        lineage = risk.get(name, {})
        combination_audit.append({
            "combination": name,
            "operator": group["operator_etabs"],
            "spectral_case_references": lineage.get("spectrum_source_cases", []),
            "nonconcurrent_source_reasons": lineage.get("reason_codes", []),
            "observed_design_types": sorted(roles_by_combination[name]) if selections is not None else None,
            "selected_for_strength": None if selections is None else name in strength_names,
        })

    return {
        "schema": "tbdy.next.r03.model-analysis-setup-audit.v2",
        "check_id": GATE, "dag_declared_dependencies": ["ANALYSIS_GENERATION_GATE", "COMBINATION_DEFINITION_GATE"],
        "source_capture_scope": "SAME_CAPTURE" if combo_capture is None else "SEPARATE_CAPTURES",
        "status": "BLOCKED", "verdict": "NOT_PROVEN", "dag_execution_authority": "DENIED",
        "formal_compliance": "NOT_PROVEN", "engineering_release": "NOT_READY",
        "analysis_generation_proven": False,
        "analysis_order_proven": False, "nonlin_case_none_alone_proves_first_order": False,
        "model_profile_approved": False, "load_roles_approved": False, "complete_combo_book_approved": False,
        "design_demand_authorized": False,
        "case_definition_count": len(cases) if cases else None,
        "definition_coverage_known": bool(graph and graph["candidate_operator_reference_shape_observed"]),
        "defined_combination_names": sorted((graph or {}).get("typed_graph", {})),
        "operator_counts": (graph or {}).get("operator_counts", {}),
        "typed_graph_source_sha256": (graph or {}).get("typed_graph_source_hash"),
        "design_selection_observed": selections is not None,
        "design_selection_count": len(selections) if selections is not None else None,
        "design_selection_type_counts": dict(sorted(Counter(r["design_type"] for r in selections or []).items())),
        "strength_design_combinations": strength if selections is not None else None,
        "design_selection": sorted(selections, key=lambda r: (r["design_type"], r["combination"])) if selections is not None else None,
        "combination_audit": combination_audit,
        "linear_static_settings": sorted(settings, key=lambda r: r["case"]),
        "linear_static_stiffness_counts": dict(sorted(Counter(r["stiffness_setting"] for r in settings).items())),
        "blocker_codes": blockers,
        "diagnostics": diagnostics,
        "source_tables_sha256": sha256(canonical_json({
            **{key: combo_tables.get(key) for key in (SUMMARY, COMBOS, DESIGN_COMBOS)},
            STATIC_CASES: gateway_tables.get(STATIC_CASES),
        })).hexdigest(),
    }


def bind_analysis_setup(snapshot: Mapping[str, Any]) -> dict[str, Any]:
    """Reconcile the R03 source gate with the same combined capture."""
    probe = snapshot.get("vs04_basis_probe")
    metadata = snapshot.get("capture_metadata") or {}
    if (isinstance(probe, Mapping) and isinstance(metadata, Mapping)
            and probe.get("schema") == "tbdy.next.vs04e.basis-source-probe.v1"
            and probe.get("source_mode") == "LIVE_ETABS"
            and snapshot.get("source_mode") == "LIVE_ETABS"
            and metadata.get("vs04_same_session_capture") is True
            and probe.get("read_only_invariant_proven") is True
            and probe.get("units_before") == probe.get("units_after") == 6
            and probe.get("display_cases_before") == probe.get("display_cases_after")):
        return audit_model_analysis_setup(probe)
    result = audit_model_analysis_setup({})
    result["source_capture_scope"] = "UNVERIFIED"
    result["blocker_codes"].insert(0, "SAME_RUN_ANALYSIS_SETUP_CAPTURE_UNPROVEN")
    return result


def _to_float_or_none(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _is_steel_section(row: Mapping[str, Any]) -> bool:
    shape = str(row.get("Shape") or "").strip().casefold()
    return shape.startswith("steel ")


_COUPLING_ROLE_NONE = frozenset({"none", "not_applicable", "absent", "no", "ordinary_beams"})
_COUPLING_ROLE_PRESENT = frozenset({"present", "coupled", "yes"})
COUPLING_BEAM_HOLD_STATUSES = frozenset({
    "COUPLING_BEAM_ROLE_UNDECLARED",
    "COUPLING_BEAM_ROLE_INVALID",
    "COUPLING_BEAM_ROLE_CONFLICT",
    "COUPLING_BEAM_IDENTITIES_MISSING",
})


def normalize_coupling_beam_role(value: Any) -> str | None:
    """Return NONE, PRESENT, INVALID, or None when the engineer role is omitted."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    key = text.casefold().replace("-", "_")
    if key in _COUPLING_ROLE_NONE:
        return "NONE"
    if key in _COUPLING_ROLE_PRESENT:
        return "PRESENT"
    return "INVALID"


def detect_coupling_beam_uids_from_geometry(
    beam_rows: Sequence[Mapping[str, Any]],
    wall_rows: Sequence[Mapping[str, Any]],
    point_rows: Sequence[Mapping[str, Any]],
) -> set[str]:
    """Identify wall-to-wall beam candidates. Geometry alone does not prove a coupled-wall coupling-beam role."""
    if not beam_rows or not wall_rows or not point_rows:
        return set()
    points: dict[str, tuple[float, float, float]] = {}
    for row in point_rows:
        uid = row.get("UniqueName")
        if uid is None:
            continue
        x = _to_float_or_none(row.get("X") if "X" in row else row.get("GlobalX"))
        y = _to_float_or_none(row.get("Y") if "Y" in row else row.get("GlobalY"))
        z = _to_float_or_none(row.get("Z") if "Z" in row else row.get("GlobalZ"))
        if x is not None and y is not None and z is not None:
            points[str(uid)] = (x, y, z)
    if not points:
        return set()
    edges: list[tuple[str, tuple[float, float, float], tuple[float, float, float]]] = []
    for w in wall_rows:
        wuid = w.get("UniqueName")
        if wuid is None:
            continue
        coords: list[tuple[float, float, float]] = []
        for idx in range(1, 5):
            pt_id = w.get(f"UniquePt{idx}")
            if pt_id is not None and str(pt_id) in points:
                coords.append(points[str(pt_id)])
        if len(coords) < 3:
            continue
        for a, b in zip(coords, coords[1:] + coords[:1]):
            if abs(a[2] - b[2]) < 1e-6 and math.hypot(a[0] - b[0], a[1] - b[1]) > 1e-6:
                edges.append((str(wuid), a, b))
    if not edges:
        return set()
    coupling_uids: set[str] = set()
    for beam in beam_rows:
        buid = beam.get("UniqueName")
        pt_i = beam.get("UniquePtI")
        pt_j = beam.get("UniquePtJ")
        if buid is None or pt_i is None or pt_j is None:
            continue
        pa = points.get(str(pt_i))
        pb = points.get(str(pt_j))
        if pa is None or pb is None:
            continue
        ends: list[set[str]] = []
        for p in (pa, pb):
            hits: set[str] = set()
            for wuid, start, stop in edges:
                dx = stop[0] - start[0]
                dy = stop[1] - start[1]
                length = math.hypot(dx, dy)
                along = ((p[0] - start[0]) * dx + (p[1] - start[1]) * dy) / length
                normal = abs((p[0] - start[0]) * dy - (p[1] - start[1]) * dx) / length
                if abs(p[2] - start[2]) < 1e-6 and -1e-6 <= along <= length + 1e-6 and normal <= 1e-6:
                    hits.add(wuid)
            ends.append(hits)
        if any(left != right for left in ends[0] for right in ends[1]):
            coupling_uids.add(str(buid))
    return coupling_uids


def _audit_cracked_section_modifiers(snapshot: Mapping[str, Any]) -> dict[str, Any]:
    """Check ETABS section stiffness factors against TBDY 2018 Table 4.2 (0.70 col, 0.35 beam, 0.15 coupling)."""
    gc = snapshot.get("geometry_capture") or {}
    tables = gc.get("tables") if isinstance(gc, Mapping) else None
    if not isinstance(tables, Mapping):
        return {
            "status": "NO_GEOMETRY_CAPTURE_TABLES",
            "column_sections": [],
            "beam_sections": [],
            "coupling_beam_sections": [],
            "mixed_coupling_beam_sections": [],
            "wall_to_wall_beam_uids": [],
            "coupling_beam_role": None,
            "all_columns_match_0_70": False,
            "all_beams_match_0_35": False,
            "all_coupling_beams_match_0_15": True,
        }
    summary_rows = ((tables.get("SECTION_SUMMARY") or {}).get("rows") or ())
    rect_rows = ((tables.get("RECTANGULAR_SECTIONS") or {}).get("rows") or ())
    assign_rows = ((tables.get("SECTION_ASSIGNMENTS") or {}).get("rows") or ())
    beam_conn_rows = ((tables.get("BEAM_CONNECTIVITY") or {}).get("rows") or ())
    wall_conn_rows = ((tables.get("WALL_CONNECTIVITY") or {}).get("rows") or ())
    point_coord_rows = (
        ((tables.get("POINT_COORDINATES") or {}).get("rows") or ())
        or ((tables.get("JOINT_COORDINATES") or {}).get("rows") or ())
    )
    col_uids = {str(r.get("UniqueName")) for r in ((tables.get("COLUMN_CONNECTIVITY") or {}).get("rows") or ()) if r.get("UniqueName") is not None}
    beam_uids = {str(r.get("UniqueName")) for r in beam_conn_rows if r.get("UniqueName") is not None}

    pre = snapshot.get("preflight_inputs") if isinstance(snapshot.get("preflight_inputs"), Mapping) else {}
    role = normalize_coupling_beam_role(pre.get("coupling_beam_role"))
    explicit_cb_sections = {str(x) for x in (pre.get("coupling_beam_sections") or ()) if x}
    explicit_cb_uids = {str(x) for x in (pre.get("coupling_beam_uids") or ()) if x}
    wall_to_wall_uids = detect_coupling_beam_uids_from_geometry(beam_conn_rows, wall_conn_rows, point_coord_rows)
    hold_status: str | None = None
    if role == "INVALID":
        hold_status = "COUPLING_BEAM_ROLE_INVALID"
        explicit_cb_sections = set()
        cb_uids: set[str] = set()
    elif role == "NONE" and (explicit_cb_uids or explicit_cb_sections):
        hold_status = "COUPLING_BEAM_ROLE_CONFLICT"
        explicit_cb_sections = set()
        cb_uids = set()
    elif explicit_cb_uids or explicit_cb_sections:
        cb_uids = set(explicit_cb_uids)
    elif role == "PRESENT":
        hold_status = "COUPLING_BEAM_IDENTITIES_MISSING"
        cb_uids = set()
    elif role == "NONE":
        cb_uids = set()
    elif wall_to_wall_uids:
        hold_status = "COUPLING_BEAM_ROLE_UNDECLARED"
        cb_uids = set()
    else:
        cb_uids = set()

    col_sec_names: set[str] = set()
    beam_sec_names: set[str] = set()
    beam_sec_uids: dict[str, set[str]] = {}
    for row in assign_rows:
        uid = str(row.get("UniqueName") or "")
        sec = row.get("SectProp") or row.get("SectionProperty") or row.get("AutoSelect")
        if not sec or sec in ("None", "N.A."):
            continue
        sec_str = str(sec)
        if uid in col_uids:
            col_sec_names.add(sec_str)
        elif uid in beam_uids:
            beam_sec_names.add(sec_str)
            beam_sec_uids.setdefault(sec_str, set()).add(uid)

    assigned_sections: dict[str, set[str]] = {}
    for row in assign_rows:
        uid = str(row.get("UniqueName") or "")
        sec = row.get("SectProp") or row.get("SectionProperty")
        if uid and sec and str(sec) not in ("None", "N.A."):
            assigned_sections.setdefault(uid, set()).add(str(sec))
    assigned_cols = {uid for uid, sections in assigned_sections.items() if len(sections) == 1}
    assignment_coverage_proven = bool(col_uids or beam_uids) and (col_uids | beam_uids) <= assigned_cols
    fallback_columns = not col_sec_names
    fallback_beams = not beam_sec_names
    by_name: dict[str, Mapping[str, Any]] = {}
    for row in rect_rows:
        name = row.get("Name")
        if name:
            by_name[str(name)] = row
            dtype = str(row.get("DesignType") or "")
            if fallback_columns and dtype == "Column":
                col_sec_names.add(str(name))
            elif fallback_beams and dtype == "Beam":
                beam_sec_names.add(str(name))
    for row in summary_rows:
        name = row.get("Name")
        if name:
            # Prefer SECTION_SUMMARY when available since it carries explicit modifiers.
            by_name[str(name)] = row

    def _entry(sec_name: str, target_i: float) -> dict[str, Any]:
        row = by_name.get(sec_name) or {}
        i2 = _to_float_or_none(row.get("I2Mod"))
        i3 = _to_float_or_none(row.get("I3Mod"))
        amod = _to_float_or_none(row.get("AMod"))
        jmod = _to_float_or_none(row.get("JMod"))
        matches = (
            i2 is not None
            and i3 is not None
            and abs(i2 - target_i) <= 1e-4
            and abs(i3 - target_i) <= 1e-4
        )
        return {
            "section": sec_name,
            "target_i_mod": target_i,
            "i2_mod": i2,
            "i3_mod": i3,
            "a_mod": amod,
            "j_mod": jmod,
            "matches_tbdy_table_4_2": matches,
        }

    def _steel_entry(sec_name: str, role: str) -> dict[str, Any]:
        row = by_name.get(sec_name) or {}
        i2 = _to_float_or_none(row.get("I2Mod"))
        i3 = _to_float_or_none(row.get("I3Mod"))
        uncracked = (
            i2 is not None
            and i3 is not None
            and abs(i2 - 1.0) <= 1e-4
            and abs(i3 - 1.0) <= 1e-4
        )
        return {
            "section": sec_name,
            "role": role,
            "shape": str(row.get("Shape") or ""),
            "material": str(row.get("Material") or ""),
            "i2_mod": i2,
            "i3_mod": i3,
            "uncracked_1_0": uncracked,
        }

    rc_col_names = [n for n in sorted(col_sec_names) if not _is_steel_section(by_name.get(n) or {})]
    steel_col_names = [n for n in sorted(col_sec_names) if _is_steel_section(by_name.get(n) or {})]
    rc_beam_all = [n for n in sorted(beam_sec_names) if not _is_steel_section(by_name.get(n) or {})]
    steel_beam_names = [n for n in sorted(beam_sec_names) if _is_steel_section(by_name.get(n) or {})]

    rc_regular_beam_names: list[str] = []
    rc_coupling_beam_names: list[str] = []
    mixed_coupling_beam_sections: list[str] = []
    for name in rc_beam_all:
        if name in explicit_cb_sections:
            rc_coupling_beam_names.append(name)
            continue
        uids = beam_sec_uids.get(name)
        if uids and cb_uids:
            cb_hits = uids & cb_uids
            if cb_hits and cb_hits == uids:
                rc_coupling_beam_names.append(name)
                continue
            if cb_hits:
                mixed_coupling_beam_sections.append(name)
                rc_regular_beam_names.append(name)
                continue
        rc_regular_beam_names.append(name)

    col_entries = [_entry(name, 0.70) for name in rc_col_names]
    beam_entries = [_entry(name, 0.35) for name in rc_regular_beam_names]
    coupling_entries = [_entry(name, 0.15) for name in rc_coupling_beam_names]
    steel_entries = (
        [_steel_entry(name, "Column") for name in steel_col_names]
        + [_steel_entry(name, "Beam") for name in steel_beam_names]
    )
    all_cols_ok = assignment_coverage_proven and bool(col_entries) and all(e["matches_tbdy_table_4_2"] for e in col_entries)
    if beam_entries:
        all_beams_ok = assignment_coverage_proven and all(e["matches_tbdy_table_4_2"] for e in beam_entries)
    elif coupling_entries:
        all_beams_ok = assignment_coverage_proven
    else:
        all_beams_ok = False
    all_cb_ok = all(e["matches_tbdy_table_4_2"] for e in coupling_entries)
    has_mixed_cb = bool(mixed_coupling_beam_sections)
    all_steel_uncracked = all(e["uncracked_1_0"] for e in steel_entries)
    modifiers_ok = all_cols_ok and all_beams_ok and all_cb_ok and not has_mixed_cb and all_steel_uncracked
    if hold_status and modifiers_ok:
        status = hold_status
    elif modifiers_ok:
        status = "ETABS_TABLE_4_2_MODIFIERS_VERIFIED"
    else:
        status = "MODIFIERS_INCOMPLETE_OR_MISMATCHED"
    return {
        "schema": "tbdy.next.cracked-stiffness-table-4-2-audit.v1",
        "code_ref": "TBDY 2018 §4.5.8 / Tablo 4.2",
        "status": status,
        "assignment_coverage_proven": assignment_coverage_proven,
        "missing_assignment_ids": sorted((col_uids | beam_uids) - assigned_cols),
        "column_sections": col_entries,
        "beam_sections": beam_entries,
        "coupling_beam_sections": coupling_entries,
        "mixed_coupling_beam_sections": sorted(mixed_coupling_beam_sections),
        "wall_to_wall_beam_uids": sorted(wall_to_wall_uids),
        "coupling_beam_role": role,
        "non_rc_steel_sections": steel_entries,
        "all_columns_match_0_70": all_cols_ok,
        "all_beams_match_0_35": all_beams_ok,
        "all_coupling_beams_match_0_15": all_cb_ok,
        "all_steel_uncracked": all_steel_uncracked,
        "notes": "Wall-to-wall geometry is a candidate only. Table 4.2 coupling-beam 0.15 applies only to a declared coupled-wall coupling-beam role. Wall/slab area modifiers and TS500 creep ratio Rm require separate review.",
    }


def _reconcile_assigned_design_families(snapshot: Mapping[str, Any], setup: Mapping[str, Any]) -> dict[str, Any] | None:
    req = (snapshot.get("column_axial") or {}).get("request") or {}
    if req.get("combination_source") != "ASSIGNED_DESIGN":
        return None
    assignment = req.get("design_assignment")
    if not isinstance(assignment, Mapping):
        return None
    groups = assignment.get("groups")
    if not isinstance(groups, Mapping) or not groups:
        return None
    from .design_assignments import project_role_catalog

    scope = assignment.get("scope") or "upper"
    catalog = project_role_catalog(setup, scope=scope, profile=snapshot.get("combo_book_profile"))
    assigned_ids = sorted(k for k, v in groups.items() if isinstance(v, list) and v)
    remaining = sorted(set(catalog["active_families"]) - set(assigned_ids))
    return {
        "source": "ASSIGNED_DESIGN",
        "profile": assignment.get("profile") or catalog["profile"],
        "scope": scope,
        "assigned_groups": {k: list(v) for k, v in sorted(groups.items())},
        "bound_families": assigned_ids,
        "families_outside_force_request": remaining,
        "remaining_unassigned_families": sorted(set(remaining) - catalog["available_groups"].keys()),
        "project_role_catalog": catalog,
    }


def project_analysis_setup_reconciliation(
    analysis_setup: Mapping[str, Any] | None,
    snapshot: Mapping[str, Any] | None,
) -> dict[str, Any] | None:
    """Reconcile base R03 audit against ASSIGNED_DESIGN families and ETABS Table 4.2 stiffness factors."""
    if not isinstance(analysis_setup, Mapping) or not isinstance(snapshot, Mapping):
        return None
    assigned = _reconcile_assigned_design_families(snapshot, analysis_setup)
    stiffness = _audit_cracked_section_modifiers(snapshot)
    blockers = list(analysis_setup.get("blocker_codes") or ())
    if assigned and "APPROVED_LOAD_ROLES_AND_DESIGN_FAMILIES_MISSING" in blockers:
        idx = blockers.index("APPROVED_LOAD_ROLES_AND_DESIGN_FAMILIES_MISSING")
        replacement = (
            "LOAD_CASE_ROLES_AND_REMAINING_DESIGN_FAMILIES_UNAPPROVED"
            if assigned["remaining_unassigned_families"]
            else "LOAD_CASE_ROLES_UNAPPROVED"
        )
        blockers[idx] = replacement
    adopted = {}
    archive = None
    if snapshot.get("analysis_archive") is not None:
        try:
            from .analysis_archive import reconcile_archived_order
            from .design_scenario import validate_design_scenario

            if validate_design_scenario(snapshot) is None:
                raise ValueError("SOLVER_ARCHIVE_SCENARIO_UNVERIFIED")
            archive = reconcile_archived_order(snapshot, analysis_setup)
        except (KeyError, TypeError, ValueError) as exc:
            blockers.append("ARCHIVED_ANALYSIS_ORDER_UNBOUND:" + str(exc))
    if snapshot.get("analysis_basis") is not None:
        try:
            basis = _adopt_calculation_basis(snapshot, analysis_setup, assigned, archive)
            from .design_scenario import _digest
            blockers = [code for code in blockers if code not in _ADMISSION_CODES]
            blockers.append(ADOPTED_ANALYSIS_PENDING)
            adopted = {"calculation_basis_status": "ADOPTED_CALCULATION_BASIS_APPLIED_NOT_PROVEN",
                       "calculation_basis": basis, "calculation_basis_sha256": _digest(basis),
                       "calculation_force_groups": {k: sorted(v) for k, v in assigned["assigned_groups"].items() if v},
                       "project_roles_outside_calculation": sorted(
                           set(assigned["project_role_catalog"]["active_families"]) - basis["design_groups"].keys()),
                       "analysis_generation_independently_verified": False,
                       "engineering_approval": "NOT_GRANTED"}
        except (KeyError, TypeError, ValueError) as exc:
            blockers.append("ADOPTED_ANALYSIS_BASIS_INVALID:" + str(exc))
    preflight_block: dict[str, Any] = {}
    if isinstance(snapshot.get("preflight_inputs"), Mapping):
        try:
            from .design_assignments import ComboBookProfileError
            from .model_audit_gate import (
                GENERIC_PROFILE_ID,
                audit_tbdy_model_by_coefficients,
                audit_tbdy_model_preflight,
            )
            from ..model_profile import ModelProfileError

            preflight_snap = {**snapshot, "analysis_setup": analysis_setup}
            bd_cb_role = (snapshot.get("building_design") or {}).get("coupling_beam_role") if isinstance(snapshot.get("building_design"), Mapping) else None
            if bd_cb_role and not (preflight_snap.get("preflight_inputs") or {}).get("coupling_beam_role"):
                pre_copy = dict(preflight_snap.get("preflight_inputs") or {})
                pre_copy["coupling_beam_role"] = bd_cb_role
                preflight_snap["preflight_inputs"] = pre_copy
            if snapshot.get("model_profile") == GENERIC_PROFILE_ID:
                pp = snapshot.get("project_parameters") if isinstance(snapshot.get("project_parameters"), Mapping) else {}
                opts = snapshot.get("preflight_audit_options") if isinstance(snapshot.get("preflight_audit_options"), Mapping) else {}

                def _opt_f(val: Any) -> float | None:
                    if isinstance(val, bool) or not isinstance(val, (int, float)):
                        return None
                    fv = float(val)
                    return fv if math.isfinite(fv) else None

                preflight_block["preflight_model_audit"] = audit_tbdy_model_by_coefficients(
                    preflight_snap,
                    sds=_opt_f(pp.get("SDS")),
                    sd1=_opt_f(pp.get("SD1")),
                    declared_d=_opt_f(pp.get("Dx") if "Dx" in pp else pp.get("D")),
                    occupancy_class=opts.get("occupancy_class") if isinstance(opts.get("occupancy_class"), str) else None,
                    occupancy_min_n=_opt_f(opts.get("occupancy_min_n")),
                )
            else:
                preflight_block["preflight_model_audit"] = audit_tbdy_model_preflight(
                    preflight_snap, profile=snapshot.get("model_profile")
                )
        except (ModelProfileError, ComboBookProfileError, KeyError, TypeError, ValueError) as exc:
            blockers.append("PREFLIGHT_MODEL_PROFILE_INVALID:" + str(exc))
    return {
        "schema": "tbdy.next.r03-reconciliation.v1",
        "design_families_assigned": bool(assigned),
        "assigned_design_families": assigned,
        **({"archived_analysis_order": archive} if archive else {}),
        "cracked_section_stiffness_audit": stiffness,
        "reconciled_blocker_codes": blockers,
        **adopted,
        **preflight_block,
    }


def index_combination_rows(
    combo_rows: Sequence[Mapping[str, Any]],
) -> tuple[dict[str, str], dict[str, list[tuple[str, Any]]]]:
    """Index combination operators and signed factors."""
    from fractions import Fraction

    combo_op: dict[str, str] = {}
    combo_terms: dict[str, list[tuple[str, Fraction]]] = {}
    for row in combo_rows:
        if not isinstance(row, Mapping):
            continue
        name = row.get("Name")
        if not name:
            continue
        nm = str(name)
        op = row.get("Type")
        if op and str(op) != "None":
            combo_op[nm] = str(op)
        ref = row.get("LoadName")
        sf = row.get("SF")
        if ref and str(ref) != "None" and sf not in (None, "", "None"):
            try:
                fac = Fraction(str(sf))
            except (ValueError, ZeroDivisionError):
                continue
            combo_terms.setdefault(nm, []).append((str(ref), fac))
    return combo_op, combo_terms


def _envelope_is_single_leaf(name: str, combo_op: Mapping[str, str], combo_terms: Mapping[str, Sequence[tuple[str, Any]]]) -> bool:
    return combo_op.get(name) == "Envelope" and len(combo_terms.get(name) or ()) == 1


def flatten_combination_leaves(
    name: str,
    combo_op: Mapping[str, str],
    combo_terms: Mapping[str, Sequence[tuple[str, Any]]],
    seen: frozenset[str] | None = None,
) -> dict[str, Any]:
    """Flatten Linear Add and single-leaf Envelope wrappers onto leaf load names."""
    from fractions import Fraction

    seen = seen or frozenset()
    if name in seen:
        return {}
    op = combo_op.get(name)
    terms = list(combo_terms.get(name) or ())
    if op == "Linear Add" or _envelope_is_single_leaf(name, combo_op, combo_terms):
        out: dict[str, Fraction] = {}
        nxt = seen | {name}
        for ref, fac in terms:
            if ref in combo_terms and (
                combo_op.get(ref) == "Linear Add" or _envelope_is_single_leaf(ref, combo_op, combo_terms)
            ):
                sub = flatten_combination_leaves(ref, combo_op, combo_terms, nxt)
                for key, val in sub.items():
                    out[key] = out.get(key, Fraction(0)) + fac * val
            else:
                out[ref] = out.get(ref, Fraction(0)) + fac
        return out
    return {}


def audit_seismic_100_30_combinations(
    combo_rows: Sequence[Mapping[str, Any]],
    *,
    spectrum_x: str,
    spectrum_y: str,
    declared_overstrength_d: float | None = None,
    require_unit_or_d_major: bool = False,
    require_four_signs: bool = False,
    is_response_spectrum: bool = False,
    require_both_directions: bool = False,
    require_gravity_branches: bool = False,
    vertical_case: str | None = None,
    sds: float | None = None,
    dead_patterns: Sequence[str] = (),
    live_patterns: Sequence[str] = (),
) -> dict[str, Any]:
    """Verify exact 100/30 orthogonal ratios, major scales, 4-sign/RS coverage, and Ez."""
    from fractions import Fraction
    from ..earthquake_combinations import coefficient_subcondition
    from ..source_control_bundle import MET

    combo_op, combo_terms = index_combination_rows(combo_rows)

    allowed_majors = [1.0]
    if declared_overstrength_d is not None and math.isfinite(float(declared_overstrength_d)) and float(declared_overstrength_d) > 1.0:
        allowed_majors.append(float(declared_overstrength_d))

    required_signs = frozenset(("++", "+-", "-+", "--"))
    observed_signs: dict[str, set[str]] = {"X": set(), "Y": set()}

    evaluated = 0
    exact_ok = 0
    mismatched: list[dict[str, Any]] = []
    scale_mismatches: list[dict[str, Any]] = []
    ez_mismatches: list[dict[str, Any]] = []
    ez_checked = 0
    expected_ez = (2.0 / 3.0) * float(sds) if (sds is not None and math.isfinite(float(sds)) and float(sds) > 0.0) else None
    flattened_seismic_combos: list[dict[str, Any]] = []
    observed_majors: list[float] = []
    has_1_0g_q = False
    has_0_9g = False
    ez_used_in_seismic = False
    ez_signs_in_seismic: set[str] = set()
    dead_list = [str(d) for d in dead_patterns if d]
    live_list = [str(l) for l in live_patterns if l]

    for nm in sorted(combo_terms):
        if combo_op.get(nm) != "Linear Add":
            continue
        coeffs = flatten_combination_leaves(nm, combo_op, combo_terms)
        fx = coeffs.get(spectrum_x, Fraction(0))
        fy = coeffs.get(spectrum_y, Fraction(0))
        if vertical_case and expected_ez is not None:
            fz = coeffs.get(vertical_case, Fraction(0))
            if fz != 0:
                ez_checked += 1
                obs_ez = abs(float(fz))
                rel_err = abs(obs_ez - expected_ez) / expected_ez
                if rel_err > 0.01:
                    ez_mismatches.append({
                        "combination": nm,
                        "vertical_case": vertical_case,
                        "observed_abs_sf": obs_ez,
                        "expected_ez": expected_ez,
                        "relative_error": rel_err,
                    })
        if fx == 0 and fy == 0:
            continue
        evaluated += 1
        if vertical_case:
            fz_seis = coeffs.get(vertical_case, Fraction(0))
            if fz_seis != 0:
                ez_used_in_seismic = True
                ez_signs_in_seismic.add("+" if fz_seis > 0 else "-")
        if dead_list:
            dead_vals = [float(coeffs.get(d, Fraction(0))) for d in dead_list if abs(float(coeffs.get(d, Fraction(0)))) > 1e-4]
            if dead_vals:
                # TBDY 2018 §4.4.2.1-4.4.2.2: G+Q+0.2*SDS*G yields dead factor >= 1.0 (typically 1.0..1.45),
                # while 0.9G-0.2*SDS*G yields reduced positive dead factor <= 0.9 (typically 0.45..0.90).
                uniform_dead = (max(dead_vals) - min(dead_vals)) <= 1e-3
                d_val = dead_vals[0]
                is_1_0g = uniform_dead and (0.99 <= d_val <= 1.55)
                is_0_9g = uniform_dead and (0.20 <= d_val <= 0.91)
                if live_list:
                    has_live = any(float(coeffs.get(l, Fraction(0))) > 1e-4 for l in live_list)
                    no_live = all(abs(float(coeffs.get(l, Fraction(0)))) <= 1e-4 for l in live_list)
                    if is_1_0g and has_live:
                        has_1_0g_q = True
                    if is_0_9g and no_live:
                        has_0_9g = True
                else:
                    if is_1_0g:
                        has_1_0g_q = True
                    if is_0_9g:
                        has_0_9g = True
        sub = coefficient_subcondition(fx, fy)
        major_val = max(abs(float(fx)), abs(float(fy)))
        observed_majors.append(major_val)
        flattened_seismic_combos.append({
            "combination": nm,
            "opened_x": spectrum_x,
            "opened_y": spectrum_y,
            "coefficient_x": float(fx),
            "coefficient_y": float(fy),
            "opened_leaves": {k: float(v) for k, v in sorted(coeffs.items()) if k in {spectrum_x, spectrum_y} or (vertical_case and k == vertical_case)},
        })
        if not any(abs(major_val - m) <= 1e-6 for m in allowed_majors):
            scale_mismatches.append({
                "combination": nm,
                "major_coefficient": major_val,
                "allowed_majors": list(allowed_majors),
            })
        dom = sub["dominant_direction"]
        if dom in ("X", "Y"):
            observed_signs[dom].add(sub["sign_pattern"])
        if sub["status"] == MET:
            exact_ok += 1
        else:
            mismatched.append({
                "combination": nm,
                "coefficient_x": sub["coefficient_x"],
                "coefficient_y": sub["coefficient_y"],
                "minor_major_ratio": sub["minor_major_ratio"],
            })

    if vertical_case and expected_ez is not None and ez_checked == 0:
        ez_mismatches.append({
            "combination": None,
            "vertical_case": vertical_case,
            "reason": "VERTICAL_CASE_NOT_REFERENCED",
            "expected_ez": expected_ez,
        })

    missing_sign_patterns = {
        "X": sorted(required_signs - observed_signs["X"]),
        "Y": sorted(required_signs - observed_signs["Y"]),
    }

    if require_unit_or_d_major and observed_majors:
        gravity_factors = (1.0, 1.2, 1.4)
        non_unit = sorted({round(m, 6) for m in observed_majors if abs(m - 1.0) > 1e-6 and m > 1.0})
        base_ds: list[float] = []
        if declared_overstrength_d is not None and math.isfinite(float(declared_overstrength_d)) and float(declared_overstrength_d) > 1.0:
            base_ds.append(float(declared_overstrength_d))
        for major in non_unit:
            if any(abs(major - factor * base) <= 1e-4 for base in non_unit for factor in (1.2, 1.4) if base < major):
                continue
            if major not in base_ds:
                base_ds.append(major)
        allowed_majors = [1.0]
        for base in base_ds:
            for factor in gravity_factors:
                allowed_majors.append(factor * base)
        scale_mismatches = [
            {
                "combination": nm,
                "major_coefficient": major,
                "allowed_majors": allowed_majors,
            }
            for nm, major in (
                (row["combination"], max(abs(row["coefficient_x"]), abs(row["coefficient_y"])))
                for row in flattened_seismic_combos
            )
            if not any(abs(major - allowed) <= 1e-4 for allowed in allowed_majors)
        ]

    effective_four_signs = bool(require_four_signs and not is_response_spectrum)
    effective_both_dirs = bool(require_both_directions or is_response_spectrum)
    missing_principal_directions = [
        axis for axis in ("X", "Y") if not observed_signs[axis]
    ]
    missing_gravity_branches: list[str] = []
    if dead_list:
        if not has_1_0g_q:
            missing_gravity_branches.append("1.0G+Q")
        if not has_0_9g:
            missing_gravity_branches.append("0.9G")

    if evaluated == 0:
        status = "NO_ORTHOGONAL_SEISMIC_COMBOS"
    elif mismatched:
        status = "ORTHOGONAL_RATIO_MISMATCH"
    elif require_unit_or_d_major and scale_mismatches:
        status = "MAJOR_COEFFICIENT_INVALID"
    elif effective_both_dirs and missing_principal_directions:
        status = "MISSING_PRINCIPAL_DIRECTION"
    elif effective_four_signs and (missing_sign_patterns["X"] or missing_sign_patterns["Y"]):
        status = "INCOMPLETE_FOUR_SIGN_ENVELOPE"
    elif require_gravity_branches and dead_list and missing_gravity_branches:
        status = "MISSING_GRAVITY_SEISMIC_BRANCHES"
    elif require_gravity_branches and ez_used_in_seismic and len(ez_signs_in_seismic) < 2:
        status = "MISSING_SIGNED_VERTICAL_SEISMIC_BRANCH"
    elif ez_mismatches:
        status = "EZ_COEFFICIENT_MISMATCH"
    else:
        status = "EXACT_100_30_VERIFIED"

    return {
        "schema": "tbdy.next.r03-seismic-100-30-audit.v1",
        "code_ref": "TBDY 2018 §4.4.2.1 / Eq. 4.9",
        "spectrum_x": spectrum_x,
        "spectrum_y": spectrum_y,
        "leaf_case_type": "RESPONSE_SPECTRUM" if is_response_spectrum else "SIGNED_STATIC",
        "status": status,
        "evaluated_seismic_combos": evaluated,
        "exact_100_30_count": exact_ok,
        "non_100_30_combos": mismatched,
        "scale_mismatches": scale_mismatches,
        "observed_sign_patterns": {k: sorted(v) for k, v in observed_signs.items()},
        "missing_sign_patterns": missing_sign_patterns,
        "missing_principal_directions": missing_principal_directions,
        "gravity_branches_observed": {
            "has_1_0g_q": has_1_0g_q,
            "has_0_9g": has_0_9g,
            "ez_used_in_seismic": ez_used_in_seismic,
            "ez_signs_in_seismic": sorted(ez_signs_in_seismic),
        },
        "missing_gravity_branches": missing_gravity_branches,
        "ez_checked_combos": ez_checked,
        "ez_mismatches": ez_mismatches,
        "flattened_seismic_combos": flattened_seismic_combos,
        "all_match_100_30": status == "EXACT_100_30_VERIFIED",
    }
