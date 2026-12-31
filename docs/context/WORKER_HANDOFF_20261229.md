> [!NOTE]
> **SUPERSEDED DOCUMENT:** This 2026-12-29 handoff note is superseded by [`docs/CURRENT_STATE.md`](../CURRENT_STATE.md) and [`docs/supervisor/WORKER_PLAN.json`](../supervisor/WORKER_PLAN.json) (which is the single active-task authority). Retain for historical context only.

# Worker Handoff — 29 December 2026 (Bilingual Formal Report + HOLD Closure)

**Resume here in a new chat.** Single active-task authority:
[`docs/supervisor/WORKER_PLAN.json`](../supervisor/WORKER_PLAN.json) —
`active_task = PHASE2-FULL-BUILDING-ACQUISITION`, `formal_release = NOT_READY`,
`formal_compliance = NOT_PROVEN`, `inspected_base = 6e5a4a7`,
`evidence_id = EV-BILINGUAL-FORMAL-REPORT-AND-HOLD-CLOSURE-20261229`.
Checkpoint: [`docs/CURRENT_STATE.md`](../CURRENT_STATE.md).
Ledger: [`docs/VERIFICATION_LEDGER.json`](../VERIFICATION_LEDGER.json) (`299` records).
Supersedes [`WORKER_HANDOFF_20261226.md`](WORKER_HANDOFF_20261226.md).

---

## 1. Fast Start Order (Token-Saving Diff-First Protocol)

1. Read ONLY these 4 files first: `YENI/AGENTS.md` → `YENI/docs/CURRENT_STATE.md` → `YENI/docs/context/WORKER_HANDOFF_20261229.md` → `YENI/docs/supervisor/WORKER_PLAN.json`.
2. Verify ground truth in the child repo `YENI/` (NOT the parent folder `y/`):
   - `git -C YENI status --short --branch`
   - `git -C YENI rev-parse HEAD`
   - `git -C YENI log -n 5 --oneline`
   - `git -C YENI diff --stat`
   - Expected branch: `baseline/local_import` tracking `origin/baseline/local_import` (code base `6e5a4a7`, verification merge `62f2602` prior to this handoff doc commit).
3. **Token-saving workflow:** Use `git log --stat`, `git diff <base>..HEAD -- <file>`, and targeted `Select-String` / line-range `read_file` calls instead of dumping large files (`engineer_summary_report.py`, `reporting.py`, `ENGINEERING_GAPS.yaml`, `VERIFICATION_LEDGER.json`). Read only the 6 `PARTIAL` GAP entries when relevant.
4. **Preserve the 4 local untracked items in `YENI/`** (NEVER delete or `git add`):
   - `.idea/`
   - `.qoderignore`
   - `YENI_MASTER_HANDOFF_ENGINEERING_RECIPE_2026-11-14.md`
   - stray activation-named file in repo root
5. **Local / GitHub / Drive authority rules:**
   - **GitHub (`feridunfc/YENI`, branch `baseline/local_import`)** + local `YENI/` git working tree are the sole authoritative source of truth.
   - **`YENI_P0/`** is strictly read-only.
   - **Google Drive (`TBDY_ENGINE`)** is normative reference only (TBDY 2018 / TS 500 / TS 498 PDFs were already audited line-by-line in Faz 14B; `example_reports` skeleton is already captured in `engineer_summary_formal_report.py`). Never treat older Sept 2026 `feridunfc/TBDY` recipes or old ZIPs/chats as current state.
   - Never commit private project receipts (`.receipts/` is gitignored), `.EDB` files, or project literals.

---

## 2. Working Principles & Model/Worker Policy

- **Planner / Chief:** Neon High (architecture, verification gates, diff review, merge/push).
- **Code Executor / Subagents:** **Helium** or **Hydrogen** workers (`invoke_subagent` with focused slice briefs and explicit file ownership; NEVER run two concurrent writers on the same files).
- **Disabled worker:** Do **NOT** use `alibaba-qwen-worker`.
- **Language:** Turkish with the user (concise, clickable `file://` links with forward slashes); English in code, tests, and technical docs; report output supports **`en`**, **`tr`**, and **`bilingual`**.
- **Shell & Python:** Windows PowerShell 5.1 (`;` and check `$LASTEXITCODE`, never `&&`/`||`); interpreter `.\.venv\Scripts\python.exe -B`.
- **Test cadence:** Run fast targeted unit tests + `test_report_projection_invariants` + `test_bridge_g2` + G2/literal checks during slices; run full `tools/test_offline.py` + isolated `tools/test_installed_wheel.py` at batch/release closures.

---

## 3. Hard Red Lines (Never Violate)

- **0/17 G2 files touched** (`tests/test_bridge_g2` must stay PASS; never edit files in `g2_contract.frame_implementation_sha256`).
- **0 project literals** in added/changed `src/tbdy_next/` or new `tests/` files.
- **0 medical/clinical labels** in reports (`Biomarker`, `Patient ID`, `Hemoglobin`, `Glucose`, `Vitals`, `ALT/AST`, `Lipids`, `CRP/ESR` are banned by `test_report_projection_invariants.py`).
- **Normative formulas preserved:**
  - `Mcr = 2.5 * fctd * Ic / yt` (TS 500 Eq. 13.2)
  - SCWB beam `Mr` uses design `fcd / fyd` (NO `1.25*fyk` or `1.4*Mr` in SCWB; `1.4*Mr` belongs only in capacity shear §7.3.7 / §7.4.5)
  - Second-order limit `theta_II,limit = 0.12 * D / (Ch * R)` (TBDY Eq. 4.36)
  - Joint shear cap `Vmax = (1.7 | 1.0) * bj * h * sqrt(fck)` (TBDY §7.5.2.2 Eq. 7.11/7.12)
  - S8 `.docx` template SHA (`18889fbb…6b0e`) immutable
- **Fail-closed release authority:** `formal_compliance = NOT_PROVEN`, `engineering_release = NOT_READY` remain fail-closed. Zero-denominator controls never emit `PASS`. Never relax physical/normative HOLDs into green.

---

## 4. Verified Current State (as of 2026-12-29)

- **Branch & HEAD:** `baseline/local_import` == `origin/baseline/local_import` (code `6e5a4a7`, governance merge `62f2602`).
- **Full offline verification (`tools/test_offline.py`):** **`2,567 / 2,567` Python** (`347.2s`, `skipped=2`) + **`12 / 12` CJS** + **Golden `44`** (`36` match / `4` interp / `4` insf) PASS.
- **Isolated wheel (`tools/test_installed_wheel.py`):** `sha256=51d4e5ed9f5ea1231dbc0a3646e6522ceaafca9c68e8abe649f0f5b30ca812c6` → **`827 / 827` PASS** (`155.9s`, `skipped=3`).
- **Governance reconciliation (`test_governance_reconciliation`):** **`5 / 5` PASS** (`CURRENT_STATE.md = 12,782 / 25,000` bytes).
- **Latest delivered capabilities:**
  - **Bilingual Formal Engineering Report (`engineer_summary_formal_report.py`):** Cover + Spectrum (`TA/TB/TL`), Entered vs Selected `R` (`B1` & `αS`), 12-row Executive Control Summary (`C01–C12`, explicit denominators), TS 500 Materials (`k1_factor`), full 9-row TBDY Table 4.2 matrix (incl. basement wall `0.80/0.50` & `0.50/1.00`), `γE` & `θII/Q` separation, **3-tier HOLD triage** (`0.2`), A4 print CSS + TOC, zero JS. Wired into `cli.py` (`--lang en|tr|bilingual`), `web.py` (`/report/summary?lang=`), `project_runner.py` (dual `engineer_summary.html` + `engineer_summary_tr.html`), and `workspace.html`/`workspace.js` (EN / TR / TR-EN buttons).
  - **Extended Project Basis & HOLD Closure:** `project_basis.py` + UI form now seal optional `bearing_limit_kpa`, `has_rigid_basement`, `has_coupling_beams`, and signed `A2/A3` review (`reporting.py` auto-verifies `run_dir/project_basis.verified.json`). `report_card_coverage.py` binds `V05` (`LINKED_REFERENCE` when native static + `%95` modal exist) and `V34`/`V35`/`V36` to `mat_foundation` (real sealed snapshot moves `29→32/36` active, `7→4` HOLD).
- **Local gitignored preview runs on disk:**
  - `.receipts/formal_report_preview/` (`bblok_*` & `tdv_*` in `en`, `tr`, `bilingual`)
  - `.receipts/hold_closure_replay_20261229b/` (`RUN-3e4b0448f6a94e568611256d370c4b72`)
  - `.receipts/vsc_live_tdv_run/` (`RUN-dc86dcf4aa8a4f0e87f5e9db22b16ea1`)
  - `.receipts/audit_bblok_model_ri_20261228b/` (`RUN-f5aadc7c2d6b4e999e1ef1cb6e2c4bed`, used by `test_report_projection_invariants.py` — do NOT delete!)

---

## 5. Open 6 `PARTIAL` GAPs & 3-Tier HOLD Map

- **6 `PARTIAL` GAPs (12 `CLOSED`):**
  - `GAP-006`: rotated/meshed column clear-length face offsets (capture + model geometry)
  - `GAP-009`: basement sway `k ≈ 4` restraint evidence (do NOT relax policy without wall-slab restraint proof)
  - `GAP-011`: physical §7.3.4.1 foundation continuation failures & engineer signoff
  - `GAP-012`: genuine beam/slab SLS deflection & crack exceedances (model/rebar redesign)
  - `GAP-015`: compound L/U/T shear walls (fail-closed `UNSUPPORTED_COMPOUND_PIER_GEOMETRY`) + same-basis wall shear oracle signoff
  - `GAP-018`: non-simultaneous spectral Max/Min envelope (intentional fail-closed boundary review; never fabricate concurrency)
- **3-Tier HOLD taxonomy (now surfaced in Report Section `0.2`):**
  1. **Tier 1 (Closable in UI `Project Basis`):** `PB-DD3` (`λ` + infill class), `PB-BEARING` (`q_allow`), `PB-A2A3` (signed plan review), `PB-BASEMENT`, `PB-COUPLING`.
  2. **Tier 2 (ETABS Capture / Model Fixes):** `V07/V08` static cases on models missing them, `.e2k` object modifiers, mat shell moments (`M11/M22/M12`), seismic punching combo, `V33` 6-component reactions, slab/beam `CARDINALPOINT` clear-length faces, face offsets.
  3. **Tier 3 (Permanent Normative / Physics Boundaries — NEVER Relax):** SCWB/joint slab steel excluded (`CONDITIONAL_SATISFIED`), L/U/T compound piers, wall-coupled column mesh, FE slab corner singularity, GAP-018 spectral envelope, `θII` numeric reference / `NOT_READY` until Stage-4 signoff.

---

## 6. Prioritized Roadmap (Next Vertical Slices)

1. **Slice A — `V36` (`r10_live.foundation_continuation`) Binding + Full TR Table Headers:**
   - Wire `V36` in `report_card_coverage.py` to check `stages.get("r10_live", {}).get("foundation_continuation")` as well as `building_design.foundation_continuation` when `mat_foundation` is present (moving real B-BLOK from `32/36` to `33/36`, leaving only true missing inputs `V10, V11, V33`).
   - Complete Turkish (`lang="tr"`) sub-table headers in `engineer_summary_report.py` / `engineer_summary_superstructure.py` while keeping `lang="en"` 100% invariant-clean.
2. **Slice B — Live Open-Model E2E with Sealed `Project Basis` UI Form:**
   - Seal a verified `project_basis.verified.json` via UI (`DD-3 λ`, `q_allow`, `has_rigid_basement`, `has_coupling_beams`, `A2/A3`) and run read-only live verification against an open ETABS session (verifying Tier 1 HOLDs drop to `0` while physical FAILs and Tier 3 boundaries remain intact).
3. **Slice C — Word `.docx` Projection Upgrade (Immutable S8 Template):**
   - Map the new `formal_report_sections` (`Cover/TA/TB`, `Entered vs Selected R`, `TS 500 Materials`, `9-row Table 4.2`, `3-Tier HOLD Triage`) into `reporting_docx.py` without modifying the S8 `.docx` template SHA (`18889fbb…6b0e`).
4. **Slice D — Stage-3 Unrelated Office `.EDB` (Zero Code Changes) & Stage-4 Oracle + Signoff:**
   - Run `audit-model --mode coefficient` → `run-project --profile auto` on a completely unrelated cast-in-place RC `.EDB` with zero model-specific code (`REJECTED`/`HOLD` is a valid Stage-3 pass).
   - Complete same-basis wall oracle (`oracle.json` + E4 record) and formal licensed-engineer signoff (`init-signoff` → review → `sign-signoff` → `evaluate-release-gate --oracle-json`).
