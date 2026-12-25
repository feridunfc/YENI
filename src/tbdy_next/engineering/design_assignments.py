"""Project combination assignments against the R03 model catalog."""

import json
from collections.abc import Mapping
from importlib.resources import files
from typing import Any


ASSIGNED_DESIGN = "ASSIGNED_DESIGN"
COLUMN_AXIAL_ID = "4.3"
_VALID_SCOPES = frozenset(("upper", "lower"))
NAMED_COMBO_BOOKS = {
    "YENI_DESIGN_GROUPS_V1": "design_combination_groups.json",
    "ETEX_TBDY2018_V1": "combo_books/etex_tbdy2018_v1.json",
    "ETEX_TBDY2018_TWO_STAGE_V2": "combo_books/etex_tbdy2018_two_stage_v2.json",
    "ETEX_TBDY2018_SINGLE_STAGE_V2": "combo_books/etex_tbdy2018_single_stage_v2.json",
}
_PROFILE = json.loads(files("tbdy_next").joinpath("config", "design_combination_groups.json").read_bytes())
_LOADED_PROFILES = {"YENI_DESIGN_GROUPS_V1": _PROFILE}
# Checks invoked by the complete column slice in addition to the PMM force request.
_COLUMN_CHECKS = {"3.2", "4.3", "4.4", "4.7", "4.8", "6.2", "6.3"}


class ComboBookProfileError(ValueError):
    """Raised when a declared combo-book profile is unknown or invalid."""


def _non_empty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def validate_combo_book_profile(raw: Any) -> dict:
    """Validate a Mode A or Mode B combo-book profile mapping (fail-closed)."""
    if not isinstance(raw, Mapping):
        raise ComboBookProfileError("COMBO_BOOK_PROFILE_INVALID_TYPE")
    profile_id = raw.get("id")
    if not _non_empty_str(profile_id):
        raise ComboBookProfileError("COMBO_BOOK_PROFILE_ID_INVALID")
    families = raw.get("families")
    if not isinstance(families, Mapping) or not families:
        raise ComboBookProfileError("COMBO_BOOK_FAMILIES_INVALID")
    norm_families = {}
    for fam_id, fam in families.items():
        if not _non_empty_str(fam_id) or not isinstance(fam, Mapping):
            raise ComboBookProfileError("COMBO_BOOK_FAMILY_INVALID")
        if type(fam.get("spectrum")) is not bool:
            raise ComboBookProfileError(f"COMBO_BOOK_FAMILY_SPECTRUM_INVALID:{fam_id}")
        names = fam.get("names")
        if (not isinstance(names, list) or not names
                or any(not _non_empty_str(n) for n in names)
                or len(set(names)) != len(names)):
            raise ComboBookProfileError(f"COMBO_BOOK_FAMILY_NAMES_INVALID:{fam_id}")
        norm_families[fam_id] = dict(fam, names=list(names))

    groups = raw.get("groups")
    if not isinstance(groups, list) or not groups:
        raise ComboBookProfileError("COMBO_BOOK_GROUPS_INVALID")
    seen_groups = set()
    norm_groups = []
    for group in groups:
        if not isinstance(group, Mapping):
            raise ComboBookProfileError("COMBO_BOOK_GROUP_INVALID")
        gid = group.get("id")
        if not _non_empty_str(gid) or gid in seen_groups:
            raise ComboBookProfileError(f"COMBO_BOOK_GROUP_ID_INVALID:{gid}")
        seen_groups.add(gid)
        if not isinstance(group.get("title"), str):
            raise ComboBookProfileError(f"COMBO_BOOK_GROUP_TITLE_INVALID:{gid}")
        fam_ref = group.get("family")
        if fam_ref not in norm_families:
            raise ComboBookProfileError(f"COMBO_BOOK_GROUP_FAMILY_MISSING:{gid}:{fam_ref}")
        scopes = group.get("scopes")
        if (not isinstance(scopes, list) or not scopes
                or any(s not in _VALID_SCOPES for s in scopes)
                or len(set(scopes)) != len(scopes)):
            raise ComboBookProfileError(f"COMBO_BOOK_GROUP_SCOPES_INVALID:{gid}")
        checks = group.get("checks")
        if not isinstance(checks, list) or any(not _non_empty_str(c) for c in checks):
            raise ComboBookProfileError(f"COMBO_BOOK_GROUP_CHECKS_INVALID:{gid}")
        norm_groups.append({
            "id": gid, "title": group["title"], "family": fam_ref,
            "scopes": list(scopes), "checks": list(checks),
        })

    out = {"id": profile_id, "families": norm_families, "groups": norm_groups}
    if "primitives" in raw:
        primitives = raw["primitives"]
        if (not isinstance(primitives, list)
                or any(not _non_empty_str(n) for n in primitives)
                or len(set(primitives)) != len(primitives)):
            raise ComboBookProfileError("COMBO_BOOK_PRIMITIVES_INVALID")
        out["primitives"] = list(primitives)
    if "envelope_roles" in raw:
        env_roles = raw["envelope_roles"]
        if not isinstance(env_roles, Mapping):
            raise ComboBookProfileError("COMBO_BOOK_ENVELOPE_ROLES_INVALID")
        norm_env = {}
        for role_id, entry in env_roles.items():
            if not _non_empty_str(role_id) or not isinstance(entry, Mapping):
                raise ComboBookProfileError(f"COMBO_BOOK_ENVELOPE_ROLE_INVALID:{role_id}")
            if not _non_empty_str(entry.get("name")):
                raise ComboBookProfileError(f"COMBO_BOOK_ENVELOPE_NAME_INVALID:{role_id}")
            if entry.get("scope") not in _VALID_SCOPES:
                raise ComboBookProfileError(f"COMBO_BOOK_ENVELOPE_SCOPE_INVALID:{role_id}")
            if not isinstance(entry.get("design_purpose"), str):
                raise ComboBookProfileError(f"COMBO_BOOK_ENVELOPE_PURPOSE_INVALID:{role_id}")
            if entry.get("concurrent_vector_allowed") is not False:
                raise ComboBookProfileError(f"ENVELOPE_CONCURRENT_VECTOR_FORBIDDEN:{role_id}")
            norm_env[role_id] = {
                "name": entry["name"], "scope": entry["scope"],
                "design_purpose": entry["design_purpose"],
                "concurrent_vector_allowed": False,
            }
        out["envelope_roles"] = norm_env
    return out


def load_combo_book_profile(profile_id: str) -> dict:
    """Load a named combo-book profile bundled under ``tbdy_next/config``."""
    if profile_id not in NAMED_COMBO_BOOKS:
        raise ComboBookProfileError(f"UNKNOWN_COMBO_BOOK_PROFILE:{profile_id}")
    if profile_id not in _LOADED_PROFILES:
        raw = json.loads(files("tbdy_next").joinpath("config", *NAMED_COMBO_BOOKS[profile_id].split("/")).read_bytes())
        _LOADED_PROFILES[profile_id] = validate_combo_book_profile(raw)
    return _LOADED_PROFILES[profile_id]


def resolve_combo_book_profile(profile: Any = None) -> dict:
    """Resolve Mode A default (None), named profile ID, or inline declaration."""
    if profile is None:
        return _PROFILE
    if isinstance(profile, str):
        return load_combo_book_profile(profile)
    if isinstance(profile, Mapping):
        return validate_combo_book_profile(profile)
    raise ComboBookProfileError("COMBO_BOOK_PROFILE_INVALID_TYPE")


def design_assignments(setup: dict, *, profile: Any = None) -> dict:
    selected_profile = profile if profile is not None else setup.get("combo_book_profile")
    prof = resolve_combo_book_profile(selected_profile)
    audited = {row["combination"]: row for row in setup.get("combination_audit", ())}
    catalog = set(setup.get("defined_combination_names", ())) if setup.get("definition_coverage_known") else set()
    defaults = {"upper": {}, "lower": {}}
    check_groups = {}
    for group in prof["groups"]:
        group_id = group["id"]
        family = prof["families"][group["family"]]
        selected = sorted(name for name in catalog.intersection(family["names"])
                          if audited.get(name, {}).get("operator") == "Linear Add"
                          and bool(audited[name]["spectral_case_references"]) == family["spectrum"])
        for scope in group["scopes"]:
            defaults[scope][group_id] = selected
        for check in group["checks"]:
            check_groups.setdefault(check, []).append(group_id)
    envelopes = sorted(name for name in catalog if audited.get(name, {}).get("operator") == "Envelope")
    env_set = set(envelopes)
    routed = {name for scope in defaults.values() for names in scope.values() for name in names}
    has_primitives = "primitives" in prof
    has_envelope_roles = "envelope_roles" in prof
    prim_matched = sorted(
        name for name in catalog.intersection(prof.get("primitives", ()))
        if audited.get(name, {}).get("operator") == "Linear Add"
    ) if has_primitives else []
    out = {
        "profile": prof["id"], "defaults": defaults, "check_groups": check_groups,
        "groups": [{k: group[k] for k in ("id", "title", "scopes")} for group in prof["groups"]],
        "envelopes": envelopes,
        "unassigned_combinations": sorted(catalog - routed - env_set - set(prim_matched)),
    }
    if has_primitives:
        out["primitives"] = prim_matched
    if has_envelope_roles:
        out["envelope_role_matches"] = {
            role_id: {
                "name": entry["name"], "scope": entry["scope"],
                "design_purpose": entry["design_purpose"],
                "status": "MATCHED" if entry["name"] in env_set else "MISSING",
                "concurrent_vector_allowed": False,
            }
            for role_id, entry in prof["envelope_roles"].items()
        }
    return out


def bind_assigned_combinations(project: dict, *, check: str, offered: object, catalog: list[str]) -> dict:
    """Validate browser assignments against the report and freeze the exact lists."""
    groups = project["check_groups"].get(check, [])
    if not groups or not isinstance(offered, dict) or set(offered) != set(groups):
        raise ValueError("Select the design groups assigned to this check.")
    known = set(catalog)
    for group in groups:
        names = offered[group]
        if (not isinstance(names, list) or any(not isinstance(name, str) or name not in known for name in names)
                or len(set(names)) != len(names)):
            raise ValueError("A design assignment contains invalid or missing ETABS combinations.")
    return {"profile": project["profile"], "scope": "upper",
            "groups": {group: sorted(offered[group]) for group in groups}}


def project_role_catalog(setup, *, scope, profile: Any = None):
    """Resolve the configured project roles against complete native families."""
    selected_profile = profile if profile is not None else setup.get("combo_book_profile")
    prof = resolve_combo_book_profile(selected_profile)
    scopes = ("upper", "lower") if scope == "all" else (scope,)
    all_defaults = design_assignments(setup, profile=prof)["defaults"]
    defaults = {}
    for s in scopes:
        defaults.update(all_defaults.get(s, {}))
    active = [group for group in prof["groups"] if group["checks"] and any(s in group["scopes"] for s in scopes)]
    complete = {}
    for group in active:
        name = group["id"]
        expected = sorted(prof["families"][group["family"]]["names"])
        if defaults.get(name) == expected:
            complete[name] = expected
    return {
        "profile": prof["id"],
        "scope": scope,
        "available_groups": complete,
        "incomplete_families": sorted(group["id"] for group in active if group["id"] not in complete),
        "column_slice_families": sorted(group["id"] for group in active if _COLUMN_CHECKS.intersection(group["checks"])),
        "active_families": sorted(group["id"] for group in active),
    }
