"""FB-7: günlük liste penceresi (o gün 24:00 TSİ'ye kadar) ve günlük sınır (Pzt–Per 20, Cum–Paz 30). Ağ/Telegram kullanmaz."""
import os, sys, tempfile
from datetime import date
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.environ["FUTBOL_HOME"] = tempfile.mkdtemp()
import futbol_run as R
hata = []
def kontrol(ad, k):
    print(("OK   " if k else "HATA ") + ad); (None if k else hata.append(ad))

iso = "2026-12-17"
kontrol("pencere 00:00–24:00", R.g10_pencere(date(2026, 12, 17)) == ("00:00", "24:00") and R.g10_pencere(date(2026, 12, 19)) == ("00:00", "24:00"))
kontrol("23:59 aynı gün dahil", R.g10_pencerede({"tarih": iso, "saat": "23:59"}, iso))
kontrol("15:00 öncesi (ör. 13:00) aynı gün dahil", R.g10_pencerede({"tarih": iso, "saat": "13:00"}, iso))
kontrol("ertesi gün 00:00 hariç", not R.g10_pencerede({"tarih": "2026-12-18", "saat": "00:00"}, iso))
kontrol("ertesi gün 03:00 hariç", not R.g10_pencerede({"tarih": "2026-12-18", "saat": "03:00"}, iso))
src = open(os.path.join(HERE, "futbol_run.py"), encoding="utf-8").read()
kontrol("başlamamış filtresi korunuyor", 'm["durum"] in ("NS", "")' in src)

for d, bek in [(date(2026, 12, 14), 20), (date(2026, 12, 15), 20), (date(2026, 12, 16), 20), (date(2026, 12, 17), 20),
               (date(2026, 12, 18), 30), (date(2026, 12, 19), 30), (date(2026, 12, 20), 30)]:
    kontrol(f"sınır {d} ({d.strftime('%a')}) = {bek}", R.g10_limit(d) == bek)

def sinyal(r):
    return (-r["p"], 0)
def mk(lig, i, p):
    return {"lig": lig, "ev": f"{lig}e{i}", "dep": f"{lig}d{i}", "tarih": iso, "saat": "20:00", "p": p}
t1 = [mk("ENG1", i, 0.90 - i * 0.001) for i in range(12)]
t2 = [mk("GER2", i, 0.80 - i * 0.001) for i in range(25)]
sec = R.g10_secim(t1 + t2, 20, sinyal)
kontrol("20: 1. lig 12 yetmezse 2. lig ile 20'ye tamamlanır", len(sec) == 20 and sum(r["lig"] == "ENG1" for r in sec) == 12)
sec = R.g10_secim(t1 + t2, 30, sinyal)
kontrol("30: 1. lig 12 yetmezse 2. lig ile 30'a tamamlanır", len(sec) == 30 and sum(r["lig"] == "ENG1" for r in sec) == 12)
t1b = [mk("ENG1", i, 0.70 - i * 0.001) for i in range(35)]
sec = R.g10_secim(t1b + t2, 30, sinyal)
kontrol("1. lig yeterliyse sadece en güçlü 1. lig maçları", len(sec) == 30 and all(r["lig"] == "ENG1" for r in sec) and min(r["p"] for r in sec) >= 0.70 - 29 * 0.001 - 1e-9)
sec = R.g10_secim(t1[:5] + t2[:3], 20, sinyal)
kontrol("az maç varsa olan kadarı", len(sec) == 8)

# 30 maçlık mesaj bölme: her parça Telegram 4096 sınırının altında
blok = []
for i in range(1, 31):
    r = dict(lig="ENG1", ev="Uzun Ev Sahibi Takım Adı " * 2 + str(i), dep="Uzun Deplasman Takım Adı " * 2, tarih=iso, saat="21:00", p=0.75,
             guven="Orta", ms={"1": .5, "X": .3, "2": .2}, combo=[("1/1", .3)], ms_ust=None, kg=None, ev_o05=80, n_ev=100, dep_o05=70,
             n_dep=100, s20={}, lam_ev=.6, lam_dep=.6, lig_o05=.7)
    blok.append("\n".join(R.g10_satirlar(i, r, "ÜST", 0.75)))
parts, cur = [], ""
for b in blok:
    if cur and len(cur) + len(b) + 2 > 3800:
        parts.append(cur); cur = b
    else:
        cur = b if not cur else cur + "\n\n" + b
parts.append(cur)
kontrol(f"30 maç bölündü ({len(parts)} parça), her parça < 4096", len(parts) >= 1 and all(len(p) < 4096 for p in parts) and sum(p.count("\n    Gerekçe") for p in parts) == 30)
pm = R.pazar_mesajlari([(dict(r, korner={"yok": "x"}), "ÜST") for r in [dict(lig="ENG1", ev=f"Ev{i}", dep=f"Dep{i}", tarih=iso, saat="21:00", p=.7, guven="Orta", ms={"1": .5, "X": .3, "2": .2}, combo=[], ms_ust=None, kg=None) for i in range(30)]], iso, "2026-12-18")
kontrol("pazar konusu başlığı 24:00'e kadar", "24:00 TSİ'ye kadar" in pm["IY05"][0])
kontrol("pazar konusu parçaları < 4096", all(len(p) < 4096 for v in pm.values() for p in v))
print("SONUÇ:", "TÜMÜ GEÇTİ" if not hata else f"{len(hata)} HATA")
sys.exit(1 if hata else 0)
