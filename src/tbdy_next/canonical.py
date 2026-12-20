"""Single canonical hashing layer for JSON payloads (AUD-03, 2026-12-20).

Two byte conventions exist in sealed historical receipts and both must stay
verifiable forever; they are defined here once and nowhere else:

* ``canonical_bytes`` / ``digest`` — compact sorted JSON, UTF-8, no trailing
  newline, NaN/Inf rejected. This is the engineering result-seal convention
  (design_scenario, pipeline_snapshot, analysis_sources, r05_story_irregularity
  and every module that imports ``_digest`` from them). New code must use
  ``digest``.
* ``legacy_newline_bytes`` / ``legacy_newline_digest`` — the identical
  serialization plus one trailing ``"\n"``. Frozen for the receipt/scope
  families whose stored digests are recomputed on replay:
  ``receipts.canonical_bytes``, ``physical_story_scope``,
  ``vs05_d4_source_authority``, ``compiled_dag``, ``earthquake_combinations``,
  ``source_control_bundle`` and ``wall_geometry``. Never start a new seal
  family on this convention and never rewrite historical receipts to the
  canonical convention.

The two conventions differ only by the trailing newline. A payload hashed
under one convention must never be verified with the other; cross-convention
comparison is a defect, not a tolerance.
"""
from __future__ import annotations

from hashlib import sha256
import json
from typing import Any


def canonical_bytes(value: Any) -> bytes:
    """Canonical engineering-seal serialization: no trailing newline."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def digest(value: Any) -> str:
    """Canonical SHA-256 hex digest of a JSON-serializable payload."""
    return sha256(canonical_bytes(value)).hexdigest()


def legacy_newline_bytes(value: Any, *, allow_nan: bool = False) -> bytes:
    """Frozen historical serialization with one trailing newline.

    ``allow_nan`` exists only to preserve the exact historical behavior of
    ``receipts.canonical_bytes``, which predates the NaN rejection rule; all
    other legacy callers use the default (NaN/Inf rejected).
    """
    return (json.dumps(value, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":"), allow_nan=allow_nan) + "\n").encode("utf-8")


def legacy_newline_digest(value: Any) -> str:
    """Frozen historical SHA-256 hex digest (trailing-newline convention)."""
    return sha256(legacy_newline_bytes(value)).hexdigest()
