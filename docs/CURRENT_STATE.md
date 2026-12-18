# YENI current state checkpoint · 18 December 2026

> **Single active-task authority:** [`docs/supervisor/WORKER_PLAN.json`](supervisor/WORKER_PLAN.json) (`active_task = PHASE2-FULL-BUILDING-ACQUISITION`, `formal_release = NOT_READY`, `inspected_base = 89b1f2b`, `evidence_id = EV-PHASE2-SUPERSTRUCTURE-7CHAPTER-REPORT-20261218`).
> **Reconciliation manifest:** [`docs/supervisor/dec17_state_reconciliation_20261217.json`](supervisor/dec17_state_reconciliation_20261217.json).
> **Historical log (through 15 December 2026):** [`docs/archive/CURRENT_STATE_20261215.md`](archive/CURRENT_STATE_20261215.md).

## 1. Active task & engineering release

- **Active task:** `PHASE2-FULL-BUILDING-ACQUISITION` (`STATUS: ACTIVE` — Superstructure-focused 7-chapter TBDY 2018 report & V32 seismic Section Cut binding landed; `B-BLOK_Revised_Rev1.EDB` solved & captured with `β = 1.000/1.000 WITHIN_LIMIT` and `V32 5/5` bound).
- **Engineering release:** `NOT_READY` (`formal_compliance: NOT_PROVEN`).
- **Integration branch:** `baseline/local_import` (synced at `89b1f2b`).

## 2. 7-Chapter Superstructure Calculation Report (`engineer_summary.html` · ~92 KB A4-printable)

Pure single-authority projection (`src/tbdy_next/engineer_summary_superstructure.py` + `engineer_summary_report.py`) surfacing all core TBDY 2018 superstructure checks matching `B_BLOK_HESAP_RAPORU.docx`:

1. **Depremsellik, Malzeme & Modal Analiz:** `19` seismic parameters (`DD-2, ZD, Ss=0.345, S1=0.111, SDS=0.52578, SD1=0.263958, BKS=1, I=1.5, DTS=2a, HN=19.65 m, BYS=5, R=7, D=2.5`), `3` material groups (`C35/45`), `100` modal modes (top 10 + `≥ 95%` threshold).
2. **Global Deprem Kontrolleri:** `V08` Base Shear Scaling (`β_E`), Storey Shears, Effective Story Drifts `(R/I)·Δ/h` (`8` primary cuts), Max Period (`T1` vs `1.4 TpA`), `V04 θ_II`, and `V32` Diaphragm In-Plane Transfer.
3. **Bina Düzensizlikleri (`A1..B3`):** `A1` torsion (`max η_bi = 1.877`, `5/8` observed), `A2` slab openings (`4` storeys), `A3` plan projections (`18`), `B1` weak story (`min η_ci = 1.064 ≥ 0.80` OK), `B2` soft story (`8/8`, `2` exceedances), `B3` vertical discontinuity (`5` paths).
4. **Kolon Kontrolleri:** Axial `260/260` (`max 44.33%`, `0` exc), Capacity Shear `Ve/Vr` & Confinement `222` evaluated (`max 1.018`, **`3` exceedances**), PMM & Rebar Schedule + separate Policy Hold breakdown.
5. **Kiriş Kontrolleri:** `666` beam selected top/bottom rebar & capacity shear (`max Ve/Vr = 0.931`, `0` exc), ULS/torsion & coupling beams.
6. **Perde Kontrolleri:** `320/320` Axial, Capacity Shear, Shear Friction & PMM (`0` exc) + **`6` Pier Wall Boundary Zones (`P2..P7`, TBDY 7.6.5: `4000×400 mm`, `Hw/lw=3.54`, `H_cr=4000 mm`, `u_b=800 mm`, `10Φ22`)**.
7. **Kolon-Kiriş Birleşim Kesmesi & SCWB:** Joint Shear `784` checks (`max 63.06%`, `0` exc) + SCWB `796` joint-directions (`420` exempt `Nd ≤ 0.10 fck Ac`, `782` satisfied, **`2` non-exempt `< 1.0`**, min `0.892` at Joint `1056`).

## 3. Open engineering GAPs (`6 PARTIAL`, `12 CLOSED`)

All 18 stable GAP IDs are preserved in [`docs/ENGINEERING_GAPS.yaml`](ENGINEERING_GAPS.yaml). Real structural findings exposed in `B-BLOK_Revised_BetaScaled` (must never be hidden in code): `3` columns `Ve/Vr > 1.0` (`max 1.018`), `2` non-exempt SCWB joints `< 1.0` (`min 0.892`), `A1` torsion (`η_bi = 1.877`), `B2` soft story (`2` comparisons), `123` beams under-reinforced prior to `Rev1` concrete re-design, and `Foundation_60cm < 800 mm` (upgraded to `Foundation_90cm` in `B-BLOK_Revised_Rev1.EDB`).
