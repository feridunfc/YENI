> **SUPERSEDED — archived 2026-12-20** per `docs/supervisor/AUDIT_20261220_CODE_ARCHITECTURE.md`
> (appendix). Single active-task authority: `docs/supervisor/WORKER_PLAN.json`. Current recipe
> reference: `docs/engineering/reference/recipe_20261118/delivery/RECIPE.md`. Historical
> handoff-r1 content is preserved unchanged below. Still-valid findings (F01, F02, F04, F07,
> F10) and the open F11 model-independence finding are tracked in the audit; stale items
> (COMMIT/PUSH=HOLD policy, old branch/PR/server references, unbuilt target tree) are flagged
> there. Code/test docstring citations still name the root copy; repointing is deferred to the
> S1 digest lane so implementation-hash evidence is handled once, with its own verification.
# YENI / TBDY-Next-Engine — MASTER HANDOFF, MİMARİ ANAYASA VE GÜNCEL ENGINEERING RECIPE

**Sürüm:** handoff-r1 · **Bilgi kesiti:** 14 Kasım 2026 · **Tek ürün:** [`feridunfc/YENI`](https://github.com/feridunfc/YENI)  
**Supervisor disposition:** `CRITICAL_ENGINEERING_BLOCKER / CHANGES_REQUIRED`  
**İşlem politikası:** `COMMIT=HOLD · PUSH=HOLD · MERGE=HOLD` (yeni bir supervisor kararı verilene kadar)  
**Release:** `FORMAL_COMPLIANCE=NOT_PROVEN · ENGINEERING_RELEASE=NOT_READY · PRODUCTION_READY=NO`

> **Bu dosya kod, depoya yama, yeni bir iş paketi veya mühendislik onayı değildir.** Önceki kanonik handoff, gerçek GitHub kaynakları, 73 CHECK reçetesi ve kullanıcı tarafından paylaşılan bağımsız denetim bulguları üzerinde oluşturulmuş tek çalışma sözleşmesidir. Kaynakta doğrulanan, yerel kopyada bildirilen ve henüz bağımsız kabul görmeyen konular birbirinden ayrılır.

---

## 0. Yöneticinin 90 saniyelik özeti

1. **Tek ürün, tek repo, tek çalışma zamanı:** YENI. `TBDY`, `Column`, `Column-Engine`, ETEX, Word/ideCAD/Prota raporları **referans/oracle adayıdır**; hiçbiri yeni paralel ürün veya runtime dependency değildir.
2. **Tek gerçek hedef:** Önceden analiz edilmiş ETABS betonarme modeli → tipli ve izlenebilir kaynak → ayrı Physical/Analysis/Design/Result modelleri → bağımlılıklarca yönetilen TBDY 2018 + TS500 algoritmaları → eksiksiz CheckInstance sonuçları → tek mühürlü RunResult → UI/JSON/HTML/gelecek DOCX/XLSX/PDF.
3. **Bir matematik çekirdeğinin varlığı ürün yeteneği değildir.** CI PASS ≠ kaynak yeterliliği ≠ normatif PASS ≠ engineering READY. Yanlış yük birleşimi, model donatısı ve analiz mertebesi gözlemi tasarımın önünde **yürütme kapısı** olmak zorundadır.
4. **Güncel depo teyidi:** `main=49f25f9a274c3a62d988f853a9e714ec4a7e6ca0`; ileri kod dalı `docs/recipe73-source-dag-20261113=9f87630381deb46e5c6687513ead2db2eaee2d8f`. PR #6 ve #7 açık; #8, #10 ve #11 ileri dala birleşmiş. `main` tüm ileri geliştirmeyi içermez.
5. **Gerçek birinci başarı kriteri:** `kompakt_b.EDB` **127/C88** için modeldeki kaynak donatı/analiz/ComboBook ayarlarıyla hesaplanan tekil, tam, bağımsız doğrulanmış `GOVERNING` normatif durum; öneri donatısı ile gerçek donatı karıştırılmayacak. Sonra 87 kolon, birleşimler, perde/döşeme/temel aileleri.
6. **Şimdilik herhangi bir dalı birleştirmeyin, ZIP yaması açmayın, 8767 yan sunucusu oluşturmayın, 242 kuralın çalıştığını ilan etmeyin.** Sonraki değişiklik için açık supervisor yetkisi, tek source owner, regression ve değişiklik sınırları gerekir.

## 1. Bilginin hukuku: geçerli kaynak, statü ve tarih

**Kaynak yetki sırası:**

1. **Normatif:** TBDY 2018 ve proje için uygulanabilir TS500 baskısı/değişiklikleri; maddelerin özel uygulanabilirlik koşulları ile birlikte.
2. **Model gerçeği:** Aynı ETABS model ve aynı analiz neslinden elde edilmiş, birimi/şeması/nesnesi/kesiti/kombinasyonu tam tanımlı ham kaynak; ETABS tasarım kararı normatif hakem değildir.
3. **Sayısal hakem:** YENI çekirdeğinden bağımsız elle çözüm / test oracle / normatif golden fixture; yazılımın kendi çıktısını tekrar hesaplamak bağımsız doğrulama sayılmaz.
4. **İkincil referans:** Word, PDF, ETEX, ideCAD/Prota çıktıları; algoritma sırası ve beklenen sayısal iddia için kullanılabilir fakat yanlış da olabilir.
5. **Geliştirme kararı:** Supervisor onaylı mimari sözleşme; eski sohbetler, workers veya bir PR açıklaması tek başına bu otoriteyi değiştiremez.

**Kanıt sınıfları:** `GH_VERIFIED` (o HEAD'te kaynak kod), `SOURCE_OBSERVED` (belirli ETABS snapshot'ında ham satır), `USER_REPORTED_LOCAL` (yerel/ZIP denetiminden kullanıcı aktarımı, GitHub'da henüz bağımsız açılmadı), `REFERENCE_PROVISIONAL` (Word/PDF veya şartname yorum ihtilafı), `NORMATIVE_VERIFIED` (madde ve uygulanabilirlik teyitli), `ENGINEERING_ACCEPTED` (norm + kaynak + solver + bağımsız oracle + supervisor).

**Önemli tarihler ve depo sınırı:**

| GitHub referansı | 14.11.2026 doğrulanan durum | Mimari rol | Karar |
|---|---|---|---|
| `main` | `49f25f9...`; VS06 ürün çizgisi | mevcut kabul edilmiş temel | **KORU / DOKUNMA** |
| `docs/recipe73-source-dag-20261113` | `9f876303...`; 102 `src/tbdy_next` Python dosyası ve gelişmiş kolon/engine modülleri | *ileri kod kanıtı*, nihai release değil | **READ-ONLY PIN** |
| [PR #6](https://github.com/feridunfc/YENI/pull/6) | Açık, VS07–VS25 | kolon PMM, kapasite, SCWB adayları | bağımlılık ve kabul denetimi |
| [PR #7](https://github.com/feridunfc/YENI/pull/7) | Açık, R00–R03 recovery | source/identity/ComboBook araştırmaları | bağımlılık ve kabul denetimi |
| [PR #8](https://github.com/feridunfc/YENI/pull/8) | İleri dala merge | R07/R09 live-column, story P–Δ referans çekirdeği | yazılım entegrasyonu ≠ uygunluk |
| [PR #10](https://github.com/feridunfc/YENI/pull/10) | İleri dala merge | `GLOBAL_SECOND_ORDER` ETABS→engine source-numeric bağlantısı | canlı kabul bekliyor |
| [PR #11](https://github.com/feridunfc/YENI/pull/11) | İleri dala merge | sağ işlem/hata konsolu, ETABS birim teşhisi | UI/CI kabulü; canlı E2E değil |

**İki ayrı dünya:** GitHub'da görülen ileri dal ağacı ile `YENI_R07_R09` gibi **yerel, ZIP üstüne açılmış** çalışma dizinleri aynı şey değildir. GitHub'da görülen dalda rapordaki iç içe `YENI_R07_R09/src` veya `8767` sunucu dosyaları tespit edilmedi. Yerel gölgeleme tespiti ancak o yerel ağaç incelendiğinde kanıtlanır; depoda olmayan dosyayı depodan silme.

## 2. Kapsam ve kesin dışlamalar

**Birinci ürün sınırı:** Modern, uygulanabilir TBDY 2018 + TS500 betonarme bina postprocessor/tasarım aracı; ETABS modeli **yeniden çözülmez**. Mühendislik gerekçesiyle yeniden analiz gerekiyorsa `REANALYSIS_REQUIRED` üretir, başka araçta analiz yaptığını iddia etmez.

**Gelecekteki aileler:** taşıyıcı sistem, kolon, kiriş, düğüm, perde, döşeme/diyafram, temel/zemin. Bazı ailelerin kaynakları bulunmazsa `NOT_PROVEN/NOT_IMPLEMENTED` statüsüyle görünür; yerlerine hayalî FE sonucu veya kullanıcı seçilmemiş donatı geçmez.

**Yasak dönüşümler:**

- Farklı vakaların `Max(P), Max(M2), Max(M3)` değerlerinden fiziksel eşzamanlı vektör uydurma.
- Modelin `GetModelIsLocked()` durumunu analiz nesli doğruluğu sayma.
- `DesignRebarTemplate` → `SelectedRebar` / `AsBuiltRebar` örtük dönüşümü.
- `FrameObj/I/J` fiziksel boyu ile `ElmSta/ObjSta` sonuç aralığını veya `ln`, `lk`'yi özdeş kabul etme.
- Fiziksel `Story` adını sayı kabul etme; `Zemin`, `Story1` gibi etiketlerde çalışabilmeli.
- PDF/Word sonuçlarını ETABS'taki başka bir fiziksel modele kimliksiz birleştirme.
- Varsayımsal `LC_WDL` kiriş yükünden kesin dolgu duvar alanı yaratma.
- FCR paydasından eksik veri veya başarısız elemanı çıkarma; `NOT_APPLICABLE` için olumlu yokluk kanıtı gerek.
- Rapor ve UI'da alternatif hesap fonksiyonu kullanma; rapor yalnız RunResult projeksiyonudur.

## 3. Üç ağaç, dört model, bir çalışma zamanı

### 3.1 Fiziksel Model Tree (ETABS'ta ne var?)

```text
ProjectModel (physical_model_id, model_content_hash)
├── Towers / Basement / Base
├── Stories (story_uid, display_label, elevation_m, height_m)
│   ├── Diaphragm and slab polygons / openings
│   ├── Frames
│   │   ├── Columns (Obj, I/J, section, orientation, physical faces)
│   │   └── Beams   (Obj, I/J, section, orientation, physical faces)
│   ├── Walls (Area segment, opening, pier assignment, boundary)
│   └── Joints / supports / springs
├── Material and section assignments
└── Reinforcement source descriptions (TEMPLATE / OBSERVED / SELECTED distinct)
```

Fiziksel kat sıralaması `Tower and Base Story Definitions.BSElev` + `Story Definitions.Height` ile, kat adları bağımsız olarak türetilir. Eğimli/döndürülmüş kiriş ve kolonlar gerçek 3D nokta vektöründen eksen dönüşümü alır.

### 3.2 Analysis Tree (hangi kaynaktan, hangi kesitte, hangi durum?)

```text
AnalysisModel
├── AnalysisGeneration [generation_id?; NOT_PROVEN if unavailable]
├── CaseBook (static, modal, response-spectrum, nonlinear, P-Delta)
├── ComboAST (operator, child cases/combos, factors, case-role provenance)
├── MassSource / StoryMass and spectra (DD-2, DD-3)
├── PhysicalObj ↔ AnalysisElement [mesh and end offsets]
├── SourceTable[table_key, fields, units, sha]
└── Force/DisplacementState
    ├── PhysicalStaticForceState (P,V2,V3,T,M2,M3 SIGNED, same case/step/station)
    ├── SpectralComponentEnvelope (Max/Min statistical scalar NOT concurrent)
    └── CodeDesignDemandCandidate (explicit code sign/operator policy, UNAPPROVED)
```

`AnalysisGeneration`, `SourceRunId`, `ModelFileSHA`, `AnalysisCase` farklı kavramlardır. Birinin hash'i diğerinin mühendislik onayını vermez.

### 3.3 Design Tree (ne tasarlandı, ne yalnız önerildi?)

```text
DesignModel
├── ApprovedProjectBasis (BKS, DTS, BYS, DD, R, D, I, n, soil, systems)
├── ApprovedModelProfile / approved? (frame, wall, slab, diaphragm, reinforcement roles)
├── ComboBook / validated? (G/Q/E, D*E, seismic directions, demand role)
├── DesignDemand [same-run, applicable load combinations, signed / derived]
├── DesignIteration (bounded, one owner)
│   ├── ColumnProposedCages[] → SelectedCage? → PMM / Pδ / Ve / confinement
│   ├── BeamProposedCages[] → SelectedCage? → Mr(+/−) / Ve / anchorage
│   ├── SCWB (joint, axis, sign, governing Nd, beam/column faces)
│   └── α_i → demand redistribution → invalidate dependent checks
├── Walls / CouplingBeam design states
└── Slab / Diaphragm / Foundation design states
```

Bir donatı kafesinin `PROPOSED` olması ona `CONSTRUCTIBLE`, `SELECTED`, `AS_BUILT`, `CODE_PASS` veya `ENGINEERING_RELEASE` yetkisi vermez. Etriye/çiroz geometrisi enine donatı tasarımının ayrı zorunlu nesnesidir.

### 3.4 Result Tree (hangi denetim gerçekten yapıldı?)

```text
SealedRunResult (run_id, source/model/plan/method hashes)
├── Model-level gates (source, units, analysis, project parameters)
├── Building: MODAL / BASE_SHEAR / A1,A2,A3,B1,B2,B3 / drift / PΔ
├── Columns: member → case → station/face → axis → cage → rule result
├── Beams: member → face → sign → cage → rule result
├── Joints: joint → axis/sign → SCWB/Ve/panel/shear/rebar
├── Walls: segment/pier/cut → N/M/V/φ/confinement
├── Slabs/Diaphragms: shell force/section/check
├── Foundations: contact/soil/cut/RC check
└── ReleaseGate / full FCR / missing reasons / oracle comparison
```

**Check ağacı = fiziki eleman ağacı değildir; hesap DAG'ı = sonuç ağacı değildir.** UI bu üçünü ayrı gösterir; hepsinin kimlik kökeni aynı source snapshot'a bağlanır.

## 4. Tek mühendislik akışının durdurulamaz sözleşmesi

```text
1. CHECK seç veya FULL RUN başlat
2. Mevcut ETABS/SQLite kaynak kimliğini sabitle (read-only)
3. Schema + units + table rows + locked state + selection restore doğrula
4. Physical census + analysis element/station/step referanslarını bağla
5. ModelProfile + ComboBook + AnalysisGeneration kapılarını değerlendir
6. CheckInstance paydasını (physical subject × case × axis × sign × station) DONDUR
7. Source/Derivation/Check dependency DAG'ını topolojik sırayla YÜRÜT
8. Etkin ve geçerli kuralı hesapla; eksik/bozuk girdiyi gerekçeyle bloke et
9. DesignIteration gerekiyorsa sınırlı aday döngüsünü tamamla veya NO_FEASIBLE
10. Bağımsız oracle + tolerans + negatif test + kaynak lineage uzlaştır
11. Tek mühürlü RunResult'u kaydet; FCR tamlığını hesapla
12. UI / JSON / HTML / DOCX / PDF / XLSX yalnız RunResult'u SUNSUN
13. Supervisor yalnız ENGINEERING_ACCEPTED kapılarını ayrı açsın
```

**Kritik:** Yukarıdaki 7. adım bugün tamamlanmış değildir. `compiled_dag.py` 94 düğümün sırasını/aday paydasını doğrular fakat `execution_authority=DENIED` konumundadır ve tek canlı `web.py` akışını yürütmez. Proje bu merkezi çekirdek olmadan *engine* olarak kabul edilmeyecektir.

### 4.1 Tek hesap sahibi ilkesi

| Sorumluluk | Hedef tek owner / mevcut aday | Yasak ikiz |
|---|---|---|
| ETABS COM transaction | `live_etabs.py` + mevcut generic gateway | ikinci attach/sunucu/capture motoru |
| Kaynak kimliği/units/stations | Source Ledger + typed model adapters | her modülde kendi parser'ı |
| DAG yürütmesi | `RegulatoryCompiler`'ın **yürütülebilir, review edilmiş** halinin tek sahibi | 94+30 yeni paralel DAG |
| Kesit strain-compatibility | `column_engine/section_capacity.py` | ikinci PMM solver |
| TS500 k/ln/Nk/β | `ts500_column.py` + authorized local-second-order owner | R08 adıyla ikinci denklem |
| Bina P–Δ gösterge | `engineering/story_pdelta.py` | `story_second_order.py` içinde ikinci θ formülü |
| Kolon canlı kaynak uyumu | `engineering/live_column.py` | `tools/r21_...` içindeki ikinci normatif karar |
| Kolon/kiriş kafesi | tek design candidate/selection service | kök dosyaya 16Φ24 sabit enjekte etme |
| Kontrol kaydı | `CheckResult/RunResult` ve canonical ID | UI'da ayrı sonuç üretimi |
| Rapor | `reporting.py` proje sonucu projeksiyonu | exporter içinde ikinci solver |

**Mevcut modüller çalışma sırasında ikinciye dönüştürülmeyecek:** mimari göçte compatibility adapter geçici olabilir, ama hangi kodun kuralı hesapladığı tek ve testle sabittir.

## 5. Birimler, eksenler, kesit kimlikleri ve kaynak ömrü

**Etabs domain:** kaynaktaki literal ünite + metadatası, kullanıcı birimleri değişebilir. Gerekli adapter işlemlerinde `GetPresentUnits()==6` (kN–m–°C) kontrollü okunur; kullanıcı modelinin birimleri sessizce değiştirilmez. **Kernel:** N–mm–MPa; **mühendislik domain:** kN–cm–MPa (kontratlı); **UI:** kN–m. `Length`, `Area`, `Force`, `Moment`, `Stress`, `StationRef` birimleri boyutlu değerlerdir.

**CSI geometri sözleşmesi (repo kodunda doğrulandı):** `local_dimensions(native_T2, native_T3) = (extent_along_local2=T3, extent_along_local3=T2)`. Dönüşüm **yalnız bir kez** yapılır. `M2` çevresindeki eğilmenin ilgili boyutu ile `M3` çevresindeki eğilmenin ilgili boyutu kod örnekleri `300×800` gibi eşit olmayan kesitte test edilir. Fiziksel section orientation ve ETABS `Angle` açıkça bağlanır.

**StationRef:**

```text
StationRef(
  physical_obj_id, analytic_elm_id,
  object_station_m, element_station_m,
  end_role = I|J|TOP_FACE|BOTTOM_FACE|INTERIOR,
  section_face, case_id, step_type, step_num,
  local_axes_revision, source_units, analysis_generation?
)
```

`127/C88`: gözlenen fiziksel I–J 4.50 m, J uç ofset 0.70 m, kaynak istasyonları 0.0/1.9/3.8 m. **3.80 m sonuç aralığı otomatik TS500 serbest boyu değildir.** COM ikili float eşitliği yerine, tipli konum + açık tolerans ve tekil eşleşme kullanılır; tolerans yakın başka istasyonu seçme izni vermez.

**İki tür hash:** `capture_receipt_sha` (tam fiş, timestamp dahil; farklı yakalamada farklı olması doğaldır) ve `semantic_source_sha` (kaynak satırlarının/profilin anlamca deterministik özeti, timestamp hariç). İkincisi cache/replay kimliğidir, birincisi denetim kaydıdır. `captured_at_utc` alanını tüm hash'lerden çıkarmak veri saklama fişinin bütünlüğünü zayıflatır.

## 6. Kaynak aileleri, veri bankaları ve veri statüsü

| Sınıf | Kaynak / bilinen kapsam | Hangi sonuca yetki verir? | Kesin sınırlama |
|---|---|---|---|
| ETABS 13 Kasım CAPTURE | 87 kolon, 180 kiriş, 267 fiziksel frame; 453.985 native force satırı ve 175 şema önceki arşiv denetiminde raporlandı | source-presence, exact statik replay, section/geometry özellikleri | manifest `complete=false`, generation `NOT_PROVEN`; bütün load case/kesit paydasının tamamı değil |
| `kompakt_b.EDB` 127/C88 | tek örnek canlı `LC_DL`, `Grav_Ult`; I/J+offset; önerilen 16Φ24 | tek kolon kaynak-nümerik örneği | gerçek tasarım/selected cage/ikinci mertebe `NOT_PROVEN` |
| ETEX WGHT/RSX/RSY | `WGHT` taban FZ=4368.9334 tonf; RSX FX=356.2572 tonf; RSY FY=348.3959 tonf | source-arithmetic ve β/θ referans kıyası | model/source birimi ile kütle source eşdeğerliği ve bütün kat Δ tanımı ayrıca |
| 12 Kasım 87 kolon ZIP | 0 force row denetim raporunda | kimlik/metadata gözlemi | 13 Kasım kuvvetlerinin yerine geçmez |
| PDF **V2 canonical** | 3 fiziksel PDF modeli/716 sayfa/467 fixture (412 printed, 55 derived) | basılı hedef/bağımsız aritmetik golden | ETABS ile otomatik model join'i yok |
| PDF V3 alternate | aynı 3 model için farklı çıkarım/504 fixture | ek oracle adayı | V2 467 + V3 504 **iki fiziksel veri evreni sayılmaz** |
| Birleşik ETABS+PDF SQLite | iki ayrı namespace, `model_join_policy` | hızlı offline araştırma | ayrı modellerin N/M/PMM satırlarını karıştırma |
| 73 eski CHECK | 73 ID, bağımsız işlem tarifi | inceleme, owner mapping, test planı | 73 normatif PASS değildir |
| 94 node DAG | 16 gate + 10 derivation + 32 regulatory + 36 design (68 aday check) | dependencies/plan/FCR candidate | canlı yürütme/release yetkisi yok |
| 242 atomic recipe | 242 aday; 189 tam hüküm uzlaştırılmamış, 53 kısmen gözden geçirilmiş | uzun vadeli rule-card kataloğu | 242 executable checked claim yok |

**Kaynak almak için beş soruluk reçete:** (1) hangi davranış? (2) hangi tipli veri şart? (3) hangi gerçek satır elimizde? (4) formül, branch ve eşzamanlılık nasıl? (5) hangi sonuç ve hangi kapı? Tarihsel 73 CHECK belgesindeki `K / D / A / M / Y` (Kaynak / Derive / Aday / Mühendislik kararı / Yeni analiz) yolu korunur.

**Kaynak kurtarma kuralı:** yeni ETABS capture ancak mevcut snapshot/generic gateway gerçekten gereken alanı sağlayamıyorsa talep edilir; yeni capture **yeni analiz gerçekleştirilmiş** demek değildir. Aynı metaverinin tekrar tekrar alınması tamamlanma yüzdesi değildir.

## 7. CheckResult, yürütme otoritesi ve FCR

```text
CheckInstance {
  check_instance_id: canonical_rule_id + subject_id + grain + case/axis/sign/face,
  rule_ref: standard + edition + clause + equation + method_revision,
  source_ref: model_sha + analysis_generation_id? + capture_sha + table/row_refs,
  physical_ref: story_id + member_id + joint_id? + section_station + end_role,
  demand_ref: case_id + combo_ast_hash + step_type + step_num + sign_policy,
  design_ref: design_scenario_id + selected_cage_revision?,
  required_inputs, available_inputs, derivations, missing_inputs,
  units, formulas, intermediate_numbers, value, limit, ratio, tolerance,
  data_status: COMPLETE|PARTIAL|MISSING|CONFLICT|INVALID_SOURCE,
  numeric_status: SOLVED|UNRESOLVED|NOT_RUN,
  applicability: APPLICABLE|EXEMPT_BY_CODE|UNKNOWN,
  engineering_decision: PASS|FAIL|NOT_APPLICABLE|NOT_PROVEN|REANALYSIS_REQUIRED,
  reason_codes[], independent_oracle_ref?, result_hash, engineering_release
}
```

**Durum semantiği:**

- `PASS`: *ilgili fiziksel ve yükleme nüfusu tamam*, uygulanabilir norm doğru, sayısal kıyas kanıtlı, bağımsız oracle ve gereken upstream kapılar kabul edilmiş.
- `FAIL`: uygulanabilir kuralın **yeterli kanıtla** koşulu sağlamaması; ör. seçilmiş gerçek donatı oranı minima altında ise bu elemanın `FAIL`i başka `NOT_PROVEN` tarafından maskelenmez.
- `NOT_APPLICABLE`: gerçek fiziksel yokluk veya şartname istisnası kanıtlı. “Satır yok” otomatik `N/A` değil.
- `NOT_PROVEN`: hesap potansiyel olarak mümkün ama kaynak, norm branch, kapsam, kimlik veya bağımsız oracle eksik.
- `REANALYSIS_REQUIRED`: deprem tasarım analizi kurulumu/geometrisi/yöntemi yeni çözüm gerektiriyor; old results **yanlışlıkla** tasarımda kullanılmaz.
- `BLOCKED`: *execution* durumu; kullanıcıya tüm reason codes gösterilir, sayısal `FAIL` ile karıştırılmaz.

**FCR invariant:** 

\[
N_{expected}=N_{pass}+N_{fail}+N_{not\_proven}+N_{not\_applicable}+N_{reanalysis\_required}
\]

Her `CheckInstance` tam bir kez sayılır; sadece kapsamı gerçekten doğrulanmış `PASS`lar engineering release değerlendirmesine girer. `numeric_status=SOLVED`, `engineering_decision=PASS` anlamına gelmez; ancak çözülmüş ve kanıtlı **FAIL** hiçbir zaman toplu `NOT_PROVEN` etiketiyle gizlenmez. Aynı source/cage/method revizyonunda bütün UI ve rapor çıktıları bire bir eşleşir.

**DAG runtime şartı:** statik 94 node katalog/kontrol isimleri authoritative runtime değildir. Yürütücü `feature availability`, typed input, source generation, required checks ve artifact versions üzerinden topolojik wave'ler çalıştırır. Değişen kiriş/kolon kafesi revizyonu ilgili downstream SCWB/Ve/joint kontrollerini geçersiz kılar; cache invalidation branch'leri test edilir.

## 8. Hesap evreleri ve geri besleme akışı

```text
SOURCE / IDENTITY (R00–R03)
  → SEISMIC BASIS (R04–R06): mass, modal, spectrum, VtE, βtE, drift, irregularities
  → DESIGN DEMAND: G,Q,E case AST, signed static, spectral policy, analysis order
  → FIRST SECTION / BEAM AND COLUMN CANDIDATE CAGES
  → GLOBAL SECOND ORDER P–Δ (story) + LOCAL P–δ (per member, 2 axes)
  → strain-compatible PMM / beam face Mr / member shear
  → JOINT: SCWB axis+sign, story α, capacity shear Ve, ties/confinement
  → redo affected demands/cages until FIXED_POINT or NO_FEASIBLE_CANDIDATE
  → wall/shear/φ same-cut and slab/foundation as separately accepted families
  → independent golden + FCR + engineering release
  → report-only
```

**Yineleme (DAG'da sahte döngü değil):** `DesignIteration` adında sınırlandırılmış, tek revision sahibi state machine: `propose→validate_geometry→compute_capacity→global/local demand→PMM→SCWB→alpha→Ve→ties/joint→reevaluate`. Gereken her değişiklikte `cage_revision` artar, bağlı sonuçlar invalid olur. İterasyon taşarsa `NO_CONVERGENCE` veya `NO_FEASIBLE_CANDIDATE`; rastgele ilk PASS seçilmez.

## 9. Güncel 73 CHECK — **hesap tarifleri**, uygulanmış kontrol listesi değil

Aşağıdaki harita, repo içindeki 13.11.2026 `RECIPE73_YENI_INTEGRATION` kaydına dayanır. Her satırda **kural → asgari kaynak/feature → beklenen algoritma/karar** verilmiştir. Kodun var olup olmadığı veya formal PASS hiçbir satırda otomatik varsayılmaz. `LEGACY73:CHK-108` ile `LEGACY242:CHK-108` eşitlenmez; kanonik IDs `standard:clause:rule:scope:revision` üzerinden tutulur.

### 9.1 Kaynak ve ilk geometri/malzeme (15 CHECK)

| ID | Fiziksel/algoritmik anlam | Asgari veri → hesap → kapı |
|---|---|---|
| `SRC-001` | ZIP/source bütünlüğü | manifest + SHA/entry/size → byte-level doğrulama → değişmiş kaynak `INVALID_SOURCE` |
| `SRC-002` | model kimliği ve birim | model/hash/lock/unit before-after → değişmezlik → analiz generation ayrı |
| `SRC-003` | tam frame sonuç nüfusu | physical frame roster ↔ Obj/Elm sonuçları → 267 beklenen eleman gibi doğru payda; Null Line ayrı sınıf |
| `SRC-004` | analiz nesli | model analizi/run serial/sonuç case identity → same-generation evidence → yoksa tasarım `BLOCKED` |
| `SRC-005` | ComboBook ve aritmetik replay | ComboAST + static signed row → Linear Add/operator replay → spektral Max ayrı tip |
| `CHK-001` | alt beton dayanımı | kullanılan betonarme malzeme ↔ eleman → fck alt koşulu (uygulanabilir kategoriyle) |
| `CHK-002` | üst beton dayanım aralığı | atanmış beton fck + taşıyıcı rol → uygun sınıf/kısıtlama, tanımlı ama kullanılmayan malzeme dışarı |
| `CHK-003` | kolon minimum boyutu | section geometry/shape → küçük kenar/çap normatif alt sınırı |
| `CHK-004` | TBDY kolon eksenel sınırı | ilgili tam G+Q+E Ndm, fck, Ac → `Ndm/(0.40 fck Ac)` uygun şartlarda ≤1 |
| `CHK-005` | TS500 kolon eksenel sınırı | seçilmiş tasarım Nd, fcd, Ac → `Nd/(0.90 fcd Ac)` uygun şartlarda ≤1; 0.8N0 ile KARIŞTIRMA |
| `CHK-006` | modal kütle katılımı | case/mode/UX/UY/modal mass → %95 ve >%3 modların yönteme uygun dahil edilmesi |
| `CHK-007` | ilk kesit PMM ve donatı adayı | aynı signed Nd/M2/M3 + gerçek kesit + öneri cage → strain compatibility; tasarım PASS değildir |
| `CHK-009` | boyuna donatı oranı ve source statüsü | ETABS template/selected/as-built ayrı → her birinin `As/Ac` ve uygunluğu; kimliksiz actual varsayma |
| `CHK-010` | story drift feature | aynı koşunun Story Drifts/Joint Disp + hi → tipli Δ, residual ve kaynak-vaka bağlamı |
| `CHK-011` | tasarım spektrumu | Ss/S1/Fs/F1, SDS/SD1/TA/TB/TL, R/D/I → Sae/Ra/SaR sayısal replay; model basis ayrı |

### 9.2 Bina, modal, düzensizlik ve sistem (14 CHECK)

| ID | Fiziksel/algoritmik anlam | Asgari veri → hesap → kapı |
|---|---|---|
| `CHK-101` | deprem kütlesi ve ağırlık | `Mass Source`, özkütle, G+nQ, story mass → kütle kaynağı + ölü/hareketli yük rolü uzlaşması |
| `CHK-102` | yönlü modal periyot | modal T/f/ω + sistem ve Hn → X/Y baskın modlar, ampirik sınır applicable ise |
| `CHK-103` | eşdeğer deprem taban kesmesi | mt, SaR(Tp), min bound, I/R/D → `VtE` ve kat kuvvetlerine dağıtım |
| `CHK-104` | RSA taban kesmesi ölçekleme | RSX/RSY base shear + VtE + düzensizlik → `βtE` ve seçilen γE normatif dalı; eksik source `BLOCKED` |
| `CHK-105` | etkin göreli kat ötelemesi | Δred, R/I, λ(DD3/DD2), dolgu rolü, κ, hi → λδ/hi ve doğru sınır/istisna |
| `CHK-106` | A1 burulma | aynı vaka/kat/yön/±eksantrisite Δmax/Δort → ηbi, eşiği aşan sayısal düzensizlik |
| `CHK-107` | A2 döşeme süreksizliği | kat floor polygon/holes/in-plane aktarım → boşluk/topoloji/kuvvet yolu |
| `CHK-108` | A3 **planda çıkıntılar** | plan Lx/Ly ve ax/ay → ilgili boyutsal oran; `storey discontinuity` alias yanlış |
| `CHK-109` | B1 zayıf kat | Aw, Ag, Ak, dolgu ve X/Y → `Ae=Aw+Ag+0.15Ak`, kat komşu oranları, normatif branch |
| `CHK-110` | B2 yumuşak kat | Δort/hi, iki komşu, aynı deprem vakası → ηki, >2 düzensizlik ve yöntem yaptırımı |
| `CHK-111` | B3 **düşey taşıyıcı eleman süreksizliği** | Column/Wall/Beam/Joint 3D topoloji → düşey yük yolu ve yasak/özel dal; `mass irregularity` alias yanlış |
| `CHK-112` | global devrilme/perde payı | story Fi·Hi, frame/pier aynı taban kesiti → Mo ve perde katkısı; mesnetle double count yok |
| `CHK-113` | global ikinci mertebe θII | aynı source run Δort, Σwi, Vi, hi, R/D/Ch → θII ve gerekli P–Δ davranışı |
| `CHK-114` | temele yük aktarımı | Base/Joint/Pier/Frame reaksiyonları + fiziksel taban kesiti → ΣF/ΣM dengesi; zemin dayanımı değil |

### 9.3 Kolon, narinlik, donatı, kesme ve SCWB (15 CHECK)

| ID | Fiziksel/algoritmik anlam | Asgari veri → hesap → kapı |
|---|---|---|
| `CHK-115` | TS500 minimum dışmerkezlik | eksenlere doğru bağlı kesit boyutları → `emin=15+0.03h` mm ve basınç moment talep tabanı |
| `CHK-116` | serbest boy ve narinlik | fiziksel mesnet/kolon yüzleri, hi/offset/IJ → `ln` ve yönlü `i`; ObjSta=ln değildir |
| `CHK-117` | etkin boy katsayısı | üst/alt joint kiriş/kolon EI/L, sway ve uç restrain → k2/k3 ve `lk=k·ln` |
| `CHK-118` | global P–Δ sahipliği | story θII, analizde gerçekten uygulanan P–Δ/βII → double counting engelle |
| `CHK-119` | yerel P–δ/moment büyütme | Nd, ikili işaretli uç M, k, lk, EIeff, creep, Nk, Cm, β/βs → TS500 branching |
| `CHK-120` | nihai iki eksenli PMM | onaylı design Nd/M2/M3, e_min, 2. mertebe, `SELECTED_CAGE` → tüm load/cut state yüzeyleri |
| `CHK-121` | boyuna donatı detayları | gerçek/proposed seçili kafes, bar merkezleri, örtü, temiz açıklık, kenetlenme/bindirme |
| `CHK-122` | kolon sarılma bölgesi | serbest boy, yüzler, en büyük kesit boyutu ve code branch → sarılma uzunluğu |
| `CHK-123` | etriye/çiroz topolojisi | tüm etriye ayakları/cross-ties, çap, kol yatay mesafesi, düşey s → 3D/yönlü detay kontrolü |
| `CHK-124` | enine donatı Ash | Ac/Ack/bk, Nd, fck, fywk, s, kol sayısı ve tasarım çelik alanı → Ash_required/provided |
| `CHK-125` | SCWB | joint full roster, kiriş Mr(+/−), kolon Mr(Nd), yön/işaret → ΣMr_col/ΣMr_beam ve istisnalar |
| `CHK-126` | kolon kapasite kesmesi Ve | seçilmiş donatıdan kolon/kiriş momentleri, net serbest boy, yük kombinasyonu → Ve |
| `CHK-127` | kolon kesme dayanımı | Ve,Vc,Vw,Vr, Nd, s/Asw ve special region → Ve≤Vr + detay branch |
| `CHK-128` | düğüm paneli kesmesi | same joint/face, Vj, bj,h, confinement/anchorage → talep/kapasite + etriye |
| `CHK-129` | yakınsamalı kolon tasarımı | Pδ/PMM/SCWB/α/Ve/tie bağımlılık döngüsü → fixed point ya da NO_FEASIBLE_CANDIDATE |

### 9.4 Kirişler (10 CHECK)

| ID | Fiziksel/algoritmik anlam | Asgari veri → hesap → kapı |
|---|---|---|
| `CHK-130` | kiriş fiziksel geometri/uygunluk | I/J, true ends, section, eksen ve Nd rolü |
| `CHK-131` | kiriş eğilme | doğrulanmış tasarım M, kesit, As/As', fcd/fyd → gerekli As |
| `CHK-132` | üst/alt seçilmiş kiriş donatısı | üst-alt bar sıra/katman/çap, örtü → tek/çok sıra gerçek yerleşim |
| `CHK-133` | kiriş donatı alt-üst/detay | Asmin/Asmax/çekme-basınç/mesnet devamlılığı normatif dalı |
| `CHK-134` | kiriş uç Mr(+/−) | **selected** gerçek donatı ve fiziksel mesnet yüzü → signed kiriş moment kapasitesi |
| `CHK-135` | kiriş kapasite kesmesi | Vdy, Mpi/Mpj, ln, iki deprem işareti → Ve |
| `CHK-136` | kiriş etriyesi | Ve/Vr, Asw/s, sarılma boyu, s/kol geometrisi |
| `CHK-137` | kiriş burulması | T,V, etriye/uzunlamasına donatı → birleşik torsion/shear check |
| `CHK-138` | çatlama/sehim | G/Q service, Ieff, kalıcı yük/creep, seçili donatı → sehim ve sınırlama |
| `CHK-139` | kenetlenme/süreklilik | uç yüzü, bar devamı, bindirme/ankraj, deprem özel detayları |

### 9.5 Perde, bağ kirişi, düğüm/topoloji (9 CHECK)

| ID | Fiziksel/algoritmik anlam | Asgari veri → hesap → kapı |
|---|---|---|
| `CHK-140` | perde segment↔pier eşleşmesi | Area/Wall polygon + Pier ID + same cut, openings |
| `CHK-141` | perde eksenel-eğilme | doğrulanmış N–M, sınır/web donatısı → PMM |
| `CHK-142` | perde kritik bölge/sınır | Hw/Lw/t/Hcr, actual ends ve norm branch |
| `CHK-143` | perde yatay/düşey donatı | gerçek seçilmiş web/boundary kafesi, min/max, bindirme |
| `CHK-144` | perde kapasite ve kesme | yönlü Vd, Md, Mpt, D, βv, Vr, Ve, same-cut |
| `CHK-145` | bağlı kiriş | açılma geometri, link beam kuvveti, diyagonal/özel donatı |
| `CHK-146` | kat kesmesi/perde φ | bütün frame/wall/pier eş kesit altı signed shear ve de-duplication |
| `CHK-147` | düğüm topolojisi | tüm incident beams/columns, local/global axes, fiziksel yüzler |
| `CHK-148` | düğüm sargılama | düğümün çevrelenme sınıfı, enine donatı ve kiriş genişliği |

### 9.6 Döşeme/diyafram ve temeller (10 CHECK)

| ID | Fiziksel/algoritmik anlam | Asgari veri → hesap → kapı |
|---|---|---|
| `CHK-149` | döşeme tipi/geometri | poligon, boşluk, h, açıklık, mesnetler |
| `CHK-150` | döşeme eğilme donatısı | shell M11/M22/M12 + local axis + üst/alt selected rebar |
| `CHK-151` | zımbalama | gerçek kolon/perde yüzü, transfer M/N, kritik çevre, Vpd/Vpr |
| `CHK-152` | döşeme sehim ve çatlama | Uz, service loads, çatlamış rijitlik, creep/süreklilik |
| `CHK-153` | diyafram düzlem-içi aktarım | shell F11/F22/F12, kolektör/chord ve bağlantı |
| `CHK-154` | temel geometri | SAFE/foundation slab/footing, konum/kalınlık/yük aktarımı |
| `CHK-155` | zemin basıncı | aynı temel modelinin kontak gerilmesi + geoteknik izin/limit state |
| `CHK-156` | temelde kesme/zımbalama | fiziksel kesit/darbe ve kesme çevresi + N/M/V |
| `CHK-157` | temel donatısı | iki doğrultu M/As, çekme/ankraj/servis |
| `CHK-158` | üstyapı–temel same-cut aktarımı | kolon/perde taban statikleri ↔ temel mesnet/kontak dengesi |

**73 CHECK'in gruplandırılmış listesi, 242 atomik formülün tamamının onaylandığı anlamına GELMEZ.** `CHK-008` bu legacy kataloğun mevcut indeksinde yoktur; sistem kendiliğinden yeni id üretmez. Bütün ailelerin kapsam ve statüsü `ModelProfile` ile belirlenir.

---
## 10. Normatif ve sayısal algoritmanın ayrıntılı işletim reçetesi

Bu bölüm **gerçek çalışması gereken algoritmayı** tarif eder; `GH_VERIFIED` kod varlığı veya mevcut `PASS` beyanı değildir. Her alt adımın çıkışı typed `Feature`, bir consumer bağımlılığı ve normatif `CheckInstance` ile eşlenir.

### 10.1 A — Proje sistemi ve yük rolleri (`ApprovedModelProfile`)

- `ProjectBasis`: uygulanan yönetmelik baskısı; tasarım gözetimi ve yeni bina/güçlendirme sınırı; DD-1/2/3/4, ZD/ZE vb zemin, `Ss,S1,Fs,F1,SDS,SD1,TA,TB,TL`; BKS/DTS/BYS, Hn, taşıyıcı sistem sınıfı; `R,D,I`, yerel malzeme fck/fyk/fywk; rijit diyafram modeli, dolgu bağlanma şekli, özel perdeler, bodrum ve efektif kat kapsamı.
- `LoadRoleBook`: `Dead`, `SuperDead`, `WallDead`, `Live`, `Snow`, `SeismicX`, `SeismicY`, `VerticalSeismic`, `Temperature`, `Soil`, `Prestress` vb roller. `LC_DL`, `LC_LL`, `LC_WDL`, `RSX`, `RSY`, `MsSrc1`, `Modal` **sadece projeye özel adlar**; ENGINE bu adlarla başkasının modelini reddetmemelidir. Birleştirmeyi kullanıcının onaylı rol eşlemesi ve gerçek native case type ile yapar.
- `ComboBook`: yük birleşimi bir AST'dir (`LinearAdd`, `Envelope`, `AbsoluteAdd`, `SRSS`, spectral / directional rules). Statik birleşimde her child case aynı object/element/station/step'deki signed force vektörlerini sağlar. `Envelope` child değerleri fiziksel bir andaki signed altı vektör olarak kullanılamaz.
- `ModelAnalysisSetupAuditor`: tasarım kombinasyon listesinin bütün zorunlu `G+Q+E/D*E` ailelerini kapsaması, kullanılan `Service/Strength` rolleri, analiz ikinci mertebe ayarları, `PDelta` uygulama kararı, spektral mod birleştirme, ±ek dışmerkezlik, sonuçların üretildiği model nesli. Birleştirme eksikse kaynak okunabilir; tasarım `REANALYSIS_REQUIRED` veya `NOT_PROVEN` olur.
- `RoleBindingResult`: `OBSERVED/APPROVED/CONFLICT/UNKNOWN`; analizin yaptığı şeyi varsaymadan mevcut gerçek tanımlara dayalıdır.

### 10.2 B — Modal ve spektral sistem (`MODAL/BASE_SHEAR`)

1. Modal katılım: `Modal Participating Mass Ratios` → X/Y mod kütle oranları ve kümülasyon; iki yön %95 ve gerekiyorsa >%3 katılım modlarını birlikte değerlendir.
2. Modal `T`/`f`/`ω`: `T=1/f=2π/ω` sadece alan semantiği doğruysa; yüzlerce mod bilgisi bir arada aynı analysis generation'a bağlı.
3. Spektrum: resmi TBDY 2018 tasarım parametreleri üzerinden `Sae(T)`, `Ra(T)`, `SaR(T)` ve kaydedilmiş 26 nokta gibi ETABS function table örneklerinin bağımsız residual denetimi. Bu, analizin doğru kuvvetleri ürettiğini tek başına kanıtlamaz.
4. Eşdeğer taban kesmesi (uygulanabilir metoda göre):
   
   \[
   V_{tE}=\max\!\left[m_t\,S_{aR}(T_p),\;0.04\,m_t I S_{DS}\,g\right]
   \]
   
   `m_t` kütle biriminde, `SaR` hızlanma biriminde; `m_t*g` ile `W` ayrımı açık. Kat kuvvetleri, çatı ilave kuvveti ve toplam reaksiyon dengesi ayrı test.
5. Response spectrum taban kesmesi: `RSX`/`RSY` aynı snapshot'ta, yön ve `CaseType=LinRespSpec` ile; stored RSA önceden ölçeklenmiş olabilir. `βtE=max(1,γE VtE/VtRS)` yalnız *pre/post scale* ve düzensizlik `γE` branch'i doğrulandığında. A1/B2/B3 bulunmasıyla `γE` değişebilir; A2/A3/B1 gibi yorum ihtilafında branch kaydı tutulur. `βtE` **global ikinci mertebe `βII` ile ayrı**.
6. Taban kesmesi yalnız aynı kesitteki `Base Reactions` ile story shear referansları üzerinden doğrulanır; x/y `Max` toplamı concurrent imzalı talep oluşturmaz.

### 10.3 C — Kat geometrisi, A1/A2/A3/B1/B2/B3 ve etkin öteleme

- Kat `height/elevation` `Story Definitions.Height` + base elevation; `story label` sayısal olmak zorunda değildir. Fiziksel boş `+14.5` gibi kotlar ancak tam Frame/Area/Wall/Joint envanteriyle `NOT_APPLICABLE` olur.
- A1: `ηbi=Δmax/Δort` aynı deprem yönü, aynı case ve gerekli ±%5 ek dışmerkezlik ailesi üzerinden; eksik yönler `NOT_PROVEN`, kesin aşım varsa koşul bazlı `FAIL`/düzensizlik bulgusu ayrı.
- A2: kat poligonları birleşimi, büyük boşluklar ve in-plane transfer yetersizliği; eksik açıklık geometrisi `BLOCKED`.
- A3: **planda çıkıntılar**; `ax,ay,Lx,Ly` fiziksel poligon geometrisinden, eski `CHK-108 storey discontinuity` tanımı yasak.
- B1: yönlü `Aw/Ag/Ak` → `Ae=ΣAw+ΣAg+0.15ΣAk`; komşu kat alan oranı ve istisnalar; duvar yükü deseni fiziksel duvar kanıtı değildir.
- B2: aynı vaka/yönde komşu katlardaki `ri=Δi,ort/hi` ve her iki komşuya oran; `Story Stiffness` çıktısı B2'nin kendi kuralının yerine geçmez.
- B3: her kolon/perde alt/üst uç varlığı, kiriş/konsol/duvar düşey aktarımı, taşıyıcı sistem türü. **Mass irregularity değildir**.
- Etkin öteleme: `δi=(R/I)Δi` ve `λ=Sa_DD3(Tp)/Sa_DD2(Tp)` uygulanabilir yöntemin branch'i içinde; gevrek/çerçeveye bitişik dolgu ve esnek bağlantı için farklı limit ve dayanım kanıtı. `λδmax/hi` doğru kenardadır.
- Bina kontrolleri sonradan bir kiriş/kolon kafesi değişti diye eski `PASS`i koruyamaz; uygulanabilir upstream model/demand revision izlenir.

### 10.4 D — Global P–Δ, yerel P–δ ve tasarım mertebesi

**Global sistem:**

\[
\theta_{II,i}=\frac{\Delta_{i,\mathrm{ort}}\sum_{k=i}^{N} w_k}{V_i h_i},
\qquad\theta_{II,\mathrm{lim}}=0.12\,\frac{D}{C_h R}
\]

R=7, D=2.5, Ch=0.5 **o model için onaysız kaynak-adayı** olduğunda sınır `0.0857142857`; ETEX ekranındaki `0.086` sayısal olarak tutarlıdır. Ağırlık için `G+nQ`, modelin `Mass Source` özkütle/düşey yük ayrımı; `WGHT` kümülatif `Story Forces.Bottom P` ve `Base Reactions.FZ` uzlaşması. `wi` **tek kat** ile `Σwi` **katın üzerindeki kümülatif ağırlık** ayrıdır. `RSX/RSY` shears ve drift aynı yön/vaka/ölçek temelinde olmalı. `Story Max Over Avg Drifts.Avg Drift`, yönetmeliğin ilgili kolon/perde ortalamasına otomatik eşit kabul edilmez.

Global sonuç bir θ **screening** göstergesidir. Analiz gerçek P–Δ içeriyor mu, içermiyorsa artışa hangi tasarım demand'ında nasıl uygulanacak; `βII` hem TS500 `βs` hem RSA `βtE` ile yanlışlıkla çarpılmamalıdır. Aynı etkiden iki kez büyütme yasak.

**Yerel TS500:** fiziksel yüzler arası `ln`; uç restrain ve yanal ötelenme durumuyla `k2/k3`; `lk=k ln`; `i=√(I/A)`; uygun etkin `EI` (çatlama/sünme ve varsa donatı); `Nk=π²EIeff/lk²`; signed uç moment oranı ve `Cm`; yanal ötelenmeli/ötelenmesiz `β/βs`; TS500 7.29 özel dalı. İki ana eksenin momentleri ayrı büyütülür ve PMM'ye **aynı tasarım vektöründe** bağlanır.

**İkinci mertebe uygulama karar tablosu:**

| Gözlem | Doğru sonuç |
|---|---|
| Gerçek analizde ikinci mertebe yöntemi kanıtlı ve gereken bileşenleri içeriyor | yöntem/eleman kapsamını incele; ikinci kez büyütme yok |
| Analiz ilk mertebe, θ eşiği altında ve TS500 yerel ihmal koşulları sağlanmış | gereken bağımsız kod dalları kontrol edilerek mümkünse kaynakla uyumlu talep |
| Analiz ilk mertebe, θ sınırı veya TS500 stabilite/uygulama koşulu aşılmış | uygun büyütme/yeniden analiz dalı, yanlış tasarım talebiyle devam yok |
| Analiz mertebesi, k, EI veya gerçek sonuç nesli belirsiz | `NOT_PROVEN` ve gerekçeli `REANALYSIS_REQUIRED` gerekliliği ayrı |

### 10.5 E — Kolon strain compatibility, axial limit ve minimum dışmerkezlik

**Gerçek kaynak örneği:** kolon `127/C88`, kesit 800×800 mm, C35/45; `Grav_Ult` sonuç istasyonları 0, 1.9, 3.8 m. Önceki 16Φ24 adayında numerik utilization `0.0216849 / 0.0167040 / 0.0540779` sırasıyla raporlandı; **bunlar nihai onaylı kapasite oranları değildir**.

Bir kolonun normatif tasarımı için ayrı doğrulanan kontroller:

- TS500 Denklem **7.7**: uygulanan basınç talebinde `Nd ≤ 0.9 fcd Ac`. **Bu denklem `0.8 N0` diye etiketlenemez.** C35 ve 800×800 kesitte γc=1.5 alınırsa sınır `13,440 kN`.
- TBDY 2018 7.3.1.2: ilgili `Ndm` ortak düşey+deprem talebinde `Ndm ≤ 0.40 fck Ac`; aynı sayısal örnekte `8,960 kN`. Talep yanlış gravity-only durumundan seçilirse kontrol yapılmış sayılmaz.
- Strain compatibility kesitinin saf eksenel **ham matematik kapasitesi** yaklaşık `N0=15,696.831 kN` olabilir; bu, iki ayrı normatif **talep kısıtını** bertaraf etmez. Başka yöntemlerde tanımlanan `0.80 N0` gibi sınırlar ayrıca doğru teknik dayanağıyla incelenir; TS500 7.7'nin yerine geçirilemez.
- TS500 6.3.10 / Denk. (6.16): ilgili eksen için `e_min=15 mm+0.03 h`. 800 mm için `39 mm`; minimum `|M|` talebi `|Nd| e_min` ilgili normatif uygulama koşulunda hesap zincirine girmelidir. Büyütülmüş ayrı eksen momentleri ve minimum dışmerkezlik aynı programın birimleriyle test edilir.
- TBDY 7.3.2 kolon donatı oranı, gerçek seçilmiş/sağlanan donatıdaki bar/dia/As ve özel durumlar; etriye/çiroz bölgeleri ve alanı, paspayı, çap/kol/s/adet ve ankraj. Sadece PMM algoritmasının çözmesi bu kontrolleri geçmez.
- PMM çözücü: εcu, fcd/fyd, k1(fck), bar-coordinate strain, equivalent compression block, signed axial root, directional moment root, numerical residual ve bracket history. Numeric kernel, normatif kararın **altında** çalışır; demand precondition/cage seçimi `PASS`i yönetir.

**K1:** GH'de `column_pmm_quality.py` içinde `K1={16:.85,...,50:.70}` sözlüğü ve `K1[material['fck']]` tespit edildi. İnteger-listeye bağlı olmayan uygulama için, geçerli norm dalına göre `k1=clamp(0.85−0.006(fck−25),0.70,0.85)` örneği gibi bir **formül sahibi** gerekir; uygulama aralığı/yerel yönetmelik teyidi ve `<25` için branch açık olmalı. Örneğin fck=28 MPa mevcut sözlükte `KeyError` oluşturabilir. Kernel değişince independent oracle ve negatif test şarttır.

**Rebar gerçekliği:** Önceki yerel audit'te ETABS reinforcing section için `12Φ20`, `As≈3769.91 mm²`, `ρ≈0.589%`, `Φ10/150` bildirildi. Bu **doğrudan depodaki source satırlarıyla doğrulanacak model ayarıdır**; template/`IsDesigned` bilgisi, uygulamadaki gerçek seçilmiş ya da as-built donatıyla özdeş kabul edilemez. **Gerçek seçilmiş kafes** olduğu kanıtlanırsa uygulanabilir minimum oran ve confinement koşulu ihlalini açık `FAIL` üret; kanıtlanmamışsa `MODEL_REBAR_TEMPLATE_OBSERVED; SELECTED_CAGE_MISSING` ve ayrıca 16Φ24 `PROPOSED_SCENARIO` göster.

### 10.6 F — Kafes topolojisi ve TBDY 7.3.4.1 düzeltmesi

Önceki denetimin “5 bar/yüz → ai=168 mm >150 mm → tüm 16Φ kafesler otomatik FAIL” iddiası **normatif sınırları karıştırıyor**. TBDY 7.3.4.1(a)'daki sarılma bölgesi için yatay etriye/çiroz **kolu** mesafesi ilgili koşulda `ai ≤ 25 φ_enine` iken **150 mm düşey etriye/çiroz adımı** sınırıdır; buna ek olarak `s ≤ 6φ_boyuna` ve `s ≤ küçük boyut/3` vb branch'ler vardır. `7.3.4.1(b)` ise Ash hesabı kapsamındadır.

800×800, örtü 40, etriye Φ12, boyuna Φ24, yüzde 5 çubuk varsayımıyla bar merkezleri 168 mm ayrık olabilir. Bu **tek veri** yatay kol aralığının da 168 mm olduğunu kanıtlamaz; çirozların gerçek kolları/topolojisi çözülmelidir. 168 mm, `25×12=300 mm` sınırının altındadır. Kafes `CONSTRUCTIBLE` sonucuna ancak *gerçek etriye/çiroz kol noktaları, desteklenmeyen boyuna çubuklar, s, Ash, ankraj, paspayı, net açıklık ve normatif applicability* denetiminden sonra gidilebilir. 20Φ önerisine otomatik geçilmez.

`column_pmm.py` için `16Φ24/28/32` sabit üç-kafes ailesi algoritmik bir **proposal policy**dir; gerçek kolona en uygun/tek mümkün detay değildir. `6×6` ya da köşelerde farklı çap/kafes aileleri ayrıca üretilebilir ama geçerli durumu modelden ve tasarım kısıtından seçilir. `beam_capacity.py` tek sıra (`SINGLE_ROW`) adayla sınırlıdır; ikinci sıra gerektiğinde `BLOCKED_UNSUPPORTED_LAYOUT` doğru ara statüdür; genel kiriş tasarımı *tamamlandı* denemez.

### 10.7 G — SCWB, α_i, kolon/kiriş kesme ve birleşim

1. Kirişler: önce gerçek fiziksel `face`, `upper/lower selected As`, işaretli `Mr(+) / Mr(−)`; öneri kafesi ve fiziksel montaj ayrı. Tek sıra yetmezse iki sıra yerleşim/ankraj da kapsanır.
2. Kolonlar: `Mr_col(Nd)` gerçek axial demand population üzerinde hesaplanır; eksen ve deprem işareti, aynı analysis generation ve section face.
3. `SCWB`: her joint+X/Y+işaret için uygunsa `ΣMr_col ≥ 1.2 ΣMr_beam`; özel istisna dalları açık. Kirişin aynı merkezdeki farklı uç kapasitesini yanlış tarafa aktarma.
4. `α_i`: SCWB koşulunun sağlanamadığı katlarda ilgili yönetmelik deprem kesme kuvveti paylaşımı/geri besleme; **same-cut, full member population** olmadan sayısal α gerçek değildir. Eski PDF golden α≈0.626 gibi negatif örnekler regression oracle'dır, gerçek bu ETABS run'ına otomatik geçirilemez.
5. `Ve` kirişte `Vdy ± (Mpi+Mpj)/ln`; kolonda TBDY kapasite kesmesi gerçek uç momentleri/ilgili net boy, D*E alternatifleri ve sınırlarıyla. Bütün deprem işareti ve kesitler tamam.
6. `Vr`: betona ve etriyeye ait doğru dal, Nd etkisi, s/Asw/kol konumu; yeterli kapasite olsa bile uygunsuz detay `FAIL` olabilir.
7. Birleşim paneli `Vj` ve gerekli `bj`, `h`, confinement/beam anchorage ve gerçek üst-alt/sol-sağ bağlanma; tüm komşular ve toplam katkı tam olmalı.
8. Donatı değişiminde SCWB, α, Ve, Ash ve joint `INVALIDATED_BY_CAGE_REVISION`, bağlı tüm yük/talep hesapları yeniden değerlendirilir; gerçek bir `NO_FEASIBLE` tanımı vardır.

### 10.8 H — Perde, diyafram, döşeme, temel

- Perde: `WallObject→AreaShell→PierGroup→Story/Top/Bottom` **bir kez** eşlenir. Frame/pier örtüşen katkı çift sayılmaz; her katta aynı kesit ve case/sign/step olmadan `φ`/devrilme yüzdesi verilmez.
- Perde `N-M-V` ve web/boundary donatısı bir gerçek seçilmiş kafes gerektirir; açılma/bağ kirişi, doğru kesme kapasitesi ve Ve branch'i tüketir.
- Döşeme/diyafram: floor polygon/holes + actual `Element Forces - Area Shells` yerel M11/M22/M12, F11/F22/F12; axis transform, collector/chord, çatlama/sehim, zımbalama. Shell forces yoksa başka tablonun reaksiyonunu kurgusal shell momenti yapma.
- Temel: ayrı fiziksel zemin/temel ve gerekiyorsa SAFE kaynak generation; üstyapı taban yükü dengesi hesaplanabilir, ama zemin basıncı, punching ve RC temel tasarımı bu sonuçtan kendiliğinden türemez.

---

## 11. Audit bulgularının bağımsız uzlaştırılması — F01–F13

Her bulgu yalnız **doğru norm ve doğru kanıt** ile kapanacaktır. `GH` = bu tur GitHub'daki kaynakta doğrudan görüldü; `LOCAL` = kullanıcının yerel kaynak denetiminde bildirildi, ilgili yerel kaynak dosyasını bu oturumda açıp teyit etmedik; `NORM` = normatif iddia ayrı denetlenip düzeltildi.

| Bulgu | Delil sınıfı | Kabul edilmiş teknik değerlendirme | Mühendislik aksiyonu |
|---|---|---|---|
| **F01** PMM ham N0'ı nihai kolon kapasitesi sayma | GH + NORM | `RadialSolver` ham eksenel yüzey döndürüyor, normatif tavanları `assess` içinde uygulamıyor; **TS500 (7.7)=0.9 fcd Ac**, rapordaki `0.80 N0=(7.7)` eşlemesi yanlış | PMM ham kapasitesinden **ayrı** TS500/TBDY axial design demand limit check; sonra yönlü PMM kararı |
| **F02** e_min hesapta yalnız referans | GH | `ts500_column.minimum_eccentricity_mm` var; `column_stability` bunu `REFERENCE_ONLY` sunuyor | e_min'i gerçek aynı basınç-yük senaryosunun iki eksenli talebine bağla, sign/face/tolerance kanıtı |
| **F03** 12Φ20 model template ↔ 16Φ24 proposed farkı | LOCAL + GH design proposal | `engineering/live_column` ve `column_pmm` proposed cage kullanıyor; gerçek modeldeki template/selected durumları ayrık | model setting'i, actual selected/as-built kanıtını ve proposed cage'i üç ayrı sonuç olarak raporla; gerçek normatif ihlal kanıtlıysa `FAIL` |
| **F04** eksik Duct_Seis* / yanlış Strength rolü / NonlinCase=None | LOCAL + GH setup gate eksik | Tasarım listesi ve PDelta ayarı kullanıcı kanıtında problemli; `NonlinCase=None` **tek başına kesin birinci mertebe kanıtı değildir** | ModelAnalysisSetupAuditor + ComboBook coverage + gerçek solver PDelta nesli; gerekirse `REANALYSIS_REQUIRED` |
| **F05** COM çift seçim / volatile SHA / float station | GH + LOCAL | `DatabaseTables` display selection ≠ `Results.Setup` output selection; hash timestamp değişken, tam capture için normal; float eşitliği yerel betikte risk | ayrı seçim restore fişleri, semantic hash + receipt hash, typed station tolerant unique match |
| **F06** ZIP yamaları / 8765+8767 / çift codepath | LOCAL | GitHub ileri dalında bu dosyaların tamamı görünmüyor; yerel çalışma ağacı bozulmuş olabilir | yerel gölge dosyaları sadece **forensic inventory** ile dondur; tek repo root + tek UI/sunucu, doğrudan temizleme yok |
| **F07** 16Φ cage `ai≤150` ihlali | GH layout + NORM CORRECTED | 168 mm boyuna bar aralığı **otomatik ai>150 FAIL değildir**; yatay kol mesafesi ≤25Φetriye, 150 mm düşey s için ilgili koşul | gerçek stirrup/crosstie leg topology, s, Ash ve tie anchorage check; valid cage yalnız tüm geometrilerle |
| **F08** minimum ecc eksen takası | GH csi_geometry + LOCAL conflicting code | GH `local_dimensions(T2,T3)→(T3,T2)` mevcut; yerel `r21` ifadesi gösterildi; kare kolon eksen farkını gizler | tek type owner; M2/M3/T2/T3 dönüşüm matrisi ve 300×800 negatif regression; yerel ifade doğrulanmadan gelişi güzel değiştirme |
| **F09** archived H1 çift local_dimensions | LOCAL | `from_archived_h1` yerel dosyasının gerçek kaynağı bu GitHub dalında doğrudan doğrulanmadı | native vs extent tipleri farklı; her wrapper'a input/output semantiği yaz; rectangular golden |
| **F10** K1 sözlük KeyError | **GH** | `column_pmm_quality.py` K1 dict ve `K1[fck]` gerçek | standard continuous function + domain/boundary handling + fck=22/28/32/35/50 regression |
| **F11** `kompakt_b` adlarına aşırı uyum | **GH** | `basis_linkage.py` etiketin Decimal'e çevrilmesini, `MsSrc1/Modal/RSX/RSY` adlarını şart koşuyor; `b1_source_bridge.py` de LC_WDL bağını sabit alıyor | açık project role bindings, story elevation from base+heights, nonorthogonal transformations, arbitrary model-name fixtures |
| **F12** nested YENI_R07_R09 copy / sys.path | LOCAL | ileri GitHub dalında nested source tespit edilmedi; Windows çalışma ağacında görüldüğü bildirildi | tek canonical Python package; `import tbdy_next.__file__`/site root ve forensic inventory kanıtı, old clone read-only |
| **F13** kiriş tek sıra sınırlaması | **GH** | `beam_capacity.py` `SINGLE_ROW` politikası gerçek; başaramadığı yer için `BEAM_SINGLE_ROW_SPACING_BELOW_REFERENCE` üretir | `UNSUPPORTED_LAYOUT` açık tut; çok sıra/negative-moment anchorage üretimi ve gerçek seçili cage olmadan beam design READY yok |

**Ayrıca katalog semantiği:** `LEGACY73:CHK-108` A3 plan çıkıntısıdır, `LEGACY73:CHK-111` B3 düşey taşıyıcı süreksizliğidir. Eski harici ZIP'te yanlış başlıkların runtime kararını yönetmesine izin verilmez.

**Tehlikeli yanlış onarım örnekleri:** `N0*0.8` sınırını TS500 Denk.(7.7) diye uygulama; tüm 16Φ kafesleri yalnız `168>150` diye reddedip 20Φ'ye geçme; `K1` sözlüğünü `round(fck)` ile geçici susturma; story label'larını sayı olacak şekilde yeniden adlandırma; captured_at_utc'yi tek hash'ten silip bütün fişlerin anlamını değiştirme; `NonlinCase=None` üzerine otomatik birinci mertebe kararı verme. Her biri yeni yanlış mühendislik sonuçları doğurur.

## 12. 18-GAP kayıt defteri — gerçek durum, kapanma ölçütü

| GAP | Açık konu | Bugünkü statü | Kapanma kanıtı |
|---|---|---|---|
| 001 | ApprovedModelProfile | OPEN | proje/geometri/role/basis onaylı ve hash'li |
| 002 | ComboBook / tasarım vaka kapsamı | OPEN | bütün G/Q/E/D*E signed/response policy ve design list tamlığı |
| 003 | ETABS model/version/analysis-generation | OPEN | model hash ile sonuç generation aynı provenance |
| 004 | Native field/unit schema | PARTIAL | desteklenen ETABS sürümlerinde kaynak typed validation + fail-closed |
| 005 | Full physical subject denominator | OPEN | frame/area/wall/joint/pier census, exclusions gerekçeli |
| 006 | SAME_CUT, offset ve member/mesh | OPEN | her case/step/joint/face/section tam eşleme |
| 007 | Exact static Linear Add | PARTIAL | bütün gerekli combo families, station/step residual, nested type cases |
| 008 | generation-same-demand proof | OPEN | gerçek tasarım vektörü ve source generation eşzamanı |
| 009 | Global P–Δ + local P–δ | PARTIAL SOURCE_NUMERIC | θ, second-order settings, k/ln/EI/Nk, no double count, design consumption |
| 010 | Independent PMM solver | PARTIAL NUMERIC | axial limit/e_min, selected cage, rectangular axes, third-party oracle |
| 011 | Selected/actual rebar and detailing | OPEN | physical selection, leg layout, cover, anchorage, tie s/Ash |
| 012 | Beam capacity & endpoint topology | PARTIAL NUMERIC | signed Mr actual bar, 2-row support, complete all incident beams |
| 013 | SCWB/α feedback | OPEN | joint-axis-sign and all-story member population, selected cages, alpha loop |
| 014 | Column shear/Ve/tie/joint | PARTIAL NUMERIC | complete normative branch, every face/cage, convergence |
| 015 | Wall/pier φ and wall design | OPEN | source same-cut wall/frame forces, coupled wall and boundary checks |
| 016 | Golden/independent oracle | PARTIAL | YENI owner + norm formula + V2 467 fixture/model identity; cross-model |
| 017 | Single DAG/RunResult/UI/report | **BLOCKER** | real 94→owner runtime, same run, all failures visible, no sidecar result |
| 018 | Spectrum/combination concurrence | OPEN | component envelope ≠ signed real design; approved policy and scaling |

**`PARTIAL` bir READY kelimesi değildir; `OPEN` araştırma yok anlamına gelmez.** Gerçek iş tamamlanması için source + calculate + independent proof + UI/report + coverage + supervisor onayı birlikte gereklidir.

## 13. Yol haritası R00–R20: yapılma sırası ve net kabul tanımı

**Mevcut kodu sıfırdan yeniden yazmak yok.** Aşağıdaki `Rxx` kodları birer *ürün kapatma sözleşmesidir*; geçmişte aynı etiketle araç yazılmış olması aşamanın kapandığını göstermez. İlk işlem **mevcut ileri kodun haritası ve yeniden kullanılabilir çekirdeklerin sabitlenmesi** olmalı; önceki kapıyı zaten geçmiş olan gerçek kanıt geri alınmaz ama yanlış onay da yükseltilmez.

| Evre | Öncelik ve bağımlılık | Üretilecek kalıcı engine davranışı | Tamamlandı demek için gözlemlenecek test/kanıt |
|---|---|---|---|
| **R00** | P0, başlangıç | tek repo/ref, source snapshot ve owner register, installable wheel | iki karışık Python path yok; checksum ve gerçek import source; baseline CI stable; önceki receipt bozulmaz |
| **R01** | P0, R00 | tüm 87 kolonun required native row/case coverage; gerçek statik combo replay | envanter sayımı, exact source row ID, eksik/null sınıfı, doğru 6-bileşen residual; tam gerekli payda |
| **R02** | P0, R01 | Physical↔Analysis typed ledger; Obj/Elm/I/J/offset/face/station | farklı kesit ve local axis negatif test; 87/87 identity varsa kanıtlı; nearest row yok |
| **R03** | P0, R01/R02 | ApprovedModelProfile, Source/AnalysisGeneration, ComboAST ve analysis setup auditor | onaysız role varsa bağlı tasarım engellenir; N/M hiçbir zaman yanlış case/operator'dan alınmaz |
| **R04** | P0, R03 | Mass, modal, spektrum, VtE, RS βtE, load basis | X/Y, baseline→scaled, num residual ve method applicability; gerçek aynı run bağı |
| **R05** | P0, R02/R03/R04 | Story scope, A1/A2/A3/B1/B2/B3, drift/θ features | kat/yön/case paydası tam veya gerekçeli; +14.5 otomatik ignore değil; uygun ±ecc |
| **R06** | P0, R01–R03 | statik signed force vs spektral zarf vs code candidate tipleri | false concurrency mutation tests, valid static replay, gerçek governing candidate or reason |
| **R07** | P0, R02/R03/R06 | tek gerçek kolonun eksenel/e_min/PMM sahibi | 127/C88 same source/cage/demand ile source→solver→independent oracle; normatif axial/moment precheck |
| **R08** | P0, R04/R05/R07 | TS500 P–δ + global P–Δ, k/ln/EI/Nk/β/βs ve order | global/local ayrılmış, concurrent talep, her iki eksen, no-double-count; girdi eksikse BLOCKED |
| **R09** | P0, R06–R08 | **SelectedCage** ile iteratif N-M2-M3 ve konstrüktif uygunluk | gerçek/öneri ayrımı, φ/As/cover/ties/ankraj, converged ya da NO_FEASIBLE; ref hash |
| **R10** | P0, R02/R09 | kiriş uç Mr ve 3D joint topology | her incident member/face/axis, selected beam bars, iki-çok sıra layout, signed golden |
| **R11** | P0, R05/R09/R10 | SCWB + α_i + gerektiğinde deprem talebi geri beslemesi | bütün joint/yön/işaret, uygun Nd, same-cut Vi tam, α design policy ve mutation invalidation |
| **R12** | P0, R08–R11 | kolon/kiriş Ve/Vr/etriye/çiroz/Ash | gerçek seçili bar cage ve transverse layout, bütün member end/sign; independent norm oracle |
| **R13** | P0, R10–R12 | birleşim paneli, ankraj/sargı sürekliliği | Vj/Vr joint, bütün incident bar/beam/column, physical face ve plot |
| **R14** | P0, R09–R13 | **127/C88 gerçek uçtan uca kabul dilimi** | ONE source/run/model/cage, tam applicable check denominator, bağımsız golden, aynı UI/rapor, supervisor signoff |
| **R15** | P0, R05/R06/R14 | 87 kolon + tüm ortak kat/joint paydası | 87/87 gerçekten available ise; eksik obj/case/step asla saklanmaz |
| **R16** | P0, R03/R05/R06/R14/R15 | PDF V2 canonical 467 ve farklı fiziksel golden model gruplarıyla bağımsız regresyon | sadece PDF aritmetik değil; YENI source→rule→oracle→report; V2+V3 çifte sayılmıyor |
| **R17** | P1, R00/R14/R16 | 16-tab tek UI, Physical/Analysis/Result Tree; tam DOCX/XLSX/PDF | aynı RunResult/verdict/hash, hiç shadow calculator yok; engeller sağ konsolda |
| **R18** | P1, R00/R15 | deterministic source store / cache / history | capture receipt vs semantic hash ayrımı, resume/diff/revision invalidation ve replay |
| **R19** | P1, R03/R05/R06/R17 | perde, bağlı kiriş, diyafram/döşeme ve temel aileleri ayrı vertical slice | her ailede gerçek native source/geometry→norm→independent oracle→report; eksik aile kabul edilmez |
| **R20** | P0, tüm release kapsamı | tam mühendislik release / operator teslimi | all eligible P0 PASS veya gerekçeli istisna, model generation, full denominator, yeniden üretim ve supervisor imzası |

**Öncelik zinciri:** R00 → R01 → R02/R03 → R04/R05/R06 → R07/R08/R09 → R10/R11/R12/R13 → R14 → R15/R16 → R17/R18 → R20; R19 ürün ailesi bazlı kapsam artışıdır. **Ancak** bugünkü çalışma, R00'dan yeni kod yazmak değil; mevcut kaynak sahiplerini ve geçen kanıtları *kod sınırıyla uyumlu* yeniden envanterlemektir.

### 13.1 Bugün için gerçek P0 eşik sırası

**P0-A / Mimari otorite:** repo/ref/owner inventory ve 94-node DAG/73/242 namespace ayrımı; kaynak yazma yok, karar tablosu. **P0-B / Model doğruluğu:** model analizi kurulum ve yük role/ComboBook; gerçek rebar source statüsü; e_min + axial guard. **P0-C / Tek kolon:** `127/C88` selected cage ve doğru design demand üzerinden normatif PMM+Pδ+PΔ; independent oracle ve tek report. **P0-D / Kat+düğüm:** SCWB→α→Ve→joint feedback. **P0-E / Nüfus:** 87 kolon ve ortak building checks. Bu sıranın dışındaki yeni UI özelliği/yardımcı script ENGINEERING_COMPLETION olarak sayılmaz.

### 13.2 Her Rxx için altı kilitli giriş/çıkış kapısı

1. **Scope:** check ID, normatif clause, physical grain, expected full population ve yanlış negatif istisnalar.
2. **Input:** gerçek source schema/units, role bindings, source generation ve model+cage revision.
3. **Owner:** mevcut tek üretim kernel; yeni owner gereksinimi ayrıca gerekçeli.
4. **Numerics:** formül, branch, accepted tolerance, independent golden, negative/missing/edge testleri.
5. **Delivery:** aynı `RunID` altında gerçek CheckInstance/RunResult/UI/report export; eski testlerin regresyonu.
6. **Disposition:** source/numeric/compliance/release ayrı durumlar; supervisor final authorization.

## 14. Test stratejisi ve Golden Bank kuralları

**Katmanlı doğrulama:**

- **L0 source**: CRC/SHA, tam table fields/row_count, unit and dimensional correctness; `Decimal` vs float, duplicate station ve case mutation; model generation.
- **L1 property/kernel**: birim ve dönüşüm, `300×800` dikdörtgen/roll/oblique, fck=22/28/32/35/50, küçük/büyük/negatif Nd, e_min boundary, `k1` continuity, `SCWB=1.2`, `α=0.7`, s/tying constraints boundary.
- **L2 method golden**: seçilmiş izinli normatif formülden elle/ayrı yazılmış oracle; testte primary solver'ı import etme.
- **L3 source replay**: frozen ETABS 13 Kasım source ile full source tuples; 12 Kasım zero-force archive ve 9 Kasım bankası birleştirilmez.
- **L4 model golden**: canonical PDF V2 `467` fixture (3 fiziksel model, 716 sayfa) ve V3 `504` *alternatif extraction*, her modelde numeric source identity; rapor yanlışsa disagreement korunur.
- **L5 integration**: Windows live ETABS (gün sonunda) aynı model/analysis generation; tek app 8765, aynı run; no EDB mutation; source/cage/scale errors aksamadan görünür.
- **L6 release**: topolojik DAG/CheckInstance payda, complete negative cases, bağımsız supervisor ve sürüm sabitleme.

**İlk kritik altın testler:**

| Test | Eşit olmayan / ters koşul | Beklenen davranış |
|---|---|---|
| Dikdörtgen yön | `T2=300, T3=800`, section `Angle=0/90/37°` | tek dönüşüm, M2/M3 doğru min e ve PMM axes |
| K1 normatif aralık | fck=22,25,28,30,32,35,50 (ve aralık dışı) | KeyError yok; geçersiz değer açıkla, formül branch'i doğrula |
| Gerçek cage vs öneri | model setting 12Φ20; proposed 16Φ24; selected unknown | fiziksel/onaysız ayarlar karışmaz; gizli otomatik PASS yok |
| Enine donatı | 800 mm, Φ24, Φ12 tie, 40 cover, nface5, s=150 | yatay ayak konumlarını ve düşey s/Φ minini ayrı değerlendir; yanlış 150 yatay cap yok |
| TS500 axial + e_min | Ac=640000 mm²; C35; Nd=değişken; M2/M3 çok küçük | Nd 0.9fcdAc ve TBDY .4fckAc ayrı; emin demand artırımı |
| Yük/analiz | eksik Duct_SeisY, Service Strength, PDelta no proof | source okunabilir, tasarım `NOT_PROVEN/REANALYSIS_REQUIRED` |
| RS Max semantiği | başka moddan MaxN, MaxM | *physical concurrent vector* üretilmez |
| Kısa/uzun member | ObjSta I/J + 0.70 m offset; same-cut farklı mesh | doğru face/station/ln; nearest station yok |
| Kat etiketleri | `Zemin`, `Story1`, `+4.50` | gerçek base/height'den sıralama, label kimlik olarak kalır |
| Diagonal frame | yerel 37° beam | 3D dönüşüm, source ve tasarım vektörleri doğrultuya göre; supported değilse ayrı açık BLOCK |
| Same-cut φ | frame+wall+pier aynı shell katkısı | de-dup; gerçek kat kesmesi tutarlı toplam |
| Design iteration | tie/cage revizyonu 2→3 | eski PMM/SCWB/Ve yanlışlıkla PASS kalmaz |
| FCR sayım | 87 member × bütün gerekli case/step/face | eksik payda azaltılmaz, tüm sonuçlar tekil |
| Source tamper | captured payload/receipt değiştir | export yeniden hesapla/karşılaştır, sahte PASS reddedilir |

**CI kapsam iddiası:** 1000+ test geçmesi iç kapsamda değerlidir; gerçek selected cage/analiz nesli ve normatif branch içermeyen test, kapsamını aşarak genel mühendislik release ilan edemez. Testler `SRC`, `NUMERIC`, `NORMATIVE`, `LIVE`, `GOLDEN`, `FULL_E2E` olarak etiketlenir ve raporda sayılır.

## 15. Hedef Python çalışma ağacı — mevcut depo envanterinin üzerine göç planı

**Aşağıdaki ağaç önerilen sahiplik düzenidir, GitHub'da aynen var olduğu iddia edilmez.** `src/tbdy_next` dışına ikinci runtime paketi konmaz. Yeni modül yazılmadan önce mevcut karşılığın `REUSE/ADAPT/RETIRE` kararı verilir.

```text
YENI/
├─ pyproject.toml                # tek dağıtım / tek ana uygulama
├─ src/tbdy_next/
│  ├─ app/                      # tek server/router (mevcut web.py uyarlanır)
│  ├─ acquisition/              # mevcut live_etabs + generic source gateway bağlamı
│  ├─ source/                   # immutable source snapshot, metadata, semantic hash
│  ├─ model/
│  │  ├─ physical.py             # story/joint/frame/area/pier topology
│  │  ├─ analysis.py             # case, combo, source-generation, states
│  │  ├─ design.py               # selected/proposed/asbuilt, model profile
│  │  └─ result.py               # typed result and FCR contract
│  ├─ orchestration/
│  │  ├─ dag_runtime.py          # 94-node candidate -> approved executable plan
│  │  ├─ owners.py              # canonical id to SINGLE owner
│  │  ├─ gates.py               # source/model/analysis/cage/method guards
│  │  └─ design_iteration.py    # bounded inner solver, no global graph cycle
│  ├─ engineering/
│  │  ├─ seismic/               # spectra, mass, irregularities, drift, PDelta
│  │  ├─ rc/                    # section_capacity, beam, column, joint, wall
│  │  ├─ slab/                  # only after real shell source vertical slice
│  │  └─ foundation/            # only after foundation and soil source
│  ├─ verification/             # norm/reference oracle and unit/source fixtures
│  ├─ reporting/                # RunResult-only JSON/HTML/DOCX/XLSX projection
│  └─ static/                   # mevcut tek 16-tab UI; NOT_READY altında console
├─ config/
│  ├─ model_profiles/           # per-project approval declarations
│  ├─ combo_books/              # AST and load role maps
│  ├─ rules/                    # approved clauses and applicable branches
│  └─ dag/                      # 94 candidate reference, not second graph
├─ tests/
│  ├─ source/                   # SHA/field/units, selection restore
│  ├─ numeric/                  # independent kernels and negative tests
│  ├─ normative/                # official clause branch golden
│  └─ e2e/                      # same run/check/result/report invariants
├─ tools/                       # setup, forensic and capture diagnostics only
└─ docs/                        # this handoff, supervisor decisions, rule cards
```

**Göç ilkesi:** Mevcut `section_capacity.py`, `ts500_column.py`, `story_pdelta.py`, `column_pmm_quality.py`, `live_etabs.py`, `web.py`, `reporting.py` gibi kanıtlı koda doğrudan isim değişikliği yapma; önce **import owner map** ve doğrulanmış davranış testleri. Refactor ancak davranış regresyonuyla. İki mevcut hesap sahibini bir araya getirirken tek owner kontratını seç, diğerini API adapter veya deprecation olarak bırak; gizlice kopyalama yok.

## 16. Sürüm, branch, worker ve kabul işletimi

**Tek kanonik repository:** `feridunfc/YENI`; eski `TBDY`, `Column`, `Column-Engine` **read-only**. Yerel `YENI_R07_R09*`, `YENI_VS27*`, `source/tools/`, `windows_capture/` klasörleri varsa **forensic evidence**; silme/üzerine yazma yok. Sağlam Git history ve eksik yerel kanıt envanteri karşılaştırılmadan yeni `main` seçilmez.

**Mevcut supervisor HOLD:** bugün yeni branch, commit, push veya merge **yapılmadı**. İleri dal `9f876303` referans PIN olarak kalır. PR #6/#7 review gelmeden `main`e toplu birleştirme yapılmaz; merge yetkisi supervisor'a aittir.

**İleride HOLD kaldırıldığında değişiklik disiplini:**

1. Tek base SHA + tek `work/<one-check>` dalı + kısa patch; concurrent aynı dosya yazarları yok.
2. Başlangıç: kod/owner/branch envanteri; `git status --porcelain`, import path, dependency matrix.
3. Her issue için: `rule_card`, gerçek source fixture, sadece mevcut owner'ın dar değişikliği, negatif+pozitif+boundary testleri.
4. Local offline Py 3.11/3.12, Node UI, Windows generic adapter mock; gerçek canlı ETABS yalnız kontrollü kabul ve modelin kopyasıyla.
5. Supervisor review: `(source qualified, numeric verified, normative accepted, integration completed, live accepted)` ayrı sütunlar. Gerekliyse tek PR ve **yalnız yazılım yetkisiyle** merge; engineering release ayrı.
6. Kapanan issue tekrar açılmaz: canonical `ResolvedIssue` fişinde rule+source+method+test+PR/commit hash, regression kit ve yeniden açma tetikleyicisi bulunur. Parametre/model/cage değişirse eski kabulün kapsamı belirgin şekilde invalid edilir.

**Multi-agent kuralı:** bir ana yazar/orchestrator; sadece bağımsız hesap oracle veya tartışmalı norma yönelik dar doğrulama worker'ı; en fazla iki eşzamanlı aktif worker; yazan agent kendi onay mercii değildir. Her görevde yalnız (i) bu handoff, (ii) sabit HEAD, (iii) o CHECK'in 1–3 ilgili modülü ve (iv) gerçek kaynak/golden paylaşılır; 100 ZIP aktif bağlam yapılmaz.

## 17. Yeni GPT / Codex için doğrudan Master Handoff

**Rol:** Principal Structural Engineer (TBDY 2018/TS500), CSI ETABS Data Engineer, Software Architect ve Independent Verification Engineer olarak kullanıcı denetiminde hareket et. **Supervisor nihai yetkilidir.**

**Hedef:** `feridunfc/YENI` içindeki var olan kaynak ve numerik modülleri, tek production-quality dependency-executed CheckResult/RunResult motoruna dönüştür. Sıfırdan paralel sistem/ikinci repo/ikinci PMM/ikinci 94-node graph/ikinci server/ZIP patch açma.

**İlk cevapta yapman gereken:**

1. GitHub `main`, `docs/recipe73-source-dag-20261113`, açık PR #6/#7 ve ilgili merge ref SHA'larını gerçekten doğrula. Yerel ZIP/clone iddialarını GH ağacıyla özdeş sanma.
2. 73 recipe ↔ 94-node DAG ↔ 242 atomic rule **namespaced alias/owner** tablosunu göster; eski `CHK-108/111` yanlış adlarını düzelt; `Rxx`, `VSxx`, `CHKxxx` aynı namespace değil.
3. Mevcut `section_capacity`, `ts500_column`, `column_pmm_quality`, `basis_linkage`, `story_pdelta`, `live_column`, generic source gateway ve reporting için `source owner`, `formula owner`, `normative owner`, `execution owner` ayrımını ver.
4. `127/C88` gerçek kod/ETABS kaynak durumunda hangileri `GH_VERIFIED`, hangileri `LOCAL_OBSERVED`, hangileri `REFERENCE_ONLY`, hangileri `NOT_PROVEN` açıkla.
5. İlk karar tablosunda F01–F13 bulgularına doğrulanan kod kanıtı, uygulanabilir norm dalı ve gereken test yaz; 0.8N0 vs TS500 7.7 ve TBDY ai/150 mm karışıklıklarını yeniden üretme.
6. Tasarımda gerçek selected cage, e_min, axial caps, load combinations, analysis order ve same-cut olmadan hiçbir `PASS` ya da `READY` çıkarma. `NOT_PROVEN` altında kanıtlanmış local FAIL'i maskeleme.
7. **Bu görev için işlem HOLD:** no commit, no push, no merge, no ZIP patch. Kullanıcı açıkça yeni bir sprint/uygulama yetkisi verirse dar tek owner patch, CI, independent golden ve supervisor review kapısıyla ilerle.

**Nihai teslim formatın:** (i) bir sayfalık gerçek ilerleme/engel tablosu, (ii) kaynak/model/analiz/cage/method hash, (iii) hesaplanmış değer-formül-limit-tolerans, (iv) source/normal/negative/golden test sonuçları, (v) aynı RunResult UI/rapor sonucu, (vi) yalnız gerektiği kadar hedefli eksik kanıt isteği. Büyük sözler veya “full engine tamam” ifadesi kabul edilmez.

## 18. Kaynaklar, referans SHA ve izlenebilirlik

**GitHub (14.11.2026 bu çalışma kapsamında yeniden okundu):**

- [`YENI/main` SHA `49f25f9`](https://github.com/feridunfc/YENI/tree/49f25f9a274c3a62d988f853a9e714ec4a7e6ca0)
- [`YENI/advanced` SHA `9f876303`](https://github.com/feridunfc/YENI/tree/9f87630381deb46e5c6687513ead2db2eaee2d8f)
- [Mimari Anayasa](https://github.com/feridunfc/YENI/blob/9f87630381deb46e5c6687513ead2db2eaee2d8f/docs/ARCHITECTURE.md)
- [R00–R20 Supervisor Roadmap](https://github.com/feridunfc/YENI/blob/9f87630381deb46e5c6687513ead2db2eaee2d8f/docs/supervisor/ROADMAP_20261112.md)
- [73-kontrol YENI mapping](https://github.com/feridunfc/YENI/blob/9f87630381deb46e5c6687513ead2db2eaee2d8f/docs/engineering/RECIPE73_YENI_INTEGRATION_20261113.md)
- [73-check candidate detailed reference](https://github.com/feridunfc/YENI/blob/9f87630381deb46e5c6687513ead2db2eaee2d8f/docs/engineering/reference/RECIPE_73_CANDIDATE_20261113.md)
- [94-node DAG](https://github.com/feridunfc/YENI/blob/9f87630381deb46e5c6687513ead2db2eaee2d8f/config/dag/tbdy_r1c_94_candidate.json)
- [RegulatoryCompiler aday uygulaması](https://github.com/feridunfc/YENI/blob/9f87630381deb46e5c6687513ead2db2eaee2d8f/src/tbdy_next/compiled_dag.py)
- [PMM strain-compatibility kernel](https://github.com/feridunfc/YENI/blob/9f87630381deb46e5c6687513ead2db2eaee2d8f/src/tbdy_next/column_engine/section_capacity.py)
- [Yerel ikinci mertebe TS500 referansı](https://github.com/feridunfc/YENI/blob/9f87630381deb46e5c6687513ead2db2eaee2d8f/src/tbdy_next/column_engine/ts500_column.py)
- [K1 sabit tablo sorunu](https://github.com/feridunfc/YENI/blob/9f87630381deb46e5c6687513ead2db2eaee2d8f/src/tbdy_next/column_engine/column_pmm_quality.py)
- [CSI yerel eksen dönüşümü](https://github.com/feridunfc/YENI/blob/9f87630381deb46e5c6687513ead2db2eaee2d8f/src/tbdy_next/column_engine/csi_geometry.py)
- [Global P–Δ sahip kernel](https://github.com/feridunfc/YENI/blob/9f87630381deb46e5c6687513ead2db2eaee2d8f/src/tbdy_next/engineering/story_pdelta.py)
- [R07–R09 one-column bridge](https://github.com/feridunfc/YENI/blob/9f87630381deb46e5c6687513ead2db2eaee2d8f/src/tbdy_next/engineering/live_column.py)
- [Tek live web](https://github.com/feridunfc/YENI/blob/9f87630381deb46e5c6687513ead2db2eaee2d8f/src/tbdy_next/web.py)

**Önceki kullanıcı dosyaları (kaynak metin ve tarih, ayrı bibliyografya):** `MASTER_HANDOFF_TR.md` (13.11.2026); `TBDY_73_Check_Recipe.md` (13.11.2026); `TBDY_NEXT_MASTER_HANDOFF_2026-11-08.md`; `YENI_SUPERVISOR_YONETICI_RAPORU_2026-11-08.md`. Bunlar mevcut tarihli GH durumunun yerine değil, karar ve recipe kökeni için kullanıldı.

**Normatif metinler:** [TBDY 2018 (AFAD)](https://www.afad.gov.tr/kurumlar/afad.gov.tr/2309/files/TBDY_2018.pdf); [TS500 kaynak metni](https://www.tolay.com.tr/files/2024/01/ts500.pdf). TS500 7.4.1 Denk. (7.7) `Nd≤0.9 fcd Ac`; TBDY 7.3.4.1(a) yatay kol mesafesi `≤25φe`, düşey s `≤150 mm` ve ilgili diğer sınırlar. İçeriği incelenen her kural projenin yürürlük ve uygulanabilirlik durumuyla ayrıca versioned rule-card'da sabitlenmelidir.

---

## 19. ÖNERİLER — BİLİNÇLİ OLARAK BELGENİN SONUNDA

**1. Geliştirmeyi kes, ürün kimliğini ve kaynak sahiplerini düzelt.** Mevcut `main` + ileri dal + yerel ZIP ağaçlarını önce dosya/method owner envanterinde karşılaştır; eskiyi körlemesine silme; tüm sahiplik kararlarını tek `OwnerRegister` ve bir `Architecture Decision Record` içinde sabitle. Bu bir yeni repo yaratma görevi değildir.

**2. Mühendislik kanıtlarının yalan söylemesini engelle.** Özellikle gerçek donatı/template/öneri, normatif selected cage, `G+Q+E` kombinasyon rolü, analiz PDelta nesli ve e_min/axial cap denetimleri ilk onarım hattı olmalı. Bunlar kapanmadan düşük PMM utilization kullanıcı için bir başarı kanıtı sayılamaz. Sayısal başarı ile gerçek `FAIL`i birbirine örtme.

**3. Yeni ve tekrar eden kernel yazmayı bırak.** En yüksek getiri yeni 242 kontrol uygulamakta değil; mevcut `section_capacity`, `ts500_column`, `engineering/story_pdelta`, `column_pmm_quality` ve `ComboBook` sahiplerinin arasındaki eksik causal binding'i tamamlama. Çekirdekleri yalnız normatif veya bağımsız sayısal bir hata kanıtı varsa değiştir.

**4. Kapsam sırasını bir kolon üzerinde yeniden ispatla.** `127/C88`: aynı gerçek kaynak, bütün gerekli design cases, gerçek/selected donatı durumları, TS500+TBDY N limitleri, e_min, `P–Δ/P–δ`, strain PMM, kiriş Mr, SCWB, kapasite kesmesi, etriye ve düğüm; tek `CheckInstance`/RunResult zinciri ve bağımsız oranlar. Kapanmayan birinci kolon ile 87 kolonda `FULL` iddiası durdurulsun.

**5. DAG'ı yürüt, takvim olarak kullanma.** 94 node ve 73/242 alias sayıları sadece tanımdır. Yapılacak ilk gerçek engine işlevi: typed role bağları, frozen expected instances, topological execution, before-run gates, revision invalidation, exact CheckResult ve FCR. Bu olmadan yeni UI sekmesi/sunucu/DAG raporu eklemeyin.

**6. Mühendislik norm ihtilaflarını ilk sprintte temizle.** Özellikle `(7.7)=0.9fcdAc` vs `0.8N0`, `ai` yatay vs `s` düşey, M2/M3/T2/T3 kare kesit körlüğü, K1 kontinuite, bütün `G+Q+E` talep nüfusu ve modelin gerçek/öneri donatısı: her biri normatif clause card + örnek + negatif test ile kapatılsın. Yanlış bir ön kabulü kalıcı engine'e taşımak, gecikmeden daha tehlikelidir.

**7. Test metriğini ürün metriğiyle değiştir.** “1306 PASS” yerine `source-qualified/check instances`, `independent-oracle-verified`, `normative-pass/fail`, `blocked-reason`, `same-run-report fidelity`, `live-ETABS accepted` yüzdeleri göster. Başarısızlık varsa fiili red; doğrulanmış sonuç varsa gerçek ilerleme. Tamamlanan Check aynı kaynak/method/cage sürümünde yeniden açılmamalı.

**8. GPT/Codex bağlamını dar tut.** Yeni sohbete yalnız bu belge, pinned HEAD, **o CHECK'in** ilgili 1–3 kaynak dosyası, gerçek fixture ve son test sonucu ver; tüm eski ZIP/sohbetleri aktif uygulama bağlamına yükleme. En fazla iki worker, bir kod sahibi, tek Supervisor kararı. Bunu sözle değil, otomatik kod sahipliği ve CI kapılarıyla uygula.

**Nihai karar:** `YENI = TEK ÜRÜN`; `BU HANDOFF = TEK PROJE BAĞLAMI`; `KOD = MEVCUT SAHİBİN TEK GERÇEK ÇALIŞMASI`; `FORMAL_COMPLIANCE=NOT_PROVEN`; `ENGINEERING_RELEASE=NOT_READY`; `COMMIT/PUSH/MERGE=HOLD`. Ürün ancak yukarıdaki mühendislik ve yazılım kapıları gerçekten kapanırsa bundan farklı bir statü alabilir.
