"""Lig kapsam tablosu (markdown): her lig için kaç geçmiş sezon (5 üzerinden) HT'li veriyle mevcut. Kullanım: python kapsam_tablo.py > kapsam.md"""
import sys, os, collections
import futbol_lib as F
hist, names, rep = F.build_history()
js = F.jload(os.path.join(F.RAPOR, "latest.json"), {})
var = dict(js.get("kapsam", {}).get("var", []))
rows = []
for r in F.REG:
    k = r["key"]; v = rep.get(k, {})
    srcs = list(v.items())
    cur_lbl = F.season_lbl(F.season_of(F.now().date(), r["cal"]), r["cal"])
    past = [(s, x) for s, x in srcs if s != cur_lbl and x[2] >= 0.6 * max(1, x[1]) and x[2] >= 20]
    cur = [x for s, x in srcs if s == cur_lbl]
    npast = len(past)
    dur = "TAM" if npast >= 5 else ("İYİ" if npast >= 3 else ("KISMİ" if (npast or cur) else "YOK"))
    fxs = "ESPN" if F.REF_SRC.get(k) == "espn" else "Livescore"
    kaynak = "+".join(sorted({x[0] for s, x in srcs if x[0]}))
    rows.append((r["grup"], f"{r['ulke']} {r['ad']}", k, npast, bool(cur), dur, fxs, kaynak, var.get(k, 0)))
print("| Lig (anahtar) | Geçmiş sezon (5 üzerinden, HT'li) | Güncel sezon | Durum | Veri kaynağı | Fikstür | Bu hafta sonu maç |")
print("|---|---|---|---|---|---|---|")
for g, ad, k, n, c, d, f, ks, v in rows:
    print(f"| {ad} ({k}) | {n} | {'var' if c else 'yok'} | {d} | {ks} | {f} | {v} |")
print()
print(collections.Counter(x[5] for x in rows), file=sys.stderr)
for g, ad, k, n, c, d, f, ks, v in rows:
    if g in ("istenen", "ucl"):
        print(f"{ad} ({k}): geçmiş {n}/5, güncel {'var' if c else 'yok'}, {d}, {ks}, hafta sonu {v}", file=sys.stderr)
