# S3 data map — basement sway classification (P1-A), read-only · 2026-12-20

**Scope:** locate every operand for the reference sway procedure before computing anything.
No policy change, no live ETABS attachment, no new calculation owner. Method reference:
Drive `example_reports/sway1.docx` (private): per storey-direction
`Q = 1.5·(Δd/h)·(ΣNd/ΣVf)`, `Q ≤ 0.05 → SWAY_PREVENTED` else `SWAY_PERMITTED`, then
ΣNk / βs and per-column G → k → Ncr → β. Engine owner already exists:
`column_engine/ts500_column.py::sway_phi_reference` (`SWAY_PHI_LIMIT = 0.05`), proven
against printed GOLDEN-01 p186 / GOLDEN-02 p185 inputs by `verification/golden_gate.py`
(`G02_SWAY_BRANCH_CHANGED`), with `source_population_qualified = false` — the exact gap S3 closes.

## Verified data locations (RUN-8a7cb91b, Rev1-Rebar sealed replay)

Root: `.receipts/phase2-20261218-rev1/full-run-rebar-upgrade/RUN-8a7cb91b93534cba8e5ff2eba24f7069/`

| Operand | Location | Status |
| --- | --- | --- |
| Max relative drift per story/direction (RSX/RSY), `height_m` | `13-vs05-story-drift.json` → `items` (16 = 4 storeys × 2 dir × 2) | Available; **max**, not average |
| Per-column Nd per combination | `15-column-axial.json` → `columns[].combination_checks` | Available; ΣNd summation scope pending |
| Story θ_II candidates X/Y, config (`RSX/RSY`, `MASS_SOURCE:MsSrc1`, R=7, D=2.5, Ch=0.5) | `17-r08-second-order.json` → `direction_results`, `configuration` | Available (θ ≠ Q; different operands) |
| Display-precision drift identities | `10-vs04-numerics.json` → `STORY_DRIFT_X/Y` | Not Q operands (identity checks only) |
| k≈4.05 / SWAY_PERMITTED basis for columns 271/272/274/280/281 | `engine-results.payload` (packed archive; read via `archive_blobs`) + `engineering/column_effective_length.py` `LOWER_SUPPORT_SWAY_ENVELOPE` | To extract |
| Average relative drift at critical combo; story design shear ΣVf | `input.source` capture (Story Forces / drift tables) and/or `story_pdelta.py` θ operands | To locate |
| Wall axial forces (ΣNd scope decision) | `engine-results.payload` wall stages | To extract |

## Open decisions before any Q number is computed

1. **Δd definition:** sway1 uses *average* relative storey drift; the sealed drift receipt
   carries max. Locate the average-drift operand (θ stage used average reduced drift) or
   capture it read-only; never substitute max for average silently.
2. **Critical combination:** sway1 references numbered combos (6/8). Map to the B-BLOK
   combo book through the R03 gate; the Q combo must be identified, not assumed.
3. **ΣNd population:** recipe requires *complete compression-member scope* — columns plus
   basement walls at the storey, same combo/step. Freeze the roster before summing.
4. **ΣVf source:** story design shear at the same combo/direction from the same capture
   generation; no mixing of equivalent-static and spectral operands.
5. **Reduced vs unreduced drift:** state which drift the Q check consumes per the reference
   method; record the choice as an adopted assumption until clause-verified (S2 rule card).

## Decision rule (fail-closed, generic)

All operands qualified → compute Q per storey-direction via `sway_phi_reference`;
`Q ≤ 0.05` → SWAY_PREVENTED candidate with braced k chain (TS 500 7.14–15); else keep
SWAY_PERMITTED. Missing/unqualified operand → conservative envelope + explicit HOLD.
A braced classification additionally requires the wall full-qualified design chain (S5)
because it assigns the storey shear to the walls. Classification switch ships with a rule
card, negative tests and its own evidence ID — never a silent constant change.

## Next concrete step

Extract the five-column effective-length records and the θ-stage average-drift/shear
operands from `engine-results.payload` / `input.source` (read-only, `archive_blobs`),
freeze the ΣNd roster and critical combo, then compute Q(+0.00, X/Y) in-process through
the existing owner and record the memo result with full operand provenance.