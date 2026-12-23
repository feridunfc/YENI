"""Project finalized pipeline results into JSON and printable reports.

Older captures retain their original source-replay validation. New reports
verify their archived source and receipt chain without evaluating checks.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from decimal import Decimal
from hashlib import sha256
from html import escape
import json
from math import fsum
import ntpath
from pathlib import Path
import re
from typing import Any, Mapping

from .check_labels import display_check, display_check_group
from .archive_blobs import archive_bytes
from .history import _MAX_SOURCE_BYTES, _RUN, _read_modal_run, _read_receipt
from .member_groups import geometry_groups, material_member_groups
from .raft_punching_report import (CSS as raft_css, printable_raft_columns, printable_support_summary,
                                   project_raft_columns, project_support_decisions)
from .quick_checks import check_registry, evaluate_geometry_capture
from .wall_design_report import wall_design_calculations
from .column_magnification_report import column_magnification_tables


class ReportUnavailable(ValueError):
    """No verified five-check result exists for this run."""


from .reporting_column_bank import _column_cage_svg, build_column_bank_html
from .reporting_html_primitives import (
    _DECIMAL_TEXT, _DIMENSION_FIELDS, _ETABS_MASS_FIELDS, _ETABS_OTHER_NUMERIC,
    _cell_html, _number_html, _table, _val,
)
from .reporting_frame_sections import (
    _column_candidate_schedule_html,
    _column_gates_html,
    _recorded_capacity_shear_html,
    _recorded_joint_calculations_html,
    _column_r10_html,
    _beam_r10_html,
    _transition_design_html,
    _coupled_transition_html,
    _column_slenderness_html,
    _adopted_second_order_html,
    _alpha_feedback_html,
    _recorded_static_pmm_html,
    _column_r14_r15_html,
    _analysis_setup_html,
    build_column_127_gate_html,
    _native_demand_sources_html,
    _mixed_components_html,
)
from .reporting_tables import (
    _column_candidate_schedule,
    _modal_mass_table,
    _equivalent_period_table,
    _raft_punching_tables,
    _raft_contact_table,
    _slab_thickness_table,
    _slab_flexure_table,
    _slab_serviceability_table,
    _beam_serviceability_table,
    _diaphragm_transfer_table,
    _floor_opening_table,
    _floor_projection_table,
    _vertical_support_table,
    _equivalent_storey_tables,
    _beam_end_table,
    _beam_span_tables,
    _storey_theta_table,
    _storey_weight_table,
    _project_seismic_axial_table,
    _project_member_drift_table,
    project_storey_drift_table,
    _drift_reference_table,
)
from .reporting_wall_and_joint_tables import (
    _basement_pier_tables,
    _basement_reference_tables,
    _confinement_tables,
    _joint_shear_tables,
    _opening_anchorage_table,
    _wall_batch_tables,
    _wall_capacity_shear_table,
)


def _load_source(directory: Path, expected_sha: str) -> dict[str, Any]:
    source_file = directory / "input.source"
    if source_file.is_symlink() or not source_file.is_file():
        raise ReportUnavailable("Source file unavailable")
    if source_file.stat().st_size > _MAX_SOURCE_BYTES:
        raise ReportUnavailable("Archived source exceeds size limit")
    raw = archive_bytes(source_file)
    if sha256(raw).hexdigest() != expected_sha:
        raise ReportUnavailable("Archived source hash mismatch")
    decoded = json.loads(raw)
    if not isinstance(decoded, dict):
        raise ReportUnavailable("Archived source must be an object")
    return decoded


def _vs05_check_inventory(checks: list[dict], story_drift: dict | None,
                          b1: Mapping[str, Any] | None = None,
                          b1_source_status: str | None = None,
                          b2: Mapping[str, Any] | None = None,
                          wall_geometry: Mapping[str, Any] | None = None,
                          source_controls: Mapping[str, Any] | None = None,
                          earthquake_combinations: Mapping[str, Any] | None = None) -> dict:
    """Separate historical checks and source-derived checks; no fake code PASS."""
    entries = [{"check_id": c["check_id"], "evaluation": "BOUNDED_EXISTING"}
               for c in checks]
    if story_drift is not None:
        if story_drift.get("check_id") != "STORY_DRIFT":
            raise ValueError("UNEXPECTED_STORY_DRIFT_CHECK_ID")
        entries.append({"check_id": "STORY_DRIFT", "evaluation": "SOURCE_NUMERICAL",
                        "status": story_drift["status"],
                        "formal_compliance": "NOT_PROVEN"})
    if b1 is not None:
        if (b1.get("check_id") != "WEAK_STORY_B1"
                or b1.get("formal_compliance") != "NOT_PROVEN"
                or not isinstance(b1.get("b1_numerical"), Mapping)
                or b1["b1_numerical"].get("formal_compliance") != "NOT_PROVEN"
                or b1_source_status != "SOURCE_BOUND_NUMERICAL"):
            raise ValueError("B1_INVENTORY_SOURCE_CONTRACT_INVALID")
        numerical = b1["b1_numerical"]
        pairs = numerical.get("computed_story_direction_pairs")
        expected = numerical.get("expected_story_direction_pairs")
        if (type(pairs) is not int or type(expected) is not int
                or pairs < 1 or pairs != expected):
            raise ValueError("B1_INVENTORY_PAIR_COUNT_INVALID")
        entries.append({
            "check_id": "WEAK_STORY_B1",
            "evaluation": "CONDITIONAL_SOURCE_NUMERICAL",
            "status": numerical["numeric_condition"],
            "source_status": b1_source_status,
            "evaluated_count": pairs,
            "expected_count": expected,
            "formal_compliance": "NOT_PROVEN",
            "engineering_release": "NOT_READY",
        })
    elif b1_source_status is not None:
        # An attempted B1 source MUST remain visible even when it failed.
        entries.append({
            "check_id": "WEAK_STORY_B1",
            "evaluation": "BLOCKED_SOURCE",
            "status": "BLOCKED_SOURCE_BINDING",
            "source_status": b1_source_status,
            "evaluated_count": 0,
            "formal_compliance": "NOT_PROVEN",
            "engineering_release": "NOT_READY",
        })
    if b2 is not None:
        if (b2.get("check_id") != "SOFT_STORY_B2"
                or b2.get("formal_compliance") != "NOT_PROVEN"
                or b2.get("engineering_release") != "NOT_READY"):
            raise ValueError("B2_INVENTORY_SOURCE_CONTRACT_INVALID")
        entries.append({
            "check_id": "SOFT_STORY_B2",
            "evaluation": ("CONDITIONAL_SOURCE_NUMERICAL"
                           if b2["comparison_coverage"]["resolved"] else "BLOCKED_SOURCE"),
            "status": b2["numeric_condition"], "source_status": b2["status"],
            "expected_count": b2["expected_count"],
            "evaluated_count": b2["evaluated_count"],
            "comparison_coverage": b2["comparison_coverage"],
            "formal_compliance": "NOT_PROVEN", "engineering_release": "NOT_READY",
        })
    if wall_geometry is not None:
        if (wall_geometry.get("check_id") != "WALL_GEOMETRY_CHECK"
                or wall_geometry.get("formal_compliance") != "NOT_PROVEN"
                or wall_geometry.get("engineering_release") != "NOT_READY"):
            raise ValueError("WALL_GEOMETRY_INVENTORY_CONTRACT_INVALID")
        entries.append({"check_id": "WALL_GEOMETRY_CHECK",
            "evaluation": "CONDITIONAL_SOURCE_NUMERICAL" if wall_geometry["evaluated_count"] else
                          "NOT_APPLICABLE" if wall_geometry["status"] == "NOT_APPLICABLE" else "BLOCKED_SOURCE",
            "status": wall_geometry["numeric_condition"], "source_status": wall_geometry["status"],
            "expected_count": wall_geometry["expected_count"], "evaluated_count": wall_geometry["evaluated_count"],
            "formal_compliance": "NOT_PROVEN", "engineering_release": "NOT_READY"})
    if source_controls is not None:
        from .source_control_bundle import CHECKS as SOURCE_CHECKS
        allowed = {c.check_id for c in SOURCE_CHECKS}
        for check in source_controls["checks"]:
            if (check.get("check_id") not in allowed or check.get("formal_compliance") != "NOT_PROVEN"
                    or check.get("engineering_release") != "NOT_READY"):
                raise ValueError("SOURCE_CONTROL_INVENTORY_CONTRACT_INVALID")
            entries.append({"check_id": check["check_id"],
                "evaluation": "CONDITIONAL_SOURCE_NUMERICAL" if check["evaluated_count"] else "BLOCKED_SOURCE",
                "status": check["status"], "expected_count": check["expected_count"],
                "evaluated_count": check["evaluated_count"], "formal_compliance": "NOT_PROVEN",
                "engineering_release": "NOT_READY"})
    if earthquake_combinations is not None:
        from .earthquake_combinations import CHECKS as COMBINATION_CHECKS
        allowed = {c.check_id for c in COMBINATION_CHECKS}
        for check in earthquake_combinations["checks"]:
            if (check.get("check_id") not in allowed or check.get("formal_compliance") != "NOT_PROVEN"
                    or check.get("engineering_release") != "NOT_READY"):
                raise ValueError("EARTHQUAKE_COMBINATION_INVENTORY_CONTRACT_INVALID")
            entries.append({"check_id": check["check_id"],
                "evaluation": "CONDITIONAL_SOURCE_NUMERICAL" if check["evaluated_count"] else
                              "NOT_APPLICABLE" if check["status"] == "NOT_APPLICABLE" else "BLOCKED_SOURCE",
                "status": check["status"], "expected_count": check["expected_count"],
                "evaluated_count": check["evaluated_count"], "not_applicable_count": check["not_applicable_count"],
                "formal_compliance": "NOT_PROVEN", "engineering_release": "NOT_READY"})
    ids = [e["check_id"] for e in entries]
    if len(ids) != len(set(ids)):
        raise ValueError("DUPLICATE_REPORTED_CHECK_ID")
    return {"entries": entries, "count": len(entries)}


def _vs05_summary_row(drift: dict) -> dict:
    """Numerical coverage does not imply normative checks met or failed."""
    expected = drift["expected_story_case_direction_count"]
    evaluated = drift["evaluated_story_case_direction_count"]
    if type(expected) is not int or type(evaluated) is not int or not (0 <= evaluated <= expected):
        raise ValueError("STORY_DRIFT_INVALID_COVERAGE")
    return {"check_id": "STORY_DRIFT", "status": drift["status"],
            "expected_count": expected, "evaluated_count": evaluated,
            "met_count": 0, "unmet_count": 0, "not_applicable_count": 0,
            "not_proven_count": expected}


from .reporting_modal import _dominant_modal_periods, _tsc_spectrum_parameters


def build_complete_report(root: Path, run_id: str) -> dict[str, Any]:
    """Load an exact run and render only the recorded results for finalized runs."""
    from .engineering.pipeline_snapshot import SEALED_SCHEMAS, read_receipts, read_snapshot

    if not isinstance(run_id, str) or _RUN.fullmatch(run_id) is None:
        raise ReportUnavailable("Invalid run ID")
    directory = Path(root) / run_id
    if directory.is_symlink() or not directory.is_dir():
        raise ReportUnavailable("Run directory unavailable")
    modal = _read_receipt(directory, "modal")
    if modal is None:
        raise ReportUnavailable("Modal receipt unavailable")
    try:
        input_sha = modal["input_sha256"]
        verified_source = []
        receipts = read_receipts(directory, input_sha=input_sha)
        snapshot = read_snapshot(directory, input_sha=input_sha, receipts=receipts, on_verified_source=verified_source.append)
        if snapshot is not None and snapshot["schema"] in SEALED_SCHEMAS:
            stages = snapshot["results"]
            evidence = stages["report_evidence"]
            return _assemble_complete_report(run_id, verified_source[0], receipts, stages, evidence, snapshot)
        return _build_legacy_report(directory, _load_source(directory, input_sha), receipts, snapshot)
    except (OSError, TypeError, ValueError, KeyError) as exc:
        if isinstance(exc, ReportUnavailable):
            raise
        raise ReportUnavailable("Recorded report cannot be verified") from exc


def _build_legacy_report(directory: Path, source: dict[str, Any],
                         receipts: Mapping[str, Mapping[str, Any]],
                         snapshot: Mapping[str, Any] | None) -> dict[str, Any]:
    """Keep compatibility with runs predating complete result snapshots."""
    modal = _read_modal_run(directory)
    quick = receipts.get("quick-geometry")
    if modal is None or quick is None:
        raise ReportUnavailable("Complete modal and geometry receipts required")
    if quick.get("input_sha256") != modal["input_sha256"]:
        raise ReportUnavailable("Modal and geometry sources conflict")
    try:
        geometry_source = source.get("geometry_capture")
        geometry = evaluate_geometry_capture(geometry_source)
    except (OSError, UnicodeError, ValueError, TypeError, KeyError) as exc:
        raise ReportUnavailable("Geometry source cannot be verified") from exc
    if geometry != quick["payload"]:
        raise ReportUnavailable("Geometry receipt does not match current evaluator")

    new_checks = None
    if "next_capture" in source:
        from .next_checks import evaluate_next_capture
        receipt = receipts.get("quick-extra")
        if receipt is None or receipt.get("input_sha256") != modal["input_sha256"]:
            raise ReportUnavailable("Missing VS03 receipt for captured VS03 sources")
        new_checks = evaluate_next_capture(source["next_capture"], geometry_source)
        if new_checks != receipt["payload"]:
            raise ReportUnavailable("VS03 source/receipt mismatch")
    vs04 = None
    vs04_receipt = None
    vs04_numerics = None
    vs04_numeric_receipt = None
    vs04_readiness = None
    vs04_readiness_receipt = None
    vs04_pipeline = None
    vs04_pipeline_receipt = None
    if "analysis_sources" in source:
        from .analysis_sources import review_analysis_sources
        vs04_receipt = receipts.get("vs04-schema")
        if vs04_receipt is None or vs04_receipt.get("input_sha256") != modal["input_sha256"]:
            raise ReportUnavailable("Missing or invalid VS04 source schema receipt")
        vs04 = review_analysis_sources(source["analysis_sources"])
        if vs04 != vs04_receipt["payload"]:
            raise ReportUnavailable("VS04 source/receipt mismatch")
        vs04_numeric_receipt = receipts.get("vs04-numerics")
        expected = source["analysis_sources"].get("numeric_stage_required") is True
        if expected and (vs04_numeric_receipt is None or
                         vs04_numeric_receipt.get("input_sha256") != modal["input_sha256"]):
            raise ReportUnavailable("VS04 required numerical source receipt unavailable")
        if vs04_numeric_receipt is not None:
            from .analysis_numerics import evaluate_analysis_numerics
            if vs04_numeric_receipt.get("input_sha256") != modal["input_sha256"]:
                raise ReportUnavailable("VS04 numerical source input hash mismatch")
            vs04_numerics = evaluate_analysis_numerics(source["analysis_sources"])
            if vs04_numerics != vs04_numeric_receipt["payload"]:
                raise ReportUnavailable("VS04 numerical source/receipt mismatch")
        vs04_readiness_receipt = receipts.get("vs04-readiness")
        readiness_required = source["analysis_sources"].get("readiness_stage_required") is True
        if readiness_required and (vs04_readiness_receipt is None or
                                   vs04_readiness_receipt.get("input_sha256") != modal["input_sha256"]):
            raise ReportUnavailable("VS04-E required readiness receipt unavailable")
        if vs04_readiness_receipt is not None:
            from .normative_basis import review_normative_readiness
            if vs04_readiness_receipt.get("input_sha256") != modal["input_sha256"]:
                raise ReportUnavailable("VS04-E readiness input hash mismatch")
            vs04_readiness = review_normative_readiness(source["analysis_sources"])
            if vs04_readiness != vs04_readiness_receipt["payload"]:
                raise ReportUnavailable("VS04-E readiness source/receipt mismatch")
        vs04_pipeline_receipt = receipts.get("vs04-pipeline")
        pipeline_required = source["analysis_sources"].get("pipeline_stage_required") is True
        if pipeline_required and (vs04_pipeline_receipt is None or
                                  vs04_pipeline_receipt.get("input_sha256") != modal["input_sha256"]):
            raise ReportUnavailable("VS04 E-J required source pipeline receipt missing")
        if vs04_pipeline_receipt is not None:
            from .live_source_pipeline import evaluate_single_run_source_pipeline
            if vs04_pipeline_receipt.get("input_sha256") != modal["input_sha256"]:
                raise ReportUnavailable("VS04 E-J pipeline input hash mismatch")
            vs04_pipeline = evaluate_single_run_source_pipeline(source)
            if (vs04_pipeline != vs04_pipeline_receipt["payload"] or
                    vs04_pipeline.get("status") !=
                    "SOURCE_PIPELINE_EVALUATED_PENDING_ENGINEERING_REVIEW"):
                raise ReportUnavailable("VS04 E-J source/receipt content mismatch")

    # VS05 STORY_DRIFT is a candidate source-numeric check in this SAME
    # immutable run; verify the stage receipt by re-evaluating source.
    story_drift = None
    story_drift_receipt = receipts.get("vs05-story-drift")
    if ("vs05_delta_source" in source or
            "vs05_delta_capture_error" in source):
        if (story_drift_receipt is None or
                story_drift_receipt.get("input_sha256") != modal["input_sha256"]):
            raise ReportUnavailable("VS05 STORY_DRIFT receipt missing or foreign")
        from .story_drift_binding import bind_story_drift
        story_drift = bind_story_drift(
            source.get("vs05_delta_source"),
            capture_error=source.get("vs05_delta_capture_error"))
        if story_drift != story_drift_receipt["payload"]:
            raise ReportUnavailable("VS05 STORY_DRIFT source/receipt mismatch")
    elif story_drift_receipt is not None:
        raise ReportUnavailable("Orphan VS05 STORY_DRIFT receipt")

    # R08 source/check record: immutable one-run seal, exact re-evaluation
    # on every export; no new analysis and no trust in stored numeric payload.
    r08_second_order = None
    r08_receipt = receipts.get("r08-second-order")
    if ("r08_second_order_source" in source or
            "r08_second_order_capture_error" in source):
        if (r08_receipt is None or
                r08_receipt.get("input_sha256") != modal["input_sha256"]):
            raise ReportUnavailable("R08 GLOBAL_SECOND_ORDER receipt missing or foreign")
        from .story_second_order import bind_story_second_order
        r08_second_order = bind_story_second_order(
            source.get("r08_second_order_source"),
            capture_error=source.get("r08_second_order_capture_error"))
        if r08_second_order != r08_receipt["payload"]:
            raise ReportUnavailable("R08 GLOBAL_SECOND_ORDER source/receipt mismatch")
    elif r08_receipt is not None:
        raise ReportUnavailable("Orphan R08 GLOBAL_SECOND_ORDER receipt")

    from .engineering.analysis_setup import DESIGN_COMBOS, STAGE, bind_analysis_setup, project_analysis_setup_reconciliation
    analysis_setup = None
    setup_receipt = receipts.get(STAGE)
    if "vs04_basis_probe" in source:
        analysis_setup = bind_analysis_setup(source)
        basis = source["vs04_basis_probe"]
        table_reads = basis.get("table_reads") if isinstance(basis, Mapping) else None
        if setup_receipt is None:
            if isinstance(table_reads, Mapping) and DESIGN_COMBOS in table_reads:
                raise ReportUnavailable("R03 analysis setup receipt missing")
        elif (setup_receipt.get("input_sha256") != modal["input_sha256"]
                or setup_receipt["payload"] != analysis_setup):
            raise ReportUnavailable("R03 analysis setup source/receipt mismatch")
    elif setup_receipt is not None:
        raise ReportUnavailable("Orphan R03 analysis setup receipt")

    from .engineering.column_axial import STAGE as AXIAL_STAGE, evaluate_column_axial
    axial = None
    axial_receipt = receipts.get(AXIAL_STAGE)
    if "column_axial" in source:
        if axial_receipt is None or axial_receipt["input_sha256"] != modal["input_sha256"]:
            raise ReportUnavailable("Column axial receipt missing or bound to another capture")
        try:
            axial = evaluate_column_axial(source, geometry, new_checks, setup=analysis_setup)
        except (ValueError, TypeError, KeyError, ArithmeticError) as exc:
            raise ReportUnavailable("Column axial source cannot be verified") from exc
        if axial != axial_receipt["payload"]:
            raise ReportUnavailable("Column axial source/receipt mismatch")
    elif axial_receipt is not None:
        raise ReportUnavailable("Orphan column axial receipt")

    pmm = None
    from .engineering.column_pmm import STAGE as PMM_STAGE, evaluate_column_pmm

    pmm_receipt = receipts.get(PMM_STAGE)
    member_request = (source.get("column_axial") or {}).get("request") or {}
    if member_request.get("pmm_member"):
        if pmm_receipt is None or pmm_receipt["input_sha256"] != modal["input_sha256"]:
            raise ReportUnavailable("Column PMM receipt missing or bound to another capture")
        try:
            pmm = evaluate_column_pmm(source, geometry, axial)
        except (ValueError, TypeError, KeyError, ArithmeticError) as exc:
            raise ReportUnavailable("Column PMM source cannot be verified") from exc
        if pmm != pmm_receipt["payload"]:
            raise ReportUnavailable("Column PMM source/receipt mismatch")
    elif pmm_receipt is not None:
        raise ReportUnavailable("Orphan column PMM receipt")

    stages = {
        "result": modal["result"], "geometry": geometry, "extra": new_checks, "vs04": vs04,
        "vs04_numerics": vs04_numerics, "vs04_readiness": vs04_readiness, "vs04_pipeline": vs04_pipeline,
        "story_drift": story_drift, "r08_second_order": r08_second_order, "analysis_setup": analysis_setup,
        "column_axial": axial, "column_pmm": pmm,
    }
    if snapshot is not None:
        old_stages = snapshot["results"]
        for key in ("beam_r10", "r10_live", "column_gates", "analysis_setup_reconciliation",
                    "r08_local_slenderness", "r14_closure"):
            stages[key] = old_stages.get(key)
    else:
        beam_r10 = r10_live = column_gates = None
        if axial is not None:
            from .engineering.beam_r10_live import project_beam_r10_live
            from .engineering.column_live_gates import project_column_gates
            from .engineering.column_r10_live import project_column_r10_live

            beam_r10 = project_beam_r10_live(source, geometry, axial, pmm, new_checks)
            r10_live = project_column_r10_live(source, geometry, axial, pmm, new_checks, beam_live=beam_r10)
            column_gates = project_column_gates(
                source, axial, pmm, local_axis_angle_deg=(r10_live or {}).get("local_axis_angle_deg"),
            )
        stages.update(beam_r10=beam_r10, r10_live=r10_live, column_gates=column_gates,
                      analysis_setup_reconciliation=(
                          project_analysis_setup_reconciliation(analysis_setup, source) if analysis_setup is not None else None
                      ), r08_local_slenderness=None, r14_closure=None)

    from .engineering.pipeline import derive_report_evidence

    evidence = derive_report_evidence(source, stages)
    if pmm is not None and snapshot is None:
        from .engineering.column_r08_local_live import project_column_r08_local_live
        from .engineering.column_r14_closure import project_column_r14_and_r15_closure

        local = project_column_r08_local_live(
            source, geometry, axial, pmm, evidence["r08_second_order"], r10_live=stages["r10_live"],
        )
        stages["r08_local_slenderness"] = local
        stages["r14_closure"] = project_column_r14_and_r15_closure(
            geometry=geometry, axial=axial, pmm=pmm, r08_second_order=evidence["r08_second_order"],
            r08_local=local, beam_r10=stages["beam_r10"], r10_live=stages["r10_live"],
            analysis_setup_reconciliation=stages["analysis_setup_reconciliation"],
        )
    return _assemble_complete_report(directory.name, source, receipts, stages, evidence, snapshot)


def _assemble_complete_report(run_id: str, source: Mapping[str, Any],
                              receipts: Mapping[str, Mapping[str, Any]], stages: Mapping[str, Any],
                              evidence: Mapping[str, Any], snapshot: Mapping[str, Any] | None) -> dict[str, Any]:
    """Format archived evidence and attach provenance. No check evaluation."""
    from .engineering.pipeline_snapshot import SEALED_SCHEMAS

    modal = receipts.get("modal")
    quick = receipts.get("quick-geometry")
    schema = receipts.get("schema")
    geometry = stages["geometry"]
    if modal is None or quick is None or schema is None or geometry is None:
        raise ReportUnavailable("Complete modal and geometry receipts required")
    source_columns = source.get("geometry_capture")
    source_mode = schema["payload"]["source_mode"]
    example = source.get("example_context")
    synthetic_example = (isinstance(example, Mapping)
                         and example.get("classification") == "CONTRACT_FIXTURE"
                         and example.get("origin") == "GENERATED_OFFLINE_NOT_ETABS")
    shown_case = modal["payload"]["case"]
    full_projection = snapshot is not None and snapshot["schema"] in SEALED_SCHEMAS
    building = stages.get("building_design", evidence.get("building_design"))
    physical = (building or {}).get("support_dispositions")
    support_view = project_support_decisions(physical) if physical else None
    candidate_schedule = _column_candidate_schedule(stages, evidence)
    profile = evidence.get("seismic_project_profile")
    if profile is None and source_mode == "LIVE_ETABS":
        from .engineering.seismic_profile import project_seismic_profile
        wall_batch = ((building or {}).get("wall_sections") or {}).get("batch") or {}
        profile = project_seismic_profile(source, physical_scope=evidence.get("physical_story_scope"),
                                          basement=(wall_batch.get("modal_base") or {}).get("basement_reference"))
    profile_origin = "SEALED_RUN_RESULT" if "seismic_project_profile" in evidence else "ARCHIVED_SOURCE_DEFAULTS"
    modal_definition = next(item for item in check_registry() if item["check_id"] == "modal_mass_95")
    geo_checks = geometry.get("checks", [])
    required_geometry = {"column_rect_min", "beam_width_min", "beam_depth_min", "beam_depth_width"}
    if len(geo_checks) != len(required_geometry) or {c["check_id"] for c in geo_checks} != required_geometry:
        raise ReportUnavailable("Incomplete geometry check population")
    checks = [{**modal_definition, **stages["result"], "check_id": "modal_mass_95",
               "formal_compliance": "NOT_PROVEN"}, *geo_checks]
    new_checks = stages["extra"]
    if new_checks is not None:
        checks.extend(new_checks["checks"])

    vs04, vs04_numerics = stages["vs04"], stages["vs04_numerics"]
    vs04_readiness, vs04_pipeline = stages["vs04_readiness"], stages["vs04_pipeline"]
    axial = stages["column_axial"]
    story_drift, r08_second_order = evidence["story_drift"], evidence["r08_second_order"]
    vs06_b1_result, vs06_b1_source_status = evidence["vs06_b1_result"], evidence["vs06_b1_source_status"]
    b2, wall_geometry = evidence["soft_story_b2"], evidence["wall_geometry"]
    source_controls = evidence["source_controls"]
    earthquake_combinations = evidence["earthquake_combinations"]

    def receipt_hash(stage: str) -> str | None:
        receipt = receipts.get(stage)
        return receipt["receipt_sha256"] if receipt is not None else None

    frame_rows = ((source_columns or {}).get("tables", {}).get("FRAME_ASSIGNMENTS", {})
                  .get("rows", []) or [])
    frame_types = dict(sorted(Counter(str(row.get("Type", "UNKNOWN")) for row in frame_rows).items()))
    table_descriptors: dict[str, Any] = {}
    for role, table in (source_columns or {}).get("tables", {}).items():
        table_descriptors[role] = {
            "table_key": table.get("table_key"), "record_count": table.get("row_count"),
            "capture_status": table.get("status"), "fields": table.get("fields"),
            "field_metadata": table.get("field_metadata"),
        }
    metadata = source.get("capture_metadata") or {}
    source_table = source.get("table", {})
    counts = {
        "geometry_item_evaluations": sum(int(x.get("expected_count", 0)) for x in geo_checks),
        "geometry_evaluated": sum(int(x.get("evaluated_count", 0)) for x in geo_checks),
        "geometry_meets": sum(int(x.get("met_count", 0)) for x in geo_checks),
        "geometry_does_not_meet": sum(int(x.get("unmet_count", 0)) for x in geo_checks),
        "geometry_not_proven": sum(int(x.get("not_proven_count", 0)) for x in geo_checks),
        "geometry_not_applicable": sum(int(x.get("not_applicable_count", 0)) for x in geo_checks),
    }
    source_scope = ("modal 95% + 4 RC geometry screens"
                    + (" + concrete fck + A1 X/Y observed classification" if new_checks else "")
                    + (" + VS04-D analysis schema and five source arithmetic observations"
                       if vs04 else ""))
    if vs04_pipeline and vs04_pipeline.get("pipeline_contract_version") == "v2":
        source_scope += (
            " + VS04 E–J six source-only stages "
            "(initial E/F/G coverage retained; selected-case modal "
            "source reconciled when proven) "
            "+ five NOT_PROVEN regulatory evidence gates"
        )
    elif vs04:
        source_scope += " (E–J historical source evidence if recorded)"
    inventory = _vs05_check_inventory(
        checks, story_drift, vs06_b1_result, vs06_b1_source_status, b2, wall_geometry, source_controls,
        earthquake_combinations)
    if axial is not None:
        inventory["entries"].append({
            "check_id": axial["check_id"], "evaluation": "SELECTED_COMBINATION_NUMERICAL",
            "status": axial["status"], "expected_count": axial["expected_member_combination_count"],
            "evaluated_count": axial["evaluated_member_combination_count"],
            "formal_compliance": axial["formal_compliance"],
        })
        inventory["count"] += 1
    if r08_second_order is not None:
        inventory["entries"].append({
            "check_id": "GLOBAL_SECOND_ORDER",
            "evaluation": ("CONDITIONAL_SOURCE_NUMERICAL" if
                           r08_second_order["evaluated_story_direction_count"] else
                           "BLOCKED_SOURCE"),
            "status": r08_second_order["status"],
            "expected_count": r08_second_order["expected_story_direction_count"],
            "evaluated_count": r08_second_order["evaluated_story_direction_count"],
            "formal_compliance": "NOT_PROVEN", "engineering_release": "NOT_READY",
        })
        inventory["count"] += 1
    if earthquake_combinations is not None:
        source_scope += " + VS10 orthogonal combination coefficients / observed directional coverage (TBDY NOT_PROVEN)"
    if source_controls is not None:
        source_scope += " + VS09 concrete upper strength / modal method source subconditions (TBDY NOT_PROVEN)"
    if wall_geometry is not None:
        source_scope += " + WALL_GEOMETRY_CHECK observed panel subconditions (TBDY NOT_PROVEN)"
    if b2 is not None:
        source_scope += " + SOFT_STORY_B2 assumed Avg Drift/h adjacent-source arithmetic (TBDY NOT_PROVEN)"
    if vs06_b1_result is not None:
        pair_count = vs06_b1_result["b1_numerical"]["computed_story_direction_pairs"]
        source_scope += (" + WEAK_STORY_B1 X/Y source numerical "
                         + str(pair_count) + " physically observed-story pairs"
                         + " (infill assumptions; TBDY NOT_PROVEN)")
    elif vs06_b1_source_status is not None:
        source_scope += " + WEAK_STORY_B1 source BLOCKED (no numeric result)"
    if r08_second_order is not None:
        source_scope += (" + GLOBAL_SECOND_ORDER source-numerical " +
                         str(r08_second_order["evaluated_story_direction_count"]) +
                         "/" + str(r08_second_order["expected_story_direction_count"]) +
                         " story-direction records (global P-Delta NOT_PROVEN)")
    if story_drift is not None:
        source_scope += (" + STORY_DRIFT ETABS-derived source numerical "
                         + str(story_drift["evaluated_story_case_direction_count"])
                         + "/" + str(story_drift["expected_story_case_direction_count"])
                         + " records (TBDY NOT_PROVEN)")
    return {
        "schema": "tbdy.next.complete.engineering.report.v1",
        "run_id": run_id,
        "design_stage_provenance": {
            "status": "SEALED_PIPELINE_STAGE_RESULTS" if snapshot is not None else "UNSEALED_LEGACY_RECOMPUTATION",
            "snapshot_results_sha256": snapshot.get("results_sha256") if snapshot else None,
            "method": snapshot.get("method") if snapshot else None,
            "full_report_projection_only": full_projection,
            **({"remaining_scope": "This archived run predates complete result snapshots."}
               if not full_projection else {}),
        },
        "title": (f"TBDY Next Engine — {inventory['count']} bounded checks"
                  + (" + VS04 E–J source evidence" if vs04_pipeline else "")
                  + " (not full TBDY design)"),
        "model": ntpath.basename(str(metadata.get("model_filename", ""))) or None,
        "captured_at_utc": modal["captured_at_utc"],
        "source_mode": source_mode,
        **({"example_context": {key: example.get(key) for key in ("classification", "origin", "name", "scope")}}
           if synthetic_example else {}),
        "modal_case": shown_case,
        "engineering_release": "NOT_READY",
        "formal_compliance": "NOT_PROVEN",
        "scope": source_scope,
        "check_inventory": inventory,
        "vs04_source_summary": ({
            "pipeline_contract_version": vs04_pipeline.get("pipeline_contract_version"),
            "source_observed_count": vs04_pipeline.get("source_observed_count", 0),
            "source_diagnostic_resolved_count": vs04_pipeline.get(
                "source_diagnostic_resolved_count", 0),
            "source_unresolved_count": vs04_pipeline.get("source_unresolved_count", 0),
            "conditional_component_count": vs04_pipeline.get(
                "conditional_component_count", 0),
            "source_component_count": vs04_pipeline.get("source_component_count", 0),
            "regulatory_checks_executed": 0,
            "formal_compliance": "NOT_PROVEN",
        } if vs04_pipeline and vs04_pipeline.get("pipeline_contract_version") == "v2"
            else None),
        "vs04": vs04,
        "vs04_numerics": vs04_numerics,
        "vs04_readiness": vs04_readiness,
        "vs04_pipeline": display_check_group(vs04_pipeline),
        **{key: stages[key] for key in (
            "analysis_setup", "analysis_setup_reconciliation", "column_axial", "column_pmm",
            "column_gates", "beam_r10", "r10_live", "r08_local_slenderness", "r14_closure",
        ) if stages[key] is not None},
        **({"preflight_model_audit": stages["analysis_setup_reconciliation"]["preflight_model_audit"]}
           if isinstance(stages.get("analysis_setup_reconciliation"), Mapping)
           and stages["analysis_setup_reconciliation"].get("preflight_model_audit") is not None else {}),
        **({"dominant_modal_periods": _dom_periods}
           if (_dom_periods := _dominant_modal_periods(source, modal)) is not None else {}),
        **({"tsc_spectrum_parameters": _tsc_params}
           if (_tsc_params := _tsc_spectrum_parameters(source)) is not None else {}),
        **{key: value for key, value in evidence.items() if value is not None},
        **({"equivalent_period_table": _equivalent_period_table(
            evidence["equivalent_periods"], evidence.get("period_report_edition"))}
           if evidence.get("equivalent_periods") else {}),
        **({"floor_opening_table": _floor_opening_table(evidence["floor_opening_area"])}
           if evidence.get("floor_opening_area") else {}),
        **({"raft_contact_table": _raft_contact_table(evidence["raft_contact"])}
           if evidence.get("raft_contact") else {}),
        **(_raft_punching_tables(evidence["raft_punching"]) if evidence.get("raft_punching") else {}),
        **({"support_decision_report": support_view} if support_view else {}),
        **({"raft_column_report": project_raft_columns(evidence["raft_column_inventory"], support_view)}
           if evidence.get("raft_column_inventory") else {}),
        **({"floor_projection_table": _floor_projection_table(evidence["floor_projections"])}
           if evidence.get("floor_projections") else {}),
        **({"vertical_support_table": _vertical_support_table(evidence["vertical_support_paths"])}
           if evidence.get("vertical_support_paths") else {}),
        **(_equivalent_storey_tables(evidence["equivalent_storey_forces"])
           if evidence.get("equivalent_storey_forces") else {}),
        **({"project_seismic_axial_table": _project_seismic_axial_table(evidence["project_seismic_axial"])}
           if evidence.get("project_seismic_axial") else {}),
        **({"project_storey_weight_table": _storey_weight_table(r08_second_order)}
           if r08_second_order and r08_second_order.get("weight_base_reaction_kn") and r08_second_order.get("results") else {}),
        **({"storey_theta_table": _storey_theta_table(r08_second_order, evidence["storey_theta_factors"])}
           if r08_second_order and r08_second_order.get("results") and evidence.get("storey_theta_factors") else {}),
        **({"project_member_drift_table": _project_member_drift_table(evidence["project_member_drift"])}
           if evidence.get("project_member_drift") else {}),
        **({"drift_reference_table": _drift_reference_table(evidence["drift_report_comparison"])}
           if evidence.get("drift_report_comparison") else {}),
        **({"slab_thickness_table": _slab_thickness_table(building["slab_thickness"])}
           if building and "slab_thickness" in building else {}),
        **({"slab_flexure_table": _slab_flexure_table(building["slab_flexure"])}
           if building and "slab_flexure" in building else {}),
        **({"slab_serviceability_table": _slab_serviceability_table(building["slab_serviceability"])}
           if building and "slab_serviceability" in building else {}),
        **({"beam_serviceability_table": _beam_serviceability_table(building["beam_serviceability"])}
           if building and "beam_serviceability" in building else {}),
        **({"diaphragm_transfer_table": _diaphragm_transfer_table(building["diaphragm_transfer"])}
           if building and "diaphragm_transfer" in building else {}),
        **({"building_design": building} if building is not None else {}),
        "seismic_project_profile": profile, "seismic_profile_origin": profile_origin,
        "wall_design_calculations": wall_design_calculations((building or {}).get("wall_sections")),
        "column_candidate_schedule": candidate_schedule,
        **_beam_span_tables(evidence.get("beam_span_flexure")),
        **_beam_end_table(stages.get("beam_r10"), evidence.get("beam_span_flexure")),
        **_joint_shear_tables(stages.get("r10_live"), (building or {}).get("c29_joint_detail")),
        **_wall_capacity_shear_table(building),
        **column_magnification_tables(stages.get("r08_local_slenderness"), candidate_schedule=candidate_schedule,
                                      results_sha256=(snapshot or {}).get("results_sha256")),
        "vs03": display_check_group(new_checks),
        "checks": [display_check(check) for check in checks],
        "material_member_groups": material_member_groups(checks),
        **({"modal_mass_table": _modal_mass_table(stages["result"], source_table)}
           if "first_95_mode_x" in stages["result"] else {}),
        "modal_source_table": {
            "table_key": source_table.get("table_key"), "fields": source_table.get("fields"),
            "row_count": source_table.get("row_count"), "rows": source_table.get("rows"),
        },
        "geometry_source_summary": {
            "status": geometry.get("status"),
            "source_units": geometry.get("source_units"),
            "source_row_count": geometry.get("source_row_count"),
            "column_connectivity_count": geometry.get("column_connectivity_count"),
            "beam_connectivity_count": geometry.get("beam_connectivity_count"),
            "frame_types": frame_types,
            "tables": table_descriptors,
            "material_types": (source_columns or {}).get("material_types"),
        },
        "evaluation_counts": counts,
        "capture_metadata": metadata,
        "source_provenance": {
            "input_sha256": modal["input_sha256"],
            "modal_receipt_sha256": modal["receipt_sha256"],
            "geometry_receipt_sha256": quick["receipt_sha256"],
            "vs04_schema_receipt_sha256": receipt_hash("vs04-schema"),
            "vs04_numerics_receipt_sha256": receipt_hash("vs04-numerics"),
            "vs04_readiness_receipt_sha256": receipt_hash("vs04-readiness"),
            "vs04_pipeline_receipt_sha256": receipt_hash("vs04-pipeline"),
            "story_drift_receipt_sha256": receipt_hash("vs05-story-drift"),
            "r08_second_order_receipt_sha256": receipt_hash("r08-second-order"),
            **({"analysis_setup_receipt_sha256": receipt_hash("r03-analysis-setup")}
               if stages["analysis_setup"] is not None else {}),
            **({"column_axial_receipt_sha256": receipt_hash("column-axial")} if axial is not None else {}),
            **({"column_pmm_receipt_sha256": receipt_hash("column-pmm")} if stages["column_pmm"] is not None else {}),
            **({"engine_results_receipt_sha256": receipt_hash("engine-results")}
               if snapshot is not None else {}),
            "note": "These are local source/receipt fingerprints, not third-party authorization.",
        },
        "source_snapshot": source,  # Full raw 7 tables + exact material facts for independent review.
        "report_note": (
            "All numeric results are recorded as observed numerical subconditions. "
            "The applicable full TBDY/TS500 requirements, model-analysis validity and release "
            "have not been independently established. Export includes project metadata and "
            "source rows; review before sharing."
        ),
    }


def _with_material_members(items: list[dict], roster: list[dict]) -> list[dict]:
    by_material = defaultdict(list)
    for group in roster:
        if group["material_name"] is not None:
            by_material[group["material_name"]].append(group)
    return [{**item, **group} for item in items
            for group in by_material.get(item.get("material_name"), [{}])]


def _faz3_beam_and_c29_tables(building: Mapping[str, Any]) -> str:
    parts: list[str] = []
    coup = building.get("coupling_beams") or {}
    c_rows = [r for r in (coup.get("beams") or ()) if r.get("applicability") == "WALL_TO_WALL_ROLE_REVIEW"]
    if c_rows:
        parts.extend([
            "<h3>Coupling-beam classification and TBDY 7.6.8 qualification</h3>",
            _table((
                ("story", "Storey"), ("label", "Beam"), ("member_id", "ETABS ID"),
                ("structural_role", "Physical role"), ("physical_clear_span_mm", "Clear span ln (mm)"),
                ("ln_over_h_physical", "ln / h"), ("ve_physical_kn", "Physical Ve (kN)"),
                ("tbdy_7_6_8_1_shear_threshold_kn", "1.5 bw d fctd (kN)"),
                ("vr_confinement_kn", "Vr conf (kN)"), ("status", "Result"),
            ), c_rows),
        ])
    indep = building.get("beam_independent_design") or {}
    if indep:
        coverage = indep.get("demand_coverage") or {}
        summary_row = [{
            "beam_count": indep.get("beam_count"),
            "qualified": indep.get("qualified_beam_count"),
            "imported": coverage.get("imported"), "selected": coverage.get("selected"),
            "expected": coverage.get("expected"), "missing": coverage.get("missing"),
            "vectors": indep.get("native_force_vectors_checked"),
            "max_p_ratio": indep.get("max_axial_over_0_10_ac_fck"),
            "max_n0": indep.get("max_n0_m3_utilization"),
            "max_box": indep.get("max_axial_interval_box_utilization"),
            "max_web_tau": indep.get("max_combined_shear_torsion_web_ratio"),
            "uls_status": indep.get("uls_axial_flexure_torsion_status"),
            "sls_status": indep.get("serviceability_status"),
        }]
        parts.extend([
            "<h3>Independent beam axial-flexure, TS 500 8.2 torsion and end topology</h3>",
            _table((
                ("beam_count", "Physical beams"), ("qualified", "ULS qualified"),
                ("expected", "Expected rows"), ("imported", "Imported rows"), ("selected", "Assigned rows"),
                ("vectors", "Native rows checked"), ("missing", "Missing required rows"),
                ("max_p_ratio", "Max |P| / (0.10 Ac fck)"), ("max_n0", "Max N=0 ratio"),
                ("max_box", "Max [Nmin, Nmax] box ratio"), ("max_web_tau", "Max (V+T) web ratio"),
                ("uls_status", "ULS outcome"), ("sls_status", "Serviceability scope"),
            ), summary_row),
        ])
        held = [{"member_id": b["member_id"], "status": b["uls_status"],
                 "issues": ", ".join(b["demand_coverage"]["issues"])}
                for b in indep.get("beams", ()) if b.get("uls_status") not in (None, "ULS_QUALIFIED")]
        if held:
            parts.append(_table((("member_id", "Beam ID"), ("status", "ULS outcome"), ("issues", "Coverage issues")), held))
        ties = [{**b["governing_stirrup"], "status": b["uls_status"]} for b in indep.get("beams", ())
                if b.get("governing_stirrup")]
        if ties:
            parts.extend(["<details><summary>Governing beam stirrup demands by physical station</summary>",
                _table((("member_id", "Beam ID"), ("load_case", "Combination"), ("basis", "Demand basis"),
                        ("element", "Element"), ("object_station_m", "Object station (m)"),
                        ("element_station_m", "Element station (m)"), ("zone", "Tie zone"),
                        ("asw_mm2", "Asw (mm²)"), ("pitch_mm", "Pitch (mm)"), ("v2_kn", "V2 (kN)"),
                        ("v2_step", "V2 step"), ("t_knm", "T (kN·m)"), ("t_step", "T step"),
                        ("ratio", "Stirrup ratio"), ("status", "ULS outcome")), ties), "</details>"])
    c29 = building.get("c29_joint_detail") or {}
    if c29.get("status") and c29["status"] != "NOT_APPLICABLE_OUTSIDE_C29_STACK":
        parts.append(_table((("status", "C29 detailing outcome"), ("reason", "Applicability"),
                             ("inspected_beam_ends", "Inspected ends"), ("verified_beam_ends", "Verified ends")), [c29]))
    if c29.get("joints"):
        j_rows = [{
            **j,
            "selection_role": c29.get("selection_role"),
            "approval": c29.get("original_project_approval"),
        } for j in c29["joints"]]
        parts.extend([
            "<h3>C29 three-storey 3D joint and reinforcement takeoff</h3>",
            _table((
                ("story", "Storey"), ("joint_id", "Joint"), ("column_id", "Column"),
                ("enclosure", "Enclosure"), ("hoop_station_count", "Joint hoops"),
                ("max_hoop_pitch_mm", "Max pitch (mm)"),
                ("naive_2d_min_clearance_mm", "2D overlay min clear (mm)"),
                ("registered_3d_min_clearance_mm", "3D registered min clear (mm)"),
                ("registered_3d_governing_pair", "Governing pair and clearance (mm)"),
                ("checked_pairs", "Pairs checked"), ("expected_pairs", "All pairs"),
                ("registered_3d_clash_count", "Clashing pairs"),
                ("selection_role", "Role"), ("approval", "Project approval"),
            ), j_rows),
        ])
    return "".join(parts)


def _preflight_audit_section(preflight: Mapping[str, Any] | None) -> str:
    if not isinstance(preflight, Mapping) or not preflight.get("checks"):
        return ""
    counts = preflight.get("status_counts") or {}
    counts_txt = " · ".join(f"{k}: {v}" for k, v in sorted(counts.items()))
    rows = [
        {
            "id": c.get("id"),
            "status": c.get("status"),
            "reasons": ", ".join(c.get("reasons") or ()) or "—",
        }
        for c in preflight["checks"]
        if isinstance(c, Mapping)
    ]
    return (
        '<section class="preflight-audit"><h2>TBDY-2018 Pre-Flight Model Audit Gate</h2>'
        f'<p><strong>Profile:</strong> {_val(preflight.get("profile_id"))} '
        f'({_val(preflight.get("mode"))}, scope={_val(preflight.get("scope"))}) · '
        f'<strong>Gate decision:</strong> {_val(preflight.get("gate_decision"))} · '
        f'<strong>Counts:</strong> {_val(counts_txt or "—")} · '
        f'<strong>Result SHA-256:</strong> {_val(preflight.get("result_sha256"))}</p>'
        + _table((("id", "Check"), ("status", "Status"), ("reasons", "Reasons")), rows)
        + '</section>'
    )


def render_preflight_audit_html(audit: Mapping[str, Any], *, model_name: str | None = None) -> str:
    """Render a standalone printable HTML document for a pre-flight model audit result."""
    section = _preflight_audit_section(audit)
    model_line = f"<p><strong>Model:</strong> {_val(model_name)}</p>" if model_name else ""
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<title>TBDY-2018 Pre-Flight Model Audit Gate</title>"
        "<style>body{font-family:Arial,sans-serif;max-width:960px;margin:24px auto;padding:0 16px;color:#15202b}"
        "h1{font-size:20px;margin:0 0 6px}h2{font-size:14px;margin:14px 0 6px;border-bottom:2px solid #1f3a5f;padding-bottom:3px}"
        "table{border-collapse:collapse;width:100%;font-size:12px;margin:10px 0}"
        "th,td{border:1px solid #d4deea;padding:6px 8px;text-align:left}th{background:#e8eff7}"
        ".banner{background:#f7f2e7;border-left:4px solid #b57c00;padding:8px 12px;margin:10px 0;font-size:12px}"
        "@media print{body{margin:0;max-width:unset}}</style></head><body>"
        "<h1>TBDY Next Engine — Pre-Flight Model Audit Report</h1>"
        f"{model_line}"
        f"<div class='banner'><strong>Formal compliance:</strong> {_val(audit.get('formal_compliance', 'NOT_PROVEN'))} · "
        f"<strong>Engineering release:</strong> {_val(audit.get('engineering_release', 'NOT_READY'))}</div>"
        f"{section}</body></html>\n"
    )


def build_printable_html(report: Mapping[str, Any]) -> str:
    """Self-contained print-ready HTML. All five checks and every member row."""
    checks = report["checks"]
    preflight_obj = report.get("preflight_model_audit")
    if preflight_obj is None and isinstance(report.get("analysis_setup_reconciliation"), Mapping):
        preflight_obj = report["analysis_setup_reconciliation"].get("preflight_model_audit")
    preflight_section = _preflight_audit_section(preflight_obj)
    building_section = ""
    building = report.get("building_design")
    if building:
        packet = building.get("g1_contract") or {}
        review_rows = [{"gap":k, **v} for k,v in packet.get("gaps", {}).items()]
        floor_rows = [{"storey": story, **values} for story, values in building["storeys"].items()]
        building_section = (
            '<section><h2>Whole-building calculation</h2>'
            + _table((("storey", "Storey"), ("expected", "Physical columns"), ("conditional", "Conditional designs"),
                      ("hold", "Open"), ("failed", "Numerical failures")), floor_rows)
            + _table((("name", "Calculation"), ("expected", "Expected"), ("evaluated", "Calculated"),
                      ("outcome", "Result or outstanding input")), building["checks"])
            + (printable_support_summary(report["support_decision_report"]) if report.get("support_decision_report") else "")
            + (("<h3>G1 Supervisor decisions</h3>" + _table((("gap","GAP"),("status","Project status"),
                ("supervisor_approval","Supervisor decision")), review_rows)) if packet.get("supervisor_acceptance")
               else ("<h3>G1 Supervisor closure candidates</h3>" + _table((("gap","GAP"),("closure_ready","Ready for review"),
                ("supervisor_approval","Supervisor decision")), review_rows) if review_rows else ""))
            + (("<h3>G2 Supervisor review</h3>" + _table((("gap","GAP"),("status","Project status"),
                 ("closure_ready","Ready for review")), [{"gap":k,**v} for k,v in building["g2_contract"]["gaps"].items()]))
               if building.get("g2_contract") else "")
            + '<h3>Governing selected beam</h3>'
            + _table((("story", "Storey"), ("label", "Beam"), ("check", "Check"), ("full_ve_kn", "Ve (kN)"),
                      ("resistance_kn", "Resistance (kN)"), ("utilization", "Utilization")),
                     [building["governing_beam"]] if building["governing_beam"] else [])
            + _faz3_beam_and_c29_tables(building)
            + _confinement_tables(building, report.get("wall_design_calculations"))
            + '<details><summary>Columns and reasons for a hold</summary>'
            + _table((("story", "Storey"), ("label", "Column"), ("member_id", "ETABS ID"), ("status", "Result"),
                      ("reason", "Frame basis hold"), ("failures", "Numerical failures"), ("open_gates", "Open checks")),
                     building["columns"]) + '</details></section>')
    example = report.get("example_context") or {}
    synthetic_example = (example.get("classification") == "CONTRACT_FIXTURE"
                         and example.get("origin") == "GENERATED_OFFLINE_NOT_ETABS")
    example_notice = (
        '<div class="warning"><strong>SYNTHETIC CONTRACT FIXTURE — NO LIVE ETABS ANALYSIS.</strong> '
        'The recorded source was generated offline to exercise the production calculation pipeline. '
        'Its LIVE_ETABS label identifies the reused input schema, not a solver execution. '
        + _val(example.get("name")) + '</div>' if synthetic_example else '')
    source_description = "synthetic source inputs" if synthetic_example else "ETABS source data"
    displayed_source = "CONTRACT_FIXTURE / GENERATED_OFFLINE" if synthetic_example else report["source_mode"]
    modal, geometry, extras = checks[0], checks[1:5], checks[5:]
    summary_cols = (
        ("check_id", "Check"), ("status", "Numerical status"),
        ("expected_count", "Element-check pairs"), ("evaluated_count", "Calculated"),
        ("met_count", "Pass"), ("unmet_count", "Fail"),
        ("not_applicable_count", "Out of scope"), ("not_proven_count", "Unresolved"),
    )
    summary_rows = [
        {"check_id": modal["check_id"], "status": modal["status"],
         "expected_count": 1, "evaluated_count": 1, "met_count": int(modal["status"] == "MEETS_NUMERICAL_CRITERION"),
         "unmet_count": int(modal["status"] != "MEETS_NUMERICAL_CRITERION"),
         "not_applicable_count": 0, "not_proven_count": 0},
        *geometry, *extras,
    ]
    drift_summary = report.get("story_drift")
    if isinstance(drift_summary, Mapping):
        summary_rows.append(_vs05_summary_row(drift_summary))
    r08_summary = report.get("r08_second_order")
    if isinstance(r08_summary, Mapping):
        summary_rows.append({
            "check_id": "GLOBAL_SECOND_ORDER",
            "status": r08_summary["status"],
            "expected_count": r08_summary.get("declared_story_direction_count",
                                              r08_summary["expected_story_direction_count"]),
            "evaluated_count": r08_summary["evaluated_story_direction_count"],
            "met_count": 0, "unmet_count": 0,
            "not_applicable_count": r08_summary.get("not_applicable_story_direction_count", 0),
            "not_proven_count": r08_summary["expected_story_direction_count"],
        })
    b1_summary = next((row for row in report.get("check_inventory", {}).get("entries", [])
                       if row["check_id"] == "WEAK_STORY_B1"), None)
    if b1_summary:
        summary_rows.append(dict(b1_summary, met_count=0, unmet_count=0, not_applicable_count=0,
                                 not_proven_count=b1_summary.get("expected_count")))
    b2 = report.get("soft_story_b2")
    wall_geometry = report.get("wall_geometry")
    source_controls = report.get("source_controls")
    if isinstance(source_controls, Mapping):
        summary_rows.extend(source_controls["checks"])
    earthquake_combinations = report.get("earthquake_combinations")
    if isinstance(earthquake_combinations, Mapping):
        summary_rows.extend(earthquake_combinations["checks"])
    if isinstance(wall_geometry, Mapping):
        summary_rows.append({"check_id": "WALL_GEOMETRY_CHECK", "status": wall_geometry["status"],
            "expected_count": wall_geometry["expected_count"], "evaluated_count": wall_geometry["evaluated_count"],
            "met_count": 0, "unmet_count": 0, "not_applicable_count": wall_geometry["not_applicable_count"],
            "not_proven_count": wall_geometry["expected_count"] - wall_geometry["not_applicable_count"]})
    if isinstance(b2, Mapping):
        summary_rows.append({
            "check_id": "SOFT_STORY_B2", "status": b2["status"],
            "expected_count": b2["expected_count"],
            "evaluated_count": b2["evaluated_count"],
            "met_count": 0, "unmet_count": 0, "not_applicable_count": 0,
            "not_proven_count": b2["expected_count"],
        })
    section_cols = (
        ("story", "Story"), ("element_id", "ETABS Unique ID"), ("section", "Assigned section"),
        ("material_name", "Material"), ("material_classification", "Material classification"),
        ("width_mm", "t2 mm"), ("depth_mm", "t3 mm"),
        ("value", "Check value"), ("limit", "Limit"), ("ratio", "Ratio"),
        ("status", "Status"), ("reason", "Diagnostic"),
    )
    group_cols = (("member_count", "Members"), ("members_by_story", "ETABS Unique IDs by story")) + section_cols[2:]
    check_sections = []
    for i, check in enumerate(geometry, 1):
        desc = (f"<h2>{i:02d}. {_val(check.get('title'))}</h2>"
                f"<p><strong>{_val(check.get('code_ref'))}</strong> · "
                f"Numerical status {_val(check.get('status'))} · "
                f"Coverage {_val(check.get('expected_count'))}, "
                f"Calculated {_val(check.get('evaluated_count'))}, "
                f"Fail {_val(check.get('unmet_count'))}, "
                f"Out of scope {_val(check.get('not_applicable_count'))}, "
                f"Unresolved {_val(check.get('not_proven_count'))}</p>")
        items = check.get("items", [])
        grouped = _table(group_cols, check.get("member_groups") or geometry_groups(items))
        detail = ('<details><summary>Individual member rows</summary>' + _table(section_cols, items) + '</details>') if items else ''
        check_sections.append(f'<section class="percheck">{desc}{grouped}{detail}</section>')
    roster_cols = (("member_count", "Members"), ("member_type", "Member type"),
                   ("material_classification", "Material classification"), ("members_by_story", "ETABS Unique IDs by story"))
    material_roster = (report.get("material_member_groups")
                       if "material_member_groups" in report else material_member_groups(geometry))
    extra_cols = (("story", "Story"), ("direction", "Direction"),
                  ("source_case", "Case"), ("material_name", "Material"),
                  ("fck_mpa", "fck MPa"), ("eta_bi", "ηbi"),
                  ("value", "Value"), ("limit", "Limit"),
                  ("status", "Status"), ("reason", "Reason"))
    for check in extras:
        columns = extra_cols
        items = check.get("items", [])
        if check.get("check_id") == "concrete_fck_25":
            columns = extra_cols[3:5] + extra_cols[7:] + roster_cols
            items = _with_material_members(items, material_roster)
        check_sections.append('<section class="percheck"><h2>' + _val(check.get("title")) +
                              '</h2><p>Source-based check. Formal compliance is NOT_PROVEN.</p>' +
                              _table(columns, items) + '</section>')
    vs04_sections = []
    profile = report.get("seismic_project_profile") or {}
    if profile.get("fields"):
        review = profile.get("review") or {}
        height = profile.get("height_basis") or {}
        physical = height.get("physical") or {}
        section = ['<section><h2>Seismic project parameters</h2>']
        if review:
            section.append('<p>Strength-design input review · ' + _val(review["status"]) + '</p>')
            section.extend('<p>' + _val(issue) + '</p>' for issue in review["issues"])
        section.append(_table((("key", "Parameter"), ("value", "Value"), ("origin", "Source"), ("basis", "Basis")),
                              [dict(key=k, **v) for k, v in profile["fields"].items()]))
        if physical:
            section.append(_table((("storey", "Physical storey"), ("height_m", "Storey height (m)")), physical["storeys"]))
            section.append('<p>Profile base (m) ' + _val(height["profile_base_m"]) + ' · Physical roof (m) ' +
                           _val(height["roof_m"]) + ' · Sum of physical heights (m) ' + _val(physical["total_m"]) + '</p>')
        if review.get("checks"):
            section.append(_table((("field", "Parameter"), ("value", "Input"), ("expected", "Recalculated"),
                                   ("basis", "TBDY 2018"), ("satisfied", "Consistent")), review["checks"]))
        if profile.get("height_scenarios"):
            section.append(_table((("base_m", "Candidate base (m)"), ("height_m", "HN (m)"), ("DTS", "DTS"),
                                   ("assumed_DD", "Assumed motion level"), ("BYS", "Conditional BYS")), profile["height_scenarios"]))
        vs04_sections.append(''.join(section) + '</section>')
    analysis_setup = report.get("analysis_setup")
    if isinstance(analysis_setup, Mapping):
        vs04_sections.append(_analysis_setup_html(
            analysis_setup, (report.get("source_provenance") or {}).get("analysis_setup_receipt_sha256"),
            reconciliation=report.get("analysis_setup_reconciliation")))
    if report.get("column_axial") is not None:
        vs04_sections.append(_column_axial_html(report["column_axial"],
                                               report["source_provenance"]["column_axial_receipt_sha256"],
                                               report.get("column_axial_expected_instances")))
    if report.get("column_pmm") is not None:
        vs04_sections.append(_column_pmm_html(report["column_pmm"],
                                             report["source_provenance"]["column_pmm_receipt_sha256"],
                                             report.get("column_pmm_reinforcement"),
                                             (report.get("r10_live") or {}).get("engineer_column_selection")))
    if report.get("column_candidate_schedule") is not None:
        vs04_sections.append(_column_candidate_schedule_html(report["column_candidate_schedule"]))
    if report.get("mixed_demand_components") is not None:
        vs04_sections.append(_mixed_components_html(report["mixed_demand_components"]))
    if report.get("native_demand_sources") is not None:
        vs04_sections.append(_native_demand_sources_html(report["native_demand_sources"]))
    pmm_scope = report.get("column_pmm_expected_instances")
    if pmm_scope is not None:
        mesh = pmm_scope.get("analysis_mesh") or {}
        members = mesh.get("members") or {}
        configured = pmm_scope.get("configured_output_cuts") or {}
        mesh_details = (f'<p>Analysis mesh table {_val(mesh["mesh_table_status"])} · '
                        f'Output station assignments {_val(mesh["station_table_status"])} · '
                        f'{sum(member["roster_bound"] for member in members.values())} / {len(members)} '
                        'column element rosters bound.</p>') if mesh else ""
        scope_rows = []
        for item in pmm_scope["instances"]:
            coverage = item.get("analysis_element_coverage") or {}
            required = item.get("configured_cut_coverage") or {}
            cut_gap = configured.get(item["element_id"], {}).get("reason")
            missing_configured = [
                f'{cut["object_station_m"]:.4f} / {cut["analysis_element_id"]} / {cut["element_station_m"]:.4f} ({status})'
                for key, status in (("missing_cuts", "missing"), ("ambiguous_cuts", "ambiguous"))
                for cut in required.get(key, ())
            ]
            scope_rows.append({**item,
                               "expected_elements": ", ".join(coverage.get("expected_analysis_element_ids", ())),
                               "missing_elements": ", ".join(coverage.get("missing_analysis_element_ids", ())),
                               "unmapped_elements": ", ".join(coverage.get("unmapped_analysis_element_ids", ())),
                               "configured_cuts": (f'{required["matched_count"]} / {required["required_count"]}'
                                                   if required else None),
                               "missing_configured_cuts": ", ".join(missing_configured) or cut_gap})
        vs04_sections.append(
            '<section class="percheck"><h2>PMM source coverage</h2>'
            f'<p>{_val(pmm_scope["numerically_complete_signed_pair_count"])} / '
            f'{_val(pmm_scope["expected_member_combination_count"])} expected column–combination pairs '
            'have complete signed results for their observed stations. Independent analysis cut inventory '
            + ('verified.' if pmm_scope["independent_cut_census_proven"] else 'not verified.') + '</p>'
            + mesh_details
            + _table((("element_id", "ETABS Unique ID"), ("combination", "Combination"),
                      ("expected_elements", "Expected analysis elements"), ("missing_elements", "Elements without forces"),
                      ("unmapped_elements", "Unmapped force elements"),
                      ("minimum_object_station_count", "Configured station minimum"),
                      ("observed_object_station_count", "Distinct object stations"),
                      ("configured_cuts", "Matched configured cuts"),
                      ("missing_configured_cuts", "Cut evidence (object station m / element ID / element station m)"),
                      ("section_rows_evaluated", "Evaluated cuts"), ("execution_status", "Status"),
                      ("reason", "Evidence gap")), scope_rows)
            + '</section>'
        )
    if report.get("column_gates") is not None:
        vs04_sections.append(_column_gates_html(report["column_gates"]))
    if report.get("beam_r10") is not None:
        vs04_sections.append(_beam_r10_html(report["beam_r10"]))
    if report.get("r10_live") is not None:
        vs04_sections.append(_column_r10_html(report["r10_live"]))
    if report.get("column_slenderness_evidence") is not None:
        vs04_sections.append(_column_slenderness_html(report["column_slenderness_evidence"],
                                                      report.get("r08_local_slenderness")))
    local_order = report.get("r08_local_slenderness") or {}
    adopted_order_html = _adopted_second_order_html(local_order)
    if adopted_order_html:
        vs04_sections.append(adopted_order_html)
    local_members = (local_order.get("per_member") or {"single": local_order}).values()
    mat_rows = []
    for member in local_members:
        transition = member.get("coupled_wall_transition")
        if transition:
            vs04_sections.append(_coupled_transition_html(transition))
        support = member.get("mat_horizontal_support")
        if support:
            flags = support.get("global_dof_restrained") or {}
            drift = support.get("spectral_joint_reference") or {}
            mat_rows.append({"member": member.get("member_id"), **support,
                             "dof": ", ".join(dof for dof, fixed in flags.items() if fixed),
                             "x_m": drift.get("X", {}).get("relative_m"),
                             "y_m": drift.get("Y", {}).get("relative_m")})
    if mat_rows:
        vs04_sections.append(
            '<section class="percheck"><h2>R08 · Mat horizontal support</h2>'
            + _table((("member", "Column"), ("base_joint_id", "Base joint"), ("upper_joint_id", "Upper joint"),
                      ("dof", "Restrained global DOFs"), ("x_m", "RSX relative Ux (m)"),
                      ("y_m", "RSY relative Uy (m)"), ("status", "Boundary status"), ("reason", "Open reason")), mat_rows)
            + '</section>'
        )
    restraint_rows = [
        {"member": row.get("member_id"), "axis": axis, **case}
        for row in local_members
        for axis, branch in ((row.get("effective_length_reference") or {}).get("axes") or {}).items()
        for case in branch["cases"]
    ]
    if restraint_rows:
        vs04_sections.append(
            '<section class="percheck"><h2>TS 500 · Conditional effective lengths</h2>'
            '<p>Frame inertia and slab flange comparisons with assumed sway and support. Euler loads use Rm = 0.</p>'
            + _table((("member", "Column"), ("axis", "Moment axis"), ("section", "Section basis"),
                      ("support", "End condition"), ("sway", "Sway assumption"), ("k", "k"),
                      ("lk_mm", "Effective length (mm)"), ("lk_over_i", "Slenderness"),
                      ("nk_rm0_kn", "Euler load (kN)"), ("status", "TS 500 screen")), restraint_rows)
            + '</section>'
        )
    if report.get("alpha_iteration") is not None:
        vs04_sections.append(_alpha_feedback_html(report["alpha_iteration"]))
    if report.get("r14_closure") is not None:
        vs04_sections.append(_column_r14_r15_html(report["r14_closure"]))
    if report.get("vs04"):
        v = report["vs04"]
        source_tables = ((report.get("source_snapshot") or {}).get("analysis_sources") or {}).get("tables") or {}
        overview = [dict(t) for t in (v.get("tables") or [])]
        vs04_sections.append('<section class="percheck"><h2>VS04 · Unverified analysis source schema</h2>'
                            '<p>Formal compliance remains NOT_PROVEN pending separate code checks and verification of the analysis generation '
                            'and combination roles.</p>'
                            + _table((("table_key","ETABS table"),("status","Source status"),
                                      ("row_count","Rows"),("fields","Fields"),
                                      ("schema_sha256","Schema SHA-256"),("reason_codes","Blockers")), overview)
                            + "</section>")
        for record in overview:
            key = record.get("table_key")
            raw = source_tables.get(key) if isinstance(source_tables, Mapping) else None
            if not isinstance(raw, Mapping):
                continue
            fields = raw.get("fields") or []
            rows = raw.get("rows") or []
            if isinstance(fields, list) and isinstance(rows, list) and len(fields) == len(set(fields)):
                columns = tuple((name,name) for name in fields if isinstance(name,str))
                vs04_sections.append('<section class="percheck"><h2>VS04 raw ETABS source · '
                                    + _val(key) + "</h2>"
                                    + _table(columns, rows, "modal-grid") + "</section>")
    readiness = report.get("vs04_readiness")
    if readiness:
        cols = (("check_id", "Required code calculation"),("code_ref", "TBDY"),
                ("status", "Evidence status"),("missing_evidence", "Missing dependencies"),
                ("source_only_hints", "Observed partial evidence"))
        vs04_sections.append('<section class="percheck"><h2>VS04-E · TBDY code evidence gates</h2>'
                             '<p>This section records source arithmetic. '
                             'Five code checks are pending. '
                             'Building compliance is NOT_PROVEN and release is NOT_READY.</p>'
                             + _table(cols, readiness.get("checks", [])) + '</section>')
    numeric = report.get("vs04_numerics")
    if numeric:
        numeric_cols = (("component", "Source quantity"), ("status", "Source status"),
                        ("expected_row_count", "Displayed rows"),
                        ("observed_row_count", "Arithmetic observation"),
                        ("reason_codes", "Engeller"))
        vs04_sections.append('<section class="percheck"><h2>VS04 · Numerical source consistency</h2>'
                             '<p>Source arithmetic completed with zero code checks. '
                             'The physical meaning of the drift results and the analysis generation await verification.</p>'
                             + _table(numeric_cols, numeric.get("results", [])) + '</section>')
        for result in numeric.get("results", []):
            vs04_sections.append('<section class="percheck"><h2>VS04 · '
                                 + _val(result.get("component")) + '</h2>'
                                 + _table(tuple((k, k) for k in (
                                     tuple(result.get("items", [{}])[0].keys())
                                     if result.get("items") else ("reason",))),
                                     result.get("items") or []) + '</section>')
    pipeline = report.get("vs04_pipeline")
    if pipeline:
        source_cols = (("check_id", "Source check"), ("title", "Component"),
                       ("source_status", "Initial source status"),
                       ("status", "Resolved source status"),
                       ("execution_status", "Execution"),
                       ("coverage", "Original coverage / selected case"),
                       ("reason_codes", "Capture status / reason"),
                       ("missing_evidence", "Missing code evidence"),
                       ("formal_compliance", "TBDY compliance"))
        vs04_sections.append('<section class="percheck"><h2>VS04 E–J · Single-run source trace</h2>'
                             '<p>The eight code checks require their own evidence. '
                             'Mass reconciliation, spectrum and base shear are source-based or conditional screenings. '
                             'Full VtE, βtE and effective story drift remain NOT_PROVEN.</p>'
                             + _table(source_cols, pipeline.get("checks", [])) + '</section>')
        diag = pipeline.get("modal_display_selection_reconciliation")
        if diag:
            resolved = (diag.get("status") ==
                        "SOURCE_DISPLAY_SELECTION_DEPENDENCY_RECONCILED")
            diag_summary = (
                'The initial table read remains recorded as failed. The original E/F/G counts are preserved. '
                'Reading with RSX/RSY selected returned 200 rows that matched the H/I source checks. '
                'This confirms the table\'s selection dependency.'
                if resolved else
                'Reconciliation of the initial read and selected-case sources is pending. '
                'The missing source evidence remains open.'
            )
            vs04_sections.append(
                '<section class="percheck"><h2>VS04 E/F/G · Case selection dependency</h2>'
                '<p>' + _val(diag_summary) +
                ' TBDY compliance is NOT_PROVEN.</p>'
                + _table((("table_key", "ETABS table ID"),
                          ("status", "Source diagnosis"),
                          ("original_read_still_failed", "Initial read remains failed"),
                          ("selected_case_row_count", "RSX/RSY rows"),
                          ("reason_codes", "Reasons"),
                          ("analysis_generation_proven", "Analysis generation evidence")),
                         [diag]) + '</section>'
            )
        conditional = (pipeline.get("stages") or {}).get("vs04_j") or {}
        if conditional.get("conditional_eq_4_19_minimum_term_kn") is not None:
            vs04_sections.append('<section class="percheck"><h2>VS04-J · Conditional base shear lower-bound term</h2>'
                                 '<p>The calculation uses source candidates for m, I and SDS. '
                                 'Engineering acceptance and the VtE calculation require separate evidence.</p>'
                                 + _table((("source_mass_candidate_ton", "Candidate mass (t)"),
                                           ("candidate_importance_factor", "Aday I"),
                                           ("candidate_SDS", "Aday SDS"),
                                           ("conditional_eq_4_19_minimum_term_kn",
                                            "Conditional lower-bound term (kN)")),
                                          [conditional]) + '</section>')
    physical_scope = report.get("physical_story_scope")
    if isinstance(physical_scope, Mapping):
        vs04_sections.append(
            '<section class="percheck"><h2>Physical story coverage · B1 / B2 / STORY_DRIFT / R08</h2>'
            '<p>Status ' + _val(physical_scope["status"]) +
            ' · Physical stories ' + _val(physical_scope["physical_story_count"]) +
            ' / Defined stories ' + _val(physical_scope["defined_story_count"]) +
            '. NOT_APPLICABLE applies only when a complete Frame, Area, Wall and Joint inventory confirms an empty story. '
            'Formal TBDY acceptance requires separate evidence.</p>' +
            _table((("story", "Story"), ("applicability", "Coverage"), ("frames", "Frame"),
                    ("areas", "Area"), ("walls", "Wall (subset of Area)"), ("joints", "Joint"),
                    ("reason", "Reason")), physical_scope["stories"]) +
            '<p>Open issue ' + _val(physical_scope["reason_codes"]) +
            ' · Coverage SHA-256 ' + _val(physical_scope["scope_sha256"]) + '</p></section>')
    drift_check = report.get("story_drift")
    if isinstance(drift_check, Mapping):
        drift_cols = (("story", "Story"), ("case", "Analysis case"),
                      ("direction", "Direction"), ("height_m", "h (m)"),
                      ("etabs_story_drift_ratio", "ETABS Drift"),
                      ("etabs_derived_delta_mm", "Candidate Δ (mm)"),
                      ("etabs_reconciliation_residual_mm", "Fark (mm)"))
        vs04_sections.append(
            '<section class="percheck"><h2>STORY_DRIFT · Source-based story drift</h2>'
            '<p>Status ' + _val(drift_check.get("status")) +
            ' · Calculated ' + _val(drift_check.get("evaluated_story_case_direction_count")) +
            ' / ' + _val(drift_check.get("expected_story_case_direction_count")) +
            '. Results use ETABS Drift × story height. '
            'Nonconcurrent RSX/RSY joint maxima were kept as individual values.</p>'
            ' TBDY compliance is NOT_PROVEN.</p>' +
            _table(drift_cols, drift_check.get("items", [])) +
            '<h3>Missing story, case and direction results</h3>' +
            _table((("story", "Story"), ("case", "Case"), ("direction", "Direction")),
                   drift_check.get("missing_story_case_direction", [])) +
            '</section>')
    r08_record = report.get("r08_second_order")
    if isinstance(r08_record, Mapping) and not report.get("storey_theta_table"):
        dr = r08_record.get("direction_results", {})
        direction_rows = [
            {"axis": axis, **(dr.get(axis) or {})} for axis in ("X", "Y")
        ]
        vs04_sections.append(
            '<section class="percheck" data-check-panel="GLOBAL_SECOND_ORDER">'
            '<h2>R08 · Global second-order P–Δ · TBDY 2018 4.9.2</h2>'
            '<p>Source numerical status ' + _val(r08_record.get("status")) +
            ' · Story-direction results ' + _val(r08_record.get("evaluated_story_direction_count")) +
            '/' + _val(r08_record.get("expected_story_direction_count")) +
            '. Stage one calculates a numerical indicator candidate from ETABS source data. '
            'Column and wall mean drift, seismic mass weights, '
            'spectral amplification and analysis generation still require acceptance. '
            '<strong>FORMAL COMPLIANCE: NOT_PROVEN · RELEASE: NOT_READY</strong>.</p>' +
            (_table((("story", "Out-of-scope stories"), ("reason", "Reason")),
                    r08_record["excluded_stories"]) if r08_record.get("excluded_stories") else '') +
            _table((("story", "Story"), ("direction", "Direction"), ("case", "Case"),
                    ("story_height_m", "h (m)"),
                    ("cumulative_seismic_weight_kn_candidate", "Toplam W (kN)"),
                    ("reduced_story_shear_kn_candidate", "Vi (kN)"),
                    ("etabs_avg_drift_m_candidate", "Candidate mean Δ (m)"),
                    ("theta_ii_candidate", "Candidate θII"),
                    ("source_numeric_status", "Source status")),
                   r08_record.get("results", [])) +
            '<h3>Numerical candidates by direction</h3>' +
            _table((("axis", "Direction"), ("theta_max_candidate", "Candidate θmax"),
                    ("theta_limit_reference", "θ limit reference"),
                    ("beta_ii_candidate", "Candidate βII"),
                    ("applied_to_design_forces", "Applied to design forces")),
                   direction_rows) +
            '<p>Source blockers ' + _val(r08_record.get("reason_codes", [])) +
            ' · Kabul eksikleri: ' + _val(r08_record.get("missing_authorities", [])) +
            ' · Source SHA-256 ' + _val(r08_record.get("source_sha256")) +
            '</p></section>')
    ledger = report.get("vs06_story_slot_ledger")
    if isinstance(ledger, Mapping):
        vs04_sections.append(
            '<section class="percheck"><h2>VS06-A · STORY_DRIFT source coverage ledger</h2>'
            '<p>The archive shows all defined stories before the verified empty-story exclusions. '
            'The current applicable coverage is in STORY_DRIFT above.</p>'
            '<p>Expected records: ' + _val(ledger.get("expected_slot_count")) +
            ' · Calculated from source ' + _val(ledger.get("source_numeric_count")) +
            ' · Missing source ' + _val(ledger.get("source_missing_count")) +
            '. The ledger accounts for all rows. Physical applicability and TBDY compliance are NOT_PROVEN. '
            'Missing rows remain unresolved.</p>' +
            _table((("story", "Story"), ("case", "Case"), ("direction", "Direction"),
                    ("source_status", "Source"), ("source_delta_mm", "Candidate Δ (mm)"),
                    ("physical_applicability", "Fiziksel uygulanabilirlik"),
                    ("normative_status", "TBDY durumu"), ("reason_code", "Open evidence")),
                   ledger.get("slots", [])) + '</section>')

    physical = report.get("vs06_physical_source_review")
    if isinstance(physical, Mapping):
        vs04_sections.append(
            '<section class="percheck"><h2>VS06-B · Physical source and spectral concurrence evidence</h2>'
            '<p>The archive reviews evidence at column ends. The physical story coverage table shows the current complete inventory '
            'and verified empty-story exclusions.</p>'
            '<p>Observed column connections ' + _val(physical.get("endpoint_linked_column_count")) +
            ' / ' + _val(physical.get("observed_column_count")) +
            ' · Independent RSX/RSY point maxima ' +
            _val(physical.get("response_spectrum_independent_max_rows")) +
            ' · Verified concurrent design displacement pairs ' +
            _val(physical.get("signed_concurrent_spectrum_design_pairs_proven")) +
            '. Observations cover the inspected columns. Whole-building coverage and exclusions require a complete inventory. '
            'Physical applicability and code compliance remain NOT_PROVEN.</p>' +
            '<h3>Observed connections by story</h3>' +
            _table((("story", "Story"), ("assigned_columns_observed", "Assigned columns"),
                    ("endpoint_linked_columns_observed", "Matched ends"),
                    ("member_presence_evidence", "Source finding"),
                    ("physical_story_applicability", "Uygulanabilirlik")),
                   physical.get("observed_stories", [])) +
            '<h3>Evidence limits by story, spectrum case and direction</h3>' +
            _table((("story", "Story"), ("case", "Case"), ("direction", "Direction"),
                    ("source_status", "Displacement source"),
                    ("member_presence_evidence", "Physical source"),
                    ("physical_applicability", "Uygulanabilirlik"),
                    ("signed_concurrent_spectrum_delta_available", "Concurrent Δ"),
                    ("regulatory_status", "Code")),
                   physical.get("slots", [])) +
            '<h3>Unresolved column end connections</h3>' +
            _table((("column", "Column"), ("story", "Story"), ("reason", "Open evidence")),
                   physical.get("unresolved_columns", [])) + '</section>')

    project_table = ("project-storey-drift", "project_storey_drift_table") if report.get("project_storey_drift_table") else (
        "project-member-drift", "project_member_drift_table")
    for section_id, key in (project_table, ("drift-reference", "drift_reference_table"),
                            ("project-seismic-axial", "project_seismic_axial_table"),
                            ("project-storey-weights", "project_storey_weight_table"),
                            ("storey-second-order", "storey_theta_table"),
                            ("column-magnification", "column_magnification_table"),
                            ("column-magnification-inputs", "column_magnification_inputs"),
                            ("column-capacity-point", "column_capacity_point_table"),
                            ("column-capacity-point-inputs", "column_capacity_point_inputs"),
                            ("beam-span-flexure", "beam_span_flexure_table"),
                            ("beam-span-flexure-inputs", "beam_span_flexure_inputs"),
                            ("beam-end-shear", "beam_end_shear_table"),
                            ("joint-confinement", "joint_confinement_table"),
                            ("beam-column-joint-shear", "joint_shear_table"),
                            ("wall-capacity-shear", "wall_capacity_shear_table"),
                            ("equivalent-periods", "equivalent_period_table"),
                            ("modal-mass", "modal_mass_table"),
                            ("floor-opening-area", "floor_opening_table"),
                            ("slab-minimum-thickness", "slab_thickness_table"),
                            ("slab-strip-flexure", "slab_flexure_table"),
                            ("slab-serviceability", "slab_serviceability_table"),
                            ("beam-serviceability", "beam_serviceability_table"),
                            ("diaphragm-transfer", "diaphragm_transfer_table"),
                            ("raft-contact-pressure", "raft_contact_table"),
                            ("raft-punching", "raft_punching_table"),
                            ("raft-punching-inputs", "raft_punching_inputs"),
                            ("floor-plan-projections", "floor_projection_table"),
                            ("vertical-support-paths", "vertical_support_table"),
                            ("equivalent-storey-forces", "equivalent_storey_force_table"),
                            ("equivalent-storey-balance", "equivalent_storey_force_totals"),
                            ("equivalent-storey-mass", "equivalent_storey_mass_comparison")):
        data = report.get(key)
        if not data:
            continue
        headers = [(str(i), label) for i, label in enumerate(data["headers"])]
        rows = [{str(i): cell for i, cell in enumerate(row)} for row in data["rows"]]
        panel = ' data-check-panel="GLOBAL_SECOND_ORDER"' if key == "storey_theta_table" else ''
        vs04_sections.append(f'<section class="percheck" id="{section_id}"{panel}><h2>' + _val(data["title"])
                             + '</h2><p>' + _val(data["note"]) + '</p>' + _table(headers, rows) + '</section>')

    if report.get("raft_column_report"):
        vs04_sections.append(printable_raft_columns(report["raft_column_report"]))

    accounting = report.get("v01_v36_accounting")
    if accounting:
        columns = (("card", "Card"), ("detail", "Check scope"), ("evaluated", "Evaluated"),
                   ("expected", "Expected"), ("disposition", "Disposition"), ("source", "Source"))
        vs04_sections.append('<section class="percheck" id="building-card-coverage"><h2>V01–V36 · '
                             'Coverage of this run</h2>' + _table(columns, accounting["cards"]) + '</section>')

    readiness = report.get("vs06_effective_drift_readiness")
    if isinstance(readiness, Mapping):
        vs04_sections.append(
            '<section class="percheck"><h2>VS06-C1 · TBDY 4.9 effective interstory drift readiness</h2>'
            '<p>The archive accounts for all defined stories. The C2 scenario applies verified '
            'empty-story exclusions.</p>'
            '<p>Expected story-direction checks in the 94-node dependency graph ' +
            _val(readiness.get("expected_story_direction_instances")) +
            ' · ETABS numerical source candidates ' +
            _val(readiness.get("source_numeric_primary_instances")) +
            ' · Missing primary sources ' +
            _val(readiness.get("source_missing_primary_instances")) +
            '; aday FCR NOT_PROVEN: ' +
            _val(readiness.get("candidate_fcr_not_proven")) +
            '. The formal calculation for Eq. (4.32)–(4.34) remains pending. '
            'Concurrent design displacements and empty-story exclusions require '
            'separate evidence.</p>' +
            _table((("check_instance_id", "DAG CheckInstance"),
                    ("case", "ETABS case"), ("source_numeric_status", "Source"),
                    ("etabs_derived_delta_mm_candidate", "Source candidate Δ (mm)"),
                    ("member_presence_evidence", "Physical source"),
                    ("physical_applicability", "Uygulanabilirlik"),
                    ("formula_execution", "Equation execution"),
                    ("regulatory_status", "TBDY durumu"),
                    ("required_source_evidence", "Missing code evidence")),
                   readiness.get("check_instances", [])) +
            '</section>')

    scenario = report.get("vs06_drift_scenario")
    if isinstance(scenario, Mapping) and not scenario.get("site_spectra"):
        wall = scenario.get("wall_candidate_inventory") or {}
        options = scenario.get("scenario_input") or {}
        vs04_sections.append(
            '<section class="percheck"><h2>VS06-C2 · TBDY 4.9 effective interstory drift · Numerical scenario</h2>'
            '<p>Brittle infill uses Eq. (4.34a) and 0.008κ. Flexible connections use Eq. (4.34b) and '
            '0.016κ, subject to separate test evidence of connection capacity. '
            'The table uses the observed ETABS Story Drifts × h values. '
            'Physical displacement concurrence and formal compliance require separate evidence. '
            '<strong>FORMAL COMPLIANCE: NOT_PROVEN</strong>.</p>' +
            _table((("r", "Default / scenario R"), ("i", "Scenario I"),
                    ("lambda", "Scenario λ"), ("material", "System"),
                    ("wall_type", "Infill connection"), ("coverage_pct", "Infill share (%)"),
                    ("wall_height_m", "Assumed wall h (m)"),
                    ("opening_pct", "Openings (%)"), ("wall_mode", "Wall source mode"),
                    ("wall_load_pattern", "ETABS wall load pattern")),
                   [options]) +
            '<p>Load pattern ' + _val(wall.get("load_pattern")) + ' observation ' + _val(wall.get("source_status")) +
            ' · Candidate beams ' + _val(wall.get("candidate_beam_count")) +
            ' · Aday toplam uzunluk (m): ' + _val(wall.get("candidate_total_length_m")) +
            ' · Assumed net infill face area (m²) ' +
            _val(wall.get("assumed_net_face_area_m2")) +
            '. Physical infill presence and B1 effective shear area require '
            'additional evidence beyond the load assignment.</p>' +
            _table((("story", "Story"), ("case", "Case"), ("direction", "Direction"),
                    ("source_delta_mm", "Source candidate Δ (mm)"),
                    ("effective_delta_mm", "Scenario effective Δ (mm)"),
                    ("lambda_effective_ratio", "λ δ / h"),
                    ("limit", "Limit"), ("utilization_ratio", "Utilization ratio"),
                    ("conditional_numeric_condition", "Conditional numerical result"),
                    ("formal_compliance", "Formal compliance")),
                   scenario.get("rows", [])) +
            '<p>Scenario SHA-256: ' + _val(scenario.get("scenario_sha256")) +
            ' · Source SHA-256 ' + _val(scenario.get("input_sha256")) +
            '. Test-based capacity evidence for flexible connections ' +
            _val(scenario.get("flexible_branch_capacity_accepted")) +
            '.</p></section>')

    b1 = report.get("vs06_b1_result")
    if isinstance(b1, Mapping):
        b1_numeric = b1.get("b1_numerical") or {}
        area_rows = []
        for story in b1.get("story_direction_areas", []):
            for d in ("X", "Y"):
                item = story.get(d) or {}
                area_rows.append({"story": story.get("story"), "direction": d,
                    "Aw_m2": item.get("column_Aw_m2"),
                    "Ag_m2": item.get("wall_Ag_m2"),
                    "Ak_m2": item.get("infill_Ak_assumed_m2"),
                    "K_proxy": item.get("infill_shear_stiffness_proxy_kN_m")})
        vs04_sections.append(
            '<section class="percheck"><h2>VS06-D1 · B1 weak story · Numerical source scenario</h2>'
            '<p>TBDY 2018 Table 3.6 and 3.6.2.3 give Ae = Aw+Ag+0.15Ak. '
            'Column and wall geometry comes from the source. Brick thicknesses of 9 and 19 cm and '
            'door and window deductions are assumptions. Formal compliance is NOT_PROVEN.</p>'
            '<p>ηci,min: ' + _number_html(b1_numeric.get("eta_ci_min"), 4) +
            ' · Numerical decision ' + _val(b1_numeric.get("numeric_condition")) +
            ' · Physical story coverage ' + _val(b1.get("physical_source_coverage", "UNKNOWN")) +
            ' · Default brittle infill ' +
            _val((b1.get("parameters") or {}).get("wall_type")) + '</p>' +
            _table((("story", "Story"), ("direction", "Direction"),
                    ("Aw_m2", "Aw (m²)"), ("Ag_m2", "Ag (m²)"),
                    ("Ak_m2", "Assumed Ak (m²)"),
                    ("K_proxy", "K_proxy (kN/m)")), area_rows) +
            _table((("lower_story", "Lower story"), ("upper_story", "Upper story"),
                    ("direction", "Direction"), ("eta_ci", "ηci"),
                    ("numeric_condition", "Numerical status")),
                   b1_numeric.get("paired_results", [])) +
            '<h3>Calculation assumptions</h3><ol>' +
            ''.join('<li>' + escape(str(item)) + '</li>'
                    for item in b1.get("assumptions_notes", [])) +
            '</ol><p>Source SHA-256 ' +
            _val((b1.get("provenance") or {}).get("geometry_capture_sha256")) +
            ' / ' +
            _val((b1.get("provenance") or {}).get("wall_load_capture_sha256")) +
            '. Engineering release is NOT_READY.</p></section>')
    elif report.get("vs06_b1_source_status"):
        vs04_sections.append(
            '<section class="percheck"><h2>VS06-D1 · B1 source mapping</h2>'
            '<p>' + _val(report.get("vs06_b1_source_status")) +
            '.</p></section>')

    if isinstance(b2, Mapping):
        coverage = b2["comparison_coverage"]
        vs04_sections.append(
            '<section class="percheck" data-check-panel="SOFT_STORY_B2">'
            '<h2>B2 soft story · Conditional source calculation</h2>'
            '<p>TBDY 2018 Table 3.6 / §3.6.2.1 gives ηki = '
            '(Avg Driftᵢ / hᵢ) / (Avg Driftⱼ / hⱼ). The story above and the story below are checked separately. '
            'The threshold is ηki &gt; 2.0. Formal B2 classification '
            '<strong>NOT_PROVEN</strong>.</p>'
            '<p>Source status ' + _val(b2["status"]) + ' · Calculation ' +
            _val(b2["numeric_condition"]) + '. Resolved neighbor pairs ' +
            _val(coverage["resolved"]) + '/' + _val(coverage["expected"]) +
            ' · Unresolved ' + _val(coverage["unresolved"]) +
            ' · Coverage ' + _val(b2.get("source_coverage_status", "UNKNOWN")) + '.</p>' +
            _table((("story", "Out-of-scope stories"), ("applicability", "Status"),
                    ("reason", "Reason")), b2.get("excluded_stories", [])) +
            '<details><summary>Story elevations and intermediate point mapping</summary>' +
            '<p>Only top-plane points support the story elevation. Intermediate and lower-boundary points preserve the story height. '
            'The physical story coverage table contains the complete object inventory '
            'by story.</p>' +
            _table((("story", "Story"), ("lower_elevation_m", "Lower elevation (m)"),
                    ("upper_elevation_m", "Upper elevation (m)"), ("at_level_points", "Top-plane point"),
                    ("intermediate_points", "Intermediate elevation points"),
                    ("lower_boundary_points", "Lower-boundary point")),
                   (b2.get("story_order") or {}).get("point_story_span_counts", [])) + '</details>' +
            _table((("story", "Story"), ("direction", "Direction"), ("case", "Case"),
                    ("height_m", "h (m)"), ("average_drift_m", "Avg Drift (m)"),
                    ("status", "Source"), ("reason", "Missing or failed")),
                   b2["source_rows"]) +
            _table((("story", "Story checked"), ("adjacent_story", "Adjacent story"),
                    ("neighbour_role", "Neighbor relation"), ("direction", "Direction"), ("case", "Case"),
                    ("normalized_mean", "Avg Driftᵢ / hᵢ"),
                    ("adjacent_normalized_mean", "Avg Driftⱼ / hⱼ"),
                    ("eta_ki_candidate", "Candidate ηki"), ("status", "Numerical status"),
                    ("reason_codes", "Open issue")),
                   b2["items"]) +
            '<h3>Calculation scope and assumptions</h3><ul>' +
            ''.join('<li>' + _val(s) + '</li>' for s in b2["assumptions_notes"]) +
            '</ul><p>Source / calculation ' + _val(b2["source_payload_sha256"]) +
            ' / ' + _val(b2["result_sha256"]) + '</p><p>Open source evidence ' +
            _val(b2["reason_codes"]) + '. ENGINEERING_RELEASE=NOT_READY.</p></section>')

    if isinstance(wall_geometry, Mapping):
        panel_rows = []
        for row in wall_geometry["items"]:
            panel_rows.append({**row, **{s["rule"]: s["status"] for s in row["subconditions"]}})
        vs04_sections.append(
            '<section class="percheck" data-check-panel="WALL_GEOMETRY_CHECK">'
            '<h2>Shear wall section geometry · Conditional source checks</h2>'
            '<p>TBDY 2018 7.6.1.2 / 7.6.1.2(a). Panels calculated ' +
            _val(wall_geometry["evaluated_count"]) + '/' + _val(wall_geometry["expected_count"]) +
            ' · Numerical criteria ' + _val(wall_geometry["subconditions_evaluated"]) +
            ' · Failed criteria ' + _val(wall_geometry["subconditions_unmet"]) +
            '. Formal compliance NOT_PROVEN.</p>' +
            _table((("story", "Story"), ("element_id", "ETABS Unique ID"), ("section", "Section"),
                    ("story_height_m", "Story h (m)"), ("panel_height_m", "h panel (m)"),
                    ("panel_length_m", "l panel (m)"), ("thickness_mm", "bw (mm)"),
                    ("panel_length_thickness_ratio", "l panel / bw"),
                    ("ordinary_branch_minimum_mm", "Standart dal bw,min (mm)"),
                    ("panel_ratio", "Ratio ≥ 6"), ("thickness_250", "bw ≥ 250 mm"),
                    ("thickness_h16", "bw ≥ h/16"), ("reason", "Open issue")), panel_rows) +
            '<h3>Applicability and calculation limits</h3><ul>' +
            ''.join('<li>' + _val(s) + '</li>' for s in wall_geometry["assumptions_notes"]) + '</ul>' +
            _table((("code_ref", "Clause"), ("status", "Status"), ("reason", "Missing evidence")),
                   wall_geometry["unevaluated_requirements"]) +
            '<p>Source ' + _val(wall_geometry["source_payload_sha256"]) +
            ' · Result ' + _val(wall_geometry["result_sha256"]) +
            ' · Source diagnostic ' + _val(wall_geometry["reason_codes"]) + '</p></section>')

    for bundle in (source_controls, earthquake_combinations):
        if not isinstance(bundle, Mapping):
            continue
        for check in bundle["checks"]:
            if check["check_id"] == "concrete_fck_80":
                columns = (("material_name", "Material"), ("fck_mpa", "Source Fc (MPa)"),
                    ("limit", "Upper limit (MPa)"), ("strength_scope_observation", "Numerical coverage"),
                    ("status", "Criterion"), ("reason", "Open issue"))
                columns += roster_cols
            elif check["check_id"] == "modal_combination_spacing":
                columns = (("direction", "Direction"), ("source_case", "Case"), ("modal_case", "Modal case"),
                    ("modal_combination", "Modal combination"), ("directional_combination", "Directional combination"),
                    ("mode_count", "Mode count"), ("maximum_period_ratio", "Maximum short-to-long period ratio"),
                    ("spacing_status", "SRSS separation criterion"), ("method_condition", "Selected method criterion"),
                    ("reason", "Open issue"))
            elif check["check_id"] == "earthquake_100_30":
                columns = (("combination", "Combination"), ("operator", "Operation"),
                    ("coefficient_x", "X factor"), ("coefficient_y", "Y factor"),
                    ("common_factor", "Common magnitude"), ("minor_major_ratio", "Smaller / larger"),
                    ("dominant_direction", "Dominant direction"), ("status", "Criterion"), ("reason", "Coverage / diagnostic"))
            else:
                columns = (("common_factor", "Common magnitude"), ("other_case_coefficients", "Other case factors"),
                    ("x_combinations", "X-dominant combinations"), ("y_combinations", "Y-dominant combinations"),
                    ("missing_directions", "Unobserved direction"), ("observed_sign_patterns", "Observed signs"),
                    ("unresolved_combination", "Unresolved combinations"), ("status", "Source coverage"),
                    ("reason", "Open issue"))
            pair_tables = []
            alternatives = [{"envelope": item["combination"], **term}
                for item in check["items"] for term in item.get("envelope_alternatives", [])]
            if alternatives:
                pair_tables.append('<details><summary>Envelope alternatives are evaluated individually</summary>' +
                    _table((("envelope", "Envelope"), ("ref", "Alternative"), ("factor", "Factor"),
                            ("ref_type", "Source type")), alternatives) + '</details>')
            for item in check["items"]:
                if item.get("pairs"):
                    pair_tables.append('<details><summary>' + _val(item["source_case"]) +
                        ' · ' + _val(item["tested_adjacent_pair_count"]) + ' adjacent pairs / ' +
                        _val(item["all_distinct_pair_count"]) + ' distinct pairs</summary>' +
                        _table((("short_mode", "Shorter-period mode"), ("long_mode", "Longer-period mode"),
                            ("short_period_s", "Shorter period (s)"), ("long_period_s", "Longer period (s)"),
                            ("period_ratio", "Ratio"), ("limit", "Exclusive upper bound (<)"),
                            ("status", "SRSS separation criterion")), item["pairs"]) + '</details>')
            vs04_sections.append('<section class="percheck" data-check-panel="' +
                escape(check["check_id"], quote=True) + '"><h2>' + _val(check["title"]) + '</h2><p>' +
                _val(check["code_ref"]) + ' · Calculated ' + _val(check["evaluated_count"]) + '/' +
                _val(check["expected_count"]) + ' · Out of scope ' + _val(check["not_applicable_count"]) +
                ' · ' + _val(check["status"]) +
                '. Formal compliance NOT_PROVEN.</p>' + _table(columns,
                    _with_material_members(check["items"], material_roster)
                    if check["check_id"] == "concrete_fck_80" else check["items"]) +
                ''.join(pair_tables) + '<h3>Coverage and open conditions</h3><ul>' +
                ''.join('<li>' + _val(n) + '</li>' for n in check["assumptions_notes"]) + '</ul><p>' +
                _val(check["unevaluated_requirements"]) + '</p><p>Source ' +
                _val(check["source_provenance"]) + ' · Calculation ' + _val(check["result_sha256"]) +
                ' · Diagnostic ' + _val(check["reason_codes"]) + '</p></section>')

    a1_warnings = [
        c for c in extras if c.get("check_id") in ("a1_torsion_x", "a1_torsion_y")
        and any(item.get("status") == "A1_OBSERVED" for item in c.get("items", []))
    ]
    if a1_warnings:
        vs04_sections.append('<section class="percheck"><h2>A1 torsional irregularity · Source warning</h2>'
                             '<p>At least one story and direction has ηbi &gt; 1.2. '
                             'A final compliance decision requires verification of the eccentricity application '
                             'and the complete TBDY scope.</p>'
                             + _table((("check_id", "Direction"), ("status", "Source classification")),
                                      a1_warnings) + '</section>')
    modal_table = report["modal_source_table"]
    fields = modal_table.get("fields") or []
    modal_cols = tuple((field, field) for field in fields)
    modal_section = (
        f'<section class="percheck"><h2>Modal source table · {_val(modal_table.get("row_count"))} rows</h2>'
        f'<p>Initial calculation X={_number_html(modal.get("sum_ux"), 4)}, Y={_number_html(modal.get("sum_uy"), 4)}, '
        f'Threshold={_number_html(modal.get("required_ratio"), 4)}, governing mode={_val(modal.get("governing_mode_count"))}; '
        f'significant modes X={_val(modal.get("significant_modes_x"))}, '
        f'Y={_val(modal.get("significant_modes_y"))}.</p>'
        + _table(modal_cols, modal_table.get("rows") or [], "modal-grid") + "</section>"
    )
    census = report["geometry_source_summary"]
    census_rows = [{"type": k, "count": v} for k,v in census["frame_types"].items()]
    material_facts = (census.get("material_types") or {}).get("facts", {})
    materials = [{"name": name, "code": fact.get("material_type_code"),
                  "status": fact.get("status"), "concrete": fact.get("is_concrete")}
                 for name, fact in sorted(material_facts.items())]
    tables = [{"role": role, "key": tab.get("table_key"), "count": tab.get("record_count"),
               "status": tab.get("capture_status"), "fields": ", ".join(tab.get("fields") or [])}
              for role, tab in census["tables"].items()]
    html = f'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>TBDY Next Engine — {_val(report['run_id'])}</title>
<style>
@page {{size: A4 landscape; margin: 10mm}}
* {{box-sizing:border-box}} body {{font:12px/1.48 system-ui,Arial,sans-serif; color:#1c3045; margin:22px auto; max-width:1450px; padding:0 18px}}
h1 {{font-size:24px; margin:0 0 4px}} h2 {{font-size:17px; padding-top:10px; border-top:2px solid #d3dce7; margin:20px 0 8px}}
h3 {{font-size:14px}} .muted {{color:#52687f}} .warning {{padding:9px 13px; border-left:4px solid #986a16; background:#fbf4e9; margin:15px 0}}
.grid {{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin:15px 0}} .grid div {{background:#f2f6fa;padding:11px;border:1px solid #d9e2ea}}
table {{border-collapse:collapse;width:100%;margin:10px 0 18px;font-size:10px}}
th,td {{border:1px solid #d4deea;padding:4px 5px;text-align:left;overflow-wrap:anywhere}}
th {{background:#e8eff7;font-weight:650}} tr:nth-child(even) td {{background:#f7f9fc}}
.modal-grid {{font-size:9px}} .modal-grid td,.modal-grid th {{padding:3px}}
.percheck {{break-before:page;page-break-before:always}} thead {{display:table-header-group}} tr {{break-inside:avoid;page-break-inside:avoid}}
.toolstrip {{margin-bottom:24px}} .toolstrip button {{background:#245d89;color:white;padding:9px 15px;border:0;border-radius:5px;cursor:pointer}}
@media print {{body {{margin:0;max-width:unset;padding:0;font:10px/1.3 Arial,sans-serif}} .toolstrip {{display:none}} h1 {{font-size:20px}} h2 {{font-size:14px}} table {{font-size:8px}} .modal-grid {{font-size:7px}}}}
{raft_css if report.get("raft_column_report") else ""}</style></head><body>
<div class="toolstrip">Press <strong>Ctrl+P</strong> to print or save as PDF.</div>
<h1>TBDY Next Engine — Engineering Check Report</h1>
{example_notice}
{preflight_section}
{building_section}
<p class="muted">{_val((report.get('check_inventory') or {}).get('count', len(checks)))} limited-scope checks from {source_description}. The STORY_DRIFT numerical result leaves TBDY compliance NOT_PROVEN.</p>
<p class="muted">Hover over a rounded value to see the original. The JSON export also includes full precision.</p>
<div class="warning"><strong>FORMAL COMPLIANCE = NOT_PROVEN · ENGINEERING RELEASE = NOT_READY.</strong>
The report covers the numerical checks documented below. Full TBDY and TS500 compliance requires further evidence.</div>
<div class="grid">
<div><strong>Model</strong><p>{_val(report.get('model'))}</p></div>
<div><strong>Run / date</strong><p>{_val(report['run_id'])}<br>{_val(report['captured_at_utc'])}</p></div>
<div><strong>Source / modal case</strong><p>{_val(displayed_source)}<br>{_val(report['modal_case'])}</p></div>
</div>
<h2>Check summary</h2>
{_table(summary_cols, summary_rows)}
<p class="muted">Geometry totals count element-check pairs. Each element may appear in several checks.</p>
<h2>ETABS model inventory and materials</h2>
{_table((("type","Element type"),("count","Count")), census_rows)}
{_table((("name","Material"),("code","ETABS code"),("status","Source status"),("concrete","Concrete")), materials)}
<h3>Members by material</h3>
{_table((("material_name", "Material"),) + roster_cols, material_roster)}
<h2>Source table headers and row counts</h2>
{_table((("role","Role"),("key","Native table name"),("count","Row"),("status","Status"),("fields","Observed fields")), tables)}
<h2>Traceability</h2>
<p><strong>Input SHA-256</strong> {_val(report['source_provenance']['input_sha256'])}<br>
<strong>Modal receipt SHA-256:</strong> {_val(report['source_provenance']['modal_receipt_sha256'])}<br>
<strong>Geometry receipt SHA-256:</strong> {_val(report['source_provenance']['geometry_receipt_sha256'])}<br>
<strong>Pipeline results SHA-256:</strong> {_val((report.get('design_stage_provenance') or {}).get('snapshot_results_sha256'))}</p>
{modal_section}
{''.join(vs04_sections)}
{''.join(check_sections)}
<p class="muted">The JSON export contains the raw source tables, all element rows and material type evidence.
This report replays the archived source with the original evaluators and verifies the stored results.</p>
</body></html>'''
    return html


__all__ = ["ReportUnavailable", "build_complete_report", "build_printable_html"]



def _column_axial_html(result: Mapping[str, Any], receipt_sha: str,
                       ledger: Mapping[str, Any] | None = None) -> str:
    plan = result["combination_plan"]
    columns = [{**item, **(item.get("governing") or {}), "column_status": item["status"]}
               for item in result["columns"]]
    combinations = []
    for item in result["columns"]:
        for check in item.get("combination_checks", []):
            combinations.append({"story": item["story"], "element_id": item["element_id"], **check})
    basis = {"ETABS_STRENGTH": "ETABS Strength selections", "ASSIGNED_DESIGN": "Assigned design combinations",
             "SAVED_DEFAULTS": "Recorded custom combination list"}.get(plan["source"], "Combination source unavailable")
    assignment = plan.get("design_assignment")
    coverage = ""
    if ledger is not None:
        coverage = (f'<p>Expected column–combination coverage: {_val(ledger["evaluated_count"])} / '
                    f'{_val(ledger["expected_count"])} · {_val(ledger["not_proven_count"])} unresolved'
                    + (' · Scope evidence incomplete' if not ledger["scope_complete"] else '')
                    + '</p>')
        if ledger["dependency_blockers"]:
            coverage += '<p>Source issues: ' + _val(', '.join(ledger["dependency_blockers"])) + '</p>'
    return (
        '<section class="percheck"><h2>Column axial compression · TS 500 Eq. (7.7)</h2>'
        + coverage
        + f'<p><strong>{_val(result["status"])}</strong> · {_val(basis)} · '
        f'{_val(result["completed_column_count"])}/{_val(result["expected_column_count"])} columns · '
        f'{_val(result["evaluated_member_combination_count"])}/{_val(result["expected_member_combination_count"])} '
        f'column–combination pairs · {_val(result["native_force_row_count"])} native rows.</p>'
        f'<p>ETABS concrete factor γc {_val(result["gamma_c"])}. The selected combinations and native output '
        'stations define the TS 500 numerical comparison. The JSON export includes the signed native force arrays.</p>'
        + (_table((("group", "Design group"), ("names", "Assigned ETABS combinations")),
                  [{"group": group, "names": ", ".join(names)} for group, names in assignment["groups"].items()])
           if assignment else '')
        + ('<ul>' + ''.join('<li>' + _val(code) + '</li>' for code in plan["blockers"]) + '</ul>'
           if plan["blockers"] else '')
        + _table((("name", "Combination"), ("operator", "Operator"), ("force_semantics", "Native force type")),
                 plan["combinations"])
        + _table((("story", "Story"), ("element_id", "ETABS Unique ID"), ("section", "Section"),
                  ("material_name", "Material"), ("combination", "Governing observed combination"),
                  ("object_station_m", "Object station (m)"), ("analysis_element", "Analysis element ID"),
                  ("element_station_m", "Element station (m)"), ("step_type", "Step"),
                  ("nd_kn", "Nd (kN)"), ("ts500_limit_kn", "TS 500 limit (kN)"),
                  ("ratio", "Nd / limit"), ("column_status", "Status"), ("reason", "Evidence gap")), columns)
        + ('<details><summary>Check results by combination</summary>'
           + _table((("element_id", "ETABS Unique ID"), ("combination", "Combination"), ("force_row_count", "Rows"),
                     ("object_station_m", "Object station (m)"), ("step_type", "Step"),
                     ("nd_kn", "Nd (kN)"), ("ratio", "Nd / limit"), ("status", "Status"),
                     ("reason", "Evidence gap")), combinations) + '</details>' if combinations else '')
        + f'<p>Calculation receipt SHA-256 {_val(receipt_sha)}</p></section>'
    )


def _column_pmm_html(result: Mapping[str, Any], receipt_sha: str, reinforcement: dict | None = None,
                     selection: Mapping[str, Any] | None = None) -> str:
    if result.get("scope") == "ALL_COLUMNS" or result.get("member_id") == "ALL":
        member_rows = [
            {
                "member_id": m.get("member_id"),
                "story": m.get("story"),
                "section": m.get("section"),
                "status": m.get("status"),
                "stations": f"{m.get('evaluated_station_count', 0)}/{m.get('expected_station_count', 0)}",
                "exceed": m.get("observed_exceedance_count", 0),
                "reason": m.get("reason"),
            }
            for m in result.get("members") or ()
        ]
        return (
            '<section class="percheck"><h2>4.4 · Column PMM (all columns population)</h2>'
            f'<p>{_val(result.get("evaluated_column_count"))}/{_val(result.get("expected_column_count"))} columns · '
            f'{_val(result["status"])} · {_val(result["evaluated_station_count"])}/{_val(result["expected_station_count"])} stations.</p>'
            + _table(
                (("member_id", "Member ID"), ("story", "Story"), ("section", "Section"),
                 ("status", "Status"), ("stations", "Stations"), ("exceed", "Exceedances"), ("reason", "Note")),
                member_rows,
            )
            + f'<p>Calculation receipt SHA-256 {_val(receipt_sha)}</p></section>'
        )
    section = reinforcement or result["section_evidence"]
    minimum = (section or {}).get("tbdy_longitudinal_minimum")
    minimum_summary = ''
    if isinstance(minimum, Mapping):
        minimum_label = {
            "BELOW_MINIMUM": "Does not satisfy As ≥ 0.01 Ac",
            "MEETS_MINIMUM": "Satisfies As ≥ 0.01 Ac",
        }.get(minimum.get("status"), "Minimum reinforcement evidence unavailable")
        minimum_summary = (
            '<p>TBDY 2018 §7.3.2.1 requires As ≥ 0.01 Ac for column longitudinal reinforcement.</p>'
            + _table((("as_mm2", "Recorded As (mm²)"), ("ac_mm2", "Gross Ac (mm²)"),
                      ("rho_percent", "Recorded As / Ac (%)"), ("minimum_percent", "TBDY minimum (%)"),
                      ("minimum_area_mm2", "Required As (mm²)"), ("minimum_check", "TBDY requirement")), [{
                "as_mm2": section.get("longitudinal_steel_area_mm2"),
                "ac_mm2": section.get("gross_section_area_mm2"),
                "rho_percent": section.get("longitudinal_reinforcement_percent"),
                "minimum_percent": minimum.get("minimum_percent"),
                "minimum_area_mm2": minimum.get("minimum_area_mm2"),
                "minimum_check": minimum_label,
            }])
        )
    candidate_summary = ''
    if selection and selection.get("member_id") == result["member_id"] and selection.get("selected"):
        candidate = selection["selected"]
        required = selection.get("tbdy_minimum_longitudinal_area_mm2")
        if required is None and isinstance(minimum, Mapping):
            required = minimum.get("minimum_area_mm2")
        policy_floor = selection.get("minimum_longitudinal_area_mm2")
        candidate_summary = (
            '<h3>Engine-selected column reinforcement candidate</h3>'
            '<p>Approval pending. The PMM station results above use the recorded ETABS reinforcement basis.</p>'
            + _table((("label", "Proposed cage"), ("area_mm2", "Candidate As (mm²)"),
                      ("rho_percent", "Candidate As / Ac (%)"), ("required_as_mm2", "TBDY required As (mm²)")), [{
                **candidate, "required_as_mm2": required,
            }])
            + (f'<p>Selection policy floor As {_val(policy_floor)} mm².</p>'
               if policy_floor is not None and policy_floor != required else '')
        )
    return (
        '<section class="percheck"><h2>4.4 · Column PMM and minimum eccentricity</h2>'
        f'<p>ETABS Unique ID {_val(result["member_id"])} · {_val(result["story"])} · {_val(result["section"])} · '
        f'{_val(result["status"])} · {_val(result["evaluated_station_count"])}/{_val(result["expected_station_count"])} '
        'static combination stations.</p>'
        '<p>Signed ETABS station forces and the TS 500 minimum eccentricity floor define this section comparison. '
        'Analysis order, verification of selected reinforcement and engineering approval remain open.</p>'
        + (f'<p>{_val(result["reason"])}</p>' if result["reason"] else '')
        + _table((("name", "Combination"), ("expected_station_count", "Expected stations"),
                  ("evaluated_station_count", "Evaluated stations"), ("status", "Status"), ("reason", "Evidence gap")),
                 result["combinations"])
        + (_table((("combination", "Combination"), ("analysis_element_id", "Analysis element ID"),
                   ("object_station_m", "Object station (m)"), ("element_station_m", "Element station (m)"),
                   ("nd_kn", "Nd (kN)"), ("m2_knm", "M2 (kN·m)"), ("m3_knm", "M3 (kN·m)"),
                   ("m2_design_knm", "M2 with e_min (kN·m)"), ("m3_design_knm", "M3 with e_min (kN·m)"),
                   ("utilization", "Section utilization"), ("status", "Status"), ("reason", "Evidence gap")),
                  result["rows"]) if result["rows"] else '')
        + ('<h3>Column section and reinforcement</h3>'
           + _table((("reinforcement_role", "ETABS reinforcement basis"), ("t2_mm", "Local 2 extent (mm)"),
                     ("t3_mm", "Local 3 extent (mm)"), ("bar_count", "Longitudinal bars"),
                     ("longitudinal_bar_diameter_mm", "Bar diameter (mm)"),
                     ("cover_to_tie_mm", "Cover to tie (mm)"), ("tie_diameter_mm", "Tie diameter (mm)"),
                     ("tie_spacing_mm", "Tie spacing (mm)"), ("tie_bars_parallel_2", "Tie bars parallel to local 2"),
                     ("tie_bars_parallel_3", "Tie bars parallel to local 3")), [section])
           + minimum_summary
           + '<p>Crosstie placement, anchorage and maximum unsupported leg spacing require verified detailing.</p>'
           if section else '')
        + candidate_summary
        + f'<p>Calculation receipt SHA-256 {_val(receipt_sha)}</p></section>'
    )
