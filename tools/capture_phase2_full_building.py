from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from tbdy_next.etabs_source_gateway_windows import SourceError
from tbdy_next.phase2_capture import (
    DEFAULT_DESIGN_ASSIGNMENT,
    DEFAULT_REFERENCE_STATIC_CASES,
    OUTPUT_FILENAMES,
    _canonical_json_bytes,
    build_analysis_archive,
    build_column_axial_request,
    build_profile_design_assignment,
    extract_defined_case_names,
    run_phase2_capture,
    run_phase2_supplemental_capture,
    verify_cases_solved,
)

__all__ = [
    "DEFAULT_DESIGN_ASSIGNMENT",
    "DEFAULT_REFERENCE_STATIC_CASES",
    "OUTPUT_FILENAMES",
    "_canonical_json_bytes",
    "build_analysis_archive",
    "build_column_axial_request",
    "build_profile_design_assignment",
    "extract_defined_case_names",
    "main",
    "run_phase2_capture",
    "run_phase2_supplemental_capture",
    "verify_cases_solved",
]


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
    parser.add_argument("--include-soil-gravity", action="store_true")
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
                include_soil_gravity=args.include_soil_gravity,
            )
        print(json.dumps(summary, sort_keys=True, separators=(",", ":")))
        return 0
    except (SourceError, ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
