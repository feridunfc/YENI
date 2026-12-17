# Original building calculation and local handoff

**Current task · Phase 2 (`Recovery Step 5` — single full-building ETABS acquisition).** All four Phase 1 offline slices (`1A` V22/V25, `1B` CHK-149 one-way slabs + 3-storey V10/V11, `1C` V27–V32 owner binding, and `1D` C29 3D coordinated joint detail & crosstie return hooks) are now delivered and verified on the frozen `kompakt_b` fixture (`RUN-0ff0b29dd4da4e50ba74630f8450a8b1`). Real engineering closure now moves to Phase 2: lock the full 4-storey design model (`+14.50 m` occupied, `F186 >= 800 mm` foundation continuation, approved mat self-weight & lateral base restraint) and capture all missing tables (`V08`, `V27–V32`, `V33–V37`, `±5%` signed drift) in one shared acquisition. [Phase 1D manifest](supervisor/phase1d_c29_joint_detail_20261215.json) · [Recovery Step 5](supervisor/RECOVERY_AFTER_V36.md#5-qualify-the-design-model-and-acquire-the-shared-packet).

## 15 December 2026 · Phase 1D C29 3D coordinated joint detail, 90° hooks and crosstie return paths (`REPAIR-C29-JOINT-DETAIL`)

`c29_joint_detail.py` (`coordinate_joint_beam_pair`, `DETAILED_HOOP_Z_OFFSETS_MM = (-320, -230, -140, -70, 0, 70, 140, 230, 320)`, `DETAILED_CROSSTIE_OFFSETS_MM = (-11, +11)`) now routes all 12 C29-connected beams across joints `40` (`+0.00 m`), `6` (`+4.50 m`), and `25` (`+9.00 m`) into disjoint 3D lanes with verified TS 500 straight opposite-span development, standard 90° vertical hooks inside the `800 × 800 mm` confined core for the `600 → 400 mm` Y-beam outer bars (`a = 705 mm >= 0.4 l_b`, `b >= 12 d`), and `216` explicit axis-aligned TBDY §7.2.8 crosstie wrap + `80 mm` inward return segments per joint while preserving the unrepaired legacy negative-control paths. In fresh sealed whole-building replay `RUN-0ff0b29dd4da4e50ba74630f8450a8b1` (`0df7e68d`), `c29_joint_detail` promotes to `C29_3D_DETAIL_AND_12_BEAMS_VERIFIED_CANDIDATE` (`24/24` verified beam ends, max registered axial-box utilization `0.9773 < 1.0`, `0` clashes across `372 / 374 / 378` 3D segments per joint, `+1.0000 mm` minimum non-bearing clearance, `+2.8579 mm` corner hoop clearance, `outstanding = []`). In `support_dispositions`, all three C29 joints (`40, 6, 25`), all `24/24` C29 beam ends, and `C29/225` at `934/F185` advance to `SATISFIED_IN_SCOPE` (`4 FAIL` at `C21–C24/F186` preserved, `20 HOLD`, `8 SATISFIED_IN_SCOPE`). Independent G6 `_critical_joint_clearances` and `_audit_gap_011` (`69` conditional columns, `4` foundation failures preserved, `14` wall-coupled holds preserved, tie-spacing precedence verified) pass on the sealed run; `beam 354` (`+9.00 B58`) retains its unrelated `SPECTRAL_BOUND_REVIEW_REQUIRED` (`GAP-018`) hold on `0df7e68d`, and full G6 parent chaining stays honestly bound to the reviewed G5 parent until Phase 2. CLI reopen exits `0`, HTTP returns `200` with exact print-byte parity, and headless Chrome CDP matches workbench `6.1` (`1,088/1,088` cells) and `6.2` (`3,276/3,276` cells) to print. `1,994` offline tests (one skip), `12` Node UI suites, `44/44` Golden checks, and `621` isolated-wheel tests pass. Engineering release remains `NOT_READY`. [Recovery Step 4](supervisor/RECOVERY_AFTER_V36.md#step-4-reinforcement-revision) · [Phase 1D manifest](supervisor/phase1d_c29_joint_detail_20261215.json).

## 15 December 2026 · Phase 1B one-way slab thickness (TS 500 §11.2.2) and 3-storey V10/V11 plan checks

`building_design.slab_thickness` (`SLAB_THICKNESS`, `building-design.v5`, 42/94 candidate DAG nodes) now evaluates the `27/84` rectangular four-beam one-way panels (`m > 2`) under TS 500 (February 2000) §11.2.2 (`max(80 mm, l_sn/25)` simply supported, `max(80 mm, l_sn/30)` for `1` or `2` continuous long supporting edges) while preserving all five two-way Eq. 11.1 panels (`92.818–98.261 mm`) and all 52 prior holds. In sealed compact replay `RUN-4421d45e497a401eb1fb0127c87cafe7` (exact input `0df7e68d`), `30/84` slabs satisfy minimum thickness (`5` two-way + `25` one-way: `20` with `2/2` continuous long supports and `5` with `1/2` continuous long supports; required `93.333–103.333 mm` vs `150.000 mm` assigned), `0` remain `Outside scope`, and `54` report explicit `Missing input` blockers (including `+0.00 F30/280` partial long-edge continuity at an interior opening and `+9.00 F97/71` shared corner at `F40`). In parallel, `floor_openings`, `floor_projections`, `supplemental_sources`, `report_card_coverage` and `reporting` now support multi-storey `tbdy.next.floor-opening-plan.v1` packets (while keeping legacy single-storey packets backward-compatible), extending `V10` (`A2-I`) and `V11` (`A3`) to all `3/3` physical storeys (`84` slabs, `19` voids): `+0.00 m` `36.930/806.970 m² = 4.5764%` (`741`: `5.2369% / 83.1050%`, governing `715`: `7.4813% / 50.2283%`), `+4.50 m` `48.620/661.500 m² = 7.3500%` (governs A2-I; rectangular `35.0 × 18.9 m`, `0` re-entrant corners), and `+9.00 m` `6.410/661.500 m² = 0.9690%` (rectangular `35.0 × 18.9 m`, `0` re-entrant corners); both A2-I and A3 are absent on all three storeys (`V10 = 3/3`, `V11 = 2/2` across `3/3` storeys; `26` delivered / `8` held / `2` linked across V01–V36). CLI reopen exits 0, HTTP returns 200 with exact print-byte parity, and headless Chrome CDP matches workbench `8.2` (`756/756` cells, `85` selector options) to `#slab-minimum-thickness`, `3.3` A2 (`21/21` cells) to `#floor-opening-area`, and `3.3` A3 (`36/36` cells) to `#floor-plan-projections`. 1,993 offline tests (one skip), 12 Node UI suites, 44/44 Golden checks and 620 isolated-wheel tests pass. Engineering release remains `NOT_READY`. [Sprint 06](supervisor/report_sprints/06.md#chk-149) · [Sprint 03](supervisor/report_sprints/03.md#v10-project) · [Manifest](supervisor/phase1b_slabs_and_plan_storeys_20261215.json).

## 9 December 2026 · Rectangular pier capacity-shear trace and V25 closure (CHK-144)

`building-design.v5` (`WALL_DEMAND`, `WALL_FLEXURE`, `WALL_REBAR`, `WALL_SHEAR` bound, 42/94 candidate DAG nodes) binds hardened base plastic moment intervals `(Mp)t` (`fck = 35 MPa`, `1.25 fyk = 625 MPa`, `γ = 1.0`), `1.25 (Mr)t` references, TBDY 2018 §7.6.6.3 Eq. 7.16 primary capacity-shear candidates `Ve' = βv ((Mp)t / (Md)t) Vd`, `1.2D` (solid) / `1.4D` (coupled) limit selection, Fig. 7.12c heightwise shear envelopes, web `Vr` (Eq. 7.17) and section upper limits `Ve,max` (Eq. 7.18: `0.85` / `0.65 Ach √fck`) across all four continuous rectangular pier stacks (`P2–P5`, 12 panels, `192` assigned seismic height cuts). At `P2/472` (`+0.00 m` storey, `Bottom` face at `−5.15 m`, `Crack_SeisX_Soil`, `Hw/lw = 3.54`, `βv = 1.5`), `Nd ∈ [779.04, 2095.63] kN` gives `(Mp)t ∈ [12403.00, 15123.98] kN·m` against `(Md)t = 2906.32 kN·m` (`(Mp)t/(Md)t ∈ [4.27, 5.20]`) and raw `Vd = 1023.040 kN`, yielding `Ve' ∈ [6548.874, 7985.588] kN` (`[5938.907, 6362.443] kN` under the `0.00 m` rigid-basement base `428 Bottom`, `Hw/lw = 2.25`); both intervals certify selection of the `Cap_SeisX_Soil` (`D = 2.5`) `Alt. D-limit` branch (`1784.808 kN` solid / `1975.250 kN` coupled) against `Vr = 3402.546 kN` (`52.46%` / `58.05%`) and `Ve,max = 8045.869 / 6152.723 kN` (`22.18%` / `32.10%`). Across all `768` cut–branch–type checks in fresh compact replay `RUN-9c1203507fc0423e83d837b4f6f893d1` (exact input `0df7e68d`), `192/192` rectangular cuts close in `V25` (`DELIVERED_SCOPED_RESULT`; `26` delivered / `8` held / `2` linked across V01–V36), while multi-panel basement piers (`xP1, xP2, yP1`, 17 panels) and unassigned `W26` (1 panel) stay explicit separate holds (`196` rows covering `30/30` wall panels). `GE-CHK-144` (`PB301`) and its `100 tf`, `190 tf`, squat-wall and double-`D`/cross-cut counterexamples pass; G2 two-storey frame replay reproduces every numerical field (`V25_FRAME_REPLAY_SHA256`). CLI reopen exits 0, HTTP returns 200, and headless Chrome CDP matches workbench `7.4` (`2,744/2,744` cells, plus `P2` and `P2/472` filters) to `#wall-capacity-shear`. 1,990 offline tests (one skip), 12 Node UI suites, 44/44 Golden checks and 618 isolated-wheel tests pass. Engineering release remains `NOT_READY`. [Sprint 05](supervisor/report_sprints/05.md#v25-project) · [Manifest](supervisor/v25_wall_shear_20261209.json).

## 8 December 2026 · Roof joint 413 physical geometry and V22 joint shear (CHK-128)

`column-r10-joint-geometry.v9` (`JOINT_CENSUS_GATE` bound, 38/94 candidate DAG nodes) verifies centered beam–column face offsets and 3D shear-wall `PANEL` incidence directly from the reconciled archived `.e2k` export (`3ca524d6`). At `C104/128` J-end roof joint `413` (`+4.50 m`, plan point `264`; basement walls `W21` and `W22` terminate at `1045` / `0.00 m`), centered `B60x70` roof beams `511/J` (`2+`), `512/I` (`2-`) and `517/I` (`3-`) prove `UNENCLOSED` (`γj = 1.0`, missing `3+`), `bj × h = 800 × 800 mm` and `physical_geometry_proven = true`: `V2` reproduces `Ve = 1284.125997 kN` against `Vmax = 3786.291061 kN` (`33.92%`, `Vkol = 0` across `8/8` roof cases) and `V3` gives `667.588439 / 3786.291061 kN` (`17.63%`). Across 136 beam-connected column ends (`252` joint-axis checks) in fresh compact replay `RUN-82f60d975fd44641a61b170b9e1de2c7` (exact input `0df7e68d`), `114` standalone ends (`228` axes) prove centered faces, `22` wall-coupled ends (`24` axes) stay held (`WALL_PANEL_AT_JOINT`), `64/252` roof axes close in `V22` (`DELIVERED_SCOPED_RESULT`; `25` delivered / `9` held / `2` linked across V01–V36), `164` interior axes retain their `Vkol` screening hold, and C29 joints `40, 6, 25` retain their bar-clash holds. `GE-CHK-128` (`SB201`) and its two-sided / `1.7` counterexamples pass; G2 two-storey frame replay reproduces every numerical field (`V22_FRAME_REPLAY_SHA256`). CLI reopen exits 0, HTTP returns 200, and headless Chrome CDP matches workbench `6.1` (`1,088/1,088` cells) and `6.2`/`6.3` (`3,276/3,276` cells per check) to `#joint-confinement` and `#beam-column-joint-shear`. 1,985 offline tests (one skip) and 613 isolated-wheel tests pass. Engineering release remains `NOT_READY`. [Sprint 04](supervisor/report_sprints/04.md#v22-project) · [Manifest](supervisor/v22_joint_shear_20261208.json).

## 5 December 2026 · Sprint 06 slab, serviceability and diaphragm owners (V27–V32)

`slab_flexure`, `serviceability_checks` and the `diaphragm_linkage` transfer cut run inside `building-design.v4` (37/94 candidate DAG nodes bound). GE-CHK-150 (DB212 + BENCH-SLAB-TENSOR-01), GE-CHK-152 (DB315 + BENCH-CRACK-01), GE-CHK-138 and GE-CHK-153 reproduce in 26 focused unit tests. The compact-archive replay `RUN-b071d56cf1f3489da9ad1eebb7398323` reuses the exact CHK-149 input `0df7e68d` and seals explicit holds: 0/84 slab strip flexure, 0/84 slab SLS, 0/180 beam SLS and 0/3 diaphragm transfer, every row naming its missing shell/SLS/section-cut source in workbench 8.3, 8.4, 5.5, 8.5 and the sealed print. V27–V32 leave `PLANNED` as `HOLD_MISSING_INPUT` with frozen denominators; the CHK-149 5/27/52 thickness scope is preserved. The G2 frame gate is re-verified by independent replay (`SPRINT06_FRAME_REPLAY_SHA256`; every numerical field reproduces). 37 focused tests, 1,976 offline tests (one skip) and 611 isolated-wheel tests pass; CLI reopen exits 0. Engineering release remains `NOT_READY`; project design awaits the Phase 2 single full-building acquisition. Milestone integrated to `baseline/local_import` and pushed to GitHub (implementation `62c78cb`, records `711154a`); remote ref verified and `work/sprint06-slabs-service-diaphragm` published. [Sprint 06](supervisor/report_sprints/06.md#v27) · [Manifest](supervisor/sprint06_v27_v32_20261205.json).

## 5 December 2026 · Two-way slab minimum thickness (CHK-149)

Production `slab_thickness` (`SLAB_THICKNESS`, `building-design.v3`, 31/94 candidate DAG nodes bound) evaluates all 84 compact-model slab objects from reconciled model geometry, beam widths, openings, edge releases and uniform gravity loads in sealed run `RUN-92db4817e3f948f095889e8de24d07ae`. Five slabs satisfy TS 500 §11.4.2 Eq. 11.1 (`+0.00` `F35/286`: 92.818 mm; `+4.50` `F35/170`: 92.818 mm and `F37/172`: 98.261 mm; `+9.00` `F35/67`: 92.818 mm and `F37/69`: 98.261 mm, all with 150.000 mm assigned), 27 are `Outside scope` (`m > 2`), and 52 report `Missing input` by exact cause (26 edge-beam support width/coverage, nine interior supports, nine non-rectangular bays, five openings, two shared `F35` corners, one missing uniform load). `D101` reproduces 117.5 mm. CLI reopen, HTTP 200 and headless Chrome selection of all 84 panels in workbench 8.2 match `#slab-minimum-thickness` on 756/756 cells; 1,946 offline tests and 581 isolated-wheel tests pass. Engineering release remains `NOT_READY`. [Sprint 06](supervisor/report_sprints/06.md#chk-149) · [Manifest](supervisor/chk149_slab_thickness_20261205.json).

## 4 December 2026 · Integrated whole-building replay, support failure propagation and C29 trial (PR #41–#44)

Recovery Step 1 reproduced the V36 `equivalent-static-source` HTTP 422 rejection and CLI snapshot mismatch. Step 2 (`PR #42`, `RUN-d3cb88aab5f04ce6a44d07f5c8a89a8b`) moved supplemental calculations into `derived-report-quantities`, added `reopen-pipeline`, and verified one 24-receipt whole-building run across CLI and HTTP 200 with all 36 V01–V36 coverage rows matching. Step 3 (`PR #43`, `RUN-7b246cafa8344f2ba085f669a2ed3719`) propagated mandatory physical failures into the 32 mat-column support dispositions (`4 FAIL` at `C21–C24/F186` for 600 vs 800 mm TBDY §7.3.4.1 confinement continuation alongside C24's 60.41% gravity punching and 62.10% corner stress, `21 HOLD` including C29/225 via upper joint 40, and `7 SATISFIED_IN_SCOPE` including C34/F185 at 900/800 mm and 29.51%) and set building physical disposition to `FAIL`. Step 4 (`PR #44`, `RUN-17686645353246198ad72f143f08ff68`) sized continuous top bars (`>= 1/4` support steel) across 12 beams and inset the four C29 corner bars by 7 mm (hoop bend clearance −7.042 to +2.858 mm), leaving 19, 18 and 18 straight-bar interferences at joints 40, 6 and 25 before operator parking (`GAP-011` and `GAP-012` remain `PARTIAL`). [Recovery record](supervisor/RECOVERY_AFTER_V36.md).

## 3 December 2026 · Raft–column punching reports (V36)

Workbench 8.1 and the sealed print show a model plan, reinforcement section and same-step calculation for each of 32 mat connections. Twelve interior TS 500 force checks are complete. C24/220 governs at 60.41%, with its V35 corner stress utilization at 62.10%. C28/224 on the other mat uses 40.62%. Six open perimeters need the biaxial resistance basis and 14 coupled supports need their combined footprint and actions. V37 resumes under the recovery plan. [Inventory and support comparison](supervisor/report_sprints/07.md#v36-project).

## 3 December 2026 · C24 punching at F186

The operator specified 50 mm clear cover. A proposed Ø20 at 150 mm each way on both faces gives 530 mm mean effective depth. In the original `Grav_Ult` step at 929 the enclosed soil carries 169.489 kN of the 2,460.914 kN column load. The governing +X/+Y corner uses 62.096% of the concrete stress limit. Workbench 8.1 and the sealed report agree in 66 cells. Seismic punching, full-mat flexural design and field installation remain open. V36 can reuse the same cut and net force for the TS 500 force-resistance check. [V35 result](supervisor/report_sprints/07.md#v35-project).

## 3 December 2026 · F186 soil pressure

V34 measured **20.414–72.518 kPa** in 581/581 nodes of F186 for `Grav_Service`. The pressure and reaction paths give the same +18,667.452 kN upward support. All sampled nodes are in compression. Workbench 9.1 and the sealed report contain the same row. Bearing utilization and the full-mat applied-action residual remain open. V35 is next for one raft-column punching perimeter. V33 retains its direct JointReact request. [V34 result and coverage](supervisor/report_sprints/07.md#v34-project).

## 3 December 2026 · Reactions at W23 / F186 joint 920

The matched solved copy gives (+115.602005, +3.381259, 0) kN at the physical joint and (0, 0, +31.104980) kN at its coincident grounded point `920~Link`. Count the latter once. Its four link ends and the independently integrated spring stiffness reproduce the same vertical force. The saved-end balance closes in all six components. The direct JointReact row at 920 is still required for acceptance. The full-equilibrium residual remains null. Engineering release is `NOT_READY`. [V33 reaction table](supervisor/report_sprints/07.md#v33-reaction).

## 3 December 2026 · W23 to F186 at joint 920

V33 traced six signed actions for `Grav_Ult / Single Value / 0` in one solved ETABS copy. The wall delivers −380.997443 kN vertically at 920. The four F186 shell ends receive −349.892463 kN. Raft minus wall is (+115.602005, +3.381259, +31.104980) kN. The three moment differences at the node are below 5 × 10⁻¹² kN·m. The six actions at the mat reference and their independent check are in the [V33 table](supervisor/report_sprints/07.md#v33-project). The remaining source is the signed joint reaction at 920 from the matching solved copy. The verified native package has the EDB and 22 companions. Full nodal equilibrium is unknown. Engineering release is `NOT_READY`.

## 3 December 2026 · B53 J-end shear

B53/349 J uses its signed Grav_Ult shear of +192.144260 kN. The governing mechanism gives Ve = 281.732528 kN against confinement Vr = 971.313671 kN (29.0053%). The two signed mechanisms, raw seismic floor and D-control coverage are visible in 5.4 and the sealed report. V22 and V25 retain their source holds. V33 is next for input qualification. Engineering release is `NOT_READY`. [V19 end row](supervisor/report_sprints/04.md#v19-project).

## 3 December 2026 · Existing evidence for V19–V26

The archived results satisfy the stated scopes of V20, V21, V23, V24 and V26. V19 needs the end-specific shear envelope at B53/349 J. V22 needs physical joint-width evidence and V25 needs the primary wall-shear candidate. The next implementation is V19 in 5.4. Engineering release is `NOT_READY`. [V19–V26 evidence and open fields](supervisor/WORKER_PLAN.json).

## 3 December 2026 · B53 span flexure

B53/349 at +9.00 m, 349-11, ObjSta 3.978182 m, ElmSta 0.341818 m. Grav_Ult Single Value 0 gives M3 = +252.754465 kN·m and bottom As = 938.506 mm². Selected 2Ø14 + 2Ø22 provide 1068.142 mm². One ordinary beam, one physical span station, both tension faces and 19/19 case/step rows from 11 assigned combinations. Workbench 5.2 and sealed print agree on 28/28 data cells. Formal compliance `NOT_PROVEN`, release `NOT_READY`. V19 is active. [V18 span cut](supervisor/report_sprints/04.md#v18-project) · [V19 card](supervisor/report_sprints/04.md#v19).

## 3 December 2026 · C29 biaxial section capacity

C29/142 · Grav_Ult · 142-1 UPPER · Step 1. Nd = +2159.888731 kN, M2/M3 = +240.566042/+87.663211 kN·m. Demand = 256.040737 kN·m, radial capacity = 1450.877457 kN·m and utilization = 17.647303%. Independent radial capacity 1450.877041 kN·m. One signed fixed-N point, governing across the member's 120 paired gravity cuts. All 32 bar positions match the independent section. Workbench 4.4 and the sealed print agree on 30/30 data cells. The adopted cage and gravity case define this result. Formal compliance `NOT_PROVEN`, release `NOT_READY`. V18 is active. [V17 section point](supervisor/report_sprints/03.md#v17-project) · [V18 card](supervisor/report_sprints/04.md#v18).

## 3 December 2026 · C29 signed column moment

C29/142 at the lower clear face on 142-1, UPPER, Grav_Ult, C29G_U_F Step 1, local M2. +231.513442 × 1.039101832 = +240.566042 kN·m. Storey βs = 1.013386550. Eq. 7.29 selects the maximum. One governing member/cut/axis, selected from 120/120 paired rows for member 142. Workbench 4.5 and sealed print agree on 40/40 data cells. Formal compliance `NOT_PROVEN`, release `NOT_READY`. V17 is active. [V16 cut](supervisor/report_sprints/03.md#v16-project) · [V17 card](supervisor/report_sprints/03.md#v17).

## 3 December 2026 · Storey second-order indicator

The six compact-model RSX/RSY Max cuts reproduce the archived indicators. Both maxima occur at +4.50 m. X gives 0.00569432 and Y gives 0.00709958 against 0.08571429. The conditional directional βII is 1 in both directions. Workbench 3.2 matches all 60 sealed cells. The source mean, seismic weight, scaling and design base still require qualification. Global code decision `NOT_PROVEN`, release `NOT_READY`. V16 is active. [V15 source and cuts](supervisor/report_sprints/03.md#v15-project) · [V16 card](supervisor/report_sprints/03.md#v16).

## 3 December 2026 · B3 support paths in the compact model

At +0.00 m the 4.000 m bottom edge of W6/428 bears on wall 472, and C1/152 continues onto column 235 at joint 758. Of 64 interfaces above the model base, 63 have direct receivers. The 3.400 m lower edge of W22/437 remains unresolved. Workbench 3.3 and the sealed report agree on all 27 cells. The B3 code decision is `NOT_PROVEN` and engineering release is `NOT_READY`. V15 is active. [V14 evidence](supervisor/report_sprints/03.md#v14-project) · [V15 card](supervisor/report_sprints/03.md#v15).

## 3 December 2026 · B2 report verified on three physical storeys

Eight directed ratios reproduce the sealed report. At +4.50 m relative to +0.00 m, RSX Max gives 2.0846 and RSY Max gives 3.2833. Both exceed 2.0. The B2 code decision remains `NOT_PROVEN` pending eccentricity, drift-mean and basement evidence. Engineering release remains `NOT_READY`. V14 is active. [V13 source rows and ratios](supervisor/report_sprints/03.md#v13-project) · [V14 card](supervisor/report_sprints/03.md#v14).

## 3 December 2026 · Conditional B1 results verified on three physical storeys

Four existing 3.3 and sealed B1 rows reconcile with the model's column and wall sections and the adopted infill. The minimum effective-area ratio is 25.54320 / 19.50900 = 1.3093 at +4.50 / +9.00 m in Y. The 0.80 threshold is satisfied throughout this scenario. Actual masonry dimensions, openings and connections remain unverified. V13 is active for B2. Engineering release remains `NOT_READY`. [V12 component check](supervisor/report_sprints/03.md#v12-project) · [V13 card](supervisor/report_sprints/03.md#v13).

## 3 December 2026 · Ground-floor A3 projections delivered

Both re-entrant corners of the V10 outline were measured in global X and Y. At +0.00 m, corner 741 gives 5.2369% and 83.1050%. Corner 715 governs at 7.4813% and 50.2283%. A3 is absent on this floor. Workbench 3.3 and the sealed report match on 18/18 data cells. V12 is active for the existing B1 adjacent-storey comparison. Engineering release remains `NOT_READY`. [Dimensioned V11 rows](supervisor/report_sprints/03.md#v11-project) · [V12 card](supervisor/report_sprints/03.md#v12).

## 3 December 2026 · A2-I delivered for the compact +0.00 m floor

The reviewed floor has 33 slab objects and seven openings including the left-hand stair and lift shafts. The opening union is 36.930 m² and the gross area is 806.970 m². Native joint tables and the text-model measurement agree to the displayed precision. The ratio of 4.5764% is below one third. Workbench 3.3 and the sealed report show the same row. V11 is active for the A3 projection dimensions on this outline. A2-II and A2-III remain open. Engineering release remains `NOT_READY`. [V10 result and sources](supervisor/report_sprints/03.md#v10-project) · [V11 card](supervisor/report_sprints/03.md#v11).

## 3 December 2026 · V08 source review and V09 A1 case maxima

V08 retains two full-base static reactions of −4,540.3019 kN in the 2 December compact solution. Its 0/2 additional factors await the cut-matched RSX/RSY modal results, applied scale history, design base and irregularity decision. V09 reused the 3.3 and sealed print rows. Five of six archived case maxima exceed 1.2. The governing RSX ratio at +0.00 m is 1.638. Separate +5% and −5% results are identified for 0/12 keys. V10 is active for one floor's A2 opening-area comparison. Engineering release remains `NOT_READY`. [V08 inputs](supervisor/report_sprints/03.md#v08-project) · [V09 rows](supervisor/report_sprints/03.md#v09-project)

## 3 December 2026 · V07 equivalent storey forces delivered

Six signed storey comparisons from the 2 December solution are in workbench 2.3 and the sealed report. In each direction the ETABS floor loads balance the −4,540.3019 kN base reaction exactly. G+nQ weights and three physical storeys give 4,974.5395 kN. Using the horizontal masses above Base and counting the empty +14.5 level for the roof increment reproduces all six ETABS forces within 0.000103 kN. The project comparison retains the 434.2376 kN difference. V08 is next. Engineering release remains `NOT_READY`. [Six rows and mass comparison](supervisor/report_sprints/03.md#v07-project)

## 3 December 2026 · V06 modal mass delivered

The compact model needs the first 79 modes. The archived cumulative mass reaches 95% in X at mode 73 and in Y at mode 79. At mode 79 the shares are 96.34% and 95.03%. Workbench 2.2 and the sealed report show the selected case’s 100 modes. V07 is next. [Thresholds and significant modes](supervisor/report_sprints/03.md#v06-project)

## 2 December 2026 · V05 equivalent-static periods delivered

Both compact-model static patterns in the 2 December ETABS solution read USER 0.470 s. The first-mode entry note in workbench 2.2 and the sealed report applies regardless of direction. The owner reports 0.557 s for mode 1 of the full model and explains that one storey and several members were removed to shorten solution time. The next card is V06, modal mass participation. [Two current settings and reference check](supervisor/report_sprints/03.md#v05-project)

## 2 December 2026 · Column 225 delivered and storey weights reconciled to the base reaction

Workbench 4.3 and the project report identify C29/225 at +0.00 m, Duct_SeisY, I end 0.000 m, Min step 0. Compression is 2,539.014 kN against 8,960.000 kN, or 28.34%. All 48 expected native values are present. V02 retains its 957 TS 500 comparisons. [V03 source and calculation](supervisor/report_sprints/02.md#v03-delivery)

V04 retains the verified storey weights and WGHT base reaction. Relative to FZ/g, Group All element self mass contributes −0.0153 t and the specified loads contribute +11.5699 t. Their net +11.5546 t remains physically unexplained. The available mass summaries combine the load patterns. Engineering release remains `NOT_READY`. [V04 component table](supervisor/report_sprints/03.md#v04-group-mass).

## 2 December 2026 · 3.1 project storey drift

All six primary RSX/RSY maxima on the three physical storeys satisfy the adopted 0.008 brittle-infill limit. The governing point is ETABS label 60 at +9.00 m, RSY. Its reduced displacement is 5.382 mm, effective displacement 25.116 mm and λδ/h 0.00209349 (26.17%). Workbench 2.1 supplies the DD-3 and infill inputs. Workbench 3.1 and print agree on all 66 data cells. The archived Max rows do not separate the eccentricity signs. The selected C1/72 endpoint comparison remains a separate measurement. [Inputs and six checked rows](supervisor/report_sprints/01.md#project-storeys). Next card: V03. Engineering release: `NOT_READY`.

## 2 December 2026 · V01 source hold and next V03 assignment

Workbench 3.1 and the sealed report identify the same C1/72 row at +9.00 m, RSX, requested +5%. Both physical joints (486 → 292) are mapped over 4.50 m. Only 12 of 100 modes have signed responses at both ends. The separately enveloped 6.126 mm and 9.545 mm joint displacements leave the project relative displacement and limit decision open. The two other original-building archives carry the same displacement capture. [Member row, worked example and resume condition](supervisor/report_sprints/01.md#v01).

The 48 example rows retain 47 agreements. V02 retains its delivered 957/957 TS 500 pairs. **Active: V03 / REPORT-4.3-SEISMIC** for column 225 and its assigned seismic design combinations. Engineering release stays `NOT_READY`. [V03 work order](supervisor/report_sprints/02.md#v03) · [Queue](supervisor/WORKER_PLAN.json).

## 2 December 2026 · Single-worker handoff after PR #15

Inspected baseline `58097b9`. Workbench 7.21 displays the measured shell subtotal and the unknown local residual. Its missing 6 crossing and 4 internal end records remain a project exception. The active product card is V01 / REPORT-3.1: one qualified original-building drift row, then the applicable roster. Preserve the completed 48 reference comparisons and the 957 archived TS 500 axial rows. [Operator brief](context/YENI-Yol-Haritasi.md) · [One-check work orders](supervisor/ROADMAP.md). This planning revision adds no engineering acceptance.

## 2 December 2026 · Report-led product delivery

The [roadmap](supervisor/ROADMAP.md) maps each delivery to an example page, project inputs and an observable engineering result. The first two workbench checks are effective drift (3.1) and column compression (4.3). The solved original-building archive is available. The owner-session gateway reached the single open ETABS model and rejected results because it was unlocked. OPENING remains a separate held project detail.

**Delivered numbers.** Workbench 3.1 has 8/8 and 39/40 drift reference agreements on reports 6 and 1. In report 1 p20 the published 1.92 mm and R = 6.98 give 13.4016 mm for P531, fifth storey Y −5%; the PDF displays 13.36 mm. The printed drift ratio is consistent and below 0.008. The archived project has zero verified concurrent spectral displacement pairs. Workbench 4.3 reproduces all 957 assigned column/combination results from 7,638 ETABS force rows. C29 / 225, +0.00, Grav_Ult, Single Value, object and element station zero, governs at 3,240.4658 / 13,440 kN (24.1106%). This is a scalar TS 500 Eq. (7.7) result on the preserved source. Release remains NOT_READY.

## 2 December 2026 · W22 local equilibrium at −0.750 m

For the signed `Soil_Ult` step, four native shell ends at the two interior seam joints sum to (+25.076, −38.129, −23.293) kN and (+3.415, −17.837, −55.351) kN·m about (77.400, 0.400, −0.750) m. The independent perimeter covers the full 0.750 m W22 tributary. Four generated shell lines cross its bottom and two cross its top. Their connectivity is archived, with 0/6 signed crossing-end actions in the sealed results. The complete residual is unknown. Pressure, self-weight and the native corner forces close all six components on each of two complete W22 cells. [Free bodies, force tables and six missing line ends](supervisor/audit_20261130/OPENING_W22_LOCAL_BODY.md)

A private whole-building EBK matches the solved SHA byte for byte. The next source check is a read-only extraction of the six crossing-end actions and the internal actions needed to distinguish the two joints. Expansion to the other cases and elevations awaits primary closure. W22/1106 and W23/920 each retain HOLD, the original balance counts are 0/7 and 21/35, and OPENING remains active with release NOT_READY.

## 1 December 2026 · W22 and W23 opening anchorage

The W22/1106 J-end proposal carries one Ø14 bar per face through 28 common rows, with at least 745 mm clear development on each side for 740.80 mm required. Seven pairs of Ø25 transfer dowels provide 1,325 mm each side. Maximum equivalent demand is 941.41 kN/m against 1,280.54 kN/m. On W23/920, 73 free-edge rows and one shallow shoulder row return inside the wall. Each Ø12 U leg requires 634.97 mm and has 635 mm beyond its tangent. The two Ø16 trimming bars have proposed opposing 455 mm hooks in the 600 mm mat. Original specified embedment remains 0 mm at both ends. [Dimensioned details and all seven signed cases](supervisor/audit_20261130/OPENING_ANCHORAGE.md)

The two meshes share only their top node. Independent reconstruction from the original-building shell and joint arrays verified 42 native node/case records, 112 one-sided traces and 21 paired physical strips. The native balance is 0/7 on W22 and 21/35 on W23. Under Soil_Ult, global FX sums on the common strips are −31.46 kN at −0.750 m, −94.97 kN on the overlap part of the −1.7167 m tributary and −77.47 kN at −0.8583 m. The latter two nodes are on W23. There is no W22 material at −1.7167 m itself.

The final whole-building replay `RUN-622bb526b6ba4472ba50e1c2130c2b1e` reproduced the original-building result hash `000ba81f` from two earlier runs. Its print hash `785689d7` matches the local archive index. Mat 9A has a source-bound top insertion. In an in-memory probe, four explicit zero offsets reproduced the original hook. A 20 mm corner displacement held the trial. Final Windows verification passed for 23 focused tests, the offline suite (1,860 run, one symlink test skipped) and 545 installed-wheel tests. The tested calculation revision is `ebe216cb`. [Verification ledger](VERIFICATION_LEDGER.json)

Windows CI on `8a29831d` timed out waiting for the column 127 HTML report. A controlled 6.5-second delay reproduced the five-second client timeout and the solver-fixture race. The test now keeps one serial HTTP handler within the fixture lifetime and uses a 30-second timeout. All 12 P0 module tests passed locally. A forced client timeout confirmed the handler finished before fixture cleanup. The archived-evidence key test passed on the failed runner. [Windows job](https://github.com/feridunfc/YENI/actions/runs/46735709655/job/142958863439)

The two design jobs retain HOLD. W22 needs the remote Ø14/Ø12 transition, revised link anchorage and a soffit load path. W23 needs the replacement links, bend and collector verification, trim anchorage and the actual mat cage. Closing local equilibrium requires same-generation constraint actions or an independent complete enclosing free body. W24–W26 retain their qualified schedules. C104 design coverage is 0/76 horizontally and 76/76 vertically. OPENING remains active and engineering release remains NOT_READY. [Work queue](supervisor/WORKER_PLAN.json)

## 1 December 2026 · Windows archive verification

The Windows job on `226a333` returned the same verification key after a stage receipt changed at the same length and restored last-write time. The job did not record the native file metadata. Holding the complete Windows identity constant reproduced the stale key for a receipt, an archive pointer and a shared gzip file through both the history and print paths. Windows now hashes the current stored bytes on every verification. The prior persisted print hash still matches the original building's report. All 17 focused Windows tests passed. [Windows CI failure](https://github.com/feridunfc/YENI/actions/runs/46686179754/job/142780647148) · [Verification ledger](VERIFICATION_LEDGER.json)

The baseline integration covers software and audit evidence. OPENING remains active and engineering release remains NOT_READY. The sealed C104 design populations are 0/76 horizontally and 76/76 vertically. The W22/1106 and W23/920 details retain separate acceptance criteria. [Integration PR and CI checks](https://github.com/feridunfc/YENI/pull/12)

## 1 December 2026 · C104 combination diagnosis

The paired-solve handoff was published and verified on GitHub at `226a33311b8d27b0072e2de0f13418ef7a230713` before this diagnosis. D and horizontal selected the same six force cases and the same 11 project design combinations. For member 211 they returned 6,764 and zero native combination rows respectively. Vertical returned 13,528. All 36 combination definitions, references and factors agree. At the four physical faces all three models retain 24/24 signed controls. Assigned coverage is 76/76 for D and vertical and 0/76 for horizontal. The omission precedes face filtering. The horizontal record contains three completed internal cases and the vertical record contains 11. The precise cause inside ETABS remains open.

At 19:30 and 19:32 Istanbul time the owner-session reader reached the sealed horizontal EDB. The first read found it unlocked. The second found it locked. Both reported status 1 (Not Run) for the same 15 physical and three internal cases that were status 4 (Finished) in the archived solution. All 11 live combination definitions and their 88 case factors matched the original source. In the second read ETABS accepted selection of just those 11 combinations. The frame-force response for C104 failed array validation and yielded no usable rowset. Its native row count is unavailable. Both reads preserved output selections. Repeating this check on the same case state cannot supply the missing 76 design steps.

Both authorized analyses are complete. The signed P/V2/V3 tolerance counts remain 7/15/1 of 24 horizontally and 20/0/4 of 24 vertically. The vertical design counts are 69/4/15 of 76.

The original W22/1106 J-end Ø14 detail has 0 of 740.80 mm specified. Its one interior node fails all seven signed cases. The W23/920 I-end Ø12 detail has 0 of 634.97 mm specified. Three of five interior nodes pass all seven, and the other two fail all seven. The queue contains a separate design job and acceptance criteria for each end. At the owner-read checkpoint the integration base was `cae4455`. [Combination evidence and anchorage jobs](supervisor/audit_20261130/C104_COMBINATION_READBACK.md)

## 1 December 2026 · C104 paired force results

Both private analyses finished and their case, frame and shell records were sealed. Each solved 15 physical cases. The horizontal mesh has 206 connected C104 segments and 2,136 frame rows. The vertical mesh has 412 and 23,496. Each has 162,048 W21/W22/W23 shell corner/case rows. Both captured 24 signed case/face steps. The vertical mesh also returned all 76 assigned design steps. The horizontal mesh returned zero, and ETABS reopened that generation unlocked.

| C104 member ordinates within the D-relative tolerance | P | V2 | V3 |
| --- | ---: | ---: | ---: |
| Horizontal, signed static | 7/24 | 15/24 | 1/24 |
| Vertical, signed static | 20/24 | 0/24 | 4/24 |
| Vertical, assigned design | 69/76 | 4/76 | 15/76 |

At the upper J face (−1.45 m), Duct_SeisX Max V2 fell from 81.669 kN to 71.465 kN in the vertical mesh, a 12.49% difference. At −1.50 m the named axial and V3 design ordinates differed by 0.33% and 1.79%. The six-component vertical design comparison passes for 299/456. The historical A/D result was 61/456. All 18 W22/W23 free-body checks passed in each refinement. The original-building W22/1106 J-end Ø14 bar has 0 mm specified against 740.80 mm required and 0/7 interior balances. The W23/920 I-end Ø12 bar has 0 mm against 634.97 mm and 21/35 interior balances. Each requires a separate anchorage detail.

OPENING remains active. Mesh tolerance was exceeded and horizontal design coverage is incomplete. The local baseline remains at cae4455. Engineering release remains NOT_READY. [Paired native evidence, EV-OPENING-C104-PAIRED-FORCES-20261201](VERIFICATION_LEDGER.json)

## 1 December 2026 · C104 vertical input

The 07:25 owner-session run identified the private vertical file. Its displayed W21/W22 meshes were 206 × 28 and 60 × 16. The editable W21 row confirmed 206 × 28. The archived D inputs are 206 × 14 and 60 × 8. Validation stopped before a vertical analysis request. The vertical EDB on disk still matched D byte for byte. All 2,512 normalized physical input lines agreed between the archived D and the sealed horizontal export.

At 07:37 ETABS exported 244,667 bytes with the same physical inputs as D and the horizontal subdivisions above. At 07:43 the native API reported the private vertical stem with an .e2k extension. At 07:45 the owner reopened the exact vertical EDB. ETABS created an .ebk backup that also matched D byte for byte. The directory check stopped before an analysis request. The revised client accepts this verified backup. All 43 offline tests passed. The target remains W21 at 412 × 14 and W22 at 120 × 8. [Vertical binary and backup evidence, EV-OPENING-C104-VERTICAL-BINARY-REOPEN-20261201](VERIFICATION_LEDGER.json)

The vertical analysis and paired percentages remain pending. The sealed horizontal results contain 24/24 signed case/face steps and zero of 76 assigned steps. The original-building W22/1106 and W23/920 anchorages both remain held. [Initial mesh evidence, EV-OPENING-C104-VERTICAL-START-MESH-20261201](VERIFICATION_LEDGER.json)

## 1 December 2026 · C104 horizontal force readback

The owner session sealed 2,136 frame rows for six signed static cases and 162,048 shell corner/case rows across W21, W22 and W23. All 206 C104 segments have a matching wall edge. The frame arrays contain 24/24 signed case/face steps, with the ETABS output selection restored. The 11 selected design combinations returned 0/76 required case/face steps. The D-relative assigned comparison remains pending.

The vertical copy matched the archived D EDB byte for byte at the 07:05 owner-session exit. Its initial mesh check stopped before any analysis request. The recovery runner recognizes that untouched copy, checks the native editable mesh if the display differs and checks the combination rows actually returned. The horizontal request is preserved. All 34 recovery and gateway tests passed. A D-only control reproduced 456 assigned and 144 signed section components using separate native arrays. [Recovery verification](VERIFICATION_LEDGER.json) Engineering release remains NOT_READY. [Verification ledger, EV-OPENING-C104-HORIZONTAL-SIGNED-CAPTURE-20261201](VERIFICATION_LEDGER.json)

## 1 December 2026 · OPENING

The owner session recovered the completed C104 horizontal solution. Native status 4 covers all 15 physical cases and all three internal cases. W21 has 206 vertical and 28 horizontal subdivisions. W22 has 60 and 16. The drive filled before frame and shell forces were recorded. The vertical copy has no analysis request. Both native force seals are required for the D-relative P, V2 and V3 percentages.

Storage recovery left 5.03 GB free. All 173 compressed reports and the retained source copies of 476 staging files passed SHA-256 verification. Resume C104-baslat.cmd in the Windows session that owns the horizontal model. [Storage recovery record, EV-OPENING-C104-STORAGE-RECOVERY-20261201](VERIFICATION_LEDGER.json)

The sealed D frame supplies 76 ordinates per component at four physical faces. In the original building, W22 joint 1106 (object 437, J end, 14 mm bar) has 0 mm specified against 740.80 mm required and 0/7 interior balances. W23 joint 920 (object 438, I end, 12 mm bar) has 0 mm against 634.97 mm and 21/35 interior balances. Both details require an anchorage layout. Engineering release remains NOT_READY. [Verification ledger, EV-OPENING-C104-HORIZONTAL-CASE-READ-20261201](VERIFICATION_LEDGER.json)

## 30 November 2026 · OPENING

The original building has 112/154 interior node/case balances across six W21–W23 ends. At W22 seam 1106 and W23 seam 920 the proposed embedment is 0 mm against 740.80 and 634.97 mm required. The separate horizontal C104 refinement solved 15 physical cases. Frame and shell readback and the vertical run remain pending. W24–W26 retain their schedules. See [EV-OPENING-PANEL-EDGES-AND-PRIVATE-SOLVER-20261130](VERIFICATION_LEDGER.json). Next queue item: OPENING. Supervisor disposition is pending. Engineering release remains NOT_READY.

## 30 November 2026 · BUILDING

The independent G4 scope freezes three diaphragms, 84 slabs, two mats and 180 beams. The original 170 diaphragm joint force rows include 148 with a direct matching named joint assignment. D1 joint 741 records FYDia −367.0145 kN for RSY Max. Object 160 (slab F15) and object 2 (mat F185) bind to physical geometry. The four design families remain held. See [EV-BUILDING-WORKER-20261130](VERIFICATION_LEDGER.json). Next queue item: OPENING. Supervisor disposition is pending. Engineering release remains NOT_READY.

## 30 November 2026 · SPECTRUM

The archived native scalar control audit was rerun. All 4,824 same-generation eccentricity controls agree. Original-to-private transfer retains 138 exceptions on 34 members and 103 case/cut identities. The six case/component bins and every residual were checked against the frozen tolerance. PMM covers 1,206/1,206 first-order stations. The SCWB and alpha consumers retain their conditional decisions. See [EV-SPECTRUM-WORKER-20261130](VERIFICATION_LEDGER.json). Next queue item: BUILDING. Supervisor disposition is pending. Engineering release remains NOT_READY.

## 30 November 2026 · COUPLED

All 14 held column identities and both axes were reconciled with R08. Native shell and frame connectivity share 83 of 86 segments. C104 shares five of eight in the original building mesh. The nine storey/combination compression records remain available and C21–C24 retain their four 600/800 mm failures. See [EV-COUPLED-WORKER-20261130](VERIFICATION_LEDGER.json). Next queue item: SPECTRUM. Supervisor disposition is pending. Engineering release remains NOT_READY.

## 30 November 2026 · OPENING

The archived A/B/C/D design trace was reproduced unchanged. Independent native D arithmetic agrees at 456 assigned frame ordinates and 144 signed section ordinates. The A/D common-face budget passes for 61/456. W21, W22 and W23 remain on hold. The two authorized private D refinements are tracked separately; this evidence does not qualify either refinement. See [EV-OPENING-ABCD-REPLAY-20261130](VERIFICATION_LEDGER.json). Next queue item: COUPLED. Supervisor disposition is pending. Engineering release remains NOT_READY.

## 30 November 2026 · G6-REPLAY

The repaired ordinary building replay and isolated wheel with modal-matrices extras produced identical results on all 93,841 assigned vectors and 180 beams. The proposed C29 cage clashes at joints 40, 6 and 25. The 12 incident ends remain held. G5 passed. The sealed G6 packet keeps GAP-011 and GAP-012 PARTIAL pending scoped supervisor disposition. See [EV-G6-REPLAY-WORKER-20261130](VERIFICATION_LEDGER.json). Next queue item: OPENING. Supervisor disposition is pending. Engineering release remains NOT_READY.

The public calculation commit reproduces the original 213-file Python and nine-file configuration fingerprint with the recovery script. Its G5 and G6 reopens returned the same verification bytes, with exit codes 0 and 1 respectively. See [the replay procedure](supervisor/audit_20261130/G6_REPLAY.md) and [EV-G6-PRODUCER-BOUND-REOPEN-20261130](VERIFICATION_LEDGER.json).

## 30 November 2026 · G6-A4

Beam section and object assignments are bound by physical ID, label, story and the reconciled e2k digest. The unmodified export qualifies 180 members. The 0.25 torsion modifier, changed export identity, mixed sections and missing section definitions all withhold qualification. The 1.0 explicit and omitted-on-defined-section controls pass. See [EV-G6-A4-WORKER-20261130](VERIFICATION_LEDGER.json). Next queue item: G6-REPLAY. Supervisor disposition is pending. Engineering release remains NOT_READY.

## 30 November 2026 · G6-A3

The parallel 20 mm bars at 5 mm spacing give -15 mm. The registered candidate has 64, 65 and 64 interfering pairs at joints 40, 6 and 25. Independent axis interval distances reproduce critical clearances of -24.5, -23.0 and -22.0 mm. Each counted exemption identifies a selected through-bar, hoop bend or tangent hoop bearing. The 12 near ends remain open and the 12 far ends retain their separate anchorage checks. See [EV-G6-A3-WORKER-20261130](VERIFICATION_LEDGER.json). Next queue item: G6-A4. Supervisor disposition is pending. Engineering release remains NOT_READY.

## 30 November 2026 · G6-A2

At beam 767, a signed 490 kN shear at 1.50 m gives a stirrup ratio of 0.5044714343 at 90 mm pitch and 1.1210476317 at 200 mm. The same end ties remain selected. Both end transitions and unequal steel areas passed the station controls. Signed failures and spectral component-bound reviews have distinct outcomes. The original archive still has 180 beams within the tested ULS limits. See [EV-G6-A2-WORKER-20261130](VERIFICATION_LEDGER.json). Next queue item: G6-A3. Supervisor disposition is pending. Engineering release remains NOT_READY.

## 30 November 2026 · G6-A1

The three-member control qualifies three beams and consumes 27 assigned vectors. A mixed 28-row import still consumes 27. Unassigned-only, empty/truncated arrays, missing cases, missing cuts and missing selected members withhold qualification through the G6 gate and print projection. On the original archive the independently frozen 4,939 element-side cuts require 93,841 rows across 180 beams and 11 combinations. The direct owner consumed all 93,841. See [EV-G6-A1-WORKER-20261130](VERIFICATION_LEDGER.json). Next queue item: G6-A2. Supervisor disposition is pending. Engineering release remains NOT_READY.

## 30 November 2026 · Single-worker handoff and G6 repair

The uploaded Windows checkout and the GitHub baseline matched at 8ccd937 across all 687 tracked paths after CRLF normalization. The build/lib copy is older. The active calculation producer remains b02f3b8. On the uploaded source, four offline counterexamples reproduced in the Faz 3 owners: unconsumed demands received a qualified verdict, span stirrup changes left the reported ratio unchanged, a penetrating bar pair was missed and a changed JMOD passed the aggregate verification. Original-building impact awaits a new same-source run. The G6 candidates from 28 November remain historical evidence. The current review requires changes before GAP-011/012 can be recommended for closure. Twelve GAPs remain closed, six partial. Release remains NOT_READY.

Start at [master handoff](context/MASTER_HANDOFF.md), [single-worker queue](supervisor/WORKER_PLAN.json) and [phase roadmap](supervisor/ROADMAP.md). G6-A1 is next. Evidence ID: EV-LOCAL-BUILD-G6-COUNTEREXAMPLES-20261130.


## 28 November 2026 · GAP-009 audit defect re-check and archive scope for slabs/mats

The 2026-11-21 Supervisor audit probe was re-executed on `080f21aef3ca2341a3661a457df7f108830f6405` with existing contract fixtures and the actual production owners. Neither recorded contract defect reproduces: a +100 kN independent load perturbation now returns `STORY_FRAME_BASIS_BLOCKED_BY_EQUILIBRIUM` and withholds conditional story inputs, and a −10 m datum translation leaves θ unchanged without losing the expected story-direction denominator (probe output `33c1de14b5d48c6dffffaf6cef67fc6b50db36702411fc928348a13ed3d02a0a`). The owner tests pass (8 + 10 + 11). GAP-009 stays `PARTIAL` for the coupled wall-frame method and the 14 wall-coupled columns.

The archived source (`10b2a06e…`, 129 row tables) contains no area-shell force, soil-pressure or joint-reaction tables. The slab flexure/punching (84 slabs) and mat design families therefore cannot be evaluated offline. They need a new same-generation ETABS capture. [Verification ledger, EV-GAP009-AUDIT-DEFECT-PROBE-20261128](VERIFICATION_LEDGER.json)

## Faz 3 · Coupling-beam qualification (4/4), 180-beam independent N–M3/torsion/360-end audit, C29 3D joint takeoff and G6 Supervisor candidates

Twelve of 18 GAPs remain formally closed (`GAP-001`, `GAP-002`, `GAP-003`, `GAP-004`, `GAP-005`, `GAP-007`, `GAP-008`, `GAP-010`, `GAP-013`, `GAP-014`, `GAP-016`, `GAP-017`) under scoped Supervisor acceptance (`G1`–`G5`). `GAP-011` and `GAP-012` remain `PARTIAL` (`closure_ready: true`, `supervisor_approval: "PENDING"`) with zero unresolved items inside the scoped `G6` Supervisor candidate packet, while `GAP-006`, `GAP-009`, `GAP-015`, `GAP-018` and overall project release (`NOT_READY`) remain explicitly separate. [GAP registry](ENGINEERING_GAPS.yaml)

The single archived-source whole-building run `RUN-6f66a8cfdf804c10903c4605414f07d3` used implementation `b02f3b8f39a84e346c2258d5f0cbc70a67c68575` with zero live ETABS COM calls (`input_sha256` `10b2a06edbc656bc6e8972ec542209f8dd904cc9ee088165ab3c92f87a043033`, `snapshot_sha256` `a2d8e5361e291fd4b053599eb1c1854e553f7c21717c0c21cd2845dcb018587c`, `results_sha256` `a36e5ea2a166414ae9b61529ca711141433a0fa096f2993fd15f36a70d9f9c94`). It preserves 69 conditional columns (`+9.00`: 23/23, `+4.50`: 32/32, `+0.00`: 14/32), four C21–C24 foundation confinement failures (600 mm available against 800 mm required), 14 wall-coupled holds, 180 conditional beams, 27/30 scheduled walls (90.0%), 78/78 basement pier cuts, 442/442 basement edge combinations, all 24 independent C29 section comparisons, and the two-storey G2 independent frame replay (`6555482b15b1a2038f53f696d41f1289cf2cdf6db97929825b422a8a44e2cb22`). In `G4` accounting (`57` families / `7,439` instances), `Coupling-beam design` advances from `4` `BLOCKED` to **`4` `EVALUATED` + `176` `NOT_APPLICABLE` (`0` `BLOCKED`)**, bringing zero-blocked/zero-held evaluated `G4` families to **41/57** (`36/50` integer-denominator building check rows plus `4/4` coupling-role beams), while `Beam torsion and serviceability` remains honestly `BLOCKED` (`180`) because unfactored SLS deflection and crack-width combinations are absent from `input.source`. [Verification ledger](VERIFICATION_LEDGER.json)

| Faz 3+ beam, coupling & C29 3D check | Sealed result |
| --- | --- |
| Coupling-role beams (`510`, `767`, `815`, `980`) | **4/4** `WALL_TO_WALL_ROLE_REVIEW` candidates evaluated (`176` `NOT_APPLICABLE`, `0` `BLOCKED`) under TBDY 2018 §7.6.8.1 / §7.4 (`l_n,phys / h = 4.286–4.429 > 2.0`, conventional ductile flexure-shear regime). `B165` (`510`, `767`, `980`) frames out-of-plane between `P4` and `P5` with collinear continuations; `B90` (`815`) spans over coplanar basement wall `464/yP2` (`7,200 mm`) into `800 × 800 mm` Column `216`. All four satisfy `V_e,phys = 305.2–395.6 kN ≤ 1.5 b_w d f_ctd = 530.1–795.1 kN`, `V_e,phys ≤ V_r,conf = 971.3 kN`, `|T| ≤ T_cr`, and `|P| ≤ 0.10 A_c f_ck`. |
| 180-beam independent `N–M3` box & `.e2k` stiffness | `.e2k` confirms `I2MOD = I3MOD = 0.35`, `JMOD = 1.0`, and `0` end releases across **180/180** beams. Independent bisection across **540** stations (**1,080** signed zero-axial capacities) agrees within `0.000293 kN·m` (`≤ 0.01 kN·m`) and `1.60 × 10⁻⁸ N`. Across all **93,841** native `Results.FrameForce` vectors, `max |P| / (0.10 A_c f_ck) = 0.5829 ≤ 1.0` (`0` column-regime triggers) and `[N_min, N_max] × [M3_min, M3_max]` box utilization reaches at most `0.9945 < 1.0` (`0` exceedances). |
| TS 500 §8.2 ULS torsion & 360 physical beam ends | `111` beams satisfy `|T| ≤ T_cr` (`0.65 f_ctd b² h / 3`), `12` carry monolithic compatibility torsion, and `57` carry equilibrium/girder torsion (`59` interior secondary-beam reactions); combined shear + torsion web crushing reaches at most `0.5192 ≤ 1.0` with `0` concurrent stirrup or longitudinal steel exceedances. All **360/360** physical beam ends are classified (`254` `COLUMN_FACE`, `34` `WALL_SUPPORT`, `59` `SUPPORTING_GIRDER_INTERIOR`, `12` `BEAM_CORNER_JUNCTION`, `1` `ECCENTRIC_WALL_COLUMN_FOOTPRINT` at joint `917` on Beam `996`); `350/360` satisfy standard straight/hooked anchorage and `10/360` narrow-girder ends explicitly require `HEADED_OR_U_HAIRPIN_REQUIRED_AT_GIRDER`. |
| 3-storey `C29` 3D joint takeoff (`225`, `142`, `64`) | Mat base `934` (`900 mm ≥ 800 mm` confinement continuation, `785 mm ≥ 181.4 mm` starter compression embedment) and joints `40` (`+0.00 m`), `6` (`+4.50 m`), and `25` (`+9.00 m`) with **12** connected beams (**24** ends: `21` column faces + `3` coplanar `4,400 mm` `P4` shear-wall embeds) resolve naive 2D same-cover clashes via Y-outer (`±290 mm`) / X-inner (`±261 mm`) layer registration and `9` `Ø10` joint hoops + `6` crossties (`max pitch = 86.0 mm ≤ 90.0 mm ≤ 100.0 mm` unenclosed limit). Minimum 3D non-bearing clearances are `+1.0 mm` (joint `40`) and `+2.0 mm` (joints `6`, `25`), registered-cover `[N_min, N_max] × [M3_min, M3_max]` utilizations stay `≤ 0.982 < 1.0`, and `ALGORITHM_SELECTED_CANDIDATE` (`original_project_approval: "NOT_GRANTED"`) survives through R14 and the printable report. |

The G6 candidate contract digest on `RUN-6f66a8cfdf804c10903c4605414f07d3` is `2b8b6a9fa45d62ef5404307328da2b314d355c5d17142b78912502a462c8720f` (`verification_sha256` `893737c6e5a8faf1854744e6392040c9e0f8841960e1d5572ec139b5622fbf74`), chained to accepted G5 contract `8dc6e4dbe97cc0345cf9def299349eac7f5054fcc8ed4ffb88a62d9d903b1a41` (`verification_sha256` `d9e6a212e7f618d9b7dd5f4acfca94aa1930ef0d81605a3974401a7c0ab7cd58`), accepted G4 contract `2ecd7facc14464690bddef81ad886148fbe77a3431a8a1740509e1c2c90d2783` (`verification_sha256` `d1f6614c51b91ee2ea099738a76af839293de8e7a33e5b3b988f92f510eb6ac4`), and the 8,470,781-byte printable report (`c1ff4573f25f39cab2d8e386fdac602e315c6fc8de1c6f8bdaf6d6bd8f310a3b`). The full offline suite passed 1,829 Python tests (one Windows symlink skip) and 12 JavaScript suites (`a8aec61fd9e336622d24c4ec937dd91c7c55ef1beab479b01e41c62e50067074`). Replay all G1–G6 contracts with `python tools/verify_g6_contract.py .receipts/RUN-6f66a8cfdf804c10903c4605414f07d3`. [Evidence and hashes](VERIFICATION_LEDGER.json)

## Faz 2 · Stepped pier xP2 (78/78 cuts, 442/442 edges, 34/34 ends) and 27/30 scheduled walls (90.0%)

Twelve of 18 GAPs remain formally closed (`GAP-001`, `GAP-002`, `GAP-003`, `GAP-004`, `GAP-005`, `GAP-007`, `GAP-008`, `GAP-010`, `GAP-013`, `GAP-014`, `GAP-016`, `GAP-017`) under scoped Supervisor acceptance (`G1`–`G5`). Open design scopes (`GAP-006`, `GAP-009`, `GAP-011`, `GAP-012`, `GAP-015`, `GAP-018`) and overall project release (`NOT_READY`) remain explicitly separate. [GAP registry](ENGINEERING_GAPS.yaml)

The single archived-source whole-building run `RUN-718a378f31bc4a6e879a502b97225bf3` used implementation `552ca280a3dcca863a748b337fa915f40550e4c8` with zero live ETABS COM calls (`input_sha256` `10b2a06edbc656bc6e8972ec542209f8dd904cc9ee088165ab3c92f87a043033`, `snapshot_sha256` `197cdc20feab64a57cad378d9f1455815d42ec56f67fe8ee24429ed9eb84f9fb`, `results_sha256` `a7e5fae25931180fb283c64f15f85df9de0b536dd8c5ead7cdb7d3f0dcb2e9aa`). It preserves 69 conditional columns (`+9.00`: 23/23, `+4.50`: 32/32, `+0.00`: 14/32), four C21–C24 foundation confinement failures (600 mm available against 800 mm required), 14 wall-coupled holds, 180 conditional beams, all 24 independent C29 section comparisons, the two-storey G2 independent frame replay (`6555482b15b1a2038f53f696d41f1289cf2cdf6db97929825b422a8a44e2cb22`), and advances the wall reinforcement schedule from 24/30 to **27/30 physical panels (90.0%)** by qualifying `W24` (`439`), `W25` (`440`), and `W26` (`441`) (`14/17` multi-panel basement walls scheduled). Of the 57 building check headings (`50` with physical denominators), **36/50** are now fully evaluated (up from 33/50). [Verification ledger](VERIFICATION_LEDGER.json)

| Stepped `xP2` & cross-pier check | Sealed result |
| --- | --- |
| `xP2` stepped native pier cuts (`Bottom` & `Top`) | `CONDITIONAL_SAME_CURTAIN_NET_WEB_PMM` across **30/30** cuts (`26` assigned + `4` additional static; max equilibrium error `5.548 × 10⁻¹¹`, max PMM ratio `0.7902`). `Bottom` (`−5.15 m`) resolves 5 active webs (`12.64 m²` gross, `11.20 m²` clear); `Top` (`0.00 m`) resolves 6 active webs (`14.00 m²` gross, `12.40 m²` clear). Multi-panel pier net-web P–M cuts reach **78/78 (100%)** and all **15/15** named pier-storeys now carry governing design PMM. |
| `W24`–`W25`–`W26` collinear run & `W23` starter | `PRESSURE_PANEL_SCHEDULE_QUALIFIED` on `439`, `440`, `441` (`Ø12@49.57 mm` horizontal + `Ø14@100.0 mm` inner vertical; combined shell utilizations `0.8085`, `0.7960`, `0.7661` with steel `≤ 0.7681 ≤ 0.85`). Unspliced `22,270 mm` horizontal bars and dedicated dowels pass through `Columns 214`, `213`, and `212` (bond ratios `0.3555`, `0.3189`, `0.3415`; dowel ratios `0.8023`, `0.8425`, `0.7090 ≤ 0.85`; parallel clearances `69.5–71.5 mm ≥ 26.67 mm`) and terminate in a `635 mm` full-yield straight starter inside `W23` (`1,600 mm` available). |
| Cross-pier corner columns `215` & `210` | At `Column 215` (`xP2` `W26/441` + `yP1` `W27/443`), 3D clearance passes (`PROPOSED_PRESSURE_BARS_FIT`, `11.78 mm > 0`), preserving both schedules. At `Column 210` (`xP2` `W21/436` + `yP2` `W143/442`), `yP2`'s `W143` schedule is preserved untouched while `W21`'s unscheduled trial records the `−15.0 mm` orthogonal bar clash alongside `C104` edge disequilibrium. |
| Opening-adjacent `W21`, `W22`, `W23` & building coverage | All 6 `xP2` webs carry two-curtain shell & PMM bounds (`0` fallback reference curtains; **221/221** combined shell checks on `1,020` membrane/plate and `1,020` plate checks; **34/34** basement support ends checked with `29` satisfied; **442/442** assigned edge shear-friction & normal-tension combinations evaluated). `W21` (`21/35` interior nodal balances at `C104` + `−14.0 mm` parallel dowel clash at `211`), `W22` (`seam 1106`), and `W23` (`Ø16@100 mm` exterior verticals + `seam 920`) remain `PRESSURE_PANEL_DETAIL_OPEN` under `GAP-006`/`GAP-015`. |

The accepted G5 contract digest on `RUN-718a378f31bc4a6e879a502b97225bf3` is `c9c9595efb671a055318caad6ccf260a4605f52c94f231059d70a8c423270cc0` (`verification_sha256` `8a76c49e9e498cabd342e83589521ff4dcd0c90613dbe2c02084147dbff87263`), paired with accepted G4 contract `d77466487dd242f37829e44c7e97c812049a5106a58f722a32794308e3610d2b` (`verification_sha256` `b1fff7b22deebe5a6ecf67afd130a092ab5da9af99099b9448f9e27fb0b27177`) and the 8,466,879-byte printable report (`ee8cc749afb74f8d047d06f25b7a21f1acb642ab1e00af9681b03be9ca529446`). The full offline suite passed 1,825 Python tests (one Windows symlink skip) and 12 JavaScript suites (`9349421452fb778e8a83fb48aea8d2b9dbf773b59bccf0d5875f2f00b8319bd0`). Replay all G1–G5 contracts with `python tools/verify_g5_contract.py .receipts/RUN-718a378f31bc4a6e879a502b97225bf3`. [Evidence and hashes](VERIFICATION_LEDGER.json)

## Faz 1 · G5 Supervisor acceptance (12/18 GAPs closed) and 24/30 scheduled walls via Node 931 3D knuckle cage

The Supervisor closed GAP-014 and GAP-017 on the exact reviewed G5 contract `9c2920861318bd8088aeaf63c2c57c1fa27e0900b16f87055035b207a0f1fbad` and verification `82ed1f2b1f7b91a8dd7a379df59f1dff05cfcd4221c63e9b533eee3d43a341a1`. Twelve of 18 GAPs are formally closed (`GAP-001`, `GAP-002`, `GAP-003`, `GAP-004`, `GAP-005`, `GAP-007`, `GAP-008`, `GAP-010`, `GAP-013`, `GAP-014`, `GAP-016`, `GAP-017`). Open design scopes (`GAP-006`, `GAP-009`, `GAP-011`, `GAP-012`, `GAP-015`, `GAP-018`) and overall project release (`NOT_READY`) remain explicitly separate. [GAP registry](ENGINEERING_GAPS.yaml)

The single archived-source whole-building run `RUN-17d09f80ae484ae58e5228c424e606e0` used implementation `ddf365a720dc334bb0c9eb1648317091cf889552` with zero live ETABS COM calls (`input_sha256` `10b2a06edbc656bc6e8972ec542209f8dd904cc9ee088165ab3c92f87a043033`, `snapshot_sha256` `b9958d9b01f2eadce7bf7261829849844d145cf3047b75ef197e7a4f4f572067`, `results_sha256` `5ba6ff4f8a76428affe32a9c068379091a56fd83d9b30dc73b6b7f4f78d1699a`). It preserves 69 conditional columns (`+9.00`: 23/23, `+4.50`: 32/32, `+0.00`: 14/32), four C21–C24 foundation confinement failures (600 mm available against 800 mm required), 14 wall-coupled holds, 180 conditional beams, all 24 independent C29 section comparisons, and advances the wall reinforcement schedule from 21/30 to **24/30 physical panels (80.0%)** by qualifying W31 (`470`), W32 (`471`), and W55 (`464`). All 22/22 checked basement pressure ends now satisfy the proposed detail (`11/17` multi-panel walls scheduled). [Verification ledger](VERIFICATION_LEDGER.json)

| Coordinated bridge & Node 931 check | Sealed result |
| --- | --- |
| W31–W32–W55–W6 coordinated channel | `COMPLETE_LAYOUT` with **13/13** channel checks satisfied (`status: TRANSFER_CAGE_LAYOUT_VERIFIED`). All six `yP2` panels (`W143`, `W50`, `W55`, `W31`, `W62`, `W65`) and transfer panel `W32` are `PRESSURE_PANEL_SCHEDULE_QUALIFIED`. |
| Node 931 · TBDY §7.6.4 lap enclosure & hoops | **11/11** regional transition checks pass. Moving the staggered 2,290 mm (`1.8 l_b`) horizontal laps inward (`101.0 mm` and `44.5 mm`) places `Ø14@100 mm` exterior vertical web bars at `±153 mm` (40 mm nominal cover), giving 22 and 23 outside verticals (`≥ 6`, max spacing `185.0 mm` and `100.0 mm ≤ 200 mm`) around closed `Ø8` normal-plane lap confinement hoops. |
| Node 931 · 3-clamp knuckle bearing & 3D cage audit | Three vertical bearing-rod clamps (`K1`: `2×Ø22` rods + `102×Ø12` `135°` crossties, max tie/moment `68.24%` / `50.89%`; `K23`: `2×Ø28` rods + `70×Ø14` `135°` crossties at `1:9` crank slope, `66.67%` / `45.06%`; `K4`: `2×Ø28` rods + `80×Ø14` `135°` crossties, `41.29%` / `57.24%`) all satisfy the `85%` selection limit on continuous tension-only spring equilibrium. Full 3D solid audit across **88,860** segments (`17,991` spatial candidate pairs) confirms `0` cover violations and `0` bar intersections; all **2,880/2,880** native shell corners (`≤ 0.85`) and regional PMM cuts pass. |

The accepted G5 contract digest on `RUN-17d09f80ae484ae58e5228c424e606e0` is `5ccb9b2ac837d4ed21d8475b75f00a82f2549d71c99bffe3c410cefbb34ec1b3` (`verification_sha256` `b485e0a68d13d2cebaaa212a6cf51ff82a40081163de18d18a2fbeb67fc6f839`), paired with updated G4 outcome contract `56e35ff53450476f30a4477a12960d4ac3c148f7ff6b8e71e2103cecd7c382c9` (`verification_sha256` `5d6380df5c0fa9ec9064518dc99e38831065b410751a8e357cef23730d84134d`) and the 8,086,113-byte printable report (`d770fcfb92cf69da60442e4c20039e91e33b06907fa83f96a11563b5f1d923bd`). The full offline suite passed 1,822 Python tests (one Windows symlink skip) and 12 JavaScript suites. Replay all G1–G5 contracts with `python tools/verify_g5_contract.py .receipts/RUN-17d09f80ae484ae58e5228c424e606e0`. [Evidence and hashes](VERIFICATION_LEDGER.json)

## G4 acceptance, remote wall ends and G5 Supervisor candidates

The Supervisor closed GAP-005 and GAP-008 on the exact G4 contract `c135f6d62d0d3293386409392d2e42278a894d78328dca25536112832bd41973`, verification `4782b5df5266df71d1c4c2f4b89e3b7fd35b946185d79851a6e7b09c09f61bb8` and frozen population `2242b7244486b5d6e90e8ac2d1715d90cf8116700efd7d37ba8c9b8d76dd3731`. Ten of 18 GAPs are formally closed (`GAP-001`, `GAP-002`, `GAP-003`, `GAP-004`, `GAP-005`, `GAP-007`, `GAP-008`, `GAP-010`, `GAP-013`, `GAP-016`). Open design families (`slabs`, `mats`, `punching`, `C104`) and project release (`NOT_READY`) remain separate. [GAP registry](ENGINEERING_GAPS.yaml)

The single archived-source run `RUN-149e783beb584ebc9242542da7c6b903` used implementation `26242c07e756f22704e7052c2822371248a780ac` with zero live ETABS COM calls (`input_sha256` `10b2a06edbc656bc6e8972ec542209f8dd904cc9ee088165ab3c92f87a043033`, `snapshot_sha256` `4b789e786f5ce29e9e093d878e729295d6ad0c74ddb878eccced029cce5f69be`, `results_sha256` `9ff876290a0c5f767c304d49b1a84f0e0e9669010c15b3946abcf60dc385569f`). It preserves 69 conditional columns (`+9.00`: 23/23, `+4.50`: 32/32, `+0.00`: 14/32), four C21–C24 foundation confinement failures (600 mm available against 800 mm required), 14 wall-coupled holds, 180 conditional beams, all 24 independent C29 section comparisons, the two-storey G2 independent frame replay (`6555482b15b1a2038f53f696d41f1289cf2cdf6db97929825b422a8a44e2cb22`), and 21/30 scheduled walls. [Verification ledger](VERIFICATION_LEDGER.json)

| Remote-endpoint check | Sealed result |
| --- | --- |
| Node 947 · W31 / W62 corner | `complete_corner: true`. Web and dowel returns develop 952.45 mm and 846.62 mm inside 1,500.00 mm along W62. W31 uses Ø14 verticals at 150 mm with 17.0 crossties/m² against 16.53/m² required and 30.18 mm parallel clearance to W55 dowels against 26.67 mm required. Twelve of 13 coordinated channel checks pass. |
| Node 931 · W55 / Column 222 zoned transition | Eight of 10 regional splice checks pass, including column passage, full-yield staggered laps, vertical clearance, 2,880 equilibrated native shell corners (`≤ 0.85`), regional section PMM, closed normal-plane lap confinement hoops, and crank transverse-force equilibrium across 138 bar bends. |
| Node 931 remaining blockers | `STRAIGHT_LAP_INSIDE_VERTICAL_CURTAIN_TBDY_7_6_4: false` (the registered outer horizontal curtains at 136.33 mm and 147.50 mm leave 0 outside verticals and at most 23.05 mm / 22.27 mm clear to the 50 mm lap hoops against 26.67 mm required) and `SIMULTANEOUS_CRANK_HOOK_GEOMETRY: false` (1,405 / 1,674 chord overlaps in a single common tangent plane at station 3,085 mm). W55, W31 and W32 remain honestly held (`21/30`). |

G5 audits the 16-stage building dependency graph (`64` fault-injection probes across four failure modes, CLI == HTTP stage projection over 57 families / 7,439 instances, zero calculator calls during HTTP export and print) and the independent frame shear/confinement/joint check (`69` conditional columns, `180` beams, `414` static axis-cases, `1,104` spectral axis-cases, `232` joint-panel axes and the four C21–C24 foundation failures). GAP-014 and GAP-017 are `PARTIAL` with `closure_ready: true` and zero unresolved items. The G5 contract digest is `9c2920861318bd8088aeaf63c2c57c1fa27e0900b16f87055035b207a0f1fbad`, its verification digest is `82ed1f2b1f7b91a8dd7a379df59f1dff05cfcd4221c63e9b533eee3d43a341a1`, and the 8,088,101-byte printable report has SHA-256 `14cc1586d927298b95fbf02c815ccdad5839d3c60f22877dc4ec2d13c86ce3f7`. The full offline suite passed 1,819 Python tests (one Windows symlink skip) and 12 JavaScript suites (`a29f35e1aa499ef833e8b6038b0e21f4da6d0e0e259456a263223aba79fbbfd3`). Replay the G5 package with `python tools/verify_g5_contract.py .receipts/RUN-149e783beb584ebc9242542da7c6b903`. [Evidence and hashes](VERIFICATION_LEDGER.json)

## GAP-010 acceptance, central channel and G4 review

The Supervisor closed GAP-010 on the exact G3 contract `2727582aef200cae2b052a20a707b53b36d87e8c5c25dcc8e3e7cc9327d38d32` and verification `0c59c8a96cbd559b8a1fd5c173cb838dec9519234fc2481d5a84c7298856c3fc`. Eight of 18 GAPs are closed. The decision covers the independent column sections and zero-axial beam end capacities. GAP-006/009 retain the 14 wall-coupled columns. GAP-012 retains the beam axial and torsion extensions. GAP-018 and the project release remain open. [GAP registry](ENGINEERING_GAPS.yaml)

The single archived-source run `RUN-1d1f7079ce98462eb1e58b557e9daafa` used implementation `81fddbc743a60759e6dd98ff24973a6f94f43480`. It records 69 conditional columns, four C21–C24 confinement failures (600 mm available against 800 mm required), 14 wall-coupled holds, 180 conditional beams and 21/30 scheduled walls. The reviewed C29 calibration and all 24 independent section comparisons reproduce the accepted record. [Verification ledger](VERIFICATION_LEDGER.json)

| Central-channel check | Sealed result |
| --- | --- |
| P2/W6 | 10 Ø22 bars per end, Ø14 hoops, 40 mm cover and 40 bays at 128.75 mm. All 30 gravity sections, 48 seismic sections, 24 joints and 24 strong-wall checks satisfy the adopted limits. |
| W31–W32 shared bars | Ø18 and Ø16 on each ±88 mm track. Combined shell tension and friction reach 0.7929 against 0.85. Serial friction and differential bond reach 0.3579 and 0.8522. W32 has 52.5 verified ties/m² against 22.5 required. |
| W55 at node 931 | The Ø25 web requires a 995 mm hook projection inside a 750 mm entrance. The proposed lap intersects the registered Ø16 through-bars on both faces. Moving the uniform trial to ±81 mm gives 1.270 governing shell utilization. |
| W31/W62 at node 947 | Horizontal returns and W62 crossties fit. The bounded search left the W31 crosstie arrangement open when combined with W55. All three bridge panels remain on hold. |

G4 freezes 7,439 instances for 57 families. The force provenance covers 7,638 column and 93,841 beam vectors, 390 pier faces and 221 basement shell pairs. The input-identical shell solve matches 11,700 pier controls. The 4,939 design summary rows supply reinforcement selection seeds. GAP-005 and GAP-008 are `PARTIAL` with `closure_ready: true`. The G4 contract digest is `c135f6d62d0d3293386409392d2e42278a894d78328dca25536112832bd41973` and its verification digest is `4782b5df5266df71d1c4c2f4b89e3b7fd35b946185d79851a6e7b09c09f61bb8`. Replay the private package with `python tools/verify_g4_contract.py .receipts/RUN-1d1f7079ce98462eb1e58b557e9daafa`. [Evidence and hashes](VERIFICATION_LEDGER.json)

## G2 approval, P2 boundary and G3 review

The Supervisor accepted GAP-013 and GAP-016 for the exact G2 contract `d4b45b5d6126c733d63f5f8d068429a8a482d267078c1459ad47eb8bb45cf274` and verification `7c07d570f3c9168b38412b1bc5ebb3501dc71de16a36c985ec10b44891d1afa4` in `RUN-3328af801a9e4f19a83665f9533e9dee`. The accepted G2 contract is `b742bfb9f35c6d35da3fbc9e7fd2f36347d8394a096251ca2283ba8afe7b7cbb`. Together with G1, seven of the 18 GAPs are closed. GAP-018 remains `PARTIAL` and the original building release is `NOT_READY`. [Engineering GAP registry](ENGINEERING_GAPS.yaml)

The single original-building replay `RUN-9774f9667d324227b7d7392fdc5f4283` used the sealed source from `RUN-3bb6a4d5d57c4af8af503a20c4d69bbd` at implementation `acf7fcc8057a204067f71457c8dce8dee7419924`. It records 69 conditional columns, the four C21–C24 foundation confinement failures, 14 wall-coupled holds and 180 conditional beams. The schedule contains 21 of 30 panels. [Verification ledger, EV-G2-SUPERVISOR-G3-20261126](VERIFICATION_LEDGER.json)

| Physical check | Archived result |
| --- | --- |
| P2 end cage | 10 Ø22 per end, Ø12 closed ties, 40 mm cover and 40 bays at 128.75 mm in the basement. The largest tie-line spacing is 241.67 mm. All 30 gravity and 48 seismic sections, 24 construction joints and 24 strong-wall checks pass under the adopted project assumptions. |
| W31, W32 and W55 | All 30, 15 and 30 PMM boxes pass respectively. The governing combined-shell utilizations are 0.5963, 0.7137 and 0.8341. W55 dedicated dowel utilization is 0.7695. |
| W32 physical transfer | Matching opposing corner tractions by native element, elevation, combination and nodal tributary gives 0.5296 maximum serial friction utilization. The 400 mm development check gives 0.9808 across 15 combinations. |
| W55 return and remote connections | Across both receiving arms, the best positive-face covered web and dowel paths leave 10.29 mm and 11.82 mm against 26.67 mm required at the controlling parallel bars. The opposite-face paths have admissible options. The alternative changes the registered web/vertical details at nodes 947 and 931. An eight-family placement, compatible remote transitions and W32 crossties still require verification. |

GAP-010 is `PARTIAL` and ready for Supervisor review within the independent-frame scope. Integration of the original 69 selected column cages covers 69 governing static cuts, 69 governing spectral box corners and 138 axial limits. Independent equilibrium of 360 physical beam ends compares 720 signed capacities. Maximum absolute moment residuals are 0.000284 kN·m for columns and 0.000293 kN·m for beams against a 0.010 kN·m tolerance. GAP-008 is `PARTIAL` and its closure candidate remains blocked. The 221 basement panel combinations come from an input-identical private solver run. The original beam design summary lacks native element/side and step identities, and nine consumed design combinations lack matching beam force arrays. Both findings and their native censuses are archived in `g3-contract.json`. Its digest is `2727582aef200cae2b052a20a707b53b36d87e8c5c25dcc8e3e7cc9327d38d32`, and the verification digest is `0c59c8a96cbd559b8a1fd5c173cb838dec9519234fc2481d5a84c7298856c3fc`. [Independent replay commands and hashes](VERIFICATION_LEDGER.json)

The full offline regression command completed in one pass with 1,806 Python passes and one Windows symlink test skipped and 12 JavaScript suites. The printable report contains 8,078,146 bytes with SHA-256 `be074352e76e4fc4ed12b5dc42f4ce99c2bc16211cd1bbd3f69bb9dbbcc53da5`. The live HTTP check records its results in `.receipts/verification/g3-live-8876.json` and identifies the served commit. [Residual and population checks](VERIFICATION_LEDGER.json)

## Previous checkpoint for serial transfer and G2 Supervisor candidates

The archived whole-building run `RUN-3328af801a9e4f19a83665f9533e9dee` schedules **21 of 30 wall panels**, including 12 rectangular pier panels and nine basement panels. W55, W31 and W32 are held at the shared transfer. The run records 69 conditional column designs, 14 wall-coupled holds, the four C21–C24 foundation failures (600 mm available, 800 mm required) and 180 conditional beam designs. The two calibrated C29 members reproduce the original reference. Five of 18 GAPs are closed. Overall release is `NOT_READY`. [Verification ledger, EV-G2-FRAME-SERIAL-BRIDGE](VERIFICATION_LEDGER.json)

| Check on the proposed continuous bridge bars | Sealed result |
| --- | --- |
| W6 boundary hoops and W31/W32 tracks | 65 hoops at 79.231 mm, 40 mm nominal cover. Ø14 at the intermediate elevations gives 27.615 mm clear against 26.667 mm required. W31 and W32 use web tracks at ±102 mm, separate dowels at ±47.333 mm and W32 verticals at ±88 mm. |
| W32 serial friction | The maximum of the two faces for each of 15 combinations governs at 595.459 kN/m. The synchronized pair uses 61.78% of resistance against an 85% selection limit. |
| W32 bond over 400 mm | At nodes 740 and 741 on the plane at elevation 0 m, the two `Crack_SeisX` face maxima differ by 17.167 kN/m. Their same-height tension intervals permit a 595.459 kN/m difference. This requires 457.688 mm of development and gives a bond ratio of 1.14422. |
| W55 web and dedicated dowels | Peak dowel demand is 1,068.281 kN/m. One Ø14 pair at each available midpoint supplies 963.786 kN/m (110.84%). The even/odd alternatives reach 221.68%. For the uniform symmetric continuous curtains, counting every positive-face corridor at its largest permissible diameter and giving the section a 312 mm lever still gives at least 99.69% web utilization before reserving any steel for dowels. |
| Section checks and three-dimensional geometry | W31 passes all 30 allocated cut boxes and W32 passes all 15 native-field boxes. The trial W55 vertical cage has inadequate clearance. Its linked bar families also show interference with one another and with W32 transverse ties. The resulting hold applies to the evaluated detail. |

A separate read-only check also allows different curtain offsets on the two W55 faces. It uses archived `Crack_SeisY_Soil` corner intervals at `464-12/~5545` and `464-6/~5538`. Their convex combination requires at least 932.992 kN/m on the +X face at every fixed pair of allowable offsets. The two clear corridors provide at most 905.598 kN/m at the selection limit, even with all available steel assigned to the web. This bounds the uniform two-curtain detail that crosses the existing W6 boundary. The construction and numerical witness can be reproduced with `python tools/verify_w55_corridors.py .receipts/RUN-3328af801a9e4f19a83665f9533e9dee`.

The G2 contract `d4b45b5d6126c733d63f5f8d068429a8a482d267078c1459ad47eb8bb45cf274` binds GAP-013 and GAP-016 to the original accepted G1 scope. Both have `closure_ready: true` and `PARTIAL` status pending a Supervisor decision. The independent two-storey frame checks 120 cuts, 16 storey/direction/combination records, 16 signed beam faces and eight independently integrated governing column sections. Storey factors 1.115002 and 1.188186 change three actual cages. All eight columns reach numerical R14 closure after two iterations. In the same physical frame with a restricted catalogue, C10 exhausts its candidates after feedback. The separate refined C29 fixed-compression study verifies 24 section faces. The original golden table retains 36 numerical matches, four dual length-reading cases and four entries with insufficient source. [GAP register](ENGINEERING_GAPS.yaml)

Reproduce the signed-force examples with `python tools/verify_g2_frame.py --work <empty-directory> --output <example.json>`. Reopen the existing building seal with `python tools/verify_g2_contract.py .receipts/RUN-3328af801a9e4f19a83665f9533e9dee`. The source, complete immutable calculation and downloadable report are in the local receipts directory. The G2 verification digest is `7c07d570f3c9168b38412b1bc5ebb3501dc71de16a36c985ec10b44891d1afa4`.

The final software pass discovered 1,802 Python tests and passed all 12 JavaScript suites. One Windows symbolic-link test was skipped. The first two passes found five and one legacy-input errors respectively. The user authorized both repeats. The physical example and its exhaustion case reproduced all numerical outputs on the corrected implementation. The complete report is 8,086,306 bytes with SHA-256 `925ee80deea8d8c54146e6ad9c0720b156ad531bc96666fd8fce1ab797121549`.

## 25 November 2026 · Accepted G1 scope, raft stiffness and four yP2 schedules

The ordinary whole-building command sealed `RUN-80997c5fa229452c82948c781b44ae22` from `RUN-3bb6a4d5d57c4af8af503a20c4d69bbd/input.source`. It records **69/87 conditional columns, 14 wall-coupled holds and four failures**, 180 conditional beams and **21/30 scheduled wall panels**. The Supervisor closed GAP-001, GAP-002, GAP-003, GAP-004 and GAP-007 for the exact original archive and design book. Overall engineering release remains `NOT_READY`. [Verification record EV-MAT-RETURN-G1-CLOSURE-20261125](VERIFICATION_LEDGER.json)

| Storey (m) | Conditional | Held | Failed |
| --- | ---: | ---: | ---: |
| +9.00 | 23 | 0 | 0 |
| +4.50 | 32 | 0 | 0 |
| +0.00 | 14 | 14 | 4 |

F185 uses a 900 mm shell, a 0.25 flexural modifier and bilateral linear vertical soil springs of 14,500 kN/m³. The local stiffness bound assumes a monolithic connection and affine vertical displacement across the column footprint. One equilibrium field balances each exterior footing strip separately. A second distributes soil traction across both exterior strips as `q=(x−x̄)/I` with zero net force and a unit first moment. The opposing unit moment acts through normal traction on the bonded footprint. Integrating bending, transverse shear and soil complementary energy gives two independent upper flexibilities. Each trial doubles the footprint contribution for superposed bending about the two axes. The calculation adopts the larger stiffness lower bound. At the four requested columns the adopted upper α, including the flexible-end minimum of 10, ranges from 10.00 to 10.31. Maximum slenderness is 60.17. The separate storey calculation keeps full compression from 32 columns and released-end Euler credit from 18. For the column-only storey calculation, 50,287.93 kN divided by the respective 178,892.52 kN and 162,096.45 kN lower bounds gives X/Y load ratios 0.281107 and 0.310235, both below 0.45. The corresponding upper sway multipliers are 1.57589 and 1.67590. Wall axial compression is outside this numerator. The C29 static and spectral PMM and Euler results reproduce the calibrated archive. Each of C21–C24 retains its 600 mm foundation confinement length against the 800 mm minimum.

W143, W50, W62 and W65 enter the schedule. Joints 947 and 953 use the full 400 × 400 mm concrete square with 40 mm cover, curved centrelines and full straight bond length along the receiving webs. W143 and W50 use an unspliced run through column 216 and column 222, with an 850 mm straight starter developed into W55 for 846.62 mm required. Dedicated two-interface dowel utilizations are 0.76004 at 216 and 0.84688 at 222. W55 and W31 remain held at W32. W6's 68 existing vertical bars give limiting signed clearances of −12.33 and −10.00 mm for the selected W55 and W31 paths, against 26.67 mm required. W32's local combined shell check reaches 0.82407. The two-interface friction upper estimate of 1,173.75 kN/m gives a ratio of 1.989 to the dedicated resistance. A single fully developed Ø14 pair per 79.23 or 80 mm hoop level also exceeds the selection limit, with a ratio of 1.218. The report retains the separate schedule status of each wall. W29's two ends remain at 79.43% and 73.25%. The building inventory records 33 fully evaluated rows among 50 rows with physical denominators and 57 headings.

The reviewed G1 candidate is `a1e32f42e77bc32ee6bcf97277702c74623bb28022857a79148a8ec268bd54e3`. The hash-bound acceptance certificate is `070ac74e3b57f7f3b77f8327d0e218aa3b5f09af7766a9f23939ec64868468f2`. GAP-015 continues to track the structural-system factor and overturning checks. GAP-018 continues to track spectral simultaneity.

The initial authorized calculation `RUN-4e83662fa0214d00b2b35a19a4c97979` identified four regressions in the separate-strip approximation. Both new sealed runs are retained. The user authorized the repeated full suite and the final calculation. `tools/test_offline.py` passed on the final implementation, with 1795 Python tests in its discovery run. One Windows symbolic-link test was skipped. The final run passed all 12 JavaScript suites and classified all 44 golden records. The first test invocation encountered Windows loopback error 10013. The live service on port 8876 returned the 8,076,931-byte report with the stored SHA-256 on all five requests. The first download took 66.3 ms. The next four took 12.0 to 32.6 ms. The service reported implementation `8637fc7f` and served the final run by its verified file. The earlier trial run's first download took 137.4 ms.

## 25 November 2026 · Column support bounds, basement connections and G1 review

The sealed calculation `RUN-e4f718bffb7d4814a6632c3c6c39e462` used the archived source from `RUN-3bb6a4d5d57c4af8af503a20c4d69bbd`. It records **65 conditional columns, 18 held columns and four failures**, 180 conditional beams and **17/30 proposed wall panels**. It retains the calibrated C29 results and the 600 mm foundation confinement length against an 800 mm minimum for C21–C24. The engineering release is `NOT_READY`. [Verification ledger, record EV-COLUMN-BOUNDS-WALL-EDGES-G1-20261125](VERIFICATION_LEDGER.json)

| Storey (m) | Conditional columns | Held | Failed |
| --- | ---: | ---: | ---: |
| +9.00 | 23/23 | 0 | 0 |
| +4.50 | 32/32 | 0 | 0 |
| +0.00 | 10/32 | 18 | 4 |

At the base, all 32 frame columns contribute to the 50,287.929 kN governing compression under `Grav_Ult`. The soft-end critical-load sum uses 18 independent columns. The 14 wall-coupled columns and the wall shells have zero Euler credit. In X and Y respectively, the lower sums are 178,892.517 and 162,096.455 kN. The load ratios are 0.281107 and 0.310235 and the upper storey magnifiers are 1.575893 and 1.675898 within this frame calculation. Coupled wall-frame stability remains open. For C1, C2, C5 and C37 the same 32Φ16 cages pass all nine signed PMM cuts and 192 spectral corners per member at each finite lower-end value of 1 and 10. In the single-hinge case the weak-axis slenderness reaches 106.567 against the approximate-method limit of 100. The archived mat restraints establish horizontal translation restraint. A quantitative rotational stiffness bound would determine eligibility for the finite scenario. [TS 500 §§7.6.1–7.6.2](https://abs.cu.edu.tr/Dokumanlar/2016/IMZ312/363439620_ts_500_-_betonarme_yapilarin_tasarimi_ve_yapim_kurallari.pdf#page=30)

The six yP2 panels have combined shell and section results. Signed static equilibrium closes at all 140 distinct interior node/load states across points 947, 948, 949 and 953. The two column-ended panels share a bar clash at column 216. W50 also needs a developed W55 connection at column 222. With 40 mm nominal cover, the governing face at points 947 and 953 offers 160 mm. At point 949 the W55 proposal needs 635 mm and has 360 mm along the connection through W32. Those details are held. On yP1 the W29 end dowels now use 79.43% and 73.25% of capacity against the 85% selection target. The basement shell fields cover 221/221 assigned panel/combination pairs, with 52/78 net pier cuts evaluated and 22/34 physical ends checked. Of the 57 building check headings, **33/50** with numerical denominators now have full evaluation, up from 32/50. [Member, wall and coverage evidence](VERIFICATION_LEDGER.json)

The native G1 contract identifies the standards, structural roles, ETABS version and units. It checks 7,236/7,236 signed Linear Add components, 11,700/11,700 matched wall controls and 13/13 restored selections. In `ENGINEERING_GAPS.yaml`, GAP-001, GAP-002, GAP-003, GAP-004 and GAP-007 are candidates for the Supervisor's decision. **0/18** are formally closed. The original EDB and solver log identify the archived analysis. Independent attestation of its generation remains open. [G1 register](ENGINEERING_GAPS.yaml)

On the restarted 8876 service the first complete 8,045,505-byte print response took **69.193 ms**. All eight responses matched the archived SHA-256. The one full offline test invocation ran 1,789 Python tests with seven failures and one skip. All seven affected tests subsequently passed after correction. The two cache-identity tests also passed. The 44 golden comparisons yielded 36 numerical matches, four interpretation differences and four insufficient sources. [Test and timing records](VERIFICATION_LEDGER.json)

## Earlier on 25 November · Five yP1 panels enter the proposed wall schedule

The whole-building run `RUN-b7fa070c19ab4a74b29c9e89732b49db` schedules **17 of 30 physical wall panels (56.7%)**. The first 12 belong to the P2–P5 rectangular stacks. The five additions are W27, W28, W29, W30 and W33 on yP1 at +0.00 m. Workspace **7.22** and the printable report show the reinforcement, governing corner, load combination and support detail. The project has approved **0/30** wall panels. The building still has 42 conditional column designs, 41 held columns, four column failures and 180 conditional beam designs. [Calculation and verification record](VERIFICATION_LEDGER.json)

| Panel | Horizontal bars on each face | Vertical bars on each face | Highest combined steel utilization |
| --- | ---: | ---: | ---: |
| W27 | Ø14 at 49.57 mm | Ø12 at 100 mm | 76.04% |
| W28 | Ø14 at 49.57 mm | Ø22 at 200 mm | 77.99% |
| W29 | Ø12 at 49.57 mm | Ø12 at 100 mm | 76.63% |
| W30 | Ø14 at 99.14 mm | Ø16 at 200 mm | 79.89% |
| W33 | Ø14 at 99.14 mm | Ø22 at 196.88 mm | 82.41% |

All five proposals use 40 mm nominal cover. The additional curtain offset for bar staggering is 9.67–11.67 mm. The calculation uses a project steel selection target of 85% and a maximum aggregate size of 20 mm. The workspace and CLI accept an aggregate-size override. W28 vertical plate bending uses **152.55 / 250.91 kN·m/m (60.80%)**, compared with 99.72% in the 24 November plate proposal. In the combined section the maximum W28 steel utilization is 77.99%. Its governing transverse core shear under `Crack_SeisX_Soil` is **126.93 / 135.35 kN/m (93.78%)**. W33 reaches 94.28% in face concrete.

At C221 one continuous Ø14 horizontal bar from W27 to W28 passes through the 750 mm column at each scheduled bar level on each face. Its one-piece length is 11,690 mm. For `Crack_SeisY_Soil` at node 100 the two wall faces require **739.07 mm of bond transfer (98.54%)**, leaving 10.93 mm. The report gives all 105 paired reversal checks. The other ends use their own developed bar details. The original pressure strip has been superseded as a reinforcement selection method. [TS 500 §9.1.2 and Figure 9.1](https://abs.cu.edu.tr/Dokumanlar/2016/IMZ312/363439620_ts_500_-_betonarme_yapilarin_tasarimi_ve_yapim_kurallari.pdf#page=46)

Across 15 combinations the selected reinforcement satisfies **300/300 combined shell checks, 300/300 two-way plate checks, 150/150 pier-end PMM checks and 150/150 wall–column edge checks**. All 350 signed static interior nodal states balance in six components. At shared floor and mat endpoints the report bounds wall-side tractions with corner fields. The eight spectral combinations use component bounds at the same corner. A separate calculation from the raw ETABS arrays reproduced the 300 combined utilizations and 300 plate demands across 9,360 corner–combination cases. The proposed bars fit all six support layouts. [CSI shell resultants](https://docs.csiamerica.com/help-files/etabs-api-2016/html/33495335-ec0e-387a-cfe2-9e88cf8b97ee.htm) · [CSI element joint forces](https://docs.csiamerica.com/help-files/etabs-api-2016/html/e6826614-bf6b-d3cd-a0e5-5d70e06cbc07.htm)

On Windows the service verifies the history catalogue at startup. With the current archive it took 2.02 s to become ready. The first history request returned 20 runs in 17.69 ms and the next seven took 1.32–17.16 ms. A second listener on the same port was rejected. On port 8876 the workspace served the tested scripts and the 17/30 result, and the printable report matched the archived HTML after normalizing Windows line endings. [Gateway measurements and archive identity](VERIFICATION_LEDGER.json)

The remaining 13 panels are six on yP2 with a wall-to-wall end, six on xP2 affected by the W22 opening, and W32 with an unresolved design load path. The next project-wide work covers the source and combination contracts and the restraint envelopes for 27 held columns. [Worker handoff](context/WORKER_HANDOFF_20261119.md)

## 24 November reference · Plate reinforcement and support entry

In `RUN-b163fffecfb0459798ce21297826b8b2` the whole-building engine evaluated the five column-supported panels W27, W28, W29, W30 and W33 at +0.00 m. It used 156 shell elements and 624 unaveraged corners. Each of 15 combinations has a horizontal and vertical bending check and a horizontal and vertical transverse shear check. The previous strip proposal satisfies 288 of the 300 section references. The revised two-face reinforcement satisfies **300/300 plate checks and 150/150 separate pier-face PMM bounds**. The 12 exceedances with the strip proposal are visible in workspace **7.22** and the printable report. All eight seismic combinations use component bounds at the same corner. [CSI AreaForceShell](https://docs.csiamerica.com/help-files/etabs-api-2016/html/33495335-ec0e-387a-cfe2-9e88cf8b97ee.htm)

| W28 governing action | Combination | Demand | Resistance of proposed layer | Utilization |
| --- | --- | ---: | ---: | ---: |
| Horizontal bending (kN·m/m) | Crack_SeisX_UpSoil | 86.83 | 92.06 | 94.32% |
| Vertical bending (kN·m/m) | Crack_SeisX_Soil | 152.55 | 152.98 | 99.72% |
| Horizontal transverse shear (kN/m) | Crack_SeisX_UpSoil | 70.83 | 294.53 | 24.05% |
| Vertical transverse shear (kN/m) | Crack_SeisX_Soil | 127.13 | 281.97 | 45.09% |

The W28 proposal places Ø12 at 198.27 mm horizontally and Ø16 at 200 mm vertically on each face. Its separate PMM bound governs at 17.40% on the bottom face under `Crack_SeisY_Soil`. At columns 221 and 227, the proposed straight bars have 635 mm embedment in 750 mm available and 28.75 mm clear to the selected 32Ø16 longitudinal cages. The **maximum aggregate size defaults to 20 mm** in the workspace and accepts a project override through `--maximum-aggregate-mm`. The same-row limit is 26.67 mm. This project also uses that limit for entry past the column longitudinal bars. The older 17 mm entry fails it. Staggered levels and separate dowel lanes give a geometric fit at all ten panel ends and six columns. The closest parallel pair at 221 has 37.57 mm clearance. [TS 500 §§9.1.2, 9.5.2](https://abs.cu.edu.tr/Dokumanlar/2016/IMZ312/363439620_ts_500_-_betonarme_yapilarin_tasarimi_ve_yapim_kurallari.pdf#page=50)

That plate check used symmetric reinforcement at zero membrane force and the dowel calculation used the one-way pressure reaction. On 24 November the physical wall schedule covered **12/30** panels. The 25 November design above supersedes this plate proposal for yP1. The source-bound seismic profile is **CONFIRMED** for DD-2, HN 14.15 m, BKS 1, DTS 2a and BYS 6. Engineering release remains **NOT_READY**. [EV-YP1-TWO-WAY-SHELL-AND-SUPPORTS-20261124](VERIFICATION_LEDGER.json)

## Strength-design inputs for the original building

In the original compact building, RSX acts along global X (U1) and RSY along global Y (U2). Both use the horizontal ETABS function `RESP_YATAY`. **Rx = Ry = 7, Dx = Dy = 2.5, I = 1.5 and BKS = 1.** The ZD function has Ss = 0.345, S1 = 0.111, Fs = 1.524, F1 = 2.378, SDS = 0.52578, SD1 = 0.263958, TL = 6 s and 5% damping. The drift calculation at +0.00 m gives 12.23297 mm in X and 9.30090 mm in Y. It evaluated all six physical storey–direction instances with the model factors.

Open **2.1** or **1.0** to review the values from the assigned spectrum. The project adopted DD-2 for strength design and a height of 14.15 m for this building. The three physical storeys span −5.15 to 0.00, 0.00 to +4.50 and +4.50 to +9.00 m. The physical height sum is 5.15 + 4.50 + 4.50 = 14.15 m. The declared +14.50 m level is empty.

For site class ZD, interpolation gives Fs = 1.524 and F1 = 2.378. Their products with Ss and S1 reproduce SDS = 0.52578 and SD1 = 0.263958. BKS 1 and DD-2 SDS in [0.50, 0.75) give **DTS 2a**. With 10.5 < HN = 14.15 ≤ 17.5 m, the design input is **BYS 6**. The profile records the project source of DD-2 and HN. Confirmation applies to the displayed parameters, including the hazard ordinates and occupancy. An independent hazard-map check would also require the project location. [TBDY 2018, Tables 2.1–2.2, 3.1–3.3 and §3.3.1](https://www.afad.gov.tr/kurumlar/afad.gov.tr/2309/files/TBDY_2018.pdf)

The whole-building run `RUN-22cf1ad131f94aba9a72c1d0ae96c5ed` and live-service replay `RUN-06fab28fe8dc4e99b492638e96308838` produced identical results. All 19 input fields have values and all four spectrum cross-checks agree. That earlier replay preceded confirmation of the project inputs. **Confirm project inputs** records the exact source and displayed values in a new run. Editing an input requires a fresh review. The building result includes 42 conditional column designs, 4 column failures, 41 held columns and 180 conditional beam designs. The two opening faces provide 14 recovered actions. None of the 14 meet the six-component field tolerance at the adjoining native control planes. The seven W22 free-body balances remain satisfied. At that checkpoint the wall schedule counted 12 of 30 panels. The 25 November table above gives the current schedule.

## Reading the governing wall design results

Workspace **7.0 · Wall design results** opens the five governing calculations for each pier and storey. In `RUN-8e123f88fb574073b94bdb0af78fc97e`, 64 of 80 cells have a numerical result with its governing combination, physical cut, demand and resistance or interaction method. The other 16 cells carry their source or detailing reason. The printable report and the 7.0 Excel export include the same calculations.

At P2 / +0.00, wall 472 Bottom, `Crack_SeisX_Soil` governs net-area compression (2,095.63 / 19,600.00 kN), design shear (1,975.25 / 3,402.55 kN) and horizontal joint friction (1,975.25 / 6,333.72 kN). `Crack_SeisX_UpSoil` governs the section PMM bound (42.74%) and the wall–beam joint at elevation 0.00 m (359.96 / 16,004.31 kN·m). Each check retains the combination and proposed reinforcement of its calculation owner.

The general ETABS scan sends the modal case. Column PMM requests also send the selected reinforcement policies. Live scan `RUN-4a11256ef5b9444d9b92bafc31097074` completed on the locked original model. Use **Run all wall checks** for a whole-building design run.

## xP2 wall actions across the W22 opening

Open **7.19–7.21** in whole-building run `RUN-59b1c63cbeb347b4b033b2cd4847d2c3`. The engine found the interior section change at −1.50 m. Five wall panels cross the lower face and six cross the upper face. All six are 0.40 m thick. The engine calculated **14/14 physical face–combination resultants**, checked them against native forces at the nearest full mesh sections, and balanced **7/7 W22 free bodies**. It also resolved **5/5 signed static combinations** and **8/8 seismic component bounds** at the C104 jamb.

For `Grav_Ult`, the recovered compressions are **2,790.74 kN below** and **2,921.13 kN above**. At the two native control planes the recovered axial component differs from native joint forces by **191.99 kN** and **173.72 kN**. Including the uniform load assigned to the control-edge corners leaves axial differences of **+2.18 kN** and **−33.93 kN**. For `Soil_Ult`, the W22 boundary balances **276.624 kN** of horizontal pressure and **71.379 kN** of downward weight. Maximum residual over all seven W22 force balances is **0.0000543 kN**. The open design decisions are section-force accuracy at the opening and the continuity and development of its reinforcement. The wall study retains both cut levels for the enclosure check. [Section results, mesh control and assumptions](engineering/WHOLE_BUILDING_ENGINE_20261122.md#wall-section-changes-inside-a-storey)

## Basement period comparison

Open **7.17** in whole-building run `RUN-7ecb0839bd794936869ab335651d5a72`. Both directional checks in TBDY §3.3.1.1(b) satisfy the 1.10 limit. Removing the masses at and below the specified ground floor, with the original stiffness, gives **0.457546 s in X** and **0.431784 s in Y**. The full/upper ratios are **1.026893** and **1.020456**. A separate block Ritz calculation reproduced the two upper periods within 0.000000001 s.

The workspace produced `RUN-7e082dc8514247488bd0248266052335` from **Run all wall checks** with the same input and sealed result digests. All 16 wall batch rows and the three signed storey cut results match the preceding run.

View **7.18** shows the enclosure geometry. The 18-panel wall path across three sides exists between −1.50 and 0.00 m. Below −1.50 m it breaks across the 3.40 m W22 bay. The wall check is assessing whether this opening and its transfer details meet the rigid enclosure condition in §3.3.1.1(a). Both cuts remain available for that check. The adopted project height for BYS uses the −5.15 m base. [Calculation, assumptions and reproduction](engineering/WHOLE_BUILDING_ENGINE_20261122.md#basement-periods-and-enclosure-in-the-original-building)

## Original wall sections and signed overturning actions

The signed cuts first appeared in `RUN-2d5ab7007688458f9d7a2f215e134942`. Workspace **7.15** shows six directional cut results. **7.16** identifies all 30 physical wall panels. Every assigned shell is 0.40 m thick. In xP2 the 3.40 m W22 panel starts at −1.50 m. Across that level the group grows from five panels to six, with gross areas of 12.64 and 14.00 m². W32/471 participates once in the foundation cut. The boundary calculation identifies 17 panels sharing elevations. Its former combined warning also covered a change of shell thickness.

All six actions balance against native ETABS storey results in **300/300 modal cuts** and **6/6 static cuts**. At −5.15 m the periodic wall shear ratios are **72.35% X and 83.50% Y**. At 0.00 m they are **24.81% X and 23.95% Y**. Treating P2–P5 as four separate piers at 0.00 m gives **16.35% X and 16.94% Y** for the sum of native centroid moments divided by the horizontal floor-load moment. The design base, basement coupling and eccentricity treatment govern project acceptance. [Six directional results and assumptions](engineering/WHOLE_BUILDING_ENGINE_20261122.md#original-signed-wall-and-storey-cuts)

## All wall checks in one building run

Select a verified all-column source and choose **Run all wall checks**. The saved result opens at **7.0**. The original building run `RUN-b613c30f60fc40cd956be1913ec09192` contains all **30 wall panels**, **15 assigned pier–storeys** and one additional row for unassigned wall **471**. Using the same source, the CLI and workspace HTTP action produced identical input and sealed result hashes. [Calculation and reference assumptions](engineering/WHOLE_BUILDING_ENGINE_20261122.md#all-wall-checks-in-one-building-run)

| Calculated scope | Original building |
| --- | --- |
| Axial compression on net concrete, in-plane shear reference and horizontal joint friction reference | 390/390 faces per check, two faces × 13 assigned combinations × 15 pier–storeys |
| Selected/proposed-cage seismic shear and horizontal joint friction | 12/15 pier–storeys, 192 face–combination results and 96 joint–combination results |
| Section PMM | 13/15 pier–storeys including yP1 |
| Panel reinforcement schedules | 17/30 physical panels |
| Individual directional overturning moments | 30/30 centroid amplitudes at 15 bottom cuts. The system share remains open. |

View **7.14** displays every pier for a load combination and face. It includes eight amplified controls. At P2/+0.00, `Cap_SeisX` gives 1,052.79 kN (107.35 tf) of in-plane shear. All 11 legible ETEX demands agree at print precision. Under the reference rough joint with 0.75% anchored vertical steel, YENI obtains a two-component demand of 1,053.67 kN, 7,091.96 kN resistance and 14.86% utilization. ETEX displays 23.23%. Actual reinforcement and the commercial resistance assumptions govern the interpretation.

At yP1 the batch checked 10/10 pressure ends on the five previously calculated panels and all 130 assigned end–combinations for those ends. The revised W28 bars are Ø14 at 39.5 mm. Both supports provide 750 mm for 745 mm of proposed straight embedment. Separate dowels carry the 277.80 kN/m pressure reaction bound with 295.04 kN/m resistance. View **7.13** reports the two transfer mechanisms and lists the other basement ends.

## Previous yP1 section and pressure design

The preceding yP1 run selected vertical and horizontal grids for **5/5 panels**. At the two ends of this folded pier, 13 assigned combinations and two additional soil combinations yield **30/30 pier-end checks**. The five individual web sections give 150 PMM bounds. All **75/75 panel–combination pressure checks** reach a bending and cracking-shear result. W28 governs at **30.83% vertical PMM**, **94.31% horizontal bending** and **94.68% horizontal cracking shear**. Its proposed steel on each face is Ø12 at 200 mm vertically and Ø22 at 99.04 mm horizontally.

Open saved run `RUN-24db21a1705e47b4973757cd6a3a4b96`. Workspace 7.11 shows the section forces and 7.12 shows the web reinforcement. The calculation assumes an equilibrated distribution of pier-end forces over the net webs and horizontally spanning pressure strips with zero relative transverse support movement. That run left local shell force distribution, combined shear and torsion, joint transfer and bar development open. Across the three multi-panel piers it covered **5/17 panels**, **26/78 assigned pier-end checks** and **65/221 assigned pressure checks**. The subsequent all-wall run above includes development and pressure transfer at both W28 supports. [Panel sizes, proposed bars and governing loads](engineering/WHOLE_BUILDING_ENGINE_20261122.md#basement-pier-yp1)

## Four original piers with conditional seismic section designs

P2–P5 now have an end-to-end conditional seismic design on **192/192 physical face–combination checks**, up from zero at the preceding checkpoint. The original building runner consumed both ends of 12/30 actual wall panels under eight native wall strength assignments. It evaluated the full axial interval with the proposed cage, the design moment and heightwise in-plane shear under both base scenarios, **96/96 horizontal joint–combinations** and **96/96 floor–pier combinations for Eq. 7.3 in the wall strong direction (§7.6.6.2)**. The highest PMM upper utilization is **42.74% at the P2 base**. The highest shear upper utilization is **58.05% at P2**, the highest friction ratio **31.19% at P2** and the highest Eq. 7.3 demand/strength ratio in the wall strong direction **12.64% at P3**. The 120 original static pier cuts, 42 conditional column designs, four failed column-to-mat details, 41 held columns and 180 selected beam designs retain their prior dispositions.

This calculation first appeared in saved run `RUN-a5a2859f6b874fcdb6180c8c2fb79da8`. Check 4.8 shows column SCWB under §7.3.5. Check 7.8 shows the conditional seismic wall sections and 7.9 shows the corresponding §7.6.6.2 floor moment comparison. Its scope includes the proposed two-curtain cages, roughened anchored joints, zero-axial rectangular beam ends and piecewise-linear storey diagrams. Original wall overturning still needs a common-origin directional cut or equivalent signed modal totals. [Section results and method](engineering/WHOLE_BUILDING_ENGINE_20261122.md#seismic-pier-design-on-the-original-building)

## Earlier pier gravity design and local seismic shear

The original locked ETABS model now has calculated web reinforcement, signed gravity PMM and in-plane seismic shear checks for P2–P5. These four piers comprise 12 of the 30 physical wall panels. The building engine evaluated both ends of every panel for all five native static wall combinations, **120/120**. P4 governs gravity PMM at **17.76%**. For all eight native seismic wall assignments the local 7.6.6.3 shear upper bound satisfies both wall-type resistance limits, **192/192**. P2 governs at **58.05%**. The separately solved METHOD model has its own **72/72** gravity results.

That checkpoint recorded the local shear and gravity results used by the seismic slice above. [Pier results and reproduction](engineering/WHOLE_BUILDING_ENGINE_20261122.md#pier-web-gravity-capacity-and-seismic-shear)

A commercial ETEX readback reproduced the original Cap_SeisX_Soil forces on all ten fully visible pier-storey rows in each view. The refreshed Crack_SeisX_Soil axial view also matches compression, capacity and utilization on all nine fully visible rows. At P2/+0.00 m ETEX confirms 213.69 tf and 10.69% for Crack_SeisX_Soil, and the earlier Cap_SeisX_Soil result gives 314.39 tf and 15.73%. The ETEX workbook gives 346.920 tf for the same proposed two curtains of Ø12/200 as the engine (346.963 tf). Across 12 rectangular pier-storey cuts the largest resistance difference is 0.04742 tf. Two filled ETEX reference exports reproduce the Quick Result area limit in 79/79 rows. At the compact building’s P2 section (4.00 × 0.40 m), 0.65 × 1.60 × 609.19203 gives 633.56 tf. All ten visible compact-building denominators and their displayed utilizations reproduce. ETEX’s saved solid-wall setting and the effective 0.65 factor still need interpretation. The installed cage remains unknown. [Detailed comparison](engineering/WHOLE_BUILDING_ENGINE_20261122.md#commercial-cross-check-at-p2)

## Earlier column, beam and pier confinement on the original building

The current whole-building run calculated tie schedules for **73/87 columns** and **180/180 beams**. On 4 columns the modelled mat is too shallow for the required confinement continuation. At +0.00 m, C21–C24 (217–220) have 600 mm available in mat 9A and require 800 mm. R14 now records **42 conditional, 4 failed and 41 held**. The 14 wall-coupled columns still require a coupled detailing basis.

Of 360 beam ends, 254 match a modelled column face. The remaining 106 schedules reference model cuts. The engine also sized both boundary zones and the transverse cages for 12/30 wall objects belonging to P2–P5. These are minimum-detail proposals based on 40 mm cover and 500 MPa tie steel. At that checkpoint the proposed web and end cages still needed a section demand and capacity check. GAP-015 moved from OPEN to PARTIAL with the four pier cages. Two GAPs are open and sixteen are partial. Slab flexure, punching and C104 local convergence are deferred. [Results and calculation assumptions](engineering/WHOLE_BUILDING_ENGINE_20261122.md#frame-and-wall-confinement)

## Earlier whole-building frame checkpoint

One `run-pipeline --whole-building` invocation now produces the building calculation and its printable report. **42/87 columns have conditional end-to-end R14 designs**, up from 26/87. The storey results are 1/32 at +0.00 m, 18/32 at +4.50 m and 23/23 at +9.00 m. For **180/180 beams**, the engine calculated the selected flexural sections and full capacity shear including gravity. B350 at +0.00 m governs at 64.68% in confinement. Of 45 held columns, 17 need mat rotational stiffness, 14 need supporting-wall rotational stiffness and 14 are wall-coupled.

The same run reports two conditional B2 threshold exceedances at +4.50 m and three unmet wall geometry subconditions. Its inventory includes the 84 slab, two mat and three occupied-storey diaphragm design scopes. The later confinement sprint deferred slab F116/291 and punching at the project owner’s request. The four-mesh C104 study is held for the convergence and detailing conditions recorded below. Engineering release is `NOT_READY`. [Full results, assumptions and single-command reproduction](engineering/WHOLE_BUILDING_ENGINE_20261122.md)

## Earlier 26-column frame-design checkpoint

**26 of the original 87 columns now have conditional end-to-end R14 designs.** Five new designs at +4.50 m took the count from 14 to 19. Seven new C20–C26 designs at +9.00 m raised it to 26. Coverage is 1/32 at +0.00 m, 18/32 at +4.50 m and 7/23 at +9.00 m. The twelve members retain 32Φ16 and Φ10/90. Their 108 signed PMM cuts, 288 assigned seismic cut bounds and 48 joint–directions reached numerical results. C22/57 at +9.00 m governs their static PMM at 44.00%.

The upper-storey calculation derived the eleven compression sums and both critical loads from all 23 of its frame columns. The whole-building run above completed the remaining +9.00 m members. Wall–frame stability, construction details and engineering approval remain open. [Member designs and reproduction](engineering/FRAME_DESIGN_MIDDLE_AND_UPPER_20261122.md)

## Previous +4.50 m frame-design checkpoint

At that checkpoint, **14 of 87 columns had an end-to-end conditional R14 design**, up from 2 of 87 on the same original building. Of the 18 physical columns C20–C37 at +4.50 m, 13 reach R14 and five require lower-end wall stiffness. Twelve designs are new. They use 32Φ16 and Φ10/90. Their signed second-order PMM results cover 108/108 gravity cuts and their assigned seismic corner bounds cover 288/288 cuts. All 48 joint–directions satisfy the panel bound. For strong column / weak beam, 40 are exempt for low axial force and eight satisfy the interval check.

C23 governs the new static PMM at 38.95%. An independent calculation gives 1,373.650116 kN·m radial resistance against 1,373.650349 kN·m in the runner. Across all 87 original columns the assigned axial cap calculations cover 696/696 seismic combinations for TBDY and 957/957 combinations for TS 500. The latter two counts already include the twelve new designs.

The five members queued after this checkpoint have since completed at +4.50 m. The +9.00 m storey inputs and its first seven designs are recorded above. Engineering release remains NOT_READY. [Member results and check counts](engineering/FRAME_STORY_DESIGN_SLICE_20261122.md)

## Prior C104 four-mesh result for the assigned demands

The signed ETABS results at C104 now include all four meshes. At −1.50 m immediately above the transition, the minimum axial force under Duct_SeisX_Soil changes from −359.497 to −403.805 kN. Changing horizontal spacing alone accounts for −45.906 kN, vertical spacing for +2.640 kN and their interaction for −1.042 kN. Both spacings also affect V2. Of 456 assigned A/D force and moment fields, 61 meet the fixed mesh budget. The six signed global base cases meet it on all 36 components. All 144 storey force comparisons meet it as well.

For each of six static cases on A and D, W22, W23 and their combined free body balance independently (36/36). The four native arrays reproduce all 1,824 assigned C104 fields and 576 signed coupled section fields. The 11 assigned combinations contain zero direct LC_EQX/LC_EQY terms. Under γE = 0.9 at the whole-model base, the fine model's additional RSA factors would be 1.022448 in X and 1.047187 in Y. The applicable project base and the normalization of the ETABS scale remain open. The current Windows suite passed 1,709 Python tests with one skip and all 11 JavaScript files. [Calculation, units and full scope](engineering/C104_ASSIGNED_DEMAND_AND_W23_20261122.md) · [Evidence ledger](VERIFICATION_LEDGER.json)

The next numerical check holds D's vertical spacing and W23 fixed and refines only W21/W22 horizontally, with P and V3 as named outputs. V2 also requires a vertical convergence check. C29's prior conditional R14 result is 2/87. C104 reinforcement continuity and coupled second order remain open. The 18-GAP inventory stands at 3 OPEN and 15 PARTIAL. [Active GAP assignment](ENGINEERING_GAPS.yaml)

### Scope of the preceding LC_EQX correction

The user identified LC_EQX as the equivalent-static reference for modal beta_tE scaling. This assignment led to the eleven-combination trace, the conditional whole-base/0 m comparisons and the measured local-demand investigation above. [Historical role correction](supervisor/LC_EQX_ROLE_CORRECTION_20261122.md)

## C104 first-order transition and C29 independent capacities

**C104** now has a signed six-component R08 result and a sealed HTML report for four physical faces. All 12 thin-body balances passed. A separate full-archive integration reproduced 288/288 components. At −1.50 m, 13/36 components below and 3/36 above met the predeclared 50/25 mm comparison. LC_EQX immediately above the transition changed M3 by −219.533 kN·m. W22 contributes −194.297 kN·m, principally from vertical-force moment arms. The W22/W23 contact at x = 77.40 m is the localized diagnostic candidate; its current priority depends on the actual-consumer trace above. The user supplied the model view as the only detail. Construction bar continuity and the coupled second-order demand remain open. [Calculation and units](engineering/C104_TRANSITION_AND_C29_CAPACITY_20261122.md)

**C29** now has 24/24 independently checked selected-cage PMM faces at 18 physical case-cuts. The largest capacity difference was 0.000471272 kN·m. The highest independent utilization was 17.647308% at the lower end of 142 under Grav_Ult. The complete Windows suite ran 1,705 Python tests with 1,704 passing and one symlink-permission skip. All 11 JavaScript files passed. The case counts and engineering scope are indexed in the [verification ledger](VERIFICATION_LEDGER.json).

### Supervisor review of a89f70f and next controlled comparison

The [milestone review and W22/W23 recipe](supervisor/C104_TRANSITION_REVIEW_20261122.md)
preserve those completed subscopes. Fourteen existing focused tests passed;
published component sums, capacity budgets and governing-face arithmetic were
independently checked. Private native captures and the 24-row oracle were not
replayed by this reviewer. The Windows full suite above remains separate evidence.

The dated review proposed measuring W22/W23 edge membership and the horizontal and vertical mesh effects. The four-mesh calculation above completes this source and sensitivity experiment. [Review-time plan](supervisor/c104_review_20261122/W22_TRANSFER_PLAN.json)

C29's former remaining 23 faces are
completed; further S06 work concerns axial limits, other sections and full-design
evidence. See `EV-SUPERVISOR-C104-MILESTONE-REVIEW-20261122`. All 18 GAP statuses
and the whole-building `NOT_READY` disposition remain unchanged.

## C29 first-order equilibrium and S00 replay

**S02 achieved all six signed upper-body balances** on the native eight-part C29 METHOD solution. At +0.00 the ultimate case gives 71,668.191834 kN from 32 columns and 21 walls. At +4.50 it gives 42,324.723152 kN from 32 columns and four walls. All 267 expected contributor instances are accounted for across the three cases. The greatest absolute difference from the independently assembled external load and self-weight is 0.000004916 kN. [Six-row calculation and design impact](engineering/C29_S00_S02_20261122.md)

**S00 completed the three audit repairs.** The same-input native replay preserved C29's complete factor traces, 18 case-cuts, all 24 PMM sides and six full-span comparisons. A complete-data imbalance now blocks the affected revised design, a signed absolute elevation retains its story-direction census, and receipt readers handle indices past 99.

C29's conditional R14 result is 2/87. The coupled method for 14 wall-connected columns and whole-building release remain open. [Next GAP-009 calculation](context/WORKER_HANDOFF_20261119.md#next-gap-009-calculation)

Windows ran 1,701 Python tests on the integrated software tree. 1,700 passed and one Windows symlink-permission test was skipped. All 11 JavaScript files passed. The 44 golden records retain 36 numerical matches, four interpretation differences and four insufficient sources. The tested code commit is `60fd80303b7e101673d65dde5e1edf75a6caa6cf`. [Windows run and source identities](VERIFICATION_LEDGER.json)

## Cross-review of the second audit and completed milestone — 22 November 2026

The [external audit review](supervisor/EXTERNAL_AUDIT_REVIEW_20261122.md)
reconciles the supplied report with `1a8fa44`. S00 and the six S02 first-order
balances remain completed. A reviewer run passed 55 existing focused tests;
the native/Windows runs above remain separately attributed. The older audit's
temperature totals are superseded. The +0.00 TP signed/compression difference
of 119.333413 kN explains why equilibrium uses signed forces while the preserved
conditional factor basis uses positive compression.

The review corrects the source-owner map, the C104 upper region (1.50 m of
C104/W21/W22 coupling), and the invalid general eight-corner invariance recipe.
The [audit-time worker checkpoint](supervisor/audit_20261122/WORKER_CHECKPOINT.json)
recorded S00/S02 completed, the initial S06 face and the then-proposed coupled
six-component transfer calculation. See `EV-EXTERNAL-AUDIT-REVIEW-20261122`.
No production changes, new native replay or full suite are claimed by this
documentation review. The latest 86 ledger records and all GAP statuses are
preserved before appending its own evidence.

## Supervisor system audit and execution roadmap — 21 November 2026

The [whole-project audit](supervisor/SYSTEM_AUDIT_20261121.md) inspects
implementation `c71a4dda4ab9453f428a38b3ed79931f8e6eeea3`. It updates the
[current architecture](ARCHITECTURE.md), provides [18 detailed GAP exit
recipes](supervisor/GAP_EXIT_RECIPES_20261121.md), a [canonical S00–S15
roadmap](supervisor/ROADMAP_20261121.md), and a [primary-source/reference
method strategy](supervisor/RESEARCH_AND_REFERENCE_STRATEGY_20261121.md).

Two existing-fixture production probes reproduced a negative-elevation /
expected-population defect and failure to make a complete-data equilibrium
contradiction ineligible for conditional factor consumption. A separate API
probe reproduced 100 receipts written / 99 read. These are documented
findings, **not production fixes or proof that native C29 is affected**.
See `EV-SUPERVISOR-SYSTEM-AUDIT-20261121` and the
[reproducible audit bundle](supervisor/audit_20261121/README.md).

The original assignment started **S00** on the existing owners. In parallel **S02** targeted exact-state
column-wall balance at the two existing C29 cuts; **S04/S06** prepare method
comparison and independent section verification. Full-body balance and a
qualified wall-frame second-order method have separate exits. The native
C29 12 factors / 24 PMM sides / six full-span convergence comparisons remain
completed within their conditional scope. The latest free-length census is
73 standalone / 14 coupled, not the older 59-member checkpoint.

No new full suite or live ETABS calculation was run for this documentation
audit. Existing Linux and user-supplied Windows test evidence below remains
separately attributed. GAP status is unchanged: **3 OPEN, 15 PARTIAL, 0 CLOSED**;
whole-building engineering release remains `NOT_READY`. S11–S15 explicitly
cover the missing wall, diaphragm, slab/beam SLS and foundation product domains.

## Windows offline verification of the published implementation

The user supplied the completed Windows `tools/test_offline.py` output for
clean tracked implementation `31a8b08c0553156cd612585513d9ac3a22e25573`:
**1,690 Python tests total, 1,689 passed, one skipped**, no failures or
errors, in 304.503 seconds; Python compilation and all 11 JavaScript test
files passed with reported Node.js `v26.13.1`. The final marker is
`OFFLINE_SOFTWARE_REGRESSIONS=PASS`. The fixed 44-record golden population
remains 36 numerical matches, four interpretation differences and four
insufficient-source records, with `acceptance_eligible=false` and
`engineering_release=NOT_READY`.

See `EV-WINDOWS-OFFLINE-31A8B08-20261121`. This is user-supplied Windows
execution evidence, recorded separately from the independently run Linux
suite below. The initial excerpt omitted the skipped test's name. A subsequently supplied transcript identifies the Windows symlink-permission skip in `test_vs11_column_bank`. The new ledger entry records the transcript hash. GitHub's branch was independently observed at the stated
commit before that documentation update. The requested concurrent
column-wall calculation is now recorded in the
[six-row C29 balance](engineering/C29_S00_S02_20261122.md).

## Completed C29 conditional comparison on native METHOD meshes

Windows ETABS supplied 18/18 finished gravity cases across the private 2/4/8
meshes, six displacement components, exact first-order story column forces
and 87 modifier vectors per mesh. The original EDB hash matches its frozen
identity. The normal runner sealed **RUN-56f3f5ea4a8947dab3c25676c448a81e** with all 16 stages.
R08 calculated **12 revised factors and 24 revised design-moment/PMM rows**
at 18 common physical case-cuts. The original R14 result is 2/87 conditional,
with eight connected beams and 16 X plus 16 Y checks at joint 40.

The adopted frame scenario uses all 32 frame-column compressions per story
and proven isolated-column critical-load sums. Those sums use 18 columns
at +0.00 and 32 at +4.50. The revised comparisons use 32Phi16 and Phi10/90.

| Column | Combination | Frame Nd (kN) | Beta M2 | Beta M3 | Governing revised PMM |
| --- | --- | ---: | ---: | ---: | ---: |
| 225 | Grav_Ult | 46716.80 | 1.08411929 | 1.07630761 | 12.795% |
| 225 | Grav_TempNeg | 35214.69 | 1.06212173 | 1.05645923 | 9.735% |
| 225 | Grav_TempPos | 32469.77 | 1.05700343 | 1.05183024 | 9.590% |
| 142 | Grav_Ult | 36255.50 | 1.03910183 | 1.04069001 | 17.647% |
| 142 | Grav_TempNeg | 26251.79 | 1.02814730 | 1.02927801 | 13.621% |
| 142 | Grav_TempPos | 26159.96 | 1.02790529 | 1.02902601 | 13.746% |

Both members recover the full span on all three meshes. The table gives
mm @ m from the I face and the 4-to-8 comparison budget in mm.

| Column | Combination | 4-part peak @ station | 8-part peak @ station | Withheld joint difference | Total bound |
| --- | --- | ---: | ---: | ---: | ---: |
| 225 | Grav_Ult | 1.023139 @ 2.911621 | 1.023166 @ 2.911621 | 0.00018927 | 0.00040128 |
| 225 | Grav_TempNeg | 0.746509 @ 2.955078 | 0.746522 @ 2.955078 | 0.00010611 | 0.00023089 |
| 225 | Grav_TempPos | 0.732022 @ 2.868164 | 0.732037 @ 2.868164 | 0.00009411 | 0.00019951 |
| 142 | Grav_Ult | 0.574600 @ 1.283984 | 0.574618 @ 1.283984 | 0.00007259 | 0.00016181 |
| 142 | Grav_TempNeg | 0.412087 @ 1.276562 | 0.412097 @ 1.276562 | 0.00003843 | 0.00008550 |
| 142 | Grav_TempPos | 0.420451 @ 1.283984 | 0.420461 @ 1.283984 | 0.00003803 | 0.00008461 |

All six 4-to-8 comparisons meet the 0.01 mm limit. The original, direct
P-Delta and revised signed moment/PMM columns are in the sealed report.

At that historical checkpoint, the full column–wall free body was unresolved at
+0.00 (32 columns, 21 walls) and +4.50 (32 columns, four walls). S02 subsequently
completed the six signed upper-body balances, as recorded above. The wall-frame
critical-load basis and `STORY_WALL_CRITICAL_LOAD_METHOD_UNSUPPORTED` remain open.
See `EV-C29-NATIVE-CONDITIONAL-TS500-20261121` for the same-generation numerical scope and tests.

## Report reconstruction and production sway-scalar binding

The private reference inventory now contains 26 actual Drive files: 20 DOCX
and six PDFs with 1,256 PDF pages. This is an inventory, not 26 fully verified
reports. Source-linked arithmetic reproduces 54 story Q and beta-s rows,
864 frame-column k rows and 53/54 story Nk sums. All 124 frame-column
critical tuples bind to a same-case end; of eight wall designs, six retain
an unidentified M22 transformation. The PDF review reproduces 172 theta
rows and 12 selected column-shear cases. See the
[reconstruction note](engineering/REPORT_SWAY_RECONSTRUCTION_20261121.md)
and `EV-REPORT-SWAY-RECONSTRUCTION-20261121` for scope and unresolved cases.

Three existing GOLDEN-01/02 sway comparisons now call the production
`ts500_column.sway_phi_reference` scalar with hash-bound printed inputs.
The unchanged 44-record population has **36 numerical matches, four
interpretation differences and four insufficient-source records**. This
does not authorize automatic sway classification or close GAP-016.
All 36 recovered GOLDEN-02 adopted-factor rows match beta times beta-s;
zero match MAX, while the displayed-lk product condition triggers in zero
rows. The selection interpretation remains open. Raw reports, identities
and complete row datasets stay in the private companion bundle.

Fresh verification on baseline `35fd32326f9014e77a31080ee69591eea8775378`
plus the recorded patch passed 1,690 Python tests with zero skips and all
11 JavaScript test files. The ledger records commands and tested-file hashes.
This report milestone does not rerun ETABS or change the native C29 result
at that date. The subsequent S02 result completes its six first-order balances;
the conditional method and engineering acceptance limits remain in force.
The dated checkpoints below preserve
their historical measurements; later native evidence supersedes their
then-open C29 replay and full-span tasks.

## Fixed story-source execution defects

The [story-input patch](engineering/C29_STORY_INPUT_FIX_20261121.md) separates
same-generation story-contributor modifiers from the exact paired-member map
and filters native Frame rows before matching mesh IDs. The former contract
could not admit modifiers for non-paired story columns; the latter could confuse
generated Shell identifiers with Frame identifiers. R08's method is v14.
The normal-runner regression consumes the additional column's actual EI/Nk
through the revised factor and PMM owners. See `EV-C29-STORY-CONTRIBUTOR-FIX-20261121`.

At this earlier Linux patch checkpoint, the original revised-model replay
was not run and native deformation recovery was the next task. The later
native METHOD result above completes that recovery and the conditional
frame comparison. Preserve the original C29 2/87 result and the unresolved
full column-wall critical-load method.

## Revised C29 calculation and next original-model inputs

The existing R08 owner now calculates revised story factors and full-span
deformation on source-bound inputs. The normal runner sealed the manufactured
example through selected-cage PMM, R14 and the report. It calculates beta
1.0288216815 on each axis, compares three physical cuts and four native sides,
and finds a 0.8999996 mm interior peak. The explicit replay matches all 12
fixture stages. See [numerical results](engineering/C29_QUALIFIED_GRAVITY_COMPARISON_20261121.md) and
`EV-C29-QUALIFIED-GRAVITY-COMPARISON-20261121`.

At this historical fixture checkpoint, the original revised-model replay
was **NOT_RUN** and the 8-part METHOD clone had solved 6/6 cases. The native
checkpoint above subsequently completed all 2/4/8 readbacks, full-span
recovery and the conditional same-generation frame comparison. Its 12
factors and 24 PMM sides supersede this earlier execution status. Concurrent
column-wall resultants, upper free-body equilibrium and a supported wall
or coupled wall-frame critical-load method remain open. Keep the original
C29 2/87 conditional result and its beam and joint inputs. The
[calculation task](engineering/C29_CALCULATION_COMPLETION_TASK_20261121.md)
preserves the original completion criteria.

## Archived C29 common cuts and native-node samples

The independent audit reproduced the archived original-source Nmax run
across all 16 sealed stages. The separate R08 method comparison now uses
its 18 physical case-cuts as the reference for the finest matched-EI
model. Interface cuts keep both refined element sides. The report places
each model's local axial force, the first-order axial maximum, both
orders' moments, design moments and selected-cage PMM at the same location.
Within the eight-part model under Grav_Ult, the largest direct signed M2
change for 225 is +2.0011 kN·m at the I face, while its magnitude drops by
2.0011 kN·m. For 142 the upper side of the midpoint changes by +0.7465 kN·m,
with its magnitude increasing by 0.7465 kN·m.

At the shared 4/8-part nodes, the maximum transverse chord-relative
vector difference is 4.7224e-6 mm (225) and 8.0358e-7 mm (142). The
0.01 mm common-node criterion passes for both members. The observed
peak under Grav_Ult shifts from 3.3375 m to 2.78125 m for 225 and
0.950 m to 1.425 m for 142, measured from the I face. These are samples
at different native joints. The full-span peak between joints was unverified
at this archived checkpoint; the later METHOD recovery above resolves that
numerical scope without changing these earlier native-node samples.

The original-source result is 2/87 conditional numerical closures. The later
METHOD checkpoint supplies the adopted frame-column critical-load scope and
source-qualified inter-node deformation. GAP-009 still requires the full
concurrent column-wall compression and qualified wall-frame critical-load
method, together with the remaining engineering acceptance.
See `EV-C29-COMMON-CUT-COMPARISON-20261121`.

## Original C29 with explicit self-weight Nmax

Windows replay `RUN-be9d8258796f4dfca1a3609453e94e53` uses the frozen parent of
the C29 matched-EI scenario. Three signed gravity combinations at three
physical cuts per member give 18/18 eligible and consumed cuts. The largest
absolute primitive-case axial superposition residual is 5.084e-13 kN. The
coefficient uses each combination's Nmax. Eccentricity and PMM use each
cut's local N. Both parts select 32Φ16 and Φ10/90 in this scenario.

| C29 member | Grav_Ult Nmax (kN) | Governing static PMM | Spectral PMM bound | Capacity shear / TS 500 resistance | Capacity shear / zero-concrete resistance |
| --- | ---: | ---: | ---: | ---: | ---: |
| 225 | 3240.466 | 0.213469 | 0.356908 | 0.538602 | 0.757645 |
| 142 | 2158.045 | 0.295470 | 0.353906 | 0.578302 | 0.793044 |

Grav_Ult at each I face governs the signed static PMM. R14 binds design
shear for all eight distinct connected beams. Joint 40 has 16/16 seismic
axial interval checks in each direction. The minimum sampled normalized
SCWB ratios are 2.187944 in X and 3.263833 in Y. R14 records 2/87
conditionally numerically closed, with both C29 members carrying the
explicit axial idealization acceptance gate.

GAP-009 remains partial. The Nmax idealization requires engineering
acceptance. Same-run frame inputs and peak local deformation, which were
the next tasks at this checkpoint, are supplied by the later native METHOD
comparison above. Recover this earlier private run from
`EV-C29-SELF-WEIGHT-NMAX-LOCAL-20261121`; retain its separate source and scope.

## Executable variable-axial design slice

The inspected integration base is `eb6328290a66484c8ddbc8ba37158be270b8fc5d`.
The new `work/c29-variable-axial-slice-20261121` milestone extends the existing
runner: explicit self-weight Nmax inputs now reach the actual local
magnification, selected-section PMM and R14 consumers. The original source
vectors and each section's local N are retained. No new solver or ETABS route
is introduced.

The public normal-pipeline example calculates two columns, four beams, thirty
signed case-cuts and sixteen unique interior-joint SCWB comparisons. The same
source closes zero columns under the default applicability and two conditionally
under the explicit idealization. Both retain engineering acceptance pending.
The example is `CONTRACT_FIXTURE / GENERATED_OFFLINE_NOT_ETABS`; it is not an
original C29 replay. Fresh commands, results and tested-file identities are in
[the verification record](engineering/variable_axial_slice_20261121/VERIFICATION_RESULTS.json).
The final Linux run passed 1,671 Python tests and 11 JavaScript test files, with
zero Python skips. The isolated wheel passed 519 overlapping tests. Normal
CLI/Web replay is `IDENTICAL`; the existing 44-record golden bank remains
33 numerical matches, 7 insufficient-source records and 4 interpretation
differences. These are fresh runs for this milestone, separate from the older
private Windows results below.

The Windows continuation above prepared the explicit scenario from the
finalized original-source C29 receipt and ran the existing pipeline.
Use the [exact continuation commands](engineering/VARIABLE_AXIAL_SLICE_20261121.md#continue-the-actual-c29-from-its-sealed-original-source).
This continuation reuses the current selected TS 500 inputs; it does not require
another ETABS solve or replace the matched-EI experiment below. Preserve any
newer local basis and use its actual receipt. The published implementation's
public fixture record covers the remote environment. The Windows replay above
records the original-building result.

GAP-009 remains `PARTIAL`. The numerical idealization awaits acceptance for
variable axial force. The public fixture checkpoint predates the Windows
calculation above. See `EV-VARIABLE-AXIAL-NUMERICAL-SLICE-20261121`.

## C29 matched effective stiffness and mesh refinement

The private ETABS study finished 18 cases. Each 2, 4 and 8 part mesh used
the same three full-vector first-order/P–Delta pairs at C29 members 225 and
142. Both local bending axes used the existing selected TS 500 EI of
2.2683142345e14 N·mm². The native material modulus, section inertia and
section modifier give an object modifier of 0.2792206663. The experiment
uses the original stiffness basis for neighboring frames, slabs, walls and
the foundation. The original support joints, frame releases, axes and end
offsets preserve clear lengths of 4.45 m and 3.80 m. The final SHA-256
readback verifies the original EDB.

The normal R08 → R14 comparison retains the original 18-cut control and
separately keeps every signed refined cut, including both sides of internal
junctions. The 2, 4 and 8 part levels have 30, 60 and 120 paired cuts per
member. First-order control, failed PMM assessments and unresolved cuts are
reported separately. Original selected TS 500 design demand is reproduced.

At eight parts, Grav_Ult governs both members on the I physical face.
ETABS P–Delta PMM is 0.118455 for 225 and 0.169611 for 142. All 420 refined
cut assessments resolve within the selected section capacity surface.

Common signed forces, full-mesh force extrema and PMM meet the preset
numerical tolerances from four to eight parts. The comparison uses 1%
relative tolerance and absolute tolerances of 0.1 kN, 0.1 kN·m, 0.001 PMM
and 0.01 mm. The sampled peak node-chord
bow under Grav_Ult changes from 0.9912 to 1.0204 mm (225) and from 0.5430
to 0.5693 mm (142). This exceeds the preset bow tolerance. At the shared
nodes the transverse chord-relative vector changes by at most 4.73e-6 mm
and 8.04e-7 mm respectively. Both peak sample locations move to joints
added in the eight part mesh. This historical sampled-peak outcome was
`OUTSIDE_NUMERICAL_TOLERANCE`; it is not the later recovered full-span result.

The next tasks at this checkpoint were within-element displacement recovery
and revised same-cut TS 500 PMM. The native METHOD result above completes
both under the adopted frame-column scope. Simultaneous full column-wall
compression and a supported wall-frame critical-load method remain open.
This earlier matched-EI scenario recorded 0/87 numerically closed; retain
that run-specific result rather than relabeling it with later outcomes.
See `EV-C29-MATCHED-EI-REFINEMENT-20261121` for the native and sealed run IDs.

## C29 matched ETABS gravity solutions

The selected calculation remains the existing TS 500 magnification path.
The ETABS pair is a signed comparison input to R08 under the same selected
cage and physical cut identities. R14 records its comparison outcome beside
the selected calculation. The variable-axial gate uses observed signed PMM
cut forces independently of the self-weight breakdown and archived-order log.

The private copy ran `Grav_Ult`, `Grav_TempNeg` and `Grav_TempPos` as six
full-vector static solutions. For each combination the two nonlinear-static
case definitions differ only in geometric nonlinearity, from none to P–Delta.
At all 18 C29 cuts the control reproduced the original six force components.
R08 compares the P–Delta vector on the same cage using minimum eccentricity
and unit amplification, alongside the selected TS 500 design moments.

ETABS used the original stiffness and one analysis frame element per C29
member. The paired scope establishes the effect of changing analysis order
under that setting. ETABS EI was 8.123733e14 N·mm² in both local axes.
Selected TS 500 EI was 2.268314e14 N·mm². The native first-order control
residual was below 7.2e-8 kN and 3.9e-8 kN·m in all six components.

| C29 member | ETABS P–Delta governing cut | ETABS PMM | Selected TS 500 PMM |
| --- | --- | ---: | ---: |
| 225 | Grav_Ult at 2.225 m | 0.130354 | 0.213469 |
| 142 | Grav_Ult at 0.000 m | 0.272729 | 0.295470 |

The largest native moment changes were 1.250076 kN·m in M2 and 0.288289
kN·m in M3, both at the 225 base under Grav_Ult. Local P–delta mesh
convergence and the variable-axial method were open in this earlier R14 run.
The later METHOD full-span result addresses the numerical mesh scope;
method acceptance remains separate. The spectral
scope and joint 40 SCWB remain as recorded in the prior calculation. See
`EV-C29-PAIRED-GRAVITY-20261121`.

Use a matched stiffness basis and a converged representation of local
P–delta for any subsequent numerical qualification. The selected TS 500
story method still requires concurrent column and wall compression and the
qualified critical-load population. C104 retains its separate wall
reinforcement and connection dependency.

## C29 project roles, archived solution order and gravity equilibrium

The C29 force request still carries the exact assigned gravity and ductile
groups. The complete same-capture catalog resolves all seven configured upper
project roles. The declared C29 calculation uses six roles, including the
capacity and joint roles on the existing `Cap_Seis*` family, drift on
`Crack_Seis*`, and weight on `WGHT`. Wall design remains outside that scope.
Model, demand and engineering approval remain open.

R03 reads the supplied archived ETABS log and model export. It reconciles all
15 native cases, 100 modal modes and both spectrum parent relations to the
frozen source. EDZ is configured to use the preset. The export shows preset
P–Delta disabled, and the completed solver blocks show zero-state stiffness.
The order record flows to PMM and R08. Independent model-generation approval
remains pending. The solver input artifacts are kept in the private input
archive and sealed reports retain their binding digests.

At the three physical cuts of each C29 member, the primitive signed cases
reproduce the three assigned gravity combinations. LC_DL supplies the entire
observed axial gradient. The model export has a unit weight of 24.992619
kN/m³, the 0.80 × 0.80 m section has weight modifier 1, and the Grav_Ult
factor on LC_DL is 1.4. The observed factored gradient is 22.393386624 kN/m
in both members. See `EV-C29-R03-ORDER-AXIAL-BALANCE-20261121`.

The sealed replay retained the prior PMM and shear utilization and the joint 40
SCWB intervals. It calculated 18 signed PMM cuts, 48 spectral case-cuts and
32 direction-combination shear results for C29. R14 remains partial for all 87
columns. Both C29 members retain the variable-axial method qualification gate.

The newer comparison above ran the exact three gravity coefficient vectors.
Keep joint 40's interval SCWB result and the nonconcurrent spectral-corner
scope during the subsequent method qualification.

## Windows replay: C29 second-order sensitivity through the normal pipeline

The inspected feature commit `32b3158400be1e7c822d40099edbb016ab49c108`
is directly based on the then-current baseline `0f1a809`. Windows rediscovery
ran 1,640 Python tests with one OS symlink skip and passed all 11 JavaScript
test files. The public CLI fixtures repeated 1/1 and 2/2 conditional numeric
column closure. The 44-row report gate reproduced 33 numerical, seven
insufficient-source or method, and four interpretation differences.

Two frozen-source runs used the existing CLI and the same sealed original
ETABS parent. The control retained the existing design policies. The second
added a C29-only sensitivity using the verified physical spans, calibrated
axis-specific K, Rm=1, Cm=1, Eq. (7.21), the effective-length reading of
Eq. (7.29) and unit TBDY global factors. Each member computed nine signed
static cut results and 24 assigned spectral case-cuts (192 sampled corners).

| C29 member | Clear length | K M2 / M3 | Max signed PMM | Max spectral corner PMM |
| --- | ---: | ---: | ---: | ---: |
| 225 at +0.00 | 4.45 m | 1.623 / 1.646 | 0.213469 | 0.356908 |
| 142 at +4.50 | 3.80 m | 2.060 / 2.137 | 0.295470 | 0.353906 |

Both R08 records report `ADOPTED_SECOND_ORDER_CALCULATED_NOT_PROVEN`.
The sensitivity includes all frame-column compression in the story totals,
uses the available frame-column critical loads, and leaves wall-shell
compression and coupled critical loads open. At the three `Grav_Ult` cuts,
the compression varies by 99.651 and 85.095 kN respectively. TS 500 §7.6's
approximate constant-axial-force premise still needs engineering resolution.
Spectral corners are sampled from nonconcurrent envelopes. R10 evaluated all
16 assigned shear direction-case pairs per member without D reduction. Maximum
selected-cage shear resistance utilization was 0.520544 for 225 and 0.654872
for 142. The interval SCWB reference at shared joint 40 was sufficient in both
directions. R14 remains partial for all 87 columns.

The newer checkpoint above records the R03 role and order results. C104 still
requires the W21/W22 connection and reinforcement basis to carry the coupled
section through the wall transition. The actual-owner alpha-below-one example
remains open. See `EV-C29-ADOPTED-BASIS-LOCAL-20261121` for the initial replay
identities.

## Remote implementation: adopted inputs consumed by the normal design path

Feature branch: `work/vertical-slice-adopted-basis-20261121`, based on the inspected
`baseline/local_import` commit `0f1a809299ed0dbb6e0ecfde77be0642e1771ce3`.
This remote task did not inspect unpublished Windows changes or replay the latest
private original-building source. Preserve the original-model checkpoints below.

The existing runner now consumes explicit source-bound K/Rm/EI/sway decisions in
the selected R08 calculation. R03 admits declared calculation assumptions with
complete native definitions and design groups while retaining engineering
acceptance. R14 qualifies that exact source/cage/result context for conditional
numerical completion. Native failures and missing cut populations still block.
No second solver, runner or ETABS connection was introduced.

Public synthetic examples run all actual owners from source to sealed report:
one column/two roof beams and two columns/four beams with an interior joint.
The latter has 30 signed cut rows and 16 actual interior SCWB comparisons.
An explicit Phi10/90 trial remains partial; Phi12/70 completes the two-column
numerical slice. These are `CONTRACT_FIXTURE` examples, not original-building or
live-ETABS verification. Engineering release remains `NOT_READY`.

Other implemented corrections preserve scoped alpha applicability beside an
unresolved member, permit existing bounded cage reselection when alpha is not
required, propagate a proven native brittle-shear exceedance, and withhold the
isolated-column method for possible nonmatching interior wall contacts.
An actual-owner numerical stress test also triggers one native-demand cage retry
from 32Phi16 to 34Phi16, with final PMM utilization 0.9886972. It is a declared
K=5/Rm=1 fixture, not a physically approved restraint model or alpha-below-one test.
The fresh golden result is 33 numerical matches, seven insufficient-source/method
records and four interpretation differences among the same 44 IDs. Exact full
test results, hashes and commands are in [the implementation verification](engineering/vertical_slice_20261121/VERIFICATION_RESULTS.json).
The 73-control recipe map, 44 report comparisons and historical 333 arithmetic
assertions remain separate populations.

The Windows checkpoint above records the subsequent original-model replay and
the remaining calculation inputs.

Read [the implementation report and runnable commands](engineering/VERTICAL_SLICE_20261121.md).
Ledger entry: `EV-VERTICAL-SLICE-ADOPTED-BASIS-20261121`. The report identifies
what was directly executed and what remains `NOT_RUN`.

Start each assignment at [AGENTS.md](../AGENTS.md). The
[worker handoff](context/WORKER_HANDOFF_20261119.md) and
[project charter and source guide](context/PROJECT_CHARTER.md) are available
in a GitHub checkout. Follow the [November 18 full recipe](engineering/reference/recipe_20261118/delivery/RECIPE.md)
and its [six-step calculation sequence](engineering/reference/recipe_20261118/delivery/PRIORITY_CHAIN.json).

## C104 common-joint mesh and assigned spectral sway

The authorized C104 Save As solved all 15 original load cases at both
50 and 25 mm vertical mesh steps. All 103 and 206 C104 segments share
exact nodes with W21/W22, respectively. The 25 mm mesh balances all six
signed loads at 112 generated interior nodes. The largest component
residuals are 2.87 × 10⁻⁹ kN and 2.34 × 10⁻¹¹ kN·m. At elevation
−0.75 m on the lower face, Duct_SeisX Min V2 is −4.08 kN in the
original, −256.19 kN at 50 mm and −276.31 kN at 25 mm. Across the six
matched cut faces, refinement changes V3 by up to 50.46 kN and torsion
by up to 32.09 kN·m. The first three modal frequencies change by at most
0.013% between the two common-joint meshes.

The first-order C104 shear screen covers all 356 reported cut sides
and eight assigned seismic combinations on the 25 mm mesh. It finds a
maximum Vd of 292.99 kN and Vd/Vsw of 0.208 for the 32Φ16 cage with
Φ10/90 ties. Sampled first-order spectral PMM utilization is 0.331,
0.327 and 0.325 for the three models. These checks use the stated
candidate reinforcement and cover first-order actions and sampled PMM
points. R10 withholds capacity shear based on an offset proxy wherever
the physical record shows interior wall coupling. R14 carries this as
an unresolved two-axis capacity shear check.

The supplied model view matches the native parts at C104. W21 runs
from −5.15 to 0.00 m and W22 joins C104 from −1.50 to 0.00 m. For
the centered 80 × 80 cm column and 40 cm walls, the geometric union
counts each overlap once. Its gross area is 3.28 m² below −1.50 m
and 4.48 m² above. Its corresponding centroidal inertia about Y is
16.669 and 38.475 m⁴. These are geometry inputs for the conditional
coupled section. The reinforcement and connection detail are needed
for section strength and effective stiffness. The `xP2` output includes
six shell objects (W21–W26). C104 has a separate frame assignment.
Preserve the specific C104/W21/W22 cut population when comparing actions.
See `EV-GAP006-C104-REFINEMENT-20261121`,
`EV-GAP006-C104-SECTION-PROFILE-20261121` and
`EV-R10-WALL-COUPLED-CAPACITY-SPAN-20261121`.

R08 retains the native cut evidence for the 14 wall-coupled columns and
withholds isolated Euler loads, moment magnification and magnified PMM
for those members. C104's signed axial force changes across interior
nodes where load transfers to the wall. TS 500 §7.6.2 limits the
approximate method to columns with invariant section and axial force
along the height. The normal pipeline replay evaluates the other 73
members and carries the coupled-model requirement into R14.
The alpha design feasibility check now flags those same 14 missing
second-order references.

The eight original assigned seismic combinations now have 48 story/axis
sway references and 1,752 local magnified moment boxes for 73 columns.
The sensitivity uses `Rm = 1`, conditional restraint scenarios and upper
frame-column compression. It gives no wall-frame critical-load credit.
Both readings of Eq. (7.29) use the ordinary maximum branch in the 3,504
member-axis evaluations. C29 utilization reaches 0.362 for 225 and 0.356
for 142 over 576 capacity samples. The samples use axial endpoints and
midpoints. The factors remain separate from TBDY global amplification.
The original ETABS solver log confirms that all 12 named static cases and
the 100-mode Ritz case used unstressed stiffness. RSX and RSY inherit
that modal basis. Each of the 11 assigned combinations uses those cases.
Use `EV-GAP009-ORIGINAL-FIRST-ORDER-20261121` as the first-order reference.
GAP-009 still requires second-order demands for the 14 coupled members.
The design run must bind the chosen model, stiffness and creep basis,
and consume the appropriate order of demand once.

## Wall contacts, complete cut census and C29 story magnification reference

The original mesh, output assignments and offsets independently define
402 column cuts. All 957 member/combination cut inventories and their
7,638 native force rows match, including the element sides at shared
stations and the expected signed or Min/Max step population. This
resolves the independent cut census for the archived original model.

At +4.50, the 14 previously unbound columns now have 3.80 m clear length.
Their basement walls end at the lower slab joint and the upper beam
soffit matches the native J cut. The model now supplies standalone
clear lengths for 73 columns. The other 14, all at +0.00, have wall
mesh contacts inside the column height. Thirteen share an edge with
the wall shells on every frame segment. Member 211 (C104) shares five
of eight edges. A read of the unchanged original ETABS model confirmed
automatic edge constraints on W21 and W22 and placed all three
nonmatching segments on those shell edges. The three signed control
cases provide a displacement comparison. The internal constraint
equations and the local force-transfer basis for the coupled members
remain open. See `EV-GAP006-C104-AUTO-EDGE-20261121`. These 14 members
retain their native cuts and require a coupled wall-frame assessment.

The eight signed static load sets give 48 story/axis comparisons using
TS 500 Eq. (7.27)–(7.28) as a reference. Each numerator includes all
frame-column compression. At +0.00 only the 18 columns with independently
verified spans contribute critical-load credit. The assumed stiffness
uses the `Rm = 1` sensitivity endpoint, bare beam webs, and the largest
of the checked effective-length scenarios for each member. The
largest story factor in each direction is:

| Story | X | Y |
| --- | ---: | ---: |
| +0.00 | 1.526948 | 1.615136 |
| +4.50 | 1.065127 | 1.063191 |
| +9.00 | 1.030506 | 1.030045 |

Using the measured mat reference at C29 and the same signed vectors
and factors, the selected-cage PMM calculation stays within the reference
surface at all 48 cuts across both segments. The governing utilization
is 0.399996 for 225 and 0.396161 for 142. The assigned spectral design
scope still requires a qualified analysis basis, an adopted creep
convention and qualified wall-frame stiffness. See
`EV-GAP006-WALL-MESH-AND-CUTS-20261121` and
`EV-GAP009-SIGNED-STORY-MAGNIFICATION-20261121` in the
[verification ledger](VERIFICATION_LEDGER.json).

## C29 mat rotation and calibrated effective-length reference

The approved second Save As ran four signed 1 kN·m cases at node 934.
ETABS staged analysis activated only the two original mat areas and used
their original soil springs. The horizontal translations were zero.
The applied moments and base reactions balanced to within 9 × 10⁻¹³
kN·m. The isolated mat's rotational stiffness with the orthogonal moment
free was 1,844,987 kN·m/rad about X and 1,903,671 kN·m/rad about Y.

At joints 40 and 6, the connected floor strips changed the flange
comparison for C29. The four full-span single-sided checks and the
three double-sided checks use the TS 500 §6.3.6 inner-span reference
`lp = 0.60L` and its geometric caps. One beam has no verified
continuous strip. The lower column uses the measured mat rotation
in an elastic prismatic sway model with a `3 Ec Σ(Icr/L)` beam-end
reference at joint 40. The upper column uses TS 500 Eq. (7.15).

| C29 member axis | Reference k | Effective length (m) | Slenderness |
| --- | ---: | ---: | ---: |
| 225 M2 | 1.62265 | 7.22081 | 31.2670 |
| 225 M3 | 1.64582 | 7.32389 | 31.7134 |
| 142 M2 | 2.05975 | 7.82706 | 33.8921 |
| 142 M3 | 2.13676 | 8.11970 | 35.1594 |

All four references exceed the sway-permitted neglect limit of 22.
The Eq. (7.29) readings agree in the 16 checked signed instances.
Original primitive column shears reproduced the 24 signed story
references. Twelve signed Eq. (7.23) ratios have opposing permanent
and total shears. Determine their creep convention before applying
them to stiffness. The adopted member stiffness and complete story
Eq. (7.27)–(7.28) sums are required for final moment magnification.
The maximum checked column compression subtotals at the common I cuts
are 47,489 kN at +0.00, 36,570 kN at +4.50 and 17,665 kN at +9.00.
At this checkpoint, both lower stories had 14 unbound column clear lengths.
See `EV-C29-MAT-ROTATION-CALIBRATED-LENGTH-20261121` in the
[verification ledger](VERIFICATION_LEDGER.json).

## R08 mat horizontal boundary

The existing ETABS gateway read the restraints and local axes of all 119
column-end joints. R08 matches the point IDs to the native mat mesh and
the same-source spectral displacement rows. The original model has 32
mat-supported columns. All 32 restrain global UX and UY at the base.
R08 calculates all 64 corresponding endpoint differentials because the
base value is zero in each matching response-spectrum case. For lower
C29 (225), joint 934 to 40, the values are 1.956 mm in RSX/X and
1.931 mm in RSY/Y. The normal report and R14 carry the boundary result.

The fresh run reproduced 7,638 assigned native force rows and 1,392 R10
case/axis shear calculations. R14 still records 11 open conditions for
59 columns and 12 for 28.
See `EV-R08-MAT-HORIZONTAL-BOUNDARY-20261121` in the
[verification ledger](VERIFICATION_LEDGER.json).

## TS 500 sway reference on the private ETABS copy

Under matched vertical loads and signed X/Y lateral loads, ETABS solved
eight first-order, eight P-Delta and eight linear-control cases. The
linear controls agreed at all 1,392 column ends across the eight load
sets. The absolute difference exceeded 5% of the first-order moment in
105 of 2,784 comparisons, with at least one exceedance in each of the
six occupied story directions. C29's upper column 142 was within the
limit in 32 of 32 comparisons. The lower column 225 exceeded it at the
mat end in M3 for both negative-Y cases.

These results do not qualify the sway-prevented shortcut under TS 500
§7.6.2.1 for the tested load sets. The reference cases used the original
`Grav_Service` and `Grav_Ult` factors with signed `LC_EQX` or `LC_EQY`.
The assigned R08 spectral design demand retains its own approval gate.
Use `EV-R08-TS500-PAIRED-STATIC-20261121` for the classification check.
The current calibrated effective-length reference above advances the
sway-permitted route.

## C29 TS 500 effective length reference

R08 now calculates the two directional effective-length scenarios from the
framing at joints 40 and 6. The stiffness ratios use the native member axis
lengths. The effective length uses the verified clear span. A beam web
scenario and an assumed flange comparison bracket the two chosen section
models. At joint 934 the fixed and hinged cases show the sensitivity to
the unresolved mat restraint. These scenarios also give Euler loads at
`Rm = 0` and both readings of Eq. (7.29) for the existing signed combinations.
See `EV-C29-TS500-EFFECTIVE-LENGTH-20261121` in the
[verification ledger](VERIFICATION_LEDGER.json).

For upper C29, the sway-permitted reference has `k = 1.827489–2.380599` and
`lk/i = 30.070384–39.171533`. The sway-prevented reference has `k = 1.00`
and `lk/i = 16.454483`. Both C29 segments require a magnification calculation
in every tested sway-permitted case. In 36 signed case comparisons, both
Eq. (7.29) length readings give the ordinary branch. The reference scenarios
leave the adopted sway, restraint and creep inputs open.

The physical story scope accounts for all six occupied story directions.
+14.5 is a verified empty story. The original archive verification is
indexed by `EV-C29-MAT-HORIZONTAL-SUPPORT-20261121`.

If sway is independently qualified as prevented, §7.6.2.2 permits
`k = 1.0`, giving 19.269065 and 16.454483 for C29's two slenderness
ratios. Eq. (7.13) has separate uncracked-section and load prerequisites
for a first-order stability analysis.

## Column support faces, local slenderness and shear

The existing Windows gateway captured the frame and area insertion points,
slab properties, floor object connectivity and analysis area connectivity on
the original locked model. The capture reproduced all 7,638 assigned force
rows. The normal R10 and R08 stages now use one model clear length whenever
the lower support top and upper soffit also match their own native force cuts.
The projection accounts for ordered floor polygons spanning multiple records.
For C29 the model text provides a separate geometry check. See
`EV-C29-PHYSICAL-CLEAR-LENGTH-20261120` in the [verification ledger](VERIFICATION_LEDGER.json).

| C29 segment | Lower support top (m) | Upper support soffit (m) | Clear length (m) |
| --- | ---: | ---: | ---: |
| 225 | −5.15 | −0.70 | 4.45 |
| 142 | 0.00 | +3.80 | 3.80 |

Four analysis shell elements of the 0.90 m mat share the bottom column
node. Each of the other two C29 nodes has four 0.70 m beams assigned
Top Center. The three slabs connected to the shared column node are
F13, F15 and F30 at +0.00. The audited F29 assignment belongs to +9.00.
All 32 C29 case/axis shear values agree with the previous calculation.
The reference slenderness scenarios use the same physical lengths.

This earlier R08 run resolved the model clear-length gate for 59 of 87
columns and identified the two wall contact groups subsequently
reconciled above. The engineering release is `NOT_READY`.

The offline suite passed 1,552 Python tests and 11 JavaScript test files
with one Windows skip. The clean installed wheel passed 401 tests.

GAP-006 records the later disposition of those wall-connected columns.

## Previous assigned seismic column shear calculation

The R10 selected-cage result now evaluates the eight assigned seismic combinations
for both local axes of all 87 columns. All 1,392 checks meet the resistance and
TBDY Eq. (7.7) brittle limits with unreduced column end moments. The offset-based
clear lengths and selected reinforcement define this result. Both ends have
continuous upper bounds on moment resistance over their own axial intervals.
The analysis shear floor includes both native extrema at every captured cut.
The eight model-defined capacity controls scale horizontal spectrum terms by 2.5.
All 12,864 control shear values reproduce the separate native ETABS read to within
1.8e-13 kN. The assigned check uses full capacity moments. The report also gives
the D-bounded value for each case and axis. See `EV-C29-SPECTRAL-SHEAR-20261120`
in [the verification ledger](VERIFICATION_LEDGER.json).

For C29 the largest unreduced shear bounds are 1,007.794567 kN on the lower
column and 1,053.485642 kN on the upper column. The maximum case-matched Ve/Vr
ratios are 0.520544 and 0.654872. The upper column's governing ratio occurs in
a different combination from its maximum shear. Its axial interval can cross
the low-compression threshold, so the conservative check uses the selected ties
alone. That checkpoint reduced the original building's shared R14 open gates
from 13 to 12. GAP-016 has 20 numerical matches, 20
insufficient-source comparisons and four interpretation differences.
The offline suite passed 1,545 Python tests with one Windows skip and
11 JavaScript test files. The isolated installed wheel passed 394 tests.

The reference provisions are in [TBDY 2018, pp. 118–120](https://fakulte.adu.edu.tr/muhendislik/personel/uploads/eakin/deprem-yonetmeligi-2018-1576678666.pdf#page=140).

## Previous story calculation and R14 projection

The existing Windows gateway read two supplementary linear static earthquake
cases on the locked original model. Each returned 402 signed frame-force rows
for 87 columns. All 7,638 native rows in the eleven assigned combinations
match the preceding capture. Output selection was restored. The exact input,
two CLI replays and independent arithmetic are indexed under
`EV-STORY-STATIC-APPLICABILITY-20261120` in [the ledger](VERIFICATION_LEDGER.json).

At story +4.50, the X-direction reference uses all 32 physical columns at
the common I-end cut. Global X is local V2 for 31 columns and negative V3 for
one column rotated 90 degrees. Each of the three assigned gravity combinations
is paired with both signs of the supplementary static earthquake case at a
unit coefficient. The maximum compression across the X reference is
2,164.366 kN against a 2,240 kN section limit. All 32 columns qualify for
optional low-axial numerator credit under §7.3.6.1. Vis and Vik are each
2,361.123671142073 kN, α is 1.000000 and the unit-factor check gives zero
shear change in one evaluation. The corresponding Y case gives 2,339.746698 kN.
Neither static case appears in the eight assigned response-spectrum families.

For those eight assigned families, all 348 directional column ends across
three stories are accounted for by connectivity, §7.3.5.3, or a sufficient
Eq. (7.3) moment bound. The selected-cage scenario requires zero design
amplification iterations. The R14 summary now carries the normalized moment
bound for the five non-exempt joints. The governing bound is **2.729886**.
All 87 columns still have 13 shared open gates, down from 17.
GAP-016 remains 20 numerical matches, 20 insufficient-source comparisons and
four engineering interpretation differences. Engineering release is `NOT_READY`.

The two copies of the 520-line November 20 audit have the same SHA-256.
Only one of its 160 printed Eq. (7.3) ratios reproduces to six decimal
places against the report's own reference run. All 160 checks in that run
are sufficient. Use the sealed case and sway rows for individual values.
A separate read of the locked model returned 6,432 native rows for eight
model-defined capacity combinations and reproduced all 7,638 assigned
control rows. Model-wide absolute V2/V3 maxima are 326.701488/327.047409 kN
for the ductile combinations and 483.638157/740.226757 kN for the capacity
combinations. The ledger indexes both sources and the full audit cross-check.
Two CLI runs match at all 16 stages. The offline suite passed 1,538 Python
tests with one skip and 11 JavaScript test files. The installed wheel passed
387 tests.

The column shear calculation above supersedes the outstanding seismic-shear
gate at this checkpoint. See the [worker handoff](context/WORKER_HANDOFF_20261119.md#local-auditor-brief).

## Previous original-model joint calculation

The normal R10 pipeline now accounts for all **52 physical joints with a beam
and a column above and below** in the assigned model. Of these, 47 qualify
for the low-axial exception under TBDY 7.3.5.3(a). Each of the other five
meets the conditional strong-column moment check over the recorded axial
intervals for the selected reinforcement. Five joints, two horizontal
directions, eight assigned seismic combinations and both sway signs give
**160 of 160 sufficient comparisons**. The smallest lower ratio is **2.729886**.
The two column resistances total at least 2,425.443 kN·m. The required
beam-side sum, including the 1.20 factor and numerical tolerance, is at most
888.478 kN·m for that comparison. See `EV-R10-LIVE-INTERVAL-20261120` in
[the ledger](VERIFICATION_LEDGER.json).

For each principal axis of a symmetric selected column, the existing section
solver evaluates five equilibria bracketing the entire compression interval.
Steel forces increase along that strain path and the compressed net concrete
area expands. Its force increments and those of the bars act within half the
section depth of the centroid, giving |ΔM| ≤ (h/2) ΔN. Deducting the numerical
tolerances and the maximum distance to the nearer equilibrium bounds every
intermediate resistance. R10 adds the two column lower bounds and compares
them with the signed selected beam-end resistances at N=0 for each sway.
An inconclusive bound carries an unresolved result. An independent strip
integration matched 800 anchor moments within 0.000091 kN·m and checked 640
interior points. The selected cages and the beam N=0 assumption define the scope.

The Windows gateway at `cc98df6` acquired the original locked model with the
same 87 columns, eight seismic and three gravity assignments, and two selection
policies. All 45,828 raw force components at 7,638 native rows exactly matched
the earlier archive. The updated shared pipeline used that fresh frozen input.
The printable report includes the recorded signed analysis shear and governing
cut. Terminal alpha feasibility retains a proven panel failure when another
member has exhausted its cage choices.

Both replays of the fresh input matched across all 16 stages. The final
Windows offline run passed 1,530 Python tests and 11 JavaScript test files.
Windows skipped one symbolic-link test. All 379 overlapping installed-wheel
tests passed. The ledger retains two earlier host-aborted loopback attempts.
GAP-016 currently has 20 numerical matches, 20 insufficient-source records
and four engineering interpretation differences across its 44 comparisons.

That checkpoint left the story alternative unresolved with 17 shared R14 gates.
The current story calculation above supersedes its applicability result.
See [TBDY 2018 §§7.3.5–7.3.7](https://www.afad.gov.tr/kurumlar/afad.gov.tr/2309/files/TBDY_2018.pdf).

## Historical remote correction before the live run

The previous milestone is described in [audit corrections and live handoff](engineering/AUDIT_FIXES_20261120.md).
It starts at `f57e6194155b2f9cfc30e3beecf75e0c83a39c16` on
`work/engine-audit-fixes-20261120`. The execution record is
`EV-AUDIT-FIXES-20261120`; commit ancestry and its tested-file hashes identify
the implementation. The unseen Windows working tree was not inspected.

Final verification passed **1,522 Python tests, 11 JavaScript test files and
370 overlapping isolated-wheel tests**, with the final tested-file manifest
unchanged. The [execution record](context/AUDIT_FIXES_VERIFICATION_20261120.json)
retains the initial incomplete-fixture failure and the final successful runs.

The existing owners now floor first-order moments for minimum eccentricity
before applying local/global factors; use the analysis shear lower bound on
both initial and revised capacity shear; and route embedded legacy selection
policies through the same source/dependency checks as explicit scenarios.
R10's declared method version is now present in the registry even without
declared input contracts. The standard report displays the recorded raw,
floored and final moments.

The supported signed alpha branch consumes qualified per-column low-N credit
under TBDY 7.3.6.1. Credit to Vis and eligibility for 1/alpha demand amplification
are separate recorded populations. The existing axial owner supplies the maximum
over all native cuts, so low end forces cannot hide a higher interior demand.
Terminal feasibility also requires the expected joint panels and physically
mapped ties. A proven joint failure stops with `JOINT_DESIGN_FAILURE`; an
exceeded unresolved bound requires refinement. Neither becomes a fixed point.

The new source-level examples and regressions do not complete the original
building story slice. The next original-model calculation remains
[one interior joint through a full story and direction](engineering/AUDIT_FIXES_20261119.md#next-bounded-delivery-in-order).
Live ETABS and the exact private 87-column replay were **NOT_RUN** for this
milestone. The user will run the existing gateway on Windows after integration.
Engineering release remains `NOT_READY`; no stable GAP or CHECK is closed.

## Previous original-model low-axial checkpoint

R10 now decides the TBDY 7.3.5.3(a) low-axial exception at two connected column
ends. It compares each end's largest compression under the assigned combined
gravity and earthquake cases with that column's 0.10 Ac fck. The normal report
shows the governing seismic combination and the maximum over all assignments.
[TBDY 2018, chapter 7 notation and §7.3.5](https://webdosya.csb.gov.tr/db/yapiisleri/icerikler/tbdy_2018-20210506174126.pdf)
The original C29 worked result is indexed by `EV-C29-INTERIOR-LOW-AXIAL-20261120`.

Of the original model's 52 two-column joints with framing beams, 47 qualify for
the exception and five exceed a column limit under combined seismic demand.
Seven of the 47 exceed a limit only under gravity combinations. The production
replay is indexed by `EV-R10-LOW-AXIAL-20261120`. For the five remaining joints,
evaluate the column moment capacities at direction-compatible axial demands
under 7.3.5.2 for both sway signs. Then bind the full story-direction shear
population and apply the existing alpha iteration.

## GAP-016 report comparisons

At this earlier checkpoint, the 44 GAP-016 records contained **20 production
numerical matches, 20 insufficient-source labels and four adopted-factor
interpretation differences**. Subsequent owner bindings raised the current
inventory to 36 numerical matches, four insufficient-source records and four
interpretation differences; see `EV-REPORT-SWAY-RECONSTRUCTION-20261121`.
The GOLDEN-01 ground and upper storey theta scalars on PDF page 28 call the
existing global P-delta owner. The reference values are 0.007516853605560383
and 0.005997760967498111; cumulative weight and the mm-to-m drift conversion
are each applied once. These two scalar matches do not approve the story
source, theta limit or global magnification policy. At that checkpoint, 16
of the 20 insufficient-source records already had independent/reference
values and needed adapter or method work. See the
[current comparison tasks](context/PROJECT_CHARTER.md#resume-the-44-report-comparisons-gap-016).
The 73 recipe labels, 44 production comparison records and historical 333
arithmetic assertions remain separate populations.

# Remote code audit corrections - 2026-11-19

The reviewed published baseline and work branch were both at
`1697a968dc30e342b83685bec898bda3109643ca`. The new corrections extend the existing
joint adapters, scenario preparation, R14 consumer and sealed report. See
[implementation and next slice](engineering/AUDIT_FIXES_20261119.md) and the
[historical pinned audit](engineering/AUDIT_PIPELINE_20261119.md).

Zero/small/missing seismic cases cannot yield a favorable incomplete joint
deduction. Physical coordinates and directions determine upper/lower columns
and lower confinement axes. Exceeded unresolved zero bounds require refinement
or redesign without being mislabeled as proven demand failures. Web/CLI use the
same verified parent/scenario contract. The normal report displays recorded
PMM cuts, forces, capacity/reserve and joint shear/tie calculations.

Fresh offline verification: **1464 Python tests, 11 JavaScript test files,
293 isolated-wheel tests passed**. The initial invalid-policy/incomplete
fixture failure is retained with its correction; no production guard was
weakened. Exact base, dirty-tree hashes, commands and limits are recorded in
`EV-AUDIT-ADAPTER-FIXES-20261119` and
[the execution record](context/AUDIT_ADAPTER_FIXES_VERIFICATION_20261119.json). No stable
GAP or engineering CHECK is newly closed. Engineering release remains `NOT_READY`.

The Windows working tree and private original 87-column source were not
available to this remote review. The local/private calculation checkpoint
below is retained as historical evidence, not a newly rerun result. Integrate
the published correction normally with any newer local work; do not replace
uncommitted work with this remote snapshot.

Next deliverable: one interior joint with its governing SCWB axial-demand
branch, followed by a complete story-direction denominator and the existing
alpha feedback loop. Preserve a valid passing conservative bound. The spectral
method and the original/private numerical transfer questions remain separate.

# Current local checkpoint — 2026-11-19

**87 column reinforcement candidates are selected and bound to the same pipeline run.**
Final candidate: **32Φ16 + Φ10/90 mm ties, three crossties per local direction**.
Selected As 6,433.98 mm² ≥ 6,400 mm² (1.0053%). The final reference checks pass,
but R14 remains **0 closed / 87 partial**, formal compliance `NOT_PROVEN`,
engineering release `NOT_READY`.

## Selected column and roof-joint calculation

The original selected ETABS scenario runs through the shared pipeline. R08
returns the governing signed static cut, resultant moment demand, radial capacity
at its axial force, and remaining moment for the same selected cage. R10 sizes
the maximum whole-mm tie pitch from the proposed legs, the lower-column required
Ash/s, enclosure class, diameter and code spacing cap. The three signed static
combinations reconstructed 1,206 station vectors (7,236 native scalars) on
87 columns. All 1,206 selected-cage moment reserves were nonnegative. The joint
owner sized 252 of 272 returned member-end/axis records. The worked roof-joint
calculation includes both sway directions, the axial and column shear checks,
and its selected reinforcement. Ledger `EV-COLUMN-JOINT-SLICE-20261119`
identifies the sealed result and verification at `79f534a`. The example also
calculates the lower interior joint with zero deduction. Connecting the actual
earthquake-compatible upper and lower column shears is the next calculation.

## GAP-018 manual ETABS comparison

ETABS finished Modal, RSX, RSY and both zero-eccentricity cases on the private
copy. The two readbacks reproduced the same native spectral forces and case
definitions. The original model's 3,175 input lines match in order after
excluding the file header, six new case-definition lines and three Save As records.

At 402 element-side cuts on 87 columns, the signed half-difference between
the positive and negative eccentric static cases gives 804 direction-specific
static vectors. Its component magnitude matches the increase in the ETABS
spectrum maximum from zero to 5% eccentricity for 4,824/4,824 scalars.
Eight of ten selected internal cases returned rows. The two dedicated torsion
cases returned zero frame rows. Independent CQC on the private model's own
100 modes, using 5% damping and the unadjusted native spectrum, reproduced
4,824/4,824 zero-eccentricity maxima within the recorded tolerance.

Across the original and private analyses, all 100 modal controls matched the
existing tolerance and 4,686/4,824 original force controls passed.
The 138 exceptions affect 103 of 804 case-cuts on 34 columns. The largest
exception is 1.19003e-6 kN m in RSX M2. The original-model transfer gate
remains open. The signed result applies to the static eccentricity component.
Dynamic simultaneity, story allocation and the original scenario's R14/alpha
gates remain open. Ledger `EV-GAP018-MANUAL-PAIR-20261119` links the native
readbacks, independent audit and per-component exceptions.

## Earlier original controls and R14 closure inventory

A fresh read of the original model reproduced all 4,824 native scalar controls at
402 element-side cuts for two spectrum cases, with zero numerical difference.
The selected scenario `RUN-17fbcff4be754227acb61dd1151b94cf` reproduced
16/16 stage payloads on replay. All 87 members have the same 17 open gates.
Fourteen block numerical closure. The other three still require source evidence
for engineering acceptance. The approved project profile, actual faces and
anchorage, axis-specific restraints, creep and spectral story feedback remain open.

The private Save As export reproduced 3,175 original lines byte-for-byte after
excluding the file header and the additional save-history line. The prepared
input added six definition lines for two zero-eccentricity controls. The
original model's solver log identifies eight internal static cases, including
two torsion solves. The first private API analysis invocation returned 1.
The later manual run and its original-control comparison are recorded above.

Ledger `EV-GAP018-PAIR-CONTROL-20261119` links the frozen roster, selected replay and private proof.
R14 is 0 closed / 87 partial. Engineering release is `NOT_READY`.

## Earlier GAP-018 live ETABS checkpoint on the original model

The user-session gateway on port 8876 captured the locked model twice on
2026-11-19. The v8 source is `RUN-9ad3c981cd9a4875bf383530429a1173`,
SHA-256 `61c5417b8f5f11b7352c9c02f2d518b67666fac09f1c7f6f53546fac207d7db9`.
Both reads observed the same model and units (kN/m/°C). The display, output
and mode selections were restored. The EDB digest matched before and after.
Implementation `9e01f92617a3a37a6e6a79ea913dafe5feb2b8da` is on
`work/gap-018-spectrum-evidence`. Baseline at that checkpoint was `24ddc371`.

The native function getter reported 26 points and returned 27 slots per array.
The first live v7 run retained the raw return and blocked the curve. The v8
stage resolved the leading zero pair against all 26 points of the same named
ETABS function table. Its signed, unadjusted curve references agree at printed
resolution for all 200 RSX/RSY case-modes. An exact-fraction calculation checked
1,000 numeric values. XML and array exports contain the same 2,200 text values.

Both cases specify 5% constant damping with zero overrides. All eight material
getters returned zero modal ratios. The one named linear-link property returned
six zero uncoupled damping coefficients. All 5,579 generated link elements map
to two area-spring assignments with user-defined stiffness. The effective modal
ratio is available at display precision. [CSI damping documentation](https://docs.csiamerica.com/help-files/etabs/Menus/Define/Load_Cases/Damping.htm)

An independent CQC calculation compared six force components at 402 configured
element-side cuts in each of two cases (4,824 comparisons). It used a uniform
5% effective ratio and the native curve without damping adjustment. All 4,824
ETABS total maxima exceeded that conditional dynamic reference. The model's
15-case catalog contains two spectrum cases, both with 5% eccentricity and
zero eccentricity overrides. Isolated accidental torsion remains **0/804**.
At that checkpoint the next required evidence was a source
for the applied unrounded amplitudes and effective ratios, and a separately
identifiable torsional response at the same cuts. Story allocation and spectral
alpha remain open. [CSI accidental eccentricity guidance](https://web.wiki.csiamerica.com/wiki/spaces/kb/pages/2001549)

Ledger `EV-GAP018-LIVE-SPECTRUM-20261119` records the run identities, frozen
scope, numerical references, replay and test evidence. The selected scenario
`RUN-20e3c9ea485448aeb4c71461e3237f9f` retains the original live input
bytes. All 87 candidate IDs and candidate digests match the earlier selection.
Independent repeats reproduced 16/16 stage payloads for each of the two runs.
The existing gateway served both reports with the same JSON and HTML as the
local projections, where 39 calculation or live entry points were guarded
and received zero calls. The full local suite
ran 1,428 Python tests with one Windows symlink skip and passed 11 JavaScript
test files. The installed wheel passed 252 tests. Engineering release remains
`NOT_READY`. The later paired comparison and calculation are recorded above.

## Earlier GAP-018 archive checkpoint

The local and published `baseline/local_import` were verified at
`24ddc371c66ebcba24bf8672fe3038564e26d48c`. The working branch
`work/gap-018-spectrum-evidence` starts there. The existing mixed-demand stage
used `same-source-spectral-components.v7`. At this checkpoint the
user-session gateway at port 8876 was unavailable.

The selected, sealed scenario supplied 100 native modes and 200 signed
amplitudes from the RSX and RSY display table. The amplitude comparison uses
the native signed participation factor and eigenvalue for the same mode. It
propagates the last printed digit of both acceleration and displacement.
All 200 intervals overlap. A separate exact-rational oracle checked the
predicted center, residual and interval allowance for each row. The largest
displayed-center residual was 0.00000641024 m. Trailing zeros can be suppressed
in the table, so this agreement establishes compatibility at printed resolution.
[CSI response-spectrum analysis FAQ](https://wikicsiamerica.atlassian.net/wiki/spaces/kb/pages/2006323)

On a fresh PMM capture, the gateway records the native modal case, load axis,
function, acceleration scale, curve knots, damping type, constant and mode
overrides through the same model connection. A selected-case XML response and
the in-plane diaphragm force table are retained for inspection. A native-curve
amplitude is an unadjusted reference. Effective damping also depends on material
and link/support contributions. The selected archive predates these new reads.
[CSI Analysis Reference Manual, chapter on response-spectrum analysis](https://docs.csiamerica.com/manuals/etabs/Analysis%20Reference.pdf)

The configured inventory covers 87 members and 402 element-side cuts across
two spectrum cases. Isolated accidental-torsion contributions are **0/804**.
The case eccentricity and in-plane loads cannot isolate the internally applied
torsional response. The next live read must establish effective per-mode
damping, amplitude precision and the applied response before modal/directional
aggregation, story allocation or SCWB/alpha can consume it.
[CSI accidental eccentricity guidance](https://web.wiki.csiamerica.com/wiki/spaces/kb/pages/2001549)

The implementation commit is `f5dc030beb7475c975b0d68a2e8ccc664cc1af7e`.
Both v7 CLI runs produced identical payloads for all 16 receipts. The JSON
and HTML report matched the sealed result with 34 entry points disabled and
zero calculation or live calls. The full local suite ran 1,426 Python tests
with one Windows symlink skip and passed 11 JavaScript test files. The
installed wheel passed 251 tests. An earlier full run exposed a stale report
heading assertion on the published baseline. The corrected assertion retains
the ETABS reinforcement gate heading and all three check identities.

The ledger record `EV-GAP018-SPECTRUM-ARCHIVE-20261119` identifies the 319-file
manifest, independent audit, replay and repeat runs, commands, and private log
hashes. The v7 result digest is
`a44cf26136085d5f73b1d8aa7cd1e04467be070b4a1d074a209ad821977dd105`.
All 16 original candidate receipts also passed integrity verification.
At the archive checkpoint the gateway probe returned socket error 10061.
The live checkpoint above supersedes that connection status.

## Integrated candidate checkpoint and source identity

- Logical integration base: `baseline/local_import`.
- Both verified milestones are integrated locally: native modal identity
  `5e1e10c1b9ffd0be777202873f4b428ded19b152`, then candidate reporting
  `46dcb3ccc5c6dfe052a88c81e1d7758838a0f1b5`. The retained work branches are
  historical milestones integrated into `baseline/local_import`.
- The documentation handoff at `24ddc371` followed `46dcb3c...`. Its published
  ref was rechecked directly with `git ls-remote` before the GAP-018 work.
  Original publication evidence remains in `.receipts/handoff/publication.json`.
- Keep baseline current at every completed, verified milestone. Start scoped work
  from that baseline, synchronize it using a normal push and verify the remote SHA.
  Preserve pending work separately; never reset local changes to an older remote.
- Original live source: `RUN-77039b97519e45029e209f0031d72d36`, SHA
  `9e5535ad2fe5749aa897a16023a3f7288062388df65f23013d243bbdb77bf640`.
- Final selection run: `RUN-4c6e8d795ca94411a1cd6d7f7f54c9de`, derived-source SHA
  `3de017a56036769e7436bac7f16363b552224740d75014678c73119fd1cd2171`.
- Final result SHA: `84740c17a28a7b9542ae21e0eee9dabeb51a7e6f8d2b2d7ced20b285f1365b83`.
- Runtime package SHA: `6cf4e08485fdb7b021a91988faca578c6b5cf9045231fa0f7740969cae731e52`.
- [449-file tested manifest](context/TESTED_FILES_COLUMN_CANDIDATES_20261119.json),
  SHA `731de054fa8350f60aa9b15ee2b49034f2a734fe61e8ce7281b1ce2022544bd7`.
  Final documentation and metadata edits are outside its executable test scope.
  Executable files were rechecked unchanged. Raw Windows hashes differ from Git
  text normalization; preserve the exact LF manifest.

Preserve unrelated `.idea/`, `build.zip` and the root handoff-recipe copy.
Keep `.receipts`, model captures, SQLite/PDFs, credentials and environments private.
`YENI_P0` stays read-only. No reset/clean, old-main merge or force-push.

## Completed selection and product work

[Detailed acceptance and commands](engineering/COLUMN_CAGE_SELECTION_ACCEPTANCE_20261119.md).
The plain live-source run had no selection policy. The requested scenario uses
existing `EnginePipelineRunner`, scenario/dependency owners, R10 selection and
same-cage local R08/PMM, then sealed R14/report outputs. No second solver or
attachment route was added. Calculation algorithms are unchanged.

The initial Φ8/90 trial `RUN-0505da6ae4394ceabd4c5a22f8e8ff4c` is retained. Forty
columns per direction exceeded the zero-concrete Ve reference (maximum 1.2388).
It was not adopted as the final transverse choice. The final explicit policy
allows ties 10/12 mm, keeps 90 mm confinement/midspan pitches and 1%–4%
longitudinal bounds, and preserves the exact original bytes in `parent.source`.
No ETABS analysis, model edit or save occurred.

| Final reference evidence | Result |
| --- | --- |
| Expected / selected / same-run bound columns | 87 / 87 / 87 |
| Transverse, both confinement and both shear references | All recorded criteria satisfied |
| Magnified selected PMM | 1,206/1,206 rows; max utilization 0.422829 |
| Spectral bounding corners | 25,728; max bound utilization 0.646794 |
| Ve TS 500 / zero-concrete reference maxima | 0.578317 / 0.793070 |
| Independent Decimal(80) area comparisons | 435; zero outside 1e-8; max difference 5.524e-13 |
| Source/receipt integrity | 16 receipts; original bytes preserved |
| Spectral alpha iteration | 0; BLOCKED_INPUTS |

`reporting.py` adds a projection of the saved candidate schedule, preserving
blocked members and unique-ID binding. `workspace-source.js` shows selected bars,
As, percentage, minimum As, ties and crossties across all IDs in tabs 4.2, 4.4,
4.5 and 4.6. Original ETABS template gates are explicitly labelled separately.
The data remains full precision; only display precision is reduced.

At the candidate-report checkpoint, the user restarted server 8876. Its JSON,
HTML and workspace script matched the final projection. All four tables contained
the same 87 unique IDs. During local
report verification 27 calculation entry points were disabled; zero were called.
No mouse/browser takeover or visual inspection was performed. The existing
server's session probe observed PID 11788, locked model, units 6; rediscover the
session before future reads rather than making that PID permanent.

Tests at the candidate-report milestone: **30 focused Python tests / 11 JavaScript files passed**. Initial
Node Python-path and view-harness failures are retained with successful retries.
Full Python suite, installed wheel and CI are **NOT_RUN for this presentation
increment**. Do not relabel the prior modal milestone's 1,407 Python / 241 wheel
results as newly run. Environment: Windows 11 build 26200, Python 3.12.10,
Node 24.22.1.

Private proof: `.receipts/verification/column-cage-selection-20261118T193312Z/`.
Ledger IDs: `EV-COLUMN-CAGE-TIE10`, `EV-COLUMN-CAGE-REPORT-TESTS`.

## Engineering boundary at the candidate-selection checkpoint

The candidates are not engineer-approved or as-built. Hooks, splices, anchorage,
physical confinement lengths and complete physical-cut scope remain open.
Magnified PMM uses recorded reference clear/effective-length, sway and creep
assumptions; low utilization does not approve those inputs. Spectral corners
are independent bounds, not simultaneous force vectors. Both Ve/confinement
reference branches passing does not approve their normative applicability.

The final R14 retains 17 gate codes: R03 approved model/load roles and analysis
generation; physical joint faces/cuts/anchorage; local R08 effective-length,
sway, creep and analysis-order approval; spectral SCWB/story-alpha policy and
alpha feedback. No engineering CHECK or stable GAP is newly CLOSED.

The next task at that checkpoint was `SPECTRAL-MODAL-PRECISION-AND-TORSION-QUALIFICATION`,
GAP-018, then GAP-013 / GAP-016. Qualify the remaining applied amplitude,
effective damping and isolated torsional response on the frozen case/mode/cut
scope. Independent modal and directional acceptance and story allocation are
required before qualifying spectral alpha. General scheduler and
complete CheckInstance accounting remain GAP-005 / GAP-017.

## Earlier verified work and recipe

[Native modal acceptance](engineering/LIVE_MODAL_IDENTITY_ACCEPTANCE_20261118.md):
100/100 native numeric modes, 2/2 eccentricity definitions, 500 independent
numeric relationships, 16/16 identical repeat receipts, 1,407 Python / 10 JS /
241 wheel tests. This earlier scope is preserved. Eccentricity definitions do not
prove applied torsion or active damping. The registered method at that checkpoint was
`same-source-spectral-components.v6`.

Historical PMM v6 configured-cut proof remains 2,409 cuts for 73 single-element
columns plus 2,013 for 14 meshed columns, including both sides at 72 internal
joints. Do not convert a configured subset into a complete physical census.

[English recipe entry point](engineering/reference/recipe_20261118/README.md).
Published recipe/v5 source assets remain at a9d053f…; their evidence and the
73-control map are reference coverage, not 73 accepted production checks.
The old exported context ZIP describes b255c303… and is superseded by current
Git documents and ledger. No background GitHub sync is configured.

## Earlier handoff and publication checkpoint

[Worker and new-chat handoff](context/WORKER_HANDOFF_20261119.md) defines the
baseline workflow, reference boundaries and the next bounded acceptance task.
The private local resource index is `.receipts/handoff/LOCAL_RESOURCES_20261119.md`;
it identifies the working directory, Drive connection, reference locations, run
files, SQLite banks and launch command. It is intentionally absent from GitHub.
The baseline handoff at `24ddc371` updated guidance and evidence indexes.
Engineering tests and live ETABS operations were **NOT_RUN for that handoff**.
See `EV-HANDOFF-20261119`; earlier test records retain their original scopes.
