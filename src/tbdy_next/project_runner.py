"""Unified one-command project runner (pure orchestration, zero calculation).

Coordinates profile detection, pre-flight audit gate, live ETABS capture (or
offline archived input.source replay), EnginePipelineRunner, HTML/JSON reports,
optional S8 Word (.docx) projection, and project_manifest.json emission.
"""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
from typing import Any, Mapping

from .archive_blobs import MAX_SOURCE_BYTES, archive_bytes
from .column_engine.native_archive import decode
from .engineering.design_assignments import ComboBookProfileError
from .engineering.design_scenario import prepare_pipeline_source
from .engineering.model_audit_gate import (
    GENERIC_PROFILE_ID,
    audit_tbdy_model_by_coefficients,
    audit_tbdy_model_preflight,
)
from .engineering.pipeline import EnginePipelineRunner
from .etabs_modal import ModalCaptureError
from .model_profile import (
    ModelProfileError,
    derive_generic_runtime_profile,
    detect_model_profile,
)
from .receipts import ReceiptRun
from .source import SourceError, read_json

MANIFEST_SCHEMA = "tbdy.next.project-run-manifest.v1"


def parse_story_breakdown(spec: str) -> dict[str, int]:
    """Parse 'B,N,C' into {'basement_stories', 'normal_stories', 'roof_stories'}."""
    if not isinstance(spec, str):
        raise ValueError("INVALID_STORY_BREAKDOWN")
    parts = [p.strip() for p in spec.split(",")]
    if len(parts) != 3 or any(not p.isdigit() for p in parts):
        raise ValueError("INVALID_STORY_BREAKDOWN")
    b, n, c = (int(p) for p in parts)
    return {"basement_stories": b, "normal_stories": n, "roof_stories": c}


def load_project_basis_bundle(project_basis_path: Path | None) -> dict[str, Any] | None:
    """Load and cryptographically verify a sealed project_basis.verified.json."""
    if project_basis_path is None:
        return None
    from .engineering.project_basis import extract_runner_inputs_from_project_basis
    loaded = read_json(project_basis_path)
    return extract_runner_inputs_from_project_basis(loaded)


_SEALED_ENGINEERING_KEYS = (
    "I", "HN", "SDS", "SD1", "Ss", "S1", "SiteClass", "Rx", "Ry", "Dx", "Dy",
)


def _engineering_values_differ(left: Any, right: Any) -> bool:
    if left is None or right is None:
        return left != right
    try:
        return abs(float(left) - float(right)) > 1e-9
    except (TypeError, ValueError):
        return str(left).strip() != str(right).strip()


def _apply_sealed_or_record(
    merged: dict[str, Any],
    recorded: dict[str, Any],
    key: str,
    attempted: Any,
    *,
    sealed_locked: bool,
) -> None:
    if attempted is None:
        return
    if sealed_locked and key in merged and merged.get(key) is not None:
        if _engineering_values_differ(merged[key], attempted):
            recorded[key] = {"sealed": merged[key], "attempted": attempted}
        return
    merged[key] = attempted


def merge_project_parameters(
    *,
    project_basis_path: Path | None = None,
    project_parameters_path: Path | None = None,
    project_i: float | None = None,
    project_hn: float | None = None,
    project_sds: float | None = None,
    project_site_class: str | None = None,
    r08_r: float | None = None,
    r08_d: float | None = None,
    r08_ch: float | None = None,
) -> tuple[dict[str, Any], dict[str, Any] | None, dict[str, Any]]:
    merged: dict[str, Any] = {}
    recorded: dict[str, Any] = {}
    basis_bundle = load_project_basis_bundle(project_basis_path)
    sealed_locked = basis_bundle is not None
    if basis_bundle is not None:
        merged.update(basis_bundle["seismic_parameters"])
    if project_parameters_path is not None:
        loaded = read_json(project_parameters_path)
        if not isinstance(loaded, dict):
            raise ValueError("PROJECT_PARAMETERS_JSON_MUST_BE_OBJECT")
        for key, value in loaded.items():
            if sealed_locked and key in _SEALED_ENGINEERING_KEYS:
                _apply_sealed_or_record(merged, recorded, key, value, sealed_locked=True)
            else:
                merged[key] = value
    _apply_sealed_or_record(merged, recorded, "I", project_i, sealed_locked=sealed_locked)
    _apply_sealed_or_record(merged, recorded, "HN", project_hn, sealed_locked=sealed_locked)
    _apply_sealed_or_record(merged, recorded, "SDS", project_sds, sealed_locked=sealed_locked)
    _apply_sealed_or_record(merged, recorded, "SiteClass", project_site_class, sealed_locked=sealed_locked)
    if r08_r is not None:
        if sealed_locked:
            _apply_sealed_or_record(merged, recorded, "Rx", r08_r, sealed_locked=True)
            _apply_sealed_or_record(merged, recorded, "Ry", r08_r, sealed_locked=True)
        else:
            merged.setdefault("Rx", r08_r)
            merged.setdefault("Ry", r08_r)
    if r08_d is not None:
        if sealed_locked:
            _apply_sealed_or_record(merged, recorded, "Dx", r08_d, sealed_locked=True)
            _apply_sealed_or_record(merged, recorded, "Dy", r08_d, sealed_locked=True)
        else:
            merged.setdefault("Dx", r08_d)
            merged.setdefault("Dy", r08_d)
    if sealed_locked:
        eff_r = merged.get("Rx")
        eff_d = merged.get("Dx")
        if r08_r is not None and _engineering_values_differ(eff_r, r08_r):
            recorded["r08_R"] = {"sealed": eff_r, "attempted": r08_r}
        if r08_d is not None and _engineering_values_differ(eff_d, r08_d):
            recorded["r08_D"] = {"sealed": eff_d, "attempted": r08_d}
    else:
        eff_r = r08_r if r08_r is not None else merged.get("Rx")
        eff_d = r08_d if r08_d is not None else merged.get("Dx")
    r08_params = {
        k: v for k, v in (("R", eff_r), ("D", eff_d), ("Ch", r08_ch))
        if v is not None
    } or None
    return merged, r08_params, recorded


def merge_report_metadata(
    *,
    report_metadata_path: Path | None = None,
    lat: float | None = None,
    lon: float | None = None,
    soil_bearing: float | None = None,
    subgrade_k: float | None = None,
    story_breakdown: str | None = None,
) -> dict[str, Any]:
    meta: dict[str, Any] = {}
    if report_metadata_path is not None:
        loaded = read_json(report_metadata_path)
        if not isinstance(loaded, dict):
            raise ValueError("REPORT_METADATA_JSON_MUST_BE_OBJECT")
        meta.update(loaded)
    if lat is not None:
        meta["latitude"] = lat
    if lon is not None:
        meta["longitude"] = lon
    if soil_bearing is not None:
        meta["soil_bearing_t_m2"] = soil_bearing
    if subgrade_k is not None:
        meta["subgrade_modulus_t_m3"] = subgrade_k
    if story_breakdown is not None:
        meta.update(parse_story_breakdown(story_breakdown))
    return meta


def _detect_profile_from_payload(payload: Mapping[str, Any]) -> str | None:
    setup = payload.get("analysis_setup") if isinstance(payload.get("analysis_setup"), Mapping) else {}
    pre = payload.get("preflight_inputs") if isinstance(payload.get("preflight_inputs"), Mapping) else {}
    spec_defs = pre.get("spectrum_definitions") if isinstance(pre.get("spectrum_definitions"), Mapping) else {}
    combo_names = setup.get("defined_combination_names") or ()
    spec_names = list(spec_defs.keys())
    load_patterns = pre.get("defined_load_patterns") or setup.get("defined_load_patterns") or ()
    if combo_names or spec_names or load_patterns:
        det = detect_model_profile(
            defined_combination_names=combo_names,
            spectrum_case_names=spec_names,
            load_patterns=load_patterns,
        )
        if det.get("status") == "MATCHED" and det.get("profile_id"):
            return str(det["profile_id"])
    existing = payload.get("model_profile")
    if isinstance(existing, str) and existing.strip():
        return existing.strip()
    return None


def _preflight_exit_code(audit: Mapping[str, Any] | None) -> int:
    if not isinstance(audit, Mapping):
        return 2
    decision = audit.get("gate_decision")
    if decision == "QUALIFIED_FOR_CALCULATION":
        return 0
    if decision == "HOLD_MISSING_INPUT":
        return 2
    return 3


def _write_json(path: Path, doc: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def _emit_outputs(
    *,
    out_dir: Path,
    run_id: str,
    input_sha: str,
    profile_id: str | None,
    mode: str,
    stages: Mapping[str, Any],
    report_metadata: Mapping[str, Any],
    html_path: Path | None,
    summary_html_path: Path | None,
    summary_json_path: Path | None,
    docx_template: Path | None,
    docx_out: Path | None,
    signoff_doc: Mapping[str, Any] | None = None,
    preflight_audit_fallback: Mapping[str, Any] | None = None,
    project_basis_sha256: str | None = None,
    project_basis_record: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    from .engineer_summary_report import build_engineer_summary, render_engineer_summary_html
    from .engineering.release_gate import evaluate_release_gate
    from .reporting import build_complete_report, build_printable_html

    run_dir = out_dir / run_id
    if project_basis_record is not None and run_dir.is_dir() and not run_dir.is_symlink():
        from .engineering.project_basis import verify_project_basis_record
        verified_pb = verify_project_basis_record(project_basis_record)
        pb_target = run_dir / "project_basis.verified.json"
        if pb_target.is_symlink():
            raise ValueError("PROJECT_BASIS_TARGET_IS_SYMLINK")
        pb_tmp = run_dir / ".project_basis.verified.json.tmp"
        if pb_tmp.is_symlink():
            raise ValueError("PROJECT_BASIS_TEMP_IS_SYMLINK")
        pb_tmp.write_text(
            json.dumps(verified_pb, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        pb_tmp.replace(pb_target)
    report = build_complete_report(out_dir, run_id)
    report["execution_mode"] = mode
    report_html = build_printable_html(report)
    default_html = run_dir / "report.html"
    default_html.parent.mkdir(parents=True, exist_ok=True)
    default_html.write_text(report_html, encoding="utf-8")
    if html_path is not None and html_path != default_html:
        html_path.parent.mkdir(parents=True, exist_ok=True)
        html_path.write_text(report_html, encoding="utf-8")

    summary = build_engineer_summary(report)
    default_summary_json = run_dir / "engineer_summary.json"
    _write_json(default_summary_json, summary)
    if summary_json_path is not None and summary_json_path != default_summary_json:
        _write_json(summary_json_path, summary)

    summary_html_text = render_engineer_summary_html(summary, lang="en")
    default_summary_html = run_dir / "engineer_summary.html"
    default_summary_html.write_text(summary_html_text, encoding="utf-8")
    if summary_html_path is not None and summary_html_path != default_summary_html:
        summary_html_path.parent.mkdir(parents=True, exist_ok=True)
        summary_html_path.write_text(summary_html_text, encoding="utf-8")

    summary_html_tr_text = render_engineer_summary_html(summary, lang="tr")
    default_summary_html_tr = run_dir / "engineer_summary_tr.html"
    default_summary_html_tr.write_text(summary_html_tr_text, encoding="utf-8")

    docx_report = None
    target_docx = None
    if docx_template is not None:
        from .reporting_docx import render_docx_projection
        target_docx = docx_out if docx_out is not None else (run_dir / "rapor.docx")
        target_docx.parent.mkdir(parents=True, exist_ok=True)
        docx_report = render_docx_projection(
            summary,
            docx_template,
            target_docx,
            project_metadata=report_metadata or None,
        )

    recon = stages.get("analysis_setup_reconciliation") or {}
    preflight = recon.get("preflight_model_audit") or summary.get("preflight_model_audit") or preflight_audit_fallback or {}
    r08 = stages.get("r08_second_order") or {}
    drift = stages.get("story_drift") or {}
    gate = evaluate_release_gate(summary, signoff=signoff_doc)
    manifest: dict[str, Any] = {
        "schema": MANIFEST_SCHEMA,
        "mode": mode,
        "run_id": run_id,
        "run_dir": str(run_dir),
        "profile_id": profile_id,
        "input_sha256": input_sha,
        **({"project_basis_sha256": project_basis_sha256} if project_basis_sha256 else {}),
        "preflight_gate_decision": preflight.get("gate_decision"),
        "preflight_status_counts": preflight.get("status_counts"),
        "physical_story_count": (summary.get("physical_scope") or {}).get("story_count"),
        "b2_status": ((summary.get("irregularities") or {}).get("b2") or {}).get("status"),
        "modal_status": (stages.get("result") or {}).get("status"),
        "story_drift_status": drift.get("status"),
        "story_drift_evaluated": drift.get("evaluated_story_case_direction_count"),
        "r08_status": r08.get("status"),
        "r08_evaluated": r08.get("evaluated_story_direction_count"),
        "r08_expected": r08.get("expected_story_direction_count"),
        "report_html": str(html_path or default_html),
        "summary_html": str(summary_html_path or default_summary_html),
        "summary_html_tr": str(default_summary_html_tr),
        "summary_json": str(summary_json_path or default_summary_json),
        "docx_out": str(target_docx) if target_docx is not None else None,
        "docx_filled_count": len(docx_report["filled"]) if docx_report else None,
        "docx_unfilled_count": docx_report["remaining_unfilled_count"] if docx_report else None,
        "docx_table_cells_filled": docx_report["table_cells_filled"] if docx_report else None,
        "docx_tables_populated": docx_report["tables_populated"] if docx_report else None,
        "release_gate": {
            "decision": gate["decision"],
            "technical_gates_clear": gate["technical_gates_clear"],
            "passed_gates": gate["passed_gates"],
            "held_gates": gate["held_gates"],
            "failed_gates": gate["failed_gates"],
            "result_sha256": gate["result_sha256"],
        },
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }
    _write_json(run_dir / "project_manifest.json", manifest)
    return manifest


def _read_json_file_safe(path: Path, *, limit: int = MAX_SOURCE_BYTES) -> dict[str, Any]:
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= limit:
        raise ValueError("SOURCE_PATH_MISSING_OR_UNSAFE:" + str(path))
    data = decode(path.read_bytes())
    if not isinstance(data, dict):
        raise ValueError("SOURCE_JSON_MUST_BE_OBJECT:" + str(path))
    return data


def _optional_float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    val = float(value)
    return val if val == val else None


def _resolve_offline_preflight(
    payload: Mapping[str, Any],
    *,
    profile_id: str | None,
    scope: str,
    project_parameters: Mapping[str, Any] | None = None,
    occupancy_class: str | None = None,
    occupancy_min_n: float | None = None,
    coupling_beam_role: str | None = None,
    equivalent_static_path: Path | None = None,
) -> dict[str, Any] | None:
    snap = dict(payload)
    if isinstance(snap.get("preflight_inputs"), Mapping):
        pre = dict(snap["preflight_inputs"])
        if coupling_beam_role:
            pre["coupling_beam_role"] = coupling_beam_role
        if equivalent_static_path is not None and pre.get("base_shear_scaling") is None:
            try:
                from .engineering.equivalent_storey_forces import (
                    evaluate_native_modal_base_shear_scaling,
                    project_native_storey_forces,
                )

                eq_doc = _read_json_file_safe(equivalent_static_path)
                forces = project_native_storey_forces(eq_doc)
                scaling = evaluate_native_modal_base_shear_scaling(eq_doc, forces)
                if isinstance(scaling, Mapping):
                    pre["base_shear_scaling"] = dict(scaling)
            except (SourceError, OSError, ValueError, KeyError, TypeError):
                pass
        snap["preflight_inputs"] = pre
    elif coupling_beam_role:
        snap["preflight_inputs"] = {"coupling_beam_role": coupling_beam_role}
    if not isinstance(snap.get("analysis_setup"), Mapping) and isinstance(snap.get("vs04_basis_probe"), Mapping):
        from .engineering.analysis_setup import audit_model_analysis_setup
        snap["analysis_setup"] = audit_model_analysis_setup(snap["vs04_basis_probe"])
    audit_scope = "upper" if scope == "all" else scope
    if profile_id == GENERIC_PROFILE_ID:
        pp = project_parameters or {}
        return audit_tbdy_model_by_coefficients(
            snap,
            sds=_optional_float(pp.get("SDS")),
            sd1=_optional_float(pp.get("SD1")),
            declared_d=_optional_float(pp.get("Dx") if "Dx" in pp else pp.get("D")),
            occupancy_class=occupancy_class,
            occupancy_min_n=occupancy_min_n,
            scope=audit_scope,
        )
    if not isinstance(payload.get("preflight_inputs"), Mapping):
        return {
            "gate_decision": "HOLD_MISSING_INPUT",
            "status_counts": {"HOLD": 1},
            "diagnostic_panel": [],
            "result_sha256": None,
            "formal_compliance": "NOT_PROVEN",
            "engineering_release": "NOT_READY",
            "reasons": ["PREFLIGHT_INPUTS_MISSING"],
        }
    if not profile_id:
        profile_id = GENERIC_PROFILE_ID
        return audit_tbdy_model_by_coefficients(
            snap,
            occupancy_class=occupancy_class,
            occupancy_min_n=occupancy_min_n,
            scope=audit_scope,
        )
    return audit_tbdy_model_preflight(snap, profile=profile_id, scope=audit_scope)


def run_project(
    *,
    out_dir: Path,
    source_path: Path | None = None,
    etabs_pid: int | None = None,
    case: str | None = None,
    profile: str = "auto",
    scope: str = "upper",
    whole_building: bool = False,
    wall_modes: bool = True,
    include_soil_gravity: bool = False,
    with_supplemental: bool = False,
    strict_preflight: bool = True,
    occupancy_class: str | None = None,
    occupancy_min_n: float | None = None,
    coupling_beam_role: str | None = None,
    pier_forces_path: Path | None = None,
    analysis_archive_path: Path | None = None,
    sls_shell_source_path: Path | None = None,
    raft_shell_source_path: Path | None = None,
    equivalent_static_source_path: Path | None = None,
    column_selection_path: Path | None = None,
    beam_selection_path: Path | None = None,
    slab_selection_path: Path | None = None,
    project_basis_path: Path | None = None,
    project_parameters: Mapping[str, Any] | None = None,
    report_metadata: Mapping[str, Any] | None = None,
    docx_template: Path | None = None,
    docx_out: Path | None = None,
    html_path: Path | None = None,
    summary_html_path: Path | None = None,
    summary_json_path: Path | None = None,
    r08_parameters: Mapping[str, Any] | None = None,
    signoff_path: Path | None = None,
) -> tuple[int, dict[str, Any]]:
    """Run the unified single-owner YENI workflow offline or from live ETABS."""
    if (source_path is None) == (etabs_pid is None):
        raise ValueError("EXACTLY_ONE_OF_SOURCE_OR_ETABS_PID_REQUIRED")
    if scope not in ("upper", "lower", "all"):
        raise ValueError(f"UNSUPPORTED_DESIGN_SCOPE:{scope}")
    if docx_out is not None and docx_template is None:
        raise ValueError("DOCX_OUT_REQUIRES_DOCX_TEMPLATE")

    for optional_json in (
        column_selection_path,
        beam_selection_path,
        slab_selection_path,
        sls_shell_source_path,
        raft_shell_source_path,
        equivalent_static_source_path,
        pier_forces_path,
        analysis_archive_path,
        signoff_path,
    ):
        if optional_json is not None:
            _read_json_file_safe(optional_json)

    signoff_doc = _read_json_file_safe(signoff_path) if signoff_path is not None else None
    slab_selection = _read_json_file_safe(slab_selection_path) if slab_selection_path is not None else None
    slab_applied_live = False
    proj_params = dict(project_parameters or {})
    meta = dict(report_metadata or {})
    basis_sha: str | None = None
    basis_record: dict[str, Any] | None = None
    basis_bundle: dict[str, Any] | None = None
    if project_basis_path is not None:
        from .engineering.project_basis import (
            extract_runner_inputs_from_project_basis,
            verify_project_basis_record,
        )
        basis_record = verify_project_basis_record(read_json(project_basis_path))
        basis_bundle = extract_runner_inputs_from_project_basis(basis_record)
        if basis_bundle is not None:
            recorded_overrides: dict[str, Any] = dict(meta.get("project_basis_overrides") or {})
            sealed_params = dict(basis_bundle["seismic_parameters"])
            for key, value in list(proj_params.items()):
                if key in _SEALED_ENGINEERING_KEYS and key in sealed_params and sealed_params.get(key) is not None:
                    if _engineering_values_differ(sealed_params[key], value):
                        recorded_overrides[key] = {"sealed": sealed_params[key], "attempted": value}
                    proj_params[key] = sealed_params[key]
            proj_params = {**proj_params, **sealed_params}
            if basis_bundle["r08_parameters"]:
                sealed_r08 = dict(basis_bundle["r08_parameters"])
                if isinstance(r08_parameters, Mapping):
                    for rk, rv in r08_parameters.items():
                        if rk in sealed_r08 and _engineering_values_differ(sealed_r08[rk], rv):
                            recorded_overrides[f"r08_{rk}"] = {"sealed": sealed_r08[rk], "attempted": rv}
                r08_parameters = {**sealed_r08, **({"Ch": r08_parameters["Ch"]} if isinstance(r08_parameters, Mapping) and r08_parameters.get("Ch") is not None else {})}
            if occupancy_class is not None and basis_bundle["occupancy_class"] and occupancy_class != basis_bundle["occupancy_class"]:
                recorded_overrides["occupancy_class"] = {
                    "sealed": basis_bundle["occupancy_class"],
                    "attempted": occupancy_class,
                }
            occupancy_class = basis_bundle["occupancy_class"]
            if occupancy_min_n is not None and basis_bundle["occupancy_min_n"] is not None:
                if _engineering_values_differ(basis_bundle["occupancy_min_n"], occupancy_min_n):
                    recorded_overrides["occupancy_min_n"] = {
                        "sealed": basis_bundle["occupancy_min_n"],
                        "attempted": occupancy_min_n,
                    }
            occupancy_min_n = basis_bundle["occupancy_min_n"]
            if basis_bundle.get("bearing_limit_kpa") is not None:
                meta["bearing_limit_kpa"] = float(basis_bundle["bearing_limit_kpa"])
            meta["project_basis"] = basis_bundle["drift_basis"]
            if recorded_overrides:
                meta["project_basis_overrides"] = recorded_overrides
            basis_sha = basis_bundle["drift_basis"]["result_sha256"]
    effective_cb_role = coupling_beam_role
    if not effective_cb_role and basis_bundle is not None and basis_bundle["drift_basis"].get("has_coupling_beams") is False:
        effective_cb_role = "none"
    effective_source = source_path
    effective_pier_path = pier_forces_path
    effective_archive_path = analysis_archive_path
    effective_sls_path = sls_shell_source_path
    effective_equiv_static_path = equivalent_static_source_path
    live_mode = etabs_pid is not None
    profile_id: str | None = (
        None
        if (isinstance(profile, str) and profile.strip().casefold() == "auto")
        else (
            GENERIC_PROFILE_ID
            if (isinstance(profile, str) and profile.strip().casefold() in ("coefficient", GENERIC_PROFILE_ID.casefold()))
            else profile
        )
    )

    resolved_live_case: str | None = case
    if live_mode and whole_building:
        from .phase2_capture import run_phase2_capture
        cap = run_phase2_capture(
            etabs_pid=etabs_pid,
            out_dir=out_dir / "_capture",
            modal_case=case,
            wall_modes=wall_modes,
            with_supplemental=with_supplemental,
            model_profile=profile,
            r08_parameters=r08_parameters,
            design_scope=scope,
            include_soil_gravity=include_soil_gravity,
            slab_rebar_map=slab_selection if with_supplemental else None,
        )
        slab_applied_live = bool(with_supplemental and slab_selection is not None)
        cap_dir = Path(cap["run_dir"])
        effective_source = cap_dir / "input.source"
        effective_pier_path = cap_dir / "pier_forces.json"
        if (cap_dir / "analysis_archive.json").is_file():
            effective_archive_path = cap_dir / "analysis_archive.json"
        if with_supplemental and (cap_dir / "supplemental" / "phase2_sls_shell_inputs.json").is_file():
            effective_sls_path = cap_dir / "supplemental" / "phase2_sls_shell_inputs.json"
        if with_supplemental and effective_equiv_static_path is None and (cap_dir / "supplemental" / "equivalent_static_tables.json").is_file():
            effective_equiv_static_path = cap_dir / "supplemental" / "equivalent_static_tables.json"
        profile_id = cap.get("model_profile") or profile_id
        if cap.get("modal_case"):
            resolved_live_case = str(cap["modal_case"])

    if effective_source is not None:
        if (effective_source.is_symlink() or not effective_source.is_file()
                or not 0 < effective_source.stat().st_size <= MAX_SOURCE_BYTES):
            raise ValueError("SOURCE_PATH_MISSING_OR_UNSAFE")
        raw = archive_bytes(effective_source)
        payload = decode(raw)
        if not isinstance(payload, dict):
            raise ValueError("SOURCE_JSON_MUST_BE_OBJECT")
        if profile_id is None:
            profile_id = _detect_profile_from_payload(payload)
            if isinstance(profile, str) and profile.strip().casefold() == "auto" and profile_id is None:
                profile_id = GENERIC_PROFILE_ID

        audit = None
        if strict_preflight:
            preflight_kwargs: dict[str, Any] = {
                "profile_id": profile_id,
                "scope": scope,
                "project_parameters": proj_params,
                "occupancy_class": occupancy_class,
                "occupancy_min_n": occupancy_min_n,
                "coupling_beam_role": effective_cb_role,
            }
            if effective_equiv_static_path is not None and effective_equiv_static_path.is_file():
                preflight_kwargs["equivalent_static_path"] = effective_equiv_static_path
            audit = _resolve_offline_preflight(payload, **preflight_kwargs)
            if audit is None or audit.get("gate_decision") != "QUALIFIED_FOR_CALCULATION":
                blocked = audit if isinstance(audit, Mapping) else {
                    "gate_decision": "HOLD_MISSING_INPUT",
                    "status_counts": {"HOLD": 1},
                    "diagnostic_panel": [],
                    "result_sha256": None,
                }
                return _preflight_exit_code(blocked), {
                    "status": "PREFLIGHT_BLOCKED",
                    "profile_id": profile_id,
                    "gate_decision": blocked.get("gate_decision"),
                    "status_counts": blocked.get("status_counts"),
                    "diagnostic_panel": blocked.get("diagnostic_panel", []),
                    "result_sha256": blocked.get("result_sha256"),
                    "formal_compliance": "NOT_PROVEN",
                    "engineering_release": "NOT_READY",
                }

        if profile_id == GENERIC_PROFILE_ID and "design_scenario" not in payload:
            needs_enrich = (
                payload.get("model_profile") != GENERIC_PROFILE_ID
                or occupancy_class is not None
                or occupancy_min_n is not None
                or (isinstance(payload.get("preflight_inputs"), Mapping) and "generic_runtime_profile" not in payload)
            )
            if needs_enrich:
                enriched = dict(payload)
                enriched["model_profile"] = GENERIC_PROFILE_ID
                if occupancy_class is not None or occupancy_min_n is not None:
                    opts: dict[str, Any] = dict(enriched.get("preflight_audit_options") or {})
                    if occupancy_class is not None:
                        opts["occupancy_class"] = occupancy_class
                    if occupancy_min_n is not None:
                        opts["occupancy_min_n"] = float(occupancy_min_n)
                    enriched["preflight_audit_options"] = opts
                if "generic_runtime_profile" not in enriched and isinstance(enriched.get("preflight_inputs"), Mapping):
                    try:
                        derived_prof = derive_generic_runtime_profile(enriched)
                    except ModelProfileError:
                        derived_prof = None
                    if derived_prof is not None:
                        enriched["generic_runtime_profile"] = derived_prof
                        enriched.setdefault("case_roles", dict(derived_prof["case_roles"]))
                        enriched.setdefault("combo_book_profile", derived_prof["combo_book_profile"])
                        if isinstance(enriched.get("r08_second_order_source"), Mapping):
                            r08_copy = dict(enriched["r08_second_order_source"])
                            r08_copy.setdefault("model_profile", GENERIC_PROFILE_ID)
                            r08_copy.setdefault("generic_runtime_profile", derived_prof)
                            r08_copy.setdefault("case_roles", dict(derived_prof["case_roles"]))
                            enriched["r08_second_order_source"] = r08_copy
                payload = enriched
                raw = (json.dumps(payload, ensure_ascii=False, sort_keys=True,
                                  separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")

        pier_forces = (
            _read_json_file_safe(effective_pier_path)
            if effective_pier_path is not None
            else None
        )
        analysis_archive = (
            _read_json_file_safe(effective_archive_path)
            if effective_archive_path is not None
            else None
        )
        selection_overrides: dict[str, Any] | None = None
        if column_selection_path is not None or beam_selection_path is not None:
            selection_overrides = {}
            if column_selection_path is not None:
                selection_overrides["column_selection"] = _read_json_file_safe(column_selection_path)
            elif whole_building:
                selection_overrides["column_selection"] = payload.get("column_selection") or "default"
            if beam_selection_path is not None:
                selection_overrides["beam_selection"] = _read_json_file_safe(beam_selection_path)
            elif whole_building:
                selection_overrides["beam_selection"] = payload.get("beam_selection") or "default"
        prepared = prepare_pipeline_source(
            raw,
            source_directory=effective_source.parent,
            selection_overrides=selection_overrides,
            project_parameters=proj_params or None,
            whole_building=whole_building,
            pier_forces=pier_forces,
            analysis_archive=analysis_archive,
            coupling_beam_role=effective_cb_role if whole_building else None,
        )
        raw, payload = prepared.raw, prepared.payload
        input_sha = sha256(raw).hexdigest()
        run = ReceiptRun(out_dir)
        run.archive_input(raw, expected_sha256=input_sha)
        prepared.archive_parent(run.root)
        raw_supplemental: dict[str, Any] = {}
        if effective_sls_path is not None:
            sls_doc = _read_json_file_safe(effective_sls_path)
            if slab_selection is not None and not slab_applied_live:
                from .engineering.phase2_supplemental_binder import rebind_slab_rebar_on_sls_packet
                sls_doc = rebind_slab_rebar_on_sls_packet(sls_doc, payload, slab_selection)
            if raft_shell_source_path is not None:
                from .engineering.phase2_supplemental_binder import attach_mat_foundation_on_sls_packet
                raft_shell_doc = _read_json_file_safe(raft_shell_source_path)
                sls_doc = attach_mat_foundation_on_sls_packet(
                    sls_doc,
                    payload,
                    raft_shell_doc,
                    slab_rebar_map=slab_selection,
                )
            if isinstance(sls_doc.get("mat_foundation_inputs"), Mapping) and (
                meta.get("soil_bearing_t_m2") is not None or meta.get("bearing_limit_kpa") is not None
            ):
                from .etabs_source_gateway_windows import seal as _seal_pkt
                updated_sls = {k: v for k, v in sls_doc.items() if k != "payload_sha256"}
                updated_mf = dict(updated_sls["mat_foundation_inputs"])
                if meta.get("bearing_limit_kpa") is not None:
                    updated_mf["bearing_limit_kpa"] = float(meta["bearing_limit_kpa"])
                if meta.get("soil_bearing_t_m2") is not None:
                    updated_mf["soil_bearing_t_m2"] = float(meta["soil_bearing_t_m2"])
                updated_sls["mat_foundation_inputs"] = updated_mf
                sls_doc = _seal_pkt(updated_sls)
            raw_supplemental["phase2_sls_shell_inputs"] = sls_doc
        if effective_equiv_static_path is not None:
            raw_supplemental["equivalent_static_tables"] = _read_json_file_safe(effective_equiv_static_path)
        if raw_supplemental:
            from .engineering.supplemental_sources import normalize_supplemental_inputs
            run.supplemental_inputs = normalize_supplemental_inputs(
                raw_supplemental,
                input_sha=input_sha,
                source=payload,
            )
        suite = "geometry_capture" in payload or "analysis_sources" in payload
        effective_case = (
            resolved_live_case
            or payload.get("modal_case")
            or (((payload.get("preflight_inputs") or {}).get("modal_participation") or {}).get("modal_case"))
            or "Modal"
        )
        stages = EnginePipelineRunner().run(payload, case=effective_case, run=run, input_sha=input_sha, suite=suite)
        mode = "LIVE_WHOLE_BUILDING" if (live_mode and whole_building) else (
            "OFFLINE_WHOLE_BUILDING" if whole_building else "OFFLINE_SUITE"
        )
        manifest = _emit_outputs(
            out_dir=out_dir,
            run_id=run.run_id,
            input_sha=input_sha,
            profile_id=profile_id or payload.get("model_profile"),
            mode=mode,
            stages=stages,
            report_metadata=meta,
            html_path=html_path,
            summary_html_path=summary_html_path,
            summary_json_path=summary_json_path,
            docx_template=docx_template,
            docx_out=docx_out,
            signoff_doc=signoff_doc,
            preflight_audit_fallback=audit,
            project_basis_sha256=basis_sha,
            project_basis_record=basis_record,
        )
        return 0, manifest

    # Live quick-suite mode (read-only ETABS).
    from .live_etabs import _with_etabs, read_quick_suite_from_running_etabs
    resolved_suite_case = case
    if strict_preflight:
        from .preflight_capture import capture_live_preflight_snapshot
        audit_scope = "upper" if scope == "all" else scope
        live_audit_mode = (
            "auto"
            if (isinstance(profile, str) and profile.strip().casefold() == "auto")
            else (
                "coefficient"
                if (isinstance(profile, str) and profile.strip().casefold() in ("coefficient", GENERIC_PROFILE_ID.casefold()))
                else "profile"
            )
        )
        snap = capture_live_preflight_snapshot(
            etabs_pid,
            profile=profile,
            mode=live_audit_mode,
            scope=audit_scope,
            include_response_tables=False,
            modal_case=case,
            sds=_optional_float(proj_params.get("SDS")),
            sd1=_optional_float(proj_params.get("SD1")),
            declared_d=_optional_float(proj_params.get("Dx") if "Dx" in proj_params else proj_params.get("D")),
            occupancy_class=occupancy_class,
            occupancy_min_n=occupancy_min_n,
            coupling_beam_role=effective_cb_role,
        )
        audit = snap.get("preflight_audit") or {}
        if audit.get("gate_decision") != "QUALIFIED_FOR_CALCULATION":
            return _preflight_exit_code(audit), {
                "status": "PREFLIGHT_BLOCKED",
                "profile_id": audit.get("profile_id"),
                "gate_decision": audit.get("gate_decision"),
                "status_counts": audit.get("status_counts"),
                "diagnostic_panel": audit.get("diagnostic_panel", []),
                "result_sha256": audit.get("result_sha256"),
                "formal_compliance": "NOT_PROVEN",
                "engineering_release": "NOT_READY",
            }
        if not resolved_suite_case:
            resolved_suite_case = (
                ((snap.get("snapshot") or {}).get("preflight_inputs") or {})
                .get("modal_participation", {})
                .get("modal_case")
            )
    if not resolved_suite_case:
        from .basis_probe import capture_basis_probe
        from .model_profile import resolve_model_profile
        from .phase2_capture import _resolve_live_modal_case_from_probe

        def _resolve_case(sap: Any) -> str:
            bp = capture_basis_probe(sap)
            prof_obj = (
                None
                if (not profile_id or profile_id == GENERIC_PROFILE_ID)
                else resolve_model_profile(profile_id)
            )
            return _resolve_live_modal_case_from_probe(
                bp,
                prof=prof_obj,
                scope="upper" if scope == "all" else scope,
            )

        resolved_suite_case = _with_etabs(etabs_pid, _resolve_case)
    payload = read_quick_suite_from_running_etabs(
        resolved_suite_case,
        with_vs04=True,
        process_id=etabs_pid,
        r08_parameters=dict(r08_parameters) if r08_parameters else None,
        model_profile=profile,
        include_preflight=True,
    )
    raw = (json.dumps(payload, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")
    prepared = None
    if proj_params:
        prepared = prepare_pipeline_source(raw, project_parameters=proj_params)
        raw, payload = prepared.raw, prepared.payload
    input_sha = sha256(raw).hexdigest()
    run = ReceiptRun(out_dir)
    run.archive_input(raw, expected_sha256=input_sha)
    if prepared is not None:
        prepared.archive_parent(run.root)
    stages = EnginePipelineRunner().run(payload, case=resolved_suite_case, run=run, input_sha=input_sha, suite=True)
    manifest = _emit_outputs(
        out_dir=out_dir,
        run_id=run.run_id,
        input_sha=input_sha,
        profile_id=payload.get("model_profile") or profile_id,
        mode="LIVE_SUITE",
        stages=stages,
        report_metadata=meta,
        html_path=html_path,
        summary_html_path=summary_html_path,
        summary_json_path=summary_json_path,
        docx_template=docx_template,
        docx_out=docx_out,
        signoff_doc=signoff_doc,
        project_basis_sha256=basis_sha,
        project_basis_record=basis_record,
    )
    return 0, manifest


__all__ = [
    "MANIFEST_SCHEMA",
    "load_project_basis_bundle",
    "merge_project_parameters",
    "merge_report_metadata",
    "parse_story_breakdown",
    "run_project",
    "ComboBookProfileError",
    "ModalCaptureError",
    "ModelProfileError",
    "SourceError",
]
