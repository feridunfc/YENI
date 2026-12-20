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

**Not a B-BLOK-specific pipeline: a full, model-independent TBDY engine.** Required flow:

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

### S2 — Normative provenance (worker C drafts, supervisor verifies against Drive)
Rule cards + clause excerpts + independent reference tests for: `k1` interpolation (AUD-06),
TS 500 §11.2.2 one-way thickness incl. the 1-vs-2 continuous-support branch (AUD-07),
crack-width expression and SLS divisor defaults (AUD-08). Sources: `TS500.pdf`,
`example_calcs/` on Drive. Independent arithmetic must not import production arithmetic.
**Gate:** no delivered "OK" row in these families without a rule card; missing normative
basis stays an explicit hold, not an invented clause.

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

### S4 — P1-B SLS root cause (read-only; worker drafts comparison tables)
297/657 beam deflection exceedances (ratios 2.2–2.7×; limit ≈ L/480 observed) + 21 slab
deflection / 4 crack. Determine: adopted limit basis vs TS 500 Table 13 (L/240 etc.),
I_eff / cracked-section / continuity assumptions, SLS combination and long-term factors.
Cross-check against Drive `example_reports/` and `Bina Hesap.xlsx`. Depends on S2 rule cards
for any limit change. **Deliverable:** root-cause memo + scoped correction proposal
(source-side vs acceptance-side), preserving all 297+21+4 in the denominator until closed.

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