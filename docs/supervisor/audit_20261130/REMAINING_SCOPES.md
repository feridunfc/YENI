# Outstanding structural checks on the repaired building run

The source and G4 population are bound to `RUN-874ab1d306634dde81a11c3ae1434341`. The private output from `tools/audit_building_scope.py RUN SPECTRUM_READBACK OUTPUT.json` contains the member IDs, native wall neighbours, directions, spectral exceptions, individual floor objects and signed diagnostic values. The whole-building release remains NOT_READY.

## Opening and basement

In the separately sourced C104 study, the four A/B/C/D mesh projections reproduce the archived design trace. A direct reconstruction from D frame arrays, unaveraged shell-corner actions and moment arms matches 456 assigned frame components and 144 signed section components exactly. At the four matched faces the A/D budget is the greater of 0.05 kN (or kN·m) and 1% of the larger absolute value. Of 76 fields per component, 1 P, 9 V2, 0 V3, 6 T, 40 M2 and 5 M3 meet it. The total is 61/456. The 36 historical whole-wall balances used W22, W23 and their combined enclosure over six signed cases on two meshes.

| Panel | Local evidence | Outstanding calculation or detail |
| --- | --- | --- |
| W21 / 436 | 21/35 interior nodal balances at C104. The proposed bar clearance is −15 mm at 210 and −14 mm at 211. | Common-face mesh demand, transfer and a clash-free developed cage |
| W22 / 437 | Opening seam 1106 lacks a through-column. W22 and W23 share only one native edge node on meshes A and D. | Opposite-side force transfer and continuous or adequately developed seam reinforcement |
| W23 / 438 | Opening seam 920 and proposed exterior vertical bars Ø16 at 100 mm | Closure of the opposite seam action and development along the proposed path |

The sealed original building result also records six individual pressure-panel ends. The balance check below re-evaluates all six stored residual components against their component limits for seven signed load combinations on every interior edge node. Development lengths belong to the proposed horizontal bars in that building result.

| Panel and end | Physical support | Interior node/case balances | Bar | Required position-I development | Specified embedment and disposition |
| --- | --- | ---: | ---: | ---: | --- |
| W21 I | Column 210 | 35/35 | Ø12 | 634.97 mm | 635 mm. The governing proposed bar pair overlaps by 15 mm. |
| W21 J | Column 211 (C104) | 21/35 | Ø12 | 634.97 mm | 635 mm. The two incident dowels overlap by 14 mm. |
| W22 I | Column 211 (C104) | 0/7 | Ø14 | 740.80 mm | 745 mm. The same dowel clash affects this end. |
| W22 J | Opening seam 1106 | 0/7 | Ø14 | 740.80 mm | 0 mm. The receiving reinforcement path is unresolved. |
| W23 I | Opening seam 920 | 21/35 | Ø12 | 634.97 mm | 0 mm. The receiving reinforcement path is unresolved. |
| W23 J | Column 212 | 35/35 | Ø12 | 634.97 mm | 800 mm through the column. The continuous end detail retains its conditional result. |

On the separate A/D study, the largest whole-wall residual was 1.93 × 10⁻⁹ kN in force and 0.000943 kN·m in moment across 36 signed free bodies. The original mesh still has the unresolved node and bar checks above.

The new horizontal refinement of D completed in ETABS 23.2.0 on 30 November at 21:30:41 Istanbul time. W21 went from 206 × 14 to 206 × 28 divisions and W22 from 60 × 8 to 60 × 16 (vertical × horizontal). The archived D and refined exports agree on the W23 assignment and the other physical inputs. The native solver log lists the 15 requested cases, three internal cases and 100 Ritz modes (SHA-256 `493739615d8e4898a8d72fc8df25c851befda26aa5e84b1ab33a26201792b07f`). The interactive client stopped before recording the frame and shell results. The vertical refinement has no analysis request at this checkpoint. The paired convergence calculation is pending.

Recovery uses the established ETABS gateway in the Windows session that owns the private model. The local C104 launcher recognizes the private seed or the marked solved copy, reads the horizontal result and can then submit the vertical copy once. The original EDB and archived D still match their source hashes. Local branch `work/c104-opening-audit` retains the refinement code and the immutable request marker is under `.receipts/g6-worker-20261130/mesh-results/D-refinement/D_horizontal`.

W24–W26 retain their scheduled scopes. Three of the six xP2 panels and 27/30 building wall panels remain scheduled. The repaired building run evaluates both matrix period directions. The Y+ perimeter path from −5.15 to −1.50 m is open. All six project overturning rows remain held, including both base directions at seven of eight pier groups. The period check, enclosure classification, wall-force allocation and local reinforcement each retain their own disposition.

## Coupled wall–frame columns

Native shell edges coincide with 83 of 86 analysis segments on the 14 held columns at +0.00 m. The proposed coupled design method still lacks independently verified critical loads in X and Y with the participating walls, restraints, effective stiffness, creep and varying axial forces. R08 holds both axes on each member.

| Column | ETABS ID | Segments with a shared wall edge / segments | Wall object IDs |
| --- | --- | ---: | --- |
| C20 | 216 | 6/6 | 442, 459 |
| C25 | 221 | 6/6 | 443, 460 |
| C26 | 222 | 6/6 | 459, 464 |
| C31 | 227 | 6/6 | 460, 461 |
| C36 | 234 | 6/6 | 476 |
| C88 | 210 | 6/6 | 436, 442 |
| C104 | 211 | 5/8 | 436, 437 |
| C105 | 212 | 6/6 | 438, 439 |
| C106 | 213 | 6/6 | 439, 440 |
| C107 | 214 | 6/6 | 440, 441 |
| C108 | 215 | 6/6 | 441, 443 |
| C109 | 228 | 6/6 | 461, 463 |
| C110 | 233 | 6/6 | 463, 473 |
| C111 | 241 | 6/6 | 473 |

For Grav_Ult at +0.00 m the sum of frame-member compression maxima is 50,287.929 kN. The known wall-bottom compression is 24,893.253 kN across seven of eight expected pier groups. These figures have different measurement bases. The global stability gate continues to report `STORY_WALL_CRITICAL_LOAD_METHOD_UNSUPPORTED`. C21–C24 (217–220) retain their four foundation confinement failures at 600/800 mm.

## Spectral transfer and demand policy

The two historical ETABS readbacks and the independent 100-mode replay reproduced 4,824/4,824 same-generation scalar controls. The transfer between the original and the private model matched on 4,686/4,824 controls at the original absolute-plus-relative tolerance of `1e-8 + 1e-8 × max(|a|, |b|)`. The 138 exceptions span 34 members and 103 case/cut identities.

| Force component | RSX | RSY |
| --- | ---: | ---: |
| P | 8 | 0 |
| V2 | 0 | 0 |
| V3 | 58 | 0 |
| T | 6 | 6 |
| M2 | 59 | 0 |
| M3 | 0 | 1 |

The largest difference is 0.000001190026 kN·m at member 144, element 144 I, RSX/M2. The engine retains native spectral component bounds. LC_EQX supplies a signed equivalent-static reference. In the separate C104 design trace LC_EQX is absent from the eleven assigned frame combinations. For the building run the SCWB joint-end/direction records comprise 168 low-axial exceptions, 20 sufficient interval checks and 64 scenario evaluations. The alpha owner reports engineering authority DENIED. First-order PMM evaluates 1,206/1,206 stations with formal compliance NOT_PROVEN. The requested project decision is whether the conservative bounds qualify for each consumer. Direction and phase information would be necessary for an alternative using simultaneous components.

## Floor, serviceability and foundation sources

The independent G4 inventory has three storey diaphragms, 84 slab objects, two mat objects and 180 beams. The archived diaphragm table contains 170 nodal force rows. Direct named joint assignments bind 148 rows to D1–D3. The remaining 22 rows are retained separately. At D1 joint 741 the native RSY Max FYDia is −367.0145 kN. At D2 joint 419 and D3 joint 253 the corresponding components are −113.2692 and −113.4299 kN. These are nodal actions. A collector or chord needs a physical force path, design section and resistance. The B2 source scenario continues to exceed its threshold.

| Family and named starting scope | Evidence needed to produce the governing design result | Current evaluated / expected |
| --- | --- | ---: |
| Diaphragm D1, +0.00 m | Generation-bound actions, collector/chord cuts, reinforcement, supports and capacity | 0/3 |
| Slab F15, object 160, +9.00 m, 26.60 m² | Assigned shell bending/shear or design-strip forces, axes, support reactions, punching perimeter, reinforcement and service load cases | 0/84 |
| Mat F185, object 2, 564.44 m², and object 9A | Soil pressures and reactions at matched load steps, applied loads, contact law and allowable pressure, shell actions and RC detailing | 0/2 |
| Beam 566 and the 179 other beams | Applicable service combinations, time-dependent stiffness/loading, displacement and crack-width inputs | 0/180 including serviceability |

The G6 ULS outcome for beam 566 controls combined web compression at 0.550807. That row supplies a verified strength result. The separate building serviceability family remains held. Native diaphragm forces, pier forces and area-spring definitions are present in the original input. It does not contain the required slab/mat shell design actions or the soil contact results.

On 3 December, [V34](../report_sprints/07.md#v34-project) measured the signed contact-pressure field for F186 / 9A under one gravity combination. This supplies the pressure side for one of the two mats. The design acceptance count remains 0/2.

## External B Block reference identity

The Drive inventory includes B Block second-order, overturning and irregularity workbooks. The second-order and irregularity sheets include a +14.5 storey and SPECX_UST / SPECY_UST cases. The overturning data also use SPECX_UST / SPECY_UST. The original building replay uses three diaphragm storeys at +0.00, +4.50 and +9.00 m and the RSX / RSY definitions. The archived spreadsheets provide reference calculation layouts. Transferring their values to the 14 coupled columns or the six overturning checks would require a matching model, force cases and section-cut definition.

Two further B Block calculation and manual-audit workbooks contain the names C104, RSX and RSY. Their beam dimensions also include a +14.5 storey. These workbooks can support layout and method review. A same-generation model identity is still required for numerical transfer.
