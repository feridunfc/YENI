# YENI current state checkpoint · 18 December 2026

> **Single active-task authority:** [`docs/supervisor/WORKER_PLAN.json`](supervisor/WORKER_PLAN.json) (`active_task = PHASE2-FULL-BUILDING-ACQUISITION`, `formal_release = NOT_READY`, `inspected_base = 89b1f2b`, `evidence_id = EV-PHASE2-REV1-SUPERSTRUCTURE-REPLAY-20261218`).
> **Reconciliation manifest:** [`docs/supervisor/dec17_state_reconciliation_20261217.json`](supervisor/dec17_state_reconciliation_20261217.json).
> **Historical log (through 15 December 2026):** [`docs/archive/CURRENT_STATE_20261215.md`](archive/CURRENT_STATE_20261215.md).

## 1. Active task & engineering release

- **Active task:** `PHASE2-FULL-BUILDING-ACQUISITION` (`STATUS: ACTIVE` — Superstructure-focused 7-chapter TBDY 2018 report & `B-BLOK_Revised_Rev1.EDB` sealed replay `RUN-0c81a238` complete).
- **Engineering release:** `NOT_READY` (`formal_compliance: NOT_PROVEN`).
- **Integration branch:** `baseline/local_import` (synced at `89b1f2b`).

## 2. Three-Stage B-BLOK Superstructure Progression (Apples-to-Apples)

| Metric | `B-BLOK_Revised` (`RUN-c7300bd1`) | `BetaScaled` (`RUN-29702866`) | `Rev1` (`RUN-0c81a238` · 90cm Mat + `StartDesign`) |
| --- | --- | --- | --- |
| **V08 Base Shear (`β_X / β_Y`)** | `SCALING_REQUIRED` (`1.2186 / 1.2017`) | `SCALING_REQUIRED` (`1.00003 / 1.00001`) | **`WITHIN_LIMIT` (`1.00000 / 1.00000` · `14,071 / 13,976 kN`)** |
| **V32 Diaphragm Transfer** | `HOLD_MISSING_INPUT` (`0/5`) | `HOLD_MISSING_INPUT` (`0/5`) | **`DELIVERED_SCOPED_RESULT` (`5/5` seismic cuts)** |
| **Failed Columns (`260`)** | `39` (`Foundation_60cm < 800 mm`) | `39` (`Foundation_60cm < 800 mm`) | **`5`** (`39→0` foundation fails; `5` real `+0.00` magnified-PMM fails) |
| **Beam Long. Exceedances (`666`)** | `2` (`max n0 = 1.0005`, unscaled) | `123` (`max n0 = 1.1090`, stale rebar) | **`5`** (`max n0 = 1.0006`; shear `Ve/Vr = 0.951`, `0` exc) |
| **Column Axial / Shear (`Ve/Vr`)** | `260/260` OK | `260/260` OK / `3` shear exc (`1.018`) | **`260/260` OK (`45.06%`) / `4` shear exc (`1.020`)** |
| **Shear Walls (`P2..P7` + Boundary)** | `320/320` OK | `320/320` OK + `6` boundary zones | **`320/320` OK (`P7 V2/Vr = 0.816`, `P2 PMM = 0.597`)** |
| **Joint Shear / SCWB** | `784/784` OK | `784/784` OK (`63.06%`) / `2` SCWB `<1.0` | **`784/784` OK (`64.41%`) / `4` SCWB `<1.0` (min `0.890`)** |

## 3. Open engineering GAPs (`6 PARTIAL`, `12 CLOSED`)

All 18 stable GAP IDs are preserved in [`docs/ENGINEERING_GAPS.yaml`](ENGINEERING_GAPS.yaml). Remaining real superstructure design items in `B-BLOK_Revised_Rev1.EDB` (to address directly in structural design, never hide in code): `5` `+0.00` `Column_80x80` magnified-PMM failures (`C10, C11, C13, C15, C16`), `4` column shear exceedances (`max Ve/Vr = 1.020`), `4` non-exempt SCWB joints `< 1.0` (`min 0.890`), `5` borderline beam longitudinal exceedances (`max 1.0006`), `A1` torsion (`η_bi = 1.877`), `B2` soft story (`2` comparisons), and dedicated diaphragm collector steel sizing (`V32`).
