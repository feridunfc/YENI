"""Legacy v1/VS05 replay report builders extracted verbatim from ``reporting.py``."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from .history import _read_modal_run
from .quick_checks import evaluate_geometry_capture

__all__ = [
    "_vs05_check_inventory",
    "_vs05_summary_row",
    "_build_legacy_report",
]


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


def _build_legacy_report(directory: Path, source: dict[str, Any],
                         receipts: Mapping[str, Mapping[str, Any]],
                         snapshot: Mapping[str, Any] | None) -> dict[str, Any]:
    from .reporting import ReportUnavailable, _assemble_complete_report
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
