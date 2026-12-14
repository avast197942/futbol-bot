"""KA-21 (25.11.2026): İY ve MS toplam korner beklentisi.  Yalnızca standart kütüphane; ücretsiz kaynak, uydurma veri yok.

Kaynak 1 (öncelikli): football-data.co.uk lig CSV'leri (cache\\fd, futbol_lib'in zaten indirdiği dosyalar) -> HC/AC = MS korner (ev/dep).
   Takım başına son 5 sezon (bulunan kadar), ev sahibi evdeki / deplasman takımı deplasmandaki maçları ayrı: kazandığı ve verdiği korner.
   Sezon ağırlığı 1,0/0,8/0,6/0,45/0,3; takımın son 6 maçı ×2 (gol modeliyle aynı mantık); lig ortalamasına çekme (k=8).
   H2H: iki takımın bu sezonlardaki karşılaşmaları (iki saha), ort. toplam korner; ≥3 maçta %25 ağırlık (k=6 ile çekilmiş).
Kaynak 2 (yedek, yalnız SS botu): Maçkolik maç istatistiği (rbStats 'Köşe Vuruşu'), takımın son maçları.
İY korner: hiçbir ücretsiz kaynakta yok -> MS beklentisinin %45'i (genel ilk yarı payı VARSAYIMI); her çıktıda açıkça yazılır.
Olasılık: negatif binom (varyans/ortalama oranı ligin kendi korner verisinden), İY için binom inceltmesiyle.
Veri yoksa: 'korner verisi yetersiz' (+ neden)."""
import csv, io, math, os
from datetime import date, timedelta

import futbol_lib as F

SEZ_W = (1.0, 0.8, 0.6, 0.45, 0.3)
FORM_N, FORM_X = 6, 2.0
K_TAKIM, K_H2H = 8, 6
H2H_W = 0.25
IY_PAY = 0.45            # VARSAYIM: korner'lerin ~%45'i ilk yarıda (İY korner verisi kaynakta yok)
MIN_N = 10               # ev sahibi evde / deplasman deplasmanda en az maç (fd)
MIN_MK = 6               # Maçkolik yedeğinde takım başına en az maç
IY_HAT = (3.5, 4.5)
MS_HAT = (8.5, 9.5, 10.5)
ESIK = 0.60              # öneri için en az olasılık
GENEL_HC, GENEL_AC, GENEL_R = 5.4, 4.5, 1.25     # yalnız Maçkolik yedeğinde: Avrupa ligleri genel ortalaması (fd verisinden), dağılım oranı
YETERSIZ = "korner verisi yetersiz"

_CSV = {}


def _f(x):
    try:
        s = (x or "").strip()
        return int(float(s)) if s != "" else None
    except Exception:
        return None


def fd_korner(code, season):
    """(tarih iso, ev, dep, hc, ac) listesi; yalnız önbellekteki CSV (indirme futbol_lib.fd_rows'ta)."""
    path = os.path.join(F.CACHE, "fd", f"{F.fd_season_code(season)}_{code}.csv")
    if not os.path.exists(path):
        return []
    key = (path, os.path.getmtime(path))
    if key in _CSV:
        return _CSV[key]
    out = []
    try:
        txt = open(path, "rb").read().decode("utf-8-sig", errors="replace")
        for r in csv.DictReader(io.StringIO(txt)):
            ds = (r.get("Date") or "").strip()
            hc, ac = _f(r.get("HC")), _f(r.get("AC"))
            if not ds or hc is None or ac is None or not r.get("HomeTeam"):
                continue
            try:
                dd, mm, yy = ds.split("/")
                d = date(int(yy) + (2000 if len(yy) == 2 else 0), int(mm), int(dd))
            except Exception:
                continue
            out.append((d.isoformat(), r["HomeTeam"].strip(), r["AwayTeam"].strip(), hc, ac))
    except Exception:
        out = []
    _CSV[key] = out
    return out


# ----------------------------------------------------------------------------- olasılık
def p_ust(mu, hat, r=1.0):
    """P(X > hat), X ~ NB(ortalama mu, varyans r·mu) (r≤1.02 -> Poisson)."""
    k = int(math.floor(hat)) + 1
    if mu <= 0:
        return 0.0
    if r <= 1.02:
        s = sum(math.exp(-mu + i * math.log(mu) - math.lgamma(i + 1)) for i in range(k))
    else:
        p = 1.0 / r; n = mu / (r - 1.0)
        s = sum(math.exp(math.lgamma(i + n) - math.lgamma(n) - math.lgamma(i + 1) + n * math.log(p) + i * math.log(1 - p)) for i in range(k))
    return max(0.0, min(1.0, 1.0 - s))


def oneri(pd, esik=ESIK):
    """{hat: P(üst)} -> ('8.5 ÜST', p) | (None, None): eşiği geçen en olası seçenek."""
    ad = []
    for h, p in pd.items():
        if p >= esik:
            ad.append((p, f"{h} ÜST"))
        if 1 - p >= esik:
            ad.append((1 - p, f"{h} ALT"))
    if not ad:
        return None, None
    p, et = max(ad)
    return et, p


def _paket(mu, r, kaynak, ek):
    r1 = 1 + IY_PAY * (r - 1)
    mu1 = mu * IY_PAY
    ms = {h: p_ust(mu, h, r) for h in MS_HAT}
    iy = {h: p_ust(mu1, h, r1) for h in IY_HAT}
    et_ms, p_ms = oneri(ms); et_iy, p_iy = oneri(iy)
    d = dict(mu_ms=round(mu, 2), mu_iy=round(mu1, 2), r=round(r, 2), p_ms={str(h): round(p, 3) for h, p in ms.items()},
             p_iy={str(h): round(p, 3) for h, p in iy.items()}, oneri_ms=et_ms, oneri_ms_p=round(p_ms, 3) if p_ms else None,
             oneri_iy=et_iy, oneri_iy_p=round(p_iy, 3) if p_iy else None, kaynak=kaynak)
    d.update(ek)
    return d


def _sh(sx, sw, prior, k):
    return (sx + k * prior) / (sw + k)


# football-data kısaltmaları -> açık ad (yalnız eşleştirme için)
FD_ACIK = {"man city": "manchester city", "man united": "manchester united", "nott m forest": "nottingham forest",
           "ath madrid": "atletico madrid", "ath bilbao": "athletic bilbao", "m gladbach": "monchengladbach borussia",
           "sheffield weds": "sheffield wednesday", "wolves": "wolverhampton wanderers", "qpr": "queens park rangers",
           "west brom": "west bromwich albion", "sp lisbon": "sporting lisbon cp", "sp braga": "braga", "ein frankfurt": "eintracht frankfurt",
           "fc koln": "koln", "leverkusen": "bayer leverkusen", "paris sg": "paris saint germain psg", "st etienne": "saint etienne",
           "vallecano": "rayo vallecano", "sociedad": "real sociedad", "betis": "real betis", "espanol": "espanyol", "celta": "celta vigo",
           "dortmund": "borussia dortmund", "buyuksehyr": "basaksehir istanbul", "ad demirspor": "adana demirspor",
           "inter": "inter internazionale", "milan": "ac milan", "spal": "spal", "verona": "hellas verona", "for sittard": "fortuna sittard",
           "nijmegen": "nec nijmegen", "st truiden": "sint truiden", "st gilloise": "union saint gilloise"}


def _tok(n):
    return [t for t in F.norm(n).split() if t]


def eslestir(ad, pool):
    """Takım adı -> football-data adı | None. Önce futbol_lib Resolver, sonra açık adlarla, sonra sözcük önek eşleşmesi (tek aday)."""
    try:
        r = F.Resolver(pool)(ad)
        if r:
            return r
    except Exception:
        pass
    ta = set(_tok(ad))
    if not ta:
        return None
    best, bs, ikinci = None, 0.0, 0.0
    for c in pool:
        n = F.norm(c)
        tb = set((FD_ACIK.get(n, n) + " " + n).split())
        hit = sum(1 for x in ta if any(x == y or (min(len(x), len(y)) >= 4 and (x.startswith(y) or y.startswith(x))) for y in tb))
        sc = hit / len(ta)
        if sc > bs:
            best, ikinci, bs = c, bs, sc
        elif sc > ikinci:
            ikinci = sc
    return best if bs >= 0.5 and bs > ikinci else None


# ----------------------------------------------------------------------------- model (football-data)
def korner_hesap(lig, ev, dep, tarih):
    """lig: futbol_lib REG anahtarı; ev/dep: takım adları; tarih: 'YYYY-MM-DD' (yalnız öncesindeki maçlar). -> dict | {'yok': neden}"""
    r = F.REGK.get(lig)
    if not r or not r.get("fd") or r.get("cal"):
        return {"yok": "bu lig için ücretsiz geçmiş korner verisi yok"}
    try:
        d0 = F.parse_d(tarih)
    except Exception:
        return {"yok": "tarih okunamadı"}
    cur = F.season_of(d0, False)
    rows = []
    for i in range(5):
        for x in fd_korner(r["fd"], cur - i):
            if x[0] < tarih:
                rows.append(x + (i,))
    if not rows:
        return {"yok": "bu lig için korner sütunu (HC/AC) bulunamadı"}
    pool = sorted({x[1] for x in rows} | {x[2] for x in rows})
    he, ae = eslestir(ev, pool), eslestir(dep, pool)
    if not he or not ae:
        return {"yok": "takım adı korner verisinde eşleşmedi (" + ", ".join(n for n, c in ((ev, he), (dep, ae)) if not c) + ")"}
    # lig ortalaması ve dağılım: son 2 sezon
    son2 = [x for x in rows if x[5] <= 1] or rows
    lig_hc = sum(x[3] for x in son2) / len(son2); lig_ac = sum(x[4] for x in son2) / len(son2)
    tt = [x[3] + x[4] for x in son2]; mt = sum(tt) / len(tt)
    vr = sum((t - mt) ** 2 for t in tt) / max(1, len(tt) - 1)
    rr = max(1.0, min(2.5, vr / mt if mt else 1.0))

    def son6(tm):
        ds = sorted((x[0] for x in rows if tm in (x[1], x[2])), reverse=True)[:FORM_N]
        return set(ds)
    f_h, f_a = son6(he), son6(ae)
    hs = [x for x in rows if x[1] == he]
    as_ = [x for x in rows if x[2] == ae]
    if len(hs) < MIN_N or len(as_) < MIN_N:
        return {"yok": f"az maç (korner verili: {ev} evde {len(hs)}, {dep} deplasmanda {len(as_)}; en az {MIN_N})"}

    def topla(lst, form, i_for, i_ag):
        sw = sf = sa = 0.0
        for x in lst:
            w = SEZ_W[x[5]] * (FORM_X if x[0] in form else 1.0)
            sw += w; sf += w * x[i_for]; sa += w * x[i_ag]
        return sw, sf, sa
    hw, hf, ha = topla(hs, f_h, 3, 4)
    aw, af, aa = topla(as_, f_a, 4, 3)
    lh = (_sh(hf, hw, lig_hc, K_TAKIM) + _sh(aa, aw, lig_hc, K_TAKIM)) / 2
    la = (_sh(af, aw, lig_ac, K_TAKIM) + _sh(ha, hw, lig_ac, K_TAKIM)) / 2
    mu = lh + la
    h2 = [x for x in rows if {x[1], x[2]} == {he, ae}]
    h2m = sum(x[3] + x[4] for x in h2) / len(h2) if h2 else None
    if len(h2) >= 3:
        mu = (1 - H2H_W) * mu + H2H_W * _sh(h2m * len(h2), len(h2), mu, K_H2H)
    ek = dict(ev=ev, dep=dep, ev_sez=len({x[5] for x in hs}), dep_sez=len({x[5] for x in as_}), ev_n=len(hs), dep_n=len(as_),
              ev_kaz=round(sum(x[3] for x in hs) / len(hs), 2), ev_ver=round(sum(x[4] for x in hs) / len(hs), 2),
              dep_kaz=round(sum(x[4] for x in as_) / len(as_), 2), dep_ver=round(sum(x[3] for x in as_) / len(as_), 2),
              h2h_n=len(h2), h2h_ort=round(h2m, 2) if h2m is not None else None, lam=[round(lh, 2), round(la, 2)],
              lig_ort=round(lig_hc + lig_ac, 2))
    return _paket(mu, rr, "football-data.co.uk", ek)


# ----------------------------------------------------------------------------- yedek (Maçkolik maç istatistiği)
def korner_mk(ev, dep, Hm, Am, korner_al, n=10, h2=None):
    """Hm/Am: futbol_ss.takim_gecmis maçları (d, v, mid, si); korner_al(mid) -> (ev_korner, dep_korner) | None.
    Takım başına son n maç (tüm sahalar). Genel ortalamaya çekilir. -> dict | {'yok': neden}"""
    def seri(ms):
        out = []
        for m in sorted([x for x in ms if x.get("mid")], key=lambda x: x["d"], reverse=True)[:n]:
            try:
                k = korner_al(m["mid"])
            except Exception:
                k = None
            if not k:
                continue
            kaz, ver = (k[0], k[1]) if m["v"] == "H" else (k[1], k[0])
            out.append((m["d"], m["v"], kaz, ver, m.get("si", 0)))
        return out
    hs, as_ = seri(Hm), seri(Am)
    if len(hs) < MIN_MK or len(as_) < MIN_MK:
        return {"yok": f"Maçkolik'te korner istatistiği az ({ev} {len(hs)}, {dep} {len(as_)} maç; en az {MIN_MK})"}

    def ort(lst, j):
        sw = sx = 0.0
        for i, x in enumerate(lst):
            w = FORM_X if i < FORM_N else 1.0
            sw += w; sx += w * x[j]
        return sx, sw
    gm = (GENEL_HC + GENEL_AC) / 2
    hk, hw = ort(hs, 2); hv, _ = ort(hs, 3); ak, aw = ort(as_, 2); av, _ = ort(as_, 3)
    lh = (_sh(hk, hw, gm, K_TAKIM) + _sh(av, aw, gm, K_TAKIM)) / 2 * (GENEL_HC / gm)
    la = (_sh(ak, aw, gm, K_TAKIM) + _sh(hv, hw, gm, K_TAKIM)) / 2 * (GENEL_AC / gm)
    mu = lh + la
    ek = dict(ev=ev, dep=dep, ev_sez=len({x[4] for x in hs}), dep_sez=len({x[4] for x in as_}), ev_n=len(hs), dep_n=len(as_),
              ev_kaz=round(sum(x[2] for x in hs) / len(hs), 2), ev_ver=round(sum(x[3] for x in hs) / len(hs), 2),
              dep_kaz=round(sum(x[2] for x in as_) / len(as_), 2), dep_ver=round(sum(x[3] for x in as_) / len(as_), 2),
              h2h_n=0, h2h_ort=None, lam=[round(lh, 2), round(la, 2)], yedek=True)
    return _paket(mu, GENEL_R, "Maçkolik maç istatistiği", ek)


# ----------------------------------------------------------------------------- metin
def sy(x):
    return f"{x:.1f}".replace(".", ",")


def pc(p):
    return f"%{p * 100:.0f}"


def _oneri_txt(k):
    L = []
    if k.get("oneri_ms"):
        L.append(f"MS {k['oneri_ms']} ({pc(k['oneri_ms_p'])})")
    if k.get("oneri_iy"):
        L.append(f"İY {k['oneri_iy']} ({pc(k['oneri_iy_p'])})")
    return " · ".join(L) if L else "pas (net sinyal yok)"


def satir(k):
    """Günlük / hafta sonu listesi için tek satır (girintisiz)."""
    if not k or k.get("yok"):
        return f"Korner: {YETERSIZ}" + (f" ({k['yok']})" if k and k.get("yok") else "")
    return (f"Korner: İY ~{sy(k['mu_iy'])} (3.5Ü {pc(k['p_iy']['3.5'])} · 4.5Ü {pc(k['p_iy']['4.5'])}) · MS ~{sy(k['mu_ms'])} "
            f"(8.5Ü {pc(k['p_ms']['8.5'])} · 9.5Ü {pc(k['p_ms']['9.5'])} · 10.5Ü {pc(k['p_ms']['10.5'])}) → öneri: {_oneri_txt(k)}"
            f" [{k['ev_sez']}/{k['dep_sez']} sezon, {k['ev_n']}/{k['dep_n']} maç; İY tahmini]")


def kisa(k):
    """Tablo hücresi."""
    if not k or k.get("yok"):
        return YETERSIZ
    return f"İY ~{sy(k['mu_iy'])} · MS ~{sy(k['mu_ms'])} → {_oneri_txt(k)}"


def _veri_satiri(k, iddaa=None):
    yer = "iç saha" if not k.get("yedek") else "son"
    yer2 = "deplasman" if not k.get("yedek") else "son"
    return (f"Korner verisi ({k['kaynak']}): {k['ev']} {k['ev_sez']} sezon {k['ev_n']} {yer} maç (kazandığı {sy(k['ev_kaz'])} / verdiği {sy(k['ev_ver'])}), "
            f"{k['dep']} {k['dep_sez']} sezon {k['dep_n']} {yer2} maç ({sy(k['dep_kaz'])} / {sy(k['dep_ver'])}); "
            + (f"H2H {k['h2h_n']} maç ort. {sy(k['h2h_ort'])}" if k.get("h2h_n") else "H2H korner verisi yok")
            + "; son 6 maç ×2; İY korner kaynakta yok → MS beklentisinin %45'i (varsayım)"
            + (f"; iddaa korner oranı: {iddaa}" if iddaa else "; iddaa korner oranı: alınamadı"))


def tam(k, iddaa=None):
    """SS / soru cevabı: iki satır."""
    if not k or k.get("yok"):
        return [f"Korner: {YETERSIZ}, pas" + (f" ({k['yok']})" if k and k.get("yok") else "")]
    a = (f"Korner: İY beklenen {sy(k['mu_iy'])} (3.5Ü {pc(k['p_iy']['3.5'])} · 4.5Ü {pc(k['p_iy']['4.5'])}) · MS beklenen {sy(k['mu_ms'])} "
         f"(8.5Ü {pc(k['p_ms']['8.5'])} · 9.5Ü {pc(k['p_ms']['9.5'])} · 10.5Ü {pc(k['p_ms']['10.5'])}) → öneri: {_oneri_txt(k)}")
    return [a, _veri_satiri(k, iddaa)]


def tam_iy(k, iddaa=None):
    """Yalnız İY korner (İ.Y Korner konusu): aynı hesap, MS korner bölümü gösterilmez."""
    if not k or k.get("yok"):
        return [f"İY Korner: {YETERSIZ}, pas" + (f" ({k['yok']})" if k and k.get("yok") else "")]
    oner = f"İY {k['oneri_iy']} ({pc(k['oneri_iy_p'])})" if k.get("oneri_iy") else "pas (net sinyal yok)"
    a = f"İY Korner: beklenen {sy(k['mu_iy'])} (3.5Ü {pc(k['p_iy']['3.5'])} · 4.5Ü {pc(k['p_iy']['4.5'])}) → öneri: {oner}"
    return [a, _veri_satiri(k, iddaa)]


def ekle(rows):
    """futbol_lib analyze_match çıktılarına r['korner'] ekler (lig/ev/dep/tarih)."""
    n = 0
    for r in rows:
        if "korner" in r:
            continue
        try:
            r["korner"] = korner_hesap(r["lig"], r["ev"], r["dep"], r["tarih"])
        except Exception as e:
            r["korner"] = {"yok": f"hesap hatası ({type(e).__name__})"}
        n += 0 if r["korner"].get("yok") else 1
    return n


# ----------------------------------------------------------------------------- gerçek sonuç (10:45 raporu)
_GERCEK = {}


def gercek_ms(rec):
    """Bitmiş maçın MS toplam korneri: football-data CSV, yoksa Maçkolik maç istatistiği. -> (toplam, kaynak) | (None, neden)"""
    key = (rec.get("tarih"), rec.get("lig"), rec.get("ev"), rec.get("dep"))
    if key in _GERCEK:
        return _GERCEK[key]
    out = (None, "korner sonucu bulunamadı")
    try:
        r = F.REGK.get(rec["lig"]) or {}
        d0 = F.parse_d(rec["tarih"])
        if r.get("fd") and not r.get("cal"):
            rows = fd_korner(r["fd"], F.season_of(d0, False))
            pool = sorted({x[1] for x in rows} | {x[2] for x in rows})
            he, ae = eslestir(rec["ev"], pool), eslestir(rec["dep"], pool)
            for x in rows:
                if x[1] == he and x[2] == ae and abs((F.parse_d(x[0]) - d0).days) <= 1:
                    out = (x[3] + x[4], "football-data"); break
        if out[0] is None:
            import futbol_ss as SS, futbol_canli as C
            best, bs = None, 0.0
            for dd in (d0, d0 + timedelta(days=1), d0 - timedelta(days=1)):
                for x in SS.gun_listesi(dd):
                    try:
                        if x[5] != 4:
                            continue
                        s = (C.benzer(rec["ev"], x[2]) + C.benzer(rec["dep"], x[4])) / 2
                        if s > bs:
                            best, bs = x, s
                    except Exception:
                        continue
                if best is not None and bs >= 0.8:
                    break
            if best is not None and bs >= 0.8:
                k = SS.korner_al(best[0])
                if k:
                    out = (k[0] + k[1], "Maçkolik")
    except Exception as e:
        out = (None, f"korner sonucu alınamadı ({type(e).__name__})")
    _GERCEK[key] = out
    return out


def tuttu(oneri_et, toplam):
    hat, yon = oneri_et.split()
    return (toplam > float(hat)) if yon == "ÜST" else (toplam < float(hat))
