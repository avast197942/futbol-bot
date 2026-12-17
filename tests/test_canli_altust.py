"""FB-8: canlı İ.Y 1.5 ve MS 2.5 Alt/Üst konuları, aday seçimi, yön/eşik, tekilleştirme ve İ.Y 0.5 önceliği. Ağa çıkmaz."""
import os, sys, json, math, tempfile
from datetime import datetime
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.environ["FUTBOL_HOME"] = tempfile.mkdtemp()
import futbol_hedef as H
import futbol_canli as C
import futbol_run as R

hata = []
def kontrol(ad, k):
    print(("OK   " if k else "HATA ") + ad); (None if k else hata.append(ad))

# konular
k = {a: (n, kap) for a, n, kap in H.KONULAR}
kontrol("KONULAR: IY15 eklendi ve yalnız yöneticiye açık", k.get("IY15") == ("⚡ İ.Y 1.5 Alt/Üst", True))
kontrol("KONULAR: MS25 eklendi ve yalnız yöneticiye açık", k.get("MS25") == ("🔥 2.5 Alt/Üst", True))
eski = ["GUNLUK", "IY05", "IYKORNER", "IYMS", "MS", "KG", "CANLI", "SONUC", "SS", "UYE"]
kontrol("KONULAR: eski 10 konu aynı sırada ve başlıkları değişmedi", [a for a, _n, _k in H.KONULAR][:10] == eski
        and k["UYE"][1] is False and k["IY05"][0] == "📊 İ.Y 0.5 Alt/Üst")
kontrol("KANALLAR: yeni konular temizlikte", "IY15" in H.KANALLAR and "MS25" in H.KANALLAR and "UYE" not in H.KANALLAR)
kontrol("PAZAR_KONULARI (yönetici SS) değişmedi", H.PAZAR_KONULARI == ("IY05", "IYKORNER", "IYMS", "MS", "KG"))
kontrol("günlük dağıtım 5 pazar konusunda kaldı", set(R.PAZAR_BASLIK) == {"IY05", "IYKORNER", "IYMS", "MS", "KG"})

CHAT = -1001234567890
KONU = {"GUNLUK": 2, "IY05": 6, "IYKORNER": 13, "IYMS": 17, "MS": 20, "KG": 23, "CANLI": 26, "SONUC": 29, "SS": 31, "UYE": 34,
        "IY15": 40, "MS25": 43}
os.makedirs(os.path.dirname(H.MAP), exist_ok=True)
json.dump({"forum": {"chat": CHAT, "konu": KONU}}, open(H.MAP, "w"))
kontrol("konu kimliğinden anahtar: IY15/MS25", H.konu_anahtari(40, CHAT) == "IY15" and H.konu_anahtari(43, CHAT) == "MS25")
kontrol("başlık eşleme karışmıyor", H.ad_bul("İ.Y 1.5 Alt/Üst") == "IY15" and H.ad_bul("İ.Y 0.5 Alt/Üst") == "IY05")

# aday seçimi
m = lambda per, dk, g: {"hn": "Ev", "an": "Dep", "per": per, "dk": dk, "g": g}
kontrol("İY 1.5: ilk yarı dk 20, 1-0 aday", "iy15" in C.altust_adaylari(m(1, 20, (1, 0))))
kontrol("İY 1.5: ilk yarı 1-1 (2 gol) aday değil", "iy15" not in C.altust_adaylari(m(1, 20, (1, 1))))
kontrol("İY 1.5: ikinci yarıda aday değil", "iy15" not in C.altust_adaylari(m(2, 60, (0, 0))))
kontrol("İY 1.5: dk 5 erken, aday değil", "iy15" not in C.altust_adaylari(m(1, 5, (0, 0))))
kontrol("MS 2.5: 2. yarı 1-1 aday", "ms25" in C.altust_adaylari(m(2, 60, (1, 1))))
kontrol("MS 2.5: devre arası 0-1 aday", "ms25" in C.altust_adaylari(m("IY", 45, (0, 1))))
kontrol("MS 2.5: 2-1 (3 gol) aday değil", "ms25" not in C.altust_adaylari(m(2, 60, (2, 1))))
kontrol("MS 2.5: dk 85 geç, aday değil", "ms25" not in C.altust_adaylari(m(2, 85, (1, 1))))

# yön ve eşik (beklenti sahte)
def bek(lam_rem, pay1=0.5, devre=1):
    return {"lam_rem": lam_rem, "pay1": pay1, "lam_pre": 2.7, "lam_live_rem": 1.0, "degisim": 1.0, "tempo": 1.0,
            "ist": {"sut": (5, 5)}, "oranli": True, "kaynak": ["canlı oran"], "devre": devre}
d = C.altust_degerlendir(m(1, 15, (1, 0)), "iy15", bek(3.0, 0.6))
kontrol("İY 1.5: 1-0, yüksek kalan beklenti -> ÜST", d and d["yon"] == "ÜST" and d["guven"] == "Yüksek")
d = C.altust_degerlendir(m(1, 38, (0, 0)), "iy15", bek(0.3, 0.3))
kontrol("İY 1.5: dk 38 0-0, düşük beklenti -> ALT", d and d["yon"] == "ALT")
d = C.altust_degerlendir(m(1, 15, (0, 0)), "iy15", bek(0.3, 0.3))
kontrol("İY 1.5: dk 15 0-0 ALT için erken -> uyarı yok", d is None)
d = C.altust_degerlendir(m(2, 55, (1, 1)), "ms25", bek(2.0, 0.0, 2))
kontrol("MS 2.5: 1-1 dk 55, yüksek beklenti -> ÜST", d and d["yon"] == "ÜST")
d = C.altust_degerlendir(m(2, 75, (1, 1)), "ms25", bek(0.15, 0.0, 2))
kontrol("MS 2.5: 1-1 dk 75, çok düşük beklenti -> ALT", d and d["yon"] == "ALT")
d = C.altust_degerlendir(m(2, 60, (1, 1)), "ms25", bek(0.7, 0.0, 2))
kontrol("MS 2.5: orta beklenti -> eşik altı, uyarı yok", d is None)
# Poisson doğruluğu
d = C.altust_degerlendir(m(2, 55, (1, 1)), "ms25", bek(2.0, 0.0, 2))
kontrol("MS 2.5: p = P(kalan >= 1) = 1-e^-λ", d and abs(d["p"] - (1 - math.exp(-2.0))) < 0.002)
kontrol("satır biçimi", d and "MS 2.5 ÜST" in C.altust_satir(m(2, 55, (1, 1)), d))

# yönlendirme: hedef konu yoksa gönderilmez; varsa message_thread_id
gonderilen = []
def sahte_istek(url, data=None, **kw):
    gonderilen.append(data.decode()); return {"ok": True, "result": {"message_id": 1}}
H.tg_istek = sahte_istek
os.environ["FUTBOL_TELEGRAM_BOT_TOKEN"] = "x"
kontrol("tg_gonder IY15 -> konu 40", C.tg_gonder("t", False, hedef="IY15") and "message_thread_id=40" in gonderilen[-1])
kontrol("tg_gonder MS25 -> konu 43", C.tg_gonder("t", False, hedef="MS25") and "message_thread_id=43" in gonderilen[-1])
json.dump({"forum": {"chat": CHAT, "konu": {a: b for a, b in KONU.items() if a not in ("IY15", "MS25")}}}, open(H.MAP, "w"))
n0 = len(gonderilen)
kontrol("konu yoksa IY15 gönderilmez (eski kanala düşmez)", C.tg_gonder("t", False, hedef="IY15") is False and len(gonderilen) == n0)
json.dump({"forum": {"chat": CHAT, "konu": KONU}}, open(H.MAP, "w"))

# tarama: sıra ve tekilleştirme
C.now = lambda: datetime(2026, 12, 19, 18, 0)
C.aktif_mi = lambda t: True
C.mac_onu_guncelle = lambda *a, **k: {}
SP = os.path.join(tempfile.mkdtemp(), "canli.json")
C.state_yolu = lambda t: SP
maclar = [{"hn": "A", "an": "B", "iid": 1, "dk": 50, "per": "IY", "g": (0, 0), "tur": "y2"},
          {"hn": "C", "an": "D", "iid": 2, "dk": 25, "per": 1, "g": (0, 0), "tur": "iy05"},
          {"hn": "E", "an": "F", "iid": 3, "dk": 60, "per": 2, "g": (1, 1), "tur": None},
          {"hn": "G", "an": "H", "iid": 4, "dk": 20, "per": 1, "g": (1, 0), "tur": None}]
C.canli_maclar = lambda: maclar
C.aday_turu = lambda mm: mm["tur"]
C.degerlendir = lambda mm, tur, pre: {"guven": "Yüksek", "p": 0.8, "kaynak": [], "degisim": None, "tempo": None}
C.beklenti_hesapla = lambda mm, pre: bek(3.0, 0.6, mm["per"])
sira = []
def sahte_tg(metin, dry, hedef="CANLI"):
    sira.append((hedef, metin)); return True
C.tg_gonder = sahte_tg
C.time.sleep = lambda s: None
C.tara(dry=False, no_tg=False, zorla=True)
hedefler = [h for h, _ in sira]
kontrol("sıra: İY 0.5 ilk, sonra IY15, MS25, en son 2. yarı", hedefler == ["CANLI", "IY15", "MS25", "CANLI"]
        and "İY 0.5 ÜST" in sira[0][1] and "2. YARI" in sira[3][1])
kontrol("IY15 mesajında İY 1.5, MS25 mesajında MS 2.5", "İY 1.5" in sira[1][1] and "MS 2.5" in sira[2][1])
st = json.load(open(SP))
kontrol("tekilleştirme kaydı yazıldı", any(x.startswith("iy15|") for x in st["gonderilen"]) and any(x.startswith("ms25|") for x in st["gonderilen"]))
sira.clear()
C.tara(dry=False, no_tg=False, zorla=True)
kontrol("ikinci taramada aynı maçlar tekrar gönderilmez", sira == [])

print("\nSONUÇ:", "TÜMÜ GEÇTİ" if not hata else f"{len(hata)} HATA")
sys.exit(1 if hata else 0)
