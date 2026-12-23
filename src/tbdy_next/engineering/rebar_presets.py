"""Named, engineer-selectable rebar policy presets (non-G2 leaf helper).

Delegates all schema/domain validation to the existing G2 policy normalizers in
``rebar_selection.py`` without modifying any G2 fingerprinted file. Returned
policies are fresh deep copies for ``ALGORITHM_SELECTED_CANDIDATE`` runs only
and never constitute engineer approval or as-built reinforcement.
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from .rebar_selection import (
    normalize_beam_selection_policy,
    normalize_column_selection_policy,
)

SELECTION_ROLE = "ALGORITHM_SELECTED_CANDIDATE"

_BEAM_PRESET_DEFS: dict[str, dict[str, Any] | str] = {
    "DEFAULT_BASELINE": "default",
    "ETEX_REFERENCE_BEAM_16_10_100_2LEG": {
        "top_continuous": {"count": 2, "diameter_mm": 16},
        "bottom_continuous": {"count": 2, "diameter_mm": 16},
        "stirrup_confinement": {"diameter_mm": 10, "spacing_mm": 100.0, "legs": 2},
        "stirrup_span": {"diameter_mm": 10, "spacing_mm": 100.0, "legs": 2},
    },
    "ETEX_REFERENCE_BEAM_16_10_100_4LEG": {
        "top_continuous": {"count": 2, "diameter_mm": 16},
        "bottom_continuous": {"count": 2, "diameter_mm": 16},
        "stirrup_confinement": {"diameter_mm": 10, "spacing_mm": 100.0, "legs": 4},
        "stirrup_span": {"diameter_mm": 10, "spacing_mm": 100.0, "legs": 4},
    },
    "TBDY_DUCTILE_BEAM_16_10_80_4LEG": {
        "top_continuous": {"count": 2, "diameter_mm": 16},
        "bottom_continuous": {"count": 2, "diameter_mm": 16},
        "stirrup_confinement": {"diameter_mm": 10, "spacing_mm": 80.0, "legs": 4},
        "stirrup_span": {"diameter_mm": 10, "spacing_mm": 80.0, "legs": 4},
    },
}

_COLUMN_PRESET_DEFS: dict[str, dict[str, Any] | str] = {
    "DEFAULT_BASELINE": "default",
    "TBDY_DUCTILE_COLUMN_14_12_75": {
        "min_rho": 0.014,
        "tie_diameter_preference_mm": [12, 10],
        "stirrup_confinement_spacing_mm": 75.0,
        "stirrup_span_spacing_mm": 80.0,
    },
}


def list_rebar_presets() -> dict[str, Any]:
    """List available named beam and column rebar selection presets."""
    return {
        "selection_role": SELECTION_ROLE,
        "beam_presets": sorted(_BEAM_PRESET_DEFS),
        "column_presets": sorted(_COLUMN_PRESET_DEFS),
    }


def get_beam_preset(preset_id: str) -> dict[str, Any]:
    """Return a fresh normalized beam selection policy for ``preset_id`` (fail-closed)."""
    if not isinstance(preset_id, str) or preset_id not in _BEAM_PRESET_DEFS:
        raise ValueError(f"UNKNOWN_REBAR_PRESET:{preset_id}")
    raw = _BEAM_PRESET_DEFS[preset_id]
    normalized = normalize_beam_selection_policy(raw if raw == "default" else deepcopy(raw))
    return deepcopy(normalized)


def get_column_preset(preset_id: str) -> dict[str, Any]:
    """Return a fresh normalized column selection policy for ``preset_id`` (fail-closed)."""
    if not isinstance(preset_id, str) or preset_id not in _COLUMN_PRESET_DEFS:
        raise ValueError(f"UNKNOWN_REBAR_PRESET:{preset_id}")
    raw = _COLUMN_PRESET_DEFS[preset_id]
    normalized = normalize_column_selection_policy(raw if raw == "default" else deepcopy(raw))
    return deepcopy(normalized)
