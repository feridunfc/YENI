"""Pure diagnostic "blood panel" table builder for TBDY-2018 pre-flight audit checks.

Translates raw ``model_audit_gate`` check dictionaries into a standardized
biomarker table (measured value, TBDY reference range, status, and actionable
ETABS remediation hint). Performs zero structural calculation or mutation.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

_CHECK_META: dict[str, tuple[str, str, str]] = {
    "lock_units_generation": (
        "Model lock, units, and analysis generation",
        "TBDY 2018 / Model Integrity",
        "units = kN-m-C (6), locked = true, single-session proof = true, no linear uplift",
    ),
    "load_patterns_and_cases": (
        "Load patterns and cases",
        "TBDY 2018 §4.4 & §4.5",
        "All required dead, live, seismic, and vertical cases defined",
    ),
    "combination_book": (
        "Load combinations (profile)",
        "TBDY 2018 §4.4.2 / TS 500",
        "Complete combo families, exact 100/30 orthogonal ratio",
    ),
    "combination_coefficients": (
        "Load combination coefficients",
        "TBDY 2018 §4.4.2.1 / Eq. 4.9",
        "1.4G+1.6Q, exact 100/30 ratio, major 1.0/D, 4 signs, Ez = (2/3) SDS (+/-1%)",
    ),
    "cracked_section_modifiers": (
        "Stiffness profile (Table 4.2)",
        "TBDY 2018 §4.5.8 / Table 4.2",
        "col=0.70, beam=0.35, coupling=0.15, wall=0.50/0.25, basement_wall=0.80/0.50 & 0.50, slab=0.25, steel=1.00",
    ),
    "modal_mass_participation": (
        "Modal mass participation",
        "TBDY 2018 §4.8.2.3",
        "SumUX >= 0.95 and SumUY >= 0.95",
    ),
    "spectrum_axis_and_scaling": (
        "DD-2 spectrum axis and scaling",
        "TBDY 2018 §2.3 & §4.5.10.2 & §4.8.3",
        "U1/U2 axes, non-degenerate curve, ecc >= 0.05, beta scaling recorded",
    ),
    "mass_source_and_weight": (
        "Mass source and seismic weight",
        "TBDY 2018 §4.5.9 / Table 4.3",
        "dead=1.0, live >= n, weight excludes live",
    ),
    "story_and_basement_topology": (
        "Story and basement topology",
        "TBDY 2018 §3.3",
        "Non-empty unique stories, heights > 0, exactly 1 base story",
    ),
}

_REASON_HINTS: tuple[tuple[str, str], ...] = (
    ("MODEL_NOT_LOCKED", "Run analysis in ETABS so the model is locked before auditing."),
    ("MODEL_LOCK_STATUS_MISSING", "Re-capture model lock status from the active ETABS session."),
    ("UNITS_NOT_KN_M_C", "Switch ETABS units to kN-m-C (API code 6) and re-audit."),
    ("UNITS_MISSING", "Provide ETABS present units code (6 for kN-m-C)."),
    ("ANALYSIS_GENERATION_UNPROVEN", "Run a single-session read-only capture to prove analysis generation."),
    ("ANALYSIS_GENERATION_PROOF_INVALID", "Re-run single-session generation proof without changing model files."),
    ("MAT_COMPRESSION_ONLY_LINEAR_UPLIFT", "Replace Compression Only springs with nonlinear static uplift cases or resolve tension."),
    ("MAT_COMPRESSION_ONLY_UPLIFT_UNVERIFIED", "Verify mat joint uplift/reactions or configure nonlinear static cases for Compression Only springs."),
    ("CAPTURE_METADATA_MISSING", "Provide capture_metadata with units, model_locked, and generation proof."),
    ("MISSING_LOAD_PATTERNS", "Define the missing load patterns in ETABS."),
    ("MISSING_LOAD_CASES", "Define and solve the missing load cases in ETABS."),
    ("DEFINED_LOAD_PATTERNS_MISSING", "Capture load patterns via LoadPatterns.GetNameList()."),
    ("DEFINED_CASE_NAMES_MISSING", "Capture load cases via LoadCases.GetNameList()."),
    ("COMBINATION_AUDIT_COVERAGE_UNKNOWN", "Capture complete Load Combination Definitions before auditing."),
    ("COMBINATION_ROWS_MISSING", "Capture Load Combination Definitions table rows."),
    ("INCOMPLETE_COMBO_FAMILIES", "Add missing combinations for the listed design families."),
    ("MISSING_GRAVITY_1_4G_1_6Q", "Add a Linear Add gravity strength combination 1.4G + 1.6Q."),
    ("ORTHOGONAL_RATIO_MISMATCH", "Set orthogonal earthquake combinations to exact 1.00 / 0.30 ratios."),
    ("MAJOR_COEFFICIENT_INVALID", "Use major seismic scale factor 1.0 (or declared overstrength D)."),
    ("INCOMPLETE_FOUR_SIGN_ENVELOPE", "Include all four sign pairs (++, +-, -+, --) for X and Y."),
    ("EZ_COEFFICIENT_MISMATCH", "Set vertical seismic factor Ez = (2/3) * SDS within 1% tolerance."),
    ("NO_ORTHOGONAL_SEISMIC_COMBOS", "Define Linear Add seismic combinations referencing both U1 and U2 spectrum cases."),
    ("NO_GEOMETRY_CAPTURE_TABLES", "Capture frame section summary and assignment tables."),
    ("AREA_MODIFIERS_MISSING", "Capture wall/slab PropArea modifiers or declare pure_frame_no_area_elements=true."),
    ("AREA_MODIFIERS_MALFORMED", "Ensure every area modifier entry has name, valid role, and finite f11..m12 values."),
    ("AREA_TABLE_4_2_MODIFIERS_MISMATCHED", "Assign TBDY Table 4.2 modifiers: wall 0.50/0.25, basement_wall f11=f22=0.80 f12=0.50 m=0.50 (or conservative 0.50/0.25), slab 0.25."),
    ("MASS_SOURCE_SELF_MASS_DOUBLE_COUNT", "Disable element self mass or remove the self-weight load pattern from the default Mass Source to prevent double counting."),
    ("TBDY_4_8_4_1_GAMMA_E_BELOW_0_90", "Use gamma_E = 0.90 when A1, B2, or B3 irregularity is present per TBDY 2018 §4.8.4.1."),
    ("TBDY_4_8_4_1_GAMMA_E_BELOW_0_80", "Use gamma_E >= 0.80 for minimum base-shear scaling per TBDY 2018 §4.8.4.1."),
    ("TBDY_4_8_4_1_GAMMA_E_BELOW_ENGINEER_SELECTION", "Observed gamma_E is below the engineer-selected value for A2/A3/B1 irregularity."),
    ("TBDY_4_8_4_1_GAMMA_E_AMBIGUOUS_A2_A3_B1_ENGINEER_CONFIRMATION_REQUIRED", "Confirm gamma_E (0.90 recommended) when only A2, A3, or B1 irregularity is present."),
    ("TBDY_4_8_4_1_BETA_NOT_APPLIED_TO_DRIFTS", "Apply base-shear scale factor beta (>1) to both forces and story drifts once per TBDY §4.8.4.1."),
    ("TBDY_4_8_4_1_BETA_DOUBLE_APPLIED", "Apply base-shear scale factor beta exactly once; do not double-scale."),
    ("TBDY_4_8_5_TWO_STAGE_BASEMENT_MODAL_SEPARATION_REQUIRED", "Provide separate upper-structure and basement modal participation tables when rigid basement exists."),
    ("TBDY_4_8_2_3_UPPER_MODAL_MASS_BELOW_95_PCT", "Increase upper-structure modal modes until SumUX and SumUY both reach >= 95%."),
    ("TBDY_4_8_5_BASEMENT_MODAL_MASS_BELOW_95_PCT", "Increase basement modal modes until SumUX and SumUY both reach >= 95%."),
    ("TBDY_4_5_10_ECCENTRICITY_PLUS_MINUS_IDENTICAL", "Verify +5% and -5% accidental eccentricity load cases produce distinct responses unless plan symmetry is verified."),
    ("TBDY_4_9_2_PDELTA_AND_BETA_II_DOUBLE_AMPLIFICATION", "Choose either geometric P-Delta analysis or beta_II amplification; do not apply both simultaneously."),
    ("AREA_ASSIGNMENT_MODIFIER_OVERRIDE_MISMATCHED", "Reset area assignment-level modifier overrides so effective stiffness matches Table 4.2."),
    ("AREA_ASSIGNMENT_OVERRIDES_MALFORMED", "Ensure assignment modifier overrides carry unique_name and finite f11..m12 factors."),
    ("AREA_ASSIGNMENT_MODIFIER_TABLE_UNREAD", "Re-read Area Assignments - Property Modifiers; a failed table read is not an empty override table."),
    ("AREA_ASSIGNMENT_OVERRIDE_UNIQUE_ID_MISSING", "Each area assignment modifier override row must carry a unique area object id."),
    ("OCCUPANCY_CLASS_MISSING", "Declare a TBDY Table 4.3 occupancy class before applying live-load mass participation n."),
    ("INVALID_TBDY_TABLE_4_3_N", "Use only TBDY Table 4.3 n values 0.30, 0.60 or 0.80."),
    ("OCCUPANCY_CLASS_MIN_N_DISAGREEMENT", "Occupancy class and explicit n must match TBDY Table 4.3."),
    ("COUPLING_BEAM_MODIFIER_NOT_0_15", "Set coupling-beam I2/I3 cracked section modifiers to 0.15 per TBDY Table 4.2."),
    ("MIXED_REGULAR_AND_COUPLING_BEAM_SECTION", "Assign distinct frame sections to regular beams (0.35) and coupling beams (0.15)."),
    ("COUPLING_BEAM_ROLE_UNDECLARED", "Declare whether wall-to-wall beams are ordinary beams (0.35) or coupled-wall coupling beams (0.15)."),
    ("COUPLING_BEAM_ROLE_INVALID", "Use coupling-beam role none or present."),
    ("COUPLING_BEAM_ROLE_CONFLICT", "Role none cannot be combined with explicit coupling-beam identities."),
    ("COUPLING_BEAM_IDENTITIES_MISSING", "Role present requires explicit coupling-beam unique IDs or section names."),
    ("MODIFIERS_INCOMPLETE_OR_MISMATCHED", "Set column I2/I3=0.70, beam I2/I3=0.35, coupling=0.15, and steel=1.00."),
    ("MODAL_PARTICIPATION_MISSING", "Capture Modal Participating Mass Ratios table from a solved modal case."),
    ("MODAL_PARTICIPATION_INVALID", "Verify cumulative SumUX/SumUY ratios are finite in [0, 1] (or [0, 100] with %)."),
    ("TBDY_4_8_2_3_MODAL_MASS_BELOW_95_PCT", "Increase modal modes until cumulative SumUX and SumUY both reach >= 95%."),
    ("SPECTRUM_DEFINITIONS_MISSING", "Capture Load Case Definitions - Response Spectrum."),
    ("SPECTRUM_U1_MISSING", "Define a response spectrum case along global U1."),
    ("SPECTRUM_U2_MISSING", "Define a response spectrum case along global U2."),
    ("SPECTRUM_AXIS_MISMATCH", "Align response spectrum load directions to U1 (X), U2 (Y), and U3 (Z)."),
    ("TBDY_4_5_10_2_ECCENTRICITY_MISSING", "Specify accidental eccentricity ratio >= 0.05 in response spectrum cases."),
    ("TBDY_4_5_10_2_ECCENTRICITY_BELOW_5_PCT", "Set accidental eccentricity ratio to at least 0.05 (5%)."),
    ("SPECTRUM_CURVE_POINTS_MISSING", "Capture response spectrum function curve points (T, Sa)."),
    ("SPECTRUM_CURVE_DEGENERATE_FLAT", "Verify spectrum function values are non-flat and properly defined in ETABS."),
    ("SPECTRUM_CURVE_INSUFFICIENT_POINTS", "Define at least 3 period/acceleration points in the spectrum function."),
    ("SPECTRUM_CURVE_SDS_MISMATCH", "Reconcile peak elastic spectrum Sa against declared SDS (within 5%)."),
    ("SPECTRUM_CURVE_INVALID_VALUES", "Ensure all spectrum curve (T, Sa) entries are finite non-negative numbers."),
    ("BETA_SCALING_PENDING_V08", "Compute and record TBDY §4.8.4.1 base-shear scaling beta factors (V08)."),
    ("MASS_SOURCE_MISSING", "Capture Mass Source Definition table from ETABS."),
    ("MASS_SOURCE_DEFAULT_AMBIGUOUS", "Mark exactly one default Mass Source in ETABS."),
    ("MASS_SOURCE_DEAD_FACTOR_MISSING", "Include self-weight / dead load with factor 1.0 in the default Mass Source."),
    ("MASS_SOURCE_DEAD_FACTOR_INVALID", "Set dead load multiplier to exactly 1.0 in the default Mass Source."),
    ("MASS_SOURCE_LIVE_FACTOR_MISSING", "Include live load with factor >= n (TBDY Table 4.3) in the default Mass Source."),
    ("TBDY_4_5_9_MASS_LIVE_FACTOR_BELOW_MIN", "Increase live load mass participation factor to >= n (e.g. 0.30)."),
    ("WEIGHT_MUST_EXCLUDE_LIVE", "Exclude live load from the gravity weight combination used for seismic checks."),
    ("STORY_TOPOLOGY_MISSING", "Capture Story Definitions and Tower and Base Story Definitions tables."),
    ("STORY_LIST_EMPTY", "Define at least one story above the base level in ETABS."),
    ("STORY_NAME_DUPLICATE", "Ensure all story names are unique."),
    ("STORY_HEIGHT_INVALID", "Ensure all non-base story heights are finite positive values."),
    ("BASE_STORY_COUNT_INVALID", "Ensure exactly one base story is defined in Tower and Base Story Definitions."),
)


def _fmt_num(val: Any, digits: int = 3) -> str:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return "—"
    return f"{float(val):.{digits}f}"


def _format_measured(check_id: str, details: Mapping[str, Any]) -> str:
    if check_id == "lock_units_generation":
        parts = [
            f"units={details.get('units') if details.get('units') is not None else '—'}",
            f"locked={details.get('model_locked') if details.get('model_locked') is not None else '—'}",
            f"gen_proven={details.get('analysis_generation_proven') if details.get('analysis_generation_proven') is not None else '—'}",
        ]
        if details.get("mat_compression_only_linear_uplift") is True:
            parts.append("uplift=TRUE")
        elif isinstance(details.get("mat_area_springs"), Mapping):
            sp = details["mat_area_springs"]
            if sp.get("has_compression_only_springs") is True:
                parts.append(f"comp_only_springs=True(checked={sp.get('uplift_checked')})")
        return ", ".join(parts)
    if check_id == "load_patterns_and_cases":
        req_p = len(details.get("required_patterns") or ())
        req_c = len(details.get("required_cases") or ())
        miss_p = len(details.get("missing_patterns") or ())
        miss_c = len(details.get("missing_cases") or ())
        return f"patterns={req_p - miss_p}/{req_p}, cases={req_c - miss_c}/{req_c}"
    if check_id == "combination_book":
        inc = len(details.get("incomplete_families") or ())
        unassigned = details.get("unassigned_count")
        txt = f"incomplete={inc}, unassigned={unassigned if unassigned is not None else '—'}"
        c100 = details.get("coefficient_100_30_audit")
        if isinstance(c100, Mapping):
            txt += f", 100/30={c100.get('exact_100_30_count')}/{c100.get('evaluated_seismic_combos')}"
        dump = details.get("two_stage_coefficient_audits") or (
            [c100] if isinstance(c100, Mapping) else []
        )
        opened = []
        for item in dump:
            if not isinstance(item, Mapping):
                continue
            for row in (item.get("flattened_seismic_combos") or [])[:2]:
                if isinstance(row, Mapping):
                    opened.append(
                        f"{row.get('combination')}:{row.get('opened_x')}={row.get('coefficient_x')},"
                        f"{row.get('opened_y')}={row.get('coefficient_y')}"
                    )
        if opened:
            txt += ", dump=[" + "; ".join(opened[:4]) + "]"
        return txt
    if check_id == "combination_coefficients":
        ortho = details.get("orthogonal_audit") if isinstance(details.get("orthogonal_audit"), Mapping) else {}
        g_ok = details.get("gravity_1_4g_1_6q_present")
        ev = ortho.get("evaluated_seismic_combos", 0)
        ex = ortho.get("exact_100_30_count", 0)
        sc = len(ortho.get("scale_mismatches") or ())
        ez = len(ortho.get("ez_mismatches") or ())
        opened = []
        for row in (details.get("flattened_seismic_combos") or [])[:4]:
            if isinstance(row, Mapping):
                opened.append(
                    f"{row.get('combination')}:{row.get('opened_x')}={row.get('coefficient_x')},"
                    f"{row.get('opened_y')}={row.get('coefficient_y')}"
                )
        dump = f", dump=[{'; '.join(opened)}]" if opened else ""
        return f"1.4G+1.6Q={g_ok}, 100/30={ex}/{ev}, scale_err={sc}, ez_err={ez}{dump}"
    if check_id == "cracked_section_modifiers":
        parts = [
            f"col_0.70={details.get('all_columns_match_0_70')}",
            f"beam_0.35={details.get('all_beams_match_0_35')}",
        ]
        cb_cnt = details.get("coupling_beam_section_count")
        if cb_cnt:
            parts.append(f"cb_0.15={details.get('all_coupling_beams_match_0_15')}({cb_cnt})")
        if details.get("coupling_beam_role"):
            parts.append(f"cb_role={details.get('coupling_beam_role')}")
        w2w = details.get("wall_to_wall_beam_count")
        if w2w:
            parts.append(f"wall_to_wall={w2w}")
        if details.get("wall_slab_modifiers_audited") is True:
            checked = details.get("area_properties_checked")
            mismatched = details.get("mismatched_area_properties")
            if (
                details.get("all_area_properties_match_table_4_2") is False
                and isinstance(mismatched, Sequence)
                and not isinstance(mismatched, (str, bytes))
                and len(mismatched) > 0
            ):
                names = [
                    str(m.get("name") or "?")
                    for m in mismatched
                    if isinstance(m, Mapping)
                ]
                shown = ", ".join(names[:3]) + (f" +{len(names) - 3}" if len(names) > 3 else "")
                parts.append(f"area_ok=False({len(mismatched)}/{checked}: {shown})")
            else:
                parts.append(f"area_ok={details.get('all_area_properties_match_table_4_2')}({checked})")
        ov_cnt = details.get("area_assignment_overrides_checked")
        if ov_cnt:
            parts.append(f"overrides={ov_cnt}")
        return ", ".join(parts)
    if check_id == "modal_mass_participation":
        by_case = details.get("by_case") if isinstance(details.get("by_case"), Mapping) else None
        if by_case:
            parts = []
            for case_name, raw in by_case.items():
                pair = raw if isinstance(raw, Mapping) else {}
                parts.append(
                    f"{case_name}:SumUX={_fmt_num(pair.get('ux_cumulative'), 4)},"
                    f"SumUY={_fmt_num(pair.get('uy_cumulative'), 4)}"
                )
            return "; ".join(parts)
        ux = _fmt_num(details.get("ux_cumulative"), 4)
        uy = _fmt_num(details.get("uy_cumulative"), 4)
        suffix = " (from %)" if details.get("normalized_from_percent") else ""
        return f"SumUX={ux}, SumUY={uy}{suffix}"
    if check_id == "spectrum_axis_and_scaling":
        ecc_map = details.get("eccen_ratio_by_case") if isinstance(details.get("eccen_ratio_by_case"), Mapping) else {}
        ecc_txt = "/".join(f"{k}:{v:g}" for k, v in sorted(ecc_map.items())) if ecc_map else "—"
        beta_ok = details.get("beta_scaling_recorded")
        curves = details.get("spectrum_curves") if isinstance(details.get("spectrum_curves"), Mapping) else {}
        curve_txt = f", curves={len(curves)}" if curves else ""
        gamma = details.get("governing_gamma_e")
        ge = details.get("gamma_e_audit") if isinstance(details.get("gamma_e_audit"), Mapping) else {}
        if gamma is None and ge:
            gamma = ge.get("observed_gamma_e") or ge.get("required_gamma_e")
        try:
            gamma_txt = f", gamma_E={float(gamma):g}" if gamma is not None else ""
        except (TypeError, ValueError):
            gamma_txt = f", gamma_E={gamma}" if gamma is not None else ""
        beta_txt = f"beta={beta_ok}"
        if details.get("beta_x") is not None or details.get("beta_y") is not None:
            beta_txt = f"beta_x={details.get('beta_x')}, beta_y={details.get('beta_y')}"
        return f"ecc=[{ecc_txt}], {beta_txt}{curve_txt}{gamma_txt}"
    if check_id == "mass_source_and_weight":
        live_map = details.get("live_pattern_factors") if isinstance(details.get("live_pattern_factors"), Mapping) else {}
        live_txt = ",".join(f"{k}={_fmt_num(v, 2)}" for k, v in sorted(live_map.items())) if live_map else "—"
        return (
            f"dead={_fmt_num(details.get('dead_factor'), 2)}, "
            f"live={_fmt_num(details.get('live_factor'), 2)}, "
            f"patterns=[{live_txt}], "
            f"weight_incl_live={details.get('weight_includes_live')}"
        )
    if check_id == "story_and_basement_topology":
        return f"stories={details.get('story_count', '—')}, base={details.get('base_story') or '—'}"
    return "—"


def _remediation_hint(status: str, reasons: Sequence[str]) -> str:
    if status == "PASS":
        return "Within TBDY reference range."
    hints: list[str] = []
    for reason in reasons:
        for prefix, hint in _REASON_HINTS:
            if reason == prefix or reason.startswith(prefix + ":") or prefix in reason:
                if hint not in hints:
                    hints.append(hint)
                break
    if hints:
        return " ".join(hints)
    if reasons:
        return "Review reason codes and correct the ETABS model before re-running audit-model."
    return "Provide missing pre-flight input and re-run audit-model."


def _combination_book_zero_denom_status(details: Mapping[str, Any]) -> tuple[str, str] | None:
    if not isinstance(details, Mapping):
        return None
    c100 = details.get("coefficient_100_30_audit")
    two_stage = details.get("two_stage_coefficient_audits")
    if isinstance(c100, Mapping):
        st = str(c100.get("status") or "").strip().upper()
        ev = c100.get("evaluated_seismic_combos")
        if st == "NO_ORTHOGONAL_SEISMIC_COMBOS":
            return ("FAIL", "NO_ORTHOGONAL_SEISMIC_COMBOS")
        if isinstance(ev, int) and not isinstance(ev, bool) and ev <= 0:
            return ("HOLD_ZERO_DENOMINATOR", "COMBINATION_100_30_ZERO_DENOMINATOR")
    if isinstance(two_stage, Sequence) and not isinstance(two_stage, (str, bytes)) and len(two_stage) > 0:
        any_no_ortho = False
        has_ev = False
        total_ev = 0
        for item in two_stage:
            if not isinstance(item, Mapping):
                continue
            st = str(item.get("status") or "").strip().upper()
            if st == "NO_ORTHOGONAL_SEISMIC_COMBOS":
                any_no_ortho = True
            ev = item.get("evaluated_seismic_combos")
            if isinstance(ev, int) and not isinstance(ev, bool):
                has_ev = True
                total_ev += ev
        if any_no_ortho:
            return ("FAIL", "NO_ORTHOGONAL_SEISMIC_COMBOS")
        if has_ev and total_ev <= 0:
            return ("HOLD_ZERO_DENOMINATOR", "COMBINATION_100_30_ZERO_DENOMINATOR")
    return None


def build_diagnostic_panel(checks_or_audit: Sequence[Mapping[str, Any]] | Mapping[str, Any]) -> list[dict[str, Any]]:
    """Build a structured biomarker diagnostic panel from checks or an audit payload."""
    if isinstance(checks_or_audit, Mapping):
        raw_checks = checks_or_audit.get("checks") or ()
    else:
        raw_checks = checks_or_audit
    panel: list[dict[str, Any]] = []
    for check in raw_checks:
        if not isinstance(check, Mapping):
            continue
        cid = str(check.get("id") or "")
        status = str(check.get("status") or "HOLD")
        reasons = [str(r) for r in (check.get("reasons") or ()) if r is not None]
        details = check.get("details") if isinstance(check.get("details"), Mapping) else {}
        if cid == "combination_book" and status.strip().upper() == "PASS":
            downgrade = _combination_book_zero_denom_status(details)
            if downgrade is not None:
                status, reason_code = downgrade
                if reason_code not in reasons:
                    reasons.append(reason_code)
        biomarker, clause, ref_range = _CHECK_META.get(
            cid,
            (cid or "Unknown Check", "TBDY 2018", "—"),
        )
        panel.append({
            "check_id": cid,
            "biomarker": biomarker,
            "tbdy_clause": clause,
            "measured_value": _format_measured(cid, details),
            "reference_range": ref_range,
            "status": status,
            "reasons": reasons,
            "remediation_hint": _remediation_hint(status, reasons),
        })
    return panel
