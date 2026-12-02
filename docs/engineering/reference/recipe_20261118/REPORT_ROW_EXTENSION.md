# Working recipe extension · member drift to workbench 3.1

Applies to CHK-010/105, original recipe §§4.2, 5.4 and 22.2. The frozen golden starts from a **reported effective displacement**. The workbench also compares a **printed reduced displacement**. A real project starts one step earlier with a physical relative response. Preserve the input kind in the row.

| Input kind | Calculation and output | Acceptance witness |
| --- | --- | --- |
| Published effective δ | For the SB207 example, 0.3999 × 44.91 / 4500 gives 0.003991 at displayed precision. | Preserve source page and printed effective displacement. Compare ratio with the source branch limit 0.008. |
| Published reduced Δ | From 5.61 mm and R/I = 8 obtain 44.88 mm central value. Use the existing printed-input rounding rule. | Retain the printed 44.91 mm. Keep the published P531 mismatch as its own row. Neither disagreement nor rounding changes the source value. |
| Qualified project relative response | Select the same physical member and upper/lower joint identities on one generation, axis and eccentricity. For signed concurrent states take the signed displacement difference. For response spectra use a verified relative-response source or form the signed difference per mode before the qualified combination. Follow the existing approved scaling basis, without duplicating it. | Seal input roles, generation, response method, members/points, branch and raw evidence. After unit conversion, compute effective δ and λδ/h using the existing kernel. Bind approved R/I, directional λ and connection branch. |
| Incomplete project row | Preserve the expected physical key and list the missing field or incompatible identity. | An independent pair of spectral maxima, a missing lower node or an unmatched eccentricity cannot produce a project decision. A genuine measured zero with verified inputs is numeric. |

For implementation use the current owner’s equality/precision semantics and tests. For a boundary test use the governing branch limit and a value immediately above it at full precision. Compute the decision before display rounding. The reference comparator’s tolerance expresses the resolution of the printed operands. A rounded PDF match alone gives no project demand.

The accepted row must survive sealing and reopening without access to the example packet or to the original ETABS session. Preserve the workbench and printed row key, source/derived values, report precision, limit and coverage. [First card](../../../supervisor/report_sprints/01.md) · [Original recipe](delivery/RECIPE.md) · [Example comparator](../../../../src/tbdy_next/verification/drift_report.py)
