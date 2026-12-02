# W22 / −0.750 m / Soil_Ult local equilibrium

The signed joint actions on the four adjacent shell elements sum to **(+25.076, −38.129, −23.293) kN** and **(+3.415, −17.837, −55.351) kN·m** about the W22 analysis point. Six generated shell lines cross this two-joint boundary. The sealed force arrays contain **0/6** crossing-end records. The complete residual is unknown in all six components. The local transfer and both bar details remain on hold.

## Free-body boundaries and loads

Use the original-building input of `RUN-874ab1d306634dde81a11c3ae1434341`. Its SHA-256 is `10b2a06edbc656bc6e8972ec542209f8dd904cc9ee088165ab3c92f87a043033`. The pressure and transition captures identify the same solved copy, SHA-256 `317a70729bd6c160fcd1aa6a7803d781bc35f7d9a31aa6693680f6995161b38f`. The sealed pressure payload is `61be4b4f136fa0dbb9d91b916c95edf956e26739aa4eb139e00e9231ad4ef002`. The assigned-pier controls matched in all 11,700 components.

The physical free body occupies X = 76.975 to 77.850 m, Z = −1.125 to −0.375 m, through the 400 mm webs centered on Y = 0.400 m. The two exterior vertical cuts are halfway from the seam to the next mesh column on each side. This choice encloses the entire 0.750 m tributary height of the W22 node and excludes the floor, mat and physical columns. The common moment point is **O = (77.400, 0.400, −0.750) m**. All tables use global axes, forces in kN and moments in kN·m. Every contribution includes its direct couple and $(r-O) × F$.

| Physical cut | Normal | Shell elements cut | Generated lines crossing |
|---|---|---|---:|
| West at X = 76.975 m | −X | 437-7 and 437-8 | 0 |
| East at X = 77.850 m | +X | 438-5 and 438-6 | 0 |
| Bottom at Z = −1.125 m | −Z | 437-7 and 438-5 | 4 |
| Top at Z = −0.375 m | +Z | 437-8 and 438-6 | 2 |

`Soil_Ult` is a signed linear combination with coefficient 1.4 on LC_DL, LC_SDL and LC_WDL, and 1.6 on LC_LL, LC_DDL, LC_S and LC_H. Each basic case applies its own pattern with unit factor. The wall carries −33.9 kN/m² on local +3 under LC_H, giving **+54.240 kN/m² global Y** in the combination. LC_DL has unit self-weight multiplier. The 0.4 m thickness, unit section weight modifier and 24.992619 kN/m³ concrete weight give **−13.995867 kN/m² global Z**. These act over 0.65625 m² at (77.4125, 0.4, −0.75) m. The other factored patterns carry no direct assignment on this patch. The two generated joints have no point load in the input. The explicit joint restraints and area springs are at Base. Loads carried by remote members enter through the cuts.

## Recovered shell contour

The side actions below use the unaveraged eight shell resultants from the four native cells. Each face is split at every element boundary. Bilinear corner interpolation gives a linear density along each segment. A three-point Simpson integral includes the quadratic moment-arm term. The rectangular rows use the native elevations on the common edge to resolve the geometry table's five-decimal coordinates.

| Contribution about O | FX | FY | FZ | MX | MY | MZ |
|---|---:|---:|---:|---:|---:|---:|
| West | 326.148 | -8.224 | -79.141 | -3.475 | -47.701 | 19.923 |
| East | -298.715 | 6.032 | 13.709 | -4.569 | 0.447 | -4.298 |
| Bottom | -57.934 | 39.810 | 212.362 | -10.516 | 16.806 | -0.888 |
| Top | 30.880 | -60.049 | -88.064 | 14.303 | 12.637 | 0.760 |
| Direct pressure and weight | 0.000 | 35.595 | -9.185 | 0.000 | 0.115 | 0.445 |
| **Known contour sum** | 0.379 | 13.165 | 49.681 | -4.258 | -17.696 | 15.942 |

The recovered contour omits the six crossing generated-line actions. Shell stress recovery can also differ from consistent element-end forces. Its known sum cannot be assigned to the six lines. The previous common-strip FX of **−31.456 kN** is reproduced on the seam, which lies inside this contour. Adding it to the exterior would count an internal cut. [Seven-case strip calculation](OPENING_ANCHORAGE.md)

## Native two-joint free body

Take the two generated analysis joints on that seam, P = `~5163` at O on W22 and Q = `~5174` at Z = −0.858333435655 m on W23, with their two internal generated branches. Cut the four incident shell ends and the six branches leaving P or Q. The measured entries follow ETABS's joint-on-element sign, the same sign as the original nodal check. The Q actions are shifted to O through −0.108333435655 m. The physical pressure and weight act on the shells and are already accounted for by their native end actions in this joint balance.

| Contribution about O | FX | FY | FZ | MX | MY | MZ |
|---|---:|---:|---:|---:|---:|---:|
| W22 ends 437-7 and 437-8 at P | -323.604 | 2.811 | 54.335 | 8.429 | 17.099 | -37.665 |
| W23 ends 438-5 and 438-6 at Q, shifted to O | 348.680 | -40.941 | -77.628 | -5.013 | -34.936 | -17.686 |
| **Known native sum** | 25.076 | -38.129 | -23.293 | 3.415 | -17.837 | -55.351 |
| Generated line ends crossing this boundary | unknown | unknown | unknown | unknown | unknown | unknown |
| **Complete joint-body residual** | **unknown** | **unknown** | **unknown** | **unknown** | **unknown** | **unknown** |

A separate load and sign control uses all four native joint actions of each complete W22 cell from the transition capture. Weighting the seven basic cases reconstructs both W22 direct combination rows at P. Adding each cell's pressure and weight at its own centroid closes **12/12** force and moment components. The largest magnitude is **1.50 × 10⁻¹¹** in the respective units. This control tests load sign, axes and moment transport on W22.

## Missing native transfer record

The mesh table `Objects and Elements - Frames` identifies each of the following rows as `ObjType=Shell`. The existing native capture selects `ObjType=Frame` for the frame-force channel and physical shell corners for the area-force channel. The stored area, frame and supplemental transition end-force arrays have no actions for the listed generated line IDs. The ETABS table inventory lists element joint forces for frames and shells. A catalog entry establishes neither row availability nor applicability to the generated lines. [Capture selection](../../../src/tbdy_next/wall_pressure_capture.py) · [CSI description of edge-constraint load transfer](https://docs.csiamerica.com/help-files/etabs/Menus/Assign/Shell/Auto_Edge_Constraints.htm)

| Cut | Source wall | Generated element | Native I → J | Inside end to read |
|---|---|---|---|---|
| Bottom | W22 / 437 | `@LC-4190-2-1` | 1106 → Q | Q / J |
| Bottom | W22 / 437 | `@LC-4190-2-3` | 1106 → P | P / J |
| Bottom | W23 / 438 | `@LC-4196-4-1` | Q → 1106 | Q / I |
| Bottom | W23 / 438 | `@LC-4196-4-3` | Q → ~5172 | Q / I |
| Top | W23 / 438 | `@LC-4197-4-1` | 697 → P | P / J |
| Top | W23 / 438 | `@LC-4197-4-3` | 697 → Q | Q / J |

The two fully internal records are W22 `@LC-4190-2-2` (Q → P) and W23 `@LC-4197-4-2` (P → Q). For a joint-by-joint verdict, retain both end vectors of each internal record as well. This gives **four incidences at P and six at Q**. Preserve owner, element, end, point basis, coordinates and signed `Soil_Ult / Single Value` step. If ETABS exposes a condensed constraint resultant instead, it must identify the active equations, the participating DOFs and the signed equivalent end loads. Keep both descriptions mutually exclusive. Cancellation of internal actions is checked at O. Taking the negative of the known sum, splitting it by length or using a ground reaction would provide no independent measurement.

A private `kompakt_b.ebk` matches the full solved SHA above byte for byte. Its sibling EDB has a different hash. The folder also retains SAPFire result sidecars and the matching sealed pressure read. No ETABS owner was visible through the local read gateway, and the configured local server did not accept a connection. The backup is a candidate for a read-only inspection on an isolated copy. The sidecars' line-force content and the availability of the six native end records remain unverified. A future read must pass the native case, step, node and same-solution controls before use.

## Acceptance and reproduction

Only the first requested combination and elevation were tested on this new boundary. Advance to the seven combinations and other elevations after the six-component transfer balances. The original native criterion is componentwise `max(0.020, 1e-6 × sum of absolute incident actions)` in the respective units, using all required terms. Original counts remain W22 **0/7** and W23 **21/35**.

| Separate detailing job | Disposition and open acceptance |
|---|---|
| W22/1106 J, Ø14 | HOLD. Verify local transfer, the column 212 Ø14–Ø12 transition and the upper crosstie hook ends. |
| W23/920 I, Ø12 | HOLD. At Z ≈ −1.7167 m, carry the full 0.85833 m tributary forward. Its upper 0.21250 m touches W22. Its lower 0.64583 m spans approximately −2.14583 to −1.50000 m on W23 alone. Verify the 74 U-return link paths, bend bearing, collector transfer and actual mat cage. The 635 mm nominal leg leaves 0.032 mm over 634.968 mm. A dimensioned fabrication and placement allowance is outstanding. |

Run the read-only checker against the sealed building input using `python -B docs/supervisor/audit_20261130/verify_opening_local_body.py <sealed-building-run>`. It emits the native and contour ledgers and leaves the unobserved actions and complete residual null. The engineering release remains **NOT_READY** with **OPENING** active. [Independent source checker](verify_opening_local_body.py) · [Worker queue](../WORKER_PLAN.json)

## Workbench check 7.21

Select the sealed whole-building run, then **Shear walls and boundary elements → 7.21 · Opening panel loads and transfer**. The first row gives the two-joint verdict. The next row is the signed shell subtotal. Each following shell corner and generated line end identifies its owner, element and joint. The six component cells stay empty on an unread end or an incomplete residual. The original panel load and whole-panel balance rows follow the local body. The printable report uses the same recorded table.

The report reference is `ex_Hesap_Raporu6.pdf`, physical page 92, **Radye Temel Kolon ve Perde Yükleri**. The table identifies individual columns and walls, their storey, the signed load case and the units of N, M2 and M3 (tf and tf·m). This identifies the reporting fields to retain. The numerical control for this opening comes from the independent reconstruction above, with global forces in kN and moments in kN·m. [Reference source manifest](../../engineering/reference/recipe_20261118/delivery/SOURCE_MANIFEST.json)

The isolated native copy contains the hash-matched backup and 22 companion files. A terminal-owned ETABS process exited with Windows exception `0xC0000005` during startup. An owner-session launch timed out before attaching to that private model. The attach-only probe found no active ETABS API instance in the terminal session. The live end-row count is unknown. The solver log lists 1,176 coupled equations in aggregate. It does not identify the signed actions or the participating degrees of freedom at P and Q.

On a workstation with one ETABS window, the reader uses that **existing** process. When the private `native-copy/kompakt_b.EDB` is already open in it, use `tools/read_opening_line_ends.py --pid <existing-pid> --source <sealed-input.source> --model <private-EDB> --out <private-receipts> --enrich`. The script checks the exact path and backup identity before changing an output selection, compares both endpoint identities, the signed step, the live joint axes and four archived shell vectors, and restores the output selections and units. A verified, nonempty read produces a new building source alongside the receipt. Run that input through the existing whole-building pipeline and check 7.21. Keep the original source and the two detailing jobs separately identified.
