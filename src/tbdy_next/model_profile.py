"""Leaf model-profile loader and fail-closed validator for Mode A / Mode B ETABS models."""
from __future__ import annotations

from collections.abc import Mapping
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
