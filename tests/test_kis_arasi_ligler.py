"""FB-16: günlük listeye kış arası ligleri (Türkiye Süper Lig, Portekiz Primeira Liga, Yunanistan Super League). Ağ/Telegram kullanmaz."""
import os, sys, tempfile
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.environ["FUTBOL_HOME"] = tempfile.mkdtemp()
import futbol_run as R
import futbol_lib as F
import futbol_fotmob as FM
hata = []
def kontrol(ad, k):
    print(("OK   " if k else "HATA ") + ad); (None if k else hata.append(ad))

for k, fd, espn, fm, ulke in [("TUR1", "T1", "tur.1", 71, "Türkiye"), ("POR1", "P1", "por.1", 61, "Portekiz"), ("GRE1", "G1", "gre.1", 135, "Yunanistan")]:
    r = F.REGK.get(k, {})
    kontrol(f"{k}: REGK kaydı (fd {fd}, espn {espn}, fotmob {fm})", r.get("fd") == fd and r.get("espn") == espn and r.get("fm") == fm and r.get("ulke") == ulke)
    kontrol(f"{k}: günlük listede 1. kademe", R.G10_TIER.get(k) == 1)
    kontrol(f"{k}: ülkesi G10_ULKE içinde (geçmiş yüklenir)", ulke in R.G10_ULKE)
    kontrol(f"{k}: FotMob kimliği çözülüyor", FM._fm_id(k) == fm)

for k in ("TUR2", "POR2", "GRE2"):
    kontrol(f"{k}: alt lig günlük listeye eklenmedi (5 sezon İY verisi yok)", k not in R.G10_TIER)

eski = {"ENG1", "GER1", "FRA1", "BEL1", "NED1", "ESP1", "ITA1", "UKR1", "BRA1", "ARG1", "POL1", "SUI1", "NOR1", "SCO1", "AUS1",
        "ENG2", "ENG3", "ENG4", "ENG5", "GER2", "FRA2", "BEL2", "NED2", "ESP2", "ITA2", "UKR2", "BRA2", "ARG2", "POL2", "SUI2", "NOR2", "SCO2", "SCO3", "SCO4"}
kontrol("önceki günlük liste ligleri korunuyor", eski <= set(R.G10_TIER))
kontrol("AUS1 her gün 1. kademe (değişmedi)", R.G10_TIER.get("AUS1") == 1)
kontrol("günlük liste kapsamı = eski + 3 yeni lig", set(R.G10_TIER) == eski | {"TUR1", "POR1", "GRE1"})
for ad in ("Türkiye", "Portekiz", "Yunanistan", "Avustralya A-League"):
    kontrol(f"başlık lig metninde '{ad}'", ad in R.G10_LIG_METNI)
kontrol("başlıkta eski 'hafta sonu Avustralya' ifadesi yok", "hafta sonu Avustralya" not in R.G10_LIG_METNI)

# seçim mantığı değişmedi: yeni ligler 1. kademe olarak diğer 1. liglerle aynı sinyal sırasıyla yarışır
def sinyal(r):
    return (-r["p"], 0)
ok = [dict(lig="GRE1", ev="a", dep="b", tarih="2026-12-23", saat="21:00", p=0.70),
      dict(lig="ENG1", ev="c", dep="d", tarih="2026-12-23", saat="22:00", p=0.75),
      dict(lig="SCO2", ev="e", dep="f", tarih="2026-12-23", saat="22:30", p=0.80)]
sec = R.g10_secim(ok, 2, sinyal)
kontrol("1. kademe (ENG1, GRE1) 2. kademe SCO2'den önce seçilir", {r["lig"] for r in sec} == {"ENG1", "GRE1"})

print("SONUÇ: " + ("TÜMÜ GEÇTİ" if not hata else f"{len(hata)} HATA"))
sys.exit(1 if hata else 0)
