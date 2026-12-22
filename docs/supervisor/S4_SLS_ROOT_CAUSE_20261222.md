# S4 SLS root-cause diagnosis — B-BLOK `Rev1` / `Rev1-Rebar` (`RUN-8a7cb91b`)

**Date:** 2026-12-22
**Scope:** Sprint S4 (P1-B serviceability root-cause audit; read-only investigation).
**Source run:** `RUN-8a7cb91b93534cba8e5ff2eba24f7069` (`B-BLOK_Revised_Rev1.EDB`, `Grav_Service`).
**Production arithmetic changed:** **NO.** All `297` beam deflection, `21` slab deflection, and `4` slab crack exceedances remain in the denominator until S4-A/B land with tests and a fresh sealed replay.
**Normative reference:** [`docs/supervisor/S2_NORMATIVE_SOURCES_20261221.md`](S2_NORMATIVE_SOURCES_20261221.md) (`TS500_13_3_CRACK_AND_SLS`).

---

## 1. Verified SLS Counts & Distributions (`RUN-8a7cb91b`)

| Family | Population | Instant Deflection | Total Deflection | Crack Width |
| --- | --- | --- | --- | --- |
| **RC Beams** (`V29/V30`) | `666` total (`657` RC eval, `8` steel `HE160A` outside scope, `1` missing input `415/B110 B60x70`) | `0/657` exc (max ratio `0.250` vs `L/360`) | **`297/657` exc** (ratio vs `L/480`: min `1.003`, med `1.562`, p90 `2.140`, max `2.696`; `+0.00`: `97`, `+4.50`: `92`, `+9.00`: `93`, `+14.5`: `15`) | `0/657` exc (limit `0.40 mm`; worst ~`0.117–0.145 mm`) |
| **Slabs** (`V28/V31`) | `353/353` eval | `0/353` exc (max ratio `0.366` vs `ℓn/360`) | **`21/353` exc** (ratio vs `ℓn/240`: min `1.004`, med `1.329`, p90 `2.299`, max `2.338`) | **`4/353` exc** (`0.303–0.305 mm` vs `0.30 mm` — exact same 4 panels: `F116/F118` at `+0.00/+4.50`, `uid 291, 302, 174, 182`) |

Worst observed examples:
- Beams (all `L = 8000 mm`, total limit `16.667 mm = L/480`): `+0.00 B141 (879)` `44.93 mm (2.696×)`, `+4.50 B273 (720)` `43.85 mm (2.631×)`, `+0.00 B189 (908)` `42.86 mm (2.572×)`, `+0.00 B114 (858)` `40.56 mm (2.434×)`, `+4.50 B114 (629)` `40.22 mm (2.413×)`.
- Slabs: `+4.50 F118 (182) Slab_d=15` `32.64 mm (2.338×), w=0.305 mm`, `+0.00 F118 (302)` `32.52 mm (2.330×), w=0.305 mm`, `+0.00 F116 (291)` `32.10 mm (2.299×), w=0.303 mm`, `+4.50 F116 (174)` `31.97 mm (2.290×), w=0.303 mm`, `+9.00 F84 (161)` `22.54 mm (1.591×), w=0.262 mm`.

Drive `Bina Hesap.xlsx` cross-check (read-only sheet probe): sheets are `['X YÖNÜ', 'Y YÖNÜ', 'Bina Tabanı Tarifi Periyotları']` (seismic/period reference, no beam/slab SLS sheet).

---

## 2. Acceptance-Side Findings (`src/tbdy_next/engineering/serviceability_checks.py`)

1. **Beam `total_span_divisor = 480.0` mismatch (lines 162, 660):**
   - `beam_serviceability_check` and `evaluate_beam_serviceability` default to `instant_span_divisor = 360.0` and **`total_span_divisor = 480.0`**.
   - Per TS 500 Çizelge 13.3 (`S2_NORMATIVE_SOURCES_20261221.md`), `ℓn/480` is the **partition-wall *instant*** limit, whereas the **total** (sustained + remaining live) limit is **`ℓn/240`**.
   - Switching `480 → 240` alone clears **`238/297`** beam exceedances (leaving `59/657` even under simply-supported `5/384`).
   - **Test reconciliation note:** `tests/test_serviceability_checks.py:115` (`GE-CHK-138`) pins `7200 / 480 = 15.0 mm`. Any default change must preserve `GE-CHK-138` by passing `total_span_divisor=480.0` explicitly on that benchmark and treating `partition_condition` / `roof_or_floor` as explicit project inputs.
2. **Inconsistent default crack-width environment class:** beam default `crack_limit_mm = 0.40 mm` (indoor normal) vs slab default `0.30 mm` (indoor humid / outdoor normal). Both should derive from explicit project `environment_class`.
3. **Cracking moment & single-state `I_eff`:** `M_cr = 2.5 f_ctd I_c / (0.5 h)` (lines 232–241) uses `2.5 f_ctd` (`0.583√f_ck`) vs TS 500 `f_ctk`, and `I_eff` is computed once at peak `M_max = M_g + M_q` rather than separate service load states.

---

## 3. Source/Binder-Side Findings (`src/tbdy_next/engineering/phase2_supplemental_binder.py`)

This is the largest physical distortion — the binder synthesizes conservative simply-supported equivalent deflections from ETABS peak envelope moments:

1. **Beams (lines 482–549):**
   - `clear_span_mm` uses center-to-center joint distance (`math.dist(pi, pj) * 1000`), without subtracting rigid end offsets.
   - `m_g` sums `LC_DL + LC_SDL + LC_WDL` and takes `max |M3|` across **all stations (including support hogging)**; `m_q` takes `max |M3|` for `LC_LL` independently (non-concurrent stations).
   - `w_g = 8 M_g / L²`, `w_q = 8 M_q / L²` treats continuous-frame peak support moments as simply-supported midspan moments, then plugs them back into `5 w L⁴ / (384 E_c I_eff)`.
   - Uses synthetic `CANDIDATE_SLS_ESTIMATE` rebar (`ρ' = 0.0`, `λ = 2.0`), ignoring Rev1-Rebar ULS reinforcement upgrades.
2. **Slabs (lines 300–428):**
   - `m_g`, `m_q`, `m_ser` take global peak `max(|M11|, |M22|)` across every shell element and joint in each panel (capturing edge/column-face singularities).
   - Computes `delta_ig = (5/48) M_g ℓn² / (E_c I_eff)` and `delta_iq = (5/48) M_q ℓn² / (E_c I_eff)` (simply-supported factor, zero two-way / continuity credit) with hardcoded `λ = 2.0`.
   - Uses fixed candidate mesh `CANDIDATE_SLAB_MESH_PHI10_150_V1` (`φ10/150`, `c = 20 mm`, `A_t = 7500 mm²`); `crack_sigma_s_mpa` is driven by the same peak shell-joint moment, pushing `F116/F118` to `0.303–0.305 mm` (only `1–1.7%` above `0.30 mm`).

---

## 4. Scoped Correction Proposal (Next Sprints — Not Applied Here)

- **S4-A (Acceptance / Rule-Card Lane):** Require explicit project applicability inputs (`partition_condition`, `environment_class`, `roof_or_floor`) bound to `TS500_13_3_CRACK_AND_SLS`; stop hardcoding `total_span_divisor=480.0` on normal-floor beams while keeping `GE-CHK-138` reproducible with explicit `total_span_divisor=480.0`.
- **S4-B (Source / Binder Lane):** Replace simply-supported peak-hogging inversion with either direct ETABS SLS displacements or explicit continuous-span coefficients + actual design rebar (`As` and compression steel `ρ' > 0` from Rev1-Rebar). Separately resolve `415/B110` missing SLS input and audit the 4 genuine `F116/F118` (`Slab_d=15`) panels + remaining `59` beams after `480 → 240`.

---

## 5. Status & Denominator Policy

- **Status:** Root-cause investigation complete; zero production arithmetic modified.
- **Denominator preserved:** `297` beam deflection + `21` slab deflection + `4` slab crack exceedances remain openly accounted until S4-A and S4-B execute with focused tests and a fresh sealed replay.
