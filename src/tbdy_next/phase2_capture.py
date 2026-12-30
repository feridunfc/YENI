"""Wheel-safe Phase 2 live ETABS capture orchestration helpers.

Single owner for Phase 2 capture helpers shared by both ``tbdy_next run-project``
and ``tools/capture_phase2_full_building.py``. Performs zero structural
calculation and preserves read-only ETABS session invariants.
"""
from __future__ import annotations

from base64 import b64encode
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from typing import Any, Mapping

from .archive_blobs import archive_bytes
from .basis_probe import capture_basis_probe
from .engineering.analysis_archive import (
    SCHEMA as SOLVER_ARCHIVE_SCHEMA,
    normalize_solver_archive,
)
from .engineering.analysis_setup import audit_model_analysis_setup
from .engineering.column_axial import column_strength_plan
from .engineering.design_assignments import design_assignments
from .etabs_source_gateway_windows import (
    SourceError,
    capture_assigned_pier_forces,
    save_new,
)
from .live_etabs import (
    _prepare_etabs_session,
    _with_etabs,
    read_quick_suite_from_running_etabs,
)
from .model_profile import (
    GENERIC_RUNTIME_PROFILE_ID,
    derive_generic_runtime_profile,
    resolve_model_profile,
)
from .phase2_supplemental_capture import capture_phase2_supplemental_bundle
from .receipts import ReceiptRun
from .wall_modal_capture import _native

DEFAULT_DESIGN_ASSIGNMENT = {
    "profile": "YENI_DESIGN_GROUPS_V1",
    "scope": "upper",
    "groups": {
        "ductile": [
            "Duct_SeisX",
            "Duct_SeisX_Soil",
            "Duct_SeisX_Up",
            "Duct_SeisX_UpSoil",
            "Duct_SeisY",
            "Duct_SeisY_Soil",
            "Duct_SeisY_Up",
            "Duct_SeisY_UpSoil",
        ],
        "gravity": ["Grav_TempNeg", "Grav_TempPos", "Grav_Ult"],
    },
}

DEFAULT_REFERENCE_STATIC_CASES = ("LC_EQX", "LC_EQY")
OUTPUT_FILENAMES = ("input.source", "analysis_archive.json", "pier_forces.json")


def _canonical_json_bytes(obj: Any) -> bytes:
    return json.dumps(
        obj,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def extract_defined_case_names(basis_probe: dict[str, Any]) -> set[str]:
    rows = (
        basis_probe.get("table_reads", {})
        .get("Load Case Definitions - Summary", {})
        .get("rows", [])
    )
    names: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = row.get("Name")
        if isinstance(name, str):
            stripped = name.strip()
            if stripped:
                names.add(stripped)
    return names


def verify_cases_solved(sap: Any, required_cases: set[str]) -> dict[str, int]:
    n, names, flags = _native(sap.Analyze.GetCaseStatus(0, [], []), "GetCaseStatus")
    status = dict(zip(names, flags, strict=True))
    if len(status) != n:
        raise SourceError("CASE_STATUS_COUNT_MISMATCH")
    unsolved = sorted(c for c in required_cases if status.get(c) != 4)
    if unsolved:
        raise SourceError(
            "UNSOLVED_LOAD_CASES: "
            + ", ".join(unsolved)
            + " (run all load cases in ETABS first)"
        )
    return {c: status[c] for c in sorted(required_cases)}


def build_profile_design_assignment(
    basis_probe: dict[str, Any],
    *,
    model_profile: Mapping[str, Any],
    scope: str = "upper",
    include_soil_gravity: bool = False,
) -> tuple[dict[str, Any], tuple[str, ...]]:
    if scope not in ("upper", "lower", "all"):
        raise ValueError(f"UNSUPPORTED_DESIGN_SCOPE:{scope}")
    combo_book_profile = model_profile["combo_book_profile"]
    if combo_book_profile == "YENI_DESIGN_GROUPS_V1":
        if include_soil_gravity:
            raise ValueError("PROFILE_SOIL_GROUP_MISSING")
        # Mode A defines only upper design groups. `--scope all` uses that
        # supported upper assignment; `lower` stays fail-closed.
        if scope == "lower":
            raise ValueError("PROFILE_DESIGN_GROUPS_INCOMPLETE")
        return deepcopy(DEFAULT_DESIGN_ASSIGNMENT), DEFAULT_REFERENCE_STATIC_CASES
    setup = audit_model_analysis_setup(basis_probe)
    assigned = design_assignments(setup, profile=combo_book_profile)
    defaults = assigned.get("defaults") or {}
    upper = defaults.get("upper") or {}
    lower = defaults.get("lower") or {}
    upper_ductile = sorted(upper.get("ductile") or upper.get("ductile_upper") or ())
    lower_ductile = sorted(lower.get("ductile") or lower.get("ductile_lower") or ())
    upper_gravity = sorted(upper.get("gravity") or ())
    lower_gravity = sorted(lower.get("gravity") or upper_gravity)
    if scope == "upper":
        ductile, gravity = upper_ductile, upper_gravity
    elif scope == "lower":
        ductile, gravity = lower_ductile, lower_gravity
    else:
        if not lower_ductile or not upper_ductile:
            raise ValueError("PROFILE_DESIGN_GROUPS_INCOMPLETE")
        ductile = sorted(set(upper_ductile) | set(lower_ductile))
        gravity = sorted(set(upper_gravity) | set(lower_gravity))
    if include_soil_gravity:
        if scope == "upper":
            soil_combos = sorted(upper.get("soil") or ())
        elif scope == "lower":
            soil_combos = sorted(lower.get("soil") or upper.get("soil") or ())
        else:
            soil_combos = sorted(set(upper.get("soil") or ()) | set(lower.get("soil") or ()))
        if not soil_combos:
            raise ValueError("PROFILE_SOIL_GROUP_MISSING")
        gravity = sorted(set(gravity) | set(soil_combos))
    if not ductile or not gravity:
        raise ValueError("PROFILE_DESIGN_GROUPS_INCOMPLETE")
    eq_cases = model_profile.get("equivalent_static_cases")
    if not isinstance(eq_cases, Mapping):
        eq_cases = (model_profile.get("case_roles") or {}).get("equivalent_static_cases")
    ref_static_cases = tuple(eq_cases.values()) if isinstance(eq_cases, Mapping) else ()
    return (
        {
            "profile": combo_book_profile,
            "scope": scope,
            "groups": {"ductile": ductile, "gravity": gravity},
        },
        ref_static_cases,
    )


def build_column_axial_request(
    model_filename: str,
    basis_probe: dict[str, Any],
    *,
    base_run_id: str = "PHASE2-BASE-PROBE",
    design_assignment: dict[str, Any] | None = None,
    reference_static_cases: tuple[str, ...] = DEFAULT_REFERENCE_STATIC_CASES,
) -> dict[str, Any]:
    setup = audit_model_analysis_setup(basis_probe)

    if not setup.get("definition_coverage_known") or not setup.get(
        "typed_graph_source_sha256"
    ):
        raise ValueError("COMBINATION_DEFINITIONS_UNVERIFIED")

    assignment = deepcopy(
        DEFAULT_DESIGN_ASSIGNMENT if design_assignment is None else design_assignment
    )
    combinations = sorted(
        {name for group in assignment["groups"].values() for name in group}
    )

    missing_combos = sorted(
        set(combinations) - set(setup["defined_combination_names"])
    )
    if missing_combos:
        raise ValueError(
            "ASSIGNED_COMBINATIONS_MISSING: " + ", ".join(missing_combos)
        )

    missing_cases = sorted(
        set(reference_static_cases) - extract_defined_case_names(basis_probe)
    )
    if missing_cases:
        raise ValueError(
            "REFERENCE_STATIC_CASES_MISSING: " + ", ".join(missing_cases)
        )

    request: dict[str, Any] = {
        "base_run_id": base_run_id,
        "base_input_sha256": sha256(_canonical_json_bytes(basis_probe)).hexdigest(),
        "model_filename": model_filename,
        "combination_source": "ASSIGNED_DESIGN",
        "combinations": combinations,
        "design_assignment": assignment,
        "combination_graph_sha256": setup["typed_graph_source_sha256"],
        "pmm_member": "ALL",
    }
    if reference_static_cases:
        request["reference_static_cases"] = sorted(reference_static_cases)
    return request


def _is_text_export(data: bytes) -> bool:
    return bool(data) and not data.startswith(b"ETABS ") and b"\x00" not in data[:4096]


def build_analysis_archive(
    model_path: Path,
    source_data_sha256: str,
    *,
    sidecar_dir: Path | None = None,
) -> dict[str, Any]:
    def _resolve_artifact(ext: str) -> Path:
        primary = model_path.with_suffix(ext)
        if primary.exists():
            return primary
        if sidecar_dir is not None:
            sidecar = sidecar_dir / (model_path.stem + ext)
            if sidecar.exists():
                return sidecar
            raise FileNotFoundError(sidecar)
        raise FileNotFoundError(primary)

    edb_bytes = _resolve_artifact(".EDB").read_bytes()
    log_bytes = _resolve_artifact(".LOG").read_bytes()

    export_candidates: list[Path] = [
        model_path.with_suffix(".e2k"),
        model_path.with_suffix(".$et"),
    ]
    if sidecar_dir is not None:
        export_candidates.extend(
            [
                sidecar_dir / (model_path.stem + ".e2k"),
                sidecar_dir / (model_path.stem + ".$et"),
            ]
        )

    et_bytes: bytes | None = None
    any_candidate_existed = False
    for candidate in export_candidates:
        if not candidate.exists():
            continue
        any_candidate_existed = True
        candidate_bytes = candidate.read_bytes()
        if _is_text_export(candidate_bytes):
            et_bytes = candidate_bytes
            break

    if et_bytes is None:
        if any_candidate_existed:
            raise ValueError("MODEL_EXPORT_IS_BINARY_NOT_TEXT_E2K")
        raise FileNotFoundError(model_path.with_suffix(".$et"))

    doc: dict[str, Any] = {
        "schema": SOLVER_ARCHIVE_SCHEMA,
        "source_data_sha256": source_data_sha256,
        "observed_edb_sha256": sha256(edb_bytes).hexdigest(),
        "log_base64": b64encode(log_bytes).decode("ascii"),
        "model_export_base64": b64encode(et_bytes).decode("ascii"),
    }
    return normalize_solver_archive(doc, source_data_sha256=source_data_sha256)


def run_phase2_supplemental_capture(
    *,
    etabs_pid: int | None,
    parent_run_dir: Path,
    out_dir: Path,
    max_rows: int = 2_000_000,
    slab_rebar_map: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Capture missing Phase 2 supplemental tables against an existing sealed capture."""
    parent_input_path = parent_run_dir / "input.source"
    archive_path = parent_run_dir / "analysis_archive.json"
    if not parent_input_path.is_file():
        raise FileNotFoundError(parent_input_path)
    if not archive_path.is_file():
        raise FileNotFoundError(archive_path)

    raw = archive_bytes(parent_input_path)
    parent_sha = sha256(raw).hexdigest()
    parent_payload = json.loads(raw.decode("utf-8"))
    archive = json.loads(archive_path.read_text(encoding="utf-8"))

    def _run(sap: Any) -> dict[str, dict[str, Any]]:
        _prepare_etabs_session(sap, etabs_pid)
        return capture_phase2_supplemental_bundle(
            sap,
            parent_payload,
            parent_sha,
            archive,
            max_rows=max_rows,
        )

    bundle = _with_etabs(etabs_pid, _run)
    out_dir.mkdir(parents=True, exist_ok=True)
    save_new(out_dir / "equivalent_static_tables.json", bundle["equivalent_static_tables"])
    save_new(out_dir / "phase2_beam_sls_forces.json", bundle["beam_sls_forces"])
    save_new(out_dir / "phase2_shell_diaphragm_raft.json", bundle["shell_diaphragm_raft"])
    save_new(out_dir / "phase2_supplemental_manifest.json", bundle["manifest"])
    from .engineering.phase2_supplemental_binder import bind_phase2_sls_shell_inputs
    sls_inputs = bind_phase2_sls_shell_inputs(
        parent_payload,
        parent_sha,
        bundle["beam_sls_forces"],
        bundle["shell_diaphragm_raft"],
        equivalent_static_capture=bundle["equivalent_static_tables"],
        slab_rebar_map=slab_rebar_map,
    )
    save_new(out_dir / "phase2_sls_shell_inputs.json", sls_inputs)
    return {
        "mode": "SUPPLEMENTAL_ONLY",
        "parent_run_dir": str(parent_run_dir.resolve()),
        "out_dir": str(out_dir.resolve()),
        "parent_input_sha256": parent_sha,
        "manifest_sha256": bundle["manifest"]["payload_sha256"],
        "sls_shell_inputs_sha256": sls_inputs.get("payload_sha256"),
        "sls_shell_summary": sls_inputs.get("summary"),
        "table_summary": bundle["manifest"]["table_summary"],
        "table_queries_not_found": bundle["manifest"]["table_queries_not_found"],
        "engineering_release": "NOT_READY",
    }


def _resolve_live_modal_case_from_probe(
    basis_probe: Mapping[str, Any],
    *,
    prof: Mapping[str, Any] | None = None,
    scope: str = "upper",
) -> str:
    """Resolve active scope's modal case from Response Spectrum -> ModalCase (fail-closed)."""
    reads = basis_probe.get("table_reads") or {}
    spec_rows = (reads.get("Load Case Definitions - Response Spectrum") or {}).get("rows") or ()
    summary_rows = (reads.get("Load Case Definitions - Summary") or {}).get("rows") or ()
    defined = extract_defined_case_names(dict(basis_probe))
    spec_modal_map = {
        str(r["Name"]).strip(): str(r["ModalCase"]).strip()
        for r in spec_rows
        if isinstance(r, Mapping) and r.get("Name") and r.get("ModalCase") not in (None, "", "None")
    }
    if prof is not None:
        ts = prof.get("two_stage_basement_spectrum")
        if scope == "lower" and isinstance(ts, Mapping):
            target_specs = (ts["lower_x"], ts["lower_y"])
        else:
            roles = prof["case_roles"]
            target_specs = (roles["spectrum_case_x"], roles["spectrum_case_y"])
        modals = [spec_modal_map[s] for s in target_specs if s in spec_modal_map]
        distinct = sorted(set(modals))
        if len(distinct) == 1:
            return distinct[0]
        if len(distinct) > 1:
            raise ValueError("MODAL_CASE_AMBIGUOUS:" + ",".join(distinct))
    else:
        modals = [
            str(r["ModalCase"]).strip()
            for r in spec_rows
            if isinstance(r, Mapping)
            and str(r.get("LoadName") or "").strip() in ("U1", "U2")
            and r.get("ModalCase") not in (None, "", "None")
        ]
        distinct = sorted(set(modals))
        if len(distinct) == 1:
            return distinct[0]
        if len(distinct) > 1:
            raise ValueError("MODAL_CASE_AMBIGUOUS:" + ",".join(distinct))
    if "Modal" in defined:
        return "Modal"
    modal_summary = [
        str(r["Name"]).strip()
        for r in summary_rows
        if isinstance(r, Mapping) and r.get("Name") and "modal" in str(r.get("Type") or "").casefold()
    ]
    if len(modal_summary) == 1:
        return modal_summary[0]
    raise ValueError("MODAL_CASE_AMBIGUOUS_OR_MISSING")


def run_phase2_capture(
    *,
    etabs_pid: int | None,
    out_dir: Path,
    modal_case: str | None = None,
    wall_modes: bool = True,
    with_supplemental: bool = False,
    sidecar_dir: Path | None = None,
    design_assignment: dict[str, Any] | None = None,
    reference_static_cases: tuple[str, ...] = DEFAULT_REFERENCE_STATIC_CASES,
    model_profile: str | None = None,
    r08_parameters: Mapping[str, Any] | None = None,
    design_scope: str = "upper",
    include_soil_gravity: bool = False,
    slab_rebar_map: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    is_auto = isinstance(model_profile, str) and model_profile.strip().casefold() == "auto"
    is_coeff = isinstance(model_profile, str) and model_profile.strip().casefold() in (
        "coefficient",
        GENERIC_RUNTIME_PROFILE_ID.casefold(),
    )
    prof = None if (model_profile is None or is_auto or is_coeff) else resolve_model_profile(model_profile)

    def _preprobe(sap: Any) -> dict[str, Any]:
        from .preflight_capture import capture_preflight_on_sap, detect_live_model_profile

        filename, _, _ = _prepare_etabs_session(sap, etabs_pid)
        active_prof = prof
        if is_coeff:
            pf_generic = capture_preflight_on_sap(
                sap,
                prof=None,
                mode="coefficient",
                scope=design_scope if design_scope in ("upper", "lower") else "upper",
                include_response_tables=False,
                process_id=etabs_pid,
                modal_case=modal_case,
            )
            active_prof = derive_generic_runtime_profile(pf_generic["snapshot"])
        elif is_auto:
            det = detect_live_model_profile(sap)
            if det["status"] == "MATCHED" and det.get("profile_id"):
                active_prof = resolve_model_profile(det["profile_id"])
            elif det["status"] == "UNMATCHED":
                pf_generic = capture_preflight_on_sap(
                    sap,
                    prof=None,
                    mode="coefficient",
                    scope=design_scope if design_scope in ("upper", "lower") else "upper",
                    include_response_tables=False,
                    process_id=etabs_pid,
                    modal_case=modal_case,
                )
                active_prof = derive_generic_runtime_profile(pf_generic["snapshot"])
            else:
                raise ValueError(f"MODEL_PROFILE_AUTO_DETECT_{det['status']}")
        probe = capture_basis_probe(sap)
        resolved_modal = (
            modal_case.strip()
            if isinstance(modal_case, str) and modal_case.strip()
            else _resolve_live_modal_case_from_probe(probe, prof=active_prof, scope=design_scope)
        )
        spec_cases = (
            {
                active_prof["case_roles"]["spectrum_case_x"],
                active_prof["case_roles"]["spectrum_case_y"],
            }
            if active_prof is not None
            else {"RSX", "RSY"}
        )
        required = extract_defined_case_names(probe) | {resolved_modal} | spec_cases
        verify_cases_solved(sap, required)
        return {"model_filename": filename, "basis_probe": probe, "profile": active_prof, "modal_case": resolved_modal}

    pre = _with_etabs(etabs_pid, _preprobe)
    prof = pre["profile"]
    effective_modal_case = pre["modal_case"]

    if prof is not None and design_assignment is None:
        design_assignment, reference_static_cases = build_profile_design_assignment(
            pre["basis_probe"],
            model_profile=prof,
            scope=design_scope,
            include_soil_gravity=include_soil_gravity,
        )

    request = build_column_axial_request(
        pre["model_filename"],
        pre["basis_probe"],
        design_assignment=design_assignment,
        reference_static_cases=reference_static_cases,
    )

    quick_kwargs: dict[str, Any] = {
        "with_vs04": True,
        "process_id": etabs_pid,
        "column_axial_request": request,
    }
    if r08_parameters is not None:
        quick_kwargs["r08_parameters"] = dict(r08_parameters)
    if prof is not None:
        quick_kwargs["model_profile"] = (
            prof if prof["id"] == GENERIC_RUNTIME_PROFILE_ID else prof["id"]
        )
        quick_kwargs["include_preflight"] = True

    payload = read_quick_suite_from_running_etabs(effective_modal_case, **quick_kwargs)

    plan = column_strength_plan(payload, request)
    if plan["blockers"]:
        raise SourceError(
            "COLUMN_AXIAL_PLAN_BLOCKED: " + ", ".join(plan["blockers"])
        )
    if not (payload.get("column_axial") or {}).get("force_source"):
        raise SourceError("COLUMN_AXIAL_FORCE_SOURCE_MISSING")

    raw = _canonical_json_bytes(payload)
    parent_sha = sha256(raw).hexdigest()
    run = ReceiptRun(out_dir)
    run.archive_input(raw, expected_sha256=parent_sha)

    archive = build_analysis_archive(
        Path(pre["model_filename"]),
        parent_sha,
        sidecar_dir=sidecar_dir,
    )
    save_new(run.root / "analysis_archive.json", archive)

    pier = _with_etabs(
        etabs_pid,
        lambda sap: capture_assigned_pier_forces(
            sap,
            etabs_pid,
            payload,
            parent_sha,
            wall_modes=wall_modes,
        ),
    )
    save_new(run.root / "pier_forces.json", pier)

    extra: dict[str, Any] = {}
    if with_supplemental:
        sup_dir = run.root / "supplemental"
        extra["supplemental"] = run_phase2_supplemental_capture(
            etabs_pid=etabs_pid,
            parent_run_dir=run.root,
            out_dir=sup_dir,
            slab_rebar_map=slab_rebar_map,
        )

    result_summary: dict[str, Any] = {
        "run_id": run.run_id,
        "run_dir": str(run.root.resolve()),
        "model_filename": pre["model_filename"],
        "observed_edb_sha256": archive["observed_edb_sha256"],
        "parent_input_sha256": parent_sha,
        "combination_graph_sha256": request["combination_graph_sha256"],
        "modal_case": effective_modal_case,
        "wall_modes": wall_modes,
        **extra,
    }
    if prof is not None:
        result_summary["model_profile"] = prof["id"]
    if include_soil_gravity:
        result_summary["include_soil_gravity"] = True
    return result_summary
