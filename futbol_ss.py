"""⚽ Futbol SS Analiz Botu (25.11.2026) - ekran görüntüsü / maç sorusu için derin analiz işçisi. Ücretsiz kaynaklar; Grok kotası 0.

Mimari (çakışmasız): Telegram'ı YALNIZCA futbol_tgbot.py dinler (getUpdates tek süreç). Fotoğraf ve maç soruları
state\\ss_kuyruk\\ klasörüne iş dosyası olarak yazılır; bu işçi ('Futbol SS Analiz Botu' görevi) kuyruğu işler ve cevabı aynı bot
kimliğiyle sendMessage ile gönderir (sendMessage dinlemeyle çakışmaz). Yetki kontrolü dinleyicide yapılır.

Tahmin SIRASI (her maç için):
 (a) iki takımın son 5 sezonluk İY performansı (Maçkolik takım fikstürü, tüm resmi maçlar; ev sahibi evde / deplasman deplasmanda ayrı).
     5 sezon yoksa bulunan kadarı kullanılır ve mesajda yazılır.
 (b) aralarındaki son 20 maç (Maçkolik 'Aralarındaki Bütün Maçlar'): İY gol var, KG, MS 2.5 üst.
 (c) form ağırlığı: güncel sezon 1.0, önceki sezonlar 0.8/0.6/0.45/0.3; son 6 maç ×2.
 (d) kadro/sakatlık (FotMob, kayıtlı liglerde): golcü veya ilk kaleci eksikse güven bir kademe düşer (+ küçük İY düzeltmesi).
 (e) motivasyon notu: puan durumu (küme düşme / zirve yarışı), derbi listesi, 3 gün içinde başka maç (rotasyon riski).
 (f) oranlar YALNIZCA destek: iddaa maç önü (yoksa görüntüdeki oran) -> ima edilen olasılık; bizimki ≥5 puan yüksekse 'değerli'.
 (g) veri yetersiz ya da çelişkiliyse 'Veri yetersiz, pas'.
Karne: her tahmin state\\ss_karne.json'a yazılır; maç bittikten sonra (Maçkolik sonuç) tuttu/tutmadı işlenir, lig bazında isabet tutulur.
Kullanım: futbol_ss.py                 (kuyruk işçisi; tek kopya, kilit 47243)
          futbol_ss.py --test-foto resim.png [--not metin] [--tarih YYYY-MM-DD]   (Telegram'a göndermez)
          futbol_ss.py --test-mac <maçkolik_id> [--tarih YYYY-MM-DD] [--soru "KG var mı"]   (maç önü analizi; --tarih öncesi veriyle)
          futbol_ss.py --test-metin "Atalanta Inter"   |   karne [--yazdir]   |   karne-isle
"""
import json, math, os, re, socket, subprocess, sys, time, urllib.request, html as _html
from datetime import date, datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import futbol_canli as C          # env_yukle() burada çalışır
import futbol_tgbot as T
F = C.F
import futbol_korner as KR      # KA-21: korner beklentisi
try:
    import futbol_kadro as KD
except Exception:                 # kadro modülü yoksa analiz yine çalışır
    KD = None

LOGN = "futbol_ss"
KUYRUK = os.path.join(C.STATE_D, "ss_kuyruk")
HATALI = os.path.join(KUYRUK, "hatali")
KARNE = os.path.join(C.STATE_D, "ss_karne.json")
NABIZ = os.path.join(C.STATE_D, "futbol_ss_nabiz.txt")
GECMIS = os.path.join(C.STATE_D, "futbol_ss_gecmis.jsonl")
RAPOR = os.path.join(F.HOME, "rapor", "ss_karne.md")
CK = os.path.join(F.CACHE, "mackolik")
KILIT_PORT = 47243
AD = "⚽ Futbol SS Analiz Botu"
NOT = "İstatistiksel tahmindir, kesinlik yoktur; bahis tavsiyesi değildir."
REF = "https://arsiv.mackolik.com/"
MK_GUN = "https://vd.mackolik.com/livedata?date={}"
MK_H2H = "https://arsiv.mackolik.com/Comparison/AllMatches.aspx?id={}"
MK_TAKIM = "https://arsiv.mackolik.com/AjaxHandlers/TeamHandler.aspx?command=teamtabs&id={}&seasonName={}&type=1&viewType=0"
MK_STATS = "https://arsiv.mackolik.com/AjaxHandlers/MatchHandler.aspx?command=rbStats&id={}"
MK_PUAN = "https://arsiv.mackolik.com/AjaxHandlers/StandingHandler.aspx?command=matchStanding&id={}&sv=1"
SEZ_W = (1.0, 0.8, 0.6, 0.45, 0.3)
FORM_N, FORM_X = 6, 2.0
# lig bağımsız genel önseller (çekim noktası; Avrupa/dünya ligleri ortalamasına yakın, yuvarlak)
ON = dict(iy=0.70, kg=0.50, u15=0.75, u25=0.50, u35=0.27, u05=0.92, gf1_h=0.65, gf1_a=0.52, gf_h=1.45, gf_a=1.15)
K_TAKIM, K_H2H = 8.0, 6.0
DEGER_FARK = 0.05
MIN_HT = 10            # takım başına en az HT'li maç (yoksa pas)
DERBI = [("galatasaray", "fenerbahce"), ("galatasaray", "besiktas"), ("fenerbahce", "besiktas"), ("trabzonspor", "fenerbahce"),
         ("inter", "milan"), ("roma", "lazio"), ("juventus", "torino"), ("genoa", "sampdoria"), ("napoli", "roma"),
         ("real madrid", "atletico madrid"), ("barcelona", "espanyol"), ("barcelona", "real madrid"), ("sevilla", "betis"), ("athletic", "real sociedad"),
         ("arsenal", "tottenham"), ("liverpool", "everton"), ("manchester united", "manchester city"), ("liverpool", "manchester united"),
         ("chelsea", "arsenal"), ("celtic", "rangers"), ("benfica", "sporting"), ("benfica", "porto"), ("porto", "sporting"),
         ("ajax", "feyenoord"), ("ajax", "psv"), ("psg", "marsilya"), ("lyon", "saint etienne"), ("borussia dortmund", "schalke"),
         ("bayern", "borussia dortmund"), ("hamburg", "werder bremen"), ("boca juniors", "river plate"), ("flamengo", "fluminense"),
         ("corinthians", "palmeiras"), ("olympiakos", "panathinaikos"), ("club brugge", "anderlecht"), ("dinamo zagreb", "hajduk split"),
         ("crvena zvezda", "partizan"), ("rapid wien", "austria wien"), ("young boys", "basel"), ("legia", "lech")]
TR_EN = {"marsilya": "Marseille", "bayern munih": "Bayern Munich", "sporting lizbon": "Sporting CP", "kopenhag": "Copenhagen",
         "kizilyildiz": "Crvena Zvezda", "lizbon": "Lisbon", "bruj": "Club Brugge", "atletico madrid": "Atletico Madrid",
         "manchester utd": "Manchester United", "monako": "Monaco", "lion": "Lyon", "nice": "Nice", "brest": "Brest"}
SS_ISTEM = """Bu bir futbol ekran görüntüsü (iddaa bülteni, canlı skor sitesi, bahis uygulaması veya TV). Görünen bilgileri OKU, tahmin etme.

**ÖNEMLİ KURAL:** Yalnızca ANA / ODAKLANILAN / EN BELİRGİN maçı çıkar. 
- Görüntüde birden fazla maç varsa (bülten, liste, önerilen maçlar, altta görünen diğer karşılaşmalar vb.) yalnızca en üstteki, vurgulanan veya ana detay olarak gösterilen TEK maçı yaz.
- Diğer maçları (Konyaspor-Gaziantep, Amedspor-Alanyaspor gibi yan/alt maçlar dahil) asla yazma.
- Kullanıcı notu varsa, notta geçen takımlara ait maçı önceliklendir.
- Çıktıda maclar dizisinde en fazla 1 eleman olsun.

Yalnızca şu JSON'u döndür (görünmeyen alan null):
{\