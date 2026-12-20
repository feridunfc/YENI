# YENI code and architecture audit — 20 December 2026

**Inspected baseline:** `baseline/local_import` at `0c46baf0191e9a28644f61430a0c2aa2c02349f4` (matches `origin/baseline/local_import`). Worktree had three untracked items: `.idea/`, `.qoderignore`, and `YENI_MASTER_HANDOFF_ENGINEERING_RECIPE_2026-11-14.md` (78,796 bytes, never committed).

**Review boundary.** Read-only source and test inspection, AST metrics, and two in-process behavioral probes run against the current checkout. The full offline Python suite was executed once in this session: `Ran 2050 tests in 593.755s — OK (skipped=1)`. No live ETABS session, no private receipt replay, no model mutation and no engineering release action were performed. This is an audit lane record, not a release gate.

**Disposition:** software regression is green; the engineering product remains `NOT_READY` and one previously claimed "fail-closed" defect is still open. The defects below are reproduced or measured in the current source; none of them is closed by this document.

---

## 1. Measured inventory

| Observation | Value | Interpretation |
| --- | ---: | --- |
| Python modules under `src/tbdy_next` | 243 | 4,530,923 bytes; `engineering/` holds 121 of them |
| Functions (AST) | 2,154 | 158 exceed 100 lines, 34 exceed 200 lines |
| Test files / test methods | 197 files, 2,047 methods | 184 `test_*.py` modules plus fixtures and helpers |
| Offline suite result (this session) | 2,050 results, 593.755 s, 1 skipped | `unittest discover -s tests`, Python 3.12.10 editable checkout |
| Distinct schema identifiers in `src/` | 204 | 12 `validate*` functions; 0 `jsonschema`/`pydantic`/`TypedDict`/`Protocol` |
| Broad `except Exception` in `src/` | 52 | `etabs_source_gateway_windows.py` (7), `frame_force_capture.py` (6), `live_etabs.py` (5), `column_r10_live.py` (5) |
| Function-level imports | 577 across 81 files | `web.py` 67, `pipeline.py` 53, `column_r10_live.py` 34 |
| Duplicated private helpers | `_digest` ×7, `_number` ×19, `_num` ×23, `_table` ×9, `finite` ×6 | No single canonical hashing or number-parsing layer |
| Production rule cards | 27 | `verification/data/RULE_CARDS.json`; all column/TBDY-7/TS500-7 domain |
| `docs/` tracked files | 226, about 10.1 MB | `VERIFICATION_LEDGER.json` alone is 1.18 MB and changed in 15 of the last 15 commits |
| Root `config/` files | 6 | Contains one rule YAML; no `model_profiles/`, no `combo_books/` |
| Local branches / `main` distance | 109 branches; `main` is 406 commits behind baseline | 298 commits since 2026-11-14 |
| `ApprovedModelProfile` / `FULL_E2E` markers | 0 / 0 | Handoff target tree and test-layer tagging were never implemented |

---

## 2. Critical engineering and logic defects

### AUD-01 (P0) — Support disposition still fails open; a "fail-closed" test enshrines it

`engineering/support_disposition.py::support_dispositions` (lines 173-186):

```python
detail_status = detail.get("status") or ""
unresolved_detail = bool(detail_status and (
    (not detail_status.startswith("NOT_APPLICABLE") and (not joints or not beam_ends))
    or (detail_status.startswith("NOT_APPLICABLE")
        and detail.get("applicability_proven") is False)))
```

Behavior reproduced in-process with the repository's own fixture (`tests/test_c29_fail_closed.py::_passing_support_inputs`):

| `detail` argument | Returned `status` |
| --- | --- |
| `{}` | `SATISFIED_IN_SCOPE` |
| `{"status": "NOT_APPLICABLE_OUTSIDE_C29_STACK"}` | `SATISFIED_IN_SCOPE` |
| `{"status": "C29_GEOMETRY_OR_CAGE_UNBOUND", "joints": [{"joint_id": "x"}], "connected_beams": []}` | raised `KeyError: 'column_id'` |

Three separate faults:
1. A missing `applicability_proven` key (None) is treated as proven; only an explicit `False` holds.
2. An empty or status-less detail contributes nothing to `unresolved_detail`, so the disposition returns PASS when every support row passes on its own.
3. `_joint_dependencies` (line 33) reads `joint["column_id"]` without validation, so a partial detail dictionary crashes instead of holding.

`docs/supervisor/WORKER_PLAN.json` records `DEC17-STATE-RECONCILIATION` as "P1 C29 fail-open defect fixed ... with negative tests". That statement is not supported by the current code. `tests/test_c29_fail_closed.py` lines 157-163 assert `PASS` for `{}` and for the key-absent detail.

**Correction experiment.** Require `detail.get("applicability_proven") is True` for any `NOT_APPLICABLE*` status; treat empty or unknown status and missing joint/beam populations as unresolved; validate required keys before reading and emit HOLD, not `KeyError`. Invert the loop at lines 157-163 to expect HOLD and add the missing-key cases.

### AUD-02 (P1) — The G2 verification contract is an append-only hash whitelist

`engineering/g2_contract.py::verify_frame_evidence` (lines 102-106) accepts **16** alternative replay digests:

```python
require(_digest(doc) == FRAME_REFERENCE_SHA256
        and _digest({**doc, "implementation_sha256": current}) in (
            PHASE2_STEEL_SCWB_FRAME_REPLAY_SHA256, ... PREVIOUS_FRAME_REPLAY_SHA256),
        "FRAME_IMPLEMENTATION_CHANGED")
```

`tests/test_bridge_g2.py:94` asserts equality with the newest constant. Commit `ba6e620` added `PHASE2_STEEL_SCWB_FRAME_REPLAY_SHA256` with the message "to fix CI offline suite". Each behavioral change grows the whitelist instead of failing the test, so `FRAME_IMPLEMENTATION_CHANGED` no longer detects implementation drift. `g2_contract.py` also embeds a raw model hash (`0ce0e970988def...`) in product source.

**Correction experiment.** One expected digest produced by an independent replay (`tools/verify_g2_frame.py`) that does not import the production arithmetic; an implementation change must fail until the cause is explained, not until a constant is appended.

### AUD-03 (P1) — Two incompatible canonical digests coexist

`physical_story_scope.py::_digest` (lines 23-25) appends `"\n"` before hashing; `engineering/design_scenario.py::_bytes`/`_digest` (lines 47-53) does not. Measured on the same payload `{'x': 1, 'y': 'tr'}`:

| Module | Digest |
| --- | --- |
| `engineering/design_scenario._digest`, `engineering/pipeline_snapshot._digest` | `6bb9b67e9179ababe3d3a49c938343eb604da0c541ad5d2b8a524d23fa73cb96` |
| `physical_story_scope._digest`, `vs05_d4_source_authority._digest` | `7cf89f02a64beb9f30c4dc176031be0728da63f57fc110a442d5354e08edaf4f` |

`earthquake_combinations.py:14` imports the newline variant. Values currently travel by copying, so no field breaks today; any verifier that recomputes a seal with the other convention rejects a valid receipt. Seven `_digest` definitions exist in total.

**Correction experiment.** One `tbdy_next/canonical.py::digest()`; delete the seven copies; add a test that hashes a nested structure containing unicode, floats and empty containers through every former entry point.

### AUD-04 (P1) — Project-specific identifiers are compiled into the product

| Hard-coded item | Location |
| --- | --- |
| `LC_LL` required as the live-load pattern name | `engineering/story_pdelta.py:91` |
| `RSX` / `RSY` required as response-spectrum case names | `engineering/story_pdelta.py:98-104`; `column_mat_support.py:14` |
| C29 column IDs `("225","142","64")`, joints 40/6/25, `HOOP_Z_OFFSETS_MM` | `engineering/c29_joint_detail.py` |
| Default CLI cases `RSX`/`RSY`/`LC_EQX`/`LC_EQY` | `cli.py:156-161` |
| Raw EDB SHA-256 | `engineering/g2_contract.py` |

Consequence: Stage 3 of `PHASE2-FULL-BUILDING-ACQUISITION` (repeat on a second unrelated ETABS project) cannot pass. On any model with different naming the pipeline either holds every family or selects a wrong scope silently. The master handoff recorded this as finding **F11** on 14 November; it is still open and has grown.

**Correction experiment.** `config/model_profiles/<project>.json` maps roles (gravity, live, X/Y response spectrum, ductile/capacity combinations) to project names; kernels accept only the resolved mapping. Add a synthetic second-model fixture with different names and a CI grep gate over `src/` for bare `RSX`, `RSY`, `LC_LL`, `C29` literals.

### AUD-05 (P1) — No schema validation; dictionary shape is convention only

204 schema identifiers, 12 `validate*` functions, no `jsonschema`/`pydantic`/`TypedDict`/`Protocol`. Stage admission is a single-field check (`pipeline.py::ArtifactContract.accepts` compares `mapping.get(field) == value`). Field renames surface as `KeyError` (AUD-01) or as silent `.get()` defaults.

**Correction experiment.** Per-schema validator functions with positive, negative and boundary cases; stage admission requires full shape, not one discriminator.

### AUD-06 (P2) — `k1` table replaced by an unsourced continuous interpolation

`column_engine/section_capacity.py::k1_factor` (lines 36-45) returns table values for 16/18/20/25/30/35/40/45/50 and `0.85 - 0.006*(fck-25)` otherwise, silently producing `k1` for concrete classes the cited table does not define (C28 gives 0.832), clipped at 0.70 and guarded only by `16 <= fck <= 50`. No rule card records the interpolation decision; F10 requested continuity, but the normative basis is not archived.

### AUD-07 (P2) — One-way slab thickness collapses one and two continuous supports into one row

`engineering/slab_thickness.py::one_way_minimum_thickness_mm` (lines 30-37) returns `max(80, l/30)` for both `continuous_supports` values 1 and 2. `docs/supervisor/phase1b_slabs_and_plan_storeys_20261215.json` reports 20 of the 27 evaluated panels have two continuous long supports, so 74% of the delivered result depends on this single branch. No rule card and no archived clause or table excerpt exist for TS 500 §11.2.2.

### AUD-08 (P2) — Crack-width formula has no clause reference and hard-coded defaults

`engineering/serviceability_checks.py::ts500_crack_width_mm` (lines 36-48) returns `1.3*(At*c)^(1/3)*sigma_s*1e-5` with no clause identifier and no coefficient provenance. `slab_serviceability_check` hard-codes `instant_span_divisor=360`, `total_span_divisor=240` and `crack_limit_mm=0.30` as signature defaults. None of these appear in `RULE_CARDS.json`.

### AUD-09 (P2) — Missing corner stress is not treated as missing

`engineering/support_disposition.py:132`: `if corner is not None and corner > 1` adds a failure, but `corner is None` adds nothing to `missing`. A support can be reported `SATISFIED_IN_SCOPE` while corner stress was never reported.

### AUD-10 (P2) — Receipts are written non-atomically and can become permanently unusable

`receipts.py:76` opens the target with mode `"x"` and writes directly; there is no temp-file plus rename and no `fsync` in `receipts.py` or `history.py`. A crash mid-write leaves a truncated file that the exclusive-create mode also prevents from being rewritten.

### AUD-11 (P2) — Broad exception handlers convert programming defects into sealed data

52 `except Exception` sites, for example five in `column_r10_live.py`, store `f"{type(exc).__name__}: {exc}"` into captured result dictionaries that are then hashed into receipts. A `TypeError` from a code defect becomes indistinguishable from a source problem.

---

## 3. Architecture and code-quality defects

| Defect | Measurement |
| --- | --- |
| Monolithic functions | `reporting.build_printable_html` 868 lines; `web.make_handler` 740 (nested class plus closures); `web.do_POST` 368; `column_r08_local_live._project_single_r08_local` 533; `column_r14_closure._evaluate_single_r14_column` 485; `c29_joint_detail.evaluate_c29_joint_detail` 479; `cli.main` 444 |
| Monolithic modules | `reporting.py` 5,188 lines / 375 KB; `column_r10_live.py` 2,404; `engineer_summary_report.py` 1,311; `etabs_model_actions.py` 1,141 |
| Circular-import spackle | 577 function-level imports in 81 files (`web.py` 67, `pipeline.py` 53) |
| Duplicated logic | 7 `_digest`, 19 `_number`, 23 `_num`, 9 `_table`, 6 `finite`; repeated blocks in `pier_seismic_shear.py:278/292/306` and `story_second_order.py:333/555` |
| Two independent report engines | `engineer_summary_report.py` imports only `html`, `math`, `typing` and `engineer_summary_superstructure` (lines 13-19); it re-derives numbers instead of projecting a sealed result. Commits `6316fa2` ("Fix 6 P0 report integrity discrepancies") and `9051db1` ("Reconcile Engineer Summary with report.html") are the cost. Contradicts the handoff section 4.1 single-report-owner rule |
| Seal tied to HTML formatting | `reporting._cell_html` (lines 2342-2366) selects decimal places by field-name regex; `web.py:366-372` verifies the print hash over HTML bytes with only a CRLF normalisation. A cosmetic formatting change invalidates a sealed print |
| Governance bloat | `docs/` 10.1 MB; generated artefacts tracked (`VS26_NUMERICAL_RESULTS.json`, `VS26_RESULTS_16phi24.html`, `offline.log`); ledger changes on every commit |
| Competing document authorities | `AGENTS.md`, `WORKER_PLAN.json`, `docs/context/MASTER_HANDOFF.md`, the untracked root handoff, and `docs/engineering/reference/recipe_20261118/delivery/RECIPE.md` (784 KB); three ROADMAP files under `docs/supervisor/` |
| Model mutation inside the product CLI | `cli.py:150-214` exposes `apply-beta-scale` and `define-section-cuts`; `etabs_model_actions.py:638,761,773,777,1196,1208` call `File.Save` and `Analyze.RunAnalysis`; `--allow-in-place` edits the active `.EDB` and analysis runs by default (`run_analysis=not args.no_run_analysis`) |
| No static analysis gate | No ruff/mypy/coverage configuration in `pyproject.toml`; CI runs unittest, Node checks and the golden replay only |
| Target layout never built | No `app/`, `acquisition/`, `model/`, `orchestration/`, `reporting/`; root `config/` has 6 files; `ApprovedModelProfile` appears 0 times |

---

## 4. Test and verification gaps

1. **Green suite, two blind spots.** `tests/test_c29_fail_closed.py:157-163` codifies AUD-01; `tests/test_bridge_g2.py:94` compares against a constant that grows with every change (AUD-02).
2. **Verification depth does not match code breadth.** `RULE_CARDS.json` holds 27 column-domain rules. Slabs (TS 500 §11.2.2, §11.4.2, crack width), beams (TBDY 7.4.x), walls, coupling beams, diaphragm transfer and foundations (V33-V37) have no rule card although 100+ modules compute them.
3. **No model-independence test.** Every fixture derives from the same project model family; Stage 3 remains open.
4. **No test-layer tagging.** Handoff section 14 requests `SRC`/`NUMERIC`/`NORMATIVE`/`LIVE`/`GOLDEN`/`FULL_E2E` labels and counts; `FULL_E2E` appears 0 times.
5. **Live paths untested in CI.** COM adapters are mocked; `analysis_generation_proven` is false.
6. **Wall time.** 593 s for the offline suite; individual tests spend more than 100 CPU-seconds and print CLI noise to `stderr` (`--etabs-pid must be >= 1`, "Verified native text export...").
7. **Nothing measures coverage.** No coverage, mutation or property tests. Independent arithmetic exists only for columns (`verification/references/column_oracle.py`).
8. **Durability untested.** No recovery test for an interrupted receipt write (AUD-10).

---

## 5. Prioritised action plan (first five steps)

1. **Close AUD-01 and invert the wrong test.** Require `applicability_proven is True`; treat empty or unknown status and missing populations as HOLD; validate keys before reading. Rewrite `tests/test_c29_fail_closed.py:157-163` to expect HOLD and add the missing-key cases. *Acceptance:* the four inputs above return HOLD.
2. **One canonical digest, no whitelist.** Introduce `tbdy_next/canonical.py::digest()`, delete the seven copies, remove the 16-entry list in `g2_contract.py:102-106` and the embedded EDB hash. *Acceptance:* one `_digest` definition; a behavior change turns the test red.
3. **Model independence.** Move `C29_IDS`, joints 40/6/25, `RSX/RSY`, `LC_LL`, `Grav_Ult/Service` and model hashes into `config/model_profiles/` and `config/combo_books/`; kernels read resolved role mappings. *Acceptance:* a synthetic second ETABS fixture with different names passes the same pipeline; a grep gate over `src/` blocks bare project literals.
4. **One report engine; decouple the seal from HTML.** `engineer_summary_*` formats only the sealed result object produced by the pipeline and derives no numbers. Print verification becomes `sha256(canonical_results_json || template_version)`; `_cell_html` formatting moves to an explicit format schema. *Acceptance:* both reports show identical numbers; a formatting change does not break the seal.
5. **Engineering closure and rule-card coverage.** Resolve the 297 beam and 21 slab deflection exceedances plus 4 crack exceedances (P1-B) and the `+0.00` `k=4.05` sway basis (P1-A); add clause-text rule cards and independent reference tests for TS 500 §11.2.2, §11.4.2, the crack-width expression and the `k1` interpolation; narrow the 52 broad handlers and make receipt writes atomic. *Acceptance:* no "OK" row reaches the report without a rule card.

---

## Appendix — status of the untracked master handoff

`YENI_MASTER_HANDOFF_ENGINEERING_RECIPE_2026-11-14.md` is not tracked by git, yet `engineering/column_gates.py:4` and `tests/test_p0_handoff_f01_f13.py:1` cite it as the mandatory recipe (`handoff-r1`). A clone cannot recover it.

Still valid and reflected in code: F01 (0.80 N0 vs TS 500 7.7), F02 (minimum eccentricity), F04 (analysis setup auditor), F07 (transverse topology), F10 (`k1` continuity). Finding F11 (over-adaptation to `kompakt_b` names: `RSX/RSY/LC_WDL`) remains open — see AUD-04.

Stale or contradicted: the header policy `COMMIT=HOLD · PUSH=HOLD · MERGE=HOLD` versus 298 commits since 14 November and a synced baseline; references to `main=49f25f9`, `docs/recipe73-source-dag-20261113=9f876303`, PR #6/#7, `YENI_R07_R09`, the 8767 server and the 18-GAP register; the proposed target tree in section 15 was never built; the section 4.1 single-report-owner rule is violated by the second report engine; section 14 test-layer tags are absent.

Recommendation: move the file under `docs/archive/` with a superseded header pointing to `WORKER_PLAN.json` and `docs/engineering/reference/recipe_20261118/delivery/RECIPE.md`, or delete it and repoint the two code and test citations. Leaving an untracked authoritative recipe in the repository root is the cheapest defect to fix and the easiest to keep tripping over.
