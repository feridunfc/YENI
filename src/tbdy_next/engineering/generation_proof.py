"""Single-session read-only analysis-generation proof verifier (fail-closed).

Validates that an ETABS session remained locked in kN·m·°C with unchanged
on-disk model SHA-256, restored display selection, and every required load
case reporting ``Analyze.GetCaseStatus() == 4`` (Finished). Does NOT assert
normative compliance or engineering release approval.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
import re
from typing import Any

from ..canonical import digest

SCHEMA = "tbdy.next.analysis-generation-proof.v1"
CASE_STATUS_FINISHED = 4
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _valid_sha256(value: Any) -> bool:
    return isinstance(value, str) and bool(_SHA256_RE.match(value))


def verify_analysis_generation_proof(
    evidence: Mapping[str, Any],
    *,
    required_cases: Sequence[str],
) -> dict[str, Any]:
    """Verify single-session ETABS analysis-generation proof from read-only evidence."""
    if not isinstance(evidence, Mapping):
        raise TypeError("evidence must be a mapping")
    reasons: list[str] = []

    if evidence.get("model_locked_before") is not True or evidence.get("model_locked_after") is not True:
        reasons.append("MODEL_NOT_LOCKED")
    units = evidence.get("units")
    if not (type(units) is int and units == 6):
        reasons.append("UNITS_NOT_KN_M_C")
    if evidence.get("same_session_capture") is not True:
        reasons.append("SAME_SESSION_UNPROVEN")
    if evidence.get("selection_restored") is not True:
        reasons.append("SELECTION_NOT_RESTORED")

    sha_before = evidence.get("model_sha_before")
    sha_after = evidence.get("model_sha_after")
    if not (_valid_sha256(sha_before) and _valid_sha256(sha_after) and sha_before == sha_after):
        reasons.append("MODEL_FILE_SHA_MISSING_OR_CHANGED")
        verified_sha: str | None = None
    else:
        verified_sha = sha_before

    case_statuses = evidence.get("case_statuses")
    if (
        not isinstance(required_cases, Sequence)
        or isinstance(required_cases, (str, bytes))
        or not required_cases
        or any(not isinstance(c, str) or not c.strip() for c in required_cases)
    ):
        reasons.append("REQUIRED_CASES_INVALID")
        req_sorted: list[str] = []
    else:
        req_sorted = sorted({str(c) for c in required_cases})

    verified_count = 0
    if not isinstance(case_statuses, Mapping):
        reasons.append("CASE_STATUSES_MISSING")
    else:
        for name in req_sorted:
            val = case_statuses.get(name)
            if type(val) is int and val == CASE_STATUS_FINISHED:
                verified_count += 1
            else:
                safe_val = val if (type(val) is int or val is None) else str(type(val).__name__)
                reasons.append(f"CASE_NOT_FINISHED:{name}:{safe_val}")

    proven = not reasons
    payload: dict[str, Any] = {
        "schema": SCHEMA,
        "status": "SINGLE_SESSION_GENERATION_PROVEN" if proven else "GENERATION_UNPROVEN",
        "analysis_generation_proven": proven,
        "reasons": reasons,
        "model_file_sha256": verified_sha,
        "required_cases": req_sorted,
        "verified_case_count": verified_count,
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }
    payload["proof_sha256"] = digest(payload)
    return payload
