# Sprint plan — PHASE2 closure under minimum-token multi-agent execution · 2026-12-20

> **Authority:** [`WORKER_PLAN.json`](WORKER_PLAN.json) remains the single active-task authority
> (`PHASE2-FULL-BUILDING-ACQUISITION`, `formal_release = NOT_READY`). This plan orders delivery
> into sprints mapped to its Stage 1–4 acceptance gates. It changes no GAP status and closes
> no check. Derived from [`CURRENT_STATE.md`](../CURRENT_STATE.md) and the 2026-12-20 audit.

## 0. Verified ground truth (2026-12-20, this session)

| Fact | Verification method | Result |
| --- | --- | --- |
| Remote baseline | `git ls-remote origin refs/heads/baseline/local_import` | `0c46baf` — local = remote, tracked tree clean |
| ROADMAP drift | read `ROADMAP.md` header | Confirmed: dated 17 Dec, still cites `RUN-bbc1506` 22/36; must sync to Rev1-Rebar state |
| AUD-01 fail-open | direct source read `support_disposition.py:173-186`, `test_c29_fail_closed.py:157-163` | **Confirmed true**: `{}` / key-absent detail returns PASS; test enshrines it. DEC17 "fixed" claim contradicted |
| AUD-09 corner-None | direct source read `support_disposition.py:132` | Confirmed: missing corner stress adds nothing to `missing` |
| Live ETABS | `Get-Process` | PID **29364**, ETABS UltimateC v23.2.0, `B-BLOK_Revised_Rev1` open. Read-only authority; rediscover PID each session; restore any temporary selections |
| Drive references | `G:\Drive'ım\TBDY_ENGINE` listing | `example_reports/`, `example_calcs/`, `RECIPES/`, `proje_guncel_kod/`, `TS500.pdf`, `TSE 498 (1997)`, `Bina Hesap.xlsx`, `combos.xlsx`, CSI API v1 docs — normative sources available locally |
| Worker MCP | JSON-RPC handshake + live `qwen_chat` call | `alibaba-qwen-worker` operational; 107 models incl. `deepseek-v4.1-flash`, `deepseek-v4-pro-0813`, `qwen4-max`. `qwen-turbo` absent on this endpoint |

**Unverified external claims** (from pasted GitHub/Engineer-Summary audits; treat as reported,
not proven): CI #626 green, ledger entries #204–#206, α_S percentages, per-run KPI numbers.
Re-verify cheaply at the sprint gate that consumes them; never cite as evidence until then.
AUD-02…AUD-08, AUD-10, AUD-11 findings are source-cited but only AUD-01/AUD-09 were
independently reproduced this session; each owning sprint must reproduce before fixing.

## 0a. Product goal — standing user decision, 2026-12-20

**Not a B-BLOK-specific pipeline: a full, model-independent TBDY engine.** This restates
the existing recipe contract (`docs/engineering/reference/recipe_20261118/delivery/RECIPE.md`:
profile → catalogue → expected-combination difference flow, worked-example bank classes
SOURCE_RECALC / SOURCE_REPORTED / DERIVED_BENCHMARK / CONTRACT_FIXTURE, per-axis sway
classification); user confirmed it as the standing product goal on 2026-12-20. Required flow:

1. **Model audit first:** read any ETABS model; qualify the model profile (storeys,
   sections, materials, wall/frame roles), load patterns, load combinations (combo book),
   stiffness modifiers (R03 / TBDY Table 4.2), diaphragm and restraint topology.
2. **Gate:** only qualified inputs enter calculation; unqualified combos/profiles produce
   explicit HOLDs, never silent defaults (fail-closed, per S1 policy).
3. **Calculate** through the existing TBDY/TS500 owners; **report** sealed results only.

B-BLOK is reference fixture #1; `kompakt_b` is the regression fixture. Model independence
(S6) is the product spine, not a final stage: the `config/model_profiles/` +
`config/combo_books/` skeleton and the audit-gate wiring start as **S6-early**, in parallel
with S2/S3 as soon as S1-serial lands; a differently-named second fixture becomes a
standing CI target. The sway classification (S3) must be a **generic, evidence-driven
procedure** computed from model topology and stiffness — never a project constant.

### 0a.1 Two input modes (user refinement, 2026-12-20)

- **Mode A — template contract:** models built to a prescribed load-case/naming format
  (the ETABS model as a template). Roles are known by contract; the audit verifies
  contract compliance (patterns, combos, modifiers, storey/section conventions) and
  rejects deviations explicitly.
- **Mode B — general TBDY-2018 post-processor:** any model claiming TBDY 2018 compliance.
  The audit discovers and maps roles (gravity/live/spectrum/capacity combos), qualifies
  irregularity inputs, modifiers and geometry; unqualified items HOLD. Same calculation
  owners and sealed reporting in both modes; only the qualification front end differs.

### 0a.2 Output benchmark — Drive reference library (acceptance target)

`G:\Drive'ım\TBDY_ENGINE` (private; never commit contents): `example_reports/` (26 files:
`ex_Hesap Raporu1–7.pdf` full reports, `tr1–tr6`, `strongcol*` SCWB, `col*`, `m1–m4`,
`sway1.docx`) and `example_calcs/` (18 numbered Excel checks). The engine must be able to
produce reports/calcs of this scope and format. Reference-to-card mapping (name-level only):

| Drive reference | Engine scope |
| --- | --- |
| 2018 TBDY Eşdeğer Deprem Yükü v6.xlsm | V07/V08 equivalent static + scaling |
| 07_GORELI_KAT_OTELEME / 16_IKINCI_MERTEBE / 17_DUZENSIZLIKLER | V01 / V15–V16 / V09–V14 |
| 02_KOLON_EKSENEL / 05_KOLON_DONATI / 09_KOLON_KESME | V02–V03 / V17+rebar / R10 |
| 08_KIRIS_KESME / Egilme_Kesme | V19 / V18 |
| 03_PERDE_KESME / 13_SURTUNME / 14_DEVRILME / 18_EKSENEL / 19_DUSEY_DONATI / Pier Egilme | V23–V25, α_S, wall axial/rebar |
| KUSATILMISLIK_HESABI_B_BLOK.xlsm | confinement (C29 family) |
| sway1.docx | S3 sway classification + moment magnification chain |

**S7 acceptance:** on the reference model, reproduce the corresponding example-calc rows
within recorded tolerances using independent arithmetic (the Excel files are external to
production code — ideal Stage 4 oracles); report scope/structure matches the example
reports; every discrepancy is recorded, not hidden. Extraction route: stdlib `zipfile` +
XML parsing (docx/xlsx are zip containers); `openpyxl`/`python-docx` are NOT in the venv —
no new dependency without explicit approval. S2 rule cards cite TS500.pdf plus these
worked examples; S3 uses `sway1.docx` as its method reference.

### 0a.3 Long-term output target — dynamic Word report (user goal, 2026-12-20)

Template (private, never commit): `G:\Drive'ım\TBDY_ENGINE\Yapisal_Tasarim_Raporu_v2_Kapsamli.docx`.
Probed read-only (stdlib zipfile): 12 chapters + 2 appendices, 64 headings, 48 tables,
1,387 paragraphs; fill-in placeholders are square-bracket tokens (`[PROJE ADI]`, `[X.XX] m`).

| Template chapter | Engine scope (sealed stages) |
| --- | --- |
| 1–4 Giriş / Standartlar / Malzeme / Zemin | model profile, materials, geotech inputs (PROJECT_INPUT) |
| 5 Yükler ve Kombinasyonlar | combo book + R03 audit gate |
| 6 Depremsellik, 7 Bina Deprem Parametreleri | seismic profile (DD-2, BKS/DTS/BYS, R/D, n, Tablo 4.2) |
| 8 Analiz Modeli ve Yöntemi | analysis setup audit, drift 4.9.1, second order 4.9.2 |
| 9 Eleman Tasarımı (temel/perde/kolon/kiriş/döşeme/SLS/sehpa/min) | V16–V36 member stages |
| 10 Analiz Sonuçları (β 4.8.4, düzensizlik 3.6.2, öteleme, II. mertebe) | V01, V08–V15 |
| 11 Değerlendirme ve Öneriler | disposition summary — completed vs HOLD/FAIL, honest denominators |
| EK-1/EK-2 Sehim (ACI + ETABS yöntemleri) | S4 SLS deflection chain |

**S8 lane (after S6a single-report-owner repair):** a Word renderer that is a **pure
projection of the sealed pipeline payload** — the third projection surface beside
`report.html` / `engineer_summary.html`, never a fourth calculation engine. Acceptance:
every chapter/table maps to a sealed stage output or an explicit missing-input/HOLD marker;
bracket tokens resolved from sealed data or left visibly unfilled; numbers identical to the
HTML projections for the same run; template formatting preserved. Dependency decision
pending: `python-docx` is NOT in the venv — either stdlib OOXML template-fill (preserves the
template exactly, no new dependency) or `python-docx` with explicit user approval.

**Status (2026-12-20):** user approved `python-docx` (1.2.0; optional group `docx-report`).
Slice v0 delivered at `ec36ccc` (`reporting_docx.py`, 4 tests, 2,059/2,059 offline PASS):
identity tokens filled verbatim from the sealed summary; 49 unmapped tokens left visibly
unfilled and counted; template never modified; first real projection produced privately
(`.receipts/s8_projection_v0.docx`). Next slices: section→stage mapping for the 33
"[Henüz Çözüm Yok]" markers, table population from sealed stage rows, then full-template
coverage after S6a. Evidence: `EV-S8-DOCX-PROJECTION-V0-20261220`.

## 1. Execution model (minimum token, no quality loss)

- **Supervisor (this session):** scope freezing, prompt preparation, targeted verification,
  test gates, ledger reconciliation, baseline integration. Expensive tokens only here.
- **Workers (`qwen_chat` via MCP):** drafting code/tests/memos. `deepseek-v4.1-flash` for
  boilerplate and test drafts; `deepseek-v4-pro-0813` / `qwen4-max` for logic review.
  Workers never touch git, ETABS or receipts; supervisor applies and validates every output.
- **Batch discipline:** independent reads/searches/commands in one call; line-ranged reads;
  one full offline suite run per sprint gate, focused tests during iteration.
- **Evidence discipline:** every sprint ends with an appended verification ID, exact commands,
  tested-file manifest on dirty trees, and a CURRENT_STATE checkpoint update.
- **Single authority + single pipeline (user standing reconfirmation, 2026-12-20):**
  `WORKER_PLAN.json` remains the only active-task authority; derived documents never
  contradict it. Every engineering number that reaches a report is produced by the existing
  owners through `engineering/pipeline.py::EnginePipelineRunner` stages → sealed receipts →
  report projection. Private `.receipts` probes (e.g. the S3 Q probes) are read-only
  investigation artifacts, never product entry points and never sealed results; their
  findings land only by extending the existing owners/DAG and re-running the pipeline.
  No second solver, no ad hoc calculation entry point, no report-side re-derivation.

## 2. Sprints

### S0 — Governance and trust reconciliation (supervisor, ~1 short session)
Commit the 2026-12-20 audit + AUD-01 work order + this plan; sync `ROADMAP.md` to the
18 Dec Rev1-Rebar state; archive or repoint the untracked root master-handoff recipe
(two code/test citations depend on it); append an audit-triage evidence ID distinguishing
verified (AUD-01/09) from reported findings. **Gate:** governance drift test passes; no
engineering claim added.

### S1 — Fail-closed and durability (Stage 1 integrity; workers A+B parallel)
- **A (worker):** AUD-01 + AUD-09 repair per
  [`WORK_ORDER_AUD01_FAIL_CLOSED_20261220.md`](WORK_ORDER_AUD01_FAIL_CLOSED_20261220.md).
- **B (worker):** AUD-10 atomic receipt writes (temp+rename, fsync) in `receipts.py`/`history.py`
  + interrupted-write recovery test. Files disjoint from A.
- **Serial after A+B:** AUD-03 single canonical digest (7 copies, two conventions), then
  AUD-02 G2 contract single independently-replayed digest (seal-affecting; own evidence,
  own replay via `tools/verify_g2_frame.py` without production arithmetic).
**Gate:** full offline suite + golden + wheel tests green; negative tests prove HOLD paths;
one `_digest` definition; behavior change turns G2 red.

**Status (2026-12-20):** A+B delivered and integrated at `5f96e12`
(`EV-S1-FAIL-CLOSED-AND-ATOMIC-RECEIPTS-20261220`). Serial AUD-03 delivered at `3349062`
(`EV-S1C-CANONICAL-DIGEST-20261220`): one canonical layer `tbdy_next/canonical.py`, zero local
`_digest`/`_bytes`/`_canonical` definitions in product source (drift-gated by
`tests/test_canonical_digest.py`), the trailing-newline convention frozen as explicitly named
legacy for historical seal compatibility, 2,068/2,068 offline PASS. Serial AUD-02 delivered at
`6e54bcb` (`EV-S1D-G2-SINGLE-DIGEST-20261220`): the 18-entry G2 replay whitelist replaced by one
`FRAME_REPLAY_SHA256` with a replay-backed replacement protocol; fresh independent replay exit 0
(321 s, every frozen numerical field bit-for-bit; only the `6230e8f`-revised oracle fingerprint
differs); negative + drift-gate + `YENI_G2_REPLAY=1`-gated real-replay tests; 2,071/2,071 offline
PASS. **S1 is complete.** The embedded raw EDB hash in `_calibrated_c29` moves to S6/AUD-04.

### S2 — Normative provenance (worker C drafts, supervisor verifies against Drive)
Rule cards + clause excerpts + independent reference tests for: `k1` interpolation (AUD-06),
TS 500 §11.2.2 one-way thickness incl. the 1-vs-2 continuous-support branch (AUD-07),
crack-width expression and SLS divisor defaults (AUD-08). Sources: `TS500.pdf`,
`example_calcs/` on Drive. Independent arithmetic must not import production arithmetic.
**Gate:** no delivered "OK" row in these families without a rule card; missing normative
basis stays an explicit hold, not an invented clause.

**Status (2026-12-22):** Normative sources delivered at `8058ce0` + `4b6c963` (`EV-S2-NORMATIVE-SOURCES-20261222`): rule cards `TS500_7_1_K1`, `TS500_11_2_2_ONE_WAY_THICKNESS`, `TS500_13_3_CRACK_AND_SLS`, clause excerpts in `S2_NORMATIVE_SOURCES_20261221.md`, independent reference tests (`tests/test_s2_normative_references.py`), and synced golden manifest SHA-256 (`34e068e4…`) incl. `static/column.js:571`. Consumer binding delivered at `8f127e4` (`EV-S2-CONSUMER-BINDING-20261222`): leaf `verification/rule_cards.py` loader and fail-closed additive bindings across `slab_thickness.py`, `serviceability_checks.py`, `column_pmm_quality.py`, and `raft_punching.py` (no G2 17-file edits, no status-string changes); `2,159/2,159` offline Python + 12/12 CJS + Golden PASS. **S2 is complete.**

### S3 — P1-A basement effective length / sway (read-only root cause, supervisor-led)
Five +0.00 columns (271/272/274/280/281, Column_80x80, k≈4.05, lk≈18 m, ~70× magnification).
Read-only study: restraint topology from existing captures (46 BsmntWall_40cm enclosure,
horizontal base restraints), TS 500 / TBDY effective-length and sway-classification clauses,
Drive worked examples. Live ETABS (rediscovered PID) only read-only if captures are
insufficient; restore and verify any temporary selection. **Deliverable:** engineering
decision memo with clause citations and a proposed non-sway/effective-length basis.
**No motor policy change without supervisor + engineer acceptance.** Rebar cannot close this.
Deliverable extends to a **generic sway-classification procedure** for the engine: inputs
(wall enclosure topology and continuity, diaphragm rigidity evidence, base horizontal
restraints, wall-vs-frame lateral stiffness ratio or unit-load drift check), decision
(SWAY_PREVENTED braced k per TS 500 7.14–15 vs SWAY_PERMITTED envelope), and fail-closed
default (missing evidence → conservative envelope + HOLD). Both branches already exist in
`column_engine/ts500_column.py` and `engineering/column_effective_length.py`; the gap is
classification evidence, not arithmetic. Coupling: a braced (non-sway) claim loads the
basement walls with the storey shear, so it cannot be accepted before the wall
full-qualified design chain (S5) advances; sequence S3 memo → S5 wall qualification →
classification switch with rule card and negative tests.

**Method upgrade (from Drive `sway1.docx`, verified 2026-12-20):** the reference procedure
classifies sway **per storey and direction numerically**: `Q = 1.5·(Δd/h)·(ΣNd/ΣVf)` with
`Q ≤ 0.05 → SWAY_PREVENTED`, else `SWAY_PERMITTED`, using average relative drift, total
design axial load and total design shear at the critical combination, plus ΣNk (sum of
column buckling loads) and storey βs; then per-column G_bot/G_top → k → Ncr → β chain.
This is already implemented as `ts500_column.sway_phi_reference` (`SWAY_PHI_LIMIT = 0.05`).
S3 therefore becomes **computable offline from existing captured demands**: compute Q for
the +0.00 storey in both directions from signed native rows (critical combination identified,
not assumed), corroborate with the wall-enclosure topology, and document the per-column
k/β chain. The example itself shows one storey-direction Q = 0.057 → Permitted: the
classification is numerical, never blanket. Wall-qualification coupling (S5) still applies.

**Pipeline-bound landing path (single-owner discipline; round-3 Q table is investigation
evidence only, see `S3_SWAY_DATA_MAP_20261220.md`):**
1. Capture fix (S6-early): resolve `live_model_basename` through the model profile so
   `story_second_order_capture` accepts the actual source copy (R08 MISMATCH root cause);
   capture the Q operand tables in the same session with restoration proof.
2. Owner extension: extend the existing R08/second-order owner family with a per-storey Q
   stage (same-combo/same-step operands, complete compression-member scope), gated by the
   S2 rule card (TS 500 7.13 / 7.6.2.1 bindings, drift-population semantics); unqualified
   operands → conservative envelope + HOLD.
3. Sealed replay: one fresh full capture + `EnginePipelineRunner` replay; the per-storey
   sway class feeds `column_effective_length` → PMM magnification → column gates → report;
   the five basement columns are recalculated, not patched.
4. Acceptance: rule card + negative tests + new evidence ID + supervisor review; only then
   is the classification a reportable engineering result. `formal_release` stays NOT_READY.

**Status (2026-12-22):** Steps 1–2 landed at `3598a10` (`EV-S3-SWAY-CAPTURE-AND-Q-OWNER-20261222`): `.EDB` ↔ `.$et` safe-copy stem matching (`story_second_order.py`, `story_second_order_capture.py`), optional `r08_configuration` (`live_etabs.py`), and non-G2 `engineering/story_sway_index.py` calling `ts500_column.sway_phi_reference` read-only (always HOLD, near-limit flag, `MAX_ONLY` rejected); `2,170/2,170` offline Python + 12/12 CJS + Golden PASS. Steps 3–4 gated on S2 sway rule card + S5 wall qualification + fresh full capture.

### S4 — P1-B SLS root cause (read-only; worker drafts comparison tables)
297/657 beam deflection exceedances (ratios 2.2–2.7×; limit ≈ L/480 observed) + 21 slab
deflection / 4 crack. Determine: adopted limit basis vs TS 500 Table 13 (L/240 etc.),
I_eff / cracked-section / continuity assumptions, SLS combination and long-term factors.
Cross-check against Drive `example_reports/` and `Bina Hesap.xlsx`. Depends on S2 rule cards
for any limit change. **Deliverable:** root-cause memo + scoped correction proposal
(source-side vs acceptance-side), preserving all 297+21+4 in the denominator until closed.

**Status (2026-12-22):** Root-cause memo delivered at `2e45875` (`EV-S4-SLS-ROOT-CAUSE-MEMO-20261222`, [`S4_SLS_ROOT_CAUSE_20261222.md`](S4_SLS_ROOT_CAUSE_20261222.md)). Zero production arithmetic changed; `297+21+4` preserved. Next: S4-A (acceptance applicability / `480→240` with `GE-CHK-138` reconciliation) and S4-B (continuous-span / actual-rebar / real-displacement SLS inputs).

### S5 — P1-C closure inputs (mixed; acquisition only with explicit authority)
Verified H_N as PROJECT_INPUT (1.4 TpA), R03 modifier basis (24/35 100/30 combos),
A2/A3 floor outlines at +4.50/+14.50, B3 receivers (C70/C71/W22), wall full-qualified
design chain (0/320), V26 remaining 8 fails, `analysis_generation_proven` single-generation
proof. **Gate:** Stage 1 + Stage 2 acceptance items in WORKER_PLAN turn green with evidence.

### S6 — Stage 3 model independence (AUD-04; largest refactor, after S1)
Move `RSX/RSY/LC_LL/C29/joints/model hashes` into `config/model_profiles/` + `config/combo_books/`;
kernels read resolved role mappings only; CI grep gate over `src/` for bare project literals.
Second unrelated EDB (candidate sources: Drive `proje_guncel_kod/` or user-provided) through
the full adapter + TBDY/TS500 pipeline. Also schedule the single-report-owner repair
(engineer_summary projects sealed results only; seal decoupled from HTML formatting) here
or as S6a — it is a Stage 1/3 integrity prerequisite, not cosmetic.
**Gate:** same pipeline passes on differently-named model; both reports project identical numbers.

**Status (2026-12-20):** S6-early slice 1 delivered at `6ab0a9f`
(`EV-S6E-CASE-ROLE-RESOLUTION-20261220`): `engineering/case_roles.py` fail-closed resolver
(reference-family Mode A template + strict Mode B declarations), `story_pdelta` wired through it,
template path byte-identical (pinned digest), differently-named second model reproduces identical
theta, invalid/missing declarations HOLD; 2,084/2,084 offline PASS. Scope decision: extend the
existing `candidate_model_contracts` consumer_roles / `analysis_setup` case_roles machinery rather
than a parallel skeleton; `config/model_profiles/` + `config/combo_books/` files land together with
their consumers in slices 2+ (no dead skeleton). Slice 2 delivered at `8aebcb7`
(`EV-S6E2-NORMATIVE-GATE-AND-DEFAULTS-20261220`): normative spectrum identity gate wired (Mode B
second model identical arithmetic, fail-closed declarations), resolver moved to leaf
`tbdy_next/case_roles.py`, CLI/acquisition defaults centralized on the template constant, drift gate
forbids bare literals in all 8 wired files; 2,091/2,091 offline PASS. Slice 3 delivered at `1573ce4`
(`EV-S6E3-CAPTURE-ROLE-CHAIN-20261221`): capture-side R08 (`story_second_order` capture-bundle +
mass-source + scope) and the deep VS04/VS06 receipt chain (`spectrum_reconstruction`,
`diaphragm_linkage`, `base_shear_screening`, `r05_story_irregularity`, `effective_drift_readiness`)
plus the VS05/VS06 helpers they consume (`story_delta`, `story_slot_ledger`, `story_physical_source`,
`soft_story_b2`) resolve through the resolver; Mode A byte-identical (10 frozen digests), Mode B
second model identical arithmetic, fail-closed declarations; `story_slot_ledger` primary_direction
now role-based; dead r05 `CASE_DIRECTION` removed; `basis_probe`/`story_second_order_capture`
confirmed already role-independent; drift gate extended to all 10 wired files; 19 new tests,
2,110/2,110 offline PASS. Slice 4 delivered at `b22eff5` (`EV-S6E4-C29-CALIBRATION-20261221`):
the original-building C29 reference-fixture identities (stack 225/142/64, joints 934/40/6/25,
connected-beam IDs, hoop offsets) and the `g2_contract` embedded EDB/reference seals centralized
in the single declaration site `tbdy_next/c29_calibration.py`; `c29_joint_detail` and `g2_contract`
read it (Mode A byte-identical, neither kernel G2-fingerprinted so sealed digests survive); drift
gate forbids bare C29/EDB literals in both kernels; 4 new tests, 2,114/2,114 offline PASS. C29 is a
frozen reference fixture (like kompakt_b), not a generic profile. Slice 5a delivered at `cedfd53`
(`EV-S6E5A-CAPTURE-REPORT-ROLES-20261221`): 7 capture/report-side files wired (live_etabs,
engineering/live_column, phase2_supplemental_capture, engineering/phase2_supplemental_binder,
drift_site, archived_source_bridge, engineer_summary_report) via resolver/template; Mode A
byte-identical, Mode B report projection + fail-closed; drift gate extended; 6 new tests,
2,120/2,120 offline PASS. **Slice 5b delivered (`d8c3a49`, `EV-S6E5B-VALIDATORS-AND-THREADED-ROLES-20261222`):** 8 deep validators and threaded kernels wired (`earthquake_combinations`, `engineering/column_mat_support`, `engineering/transition_design_trace`, `engineering/wall_interface_transfer`, `live_source_pipeline`, `r04_offline_evidence`, `vs05_d4_source_authority`, `vs06_drift_scenario`) with drift gate + behavioral tests. Combined full offline gate at `4b6c963`: `2,150/2,150` Python (skipped=2) + 12/12 CJS + Golden (44 records) PASS. **Combo-book profiles delivered (`1713ea7`, `EV-S6-COMBO-BOOK-PROFILES-20261222`):** `config/combo_books/etex_tbdy2018_v1.json` + Mode A/B fail-closed validator/resolver in `design_assignments.py` & `analysis_setup.py`; real `combos.xlsx` qualified 82/82 (`0` unassigned, `6/6` upper, `5/5` lower, `10/10` envelopes, `3/3` primitives); `2,165/2,165` offline Python + 12/12 CJS + Golden PASS. **Durak 1 pre-flight audit gate delivered (`e92cca3`, `EV-S6-PREFLIGHT-MODEL-AUDIT-GATE-20261222`):** `config/model_profiles/{yeni_template_v1,etex_tbdy2018_v1}.json`, leaf `model_profile.py`, 7-check fail-closed `engineering/model_audit_gate.py`, and literal cleanup in `story_second_order`, `phase2_supplemental_binder`, `phase2_supplemental_capture`, and `engineer_summary_superstructure`; `2,179/2,179` offline Python + 12/12 CJS + Golden PASS. **Next:** Durak 2 live read-only second real EDB (`A-BLOK_E226_R1`) end-to-end + `A_BLOK` ETEX Excel numerical comparison (accounting for `ENVE_EUD-EUHD` / mixed naming).

### S7 — Stage 4 independent verification + foundations + release decision
Hand/independent cross-checks of critical outputs incl. edge cases and invalid-source
rejection (Drive `example_calcs` as references); reopen V33–V36 foundation packet on the
qualified model; then and only then evaluate `formal_release`.

## 3. Dependencies and parallelism

```
S0 ─→ S1(A ∥ B) ─→ S1(serial digest/G2) ─→ S6 ─→ S7
      S2 (parallel, after S0) ─→ S4
      S3 (parallel, read-only, after S0)
      S5 (after S3/S4 memos where decisions overlap)
```

## 4. Immediate next action

Start S0 (supervisor, cheap) and dispatch S1-A to a worker with the existing work order.
S3 memo outline can be drafted by a worker in parallel; supervisor verifies against captures.