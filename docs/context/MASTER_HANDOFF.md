# YENI master handoff · 2 December 2026

**Deliver one inspectable calculation at a time.** The engineer selects a check, reads its governing member, action, demand, limit and decision, then opens the same row in the sealed report. The active card is [V03, seismic axial compression for column 225](../supervisor/report_sprints/02.md#v03). [V01](../supervisor/report_sprints/01.md#v01) records the project drift source hold. V02 already covers the archived TS 500 combinations. The supplied plan starts from `58097b9b31d7dcb7946848fdc29af3c0bd3fd999`. [Operator brief](YENI-Yol-Haritasi.md) · [Roadmap](../supervisor/ROADMAP.md).

## Read only what the assignment needs

Read [AGENTS](../../AGENTS.md), the first checkpoint in [CURRENT_STATE](../CURRENT_STATE.md), the active task in [WORKER_PLAN](../supervisor/WORKER_PLAN.json), then the named sprint card. Check branch, worktree status, local evidence and a newer remote tip on resume. Use one scoped branch from the reconciled baseline. The recipe and golden bank supply independent examples. Private source and receipt bytes ordinarily live on the workstation. A hash identifies what to look for.

| Capability on the inspected baseline | Evidence and limit |
| --- | --- |
| Drift in workbench 3.1 | Example 6 p18 and example 1 p20 have 48/48 compared, 47 agree. Preserve the P531 exception. Project concurrent spectral pairs verified: zero. |
| Column axial compression in 4.3 | 957/957 original-building member/combination pairs from 7,638 native rows. TS 500 scalar compression only. Governing 225 / Grav_Ult / 3,240.4658 kN / 13,440 kN. Independent generation certification and the separate seismic demand remain open. |
| Opening transfer in 7.21 | Four shell witnesses, 0/6 crossing ends, 0/4 internal ends. Signed shell subtotal FX +25.076 kN. Complete residual unknown. W22 and W23 retain separate holds. |
| Whole building | Prior same-source replay covers 93,841 assigned beam force rows on 180 beams. C29 clashes at joints 40, 6 and 25 affect 12 ends. 27/30 wall panels scheduled. 14 wall-coupled columns and four C21–C24 confinement failures retain their recorded scopes. G6 repairs, A/B/C/D and the building replay have existing evidence. |
| Release | 12 scoped GAP closures, six partial. Local opening details, simultaneous demands, building family coverage and engineering dispositions remain open. A 112-row report and a 94-node catalogue measure different things. Engineering release is NOT_READY. |

## Architecture and source tree

Paths below are relative to the repository root. Each row identifies a point where the worker can trace one result.

| Path | Responsibility and handoff |
| --- | --- |
| `docs/engineering/reference/recipe_20261118/delivery/` | RECIPE.md specifies the method. CHECK_MAPPING.json gives 73 source/control contracts. GOLDEN_CASES.json has 73 primary examples plus 12 adapter cases. A derived benchmark has its own assumptions. |
| `src/tbdy_next/{etabs_source_gateway_windows.py,frame_force_capture.py,live_etabs.py}` | Windows acquisition. Preserve model, generation, units, selection, case, step, end and raw signed values. Offline replay reads a preserved input.source through the same calculation route. |
| `src/tbdy_next/{cli.py,web.py}` → `engineering/{cli_adapter.py,pipeline.py}` | CLI and web enter the existing EnginePipelineRunner. STAGES declares the owners and dependencies. The DAG catalogue supplies planning metadata. |
| `src/tbdy_next/{story_drift_binding.py,effective_drift_readiness.py,normative_basis.py}` | Resolve physical drift identities, qualify data and calculate the drift result. verification/drift_report.py compares the independent printed examples. |
| `src/tbdy_next/engineering/` | column_axial.py binds assigned native rows and governs scalar compression. building_design.py and building_stage_graph.py assemble the building families. opening_joint_balance.py handles the local 7.21 free body. |
| `src/tbdy_next/column_engine/` | Section, stability, PMM, transverse, beam and joint kernels. Bind axes, physical cut, design cage and concurrent demand before reading capacity. |
| `src/tbdy_next/{receipts.py,history.py,engineering/pipeline_snapshot.py}` | Persist source, method fingerprint, results and report evidence. Reopen a sealed result by run identity. A new calculation produces a new run. |
| `src/tbdy_next/{reporting.py,static/workspace.js}` | Project the sealed row into the workbench and printable HTML. The display ID, recipe check ID, physical result key and DAG node have different meanings. |
| `tests/`, `tools/`, `docs/{ENGINEERING_GAPS.yaml,VERIFICATION_LEDGER.json}` | Regression, installed-wheel replay, independent examples, proof of exact scope and outstanding decisions. |

**Flow through one row.** (1) Freeze the expected physical members from geometry and assignments. (2) Join each source row by generation, case, step, member, element, station and side as applicable. (3) Apply units and signs once. (4) Run the existing owner with the adopted method and actual inputs. (5) Seal the decision, values and denominator. (6) Select the same row in the workbench and print. A missing or incompatible input follows the same path to a row with the missing field. A capacity-dependent consumer also needs the cage revision. Source values from an example never fill a project field.

## One-worker delivery rule

Before coding, explain the check in one sentence: which engineer's question, which source row and which numerical report row. Inspect the existing owner and latest receipt first. If the card's full acceptance already has evidence on the same scope, link the evidence and advance. For partial delivery change only the missing consumer, source or calculation.

1. Read the printed row or identified benchmark, copy field names, units, sign convention, method and precision. Each card cites the physical PDF page when one exists. Keep source-reported facts separate from assumptions of an independent calculation.
2. Freeze the applicable project roster before filtering results. Retain a governing row, failures, unavailable rows, and explicit non-applicability with evidence. At equal values use a reproducible physical key.
3. Compute the example independently by hand or a small independent evaluator. Reuse the existing product owner and feed a real project row through the ordinary pipeline. Compare intermediate quantities as well as the final value. For a printed value use the precision rule for that source; for a numerical benchmark use its specific assertion tolerance.
4. Exercise the named adverse case. Show the same signed values, units, source and verdict in UI and print. Distinguish an exceeded design limit from a software or source mismatch. Keep partial denominators visible.
5. Record one disposition: delivered at the stated scope, held for a named missing input, or covered by prior verified evidence. On a hold, record the exact retry trigger and pick the first independent eligible card in order. Retain blocked dependencies. On new proof update the existing queue, current state, affected GAP and append the scoped evidence to the ledger. The next worker should see one immediately actionable item.
6. For a code change run the affected existing tests and the repository offline and installed-wheel checks. Typical replay: `python -B -m tbdy_next.cli run-pipeline --whole-building --case Modal --source <verified-input.source> --out <new-root>`. For a drift example packet use the existing `--drift-reference <packet.json>`. Verify that reopening the result reproduces the report after the reference input is removed. Preserve the producer and source SHA. Test outcomes and engineering decisions are recorded separately.

## Recipe maintenance and project exceptions

If a report column lacks a recipe rule, add its applicability, units, grain, formula, source page, one positive, one failure and one boundary example in a versioned extension alongside the imported recipe. Link it to the existing check ID and consuming owner. Preserve the hashed November delivery and its evidence. A missing project value is a source gap; an unsupported algorithm is a method gap; a correct sealed value missing from print is a presentation gap. Fix the corresponding layer.

| Existing partial GAP | Resume condition or engineering decision |
| --- | --- |
| 006 / physical cuts | Match generation and physical face. C104 horizontal 0/76 needs its own solved results. W22 requires measured transfer at its boundary or a complete independently balanced body. |
| 009 / second order | Verify generation, restraint and method for the 14 wall-coupled columns, with a scoped independent reference. |
| 011 / detailing | Resolve proposed C29 clashes and individual opening details against actual receiving reinforcement. |
| 012 / beam ends | Keep the 12 affected ends in the denominator, trace revised beam-end detail to the shared joint and obtain scoped disposition. |
| 015 / walls | W22 0/7, W23 21/35. Missing line-end actions and dimensioned detailing are distinct gates. |
| 018 / spectral | Qualify scalar/bounded/concurrent use for each consumer. The 138 transfer exceptions retain their source and tolerance. |

[Original building status](../CURRENT_STATE.md) · [Opening body](../supervisor/audit_20261130/OPENING_W22_LOCAL_BODY.md) · [GAP register](../ENGINEERING_GAPS.yaml) · [Ledger](../VERIFICATION_LEDGER.json)

[Drift recipe extension](../engineering/reference/recipe_20261118/REPORT_ROW_EXTENSION.md) · [Historical G6 repair handoff and replay commands](https://github.com/feridunfc/YENI/blob/58097b9b31d7dcb7946848fdc29af3c0bd3fd999/docs/context/MASTER_HANDOFF.md)

## Historical source snapshot

The uploaded 46,044,960-byte build(1).zip has SHA-256 `5626a5502aec57ed3ec3c51bc4600a4443e0270f1406a1d2338356a2f3be8cda`. Its embedded HEAD and the remote baseline at inspection were `8ccd937060d86b79a34c3759884ff9a39e98c42d`. Of 687 tracked paths, 105 matched Git blob bytes exactly and the other 582 matched after CRLF normalization. The index has no staged changes. The untracked November 14 master recipe matches the historical charter digest `71aebf28114f34709f70e2ddbd02b78159ab55deed950e7c6264a4706d12960f`. Use `src/tbdy_next`. The packaged `build/lib/tbdy_next` lacks 39 of its 238 tracked files and 27 common files differ after line-ending normalization. The ZIP includes earlier private reference material and two SQLite banks. It omits the original building run's receipt directory. Whole-building replay needs that directory and its referenced blobs on the workstation.
