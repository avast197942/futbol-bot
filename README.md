# Futbol İY Analisti

PC'de çalışan, kural bazlı futbol analiz botu. İlk yarı (İY) 0,5 üst, karşılıklı gol (KG), maç sonu (MS) sonucu, MS gol çizgileri ve korner beklentisi üretir. Rakamlar kodla hesaplanır; isteğe bağlı ücretsiz modeller yalnızca kısa Türkçe yorum yazar.

> **Bahis veya yatırım tavsiyesi değildir.** Bu bir istatistik çalışmasıdır; kesinlik veya garanti içermez. Üretilen olasılıklar, öneriler ve seviyeler tahmindir. Kullanımdan doğan sorumluluk kullanıcıya aittir.

## Ne yapar

- Hafta sonu (Cuma–Pazar, TSİ) ve günlük maç listeleri
- UEFA Şampiyonlar Ligi için maç olan günlerde ayrı rapor
- Tahminlerin gerçek skorlarla tuttu/tutmadı kontrolü
- Telegram kanalına rapor (jeton ve sohbet kimliği ortam değişkeninden okunur)
- Ekran görüntüsü / maç sorusu (Telegram dinleyici + SS işçi süreci)
- Canlı maç taraması
- İsteğe bağlı Open WebUI aracı

Lig kapsamı için `KAPSAM.md` dosyasına bakın.

## Kurulum

Python 3.11+ önerilir. Windows'ta `uv` kullanılır.

1. Bu depoyu bir klasöre kopyalayın (örnek: `%USERPROFILE%\kaya\futbol`).
2. Ortam değişkenlerini tanımlayın (değerleri sohbete veya depoya yazmayın):

```text
FUTBOL_TELEGRAM_BOT_TOKEN
FUTBOL_TELEGRAM_CHAT_ID
```

Örnek: `.env.example` dosyasını `.env` olarak kopyalayın, doldurun, sonra:

```bash
set -a; source .env; set +a
```

Windows'ta `setx` ile kullanıcı ortamına yazabilirsiniz. Bu değişkenler yoksa rapor dosyaya yazılır, Telegram'a gönderilmez.

3. Görevleri kurmak için: `install_futbol.cmd`  
   Telegram'sız: `install_futbol.cmd notelegram`  
   Kaldırma: `install_futbol.cmd remove`

Elle çalıştırma: `futbol_run.cmd rapor`, `ucl`, `gunluk10`, `sonuc`, `ornek`, `kapsam`, `derin`. Göndermeden görmek için `--dry-run` veya `--no-telegram` ekleyin.

Saatlerin doğru olması için PC saat dilimi Türkiye saati (TSİ, Europe/Istanbul) olmalıdır.

## Ana dosyalar

| Dosya | Görev |
|-------|--------|
| `futbol_run.py` | Rapor üretimi ve zamanlanmış görevler |
| `futbol_lib.py` | Ortak istatistik kütüphanesi |
| `futbol_sonuc.py` | Tuttu/tutmadı kontrolü |
| `futbol_kadro.py` | Kadro / sakatlık (FotMob) |
| `futbol_kal.py` | Kalibrasyon ve güven etiketi |
| `futbol_korner.py` | İY ve MS korner beklentisi (KA-21) |
| `futbol_canli.py` | Canlı tarama |
| `futbol_tgbot.py` | Telegram dinleyicisi |
| `futbol_ss.py` | Ekran görüntüsü / maç sorusu işçisi |
| `futbol_araci.py` | Open WebUI aracı |
| `free_llm.py` | İsteğe bağlı ücretsiz model yorumu |

Gizli bilgiler yalnızca ortam değişkenlerinde durur. `.env`, `state/`, `logs/`, `rapor/` ve `cache/` depoya eklenmez.

### Kurucu/yönetici SS'i: konuya göre analiz

Grubun kurucusu ve yöneticileri (anonim yönetici dahil) ekran görüntüsünü ya da maç adını **her konuya** atabilir; bot cevabı aynı konuda, atılan mesaja yanıt olarak yazar. Yönetici denetimi `getChatMember` ile yapılır (kurucu/yönetici), sonuç 5 dakika önbellekte tutulur. Üyeler eskisi gibi yalnız 💬 Üye SS ve Sohbet konusunda cevap alır; diğer konulara yazdıkları yok sayılır.

Analiz yalnızca atıldığı konunun pazarını gösterir (hesaplar aynıdır, yalnız sunum süzülür):

| Konu | Cevapta görünen |
|---|---|
| 📊 İ.Y 0.5 Alt/Üst | yalnız İY 0,5 Alt/Üst |
| 🚩 İ.Y Korner Tahmini | yalnız İY korner (MS korner satırı yok) |
| 🎯 İlk Yarı MS | yalnız İY/MS (en olası 3 kombinasyon + İY sonucu) |
| ⚽ MS (Maç Sonucu) | MS 1/X/2 + MS gol çizgisi (0.5–3.5 Üst) |
| 🤝 KG Var/Yok | yalnız KG |
| 💬 Üye SS ve Sohbet, Günlük, Canlı, Sonuç, SS, Genel ya da bilinmeyen konu | tam analiz (değişmedi) |

İlk yarı/MS dağılımı Maçkolik tabanlı SS analizinde hesaplanan beklenen gollerden (İY ve MS) Poisson ile türetilir; 2. yarı beklentisi MS − İY'dir. Bu pazar düşük isabetlidir, bilgi amaçlıdır. Konu filtreli cevaplarda canlı maç ek bloğu yazılmaz; altbilgi (kaynak + "istatistiksel tahmindir, bahis tavsiyesi değildir") korunur. Kuyruk işleri `konu`, `yonetici`, `thread` alanlarını taşır; bu alanları olmayan eski işler tam analiz alır. Yönetici, pazar konusuna yalnız kısa bir maç adı yazarsa (soru işareti olmadan) maç bulunursa analiz edilir, bulunamazsa bot sessiz kalır.

## Test

```bash
python3 tests/test_ss_bot.py
python3 tests/test_konu_yonetici.py
```

Ağ çağrısı yapmaz ve Telegram'a göndermez.

## Uyarı

Kaynak siteler (Maçkolik, FotMob, football-data, ESPN, iddaa ve diğerleri) değişebilir veya erişilemez olabilir. Veri alınamazsa uydurulmaz; "veri yok" yazılır. Bu yazılım resmi bir bahis veya yayın aracı değildir.

## Telegram hedefleri ve otomatik temizlik
- `futbol_hedef.py`: dört hedef (CANLI, GUNLUK, SS kanalları; UYE grubu). Kimlik `FUTBOL_CHAT_<AD>` ortam değişkeninden ya da bot sohbete yönetici eklenince başlığa göre `state/chat_haritasi.json`'dan gelir; yoksa eski `FUTBOL_TELEGRAM_CHAT_ID`.
- Bot yönetici olunca açıklamaya yasal uyarı yazılır ve uyarı mesajı en üste sabitlenir.
- Üç kanala giden her mesaj `state/kanal_mesajlari.jsonl`'a yazılır; dinleyici saatte bir 47 saati dolanları siler (Telegram 48 saatten eskiyi silemez). Sabit uyarı ve üye grubu silinmez.

### Tek forum grubu (konular)
**Kurulum adımları**

1. Telegram'da adında "futbol" geçen bir grup açın. Kanal olmaz: kanallarda Konular açılamaz ve bot kanalları forum adayı saymaz.
2. Botu gruba ekleyin, grup ayarlarından Konular'ı açın; grup kendiliğinden süper gruba dönüşür.
3. Botu yönetici yapın; "Konuları yönet" (`can_manage_topics`), mesaj silme ve sabitleme yetkileri açık olmalı. Eksik yetki `state/chat_haritasi.json` içindeki `forum_durum` alanına ve loga yazılır.
4. Otomatik silme (auto-delete) kapalı olmalı; aksi halde sabitlenen yasal uyarılar silinir. Bot kendi mesajlarını 47 saatte zaten temizler.
5. Gruba bir mesaj yazın ya da `forum_kur`'u elle çağırın. Telegram çok hızlı konu açmada 429 (retry after) verebilir; bot bir kez bekleyip o konuyu yeniden dener. Yine olmazsa kısmi ilerleme kaydedilir, sonraki çağrıda eksik konular açılır.

Adında "futbol" geçen bir grup/süpergrup, Konular açık ve bot yönetici (konu yönetme, sabitleme, bilgi, silme yetkileriyle) olunca bot kendiliğinden on konu açar:

1. 📅 Günlük Maç Tahminleri (GUNLUK)
2. 📊 İ.Y 0.5 Alt/Üst (IY05)
3. 🚩 İ.Y Korner Tahmini (IYKORNER)
4. 🎯 İlk Yarı MS (IYMS)
5. ⚽ MS (Maç Sonucu) (MS)
6. 🤝 KG Var/Yok (KG)
7. 🔴 Canlı Tahmin (CANLI)
8. 📋 Günlük Sonuç Raporu (SONUC)
9. 📸 SS Alınacak Maçlar (SS)
10. 💬 Üye SS ve Sohbet (UYE)
11. ⚡ İ.Y 1.5 Alt/Üst (IY15) — canlı tarama uyarıları
12. 🔥 2.5 Alt/Üst (MS25) — canlı tarama uyarıları

Üye SS ve Sohbet dışındaki konular yalnız yöneticiye açıktır; 💬 Üye SS ve Sohbet üyelere açıktır. Açıklamaya, her konuya ve gruba yasal uyarı yazılıp sabitlenir. Kimlikler `state/chat_haritasi.json` içindedir. Eksik koşul `forum_durum` alanına yazılır. Daha önce dört konuyla kurulmuş forumda eksik konular, gruptan bir sonraki mesaj/olay geldiğinde tamamlanır; eski "🔴 Canlı Maçlar" ve "📅 Günlük Maçlar" konuları yeniden adlandırılmaz, gerekirse elle silinebilir. Canlı, günlük ve SS listesi mesajları ilgili konuya gider; üye SS cevapları yalnızca son konuda verilir. 47 saatlik temizlik Üye SS ve Sohbet dışındaki konulardaki bot mesajlarına uygulanır.

Sabah sonuç raporu (günlük liste her gün 10:45, hafta sonu Pazartesi 12:00, ŞL 10:30) Günlük Maç Tahminleri ve Günlük Sonuç Raporu konularına gittikten sonra her pazar konusu kendi sonuç tutarlılığını alır (önce 📊 İ.Y 0.5, sonra 🚩 İ.Y Korner, 🎯 İlk Yarı MS, ⚽ MS, 🤝 KG; ortak hız sınırıyla). Her konuda tutan/tutmayan maçlar ve `tuttu/değerlendirilen (%isabet)` yazar; sonucu bilinen tahmini olmayan konu atlanır. 🚩 İ.Y Korner sonuçları FotMob maç sayfalarının 1. yarı korner verisinden (`futbol_fotmob.py`, `1H + 2H == FT` doğrulamalı) çekilir; desteklenen liglerde tahmin kartlarına ayrıca bilgi amaçlı sezonluk xG/xGA satırı (`📊 xG (FotMob)`) eklenir (tahmin matematiği değişmez). Hafta sonu/ŞL kayıtlarında KG önerisi saklanmadığı için o raporlarda KG konusu atlanır; MS konusunda yalnız 1/X/2 değerlendirilir (günlük listede 1/X/2 + MS gol çizgisi). Günlük listede İY/MS için gerçek İY/MS en olası 3 kombinasyonun içindeyse tuttu sayılır (1. seçim oranı ayrıca yazılır); hafta sonu/ŞL kayıtlarında yalnız 1. seçim saklanır.

### Canlı tarama her gün (22.12.2026)

Canlı tarama (futbol_canli.py dongu, Windows görevi Futbol Canli Tarama) artık yalnızca Cumartesi/Pazar değil, **hafta içi ve hafta sonu her gün** çalışır: her gün 11:00 TSİ'de başlar; 11:00–15:00 arasında maç önü oranları toplanır, 15:00'ten gece 02:00'ye kadar (gece yarısını geçen kısım önceki günün seansının devamıdır) canlı maçlar taranır ve 🔴 Canlı Tahmin (CANLI), ⚡ İ.Y 1.5 Alt/Üst (IY15) ve 🔥 2.5 Alt/Üst (MS25) konularına uyarı yazılır. Tahmin matematiği, olasılıklar ve eşikler değişmedi.

### Canlı İ.Y 1.5 ve MS 2.5 Alt/Üst (17.12.2026)

Canlı tarama (`futbol_canli.py`), mevcut 🔴 Canlı Tahmin uyarılarına ek olarak iki yeni konuya uyarı yazar:

- ⚡ **İ.Y 1.5 Alt/Üst (IY15):** ilk yarı dk 10–40, ilk yarı golü 2'den az. İlk yarı sonuna kadar kalan gol beklentisinden Poisson ile `P(İY toplam ≥ 2)` (ÜST) ve `P(İY toplam ≤ 1)` (ALT) hesaplanır. ALT yalnızca skor 1 goldeyse ya da dk ≥ 25 ise değerlendirilir.
- 🔥 **2.5 Alt/Üst (MS25):** dk 15–80 (devre arası dahil), toplam gol 3'ten az. Maç sonuna kadar kalan gol beklentisinden `P(toplam ≥ 3)` (ÜST) ve `P(toplam ≤ 2)` (ALT). ALT yalnızca skor 2 goldeyse, devre arası/2. yarıda ya da ilk yarıda dk ≥ 35 ise değerlendirilir.

Kalan gol beklentisi mevcut canlı modelle aynı kaynaklardan gelir (canlı oran, maç önü oran, Maçkolik istatistik temposu). Eşikler: ÜST ≥ %68 Yüksek / ≥ %60 Düşük; ALT ≥ %80 Yüksek / ≥ %72 Düşük. Eşikler geçmiş veriyle kalibre edilmedi; uyarılar `state/canli_<gün>.json` içine yazılır ve `karne` ile ölçülür. Bir maç her pazarda en çok bir kez uyarılır.

Gönderim sırası: önce 🔴 Canlı Tahmin konusuna İ.Y 0.5 ÜST, sonra IY15, sonra MS25, en son 🔴 Canlı Tahmin konusuna 2. yarı uyarıları (ortak hız sınırıyla). Günlük listenin pazar dağıtımı değişmedi; yeni iki konuya günlük liste gitmez. Bu iki konuda kurucu SS'i tam analiz alır.

```
python3 tests/test_canli_altust.py
```

### Canlı sonuç karnesi ve sessiz hata bildirimi (19.12.2026)

**Canlı sonuç karnesi.** `state/canli_<gün>.json` içine yazılan canlı uyarılar gerçek sonuçla değerlendirilir (kurallar önceki `karne` ile aynıdır):

- 🔴 Canlı Tahmin (CANLI): İ.Y 0.5 Üst = ilk yarı golü ≥ 1; 2. yarı 0.5 Üst = ikinci yarıda ≥ 1 gol.
- ⚡ İ.Y 1.5 Alt/Üst (IY15): ÜST = ilk yarı toplamı ≥ 2, ALT = ilk yarı toplamı ≤ 1.
- 🔥 2.5 Alt/Üst (MS25): ÜST = maç sonu toplamı ≥ 3, ALT = maç sonu toplamı ≤ 2.

Sonuç önce Maçkolik canlı veriden (aynı gün, maç bitmişse), orada yoksa Livescore gün listesinden takım adıyla eşleştirilerek alınır; bulunamayan maç "sonuç yok" olur ve isabet oranına girmez. Her canlı konu kendi karnesini (tuttu / tutmadı / sonuç yok, isabet %, maç listesi), 📋 Günlük Sonuç Raporu (SONUC) konusu tüm canlı konuların tek mesajlık özetini alır.

Gönderim:

- `python3 futbol_canli.py karne --telegram [--gun YYYY-MM-DD] [--dry-run]`
- Canlı tarama döngüsü (`dongu`) pencere bitişinde, o günün tüm uyarıları sonuçlandıysa.
- Sabah sonuç çalışması (`futbol_run.py sonuc`): son 4 günün penceresi bitmiş ve henüz gönderilmemiş canlı günleri (önceki gün / hafta sonu) gönderilir. Pazar konularının sonuçları (İ.Y 0.5 ilk) gönderildikten sonra yapılır.

Tekrar koruması: gönderilen konu, günün state dosyasında `karne_telegram.odalar` altına işaretlenir; aynı günün karnesi aynı konuya ikinci kez gitmez. Hiç sonuçlanmış (tuttu/tutmadı) canlı uyarı yoksa mesaj gönderilmez. Tahmin matematiği, olasılıklar ve eşikler değişmedi.

**Sessiz hata bildirimi.** `futbol_run.py`, `futbol_run.py sonuc` ve `futbol_canli.py` yakalanmayan bir hatayla durursa, ayrıca `futbol_run.py rapor / gunluk10 / ucl` fikstür kaynağına ulaşamayıp 0 maç döndürürse `futbol_hedef.hata_bildir` kısa tek satırlık uyarı gönderir: görev, zaman (TSİ), hata türü/kısa mesajı ve log dosyası adı. Token, anahtar, parola, sohbet kimliği ve traceback yazılmaz. Hedef sırası: `FUTBOL_HATA_CHAT_ID` (isteğe bağlı, ör. özel sohbet) → `chat_haritasi.json` içindeki `HATA` / `ADMIN` hedefi → yalnızca yöneticiye açık SONUC konusu. Üye veya tahmin konularına gönderilmez; her bildirim `logs/hata_bildirim.log` dosyasına da yazılır. Aynı görev + aynı hata 6 saat içinde tekrar bildirilmez (`state/hata_bildirim.json`). Hata yine normal şekilde loglanır ve çıkış koduyla sonlanır.

```
python3 tests/test_canli_karne_ve_hata.py
```

**Günlük liste lig kapsamı (FB-16, 23.12.2026):** İngiltere (tüm ligler), Almanya, Fransa, Belçika, Hollanda, İspanya, İtalya, Ukrayna, Brezilya, Arjantin, Polonya, İsviçre, Norveç, İskoçya, Avustralya A-League, Türkiye Süper Lig, Portekiz Primeira Liga ve Yunanistan Super League. Ayrıntı: `KAPSAM.md`.
