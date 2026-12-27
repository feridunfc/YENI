"""Leaf model-profile loader and fail-closed validator for Mode A / Mode B ETABS models."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from importlib.resources import files
import json
import math
from pathlib import Path
from typing import Any

from .case_roles import CaseRoleError, resolve_case_roles

SCHEMA = "tbdy.next.model-profile.v1"
VALID_MODES = frozenset(("MODE_A_TEMPLATE", "MODE_B_GENERAL"))
MODIFIER_KEYS = ("column", "beam", "wall_in_plane", "wall_out_of_plane", "slab")
NAMED_MODEL_PROFILES = {
    "YENI_TEMPLATE_V1": "model_profiles/yeni_template_v1.json",
    "ETEX_TBDY2018_V1": "model_profiles/etex_tbdy2018_v1.json",
    "ETEX_TBDY2018_SINGLE_STAGE_V1": "model_profiles/etex_tbdy2018_single_stage_v1.json",
    "ETEX_TBDY2018_TWO_STAGE_V2": "model_profiles/etex_tbdy2018_two_stage_v2.json",
    "ETEX_TBDY2018_SINGLE_STAGE_V2": "model_profiles/etex_tbdy2018_single_stage_v2.json",
}
VALID_VERTICAL_KINDS = frozenset(("static", "spectrum"))
_CACHE: dict[str, dict[str, Any]] = {}


class ModelProfileError(ValueError):
    """Raised when a model profile is unknown or fails contract validation."""


def _non_empty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip()) and value == value.strip() and len(value) <= 160


def _validate_pattern_list(value: Any, err_code: str) -> list[str]:
    if (
        not isinstance(value, list)
        or not value
        or any(not _non_empty_str(item) for item in value)
        or len(set(value)) != len(value)
    ):
        raise ModelProfileError(err_code)
    return list(value)


def validate_model_profile(raw: Any) -> dict[str, Any]:
    """Validate and normalize a Mode A or Mode B model profile mapping."""
    if not isinstance(raw, Mapping):
        raise ModelProfileError("MODEL_PROFILE_INVALID_TYPE")
    profile_id = raw.get("id")
    if not _non_empty_str(profile_id):
        raise ModelProfileError("MODEL_PROFILE_ID_INVALID")
    mode = raw.get("mode")
    if mode not in VALID_MODES:
        raise ModelProfileError(f"MODEL_PROFILE_MODE_INVALID:{mode}")
    try:
        case_roles = resolve_case_roles(raw.get("case_roles"))
    except CaseRoleError as exc:
        raise ModelProfileError(f"MODEL_PROFILE_CASE_ROLES_INVALID:{exc}") from exc

    dead_patterns = _validate_pattern_list(raw.get("dead_load_patterns"), "MODEL_PROFILE_DEAD_PATTERNS_INVALID")
    weight_dead = _validate_pattern_list(raw.get("weight_dead_patterns"), "MODEL_PROFILE_WEIGHT_DEAD_INVALID")
    weight_combo = raw.get("weight_combination")
    if not _non_empty_str(weight_combo):
        raise ModelProfileError("MODEL_PROFILE_WEIGHT_COMBO_INVALID")

    eq_cases = raw.get("equivalent_static_cases")
    if eq_cases is None:
        norm_eq_cases: dict[str, str] | None = None
    elif (
        not isinstance(eq_cases, Mapping)
        or set(eq_cases) != {"X", "Y"}
        or not _non_empty_str(eq_cases.get("X"))
        or not _non_empty_str(eq_cases.get("Y"))
        or eq_cases["X"] == eq_cases["Y"]
    ):
        raise ModelProfileError("MODEL_PROFILE_EQ_STATIC_CASES_INVALID")
    else:
        norm_eq_cases = {"X": eq_cases["X"], "Y": eq_cases["Y"]}

    vert = raw.get("vertical_seismic_case")
    if vert is None:
        norm_vert: dict[str, str] | None = None
    elif (
        not isinstance(vert, Mapping)
        or set(vert) != {"name", "kind"}
        or not _non_empty_str(vert.get("name"))
        or vert.get("kind") not in VALID_VERTICAL_KINDS
    ):
        raise ModelProfileError("MODEL_PROFILE_VERTICAL_SEISMIC_INVALID")
    else:
        norm_vert = {"name": vert["name"], "kind": vert["kind"]}

    combo_book = raw.get("combo_book_profile")
    if not (_non_empty_str(combo_book) or isinstance(combo_book, Mapping)):
        raise ModelProfileError("MODEL_PROFILE_COMBO_BOOK_INVALID")

    two_stage = raw.get("two_stage_basement_spectrum")
    if two_stage is not None:
        if not isinstance(two_stage, Mapping):
            raise ModelProfileError("MODEL_PROFILE_TWO_STAGE_INVALID")
        req_keys = ("lower_x", "lower_y", "upper_x", "upper_y")
        if any(not _non_empty_str(two_stage.get(k)) for k in req_keys):
            raise ModelProfileError("MODEL_PROFILE_TWO_STAGE_KEYS_INVALID")
        if two_stage["lower_x"] == two_stage["lower_y"] or two_stage["upper_x"] == two_stage["upper_y"]:
            raise ModelProfileError("MODEL_PROFILE_TWO_STAGE_AXIS_COLLISION")
        vertical = two_stage.get("vertical")
        if vertical is not None and not _non_empty_str(vertical):
            raise ModelProfileError("MODEL_PROFILE_TWO_STAGE_VERTICAL_INVALID")
        norm_two_stage: dict[str, Any] | None = {
            **{k: two_stage[k] for k in req_keys},
            "vertical": vertical,
        }
    else:
        norm_two_stage = None

    mods = raw.get("table_4_2_modifiers")
    if not isinstance(mods, Mapping) or set(mods) != set(MODIFIER_KEYS):
        raise ModelProfileError("MODEL_PROFILE_MODIFIERS_INVALID")
    norm_mods: dict[str, float] = {}
    for k in MODIFIER_KEYS:
        val = mods[k]
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            raise ModelProfileError(f"MODEL_PROFILE_MODIFIER_INVALID:{k}")
        fval = float(val)
        if not math.isfinite(fval) or not (0.0 < fval <= 1.0):
            raise ModelProfileError(f"MODEL_PROFILE_MODIFIER_RANGE_INVALID:{k}")
        norm_mods[k] = fval

    bsmnt_mods = raw.get("basement_wall_modifiers")
    if bsmnt_mods is None:
        norm_bsmnt_mods: dict[str, float] | None = None
    else:
        if not isinstance(bsmnt_mods, Mapping) or set(bsmnt_mods) != {"in_plane", "out_of_plane"}:
            raise ModelProfileError("MODEL_PROFILE_BASEMENT_WALL_MODIFIERS_INVALID")
        norm_bsmnt_mods = {}
        for k in ("in_plane", "out_of_plane"):
            val = bsmnt_mods[k]
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                raise ModelProfileError(f"MODEL_PROFILE_BASEMENT_WALL_MODIFIERS_INVALID:{k}")
            fval = float(val)
            if not math.isfinite(fval) or not (0.0 < fval <= 1.0):
                raise ModelProfileError(f"MODEL_PROFILE_BASEMENT_WALL_MODIFIERS_INVALID:{k}")
            norm_bsmnt_mods[k] = fval

    return {
        "schema": SCHEMA,
        "id": profile_id,
        "mode": mode,
        "case_roles": case_roles,
        "dead_load_patterns": dead_patterns,
        "weight_dead_patterns": weight_dead,
        "weight_combination": weight_combo,
        "equivalent_static_cases": norm_eq_cases,
        "vertical_seismic_case": norm_vert,
        "combo_book_profile": combo_book if isinstance(combo_book, str) else dict(combo_book),
        "two_stage_basement_spectrum": norm_two_stage,
        "table_4_2_modifiers": norm_mods,
        "basement_wall_modifiers": norm_bsmnt_mods,
    }


def load_model_profile(profile_id: str) -> dict[str, Any]:
    """Load a bundled named model profile (fail-closed on unknown ID)."""
    if profile_id not in NAMED_MODEL_PROFILES:
        raise ModelProfileError(f"UNKNOWN_MODEL_PROFILE:{profile_id}")
    if profile_id not in _CACHE:
        rel = NAMED_MODEL_PROFILES[profile_id].split("/")
        raw = json.loads(files("tbdy_next").joinpath("config", *rel).read_bytes())
        _CACHE[profile_id] = validate_model_profile(raw)
    return _CACHE[profile_id]


def resolve_model_profile(profile: Any = None) -> dict[str, Any]:
    """Resolve Mode A default (None), named profile ID, JSON file path, or inline declaration."""
    if profile is None:
        return load_model_profile("YENI_TEMPLATE_V1")
    if isinstance(profile, Path) or (isinstance(profile, str) and profile.casefold().endswith(".json")):
        path = Path(profile)
        if not path.is_file():
            raise ModelProfileError(f"MODEL_PROFILE_FILE_NOT_FOUND:{path}")
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ModelProfileError(f"MODEL_PROFILE_JSON_INVALID:{exc}") from exc
        return validate_model_profile(raw)
    if isinstance(profile, str):
        return load_model_profile(profile)
    if isinstance(profile, Mapping):
        return validate_model_profile(profile)
    raise ModelProfileError("MODEL_PROFILE_INVALID_TYPE")


def detect_model_profile(
    *,
    defined_combination_names: Sequence[str],
    spectrum_case_names: Sequence[str],
    load_patterns: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Deterministically detect the unique matching bundled model profile (fail-closed)."""
    from .engineering.design_assignments import resolve_combo_book_profile

    combo_set = {str(x) for x in defined_combination_names if x}
    spec_set = {str(x) for x in spectrum_case_names if x}
    pat_set = {str(x) for x in (load_patterns or ()) if x}

    all_two_stage_lower: set[str] = set()
    loaded_profiles: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
    for pid in NAMED_MODEL_PROFILES:
        prof = load_model_profile(pid)
        book = resolve_combo_book_profile(prof["combo_book_profile"])
        loaded_profiles.append((pid, prof, book))
        ts = prof.get("two_stage_basement_spectrum")
        if isinstance(ts, Mapping):
            all_two_stage_lower.add(ts["lower_x"])
            all_two_stage_lower.add(ts["lower_y"])

    candidates: list[dict[str, Any]] = []
    eligible_scored: list[tuple[tuple[Any, ...], str]] = []
    for pid, prof, book in loaded_profiles:
        roles = prof["case_roles"]
        ts = prof.get("two_stage_basement_spectrum")
        req_specs = {roles["spectrum_case_x"], roles["spectrum_case_y"]}
        if isinstance(ts, Mapping):
            req_specs.update((ts["lower_x"], ts["lower_y"], ts["upper_x"], ts["upper_y"]))
        spectrum_matched = req_specs <= spec_set

        if isinstance(ts, Mapping):
            two_stage_exact = ts["lower_x"] in spec_set and ts["lower_y"] in spec_set
        else:
            two_stage_exact = not bool(all_two_stage_lower & spec_set)

        fam_names: set[str] = set()
        fam_keys = ["gravity", "ductile_upper"]
        if isinstance(ts, Mapping):
            fam_keys.append("ductile_lower")
        families = book.get("families") or {}
        for fk in fam_keys:
            fam = families.get(fk)
            if isinstance(fam, Mapping):
                fam_names.update(str(n) for n in fam.get("names") or ())
        matched_count = len(fam_names & combo_set)
        ratio = (matched_count / len(fam_names)) if fam_names else 0.0

        weight_matched = prof["weight_combination"] in combo_set
        req_pats = {*prof["dead_load_patterns"], roles["live_load_pattern"]}
        pat_matched = len(req_pats & pat_set) if pat_set else 0

        eligible = bool(spectrum_matched and ratio >= 0.75)
        entry = {
            "profile_id": pid,
            "eligible": eligible,
            "spectrum_matched": spectrum_matched,
            "two_stage_exact": two_stage_exact,
            "weight_matched": weight_matched,
            "combo_matched_count": matched_count,
            "combo_expected_count": len(fam_names),
            "combo_match_ratio": round(ratio, 4),
            "pattern_matched_count": pat_matched,
        }
        candidates.append(entry)
        if eligible:
            score = (
                1 if two_stage_exact else 0,
                round(ratio, 6),
                matched_count,
                1 if weight_matched else 0,
                pat_matched,
            )
            eligible_scored.append((score, pid))

    candidates.sort(
        key=lambda c: (
            1 if c["eligible"] else 0,
            1 if c["two_stage_exact"] else 0,
            c["combo_match_ratio"],
            c["combo_matched_count"],
            1 if c["weight_matched"] else 0,
            c["pattern_matched_count"],
        ),
        reverse=True,
    )
    if not eligible_scored:
        return {"status": "UNMATCHED", "profile_id": None, "candidates": candidates}
    eligible_scored.sort(key=lambda item: item[0], reverse=True)
    top_score = eligible_scored[0][0]
    winners = [pid for score, pid in eligible_scored if score == top_score]
    if len(winners) > 1:
        return {"status": "AMBIGUOUS", "profile_id": None, "candidates": candidates}
    return {"status": "MATCHED", "profile_id": winners[0], "candidates": candidates}


GENERIC_RUNTIME_PROFILE_ID = "GENERIC_TBDY2018_COEFFICIENT_V1"


def _flatten_linear_add_combinations(
    combo_rows: Sequence[Mapping[str, Any]],
) -> dict[str, dict[str, float]]:
    """Flatten Linear Add load combinations into {name: {load_name: sf}}."""
    combo_ops: dict[str, str] = {}
    raw_terms: dict[str, list[tuple[str, float]]] = {}
    for row in combo_rows:
        if not isinstance(row, Mapping):
            continue
        name = row.get("Name")
        if not name:
            continue
        nm = str(name).strip()
        if not nm:
            continue
        op = row.get("Type")
        if op not in (None, "", "None"):
            combo_ops[nm] = str(op).strip()
        load_name = row.get("LoadName")
        sf_raw = row.get("SF")
        if load_name in (None, "", "None") or sf_raw in (None, "", "None"):
            continue
        try:
            sf_val = float(sf_raw)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(sf_val):
            continue
        raw_terms.setdefault(nm, []).append((str(load_name).strip(), sf_val))

    linear_names = {nm for nm, op in combo_ops.items() if op == "Linear Add"}
    memo: dict[str, dict[str, float]] = {}

    def _expand(name: str, seen: frozenset[str]) -> dict[str, float]:
        if name in memo:
            return memo[name]
        if name in seen:
            return {}
        out: dict[str, float] = {}
        nxt = seen | {name}
        for ref, sf in raw_terms.get(name, ()):
            if ref in linear_names:
                for sub_ref, sub_sf in _expand(ref, nxt).items():
                    out[sub_ref] = out.get(sub_ref, 0.0) + sf * sub_sf
            elif ref in combo_ops:
                # Non-Linear-Add nested combo cannot be flattened linearly.
                return {}
            else:
                out[ref] = out.get(ref, 0.0) + sf
        cleaned = {k: v for k, v in out.items() if abs(v) > 1e-12}
        memo[name] = cleaned
        return cleaned

    return {nm: _expand(nm, frozenset()) for nm in sorted(linear_names) if _expand(nm, frozenset())}


def derive_generic_runtime_profile(preflight_snapshot: Mapping[str, Any]) -> dict[str, Any]:
    """Derive a validated Mode B runtime profile purely from TBDY coefficients & axes.

    Zero hardcoded project/combination names. Fails closed when horizontal
    spectrum axes, dead/live patterns, or gravity combinations cannot be
    identified unambiguously from ``preflight_snapshot['preflight_inputs']``.
    """
    from fractions import Fraction
    from .earthquake_combinations import coefficient_subcondition
    from .engineering.design_assignments import validate_combo_book_profile
    from .source_control_bundle import MET

    if not isinstance(preflight_snapshot, Mapping):
        raise ModelProfileError("GENERIC_RUNTIME_PROFILE_SNAPSHOT_INVALID")
    pre = preflight_snapshot.get("preflight_inputs")
    if not isinstance(pre, Mapping):
        raise ModelProfileError("GENERIC_RUNTIME_PROFILE_INPUTS_MISSING")

    spec_defs = pre.get("spectrum_definitions")
    if not isinstance(spec_defs, Mapping) or not spec_defs:
        raise ModelProfileError("GENERIC_RUNTIME_PROFILE_SPECTRUM_AXES_UNRESOLVED")
    u1_cases: list[str] = []
    u2_cases: list[str] = []
    for name, entry in sorted(spec_defs.items()):
        if not isinstance(entry, Mapping):
            continue
        axis = str(entry.get("axis") or "").strip().upper()
        if axis == "U1":
            u1_cases.append(str(name).strip())
        elif axis == "U2":
            u2_cases.append(str(name).strip())
    if len(u1_cases) != 1 or len(u2_cases) != 1 or u1_cases[0] == u2_cases[0]:
        raise ModelProfileError("GENERIC_RUNTIME_PROFILE_SPECTRUM_AXES_UNRESOLVED")
    spec_x, spec_y = u1_cases[0], u2_cases[0]

    dead_patterns = sorted({str(p).strip() for p in (pre.get("dead_patterns") or ()) if str(p).strip()})
    live_patterns = sorted({str(p).strip() for p in (pre.get("live_patterns") or ()) if str(p).strip()})
    if not dead_patterns or not live_patterns:
        raise ModelProfileError("GENERIC_RUNTIME_PROFILE_LOAD_PATTERNS_UNRESOLVED")

    combo_rows = pre.get("combination_rows")
    if not isinstance(combo_rows, Sequence) or not combo_rows:
        raise ModelProfileError("GENERIC_RUNTIME_PROFILE_GRAVITY_COMBOS_UNRESOLVED")
    flat_combos = _flatten_linear_add_combinations(combo_rows)

    non_spec = {
        nm: terms
        for nm, terms in flat_combos.items()
        if spec_x not in terms and spec_y not in terms
    }
    dead_set = set(dead_patterns)
    live_set = set(live_patterns)

    def _has_dead_scale(terms: Mapping[str, float], target: float, tol: float = 0.05) -> bool:
        return all(d in terms and abs(terms[d] - target) <= tol for d in dead_set)

    grav_ult: str | None = None
    weight_combo: str | None = None
    grav_svc: str | None = None
    for nm in sorted(non_spec):
        terms = non_spec[nm]
        if grav_ult is None and _has_dead_scale(terms, 1.4):
            if any(lv in terms and abs(terms[lv] - 1.6) <= 0.05 for lv in live_set):
                grav_ult = nm
        if weight_combo is None and _has_dead_scale(terms, 1.0):
            live_vals = [terms[lv] for lv in live_set if lv in terms]
            if live_vals and all(any(abs(v - n) <= 0.05 for n in (0.3, 0.6, 0.8)) for v in live_vals):
                weight_combo = nm
    for nm in sorted(non_spec):
        if nm == grav_ult:
            continue
        terms = non_spec[nm]
        if _has_dead_scale(terms, 1.0) and all(lv in terms and abs(terms[lv] - 1.0) <= 0.05 for lv in live_set):
            grav_svc = nm
            break
    if grav_svc is None and weight_combo is not None and weight_combo != grav_ult:
        grav_svc = weight_combo

    if not grav_ult or not weight_combo or not grav_svc or grav_svc == grav_ult:
        raise ModelProfileError("GENERIC_RUNTIME_PROFILE_GRAVITY_COMBOS_UNRESOLVED")

    seismic_100_30: list[str] = []
    for nm in sorted(flat_combos):
        terms = flat_combos[nm]
        if spec_x not in terms and spec_y not in terms:
            continue
        fx = Fraction(str(terms.get(spec_x, 0.0))).limit_denominator(1000)
        fy = Fraction(str(terms.get(spec_y, 0.0))).limit_denominator(1000)
        if fx == 0 and fy == 0:
            continue
        if coefficient_subcondition(fx, fy)["status"] == MET:
            seismic_100_30.append(nm)

    families: dict[str, dict[str, Any]] = {
        "gravity": {"spectrum": False, "names": [grav_ult]},
    }
    groups: list[dict[str, Any]] = [
        {"id": "gravity", "title": "Gravity ULS", "family": "gravity", "scopes": ["upper", "lower"], "checks": ["4.3"]},
    ]
    if seismic_100_30:
        families["ductile"] = {"spectrum": True, "names": seismic_100_30}
        groups.append({
            "id": "ductile",
            "title": "Seismic 100/30",
            "family": "ductile",
            "scopes": ["upper", "lower"],
            "checks": ["4.3", "4.4", "4.7", "4.8", "6.2", "6.3"],
        })

    inline_book = validate_combo_book_profile({
        "id": GENERIC_RUNTIME_PROFILE_ID,
        "families": families,
        "groups": groups,
    })

    return validate_model_profile({
        "id": GENERIC_RUNTIME_PROFILE_ID,
        "mode": "MODE_B_GENERAL",
        "case_roles": {
            "live_load_pattern": live_patterns[0],
            "spectrum_case_x": spec_x,
            "spectrum_case_y": spec_y,
            "gravity_service_combination": grav_svc,
            "gravity_ultimate_combination": grav_ult,
        },
        "dead_load_patterns": dead_patterns,
        "weight_dead_patterns": dead_patterns,
        "weight_combination": weight_combo,
        "equivalent_static_cases": None,
        "vertical_seismic_case": None,
        "combo_book_profile": inline_book,
        "two_stage_basement_spectrum": None,
        "table_4_2_modifiers": {
            "column": 0.70,
            "beam": 0.35,
            "wall_in_plane": 0.50,
            "wall_out_of_plane": 0.25,
            "slab": 0.25,
        },
        "basement_wall_modifiers": None,
    })
