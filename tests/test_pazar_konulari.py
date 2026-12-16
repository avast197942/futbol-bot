"""Günlük listenin pazar konularına yönlendirilmesi (sunum). Ağ kullanmaz, Telegram'a göndermez."""
import os, sys, tempfile
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.environ["FUTBOL_HOME"] = tempfile.mkdtemp()
import json
import futbol_hedef as H
import futbol_run as R
hata = []
def kontrol(ad, k):
    print(("OK   " if k else "HATA ") + ad); (None if k else hata.append(ad))

CHAT = -1001234567890
KONU = {"GUNLUK": 2, "IY05": 6, "IYKORNER": 13, "IYMS": 17, "MS": 20, "KG": 23, "CANLI": 26, "SONUC": 29, "SS": 31, "UYE": 34}
os.makedirs(os.path.dirname(H.MAP), exist_ok=True)
json.dump({"forum": {"chat": CHAT, "konu": KONU}}, open(H.MAP, "w"))

lig = next(iter(R.F.REGK))
def mac(i, kor=True):
    r = dict(lig=lig, ev=f"Ev{i}", dep=f"Dep{i}", tarih="2026-12-16", saat="21:00", p=0.72, guven="Orta",
             ms={"1": 0.45, "X": 0.27, "2": 0.28}, combo=[("1/1", 0.31), ("X/1", 0.2), ("1/X", 0.15)],
             ms_ust={"p": {"0.5": 0.93, "1.5": 0.76, "2.5": 0.5, "3.5": 0.27}}, kg={"p": 0.55},
             ev_o05=80, n_ev=100, dep_o05=70, n_dep=100, s20={}, lam_ev=0.6, lam_dep=0.6, lig_o05=0.7)
    r["korner"] = ({"mu_iy": 4.9, "mu_ms": 10.9, "p_iy": {"3.5": 0.71, "4.5": 0.5}, "p_ms": {"8.5": 0.7, "9.5": 0.6, "10.5": 0.5},
                    "oneri_iy": "3.5 ÜST", "oneri_iy_p": 0.71, "oneri_ms": "8.5 ÜST", "oneri_ms_p": 0.73,
                    "ev_sez": 5, "dep_sez": 5, "ev_n": 50, "dep_n": 50, "ev": "Ev", "dep": "Dep", "ev_kaz": 5, "ev_ver": 4,
                    "dep_kaz": 4, "dep_ver": 5, "kaynak": "fd", "h2h_n": 0} if kor else {"yok": "veri yok"})
    return r
sec = [(mac(1), "ÜST"), (mac(2, kor=False), "ÜST")]
m = R.pazar_mesajlari(sec, "2026-12-16", "2026-12-17")
kontrol("5 pazar konusu", set(m) == {"IY05", "IYKORNER", "IYMS", "MS", "KG"})
t = {k: "\n".join(v) for k, v in m.items()}
kontrol("IY05: İY 0,5 var, KG/MS yok", "İY 0,5 ÜST" in t["IY05"] and "KG (" not in t["IY05"] and "MS 1/X/2" not in t["IY05"])
kontrol("IYKORNER: yalnız kornerli maç, İY korner", "Ev1 - Dep1" in t["IYKORNER"] and "Ev2 - Dep2" not in t["IYKORNER"] and "İY Korner" in t["IYKORNER"] and "MS beklenen" not in t["IYKORNER"])
kontrol("IYMS: combo", "1/1" in t["IYMS"] and "en olası 1/1" in t["IYMS"])
kontrol("MS: 1/X/2 + gol", "MS 1/X/2" in t["MS"] and "MS gol" in t["MS"] and "KG (" not in t["MS"])
kontrol("KG: KG", "KG (karşılıklı gol)" in t["KG"] and "MS 1/X/2" not in t["KG"])
m2 = R.pazar_mesajlari([(mac(3, kor=False), "ÜST")], "2026-12-16", "2026-12-17")
kontrol("korner yoksa kısa bilgi", "Bugün bu pazar için uygun maç yok." in m2["IYKORNER"][0])

giden = []
R.tg_send = lambda parts, dry, hedef="GUNLUK": giden.append((hedef, H.konu(hedef), dry)) or True
R.pazar_konularina_gonder(sec, "2026-12-16", "2026-12-17")
kontrol("gönderim hedefleri ve konu kimlikleri", [(h, k) for h, k, _ in giden] == [("IY05", 6), ("IYKORNER", 13), ("IYMS", 17), ("MS", 20), ("KG", 23)])
json.dump({}, open(H.MAP, "w")); giden.clear()
R.pazar_konularina_gonder(sec, "2026-12-16", "2026-12-17")
kontrol("forum yoksa gönderim yok", not giden)

# ---- pazar başına alt küme: yalnızca o pazarda tahmini olan maçlar
a = mac(1)                                   # her pazarda tahmin var
b = mac(2, kor=False)                        # korner verisi yok
c = mac(3); c["korner"]["oneri_iy"] = None   # korner verisi var ama İY korner önerisi pas
d = mac(4); d["ms"] = None                   # MS 1/X/2 yok
e = mac(5); e["kg"] = None                   # KG yok
f = mac(6); f["combo"] = []                  # İY/MS yok
g = mac(7); g["p"] = None                    # İY 0,5 yok
sec3 = [(x, "ÜST") for x in (a, b, c, d, e, f, g)]
t3 = {k: "\n".join(v) for k, v in R.pazar_mesajlari(sec3, "2026-12-16", "2026-12-17").items()}
def var(k, i):
    return f"Ev{i} - Dep{i}" in t3[k]
kontrol("IY05: p olmayan maç dışarıda, diğerleri içeride", not var("IY05", 7) and all(var("IY05", i) for i in (1, 2, 3, 4, 5, 6)))
kontrol("IYKORNER: korner verisi yok veya İY önerisi pas olan dışarıda", var("IYKORNER", 1) and not var("IYKORNER", 2) and not var("IYKORNER", 3))
kontrol("MS: MS dağılımı olmayan dışarıda", not var("MS", 4) and var("MS", 1) and var("MS", 5))
kontrol("KG: KG olmayan dışarıda", not var("KG", 5) and var("KG", 1) and var("KG", 4))
kontrol("IYMS: combo olmayan dışarıda", not var("IYMS", 6) and var("IYMS", 1))
m4 = R.pazar_mesajlari([(dict(mac(8), ms=None), "ÜST")], "2026-12-16", "2026-12-17")
kontrol("MS konusu boşsa kısa bilgi", "Bugün bu pazar için uygun maç yok." in m4["MS"][0])

# ---- hafta sonu / ŞL raporu: listelenen maçlar + pazar başına filtre
def gun(x, tarih, p=0.7):
    x = dict(x); x["tarih"] = tarih; x["p"] = p; return x
ist_lig = next(k for k, v in R.F.REGK.items() if v["grup"] == "istenen")
gen_lig = next(k for k, v in R.F.REGK.items() if v["grup"] != "istenen")
g1 = [dict(gun(mac(10 + i), "2026-12-18"), lig=gen_lig) for i in range(3)]
g1[2] = dict(g1[2], lig=ist_lig)
g2 = [dict(gun(mac(20 + i), "2026-12-19"), lig=gen_lig) for i in range(2)]
g2[1]["korner"] = {"yok": "veri yok"}
ms_ek = dict(gun(mac(30), "2026-12-19"), lig=gen_lig)          # yalnızca MS sonuç analizinde listelenen maç
ms_yok = dict(gun(mac(31), "2026-12-19"), lig=gen_lig, ms=None)
pd = {"2026-12-18": g1, "2026-12-19": g2}
a4 = {"ms": {"2026-12-19": {"1": [(0.5, ms_ek), (0.4, g2[0])], "X": [], "2": [(0.45, ms_yok)]}}}
sec4 = R.rapor_pazar_maclari(pd, ["2026-12-18", "2026-12-19"], 2, 1, a4, 3)
adlar = [r["ev"] for r, _ in sec4]
kontrol("rapor listesi: genel ilk 2 + istenen ilk 1 + MS bloğu, tekrarsız", adlar == ["Ev10", "Ev11", "Ev12", "Ev20", "Ev21", "Ev30", "Ev31"])
m5 = R.pazar_mesajlari(sec4, "2026-12-18", "2026-12-19", kaynak="hafta sonu raporu", donem="18 Aralık 2026 – 20 Aralık 2026 (TSİ)")
t5 = {k: "\n".join(v) for k, v in m5.items()}
kontrol("hafta sonu başlığı ve tarihli saat", "hafta sonu raporu" in t5["IY05"].split("\n")[0] and "1) 18.12 " in t5["IY05"])
kontrol("hafta sonu IYKORNER: korner verisi olmayan dışarıda", "Ev21 - Dep21" not in t5["IYKORNER"] and "Ev10 - Dep10" in t5["IYKORNER"])
kontrol("hafta sonu MS: MS dağılımı olmayan dışarıda, MS bloğu maçı içeride", "Ev31 - Dep31" not in t5["MS"] and "Ev30 - Dep30" in t5["MS"])
giden.clear()
json.dump({"forum": {"chat": CHAT, "konu": KONU}}, open(H.MAP, "w"))
R.pazar_konularina_gonder(sec4, "2026-12-18", "2026-12-19", kaynak="Şampiyonlar Ligi raporu", donem="x", etiket="UCL")
kontrol("rapor dağıtımı 5 pazar konusuna", [h for h, _, _ in giden] == ["IY05", "IYKORNER", "IYMS", "MS", "KG"])
print("\nSONUÇ:", "TÜMÜ GEÇTİ" if not hata else f"{len(hata)} HATA")
