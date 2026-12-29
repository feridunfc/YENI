# Worker handoff — 29 December 2026 (Post-Slice 1 V07/V08 & Report Invariants)

**Resume here in a new chat.** Single active-task authority:
[`docs/supervisor/WORKER_PLAN.json`](../supervisor/WORKER_PLAN.json) —
`active_task = PHASE2-FULL-BUILDING-ACQUISITION`, `formal_release = NOT_READY`,
`formal_compliance = NOT_PROVEN`, `inspected_base = c8dbd6a` (Slice 1 implementation),
`evidence_id = EV-SLICE1-READERS-V08-G2-CLEAN-20261229`.
Checkpoint: [`docs/CURRENT_STATE.md`](../CURRENT_STATE.md).
Ledger: [`docs/VERIFICATION_LEDGER.json`](../VERIFICATION_LEDGER.json) (`298` records).
Supersedes [`WORKER_HANDOFF_20261221.md`](WORKER_HANDOFF_20261221.md).

---

## 1. Start order (every new session)

1. Read `YENI/AGENTS.md` → `YENI/docs/CURRENT_STATE.md` → `YENI/docs/context/WORKER_HANDOFF_20261226.md` → `YENI/docs/supervisor/WORKER_PLAN.json`.
2. Inspect ground truth in the child repo `YENI/` (NOT the parent folder):
   - `git -C YENI status --short --branch`
   - `git -C YENI rev-parse HEAD`
   - `git -C YENI diff --stat`
   Expected branch: `baseline/local_import` tracking `origin/baseline/local_import` (`f4934f4` before this docs-only handoff merge).
3. Preserve the 4 local untracked items (do NOT delete or `git add`):
   - `.idea/`
   - `.qoderignore`
   - `YENI_MASTER_HANDOFF_ENGINEERING_RECIPE_2026-11-14.md`
   - the stray activation-named file in repo root
4. Read only the 6 `PARTIAL` GAP entries in `docs/ENGINEERING_GAPS.yaml` (`GAP-006`, `GAP-009`, `GAP-011`, `GAP-012`, `GAP-015`, `GAP-018`).
5. State current task, verified boundary, and next concrete step, then continue within the user's authorization.

---

## 2. Product vision & "Blood Panel" diagnostic audit architecture

- **Target product scope:** A full, model-independent **TBDY 2018 (DD-2, DGT) + TS 500** calculation and reporting engine for **cast-in-place RC frame and wall-frame buildings**.
  - Out of scope: precast, steel design, DD-1/DD-3/DD-4, and ŞGDT.
- **Diagnostic "Blood Panel" analogy (core UX & engineering rule):**
  Think of the pre-flight audit (`audit-model` / `audit_tbdy_model_by_coefficients` / `audit_tbdy_model_preflight`) like a physician ordering a standardized **blood panel** (glucose, triglycerides, hemoglobin, bilirubin, ALT/AST) before issuing a diagnosis and treatment plan:

  | Blood Panel Biomarker | TBDY-2018 Model Check | Owner / Current State |
  | --- | --- | --- |
  | Patient ID / Lab Lock | `units == 6` (`kN-m-C`), `model_locked`, `analysis_generation_proven`, no `Compression Only` linear uplift (`MAT_COMPRESSION_ONLY_LINEAR_UPLIFT`) | `model_audit_gate.py::_check_lock_units_generation` + `generation_proof.py` |
  | Stiffness Profile (CRP/ESR) | Cracked section modifiers (Table 4.2: col `0.70`, beam `0.35`, wall `0.50/0.25`, slab `0.25`; basement wall exception requires justification) | `_check_cracked_section_modifiers` + `_audit_area_modifiers` |
  | Modal Mass (Hemoglobin) | Cumulative `SumUX >= 0.95` and `SumUY >= 0.95` (`[0.0, 1.0]`) | `_check_modal_mass_participation` |
  | DD-2 Spectrum (Glucose) | `U1`/`U2` axes, non-degenerate curve shape (`max > 0.05`, `span >= 1e-3`, `SDS` check), accidental ecc `>= 0.05`, base-shear `beta` recorded | `_check_spectrum_axis_and_scaling` / `_check_generic_spectrum` |
  | Load Combinations (Lipids) | Gravity `1.4G+1.6Q`, exact `100/30` orthogonal ratio, major coeff `1.0` or declared `D`, 4-sign envelope (`++`,`+-`,`-+`,`--`), `Ez = (2/3) SDS` (`1%` tol) | `analysis_setup.py::audit_seismic_100_30_combinations` + `_check_generic_combinations` |
  | Mass Source (ALT/AST) | `dead_factor == 1.0`, `live_factor >= n` (e.g. `0.3`), weight excludes live load | `_check_generic_mass_source` |
  | Story Topology (Vitals) | Non-empty unique stories, positive heights, exactly 1 base story | `_check_story_and_basement_topology` |

- **Fail-closed gate contract (`strict_preflight=True` default in `project_runner.py` & `cli.py`):**
  - Any out-of-range biomarker (`FAIL`) → `REJECTED_MODEL_DEFECT` (blocks calculation & report generation).
  - Any unmeasured biomarker (`HOLD`) → `HOLD_MISSING_INPUT` (blocks calculation & report generation).
  - Only when all 7 checks return `PASS` → `QUALIFIED_FOR_CALCULATION` → engine produces the sealed full TBDY-2018 HTML/JSON/Word (`.docx`) report.
  - Even with `QUALIFIED_FOR_CALCULATION`, `formal_compliance = NOT_PROVEN` and `engineering_release = NOT_READY` until formal Stage-4 acceptance and engineer sign-off.

---

## 3. Verified state & recent milestones (Dec 20–26, 2026)

- **Code baseline commit:** `c8dbd6ab7c70d5f26c0665776b38cfb9bf0049b0` (branched from `86ad78998208fa44c1017f84bebe12b229f790f1`)
- **Offline regression (`tools/test_offline.py`):** **`2,557/2,557` Python (`354.434 s`, `skipped=2`) + `12/12` CJS + Golden `44` (`36/4/4`) PASS**
- **Clean isolated wheel gate (`sha256=928e3d0a7d90fd210ec7b09ae8b87a26343664121f69a0c554c5301f0074e9ce`):** **`817/817` PASS (`skipped=3`, `141.447 s`)**
- **Governance:** `GOVERNANCE_CHECK=PASS`, `tests.test_governance_reconciliation` `5/5 PASS`
- **Immutable S8 `.docx` template SHA-256:** `18889FBBD558A55CFB576DA9C1B7D1E430E8E04F0899FEF614B4AFD8A0C16B0E`
- **G2 17-file fingerprint:** `0/17` touched in Faz 6–10C
- **Project literals in added `src/tbdy_next` lines:** `0`

| Phase | Commit | Key Delivered Scope |
| --- | --- | --- |
| S0–S8 (Dec 20–23) | various | Fail-closed AUD-01/09/10, TS500 rule cards, case-role resolver, C29 centralization, Mode A/B profiles & combo books, `model_audit_gate.py`, `preflight_capture.py`, `generation_proof.py`, `reporting.py` modularization, S8 `.docx` projection, dual Mode B live E2E |
| VS1–VS6 (Dec 26) | `a90a6ae`..`ae60bef` | `GAP-012` dynamic beam `fck`/`k1` & native fallback; `GAP-015` 2D oblique pier polygons & multi-grade concrete; `GAP-009` story sway index (`φ/Q`); `GAP-006` 4/5/6-dec display half-ULP cut census & rect faces; `GAP-011` C29 scoping & mat continuation; `GAP-018` spectral demand simultaneity triage policy |
| Faz 6–9 (Dec 26) | `a8685c8`..`cf08ccc` | Clean wheel gate (VS1–VS6), rebar-only closures, `engineer_summary_global.py`, `storey_compression` half-ULP parity, `init-signoff` CLI, `web.py` release-gate/signoff APIs, post-VS1–VS7 cross-val on Mode A, model-independent mat contact (`V34`) & punching (`V35/V36`) |
| Faz 10A (Dec 26) | `6f7074b` | P0 security & fail-closed hardening: `release_gate.py` `G1–G7` invariants & allowlist enums, `PASS`+reasons banned, `ecc<5%`/`β` FAIL, mandatory area mods, `strict_preflight=True` default, `MAT_COMPRESSION_ONLY_LINEAR_UPLIFT` hold, `web.py` loopback Host/Origin allowlist, silent `except` logging |
| Faz 10B (Dec 26) | `d95c845` | P0/P1 engineering correctness: Wood–Armer two-face slab flexure (`P0-B`), dynamic `fck` in beams & coupling beams (`P0-A/P1-D/P1-1`), Eq. (4.37) `beta_II > 1.0` when `θ_II > limit` (`P0-D`), TS 500 `gamma_c >= 1.50` / `gamma_s >= 1.15` floor (`P1-2`), pier `Ve >= Vd` floor & `|V3|>vr` HOLD (`P1-4`), explicit diaphragm `D > 1.0` (`P1-5`), `floor_with_partition=(360,480)` & `min_rho` escalation (`P1-B/P1-C`), duplicate `K1` removed, dynamic header lookup + `coverage_pct`/`rebar_basis` (`F-02/F-10`) |
| Faz 10C (Dec 26) | `68c6dd4` | Strict `100/30` + major scale (`1.0`/`D`) + 4-sign + `Ez=(2/3)SDS` checks; `combination_rows` capture; spectrum curve-shape check; `audit_tbdy_model_by_coefficients` (`GENERIC_TBDY2018_COEFFICIENT_V1`); 5 red-team attacks (`RT-1..RT-5`) all `REJECTED_MODEL_DEFECT`; office-named generic model `7/7 PASS`; stdlib-only `wall_oracle_reconciliation.py` + read-only local oracle check (both `ORACLE_DISCREPANCY_DOCUMENTED`: constant `21.47%` `Vr` delta traced to `Ø12/200` vs `Ø10/200` web horizontal steel; `Ve` delta due to `βv=1.5` & `Mp/Md` vs `βv=1.0` raw `Vd`; axial diffs median `8.68%`/`3.09%`, max `34.42%`/`11.63%`) |
| Faz 11 (Dec 26) | `2346240` | Live blood-panel biomarkers, `preflight_diagnostics.py`, `audit-model --mode coefficient|auto`, `project_runner.py` fallback, `F-11` literal cleanup |
| Faz 12 (Dec 26) | `4d626ef` | `column_shear_audit.py` (`P1-3`), `F-06` core protection unification, coupling-beam `Asd`, `story_sway_index` key fix, slab-steel SCWB/V22 HOLDs, Faz 10–12 Blood Panel & Gates UI parity |
| Faz 13 (Dec 26) | `f15c141` | Compound pier `UNSUPPORTED_COMPOUND_PIER_GEOMETRY`, clear-face `strong_wall` offset, `βv` sensitivity audit, `P1-E` J-end forces, TS 500 §8.3 edge/corner punching, Wood–Armer mat flexure `As`, closure dashboard UI |
| Faz 14A (Dec 26) | `4460c64` | Wall `ORACLE_STEEL_MISMATCH` & dual `βv`, `V33` `JointReact FZ` equilibrium, detached HMAC-SHA256 sign-off (`F-07`), zero-literal Stage-4 synthetic oracle suite (`8/8` tests) |
| Faz 14B (Dec 27) | `44e1e82` | Official PDF normative fixes: TBDY §7.6.8.2 Eq. (7.20) `OR` / Eq. (7.21) / Eq. (7.22), TS 500 Table 13.3 `(480, 240)`, §4.3.2.4 + §§4.3.4.5–4.3.4.6 overturning, Table 4.3 `n=0.30/0.60/0.80`, zero-literal Table C synthetic oracles (`6/6` tests) |
| Faz 15 (Dec 27) | `3b6014c` | Stage-3 unrelated office E2E: `derive_generic_runtime_profile()`, `coefficient`/`auto` unmatched fallback, `--occupancy-class` CLI, unmocked `audit-model` → `run-project` → `build_complete_report` (`5/5` tests) |
| Faz 16 (Dec 27) | `33ec9b2` | Capture gaps only: optional `Joint Assignments - Restraints`, direct `V33 JointReact FZ` extractor (Winkler mat separation, zero HOLD relaxation), `audit_basement_restraint_evidence()` (`5/5` tests) |
| Faz 17 (Dec 27) | `d627b36` | Stage-4 sign-off CLI (`sign-signoff` via env/file secret), oracle closure gate (`evaluate_stage4_signoff_readiness`), `E0–E4` evidence audit (`5/5` tests) |
| Faz 18 (Dec 27) | `f76e71a` | Same-basis wall oracle (`reconcile-wall-oracle` CLI, `ORACLE_INPUT_MISMATCH` fail-closed gate, Faz 6–8 archived, local E4 receipt locked with no steel equalization, `5/5` tests) |
| Faz 19 (Dec 27) | `4794081` | Single-model live restraints (`129`), reactions (`23,842`), float64 column precision (`129/129`, `0` err) & HOLD histogram (`NO_FAIL_RELAXATION`, `5/5` tests) |
| VS-A (Dec 27) | `1fc209c` | Slab FE corner singularity fail-closed HOLD (`54` ULS, `63` defl, `144` crack; `G7` HOLD blockers, `5/5` tests) |
| VS-B / VS-P (Dec 27) | `bac6ad5` | Exact KPI/Blood Panel/coupling-beam diagnostics (`V26` `61/61`, `failed_columns_breakdown`, gravity `Ve>>Vd`), `project_basis.py` hints + `GET/POST /api/project-basis` + `deskProjectBasisCard` UI (`6/6` tests) |
| VS-D (Dec 27) | `bec6d5e` | Collinear slab rectangle simplification (`103→10` non-rect), TBDY Table 3.2/3.3 fixes, `--project-basis` CLI/runner wiring, Ch. 4 `clear_length_reason_breakdown` & Ch. 6 `slab_thickness_reason_categories` (`5/5` tests) |
| VS-E / VS-C (Dec 27) | `99ae0dd` | Exact TBDY 2018 Table 4.2 `basement_wall` (`0.80/0.50 & 0.50`), `MASS_SOURCE_SELF_MASS_DOUBLE_COUNT`, `γE` (§4.8.4.1), 2-stage basement modal `%95` (§4.8.5), `±5%` separation, `P-Delta/βII` conflict (`5/5` tests); live VS-C (`RUN-dc86dcf4`, `area_ok=True(7)`, `G4` `HOLD→PASS`, `held_gates=[]`, `64/64` rect pier cuts) & Faz 20 coeff audit receipt (`f57b78e1…22d4`) |

---

## 4. Open GAPs (`12 CLOSED`, `6 PARTIAL`)

Closed (12): `GAP-001..005`, `GAP-007`, `GAP-008`, `GAP-010`, `GAP-013`, `GAP-014`, `GAP-016`, `GAP-017`.

Open / `PARTIAL` (6):

1. **`GAP-006` (P0) — Same-cut mesh, offsets and physical faces:** horizontal capture face steps and reinforcement continuity across remaining meshed/rotated columns.
2. **`GAP-009` (P0) — Global and local second-order effects:** two-axis coupled wall-frame critical-load method / direct second-order demand path for wall-coupled columns, effective stiffness/creep/varying-axial applicability, and basement `+0.00` sway policy (`k=4.05` columns).
3. **`GAP-011` (P0) — Reinforcement selection and detailing:** TBDY §7.3.4.1 mat continuation failures, wall-coupled column detailing, special anchorages, edge/corner/seismic punching & mat flexural `As`, and engineer sign-off.
4. **`GAP-012` (P0) — Beam capacity and end topology:** remaining held beams, V29/V30 SLS closures, coupling-beam diagonal reinforcement sizing (`Asd = Ve / (2 fyd sinγ)`), and full Phase 2 re-acceptance.
5. **`GAP-015` (P1) — Wall/pier factor and wall design:** §3.3.1.1(a) enclosure / grouping / eccentricity, opening-adjacent panels, L/U/T compound pier disposition, `strong_wall` station checks, `Ve` (`βv`/`Mp/Md`) oracle reconciliation, and as-built reinforcement verification.
6. **`GAP-018` (P0) — Spectral design demands and simultaneity:** remaining 138/4,824 scalar residual controls and explicit qualified simultaneity policy for SCWB/alpha/PMM bounds.

---

## 5. Forward sprint roadmap (Faz 11 → Faz 14)

### Faz 11 — Complete "Blood Panel" Live Diagnostic Capture & Generic Pipeline Wiring
- Capture the remaining biomarkers live from ETABS: spectrum curve points (`T, Sa`), mass source (`dead_factor`, `live_factor`, weight excludes live), area assignment-level modifier overrides, mat `NONLINEAROPT3` / linear uplift detection, `%` vs ratio modal normalization, and coupling-beam `0.15` role.
- Expose a clean CLI/HTML/JSON "lab-panel" diagnostic view (`audit-model --mode coefficient`) showing each biomarker's measured value, TBDY reference range, status (`PASS`/`HOLD`/`FAIL`), and remediation hint.
- Wire `audit_tbdy_model_by_coefficients` into `project_runner.py` when no named profile matches (strict fail-closed default).
- Clean remaining non-calibration model/member literals in `src/tbdy_next` (`F-11`).

### Faz 12 — Superstructure HOLDs & Core Hardening (`GAP-006`, `GAP-009`, `GAP-012`, `GAP-018`, `P0-4/P0-5/P1-3`, `F-06`)
- **SCWB & joint shear (`V22`):** require effective slab reinforcement or explicit HOLD before marking `"sağlayan"` / `proven` (**preserve SCWB design `Mr` with `fcd/fyd`** — do NOT apply `1.25·fyk` or `1.4·Mr`).
- **Rotated column capacity shear (`P1-3`):** emit explicit `HOLD` instead of `None` for non-axis-aligned columns; document/reconcile `1.4·Mr` basis under TBDY §7.3.7.
- **Core protection unification (`F-06`):** enforce axial caps & `e_min` inside the capacity core so direct callers cannot bypass `column_gates.py`.
- Close remaining `GAP-006` meshed/rotated column cuts, `GAP-009` basement sway-index policy, `GAP-012` coupling-beam diagonal reinforcement `Asd = Ve / (2 fyd sinγ)` + SLS closures, and `GAP-018` simultaneity sign-off policy.

### Faz 13 — Walls & Foundations Closure (`GAP-015`, `GAP-011`, `V33–V36`, `F-03/F-04`)
- Reconcile wall `Ve` (`βv=1.5` / `Mp/Md` vs `βv=1.0` raw `Vd`) and `strong_wall` (`ACTUAL_WALL_FACE_BEAM_DESIGN_STATION_REQUIRED`) checks with independent hand calculations & oracle.
- Keep L/U/T compound piers explicitly fail-closed (`UNSUPPORTED_COMPOUND_PIER_GEOMETRY`) until implemented.
- Extend mat foundation checks: edge/corner/seismic punching, J-end column support forces (`P1-E`), mat flexural `As`, and TBDY §7.3.4.1 continuation closures.


### Faz 14B — Official PDF Normative Fixes (DONE — 2026-12-27, `44e1e82`)
- TBDY 2018 §7.6.8.2 Eq. (7.20) `AND` → `OR` in `coupling_beam_design.py`, Eq. (7.21) label & Eq. (7.22) upper limit.
- TS 500 Table 13.3 `floor_with_partition` `(360, 480)` → `(480, 240)` verification in `serviceability_checks.py` (`Mcr 2.5` preserved).
- TBDY 2018 §4.3.2.4 (`1/3`, `1/6` → `(4/5)R`) + §4.3.4.5/6 (`0.40 / 0.75` `α_S`) in `wall_overturning.py`.
- TBDY 2018 §4.5.9 Table 4.3 `n = 0.30 / 0.60 / 0.80` selector in `model_audit_gate.py`.
- Additional PDF-verified Stage-4 oracle tests.

### Faz 18–21 — Revised Closure Strategy (Active)
- **Faz 18 (DONE — 2026-12-27, `f76e71a`):** Same-basis wall oracle reconciliation (`reconcile-wall-oracle` CLI) with `ORACLE_INPUT_MISMATCH` fail-closed lock (`2xD10/200` vs `Ø12/200` never equalized), Faz 6–8 archived from `CURRENT_STATE.md` (do NOT split `engineer_summary_report.py`), local E4 receipt locked (`EXIT=3`, `GAP-015` stays `PARTIAL`).
- **Faz 19 (DONE — 2026-12-27, `4794081`):** Single live read-only session on single open model (`129/129` restraints `UX/UY/RZ=Yes, UZ=No`, `23,842` reactions, `129/129` float64 cols). HOLD histogram: `NO_FAIL_RELAXATION` (`col 47→47/82→82`, `sway policy unchanged`).
- **Faz 20 (NEXT):** Unrelated 3rd-party `.EDB`, zero code changes: `audit-model --mode coefficient` → `run-project --profile auto`. `REJECTED` or `HOLD` is a valid success; zero new `if name ==`.
- **Faz 21 (LAST):** Engineer decisions (continuation, SLS, wall shear, basement restraint) & final detached sign-off (`init-signoff` → review → `sign-signoff` → `evaluate-release-gate --oracle-json`). No auto-release flag.

### Faz 15–17 — Modularization, Stage-3 Unrelated Office Model & Stage-4 Release Gate
- Modularize remaining large files (`column_r10_live.py`, `etabs_model_actions.py`, `engineer_summary_report.py`).
- Upgrade `validate_engineer_signoff` to detached cryptographic signature (`F-07`) and add `evidence_class` (`E0–E4`) schema to `VERIFICATION_LEDGER.json`.
- **Stage-3 acceptance:** single-command `audit-model` → full run on an unrelated third-party cast-in-place RC model with zero code changes and zero model-name literals.
- **Stage-4 acceptance:** independent hand/external verification before any change to `formal_release`.

---

## 6. Working style, roles & non-negotiable guardrails

- **Roles:** Neon High = supervisor/planner · Helium = executor/coder. Do **NOT** call `alibaba-qwen-worker` unless explicitly re-authorized by the user.
- **Language & style:** Communicate with the user in **Turkish** (concise, clickable `file://` links with forward slashes). Keep code, tests, UI, and new technical docs in **English**.
- **Shell & Python:** Windows PowerShell 5.1 (`;`, check `$LASTEXITCODE`, no `&&`/`||`). Interpreter: `.\.venv\Scripts\python.exe` (bare `python` may be a Store stub). Note: `openpyxl` is NOT installed — use stdlib `zipfile` + `xml.etree.ElementTree` for `.xlsx`.
- **Hard invariants:**
  1. Keep `0/17` G2 files untouched (`engineering/g2_contract.py`), or run full `tools/verify_g2_frame.py` replay protocol.
  2. `0` project-specific literals (`B-BLOK`, `A-BLOK`, `MESA`, `TDV`, `ZEKERIYA`, `E226`, `C29`, `MsSrc1`) in added/changed `src/tbdy_next` lines.
  3. Zero private data committed (`.EDB`, `.xlsx`, `.receipts/`, Drive contents stay local read-only; only aggregate counts/hashes enter docs).
  4. `YENI_P0` strictly read-only.
  5. Immutable S8 `.docx` template SHA-256 unchanged (`18889FBBD558A55CFB576DA9C1B7D1E430E8E04F0899FEF614B4AFD8A0C16B0E`).
  6. **Normative protections:** NEVER remove `2.5` from TS 500 §13.2.2 `Mcr = 2.5 * fctd * Ic / yt`; NEVER apply `1.25 * fyk` or `1.4 * Mr` to SCWB beams (TBDY 2018 §7.3.5 uses design `Mr` with `fcd/fyd` on both columns and beams).
  7. Keep `formal_compliance = NOT_PROVEN` and `engineering_release = NOT_READY` until Stage-4 + detached engineer sign-off.
  8. Keep `docs/CURRENT_STATE.md` under `25,000` bytes (archive older bullets verbatim when needed).
  9. Git hygiene: explicit `git add <files>`, scoped `work/<scope>` branch → offline + clean wheel + governance checks → `--no-ff` merge into `baseline/local_import` → push → verify `git ls-remote origin refs/heads/baseline/local_import`.
  10. Live ETABS: read-only unless user explicitly authorizes action; rediscover PID each session; units code `6` (`kN-m-C`) authorized; restore and verify temporary selections.
