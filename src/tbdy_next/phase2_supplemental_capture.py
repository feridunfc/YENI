"""Phase 2 supplemental ETABS capture.

Extends the existing read-only ETABS gateway to capture the remaining
Phase 2 supplemental tables in one session cryptographically bound to the
parent capture.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping as MappingABC, Sequence
from pathlib import Path
from typing import Any, Mapping

from .engineering.analysis_archive import _archive_bytes
from .etabs_source_gateway_windows import (
    DisplaySelectionRestoreError,
    SourceError,
    capture,
    model_file,
    seal,
    selected_combinations,
    set_combinations,
    verify,
)
from .frame_force_capture import capture_frame_forces

EQUIVALENT_STATIC_CASES = ("LC_EQX", "LC_EQY", "RSX", "RSY")
EQUIVALENT_STATIC_TABLES = (
    "Base Reactions",
    "Story Forces",
    "Load Case Definitions - Response Spectrum",
)
BEAM_SLS_COMBINATIONS = ("Grav_Service", "LC_DL", "LC_SDL", "LC_WDL", "LC_LL")
SHELL_COMBINATIONS = ("Grav_Service", "Grav_Ult")
SHELL_CASES = ("LC_DL", "LC_SDL", "LC_WDL", "LC_LL")
SHELL_DIAPHRAGM_RAFT_TABLES = (
    "Slab Property Definitions",
    "Floor Object Connectivity",
    "Area Assignments - Springs",
    "Element Forces - Area Shells",
    "Joint Displacements",
    "Joint Reactions",
    "Element Joint Forces - Areas",
    "Diaphragm Definitions",
    "Area Assignments - Diaphragms",
    "Joint Assignments - Diaphragms",
    "Section Cut Forces - Analysis",
)
BEAM_SLS_SCHEMA = "tbdy.next.phase2-beam-sls-forces.v1"
SHELL_RAFT_SCHEMA = "tbdy.next.phase2-shell-diaphragm-raft.v1"
MANIFEST_SCHEMA = "tbdy.next.phase2-supplemental-manifest.v1"

_SHA256_HEX_LENGTH = 64


def _is_sha256(value: Any) -> bool:
    if not isinstance(value, str) or len(value) != _SHA256_HEX_LENGTH:
        return False
    return all(ch in "0123456789abcdefABCDEF" for ch in value)


def _sha256_hexdigest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _live_edb_sha256(sap: Any) -> str:
    try:
        return _sha256_hexdigest(Path(model_file(sap)).read_bytes())
    except OSError as exc:
        raise SourceError("LIVE_MODEL_FILE_UNREADABLE") from exc


def _with_combinations(
    db: Any,
    target_combos: Sequence[str],
    action: Callable[[], Any],
) -> Any:
    """Run an action with a temporary response-combination display selection."""
    target = tuple(target_combos)
    before = selected_combinations(db)
    changed = set(before) != set(target)
    try:
        if changed:
            set_combinations(db, target)
            if set(selected_combinations(db)) != set(target):
                raise SourceError("COMBINATION_DISPLAY_SELECTION_NOT_CONFIRMED")
        return action()
    finally:
        if changed:
            set_combinations(db, before)
            if set(selected_combinations(db)) != set(before):
                raise DisplaySelectionRestoreError(
                    "COMBINATION_DISPLAY_RESTORE_FAILED"
                )


def generation_from_archive(analysis_archive: Mapping[str, Any]) -> dict[str, str]:
    """Derive the model generation hashes from the parent analysis archive."""
    try:
        observed_edb = analysis_archive["observed_edb_sha256"]
        export_b64 = analysis_archive["model_export_base64"]
        log_b64 = analysis_archive["log_base64"]
    except (KeyError, TypeError) as exc:
        raise SourceError("ARCHIVE_GENERATION_INCOMPLETE") from exc

    if not _is_sha256(observed_edb):
        raise SourceError("ARCHIVE_GENERATION_INCOMPLETE")

    try:
        export_bytes = _archive_bytes(export_b64, 5_000_000)
        log_bytes = _archive_bytes(log_b64, 2_000_000)
    except Exception as exc:
        raise SourceError("ARCHIVE_GENERATION_INCOMPLETE") from exc

    if not isinstance(export_bytes, (bytes, bytearray)) or not export_bytes:
        raise SourceError("ARCHIVE_GENERATION_INCOMPLETE")
    if not isinstance(log_bytes, (bytes, bytearray)) or not log_bytes:
        raise SourceError("ARCHIVE_GENERATION_INCOMPLETE")

    return {
        "edb_sha256": str(observed_edb).lower(),
        "export_sha256": _sha256_hexdigest(bytes(export_bytes)),
        "solver_log_sha256": _sha256_hexdigest(bytes(log_bytes)),
    }


def extract_beam_ids(parent_payload: Mapping[str, Any]) -> tuple[str, ...]:
    """Extract unique beam member names from the parent geometry capture."""
    try:
        rows = parent_payload["geometry_capture"]["tables"]["BEAM_CONNECTIVITY"]["rows"]
    except (KeyError, TypeError) as exc:
        raise SourceError("PARENT_BEAM_CONNECTIVITY_MISSING") from exc

    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)):
        raise SourceError("PARENT_BEAM_CONNECTIVITY_MISSING")

    beam_ids: set[str] = set()
    for row in rows:
        if not isinstance(row, MappingABC):
            continue
        unique_name = row.get("UniqueName")
        if unique_name is None:
            continue
        name = str(unique_name).strip()
        if name:
            beam_ids.add(name)

    if not beam_ids:
        raise SourceError("PARENT_BEAM_CONNECTIVITY_MISSING")
    return tuple(sorted(beam_ids))


def _catalog_names(raw: Any) -> list[str]:
    """Extract a name list from an ETABS GetNameList(0, []) result."""
    if not isinstance(raw, (tuple, list)) or len(raw) < 3:
        raise SourceError("ETABS_NAME_LIST_MALFORMED")

    names = raw[1]
    ret = raw[2]
    if ret != 0:
        raise SourceError("ETABS_NAME_LIST_FAILED")
    if not isinstance(names, (tuple, list)):
        raise SourceError("ETABS_NAME_LIST_MALFORMED")

    return [str(name) for name in names if str(name)]


def _sealed_sha256(packet: Mapping[str, Any]) -> str:
    """Return the packet digest, preferring the gateway payload_sha256 digest."""
    for key in ("payload_sha256", "sha256"):
        sealed_digest = packet.get(key)
        if _is_sha256(sealed_digest):
            return str(sealed_digest).lower()

    canonical = json.dumps(
        packet,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    return _sha256_hexdigest(canonical)


def _row_count(info: Any) -> int:
    if isinstance(info, MappingABC):
        row_count = info.get("row_count")
        if isinstance(row_count, int) and row_count >= 0:
            return row_count
        rows = info.get("rows")
        if isinstance(rows, Sequence) and not isinstance(rows, (str, bytes)):
            return len(rows)
    if isinstance(info, Sequence) and not isinstance(info, (str, bytes)):
        return len(info)
    return 0


def _status(info: Any) -> str:
    if isinstance(info, MappingABC):
        status = info.get("status")
        if isinstance(status, str) and status:
            return status
        if info.get("error") is not None:
            return "error"
    if info is None:
        return "missing"
    return "captured"


def _summarize_capture(
    capture_payload: Mapping[str, Any],
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    summary: dict[str, dict[str, Any]] = {}
    not_found: list[str] = []

    tables = capture_payload.get("table_reads")
    if not isinstance(tables, MappingABC):
        tables = capture_payload.get("tables")
    if isinstance(tables, MappingABC):
        for name, info in tables.items():
            summary[str(name)] = {
                "status": _status(info),
                "row_count": _row_count(info),
            }

    raw_not_found = capture_payload.get("table_queries_not_found")
    if isinstance(raw_not_found, Sequence) and not isinstance(raw_not_found, (str, bytes)):
        not_found = [str(name) for name in raw_not_found if str(name)]

    return summary, not_found


def capture_phase2_supplemental_bundle(
    sap: Any,
    parent_payload: Mapping[str, Any],
    parent_input_sha256: str,
    analysis_archive: Mapping[str, Any],
    *,
    max_rows: int = 2_000_000,
    capture_fn: Any = capture,
    frame_force_fn: Any = capture_frame_forces,
) -> dict[str, dict[str, Any]]:
    """Capture all Phase 2 supplemental artifacts in one read-only session."""
    if sap.GetModelIsLocked() is not True:
        raise SourceError("MODEL_NOT_LOCKED")
    if sap.GetPresentUnits() != 6:
        raise SourceError("ETABS_UNITS_NOT_KN_M_C")

    generation = generation_from_archive(analysis_archive)

    if _live_edb_sha256(sap) != generation["edb_sha256"]:
        raise SourceError("LIVE_MODEL_SHA256_MISMATCH")

    defined_cases = _catalog_names(sap.LoadCases.GetNameList(0, []))
    defined_combos = _catalog_names(sap.RespCombo.GetNameList(0, []))

    eq_cases = tuple(c for c in defined_cases if c in EQUIVALENT_STATIC_CASES)
    if "LC_EQX" not in eq_cases or "LC_EQY" not in eq_cases:
        raise SourceError("EQUIVALENT_STATIC_CASES_MISSING")

    sls_combos = tuple(c for c in defined_combos if c in BEAM_SLS_COMBINATIONS)
    sls_cases = tuple(c for c in defined_cases if c in BEAM_SLS_COMBINATIONS)
    if "Grav_Service" not in sls_combos:
        raise SourceError("GRAV_SERVICE_COMBINATION_MISSING")

    shell_combos = tuple(c for c in defined_combos if c in SHELL_COMBINATIONS)
    if "Grav_Service" not in shell_combos or "Grav_Ult" not in shell_combos:
        raise SourceError("SHELL_COMBINATIONS_MISSING")

    shell_cases = tuple(c for c in defined_cases if c in SHELL_CASES)

    eq_capture = _with_combinations(
        sap.DatabaseTables,
        (),
        lambda: capture_fn(
            sap,
            action="capture",
            exact=EQUIVALENT_STATIC_TABLES,
            cases=eq_cases,
            max_rows=max_rows,
        ),
    )
    eq_packet = seal(
        {
            "generation": generation,
            "solved_cases": list(eq_cases),
            "combinations_restored": True,
            "capture": eq_capture,
        }
    )

    beam_ids = extract_beam_ids(parent_payload)
    beam_sls_raw = frame_force_fn(
        sap,
        members=beam_ids,
        combinations=sls_combos,
        cases=sls_cases,
    )
    beam_sls_packet = seal(
        {
            "schema": BEAM_SLS_SCHEMA,
            "parent_input_sha256": parent_input_sha256,
            "model_sha256": generation["edb_sha256"],
            "generation": generation,
            "requested_combinations": list(sls_combos),
            "requested_cases": list(sls_cases),
            "beam_count": len(beam_ids),
            "force_source": beam_sls_raw,
        }
    )

    shell_capture = _with_combinations(
        sap.DatabaseTables,
        shell_combos,
        lambda: capture_fn(
            sap,
            action="capture",
            exact=SHELL_DIAPHRAGM_RAFT_TABLES,
            cases=shell_cases,
            max_rows=max_rows,
        ),
    )
    shell_packet = seal(
        {
            "schema": SHELL_RAFT_SCHEMA,
            "parent_input_sha256": parent_input_sha256,
            "model_sha256": generation["edb_sha256"],
            "generation": generation,
            "combinations": list(shell_combos),
            "cases": list(shell_cases),
            "tables": shell_capture,
        }
    )

    if sap.GetPresentUnits() != 6:
        raise SourceError("ETABS_UNITS_NOT_KN_M_C")
    if _live_edb_sha256(sap) != generation["edb_sha256"]:
        raise SourceError("LIVE_MODEL_SHA256_CHANGED")

    eq_summary, eq_not_found = _summarize_capture(eq_capture)
    shell_summary, shell_not_found = _summarize_capture(shell_capture)

    table_summary = {**eq_summary, **shell_summary}
    table_queries_not_found = sorted(set(eq_not_found + shell_not_found))

    manifest = seal(
        {
            "schema": MANIFEST_SCHEMA,
            "parent_input_sha256": parent_input_sha256,
            "generation": generation,
            "equivalent_static_sha256": _sealed_sha256(eq_packet),
            "beam_sls_sha256": _sealed_sha256(beam_sls_packet),
            "shell_diaphragm_raft_sha256": _sealed_sha256(shell_packet),
            "table_summary": table_summary,
            "table_queries_not_found": table_queries_not_found,
            "engineering_release": "NOT_READY",
        }
    )

    return {
        "equivalent_static_tables": eq_packet,
        "beam_sls_forces": beam_sls_packet,
        "shell_diaphragm_raft": shell_packet,
        "manifest": manifest,
    }
