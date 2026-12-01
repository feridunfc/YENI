# Stepped opening reinforcement and signed transfer

## Disposition

W22/1106 and W23/920 have separate proposed details. Both retain `HOLD`. The original specified embedment is 0 mm at each end. The new dimensions are design trials. The two panels remain outside the wall schedule. W24–W26 retain their existing schedules. OPENING remains active and engineering release remains NOT_READY.

The whole-building calculation uses the input of `RUN-874ab1d306634dde81a11c3ae1434341` (SHA-256 `10b2a06edbc656bc6e8972ec542209f8dd904cc9ee088165ab3c92f87a043033`). Its sealed pressure-shell field is an input-identical private reanalysis with solved hash `317a70729bd6c160fcd1aa6a7803d781bc35f7d9a31aa6693680f6995161b38f`. All 11,700 retained pier-control components were within the capture tolerance. The edge actions and shell fields below belong to this one solution. The separate C104 design populations stay at 0/76 horizontal and 76/76 vertical.

## W22/1106 · short wall J end

The 400 mm webs meet on one line. The physical overlap runs from −1.500 to 0 m. Over its 28 common elevations, propose one unspliced Ø14 bar per face across the seam. Its straight corridor reaches the remote clear faces 3,000 mm into W22 and 3,200 mm into W23. Reserve at least 745 mm on each side for a full-yield development requirement of 740.80 mm. The one-piece Ø14 takes the place of the Ø12 in these 28 W23 rows. It stays tangent to the outside W23 Ø16 verticals at 100 mm. Adding a second independent bar on the sealed Ø12 track would put two bars at the same elevation with only 1 mm between their centrelines.

| Upper web geometry | Proposed dimension |
| --- | ---: |
| Horizontal face axes from the wall midplane | ±129.33 mm |
| First and last centreline elevation | −1.41014 to −0.07178 m |
| Pitch / net vertical spacing | 49.57 / 35.57 mm |
| Net cover at side / soffit / top | 63.67 / 82.86 / 64.78 mm |
| Nominal cover / maximum aggregate / adopted clear spacing | 40 / 20 / 26.67 mm |
| W23 receiver vertical face axes | ±144.33 mm |

The receiving web was recalculated with the existing membrane-and-plate owner at all W23 corners for all 15 combinations. Of the 60 component checks, face concrete compression governs at 0.954 under `Crack_SeisX_Soil`. Maximum steel utilization is 0.832 against the 0.85 selection limit. The existing W23 Ø12 through-run at the far column 212 is 24,835 mm long. Its transition back from Ø14 needs a developed, constructible detail that preserves W24–W26.

Use one common set of dedicated transfer dowels through the overlap. Two Ø25 bars per level at ±60 mm develop 1,325 mm into each wall. There are seven levels from −1.31100 to −0.12135 m at 198.27 mm. Five pairs per full metre give 4,908.74 mm²/m. The maximum equivalent transfer bound over both original ends is 941.41 kN/m on W23 under `Crack_SeisX_Soil`. The W22-only bound is 817.81 kN/m. The proposed resistance at the adopted friction coefficient 0.6 is 1,280.54 kN/m. The steel ratio is 0.735. The separate shear bound is 520.68 kN/m against the 1,866.67 kN/m concrete limit. The full-yield dowel bond requirement is 1,322.85 mm. Main web steel is counted separately.

With the original crosstie lattice the added dowels intersect 364 straight stems. In the two 1,325 mm dowel zones, the proposed Ø14 transverse links use 14 alternate main elevations at 99.14 mm. Their nearest clear distance to a dowel is 30.07 mm. The minimum clearance from the dowels to the main cages is 35.83 mm. Final hook paths, link endpoints, the remote bar transition and the soffit load path remain open.

## W23/920 · full-height wall I end

Below −1.500 m the opening has no W22 receiver. The 3.65 m lower band contains 73 Ø12 layers. One further W23 layer at −1.45971 m would have only 34.29 mm clear to the W22 soffit. Return that row inside W23 as well. The other 28 of the 102 W23 layers use the continuous upper detail.

| Integral Ø12 return in plan, measured into W23 from the opening face | Proposed dimension |
| --- | ---: |
| Two straight leg axes from the wall midplane | ±130.33 mm |
| Tangency station / centreline bend radius / inside bend diameter | 250 / 130.33 / 248.67 mm |
| Outer nose cover / side cover | 113.67 / 63.67 mm |
| Full straight bond required / provided on **each leg after the tangent** | 634.97 / 635 mm |
| Minimum reach into the wall at each leg | 885 mm |
| Minimum gap to a noncontact exterior vertical bar | 31.26 mm |
| Two proposed Ø16 vertical trimming bars on the midplane | 180 and 240 mm from the opening |

The 635 mm straight leg has only 0.03 mm above the calculated minimum. Its setting-out length must include the approved bending and placement allowances. The same coordination applies to the 1,325 mm dowels and the 455 mm mat hook.

The U connects the two face bars. A straight crosstie at the 150 mm station crosses the arc on each of the 74 return levels. The lower detail needs a dimensioned replacement link and a bend-bearing and collector-force check. The upper dowel resistance cannot be credited across the free opening.

The native mat at both trimming bars is object 9A, `Foundation_60cm`, top insertion at −5.15 m, underside at −5.75 m, material `Mat` with C35/45 strength. An 850 mm straight trial extends 250 mm beyond its underside. The alternate pair of upright Ø16 bars has opposed 90° hooks across the wall thickness. For a vertical position-II bar the straight development is 604.73 mm and the standard-hook projection requirement is 453.55 mm. Propose 455 mm total projection, 391 mm straight to the tangent, 96 mm inside bend diameter and a 192 mm straight tail. This leaves 145 mm nominal bottom cover and 44 mm clear between the two bars. The 75 mm cover reserve is a proposal. The actual mat reinforcement, bend bearing, upper termination and cage assembly require verification.

For mat 9A the native version-2 shell insertion table contains the top datum of floor F186. Its metadata declares three offset components in metres. The complete unused offset group is suppressed in the native display. On explicit-offset exports the hook check verifies a row for each polygon corner and checks all three components at each corner. A 20 mm displacement in the re-read test held the hook detail.

The development calculations use TS 500 §§9.1.1–9.1.2 and Figure 9.1 with project concrete and steel factors. They retain full position-I development on the horizontal bars. The proposed edge geometry also screens the 150 mm maximum end distance of TBDY §7.6.4. The prospective Ø14/Ø12 remote transition and revised transverse reinforcement still require the applicable splice and confinement verification. [TBDY 2018, §7.6](https://www.afad.gov.tr/kurumlar/afad.gov.tr/2309/files/TBDY_2018.pdf#page=149)

## Two-sided transfer

The meshes share only the top node 697. At the three failing interior elevations there is no same-ID opposite native shell corner. An absent action is recorded as null. The original signed six-component nodal tests retain 0/7 on W22 and 21/35 on W23. The three passing W23 nodes are on the lower free edge.

The calculation samples the unaveraged shell field from the elements immediately above and below each audit elevation. It also integrates the two outward faces over identical tributary strips, splitting at every native element boundary and clipping to the physical overlap. Each integrated vector is expressed in global axes about the audit node. The following FX values in kN are rounded after integration. The ordinary sealed report contains FX, FY, FZ, MX, MY and MZ for each side. Its underlying record also retains element IDs and the one-sided limiting traces.

| Signed combination | W22 at −0.750, W22 face | W22 at −0.750, W23 face | Sum | W23 at −1.71667, sum | W23 at −0.85833, sum |
| --- | ---: | ---: | ---: | ---: | ---: |
| Grav_Service | −30.032 | +13.465 | −16.567 | −31.733 | −30.132 |
| Grav_TempNeg | +173.776 | −184.756 | −10.980 | −6.191 | −8.036 |
| Grav_TempPos | −240.616 | +217.065 | −23.551 | −59.554 | −54.622 |
| Grav_Ult | −45.433 | +21.541 | −23.892 | −45.566 | −43.382 |
| Soil_Ult | −339.960 | +308.504 | −31.456 | −94.970 | −77.469 |
| Soil_Up | −306.310 | +286.975 | −19.334 | −72.839 | −55.821 |
| WGHT | −18.174 | +4.049 | −14.125 | −27.748 | −25.944 |

- At **−0.750 m**, the common strip is [−1.125, −0.375] m. The Soil_Ult native nodal FX residual is −323.604 kN. The two shell fields on the common strip leave −31.456 kN.
- At **−1.71667 m**, the W23 node lies below W22. Its tributary crosses the soffit. Only [−1.500, −1.28750] m of the 0.85833 m tributary has concrete on both sides. Soil_Ult gives +287.783 kN at the native node and −94.970 kN on that common strip.
- At **−0.85833 m**, the common strip is [−1.28750, −0.42917] m. Soil_Ult gives +348.680 kN at the native node and −77.469 kN on the strip.

Both original wall assignments specify rectangular automatic meshing and inheritance of corner restraints (`ADDRESTRAINT Yes`). That option propagates existing corner restraints or constraints to edge mesh points. The separate automatic edge-constraint assignment and its local reactions cannot be identified from this flag. [CSI wall auto mesh options](https://docs.csiamerica.com/help-files/etabs/Menus/Assign/Shell/Wall_Auto_Mesh_Options.htm)

The native nodal test uses the larger of 0.020 kN (or kN·m) and one millionth of the sum of the absolute incident component actions. Recovered shell fields are a separate diagnostic. The archive contains joint forces on elements and shell resultants, with no separately identified generated-constraint forces for these seven combinations. The remaining local balance requires those terms or an independent, complete enclosing free body on the same generation. CSI documents how edge constraints couple nonmatching meshes and affect interpretation of local results. [CSI auto edge constraints](https://docs.csiamerica.com/help-files/etabs/Menus/Assign/Shell/Auto_Edge_Constraints.htm)

## Reproduction

Use the repository interpreter and run `python -B -m tbdy_next.cli run-pipeline --whole-building --case Modal --source <original-run>/input.source --out <new-root>`. Then run `python -B docs/supervisor/audit_20261130/verify_opening_anchorage.py <new-run>`. The verifier reads the signed native arrays independently, integrates linear field forces and quadratic moment arms by Simpson quadrature, checks 42 native node/case records, 112 existing one-sided shell traces and 21 paired strips, and verifies development and selected dimensions. The public verification ledger records the sealed run and report hashes.
