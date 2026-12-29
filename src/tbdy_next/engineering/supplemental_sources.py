"""Typed, source-bound supplemental input contracts and pre-seal report derivations."""
from __future__ import annotations

from base64 import b64decode, b64encode
from hashlib import sha256
import re
from typing import Any, Mapping

from ..etabs_source_gateway_windows import verify
from ..receipts import ReceiptRun
from .analysis_archive import _archive_bytes
from .report_card_coverage import report_card_coverage

_HEX64 = re.compile(r"[0-9a-f]{64}\Z")

SUPPLEMENTAL_CONTRACTS: dict[str, tuple[tuple[str, ...], str, str]] = {
    "drift-reference-source": ((), "schema", "tbdy.next.drift-report-input.v1"),
    "drift-member-source": ((), "schema", "tbdy.next.drift-member-request.v1"),
    "equivalent-static-source": ((), "schema", "tbdy.next.equivalent-static-source.v1"),
    "floor-opening-source": ((), "schema", "tbdy.next.floor-opening-plan.v1"),
    "raft-contact-source": ((), "schema", "tbdy.next.raft-contact-source.v1"),
    "raft-punching-source": ((), "schema", "tbdy.next.raft-punching-source.v1"),
    "raft-column-source": ((), "schema", "tbdy.next.raft-column-inventory.v1"),
    "sls-shell-source": ((), "schema", "tbdy.next.phase2-sls-shell-inputs.v1"),
}

SUPPLEMENTAL_FIELDS: dict[str, tuple[str, type]] = {
    "drift-reference-source": ("documents", list),
    "drift-member-source": ("request", dict),
    "equivalent-static-source": ("packet", dict),
    "floor-opening-source": ("story", str),
    "raft-contact-source": ("joints", dict),
    "raft-punching-source": ("joints", dict),
    "raft-column-source": ("joints", dict),
    "sls-shell-source": ("slab_flexure_inputs", dict),
}

_DRIFT_MEMBER_KEYS = frozenset((
    "capture_sha256", "column", "story", "lower_point", "upper_point", "case", "direction", "eccentricity",
))


def _require_hex64(value: Any, label: str) -> str:
    if not isinstance(value, str) or _HEX64.fullmatch(value) is None:
        raise ValueError(f"SUPPLEMENTAL_HASH_INVALID:{label}")
    return value


def _normalize_drift_reference(packet: Mapping[str, Any], input_sha: str) -> dict[str, Any]:
    if not isinstance(packet, Mapping) or packet.get("schema") != "tbdy.next.drift-report-input.v1":
        raise ValueError("SUPPLEMENTAL_SCHEMA_INVALID:drift-reference-source")
    if "input_sha256" in packet and packet["input_sha256"] != input_sha:
        raise ValueError("SUPPLEMENTAL_INPUT_SHA256_MISMATCH:drift-reference-source")
    if not isinstance(packet.get("documents"), list) or not packet["documents"]:
        raise ValueError("SUPPLEMENTAL_CONTENT_INVALID:drift-reference-source")
    return {
        "schema": "tbdy.next.drift-report-input.v1",
        "input_sha256": input_sha,
        "documents": list(packet["documents"]),
    }


def _normalize_drift_member(packet: Mapping[str, Any], input_sha: str) -> dict[str, Any]:
    if not isinstance(packet, Mapping):
        raise ValueError("SUPPLEMENTAL_SCHEMA_INVALID:drift-member-source")
    if packet.get("schema") == "tbdy.next.drift-member-request.v1":
        if "input_sha256" in packet and packet["input_sha256"] != input_sha:
            raise ValueError("SUPPLEMENTAL_INPUT_SHA256_MISMATCH:drift-member-source")
        inner = packet.get("request")
    else:
        inner = packet
    if (not isinstance(inner, Mapping) or set(inner) != _DRIFT_MEMBER_KEYS
            or not all(isinstance(v, str) and v.strip() for v in inner.values())):
        raise ValueError("SUPPLEMENTAL_SCHEMA_INVALID:drift-member-source")
    _require_hex64(inner["capture_sha256"], "drift-member-source:capture_sha256")
    return {
        "schema": "tbdy.next.drift-member-request.v1",
        "input_sha256": input_sha,
        "request": {k: str(inner[k]) for k in sorted(inner)},
    }


def _normalize_equivalent_static(
    tables_or_bundle: Mapping[str, Any],
    input_sha: str,
    *,
    archive: Mapping[str, Any],
    readback: Mapping[str, Any] | None = None,
    export_bytes: bytes | None = None,
) -> dict[str, Any]:
    if not isinstance(tables_or_bundle, Mapping):
        raise ValueError("SUPPLEMENTAL_SCHEMA_INVALID:equivalent-static-source")
    if "packet" in tables_or_bundle and isinstance(tables_or_bundle.get("packet"), Mapping):
        if ("schema" in tables_or_bundle
                and tables_or_bundle["schema"] != "tbdy.next.equivalent-static-source.v1"):
            raise ValueError("SUPPLEMENTAL_SCHEMA_INVALID:equivalent-static-source")
        if "input_sha256" in tables_or_bundle and tables_or_bundle["input_sha256"] != input_sha:
            raise ValueError("SUPPLEMENTAL_INPUT_SHA256_MISMATCH:equivalent-static-source")
        packet = dict(tables_or_bundle["packet"])
        if readback is None and isinstance(tables_or_bundle.get("readback"), Mapping):
            readback = dict(tables_or_bundle["readback"])
        if export_bytes is None and isinstance(tables_or_bundle.get("export_base64"), str):
            export_bytes = b64decode(tables_or_bundle["export_base64"], validate=True)
        model_note = tables_or_bundle.get("model_note")
    else:
        packet = dict(tables_or_bundle)
        model_note = None
    generation = packet.get("generation")
    capture = packet.get("capture")
    if not isinstance(generation, Mapping) or not isinstance(capture, Mapping):
        raise ValueError("SUPPLEMENTAL_CONTENT_INVALID:equivalent-static-source")
    verify(packet)
    verify(capture)
    if not archive.get("model_export_base64"):
        raise ValueError("SUPPLEMENTAL_PRIMARY_GENERATION_UNAVAILABLE:equivalent-static-source")
    primary_export = sha256(_archive_bytes(archive["model_export_base64"], 2_000_000)).hexdigest()
    for key in ("edb_sha256", "export_sha256", "solver_log_sha256"):
        _require_hex64(generation.get(key), f"equivalent-static-source:{key}")
    if (readback is None) != (export_bytes is None):
        raise ValueError("SUPPLEMENTAL_LINKED_REFERENCE_INCOMPLETE:equivalent-static-source")
    out: dict[str, Any] = {
        "schema": "tbdy.next.equivalent-static-source.v1",
        "input_sha256": input_sha,
        "source_role": "LINKED_STATIC_PERIOD_REFERENCE" if readback is not None else "SAME_GENERATION",
        "packet": packet,
    }
    if readback is not None and export_bytes is not None:
        if not isinstance(readback, Mapping) or not isinstance(readback.get("rows"), list) or not readback["rows"]:
            raise ValueError("SUPPLEMENTAL_READBACK_INVALID:equivalent-static-source")
        for key in ("prior_export_sha256", "edb_sha256", "export_sha256", "solver_log_sha256"):
            _require_hex64(readback.get(key), f"equivalent-static-readback:{key}")
        if readback["prior_export_sha256"] != primary_export:
            raise ValueError("SUPPLEMENTAL_PRIMARY_GENERATION_MISMATCH:equivalent-static-source")
        if sha256(export_bytes).hexdigest() != readback["export_sha256"]:
            raise ValueError("SUPPLEMENTAL_EXPORT_HASH_MISMATCH:equivalent-static-source")
        if {k: readback[k] for k in ("edb_sha256", "export_sha256", "solver_log_sha256")} != dict(generation):
            raise ValueError("SUPPLEMENTAL_GENERATION_MISMATCH:equivalent-static-source")
        out["readback"] = dict(readback)
        out["export_base64"] = b64encode(export_bytes).decode("ascii")
        note = model_note or readback.get("model_note")
        if isinstance(note, str) and note.strip():
            out["model_note"] = note
    else:
        if (generation["export_sha256"] != primary_export
                or generation["edb_sha256"] != archive.get("observed_edb_sha256")
                or not archive.get("log_base64")
                or generation["solver_log_sha256"] != sha256(_archive_bytes(archive["log_base64"], 1_000_000)).hexdigest()):
            raise ValueError("SUPPLEMENTAL_PRIMARY_GENERATION_MISMATCH:equivalent-static-source")
    return out


def _normalize_floor_opening(plan: Mapping[str, Any], input_sha: str) -> dict[str, Any]:
    if not isinstance(plan, Mapping) or plan.get("schema") != "tbdy.next.floor-opening-plan.v1":
        raise ValueError("SUPPLEMENTAL_SCHEMA_INVALID:floor-opening-source")
    stories = plan.get("stories")
    if stories is not None:
        if not isinstance(stories, list) or not stories:
            raise ValueError("SUPPLEMENTAL_SCHEMA_INVALID:floor-opening-source")
        for item in stories:
            if (not isinstance(item, Mapping)
                    or not isinstance(item.get("story"), str)
                    or not item["story"].strip()):
                raise ValueError("SUPPLEMENTAL_SCHEMA_INVALID:floor-opening-source")
            if "inventory_complete" in item and type(item["inventory_complete"]) is not bool:
                raise ValueError("SUPPLEMENTAL_SCHEMA_INVALID:floor-opening-source")
    story = plan.get("story")
    if story is None and stories:
        story = stories[0]["story"]
    if not isinstance(story, str) or not story.strip():
        raise ValueError("SUPPLEMENTAL_SCHEMA_INVALID:floor-opening-source")
    if stories is None:
        if type(plan.get("inventory_complete")) is not bool:
            raise ValueError("SUPPLEMENTAL_SCHEMA_INVALID:floor-opening-source")
    elif "inventory_complete" in plan and type(plan["inventory_complete"]) is not bool:
        raise ValueError("SUPPLEMENTAL_SCHEMA_INVALID:floor-opening-source")
    if "input_sha256" in plan and plan["input_sha256"] != input_sha:
        raise ValueError("SUPPLEMENTAL_INPUT_SHA256_MISMATCH:floor-opening-source")
    if "model_export_sha256" in plan:
        _require_hex64(plan["model_export_sha256"], "floor-opening-source:model_export_sha256")
    return {**plan, "story": story, "input_sha256": input_sha}


def _normalize_raft_packet(stage: str, expected_schema: str, packet: Mapping[str, Any], input_sha: str) -> dict[str, Any]:
    if (not isinstance(packet, Mapping) or packet.get("schema") != expected_schema
            or not isinstance(packet.get("joints"), Mapping) or not packet["joints"]):
        raise ValueError("SUPPLEMENTAL_SCHEMA_INVALID:" + stage)
    if packet.get("input_sha256") != input_sha:
        raise ValueError("SUPPLEMENTAL_INPUT_SHA256_MISMATCH:" + stage)
    _require_hex64(packet.get("solved_sha256"), stage + ":solved_sha256")
    if not isinstance(packet.get("case"), str) or not packet["case"].strip():
        raise ValueError("SUPPLEMENTAL_CASE_REQUIRED:" + stage)
    return dict(packet)


def _normalize_sls_shell(
    packet: Mapping[str, Any],
    input_sha: str,
    *,
    archive: Mapping[str, Any],
) -> dict[str, Any]:
    if not isinstance(packet, Mapping) or packet.get("schema") != "tbdy.next.phase2-sls-shell-inputs.v1":
        raise ValueError("SUPPLEMENTAL_SCHEMA_INVALID:sls-shell-source")
    verify(packet)
    direct_match = packet.get("input_sha256") == input_sha
    generation_match = False
    gen = packet.get("generation")
    if not direct_match and isinstance(gen, Mapping) and archive.get("model_export_base64") and archive.get("log_base64"):
        primary_export = sha256(_archive_bytes(archive["model_export_base64"], 5_000_000)).hexdigest()
        primary_log = sha256(_archive_bytes(archive["log_base64"], 2_000_000)).hexdigest()
        generation_match = (
            gen.get("edb_sha256") == archive.get("observed_edb_sha256")
            and gen.get("export_sha256") == primary_export
            and gen.get("solver_log_sha256") == primary_log
        )
    if not (direct_match or generation_match):
        raise ValueError("SUPPLEMENTAL_INPUT_SHA256_MISMATCH:sls-shell-source")
    for key in ("slab_flexure_inputs", "slab_serviceability_inputs", "beam_serviceability_inputs"):
        if not isinstance(packet.get(key), Mapping):
            raise ValueError("SUPPLEMENTAL_CONTENT_INVALID:sls-shell-source")
    return {**packet, "input_sha256": input_sha}


def normalize_supplemental_inputs(raw_inputs: Mapping[str, Any], *, input_sha: str, source: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Validate and canonicalize optional source packets before pipeline execution."""
    prepared: dict[str, dict[str, Any]] = {}
    if raw_inputs.get("drift_reference") is not None:
        prepared["drift-reference-source"] = _normalize_drift_reference(raw_inputs["drift_reference"], input_sha)
    if raw_inputs.get("drift_member") is not None:
        prepared["drift-member-source"] = _normalize_drift_member(raw_inputs["drift_member"], input_sha)
    if (raw_inputs.get("equivalent_static_tables") is not None
            or raw_inputs.get("equivalent_static_readback") is not None
            or raw_inputs.get("equivalent_static_export") is not None):
        if raw_inputs.get("equivalent_static_tables") is None:
            raise ValueError("SUPPLEMENTAL_STATIC_TABLES_REQUIRED:equivalent-static-source")
        prepared["equivalent-static-source"] = _normalize_equivalent_static(
            raw_inputs["equivalent_static_tables"],
            input_sha,
            archive=source.get("analysis_archive") or {},
            readback=raw_inputs.get("equivalent_static_readback"),
            export_bytes=raw_inputs.get("equivalent_static_export"),
        )
    if raw_inputs.get("floor_opening_plan") is not None:
        floor = _normalize_floor_opening(raw_inputs["floor_opening_plan"], input_sha)
        if floor.get("model_export_sha256"):
            archive = source.get("analysis_archive") or {}
            if (not archive.get("model_export_base64") or floor["model_export_sha256"] !=
                    sha256(_archive_bytes(archive["model_export_base64"], 2_000_000)).hexdigest()):
                raise ValueError("SUPPLEMENTAL_PRIMARY_GENERATION_MISMATCH:floor-opening-source")
        prepared["floor-opening-source"] = floor
    if raw_inputs.get("raft_contact_source") is not None:
        prepared["raft-contact-source"] = _normalize_raft_packet(
            "raft-contact-source", "tbdy.next.raft-contact-source.v1", raw_inputs["raft_contact_source"], input_sha,
        )
    if raw_inputs.get("raft_punching_source") is not None:
        prepared["raft-punching-source"] = _normalize_raft_packet(
            "raft-punching-source", "tbdy.next.raft-punching-source.v1", raw_inputs["raft_punching_source"], input_sha,
        )
    if raw_inputs.get("raft_column_source") is not None:
        prepared["raft-column-source"] = _normalize_raft_packet(
            "raft-column-source", "tbdy.next.raft-column-inventory.v1", raw_inputs["raft_column_source"], input_sha,
        )
    if raw_inputs.get("phase2_sls_shell_inputs") is not None:
        prepared["sls-shell-source"] = _normalize_sls_shell(
            raw_inputs["phase2_sls_shell_inputs"],
            input_sha,
            archive=source.get("analysis_archive") or {},
        )
    return {name: prepared[name] for name in SUPPLEMENTAL_CONTRACTS if name in prepared}


def record_supplemental_receipts(run: ReceiptRun, *, input_sha: str, source: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Record canonical inputs once, using the same graph validation as every other receipt."""
    prepared = getattr(run, "supplemental_inputs", None)
    if prepared is None:
        legacy = {key: getattr(run, name, None) for key, name in (
            ("drift_member", "drift_member_request"), ("equivalent_static_tables", "equivalent_static_tables"),
            ("equivalent_static_export", "equivalent_static_export"),
        )}
        prepared = normalize_supplemental_inputs(legacy, input_sha=input_sha, source=source)
    for stage, packet in prepared.items():
        run.record(stage, packet, input_sha256=input_sha)
    return prepared


def evaluate_foundation_sources(source, supplemental, input_sha):
    """Resolve the recorded foundation loads and geometry before the building makes its decision."""
    updated = {}
    contact_payload = supplemental.get("raft-contact-source")
    punching_payload = supplemental.get("raft-punching-source")
    raft_columns_payload = supplemental.get("raft-column-source")
    if contact_payload is not None:
        from .raft_contact import raft_contact

        updated["raft_contact"] = raft_contact(source, contact_payload, input_sha)
    if punching_payload is not None:
        from .raft_punching import raft_punching

        updated["raft_punching"] = raft_punching(source, punching_payload, input_sha)
    if raft_columns_payload is not None:
        from .raft_column_inventory import raft_column_inventory

        updated["raft_column_inventory"] = raft_column_inventory(
            source, raft_columns_payload, punching_payload, updated.get("raft_punching"), input_sha,
        )
    if supplemental.get("sls-shell-source") is not None:
        updated["sls_shell_inputs"] = supplemental["sls-shell-source"]
    return updated


def evaluate_supplemental_evidence(
    source: Mapping[str, Any],
    stages: Mapping[str, Any],
    evidence: Mapping[str, Any],
    supplemental: Mapping[str, Mapping[str, Any]],
    *,
    run: ReceiptRun,
    input_sha: str,
) -> dict[str, Any]:
    """Compute all derived and supplemental report quantities in pipeline owners before sealing."""
    updated = dict(evidence)
    screening = updated.get("r08_second_order")
    if screening and screening.get("execution_status") == "SOURCE_NUMERICAL_ONLY":
        from .story_pdelta import directional_beta_references

        updated["storey_theta_factors"] = directional_beta_references(screening)

    if "drift-reference-source" in supplemental:
        from ..verification.drift_report import compare_drift_reports

        ref_payload = supplemental["drift-reference-source"]
        updated["drift_report_comparison"] = compare_drift_reports({
            "schema": ref_payload["schema"],
            "documents": ref_payload["documents"],
        })
    elif getattr(run, "drift_reference_comparison", None) is not None:
        updated["drift_report_comparison"] = run.drift_reference_comparison

    axial = stages.get("column_axial") or {}
    plan = axial.get("combination_plan") or {}
    assigned = bool(
        plan.get("source") == "ASSIGNED_DESIGN"
        and (plan.get("design_assignment") or {}).get("groups", {}).get("ductile")
    )
    reconciliation = stages.get("analysis_setup_reconciliation") or {}
    floor_plan_payload = supplemental.get("floor-opening-source")
    member_drift_payload = supplemental.get("drift-member-source")
    eq_static_payload = supplemental.get("equivalent-static-source")

    physical_scope = updated.get("physical_story_scope")
    detail_requested = bool(
        member_drift_payload is not None
        or assigned
        or reconciliation.get("archived_analysis_order")
        or floor_plan_payload is not None
    )
    beam_design = (stages.get("building_design") or {}).get("beam_independent_design")

    if beam_design:
        from .beam_span_flexure import project_span_flexure

        beam_point = project_span_flexure(source, stages)
        if beam_point:
            updated["beam_span_flexure"] = beam_point
    if physical_scope:
        from .vertical_supports import vertical_support_paths

        updated["vertical_support_paths"] = vertical_support_paths(source.get("vs05_delta_source"), physical_scope)
    if detail_requested and (floor_plan_payload is not None or (source.get("vs06_b1_geometry_source") and physical_scope)):
        from .floor_openings import reviewed_floor_plan
        from .floor_projections import floor_projections

        opening, outline = reviewed_floor_plan(source, physical_scope, floor_plan_payload)
        updated["floor_opening_area"] = opening
        updated["floor_projections"] = floor_projections(outline, opening)
    if reconciliation.get("archived_analysis_order") and updated.get("seismic_project_profile"):
        from .equivalent_period import equivalent_periods

        periods = equivalent_periods(source, updated["seismic_project_profile"], reconciliation)
        if periods is not None:
            updated["equivalent_periods"] = periods
            current_export = None
            static_packet = None
            if eq_static_payload is not None:
                static_packet = eq_static_payload["packet"]
                if eq_static_payload.get("source_role") == "LINKED_STATIC_PERIOD_REFERENCE":
                    current_export = b64decode(eq_static_payload["export_base64"], validate=True)
                    updated["period_report_edition"] = {
                        "schema": "tbdy.next.static-period-reference.v1",
                        "source_role": "LINKED_STATIC_PERIOD_REFERENCE",
                        "current_native_readback": eq_static_payload["readback"],
                        "model_note": eq_static_payload.get("model_note"),
                    }
            from .equivalent_storey_forces import evaluate_modal_base_shear_scaling, project_storey_forces

            forces = project_storey_forces(
                source, updated, stages.get("r08_second_order"),
                current_export=current_export, packet=static_packet,
            )
            if forces is not None:
                updated["equivalent_storey_forces"] = forces
                scaling = evaluate_modal_base_shear_scaling(
                    source, updated, stages, forces, packet=static_packet,
                )
                if scaling is not None:
                    updated["modal_base_shear_scaling"] = scaling
    if eq_static_payload is not None and (
        updated.get("equivalent_storey_forces") is None or updated.get("modal_base_shear_scaling") is None
    ):
        from .equivalent_storey_forces import (
            evaluate_native_modal_base_shear_scaling,
            project_native_storey_forces,
        )

        static_packet = eq_static_payload["packet"]
        native_forces = updated.get("equivalent_storey_forces") or project_native_storey_forces(
            static_packet, weights=stages.get("r08_second_order"),
        )
        if native_forces is not None:
            updated["equivalent_storey_forces"] = native_forces
            native_scaling = updated.get("modal_base_shear_scaling") or evaluate_native_modal_base_shear_scaling(
                static_packet, native_forces,
            )
            if native_scaling is not None:
                updated["modal_base_shear_scaling"] = native_scaling
    if member_drift_payload is not None:
        from ..effective_drift_readiness import inspect_member_drift

        updated["project_member_drift"] = inspect_member_drift(
            source, member_drift_payload["request"], updated.get("vs06_physical_source_review"),
            updated.get("seismic_project_profile"), input_sha,
        )
    if assigned:
        from .column_live_gates import project_seismic_axial

        updated["project_seismic_axial"] = project_seismic_axial(
            source, axial, updated.get("column_pmm_expected_instances"),
        )
    if stages.get("building_design") is not None:
        updated["v01_v36_accounting"] = report_card_coverage(stages, updated, supplemental)
    return updated
