"""One CLI, two bounded commands; output receipts locally, never to GitHub."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from .source import SourceError, artifact_sha256, parse_modal_capture, read_json, review_preflight
from .case_roles import REFERENCE_FAMILY_CASE_ROLES
from .modal import evaluate_modal_mass
from .receipts import ReceiptRun


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="TBDY Next Engine — verified small vertical slices")
    actions = parser.add_subparsers(dest="action", required=True)
    for name in ("inspect-preflight", "check-modal"):
        command = actions.add_parser(name)
        command.add_argument("--input", type=Path, required=True)
        command.add_argument("--out", type=Path, required=True)
        if name == "check-modal":
            command.add_argument("--case", required=True)
    unpack = actions.add_parser("export-archive", help="Write original bytes from an archived source or result payload")
    unpack.add_argument("--source", type=Path, required=True)
    unpack.add_argument("--out", type=Path, required=True, help="New output file")
    service = actions.add_parser("serve", help="Local web UI for one implemented vertical slice")
    service.add_argument("--host", default="127.0.0.1")
    service.add_argument("--port", type=int, default=8765)
    service.add_argument("--out", type=Path, default=Path(".receipts"))
    service.add_argument("--etabs-pid", type=int, help="Attach only to this ETABS process ID")
    service.add_argument("--allow-private-wall-analysis", action="store_true",
                         help="Enable an explicitly requested wall analysis on a new private copy")
    service.add_argument("--prepare-etabs-units", action="store_true", help=argparse.SUPPRESS)
    units = actions.add_parser("etabs-units", help="Inspect or select the API units of one ETABS process")
    units.add_argument("--etabs-pid", type=int, required=True, help="Running ETABS process ID")
    units.add_argument("--use-kn-m-c", action="store_true", help="Select kN, m, C for the locked model")
    columns = actions.add_parser("import-column-bank", help="Verify an offline native column ZIP; no ETABS call")
    columns.add_argument("--input", type=Path, required=True)
    columns.add_argument("--historical-db", type=Path)
    columns.add_argument("--out", type=Path, default=Path(".receipts"))
    demands = actions.add_parser("inspect-column-demands", help="Derive CE-02 from an existing bank without copying its ZIP/SQLite")
    demands.add_argument("--run-id", required=True)
    demands.add_argument("--out", type=Path, default=Path(".receipts"))
    demands.add_argument("--pmm", action="store_true", help="Evaluate the three proposed cages against all static vectors")
    demands.add_argument("--shear", action="store_true", help="Compare proposed transverse steel with every static V2/V3 source state")
    demands.add_argument("--joints", action="store_true", help="Inspect native joint topology and conditional geometric references offline")
    demands.add_argument("--kinematics", action="store_true", help="Link static force-cut pairs and joint displacement states offline")
    demands.add_argument("--sensitivity", action="store_true", help="Inspect explicit TS500 stiffness and effective-length parameter families offline")
    demands.add_argument("--overview", action="store_true", help="Summarize conditional member results and exact source coverage offline")
    demands.add_argument("--quality", action="store_true", help="Independently compare primary-critical PMM capacities offline")
    demands.add_argument("--scwb", action="store_true", help="Inspect source-bound SCWB rosters and N-dependent column references offline")
    demands.add_argument("--beams", action="store_true", help="Inspect exact beam-end area sources and proposed signed N=0 capacities offline")
    demands.add_argument("--scwb-scenarios", action="store_true", help="Compare explicit column/beam proposal capacities with native joint signs offline")
    demands.add_argument("--spectral", action="store_true", help="Replay scalar spectral envelopes only; no PMM calculation or new source copy")
    demands.add_argument("--column-cage", choices=('16Φ24','16Φ28','16Φ32'), help="Display column proposal for --scwb-scenarios")
    demands.add_argument("--beam-diameter", type=int, choices=(16,20,24), help="Display beam diameter proposal for --scwb-scenarios")
    spectral = actions.add_parser("inspect-spectral-design", help="VS26 conditional sign candidates and existing PMM, entirely offline")
    spectral.add_argument("--run-id", required=True)
    spectral.add_argument("--out", type=Path, default=Path(".receipts"))
    spectral.add_argument("--member")
    spectral.add_argument("--case", dest="output_case")
    spectral.add_argument("--cage", choices=("16Φ24","16Φ28","16Φ32"))
    spectral.add_argument("--candidates", action="store_true", help="Bounded candidate page with source and numeric traces")
    spectral.add_argument("--offset", type=int, default=0)
    spectral.add_argument("--limit", type=int, default=200)
    spectral_files = spectral.add_mutually_exclusive_group()
    spectral_files.add_argument("--json", type=Path, dest="json_path", help="Write this exact bounded page, exclusively to a new file")
    spectral_files.add_argument("--html", type=Path, dest="html_path", help="Write a compact HTML report of this exact page")
    spectral_files.add_argument("--forensic", type=Path, help="Write all VS26 records as a ZIP; filters are forbidden")
    golden = actions.add_parser("inspect-golden-regression", help="Replay the pinned report bank against existing YENI kernels, separately from ETABS")
    golden.add_argument("--source-dir", type=Path, help="Optionally rehash the four original PDFs and two original audit ZIPs")
    golden.add_argument("--require-complete", action="store_true", help="Exit 3 when mandatory engineering report coverage remains incomplete")
    golden_files = golden.add_mutually_exclusive_group()
    golden_files.add_argument("--json", type=Path, dest="json_path")
    golden_files.add_argument("--html", type=Path, dest="html_path")
    live_column = actions.add_parser(
        "reconcile-live-column",
        help="Recompute one live static Grav_Ult PMM and bind R08 geometry (numeric-only)")
    for name in ("live-receipt", "lc-dl-run", "combo-capture", "combo-pmm", "geometry"):
        live_column.add_argument("--" + name, type=Path, required=True)
    live_column.add_argument("--out", type=Path, required=True)
    story_pdelta = actions.add_parser(
        "precheck-story-pdelta",
        help="Screen direction-matched RSX/RSY story shear, G+nQ and drift (numeric-only)")
    story_pdelta.add_argument("--input", type=Path, required=True)
    story_pdelta.add_argument("--out", type=Path, required=True)
    actions.add_parser("pipeline-plan", help="Print the single stage registry and its 94-node DAG coverage")
    reopen = actions.add_parser("reopen-pipeline", help="Verify and reopen a sealed whole-building run by ID")
    reopen.add_argument("--out", type=Path, required=True, help="Root containing the sealed runs")
    reopen.add_argument("--run-id", required=True)
    reopen.add_argument("--case", default="Modal")
    replay = actions.add_parser(
        "run-pipeline",
        help="Replay one archived LIVE_ETABS input.source through the same pipeline the web console runs")
    replay.add_argument("--drift-reference", type=Path, help="Printed effective-drift reference rows for workbench 3.1")
    replay.add_argument("--equivalent-static-tables", type=Path, help="Sealed, same-solution Base Reactions and Story Forces for workbench 2.3")
    replay.add_argument("--equivalent-static-readback", type=Path, help="Reviewed static-case period readback metadata for an explicitly linked reference solution")
    replay.add_argument("--equivalent-static-export", type=Path, help="Exported ETABS text deck matching --equivalent-static-readback")
    replay.add_argument("--floor-opening-plan", type=Path, help="Reviewed ETABS storey outline and opening point IDs for A2-I")
    replay.add_argument("--raft-contact-source", type=Path, help="Same-solution mat joint displacements and grounded spring reactions")
    replay.add_argument("--raft-punching-source", type=Path, help="Original static strength step and adopted local mat reinforcement")
    replay.add_argument("--raft-column-source", type=Path, help="Original mat fields and joint actions for the column punching inventory")
    replay.add_argument("--phase2-sls-shell-inputs", type=Path, help="Sealed Phase 2 slab flexure/SLS and beam SLS input packet")
    replay.add_argument("--drift-member", type=Path,
                        help="Inspect one source-bound member, endpoint pair and eccentricity for workbench 3.1")
    replay.add_argument("--source", type=Path, required=True, help="Archived input.source of a live run")
    replay.add_argument("--case", required=True, help="Exact modal case used by that run")
    replay.add_argument("--out", type=Path, required=True, help="Receipt root for the replay run")
    replay.add_argument("--compare-run", type=Path, help="Existing RUN-* directory; every stage payload must match")
    replay.add_argument("--design-scenario", type=Path, help="Explicit source-bound offline design scenario JSON")
    replay.add_argument("--project-parameters", type=Path, help="JSON object with project seismic inputs")
    replay.add_argument("--confirm-project-profile", metavar="SHA256", help="Confirm the displayed seismic input review")
    replay.add_argument("--whole-building", action="store_true",
                        help="Run all physical members and building checks, then write the sealed HTML report")
    replay.add_argument("--wall-hinge-aggregate-storey", action="append", metavar="STOREY",
                        help="Adopt a lower wall hinge only in this storey's frame critical-load sum")
    replay.add_argument("--maximum-aggregate-mm", type=float, help="Largest aggregate for wall detailing in mm (project default 20)")
    replay.add_argument("--pier-forces", type=Path, help="Original pier-forces gateway capture for the whole-building run")
    replay.add_argument("--etabs-pid", type=int, help="Read missing wall results from this solved ETABS instance during a whole-building run")
    replay.add_argument("--solve-wall-copy", action="store_true",
                        help="Open and solve an input-identical private EDB if wall data are missing")
    replay.add_argument("--wall-replay-source", type=Path,
                        help="Process a saved private wall read against the original controls without ETABS")
    replay.add_argument("--basement-matrices", type=Path, metavar="CASE.TXA",
                        help="Attach the private ETABS modal matrix files for the basement period comparison")
    replay.add_argument("--basement-ground-storey", metavar="STOREY", help="Ground-floor storey identity for the imported matrix pair")
    replay.add_argument(
        "--beam-selection",
        help="'default', named preset (e.g. TBDY_DUCTILE_BEAM_16_10_80_4LEG or preset:<ID>), or path to JSON policy",
    )
    replay.add_argument(
        "--column-selection",
        help="'default', named preset (e.g. TBDY_DUCTILE_COLUMN_14_12_75 or preset:<ID>), or path to JSON policy",
    )
    summary_cmd = actions.add_parser(
        "engineer-summary",
        help="Build a compact, single-authority Engineer Summary Report (HTML/JSON) from a sealed run")
    summary_cmd.add_argument("--out", type=Path, required=True, help="Receipt root containing the RUN-* directory")
    summary_cmd.add_argument("--run-id", required=True, help="Sealed RUN-* identifier")
    summary_cmd.add_argument("--html", type=Path, dest="html_path", help="Write compact A4-printable HTML summary")
    summary_cmd.add_argument("--json", type=Path, dest="json_path", help="Write structured summary JSON")
    summary_cmd.add_argument(
        "--lang",
        choices=("en", "tr", "bilingual"),
        default="en",
        help="Report language mode: en (default), tr, or bilingual",
    )
    beta_cmd = actions.add_parser(
        "apply-beta-scale",
        help="Compute TBDY 4.8.4.1 beta_E and apply scaling to RSX/RSY on a safe ETABS copy")
    beta_cmd.add_argument("--etabs-pid", type=int, required=True, help="Running ETABS process ID")
    beta_cmd.add_argument("--save-as", type=Path, help="New .EDB copy path (required unless --allow-in-place)")
    beta_cmd.add_argument("--allow-in-place", action="store_true", help="Modify active .EDB after creating .bak.EDB backup")
    beta_cmd.add_argument("--case-x", default=REFERENCE_FAMILY_CASE_ROLES["spectrum_case_x"])
    beta_cmd.add_argument("--case-y", default=REFERENCE_FAMILY_CASE_ROLES["spectrum_case_y"])
    beta_cmd.add_argument("--static-x", default="LC_EQX")
    beta_cmd.add_argument("--static-y", default="LC_EQY")
    beta_cmd.add_argument("--beta-x", type=float)
    beta_cmd.add_argument("--beta-y", type=float)
    beta_cmd.add_argument("--gamma-e-regular", action="store_true", help="Use gamma_E=0.80 (default conservative 0.90)")
    beta_cmd.add_argument("--no-run-analysis", action="store_true", help="Write scaled copy without running analysis")
    beta_cmd.add_argument("--out", type=Path, help="Optional JSON receipt output file")
    scut_cmd = actions.add_parser(
        "define-section-cuts",
        help="Define standard wall (Etex-Perde), storey, and optional diaphragm Section Cuts on a safe ETABS copy")
    scut_cmd.add_argument("--etabs-pid", type=int, required=True, help="Running ETABS process ID")
    scut_cmd.add_argument("--save-as", type=Path, help="New .EDB copy path (required unless --allow-in-place)")
    scut_cmd.add_argument("--allow-in-place", action="store_true", help="Modify active .EDB after creating .bak.EDB backup")
    scut_cmd.add_argument("--base-story", default="+0.00")
    scut_cmd.add_argument("--wall-cut-name", default="Etex-Perde")
    scut_cmd.add_argument("--case-x", default=REFERENCE_FAMILY_CASE_ROLES["spectrum_case_x"])
    scut_cmd.add_argument("--case-y", default=REFERENCE_FAMILY_CASE_ROLES["spectrum_case_y"])
    scut_cmd.add_argument("--static-x", default="LC_EQX")
    scut_cmd.add_argument("--static-y", default="LC_EQY")
    scut_cmd.add_argument("--include-diaphragm-cuts", action="store_true")
    scut_cmd.add_argument("--no-story-cuts", action="store_true")
    scut_cmd.add_argument("--no-run-analysis", action="store_true")
    scut_cmd.add_argument("--out", type=Path, help="Optional JSON receipt output file")
    fix_cmd = actions.add_parser(
        "fix-preflight-copy",
        help="Apply G1 Table 4.2 area modifiers and 5%% RS eccentricity fixes on a safe ETABS copy")
    fix_cmd.add_argument("--etabs-pid", type=int, required=True, help="Running ETABS process ID")
    fix_cmd.add_argument("--save-as", type=Path, required=True, help="New .EDB copy path (never overwrites original)")
    fix_cmd.add_argument("--profile", default="auto", help="Model profile ID, 'auto', or path to .json file")
    fix_cmd.add_argument("--scope", choices=("upper", "lower"), default="upper")
    fix_cmd.add_argument("--case", default=None, help="Optional modal load case name")
    fix_cmd.add_argument("--no-run-analysis", action="store_true", help="Write fixed copy without running analysis")
    fix_cmd.add_argument("--out", type=Path, help="Optional JSON receipt output file")
    plan_cmd = actions.add_parser(
        "remediation-plan",
        help="Build read-only dry-run ETABS Save-As remediation plan from a sealed run")
    plan_cmd.add_argument("--run-id", required=True, help="Sealed run ID (RUN-...)")
    plan_cmd.add_argument("--out", type=Path, required=True, help="Receipt root directory containing the run")
    plan_cmd.add_argument("--project-basis", type=Path, default=None, help="Optional verified project_basis JSON file")
    plan_cmd.add_argument("--json-out", type=Path, default=None, help="Optional output JSON path")
    diff_cmd = actions.add_parser(
        "remediation-diff",
        help="Compare two sealed runs (Before vs After remediation copy) without ETABS COM")
    diff_cmd.add_argument("--before-run-id", required=True, help="Baseline run ID (RUN-...)")
    diff_cmd.add_argument("--after-run-id", required=True, help="Post-remediation run ID (RUN-...)")
    diff_cmd.add_argument("--out", type=Path, required=True, help="Receipt root directory containing before run")
    diff_cmd.add_argument("--after-out", type=Path, default=None, help="Optional separate receipt root for after run")
    diff_cmd.add_argument("--json-out", type=Path, default=None, help="Optional output JSON path")
    apply_cmd = actions.add_parser(
        "apply-remediation-copy",
        help="Execute Phase R1 (mvp) or Phase R2 (phase2) remediation strictly on a new Save-As .EDB copy")
    apply_cmd.add_argument("--etabs-pid", type=int, required=True, help="Running ETABS process ID (required)")
    apply_cmd.add_argument("--save-as", type=Path, required=True, help="New .EDB copy path (never overwrites original)")
    apply_cmd.add_argument("--phase", choices=("mvp", "phase2"), required=True, help="Remediation phase to execute")
    apply_cmd.add_argument("--actions", required=True, help="Comma-separated action IDs")
    apply_cmd.add_argument("--config-json", type=Path, required=True, help="JSON file of action_targets (mvp) or action_configs (phase2)")
    apply_cmd.add_argument("--project-basis", type=Path, default=None, help="Verified project_basis JSON (required for phase2)")
    apply_cmd.add_argument("--no-run-analysis", action="store_true", help="Skip analysis on copy (forbidden for Auto Seismic)")
    apply_cmd.add_argument("--out", type=Path, default=None, help="Optional JSON receipt output path")
    detect_cmd = actions.add_parser(
        "detect-profile",
        help="Auto-detect matching bundled TBDY-2018 model profile (offline snapshot JSON or live read-only ETABS)")
    detect_src = detect_cmd.add_mutually_exclusive_group(required=True)
    detect_src.add_argument("--input", type=Path, help="Offline pre-flight snapshot JSON")
    detect_src.add_argument("--etabs-pid", type=int, help="Running ETABS process ID (read-only)")
    audit_cmd = actions.add_parser(
        "audit-model",
        help="Run TBDY-2018 7-check Pre-Flight Model Audit Gate (offline JSON or live read-only ETABS)")
    audit_src = audit_cmd.add_mutually_exclusive_group(required=True)
    audit_src.add_argument("--input", type=Path, help="Offline pre-flight snapshot JSON")
    audit_src.add_argument("--etabs-pid", type=int, help="Running ETABS process ID (read-only)")
    audit_cmd.add_argument("--profile", default="YENI_TEMPLATE_V1", help="Model profile ID, 'auto', 'coefficient', or path to .json file")
    audit_cmd.add_argument("--mode", choices=("profile", "coefficient", "auto"), default="profile", help="Audit mode: named profile, model-independent coefficients, or auto fallback")
    audit_cmd.add_argument("--sds", type=float, default=None, help="Optional DD-2 SDS for spectrum/Ez coefficient checks")
    audit_cmd.add_argument("--sd1", type=float, default=None, help="Optional DD-2 SD1 for spectrum coefficient checks")
    audit_cmd.add_argument("--declared-d", type=float, default=None, help="Optional declared overstrength factor D for seismic combos")
    audit_cmd.add_argument("--occupancy-class", type=str, default=None, help="Optional TBDY Table 4.3 occupancy class (e.g. office, school, warehouse)")
    audit_cmd.add_argument("--coupling-beam-role", choices=("none", "present"), default=None, help="Declare coupled-wall coupling beams: none keeps wall-to-wall beams as ordinary 0.35 beams")
    audit_cmd.add_argument("--occupancy-min-n", type=float, default=None, help="Minimum live-load mass participation factor n (defaults via occupancy-class or 0.3)")
    audit_cmd.add_argument("--case", default=None, help="Optional modal load case name (auto-derived from spectrum ModalCase if omitted)")
    audit_cmd.add_argument("--scope", choices=("upper", "lower"), default="upper")
    audit_cmd.add_argument("--out", type=Path, required=True, help="JSON receipt output path")
    audit_cmd.add_argument("--html", type=Path, dest="html_path", help="Optional printable HTML output path")
    live_suite = actions.add_parser(
        "run-live-suite",
        help="Capture a running ETABS model (read-only), run the full suite pipeline, and render reports")
    live_suite.add_argument("--etabs-pid", type=int, required=True, help="Running ETABS process ID")
    live_suite.add_argument("--case", default=None, help="Exact modal load case name (auto-resolved from Response Spectrum -> ModalCase if omitted)")
    live_suite.add_argument("--profile", default="YENI_TEMPLATE_V1", help="Model profile ID, 'auto', or path to .json file")
    live_suite.add_argument("--out", type=Path, required=True, help="Receipt root directory")
    live_suite.add_argument("--r08-r", type=float, help="Optional override for R in R08 second-order precheck")
    live_suite.add_argument("--r08-d", type=float, help="Optional override for D in R08 second-order precheck")
    live_suite.add_argument("--r08-ch", type=float, help="Optional override for Ch in R08 second-order precheck")
    live_suite.add_argument("--project-parameters", type=Path, help="Optional JSON object of project seismic parameters (Rx, Ry, Dx, Dy, I, SDS, HN, SiteClass, ...)")
    live_suite.add_argument("--project-i", type=float, help="Optional building importance factor I (TBDY Table 3.1)")
    live_suite.add_argument("--project-hn", type=float, help="Optional building height HN in meters (TBDY §3.3.1)")
    live_suite.add_argument("--project-sds", type=float, help="Optional DD-2 short-period design spectral acceleration SDS")
    live_suite.add_argument("--project-site-class", type=str, help="Optional TBDY site class (ZA..ZF)")
    live_suite.add_argument("--html", type=Path, dest="html_path", help="Optional report.html output path")
    live_suite.add_argument("--summary-html", type=Path, help="Optional engineer_summary.html output path")
    live_suite.add_argument("--summary-json", type=Path, help="Optional engineer_summary.json output path")
    live_suite.add_argument("--docx-template", type=Path, help="Optional immutable S8 Word template path")
    live_suite.add_argument("--docx-out", type=Path, help="Optional output .docx projection path")
    proj_cmd = actions.add_parser(
        "run-project",
        help="Unified one-command workflow: detect profile -> audit -> capture/load -> pipeline -> HTML/JSON/DOCX")
    proj_src = proj_cmd.add_mutually_exclusive_group(required=True)
    proj_src.add_argument("--source", type=Path, help="Archived offline input.source file")
    proj_src.add_argument("--etabs-pid", type=int, help="Running ETABS process ID (read-only)")
    proj_cmd.add_argument("--out", type=Path, required=True, help="Receipt root directory")
    proj_cmd.add_argument("--case", default=None, help="Exact modal load case name (auto-resolved from Response Spectrum -> ModalCase if omitted)")
    proj_cmd.add_argument("--profile", default="auto", help="Model profile ID, 'auto', or path to .json file")
    proj_cmd.add_argument("--scope", choices=("upper", "lower", "all"), default="upper")
    proj_cmd.add_argument("--whole-building", action="store_true", help="Run full-building pipeline")
    proj_cmd.add_argument("--no-wall-modes", action="store_true", help="Disable wall modal capture on sloped/multi-story walls")
    proj_cmd.add_argument("--include-soil-gravity", action="store_true", help="Include soil gravity combos (e.g. DSG3/DSG4) in column gravity group")
    proj_cmd.add_argument("--with-supplemental", action="store_true", help="Capture Phase 2 supplemental beam SLS and shell/diaphragm tables in the same live ETABS session")
    proj_cmd.add_argument("--strict-preflight", dest="strict_preflight", action="store_true", default=True, help="Stop with exit 2/3 when pre-flight audit does not qualify (default)")
    proj_cmd.add_argument("--allow-unqualified-preflight", dest="strict_preflight", action="store_false", help="Explicitly bypass fail-closed pre-flight blocking for diagnostics only")
    proj_cmd.add_argument("--occupancy-class", type=str, default=None, help="Optional TBDY Table 4.3 occupancy class (e.g. office, school, warehouse)")
    proj_cmd.add_argument("--coupling-beam-role", choices=("none", "present"), default=None, help="Declare coupled-wall coupling beams: none keeps wall-to-wall beams as ordinary 0.35 beams")
    proj_cmd.add_argument("--occupancy-min-n", type=float, default=None, help="Minimum live-load mass participation factor n (defaults via occupancy-class or 0.3)")
    proj_cmd.add_argument("--pier-forces", type=Path, help="Optional pier_forces.json for offline whole-building replay")
    proj_cmd.add_argument("--analysis-archive", type=Path, help="Optional analysis_archive.json for offline whole-building replay")
    proj_cmd.add_argument("--sls-shell-source", type=Path, help="Optional sealed phase2_sls_shell_inputs.json for offline whole-building SLS/shell replay")
    proj_cmd.add_argument("--raft-shell-source", type=Path, help="Optional sealed phase2_shell_diaphragm_raft.json for offline mat contact and punching (V34-V36)")
    proj_cmd.add_argument("--equivalent-static-source", type=Path, help="Optional sealed equivalent_static_tables.json for offline V07/V08 binding")
    proj_cmd.add_argument("--column-selection", type=Path, help="Optional JSON column rebar selection policy")
    proj_cmd.add_argument("--beam-selection", type=Path, help="Optional JSON beam rebar selection policy")
    proj_cmd.add_argument("--slab-selection", type=Path, help="Optional JSON slab rebar selection policy (by_section / by_uid / default)")
    proj_cmd.add_argument("--r08-r", type=float)
    proj_cmd.add_argument("--r08-d", type=float)
    proj_cmd.add_argument("--r08-ch", type=float)
    proj_cmd.add_argument("--project-basis", type=Path, default=None, help="Optional SHA-256-sealed project_basis.verified.json from Engineer Desk")
    proj_cmd.add_argument("--project-parameters", type=Path, help="Optional JSON object of project seismic parameters")
    proj_cmd.add_argument("--project-i", type=float)
    proj_cmd.add_argument("--project-hn", type=float)
    proj_cmd.add_argument("--project-sds", type=float)
    proj_cmd.add_argument("--project-site-class", type=str)
    proj_cmd.add_argument("--report-metadata", type=Path, help="Optional JSON object of explicit Word report metadata")
    proj_cmd.add_argument("--lat", type=float)
    proj_cmd.add_argument("--lon", type=float)
    proj_cmd.add_argument("--soil-bearing", type=float, help="Explicit soil bearing capacity (t/m2) for Word projection")
    proj_cmd.add_argument("--subgrade-k", type=float, help="Explicit subgrade modulus (t/m3) for Word projection")
    proj_cmd.add_argument("--story-breakdown", type=str, help="Explicit 'B,N,C' story breakdown counts for Word projection")
    proj_cmd.add_argument("--html", type=Path, dest="html_path", help="Optional report.html output path")
    proj_cmd.add_argument("--summary-html", type=Path, help="Optional engineer_summary.html output path")
    proj_cmd.add_argument("--summary-json", type=Path, help="Optional engineer_summary.json output path")
    proj_cmd.add_argument("--docx-template", type=Path, help="Optional immutable S8 Word template path")
    proj_cmd.add_argument("--docx-out", type=Path, help="Optional output .docx projection path")
    proj_cmd.add_argument("--signoff", type=Path, help="Optional responsible-engineer sign-off JSON for release-gate evaluation")
    gate_cmd = actions.add_parser(
        "evaluate-release-gate",
        help="Evaluate fail-closed formal release gates from a sealed engineer_summary JSON or run ID")
    gate_src = gate_cmd.add_mutually_exclusive_group(required=True)
    gate_src.add_argument("--summary-json", type=Path, help="Sealed engineer_summary.json path")
    gate_src.add_argument("--run-id", help="Sealed RUN-* identifier (requires --out)")
    gate_cmd.add_argument("--out", type=Path, help="Receipt root directory when using --run-id")
    gate_cmd.add_argument("--signoff", type=Path, help="Optional hash-bound engineer sign-off JSON")
    gate_cmd.add_argument("--oracle-json", type=Path, help="Optional Stage-4 oracle reconciliation JSON")
    gate_cmd.add_argument("--secret-env", type=str, default=None, help="Environment variable holding detached HMAC signing secret")
    gate_cmd.add_argument("--secret-file", type=Path, default=None, help="Path to file holding detached HMAC signing secret")
    gate_cmd.add_argument("--json", type=Path, dest="json_path", help="Optional output path for release-gate JSON receipt")
    sign_sig_cmd = actions.add_parser(
        "sign-signoff",
        help="Attach a detached HMAC-SHA256 signature to a completed engineer sign-off JSON")
    sign_sig_cmd.add_argument("--signoff", type=Path, required=True, help="Completed engineer sign-off JSON path")
    sign_sig_cmd.add_argument("--out-signed", type=Path, help="Optional output path for signed JSON")
    sign_sig_cmd.add_argument("--key-id", default="engineer-key-1", help="Signing key identifier")
    sign_sig_cmd.add_argument("--secret-env", type=str, default=None, help="Environment variable holding HMAC secret (default: YENI_SIGNOFF_SECRET)")
    sign_sig_cmd.add_argument("--secret-file", type=Path, default=None, help="Path to file holding HMAC secret")
    init_sig_cmd = actions.add_parser(
        "init-signoff",
        help="Generate a fail-closed hash-bound engineer sign-off JSON draft from a sealed summary or run ID")
    init_sig_src = init_sig_cmd.add_mutually_exclusive_group(required=True)
    init_sig_src.add_argument("--summary-json", type=Path, help="Sealed engineer_summary.json path")
    init_sig_src.add_argument("--run-id", help="Sealed RUN-* identifier (requires --out)")
    init_sig_cmd.add_argument("--out", type=Path, help="Receipt root directory when using --run-id")
    init_sig_cmd.add_argument("--out-signoff", type=Path, help="Optional output path for the sign-off draft JSON")
    oracle_cmd = actions.add_parser(
        "reconcile-wall-oracle",
        help="Reconcile wall shear/axial results on an explicit same-basis oracle without equalizing steel or basis flags")
    oracle_src = oracle_cmd.add_mutually_exclusive_group(required=True)
    oracle_src.add_argument("--wall-sections-json", type=Path, help="JSON file containing wall_sections or full report payload")
    oracle_src.add_argument("--run-id", help="Sealed RUN-* identifier (requires --out)")
    oracle_cmd.add_argument("--out", type=Path, help="Receipt root directory when using --run-id")
    oracle_cmd.add_argument("--shear-xlsx", type=Path, help="External wall shear control .xlsx workbook")
    oracle_cmd.add_argument("--axial-xlsx", type=Path, help="External wall axial control .xlsx workbook")
    oracle_cmd.add_argument("--shear-json", type=Path, help="Optional pre-parsed wall shear oracle rows JSON list")
    oracle_cmd.add_argument("--axial-json", type=Path, help="Optional pre-parsed wall axial oracle rows JSON list")
    oracle_cmd.add_argument("--d-overstrength", type=float, default=None, help="Explicit overstrength factor D for 1.2D/1.4D cap check")
    oracle_wall_type = oracle_cmd.add_mutually_exclusive_group()
    oracle_wall_type.add_argument("--coupled", dest="coupled", action="store_true", default=None, help="Declare coupled wall system (1.4D cap basis)")
    oracle_wall_type.add_argument("--solid", dest="coupled", action="store_false", default=None, help="Declare solid wall system (1.2D cap basis)")
    oracle_cmd.add_argument("--rel-tol", type=float, default=0.05)
    oracle_cmd.add_argument("--steel-rel-tol", type=float, default=0.02)
    oracle_cmd.add_argument("--basis-rel-tol", type=float, default=0.02)
    oracle_cmd.add_argument("--out-json", type=Path, help="Optional output path for sealed oracle.json receipt")
    args = parser.parse_args(argv)
    if args.action == "reconcile-wall-oracle":
        from .canonical import digest as _digest
        from .engineering.wall_oracle_reconciliation import (
            parse_etex_wall_axial_xlsx,
            parse_etex_wall_shear_xlsx,
            reconcile_wall_same_basis_oracle,
        )
        from .reporting import ReportUnavailable, build_complete_report
        def _extract_run_binding(doc: dict[str, object], fallback_run_id: str | None = None) -> dict[str, str]:
            def _non_empty(value: object) -> str | None:
                if isinstance(value, str):
                    stripped = value.strip()
                    if stripped:
                        return stripped
                return None

            prov = doc.get("provenance") if isinstance(doc.get("provenance"), dict) else {}
            src_prov = doc.get("source_provenance") if isinstance(doc.get("source_provenance"), dict) else {}
            snapshot = doc.get("source_snapshot") if isinstance(doc.get("source_snapshot"), dict) else {}
            dsp = doc.get("design_stage_provenance") if isinstance(doc.get("design_stage_provenance"), dict) else {}
            run_id = _non_empty(doc.get("run_id")) or _non_empty(fallback_run_id)
            input_sha = (
                _non_empty(prov.get("input_sha256"))
                or _non_empty(src_prov.get("input_sha256"))
                or _non_empty(doc.get("input_sha256"))
                or _non_empty(doc.get("source_sha256"))
            )
            results_sha = (
                _non_empty(prov.get("results_sha256"))
                or _non_empty(snapshot.get("results_sha256"))
                or _non_empty(dsp.get("snapshot_results_sha256"))
                or _non_empty(doc.get("results_sha256"))
            )
            binding: dict[str, str] = {}
            if run_id:
                binding["run_id"] = run_id
            if input_sha:
                binding["input_sha256"] = input_sha
            if results_sha:
                binding["results_sha256"] = results_sha
            return binding

        try:
            if args.wall_sections_json is not None:
                raw_doc = read_json(args.wall_sections_json)
                if not isinstance(raw_doc, dict):
                    raise ValueError("WALL_SECTIONS_JSON_MUST_BE_OBJECT")
                run_binding = _extract_run_binding(raw_doc)
                if "piers" in raw_doc:
                    ws_doc = raw_doc
                elif isinstance(raw_doc.get("wall_sections"), dict):
                    ws_doc = raw_doc["wall_sections"]
                elif isinstance(raw_doc.get("building_design"), dict) and isinstance(raw_doc["building_design"].get("wall_sections"), dict):
                    ws_doc = raw_doc["building_design"]["wall_sections"]
                elif isinstance(raw_doc.get("engine_results"), dict) and isinstance(raw_doc["engine_results"].get("wall_sections"), dict):
                    ws_doc = raw_doc["engine_results"]["wall_sections"]
                else:
                    raise ValueError("WALL_SECTIONS_PAYLOAD_NOT_FOUND")
            else:
                if args.out is None:
                    raise ValueError("OUT_REQUIRED_WITH_RUN_ID")
                rep = build_complete_report(args.out, args.run_id)
                run_binding = _extract_run_binding(rep, fallback_run_id=args.run_id)
                ws_doc = (
                    ((rep.get("building_design") or {}).get("wall_sections"))
                    or ((rep.get("engine_results") or {}).get("wall_sections"))
                )
                if not isinstance(ws_doc, dict):
                    raise ValueError("WALL_SECTIONS_NOT_PRESENT_IN_RUN")
            def _read_oracle_rows_json(path: Path, error_code: str) -> list[dict[str, object]]:
                try:
                    raw = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, UnicodeError, json.JSONDecodeError) as exc:
                    raise SourceError(f"Could not read oracle JSON: {exc}") from exc
                if isinstance(raw, list):
                    rows = raw
                elif isinstance(raw, dict) and isinstance(raw.get("rows"), list):
                    rows = raw["rows"]
                else:
                    raise ValueError(error_code)
                if not all(isinstance(row, dict) for row in rows):
                    raise ValueError(error_code)
                return rows

            shear_rows: list[dict[str, object]] = []
            axial_rows: list[dict[str, object]] = []
            if args.shear_xlsx is not None:
                shear_rows.extend(parse_etex_wall_shear_xlsx(args.shear_xlsx))
            if args.shear_json is not None:
                shear_rows.extend(_read_oracle_rows_json(args.shear_json, "SHEAR_JSON_MUST_BE_LIST"))
            if args.axial_xlsx is not None:
                axial_rows.extend(parse_etex_wall_axial_xlsx(args.axial_xlsx))
            if args.axial_json is not None:
                axial_rows.extend(_read_oracle_rows_json(args.axial_json, "AXIAL_JSON_MUST_BE_LIST"))
            result = reconcile_wall_same_basis_oracle(
                ws_doc,
                shear_oracle_rows=shear_rows,
                axial_oracle_rows=axial_rows,
                d_overstrength=args.d_overstrength,
                coupled=args.coupled,
                rel_tol=args.rel_tol,
                steel_rel_tol=args.steel_rel_tol,
                basis_rel_tol=args.basis_rel_tol,
            )
            if run_binding:
                unsigned = {k: v for k, v in result.items() if k != "result_sha256"}
                unsigned.update(run_binding)
                result = {**unsigned, "result_sha256": _digest(unsigned)}
        except (SourceError, ReportUnavailable, OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
            print(json.dumps({"status": "REJECTED", "reason": str(exc),
                              "formal_compliance": "NOT_PROVEN",
                              "engineering_release": "NOT_READY"}, ensure_ascii=False))
            return 2
        if args.out_json is not None:
            args.out_json.parent.mkdir(parents=True, exist_ok=True)
            args.out_json.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if result["status"] == "ORACLE_VERIFIED":
            return 0
        if result["status"] in ("ORACLE_INPUT_MISMATCH", "ORACLE_STEEL_MISMATCH", "ORACLE_DISCREPANCY_DOCUMENTED"):
            return 3
        return 2
    if args.action == "init-signoff":
        from .engineer_summary_report import build_engineer_summary
        from .engineering.release_gate import build_engineer_signoff_draft
        from .reporting import ReportUnavailable, build_complete_report
        try:
            if args.summary_json is not None:
                summary_doc = read_json(args.summary_json)
            else:
                if args.out is None:
                    raise ValueError("OUT_REQUIRED_WITH_RUN_ID")
                summary_doc = build_engineer_summary(build_complete_report(args.out, args.run_id))
            if not isinstance(summary_doc, dict):
                raise ValueError("SUMMARY_JSON_MUST_BE_OBJECT")
            draft = build_engineer_signoff_draft(summary_doc)
        except (SourceError, ReportUnavailable, OSError, ValueError, KeyError, RuntimeError) as exc:
            print(json.dumps({"status": "REJECTED", "reason": str(exc),
                              "engineering_release": "NOT_READY"}, ensure_ascii=False))
            return 2
        if args.out_signoff is not None:
            args.out_signoff.parent.mkdir(parents=True, exist_ok=True)
            args.out_signoff.write_text(json.dumps(draft, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print(json.dumps(draft, ensure_ascii=False, indent=2))
        return 0
    def _load_signing_secret(secret_env: str | None, secret_file: Path | None, *, default_env: str | None = None) -> str | None:
        if secret_env is not None and secret_file is not None:
            raise ValueError("SPECIFY_AT_MOST_ONE_OF_SECRET_ENV_OR_FILE")
        if secret_file is not None:
            if secret_file.is_symlink() or not secret_file.is_file():
                raise ValueError("SIGNING_SECRET_FILE_MISSING_OR_UNSAFE")
            text = secret_file.read_text(encoding="utf-8").strip()
            if not text:
                raise ValueError("SIGNING_SECRET_FILE_EMPTY")
            return text
        env_name = secret_env if secret_env is not None else default_env
        if env_name is not None:
            text = os.environ.get(env_name, "").strip()
            if not text:
                raise ValueError(f"SIGNING_SECRET_ENV_MISSING:{env_name}")
            return text
        return None

    if args.action == "sign-signoff":
        from .engineering.release_gate import sign_engineer_signoff
        try:
            doc = read_json(args.signoff)
            if not isinstance(doc, dict):
                raise ValueError("SIGNOFF_JSON_MUST_BE_OBJECT")
            req_str_fields = ("engineer_name", "license_id", "signed_at_utc", "run_id", "input_sha256", "results_sha256")
            missing_fields = [k for k in req_str_fields if not (isinstance(doc.get(k), str) and doc.get(k).strip())]
            if missing_fields:
                raise ValueError("SIGNOFF_FIELDS_INCOMPLETE:" + ",".join(missing_fields))
            if doc.get("approved_model_profile") is not True or doc.get("load_case_roles_approved") is not True:
                raise ValueError("SIGNOFF_APPROVAL_FLAGS_REQUIRED")
            secret = _load_signing_secret(args.secret_env, args.secret_file, default_env="YENI_SIGNOFF_SECRET")
            assert secret is not None
            signed_doc = sign_engineer_signoff(doc, secret, key_id=args.key_id)
        except (SourceError, OSError, ValueError, KeyError, RuntimeError) as exc:
            print(json.dumps({"status": "REJECTED", "reason": str(exc),
                              "engineering_release": "NOT_READY"}, ensure_ascii=False))
            return 2
        if args.out_signed is not None:
            args.out_signed.parent.mkdir(parents=True, exist_ok=True)
            args.out_signed.write_text(json.dumps(signed_doc, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print(json.dumps(signed_doc, ensure_ascii=False, indent=2))
        return 0
    if args.action == "evaluate-release-gate":
        from .engineer_summary_report import build_engineer_summary
        from .engineering.release_gate import (
            DECISION_READY_FOR_SIGNOFF,
            DECISION_SIGNED_CANDIDATE,
            STAGE4_SIGNED_CANDIDATE,
            evaluate_release_gate,
            evaluate_stage4_signoff_readiness,
        )
        from .reporting import ReportUnavailable, build_complete_report
        try:
            if args.summary_json is not None:
                summary_doc = read_json(args.summary_json)
            else:
                if args.out is None:
                    raise ValueError("OUT_REQUIRED_WITH_RUN_ID")
                summary_doc = build_engineer_summary(build_complete_report(args.out, args.run_id))
            if not isinstance(summary_doc, dict):
                raise ValueError("SUMMARY_JSON_MUST_BE_OBJECT")
            signoff_doc = read_json(args.signoff) if args.signoff is not None else None
            secret = _load_signing_secret(args.secret_env, args.secret_file)
            if args.oracle_json is not None:
                oracle_doc = read_json(args.oracle_json)
                result = evaluate_stage4_signoff_readiness(
                    summary_doc,
                    oracle_reconciliation=oracle_doc,
                    signoff=signoff_doc,
                    signing_secret=secret,
                    require_detached_signature=(secret is not None),
                )
            else:
                result = evaluate_release_gate(summary_doc, signoff=signoff_doc, signing_secret=secret)
        except (SourceError, ReportUnavailable, OSError, ValueError, KeyError, RuntimeError) as exc:
            print(json.dumps({"status": "REJECTED", "reason": str(exc),
                              "engineering_release": "NOT_READY"}, ensure_ascii=False))
            return 2
        if args.json_path is not None:
            args.json_path.parent.mkdir(parents=True, exist_ok=True)
            args.json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if args.oracle_json is not None:
            return 0 if result["stage4_status"] == STAGE4_SIGNED_CANDIDATE else 3
        if result["decision"] == DECISION_SIGNED_CANDIDATE:
            return 0
        if result["decision"] == DECISION_READY_FOR_SIGNOFF:
            return 2
        return 3
    if args.action == "run-project":
        from .engineering.design_assignments import ComboBookProfileError
        from .etabs_modal import ModalCaptureError
        from .model_profile import ModelProfileError
        from .project_runner import merge_project_parameters, merge_report_metadata, run_project
        from .reporting import ReportUnavailable
        try:
            proj_params, r08_params, basis_overrides = merge_project_parameters(
                project_basis_path=args.project_basis,
                project_parameters_path=args.project_parameters,
                project_i=args.project_i,
                project_hn=args.project_hn,
                project_sds=args.project_sds,
                project_site_class=args.project_site_class,
                r08_r=args.r08_r,
                r08_d=args.r08_d,
                r08_ch=args.r08_ch,
            )
            rep_meta = merge_report_metadata(
                report_metadata_path=args.report_metadata,
                lat=args.lat,
                lon=args.lon,
                soil_bearing=args.soil_bearing,
                subgrade_k=args.subgrade_k,
                story_breakdown=args.story_breakdown,
            )
            if basis_overrides:
                rep_meta["project_basis_overrides"] = basis_overrides
            code, summary = run_project(
                out_dir=args.out,
                source_path=args.source,
                etabs_pid=args.etabs_pid,
                case=args.case,
                profile=args.profile,
                scope=args.scope,
                whole_building=args.whole_building,
                wall_modes=not args.no_wall_modes,
                include_soil_gravity=args.include_soil_gravity,
                with_supplemental=args.with_supplemental,
                strict_preflight=args.strict_preflight,
                occupancy_class=args.occupancy_class,
                occupancy_min_n=args.occupancy_min_n,
                coupling_beam_role=args.coupling_beam_role,
                pier_forces_path=args.pier_forces,
                analysis_archive_path=args.analysis_archive,
                sls_shell_source_path=args.sls_shell_source,
                raft_shell_source_path=args.raft_shell_source,
                equivalent_static_source_path=args.equivalent_static_source,
                column_selection_path=args.column_selection,
                beam_selection_path=args.beam_selection,
                slab_selection_path=args.slab_selection,
                project_basis_path=args.project_basis,
                project_parameters=proj_params or None,
                report_metadata=rep_meta or None,
                docx_template=args.docx_template,
                docx_out=args.docx_out,
                html_path=args.html_path,
                summary_html_path=args.summary_html,
                summary_json_path=args.summary_json,
                r08_parameters=r08_params,
                signoff_path=args.signoff,
            )
        except (ModalCaptureError, SourceError, ModelProfileError, ComboBookProfileError,
                ReportUnavailable, OSError, ValueError, KeyError, RuntimeError) as exc:
            print(json.dumps({"status": "REJECTED", "reason": str(exc),
                              "engineering_release": "NOT_READY"}, ensure_ascii=False))
            return 2
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return code
    if args.action == "detect-profile":
        from .model_profile import ModelProfileError, detect_model_profile
        from .engineering.design_assignments import ComboBookProfileError
        try:
            if args.etabs_pid is not None:
                from .preflight_capture import detect_live_model_profile_by_pid
                det = detect_live_model_profile_by_pid(args.etabs_pid)
            else:
                snapshot = read_json(args.input)
                setup = snapshot.get("analysis_setup") or {}
                pre = snapshot.get("preflight_inputs") or {}
                spec_defs = pre.get("spectrum_definitions") or {}
                det = detect_model_profile(
                    defined_combination_names=setup.get("defined_combination_names") or (),
                    spectrum_case_names=list(spec_defs.keys()) if isinstance(spec_defs, dict) else (),
                    load_patterns=pre.get("defined_load_patterns") or setup.get("defined_load_patterns") or (),
                )
        except (SourceError, ModelProfileError, ComboBookProfileError, OSError, ValueError, RuntimeError) as exc:
            print(json.dumps({"status": "REJECTED", "reason": str(exc), "engineering_release": "NOT_READY"}, ensure_ascii=False))
            return 2
        det_out = {**det, "engineering_release": "NOT_READY"}
        print(json.dumps(det_out, ensure_ascii=False, indent=2))
        return 0 if det.get("status") == "MATCHED" else 2
    if args.action == "run-live-suite":
        from hashlib import sha256
        from .engineer_summary_report import build_engineer_summary, render_engineer_summary_html
        from .engineering.design_assignments import ComboBookProfileError
        from .engineering.design_scenario import prepare_pipeline_source
        from .engineering.pipeline import EnginePipelineRunner
        from .etabs_modal import ModalCaptureError
        from .basis_probe import capture_basis_probe
        from .live_etabs import _with_etabs, read_quick_suite_from_running_etabs
        from .model_profile import ModelProfileError, resolve_model_profile
        from .phase2_capture import _resolve_live_modal_case_from_probe
        from .reporting import ReportUnavailable, build_complete_report, build_printable_html
        try:
            merged_proj_params: dict = {}
            if args.project_parameters is not None:
                loaded_pp = read_json(args.project_parameters)
                if not isinstance(loaded_pp, dict):
                    raise ValueError("PROJECT_PARAMETERS_JSON_MUST_BE_OBJECT")
                merged_proj_params.update(loaded_pp)
            if args.project_i is not None:
                merged_proj_params["I"] = args.project_i
            if args.project_hn is not None:
                merged_proj_params["HN"] = args.project_hn
            if args.project_sds is not None:
                merged_proj_params["SDS"] = args.project_sds
            if args.project_site_class is not None:
                merged_proj_params["SiteClass"] = args.project_site_class
            if args.r08_r is not None:
                merged_proj_params.setdefault("Rx", args.r08_r)
                merged_proj_params.setdefault("Ry", args.r08_r)
            if args.r08_d is not None:
                merged_proj_params.setdefault("Dx", args.r08_d)
                merged_proj_params.setdefault("Dy", args.r08_d)
            eff_r = args.r08_r if args.r08_r is not None else merged_proj_params.get("Rx")
            eff_d = args.r08_d if args.r08_d is not None else merged_proj_params.get("Dx")
            r08_params = {
                k: v for k, v in (("R", eff_r), ("D", eff_d), ("Ch", args.r08_ch))
                if v is not None
            } or None
            effective_suite_case = args.case
            if not effective_suite_case:
                def _resolve_suite_case(sap):
                    bp = capture_basis_probe(sap)
                    prof_obj = (
                        None
                        if str(args.profile).strip().casefold() in ("auto", "coefficient", "generic_tbdy2018_coefficient_v1")
                        else resolve_model_profile(args.profile)
                    )
                    return _resolve_live_modal_case_from_probe(bp, prof=prof_obj, scope="upper")
                effective_suite_case = _with_etabs(args.etabs_pid, _resolve_suite_case)
            payload = read_quick_suite_from_running_etabs(
                effective_suite_case,
                with_vs04=True,
                process_id=args.etabs_pid,
                r08_parameters=r08_params,
                model_profile=args.profile,
                include_preflight=True,
            )
            raw = (json.dumps(payload, ensure_ascii=False, sort_keys=True,
                              separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")
            prepared = None
            if merged_proj_params:
                prepared = prepare_pipeline_source(raw, project_parameters=merged_proj_params)
                raw, payload = prepared.raw, prepared.payload
            input_sha = sha256(raw).hexdigest()
            run = ReceiptRun(args.out)
            run.archive_input(raw, expected_sha256=input_sha)
            if prepared is not None:
                prepared.archive_parent(run.root)
            stages = EnginePipelineRunner().run(
                payload, case=effective_suite_case, run=run, input_sha=input_sha, suite=True
            )
            report = build_complete_report(args.out, run.run_id)
            report_html = build_printable_html(report)
            default_html = run.root / "report.html"
            html_targets = [default_html]
            if args.html_path is not None and args.html_path != default_html:
                html_targets.append(args.html_path)
            for target in html_targets:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(report_html, encoding="utf-8")
            summary = build_engineer_summary(report)
            if args.summary_json is not None:
                args.summary_json.parent.mkdir(parents=True, exist_ok=True)
                args.summary_json.write_text(
                    json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                    encoding="utf-8",
                )
            if args.summary_html is not None:
                args.summary_html.parent.mkdir(parents=True, exist_ok=True)
                args.summary_html.write_text(render_engineer_summary_html(summary), encoding="utf-8")
            docx_report = None
            if args.docx_template is not None or args.docx_out is not None:
                if args.docx_template is None or args.docx_out is None:
                    raise ValueError("DOCX_TEMPLATE_AND_OUT_BOTH_REQUIRED")
                from .reporting_docx import render_docx_projection
                args.docx_out.parent.mkdir(parents=True, exist_ok=True)
                docx_report = render_docx_projection(summary, args.docx_template, args.docx_out)
            recon = stages.get("analysis_setup_reconciliation") or {}
            preflight = recon.get("preflight_model_audit") or {}
            r08 = stages.get("r08_second_order") or {}
            drift = stages.get("story_drift") or {}
            out_summary = {
                "run_id": run.run_id,
                "run_dir": str(run.root),
                "profile_id": payload.get("model_profile") or args.profile,
                "input_sha256": input_sha,
                "preflight_gate_decision": preflight.get("gate_decision"),
                "preflight_status_counts": preflight.get("status_counts"),
                "modal_status": (stages.get("result") or {}).get("status"),
                "story_drift_status": drift.get("status"),
                "story_drift_evaluated": drift.get("evaluated_story_case_direction_count"),
                "r08_status": r08.get("status"),
                "r08_evaluated": r08.get("evaluated_story_direction_count"),
                "r08_expected": r08.get("expected_story_direction_count"),
                "r08_weight_balance_mode": r08.get("weight_balance_mode"),
                "r08_directions": r08.get("direction_results"),
                "report_html": str(args.html_path or default_html),
                "summary_html": str(args.summary_html) if args.summary_html else None,
                "summary_json": str(args.summary_json) if args.summary_json else None,
                "docx_out": str(args.docx_out) if args.docx_out else None,
                "docx_filled_count": len(docx_report["filled"]) if docx_report else None,
                "docx_unfilled_count": sum(docx_report["unfilled"].values()) if docx_report else None,
                "docx_table_cells_filled": docx_report["table_cells_filled"] if docx_report else None,
                "docx_tables_populated": docx_report["tables_populated"] if docx_report else None,
                "engineering_release": "NOT_READY",
            }
            print(json.dumps(out_summary, ensure_ascii=False, indent=2))
            return 0
        except (ModalCaptureError, SourceError, ModelProfileError, ComboBookProfileError,
                ReportUnavailable, OSError, ValueError, KeyError, RuntimeError) as exc:
            print(json.dumps({"status": "REJECTED", "reason": str(exc),
                              "engineering_release": "NOT_READY"}, ensure_ascii=False))
            return 2
    if args.action == "audit-model":
        from .engineering.model_audit_gate import (
            GENERIC_PROFILE_ID,
            audit_tbdy_model_by_coefficients,
            audit_tbdy_model_preflight,
        )
        from .model_profile import ModelProfileError
        from .engineering.design_assignments import ComboBookProfileError
        from .reporting import render_preflight_audit_html
        try:
            if args.etabs_pid is not None:
                from .preflight_capture import capture_live_preflight_snapshot
                record = capture_live_preflight_snapshot(
                    args.etabs_pid,
                    profile=args.profile,
                    mode=args.mode,
                    scope=args.scope,
                    include_response_tables=False,
                    modal_case=args.case,
                    sds=args.sds,
                    sd1=args.sd1,
                    declared_d=args.declared_d,
                    occupancy_min_n=args.occupancy_min_n,
                    occupancy_class=args.occupancy_class,
                    coupling_beam_role=args.coupling_beam_role,
                )
                audit = record["preflight_audit"]
                model_name = record.get("model_filename")
            else:
                snapshot = read_json(args.input)
                if args.coupling_beam_role:
                    pre = dict(snapshot.get("preflight_inputs") or {})
                    pre["coupling_beam_role"] = args.coupling_beam_role
                    snapshot = dict(snapshot)
                    snapshot["preflight_inputs"] = pre
                offline_profile = args.profile
                is_coeff = args.mode == "coefficient" or (
                    isinstance(offline_profile, str)
                    and offline_profile.strip().casefold() in ("coefficient", GENERIC_PROFILE_ID.casefold())
                )
                if is_coeff:
                    audit = audit_tbdy_model_by_coefficients(
                        snapshot,
                        sds=args.sds,
                        sd1=args.sd1,
                        declared_d=args.declared_d,
                        occupancy_min_n=args.occupancy_min_n,
                        occupancy_class=args.occupancy_class,
                        scope=args.scope,
                    )
                elif args.mode == "auto" or (isinstance(offline_profile, str) and offline_profile.strip().casefold() == "auto"):
                    from .model_profile import detect_model_profile
                    setup = snapshot.get("analysis_setup") or {}
                    pre = snapshot.get("preflight_inputs") or {}
                    spec_defs = pre.get("spectrum_definitions") or {}
                    det = detect_model_profile(
                        defined_combination_names=setup.get("defined_combination_names") or (),
                        spectrum_case_names=list(spec_defs.keys()) if isinstance(spec_defs, dict) else (),
                        load_patterns=pre.get("defined_load_patterns") or setup.get("defined_load_patterns") or (),
                    )
                    if det["status"] == "MATCHED" and det.get("profile_id"):
                        audit = audit_tbdy_model_preflight(snapshot, profile=det["profile_id"], scope=args.scope)
                    elif det["status"] == "UNMATCHED" and args.mode == "auto":
                        audit = audit_tbdy_model_by_coefficients(
                            snapshot,
                            sds=args.sds,
                            sd1=args.sd1,
                            declared_d=args.declared_d,
                            occupancy_min_n=args.occupancy_min_n,
                            occupancy_class=args.occupancy_class,
                            scope=args.scope,
                        )
                    else:
                        raise ModelProfileError(f"MODEL_PROFILE_AUTO_DETECT_{det['status']}")
                else:
                    audit = audit_tbdy_model_preflight(snapshot, profile=offline_profile, scope=args.scope)
                record = {
                    "snapshot_input": str(args.input),
                    "preflight_audit": audit,
                    "formal_compliance": "NOT_PROVEN",
                    "engineering_release": "NOT_READY",
                }
                model_name = (snapshot.get("capture_metadata") or {}).get("model_filename") or args.input.name
        except (SourceError, ModelProfileError, ComboBookProfileError, OSError, ValueError, RuntimeError) as exc:
            print(json.dumps({"status": "REJECTED", "reason": str(exc), "engineering_release": "NOT_READY"}, ensure_ascii=False))
            return 2
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(record, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        html_out = None
        if args.html_path is not None:
            args.html_path.parent.mkdir(parents=True, exist_ok=True)
            args.html_path.write_text(render_preflight_audit_html(audit, model_name=model_name), encoding="utf-8")
            html_out = str(args.html_path)
        summary = {
            "profile_id": audit["profile_id"],
            "mode": audit["mode"],
            "gate_decision": audit["gate_decision"],
            "status_counts": audit["status_counts"],
            "eligible_for_calculation": audit["eligible_for_calculation"],
            "diagnostic_panel": audit.get("diagnostic_panel", []),
            "out": str(args.out),
            "html": html_out,
            "result_sha256": audit["result_sha256"],
            "engineering_release": "NOT_READY",
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        decision = audit["gate_decision"]
        return 0 if decision == "QUALIFIED_FOR_CALCULATION" else (2 if decision == "HOLD_MISSING_INPUT" else 3)
    if args.action == "fix-preflight-copy":
        from .engineering.design_assignments import ComboBookProfileError
        from .etabs_model_actions import remediate_preflight_on_copy_by_pid
        from .model_profile import ModelProfileError
        try:
            result = remediate_preflight_on_copy_by_pid(
                args.etabs_pid,
                save_as=args.save_as,
                profile=args.profile,
                scope=args.scope,
                modal_case=args.case,
                run_analysis=not args.no_run_analysis,
            )
        except (SourceError, ModelProfileError, ComboBookProfileError, OSError, ValueError, RuntimeError) as exc:
            print(json.dumps({"status": "REJECTED", "reason": str(exc),
                              "engineering_release": "NOT_READY"}, ensure_ascii=False))
            return 2
        payload_text = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        if args.out is not None:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(payload_text, encoding="utf-8")
        print(payload_text, end="")
        return 0 if (args.no_run_analysis or result.get("status") == "REMEDIATION_VERIFIED_QUALIFIED") else 3
    if args.action == "remediation-plan":
        from .engineer_summary_report import build_engineer_summary
        from .engineering.project_basis import verify_project_basis_record
        from .remediation_planner import build_remediation_plan
        from .reporting import ReportUnavailable, build_complete_report
        try:
            report = build_complete_report(args.out, args.run_id)
            summary = build_engineer_summary(report)
            basis_doc = None
            if args.project_basis is not None:
                basis_doc = verify_project_basis_record(json.loads(args.project_basis.read_text(encoding="utf-8")))
            else:
                vb_path = args.out / args.run_id / "project_basis.verified.json"
                if vb_path.is_file() and not vb_path.is_symlink():
                    basis_doc = verify_project_basis_record(json.loads(vb_path.read_text(encoding="utf-8")))
            plan = build_remediation_plan(
                report,
                project_basis=basis_doc,
                summary=summary,
                model_name=report.get("model_name") or report.get("model"),
                run_id=args.run_id,
            )
        except (ReportUnavailable, OSError, ValueError, TypeError, KeyError) as exc:
            print(json.dumps({"status": "REJECTED", "reason": str(exc), "engineering_release": "NOT_READY"}, ensure_ascii=False))
            return 2
        payload_text = json.dumps(plan, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        if args.json_out is not None:
            args.json_out.parent.mkdir(parents=True, exist_ok=True)
            args.json_out.write_text(payload_text, encoding="utf-8")
        print(payload_text, end="")
        return 0
    if args.action == "apply-remediation-copy":
        from .etabs_model_actions import (
            execute_mvp_remediation_on_copy_by_pid,
            execute_phase2_remediation_on_copy_by_pid,
        )
        try:
            action_ids = [a.strip() for a in str(args.actions).split(",") if a.strip()]
            cfg_obj = json.loads(args.config_json.read_text(encoding="utf-8"))
            if not isinstance(cfg_obj, dict):
                raise ValueError("CONFIG_JSON_MUST_BE_OBJECT")
            if args.phase == "mvp":
                result = execute_mvp_remediation_on_copy_by_pid(
                    args.etabs_pid,
                    save_as=args.save_as,
                    selected_actions=action_ids,
                    action_targets=cfg_obj,
                    run_analysis=not args.no_run_analysis,
                    restore_original_open=True,
                )
            else:
                if args.project_basis is None:
                    raise ValueError("PHASE2_PROJECT_BASIS_JSON_REQUIRED")
                basis_obj = json.loads(args.project_basis.read_text(encoding="utf-8"))
                result = execute_phase2_remediation_on_copy_by_pid(
                    args.etabs_pid,
                    save_as=args.save_as,
                    selected_actions=action_ids,
                    project_basis=basis_obj,
                    action_configs=cfg_obj,
                    run_analysis=not args.no_run_analysis,
                    restore_original_open=True,
                )
        except (SourceError, OSError, ValueError, TypeError, RuntimeError) as exc:
            print(json.dumps({"status": "REJECTED", "reason": str(exc),
                              "formal_compliance": "NOT_PROVEN", "engineering_release": "NOT_READY"}, ensure_ascii=False))
            return 2
        payload_text = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        if args.out is not None:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(payload_text, encoding="utf-8")
        print(payload_text, end="")
        return 0
    if args.action == "remediation-diff":
        from .engineer_summary_report import build_engineer_summary
        from .remediation_planner import build_remediation_before_after_diff
        from .reporting import ReportUnavailable, build_complete_report
        try:
            after_root = args.after_out if args.after_out is not None else args.out
            b_sum = build_engineer_summary(build_complete_report(args.out, args.before_run_id))
            a_sum = build_engineer_summary(build_complete_report(after_root, args.after_run_id))
            diff_doc = build_remediation_before_after_diff(b_sum, a_sum)
        except (ReportUnavailable, OSError, ValueError, TypeError, KeyError) as exc:
            print(json.dumps({"status": "REJECTED", "reason": str(exc), "engineering_release": "NOT_READY"}, ensure_ascii=False))
            return 2
        payload_text = json.dumps(diff_doc, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        if args.json_out is not None:
            args.json_out.parent.mkdir(parents=True, exist_ok=True)
            args.json_out.write_text(payload_text, encoding="utf-8")
        print(payload_text, end="")
        return 0
    if args.action == "apply-remediation-copy":
        from .etabs_model_actions import (
            execute_mvp_remediation_on_copy_by_pid,
            execute_phase2_remediation_on_copy_by_pid,
        )
        try:
            action_ids = [a.strip() for a in str(args.actions).split(",") if a.strip()]
            cfg_obj = json.loads(args.config_json.read_text(encoding="utf-8"))
            if not isinstance(cfg_obj, dict):
                raise ValueError("CONFIG_JSON_MUST_BE_OBJECT")
            if args.phase == "mvp":
                result = execute_mvp_remediation_on_copy_by_pid(
                    args.etabs_pid,
                    save_as=args.save_as,
                    selected_actions=action_ids,
                    action_targets=cfg_obj,
                    run_analysis=not args.no_run_analysis,
                    restore_original_open=True,
                )
            else:
                if args.project_basis is None:
                    raise ValueError("PHASE2_PROJECT_BASIS_JSON_REQUIRED")
                basis_obj = json.loads(args.project_basis.read_text(encoding="utf-8"))
                result = execute_phase2_remediation_on_copy_by_pid(
                    args.etabs_pid,
                    save_as=args.save_as,
                    selected_actions=action_ids,
                    project_basis=basis_obj,
                    action_configs=cfg_obj,
                    run_analysis=not args.no_run_analysis,
                    restore_original_open=True,
                )
        except (SourceError, OSError, ValueError, TypeError, RuntimeError) as exc:
            print(json.dumps({"status": "REJECTED", "reason": str(exc),
                              "formal_compliance": "NOT_PROVEN", "engineering_release": "NOT_READY"}, ensure_ascii=False))
            return 2
        payload_text = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        if args.out is not None:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(payload_text, encoding="utf-8")
        print(payload_text, end="")
        return 0
    if args.action in ("apply-beta-scale", "define-section-cuts"):
        from .etabs_model_actions import apply_beta_scaling, define_standard_section_cuts
        from .live_etabs import _with_etabs
        try:
            if args.action == "apply-beta-scale":
                result = _with_etabs(
                    args.etabs_pid,
                    lambda sap: apply_beta_scaling(
                        sap,
                        save_as=args.save_as,
                        case_x=args.case_x,
                        case_y=args.case_y,
                        static_x=args.static_x,
                        static_y=args.static_y,
                        beta_x=args.beta_x,
                        beta_y=args.beta_y,
                        gamma_e_irregular=not args.gamma_e_regular,
                        run_analysis=not args.no_run_analysis,
                        allow_in_place=args.allow_in_place,
                    ),
                )
            else:
                result = _with_etabs(
                    args.etabs_pid,
                    lambda sap: define_standard_section_cuts(
                        sap,
                        save_as=args.save_as,
                        base_story=args.base_story,
                        wall_cut_name=args.wall_cut_name,
                        case_x=args.case_x,
                        case_y=args.case_y,
                        static_x=args.static_x,
                        static_y=args.static_y,
                        include_story_cuts=not args.no_story_cuts,
                        include_diaphragm_cuts=args.include_diaphragm_cuts,
                        run_analysis=not args.no_run_analysis,
                        allow_in_place=args.allow_in_place,
                    ),
                )
        except (SourceError, OSError, ValueError, RuntimeError) as exc:
            print(json.dumps({"status": "REJECTED", "reason": str(exc)}, ensure_ascii=False))
            return 2
        payload_text = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        if args.out is not None:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(payload_text, encoding="utf-8")
        print(payload_text, end="")
        return 0
    if args.action == "engineer-summary":
        from .engineer_summary_report import build_engineer_summary, render_engineer_summary_html
        from .reporting import ReportUnavailable, build_complete_report
        try:
            report = build_complete_report(args.out, args.run_id)
            summary = build_engineer_summary(report)
        except (ReportUnavailable, OSError, ValueError, KeyError) as exc:
            print(json.dumps({"status": "REJECTED", "reason": str(exc), "engineering_release": "NOT_READY"}, ensure_ascii=False))
            return 2
        written: dict[str, str] = {}
        if args.json_path is not None:
            args.json_path.parent.mkdir(parents=True, exist_ok=True)
            args.json_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
            written["json"] = str(args.json_path)
        if args.html_path is not None:
            args.html_path.parent.mkdir(parents=True, exist_ok=True)
            args.html_path.write_text(render_engineer_summary_html(summary, lang=args.lang), encoding="utf-8")
            written["html"] = str(args.html_path)
            written["lang"] = args.lang
        if written:
            print(json.dumps({"run_id": args.run_id, "schema": summary["schema"], "written": written, "engineering_release": summary["engineering_release"]}, ensure_ascii=False))
        else:
            print(json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False))
        return 0
    if args.action == "export-archive":
        from tempfile import TemporaryFile
        from shutil import copyfileobj
        from .archive_blobs import copy_archive
        with TemporaryFile() as verified:
            digest = copy_archive(args.source, verified)
            verified.seek(0)
            with args.out.open("xb") as output:
                copyfileobj(verified, output)
        print(json.dumps({"file": str(args.out), "sha256": digest}))
        return 0
    if args.action in ("reconcile-live-column", "precheck-story-pdelta", "pipeline-plan", "run-pipeline", "reopen-pipeline"):
        from .engineering.cli_adapter import run_cli
        return run_cli(args)
    if args.action == "serve":
        from .web import serve
        if args.etabs_pid is not None and not 1 <= args.etabs_pid <= 2_147_483_647:
            service.error("--etabs-pid requires a positive Windows process ID.")
        import errno
        try:
            serve(host=args.host, port=args.port, output_root=args.out, etabs_pid=args.etabs_pid,
                  allow_private_wall_analysis=args.allow_private_wall_analysis)
        except KeyboardInterrupt:
            return 0
        except OSError as exc:
            if exc.errno != errno.EADDRINUSE and getattr(exc,"winerror",None) != 10048:
                raise
            print(f"Port {args.port} already has a listener. Check http://{args.host}:{args.port}/api/health "
                  "for its process and version.", file=sys.stderr)
            return 2
        return 0
    if args.action == "etabs-units":
        from .etabs_modal import ModalCaptureError
        from .live_etabs import read_etabs_session, select_etabs_capture_units
        try:
            result = (select_etabs_capture_units(args.etabs_pid) if args.use_kn_m_c
                      else read_etabs_session(args.etabs_pid))
        except (ModalCaptureError, OSError, ImportError) as exc:
            print(f"ETABS unit setup failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result))
        return 0
    if args.action == "inspect-golden-regression":
        from .verification.golden_gate import build_golden_gate, build_golden_html
        try:
            result = build_golden_gate(source_dir=args.source_dir)
            if args.json_path is not None:
                with args.json_path.open('x', encoding='utf-8') as target:
                    json.dump(result, target, ensure_ascii=False, indent=2, allow_nan=False)
            elif args.html_path is not None:
                with args.html_path.open('x', encoding='utf-8') as target:
                    target.write(build_golden_html(result))
            else:
                print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
            return 3 if args.require_complete and not result['acceptance_eligible'] else 0
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print(json.dumps({"status":"REJECTED","reason":str(exc),"engineering_release":"NOT_READY"},ensure_ascii=False))
            return 2
    if args.action == "inspect-spectral-design":
        import sqlite3
        from .column_engine.store import read_column_bank, verified_database
        try:
            if args.forensic is not None:
                if args.member is not None or args.output_case is not None or args.cage is not None or args.candidates or args.offset != 0 or args.limit != 200:
                    parser.error('--forensic exports the full population; do not supply display filters or pagination')
                from .column_engine.demand_view import verified_spectral_design
                from .column_engine.spectral_projection import write_spectral_forensic
                _, result = verified_spectral_design(args.out, args.run_id)
                with args.forensic.open('xb') as target:
                    manifest = write_spectral_forensic(result, target)
                verified_database(args.out, args.run_id)
                print(json.dumps({"output": str(args.forensic), "scope": manifest["scope"],
                    "pmm_result_sha256": manifest["pmm_result_sha256"], "engineering_release": "NOT_READY"}, ensure_ascii=False))
                return 0
            report = read_column_bank(args.out, args.run_id, view="spectral-candidates" if args.candidates else "spectral-design",
                member_id=args.member, output_case=args.output_case, column_label=args.cage, offset=args.offset, limit=args.limit)
            if args.html_path is not None:
                from .spectral_design_report import build_spectral_design_html
                with args.html_path.open('x', encoding='utf-8') as target: target.write(build_spectral_design_html(report))
                print(json.dumps({"output": str(args.html_path), "scope": "SELECTED_FILTERED_PAGE"}))
            elif args.json_path is not None:
                with args.json_path.open('x', encoding='utf-8') as target:
                    json.dump(report, target, ensure_ascii=False, indent=2, allow_nan=False)
                print(json.dumps({"output": str(args.json_path), "scope": "SELECTED_FILTERED_PAGE"}))
            else:
                print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
            return 0
        except (OSError, EOFError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
            print(json.dumps({"status": "REJECTED", "reason": str(exc), "engineering_release": "NOT_READY"}, ensure_ascii=False))
            return 2
    if args.action == "inspect-column-demands":
        if (args.column_cage is not None or args.beam_diameter is not None) and not args.scwb_scenarios:
            parser.error('--column-cage and --beam-diameter require --scwb-scenarios')
        import sqlite3
        from .column_engine.store import read_column_bank
        if args.spectral:
            if any(getattr(args, flag) for flag in ("pmm", "shear", "joints", "kinematics", "sensitivity", "overview", "quality", "scwb", "beams", "scwb_scenarios")):
                parser.error('--spectral is a separate scalar-envelope view')
            try:
                report = read_column_bank(args.out, args.run_id, view="spectral-envelopes", limit=1)
                result = report["column_spectral_envelopes"]
                print(json.dumps({k: v for k, v in result.items() if k not in ("combinations", "spectral_cases")}, indent=2, ensure_ascii=False))
                return 0
            except (OSError, EOFError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
                print(json.dumps({"status": "REJECTED", "reason": str(exc), "engineering_release": "NOT_READY"}, ensure_ascii=False))
                return 2
        try:
            report_view=("pmm-quality" if args.quality or (args.scwb_scenarios and (args.pmm or args.overview or args.shear or args.beams)) or (args.scwb and (args.pmm or args.overview or args.shear))
                or (args.beams and (args.pmm or args.overview or args.shear or args.scwb)) else "beam-cages" if args.beams
                else "scwb" if args.scwb else "overview" if args.overview else "pmm" if args.pmm else "shear" if args.shear else "native")
            if args.scwb_scenarios and report_view!='pmm-quality':report_view='scwb-scenarios'
            report = read_column_bank(args.out, args.run_id, view=report_view,
                column_label=args.column_cage or ('16Φ24' if args.scwb_scenarios else None),
                beam_diameter=args.beam_diameter or (20 if args.scwb_scenarios else None))
            chain = report["demand_chain"]
            result = {k: chain[k] for k in ("source_run_id", "source_archive_sha256", "result_sha256",
                "classification_counts", "static_candidate_count", "formal_compliance", "engineering_release")}
            result["design_summary"] = {k: chain["design_summary"][k] for k in (
                "status", "row_count", "reference_count", "known_combination_references", "unique_static_links", "link_status_counts")}
            prechecks = report["column_prechecks"]
            result["column_prechecks"] = {"critical_state_count": prechecks["critical_selection"]["critical_state_count"],
                "reinforcement_bound_members": prechecks["reinforcement_bounds"]["calculated_member_count"],
                "asmin_source_comparisons": prechecks["reinforcement_bounds"]["source_comparison_counts"],
                "result_sha256": prechecks["result_sha256"]}
            stability = report["column_stability"]
            result["column_stability"] = {k: stability[k] for k in ("calculated_section_count",
                "native_property_match_count", "elastic_member_count", "actual_second_order_applied", "result_sha256")}
            result["column_stability"]["eccentricity_reference_counts"] = stability["eccentricity"]["status_counts"]
            cages = report["column_cages"]
            result["column_cages"] = {k:cages[k] for k in ("bound_member_count","candidate_geometry_count",
                "member_proposal_count","selected_design","result_sha256")}
            if args.pmm:
                pmm = report["column_pmm"]
                result["column_pmm"] = {k:pmm[k] for k in ("static_state_count","assessment_count","status_counts",
                    "reason_counts","selected_design","formal_compliance","result_sha256")}
            transverse = report["column_transverse"]
            result["column_transverse"] = {k:transverse[k] for k in ("bound_member_count","member_proposal_count",
                "selected_design","result_sha256")}
            if args.shear or args.pmm:
                shear = report["column_shear"]
                result["column_shear"] = {k:shear[k] for k in ("static_state_count","assessment_count","status_counts",
                    "reason_counts","ve_status","selected_design","formal_compliance","result_sha256")}
            if args.joints:
                joints = report["column_joints"]
                result["column_joints"] = {k:joints[k] for k in ("joint_node_count","column_end_count","nodes_with_beams",
                    "status_counts","enclosure_counts","geometric_limit_count","tie_reference_count","scenario",
                    "ve_status","scwb_status","formal_compliance","result_sha256")}
                result["column_joints"]["graph_status"] = joints["graph"]["status"]
                result["column_joints"]["graph_reason"] = joints["graph"]["reason"]
            if args.kinematics:
                kinematics = report["column_kinematics"]
                result["column_kinematics"] = {k:kinematics[k] for k in ("expected_member_case_count",
                    "bound_force_pair_count", "calculated_kinematics_count", "linked_member_case_count", "status_counts",
                    "reason_counts", "analysis_order", "actual_second_order_applied", "result_sha256")}
                result["column_kinematics"]["stiffness_setting_counts"] = kinematics["analysis_basis"]["status_counts"]
            if args.sensitivity:
                sensitivity = report["column_sensitivity"]
                result["column_sensitivity"] = {k:sensitivity[k] for k in ("static_state_count", "state_axis_count",
                    "calculated_axis_count", "stiffness_scenario_count", "euler_reference_count", "zero_length_reference_count",
                    "source_denominator_count", "status_counts", "reason_counts", "denominator_status_counts",
                    "axial_profile_status_counts", "actual_second_order_applied", "formal_compliance", "result_sha256")}
            if args.overview:
                result["column_overview"] = report["column_overview"]
            if args.quality:
                result["column_pmm_quality"] = report["column_pmm_quality"]
            if args.scwb:
                result["column_scwb"] = report["column_scwb"]
            if args.beams:
                result["beam_end_references"] = report["beam_end_references"]
            if args.scwb_scenarios:
                result['scwb_scenarios']=report['scwb_scenarios']
        except (OSError, EOFError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
            print(json.dumps({"status": "REJECTED", "reason": str(exc), "engineering_release": "NOT_READY"}, ensure_ascii=False))
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    if args.action == "import-column-bank":
        import sqlite3
        from zipfile import BadZipFile
        from .column_engine.store import save_column_bank
        try:
            result = save_column_bank(args.input, args.out, historical_db=args.historical_db)
        except (OSError, EOFError, ValueError, KeyError, TypeError, BadZipFile, sqlite3.Error) as exc:
            print(json.dumps({"status": "REJECTED", "reason": str(exc),
                              "engineering_release": "NOT_READY"}, ensure_ascii=False))
            return 2
        summary = {k: result[k] for k in ("run_id", "source_kind", "selected_column_count",
            "observed_column_count", "force_row_count", "recorded_output_count", "formal_compliance", "engineering_release")}
        summary["static_replay_scalar_comparisons"] = result["static_replay"]["scalar_comparisons"]
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0
    source_sha = artifact_sha256(args.input)
    run = ReceiptRun(args.out)
    try:
        run.archive_input(args.input.read_bytes(), expected_sha256=source_sha)
        payload = read_json(args.input)
        if args.action == "inspect-preflight":
            result = review_preflight(payload)
            run.record("discovery", result, input_sha256=source_sha)
        else:
            table = parse_modal_capture(payload, case=args.case)
            run.record("schema", {
                "status": "SCHEMA_VALID",
                "table": "Modal Participating Mass Ratios",
                "target_case": table.target_case,
                "case_row_count": len(table.rows),
                "raw_row_count": table.all_rows_count,
                "source_mode": table.origin,
                "engineering_release": "NOT_READY",
            }, input_sha256=source_sha)
            result = evaluate_modal_mass(table).as_dict()
            run.record("modal", result, input_sha256=source_sha)
    except (SourceError, ValueError, KeyError) as exc:
        result = {"status": "REJECTED", "reason": str(exc), "engineering_release": "NOT_READY"}
        run.record("rejected", result, input_sha256=source_sha)
        print(json.dumps({"run_dir": str(run.root), **result}, ensure_ascii=False))
        return 2
    print(json.dumps({"run_dir": str(run.root), **result}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
