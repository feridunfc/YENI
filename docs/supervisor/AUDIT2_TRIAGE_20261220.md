# Triage of the second "ruthless" external audit · 2026-12-20

**Audit base:** `3bf3f90` (S0 governance commit). **Current baseline:** `51957bb`
(contains S1-A `c16f09d` and S1-B `5f96e12`). `git merge-base --is-ancestor 3bf3f90 HEAD`
= true: the audit inspected a **pre-repair** tree. Claims are classified below; nothing
is accepted without verification, and no stale claim may re-enter the record as open.

## 1. STALE — already repaired and verified at the current baseline

| Audit claim | Current fact | Evidence |
| --- | --- | --- |
| "Fail-open hâlâ açık (AUD-01), DEC17 iddiası yalan" | Fixed in `c16f09d`: `applicability_proven is True` required; empty/missing status HOLDs; partial rows filtered + HOLD, no `KeyError`; enshrined PASS test inverted; 2 negative tests added | `EV-S1-FAIL-CLOSED-AND-ATOMIC-RECEIPTS-20261220`; 2,052/2,052 then 2,055/2,055 offline PASS |
| "corner is None missing-input eklemiyor" | Fixed (AUD-09): `GRAVITY_PUNCHING_CORNER_STRESS_REQUIRED` at `support_disposition.py:147` | same evidence |
| "Interrupted receipt recovery testi yok" | `tests/test_receipt_atomic_write.py` exists: crash recovery, overwrite rejection, small-blob atomicity (3/3 PASS) | `5f96e12` |
| "Offline suite 2050" | 2,055 tests (5 added), OK skipped=1, `OFFLINE_SOFTWARE_REGRESSIONS=PASS` | `.receipts/s1b_offline_*.log` (private) |

The DEC17 claim was indeed false **at the audit base**; it is corrected with explicit
supersession in `WORKER_PLAN.json` (`correction_20261220`) — the audit's criticism was
valid historically and is already acted on.

## 2. VALID — confirmed or consistent with the record, already scheduled

| Claim | Sprint |
| --- | --- |
| P1-A: +0.00 five columns SWAY_PERMITTED k≈4.05, ~70× magnification; rebar cannot close it | S3 (read-only root-cause memo; no policy change without acceptance) |
| Two report engines re-derive numbers; single-report-owner violated | S6/S6a |
| Seal tied to HTML bytes (`_cell_html` field-name decimals) | S6/S6a |
| G2 append-only hash whitelist (16 digests) + embedded EDB hash | S1-serial (AUD-02), after AUD-03 |
| 7 `_digest` copies, two incompatible conventions | S1-serial (AUD-03) |
| No schema validation (204 schema strings, 12 validate*) | S6 prerequisite backlog (AUD-05) |
| Hard-coded project names block model independence | S6 (AUD-04) |
| Rule cards only column domain; slab/beam-SLS/wall/coupling/diaphragm/foundation missing | S2 (Drive TS500.pdf + example_calcs provenance) |
| 297 beam / 21 slab deflection + 4 crack exceedances | S4 |
| V33–V36 HOLD, HN PROJECT_DEFAULT unresolved, γ_E fail-closed half-state | S5 |
| Governance bloat, 3 ROADMAPs, untracked root recipe | S0 partially done (recipe archived with superseded header; root original preserved); ROADMAP consolidation = backlog B2 |
| No ruff/mypy/coverage, no test-layer tags, no model-independence fixture | Backlog B3 (CI grep gate arrives with S6) |

## 3. NEW — verified this session, added to backlog

- **B1 (ops safety):** `cli.py:184` `run_analysis=not args.no_run_analysis` (analysis runs
  by default on mutation commands) and `--allow-in-place` edits the active `.EDB` after a
  `.bak` backup. Verified in source. Changing defaults is a behavior change: needs its own
  scoped lane, negative tests and evidence before S5 live acquisition work. Until then,
  mutation commands are used only under explicit user authority with `--save-as`.
- **Capture surface fragmentation:** many distinct `capture_*` entry points confirmed
  (`analysis_sources`, `basis_probe`, `column_r10_live`, `etabs_geometry`, …). The claimed
  historical 3-argument `capture()` failure is not reproduced here; adapter consolidation
  is reviewed inside S6, not as a standalone refactor.
- **V32 nominal 1170 kN:** consistent with the sealed disclaimer (nominal pre-estimate,
  not as-built collector). Remains an S5 sizing input, not a proven deficiency.

## 4. Disposition

The audit's five action steps map onto the existing sprint plan (S1-serial, S6a, S3, S6);
no plan re-ordering is required. Its two headline defects (AUD-01, recovery test) are
closed at the current baseline with evidence. `formal_release` stays `NOT_READY`;
this triage adds no engineering acceptance.