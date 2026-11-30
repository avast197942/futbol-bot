"""Geriye dönük test (yürüyen): her maç için YALNIZCA o tarihten önceki veriyle tahmin; gerçek İY sonucu ile karşılaştırır.
Kullanım: futbol_run.cmd değil, doğrudan:  uv run --python 3.11 --no-project backtest.py [başlangıç YYYY-MM-DD] [bitiş]
Yalnızca HT'si doğrulanmış kaynaklı (fd/espn/fotmob/ls) maçlar kullanılır; ligler: önbellekteki tüm kayıtlı ligler."""
import os, sys, math
from collections import defaultdict
from datetime import date, timedelta
import futbol_lib as F

b0 = F.parse_d(sys.argv[1]) if len(sys.argv) > 1 else date(2026, 3, 1)
b1 = F.parse_d(sys.argv[2]) if len(sys.argv) > 2 else date(2026, 5, 31)
hist, names, rep = F.build_history()
idx = F.team_index(hist)
rows = []
for k, rr in hist.items():
    for x in rr:
        if b0.isoformat() <= x[0] <= b1.isoformat() and x[3] is not None:
            rows.append((x[0], k, x))
rows.sort()
pri_cache = {}
res = []
for d, k, x in rows:
    D = F.parse_d(d)
    if D not in pri_cache:
        pri_cache[D] = F.lig_priors(hist, D)
    fx = dict(lig=k, ev=x[1], dep=x[2], tarih=d, saat="00:00", durum="NS")
    a = F.analyze_match(idx, pri_cache[D], fx, D)
    if a.get("yetersiz") or "p" not in a:
        continue
    y = 1 if x[3] + x[4] >= 1 else 0
    ms = F.sonuc3(x[5], x[6]); iy = F.sonuc3(x[3], x[4])
    res.append((a["p"], y, a["p_oran"], a["p_poisson"], a["iy"], iy, a["ms"], ms, a["lig_o05"], k))
n = len(res)
print(f"test aralığı {b0}..{b1}: {n} maç (yeterli veri olanlar)")
if n:
    base = sum(r[1] for r in res) / n
    print(f"gerçekleşen İY0,5Ü oranı: {base:.3f}")
    brier = lambda i: sum((r[i] - r[1]) ** 2 for r in res) / n
    print(f"Brier: model {brier(0):.4f} | yalnızca oran {brier(2):.4f} | yalnızca Poisson {brier(3):.4f} | lig ortalaması {sum((r[8]-r[1])**2 for r in res)/n:.4f} | sabit {sum((base-r[1])**2 for r in res)/n:.4f}")
    res.sort(key=lambda r: -r[0])
    print("olasılık dilimi (model sıralaması) -> ort. tahmin / gerçekleşen:")
    for lo, hi in ((0, .1), (.1, .25), (.25, .5), (.5, .75), (.75, .9), (.9, 1.0)):
        seg = res[int(lo * n):int(hi * n)]
        if seg:
            print(f"  %{int(lo*100)}-%{int(hi*100)} ({len(seg)} maç): tahmin {sum(r[0] for r in seg)/len(seg):.3f} / gerçek {sum(r[1] for r in seg)/len(seg):.3f}")
    # İY ve MS sınıf isabeti (en olası sınıf)
    hit_iy = sum(1 for r in res if max(r[4], key=r[4].get) == r[5]) / n
    hit_ms = sum(1 for r in res if max(r[6], key=r[6].get) == r[7]) / n
    print(f"en olası İY sınıfı isabeti {hit_iy:.3f} | en olası MS sınıfı isabeti {hit_ms:.3f}")
    print(f"her zaman 'ev sahibi' İY isabeti {sum(1 for r in res if r[5]=='1')/n:.3f}, MS {sum(1 for r in res if r[7]=='1')/n:.3f}; her zaman 'X' İY {sum(1 for r in res if r[5]=='X')/n:.3f}")
