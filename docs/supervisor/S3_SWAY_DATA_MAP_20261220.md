# S3 data map — basement sway classification (P1-A), read-only · 2026-12-20

**Scope:** locate every operand for the reference sway procedure before computing anything.
No policy change, no live ETABS attachment, no new calculation owner. Method reference:
Drive `example_reports/sway1.docx` (private): per storey-direction
`Q = 1.5·(Δd/h)·(ΣNd/ΣVf)`, `Q ≤ 0.05 → SWAY_PREVENTED` else `SWAY_PERMITTED`, then
ΣNk / βs and per-column G → k → Ncr → β. Engine owner already exists:
`column_engine/ts500_column.py::sway_phi_reference` (`SWAY_PHI_LIMIT = 0.05`), proven
against printed GOLDEN-01 p186 / GOLDEN-02 p185 inputs by `verification/golden_gate.py`
(`G02_SWAY_BRANCH_CHANGED`), with `source_population_qualified = false` — the exact gap S3 closes.

## Verified data locations (RUN-8a7cb91b, Rev1-Rebar sealed replay)

Root: `.receipts/phase2-20261218-rev1/full-run-rebar-upgrade/RUN-8a7cb91b93534cba8e5ff2eba24f7069/`

| Operand | Location | Status |
| --- | --- | --- |
| Max relative drift per story/direction (RSX/RSY), `height_m` | `13-vs05-story-drift.json` → `items` (16 = 4 storeys × 2 dir × 2) | Available; **max**, not average |
| Per-column Nd per combination | `15-column-axial.json` → `columns[].combination_checks` | Available; ΣNd summation scope pending |
| Story θ_II candidates X/Y, config (`RSX/RSY`, `MASS_SOURCE:MsSrc1`, R=7, D=2.5, Ch=0.5) | `17-r08-second-order.json` → `direction_results`, `configuration` | Available (θ ≠ Q; different operands) |
| Display-precision drift identities | `10-vs04-numerics.json` → `STORY_DRIFT_X/Y` | Not Q operands (identity checks only) |
| k≈4.05 / SWAY_PERMITTED basis for columns 271/272/274/280/281 | `engine-results.payload` (packed archive; read via `archive_blobs`) + `engineering/column_effective_length.py` `LOWER_SUPPORT_SWAY_ENVELOPE` | To extract |
| Average relative drift at critical combo; story design shear ΣVf | `input.source` capture (Story Forces / drift tables) and/or `story_pdelta.py` θ operands | To locate |
| Wall axial forces (ΣNd scope decision) | `engine-results.payload` wall stages | To extract |

## Open decisions before any Q number is computed

1. **Δd definition:** sway1 uses *average* relative storey drift; the sealed drift receipt
   carries max. Locate the average-drift operand (θ stage used average reduced drift) or
   capture it read-only; never substitute max for average silently.
2. **Critical combination:** sway1 references numbered combos (6/8). Map to the B-BLOK
   combo book through the R03 gate; the Q combo must be identified, not assumed.
3. **ΣNd population:** recipe requires *complete compression-member scope* — columns plus
   basement walls at the storey, same combo/step. Freeze the roster before summing.
4. **ΣVf source:** story design shear at the same combo/direction from the same capture
   generation; no mixing of equivalent-static and spectral operands.
5. **Reduced vs unreduced drift:** state which drift the Q check consumes per the reference
   method; record the choice as an adopted assumption until clause-verified (S2 rule card).

## Decision rule (fail-closed, generic)

All operands qualified → compute Q per storey-direction via `sway_phi_reference`;
`Q ≤ 0.05` → SWAY_PREVENTED candidate with braced k chain (TS 500 7.14–15); else keep
SWAY_PERMITTED. Missing/unqualified operand → conservative envelope + explicit HOLD.
A braced classification additionally requires the wall full-qualified design chain (S5)
because it assigns the storey shear to the walls. Classification switch ships with a rule
card, negative tests and its own evidence ID — never a silent constant change.

## Extraction round 1 — verified findings (2026-12-20, read-only via `archive_blobs`)

1. **Current k basis is an explicit adopted assumption, not an approval.** Column 271
   sealed record (`r08_local_slenderness.per_member["271"]`): M2 k = 4.0013476,
   `k_source = LOWER_SUPPORT_SWAY_ENVELOPE / alpha_web`;
   `adopted_second_order_basis.basis_role = ADOPTED_CALCULATION_ASSUMPTIONS`,
   `engineering_approval = NOT_GRANTED`, `global_factor_policy = TS500_SWAY_WITH_TBDY_UNITY`
   ("Sway permitted, rectangular webs, Rm=1, TS 500 Eq. 7.21, unity Cm, effective length
   in Eq. 7.29 and the TBDY unity precheck"). The 70× magnification is this envelope's
   consequence, exactly as the audits stated.
2. **ΣNd and ΣNk already exist per combination** in `story_aggregates` — scope
   "All 86 frame columns on +0.00" (walls EXCLUDED → recipe complete-compression-member
   scope not yet met). Examples (kN): Duct_SeisX ΣNd 169,623.308 / ΣNk 491,034.515;
   Duct_SeisY ΣNd 169,590.520; Duct_SeisX_Up ΣNd 101,719.120; Grav_TempNeg ΣNd 154,776.463.
3. **Global θ candidates (Rev1-Rebar):** X 0.0089583, Y 0.0080101 vs limit 0.0857143;
   β_II = 1.0, `applied_to_design_forces = false`, `SOURCE_NUMERICAL_ONLY`. The stage's own
   `missing_authorities` include `COLUMN_AND_WALL_AVERAGE_DRIFT` and
   `FULL_PHYSICAL_STORY_SCOPE` — the engine already declares the exact S3 gaps.
4. **Dedicated R08 story capture failed in this run:**
   `input.source.r08_second_order_capture_error =
   "StorySecondOrderCaptureError: R08_PROJECT_MODEL_CONFIGURATION_MISMATCH"` —
   root cause pending (configuration vs model case naming).
5. **ΣVf is not in this replay's capture:** `analysis_sources.tables` holds only
   Base Reactions, Modal Periods And Frequencies, Story Drifts (RSX/RSY; max drift,
   selection restored and verified). Story Forces / 77 seismic section cuts live in the
   parent capture `RUN-04175a5b`. Cross-run operand mixing is forbidden without an
   explicit same-generation reconciliation (Rev1-Rebar is rebar-only on the same parent
   capture, but that identity must be proven from seals, not assumed).
6. **Average drift** (required by the sway1 method) is not sealed anywhere in this run;
   max drift cannot silently substitute for it.

## Resolution routes (decision point)

- **Route A — offline reconciliation:** prove parent-capture same-generation identity from
  seals, reconcile Story Forces into the Q operand set; still needs joint-level data for
  average drift, which no sealed table currently provides. Likely insufficient alone.
- **Route B — live read-only capture (recommended):** ETABS v23.2.0 PID 29364 has
  `B-BLOK_Revised_Rev1` open. Through the existing capture owners (not ad hoc COM):
  rediscover PID, connect, set kN/m/C, identify ONE critical combination from the combo
  book (R03 gate), read Story Forces + joint displacements at +0.00 and the base for that
  combo, compute average drift over the frozen column+wall roster, ΣNd incl. walls, ΣVf;
  restore and verify all temporary selections (restoration failure blocks capture).
  No analysis run, no model mutation, no save.

**Order-of-magnitude hypothesis (NOT a result):** θ_max ≈ 0.009 ≪ 0.0857 suggests Q would
fall well below 0.05 with consistent operands — but no classification is issued until Q is
computed from a qualified, same-case operand set through `sway_phi_reference`.

## Extraction round 2 — live session probe and root causes (2026-12-20)

Live attachment via `live_etabs.read_etabs_session(29364)` (existing owner, PROCESS_ID):
model `B-BLOK_Revised_Rev1.$et`, **locked = true**, units already 6 (kN·m·°C), API agrees.

1. **Route B is BLOCKED: the current live session has no analysis results.** Definition
   tables read fine (`Story Definitions` CAPTURED, 4 rows); every result table
   (`Story Drifts`, `Story Forces`, `Story Max Over Avg Drifts`, `Base Reactions`) returns
   `CAPTURE_ERROR / ETABS_RET_CODE_1` under every selection state tried (original,
   cases+combo, combo-only with `SetComboSelectedForOutput`, single RSX case). Lock does
   not prove results. **No analysis was run** — running it is not within the standing
   read-only authority. All display/setup selections were restored and verified
   (`restored: true` in every probe; private artifacts
   `.receipts/s3_q_probe_20261220.{py,json}`, `.receipts/s3_diag_probe.{py,json}`).
2. **R08 MISMATCH root cause found:** the 12/18 captures ran against the safe copy
   `B-BLOK_Revised_Rev1.EDB` (`.receipts/phase2-20261218-rev1/source-copy/`), while the
   passed configuration expects `live_model_basename = B-BLOK_Revised_Rev1.$et`
   (`story_second_order_capture.py:55` casefold basename equality). Caller-side naming
   mismatch, not a model defect; fix by passing the copy's actual basename (or the S6
   model-profile resolution). The live `.$et` session matches the config but lacks results.
3. **Route A is insufficient for the exact reference method:** none of the three sealed
   captures (RUN-04175a5b, RUN-7ade578e, RUN-8a7cb91b) ever read
   `Story Max Over Avg Drifts` (R08 failed in all), so **average drift is not derivable
   offline**; max drift cannot silently substitute. `analysis_sources.tables` in all three
   holds only Base Reactions / Modal / Story Drifts (RSX/RSY).
4. **Sealed ΣNd/ΣNk extracted** (column 271 record, story-level, +0.00, 86 frame columns):
   X (M3): Duct_SeisX ΣNd 169,623.308 / ΣNk 546,852.835 kN; Duct_SeisY ΣNd 169,590.520 kN.
   Y (M2): same ΣNd, ΣNk 491,034.515 kN. Column 271 k: M2 4.0013, M3 3.7404. Walls excluded.

## Unblocking decision (user action required)

Q cannot be computed from qualified operands until results exist in a capturable session:

- **Option 1 (preferred):** the user runs the analysis in the open ETABS session
  (Run Analysis on `B-BLOK_Revised_Rev1.$et`); then Route B proceeds read-only with the
  existing gateway + restoration proof. No model change, no save by the engine.
- **Option 2:** explicit user authority to run analysis on the private safe copy
  (`.EDB` + `.bak` pattern), then capture there with the corrected basename configuration.

Until then S3 stays at: method verified, operands partially sealed, k-envelope confirmed
as an unapproved adopted assumption, and **no sway classification issued**.

## Round 3 — Q computed from live operands (2026-12-20, user ran the analysis)

The user ran Run Analysis in the open session (option 1). Read-only capture then succeeded
(`s3_q_probe_20261220.py`, all selections restored and verified): per combo Duct_SeisX /
Duct_SeisY — Story Drifts 16, Story Max Over Avg Drifts 16, Story Forces 8, Pier Forces 116,
Story Definitions 4 rows. Operands are same-session, same-combo, same-step, same-story:
average drift = `Avg Drift` ratio × story height; ΣNd = Story Forces `P` at Bottom
(**all vertical members incl. walls**: +0.00 P = 208,224 kN vs columns-only 169,623 kN);
ΣVf = |VX| or |VY|. Q computed through the existing owner
`ts500_column.sway_phi_reference` (TS 500 Eq. 7.13 scalar; no reimplemented arithmetic).

| Combo | Dir | Story | Step | Δd_avg (mm) | ΣNd (kN) | ΣVf (kN) | Q | Threshold |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Duct_SeisX | X | +0.00 | Max | 11.047 | 208,224.0 | 14,222.0 | **0.047107** | PREVENTED |
| Duct_SeisX | X | +0.00 | Min | 8.317 | 207,003.3 | 14,219.6 | 0.035266 | PREVENTED |
| Duct_SeisY | Y | +0.00 | Max | 9.450 | 208,225.6 | 14,224.9 | **0.040291** | PREVENTED |
| Duct_SeisY | Y | +0.00 | Min | 8.812 | 207,001.7 | 14,224.9 | 0.037348 | PREVENTED |
| Duct_SeisX | X | +4.50 | Max | 25.902 | 126,882.6 | 12,075.7 | 0.090719 | PERMITTED |
| Duct_SeisX | X | +9.00 | Max | 27.648 | 68,496.7 | 8,095.7 | 0.077975 | PERMITTED |
| Duct_SeisX | X | +14.5 | Max | 40.672 | 10,227.1 | 2,074.7 | 0.054679 | PERMITTED |
| Duct_SeisY | Y | +4.50 | Max | 25.155 | 126,864.2 | 12,065.2 | 0.088167 | PERMITTED |
| Duct_SeisY | Y | +9.00 | Max | 26.240 | 68,524.8 | 8,458.8 | 0.070856 | PERMITTED |
| Duct_SeisY | Y | +14.5 | Max | 53.652 | 10,246.5 | 2,361.5 | 0.063491 | PERMITTED |

(Full 16-row table incl. Min steps: private `.receipts/s3_q_results_20261220.json`.)

**Numerical threshold outcome (NOT yet an engineering classification):** the +0.00 basement
is PREVENTED in both directions (governing Max steps), while +4.50/+9.00/+14.5 are PERMITTED.
The building is a **per-storey mixed system** — the reference example behaves the same way.
The current whole-building `TS500_SWAY_WITH_TBDY_UNITY` envelope therefore over-penalizes the
basement columns; a per-storey classification is the correct generic procedure.

### Caveats and required bindings before any policy change

1. **Basement X is near the limit:** Q = 0.0471 = 94% of 0.05. Sensitive to drift-population
   semantics, stiffness basis and combo choice. Columns-only ΣNd would give 0.0384 (still
   PREVENTED) — the outcome is robust to the wall-scope choice, but not to method bindings.
2. **Drift-table semantics open:** `Story Drifts` +0.00 X Max = 0.000701 while
   `Story Max Over Avg Drifts` Max = 0.003609 / Avg = 0.002145 (same combo/step). The two
   tables use different point populations; the reference method's "average relative storey
   drift" maps to the Avg Drift column, but the population difference must be documented
   in the S2 rule card (TS 500 7.13 / 7.6.2.1 bindings, uncracked stiffness, combo rules).
3. **Generation identity NOT proven:** live RSX +14.5 X Max = 0.001284 (1/779, label 59) vs
   sealed 12/18 = 0.001264 (1/791, label 59) — ~1.6% apart. Today's Q table belongs to the
   **current live model generation (USER_RUN_20261220)**, internally consistent but not
   sealed-run-bound. A fresh full capture + replay must bind the final classification.
4. **Owner docstring boundary:** ≤ 0.05 is only the numerical threshold; engineering
   classification requires population/direction/stiffness/combination bindings, and the
   paired-analysis criterion (column end moments) is the separate alternative check.
5. **Wall coupling (S5):** a braced basement assigns storey shear to the basement walls;
   their full-qualified design chain must advance before acceptance.

### Recommended decision (proposal, pending bindings)

Adopt **per-storey sway classification**: +0.00 → SWAY_PREVENTED candidate (braced k per
TS 500 7.14–15 with qualified end restraints), upper storeys → SWAY_PERMITTED. Implement as
a generic evidence-driven audit-gate output with a rule card, negative tests (missing
evidence → conservative envelope + HOLD) and its own evidence ID; never a silent constant.
The five basement-column FAILs are expected to close legitimately under braced k, to be
confirmed by the actual recalculation through the existing owners after bindings land.

**Standing discipline (user reconfirmed 2026-12-20):** this memo and the private probes are
investigation evidence only. The formal classification lands exclusively through the
pipeline-bound path in `SPRINT_PLAN_20261220.md` §S3 (capture fix → owner extension →
`EnginePipelineRunner` sealed replay → report); single authority `WORKER_PLAN.json`,
single calculation owner, no second solver, no report-side re-derivation.