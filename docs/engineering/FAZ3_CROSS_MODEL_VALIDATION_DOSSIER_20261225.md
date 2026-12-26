# Faz 3 Cross-Model Validation Dossier & Open-GAP Closure Matrix (2026-12-25)

> **Release status:** `formal_release = NOT_READY` · `formal_compliance = NOT_PROVEN`  
> **Single active-task authority:** [`docs/supervisor/WORKER_PLAN.json`](../supervisor/WORKER_PLAN.json)  
> **G2 Replay Integrity:** `FRAME_REPLAY_SHA256 = 92c1f7023b85b35d64934c72e8e3d26c5354ea7cb7e24827d1b532056bd11988` (`EV-FAZ3-3-CONTROLLED-G2-REPLAY-PMM-SPEEDUP-20261225`, `45.03 s`, zero numerical diffs).

## 1. Executive Summary

`feridunfc/YENI` (`src/tbdy_next`) has progressed from a single-project reference pipeline to a **model-independent TBDY-2018 structural calculation engine** verified across **5 real ETABS models / 4 distinct buildings / 3 unrelated project families** (including single-stage, two-stage basement-tower, and underground parking topologies, both `kN-m-C` and `N-mm-C` database units, and UTF-8/`cp1254` Turkish case names), with **zero project-specific literals** in `src/`.

Formal engineering release remains intentionally **fail-closed (`NOT_READY`)** until responsible-engineer sign-off (`tbdy.next.engineer-signoff.v1`) and the remaining physical/normative evidence on the 6 `PARTIAL` GAPs are closed.

---

## 2. Five-Model Cross-Validation Matrix

| Model (Family / Mode) | Profile | Preflight (`audit-model`) | Axial Oracle (vs ETEX) | Columns PMM / R14 | Beams ULS | Walls / Piers | Slabs (`slab_thickness`) | Physical Scope & B2 | Word S8 `.docx` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **`B-BLOK_Revised_Rev1`** (Mode A · 4-story) | `YENI_TEMPLATE_V1` | Mode A reference | `260/260` OK · SCWB `484/484` `0` fail (`RUN-8a7cb91b`) | `43` Cond / `212` Hold / `5` Fail (`+0.00` `k=4.05`) | `655/666` qual · SLS `297→59` | Comp `320/320` OK · Full `0/320` | `353/353` strip · `21` defl / `4` crack | Reference | `33/33` tokens |
| **`B-BLOK_E226_R1`** (Mode B · single-stage v1) | `ETEX_TBDY2018_SINGLE_STAGE_V1` | **`7/7` PASS** (`QUALIFIED`) | `Vx/Vy` & `G+0.3Q` exact match | `260` cols complete | `654/664` calc | `1,508` pier rows · `168` cond. | `152/368` calc | R08 & A1 aligned | `30/33` tokens |
| **`A-BLOK_E226_R1`** (Mode B · single-stage v1) | `ETEX_TBDY2018_SINGLE_STAGE_V1` | **`7/7` PASS** (`QUALIFIED`) | **`0.00 kN` exact** (`5,933.41 kN`) | `297` cols · `240/288` joints | `784/795` calc | `480/576` shear (`0` exc, `max 0.4915`) | `93/467` calc | R08 & A1 aligned | `29/33` tokens |
| **`MESA OTOPARK DL1 R12`** (Mode B · single-stage v2 · `N-MM-C`) | `ETEX_TBDY2018_SINGLE_STAGE_V2` | `6/7` (`Slab1` + `EccenRatio=0` caught) | `47/47`: `DSG2` **`0.068%`**, `EU` **`0.13%`**, `DSG3` `0.60%` | `47/47` (`18` comp, `1` exc) · R14 `39` hold / `8` fail | `39/39` (`2` calc, `32` no ETABS design, `5` ramp) | `66/66` (`1,300/1,320` faces, `147/152` pier) | `missing_input=None` (per-panel physical reasons) | **`PHYSICAL_SOURCE_CENSUS_COMPLETE` (`3` stories, `Wall=152+1`)** · B2 `B2_AVERAGE_OR_CROSSCHECK_ROW_MISSING` | `8` tables (`RUN-4d2e8610`) |
| **`TDV_RV17`** (Mode B · two-stage v2 · `--scope all` · `N-MM-C`) | `ETEX_TBDY2018_TWO_STAGE_V2` | `6/7` (`P40` + `EccenRatio=0` caught) | `129/129` (`2,322/2,322`): `DSG2` **`0.39%`**, `EU` **`0.34%`**, `EA` **`1.03%`** | `129/129` (`115` comp, `1` exc) · R14 `90` hold / `39` fail | `271/307` (`88.3%`) calc (`26` design msg, `9` sloped) | `83/83` (`2,158/2,158` faces, `KP06` `BOUNDARY_MINIMA_CALCULATED`) | `848` `Opening A200` aborts cleared; `54` shifted `KMB_D20` isolated | **`PHYSICAL_SOURCE_CENSUS_COMPLETE` (`10` stories, `Wall=473+45`)** · **B2 `36/36` (`0` unresolved)** | `8` tables (tpl SHA unchanged) |

---

## 3. Faz 3 Delivered Capabilities & Performance Gains

| Phase | Key Delivery | Evidence ID | Verification Highlight |
| --- | --- | --- | --- |
| **Faz 3.1** | Wheel-safe `phase2_capture.py` (`--include-soil-gravity` `DSG3/DSG4`), unified `run-project` CLI (`project_runner.py`), top-story above-roof point unlock (`story_geometry.py`), S8 DOCX metadata tokens & 3 element summary tables | `EV-FAZ3-1-PRODUCTIZATION-CLI-DOCX-SCOPE-20261225` | `2,321/2,321` offline + `634/634` wheel; `TDV` B2 `36/36` |
| **Faz 3.2** | `Slab`-section vertical wall census (`WallWithSlabSection`), Mode B `beam_independent_design` fallback (`10`/`18` combos), `Membrane` slab thickness support, opt-in `include_wall_materials`, contiguous collinear pier merging, `allow_nonvertical_exclusions` | `EV-FAZ3-2-REAL-WORLD-WALL-SLAB-BEAM-COVERAGE-20261225` | `2,330/2,330` offline; `MESA` & `TDV` `PHYSICAL_SOURCE_CENSUS_COMPLETE` |
| **Faz 3.3** | Controlled single-file G2 optimization (`section_capacity.py`: cached `Material._k1`, pre-unpacked `_Curve` bar tuples, `solver` LRU `12→256`, bounded `128`-slice exact-`N` cache) + AUD-02 single `FRAME_REPLAY_SHA256` replacement | `EV-FAZ3-3-CONTROLLED-G2-REPLAY-PMM-SPEEDUP-20261225` | `verify_g2_frame.py` **`321 s → 45.03 s` (`7.1×`, zero num. diffs)**; `MESA` **`79.5 → 34.27 s` (`2.3×`)**; `TDV` **`759.8 → 251.57 s` (`3.02×`)**; offline **`-39%`** (`364.8 s`); wheel **`634/634` (`129.4 s`)** |
| **Faz 3.4** | Fail-closed `release_gate.py` (`G1`–`G7`), hash-bound `tbdy.next.engineer-signoff.v1`, `evaluate-release-gate` CLI, `run-project` manifest integration, and this 5-model dossier | `EV-FAZ3-4-RELEASE-GATE-SIGNOFF-AND-DOSSIER-20261225` | Sealed `MESA`/`TDV` gates honestly evaluated as `NOT_READY` |

---

## 4. Stage 1–4 Product Acceptance Status

| Stage | Target | Status | Summary |
| --- | --- | --- | --- |
| **Stage 1** | Source & Report Integrity | **PASS (Software)** | Single-authority HTML/JSON/DOCX projections, fail-closed preflight gate, atomic receipts, `2,333+` offline + `634` wheel tests |
| **Stage 2** | `B-BLOK` Engineering Closure | **PARTIAL (`NOT_READY`)** | Open P1/P2 physical items listed in Section 5 (`+0.00` sway `k=4.05`, `59` beam SLS / `21` slab defl / `4` crack, wall full qualification `0/320`, foundation `V33–V36`) |
| **Stage 3** | Model Independence | **PASS (Technical)** | Proven live across 3 unrelated project families (`B/A-BLOK`, `MESA`, `TDV`), single- & two-stage, `kN-m-C` & `N-mm-C`, Turkish names |
| **Stage 4** | Independent Verification | **PARTIAL (`NOT_PROVEN`)** | Bit-exact G2 replay + Golden (`44`: `36` match / `4` interp / `4` insuff.) + ETEX axial oracles (`0.00%–1.03%`); formal human engineer sign-off pending |

---

## 5. Open Engineering GAP Disposition Matrix (`12 CLOSED`, `6 PARTIAL`, `0 OPEN`)

| GAP | Priority | Status | Remaining Evidence Required for Closure |
| --- | --- | --- | --- |
| **`GAP-006`** | P0 | `PARTIAL` | `C104/W22` horizontal mesh face-step convergence, wall-coupled column interfaces, and physical continuity evidence |
| **`GAP-009`** | P0 | `PARTIAL` | Coupled wall-frame critical-load method (14 wall-coupled columns) and direct uncracked-model audit for `B-BLOK +0.00` 5 columns (`k=4.05`) |
| **`GAP-011`** | P0 | `PARTIAL` | `C21–C24/F186` and `39` `+0.00 Foundation_60cm` TBDY §7.3.4.1 continuation failures, special anchorages, and engineer sign-off |
| **`GAP-012`** | P0 | `PARTIAL` | `9` held `B-BLOK_Revised` beams, residual `59` beam SLS deflection exceedances, beam `354` spectral-bound review, and Phase 2 re-acceptance |
| **`GAP-015`** | P1 | `PARTIAL` | `§3.3.1.1(a)` lower `W22` enclosure decision, `xP2` opening-adjacent panel detailing (`W21–W23`), non-collinear multi-leg core stacks, as-built verification |
| **`GAP-018`** | P0 | `PARTIAL` | Responsible-engineer policy acceptance for RSA Max/Min directional envelope/bound simultaneity (`138/4,824` residual scalar controls) |

---

## 6. Live `evaluate-release-gate` Results on Sealed Mode B Summaries

Executed via `src/tbdy_next/engineering/release_gate.py` against pre-Faz-3.2 sealed `engineer_summary.json` artifacts (zero overrides, no signoff supplied):

| Sealed Run | Decision | Passed | Held | Failed | `result_sha256` |
| --- | --- | --- | --- | --- | --- |
| **`MESA` (`RUN-b1c07341`)** | **`NOT_READY`** | `G2`, `G4` | `G3*`, `G6` (`0/39`), `G7` (`71` wall holds) | `G1` (`Slab1`), `G5` (`8` col fail, `39` hold) | `8a70ab6c549f39bfba6ed087c5e84563a0cfc6b8c24a0d2827ddfa6039059f1b` |
| **`TDV` (`RUN-63d0e6e7`)** | **`NOT_READY`** | `G2`, `G4` | `G3*`, `G6` (`0/307`), `G7` (`181` wall holds) | `G1` (`P40`), `G5` (`39` col fail, `14` SCWB `<1.0`, `90` hold) | `6be0f1032a5b49050f51d5b537f9e30077affe510e9e0f6d2ca146731043d0d2` |
| **`TDV_G1FIX` (`RUN-9c76089c`)** | **`NOT_READY`** | **`G1` (`7/7`), `G2`, `G3` (`10`), `G4`** | `G7` (`64/64` pier shear OK, `177` wall holds, `0/1071` slab) | `G5` (`47` col fail, `0` axial, `0` SCWB `<1.0`, `0` unbound), `G6` (`120/307` qual, `157` ULS exc) | `a22de1fd9c8fbacda6ec2139a70a71f2b3151d25331e3bf657fa01d5919014e8` |
| **`TDV_G1FIX-Rebar` (`RUN-b7557971`)** | **`NOT_READY`** | **`G1` (`7/7`), `G2`, `G3` (`10`), `G4`** | `G7` (`64/64` pier shear OK, `177` wall holds, `0/56` unit blocks) | `G5` (`39` col fail, `14` SCWB `<1.0`), `G6` (`237/307` qual, `11` ULS exc, `0` stirrup exc) | `1ab0dd4d80390f78ae8e621d8a7808b4fdeeccb1e09b897bfa65f90a0a9a3059` |
| **`MESA_G1FIX` (`RUN-c5ed87b2`)** | **`NOT_READY`** | **`G1` (`7/7`), `G2`, `G3` (`3`), `G4`** | `G7` (`0/0` pier, `71` holds, `0/35` unit blocks) | `G5` (`16` col fail, `0` SCWB `<1.0`), `G6` (`1/39` qual, `1` ULS exc) | `d7e757a1a7db685fc8138f1f8b5cc99d6ff8525c32d6cfe2f1ca4a32d148f1b8` |
| **`MESA_G1FIX-Rebar` (`RUN-0e4b3e8b`)** | **`NOT_READY`** | **`G1` (`7/7`), `G2`, `G3` (`3`), `G4`** | `G6` (`2/39` qual, **`0` ULS exc**), `G7` (`71` holds, `0/35` unit blocks) | `G5` (`8` col fail, **`0` connected-beam**, `0` SCWB `<1.0`) | `2eb922b6297c43002d5e6ceb4c8a547facd078c9c192a3be916acb4d5d98038f` |
| **`MESA_G1FIX-SLS` (`RUN-dc19ba18`)** | **`NOT_READY`** | **`G1` (`7/7`), `G2`, `G3` (`3`), `G4`** | — (`held_gates=[]`) | `G5` (`8` col fail), `G6` (`2/39` qual, **`1` beam SLS exc**), `G7` (`V27` `131/131`, `V28` `21` defl / `V31` `69` crack exc) | `6ccdd499f22b09d78909fa2d35301650c564545966b36f3b3252b7fa28ef30d3` |
| **`TDV_G1FIX-SLS` (`RUN-bb6f4ff1`)** | **`NOT_READY`** | **`G1` (`7/7`), `G2`, `G3` (`10`), `G4`** | — (`held_gates=[]`) | `G5` (`39` col fail, `14` SCWB `<1.0`, `90` hold), `G6` (`237/307` qual, `11` ULS + **`5` SLS exc**), `G7` (`V27` `1,071/1,071` `36` exc, `V28` `42` defl / `V31` `137` crack exc, `177` wall holds) | `f900d68dbd49d5dd9b140011a0e1e0a052bbea4a251865512daf080fdf6d0e33` |

### Faz 4.4–4.5 Supplemental SLS/Shell (`V27–V31`) Side-by-Side Comparison (`held_gates=[]` on both)

| Model | Shell Force Rows | `V27` Slab Flexure | `V28` Slab Deflection | `V31` Slab Crack | `V29` Beam Deflection | `V30` Beam Crack |
| --- | --- | --- | --- | --- | --- | --- |
| **`MESA_G1FIX-SLS`** (`RUN-dc19ba18`, 3 stories) | `175,938` | `131/131` (`126` OK / `5` exc) | `110/131` (`89` OK / `21` exc) | `110/131` (`41` OK / `69` exc) | `39/39` (`38` OK / `1` exc: `61/B12` `1.227`) | `39/39` (`0` exc) |
| **`TDV_G1FIX-SLS`** (`RUN-bb6f4ff1`, 10 stories, 2-stage) | `558,144` | `1,071/1,071` (`1,035` OK / `36` exc) | `1,011/1,071` (`969` OK / `42` exc) | `1,011/1,071` (`874` OK / `137` exc) | `307/307` (`302` OK / `5` exc: max `58/B32` `1.153`) | `307/307` (`0` exc) |
| **`MESA_G1FIX-SLS` (Faz 4.6)** (`RUN-d6241958`, `1` wall excl.) | `175,938` | **`130/130`** (`126` OK / `4` exc) | **`130/130`** (`102` OK / `28` exc) | **`130/130`** (`47` OK / `83` exc) | `39/39` (`1` exc) | `39/39` (`0` exc) |
| **`MESA_G1FIX-SlabRebar` (Faz 4.7)** (`RUN-943c66cc`, `S30:Φ12`, `S60:Φ16`, `ρ'=0.002`) | `175,938` | **`130/130`** (`126` OK / `4` exc) | **`130/130`** (`104` OK / `26` exc) | **`130/130`** (`80` OK / `50` exc, **`ρ_min 82→0`**) | `39/39` (`1` exc) | `39/39` (`0` exc) |
| **`TDV_G1FIX-SLS` (Faz 4.6)** (`RUN-c0675a11`, `45` walls excl.) | `558,144` | **`1,026/1,026`** (`990` OK / `36` exc) | **`1,026/1,026`** (`963` OK / `63` exc) | **`1,026/1,026`** (`882` OK / `144` exc) | `307/307` (`5` exc) | `307/307` (`0` exc) |

*Faz 4.6–5.1 fail-closed SLS triage, release-gate hardening & clean wheel gate (`tbdy_next_engine-0.1.0-py3-none-any.whl`, `sha256=c4282d94…712`, `634/634 PASS`): `MESA_G1FIX` default flags `35` `fe_singularity_suspected` & `82` `ts500_min_rho_violated`; applying `--slab-selection` clears `ρ_min` **`82 → 0`**, cuts crack exc **`83 → 50`**, defl exc **`28 → 26`**, and `FE-spike` **`35 → 25`** (zero clipping). `TDV_G1FIX` flags `52` `fe_singularity_suspected` (top 5: `peak/p95 = 3.57–8.50×`) & `2` `ts500_min_rho_violated`. Faz 5.1 hardens `G6`/`G7` (`SLAB_FLEXURE_EXCEEDANCES:4` on `MESA`, `36` on `TDV`; `UNRESOLVED` hold token; `*_SLS_NOT_EVALUATED`) and appends `slabs_and_sls_summary` + `release_gate_summary` (`10/10` S8 `.docx` tables, tpl SHA unchanged `18889fbb…6b0e`).*

*VS1 (`GAP-012`, `a90a6ae`, `EV-VS1-GAP012-BEAM-FCK-NATIVE-END-FALLBACK-SLS-20261226`, `0/17` G2 files touched): `beam_independent_design.py` now resolves per-beam `fck` & TS 500 Table 7.1 `k1(fck)`, applies a fail-closed non-mutating native-force end-selection fallback gated on `coverage["complete"]`, and reflects evaluated `beam_serviceability` status from `building_design.py`. Replays (`EXIT=0`, `G1–G4 PASS`, `held_gates=[]`, `10/10` S8 `.docx`, tpl SHA unchanged): **`MESA_G1FIX` (`RUN-28ae5702`)** `2/39 → 34/39` (`32` fallback, **`C30` `fck=30.0/k1=0.82`**, `18` qual / `2` spectral / `14` exc / `5` sloped ramps incl. beam `60`, `SLS_EXCEEDANCE_DETECTED`, `stir=15/box=5/web=4/long=4`); **`TDV_RV17_G1FIX` (`RUN-19dbb349`)** `272/307 → 298/307` (`26` fallback, **`C35` `fck=35.0/k1=0.79`**, `237` qual / `29` spectral / `32` exc / `9` sloped, `SLS_EXCEEDANCE_DETECTED`, `long=36/box=28/web=14/stir=0`). Offline: `2,380/2,380` Python (`321.2 s`, `skipped=2`) + `12/12` CJS + Golden (`44`) PASS.*

*VS2 (`GAP-015`, `ac616a9`, `EV-VS2-GAP015-OBLIQUE-PIER-WEB-MULTIGRADE-20261226`, `0/17` G2 files touched): `basement_pier_geometry.py` & `wall_batch.py` add exact pure-Python 2D convex-polygon union/overlap helpers, opt-in `allow_oblique=True` `LOCAL_2` pier-aligned web shear, and conservative multi-grade concrete core pier support (`fck >= governing`). Replays (`EXIT=0`, `G1–G4 PASS`, `held_gates=[]`, `10/10` S8 `.docx`, tpl SHA unchanged): **`MESA_G1FIX` (`RUN-d3ae8636`)** `0/1,320 → 1,120/1,320` net-area axial/friction/web shear faces (`0` exc, `31/31` oblique 1-panel piers `max |diff|=0.0000 m²` vs ETABS); **`TDV_RV17_G1FIX` (`RUN-48815bb4`)** `1,638/2,158 → 2,106/2,158` (`+468` faces, `18` `P01`/`P02` `C35`+`C40/50` piers governed by `C35`; exposed real `P02` shear exc `1.1873/1.3839/1.0569` + `KP05/100` `1.0655`, `3→23` over limit). Offline: `2,384/2,384` Python (`363.4 s`, `skipped=2`) + `12/12` CJS + Golden (`44`) PASS.*

*VS3 (`GAP-009`, `cd9c6b4`, `EV-VS3-GAP009-STORY-SWAY-INDEX-WIRING-20261226`, `0/17` G2 files touched): `story_sway_index.py` (`evaluate_building_story_sway_index`) is now wired end-to-end through `building_design.py` and pure-projection JSON/Ch.2 HTML reporting (`engineer_summary_report.py`), preserving full expected story-direction denominators and fail-closed `motor_sway_policy_changed=False`. Replays (`EXIT=0`, `G1–G4 PASS`, `held_gates=[]`, `10/10` S8 `.docx`, tpl SHA unchanged): **`MESA_G1FIX` (`RUN-23b2e21b`)** `2/6` eval / `4/6` held (`+116.05`/`+118.40`), `max φ_Q=0.00464` (X) / `0.00366` (Y) vs `0.05`, `CRACKED_TABLE_4_2_CONSERVATIVE_BOUND` (`0.70`); **`TDV_RV17_G1FIX` (`RUN-7bf4df8e`)** `20/20` eval (`0` held), gov `600` `φ_Q=0.02357` (X) / `0.01944` (Y) vs `0.05`, `CRACKED_TABLE_4_2_CONSERVATIVE_BOUND` (`0.70`, upper `0.01650` X). Offline: `2,388/2,388` Python (`285.6 s`, `skipped=2`) + `12/12` CJS + Golden (`44`) PASS.*

*VS4 (`GAP-006`, `c6ef7ed`, `EV-VS4-GAP006-CUT-CENSUS-ULP-AND-RECT-FACES-20261226`, `0/17` G2 files touched): `column_pmm.py` adds `_display_half_ulp_m` (strictly 4/5/6-decimal ETABS display tables only) and `confinement_regions.py` adds `_column_half_width_along_beam` (`t2` along `e2`, `t3` along `e3`) for rectangular and rotated-grid columns. Replays (`EXIT=0`, `G1–G4 PASS`, `held_gates=[]`, `10/10` S8 `.docx`, tpl SHA unchanged): **`MESA_G1FIX` (`RUN-b0998c76`)** `column_pmm` `18/47 → 36/47` (`BLOCKED 29→11`), face cuts `0/68 → 7/68`, `col failed 16→27 / hold 31→20`; **`TDV_RV17_G1FIX` (`RUN-5bbcd017`)** `column_pmm` `BLOCKED 9→0` (`115/129 → 124/129`, `5` partial), face cuts `7/596 → 34/596`, `col failed 39→48 / hold 90→81`. Offline: `2,391/2,391` Python (`265.1 s`, `skipped=2`) + `12/12` CJS + Golden (`44`) PASS.*

*VS5 (`GAP-011`, `123a04d`, `EV-VS5-GAP011-DETAILING-ANCHORAGE-FOUNDATION-20261226`, `0/17` G2 files touched): `c29_joint_detail.py` tightens `c29_present` to eliminate false-positive C29 triggers on unrelated models; `confinement_regions.py` adds fail-closed independent `TBDY 2018 §7.3.4.1` column-to-mat continuation (`_floor_at_joint`, preserving wall-coupled skips & HOLDs); `engineer_summary_report.py` & `reporting_docx.py` purely project `end_anchorage_counts` and `foundation_continuation`. Replays (`EXIT=0`, `G1–G4 PASS`, `held_gates=[]`, `10/10` S8 `.docx`, tpl SHA unchanged): **`MESA_G1FIX` (`RUN-5e2c1e2a`)** `c29=NOT_APPLICABLE_OUTSIDE_C29_STACK`, `22/47` mat cols (`22` OK/`0` fail/`60` interfaces, min `+100.0 mm`), `supports=HOLD(60)`, special anchorage `57/68`; **`TDV_RV17_G1FIX` (`RUN-95c3fcfe`)** `c29=NOT_APPLICABLE_OUTSIDE_C29_STACK`, `0` Mat slabs, special anchorage `295/596`. Offline: `2,398/2,398` Python (`306.0 s`, `skipped=2`) + `12/12` CJS + Golden (`44`) PASS.*

*VS6 (`GAP-018`, `ae60bef`, `EV-VS6-GAP018-SPECTRAL-DEMAND-POLICY-20261226`, `0/17` G2 files touched): `spectral_demand_policy.py` adds model-independent RSA Max/Min conservative-bound triage (`failed_bound_is_physical_failure=False`), wired into `building_design.py`, `engineer_summary_report.py` (JSON + Ch.2 HTML), `reporting_docx.py` (`10/10` tables), and `release_gate.py` (`spectral_demand_policy_accepted` required when review items > 0). Replays (`EXIT=0`, `G1–G4 PASS`, `held_gates=[]`, `10/10` S8 `.docx`, tpl SHA unchanged): **`MESA_G1FIX` (`RUN-abd6100e`)** `total=4` (`2` cols · `2` beams [`1` box-only, `1` shear-torsion] · `0` walls); **`TDV_RV17_G1FIX` (`RUN-a7eefc43`)** `total=52` (`3` cols · `29` beams [`14` box-only, `15` shear-torsion/long] · `20` walls). Offline: `2,402/2,402` Python (`304.0 s`, `skipped=2`) + `12/12` CJS + Golden (`44`) PASS.*

*Faz 6 (1+2+3, `a8685c8`, `EV-FAZ6-WHEEL-CLOSURE-ARCH-MODULARIZATION-20261226`, `0/17` G2 files touched): Final wheel (`sha256=6845fe78…32fe`) passes `662/662` (`skipped=2`, `method_fingerprint()` match, VS1–VS6 included). Controlled rebar-only closures (`EXIT=0`, `G1–G4 PASS`, `held_gates=[]`, `10/10` S8 `.docx`): **`MESA_G1FIX` (`RUN-a74cfcda`)** col fail `27→11`, beams `18/39→29/39` (`stir 15→2`), `GAP-018` `4→1`; **`TDV_RV17_G1FIX` (`RUN-005091ff`, `+tdv_slab_selection`)** `V27` exc `36→12`, `V31` crack `144→79`, `V28` defl `63→60`; Draft A/B sign-offs fail-closed on both. Extracted `engineer_summary_global.py` (`engineer_summary_report.py` `1,792→1,485` lines); live read-only `audit-model` on `TDV_RV17_G1FIX` (PID `29364`): `7/7` PASS (`analysis_generation_proven=True`). Offline: `2,402/2,402` Python (`311.3 s`, `skipped=2`) + `12/12` CJS + Golden (`44`) PASS.*

*Faz 7 (`e3a502c`, `EV-FAZ7-STOREY-CUT-ULP-INIT-SIGNOFF-AND-REBAR65-20261226`, `0/17` G2 files touched): Reused `_display_half_ulp_m` in `frame_storey_design.py::storey_compression` and added fail-closed `init-signoff` CLI (`EXIT=0` draft → `EXIT=3` untouched gate). `65 mm` confinement replays (`EXIT=0`, `G1–G4 PASS`, `held_gates=[]`, `10/10` S8 `.docx`): **`MESA_G1FIX` (`RUN-cee7dec3`)** col fail `27→11→3` (`0` transverse exc); **`TDV_RV17_G1FIX` (`RUN-6762abd6`)** col fail `48→12` (`-75%`, `0` col-`410` cut errors, `0` transverse exc; `11` `Ve>Vr` + `1` beam `393`). Offline: `2,405/2,405` Python (`319.8 s`, `skipped=2`) + `12/12` CJS + Golden (`44`) PASS. Wheel (`sha256=3417f6f1…3e96`): `665/665` PASS (`skipped=2`).*

*Faz 8 (`fa24719`, `EV-FAZ8-WEB-RELEASE-GATE-AND-BBLOK-CROSSVAL-20261226`, `0/17` G2 files touched): Added `GET /api/release-gate`, `GET /api/signoff-draft`, and `POST /api/release-gate` to `web.py` (`21/21` HTTP tests PASS). Cross-validated 3rd project family **`B-BLOK_Revised_Rev1` (`RUN-841d9eed`)** post-VS1–VS7: exact `RUN-8a7cb91b` parity + VS3 `φ_Q` `8/8` (`max 0.01344`), VS5 radye `54/54` & ankraj `48/1,316`, VS6 `GAP-018` `total=1`, S8 `.docx` `11/11` tables, live HTTP `200` on all 3 endpoints. Offline: `2,407/2,407` Python (`313.4 s`, `skipped=2`) + `12/12` CJS + Golden (`44`) PASS. Wheel (`sha256=614277fd…da2f`): `667/667` PASS (`skipped=2`).*

*\*Note: `G3_PHYSICAL_STORY_SCOPE` was `HOLD` on these pre-Faz-3.2 sealed JSON snapshots; post-Faz-3.2 `review_physical_story_scope` reports `PHYSICAL_SOURCE_CENSUS_COMPLETE` on both `MESA` (`3` stories) and `TDV` (`10` stories).*

---

## 7. Path from `NOT_READY` to `SIGNED_ENGINEER_RELEASE_CANDIDATE`

1. Correct genuine ETABS model defects flagged by `G1` (e.g., `MESA` `Slab1`, `TDV` `P40` cracked modifiers, `EccenRatio = 0.05`).
2. Re-run `tbdy-next run-project --etabs-pid <PID> --whole-building --profile auto --scope all` in a single locked session.
3. Resolve element-level `G5`/`G6`/`G7` failures & holds (transverse cages, SCWB, beam/slab SLS, multi-leg walls, foundation continuation).
4. Have the responsible engineer review the sealed `project_manifest.json` + `engineer_summary.html` + `rapor.docx`, issue a hash-bound `tbdy.next.engineer-signoff.v1` JSON binding exact `run_id`, `input_sha256`, and `results_sha256`, and verify via `tbdy-next evaluate-release-gate --run-id <RUN-*> --out <dir> --signoff signoff.json` (`EXIT=0`).
