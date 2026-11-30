"""KA-21 sessiz geriye dönük test (backtest). Canlı sisteme dokunmaz, Telegram'a hiçbir şey göndermez.
Her maç yalnızca KENDİ GÜNÜNDEN ÖNCEKİ veriyle tahmin edilir (futbol_lib.analyze_match(today=gün), lig ortalamaları haftalık as-of,
korner: futbol_korner.korner_hesap(tarih) yalnız önceki maçlar). Pazarlar: İY 0,5 Üst, MS 1/X/2, KG, MS 2.5 Üst, korner (MS toplam).
Çıktı: rapor\\backtest.md (+ cache\\backtest_ka21_rows.jsonl).
Kullanım: backtest_ka21.py [--bas 2024-08-01] [--bit 2026-11-23] [--limit N]"""
import json, math, os, sys, time
from collections import defaultdict
from datetime import date, timedelta
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import futbol_lib as F
import futbol_korner as KR


def arg(n, d=None):
    return sys.argv[sys.argv.index(n) + 1] if n in sys.argv else d


BAS, BIT = arg("--bas", "2024-08-01"), arg("--bit", "2026-11-23")
LIMIT = int(arg("--limit", "0"))
KAL_EGITIM = ("2026-01-20", "2026-11-15")      # mevcut kalibrasyon eşlemesinin eğitildiği dönem (bu dönem kalibrasyon açısından örneklem-içi)
ROWS = os.path.join(F.CACHE, "backtest_ka21_rows.jsonl")
OUT = os.path.join(F.RAPOR, "backtest.md")


def s3(a, b):
    return "1" if a > b else ("2" if a < b else "X")


def kor_gercek_idx():
    """(lig, tarih) -> [(ev, dep, hc, ac)] football-data CSV'lerinden."""
    out = defaultdict(list)
    for r in F.REG:
        if not r.get("fd") or r.get("cal"):
            continue
        for s in range(2019, 2027):
            for d, h, a, hc, ac in KR.fd_korner(r["fd"], s):
                out[(r["key"], d)].append((h, a, hc, ac))
    return out


def topla():
    t0 = time.time()
    hist, names, rep = F.build_history(progress=False)
    idx = F.team_index(hist)
    pc = {}

    def pri_for(d):
        m = d - timedelta(days=d.weekday())
        if m not in pc:
            pc[m] = F.lig_priors(hist, today=m)
        return pc[m]
    kg_idx = kor_gercek_idx()
    maclar = []
    for k, rows in hist.items():
        for d, h, a, hh, ha, fh, fa, s, src in rows:
            if BAS <= d <= BIT and fh is not None:
                maclar.append((d, k, h, a, hh, ha, fh, fa))
    maclar.sort(key=lambda x: (x[0], x[1], x[2], x[3]))
    if LIMIT:
        step = max(1, len(maclar) // LIMIT)
        maclar = maclar[::step][:LIMIT]
    F.log(f"[Backtest] {len(maclar)} biten maç ({BAS} – {BIT}); geçmiş {time.time() - t0:.0f} sn")
    out = []
    with open(ROWS, "w", encoding="utf-8") as fo:
        for i, (d, k, h, a, hh, ha, fh, fa) in enumerate(maclar):
            dd = date.fromisoformat(d)
            try:
                o = F.analyze_match(idx, pri_for(dd), dict(tarih=d, lig=k, ev=h, dep=a, saat="20:00", durum="NS"), dd)
            except Exception:
                continue
            if o.get("yetersiz") or o.get("p") is None:
                continue
            r = dict(d=d, lig=k, ev=h, dep=a, hh=hh, ha=ha, fh=fh, fa=fa, p=round(o["p"], 4), guven=o.get("guven"))
            if o.get("ms"):
                r["ms"] = {x: round(v, 4) for x, v in o["ms"].items()}
            mu = o.get("ms_ust")
            if mu and mu.get("p"):
                r["msu"] = {x: round(v, 4) for x, v in mu["p"].items()}
                et, po = F.ms_ust_oneri(mu)
                r["msu_oneri"] = et; r["msu_oneri_p"] = round(po, 4) if po is not None else None
            if o.get("kg"):
                r["kg"] = round(o["kg"]["p"], 4)
                et, po = F.kg_oneri(o["kg"]); r["kg_oneri"] = et; r["kg_oneri_p"] = round(po, 4) if po is not None else None
            reg = F.REGK.get(k) or {}
            if reg.get("fd") and not reg.get("cal"):
                try:
                    kk = KR.korner_hesap(k, h, a, d)
                except Exception:
                    kk = {"yok": "hata"}
                if not kk.get("yok"):
                    gr = None
                    adaylar = kg_idx.get((k, d), [])
                    if adaylar:
                        pool = sorted({x[0] for x in adaylar} | {x[1] for x in adaylar})
                        he, ae = KR.eslestir(h, pool), KR.eslestir(a, pool)
                        for x in adaylar:
                            if x[0] == he and x[1] == ae:
                                gr = x[2] + x[3]; break
                    r["kor"] = dict(mu=kk["mu_ms"], p=kk["p_ms"], et=kk["oneri_ms"], ep=kk["oneri_ms_p"], g=gr)
            out.append(r)
            fo.write(json.dumps(r, ensure_ascii=False) + "\n")
            if i and i % 2000 == 0:
                F.log(f"[Backtest] {i}/{len(maclar)} ({time.time() - t0:.0f} sn)")
    F.log(f"[Backtest] {len(out)} maç tahmin edildi, {time.time() - t0:.0f} sn")
    return out


# ----------------------------------------------------------------------------- ölçüler
def nn(x, d=4):
    return f"{x:.{d}f}".replace(".", ",")


def pc(x, d=1):
    return ("%" + f"{x * 100:.{d}f}").replace(".", ",")


def kova_tablo(pairs, kovalar=(0.0, 0.3, 0.4, 0.5, 0.55, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 1.01)):
    L = ["| Tahmin aralığı | Maç | Ort. tahmin | Gerçekleşen | Fark |", "|---|---|---|---|---|"]
    for lo, hi in zip(kovalar, kovalar[1:]):
        s = [(p, y) for p, y in pairs if lo <= p < hi]
        if len(s) < 30:
            continue
        mp = sum(p for p, _ in s) / len(s); my = sum(y for _, y in s) / len(s)
        L.append(f"| {pc(lo, 0)}–{pc(min(hi, 1), 0)} | {len(s)} | {pc(mp)} | {pc(my)} | {('%+.1f' % ((my - mp) * 100)).replace('.', ',')} puan |")
    return L


def brier(pairs):
    return sum((p - y) ** 2 for p, y in pairs) / len(pairs) if pairs else float("nan")


def isabet(lst):
    n = len(lst); t = sum(lst)
    return (t, n, t / n if n else float("nan"))


def ozet_satir(ad, t):
    return f"| {ad} | {t[1]} | {t[0]} | {pc(t[2]) if t[1] else '-'} |"


def bant_tablo(items, bantlar):
    """items: [(öneri olasılığı, tuttu)] -> eşik bantları tablosu."""
    L = ["| Öneri olasılığı | Öneri sayısı | Tutan | İsabet | Ort. tahmin |", "|---|---|---|---|---|"]
    for lo, hi in zip(bantlar, bantlar[1:]):
        s = [(p, y) for p, y in items if lo <= p < hi]
        if not s:
            continue
        L.append(f"| {pc(lo, 0)}–{pc(min(hi, 1), 0)} | {len(s)} | {sum(y for _, y in s)} | {pc(sum(y for _, y in s) / len(s))} | {pc(sum(p for p, _ in s) / len(s))} |")
    return L


def yaz(rows):
    gen = F.now()
    M = [f"# Geriye dönük test (backtest) — {BAS} – {BIT}", "",
         f"Hazırlanma: {gen:%d.%m.%Y %H:%M} TSİ. Sessiz çalışma; canlı sisteme ve Telegram'a dokunulmadı. "
         "Her maç yalnızca kendi gününden ÖNCEKİ veriyle, günlük/hafta sonu listelerinin kullandığı modelle (futbol_lib.analyze_match; lig ortalamaları haftalık as-of) tahmin edildi. "
         "Korner: futbol_korner.korner_hesap (yalnız önceki maçlar). Sonuçlar: aynı geçmiş veri (football-data.co.uk, ESPN, FotMob, Livescore önbelleği).", ""]
    M.append(f"**Dikkat (dürüstlük):** İY 0,5 olasılığındaki kalibrasyon eşlemesi {KAL_EGITIM[0]} – {KAL_EGITIM[1]} maçlarıyla eğitildi; bu dönemde İY 0,5 sonuçları kalibrasyon açısından örneklem-içidir. "
             "Bu yüzden İY 0,5 için 2024/25 sezonu (örneklem-dışı) ayrıca verildi. SS botunun Maçkolik tabanlı modeli istek sınırı (HTTP 429) nedeniyle toplu test edilemedi; "
             "ancak İY 0,5/KG/MS gol mantığı aynı ailedendir. İY korner gerçek sonucu hiçbir ücretsiz kaynakta olmadığından yalnız MS korner sınandı.")
    M.append("")
    n = len(rows)
    ligs = defaultdict(list)
    for r in rows:
        ligs[r["lig"]].append(r)
    M.append(f"## 1) Kapsam\n- Tahmin edilen maç: **{n}** ({len(ligs)} lig). Korner sınanan maç: {sum(1 for r in rows if r.get('kor') and r['kor'].get('g') is not None)}.")
    M.append("")
    # --- İY 0.5
    iy = [(r["p"], 1 if (r["hh"] is not None and r["hh"] + r["ha"] >= 1) else 0) for r in rows if r["hh"] is not None]
    iy_od = [(r["p"], 1 if r["hh"] + r["ha"] >= 1 else 0) for r in rows if r["hh"] is not None and r["d"] < KAL_EGITIM[0]]
    taban = sum(y for _, y in iy) / len(iy) if iy else float("nan")
    M.append("## 2) İY 0,5 Üst")
    M.append(f"- Maç {len(iy)}; gerçekleşen ort. {pc(taban)}; Brier {nn(brier(iy))} (her maça sabit genel ortalama deseydik {nn(brier([(taban, y) for _, y in iy]))}; düşük = iyi).")
    ust = [y for p, y in iy if p >= 0.5]
    M.append(f"- Bot yönü ÜST (p ≥ %50): {len(ust)} maç, isabet {pc(sum(ust) / len(ust)) if ust else '-'}. ALT önerisi: {sum(1 for p, _ in iy if p < 0.5)} maç, isabet {pc(sum(1 - y for p, y in iy if p < 0.5) / max(1, sum(1 for p, _ in iy if p < 0.5)))}.")
    M.append("\n**Kalibrasyon (tüm dönem):**"); M += kova_tablo(iy)
    if iy_od:
        M.append(f"\n**Kalibrasyon (örneklem-dışı, {BAS} – {KAL_EGITIM[0]}):**"); M += kova_tablo(iy_od)
    top10 = sorted(iy, key=lambda x: -x[0])[: max(1, len(iy) // 10)]
    M.append(f"\n- En yüksek %10 dilim: gerçekleşen {pc(sum(y for _, y in top10) / len(top10))} (genel {pc(taban)}).")
    M.append("")
    # --- MS 1X2
    ms = [r for r in rows if r.get("ms")]
    M.append("## 3) MS sonucu (1/X/2)")
    hit = [1 if max("1X2", key=lambda x: r["ms"][x]) == s3(r["fh"], r["fa"]) else 0 for r in ms]
    ev_hep = sum(1 for r in ms if s3(r["fh"], r["fa"]) == "1") / len(ms) if ms else float("nan")
    M.append(f"- Maç {len(ms)}; en olası sonuç önerisinin isabeti {pc(sum(hit) / len(hit)) if hit else '-'} (her zaman 'ev sahibi' demek: {pc(ev_hep)}).")
    for s in "1X2":
        pr = [(r["ms"][s], 1 if s3(r["fh"], r["fa"]) == s else 0) for r in ms]
        M.append(f"\n**Kalibrasyon — MS {s}:**"); M += kova_tablo(pr, (0.0, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 0.55, 0.6, 0.7, 1.01))
    on = [(r["ms"][max("1X2", key=lambda x: r["ms"][x])], 1 if max("1X2", key=lambda x: r["ms"][x]) == s3(r["fh"], r["fa"]) else 0) for r in ms]
    M.append("\n**Öneri olasılığına göre isabet:**"); M += bant_tablo(on, (0.0, 0.4, 0.45, 0.5, 0.55, 0.6, 0.65, 0.7, 1.01))
    M.append("")
    # --- KG
    kg = [r for r in rows if r.get("kg") is not None]
    M.append("## 4) KG (karşılıklı gol)")
    kgp = [(r["kg"], 1 if (r["fh"] > 0 and r["fa"] > 0) else 0) for r in kg]
    if kgp:
        tb = sum(y for _, y in kgp) / len(kgp)
        M.append(f"- Maç {len(kgp)}; gerçekleşen KG VAR {pc(tb)}; Brier {nn(brier(kgp))} (sabit ortalama {nn(brier([(tb, y) for _, y in kgp]))}).")
        M.append("\n**Kalibrasyon (KG VAR olasılığı):**"); M += kova_tablo(kgp)
        oi = [(r["kg_oneri_p"], 1 if ((r["fh"] > 0 and r["fa"] > 0) == (r["kg_oneri"] == "KG VAR")) else 0) for r in kg if r.get("kg_oneri")]
        M.append("\n**Öneri (KG VAR/YOK) olasılığına göre isabet:**"); M += bant_tablo(oi, (0.5, 0.55, 0.6, 0.65, 0.7, 1.01))
    M.append("")
    # --- MS 2.5
    m25 = [(r["msu"]["2.5"], 1 if r["fh"] + r["fa"] >= 3 else 0) for r in rows if r.get("msu") and "2.5" in r["msu"]]
    M.append("## 5) MS 2.5 Üst (ve bot'un MS gol önerisi)")
    if m25:
        tb = sum(y for _, y in m25) / len(m25)
        M.append(f"- Maç {len(m25)}; gerçekleşen 2.5Ü {pc(tb)}; Brier {nn(brier(m25))} (sabit ortalama {nn(brier([(tb, y) for _, y in m25]))}).")
        M.append("\n**Kalibrasyon (2.5 Üst olasılığı):**"); M += kova_tablo(m25)
        oi = []
        for r in rows:
            if r.get("msu_oneri"):
                hat, yon = r["msu_oneri"].split(); top = r["fh"] + r["fa"]
                oi.append((r["msu_oneri_p"], 1 if ((top > float(hat)) if yon == "ÜST" else (top < float(hat))) else 0))
        M.append("\n**Bot'un MS gol önerisi (0.5–3.5 Üst/Alt) olasılığına göre isabet:**"); M += bant_tablo(oi, (0.5, 0.6, 0.7, 0.75, 0.8, 0.85, 0.9, 1.01))
        def tut_ms(et, r):
            hat, yon = et.split(); top = r["fh"] + r["fa"]
            return (top > float(hat)) if yon == "ÜST" else (top < float(hat))
        for et in sorted({r["msu_oneri"] for r in rows if r.get("msu_oneri")}):
            s_ = [1 if tut_ms(et, r) else 0 for r in rows if r.get("msu_oneri") == et]
            tb_ = sum(1 if tut_ms(et, r) else 0 for r in rows if r.get("msu")) / max(1, sum(1 for r in rows if r.get("msu")))
            if len(s_) >= 20:
                M.append(f"- 'MS {et}' önerisi: {len(s_)} maç, isabet {pc(sum(s_) / len(s_))} — her maça verseydik {pc(tb_)} (fark {('%+.1f' % ((sum(s_) / len(s_) - tb_) * 100)).replace('.', ',')} puan)")
    M.append("")
    # --- korner
    kr = [r for r in rows if r.get("kor") and r["kor"].get("g") is not None]
    M.append("## 6) Korner (MS toplam)")
    if kr:
        mae = sum(abs(r["kor"]["mu"] - r["kor"]["g"]) for r in kr) / len(kr)
        ort_g = sum(r["kor"]["g"] for r in kr) / len(kr); ort_t = sum(r["kor"]["mu"] for r in kr) / len(kr)
        mae0 = sum(abs(ort_g - r["kor"]["g"]) for r in kr) / len(kr)
        M.append(f"- Maç {len(kr)}; ort. beklenen {nn(ort_t, 2)}, gerçekleşen {nn(ort_g, 2)}; ortalama mutlak hata {nn(mae, 2)} (her maça sabit ortalama deseydik {nn(mae0, 2)}).")
        for h in ("8.5", "9.5", "10.5"):
            pr = [(r["kor"]["p"][h], 1 if r["kor"]["g"] > float(h) else 0) for r in kr]
            M.append(f"\n**Kalibrasyon — {h} Üst:**"); M += kova_tablo(pr)
        oi = [(r["kor"]["ep"], 1 if KR.tuttu(r["kor"]["et"], r["kor"]["g"]) else 0) for r in kr if r["kor"].get("et")]
        M.append(f"\n**Korner önerisi (eşik %60) olasılığına göre isabet** — öneri verilen {len(oi)} / {len(kr)} maç:"); M += bant_tablo(oi, (0.6, 0.62, 0.65, 0.68, 0.7, 0.75, 1.01))
        for et in sorted({r["kor"]["et"] for r in kr if r["kor"].get("et")}):
            s = [1 if KR.tuttu(et, r["kor"]["g"]) else 0 for r in kr if r["kor"].get("et") == et]
            taban_ = sum(1 if KR.tuttu(et, r["kor"]["g"]) else 0 for r in kr) / len(kr)
            M.append(f"- '{et}' önerisi: {len(s)} maç, isabet {pc(sum(s) / len(s))} — aynı seçeneği HER maça verseydik {pc(taban_)} (fark {('%+.1f' % ((sum(s) / len(s) - taban_) * 100)).replace('.', ',')} puan)")
    else:
        M.append("- Korner sınanacak maç bulunamadı.")
    M.append("")
    # --- lig bazlı
    M.append("## 7) Lig bazlı isabet (en az 150 maç)")
    M.append("| Lig | Maç | İY 0,5 yön | MS 1/X/2 | KG öneri | MS gol öneri | Korner öneri |")
    M.append("|---|---|---|---|---|---|---|")
    satirlar = []
    for k, lst in ligs.items():
        if len(lst) < 150:
            continue
        def o_(xs):
            return f"{pc(sum(xs) / len(xs), 0)} ({len(xs)})" if xs else "-"
        a1 = [1 if ((r["hh"] + r["ha"] >= 1) == (r["p"] >= 0.5)) else 0 for r in lst if r["hh"] is not None]
        a2 = [1 if max("1X2", key=lambda x: r["ms"][x]) == s3(r["fh"], r["fa"]) else 0 for r in lst if r.get("ms")]
        a3 = [1 if ((r["fh"] > 0 and r["fa"] > 0) == (r["kg_oneri"] == "KG VAR")) else 0 for r in lst if r.get("kg_oneri")]
        a4 = []
        for r in lst:
            if r.get("msu_oneri"):
                hat, yon = r["msu_oneri"].split(); top = r["fh"] + r["fa"]
                a4.append(1 if ((top > float(hat)) if yon == "ÜST" else (top < float(hat))) else 0)
        a5 = [1 if KR.tuttu(r["kor"]["et"], r["kor"]["g"]) else 0 for r in lst if r.get("kor") and r["kor"].get("et") and r["kor"].get("g") is not None]
        L_ = F.REGK.get(k, {})
        satirlar.append((sum(a1) / len(a1) if a1 else 0, f"| {L_.get('ulke', '')} {L_.get('ad', k)} | {len(lst)} | {o_(a1)} | {o_(a2)} | {o_(a3)} | {o_(a4)} | {o_(a5)} |"))
    M += [s for _, s in sorted(satirlar, key=lambda x: -x[0])]
    M.append("")
    return M


def oneriler(rows):
    """Eşik önerileri: yalnız öneri, uygulanmaz."""
    L = ["## 8) Önerilen eşik düzeltmeleri (UYGULANMADI, yalnız öneri)"]
    def bant(items, esikler, hedef):
        for e in esikler:
            s = [y for p, y in items if p >= e]
            if len(s) >= 100 and sum(s) / len(s) >= hedef:
                return e, len(s), sum(s) / len(s)
        return None
    kg = [(r["kg_oneri_p"], 1 if ((r["fh"] > 0 and r["fa"] > 0) == (r["kg_oneri"] == "KG VAR")) else 0) for r in rows if r.get("kg_oneri")]
    b = bant(kg, (0.55, 0.58, 0.6, 0.62, 0.65, 0.68, 0.7), 0.60)
    L.append(f"- KG: " + (f"öneri olasılığı ≥ {pc(b[0], 0)} olduğunda isabet {pc(b[2])} ({b[1]} öneri) — bu eşiğin altını 'pas' saymak önerilir." if b else "hiçbir eşikte (≥100 öneri) %60 isabete ulaşılmadı; KG önerileri düşük güvenli kabul edilmeli / yalnız güçlü sinyalde verilmeli."))
    kr = [(r["kor"]["ep"], 1 if KR.tuttu(r["kor"]["et"], r["kor"]["g"]) else 0) for r in rows if r.get("kor") and r["kor"].get("et") and r["kor"].get("g") is not None]
    b = bant(kr, (0.6, 0.62, 0.64, 0.66, 0.68, 0.7, 0.72), 0.62)
    L.append(f"- Korner: " + ((f"öneri olasılığı ≥ {pc(b[0], 0)} olduğunda isabet {pc(b[2])} ({b[1]} öneri)" + (" — mevcut %60 eşiği yeterli görünüyor." if b[0] <= 0.6 else f" — korner öneri eşiğinin %60'tan {pc(b[0], 0)} düzeyine çekilmesi önerilir.")) if b else "hiçbir eşikte %62 isabete ulaşılmadı; korner önerisi yalnız bilgi amaçlı sunulmalı.")
             + " Not: 8.5 ÜST / 10.5 ALT gibi 'kolay' çizgiler çoğu maçta %60'ı geçtiği için öneri neredeyse her maçta çıkar; değerini 6. bölümdeki 'her maça verseydik' farkı gösterir. Fark küçükse önerinin yalnız 9.5 çizgisinde ve %60'ı geçen güçlü sinyalde verilmesi önerilir.")
    ms = [r for r in rows if r.get("ms")]
    on = [(r["ms"][max("1X2", key=lambda x: r["ms"][x])], 1 if max("1X2", key=lambda x: r["ms"][x]) == s3(r["fh"], r["fa"]) else 0) for r in ms]
    b = bant(on, (0.45, 0.5, 0.55, 0.6, 0.65), 0.60)
    L.append(f"- MS 1/X/2: " + (f"en olası sonucun olasılığı ≥ {pc(b[0], 0)} olan maçlarda isabet {pc(b[2])} ({b[1]} maç); altında MS önerisi 'pas' önerilir." if b else "en olası sonuç ≥%65'te bile %60 isabete ulaşılmadı; MS 1/X/2 yalnız dağılım olarak verilmeli."))
    msu = []
    for r in rows:
        if r.get("msu_oneri"):
            hat, yon = r["msu_oneri"].split(); top = r["fh"] + r["fa"]
            msu.append((r["msu_oneri_p"], 1 if ((top > float(hat)) if yon == "ÜST" else (top < float(hat))) else 0))
    b = bant(msu, (0.6, 0.7, 0.75, 0.8, 0.85), 0.75)
    L.append(f"- MS gol önerisi: " + (f"öneri olasılığı ≥ {pc(b[0], 0)} iken isabet {pc(b[2])} ({b[1]} öneri)." if b else "hiçbir eşikte %75 isabet yok."))
    iy = [(max(r["p"], 1 - r["p"]), 1 if ((r["hh"] + r["ha"] >= 1) == (r["p"] >= 0.5)) else 0) for r in rows if r["hh"] is not None]
    b = bant(iy, (0.6, 0.65, 0.7, 0.72, 0.75, 0.78, 0.8), 0.75)
    L.append(f"- İY 0,5: " + (f"yön olasılığı ≥ {pc(b[0], 0)} iken isabet {pc(b[2])} ({b[1]} maç); 'Yüksek güven' etiketi için bu eşik önerilir." if b else "hiçbir eşikte %75 isabete ulaşılmadı."))
    L.append("- Kalibrasyon tablolarında 'Fark' sütunu sürekli aynı yönde 3 puandan büyükse ilgili olasılığın o aralıkta o kadar kaydırılması önerilir (uygulanmadı).")
    return L


def main():
    rows = topla() if "--hazir" not in sys.argv else [json.loads(x) for x in open(ROWS, encoding="utf-8")]
    if not rows:
        F.log("[Backtest] tahmin edilecek maç yok"); return 1
    M = yaz(rows) + oneriler(rows)
    os.makedirs(F.RAPOR, exist_ok=True)
    open(OUT, "w", encoding="utf-8").write("\n".join(M) + "\n")
    F.log(f"[Backtest] rapor yazıldı: {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
