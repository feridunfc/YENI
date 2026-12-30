"""Display labels for sealed report projection.

These helpers rename presentation text only. They do not change sealed
engineering results, gate decisions, or release flags.
"""
from __future__ import annotations

from collections.abc import Sequence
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


def _combination_book_zero_denom_status(
    details: Mapping[str, Any] | None = None,
    measured_value: Any = None,
) -> str | None:
    if isinstance(details, Mapping):
        c100 = details.get("coefficient_100_30_audit")
        if isinstance(c100, Mapping):
            st = str(c100.get("status") or "").strip().upper()
            ev = c100.get("evaluated_seismic_combos")
            if st == "NO_ORTHOGONAL_SEISMIC_COMBOS":
                return "FAIL"
            if isinstance(ev, int) and not isinstance(ev, bool) and ev <= 0:
                return "HOLD_ZERO_DENOMINATOR"
        two_stage = details.get("two_stage_coefficient_audits")
        if isinstance(two_stage, Sequence) and not isinstance(two_stage, (str, bytes)) and len(two_stage) > 0:
            any_no_ortho = False
            has_ev = False
            total_ev = 0
            for item in two_stage:
                if not isinstance(item, Mapping):
                    continue
                if str(item.get("status") or "").strip().upper() == "NO_ORTHOGONAL_SEISMIC_COMBOS":
                    any_no_ortho = True
                ev = item.get("evaluated_seismic_combos")
                if isinstance(ev, int) and not isinstance(ev, bool):
                    has_ev = True
                    total_ev += ev
            if any_no_ortho:
                return "FAIL"
            if has_ev and total_ev <= 0:
                return "HOLD_ZERO_DENOMINATOR"
    mv = "" if measured_value is None else str(measured_value)
    if "NO_ORTHOGONAL_SEISMIC_COMBOS" in mv:
        return "FAIL"
    if "100/30=0/0" in mv or "100/30=None/0" in mv:
        return "HOLD_ZERO_DENOMINATOR"
    return None


def display_preflight_status(
    check_id: Any,
    status: Any,
    details: Mapping[str, Any] | None = None,
    measured_value: Any = None,
) -> str:
    text = "" if status is None else str(status)
    cid = str(check_id or "")
    if cid == "cracked_section_modifiers" and text.upper() == "PASS":
        return "PASS_PROFILE_CONFIGURED"
    if cid == "combination_book" and text.upper() == "PASS":
        downgrade = _combination_book_zero_denom_status(details, measured_value)
        if downgrade is not None:
            return downgrade
    return text


def remap_diagnostic_panel_row(
    row: Mapping[str, Any] | None,
    *,
    details: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    item = dict(row or {})
    check_id = item.get("check_id") or item.get("id")
    eff_details = details if isinstance(details, Mapping) else (
        item.get("details") if isinstance(item.get("details"), Mapping) else None
    )
    item["biomarker"] = display_preflight_check_label(check_id, item.get("biomarker"))
    new_status = display_preflight_status(
        check_id,
        item.get("status"),
        eff_details,
        item.get("measured_value"),
    )
    item["status"] = new_status
    if new_status in ("FAIL", "HOLD_ZERO_DENOMINATOR") and str(item.get("remediation_hint") or "").strip() == "Within TBDY reference range.":
        item["remediation_hint"] = (
            "Define Linear Add seismic combinations referencing both U1 and U2 spectrum cases."
            if new_status == "FAIL"
            else "Zero orthogonal seismic combinations evaluated (0/0); define and audit 100/30 seismic combinations."
        )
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
