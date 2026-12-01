# YENI master handoff · 30 November 2026

**Assignment.** One Codex worker, GPT-6.2 Astra with max reasoning. Start on the current local integration base `baseline/local_import`. The first engineering delivery is the repair and independent verification of the Faz 3 / G6 beam and C29 checks. The registered status is 12 CLOSED, 6 PARTIAL. The current audit disposition for GAP-011 and GAP-012 is **CHANGES_REQUIRED**. Supervisor approval is pending. Engineering release is **NOT_READY**.

The four repairs and the same-source building replay are complete. The repaired G6 packet holds three C29 joints and 12 incident beam ends. Both private C104 refinements have been solved and read. Their design populations are 0/76 horizontally and 76/76 vertically. The active opening work is the separate W22/1106 and W23/920 detailing and local transfer review. See the [dimensioned trials and signed cuts](../supervisor/audit_20261130/OPENING_ANCHORAGE.md). Resume at [the current queue](../supervisor/WORKER_PLAN.json), [the G6 comparison](../supervisor/audit_20261130/G6_REPLAY.md) and [the opening evidence](../supervisor/audit_20261130/REMAINING_SCOPES.md).

## Establish the working source

The first same-solution W22 local free body identifies six missing generated-line end actions at −0.750 m for `Soil_Ult`. The next source target and the two independent detailing holds are recorded in the [local equilibrium audit](../supervisor/audit_20261130/OPENING_W22_LOCAL_BODY.md).

Read [AGENTS](../../AGENTS.md), [current state](../CURRENT_STATE.md), the [active queue](../supervisor/WORKER_PLAN.json) and the [roadmap](../supervisor/ROADMAP.md). Check the local branch, HEAD, staged/unstaged and untracked changes before selecting a worktree. Inspect anything newer on the actual Windows machine. Preserve private evidence and unfinished work. Start a scoped work branch from the reconciled base.

The uploaded 46,044,960-byte build(1).zip has SHA-256 `5626a5502aec57ed3ec3c51bc4600a4443e0270f1406a1d2338356a2f3be8cda`. Its embedded HEAD and the remote baseline at inspection were `8ccd937060d86b79a34c3759884ff9a39e98c42d`. Of 687 tracked paths, 105 matched Git blob bytes exactly and the other 582 matched after CRLF normalization. The index has no staged changes. The untracked November 14 master recipe matches the historical charter digest `71aebf28114f34709f70e2ddbd02b78159ab55deed950e7c6264a4706d12960f`. Use `src/tbdy_next`. The packaged `build/lib/tbdy_next` lacks 39 of its 238 tracked files and 27 common files differ after line-ending normalization. The ZIP includes earlier private reference material and two SQLite banks. It omits the original building run's receipt directory. Whole-building replay needs that directory and its referenced blobs on the workstation.

## Original building checkpoint

| Evidence | Recorded value |
| --- | --- |
| Calculation producer | b02f3b8f39a84e346c2258d5f0cbc70a67c68575 |
| Sealed Faz 3 run | RUN-6f66a8cfdf804c10903c4605414f07d3 |
| Input SHA-256 | 10b2a06edbc656bc6e8972ec542209f8dd904cc9ee088165ab3c92f87a043033 |
| Result SHA-256 | a36e5ea2a166414ae9b61529ca711141433a0fa096f2993fd15f36a70d9f9c94 |
| Columns | 69 conditional, 14 wall-coupled holds, four C21–C24 confinement failures at 600/800 mm |
| Beams and walls | 180 conditional beams, 360 classified ends including 10 special anchorage details, 27/30 wall panels scheduled |
| Accounting | 57 families, 7,439 expected instances. Four coupling-role members evaluated. Slab, mat, diaphragm and beam serviceability scopes remain open |
| Certificates | G1–G5 scoped acceptances. The sealed G6 packet recorded closure-ready candidates. Current audit found reproducible failures in their checks |

## First work session

1. With the checkout installed editable, run `python -B docs/supervisor/audit_20261130/reproduce_faz3.py .`. Compare to [recorded observations](../supervisor/audit_20261130/observations.json). The probe prints observations. Its exit code alone conveys no engineering verdict. Run the same reproducer after each fix.
2. Commit durable negative, positive and boundary regressions in the existing Faz 3 test suite alongside the fixes. Trace their results through `engineering/building_design.py`, the G6 verifier and the print projection. Follow task order and exit criteria in the active queue.
3. Offline work can complete all four defect fixes and the report/CLI regressions. Use the existing private source for the baseline-impact comparison. Reopen the sealed old run read-only. Generate a new run through the ordinary whole-building command with the same source, case and policies. The old result hash identifies the comparison baseline. Report new producer/input/result/report hashes separately.
4. On Windows use the repo's local editable interpreter. The ordinary replay shape is `python -B -m tbdy_next.cli run-pipeline --whole-building --case Modal --source <original-input.source> --out <receipt-root>`. Resolve real paths from the archived run, verify its SHA and keep any scenario/selection settings identical. On the new run, seal its G5 evidence with `python -B tools/verify_g5_contract.py <new-run-dir> --seal`, then its G6 with `python -B tools/verify_g6_contract.py <new-run-dir> --seal`. Reopen both without `--seal` to verify them. Preserve and explain any parent-scope mismatch. The verifier's `--seal` writes evidence and belongs only on a new run. Finish with `python -B tools/test_offline.py` and the installed-wheel check prescribed in AGENTS.
5. Hand back per-member before/after data, the status of each defect, every affected report row, outstanding sources and explicit supervisor decisions. If the receipt root is unavailable, mark the original replay NOT_RUN, preserve the four offline proofs, and advance the next available offline task. Update CURRENT_STATE, the active queue, the affected GAPs and the ledger at each verified milestone.

## Boundaries for subsequent work

Keep one calculation owner and one runner for CLI/HTTP. Distinguish physical member, analysis element and cut, selected design and sealed result. Keep signed static forces and spectrum bounds separate. The project's LC_EQX is the equivalent-static reference for modal base-shear scaling. The full-building equilibrium includes wall forces; the isolated frame critical-load calculation has limited scope. Keep C21–C24 failures and the 14 coupled holds visible until each has its own evidence and disposition. The roadmap assigns one worker sequentially. Any required project design decision, new live analysis or change to the original model follows the existing authority in AGENTS.
