# Worker handoff — 21 December 2026 (S6-early slices 3-5a delivered)

**Resume here in a new chat.** Single active-task authority:
[`docs/supervisor/WORKER_PLAN.json`](../supervisor/WORKER_PLAN.json) —
`active_task = PHASE2-FULL-BUILDING-ACQUISITION`, `formal_release = NOT_READY`,
`inspected_base = cedfd53` (slice-5a content),
`evidence_id = EV-S6E5A-CAPTURE-REPORT-ROLES-20261221`.
Checkpoint: [`docs/CURRENT_STATE.md`](../CURRENT_STATE.md).
Sprint order: [`docs/supervisor/SPRINT_PLAN_20261220.md`](../supervisor/SPRINT_PLAN_20261220.md).
Previous handoff (2026-12-20 method/resources detail):
[`WORKER_HANDOFF_20261220.md`](WORKER_HANDOFF_20261220.md) — superseded by this file.

## 1. Start order (every new session)

1. Read root `AGENTS.md`, then `docs/CURRENT_STATE.md`, then `WORKER_PLAN.json`.
2. Verify ground truth: `git status --short --branch`, `git rev-parse HEAD`,
   `git --no-pager diff --stat`. HEAD alone does not identify a dirty tree.
   Expected: `baseline/local_import` = `origin/baseline/local_import` = `a45db85`
   (or newer; `WORKER_PLAN.json` `inspected_base` is the authority), tracked tree
   clean; untracked `.idea/`, `.qoderignore`, root master-handoff recipe (archived
   copy under `docs/archive/`), one junk-named shell artifact — preserve all.
3. Read only active GAP entries in `docs/ENGINEERING_GAPS.yaml` + their ledger IDs.
4. Continue within existing authorization; do not re-ask for granted authority.

## 2. What landed 2026-12-21 (all pushed and remote-verified)

| Lane | Commit | Evidence |
| --- | --- | --- |
| S6-early slice 3: capture-side R08 + VS04/VS06 receipt-chain case roles (10 files) | `1573ce4` | EV-S6E3-CAPTURE-ROLE-CHAIN-20261221 |
| S6-early slice 4: C29 reference identities + EDB seals → `c29_calibration.py` | `b22eff5` | EV-S6E4-C29-CALIBRATION-20261221 |
| S6-early slice 5a: capture/report-side case roles (7 files) | `cedfd53` | EV-S6E5A-CAPTURE-REPORT-ROLES-20261221 |

Slice 3 wired `story_second_order` (capture-bundle + mass-source + scope),
`spectrum_reconstruction`, `diaphragm_linkage`, `base_shear_screening`,
`r05_story_irregularity`, `effective_drift_readiness`, `story_delta`,
`story_slot_ledger`, `story_physical_source`, `soft_story_b2` through
`tbdy_next/case_roles.py`. Mode A byte-identical (10 frozen digests pinned in
`tests/test_case_roles.py`); Mode B second model (SPEC_X/SPEC_Y/LIVE_P + full
declaration, resealed) reproduces identical arithmetic; missing/invalid
declarations HOLD before arithmetic; `story_slot_ledger` primary_direction now
role-based (not case-name last char); dead r05 `CASE_DIRECTION` removed;
`basis_probe`/`story_second_order_capture` confirmed already role-independent.

Slice 4 centralized the original-building C29 reference-fixture calibration
(stack 225/142/64, joints 934/40/6/25, connected-beam IDs, hoop offsets) and the
`g2_contract` embedded EDB/reference seals into `tbdy_next/c29_calibration.py`;
`c29_joint_detail`/`g2_contract` read it (hoop constants re-exported for
`test_faz3_beams_coupling_g6`). Neither kernel is G2-fingerprinted → no replay
protocol triggered; sealed G2/C29/GAP-011/012 digests preserved.

Offline suite at HEAD: **2,120/2,120 PASS** (skipped=1: G2 replay gate),
`OFFLINE_SOFTWARE_REGRESSIONS=PASS`. 2026-12-20 history (S0, S1 complete,
S6 slices 1-2, S3 Q probes, S8 docx v0, audit triages): see CURRENT_STATE §5.

## 3. Invariants (do not break)

- **`tbdy_next/canonical.py`** is the only hashing layer: `digest()` (no newline,
  new code) + frozen `legacy_newline_digest()` (historical seals). Never change
  either byte convention; never add local `_digest`/`_bytes`/`_canonical`
  (CI drift gate `tests/test_canonical_digest.py`).
- **G2**: exactly one `FRAME_REPLAY_SHA256` in `engineering/g2_contract.py`. On
  any change to the 17 fingerprinted files: run `tools/verify_g2_frame.py`, prove
  bit-for-bit numerical reproduction, REPLACE the constant, record evidence.
  Never append a whitelist. Real replay in CI: `$env:YENI_G2_REPLAY='1'` (~310 s).
- **`tbdy_next/case_roles.py`** (leaf): Mode A reference-family template constant
  + strict Mode B `case_roles` declarations. Wired: story_pdelta,
  normative_checks, cli/etabs_model_actions/basis_linkage/analysis_sources/
  next_capture/diaphragm_probe defaults (slice 2) + the 10 slice-3 files. Drift
  gate forbids bare `"RSX"/"RSY"/"LC_LL"` in all wired files — extend as slices land.
- **`tbdy_next/c29_calibration.py`** (leaf): single declaration site for the C29
  reference fixture (identities + archive seals). C29 is a frozen REFERENCE
  FIXTURE like kompakt_b, not a generic profile; foreign models correctly yield
  NOT_APPLICABLE_OUTSIDE_C29_STACK. Drift gate `tests/test_c29_calibration.py`
  forbids bare C29/EDB literals in `c29_joint_detail.py`/`g2_contract.py`.
- **Byte-compatibility discipline**: before wiring any owner, freeze its current
  output digest in a test (`DEFAULT_RESULT_SHA256` / `SLICE3_MODE_A_SHA256`
  pattern); template paths stay byte-identical so sealed replays/report hashes
  survive.
- Fail-closed everywhere: missing/invalid evidence → explicit HOLD, never silent
  defaults.

## 4. Next lanes (sprint plan order)

1. **S6 slice 5a DELIVERED (`cedfd53`)**: 7 capture/report-side files wired
   (live_etabs, engineering/live_column, phase2_supplemental_capture,
   engineering/phase2_supplemental_binder, drift_site, archived_source_bridge,
   engineer_summary_report) via resolver/template; Mode A byte-identical, Mode B
   report projection + fail-closed; drift gate extended.
   **S6 slice 5b NEXT**: remaining 7 files — deep historical/reference-bound
   validators (live_source_pipeline, r04_offline_evidence,
   engineering/transition_design_trace, engineering/wall_interface_transfer) +
   threaded kernels needing case_roles plumbed through call chains
   (vs05_d4_source_authority, vs06_drift_scenario, engineering/column_mat_support);
   then second real EDB end-to-end (Stage 3 gate). **Second models NOW AVAILABLE**
   (user-confirmed + verified 2026-12-21) at `G:\Drive'ım\ETEX\00_ETABS_MODELLER\`:
   `A-BLOK_E226_R1.EDB` (4.36 MB), `B-BLOK_E226_R1.EDB` (2.88 MB), `A-B Ortak Temel
   Rapor_R226_R1.EDB` (1.5 MB). Recommend **A-BLOK_E226_R1** as the second
   *unrelated* fixture (different building/naming → Mode B). **User staged local
   copies 2026-12-21 in `c:\tmp\`** (SHA-256 verified identical to Drive):
   `A-BLOK_E226_R1.EDB` = `39f363c4cfe81ffe012c9b045eaf9bcdd7f28cce23dc8cc75576826b000bfdef`,
   `B-BLOK_E226_R1.EDB` = `616d007d76b830f464f0b8b8ba046735220fd9362f682eda53c3f5d1702ca9fc`;
   the ortak-temel model was NOT staged. Capture needs the model opened +
   analyzed by the user in ETABS (read-only authority; rediscover PID; no
   analysis run / mutation / save without explicit user action). CI grep-gate
   widening. (`TBDY_ENGINE/proje_guncel_kod/` is source code, not a model.)
   `config/model_profiles/` + `config/combo_books/` files land WITH their
   consumers (extend `candidate_model_contracts`/`analysis_setup`; no dead skeleton).
2. **S2 rule cards** (parallel): k1 interpolation (AUD-06), TS 500 §11.2.2 one-way
   thickness 1-vs-2 continuous supports (AUD-07), crack-width + SLS divisors
   (AUD-08). Sources: Drive `TS500.pdf` + `example_calcs/`; independent arithmetic
   must not import production arithmetic.
3. **S3 landing path** (P1-A basement sway): live Q computed (+0.00 PREVENTED both
   directions 0.0471/0.0403; upper storeys PERMITTED) but NOT a classification.
   Path: capture fix (`live_model_basename` safe-copy `.EDB` vs config `.$et`
   mismatch) → owner extension (per-storey Q stage, S2 rule card gated) → fresh
   sealed replay → report; S5 wall-qualification coupling applies. Generation
   identity differs ~1.6% from the 12/18 sealed capture — reconcile, never patch.
4. **S4** SLS root cause (297 beam + 21 slab deflection + 4 crack exceedances),
   **S5** closure inputs (H_N, R03 modifiers, A2/A3 +4.50/+14.50, B3, wall 0/320,
   `analysis_generation_proven`), **S6a** single-report-owner + seal/HTML
   decoupling, **S7** Stage-4 independent verification + foundations + release
   decision, **S8** Word slices after S6a.

## 5. Execution method (user standing instructions — keep exactly)

- **Minimum token, no quality loss**: supervisor session does scope/verification/
  git/evidence; workers draft via `alibaba-qwen-worker` MCP (`qwen_chat`;
  deepseek-v4.1-flash for boilerplate, deepseek-v4-pro-0813 / qwen4-max for logic
  review). Workers never touch git/ETABS/receipts; supervisor reviews and applies
  every output.
- **Batch discipline**: independent reads/searches/commands in one call;
  line-ranged reads; focused tests during iteration; ONE full offline run per
  sprint gate.
- **Single authority + single pipeline**: WORKER_PLAN.json only; all report
  numbers via `EnginePipelineRunner` stages → sealed receipts → projection.
  `.receipts` probes are investigation-only, never product entry points. No
  second solver, no report-side math.
- **Evidence discipline**: append ledger ID with exact commands, environment,
  manifest + diff hashes on dirty trees, private log paths; update CURRENT_STATE
  + plan + GAPS `inspected_base` together (governance drift test enforces);
  commit code on `work/<scope>`, ff-integrate to baseline, normal push, verify
  `git ls-remote`. Run multi-step git sequences in ONE `;`-chained shell command —
  separate tool commands can race.
- Communicate with the user in **Turkish**; product UI/calculations/new technical
  docs in **English**. `YENI_P0` strictly read-only. Never commit `.receipts`,
  `.env`, private EDB/PDF/SQLite, credentials, `.venv`, IDE settings.

## 6. Resources

- **Interpreter**: `.\.venv\Scripts\python.exe` (Python 3.12.10, editable
  checkout, verified 2026-12-21). Bare `python` may be a Store stub. Focused
  tests need `$env:PYTHONPATH='tests'`. Worker MCP `alibaba-qwen-worker`
  operational (verified 2026-12-21; default resolves to qwen4-max).
- **Commands**: full gate `python -B tools/test_offline.py` (~13 min; includes
  `git diff --check HEAD` whitespace gate); wheel gate
  `python -B tools/test_installed_wheel.py <wheel-dir>`; G2 replay
  `python -B tools/verify_g2_frame.py --output .receipts\<name>.json` (~320 s).
  Long runs: redirect to `.receipts\*.log` + exit file; poll the exit file,
  beware stale exit files from prior attempts.
- **Drive (private, never commit contents)**: `G:\Drive'ım\TBDY_ENGINE` —
  verified present 2026-12-21: `example_reports/` (26 files, incl.
  `sway1.docx` = S3 method reference), `example_calcs/` (**17** Excel oracles:
  12 numbered + Egilme_Kesme, Düzensizlik Kontrolleri, Pier Egilme, Eşdeğer Deprem
  Yükü v6.xlsm, KUSATILMISLIK_HESABI_B_BLOK.xlsm), `TS500.pdf`, `TSE 498 Kasım
  1997.pdf`, `Yapisal_Tasarim_Raporu_v2_Kapsamli.docx` (S8 template), `Bina
  Hesap.xlsx`, `combos.xlsx`, `CSI API ETABS v1.pdf/.chm`, `ETEX_ORNEK_RAPOR.pdf`,
  `tbdy_outline.txt`, `RECIPES/`. **`proje_guncel_kod/` is a reference SOURCE-CODE
  bundle** (`TBDY_COLUMN_R1_A40_c179d400.bundle` + `_SOURCE_.zip`, 1505 entries,
  **no `.edb/.e2k`**) — NOT a ready second ETABS model. Extract docx/xlsx via
  stdlib zipfile+XML; `python-docx` 1.2.0 installed (optional `docx-report`
  group); no other new dependency without explicit approval.
- **ETEX (private, never commit contents)**: `G:\Drive'ım\ETEX` (sibling of
  TBDY_ENGINE, verified 2026-12-21) — `00_ETABS_MODELLER/` (A-BLOK_E226_R1.EDB,
  B-BLOK_E226_R1.EDB, A-B Ortak Temel Rapor_R226_R1.EDB; Stage-3 second-model
  candidates), `01_RAPOR/A_BLOK/A_BLOK_HESAP_RAPORU.docx` (37 MB) +
  `01_RAPOR/B_BLOK/B_BLOK_HESAP_RAPORU.docx` (36 MB) = ETEX-authored professional
  calculation reports for those exact models → **Stage-4 independent oracle +
  S8 report scope/format benchmark**. `02_DOKUMANLAR/` (MD3-SRF-001/002/003.EDB,
  older). Extract docx via stdlib zipfile+XML (large files; probe read-only).
  Other reference EDBs under `G:\Drive'ım\etabs\` (not qualified fixtures).
- **GitHub**: `feridunfc/YENI`, integration branch `baseline/local_import`
  (= default / origin/HEAD). Normal push only; verify remote ref after push;
  report pending publication explicitly. No force-push/reset/clean/`git add .`;
  select files explicitly.
- **Live ETABS**: rediscover PID each session (`Get-Process ETABS`); PID 29364
  re-confirmed 2026-12-21, title `B-BLOK_Revised`, UltimateC v23.2.0, **read-only
  authority**.
  Units kN/m/C (code 6) authorized on connection; restore + verify any temporary
  selection; restoration failure blocks capture. No analysis run / model mutation
  / save without explicit user action or authority. If the terminal cannot see
  ETABS, do not invent a COM route.
- **Local private evidence**: `.receipts/` (runs, probes, logs); machine/account
  details in ignored `.receipts/handoff/LOCAL_RESOURCES_20261119.md`. Missing
  private evidence = report unavailable, never infer from a hash.
- **Key runs**: `RUN-8a7cb91b` (Rev1-Rebar controlled replay), `RUN-04175a5b`
  (parent capture, `analysis_generation_proven=false`), `RUN-0ff0b29d` (kompakt_b
  regression fixture), `RUN-0c81a238` (Rev1 superstructure). G2 frozen reference:
  `g2_frame_examples.json` (`FRAME_REFERENCE_SHA256` pinned).

## 7. Open engineering queue (unchanged by software repairs)

P1-A basement sway basis (5 columns k≈4.05) · P1-B 297+21+4 SLS exceedances ·
P1-C R03/HN/A2-A3/B3/wall full-qualified 0/320 · P2 V33–V36 explicit HOLD ·
`analysis_generation_proven=false` · Stage 3 model independence · Stage 4
independent verification. **`formal_release` stays NOT_READY** until S7; software
integrity repairs are not engineering acceptance.