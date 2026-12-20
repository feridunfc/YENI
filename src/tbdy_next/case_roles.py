"""Fail-closed case-role resolution for calculation kernels (S6-early, AUD-04).

Kernels must read project case/pattern names through a resolved role mapping,
never through compiled-in literals. Two declaration routes exist:

* Reference-family template (Mode A): the regression fixture family
  (kompakt_b / B-BLOK_Revised) shares one naming contract; its roles are the
  explicit ``REFERENCE_FAMILY_CASE_ROLES`` constant below. A source that
  declares no mapping is evaluated against that template and nothing else.
* Explicit source declaration (Mode B): a source may carry a ``case_roles``
  mapping for a differently-named model. It is validated strictly; any
  missing, empty, duplicated or unknown role is rejected, never defaulted.

This module resolves names only. It grants no engineering approval, proves no
analysis generation and qualifies no combination; those remain separate gates
(candidate_model_contracts / analysis_setup / the owning stage).
"""
from __future__ import annotations

from typing import Any, Mapping

ROLE_KEYS = (
    "live_load_pattern",
    "spectrum_case_x",
    "spectrum_case_y",
    "gravity_service_combination",
    "gravity_ultimate_combination",
)

# Mode A template contract of the reference fixture family. This is the single
# place where the family's naming contract is declared; kernels resolve through
# resolve_case_roles instead of repeating these literals.
REFERENCE_FAMILY_CASE_ROLES = {
    "live_load_pattern": "LC_LL",
    "spectrum_case_x": "RSX",
    "spectrum_case_y": "RSY",
    "gravity_service_combination": "Grav_Service",
    "gravity_ultimate_combination": "Grav_Ult",
}


class CaseRoleError(ValueError):
    """Malformed or incomplete role declaration; do not silently infer names."""


def resolve_case_roles(declared: Any) -> dict[str, str]:
    """Return the resolved role->name mapping, fail-closed on any defect.

    ``None`` selects the reference-family template. A mapping must declare
    exactly ``ROLE_KEYS`` with non-empty trimmed printable names; the two
    spectrum directions and the two gravity combinations must be distinct.
    """
    if declared is None:
        return dict(REFERENCE_FAMILY_CASE_ROLES)
    if not isinstance(declared, Mapping) or set(declared) != set(ROLE_KEYS):
        raise CaseRoleError("CASE_ROLE_DECLARATION_KEYS_INVALID")
    roles: dict[str, str] = {}
    for key in ROLE_KEYS:
        value = declared[key]
        if (not isinstance(value, str) or not value or value != value.strip()
                or len(value) > 160 or any(ord(c) < 32 for c in value)):
            raise CaseRoleError("CASE_ROLE_NAME_INVALID:" + key)
        roles[key] = value
    if roles["spectrum_case_x"] == roles["spectrum_case_y"]:
        raise CaseRoleError("CASE_ROLE_SPECTRUM_DIRECTION_NAMES_IDENTICAL")
    if roles["gravity_service_combination"] == roles["gravity_ultimate_combination"]:
        raise CaseRoleError("CASE_ROLE_GRAVITY_COMBINATION_NAMES_IDENTICAL")
    return roles
