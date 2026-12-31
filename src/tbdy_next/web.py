"""Local VS01 web UI: explicit, user-triggered Windows ETABS connection.

A live POST captures one modal table on a COM-initialized worker, then uses the
same owned schema, modal and receipt functions as the CLI. Never saves or runs
ETABS analysis; localhost only. Existing offline import remains optional.
"""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
from html import escape
import ntpath
import os
import socket
import subprocess
from threading import Lock, Thread
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
import json
from pathlib import Path
import re
from typing import Any, Mapping
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from .wall_batch_source import LIVE_CAPTURE_LOCK as _LIVE_CAPTURE_LOCK, read_missing_wall_forces
from . import __version__
from .check_labels import display_check_group
from .live_etabs import CAPTURE_UNIT_CODE, CAPTURE_UNIT_LABEL, EtabsConnectionError, EtabsUnitsError
from .modal import evaluate_modal_mass
from .archive_blobs import archive_bytes
from .history import _MAX_SOURCE_BYTES, modal_history, modal_source_table, quick_history
from .quick_checks import check_registry, evaluate_geometry_capture
from .next_checks import evaluate_next_capture
from .analysis_sources import review_analysis_sources
from .analysis_numerics import evaluate_analysis_numerics
from .normative_basis import review_normative_readiness
from .live_source_pipeline import evaluate_single_run_source_pipeline
from .member_groups import material_member_groups
from .reporting import ReportUnavailable, build_complete_report, build_printable_html
from .receipts import ReceiptRun, receipt_paths
from .schema import review_modal_schema
from .source import SourceError, parse_modal_capture, review_preflight

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
_RUN_ID_PATTERN = re.compile(r"RUN-[a-f0-9]{32}\Z")
_JOB_ID_PATTERN = re.compile(r"REM2?-[a-f0-9]{16}\Z")


def _is_allowed_local_origin(headers: Mapping[str, Any], bound_port: int) -> bool:
    """Allow only loopback Host/Origin pairs matching the bound server port."""
    if headers.get("Sec-Fetch-Site") == "cross-site":
        return False
    host = str(headers.get("Host") or "").strip().casefold()
    allowed_hosts = {
        f"127.0.0.1:{bound_port}",
        f"localhost:{bound_port}",
        f"[::1]:{bound_port}",
    }
    if host and host not in allowed_hosts:
        return False
    origin = headers.get("Origin")
    if origin:
        if not host or str(origin).strip().casefold() != f"http://{host}":
            return False
    return True


def _resolve_run_preflight_audit(report: Mapping[str, Any]) -> dict[str, Any]:
    """Resolve sealed pre-flight audit + Blood Panel diagnostic rows without mutating source."""
    from .engineering.model_audit_gate import audit_tbdy_model_by_coefficients
    from .engineering.preflight_diagnostics import build_diagnostic_panel
    from .report_projection_labels import remap_diagnostic_panel_row

    raw = report.get("preflight_model_audit")
    if not isinstance(raw, Mapping):
        recon = report.get("analysis_setup_reconciliation")
        if isinstance(recon, Mapping):
            raw = recon.get("preflight_model_audit")
    if isinstance(raw, Mapping) and raw.get("checks"):
        panel = raw.get("diagnostic_panel")
        if not isinstance(panel, list) or not panel:
            panel = build_diagnostic_panel(raw)
        panel = [remap_diagnostic_panel_row(item) for item in panel if isinstance(item, Mapping)]
        return {
            **dict(raw),
            "diagnostic_panel": panel,
            "formal_compliance": "NOT_PROVEN",
            "engineering_release": "NOT_READY",
        }
    snap = report.get("source_snapshot")
    if isinstance(snap, Mapping):
        return audit_tbdy_model_by_coefficients(snap)
    fallback_checks = [
        {
            "id": "lock_units_generation",
            "status": "HOLD",
            "reasons": ["CAPTURE_METADATA_MISSING"],
            "details": {},
        }
    ]
    return {
        "schema": "tbdy.next.preflight-model-audit.v1",
        "profile_id": "UNAVAILABLE",
        "mode": "READ_ONLY_FALLBACK",
        "scope": "upper",
        "check_count": len(fallback_checks),
        "status_counts": {"HOLD": 1},
        "checks": fallback_checks,
        "diagnostic_panel": build_diagnostic_panel(fallback_checks),
        "gate_decision": "HOLD_MISSING_INPUT",
        "eligible_for_calculation": False,
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }


def _parse_rebar_selection_spec(raw_value: Any, kind: str) -> dict[str, Any] | None:
    from .engineering.design_scenario import normalize_selection_overrides

    if isinstance(raw_value, str):
        if len(raw_value) > 32_000:
            raise ValueError(f"Rebar selection payload too large: {kind}")
        parsed = "default" if raw_value.strip().lower() in ("default", "true", "1") else json.loads(raw_value)
    else:
        parsed = raw_value
    key = kind + "_selection"
    return normalize_selection_overrides({key: parsed})[key]


def _execute_and_reply_live_payload(
    handler: Any,
    output_root: Path,
    payload: dict[str, Any],
    case: str,
    *,
    suite: bool,
    source_raw: bytes | None = None,
    source_directory: Path | None = None,
    selection_overrides: Mapping[str, Any] | None = None,
    scenario_request: Mapping[str, Any] | None = None,
    project_parameters: Mapping[str, Any] | None = None,
    confirm_project_profile: str | None = None,
    whole_building: bool = False,
    pier_forces: Mapping[str, Any] | None = None,
    wall_hinge_aggregate_storeys: list[str] | None = None,
    maximum_aggregate_mm: float | None = None,
    verified_run_id: str | None = None,
) -> None:
    from .engineering.design_scenario import prepare_pipeline_source

    raw = (source_raw if source_raw is not None else
           json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    if len(raw) > _MAX_SOURCE_BYTES:
        handler.reply(422, {"status": "CAPTURE_REJECTED", "reason": "ETABS_SOURCE_ARCHIVE_TOO_LARGE"})
        return
    try:
        prepared = prepare_pipeline_source(raw, source_directory=source_directory,
                                           selection_overrides=selection_overrides, request=scenario_request,
                                           whole_building=whole_building, project_parameters=project_parameters,
                                           confirm_project_profile=confirm_project_profile, pier_forces=pier_forces,
                                           wall_hinge_aggregate_storeys=wall_hinge_aggregate_storeys,
                                           maximum_aggregate_mm=maximum_aggregate_mm)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        handler.reply(422, {"status": "REJECTED", "reason": str(exc), "engineering_release": "NOT_READY"})
        return
    raw, payload = prepared.raw, prepared.payload
    input_sha = sha256(raw).hexdigest()
    if verified_run_id is not None:
        try:
            if (not whole_building or not isinstance(verified_run_id,str)
                    or _RUN_ID_PATTERN.fullmatch(verified_run_id) is None):
                raise ValueError("EXACT_VERIFIED_BUILDING_RUN_REQUIRED")
            from .engineering.building_stage_graph import verified_projection
            directory = output_root / verified_run_id
            from .archive_blobs import _direct
            if not _direct(directory) or not directory.is_dir():
                raise ValueError("VERIFIED_BUILDING_RUN_UNAVAILABLE")
            projection = verified_projection(directory, input_sha, case)
            from .engineering.pipeline_snapshot import _digest
            projection["runner_arguments"]={"case":case,"suite":suite,"input_sha256":input_sha,
                                            "prepared_payload_sha256":_digest(payload)}
        except (OSError, ValueError, KeyError, TypeError) as exc:
            handler.reply(422, {"status":"REJECTED","reason":str(exc)})
            return
        handler.reply(200, {"run_id":verified_run_id,"stage_projection":projection,
                            "source":"VERIFIED_SAME_METHOD_ARCHIVE","engineering_release":"NOT_READY"})
        return
    run = ReceiptRun(output_root)
    run.archive_input(raw, expected_sha256=input_sha)
    prepared.archive_parent(run.root)
    try:
        # One owner for stage order: engineering/pipeline.py (registry + runner).
        from .engineering.pipeline import EnginePipelineRunner
        stages = EnginePipelineRunner().run(payload, case=case, run=run, input_sha=input_sha, suite=suite)
        if confirm_project_profile is not None:
            from .engineering.seismic_input_review import require_reviewable
            require_reviewable(stages["report_evidence"]["seismic_project_profile"], confirm_project_profile)
        result, geometry, extra = stages["result"], stages["geometry"], stages["extra"]
        vs04, vs04_numerics = stages["vs04"], stages["vs04_numerics"]
        vs04_readiness, vs04_pipeline = stages["vs04_readiness"], stages["vs04_pipeline"]
        story_drift, analysis_setup = stages["story_drift"], stages["analysis_setup"]
        analysis_setup_reconciliation = stages.get("analysis_setup_reconciliation")
        column_axial, column_pmm = stages["column_axial"], stages["column_pmm"]
        column_gates, beam_r10, r10_live = stages["column_gates"], stages.get("beam_r10"), stages["r10_live"]
        r08_second_order, r08_local_slenderness = stages["r08_second_order"], stages.get("r08_local_slenderness")
        r14_closure = stages.get("r14_closure")
        axial_ledger = stages["report_evidence"].get("column_axial_expected_instances")
        pmm_scope = stages["report_evidence"].get("column_pmm_expected_instances")
        meta = payload.get("capture_metadata") or {}
        handler.reply(200, {
            "run_id": run.run_id, "result": result,
            "seismic_project_profile": stages["report_evidence"].get("seismic_project_profile"),
            "engine_snapshot": stages["engine_snapshot"],
            **({"stage_projection":stages["stage_projection"]} if "stage_projection" in stages else {}),
            **({"building_design": stages["building_design"]} if stages.get("building_design") is not None else {}),
            "model_name": ntpath.basename(str(meta.get("model_filename", ""))),
            "case_row_count": meta.get("case_row_count"),
            "source_rows": payload["table"]["row_count"],
            "source_mode": "LIVE_ETABS", "geometry": display_check_group(geometry),
            **({"etabs_session": meta["etabs_session"]} if "etabs_session" in meta else {}),
            **({"etabs_session_after_scan": meta["etabs_session_after_scan"]}
               if "etabs_session_after_scan" in meta else {}),
            "extra_checks": display_check_group(extra),
            "material_member_groups": material_member_groups(geometry["checks"] if geometry else []),
            "vs04_schema": vs04, "vs04_numerics": vs04_numerics,
            "vs04_readiness": vs04_readiness,
            "vs04_pipeline": display_check_group(vs04_pipeline),
            **({"analysis_setup": analysis_setup} if analysis_setup is not None else {}),
            **({"analysis_setup_reconciliation": analysis_setup_reconciliation} if analysis_setup_reconciliation is not None else {}),
            **({"column_axial": {key: column_axial[key] for key in (
                "status", "expected_column_count", "completed_column_count",
                "native_force_row_count", "combination_plan",
            )}} if column_axial is not None else {}),
            **({"column_axial_coverage": {key: axial_ledger[key] for key in (
                "scope_complete", "expected_count", "evaluated_count", "not_proven_count", "dependency_blockers",
            )}} if axial_ledger is not None else {}),
            **({"column_pmm": {key: column_pmm[key] for key in (
                "member_id", "status", "expected_station_count", "evaluated_station_count",
            )}} if column_pmm is not None else {}),
            **({"column_pmm_coverage": {key: pmm_scope[key] for key in (
                "expected_member_combination_count", "numerically_complete_signed_pair_count",
                "independent_cut_census_proven", "dependency_blockers", "local_second_order_dependency_blockers",
            )}} if pmm_scope is not None else {}),
            **({"column_gates": column_gates} if column_gates is not None else {}),
            **({"beam_r10": {
                "target_member_id": beam_r10.get("target_member_id"),
                "beam_count": beam_r10.get("beam_count"),
                "calculated_beam_count": beam_r10.get("calculated_beam_count"),
                "engineer_selection_active": "beam_selection_policy" in beam_r10,
                "status": beam_r10.get("status"),
                "formal_compliance": beam_r10.get("formal_compliance"),
                "engineering_release": beam_r10.get("engineering_release"),
            }} if beam_r10 is not None else {}),
            **({"r10_live": {
                "member_id": r10_live.get("member_id"),
                "local_axis_angle_deg": r10_live.get("local_axis_angle_deg"),
                "joint_end_count": r10_live.get("joint_end_count"),
                "joint_status_counts": r10_live.get("joint_status_counts"),
                "enclosure_counts": r10_live.get("enclosure_counts"),
                "narrow_beam_joint_count": r10_live.get("narrow_beam_joint_count"),
                "scwb_joint_count": len(r10_live.get("scwb_joints") or ()),
                "column_transverse_status": (r10_live.get("column_transverse_and_shear") or {}).get("status"),
                **({"engineer_column_selection_status": r10_live["engineer_column_selection"].get("status")}
                   if r10_live.get("engineer_column_selection") is not None else {}),
                "formal_compliance": r10_live.get("formal_compliance"),
                "engineering_release": r10_live.get("engineering_release"),
            }} if r10_live is not None else {}),
            **({"r08_local_slenderness": {
                "member_id": r08_local_slenderness.get("member_id"),
                "scope": r08_local_slenderness.get("scope"),
                "evaluated_column_count": r08_local_slenderness.get("evaluated_column_count"),
                "status": r08_local_slenderness.get("status"),
                "candidate_span_mm": r08_local_slenderness.get("candidate_span_mm"),
                "span_basis": r08_local_slenderness.get("span_basis"),
                "max_reference_beta_sway_prevented": r08_local_slenderness.get("max_reference_beta_sway_prevented"),
                "formal_compliance": r08_local_slenderness.get("formal_compliance"),
                "engineering_release": r08_local_slenderness.get("engineering_release"),
            }} if r08_local_slenderness is not None else {}),
            **({"r14_closure": {
                "scope": r14_closure.get("scope"),
                "member_id": r14_closure.get("member_id"),
                "status": r14_closure.get("status"),
                "expected_column_count": r14_closure.get("expected_column_count"),
                "evaluated_column_count": r14_closure.get("evaluated_column_count"),
                "numerically_closed_count": r14_closure.get("numerically_closed_count"),
                "normative_fail_count": r14_closure.get("normative_fail_count"),
                "formal_compliance": r14_closure.get("formal_compliance"),
                "engineering_release": r14_closure.get("engineering_release"),
            }} if r14_closure is not None else {}),
            **({"story_drift": story_drift}
               if story_drift is not None else {}),
            **({"r08_second_order": r08_second_order}
               if r08_second_order is not None else {}),
            "formal_compliance": "NOT_PROVEN",
            "engineering_release": "NOT_READY",
        })
    except (ValueError, TypeError, KeyError) as exc:
        result = {"status": "REJECTED", "reason": str(exc), "engineering_release": "NOT_READY"}
        run.record("rejected", result, input_sha256=input_sha)
        handler.reply(422, {"run_id": run.run_id, "result": result})


def _column_axial_request(query: dict, output_root: Path) -> dict:
    from .engineering.design_assignments import ASSIGNED_DESIGN, COLUMN_AXIAL_ID, bind_assigned_combinations
    from .frame_force_capture import MAX_RESPONSE_COMBINATIONS

    base_runs = query.get("base_run_id", [])
    modes = query.get("combination_source", [])
    names = query.get("combination", [])
    offered = query.get("assignments", [])
    checks = query.get("check", [])
    pmm = checks == ["column-pmm"]
    members = query.get("member", [])
    reference_cases = query.get("reference_static_case", [])
    if (set(query) - {"case", "check", "base_run_id", "combination_source", "combination", "assignments", "member", "reference_static_case"}
            or checks not in (["column-axial"], ["column-pmm"])
            or (reference_cases and (not pmm or members != ["ALL"] or modes != [ASSIGNED_DESIGN]))
            or len(reference_cases) > MAX_RESPONSE_COMBINATIONS or len(set(reference_cases)) != len(reference_cases)
            or any(not n or n != n.strip() or len(n) > 160 for n in reference_cases)
            or len(members) != int(pmm)
            or any(not uid or uid != uid.strip() or len(uid) > 160 for uid in members)
            or len(base_runs) != 1 or _RUN_ID_PATTERN.fullmatch(base_runs[0]) is None
            or modes not in (["ETABS_STRENGTH"], ["SAVED_DEFAULTS"], [ASSIGNED_DESIGN])
            or bool(names) != (modes == ["SAVED_DEFAULTS"])
            or len(offered) != int(modes == [ASSIGNED_DESIGN])
            or any(len(value) > 32_000 for value in offered)
            or len(names) > MAX_RESPONSE_COMBINATIONS or len(set(names)) != len(names)
            or any(not name or name != name.strip() or len(name) > 160 for name in names)):
        raise ValueError("Select a live source run and an exact column strength combination set.")
    report = build_complete_report(output_root, base_runs[0])
    setup = report.get("analysis_setup") or {}
    filename = report["capture_metadata"].get("model_filename")
    if report["source_mode"] != "LIVE_ETABS" or not filename or not setup.get("definition_coverage_known"):
        raise ValueError("The selected source run has no verified ETABS combination catalog.")
    assignment_check = COLUMN_AXIAL_ID
    if pmm:
        from .engineering.column_pmm import COLUMN_PMM_ID

        assignment_check = COLUMN_PMM_ID
        if members[0] != "ALL":
            roster = next((check["items"] for check in report["checks"] if check["check_id"] == "column_rect_min"), ())
            if sum(row["element_id"] == members[0] and row["status"] != "NOT_APPLICABLE" for row in roster) != 1:
                raise ValueError("Select a column by its exact ETABS Unique ID from the verified source run.")
    assignment = None
    if offered:
        assignment = bind_assigned_combinations(
            report["design_assignments"], check=assignment_check, offered=json.loads(offered[0]),
            catalog=setup["defined_combination_names"],
        )
        names = sorted({name for group in assignment["groups"].values() for name in group})
        if not 0 < len(names) <= MAX_RESPONSE_COMBINATIONS:
            raise ValueError("Assign a nonempty column strength combination set within the capture limit.")
    if not set(names).issubset(setup["defined_combination_names"]):
        raise ValueError("Saved combinations missing from the selected ETABS catalog.")
    return {
        "base_run_id": base_runs[0], "model_filename": filename, "combination_source": modes[0],
        "combinations": sorted(names), "combination_graph_sha256": setup["typed_graph_source_sha256"],
        "base_input_sha256": report["source_provenance"]["input_sha256"],
        **({"design_assignment": assignment} if assignment is not None else {}),
        **({"reference_static_cases": sorted(reference_cases)} if reference_cases else {}),
        **({"pmm_member": members[0]} if pmm else {}),
    }


def _runs(root: Path) -> list[dict[str, Any]]:
    from .history_catalog import listing
    return listing(root)


from .engineering.pipeline import calculate_modal as _calculate_modal  # noqa: E402


class WorkspaceHTTPServer(ThreadingHTTPServer):
    """A second Windows workspace must fail its bind instead of sharing a listening port."""
    allow_reuse_address = os.name != "nt"
    allow_reuse_port = False

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def _checkout_head():
    root = Path(__file__).resolve().parents[2]
    if not (root / ".git").exists():
        return None
    try:
        return subprocess.check_output(["git", "rev-parse", "--verify", "HEAD"], cwd=root,
                                       stderr=subprocess.DEVNULL, text=True, timeout=2).strip()
    except (OSError, subprocess.SubprocessError):
        return None


def make_handler(output_root: Path, *, live_capture=None, etabs_pid: int | None = None,
                 allow_private_wall_analysis=False, remediation_executor=None,
                 remediation_phase2_executor=None):
    """Injectable capture/remediation callbacks make endpoints testable without Windows COM."""
    remediation_jobs: dict[str, dict[str, Any]] = {}
    remediation_jobs_lock = Lock()

    def _prune_remediation_jobs_locked(max_entries: int = 64) -> None:
        if len(remediation_jobs) <= max_entries:
            return
        finished_keys = [
            k for k, v in remediation_jobs.items()
            if isinstance(v, Mapping) and v.get("status") in ("COMPLETED", "FAILED")
        ]
        for k in finished_keys[: max(0, len(remediation_jobs) - max_entries)]:
            remediation_jobs.pop(k, None)
    # Each serving process uses the UI assets it started with and its own engine.
    static = resources.files("tbdy_next").joinpath("static")
    scripts = {name: static.joinpath(name).read_bytes() for name in (
        "quick.js", "column.js", "engine-console.js", "workspace.js", "workspace-source.js",
    )}
    version_label = f'<span class="app-version"> · v{escape(__version__)}</span>'.encode("utf-8")
    pages = {
        name: static.joinpath(name).read_bytes().replace(b'<span class="app-version" hidden></span>', version_label)
        for name in ("workspace.html", "index.html")
    }
    if allow_private_wall_analysis and etabs_pid:
        pages["workspace.html"] = pages["workspace.html"].replace(
            b'id="deskPrivateWallOption" hidden', b'id="deskPrivateWallOption"')

    from functools import lru_cache
    from .history_catalog import verification_key

    from .history_catalog import ModalHistoryView
    history_view = ModalHistoryView(output_root, modal_history)
    git_head = _checkout_head()
    workspace_digest = sha256(scripts["workspace.js"] + scripts["workspace-source.js"]).hexdigest()

    @lru_cache(maxsize=2)
    def verified_export(run_id, key):
        raw = (json.dumps(build_complete_report(output_root, run_id), ensure_ascii=False,
                          separators=(",", ":")) + "\n").encode("utf-8")
        if key != verification_key(output_root / run_id):
            raise ReportUnavailable("Run changed during report verification")
        return raw

    from .history_catalog import print_verification_key

    @lru_cache(maxsize=3)
    def verified_print(run_id, key):
        from .archive_blobs import _direct
        from .history_catalog import recorded_print_hash
        directory = output_root / run_id
        path = directory / "report.html"
        expected = recorded_print_hash(directory, key)
        page = None
        if path.is_file() and _direct(path) and path.stat().st_size <= 128*1024*1024:
            page = path.read_bytes()
        if page is not None and expected is not None and sha256(page).hexdigest() != expected:
            normalized = page.replace(b"\r\n", b"\n")
            page = normalized if sha256(normalized).hexdigest() == expected else None
        if page is None or expected is None:
            page = build_printable_html(build_complete_report(output_root, run_id)).encode("utf-8")
        if key != print_verification_key(directory):
            raise ReportUnavailable("Run changed during printable report verification")
        return page

    class Handler(BaseHTTPRequestHandler):
        server_version = "TBDYNext/VS04-Partial"

        def log_message(self, format: str, *args: object) -> None:
            # No request bodies, file contents, or user data in access logs.
            return

        def reply(self, code: int, data: Mapping[str, Any]) -> None:
            payload = json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self) -> None:
            url = urlsplit(self.path)
            if url.path in ("/api/column-history", "/api/column-bank", "/api/export-column-bank", "/report/column-bank", "/api/export-spectral-design"):
                self.column_get(url)
            elif url.path in ("/", "/index.html", "/workspace", "/source"):
                page = "index.html" if url.path == "/source" else "workspace.html"
                contents = pages[page]
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Length", str(len(contents)))
                self.end_headers()
                self.wfile.write(contents)
            elif url.path == "/api/health":
                self.reply(200, {"pid": os.getpid(), "git_head": git_head, "workspace_sha256": workspace_digest,
                                 "status": "PARTIAL_UNIFIED_VS04_SCREENING", "implemented_slices": ["MODAL_MASS_RATIO", "MATERIAL_FCK_25", "A1_X_Y_SOURCE_CLASSIFICATION"], "source_only_slices": ["VS04_ANALYSIS_SOURCE_SCHEMA", "VS04_ANALYSIS_NUMERIC_SOURCE", "VS04_E_NORMATIVE_READINESS"], "live_web_f_to_j_integrated": True, "single_primary_action": "/api/live-vs04", "on_demand_force_checks": ["column-axial", "column-pmm"], "formal_compliance": "NOT_PROVEN", "engineering_release": "NOT_READY"})
            elif url.path == "/api/pipeline":
                from .engineering.pipeline import dag_coverage, stage_registry
                self.reply(200, {"stages": stage_registry(), "dag_coverage": dag_coverage(),
                                 "engineering_release": "NOT_READY"})
            elif url.path == "/api/runs":
                self.reply(200, {"runs": _runs(output_root)})
            elif url.path == "/api/check-registry":
                self.reply(200, {"checks": check_registry(), "implemented_check_count": len(check_registry())})
            elif url.path == "/api/quick-history":
                query = parse_qs(url.query)
                if query not in ({}, {"view": ["summary"]}):
                    self.reply(400, {"error": "QUICK_HISTORY_VIEW_INVALID"})
                    return
                self.reply(200, {"runs": quick_history(output_root, summary=bool(query)),
                                 "engineering_release": "NOT_READY"})
            elif url.path == "/api/modal-history":
                self.reply(200, {"runs": self.read_history(), "engineering_release": "NOT_READY"})
            elif url.path in ("/api/export-checks", "/report/print",
                                "/api/vs06-drift-scenario"):
                query = parse_qs(url.query)
                ids = query.get("run_id", [])
                if len(ids) != 1 or _RUN_ID_PATTERN.fullmatch(ids[0]) is None:
                    self.reply(400, {"error": "EXACT_RUN_ID_REQUIRED"})
                    return
                try:
                    # C2: optional read-only numerical scenario over a sealed
                    # archived run. Does not start ETABS or edit a receipt.
                    from .vs06_drift_scenario import ALLOWED, DriftScenarioError, evaluate_drift_scenario
                    offered = {k: v for k, v in query.items() if k != "run_id"}
                    project_site = offered.pop("drift_basis", None)
                    if project_site is not None and project_site != ["project"]:
                        self.reply(400, {"error": "Unknown drift input source"})
                        return
                    if set(offered) - ALLOWED or any(len(v) != 1 for v in offered.values()):
                        self.reply(400, {"error": "VS06_SCENARIO_QUERY_INVALID"})
                        return
                    use_saved = project_site and not offered and (output_root / ".drift-inputs").is_dir()
                    plain_export = url.path == "/api/export-checks" and not (offered or use_saved)
                    plain_print = url.path == "/report/print" and not (offered or use_saved)
                    if not (plain_export or plain_print):
                        report = build_complete_report(output_root, ids[0])
                    params = {k: v[0] for k, v in offered.items()}
                    if use_saved:
                        from .drift_site import saved_inputs
                        try:
                            params = saved_inputs(output_root, report["source_provenance"]["input_sha256"])
                        except (OSError, ValueError) as exc:
                            raise DriftScenarioError(str(exc)) from exc
                        if not params:
                            plain_export = url.path == "/api/export-checks"
                            plain_print = url.path == "/report/print"
                    if project_site and (params or url.path == "/api/vs06-drift-scenario") and not {"dd3_ss", "dd3_s1"} <= params.keys():
                        raise DriftScenarioError("Enter both DD-3 map ordinates for the project drift calculation")
                    if url.path == "/api/vs06-drift-scenario" or params:
                        scenario = evaluate_drift_scenario(report, params)
                        if url.path == "/api/vs06-drift-scenario":
                            self.reply(200, scenario)
                            return
                        report["vs06_drift_scenario"] = scenario
                        if scenario.get("site_spectra"):
                            from .reporting import project_storey_drift_table
                            report["project_storey_drift_table"] = project_storey_drift_table(scenario)
                    if url.path == "/api/export-checks":
                        data = (verified_export(ids[0], verification_key(output_root / ids[0])) if plain_export
                                else (json.dumps(report, ensure_ascii=False, separators=(",",":")) + "\n").encode("utf-8"))
                        mime = "application/json; charset=utf-8"
                        disposition = f'attachment; filename="TBDY_NEXT_{ids[0]}_all_checks.json"'
                    else:
                        data = (verified_print(ids[0], print_verification_key(output_root / ids[0])) if plain_print
                                else build_printable_html(report).encode("utf-8"))
                        mime = "text/html; charset=utf-8"
                        disposition = f'inline; filename="TBDY_NEXT_{ids[0]}_report.html"'
                except (ReportUnavailable, OSError, UnicodeError, TypeError, ValueError, KeyError) as exc:
                    # A rejected scenario is a bad request, not a fabricated
                    # missing archive or an authorized normative PASS.
                    from .vs06_drift_scenario import DriftScenarioError
                    if isinstance(exc, DriftScenarioError):
                        self.reply(422, {"error": str(exc), "formal_compliance": "NOT_PROVEN"})
                        return
                    self.reply(404, {"error": "VERIFIED_FIVE_CHECK_REPORT_NOT_FOUND"})
                    return
                self.send_response(200)
                self.send_header("Content-Type", mime)
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Disposition", disposition)
                self.send_header("X-Frame-Options", "DENY")
                if url.path == "/report/print":
                    self.send_header("Content-Security-Policy", "default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            elif url.path in ("/api/engineer-summary", "/report/summary"):
                qs = parse_qs(url.query)
                ids = qs.get("run_id", [])
                if len(ids) != 1 or _RUN_ID_PATTERN.fullmatch(ids[0]) is None:
                    self.reply(400, {"error": "EXACT_RUN_ID_REQUIRED"})
                    return
                raw_langs = qs.get("lang", ["en"])
                if len(raw_langs) != 1:
                    self.reply(400, {"error": "INVALID_REPORT_LANG"})
                    return
                try:
                    from .engineer_summary_formal_report import normalize_report_lang
                    report_lang = normalize_report_lang(raw_langs[0])
                except ValueError:
                    self.reply(400, {"error": "INVALID_REPORT_LANG"})
                    return
                try:
                    from .engineer_summary_report import build_engineer_summary, render_engineer_summary_html
                    report = build_complete_report(output_root, ids[0])
                    summary = build_engineer_summary(report)
                except (ReportUnavailable, OSError, UnicodeError, TypeError, ValueError, KeyError):
                    self.reply(404, {"error": "VERIFIED_FIVE_CHECK_REPORT_NOT_FOUND"})
                    return
                if url.path == "/api/engineer-summary":
                    data = (json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
                    mime = "application/json; charset=utf-8"
                    disposition = f'inline; filename="TBDY_NEXT_{ids[0]}_engineer_summary.json"'
                else:
                    data = render_engineer_summary_html(summary, lang=report_lang).encode("utf-8")
                    mime = "text/html; charset=utf-8"
                    lang_suffix = "" if report_lang == "en" else f"_{report_lang}"
                    disposition = f'inline; filename="TBDY_NEXT_{ids[0]}_engineer_summary{lang_suffix}.html"'
                self.send_response(200)
                self.send_header("Content-Type", mime)
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Disposition", disposition)
                self.send_header("X-Frame-Options", "DENY")
                if url.path == "/report/summary":
                    self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            elif url.path in ("/api/preflight-audit", "/report/preflight"):
                ids = parse_qs(url.query).get("run_id", [])
                if len(ids) != 1 or _RUN_ID_PATTERN.fullmatch(ids[0]) is None:
                    self.reply(400, {"error": "EXACT_RUN_ID_REQUIRED"})
                    return
                try:
                    from .reporting import render_preflight_audit_html
                    report = build_complete_report(output_root, ids[0])
                    audit = _resolve_run_preflight_audit(report)
                except (ReportUnavailable, OSError, UnicodeError, TypeError, ValueError, KeyError):
                    self.reply(404, {"error": "VERIFIED_FIVE_CHECK_REPORT_NOT_FOUND"})
                    return
                if url.path == "/api/preflight-audit":
                    data = (json.dumps(audit, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
                    mime = "application/json; charset=utf-8"
                    disposition = f'inline; filename="TBDY_NEXT_{ids[0]}_preflight_audit.json"'
                else:
                    data = render_preflight_audit_html(audit, model_name=report.get("model_name") or report.get("model")).encode("utf-8")
                    mime = "text/html; charset=utf-8"
                    disposition = f'inline; filename="TBDY_NEXT_{ids[0]}_preflight_audit.html"'
                self.send_response(200)
                self.send_header("Content-Type", mime)
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Disposition", disposition)
                self.send_header("X-Frame-Options", "DENY")
                if url.path == "/report/preflight":
                    self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            elif url.path in ("/api/release-gate", "/api/signoff-draft"):
                ids = parse_qs(url.query).get("run_id", [])
                if len(ids) != 1 or _RUN_ID_PATTERN.fullmatch(ids[0]) is None:
                    self.reply(400, {"error": "EXACT_RUN_ID_REQUIRED"})
                    return
                try:
                    from .engineer_summary_report import build_engineer_summary
                    from .engineering.release_gate import build_engineer_signoff_draft, evaluate_release_gate
                    report = build_complete_report(output_root, ids[0])
                    summary = build_engineer_summary(report)
                except (ReportUnavailable, OSError, UnicodeError, TypeError, ValueError, KeyError):
                    self.reply(404, {"error": "VERIFIED_FIVE_CHECK_REPORT_NOT_FOUND"})
                    return
                if url.path == "/api/release-gate":
                    payload = evaluate_release_gate(summary)
                    disposition = f'inline; filename="TBDY_NEXT_{ids[0]}_release_gate.json"'
                else:
                    try:
                        payload = build_engineer_signoff_draft(summary)
                    except ValueError as exc:
                        self.reply(422, {"error": str(exc)})
                        return
                    disposition = f'attachment; filename="TBDY_NEXT_{ids[0]}_signoff_draft.json"'
                data = (json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Disposition", disposition)
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            elif url.path == "/api/project-basis":
                from .engineering.project_basis import infer_project_basis_hints
                ids = parse_qs(url.query).get("run_id", [])
                if not ids:
                    self.reply(200, {
                        "run_id": "",
                        "hints": infer_project_basis_hints({}),
                        "verified_basis": None,
                    })
                    return
                if len(ids) != 1 or _RUN_ID_PATTERN.fullmatch(ids[0]) is None:
                    self.reply(400, {"error": "EXACT_RUN_ID_REQUIRED"})
                    return
                rid = ids[0]
                try:
                    from .engineer_summary_report import build_engineer_summary
                    report = build_complete_report(output_root, rid)
                    summary = build_engineer_summary(report)
                except (ReportUnavailable, OSError, UnicodeError, TypeError, ValueError, KeyError):
                    self.reply(404, {"error": "VERIFIED_FIVE_CHECK_REPORT_NOT_FOUND"})
                    return
                verified_doc = None
                vb_path = output_root / rid / "project_basis.verified.json"
                if vb_path.is_file() and not vb_path.is_symlink():
                    try:
                        verified_doc = json.loads(vb_path.read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        verified_doc = None
                self.reply(200, {
                    "run_id": rid,
                    "hints": infer_project_basis_hints(summary),
                    "verified_basis": verified_doc,
                })
            elif url.path == "/api/closure-status":
                ids = parse_qs(url.query).get("run_id", [])
                if len(ids) != 1 or _RUN_ID_PATTERN.fullmatch(ids[0]) is None:
                    self.reply(400, {"error": "EXACT_RUN_ID_REQUIRED"})
                    return
                try:
                    from .engineer_summary_report import build_engineer_summary
                    from .engineering.release_gate import build_closure_dashboard
                    report = build_complete_report(output_root, ids[0])
                    summary = build_engineer_summary(report)
                except (ReportUnavailable, OSError, UnicodeError, TypeError, ValueError, KeyError):
                    self.reply(404, {"error": "VERIFIED_FIVE_CHECK_REPORT_NOT_FOUND"})
                    return
                self.reply(200, build_closure_dashboard(summary))
            elif url.path == "/api/remediation-plan":
                ids = parse_qs(url.query).get("run_id", [])
                if len(ids) != 1 or _RUN_ID_PATTERN.fullmatch(ids[0]) is None:
                    self.reply(400, {"error": "EXACT_RUN_ID_REQUIRED"})
                    return
                rid = ids[0]
                try:
                    from .engineer_summary_report import build_engineer_summary
                    from .engineering.project_basis import verify_project_basis_record
                    from .remediation_planner import build_remediation_plan
                    report = build_complete_report(output_root, rid)
                    summary = build_engineer_summary(report)
                except (ReportUnavailable, OSError, UnicodeError, TypeError, ValueError, KeyError):
                    self.reply(404, {"error": "VERIFIED_FIVE_CHECK_REPORT_NOT_FOUND"})
                    return
                verified_doc = None
                vb_path = output_root / rid / "project_basis.verified.json"
                if vb_path.is_file() and not vb_path.is_symlink():
                    try:
                        verified_doc = verify_project_basis_record(json.loads(vb_path.read_text(encoding="utf-8")))
                    except (OSError, ValueError, TypeError):
                        verified_doc = None
                plan = build_remediation_plan(
                    report,
                    project_basis=verified_doc,
                    summary=summary,
                    model_name=report.get("model_name") or report.get("model"),
                    run_id=rid,
                )
                self.reply(200, plan)
            elif url.path == "/api/remediation-job":
                jids = parse_qs(url.query).get("job_id", [])
                if len(jids) != 1 or _JOB_ID_PATTERN.fullmatch(jids[0]) is None:
                    self.reply(400, {"error": "EXACT_JOB_ID_REQUIRED"})
                    return
                with remediation_jobs_lock:
                    job = remediation_jobs.get(jids[0])
                    snapshot = dict(job) if isinstance(job, dict) else None
                if snapshot is None:
                    self.reply(404, {"error": "REMEDIATION_JOB_NOT_FOUND"})
                    return
                self.reply(200, snapshot)
            elif url.path == "/api/remediation-diff":
                qs = parse_qs(url.query)
                b_ids = qs.get("before_run_id", [])
                a_ids = qs.get("after_run_id", [])
                if (
                    len(b_ids) != 1 or len(a_ids) != 1
                    or _RUN_ID_PATTERN.fullmatch(b_ids[0]) is None
                    or _RUN_ID_PATTERN.fullmatch(a_ids[0]) is None
                ):
                    self.reply(400, {"error": "EXACT_BEFORE_AND_AFTER_RUN_IDS_REQUIRED"})
                    return
                try:
                    from .engineer_summary_report import build_engineer_summary
                    from .remediation_planner import build_remediation_before_after_diff
                    b_sum = build_engineer_summary(build_complete_report(output_root, b_ids[0]))
                    a_sum = build_engineer_summary(build_complete_report(output_root, a_ids[0]))
                except (ReportUnavailable, OSError, UnicodeError, TypeError, ValueError, KeyError):
                    self.reply(404, {"error": "VERIFIED_FIVE_CHECK_REPORT_NOT_FOUND"})
                    return
                self.reply(200, build_remediation_before_after_diff(b_sum, a_sum))
            elif url.path == "/api/modal-table":
                ids = parse_qs(url.query).get("run_id", [])
                if len(ids) != 1 or _RUN_ID_PATTERN.fullmatch(ids[0]) is None:
                    self.reply(400, {"error": "EXACT_RUN_ID_REQUIRED"})
                    return
                table = modal_source_table(output_root, ids[0])
                if table is None:
                    self.reply(404, {"error": "VERIFIED_MODAL_TABLE_NOT_FOUND"})
                    return
                self.reply(200, {"table": table})
            elif url.path in ("/quick.js", "/column.js", "/engine-console.js", "/workspace.js", "/workspace-source.js"):
                source = scripts[url.path[1:]]
                self.send_response(200)
                self.send_header("Content-Type", "text/javascript; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Length", str(len(source)))
                self.end_headers()
                self.wfile.write(source)
            elif url.path in ("/api/column-127-gates", "/api/column-127-workspace", "/report/column-127"):
                try:
                    from .engineering.live_column import load_and_evaluate_127_from_receipts
                    from .reporting import build_column_127_gate_html
                    receipt_dir = output_root / "column_127_receipts"
                    bundle = load_and_evaluate_127_from_receipts(receipt_dir if receipt_dir.is_dir() else None)
                    if url.path == "/api/column-127-gates":
                        self.reply(200, bundle["p0_gate_report"])
                        return
                    if url.path == "/api/column-127-workspace":
                        from .engineering.design_assignments import design_assignments
                        setup = bundle["p0_gate_report"]["p0c_model_analysis_setup_audit"]
                        self.reply(200, {**bundle, "source_mode": "ARCHIVED_COLUMN_RECEIPT",
                                         "design_assignments": design_assignments(setup)})
                        return
                    html_bytes = build_column_127_gate_html(bundle).encode("utf-8")
                except (OSError, ValueError, KeyError, TypeError) as exc:
                    self.reply(404, {"error": f"COLUMN_127_RECEIPTS_UNAVAILABLE:{exc}"})
                    return
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Length", str(len(html_bytes)))
                self.end_headers()
                self.wfile.write(html_bytes)
            elif url.path == "/history.js":
                source = resources.files("tbdy_next").joinpath("static/history.js").read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/javascript; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Length", str(len(source)))
                self.end_headers()
                self.wfile.write(source)
            else:
                self.reply(404, {"error": "NOT_FOUND"})

        def column_get(self, url) -> None:
            """Read only, explicitly selected archive; never join the live run."""
            import sqlite3
            from .column_engine.store import column_bank_history, read_column_bank, verified_database
            from .reporting import build_column_bank_html
            if url.path == "/api/column-history":
                self.reply(200, {"runs": column_bank_history(output_root), "engineering_release": "NOT_READY"})
                return
            query = parse_qs(url.query, keep_blank_values=True)
            if url.path == "/api/export-spectral-design":
                if (set(query) != {"run_id"} or len(query["run_id"]) != 1
                        or not _RUN_ID_PATTERN.fullmatch(query["run_id"][0])):
                    self.reply(400, {"error": "FULL_SPECTRAL_EXPORT_REQUIRES_RUN_ONLY_NO_FILTERS"})
                    return
                from tempfile import SpooledTemporaryFile
                from .column_engine.demand_view import verified_spectral_design
                from .column_engine.spectral_projection import write_spectral_forensic
                with SpooledTemporaryFile(max_size=8*1024*1024) as stream:
                    try:
                        run_id = query["run_id"][0]
                        _, result = verified_spectral_design(output_root, run_id)
                        write_spectral_forensic(result, stream)
                        verified_database(output_root, run_id)
                    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
                        self.reply(404, {"error": "VERIFIED_COLUMN_BANK_NOT_FOUND"})
                        return
                    length = stream.tell(); stream.seek(0)
                    self.send_response(200)
                    self.send_header("Content-Type", "application/zip")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.send_header("Content-Disposition", f'attachment; filename="YENI_{run_id}_VS26_full_forensic.zip"')
                    self.send_header("Content-Length", str(length)); self.end_headers()
                    while chunk := stream.read(256*1024): self.wfile.write(chunk)
                return
            allowed = {"run_id", "member", "case", "offset", "view", "column_cage", "beam_diameter"} if url.path == "/api/column-bank" else {"run_id", "format", "view", "member", "case", "offset", "column_cage"} if url.path == "/api/export-column-bank" else {"run_id", "view", "member", "case", "offset", "column_cage"}
            if (set(query) - allowed or any(len(v) != 1 for v in query.values())
                    or not _RUN_ID_PATTERN.fullmatch(query.get("run_id", [""])[0])):
                self.reply(400, {"error": "COLUMN_QUERY_INVALID"})
                return
            run_id = query["run_id"][0]
            fmt = query.get("format", ["json"])[0]
            offset = query.get("offset", ["0"])[0]
            view = query.get("view", ["native"])[0]
            column_label=query.get('column_cage',[None])[0]
            beam_diameter=query.get('beam_diameter',[None])[0]
            bounded_spectral = view in ("spectral-envelopes", "spectral-design", "spectral-candidates")
            if (fmt not in ("json", "sqlite") or not offset.isdecimal() or len(offset) > 9
                    or view not in ("native", "static", "design", "critical", "reinforcement", "stiffness", "eccentricity", "cages", "pmm", "transverse", "shear", "joints", "joint-ties", "end-forces", "kinematics", "stiffness-scenarios", "length-sensitivity", "overview", "pmm-quality", "scwb", "beam-cages", "scwb-scenarios", "spectral-envelopes", "spectral-design", "spectral-candidates")
                    or url.path != "/api/column-bank" and bool(set(query) & {"view", "member", "case", "offset", "column_cage"}) and not bounded_spectral
                    or bounded_spectral and fmt != "json"
                    or column_label is not None and view not in ('scwb-scenarios','spectral-design','spectral-candidates')
                    or beam_diameter is not None and view!='scwb-scenarios'
                    or column_label is not None and column_label not in ('16Φ24','16Φ28','16Φ32')
                    or beam_diameter is not None and beam_diameter not in ('16','20','24')
                    or (view in ("reinforcement", "stiffness", "cages", "transverse", "joints", "joint-ties", "stiffness-scenarios", "beam-cages") and "case" in query)):
                self.reply(400, {"error": "COLUMN_QUERY_INVALID"})
                return
            try:
                if url.path == "/api/export-column-bank" and fmt == "sqlite":
                    database, _ = verified_database(output_root, run_id)
                    data, mime, extension = database.read_bytes(), "application/vnd.sqlite3", "sqlite"
                else:
                    report = read_column_bank(output_root, run_id,
                        member_id=query.get("member", [None])[0], output_case=query.get("case", [None])[0],
                        offset=int(offset), view="pmm-quality" if url.path == "/report/column-bank" and not bounded_spectral else view,
                        column_label=column_label,beam_diameter=int(beam_diameter) if beam_diameter is not None else None,
                        full=url.path == "/api/export-column-bank" and not bounded_spectral)
                    if url.path == "/api/column-bank":
                        self.reply(200, report)
                        return
                    if url.path == "/report/column-bank":
                        if view == "spectral-envelopes":
                            from .spectral_report import build_spectral_html
                            data = build_spectral_html(report).encode("utf-8")
                        elif view in ("spectral-design", "spectral-candidates"):
                            from .spectral_design_report import build_spectral_design_html
                            data = build_spectral_design_html(report).encode("utf-8")
                        else:
                            data = build_column_bank_html(report).encode("utf-8")
                        mime, extension = "text/html; charset=utf-8", "html"
                    else:
                        data = (json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
                        mime, extension = "application/json; charset=utf-8", "json"
            except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
                self.reply(404, {"error": "VERIFIED_COLUMN_BANK_NOT_FOUND"})
                return
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            disposition = "inline" if extension == "html" else "attachment"
            suffix = f"spectral_page_{offset}" if view == "spectral-envelopes" else f"{view}_page_{offset}" if bounded_spectral else "columns"
            self.send_header("Content-Disposition", f'{disposition}; filename="YENI_{run_id}_{suffix}.{extension}"')
            if extension == "html":
                self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _drain_rejected_body(self, max_bytes: int = 1_048_576) -> None:
            # Windows (WinError 10053): drain a declared, bounded body before sending 403.
            try:
                rejected_length = int(self.headers.get("Content-Length", "-1"))
            except ValueError:
                rejected_length = -1
            if (0 <= rejected_length <= max_bytes
                    and not self.headers.get("Transfer-Encoding")):
                previous_timeout = self.connection.gettimeout()
                try:
                    self.connection.settimeout(2.0)
                    remaining = rejected_length
                    while remaining:
                        chunk = self.rfile.read(min(65536, remaining))
                        if not chunk:
                            break
                        remaining -= len(chunk)
                except OSError:
                    pass
                finally:
                    self.connection.settimeout(previous_timeout)

        def do_POST(self) -> None:
            url = urlsplit(self.path)
            if url.path == "/api/project-basis":
                if not _is_allowed_local_origin(self.headers, self.server.server_port):
                    self._drain_rejected_body()
                    self.reply(403, {"error": "CROSS_ORIGIN_DENIED"})
                    return
                if self.headers.get("Transfer-Encoding"):
                    self.reply(400, {"error": "JSON_OBJECT_REQUIRED"})
                    return
                try:
                    length = int(self.headers.get("Content-Length", "-1"))
                except ValueError:
                    length = -1
                if not (0 <= length <= 262_144):
                    self.reply(400, {"error": "JSON_OBJECT_REQUIRED"})
                    return
                raw = self.rfile.read(length) if length else b""
                try:
                    body = json.loads(raw.decode("utf-8"))
                except (UnicodeError, ValueError):
                    self.reply(400, {"error": "JSON_OBJECT_REQUIRED"})
                    return
                if not isinstance(body, dict):
                    self.reply(400, {"error": "JSON_OBJECT_REQUIRED"})
                    return
                from .engineering.project_basis import validate_and_seal_project_basis
                rid = str(body.get("run_id") or "").strip()
                if rid and _RUN_ID_PATTERN.fullmatch(rid) is None:
                    self.reply(400, {"error": "EXACT_RUN_ID_REQUIRED"})
                    return
                try:
                    sealed = validate_and_seal_project_basis(body, run_id=rid)
                except (TypeError, ValueError) as exc:
                    self.reply(400, {"error": str(exc), "status": "REJECTED"})
                    return
                if rid:
                    run_dir = output_root / rid
                    if run_dir.is_dir() and not run_dir.is_symlink():
                        target = run_dir / "project_basis.verified.json"
                        tmp = run_dir / ".project_basis.verified.json.tmp"
                        tmp.write_text(json.dumps(sealed, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
                        tmp.replace(target)
                self.reply(200, sealed)
                return
            if url.path == "/api/audit-model":
                if not _is_allowed_local_origin(self.headers, self.server.server_port):
                    self._drain_rejected_body()
                    self.reply(403, {"error": "CROSS_ORIGIN_DENIED"})
                    return
                if self.headers.get("Transfer-Encoding"):
                    self.reply(400, {"error": "JSON_OBJECT_REQUIRED"})
                    return
                try:
                    length = int(self.headers.get("Content-Length", "-1"))
                except ValueError:
                    length = -1
                if not (0 <= length <= 1_048_576):
                    self.reply(400, {"error": "JSON_OBJECT_REQUIRED"})
                    return
                raw = self.rfile.read(length) if length else b""
                try:
                    body = json.loads(raw.decode("utf-8"))
                except (UnicodeError, ValueError):
                    self.reply(400, {"error": "JSON_OBJECT_REQUIRED"})
                    return
                if not isinstance(body, dict):
                    self.reply(400, {"error": "JSON_OBJECT_REQUIRED"})
                    return
                from .engineering.model_audit_gate import (
                    audit_tbdy_model_by_coefficients,
                    audit_tbdy_model_preflight,
                )
                from .model_profile import ModelProfileError
                from .reporting import render_preflight_audit_html
                mode = str(body.get("mode") or "coefficient").strip().casefold()
                if mode not in ("coefficient", "profile", "auto"):
                    self.reply(400, {"error": "INVALID_AUDIT_MODE"})
                    return
                snap = body.get("snapshot")
                model_name = None
                if snap is None:
                    run_id = body.get("run_id")
                    if not isinstance(run_id, str) or _RUN_ID_PATTERN.fullmatch(run_id) is None:
                        self.reply(400, {"error": "RUN_ID_OR_SNAPSHOT_REQUIRED"})
                        return
                    try:
                        report = build_complete_report(output_root, run_id)
                        snap = report.get("source_snapshot")
                        model_name = report.get("model_name") or report.get("model")
                    except (ReportUnavailable, OSError, UnicodeError, TypeError, ValueError, KeyError):
                        self.reply(404, {"error": "VERIFIED_FIVE_CHECK_REPORT_NOT_FOUND"})
                        return
                    if not isinstance(snap, Mapping):
                        audit = _resolve_run_preflight_audit(report)
                        self.reply(200, {
                            "audit": audit,
                            "diagnostic_panel": audit.get("diagnostic_panel", []),
                            "html": render_preflight_audit_html(audit, model_name=model_name),
                            "formal_compliance": "NOT_PROVEN",
                            "engineering_release": "NOT_READY",
                        })
                        return
                if not isinstance(snap, Mapping):
                    self.reply(400, {"error": "SNAPSHOT_MUST_BE_OBJECT"})
                    return
                try:
                    if mode == "profile":
                        audit = audit_tbdy_model_preflight(snap, profile=body.get("profile"), scope=str(body.get("scope") or "upper"))
                    else:
                        def _opt_num(k: str) -> float | None:
                            v = body.get(k)
                            return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
                        audit = audit_tbdy_model_by_coefficients(
                            snap,
                            sds=_opt_num("sds"),
                            sd1=_opt_num("sd1"),
                            declared_d=_opt_num("declared_d"),
                            occupancy_min_n=_opt_num("occupancy_min_n"),
                            occupancy_class=body.get("occupancy_class") if isinstance(body.get("occupancy_class"), str) else None,
                            scope=str(body.get("scope") or "upper"),
                        )
                except (ModelProfileError, ValueError, TypeError, KeyError) as exc:
                    self.reply(422, {"error": str(exc), "engineering_release": "NOT_READY"})
                    return
                self.reply(200, {
                    "audit": audit,
                    "diagnostic_panel": audit.get("diagnostic_panel", []),
                    "html": render_preflight_audit_html(audit, model_name=model_name),
                    "formal_compliance": "NOT_PROVEN",
                    "engineering_release": "NOT_READY",
                })
                return
            if url.path == "/api/release-gate":
                if not _is_allowed_local_origin(self.headers, self.server.server_port):
                    self._drain_rejected_body()
                    self.reply(403, {"error": "CROSS_ORIGIN_DENIED"})
                    return
                if self.headers.get("Transfer-Encoding"):
                    self.reply(400, {"error": "JSON_OBJECT_REQUIRED"})
                    return
                try:
                    length = int(self.headers.get("Content-Length", "-1"))
                except ValueError:
                    length = -1
                if not (0 <= length <= 1_048_576):
                    self.reply(400, {"error": "JSON_OBJECT_REQUIRED"})
                    return
                raw = self.rfile.read(length) if length else b""
                try:
                    body = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, ValueError):
                    self.reply(400, {"error": "JSON_OBJECT_REQUIRED"})
                    return
                if not isinstance(body, dict):
                    self.reply(400, {"error": "JSON_OBJECT_REQUIRED"})
                    return
                run_id = body.get("run_id")
                if not isinstance(run_id, str) or _RUN_ID_PATTERN.fullmatch(run_id) is None:
                    self.reply(400, {"error": "EXACT_RUN_ID_REQUIRED"})
                    return
                signoff = body.get("signoff")
                if signoff is not None and not isinstance(signoff, dict):
                    self.reply(400, {"error": "SIGNOFF_MUST_BE_OBJECT"})
                    return
                try:
                    from .engineer_summary_report import build_engineer_summary
                    from .engineering.release_gate import evaluate_release_gate
                    summary = build_engineer_summary(build_complete_report(output_root, run_id))
                except (ReportUnavailable, OSError, UnicodeError, TypeError, ValueError, KeyError):
                    self.reply(404, {"error": "VERIFIED_FIVE_CHECK_REPORT_NOT_FOUND"})
                    return
                self.reply(200, evaluate_release_gate(summary, signoff=signoff))
                return
            if url.path == "/api/remediation-apply":
                if not _is_allowed_local_origin(self.headers, self.server.server_port):
                    self._drain_rejected_body()
                    self.reply(403, {"status": "REJECTED", "reason": "CROSS_ORIGIN_DENIED"})
                    return
                if self.headers.get("Transfer-Encoding"):
                    self.reply(400, {"status": "REJECTED", "reason": "JSON_OBJECT_REQUIRED"})
                    return
                try:
                    length = int(self.headers.get("Content-Length", "-1"))
                except ValueError:
                    length = -1
                if not (0 < length <= 262_144):
                    self.reply(400, {"status": "REJECTED", "reason": "JSON_OBJECT_REQUIRED"})
                    return
                try:
                    body = json.loads(self.rfile.read(length).decode("utf-8"))
                except (UnicodeError, ValueError):
                    self.reply(400, {"status": "REJECTED", "reason": "JSON_OBJECT_REQUIRED"})
                    return
                if not isinstance(body, dict):
                    self.reply(400, {"status": "REJECTED", "reason": "JSON_OBJECT_REQUIRED"})
                    return
                if body.get("allow_in_place") is not None:
                    self.reply(422, {
                        "status": "REJECTED",
                        "reason": "IN_PLACE_MUTATION_FORBIDDEN_IN_WEB",
                        "formal_compliance": "NOT_PROVEN",
                        "engineering_release": "NOT_READY",
                    })
                    return
                from .remediation_planner import (
                    MVP_PHASE1_ACTION_IDS,
                    PHASE2_ONLY_ACTION_IDS,
                    build_remediation_plan,
                )
                save_as_raw = str(body.get("save_as") or "").strip()
                if not save_as_raw:
                    self.reply(422, {"status": "REJECTED", "reason": "SAVE_AS_REQUIRED_FOR_MODEL_MUTATION"})
                    return
                save_path = Path(save_as_raw)
                if not save_path.is_absolute() or save_path.suffix.casefold() != ".edb":
                    self.reply(422, {"status": "REJECTED", "reason": "SAVE_AS_MUST_BE_ABSOLUTE_EDB_PATH"})
                    return
                if save_path.is_symlink() or any(p.exists() and p.is_symlink() for p in save_path.parents):
                    self.reply(422, {"status": "REJECTED", "reason": "SAVE_AS_SYMLINK_FORBIDDEN"})
                    return
                if save_path.exists():
                    self.reply(422, {"status": "REJECTED", "reason": "SAVE_AS_TARGET_ALREADY_EXISTS"})
                    return
                raw_actions = body.get("selected_actions")
                if not isinstance(raw_actions, list) or not raw_actions:
                    self.reply(422, {"status": "REJECTED", "reason": "NO_MVP_ACTIONS_SELECTED"})
                    return
                selected_actions = list(dict.fromkeys(str(a).strip() for a in raw_actions if str(a).strip()))
                for act in selected_actions:
                    if act in PHASE2_ONLY_ACTION_IDS:
                        self.reply(422, {
                            "status": "REJECTED",
                            "reason": f"PHASE2_ACTION_NOT_ENABLED_IN_MVP:{act}",
                            "formal_compliance": "NOT_PROVEN",
                            "engineering_release": "NOT_READY",
                        })
                        return
                    if act not in MVP_PHASE1_ACTION_IDS:
                        self.reply(422, {"status": "REJECTED", "reason": f"UNKNOWN_REMEDIATION_ACTION:{act}"})
                        return
                action_targets = body.get("action_targets")
                plan_sha = str(body.get("plan_sha256") or "") or None
                rid = str(body.get("run_id") or "").strip()
                if rid:
                    if _RUN_ID_PATTERN.fullmatch(rid) is None:
                        self.reply(400, {"status": "REJECTED", "reason": "EXACT_RUN_ID_REQUIRED"})
                        return
                    if action_targets is None:
                        try:
                            report = build_complete_report(output_root, rid)
                            plan = build_remediation_plan(report, run_id=rid)
                            action_targets = {
                                a["id"]: a.get("targets") or []
                                for a in plan.get("mvp_actions") or ()
                                if isinstance(a, Mapping) and a.get("id")
                            }
                            plan_sha = plan_sha or plan.get("result_sha256")
                        except (ReportUnavailable, OSError, UnicodeError, TypeError, ValueError, KeyError):
                            self.reply(404, {"status": "REJECTED", "reason": "VERIFIED_FIVE_CHECK_REPORT_NOT_FOUND"})
                            return
                if action_targets is not None and not isinstance(action_targets, dict):
                    self.reply(422, {"status": "REJECTED", "reason": "ACTION_TARGETS_MUST_BE_OBJECT"})
                    return
                clear_uids = body.get("clear_override_unique_names")
                if clear_uids is not None and not isinstance(clear_uids, list):
                    self.reply(422, {"status": "REJECTED", "reason": "CLEAR_OVERRIDE_UNIQUE_NAMES_MUST_BE_LIST"})
                    return
                run_analysis_flag = body.get("run_analysis") is True
                if body.get("restore_original_open") is False:
                    self.reply(422, {"status": "REJECTED", "reason": "RESTORE_ORIGINAL_MODEL_REQUIRED_IN_WEB"})
                    return
                restore_orig_flag = True
                if remediation_executor is None and etabs_pid is None:
                    self.reply(422, {
                        "status": "REJECTED",
                        "reason": "ETABS_PID_REQUIRED_FOR_WEB_REMEDIATION",
                        "formal_compliance": "NOT_PROVEN",
                        "engineering_release": "NOT_READY",
                    })
                    return

                if not _LIVE_CAPTURE_LOCK.acquire(blocking=False):
                    self.reply(409, {
                        "status": "BUSY",
                        "reason": "ETABS_SESSION_BUSY",
                        "formal_compliance": "NOT_PROVEN",
                        "engineering_release": "NOT_READY",
                    })
                    return

                job_id = "REM-" + uuid4().hex[:16]
                started_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                with remediation_jobs_lock:
                    _prune_remediation_jobs_locked()
                    remediation_jobs[job_id] = {
                        "job_id": job_id,
                        "status": "RUNNING",
                        "started_at_utc": started_utc,
                        "finished_at_utc": None,
                        "save_as": str(save_path),
                        "selected_actions": selected_actions,
                        "restore_original_open": restore_orig_flag,
                        "receipt": None,
                        "error": None,
                        "formal_compliance": "NOT_PROVEN",
                        "engineering_release": "NOT_READY",
                    }

                def _run_remediation_worker() -> None:
                    try:
                        if remediation_executor is not None:
                            receipt = remediation_executor(
                                save_as=save_path,
                                selected_actions=selected_actions,
                                action_targets=action_targets or {},
                                clear_override_unique_names=clear_uids,
                                run_analysis=run_analysis_flag,
                                restore_original_open=restore_orig_flag,
                                plan_sha256=plan_sha,
                            )
                        else:
                            from .etabs_model_actions import execute_mvp_remediation_on_copy_by_pid
                            receipt = execute_mvp_remediation_on_copy_by_pid(
                                etabs_pid,
                                save_as=save_path,
                                selected_actions=selected_actions,
                                action_targets=action_targets or {},
                                clear_override_unique_names=clear_uids,
                                run_analysis=run_analysis_flag,
                                restore_original_open=restore_orig_flag,
                                plan_sha256=plan_sha,
                            )
                        finished_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                        with remediation_jobs_lock:
                            remediation_jobs[job_id].update({
                                "status": "COMPLETED",
                                "finished_at_utc": finished_utc,
                                "receipt": receipt,
                                "error": None,
                            })
                    except Exception as exc:
                        finished_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                        with remediation_jobs_lock:
                            remediation_jobs[job_id].update({
                                "status": "FAILED",
                                "finished_at_utc": finished_utc,
                                "receipt": None,
                                "error": f"{type(exc).__name__}: {exc}",
                            })
                    finally:
                        _LIVE_CAPTURE_LOCK.release()

                worker = Thread(target=_run_remediation_worker, name=f"yeni-{job_id}", daemon=True)
                worker.start()
                self.reply(202, {
                    "job_id": job_id,
                    "status": "RUNNING",
                    "save_as": str(save_path),
                    "selected_actions": selected_actions,
                    "formal_compliance": "NOT_PROVEN",
                    "engineering_release": "NOT_READY",
                })
                return
            if url.path == "/api/remediation-apply-phase2":
                if not _is_allowed_local_origin(self.headers, self.server.server_port):
                    self._drain_rejected_body()
                    self.reply(403, {"status": "REJECTED", "reason": "CROSS_ORIGIN_DENIED"})
                    return
                if self.headers.get("Transfer-Encoding"):
                    self.reply(400, {"status": "REJECTED", "reason": "JSON_OBJECT_REQUIRED"})
                    return
                try:
                    length = int(self.headers.get("Content-Length", "-1"))
                except ValueError:
                    length = -1
                if not (0 < length <= 262_144):
                    self.reply(400, {"status": "REJECTED", "reason": "JSON_OBJECT_REQUIRED"})
                    return
                try:
                    body = json.loads(self.rfile.read(length).decode("utf-8"))
                except (UnicodeError, ValueError):
                    self.reply(400, {"status": "REJECTED", "reason": "JSON_OBJECT_REQUIRED"})
                    return
                if not isinstance(body, dict):
                    self.reply(400, {"status": "REJECTED", "reason": "JSON_OBJECT_REQUIRED"})
                    return
                if body.get("allow_in_place") is not None:
                    self.reply(422, {
                        "status": "REJECTED",
                        "reason": "IN_PLACE_MUTATION_FORBIDDEN_IN_WEB",
                        "formal_compliance": "NOT_PROVEN",
                        "engineering_release": "NOT_READY",
                    })
                    return
                from .engineering.project_basis import verify_project_basis_record
                from .remediation_planner import PHASE2_ONLY_ACTION_IDS

                save_as_raw = str(body.get("save_as") or "").strip()
                if not save_as_raw:
                    self.reply(422, {"status": "REJECTED", "reason": "SAVE_AS_REQUIRED_FOR_MODEL_MUTATION"})
                    return
                save_path = Path(save_as_raw)
                if not save_path.is_absolute() or save_path.suffix.casefold() != ".edb":
                    self.reply(422, {"status": "REJECTED", "reason": "SAVE_AS_MUST_BE_ABSOLUTE_EDB_PATH"})
                    return
                if save_path.is_symlink() or any(p.exists() and p.is_symlink() for p in save_path.parents):
                    self.reply(422, {"status": "REJECTED", "reason": "SAVE_AS_SYMLINK_FORBIDDEN"})
                    return
                if save_path.exists():
                    self.reply(422, {"status": "REJECTED", "reason": "SAVE_AS_TARGET_ALREADY_EXISTS"})
                    return
                raw_actions = body.get("selected_actions")
                if not isinstance(raw_actions, list) or not raw_actions:
                    self.reply(422, {"status": "REJECTED", "reason": "NO_PHASE2_ACTIONS_SELECTED"})
                    return
                selected_actions = list(dict.fromkeys(str(a).strip() for a in raw_actions if str(a).strip()))
                for act in selected_actions:
                    if act not in PHASE2_ONLY_ACTION_IDS:
                        self.reply(422, {"status": "REJECTED", "reason": f"INVALID_PHASE2_REMEDIATION_ACTION:{act}"})
                        return

                run_analysis_flag = body.get("run_analysis", True) is not False
                if "equivalent_static_auto_seismic_v08" in selected_actions and not run_analysis_flag:
                    self.reply(422, {
                        "status": "REJECTED",
                        "reason": "AUTO_SEISMIC_REQUIRES_ATOMIC_ANALYSIS_AND_V08",
                        "formal_compliance": "NOT_PROVEN",
                        "engineering_release": "NOT_READY",
                    })
                    return

                rid = str(body.get("run_id") or "").strip()
                gate_statuses: dict[str, str] = {}
                basis_candidate = body.get("project_basis")
                if rid:
                    if _RUN_ID_PATTERN.fullmatch(rid) is None:
                        self.reply(400, {"status": "REJECTED", "reason": "EXACT_RUN_ID_REQUIRED"})
                        return
                    if basis_candidate is None:
                        vb_path = output_root / rid / "project_basis.verified.json"
                        if vb_path.is_file() and not vb_path.is_symlink():
                            try:
                                basis_candidate = json.loads(vb_path.read_text(encoding="utf-8"))
                            except (OSError, ValueError):
                                basis_candidate = None
                    try:
                        rep = build_complete_report(output_root, rid)
                        aud = _resolve_run_preflight_audit(rep)
                        for chk in aud.get("checks") or ():
                            if isinstance(chk, Mapping) and chk.get("id"):
                                gate_statuses[str(chk["id"])] = str(chk.get("status") or "").upper()
                    except (ReportUnavailable, OSError, UnicodeError, TypeError, ValueError, KeyError):
                        pass

                try:
                    verified_basis = verify_project_basis_record(basis_candidate)
                except (ValueError, TypeError) as exc:
                    self.reply(422, {
                        "status": "REJECTED",
                        "reason": f"PHASE2_REQUIRES_ENGINEER_VERIFIED_PROJECT_BASIS:{exc}",
                        "formal_compliance": "NOT_PROVEN",
                        "engineering_release": "NOT_READY",
                    })
                    return

                # Server-authoritative gate statuses only: client input can NEVER downgrade a server PASS
                # or fabricate a FAIL to unlock conditional modal/combo mutations.
                if "modal_max_modes_increase" in selected_actions:
                    if gate_statuses.get("modal_mass_participation") == "PASS":
                        self.reply(422, {"status": "REJECTED", "reason": "MODAL_ALREADY_PASS_DO_NOT_MUTATE"})
                        return
                    if gate_statuses.get("modal_mass_participation") != "FAIL":
                        self.reply(422, {"status": "REJECTED", "reason": "MODAL_REQUIRES_SERVER_VERIFIED_FAIL_GATE"})
                        return
                if "missing_combination_families" in selected_actions:
                    if gate_statuses.get("combination_book") == "PASS":
                        self.reply(422, {"status": "REJECTED", "reason": "COMBO_BOOK_ALREADY_PASS_DO_NOT_MUTATE"})
                        return
                    if gate_statuses.get("combination_book") != "FAIL":
                        self.reply(422, {"status": "REJECTED", "reason": "COMBO_BOOK_REQUIRES_SERVER_VERIFIED_FAIL_GATE"})
                        return

                action_configs = body.get("action_configs") or {}
                if not isinstance(action_configs, dict):
                    self.reply(422, {"status": "REJECTED", "reason": "ACTION_CONFIGS_MUST_BE_OBJECT"})
                    return
                if body.get("restore_original_open") is False:
                    self.reply(422, {"status": "REJECTED", "reason": "RESTORE_ORIGINAL_MODEL_REQUIRED_IN_WEB"})
                    return
                restore_orig_flag = True
                if remediation_phase2_executor is None and etabs_pid is None:
                    self.reply(422, {
                        "status": "REJECTED",
                        "reason": "ETABS_PID_REQUIRED_FOR_WEB_REMEDIATION",
                        "formal_compliance": "NOT_PROVEN",
                        "engineering_release": "NOT_READY",
                    })
                    return
                plan_sha = str(body.get("plan_sha256") or "") or None

                if not _LIVE_CAPTURE_LOCK.acquire(blocking=False):
                    self.reply(409, {
                        "status": "BUSY",
                        "reason": "ETABS_SESSION_BUSY",
                        "formal_compliance": "NOT_PROVEN",
                        "engineering_release": "NOT_READY",
                    })
                    return

                job_id = "REM2-" + uuid4().hex[:16]
                started_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                with remediation_jobs_lock:
                    _prune_remediation_jobs_locked()
                    remediation_jobs[job_id] = {
                        "job_id": job_id,
                        "phase": "PHASE_2",
                        "status": "RUNNING",
                        "started_at_utc": started_utc,
                        "finished_at_utc": None,
                        "save_as": str(save_path),
                        "selected_actions": selected_actions,
                        "run_analysis": run_analysis_flag,
                        "restore_original_open": restore_orig_flag,
                        "receipt": None,
                        "error": None,
                        "formal_compliance": "NOT_PROVEN",
                        "engineering_release": "NOT_READY",
                    }

                def _run_phase2_worker() -> None:
                    try:
                        if remediation_phase2_executor is not None:
                            receipt = remediation_phase2_executor(
                                save_as=save_path,
                                selected_actions=selected_actions,
                                project_basis=verified_basis,
                                action_configs=action_configs,
                                preflight_gate_statuses=gate_statuses,
                                run_analysis=run_analysis_flag,
                                restore_original_open=restore_orig_flag,
                                plan_sha256=plan_sha,
                            )
                        else:
                            from .etabs_model_actions import execute_phase2_remediation_on_copy_by_pid
                            receipt = execute_phase2_remediation_on_copy_by_pid(
                                etabs_pid,
                                save_as=save_path,
                                selected_actions=selected_actions,
                                project_basis=verified_basis,
                                action_configs=action_configs,
                                preflight_gate_statuses=gate_statuses,
                                run_analysis=run_analysis_flag,
                                restore_original_open=restore_orig_flag,
                                plan_sha256=plan_sha,
                            )
                        finished_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                        with remediation_jobs_lock:
                            remediation_jobs[job_id].update({
                                "status": "COMPLETED",
                                "finished_at_utc": finished_utc,
                                "receipt": receipt,
                                "error": None,
                            })
                    except Exception as exc:
                        finished_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                        with remediation_jobs_lock:
                            remediation_jobs[job_id].update({
                                "status": "FAILED",
                                "finished_at_utc": finished_utc,
                                "receipt": None,
                                "error": f"{type(exc).__name__}: {exc}",
                            })
                    finally:
                        _LIVE_CAPTURE_LOCK.release()

                worker = Thread(target=_run_phase2_worker, name=f"yeni-{job_id}", daemon=True)
                worker.start()
                self.reply(202, {
                    "job_id": job_id,
                    "phase": "PHASE_2",
                    "status": "RUNNING",
                    "save_as": str(save_path),
                    "selected_actions": selected_actions,
                    "formal_compliance": "NOT_PROVEN",
                    "engineering_release": "NOT_READY",
                })
                return
            if url.path == "/api/vs06-b1-preview":
                # Read-only mathematical preview of two independently SHA-sealed
                # ETABS captures. No COM call, no receipt mutation and no
                # uploaded source echoed to an external service.
                if not _is_allowed_local_origin(self.headers, self.server.server_port):
                    # Windows (WinError 10053): closing an HTTP/1.0 socket
                    # while the client still has POST bytes in flight can
                    # generate a TCP reset before the 403 response is read.
                    # Drain ONLY a declared, bounded request body. This is
                    # byte disposal, never JSON parsing or ETABS processing.
                    # An invalid, transfer-encoded, or oversized body is
                    # rejected without an unbounded drain.
                    try:
                        rejected_length = int(self.headers.get("Content-Length", "-1"))
                    except ValueError:
                        rejected_length = -1
                    if (0 <= rejected_length <= MAX_UPLOAD_BYTES
                            and not self.headers.get("Transfer-Encoding")):
                        previous_timeout = self.connection.gettimeout()
                        try:
                            self.connection.settimeout(2.0)
                            remaining = rejected_length
                            while remaining:
                                chunk = self.rfile.read(min(65536, remaining))
                                if not chunk:
                                    break
                                remaining -= len(chunk)
                        except OSError:
                            # Still deny the request; never hand its bytes to
                            # JSON parsing or evaluate any engineering source.
                            pass
                        finally:
                            self.connection.settimeout(previous_timeout)
                    self.reply(403, {"error": "CROSS_ORIGIN_DENIED"})
                    return
                try:
                    length = int(self.headers.get("Content-Length", ""))
                except ValueError:
                    length = -1
                if length < 1 or length > MAX_UPLOAD_BYTES or self.headers.get("Transfer-Encoding"):
                    self.reply(413, {"error": "VS06_B1_PREVIEW_SIZE_INVALID",
                                     "max_bytes": MAX_UPLOAD_BYTES})
                    return
                try:
                    raw = self.rfile.read(length)
                    data = json.loads(raw.decode("utf-8"))
                    if not isinstance(data, dict) or set(data) != {"geometry", "wall_loads", "options"}:
                        raise ValueError("VS06_B1_PREVIEW_PAYLOAD_SHAPE")
                    options = data["options"]
                    if not isinstance(options, dict) or set(options) - {
                        "wall_type", "unit_weight_kN_m3",
                        "unit_weight_min_kN_m3", "unit_weight_max_kN_m3",
                        "opening_fraction", "low_load_ratio_cutoff",
                        "shear_modulus_mpa", "R_base"}:
                        raise ValueError("VS06_B1_PREVIEW_OPTIONS_INVALID")
                    from .b1_source_bridge import evaluate_b1_sources
                    from .b1_source_bridge import render_b1_html
                    result = evaluate_b1_sources(data["geometry"], data["wall_loads"], **options)
                    self.reply(200, {"result": result, "html": render_b1_html(result)})
                except (UnicodeError, ValueError, TypeError, KeyError, ArithmeticError) as exc:
                    self.reply(422, {"error": str(exc),
                                     "formal_compliance": "NOT_PROVEN"})
                return
            if url.path in ("/api/apply-rebar-selection", "/api/project-parameters"):
                if not _is_allowed_local_origin(self.headers, self.server.server_port):
                    self.reply(403, {"status": "REJECTED", "reason": "CROSS_ORIGIN_DENIED"})
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0") or "0")
                except ValueError:
                    self.reply(400, {"status": "REJECTED", "reason": "INVALID_CONTENT_LENGTH"})
                    return
                if not 0 <= length <= 1_048_576 or self.headers.get("Transfer-Encoding"):
                    self.reply(400, {"status": "REJECTED", "reason": "INVALID_BODY_LENGTH"})
                    return
                try:
                    body = json.loads(self.rfile.read(length).decode("utf-8")) if length > 0 else {}
                    if not isinstance(body, dict):
                        raise ValueError("JSON_OBJECT_REQUIRED")
                    if "verified_run_id" in body and (url.path!="/api/apply-rebar-selection" or
                            body.get("whole_building") is not True or
                            not isinstance(body["verified_run_id"], str) or
                            _RUN_ID_PATTERN.fullmatch(body["verified_run_id"]) is None or
                            set(body)!={"base_run_id","whole_building","verified_run_id"} or url.query):
                        raise ValueError("VERIFIED_ARCHIVE_REPLAY_REQUIRES_EXACT_SOURCE_AND_RUN")
                    q = parse_qs(url.query)
                    base_run_id = body.get("base_run_id") or (q.get("base_run_id") or [""])[0]
                    if not isinstance(base_run_id, str) or _RUN_ID_PATTERN.fullmatch(base_run_id) is None:
                        raise ValueError("VALID_BASE_RUN_ID_REQUIRED")
                    base_report = build_complete_report(output_root, base_run_id)
                    if base_report["source_mode"] != "LIVE_ETABS":
                        raise ValueError("LIVE_ETABS_BASE_RUN_REQUIRED")
                    if url.path == "/api/project-parameters":
                        from .engineering.seismic_profile import normalize_values
                        from .engineering.seismic_input_review import require_reviewable
                        profile = base_report.get("seismic_project_profile") or {}
                        if q or set(body) not in ({"base_run_id", "project_parameters"}, {"base_run_id", "confirm_project_profile"},
                                                  {"base_run_id", "refresh_project_profile"}):
                            raise ValueError("PROJECT_PARAMETER_REQUEST_INVALID")
                        if "refresh_project_profile" in body:
                            if body["refresh_project_profile"] is not True:
                                raise ValueError("PROJECT_PARAMETER_REQUEST_INVALID")
                        elif "confirm_project_profile" in body:
                            if base_report.get("seismic_profile_origin") != "SEALED_RUN_RESULT":
                                raise ValueError("REFRESH_PROJECT_DEFAULTS_BEFORE_CONFIRMATION")
                            require_reviewable(profile, body["confirm_project_profile"])
                            if profile["review"]["status"] == "CONFIRMED":
                                self.reply(200, {"run_id": base_run_id, "seismic_project_profile": profile,
                                                 "model_name": base_report.get("model_name")})
                                return
                        else:
                            for key, value in normalize_values(body["project_parameters"]).items():
                                field = profile.get("fields", {}).get(key, {})
                                if field.get("origin") in {"ETABS_FUNCTION", "ETABS_PROJECT", "DERIVED"} and field["value"] != value:
                                    raise ValueError("PROJECT_PARAMETER_CONFLICT:" + key)
                    source_directory = output_root / base_run_id
                    source_path = source_directory / "input.source"
                    if (source_path.is_symlink() or not source_path.is_file()
                            or not 0 < source_path.stat().st_size <= _MAX_SOURCE_BYTES):
                        raise ValueError("SOURCE_PATH_MISSING_OR_UNSAFE")
                    source_raw = archive_bytes(source_path)
                    if sha256(source_raw).hexdigest() != base_report["source_provenance"]["input_sha256"]:
                        raise ValueError("SCENARIO_BASE_SOURCE_HASH_MISMATCH")
                    selection_overrides = {}
                    for key, kind in (("beam_selection", "beam"), ("column_selection", "column")):
                        if key in body:
                            selection_overrides[key] = _parse_rebar_selection_spec(body[key], kind)
                        elif key in q:
                            if len(q[key]) != 1:
                                raise ValueError(f"Multiple {key} parameters are not allowed.")
                            selection_overrides[key] = _parse_rebar_selection_spec(q[key][0], kind)
                    scenario_request = body.get("design_scenario")
                    if scenario_request is not None:
                        if not isinstance(scenario_request, dict):
                            raise ValueError("SCENARIO_REQUEST_OBJECT_REQUIRED")
                        if selection_overrides:
                            raise ValueError("SCENARIO_AND_SELECTION_FLAGS_ARE_EXCLUSIVE")
                        selection_overrides = None
                    case = base_report["modal_case"]
                    pier_forces = body.get("pier_forces")
                    solve_copy = body.get("solve_wall_copy") is True
                    if solve_copy and not (allow_private_wall_analysis and etabs_pid and body.get("read_missing_wall_forces") is True):
                        raise ValueError("PRIVATE_WALL_ANALYSIS_REQUIRES_ENABLED_SERVER_AND_EXPLICIT_WALL_REQUEST")
                    if body.get("read_missing_wall_forces") is True:
                        if body.get("whole_building") is not True or pier_forces is not None or scenario_request is not None:
                            raise ValueError("WALL_BATCH_REQUIRES_ONE_WHOLE_BUILDING_SOURCE")
                        pier_forces = read_missing_wall_forces(json.loads(source_raw), source_raw, source_directory, etabs_pid,
                                                              private_replay_root=output_root if solve_copy else None)
                except ReportUnavailable as exc:
                    self.reply(404, {"status": "REJECTED", "reason": str(exc)})
                    return
                except (OSError, ValueError, TypeError, RuntimeError, KeyError) as exc:
                    self.reply(422, {"status": "REJECTED", "reason": str(exc)})
                    return
                _execute_and_reply_live_payload(
                    self, output_root, base_report["source_snapshot"], case, suite=True,
                    verified_run_id=body.get("verified_run_id"),
                    source_raw=source_raw, source_directory=source_directory,
                    selection_overrides=selection_overrides if url.path == "/api/apply-rebar-selection" else None,
                    project_parameters=body.get("project_parameters"), confirm_project_profile=body.get("confirm_project_profile"),
                    scenario_request=scenario_request,
                    whole_building=body.get("whole_building", False),
                    pier_forces=pier_forces,
                    wall_hinge_aggregate_storeys=body.get("wall_hinge_aggregate_storeys"),
                    maximum_aggregate_mm=body.get("maximum_aggregate_mm"),
                )
                return
            if url.path in ("/api/live-modal", "/api/live-suite", "/api/live-vs04", "/api/etabs-session"):
                # Browser can POST to loopback from a foreign page; reject any
                # declared cross-site origin before touching the ETABS session.
                if not _is_allowed_local_origin(self.headers, self.server.server_port):
                    self.reply(403, {"status": "REJECTED", "reason": "CROSS_ORIGIN_DENIED"})
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    length = -1
                if length != 0 or self.headers.get("Transfer-Encoding"):
                    self.reply(400, {"status": "REJECTED", "reason": "LIVE_REQUEST_MUST_HAVE_NO_BODY"})
                    # A Windows socket closed with unread incoming bytes may reset
                    # before the peer can read the rejection. Drain a small framed
                    # body after sending the response. Capture is never dispatched.
                    if 0 < length <= 8192 and not self.headers.get("Transfer-Encoding"):
                        timeout = self.connection.gettimeout()
                        try:
                            self.connection.settimeout(.5)
                            self.rfile.read(length)
                        except OSError:
                            pass
                        finally:
                            self.connection.settimeout(timeout)
                    return
                query = parse_qs(url.query)
                session_only = url.path == "/api/etabs-session"
                cases = query.get("case", [])
                case = cases[0] if len(cases) == 1 else ""
                if session_only and query:
                    self.reply(400, {"status": "REJECTED", "reason": "ETABS_SESSION_TAKES_NO_PARAMETERS"})
                    return
                if not session_only and (not case or case != case.strip() or len(case) > 120):
                    self.reply(400, {"status": "REJECTED", "reason": "EXACT_MODAL_CASE_REQUIRED"})
                    return
                capture_options = {}
                rebar_selection_opts: dict[str, Any] = {}
                whole_building = False
                hinge_storeys = None
                if not session_only and set(query) != {"case"}:
                    try:
                        if url.path != "/api/live-vs04":
                            raise ValueError("Use the combined capture for check-specific options.")
                        if "whole_building" in query:
                            if query["whole_building"] not in (["true"], ["false"]):
                                raise ValueError("BUILDING_SCOPE_OPTION_INVALID")
                            whole_building = query["whole_building"] == ["true"]
                        hinge_storeys = query.get("wall_hinge_aggregate_storey")
                        if hinge_storeys is not None and not whole_building:
                            raise ValueError("BUILDING_SCOPE_OPTION_INVALID")
                        for sel_key, sel_kind in (("beam_selection", "beam"), ("column_selection", "column")):
                            if sel_key in query:
                                vals = query[sel_key]
                                if len(vals) != 1:
                                    raise ValueError(f"Multiple {sel_key} parameters are not allowed.")
                                rebar_selection_opts[sel_key] = _parse_rebar_selection_spec(vals[0], sel_kind)
                        axial_query = {
                            k: v for k, v in query.items()
                            if k not in ("beam_selection", "column_selection", "whole_building", "wall_hinge_aggregate_storey")
                        }
                        if set(axial_query) - {"case"}:
                            capture_options["column_axial_request"] = _column_axial_request(axial_query, output_root)
                        if whole_building and (capture_options.get("column_axial_request") or {}).get("pmm_member") != "ALL":
                            raise ValueError("BUILDING_DESIGN_REQUIRES_ALL_COLUMNS")
                        if rebar_selection_opts and not (capture_options.get("column_axial_request") or {}).get("pmm_member"):
                            raise ValueError("Rebar selection requires a column PMM capture. Select the column PMM action and a member or ALL.")
                    except (ReportUnavailable, ValueError, TypeError) as exc:
                        self.reply(422, {"status": "CAPTURE_REJECTED", "reason": str(exc)})
                        return
                # Import COM only for explicit requests. The worker owns its COM lifecycle.
                if not _LIVE_CAPTURE_LOCK.acquire(blocking=False):
                    self.reply(409, {"status": "CAPTURE_BUSY", "reason": "ETABS_CAPTURE_ALREADY_RUNNING"})
                    return
                try:
                    if session_only:
                        from .live_etabs import select_etabs_capture_units
                        session = select_etabs_capture_units(etabs_pid)["after"]
                        self.reply(200, {
                            "etabs_session": session, "required_units_code": CAPTURE_UNIT_CODE,
                            "required_units_label": CAPTURE_UNIT_LABEL,
                        })
                        return
                    if live_capture is not None:
                        payload = live_capture(case, **capture_options)
                    else:
                        if url.path in ("/api/live-suite", "/api/live-vs04"):
                            from .live_etabs import read_quick_suite_from_running_etabs
                            payload = read_quick_suite_from_running_etabs(
                                case, with_vs04=(url.path == "/api/live-vs04"), process_id=etabs_pid,
                                **capture_options)
                        else:
                            from .live_etabs import read_modal_from_running_etabs
                            payload = read_modal_from_running_etabs(case, process_id=etabs_pid)
                except EtabsConnectionError as exc:
                    self.reply(503, {
                        "status": "CAPTURE_REJECTED", "code": "ETABS_CONNECTION_UNAVAILABLE",
                        "reason": str(exc), "engineering_release": "NOT_READY",
                    })
                    return
                except EtabsUnitsError as exc:
                    self.reply(503, {
                        "status": "CAPTURE_REJECTED", "reason": f"{type(exc).__name__}: {exc}",
                        "etabs_session": exc.session, "required_units_code": CAPTURE_UNIT_CODE,
                        "required_units_label": CAPTURE_UNIT_LABEL, "engineering_release": "NOT_READY",
                    })
                    return
                except Exception as exc:
                    self.reply(503, {
                        "status": "CAPTURE_REJECTED", "reason": f"{type(exc).__name__}: {exc}",
                        "engineering_release": "NOT_READY",
                    })
                    return
                finally:
                    _LIVE_CAPTURE_LOCK.release()
                # Actual OAPI source is now represented by this immutable local
                # input; it is never sent to GitHub or to another host.
                if not isinstance(payload, dict) or payload.get("source_mode") != "LIVE_ETABS":
                    self.reply(422, {"status": "CAPTURE_REJECTED", "reason": "LIVE_SOURCE_MODE_REQUIRED"})
                    return
                if capture_options and ((payload.get("column_axial") or {}).get("request")
                                        != capture_options["column_axial_request"]):
                    self.reply(422, {"status": "CAPTURE_REJECTED", "reason": "COLUMN_AXIAL_SOURCE_REQUEST_UNBOUND"})
                    return
                if url.path == "/api/live-vs04" and "analysis_sources" not in payload:
                    self.reply(422, {"status": "CAPTURE_REJECTED", "reason": "VS04_CAPTURE_MISSING"})
                    return
                if url.path == "/api/live-vs04" and (
                        payload["analysis_sources"].get("pipeline_stage_required") is True
                        and not all(isinstance(payload.get(k), dict) for k in
                                    ("vs04_basis_probe", "vs04_diaphragm_probe"))):
                    self.reply(422, {"status": "CAPTURE_REJECTED",
                                     "reason": "VS04_REQUIRED_SAME_SESSION_SOURCES_MISSING"})
                    return
                source_raw = None
                pier_forces = None
                if whole_building and etabs_pid is not None and live_capture is None:
                    source_raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
                    try:
                        pier_forces = read_missing_wall_forces(payload, source_raw, output_root, etabs_pid)
                    except (OSError, ValueError, TypeError, RuntimeError, KeyError) as exc:
                        self.reply(422, {"status": "BLOCKED_ENGINEERING_SOURCE", "reason": str(exc),
                                         "engineering_release": "NOT_READY"})
                        return
                _execute_and_reply_live_payload(
                    self, output_root, payload, case,
                    suite=url.path in ("/api/live-suite", "/api/live-vs04"),
                    source_raw=source_raw, pier_forces=pier_forces,
                    selection_overrides=rebar_selection_opts or None,
                    whole_building=whole_building, wall_hinge_aggregate_storeys=hinge_storeys,
                )
                return
            if url.path not in ("/api/discovery", "/api/modal", "/api/modal-schema"):
                self.reply(404, {"error": "NOT_FOUND"})
                return
            length_value = self.headers.get("Content-Length")
            try:
                length = int(length_value or "")
            except ValueError:
                self.reply(411, {"error": "CONTENT_LENGTH_REQUIRED"})
                return
            if length <= 0 or length > MAX_UPLOAD_BYTES:
                self.reply(413, {"error": "UPLOAD_SIZE_INVALID", "limit_bytes": MAX_UPLOAD_BYTES})
                return
            raw = self.rfile.read(length)
            input_sha = sha256(raw).hexdigest()
            run = ReceiptRun(output_root)
            # Preserve input on disk under a non-JSON extension so the old CLI
            # receipt discovery keeps its previous semantics.
            run.archive_input(raw, expected_sha256=input_sha)
            try:
                payload = json.loads(raw.decode("utf-8"))
                if not isinstance(payload, dict):
                    raise SourceError("The source JSON must be an object")
                if url.path == "/api/discovery":
                    result = review_preflight(payload)
                    run.record("discovery", result, input_sha256=input_sha)
                elif url.path == "/api/modal-schema":
                    result = review_modal_schema(payload)
                    run.record("schema-discovery", result, input_sha256=input_sha)
                else:
                    query = parse_qs(url.query)
                    case = query.get("case", [""])[0].strip()
                    if not case:
                        raise SourceError("A modal case name is required")
                    result = _calculate_modal(payload, case=case, run=run, input_sha=input_sha)
                self.reply(200, {"run_id": run.run_id, "result": result, "engineering_release": "NOT_READY"})
            except (ValueError, UnicodeError, KeyError, TypeError) as exc:
                result = {"status": "REJECTED", "reason": str(exc), "engineering_release": "NOT_READY"}
                run.record("rejected", result, input_sha256=input_sha)
                self.reply(422, {"run_id": run.run_id, "result": result})

    Handler.read_history = staticmethod(history_view.read)
    Handler.close_history = staticmethod(history_view.close)
    return Handler


def serve(*, host: str = "127.0.0.1", port: int = 8765, output_root: Path = Path(".receipts"),
          etabs_pid: int | None = None, allow_private_wall_analysis=False) -> None:
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("VS01 web UI accepts localhost only; use a trusted port forward in Codespaces")
    handler = make_handler(Path(output_root), etabs_pid=etabs_pid,
                           allow_private_wall_analysis=allow_private_wall_analysis)
    with WorkspaceHTTPServer((host, port), handler, bind_and_activate=False) as server:
        try:
            server.server_bind()
            if os.name == "nt":
                handler.read_history()
            server.server_activate()
            target = f"PID {etabs_pid}" if etabs_pid is not None else "active instance"
            print(f"TBDY Next Engine VS01: http://{host}:{server.server_port} | receipts: {output_root} "
                  f"| ETABS: {target}, connection sets {CAPTURE_UNIT_LABEL}",
                  flush=True)
            server.serve_forever()
        finally:
            handler.close_history()
