# C104 combination readback and opening anchorages

## Handoff and scope

The paired-solve handoff reached GitHub on `work/c104-opening-audit` at `226a33311b8d27b0072e2de0f13418ef7a230713` before this investigation. It records the two completed analyses, the missing horizontal design records and the measured tolerance exceedances. The integration baseline is `cae4455de4bb39e7d895e115f2875b8539b207cb`. The experiment concerns ETABS object 211 (C104). The two anchorage jobs use the original building run.

## Where the horizontal records disappear

| Sealed object 211 output | D reference | Horizontal | Vertical |
| --- | ---: | ---: | ---: |
| Physical cases completed, including Modal | 15 | 15 | 15 |
| Internal cases completed | 11 | 3 | 11 |
| Individual force cases selected | 6 | 6 | 14 |
| Required combinations selected | 11 | 11 | 11 |
| Native frame rows at all stations | 8,900 | 2,136 | 23,496 |
| Native combination rows at all stations | 6,764 | **0** | 13,528 |
| Signed case/face steps | 24/24 | 24/24 | 24/24 |
| Design case/face steps | 76/76 | **0/76** | 76/76 |

All three sealed sources report successful `Results.FrameForce` calls for object 211 with `ObjectElm` identity, units kN/m/C and restored results selections. Each of the six horizontal physical cases returned 356 rows. All 11 horizontal combination names are absent from the native `LoadCase` array before any station, step or face filter. The same six case flags and 11 combination flags returned the full design population in D. The vertical capture selected eight additional physical cases. Its eight spectral combinations each returned 712 Max and 712 Min rows. Its three gravity combinations each returned 712 single-value rows.

The original source freezes the 11 requested names in the upper `YENI_DESIGN_GROUPS_V1` profile. The gravity names are `Grav_TempNeg`, `Grav_TempPos` and `Grav_Ult`. Each of `Duct_SeisX` and `Duct_SeisY` occurs with no suffix and with `_Soil`, `_Up` and `_UpSoil`. Across D and both refinements all 36 exported combination definitions match the original native book, including operators, reference types and signed factors. The Concrete and Wall strength tags each contain 13 names. These tags and the 11-name project output roster have different scopes and are identical across the three exports. The 11 requested combinations are linear-add definitions with direct case references. Each horizontal gravity combination lacks five contributing case arrays among the six saved outputs. Each spectral combination lacks five or eight. Those six arrays cannot reproduce any of the 11 complete native combinations.

| Elevation and face | Object station (m) | D and horizontal element / station (m) | Vertical element / station (m) |
| --- | ---: | --- | --- |
| −1.55 m, I | 3.60 | 211-145 / 0 | 211-289 / 0 |
| −1.50 m, J below | 3.65 | 211-146 / 0.025 | 211-292 / 0.0125 |
| −1.50 m, I above | 3.65 | 211-147 / 0 | 211-293 / 0 |
| −1.45 m, J | 3.70 | 211-148 / 0.025 | 211-296 / 0.0125 |

Each face retains its six signed controls in all three generations. D and vertical return all 19 required design steps per face. The horizontal solver log ends after the initial RSX/RSY stage. The vertical log records a second stage with eight static, eccentricity and torsion helper cases and a repeat of RSX/RSY. Horizontal storage exhaustion and the subsequent unlocked reopen are documented. The records establish the point at which data are missing and differences in the retained generations. They do not identify which internal ETABS event caused the original omission.

The horizontal EDB and EBK match by SHA-256. A filename search under the local Codex workspaces found no horizontal `.Y*` result files. The vertical directory retains 11 such files. The owner repeated the read twice on the horizontal EDB on 1 December. Both reads used kN/m/C and the file digest from the completed solve.

| Istanbul time | Model lock | Physical / internal cases | Combination-only probe on object 211 |
| --- | --- | --- | --- |
| 19:30 | Unlocked | 15 / 3 at status 1 | The reader stopped before calling `Results.FrameForce`. |
| 19:32 | Locked | 15 / 3 at status 1 | All 11 output flags were verified. Frame-force array validation failed and the capture retained no rowset. |

All 18 case names match the earlier sealed status-4 roster. ETABS uses 1 for Not Run and 4 for Finished. Both reads verified the type and all 88 signed case factors of the 11 combinations against the original native definitions. Each read preserved its initial lock, case statuses and output/display selections. The locked attempt returned `FORCE_ARRAY_LENGTH_MISMATCH` in the acquisition record. That error can describe a nonzero return code, an unusable count or inconsistent arrays. The capture stores the error without the rejected raw response, so its exact row count and native return code are unknown. The earlier valid 2,136-row horizontal capture still establishes zero design rows before filtering. The owner check is complete. A same-generation comparison requires recoverable horizontal results that reproduce the sealed signed controls. [CSI case status definitions](https://docs.csiamerica.com/help-files/etabs-api-2016/html/a24b2f43-be87-e0ff-587b-068339d9a350.htm)

## Measured mesh tolerance

The signed P, V2 and V3 ordinates within the recorded tolerance are **7/24, 15/24 and 1/24** horizontally and **20/24, 0/24 and 4/24** vertically. For the vertical assigned combinations the counts are **69/76, 4/76 and 15/76**. At the upper J face the vertical Duct_SeisX Max V2 changed from 81.669 to 71.465 kN, a 12.49% difference against D. Horizontal assigned percentages remain unavailable. Each refinement passed 18/18 whole-wall checks. The original interior-node force transfer and bar development have their own acceptance criteria.

## OPENING-W22-1106

Original W22 is wall object 437, J end, joint 1106 at (77.4, 0.4, −1.50) m. W22 shares its full height from −1.50 to 0 m with the adjacent full-height W23. The original analysis meshes share only the upper joint 697 on this interval. At the W22 interior node at −0.750 m, all seven signed static checks exceed at least one component limit. Soil_Ult gives an FX residual of −323.604 kN against a 0.020 kN limit.

The proposed Ø14 horizontal bar requires 740.80 mm of development on the recorded position-I basis. The detail specifies 0 mm, no receiving member and no bar path. The design work is to identify the receiving reinforcement in W23 across the shared height, dimension the W22 J-end path and resolve the local transfer at the opening soffit. Acceptance requires dimensioned routing, sufficient clear development, checked cover and spacing, and verified two-sided transfer for all seven signed cases. The job remains on hold.

## OPENING-W23-920

Original W23 is wall object 438, I end, joint 920 at (77.4, 0.4, −5.15) m. W22 starts 3.65 m above this joint. W23 therefore needs an explicit opening-edge termination below −1.50 m and an identified receiving detail along the upper overlap. The three lowest interior nodes balance in all seven signed cases. The nodes at −1.7167 and −0.8583 m each fail all seven, giving 21/35 passing. Soil_Ult FX residuals at those two nodes are +287.783 and +348.680 kN, respectively, against 0.020 kN.

The proposed Ø12 horizontal bar requires 634.97 mm and has 0 mm specified. Its receiver and bar path are empty. The design work is to establish the lower boundary or return, dimension the upper connection and check both zones at the step. Acceptance requires a dimensioned path and development for each zone, verified cover and spacing and verified force transfer at the two failing elevations. Each of the five interior nodes stays in the seven-case denominator. The job remains on hold.

## Reproduction

From the repository root, use the local interpreter to run `tools/audit_c104_combination_readback.py .receipts <new-receipt.json>`. The private output lists raw counts for each case and step, per-face keys, the full signed-case gaps for the requested combinations, and the original per-node residuals. The evidence ledger identifies the exact files and hashes used. The active task remains OPENING and the engineering release remains NOT_READY. [Evidence ledger](../../VERIFICATION_LEDGER.json)
