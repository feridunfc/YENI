# G6 same-source replay and request for scoped disposition

The ordinary whole-building CLI replay used the original 61,592,330 input bytes, the Modal case and the archived design selections. The working calculation tree was `618ca9dbdb77d6efaea2ae9bf104b06b18f23679`. Source SHA-256 was `10b2a06edbc656bc6e8972ec542209f8dd904cc9ee088165ab3c92f87a043033` in both runs.

| Evidence | Previous sealed run | Repaired run |
| --- | --- | --- |
| Run | `RUN-6f66a8cfdf804c10903c4605414f07d3` | `RUN-874ab1d306634dde81a11c3ae1434341` |
| Result SHA-256 | `a36e5ea2a166414ae9b61529ca711141433a0fa096f2993fd15f36a70d9f9c94` | `bbb9ae4b73d83468ba1625776e527fb072e4d47aa7c3459881be3146fc0bf750` |
| HTML SHA-256 | `c1ff4573f25f39cab2d8e386fdac602e315c6fc8de1c6f8bdaf6d6bd8f310a3b` | `92c2ccf1189a98e145a69b750042743909f6a3efa2a753afc4a8ec2f8e046685` |
| G6 contract | `2b8b6a9fa45d62ef5404307328da2b314d355c5d17142b78912502a462c8720f` | `cef11d846972ab81c6594afa1b9a9b7455c5b4d04d7bb49fe50398e25a1734b6` |

## Changes to the beam and joint results

An independent comparison reproduced the three ULS ratios before and after repair on each of 180 beams. The frozen population comprised 4,939 physical analysis cuts and 11 assigned combinations. All 93,841 expected force rows were present and consumed.

| Report quantity | Members with a changed ratio | Previous maximum | Repaired maximum | Governing member and cut in the repaired run |
| --- | ---: | ---: | ---: | --- |
| Shear and torsion web compression | 49 | 0.519176 | 0.550807 | 566, Duct_SeisY_Soil, object 0.20 m, element 566-2 I, V2 Min and T Max as a component bound |
| Longitudinal flexure and torsion steel | 18 | 0.995505 | 0.995505 | 809, Grav_Ult, object 7.10 m, element 809-20 J |
| Stirrup shear and torsion steel | 8 | 0.610094 | 0.610094 | 990, Grav_Ult, object 0.40 m, interior of element 990-1 |

All 180 beam ULS evaluations remained within the checked limits. The support and anchorage classifications for 360 ends, the torsion classes, and the four coupling-role results remained stable. Ten special ends still require a headed bar or U-hairpin at the supporting girder. They are both ends of members 377, 563, 578, 803 and 816. The original four foundation confinement failures at C21–C24 still have 600 mm available for an 800 mm continuation. Fourteen wall-coupled columns remain on hold.

| C29 joint | Previous clearance, mm | Repaired clearance, mm | Distinct clashing pairs in the proposed cage | Governing pair |
| --- | ---: | ---: | ---: | --- |
| 40 | +1.0 | −24.5 | 64 | BEAM_788_2 and BEAM_789_2 |
| 6 | +2.0 | −23.0 | 65 | BEAM_533_4 and BEAM_545_2 |
| 25 | +2.0 | −22.0 | 64 | BEAM_361_2 and BEAM_362_2 |

The 12 incident C29 beam ends are held for the proposed detail. Their 12 remote ends retain their anchorage checks. An independent interval-distance calculation on the governing solid segments reproduces each clearance. The candidate cage needs a revised bar arrangement and another geometry and anchorage check.

## Reproduction and supervisor decisions

`tools/compare_g6_runs.py OLD_RUN NEW_RUN OUTPUT.json --wheel-run WHEEL_RUN` produces the private per-beam, per-end and per-joint comparison. Each governing ratio retains the native combination, step, signed force, element, physical station, element station and tie schedule. The ledger contains the test and receipt digests.

The offline suite passed 1,833 Python tests with one platform skip and 12 JavaScript suites. The isolated wheel suite passed 539 tests. In the wheel run without the optional numerical libraries, basement modal period coverage fell from two directions to zero. The identical wheel with NumPy 2.2.6 and SciPy 1.15.3 reproduced the full result SHA-256 in `RUN-dae9a7ff0d904397b824c2a504ea1cdb`. Removing the verified per-run receipt identities and timestamps gave byte-identical printable reports. The CLI projections matched after binding the outer snapshot identities to the same result. The archived HTTP JSON and printable HTML passed G5 replay without recalculation. Both G5 and G6 seals reopened with byte-identical verification records.

The G5 verification retained the accepted GAP-014 and GAP-017 scopes. The repaired G6 contract requests a supervisor decision on the four software repairs and their limited beam ULS evidence. For GAP-011, the proposed C29 cage fails physical clearance. For GAP-012, the C29 incident-end check withholds qualification. The worker recommends retaining **PARTIAL / CHANGES_REQUIRED** for both gaps until revised detailing is independently verified. Engineering release remains **NOT_READY**.

## Reopen the same gates from a later Windows checkout

The archived HTTP replay compares the bytes of 213 Python files and nine configuration files with the sealed method fingerprint. The C104 work branch changes two calculation and reporting files. Its archived G5 HTTP request returns 422 with `REQUESTED_BUILDING_SOURCE_CASE_OR_METHOD_DIFFERS`. The G6 producer also had both LF and CRLF files, including two with mixed endings. A clean Git export can have the same Git tree while producing a different byte fingerprint.

The recovery script reads the published G6 calculation commit `e17c33a400a944063af144e1e1e4604cebd9b5e6`, reconstructs its recorded file endings in a new directory and checks the result with the existing method owner. Run these commands from the repository root with the project's Windows CPython 3.12.10 environment and the private receipt directory available.

```powershell
$producer = Join-Path $PWD '.receipts/g6-recovered-producer'
$run = '.receipts/RUN-874ab1d306634dde81a11c3ae1434341'
.\.venv\Scripts\python.exe -B docs/supervisor/audit_20261130/recover_g6_runtime.py $producer
$previousPythonPath = $env:PYTHONPATH
try {
    $env:PYTHONPATH = Join-Path $producer 'src'
    .\.venv\Scripts\python.exe -B tools/verify_g5_contract.py $run
    .\.venv\Scripts\python.exe -B tools/verify_g6_contract.py $run
} finally {
    $env:PYTHONPATH = $previousPythonPath
}
```

The expected G5 exit code is 0. G6 returns 1 and prints the two C29 holds. Both printed records can be compared directly with the preserved seal.
