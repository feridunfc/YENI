# Work order — AUD-01 fail-open repair and audit reconciliation (delegated worker lane)

**Issued:** 2026-12-20 · **Authority:** [`WORKER_PLAN.json`](WORKER_PLAN.json) remains the single
active-task authority (`active_task = PHASE2-FULL-BUILDING-ACQUISITION`). This order is a scoped
sub-lane under that task; it does not change the active task or any GAP status.

**Intended executor:** a delegated worker model (free-tier lane). Read the root `AGENTS.md`
first, then `docs/CURRENT_STATE.md`, then this order. Communicate with the user in Turkish;
keep code, tests and new technical documentation in English.

## Base and branch

- Verified base: `baseline/local_import` at `0c46baf0191e9a28644f61430a0c2aa2c02349f4`
  (synced with origin; tracked tree clean). Re-verify with `git status --short --branch`,
  `git rev-parse HEAD`, `git diff --stat` before starting; if HEAD moved, reconcile, never roll back.
- Create `work/aud01-fail-closed` from the current baseline. Select files explicitly for
  commits. No `git add .`, no reset/clean, no force-push.
- Untracked items to preserve: `.idea/`, `.qoderignore`,
  `YENI_MASTER_HANDOFF_ENGINEERING_RECIPE_2026-11-14.md`,
  `docs/supervisor/AUDIT_20261220_CODE_ARCHITECTURE.md` (the audit this order acts on;
  include the audit file itself in the scoped commit so a clone can recover it).

## Task 1 (P0) — Close the AUD-01 fail-open defect

Source of finding: `docs/supervisor/AUDIT_20261220_CODE_ARCHITECTURE.md` §2 AUD-01.
Reproduce each behavior in-process before editing.

Owner: `src/tbdy_next/engineering/support_disposition.py::support_dispositions`
(lines ~173-186) and `_joint_dependencies` (line ~33).

Required behavior changes:

1. Any `NOT_APPLICABLE*` detail status holds unless `detail.get("applicability_proven") is True`
   (a missing key is NOT proven).
2. An empty detail (`{}`) or a detail without a recognized status is unresolved → HOLD,
   never `SATISFIED_IN_SCOPE`.
3. Missing joint/beam populations for a non-`NOT_APPLICABLE` status remain unresolved → HOLD.
4. Validate required keys (`column_id`, etc.) before reading; a partial detail dictionary
   must produce an explicit HOLD with a named missing-field reason, not `KeyError`.

Test changes (same commit):

- Invert `tests/test_c29_fail_closed.py` lines ~157-163: `{}` and key-absent detail must
  expect HOLD, not PASS. Add the missing-key and `KeyError`-repro cases from the audit table
  as negative tests. Keep all existing genuine-pass and genuine-fail fixtures unchanged.
- Also cover AUD-09 (`support_disposition.py:132`): `corner is None` must add a missing-input
  entry, so a support with no reported corner stress cannot be `SATISFIED_IN_SCOPE`.

Acceptance: the four audit inputs return HOLD (or named HOLD reasons); the full offline
suite passes: `.\.venv\Scripts\python.exe -B tools/test_offline.py` (2,050+ tests). Record
exact command, interpreter path, base HEAD and a tested-file manifest (dirty-tree rule).

## Task 2 — Reconcile the audit with the record (context-only, no engineering claim)

- `WORKER_PLAN.json` `DEC17-STATE-RECONCILIATION.result` currently claims the C29 fail-open
  defect was fixed. After Task 1 lands with evidence, append a correction note referencing
  the new evidence ID; do not rewrite history entries.
- Append one new verification ID to `docs/VERIFICATION_LEDGER.json`
  (suggested: `EV-AUD01-FAIL-CLOSED-REPAIR-<YYYYMMDD>`), linking the audit file, the repair
  commit, test counts and limits. Keep GAP IDs stable; no GAP status change without
  supervisor acceptance.
- Update `docs/CURRENT_STATE.md` checkpoint: AUD-01 closed with evidence; remaining audit
  findings AUD-02…AUD-11 stay OPEN and listed as the next queue (AUD-02 G2 hash whitelist,
  AUD-03 dual digest, AUD-04 hard-coded project names block Stage 3).

## Boundaries

- No live ETABS attachment, no analysis run, no model mutation, no receipt replay.
- Do not touch `g2_contract.py`, digest helpers, or report engines in this lane
  (separate orders; AUD-02/AUD-03 changes invalidate seals and need their own evidence).
- `YENI_P0` and other repositories are read-only references.
- Implemented ≠ accepted: report the repair as delivered-with-evidence; supervisor review
  closes the finding. Formal release stays `NOT_READY`.

## Report back

Deliver: branch + commit hashes, exact test command and counts, new evidence ID, changed
paths, and any deviation from this order. Integrate to `baseline/local_import` and push
only after review, per the standing 2026-11-19 instruction; verify the remote ref and
report pending publication explicitly if access is unavailable.