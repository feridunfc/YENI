"""R08 product-owned ETABS source binding into the EXISTING engineering kernel.

The 94-node DAG already owns GLOBAL_SECOND_ORDER.  This module is an
identity/units/provenance adapter, not a second theta or beta implementation.
Source numerical owner: tbdy_next.engineering.story_pdelta.review_story_pdelta.
"""
from __future__ import annotations

from decimal import Decimal
from hashlib import sha256
import json
import math
from pathlib import PurePosixPath
from typing import Any, Mapping

from .basis_linkage import _rounding_bound
from .case_roles import REFERENCE_FAMILY_CASE_ROLES, resolve_case_roles
from .model_profile import GENERIC_RUNTIME_PROFILE_ID, load_model_profile, resolve_model_profile
from .physical_story_scope import verified_excluded_stories
from .story_delta import dec, tbl, DeltaSourceError
from .story_geometry import STORIES, read_source_table, read_story_levels
from .story_drift_binding import _verify_generic_capture
from .engineering.story_pdelta import StorySourceError, review_story_pdelta

CHECK_ID = "GLOBAL_SECOND_ORDER"
SCHEMA = "tbdy.next.r08.story-pdelta-source-numerical.v2"
CAPTURE_SCHEMA = "tbdy.next.r08.story-pdelta-capture.v1"


_SAFE_COPY_EXTS = frozenset((".edb", ".$et"))


def model_basename_matches(model_path: str, configured_basename: str) -> bool:
    """Match exact basename or an ETABS safe-copy ``.EDB``/``.$et`` pair on the same stem."""
    if not isinstance(model_path, str) or not isinstance(configured_basename, str):
        return False
    actual = model_path.replace("\\", "/").split("/")[-1].strip().casefold()
    expected = configured_basename.replace("\\", "/").split("/")[-1].strip().casefold()
    if not actual or not expected:
        return False
    if actual == expected:
        return True
    actual_p = PurePosixPath(actual)
    expected_p = PurePosixPath(expected)
    return (
        bool(actual_p.stem)
        and actual_p.stem == expected_p.stem
        and actual_p.suffix in _SAFE_COPY_EXTS
        and expected_p.suffix in _SAFE_COPY_EXTS
    )


def _weight_terms(roles: Mapping[str, str], profile: Mapping[str, Any] | None = None) -> dict[str, Decimal]:
    """G+nQ seismic-weight component factors keyed by the resolved profile patterns."""
    prof = profile if profile is not None else load_model_profile("YENI_TEMPLATE_V1")
    terms = {pat: Decimal("1") for pat in prof["weight_dead_patterns"]}
    terms[roles["live_load_pattern"]] = Decimal("0.3")
    return terms


# Template default kept for backward import; bindings resolve per-source below.
WEIGHT_TERMS = _weight_terms(REFERENCE_FAMILY_CASE_ROLES)
MISSING_GATES = [
    "FULL_PHYSICAL_STORY_SCOPE",
    "COLUMN_AND_WALL_AVERAGE_DRIFT",
    "WGHT_VS_SEISMIC_MASSSOURCE",
    "SPECTRAL_BETA_TE_AND_ANALYSIS_GENERATION",
    "GLOBAL_PDELTA_ORDER_AND_DOUBLE_COUNT",
    "R_D_CH_PROJECT_APPROVAL",
    "TS500_LOCAL_P_SMALL_DELTA_SEPARATE",
    "INDEPENDENT_ETEX_AND_ENGINEERING_ACCEPTANCE",
]


def _base(error: str | None) -> dict:
    return {
        "schema": SCHEMA, "check_id": CHECK_ID,
        "dag_node_id": CHECK_ID, "dag_node_type": "REGULATORY_CHECK",
        "dag_declared_dependencies": ["BASE_SHEAR", "STORY_DRIFT"],
        "dag_execution_authority": "DENIED",
        "code_ref": "TBDY 2018 §4.9.2 / 4.35–4.37",
        "status": "BLOCKED_SOURCE_UNAVAILABLE", "execution_status": "BLOCKED",
        "expected_story_direction_count": 0,
        "evaluated_story_direction_count": 0,
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
        "global_p_delta_design_applied": False,
        "design_demand_approved": False,
        "source_capture_error": error,
        "results": [], "direction_results": {},
        "missing_story_direction": [],
        "missing_authorities": list(MISSING_GATES),
        "reason_codes": [], "source_sha256": None,
        "formula_owner": "tbdy_next.engineering.story_pdelta.review_story_pdelta",
    }


def _capture_valid(capture: Mapping, model: str) -> None:
    if not isinstance(capture, Mapping):
        raise DeltaSourceError("R08_SOURCE_IDENTITY_UNITS_OR_LOCK_INVALID")
    _verify_generic_capture(capture)
    if (capture.get("schema") != "tbdy.next.etabs.generic-source-capture.v1"
            or capture.get("action") != "capture"
            or capture.get("status") != "CAPTURED"
            or capture.get("model") != model
            or capture.get("model_locked") is not True
            or capture.get("model_units_code") != 6
            or capture.get("model_units_unchanged") is not True
            or capture.get("selection_restored") is not True
            or capture.get("analysis_generation_proven") is not False):
        raise DeltaSourceError("R08_SOURCE_IDENTITY_UNITS_OR_LOCK_INVALID")


def _result_rows(source, name, fields, units):
    # Older exports omit StepType on storey tables. If offered, require it on each row.
    table = source.get("table_reads", {}).get(name)
    if isinstance(table, dict) and isinstance(table.get("fields"), list) and "StepType" in table["fields"]:
        fields = fields | {"StepType"}
    return tbl(source, name, fields, units)


def _check_step(row, case_type):
    if case_type == "LinRespSpec":
        if "StepType" in row and row["StepType"] != "Max":
            raise DeltaSourceError("R08_SPECTRAL_STEP_NOT_MAX:" + row["OutputCase"])
    elif row.get("StepType") not in (None, "", "None", "Single Value"):
        raise DeltaSourceError("R08_WEIGHT_STEP_NOT_SINGLE:" + row["OutputCase"])


def _index_story(rows: list[dict], case: str, case_type: str) -> dict[str, dict]:
    result: dict[str, dict] = {}
    for row in rows:
        if row["OutputCase"] != case or row["Location"] != "Bottom":
            continue
        if row["CaseType"] != case_type:
            raise DeltaSourceError("R08_STORY_CASE_TYPE_INVALID:" + case)
        _check_step(row, case_type)
        key = row["Story"]
        if not key or key in result:
            raise DeltaSourceError("R08_STORY_SHEAR_DUPLICATED:" + case + ":" + key)
        result[key] = row
    return result


def _index_drift(rows: list[dict], case: str, axis: str) -> dict[str, Decimal]:
    result: dict[str, Decimal] = {}
    for row in rows:
        if row["OutputCase"] != case or row["Direction"] != axis:
            continue
        if row["CaseType"] != "LinRespSpec":
            raise DeltaSourceError("R08_DRIFT_NOT_LIN_RESP_SPEC")
        _check_step(row, "LinRespSpec")
        key = row["Story"]
        if not key or key in result:
            raise DeltaSourceError("R08_DRIFT_DUPLICATED:" + case + ":" + key)
        delta = dec(row["Avg Drift"], "AVG_DRIFT")
        if delta < 0:
            raise DeltaSourceError("R08_NEGATIVE_AVERAGE_DRIFT")
        result[key] = delta
    return result


def _combo_terms(source: Mapping, roles: Mapping[str, str],
                 profile: Mapping[str, Any] | None = None) -> dict[str, Decimal]:
    prof = profile if profile is not None else load_model_profile("YENI_TEMPLATE_V1")
    weight_combo = prof["weight_combination"]
    rows = tbl(source, "Load Combination Definitions",
               {"Name", "Type", "LoadName", "SF"})
    items = [r for r in rows if r["Name"] == weight_combo]
    if not items or items[0]["Type"] != "Linear Add":
        raise DeltaSourceError("R08_WEIGHT_COMBINATION_NOT_LINEAR_ADD")
    terms: dict[str, Decimal] = {}
    for r in items:
        if r["LoadName"] in terms or not r["LoadName"]:
            raise DeltaSourceError("R08_WGHT_DUPLICATE_TERM")
        terms[r["LoadName"]] = dec(r["SF"], "WGHT_FACTOR")
    if prof.get("mode") != "MODE_B_GENERAL":
        expected = _weight_terms(roles, prof)
        if "LC_S" in terms:
            expected["LC_S"] = Decimal("0.3")
        if terms != expected:
            raise DeltaSourceError("R08_WGHT_G_PLUS_NQ_COMPONENTS_NOT_AS_DECLARED")
        return terms
    # Mode B general profiles: recursively flatten nested Linear Add combinations
    # (e.g., G+NQ = 1.0*G + 0.3*Q) and validate dead patterns (=1), optional extra
    # weight dead patterns (=1), TBDY Table 4.3 live factor n in {0.3, 0.6, 0.8},
    # matching two-stage ALT live pattern, and optional snow pattern (direct or n*0.2).
    # Reject cycles, non-Linear-Add children, unknown patterns, or disallowed factors.
    combo_op: dict[str, str] = {}
    combo_refs: dict[str, list[tuple[str, Any]]] = {}
    for r in rows:
        nm = r.get("Name")
        if not nm:
            continue
        op = r.get("Type")
        if nm not in combo_op:
            combo_op[nm] = op or ""
        elif op not in (None, "", "None") and op != combo_op[nm]:
            combo_op[nm] = op
        ref = r.get("LoadName")
        if not ref or ref == "None":
            continue
        combo_refs.setdefault(nm, []).append((ref, r.get("SF")))

    def _expand_linear_add(name: str, visiting: frozenset[str]) -> dict[str, Decimal]:
        if name in visiting:
            raise DeltaSourceError("R08_WGHT_G_PLUS_NQ_COMPONENTS_NOT_AS_DECLARED")
        if combo_op.get(name) != "Linear Add":
            raise DeltaSourceError("R08_WEIGHT_COMBINATION_NOT_LINEAR_ADD")
        entries = combo_refs.get(name, ())
        if not entries:
            raise DeltaSourceError("R08_WGHT_G_PLUS_NQ_COMPONENTS_NOT_AS_DECLARED")
        seen_local: set[str] = set()
        next_visiting = visiting | {name}
        expanded_local: dict[str, Decimal] = {}
        for ref, raw_sf in entries:
            if ref in seen_local:
                raise DeltaSourceError("R08_WGHT_DUPLICATE_TERM")
            seen_local.add(ref)
            fac = dec(raw_sf, "WGHT_FACTOR")
            if ref in combo_refs:
                sub = _expand_linear_add(ref, next_visiting)
                for leaf, sub_fac in sub.items():
                    expanded_local[leaf] = expanded_local.get(leaf, Decimal(0)) + fac * sub_fac
            else:
                expanded_local[ref] = expanded_local.get(ref, Decimal(0)) + fac
        return expanded_local

    expanded = _expand_linear_add(weight_combo, frozenset())
    required_dead = set(prof["dead_load_patterns"])
    optional_dead = set(prof.get("weight_dead_patterns") or ()) - required_dead
    live_pat = roles["live_load_pattern"]
    optional_live = {f"{live_pat}ALT"} if prof.get("two_stage_basement_spectrum") else set()
    snow_pats = {"Snow", "LC_S"}
    allowed_n = {Decimal("0.3"), Decimal("0.6"), Decimal("0.8")}
    allowed_snow = {Decimal("0.06"), Decimal("0.12"), Decimal("0.16"), Decimal("0.2"), Decimal("0.3"), Decimal("0.6")}
    if not required_dead.issubset(expanded) or live_pat not in expanded:
        raise DeltaSourceError("R08_WGHT_G_PLUS_NQ_COMPONENTS_NOT_AS_DECLARED")
    live_n = expanded[live_pat]
    for pat, fac in expanded.items():
        if pat in required_dead or pat in optional_dead:
            if fac != Decimal("1"):
                raise DeltaSourceError("R08_WGHT_G_PLUS_NQ_COMPONENTS_NOT_AS_DECLARED")
        elif pat == live_pat:
            if fac not in allowed_n:
                raise DeltaSourceError("R08_WGHT_G_PLUS_NQ_COMPONENTS_NOT_AS_DECLARED")
        elif pat in optional_live:
            if fac != live_n:
                raise DeltaSourceError("R08_WGHT_G_PLUS_NQ_COMPONENTS_NOT_AS_DECLARED")
        elif pat in snow_pats:
            if fac not in allowed_snow:
                raise DeltaSourceError("R08_WGHT_G_PLUS_NQ_COMPONENTS_NOT_AS_DECLARED")
        else:
            raise DeltaSourceError("R08_WGHT_G_PLUS_NQ_COMPONENTS_NOT_AS_DECLARED")
    return expanded


def _weight_component_reactions(terms, story_rows, base_rows, stories, combination):
    """Compare signed static case results with WGHT inside one verified native table capture."""
    factors = {**terms, combination: Decimal(1)}
    def readings(rows, field):
        values = {}
        for name in factors:
            selected = [r for r in rows if r["OutputCase"] == name]
            kind = "Combination" if name == combination else "LinStatic"
            if (len(selected) == 1 and selected[0]["CaseType"] == kind
                    and selected[0].get("StepType") in (None, "", "None", "Single Value")
                    and selected[0].get("StepNumber") in (None, "", "None", "0", "0.0")):
                try:
                    values[name] = dec(selected[0][field], field)
                except DeltaSourceError:
                    continue
        return values

    def compare(label, values, previous=None):
        deltas, bound = {}, Decimal(0)
        for name, value in values.items():
            if previous is not None and name not in previous:
                continue
            delta = value if previous is None else value - previous[name]
            deltas[name] = delta
            bound += abs(factors[name]) * (_rounding_bound(str(value)) +
                     (_rounding_bound(str(previous[name])) if previous is not None else 0))
        total = sum(terms[n] * deltas[n] for n in terms) if terms.keys() <= deltas.keys() else None
        native = deltas.get(combination)
        difference = total - native if total is not None and native is not None else None
        return {"location": label, "components_kn": {k: str(v) for k, v in deltas.items() if k in terms},
                "sum_kn": str(total) if total is not None else None, "wght_kn": str(native) if native is not None else None,
                "difference_kn": str(difference) if difference is not None else None,
                "rounding_bound_kn": str(bound) if difference is not None else None,
                "status": ("INCOMPLETE" if difference is None else "AGREES" if abs(difference) <= bound else "DIFFERS")}

    base = compare("Base Reactions FZ", readings(base_rows, "FZ"))
    checked, previous = [], None
    for story in stories:
        current = readings([r for r in story_rows if r["Story"] == story and r["Location"] == "Bottom"], "P")
        checked.append(compare(story, current, previous))
        previous = current
    return {"factors": {k: str(v) for k, v in terms.items()}, "base": base, "storeys": checked}


def _declared_story_names(source: Mapping) -> list[str]:
    """Read the declared single-tower roster independently of elevations and results."""
    rows = read_source_table(source, STORIES, ("Tower", "Story"), {})
    towers = {row["Tower"] for row in rows}
    if len(towers) != 1:
        raise DeltaSourceError("MULTITOWER_STORY_CONTEXT_NEEDS_EXPLICIT_BINDING")
    names = [row["Story"] for row in rows]
    if (any(not name or name != name.strip() or name == "None" for name in (*towers, *names))
            or len(set(names)) != len(names)):
        raise DeltaSourceError("R08_DECLARED_STORY_IDENTITY_INVALID")
    return names


def _bind_story_second_order_from_mass_source(
    snapshot: Mapping, *, project_profile: Mapping | None,
) -> dict | None:
    """Bind R08 theta_II from verified Mass Source + Story Forces + Drifts when WGHT combo is absent."""
    try:
        basis = snapshot.get("vs04_basis_probe")
        delta = snapshot.get("vs05_delta_source")
        wall_modes = ((snapshot.get("pier_section_forces") or {}).get("read") or {}).get("wall_modes")
        if not all(isinstance(x, Mapping) for x in (basis, delta, wall_modes, project_profile)):
            return None
        roles = resolve_case_roles(snapshot.get("case_roles"))
        case_x, case_y = roles["spectrum_case_x"], roles["spectrum_case_y"]
        live = roles["live_load_pattern"]

        levels, story_evidence = read_story_levels(basis)
        ordered = list(reversed(levels))
        if not ordered:
            return None

        mass_table = (basis.get("table_reads") or {}).get("Mass Summary by Story") or {}
        units = ((mass_table.get("field_metadata") or {}).get("units_by_field") or {})
        if units.get("UX") not in {"ton", "kN-s2/m"} or units.get("UY") not in {"ton", "kN-s2/m"}:
            raise StorySourceError("R08_MASS_SUMMARY_UNITS_UNSUPPORTED")

        mass_rows = tbl(basis, "Mass Summary by Story", {"Story", "UX", "UY"})
        mass_by_story: dict[str, Decimal] = {}
        for row in mass_rows:
            if row["Story"] == "Base":
                continue
            ux = dec(row["UX"], "MASS_UX")
            uy = dec(row["UY"], "MASS_UY")
            if ux <= 0 or uy <= 0:
                raise StorySourceError("R08_STORY_MASS_NONPOSITIVE")
            if abs(ux - uy) > max(Decimal("0.01"), ux * Decimal("0.001")):
                raise StorySourceError("R08_STORY_MASS_UX_UY_MISMATCH")
            mass_by_story[row["Story"]] = ux * Decimal("9.80665")

        msd_rows = tbl(
            basis,
            "Mass Source Definition",
            {"Name", "IsDefault", "SourceSelf", "SourceLoads", "LoadPattern", "Multiplier"},
        )
        defaults = [r for r in msd_rows if r["IsDefault"] == "Yes"]
        if len(defaults) != 1:
            raise StorySourceError("R08_MASS_SOURCE_DEFAULT_NOT_UNIQUE")
        ms_row = defaults[0]
        if ms_row["SourceSelf"] != "Yes" or ms_row["SourceLoads"] != "Yes":
            raise StorySourceError("R08_MASS_SOURCE_SELF_AND_LOADS_REQUIRED")
        ms_name = ms_row["Name"]
        terms: dict[str, Decimal] = {}
        for r in msd_rows:
            if r["Name"] == ms_name:
                lp = r.get("LoadPattern") or ""
                if lp not in ("", "None"):
                    value = dec(r["Multiplier"], "MASS_MULT")
                    if value <= 0:
                        raise StorySourceError("R08_MASS_MULTIPLIER_NONPOSITIVE")
                    terms[lp] = value
        if live in terms and terms[live] != Decimal("0.3"):
            raise StorySourceError("R08_MASS_SOURCE_LIVE_FACTOR_UNSUPPORTED")

        raw_rs = _result_rows(
            {"table_reads": wall_modes.get("tables") or {}},
            "Story Forces",
            {"Story", "OutputCase", "CaseType", "Location", "VX", "VY"},
            {"VX": "kN", "VY": "kN"},
        )
        forces = {axis: _index_story(raw_rs, name, "LinRespSpec") for axis, name in (("X", case_x), ("Y", case_y))}
        raw_drift = _result_rows(
            delta,
            "Story Max Over Avg Drifts",
            {"Story", "OutputCase", "CaseType", "Direction", "Avg Drift"},
            {"Avg Drift": "m"},
        )
        drifts = {axis: _index_drift(raw_drift, name, axis) for axis, name in (("X", case_x), ("Y", case_y))}

        fields = project_profile.get("fields") or {}
        parameters = {}
        for axis in ("X", "Y"):
            for factor in ("R", "D"):
                key = factor + axis.lower()
                entry = fields.get(key)
                if not isinstance(entry, Mapping) or entry.get("value") is None:
                    raise StorySourceError("R08_PROJECT_PARAMETER_REQUIRED:" + key)
                parameters[factor + "_" + axis] = float(dec(str(entry["value"]), key))
        ch = Decimal("0.5")
        if any(v <= 0 for v in parameters.values()):
            raise StorySourceError("R08_R_D_CH_NONPOSITIVE")

        rows = []
        for level in ordered:
            story = level.story
            if (story not in mass_by_story or story not in forces["X"] or story not in forces["Y"]
                    or story not in drifts["X"] or story not in drifts["Y"]):
                raise StorySourceError("R08_MASS_SOURCE_STORY_INCOMPLETE:" + story)
            wi = mass_by_story[story]
            h = level.height_m
            vx = abs(dec(forces["X"][story]["VX"], "RSX_VX"))
            vy = abs(dec(forces["Y"][story]["VY"], "RSY_VY"))
            if wi <= 0 or h <= 0 or vx <= 0 or vy <= 0:
                raise StorySourceError("R08_HEIGHT_OR_SHEAR_NONPOSITIVE")
            rows.append({
                "story": story, "level_m": float(level.elevation_m),
                "height_m": float(h), "individual_w_kN": float(wi),
                "shear_kN": {"X": float(vx), "Y": float(vy)},
                "average_reduced_drift_m": {"X": float(drifts["X"][story]), "Y": float(drifts["Y"][story])},
            })

        combo_tag = f"MASS_SOURCE:{ms_name}"
        owner_input = {
            "schema": "tbdy.next.r08.story-source.v1",
            "weight_basis": "G_PLUS_NQ", "weight_kind": "INDIVIDUAL_STORY_WEIGHT",
            "weight_units": "kN", "shear_units": "kN",
            "drift_units": "m", "height_units": "m",
            "combination_name": combo_tag, "weight_operator": "Mass Source",
            "weight_terms": {k: float(v) for k, v in terms.items()},
            "n_live": float(terms.get(live, Decimal("0.3"))),
            "directions": {
                axis: {"shear_case": case, "drift_case": case, "case_type": "LinRespSpec", "step_type": "Max"}
                for axis, case in (("X", case_x), ("Y", case_y))
            },
            "design_parameters": {**parameters, "Ch": float(ch)},
            "stories": rows,
        }
        if snapshot.get("case_roles") is not None:
            owner_input["case_roles"] = dict(roles)
        owner = review_story_pdelta(owner_input)
        mapped = []
        for original, evaluated in zip(rows, owner["rows"]):
            if (original["story"] != evaluated["story"] or not math.isclose(
                    evaluated["cumulative_weight_kN"],
                    sum(x["individual_w_kN"] for x in rows[:rows.index(original) + 1]),
                    rel_tol=1e-10, abs_tol=0.001)):
                raise DeltaSourceError("R08_OWNER_WEIGHT_RECONCILIATION_FAILED")
            for axis in ("X", "Y"):
                ax = evaluated["axes"][axis]
                mapped.append({
                    "check_instance_id": "GLOBAL_SECOND_ORDER:" + original["story"] + ":" + axis,
                    "story": original["story"], "direction": axis,
                    "case": case_x if axis == "X" else case_y,
                    "weight_combo": combo_tag,
                    "story_height_m": str(original["height_m"]),
                    "individual_seismic_weight_kn_candidate": str(original["individual_w_kN"]),
                    "cumulative_seismic_weight_kn_candidate": str(evaluated["cumulative_weight_kN"]),
                    "reduced_story_shear_kn_candidate": str(ax["shear_kN"]),
                    "etabs_avg_drift_m_candidate": str(ax["average_reduced_drift_m"]),
                    "theta_ii_candidate": str(ax["theta_II_reference"]),
                    "source_numeric_status": "SOURCE_NUMERICAL_CALCULATED",
                    "formal_compliance": "NOT_PROVEN",
                })
        directions = {axis: {
            "theta_max_candidate": str(owner["theta_max"][axis]),
            "theta_limit_reference": str(owner["limit_reference"][axis]),
            "beta_ii_candidate": str(max(
                a["axes"][axis]["beta_II_candidate"] for a in owner["rows"]
                if a["axes"][axis]["beta_II_candidate"] is not None
            )),
            "within_reference_limit_candidate": owner["theta_max"][axis] <= owner["limit_reference"][axis],
            "applied_to_design_forces": False,
        } for axis in ("X", "Y")}
        input_sha = sha256(json.dumps(owner_input, ensure_ascii=False, sort_keys=True,
                                      separators=(",", ":"), allow_nan=False).encode()).hexdigest()
        model_name = (snapshot.get("capture_metadata") or {}).get("model_filename")
        out = _base(None)
        out.update({
            "status": "NUMERIC_PRECHECK_UNAPPROVED",
            "execution_status": "SOURCE_NUMERICAL_ONLY",
            "expected_story_direction_count": 2 * len(ordered),
            "evaluated_story_direction_count": len(mapped),
            "source_sha256": input_sha,
            "model": model_name,
            "configuration": {
                "x_case": case_x,
                "y_case": case_y,
                "weight_combo": combo_tag,
                "R": str(parameters["R_X"]),
                "D": str(parameters["D_X"]),
                "Ch": str(ch),
                "live_model_basename": str(model_name or "").replace("\\", "/").split("/")[-1],
            },
            "project_design_parameters": parameters,
            "weight_source_basis": "ETABS_MASS_SUMMARY_BY_STORY",
            "weight_components": {k: str(v) for k, v in terms.items()},
            "physical_story_source_scope": story_evidence,
            "results": mapped,
            "direction_results": directions,
            "owner_result_sha256": owner["result_sha256"],
            "reason_codes": ["R08_NORMATIVE_PDELTA_AND_COLUMN_WALL_AVG_NOT_APPROVED"],
        })
        if snapshot.get("case_roles") is not None:
            out["case_roles"] = dict(roles)
            out["case_roles_provenance"] = "EXPLICIT_SOURCE_DECLARATION"
        return out
    except (StorySourceError, DeltaSourceError, KeyError, ValueError, TypeError, ArithmeticError):
        return None


def bind_story_second_order(capture: Mapping | None, *,
                            capture_error: str | None = None, project_profile: Mapping | None = None,
                            snapshot: Mapping | None = None) -> dict:
    """Bind native ETABS tables to the existing GLOBAL_SECOND_ORDER owner."""
    if not isinstance(capture, Mapping) and isinstance(snapshot, Mapping):
        mass_bound = _bind_story_second_order_from_mass_source(snapshot, project_profile=project_profile)
        if mass_bound is not None:
            return mass_bound
    out = _base(capture_error)
    if capture_error:
        return out | {"reason_codes": ["LIVE_ETABS_R08_CAPTURE_FAILED"]}
    if not isinstance(capture, Mapping):
        return out | {"reason_codes": ["R08_CAPTURE_ABSENT"]}
    story_names = []
    try:
        declared_profile = capture.get("model_profile")
        if declared_profile is None and isinstance(snapshot, Mapping):
            declared_profile = snapshot.get("model_profile")
        if declared_profile == GENERIC_RUNTIME_PROFILE_ID:
            runtime_prof = capture.get("generic_runtime_profile")
            if runtime_prof is None and isinstance(snapshot, Mapping):
                runtime_prof = snapshot.get("generic_runtime_profile")
            if not isinstance(runtime_prof, Mapping):
                raise DeltaSourceError("GENERIC_RUNTIME_PROFILE_REQUIRED_FOR_R08")
            prof = resolve_model_profile(runtime_prof)
        else:
            prof = resolve_model_profile(declared_profile)
        weight_combo = prof["weight_combination"]
        roles = resolve_case_roles(
            capture.get("case_roles") if capture.get("case_roles") is not None
            else (prof["case_roles"] if declared_profile is not None else None)
        )
        case_x, case_y = roles["spectrum_case_x"], roles["spectrum_case_y"]
        if (capture.get("schema") != CAPTURE_SCHEMA
                or capture.get("status") != "CAPTURED"
                or capture.get("same_sapmodel_session") is not True
                or capture.get("combination_selection_restored") is not True
                or capture.get("analysis_generation_proven") is not False
                or capture.get("configuration_approved") is not False):
            raise DeltaSourceError("R08_CAPTURE_BUNDLE_NOT_QUALIFIED")
        model = capture["model"]
        rs = capture["spectrum_source"]
        _capture_valid(rs, model)
        story_names = _declared_story_names(rs)
        out["expected_story_direction_count"] = 2 * len(story_names)
        wsrc = capture["weight_source"]
        _capture_valid(wsrc, model)
        cfg = capture["configuration"]
        if (not isinstance(cfg, Mapping) or set(cfg) !=
                {"x_case", "y_case", "weight_combo", "R", "D", "Ch", "live_model_basename"}
                or cfg["x_case"] != case_x or cfg["y_case"] != case_y
                or cfg["weight_combo"] != weight_combo
                or not model_basename_matches(model, cfg["live_model_basename"])):
            raise DeltaSourceError("R08_EXACT_PROJECT_CASE_BINDING_REQUIRED")
        for assignment in (project_profile or {}).get("assignments", ()):
            for axis in ("X", "Y"):
                if assignment["case"] == cfg[axis.lower() + "_case"] and assignment["axis"] != axis:
                    raise DeltaSourceError("R08_PROJECT_CASE_DIRECTION_CONFLICT:" + axis)
        ch = dec(cfg["Ch"], "Ch")
        parameters = {}
        for axis in ("X", "Y"):
            for factor in ("R", "D"):
                key = factor + axis.lower()
                entry = (project_profile or {}).get("fields", {}).get(key)
                # A standalone replay of an older R08 receipt carries its recorded scalar settings.
                value = (
                    cfg[factor]
                    if (entry is None or (entry.get("value") is None and prof.get("mode") == "MODE_B_GENERAL"))
                    else entry["value"]
                )
                if value is None:
                    raise DeltaSourceError("R08_PROJECT_PARAMETER_REQUIRED:" + key)
                parameters[factor + "_" + axis] = float(dec(str(value), key))
        if ch <= 0 or any(value <= 0 for value in parameters.values()):
            raise DeltaSourceError("R08_R_D_CH_NONPOSITIVE")
        terms = _combo_terms(rs, roles, prof)
        levels, story_evidence = read_story_levels(rs)
        ordered = list(reversed(levels))  # highest to lowest, as code Eq 4.35 requires
        if not ordered:
            raise DeltaSourceError("R08_STORY_DEFINITIONS_MISSING")
        raw_rs = _result_rows(rs, "Story Forces",
                     {"Story", "OutputCase", "CaseType", "Location", "VX", "VY"},
                     {"VX": "kN", "VY": "kN"})
        raw_w = _result_rows(wsrc, "Story Forces",
                    {"Story", "OutputCase", "CaseType", "Location", "P"},
                    {"P": "kN"})
        raw_drift = _result_rows(rs, "Story Max Over Avg Drifts",
                        {"Story", "OutputCase", "CaseType", "Direction", "Avg Drift"},
                        {"Avg Drift": "m"})
        forces = {axis: _index_story(raw_rs, name, "LinRespSpec")
                  for axis, name in (("X", case_x), ("Y", case_y))}
        weights = _index_story(raw_w, weight_combo, "Combination")
        drifts = {axis: _index_drift(raw_drift, name, axis)
                  for axis, name in (("X", case_x), ("Y", case_y))}
        if not weights or any(not x for x in (*forces.values(), *drifts.values())):
            raise DeltaSourceError("R08_SOURCE_ROWS_MISSING")
        declared = {s.story for s in ordered}
        for index in (weights, *forces.values(), *drifts.values()):
            if not set(index).issubset(declared):
                raise DeltaSourceError("R08_UNKNOWN_STORY_OUTPUT")
        # Confirm the case maximum independently, including for older step-less storey exports.
        base_rs = tbl(rs, "Base Reactions",
                      {"OutputCase", "CaseType", "StepType"})
        for axis in ("X", "Y"):
            found = [a for a in base_rs if a["OutputCase"] == (case_x if axis == "X" else case_y)]
            if (len(found) != 1 or found[0]["CaseType"] != "LinRespSpec"
                    or found[0]["StepType"] != "Max"):
                raise DeltaSourceError("R08_SPECTRAL_BASE_MAX_STEP_UNPROVEN:" + axis)
        base_w = _result_rows(wsrc, "Base Reactions",
                     {"OutputCase", "CaseType", "FZ"}, {"FZ": "kN"})
        base_found = [a for a in base_w if a["OutputCase"] == weight_combo]
        if len(base_found) != 1 or base_found[0]["CaseType"] != "Combination":
            raise DeltaSourceError("R08_WGHT_BASE_REACTION_MISSING")
        _check_step(base_found[0], "Combination")
        base_fz = abs(dec(base_found[0]["FZ"], "BASE_FZ"))
        weight_last = max(abs(dec(a["P"], "W_P")) for a in weights.values())
        tol = max(Decimal("0.05"), base_fz * Decimal("0.00001"))
        is_mode_b = prof.get("mode") == "MODE_B_GENERAL"
        base_mass_weight_kn: str | None = None
        if base_fz <= 0:
            raise DeltaSourceError("R08_WGHT_BASE_STORY_BALANCE_MISMATCH")
        if not is_mode_b:
            if abs(base_fz - weight_last) > tol:
                raise DeltaSourceError("R08_WGHT_BASE_STORY_BALANCE_MISMATCH")
            weight_balance_mode = "EXACT_FIXED_BASE"
            substructure_gravity_kn = Decimal(0)
        elif base_fz < weight_last - tol:
            raise DeltaSourceError("R08_WGHT_BASE_STORY_BALANCE_MISMATCH")
        elif abs(base_fz - weight_last) <= tol:
            weight_balance_mode = "EXACT_FIXED_BASE"
            substructure_gravity_kn = Decimal(0)
        else:
            weight_balance_mode = "MAT_OR_SPRING_SUBSTRUCTURE_EXCESS_OBSERVED"
            substructure_gravity_kn = base_fz - weight_last
            try:
                mass_tbl = (rs.get("table_reads") or {}).get("Mass Summary by Story") or {}
                mass_units = ((mass_tbl.get("field_metadata") or {}).get("units_by_field") or {})
                if mass_tbl.get("status") == "CAPTURED" and mass_units.get("UX") in {"ton", "kN-s2/m"}:
                    for mrow in mass_tbl.get("rows") or ():
                        if str(mrow.get("Story") or "").strip().casefold() == "base":
                            m_ux = dec(mrow.get("UX"), "BASE_MASS_UX")
                            if m_ux > 0:
                                base_mass_weight_kn = str((m_ux * Decimal("9.80665")).quantize(Decimal("0.01")))
                            break
            except (DeltaSourceError, KeyError, TypeError, ValueError, ArithmeticError):
                base_mass_weight_kn = None
        rows = []
        missing = []
        prev_cumulative = Decimal(0)
        saw_first = False
        saw_trailing_substructure = False
        for level in ordered:
            story = level.story
            if story not in weights:
                missing.extend({"story": story, "direction": axis, "reason": "STORY_WEIGHT_ROW_MISSING"}
                               for axis in ("X", "Y"))
                if saw_first:
                    if not is_mode_b:
                        # An interior missing story would silently roll its load into a lower one.
                        raise DeltaSourceError("R08_INTERIOR_STORY_WEIGHT_GAP")
                    saw_trailing_substructure = True
                continue
            if any(story not in forces[axis] or story not in drifts[axis]
                   for axis in ("X", "Y")):
                if not is_mode_b:
                    raise DeltaSourceError("R08_SPECTRAL_STORY_MISSING_NO_INFERRED_ZERO:" + story)
                missing.extend({"story": story, "direction": axis, "reason": "R08_SPECTRAL_STORY_MISSING_NO_INFERRED_ZERO"}
                               for axis in ("X", "Y"))
                if saw_first:
                    saw_trailing_substructure = True
                continue
            total = abs(dec(weights[story]["P"], "CUMULATIVE_STORY_W"))
            wi = total - prev_cumulative
            if wi <= 0:
                if not is_mode_b:
                    raise DeltaSourceError("R08_CUMULATIVE_WEIGHT_NOT_STRICTLY_INCREASING")
                missing.extend({"story": story, "direction": axis, "reason": "R08_SUBSTRUCTURE_NONCUMULATIVE_STORY_WEIGHT"}
                               for axis in ("X", "Y"))
                if saw_first:
                    saw_trailing_substructure = True
                continue
            if saw_trailing_substructure:
                raise DeltaSourceError("R08_INTERIOR_STORY_WEIGHT_GAP")
            saw_first = True
            prev_cumulative = total
            h = level.height_m
            vx = abs(dec(forces["X"][story]["VX"], "RSX_VX"))
            vy = abs(dec(forces["Y"][story]["VY"], "RSY_VY"))
            if h <= 0 or vx <= 0 or vy <= 0:
                raise DeltaSourceError("R08_HEIGHT_OR_SHEAR_NONPOSITIVE")
            rows.append({
                "story": story, "level_m": float(level.elevation_m),
                "height_m": float(h), "individual_w_kN": float(wi),
                "shear_kN": {"X": float(vx), "Y": float(vy)},
                "average_reduced_drift_m": {
                    "X": float(drifts["X"][story]), "Y": float(drifts["Y"][story])
                },
            })
        if not rows:
            raise DeltaSourceError("R08_NO_CONCURRENT_STORY_SOURCE_ROWS")
        owner_input = {
            "schema": "tbdy.next.r08.story-source.v1",
            "weight_basis": "G_PLUS_NQ", "weight_kind": "INDIVIDUAL_STORY_WEIGHT",
            "weight_units": "kN", "shear_units": "kN",
            "drift_units": "m", "height_units": "m",
            "combination_name": weight_combo, "weight_operator": "Linear Add",
            "weight_terms": {k: float(v) for k, v in terms.items()},
            "n_live": float(terms[roles["live_load_pattern"]]),
            "directions": {
                axis: {"shear_case": case, "drift_case": case,
                       "case_type": "LinRespSpec", "step_type": "Max"}
                for axis, case in (("X", case_x), ("Y", case_y))
            },
            "design_parameters": {**parameters, "Ch": float(ch)},
            "stories": rows,
        }
        if capture.get("case_roles") is not None:
            owner_input["case_roles"] = dict(roles)
        owner = review_story_pdelta(owner_input)
        # Project source rows into the existing product CheckResult convention.
        mapped = []
        for original, evaluated in zip(rows, owner["rows"]):
            if (original["story"] != evaluated["story"] or
                    not math.isclose(evaluated["cumulative_weight_kN"],
                                     sum(x["individual_w_kN"] for x in
                                         rows[:rows.index(original) + 1]),
                                     rel_tol=1e-10, abs_tol=0.001)):
                raise DeltaSourceError("R08_OWNER_WEIGHT_RECONCILIATION_FAILED")
            for axis in ("X", "Y"):
                ax = evaluated["axes"][axis]
                mapped.append({
                    "check_instance_id": "GLOBAL_SECOND_ORDER:" + original["story"] + ":" + axis,
                    "story": original["story"], "direction": axis,
                    "case": case_x if axis == "X" else case_y,
                    "weight_combo": weight_combo,
                    "story_height_m": str(original["height_m"]),
                    "individual_seismic_weight_kn_candidate": str(original["individual_w_kN"]),
                    "cumulative_seismic_weight_kn_candidate": str(evaluated["cumulative_weight_kN"]),
                    "reduced_story_shear_kn_candidate": str(ax["shear_kN"]),
                    "etabs_avg_drift_m_candidate": str(ax["average_reduced_drift_m"]),
                    "theta_ii_candidate": str(ax["theta_II_reference"]),
                    "source_numeric_status": "SOURCE_NUMERICAL_CALCULATED",
                    "formal_compliance": "NOT_PROVEN",
                })
        directions = {axis: {
            "theta_max_candidate": str(owner["theta_max"][axis]),
            "theta_limit_reference": str(owner["limit_reference"][axis]),
            "beta_ii_candidate": str(max(
                a["axes"][axis]["beta_II_candidate"] for a in owner["rows"]
                if a["axes"][axis]["beta_II_candidate"] is not None
            )),
            "within_reference_limit_candidate": owner["theta_max"][axis] <=
                                                  owner["limit_reference"][axis],
            "applied_to_design_forces": False,
        } for axis in ("X", "Y")}
        input_sha = sha256(json.dumps(capture, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":"), allow_nan=False).encode()).hexdigest()
        out.update({
            "status": "NUMERIC_PRECHECK_UNAPPROVED",
            "execution_status": "SOURCE_NUMERICAL_ONLY",
            "source_sha256": input_sha,
            "case_source_sha256": rs["payload_sha256"],
            "weight_source_sha256": wsrc["payload_sha256"],
            "model": model, "configuration": dict(cfg),
            **({"project_design_parameters": parameters} if project_profile is not None else {}),
            "weight_components": {k: str(v) for k, v in terms.items()},
            "weight_base_reaction_kn": str(base_fz),
            **({"weight_balance_mode": weight_balance_mode} if is_mode_b else {}),
            **({"substructure_gravity_kn": str(substructure_gravity_kn)}
               if substructure_gravity_kn > 0 else {}),
            **({"base_mass_weight_kn": base_mass_weight_kn}
               if substructure_gravity_kn > 0 and base_mass_weight_kn is not None else {}),
            **({"weight_component_reactions": _weight_component_reactions(
                terms, raw_w, base_w, [row["story"] for row in rows], cfg["weight_combo"])}
               if any(r["OutputCase"] in terms for r in (*base_w, *raw_w)) else {}),
            "mass_source_comparison": {
                "status": "NOT_PROVEN",
                "reason": "WGHT_CUMULATIVE_REACTION_NOT_SEISMIC_MASS_PROOF",
            },
            "physical_story_source_scope": story_evidence,
            "evaluated_story_direction_count": len(mapped),
            "missing_story_direction": missing,
            "results": mapped, "direction_results": directions,
            "owner_result_sha256": owner["result_sha256"],
            "reason_codes": (["R08_DECLARED_STORY_COVERAGE_INCOMPLETE"]
                             if missing else []) +
                            ["R08_NORMATIVE_PDELTA_AND_COLUMN_WALL_AVG_NOT_APPROVED"],
        })
        if capture.get("case_roles") is not None:
            out["case_roles"] = dict(roles)
            out["case_roles_provenance"] = "EXPLICIT_SOURCE_DECLARATION"
    except (StorySourceError, DeltaSourceError, KeyError,
            ValueError, TypeError, ArithmeticError) as exc:
        reason = str(exc)
        out.update(status="BLOCKED_SOURCE_INVALID", reason_codes=[reason],
                   missing_story_direction=[{"story": story, "direction": axis, "reason": reason}
                                            for story in story_names for axis in ("X", "Y")])
    return out


def scope_story_second_order(record: Mapping, capture: Mapping | None,
                             inventory: Mapping | None, scope: Mapping | None) -> Mapping:
    """Project proven empty top levels only after replaying the declared receipt."""
    if (not scope or not scope.get("source_inventory_complete") or not scope.get("excluded_stories")
            or record.get("execution_status") != "SOURCE_NUMERICAL_ONLY"
            or not isinstance(capture, Mapping) or not isinstance(inventory, Mapping)):
        return record
    try:
        roles = resolve_case_roles(record.get("case_roles"))
        case_x, case_y = roles["spectrum_case_x"], roles["spectrum_case_y"]
        excluded = verified_excluded_stories(scope, inventory)
        spectrum, weight = capture["spectrum_source"], capture["weight_source"]
        if (capture.get("same_sapmodel_session") is not True
                or record["model"] != inventory["model"]
                or record["model"] != spectrum["model"]
                or record["model"] != weight["model"]
                or record["case_source_sha256"] != spectrum["payload_sha256"]
                or record["weight_source_sha256"] != weight["payload_sha256"]
                or read_story_levels(inventory)[0] != read_story_levels(spectrum)[0]):
            return record
        keys = {"Story", "OutputCase", "CaseType", "Direction", "Avg Drift"}
        captures = [_result_rows(s, "Story Max Over Avg Drifts", keys, {"Avg Drift": "m"})
                    for s in (inventory, spectrum)]
        rows = [
            {axis: _index_drift(source, case_x if axis == "X" else case_y, axis)
             for axis in ("X", "Y")}
            for source in captures
        ]
        if rows[0] != rows[1] or any(excluded.intersection(x) for x in rows[1].values()):
            return record
        forces = [
            tbl(source, "Story Forces", {"Story", "OutputCase", "Location"})
            for source in (spectrum, weight)
        ]
        if any(row["Story"] in excluded
               and row["OutputCase"] in (
                   case_x,
                   case_y,
                   (record.get("configuration") or {}).get("weight_combo")
                   or load_model_profile("YENI_TEMPLATE_V1")["weight_combination"],
               )
               for readings in forces for row in readings):
            return record
        missing = record["missing_story_direction"]
        removed = [row for row in missing if row["story"] in excluded]
        if (len(removed) != 2 * len(excluded)
                or {(row["story"], row["direction"]) for row in removed}
                != {(story, axis) for story in excluded for axis in ("X", "Y")}
                or any(row["reason"] != "STORY_WEIGHT_ROW_MISSING" for row in removed)):
            return record
    except (ValueError, KeyError, TypeError, ArithmeticError):
        return record

    remaining = [row for row in missing if row["story"] not in excluded]
    declared = record["expected_story_direction_count"]
    applicable = declared - len(removed)
    if not 0 < applicable or record["evaluated_story_direction_count"] + len(remaining) != applicable:
        return record
    return dict(record,
        expected_story_direction_count=applicable,
        declared_story_direction_count=declared,
        not_applicable_story_direction_count=len(removed),
        excluded_stories=[row for row in scope["stories"] if row["story"] in excluded],
        physical_scope_sha256=scope["scope_sha256"],
        missing_story_direction=remaining,
        reason_codes=[reason for reason in record["reason_codes"]
                      if remaining or reason != "R08_DECLARED_STORY_COVERAGE_INCOMPLETE"],
        missing_authorities=[gate for gate in record["missing_authorities"]
                             if remaining or gate != "FULL_PHYSICAL_STORY_SCOPE"],
    )
