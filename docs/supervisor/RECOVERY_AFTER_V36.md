# Recovery after V36 · single-worker dispatch

Decision baseline: `d8621141`, 3 December 2026. V37 is parked. Steps 1–3 have measured results below. Step 4 is parked at the recorded joint trial. [Two-way slab minimum thickness](report_sprints/06.md#chk-149) (`CHK-149`) is delivered in workbench 8.2 and `#slab-minimum-thickness` (`RUN-92db4817e3f948f095889e8de24d07ae`, 84/84 panels, 756/756 cells); the worker advances to [V27 · slab strip flexure](report_sprints/06.md#v27). Product release stays `NOT_READY`. The 24 delivered report cards keep their original cases, populations and receipts. One worker completes or records the blocker on one step at a time.

## Evidence that changes the order

These initial observations refer to the 3 December decision baseline. The results under each recovery step record the subsequent changes.

- In `engineering/building_stage_graph.py`, `verified_projection` visits every persisted receipt. The frozen graph has 16 registered output contracts. Passing `equivalent-static-source` to its dependency lookup on this baseline raises `KeyError`. Nine of 24 pipeline stages lack direct candidate-DAG links. Neither a link count nor report rendering establishes replay parity.
- `engineering/pipeline_snapshot.py::record_snapshot` invokes calculation functions after building evaluation, including raft contact, punching and column inventory, floor geometry, beam span flexure and equivalent-storey forces. The CLI already accepts several supplemental inputs. Preserve those public entry points and attach the inputs to their calculation owners.
- The operator's local audit reports zero current-method integrated runs among 145 local folders, a graph exception for the V36 edition, a method mismatch for the archived G6 run, and private edition scripts that copied receipts. The planning review reproduced the unknown-name lookup on the published code. Reproduce the two full runs on the owning workstation in step 1 before treating the local counts as independently corroborated. An archived method mismatch is expected when comparing different methods.
- B53/349 J has an end-specific mechanism of 281.733 kN. The 303.421 kN whole-member bound serves the shared stirrup selection. Preserve both quantities, their governing cuts and their consumers; check the governing bound against both physical ends.
- 8.1 reports 32 supports and 12 interior force checks for one gravity state. C24/220 at 929 has 60.4106% TS 500 force utilization and 62.10% V35 corner stress utilization. C21–C24 have a separate recorded confinement failure on F186. Six edge and 14 coupled supports retain individual incomplete states. Physical failure of the building is not established by these records.

## 1. Reproduce the current baseline failure

**Input.** Use a clean checkout, a clean installed package and the original read-only private inputs for `RUN-29b4e458f445462d8155f9a1b33e9024` and `RUN-874ab1d306634dde81a11c3ae1434341`. Read the existing CLI and HTTP replay tests first. Record source, method, combination, supplied packet roles, stage plan, verifier versions and expected receipt names. Preserve the archives.

**Output.** Produce one failing normal-entry regression and a compact matrix: historical method replay, current-method new calculation, current-method projection, exact first error and affected consumer. Inventory the cited private edition scripts and their actual outputs without publishing private content. Test the same-method unknown receipt separately from the historical method mismatch.

**Accept.** An independent invocation reproduces the first error or supplies a counterexample with its exact manifest. Missing private data stays explicitly pending; the graph regression is reproducible offline. Do not start a new report calculation at this step.

### Step 1 results

The V36 producer can verify the sealed input, method, stage plan and case. The production HTTP endpoint then rejects receipt 16, `equivalent-static-source`. The earlier G6 archive opens under its recorded method. Its CLI projection and HTTP projection match, the JSON export reproduces the sealed building digest, and the printed HTML is byte-identical. [Run identities, fingerprints, packet hashes and measured responses](recovery_replay_20261203.json).

| Input and consumer | First observed result |
| --- | --- |
| G6, historical method, verified HTTP replay | 200. All 17 receipts replay. |
| G6, V36 producer method, verified HTTP replay | 422 `REQUESTED_BUILDING_SOURCE_CASE_OR_METHOD_DIFFERS` before receipt validation. The source, stage plan and modal case match. |
| V36, same producer method, verified HTTP replay | 422 `'equivalent-static-source'`. `BuildingStageGraph.before` indexes the undeclared name during replay. |
| V36, fresh source checkout or installed wheel, verified HTTP replay | 422 at the method guard. Across the two checkouts, 23 Python files and two packaged configuration files differ only by LF/CRLF. The clean wheel fingerprints three packaged configurations, the producer fingerprints nine. |
| V36, current G5 command-line verifier | The G2 verifier first needs the missing `g1-contract.json`. This is a separate consumer from the verified HTTP route. |
| Same model, clean installed CLI with all five V36 input files | Exit 2, `ValueError:BUILDING_DAG_SNAPSHOT_DEPENDENCIES_CHANGED` while recording `engine-results`. The run retains 19 numbered receipts through `building-design` and the G1–G4 evidence. It ends before the terminal receipt and print. |
| Same model and installed wheel, fresh CLI with the original G6 inputs | Exit 0 with 17 receipts. Verified HTTP returns 200. CLI and HTTP stage projections match in full, the exported building matches and the printed HTML matches byte for byte. The new run and the V36 edition have the same `building_design` digest. The new run has no raft contact, punching or column inventory result. |
| Public synthetic floor packet, fresh CLI followed by verified HTTP | CLI exits 0, seals the current method and produces the print. HTTP returns 422 `'floor-opening-source'` for that very run. |

Across the V36 edition and the fresh run without side inputs, 19 of 20 top-level result fields match by content. Within the differing `report_evidence` field, 31 entries match, three differ and six occur only in the edition. The manifest names all nine.

The static floor forces came from the revised `LC_EQX` and `LC_EQY` solution. The V36 edition carried both the table packet and the matching model export. The ordinary CLI accepts the tables. Its four other side-input switches write numbered source receipts before the graph is attached. At sealing, the snapshot inventory includes those four entries while the graph contains the 15 outputs it observed. The equality check rejects the inventory. The manifest identifies the model or solution for each packet and distinguishes the raft service and strength steps.

Eleven private edition scripts were traced to eleven saved prints whose hashes match their certificates. Nine scripts call the snapshot writer. The V16 and V17 scripts certify existing replay outputs. On the V36 lineage, V19 records a separate fresh calculation and then issues an edition. V34, V35 and V36 each carry predecessor stage payloads forward, add a raft source and issue a new print. V36 carries 19 nonterminal payloads into its 22-receipt edition. The private input files, scripts and reports stay in the operator archive.

#### Repeat the check

Run `python -B tests/test_whole_building_packet_replay.py -v` from an editable installation. It creates the input and output under a temporary directory and requires HTTP 200 for the run that the CLI just produced. Direct execution exits 1 at that assertion. Discovery tracks this single known failure. An unrelated rejection fails setup, and a repaired replay produces an unexpected success until the marker is removed.

For the private comparison, use `tbdy-next run-pipeline --whole-building --case Modal --source <original-run>/input.source --out <empty-root>`. For the V36 inputs add `--equivalent-static-tables`, `--floor-opening-plan`, `--raft-contact-source`, `--raft-punching-source` and `--raft-column-source` with the respective files in the manifest. Use the same installed runtime for calculation and replay. Start the production handler on loopback over the receipt root and POST `{"base_run_id": "<base>", "whole_building": true, "verified_run_id": "<run>"}` to `/api/apply-rebar-selection`. The historical G6 runtime can be reconstructed using the [producer recovery instructions](audit_20261130/G6_REPLAY.md). The historical archive pair uses the base in the manifest. A freshly sealed run can use itself as base.

## 2. Restore one authoritative run and projection

**Input.** Step 1 manifest, `EnginePipelineRunner`, `STAGES`, `BuildingStageGraph`, snapshot writer, CLI/web and G1–G6 verifier entry points. First trace equivalent-static, floor-opening and raft side inputs. Index every calculation currently performed while sealing, including conditional consumers and missing-input behavior.

**Output.** Bind each optional input to a typed, versioned source contract with its source/generation/case and applicability. Compute report quantities once in the existing engineering owners, with explicit dependencies before sealing. Derive both report and whole-building coverage from those results. Sealing serializes and validates them. A real source of another generation can be an identified reference, never a silent substitution into the physical run. Retire private receipt copying from the production path while preserving historical evidence.

**Accept.** From an empty output directory, one documented installed-package `run-pipeline --whole-building` invocation produces a fresh run. Its run ID resolves through CLI reopen and HTTP projection, and both return the same engineering rows, stage/source hashes and denominators. Account for V01–V36 with result, missing input, inapplicability or explicitly linked reference; one run can legitimately contain holds. Run G1–G6 verifiers on this run or explicit bound artifacts, retaining the expected G6 physical holds until step 4. Include missing, foreign-generation and altered-input regression cases. Historical raw seals remain verifiable with their recorded method. Any new fingerprint schema covers numerical code, adapters, units, configuration and transitive dependencies; test calculation-change invalidation separately from display-only changes.

### Step 2 results

The runner records supplied sources before their consumers. After building design, the derived-report stage calls the domain owners with the prepared model and the validated packets. The snapshot writer checks the receipt inventory, serializes the returned results and binds their hashes. Reopening by ID verifies the archived source, method, case, registry and receipt hashes.

| Quantities formerly populated while sealing | Calculation owner and scope |
| --- | --- |
| Directional second-order factors, drift reference, member drift | Story P–Δ, printed drift comparison and effective-drift owners, each with its own source |
| Assigned seismic column compression, beam span flexure | Column axial and beam flexure owners consume the assigned groups or the selected beam design |
| Vertical interfaces, opening area, plan projections | Geometry owners consume the physical storey scope and reviewed floor boundary |
| Equivalent periods and distributed storey forces | Period and storey-force owners use the analysis archive. A revised static solution also requires its readback, export and matching prior export |
| Raft service pressure, strength punching and connection inventory | Three foundation owners consume their own solution, combination and step. The inventory can use the checked punching result at its matching cut |
| V01–V36 coverage | Counts, source roles and missing inputs come from this run's owner results. The printed table and JSON export consume the same sealed rows |

On 4 December 2026, `RUN-d3cb88aab5f04ce6a44d07f5c8a89a8b` sealed 24 numbered receipts in a fresh output root. The calculation and CLI reopen both exited 0. HTTP verification, JSON export and print returned 200. The CLI and HTTP stage projections matched, as did 15 sealed evidence blocks and all 36 printed coverage rows. The cards contain 24 scoped numerical results, two linked static references and ten missing-input entries. For V36 the inventory contains 32 mat–column connections, of which 12 have a force check. Ten engineering result blocks also match the historical V36 edition by digest, including the two plan checks, distributed storey forces, contact pressure and both punching outputs.

The installed command accepts the existing file flags together:

```powershell
$inputs = @(
    '--equivalent-static-tables', $tables, '--equivalent-static-readback', $readback, '--equivalent-static-export', $revisedDeck,
    '--floor-opening-plan', $floor, '--raft-contact-source', $contact, '--raft-punching-source', $punching,
    '--raft-column-source', $connections, '--drift-reference', $printedDrift, '--drift-member', $memberRequest
)
tbdy-next run-pipeline --whole-building --case Modal --source $source --out $emptyRoot @inputs
tbdy-next reopen-pipeline --out $emptyRoot --run-id $runId --case Modal
```

For the HTTP check, use that run ID for both `base_run_id` and `verified_run_id` in a whole-building POST to `/api/apply-rebar-selection`. Export from `/api/export-checks` and print from `/report/print` with the same `run_id`. The [Step 2 manifest](recovery_replay_step2_20261204.json) records the exact inputs by hash, source roles, numerical method, report and gate outcomes.

## 3. Propagate physical failure to the support and building decision

**Input.** Same-run column/end/joint/mat key, confinement result, punching point and reinforcement revision. Include affected C21–C24/F186 and one unaffected support. Resolve C29 joint/end dependencies in the same status model.

**Output.** Show the individual gravity punching result, confinement reason, geometry and governing overall disposition together in 8.1, print and building summary. Display calculation scope separately from support acceptance. Distinguish failed checks, missing inputs and proposed reinforcement. At C24 retain the computed gravity ratios and the recorded 600 mm available versus 800 mm required. Block an overall accepted support while a mandatory applicable check fails. Record the 50 mm / Ø20 at 150 mm layout as the proposed revision and keep original model preferences traceable.

**Accept.** Automated assertions on C24 and the unaffected support agree across reopened JSON, screen, print and summary. A known failure cannot be lifted by a passing gravity check. A missing input remains a hold. Positive and adverse fixtures exercise propagation without falsely failing unaffected members. Link this implementation to TBDY §7.3.4.1 (confinement continuation); §7.3.4.2 describes the column middle region.

### Step 3 results

The compact model run produced 32 support decisions for `Grav_Ult / Single Value / 0`. Four supports fail foundation confinement, 21 are held and seven satisfy the recorded checks. All 32 punching rows reproduce the previous run. Each support uses its own column end, node, mat, load step and reinforcement revisions.

| Support · I end | Gravity force use | Corner stress use | Mat depth / required | Governing support result |
| --- | ---: | ---: | ---: | --- |
| C21/217 · 926 · F186/9A | 59.33% | — | 600 / 800 mm | FAIL |
| C22/218 · 927 · F186/9A | 59.80% | — | 600 / 800 mm | FAIL |
| C23/219 · 928 · F186/9A | 60.34% | — | 600 / 800 mm | FAIL |
| C24/220 · 929 · F186/9A | 60.41% | 62.10% | 600 / 800 mm | FAIL |
| C34/231 · 944 · F185/2 | 29.51% | — | 900 / 800 mm | SATISFIED_IN_SCOPE |
| C29/225 · 934 · F185/2 | 40.83% | — | 900 / 800 mm | HOLD · upper joint 40 |

At C24 the proposed mat layout has 50 mm clear cover and Ø20 bars at 150 mm in both directions on both faces. It gives a punching depth of 530 mm. Confinement requires the transverse reinforcement to continue into the foundation by at least the smallest column dimension. For this 800 mm column the recorded 600 mm mat is 200 mm short. The source model's general slab preferences specify 15 mm top and bottom cover, size 18 and inner layer B. These settings and the proposed layout have separate provenance. [TBDY 2018 §7.3.4.1](https://web.itu.edu.tr/yamanhak/ders/uyg/e-deprem.pdf#page=136).

At the three C29 joints the signed minimum bar clearances are 40 (-24.5 mm), 6 (-23.0 mm), 25 (-22.0 mm). The 12 incident ends are held on their joint detail. At the 12 opposite ends the recorded anchorage checks pass within scope. The corresponding beam selections remain held. C29/225 meets the foundation checks at 934 and inherits a separate hold from its upper joint 40. The building physical disposition is `FAIL` and project release is `NOT_READY`.

The installed CLI sealed and reopened the run. The verified HTTP endpoint returned 200. Headless Chromium selected all 32 supports in screen 8.1 and checked the eight support fields against the sealed calculation records, the printed report and the building summary (256 cells). It also matched all three joints and 24 beam ends. The independent two-storey frame replay passed. G6 retains both physical holds. [Run, selected revisions, surface and gate evidence](recovery_support_step3_20261204.json).

## 4. Repair and verify C29, then seek G6 disposition

**Input.** Joints 40/6/25, the 12 incident and their 12 remote ends, selected bar revisions, fabrication geometry, anchorage and clearances. Use the old negative clearances as negative controls. Confirm whether coincident bar ends in the model represent one continuous bar or separate bars requiring a physical lane, layer, splice or development detail.

**Output.** A realizable, dimensioned detail with dependency invalidation into beam ends, columns, joints, selection and building summary. Recheck anchorage, cage fit, all affected demand/capacity consumers and remote ends after a cage change.

**Accept.** Independent swept-bar/segment distance and development checks pass applicable tolerances with no unresolved clashes; the targeted G6 checks, full contract replay and new single-run summary agree. Archive the unrepaired failure as a regression. Submit GAP-011/012 for scoped supervisor acceptance only after all their criteria pass. 14/18 is conditional on both decisions. Unrelated engineering holds survive.

### Step 4 reinforcement revision

Twelve beam upper-steel checks satisfy the quarter-area requirement using two continuous bars per member. Four corner bars per C29 member 225, 142 and 64 move 7 mm inward in each axis. Signed nominal hoop bend clearance changes from -7.042 to +2.858 mm. The independent section check covers 27 signed static cuts. The three trial joint layouts still have 19, 18, 18 straight interferences. The recorded beam reinforcement is six 2Ø20, two 2Ø16, two 2Ø14 and two 2Ø12 selections. At I, span and J the two upper continuous bars share the same diameter. The required area is one quarter of the larger **newly selected** support top area. Ten of the original twelve fixed 2Ø12 layouts missed that test. The 168 other beam records are unchanged. [TBDY 2018 §7.4.3.1](https://web.itu.edu.tr/yamanhak/ders/uyg/e-deprem.pdf#page=144).

The 800 × 800 mm C29 stack keeps 32Ø16 and 40 mm clear cover to the outer Ø10 hoop. Changing the four corner centres from (±342, ±342) to (±335, ±335) mm leaves the other 28 bars in each section fixed. All three storeys align. The 50 mm inside bend diameter gives a 30 mm centreline radius at (±325, ±325) mm. The nominal surface gap is 30 − √(10² + 10²) − 5 − 8 = +2.858 mm. The closest longitudinal bars have 62.811 mm of clear separation. Hook closure, fastening and placement tolerance need a physical detail. [TBDY 2018 §7.2.8](https://web.itu.edu.tr/yamanhak/ders/uyg/e-deprem.pdf#page=134).

| C29 member | Combination and step | Element / station (m) | Nd (kN) | Revised M2 / M3 (kN·m) | Radial capacity (kN·m), previous → revised | PMM utilization, previous → revised |
|---|---|---|---:|---:|---:|---:|
| 225 | Grav_Ult · Single Value 0 | 225 / 0 | 3,240.466 | -257.201 / +199.158 | 1,523.850 → 1,522.130 | 21.347% → 21.371% |
| 142 | Grav_Ult · Single Value 0 | 142 / 0 | 2,158.045 | +426.433 / +91.744 | 1,476.258 → 1,474.143 | 29.547% → 29.589% |
| 64 | Grav_Ult · Single Value 0 | 64 / 3.8 | 1,025.195 | -391.400 / -53.530 | 1,245.572 → 1,242.880 | 31.716% → 31.785% |

The separate V17 eight-element source repeats C29/142, 142-1 upper face, Grav_Ult / C29G_U_F / Step 1. At 2,159.889 kN, capacity changes from 1,450.877457 to 1,448.930008 kN·m and utilization from 17.6473% to 17.6710%. The independent revised radial difference is 0.000220 kN·m. Each comparison uses the previous and revised cuts in its own solved model.

The registered layouts at joints 40, 6, 25 have 63, 63, 65 clashes. In the separate fabrication trial, matching straight pieces and offsetting shanks leaves 19, 18, 18. The governing straight-bar pairs are joint 40 · BEAM_788_2 / BEAM_789_2 (-23.5 mm), joint 6 · BEAM_541_7 / BEAM_542_7 (-20.0 mm), joint 25 · BEAM_361_7 / BEAM_362_7 (-19.0 mm). Route and dimension the unmatched beam end bars and their anchorage or approved transitions, including the remote terminations. Detail both crosstie hooks around the longitudinal steel and outer hoop. Recheck swept bends, installation clearance and the complete cage at all three joints. Twelve incident end dispositions stay held. The twelve remote end length checks retain their individual scope. GAP-011 and GAP-012 remain open. On this new input the G6 contract stops at its reviewed-G5-parent requirement. The separate geometry and section replays above supply the measured results for this revision. In workbench 8.1 and print, 108 continuity cells and 36 column corner/PMM cells agree. [Signed selections, independent checks and report hashes](recovery_c29_steel_20261204.json).

**Phase 1D coordinated 3D closure (15 December 2026 · `RUN-0ff0b29dd4da4e50ba74630f8450a8b1`).** `coordinate_joint_beam_pair` in `src/tbdy_next/engineering/c29_joint_detail.py` routes all 12 C29 beams across joints 40, 6, and 25 into disjoint 3D lanes (`DETAILED_HOOP_Z_OFFSETS_MM`, max pitch 90.0 mm; `DETAILED_CROSSTIE_OFFSETS_MM = (-11, +11) mm`), anchors `600 → 400 mm` Y-beam outer bars with standard 90° vertical hooks inside the confined `800 × 800 mm` core (`a = 705 mm >= 0.4 l_b`, `b >= 12 d`), and models all `216` axis-aligned TBDY §7.2.8 crosstie wrap and `80 mm` return legs per joint while keeping legacy uncoordinated checks as negative-control regressions. All three joints achieve `0` clashes (`372 / 374 / 378` segments, `+1.0000 mm` minimum non-bearing clearance, `+2.8579 mm` corner hoop clearance, `outstanding = []`), `c29_joint_detail` promotes to `C29_3D_DETAIL_AND_12_BEAMS_VERIFIED_CANDIDATE` (`24/24` ends, max axial-box utilization `0.9773`), and `support_dispositions` advances joints `40/6/25`, `24/24` C29 beam ends, and `C29/225` at `934/F185` to `SATISFIED_IN_SCOPE` while preserving the `4 FAIL` (`C21–C24/F186`) foundation continuation failures. Independent G6 `_critical_joint_clearances` and `_audit_gap_011` pass; `beam 354` retains its separate `SPECTRAL_BOUND_REVIEW_REQUIRED` (`GAP-018`) status on `0df7e68d` and full G6 parent chaining remains bound to the reviewed G5 parent pending Phase 2 full-building re-acceptance ([Phase 1D manifest](phase1d_c29_joint_detail_20261215.json), `EV-REPORT-PHASE1D-C29-JOINT-DETAIL-20261215`).

## 5. Qualify the design model and acquire the shared packet

**Policy effective immediately.** Keep kompakt_b immutable as a regression and diagnosis fixture. Use the responsible engineer's designated full-building revision for production scope. Verify the occupied +14.50 m floor from the physical census, full-building source hash, model/analysis generation, storey roster, support and mat stiffness, self-weight accounting, loads, materials, soil parameters and adopted reinforcement. Document whether UX/UY restraints and zero mat self-weight represent an intended idealization, a compensated load or a revision request. Changes to a design model require an approved new revision. Keep model preferences and proposed design choices separate.

**Accept.** After the profile is approved, use one acquisition plan per compatible solution generation. Capture static ULS, SLS and seismic combinations, scale and sign histories, local axes, member and shell cuts, directional strip moments, contact reactions and displacements, support/edge/opening and reinforcement geometry, service inputs and diaphragm cut forces. Bind external geotechnical limits and drawing evidence separately. Freeze expected physical populations before computing; the full building determines its own counts. A second capture is legitimate for a missing state or revised solution.

## 6. Seismic checks, strips and coverage

- First qualify one full-model support for seismic punching. Select applicable signed combinations and D under the adopted method, preserve vertical/horizontal basis, scaling and contemporaneous soil action. Verify how a spectral envelope can support the adopted demand; mixing independent component peaks as a single signed vector is inadmissible. Retain missing branches as holds. Test both directions/signs and demand/resistance per applicable support; report governing combination and the family population. Extend mat flexure with its separately justified ULS combination envelope.
- Resume V37 only with the official pipeline and qualified full-model strip inputs. One physical strip, width, local direction, tension face, combination, Md, required/provided As and resistance must survive reopening. Whole-mat coverage requires the applicable two directions, both faces and the loads in scope. Reuse the shared packet for V27–V32. V08, V22, V25, V33 and V34 retain their existing source-specific holds.
- Join the 94 candidate nodes, G4 families, 73 recipe IDs and 37 report cards through actual owners, receipts and physical keys; allow many-to-many mappings. Publish expected/evaluated/passed/failed/held/not-applicable by family with overlap and counting rules. Validate task pointers against the queue and keep historical evidence timestamps intact.
- For C104/W21–W23 predeclare the common physical cut, force/moment transport, external actions, tolerance and anchorage evidence. Assess integrated resultants under mesh refinement. Preserve missing horizontal combination rows and crossing-end forces. A qualified integral result does not qualify a local reinforcement detail. Repeat a complete supported workflow on an independent building.

**Release.** Record software replay, per-check engineering results and project-level review separately. A clean software run can correctly return a failed detail. Reference sections: TBDY §§4.4.2–4.4.4, 7.3.4.1, 7.11.7–7.11.9 and applicable foundation provisions, to be reconciled against the adopted project edition. [Regulation text](https://web.itu.edu.tr/yamanhak/ders/uyg/e-deprem.pdf) · [G6 audit](audit_20261130/G6_REPLAY.md) · [V35/V36 evidence](report_sprints/07.md#v36-project) · [Worker queue](WORKER_PLAN.json).
