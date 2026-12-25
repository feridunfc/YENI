from __future__ import annotations

import argparse
import json
import sys
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from typing import Any, Mapping

_SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from tbdy_next.archive_blobs import archive_bytes
from tbdy_next.basis_probe import capture_basis_probe
from tbdy_next.engineering.analysis_archive import (
    SCHEMA as SOLVER_ARCHIVE_SCHEMA,
    normalize_solver_archive,
)
from tbdy_next.engineering.analysis_setup import audit_model_analysis_setup
from tbdy_next.engineering.column_axial import column_strength_plan
from tbdy_next.engineering.design_assignments import design_assignments
from tbdy_next.etabs_source_gateway_windows import (
    SourceError,
    capture_assigned_pier_forces,
    save_new,
)
from tbdy_next.live_etabs import (
    _prepare_etabs_session,
    _with_etabs,
    read_quick_suite_from_running_etabs,
)
from tbdy_next.model_profile import resolve_model_profile
from tbdy_next.phase2_supplemental_capture import capture_phase2_supplemental_bundle
from tbdy_next.receipts import ReceiptRun
from tbdy_next.wall_modal_capture import _native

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
) -> tuple[dict[str, Any], tuple[str, ...]]:
    if scope not in ("upper", "lower", "all"):
        raise ValueError(f"UNSUPPORTED_DESIGN_SCOPE:{scope}")
    combo_book_profile = model_profile["combo_book_profile"]
    if combo_book_profile == "YENI_DESIGN_GROUPS_V1":
        if scope != "upper":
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
    if not ductile or not gravity:
        raise ValueError("PROFILE_DESIGN_GROUPS_INCOMPLETE")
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
    return {
        "mode": "SUPPLEMENTAL_ONLY",
        "parent_run_dir": str(parent_run_dir.resolve()),
        "out_dir": str(out_dir.resolve()),
        "parent_input_sha256": parent_sha,
        "manifest_sha256": bundle["manifest"]["payload_sha256"],
        "table_summary": bundle["manifest"]["table_summary"],
        "table_queries_not_found": bundle["manifest"]["table_queries_not_found"],
        "engineering_release": "NOT_READY",
    }


def run_phase2_capture(
    *,
    etabs_pid: int | None,
    out_dir: Path,
    modal_case: str = "Modal",
    wall_modes: bool = True,
    with_supplemental: bool = False,
    sidecar_dir: Path | None = None,
    design_assignment: dict[str, Any] | None = None,
    reference_static_cases: tuple[str, ...] = DEFAULT_REFERENCE_STATIC_CASES,
    model_profile: str | None = None,
    r08_parameters: Mapping[str, Any] | None = None,
    design_scope: str = "upper",
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    is_auto = isinstance(model_profile, str) and model_profile.strip().casefold() == "auto"
    prof = None if (model_profile is None or is_auto) else resolve_model_profile(model_profile)

    def _preprobe(sap: Any) -> dict[str, Any]:
        filename, _, _ = _prepare_etabs_session(sap, etabs_pid)
        active_prof = prof
        if is_auto:
            from tbdy_next.preflight_capture import detect_live_model_profile
            det = detect_live_model_profile(sap)
            if det["status"] != "MATCHED" or not det.get("profile_id"):
                raise ValueError(f"MODEL_PROFILE_AUTO_DETECT_{det['status']}")
            active_prof = resolve_model_profile(det["profile_id"])
        probe = capture_basis_probe(sap)
        spec_cases = (
            {
                active_prof["case_roles"]["spectrum_case_x"],
                active_prof["case_roles"]["spectrum_case_y"],
            }
            if active_prof is not None
            else {"RSX", "RSY"}
        )
        required = extract_defined_case_names(probe) | {modal_case} | spec_cases
        verify_cases_solved(sap, required)
        return {"model_filename": filename, "basis_probe": probe, "profile": active_prof}

    pre = _with_etabs(etabs_pid, _preprobe)
    prof = pre["profile"]

    if prof is not None and design_assignment is None:
        design_assignment, reference_static_cases = build_profile_design_assignment(
            pre["basis_probe"],
            model_profile=prof,
            scope=design_scope,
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
        quick_kwargs["model_profile"] = prof["id"]
        quick_kwargs["include_preflight"] = True

    payload = read_quick_suite_from_running_etabs(modal_case, **quick_kwargs)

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
        )

    result_summary: dict[str, Any] = {
        "run_id": run.run_id,
        "run_dir": str(run.root.resolve()),
        "model_filename": pre["model_filename"],
        "observed_edb_sha256": archive["observed_edb_sha256"],
        "parent_input_sha256": parent_sha,
        "combination_graph_sha256": request["combination_graph_sha256"],
        "wall_modes": wall_modes,
        **extra,
    }
    if prof is not None:
        result_summary["model_profile"] = prof["id"]
    return result_summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Capture canonical Phase 2 ETABS inputs via existing tbdy_next modules."
    )
    parser.add_argument("--etabs-pid", type=int, default=None)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--case", dest="modal_case", type=str, default="Modal")
    parser.add_argument("--no-wall-modes", action="store_true")
    parser.add_argument("--with-supplemental", action="store_true")
    parser.add_argument("--supplemental-only", action="store_true")
    parser.add_argument("--parent-run-dir", type=Path, default=None)
    parser.add_argument("--sidecar-dir", type=Path, default=None)
    parser.add_argument("--profile", dest="model_profile", type=str, default=None)
    parser.add_argument("--scope", dest="design_scope", choices=("upper", "lower", "all"), default="upper")
    parser.add_argument("--r08-r", type=float, default=None)
    parser.add_argument("--r08-d", type=float, default=None)
    parser.add_argument("--r08-ch", type=float, default=None)

    args = parser.parse_args(argv)

    try:
        if args.etabs_pid is not None and args.etabs_pid < 1:
            raise ValueError("--etabs-pid must be >= 1")

        if args.supplemental_only:
            if args.parent_run_dir is None:
                raise ValueError("--parent-run-dir is required with --supplemental-only")
            summary = run_phase2_supplemental_capture(
                etabs_pid=args.etabs_pid,
                parent_run_dir=args.parent_run_dir,
                out_dir=args.out,
            )
        else:
            r08_params = {
                k: v for k, v in (("R", args.r08_r), ("D", args.r08_d), ("Ch", args.r08_ch))
                if v is not None
            } or None
            summary = run_phase2_capture(
                etabs_pid=args.etabs_pid,
                out_dir=args.out,
                modal_case=args.modal_case,
                wall_modes=not args.no_wall_modes,
                with_supplemental=args.with_supplemental,
                sidecar_dir=args.sidecar_dir,
                model_profile=args.model_profile,
                r08_parameters=r08_params,
                design_scope=args.design_scope,
            )
        print(json.dumps(summary, sort_keys=True, separators=(",", ":")))
        return 0
    except (SourceError, ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
