"""FB-15: canlı tarama hafta içi ve hafta sonu her gün çalışır (aktif_mi, tara ön-oran penceresi, dongu gün/saat sınırları). Ağa çıkmaz."""
import os, sys, tempfile
from datetime import datetime, timedelta
from unittest.mock import patch

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.environ["FUTBOL_HOME"] = tempfile.mkdtemp()
import futbol_lib as F
import futbol_canli as C

TZ = F.now().tzinfo
hata = 0
def kontrol(ad, kosul):
    global hata
    print(("OK   " if kosul else "HATA ") + ad)
    if not kosul:
        hata += 1

def dt(g, saat, dk=0):
    return datetime(2026, 12, g, saat, dk, tzinfo=TZ)

# 21.12.2026 Pazartesi ... 27.12.2026 Pazar
for g in range(21, 28):
    ad = dt(g, 12).strftime("%a %d.%m")
    kontrol(f"{ad}: 15:00 aktif", C.aktif_mi(dt(g, 15)))
    kontrol(f"{ad}: 22:30 aktif", C.aktif_mi(dt(g, 22, 30)))
    kontrol(f"{ad}: 12:00 aktif değil (ön-oran)", not C.aktif_mi(dt(g, 12)))
    kontrol(f"{ad}: 03:00 aktif değil", not C.aktif_mi(dt(g, 3)))
    kontrol(f"{ad}: ertesi gece 01:30 aktif", C.aktif_mi(dt(g + 1, 1, 30)))
    kontrol(f"{ad}: ertesi gece 02:00 aktif değil", not C.aktif_mi(dt(g + 1, 2)))

# tara: hafta içi 12:00'de yalnızca maç önü oranları güncellenir, canlı tarama yapılmaz
for g in (22, 23, 24, 25):
    with patch.object(C, "now", lambda g=g: dt(g, 12)), patch.object(C, "mac_onu_guncelle", return_value={}) as mo, \
            patch.object(C, "canli_maclar", side_effect=AssertionError("canlı tarama yapılmamalı")):
        kontrol(f"{dt(g, 12):%a} 12:00 tara: ön-oran toplanır", C.tara() == 0 and mo.called)
with patch.object(C, "now", lambda: dt(23, 5)), patch.object(C, "mac_onu_guncelle", return_value={}) as mo:
    C.tara()
    kontrol("Çarşamba 05:00 tara: ön-oran toplanmaz", not mo.called)
with patch.object(C, "now", lambda: dt(22, 16)), patch.object(C, "mac_onu_guncelle", return_value={}), \
        patch.object(C, "canli_maclar", return_value=[]) as cm, patch.object(C.F, "jload", return_value={"gonderilen": {}, "uyarilar": []}):
    C.tara()
    kontrol("Salı 16:00 tara: canlı maçlar taranır", cm.called)

# dongu: hafta içi günlerde döngü hemen çıkmaz; 02:00'de çıkar
class Saat:
    def __init__(self, t): self.t = t
    def __call__(self): return self.t

def dongu_say(baslangic):
    saat = Saat(baslangic); n = [0]
    def tara(*a, **k): n[0] += 1
    def uyku(s): saat.t = saat.t + timedelta(seconds=s)
    with patch.object(C, "now", saat), patch.object(C, "kilit", lambda: object()), patch.object(C, "tara", tara), \
            patch.object(C.time, "sleep", uyku), patch.object(C, "log", lambda m: None):
        C.dongu(dry=True, no_tg=True)
    return n[0], saat.t

for g in (22, 23, 24):
    n, son = dongu_say(dt(g, 14, 50))
    kontrol(f"{dt(g, 14):%a} 14:50 dongu: taramalar yapılır ve ertesi gece 02:00 civarı biter (n={n}, bitiş {son:%d.%m %H:%M})",
            n > 200 and son.hour == 2 and son.date() == dt(g + 1, 0).date())
n, son = dongu_say(dt(22, 1, 0))
kontrol(f"Salı 01:00 dongu: önceki günün seansı 02:00'ye kadar sürer (n={n})", n >= 15 and son.hour == 2)
n, son = dongu_say(dt(22, 5, 0))
kontrol(f"Salı 05:00 dongu: hemen biter (n={n})", n == 0)

print("SONUÇ:", "TÜMÜ GEÇTİ" if not hata else f"{hata} HATA")
sys.exit(1 if hata else 0)
