# YENI — Hangi hesabı teslim ediyoruz?

**Current dispatch · recovery step 2.** The historical G6 run reopens with matching outputs. The current V36 edition rejects its first supplementary receipt, and a fresh offline CLI input reproduces the defect through HTTP. The next task is one integrated production run with verified CLI and web outputs. V37 is parked. [Measured replay and repair criteria](../supervisor/RECOVERY_AFTER_V36.md#step-1-results).

**Ürün:** Mühendis bir bina seçer, bir kontrolü açar ve “hangi katta, hangi elemanda, hangi yükte, hangi sınır ne kadar sağlandı veya aşıldı?” sorusunun cevabını görür. Aynı satır, girdisi ve hesabıyla yazdırılabilir rapora geçer. Bir veri eksikse eleman ve eksik alan raporda görünür.

**2 Aralık 2026 · Başlangıç kaydı `fa50aa0e` · tek worker.** Bu bina için mühendislik kararı **NOT_READY**.

| Ekran | Bugün kullanıcı ne görebilir? | Bir sonraki işlem |
|---|---|---|
| **3.1 · Göreli kat ötelemesi** | Üç kat ve iki yönde 6/6 ETABS maksimumu 0,008 sınırını sağlıyor. Kritik +9,00 m, RSY, nokta etiketi 60, etkin öteleme 25,116 mm, kullanım %26,17. | 2.1’de DD-3 ve dolgu girdilerini, 3.1’de [altı sonucu](../supervisor/report_sprints/01.md#project-storeys) aç. Örneklerde 47/48 sayısal uyum var. |
| **4.3 · TS 500 kolon basıncı** | 87 kolon × 11 atanmış birleşim. 7.638 kaynak kuvvet satırından 957/957 çift eşleştirilmiş. C29 / 225, +0,00, Grav_Ult, kesit 0: 3.240,4658 / 13.440 kN = %24,1106. | [V02](../supervisor/report_sprints/02.md#v02) |
| **4.3 · TBDY kolon basıncı** | C29 / 225, Duct_SeisY, I ucu 0,000 m, Min. 2.539,014 / 8.960,000 kN, kullanım %28,34. | [Sekiz deprem birleşimi, üç kesit, 48/48 kayıt.](../supervisor/report_sprints/02.md#v03-delivery) |
| **1.5 · Kat deprem ağırlığı** | Beş yük durumunun toplamı üç katta ve tabanda WGHT ile örtüşüyor. | [Bileşenleri ve taban tepkisini aç.](../supervisor/report_sprints/03.md#v04-project) |

V04’te öz kütle −0,0153 t, yüklerden gelen kütle +11,5699 t fark veriyor. Net +11,5546 t’nin fiziksel nedeni açık. [V04 bileşen tablosu](../supervisor/report_sprints/03.md#v04-group-mass).

**2.2 · Yönsel periyot.** User Defined periyot girerken aktif modelin 1. mod periyodunu kullanın. İlk mod X veya Y yönünde olabilir. Kompakt modelin 1. mod periyodu 0,470 s, ana modelinki 0,557 s. Proje sahibi çözümü hızlandırmak için ana modelden bir kat ve bazı elemanların çıkarıldığını bildirdi. 2 Aralık güncel ETABS çözümünde LC_EQX ve LC_EQY için 0,470 s doğrulandı. [V05](../supervisor/report_sprints/03.md#v05-project)

**2.2 · Modal etkin kütle.** Kompakt modelde ilk 79 mod yeterli. X yönü %95’e 73. modda, Y yönü 79. modda ulaşıyor. Ekran ve mühürlü rapor 100 modun tamamını gösteriyor. Sırada eşdeğer yatay yükün katlara dağılımı var. [V06](../supervisor/report_sprints/03.md#v06-project) · [V07](../supervisor/report_sprints/03.md#v07)

## C1/72 için ayrı +%5 uç ölçümü geldiğinde

1. Reçeteden **CHK-105** ve §5.4’ü aç. Örnek 6 s.18’de SB207 satırını oku. Kaynakta h = 4,50 m, azaltılmış fark 5,61 mm, etkin fark 44,91 mm, λ = 0,3999. Basılı etkin farkla 0,3999 × 44,91 / 4500 = 0,003991. Basılı azaltılmış farkla 5,61 × 8 = 44,88 mm. İki hesabın başlangıç değerini ve basım hassasiyetini göster.
2. Kendi binamızda kayıtlı geometriden bir gerçek düşey eleman, kat, yön ve dışmerkezlik dalı seç. Kaynak aramadan önce beklenen iki uç kimliğini ve kat yüksekliğini yaz. Aynı çözümde uygun analiz adımını doğrula. Spektral çözümde göreli hareketi mod bazında uyumlu iki uçtan elde edip geçerli birleştirme yöntemini belgele veya doğrudan aynı fiziksel göreli cevabın doğrulanmış kaydını kullan. Bağımsız üst ve alt Max/Min değerlerini çıkararak çift üretme.
3. Aynı yön için R, I, dönem ve DD3/DD2 oranı ile dolgu bağlantısını kaynağa bağla. Birimleri bir kez dönüştür. Mevcut öteleme hesabıyla Δ, δ = (R/I)Δ ve λδ/h üret. İlk çıktıda şu sütunlar yer alsın: kat, eleman, üst/alt nokta, yön, dışmerkezlik, vaka/adım, h, Δ, δ, λ, oran, sınır, sonuç ve kaynak.
4. Çıkış kanıtı bir mühürlü satırdır. Satırı bağımsız elle hesapla ve 3.1 ekranı ile yazdırılan raporda aynı anahtar, birim, değer ve kararı göster. Yanlış alt uç veya başka dışmerkezlik verildiğinde sonucun reddedildiğini dene. Sonra aynı kontrolü geometriden beklenen kat/yön/dal listesine genişlet. Tek satır geçtiğinde bina geneli açık kalır.
5. Uyumlu kayıt bulunamazsa denenen kaynak, eksik iki uç/modal alan, beklenen ve ölçülen sayı ile yeniden başlama koşulunu bir kez kaydet. Satırı eksik bırak. Bir sonraki bağımsız karta geç. Defalarca aynı kaynağı açmak yeni teslim sayılmaz.

## Sonraki teslimler

| Sıra | Kullanıcıya teslim | İlk tanık ve detay |
|---|---|---|
| 1 | Etkin kat ötelemesi | [3.1, örnek ve proje kabul kartı](../supervisor/report_sprints/01.md) |
| 2 | Kolon basıncı | [4.3, bitmiş TS 500 satırı ve sıradaki TBDY satırı](../supervisor/report_sprints/02.md) |
| 3 | Bina davranışı ve kolon | [Kat ağırlığından ötelemeye, ikinci mertebeye ve kesit kapasitesine](../supervisor/report_sprints/03.md) |
| 4 | Kiriş ve birleşim | [KB241 eğilme, KB201 kesme, KB239 burulma ve SB201 birleşimi](../supervisor/report_sprints/04.md) |
| 5 | Perde ve bağ kirişi | [PB301 kesit, gövde, kesme ve ayrı bağ kirişi](../supervisor/report_sprints/05.md) |
| 6 | Döşeme, servis ve diyafram | [DB212 donatı, DB315 sehim, çatlak ve kesit aktarımı](../supervisor/report_sprints/06.md) |
| 7 | Radye ve zemin | [Temel tepkisi, temas, SB302/P14 zımbalama ve şerit donatısı](../supervisor/report_sprints/07.md) |

Her satır bir **faz**; her bağlantının altındaki numaralı kart **tek iş emri**. Worker yalnız sıradaki kartı açar. Kart başına eski kanıtı önce bulur, yalnız eksik halkayı tamamlar, kabul ölçütünü raporlar. Bir sonraki bağımsız projede doğrulama, desteklenen **aynı kontrolü** başka bina ve bağımsız referansla tekrarlamaktır. Örnek 1 ve 6 aynı yerleşimin farklı kısımlarıdır.

**Park edilen işler.** G6-A1–A4 ve aynı kaynaklı bina tekrarı tamamlandı. W22/1106 0/7, W23/920 21/35, her iki detay HOLD. 7.21’de dört kabuk ucu var, sınırı kesen uçların 0/6’sı, iç uçların 0/4’ü okunmuş. Kalan vektör belirsiz. Yalnız aynı çözümde ilgili uç etkileri veya bağımsız tam denge kanıtı gelirse devam edilir. C104 yatay 0/76 ve düşey 76/76. Yatay için ayrı sonuç yedeği gerekir. Bu işlerin hiçbiri 3.1’in başlangıç koşulu değildir.

[Master handoff ve mimari](MASTER_HANDOFF.md) · [Repo görev sırası](../supervisor/WORKER_PLAN.json) · [Reçete](../engineering/reference/recipe_20261118/delivery/RECIPE.md) · [Örnek 6](https://drive.google.com/file/d/1F_S3sC-K4xlBZxYhR_u41blScSJkin1_/view) · [Örnek 1](https://drive.google.com/file/d/1IfO8f08ttSGGduX_0iEWrtgEQTNbS8H_/view)
