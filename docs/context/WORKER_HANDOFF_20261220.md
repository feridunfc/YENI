# Worker handoff — 20 December 2026 (S1 complete + S6-early slices 1-2)

> **Superseded for new-chat resume by [`WORKER_HANDOFF_20261221.md`](WORKER_HANDOFF_20261221.md)**
> (S6-early slices 3-4 delivered 2026-12-21). Kept as the historical checkpoint;
> the current authority is always `WORKER_PLAN.json`.

**Resume here in a new chat.** Single active-task authority:
[`docs/supervisor/WORKER_PLAN.json`](../supervisor/WORKER_PLAN.json) —
`active_task = PHASE2-FULL-BUILDING-ACQUISITION`, `formal_release = NOT_READY`,
`inspected_base = b22eff5` (S6-early slice 4 content),
`evidence_id = EV-S6E4-C29-CALIBRATION-20261221`.
Checkpoint: [`docs/CURRENT_STATE.md`](../CURRENT_STATE.md).
Sprint order: [`docs/supervisor/SPRINT_PLAN_20261220.md`](../supervisor/SPRINT_PLAN_20261220.md).

## 1. Start order (every new session)

1. Read root `AGENTS.md`, then `docs/CURRENT_STATE.md`, then `WORKER_PLAN.json`.
2. Verify ground truth: `git status --short --branch`, `git rev-parse HEAD`,
   `git --no-pager diff --stat`. HEAD alone does not identify a dirty tree.
   Expected: `baseline/local_import` = `origin/baseline/local_import` at the current
   governance HEAD (slice-4 content `b22eff5`; verify against `WORKER_PLAN.json`
   `inspected_base`, which is the authority), tracked tree clean; untracked `.idea/`,
   `.qoderignore`, root master-handoff recipe
   (archived copy under `docs/archive/`), one junk-named shell artifact — preserve all.
3. Read only active GAP entries in `docs/ENGINEERING_GAPS.yaml` + their ledger IDs.
4. Continue within existing authorization; do not re-ask for granted authority.

## 2. What landed today (2026-12-20, all pushed and remote-verified)

| Lane | Commit | Evidence |
| --- | --- | --- |
| S0 audit triage + sprint plan | `3bf3f90` | EV-AUDIT-TRIAGE-AND-SPRINT-PLAN-20261220 |
| S1-A/B fail-closed (AUD-01/09) + atomic receipts (AUD-10) | `c16f09d`/`5f96e12` | EV-S1-FAIL-CLOSED-AND-ATOMIC-RECEIPTS-20261220 |
| S1-serial AUD-03 single canonical digest layer | `3349062` | EV-S1C-CANONICAL-DIGEST-20261220 |
| S1-serial AUD-02 G2 single replay digest (whitelist removed) | `6e54bcb` | EV-S1D-G2-SINGLE-DIGEST-20261220 |
| S6-early slice 1 case-role resolver + story_pdelta wiring | `6ab0a9f` | EV-S6E-CASE-ROLE-RESOLUTION-20261220 |
| S6-early slice 2 normative gate + centralized defaults | `c971383`+`8aebcb7` | EV-S6E2-NORMATIVE-GATE-AND-DEFAULTS-20261220 |
| S6-early slice 3 capture-side R08 + VS04/VS06 receipt-chain roles | `1573ce4` | EV-S6E3-CAPTURE-ROLE-CHAIN-20261221 |
| S6-early slice 4 C29 reference identities + EDB seals centralized | `b22eff5` | EV-S6E4-C29-CALIBRATION-20261221 |
| S3 live read-only Q probes (investigation only, NOT a classification) | `c96bebd`/`d40632c` | EV-S3-LIVE-READONLY-PROBE / EV-S3-Q-COMPUTED-LIVE-20261220 |
| S8 Word projection v0 (python-docx approved, optional group) | `ec36ccc` | EV-S8-DOCX-PROJECTION-V0-20261220 |

Offline suite at HEAD: **2,114/2,114 PASS** (skipped=1; G2 replay gate).
Also today: second external audit triaged (stale pre-repair base; EV-AUDIT2-TRIAGE-20261220).

## 3. New invariants (do not break)

- **`tbdy_next/canonical.py`** is the only hashing layer: `digest()` (no newline,
  canonical for new code) + frozen `legacy_newline_digest()` (historical seals).
  Never change either byte convention; never add a local `_digest`/`_bytes`/`_canonical`
  (CI drift gate in `tests/test_canonical_digest.py`).
- **G2**: exactly one `FRAME_REPLAY_SHA256` in `g2_contract.py`. On any change to the
  17 fingerprinted files: run `tools/verify_g2_frame.py`, prove bit-for-bit numerical
  reproduction, REPLACE the constant, record evidence. Never append a whitelist.
  Real replay in CI: `$env:YENI_G2_REPLAY='1'` (~310 s, skipped by default).
- **`tbdy_next/case_roles.py`** (leaf): Mode A reference-family template constant +
  strict Mode B `case_roles` declarations; wired kernels: `story_pdelta`,
  `normative_checks._valid_case`; defaults centralized in cli/etabs_model_actions/
  basis_linkage/analysis_sources/next_capture/diaphragm_probe. Drift gate forbids bare
  `"RSX"/"RSY"/"LC_LL"` literals in the 8 wired files — extend the gate as slices land.
- **Byte-compatibility discipline**: before wiring any owner, freeze its current output
  digest in a test (pattern: `DEFAULT_RESULT_SHA256` in `tests/test_case_roles.py`);
  template paths must stay byte-identical so sealed replays/report hashes survive.
- Fail-closed everywhere: missing/invalid evidence → explicit HOLD, never silent defaults.

## 4. Next lanes (sprint plan order)

1. **S6 slice 3 DELIVERED (`1573ce4`)**: capture-side `story_second_order` + deep VS04/VS06
   receipt chain (spectrum_reconstruction, diaphragm_linkage, r05, effective_drift_readiness,
   base_shear_screening) + VS05/VS06 helpers (story_delta, story_slot_ledger,
   story_physical_source, soft_story_b2) wired through the resolver; Mode A byte-identical
   (10 frozen digests), Mode B identical arithmetic, fail-closed; drift gate covers 10 files.
   `basis_probe`/`story_second_order_capture` confirmed already role-independent.
   **S6 slice 4 DELIVERED (`b22eff5`)**: C29 reference-fixture identities + `g2_contract`
   embedded EDB/reference seals centralized in `tbdy_next/c29_calibration.py` (leaf declaration
   site); `c29_joint_detail`/`g2_contract` read it; Mode A byte-identical (neither kernel
   G2-fingerprinted); drift gate forbids bare C29/EDB literals. C29 is a frozen reference
   fixture (like kompakt_b), not a generic profile.
   **Next (S6 slice 5+)**: remaining capture/report-side RSX/RSY/LC_LL literals
   (archived_source_bridge, drift_site, engineer_summary_report, live_etabs, live_source_pipeline,
   phase2_supplemental_capture, r04_offline_evidence, vs05_d4_source_authority, vs06_drift_scenario,
   engineering/column_mat_support, live_column, phase2_supplemental_binder, transition_design_trace,
   wall_interface_transfer); second real EDB end-to-end; CI grep-gate widening.
   `config/model_profiles/` + `config/combo_books/` files land WITH their consumers (extend existing
   `candidate_model_contracts`/`analysis_setup` machinery; no dead skeleton).
2. **S2 rule cards** (parallel): k1 interpolation (AUD-06), TS 500 §11.2.2 one-way
   thickness 1-vs-2 continuous supports (AUD-07), crack-width + SLS divisors (AUD-08).
   Sources: Drive `TS500.pdf` + `example_calcs/`; independent arithmetic must not import
   production arithmetic.
3. **S3 landing path** (P1-A basement sway): live Q computed (+0.00 PREVENTED both
   directions 0.0471/0.0403; upper storeys PERMITTED) but NOT a classification yet.
   Path: capture fix (`live_model_basename` safe-copy `.EDB` vs config `.$et` mismatch)
   → owner extension (per-storey Q stage, S2 rule card gated) → fresh sealed replay →
   report; S5 wall qualification coupling applies. Generation identity differs ~1.6%
   from the 12/18 sealed capture — reconcile, never patch.
4. **S4** SLS root cause (297 beam + 21 slab deflection + 4 crack exceedances),
   **S5** closure inputs (H_N, R03 modifiers, A2/A3 +4.50/+14.50, B3, wall 0/320,
   `analysis_generation_proven`), **S6a** single-report-owner + seal/HTML decoupling,
   **S7** Stage-4 independent verification + foundations + release decision,
   **S8** Word slices after S6a (section→stage mapping, table population).

## 5. Execution method (user standing instructions — keep exactly)

- **Minimum token, no quality loss**: supervisor session does scope/verification/git/
  evidence; workers draft via `alibaba-qwen-worker` MCP (`qwen_chat`; deepseek-v4.1-flash
  for boilerplate, deepseek-v4-pro-0813 / qwen4-max for logic review). Workers never touch
  git/ETABS/receipts; supervisor reviews and applies every output.
- **Batch discipline**: independent reads/searches/commands in one call; line-ranged
  reads; focused tests during iteration; ONE full offline run per sprint gate.
- **Single authority + single pipeline**: WORKER_PLAN.json only; all report numbers via
  `EnginePipelineRunner` stages → sealed receipts → projection. `.receipts` probes are
  investigation-only, never product entry points. No second solver, no report-side math.
- **Evidence discipline**: append ledger ID with exact commands, environment, manifest +
  diff hashes on dirty trees, private log paths; update CURRENT_STATE + plan + GAPS
  `inspected_base` together (governance drift test enforces); commit code on
  `work/<scope>`, ff-integrate to baseline, normal push, verify `git ls-remote`.
- Communicate with the user in **Turkish**; product UI/calculations/new technical docs in
  **English**. `YENI_P0` strictly read-only. Never commit `.receipts`, `.env`, private
  EDB/PDF/SQLite, credentials, `.venv`, IDE settings.

## 6. Resources

- **Interpreter**: `.\.venv\Scripts\python.exe` (Python 3.12.10, editable checkout).
  Bare `python` may be a Store stub. Focused tests need `$env:PYTHONPATH='tests'`.
- **Commands**: full gate `python -B tools/test_offline.py` (~7-10 min; includes
  `git diff --check HEAD` whitespace gate — clean trailing whitespace before running);
  wheel gate `python -B tools/test_installed_wheel.py <wheel-dir>`; G2 replay
  `python -B tools/verify_g2_frame.py --output .receipts\<name>.json` (~320 s).
  Long runs: redirect to `.receipts\*_stdout/stderr.log` + exit file; the tool may
  proceed-while-running — poll the exit file, beware stale exit files from prior attempts.
- **Drive (private, never commit contents)**: `G:\Drive'ım\TBDY_ENGINE` —
  `example_reports/` (26), `example_calcs/` (18 Excel oracles), `TS500.pdf`, `sway1.docx`
  (S3 method reference), `Yapisal_Tasarim_Raporu_v2_Kapsamli.docx` (S8 template),
  `proje_guncel_kod/` (second-model candidate). Extract docx/xlsx via stdlib zipfile+XML;
  `python-docx` 1.2.0 installed (optional `docx-report` group); no other new dependency
  without explicit approval.
- **GitHub**: `feridunfc/YENI`, integration branch `baseline/local_import` (= default /
  origin/HEAD). Normal push only; verify remote ref after push; report pending publication
  explicitly. No force-push/reset/clean/`git add .`; select files explicitly.
- **Live ETABS**: rediscover PID each session (`Get-Process ETABS`); last observed PID
  29364, `B-BLOK_Revised_Rev1`, v23.2.0, **read-only authority**. Units kN/m/C (code 6)
  authorized on connection; restore + verify any temporary selection; restoration failure
  blocks capture. No analysis run / model mutation / save without explicit user action or
  authority. If the terminal cannot see ETABS, do not invent a COM route.
- **Local private evidence**: `.receipts/` (runs, probes, logs); machine/account details in
  ignored `.receipts/handoff/LOCAL_RESOURCES_20261119.md`. Missing private evidence =
  report unavailable, never infer from a hash.
- **Key runs**: `RUN-8a7cb91b` (Rev1-Rebar controlled replay), `RUN-04175a5b` (parent
  capture, `analysis_generation_proven=false`), `RUN-0ff0b29d` (kompakt_b regression
  fixture), `RUN-0c81a238` (Rev1 superstructure). G2 frozen reference:
  `g2_frame_examples.json` (`FRAME_REFERENCE_SHA256` pinned).

## 7. Open engineering queue (unchanged by today's software repairs)

P1-A basement sway basis (5 columns k≈4.05) · P1-B 297+21+4 SLS exceedances ·
P1-C R03/HN/A2-A3/B3/wall full-qualified 0/320 · P2 V33–V36 explicit HOLD ·
`analysis_generation_proven=false` · Stage 3 model independence · Stage 4 independent
verification. **`formal_release` stays NOT_READY** until S7; software integrity repairs
are not engineering acceptance.
