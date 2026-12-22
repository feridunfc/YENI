# S2 normative sources — TS500 clause excerpts (AUD-06 / AUD-07 / AUD-08)

Sprint S2 (normative provenance). Supervisor-verified clause excerpts extracted
from the Drive reference PDF. These are the archived normative basis for the three
rule cards `TS500_7_1_K1`, `TS500_11_2_2_ONE_WAY_THICKNESS`,
`TS500_13_3_CRACK_AND_SLS` in `src/tbdy_next/verification/data/RULE_CARDS.json`,
and for the independent reference tests in `tests/test_s2_normative_references.py`.

## Source identity and extraction method

- File: `G:\Drive'ım\TBDY_ENGINE\TS500.pdf` (private reference; never committed).
- SHA-256: `D925114D01A1DE2BAEE63738BC0DA0112B547B58526C3394843C36EE66722D44`.
- Standard: TS 500 / Şubat 2000 (ICS 91.080.40), 87 pages.
- Extraction: stdlib only (`zlib` + regex over PDF content streams; no PDF library
  is installed). Probe and extractor are investigation-only under
  `.receipts/s2_ts500_probe.py`, `.receipts/s2_ts500_extract.py`; full extracted
  text at `.receipts/s2_ts500_text.txt`. Turkish glyphs in the TT1 font were mapped
  for the few letters needed; ASCII clause numbers/identifiers are exact.
- Extraction date: 2026-12-21. This is a source study, not an engineering approval.

## AUD-06 — k1 stress-block factor (TS500 §7.1 + Çizelge 7.1, p.22)

§7.1 permits an equivalent rectangular stress block: block stress `0.85 fcd`,
block depth `a = k1 c`. The standard states the k1 values "çeşitli beton sınıfları
için Çizelge 7.1 de verilmiştir" (are given in Table 7.1 for various concrete
classes):

| Beton sınıfı | C16 | C18 | C20 | C25 | C30 | C35 | C40 | C45 | C50 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| k1 | 0.85 | 0.85 | 0.85 | 0.85 | 0.82 | 0.79 | 0.76 | 0.73 | 0.70 |

**Normative scope:** the table defines k1 ONLY for these nine classes. The standard
does not give a continuous formula. `section_capacity.py::k1_factor` reproduces the
table exactly and, for non-tabulated classes within 16..50 MPa, applies
`max(0.70, 0.85 - 0.006*(fck-25))` (e.g. C28 → 0.832). That continuous interpolation
is an **adopted engineering assumption** (master-handoff F10 continuity request), not
a TS500 clause. Outside 16..50 MPa the kernel raises
`PMM_MATERIAL_OUTSIDE_KERNEL_SCOPE` (explicit HOLD, no invented value).

## AUD-07 — one-way slab minimum thickness (TS500 §11.2.2, p.~57)

§11.2.2 (end, before §11.2.3): "Tek doğrultuda çalışan plaklar için en küçük kalınlık
80 mm dir." Roof slabs / repair-only / cleaning-access slabs may be reduced to 60 mm;
slabs carrying vehicle traffic must be at least 120 mm. The span/thickness ratio must
not be less than:

- Basit mesnetli, tek açıklıklı döşemelerde (simply supported, single span): **1/25**
- Sürekli döşemelerde (continuous): **1/30**
- Konsol döşemelerde (cantilever): **1/12**

**Normative scope:** the standard distinguishes simply-supported (1/25) vs continuous
(1/30) vs cantilever (1/12); it does NOT define a "one continuous support vs two
continuous supports" branch. `slab_thickness.py::one_way_minimum_thickness_mm` accepts
`continuous_supports ∈ {0,1,2}` and returns `max(80, clear/30 if supports else clear/25)`.
Treating `supports=1` identically to `supports=2` (both 1/30) is an **adopted
interpretation** of "sürekli"; the cantilever 1/12 branch and the 60/120 mm special
cases are not implemented in this owner. The 1-vs-2 collapse is flagged as an open
engineering decision (Phase1B reports 20/27 evaluated panels have two continuous long
supports). Missing/ambiguous normative basis stays an explicit HOLD.

## AUD-08 — crack width and SLS limits (TS500 §13.3, p.62–63)

### Çizelge 13.3 — Sehim Sınırları (deflection limits, p.62)

| Eleman ve yeri | Sehim nedeni | Açıklık / Sehim |
| --- | --- | --- |
| Bölme duvarsız çatı elemanları | hareketli yük ani sehim | ℓn/180 |
| Bölme duvarsız normal kat elemanları | hareketli yük ani sehim | ℓn/360 |
| Bölme duvarlı çatı ve normal kat elemanları | ani sehim | ℓn/480 |
| Bölme duvarlı çatı ve normal kat elemanları | sürekli yük toplam + hareketli yük kalan ani sehim toplamı | ℓn/240 |

`slab_serviceability_check` defaults `instant_span_divisor=360`, `total_span_divisor=240`
correspond to the **normal-floor** rows. Which row applies (partition presence, roof vs
floor) is a **project input / adopted applicability assumption**, not a universal default.

### §13.3.2 Eq.(13.5) — crack width (p.63)

For ribbed bars: `w = 1.3 * (At * c)^(1/3) * sigma_s * 1e-5` [mm]. Plain bars: multiply
by 1.7. `sigma_s` is computed from the **unfactored** load (may approximate `0.7 fyd`).
`At` is the effective concrete area per tension bar (Şekil 13.1); for mixed bar diameters
use an equivalent bar count n = total area / largest-bar area. If provided tension steel
exceeds 1.2× the required, w may be reduced proportionally.

### Çizelge 13.4 — Çatlak Genişliği Sınırları (crack-width limits, p.63)

| Ortam | Zmax |
| --- | --- |
| Yapı içi normal çevre koşulları | 0.4 mm |
| Yapı içi nemli ve yapı dışı normal çevre koşulları | 0.3 mm |
| Yapı dışı nemli çevre koşulları | 0.2 mm |
| Yapı içi ve dışı agresif çevre koşulları | 0.1 mm |

`ts500_crack_width_mm` implements the ribbed-bar Eq.(13.5) only (plain-bar 1.7 factor and
the 1.2× reduction are out of its scope). The default `crack_limit_mm=0.30` corresponds to
the "indoor humid / outdoor normal" row; the environment class is an **adopted project
input**. Missing normative basis stays an explicit HOLD.

## Status

Source study complete; rule cards + independent reference tests added. Consumer binding
(making delivered "OK" rows in these families conditional on a rule card, per the S2 gate)
is a separate follow-up step and is NOT claimed here. No production arithmetic was changed
by this source study; sealed results are untouched.

## S3 — Per-storey sway index (TS500 §7.6.2.1 Eq.(7.13), p.24–25)

Extracted from Drive `TS500.pdf` (SHA-256 `D925114D01A1DE2BAEE63738BC0DA0112B547B58526C3394843C36EE66722D44`,
p.24–25, `.receipts/s2_ts500_text.txt`):

- **Per-storey scope:** "İkinci mertebe çözümlemesi yapılmıyorsa, yapının herhangi bir katı
  için taşıyıcı sistemin bütünü gözönünde tutularak hesaplanan duraylılık (stabilite) göstergesi
  aşağıda belirtilen sınırı aşmadığı durumlarda da, o katta yeterli rijitlik bulunduğu ve yanal
  ötelenmenin önlenmiş olduğu varsayılabilir."
- **Equation (7.13):** `φ = 1.5 · (Δi / Vfi) · Σ(Ndi / Li) ≤ 0.05` (non-sway if `≤ 0.05`,
  otherwise sway-permitted).
- **Stiffness and governing load combinations:** "Bu hesaplarda, çatlamamış kesit varsayımı ve
  `Fd = 1.0G + 1.0Q + 1.0E` ve `Fd = 1.0G + 1.3Q + 1.3W` yük birleşimlerinden bulunan değerlerden
  elverişsiz olanı temel alınmalıdır."
- **Independent mixed-storey reference (`G:\Drive'ım\TBDY_ENGINE\example_reports\sway1.docx`):**
  Dir 2 Table 2 reports per-storey classification on a 4-storey building — Storeys 1, 3, and 4
  **Prevented** (`Q = 0.044319, 0.043497, 0.025053 ≤ 0.05`) while Storey 2 is **Permitted**
  (`Q = 0.057094 > 0.05`). Dir 1 Table 1 reports all 4 storeys **Prevented**
  (`Q = 0.010690..0.020036 ≤ 0.05`). This confirms TS500 §7.6.2.1 permits mixed per-storey
  sway classifications; near-limit storeys (`Q ≥ 0.90 × 0.05`) remain explicitly held pending
  engineering review.
