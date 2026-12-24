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
