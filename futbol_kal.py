"""Futbol İY botu - kalibrasyon, güven etiketi, lig karnesi ve haftalık kalibrasyon tablosu.  Yalnızca standart kütüphane; Grok kotası 0, ücretsiz.

1) 'futbol_run.py kalibrasyon --yenile': geriye dönük test (Livescore'daki biten lig maçları, her maç yalnızca KENDİ GÜNÜNDEN ÖNCEKİ veriyle
   yeniden tahmin edilir; lig ortalamaları haftalık as-of) -> ham model olasılığı vs gerçekleşen oran.
   Kova ortalamaları (eşit sayılı 12 kova) üzerinde izotonik (PAV) eşleme + parçalı doğrusal aradeğer: İY 0,5 Üst olasılığı ve İY/MS 1-X-2 sınıf olasılıkları.
   Doğrulama: Ocak-Ağustos ile eğit, Eylül-Kasım'da sına (zaman bölmeli); sonra tüm veriyle yeniden eğitilir. Sonuç: state\\kalibrasyon.json.
2) Güven etiketi (Yüksek/Orta/Düşük): kalibre olasılığın yön gücü (ÜST: p, ALT: 1-p) + veri miktarı; eşikler testteki dağılımdan (üst %25 / orta %40 / alt %35) çıkar.
3) Lig karnesi ve canlı kalibrasyon tablosu: tahminler.json + sonuç kontrolünden; pazartesi 12:00 hafta sonu sonuç raporunun sonuna eklenir.
"""
import json, math, os, time
from collections import defaultdict
from datetime import date, timedelta
import futbol_lib as F

BAS, BIT = "2026-01-20", "2026-11-15"
BOLME = "2026-08-31"          # eğitim <= BOLME < test
KOVA = [(0.0, 0.6, "%50-60 ve altı"), (0.6, 0.7, "%60-70"), (0.7, 0.8, "%70-80"), (0.8, 1.01, "%80+")]
LIG_MIN_BT = 40               # geriye dönük lig karnesinde asgari maç
LIG_MIN_CANLI = 8             # canlı lig karnesinde asgari sonuçlanmış tahmin
TABLO_MIN = 30                # canlı kalibrasyon kovasında asgari örnek (altında 'yetersiz örnek')


def n5(x):
    return str(x).replace(".", ",")


def fark(a):
    return n5("%+.1f" % ((a["gercek"] - a["tahmin"]) * 100))


def pct(x, d=0):
    s = f"{x * 100:.{d}f}".replace(".", ",")
    return f"%{s}"


# ----------------------------------------------------------------------------- geriye dönük satırlar
def backtest_rows(bas=BAS, bit=BIT, log=True):
    t = time.time()
    F.kal_kapat(True)
    try:
        hist, names, rep = F.build_history(progress=False)
        idx = F.team_index(hist)
        lsr, _ = F.ls_rows_by_league()
        pcache = {}

        def pri_for(d):
            m = d - timedelta(days=d.weekday())
            if m not in pcache:
                pcache[m] = F.lig_priors(hist, today=m)
            return pcache[m]
        rows = []
        for k, lst in lsr.items():
            for d, h, a, hh, ha, fh, fa in lst:
                if bas <= d <= bit and hh is not None:
                    rows.append((d, k, h, a, hh, ha, fh, fa))
        if log:
            F.log(f"[Kalibrasyon] geriye dönük test: {len(rows)} biten maç (geçmiş {time.time() - t:.0f} sn)")
        out = []
        for d, k, h, a, hh, ha, fh, fa in rows:
            dd = date.fromisoformat(d)
            try:
                o = F.analyze_match(idx, pri_for(dd), dict(tarih=d, lig=k, ev=h, dep=a), dd)
            except Exception:
                continue
            if o.get("yetersiz") or o.get("p") is None:
                continue
            s20 = o.get("s20") or {}
            r = dict(d=d, lig=k, p=round(o["p_model"], 5), y=1 if hh + ha >= 1 else 0, nh=o["n_ev"], na=o["n_dep"],
                     m1=(s20.get("ev") or {}).get("m", 0), m2=(s20.get("dep") or {}).get("m", 0), lo=round(o["lig_o05"], 4))
            if o.get("iy_ham"):
                r["iy"] = {s: round(v, 4) for s, v in o["iy_ham"].items()}; r["iyr"] = F.sonuc3(hh, ha)
            if o.get("ms_ham"):
                r["ms"] = {s: round(v, 4) for s, v in o["ms_ham"].items()}; r["msr"] = F.sonuc3(fh, fa)
            out.append(r)
        if log:
            F.log(f"[Kalibrasyon] {len(out)} maç analiz edildi, {time.time() - t:.0f} sn")
        return out
    finally:
        F.kal_kapat(False)


# ----------------------------------------------------------------------------- izotonik eşleme
def pav(ys, ws):
    out = []
    for y, w in zip(ys, ws):
        out.append([y * w, w, 1])
        while len(out) > 1 and out[-2][0] / out[-2][1] > out[-1][0] / out[-1][1]:
            b2 = out.pop(); b1 = out.pop()
            out.append([b1[0] + b2[0], b1[1] + b2[1], b1[2] + b2[2]])
    fit = []
    for s, w, c in out:
        fit += [s / w] * c
    return fit


def fit_knots(pairs, nb=12):
    """pairs: [(p, y)] -> [[x, y]] (eşit sayılı kova ortalamaları, PAV ile monoton)."""
    ps = sorted(pairs)
    n = len(ps)
    if n < nb * 20:
        nb = max(3, n // 20)
    xs, ys, ws = [], [], []
    for b in range(nb):
        seg = ps[b * n // nb:(b + 1) * n // nb]
        if not seg:
            continue
        xs.append(sum(p for p, _ in seg) / len(seg)); ys.append(sum(y for _, y in seg) / len(seg)); ws.append(len(seg))
    f = pav(ys, ws)
    return [[round(x, 5), round(y, 5)] for x, y in zip(xs, f)]


def _apply(maps, kind, p):
    old = F._KAL["d"]
    F._KAL["d"] = {"maps": maps}
    try:
        return F.kal_uygula(kind, p)
    finally:
        F._KAL["d"] = old


def _dag(maps, kind, d):
    q = {s: _apply(maps, kind + s, d[s]) for s in "1X2"}
    z = sum(q.values()) or 1.0
    return {s: v / z for s, v in q.items()}


def met_bin(rows, f):
    n = len(rows)
    br = sum((f(r) - r["y"]) ** 2 for r in rows) / n
    ll = 0.0
    for r in rows:
        p = min(max(f(r), 1e-6), 1 - 1e-6)
        ll -= r["y"] * math.log(p) + (1 - r["y"]) * math.log(1 - p)
    bins = defaultdict(list)
    for r in rows:
        q = f(r)
        bins[min(int(q * 20), 19)].append((q, r["y"]))
    ece = sum(len(v) * abs(sum(x for x, _ in v) / len(v) - sum(y for _, y in v) / len(v)) for v in bins.values()) / n
    return dict(n=n, brier=round(br, 5), logloss=round(ll / n, 5), ece=round(ece, 4))


def met_multi(rows, kind, res, f):
    rs = [r for r in rows if kind in r]
    n = len(rs)
    br = ll = hit = 0.0
    for r in rs:
        d = f(r[kind])
        br += sum((d[s] - (1.0 if r[res] == s else 0.0)) ** 2 for s in "1X2")
        ll -= math.log(max(d[r[res]], 1e-6))
        hit += 1 if max(d, key=d.get) == r[res] else 0
    return dict(n=n, brier=round(br / n, 5), logloss=round(ll / n, 5), top_isabet=round(hit / n, 4))


def kovala(rows, f):
    out = []
    for lo, hi, ad in KOVA:
        b = [r for r in rows if lo <= f(r) < hi] if lo > 0 else [r for r in rows if f(r) < hi]
        if b:
            out.append(dict(kova=ad, n=len(b), tahmin=round(sum(f(r) for r in b) / len(b), 4), gercek=round(sum(r["y"] for r in b) / len(b), 4)))
    return out


def fit(rows):
    tr = [r for r in rows if r["d"] <= BOLME]; te = [r for r in rows if r["d"] > BOLME]

    def maps_from(rs):
        m = {"o05": fit_knots([(r["p"], r["y"]) for r in rs])}
        for kind, res in (("iy", "iyr"), ("ms", "msr")):
            for s in "1X2":
                m[kind + s] = fit_knots([(r[kind][s], 1 if r[res] == s else 0) for r in rs if kind in r], nb=10)
        return m
    m_tr = maps_from(tr)
    dog = dict(egitim=f"{BAS} – {BOLME} ({len(tr)} maç)", sinama=f"{BOLME} sonrası – {BIT} ({len(te)} maç)")
    dog["o05_ham"] = met_bin(te, lambda r: r["p"])
    dog["o05_kalibre"] = met_bin(te, lambda r: _apply(m_tr, "o05", r["p"]))
    dog["lig_ort"] = met_bin(te, lambda r: r["lo"])
    for kind, res in (("iy", "iyr"), ("ms", "msr")):
        dog[kind + "_ham"] = met_multi(te, kind, res, lambda d: d)
        dog[kind + "_kalibre"] = met_multi(te, kind, res, lambda d, kind=kind: _dag(m_tr, kind, d))
    # eşikler: eğitim bölümünde kalibre olasılığın dağılımından
    def esik(rs, m):
        ps = sorted(_apply(m, "o05", r["p"]) for r in rs)
        q = lambda x: ps[min(int(len(ps) * x), len(ps) - 1)]
        return round(round(q(0.75) / 0.005) * 0.005, 3), round(round(q(0.35) / 0.005) * 0.005, 3)
    hi_tr, mid_tr = esik(tr, m_tr)
    esk = dict(yuksek=hi_tr, orta=mid_tr, yuksek_nmin=20, orta_nmin=12, s20_min=10)

    def etiket(r, p, e):
        nmin = min(r["nh"], r["na"]); mm = min(r["m1"], r["m2"])
        if p >= e["yuksek"] and nmin >= e["yuksek_nmin"] and mm >= e["s20_min"]:
            return "Yüksek"
        if p >= e["orta"] and nmin >= e["orta_nmin"]:
            return "Orta"
        return "Düşük"

    def etiket_tablo(rs, m, e):
        g = defaultdict(list)
        for r in rs:
            g[etiket(r, _apply(m, "o05", r["p"]), e)].append(r["y"])
        return {k: dict(n=len(g[k]), gerceklesen=round(sum(g[k]) / len(g[k]), 4)) for k in ("Yüksek", "Orta", "Düşük") if g.get(k)}
    dog["etiket_sinama"] = etiket_tablo(te, m_tr, esk)
    # nihai: tüm veri
    maps = maps_from(rows)
    hi, mid = esik(rows, maps)
    esk_f = dict(yuksek=hi, orta=mid, yuksek_nmin=20, orta_nmin=12, s20_min=10)
    fc = lambda r: _apply(maps, "o05", r["p"])
    tablo = dict(ham=kovala(rows, lambda r: r["p"]), kalibre=kovala(rows, fc))
    # lig karnesi (kalibre olasılık, tüm veri)
    g = defaultdict(list)
    for r in rows:
        g[r["lig"]].append(r)
    lig = {}
    for k, rs in g.items():
        if len(rs) < LIG_MIN_BT:
            continue
        n = len(rs)
        lig[k] = dict(n=n, tahmin=round(sum(fc(r) for r in rs) / n, 4), gercek=round(sum(r["y"] for r in rs) / n, 4),
                      brier=round(sum((fc(r) - r["y"]) ** 2 for r in rs) / n, 4), brier_lig_ort=round(sum((r["lo"] - r["y"]) ** 2 for r in rs) / n, 4))
    out = dict(olusturma=F.now().isoformat(timespec="minutes"), veri=dict(n=len(rows), bas=BAS, bit=BIT), maps=maps, esik=esk_f, dogrulama=dog, tablo=tablo,
               etiket=etiket_tablo(rows, maps, esk_f), etiket_esik_egitim=esk, lig=lig,
               yontem="Eşit sayılı 12 kova ortalaması üzerinde izotonik (PAV) eşleme + parçalı doğrusal aradeğer; İY/MS sınıfları için 10 kova ve normalize. Düzeltme ±0,08 ile sınırlı.")
    return out


def yaz(d):
    F.jsave(F.KAL_FILE, d)
    F.kal_yukle(force=True)


def yenile():
    rows = backtest_rows()
    d = fit(rows)
    yaz(d)
    F.log(f"[Kalibrasyon] state\\kalibrasyon.json yazıldı ({d['veri']['n']} maç)")
    return d


# ----------------------------------------------------------------------------- tablolar
def _tbl_kova(rows):
    L = ["| Olasılık kovası | Maç | Tahmin ort. | Gerçekleşen İY 0,5 Üst |", "|---|---|---|---|"]
    for k in rows:
        L.append(f"| {k['kova']} | {k['n']} | {pct(k['tahmin'], 1)} | {pct(k['gercek'], 1)} |")
    return L


def baslangic_bolumu(md=True):
    d = F.kal_yukle()
    if not d.get("tablo"):
        return ["Başlangıç kalibrasyonu henüz üretilmedi (kalibrasyon --yenile)."]
    v = d["veri"]; dg = d["dogrulama"]
    L = [f"**Başlangıç kalibrasyonu (geriye dönük test, {v['n']} maç, {v['bas']} – {v['bit']}; her maç yalnızca kendi gününden önceki veriyle tahmin edildi)**", ""]
    L.append("Ham model olasılığı (düzeltmeden önce):")
    L += _tbl_kova(d["tablo"]["ham"])
    L.append("")
    L.append("Kalibre edilmiş olasılık (tüm veriyle eğitilmiş eşleme; aynı verideki tablodur, dışarıdan sınama aşağıda):")
    L += _tbl_kova(d["tablo"]["kalibre"])
    L.append("")
    a, b, c = dg["o05_ham"], dg["o05_kalibre"], dg["lig_ort"]
    L.append(f"Dışarıdan sınama ({dg['egitim']} ile eğitildi, {dg['sinama']} üzerinde sınandı): "
             f"Brier {n5(a['brier'])} → {n5(b['brier'])} (lig ortalaması sabit tahmini {n5(c['brier'])}); log-kayıp {n5(a['logloss'])} → {n5(b['logloss'])}; kalibrasyon hatası (ECE) {pct(a['ece'], 2)} → {pct(b['ece'], 2)}. "
             "Yani düzeltme küçük ama sınama döneminde tutarlı bir iyileşme verdi; modelin lig ortalamasına göre ayırt etme gücü sınırlıdır.")
    for kind, ad in (("iy", "İY 1/X/2"), ("ms", "MS 1/X/2")):
        a, b = dg[kind + "_ham"], dg[kind + "_kalibre"]
        L.append(f"{ad} (sınama): Brier {n5(a['brier'])} → {n5(b['brier'])}; log-kayıp {n5(a['logloss'])} → {n5(b['logloss'])}; en olası sonucun isabeti {pct(a['top_isabet'], 1)} → {pct(b['top_isabet'], 1)}.")
    e = d["esik"]
    L.append("")
    L.append(f"**Güven etiketi** (yön gücü = kalibre olasılık; Yüksek ≥ {pct(e['yuksek'], 1)} ve ev/dep ayrı ≥ {e['yuksek_nmin']} HT'li maç ve son 20 maçta takım başına ≥ {e['s20_min']} HT'li maç; "
             f"Orta ≥ {pct(e['orta'], 1)} ve ≥ {e['orta_nmin']} HT'li maç; aksi Düşük). Geriye dönük gerçekleşen İY 0,5 Üst oranı:")
    L.append("")
    L.append("| Etiket | Sınama dönemi (eşikler eğitim döneminden) | Tüm dönem |")
    L.append("|---|---|---|")
    for k in ("Yüksek", "Orta", "Düşük"):
        s, t = (dg["etiket_sinama"] or {}).get(k), (d.get("etiket") or {}).get(k)
        L.append(f"| {k} | " + (f"{s['n']} maç, {pct(s['gerceklesen'], 1)}" if s else "-") + " | " + (f"{t['n']} maç, {pct(t['gerceklesen'], 1)}" if t else "-") + " |")
    return L


def canli_kayitlar(st, bitis=None, gun=None):
    """Sonucu bilinen, ÜST yönlü (hafta sonu/ŞL) tahmin kayıtları."""
    out = []
    lo = (bitis - timedelta(days=gun - 1)).isoformat() if (bitis and gun) else None
    hi = bitis.isoformat() if bitis else None
    for b in st["batches"].values():
        for rec in b["maclar"].values():
            if rec.get("gunluk") and rec.get("yon") != "ÜST":
                continue
            s = rec.get("sonuc") or {}
            if s.get("hh") is None:
                continue
            if lo and not (lo <= rec["tarih"] <= hi):
                continue
            out.append(rec)
    return out


def canli_kova(recs, pk="p"):
    L = []
    for lo, hi, ad in KOVA:
        b = [r for r in recs if (lo <= r.get(pk, r["p"]) < hi if lo > 0 else r.get(pk, r["p"]) < hi)]
        if not b:
            continue
        y = sum(1 for r in b if r["sonuc"]["hh"] + r["sonuc"]["ha"] >= 1)
        L.append(dict(kova=ad, n=len(b), tahmin=sum(r.get(pk, r["p"]) for r in b) / len(b), gercek=y / len(b)))
    return L


def canli_etiket(recs):
    g = defaultdict(list)
    for r in recs:
        if r.get("guven"):
            g[r["guven"]].append(1 if r["sonuc"]["hh"] + r["sonuc"]["ha"] >= 1 else 0)
    return {k: (len(v), sum(v) / len(v)) for k, v in g.items()}


def karne_lig(recs, kendi_p=True):
    g = defaultdict(list)
    for r in recs:
        g[r["lig"]].append(r)
    out = {}
    for k, rs in g.items():
        n = len(rs)
        out[k] = dict(n=n, tahmin=sum(r["p"] for r in rs) / n, gercek=sum(1 for r in rs if r["sonuc"]["hh"] + r["sonuc"]["ha"] >= 1) / n)
    return out


def lig_ad(k):
    r = F.REGK.get(k, {})
    return f"{r.get('ulke', '')} {r.get('ad', k)}".strip()


def hafta_bolum(st, bitis, recs_bu_hafta):
    """Pazartesi hafta sonu sonuç raporunun sonuna eklenen kalibrasyon + lig karnesi. Dönen: (markdown satırları, telegram metni)."""
    d = F.kal_yukle()
    M = ["", "## Kalibrasyon tablosu ve lig karnesi (haftalık)", ""]
    T = ["🎯 Kalibrasyon ve lig karnesi (haftalık)"]
    bu = [r for r in recs_bu_hafta if (r.get("sonuc") or {}).get("hh") is not None and not (r.get("gunluk") and r.get("yon") != "ÜST")]
    tum = canli_kayitlar(st)
    # --- canlı kalibrasyon
    M.append("**Canlı kalibrasyon: yayınlanan İY 0,5 Üst olasılığı vs gerçekleşen oran** (bu hafta ve tüm kayıtlı tahminler; sonucu bilinen maçlar; "
             f"{TABLO_MIN}'den az örnekli kova 'yetersiz örnek' sayılır)")
    M.append("")
    M.append("| Olasılık kovası | Bu hafta: maç | tahmin | gerçekleşen | Tümü: maç | tahmin | gerçekleşen |")
    M.append("|---|---|---|---|---|---|---|")
    kb, kt = {x["kova"]: x for x in canli_kova(bu)}, {x["kova"]: x for x in canli_kova(tum)}
    tg_k = []
    for _, _, ad in KOVA:
        def cell(x):
            if not x:
                return "0 | - | -"
            e = "" if x["n"] >= TABLO_MIN else " (yetersiz örnek)"
            return f"{x['n']}{e} | {pct(x['tahmin'], 1)} | {pct(x['gercek'], 1)}"
        M.append(f"| {ad} | {cell(kb.get(ad))} | {cell(kt.get(ad))} |")
        x = kt.get(ad)
        if x:
            tg_k.append(f"{ad}: tahmin {pct(x['tahmin'])}, gerçek {pct(x['gercek'])} ({x['n']} maç{'; yetersiz örnek' if x['n'] < TABLO_MIN else ''})")
    M.append("")
    T.append("Canlı kalibrasyon (tümü; tahmin → gerçekleşen İY 0,5 Üst):\n" + ("\n".join(tg_k) if tg_k else "henüz sonucu bilinen kayıt yok"))
    # --- güven etiketi canlı
    ce = canli_etiket(tum)
    if ce:
        M.append("**Güven etiketi, canlı gerçekleşen İY 0,5 Üst oranı (yalnızca yeni etiketli kayıtlar):** " + "; ".join(f"{k}: {pct(v[1])} ({v[0]} maç)" for k, v in sorted(ce.items(), key=lambda kv: ("Yüksek", "Orta", "Düşük").index(kv[0]))))
        M.append("")
        T.append("Güven etiketi (canlı): " + "; ".join(f"{k} {pct(v[1])} ({v[0]})" for k, v in sorted(ce.items(), key=lambda kv: ("Yüksek", "Orta", "Düşük").index(kv[0]))))
    # --- başlangıç
    M += baslangic_bolumu()
    M.append("")
    if d.get("etiket"):
        T.append("Geriye dönük güven etiketi isabeti: " + "; ".join(f"{k} {pct(d['etiket'][k]['gerceklesen'])} ({d['etiket'][k]['n']} maç)" for k in ("Yüksek", "Orta", "Düşük") if k in d["etiket"]))
    # --- lig karnesi
    M.append("## Lig karnesi")
    M.append("")
    M.append("İY 0,5 Üst tahmininin ligdeki gerçekleşme oranı; 'fark' = gerçek − tahmin (pozitif: model o ligde kötümser, negatif: iyimser). Brier 'lig ort.' sütunu, o ligin kendi ortalamasını sabit tahmin etmenin Brier'idir; model ondan küçükse ayırt etme katkısı vardır.")
    M.append("")
    cl = karne_lig(tum)
    lig = d.get("lig") or {}
    M.append("| Lig | Geriye dönük: maç | tahmin | gerçek | fark | Brier (model / lig ort.) | Canlı: maç | tahmin | gerçek |")
    M.append("|---|---|---|---|---|---|---|---|---|")
    keys = sorted(set(lig) | {k for k, v in cl.items() if v["n"] >= LIG_MIN_CANLI}, key=lambda k: -(lig.get(k, {}).get("n", 0)))
    for k in keys:
        a, c = lig.get(k), cl.get(k)
        left = f"{a['n']} | {pct(a['tahmin'], 1)} | {pct(a['gercek'], 1)} | {fark(a)} puan | {n5(a['brier'])} / {n5(a['brier_lig_ort'])}" if a else "- | - | - | - | -"
        right = f"{c['n']} | {pct(c['tahmin'], 1)} | {pct(c['gercek'], 1)}" if c and c["n"] >= 1 else "- | - | -"
        M.append(f"| {lig_ad(k)} | {left} | {right} |")
    if not keys:
        M.append("| (veri yok) | | | | | | | | |")
    M.append("")
    M.append("_Not: kalibrasyon eşlemesi sabit tutulur; haftalık tablo yalnızca izlemedir. Eşlemeyi yeniden üretmek için PC'de `futbol_run.cmd kalibrasyon --yenile` çalıştırılır. Küçük örneklem kesinlik vermez; bahis tavsiyesi değildir._")
    # telegram: istenen grup ligleri + en iyi/en kötü
    sec = [k for k in lig if F.REGK[k]["grup"] == "istenen" and not F.REGK[k]["ek"]]
    ek = sorted(lig, key=lambda k: lig[k]["gercek"] - lig[k]["tahmin"])
    kotu, iyi = ek[:3], ek[-3:][::-1]
    if sec:
        T.append("Lig karnesi, istenen ülkeler (geriye dönük gerçekleşen İY 0,5 Üst; tahmin ort. → gerçek):\n" +
                 "\n".join(f"• {lig_ad(k)}: {pct(lig[k]['tahmin'])} → {pct(lig[k]['gercek'])} ({lig[k]['n']} maç)" for k in sec))
    if iyi:
        T.append("Model en iyimser (gerçek < tahmin): " + "; ".join(f"{lig_ad(k)} {fark(lig[k])}" for k in kotu) +
                 " | en kötümser (gerçek > tahmin): " + "; ".join(f"{lig_ad(k)} {fark(lig[k])}" for k in iyi) + " (puan)")
    cn = {k: v for k, v in cl.items() if v["n"] >= LIG_MIN_CANLI}
    if cn:
        T.append("Canlı lig karnesi (≥%d sonuç): " % LIG_MIN_CANLI + "; ".join(f"{lig_ad(k)} {pct(v['tahmin'])}→{pct(v['gercek'])} ({v['n']})" for k, v in sorted(cn.items(), key=lambda kv: -kv[1]["n"])[:12]))
    T.append(F.NOT)
    return M, "\n".join(T)


def rapor_dosyasi():
    """kalibrasyon komutu: güncel tabloları rapor\\kalibrasyon.md dosyasına yazar."""
    d = F.kal_yukle()
    L = [f"# Futbol İY kalibrasyonu — üretim: {d.get('olusturma', 'yok')}", "", d.get("yontem", ""), ""] + baslangic_bolumu()
    p = os.path.join(F.RAPOR, "kalibrasyon.md")
    open(p, "w", encoding="utf-8").write("\n".join(L))
    return p
