# YENI current state checkpoint · 18 December 2026

> **Single active-task authority:** [`docs/supervisor/WORKER_PLAN.json`](supervisor/WORKER_PLAN.json) (`active_task = PHASE2-FULL-BUILDING-ACQUISITION`, `formal_release = NOT_READY`, `inspected_base = be0cc49`, `evidence_id = EV-PHASE2-BETASCALED-REPLAY-AND-COMPARISON-20261218`).
> **Reconciliation manifest:** [`docs/supervisor/dec17_state_reconciliation_20261217.json`](supervisor/dec17_state_reconciliation_20261217.json).
> **Historical log (through 15 December 2026):** [`docs/archive/CURRENT_STATE_20261215.md`](archive/CURRENT_STATE_20261215.md).

## 1. Active task & engineering release

- **Active task:** `PHASE2-FULL-BUILDING-ACQUISITION` (`STATUS: ACTIVE` — **Faz 1 & Faz 2 + BetaScaled Sealed Replay complete; `34/36` sealed on both `B-BLOK_Revised` and `B-BLOK_Revised_BetaScaled`**; Faz 3 model-side revisions & V32/V33 remaining).
- **Engineering release:** `NOT_READY` (`formal_compliance: NOT_PROVEN`).
- **Integration branch:** `baseline/local_import` (synced at `be0cc49`; all other remote branches are `0` commits ahead).
- **Latest Sealed Milestone (`RUN-2970286667e9407497534b60be06749e` on `B-BLOK_Revised_BetaScaled.EDB` — `34/36 DELIVERED_SCOPED_RESULT`, `2/36 HOLD_MISSING_INPUT`):**
  1. Solved `B-BLOK_Revised_BetaScaled.EDB` (`RSX SF = 12.1857`, `RSY SF = 12.0168`, `11` Quadrilateral Section Cuts, `26/26` cases solved) and captured full Phase 2 bundle (`RUN-7ade578e`) including **`Section Cut Forces - Analysis` (`66` rows)** + all 6/6 supplemental packets + `pier_forces.json`.
  2. Fixed ETABS 23.2 `.$et -> .EDB` live SHA-256 resolution in `src/tbdy_next/phase2_supplemental_capture.py` (`be0cc49`, 6/6 tests PASS).
  3. **Before (`RUN-c7300bd1`) vs After (`RUN-29702866`) Physical Verification:**
     - **V08 Base Shear:** `11,424.5 / 11,585.4 kN` (`beta = 1.2186 / 1.2017`) → **`13,921.6 / 13,921.9 kN`** (`beta = 1.00003 / 1.00001`).
     - **V01 Max Story Drifts:** `0.001383 / 0.001504` → **`0.001685 / 0.001807`** (exact `1.218× / 1.202×` linear scaling).
     - **V04 Second-Order `theta_II`:** `0.009390` → **`0.009389`** (scale-invariant, `<< 0.0857` limit).
     - **Shear Walls (`P2..P7`):** **320/320 cuts still satisfied** (`0` exceedances; max PMM `0.531 → 0.599`, max `V2/Vr` `0.631 → 0.755`).
     - **Beams (`666`):** Under true TBDY 4.8.3.1 scaled seismic demand, concurrent longitudinal exceedances rose honestly from **`2` → `123`** (`max_n0_m3` `1.001 → 1.109`; stirrup/web crushing `0`).

## 2. Three-run V01–V36 scope summary (do not conflate)

| Dimension | `kompakt_b` (Frozen 3-storey fixture) | `B-BLOK_Revised` (Unscaled 4-storey) | `B-BLOK_Revised_BetaScaled` (Scaled + Section Cuts) |
| --- | --- | --- | --- |
| **Sealed Run ID** | `RUN-0ff0b29dd4da4e50ba74630f8450a8b1` | `RUN-c7300bd1612c47ce943621088971f440` | `RUN-2970286667e9407497534b60be06749e` |
| **V01–V36 Sealed** | **26** delivered, **8** hold, **2** linked | **34** delivered, **2** hold (`V32`, `V33`) | **34** delivered, **2** hold (`V32`, `V33`) |
| **V08 Beta (X / Y)** | `HOLD_MISSING_INPUT` | `1.2186 / 1.2017` (`11,425 / 11,585 kN`) | **`1.00003 / 1.00001`** (`13,922 / 13,922 kN`) |
| **Max Drift (X / Y)** | `kompakt_b` | `0.001383 / 0.001504` | **`0.001685 / 0.001807`** |
| **Beams (Long. > 1.0)** | — | `2` (`max n0 M3 = 1.001`) | **`123`** (`max n0 M3 = 1.109`, stirrup/web `0`) |
| **Shear Walls (P2..P7)** | — | `320/320 OK` (max `V2/Vr = 0.631`) | **`320/320 OK`** (max `V2/Vr = 0.755`, PMM `0.599`) |
| **Supports (Base)** | `32`: `4` FAIL, `21` HOLD, `7` OK | `86`: `40` FAIL, `33` HOLD, `13` OK | `86`: `40` FAIL, `33` HOLD, `13` OK |
| **Overall / Release** | `FAIL` · `NOT_READY` | `FAIL` · `NOT_READY` | `FAIL` · `NOT_READY` |

## 3. Open engineering GAPs (`6 PARTIAL`, `12 CLOSED`)

All 18 stable GAP IDs are preserved in [`docs/ENGINEERING_GAPS.yaml`](ENGINEERING_GAPS.yaml) (`GAP-006`, `GAP-009`, `GAP-011`, `GAP-012`, `GAP-015`, `GAP-018` remain `PARTIAL`).

## 4. Next Faz 3 engineering actions (never hide in code)

1. **Thickening `Foundation_60cm` (`F186, F188, F189`) to `>= 800–900 mm`:** Resolves BOTH the `39` TBDY 7.3.4.1 foundation continuation fails AND all `13` `F189` punching fails (`101.17%–123.05%`).
2. **Beam longitudinal reinforcement upgrade under scaled seismic demand:** Address the `123` beams exceeding `1.0` longitudinal utilization (`max 1.109`) now exposed by TBDY 4.8.3.1 scaling (plus RC beam `415/B110` ETABS station error).
3. **Round `TransAccSF` up by `+0.001` (`12.187 / 12.017`)** in `apply_beta_scaling` so post-scale `Vt >= 0.90*VtE` strictly (`beta <= 1.00000`, `WITHIN_LIMIT`).
4. **Wire captured `Section Cut Forces - Analysis` (`66` rows) into `V32` diaphragm transfer** + bind `V33` 6-component support-to-mat transfer + resolve `79` wall-below rotational stiffness / `32` wall-coupled column mesh holds.
