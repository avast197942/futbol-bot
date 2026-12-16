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
kontrol("korner yoksa kısa bilgi", "uygun" in m2["IYKORNER"][0])

giden = []
R.tg_send = lambda parts, dry, hedef="GUNLUK": giden.append((hedef, H.konu(hedef), dry)) or True
R.pazar_konularina_gonder(sec, "2026-12-16", "2026-12-17")
kontrol("gönderim hedefleri ve konu kimlikleri", [(h, k) for h, k, _ in giden] == [("IY05", 6), ("IYKORNER", 13), ("IYMS", 17), ("MS", 20), ("KG", 23)])
json.dump({}, open(H.MAP, "w")); giden.clear()
R.pazar_konularina_gonder(sec, "2026-12-16", "2026-12-17")
kontrol("forum yoksa gönderim yok", not giden)
print("\nSONUÇ:", "TÜMÜ GEÇTİ" if not hata else f"{len(hata)} HATA")
