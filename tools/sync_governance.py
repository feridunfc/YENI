"""Deterministic governance cross-file consistency checker and sync helper.

Verifies or atomically updates commit/evidence pins across:
  - docs/supervisor/WORKER_PLAN.json
  - docs/VERIFICATION_LEDGER.json
  - docs/ENGINEERING_GAPS.yaml
  - docs/CURRENT_STATE.md (<= 25,000 bytes)
and enforces canonical LF line endings on golden verification JSON assets.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

MAX_CURRENT_STATE_BYTES = 25_000
_SHA40_RE = re.compile(r"^[0-9a-f]{40}$")
_GOLDEN_LF_PATHS = (
    "src/tbdy_next/verification/data/RULE_CARDS.json",
    "src/tbdy_next/verification/data/SOURCE_MANIFEST.json",
)


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def check_governance(root: Path) -> list[str]:
    """Return a list of governance consistency violations (empty list = clean)."""
    errors: list[str] = []
    wp_path = root / "docs" / "supervisor" / "WORKER_PLAN.json"
    vl_path = root / "docs" / "VERIFICATION_LEDGER.json"
    eg_path = root / "docs" / "ENGINEERING_GAPS.yaml"
    cs_path = root / "docs" / "CURRENT_STATE.md"

    plan = json.loads(wp_path.read_text(encoding="utf-8"))
    ledger = json.loads(vl_path.read_text(encoding="utf-8"))
    gaps = json.loads(eg_path.read_text(encoding="utf-8"))
    cs_bytes = cs_path.read_bytes()

    base = str(plan.get("inspected_base") or "")
    ev_id = str(plan.get("evidence_id") or "")
    if not _SHA40_RE.match(base):
        errors.append(f"WORKER_PLAN_INVALID_INSPECTED_BASE:{base}")
    if not ev_id:
        errors.append("WORKER_PLAN_MISSING_EVIDENCE_ID")

    lc = ledger.get("local_checkpoint") or {}
    if lc.get("inspected_base_commit") != base:
        errors.append(f"LEDGER_LOCAL_CHECKPOINT_COMMIT_MISMATCH:{lc.get('inspected_base_commit')}!={base}")
    if lc.get("evidence_id") != ev_id:
        errors.append(f"LEDGER_LOCAL_CHECKPOINT_EVIDENCE_MISMATCH:{lc.get('evidence_id')}!={ev_id}")

    rec_ids = {r.get("id") for r in (ledger.get("records") or ()) if isinstance(r, dict)}
    if ev_id and ev_id not in rec_ids:
        errors.append(f"LEDGER_RECORD_MISSING:{ev_id}")

    if gaps.get("baseline_implementation_commit") != base:
        errors.append(f"GAPS_BASELINE_COMMIT_MISMATCH:{gaps.get('baseline_implementation_commit')}!={base}")

    if len(cs_bytes) > MAX_CURRENT_STATE_BYTES:
        errors.append(f"CURRENT_STATE_EXCEEDS_MAX_BYTES:{len(cs_bytes)}>{MAX_CURRENT_STATE_BYTES}")

    cs_text = cs_bytes.decode("utf-8")
    if base and base[:7] not in cs_text:
        errors.append(f"CURRENT_STATE_MISSING_BASE_PREFIX:{base[:7]}")
    if ev_id and ev_id not in cs_text:
        errors.append(f"CURRENT_STATE_MISSING_EVIDENCE_ID:{ev_id}")

    for rel in _GOLDEN_LF_PATHS:
        p = root / rel
        if p.is_file() and b"\r\n" in p.read_bytes():
            errors.append(f"GOLDEN_FILE_NOT_CANONICAL_LF:{rel}")

    return errors


def sync_commit_pins(root: Path, *, commit: str, evidence_id: str) -> None:
    """Update commit & evidence pins across WORKER_PLAN, VERIFICATION_LEDGER, and ENGINEERING_GAPS (LF)."""
    if not _SHA40_RE.match(commit):
        raise ValueError(f"INVALID_COMMIT_SHA40:{commit}")
    if not evidence_id or not evidence_id.strip():
        raise ValueError("EVIDENCE_ID_REQUIRED")

    wp_path = root / "docs" / "supervisor" / "WORKER_PLAN.json"
    vl_path = root / "docs" / "VERIFICATION_LEDGER.json"
    eg_path = root / "docs" / "ENGINEERING_GAPS.yaml"

    plan = json.loads(wp_path.read_text(encoding="utf-8"))
    ledger = json.loads(vl_path.read_text(encoding="utf-8"))
    gaps = json.loads(eg_path.read_text(encoding="utf-8"))

    plan["inspected_base"] = commit
    plan["evidence_id"] = evidence_id
    ledger["local_checkpoint"]["inspected_base_commit"] = commit
    ledger["local_checkpoint"]["evidence_id"] = evidence_id
    gaps["baseline_implementation_commit"] = commit

    wp_path.write_bytes((json.dumps(plan, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    vl_path.write_bytes((json.dumps(ledger, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    eg_path.write_bytes((json.dumps(gaps, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=_repo_root())
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--sync-commit", type=str, default=None)
    parser.add_argument("--evidence-id", type=str, default=None)
    args = parser.parse_args(argv)

    if args.sync_commit is not None:
        if not args.evidence_id:
            print("ERROR: --evidence-id is required with --sync-commit", file=sys.stderr)
            return 2
        sync_commit_pins(args.root, commit=args.sync_commit, evidence_id=args.evidence_id)

    if args.check or args.sync_commit is None:
        errors = check_governance(args.root)
        if errors:
            for err in errors:
                print(f"FAIL: {err}", file=sys.stderr)
            return 1
        print("GOVERNANCE_CHECK=PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
