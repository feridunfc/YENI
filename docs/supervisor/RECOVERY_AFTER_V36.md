# Recovery after V36 · single-worker dispatch

Decision baseline: `d8621141`, 3 December 2026. V37 is parked. Start with recovery step 1 in a clean worktree. Product release stays `NOT_READY`. The 24 delivered report cards keep their original cases, populations and receipts. One worker completes or records the blocker on one step at a time.

## Evidence that changes the order

- In `engineering/building_stage_graph.py`, `verified_projection` visits every persisted receipt. The frozen graph has 16 registered output contracts. Passing `equivalent-static-source` to its dependency lookup on this baseline raises `KeyError`. Nine of 24 pipeline stages lack direct candidate-DAG links. Neither a link count nor report rendering establishes replay parity.
- `engineering/pipeline_snapshot.py::record_snapshot` invokes calculation functions after building evaluation, including raft contact, punching and column inventory, floor geometry, beam span flexure and equivalent-storey forces. The CLI already accepts several supplemental inputs. Preserve those public entry points and attach the inputs to their calculation owners.
- The operator's local audit reports zero current-method integrated runs among 145 local folders, a graph exception for the V36 edition, a method mismatch for the archived G6 run, and private edition scripts that copied receipts. The planning review reproduced the unknown-name lookup on the published code. Reproduce the two full runs on the owning workstation in step 1 before treating the local counts as independently corroborated. An archived method mismatch is expected when comparing different methods.
- B53/349 J has an end-specific mechanism of 281.733 kN. The 303.421 kN whole-member bound serves the shared stirrup selection. Preserve both quantities, their governing cuts and their consumers; check the governing bound against both physical ends.
- 8.1 reports 32 supports and 12 interior force checks for one gravity state. C24/220 at 929 has 60.4106% TS 500 force utilization and 62.10% V35 corner stress utilization. C21–C24 have a separate recorded confinement failure on F186. Six edge and 14 coupled supports retain individual incomplete states. Physical failure of the building is not established by these records.

## 1. Reproduce the current baseline failure

**Input.** Use a clean checkout, a clean installed package and the original read-only private inputs for `RUN-29b4e458f445462d8155f9a1b33e9024` and `RUN-874ab1d306634dde81a11c3ae1434341`. Read the existing CLI and HTTP replay tests first. Record source, method, combination, supplied packet roles, stage plan, verifier versions and expected receipt names. Preserve the archives.

**Output.** Produce one failing normal-entry regression and a compact matrix: historical method replay, current-method new calculation, current-method projection, exact first error and affected consumer. Inventory the cited private edition scripts and their actual outputs without publishing private content. Test the same-method unknown receipt separately from the historical method mismatch.

**Accept.** An independent invocation reproduces the first error or supplies a counterexample with its exact manifest. Missing private data stays explicitly pending; the graph regression is reproducible offline. Do not start a new report calculation at this step.

## 2. Restore one authoritative run and projection

**Input.** Step 1 manifest, `EnginePipelineRunner`, `STAGES`, `BuildingStageGraph`, snapshot writer, CLI/web and G1–G6 verifier entry points. First trace equivalent-static, floor-opening and raft side inputs. Index every calculation currently performed while sealing, including conditional consumers and missing-input behavior.

**Output.** Bind each optional input to a typed, versioned source contract with its source/generation/case and applicability. Compute report quantities once in the existing engineering owners, with explicit dependencies before sealing. Derive both report and whole-building coverage from those results. Sealing serializes and validates them. A real source of another generation can be an identified reference, never a silent substitution into the physical run. Retire private receipt copying from the production path while preserving historical evidence.

**Accept.** From an empty output directory, one documented installed-package `run-pipeline --whole-building` invocation produces a fresh run. Its run ID resolves through CLI reopen and HTTP projection, and both return the same engineering rows, stage/source hashes and denominators. Account for V01–V36 with result, missing input, inapplicability or explicitly linked reference; one run can legitimately contain holds. Run G1–G6 verifiers on this run or explicit bound artifacts, retaining the expected G6 physical holds until step 4. Include missing, foreign-generation and altered-input regression cases. Historical raw seals remain verifiable with their recorded method. Any new fingerprint schema covers numerical code, adapters, units, configuration and transitive dependencies; test calculation-change invalidation separately from display-only changes.

## 3. Propagate physical failure to the support and building decision

**Input.** Same-run column/end/joint/mat key, confinement result, punching point and reinforcement revision. Include affected C21–C24/F186 and one unaffected support. Resolve C29 joint/end dependencies in the same status model.

**Output.** Show the individual gravity punching result, confinement reason, geometry and governing overall disposition together in 8.1, print and building summary. Display calculation scope separately from support acceptance. Distinguish failed checks, missing inputs and proposed reinforcement. At C24 retain the computed gravity ratios and the recorded 600 mm available versus 800 mm required. Block an overall accepted support while a mandatory applicable check fails. Record the 50 mm / Ø20 at 150 mm layout as the proposed revision and keep original model preferences traceable.

**Accept.** Automated assertions on C24 and the unaffected support agree across reopened JSON, screen, print and summary. A known failure cannot be lifted by a passing gravity check. A missing input remains a hold. Positive and adverse fixtures exercise propagation without falsely failing unaffected members. Link this implementation to TBDY §7.3.4.1 (confinement continuation); §7.3.4.2 describes the column middle region.

## 4. Repair and verify C29, then seek G6 disposition

**Input.** Joints 40/6/25, the 12 incident and their 12 remote ends, selected bar revisions, fabrication geometry, anchorage and clearances. Use the old negative clearances as negative controls. Confirm whether coincident bar ends in the model represent one continuous bar or separate bars requiring a physical lane, layer, splice or development detail.

**Output.** A realizable, dimensioned detail with dependency invalidation into beam ends, columns, joints, selection and building summary. Recheck anchorage, cage fit, all affected demand/capacity consumers and remote ends after a cage change.

**Accept.** Independent swept-bar/segment distance and development checks pass applicable tolerances with no unresolved clashes; the targeted G6 checks, full contract replay and new single-run summary agree. Archive the unrepaired failure as a regression. Submit GAP-011/012 for scoped supervisor acceptance only after all their criteria pass. 14/18 is conditional on both decisions. Unrelated engineering holds survive.

## 5. Qualify the design model and acquire the shared packet

**Policy effective immediately.** Keep kompakt_b immutable as a regression and diagnosis fixture. Use the responsible engineer's designated full-building revision for production scope. Verify the occupied +14.50 m floor from the physical census, full-building source hash, model/analysis generation, storey roster, support and mat stiffness, self-weight accounting, loads, materials, soil parameters and adopted reinforcement. Document whether UX/UY restraints and zero mat self-weight represent an intended idealization, a compensated load or a revision request. Changes to a design model require an approved new revision. Keep model preferences and proposed design choices separate.

**Accept.** After the profile is approved, use one acquisition plan per compatible solution generation. Capture static ULS, SLS and seismic combinations, scale and sign histories, local axes, member and shell cuts, directional strip moments, contact reactions and displacements, support/edge/opening and reinforcement geometry, service inputs and diaphragm cut forces. Bind external geotechnical limits and drawing evidence separately. Freeze expected physical populations before computing; the full building determines its own counts. A second capture is legitimate for a missing state or revised solution.

## 6. Seismic checks, strips and coverage

- First qualify one full-model support for seismic punching. Select applicable signed combinations and D under the adopted method, preserve vertical/horizontal basis, scaling and contemporaneous soil action. Verify how a spectral envelope can support the adopted demand; mixing independent component peaks as a single signed vector is inadmissible. Retain missing branches as holds. Test both directions/signs and demand/resistance per applicable support; report governing combination and the family population. Extend mat flexure with its separately justified ULS combination envelope.
- Resume V37 only with the official pipeline and qualified full-model strip inputs. One physical strip, width, local direction, tension face, combination, Md, required/provided As and resistance must survive reopening. Whole-mat coverage requires the applicable two directions, both faces and the loads in scope. Reuse the shared packet for V27–V32. V08, V22, V25, V33 and V34 retain their existing source-specific holds.
- Join the 94 candidate nodes, G4 families, 73 recipe IDs and 37 report cards through actual owners, receipts and physical keys; allow many-to-many mappings. Publish expected/evaluated/passed/failed/held/not-applicable by family with overlap and counting rules. Validate task pointers against the queue and keep historical evidence timestamps intact.
- For C104/W21–W23 predeclare the common physical cut, force/moment transport, external actions, tolerance and anchorage evidence. Assess integrated resultants under mesh refinement. Preserve missing horizontal combination rows and crossing-end forces. A qualified integral result does not qualify a local reinforcement detail. Repeat a complete supported workflow on an independent building.

**Release.** Record software replay, per-check engineering results and project-level review separately. A clean software run can correctly return a failed detail. Reference sections: TBDY §§4.4.2–4.4.4, 7.3.4.1, 7.11.7–7.11.9 and applicable foundation provisions, to be reconciled against the adopted project edition. [Regulation text](https://web.itu.edu.tr/yamanhak/ders/uyg/e-deprem.pdf) · [G6 audit](audit_20261130/G6_REPLAY.md) · [V35/V36 evidence](report_sprints/07.md#v36-project) · [Worker queue](WORKER_PLAN.json).
