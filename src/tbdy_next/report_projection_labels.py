"""Display labels for sealed report projection.

These helpers rename presentation text only. They do not change sealed
engineering results, gate decisions, or release flags.
"""
from __future__ import annotations

from typing import Any, Mapping

PREFLIGHT_CHECK_LABELS: dict[str, str] = {
    "lock_units_generation": "Model lock, units, and analysis generation",
    "load_patterns_and_cases": "Load patterns and cases",
    "combination_book": "Load combinations (profile)",
    "combination_coefficients": "Load combination coefficients",
    "cracked_section_modifiers": "Stiffness profile (Table 4.2)",
    "modal_mass_participation": "Modal mass participation",
    "spectrum_axis_and_scaling": "DD-2 spectrum axis and scaling",
    "mass_source_and_weight": "Mass source and seismic weight",
    "story_and_basement_topology": "Story and basement topology",
}

_LEGACY_MEDICAL_LABELS: dict[str, str] = {
    "Patient ID / Lab Lock": PREFLIGHT_CHECK_LABELS["lock_units_generation"],
    "Load Combinations (Lipids)": PREFLIGHT_CHECK_LABELS["combination_coefficients"],
    "Stiffness Profile (CRP/ESR)": PREFLIGHT_CHECK_LABELS["cracked_section_modifiers"],
    "Modal Mass (Hemoglobin)": PREFLIGHT_CHECK_LABELS["modal_mass_participation"],
    "DD-2 Spectrum (Glucose)": PREFLIGHT_CHECK_LABELS["spectrum_axis_and_scaling"],
    "Mass Source (ALT/AST)": PREFLIGHT_CHECK_LABELS["mass_source_and_weight"],
    "Story Topology (Vitals)": PREFLIGHT_CHECK_LABELS["story_and_basement_topology"],
    "Biomarker": "Check",
}


def display_preflight_check_label(check_id: Any = None, stored_label: Any = None) -> str:
    cid = "" if check_id is None else str(check_id)
    if cid in PREFLIGHT_CHECK_LABELS:
        return PREFLIGHT_CHECK_LABELS[cid]
    stored = "" if stored_label is None else str(stored_label)
    return _LEGACY_MEDICAL_LABELS.get(stored, stored or cid or "Unknown check")


def display_preflight_status(check_id: Any, status: Any) -> str:
    text = "" if status is None else str(status)
    if str(check_id or "") == "cracked_section_modifiers" and text.upper() == "PASS":
        return "PASS_PROFILE_CONFIGURED"
    return text


def remap_diagnostic_panel_row(row: Mapping[str, Any] | None) -> dict[str, Any]:
    item = dict(row or {})
    check_id = item.get("check_id") or item.get("id")
    item["biomarker"] = display_preflight_check_label(check_id, item.get("biomarker"))
    item["status"] = display_preflight_status(check_id, item.get("status"))
    return item


def display_release_gate_reason(reason: Any, summary: Mapping[str, Any] | None = None) -> str:
    text = "" if reason is None else str(reason)
    payload = summary or {}
    beams = payload.get("beams") if isinstance(payload.get("beams"), Mapping) else {}
    if text.startswith("STORY_DRIFT_EXCEEDANCE:"):
        count = text.split(":", 1)[1]
        return (
            f"SOURCE_SCENARIO_EFFECTIVE_DRIFT_RATIO_ABOVE_0_008:{count} "
            "(pre-check observation; TBDY 4.9 compliance NOT_PROVEN)"
        )
    if text.startswith("BEAM_ULS_EXCEEDANCES:"):
        long_n = beams.get("concurrent_longitudinal_exceedances")
        stir_n = beams.get("concurrent_stirrup_exceedances")
        web_n = beams.get("combined_web_crushing_exceedances")
        nonq = beams.get("non_qualified_total")
        shear = ((beams.get("beam_engineering") or {}) if isinstance(beams.get("beam_engineering"), Mapping) else {}).get(
            "rebar_and_shear"
        )
        shear_n = shear.get("shear_exceedances") if isinstance(shear, Mapping) else None
        parts = [
            f"BEAM_ULS_CONCURRENT_EXCEEDANCE_COUNTS:{text.split(':', 1)[1]}",
            "unit=concurrent ULS exceedance counts, not unique beams",
        ]
        if long_n is not None and stir_n is not None and web_n is not None:
            parts.append(f"{long_n} longitudinal + {stir_n} stirrup + {web_n} web crushing")
        if nonq is not None:
            parts.append(f"unique non-qualified beams={nonq}")
        if shear_n is not None:
            parts.append(f"selected-cage shear Ve/Vr>1 beams={shear_n}")
        return "; ".join(parts)
    return text
