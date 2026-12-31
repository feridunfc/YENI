"""Read-only ETABS Safe Model Remediation Planner (Phase R1 MVP).

Produces a deterministic, SHA-256-sealed dry-run remediation plan from an
existing preflight audit, optional engineer-verified project basis, and
optional engineer summary. Never connects to ETABS, never mutates any .EDB
file, and never creates a second engineering solver.

Strict boundaries:
- Original .EDB is strictly read-only; all Phase 1 actions target an explicit
  Save-As copy only (no in-place mutation).
- Area assignment override deletion (``AreaObj.DeleteModifiers``) is ALWAYS
  unchecked by default and requires explicit engineer opt-in.
- Phase 2 engineer-decision items (WGHT <-> Mass Source alignment, Auto Seismic
  TSC 2018 + V08, single-application beta scaling, conditional modal/combo
  additions) are surfaced transparently as read-only advisories and are NOT
  enabled in Phase 1 MVP execution.
- Physical/code failures (C07-C12 and V-card holds) are separated into an
  explicit "NOT closed by model remediation" section so the UI never creates
  misleading expectations.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from typing import Any

from .canonical import digest
from .engineering.project_basis import verify_project_basis_record

REMEDIATION_PLAN_SCHEMA = "tbdy.next.etabs-remediation-plan.v1"
REMEDIATION_DIFF_SCHEMA = "tbdy.next.etabs-remediation-before-after-diff.v1"

ALLOWED_MASS_ALIGNMENT_DIRECTIONS = frozenset({
    "align_wght_to_basis",
    "align_mass_source_to_basis",
    "align_both_to_basis",
})

_ROLE_DEFAULT_MULTIPLIER: dict[str, float | None] = {
    "dead": 1.0,
    "super_dead": 1.0,
    "wall_dead": 1.0,
    "equipment_full_mass": 1.0,
    "roof_live_excluded": 0.0,
    "snow": 0.0,
    "seismic": 0.0,
    "other": 0.0,
    "live": None,  # resolves to project_basis n_live (TBDY Table 4.3)
}

MVP_PHASE1_ACTION_IDS = frozenset({
    "table_4_2_area_modifiers",
    "table_4_2_frame_modifiers",
    "clear_area_assignment_overrides",
    "spectrum_eccentricity_005",
    "standard_section_cuts",
})

PHASE2_ONLY_ACTION_IDS = frozenset({
    "wght_mass_source_alignment",
    "equivalent_static_auto_seismic_v08",
    "beta_scaling_single_application",
    "modal_max_modes_increase",
    "missing_combination_families",
})

_TBDY_TABLE_4_2_FRAME_TARGETS: dict[str, dict[str, float]] = {
    "column": {"I22": 0.70, "I33": 0.70},
    "beam": {"I22": 0.35, "I33": 0.35},
    "coupling_beam": {"I22": 0.15, "I33": 0.15},
}


def _m(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _seq(value: Any) -> list[Any]:
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return list(value)
    return []


def _extract_audit(report_or_audit: Mapping[str, Any]) -> Mapping[str, Any]:
    src = _m(report_or_audit)
    if src.get("checks") and src.get("gate_decision"):
        return src
    pma = src.get("preflight_model_audit")
    if isinstance(pma, Mapping) and pma.get("checks"):
        return pma
    recon = src.get("analysis_setup_reconciliation")
    if isinstance(recon, Mapping) and isinstance(recon.get("preflight_model_audit"), Mapping):
        return recon["preflight_model_audit"]
    return {}


def _checks_by_id(audit: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for chk in _seq(audit.get("checks")):
        if isinstance(chk, Mapping) and chk.get("id"):
            out[str(chk["id"])] = chk
    return out


def _extract_frame_modifier_targets(cracked_details: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Collect frame property modifier mismatches (columns, beams, coupling beams) if reported."""
    targets: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for list_key, default_role in (
        ("mismatched_frame_properties", "frame"),
        ("mismatched_column_properties", "column"),
        ("mismatched_beam_properties", "beam"),
        ("mismatched_coupling_beam_properties", "coupling_beam"),
    ):
        for item in _seq(cracked_details.get(list_key)):
            if not isinstance(item, Mapping):
                continue
            name = str(item.get("name") or item.get("section") or "").strip()
            if not name:
                continue
            role = str(item.get("role") or default_role).strip().lower()
            exp_raw = _m(item.get("expected"))
            if not exp_raw and role in _TBDY_TABLE_4_2_FRAME_TARGETS:
                exp_raw = _TBDY_TABLE_4_2_FRAME_TARGETS[role]
            i22 = exp_raw.get("I22", exp_raw.get("i22"))
            i33 = exp_raw.get("I33", exp_raw.get("i33"))
            if i22 is None and i33 is None:
                continue
            key = (name, role)
            if key in seen:
                continue
            seen.add(key)
            targets.append({
                "name": name,
                "role": role,
                "observed": dict(_m(item.get("observed"))),
                "expected": {
                    "I22": float(i22 if i22 is not None else i33),
                    "I33": float(i33 if i33 is not None else i22),
                },
                "mismatched_keys": [str(k) for k in _seq(item.get("mismatched_keys"))],
                "preserves_indices": [0, 1, 2, 3, 6, 7],
            })
    return targets


def _build_basis_confirmation(
    report_or_audit: Mapping[str, Any],
    checks: Mapping[str, Mapping[str, Any]],
    project_basis: Mapping[str, Any] | None,
) -> dict[str, Any]:
    pb = _m(project_basis)
    pp = _m(pb.get("project_parameters"))
    verified = False
    verify_error: str | None = None
    if pb:
        try:
            verify_project_basis_record(pb)
            verified = True
        except (ValueError, TypeError) as exc:
            verified = False
            verify_error = str(exc)
    dd_val = str(pp.get("DD") or "").strip().upper() or None
    lpr = dict(_m(pp.get("load_pattern_roles")))
    pending: list[dict[str, Any]] = []

    if not verified:
        pending.append({
            "code": "PROJECT_BASIS_UNCONFIRMED",
            "severity": "HOLD",
            "reason": verify_error or "NOT_SEALED",
            "message": "Project seismic basis has not been explicitly confirmed and sealed by the engineer in the UI.",
        })
    if not dd_val:
        pending.append({
            "code": "DD_LEVEL_UNCONFIRMED",
            "severity": "HOLD",
            "message": "Design ground motion level (DD-2 for new TBDY 2018 DGT RC buildings) is not yet sealed.",
        })
    missing_spec = [k for k in ("Ss", "S1", "SDS", "SD1", "TL") if pp.get(k) is None]
    if missing_spec:
        pending.append({
            "code": "SPECTRUM_BASIS_FIELDS_MISSING",
            "severity": "INFO",
            "fields": missing_spec,
            "message": f"Missing AFAD/TBDY spectrum fields for Phase 2 Auto Seismic: {', '.join(missing_spec)}.",
        })

    # Surface mismatched mass-source/WGHT load patterns lacking explicit engineer role declaration
    ms_chk = _m(checks.get("mass_source_and_weight"))
    lp_chk = _m(checks.get("load_patterns_and_cases"))
    for chk in (ms_chk, lp_chk):
        det = _m(chk.get("details"))
        for mm in _seq(det.get("weight_combo_mass_source_mismatches")):
            if not isinstance(mm, Mapping):
                continue
            for pname, pspec in _m(mm.get("mismatched_patterns")).items():
                if pname not in lpr:
                    ps = _m(pspec)
                    pending.append({
                        "code": f"LOAD_PATTERN_ROLE_UNCONFIRMED:{pname}",
                        "severity": "ENGINEER_DECISION_REQUIRED",
                        "pattern": str(pname),
                        "combo_sf": ps.get("combo_sf"),
                        "mass_source_multiplier": ps.get("mass_source_multiplier"),
                        "message": (
                            f"Load pattern '{pname}' differs between WGHT ({ps.get('combo_sf')}) and "
                            f"Mass Source ({ps.get('mass_source_multiplier')}); confirm its role "
                            "(e.g. dead=1.0, live=n, or equipment_full_mass=1.0)."
                        ),
                    })

    return {
        "basis_status": str(pb.get("basis_status") or "UNVERIFIED_HINTS_ONLY"),
        "verified": verified,
        "verified_by": str(pb.get("verified_by") or "") or None,
        "result_sha256": str(pb.get("result_sha256") or "") or None,
        "scope_policy": "TBDY_2018_DGT_NEW_RC_BYS_GE_2",
        "dd_level": dd_val or "HOLD_DD_UNDECLARED",
        "site_class": pp.get("site_class"),
        "bks": pp.get("BKS"),
        "i_factor": pp.get("I"),
        "dts": pp.get("DTS"),
        "bys": pp.get("BYS"),
        "n_live": pp.get("n_live"),
        "occupancy_class": pp.get("occupancy_class"),
        "tl_s": pp.get("TL"),
        "load_pattern_roles": lpr,
        "pending_confirmations": pending,
    }


def _build_unchanged_physical_failures(summary: Mapping[str, Any] | None) -> dict[str, Any]:
    s = _m(summary)
    controls = _m(s.get("controls"))
    if not controls:
        # Support production build_engineer_summary shape (formal_report_sections.executive_control_gates)
        # as well as legacy control_rows shapes.
        frs = _m(s.get("formal_report_sections"))
        rows_raw = (
            _seq(frs.get("executive_control_gates"))
            or _seq(s.get("control_rows"))
            or _seq(_m(s.get("formal_summary")).get("control_rows"))
        )
        if rows_raw:
            controls = {
                str(r.get("code") or r.get("id") or ""): r
                for r in rows_raw
                if isinstance(r, Mapping) and (r.get("code") or r.get("id"))
            }

    items: list[dict[str, Any]] = []
    for cid in ("C07", "C08", "C09", "C10", "C11", "C12"):
        row = _m(controls.get(cid))
        if not row:
            continue
        status = str(row.get("status") or row.get("verdict") or "UNKNOWN")
        exc = row.get("exceedances")
        if exc is None:
            exc = row.get("failed")
        holds = row.get("held")
        if holds is None:
            holds = row.get("holds")
        note = str(
            row.get("note_en")
            or row.get("note")
            or row.get("summary")
            or row.get("detail")
            or ""
        )
        items.append({
            "control_id": cid,
            "label": str(row.get("control_en") or row.get("label") or row.get("title") or cid),
            "status": status,
            "exceedances": exc,
            "holds": holds,
            "note": note,
            "closed_by_model_remediation": False,
        })

    # Fallback when caller only passed a full report (not pre-built engineer_summary)
    if not items and isinstance(s.get("building_design"), Mapping):
        bd = s["building_design"]
        col_sum = _m(bd.get("column_summary"))
        beam_sum = _m(bd.get("beam_summary"))
        if col_sum:
            items.append({
                "control_id": "C07",
                "label": "Columns",
                "status": "SUMMARY_FROM_REPORT",
                "exceedances": col_sum.get("failed"),
                "holds": col_sum.get("hold"),
                "note": "Column PMM, shear, detailing, foundation continuity, and beam-cascade items.",
                "closed_by_model_remediation": False,
            })
        if beam_sum:
            items.append({
                "control_id": "C08",
                "label": "Beams",
                "status": "SUMMARY_FROM_REPORT",
                "exceedances": beam_sum.get("failed"),
                "holds": beam_sum.get("hold"),
                "note": "Beam ULS, SLS deflection, and GAP-018 spectral review items.",
                "closed_by_model_remediation": False,
            })

    return {
        "disclaimer": (
            "Model-hygiene remediation on a Save-As copy NEVER closes physical member failures "
            "(C07-C12: PMM, shear, detailing, foundation continuity, beam cascades, slab/wall/mat holds). "
            "After re-analysis on a modified copy, numerical demands may shift and MUST be re-evaluated "
            "through a fresh sealed run."
        ),
        "items": items,
        "count": len(items),
    }


def build_remediation_plan(
    report_or_audit: Mapping[str, Any],
    *,
    project_basis: Mapping[str, Any] | None = None,
    summary: Mapping[str, Any] | None = None,
    model_name: str | None = None,
    run_id: str | None = None,
    auto_seismic_specs: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build a deterministic, read-only Phase R1 remediation plan + dry-run diff."""
    src = _m(report_or_audit)
    audit = _extract_audit(src)
    checks = _checks_by_id(audit)
    eff_model_name = (
        model_name
        or str(src.get("model_name") or src.get("model") or _m(audit.get("source")).get("model_name") or "")
        or None
    )
    eff_run_id = run_id or str(src.get("run_id") or "") or None
    eff_basis = project_basis if project_basis is not None else (
        src.get("project_basis") if isinstance(src.get("project_basis"), Mapping) else None
    )
    eff_summary = summary if summary is not None else src

    # --- 1. Inspect cracked_section_modifiers ---
    cracked_chk = _m(checks.get("cracked_section_modifiers"))
    cracked_det = _m(cracked_chk.get("details"))
    area_mismatches_raw = _seq(cracked_det.get("mismatched_area_properties"))
    area_overrides_raw = _seq(cracked_det.get("mismatched_area_assignment_overrides"))
    override_sections = {
        str(ov.get("section") or "").strip()
        for ov in area_overrides_raw
        if isinstance(ov, Mapping) and str(ov.get("section") or "").strip()
    }

    area_targets: list[dict[str, Any]] = []
    for item in area_mismatches_raw:
        if not isinstance(item, Mapping):
            continue
        nm = str(item.get("name") or "").strip()
        exp = _m(item.get("expected"))
        if not nm or not exp:
            continue
        area_targets.append({
            "name": nm,
            "role": str(item.get("role") or "area"),
            "observed": dict(_m(item.get("observed"))),
            "expected": {k: float(exp[k]) for k in ("f11", "f22", "f12", "m11", "m22", "m12") if k in exp},
            "mismatched_keys": [str(k) for k in _seq(item.get("mismatched_keys"))],
            "has_conflicting_assignment_override": nm in override_sections,
            "preserves_indices": [6, 7, 8, 9],
        })

    override_targets: list[dict[str, Any]] = []
    for ov in area_overrides_raw:
        if not isinstance(ov, Mapping):
            continue
        uid = str(ov.get("unique_name") or "").strip()
        if not uid:
            continue
        override_targets.append({
            "unique_name": uid,
            "section": str(ov.get("section") or "") or None,
            "role": str(ov.get("role") or "area"),
            "effective": dict(_m(ov.get("effective"))),
            "expected": dict(_m(ov.get("expected"))),
            "mismatched_keys": [str(k) for k in _seq(ov.get("mismatched_keys"))],
        })

    frame_targets = _extract_frame_modifier_targets(cracked_det)

    # --- 2. Inspect spectrum_axis_and_scaling ---
    spec_chk = _m(checks.get("spectrum_axis_and_scaling"))
    spec_det = _m(spec_chk.get("details"))
    eccen_cases = [
        str(c).strip()
        for c in _seq(spec_det.get("eccentricity_below_5_pct"))
        if str(c).strip()
    ]
    eccen_targets = [
        {"case": cname, "before": "< 0.05", "after": 0.05}
        for cname in dict.fromkeys(eccen_cases)
    ]

    # --- 3. Assemble Phase 1 MVP actions ---
    area_blocked_by_ov = any(t["has_conflicting_assignment_override"] for t in area_targets)
    mvp_actions: list[dict[str, Any]] = [
        {
            "id": "table_4_2_area_modifiers",
            "title": "TBDY Table 4.2 Area Property Modifiers (Walls / Slabs)",
            "phase": "MVP_PHASE_1",
            "g1_check_id": "cracked_section_modifiers",
            "target_api": "PropArea.SetModifiers (10-element; preserves shear/mass/weight [6..9])",
            "eligible": bool(area_targets),
            "default_selected": bool(area_targets) and not area_blocked_by_ov,
            "requires_explicit_opt_in": area_blocked_by_ov,
            "blocked_by_overrides": area_blocked_by_ov,
            "target_count": len(area_targets),
            "targets": area_targets,
            "expected_effect": (
                f"Updates {len(area_targets)} area section property modifier set(s) on Save-As copy to TBDY Table 4.2."
                if area_targets
                else "No mismatched area property modifiers detected in preflight audit."
            ),
            "safety_note": (
                "Blocked on sections with active element-level assignment overrides unless "
                "'clear_area_assignment_overrides' is explicitly opted in (prevents Prop x Obj double-multiplication)."
                if area_blocked_by_ov
                else "Preserves indices [6..9] (v13, v23, mass, weight) untouched."
            ),
        },
        {
            "id": "table_4_2_frame_modifiers",
            "title": "TBDY Table 4.2 Frame Property Modifiers (Columns / Beams)",
            "phase": "MVP_PHASE_1",
            "g1_check_id": "cracked_section_modifiers",
            "target_api": "PropFrame.SetModifiers (8-element; preserves A, As2, As3, J, M, W)",
            "eligible": bool(frame_targets),
            "default_selected": bool(frame_targets),
            "requires_explicit_opt_in": False,
            "blocked_by_overrides": False,
            "target_count": len(frame_targets),
            "targets": frame_targets,
            "expected_effect": (
                f"Updates {len(frame_targets)} frame section property modifier set(s) on Save-As copy to TBDY Table 4.2."
                if frame_targets
                else "No mismatched frame property modifiers detected in preflight audit."
            ),
            "safety_note": "Modifies flexural inertia indices [4, 5] (I22, I33) only; preserves Mass/Weight [6, 7].",
        },
        {
            "id": "clear_area_assignment_overrides",
            "title": "Clear Conflicting Area Element Assignment Overrides (Opt-In Only)",
            "phase": "MVP_PHASE_1",
            "g1_check_id": "cracked_section_modifiers",
            "target_api": "AreaObj.DeleteModifiers(unique_name)",
            "eligible": bool(override_targets),
            "default_selected": False,
            "requires_explicit_opt_in": True,
            "blocked_by_overrides": False,
            "target_count": len(override_targets),
            "targets": override_targets,
            "expected_effect": (
                f"Clears {len(override_targets)} element-level area modifier override(s) on Save-As copy "
                "so effective stiffness equals PropArea Table 4.2."
                if override_targets
                else "No mismatched area element assignment overrides detected."
            ),
            "safety_note": (
                "NEVER selected automatically. Engineer must review each affected UniqueName and "
                "explicitly opt in before clearing element-level overrides."
            ),
        },
        {
            "id": "spectrum_eccentricity_005",
            "title": "Response Spectrum Accidental Eccentricity e = 0.05 (TBDY §4.5.10.2)",
            "phase": "MVP_PHASE_1",
            "g1_check_id": "spectrum_axis_and_scaling",
            "target_api": "LoadCases.ResponseSpectrum.SetEccentricity(case, 0.05)",
            "eligible": bool(eccen_targets),
            "default_selected": bool(eccen_targets),
            "requires_explicit_opt_in": False,
            "blocked_by_overrides": False,
            "target_count": len(eccen_targets),
            "targets": eccen_targets,
            "expected_effect": (
                f"Sets eccentricity to 0.05 on {len(eccen_targets)} response spectrum case(s) on Save-As copy."
                if eccen_targets
                else "All audited response spectrum cases already satisfy e >= 0.05."
            ),
            "safety_note": "Uses exact profile/model response spectrum case names (supports 2-case and 4-case two-stage models).",
        },
        {
            "id": "standard_section_cuts",
            "title": "Standard Quadrilateral Section Cuts (Preserve Existing Cuts)",
            "phase": "MVP_PHASE_1",
            "g1_check_id": None,
            "target_api": "DatabaseTables.SetTableForEditingArray + ApplyEditedTables ('Section Cut Definitions')",
            "eligible": True,
            "default_selected": False,
            "requires_explicit_opt_in": True,
            "blocked_by_overrides": False,
            "target_count": 0,
            "targets": [],
            "expected_effect": (
                "Merges standard superstructure wall and per-story section cuts on Save-As copy while "
                "preserving all existing cuts. Does NOT close G1 preflight gates."
            ),
            "safety_note": "Fail-closed on ApplyEditedTables fatal/error counts; calls CancelTableEditing on any failure.",
        },
    ]

    # --- 4. Assemble Phase 2 Engineer-Decision Actions (explicit opt-in & verified basis required) ---
    basis_confirmation = _build_basis_confirmation(src, checks, eff_basis)
    pp = _m(_m(eff_basis).get("project_parameters"))
    lpr = dict(_m(pp.get("load_pattern_roles")))
    n_live_val = pp.get("n_live")
    phase2_decisions: list[dict[str, Any]] = []

    # 4a. WGHT <-> Mass Source alignment (e.g. B-BLOK LC_DDL=1.0, n=0.6 vs 0.3)
    weight_mismatches: list[dict[str, Any]] = []
    for cid in ("load_patterns_and_cases", "mass_source_and_weight"):
        chk = _m(checks.get(cid))
        det = _m(chk.get("details"))
        for mm in _seq(det.get("weight_combo_mass_source_mismatches")):
            if isinstance(mm, Mapping):
                weight_mismatches.append(dict(mm))
    ms_chk = _m(checks.get("mass_source_and_weight"))
    ms_det = _m(ms_chk.get("details"))
    lp_det = _m(_m(checks.get("load_patterns_and_cases")).get("details"))
    ms_reasons = set(_seq(ms_chk.get("reasons")))
    lp_reasons = set(_seq(_m(checks.get("load_patterns_and_cases")).get("reasons")))

    # Collect existing Mass Source multipliers from audit/snapshot so we NEVER drop existing dead/super-dead patterns!
    existing_ms_multipliers: dict[str, float] = {}
    for cand in (
        ms_det.get("multipliers"),
        lp_det.get("mass_source_multipliers"),
        _m(_m(src.get("preflight_inputs")).get("mass_source")).get("multipliers"),
        _m(_m(_m(src.get("source_snapshot")).get("preflight_inputs")).get("mass_source")).get("multipliers"),
    ):
        if isinstance(cand, Mapping) and cand:
            for k, v in cand.items():
                if not isinstance(v, bool) and isinstance(v, (int, float)):
                    existing_ms_multipliers[str(k).strip()] = float(v)
            if existing_ms_multipliers:
                break

    if (
        weight_mismatches
        or "TBDY_4_5_9_WEIGHT_COMBO_MASS_SOURCE_MISMATCH" in (ms_reasons | lp_reasons)
        or "MASS_SOURCE_LIVE_FACTOR_MISMATCH" in ms_reasons
    ):
        missing_w: list[str] = []
        if not basis_confirmation["verified"]:
            missing_w.append("ENGINEER_VERIFIED_PROJECT_BASIS_REQUIRED")
        proposed_multipliers: dict[str, float] = dict(existing_ms_multipliers)
        mismatched_pattern_names: set[str] = set()
        for mm in weight_mismatches:
            for pname in _m(mm.get("mismatched_patterns")).keys():
                mismatched_pattern_names.add(str(pname))
        for pname in sorted(mismatched_pattern_names):
            if pname not in lpr:
                missing_w.append(f"LOAD_PATTERN_ROLE_REQUIRED:{pname}")
        for pname, spec in sorted(lpr.items()):
            sp = _m(spec)
            role = str(sp.get("role") or "")
            if sp.get("mass_multiplier") is not None:
                proposed_multipliers[str(pname)] = float(sp["mass_multiplier"])
            elif role == "live" and n_live_val is not None:
                proposed_multipliers[str(pname)] = float(n_live_val)
            elif role in _ROLE_DEFAULT_MULTIPLIER and _ROLE_DEFAULT_MULTIPLIER[role] is not None:
                proposed_multipliers[str(pname)] = float(_ROLE_DEFAULT_MULTIPLIER[role])
        # Safe default direction: if only WGHT is missing patterns present in Mass Source, default to align_wght_to_basis
        # so Mass Source is never overwritten unless explicitly requested with full pattern inventory.
        only_wght_missing = bool(weight_mismatches) and "MASS_SOURCE_LIVE_FACTOR_MISMATCH" not in ms_reasons
        recommended_dir = "align_wght_to_basis" if only_wght_missing else "align_both_to_basis"
        phase2_decisions.append({
            "id": "wght_mass_source_alignment",
            "title": "WGHT <-> Mass Source Alignment (TBDY §4.5.9)",
            "phase": "PHASE_2_ENGINEER_DECISION",
            "enabled_in_mvp": False,
            "enabled_in_phase2": True,
            "ready_for_apply": not missing_w,
            "missing_prerequisites": missing_w,
            "requires_reanalysis": True,
            "recommended_direction": recommended_dir,
            "allowed_directions": sorted(ALLOWED_MASS_ALIGNMENT_DIRECTIONS),
            "existing_mass_source_multipliers": existing_ms_multipliers,
            "proposed_pattern_multipliers": proposed_multipliers,
            "g1_check_id": "load_patterns_and_cases",
            "mismatches": weight_mismatches,
            "why_not_auto": (
                "Requires explicit engineer confirmation of each load pattern's seismic mass role "
                "(e.g. dead=1.0, live=n per Table 4.3, equipment_full_mass=1.0) and which side (WGHT vs Mass Source) "
                "is authoritative. Modifying mass changes periods, RSA forces, and requires full re-analysis."
            ),
        })

    # 4b. Equivalent static / Auto Seismic TSC 2018 + V08 (e.g. TDV)
    spec_reasons = set(_seq(spec_chk.get("reasons")))
    if (
        "EQUIVALENT_STATIC_REFERENCE_CASE_ABSENT" in spec_reasons
        or "BETA_SCALING_PENDING_V08" in spec_reasons
    ):
        missing_eq: list[str] = []
        if not basis_confirmation["verified"]:
            missing_eq.append("ENGINEER_VERIFIED_PROJECT_BASIS_REQUIRED")
        for req_k in ("DD", "Ss", "S1", "SDS", "SD1", "TL", "site_class", "R_X", "R_Y", "D_X", "D_Y", "I"):
            if pp.get(req_k) in (None, ""):
                missing_eq.append(f"MISSING_BASIS_FIELD:{req_k}")
        valid_specs: list[dict[str, Any]] = []
        for sp in _seq(auto_seismic_specs):
            if not isinstance(sp, Mapping):
                continue
            nm = str(sp.get("name") or sp.get("Name") or "").strip()
            ax = str(sp.get("axis") or "").strip().upper()
            ts = str(sp.get("top_story") or "").strip()
            bs = str(sp.get("bot_story") or "").strip()
            sc = str(sp.get("spectrum_case") or "").strip()
            if nm and ax in ("X", "Y") and ts and bs and sc:
                valid_specs.append({
                    "name": nm,
                    "axis": ax,
                    "top_story": ts,
                    "bot_story": bs,
                    "spectrum_case": sc,
                    "ecc_ratio": float(sp.get("ecc_ratio", 0.05)),
                })
        if not valid_specs:
            missing_eq.append("AUTO_SEISMIC_STORY_SPLIT_AND_SPECS_REQUIRED")
        phase2_decisions.append({
            "id": "equivalent_static_auto_seismic_v08",
            "title": "Equivalent Static Seismic Cases (Auto Seismic TSC 2018) + V08 Beta",
            "phase": "PHASE_2_ENGINEER_DECISION",
            "enabled_in_mvp": False,
            "enabled_in_phase2": True,
            "ready_for_apply": not missing_eq,
            "missing_prerequisites": missing_eq,
            "requires_reanalysis": True,
            "atomic_analysis_and_v08_mandatory": True,
            "configured_specs": valid_specs,
            "g1_check_id": "spectrum_axis_and_scaling",
            "reasons": sorted(spec_reasons),
            "why_not_auto": (
                "Requires complete confirmed seismic basis (Ss, S1, SDS, SD1, TL, R, D, I, DD-2), "
                "explicit story-split / two-stage SPECALT*/SPECUST* specs, and atomic re-analysis + V08 binding. "
                "Adding static EQ cases without solving and binding V08 turns HOLD_MISSING_INPUT into FAIL."
            ),
        })

    # 4c. Beta scaling (single-application only when V08 shows beta > 1)
    if any("BETA" in r and "PENDING" not in r for r in spec_reasons):
        missing_b: list[str] = []
        if not basis_confirmation["verified"]:
            missing_b.append("ENGINEER_VERIFIED_PROJECT_BASIS_REQUIRED")
        phase2_decisions.append({
            "id": "beta_scaling_single_application",
            "title": "Single-Application TBDY §4.8.4.1 Beta Scaling",
            "phase": "PHASE_2_ENGINEER_DECISION",
            "enabled_in_mvp": False,
            "enabled_in_phase2": True,
            "ready_for_apply": not missing_b,
            "missing_prerequisites": missing_b,
            "requires_reanalysis": True,
            "single_application_stamp_required": True,
            "g1_check_id": "spectrum_axis_and_scaling",
            "reasons": sorted(spec_reasons),
            "why_not_auto": (
                "Requires locked V08 base-shear proof, receipt stamp preventing double-application, "
                "and separate upper/lower pairs on two-stage basement models."
            ),
        })

    # 4d. Conditional modal modes increase (only if modal check FAIL)
    modal_chk = _m(checks.get("modal_mass_participation"))
    if str(modal_chk.get("status") or "").upper() == "FAIL":
        phase2_decisions.append({
            "id": "modal_max_modes_increase",
            "title": "Increase Modal MaxModes (TBDY §4.8.1.2 >= 95%)",
            "phase": "PHASE_2_ENGINEER_DECISION",
            "enabled_in_mvp": False,
            "enabled_in_phase2": True,
            "ready_for_apply": basis_confirmation["verified"],
            "missing_prerequisites": [] if basis_confirmation["verified"] else ["ENGINEER_VERIFIED_PROJECT_BASIS_REQUIRED"],
            "requires_reanalysis": True,
            "g1_check_id": "modal_mass_participation",
            "reasons": list(_seq(modal_chk.get("reasons"))),
            "why_not_auto": "Requires full copy re-analysis and separate Eigen/Ritz handling on two-stage models.",
        })

    # 4e. Conditional combination book repair (NEVER touch when PASS)
    combo_chk = _m(checks.get("combination_book"))
    if str(combo_chk.get("status") or "").upper() == "FAIL":
        phase2_decisions.append({
            "id": "missing_combination_families",
            "title": "Missing Combination Families (1.4G+1.6Q / 100-30 / D / SLS)",
            "phase": "PHASE_2_ENGINEER_DECISION",
            "enabled_in_mvp": False,
            "enabled_in_phase2": True,
            "ready_for_apply": basis_confirmation["verified"],
            "missing_prerequisites": [] if basis_confirmation["verified"] else ["ENGINEER_VERIFIED_PROJECT_BASIS_REQUIRED"],
            "requires_reanalysis": False,
            "g1_check_id": "combination_book",
            "reasons": list(_seq(combo_chk.get("reasons"))),
            "why_not_auto": "Must be authored through the single combination-book owner to avoid corrupting active design combos.",
        })

    unchanged_physical = _build_unchanged_physical_failures(eff_summary)

    eligible_mvp_count = sum(1 for a in mvp_actions if a["eligible"] and a["id"] != "standard_section_cuts")
    will_close_current_g1 = (
        str(audit.get("gate_decision") or "") != "QUALIFIED_FOR_CALCULATION"
        and eligible_mvp_count > 0
        and not phase2_decisions
    )

    plan: dict[str, Any] = {
        "schema": REMEDIATION_PLAN_SCHEMA,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "run_id": eff_run_id,
        "model_name": eff_model_name,
        "original_edb_policy": "READ_ONLY_SAVE_AS_COPY_ONLY",
        "allow_in_place_supported": False,
        "restore_original_open_default": True,
        "preflight_gate_before": {
            "profile_id": audit.get("profile_id"),
            "mode": audit.get("mode"),
            "scope": audit.get("scope"),
            "gate_decision": audit.get("gate_decision") or "UNAVAILABLE",
            "eligible_for_calculation": bool(audit.get("eligible_for_calculation")),
            "status_counts": dict(_m(audit.get("status_counts"))),
        },
        "will_mvp_alone_qualify_g1": will_close_current_g1,
        "g1_expectation_note": (
            "MVP copy actions can address the detected G1 modifier/eccentricity issues, "
            "subject to full copy re-analysis and generation proof."
            if will_close_current_g1
            else (
                "Current preflight gate is already QUALIFIED_FOR_CALCULATION; no G1 remediation required."
                if str(audit.get("gate_decision") or "") == "QUALIFIED_FOR_CALCULATION"
                else (
                    "Phase 1 MVP actions alone will NOT qualify G1 because Phase 2 engineer decisions "
                    f"remain open ({', '.join(d['id'] for d in phase2_decisions) or 'preflight unavailable'})."
                )
            )
        ),
        "basis_confirmation": basis_confirmation,
        "mvp_actions": mvp_actions,
        "phase2_engineer_decisions": phase2_decisions,
        "unchanged_physical_failures": unchanged_physical,
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }
    return {**plan, "result_sha256": digest(plan)}


def _extract_controls_map(summary_or_report: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    s = _m(summary_or_report)
    controls = _m(s.get("controls"))
    if controls:
        return {str(k): _m(v) for k, v in controls.items()}
    frs = _m(s.get("formal_report_sections"))
    rows_raw = (
        _seq(frs.get("executive_control_gates"))
        or _seq(s.get("control_rows"))
        or _seq(_m(s.get("formal_summary")).get("control_rows"))
    )
    out: dict[str, Mapping[str, Any]] = {}
    for r in rows_raw:
        if isinstance(r, Mapping) and (r.get("code") or r.get("id")):
            out[str(r.get("code") or r.get("id"))] = r
    return out


def _extract_input_sha(summary_or_report: Mapping[str, Any]) -> str | None:
    s = _m(summary_or_report)
    for path in (
        ("source_provenance", "input_sha256"),
        ("provenance", "input_sha256"),
    ):
        cur: Any = s
        for key in path:
            cur = _m(cur).get(key)
        if isinstance(cur, str) and cur.strip():
            return cur.strip()
    return None


def _check_transition(before_status: str, after_status: str) -> str:
    b = before_status.upper()
    a = after_status.upper()
    if b == a:
        return "UNCHANGED"
    rank = {"FAIL": 0, "HOLD": 1, "PASS": 2}
    if b in rank and a in rank:
        return "IMPROVED" if rank[a] > rank[b] else "REGRESSED"
    return "CHANGED"


def build_remediation_before_after_diff(
    before_summary: Mapping[str, Any],
    after_summary: Mapping[str, Any],
    *,
    remediation_receipt: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a SHA-256-sealed Before/After comparison between two sealed runs.

    Explicitly separates G1 preflight hygiene transitions from physical control
    gates (C07-C12) and verifies whether the modified Save-As copy produced a
    distinct source identity (old seals are never carried over).
    """
    b = _m(before_summary)
    a = _m(after_summary)
    b_audit = _extract_audit(b)
    a_audit = _extract_audit(a)
    b_checks = _checks_by_id(b_audit)
    a_checks = _checks_by_id(a_audit)

    all_check_ids = list(dict.fromkeys([*b_checks.keys(), *a_checks.keys()]))
    check_diffs: list[dict[str, Any]] = []
    for cid in all_check_ids:
        bs = str(_m(b_checks.get(cid)).get("status") or "ABSENT")
        as_ = str(_m(a_checks.get(cid)).get("status") or "ABSENT")
        check_diffs.append({
            "check_id": cid,
            "before_status": bs,
            "after_status": as_,
            "transition": _check_transition(bs, as_),
            "before_reasons": list(_seq(_m(b_checks.get(cid)).get("reasons"))),
            "after_reasons": list(_seq(_m(a_checks.get(cid)).get("reasons"))),
        })

    b_ctrl = _extract_controls_map(b)
    a_ctrl = _extract_controls_map(a)
    control_ids = [f"C{i:02d}" for i in range(1, 13)]
    control_diffs: list[dict[str, Any]] = []
    physical_shifted: list[str] = []
    for cid in control_ids:
        bc = _m(b_ctrl.get(cid))
        ac = _m(a_ctrl.get(cid))
        if not bc and not ac:
            continue
        b_exc = bc.get("exceedances") if bc.get("exceedances") is not None else bc.get("failed")
        a_exc = ac.get("exceedances") if ac.get("exceedances") is not None else ac.get("failed")
        b_hold = bc.get("held") if bc.get("held") is not None else bc.get("holds")
        a_hold = ac.get("held") if ac.get("held") is not None else ac.get("holds")
        delta_exc = (
            int(a_exc) - int(b_exc)
            if isinstance(b_exc, (int, float)) and isinstance(a_exc, (int, float))
            and not isinstance(b_exc, bool) and not isinstance(a_exc, bool)
            else None
        )
        is_physical = cid in ("C07", "C08", "C09", "C10", "C11", "C12")
        if is_physical and (delta_exc not in (None, 0) or str(bc.get("status") or "") != str(ac.get("status") or "")):
            physical_shifted.append(cid)
        control_diffs.append({
            "control_id": cid,
            "label": str(ac.get("control_en") or bc.get("control_en") or ac.get("label") or bc.get("label") or cid),
            "category": "PHYSICAL_MEMBER_OR_DESIGN" if is_physical else "MODEL_OR_GLOBAL_CHECK",
            "before_status": str(bc.get("status") or "ABSENT"),
            "after_status": str(ac.get("status") or "ABSENT"),
            "before_exceedances": b_exc,
            "after_exceedances": a_exc,
            "delta_exceedances": delta_exc,
            "before_holds": b_hold,
            "after_holds": a_hold,
        })

    b_sha = _extract_input_sha(b)
    a_sha = _extract_input_sha(a)
    rec = _m(remediation_receipt)

    diff_doc: dict[str, Any] = {
        "schema": REMEDIATION_DIFF_SCHEMA,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "before_run": {
            "run_id": b.get("run_id"),
            "model": b.get("model") or b.get("model_name"),
            "input_sha256": b_sha,
            "g1_gate_decision": b_audit.get("gate_decision") or "UNAVAILABLE",
            "g1_status_counts": dict(_m(b_audit.get("status_counts"))),
        },
        "after_run": {
            "run_id": a.get("run_id"),
            "model": a.get("model") or a.get("model_name"),
            "input_sha256": a_sha,
            "g1_gate_decision": a_audit.get("gate_decision") or "UNAVAILABLE",
            "g1_status_counts": dict(_m(a_audit.get("status_counts"))),
        },
        "distinct_source_identity": bool(b_sha and a_sha and b_sha != a_sha),
        "remediation_receipt_ref": {
            "schema": rec.get("schema"),
            "result_sha256": rec.get("result_sha256"),
            "copy_edb_sha256": rec.get("copy_edb_sha256"),
            "selected_actions": list(_seq(rec.get("selected_actions"))),
        } if rec else None,
        "preflight_g1_diff": {
            "gate_before": b_audit.get("gate_decision") or "UNAVAILABLE",
            "gate_after": a_audit.get("gate_decision") or "UNAVAILABLE",
            "checks": check_diffs,
            "improved_checks": [c["check_id"] for c in check_diffs if c["transition"] == "IMPROVED"],
            "regressed_checks": [c["check_id"] for c in check_diffs if c["transition"] == "REGRESSED"],
        },
        "control_gates_diff": control_diffs,
        "physical_controls_shifted": physical_shifted,
        "engineering_note": (
            "G1 preflight qualification is distinct from physical structural adequacy (C07-C12) "
            "and formal release. A modified Save-As copy carries a fresh source identity and requires "
            "independent engineer review and sign-off."
        ),
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }
    return {**diff_doc, "result_sha256": digest(diff_doc)}
